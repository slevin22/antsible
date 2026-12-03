"""Read ``antsible.d/`` into a ``Config``, with every problem tied to a file and line.

Organizations load independently, like separate installations. One whose files have problems
keeps the last version that loaded cleanly, so a typo in one organization never stops another,
and never replaces something that worked with something that does not.
"""

# =============================================================================
# Imports
# =============================================================================

import datetime
import re

from dataclasses import dataclass, field, replace
from pathlib     import Path
from typing      import Any

from ansible_log_viewer.config.kinds      import (INSTANCE_FILE, KEYS_FILE, ORGANIZATION_FILE,
                                                  PROJECT_FILE, SLUG)
from ansible_log_viewer.config.survey     import TEMPLATE_FILE, presets_of, questions_of
from ansible_log_viewer.config.model      import (Config, ConfigFile, FileProblem, Grant, Instance,
                                                  MAIN_REPOSITORY, Key, Organization, Project,
                                                  Template,
                                                  stand_in_organization)
from ansible_log_viewer.config.references import check_references
from ansible_log_viewer.config.schema     import Record
from ansible_log_viewer.config.yaml_lines import Located, YamlProblem, read_yaml


# =============================================================================
# Constants
# =============================================================================

INSTANCE_NAME     = "instance.yml"
ORGS_FOLDER       = "orgs"
ORG_NAME          = "org.yml"
KEYS_NAME         = "keys.yml"
TEMPLATES_FOLDER  = "templates"
DEFAULT_FORKS     = 5
PROJECTS_FOLDER   = "projects"
PROJECT_NAME      = "project.yml"
YAML_SUFFIXES     = frozenset({".yml", ".yaml"})
MAX_FILES         = 5000
NOT_USED_YET      = "not used yet"
DEFAULT_INSTANCE  = Instance(name="Antsible", default_organization=None)


# =============================================================================
# Types
# =============================================================================

@dataclass
class _Read:
    """One file read and checked against its spec."""

    relative: str
    located : Located | None
    problems: list[FileProblem] = field(default_factory=list)

    def clean(self) -> Located | None:
        """The file's values, if it was read and has no problems."""
        return self.located if not self.problems else None


# =============================================================================
# Helpers
# =============================================================================

def _relative(root: Path, path: Path) -> str:
    return path.relative_to(root).as_posix()


def _read(root: Path, path: Path, spec: Record) -> _Read:
    """Read one file and check it, never raising for anything wrong with its content."""
    relative = _relative(root, path)
    try:
        located = read_yaml(path.read_text(encoding="utf-8"))
    except YamlProblem as problem:
        return _Read(relative, None, [FileProblem(relative, problem.line, problem.message)])
    except (OSError, UnicodeDecodeError) as error:
        message = f"This file cannot be read: {error}."
        return _Read(relative, None, [FileProblem(relative, 1, message)])

    problems = [FileProblem(relative, located.line_of(problem.path), problem.message)
                for problem in spec.check(located.value, ())]
    return _Read(relative, located, problems)


def _inside(root: Path, path: Path) -> bool:
    """Whether a path, once links are followed, is still inside the config folder."""
    try:
        return path.resolve().is_relative_to(root.resolve())
    except OSError:
        return False


def _yaml_files(folder: Path) -> list[Path]:
    """Every YAML file below a folder, skipping hidden names."""
    if not folder.is_dir():
        return []
    found = [path for path in folder.rglob("*")
             if path.suffix in YAML_SUFFIXES and path.is_file()
             and not any(part.startswith(".") for part in path.relative_to(folder).parts)]
    return sorted(found)[:MAX_FILES]


def _grants(relative: str, located: Located) -> tuple[Grant, ...]:
    grants = located.value.get("grants", [])
    return tuple(
        Grant(to=grant["to"], level=grant["can"], targets=_as_list(grant["on"]),
              file=relative, line=located.line_of(("grants", index)))
        for index, grant in enumerate(grants))


def _as_list(value: Any) -> tuple[str, ...]:
    if value is None:
        return ()
    return tuple(value) if isinstance(value, list) else (value,)


def _organization(slug: str, relative: str, located: Located,
                  projects: dict[str, Project], keys: dict[str, Key]) -> Organization:
    value = located.value
    teams = {name: _as_list(rules) for name, rules in value.get("teams", {}).items()}
    return Organization(slug=slug, name=value["name"], description=value.get("description", ""),
                        members=_as_list(value.get("members")), teams=teams,
                        grants=_grants(relative, located), projects=projects, keys=keys,
                        file=relative)


def _keys(relative: str, located: Located) -> dict[str, Key]:
    return {name: Key(name=name, kind=spec["kind"], description=spec.get("description", ""),
                      stored=spec.get("stored", "vault"), file=relative,
                      line=located.line_of(("keys", name)))
            for name, spec in located.value.get("keys", {}).items()}


def _repositories(value: dict[str, Any]) -> dict[str, dict[str, Any]]:
    if "repository" in value:
        return {MAIN_REPOSITORY: dict(value["repository"])}
    return {name: dict(repository) for name, repository in value["repositories"].items()}


def _project(slug: str, relative: str, located: Located,
             templates: dict[str, Template]) -> Project:
    value = located.value
    return Project(slug=slug, name=value["name"], description=value.get("description", ""),
                   owner=value.get("owner"), repositories=_repositories(value),
                   file=relative, templates=templates)


def _template(slug: str, relative: str, located: Located, repositories: dict[str, Any],
              ) -> Template:
    value = located.value
    only  = next(iter(repositories)) if len(repositories) == 1 else ""
    return Template(
        slug        = slug,
        name        = value["name"],
        description = value.get("description", ""),
        playbook    = value["playbook"],
        repository  = value.get("repository", only),
        inventory   = value["inventory"],
        limit       = value.get("limit", ""),
        tags        = _as_list(value.get("tags")),
        skip_tags   = _as_list(value.get("skip_tags")),
        check       = value.get("check", False),
        diff        = value.get("diff", False),
        verbosity   = value.get("verbosity", 0),
        forks       = value.get("forks", DEFAULT_FORKS),
        become      = value.get("become", False),
        keys        = _as_list(value.get("keys")),
        vars        = dict(value.get("vars", {})),
        ask         = _as_list(value.get("ask")),
        allow_vars  = _as_list(value.get("allow_vars")),
        file        = relative,
        line        = 1,
        group       = tuple(part.strip() for part in value.get("group", "").split("/")
                            if part.strip()),
        survey      = questions_of(value.get("survey", {})),
        presets     = presets_of(value.get("presets", {})),
    )


# =============================================================================
# Core Logic
# =============================================================================

class _OrgLoad:
    """Loads one organization's folder, noting every file it finds."""

    def __init__(self, root: Path, folder: Path) -> None:
        self.root   = root
        self.folder = folder
        self.slug   = folder.name
        self.reads : dict[Path, tuple[str, _Read]] = {}

    def load(self) -> tuple[Organization | None, list[ConfigFile]]:
        """Return the organization (``None`` when any file has a problem) and its files."""
        org_path = self.folder / ORG_NAME
        org_read = _read(self.root, org_path, ORGANIZATION_FILE)
        self.reads[org_path] = ("organization", org_read)
        projects = self._projects()
        keys     = self._keys()

        organization = None
        located      = org_read.clean()
        if located is not None:
            organization = _organization(self.slug, org_read.relative, located, projects, keys)
            for problem in check_references(organization):
                for _, read in self.reads.values():
                    if read.relative == problem.file:
                        read.problems.append(problem)

        files = [ConfigFile(read.relative, self.slug, kind, tuple(read.problems))
                 for kind, read in self.reads.values()]
        files += [ConfigFile(_relative(self.root, path), self.slug, NOT_USED_YET)
                  for path in _yaml_files(self.folder)
                  if path not in self.reads and _inside(self.root, path)]
        clean = all(not file.problems for file in files)
        return (organization if clean else None), sorted(files, key=lambda file: file.path)

    def _keys(self) -> dict[str, Key]:
        path = self.folder / KEYS_NAME
        if not path.is_file() or not _inside(self.root, path):
            return {}
        read = _read(self.root, path, KEYS_FILE)
        self.reads[path] = ("keys", read)
        located = read.clean()
        return _keys(read.relative, located) if located is not None else {}

    def _projects(self) -> dict[str, Project]:
        projects: dict[str, Project] = {}
        folder = self.folder / PROJECTS_FOLDER
        for project_folder in sorted(folder.iterdir()) if folder.is_dir() else []:
            path = project_folder / PROJECT_NAME
            if not path.is_file() or not _inside(self.root, path):
                continue
            read = _read(self.root, path, PROJECT_FILE)
            self.reads[path] = ("project", read)
            if not re.fullmatch(SLUG, project_folder.name):
                read.problems.append(FileProblem(read.relative, 1,
                    "The project's folder name must be lowercase letters, digits and dashes."))
            located = read.clean()
            if located is not None:
                slug           = project_folder.name
                templates      = self._templates(project_folder, _repositories(located.value))
                projects[slug] = _project(slug, read.relative, located, templates)
        return projects

    def _templates(self, project_folder: Path, repositories: dict[str, Any]) -> dict[str, Template]:
        templates: dict[str, Template] = {}
        folder = project_folder / TEMPLATES_FOLDER
        for path in _yaml_files(folder):
            if path.parent != folder or not _inside(self.root, path):
                continue
            read = _read(self.root, path, TEMPLATE_FILE)
            self.reads[path] = ("template", read)
            if not re.fullmatch(SLUG, path.stem):
                read.problems.append(FileProblem(read.relative, 1,
                    "A template's file name must be lowercase letters, digits and dashes."))
            located = read.clean()
            if located is not None:
                templates[path.stem] = _template(path.stem, read.relative, located, repositories)
        return templates


def _load_instance(root: Path, files: list[ConfigFile]) -> Instance | None:
    path = root / INSTANCE_NAME
    if not path.is_file():
        return DEFAULT_INSTANCE
    read = _read(root, path, INSTANCE_FILE)
    files.append(ConfigFile(read.relative, None, "instance", tuple(read.problems)))
    located = read.clean()
    if located is None:
        return None
    value = located.value
    return Instance(name=value.get("name", DEFAULT_INSTANCE.name),
                    default_organization=value.get("default_organization"))


def load_config(root: Path, previous: Config | None = None) -> Config:
    """Read every config file below ``root``. Broken parts keep their ``previous`` version."""
    files: list[ConfigFile] = []
    instance = _load_instance(root, files)
    if instance is None:
        instance = previous.instance if previous is not None else DEFAULT_INSTANCE

    organizations: dict[str, Organization] = {}
    orgs_folder = root / ORGS_FOLDER
    for folder in sorted(orgs_folder.iterdir()) if orgs_folder.is_dir() else []:
        if not folder.is_dir() or folder.name.startswith(".") or not _inside(root, folder):
            continue
        if not re.fullmatch(SLUG, folder.name):
            files.append(ConfigFile(_relative(root, folder), None, "organization", (FileProblem(
                _relative(root, folder), 1,
                "An organization's folder name must be lowercase letters, digits and dashes."),)))
            continue
        organization, org_files = _OrgLoad(root, folder).load()
        files += org_files
        if organization is None and previous is not None:
            organization = previous.organizations.get(folder.name)
        if organization is not None:
            organizations[folder.name] = organization

    if not orgs_folder.is_dir():
        stand_in = stand_in_organization()
        organizations[stand_in.slug] = stand_in

    if instance.default_organization not in (None, *organizations):
        files = [replace(file, problems=(*file.problems, FileProblem(
                     file.path, 1, f"There is no organization “{instance.default_organization}”.")))
                 if file.kind == "instance" else file for file in files]

    loaded_at = datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds")
    return Config(instance=instance, organizations=organizations, files=tuple(files),
                  loaded_at=loaded_at)
