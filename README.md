<p align="center"><img src="docs/images/logo.svg" alt="Antsible" width="330"></p>

<p align="center"><b>Run Ansible playbooks for a team, with a web page that stays readable.</b></p>

> [!WARNING]
> **This is alpha software, and very vibe coded.** Most of it was written with an AI assistant,
> quickly, and things will still change and break between releases. It has been audited and
> tested, but treat it as you would any young project that holds credentials and runs commands
> on your machines: **do not expose it to the internet.** Keep it on a trusted network, behind a
> VPN if you must reach it from elsewhere, and read `docs/SECURITY.md` first.

**Ants**ible is a small, self-hosted front end for Ansible, in the spirit of AWX: templates with
surveys, workflows with approvals, schedules, inventories, credentials, a Galaxy library, an
artifact server, and organizations with grants. It runs on plain ansible-core with a Python
standard-library server and plain HTML pages.

![Home](docs/images/home.jpg)

## Goals

### Runs you can read, even when hosts run freely

A run's page follows it live: what each host is doing, what needs attention, a task map, and
where the time went. Secrets are masked before anything is written.

The log is in **playbook order**: each host's result sits under its task, in the order the
playbook runs them. With `strategy: free`, where every host goes at its own pace, Ansible's own
output interleaves tasks from different hosts; **Ants**ible regroups it as results arrive, so a
free-running play reads like a linear one. **As it happened** shows the raw order.

| Playbook order | As it happened |
|---|---|
| ![Playbook order](docs/images/run-playbook-order.jpg) | ![As it happened](docs/images/run-as-it-happened.jpg) |

The same `strategy: free` run, both ways.

### Configuration is files

Everything you set up is plain YAML under `/etc/antsible`: one folder per organization, one file
per project, template, workflow, schedule, inventory or credential. Read it, diff it, back it up,
keep it in Git.

- **The pages only write those files**, and show the change before saving.
- **Hand edits count**: a change made over SSH or from Git is picked up without a restart, and a
  file that would not load is reported with its line.
- **History is kept**, with who changed what, and any version can be restored.
- **Ansible's files stay Ansible's.** Playbooks, inventories, `group_vars` and `host_vars` work
  with `ansible-playbook` alone. Even **Ants**ible's own inventory features (hosts added by hand,
  groups by pattern, if/then rules) are written as an Ansible inventory and a `constructed`
  config.
- **A database only for what is not configuration**, if ever: run records and logs, not settings.

| The config is a folder of files | A form edit is a file change, shown before saving |
|---|---|
| ![Configurations](docs/images/config-files.jpg) | ![Review the change](docs/images/review-change.png) |

### An artifact server beside the runs

- **Files a run leaves behind** are kept with it, checksummed.
- **Versioned files for runs**: upload installers or bundles to a project, and playbooks fetch
  them with `lookup('antsible_artifact', 'installer', version='1.2.0')` (or the newest). Each
  version shows when it was last read and which templates use it.
- **Public artifacts** get a download link that works without signing in, from the local
  network only.

![Artifacts](docs/images/artifacts.jpg)

### Safe defaults, small enough to read

- HTTPS and sign-in from the first start: local accounts, PAM, LDAP or OpenID Connect.
- With Podman, every run is a container that sees only its own files, built from an
  **environment** you define (ansible-core version, collections, Python and system packages).
- Credentials stay in **Ants**ible's vault (or 1Password) and reach a run only for its length.
- Approvals, per-organization grants, scoped API tokens, and an activity log.
- No build step and few dependencies, so the whole thing can be read and audited.

### Everyday shortcuts

- **Auto interpret** turns a repository's playbooks and inventory files into templates and
  inventories in one pass.
- Inventories combine several **sources** (project files, dynamic plugins, other inventories) and
  are read on their own schedule, so runs start from a known host list.
- Every table can tick several rows to delete, clone, run or sync at once.
- `ants-playbook` runs a playbook from a shell, on **Ants**ible's inventories if you like
  (`-i antsible:production`), and records it in the Runs history (for members of the
  `antsible` group on an installed server). Launching with all of **Ants**ible's features
  from a shell is planned.

## Install and run

Install a package (it makes the `antsible` user and a systemd service), or run from source with
Python 3.10 or newer and ansible-core:

```bash
sudo apt install ./antsible_0.10.0_all.deb               # Ubuntu 24.04, Debian 13
sudo dnf install ./antsible-0.10.0-1.fc43.noarch.rpm     # Fedora, RHEL / AlmaLinux / Rocky 9 and 10
python3 -m antsible serve                               # from source
```

Open `https://<server>:8765/` and sign in with the one-time setup code from the server's log
(`journalctl -u antsible`). Later, `sudo antsible-server setup-code` gives a new one. Install
Podman before you share a server.

The Guide (in the app at `/guide`, source in `antsible/web/guide/`) covers installing, sign-in,
configuration, credentials and reading a run. `packaging/build.py deb` or `rpm` builds the
packages.

## Test

```bash
podman build --build-arg ANSIBLE_VERSION=2.21.7 -t antsible-test:2.21 -f tests/Containerfile tests
podman run --rm --init -v "$PWD":/work:ro,z antsible-test:2.21 pytest -q -p no:cacheprovider
podman run --rm -v "$PWD":/work:ro,z antsible-test:2.21 sh -c 'ruff check --no-cache . && mypy --cache-dir=/tmp/m'
node --test tests/web/*.test.mjs
```

## Licence

GNU Affero General Public License, version 3 or later (`LICENSE`): running a changed version as a
service for others means offering them its source. The bundled fonts and CodeMirror keep their
own licences (`antsible/web/fonts/OFL.txt`, `antsible/web/vendor/codemirror-LICENSES.txt`).
