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

import hashlib
import os
import re
import shutil
import tempfile

from http    import HTTPStatus
from pathlib import Path
from typing  import Any

from ansible_log_viewer.access            import WHOLE_ORGANIZATION, Thing
from ansible_log_viewer.activity          import who
from ansible_log_viewer.auth.identity     import Identity
from ansible_log_viewer.auth_routes       import Reply, problem
from ansible_log_viewer.config.loader     import load_config
from ansible_log_viewer.config.model      import Config, Organization
from ansible_log_viewer.config.yaml_lines import MAX_FILE_BYTES
from ansible_log_viewer.org_routes        import NOT_FOUND, OrgRoutes


# =============================================================================
# Constants
# =============================================================================

# Paths a person may write: YAML under one organization's folder, with plain names only.
EDITABLE = re.compile(r"^orgs/([a-z0-9][a-z0-9-]{0,62})/((?:[A-Za-z0-9_@+ -][A-Za-z0-9_.@+ -]*/)*"
                      r"[A-Za-z0-9_@+-][A-Za-z0-9_.@+-]*\.ya?ml)$")
PROJECT_PATH = re.compile(r"^projects/([a-z0-9][a-z0-9-]{0,62})/")
INSTANCE_FILE = "instance.yml"
WORKFLOW_PATH = re.compile(
    r"^orgs/[^/]+/projects/([^/]+)/workflows/([a-z0-9][a-z0-9-]*)(?:\.d/|\.ya?ml$)")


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


def _link_in(root: Path, path: Path) -> Path | None:
    """The first part of ``path`` below ``root`` that is a link, if any."""
    current = root
    for part in path.relative_to(root).parts:
        current = current / part
        if current.is_symlink():
            return current
    return None


def _write(path: Path, text: str) -> None:
    """Replace a file's text all at once, keeping its permissions."""
    path.parent.mkdir(parents=True, exist_ok=True)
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

    @property
    def root(self) -> Path:
        return self.orgs.watcher.root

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
        thing   = Thing("project", found.name) if found is not None else WHOLE_ORGANIZATION
        return self.orgs.allows(organization, person, "config.edit", thing)

    def _target(self, person: Identity | None, body: dict[str, Any]) -> tuple[str, Path] | Reply:
        place = _split(body.get("path"))
        text  = body.get("text")
        if place is None or not self._may_edit(person, *place):
            return problem(NOT_FOUND, HTTPStatus.NOT_FOUND)
        if not isinstance(text, str) or len(text.encode("utf-8")) > MAX_FILE_BYTES:
            return problem(f"The text should be at most {MAX_FILE_BYTES // 1024} KiB.",
                           HTTPStatus.UNPROCESSABLE_ENTITY)
        path = self.root / body["path"]
        link = _link_in(self.root, path)
        if link is not None:
            target = os.path.relpath(link.resolve(), self.root)
            return problem(f"This is a link to {target}, which other things may share. Edit "
                           f"that file instead.", HTTPStatus.CONFLICT)
        return place[0], path

    def _trial(self, slug: str, path: Path, text: str) -> Config:
        """The config as it would load with ``text`` in ``path``, from a private copy."""
        with tempfile.TemporaryDirectory(prefix="antsible-check-") as folder:
            trial = Path(folder)
            source = self.root / "orgs" / slug
            if source.is_dir():
                shutil.copytree(source, trial / "orgs" / slug, symlinks=False)
            if (self.root / INSTANCE_FILE).is_file():
                shutil.copy2(self.root / INSTANCE_FILE, trial / INSTANCE_FILE)
            written = trial / path.relative_to(self.root)
            written.parent.mkdir(parents=True, exist_ok=True)
            written.write_text(text, encoding="utf-8")
            return load_config(trial)

    @staticmethod
    def _problems(config: Config, slug: str) -> list[dict[str, Any]]:
        return [{"file": problem.file, "line": problem.line, "message": problem.message}
                for file in config.files if file.organization == slug
                for problem in file.problems]

    def check(self, person: Identity | None, _age: float | None, body: dict[str, Any]) -> Reply:
        """Every problem a file's new text would cause, without saving it."""
        target = self._target(person, body)
        if isinstance(target, Reply):
            return target
        slug, path = target
        trial = self._trial(slug, path, body["text"])
        return Reply({"problems": self._problems(trial, slug),
                      "loads": slug in trial.organizations,
                      "workflow": _workflow_steps(trial.organizations.get(slug), body["path"])})

    def save(self, person: Identity | None, _age: float | None, body: dict[str, Any]) -> Reply:
        """Write a file's new text, if it causes no problems and the file is unchanged since the
        person opened it."""
        target = self._target(person, body)
        if isinstance(target, Reply):
            return target
        slug, path = target
        current = path.read_text(encoding="utf-8") if path.is_file() else None
        if body.get("base", "") != fingerprint(current):
            return problem("This file changed since you opened it. Open it again to see the "
                           "change, then make yours.", HTTPStatus.CONFLICT)
        problems = self._problems(self._trial(slug, path, body["text"]), slug)
        if problems:
            return Reply({"error": "Saving would leave problems in the config.",
                          "problems": problems}, HTTPStatus.UNPROCESSABLE_ENTITY)
        _write(path, body["text"])
        self.orgs.activity.record(slug, who(person), "config.save", thing=f"file:{body['path']}",
                                  detail="created" if current is None else "changed")
        self.orgs.watcher.check()
        return Reply({"saved": body["path"], "base": fingerprint(body["text"])})


def _workflow_steps(organization: Organization | None, path: str) -> list[dict[str, Any]] | None:
    """The steps of the workflow a file belongs to, for the editor's graph."""
    found = WORKFLOW_PATH.match(path)
    project  = organization.projects.get(found.group(1)) if organization and found else None
    workflow = project.workflows.get(found.group(2)) if project and found else None
    if workflow is None:
        return None
    return [{"name": step.name, "action": step.action, "target": step.target, "after": step.after,
             "join": step.join, "when": step.when, "cases": list(step.cases)}
            for step in workflow.steps]
