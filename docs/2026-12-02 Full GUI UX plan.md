# Antsible as a full Ansible GUI: UX plan

Draft, 2026-12-02. Section 6 is what to build first. Planning only; nothing here is built yet beyond the run page, the full log
page, sign-in, settings and the guide.

The goal is what AWX does, built around three things AWX is weak at:

1. **Reading.** Every screen answers its main question without scrolling or clicking.
2. **Finding.** One search box finds anything: an object, a host, a run, or a line of output.
3. **Config as the source of truth.** Everything that defines how Antsible behaves lives in one
   config file (or one folder of them), and the GUI shows and edits that file rather than a
   database hidden behind it.

---

## 1. What AWX has, and what we keep

### 1.1 Where AWX stands

AWX has had no release since July 2024 (24.6.1) while it is rebuilt. The old interface has been
removed on its development branch, and the new one (ansible-ui) is described by its own
maintainers as rough and aimed at Red Hat's Platform build rather than AWX on its own.[^state]
So there is room for a smaller, well-made alternative, and people moving off AWX will want an
importer (section 5.4).

### 1.2 AWX's pages

Legacy AWX 24.x groups its menu as:

| Group | Pages |
|---|---|
| Views | Dashboard, Jobs, Schedules, Activity Stream, Workflow Approvals, (Host Metrics) |
| Resources | Templates, Credentials, Projects, Inventories, Hosts |
| Access | Organizations, Users, Teams |
| Administration | Credential Types, Notifications, Management Jobs, Instance Groups, Instances, Applications, Execution Environments, Topology View |
| Settings | Settings |

The new ansible-ui moves these into Infrastructure, Analytics, Administration, Access
Management and Settings groups, adding Automation Calculator, Subscription Usage and
Deprecations, for about 30 entries.[^nav]

Every object page is a set of tabs: Details, Access, Notifications, Completed Jobs, Schedules,
and Survey or Groups/Hosts/Sources where they apply.

### 1.3 What we keep

Everything AWX can do at launch and at run time, under plainer names:

- **Templates** with prompts on launch (inventory, branch, keys, labels, variables, forks, limit,
  verbosity, slicing, timeout, tags, skip tags) and **surveys** (text, long text, password,
  single and multiple choice, whole and decimal numbers).
- **Workflows**: steps that run templates, workflows, source syncs, inventory syncs and
  approvals, linked on success, on failure or always, with "any" or "all" joins.
- **Sources** (projects) from Git, folders and archives, with signature checking.
- **Inventories**: static, dynamic sources (cloud and others), constructed inventories, and
  saved host filters.
- **Keys** (credentials) with custom kinds and external secret stores.
- **Relaunch** on all or failed hosts, **job slicing**, **provisioning callbacks**,
  **webhooks** from GitHub and GitLab with status sent back.
- **Roles**: admin, run, use, update, read, auditor, member, approve.
- Schedules, alerts, approvals, activity, ad hoc commands, management (cleanup) jobs.

### 1.4 What we fix

AWX's most common complaints, and our answer to each:

| Complaint | Answer |
|---|---|
| Output over about 4,000 events stops rendering or is cut short[^big] | Only what is on screen is drawn; output of any length scrolls and searches. The run page already merges and groups; this extends it |
| Output arrives late or out of order[^lag] | Events stream as today, in order, with a visible "updated" time |
| Downloaded output has no timestamps[^ts] | Downloads carry times, and can be plain text or JSON lines |
| Output filters are off while a job runs[^run] | Every filter works on a live run, as it does now |
| Search is `field:value` with substring matching only, no OR[^search] | Plain words and chips (section 4), with OR within a chip ("web1 or web2") |
| Facts can't be used in host filters[^facts] | Facts are searchable fields on Hosts |
| Where a workflow or sliced job failed is hard to find[^slice] | A workflow or sliced run has one run page: its steps or slices as lanes, failures first, each host's results reachable from the top |
| Workflow editor is cluttered and slow[^wf] | A read-first graph; editing is a list of steps with the graph as preview |
| Everyone sees every menu, even what they can't use[^perm] | The slim bar shows only what the person can use |
| Config as code is a separate collection whose formats disagree with exports[^cac] | One file format for config, export and import (section 5) |
| Many tabs per object, about 30 menu entries | 13 entries and one page shape (section 2) |

---

## 2. UX principles for the whole app

These apply on every page, on top of the GUI standards.

- **Names, not numbers.** Objects are found and linked by name. IDs only appear in the details.
- **Every object is one click from its runs, and every run from its objects.** A template, host,
  inventory, project or credential page always shows its recent runs; a run always links back
  to everything it used.
- **List on the left, details beside it.** Lists never navigate away; selecting a row opens the
  details next to the list, with an address that can be shared. Two levels at most.
- **Same shape everywhere.** Every object page has the same parts in the same order: a header
  (name, kind, status, main action), a summary, recent runs, then the object's own sections.
- **Status is shape, word and color**, the same marks as the run page. Normal is quiet.
- **Where it came from.** Every value that was set somewhere else says where: "from
  `antsible.yml` line 42", "from group `web` vars", "from the survey". This is the answer to
  most "why did it do that" questions.
- **Plain search.** No `name__icontains=` syntax. Type words; filters appear as chips that can
  be clicked and removed (section 4).
- **Preview before running.** Before anything runs, Antsible shows what it will do: which hosts
  match the limit, which credentials, which variables win, and whether it is a check run.
- **Config shows through.** Every object says whether it is defined in the config file, and
  editing it shows the change to that file before saving (section 5).

---

## 3. Pages

The slim bar keeps its place and gets a few more entries, grouped by spacing. Names follow
what people do, not AWX's internal names; AWX's name is given for comparison.

### 3.1 Slim bar

| Group | Entry | AWX name | Answers |
|---|---|---|---|
| Work | **Home** | Dashboard | What is running, what needs me, what failed? |
| | **Runs** | Jobs | What ran, when, and how did it go? |
| | **Launch** | Templates | What can I run, and how do I run it? |
| | **Approvals** | Workflow approvals | What is waiting for me to say yes? |
| Things | **Hosts** | Hosts, Inventories | What machines are there, and what state are they in? |
| | **Sources** | Projects | Where do playbooks come from, and are they up to date? |
| | **Keys** | Credentials | What can Antsible sign in with, and who uses it? |
| | **Schedules** | Schedules | What will run next, and when? |
| Admin | **People** | Users, Teams, Organizations, Roles | Who can do what? |
| | **Alerts** | Notifications | Who hears about what? |
| | **Runners** | Instances, Instance groups, Execution environments | Where do runs happen? |
| | **Config** | Settings, plus export/import | What is the config, is it valid, what changed? |
| | **Activity** | Activity stream | Who changed or launched what? |
| Bottom | Search, Guide, Colors, Hide | | |

That is 13 entries against AWX's roughly 25. The merges are deliberate:

- **Hosts** holds inventories, groups and hosts together. An inventory is a way of grouping
  hosts, so it is a filter and a tree on the Hosts page, not a separate place.
- **Launch** holds job templates and workflows together, filtered by kind. People want to run
  something; whether it is one playbook or a chain is a detail.
- **People** holds users, teams, organizations and roles on one page with a "who can do what"
  grid.
- **Runners** holds where runs execute (this machine, containers, remote workers) and the
  container images they use.

### 3.2 Home

The first screen. Four areas, each a short list linking onward, no vanity charts:

- **Running now:** live runs with their progress arcs and current task.
- **Needs you:** approvals waiting on you, failed runs nobody has looked at, sources that failed
  to sync, config errors.
- **Recently finished:** the last runs, with failures first.
- **Coming up:** the next scheduled runs today.

Each item links to its page. Empty areas say why ("Nothing running. Next run: Patch web at
02:00").

### 3.3 Runs

- **List:** one row per run, any kind (playbook, workflow, ad hoc command, source sync,
  inventory sync). Status mark, name, who or what started it, hosts, duration, when. Filters:
  status, kind, template, host, person, time.
- **Run page:** today's run page, extended with:
  - **What was asked:** launch values, limit, tags, survey answers, check mode, with where each
    came from.
  - **Actions:** cancel, relaunch, relaunch on failed hosts only, relaunch with changes.
  - **Workflow runs** show the graph of steps, each step linking to its own run page.
  - **Compare with a previous run** of the same template: which hosts and tasks changed outcome.
- **Full log page:** as today.

### 3.4 Launch

- **List:** every template and workflow, with its last result as a row of marks (last ten
  runs), its next schedule, and a Launch button on each row.
- **Template page:** summary (playbook, source, inventory, keys, runner), recent runs, schedules,
  alerts, access, and the survey.
- **Launch panel** (opens beside the list, never a modal over everything):
  1. Answers: the survey and any prompts, with defaults filled in.
  2. **Preview:** the hosts the limit matches (a live count and list as you type), the keys it
     will use, the tags it will run, and the variables that will win where they differ from the
     defaults.
  3. A **Check run** switch and a **Show changes** switch, both visible.
  4. One button whose label says what will happen: "Run Patch web on 12 hosts".
- **Workflow page:** the graph, read-only by default, with each step's last result on it.
  Editing the graph edits the config (section 5).
- **Run a command** (AWX ad hoc commands) lives here as a small form: hosts, module, arguments,
  with the same preview.

### 3.5 Approvals

An inbox. Each approval says what is waiting, what ran before it, what will run after it, who
can approve, and how long until it times out. Approve and Deny are labelled with the outcome
("Continue to Deploy", "Stop the workflow").

### 3.6 Hosts

- **Left:** a tree of inventories and groups, with counts and a status mark per group, and a
  search box.
- **Middle:** the hosts in what is selected, with their last result, last run, and key facts
  (OS, address).
- **Host page:**
  - **History:** every run that touched this host, as a lane of boxes over time.
  - **Variables:** the merged result, with **where each value came from** and what it
    overrode. This replaces digging through group_vars by hand.
  - **Facts:** searchable, with the date they were gathered.
  - **Groups** it belongs to.
- **Inventory sources** (dynamic inventories, constructed inventories) show their last sync, its
  output, and a Sync button.
- **Smart filters** (AWX smart inventories) are saved searches on this page.

### 3.7 Sources

Git repositories and local folders that hold playbooks.

- **List:** name, branch, last commit, last sync, status.
- **Source page:** recent syncs, the playbooks found in it (each opening a read-only view of its
  plays and tasks), roles and collections it needs, and which templates use it.

### 3.8 Keys

- **List:** name, kind, who and what uses it, when it was last used, and whether it is stored in
  Antsible or fetched from elsewhere.
- **Key page:** used by (templates, sources, inventories), recent runs that used it, a **Test**
  action where the kind allows it. Secrets are never shown again after saving.
- **Key kinds** (AWX credential types) are part of the config, with the common ones built in.

### 3.9 Schedules

- **Agenda:** today and the next seven days as a timeline, so clashes are visible.
- **List:** every schedule with its rule in plain words ("Every weekday at 02:00 UTC"), next
  run, last result, and a pause switch.

### 3.10 People

- **Users, teams** and (if wanted) **organizations** in one list, filtered by kind.
- **Who can do what:** a grid of people and teams against templates, hosts, keys and sources,
  with the role in each cell. Click a cell to see why (direct, via team, via organization).
- **Sign-in:** the providers from today's settings page.

### 3.11 Alerts

Where alerts go (email, chat, webhook, ntfy and so on) and what triggers them (started, failed,
succeeded, approval needed), with a **Send test** action and a history of what was sent.

### 3.12 Runners

- **Where runs happen:** this machine, local containers, and remote workers, with capacity,
  what is running on each, and health.
- **Images:** container images runs use, which templates use them, and when each was pulled.

### 3.13 Config

- **The file itself**, read-only with highlighting, line numbers, and a status line: valid or
  not, loaded when, from where.
- **Errors** in plain words with their line ("Line 42: template `Patch web` names inventory
  `prod`, which is not defined. Did you mean `production`?").
- **Changes:** what changed in the file since it was last loaded, and its history (from git
  when the file is in a repository).
- **Export:** the current state written out as config, for moving from AWX or another Antsible.

### 3.14 Activity

Who launched, approved, changed or signed in, when, from where, with a link to the object and
the config diff when there is one. Filtered like Runs.

### 3.15 Search

One box (`/` anywhere) that searches:

- objects by name (templates, hosts, groups, sources, keys, schedules, people),
- runs by template, host, status and time,
- **run output**, across all runs, with the matching lines shown in context.

Results are grouped by kind, and the first group is what was most likely meant. See section 4.

---

## 4. Search and filters

- **Type words.** `web failed yesterday` finds failed runs touching hosts or templates matching
  "web" since yesterday. Words Antsible recognizes (a status, a time, a known host, template or
  group) turn into chips as you type; the rest search names and output.
- **Chips** show every active filter, can be removed one at a time, and can be typed directly
  (`host:web1`) by people who prefer that. Autocomplete offers values, so nobody memorizes
  field names.
- **Saved searches** sit beside the box and can be shared as links.
- **Every list uses the same filter bar.** Same chips, same keys, same behavior.
- **Output search** is indexed when runs finish, so searching months of output is quick.
- **No result** says what was searched and offers to widen it ("No failed runs for web1 since
  yesterday. Search all time?").

---

## 5. Everything in a config file

### 5.1 What the file holds

One file, `antsible.yml`, or a folder `antsible.d/` whose files are read in name order and
merged. Everything that defines behavior is in it:

| Section | Holds |
|---|---|
| `settings` | Listening address, data folder, retention, defaults |
| `sign_in` | Providers and rules (today's settings.json) |
| `people` | Users (for local sign-in), teams, organizations, roles |
| `keys` | Credentials, as references to where the secret lives |
| `key_kinds` | Custom credential types |
| `sources` | Git repositories and folders |
| `inventories` | Static files, dynamic plugins, constructed inventories, saved host filters |
| `runners` | This machine, container images, remote workers |
| `templates` | Playbook, source, inventory, keys, runner, defaults, survey, prompts |
| `workflows` | Steps, links (on success, failure, always), approvals |
| `schedules` | Rules, attached to templates, workflows or syncs |
| `alerts` | Destinations and triggers |
| `access` | Who has which role on what |

What is **not** in it: runs, their output, facts, and per-browser choices such as colors. Those
are state, kept in the data folder.

### 5.2 Rules for the file

- **Objects are named, and refer to each other by name.** No IDs.
- **No secrets in the file.** A key names where its secret is: Ansible Vault, an environment
  variable, a file, or an external store (HashiCorp Vault, Bitwarden and so on).
- **Validated on load** against a published schema, so editors can check it too. An invalid file
  never replaces a valid one; Antsible keeps running on the last good config and says so on Home
  and Config.
- **Reloaded when it changes**, without a restart.
- **Defaults are written nowhere.** A minimal config is short; the Config page can show the full
  effective config with defaults filled in.

### 5.3 Editing in the GUI

Every object page has an **Edit** action. Saving shows the change as a diff to the config file
before it is written, then writes it, keeping comments and order. When the file is in a git
repository, saving can also commit. A **read-only mode** turns the GUI's edit actions off for
teams that only change config through review.

### 5.4 Moving from AWX

An importer reads an AWX export (or the AWX API) and writes `antsible.yml`, reporting anything
it could not carry over.

---

## 6. What to build first

The first goal is **launching, scheduling and coordinating playbooks**, with workflows written
as text and edited in the GUI, and with **users and granular permissions** designed in from
the start, even where their screens come later. Approvals, Hosts, global search, alerts and
remote runners come after.

This section assumes the recommended answers in section 7 (YAML, GUI edits write the file,
runs on this machine first, plain names, teams before organizations, outside runs still shown).

### 6.1 Core parts

Eleven parts, in the order they depend on each other. Each part is one module (or a few) on the
server, with its own tests, in the same style as today's code.

| # | Part | Does | Needs |
|---|---|---|---|
| 1 | **Config loader** | Reads `antsible.d/`, checks it against the schema, resolves names, reports errors with file and line, reloads on change, keeps the last good config | — |
| 2 | **Identity and access** | People (from today's PAM, LDAP and OIDC sign-in), teams, and grants; one `can(person, action, object)` check that every request goes through | 1 |
| 3 | **Activity log** | Records who launched, cancelled or edited what, and when. Append-only | 2 |
| 4 | **Sources** | Local folders, then Git (clone and pull with the `git` command); lists the playbooks in each | 1 |
| 5 | **Keys** | SSH keys, vault passwords and become passwords, as references to files, environment variables or vault-encrypted files; handed to a run without touching disk in the clear where possible | 1 |
| 6 | **Runner** | Starts `ansible-playbook` with our callback plugin, in its own working folder, with inventory, limit, tags, check mode, variables and keys; queues runs, limits how many run at once, cancels cleanly (interrupt, then terminate) | 4, 5 |
| 7 | **Run records** | Adds to each run what was asked, by whom or what, from which template, workflow or schedule; today's event files stay as they are | 6 |
| 8 | **Templates and launch** | Templates from config; launch values from prompts and surveys checked against their rules; a **preview** (hosts matched by the limit via `--list-hosts`, tags via `--list-tags`) | 6, 7 |
| 9 | **Workflow engine** | Runs a workflow's steps as their conditions are met, in parallel where they allow; survives a server restart; cancels as a whole | 8 |
| 10 | **Scheduler** | Works out next run times, starts due runs, applies the overlap rule, records missed runs | 8, 9 |
| 11 | **Text editor** | Edits one object's file in the browser with live checking, errors at their line, a workflow graph drawn beside the text, and the diff shown before saving | 1, 2 |

Parts 1, 2 and 6 are the foundation: almost everything else is a thin layer on them, and they
are the hardest to change later.

### 6.2 Pages in the first release

| Page | Holds |
|---|---|
| **Home** | Running now, recently failed, coming up |
| **Runs** | Every run, filterable; today's run page with what was asked, Cancel and Relaunch (all hosts, or failed hosts only) |
| **Launch** | Templates and workflows; the launch panel with answers, preview and a labelled Run button; each template's and workflow's page |
| **Workflow page** | The graph with each step's last result; Edit opens the text editor; a workflow run page shows its steps as lanes, each linking to its own run |
| **Schedules** | Agenda for the next seven days, and the list with rules in words and a pause switch |
| **Config** | Each file, its status and errors; the editor for the objects a person may edit |
| **People** | Read-only at first: people, teams, and who can do what. Grants are edited as config |

### 6.3 One file per object

Text editing works best when each workflow, template and schedule is its own small file:

```
antsible.d/
  settings.yml          sign-in, data folder, limits
  access.yml            teams and grants
  sources.yml
  keys.yml
  inventories.yml
  templates/patch-web.yml
  workflows/deploy-web.yml
  schedules/nightly-patch.yml
```

The editor then opens one short file, the diff before saving is small, permission to edit maps
to one file, Git history reads per object, and comments survive because the GUI saves the text
the person wrote rather than regenerating it.

### 6.4 Workflow format

A workflow is a set of named steps. A step runs a template, another workflow, or a source sync,
and says what it waits for. With no `after`, it starts at once.

```yaml
# workflows/deploy-web.yml
name: Deploy web
description: Migrate the database, roll out web servers, then check them.
steps:
  pull:
    sync: web-repo
  migrate:
    run: Migrate database
    after: pull
  web:
    run: Deploy web
    after: migrate
    limit: web
    vars: { release: "{{ workflow.release }}" }
  smoke:
    run: Smoke test
    after: web
  rollback:
    run: Roll back web
    after: { web: failed, smoke: failed }
    join: any
survey:
  release: { label: Release tag, type: text, required: true }
```

- `after` names steps, each meaning "succeeded" unless it says `failed` or `finished`.
- `join: all` (the default) waits for every step listed; `join: any` starts on the first.
- A step whose condition can no longer be met is marked **not needed**, never left waiting.
- Workflow answers are passed to steps as `workflow.<name>`.
- `approve:` will be a step type later, needing no change to the rest.
- The engine rejects loops and unknown names at load time, with the line.

### 6.5 Schedule format

```yaml
# schedules/nightly-patch.yml
name: Nightly patch
run: Patch web             # or: workflow: Deploy web
every: weekday at 02:00    # or: cron: "0 2 * * 1-5"
timezone: America/New_York
if_running: skip           # or: queue, or: run anyway
vars: { reboot: true }
paused: false
```

`every` takes a small readable grammar ("day at 02:00", "monday and thursday at 18:30",
"hour at :15", "first monday of the month at 09:00"), and anything harder uses `cron`. The
GUI shows both forms and the next five times.

### 6.6 Access format

```yaml
# access.yml
teams:
  web-ops:  [ldap:@web-admins, pam:sam]
  auditors: [oidc:@audit]

grants:
  - to: team:web-ops
    can: run
    on: [template:Patch web, workflow:Deploy web]
  - to: team:web-ops
    can: edit
    on: workflow:Deploy web
  - to: team:auditors
    can: view
    on: all
  - to: pam:sam
    can: admin
    on: all
```

- **Actions** rise in order: `view`, `run`, `edit`, `admin`. Each includes the ones before it.
  `use` lets a template's editor pick a key, source or inventory without seeing or editing it.
  `approve` is reserved for approvals.
- **Objects** are named by kind and name, a kind (`templates`), or `all`.
- **Workflows and schedules carry their own authority:** running a workflow needs `run` on the
  workflow, not on every template inside it, as in AWX. Saving a workflow or schedule needs
  `run` on everything it starts, so nobody can schedule what they could not launch themselves.
- **People** come from today's sign-in rules; Antsible stores no passwords of its own.
- **The GUI hides what a person cannot use**, and the server refuses it regardless.

### 6.7 Milestones

Each ends with something usable.

1. **Foundation:** config loader, identity and access, activity log, Config page (read-only).
2. **Launching:** sources, keys, runner, run records, templates, Launch with preview, Runs
   list, Cancel and Relaunch. Antsible now starts runs itself.
3. **Workflows:** engine, workflow and workflow run pages, text editor with the graph beside it.
4. **Schedules:** scheduler, Schedules page, schedules in the editor.
5. **People:** People page, grants edited through the editor, Home.

Then, in roughly this order: approvals, Hosts and variable provenance, global search, alerts,
containers and remote runners, AWX import.

### 6.8 Risks to settle early

- **Runs and restarts.** Runs should outlive a restart of the web server. Start each
  `ansible-playbook` in its own process group with its state on disk, so a restarted server
  picks it back up; the workflow engine and scheduler keep their state the same way.
- **Secrets in transit.** Keys reach `ansible-playbook` through an agent, a pipe or a file
  readable only by the run, deleted when it ends; never through the command line or the
  environment of other processes.
- **One server, many people.** Runs are started as the Antsible service account, not as the
  person who launched them; the activity log is what ties a run to a person.
- **Two ways of starting runs.** Runs started from the command line keep appearing, marked as
  started outside Antsible; they have no template, so Relaunch is offered only when Antsible
  started the run.

---

## 7. Decisions to make

Each changes what gets built first. My recommendation is in bold.

1. **Config format.** **YAML**, like Ansible itself; PyYAML is already installed wherever
   Ansible is. TOML is the alternative: stricter, but unfamiliar to Ansible users and without
   a standard-library writer.
2. **GUI edits.** **Write to the file after showing the diff**, with a read-only switch for
   review-only teams. Alternatives: a read-only GUI (all edits by hand), or GUI edits kept in a
   database and exported (AWX's model, which is what makes its config as code awkward).
3. **Where runs execute.** **This machine first, containers (Podman) second, remote workers
   later.** Remote workers are the largest piece of work and matter only past one server.
4. **Names.** **Plain names** (Runs, Launch, Sources, Keys, Runners), or AWX's (Jobs, Templates,
   Projects, Credentials, Instances), which people moving from AWX already know.
5. **Organizations.** **Teams only** to start, adding organizations when someone needs one server
   shared by separate groups that must not see each other.
6. **Runs started outside Antsible.** Today Antsible watches runs started from the command line.
   **Keep that:** they appear in Runs marked "started outside Antsible", so both ways of working
   live together.

---

[^state]: AWX repository, https://github.com/ansible/awx ; forum, "AWX modernization moving
    forward", https://forum.ansible.com/t/awx-modernization-moving-forward/45134 ; ansible-ui
    README, https://github.com/ansible/ansible-ui
[^nav]: AWX 24.6.1 user guide, main menu,
    https://docs.ansible.com/projects/awx/en/24.6.1/userguide/main_menu.html ; ansible-ui
    navigation source, `frontend/awx/main/useAwxNavigation.tsx`
[^big]: https://github.com/ansible/awx/issues/11511
[^lag]: https://github.com/ansible/awx/issues/10366
[^ts]: https://forum.ansible.com/t/awx-stdout-via-api-or-download-contains-no-timestamp-information/5109
[^run]: https://github.com/ansible/awx/pull/9208
[^search]: AWX 24.6.1 user guide, search and sort; request for OR filters,
    https://issues.redhat.com/browse/AAPRFE-1579
[^facts]: https://forum.ansible.com/t/how-to-use-facts-under-ansible-facts-as-filter-in-smart-inventory/29698
[^slice]: https://issues.redhat.com/browse/AAPRFE-2288 ; https://issues.redhat.com/browse/AAPRFE-2492
[^wf]: r/ansible, "AAP 2.5 workflow visualizer, what a mess" (read through a mirror)
[^perm]: https://issues.redhat.com/browse/AAPRFE-2509 (from a search summary; the page did not
    open)
[^cac]: https://github.com/redhat-cop/infra.aap_configuration ; data-model differences thread,
    https://forum.ansible.com/t/data-model-differences-within-infra-controller-configuratio-between-roles-filetree-create-filetree-read-dispatch-and-the-module-controller-export-diff/44805
