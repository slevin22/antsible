# Review decisions, 2026-12-03

What the owner decided, item by item, when reviewing `2026-12-03 UX review and ideas.md` and
`2026-12-03 Security audit.md`. This is the work list after those reviews, in build order.

## Order of work

1. **Groundwork:** split `launch.js` and `runner.py`; shared web parts (tree, row with actions,
   others found on the way); problem replies; a route table for reads with an access test.
2. **Bar and pages:** Admin and Settings groups, Profile, Accounts on People, instance config in
   Configurations, one Accent row, New… menus, groups that stay.
3. **Security without containers:** private folder in memory, systemd unit with credentials,
   `ansible.cfg` allowlist, secret length and host names, LDAP timing, refusal caps, Galaxy
   signatures and pins.
4. **Containers and environments:** Podman runs, environments, Python packages, conflicts, the
   vault socket, time limits, the queue. v1 is final only after this.
5. **Features:** config history, approvals, notifications and the email and webhook steps,
   templating, host pages, inventory freshness and scheduled reads, survey options from URLs and
   commands, API tokens and launch webhooks.
6. **Polish:** change summaries, step markers, the launch confirmation, Home history, How? links
   and tooltips, phone mode, keyboard, tick alignment, Back buttons and links.
7. **Audits:** UX conventions and simplicity, the file tree, stability and bugs, the redaction
   review, then the security audit again before v1.

**Later:** comparing two runs; importing from AWX (a compatibility study first).

**Added after the reviews** (see *Additions* below): more Runs columns (with phase 5); the secret
probe plan (with phase 3's redaction work, before polish); the `antsible-*` commands, which the
server also launches through, and adapting existing repositories (a new phase between 5 and 6);
a release plan for .deb, .rpm and a container image (after the audits, the last step before release); a TUI (after v1).

## UX

| # | Decision |
|---|---|
| 1 | The page bar gains two groups. **Admin**, for server administrators: *Server settings*, *Configurations* (organization administrators see *Configurations* too). **Settings**, for everyone: *Colors* (the menu) and *Profile*. The separate Password entry goes. A **Ctrl+K palette** reaches everything (see 12). |
| 1a | **Profile**: who you are and how you signed in, your accent per organization, Vim keys by default, resetting panel layouts, changing your password (local accounts), later API tokens. |
| 1b | **People** gets two tabs: *This organization* (as now) and *Accounts*, for server administrators only: every account, create, edit, temporary password, reset link, end sessions; without local accounts, who has signed in. Member names link to their account row for administrators, with markers such as "must change password". Accounts leave Server settings. |
| 2 | One **New…** button per page, opening a small menu. |
| 3 | **New group** makes the folder at once, with a `.keep` file the loader ignores. |
| 4 | The review step shows a **plain summary first** ("Adds the key deploy-ssh; changes Limit from web1 to web1,web2"); the diff is under *Show the file change*. A Profile preference opens it by default. |
| 5 | **Step markers** on the wizard and the workflow builder: a red dot for a problem, a plain dot for a change. |
| 6 | The Instance tab (organizations, retention, `instance.yml`) **moves to Configurations**. Server settings stay GUI-only (perhaps for good) and link to the instance config. |
| 7 | Inventories show **when they were read** ("read 3 days ago"), amber past an age. **Reading an inventory becomes a schedule target** on the Schedules page (same file, form and agenda); the inventory page shows the next read, linked, and a *Schedule reads…* button that fills the form. Needs `run` on the inventory. |
| 8 | Host tables get a **Columns…** chooser: chosen variables become sortable columns, remembered per person; secrets stay hidden. |
| 9 | **One Accent row** in the Colors menu, for the current organization: *Organization default*, the scheme's own accent (named after the scheme), every swatch including Professional's, and **+** for a color picker; added colors stay in the person's row. |
| 10 | **How?** links on empty states and common errors, to the right Guide section. **Tooltips on everything** that does not explain itself. |
| 11 | **Phone mode:** one panel at a time, with tabs; choosing an item shows its panel. |
| 12 | **Keyboard:** Ctrl+K palette (pages, templates, hosts, runs, Guide pages, actions), `/` to search, `?` for the shortcuts, and keys in the builder to add, connect and delete steps. |
| 13 | **Back** buttons wherever something opens from elsewhere (editor, wizard, run, host, key), returning to where you came from; and convenient links throughout (a host in a run to its page, a key on a template to the key, and so on). |

## UI

| # | Decision |
|---|---|
| 1 | Tick boxes in a row of fields line up with the fields (same top offset as the label line). |
| 2 | One shared **row with actions**: buttons at the right, the same size, folding into **⋯** when narrow. |
| 3 | The launch confirmation shows values that **differ from the template's defaults** in bold, marked "changed". |
| 4 | Home shows a **14-day run history** per project; a day shows its runs; a click opens them in Runs. |

## Features

| # | Decision |
|---|---|
| 1 | **Runs in Podman containers** (needed for v1); without Podman, runs fall back to today's way with the warning. **Execution environments made easy:** `environments/<name>.yml` (Ansible version, collections from the Library, Python packages, optional system packages), with a form; Antsible builds them in the background with a build log, no registry, and an image named by its content so an unchanged list builds nothing. Collections' Python dependencies are added for you ("needed by amazon.aws"); a project's `requirements.yml` and `requirements.txt` are offered. The Library gets tabs: *Collections*, *Python packages* (PyPI search, versions, sizes, exact versions after a build), *Environments*. A Default environment; environments are **shared and named**, chosen per project. A **Test** button: `ansible --version`, contents, and a **dependency conflict check** (a dry-run resolve before building, `pip check` inside); for each conflict the person chooses: pin a version that satisfies both (suggested), drop a package, move one to another environment, or keep it with a warning. |
| 2 | **Email notifications:** on failure, on success after failure, or every run; per template, schedule or workflow by its editors, and per person in Profile. Result, failed hosts and a link; never secrets or log text. A **Send an email** workflow step (recipients limited to addresses or domains the organization allows), and a **webhook** workflow step (sends a request, through the checked fetcher; designed later). |
| 3 | **Approvals:** a workflow step waits for a named person or team; an Approvals page and optional email; approve or deny with a reason, in the activity log; an optional time limit (deny or keep waiting). People cannot approve their own runs unless the organization allows it; **organization and server administrators can**, logged as "approved own run". |
| 4 | **Config history:** `antsible.d/` in Git, each save a commit by its person; a History tab per file and in Configurations; a diff of any two versions; *Restore this version* through the review step; changes made by hand are committed as "changed outside Antsible"; pushing to a remote later. |
| 5 | **Templating** with `{{ }}` in text fields (limits, schedule and step answers, descriptions, email bodies), with a live preview and a **{ }** list of what is available; sandboxed and read-only. |
| 6 | **Host pages:** runs that touched the host, its latest result per template, gathered facts, variables (secrets hidden), its inventories. |
| 7 | Comparing two runs: **later**. |
| 8 | **Time limits** per template ("timed out"; the SSH agent's lifetime tied to it) and a **Queued** view on Runs (place, why it waits; administrators reorder or cancel). |
| 9 | **API tokens** in Profile (name, a level no higher than the person's, optional templates, expiry, shown once, stored hashed, logged) and **launch webhooks** per template or workflow (a secret address, signatures for GitHub, GitLab, Gitea and Forgejo, a filter such as the branch). |
| 10 | **Survey options from a URL** (the checked fetcher, a size cap, a timeout, a key for a token) **and from a command** (a project script, in the environment's container, with a time limit); cached briefly, with Retry. |
| 11 | Importing from AWX: **later**, after a compatibility study. |

## Structure

| # | Decision |
|---|---|
| 1 | A **route table for reads**, naming each route's access action, and one test that walks every route signed out, as a non-member and as a viewer. |
| 2 | **Split `launch.js` and `runner.py`**, first, before the features that touch them. |
| 3 | A shared **tree** (Launch, Keys, Inventory, Library, Artifacts) and **row with actions**; and a search for other repeated patterns to share. |
| 4 | **`application/problem+json`** for every refusal: a safe title and detail, a fixed code per kind, a Guide link. |

## Security

| # | Decision |
|---|---|
| 1 | **v1 is final only with containers.** Until then, the master key is kept in **systemd credentials**; a unit file is provided. |
| 2 | The vault password goes through a **one-time socket**, and `vars.yml` is removed once read; with the container work. |
| 3 | Galaxy: **signatures verified**; unsigned collections install with a visible "unsigned" mark by default, and an organization may require signatures; **exact versions pinned**. |
| 4 | The SSH agent's lifetime follows the run's time limit; helper timeouts end the whole process group; with the time limits. |
| 5 | Runs with secrets **refuse to start unless the private folder is in memory**, saying how to fix it; the systemd unit provides one. |
| 6 | Refused reads are still logged, **capped per person per minute** with an "and N more" entry. |
| 7 | A project's `ansible.cfg` through an **allowlist**: Antsible writes the configuration Ansible uses, keeping known-safe settings and its own; anything else, including settings new in a later ansible-core, is dropped and named on the template; administrators may allow a setting by name per project; a test compares `ansible-config list` with the allowed and refused lists so an upgrade forces a review. |
| 8 | Secrets under 4 characters are **refused** (survey password questions have a minimum of 4). In the log's **host field only**, host names are shown in full unless the whole name equals a secret; free text is unchanged. A key whose secret appears inside a host name is flagged as probably guessable. |
| 9 | LDAP sign-ins are **padded to a fixed time**. The setup code in the server log stays. |

## Notes for later

- A general check of UX conventions, consistency and simplicity, after the work above.
- A review of the repository's file tree.
- A stability and bug audit.
- A security review of the redaction rules in Security 8.

## Additions

| # | Decision |
|---|---|
| A1 | **Runs columns:** *Launched by*, *Inventory*, and a quick view of the hosts a run targeted (a small pop-up with each host's result, linked to its host page). Chosen per person, as the host table's columns are. |
| A2 | **Secret probes:** a masked value tells whoever chose it that it equals a secret, so masking must not become a guess-and-check tool. See *Secret probe plan*. |
| A3 | **Adapting repositories:** when a project's repository is set up, Antsible scans it and recognizes common layouts (`site.yml` at the top, `playbooks/`, `inventories/<env>/hosts` with `group_vars`, `roles/`, `collections/requirements.yml`, paths in `ansible.cfg`). The person chooses **Map** (a mapping, `layout:` in the project's files, that says where things are; nothing in the repository changes; the default) or **Adapt** (the files are moved into Antsible's layout, shown first as a preview of every move and edit, committed on a new branch for review, never straight to the main branch). Either way, templates and inventories are offered for what was found. |
| A4 | **`antsible-*` commands:** `antsible-playbook`, `antsible-inventory`, `antsible-galaxy`, `antsible-vault`, `antsible-config`, `antsible-doc`, `antsible-pull`, `antsible-console` and `antsible` (ad hoc), taking the same arguments as Ansible's, adding Antsible's features: masking, the recorded log, containers and environments, keys from the vault, runs shown on the Runs page. Short forms `ant-playbook` and so on; not a bare `ant` for `antsible`, since that is Apache Ant's command. The server launches runs through the same entry, so a run behaves the same from either. |
| A5 | **Release plan:** .deb, .rpm and a container image, with signed packages, a systemd unit, upgrades that keep the config, and how runs reach Podman from inside the container. |
| A7 | **Whatever can be made can be removed**, in the GUI, through the same review (it lists what goes and refuses while something still uses it). Checked again in the UX audit. Organizations are the one open case: deleting one also means deciding about its secrets and run history. |
| A8 | **Every panel can collapse**, as the bar can: a fold button on each panel, remembered per person, with a strip that brings it back; **the other panels take the room it leaves**, in their proportions. With the polish phase. |
| A9 | **Everything the GUI does is in the API**, except server settings and configurations, with a documented route for each (a test checks the Guide's API page names every route). |
| A6 | **TUI:** mostly the run screen (hosts, tasks, results, following a run), with ant sprites. After v1. |

## Secret probe plan

1. **Uniform masks.** Every masked value looks the same, whatever its length or which secret it is.
2. **Probe detection.** Masking that hits a value someone supplied (launch variables, survey
   answers, a limit, a host name in an inventory they changed) is logged as a possible probe,
   with who supplied it, and organization administrators are told.
3. **A cap.** After a few probes a person's launches and inventory changes are paused until an
   administrator lets them go on; values equal to a secret are refused at launch and at
   inventory save, and the refusal counts the same.
4. **Strength.** Secrets must be long enough that guessing under the cap is hopeless; short or
   common ones are refused, and Antsible offers to generate one.
5. **The hint stays with key editors.** "This secret appears in a host name" is shown only to
   people who may change that key.
6. **A test** that tries guesses as a launcher and as an inventory editor, and checks they are
   logged, capped and refused.
