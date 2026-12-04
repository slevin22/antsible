# The library

The library holds the Ansible collections an organization uses, from Galaxy, at pinned
versions. It is `library.yml`:

```yaml
collections:
  community.general:
    version: 9.5.0
```

## Adding a collection

On the Environments page, **Collections**, search Galaxy (by words, or a full name such as `community.docker`). Each
result shows its newest version, what it needs, and whether it is signed; **Add** writes it into
`library.yml` after showing the change. **Install** fetches it, with what it depends on, into the
organization's own folder; the page shows how the install went. Installing needs the
organization's admin level, since collections run as code during runs.

## Using collections

A project ticks the collections it uses (in its form, or `collections:` in `project.yml`). Each
run gets a collections folder holding just those; the project's own `collections/` folder comes
first, so a project can always carry its own copy.

A collection can also be built into an environment's image by hand: **Add to environment…** on
the Collections tab (for those who may change environments) lists the environments that do not
have it yet, and adds it to the chosen one's `collections:` after showing the change. Every run
in that environment then has it, whether or not its project ticks it. **In environments** shows
where each collection is built in; a collection still in an environment or ticked by a project
cannot be removed from the library: **Remove** then lists the projects and environments using
it, each a link to its page. Tick collections in the table to **Install** (or reinstall) or
**Remove** them together; the removal goes in one change to `library.yml`, and while any of them
is still used, it lists what uses each and removes none.

## Signatures and exact versions

Each collection shows whether Galaxy has a signature for its version (**Unsigned** when it has
none). To take only signed ones, set `require_signatures: true` in the organization's
`library.yml`: unsigned versions are then refused. To check the signatures themselves, an
instance administrator sets `galaxy_keyring: /etc/antsible/galaxy.kbx` (a GnuPG keyring of the
signing keys) in `instance.yml`; installs are then checked against it (**Signature checked**).

An install records every collection it put in place, with its exact version (**With …**).
Installing it again installs exactly that set, without working out dependencies afresh, so a
library does not change under its runs.

## Environments

An environment is what a project's runs have installed: an ansible-core release, the image it
starts from, collections from the library, and Python and system packages. Each is a file,
`environments/<name>.yml`, changed with its form or as text (organization administrators); a
project chooses one under **Runs in** (the built-in **Default** otherwise).

- **Build** makes its container image, in the background, with a build log. The image is named
  by a hash of everything in it, so an unchanged environment is never built again. A run whose
  environment is not built yet is refused with a message, and its build starts.
- Collections bring the Python packages they say they need, listed as *needed by* them.
- **Check packages** works out every Python package it would get, without building, and shows
  each conflict: who wants what, with **Pin** (a version that satisfies the others, when one
  exists), **Drop it**, **Move it…** (to another environment) or **Keep it** (noted in the file).
- **Test** runs the built image: its Ansible, collections, packages, and pip's own check.

Tick environments in the table to **Build**, **Test**, **Clone** or **Delete** several at once.
Builds start in the background. The built-in Default cannot be cloned or deleted until it has a
file of its own, and a project that still names an environment stops its deletion.

## Python packages

Every package the environments install, once, with where and why. **Look up** finds a package on
PyPI by its exact name, with its versions, size and the Python it needs, and adds it to an
environment, as a file change you review.
