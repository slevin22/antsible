"""Run workflows: start each step once what it waits for has happened, follow its run, and mark
steps that can no longer start as not needed, so nothing is left waiting.

Each workflow run has one thread, which looks at its steps' runs twice a second. A record of
the workflow run (never its passwords) is kept beside the organization's launch records, and is
rewritten whenever a step changes. Steps are ordinary runs, tagged with the workflow run.

What a step's playbook gives with ``set_stats`` (for the whole run, not per host) is handed on
to the run steps after it, as extra variables: over the template's own, under the step's. Only
what the run's log kept is handed on, so a value masked as a secret never is.
"""

# =============================================================================
# Imports
# =============================================================================

import datetime
import json
import logging
import os
import re
import secrets
import threading
import time

from collections.abc import Callable
from dataclasses     import asdict, dataclass, field
from pathlib         import Path
from typing          import Any

from antsible.conditions       import ConditionFailed, evaluate, is_true
from antsible.config.model     import Project, Step, Workflow
from antsible.config.workflows import DEFAULT_CASE
from antsible.events           import EVENTS_FILE
from antsible.redaction        import MASK
from antsible.projects         import ProjectFiles
from antsible.running          import CANCELLED, FINISHED, LaunchRefused, Runner


# =============================================================================
# Constants
# =============================================================================

ORGS_FOLDER      = "orgs"
WORKFLOWS_FOLDER = "workflow-runs"
LOOK_EVERY_S     = 0.5
RUN_ID           = re.compile(r"^wf-[A-Za-z0-9._-]{1,150}$")

# Step states. The first two are not yet decided.
WAITING    = "waiting"
RUNNING    = "running"
SUCCEEDED  = "succeeded"
FAILED     = "failed"
NOT_NEEDED = "not needed"
STOPPED    = "cancelled"
SKIPPED    = "skipped"
ASKING     = "waiting for approval"
SYSTEM_WHO = "antsible"
ENDED      = (SUCCEEDED, FAILED, NOT_NEEDED, STOPPED, SKIPPED)

# Workflow run states.
INTERRUPTED = "interrupted"

# What set_stats may hand on: plain variable names, never Ansible's own (ansible_ssh_*, say, would
# change how the next step connects) nor Antsible's; at most this much, as JSON, per step.
HANDED_NAME   = re.compile(r"^[A-Za-z_][A-Za-z0-9_]{0,62}$")
NOT_HANDED    = ("ansible_", "antsible_")
MAX_HANDED    = 64 * 1024
# How much of the end of a run's events file is read for its stats: the stats line is near the
# end, and itself masked and cut short (a long text keeps at most MAX_TEXT characters).
STATS_TAIL    = 1024 * 1024
# How the run's log marks a value it cut short or masked.
CUT_SHORT     = "more characters not kept]"

LOGGER = logging.getLogger(__name__)


# =============================================================================
# Types
# =============================================================================

@dataclass
class StepState:
    """How one step of a workflow run stands."""

    state  : str = WAITING
    run    : str = ""
    message: str = ""
    started: str = ""
    ended  : str = ""
    route  : str = ""
    # For an approval: who may answer, what they are asked, and the answer once given
    # (decision approved or denied, who, why, when, and whether they approved their own run).
    approval: dict[str, Any] = field(default_factory=dict)
    # What its playbook gave with set_stats, handed on to the steps after it, and the names of
    # what was not (a masked value, a name that is not allowed, too much).
    stats         : dict[str, Any] = field(default_factory=dict)
    stats_withheld: list[str]      = field(default_factory=list)
    # What the steps before it handed on that it was not given, and why (its template does not
    # let variables be set at launch, say).
    not_received    : list[str] = field(default_factory=list)
    not_received_why: str       = ""
    # What it did when it ran ("run:deploy"), so a resumed run keeps it only if it is unchanged.
    does            : str       = ""


@dataclass
class WorkflowRecord:
    """A workflow run as kept on disk and shown on its page. No secrets."""

    run_id      : str
    organization: str
    project     : str
    workflow    : str
    who         : str
    answers     : dict[str, Any]
    secret_names: list[str]
    preset      : str
    state       : str
    started_at  : str
    steps       : dict[str, StepState] = field(default_factory=dict)
    ended_at    : str = ""
    cancelled_by: str = ""
    # The run this one resumed: its steps that went well are kept, the rest run again.
    resumed_from: str = ""
    # For a workflow run started by a step of another: that run and step, how deep it is, and
    # what the steps before that step handed on (its run steps get them too).
    parent      : str = ""
    parent_step : str = ""
    depth       : int = 0
    inherited   : dict[str, Any] = field(default_factory=dict)


# Starts one run step: given the workflow run, the step, the workflow's answers (passwords
# included) and what earlier steps handed on, returns the run's id, or raises LaunchRefused
# saying why it could not start.
StepLauncher = Callable[[WorkflowRecord, Step, dict[str, Any], dict[str, Any]], str]

# Starts the workflow a step runs, given the same as StepLauncher; returns the child run's id.
WorkflowStarter = Callable[[WorkflowRecord, Step, dict[str, Any], dict[str, Any]], str]


# =============================================================================
# Helpers
# =============================================================================

def _now() -> str:
    return datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds")


def _met(wanted: str, state: str, route: str) -> bool | None:
    """Whether a step's outcome meets what another waits for; ``None`` while it is undecided.

    A skipped step meets only ``finished``; a switch meets its route and ``finished``.
    """
    if state not in ENDED:
        return None
    if state in (NOT_NEEDED, STOPPED):
        return False
    if state == SKIPPED or route:
        return wanted in ("finished", route)
    return wanted == "finished" or wanted == state


def handed_on(run_dir: Path) -> tuple[dict[str, Any], list[str]]:
    """What a run's playbook gave with set_stats, as its log kept it: the values to hand on, and
    the names of those that are not handed on."""
    custom: Any = {}
    # The stats line is the run's last but one: only the file's end is read, so a run that
    # wrote a huge log never makes the server read it all.
    descriptor = os.open(run_dir / EVENTS_FILE, os.O_RDONLY | os.O_CLOEXEC | os.O_NOFOLLOW)
    with os.fdopen(descriptor, "rb") as handle:
        size = os.fstat(handle.fileno()).st_size
        handle.seek(max(0, size - STATS_TAIL))
        tail = handle.read(STATS_TAIL)
    for line in tail.splitlines():
        if b'"type":"stats"' not in line:
            continue
        try:
            event = json.loads(line)
        except ValueError:
            continue  # A line cut at the start of the tail, or not an event.
        if isinstance(event, dict) and event.get("type") == "stats":
            custom = event.get("custom") or {}
    if not isinstance(custom, dict):
        return {}, []
    kept: dict[str, Any] = {}
    withheld: list[str]  = []
    room = MAX_HANDED
    for name, value in custom.items():
        text = json.dumps(value, ensure_ascii=False)
        if not isinstance(name, str) or not HANDED_NAME.match(name) \
                or name.startswith(NOT_HANDED) or MASK in text or CUT_SHORT in text \
                or len(text) > room:
            withheld.append(str(name)[:80])
            continue
        kept[name] = value
        room -= len(text)
    return kept, withheld


def does_of(step: Step) -> str:
    """What a step does, as a resumed run compares it: its kind and what it runs."""
    return f"{step.action}:{step.target}"


def upstream(workflow: Workflow, name: str) -> set[str]:
    """The steps a step waits for, and those they wait for, and so on."""
    after = {step.name: step.after for step in workflow.steps}
    found: set[str] = set()
    todo = list(after.get(name, {}))
    while todo:
        current = todo.pop()
        if current not in found:
            found.add(current)
            todo.extend(after.get(current, {}))
    return found


def carried_over(workflow: Workflow, old: WorkflowRecord) -> dict[str, StepState]:
    """The steps of an ended run that a resumed run keeps: each that succeeded, still does what
    it did then, and whose every step it waits for is kept too and it would still start after
    them. A step that ran because another failed (a rescue) is not kept, so it runs again only
    if that step fails again. An approval is never kept: whoever resumes is asked again, so no
    one passes a gate on an answer given to someone else's run."""
    by_name = {step.name: step for step in workflow.steps}
    kept: dict[str, StepState] = {}
    left: set[str] = set()
    pending = [step for step in workflow.steps]
    while pending:
        progress = False
        for step in list(pending):
            if any(name in left for name in step.after) or step.name not in old.steps \
                    or old.steps[step.name].state != SUCCEEDED or step.action == "approve" \
                    or old.steps[step.name].does != does_of(step) \
                    or any(name not in by_name for name in step.after):
                left.add(step.name)
            elif all(name in kept for name in step.after):
                states = {name: kept[name].state for name in step.after}
                routes = {name: kept[name].route for name in step.after}
                if step.after and readiness(step, states, routes) is not True:
                    left.add(step.name)
                else:
                    before = old.steps[step.name]
                    kept[step.name] = StepState(**{**asdict(before),
                                                   "message": f"Kept from {old.run_id}."})
            else:
                continue
            pending.remove(step)
            progress = True
        if not progress:
            break
    return kept


def readiness(step: Step, states: dict[str, str],
              routes: dict[str, str] | None = None) -> bool | None:
    """True when a step may start, False when it never can, ``None`` while it must wait."""
    if not step.after:
        return True
    routes = routes or {}
    found  = [_met(wanted, states[name], routes.get(name, ""))
              for name, wanted in step.after.items()]
    if step.join == "any":
        if any(item is True for item in found):
            return True
        return False if all(item is False for item in found) else None
    if any(item is False for item in found):
        return False
    return True if all(item is True for item in found) else None


def outcome_of(workflow: Workflow, states: dict[str, str]) -> str:
    """A finished workflow run fails when a step failed and no later step handled it."""
    handled = {name for step in workflow.steps if states[step.name] not in (NOT_NEEDED, WAITING)
               for name, wanted in step.after.items() if wanted in ("failed", "finished")}
    unhandled = [name for name, state in states.items() if state == FAILED and name not in handled]
    if any(state == STOPPED for state in states.values()):
        return STOPPED
    return FAILED if unhandled else SUCCEEDED


# =============================================================================
# Core Logic
# =============================================================================

class WorkflowEngine:
    """Starts workflow runs and keeps their records."""

    def __init__(self, state_dir: Path, runner: Runner, files: ProjectFiles,
                 launch_step: StepLauncher) -> None:
        self._state  = state_dir / ORGS_FOLDER
        self._runner = runner
        self._files  = files
        self._launch = launch_step
        self._lock   = threading.Lock()
        self._cancel : dict[str, str] = {}
        # Workflow runs in progress, by id, so approvals can be answered.
        self._live   : dict[str, WorkflowRecord] = {}
        # An email or webhook step's call (given the record, the step and what {{ }} may read,
        # it returns whether it worked and a note), and who hears when a run ends; set by the
        # server.
        self.call_out: Any = None
        self.on_end  : Any = None
        # Starts the workflow a step runs (a WorkflowStarter); set by the server.
        self.start_child: WorkflowStarter | None = None
        self._sweep()

    # -- records --------------------------------------------------------------

    def _folder(self, organization: str) -> Path:
        folder = self._state / organization / WORKFLOWS_FOLDER
        folder.mkdir(mode=0o700, parents=True, exist_ok=True)
        return folder

    def _save(self, record: WorkflowRecord) -> None:
        path      = self._folder(record.organization) / f"{record.run_id}.json"
        temporary = path.with_suffix(".tmp")
        temporary.write_text(json.dumps(asdict(record)))
        os.chmod(temporary, 0o600)
        os.replace(temporary, path)

    def record(self, organization: str, run_id: str) -> WorkflowRecord | None:
        """A workflow run's record, or ``None`` when there is none."""
        if not RUN_ID.match(run_id):
            return None
        try:
            saved = json.loads((self._folder(organization) / f"{run_id}.json").read_text())
            saved["steps"] = {name: StepState(**step) for name, step in saved["steps"].items()}
            return WorkflowRecord(**saved)
        except (OSError, ValueError, TypeError, KeyError):
            return None

    def forget(self, organization: str, run_id: str) -> bool:
        """Remove a finished workflow run's record. False for one still going or not found;
        the runs its steps started are ordinary runs, kept until deleted themselves."""
        with self._lock:
            record = self.record(organization, run_id)
            if record is None or record.state in (RUNNING, ASKING, WAITING):
                return False
            (self._folder(organization) / f"{run_id}.json").unlink(missing_ok=True)
            return True

    def records(self, organization: str, limit: int = 200) -> list[WorkflowRecord]:
        """The organization's workflow runs, newest first."""
        paths = sorted(self._folder(organization).glob("wf-*.json"), reverse=True)[:limit]
        found = [self.record(organization, path.stem) for path in paths]
        return [record for record in found if record is not None]

    def _sweep(self) -> None:
        """Workflow runs that were going when Antsible stopped can no longer be followed."""
        if not self._state.is_dir():
            return
        for path in self._state.glob(f"*/{WORKFLOWS_FOLDER}/wf-*.json"):
            record = self.record(path.parent.parent.name, path.stem)
            if record is not None and record.state == RUNNING:
                record.state, record.ended_at = INTERRUPTED, _now()
                self._save(record)

    # -- running --------------------------------------------------------------

    def start(self, organization: str, project: Project, workflow: Workflow, who: str,
              answers: dict[str, Any], secret_answers: dict[str, Any], preset: str,
              resuming: WorkflowRecord | None = None, parent: WorkflowRecord | None = None,
              parent_step: str = "", inherited: dict[str, Any] | None = None) -> str:
        """Start a workflow run and return its id. ``resuming`` an ended run keeps the steps of
        it that went well (carried_over) and runs the rest. ``parent`` is the run whose step
        ``parent_step`` starts this one, handing on ``inherited``."""
        stamp  = datetime.datetime.now(datetime.timezone.utc).strftime("%Y%m%d-%H%M%S")
        run_id = f"wf-{stamp}-{workflow.slug[:40]}-{secrets.token_hex(3)}"
        kept   = carried_over(workflow, resuming) if resuming is not None else {}
        record = WorkflowRecord(run_id, organization, project.slug, workflow.slug, who, answers,
                                sorted(secret_answers), preset, RUNNING, _now(),
                                {step.name: kept.get(step.name) or StepState()
                                 for step in workflow.steps},
                                resumed_from=resuming.run_id if resuming is not None else "",
                                parent=parent.run_id if parent is not None else "",
                                parent_step=parent_step,
                                depth=parent.depth + 1 if parent is not None else 0,
                                inherited=dict(inherited or {}))
        self._save(record)
        everything = {**answers, **secret_answers}
        thread = threading.Thread(target=self._follow, args=(record, project, workflow, everything),
                                  daemon=True, name=f"workflow-{run_id}")
        thread.start()
        return run_id

    def cancel(self, organization: str, run_id: str, who: str) -> bool:
        """Stop a workflow run: its running steps are cancelled and nothing more starts."""
        record = self.record(organization, run_id)
        if record is None or record.state != RUNNING:
            return False
        with self._lock:
            self._cancel[run_id] = who
        return True

    def _follow(self, record: WorkflowRecord, project: Project, workflow: Workflow,
                answers: dict[str, Any]) -> None:
        with self._lock:
            self._live[record.run_id] = record
        try:
            self._loop(record, project, workflow, answers)
        except Exception:
            # A broken workflow run must still end, and say so.
            LOGGER.exception("Workflow run %s stopped unexpectedly", record.run_id)
            record.state, record.ended_at = FAILED, _now()
            self._save(record)
        finally:
            with self._lock:
                self._cancel.pop(record.run_id, None)
                self._live.pop(record.run_id, None)

    def _loop(self, record: WorkflowRecord, project: Project, workflow: Workflow,
              answers: dict[str, Any]) -> None:
        steps = record.steps
        while True:
            with self._lock:
                cancelled_by = self._cancel.get(record.run_id)
            if cancelled_by is not None:
                self._stop_all(record, cancelled_by)
                return
            changed = self._update_running(record) | self._update_approvals(record)
            states  = {name: step.state for name, step in steps.items()}
            routes  = {name: step.route for name, step in steps.items()}
            for step in workflow.steps:
                if steps[step.name].state != WAITING:
                    continue
                ready = readiness(step, states, routes)
                if ready is False:
                    steps[step.name] = StepState(NOT_NEEDED, ended=_now())
                    changed = True
                elif ready:
                    self._begin(record, project, workflow, step, answers)
                    changed = True
                states = {name: item.state for name, item in steps.items()}
                routes = {name: item.route for name, item in steps.items()}
            if changed:
                self._save(record)
            if all(state in ENDED for state in states.values()):
                record.state, record.ended_at = outcome_of(workflow, states), _now()
                self._save(record)
                if self.on_end is not None:
                    try:
                        self.on_end(record, workflow)
                    except Exception:  # Telling people never breaks a run's ending.
                        LOGGER.exception("Workflow run %s: its notifications failed",
                                         record.run_id)
                return
            time.sleep(LOOK_EVERY_S)

    def _begin(self, record: WorkflowRecord, project: Project, workflow: Workflow, step: Step,
               answers: dict[str, Any]) -> None:
        state = record.steps[step.name]
        state.started = _now()
        state.does    = does_of(step)
        # Conditions and switches never read the workflow's passwords: a switch with a case
        # per letter, or an error naming a value, would spell one out on the page.
        context = {"workflow": {name: value for name, value in answers.items()
                                if name not in record.secret_names},
                   "steps": {name: {"state": item.state, "route": item.route}
                             for name, item in record.steps.items()}}
        try:
            if step.when and not is_true(step.when, context):
                state.state, state.message = SKIPPED, "Its condition was false."
                state.ended = _now()
                return
            if step.action == "switch":
                value = evaluate(step.target, context)
                shown = "" if value is None else str(value)
                state.route = shown if shown in step.cases else DEFAULT_CASE
                state.state, state.message, state.ended = SUCCEEDED, f"Chose {state.route}.", _now()
                return
        except ConditionFailed as unreadable:
            state.state, state.message, state.ended = FAILED, str(unreadable), _now()
            return
        if step.action in ("email", "webhook"):
            # What {{ }} may read: the workflow's answers but never its passwords, and the
            # steps' states.
            readable = context
            if self.call_out is None:
                ok, said = False, "This server cannot send emails or webhooks."
            else:
                ok, said = self.call_out(record, step, readable)
            state.state, state.message, state.ended = (SUCCEEDED if ok else FAILED, said, _now())
            return
        if step.action == "approve":
            state.state = ASKING
            state.approval = {"by": list(step.approvers), "message": step.message,
                              "asked_at": time.time(), "wait": step.wait,
                              "when_late": step.when_late}
            state.message = f"Waiting for {', '.join(step.approvers)} to approve."
            return
        if step.action == "sync":
            state.state = RUNNING
            self._save(record)
            failed = self._files.sync_and_wait(record.organization, project)
            state.state, state.message, state.ended = (FAILED if failed else SUCCEEDED, failed,
                                                       _now())
            return
        # Earlier steps' values, the latest to end laid over the others.
        given = sorted((record.steps[name].ended, name) for name in upstream(workflow, step.name)
                       if record.steps[name].stats)
        handed = {**record.inherited,
                  **{key: value for _, name in given
                     for key, value in record.steps[name].stats.items()}}
        if step.action == "workflow":
            try:
                if self.start_child is None:
                    raise LaunchRefused("This server cannot run a workflow from a workflow.")
                state.run   = self.start_child(record, step, answers, handed)
                state.state = RUNNING
            except LaunchRefused as refused:
                state.state, state.message, state.ended = FAILED, str(refused), _now()
            return
        try:
            state.run   = self._launch(record, step, answers, handed)
            state.state = RUNNING
        except LaunchRefused as refused:
            state.state, state.message, state.ended = FAILED, str(refused), _now()

    def _update_running(self, record: WorkflowRecord) -> bool:
        changed = False
        for state in record.steps.values():
            if state.state != RUNNING or not state.run:
                continue
            if RUN_ID.match(state.run):
                changed |= self._update_child(record, state)
                continue
            run = self._runner.record(record.organization, state.run)
            if run is None or run.state in ("queued", "running"):
                continue
            state.state   = SUCCEEDED if run.state == FINISHED else \
                STOPPED if run.state == CANCELLED else FAILED
            state.message = run.message
            state.ended   = _now()
            if state.state != STOPPED:
                try:
                    state.stats, state.stats_withheld = handed_on(self._runner.run_dir / state.run)
                except (OSError, ValueError):
                    # A run that left no readable log hands nothing on.
                    state.stats, state.stats_withheld = {}, []
            changed = True
        return changed

    def _update_child(self, record: WorkflowRecord, state: StepState) -> bool:
        """A step running another workflow ends as that run ends, handing on what its steps
        handed on (the latest to end laid over the others)."""
        child = self.record(record.organization, state.run)
        if child is not None and child.state == RUNNING:
            return False
        if child is None:
            state.state, state.message = FAILED, "Its workflow run is gone."
        else:
            state.state   = SUCCEEDED if child.state == SUCCEEDED else \
                STOPPED if child.state == STOPPED else FAILED
            state.message = f"Its workflow run {child.state}."
            given = sorted((item.ended, name) for name, item in child.steps.items() if item.stats)
            state.stats = {key: value for _, name in given
                           for key, value in child.steps[name].stats.items()}
            state.stats_withheld = sorted({name for item in child.steps.values()
                                           for name in item.stats_withheld})
        state.ended = _now()
        return True

    def _update_approvals(self, record: WorkflowRecord) -> bool:
        """Settle approval steps that were answered, or whose time ran out."""
        changed = False
        with self._lock:
            for state in record.steps.values():
                if state.state != ASKING:
                    continue
                asked = state.approval
                decision = asked.get("decision")
                if decision is None and asked.get("wait") and asked.get("when_late") == "deny" \
                        and time.time() - asked["asked_at"] > asked["wait"] * 60:
                    asked.update(decision="denied", who=SYSTEM_WHO, at=_now(),
                                 reason=f"Nobody answered within {asked['wait']} minutes.")
                    decision = "denied"
                if decision is None:
                    continue
                own = " (their own run)" if asked.get("own") else ""
                if decision == "approved":
                    state.state, state.message = SUCCEEDED, f"Approved by {asked['who']}{own}."
                else:
                    reason = f": {asked['reason']}" if asked.get("reason") else "."
                    state.state, state.message = FAILED, f"Denied by {asked['who']}{reason}"
                state.ended = _now()
                changed = True
        return changed

    def pending(self, organization: str) -> list[tuple[WorkflowRecord, str]]:
        """Approval steps waiting for an answer in an organization's running workflows."""
        with self._lock:
            live = dict(self._live)
        return [(record, name) for record in live.values() if record.organization == organization
                for name, state in record.steps.items() if state.state == ASKING]

    def decide(self, organization: str, run_id: str, step: str, who: str, approved: bool,
               reason: str, own: bool) -> bool:
        """Answer an approval step. False when there is no such step waiting."""
        with self._lock:
            record = self._live.get(run_id)
            state  = record.steps.get(step) if record and record.organization == organization \
                else None
            if state is None or state.state != ASKING or state.approval.get("decision"):
                return False
            state.approval.update(decision="approved" if approved else "denied", who=who,
                                  reason=reason[:500], at=_now(), own=own)
        return True

    def _stop_all(self, record: WorkflowRecord, who: str) -> None:
        for state in record.steps.values():
            if state.state == RUNNING and state.run:
                if RUN_ID.match(state.run):
                    self.cancel(record.organization, state.run, who)
                else:
                    self._runner.cancel(record.organization, state.run, who)
                state.state, state.ended = STOPPED, _now()
            elif state.state in (WAITING, ASKING):
                if state.state == ASKING:
                    state.message = f"The run was cancelled by {who}."
                state.state, state.ended = NOT_NEEDED, _now()
        record.state, record.ended_at, record.cancelled_by = STOPPED, _now(), who
        self._save(record)


def record_view(record: WorkflowRecord) -> dict[str, Any]:
    """A workflow run as its page shows it."""
    return asdict(record)
