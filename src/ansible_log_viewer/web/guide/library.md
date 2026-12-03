# The library

The library holds the Ansible collections an organization uses, from Galaxy, at pinned
versions. It is `library.yml`:

```yaml
collections:
  community.general: { version: 9.5.0 }
```

## Adding a collection

On the Library page, search Galaxy (by words, or a full name such as `community.docker`). Each
result shows its newest version, what it needs, and whether it is signed; **Add** writes it into
`library.yml` after showing the change. **Install** fetches it, with what it depends on, into the
organization's own folder; the page shows how the install went. Installing needs the
organization's admin level, since collections run as code during runs.

## Using collections

A project ticks the collections it uses (in its form, or `collections:` in `project.yml`). Each
run gets a collections folder holding just those; the project's own `collections/` folder comes
first, so a project can always carry its own copy.

## Signatures and exact versions

Each collection shows whether Galaxy has a signature for its version (**Unsigned** when it has
none). To take only signed ones, set `require_signatures: true` in the organization's
`library.yml`: unsigned versions are then refused. To check the signatures themselves, an
instance administrator sets `galaxy_keyring: /etc/antsible/galaxy.kbx` (a GnuPG keyring of the
signing keys) in `instance.yml`; installs are then checked against it (**Signature checked**).

An install records every collection it put in place, with its exact version (**With …**).
Installing it again installs exactly that set, without working out dependencies afresh, so a
library does not change under its runs.
