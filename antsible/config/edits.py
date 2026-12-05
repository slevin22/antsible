"""Changing config files from the GUI: check a file's new text without saving it, then save it.

Files stay the source of truth; this only writes them, the way a person with an editor would.
A change is checked by loading the organization's folder, with the new text in place, in a
private copy, so a person sees every problem it would cause (in that file or any other) before
anything is written. Saving refuses text with problems, text written against a version of the
file that has since changed, and files that are links to shared pieces (those are edited where
they live, so every place that links them changes together).
"""

# =============================================================================
# Imports
# =============================================================================

import contextlib
import hashlib
import os
import re
import shutil
import tempfile

import yaml

from http    import HTTPStatus
from pathlib import Path
from typing  import Any, cast

from antsible.access             import WHOLE_ORGANIZATION, Thing
from antsible.activity           import who
from antsible.auth.identity      import Identity
from antsible.routes.auth        import Reply, problem
from antsible.change_summary     import describe
from antsible.config.modes       import make_config_folder
from antsible.config.loader      import load_config
from antsible.config.key_edit    import with_list, with_scalar
from antsible.config.model       import Config, Organization, Template
from antsible.config.references  import find_template
from antsible.config.schema      import ListOf
from antsible.config.survey      import TEMPLATE_FILE
from antsible.config.yaml_lines  import MAX_FILE_BYTES
from antsible.routes.orgs        import NOT_FOUND, OrgRoutes
from antsible.probes             import PAUSED, REFUSED, ProbeGuard, matches_secret
from antsible.reach              import refusals
from antsible.routes.launch      import thing_of as template_thing
from antsible.routes.workflows   import thing_of as workflow_thing, workflow_view


# =============================================================================
# Constants
# =============================================================================

# Paths a person may write: YAML under one organization's folder, with plain names only.
EDITABLE = re.compile(r"^orgs/([a-z0-9][a-z0-9_-]{0,62})/((?:[A-Za-z0-9_@+ -][A-Za-z0-9_.@+ -]*/)*"
                      r"[A-Za-z0-9_@+-][A-Za-z0-9_.@+-]*\.ya?ml)$")
PROJECT_PATH = re.compile(r"^projects/([a-z0-9][a-z0-9_-]{0,62})/")
# A folder inside an organization, removed whole (a project, a template in its own folder).
FOLDER       = re.compile(r"^orgs/([a-z0-9][a-z0-9_-]{0,62})/"
                          r"((?:[A-Za-z0-9_@+-][A-Za-z0-9_.@+ -]*/)+)$")
ORG_WIDE     = re.compile(r"^(?:org\.ya?ml|credentials\.ya?ml|library\.ya?ml|credentials\.d/|"
                          r"credential-types/|environments/)")
INSTANCE_FILE = "instance.yml"
# The file that says who belongs to an organization and what they may do.
GRANT_FILES   = frozenset({"org.yml", "org.yaml"})
# Said when a file would go into an organization that has no org.yml: on a fresh install the
# page works in a stand-in organization that has no folder, and saving there would make one.
NO_ORGANIZATION = ("There is no organization “{slug}” to save this in. An instance administrator "
                   "makes one under Oversight, Organizations; then add this inside it.")
TOKENS_AND_GRANTS = "API tokens cannot change who may do what."
# How each change reads in the config's history.
HISTORY_VERBS = {"config.save": "Saved", "config.move": "Moved", "config.link": "Linked",
                 "config.unlink": "Unlinked", "config.group": "Group"}
MAX_FILES_AT_ONCE = 200
# What a bulk change may do to a template: add or take away an item of a list, or set or clear a
# single value. A key that is new goes after the nearest key before it in TEMPLATE_ORDER.
BULK_LISTS     = ("credentials", "inventories", "tags", "skip_tags", "ask")
BULK_SCALARS   = ("forks", "verbosity", "check", "diff", "become", "time_limit", "strategy",
                  "inventory")
TEMPLATE_ORDER = tuple(TEMPLATE_FILE.fields)
# Templates and workflows live in group folders under these; a move stays inside one of them.
GROUPED = re.compile(r"^orgs/([a-z0-9][a-z0-9_-]{0,62})/projects/([a-z0-9][a-z0-9_-]{0,62})/"
                     r"(templates|workflows)((?:/[A-Za-z0-9_@+ -][A-Za-z0-9_.@+ -]{0,59}){0,7})$")
KEEP_FILE = ".keep"
INTO_ITSELF = "A group cannot go inside itself."
KEEP_TEXT = "# Keeps this group folder while nothing is in it yet. Antsible ignores this file.\n"
WORKFLOW_PATH = re.compile(
    r"^orgs/[^/]+/projects/([^/]+)/workflows/([a-z0-9][a-z0-9_-]*)(?:\.d/|\.ya?ml$)")


# =============================================================================
# Helpers
# =============================================================================

def fingerprint(text: str | None) -> str:
    """What a file held when it was opened, to notice changes made since. Empty for no file."""
    return "" if text is None else hashlib.sha256(text.encode("utf-8")).hexdigest()


def _split(path: Any) -> tuple[str, str] | None:
    """An editable path's organization and its place inside the organization's folder."""
    if not isinstance(path, str) or ".." in path.split("/") or "//" in path:
        return None
    found = EDITABLE.match(path)
    return (found.group(1), found.group(2)) if found else None


def _every_file(folder: Path) -> list[Path]:
    """Every file and link under ``folder``, never following a link (a linked folder is one
    entry, the link itself)."""
    found: list[Path] = []
    for place, folders, files in os.walk(folder, followlinks=False):
        found += [Path(place) / name for name in files]
        found += [Path(place) / name for name in folders if (Path(place) / name).is_symlink()]
    return sorted(found)


def _prune(folder: Path) -> None:
    """Remove ``folder`` and the folders in it, once their files are gone. A file left in it
    (one that appeared since) keeps it and the folders holding it."""
    if not folder.is_dir() or folder.is_symlink():
        return
    for place, _, _ in sorted(os.walk(folder, followlinks=False),
                              key=lambda found: len(Path(found[0]).parts), reverse=True):
        with contextlib.suppress(OSError):
            Path(place).rmdir()
    with contextlib.suppress(OSError):
        folder.rmdir()


def inside(folder: Path, item: Path) -> bool:
    """Whether ``folder`` is ``item`` or lies within it (a group put into itself)."""
    return folder.resolve().is_relative_to(item.resolve())


def link_in(root: Path, path: Path) -> Path | None:
    """The first part of ``path`` below ``root`` that is a link, if any."""
    current = root
    for part in path.relative_to(root).parts:
        current = current / part
        if current.is_symlink():
            return current
    return None


def _write(path: Path, text: str) -> None:
    """Replace a file's text all at once, keeping its permissions."""
    make_config_folder(path.parent)
    mode = path.stat().st_mode & 0o777 if path.exists() else 0o644
    handle, temporary = tempfile.mkstemp(dir=path.parent, prefix=".antsible-", suffix=".tmp")
    try:
        with os.fdopen(handle, "w", encoding="utf-8") as sink:
            sink.write(text)
        os.chmod(temporary, mode)
        os.replace(temporary, path)
    except BaseException:
        Path(temporary).unlink(missing_ok=True)
        raise


# =============================================================================
# Core Logic
# =============================================================================

class ConfigEdits:
    """Checks and saves config files for people allowed to change them."""

    def __init__(self, orgs: OrgRoutes) -> None:
        self.orgs = orgs
        # Set by the server: what notes possible probes, and an organization's secrets.
        self.guard: ProbeGuard | None = None
        self.org_secrets: Any = lambda _slug: []

    @property
    def root(self) -> Path:
        return self.orgs.watcher.root

    def writable(self, person: Identity | None, slug: str, path: str = "") -> Reply:
        """What a person may write in an organization, by the same rule saving uses, so pages
        offer only what can be saved: whether files of the organization as a whole (a new
        project, an inventory read's schedule), and which projects' files (templates,
        workflows, groups, schedules). Given a config file's path, also whether that file."""
        organization = self.orgs.member_of(person, slug)
        if organization is None:
            return problem(NOT_FOUND, HTTPStatus.NOT_FOUND)
        found: dict[str, Any] = {
            # A folder no project has: what making a new one needs.
            "organization": self._may_edit(person, slug, "projects/ /project.yml"),
            "projects"    : sorted(name for name in organization.projects
                                   if self._may_edit(person, slug, f"projects/{name}/")),
        }
        if path:
            place = _split(path)
            found["file"] = (self.orgs.is_admin(person) if path == INSTANCE_FILE
                             else place is not None and self._may_edit(person, *place))
        return Reply(found)

    def _may_edit(self, person: Identity | None, slug: str, inside: str) -> bool:
        """Administrators may edit any organization's files, even one that does not load (so they
        can mend it); others need edit on the file's project, or on the whole organization."""
        if self.orgs.is_admin(person):
            return True
        organization = self.orgs.watcher.config.organizations.get(slug)
        if organization is None:
            return False
        project = PROJECT_PATH.match(inside)
        found   = organization.projects.get(project.group(1)) if project else None
        if found is None and ORG_WIDE.match(inside):
            # Who belongs and may do what, and where secrets live: the organization's admins'.
            return self.orgs.allows(organization, person, "organization.admin", WHOLE_ORGANIZATION)
        thing   = Thing("project", found.name) if found is not None else WHOLE_ORGANIZATION
        return self.orgs.allows(organization, person, "config.edit", thing)

    def _record(self, slug: str, person: str, action: str, *, paths: list[str] | None = None,
                identity: Identity | None = None, **details: str) -> None:
        """Note a change in its organization's activity (or in every one, for the instance's),
        and commit the files it touched to the config's history, as the person who made it."""
        for each in [slug] if slug else list(self.orgs.watcher.config.organizations):
            self.orgs.activity.record(each, person, action, **details)
        history = self.orgs.history
        if history is not None and paths:
            what = details.get("thing", "").removeprefix("file:") or ", ".join(paths)
            history.commit(paths, identity, f"{HISTORY_VERBS.get(action, action)} {what}"[:200])

    def _target(self, person: Identity | None, body: dict[str, Any]) -> tuple[str, Path] | Reply:
        # The instance's own file belongs to no organization (slug ""): administrators only.
        instance = body.get("path") == INSTANCE_FILE and self.orgs.is_admin(person)
        place = ("", INSTANCE_FILE) if instance else _split(body.get("path"))
        text  = body.get("text")
        if place is None or (place[0] and not self._may_edit(person, *place)):
            return problem(NOT_FOUND, HTTPStatus.NOT_FOUND)
        if not isinstance(text, str) or len(text.encode("utf-8")) > MAX_FILE_BYTES:
            return problem(f"The text should be at most {MAX_FILE_BYTES // 1024} KiB.",
                           HTTPStatus.UNPROCESSABLE_ENTITY)
        path = self.root / body["path"]
        link = link_in(self.root, path)
        if link is not None:
            # Where it lives is said only when that is inside the same organization.
            target = link.resolve()
            own = (self.root / "orgs" / place[0]).resolve() if place[0] else None
            where = os.path.relpath(target, self.root) if own and target.is_relative_to(own) \
                else "the organization's shared folder"
            return problem(f"This file is shared through a link, so other things may use it. "
                           f"Edit it where it lives: {where}.", HTTPStatus.CONFLICT)
        return place[0], path

    def move(self, person: Identity | None, _age: float | None, body: dict[str, Any]) -> Reply:
        """Move a template or workflow (a file, a ``.d`` folder or a link) into another group
        folder of the same project, creating folders as needed and removing emptied ones."""
        source = GROUPED.match(body.get("from", "")) if isinstance(body.get("from"), str) else None
        target = GROUPED.match(body.get("to", "")) if isinstance(body.get("to"), str) else None
        if (source is None or target is None or source.group(4) == ""
                or source.groups()[:3] != target.groups()[:3]
                or ".." in body["from"].split("/") + body["to"].split("/")
                or not self._may_edit(person, source.group(1), f"projects/{source.group(2)}/")):
            return problem(NOT_FOUND, HTTPStatus.NOT_FOUND)
        slug, moving = source.group(1), self.root / body["from"]
        folder = self.root / body["to"]
        landing = folder / moving.name
        if not (moving.is_symlink() or moving.exists()) or link_in(self.root, moving.parent) \
                or link_in(self.root, folder):
            return problem(NOT_FOUND, HTTPStatus.NOT_FOUND)
        if inside(folder, moving):
            return problem(INTO_ITSELF, HTTPStatus.CONFLICT)
        if landing.exists() or landing.is_symlink():
            return problem("Something with that name is already in that group.",
                           HTTPStatus.CONFLICT)
        kind_root = (self.root / "/".join(body["from"].split("/")[:5])).resolve()
        if moving.is_symlink() and not (folder.resolve() / os.readlink(moving)).resolve() \
                .is_relative_to(kind_root):
            # A link keeps its relative target, so in a new folder it may point elsewhere.
            return problem("A link cannot be moved there; link the item into that group "
                           "instead.", HTTPStatus.CONFLICT)
        problems = self._problems(self._trial_move(slug, moving, landing), slug)
        if problems:
            return Reply({"error": "Moving it would leave problems in the config.",
                          "problems": problems}, HTTPStatus.UNPROCESSABLE_ENTITY)
        make_config_folder(folder)
        os.rename(moving, landing)
        kind_root = self.root / "/".join(body["from"].split("/")[:5])
        emptied = moving.parent
        while emptied != kind_root and emptied.is_dir() and not any(emptied.iterdir()):
            emptied.rmdir()
            emptied = emptied.parent
        self._record(slug, who(person), "config.move", thing=f"file:{body['from']}",
                     detail=f"to {body['to']}", paths=[body["from"], body["to"]],
                     identity=person)
        self.orgs.watcher.check()
        return Reply({"moved": os.path.relpath(landing, self.root)})

    def link(self, person: Identity | None, _age: float | None, body: dict[str, Any]) -> Reply:
        """Also show a template or workflow in another group of its project: a relative link
        to it in that group's folder. Undone at once if the config would not load with it."""
        source = GROUPED.match(body.get("from", "")) if isinstance(body.get("from"), str) else None
        target = GROUPED.match(body.get("to", "")) if isinstance(body.get("to"), str) else None
        if (source is None or target is None or source.group(4) == ""
                or source.groups()[:3] != target.groups()[:3]
                or ".." in body["from"].split("/") + body["to"].split("/")
                or not self._may_edit(person, source.group(1), f"projects/{source.group(2)}/")):
            return problem(NOT_FOUND, HTTPStatus.NOT_FOUND)
        slug, item = source.group(1), self.root / body["from"]
        if item.is_symlink() or not item.exists() or link_in(self.root, item):
            return problem("Only the item itself can be linked, not a link to it.",
                           HTTPStatus.NOT_FOUND)
        folder  = self.root / body["to"]
        landing = folder / item.name
        if link_in(self.root, folder):
            return problem(NOT_FOUND, HTTPStatus.NOT_FOUND)
        if inside(folder, item):
            # A group linked into itself is a loop that breaks every later check.
            return problem(INTO_ITSELF, HTTPStatus.CONFLICT)
        if folder == item.parent or landing.exists() or landing.is_symlink():
            return problem("It is already in that group, or something there has its name.",
                           HTTPStatus.CONFLICT)
        before = {problem["message"] for problem in self._problems(self.orgs.watcher.config, slug)}
        make_config_folder(folder)
        landing.symlink_to(os.path.relpath(item, folder), target_is_directory=item.is_dir())
        kind_root = (self.root / "/".join(body["from"].split("/")[:5])).resolve()
        if not landing.resolve().is_relative_to(kind_root):
            landing.unlink()
            self._remove_emptied(folder, body["to"])
            return problem(NOT_FOUND, HTTPStatus.NOT_FOUND)
        self.orgs.watcher.check()
        added = [problem for problem in self._problems(self.orgs.watcher.config, slug)
                 if problem["message"] not in before]
        if added:
            landing.unlink()
            self._remove_emptied(folder, body["to"])
            self.orgs.watcher.check()
            return Reply({"error": "Linking it would leave problems in the config.",
                          "problems": added}, HTTPStatus.UNPROCESSABLE_ENTITY)
        self._record(slug, who(person), "config.link", thing=f"file:{body['from']}",
                     detail=f"also in {body['to']}", paths=[body["to"]], identity=person)
        return Reply({"linked": os.path.relpath(landing, self.root)})

    def unlink(self, person: Identity | None, _age: float | None, body: dict[str, Any]) -> Reply:
        """Take a template or workflow out of a group it is only linked into. The item itself,
        and any other group it is in, stay as they are."""
        place = GROUPED.match(body.get("path", "")) if isinstance(body.get("path"), str) else None
        if (place is None or place.group(4) == "" or ".." in body["path"].split("/")
                or not self._may_edit(person, place.group(1), f"projects/{place.group(2)}/")):
            return problem(NOT_FOUND, HTTPStatus.NOT_FOUND)
        link = self.root / body["path"]
        if not link.is_symlink() or link_in(self.root, link.parent):
            return problem("Only a link can be taken out of a group this way.",
                           HTTPStatus.NOT_FOUND)
        link.unlink()
        self._remove_emptied(link.parent, body["path"])
        self._record(place.group(1), who(person), "config.unlink", thing=f"file:{body['path']}",
                     paths=[body["path"]], identity=person)
        self.orgs.watcher.check()
        return Reply({"unlinked": body["path"]})

    def _group_place(self, person: Identity | None, body: dict[str, Any]) -> re.Match[str] | None:
        """A group folder named in a request, when the person may edit its project."""
        path  = body.get("path")
        if not isinstance(path, str):
            return None
        place = GROUPED.match(path)
        if (place is None or place.group(4) == "" or ".." in path.split("/")
                or any(part.endswith(".d") for part in place.group(4).split("/"))
                or not self._may_edit(person, place.group(1), f"projects/{place.group(2)}/")):
            return None
        return place

    def make_group(self, person: Identity | None, _age: float | None,
                   body: dict[str, Any]) -> Reply:
        """Make a group: a folder in a project's templates or workflows folder, holding a .keep
        file (which the loader ignores) so that it stays while nothing is in it yet."""
        place = self._group_place(person, body)
        if place is None:
            return problem(NOT_FOUND, HTTPStatus.NOT_FOUND)
        folder = self.root / body["path"]
        kind_root = self.root / "/".join(body["path"].split("/")[:5])
        if link_in(self.root, folder) or (kind_root.exists() and kind_root.is_symlink()):
            return problem(NOT_FOUND, HTTPStatus.NOT_FOUND)
        if folder.exists():
            return problem("That group is already there.", HTTPStatus.CONFLICT)
        make_config_folder(folder, exist_ok=False)
        (folder / KEEP_FILE).write_text(KEEP_TEXT, encoding="utf-8")
        self._record(place.group(1), who(person), "config.group", thing=f"file:{body['path']}",
                     detail="made", paths=[body["path"]], identity=person)
        return Reply({"made": body["path"]})

    def remove_group(self, person: Identity | None, _age: float | None,
                     body: dict[str, Any]) -> Reply:
        """Remove a group that holds nothing but its .keep file."""
        place = self._group_place(person, body)
        if place is None:
            return problem(NOT_FOUND, HTTPStatus.NOT_FOUND)
        folder = self.root / body["path"]
        if link_in(self.root, folder) or not folder.is_dir() or folder.is_symlink():
            return problem(NOT_FOUND, HTTPStatus.NOT_FOUND)
        if any(path.name != KEEP_FILE for path in folder.iterdir()):
            return problem("Only an empty group can be removed; move what is in it out first.",
                           HTTPStatus.CONFLICT)
        (folder / KEEP_FILE).unlink(missing_ok=True)
        self._remove_emptied(folder, body["path"])
        self._record(place.group(1), who(person), "config.group", thing=f"file:{body['path']}",
                     detail="removed", paths=[body["path"]], identity=person)
        return Reply({"removed": body["path"]})

    def _remove_emptied(self, folder: Path, path: str) -> None:
        """Remove group folders left empty, up to the templates or workflows folder."""
        kind_root = self.root / "/".join(path.split("/")[:5])
        while folder != kind_root and folder.is_dir() and not any(folder.iterdir()):
            folder.rmdir()
            folder = folder.parent

    def _trial_move(self, slug: str, moving: Path, landing: Path) -> Config:
        """The config as it would load after a move, from a private copy."""
        with tempfile.TemporaryDirectory(prefix="antsible-check-") as folder:
            trial = Path(folder)
            shutil.copytree(self.root / "orgs" / slug, trial / "orgs" / slug, symlinks=False)
            if (self.root / INSTANCE_FILE).is_file():
                shutil.copy2(self.root / INSTANCE_FILE, trial / INSTANCE_FILE)
            old = trial / moving.relative_to(self.root)
            new = trial / landing.relative_to(self.root)
            make_config_folder(new.parent)
            os.rename(old, new)
            return load_config(trial)

    def _trial(self, slug: str, path: Path, text: str) -> Config:
        """The config as it would load with ``text`` in ``path``, from a private copy."""
        return self._trial_all(slug, {path: text})

    def _trial_all(self, slug: str, changes: dict[Path, str | None],
                   folders: list[Path] | None = None) -> Config:
        """The config as it would load with each path given its text, or removed for ``None``."""
        with tempfile.TemporaryDirectory(prefix="antsible-check-") as folder:
            trial = Path(folder)
            # A change to the instance's file is checked against every organization.
            source = self.root / "orgs" / slug if slug else self.root / "orgs"
            if source.is_dir():
                shutil.copytree(source, trial / "orgs" / slug if slug else trial / "orgs",
                                symlinks=False)
            if (self.root / INSTANCE_FILE).is_file():
                shutil.copy2(self.root / INSTANCE_FILE, trial / INSTANCE_FILE)
            for path, text in changes.items():
                written = trial / path.relative_to(self.root)
                if text is None:
                    # The trial copied links as what they point to.
                    if written.is_dir() and not written.is_symlink():
                        shutil.rmtree(written)
                    else:
                        written.unlink(missing_ok=True)
                    continue
                make_config_folder(written.parent)
                written.write_text(text, encoding="utf-8")
            for whole in folders or []:
                _prune(trial / whole.relative_to(self.root))
            return load_config(trial)

    def _folder(self, person: Identity | None, entry: Any) -> tuple[str, Path] | Reply:
        """A folder to remove whole: inside an organization the person may edit there, real
        (not a link, not reached through one) and existing."""
        found = FOLDER.match(entry.get("path", "")) if isinstance(entry, dict) \
            and isinstance(entry.get("path"), str) else None
        if found is None or ".." in found.group(2).split("/") \
                or not self._may_edit(person, found.group(1), found.group(2)):
            return problem(NOT_FOUND, HTTPStatus.NOT_FOUND)
        path = self.root / entry["path"]
        if link_in(self.root, path) is not None or not path.is_dir():
            return problem(NOT_FOUND, HTTPStatus.NOT_FOUND)
        return found.group(1), path

    def _changes(self, person: Identity | None, body: dict[str, Any],
                 ) -> tuple[str, dict[Path, str | None], dict[Path, str], list[Path]] | Reply:
        """The files a request writes (path to text) or removes (path to None), with the
        fingerprint each was opened at, all in one organization the person may edit; and the
        folders removed whole, each file in them removed as it is now."""
        files   = body.get("files", [])
        remove  = body.get("remove", [])
        folders = body.get("remove_folders", [])
        if not isinstance(files, list) or not isinstance(remove, list) \
                or not isinstance(folders, list) \
                or len(files) + len(remove) + len(folders) > MAX_FILES_AT_ONCE \
                or not files + remove + folders:
            return problem("Name up to 200 files to write or remove.",
                           HTTPStatus.UNPROCESSABLE_ENTITY)
        changes: dict[Path, str | None] = {}
        bases  : dict[Path, str] = {}
        slugs  = set()
        entries = [*((item, False) for item in files), *((item, True) for item in remove)]
        for entry, removing in entries:
            if not isinstance(entry, dict):
                return problem(NOT_FOUND, HTTPStatus.NOT_FOUND)
            target = self._target(person, {"path": entry.get("path"),
                                           "text": "" if removing else entry.get("text")})
            if isinstance(target, Reply):
                return target
            slug, path = target
            if removing and not path.is_file():
                return problem(NOT_FOUND, HTTPStatus.NOT_FOUND)
            slugs.add(slug)
            changes[path] = None if removing else entry["text"]
            bases[path]   = entry.get("base", "")
        whole: list[Path] = []
        for entry in folders:
            found = self._folder(person, entry)
            if isinstance(found, Reply):
                return found
            slugs.add(found[0])
            whole.append(found[1])
            for path in _every_file(found[1]):
                changes[path] = None
                bases[path]   = fingerprint(path.read_text(encoding="utf-8", errors="replace")
                                            if path.is_file() and not path.is_symlink() else None)
        if len(slugs) != 1:
            return problem("All files must belong to one organization.",
                           HTTPStatus.UNPROCESSABLE_ENTITY)
        return slugs.pop(), changes, bases, whole

    def check_many(self, person: Identity | None, _age: float | None,
                   body: dict[str, Any]) -> Reply:
        """Every problem a set of changes would cause, without saving them."""
        found = self._changes(person, body)
        if isinstance(found, Reply):
            return found
        slug, changes, _, folders = found
        trial = self._trial_all(slug, changes, folders)
        focus = body.get("focus", "")
        return Reply({"problems": self._checked(person, slug, trial, changes),
                      "summaries": {os.path.relpath(path, self.root): describe(
                                        path.read_text(encoding="utf-8", errors="replace")
                                        if path.is_file() else None, text)
                                    for path, text in changes.items()
                                    if not any(path.is_relative_to(folder) for folder in folders)},
                      "removing": sorted(os.path.relpath(path, self.root)
                                         for folder in folders for path in changes
                                         if path.is_relative_to(folder)),
                      "loads": slug in trial.organizations,
                      "workflow": _workflow_steps(trial.organizations.get(slug), focus)
                                  if isinstance(focus, str) else None})

    def _no_organization(self, slug: str, paths: Any) -> Reply | None:
        """Refuse files for an organization that has no org.yml, unless the change makes it.
        Removing is still allowed, so an administrator can clear out a broken folder."""
        if not slug or not paths or any(Path(path).name in GRANT_FILES for path in paths):
            return None
        folder = self.root / "orgs" / slug
        if any((folder / name).is_file() for name in GRANT_FILES):
            return None
        return problem(NO_ORGANIZATION.format(slug=slug), HTTPStatus.CONFLICT)

    def save_many(self, person: Identity | None, age: float | None,
                  body: dict[str, Any]) -> Reply:
        """Write and remove several files together, if none changed since they were opened and
        the result has no problems."""
        found = self._changes(person, body)
        if isinstance(found, Reply):
            return found
        slug, changes, bases, folders = found
        missing = self._no_organization(slug, [path for path, text in changes.items()
                                               if text is not None])
        if missing is not None:
            return missing
        refused = self._refused_to_tokens(person, list(changes))
        if refused is not None:
            return refused
        refused = self._probe(person, slug, changes)
        if refused is not None:
            return refused
        for path in changes:
            if any(path.is_relative_to(folder) for folder in folders):
                continue  # Removed as it is now, with its folder.
            current = path.read_text(encoding="utf-8") if path.is_file() else None
            if bases[path] != fingerprint(current):
                return problem(f"{os.path.relpath(path, self.root)} changed since you opened it. "
                               f"Open it again to see the change, then make yours.",
                               HTTPStatus.CONFLICT)
        problems = self._checked(person, slug, self._trial_all(slug, changes, folders), changes)
        if problems:
            return Reply({"error": "Saving would leave problems in the config.",
                          "problems": problems}, HTTPStatus.UNPROCESSABLE_ENTITY)
        for path, text in changes.items():
            if text is None:
                path.unlink(missing_ok=True)
            else:
                _write(path, text)
        for folder in folders:
            _prune(folder)
        touched = [os.path.relpath(path, self.root) for path in changes]
        self._record(slug, who(person), "config.save",
                     detail=f"{len(changes)} files: " + ", ".join(touched)[:500],
                     paths=touched, identity=person)
        self.orgs.watcher.check()
        return Reply({"saved": len(changes)})

    def _probe(self, person: Identity | None, slug: str,
               changes: dict[Path, str | None]) -> Reply | None:
        """Inventory files are where host names come from, and a host name that is a secret is
        masked in the log: a change to one that holds a secret is refused, and noted as a
        possible probe; a paused person changes no inventory."""
        inventories = self.root / "orgs" / slug / "inventories"
        texts = [text for path, text in changes.items()
                 if path.is_relative_to(inventories) and text]
        if not texts or self.guard is None or person is None:
            return None
        name = who(person)
        if self.guard.is_paused(slug, name):
            return problem(PAUSED, HTTPStatus.FORBIDDEN)
        if matches_secret(texts, self.org_secrets(slug)):
            self.guard.record(slug, name, "inventory files")
            return problem(REFUSED, HTTPStatus.UNPROCESSABLE_ENTITY)
        return None

    def _checked(self, person: Identity | None, slug: str, trial: Config,
                 changes: dict[Path, Any]) -> list[dict[str, Any]]:
        """The trial's problems, and anything the change would let its editor reach that they
        may not reach themselves."""
        changed = {os.path.relpath(path, self.root) for path in changes}
        return [*self._problems(trial, slug),
                *refusals(self.orgs, person, self.orgs.watcher.config.organizations.get(slug),
                          trial.organizations.get(slug), changed)]

    @staticmethod
    def _problems(config: Config, slug: str) -> list[dict[str, Any]]:
        return [{"file": problem.file, "line": problem.line, "message": problem.message}
                for file in config.files if (file.organization or "") == slug
                for problem in file.problems]

    def check(self, person: Identity | None, _age: float | None, body: dict[str, Any]) -> Reply:
        """Every problem a file's new text would cause, without saving it."""
        target = self._target(person, body)
        if isinstance(target, Reply):
            return target
        slug, path = target
        trial = self._trial(slug, path, body["text"])
        before = path.read_text(encoding="utf-8", errors="replace") if path.is_file() else None
        return Reply({"problems": self._checked(person, slug, trial, {path: body["text"]}),
                      "summary": describe(before, body["text"]),
                      "loads": slug in trial.organizations,
                      "workflow": _workflow_steps(trial.organizations.get(slug), body["path"])})

    def _refused_to_tokens(self, person: Identity | None, paths: Any) -> Reply | None:
        """Changing who may do what (an organization's ``org.yml``, its members and grants) is
        for people, never an API token. None when that is not needed or holds."""
        if not any(Path(path).name in GRANT_FILES for path in paths):
            return None
        if person is not None and person.scope is not None:
            return Reply({"error": TOKENS_AND_GRANTS, "code": "not-for-tokens"},
                         HTTPStatus.FORBIDDEN)
        return None

    def save(self, person: Identity | None, age: float | None, body: dict[str, Any]) -> Reply:
        """Write a file's new text, if it causes no problems and the file is unchanged since the
        person opened it."""
        target = self._target(person, body)
        if isinstance(target, Reply):
            return target
        slug, path = target
        missing = self._no_organization(slug, [path])
        if missing is not None:
            return missing
        refused = self._refused_to_tokens(person, [path])
        if refused is not None:
            return refused
        refused = self._probe(person, slug, {path: body["text"]})
        if refused is not None:
            return refused
        current = path.read_text(encoding="utf-8") if path.is_file() else None
        if body.get("base", "") != fingerprint(current):
            return problem("This file changed since you opened it. Open it again to see the "
                           "change, then make yours.", HTTPStatus.CONFLICT)
        problems = self._checked(person, slug, self._trial(slug, path, body["text"]),
                                 {path: body["text"]})
        if problems:
            return Reply({"error": "Saving would leave problems in the config.",
                          "problems": problems}, HTTPStatus.UNPROCESSABLE_ENTITY)
        _write(path, body["text"])
        self._record(slug, who(person), "config.save", thing=f"file:{body['path']}",
                     detail="created" if current is None else "changed",
                     paths=[body["path"]], identity=person)
        self.orgs.watcher.check()
        return Reply({"saved": body["path"], "base": fingerprint(body["text"])})


    # -- one setting, many templates --------------------------------------------

    def bulk_change(self, person: Identity | None, _age: float | None,
                    body: dict[str, Any]) -> Reply:
        """The new text of each ticked template's file with one setting changed (an item of a
        list added or taken away, or a single value set or cleared), and of the templates each
        ticked workflow's steps run: for the multi-file review to show and save. Nothing is
        written here. Only that key changes; every other line stays as it was."""
        organization = self.orgs.member_of(person, body.get("org", ""))
        items        = body.get("items")
        # Someone who may edit no project's files is told nothing more.
        if organization is None or not any(self._may_edit(person, organization.slug,
                                                          f"projects/{slug}/")
                                           for slug in organization.projects):
            return problem(NOT_FOUND, HTTPStatus.NOT_FOUND)
        if not isinstance(items, list) or not items or len(items) > MAX_FILES_AT_ONCE:
            return problem("Tick up to 200 templates or workflows.",
                           HTTPStatus.UNPROCESSABLE_ENTITY)
        asked = self._bulk_setting(organization, person, body)
        if isinstance(asked, Reply):
            return asked
        key, action, value = asked
        # Each template once, with the workflows that brought it in.
        chosen: dict[str, tuple[str, Template, list[str]]] = {}
        ticked: set[str] = set()
        missing: list[str] = []
        for item in items:
            if not isinstance(item, dict):
                return problem(NOT_FOUND, HTTPStatus.NOT_FOUND)
            project = organization.projects.get(str(item.get("project", "")))
            slug    = str(item.get("slug", ""))
            if project is None:
                missing.append(slug)
                continue
            if item.get("kind") == "workflow":
                workflow = project.workflows.get(slug)
                # A workflow the person may not view is answered as if it were not there.
                if workflow is None or not self.orgs.allows(
                        organization, person, "workflow.view", workflow_thing(project, workflow)):
                    missing.append(slug)
                    continue
                for step in workflow.steps:
                    found = find_template(organization, project, step.target) \
                        if step.action == "run" else None
                    if found is not None and not self._may_view(organization, person, *found):
                        found = None
                    if found is not None:
                        entry = chosen.setdefault(found[1].file, (found[0].name, found[1], []))
                        if workflow.name not in entry[2]:
                            entry[2].append(workflow.name)
            elif (template := project.templates.get(slug)) is not None \
                    and self._may_view(organization, person, project, template):
                chosen.setdefault(template.file, (project.name, template, []))
                ticked.add(template.file)
            else:
                missing.append(slug)
        files, changed, unchanged, refused = [], [], [], []
        for path, (project_name, template, via) in chosen.items():
            place = _split(path)
            if place is None or not self._may_edit(person, *place):
                refused.append({"name": template.name, "error": "not yours to change"})
                continue
            file = self.root / path
            if link_in(self.root, file) is not None:
                refused.append({"name": template.name, "error": "its file is shared through a "
                                                                "link; edit it where it lives"})
                continue
            try:
                before = file.read_text(encoding="utf-8")
                text   = _bulk_text(before, key, action, value)
            except (OSError, ValueError, yaml.YAMLError) as wrong:
                refused.append({"name": template.name, "error": str(wrong)[:200]})
                continue
            if text == before:
                unchanged.append(template.name)
                continue
            files.append({"path": path, "text": text, "base": fingerprint(before)})
            # "Through a workflow" only for a template that was not ticked itself.
            changed.append({"name": template.name, "project_name": project_name,
                            "via": [] if path in ticked else via})
        return Reply({"files": files, "changed": changed, "unchanged": unchanged,
                      "refused": refused, "missing": missing})

    def _may_view(self, organization: Organization, person: Identity | None, project: Any,
                  template: Template) -> bool:
        """Whether the person may see the template at all (else it is never named to them)."""
        return self.orgs.allows(organization, person, "template.view",
                                template_thing(project, template))

    def _bulk_setting(self, organization: Organization, person: Identity | None,
                      body: dict[str, Any]) -> Reply | tuple[str, str, Any]:
        """The key, action and value of a bulk change when they are ones a person may make, by the
        rules a template file is checked by, else the reply that says why not."""
        key, action, value = str(body.get("key")), str(body.get("action")), body.get("value")
        lists = key in BULK_LISTS
        if not lists and key not in BULK_SCALARS:
            return problem("Choose a setting: " + ", ".join((*BULK_LISTS, *BULK_SCALARS)) + ".",
                           HTTPStatus.UNPROCESSABLE_ENTITY)
        if action not in (("add", "remove") if lists else ("set", "clear")):
            return problem("Choose to " + ("add or take away an item." if lists
                                           else "set the value or clear it."),
                           HTTPStatus.UNPROCESSABLE_ENTITY)
        if action == "clear":
            return key, action, None
        spec   = TEMPLATE_FILE.fields[key]
        wrong  = (cast(ListOf, spec).item if lists else spec).check(value, ())
        if wrong or (lists and not isinstance(value, str)):
            return problem(wrong[0].message if wrong else "Give one item.",
                           HTTPStatus.UNPROCESSABLE_ENTITY)
        admin  = self.orgs.is_admin(person)
        if key == "credentials":
            if value not in organization.credentials:
                return problem("Choose one of the organization's credentials.",
                               HTTPStatus.UNPROCESSABLE_ENTITY)
            if action == "add" and not admin and not self.orgs.allows(
                    organization, person, "credential.use", Thing("credential", value)):
                return problem(f"You may not use the credential “{value}”, so you may not give "
                               f"it to a template.", HTTPStatus.FORBIDDEN)
        elif key == "inventories":
            inventory = organization.inventories.get(str(value))
            if inventory is None:
                return problem("Choose one of the organization's inventories.",
                               HTTPStatus.UNPROCESSABLE_ENTITY)
            if action == "add" and not admin and not self.orgs.allows(
                    organization, person, "inventory.use", Thing("inventory", inventory.name)):
                return problem(f"You may not use the inventory “{inventory.name}”.",
                               HTTPStatus.FORBIDDEN)
        elif key == "inventory" and str(value).startswith("/") and not admin:
            return problem("Only an instance administrator may name an inventory by a path on "
                           "the server.", HTTPStatus.FORBIDDEN)
        return key, action, value


def _bulk_text(text: str, key: str, action: str, value: Any) -> str:
    """One file's text with a bulk change made, or as it was when the file already is so.
    Raises ``ValueError`` for a change the file cannot take."""
    data = yaml.safe_load(text)
    if not isinstance(data, dict):
        raise ValueError("The file is not a mapping.")
    after = tuple(reversed(TEMPLATE_ORDER[:TEMPLATE_ORDER.index(key)]))
    # A template names its inventories one way, never both (the loader would ask at launch).
    other = {"inventory": "inventories", "inventories": "inventory"}.get(key)
    if action in ("add", "set") and other and data.get(other):
        raise ValueError(f"it already names its inventory by “{other}”; clear that first")
    if key in BULK_LISTS:
        held = data.get(key)
        held = [] if held is None else [str(item) for item in (held if isinstance(held, list)
                                                               else [held])]
        if (value in held) == (action == "add"):
            return text
        wanted = [*held, value] if action == "add" else [item for item in held if item != value]
        return with_list(text, key, wanted, after)
    if (key in data and data[key] == value and type(data[key]) is type(value)) \
            or (action == "clear" and key not in data):
        return text
    return with_scalar(text, key, value, after)


def _workflow_steps(organization: Organization | None, path: str) -> dict[str, Any] | None:
    """The workflow a file belongs to, as the builder and the editor's graph show it."""
    found    = WORKFLOW_PATH.match(path)
    project  = organization.projects.get(found.group(1)) if organization and found else None
    workflow = project.workflows.get(found.group(2)) if project and found else None
    return workflow_view(project, workflow, True) if project and workflow else None
