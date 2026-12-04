"""The specs for each kind of config file, and the names that may appear in them."""

# =============================================================================
# Imports
# =============================================================================

import re

from typing import Any

from antsible.auth.identity     import METHODS
from antsible.config.model      import EVERYONE, LEVELS
from antsible.config.schema     import (Choice, Flag, ListOf, MapOf, OneOf, Problem, Record,
                                        Text, Whole)
from antsible.config.yaml_lines import Path


# =============================================================================
# Constants
# =============================================================================

# Folder names become parts of paths and addresses, so they are kept to a safe alphabet.
SLUG = r"[a-z0-9][a-z0-9_-]{0,62}"

NAME_TEXT = r"\S(?:[^\n/]{0,118}\S)?"

PERSON = rf"(?:{'|'.join(METHODS)}):(?:\*|@?\S(?:.*\S)?)"
TEAM   = r"team:[A-Za-z0-9][A-Za-z0-9_.-]{0,62}"

# Kinds that grants may name. Those after projects arrive with later parts of Antsible; grants
# naming them are accepted now so that access files need not change when they do.
OBJECT_KINDS = ("project", "template", "workflow", "schedule", "inventory", "credential")
IN_PROJECT   = ("template", "workflow", "schedule")
KIND_PLURALS = (*(f"{kind}s" for kind in OBJECT_KINDS if kind != "inventory"), "inventories")

TARGET = (rf"all|{'|'.join(KIND_PLURALS)}"
          rf"|project:{NAME_TEXT}"
          rf"|(?:{'|'.join(IN_PROJECT)}):{NAME_TEXT}/{NAME_TEXT}"
          rf"|(?:inventory|credential):{NAME_TEXT}")


# =============================================================================
# Helpers
# =============================================================================

def one_way_to_name_repositories(value: dict[str, Any], path: Path) -> list[Problem]:
    """A project has ``repository`` (one) or ``repositories`` (several by name), not both."""
    has_one, has_many = "repository" in value, "repositories" in value
    if has_one == has_many:
        return [Problem(path, "Give either “repository” (one) or “repositories” (several, "
                              "by name).")]
    if has_many and not value["repositories"]:
        return [Problem((*path, "repositories"), "List at least one repository.")]
    return []


def one_repository(value: dict[str, Any], path: Path) -> list[Problem]:
    """A repository is either a Git address or a folder on the server, never both."""
    has_git, has_path = "git" in value, "path" in value
    if has_git == has_path:
        return [Problem(path, "Give either “git” (an address) or “path” (a folder), not both.")]
    if "branch" in value and not has_git:
        return [Problem((*path, "branch"), "A branch only applies to a Git repository.")]
    return []


# =============================================================================
# Core Logic
# =============================================================================

NAME        = Text(NAME_TEXT, "a name without line breaks or “/”, up to 120 characters")
DESCRIPTION = Text()
PRINCIPAL   = Text(rf"{PERSON}|{TEAM}|{EVERYONE}",
                   "a person or group such as pam:sam, ldap:@admins, team:web-ops, or everyone")
PERSON_RULE = Text(rf"{PERSON}|{EVERYONE}",
                   "a person or group such as pam:sam, ldap:@admins, or everyone")
TARGET_TEXT = Text(TARGET, "all, a kind such as projects, or an object such as project:Website")

GRANT = Record(
    fields   = {
        "to" : PRINCIPAL,
        "can": Choice(LEVELS),
        "on" : ListOf(TARGET_TEXT),
    },
    required = frozenset({"to", "can", "on"}),
)

# How long run output is kept: younger than ``days``, and only the newest ``keep`` of each
# project. Either, both, or neither (forever).
# 0 keeps runs for ever (days) or keeps them all (keep), as leaving the setting out does.
RUN_RETENTION = Record(fields={"days": Whole(0, 36500), "keep": Whole(0, 1_000_000)})

# The activity (audit) log is never kept for less than this, so it cannot be quietly emptied.
ACTIVITY_FLOOR_DAYS = 30

# How a template's plays go through their hosts (Ansible's strategy plugins that ship with it).
STRATEGIES = ("linear", "free", "host_pinned")

# Settings for templates that leave them out: each as a template's own file takes it.
TEMPLATE_DEFAULTS = Record(fields={
    "forks"     : Whole(1, 500),
    "check"     : Flag(),
    "diff"      : Flag(),
    "verbosity" : Whole(0, 4),
    "become"    : Flag(),
    "strategy"  : Choice(STRATEGIES),
    "time_limit": Whole(1, 10080),
})

INSTANCE_FILE = Record(
    fields = {
        "name"                : NAME,
        # What the built-in default environment is made of, when an organization has no
        # environments/default.yml.
        "environments"        : Record(fields={
            "ansible": Text(r"2\.[0-9]{1,2}", "an ansible-core release such as 2.21"),
            "base"   : Text(r"[a-z0-9][a-z0-9./:@_-]{0,199}", "an image such as python:3.12-slim"),
        }),
        # A GnuPG keyring of the signing keys Galaxy's signatures are checked against.
        "galaxy_keyring"      : Text(r"/(?!.*(?:^|/)\.\.(?:/|$))[A-Za-z0-9_./@+-]{1,250}",
                                     "a keyring file on the server, starting with /"),
        "default_organization": Text(SLUG, "an organization's folder name"),
        "retention"           : Record(fields={
            "runs"    : RUN_RETENTION,
            # 0 keeps the activity log for ever; otherwise at least 30 days, so the audit
            # trail cannot be quietly emptied.
            "activity": Record(fields={"days": OneOf(
                (Whole(0, 0), Whole(ACTIVITY_FLOOR_DAYS, 36500)),
                f"0 (for ever), or a whole number of days from {ACTIVITY_FLOOR_DAYS} to 36500")}),
        }),
        # Which secret integrations the server offers; each organization still connects its own
        # account. Left out, an integration is offered.
        "integrations"        : Record(fields={"onepassword": Flag()}),
        # Values for templates that leave a setting out, before Antsible's own defaults.
        "template_defaults"   : TEMPLATE_DEFAULTS,
    },
)

ORGANIZATION_FILE = Record(
    fields   = {
        "name"       : NAME,
        "description": DESCRIPTION,
        "members"    : ListOf(PERSON_RULE),
        "teams"      : MapOf(Text(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,62}", "a team name"),
                             ListOf(PERSON_RULE)),
        "grants"     : ListOf(GRANT, allow_single=False),
        # The organization's own accent, shown in every color scheme so it is plain which
        # organization a page belongs to. Each person may choose another for themselves.
        "accent"     : Text(r"#[0-9a-fA-F]{6}", "a color such as #2f8f7a"),
        # Whether people may approve workflow runs they started themselves (administrators
        # always may).
        "self_approval": Flag(),
        # Where the organization's workflows and notifications may reach: email addresses or
        # @domains they may write to, and internal hosts webhooks and survey lists may call.
        "outbound"   : Record(fields={
            "email": ListOf(Text(r"@[A-Za-z0-9.-]{1,253}|[^\s@]{1,64}@[A-Za-z0-9.-]{1,253}",
                                 "an address, or @domain for every address there")),
            "hosts": ListOf(Text(r"[A-Za-z0-9][A-Za-z0-9.-]{0,252}", "a host name")),
        }),
    },
    required = frozenset({"name"}),
)

# Where a repository keeps what Antsible looks for, when not where Antsible looks by default
# (playbooks at the top or in playbooks/, roles/ and collections/ at the top).
LAYOUT_FOLDER = Text(r"(?!/)(?!.*\.\.)[A-Za-z0-9_.@+ /-]{1,200}", "a folder in the repository")
LAYOUT = Record(
    fields = {"playbooks"  : ListOf(LAYOUT_FOLDER),
              "roles"      : ListOf(LAYOUT_FOLDER),
              "collections": ListOf(LAYOUT_FOLDER)},
)

REPOSITORY = Record(
    fields = {
        "git"   : Text(r"(?:https://|ssh://|git@)\S+",
                       "a Git address starting https://, ssh:// or git@"),
        "branch": Text(r"[A-Za-z0-9][A-Za-z0-9._/-]{0,199}", "a branch name"),
        "path"  : Text(r"/\S.*", "a folder on the server, starting with /"),
        "layout": LAYOUT,
    },
    checks = (one_repository,),
)

CREDENTIAL_NAME = Text(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,62}",
                       "a credential name: letters, digits, dots, dashes")

VARIABLE_NAME = Text(r"[A-Za-z_][A-Za-z0-9_]{0,62}", "a variable name")
CREDENTIAL_TYPE_SLUG = r"[a-z0-9][a-z0-9_-]{0,62}"
FIELD_NAME    = r"[a-z_][a-z0-9_]{0,39}"
ENV_NAME      = r"[A-Z_][A-Z0-9_]{0,63}"

# Environment variables a credential type may not set: what the run itself depends on; how Ansible,
# Python and the shells and tools it starts find their code (BASH_ENV, GCONV_PATH, NODE_OPTIONS
# and the like run code of their own); and which certificates and names the run trusts.
RESERVED_ENV = re.compile(r"^(?:PATH|HOME|LANG|LC_\w*|TMPDIR|USER|SHELL|PWD|SSH_AUTH_SOCK|IFS"
                          r"|PYTHON\w*|LD_\w*|ANSIBLE_\w*|ANTSIBLE_\w*|OP_\w*"
                          r"|BASH_ENV|ENV|BASH_FUNC_\w*|GCONV_PATH|LOCPATH|NLSPATH|MALLOC_\w*"
                          r"|NODE_OPTIONS|NODE_PATH|PERL5LIB|PERL5OPT|PERLLIB|RUBYOPT|RUBYLIB"
                          r"|GIT_\w*|XDG_\w*|CONTAINERS_\w*|PODMAN_\w*|DBUS_\w*"
                          r"|SSL_CERT_FILE|SSL_CERT_DIR|REQUESTS_CA_BUNDLE|CURL_CA_BUNDLE"
                          r"|HOSTALIASES|RES_OPTIONS|LOCALDOMAIN)$")


def env_not_reserved(value: dict[str, Any], path: Path) -> list[Problem]:
    """A credential type sets no environment variable the run depends on."""
    return [Problem((*path, "inject", "env", name), f"“{name}” is used by Antsible or Ansible "
                    f"itself, so a credential type may not set it.")
            for name in value.get("inject", {}).get("env", {}) if RESERVED_ENV.match(name)]


CREDENTIAL_FIELD = Record(fields={
    "label"    : Text(r"[^\n]{1,80}", "one line of text"),
    "help"     : DESCRIPTION,
    "secret"   : Flag(),
    "multiline": Flag(),
    "required" : Flag(),
    "choices"  : ListOf(Text(r"[^\n]{1,200}", "one line of text"), allow_single=False),
    "default"  : Text(max_length=2000),
})

TEMPLATE_TEXT = Text(max_length=64 * 1024)



CREDENTIAL_TYPE_FILE = Record(
    fields   = {
        "name"       : NAME,
        "description": DESCRIPTION,
        "fields"     : MapOf(Text(FIELD_NAME, "a field name: lowercase letters, digits and _"),
                             CREDENTIAL_FIELD),
        "inject"     : Record(fields={
            "env"  : MapOf(Text(ENV_NAME, "an environment variable: capitals, digits and _"),
                           TEMPLATE_TEXT),
            "vars" : MapOf(VARIABLE_NAME, TEMPLATE_TEXT),
            "files": MapOf(Text(FIELD_NAME, "a file name: lowercase letters, digits and _"),
                           TEMPLATE_TEXT),
        }),
    },
    required = frozenset({"name", "fields"}),
    checks   = (env_not_reserved,),
)

CREDENTIAL = Record(
    fields   = {
        "kind"       : Text(CREDENTIAL_TYPE_SLUG, "ssh, password, become, vault, token, or one of "
                            "the organization's credential types"),
        "description": DESCRIPTION,
        # 1Password's names may have spaces (an SSH key's field is "private key").
        "stored"     : Text(r"vault|file:/\S+|env:[A-Z_][A-Z0-9_]*|op://[^\s/][^\x00-\x1f]*",
                            "vault, file:/path/on/the/server, env:NAME, or a 1Password "
                            "reference such as op://Vault/Item/field"),
        "links"      : MapOf(Text(FIELD_NAME, "a field name such as password"),
                             Text(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,62}",
                                  "another credential, or credential.field")),
    },
    required = frozenset({"kind"}),
)

CREDENTIALS_FILE = Record(fields={
    "credentials": MapOf(CREDENTIAL_NAME, CREDENTIAL),
    # Which credential holds this organization's 1Password service-account token.
    "onepassword": Record(fields={"token": CREDENTIAL_NAME}, required=frozenset({"token"})),
})

REPOSITORY_NAME = Text(r"[a-z0-9][a-z0-9_-]{0,30}",
                       "a short name: lowercase letters, digits, dashes and underscores")

# A path inside a repository: no leading slash, and no ".." part.
RELATIVE_PATH = r"(?!.*(?:^|/)\.\.(?:/|$))[A-Za-z0-9_@+-][A-Za-z0-9_./@+-]{0,250}"
SERVER_PATH   = r"/(?!.*(?:^|/)\.\.(?:/|$))[A-Za-z0-9_./@+-]{1,250}"
VARIABLE      = Text(r"[A-Za-z_][A-Za-z0-9_]{0,62}", "a variable name")
TAG           = Text(r"[A-Za-z0-9_.:-]{1,64}", "a tag")

# Variables that change how Ansible connects or escalates. Launch values and survey answers may
# not set them unless the template's allow_vars names them (docs/SECURITY.md section 3).
# Refused by default: every ``ansible_`` variable can change how Ansible connects, escalates or
# runs commands (some run commands on the server, such as a proxy command), and the list of
# them grows with each connection plugin.
CONNECTION_VARIABLE = re.compile(r"^ansible_")

# What a template may let people change when they launch it.
# What a template may let be changed at launch. Inventories and credentials are chosen from the
# organization's, among those the person launching may use.
ASKABLE = ("limit", "tags", "skip_tags", "check", "diff", "verbosity", "vars", "inventories",
           "credentials")

# A collection's full name, namespace.name, as Galaxy writes it.
# Who a notification or a workflow's email goes to: a person, group or team (their accounts'
# addresses), or an address the organization allows in org.yml (outbound: email).
RECIPIENT = Text(rf"{PERSON}|{TEAM}|[^\s@]{{1,64}}@[A-Za-z0-9.-]{{1,253}}",
                 "a person, group or team such as team:web-ops, or an email address")
NOTIFY    = Record(
    fields   = {"when": Choice(("failure", "fixed", "always")), "to": ListOf(RECIPIENT)},
    required = frozenset({"to"}),
)

# Launching by webhook: who sends it (how its signature is checked) and, for a push, which
# branch it must be about. The address and its secret are kept by Antsible, never in a file.
WEBHOOK_PROVIDERS = ("github", "gitlab", "gitea", "forgejo", "plain")
WEBHOOK = Record(
    fields   = {"provider": Choice(WEBHOOK_PROVIDERS),
                "branch"  : Text(r"[A-Za-z0-9._/*-]{1,200}",
                                 "a branch, such as main (* matches any)")},
    required = frozenset({"provider"}),
)

ANSIBLE_SETTING = Text(r"[a-z0-9_]{1,40}\.[a-z0-9_]{1,60}",
                       "a setting as section.key, such as defaults.log_path")
COLLECTION = Text(r"[a-z0-9][a-z0-9_]{0,63}\.[a-z0-9][a-z0-9_]{0,63}", "a collection such as "
                  "community.general")

# Python packages by name (PEP 508 names), each at an exact version or "latest".
PYTHON_PACKAGE = Text(r"[A-Za-z0-9][A-Za-z0-9._-]{0,99}", "a Python package such as boto3")
PYTHON_VERSION = Text(r"latest|[0-9][0-9A-Za-z.!+-]{0,63}", "a version such as 1.35.0, or latest")

# An execution environment: what runs of the projects that choose it have installed. Antsible
# builds it into a container image; a change of any field builds it again.
ENVIRONMENT_FILE = Record(
    fields   = {
        "name"       : NAME,
        "description": DESCRIPTION,
        # The ansible-core release, as major.minor: 2.21.
        "ansible"    : Text(r"2\.[0-9]{1,2}", "an ansible-core release such as 2.21"),
        # The image it starts from; Debian-based images take system packages.
        "base"       : Text(r"[a-z0-9][a-z0-9./:@_-]{0,199}", "an image such as python:3.12-slim"),
        "collections": ListOf(COLLECTION),
        "python"     : MapOf(PYTHON_PACKAGE, PYTHON_VERSION),
        "system"     : ListOf(Text(r"[a-z0-9][a-z0-9.+-]{0,99}", "a system package such as rsync")),
        # Conflicts between Python packages kept on purpose, each as "package".
        "keep_conflicts": ListOf(PYTHON_PACKAGE),
    },
    required = frozenset({"name"}),
)

INVENTORY_NAME = Text(r"[a-z0-9][a-z0-9_-]{0,62}", "an inventory's folder name")
REPOSITORY_PATH = Text(r"(?!.*(?:^|/)\.\.(?:/|$))[A-Za-z0-9_@+-][A-Za-z0-9_./@+-]{0,250}",
                       "a path in the repository")
# A folder or file inside the inventory's own folder, never its inventory.yml or above it.
OWN_PATH = Text(r"(?!inventory\.yml/*$)(?!.*(?:^|/)\.\.?(?:/|$))[A-Za-z0-9_@+-]"
                r"[A-Za-z0-9_./@+-]{0,250}", "a folder or file in the inventory's folder, "
                "such as hosts or cloud/aws_ec2.yml")
# Never starting with "@" (Ansible reads patterns from that file on the server) or "-" (read as an
# option), after any whitespace.
HOST_PATTERN = Text(r"(?!\s*[@-])[^\n]{1,500}",
                    "a host pattern such as web:&prod, not starting with @ or -")
# A YAML file inside the inventory's own folder: a rules source's constructed plugin config.
RULES_PATH = Text(r"(?!inventory\.ya?ml$)(?!.*(?:^|/)\.)[A-Za-z0-9_@+-]"
                  r"[A-Za-z0-9_./@+-]{0,245}\.ya?ml", "a YAML file in the inventory's folder, "
                  "such as rules.yml")
SOURCE_KEYS  = ("files", "project", "inventory", "rules")


def one_source_kind(value: dict[str, Any], path: Path) -> list[Problem]:
    """A source is the inventory's own files, a project's file, another inventory or the
    inventory's rules, one."""
    kinds = [name for name in SOURCE_KEYS if name in value]
    if len(kinds) != 1:
        return [Problem(path, "Give one of files, project, inventory or rules"
                              + (f", not {' and '.join(kinds)}." if kinds else "."))]
    if "project" in value and "path" not in value:
        return [Problem((*path, "project"), "A project's file needs its path.")]
    wrong: list[str] = [name for name in ("repository", "path")
                        if name in value and "project" not in value]
    wrong += ["limit"] if "limit" in value and "inventory" not in value else []
    return [Problem((*path, name), f"“{name}” belongs to a source that "
                    + ("filters another inventory." if name == "limit" else "is a project's file."))
            for name in wrong]


def one_inventory_kind(value: dict[str, Any], path: Path) -> list[Problem]:
    """An inventory is a list of sources, or (as written before sources) its own files, a
    project's file, a filter of another, or a combination; never two of those at once."""
    kinds = [name for name in ("sources", "source", "from", "combine") if name in value]
    if len(kinds) > 1:
        return [Problem(path, f"Give one of sources, source, from or combine, not "
                              f"{' and '.join(kinds)}.")]
    if "limit" in value and "from" not in value:
        return [Problem((*path, "limit"), "A limit filters another inventory; name it with from.")]
    if "from" in value and "limit" not in value:
        return [Problem((*path, "from"), "A filtered inventory needs a limit, such as web:&prod.")]
    names = [str(source.get("name")) for source in value.get("sources", [])
             if isinstance(source, dict)]
    twice = sorted({name for name in names if names.count(name) > 1})
    if twice:
        return [Problem((*path, "sources"), f"Each source needs a name of its own; "
                                            f"{', '.join(twice)} is used twice.")]
    # Rules work on the hosts Ansible has already read, so they come after some source.
    listed = value.get("sources", [])
    if isinstance(listed, list) and listed and isinstance(listed[0], dict) and "rules" in listed[0]:
        return [Problem((*path, "sources", 0), "Rules work on the hosts of the sources before "
                                               "them; put this source after those.")]
    return []


INVENTORY_SOURCE = Record(
    fields   = {
        "name"      : NAME,
        # A folder or file of the inventory's own: hosts, or cloud/aws_ec2.yml.
        "files"     : OWN_PATH,
        # A file in a project's repository, kept up to date by its sync.
        "project"   : Text(SLUG, "a project's folder name"),
        "repository": Text(r"[a-z0-9][a-z0-9_-]{0,30}", "a repository's name"),
        "path"      : REPOSITORY_PATH,
        # Another inventory's hosts, those matching an Ansible host pattern if one is given.
        "inventory" : INVENTORY_NAME,
        "limit"     : HOST_PATTERN,
        # Groups and variables from conditions on the hosts of the sources before it: a file of
        # the inventory's own for Ansible's constructed plugin, held to an allowlist.
        "rules"     : RULES_PATH,
    },
    required = frozenset({"name"}),
    checks   = (one_source_kind,),
)

INVENTORY_FILE = Record(
    fields   = {
        "name"       : NAME,
        "description": DESCRIPTION,
        # Where its hosts come from, in order; each read on its own, all merged as Ansible does.
        "sources"    : ListOf(INVENTORY_SOURCE, allow_single=False),
        # Written before sources, still read (as one source each): a project's file, a filter
        # of another inventory, or several inventories; with none, its own hosts/ folder.
        "source"     : Record(fields={"project"   : Text(SLUG, "a project's folder name"),
                                      "repository": Text(r"[a-z0-9][a-z0-9_-]{0,30}",
                                                         "a repository's name"),
                                      "path"      : REPOSITORY_PATH},
                              required=frozenset({"project", "path"})),
        "from"       : INVENTORY_NAME,
        "limit"      : HOST_PATTERN,
        "combine"    : ListOf(INVENTORY_NAME, allow_single=False),
        # Credentials a dynamic source needs (a cloud token, say), given to anything that reads it.
        "credentials": ListOf(CREDENTIAL_NAME),
        # Library collections a dynamic source's plugin comes from (community.proxmox, say),
        # likewise given to anything that reads it.
        "collections": ListOf(COLLECTION),
        # Runs use the hosts as last read; older than this many minutes, they read them first.
        # Left out, only when asked (or never read yet); 0, before every run.
        "cache_minutes": Whole(0, 525_600),
    },
    required = frozenset({"name"}),
    checks   = (one_inventory_kind,),
)

LIBRARY_FILE = Record(fields={
    # Refuse collection versions Galaxy has no signature for.
    "require_signatures": Flag(),
    "collections": MapOf(COLLECTION, Record(
        fields   = {"version": Text(r"[0-9][0-9A-Za-z.+-]{0,63}", "a version such as 9.5.0"),
                    "source" : Choice(("galaxy",))},
        required = frozenset({"version"}))),
})

PROJECT_FILE = Record(
    fields   = {
        "name"        : NAME,
        "description" : DESCRIPTION,
        "owner"       : OneOf((Text(TEAM), Text(PERSON)),
                              "a team such as team:web-ops, or a person"),
        "repository"  : REPOSITORY,
        "repositories": MapOf(REPOSITORY_NAME, REPOSITORY),
        "collections" : ListOf(COLLECTION),
        # How long this project's run output is kept, instead of the instance's default.
        "retention"   : RUN_RETENTION,
        # Settings of the repository's ansible.cfg allowed beyond the reviewed list
        # (running/ansible_cfg.py); only the organization's administrators may add to it.
        "ansible_cfg" : Record(fields={"allow": ListOf(ANSIBLE_SETTING)}),
        # The organization's environment its runs use; ``default`` when not named.
        "environment" : Text(SLUG, "an environment's file name, such as web-tools"),
    },
    required = frozenset({"name"}),
    checks   = (one_way_to_name_repositories,),
)
