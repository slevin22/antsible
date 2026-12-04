"""Web routes for organizations: which ones a person may enter, their config files, their
activity, and which runs a person may see.

Every answer is worked out from the config in use and the access check in ``access``, so a
person never learns that another organization, or anything they may not view, exists.
"""

# =============================================================================
# Imports
# =============================================================================

import hashlib

from dataclasses import asdict

from collections.abc import Callable
from http            import HTTPStatus
from pathlib         import PurePosixPath
from typing          import Any

from antsible.access             import WHOLE_ORGANIZATION, Thing, may, organizations_for
from antsible.config.history     import ConfigHistory
from antsible.running.containers import podman
from antsible.activity           import SYSTEM, ActivityLog, who
from antsible.auth.identity      import Identity
from antsible.auth.service       import AuthService
from antsible.routes.auth        import Reply, problem
from antsible.config.loader      import ORGS_FOLDER, PROJECTS_FOLDER
from antsible.config.model       import (DEFAULT_ANSIBLE, DEFAULT_BASE, DEFAULT_ORG,
                                         TEMPLATE_DEFAULTABLE, Config, ConfigFile, Instance,
                                         Organization)
from antsible.config.watcher     import ConfigWatcher
from antsible.config.yaml_lines  import MAX_FILE_BYTES


# =============================================================================
# Constants
# =============================================================================

NOT_FOUND = "There is nothing here, or it is not yours to see."

ACTIVITY_LIMIT = 300


# =============================================================================
# Helpers
# =============================================================================

def _project_slug(file: ConfigFile) -> str | None:
    """The project folder a file lives in, if it lives in one."""
    parts = PurePosixPath(file.path).parts
    if len(parts) > 4 and parts[0] == ORGS_FOLDER and parts[2] == PROJECTS_FOLDER:
        return parts[3]
    return None


def thing_of_file(organization: Organization, file: ConfigFile) -> Thing:
    """What a person must be able to view to see a file: its project, or the organization."""
    project = organization.projects.get(_project_slug(file) or "")
    return Thing("project", project.name) if project is not None else WHOLE_ORGANIZATION


def run_place(config: Config, organization: str | None, project: str | None,
              inventory: str | None = None) -> tuple[Organization | None, Thing]:
    """The organization a run belongs to, and what a person must be able to view to see it.

    A run that names no organization belongs to the instance's default one, or to the stand-in
    used when none are configured. One that still has no home is for instance administrators.
    An inventory's read is seen by those who may see the inventory.
    """
    slug     = organization or config.instance.default_organization
    stand_in = config.organizations.get(DEFAULT_ORG)
    if slug is None and stand_in is not None and stand_in.is_stand_in:
        slug = DEFAULT_ORG
    found = config.organizations.get(slug or "")
    if found is None:
        return None, WHOLE_ORGANIZATION
    read = found.inventories.get(inventory or "")
    if read is not None:
        return found, Thing("inventory", read.name)
    named = found.projects.get(project or "")
    return found, Thing("project", named.name) if named is not None else WHOLE_ORGANIZATION


def _instance_rest(instance: Instance) -> dict[str, Any]:
    """The instance.yml settings Server settings' forms do not show all of, as written there
    (an environment value equal to Antsible's own is left out, which means the same)."""
    environments = {name: value for name, value, own in (
        ("ansible", instance.default_ansible, DEFAULT_ANSIBLE),
        ("base", instance.default_base, DEFAULT_BASE)) if value != own}
    return {key: value for key, value in (
        ("environments", environments), ("galaxy_keyring", instance.galaxy_keyring),
        ("integrations", dict(instance.integrations)),
        ("template_defaults", dict(instance.template_defaults))) if value}


def _file_view(file: ConfigFile) -> dict[str, Any]:
    return {"path": file.path, "kind": file.kind,
            "problems": [{"line": problem.line, "message": problem.message}
                         for problem in file.problems]}


# =============================================================================
# Core Logic
# =============================================================================

class OrgRoutes:
    """Answers the organization requests; the server only passes them on."""

    def __init__(self, watcher: ConfigWatcher, activity: ActivityLog, auth: AuthService) -> None:
        self.watcher  = watcher
        self.activity = activity
        self.auth     = auth
        # The config folder's history in Git, when the server keeps one.
        self.history: ConfigHistory | None = None

    def _is_open(self, person: Identity | None) -> bool:
        """With sign-in turned off, Antsible has one user, who may see and do everything."""
        return person is None and not self.auth.settings["access"]["require_sign_in"]

    def _everywhere(self, person: Identity | None) -> bool:
        """Whether a person may do anything in every organization: the one user with sign-in
        off, and instance administrators, who already may change every organization's files.
        An API token never counts, so a token keeps to its own grants."""
        return self._is_open(person) or self.auth.is_admin(person)

    def _can(self, organization: Organization, person: Identity | None, action: str,
             thing: Thing) -> bool:
        return self._everywhere(person) or may(organization, person, action, thing)

    def allows(self, organization: Organization, person: Identity | None, action: str,
               thing: Thing) -> bool:
        """Whether a person may take ``action`` on a thing; with sign-in off, the one user may."""
        return self._can(organization, person, action, thing)

    def organizations_for(self, person: Identity | None) -> list[Organization]:
        """The organizations a person may enter."""
        return self._organizations_for(person)

    def member_of(self, person: Identity | None, slug: str) -> Organization | None:
        """The organization named ``slug``, if the person may enter it; else None, just as if
        it did not exist."""
        found = self.watcher.config.organizations.get(slug)
        if found is None or not any(org.slug == slug for org in self._organizations_for(person)):
            return None
        return found

    def requires_sign_in(self, person: Identity | None) -> bool:
        """Whether this person's actions are checked against a sign-in (not the single user)."""
        return not self._is_open(person)

    def is_admin(self, person: Identity | None) -> bool:
        """Whether a person looks after the whole instance (always, with sign-in off)."""
        return self._is_open(person) or self.auth.is_admin(person)

    def _organizations_for(self, person: Identity | None) -> list[Organization]:
        if self._everywhere(person):
            everything = self.watcher.config.organizations.values()
            return sorted(everything, key=lambda org: org.name.lower())
        found = organizations_for(self.watcher.config, person)
        if person is not None and person.scope is not None:
            # An API token reaches only the organization it was made for.
            return [org for org in found if org.slug == person.scope.organization]
        return found

    # -- runs -----------------------------------------------------------------

    def may_see_run(self, person: Identity | None, organization: str | None,
                    project: str | None, inventory: str | None = None) -> bool:
        """Whether a person may see a run that names this organization and project (or, for an
        inventory's read, inventory)."""
        found, thing = run_place(self.watcher.config, organization, project, inventory)
        if found is None:
            return self.is_admin(person)
        return self._can(found, person, "run.view", thing)

    def runs_in(self, person: Identity | None, slug: str, runs: list[dict[str, Any]],
                ) -> list[dict[str, Any]]:
        """The runs of one organization a person may see, plus those with no home for admins.

        Without an organization named, the person's first one is used.
        """
        config = self.watcher.config
        mine   = self._organizations_for(person)
        slug   = slug or (mine[0].slug if mine else "")
        shown  = []
        everywhere = self._everywhere(person)
        for run in runs:
            found, thing = run_place(config, run.get("organization"), run.get("project"),
                                     run.get("read_inventory"))
            if found is None and everywhere:
                shown.append({**run, "organization": None})
            elif (found is not None and found.slug == slug
                  and (everywhere or may(found, person, "run.view", thing))):
                project   = found.projects.get(run.get("project") or "")
                inventory = found.inventories.get(run.get("read_inventory") or "")
                shown.append({**run, "project_name": project.name if project else None,
                              **({"inventory_name": inventory.name} if inventory else {})})
        return shown

    # -- organizations --------------------------------------------------------

    def organizations(self, person: Identity | None) -> Reply:
        """The organizations a person may enter, and whether they look after the instance.

        Administrators also get organizations whose files have never loaded, so that they can
        open them on the Config page and see what is wrong.
        """
        config = self.watcher.config
        admin  = self.is_admin(person)
        listed = [{"slug": org.slug, "name": org.name, "broken": False, "accent": org.accent,
                   "admin": admin or self._can(org, person, "organization.admin",
                                               WHOLE_ORGANIZATION)}
                  for org in self._organizations_for(person)]
        if admin:
            unloaded = {file.organization for file in config.files
                        if file.organization and file.organization not in config.organizations}
            listed  += [{"slug": slug, "name": slug, "broken": True} for slug in sorted(unloaded)]
        return Reply({"instance": config.instance.name, "admin": admin, "organizations": listed,
                      # Whether runs are kept apart from the server, in containers.
                      "runs_separated": podman() is not None,
                      # What a template that leaves a setting out gets: the server's default
                      # (``server``), or else Antsible's own. The template form shows these.
                      "template_defaults": {
                          name: {"value": config.instance.template_defaults.get(name, builtin),
                                 "server": name in config.instance.template_defaults}
                          for name, builtin in TEMPLATE_DEFAULTABLE.items()},
                      **({"retention": config.instance.retention,
                          "default_organization": config.instance.default_organization,
                          # The rest of instance.yml, so a form saving part of it keeps the rest.
                          "instance_rest": _instance_rest(config.instance)}
                         if admin else {})})

    def template_defaults(self, person: Identity | None) -> Reply:
        """The server's template defaults, Antsible's own, and how many templates follow each
        (leave it out of their file) or set their own. For server administrators."""
        if person is None:
            return problem("Admin sign-in is required.", HTTPStatus.UNAUTHORIZED)
        if not self.is_admin(person) or person.scope is not None:
            return problem("Only the server's administrators see its template defaults.",
                           HTTPStatus.FORBIDDEN)
        config    = self.watcher.config
        templates = [template for organization in config.organizations.values()
                     for project in organization.projects.values()
                     for template in project.templates.values()]
        return Reply({"defaults": dict(config.instance.template_defaults),
                      "builtin" : dict(TEMPLATE_DEFAULTABLE),
                      "own"     : {name: sum(name in template.own for template in templates)
                                   for name in TEMPLATE_DEFAULTABLE},
                      "templates": len(templates)})

    # -- config ---------------------------------------------------------------

    def _visible_files(self, person: Identity | None, slug: str) -> list[ConfigFile]:
        config = self.watcher.config
        admin  = self.is_admin(person)
        found  = config.organizations.get(slug)
        files  = []
        for file in config.files:
            if file.organization is None:
                if admin:
                    files.append(file)
            elif file.organization == slug:
                if found is None:
                    if admin:
                        files.append(file)
                elif self._can(found, person, "config.view", thing_of_file(found, file)):
                    files.append(file)
        return files

    def visible_problems(self, person: Identity | None, slug: str) -> int:
        """How many problems there are in the config files a person may read."""
        return sum(len(file.problems) for file in self._visible_files(person, slug))

    def config_overview(self, person: Identity | None, slug: str) -> Reply:
        """The config files a person may read in an organization, with their problems."""
        files = self._visible_files(person, slug)
        if not files and slug not in {org.slug for org in self._organizations_for(person)}:
            return problem(NOT_FOUND, HTTPStatus.NOT_FOUND)
        return Reply({"loaded_at": self.watcher.config.loaded_at,
                      "files": [_file_view(file) for file in files]})

    def config_file(self, person: Identity | None, slug: str, path: str) -> Reply:
        """One config file's text. The path must be one the loader found and the person may see."""
        file = next((file for file in self._visible_files(person, slug) if file.path == path), None)
        if file is None:
            return problem(NOT_FOUND, HTTPStatus.NOT_FOUND)
        try:
            with (self.watcher.root / file.path).open("rb") as handle:
                data = handle.read(MAX_FILE_BYTES + 1)
        except OSError:
            return problem("This file can no longer be read.", HTTPStatus.NOT_FOUND)
        text = data[:MAX_FILE_BYTES].decode("utf-8", "replace")
        base = hashlib.sha256(text.encode("utf-8")).hexdigest() if len(data) <= MAX_FILE_BYTES \
            else ""
        link = (self.watcher.root / file.path).is_symlink()
        return Reply({**_file_view(file), "text": text, "cut": len(data) > MAX_FILE_BYTES,
                      "base": base, "link": link})

    # -- history --------------------------------------------------------------

    def config_history(self, person: Identity | None, slug: str, path: str) -> Reply:
        """A config file's versions, newest first; with no file, the organization's recent
        changes, for its administrators (their messages name files others may not see)."""
        history = self.history
        if not path:
            found = self.watcher.config.organizations.get(slug)
            if found is None or not (self.is_admin(person) or self._can(
                    found, person, "activity.view", WHOLE_ORGANIZATION)):
                return problem(NOT_FOUND, HTTPStatus.NOT_FOUND)
            versions = history.log(f"orgs/{slug}", follow=False) if history else []
        else:
            if not any(file.path == path for file in self._visible_files(person, slug)):
                return problem(NOT_FOUND, HTTPStatus.NOT_FOUND)
            versions = history.log(path) if history else []
        return Reply({"enabled": bool(history and history.ready),
                      "versions": [asdict(version) for version in versions]})

    def config_version(self, person: Identity | None, slug: str, path: str,
                       commit: str) -> Reply:
        """A config file's text at one of its versions. Only commits in that file's own history
        can be read, under the name it had then, so no other file's past is reachable."""
        history = self.history
        if history is None or not any(file.path == path
                                      for file in self._visible_files(person, slug)):
            return problem(NOT_FOUND, HTTPStatus.NOT_FOUND)
        version = next((item for item in history.log(path) if item.commit == commit), None)
        text    = history.show(commit, version.path) if version is not None else None
        if version is None or text is None:
            return problem(NOT_FOUND, HTTPStatus.NOT_FOUND)
        return Reply({"commit": commit, "path": version.path, "text": text})

    # -- activity -------------------------------------------------------------

    def activity_of(self, person: Identity | None, slug: str) -> Reply:
        """An organization's latest activity, for its administrators."""
        found = self.watcher.config.organizations.get(slug)
        if found is None or not self._can(found, person, "activity.view", WHOLE_ORGANIZATION):
            if found is not None and person is not None:
                self.activity.record(slug, who(person), "refused", thing="activity")
            return problem(NOT_FOUND, HTTPStatus.NOT_FOUND)
        return Reply(self.activity.latest(slug, ACTIVITY_LIMIT))


def note_config_changes(activity: ActivityLog, history: ConfigHistory | None = None,
                        ) -> Callable[[Config, Config | None], None]:
    """Return a watcher callback that records, in each organization, when its config changed,
    and commits changes made outside Antsible's pages to the config's history."""

    def noted(config: Config, previous: Config | None) -> None:
        if history is not None and previous is not None:
            history.commit_outside()
        for slug in sorted({file.organization for file in config.files if file.organization}):
            problems = [problem for file in config.files if file.organization == slug
                        for problem in file.problems]
            before   = [problem for file in (previous.files if previous else ())
                        if file.organization == slug for problem in file.problems]
            changed  = (previous is None or problems != before
                        or previous.organizations.get(slug) != config.organizations.get(slug))
            if changed:
                activity.record(slug, SYSTEM, "config.loaded",
                                outcome="problems" if problems else "done",
                                detail=f"{len(problems)} problem(s)")

    return noted
