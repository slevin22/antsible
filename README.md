# Antsible

Run Ansible playbooks for a team, in the spirit of AWX, and watch every run in a web page.
Organizations, projects, templates with surveys and presets, workflows, schedules, inventories,
credentials (with your own credential types and 1Password), a Galaxy library, artifacts, and people
with grants. Everything is set in plain text files, and every page only writes those files, showing
the change first. Works with plain ansible-core. It can also simply watch runs you start yourself:
results are grouped under their task even in free mode, and each run ends with a log in playbook
order.

The **Guide** in the page bar explains every part, with diagrams; its pages are Markdown files
in `antsible/web/guide/`.

> **Install Podman before you share a server.** With it, every run is a container of its
> project's environment that sees only its own files; without it, runs are plain processes of
> Antsible's user and can read what that user can, the vault's master key included. Keep the
> key in systemd's credentials either way (encrypted at rest; see `deploy/antsible.service`).
> See `docs/SECURITY.md`, section 5.

## How it works

- A callback plugin records each run to `~/.local/share/antsible/runs/<run>/`.
- `serve` reads those folders and shows the page. It can stay running between playbooks.
- `ordered.log` is written to the run's folder when the run ends or is interrupted.

Your normal terminal output is unchanged.

## Install

On the control node (Python 3.10 or newer, nothing else to install), copy this project
somewhere and add to `ansible.cfg`:

```ini
[defaults]
callback_plugins  = /path/to/antsible/antsible/callback_plugins
callbacks_enabled = antsible
# ansible-core 2.21 and newer leave out module arguments unless this is set:
inject_invocation = True
```

## Run

As the same user that runs playbooks (recorded files are readable only by that user):

```bash
cd /path/to/antsible && python3 -m antsible serve
```

Runs that use credentials hand them over in a folder in memory, under `$XDG_RUNTIME_DIR` (a tmpfs),
and are refused without one, so secrets never touch the disk. A desktop session and a systemd
service both have one; `deploy/antsible.service` is a ready unit, with the master key in an
encrypted systemd credential.

With Podman (rootless is fine), runs happen in containers built from each project's environment
(Library, Environments); the first run of an environment builds it. A server that itself runs in
a container may need `ANTSIBLE_CONTAINER_NETWORK=host` for its runs to reach the network.

Then open `http://<control node>:8765/`. The server listens on every interface by default;
use `--host 127.0.0.1` to keep it local, `--port` to change the port. Anyone who can reach it
can read runs until sign-in is turned on.

## Sign-in

Off until configured. Open **Server settings** over HTTPS, or as `localhost` on the server itself,
and enter the setup code the server prints when it starts. PAM, LDAP and OpenID Connect can be
used together. The **Setup guide** page covers HTTPS, access rules, Authentik, Keycloak,
Authelia, Entra ID, Google, Okta, Active Directory, FreeIPA and OpenLDAP.

| Method         | Needs on the server |
|----------------|---------------------|
| PAM            | Nothing more |
| LDAP           | `python3-ldap` (or `pip install .[ldap]`) |
| OpenID Connect | `python3-jwt` and `python3-cryptography` (or `pip install .[oidc]`) |

Settings, including the LDAP password and OIDC client secret, are kept in
`~/.config/antsible/settings.json`, readable only by the user running the server. If they
become unusable the server refuses to start rather than opening up.

For a run that was killed outright, rebuild its log with
`python3 -m antsible log <run>`.

## Organizations and config

Everything that defines who may do what lives in small YAML files in
`~/.config/antsible/antsible.d/` (beside `settings.json`). Without that folder, Antsible works
as before: everyone allowed to sign in sees every run.

```
antsible.d/
  instance.yml                     name, default_organization (optional)
  orgs/<org>/org.yml               name, members, teams, grants
  orgs/<org>/projects/<p>/project.yml   name, owner, and repository (git and branch, or
                                   path), or repositories: several such, by name
  orgs/<org>/credentials.yml       credentials: kind and where each secret lives
```

```yaml
# orgs/web-team/org.yml
name: Web team
members:
  - ldap:@web
teams:
  web-ops:
    - pam:sam
grants:
  - to: team:web-ops
    can: run          # view, use, run, edit or admin; each includes the ones before it
    on: project:Website
```

- **Organizations are separate:** each has its own projects, people and runs, and nothing in
  one can name or see another. People switch between theirs at the top of the page bar.
- **Runs belong to an organization** when `ANTSIBLE_ORGANIZATION` (and optionally
  `ANTSIBLE_PROJECT`) is set in the environment of `ansible-playbook`. Runs that name none go to
  `default_organization`, or are shown only to administrators.
- **Files are checked** when they change, without a restart. Problems appear on the **Configurations**
  page beside their line, with a suggestion where one is close; an organization with problems
  keeps its last good version.
- Runs of every organization execute as the same system user, so organizations are separated
  in Antsible but not yet on disk. See `docs/SECURITY.md`.
- The activity log is kept in `~/.local/state/antsible/` (`--state-dir`).

## Pages

- **Home** (`/`): what is running and how far along, what needs looking at (runs in the last
  day with hosts in trouble or interrupted, and config problems), and recently finished runs.
- **Runs**: every run in the organization, found by playbook, project and state. A run opens
  on its own page (`run.html#<run>`), and its full log from there.
- **Launch**: templates and workflows in their groups (folders), to run, make and edit; the
  template wizard, the workflow builder, surveys and presets.
- **Projects**, **Inventory** (every host, filtered and combined inventories, a hosts editor),
  **Library** (Galaxy), **Artifacts**, **Credentials** (credential types, linked fields),
  **Schedules**.
- **People** (who can do what, and why; and every account, for server administrators).
- **Admin**: **Server settings** (sign-in, email, HTTPS) and **Configurations** (every config
  file, and the instance's organizations and retention). **Settings**: **Colors** and
  **Profile** (your password, accents, editor and panels). And the **Guide**. The page bar lists
  the pages still to come, dimmed.

## Reading the page

- The **log** is the main view. Choosing a box in the task map goes to its lines; choosing a
  line opens its **Result**. Headings fold.
- The **task map** has a lane for each host: slim beside the log, wide above it for many hosts,
  and bars when even that does not fit. Choose a host's name to see it alone.
- **Now** shows what each host is doing, with an arch for its place among the tasks seen so far.
  Above 12 hosts, hosts on the same task share a line.
- **Needs attention** collects failures, unreachable hosts, and tasks much slower than on
  other hosts. Failures a host carried on from are dimmed.
- **Colors** (in the bar at the left) has 21 schemes, each dark and light. The choice is kept
  in that browser.
- Most areas fold away (the arrows, **Filters**, **Hide**); the headline and log stay. The choice is
  kept in that browser. Results open beside the log, and a finished run opens at its first failure.
- **Latest output** shows the last line each host printed. Ansible reports output when a task
  or loop item finishes, so it does not change in the middle of one.
- **Follow** keeps the view at the bottom at all times. Scrolling up or opening a task turns it
  off, as does opening a finished run at its failure.
- **Log** opens the run as text with a download button. *Order* switches between playbook
  order and as it happened, which is how Ansible prints free mode.
- **Skipped** brings back skipped rows and tasks every host skipped.

## Secrets

Data is masked before it is written, so files, page, search, and log never hold the
original. If masking fails, the content is withheld.

| Layer    | What it masks |
|----------|---------------|
| `no_log` | Ansible removes the output; debug lines for these tasks are never recorded |
| Keys     | Values under names such as `password`, `token`, `api_key`, `secret_id` |
| Values   | Vault-encrypted values, private prompts, password variables, also base64, URL-quoted and JSON-escaped |
| Patterns | Private keys, bearer tokens, URLs with passwords, `--password x`, common token formats |

What it cannot recognize: a secret under an innocent name that is not in a vault and does
not look like a credential, secrets shorter than four characters, and a password typed at
`--ask-pass` or `--ask-become-pass` if a task prints it. Use `no_log: true` for those, or:

```ini
[callback_antsible]
extra_secret_keys     = door_code, license
extra_secret_patterns = EMP-\d+
safe_keys             = token_count
capture_debug         = True
```

## Layout

| Where | What |
|---|---|
| `antsible/server.py`, `cli.py` | The web server and the `antsible-server` command |
| `antsible/routes/` | The API, one module per area (`credentials.py`, `launch.py`, `runs.py`, …) |
| `antsible/access.py` | The one access check every route goes through |
| `antsible/auth/` | Sign-in (local accounts, PAM, LDAP, OIDC), sessions, settings, API tokens |
| `antsible/config/` | Reading, checking, watching and editing `antsible.d/`, and its history |
| `antsible/running/` | Launching: commands, containers, private folders, the queue and the runner |
| `antsible/vault/` | The secret store, sealed with the master key |
| `antsible/callback_plugins/` | The Ansible callback that records each run as events |
| `antsible/lookup_plugins/` | Lookups playbooks use (`antsible_artifact`) |
| `antsible/redaction.py`, `ansible_vault_values.py`, `probes.py` | Masking secrets, and noticing guesses at them |
| `antsible/events.py`, `runs.py`, `run_model.py`, `ordering.py`, `log_writer.py` | Event files, the folder of runs, events to tasks in playbook order, the text log |
| `antsible/workflow_engine.py`, `scheduler.py`, `notifications.py` | Workflows, schedules, and emails and webhooks |
| `antsible/web/` | The pages: plain HTML, CSS and JavaScript modules with no build step |
| `antsible/web/guide/` | The Guide, as Markdown |
| `deploy/` | The systemd unit |
| `docs/SECURITY.md` | The security model; `docs/reviews/` holds dated reviews and audits |
| `tests/`, `tests/web/` | Python tests (run in `tests/Containerfile`) and web tests (Node) |
| `tools/codemirror/` | Rebuilds the bundled code editor from pinned versions |

`run_model.py` knows nothing about the web, so a terminal front end can read it directly.

## Test

```bash
podman build --build-arg ANSIBLE_VERSION=2.21.7 -t antsible-test:2.21 -f tests/Containerfile tests
podman run --rm --init -v "$PWD":/work:ro,z antsible-test:2.21 pytest -q -p no:cacheprovider
podman run --rm -v "$PWD":/work:ro,z antsible-test:2.21 sh -c 'ruff check --no-cache . && mypy --cache-dir=/tmp/m'
node --test tests/web/*.test.mjs
```

Test files are named for what they test: `test_<module>.py` for one module, with its package
path joined by underscores (`routes/credentials.py` is tested in `test_routes_credentials.py`), and
`test_<feature>.py` for a feature that spans several (`test_real_ansible.py`,
`test_route_access.py`). Web tests are `tests/web/<module>.test.mjs`.

Style: PEP 8 with aligned columns (no formatter), Ruff, mypy; JavaScript and CSS are plain
files with no build step.

## Licence

Antsible is free software under the GNU Affero General Public License, version 3 or (at your
option) any later version: see `LICENSE`. Running a changed version as a service for others
means offering them its source too. The bundled fonts (`antsible/web/fonts/OFL.txt`) and
CodeMirror (`antsible/web/vendor/codemirror-LICENSES.txt`) keep their own licences.
