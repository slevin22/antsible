# Antsible as a full Ansible GUI: UX plan

Draft, 2026-12-02. Section 6 is what to build first; section 7 records the decisions made.
Planning only; nothing here is built yet beyond the run page, the full log page, sign-in,
settings and the guide.

The goal is what AWX does, built around three things AWX is weak at:

1. **Reading.** Every screen answers its main question without scrolling or clicking.
2. **Finding.** One search box finds anything: an object, a host, a run, or a line of output.
3. **Config as the source of truth.** Everything that defines how Antsible behaves lives in a
   folder of small config files, and the GUI shows and edits those files rather than a
   database hidden behind them.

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
- **Projects** from Git, folders and archives, with signature checking.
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
- **Lists lead somewhere.** Anything listed that has its own page opens that page when its row
  is chosen: runs, templates, workflows, projects, playbooks, keys, files, and whatever comes
  next. A row is a link (so it can be opened in a new tab), not just a label.
- **Every child links to its parent.** A template links to its project, a run to its template
  and project, a workflow step's run to its workflow run, and a workflow run to its workflow,
  wherever each is shown.
- **Every object is one click from its runs, and every run from its objects.** A template, host,
  inventory, project or key page always shows its recent runs; a run always links back
  to everything it used.
- **List on the left, details beside it.** Lists never navigate away; selecting a row opens the
  details next to the list, with an address that can be shared. Two levels at most.
- **Same shape everywhere.** Every object page has the same parts in the same order: a header
  (name, kind, status, main action), a summary, recent runs, then the object's own sections.
- **Status is shape, word and color**, the same marks as the run page. Normal is quiet.
- **Where it came from.** Every value that was set somewhere else says where: "from
  `project.yml` line 42", "from group `web` vars", "from the survey". This is the answer to
  most "why did it do that" questions.
- **Plain search.** No `name__icontains=` syntax. Type words; filters appear as chips that can
  be clicked and removed (section 4).
- **Preview before running.** Before anything runs, Antsible shows what it will do: which hosts
  match the limit, which keys, which variables win, and whether it is a check run.
- **Editable both ways.** Everything in Antsible can be changed in the GUI *and* in text files
  and folders, and they never disagree. The files are the source of truth: the GUI reads them,
  and its forms, wizards, drag-and-drop and builders only write them back, showing the change
  before saving and keeping comments and order. A hand edit appears in the GUI without a restart.
  Groupings follow the folders, and personal preferences (panel sizes and order, folded areas)
  are a small per-person file too. Nothing lives only in a database or only in a form; the
  exceptions are run history and the vault, which are records and secrets, not settings.
  Local accounts are a third: password hashes stay in the server's state, never in files that
  are edited, synced or shared.
- **Examples on create.** Anything made new in the GUI offers "Start from an example": a file
  with the bare basics, ready to save, and every other setting commented out with a word on
  what it does, so the file teaches its own format.
- **Config shows through.** Every object says whether it is defined in the config file, and
  editing it shows the change to that file before saving (section 5).
- **Shapes in the empty space.** Empty areas hold quiet Kandinsky-style compositions (circles,
  rings, arches, triangles and fine lines, drawn as GUI standards 3.2 describes) that sit behind
  the content. When content grows into the area it covers them; where it does not, they are
  faint enough to stay in the background. They carry no meaning, are hidden from screen readers,
  never lower the contrast of text, and do not move.

---

## 3. Pages

**Names.** Where ansible-core has a word, we use it: playbook, inventory, host, group, role,
collection, vault, tags, limit, check mode. Everywhere else the name says what people do: Runs,
Launch, Keys, Runners, Alerts. **Project** is kept, with a larger meaning (3.7). AWX's name is
given for comparison.

**Organizations** sit above everything, and are as separate as separate installations (3.10).
The slim bar shows the current organization at its top; switching it changes everything on
every page.

### 3.1 Slim bar

| Group | Entry | AWX name | Answers |
|---|---|---|---|
| Work | **Home** | Dashboard | What is running, what needs me, what failed? |
| | **Runs** | Jobs | What ran, when, and how did it go? |
| | **Launch** | Templates | What can I run, and how do I run it? |
| | **Approvals** | Workflow approvals | What is waiting for me to say yes? (later) |
| Things | **Projects** | Projects, plus their templates, workflows and schedules | What do we automate, and what does each project hold? |
| | **Inventory** | Inventories, Hosts | What machines are there, and what state are they in? |
| | **Library** | (none; Automation Hub in Red Hat's product) | Which shared roles and collections are there, and which projects use them? |
| | **Keys** | Credentials | What can Antsible sign in with, and who uses it? |
| | **Schedules** | Schedules | What will run next, and when? |
| Admin | **People** | Users, Teams, Roles (RBAC) | Who can do what? |
| | **Alerts** | Notifications | Who hears about what? |
| | **Runners** | Instances, Instance groups, Execution environments | Where do runs happen? |
| | **Config** | Settings, plus export/import | What is the config, is it valid, what changed? |
| | **Activity** | Activity stream | Who changed or launched what? |
| Bottom | Search, Guide, Colors, Hide | | |

**Guide (later):** structured like a documentation wiki: a contents tree beside the page,
search across every page, short task-based pages ("Add an organization", "Store an SSH key",
"Write a workflow"), reference pages for each config file with every setting, and links from
error messages and empty states straight to the page that helps. Lots of diagrams and flow
charts: how a run moves from launch to log, how a workflow's steps wait on each other, how
access is decided, where secrets go on their way to a run, how config files relate.

**Settings:** split into tabs by category, with the address naming the tab.

**Keyboard (later):** vim-like bindings everywhere, for people who live in a terminal: `/` to
search, `j`/`k` (and arrows) to move through lines and lists, `h`/`l` between panels, `gg` and
`G` for the top and end, `n`/`N` for the next and previous match, `Enter` to open, `Esc` to
close or go back, `?` for the list of keys. Off inside text fields, shown in the Guide, and
optional for anyone who prefers plain browser keys.

That is 14 entries against AWX's roughly 25. **Built:** the bar shows all of them in their groups,
with Settings at the end of Admin and Guide at the bottom; entries not built yet are dimmed, not
clickable, and say when they arrive. The full log belongs to a run, so it is reached from the run
page rather than the bar. **Later:** a choice of layouts, remembered per browser: this slim bar,
an expanded bar with labels beside the icons (docked open), or a bar along the top.

The merges are deliberate:

- **Inventory** holds inventories, groups and hosts together. An inventory is a way of grouping
  hosts, so it is a tree on the Inventory page, not a separate place.
- **Launch** holds templates and workflows together, filtered by kind and project. People want
  to run something; whether it is one playbook or a chain is a detail.
- **People** holds users, teams and grants on one page with a "who can do what" grid.
- **Runners** holds where runs execute (this machine, containers, remote workers) and the
  container images they use.
- **Library** holds the shared roles and collections, and browsing Galaxy to add more.
- **"Role"** always means an Ansible role. Permission levels are called **access levels**, so
  the two never collide.

### 3.2 Home

The first screen (**built**, with Coming up waiting for schedules). Four areas, each a short list
linking onward, no vanity charts:

- **Running now:** live runs with their progress arcs and current task.
- **Needs you:** approvals waiting on you, failed runs nobody has looked at, projects that failed
  to sync, config errors.
- **Recently finished:** the last runs, with failures first.
- **Coming up:** the next scheduled runs today.

Each item links to its page. Empty areas say why ("Nothing running. Next run: Patch web at
02:00").

### 3.3 Runs

- **List:** one row per run, any kind (playbook, workflow, ad hoc command, source sync,
  inventory sync), **including runs started from the command line**, marked "started outside
  Antsible". Status mark, name, project, who or what started it, hosts, duration, when. Filters:
  status, kind, project, template, host, person, time.
- **Run page:** today's run page, extended with:
  - **What was asked:** launch values, limit, tags, survey answers, check mode, with where each
    came from.
  - **Actions:** cancel, relaunch, relaunch on failed hosts only, relaunch with changes. Relaunch
    is offered only for runs Antsible started, as **Run again**.
  - **Replay** (built): plays a finished run back from its recording, in 20 seconds at most, so
    it can be watched happening again without running anything.
  - **Workflow runs** show the graph of steps, each step linking to its own run page.
  - **Compare with a previous run** of the same template: which hosts and tasks changed outcome.
- **Full log page:** as today.

### 3.4 Launch

- **List:** every template and workflow, with its last result as a row of marks (last ten
  runs), its next schedule, and a Launch button on each row.
- **Search and filter:** a search box above the list matches names, descriptions, projects and
  playbooks as you type, with filters by project and kind (template or workflow). With vim keys
  on, `/` focuses it.
- **Groups:** templates and workflows are grouped by the folders they sit in
  (`templates/Deploys/Web/deploy.yml` is in Deploys › Web), so the file system and the GUI say
  the same thing. Dragging an item to another group moves its file; New group adds a folder to
  drop into. A link in a second group folder also lists the item there, marked as linked.
- **Template page:** summary (project, playbook, inventory, keys, runner), recent runs, schedules,
  alerts, access, and the survey.
- **Launch panel** (opens beside the list, never a modal over everything):
  1. Answers: the survey and any prompts, with defaults filled in. Choices whose options are
     dynamic (6.5) are fetched as the panel opens, and choices that depend on another answer
     update when it changes.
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

### 3.6 Inventory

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

### 3.7 Projects

A project is the unit people organize work by: **one repository and everything about it**.

- **Holds:** the repository (Git or a local folder) and its branch; the playbooks found in it;
  the project's **templates, workflows and schedules**; which **shared roles and collections**
  it uses (3.8); its default inventory, keys and runner; who owns it; and a
  description, with the repository's README shown on the project page.
- **List:** name, owner team, last sync, last run result, next schedule.
- **Project page:** summary and README; recent runs of anything in the project; its templates,
  workflows and schedules; its playbooks (each opening a read-only view of plays and tasks);
  its roles and collections; access.
- **Access is granted per project** and covers everything in it, with single objects grantable
  when finer control is needed (6.7).

### 3.8 Library

A **shared library** of Ansible roles and collections that any project uses by ticking them,
and a **Galaxy browser** for adding more.

- **Library page:** two lists, roles and collections, each with its description, versions
  offered, the projects using it, its README, and (for roles) defaults and variables; for
  collections, the modules, plugins and roles inside. Last sync for each.
- **Where they come from:** Galaxy (galaxy.ansible.com), a private Galaxy or Automation Hub
  server, Git repositories, or folders, each pinned to a version (a release, tag, branch or
  commit).
- **Browse Galaxy:** a search box over Galaxy (and any private servers configured), showing for
  each result its namespace, description, latest version, downloads, last update and
  dependencies. **Add to library** picks a version (latest by default) and installs it with
  its dependencies, showing what else it pulls in before installing. Updates available for
  anything in the library are listed on the same page, with what changed between versions
  where the changelog says.
- **On a project:** a checklist of the library's roles and collections, searchable, with a
  version choice where more than one is offered. Ticking one is a one-line change to the
  project's file. A project's own `requirements.yml` is also honored.
- **At run time** the runner gives each run only what its project ticked, at the versions
  chosen, by building the roles and collections paths for that run. A project's own `roles/`
  and `collections/` folders still win, as in plain Ansible, and the project page warns when
  one shadows a library item.
- **Per organization:** each organization has its own library. The instance administrator may
  offer an instance-wide library and configure Galaxy servers; an organization chooses whether
  to include the instance library.
- **Offline:** installed versions are kept on disk, so runs never wait on Galaxy, and a server
  without internet access can use a private server or folders only.

### 3.9 Keys

- **List:** name, kind, who and what uses it, when it was last used, and whether it is stored in
  Antsible or fetched from elsewhere.
- **Key page:** used by (templates, projects, inventories), recent runs that used it, a **Test**
  action where the kind allows it. Secrets are never shown again after saving: a key can be
  replaced, never read back.
- **Key kinds** (AWX credential types) are part of the config, with the common ones built in:
  SSH key, username and password, become password, Ansible Vault password, API token.
- **Where secrets live:**
  - **Antsible's own vault** (first): secrets entered in the browser are encrypted on the
    server, each organization under its own key. The config file names the key; the secret
    itself lives only in the vault. Full design in `docs/SECURITY.md`.
  - **1Password** (planned): a key points at an item with a secret reference
    (`op://vault/item/field`), fetched at run time through a 1Password service account scoped
    to the vaults that organization needs.
  - **Other secret managers** (later, in about this order): HashiCorp Vault and OpenBao, AWS
    Secrets Manager, Azure Key Vault, Google Secret Manager, Bitwarden Secrets Manager,
    CyberArk Conjur, Delinea Secret Server, Infisical. Each is one module behind the same
    interface, so a key's kind says where to fetch from and the rest of Antsible does not care.
  - **Files and environment variables** on the server, for those who already manage secrets
    that way.

### 3.10 Schedules

- **Agenda:** today and the next seven days as a timeline, so clashes are visible.
- **List:** every schedule with its rule in plain words ("Every weekday at 02:00 UTC"), next
  run, last result, and a pause switch.

### 3.11 People and organizations

- **Organizations are like separate installations** sharing one server. Each has its own
  projects, inventories, keys, library, teams, schedules, runs, alerts and activity.
  Nothing in one organization can name, see or use anything in another, and search never
  crosses them.
- **People** sign in once and may belong to several organizations; they choose which one they
  are working in, and the address carries it so links open in the right one.
- **Instance administrators** manage the server itself: sign-in, runners, organizations, and the
  optional instance-wide library and Galaxy servers. They see an organization's contents only when they are
  also its member.
- **Within an organization:** people and teams in one list, and a **who can do what** grid of
  people and teams against projects, templates, inventories and keys, with the access level in
  each cell. Clicking a cell says why (directly, or through which team).
- **Sign-in:** the providers from today's settings page, for the whole instance; each
  organization maps sign-in groups to its own teams.

### 3.12 Alerts

Where alerts go (email, chat, webhook, ntfy and so on) and what triggers them (started, failed,
succeeded, approval needed), with a **Send test** action and a history of what was sent.

### 3.13 Runners

- **Where runs happen:** this machine, local containers, and remote workers, with capacity,
  what is running on each, and health.
- **Images:** container images runs use, which templates use them, and when each was pulled.

### 3.14 Config

- **The files**, one at a time, with highlighting, line numbers, and a status line: valid or
  not, loaded when, from where.
- **Errors** in plain words with their line ("Line 42: template `Patch web` names inventory
  `prod`, which is not defined. Did you mean `production`?").
- **Changes:** what changed in the file since it was last loaded, and its history (from git
  when the file is in a repository).
- **Export:** the current state written out as config, for moving from AWX or another Antsible.

### 3.15 Activity

Who launched, approved, changed or signed in, when, from where, with a link to the object and
the config diff when there is one. Filtered like Runs.

### 3.16 Search

One box (`/` anywhere) that searches:

- objects by name (projects, templates, workflows, hosts, groups, roles, collections, keys, schedules,
  people), within the current organization,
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

### 5.1 What the files hold

A folder, `antsible.d/`, with one small file per object (6.3). Everything that defines behavior
is in it:

| Part | Holds |
|---|---|
| Instance | Listening address, data folder, retention, sign-in, runners, instance administrators, Galaxy servers, the optional instance-wide library |
| Organization | Its teams, grants and settings |
| Projects | Repository, defaults, roles ticked, and its templates, workflows and schedules |
| Inventories | Static files, dynamic plugins, constructed inventories, saved host filters |
| Keys | References to where each secret lives, and custom key kinds |
| Library | Roles and collections, their sources, and the versions offered |
| Alerts | Destinations and triggers |

What is **not** in it: runs, their output, facts, and per-browser choices such as colors. Those
are state, kept in the data folder, one folder per organization.

### 5.2 Rules for the file

- **Objects are named, and refer to each other by name** within their organization. No IDs.
- **No secrets in the file.** A key names where its secret is: Ansible Vault, an environment
  variable, a file, or an external store (HashiCorp Vault, Bitwarden and so on).
- **Validated on load** against a published schema, so editors can check it too. An invalid file
  never replaces a valid one; Antsible keeps running on the last good config and says so on Home
  and Config.
- **Reloaded when it changes**, without a restart.
- **Defaults are written nowhere.** A minimal config is short; the Config page can show the full
  effective config with defaults filled in.
- **Say a thing once.** Anything made of pieces can be a `.d` folder with one piece per file, so
  a piece can be shared instead of copied: a template as `templates/deploy.d/` holding
  `template.yml`, `survey.d/10-environment.yml` (one question per file, in name order, the number
  dropped from the name) and `presets.d/hotfix.yml`; keys as `keys.d/<name>.yml`. Shared pieces
  live under the organization's `shared/` folder and are linked into each `.d` folder that uses
  them; a link that leads outside the config folder is ignored. New kinds of file follow the same
  pattern (grants, teams, schedules and workflow steps next).
- **Templating in text fields (later).** Every free-text value in a config file (descriptions,
  limits, option sources, notification text, schedule names) may use the same small, safe
  template language: `{{ answers.name }}`, `{{ run.id }}`, `{{ template.name }}`,
  `{{ organization }}` and the like, with a fixed set of filters and no code. Option sources
  already use `{{ answers.name }}`; the rest follow, rendered on the server with Jinja's sandbox
  so a file can never run code.
- **Linked key fields.** A key may take a field from another key
  (`links: { password: database-admin }`), so one rotation changes every key that uses it. Links
  go one level deep, to the key that holds the secret.

### 5.3 Editing in the GUI

Every object page has an **Edit** action, which opens the object's own file as text. Saving
shows the change as a diff before it is written, then writes the text as the person wrote it,
so comments and order stay. When the file is in a git
repository, saving can also commit. A **read-only mode** turns the GUI's edit actions off for
teams that only change config through review.

**Creating things.** Every page that lists something has a **New** button: a new project on
Projects, a key on Keys, a template on Launch, a schedule on Schedules, and so on. Each opens a
short wizard in the AWX manner, a few steps with only the fields that step needs, choices filled
from what exists (repositories, playbooks found in them, inventories, keys), and checks as you
go. The last step always shows **the file it will write, and where** (for example
`orgs/web-team/projects/website/templates/deploy.yml`), which can be edited as text before
saving. Nothing is kept anywhere but the files and folders: the wizard is only a way to write
them, and what it writes reads like a person wrote it.

**Editing surveys.** A template's Survey tab is a form builder: add, reorder and remove
questions, choose each one's type, limits and options (a fixed list, or a source with a live
preview of the options it gives), and manage presets. It writes the `survey:` and `presets:`
parts of the template's file, leaving the rest of the file, comments included, as it was.

### 5.4 Moving from AWX

An importer reads an AWX export (or the AWX API) and writes `antsible.d/`, one organization per
AWX organization, reporting anything it could not carry over.

---

## 6. What to build first

The first goal is **launching, scheduling and coordinating playbooks**, with workflows written
as text and edited in the GUI, inside **organizations and projects**, with **users and
granular permissions** designed in from the start even where their screens come later.
Approvals, Inventory pages, global search, alerts and remote runners come after.

### 6.1 Core parts

Thirteen parts, in the order they depend on each other. Each part is one module (or a few) on
the server, with its own tests, in the same style as today's code.

| # | Part | Does | Needs |
|---|---|---|---|
| 1 | **Config loader** | Reads `antsible.d/`, checks each file against the schema, resolves names within each organization, reports errors with file and line, reloads on change, keeps the last good config | — |
| 2 | **Organizations** | Keeps each organization's config, state and data in its own folders; every lookup takes an organization, so nothing can cross by accident | 1 |
| 3 | **Identity and access** | People (from today's PAM, LDAP and OIDC sign-in), membership of organizations, teams, and grants; one `can(person, action, object)` check that every request goes through | 2 |
| 4 | **Activity log** | Records who launched, cancelled or edited what, and when, per organization. Append-only | 3 |
| 5 | **Projects** | Local folders, then Git (clone and pull with the `git` command); lists the playbooks in each; holds the project's defaults and its ticked library items | 2 |
| 6 | **Keys and vault** | Antsible's own encrypted vault (per-organization keys, write-only from the browser, every use logged); keys that point into it, or at files or environment variables; handed to a run without touching disk in the clear where possible. One interface that 1Password and other secret managers plug into later | 2, 4 |
| 7 | **Library** | Installs pinned roles and collections from Galaxy, private servers, Git or folders into a per-organization store; builds a run's roles and collections paths from what its project ticked | 5 |
| 8 | **Runner** | Starts `ansible-playbook` locally with our callback plugin, in its own working folder, with inventory, limit, tags, check mode, variables, keys and library paths; queues runs, limits how many run at once, cancels cleanly (interrupt, then terminate). Written so a Podman runner can be added beside it later | 5, 6, 7 |
| 9 | **Run records** | Adds to each run what was asked, by whom or what, from which project, template, workflow or schedule; today's event files stay as they are | 8 |
| 10 | **Templates and launch** | Templates from config; launch values from prompts and surveys checked against their rules; a **preview** (hosts matched by the limit via `--list-hosts`, tags via `--list-tags`) | 8, 9 |
| 11 | **Workflow engine** | Runs a workflow's steps as their conditions are met, in parallel where they allow; survives a server restart; cancels as a whole | 10 |
| 12 | **Scheduler** | Works out next run times, starts due runs, applies the overlap rule, records missed runs | 10, 11 |
| 13 | **Text editor** | Edits one object's file in the browser with live checking, errors at their line, a workflow graph drawn beside the text, and the diff shown before saving | 1, 3 |

Parts 1, 2, 3 and 8 are the foundation: almost everything else is a thin layer on them, and
they are the hardest to change later.

The **Galaxy browser** (searching Galaxy and adding to the library from the page) is a page on
top of part 7 and can come in the same milestone or just after it.

### 6.2 Pages in the first release

| Page | Holds |
|---|---|
| **Home** | Running now, recently failed, coming up, in the current organization |
| **Runs** | Every run, filterable, including those started from the command line; today's run page with what was asked, Cancel and Relaunch (all hosts, or failed hosts only) |
| **Launch** | Templates and workflows; the launch panel with answers, preview and a labelled Run button |
| **Projects** | Each project with its templates, workflows, schedules, playbooks and ticked library items |
| **Workflow page** | The graph with each step's last result; Edit opens the text editor; a workflow run page shows its steps as lanes, each linking to its own run |
| **Schedules** | Agenda for the next seven days, and the list with rules in words and a pause switch |
| **Library** | Roles and collections, and Browse Galaxy |
| **Config** | Each file, its status and errors; the editor for the objects a person may edit |
| **People** | Read-only at first: organizations, people, teams, and who can do what. Grants are edited as config |

### 6.3 Files

One small file per object, grouped by organization and project:

```
antsible.d/
  instance.yml                    sign-in, data folder, runners, Galaxy servers, admins
  library/                        the optional instance-wide library
  orgs/
    web-team/
      org.yml                     teams, grants, settings
      keys.yml
      inventories.yml
      library.yml                 roles and collections offered, with versions
      projects/
        website/
          project.yml             repository, branch, defaults, ticked roles and collections
          templates/patch-web.yml
          workflows/deploy-web.yml
          schedules/nightly-patch.yml
    data-team/
      ...
```

The editor opens one short file, the diff before saving is small, permission to edit maps to
one file, Git history reads per object, and comments survive because the GUI saves the text
the person wrote rather than regenerating it. Each organization's folder can be its own Git
repository.

A project's file:

```yaml
# orgs/web-team/projects/website/project.yml
name: Website
description: Public web servers and their database.
owner: team:web-ops
repository: { git: https://git.example.com/web/website.git, branch: main }
inventory: production
keys: [deploy-ssh, website-vault]
roles:
  - geerlingguy.nginx        # latest version the library offers
  - common.hardening: 2.3.0
collections:
  - community.general
  - ansible.posix: 1.6.2
```

### 6.4 Workflow format

A workflow is a set of named steps. A step runs a template or workflow from the same project
(or another project in the organization, written `project/name`), or syncs a project, and says
what it waits for. With no `after`, it starts at once.

```yaml
# orgs/web-team/projects/website/workflows/deploy-web.yml
name: Deploy web
description: Migrate the database, roll out web servers, then check them.
steps:
  pull:
    sync: project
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
- **Logic.** Any step may have `when:`, a condition written as Ansible writes one
  (`workflow.env == "production"`, braces optional); when it is false the step is **skipped**,
  which meets only `finished` for the steps after it. A `switch:` step works out an expression
  and picks one of its `cases` (or `default`); later steps follow a branch with
  `after: { route: production }`. Expressions run in Jinja's immutable sandbox and see only the
  workflow's answers (`workflow.*`) and its steps' outcomes (`steps.<name>.state`, `.route`).
- **Drawing.** `layout: { step: [x, y] }` keeps where a step was dragged in the builder, and
  `notes: { name: { text, at: [x, y] } }` holds notes for readers. Both only change how the
  workflow looks; steps without a place are laid out automatically, and Tidy up forgets them all.
- `approve:` will be a step type later, needing no change to the rest.
- The engine rejects loops and unknown names at load time, with the line.

### 6.5 Survey format

Surveys work as in AWX (text, long text, password, single and multiple choice, whole and
decimal numbers, with labels, help, defaults, limits and required answers), plus **list**
questions (any number of one-line items, each matching the question's pattern, with limits on
how many), but live in the
template's or workflow's file, and **a choice's options can be worked out when the launch panel
opens** instead of being a fixed list.

```yaml
# orgs/web-team/projects/website/templates/deploy-web.yml
name: Deploy web
playbook: deploy.yml
survey:
  environment:
    label: Environment
    type: choice
    options: [staging, production]
    default: staging
  hosts:
    label: Servers
    type: multiple choice
    options: { inventory: group, of: "{{ answers.environment }}" }   # hosts in that group
  release:
    label: Release
    type: choice
    options: { git: tags, newest_first: true, limit: 20 }           # the project's tags
  ticket:
    label: Change ticket
    type: text
    pattern: "^CHG[0-9]{6}$"
    help: Required for production.
    required_when: { environment: production }
  db_password:
    label: Database password
    type: password
    from_key: website-db            # or typed at launch; never stored with the run
```

Where options can come from:

| Source | Gives | When |
|---|---|---|
| A fixed list | The values written in the file | Milestone 2 |
| `inventory` | Hosts or groups of an inventory, optionally only those in a group, or matching a pattern | Milestone 2 |
| `git` | The project's branches or tags | Milestone 2 |
| Another answer | Options filtered by an earlier answer (`{{ answers.name }}`), refreshed when it changes | Milestone 2 |
| `file` | Lines or a list from a YAML or JSON file in the project | Milestone 2 |
| `url` | A JSON list from an HTTP address, with a key from the vault for its credentials | Later |
| `command` | The output of a script in the project, run with a time limit and no access to keys | Later |

Rules that keep this safe and predictable:

- **Options are worked out on the server**, never in the browser, and again when the launch is
  submitted: an answer must be one of the options at that moment, so a crafted request cannot
  slip in a value the list did not offer.
- **Only people who may edit a template choose its option sources.** `url` and `command`
  sources need `admin` in the organization, since they reach out or run code when someone
  merely opens the launch panel.
- **Time limits and caching:** each source has a time limit (5 s by default) and a cache time;
  a slow or failing source shows its error beside the field and offers Retry, and never blocks
  the other fields.
- **Large lists** are searchable, and show how many options there are.
- **Answers are recorded with the run** (passwords excepted) and shown on the run page under
  "What was asked", with where each value came from.
- **Presets:** each template can name sets of survey answers (and other launch values), such
  as "Staging hotfix" or "Production, all hosts". Picking one on the launch panel fills the
  form; anything can still be changed before running. Presets live in the template's file
  beside the survey, are checked against the survey's rules at load time (a preset can never
  hold an answer the survey would refuse, and never a password), and the run records which
  preset it started from.

```yaml
presets:
  staging-hotfix:
    label: Staging hotfix
    answers: { environment: staging, release: latest }
    limit: web1
```

### 6.6 Schedule format

```yaml
# orgs/web-team/projects/website/schedules/nightly-patch.yml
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

### 6.7 Access format

```yaml
# orgs/web-team/org.yml
name: Web team
members: [ldap:@web, pam:sam]       # who may enter this organization at all
teams:
  web-ops:  [ldap:@web-admins, pam:sam]
  auditors: [oidc:@audit]
grants:
  - to: team:web-ops
    can: run
    on: project:Website
  - to: team:web-ops
    can: edit
    on: workflow:Website/Deploy web
  - to: team:auditors
    can: view
    on: all
  - to: pam:sam
    can: admin
    on: all
```

- **Access levels** rise in order: `view`, `run`, `edit`, `admin`. Each includes the ones before
  it. `use` lets a template's editor pick a key or inventory without seeing or editing it.
  `approve` is reserved for approvals.
- **Objects** are named by kind and name: a project (covering everything in it), a single
  template, workflow, schedule, inventory or key, a kind (`templates`), or `all`. Grants never
  reach outside their organization.
- **Workflows and schedules carry their own authority:** running a workflow needs `run` on the
  workflow, not on every template inside it, as in AWX. Saving a workflow or schedule needs
  `run` on everything it starts, so nobody can schedule what they could not launch themselves.
- **People** come from the instance's sign-in rules; Antsible stores no passwords of its own.
- **The GUI hides what a person cannot use**, and the server refuses it regardless.
- **Roles (later):** every check already names an action (`key.set`, `project.sync`,
  `template.launch`, and so on; the list is `ACTIONS` in `access.py`), and today each action is
  granted by a level. Role-based access control replaces that mapping: a role is a named set of
  actions, defined in `org.yml` (with built-in ones such as Operator, Auditor, Key keeper), given
  to people and teams on a scope (the organization, a project, or one object). Levels become
  built-in roles, so existing grants keep working.

### 6.8 Milestones

Each ends with something usable.

1. **Foundation:** config loader, organizations, identity and access, activity log, Config page
   (read-only).
2. **Vault and launching:** the vault and keys first, then projects, library, runner, run
   records, templates with surveys (fixed, inventory, git, file and dependent options), Launch
   with preview, Runs list, Cancel and Relaunch. Antsible now starts
   runs itself.
3. **Workflows:** engine, workflow and workflow run pages, text editor with the graph beside it.
4. **Schedules:** scheduler, Schedules page, schedules in the editor.
5. **People, Galaxy and 1Password:** People page, grants edited through the editor, Home,
   Browse Galaxy, keys fetched from 1Password.

A **security audit** comes before the first version is called final (`docs/SECURITY.md`).

**Artifacts.** A small artifact store in each organization, in two directions. *From runs:*
each run gets a private folder (`ANTSIBLE_ARTIFACTS`) where a playbook may leave files
(reports, built packages, backups); Antsible keeps them with the run, lists them on the run page
and offers them for download. *For runs:* people upload named, versioned files (installers,
bundles) on an Artifacts page, and playbooks fetch them by name and version from Antsible.
Access follows the project's grants; checksums are kept and shown; retention follows the
retention settings below.

**Retention.** Settings for how long to keep run output and how long to keep the audit
(activity) log, separately: by age (keep 90 days), by count (keep the last 1,000 runs per
project), or forever, with per-project overrides for runs. A daily sweep applies them and
records what it removed in the activity log; the audit log's own retention never goes below a
floor an administrator sets, so it cannot be quietly emptied. Both are settings in files, as
everything else.

**Later, for the look:** custom accent colours in every scheme, not only Professional. A person
picks any colour; the scheme then derives its related colours from it by colour theory (tints and
shades in OKLCH, a complementary or split-complementary partner for the second accent, status
colours nudged away from the accent's hue so they stay distinct), and checks every pair against
the contrast rules, nudging lightness until each passes. Stored in the person's preferences
file, so it is editable both ways.

Then, in roughly this order: survey options from URLs and commands, approvals, Inventory pages and variable provenance, global search,
alerts, the Podman runner, remote runners, AWX import.

### 6.9 Risks to settle early

- **Organizations on one machine.** Local runs all execute as the Antsible service account, so
  a playbook in one organization could read another organization's files (keys included) from
  disk. Settings and the GUI keep organizations apart; the operating system does not. Two ways
  to close the gap: run each organization's playbooks as its own system user, or run them in
  Podman containers that see only their own organization's folder. Until one exists, the
  Config page should say plainly that organizations are separated in Antsible but not on disk.
- **Runs and restarts.** Runs should outlive a restart of the web server. Start each
  `ansible-playbook` in its own process group with its state on disk, so a restarted server
  picks it back up; the workflow engine and scheduler keep their state the same way.
- **Secrets in transit.** Keys reach `ansible-playbook` through an agent, a pipe or a file
  readable only by the run, deleted when it ends; never through the command line or the
  environment of other processes.
- **Galaxy content runs as code.** Roles and collections execute on the control node during a
  run. Adding to the library is an `admin` action in the organization, shows what it pulls in,
  and is recorded in the activity log.
- **Runs started outside Antsible.** The callback plugin is told the organization (and
  optionally the project) by a setting; a command-line run with neither is shown only to
  instance administrators.

---

## 7. Decisions made

Settled on 2026-12-02.

1. **Config format: YAML**, like Ansible itself. PyYAML is already installed wherever Ansible is.
2. **GUI edits write the file** after showing the diff, keeping the text as written; a
   read-only switch turns editing off for teams that change config only through review.
3. **Runs execute locally first, and local always stays an option.** A Podman runner comes later
   as a choice per template or project, never a requirement.
4. **Names:** ansible-core's words where it has one (playbook, inventory, host, group, role,
   collection, vault, tags, limit, check mode); plain words elsewhere (Runs, Launch, Keys,
   Runners, Alerts, Library). **Project** stays, as the unit that holds a repository and
   everything about it. Permission levels are "access levels", so "role" always means an
   Ansible role.
5. **Organizations, kept as separate as separate installations,** with teams inside each.
6. **Runs started from the command line keep showing** in Runs, marked as started outside
   Antsible, within the organization the plugin names.
7. **The server stays in Python.** Ansible itself is Python, so Antsible can use its inventory,
   vault and variable code directly, and the callback plugin must be Python anyway. Code is
   written with efficiency in mind (work done once and reused, nothing rescanned per request,
   cheap checks first), and a benchmark with a set budget is run early in milestone 2, before
   much is built on it: for example a 200-host run with 50,000 events, 20 people watching, and
   pages answering within 0.2 s. The web layer may move to a small established framework once
   live updates need pushing to the browser.

Added in the same conversation: a **shared library** of roles and collections that projects
tick, and a **Galaxy browser** for adding to it.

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
