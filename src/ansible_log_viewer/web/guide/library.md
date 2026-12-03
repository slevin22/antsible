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
