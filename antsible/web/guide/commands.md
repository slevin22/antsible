# Commands

Antsible has its own versions of Ansible's commands. Each takes exactly the arguments its
Ansible command takes, and runs that command with Antsible's features: an ordered log, secrets
masked, and the run recorded so the Runs page can show it.

| Antsible | Short | Runs |
|---|---|---|
| `antsible-playbook` | `ant-playbook` | `ansible-playbook` |
| `antsible` | — | `ansible` (ad hoc) |
| `antsible-inventory` | `ant-inventory` | `ansible-inventory` |
| `antsible-galaxy` | `ant-galaxy` | `ansible-galaxy` |
| `antsible-vault` | `ant-vault` | `ansible-vault` |
| `antsible-config` | `ant-config` | `ansible-config` |
| `antsible-doc` | `ant-doc` | `ansible-doc` |
| `antsible-pull` | `ant-pull` | `ansible-pull` |
| `antsible-console` | `ant-console` | `ansible-console` |

There is no bare `ant`: that is Apache Ant's command.

```bash
ant-playbook -i inventories/production site.yml --limit web --check
```

## Where runs go

By default runs are recorded in `~/.local/share/ansible-log-viewer/runs`. To see them on a
server's Runs page, record them where that server reads runs (its `--run-dir`), and say which
organization and project they belong to:

```bash
export ANTSIBLE_RUN_DIR=/srv/antsible/runs
export ANTSIBLE_ORGANIZATION=web
export ANTSIBLE_PROJECT=site
ant-playbook -i inventory.ini site.yml
```

A run with no organization is shown only to server administrators.

## The same as Antsible's own runs

When Antsible runs a template it gives Ansible the same setup these commands do (the same
callback, plugins and recording), then adds what only its own runs have: keys from the vault,
the project's `ansible.cfg` through the allowlist, and a container. So a run reads the same in
the log whichever way it was started. Your own callbacks and plugin paths still apply; Antsible's
come first.
