# Phase 7 audits (2026-12-03)

Five audits ran before the release plan: the file tree, stability and bugs, the redaction of
secrets, security (again, against `docs/SECURITY.md`), and UX conventions. Each finding is
listed with what was decided and what was done.

## Security

| # | Finding | Decision | Done |
|---|---|---|---|
| 1 | `{{ }}` could stall or exhaust the server (huge powers, strings, lists) | Fix | Sandbox caps on numbers, text, lists, widths; `lipsum` gone; 500-character limit on every expression |
| 2 | API tokens outlived deleted or disabled accounts; groups frozen at creation | Fix | Tokens end with their account and on reset or sign-out-everywhere; tokens never act through a group |
| 3 | Secret probes counted only hits, so guessing was unlimited | Fix | Hourly budget of characters checked; every masked form matches; previews of changed values need launch rights |
| 4 | Repository symlinks reached another organization's files | Fix | Checkouts keep links as files; anything resolving outside the repository is ignored |
| 5 | A token could be sent to a host chosen by `{{ }}` | Fix | Hosts must be written out; checked again when sending |
| 6 | SSRF check missed 100.64.0.0/10 | Fix | Only globally routable addresses pass |
| 7 | URL fetches had no total time limit | Fix | A deadline closes the connection |
| 8 | A bad bearer token passed as admin with sign-in off | Fix | Any bearer that does not resolve gets 401 |
| 9 | Linking a group into its own child broke config saves | Fix | Refused with 409 |
| 10 | Access tests cover reads only | Do later | Every change route walked at every level; reads about one thing asked about real ones |
| — | Webhook replays, byte compares, body read before id check | Do later | Replays refused, bytes compared, unknown addresses answered before the body |
| — | Artifact quota, exact name match, layout cache, reserved env names, inventory mounts, `git mv --` | Do later | All done |
| — | SECURITY.md out of date (re-auth built, rate limits not, inline styles on 9 pages) | Do later | Updated; it names what is still missing (below) |

The three gaps SECURITY.md then named are closed too: signing in again before changing grants,
sign-in settings or accounts; sessions ending after two idle hours; and limits of 30 launches
and 20 vault writes per person and organization in ten minutes.

All of SEC1–SEC9 from the earlier audit were found implemented.

## Redaction

| Finding | Decision | Done |
|---|---|---|
| A gathering task's stored result held every fact (the host's environment and more) | Fix | The result keeps only the allowed facts |
| Workflow conditions and switches could spell out a password | Fix | They never see passwords; errors name only the kind of trouble |
| Probes missed encoded guesses, and secrets other than the template's keys | Detect in the run | The run checks typed values against every secret it learns and writes a count; the runner counts a probe |
| Ansible's console output was kept unredacted beside each run | Don't keep it | Only Ansible's errors are kept |
| Encodings a playbook produces by accident | Close the gaps | Base64 at any alignment (masked whole), URL, JSON, HTML, shell, hex, unicode forms, other cases for 8+ characters, colour codes stripped |
| Run artifacts are never redacted | Document | The Guide says files are kept exactly as written |
| Free-form launch variables are kept as typed | Leave, warn | Launch warns when a name looks secret and points to survey passwords or keys |
| A routine value (host or group name, template default) could be saved as a secret | Refuse; admins may insist | Refused with why; administrators may Save anyway, logged |
| Secret-named registered results were never learned | Fix | Their output is learned (both forms of `register`) |
| Change summaries repeated secret values | Fix | They name the setting only |
| Partly masked values; short lines of multi-line secrets | Fix | Masks are whole; lines of 8+ characters are learned |

## Stability and bugs

All were fixed: a cancel during preparation was lost; a NUL in the limit left a run queued for
ever; runs left queued or running by a stopped server are now marked interrupted, and the server
stops its runs on Ctrl+C or SIGTERM; a corrupt event line no longer stops the rest; one failing
schedule no longer stops the others, nor does a clock set back; state files are written in one
step; deeply nested JSON gets an answer; template names in the Runs list stay current; pop-ups no
longer pile up listeners; `send()` returns a message instead of throwing; Approvals keeps a
reason being typed. The timing-sensitive tests now wait for states and fail loudly. Long logs are
still read in one go, and a schedule missed during downtime still catches up once.

## File tree

The package moved from `src/ansible_log_viewer` to `antsible/` at the top. The old name left
every user-facing name (callback, settings, run folder, command, PyPI name, test image), with no
aliases. Antsible is licensed AGPL-3.0-or-later. The API's modules live in `antsible/routes/`;
`config/edits.py`, `run_model.py` and `ansible_vault_values.py` have clearer names; references to
a standards file outside the repository are gone; dated notes live in `docs/reviews/`; test files
follow a written naming rule; the README's layout maps the whole repository.

## UX conventions

Dates are written one way everywhere; tab titles read `<item> · <page> · Antsible`; buttons that
ask or review first end in "…"; Approvals has a How? link when empty; Schedules no longer breaks
time zones mid-word; a schedule's next runs have room above them.
