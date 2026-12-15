# The API

Everything the pages do goes through Antsible's API, so a script can do it too: list and launch
templates and workflows, follow and cancel runs, answer approvals, read inventories, change
config files, upload artifacts, and more. Changing server settings and accounts stays in the
pages.

## Signing your requests

Make a token in **Profile, API tokens** ([Signing in and accounts](accounts.md#api-tokens) says
what a token may do). Send it with every request:

```bash
export ANTSIBLE=https://antsible.example.com
export TOKEN=ant_…   # shown once, when you make it
curl -H "Authorization: Bearer $TOKEN" "$ANTSIBLE/api/orgs"
```

- Reads are `GET` with values in the query (`?org=web`); changes are `POST` with a JSON body.
- `org` is an organization's folder name, as in `orgs/web/`. Projects, templates, workflows,
  inventories and the rest are named by their folder or file names (their *slugs*), such as
  `site` and `deploy-web`; `GET /api/templates?org=web` lists them.
- A token acts as its person, capped by the token: what you cannot see answers *404, there is
  nothing here, or it is not yours to see*, exactly as if it did not exist.
- Refusals are `application/problem+json`: `{"title", "detail", "code", "status", "error"}`.
  `code` is fixed per kind (`not-found`, `invalid-request`, `conflict`…); `detail` is safe
  to show.
- With a token, a few things are for people only: making tokens, signing in, changing
  passwords, making webhook secrets, and server settings. Setting or removing a credential's secret
  (`/api/credentials/set`, `/api/credentials/remove`) needs a token made at edit level or above.

## Examples

### What can I launch?

```bash
curl -s -H "Authorization: Bearer $TOKEN" "$ANTSIBLE/api/templates?org=web" \
  | jq -r '.[] | select(.can_launch) | "\(.project)/\(.slug)  \(.name)"'
```

Each template says what it asks at launch (`ask`), its `defaults`, its `survey` and `presets`.

### Launch a template

```bash
curl -s -X POST -H "Authorization: Bearer $TOKEN" -H "Content-Type: application/json" \
  "$ANTSIBLE/api/launch" -d '{
    "org": "web", "project": "site", "template": "deploy-web",
    "values":  { "limit": "web1,web2", "check": true },
    "answers": { "release": "v2.4" },
    "preset":  ""
  }'
# → 202 {"run": "20261203-101500-site-1a2b3c"}
```

`values` holds only what the template lets change (its `ask`); leave one out to take the
template's default. Its `vars` may be a mapping or YAML text, as the Launch page sends it; text
that cannot be read is refused with the line at fault. `answers` answer its survey, passwords included (they are never kept).
`POST /api/launch/preview` with the same body says which hosts it would reach, without running.

### Follow a run, then read its log

```bash
RUN=20261203-101500-site-1a2b3c
curl -s -H "Authorization: Bearer $TOKEN" "$ANTSIBLE/api/runs?org=web" \
  | jq ".[] | select(.id == \"$RUN\") | {outcome, trouble}"
curl -s -H "Authorization: Bearer $TOKEN" "$ANTSIBLE/api/runs/$RUN/log" > run.log
```

`outcome` is `running` until it ends (`finished`, `failed`, `cancelled`, `timed out`…);
`trouble` counts hosts that failed or could not be reached. `/state` gives the run's tasks and
hosts as the run page shows them. Stop one with `POST /api/runs/cancel {"org", "run"}`.

### Launch a workflow, and answer its approval

```bash
curl -s -X POST -H "Authorization: Bearer $TOKEN" -H "Content-Type: application/json" \
  "$ANTSIBLE/api/workflow/launch" \
  -d '{"org": "web", "project": "site", "workflow": "release", "answers": {"release": "v2.4"}}'

curl -s -H "Authorization: Bearer $TOKEN" "$ANTSIBLE/api/approvals?org=web"
curl -s -X POST -H "Authorization: Bearer $TOKEN" -H "Content-Type: application/json" \
  "$ANTSIBLE/api/approvals/decide" \
  -d '{"org": "web", "run": "wf-…", "step": "go-ahead", "approve": true, "reason": "checked"}'
```

### Read an inventory again

```bash
curl -s -X POST -H "Authorization: Bearer $TOKEN" -H "Content-Type: application/json" \
  "$ANTSIBLE/api/inventories/sync" -d '{"org": "web", "inventory": "datacenter"}'
curl -s -H "Authorization: Bearer $TOKEN" "$ANTSIBLE/api/inventory?org=web&slug=datacenter" \
  | jq '.hosts[].name'
```

### Change a config file

Read it first: its `base` says which version you changed, so a save never overwrites someone
else's change made in between (that answers *409*). The file is checked against the whole
config, as the editor checks it; one with problems is not saved.

```bash
FILE=orgs/web/projects/site/templates/deploy-web.yml
curl -s -H "Authorization: Bearer $TOKEN" "$ANTSIBLE/api/config/file?org=web&path=$FILE" > file.json
NEW=$(jq -r .text file.json | sed 's/^limit: .*/limit: web/')
jq -n --arg path "$FILE" --arg text "$NEW" --arg base "$(jq -r .base file.json)" \
   '{path: $path, text: $text, base: $base}' \
 | curl -s -X POST -H "Authorization: Bearer $TOKEN" -H "Content-Type: application/json" \
   "$ANTSIBLE/api/config/save" -d @-
```

Several files at once, or removing them, go through `/api/config/save-many`; check first with
`/api/config/check-many`.

### Upload an artifact

```bash
curl -s -X POST -H "Authorization: Bearer $TOKEN" --data-binary @site.tar.gz \
  "$ANTSIBLE/api/artifacts/upload?org=web&project=site&name=site&version=2.4&file=site.tar.gz"
```

### Webhooks

A template or workflow with `webhook:` is launched by a call to its own address, signed rather
than sent with a token; see [Launching by webhook](templates.md#launching-by-webhook).

```bash
BODY='{"ref": "refs/heads/main"}'
SIG=$(printf '%s' "$BODY" | openssl dgst -sha256 -hmac "$WEBHOOK_SECRET" | cut -d' ' -f2)
curl -s -X POST -H "X-Antsible-Signature: sha256=$SIG" -d "$BODY" "$ANTSIBLE/hooks/…"
```

## Every route

Fields in **Sends** are query values for `GET`, body fields for `POST`. Every route also takes
`org` unless it says otherwise.

Signing in and out, accounts and passwords, and the server's settings (`/api/settings`,
`/api/settings/integrations`, `/api/settings/template-defaults`, `/api/accounts`, `/auth/…`)
are for people in the pages, so they are not listed here: an API token is refused there.

### Runs and their logs

| | Route | Sends | Does |
|---|---|---|---|
| GET | `/api/runs` | `org` | Every run the person may see, newest first: its playbook, outcome, hosts in trouble, each host's result. |
| GET | `/api/home` | `org` | What Home shows: running now, needing you, recently finished, coming up. |
| GET | `/api/runs/<run>/state` | — | A run's plays, tasks and hosts with their results, as the run page draws them. |
| GET | `/api/runs/<run>/log` | `order` (`playbook` or `arrival`) | The run's whole log as text, secrets masked. |
| GET | `/api/runs/<run>/lines` | `order`, `since` | The log's lines, for following a run as it goes: send back the `version` you were given as `since` to get only what is new. |
| GET | `/api/runs/<run>/search` | `q` | Where a text appears in a run's log. |
| GET | `/api/runs/<run>/artifacts` | — | The artifacts a run kept. |
| GET | `/api/runs/<run>/artifact` | `name` | One of them, as a download. |
| GET | `/api/artifacts/file` | `project`, `name`, `version` | A kept artifact version, as a download. |
| POST | `/api/artifacts/upload` | query: `project`, `name`, `version`, `file`, `note`; body: the file | Keep an uploaded file as a new version of a project's artifact; with `project` empty, a public artifact, kept for the whole organization with a link (needs upload on the whole organization). |
| GET | `/shared/<link>` | none: the link is the permission | A public artifact's file, without signing in, from the local network only. |
| GET | `/api/session` | — | Who is asking, and how they signed in. |
| POST | `/hooks/<address>` | the provider's payload, signed | Launch by webhook (no token; the signature proves it). |

### Organizations, people and you

| | Route | Sends | Does |
|---|---|---|---|
| GET | `/api/activity` | `org` | An organization's latest activity, for its administrators. |
| GET | `/api/orgs` | — | The organizations a person may enter, whether they look after the instance, and what a template that leaves forks, check, diff, verbosity, become, strategy or time limit out gets (`template_defaults`: the server's default, or Antsible's own). |
| POST | `/api/orgs/delete` | `confirm`, `org` | Delete the organization `org` once `confirm` is its name (or, for one whose files do not load, its folder name). |
| GET | `/api/probes` | `org` | Who is paused after values that matched secrets, for the organization's administrators. |
| POST | `/api/probes/release` | `org`, `person` | Let a paused person launch and change inventories again. |
| GET | `/api/people` | `org` | Members, teams, grants and the who-can-do-what grid of an organization. |
| GET | `/api/preferences` | — | The preferences the GUI uses. |
| POST | `/api/preferences/accent` | `accent`, `org` | Keep the accent a person chose for an organization: a color, `scheme` for the color scheme's own, or nothing to follow the organization's. |
| POST | `/api/preferences/options` | `options` | Change some of a person's options; `None` puts one back to its default. |
| POST | `/api/preferences/panels` | `panels` | Keep a person's panel layouts. An empty mapping forgets them all. |
| GET | `/api/tokens` | — | The person's tokens; every token, for server administrators. |
| POST | `/api/tokens/create` | `days`, `level`, `name`, `org`, `templates` | A new token; its secret is in this reply and nowhere else. |
| POST | `/api/tokens/revoke` | `id` | Remove one of the person's tokens (any, for server administrators). |

### Launching and runs

| | Route | Sends | Does |
|---|---|---|---|
| POST | `/api/fill/preview` | `org`, `project`, `template`, `answers`, `text` | What a text with {{ }} becomes, with what {{ }} can read there: for a template's launch values (its survey, given answers or each question's default) or, with no template, the time and who is asking. |
| POST | `/api/launch` | `org`, `project`, `template`, `values`, `answers`, `preset` | Start a run of a template. |
| GET | `/api/launch-of` | `org`, `run` | What was asked of a run Antsible started, and whether the person may cancel or rerun it; before Ansible starts, `phase` says what it is doing: `inventory` (reading its inventories first), `starting`, or empty (waiting its turn). |
| POST | `/api/launch/preview` | `org`, `project`, `template`, `values`, `answers` | Which hosts a launch would run on, and the playbook's tags. |
| POST | `/api/launch/check-vars` | `org`, `project`, `template`, `text` | Whether Variables typed as YAML would be taken at launch: `problem` (empty when they would) and its `line`. |
| GET | `/api/queue` | `org` | The organization's runs waiting to start that a person may see: each with its place in the whole line, and why it waits. |
| POST | `/api/queue/next` | `org`, `run` | Move a waiting run forward: server administrators to the front of the line, an organization's administrators ahead of that organization's other waiting runs. |
| POST | `/api/runs/again` | `org`, `run`, `failed` | Run a template again with exactly what was asked last time; with `failed: true`, on only the hosts that failed or could not be reached in that run (whether or not the template lets its limit be changed). |
| POST | `/api/runs/cancel` | `org`, `run` | Stop a run Antsible started. |
| POST | `/api/runs/clear` | `org` | Delete every finished run in the organization that the person may delete. |
| POST | `/api/runs/delete` | `org`, `runs` | Delete the named runs. Runs that are running, unknown or not the person's to delete are left, and counted. |
| GET | `/api/known-hosts` | `org` | The hosts an organization's runs have recorded, each key's fingerprint, and whether this person may forget one. |
| POST | `/api/known-hosts/forget` | `org`, `host` | Forget a host's recorded keys, so the next run records the key it meets. The organization's administrators only. |
| POST | `/api/survey/options` | `org`, `project`, `template`, `question`, `answers`, `fresh` | One question's options, worked out now from the earlier answers. |
| GET | `/api/templates` | `org` | Every template a person may see in an organization, with its defaults; `own` names the settings its file sets and `from_server` those it takes from the server's template defaults. |

### Workflows and approvals

| | Route | Sends | Does |
|---|---|---|---|
| GET | `/api/approvals` | `org` | The approvals waiting in an organization's running workflows that a person may see, each saying whether they may answer it. |
| POST | `/api/approvals/decide` | `approve`, `org`, `reason`, `run`, `step` | Approve or deny an approval step, with an optional reason. |
| GET | `/api/workflow-run` | `org`, `run` | One workflow run, with its workflow's steps so the page can draw the graph. |
| GET | `/api/workflow-runs` | `org` | The organization's workflow runs the person may see, newest first. |
| POST | `/api/workflow-runs/cancel` | `org`, `run` | Stop a workflow run and its running steps. |
| POST | `/api/workflow-runs/resume` | `org`, `run`, `answers` | Start an ended workflow run again from where it went wrong: steps that went well are kept, the rest run. `answers` gives its password answers again (they are never kept); its other answers are reused. |
| POST | `/api/workflow-runs/delete` | `org`, `run` | Remove a finished workflow run's record. A run of a workflow no longer in the config needs run.delete on the whole organization. |
| POST | `/api/workflow/launch` | `org`, `project`, `workflow`, `answers`, `preset` | Start a workflow run. |
| GET | `/api/workflows` | `org` | Every workflow a person may see in an organization. |

### Projects, playbooks and artifacts

| | Route | Sends | Does |
|---|---|---|---|
| GET | `/api/artifacts` | `org` | Every project a person may see, with its artifacts and their versions. |
| POST | `/api/artifacts/delete` | `name`, `org`, `project`, `version` | Remove one version. |
| POST | `/api/artifacts/make-public` | `org`, `project`, `name`, `version`, `public_name` (optional) | Copy a project's version into the public artifacts, which gives the copy a link; refused when that public name and version exist. Needs view on the project and upload on the whole organization. |
| POST | `/api/artifacts/new-link` | `org`, `name`, `version` | Give a public artifact's version a new link; the old one stops working at once. |
| GET | `/api/groups` | `org` | Every group folder of the projects a person may see, empty ones too: each project's templates/ and workflows/ folders, by path. Links and split items' .d folders are not groups. |
| GET | `/api/playbook` | `org`, `project`, `repository`, `path` | One playbook's text and plays, and the templates that run it. Only playbooks the project's scan found can be read, so no request can name another file. It also gives `readme`: the playbook's readme (`path`, `kind`: own, folder or new, `text`, `base`, `writable`, `why`), and `roles`: the roles it loads (from `roles:`, `include_role`, `import_role` and role dependencies), each with `name`, `path` (its folder, or null when it is not in the repository: from a collection, templated or missing), `files` (`path`, `editable`: text files up to 256 KiB) and `used_by` (how many of the project's playbooks load it). |
| GET | `/api/playbook/role-file` | `org`, `project`, `repository`, `path`, `file` | One file of a role the playbook loads (`file` as its `files` listing gives it; any other path is not found): `file`, `text`, `base`, `writable`, `why`. |
| GET | `/api/playbook/tags` | `org`, `project`, `repository`, `path` | The tags a playbook offers, read from its files without an inventory (plays, blocks, roles in the repository, imported task files): `tags` and `complete`, false when something it pulls in could not be followed. |
| POST | `/api/playbook/check` | `org`, `project`, `repository`, `path`, `text` | Problems a playbook's new text would have: YAML that does not read, or not a list of plays. |
| POST | `/api/playbook/save` | `base`, `org`, `project`, `repository`, `path`, `text` | Write a playbook the project's scan found, where the project's files are a folder on the server (not a Git copy), the person may edit the project, and the file has not changed since it was read. |
| POST | `/api/playbook/role-file/check` | `org`, `project`, `repository`, `path`, `file`, `text` | Problems a role file's new text would have (YAML that does not read, for a `.yml` or `.yaml` file). |
| POST | `/api/playbook/role-file/save` | `base`, `org`, `project`, `repository`, `path`, `file`, `text` | Write a file of a role the playbook loads: only one its listing gives as editable, where the project's files are a folder on the server, for those who may edit the project, and refused if it changed since it was read. Execute bits are dropped. |
| POST | `/api/playbook/readme/check` | `org`, `project`, `repository`, `path`, `text` | Problems a playbook's readme's new text would have (only its size). `path` is the playbook's. |
| POST | `/api/playbook/readme/save` | `base`, `org`, `project`, `repository`, `path`, `text` | Write a playbook's readme: the one it shows (its own `<name>.md`, or its folder's README.md), or a new `<name>.md` beside it when it has none (`base` empty). Only where the project's files are a folder on the server, for those who may edit the project, and refused if the readme changed since it was read. |
| GET | `/api/project` | `org`, `slug` | One project, with the playbooks in it. |
| GET | `/api/project/layout` | `org`, `slug`, `repository` | How a project's repository is laid out: what a scan finds, the layout mapping that would use it as it is, and the moves (as Git commands) that would put it in Antsible's layout. |
| GET | `/api/projects` | `org` | The projects a person may view in an organization. |
| POST | `/api/projects/sync` | `org`, `project` | Start fetching a project's Git repositories. |

### Inventories and hosts

| | Route | Sends | Does |
|---|---|---|---|
| GET | `/api/host` | `org`, `name` | One host, as the person may see it. |
| GET | `/api/hosts` | `org` | Every host in the inventories a person may see, once per name, with each inventory it is in and its groups and variables there. |
| GET | `/api/inventories` | `org` | The inventories a person may see, with how each was last read. |
| POST | `/api/inventories/sync` | `inventory`, `org`, `source` | Read an inventory again, in the background: all its sources, or the one named. Each read is kept as a run. |
| GET | `/api/inventory` | `org`, `slug` | One inventory, with its hosts and groups as last read. |
| GET | `/api/inventory/files` | `org`, `slug`, `source` | An inventory's own Ansible files, read as data for the hosts editor: hosts.yml, each group's and host's variables, and the other files (dynamic sources) by name, in its hosts/ folder or the folder the named source reads. Only for those who may change them, since variables there are shown as written. |
| GET | `/api/inventory/groups` | `org`, `slug` | What the Groups editor starts from: the inventory's own groups file (hosts added by hand, groups of chosen hosts) as data and its rules file as text, each with the source that reads it, or the file name a new one would have. Only for those who may change the inventory. |
| GET | `/api/inventory/source-file` | `org`, `slug`, `source` | Where the file a source reads can be changed: a config path (its own file), a folder (the hosts editor), or a project's file with its text, whether it can be written here, and why not. |
| POST | `/api/inventory/source-file/check` | `inventory`, `org`, `source`, `text` | Problems a project source's new text would have (YAML that does not read). |
| POST | `/api/inventory/source-file/save` | `base`, `inventory`, `org`, `source`, `text` | Write a project source's file, where the project's files are a folder on the server and the file has not changed since it was read. |

### Schedules

| | Route | Sends | Does |
|---|---|---|---|
| GET | `/api/schedules` | `org` | Every schedule a person may see, with when it runs next and what it did last. |
| POST | `/api/schedules/pause` | `org`, `paused`, `project`, `schedule` | Pause or resume a schedule by writing `paused:` in its file. |
| POST | `/api/schedules/preview` | `cron`, `rule`, `timezone` | A rule in plain words and its next times, or why it cannot be read, for the form. |

### Credentials, the library and environments

| | Route | Sends | Does |
|---|---|---|---|
| GET | `/api/environments` | `org` | Every environment of an organization (the built-in default too), with its build. |
| POST | `/api/environments/build` | `org`, `env` | Start building an environment. |
| POST | `/api/environments/check` | `org`, `env` | Work out an environment's Python packages without building it, with any conflicts. |
| GET | `/api/environments/log` | `org`, `env` | An environment's latest build log. |
| POST | `/api/environments/test` | `org`, `env` | What a built environment holds, and pip's conflicts in it. |
| GET | `/api/credentials` | `org` | An organization's credentials a person may view, whether each secret is set, never a value. |
| POST | `/api/credentials/remove` | `org`, `name` | Delete every copy of a credential's secret. |
| POST | `/api/credentials/set` | `org`, `name`, `values` | Store a credential's secret. The values are sealed at once and never sent back. |
| POST | `/api/credentials/onepassword` | `org`, `token`, `vault`, `item` | What a 1Password service account can see, never a value: its vaults; with `vault`, that vault's items; with `item` too, the item's fields. With `token`, a token being tried before it is kept; otherwise the organization's own. For people who may edit the config, not API tokens. Refused (409) while 1Password is switched off on the server. |
| GET | `/api/library` | `org` | The organization's collections, each with its install and the projects using it. |
| POST | `/api/library/install` | `name`, `org` | Start installing one library collection at the version library.yml names. |
| GET | `/api/library/search` | `org`, `q` | Galaxy's collections matching a query. |
| GET | `/api/pypi` | `org`, `name` | One Python package on PyPI, by its exact name. |

### Config files

| | Route | Sends | Does |
|---|---|---|---|
| GET | `/api/config` | `org` | The config files a person may read in an organization, with their problems. |
| POST | `/api/config/check` | `org`, `path`, `text` | Every problem a file's new text would cause, without saving it. |
| POST | `/api/config/check-many` | `org`, `files`, `remove`, `remove_folders`, `focus` | Every problem a set of changes would cause, without saving them. |
| GET | `/api/config/file` | `org`, `path` | One config file's text. The path must be one the loader found and the person may see. |
| POST | `/api/config/group` | `path` | Make a group: a folder in a project's templates or workflows folder, holding a .keep file (which the loader ignores) so that it stays while nothing is in it yet. |
| POST | `/api/config/group/remove` | `path` | Remove a group that holds nothing but its .keep file. |
| GET | `/api/config/history` | `org`, `path` | A config file's versions, newest first; with no file, the organization's recent changes, for its administrators (their messages name files others may not see). |
| POST | `/api/config/link` | `from`, `to` | Also show a template or workflow in another group of its project: a relative link to it in that group's folder. Undone at once if the config would not load with it. |
| POST | `/api/config/move` | `from`, `to` | Move a template or workflow (a file, a `.d` folder or a link) into another group folder of the same project, creating folders as needed and removing emptied ones. |
| POST | `/api/config/save` | `path`, `text`, `base` | Write a file's new text, if it causes no problems and the file is unchanged since the person opened it. |
| POST | `/api/config/save-many` | `org`, `files`, `remove`, `remove_folders` | Write and remove several files together, if none changed since they were opened and the result has no problems. |
| POST | `/api/config/bulk` | `org`, `items`, `key`, `action`, `value` | The new text of each ticked template's file (`items`: `kind` template or workflow, `project`, `slug`; a workflow stands for the templates its steps run) with one setting changed: `action` `add` or `remove` an item (`value`) of a list (`credentials`, `inventories`, `tags`, `skip_tags`, `ask`), or `set` (`value`) or `clear` a single value (`forks`, `verbosity`, `check`, `diff`, `become`, `time_limit`, `strategy`, `inventory`). Values are checked as a template file is, and what the person may not use is refused. Nothing is written: save the `files` it returns with `/api/config/save-many`. Also lists what was `changed`, `unchanged`, `refused` and `missing`. |
| POST | `/api/config/unlink` | `path` | Take a template or workflow out of a group it is only linked into. The item itself, and any other group it is in, stay as they are. |
| GET | `/api/config/version` | `org`, `path`, `commit` | A config file's text at one of its versions. Only commits in that file's own history can be read, under the name it had then, so no other file's past is reachable. |
| GET | `/api/config/writable` | `org`, `path` | What a person may write in an organization, by the rule saving uses: files of the organization as a whole, which projects' files, and with `path`, whether that file. |
| GET | `/api/examples` | `kind` | Antsible's example file of one kind (`template`, `workflow`, `inventory`…): its `path` among the examples and its `text`. With no `kind`, every kind there is and its example's path. Anyone signed in may read them. |

### Webhooks

| | Route | Sends | Does |
|---|---|---|---|
| GET | `/api/webhook` | `org`, `project`, `template`, `workflow` | Whether a template or workflow has a webhook address yet, for its editors. |
| POST | `/api/webhooks/secret` | `org`, `project`, `template or workflow` | A new address and secret for a template or workflow; both shown only now, and any older ones stop working. |
