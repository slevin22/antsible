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

# What each kind of credential holds: the fields it needs, then those it may have.
CREDENTIAL_KINDS = {
    "ssh"     : (("private_key",), ("passphrase", "username")),
    "password": (("password",),    ("username",)),
    "become"  : (("password",),    ()),
    "vault"   : (("password",),    ()),
    "token"   : (("token",),       ()),
}

# The built-in kinds as credential types, for listing beside custom ones.
_LABELS = {"private_key": "Private key", "passphrase": "Passphrase", "username": "Username",
           "password": "Password", "token": "Token"}
_KIND_NAMES = {"ssh": "SSH key", "password": "Username and password", "become": "Become password",
               "vault": "Ansible Vault password", "token": "API token"}


def builtin_types() -> dict[str, "CredentialType"]:
    """The built-in kinds, described as credential types. Antsible hands these over itself."""
    return {kind: CredentialType(kind, _KIND_NAMES[kind], "Built in", tuple(
                CredentialField(name, _LABELS[name], secret=name != "username",
                         multiline=name == "private_key", required=name in needed)
                for name in (*needed, *optional)), builtin=True)
            for kind, (needed, optional) in CREDENTIAL_KINDS.items()}


# The name of a project's repository when it has only one.
MAIN_REPOSITORY = "main"

# Members of the stand-in organization used when no organizations are configured.
EVERYONE = "everyone"

DEFAULT_ORG = "default"

# What runs are built from when nothing says otherwise: the environment a project uses, and the
# built-in default environment's ansible-core release and base image.
DEFAULT_ENVIRONMENT = "default"
DEFAULT_ANSIBLE     = "2.21"
DEFAULT_BASE        = "docker.io/library/python:3.12-slim"

# A template's settings the server may give a default for (instance.yml, template_defaults),
# each with Antsible's own default, used when neither the template nor the server sets it.
TEMPLATE_DEFAULTABLE: dict[str, Any] = {
    "forks": 5, "check": False, "diff": False, "verbosity": 0, "become": False, "strategy": "",
    "time_limit": None,
}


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
    """How to run one playbook: where it is, on which hosts, with which credentials and
    defaults, and what may be changed when it is launched."""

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
    credentials: tuple[str, ...]
    vars       : dict[str, Any]
    ask        : tuple[str, ...]
    allow_vars : tuple[str, ...]
    file       : str
    line       : int
    group      : tuple[str, ...]      = ()
    also_in    : tuple[tuple[str, ...], ...] = ()
    survey     : tuple[Question, ...] = ()
    presets    : dict[str, Preset]    = field(default_factory=dict)
    inventories: tuple[str, ...]      = ()
    # Minutes a run may take before it is stopped; None for no limit.
    time_limit : int | None           = None
    # Who hears how its runs went: {when, to}.
    notify     : dict[str, Any]       = field(default_factory=dict)
    # Launched by webhook: its provider and branch filter (the address and secret are kept by
    # Antsible).
    webhook    : dict[str, Any]       = field(default_factory=dict)
    # How its plays go through their hosts (Ansible's strategy): "" leaves it to Ansible (linear)
    # and to the plays; "free" lets each host go at its own pace.
    strategy   : str                  = ""
    # Every run needs a limit: a launch with none (the template's own default included) is
    # refused, so nothing runs on every host by slip.
    require_limit: bool               = False
    # Which of the settings the server may give a default for (TEMPLATE_DEFAULTABLE) the
    # template's file sets itself, and which it took from the server's template defaults; the
    # rest have Antsible's own.
    own        : frozenset[str]       = frozenset()
    from_server: frozenset[str]       = frozenset()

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
    # A run step's preset of its template: its values and answers, under the step's own.
    preset : str             = ""
    # An approval step: who may answer, what they are asked, minutes it waits (None: for
    # ever), and what happens when nobody answers in time (deny, or keep waiting).
    approvers: tuple[str, ...] = ()
    message  : str             = ""
    wait     : int | None      = None
    when_late: str             = "deny"
    # An email or webhook step's settings, as written.
    call     : dict[str, Any]  = field(default_factory=dict)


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
    # Who hears how its runs went: {when, to}.
    notify     : dict[str, Any] = field(default_factory=dict)
    webhook    : dict[str, Any] = field(default_factory=dict)
    # Every step that runs a template needs a limit: a step with none is refused.
    require_limit: bool         = False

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
    # Of a schedule that reads an inventory: the one source it reads, or "" for all of them.
    source     : str             = ""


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
    retention   : dict[str, int]      = field(default_factory=dict)
    # ansible.cfg settings allowed for this project beyond the reviewed list.
    cfg_allowed : tuple[str, ...]     = ()
    # The organization's environment this project's runs use.
    environment : str                 = DEFAULT_ENVIRONMENT


@dataclass(frozen=True)
class Environment:
    """What runs of the projects that choose it have installed: an ansible-core release, an
    image to start from, collections from the library, Python and system packages."""

    slug          : str
    name          : str
    description   : str               = ""
    ansible       : str               = DEFAULT_ANSIBLE
    base          : str               = DEFAULT_BASE
    collections   : tuple[str, ...]   = ()
    python        : dict[str, str]    = field(default_factory=dict)
    system        : tuple[str, ...]   = ()
    keep_conflicts: tuple[str, ...]   = ()
    file          : str               = ""


@dataclass(frozen=True)
class InventorySource:
    """One place an inventory's hosts come from, read on its own. ``kind`` is ``files`` (a folder
    or file of the inventory's own, given as ``files``), ``project`` (``path`` in a project's
    repository), ``inventory`` (another inventory's hosts, those matching ``limit`` if given) or
    ``rules`` (a file of the inventory's own, given as ``rules``: groups and variables worked
    out from the hosts of the sources before it, by Ansible's constructed plugin)."""

    name      : str
    kind      : str
    files     : str = ""
    project   : str = ""
    repository: str = ""
    path      : str = ""
    inventory : str = ""
    limit     : str = ""
    rules     : str = ""


@dataclass(frozen=True)
class Inventory:
    """Where hosts come from: its sources, in order, given to Ansible as one --inventory each,
    which Ansible merges. ``kind`` names the whole for showing: ``files``, ``source`` (a project's
    file), ``filtered``, ``combined`` (other inventories) or ``several`` (sources of mixed kinds).
    An inventory.yml written before sources existed is read as the one source it describes."""

    slug       : str
    name       : str
    description: str
    kind       : str
    file       : str
    folder     : str
    sources    : tuple[InventorySource, ...] = ()
    credentials: tuple[str, ...]             = ()
    # Library collections its dynamic sources' plugins need, given to whatever reads it.
    collections: tuple[str, ...]             = ()
    # Minutes its saved copy serves runs before they read it again first; None reads it again
    # only when asked (and once, when it has never been read).
    cache_minutes: int | None                = None

    def source(self, name: str) -> InventorySource | None:
        """The source of that name, or None."""
        return next((source for source in self.sources if source.name == name), None)

    def source_files(self, files: str) -> InventorySource | None:
        """The source that is that folder or file of the inventory's own, or None."""
        return next((source for source in self.sources
                     if source.kind == "files" and source.files.rstrip("/") == files), None)

    @property
    def parts(self) -> list[str]:
        """The other inventories this one is made from."""
        return [source.inventory for source in self.sources if source.kind == "inventory"]


@dataclass(frozen=True)
class CredentialField:
    """One field of a credential type: what it is called, whether it is secret, what it offers."""

    name     : str
    label    : str
    help     : str                  = ""
    secret   : bool                 = True
    multiline: bool                 = False
    required : bool                 = False
    choices  : tuple[str, ...]      = ()
    default  : str                  = ""


@dataclass(frozen=True)
class CredentialType:
    """What a kind of credential holds and how a run is given it, like AWX's credential types.
    Built-in types are handed over by Antsible itself; a custom one says, with templates over its
    fields (``{{ fields.token }}``) and the files it writes (``{{ files.config }}``), which
    environment variables, extra variables and files a run gets."""

    slug       : str
    name       : str
    description: str
    fields     : tuple[CredentialField, ...]
    env        : dict[str, str] = field(default_factory=dict)
    vars       : dict[str, str] = field(default_factory=dict)
    files      : dict[str, str] = field(default_factory=dict)
    file       : str            = ""
    builtin    : bool           = False

    @property
    def needs(self) -> tuple[str, ...]:
        """The fields a credential of this type must have."""
        return tuple(item.name for item in self.fields if item.required)

    @property
    def may_have(self) -> tuple[str, ...]:
        """The fields a credential of this type may have."""
        return tuple(item.name for item in self.fields if not item.required)


@dataclass(frozen=True)
class Credential:
    """A credential: what kind it is and where its secret lives. Never the secret itself.

    ``stored`` is ``vault`` (Antsible's own vault), ``file:/path`` or ``env:NAME`` on the server.
    ``links`` maps a field to the credential and field it is always read from, so that changing one
    secret changes every credential linked to it. ``manages`` is ``onepassword`` for the credential
    holding the organization's 1Password token."""

    name       : str
    kind       : str
    description: str
    stored     : str
    file       : str
    line       : int
    links      : dict[str, tuple[str, str]] = field(default_factory=dict)
    manages    : str = ""
    type       : CredentialType | None = None

    @property
    def needs(self) -> tuple[str, ...]:
        """The fields this credential must have, from its type."""
        return self.type.needs if self.type is not None else CREDENTIAL_KINDS[self.kind][0]

    @property
    def may_have(self) -> tuple[str, ...]:
        """The fields this credential may have, from its type."""
        return self.type.may_have if self.type is not None else CREDENTIAL_KINDS[self.kind][1]

    @property
    def first_field(self) -> str:
        """The field a secret read whole (from a file, a variable or 1Password) fills."""
        return (*self.needs, *self.may_have, "value")[0]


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
    credentials: dict[str, Credential] = field(default_factory=dict)
    file       : str | None         = None
    library    : dict[str, str]     = field(default_factory=dict)
    # Whether the library takes only collection versions Galaxy has signed.
    signed_only: bool               = False
    environments: dict[str, "Environment"] = field(default_factory=dict)
    credential_types: dict[str, CredentialType] = field(default_factory=dict)
    inventories: dict[str, Inventory] = field(default_factory=dict)
    # Schedules of the organization's own: reading inventories.
    schedules  : dict[str, Schedule] = field(default_factory=dict)
    accent     : str = ""
    self_approval: bool = False
    # Email addresses (or @domains) the organization's workflows and notifications may write
    # to, and internal hosts its webhooks and survey lists may reach.
    outbound_email: tuple[str, ...] = ()
    outbound_hosts: tuple[str, ...] = ()

    @property
    def is_stand_in(self) -> bool:
        """Whether this organization exists only because none are configured."""
        return self.file is None


@dataclass(frozen=True)
class Instance:
    """Settings for the whole server."""

    name                : str
    default_organization: str | None
    retention           : dict[str, dict[str, int]] = field(default_factory=dict)
    galaxy_keyring      : str                       = ""
    # The built-in default environment's release and base image.
    default_ansible     : str                       = DEFAULT_ANSIBLE
    default_base        : str                       = DEFAULT_BASE
    # Which secret integrations the server offers, as written (``onepassword: false``); one
    # not named is offered.
    integrations        : dict[str, bool]           = field(default_factory=dict)
    # Values for templates that leave a setting out (forks, check, ...), before Antsible's own.
    template_defaults   : dict[str, Any]            = field(default_factory=dict)

    def offers(self, integration: str) -> bool:
        """Whether the server offers a secret integration (``onepassword``) at all."""
        return self.integrations.get(integration, True)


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
