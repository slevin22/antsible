# The source

Where things are in Antsible's source, for anyone changing it.

| Where | What |
|---|---|
| `antsible/server.py`, `cli.py` | The web server and the `antsible-server` command |
| `antsible/routes/` | The API, one module per area (`credentials.py`, `launch.py`, `runs.py`, …) |
| `antsible/access.py` | The one access check every route goes through |
| `antsible/auth/` | Sign-in (local accounts, PAM, LDAP, OIDC), sessions, settings, API tokens |
| `antsible/config/` | Reading, checking, watching and editing `antsible.d/`, and its history |
| `antsible/running/` | Launching: commands, containers, private folders, the queue and the runner |
| `antsible/vault/` | The credential store, sealed with the master key |
| `antsible/callback_plugins/` | The Ansible callback that records each run as events |
| `antsible/lookup_plugins/` | Lookups playbooks use (`antsible_artifact`) |
| `antsible/redaction.py`, `ansible_vault_values.py`, `probes.py` | Masking secrets, and noticing guesses at them |
| `antsible/events.py`, `runs.py`, `run_model.py`, `ordering.py`, `log_writer.py` | Event files, the folder of runs, events to tasks in playbook order, the text log |
| `antsible/workflow_engine.py`, `scheduler.py`, `notifications.py` | Workflows, schedules, and emails and webhooks |
| `antsible/web/` | The pages: plain HTML, CSS and JavaScript modules with no build step |
| `antsible/web/guide/` | The Guide, as Markdown, listed in `contents.md` |
| `packaging/` | The packages and the systemd unit |
| `docs/SECURITY.md` | The security model; `docs/reviews/` holds dated reviews and audits |
| `tests/`, `tests/web/` | Python tests (run in `tests/Containerfile`) and web tests (Node) |
| `tools/codemirror/` | Rebuilds the bundled code editor from pinned versions |

`run_model.py` knows nothing about the web, so a terminal front end can read it directly.

## Tests

```bash
podman build --build-arg ANSIBLE_VERSION=2.21.7 -t antsible-test:2.21 -f tests/Containerfile tests
podman run --rm --init -v "$PWD":/work:ro,z antsible-test:2.21 pytest -q -p no:cacheprovider
podman run --rm -v "$PWD":/work:ro,z antsible-test:2.21 sh -c 'ruff check --no-cache . && mypy --cache-dir=/tmp/m'
node --test tests/web/*.test.mjs
```

Test files are named for what they test: `test_<module>.py` for one module, with its package path
joined by underscores (`routes/credentials.py` is tested in `test_routes_credentials.py`), and
`test_<feature>.py` for a feature that spans several (`test_real_ansible.py`,
`test_route_access.py`). Web tests are `tests/web/<module>.test.mjs`.

## Style

PEP 8 with aligned columns (no formatter), Ruff and mypy. JavaScript and CSS are plain files with
no build step.
