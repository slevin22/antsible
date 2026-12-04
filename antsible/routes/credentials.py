"""Web routes for credentials: what an organization's credentials are and whether their secrets
are set, and setting or removing a secret. Secrets go in and never come out (docs/SECURITY.md 2.4).
"""

# =============================================================================
# Imports
# =============================================================================

from collections.abc import Callable
from http            import HTTPStatus
from typing          import Any

from antsible.access        import WHOLE_ORGANIZATION, Thing
from antsible.activity      import who
from antsible.auth.identity import Identity
from antsible.routes.auth   import Reply, problem
from antsible.config.model  import LEVELS, Credential, CredentialType, Organization, builtin_types
from antsible.routes.orgs   import NOT_FOUND, OrgRoutes
from antsible.redaction     import MIN_KNOWN_LENGTH
from antsible.vault.store   import SecretInfo, Vault
from antsible.handoff       import HandoffFailed, secret_of
from antsible.secret_managers import (ONEPASSWORD_OFF, ManagerFailed, OnePassword, op_installed,
                                      op_version)
from antsible.vault.sealing import wipe


# =============================================================================
# Constants
# =============================================================================

MAX_VALUE_CHARACTERS   = 64 * 1024
# A new secret is long enough that guessing it, a few tries a day before the guesser is paused,
# is hopeless; and is not one of the passwords everyone tries first.
MIN_SECRET_LENGTH      = 8
COMMON_SECRETS = frozenset({
    "password", "password1", "password123", "passw0rd", "p@ssw0rd", "12345678", "123456789",
    "1234567890", "qwertyuiop", "qwerty123", "iloveyou", "sunshine", "princess", "football",
    "baseball", "welcome1", "welcome123", "changeme", "changeme123", "letmein1", "admin123",
    "administrator", "trustno1", "abc12345", "abcd1234", "11111111", "00000000", "secret123",
    "superman", "dragon123", "monkey123", "master123", "computer", "internet", "starwars",
})
IN_VAULT               = "vault"

VAULT_CLOSED  = ("The vault has no master key, so secrets cannot be stored. See the Credentials "
                 "page for how to make one.")
ROUTINE       = ("{fields} is something people type every day here (a host or group name, or a "
                 "template's default). The log would hide it everywhere, and anyone typing it "
                 "would be counted as guessing a secret and soon paused. Choose another; Generate "
                 "makes a strong one.")
ROUTINE_ADMIN = " As an administrator you may save it anyway."


# =============================================================================
# Helpers
# =============================================================================

def _stored_view(info: SecretInfo | None) -> dict[str, Any] | None:
    if info is None:
        return None
    return {"fields" : list(info.fields), "version": info.version,
            "by"     : info.set_by,       "at"     : info.set_at}


def _type_view(kind: CredentialType) -> dict[str, Any]:
    return {"name": kind.name, "description": kind.description, "builtin": kind.builtin,
            "file": kind.file, "needs": list(kind.needs), "may_have": list(kind.may_have),
            "fields": [{"name": item.name, "label": item.label, "help": item.help,
                        "secret": item.secret, "multiline": item.multiline,
                        "required": item.required, "choices": list(item.choices),
                        "default": item.default} for item in kind.fields],
            "inject": {"env": kind.env, "vars": kind.vars, "files": kind.files}}


def _short_secret(credential: Credential, kind: CredentialType | None,
                  values: dict[str, str]) -> str | None:
    """Why a secret field's value is too short for the log to hide, or ``None``."""
    secret = {item.name for item in kind.fields if item.secret} if kind is not None \
        else set(values)
    short  = sorted(name for name, value in values.items()
                    if name in secret and value and len(value.strip()) < MIN_SECRET_LENGTH)
    if short:
        return (f"{', '.join(short)} must be {MIN_SECRET_LENGTH} characters or more: a shorter "
                f"secret is easy to guess. Generate makes a strong one.")
    weak = sorted(name for name, value in values.items()
                  if name in secret and value and (value.strip().lower() in COMMON_SECRETS
                                                   or len(set(value.strip())) <= 2))
    if weak:
        return (f"{', '.join(weak)} is one of the passwords everyone tries first. Choose another, "
                f"or let Generate make one.")
    return None


def _template_values(organization: Organization) -> set[str]:
    """The values templates fill in by themselves: limits, tags, variables and survey defaults."""
    found: set[str] = set()
    def add(value: Any) -> None:
        if isinstance(value, str):
            found.add(value)
        elif isinstance(value, dict):
            for item in value.values():
                add(item)
        elif isinstance(value, (list, tuple)):
            for item in value:
                add(item)
    for project in organization.projects.values():
        for template in project.templates.values():
            add([template.limit, template.tags, template.skip_tags, template.vars,
                 [question.default for question in template.survey]])
    return found


def _values_problem(credential: Credential, values: Any) -> str | None:
    """Why a set of values cannot be a secret of this credential's kind, or ``None`` when it can."""
    needed, optional = credential.needs, credential.may_have
    if not isinstance(values, dict) or not all(isinstance(value, str) for value in values.values()):
        return "Values must be text."
    unknown = set(values) - set(needed) - set(optional)
    if unknown:
        return f"A {credential.kind} credential has no field {', '.join(sorted(unknown))}."
    linked = [field for field in values if field in credential.links]
    if linked:
        name, _ = credential.links[linked[0]]
        return f"“{linked[0]}” always comes from the credential {name}; change it there."
    missing = [field for field in needed if not values.get(field) and field not in credential.links]
    if missing:
        return f"A {credential.kind} credential needs {', '.join(missing)}."
    if any(len(value) > MAX_VALUE_CHARACTERS for value in values.values()):
        return "A value is longer than 64 KiB."
    return None


# =============================================================================
# Core Logic
# =============================================================================

class CredentialRoutes:
    """Answers the credential requests; the server only passes them on."""

    def __init__(self, orgs: OrgRoutes, vault: Vault) -> None:
        self.orgs  = orgs
        self.vault = vault
        # The host names an organization's inventories hold, when the server knows them, to
        # warn of a secret that is part of one (and so easy to guess).
        self.host_names: Callable[[Organization], set[str]] = lambda _organization: set()
        # Its group names too: with host names, values people type every day.
        self.group_names: Callable[[Organization], set[str]] = lambda _organization: set()

    def _organization(self, person: Identity | None, slug: str) -> Organization | None:
        return self.orgs.member_of(person, slug)

    def credentials_of(self, person: Identity | None, slug: str) -> Reply:
        """An organization's credentials a person may view, whether each secret is set; never a
        value."""
        organization = self._organization(person, slug)
        if organization is None:
            return problem(NOT_FOUND, HTTPStatus.NOT_FOUND)
        secrets = self.vault.of(slug).list() if self.vault.is_open else []
        stored  = {info.name: info for info in secrets}
        credentials = []
        for credential in sorted(organization.credentials.values(),
                                 key=lambda credential: credential.name.lower()):
            thing = Thing("credential", credential.name)
            if not self.orgs.allows(organization, person, "credential.view", thing):
                continue
            needed, optional = credential.needs, credential.may_have
            credentials.append({
                "name"       : credential.name,
                "kind"       : credential.kind,
                "description": credential.description,
                "stored_in"  : credential.stored,
                "needs"      : [field for field in needed if field not in credential.links],
                "may_have"   : [field for field in optional if field not in credential.links],
                "linked"     : {own: f"{name}.{field}"
                                for own, (name, field) in credential.links.items()},
                "set"        : _stored_view(stored.get(credential.name)),
                "file"       : credential.file, "line": credential.line,
                "manages"    : credential.manages,
                "links"      : {own: name if field == own else f"{name}.{field}"
                                for own, (name, field) in credential.links.items()},
                "can_edit"   : self._can_edit(organization, person, thing),
                "can_change" : (credential.stored == IN_VAULT and self.vault.is_open
                                and self.orgs.allows(organization, person, "credential.set",
                                                     thing)),
            })
        holder = _token_holder(organization)
        return Reply({"vault": {"open": self.vault.is_open, "source": self.vault.source},
                      "credentials": credentials,
                      # How this organization reads 1Password: whether the server offers it,
                      # whether op is installed, which credential holds its service-account
                      # token, whether that is set, and whether the organization uses it at all.
                      "onepassword": {
                          "offered"  : self.orgs.watcher.config.instance.offers("onepassword"),
                          "installed": op_installed(),
                          "token"    : holder.name if holder else None,
                          "connected": holder is not None and (holder.stored != IN_VAULT
                                                               or holder.name in stored),
                          "used"     : _uses_onepassword(organization),
                      },
                      # Server administrators may switch integrations in Server settings.
                      "server_admin": self.orgs.is_admin(person),
                      "kinds": {slug: _type_view(kind)
                                for slug, kind in {**builtin_types(),
                                                   **organization.credential_types}.items()},
                      "folder": f"orgs/{organization.slug}",
                      "can_create": self._can_edit(organization, person, WHOLE_ORGANIZATION)})

    def browse_onepassword(self, person: Identity | None, _signed_in_for: float | None,
                           body: dict[str, Any]) -> Reply:
        """What a 1Password service account can see, to check its token and to build secret
        references: its vaults' names, one vault's item titles, or one item's field names (never
        their values). With ``token``, a token being tried before it is kept; otherwise the
        organization's own. For people who may edit the organization's config, not API tokens."""
        slug = body.get("org")
        organization = self._organization(person, slug) if isinstance(slug, str) else None
        if organization is None or not self._can_edit(organization, person, WHOLE_ORGANIZATION):
            return problem(NOT_FOUND, HTTPStatus.NOT_FOUND)
        if person is not None and person.scope is not None:
            return problem("API tokens cannot browse 1Password.", HTTPStatus.FORBIDDEN)
        if not self.orgs.watcher.config.instance.offers("onepassword"):
            return problem(ONEPASSWORD_OFF, HTTPStatus.CONFLICT)
        token = self._onepassword_token(organization, body.get("token"))
        if isinstance(token, Reply):
            return token
        manager = OnePassword(token)
        wipe(token)
        vault, item = body.get("vault"), body.get("item")
        try:
            if isinstance(vault, str) and isinstance(item, str):
                return Reply({"fields": manager.fields(vault, item)})
            if isinstance(vault, str):
                return Reply({"items": manager.items(vault)})
            return Reply({"vaults": manager.vaults()})
        except ManagerFailed as failed:
            return problem(str(failed), HTTPStatus.BAD_GATEWAY)
        finally:
            manager.close()

    def integrations(self, person: Identity | None) -> Reply:
        """The secret integrations, for Server settings: whether each is offered, whether it can
        work on this server, and which organizations have connected it. For server
        administrators."""
        if person is None:
            return problem("Admin sign-in is required.", HTTPStatus.UNAUTHORIZED)
        if not self.orgs.is_admin(person) or person.scope is not None:
            return problem("Only the server's administrators see its integrations.",
                           HTTPStatus.FORBIDDEN)
        config = self.orgs.watcher.config
        connected = []
        for organization in sorted(config.organizations.values(),
                                   key=lambda organization: organization.name.lower()):
            holder = _token_holder(organization)
            if holder is None:
                continue
            kept = holder.stored != IN_VAULT or (self.vault.is_open and any(
                info.name == holder.name for info in self.vault.of(organization.slug).list()))
            connected.append({"slug": organization.slug, "name": organization.name,
                              "token_set": kept,
                              "credentials": sum(credential.stored.startswith("op://")
                                                 for credential in
                                                 organization.credentials.values())})
        version = op_version()
        return Reply({
            "written": dict(config.instance.integrations),
            "integrations": [
                {"id": "onepassword", "name": "1Password", "built": True,
                 "offered": config.instance.offers("onepassword"),
                 "installed": version is not None or op_installed(), "version": version,
                 "organizations": connected},
                {"id": "cyberark", "name": "CyberArk (CCP)", "built": False, "offered": False,
                 "installed": False, "version": None, "organizations": []},
            ]})

    def _onepassword_token(self, organization: Organization, given: Any) -> bytearray | Reply:
        """The token to browse with: one being tried, or the organization's own."""
        if isinstance(given, str) and given.strip():
            return bytearray(given.strip().encode("utf-8"))
        holder = _token_holder(organization)
        if holder is None:
            return problem("This organization has no 1Password token yet: connect 1Password on "
                           "the Credentials page first.", HTTPStatus.CONFLICT)
        if holder.stored == IN_VAULT and not self.vault.is_open:
            return problem(VAULT_CLOSED, HTTPStatus.CONFLICT)
        try:
            found = secret_of(self.vault.of(organization.slug), holder, "token")
        except HandoffFailed as failed:
            return problem(str(failed), HTTPStatus.CONFLICT)
        token = found.pop("token", bytearray())
        for value in found.values():
            wipe(value)
        if not token:
            return problem(f"The credential {holder.name} has no token set yet.",
                           HTTPStatus.CONFLICT)
        return token

    def _can_edit(self, organization: Organization, person: Identity | None,
                  thing: Thing) -> bool:
        return self.orgs.is_admin(person) or self.orgs.allows(organization, person,
                                                              "config.edit", thing)

    def _changeable(self, person: Identity | None, signed_in_for: float | None,
                    body: dict[str, Any], action: str) -> tuple[Organization, Credential] | Reply:
        """The credential a change is for, or the reply refusing it."""
        slug, name   = body.get("org"), body.get("name")
        organization = self._organization(person, slug) if isinstance(slug, str) else None
        credential          = None
        if organization is not None and isinstance(name, str):
            credential = organization.credentials.get(name)
        if organization is None or credential is None:
            return problem(NOT_FOUND, HTTPStatus.NOT_FOUND)
        if not self.orgs.allows(organization, person, action, Thing("credential", credential.name)):
            self.orgs.activity.record(organization.slug, who(person), "refused",
                                      thing=f"credential:{credential.name}")
            return problem(NOT_FOUND, HTTPStatus.NOT_FOUND)
        if credential.stored != IN_VAULT:
            return problem(f"This credential's secret lives in {credential.stored}, not in the "
                           f"vault.", HTTPStatus.CONFLICT)
        if not self.vault.is_open:
            return problem(VAULT_CLOSED, HTTPStatus.CONFLICT)
        # A script's token must be one made at edit level or above (its person's own right to
        # the credential was checked above, capped by it).
        if person is not None and person.scope is not None \
                and LEVELS.index(person.scope.level) < LEVELS.index("edit"):
            return problem("Only a token made at edit level or above may change secrets.",
                           HTTPStatus.FORBIDDEN)
        return organization, credential

    def set_secret(self, person: Identity | None, signed_in_for: float | None,
                   body: dict[str, Any]) -> Reply:
        """Store a credential's secret. The values are sealed at once and never sent back."""
        found = self._changeable(person, signed_in_for, body, "credential.set")
        if isinstance(found, Reply):
            return found
        organization, credential = found
        values = body.get("values")
        wrong  = _values_problem(credential, values)
        kinds = {**builtin_types(), **organization.credential_types}
        if wrong is None and isinstance(values, dict):
            wrong = _short_secret(credential, kinds.get(credential.kind), values)
        if wrong is not None or not isinstance(values, dict):
            return problem(wrong or "Values must be text.", HTTPStatus.UNPROCESSABLE_ENTITY)
        routine = self._routine_fields(organization, credential, kinds.get(credential.kind), values)
        admin   = self.orgs.is_admin(person) or self.orgs.allows(
            organization, person, "organization.admin", WHOLE_ORGANIZATION)
        if routine and not (body.get("override") is True and admin):
            return Reply({"error": ROUTINE.format(fields=", ".join(routine))
                                   + (ROUTINE_ADMIN if admin else ""),
                          "code": "routine-secret", "may_override": admin},
                         HTTPStatus.UNPROCESSABLE_ENTITY)
        kept = {field: value for field, value in values.items() if value}
        info = self.vault.of(organization.slug).put(credential.name, credential.kind, kept,
                                                    who(person))
        self.orgs.activity.record(organization.slug, who(person), "credential.set",
                                  thing=f"credential:{credential.name}",
                                  detail=f"fields {', '.join(info.fields)}, version {info.version}"
                                         + (", saved although people type it" if routine else ""))
        reply = _stored_view(info) or {}
        if self._in_host_names(organization, credential, kinds.get(credential.kind), kept):
            # Which host is never said: that would tell the reader part of the secret.
            reply["warning"] = ("Saved, but this secret appears inside a host name in the "
                                "organization's inventories, so it is probably easy to guess. "
                                "Consider choosing another.")
        return Reply(reply)

    def _routine_fields(self, organization: Organization, credential: Credential,
                        kind: CredentialType | None, values: dict[str, str]) -> list[str]:
        """The secret fields whose value people type every day here, compared without case."""
        secret  = {item.name for item in kind.fields if item.secret} if kind is not None \
            else set(values)
        routine = {value.strip().lower() for value in (self.host_names(organization)
                                                       | self.group_names(organization)
                                                       | _template_values(organization))}
        return sorted(name for name, value in values.items()
                      if name in secret and value and value.strip().lower() in routine)

    def _in_host_names(self, organization: Organization, credential: Credential,
                       kind: CredentialType | None, values: dict[str, str]) -> bool:
        secret = {item.name for item in kind.fields if item.secret} if kind is not None \
            else set(values)
        found  = [value.strip().lower() for name, value in values.items()
                  if name in secret and len(value.strip()) >= MIN_KNOWN_LENGTH
                  and "\n" not in value.strip()]
        if not found:
            return False
        hosts = [name.lower() for name in self.host_names(organization)]
        return any(value in host for value in found for host in hosts)

    def remove_secret(self, person: Identity | None, signed_in_for: float | None,
                      body: dict[str, Any]) -> Reply:
        """Delete every copy of a credential's secret."""
        found = self._changeable(person, signed_in_for, body, "credential.remove")
        if isinstance(found, Reply):
            return found
        organization, credential = found
        removed = self.vault.of(organization.slug).remove(credential.name)
        if removed:
            self.orgs.activity.record(organization.slug, who(person), "credential.removed",
                                      thing=f"credential:{credential.name}")
        return Reply({"removed": removed})


def _uses_onepassword(organization: Organization) -> bool:
    """Whether the organization keeps any secret in 1Password, or names its token credential."""
    return any(credential.manages == "onepassword" or credential.stored.startswith("op://")
               for credential in organization.credentials.values())


def _token_holder(organization: Organization) -> Credential | None:
    """The credential holding the organization's 1Password service-account token, if any."""
    return next((credential for credential in organization.credentials.values()
                 if credential.manages == "onepassword"), None)
