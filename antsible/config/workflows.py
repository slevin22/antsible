"""Workflows' files: named steps that run templates, other workflows or sync the project,
each saying what it waits for. Checked as a whole when loaded: steps named in ``after`` exist,
nothing waits on itself in a loop, and ``{{ workflow.name }}`` names a question of the
workflow's survey.

A workflow is ``workflows/<name>.yml`` or a folder ``workflows/<name>.d/`` holding
``workflow.yml`` with ``steps.d/`` (one step per file), ``survey.d/`` and ``presets.d/``.
"""

# =============================================================================
# Imports
# =============================================================================

import re

from typing import Any

from antsible.conditions        import expression_problem
from antsible.config.kinds      import (DESCRIPTION, NAME, NOTIFY, PRINCIPAL, RECIPIENT,
                                        TAG, VARIABLE, WEBHOOK)
from antsible.config.model      import Note, Preset, Question, Step, Workflow
from antsible.config.schema     import (Choice, Flag, ListOf, MapOf, Plain, Problem,
                                        Record, Spec, Text, Whole)
from antsible.config.survey     import (PRESET, QUESTION, presets_of, questions_of,
                                        survey_fits)
from antsible.config.yaml_lines import Path


# =============================================================================
# Constants
# =============================================================================

STEP_NAME   = r"[a-z0-9][a-z0-9_-]{0,40}"
OUTCOMES    = ("succeeded", "failed", "finished")
ACTIONS     = ("run", "workflow", "sync", "switch", "approve", "email", "webhook")
# How deep workflows may run workflows: a workflow, one it runs, one that runs, and so on.
MAX_NESTING = 5
# How many workflow runs one launch may lead to, counting every step that runs a workflow, all
# the way down: a workflow of many such steps, each of many more, would otherwise start
# thousands at once.
MAX_RUNS_FROM_ONE = 50
# What an approval that nobody answers in time does.
WHEN_LATE   = ("deny", "wait")
DEFAULT_CASE = "default"
JOINS       = ("all", "any")
MAX_STEPS   = 100
STEP_VALUES = ("limit", "tags", "skip_tags", "check", "diff", "verbosity", "vars")

# ``{{ workflow.name }}`` in a step's values is filled with the workflow's answer.
WORKFLOW_REFERENCE = re.compile(r"\{\{\s*workflow\.([A-Za-z_][A-Za-z0-9_]*)\s*\}\}")


# =============================================================================
# Types
# =============================================================================

class After(Spec):
    """What a step waits for: a step, a list of steps, or steps mapped to an outcome."""

    def check(self, value: Any, path: Path) -> list[Problem]:
        name = Text(STEP_NAME, "a step's name")
        if isinstance(value, str):
            return name.check(value, path)
        if isinstance(value, list):
            return ListOf(name, allow_single=False).check(value, path)
        if isinstance(value, dict):
            return MapOf(name, Text(r"[A-Za-z0-9_.:-]{1,60}", "an outcome")).check(value, path)
        return [Problem(path, f"This should be {self.describe()}.")]

    def describe(self) -> str:
        return "a step, a list of steps, or steps with an outcome such as succeeded or failed"


# =============================================================================
# Helpers
# =============================================================================

def after_of(value: Any) -> dict[str, str]:
    """``after`` as step names mapped to the outcome each must reach."""
    if value is None:
        return {}
    if isinstance(value, str):
        return {value: "succeeded"}
    if isinstance(value, list):
        return dict.fromkeys(value, "succeeded")
    return dict(value)


def one_action(value: dict[str, Any], path: Path) -> list[Problem]:
    """A step runs a template, syncs the project, or chooses a branch with ``switch``."""
    actions = [name for name in ACTIONS if name in value]
    if len(actions) != 1:
        return [Problem(path, "Give a step one of “run” (a template), “workflow” (another "
                              "workflow), “sync: project”, “switch” (an expression with "
                              "“cases”), “approve” (who may approve it), “email” or “webhook”.")]
    if actions != ["run"] and any(name in value for name in (*STEP_VALUES, "preset")):
        return [Problem(path, "Only a step that runs a template takes launch values or a preset.")]
    if actions not in (["run"], ["workflow"]) and "answers" in value:
        return [Problem(path, "Only a step that runs a template or a workflow takes answers.")]
    if (actions == ["switch"]) != ("cases" in value):
        return [Problem(path, "A switch needs “cases”, and only a switch has them.")]
    if actions != ["approve"] and any(name in value for name in ("message", "wait", "when_late")):
        return [Problem(path, "Only an approval takes “message”, “wait” and “when_late”.")]
    webhook = value.get("webhook")
    if isinstance(webhook, dict) and "credential" in webhook \
            and str(webhook.get("url", "")).startswith("http://"):
        return [Problem((*path, "webhook", "url"), "A webhook that sends a credential needs an "
                                                   "https:// address, so the token is never "
                                                   "sent in the clear.")]
    if "default" in value.get("cases", []):
        return [Problem((*path, "cases"), "“default” is always a case; leave it out.")]
    return []


def is_workflow_reference(value: Any) -> bool:
    """Whether a value is one workflow answer, whole: the only way a password reaches a step."""
    return isinstance(value, str) and WORKFLOW_REFERENCE.fullmatch(value.strip()) is not None


def references_to_workflow(value: Any) -> list[str]:
    """The workflow answers a step's values name."""
    if isinstance(value, str):
        return WORKFLOW_REFERENCE.findall(value)
    if isinstance(value, list):
        return [name for item in value for name in references_to_workflow(item)]
    if isinstance(value, dict):
        return [name for item in value.values() for name in references_to_workflow(item)]
    return []


def fill_workflow(value: Any, answers: dict[str, Any]) -> Any:
    """A step's value with ``{{ workflow.name }}`` filled in. A value that is only a reference
    takes the answer as it is, so lists and numbers keep their type."""
    if isinstance(value, str):
        whole = WORKFLOW_REFERENCE.fullmatch(value.strip())
        if whole:
            return answers.get(whole.group(1))
        def answer(match: re.Match[str]) -> str:
            found = answers.get(match.group(1), "")
            return ",".join(map(str, found)) if isinstance(found, list) else str(found)
        return WORKFLOW_REFERENCE.sub(answer, value)
    if isinstance(value, list):
        return [fill_workflow(item, answers) for item in value]
    if isinstance(value, dict):
        return {name: fill_workflow(item, answers) for name, item in value.items()}
    return value


def _loop_in(steps: dict[str, dict[str, str]]) -> list[str] | None:
    """A loop of steps waiting on each other, or ``None``."""
    state: dict[str, str] = {}

    def visit(name: str, trail: list[str]) -> list[str] | None:
        if state.get(name) == "done":
            return None
        if state.get(name) == "open":
            return [*trail[trail.index(name):], name]
        state[name] = "open"
        for before in steps.get(name, {}):
            found = visit(before, [*trail, name])
            if found:
                return found
        state[name] = "done"
        return None

    for name in steps:
        found = visit(name, [])
        if found:
            return found
    return None


def workflow_fits(value: dict[str, Any], path: Path) -> list[Problem]:
    """Checks across a workflow: its survey, what steps wait for, loops and references."""
    steps    = value.get("steps", {})
    problems = survey_fits(value, path)
    if not steps:
        problems.append(Problem((*path, "steps"), "A workflow needs at least one step."))
    if len(steps) > MAX_STEPS:
        problems.append(Problem((*path, "steps"), f"A workflow has at most {MAX_STEPS} steps."))
    questions = set(value.get("survey", {}))
    problems += [Problem((*path, "survey", name, "options"),
                         "A workflow's survey takes a fixed list of options for now.")
                 for name, question in value.get("survey", {}).items()
                 if isinstance(question.get("options"), dict)]
    waits     = {name: after_of(step.get("after")) for name, step in steps.items()}
    for name, step in steps.items():
        for before in waits[name]:
            if before not in steps or before == name:
                problems.append(Problem((*path, "steps", name, "after"),
                                        f"“{before}” is not another step of this workflow."))
        for asked in references_to_workflow({key: step.get(key) for key in
                                             (*STEP_VALUES, "answers") if key in step}):
            if asked not in questions:
                problems.append(Problem((*path, "steps", name),
                                        f"“workflow.{asked}” is not a question of this "
                                        f"workflow's survey."))
    for name, step in steps.items():
        for field_name in ("when", "switch"):
            if field_name in step:
                wrong = expression_problem(step[field_name])
                if wrong:
                    problems.append(Problem((*path, "steps", name, field_name), wrong))
        for before, wanted in waits[name].items():
            other = steps.get(before)
            if other is None:
                continue
            allowed = ((*other["cases"], DEFAULT_CASE, "finished") if "switch" in other
                       else OUTCOMES)
            if wanted not in allowed:
                problems.append(Problem((*path, "steps", name, "after", before),
                                        f"“{before}” ends with one of {', '.join(allowed)}, "
                                        f"not “{wanted}”."))
    for name, point in value.get("layout", {}).items():
        if name not in steps:
            problems.append(Problem((*path, "layout", name), f"There is no step “{name}”."))
        elif len(point) != 2:
            problems.append(Problem((*path, "layout", name), "A place is [x, y]."))
    problems += [Problem((*path, "notes", name, "at"), "A place is [x, y].")
                 for name, note in value.get("notes", {}).items()
                 if "at" in note and len(note["at"]) != 2]
    if not problems:
        loop = _loop_in(waits)
        if loop:
            problems.append(Problem((*path, "steps", loop[0], "after"),
                                    f"These steps wait on each other: {' → '.join(loop)}."))
    return problems


# =============================================================================
# Specs
# =============================================================================

STEP_TAG = Text(rf"{TAG.pattern}|\{{\{{\s*workflow\.[A-Za-z_][A-Za-z0-9_]*\s*\}}\}}",
                "a tag, or {{ workflow.name }}")

STEP = Record(
    fields = {
        "run"      : Text(r"(?:[a-z0-9][a-z0-9_-]{0,62}/)?[^/\n]{1,120}",
                          "a template in this project, or project/template"),
        # Another workflow, run as one step: it ends as that workflow run ends.
        "workflow" : Text(r"(?:[a-z0-9][a-z0-9_-]{0,62}/)?[^/\n]{1,120}",
                          "a workflow in this project, or project/workflow"),
        "sync"     : Choice(("project",)),
        "switch"   : Text(max_length=500),
        "cases"    : ListOf(Text(r"[A-Za-z0-9_.:-]{1,60}", "a case: letters, digits, . : _ -"),
                            allow_single=False),
        "when"     : Text(max_length=500),
        "after"    : After(),
        "join"     : Choice(JOINS),
        "limit"    : Text(r"[^\n]*", "hosts or groups, separated by commas", 500),
        "tags"     : ListOf(STEP_TAG),
        "skip_tags": ListOf(STEP_TAG),
        "check"    : Flag(),
        "diff"     : Flag(),
        "verbosity": Whole(0, 4),
        "vars"     : MapOf(VARIABLE, Plain()),
        "answers"  : MapOf(VARIABLE, Plain()),
        "preset"   : Text(r"[a-z0-9][a-z0-9_-]{0,62}", "one of the template's presets"),
        # An approval: who may answer it (people, groups or teams), what they are asked, and
        # how long it waits.
        "approve"  : ListOf(PRINCIPAL),
        # An email: who to, its subject and text, each may hold {{ workflow.name }} and
        # {{ steps.name.state }}. Addresses must be ones the organization allows.
        "email"    : Record(fields={"to": ListOf(RECIPIENT), "subject": Text(max_length=200),
                                    "text": Text(max_length=20000)},
                            required=frozenset({"to", "subject"})),
        # A webhook: a request to an address, with an optional JSON body whose text may hold
        # {{ }}, and a credential (a token) sent as its bearer authorization.
        "webhook"  : Record(fields={"url": Text(r"https?://[^\s{}/?#]{1,253}(?:[/?#]\S{0,2000})?",
                                                    "an https:// address; {{ }} may fill in its "
                                                    "path and query, never its host"),
                                    "method": Choice(("POST", "PUT", "PATCH", "GET")),
                                    "body": Plain(),
                                    "credential": Text(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,62}",
                                                       "a credential's name")},
                            required=frozenset({"url"})),
        "message"  : Text(max_length=1000),
        "wait"     : Whole(1, 43200),
        "when_late": Choice(WHEN_LATE),
    },
    checks = (one_action,),
)

# Where a step or note sits in the builder's drawing: [x, y]. Only how it looks, never what runs.
POINT = ListOf(Whole(-100000, 100000), allow_single=False)

NOTE = Record(
    fields   = {"text": Text(max_length=2000), "at": POINT},
    required = frozenset({"text"}),
)

WORKFLOW_FILE = Record(
    fields   = {
        "name"       : NAME,
        "description": DESCRIPTION,
        "group"      : Text(r"[^/\n]{1,60}(?:/[^/\n]{1,60}){0,5}",
                            "group names separated by “/”, such as Deploys / Web"),
        "steps"      : MapOf(Text(STEP_NAME, "a step name: lowercase letters, digits, - and _"),
                             STEP),
        "survey"     : MapOf(VARIABLE, QUESTION),
        "presets"    : MapOf(Text(r"[a-z0-9][a-z0-9_-]{0,62}", "a preset name"), PRESET),
        "layout"     : MapOf(Text(STEP_NAME, "a step's name"), POINT),
        "notes"      : MapOf(Text(r"[a-z0-9][a-z0-9_-]{0,40}", "a note's name"), NOTE),
        "notify"     : NOTIFY,
        "webhook"    : WEBHOOK,
        # Every step that runs a template needs a limit.
        "require_limit": Flag(),
    },
    required = frozenset({"name"}),
)


# =============================================================================
# Building
# =============================================================================

def survey_and_presets(value: dict[str, Any]) -> tuple[tuple[Question, ...], dict[str, Preset]]:
    """A workflow's questions and presets, built as a template's are."""
    return questions_of(value.get("survey", {})), presets_of(value.get("presets", {}))


def workflow_of(slug: str, relative: str, value: dict[str, Any]) -> Workflow:
    """A checked workflow file's values as a Workflow."""
    steps = tuple(
        Step(name    = name,
             action  = next(action for action in ACTIONS if action in step),
             target  = step.get("run", step.get("workflow", step.get("switch", ""))),
             after   = after_of(step.get("after")),
             join    = step.get("join", "all"),
             values  = {key: step[key] for key in STEP_VALUES if key in step},
             answers = dict(step.get("answers", {})),
             preset  = step.get("preset", ""),
             when    = step.get("when", ""),
             cases   = tuple(step.get("cases", ())),
             approvers = tuple(step.get("approve", ()) if isinstance(step.get("approve"), list)
                               else ([step["approve"]] if "approve" in step else [])),
             message   = step.get("message", ""),
             wait      = step.get("wait"),
             when_late = step.get("when_late", "deny"),
             call      = dict(step.get("email") or step.get("webhook") or {}))
        for name, step in value.get("steps", {}).items())
    survey, presets = survey_and_presets(value)
    layout = {name: (point[0], point[1]) for name, point in value.get("layout", {}).items()}
    notes  = tuple(Note(name, note["text"], tuple(note["at"]) if "at" in note else None)
                   for name, note in value.get("notes", {}).items())
    return Workflow(slug=slug, name=value["name"], description=value.get("description", ""),
                    group=(), layout=layout, notes=notes, steps=steps, survey=survey,
                    presets=presets, file=relative, line=1, notify=dict(value.get("notify", {})),
                    webhook=dict(value.get("webhook", {})),
                    require_limit=bool(value.get("require_limit", False)))
