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
it, and to see which templates run it. Tick several and choose **Make templates** to open Auto
interpret with only those playbooks ticked.

On the Projects table, tick several and choose **Sync**, **Clone** or **Delete**. A clone
copies only `project.yml`, not the templates, workflows or schedules. Deleting removes each
project with its templates, workflows and schedules; repositories are not touched.

## Readmes

A playbook can have a readme: a Markdown file beside it with the same name (`site.yml` →
`site.md`). One without its own shows the `README.md` of the folder it is in, labelled as the
folder's. The readme shows on the playbook's page here and on its templates' pages on Launch,
short until **Show all** is chosen, rendered as the Guide is (no HTML; links only to the web or
within the readme).

**Edit readme** (or **Add a readme**, which writes `site.md` beside the playbook) changes it in
the editor, where the project's files are a folder on the server, for those who may change the
project. In a project from Git it is read only: change it in the repository, then sync.

## Auto interpret

**Auto interpret** on a project's page (for those who may edit it) makes many templates and
inventories at once, in three steps:

1. **Playbooks.** Each ticked playbook becomes a template, named after its first play (or its
   file) with a file name to match; both can be changed in the row. Playbooks a template already
   runs are marked **Has a template** and left unticked.
2. **Inventories.** Each ticked inventory file becomes an inventory of its own that reads it from
   the project (`source:`), named after the project and the file. Files an inventory already
   reads are left unticked.
3. **What each template uses.** Its inventory: the only one that reads this project's files, or
   else the one whose file sits nearest the playbook; when none does, it says so, and one can
   be chosen. And its survey: each variable the playbook uses in `{{ }}` but does not set itself
   becomes a required text question, ticked to keep.

The variables are found by reading the playbook's text, not by running Ansible. Variables it
sets (`vars:`, `vars_prompt:`, `set_fact:`, `register:`, `loop_var:`), Ansible's own
(`inventory_hostname`, `ansible_*`, `hostvars`, `groups`, `item`…) and those given a `default`
or tested with `is defined` are left out. Bare names in `when:` are not seen, and variables that
`group_vars/`, `host_vars/`, `vars_files`, roles or the inventory set are offered anyway:
untick them.

**Save** writes every template and inventory together; **Review the change** shows them first. A
name or file name already in use, or the same in two rows, is refused before anything is saved,
with the reason at the row.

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
**Layout** on the project's page scans it and shows where its playbooks, roles, collections and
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
