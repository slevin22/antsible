"""Check that the names an organization's files use point at things that exist in it."""

# =============================================================================
# Imports
# =============================================================================

import difflib

from ansible_log_viewer.config.model import FileProblem, Organization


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
    project_name = name if kind == "project" else name.split("/", 1)[0]
    names = [project.name for project in organization.projects.values()]
    if project_name in names:
        return None
    return FileProblem(file, line, f"There is no project “{project_name}” in this organization."
                                   f"{_suggest(project_name, names)}")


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
