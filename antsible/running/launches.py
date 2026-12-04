"""What a launch is and how one went: the request, its record, and the states a run passes
through. Records never hold secrets."""

# =============================================================================
# Imports
# =============================================================================

import datetime

from dataclasses import dataclass, field
from typing      import Any

from antsible.config.kinds import CONNECTION_VARIABLE
from antsible.config.model import Project, Template


# =============================================================================
# Constants
# =============================================================================

QUEUED      = "queued"
RUNNING     = "running"
FINISHED    = "finished"
FAILED      = "failed"
CANCELLED   = "cancelled"
TIMED_OUT   = "timed out"
# A run the server stopped for (it was restarted or stopped while the run was queued or going).
INTERRUPTED = "interrupted"


# =============================================================================
# Types
# =============================================================================

class LaunchRefused(Exception):
    """A launch was not allowed. The message says why, safe to show the person."""


@dataclass(frozen=True)
class Launch:
    """What someone asked to run. Values they could not change are the template's."""

    organization: str
    project     : Project
    template    : Template
    who         : str
    limit       : str
    tags        : tuple[str, ...]
    skip_tags   : tuple[str, ...]
    check       : bool
    diff        : bool
    verbosity   : int
    variables   : dict[str, Any]
    answers     : dict[str, Any] = field(default_factory=dict)
    secrets     : dict[str, Any] = field(default_factory=dict)
    preset      : str            = ""
    extra       : dict[str, Any] = field(default_factory=dict)

    def all_variables(self) -> dict[str, Any]:
        """What the run is given as extra variables: launch values, then survey answers."""
        return {**self.variables, **self.answers, **self.secrets}


@dataclass
class LaunchRecord:
    """How a launch went, kept beside the run. No secrets."""

    run_id      : str
    organization: str
    project     : str
    template    : str
    who         : str
    asked       : dict[str, Any]
    state       : str
    queued_at   : str
    started_at  : str        = ""
    ended_at    : str        = ""
    exit_code   : int | None = None
    message     : str        = ""
    cancelled_by: str        = ""
    pid         : int | None = None
    extra       : dict[str, Any] = field(default_factory=dict)


# =============================================================================
# Helpers
# =============================================================================

def now() -> str:
    """The time now, as kept in records."""
    return datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds")


def refused_variables(variables: dict[str, Any], allowed: tuple[str, ...]) -> list[str]:
    """Launch variables that would change how Ansible connects, and are not allowed."""
    return sorted(name for name in variables
                  if CONNECTION_VARIABLE.match(name) and name not in allowed)


def asked_of(launch: Launch) -> dict[str, Any]:
    """What was asked, as shown on the run page."""
    return {"limit": launch.limit, "tags": list(launch.tags), "skip_tags": list(launch.skip_tags),
            "check": launch.check, "diff": launch.diff, "verbosity": launch.verbosity,
            "variables": launch.variables, "answers": launch.answers,
            "secret_answers": sorted(launch.secrets), "preset": launch.preset,
            # What the run used, chosen at launch or not: Run again and Edit and relaunch ask
            # for the same when the template lets them be chosen.
            "inventories": list(launch.template.inventories),
            "credentials": list(launch.template.credentials)}
