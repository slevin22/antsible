"""Web routes for keys: what an organization's keys are and whether their secrets are set, and
setting or removing a secret. Secrets go in and never come out (docs/SECURITY.md 2.4).
"""

# =============================================================================
# Imports
# =============================================================================

from http   import HTTPStatus
from typing import Any

from ansible_log_viewer.access        import WHOLE_ORGANIZATION, Thing
from ansible_log_viewer.activity      import who
from ansible_log_viewer.auth.identity import Identity
from ansible_log_viewer.auth_routes   import Reply, problem
from ansible_log_viewer.config.model  import Key, KeyType, Organization, builtin_types
from ansible_log_viewer.org_routes    import NOT_FOUND, OrgRoutes
from ansible_log_viewer.vault.store   import SecretInfo, Vault


# =============================================================================
# Constants
# =============================================================================

RECENT_SIGN_IN_SECONDS = 15 * 60
MAX_VALUE_CHARACTERS   = 64 * 1024
IN_VAULT               = "vault"

SIGN_IN_AGAIN = "Sign in again to change secrets; your sign-in is more than 15 minutes old."
VAULT_CLOSED  = ("The vault has no master key, so secrets cannot be stored. See the Keys page "
                 "for how to make one.")


# =============================================================================
# Helpers
# =============================================================================

def _stored_view(info: SecretInfo | None) -> dict[str, Any] | None:
    if info is None:
        return None
    return {"fields" : list(info.fields), "version": info.version,
            "by"     : info.set_by,       "at"     : info.set_at}


def _type_view(kind: KeyType) -> dict[str, Any]:
    return {"name": kind.name, "description": kind.description, "builtin": kind.builtin,
            "file": kind.file, "needs": list(kind.needs), "may_have": list(kind.may_have),
            "fields": [{"name": item.name, "label": item.label, "help": item.help,
                        "secret": item.secret, "multiline": item.multiline,
                        "required": item.required, "choices": list(item.choices),
                        "default": item.default} for item in kind.fields],
            "inject": {"env": kind.env, "vars": kind.vars, "files": kind.files}}


def _values_problem(key: Key, values: Any) -> str | None:
    """Why a set of values cannot be a secret of this key's kind, or ``None`` when it can."""
    needed, optional = key.needs, key.may_have
    if not isinstance(values, dict) or not all(isinstance(value, str) for value in values.values()):
        return "Values must be text."
    unknown = set(values) - set(needed) - set(optional)
    if unknown:
        return f"A {key.kind} key has no field {', '.join(sorted(unknown))}."
    linked = [field for field in values if field in key.links]
    if linked:
        name, _ = key.links[linked[0]]
        return f"“{linked[0]}” always comes from the key {name}; change it there."
    missing = [field for field in needed if not values.get(field) and field not in key.links]
    if missing:
        return f"A {key.kind} key needs {', '.join(missing)}."
    if any(len(value) > MAX_VALUE_CHARACTERS for value in values.values()):
        return "A value is longer than 64 KiB."
    return None


# =============================================================================
# Core Logic
# =============================================================================

class KeyRoutes:
    """Answers the key requests; the server only passes them on."""

    def __init__(self, orgs: OrgRoutes, vault: Vault) -> None:
        self.orgs  = orgs
        self.vault = vault

    def _organization(self, person: Identity | None, slug: str) -> Organization | None:
        found = self.orgs.watcher.config.organizations.get(slug)
        mine  = self.orgs.organizations_for(person)
        if found is None or not any(org.slug == slug for org in mine):
            return None
        return found

    def keys_of(self, person: Identity | None, slug: str) -> Reply:
        """An organization's keys a person may view, whether each secret is set, never a value."""
        organization = self._organization(person, slug)
        if organization is None:
            return problem(NOT_FOUND, HTTPStatus.NOT_FOUND)
        secrets = self.vault.of(slug).list() if self.vault.is_open else []
        stored  = {info.name: info for info in secrets}
        keys   = []
        for key in sorted(organization.keys.values(), key=lambda key: key.name.lower()):
            thing = Thing("key", key.name)
            if not self.orgs.allows(organization, person, "key.view", thing):
                continue
            needed, optional = key.needs, key.may_have
            keys.append({
                "name"       : key.name,
                "kind"       : key.kind,
                "description": key.description,
                "stored_in"  : key.stored,
                "needs"      : [field for field in needed if field not in key.links],
                "may_have"   : [field for field in optional if field not in key.links],
                "linked"     : {own: f"{name}.{field}" for own, (name, field) in key.links.items()},
                "set"        : _stored_view(stored.get(key.name)),
                "file"       : key.file, "line": key.line, "manages": key.manages,
                "links"      : {own: name if field == own else f"{name}.{field}"
                                for own, (name, field) in key.links.items()},
                "can_edit"   : self._can_edit(organization, person, thing),
                "can_change" : (key.stored == IN_VAULT and self.vault.is_open
                                and self.orgs.allows(organization, person, "key.set", thing)),
            })
        return Reply({"vault": {"open": self.vault.is_open, "source": self.vault.source},
                      "keys": keys,
                      "kinds": {slug: _type_view(kind)
                                for slug, kind in {**builtin_types(),
                                                   **organization.key_types}.items()},
                      "folder": f"orgs/{organization.slug}",
                      "can_create": self._can_edit(organization, person, WHOLE_ORGANIZATION)})

    def _can_edit(self, organization: Organization, person: Identity | None,
                  thing: Thing) -> bool:
        return self.orgs.is_admin(person) or self.orgs.allows(organization, person,
                                                              "config.edit", thing)

    def _changeable(self, person: Identity | None, signed_in_for: float | None,
                    body: dict[str, Any], action: str) -> tuple[Organization, Key] | Reply:
        """The key a change is for, or the reply refusing it."""
        slug, name   = body.get("org"), body.get("name")
        organization = self._organization(person, slug) if isinstance(slug, str) else None
        key          = None
        if organization is not None and isinstance(name, str):
            key = organization.keys.get(name)
        if organization is None or key is None:
            return problem(NOT_FOUND, HTTPStatus.NOT_FOUND)
        if not self.orgs.allows(organization, person, action, Thing("key", key.name)):
            self.orgs.activity.record(organization.slug, who(person), "refused",
                                      thing=f"key:{key.name}")
            return problem(NOT_FOUND, HTTPStatus.NOT_FOUND)
        if key.stored != IN_VAULT:
            return problem(f"This key's secret lives in {key.stored}, not in the vault.",
                           HTTPStatus.CONFLICT)
        if not self.vault.is_open:
            return problem(VAULT_CLOSED, HTTPStatus.CONFLICT)
        if self.orgs.requires_sign_in(person) and (
                signed_in_for is None or signed_in_for > RECENT_SIGN_IN_SECONDS):
            return Reply({"error": SIGN_IN_AGAIN, "sign_in_again": True}, HTTPStatus.FORBIDDEN)
        return organization, key

    def set_secret(self, person: Identity | None, signed_in_for: float | None,
                   body: dict[str, Any]) -> Reply:
        """Store a key's secret. The values are sealed at once and never sent back."""
        found = self._changeable(person, signed_in_for, body, "key.set")
        if isinstance(found, Reply):
            return found
        organization, key = found
        values = body.get("values")
        wrong  = _values_problem(key, values)
        if wrong is not None or not isinstance(values, dict):
            return problem(wrong or "Values must be text.", HTTPStatus.UNPROCESSABLE_ENTITY)
        kept = {field: value for field, value in values.items() if value}
        info = self.vault.of(organization.slug).put(key.name, key.kind, kept, who(person))
        self.orgs.activity.record(organization.slug, who(person), "key.set",
                                  thing=f"key:{key.name}",
                                  detail=f"fields {', '.join(info.fields)}, version {info.version}")
        return Reply(_stored_view(info))

    def remove_secret(self, person: Identity | None, signed_in_for: float | None,
                      body: dict[str, Any]) -> Reply:
        """Delete every copy of a key's secret."""
        found = self._changeable(person, signed_in_for, body, "key.remove")
        if isinstance(found, Reply):
            return found
        organization, key = found
        removed = self.vault.of(organization.slug).remove(key.name)
        if removed:
            self.orgs.activity.record(organization.slug, who(person), "key.removed",
                                      thing=f"key:{key.name}")
        return Reply({"removed": removed})

