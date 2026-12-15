# Inventories

An inventory says which hosts there are. Each is a folder `inventories/<name>/` with an
`inventory.yml` for Antsible, and usually a `hosts/` folder that is Ansible's own inventory folder.

## Sources

An inventory has one or more **sources**, in order. Each has a name and is one of:

| Source | In `sources:` | Hosts come from |
|---|---|---|
| Its own hosts or source file | `files: hosts` | a folder or file in the inventory's folder: hosts.yml, group_vars/, host_vars/, or a dynamic source's file such as `cloud/aws_ec2.yml` |
| A file in a project | `project:` and `path:` | a file in a project's repository, kept up to date by its sync |
| Another inventory | `inventory: datacenter` | that inventory's hosts; with `limit: "web:&prod"`, just those matching a host pattern |
| Rules | `rules: rules.yml` | no hosts of its own: groups and variables worked out from the hosts of the sources before it (see [Groups and rules](#groups-and-rules)) |

A run gets every source, one `--inventory` each in this order, and Ansible merges them: a host or
group in several sources is one host or group, and where two sources set the same variable the
later one wins (a host's own variables still beat its groups').

```yaml
# inventories/datacenter/inventory.yml
name: Datacenter
sources:
  - name: Racks
    files: hosts
  - name: Cloud
    files: cloud/aws_ec2.yml
  - name: CMDB export
    project: website
    path: inventory/prod.yml
credentials:
  - cloud-token
```

**New inventory** and **Edit inventory** add sources (**Add a source**), remove them, and move
them **Up** and **Down**; each source's name and kind are set on its card.

### Inventories written with one source

An `inventory.yml` written before sources existed keeps working, read as its one source:

| `inventory.yml` | Read as |
|---|---|
| `name:` only | a source `Hosts` with `files: hosts` |
| `source:` with `project` and `path` | a source `Project file` reading that file |
| `from: datacenter` and `limit: "web:&prod"` | a source `datacenter` with that `inventory` and `limit` |
| `combine:` and a list of inventories | one source per inventory, each named after it |

The form writes these short forms back whenever the sources are exactly one of them (so such a
file is left as it was), and `sources:` otherwise.

`credentials:` gives a dynamic source the credentials it needs (a cloud API token, say): they
reach whatever reads the inventory, as they reach a run.

`collections:` names the library collections its dynamic sources' plugins come from, such as
`community.proxmox` for a `community.proxmox.proxmox` plugin file. Reading the inventory, and every
run that uses it, gets them, whatever environment it runs in. Inventories are read in the
Default environment, which also installs the Python packages those collections declare
(`proxmoxer`, say), and is built again once they are installed; a package a collection does not
declare goes in Default by hand (**Customize**).

```yaml
collections:
  - community.proxmox
```

## Hosts, groups and variables

**Edit hosts** changes hosts, the groups they are in, groups inside groups, and variables for
each. Hosts and groups are kept in `hosts.yml`; variables you add go in `group_vars/<group>.yml`
and `host_vars/<host>.yml`, and variables already written in `hosts.yml` stay there. **Add
several** takes one host per line, or a range such as `web[01:20]`.

To change one host, choose it in the hosts table and press **Edit** beside the inventory in the
host panel: its name, its groups (type a new name to make a group) and its own variables, saved
to the same files as Edit hosts. Renaming it moves its `host_vars/` file too. Saving reads that
source again at once, so the panel shows the host as changed. **Edit** is there for a host from
a folder of the inventory's own, for those who may edit the inventory. A host a dynamic source
in that folder finds keeps its name and groups from the source; only its own variables can
change, in `host_vars/<host>.yml`, and saving never lists it in `hosts.yml`.

## Changing a source's file

**Edit file** beside a source opens the file it reads. A file of the inventory's own (a dynamic
source's settings, say) opens in the code editor and a folder in the hosts editor, both saved
into the config as any change is. A project's file opens in the code editor too, checked (YAML
must read) and shown line by line before it is saved, for those who may change the project,
but only when the project's files are a folder on the server: a Git repository's files are a
copy that its next sync replaces, so they are changed in the repository and synced. Saving
reads the source again.

Where a project's file is chosen (a source here, or a template's *Inventory file*), the files
in the project that look like inventories are offered: INI files, files named `hosts` or
`inventory`, files in an `inventory/` or `inventories/` folder, and YAML starting with `all:` or
`plugin:`. Any other path can still be typed.

## Dynamic sources

A dynamic source is a plugin config file, such as `aws_ec2.yml`, edited as text: in `hosts/`, read
with the hosts there, or as a source of its own (`files: cloud/aws_ec2.yml`), read by itself.
**Add a dynamic source** starts one from an example. The `constructed` plugin, for instance,
makes groups from variables:

```yaml
plugin: ansible.builtin.constructed
strict: false
use_vars_plugins: true
keyed_groups:
  - key: tier
    prefix: tier
```

## Groups and rules

**Groups** (on an inventory you may change) groups hosts and sets variables without writing
Ansible's files by hand. It has three tabs, and **Save** writes them all at once (**Review the
change** shows each file's change first). Both files it writes are ordinary Ansible files in the
inventory's folder, added as its last two sources, so `ansible-inventory -i` reads them without
Antsible.

- **Hosts** lists the inventory's hosts as last read, searchable and filterable by group and
  variable like any table. Tick hosts (**Select all shown** ticks every one the filters leave)
  and **Add to group…** puts them in a group, new or existing. **Add hosts** takes one host per
  line, each optionally followed by variables: `web9 ansible_host=10.0.0.9 tier=front`. These
  go in `groups.yml` (source *Groups*), an inventory file in Ansible's YAML format.
- **Pattern groups** makes a group of every host whose name matches a pattern: a *glob* such as
  `web*` or `db-[0-9]?` (the whole name must match), or a *regex* (matched from the start of the
  name, as Ansible's `match` test does). The hosts each one matches now are shown as you type.
- **Rules** are *If … then …* rows: if a variable (or the host name) equals, matches, contains,
  is defined, is not defined, is less than or greater than a value, then set a variable to a
  value, or add the host to a group. When several rules set one variable, the lowest one that
  applies wins; a host no rule applies to keeps its value.

Pattern groups and rules are kept in `rules.yml` (source *Rules*), a config for Ansible's
`constructed` plugin, which works on the hosts of the sources before it, so it is always after
them:

```yaml
plugin: ansible.builtin.constructed
strict: false
groups:
  # glob: web*
  webs: inventory_hostname is match('^web.*$')
  production: (env == 'prod')
compose:
  role: ('front' if (inventory_hostname is match('^web')) else role)
```

Rules add groups and variables; they cannot take a host out. To leave hosts out, make another
inventory with this one as its source and a host pattern under **Matching** (such as
`all:!retired`).

### Rules as text

**Edit as text** opens `rules.yml` in the code editor; **Back to the builder** returns while the
text is still in the shapes the builder writes, and otherwise it stays text. Each group's
condition and each variable's value is a Jinja expression, held to an allowlist that is checked
when the file is saved and again every time it is read or run:

- variable names (not starting with `_`), text in quotes, numbers, `true`, `false`, `none`, and
  lists of those;
- `==`, `!=`, `<`, `<=`, `>`, `>=`, `in`, `not in`, `and`, `or`, `not`, `x if c else y`, and
  brackets for grouping;
- `is` and `is not` with the tests `defined`, `undefined`, `match`, `search`, `regex`,
  `equalto`, `none`, `string`, `number`, `version`;
- `|` with the filters `default` (`d`), `lower`, `upper`, `trim`, `int`, `float`, `string`,
  `length`, `regex_replace`, `regex_search`, `replace`, `split`, `join`, `first`, `last`, `bool`;
- square brackets with a name in quotes or a number: `hostvars['web1']['tier']`.

Anything else is refused: `.` attributes, `__`, calling anything (`lookup(...)`, `query`,
`range(...)`), `{{ }}` and `{% %}`. The file may hold only `plugin`, `strict`, `groups`,
`compose`, `keyed_groups`, `leading_separator` and `use_vars_plugins`. The builder writes
`use_vars_plugins: true`, so rules see the variables in `group_vars/` and `host_vars/` files
beside the sources as well as those the sources set; with `false` they see only the latter.

Why not Python? A Python function would run on the server, and whoever can write one could do
anything the server can: read its secrets, reach other organizations' hosts. That is the same as
giving every inventory editor a shell. Jinja expressions on an allowlist say everything an
if/then rule needs, and Ansible works them out itself.

## Reading an inventory

Reading a source runs `ansible-inventory` on it with the inventory's credentials and keeps its
hosts, groups and variables for the page (as AWX's inventory update does). Under **Sources**, each
source shows when it was last read, how many hosts it gave, or why it could not be read; **Read
again** beside one reads just that source, and **Read all again** (**Read again** for an
inventory of one source) reads each in turn. A source that cannot be read keeps the hosts it gave
last, and the inventory says it failed until it is read again.

On the Inventories table, tick several and choose **Read again**, **Clone** (copies each with its
hosts, groups, rules and sources, under a new name) or **Delete**; each acts only on those you may
read, edit or delete. Ticked hosts can be copied as text, but not deleted: hosts are data.

**Read output**, at the bottom of the inventory, shows what Ansible says while a source is read,
line by line, and afterwards the last read's output (each read is also a run on the Runs page).
It starts folded, below the hosts table; open it with its title.

The inventory's hosts are its sources' last listings merged as Ansible merges them. With more
than one source, the hosts table has a **Sources** column and filter, and a chosen host says which
sources it came from.

Runs, and the selection check on Launch, use each source as it was last read, as AWX does, rather
than reading it again (running a cloud's plugin, say) every time. A source never read is read
first. **Cache timeout (minutes)** in the inventory's settings has them read it again first once
the last read is older than that: empty (the default) reads only when you ask, or on a schedule;
`0` reads before every run. Saving the inventory, or a file it reads, reads nothing. If such a read fails, the run stops and says why, rather than using
hosts it was told to read again.

```yaml
cache_minutes: 60
```

A new inventory is read as soon as it is saved, and a source as soon as its file is changed
here. Until a source has been read, its button says **Read hosts**. **Output** beside a source
opens its last read, which is a run of its own in Runs: what was read, what was found, and what
Ansible warned about.

A schedule reads an inventory with `read:`; add `source:` to read only one of its sources (in the
form: **Sources**, *All of them* or one).

## All hosts

**All hosts** lists every host in every inventory once, by name. Choose one to see each
inventory it is in, with its groups and variables there. Both tables filter by words, inventory,
group, a variable (`tier`, or `tier=production`), and hosts in several inventories, and sort by
any column. Variables that look like secrets, and vault-encrypted values, are never shown.

## Using inventories in templates

In a template, choose *Inventories from the Inventory page* and tick one or more. In the file:

```yaml
inventories:
  - prod-web
```

## A host's page

**Open its page** (beside a host chosen on the Inventory page, or **Host page** on a result in a
run) shows one host: its latest result per template, the runs that reached it, the facts last
gathered from it, and each inventory it is in with its groups and variables (likely secrets
hidden). Only a few facts are kept (system, kernel, addresses, memory, processors and the like);
facts that can hold secrets, such as the environment, are never saved.
