# Changelog

All notable changes to Antsible are recorded here.

## [Unreleased]

### Security

- A workflow's webhook step may name only a credential its writer may use, and must be https
  when it carries one. Before, an editor of one project could have any token credential sent
  to an address of their choosing.
- Runs no longer have the organization's `known_hosts` to write. Each gets a copy; the server
  takes only new hosts' keys from it afterwards, and reads and writes its own file refusing
  links. Before, a playbook could plant a link there and have Forget write over another file.
- The packages write Podman's settings for the `antsible` user as that user. Before, root
  wrote them in the service user's own folder, following links.
- Filtering an inventory (`from:` with `limit:`, or a source with a limit) runs Ansible in the
  read's or run's container, like everything else. Before, it ran on the server, so an
  inventory script in a project's repository could run as the service user.

### Added

- A template may choose its plays' strategy (Strategy in its defaults; `strategy: free`): each
  host at its own pace, for plays that name none of their own.
- Each organization keeps the SSH host keys its runs meet: recorded the first time, refused when
  changed. Credentials, Known hosts lists them with Forget for its administrators, and a run
  refused for a changed key links there from the host's line.
- Runs and the selection check use each inventory source as last read, as AWX does, reading it
  first only when never read or older than the inventory's new cache timeout (`cache_minutes`,
  in its settings; empty reads only when asked, 0 before every run).
- Launch says which environment a template's project runs in, linked, with Edit to change it
  (environments.html#environments/<name>/edit opens its form).
- An inventory's page shows the read's output live, line by line, in a foldable Read output
  panel at the bottom; afterwards it shows the last read's.
- Inventories list the library collections their dynamic sources' plugins need
  (`collections:`, ticked in the inventory form); reading the inventory and every run using it get
  them.
- The Default environment also installs the Python packages its organization's inventories'
  collections declare, and environments are built again when a library install finishes.
- The packages add the `antsible` user to `dialout`, so runs outside containers can open serial
  devices; the container image does the same for devices passed in with `--device`.
- The packages say, after installing, where to open Antsible and where to find the setup code.
- A setup code leads straight to making the first administrator account, which is then signed in.
- New local accounts are made with their password, and Edit can set a new one.
- An Administrator box and column on People, Accounts.
- A fresh install's sign-in page leads with the setup code, and Home lists the way to a first
  run (Get started) until there is one.
- Making the first administrator also lets local accounts sign in (`local:*` in Who may view);
  People, Accounts flags an account the access rules keep out.
- Folder and file names fill in from a new item's Name; a refused form points at the field.
- An organization's Members and grants search the server's local accounts by name.
- **Connect 1Password** on the Credentials page: paste a service account's token, which is
  tried, named in `credentials.yml` and kept in the vault; **Test** lists the vaults it reads,
  and a credential kept in 1Password picks its vault, item and field from lists.
- The OpenID Connect settings show the redirect address to register with the provider.
- The container image includes 1Password's `op` (from 1Password's repository, its key checked by
  fingerprint); the packages recommend `1password-cli`, which comes with them where 1Password's
  repository is added.
- A first start makes a real organization, `default`, so there is always one to work in.
- A playbook's view in Projects has Make a template, which opens a new template's form with
  that project and playbook chosen and a name made from the playbook's.
- Environments that runs and inventory reads will use are built in the background as soon
  as the server starts or the config names a new one, not on the first run that needs them.
- An inventory can have several named sources (`sources:` in `inventory.yml`): its own folders
  or files (hosts, a dynamic source's file), files in projects, and other inventories, limited
  or not. Runs get them all, merged as Ansible merges several `--inventory`. The Inventory page
  reads each source alone or all together, shows each one's last read, host count and error,
  and which sources each host came from; New and Edit inventory add, remove and reorder
  sources; a schedule's `source:` reads just one. Inventories written with `source:`, `from:`,
  `combine:` or none of them still load, as one source each, and the form keeps them in that
  form while they have one source.
- Each read of an inventory's source is a run in Runs (*Read <inventory>: <source>*), whose log
  says what was read, what was found and what Ansible warned about; **Output** beside a source
  opens its last one. A read that fails shows as *Failed*.
- **Edit file** beside an inventory's source opens the file it reads: its own files in the code
  or hosts editor, and a project's file where the project's files are a folder on the server
  (a Git project's are changed in the repository, as the page explains).
- A new inventory is read as soon as it is saved, and a source when its file is changed;
  sources never read say **Read hosts**, and a read in progress says so instead of "No hosts".
- Where a project's inventory file is chosen, the files in it that look like inventories (INI
  included) are offered.
- The schedule form links to making a template when its project has none, starts new schedules
  at *day at 02:00*, and shows the preview of the rule last typed.

### Changed

- The sign-in page puts the single sign-on button below the username and password.
- Server settings' Access rules, an organization's members and grants, and the Guide's rule
  table show a single sign-on example (oidc:sam, oidc:@ops) beside the others.
- On a run's page, Follow keeps the task map at its newest task as well as the log at its end;
  scrolling the map back stops following, as scrolling the log does.
- Saving an inventory, or a file it reads, no longer reads it at once: Read again does, or a run
  past the cache timeout.
- The selection check on Launch runs only from its Run selection check button (it reads the
  inventory, which may call a cloud's API), for up to two minutes; a change to the values says
  its answer is out of date. Launching no longer checks again first.
- Every form's Review and save goes straight to the review, then Save: the environment form and
  its buttons, the instance settings, a new organization and adding to the library no longer stop
  in the code editor first.
- On Environments, the built-in Default's Make it your own is now Customize, and the side panel
  starts as wide as its table.
- Sign-in works over plain HTTP, with a warning on the sign-in page (HTTPS stays the default).
- No change asks for a sign-in from the last 15 minutes any more; API tokens still cannot change
  grants, make tokens or webhook secrets, or change sign-in settings.
- The instance's own settings (`instance.yml`) are the Antsible settings tab of Server settings.
- Names under `.localhost` count as this machine, for plain-HTTP addresses.
- Links to the Guide read Help, not How?
- A new project's Folder name sits beside its Name.
- Organizations have their own page under Oversight, no longer part of Configurations, Instance.
- The Library page is now Environments: environments first, with the library they are built from
  (Collections, Python packages) beside them.
- Instance administrators enter every organization, as its administrator, whether or not
  its `org.yml` lists them; an API token still keeps to its own grants.
- Config folders the server makes are 0750, so the antsible group may read the config; upgrades
  open folders older releases made 0700.

### Fixed

- Runs using an inventory as last read get the variables Ansible gives from its files again.
  The saved copy holds only what the source itself says; its `group_vars/` and `host_vars/` are
  read beside it, ranked as before. Before, they were folded into the copy and ranked lower (a
  playbook's `group_vars/all.yml` could win over the inventory's `group_vars/web.yml`). The
  Inventory page shows Ansible's own answer for several sources together, too.
- A source changed since its last read (another file, project or limit) is read again before a
  run, rather than its old hosts used; a source Ansible cannot parse is a failed read on
  ansible-core 2.16 as on 2.21; an inventory with no sources is refused rather than run with
  none.
- One inventory read that fails to write no longer leaves the other sources "syncing" and its
  run "running"; a read that ends after the inventory changed keeps sources added meanwhile.

- Pages no longer offer what saving would refuse: New project, New schedule, Launch's New…
  (templates, workflows, groups) and Config's Edit appear only for those who may save them, and
  forms offer only projects and targets they may write; a view-only person no longer fills in a
  form to be refused at the end. Pages ask api/config/writable, the rule saving uses.
- Runs could not keep an SSH connection open for reuse: its socket's path, under the run's deep
  private home, was longer than a socket's may be ("too long for Unix domain socket"). Runs now
  keep those sockets in a short folder of their own.
- A run at the most detail (-vvvv) has ssh say how it connects (ssh -vvv: the keys it offers, what
  the host answers) again; ansible-core 2.19 made that a setting of its own.
- A 1Password reference may have spaces (an SSH key item's field is "private key"), and an SSH
  credential's private key is read from 1Password in OpenSSH's format, which ssh-add always reads.
- Collections built into an environment were readable only by root inside its image, so runs and
  selection checks (which run as the antsible user) could not find them; they are now readable
  by all, and every environment is built again once.
- In an LXC, an environment's Test (and other containers with no network) failed to start:
  the package checked whether root could set sysctls, which it can there, instead of whether the
  system is a container. Test now says Podman's error when an image cannot be checked.
- A filtered inventory keeps Ansible's unsafe markings (it was written through Ansible's YAML
  output, which drops them).
- Runs, selection checks and inventory reads see the collections built into their environment:
  the collections path Antsible sets left out Ansible's own place for them, where environments
  install them.
- When Ansible takes too long (a selection check, an inventory read), the message says how long
  it was given and what Ansible said last, not only that it took too long.
- When Ansible fails, the selection check and other previews say its error line and where it
  points, not the last line of its file excerpt ("^ column 3"); and upgrades let the antsible
  group into config folders made 0760 by hand.
- Editing an environment (Default once customized, say) no longer clears its file name and
  refuses to save; an existing environment's file name is kept.
- A source Ansible cannot parse at all (a plugin missing a Python package, say) is a failed
  read with Ansible's reason, not "0 hosts" marked as read; and the read output scrolls inside
  its panel.
- Containers' output (an inventory read's variables, a run's output) no longer also goes to the
  system journal; and in an LXC, containers with a network of their own no longer fail to start
  over sysctls. The package keeps its Podman settings file up to date.
- A credential's Kept in could not be set to 1Password, a file or an environment variable in
  the form; it went back to the vault.
- Launch offered no project when making a first template.
- A form that rewrites a file keeps the comments at its top.
- Switching a repository's Kind keeps what was typed; hosts keep one order at launch.
- **Schedule reads…** on the Inventory page opens the new read's form again.
- The New… menu on Launch and Credentials opened clipped by its panel, its items out of
  sight; it is now a popover under its button.
- Opening a page while signed out (from a bookmark, say) leads to sign-in and then back to that
  page, with its tab; single sign-on returns there too. Before, Home, Runs and run logs, and
  any address with a tab, went Home.
- The ⋯ menu of an account was clipped by the table and could not be used.
- The Accounts tab no longer overflows its panel, and "Signed in now" is no longer squeezed.
- Saving into an organization that does not exist yet (as on a fresh install, before any is
  made) says to make one first, instead of that its `org.yml` cannot be opened; a missing file
  is called missing.
- In an unprivileged container (a Proxmox LXC, say) the package gives the antsible user
  sub-IDs that exist there, so rootless Podman can build and run; builds that failed before a
  restart are tried again.
- Where there is no `/dev/net/tun` (an LXC, often) the package has builds and runs use the
  server's network, so environment builds can reach their mirrors; apt in a build no longer
  switches to a user that a short ID range lacks.
- Podman, for the antsible user, manages cgroups itself, since the service has no systemd
  user session to ask; container builds and runs failed with "Interactive authentication
  required".
- A project read from a folder that is not there says so ("Folder not found"), rather than
  asking for a sync that folder projects do not have.

## [0.9.0] - 2026-12-03

### Added

- Runs page with a live log, lines grouped by task, and a task map for many hosts.
- Organizations, each with its own projects, templates, schedules, inventories and people.
- Templates with surveys and presets, and a Launch page that checks selections before a run.
- Workflows with steps, conditions, switches, approvals and notifications.
- Schedules that run on time, written as readable or cron rules in any timezone.
- Inventories read in the background, with an Inventory page and a hosts editor.
- Credentials for passwords and SSH keys, with custom credential types and linked fields.
- Galaxy library of collections for each organization.
- Artifacts kept from runs, and versioned files for runs.
- People and grants, with local accounts, password resets and email.
- Sign-in through local accounts, PAM, LDAP or OpenID Connect.
- HTTPS on by default, with a one-time setup code written to the server log.
- Configuration as plain text files under /etc/antsible, with its history kept in Git.
- Pages that only write those config files, showing each change before it is saved.
- `antsible-*` and `ants-*` commands that record runs started from the terminal.
- Colour schemes, with Professional as the default and a custom accent per organization.
- The Guide, a built-in documentation wiki at `/guide`.
- Webhooks and API tokens for launching templates and workflows from other tools.
- `.deb` and `.rpm` packages that create the `antsible` user and start a systemd service as it.
- A container image that runs as a non-root user, with its master key from a secret.

### Security

- The vault's master key can be sealed with systemd-creds, so it decrypts only on that host.
- Secrets are masked in run logs and change summaries.
- Runs execute in rootless Podman containers that see only their own files, if Podman is used.
- Sign-in attempts, launches and vault writes are rate limited per account and per person.
- Sessions end after two hours without use by default.
- Changing access rules or sign-in settings needs a recent sign-in.
- Fetches refuse any address that is not globally routable.
- Webhook replays are refused.
- Sign-in takes the same time whether or not an account exists.
