# Security audit, 2026-12-04

A read-only audit of the code against `docs/SECURITY.md`, section by section, and beyond it.
It follows the audit of 2026-12-03 and looks hardest at what changed since: sign-in without the
15-minute rule, sign-in over plain HTTP, the setup code and local accounts, 1Password from the
Credentials page, and inventory sources.

## Summary

| Severity | Count |
|---|---|
| Critical | 0 new (the known gap, runs without Podman, is still stated in the product) |
| High | 4 |
| Medium | 5 |
| Low | 9 |
| Info | 6 |

| # | Finding | Severity | Where |
|---|---|---|---|
| H1 | Filtered inventories run `ansible-inventory` on the server, outside the container | High | `antsible/inventories.py:238-253` |
| H2 | A run can make the server write through a link in the `known_hosts` folder | High | `antsible/running/runner.py:259`, `antsible/known_hosts.py:124-127` |
| H3 | A workflow's webhook step sends any token credential to a host its editor chooses | High | `antsible/reach.py:97`, `antsible/notifications.py:278` |
| H4 | The package's post-install script, as root, writes and chowns through links in a folder the service user owns | High | `packaging/post-install.sh:134-138`, `:184-188` |
| M1 | A viewer's regular expression can stall the whole server | Medium | `antsible/search.py:36`, `antsible/server.py:548`, `:615` |
| M2 | With Podman, credential types' secret environment variables are on podman's command line | Medium | `antsible/running/containers.py:127-128` |
| M3 | An API token's scope is not applied where a route checks membership or a name instead of a level | Medium | `antsible/routes/orgs.py:126`, `antsible/routes/workflows.py:262`, `antsible/routes/known_hosts.py:30` |
| M4 | The setup code never expires, and now replaces any local account's password | Medium | `antsible/auth/service.py:297-325`, `:379-381` |
| M5 | A run can rewrite the record that says whose run it is | Medium | `antsible/runs.py:239`, `antsible/server.py:583` |
| L1 | Editing a source's file writes any existing file in a folder project | Low | `antsible/routes/inventories.py:221-242`, `:305-341` |
| L2 | Organization-wide editors can browse 1Password with the organization's token, without a limit | Low | `antsible/routes/credentials.py:209` |
| L3 | Redaction gaps: inventory reads, secrets holding `{{`, the SSH passphrase file | Low | `antsible/inventory_runs.py:68`, `antsible/redaction.py:204`, `antsible/handoff.py:313-320` |
| L4 | A limit written in a template or an inventory source may start with `@` or `-` | Low | `antsible/config/survey.py:424`, `antsible/config/kinds.py:320` |
| L5 | Two smaller link races in the install scripts | Low | `packaging/post-install.sh:76`, `packaging/first-install.sh:50-65` |
| L6 | The systemd units are weaker than `SECURITY.md` says | Low | `packaging/antsible.service`, `deploy/antsible.service`, `docs/SECURITY.md:164` |
| L7 | Previews start Ansible for any viewer, outside the queue | Low | `antsible/routes/launch.py:367`, `antsible/server.py:144` |
| L8 | Container image: the master key's copy may land on disk; pins by tag | Low | `packaging/container/Containerfile:86`, `packaging/container/entrypoint.sh:19` |
| L9 | Dependencies are not pinned as section 11 says | Low | `pyproject.toml:12`, `tools/codemirror/build.sh:11` |
| I1 | The Guide's markdown link filter and its `DOMParser` | Info | `antsible/web/markdown.js:25`, `antsible/web/guide.js:62` |
| I2 | `SECURITY.md` still says secrets travel over HTTPS only | Info | `docs/SECURITY.md` sections 2.4 and 6 |
| I3 | Known hosts are listed for every member | Info | `antsible/routes/known_hosts.py:30-38` |
| I4 | Deeply nested YAML raises an error nothing catches | Info | `antsible/routes/inventories.py:72`, `antsible/projects.py:110` |
| I5 | Fetcher and environment denylist edge cases | Info | `antsible/fetcher.py:74-77`, `antsible/config/kinds.py:176` |
| I6 | The service user is in `dialout`; containers have no memory limit and run with `label=disable` | Info | `packaging/sysusers.conf:5`, `antsible/running/containers.py:131` |

## How

- I read `SECURITY.md`, yesterday's audit and the review decisions, then the code: `server.py`
  and its `READS` and `CHANGES` tables, every route module's access checks, `access.py`,
  `auth/`, `config/edits.py`, `reach.py`, and the new inventory, project and 1Password code
  in full.
- Three separate reviews ran beside mine, each given only the code and `SECURITY.md`: the web
  pages; packaging, TLS and hardening; runs, the sandbox, handoff and the fetcher. I read the
  code behind each of their High and Medium findings before keeping it.
- Nothing was run: no server, no Ansible, no Podman. Every finding is from reading the code
  path end to end. Where a step could not be confirmed that way it is marked **unconfirmed**.
- Line numbers are as of commit `7bd4139`.

## High

### H1. Filtered inventories run `ansible-inventory` on the server, outside the container

**Severity: High.** With Podman, code from a project's repository runs as the service user,
which can read the master key. This is the gap containers were built to close.

**Where.** `antsible/inventories.py:238-253` (`_filtered` calls `run_bounded` directly). It is
reached from `antsible/running/listings.py:224-227`, before the command is wrapped at
`listings.py:242`, and from `antsible/running/preparation.py` (`inventories`) before a run's
`wrap`.

**Scenario.** An inventory has a source `inventory: A` with a `limit`. A's source is a file in
a project (a Git repository). Someone who can push to that repository commits an executable
file, or a YAML file naming an inventory plugin, at that path. Anyone with `run` on the
filtered inventory presses Read again (`POST /api/inventories/sync`), or a schedule reads it.
`list_inventory` asks for the paths with `use_saved=False`, so `_filtered` starts
`ansible-inventory --list --export --limit … --inventory <the repository's file>` on the
server. Ansible's script plugin runs the file as the service user, with the inventory's
credentials in its environment. Runs are less exposed, since they filter the saved listings.

**Fix.** Never start Ansible outside `wrap()`. Either filter the saved listing in Python (the
listing is already kept as JSON), or build the filter command and run it through the same
sandbox as the read. Refuse to start any Ansible command unsandboxed when Podman is present.

### H2. A run can make the server write through a link in the `known_hosts` folder

**Severity: High.** A playbook in a container can overwrite any file the service user can
write, such as another organization's `org.yml` or `instance.yml`, once an administrator
presses Forget.

**Where.** `antsible/running/runner.py:258-259` mounts the organization's `known_hosts` folder
read-write in every run's container. `antsible/known_hosts.py:124-127` then writes
`known_hosts.tmp` with `write_text` and `os.chmod`, both of which follow links.
`known_hosts.py:100` and `:118` read `known_hosts` following links.

**Scenario.** A template editor's playbook, inside its container, makes `known_hosts.tmp` a
link to `/etc/antsible/antsible.d/orgs/other/org.yml` and fills `known_hosts` with the text
it wants written, plus one line for a host with a wrong key. A later run fails on that host
and links to Known hosts. An organization administrator presses Forget
(`POST /api/known-hosts/forget`). The server writes every other line to the link's target:
the playbook's text, as the service user, outside the container. The same folder lets a
playbook delete recorded keys, which is meant to be for administrators. Making `known_hosts`
itself a link lets `GET /api/known-hosts` show the first fields of each line of a server file.

**Fix.** Do not share the folder. Give each run a copy of `known_hosts` in its private folder,
and after the run have the server merge in new lines that parse as host keys. Write the
temporary file with `tempfile.mkstemp` (or `O_EXCL | O_NOFOLLOW`) and read with `O_NOFOLLOW`.

### H3. A workflow's webhook step sends any token credential to a host its editor chooses

**Severity: High.** Credential theft at project-edit level, with one save and one launch.

**Where.** `antsible/reach.py:97` checks only `run` steps; `credential.use` is checked only
for templates (`reach.py:76-80`). The token is read at `antsible/notifications.py:278`
(`runner.token_of`, `antsible/running/runner.py:382-396`) and sent at `notifications.py:230`.
`antsible/config/workflows.py:253` also allows `http://` addresses.

**Scenario.** A person with `edit` on one project, and no grant on the credential
`deploy-token`, saves a workflow with the step
`webhook: {url: https://their-host/x, credential: deploy-token}` through
`POST /api/config/save`. `refusals()` finds nothing to refuse. They launch the workflow
(`POST /api/workflow/launch`). Their host receives `Authorization: Bearer <the token>`. The
fetcher's check passes, since the host is public.

**Fix.** In `refusals`, require `credential.use` on each credential a webhook step newly
names, as for templates. Check again in `call_out` against the person who launched the
workflow. Refuse `http://` when a step carries a credential.

### H4. The post-install script writes and chowns through links, as root

**Severity: High.** The service user becomes root at the next package upgrade. The service
user is what a playbook is when runs are not in containers, and what H1 and H2 reach.

**Where.** `packaging/post-install.sh:184-188` (`podman_settings`) and `:134-138`. Both run
as root on every install and upgrade where Podman is present.

**Scenario.** `/var/lib/antsible/.config/containers/` belongs to the antsible user. That user
removes `containers.conf` and makes it a link to a file that does not exist yet, such as
`/etc/systemd/system/antsible.service.d/zz.conf`. At the next upgrade `[ -e ]` at line 173 is
false for the dangling link, so root's `printf … > "$CONTAINERS_CONF"` creates the target,
and `chown antsible:antsible` (which follows links) gives it to the antsible user. That user
then writes `User=root` and an `ExecStartPre=` into the drop-in, and the upgrade's restart
runs it. `install -d` at line 184 follows a link at `.config` the same way.

**Fix.** Write these files as the user: `runuser -u antsible -- sh -c '…'`. Or keep them
root-owned under `/usr/share/antsible` and point `CONTAINERS_CONF` and
`CONTAINERS_STORAGE_CONF` at them in the unit. If root must write there: refuse when any part
of the path is a link, write a temporary file and `mv -T`, and use `chown -h`.

## Medium

### M1. A viewer's regular expression can stall the whole server

**Severity: Medium.** One request from the lowest level of access stops every page for
everyone, for as long as the pattern takes.

**Where.** `antsible/search.py:32-39` compiles a pattern of up to 500 characters with no time
limit. `antsible/server.py:548-549` passes `regex=1` from the query, and `server.py:612-615`
runs the search while holding the run's lock.

**Scenario.** Anyone who may view one run asks
`GET /api/runs/<id>/search?regex=1&q=(.*a){25}`. Python's `re` backtracks for hours on any
long line and holds the interpreter lock, so no other thread answers.

**Fix.** Search with regular expressions in the browser only (the page already has the
lines), or run the server's search in a separate process with a deadline and a cap on the
text searched. Refuse nested quantifiers if the feature stays as it is.

### M2. With Podman, credential types' secret environment variables are on podman's command line

**Severity: Medium.** Any local user can read `/proc/<pid>/cmdline`. Section 3 says secrets
are never in argv.

**Where.** `antsible/running/containers.py:127-128` builds `--env NAME=VALUE` for every
variable, and `handoff.env` holds what credential types inject (`antsible/handoff.py`,
through `antsible/running/commands.py`). Used for runs, previews and inventory reads.

**Scenario.** An organization has a credential type that sets `AWS_SECRET_ACCESS_KEY`. While
a run or inventory read goes, any local account runs `ps -ef` and reads the key from the
`podman run` line.

**Fix.** Pass `--env NAME` with no value and put the value in podman's own environment, or
write an `--env-file` in the run's private folder (0600, in memory) and remove it once the
container has started. Add the `/proc` check from yesterday's audit to the tests for a
containerised run with an injected variable.

### M3. An API token's scope is not applied where a route checks membership or a name

**Severity: Medium.** A token made at `view`, or for one template, can approve workflow
steps; a token for one organization reads from another. Section 1.2 says a token never acts
beyond its own grants.

**Where.** `antsible/routes/orgs.py:126-132` (`member_of`) asks only whether the person is a
member; the scope is applied only inside `access.level_on` (`antsible/access.py:141-157`).
Routes that then decide by something other than `allows` skip it:

- `antsible/routes/workflows.py:254-266` (`_may_answer`): approvers are matched by name
  (`is_named`, line 262). `POST /api/approvals/decide` with a `view` token of a named
  approver approves the step. `CHANGES` lists this route as `approver`.
- `antsible/routes/known_hosts.py:30-38`: `GET /api/known-hosts?org=B` with a token made for
  organization A, whose person is also a member of B, returns B's hosts and key fingerprints.
- `GET /api/orgs` lists every organization the person belongs to.

**Scenario.** A CI job holds a token made at `view` for one template. The token leaks. Its
finder approves a waiting production deploy that names the token's person as approver.

**Fix.** In `member_of` (and `_organizations_for`), return nothing for an organization other
than the token's. In `_may_answer`, refuse tokens, or require the token's level to be `run` or
above on the workflow. Add both cases to `tests/test_route_access.py`.

### M4. The setup code never expires, and now replaces any local account's password

**Severity: Medium.** Anyone who can read the service's log holds a standing way to become a
server administrator. The decision of 2026-12-03 accepted the code being in the log; since
then the code does more.

**Where.** `antsible/auth/service.py:379-381` makes and logs a new code at every start and
after each use. `service.py:178-190` accepts it at any time, not only on first run.
`service.py:297-325` (`make_first_admin`) then sets the password of a named account,
existing or not, makes it an administrator, switches local accounts on and adds `local:*` to
the access rules.

**Scenario.** A member of `adm` or `systemd-journal` reads `journalctl -u antsible`, posts
the code to `/api/setup`, then posts `/api/setup/admin` with an existing administrator's
username and a new password. They are signed in as that administrator. The sound parts: 144
random bits, constant-time comparison, single use, a limit per client.

**Fix.** Once an administrator account exists, make no code at start. Give a command
(`antsible-server setup-code`), run as root or the service user, that writes a code to a 0600
file under `/run/antsible`, valid for 15 minutes. Log that a code was used, never the code.

### M5. A run can rewrite the record that says whose run it is

**Severity: Medium.** A playbook can place a forged run, with text of its choosing, in
another organization's Runs list, or hide its own run from its organization.

**Where.** A run's organization, project and inventory come from the first line of
`events.jsonl` in its run folder (`antsible/runs.py:239-243`, `antsible/server.py:580-585`,
`antsible/routes/orgs.py:60-80`). The run folder is mounted read-write in the run's
container, and without Podman the run owns it anyway.

**Scenario.** A playbook rewrites the first line of its own `events.jsonl` to name another
organization and one of its projects. That organization's people now see a run there, with
whatever "output" the playbook wrote. **Unconfirmed:** `antsible/events.py:177` opens the
file following links, so swapping it for a link to another run's file may show that run's
events; this needs the other run's id and was not tried.

**Fix.** Take organization, project and inventory from the launch record in the state folder
(which the run cannot write), or from a small file the server writes beside it. Open event
files with `O_NOFOLLOW`.

## Low

### L1. Editing a source's file writes any existing file in a folder project

**Severity: Low.** It needs `edit` on the whole organization, which already lets a person run
code of their own; what it adds is writing into a folder only instance administrators may
name.

**Where.** `antsible/routes/inventories.py:221-242` (`_project_file`) joins the source's
`path` to the repository's folder; `:305-341` writes it. `antsible/config/kinds.py:314`
(`REPOSITORY_PATH`) allows any path in the repository.

**Scenario.** An organization-wide editor adds an inventory source
`project: site, path: playbooks/deploy.yml`, then posts new text to
`/api/inventory/source-file/save`. The playbook, role or script at that path is replaced; an
executable file keeps its mode. Where two organizations' projects name the same folder on the
server, one organization's editor changes what the other runs. Yesterday's audit made
`path:` repositories administrator-only because they reach server files; this writes to them.
The checks that are there hold: the file must exist, resolve inside the folder and be reached
through no link.

**Fix.** Offer this only for files the project's scan lists as inventories
(`ProjectFiles.inventory_files`), or let instance administrators switch it on per project.
Do not keep execute bits on a file written this way.

### L2. Organization-wide editors can browse 1Password with the organization's token

**Severity: Low.** Names only, never values; but connecting 1Password and editing
`credentials.yml` are for administrators, and this is not.

**Where.** `antsible/routes/credentials.py:209` asks for `config.edit` on the organization.
The route is not in `VAULT_ROUTES` (`antsible/server.py:126`), so nothing limits it.

**Scenario.** An editor posts `/api/credentials/onepassword` with only `org`, then with
`vault`, then `item`, and lists every vault, item title and field name the service account
can read. Repeating it uses up the account's hourly reads, so runs that need 1Password fail.

**Fix.** Require `organization.admin`, add the route to the vault-write limit, and write each
use to the activity log.

### L3. Redaction gaps

**Severity: Low.** Each needs a secret to be printed by code that already holds it.

- `antsible/inventory_runs.py:68`: an inventory read's run is written with `Redactor()`,
  which knows no secrets. A plugin's warning that quotes a credential handed to the read is
  masked only if it has a known shape. Fix: give the redactor the read's secret values.
- `antsible/redaction.py:204`: a secret that contains `{{` is never learned, so never masked.
  Fix: learn it as plain text.
- `antsible/handoff.py:313-320`: an SSH key's passphrase is written to a file that stays in
  the run's private folder until the run ends, and is not given to the redactor. A playbook
  can read and print it. Fix: shred the passphrase file and helper right after `ssh-add`, and
  give the passphrase to the redactor.

### L4. A limit written in config may start with `@` or `-`

**Severity: Low.** Yesterday's fix refuses these only in values typed at launch.

**Where.** `antsible/routes/launch.py:98-118` skips values equal to the template's own;
`antsible/config/survey.py:424` (`LIMIT`) and `antsible/config/kinds.py:320` (`HOST_PATTERN`)
allow them.

**Scenario.** A template editor saves `limit: "@/etc/antsible/…"`; Ansible reads host
patterns from that file. With H1, an inventory source's limit does the same on the server.

**Fix.** Put the rule in both patterns: no leading `@` or `-`.

### L5. Two smaller link races in the install scripts

**Severity: Low.**

- `packaging/post-install.sh:76-77`: `find … -exec chmod g+rx` in a folder the antsible user
  owns; a folder swapped for a link between the test and the `chmod` gains `g+rx` elsewhere.
  Fix: `find -execdir`, or `chmod` by file descriptor.
- `packaging/first-install.sh:50-65`: the sealed key is written by root into `/etc/antsible`,
  which the antsible user owns, then `chown` and `chmod` follow a link there. **Unconfirmed**
  whether `systemd-creds` writes through a link. Fix: keep the sealed key in a root-owned
  folder (0750 `root:antsible`).

### L6. The systemd units are weaker than `SECURITY.md` says

**Severity: Low.** Defence in depth, and the document should match.

- `docs/SECURITY.md:164` says `LimitCORE=0` under systemd; neither unit sets it. (The process
  does set `RLIMIT_CORE` and `PR_SET_DUMPABLE` itself, in `antsible/hardening.py`.)
- Both units lack `ProtectHome=`, `RestrictAddressFamilies=`, `RestrictSUIDSGID=` and
  `ProtectProc=`, and use `ProtectSystem=full`, not `strict`. `NoNewPrivileges=` is left out
  on purpose, which the unit explains.
- `deploy/antsible.service` has no `ReadWritePaths=/etc/antsible`
  (`packaging/antsible.service:39` has).
- Section 2.2 says a key file is never in the config folder, but `DEFAULT_KEY_FILE` is
  `/etc/antsible/master.key` (`antsible/vault/master.py:34`) and the sealed credential is
  there too, in a folder the service can write.

**Fix.** Add `LimitCORE=0`, `ProtectHome=yes`, `RestrictSUIDSGID=yes`,
`RestrictAddressFamilies=AF_INET AF_INET6 AF_UNIX AF_NETLINK`; correct section 2.2.

### L7. Previews start Ansible for any viewer, outside the queue

**Severity: Low.**

**Where.** `antsible/server.py:144` lists `/api/launch/preview` at `view`;
`antsible/routes/launch.py:367-379` calls `runner.preview`, which hands over the template's
credentials and starts `ansible-playbook --list-hosts` (or a container). I found no
semaphore in `antsible/running/listings.py`; **unconfirmed** that nothing else caps it.

**Scenario.** A viewer posts previews in a loop; each starts a process or a container for up
to two minutes.

**Fix.** A semaphore per organization and person for previews, selection checks and survey
option commands.

### L8. Container image

**Severity: Low.**

- `packaging/container/Containerfile:86` makes `/run/antsible` in the image, so the master
  key's copy (`packaging/container/entrypoint.sh:19`) succeeds without `--tmpfs`.
  **Unconfirmed** whether the engine in use mounts `/run` in memory by default. Fix: check
  the mount's type before copying and refuse otherwise.
- The base image is pinned by tag, not digest; `pip wheel` runs without `--require-hashes`;
  `1password-cli` has no version. Its repository key is checked by fingerprint, which is
  sound.

### L9. Dependencies are not pinned as section 11 says

**Severity: Low.**

- `pyproject.toml:12` has `dependencies = []`; `cryptography` and `PyYAML` are neither named
  nor pinned there, and `debian/control` gives no versions.
- `tools/codemirror/build.sh:11-14` pins the top-level packages (`--save-exact`,
  `--ignore-scripts`) but there is no lockfile, so the packages they pull in can change
  between builds, and the built bundle has no recorded checksum.

**Fix.** Name and pin the two Python dependencies (or state the supported range and why);
commit a `package-lock.json`, build with `npm ci --ignore-scripts`, and record the bundle's
SHA-256.

## Info

- **I1.** `antsible/web/markdown.js:25` refuses addresses by `/^[a-z]+:/i`; a leading control
  character gets past it. Only bundled Guide files are rendered, and the policy blocks
  `javascript:`, so nothing reaches it today. Resolve with `new URL()` and accept only
  same-origin or `https:` before markdown is ever used for people's text.
  `antsible/web/guide.js:62` uses `DOMParser` for the Guide's own SVG files, with an element
  allowlist; section 9's "no page uses `innerHTML`" holds, and this exception should be
  written there.
- **I2.** Sign-in over plain HTTP is a decision (CHANGELOG). Over it, passwords, the session
  cookie (`antsible`, no `Secure`), credential values and a 1Password token travel in the
  clear. Section 2.4 ("over HTTPS") and section 6's cookie row should say so.
- **I3.** `GET /api/known-hosts` shows every member all host names the organization's runs
  met, whatever inventories they may view (`antsible/routes/known_hosts.py:30-38`).
- **I4.** `yaml.safe_load` at `antsible/routes/inventories.py:72` and `yaml.compose` at
  `antsible/projects.py:110` raise `RecursionError` on deeply nested text, which nothing
  catches. The request ends with a traceback in the server log and nothing leaks; catch it
  with `YAMLError`.
- **I5.** `antsible/fetcher.py:74-77`: NAT64 and 6to4 addresses that hold a private IPv4
  address count as global (matters only on networks that route them; unconfirmed).
  `RESERVED_ENV` (`antsible/config/kinds.py:176`) omits `OPENSSL_CONF`, `HTTPS_PROXY`,
  `SSLKEYLOGFILE` and `AWS_CA_BUNDLE` (administrators only). Git addresses are not checked
  for internal hosts. `urllib` is used directly for Galaxy, PyPI and OIDC, to fixed or
  administrator-set hosts.
- **I6.** The package puts the service user in `dialout` (`packaging/sysusers.conf:5`), so
  every playbook can open serial consoles. Containers have no memory limit and run with
  `label=disable` (`antsible/running/containers.py:131`).

## Earlier findings checked again

| Finding of 2026-12-03 | State now |
|---|---|
| Host header check against DNS rebinding | Holds (`server.py:305`, `known_host`) |
| Every change checks the session against the rules as they are now | Holds (`server.py:418-423`) |
| `config/link` through linked folders | Holds (`config/edits.py:287-307`) |
| `org.yml`, credentials, credential types, library need `admin` | Holds (`ORG_WIDE`, `config/edits.py:52`, `:193-195`) |
| Saves checked against the editor's own rights | Holds for templates, `run` steps and schedules; **not** for webhook steps (H3) |
| Launch values rendered as Jinja | Holds (`!unsafe`), as the runs review found |
| Project `path:`, `stored: file:`/`env:`, absolute inventory paths: instance administrators | Holds (`reach.py:66-71`, `:87-90`, `:123-132`); L1 writes into such folders |
| `ansible_` variables refused | Holds |
| Sign-in limits | Holds (`auth/sessions.py:140-157`) |
| A limit starting with `@` or `-` | Holds for typed values only (L4) |
| `O_NOFOLLOW` and link-safe cleanup | Holds where it was fixed; `known_hosts.py` was missed (H2) |
| Inventory files sent to the browser read with the YAML limits | Holds (`routes/inventories.py:188-194`) |
| Library installs need `admin` | Holds |
| Anonymous changes refused when sign-in is required | Holds |
| Runs not isolated without Podman (accepted, critical) | Still stated in section 5 and logged at start (`cli.py:166`); H1 and H2 reopen part of it with Podman |
| Setup code in the server log (accepted) | Still so; its reach has grown (M4) |

## Checked and found sound

- **The 15-minute rule's removal (3060e41).** Tokens are refused by scope where the document
  says: making tokens (`routes/tokens.py:54`), webhook secrets (`routes/webhooks.py:199`),
  `org.yml` (`config/edits.py:621-629`), sign-in settings and accounts (`server.py:411-415`,
  and `is_admin` is never true for a token, `auth/service.py:82`), deleting an organization
  (`org_removal.py:114`), secrets below `edit` (`routes/credentials.py:278-281`), browsing
  1Password (`:211`). A bad token is 401 and never falls back to the cookie
  (`server.py:311-319`).
- **Sessions.** 256-bit tokens kept as SHA-256, fixed and idle expiry, ended on password
  change, reset, disable and delete; `HttpOnly`, `SameSite=Lax`, `__Host-` and `Secure` over
  TLS. Token secrets are hashed, compared in constant time, expire, and die with the account.
- **CSRF and origin.** Every POST but webhooks needs a same-origin `Origin` and the
  `X-Antsible` header, or a bearer token (`server.py:404-410`); no GET changes state beyond
  the capped refusal log. The return address after sign-in is matched whole against the
  pages' own names, on the server and in the page; no open redirect, also through OIDC.
- **Route tables.** Each `READS` and `CHANGES` handler checks access itself; I found no route
  whose handler asks for less than its table says, apart from M3.
- **Run visibility by inventory** (`routes/orgs.py:60-80`). A read's run is shown to those
  who may view its inventory; a removed inventory falls back to the whole organization, the
  stricter side. Its weakness is M5, which is not new to inventories.
- **Config edits.** Paths are matched whole, `..` refused, links refused on every part,
  writes go through a temporary file and rename, changes are tried in a private copy.
- **Inventory `files()` and source names.** `OWN_PATH` refuses `..` and `inventory.yml`;
  files are read with the strict reader and never through a link; saved listings are 0600
  under 0700 folders, named by a hash of the source's name.
- **1Password.** No shell; the token reaches `op` only in its environment, with a throwaway
  home; references must start `op://`; vault and item names cannot start with `-`; field
  values are dropped before the reply; the cache is in memory, 45 seconds, wiped.
- **Commands.** Every `subprocess` call takes a list; no `shell=True`. The playbook follows
  `--`; tags, forks, verbosity and strategy are patterns or integers. Git: `--` before the
  address, protocols limited, no hooks, `core.symlinks=false`.
- **Sandbox.** `--cap-drop all`, `no-new-privileges`, `--userns=keep-id`; project files and
  the library read-only; an unbuilt environment refuses the run, never runs it outside.
- **Handoff.** 0600 files made with `O_EXCL`, the vault password through a one-time pipe,
  `vars.yml` all `!unsafe` and shredded at the first play, an agent per run.
- **Fetcher.** Resolves once, checks every address, connects to the checked one with the
  certificate still verified by name, no redirects, size and time caps.
- **Jinja.** The immutable sandbox with section 7's caps; no secret in its context.
- **Webhooks.** Address unknown: nothing read. Signatures compared in constant time as
  bytes; replays refused; one launch per five seconds; defaults only.
- **Web pages.** No `innerHTML`, `eval` or inline script anywhere in Antsible's own files;
  data-built links use fixed pages and `encodeURIComponent`; no secret in storage or the URL
  (the reset token arrives in the fragment and is removed at once).
- **Headers and TLS.** CSP as written, `nosniff`, `no-referrer`, `no-store`, COOP, CORP,
  HSTS over TLS; TLS 1.2 or later; the self-signed key is made 0600 in a 0700 folder.
- **Packaging.** No sudoers, polkit, setuid or setcap files; the PAM helper is an
  unprivileged subprocess with a fixed command line and the password on standard input;
  bundled wheels are checked against `SHA256SUMS`.
- **YAML.** The config loader's limits hold; PyYAML's safe loader everywhere else.

## Section 12 checklist

- [ ] Every rule marked Done is true in the code: not yet (H1, H2, M2, L6, L9, I2)
- [x] Threat model reread
- [x] Vault: unchanged; write-only API holds
- [ ] Runner: no secret in argv: not with Podman and credential-type variables (M2)
- [ ] Access: every route checked; token scope gaps (M3), webhook step (H3)
- [x] Network: Git arguments, SSRF, certificates
- [x] Config: YAML, path traversal, editor permissions (L1 noted)
- [x] Web: headers, CSP, sessions, CSRF, error messages (M1 is availability)
- [ ] Dependencies: pins (L9)
- [x] The known gaps are still stated in the product
- [x] Findings written up; fixes and decisions are next
