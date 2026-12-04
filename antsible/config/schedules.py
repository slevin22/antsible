"""Schedules' files: what to run (a template or a workflow), when (a readable rule or cron, in a
timezone), what to do if the last run is still going, and what to run it with.

A schedule is ``schedules/<name>.yml`` in its project, in group folders like templates. A
schedule that reads an inventory (``read:``) belongs to the organization, as inventories do, and
lives in the organization's own ``schedules/`` folder.
"""

# =============================================================================
# Imports
# =============================================================================

from typing import Any

from antsible.config.kinds      import DESCRIPTION, NAME, TAG, VARIABLE
from antsible.config.model      import Schedule
from antsible.config.schema     import (Choice, Flag, ListOf, MapOf, Plain, Problem,
                                        Record, Text, Whole)
from antsible.config.yaml_lines import Path
from antsible.schedule_rules    import RuleProblem, parse_cron, parse_every, zone


# =============================================================================
# Constants
# =============================================================================

IF_RUNNING = ("skip", "queue", "run anyway")
VALUES     = ("limit", "tags", "skip_tags", "check", "diff", "verbosity", "vars")
TARGET     = r"(?:[a-z0-9][a-z0-9_-]{0,62}/)?[^/\n]{1,120}"


# =============================================================================
# Helpers
# =============================================================================

def schedule_fits(value: dict[str, Any], path: Path) -> list[Problem]:
    """One target, one rule that can be read, a real timezone, and values only for templates."""
    problems = []
    if sum(name in value for name in ("run", "workflow", "read")) != 1:
        problems.append(Problem(path, "Give “run” (a template), “workflow” or “read” (an "
                                      "inventory), one of them."))
    if ("every" in value) == ("cron" in value):
        problems.append(Problem(path, "Give “every” (such as weekday at 02:00) or “cron”, one of "
                                      "them."))
    try:
        if "every" in value:
            parse_every(value["every"])
        if "cron" in value:
            parse_cron(value["cron"])
    except RuleProblem as wrong:
        problems.append(Problem((*path, "every" if "every" in value else "cron"), str(wrong)))
    try:
        zone(value.get("timezone", "UTC"))
    except RuleProblem as wrong:
        problems.append(Problem((*path, "timezone"), str(wrong)))
    if "workflow" in value:
        problems += [Problem((*path, name), "A workflow takes answers only; its steps set the "
                                            "rest.") for name in VALUES if name in value]
    if "source" in value and "read" not in value:
        problems.append(Problem((*path, "source"), "Only a schedule that reads an inventory "
                                                   "names one of its sources."))
    if "read" in value:
        problems += [Problem((*path, name), "Reading an inventory takes no launch values or "
                                            "answers.") for name in (*VALUES, "answers")
                     if name in value]
    return problems


def schedule_of(slug: str, relative: str, value: dict[str, Any]) -> Schedule:
    """A checked schedule file's values as a Schedule."""
    return Schedule(
        slug       = slug,
        name       = value["name"],
        description= value.get("description", ""),
        kind       = "workflow" if "workflow" in value else "read" if "read" in value
                     else "template",
        target     = value.get("workflow", value.get("read", value.get("run", ""))),
        rule       = value.get("every", value.get("cron", "")),
        cron       = "cron" in value,
        timezone   = value.get("timezone", "UTC"),
        if_running = value.get("if_running", "skip"),
        values     = {name: value[name] for name in VALUES if name in value},
        answers    = dict(value.get("answers", {})),
        paused     = value.get("paused", False),
        file       = relative,
        source     = value.get("source", ""),
    )


# =============================================================================
# Specs
# =============================================================================

SCHEDULE_FILE = Record(
    fields   = {
        "name"       : NAME,
        "description": DESCRIPTION,
        "run"        : Text(TARGET, "a template in this project, or project/template"),
        "workflow"   : Text(TARGET, "a workflow in this project, or project/workflow"),
        "read"       : Text(r"[a-z0-9][a-z0-9_-]{0,62}", "an inventory's folder name"),
        # Of a read: the one source to read (by its name); without it, all of them.
        "source"     : NAME,
        "every"      : Text(r"[^\n]{1,120}", "a rule such as weekday at 02:00"),
        "cron"       : Text(r"[^\n]{1,120}", "five cron fields, such as 0 2 * * 1-5"),
        "timezone"   : Text(r"[A-Za-z0-9_+/-]{1,60}", "a timezone such as Europe/London"),
        "if_running" : Choice(IF_RUNNING),
        "limit"      : Text(r"[^\n]*", "hosts or groups, separated by commas", 500),
        "tags"       : ListOf(TAG),
        "skip_tags"  : ListOf(TAG),
        "check"      : Flag(),
        "diff"       : Flag(),
        "verbosity"  : Whole(0, 4),
        "vars"       : MapOf(VARIABLE, Plain()),
        "answers"    : MapOf(VARIABLE, Plain()),
        "paused"     : Flag(),
    },
    required = frozenset({"name"}),
)
