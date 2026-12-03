# Projects

A project is a folder `projects/<name>/` with a `project.yml` that says where its playbooks come
from. Make one with **New project** on the Projects page; change it with **Edit project**.

```yaml
name: Website
description: Public web servers and their database.
owner: team:web-ops
repository:
  git: https://git.example.com/web/website.git
  branch: main
```

## Repositories

- `git:` an `https://`, `ssh://` or `git@host:` address, and optionally a `branch`. **Sync** fetches
  it; the page shows the commit and, if it failed, git's reason.
- `path:` a folder on the server, read in place (only instance administrators may set one).

A project may have several, by name, under `repositories:`; a template then says which one its
playbook is in.

## Playbooks

After a sync, the project page lists every playbook it found, with its plays. Choose one to read
it, and to see which templates run it.

## Collections

`collections:` lists collections from the organization's [library](library.md); runs of this
project get those, and only those.

```yaml
collections:
  - community.general
```

## How long runs are kept

This keeps the project's runs for 30 days, and at most the newest 100, instead of the instance's
setting (0, or leaving one out, keeps them forever). See [Settings and retention](settings.md).

```yaml
retention:
  days: 30
  keep: 100
```

## The repository's ansible.cfg

Ansible reads a configuration Antsible writes for each run, holding the repository's
`ansible.cfg` settings that are safe for anyone's run: how plays run and what they show (forks,
timeouts, gathering, become, pipelining…). Settings that could write files, load code from
other paths or run commands on this server are left out, and each template says which (**Ignored
from ansible.cfg**); turning host key checking off is kept, with a note. An organization's
administrators may allow a setting for one project in its `project.yml`:

```yaml
ansible_cfg:
  allow:
    - defaults.log_path
```

## A repository laid out another way

Antsible looks for playbooks at the top of a repository or in `playbooks/`, and for `roles/` and
`collections/` at the top. A repository laid out another way can be used as it is, or moved.
**Layout…** on the project's page scans it and shows where its playbooks, roles, collections and
inventory files are, and what its `ansible.cfg` says, then offers:

- **Map: use it as it is.** A `layout:` on the repository in `project.yml` says where things are;
  nothing in the repository changes. Its playbooks are found there, and its runs get its roles
  and collections:

  ```yaml
  repository:
    git: https://git.example.com/ops/site.git
    layout:
      playbooks:
        - ansible
      roles:
        - ansible/roles
      collections:
        - ansible/collections
  ```

- **Adapt: move it into Antsible's layout.** The moves (playbooks into `playbooks/`, with the
  `group_vars/` and `host_vars/` beside them; the roles and collections folders to the top), as
  Git commands that make a branch, `antsible-layout`, to review and merge. Antsible does not push
  to repositories itself. Nothing is moved that would need guessing, such as two folders of roles.

Each inventory file it finds can be made an inventory read from the project, in one step.
