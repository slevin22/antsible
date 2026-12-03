"""Work out a survey question's options when someone opens the launch form, and again when they
launch: from the template's inventory, the project's Git branches or tags, or a file in the
project.

Every source has a time limit and a short cache, and fails with a message instead of raising,
so one slow source never holds up the rest of the form.
"""

# =============================================================================
# Imports
# =============================================================================

import fnmatch
import json
import threading
import time

from dataclasses import dataclass
from pathlib     import Path
from typing      import Any

from ansible_log_viewer                   import git_sync
from ansible_log_viewer.config.model      import Project, Question, Template
from ansible_log_viewer.config.survey     import fill_references
from ansible_log_viewer.config.yaml_lines import YamlProblem, read_yaml
from ansible_log_viewer.projects          import ProjectFiles
from ansible_log_viewer.running            import Launch, Runner


# =============================================================================
# Constants
# =============================================================================

TIME_LIMIT_S    = 5
CACHE_SECONDS   = 30
CACHE_ENTRIES   = 500
MAX_OPTIONS     = 2000
MAX_FILE_BYTES  = 1024 * 1024
GIT_HOME        = ".git-home-options"


# =============================================================================
# Types
# =============================================================================

@dataclass(frozen=True)
class Worked:
    """A question's options, or why they could not be worked out."""

    options: tuple[str, ...]
    error  : str = ""

    def view(self) -> dict[str, Any]:
        return {"options": list(self.options), "error": self.error}


# =============================================================================
# Helpers
# =============================================================================

def _inventory_options(listing: dict[str, Any], source: dict[str, Any],
                       answers: dict[str, Any]) -> Worked:
    """Hosts or groups from an ``ansible-inventory --list`` listing."""
    groups = {name: value for name, value in listing.items()
              if name != "_meta" and isinstance(value, dict)}

    def hosts_in(group: str, seen: set[str]) -> set[str]:
        if group in seen or group not in groups:
            return set()
        seen.add(group)
        found = set(groups[group].get("hosts", []))
        for child in groups[group].get("children", []):
            found |= hosts_in(child, seen)
        return found

    within = fill_references(str(source.get("of", "")), answers)
    if source["inventory"] == "groups":
        names = set(groups) - {"all", "ungrouped"}
        if within:
            names = {name for name in names if name in groups.get(within, {}).get("children", [])}
    else:
        wanted = [part.strip() for part in within.split(",") if part.strip()] or ["all"]
        names  = set().union(*(hosts_in(group, set()) for group in wanted))
    pattern = fill_references(str(source.get("matching", "")), answers)
    if pattern:
        names = {name for name in names if fnmatch.fnmatchcase(name, pattern)}
    return Worked(tuple(sorted(names)[:MAX_OPTIONS]))


def _dig(value: Any, key: str) -> Any:
    for part in key.split(".") if key else []:
        value = value.get(part) if isinstance(value, dict) else None
    return value


def _file_options(root: Path, source: dict[str, Any]) -> Worked:
    """Lines of a text file, or a list inside a YAML or JSON file, in the project."""
    path = (root / source["file"]).resolve()
    if not path.is_relative_to(root.resolve()) or not path.is_file():
        return Worked((), f"There is no file “{source['file']}” in the project.")
    if path.stat().st_size > MAX_FILE_BYTES:
        return Worked((), f"“{source['file']}” is larger than 1 MiB.")
    text = path.read_text(encoding="utf-8", errors="replace")
    if path.suffix in (".yml", ".yaml", ".json"):
        try:
            # Antsible's own reader: no aliases or tags, so a file cannot balloon when read.
            data = json.loads(text) if path.suffix == ".json" else read_yaml(text).value
        except (ValueError, YamlProblem):
            return Worked((), f"“{source['file']}” could not be read.")
        found = _dig(data, source.get("key", ""))
        if isinstance(found, dict):
            found = list(found)
        if not isinstance(found, list):
            return Worked((), f"“{source['file']}” has no list there.")
        items = [str(item) for item in found if isinstance(item, (str, int, float))]
    else:
        items = [line.strip() for line in text.splitlines()]
    return Worked(tuple(dict.fromkeys(item for item in items if item and "\n" not in item))
                  [:MAX_OPTIONS])


# =============================================================================
# Core Logic
# =============================================================================

class SurveyOptions:
    """Works out options for questions whose options come from somewhere."""

    def __init__(self, runner: Runner, files: ProjectFiles, state_dir: Path) -> None:
        self._runner = runner
        self._files  = files
        self._home   = state_dir / GIT_HOME
        self._cache  : dict[tuple[Any, ...], tuple[float, Worked]] = {}
        self._lock   = threading.Lock()

    def options(self, organization: str, project: Project, template: Template,
                question: Question, answers: dict[str, Any], fresh: bool = False) -> Worked:
        """The question's options now. ``fresh`` skips the cache, as launching does."""
        if question.source is None:
            return Worked(question.options or ())
        filled = {name: fill_references(str(value), answers) if isinstance(value, str) else value
                  for name, value in question.source.items()}
        key    = (organization, project.slug, template.slug, question.name,
                  json.dumps(filled, sort_keys=True))
        now    = time.monotonic()
        with self._lock:
            cached = self._cache.get(key)
        if cached is not None and not fresh and now - cached[0] < CACHE_SECONDS:
            return cached[1]
        worked = self._work_out(organization, project, template, question.source, answers)
        with self._lock:
            if len(self._cache) >= CACHE_ENTRIES:
                self._cache.clear()
            self._cache[key] = (now, worked)
        return worked

    def _work_out(self, organization: str, project: Project, template: Template,
                  source: dict[str, Any], answers: dict[str, Any]) -> Worked:
        if "inventory" in source:
            launch  = Launch(organization, project, template, "", "", (), (), False, False, 0, {})
            listing = self._runner.inventory(launch, TIME_LIMIT_S)
            if isinstance(listing, str):
                return Worked((), listing or "The inventory could not be listed.")
            return _inventory_options(listing, source, answers)
        name = source.get("repository", template.repository)
        if name not in project.repositories:
            return Worked((), f"This project has no repository “{name}”.")
        if "file" in source:
            root = self._files.roots(organization, project)[name]
            return _file_options(root, source)
        address = project.repositories[name].get("git")
        if address is None:
            return Worked((), "Branches and tags come only from a Git address, not a folder.")
        try:
            names = git_sync.list_refs(address, source["git"], self._home, TIME_LIMIT_S)
        except git_sync.GitFailed as error:
            return Worked((), str(error)[:500])
        if not source.get("newest_first", True):
            names.reverse()
        return Worked(tuple(names[:source.get("limit", MAX_OPTIONS)]))
