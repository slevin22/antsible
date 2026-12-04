# Antsible

Antsible runs Ansible playbooks for a team, in the spirit of AWX, and shows every run in a web page.
It has organizations, projects, templates with surveys and presets, workflows, schedules,
inventories, credentials, a Galaxy library, artifacts, and people with grants. Everything is set
in plain text files in `/etc/antsible`, and every page only writes those files, showing the change
first. It works with plain ansible-core, and can also record runs you start yourself with
`ants-playbook`.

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
15 minutes. HTTPS and sign-in are on by default. Install Podman before you share a
server: with it, every run is a container that sees only its own files.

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
