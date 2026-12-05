"""Web routes for workflows: the workflows a person may see, launching one, following its runs
and cancelling them. Steps are launched as the workflow's own: whoever may launch the workflow
may launch its steps, with only what each step's file sets and the template allows.
"""

# =============================================================================
# Imports
# =============================================================================

from http   import HTTPStatus
from typing import Any

from antsible.access            import WHOLE_ORGANIZATION, Thing, is_named
from antsible.activity          import who
from antsible.auth.identity     import Identity
from antsible.routes.auth       import Reply, problem
from antsible.config.model      import Organization, Project, Workflow
from antsible.config.references import find_template, find_workflow
from antsible.inventories       import credentials_for
from antsible.config.survey     import answers_problem, with_defaults
from antsible.config.workflows  import MAX_NESTING, fill_workflow
from antsible.routes.launch     import LaunchRoutes, fill_values, launch_values, \
                                                 question_view, value_problem
from antsible.routes.orgs     import NOT_FOUND
from antsible.running         import Launch, LaunchRefused
from antsible.workflow_engine import (ASKING, FAILED, INTERRUPTED, RUNNING, STOPPED,
                                      WorkflowEngine, WorkflowRecord, carried_over, record_view)

# How many answered approvals the approvals list carries.
MAX_DECIDED = 50
# The ended runs that can be resumed, besides one with a failed step that later steps handled.
RESUMABLE   = (FAILED, STOPPED, INTERRUPTED)


def resumable(record: WorkflowRecord, workflow: Workflow) -> bool:
    """Whether an ended run has something to run again: it failed, was stopped, or a step of
    it failed or was cancelled (even one a rescue step handled), and not every step is kept."""
    went_wrong = record.state in RESUMABLE or (record.state != RUNNING and any(
        step.state in (FAILED, STOPPED) for step in record.steps.values()))
    return went_wrong and len(carried_over(workflow, record)) < len(workflow.steps)


# =============================================================================
# Helpers
# =============================================================================

def current_step(record: WorkflowRecord) -> dict[str, Any] | None:
    """The step a workflow run is at: the first one going or waiting for an answer, or None
    when none is (not started, or ended)."""
    for name, state in record.steps.items():
        if state.state in (ASKING, RUNNING):
            return {"name": name, "state": state.state,
                    "waiting_for_approval": state.state == ASKING}
    return None


def thing_of(project: Project, workflow: Workflow) -> Thing:
    return Thing("workflow", workflow.name, project=project.name)


def workflow_view(project: Project, workflow: Workflow, can_launch: bool) -> dict[str, Any]:
    """A workflow as the Launch page lists it."""
    return {
        "kind"        : "workflow",
        "project"     : project.slug, "project_name": project.name,
        "slug"        : workflow.slug, "name": workflow.name,
        "description" : workflow.description, "group": list(workflow.group),
        "also_in"     : [list(group) for group in workflow.also_in],
        "survey"      : [question_view(question) for question in workflow.survey],
        "require_limit": workflow.require_limit,
        "presets"     : [{"slug": preset.slug, "label": preset.label, "answers": preset.answers,
                          "values": {}} for preset in workflow.presets.values()],
        "steps"       : [{"name": step.name, "action": step.action, "target": step.target,
                          "after": step.after, "join": step.join, "when": step.when,
                          "cases": list(step.cases), "values": step.values,
                          "answers": step.answers, "preset": step.preset,
                          "approvers": list(step.approvers),
                          "message": step.message, "wait": step.wait,
                          "when_late": step.when_late, "call": step.call}
                         for step in workflow.steps],
        "notify"      : workflow.notify,
        "file"        : workflow.file,
        "webhook"     : workflow.webhook,
        "layout"      : {name: list(point) for name, point in workflow.layout.items()},
        "notes"       : [{"name": note.name, "text": note.text,
                          "at": list(note.at) if note.at else None} for note in workflow.notes],
        "split"       : workflow.file.endswith(".d/workflow.yml"),
        "can_launch"  : can_launch,
    }


# =============================================================================
# Core Logic
# =============================================================================

class WorkflowRoutes:
    """Answers workflow requests; the server only passes them on."""

    def __init__(self, launches: LaunchRoutes, state_dir: Any) -> None:
        self.launches = launches
        self.orgs     = launches.orgs
        self.engine   = WorkflowEngine(state_dir, launches.runner, launches.runner.files,
                                       self._launch_step)
        self.engine.start_child = self._start_child

    # -- finding --------------------------------------------------------------

    def _organization(self, person: Identity | None, slug: Any) -> Organization | None:
        return self.launches.organization_for(person, slug)

    def _workflow(self, person: Identity | None, body: dict[str, Any], action: str,
                  ) -> tuple[Organization, Project, Workflow] | Reply:
        organization = self._organization(person, body.get("org"))
        project      = organization.projects.get(body.get("project", "")) if organization else None
        workflow     = project.workflows.get(body.get("workflow", "")) if project else None
        if organization is None or project is None or workflow is None:
            return problem(NOT_FOUND, HTTPStatus.NOT_FOUND)
        if not self.orgs.allows(organization, person, action, thing_of(project, workflow)):
            self.orgs.activity.record(organization.slug, who(person), "refused",
                                      thing=f"workflow:{project.name}/{workflow.name}")
            return problem(NOT_FOUND, HTTPStatus.NOT_FOUND)
        return organization, project, workflow

    def workflows_of(self, person: Identity | None, slug: str) -> Reply:
        """Every workflow a person may see in an organization."""
        organization = self._organization(person, slug)
        if organization is None:
            return problem(NOT_FOUND, HTTPStatus.NOT_FOUND)
        listed = []
        for project in sorted(organization.projects.values(), key=lambda item: item.name.lower()):
            for workflow in sorted(project.workflows.values(), key=lambda item: item.name.lower()):
                thing = thing_of(project, workflow)
                if self.orgs.allows(organization, person, "workflow.view", thing):
                    listed.append({**workflow_view(project, workflow, self.orgs.allows(
                        organization, person, "workflow.launch", thing)),
                        "can_edit": self.orgs.is_admin(person) or self.orgs.allows(
                            organization, person, "config.edit", thing)})
        return Reply(listed)

    # -- launching ------------------------------------------------------------

    def launch(self, person: Identity | None, _age: float | None, body: dict[str, Any]) -> Reply:
        """Start a workflow run."""
        found = self._workflow(person, body, "workflow.launch")
        if isinstance(found, Reply):
            return found
        organization, project, workflow = found
        given = body.get("answers") or {}
        if not isinstance(given, dict) or any(workflow.question(name) is None for name in given):
            return problem("These answers do not fit this workflow's survey.",
                           HTTPStatus.UNPROCESSABLE_ENTITY)
        return self._start(person, organization, project, workflow, given,
                           body.get("preset") or "")

    def _start(self, person: Identity | None, organization: Organization, project: Project,
               workflow: Workflow, given: dict[str, Any], preset: Any,
               resuming: WorkflowRecord | None = None) -> Reply:
        """Check a workflow run's answers and start it, or resume an ended one."""
        answers = with_defaults(workflow.survey, given)
        wrong   = answers_problem(workflow.survey, answers)
        if wrong:
            return problem(wrong, HTTPStatus.UNPROCESSABLE_ENTITY)
        if preset and preset not in workflow.presets:
            return problem("There is no such preset.", HTTPStatus.UNPROCESSABLE_ENTITY)
        secrets = {name: value for name, value in answers.items()
                   if (question := workflow.question(name)) is not None
                   and question.type == "password"}
        kept    = {name: value for name, value in answers.items() if name not in secrets}

        # The answers typed, checked against the secrets the steps' runs would mask.
        def step_secrets() -> list[str]:
            names: list[str] = []
            for step in workflow.steps:
                target = find_template(organization, project, step.target) \
                    if step.action == "run" else None
                if target is not None:
                    names += [*target[1].credentials,
                              *credentials_for(organization, target[1].inventories)]
            return self.launches.runner.secret_values(organization.slug, sorted(set(names)))
        refused = self.launches.probe_check(
            organization.slug, person, {name: given[name] for name in given if name in kept},
            step_secrets, f"workflow:{project.name}/{workflow.name}")
        if refused is not None:
            return refused
        run_id  = self.engine.start(organization.slug, project, workflow, who(person), kept,
                                    secrets, preset, resuming)
        detail  = f"run {run_id}" + (f", resuming {resuming.run_id}" if resuming else "")
        self.orgs.activity.record(organization.slug, who(person), "workflow.launch",
                                  thing=f"workflow:{project.name}/{workflow.name}",
                                  detail=detail)
        return Reply({"run": run_id}, HTTPStatus.ACCEPTED)

    def _may_resume(self, organization: Organization, person: Identity | None,
                    record: WorkflowRecord, project: Project, workflow: Workflow) -> bool:
        """Who may resume a run: whoever started it, or someone who may edit the workflow
        (launching it is needed too, and checked first)."""
        return record.who == who(person) or self.orgs.is_admin(person) or self.orgs.allows(
            organization, person, "config.edit", thing_of(project, workflow))

    def resume(self, person: Identity | None, _age: float | None, body: dict[str, Any]) -> Reply:
        """Start an ended workflow run again from where it went wrong: the steps that went well
        are kept (with their runs, answers to approvals and values handed on), the rest run.
        Its answers are kept too, but never its passwords: those are given again."""
        organization = self._organization(person, body.get("org"))
        run_id       = body.get("run")
        record = (self.engine.record(organization.slug, run_id)
                  if organization and isinstance(run_id, str) else None)
        if organization is None or record is None:
            return problem(NOT_FOUND, HTTPStatus.NOT_FOUND)
        found = self._workflow(person, {"org": organization.slug, "project": record.project,
                                        "workflow": record.workflow}, "workflow.launch")
        if isinstance(found, Reply):
            return found
        _, project, workflow = found
        if not self._may_resume(organization, person, record, project, workflow):
            return problem("Only whoever started this run, or someone who may edit the "
                           "workflow, may resume it.", HTTPStatus.FORBIDDEN)
        if not resumable(record, workflow):
            return problem("Only a run that has ended with a step that failed or was cancelled "
                           "can be resumed.", HTTPStatus.CONFLICT)
        typed = body.get("answers") or {}
        asked = [name for name in record.secret_names if workflow.question(name) is not None]
        if not isinstance(typed, dict) or set(typed) - set(asked):
            return problem("Only the run's password answers are given again.",
                           HTTPStatus.UNPROCESSABLE_ENTITY)
        missing = [name for name in asked if not typed.get(name)]
        if missing:
            return problem(f"Give the password answers again: {', '.join(missing)}.",
                           HTTPStatus.UNPROCESSABLE_ENTITY)
        # Answers to questions the workflow no longer asks are left behind.
        given = {name: value for name, value in record.answers.items()
                 if workflow.question(name) is not None}
        return self._start(person, organization, project, workflow, {**given, **typed},
                           record.preset, resuming=record)

    def _launch_step(self, record: WorkflowRecord, step: Any, answers: dict[str, Any],
                     handed: dict[str, Any]) -> str:
        """Start one step's run, as the person who launched the workflow. What earlier steps
        handed on (set_stats) is laid over the template's variables and under the step's own,
        only for a template that lets variables be set at launch: a playbook's output never
        changes a template whose author did not open it to changes."""
        organization = self.orgs.watcher.config.organizations.get(record.organization)
        project      = organization.projects.get(record.project) if organization else None
        found        = find_template(organization, project, step.target) \
            if organization is not None and project is not None else None
        if organization is None or found is None:
            raise LaunchRefused(f"The template “{step.target}” is no longer in the config.")
        target_project, template = found
        # A preset gives values and answers first; the step's own are laid over them.
        preset = template.presets.get(step.preset) if step.preset else None
        if step.preset and preset is None:
            raise LaunchRefused(f"{template.name} has no preset “{step.preset}” any more.")
        given_values  = {**(preset.values if preset else {}), **step.values}
        given_answers = {**(preset.answers if preset else {}), **step.answers}
        asked  = fill_workflow(given_values, answers) or None
        values = launch_values(template, asked)
        if isinstance(values, str):
            raise LaunchRefused(values)
        if handed:
            state = record.steps[step.name]
            wrong = value_problem("vars", handed)
            if "vars" not in template.ask:
                state.not_received = sorted(handed)
                state.not_received_why = f"{template.name} does not let variables be set at launch"
            elif wrong:
                state.not_received, state.not_received_why = sorted(handed), wrong.rstrip(".")
            else:
                own = (asked or {}).get("vars") or {}
                values["vars"] = {**template.vars, **handed,
                                  **(own if isinstance(own, dict) else {})}
        split = self.launches.check_answers(organization, target_project, template,
                                           fill_workflow(given_answers, answers))
        if isinstance(split, str):
            raise LaunchRefused(split)
        kept, secrets = split
        values = fill_values(values, template, target_project, kept, record.who)
        if isinstance(values, str):
            raise LaunchRefused(values)
        workflow = project.workflows.get(record.workflow) if project is not None else None
        if workflow is not None and workflow.require_limit and not values["limit"].strip():
            raise LaunchRefused(f"{workflow.name} needs a limit on every step, and the "
                                f"{step.name} step has none.")
        launch = Launch(organization.slug, target_project, template, record.who, values["limit"],
                        tuple(values["tags"]), tuple(values["skip_tags"]), values["check"],
                        values["diff"], values["verbosity"], values["vars"], kept, secrets,
                        step.preset, {"workflow_run": record.run_id, "step": step.name})
        return self.launches.runner.launch(launch)

    def _start_child(self, record: WorkflowRecord, step: Any, answers: dict[str, Any],
                     handed: dict[str, Any]) -> str:
        """Start the workflow a step runs, as the person who launched this one, with the step's
        answers ({{ workflow.name }} filled in from this run's) checked against its survey."""
        organization = self.orgs.watcher.config.organizations.get(record.organization)
        project      = organization.projects.get(record.project) if organization else None
        found        = find_workflow(organization, project, step.target) \
            if organization is not None and project is not None else None
        if organization is None or found is None:
            raise LaunchRefused(f"The workflow “{step.target}” is no longer in the config.")
        if record.depth + 1 >= MAX_NESTING:
            raise LaunchRefused(f"Workflows run workflows at most {MAX_NESTING} deep.")
        child_project, child = found
        given = fill_workflow(dict(step.answers), answers) or {}
        given = {name: value for name, value in given.items() if value is not None}
        full  = with_defaults(child.survey, given)
        wrong = answers_problem(child.survey, full)
        if wrong:
            raise LaunchRefused(f"{child.name}: {wrong}")
        secret = {name for name in full if (question := child.question(name)) is not None
                  and question.type == "password"}
        kept   = {name: value for name, value in full.items() if name not in secret}
        return self.engine.start(organization.slug, child_project, child, record.who, kept,
                                 {name: full[name] for name in secret}, "", parent=record,
                                 parent_step=step.name, inherited=handed)

    # -- following ------------------------------------------------------------

    def runs_of(self, person: Identity | None, slug: str) -> Reply:
        """The organization's workflow runs the person may see, newest first."""
        organization = self._organization(person, slug)
        if organization is None:
            return problem(NOT_FOUND, HTTPStatus.NOT_FOUND)
        shown = []
        for record in self.engine.records(organization.slug):
            project  = organization.projects.get(record.project)
            workflow = project.workflows.get(record.workflow) if project else None
            if project is None or workflow is None:
                continue
            if self.orgs.allows(organization, person, "workflow.view", thing_of(project, workflow)):
                shown.append({"id": record.run_id, "workflow": workflow.name,
                              "project_name": project.name, "state": record.state,
                              "started": record.started_at, "ended": record.ended_at,
                              "who": record.who, "project": record.project,
                              "workflow_slug": record.workflow,
                              "step": current_step(record)})
        return Reply(shown)

    def run_of(self, person: Identity | None, slug: str, run_id: str) -> Reply:
        """One workflow run, with its workflow's steps so the page can draw the graph."""
        organization = self._organization(person, slug)
        record = self.engine.record(organization.slug, run_id) if organization else None
        if organization is None or record is None:
            return problem(NOT_FOUND, HTTPStatus.NOT_FOUND)
        found = self._workflow(person, {"org": organization.slug, "project": record.project,
                                        "workflow": record.workflow}, "workflow.view")
        if isinstance(found, Reply):
            return found
        _, project, workflow = found
        thing = thing_of(project, workflow)
        # For each approval still waiting: whether this person may answer it here, and whether
        # it is their own run (which someone else must approve).
        answers = {}
        for name, state in record.steps.items():
            if state.state == ASKING:
                may, own = self._may_answer(organization, person, record, name)
                answers[name] = {"may": may, "own": own}
        return Reply({**record_view(record),
                      "definition": workflow_view(project, workflow, False),
                      "can_answer": answers,
                      "can_resume": resumable(record, workflow) and self.orgs.allows(
                                        organization, person, "workflow.launch", thing)
                                    and self._may_resume(organization, person, record, project,
                                                         workflow),
                      # The password questions resuming asks again.
                      "asks_again": [name for name in record.secret_names
                                     if workflow.question(name) is not None],
                      "can_cancel": self.orgs.allows(organization, person, "run.cancel", thing),
                      "can_delete": self.orgs.allows(organization, person, "run.delete", thing)})

    def delete(self, person: Identity | None, _age: float | None, body: dict[str, Any]) -> Reply:
        """Remove a finished workflow run's record. A run of a workflow no longer in the config
        needs run.delete on the whole organization."""
        organization = self._organization(person, body.get("org"))
        run_id       = body.get("run")
        record = (self.engine.record(organization.slug, run_id)
                  if organization and isinstance(run_id, str) else None)
        if organization is None or record is None:
            return problem(NOT_FOUND, HTTPStatus.NOT_FOUND)
        project  = organization.projects.get(record.project)
        workflow = project.workflows.get(record.workflow) if project else None
        thing    = thing_of(project, workflow) if project and workflow else WHOLE_ORGANIZATION
        if not self.orgs.allows(organization, person, "run.delete", thing):
            self.orgs.activity.record(organization.slug, who(person), "refused",
                                      thing=f"workflow-run:{record.run_id}")
            return problem(NOT_FOUND, HTTPStatus.NOT_FOUND)
        if not self.engine.forget(organization.slug, record.run_id):
            return problem("This workflow run is still going; cancel it first.",
                           HTTPStatus.CONFLICT)
        self.orgs.activity.record(organization.slug, who(person), "run.delete",
                                  thing=f"workflow-run:{record.run_id}")
        return Reply({"deleted": record.run_id})

    # -- approvals ------------------------------------------------------------

    def decided_of(self, organization: Organization, person: Identity | None,
                   ) -> list[dict[str, Any]]:
        """The approvals answered lately in workflows the person may see, newest first."""
        found = []
        for record in self.engine.records(organization.slug):
            project  = organization.projects.get(record.project)
            workflow = project.workflows.get(record.workflow) if project else None
            if project is None or workflow is None or not self.orgs.allows(
                    organization, person, "workflow.view", thing_of(project, workflow)):
                continue
            for name, state in record.steps.items():
                asked = state.approval
                if state.state == ASKING or not asked.get("decision"):
                    continue
                found.append({"run": record.run_id, "step": name, "workflow": workflow.name,
                              "project": project.name, "decision": asked["decision"],
                              "by": asked.get("who", ""), "at": asked.get("at", ""),
                              "reason": asked.get("reason", ""),
                              "message": asked.get("message", ""), "own": bool(asked.get("own"))})
        found.sort(key=lambda item: str(item["at"]), reverse=True)
        return found[:MAX_DECIDED]

    def _may_answer(self, organization: Organization, person: Identity | None,
                    record: WorkflowRecord, step: str) -> tuple[bool, bool]:
        """Whether a person may answer an approval step, and whether it is their own run.
        Approvers are named on the step; nobody approves a run they started unless they are
        an administrator or the organization allows it."""
        asked = record.steps[step].approval
        if person is None and not self.orgs.requires_sign_in(person):
            return True, False   # With sign-in off there is one user, who answers everything.
        if not is_named(organization, tuple(asked.get("by", ())), person):
            return False, False
        if person is not None and person.scope is not None:
            # Through an API token, an approver answers only where the token may run the
            # workflow: a token made to view, or for other templates, never approves.
            project  = organization.projects.get(record.project)
            workflow = project.workflows.get(record.workflow) if project else None
            if project is None or workflow is None or not self.orgs.allows(
                    organization, person, "workflow.launch", thing_of(project, workflow)):
                return False, False
        own   = record.who == who(person)
        admin = self.orgs.is_admin(person) or self.orgs.allows(
            organization, person, "organization.admin", WHOLE_ORGANIZATION)
        return (not own or admin or organization.self_approval), own

    def approvals_of(self, person: Identity | None, slug: str) -> Reply:
        """The approvals waiting in an organization's running workflows that a person may see,
        each saying whether they may answer it."""
        organization = self._organization(person, slug)
        if organization is None:
            return problem(NOT_FOUND, HTTPStatus.NOT_FOUND)
        listed = []
        for record, step in self.engine.pending(organization.slug):
            project  = organization.projects.get(record.project)
            workflow = project.workflows.get(record.workflow) if project else None
            if project is None or workflow is None or not self.orgs.allows(
                    organization, person, "workflow.view", thing_of(project, workflow)):
                continue
            asked = record.steps[step].approval
            may, own = self._may_answer(organization, person, record, step)
            listed.append({"run": record.run_id, "step": step, "workflow": workflow.name,
                           "project": project.name, "who": record.who,
                           # Tells apart two runs of one workflow waiting at the same step.
                           "started": record.started_at,
                           "message": asked.get("message", ""), "by": asked.get("by", []),
                           "asked_at": asked.get("asked_at"), "wait": asked.get("wait"),
                           "when_late": asked.get("when_late"), "can_answer": may,
                           "own": own})
        return Reply({"approvals": listed, "decided": self.decided_of(organization, person)})

    def decide(self, person: Identity | None, _age: float | None, body: dict[str, Any]) -> Reply:
        """Approve or deny an approval step, with an optional reason."""
        organization = self._organization(person, body.get("org"))
        run_id, step = body.get("run"), body.get("step")
        record = (self.engine.record(organization.slug, run_id)
                  if organization and isinstance(run_id, str) else None)
        if organization is None or record is None or not isinstance(step, str) \
                or step not in record.steps or not isinstance(body.get("approve"), bool):
            return problem(NOT_FOUND, HTTPStatus.NOT_FOUND)
        live = next((found for found, name in self.engine.pending(organization.slug)
                     if found.run_id == run_id and name == step), None)
        if live is None:
            return problem("That approval is no longer waiting.", HTTPStatus.CONFLICT)
        may, own = self._may_answer(organization, person, live, step)
        if not may:
            self.orgs.activity.record(organization.slug, who(person), "refused",
                                      thing=f"approval:{record.workflow}/{step}")
            return problem("You may not answer this approval." if not own else
                           "You started this run, so someone else must approve it.",
                           HTTPStatus.FORBIDDEN)
        given  = body.get("reason")
        reason = given if isinstance(given, str) else ""
        if not self.engine.decide(organization.slug, record.run_id, step, who(person),
                                  body["approve"], reason, own):
            return problem("That approval is no longer waiting.", HTTPStatus.CONFLICT)
        action = "approval.approved" if body["approve"] else "approval.denied"
        self.orgs.activity.record(organization.slug, who(person), action,
                                  thing=f"workflow:{record.project}/{record.workflow}",
                                  detail=f"step {step}{' (approved own run)' if own else ''}"
                                         f"{': ' + reason[:300] if reason else ''}")
        return Reply({"decided": step})

    def cancel(self, person: Identity | None, _age: float | None, body: dict[str, Any]) -> Reply:
        """Stop a workflow run and its running steps."""
        organization = self._organization(person, body.get("org"))
        run_id       = body.get("run")
        record = (self.engine.record(organization.slug, run_id)
                  if organization and isinstance(run_id, str) else None)
        if organization is None or record is None:
            return problem(NOT_FOUND, HTTPStatus.NOT_FOUND)
        found = self._workflow(person, {"org": organization.slug, "project": record.project,
                                        "workflow": record.workflow}, "run.cancel")
        if isinstance(found, Reply):
            return found
        if not self.engine.cancel(organization.slug, record.run_id, who(person)):
            return problem("This workflow run has already ended.", HTTPStatus.CONFLICT)
        self.orgs.activity.record(organization.slug, who(person), "workflow.cancel",
                                  thing=f"workflow:{found[1].name}/{found[2].name}",
                                  detail=f"run {record.run_id}")
        return Reply({"cancelling": record.run_id})
