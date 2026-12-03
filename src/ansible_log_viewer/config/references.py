"""Check that the names an organization's files use point at things that exist in it."""

# =============================================================================
# Imports
# =============================================================================

import difflib

from ansible_log_viewer.config.model import KEY_KINDS, FileProblem, Organization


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
    """Projects and keys must exist. Inventories and objects inside projects are checked once
    Antsible reads them."""
    kind, _, name = target.partition(":")
    if kind == "key":
        if name in organization.keys:
            return None
        return FileProblem(file, line, f"There is no key “{name}” in this organization."
                                       f"{_suggest(name, list(organization.keys))}")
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
    """A template must name one of its project's repositories, and keys that exist."""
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
                                     f"There is no key “{key}” in this organization."
                                     f"{_suggest(key, list(organization.keys))}")
                         for key in template.keys if key not in organization.keys]
    return problems


def _link_problems(organization: Organization) -> list[FileProblem]:
    """Each linked field names a key that exists, has that field, and is not itself linked."""
    problems = []
    for key in organization.keys.values():
        for own, (name, field) in key.links.items():
            other = organization.keys.get(name)
            if other is None or other.name == key.name:
                message = f"“{own}” links to “{name}”, which is not another key here." \
                          f"{_suggest(name, list(organization.keys))}"
            elif field not in (*KEY_KINDS[other.kind][0], *KEY_KINDS[other.kind][1]):
                message = f"The key “{name}” has no field “{field}”."
            elif other.links:
                message = f"“{name}” has linked fields itself; link to the key they come from."
            else:
                continue
            problems.append(FileProblem(key.file, key.line, message))
    return problems


# =============================================================================
# Core Logic
# =============================================================================

def check_references(organization: Organization) -> list[FileProblem]:
    """Return a problem for every team or project an organization's files name but lack."""
    problems: list[FileProblem] = []
    for grant in organization.grants:
        found = [_team_problem(organization, grant.to, grant.file, grant.line),
                 *(_target_problem(organization, target, grant.file, grant.line)
                   for target in grant.targets)]
        problems += [problem for problem in found if problem is not None]

    problems += _template_problems(organization)
    problems += _link_problems(organization)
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
