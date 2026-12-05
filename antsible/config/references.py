"""Check that the names an organization's files use point at things that exist in it."""

# =============================================================================
# Imports
# =============================================================================

import difflib

from antsible.config.model     import (CREDENTIAL_KINDS, DEFAULT_ENVIRONMENT, FileProblem,
                                       Inventory, Organization,
                                       Project, Template, Workflow)
from antsible.config.injection import template_problem
from antsible.config.survey    import answer_problem
from antsible.config.workflows import (MAX_NESTING, MAX_RUNS_FROM_ONE, is_workflow_reference,
                                       references_to_workflow)


# =============================================================================
# Helpers
# =============================================================================

def _suggest(name: str, known: list[str]) -> str:
    close = difflib.get_close_matches(name, known, n=1)
    return f" Did you mean “{close[0]}”?" if close else ""


def _team_problem(organization: Organization, principal: str, file: str, line: int,
                  ) -> FileProblem | None:
    if not principal.startswith("team:"):
        return None
    team = principal.removeprefix("team:")
    if team in organization.teams:
        return None
    return FileProblem(file, line, f"There is no team “{team}” in this organization."
                                   f"{_suggest(team, list(organization.teams))}")


def _target_problem(organization: Organization, target: str, file: str, line: int,
                    ) -> FileProblem | None:
    """Projects and credentials must exist. Inventories and objects inside projects are checked once
    Antsible reads them."""
    kind, _, name = target.partition(":")
    if kind == "credential":
        if name in organization.credentials:
            return None
        return FileProblem(file, line, f"There is no credential “{name}” in this organization."
                                       f"{_suggest(name, list(organization.credentials))}")
    if not name or kind == "inventory":
        return None
    project_name, _, inner = name.partition("/") if kind != "project" else (name, "", "")
    found = next((project for project in organization.projects.values()
                  if project.name == project_name), None)
    if found is None:
        names = [project.name for project in organization.projects.values()]
        return FileProblem(file, line, f"There is no project “{project_name}” in this organization."
                                       f"{_suggest(project_name, names)}")
    if kind == "template":
        names = [template.name for template in found.templates.values()]
        if inner not in names:
            return FileProblem(file, line, f"Project {project_name} has no template “{inner}”."
                                           f"{_suggest(inner, names)}")
    return None


def _template_problems(organization: Organization) -> list[FileProblem]:
    """A template must name one of its project's repositories, and credentials that exist."""
    problems = []
    for project in organization.projects.values():
        for template in project.templates.values():
            if not template.repository:
                problems.append(FileProblem(template.file, template.line,
                    f"Say which repository the playbook is in: one of "
                    f"{', '.join(project.repositories)}."))
            elif template.repository not in project.repositories:
                problems.append(FileProblem(template.file, template.line,
                    f"Project {project.name} has no repository “{template.repository}”."
                    f"{_suggest(template.repository, list(project.repositories))}"))
            problems += [FileProblem(template.file, template.line,
                                     f"There is no credential “{credential}” in this organization."
                                     f"{_suggest(credential, list(organization.credentials))}")
                         for credential in template.credentials
                         if credential not in organization.credentials]
    return problems


def find_template(organization: Organization, project: Project, target: str,
                  ) -> tuple[Project, Template] | None:
    """The template a workflow step names: by file name or name, in its project or, written
    ``project/template``, in another project of the organization."""
    place: Project | None = project
    if "/" in target:
        wanted, target = target.split("/", 1)
        place = organization.projects.get(wanted) or next(
            (other for other in organization.projects.values()
             if other.name.lower() == wanted.lower()), None)
    if place is None:
        return None
    found = place.templates.get(target) or next(
        (template for template in place.templates.values()
         if template.name.lower() == target.lower()), None)
    return (place, found) if found is not None else None


def find_workflow(organization: Organization, project: Project, target: str,
                  ) -> tuple[Project, Workflow] | None:
    """The workflow a schedule names, as find_template finds templates."""
    place: Project | None = project
    if "/" in target:
        wanted, target = target.split("/", 1)
        place = organization.projects.get(wanted) or next(
            (other for other in organization.projects.values()
             if other.name.lower() == wanted.lower()), None)
    if place is None:
        return None
    found = place.workflows.get(target) or next(
        (workflow for workflow in place.workflows.values()
         if workflow.name.lower() == target.lower()), None)
    return (place, found) if found is not None else None


def _schedule_problems(organization: Organization) -> list[FileProblem]:
    """Each schedule runs something that exists, with only what it allows."""
    problems = []
    # The organization's own schedules read inventories, and only they do.
    for schedule in organization.schedules.values():
        place = f"Schedule “{schedule.name}”"
        if schedule.kind != "read":
            problems.append(FileProblem(schedule.file, 1, f"{place}: the organization's own "
                                        "schedules read inventories; one that runs a template "
                                        "or workflow belongs in its project's schedules/."))
        elif schedule.target not in organization.inventories:
            problems.append(FileProblem(schedule.file, 1,
                                        f"{place} reads “{schedule.target}”, which is not an "
                                        "inventory here."))
        elif schedule.source and \
                organization.inventories[schedule.target].source(schedule.source) is None:
            inventory = organization.inventories[schedule.target]
            known     = [source.name for source in inventory.sources]
            problems.append(FileProblem(schedule.file, 1,
                                        f"{place} reads the source “{schedule.source}”, which "
                                        f"{inventory.name} does not have."
                                        f"{_suggest(schedule.source, known)}"))
    for project in organization.projects.values():
        for schedule in project.schedules.values():
            place = f"Schedule “{schedule.name}”"
            if schedule.kind == "read":
                problems.append(FileProblem(schedule.file, 1, f"{place}: inventories belong to "
                                            "the organization, so a schedule that reads one "
                                            "lives in the organization's schedules/ folder."))
                continue
            found = (find_template(organization, project, schedule.target)
                     if schedule.kind == "template"
                     else find_workflow(organization, project, schedule.target))
            if found is None:
                problems.append(FileProblem(schedule.file, 1,
                    f"{place} runs “{schedule.target}”, which is not a {schedule.kind} here."))
                continue
            owner = found[1]
            if isinstance(owner, Template):
                problems += [FileProblem(schedule.file, 1,
                                         f"{place}: {owner.name} does not let “{name}” be changed.")
                             for name in schedule.values if name not in owner.ask]
            for name, value in schedule.answers.items():
                question = owner.question(name)
                if question is None:
                    message = f"{owner.name} has no question “{name}”."
                elif question.type == "password":
                    message = f"“{name}” is a password, which is never written in a file."
                elif isinstance(value, str) and "{{" in value:
                    message = ""  # Filled in as it fires, and checked then.
                else:
                    message = answer_problem(question, value) or ""
                if message:
                    problems.append(FileProblem(schedule.file, 1, f"{place}: {message}"))
    return problems


def _answer_problems(place: str, owner: Template | Workflow,
                     answers: dict[str, object]) -> list[str]:
    """What is wrong with a step's answers to the template or workflow it runs."""
    found = []
    for name, value in answers.items():
        question = owner.question(name)
        if question is None:
            message = f"{owner.name} has no question “{name}”."
        elif question.type == "password":
            # Only passed on from the workflow's own password question, never typed.
            message = "" if is_workflow_reference(value) else (
                f"“{name}” is a password, which is never written in a file; pass "
                f"one of the workflow's answers instead, as {{{{ workflow.name }}}}.")
        elif references_to_workflow(value):
            continue
        else:
            message = answer_problem(question, value) or ""
        if message:
            found.append(f"{place}: {message}")
    return found


def _nesting_problems(organization: Organization) -> list[FileProblem]:
    """Workflows that run workflows never run each other in a loop, nor nest too deep."""
    runs: dict[tuple[str, str], list[tuple[str, str]]] = {}
    files: dict[tuple[str, str], Workflow] = {}
    for project in organization.projects.values():
        for workflow in project.workflows.values():
            key = (project.slug, workflow.slug)
            files[key] = workflow
            runs[key] = [(found[0].slug, found[1].slug) for step in workflow.steps
                         if step.action == "workflow"
                         and (found := find_workflow(organization, project, step.target))]
    depth: dict[tuple[str, str], int] = {}
    total: dict[tuple[str, str], int] = {}
    problems: list[FileProblem] = []

    def runs_from(key: tuple[str, str]) -> int:
        """This run and every one its steps start, all the way down (no loops by now)."""
        if key not in total:
            total[key] = 1 + sum(runs_from(other) for other in runs[key])
        return total[key]

    def deepest(key: tuple[str, str], trail: list[tuple[str, str]]) -> int:
        if key in trail:
            loop = [files[item].name for item in [*trail[trail.index(key):], key]]
            raise ValueError(" → ".join(loop))
        if key not in depth:
            depth[key] = 1 + max((deepest(other, [*trail, key]) for other in runs[key]),
                                 default=0)
        return depth[key]

    for key, workflow in files.items():
        try:
            if deepest(key, []) > MAX_NESTING:
                problems.append(FileProblem(workflow.file, workflow.line,
                    f"Workflows run workflows more than {MAX_NESTING} deep from here."))
            elif runs_from(key) > MAX_RUNS_FROM_ONE:
                problems.append(FileProblem(workflow.file, workflow.line,
                    f"One run of this workflow would start {runs_from(key)} workflow runs, "
                    f"more than {MAX_RUNS_FROM_ONE}."))
        except ValueError as loop:
            problems.append(FileProblem(workflow.file, workflow.line,
                                        f"These workflows run each other in a loop: {loop}."))
            break
    return problems


def _step_problems(organization: Organization) -> list[FileProblem]:
    """Each step runs a template (or workflow) that exists, with only what it lets change."""
    problems = []
    for project in organization.projects.values():
        for workflow in project.workflows.values():
            for step in workflow.steps:
                if step.action == "workflow":
                    place = f"Step “{step.name}”"
                    child = find_workflow(organization, project, step.target)
                    if child is None:
                        problems.append(FileProblem(workflow.file, workflow.line,
                            f"{place} runs “{step.target}”, which is not a workflow here."))
                        continue
                    problems += [FileProblem(workflow.file, workflow.line, message)
                                 for message in _answer_problems(place, child[1], step.answers)]
                    continue
                if step.action != "run":
                    continue
                place   = f"Step “{step.name}”"
                found   = find_template(organization, project, step.target)
                if found is None:
                    problems.append(FileProblem(workflow.file, workflow.line,
                        f"{place} runs “{step.target}”, which is not a template here."))
                    continue
                _, template = found
                for name in step.values:
                    if name not in template.ask:
                        problems.append(FileProblem(workflow.file, workflow.line,
                            f"{place}: {template.name} does not let “{name}” be changed."))
                if step.preset and step.preset not in template.presets:
                    problems.append(FileProblem(workflow.file, workflow.line,
                        f"{place}: {template.name} has no preset “{step.preset}”."))
                problems += [FileProblem(workflow.file, workflow.line, message)
                             for message in _answer_problems(place, template, step.answers)]
    return problems + _nesting_problems(organization)


def _manager_problems(organization: Organization) -> list[FileProblem]:
    """The credential holding the 1Password token is a token kept in Antsible's own vault."""
    return [FileProblem(credential.file, credential.line, "The credential holding the 1Password "
                        "token should be a token kept in the vault.")
            for credential in organization.credentials.values()
            if credential.manages == "onepassword"
            and (credential.kind != "token" or credential.stored != "vault")]


def _kind_problems(organization: Organization) -> list[FileProblem]:
    """Each credential is of a built-in kind or one of the organization's credential types,
    and links only fields its kind has."""
    problems = []
    kinds = [*CREDENTIAL_KINDS, *organization.credential_types]
    for credential in organization.credentials.values():
        if credential.kind not in CREDENTIAL_KINDS and credential.type is None:
            problems.append(FileProblem(credential.file, credential.line,
                                        f"There is no credential type “{credential.kind}”."
                                        f"{_suggest(credential.kind, kinds)}"))
            continue
        problems += [FileProblem(credential.file, credential.line,
                                 f"A {credential.kind} credential has no field “{own}”.")
                     for own in credential.links
                     if own not in (*credential.needs, *credential.may_have)]
    return problems


def _credential_type_problems(organization: Organization) -> list[FileProblem]:
    """A credential type's templates can be read, and name only its own fields and files."""
    problems = []
    for kind in organization.credential_types.values():
        known = {"fields": {item.name for item in kind.fields}, "files": set(kind.files)}
        for part, templates in (("env", kind.env), ("vars", kind.vars), ("files", kind.files)):
            for name, text in templates.items():
                wrong = template_problem(text, known)
                if wrong:
                    problems.append(FileProblem(kind.file, 1, f"inject.{part}.{name}: {wrong}"))
    return problems


def _link_problems(organization: Organization) -> list[FileProblem]:
    """Each linked field names another credential that has that field and links none itself."""
    problems = []
    for credential in organization.credentials.values():
        for own, (name, field) in credential.links.items():
            other = organization.credentials.get(name)
            if other is None or other.name == credential.name:
                message = f"“{own}” links to “{name}”, which is not another credential here." \
                          f"{_suggest(name, list(organization.credentials))}"
            elif other.kind not in CREDENTIAL_KINDS and other.type is None:
                continue
            elif field not in (*other.needs, *other.may_have):
                message = f"The credential “{name}” has no field “{field}”."
            elif other.links:
                message = (f"“{name}” has linked fields itself; link to the credential they come "
                           f"from.")
            else:
                continue
            problems.append(FileProblem(credential.file, credential.line, message))
    return problems


# =============================================================================
# Core Logic
# =============================================================================

def _parts_of(inventory: Inventory) -> list[str]:
    """The inventories one is made from."""
    return inventory.parts


def _inventory_problems(organization: Organization) -> list[FileProblem]:
    """Inventories name inventories, credentials and projects that exist, and never go round in a
    circle; each template has exactly one way to its hosts."""
    problems = []
    inventories = organization.inventories
    names = list(inventories)
    for inventory in inventories.values():
        def problem(message: str, file: str = inventory.file) -> None:
            problems.append(FileProblem(file, 1, message))
        for other in inventory.parts:
            if other == inventory.slug:
                problem("An inventory cannot be made from itself.")
            elif other not in inventories:
                problem(f"There is no inventory “{other}” here.{_suggest(other, names)}")
        for name in inventory.credentials:
            if name not in organization.credentials:
                problem(f"There is no credential “{name}” here."
                        f"{_suggest(name, list(organization.credentials))}")
        for source in inventory.sources:
            if source.kind != "project":
                continue
            project = organization.projects.get(source.project)
            if project is None:
                problem(f"There is no project “{source.project}” here."
                        f"{_suggest(source.project, list(organization.projects))}")
            elif (source.repository or next(iter(project.repositories))) \
                    not in project.repositories:
                problem(f"Project {project.name} has no repository “{source.repository}”.")
        seen: set[str] = set()
        waiting = _parts_of(inventory)
        while waiting:
            name = waiting.pop()
            if name == inventory.slug:
                problem("These inventories are made from each other in a circle.")
                break
            if name in seen or name not in inventories:
                continue
            seen.add(name)
            waiting += _parts_of(inventories[name])
    for project in organization.projects.values():
        for template in project.templates.values():
            # Neither is allowed: the template then asks for inventories at launch.
            if template.inventory and template.inventories:
                problems.append(FileProblem(template.file, template.line,
                    "Give either “inventory” (a path) or “inventories” (named inventories), "
                    "not both."))
            for name in template.inventories:
                if name not in inventories:
                    problems.append(FileProblem(template.file, template.line,
                        f"There is no inventory “{name}” here.{_suggest(name, names)}"))
    return problems


def check_references(organization: Organization) -> list[FileProblem]:
    """Return a problem for every team or project an organization's files name but lack."""
    problems: list[FileProblem] = []
    for grant in organization.grants:
        found = [_team_problem(organization, grant.to, grant.file, grant.line),
                 *(_target_problem(organization, target, grant.file, grant.line)
                   for target in grant.targets)]
        problems += [problem for problem in found if problem is not None]

    problems += _template_problems(organization)
    problems += _inventory_problems(organization)
    problems += _kind_problems(organization)
    problems += _credential_type_problems(organization)
    problems += _link_problems(organization)
    problems += _manager_problems(organization)
    problems += _step_problems(organization)
    problems += _schedule_problems(organization)
    problems += [FileProblem(project.file, 1, f"“{name}” is not in the organization's library; "
                                              "add it on the Environments page, Collections, "
                                              "first.")
                 for project in organization.projects.values()
                 for name in project.collections if name not in organization.library]
    problems += [FileProblem(project.file, 1, f"There is no environment “{project.environment}” "
                                              f"in this organization's environments/ folder.")
                 for project in organization.projects.values()
                 if project.environment != DEFAULT_ENVIRONMENT
                 and project.environment not in organization.environments]
    problems += [FileProblem(environment.file, 1,
                             f"“{name}” is not in the organization's library; "
                             "add it on the Environments page, Collections, first.")
                 for environment in organization.environments.values()
                 for name in environment.collections if name not in organization.library]
    problems += [FileProblem(inventory.file, 1,
                             f"“{name}” is not in the organization's library; "
                             "add it on the Environments page, Collections, first.")
                 for inventory in organization.inventories.values()
                 for name in inventory.collections if name not in organization.library]
    names: dict[str, str] = {}
    for project in organization.projects.values():
        if project.name in names:
            problems.append(FileProblem(project.file, 1,
                f"Another project ({names[project.name]}) already has the name “{project.name}”."))
        names.setdefault(project.name, project.file)
        if project.owner is not None:
            found_problem = _team_problem(organization, project.owner, project.file, 1)
            if found_problem is not None:
                problems.append(found_problem)
    return problems
