<p align="center"><img src="docs/images/logo.svg" alt="Antsible" width="330"></p>

<p align="center"><b>Run Ansible playbooks for a team, with a web page that stays readable.</b></p>

Antsible is a small, self-hosted front end for Ansible, in the spirit of AWX: organizations,
projects, templates with surveys and presets, workflows with approvals, schedules, inventories,
credentials, a Galaxy library, an artifact server, and people with grants. It aims to be the
version of that idea you can read end to end: plain ansible-core underneath, a Python standard
library server, plain HTML pages, and no database for anything you would want to edit.

![Home: what needs you, what is running, what is coming up](docs/images/home.jpg)

## What it is trying to do

### Your configuration is files

Everything you set up lives in plain YAML under `/etc/antsible`: each organization is a folder,
and in it each project, template, workflow, schedule, inventory and credential is a file you can
read, diff, `grep`, back up, or keep in Git.

- **The pages only write those files.** Every form turns into a file change, and Save shows
  that change in plain words, with the diff a click away, before anything is written. What the
  pages cannot express, **Edit as text** opens in an editor that checks the file as you type and
  shows the config reference beside it.
- **Hand edits count.** Change a file over SSH or from a Git checkout and Antsible picks it up
  without a restart; a file that would not load is reported with its line, and the last good
  version keeps working.
- **History is kept.** Each change made from the pages is recorded with who made it, and a file's
  history can be read and restored.
- **Ansible's own files stay Ansible's.** Playbooks, inventories, `group_vars` and `host_vars`
  are ordinary files that `ansible-playbook` can use without Antsible. Antsible's own inventory
  features (hosts added by hand, groups by pattern, if/then rules) are written as an Ansible YAML
  inventory and a `constructed` plugin config, not as something only Antsible understands.

![The config is a folder of files](docs/images/config-files.jpg)

![A form edit, shown as the file change it makes, before saving](docs/images/review-change.png)

### A run you can read, even when hosts run freely

A run's page follows it live: what each host is doing now, what needs attention, a map of tasks
by host, and where the time went. Secrets are masked before anything is written.

The log is shown in **playbook order** by default: each host's result sits under the task it
belongs to, in the order the playbook runs them. That matters most with `strategy: free` (or
`host_pinned`), where every host goes at its own pace and Ansible's own output interleaves tasks
from different hosts into something hard to follow. Antsible regroups it as the results arrive,
so a free-running run reads like a linear one. **As it happened** shows the raw arrival order when
you want it.

| Playbook order (the default) | As it happened |
|---|---|
| ![A free-strategy run in playbook order](docs/images/run-playbook-order.jpg) | ![The same run in arrival order](docs/images/run-as-it-happened.jpg) |

Both are the same run of a `strategy: free` play: on the right, tasks from different hosts
alternate as they finished; on the left, each task's results are together.

### An artifact server beside the runs

- **Files runs leave behind** are kept with each run, checksummed, and offered on its page.
- **Versioned files for runs**: upload installers or bundles to a project (`name` + `version`,
  never overwritten), and playbooks fetch them with the `antsible_artifact` lookup
  (`lookup('antsible_artifact', 'installer', version='1.2.0')`, or the newest without a version).
  Each version shows when it was last read and which templates use it.
- **Public artifacts**: files tied to no project, each version with a long random link that
  downloads it without signing in, from the local network only; links can be replaced at any
  time.

![Artifacts: versioned files a project's runs can read](docs/images/artifacts.jpg)

### Safe by default

HTTPS and sign-in are on from the first start, with local accounts, PAM, LDAP or OpenID Connect.
With Podman installed, every run is a container that sees only its own files, built from an
environment you define. Credentials live in Antsible's vault (or 1Password) and reach a run only
as it needs them. Approvals, per-organization grants, API tokens with their own scope, and an
activity log come with it. `docs/SECURITY.md` says what is protected and how.

## Install and run

Install a package (it makes the `antsible` user and starts a systemd service as that user), or
run from this source with Python 3.10 or newer and ansible-core:

```bash
sudo apt install ./antsible_0.10.0_all.deb               # Ubuntu 24.04, Debian 13
sudo dnf install ./antsible-0.10.0-1.fc43.noarch.rpm     # Fedora, RHEL / AlmaLinux / Rocky 9 and 10
python3 -m antsible serve                               # from source
```

`packaging/build.py deb` or `rpm` builds the packages in a container. Then open
`https://<server>:8765/` and sign in with the one-time setup code the server writes to its log
(`journalctl -u antsible`); that code works only until an administrator exists. Later, to get
back in, run `sudo antsible-server setup-code` on the server for a code that works once, for
15 minutes. Install Podman before you share a server: with it, every run is a container that
sees only its own files.

Full documentation is in the Guide (in the app at `/guide`, source in `antsible/web/guide/`). It
covers installing, running, sign-in, configuration, credentials, reading a run, and the layout of
the source.

## Test

```bash
podman build --build-arg ANSIBLE_VERSION=2.21.7 -t antsible-test:2.21 -f tests/Containerfile tests
podman run --rm --init -v "$PWD":/work:ro,z antsible-test:2.21 pytest -q -p no:cacheprovider
podman run --rm -v "$PWD":/work:ro,z antsible-test:2.21 sh -c 'ruff check --no-cache . && mypy --cache-dir=/tmp/m'
node --test tests/web/*.test.mjs
```

## Licence

Antsible is free software under the GNU Affero General Public License, version 3 or (at your
option) any later version: see `LICENSE`. Running a changed version as a service for others
means offering them its source too. The bundled fonts (`antsible/web/fonts/OFL.txt`) and
CodeMirror (`antsible/web/vendor/codemirror-LICENSES.txt`) keep their own licences.
