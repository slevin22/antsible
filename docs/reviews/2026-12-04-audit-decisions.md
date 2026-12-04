# Decisions on the 2026-12-04 audits

The owner's answer to each unfixed finding and suggestion, asked one at a time. "Fix now" means
in the current round of work; "later" means before 1.0; "leave" means accepted as it is.

## Security (`2026-12-04-security-audit.md`)

| Finding | Decision |
|---|---|
| H1 filtered inventories run outside the container | Fix now (with the session that wrote the saved-listing code) |
| H2 known_hosts writable by runs | Fixed, `49dc324` |
| H3 webhook step sends any token credential | Fixed, `1582f4f` |
| H4 post-install writes as root through links | Fixed, `802fb01` |
| M1 a viewer's regular expression can stall the server | Fix now |
| M2 credential-type secrets on Podman's command line | Fix now |
| M3 token scope not applied to approvals and known-hosts reads | Fix now |
| M4 setup code never expires and resets any account | Fix now: the code stops working once an administrator exists (a new one only with no administrator, or on a command); and the sign-in page shows no setup-code field when there is no active code |
| M5 a run can rewrite whose run it is | Fix now |
| L1 Edit file writes any existing file in a folder project | Fix now: only files the project's scan lists as inventories; no execute bit kept |
| L2 editors can browse 1Password with the organization's token | Keep editors' access. Guard the hourly limit instead: list only when the picker is opened, keep each listing for 10 minutes with a Refresh button, and a per-person limit as a backstop |
| L3 redaction gaps (read's log, secrets with `{{`, passphrase file) | Fix all three now |
| L4 a saved limit may start with `@` or `-` | Fix now: refuse both in config (neither starts any valid host pattern; `!`, `&` and `~` are the operators) |
| L5 two link races in the install scripts | Fix now |
| L6 systemd units weaker than SECURITY.md says | Harden both units (LimitCORE=0, ProtectHome, RestrictSUIDSGID, RestrictAddressFamilies) and correct the document; service test before release |
| L7 previews start Ansible for any viewer, uncapped | Cap the rate. Never read inventory sources for a preview or selection check: use the saved listing, and work out the selection in the server for ordinary patterns; start Ansible (capped) only when a play's hosts line uses a variable or a regular expression |
| L8 container image | Now: refuse to start when /run is not in memory. At the next release build: pin the base by digest and packages by hash |
| L9 dependencies not pinned | Declare and pin: name PyYAML and cryptography with supported ranges, commit a lockfile for the editor bundle, record the bundle's checksum |

## Bug check (`2026-12-04-bug-check.md`)

Fix every open defect, server and web, without asking; ask only where there is a real choice
of behaviour (none was found on reading them: an empty `sources:` becomes a config problem, a
redefined source drops its old listing, deleting a local account removes its administrator
rule, Add an account refuses a username already there).

## Optimization (`2026-12-04-optimization-audit.md`)

| Finding | Decision |
|---|---|
| 1 accounts file re-read on every permission check | Cache by the file's modification time |
| 2 run page polls the whole runs list | Refresh the picker every 30 s and when opened; build the list once; send the newest 200, older on request |
| 3 static files: no caching, compression or kept connections | All of it: HTTP/1.1, compression, reuse when unchanged (still asked each time) |
| 4 module waterfall and repeated session/preferences fetches | Preload scripts and fonts, fetch session and preferences once, start the first data request early; no build step |
| 5 run log rebuilt on every poll | Fix: answer at once when unchanged, keep the built log, send only new lines |
| 6 inventory listings merged many times per request | Merge once and keep until a source is read again |
| 7 playbooks re-parsed on every project click | Cache by file, and use the fast YAML reader |
| 8 polling in hidden tabs; lists always re-sent | Pause in hidden tabs; answer "unchanged" for lists that have not changed |
| 9 config watcher fingerprints `.git` | Skip hidden folders |
| 10 ansible-inventory twice per source | Decide with the variable-precedence fix |
| 11 Home with more than 8 live runs | Fix |
| 12 Runs table redrawn when unchanged and on each keystroke | Fix |
| 13 scheduler writes state every 15 s | Fix |
| 14 start-up imports | Leave |

## UX and UI, first pass (`2026-12-04-ux-ui-audit.md`)

| Finding | Decision |
|---|---|
