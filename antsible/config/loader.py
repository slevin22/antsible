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

import yaml

from antsible.config.kinds      import (ENVIRONMENT_FILE, INSTANCE_FILE, INVENTORY_FILE,
                                        CREDENTIAL_TYPE_FILE, CREDENTIALS_FILE,
                                        LIBRARY_FILE, ORGANIZATION_FILE, PROJECT_FILE,
                                        SLUG)
from antsible.config.survey     import TEMPLATE_FILE, presets_of, questions_of
from antsible.config.model      import (Config, ConfigFile, FileProblem, Grant, Instance,
                                        DEFAULT_ANSIBLE, DEFAULT_BASE,
                                        CREDENTIAL_KINDS, DEFAULT_ENVIRONMENT, MAIN_REPOSITORY,
                                        Credential, CredentialField, CredentialType,
                                        Environment, Inventory, InventorySource, Organization,
                                        Project, Schedule, TEMPLATE_DEFAULTABLE, Template,
                                        Workflow, stand_in_organization)
from antsible.config.schedules  import schedule_of
from antsible.config.workflows  import workflow_of
from antsible.config.folders    import (FOLDER_SUFFIX, SHARED_FOLDER, TEMPLATE_PIECE,
                                        WORKFLOW_PIECE, Read, assemble_schedule,
                                        assemble_template, assemble_workflow,
                                        gather_credentials)
from antsible.config.references import check_references
from antsible.config.schema     import Record
from antsible.config.yaml_lines import Located, YamlProblem, read_yaml
from antsible.inventory_rules   import rules_problems


# =============================================================================
# Constants
# =============================================================================

INSTANCE_NAME     = "instance.yml"
ORGS_FOLDER       = "orgs"
ORG_NAME          = "org.yml"
CREDENTIALS_NAME  = "credentials.yml"
LIBRARY_NAME      = "library.yml"
CREDENTIAL_TYPES_FOLDER = "credential-types"
ENVIRONMENTS_FOLDER = "environments"
INVENTORIES_FOLDER = "inventories"
INVENTORY_NAME    = "inventory.yml"
HOSTS_FOLDER      = "hosts"
INVENTORY_PIECE   = "inventory file"
TEMPLATES_FOLDER  = "templates"
WORKFLOWS_FOLDER  = "workflows"
SCHEDULES_FOLDER  = "schedules"
PROJECTS_FOLDER   = "projects"
PROJECT_NAME      = "project.yml"
YAML_SUFFIXES     = frozenset({".yml", ".yaml"})
MAX_FILES         = 5000
NOT_USED_YET      = "not used yet"
SHARED_PIECE      = "shared piece"
MAX_GROUP_DEPTH   = 6
GROUP_NAME        = re.compile(r"[A-Za-z0-9_@+ -][A-Za-z0-9_.@+ -]{0,59}")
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
    except UnicodeDecodeError:
        return _Read(relative, None, [FileProblem(relative, 1, "This file is not UTF-8 text.")])
    except OSError as error:
        # Said without the path or the system's words, which would name folders on the server.
        reason = "it is too large or not a plain file" if isinstance(error, IsADirectoryError) \
            else "it is missing" if isinstance(error, FileNotFoundError) \
            else "the server cannot open it"
        return _Read(relative, None,
                     [FileProblem(relative, 1, f"This file cannot be read: {reason}.")])

    problems = [FileProblem(relative, located.line_of(problem.path), problem.message)
                for problem in spec.check(located.value, ())]
    return _Read(relative, located, problems)


def _inside(root: Path, path: Path) -> bool:
    """Whether a path, once links are followed, is still inside the config folder."""
    try:
        return path.resolve().is_relative_to(root.resolve())
    except OSError:
        return False


def _yaml_syntax(relative: str, path: Path) -> tuple[FileProblem, ...]:
    """An Ansible file's YAML problem, if it cannot be read at all. Ansible checks the rest."""
    # Ansible's own files may use anchors, so the plain safe loader checks them; nothing here
    # turns what it reads into text again, which is where aliases could grow huge.
    try:
        yaml.safe_load(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError):
        return (FileProblem(relative, 1, "This file cannot be read."),)
    except yaml.YAMLError as error:
        mark = getattr(error, "problem_mark", None)
        return (FileProblem(relative, (mark.line + 1) if mark else 1,
                            f"This is not valid YAML: {getattr(error, 'problem', error)}."),)
    return ()


def _rules_problems(relative: str, path: Path) -> tuple[FileProblem, ...]:
    """A rules file's problems (inventory_rules.rules_problems), each on the line of the group
    or variable it is about when that can be told."""
    try:
        text = path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return (FileProblem(relative, 1, "This file cannot be read."),)
    lines = text.splitlines()

    def line_of(message: str) -> int:
        about = re.match(r"(?:groups|compose)\.([A-Za-z0-9_]+):", message)
        if about is None:
            return 1
        wanted = re.compile(rf"\s+['\"]?{re.escape(about.group(1))}['\"]?\s*:")
        return next((index for index, line in enumerate(lines, 1) if wanted.match(line)), 1)
    return tuple(FileProblem(relative, line_of(message), message)
                 for message in rules_problems(text))


def _in_hosts(org_folder: Path, path: Path) -> bool:
    """Whether a file is in a folder inside an inventory's (hosts/, or another of its sources):
    Ansible's to read."""
    parts = path.relative_to(org_folder).parts
    return len(parts) > 3 and parts[0] == INVENTORIES_FOLDER


# Names given to the one source of an inventory written before sources existed.
OWN_HOSTS_SOURCE    = "Hosts"
PROJECT_FILE_SOURCE = "Project file"


def sources_of(value: dict[str, Any]) -> tuple[InventorySource, ...]:
    """An inventory file's sources. One written before sources is read as what it describes:
    its hosts/ folder, a project's file, or other inventories, each as one source named after
    what it reads."""
    if "sources" in value:
        return tuple(InventorySource(
            name=item["name"], kind=next(key for key in ("files", "project", "inventory",
                                                         "rules") if key in item),
            files=item.get("files", ""), project=item.get("project", ""),
            repository=item.get("repository", ""), path=item.get("path", ""),
            inventory=item.get("inventory", ""), limit=item.get("limit", ""),
            rules=item.get("rules", ""))
            for item in value["sources"])
    if "source" in value:
        return (InventorySource(name=PROJECT_FILE_SOURCE, kind="project", **value["source"]),)
    if "from" in value:
        return (InventorySource(name=value["from"], kind="inventory", inventory=value["from"],
                                limit=value["limit"]),)
    if "combine" in value:
        return tuple(InventorySource(name=name, kind="inventory", inventory=name)
                     for name in dict.fromkeys(_as_list(value["combine"])))
    return (InventorySource(name=OWN_HOSTS_SOURCE, kind="files", files=HOSTS_FOLDER),)


def kind_of(sources: tuple[InventorySource, ...]) -> str:
    """What an inventory's sources make it, for showing: one kind, or ``several``. Rules only
    add to what the others give, so they never change it."""
    kinds = {source.kind for source in sources} - {"rules"}
    if len(kinds) > 1:
        return "several"
    if kinds == {"inventory"}:
        return "filtered" if len(sources) == 1 and sources[0].limit else "combined"
    return "source" if kinds == {"project"} else "files"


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
                  projects: dict[str, Project], credentials: dict[str, Credential]) -> Organization:
    value = located.value
    teams = {name: _as_list(rules) for name, rules in value.get("teams", {}).items()}
    return Organization(slug=slug, name=value["name"], description=value.get("description", ""),
                        members=_as_list(value.get("members")), teams=teams,
                        grants=_grants(relative, located), projects=projects,
                        credentials=credentials,
                        file=relative, accent=value.get("accent", "").lower(),
                        self_approval=value.get("self_approval") is True,
                        outbound_email=_as_list(value.get("outbound", {}).get("email")),
                        outbound_hosts=tuple(host.lower() for host in
                                             _as_list(value.get("outbound", {}).get("hosts"))))


def _credential(name: str, spec: dict[str, Any], relative: str, line: int) -> Credential:
    links = {own: ((target.split(".", 1)[0], target.split(".", 1)[1]) if "." in target
                   else (target, own))
             for own, target in spec.get("links", {}).items()}
    return Credential(name=name, kind=spec["kind"], description=spec.get("description", ""),
               stored=spec.get("stored", "vault"), file=relative, line=line, links=links)


def _credentials(relative: str, located: Located) -> dict[str, Credential]:
    return {name: _credential(name, spec, relative, located.line_of(("credentials", name)))
            for name, spec in located.value.get("credentials", {}).items()}


def _repositories(value: dict[str, Any]) -> dict[str, dict[str, Any]]:
    if "repository" in value:
        return {MAIN_REPOSITORY: dict(value["repository"])}
    return {name: dict(repository) for name, repository in value["repositories"].items()}


def _project(slug: str, relative: str, located: Located,
             templates: dict[str, Template], workflows: dict[str, Workflow]) -> Project:
    value = located.value
    return Project(slug=slug, name=value["name"], description=value.get("description", ""),
                   owner=value.get("owner"), repositories=_repositories(value),
                   file=relative, templates=templates, workflows=workflows,
                   collections=_as_list(value.get("collections")),
                   retention=dict(value.get("retention", {})),
                   cfg_allowed=_as_list(value.get("ansible_cfg", {}).get("allow")),
                   environment=value.get("environment", DEFAULT_ENVIRONMENT))


def _template(slug: str, relative: str, value: dict[str, Any], repositories: dict[str, Any],
              ) -> Template:
    only  = next(iter(repositories)) if len(repositories) == 1 else ""
    return Template(
        slug        = slug,
        name        = value["name"],
        description = value.get("description", ""),
        playbook    = value["playbook"],
        repository  = value.get("repository", only),
        inventory   = value.get("inventory", ""),
        inventories = _as_list(value.get("inventories")),
        limit       = value.get("limit", ""),
        tags        = _as_list(value.get("tags")),
        skip_tags   = _as_list(value.get("skip_tags")),
        # The settings the server may give a default for: the template's own, or Antsible's
        # until the server's are applied (with_template_defaults).
        check       = value.get("check", TEMPLATE_DEFAULTABLE["check"]),
        diff        = value.get("diff", TEMPLATE_DEFAULTABLE["diff"]),
        verbosity   = value.get("verbosity", TEMPLATE_DEFAULTABLE["verbosity"]),
        forks       = value.get("forks", TEMPLATE_DEFAULTABLE["forks"]),
        # none: no limit, the template's own choice, so the server's default does not apply.
        time_limit  = None if value.get("time_limit") == "none"
                      else value.get("time_limit", TEMPLATE_DEFAULTABLE["time_limit"]),
        notify      = dict(value.get("notify", {})),
        webhook     = dict(value.get("webhook", {})),
        strategy    = value.get("strategy", TEMPLATE_DEFAULTABLE["strategy"]),
        become      = value.get("become", TEMPLATE_DEFAULTABLE["become"]),
        require_limit = bool(value.get("require_limit", False)),
        own         = frozenset(name for name in TEMPLATE_DEFAULTABLE if name in value),
        credentials = _as_list(value.get("credentials")),
        vars        = dict(value.get("vars", {})),
        ask         = _asked(value),
        allow_vars  = _as_list(value.get("allow_vars")),
        file        = relative,
        line        = 1,
        survey      = questions_of(value.get("survey", {})),
        presets     = presets_of(value.get("presets", {})),
    )


def with_template_defaults(organization: Organization, defaults: dict[str, Any]) -> Organization:
    """The organization with each template setting its file leaves out taken from the server's
    template defaults (instance.yml), or else Antsible's own. A template's own value wins."""
    def resolved(template: Template) -> Template:
        changes: dict[str, Any] = {name: defaults.get(name, builtin)
                                   for name, builtin in TEMPLATE_DEFAULTABLE.items()
                                   if name not in template.own}
        changed = replace(template, **changes,
                          from_server=frozenset(name for name in changes if name in defaults))
        return template if changed == template else changed
    projects = {slug: {name: resolved(template) for name, template in project.templates.items()}
                for slug, project in organization.projects.items()}
    if all(projects[slug][name] is template for slug, project in organization.projects.items()
           for name, template in project.templates.items()):
        # Nothing changed: the very same organization, as one kept from before is.
        return organization
    return replace(organization, projects={
        slug: replace(project, templates=projects[slug])
        for slug, project in organization.projects.items()})


def _asked(value: dict[str, Any]) -> tuple[str, ...]:
    """What a template asks for at launch. One that names no inventory asks which to run on, so
    it is never launched without hosts."""
    asked = _as_list(value.get("ask"))
    if not value.get("inventory") and not value.get("inventories") and "inventories" not in asked:
        asked = (*asked, "inventories")
    return asked


# =============================================================================
# Core Logic
# =============================================================================

class _OrgLoad:
    """Loads one organization's folder, noting every file it finds."""

    def __init__(self, root: Path, folder: Path) -> None:
        self.root   = root
        self.folder = folder
        self.slug   = folder.name
        self.reads : dict[Path, tuple[str, Read]] = {}

    def load(self) -> tuple[Organization | None, list[ConfigFile]]:
        """Return the organization (``None`` when any file has a problem) and its files."""
        org_path = self.folder / ORG_NAME
        org_read = _read(self.root, org_path, ORGANIZATION_FILE)
        self.reads[org_path] = ("organization", org_read)
        projects = self._projects()
        types    = self._credential_types()
        credentials     = {name: replace(credential, type=types.get(credential.kind))
                    for name, credential in self._credentials().items()}
        library, signed_only = self._library()
        environments = self._environments()
        inventories = self._inventories()
        schedules   = self._schedules(self.folder)

        organization = None
        located      = org_read.clean()
        if located is not None:
            organization = replace(_organization(self.slug, org_read.relative, located, projects,
                                                 credentials),
                                   library=library, signed_only=signed_only,
                                   credential_types=types, environments=environments,
                                   inventories=inventories, schedules=schedules)
            for problem in check_references(organization):
                for _, read in self.reads.values():
                    if read.relative == problem.file:
                        read.problems.append(problem)

        rules = self._rules_files(inventories)
        named = {(self.root / inventory.folder / source.files).resolve()
                 for inventory in inventories.values() for source in inventory.sources
                 if source.kind == "files"}
        files = [ConfigFile(read.relative, self.slug, kind, tuple(read.problems))
                 for kind, read in self.reads.values()]
        shared = self.folder / SHARED_FOLDER
        for path in _yaml_files(self.folder):
            if path in self.reads or not _inside(self.folder, path):
                continue
            relative = _relative(self.root, path)
            if path in rules:
                files.append(ConfigFile(relative, self.slug, INVENTORY_PIECE,
                                        _rules_problems(relative, path)))
            elif _in_hosts(self.folder, path) or path.resolve() in named:
                # Ansible's own: in a folder a source reads, or a file a source names.
                files.append(ConfigFile(relative, self.slug, INVENTORY_PIECE,
                                        _yaml_syntax(relative, path)))
            else:
                files.append(ConfigFile(relative, self.slug, SHARED_PIECE
                                        if path.is_relative_to(shared) else NOT_USED_YET))
        clean = all(not file.problems for file in files)
        return (organization if clean else None), sorted(files, key=lambda file: file.path)

    def _inventories(self) -> dict[str, Inventory]:
        """The organization's inventories, one folder each with an ``inventory.yml``. Files in
        a folder's ``hosts/`` are Ansible's own, read by Ansible, not here."""
        folder = self.folder / INVENTORIES_FOLDER
        found: dict[str, Inventory] = {}
        for place in sorted(folder.iterdir()) if folder.is_dir() else []:
            path = place / INVENTORY_NAME
            if not path.is_file() or not _inside(self.folder, path):
                continue
            read = _read(self.root, path, INVENTORY_FILE)
            self.reads[path] = ("inventory", read)
            if not re.fullmatch(SLUG, place.name):
                read.problems.append(FileProblem(read.relative, 1, "An inventory's folder name "
                                                 "must be lowercase letters, digits, dashes "
                                                 "and underscores."))
                continue
            located = read.clean()
            if located is None:
                continue
            value = located.value
            sources = sources_of(value)
            found[place.name] = Inventory(
                slug=place.name, name=value["name"], description=value.get("description", ""),
                kind=kind_of(sources), file=read.relative, folder=_relative(self.root, place),
                sources=sources, credentials=_as_list(value.get("credentials")),
                collections=_as_list(value.get("collections")),
                cache_minutes=value.get("cache_minutes"))
        return found

    def _rules_files(self, inventories: dict[str, Inventory]) -> set[Path]:
        """The files rules sources name, each checked by itself (see _rules_problems); a rules
        source whose file is not there, or not in its inventory's folder, is a problem of the
        inventory's file."""
        found: set[Path] = set()
        for inventory in inventories.values():
            folder = (self.root / inventory.folder).resolve()
            for source in inventory.sources:
                if source.kind != "rules":
                    continue
                path = self.root / inventory.folder / source.rules
                read = next((read for _, read in self.reads.values()
                             if read.relative == inventory.file), None)
                if not path.resolve().is_relative_to(folder) or path.is_symlink():
                    message = (f"The rules of {source.name} must be a file in the "
                               "inventory's folder.")
                elif not path.is_file():
                    message = (f"The rules of {source.name}, {source.rules}, are not there yet; "
                               "add the file, or save the rules on the Inventory page (Groups).")
                else:
                    found.add(path)
                    continue
                if read is not None:
                    read.problems.append(FileProblem(read.relative, 1, message))
        return found

    def _environments(self) -> dict[str, Environment]:
        """The organization's environments, one per file in ``environments/``."""
        folder = self.folder / ENVIRONMENTS_FOLDER
        found: dict[str, Environment] = {}
        for path in sorted(folder.glob("*.y*ml")) if folder.is_dir() else []:
            if not path.is_file() or not _inside(self.folder, path):
                continue
            read = _read(self.root, path, ENVIRONMENT_FILE)
            self.reads[path] = ("environment", read)
            slug = path.name.rsplit(".", 1)[0]
            if not re.fullmatch(SLUG, slug):
                read.problems.append(FileProblem(read.relative, 1, "An environment's file name "
                                                 "must be lowercase letters, digits, dashes "
                                                 "and underscores."))
                continue
            located = read.clean()
            if located is None:
                continue
            value = located.value
            found[slug] = Environment(
                slug=slug, name=value["name"], description=value.get("description", ""),
                ansible=value.get("ansible", DEFAULT_ANSIBLE), base=value.get("base", DEFAULT_BASE),
                collections=_as_list(value.get("collections")),
                python={name: str(version) for name, version in value.get("python", {}).items()},
                system=_as_list(value.get("system")),
                keep_conflicts=_as_list(value.get("keep_conflicts")), file=read.relative)
        return found

    def _credential_types(self) -> dict[str, CredentialType]:
        """The organization's own credential types, one per file in ``credential-types/``."""
        folder = self.folder / CREDENTIAL_TYPES_FOLDER
        types: dict[str, CredentialType] = {}
        for path in sorted(folder.glob("*.y*ml")) if folder.is_dir() else []:
            if not path.is_file() or not _inside(self.folder, path):
                continue
            read = _read(self.root, path, CREDENTIAL_TYPE_FILE)
            self.reads[path] = ("credential type", read)
            slug = path.name.rsplit(".", 1)[0]
            if not re.fullmatch(SLUG, slug):
                read.problems.append(FileProblem(read.relative, 1, "A credential type's file name "
                                                 "must be lowercase letters, digits, dashes "
                                                 "and underscores."))
                continue
            if slug in CREDENTIAL_KINDS:
                read.problems.append(FileProblem(read.relative, 1, f"“{slug}” is a built-in kind; "
                                                 f"give this type another file name."))
                continue
            located = read.clean()
            if located is None:
                continue
            value  = located.value
            inject = value.get("inject", {})
            types[slug] = CredentialType(
                slug=slug, name=value["name"], description=value.get("description", ""),
                fields=tuple(CredentialField(name, spec.get("label", name), spec.get("help", ""),
                                      spec.get("secret", True), spec.get("multiline", False),
                                      spec.get("required", False),
                                      tuple(spec.get("choices", ())), spec.get("default", ""))
                             for name, spec in value["fields"].items()),
                env=dict(inject.get("env", {})), vars=dict(inject.get("vars", {})),
                files=dict(inject.get("files", {})), file=read.relative)
        return types

    def _library(self) -> tuple[dict[str, str], bool]:
        """The organization's library: collections by name, with their versions, and whether
        it takes only signed ones."""
        path = self.folder / LIBRARY_NAME
        if not path.is_file() or not _inside(self.folder, path):
            return {}, False
        read = _read(self.root, path, LIBRARY_FILE)
        self.reads[path] = ("library", read)
        located = read.clean()
        if located is None:
            return {}, False
        entries = located.value.get("collections", {})
        return ({name: entry["version"] for name, entry in entries.items()},
                located.value.get("require_signatures") is True)

    def _inside(self, path: Path) -> bool:
        return _inside(self.folder, path)

    def _reader(self, path: Path, spec: Record) -> _Read:
        return _read(self.root, path, spec)

    def _credentials(self) -> dict[str, Credential]:
        """Credentials from ``credentials.yml``, then one per file from ``credentials.d/``."""
        credentials: dict[str, Credential] = {}
        path    = self.folder / CREDENTIALS_NAME
        read    = None
        located = None
        if path.is_file() and _inside(self.folder, path):
            read = _read(self.root, path, CREDENTIALS_FILE)
            self.reads[path] = ("credentials", read)
            located = read.clean()
            credentials = _credentials(read.relative, located) if located is not None else {}
        pieces, reads = gather_credentials(self.folder, self._reader, self._inside)
        for _, piece_path, piece_read in reads:
            self.reads[piece_path] = ("credential", piece_read)
        for name, (piece_read, piece) in pieces.items():
            if name in credentials:
                piece_read.problems.append(FileProblem(
                    piece_read.relative, 1, f"The credential “{name}” is also in credentials.yml."))
                continue
            credentials[name] = _credential(name, piece.value, piece_read.relative, 1)
        # The 1Password token's credential may be in credentials.yml or in credentials.d/, so
        # it is looked for once both are read.
        token = located.value.get("onepassword", {}).get("token") if located else None
        if token in credentials:
            credentials[token] = replace(credentials[token], manages="onepassword")
        elif token is not None and located is not None and read is not None:
            read.problems.append(FileProblem(read.relative, located.line_of(("onepassword",)),
                                             f"There is no credential “{token}” here to hold "
                                             f"the 1Password token."))
        return credentials

    def _projects(self) -> dict[str, Project]:
        projects: dict[str, Project] = {}
        folder = self.folder / PROJECTS_FOLDER
        for project_folder in sorted(folder.iterdir()) if folder.is_dir() else []:
            path = project_folder / PROJECT_NAME
            if not path.is_file() or not _inside(self.folder, path):
                continue
            read = _read(self.root, path, PROJECT_FILE)
            self.reads[path] = ("project", read)
            if not re.fullmatch(SLUG, project_folder.name):
                read.problems.append(FileProblem(read.relative, 1,
                    "The project's folder name must be lowercase letters, digits, dashes and "
                    "underscores."))
            located = read.clean()
            if located is not None:
                slug           = project_folder.name
                templates      = self._templates(project_folder, _repositories(located.value))
                projects[slug] = replace(_project(slug, read.relative, located, templates,
                                                  self._workflows(project_folder)),
                                         schedules=self._schedules(project_folder))
        return projects

    def _entries(self, folder: Path, group: tuple[str, ...] = (),
                 ) -> list[tuple[tuple[str, ...], str, Path, Path | None]]:
        """Each thing below a folder: its group (the folders it sits in), name, file and, for a
        ``.d`` folder, the folder. Other folders are groups, nested up to MAX_GROUP_DEPTH."""
        found: list[tuple[tuple[str, ...], str, Path, Path | None]] = []
        if not folder.is_dir() or not _inside(self.folder, folder):
            return found
        for path in sorted(folder.iterdir()):
            if path.name.startswith(".") or not _inside(self.folder, path):
                continue
            if path.is_dir() and path.name.endswith(FOLDER_SUFFIX):
                found.append((group, path.name.removesuffix(FOLDER_SUFFIX), path, path))
            elif path.is_dir() and len(group) < MAX_GROUP_DEPTH and GROUP_NAME.fullmatch(path.name):
                found += self._entries(path, (*group, path.name))
            elif path.suffix in YAML_SUFFIXES and path.is_file():
                found.append((group, path.stem, path, None))
        return found

    def _pieces(self, folder: Path, kind: str, piece: str,
                assembler: Any) -> dict[str, tuple[str, dict[str, Any], tuple[str, ...],
                                                   tuple[tuple[str, ...], ...]]]:
        """Things written as one file each, or as ``<name>.d/`` folders of pieces, by name, with
        the file that holds each, its checked values, its group and other groups that link it.

        A link in a second group folder to the same file lists the thing there too; two
        different files with one name are refused.
        """
        found : dict[str, tuple[str, dict[str, Any], tuple[str, ...],
                               tuple[tuple[str, ...], ...]]] = {}
        homes : dict[str, Path] = {}
        extras: dict[str, list[tuple[str, ...]]] = {}
        entries = self._entries(folder)
        linked  = [entry for entry in entries if entry[2].is_symlink()]
        for group, slug, path, piece_folder in [entry for entry in entries if entry not in linked]:
            base = path if piece_folder is None else piece_folder / piece
            if not base.is_file():
                continue
            value, reads = assembler(base, piece_folder, self._reader, self._inside)
            for read_kind, read_path, read in reads:
                self.reads[read_path] = (read_kind, read)
            first = reads[0][2]
            if not re.fullmatch(SLUG, slug):
                first.problems.append(FileProblem(first.relative, 1,
                    f"A {kind}'s name must be lowercase letters, digits, dashes and underscores."))
                value = None
            if slug in homes:
                first.problems.append(FileProblem(first.relative, 1,
                    f"Another {kind} is also called “{slug}” "
                    f"({_relative(self.root, homes[slug])}); names are unique in a project."))
                value = None
            if value is not None and "group" in value:
                first.problems.append(FileProblem(first.relative, 1,
                    "Groups are folders now: move this file into a folder for each group, "
                    "such as Deploys/Web/, and remove “group”."))
                value = None
            homes[slug] = path
            if value is not None:
                found[slug] = (first.relative, value, group, ())
        for group, slug, path, _ in linked:
            home = homes.get(slug)
            if home is not None and path.resolve() == home.resolve():
                extras.setdefault(slug, []).append(group)
        for slug, groups in extras.items():
            if slug in found:
                relative, value, group, _ = found[slug]
                found[slug] = (relative, value, group, tuple(groups))
        return found

    def _templates(self, project_folder: Path, repositories: dict[str, Any]) -> dict[str, Template]:
        """A project's templates."""
        def assembler(base: Path, folder: Path | None, reader: Any, inside: Any) -> Any:
            return assemble_template(base, folder, TEMPLATE_FILE, reader, inside)
        found = self._pieces(project_folder / TEMPLATES_FOLDER, "template", TEMPLATE_PIECE,
                             assembler)
        return {slug: replace(_template(slug, relative, value, repositories), group=group,
                              also_in=also_in)
                for slug, (relative, value, group, also_in) in found.items()}

    def _schedules(self, project_folder: Path) -> dict[str, Schedule]:
        """A project's schedules, or (given the organization's folder) the organization's."""
        found = self._pieces(project_folder / SCHEDULES_FOLDER, "schedule", "schedule.yml",
                             assemble_schedule)
        return {slug: replace(schedule_of(slug, relative, value), group=group)
                for slug, (relative, value, group, _) in found.items()}

    def _workflows(self, project_folder: Path) -> dict[str, Workflow]:
        """A project's workflows."""
        found = self._pieces(project_folder / WORKFLOWS_FOLDER, "workflow", WORKFLOW_PIECE,
                             assemble_workflow)
        return {slug: replace(workflow_of(slug, relative, value), group=group, also_in=also_in)
                for slug, (relative, value, group, also_in) in found.items()}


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
                    default_organization=value.get("default_organization"),
                    retention={part: dict(rules)
                               for part, rules in value.get("retention", {}).items()},
                    galaxy_keyring=value.get("galaxy_keyring", ""),
                    default_ansible=value.get("environments", {}).get("ansible", DEFAULT_ANSIBLE),
                    default_base=value.get("environments", {}).get("base", DEFAULT_BASE),
                    integrations=dict(value.get("integrations", {})),
                    template_defaults=dict(value.get("template_defaults", {})))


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
                "An organization's folder name must be lowercase letters, digits, dashes and "
                "underscores."),)))
            continue
        organization, org_files = _OrgLoad(root, folder).load()
        files += org_files
        if organization is None and previous is not None:
            organization = previous.organizations.get(folder.name)
        if organization is not None:
            # Again for one kept from before, so a changed default reaches it too.
            organizations[folder.name] = with_template_defaults(organization,
                                                                instance.template_defaults)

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
