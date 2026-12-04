# Commands

Antsible has its own versions of Ansible's commands. Each takes exactly the arguments its
Ansible command takes, and runs that command with Antsible's features: an ordered log, secrets
masked, and the run recorded so the Runs page can show it.

| Antsible | Short | Runs |
|---|---|---|
| `antsible-playbook` | `ants-playbook` | `ansible-playbook` |
| `antsible` | — | `ansible` (ad hoc) |
| `antsible-inventory` | `ants-inventory` | `ansible-inventory` |
| `antsible-galaxy` | `ants-galaxy` | `ansible-galaxy` |
| `antsible-vault` | `ants-vault` | `ansible-vault` |
| `antsible-config` | `ants-config` | `ansible-config` |
| `antsible-doc` | `ants-doc` | `ansible-doc` |
| `antsible-pull` | `ants-pull` | `ansible-pull` |
| `antsible-console` | `ants-console` | `ansible-console` |

The short forms start with `ants-`: `ant` and `ant-*` are Apache Ant's commands.

```bash
ants-playbook -i inventories/production site.yml --limit web --check
```

## Antsible's inventories

Give one of Antsible's named inventories to `-i` as `antsible:<name>`, or
`antsible:<organization>/<name>` when several organizations have one of that name:

```bash
ants-playbook -i antsible:production site.yml --limit web
ants-playbook -i antsible:web/production -i extra.ini site.yml
```

It is read from its sources the way the server's runs read them: its own files, files in
projects kept in a folder on the server, other inventories it combines or filters, and its
rules. The run is filed under the inventory's organization unless `ANTSIBLE_ORGANIZATION` says
otherwise. This reads Antsible's configuration (`/etc/antsible`, or `ANTSIBLE_CONFIG_DIR`), so
it needs the `antsible` group. A source in a Git project cannot be read from a shell, since
those files are the server's own (the command stops and says so). A dynamic source that needs a
credential gets none from Antsible, so it finds hosts only if your own environment gives it what
it needs.

## Where runs go

On a server installed from a package, members of the `antsible` group record their runs
straight into the server's runs folder, `/var/lib/antsible-runs`, so they show on its Runs page;
add yourself with `sudo usermod -aG antsible $USER` (and sign in again). Everyone else's runs go
to their own `~/.local/share/antsible/runs`, which no server reads, and the command says so.
Members see each other's runs there (the server's own runs stay private to it) and can remove
only their own; the group can also read the configuration, so add only people trusted with
that.

Say which organization and project a run belongs to, or set another folder (a server's
`--run-dir`) with `ANTSIBLE_RUN_DIR`:

```bash
export ANTSIBLE_RUN_DIR=/srv/antsible/runs
export ANTSIBLE_ORGANIZATION=web
export ANTSIBLE_PROJECT=site
ants-playbook -i inventory.ini site.yml
```

A run with no organization is shown only to server administrators. The Runs page says who started a run from a shell
(`shell:<user>`).

## The same as Antsible's own runs

When Antsible runs a template it gives Ansible the same setup these commands do (the same
callback, plugins and recording), then adds what only its own runs have: credentials from the vault,
the project's `ansible.cfg` through the allowlist, and a container. So a run reads the same in
the log whichever way it was started. Your own callbacks and plugin paths still apply; Antsible's
come first.
