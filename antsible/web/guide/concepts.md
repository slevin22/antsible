# How Antsible fits together

![How the config files fit together](config-map.svg)

## Organizations

An **organization** is a separate corner of Antsible: its own people, projects, credentials,
inventories and runs. Nothing in one organization can see another. A person may belong to
several; the bar at the top left shows which one you are in, in the organization's own
**accent** color. See [Organizations and people](organizations.md).

## Projects, templates, workflows and schedules

- A **project** says where playbooks come from: one or more Git repositories, or folders on the
  server. See [Projects](projects.md).
- A **template** runs one playbook from a project on an inventory, with its credentials, its
  defaults, the questions it asks (a **survey**) and its **presets**. See
  [Templates and launching](templates.md).
- A **workflow** runs several templates in an order, with choices between them. See [Workflows](workflows.md).
- A **schedule** runs a template or workflow at set times. See [Schedules](schedules.md).

## Inventories, credentials, the library and artifacts

- An **inventory** says which hosts there are. See [Inventories](inventories.md).
- A **credential** is a secret runs use: an SSH key, a password, a token. Its secret lives in
  Antsible's vault, in 1Password, or on the server; the config only says where. See
  [Credentials and credential types](credentials.md).
- The **library** holds Ansible collections from Galaxy that projects may use. See [The library](library.md).
- **Artifacts** are files: those runs leave behind, and versioned files kept for runs. See [Artifacts](artifacts.md).

## Groups are folders

Templates and workflows are grouped by the folders they sit in, so the groups on the Launch page
are the folders under a project's `templates/` and `workflows/`. Drag an item to another group
to move its file; hold Ctrl or Alt as you drop to show it in a second group too (a link).

**New…, Group** makes the folder at once, with a `.keep` file in it (Antsible ignores it) so the
group stays while nothing is in it yet. An empty group offers **Remove this group**. Credentials,
inventories, the library and schedules are shown in folders that fold too, by type, kind,
namespace and project.

## Pieces

Anything with parts can be kept as one file or split into a `.d` folder: a template as
`deploy.d/template.yml` with `survey.d/` and `presets.d/`, a workflow with `steps.d/`. A piece
can be a link to a file in the organization's `shared/` folder, so one survey question or step
serves several templates and is changed in one place.

## Editable both ways

Every form in Antsible writes the config file it stands for. **Save** checks the change and
saves it, saying what stands in the way if anything does; **Review the change** shows what
would change in the file first. "Edit as text" opens the same file in the code editor, which checks it against
the whole config as you type. Anything made new offers **Start from an example**: a complete
file with every setting, each set or commented out with what it does (see
[Config file reference](config-reference.md)).
