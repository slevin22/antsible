# Ansible Log Viewer

Watch `ansible-playbook` runs in a web page. Results are grouped under their task even in
free mode, and each run ends with a log in playbook order. Works with plain ansible-core.

## How it works

- A callback plugin records each run to `~/.local/share/ansible-log-viewer/runs/<run>/`.
- `serve` reads those folders and shows the page. It can stay running between playbooks.
- `ordered.log` is written to the run's folder when the run ends or is interrupted.

Your normal terminal output is unchanged.

## Install

On the control node (Python 3.10 or newer, nothing else to install), copy this project
somewhere and add to `ansible.cfg`:

```ini
[defaults]
callback_plugins  = /path/to/ansible_log_viewer/src/ansible_log_viewer/callback_plugins
callbacks_enabled = log_viewer
# ansible-core 2.21 and newer leave out module arguments unless this is set:
inject_invocation = True
```

## Run

As the same user that runs playbooks (recorded files are readable only by that user):

```bash
cd /path/to/ansible_log_viewer/src && python3 -m ansible_log_viewer serve
```

Then open `http://<control node>:8765/`. The server listens on every interface by default
and has no login; use `--host 127.0.0.1` to keep it local, `--port` to change the port.

For a run that was killed outright, rebuild its log with
`python3 -m ansible_log_viewer log <run>`.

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
[callback_log_viewer]
extra_secret_keys     = door_code, license
extra_secret_patterns = EMP-\d+
safe_keys             = token_count
capture_debug         = True
```

## Layout

| Module | Purpose |
|--------|---------|
| `callback_plugins/log_viewer.py` | Ansible callbacks to events |
| `redaction.py`, `vault_secrets.py` | Find and mask secrets |
| `debug_capture.py` | Record -vvv messages without a verbose terminal |
| `events.py`, `runs.py` | Event files and the folder of runs |
| `model.py`, `ordering.py` | Events to grouped tasks in playbook order |
| `log_writer.py` | Ordered text log |
| `views.py`, `server.py`, `web/` | Web page |

`model.py` knows nothing about the web, so a terminal front end can read it directly.

## Test

```bash
podman build --build-arg ANSIBLE_VERSION=2.21.7 -t alv-test:2.21 -f tests/Containerfile tests
podman run --rm --init -v "$PWD":/work:ro,z alv-test:2.21 pytest -q -p no:cacheprovider
podman run --rm -v "$PWD":/work:ro,z alv-test:2.21 sh -c 'ruff check --no-cache . && mypy --cache-dir=/tmp/m'
```

Style: PEP 8 with aligned columns (no formatter), Ruff, mypy; JavaScript and CSS are plain
files with no build step.
