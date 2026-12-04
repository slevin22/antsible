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
| 1 page bar loses its labels on short windows | Keep labels at every height; groups show their pages only when open or current; the bar scrolls if needed |
| 2 first run takes 11 clicks | Add the one-form starter, named **Quick setup** (not "Run a playbook", which reads as running something already set up); its last step is Save and run |
| 3 review screen on every save | Save in one step; the review is an optional link, its buttons under the summary, its summary in plain words |
| 4 one job, several words and patterns | Adopt one set: "New <thing>" (a New… menu only where a page makes several kinds); one "‹ Parent" link for going back, Cancel only in forms; "Save"; "Edit as text"; "Run" for the action, Launch stays the page's name. A conventions page in the Guide and a test pin them |
| 5 forms show everything at once | One column, essentials first, the rest under one More; fields that do not apply are hidden |
| 6 a credential's secret is set elsewhere | The secret is entered in the new-credential form, and "New credential…" opens that form in place from the template, inventory and workflow-step pickers |
| 7 every launch is confirmed | No preference given; going with: hosts shown beside Run from the saved listing, confirm only when something is unusual |
| 8 file words on everyday screens | Say the thing first, the file second; file and folder names filled in from Name, editable under More |
| 9 Home | Approvals (with Approve and Deny) in Needs you, and workflow runs in Running and Recently finished. Get started stays as it is (Quick setup is added to it by decision 2) |
| 10 background drawings behind content | Leave |
| 11 panel handles look like stray marks | Show them on hover or focus of the panel's top edge (or as two small icons by the heading) |
| 12 Configurations' side panel | Activity gets its own full-width page, linked from the bar and from Configurations; the separation notice moves to where runs are configured, shown once |
| 13 dimmed entries for pages not built | Leave Runners and Alerts as they are (Activity becomes a real entry by decision 12) |
| 14 access is spread out; administrators invisible | One Add a person form (username, password, level explained, scope, one save); people picked by search wherever they are named; Who can do what lists every grantee and the instance administrators |
| 15 Credentials leads with a 1Password notice | Show it only when the organization uses 1Password; the type mark must not read as a warning. Also: move the set-up of 1Password and other secret integrations to their own page in Server settings, each with an on/off switch (to settle when built: an organization still connects its own account; the switch says whether the integration is offered at all) |
| 16 stale and mismatched words | Fix |
| 17 run page details (recap cut off, unlabeled Totals, Replay on a read) | Fix |
| 18 follow the system's dark setting | Leave: starts light |

## UX, second pass (`2026-12-04-ux-audit-second-pass.md`), items not already decided above

| Finding | Decision |
|---|---|
| Making a template usable takes four pages | In place, from the pickers: New inventory (with a hosts grid) from the template form; the template's schedules, and "Schedule this…", on its page on Launch; New project, group and environment from the template and project forms. (New credential in place is decided above.) |
| "Run again…" that always offers Limit, tags and check mode | Leave: only what the template asks for can be changed at launch |
| Lists that should be tables | **Yes:** workflow runs; approvals (Approve, Deny and reason in the row, a "For me" filter); templates on Launch as a second view beside the tree; inventories; projects and their playbooks; environments; People as one members table plus a Grants table. **No:** schedules; the run's Totals |
| Credentials page | Two tabs, Credentials and Credential types, each a table (the tree does not scale to many of either); editing in a pop-up within the page, not a separate window |
| Editing things opened from a table | The same in-page pop-up for inventories, projects, environments and schedules |
| Runs table | Template, Hosts, ok/failed counts and Launched by shown by default. Inventory reads stay visible by default |

## Inputs and displays (`2026-12-04-fields-and-displays-review.md` and the second pass)

| Suggestion | Decision |
|---|---|
| Limit as search-and-select | Text stays the default (it is Ansible's own convention); picking hosts and groups is offered beside it as an option, with a line saying how many hosts match |
| Tags and skipped tags | Chips offered from the tags found in the playbook |
| People wherever named | Picked by search: People, project Owner, approvers, the access lists in Server settings |
| Single-choice pickers with search | Build one, and use it for a workflow step's template, a schedule's target, a template's playbook, the run picker |
| Comma lists | Chips |
| Dropdowns of two or three choices | Radio buttons |
| Number fields | Real number fields with the unit shown, limits, and an error at the field |
| Schedule rule | A builder (frequency, day, time) that writes the existing rule text and keeps the preview; typing stays possible; timezone searchable |
| Dates and times | One format everywhere; the exact time and zone on hover or focus |
| Run page | Says when the run started and how long it took |
| Tables | Numbers right-aligned; a Clear filters button; while a table waits for its first answer it shows a small marching ant, not the word "Loading" |
| Status marks and long values | A word beside each status mark (or no mark when healthy); checksums, commits and the like copied with a click |
| New inventory | Starts empty (no example hosts saved into it); the hosts grid is in the New inventory form |
| Editing a host where it is seen | Yes, in the host's side panel, saved to the source the value came from, with each variable's source shown. Hosts and variables from a dynamic source (a plugin), a project's Git file or another inventory are shown read-only there, saying why |
| Search | A visible "Search… Ctrl+K" entry in the page bar; the palette also finds settings and actions |

## Code structure (`2026-12-04-code-structure-audit.md`)

All ten ranked refactors, and the "next after these" list, are to be done:

| # | Refactor | Decision |
|---|---|---|
| 1 | One atomic writer | Do |
| 2 | One `paths.py` for "inside the root" | Do |
| 3 | Make the stated requirements true (Python 3.12, declared dependencies, one version) | Do |
| 4 | `replies.py`, and the four route modules into `routes/` | Do |
| 5 | Drop the leftover sign-in age parameter | Do |
| 6 | One `readFile` in the pages | Do |
| 7 | Shared rules between server and pages, pinned by a test | Do |
| 8 | Lint configuration (a JavaScript linter, more ruff and mypy rules) | Do |
| 9 | Split `server.py` | Do |
| 10 | Tests for the new inventory routes and `inventory_runs.py` | Do |
| next | Listener leak in the fill preview, two import fixes, shared card-editor controls, one status vocabulary, splitting the workflow builder's largest function | Do |

## Not asked

The security audit's six informational notes (nothing to change), and the Medium and Low
items of the fields review beyond those named above.
