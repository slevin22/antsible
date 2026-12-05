"""What a config change may reach, checked for the person making it.

Editing a file is not allowed to give its editor more than they hold already:
- a template may only use credentials and inventories its editor may use, and a workflow or schedule
  may only start templates and workflows its editor may run (SECURITY.md section 7);
- allowing a project more of its repository's ansible.cfg is for the organization's
  administrators;
- naming a file or folder on the server (a project's ``path:``, a credential ``stored`` in a file or
  an environment variable, a template's inventory given as an absolute path) is for instance
  administrators, since those can reach anything the server can read.

Only what a change touches is checked, so a file that already names something keeps working
for those who edit other parts of it.
"""

# =============================================================================
# Imports
# =============================================================================

from pathlib import PurePosixPath
from typing  import Any

from antsible.access            import WHOLE_ORGANIZATION, Thing
from antsible.auth.identity     import Identity
from antsible.config.model      import Organization, Project
from antsible.config.references import find_template, find_workflow


# =============================================================================
# Helpers
# =============================================================================

def _touched(file: str, changed: set[str]) -> bool:
    """Whether a change touches a thing kept in ``file`` (or in its ``.d`` folder)."""
    if file in changed:
        return True
    folder = str(PurePosixPath(file).parent)
    return folder.endswith(".d") and any(path.startswith(f"{folder}/") for path in changed)


def _problem(file: str, message: str) -> dict[str, Any]:
    return {"file": file, "line": 1, "message": message}


# =============================================================================
# Core Logic
# =============================================================================

def refusals(orgs: Any, person: Identity | None, before: Organization | None,
             after: Organization | None, changed: set[str]) -> list[dict[str, Any]]:
    """Problems for each thing a change would let its editor reach beyond their own rights."""
    if after is None or orgs.is_admin(person):
        return []
    found: list[dict[str, Any]] = []
    allows = lambda action, thing: orgs.allows(after, person, action, thing)  # noqa: E731
    old_projects = before.projects if before is not None else {}

    for project in after.projects.values():
        earlier: Project | None = old_projects.get(project.slug)
        if project.file in changed:
            earlier_allowed = set(earlier.cfg_allowed) if earlier is not None else set()
            added = [name for name in project.cfg_allowed if name not in earlier_allowed]
            if added and not allows("organization.admin", WHOLE_ORGANIZATION):
                found.append(_problem(project.file, f"Only the organization's administrators may "
                                      f"allow ansible.cfg settings ({', '.join(added)})."))
            for name, source in project.repositories.items():
                kept = earlier is not None and earlier.repositories.get(name) == source
                if "path" in source and not kept:
                    found.append(_problem(project.file, f"Only an instance administrator may "
                                          f"point a repository at a folder on the server "
                                          f"(“{name}”)."))
        for template in project.templates.values():
            if not _touched(template.file, changed):
                continue
            old = earlier.templates.get(template.slug) if earlier is not None else None
            for name in template.credentials:
                if (old is None or name not in old.credentials) and \
                        not allows("credential.use", Thing("credential", name)):
                    found.append(_problem(template.file, f"You may not use the credential "
                                          f"“{name}”, so you may not give it to a template."))
            for name in template.inventories:
                inventory = after.inventories.get(name)
                if inventory is not None and (old is None or name not in old.inventories) and \
                        not allows("inventory.use", Thing("inventory", inventory.name)):
                    found.append(_problem(template.file, f"You may not use the inventory "
                                          f"“{inventory.name}”."))
            if template.inventory.startswith("/") and (old is None
                                                       or old.inventory != template.inventory):
                found.append(_problem(template.file, "Only an instance administrator may name an "
                                      "inventory by a path on the server."))
        for workflow in project.workflows.values():
            if not _touched(workflow.file, changed):
                continue
            old_steps   = earlier.workflows[workflow.slug].steps \
                if earlier is not None and workflow.slug in earlier.workflows else ()
            # What each step ran before, by kind: turning "run: x" into "workflow: x" is new.
            old_targets = {(step.action, step.target) for step in old_steps}
            old_tokens  = {step.call.get("credential") for step in old_steps
                           if step.action == "webhook"}
            for step in workflow.steps:
                # A webhook sends its credential's token to the address the step gives, so
                # naming one is using it, as giving one to a template is.
                sent = step.call.get("credential") if step.action == "webhook" else None
                if sent and sent not in old_tokens and \
                        not allows("credential.use", Thing("credential", sent)):
                    found.append(_problem(workflow.file, f"You may not use the credential "
                                          f"“{sent}”, so a webhook you write may not send it."))
                if step.action not in ("run", "workflow") \
                        or (step.action, step.target) in old_targets:
                    continue
                if step.action == "workflow":
                    flow = find_workflow(after, project, step.target)
                    if flow is not None and not allows("workflow.launch", Thing(
                            "workflow", flow[1].name, project=flow[0].name)):
                        found.append(_problem(workflow.file, f"You may not run the workflow "
                                              f"“{flow[1].name}”, so a workflow you write may "
                                              f"not either."))
                    continue
                target = find_template(after, project, step.target)
                if target is not None and not allows("template.launch", Thing(
                        "template", target[1].name, project=target[0].name)):
                    found.append(_problem(workflow.file, f"You may not run “{target[1].name}”, "
                                          f"so a workflow you write may not either."))
        for schedule in project.schedules.values():
            if schedule.file not in changed:
                continue
            old_schedule = earlier.schedules.get(schedule.slug) if earlier is not None else None
            if old_schedule is not None and old_schedule.target == schedule.target \
                    and old_schedule.kind == schedule.kind:
                continue
            if schedule.kind == "workflow":
                flow = find_workflow(after, project, schedule.target)
                thing = Thing("workflow", flow[1].name, project=flow[0].name) if flow else None
                action = "workflow.launch"
            else:
                plain = find_template(after, project, schedule.target)
                thing = Thing("template", plain[1].name, project=plain[0].name) if plain else None
                action = "template.launch"
            if thing is not None and not allows(action, thing):
                found.append(_problem(schedule.file, f"You may not run “{thing.name}”, so a "
                                      f"schedule you write may not either."))

    old_credentials = before.credentials if before is not None else {}
    for credential in after.credentials.values():
        if credential.file not in changed or credential.stored in ("vault",) \
                or credential.stored.startswith("op://"):
            continue
        earlier_credential = old_credentials.get(credential.name)
        if earlier_credential is None or earlier_credential.stored != credential.stored:
            found.append(_problem(credential.file, f"Only an instance administrator may keep a "
                                  f"credential's secret in a file or variable on the server "
                                  f"(“{credential.name}”)."))
    return found
