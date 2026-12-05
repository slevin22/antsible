# Config file reference

Every kind of config file, and every setting each one takes: its type, whether it must be given,
the values it may have, its default, and what it does. For how the files fit together, see
[Config files](config-files.md).

Antsible comes with a complete example of every kind, each setting in it either set or commented
out with a word on what it does. They are copied into `examples/` beside `antsible.d/` when the
server first starts (in `/etc/antsible/examples/` on a server installed from a package), where
nothing reads them; and every editor of a config file offers **Start from the example**.

## How to read the tables

- **Type** is what YAML value the setting takes: *text*, *true/false*, a *whole number*, a
  *number* (whole or decimal), a *list*, a *mapping* (names, each with a value), or *any* (any
  plain value: text, numbers, true/false, and lists and mappings of them).
- **One or a list**: a single item may be written on its own (`on: all`) or as a list, one item a
  line.
- **Required** settings must be given; the others may be left out, and then have their default.
- A *name* is one line of up to 120 characters, without `/`. A *folder name* (or *file name*) is
  up to 63 lowercase letters, digits, dashes and underscores, starting with a letter or digit.
- `a.b` in a table means the setting `b` inside the mapping `a`.
- A setting a file does not take is refused, with the closest one it does take suggested.

Every file is read the same way: YAML without anchors, aliases or tags, no repeated settings, at
most 256 KiB and 32 levels deep; `yes`, `no` and `on` stay text.

## instance.yml

At the top of `antsible.d/`. Settings for the whole instance; with no `instance.yml`, the defaults.

| Setting | Type | Required | Values | Default | What it does |
|---|---|---|---|---|---|
| `name` | text | no | a name | Antsible | The name shown in the page bar. |
| `default_organization` | text | no | an organization's folder name | none | The organization a run belongs to when it names none (one started from the command line, say). It must exist. |
| `environments.ansible` | text | no | an ansible-core release as `2.N`, such as `"2.21"` | 2.21 | The release in the built-in `default` environment, for organizations without an `environments/default.yml`. |
| `environments.base` | text | no | a container image, such as `python:3.12-slim` | docker.io/library/python:3.12-slim | The image the built-in `default` environment starts from. |
| `galaxy_keyring` | text | no | a file on the server, starting with `/` | none | A GnuPG keyring of the keys Galaxy's collection signatures are checked against (see `require_signatures` in [library.yml](config-reference.md#library-yml)). |
| `retention.runs.days` | whole number | no | 0 to 36500 | forever | Runs older than this many days are removed, with what they left behind. 0 keeps them forever. |
| `retention.runs.keep` | whole number | no | 0 to 1000000 | all | Only the newest this many runs of each project are kept. 0 keeps them all. |
| `retention.activity.days` | whole number | no | 0, or 30 to 36500 | forever | How long the activity (audit) log is kept. Never less than 30 days, so it cannot be quietly emptied; 0 keeps it forever. |
| `integrations.onepassword` | true/false | no | | true | Whether this server offers 1Password at all. Each organization still connects its own account on its Credentials page; switched off, nothing kept there is read and runs that need it stop with a reason. Nothing is removed, so switching it on again restores everything. |
| `template_defaults.forks` | whole number | no | 1 to 500 | 5 | Forks for templates whose file leaves `forks` out. |
| `template_defaults.check` | true/false | no | | false | Check mode for templates that leave `check` out. |
| `template_defaults.diff` | true/false | no | | false | Diff for templates that leave `diff` out. |
| `template_defaults.verbosity` | whole number | no | 0 to 4 | 0 | Verbosity for templates that leave `verbosity` out. |
| `template_defaults.become` | true/false | no | | false | Become for templates that leave `become` out. |
| `template_defaults.strategy` | text | no | `linear`, `free`, `host_pinned` | Ansible's (linear) | Strategy for templates that leave `strategy` out. |
| `template_defaults.time_limit` | whole number | no | 1 to 10080 minutes | no limit | Time limit for templates that leave `time_limit` out. |

A template's own value always wins; `template_defaults` fills only what its file leaves out, and
Antsible's own default applies after that. Changing a default changes every template that follows
it as soon as the config reloads.

```yaml
name: Example Antsible
environments:
  ansible: "2.21"
retention:
  runs:
    days: 90
    keep: 1000
  activity:
    days: 365
integrations:
  onepassword: true
template_defaults:
  forks: 10
```

## org.yml

`orgs/<org>/org.yml`: an organization. The folder's name (a folder name) is the organization's
name in addresses. People are named as a sign-in method and a name: `pam:sam`, `ldap:sam`,
`ldap:@admins` (a directory group), `oidc:sam@example.com`, `local:pat`, `pam:*` (anyone that
method lets in), or `everyone`.

| Setting | Type | Required | Values | Default | What it does |
|---|---|---|---|---|---|
| `name` | text | yes | a name | — | The organization's name in the pages. |
| `description` | text | no | up to 2000 characters | none | What it looks after. |
| `members` | one or a list | no | people, as above | nobody | Who may sign in to it. |
| `teams` | mapping | no | a team name (letters, digits, `_ . -`) to one or a list of people | none | Names for sets of people, used as `team:<name>`. |
| `grants` | list | no | mappings with `to`, `can` and `on` | none | What each person, group or team may do. |
| `grants[].to` | text | yes | a person, `team:<name>` or `everyone` | — | Who the grant is for. |
| `grants[].can` | text | yes | `view`, `use`, `run`, `edit`, `admin` | — | The level; each includes those before it. |
| `grants[].on` | one or a list | yes | `all`; a kind: `projects`, `templates`, `workflows`, `schedules`, `inventories`, `credentials`; or one thing: `project:Name`, `template:Project/Template`, `workflow:Project/Workflow`, `schedule:Project/Schedule`, `inventory:name`, `credential:name` | — | What the grant covers. Projects, templates and credentials named must exist. |
| `accent` | text | no | a color such as `"#2f8f7a"` | the theme's | The organization's own color, on its pages in every color scheme. |
| `self_approval` | true/false | no | | false | Whether people may approve workflow runs they started themselves. Administrators always may. |
| `outbound.email` | one or a list | no | an address, or `"@domain"` for every address there | none | Where its emails (notifications, workflow email steps) may go besides people's own accounts. |
| `outbound.hosts` | one or a list | no | host names | none | Internal hosts its webhooks and survey option lists may call. Public hosts need no listing. |

```yaml
name: Example
members:
  - pam:sam
  - ldap:@web-admins
teams:
  web-ops:
    - pam:sam
grants:
  - to: team:web-ops
    can: run
    on:
      - projects
      - templates
```

## credentials.yml

`orgs/<org>/credentials.yml`: the organization's credentials. A credential says what kind of secret
it is and where the secret lives, never the secret itself.

| Setting | Type | Required | Values | Default | What it does |
|---|---|---|---|---|---|
| `credentials` | mapping | no | a credential name (letters, digits, `_ . -`) to a credential, as below | none | The credentials. |
| `onepassword.token` | text | yes, with `onepassword` | a credential's name | — | The credential holding the organization's 1Password service-account token: a `token` kept in the vault. |

Each credential, in `credentials.yml` or in a file of its own in `credentials.d/`:

| Setting | Type | Required | Values | Default | What it does |
|---|---|---|---|---|---|
| `kind` | text | yes | `ssh`, `password`, `become`, `vault`, `token`, or one of the organization's [credential types](config-reference.md#credential-types-type-yml) | — | What the secret is, and so which fields it has: ssh `private_key` (and `passphrase`, `username`), password `password` (and `username`), become, vault `password`, token `token`. |
| `description` | text | no | up to 2000 characters | none | What it opens. |
| `stored` | text | no | `vault`; `file:/path/on/the/server`; `env:NAME`; `op://Vault/Item/field` | vault | Where the secret lives: Antsible's vault (set on the Credentials page), a file the server may read, an environment variable of the server, or a 1Password item. |
| `links` | mapping | no | a field of this credential to another credential (`admin-password`, the same field of it) or `credential.field` | none | Fields always read from another credential, so that one change updates both. The other credential may not link fields itself. |

```yaml
credentials:
  deploy-ssh:
    kind: ssh
    description: Signs in to the web servers as deploy
  web-admin:
    kind: ssh
    links:
      username: admin-password
      passphrase: admin-password.password
```

## credentials.d/<name>.yml

`orgs/<org>/credentials.d/<name>.yml`: one credential per file, named by the file name (letters,
digits, `_ . -`). It takes the settings of one credential above (`kind`, `description`,
`stored`, `links`); a name may not be in both this folder and `credentials.yml`.

```yaml
kind: token
description: Signs the release webhook's requests
stored: vault
```

## credential-types/<type>.yml

`orgs/<org>/credential-types/<type>.yml`: a kind of credential of the organization's own. Its file
name (a file name, not one of the built-in kinds) is what credentials give as `kind`.

| Setting | Type | Required | Values | Default | What it does |
|---|---|---|---|---|---|
| `name` | text | yes | a name | — | Its name in the pages. |
| `description` | text | no | up to 2000 characters | none | What its credentials open. |
| `fields` | mapping | yes | a field name (lowercase letters, digits, `_`) to a field, as below | — | The fields its credentials hold. |
| `fields.<f>.label` | text | no | one line, up to 80 characters | the field's name | The field's name in the pages. |
| `fields.<f>.help` | text | no | up to 2000 characters | none | A word of help beside it. |
| `fields.<f>.secret` | true/false | no | | true | Kept in the vault and masked in logs. |
| `fields.<f>.multiline` | true/false | no | | false | Typed in a box of several lines, as a key is. |
| `fields.<f>.required` | true/false | no | | false | A credential of this type must have it. |
| `fields.<f>.choices` | list | no | lines of up to 200 characters | any value | The values it may take. |
| `fields.<f>.default` | text | no | up to 2000 characters | none | Its value when a credential gives none. |
| `inject.env` | mapping | no | an environment variable (capitals, digits, `_`) to a template | none | Environment variables a run gets. Ones Antsible and Ansible depend on (`PATH`, `HOME`, `ANSIBLE_*`, `PYTHON*`, `LD_*`, `SSL_CERT_FILE` and the like) are refused. |
| `inject.vars` | mapping | no | a variable name to a template | none | Extra variables a run gets. Ones made from secret fields are masked. |
| `inject.files` | mapping | no | a file name (lowercase letters, digits, `_`) to a template | none | Private files written for the run and removed when it ends; `files.<name>` is the path of one. |

Templates are text of up to 64 KiB, read in a sandbox, that may use only `fields.<name>` and
`files.<name>`.

```yaml
name: Example cloud
fields:
  token:
    label: API token
    required: true
inject:
  env:
    EXAMPLE_CLOUD_TOKEN: "{{ fields.token }}"
```

## library.yml

`orgs/<org>/library.yml`: the collections the organization installs from Galaxy, written by the
Environments page, Collections.

| Setting | Type | Required | Values | Default | What it does |
|---|---|---|---|---|---|
| `require_signatures` | true/false | no | | false | Refuse collection versions Galaxy has no signature for, checked against `galaxy_keyring` in [instance.yml](config-reference.md#instance-yml). |
| `collections` | mapping | no | a collection's full name (`namespace.name`) to its settings | none | The collections. |
| `collections.<c>.version` | text | yes | an exact version, such as `9.5.0` | — | The version installed. |
| `collections.<c>.source` | text | no | `galaxy` | galaxy | Where it comes from. |

```yaml
require_signatures: false
collections:
  community.general:
    version: 9.5.0
```

## environments/<name>.yml

`orgs/<org>/environments/<name>.yml`: an execution environment, what the runs of projects that
choose it have installed. Antsible builds it into a container image, again whenever it changes. A
file name (here the environment's name); `default.yml` replaces the built-in default.

| Setting | Type | Required | Values | Default | What it does |
|---|---|---|---|---|---|
| `name` | text | yes | a name | — | Its name in the pages. |
| `description` | text | no | up to 2000 characters | none | What it is for. |
| `ansible` | text | no | an ansible-core release as `2.N`, such as `"2.21"` | the instance's (2.21) | The ansible-core release. |
| `base` | text | no | a container image | the instance's | The image it starts from. Debian-based images can take system packages. |
| `collections` | one or a list | no | collections from the library | none | Collections installed in it, with their own Python needs. |
| `python` | mapping | no | a Python package to a version such as `1.35.0`, or `latest` | none | Python packages installed in it. |
| `system` | one or a list | no | system package names | none | System packages installed in it. |
| `keep_conflicts` | one or a list | no | Python package names | none | Conflicts between Python packages kept on purpose, so a build does not stop on them. |

```yaml
name: Web tools
ansible: "2.21"
collections:
  - community.general
python:
  requests: latest
system:
  - rsync
```

## inventories/<name>/inventory.yml

`orgs/<org>/inventories/<name>/inventory.yml`: an inventory. The folder name is how templates,
schedules and other inventories name it. `sources` lists where its hosts come from, in order; a
run gets each as an `--inventory`, which Ansible merges. Each source is read on its own (or all
together) for the Inventory page.

An inventory with one source may instead use the short forms, which are read as that one
source: none of `sources`, `source`, `from` and `combine` is a source named `Hosts` reading the
inventory's own `hosts/` folder; `source` one named `Project file`; `from` and `limit` one named
after the inventory it filters; `combine` one per inventory, each named after it. The form on
the Inventory page writes a short form whenever the sources are exactly one of these, and
`sources` otherwise. Give one of `sources`, `source`, `from` and `combine`, or none.

| Setting | Type | Required | Values | Default | What it does |
|---|---|---|---|---|---|
| `name` | text | yes | a name | — | Its name in the pages. |
| `description` | text | no | up to 2000 characters | none | What these hosts are. |
| `sources` | list | no | at least two entries, or one in a list | its own `hosts/` | Where its hosts come from, in order. Each entry has a `name` and one of `files`, `project`, `inventory` or `rules`. |
| `sources[].name` | text | yes | a name, different from the other sources' | — | The source's name in the pages and in a schedule's `source`. |
| `sources[].files` | text | one of four | a folder or file in the inventory's folder, such as `hosts` or `cloud/aws_ec2.yml` | — | Its own hosts: Ansible's inventory format, `group_vars/` and `host_vars/` beside them, or a dynamic source's settings. Never `inventory.yml`, nor outside the folder. |
| `sources[].project` | text | one of four | a project's folder name | — | A file in this project's repository, kept up to date by its sync. |
| `sources[].repository` | text | no | one of the project's repository names | its first | Which repository. |
| `sources[].path` | text | yes, with `project` | a path in the repository | — | The inventory file. |
| `sources[].inventory` | text | one of four | another inventory's folder name | — | That inventory's hosts... |
| `sources[].limit` | text | no | a host pattern, such as `"web:&prod"` | all its hosts | ...just those that match. |
| `sources[].rules` | text | one of four | a YAML file in the inventory's folder, such as `rules.yml` | — | Groups and variables worked out from the hosts of the sources before it: a config for Ansible's `constructed` plugin, held to an [allowlist](inventories.md#rules-as-text). Never the first source. |
| `source.project` | text | yes, with `source` | a project's folder name | — | Short form: hosts from a file in this project's repository. |
| `source.repository` | text | no | one of the project's repository names | its first | Which repository. |
| `source.path` | text | yes, with `source` | a path in the repository | — | The inventory file. |
| `from` | text | with `limit` | an inventory's folder name | — | Short form: filter another inventory... |
| `limit` | text | with `from` | a host pattern, such as `"web:&prod"` | — | ...to the hosts that match. |
| `combine` | list | no | at least two inventories' folder names | — | Short form: several inventories read as one. |
| `credentials` | one or a list | no | credential names | none | Credentials a dynamic source needs (a cloud's token), given to whatever reads the inventory. |
| `collections` | list | no | collection names in the library | none | Collections a dynamic source's plugin comes from (`community.proxmox`, say), given to whatever reads the inventory. |
| `cache_minutes` | number | no | 0 to 525600 | read only when asked | Runs use the hosts as last read; older than this many minutes, they read them first. 0 reads before every run. |

```yaml
name: Several sources
sources:
  - name: Racks
    files: racks
  - name: Site project
    project: site
    path: inventories/production.yml
  - name: Production web
    inventory: datacenter
    limit: "web:&prod"
```

```yaml
name: Everything
combine:
  - datacenter
  - from-project
```

## inventories/<name>/hosts/

Ansible's own inventory folder, read by Ansible (Antsible checks only that each file is YAML, and
there it allows anchors; so are the folders other `files` sources name): `hosts.yml` (hosts and groups in Ansible's YAML inventory format),
`group_vars/<group>.yml`, `host_vars/<host>.yml`, and dynamic sources, such as `aws_ec2.yml`, an
inventory plugin's settings. The Hosts tab edits `hosts.yml` and the variables with a form.

```yaml
all:
  children:
    web:
      hosts:
        web01:
          ansible_host: 192.0.2.11
```

## schedules/<name>.yml (organization)

`orgs/<org>/schedules/<name>.yml`: a schedule that reads an inventory, so its hosts are up to date
for the pages and survey options. It takes the settings of a [project's schedule](config-reference.md#schedules-name-yml-project)
with `read` in place of `run` or `workflow`, and no launch values or answers.

| Setting | Type | Required | Values | Default | What it does |
|---|---|---|---|---|---|
| `read` | text | yes | an inventory's folder name | — | The inventory to read. |
| `source` | text | no | one of the inventory's sources' names | all of them | Read just this source. |

```yaml
name: Read the datacenter
read: datacenter
every: hour at :15
```

## project.yml

`orgs/<org>/projects/<project>/project.yml`: a project, where playbooks come from. The folder name
is how other files name it. It has `repository` (one) or `repositories` (several, by name), not
both.

| Setting | Type | Required | Values | Default | What it does |
|---|---|---|---|---|---|
| `name` | text | yes | a name, unique in the organization | — | Its name in the pages and in grants. |
| `description` | text | no | up to 2000 characters | none | What it holds. |
| `owner` | text | no | `team:<name>`, or a person | none | Who looks after it. |
| `repository` | mapping | one of the two | a repository, as below | — | Its one repository, called `main`. |
| `repositories` | mapping | one of the two | a short name (lowercase letters, digits, dashes) to a repository | — | Several repositories; templates say which with `repository`. |
| `repository.git` | text | `git` or `path` | an address starting `https://`, `ssh://` or `git@` | — | A Git repository. |
| `repository.branch` | text | no | a branch name | the repository's default | The branch checked out (Git only). |
| `repository.path` | text | `git` or `path` | a folder on the server, starting with `/` | — | A folder on the server instead of Git. |
| `repository.layout.playbooks` | one or a list | no | folders in the repository | the top, and `playbooks/` | Where its playbooks are. |
| `repository.layout.roles` | one or a list | no | folders in the repository | `roles/` | Where its roles are. |
| `repository.layout.collections` | one or a list | no | folders in the repository | `collections/` | Where its collections are. |
| `collections` | one or a list | no | collections from the library | none | The library's collections its runs get. |
| `retention.days` | whole number | no | 0 to 36500 | the instance's | Its runs older than this are removed; 0 keeps them forever. |
| `retention.keep` | whole number | no | 0 to 1000000 | the instance's | Only its newest this many runs are kept; 0 keeps them all. |
| `ansible_cfg.allow` | one or a list | no | settings as `section.key`, such as `defaults.log_path` | none | Settings of the repository's `ansible.cfg` allowed beyond the reviewed list. Only administrators may add to it. |
| `environment` | text | no | an environment's file name | default | The organization's environment its runs use. |

```yaml
name: Website
owner: team:web-ops
repository:
  git: https://git.example.com/web/site.git
  branch: main
collections:
  - community.general
environment: web-tools
```

## templates/<name>.yml

`orgs/<org>/projects/<project>/templates/<name>.yml`: a launch template. The file name is how
workflows and schedules name it; folders under `templates/` are its groups. It has `inventory` or
`inventories`, not both.

`check`, `diff`, `verbosity`, `forks`, `strategy`, `time_limit` and `become`, left out, follow the
server's `template_defaults` in [instance.yml](config-reference.md#instance-yml) when it sets them;
the defaults below are Antsible's own, used after that.

| Setting | Type | Required | Values | Default | What it does |
|---|---|---|---|---|---|
| `name` | text | yes | a name | — | Its name in the pages. |
| `description` | text | no | up to 2000 characters | none | What it does. |
| `playbook` | text | yes | a playbook's path in the repository, ending `.yml` or `.yaml` | — | What it runs. |
| `repository` | text | when the project has several | one of the project's repository names | the only one | Which repository the playbook is in. |
| `inventory` | text | one of the two | a path in the repository, or on the server starting with `/` | — | An inventory file. |
| `inventories` | one or a list | one of the two | inventories' folder names | — | Named inventories of the organization, combined. |
| `limit` | text | no | hosts or groups separated by commas; may hold `{{ survey.name }}` | every host | The hosts it runs on. |
| `require_limit` | true or false | no | `true` or `false` | `false` | Every run needs a limit: a launch with none (by hand, Run again, a schedule, a webhook or a workflow step) is refused, so nothing runs on every host by slip. Needs a `limit:` or `ask: [limit]`. |
| `tags` | one or a list | no | tags (letters, digits, `_ . : -`) | all | Run only tasks with these tags. |
| `skip_tags` | one or a list | no | tags | none | Skip tasks with these tags. |
| `check` | true/false | no | | false | Say what would change, and change nothing. |
| `diff` | true/false | no | | false | Show the changes made to files. |
| `verbosity` | whole number | no | 0 to 4 | 0 | Like `-v` to `-vvvv`. |
| `forks` | whole number | no | 1 to 500 | 5 | Hosts worked on at once. |
| `strategy` | text | no | `linear`, `free` or `host_pinned` | Ansible's | How plays go through their hosts: `free` lets each host go at its own pace. A play that names its own strategy keeps it. |
| `time_limit` | whole number, or `none` | no | 1 to 10080 (minutes), or `none` | the server's default, else none | Stop a run that takes longer, and unload its credentials. `none`: no limit, even when the server sets a default one. |
| `become` | true/false | no | | false | Run tasks with sudo or the like. |
| `credentials` | one or a list | no | credential names | none | The credentials a run gets. |
| `vars` | mapping | no | a variable name to any value | none | Extra variables. |
| `ask` | one or a list | no | `limit`, `tags`, `skip_tags`, `check`, `diff`, `verbosity`, `vars`, `inventories`, `credentials` | none | What people may change at launch (inventories and credentials are chosen from the organization's, among those the person launching may use; named inventories chosen replace an `inventory` file); presets, schedules and workflow steps may set only these. A template that names no `inventory` or `inventories` asks for `inventories` whether listed or not, and a launch must choose at least one. |
| `allow_vars` | one or a list | no | variable names | none | With `vars` in `ask`: `ansible_` variables that may be set at launch, which are otherwise refused. |
| `notify.when` | text | no | `failure`, `fixed`, `always` | failure | When people hear how a run went. `fixed`: works again after failing. |
| `notify.to` | one or a list | yes, with `notify` | people, `team:<name>`, or email addresses (see `outbound` in [org.yml](config-reference.md#org-yml)) | — | Who hears. |
| `webhook.provider` | text | yes, with `webhook` | `github`, `gitlab`, `gitea`, `forgejo`, `plain` | — | Launch by webhook, from this sender. The address and its secret are made on the Launch page. |
| `webhook.branch` | text | no | a branch; `*` matches any part | any | For a push, the branch it must be about. |
| `group` | | | | | No longer used: groups are folders. A file with it is refused. |
| `survey` | mapping | no | a variable name to a [question](config-reference.md#survey-questions) | none | Questions asked at launch, at most 50. Each answer becomes that variable. |
| `presets` | mapping | no | a preset name (lowercase letters, digits, dashes) to a [preset](config-reference.md#presets) | none | Named sets of answers and launch values. |

```yaml
name: Deploy web
playbook: playbooks/deploy.yml
inventory: inventories/production.yml
credentials:
  - deploy-ssh
ask:
  - limit
  - check
```

A template may also be a folder, `templates/<name>.d/`, holding `template.yml` with the settings
above, `survey.d/` (one question per file, named by the file) and `presets.d/` (one preset per
file). A leading number orders the pieces: `10-ticket.yml` is the question `ticket`. A piece may be
a link to a file in the organization's `shared/` folder, so that many templates ask one question.

### Survey questions

| Setting | Type | Required | Values | Default | What it does |
|---|---|---|---|---|---|
| `label` | text | no | one line, up to 120 characters | the variable's name | The question as the form shows it. |
| `help` | text | no | up to 2000 characters | none | A word of help beside it. |
| `type` | text | yes | `text`, `long text`, `password`, `list`, `choice`, `multiple choice`, `whole number`, `decimal`, `yes or no` | — | What it asks for. A password is never stored with the run and is masked in the log. |
| `default` | any | no | a valid answer; never for a password; `true` or `false` for yes or no | none (yes or no: `false`) | The answer when none is given. |
| `required` | true/false | no | | false | It must be answered. Not for yes or no, which always has an answer. |
| `required_when` | mapping | no | another question's name to an answer | none | It must be answered when that question has that answer (or, for a list, includes it). |
| `min` | number | no | | none | Text: shortest length. List and multiple choice: fewest items. Numbers: smallest value. |
| `max` | number | no | | none | The same, largest. |
| `pattern` | text | no | a regular expression, up to 200 characters (text and list only) | none | The whole answer (each item of a list) must match it. |
| `options` | list or mapping | for choices | a list of options, each one line; or a [source](config-reference.md#option-sources) | — | What a choice offers. |

Answers are at most 1000 characters (long text 20000), a list at most 200 items; a password is at
least 4 characters.

### Option sources

A choice's options may be worked out at launch: `options` is then a mapping with one of
`inventory`, `git`, `file`, `url` or `command`. `{{ answers.name }}` fills in an earlier answer in
`of`, `matching`, `url` and `args`.

| Setting | Type | Required | Values | Default | What it does |
|---|---|---|---|---|---|
| `inventory` | text | yes, for this source | `hosts`, `groups` | — | Hosts or groups of the template's inventory. |
| `of` | text | no | a group | all | Only those in this group. |
| `matching` | text | no | a pattern, `*` matching anything | all | Only names that match. |
| `git` | text | yes, for this source | `branches`, `tags` | — | The repository's branches or tags. |
| `repository` | text | no | one of the project's repository names | the template's | Which repository (git and file sources). |
| `newest_first` | true/false | no | | true | Newest first. |
| `limit` | whole number | no | 1 to 500 | 500 | At most this many. |
| `file` | text | yes, for this source | a path in the repository | — | A YAML or JSON file holding a list. |
| `key` | text | no | names separated by dots, such as `sites.names` | the top | Where the list is in the file (or in what a web address or script gives). |
| `url` | text | yes, for this source | an `https://` address; answers may fill in its path and query, never its host | — | A web address giving JSON, or one option per line. Internal hosts only as `outbound` allows. |
| `token` | text | no | one of the template's token credentials | none | Sent to the address as the bearer. |
| `command` | text | yes, for this source | a script's path in the repository | — | What the script prints (JSON, or one option per line), run in the project's environment with a 15-second limit and none of the template's secrets. |
| `args` | one or a list | no | one-line arguments | none | The script's arguments. |

```yaml
survey:
  environment:
    label: Which environment?
    type: choice
    options:
      - staging
      - production
    required: true
  release:
    type: choice
    options:
      git: tags
      limit: 20
```

### Presets

| Setting | Type | Required | Values | Default | What it does |
|---|---|---|---|---|---|
| `label` | text | yes | one line, up to 120 characters | — | The name on its button. |
| `answers` | mapping | no | a question's name to an answer; never a password | none | Survey answers. |
| `limit` | text | no | hosts or groups, separated by commas | the template's | As in the template. |
| `tags` | list | no | tags | the template's | As in the template. |
| `skip_tags` | list | no | tags | the template's | As in the template. |
| `check` | true/false | no | | the template's | As in the template. |
| `diff` | true/false | no | | the template's | As in the template. |
| `verbosity` | whole number | no | 0 to 4 | the template's | As in the template. |
| `vars` | mapping | no | a variable name to any value | none | Extra variables. |

A preset may set only what the template's `ask` allows, `inventories` and `credentials`
included (lists of folder and credential names).

```yaml
presets:
  staging-check:
    label: Staging, check only
    answers:
      environment: staging
    check: true
```

## workflows/<name>.yml

`orgs/<org>/projects/<project>/workflows/<name>.yml`: a workflow, named steps that wait for each
other. The file name is how schedules name it; folders under `workflows/` are its groups.

| Setting | Type | Required | Values | Default | What it does |
|---|---|---|---|---|---|
| `name` | text | yes | a name | — | Its name in the pages. |
| `description` | text | no | up to 2000 characters | none | What it does. |
| `steps` | mapping | yes | a step name (lowercase letters, digits, `_ -`) to a [step](config-reference.md#steps) | — | Its steps, 1 to 100. |
| `survey` | mapping | no | as a template's, with options written out | none | Questions asked when it is launched, passed to steps as `{{ workflow.name }}`. |
| `require_limit` | true or false | no | `true` or `false` | `false` | Every step that runs a template needs a limit (its own `limit:`, or the template's): a step with none is stopped with a message. |
| `presets` | mapping | no | as a template's, answers only | none | Named sets of answers. |
| `layout` | mapping | no | a step's name to x and y, a list of two whole numbers | laid out by the builder | Where the builder draws each step. Only how it looks. |
| `notes.<n>.text` | text | yes, for a note | up to 2000 characters | — | A note drawn beside the steps. |
| `notes.<n>.at` | list | no | two whole numbers, x and y | laid out by the builder | Where the note is drawn. |
| `notify` | mapping | no | as a template's | none | Who hears how its runs went. |
| `webhook` | mapping | no | as a template's | none | Launch by webhook. |
| `group` | | | | | No longer used: groups are folders. A file with it is refused. |

A workflow may also be a folder, `workflows/<name>.d/`, holding `workflow.yml` with `steps.d/` (one
step per file), `survey.d/` and `presets.d/`.

### Steps

Each step does one of: `run`, `workflow`, `sync`, `switch`, `approve`, `email` or `webhook`.

| Setting | Type | Required | Values | Default | What it does |
|---|---|---|---|---|---|
| `run` | text | one action | a template's file name or name in this project, or `project/template` | — | Runs a template. |
| `workflow` | text | one action | a workflow's file name or name in this project, or `project/workflow` | — | Runs another workflow as one step, which ends as its run ends; takes `answers` to its survey, no launch values. At most five deep, never in a loop. |
| `sync` | text | one action | `project` | — | Syncs the workflow's project. |
| `switch` | text | one action | an expression, up to 500 characters, such as `"{{ workflow.size }}"` | — | Chooses a branch by value. |
| `cases` | list | with `switch` | values (letters, digits, `_ . : -`); not `default` | — | The values the steps after it may wait for; `default` (any other value) and `finished` always exist. |
| `approve` | one or a list | one action | people, `team:<name>` | — | Waits for one of them to approve the run. A denial fails the step. |
| `message` | text | no (approvals) | up to 1000 characters | none | What the approvers are asked. |
| `wait` | whole number | no (approvals) | 1 to 43200 (minutes) | forever | How long it waits for an answer. |
| `when_late` | text | no (approvals) | `deny`, `wait` | deny | What it does when nobody answers in time. |
| `email.to` | one or a list | yes, for email | people, `team:<name>`, or email addresses the organization allows | — | Sends an email. |
| `email.subject` | text | yes, for email | up to 200 characters | — | Its subject. May hold `{{ workflow.name }}` and `{{ steps.name.state }}`. |
| `email.text` | text | no | up to 20000 characters | none | Its text, likewise. |
| `webhook.url` | text | yes, for a webhook | an `http(s)://` address; `{{ }}` may fill in its path and query, never its host | — | Sends a request through Antsible's checked fetcher. |
| `webhook.method` | text | no | `POST`, `PUT`, `PATCH`, `GET` | POST | The request's method. |
| `webhook.body` | any | no | sent as JSON; text may hold `{{ }}` | none | The request's body. |
| `webhook.credential` | text | no | a token credential's name | none | Sent as the bearer authorization. |
| `after` | text, list or mapping | no | a step; a list of steps; or steps each mapped to `succeeded`, `failed`, `finished` (or a switch's case) | starts at once | What the step waits for. A step or list waits for success. |
| `join` | text | no | `all`, `any` | all | With several steps in `after`: wait for every one, or the first. |
| `when` | text | no | an expression, up to 500 characters | always | The step is skipped when this is false. It sees the workflow's answers and the steps' states. |
| `preset` | text | no (run steps) | one of the template's presets | none | Its values and answers first; the step's own go over them. |
| `limit`, `tags`, `skip_tags`, `check`, `diff`, `verbosity`, `vars` | as in a template | no (run steps) | each only if the template's `ask` allows it; may hold `{{ workflow.name }}` | the template's | Launch values. |
| `answers` | mapping | no (run steps) | a question's name to an answer, or `"{{ workflow.name }}"` | the template's defaults | The template's survey answers. A password only as a workflow answer passed on whole. |

```yaml
steps:
  check:
    run: deploy-web
    check: true
  go-ahead:
    approve:
      - team:release-leads
    wait: 120
    after: check
  deploy:
    run: deploy-web
    after: go-ahead
```

## schedules/<name>.yml (project)

`orgs/<org>/projects/<project>/schedules/<name>.yml`: runs a template or workflow at set times.
Folders under `schedules/` are its groups.

| Setting | Type | Required | Values | Default | What it does |
|---|---|---|---|---|---|
| `name` | text | yes | a name | — | Its name in the pages. |
| `description` | text | no | up to 2000 characters | none | What it does. |
| `run` | text | one of the three | a template in this project, or `project/template` | — | The template it runs. |
| `workflow` | text | one of the three | a workflow in this project, or `project/workflow` | — | The workflow it runs (answers only, no launch values). |
| `read` | text | one of the three | an inventory's folder name | — | Only in the organization's own `schedules/`: see [above](config-reference.md#schedules-name-yml-organization). |
| `every` | text | `every` or `cron` | a rule: `day at 02:00`, `weekday at 02:00`, `weekend at 10:00`, `monday and thursday at 18:30`, `first monday of the month at 09:00` (first to fourth, or last), `day 15 of the month at 06:00`, `hour at :15`, `15 minutes`, `2 hours`; `at` takes several times: `day at 08:00 and 20:00` | — | When it runs. |
| `cron` | text | `every` or `cron` | five fields (minute hour day month weekday), each `*`, a number, `a-b`, `a,b` or a step `*/n` | — | When it runs, as cron says it. |
| `timezone` | text | no | a timezone such as `Europe/London` | UTC | The timezone its times are in. |
| `if_running` | text | no | `skip`, `queue`, `run anyway` | skip | What to do when its last run is still going. |
| `limit`, `tags`, `skip_tags`, `check`, `diff`, `verbosity`, `vars` | as in a template | no | each only if the template's `ask` allows it | the template's | Launch values. |
| `answers` | mapping | no | a question's name to an answer; never a password | the defaults | Survey answers. |
| `paused` | true/false | no | | false | Kept, but does not run. |

```yaml
name: Nightly check
run: deploy-web
every: weekday at 02:00
timezone: Europe/London
check: true
```

## preferences/<method>/<name>.yml

`antsible.d/preferences/<method>/<name>.yml`: one person's preferences, written by the pages as
they change things; they may edit it too. Anything else in it is left as it is.

| Setting | Type | Required | Values | Default | What it does |
|---|---|---|---|---|---|
| `accents` | mapping | no | an organization's folder name to a color such as `"#8a4fd6"`, or `scheme` | the organization's | This person's accent for each organization. |
| `options.nav` | text | no | `side`, `top` | a slim side bar | The page bar. |
| `options.vim_keys` | true/false | no | | false | The code editor opens with Vim's keys. |
| `options.show_diff` | true/false | no | | false | Reviews open with the file change shown. |
| `options.own_accents` | list | no | up to 12 colors | none | Colors added to the accent row. |
| `options.host_columns` | list | no | up to 8 variable names | none | Variables the host tables show as columns. |
| `options.run_columns` | list | no | `launched_by`, `template`, `inventory`, `hosts` | none | The Runs page's extra columns. |
| `options.tables` | mapping | no | a table's name to a list of up to 60 column names | each table's own | Each table's chosen columns. |
| `options.subscriptions` | list | no | up to 100 mappings of `thing` (`template:<project>/<template>` or `workflow:<project>/<workflow>`) and `when` (`failure`, `fixed`, `always`; default failure) | none | Templates and workflows this person hears about by email. |
| `panels` | mapping | no | by page | the page's own | Panel sizes and order, written by the pages. |

## settings.json

The server's own settings, beside `antsible.d/` (`/etc/antsible/settings.json` on a server
installed from a package). Unlike the files above it is JSON, kept private to the server, and
written by the **Server settings** page, which checks every change; edit it by hand only with the
server stopped. Secrets (`bind_password`, `client_secret`, `password`) are stored here and never
sent to the pages. Each section is a mapping:

| Setting | Type | Values | Default | What it does |
|---|---|---|---|---|
| `display.view` | text | `log`, `latest` | log | What a run's page first shows. |
| `display.follow` | true/false | | true | Follow new lines of a running log. |
| `display.show_skipped` | true/false | | false | Show skipped tasks. |
| `display.refresh_ms` | whole number | 250 to 60000 | 800 | How often a running run's page refreshes, in milliseconds. |
| `access.require_sign_in` | true/false | | true | Off means anyone who can reach the page can read runs. |
| `access.session_hours` | whole number | 1 to 720 | 8 | How long a sign-in lasts. |
| `access.idle_minutes` | whole number | 0 to 10080 | 120 | Signed out after no use for this long; 0 for no limit. |
| `access.allow` | list | rules such as `pam:sam`, `ldap:@admins`, `oidc:*` | none | Who may sign in and view. |
| `access.admins` | list | rules as above; `*` is refused | `local:admin` | Administrators: who may also change these settings and accounts. |
| `https.public_url` | text | such as `https://antsible.example.com` | none | The address as typed in a browser. Needed for OpenID Connect. |
| `https.certificate` | text | a PEM file on the server | none | The certificate. Empty: a self-signed one Antsible makes. |
| `https.key` | text | a PEM file on the server | none | The certificate's key. |
| `https.self_signed` | true/false | | true | Serve HTTPS with a self-signed certificate when none is set. Off only behind a proxy that terminates HTTPS. |
| `https.trusted_proxies` | list | IP addresses | none | Proxies that may say a request arrived over HTTPS. |
| `pam.enabled` | true/false | | false | Sign-in with the server's own accounts. |
| `pam.service` | text | a file name in `/etc/pam.d` | login | The PAM service. |
| `ldap.enabled` | true/false | | false | Sign-in with a directory. |
| `ldap.url` | text | `ldaps://host`, or `ldap://host` with StartTLS | none | The directory server. |
| `ldap.start_tls` | true/false | | false | Use StartTLS (`ldap://` addresses). |
| `ldap.ca_file` | text | a file on the server | none | Only for a private certificate authority. |
| `ldap.bind_dn` | text | a DN | none | The search account; empty searches anonymously. |
| `ldap.bind_password` | secret | | none | The search account's password. |
| `ldap.user_base` | text | a DN | none | Where accounts are found. |
| `ldap.user_filter` | text | a filter with `{username}` | `(uid={username})` | How an account is found. |
| `ldap.username_attribute` | text | | uid | The attribute that is the username. |
| `ldap.group_base` | text | a DN | none | Groups under here can be named by their CN in rules. |
| `ldap.group_filter` | text | such as `(member={dn})` | none | Only when accounts have no `memberOf`. |
| `ldap.group_name_attribute` | text | | cn | The attribute that names a group in rules. |
| `local.enabled` | true/false | | true | Accounts Antsible keeps itself (passwords hashed). |
| `smtp.enabled` | true/false | | false | Sending email: password resets and notifications. |
| `smtp.host` | text | such as `smtp.example.com` | none | The email server. |
| `smtp.port` | whole number | 1 to 65535 | 587 | Its port. |
| `smtp.security` | text | `starttls`, `tls`, `none` (only to this machine) | starttls | How the connection is encrypted. |
| `smtp.username` | text | | none | Empty sends without signing in. |
| `smtp.password` | secret | | none | Its password. |
| `smtp.sender` | text | such as `Antsible <antsible@example.com>` | none | The From address. |
| `oidc.enabled` | true/false | | false | Single sign-on with OpenID Connect. |
| `oidc.label` | text | | Sign in with SSO | The sign-in button's text. |
| `oidc.issuer` | text | | none | The provider, exactly as its discovery page shows it. |
| `oidc.client_id` | text | | none | Antsible's client ID there. |
| `oidc.client_secret` | secret | | none | Its client secret. |
| `oidc.scopes` | text | | openid profile email | The scopes asked for. |
| `oidc.username_claim` | text | | preferred_username | The claim that is the username. |
| `oidc.groups_claim` | text | | groups | The claim that lists groups. |
| `oidc.ca_file` | text | a file on the server | none | Only for a private certificate authority. |
