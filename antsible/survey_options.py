"""Work out a survey question's options when someone opens the launch form, and again when they
launch: from the template's inventory, the project's Git branches or tags, a file in the
project, a web address (through the checked fetcher), or a script in the project (in its
environment, without the template's secrets).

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
import urllib.parse

from dataclasses import dataclass
from pathlib     import Path
from typing      import Any

from antsible                   import git_sync
from antsible.fetcher           import FetchRefused, fetch
from antsible.config.model      import Project, Question, Template
from antsible.config.survey     import fill_references
from antsible.config.yaml_lines import YamlProblem, read_yaml
from antsible.projects          import ProjectFiles
from antsible.running           import Launch, Runner


# =============================================================================
# Constants
# =============================================================================

TIME_LIMIT_S    = 5
COMMAND_LIMIT_S = 15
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


def _listed(text: str, key: str, where: str) -> Worked:
    """Options from what a web address or script gave: a JSON list (or a list inside it, at
    ``key``), a JSON mapping's names, or one option per line."""
    stripped = text.strip()
    if stripped[:1] in ("[", "{"):
        try:
            data = json.loads(stripped)
        except ValueError:
            return Worked((), f"{where} gave something that looks like JSON but is not.")
        found = _dig(data, key)
        if isinstance(found, dict):
            found = list(found)
        if not isinstance(found, list):
            return Worked((), f"{where} gave no list{f' at {key}' if key else ''}.")
        items = [str(item) for item in found if isinstance(item, (str, int, float))]
    else:
        items = [line.strip() for line in stripped.splitlines()]
    return Worked(tuple(dict.fromkeys(item[:200] for item in items if item and "\n" not in item))
                  [:MAX_OPTIONS])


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


def _filled(source: dict[str, Any], answers: dict[str, Any]) -> dict[str, Any]:
    """An option source with earlier answers put in; in a web address, escaped."""
    def fill(name: str, value: Any) -> Any:
        if isinstance(value, list):
            return [fill(name, item) for item in value]
        if not isinstance(value, str):
            return value
        quote = (lambda text: urllib.parse.quote(text, safe="")) if name == "url" else None
        return fill_references(value, answers, quote)
    return {name: fill(name, value) for name, value in source.items()}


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
        # The hosts an organization lets Antsible reach that are not public; set by the
        # launch routes, which know the config.
        self.allowed_hosts: Any = lambda _organization: frozenset()

    def options(self, organization: str, project: Project, template: Template,
                question: Question, answers: dict[str, Any], fresh: bool = False) -> Worked:
        """The question's options now. ``fresh`` skips the cache, as launching does."""
        if question.source is None:
            return Worked(question.options or ())
        filled = _filled(question.source, answers)
        if "url" in question.source:
            # The host is the one written in the template: a token credential may go to it.
            written = urllib.parse.urlsplit(str(question.source["url"])).netloc
            if "{" in written or urllib.parse.urlsplit(str(filled["url"])).netloc != written:
                return Worked((), "Answers may fill in an address's path and query, never its "
                                  "host.")
        key    = (organization, project.slug, template.slug, question.name,
                  json.dumps(filled, sort_keys=True))
        now    = time.monotonic()
        with self._lock:
            cached = self._cache.get(key)
        if cached is not None and not fresh and now - cached[0] < CACHE_SECONDS:
            return cached[1]
        worked = self._work_out(organization, project, template, filled, answers)
        with self._lock:
            if len(self._cache) >= CACHE_ENTRIES:
                self._cache.clear()
            self._cache[key] = (now, worked)
        return worked

    def _from_url(self, organization: str, template: Template, source: dict[str, Any]) -> Worked:
        """Options from a web address, through the checked fetcher, with one of the template's
        token credentials as the bearer when named."""
        headers = {"Accept": "application/json, text/plain"}
        token_name = source.get("token")
        if token_name:
            if token_name not in template.credentials:
                return Worked((), f"“{token_name}” is not one of the template's credentials.")
            token = self._runner.token_of(organization, token_name)
            if token is None:
                return Worked((), f"“{token_name}” is not a token credential with a secret stored.")
            headers["Authorization"] = f"Bearer {token}"
        try:
            answer = fetch(source["url"], headers=headers,
                           allowed=self.allowed_hosts(organization))
        except FetchRefused as refused:
            return Worked((), str(refused))
        if not 200 <= answer.status < 300:
            return Worked((), f"The address answered {answer.status}.")
        return _listed(answer.body[:MAX_FILE_BYTES].decode("utf-8", errors="replace"),
                       source.get("key", ""), "The address")

    def _work_out(self, organization: str, project: Project, template: Template,
                  source: dict[str, Any], answers: dict[str, Any]) -> Worked:
        if "url" in source:
            return self._from_url(organization, template, source)
        if "command" in source:
            launch = Launch(organization, project, template, "", "", (), (), False, False, 0, {})
            done   = self._runner.option_command(launch, source["command"],
                                                 list(source.get("args", [])), COMMAND_LIMIT_S)
            if isinstance(done, str):
                return Worked((), done)
            if done.returncode != 0:
                said = (done.stderr or "").strip().splitlines()
                return Worked((), f"“{source['command']}” failed"
                                  f"{f': {said[-1][:300]}' if said else ''}.")
            return _listed(done.stdout[:MAX_FILE_BYTES], source.get("key", ""),
                           f"“{source['command']}”")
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
