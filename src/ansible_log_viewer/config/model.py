"""The loaded config: the instance, its organizations, and what each holds.

Every value here has passed its file's checks. Objects are frozen, so a config can be handed
to many requests at once and swapped whole when the files change.
"""

# =============================================================================
# Imports
# =============================================================================

from dataclasses import dataclass, field
from typing      import Any


# =============================================================================
# Constants
# =============================================================================

# Access levels rise in this order, and each includes the ones before it.
LEVELS = ("view", "use", "run", "edit", "admin")

# What each kind of key holds: the fields it needs, then those it may have.
KEY_KINDS = {
    "ssh"     : (("private_key",), ("passphrase", "username")),
    "password": (("password",),    ("username",)),
    "become"  : (("password",),    ()),
    "vault"   : (("password",),    ()),
    "token"   : (("token",),       ()),
}

# The name of a project's repository when it has only one.
MAIN_REPOSITORY = "main"

# Members of the stand-in organization used when no organizations are configured.
EVERYONE = "everyone"

DEFAULT_ORG = "default"


# =============================================================================
# Types
# =============================================================================

@dataclass(frozen=True)
class FileProblem:
    """A problem in one config file, at one line."""

    file   : str
    line   : int
    message: str


@dataclass(frozen=True)
class Grant:
    """An access level given to a person, sign-in group or team, on some objects."""

    to     : str
    level  : str
    targets: tuple[str, ...]
    file   : str
    line   : int


@dataclass(frozen=True)
class Question:
    """One survey question. Its answer becomes the variable ``name``.

    ``options`` is a fixed list; ``source`` says where options are worked out at launch
    (``inventory``, ``git`` or ``file``). A choice has one or the other.
    """

    name         : str
    label        : str
    help         : str
    type         : str
    default      : Any
    required     : bool
    required_when: dict[str, Any]
    minimum      : float | None
    maximum      : float | None
    pattern      : str
    options      : tuple[str, ...] | None
    source       : dict[str, Any] | None


@dataclass(frozen=True)
class Preset:
    """A named set of survey answers and launch values that fills the launch form."""

    slug   : str
    label  : str
    answers: dict[str, Any]
    values : dict[str, Any]


@dataclass(frozen=True)
class Template:
    """How to run one playbook: where it is, on which hosts, with which keys and defaults, and
    what may be changed when it is launched."""

    slug       : str
    name       : str
    description: str
    playbook   : str
    repository : str
    inventory  : str
    limit      : str
    tags       : tuple[str, ...]
    skip_tags  : tuple[str, ...]
    check      : bool
    diff       : bool
    verbosity  : int
    forks      : int
    become     : bool
    keys       : tuple[str, ...]
    vars       : dict[str, Any]
    ask        : tuple[str, ...]
    allow_vars : tuple[str, ...]
    file       : str
    line       : int
    group      : tuple[str, ...]      = ()
    also_in    : tuple[tuple[str, ...], ...] = ()
    survey     : tuple[Question, ...] = ()
    presets    : dict[str, Preset]    = field(default_factory=dict)

    def question(self, name: str) -> Question | None:
        """The survey question whose answer is ``name``."""
        return next((question for question in self.survey if question.name == name), None)


@dataclass(frozen=True)
class Step:
    """One step of a workflow: run a template, or sync the project, once its ``after`` is met.

    ``after`` maps earlier steps to the outcome each must reach (succeeded, failed or
    finished); ``join`` says whether all of them must, or any one. ``target`` is the template's
    name as written (``project/name`` for another project); for a switch it is the expression
    whose value picks one of ``cases`` (or ``default``). ``when`` is a condition: when false,
    the step is skipped.
    """

    name   : str
    action : str
    target : str
    after  : dict[str, str]
    join   : str
    values : dict[str, Any]
    answers: dict[str, Any]
    when   : str             = ""
    cases  : tuple[str, ...] = ()


@dataclass(frozen=True)
class Note:
    """A note on a workflow's drawing, for people reading it. ``at`` is where it sits."""

    name: str
    text: str
    at  : tuple[int, ...] | None


@dataclass(frozen=True)
class Workflow:
    """Named steps, run in the order their ``after`` allows, with a survey of its own."""

    slug       : str
    name       : str
    description: str
    group      : tuple[str, ...]
    steps      : tuple[Step, ...]
    survey     : tuple[Question, ...]
    presets    : dict[str, Preset]
    file       : str
    line       : int
    also_in    : tuple[tuple[str, ...], ...] = ()
    layout     : dict[str, tuple[int, int]]  = field(default_factory=dict)
    notes      : tuple[Note, ...]            = ()

    def step(self, name: str) -> Step | None:
        """The step called ``name``."""
        return next((step for step in self.steps if step.name == name), None)

    def question(self, name: str) -> Question | None:
        """The survey question whose answer is ``name``."""
        return next((question for question in self.survey if question.name == name), None)


@dataclass(frozen=True)
class Schedule:
    """When a template or workflow runs by itself, and with what.

    ``rule`` is the readable rule (``every``) or, when ``cron`` is true, five cron fields;
    ``if_running`` says what happens when the last run it started is still going.
    """

    slug       : str
    name       : str
    description: str
    kind       : str
    target     : str
    rule       : str
    cron       : bool
    timezone   : str
    if_running : str
    values     : dict[str, Any]
    answers    : dict[str, Any]
    paused     : bool
    file       : str
    group      : tuple[str, ...] = ()


@dataclass(frozen=True)
class Project:
    """One or more repositories and everything about them.

    ``repositories`` maps a name to a Git address (and branch) or a folder on the server. A
    project written with a single ``repository`` has one, named ``main``.
    """

    slug        : str
    name        : str
    description : str
    owner       : str | None
    repositories: dict[str, dict[str, Any]]
    file        : str
    templates   : dict[str, Template] = field(default_factory=dict)
    workflows   : dict[str, Workflow] = field(default_factory=dict)
    schedules   : dict[str, Schedule] = field(default_factory=dict)
    collections : tuple[str, ...]     = ()


@dataclass(frozen=True)
class Key:
    """A credential: what kind it is and where its secret lives. Never the secret itself.

    ``stored`` is ``vault`` (Antsible's own vault), ``file:/path`` or ``env:NAME`` on the server.
    ``links`` maps a field to the key and field it is always read from, so that changing one
    secret changes every key linked to it. ``manages`` is ``onepassword`` for the key holding
    the organization's 1Password token.
    """

    name       : str
    kind       : str
    description: str
    stored     : str
    file       : str
    line       : int
    links      : dict[str, tuple[str, str]] = field(default_factory=dict)
    manages    : str = ""


@dataclass(frozen=True)
class Organization:
    """A separate corner of the instance: its people, access and projects."""

    slug       : str
    name       : str
    description: str
    members    : tuple[str, ...]
    teams      : dict[str, tuple[str, ...]]
    grants     : tuple[Grant, ...]
    projects   : dict[str, Project] = field(default_factory=dict)
    keys       : dict[str, Key]     = field(default_factory=dict)
    file       : str | None         = None
    library    : dict[str, str]     = field(default_factory=dict)

    @property
    def is_stand_in(self) -> bool:
        """Whether this organization exists only because none are configured."""
        return self.file is None


@dataclass(frozen=True)
class Instance:
    """Settings for the whole server."""

    name                : str
    default_organization: str | None


@dataclass(frozen=True)
class ConfigFile:
    """One file Antsible found, as the Config page lists it."""

    path        : str
    organization: str | None
    kind        : str
    problems    : tuple[FileProblem, ...] = ()


@dataclass(frozen=True)
class Config:
    """Everything loaded: the instance, the organizations in use, and every file found."""

    instance     : Instance
    organizations: dict[str, Organization]
    files        : tuple[ConfigFile, ...]
    loaded_at    : str

    @property
    def problems(self) -> list[FileProblem]:
        """Every problem in every file."""
        return [problem for file in self.files for problem in file.problems]


def stand_in_organization() -> Organization:
    """Return the organization used when none are configured: everyone who may sign in can view."""
    grant = Grant(to=EVERYONE, level="view", targets=("all",), file="", line=0)
    return Organization(slug=DEFAULT_ORG, name="Default", description="", members=(EVERYONE,),
                        teams={}, grants=(grant,))
