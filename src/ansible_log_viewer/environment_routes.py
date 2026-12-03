"""Web routes for an organization's execution environments: each with what it holds, how its
build stands and which projects use it; building one, checking its Python packages before a
build, and testing a built image; and looking up Python packages on PyPI.

Viewing needs ``view`` on the library; building, checking and testing need what installing
into the library needs, since an environment's packages run in every project that uses it.
What an environment holds is changed by editing environments/<name>.yml (organization
administrators), through the config editor, like any other file.
"""

# =============================================================================
# Imports
# =============================================================================

import json
import re
import urllib.parse
import urllib.request

from dataclasses import asdict
from http        import HTTPStatus
from typing      import Any

from ansible_log_viewer.access        import WHOLE_ORGANIZATION
from ansible_log_viewer.activity      import who
from ansible_log_viewer.auth.identity import Identity
from ansible_log_viewer.auth_routes   import Reply, problem
from ansible_log_viewer.config.model  import DEFAULT_ENVIRONMENT, Environment, Organization
from ansible_log_viewer.environments  import Environments, environment_of, project_requirements
from ansible_log_viewer.projects      import ProjectFiles
from ansible_log_viewer.org_routes    import NOT_FOUND, OrgRoutes
from ansible_log_viewer.running.containers import podman


# =============================================================================
# Constants
# =============================================================================

PYPI         = "https://pypi.org/pypi/{name}/json"
PYPI_BYTES   = 8 * 1024 * 1024
PYPI_TIMEOUT = 10
PACKAGE_NAME = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,99}$")
SHOWN_VERSIONS = 30


# =============================================================================
# Helpers
# =============================================================================

def _environment_view(environment: Environment) -> dict[str, Any]:
    return {"slug": environment.slug, "name": environment.name,
            "description": environment.description, "ansible": environment.ansible,
            "base": environment.base, "collections": list(environment.collections),
            "python": environment.python, "system": list(environment.system),
            "keep_conflicts": list(environment.keep_conflicts), "file": environment.file}


def package_view(found: dict[str, Any]) -> dict[str, Any]:
    """What the Python packages tab shows of PyPI's answer: name, summary, versions (newest
    first) and the size of the latest's files."""
    info     = found.get("info", {}) if isinstance(found.get("info"), dict) else {}
    releases = found.get("releases", {}) if isinstance(found.get("releases"), dict) else {}
    latest   = str(info.get("version", ""))
    urls     = found.get("urls", []) if isinstance(found.get("urls"), list) else []
    sizes    = [item.get("size", 0) for item in urls if isinstance(item, dict)]
    ordered  = [version for version, files in releases.items() if files][::-1]
    return {"name": str(info.get("name", "")), "summary": str(info.get("summary") or "")[:300],
            "latest": latest, "versions": ordered[:SHOWN_VERSIONS],
            "size": max(sizes) if sizes else 0,
            "requires_python": str(info.get("requires_python") or ""),
            "page": f"https://pypi.org/project/{urllib.parse.quote(str(info.get('name', '')))}/"}


# =============================================================================
# Core Logic
# =============================================================================

class EnvironmentRoutes:
    """Answers environment requests; the server only passes them on."""

    def __init__(self, orgs: OrgRoutes, environments: Environments,
                 files: ProjectFiles | None = None) -> None:
        self.orgs         = orgs
        self.environments = environments
        self.files        = files

    def _offered(self, organization: Organization, environment: Environment,
                 ) -> list[dict[str, Any]]:
        """What the repositories of the projects using an environment say they need and it does
        not have yet, by project, to offer adding."""
        if self.files is None:
            return []
        have = {name.lower() for name in environment.python}
        offered = []
        for project in organization.projects.values():
            if project.environment != environment.slug:
                continue
            for root in self.files.roots(organization.slug, project).values():
                needs  = project_requirements(root)
                python = [line for line in needs["python"]
                          if re.split(r"[<>=!~;\[ ]", line, maxsplit=1)[0].lower() not in have]
                collections = [name for name in needs["collections"]
                               if name not in environment.collections]
                if python or collections:
                    offered.append({"project": project.name, "python": python,
                                    "collections": collections,
                                    "in_library": [name for name in collections
                                                   if name in organization.library]})
        return offered

    def _found(self, person: Identity | None, slug: str, action: str) -> Organization | None:
        organization = self.orgs.member_of(person, slug)
        if organization is None or not self.orgs.allows(organization, person, action,
                                                        WHOLE_ORGANIZATION):
            return None
        return organization

    def _environment(self, person: Identity | None, body: dict[str, Any], action: str,
                     ) -> tuple[Organization, Environment] | Reply:
        slug, name = body.get("org"), body.get("env")
        if not isinstance(slug, str) or not isinstance(name, str):
            return problem(NOT_FOUND, HTTPStatus.NOT_FOUND)
        organization = self._found(person, slug, action)
        if organization is None:
            if self.orgs.member_of(person, slug) is not None:
                self.orgs.activity.record(slug, who(person), "refused", thing=f"environment:{name}")
            return problem(NOT_FOUND, HTTPStatus.NOT_FOUND)
        if name != DEFAULT_ENVIRONMENT and name not in organization.environments:
            return problem(NOT_FOUND, HTTPStatus.NOT_FOUND)
        return organization, environment_of(organization, self.orgs.watcher.config.instance, name)

    # -- reading --------------------------------------------------------------

    def environments_of(self, person: Identity | None, slug: str) -> Reply:
        """Every environment of an organization (the built-in default too), with its build."""
        organization = self._found(person, slug, "library.view")
        if organization is None:
            return problem(NOT_FOUND, HTTPStatus.NOT_FOUND)
        instance = self.orgs.watcher.config.instance
        slugs    = [DEFAULT_ENVIRONMENT, *sorted(name for name in organization.environments
                                                 if name != DEFAULT_ENVIRONMENT)]
        listed = []
        for name in slugs:
            environment = environment_of(organization, instance, name)
            recipe = self.environments.recipe(organization, environment)
            image  = self.environments.image(organization.slug, environment, recipe)
            listed.append({
                **_environment_view(environment),
                "builtin"  : name not in organization.environments,
                "image"    : image,
                "ready"    : self.environments.image_exists(image),
                "status"   : asdict(self.environments.status(organization.slug, name)),
                "needed_by_collections": recipe["needed_by_collections"],
                "offered"  : self._offered(organization, environment),
                "projects" : [{"slug": project.slug, "name": project.name}
                              for project in organization.projects.values()
                              if project.environment == name],
            })
        return Reply({"environments": listed, "podman": podman() is not None,
                      "can_build": self.orgs.is_admin(person) or self.orgs.allows(
                          organization, person, "library.install", WHOLE_ORGANIZATION),
                      "can_edit": self.orgs.is_admin(person) or self.orgs.allows(
                          organization, person, "organization.admin", WHOLE_ORGANIZATION),
                      "library": sorted(organization.library)})

    def log_of(self, person: Identity | None, slug: str, name: str) -> Reply:
        """An environment's latest build log."""
        found = self._environment(person, {"org": slug, "env": name}, "library.view")
        if isinstance(found, Reply):
            return found
        return Reply({"log": self.environments.log(found[0].slug, name)})

    def package(self, person: Identity | None, slug: str, name: str) -> Reply:
        """One Python package on PyPI, by its exact name."""
        if self._found(person, slug, "library.view") is None:
            return problem(NOT_FOUND, HTTPStatus.NOT_FOUND)
        if not PACKAGE_NAME.match(name):
            return problem("Give a package's exact name, such as boto3.",
                           HTTPStatus.UNPROCESSABLE_ENTITY)
        address = PYPI.format(name=urllib.parse.quote(name))
        try:
            # The address is fixed but for the checked, quoted name.
            with urllib.request.urlopen(address, timeout=PYPI_TIMEOUT) as reply:  # noqa: S310
                body = reply.read(PYPI_BYTES + 1)
            found = json.loads(body) if len(body) <= PYPI_BYTES else None
        except urllib.error.HTTPError as error:
            return problem(f"PyPI has no package called {name}." if error.code == 404 else
                           f"PyPI answered {error.code}.", HTTPStatus.NOT_FOUND)
        except (OSError, ValueError):
            return problem("PyPI could not be reached.", HTTPStatus.BAD_GATEWAY)
        if not isinstance(found, dict):
            return problem("PyPI's answer could not be read.", HTTPStatus.BAD_GATEWAY)
        return Reply(package_view(found))

    # -- building and checking ------------------------------------------------

    def build(self, person: Identity | None, _age: float | None, body: dict[str, Any]) -> Reply:
        """Start building an environment."""
        found = self._environment(person, body, "library.install")
        if isinstance(found, Reply):
            return found
        organization, environment = found
        if podman() is None:
            return problem("Podman is not installed on this server, so environments cannot be "
                           "built.", HTTPStatus.SERVICE_UNAVAILABLE)
        started = self.environments.build(organization, environment)
        if started:
            self.orgs.activity.record(organization.slug, who(person), "environment.build",
                                      thing=f"environment:{environment.slug}")
        return Reply({"started": started}, HTTPStatus.ACCEPTED if started else HTTPStatus.OK)

    def check(self, person: Identity | None, _age: float | None, body: dict[str, Any]) -> Reply:
        """Work out an environment's Python packages without building it, with any conflicts."""
        found = self._environment(person, body, "library.install")
        if isinstance(found, Reply):
            return found
        return Reply(self.environments.resolve(*found))

    def test(self, person: Identity | None, _age: float | None, body: dict[str, Any]) -> Reply:
        """What a built environment holds, and pip's conflicts in it."""
        found = self._environment(person, body, "library.install")
        if isinstance(found, Reply):
            return found
        organization, environment = found
        recipe = self.environments.recipe(organization, environment)
        image  = self.environments.image(organization.slug, environment, recipe)
        if not self.environments.image_exists(image):
            return problem("Build it first; this version of it has not been built.",
                           HTTPStatus.CONFLICT)
        return Reply(self.environments.check(image))
