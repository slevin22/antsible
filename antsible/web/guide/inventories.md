# Inventories

An inventory says which hosts there are. Each is a folder `inventories/<name>/` with an
`inventory.yml` for Antsible, and a `hosts/` folder that is Ansible's own inventory folder.

## Kinds

| Kind | `inventory.yml` | Hosts come from |
|---|---|---|
| Its own hosts | `name:` only | `hosts/`: hosts.yml, group_vars/, host_vars/, and dynamic source files |
| From a project | `source:` with `project` and `path` | a file in a project's repository |
| Filtered | `from: datacenter` and `limit: "web:&prod"` | the hosts of another inventory matching a host pattern |
| Combined | `combine:` and a list of inventories | several inventories as one, as Ansible merges them |

```yaml
# inventories/from-site/inventory.yml
name: From the site
source:
  project: website
  path: inventory/prod.yml
```

```yaml
# inventories/everything/inventory.yml
name: Everything
combine:
  - datacenter
  - cloud
credentials:
  - cloud-token
```

`credentials:` gives a dynamic source the credentials it needs (a cloud API token, say): they
reach whatever reads the inventory, as they reach a run.

## Hosts, groups and variables

**Edit hosts** changes hosts, the groups they are in, groups inside groups, and variables for
each. Hosts and groups are kept in `hosts.yml`; variables you add go in `group_vars/<group>.yml`
and `host_vars/<host>.yml`, and variables already written in `hosts.yml` stay there. **Add
several** takes one host per line, or a range such as `web[01:20]`.

## Dynamic sources

A dynamic source is a plugin config file in `hosts/`, such as `aws_ec2.yml`, edited as text.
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

## Reading an inventory

**Read again** runs `ansible-inventory` with the inventory's credentials and keeps its hosts, groups
and variables for the page (as AWX's inventory update does). Runs never use this copy; they read
their inventories afresh each time.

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
