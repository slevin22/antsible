# Config files

The config folder, `antsible.d/`, holds everything Antsible is set up with. Every file here can
be edited in the pages or by hand; a file with a problem never replaces the last good one, and
Configurations shows each problem on its line.

```
/etc/antsible/                 the server's configuration folder (--config-dir)
  settings.json                the server's own settings, from Server settings
  examples/                    an example of every file below; never read
  antsible.d/
    instance.yml               name, default organization, retention, secret integrations,
                               template defaults
    preferences/<method>/<name>.yml   each person's panels and accents
    orgs/<org>/
      org.yml                  people, teams, grants, accent
      credentials.yml          credentials
      credentials.d/<name>.yml credentials, one per file
      credential-types/<type>.yml  credential types
      library.yml              collections
      environments/<name>.yml  execution environments
      schedules/<name>.yml     inventory reads
      shared/                  pieces shared within the organization
      inventories/<name>/
        inventory.yml          the inventory and its sources
        hosts/                 its own hosts and variables (hosts.yml, group_vars/, host_vars/)
        groups.yml, rules.yml  hosts added by hand and groups; pattern groups and rules
      projects/<project>/
        project.yml
        templates/<group>/<template>.yml  (or <template>.d/)
        workflows/<group>/<workflow>.yml  (or <workflow>.d/)
        schedules/<group>/<schedule>.yml
```

## Every setting

[Config file reference](config-reference.md) lists every kind of file, and every setting each one
takes, with its values and default; it also covers the server's own `settings.json`.

Antsible comes with a complete example of each kind of file, laid out as `antsible.d/` is, with
one organization called `example`. Every setting appears in them, set or commented out with a
word on what it does. When the server first starts they are copied to `examples/` beside
`antsible.d/` (`/etc/antsible/examples/` on a server installed from a package), where nothing
reads them, so they can be read or copied from; a later start leaves that folder as it is.

In the pages, **Start from an example** on any new template, workflow, project, schedule,
inventory, credential, credential type, environment or organization opens the code editor with
the example in it, and with what the form already holds filled in. The file name above the text
follows the example's `name:` as you change it, until you type a file name yourself. Every editor
of a file that has an example also offers **Start from the example**, which puts the example in
place of the text; Undo brings the text back.

## How files are read

YAML is read safely: no anchors or aliases, no tags, no repeated keys, up to 256 KiB and 32
levels deep; `yes`, `no` and `on` stay text. (Ansible's own files in an inventory's `hosts/`
folder are read by Ansible, and may use anchors.)

## History

The config folder is a Git repository of its own. Every change made in the pages is committed at
once, as the person who made it, with only the files it touched; a change made by hand is
committed when Antsible notices it, as *Changed outside Antsible*. On Configurations, **History**
lists a file's versions (who, when, what, and its old name if it moved), shows the change
between any two, and **Restore** opens the editor with an older version's text, to review and
save like any other change. Each version can be read only through its own file, so a file you
cannot see stays hidden in the history too. The history stays on the server; nothing is pushed
anywhere.
