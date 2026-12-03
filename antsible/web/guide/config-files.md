# Config files

The config folder, `antsible.d/`, holds everything Antsible is set up with. Every file here can
be edited in the pages or by hand; a file with a problem never replaces the last good one, and
Configurations shows each problem on its line.

```
antsible.d/
  instance.yml                 name, default organization, retention
  preferences/<method>/<name>.yml   each person's panels and accents
  orgs/<org>/
    org.yml                    people, teams, grants, accent
    credentials.yml            credentials
    credentials.d/<name>.yml   credentials, one per file
    credential-types/<type>.yml  credential types
    library.yml                collections
    shared/                    pieces shared within the organization
    inventories/<name>/inventory.yml, hosts/
    projects/<project>/
      project.yml
      templates/<group>/<template>.yml  (or <template>.d/)
      workflows/<group>/<workflow>.yml  (or <workflow>.d/)
      schedules/<schedule>.yml
```

## Template

| Setting | Meaning |
|---|---|
| `name`, `description` | What it is called and does |
| `playbook` | The playbook's path in the repository |
| `repository` | Which repository, when the project has several |
| `inventories` / `inventory` | Named inventories, or an inventory's path |
| `limit`, `tags`, `skip_tags`, `check`, `diff`, `verbosity`, `forks`, `become` | Defaults for each run |
| `credentials` | Credentials it uses |
| `vars` | Extra variables |
| `ask` | What may be changed at launch: limit, tags, skip_tags, check, diff, verbosity, vars |
| `allow_vars` | Variables that may be set at launch, including `ansible_` ones |
| `survey` | Questions, by variable name |
| `presets` | Named answers and launch values |

## Workflow

`name`, `description`, `steps` (each with `run`, `sync` or `switch` and `cases`, then `after`,
`join`, `when`, and for `run` steps the launch values and `answers`), `survey`, `presets`,
`layout` and `notes`.

## Schedule

`name`, `description`, `run` or `workflow`, `every` or `cron`, `timezone`, `if_running`,
launch values, `answers` and `paused`.

## Project

`name`, `description`, `owner`, `repository` or `repositories` (each `git` and `branch`, or
`path`), `collections` and `retention`.

## Credential, credential type, inventory, library, organization, instance

See [Credentials and credential types](credentials.md), [Inventories](inventories.md),
[The library](library.md), [Organizations and people](organizations.md) and
[Settings and retention](settings.md). Each has an example: make one new in the pages and choose
**Start from an example**.

## How files are read

YAML is read safely: no anchors or aliases, no tags, no repeated keys, up to 256 KiB and 32
levels deep; `yes`, `no` and `on` stay text. (Ansible's own files in an inventory's `hosts/`
folder are read by Ansible, and may use anchors.)

## History

The config folder is a Git repository of its own. Every change made in the pages is committed at
once, as the person who made it, with only the files it touched; a change made by hand is
committed when Antsible notices it, as *Changed outside Antsible*. On Configurations, **History**
lists a file's versions (who, when, what, and its old name if it moved), shows the change
between any two, and **Restore…** opens the editor with an older version's text, to review and
save like any other change. Each version can be read only through its own file, so a file you
cannot see stays hidden in the history too. The history stays on the server; nothing is pushed
anywhere.
