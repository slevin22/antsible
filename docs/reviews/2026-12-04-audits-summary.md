# Audits of 2026-12-04: where to start

Six reports were written today. This page says what each holds, which of their main claims
were checked a second time against the code or by running it, and what to do first.

| Report | Holds | Findings |
|---|---|---|
| `2026-12-04-security-audit.md` | The code against `docs/SECURITY.md`, and beyond it | 4 High, 5 Medium, 9 Low, 6 Info |
| `2026-12-04-bug-check.md` | Defects in everything since 0.9.0; the full suite on both images | 16 server (1 High), 20 web; 4 failing tests |
| `2026-12-04-optimization-audit.md` | What makes the interface slow, measured | 14, with a ranked top ten |
| `2026-12-04-ux-ui-audit.md` | A first run from nothing, in the browser; cohesion of words and patterns | 18 |
| `2026-12-04-fields-and-displays-review.md` | Every input (197) and data display (55), each judged | 15 + 15 ranked changes, shared-helper list |
| `2026-12-04-code-structure-audit.md` | Structure, duplication, dead code, tests, packaging | Ten refactors, ranked |

## Checked a second time

Read in the code, or run, after the report made the claim:

- **Security H1 to H4**, all four hold. A filtered inventory runs `ansible-inventory` on the
  server before the container wrap. The known-hosts folder is writable inside a run's
  container and Forget writes a fixed-name `.tmp` through links. A workflow's webhook step is
  not covered by the save check that covers `run` steps, and sends a token credential. The
  package's post-install writes as root into the service user's folder through links.
- **Bug check, server 1**: the merged view of several sources differs from
  `ansible-inventory` where a `group_vars/` file and a later inline value disagree (12
  differences in `merge-check.py`); the run-time form of it is in the report.
- **Optimization 1 to 3**: `accounts.json` is read and parsed on every permission check; the
  run page fetches the whole runs list on every poll (0.8 s while live); static files are
  `no-store`, HTTP/1.0, no ETag or compression.
- **Code structure**: 20 hand-written `os.replace` writes in 19 files against 4 users of
  `atomic.py`; `pyproject.toml` declares no dependencies while PyYAML and cryptography are
  imported; ansible-core 2.21.7 needs Python 3.12 (read from its metadata in the test image)
  while README, `pyproject.toml` and `debian/control` say 3.10; the removed 15-minute rule's
  parameter is still in 36 route signatures and in `routes/tokens.py`'s docstring.
- **Fields**: Forks and Time limit are text boxes that turn `0` or a word into the default
  without saying so; no field uses a numeric input type.
- **UX**: every finding was seen on screen; those marked *(code)* were then read in the source.

Not checked a second time: the Medium and Low items of each report beyond those named here.

## First things first

1. **Security H1 to H4** before anything is released: each lets someone with a lesser right
   reach the service user, another organization's files, a credential, or root.
2. **Bug check, server 1**: runs now get different variable values than in 0.9.0 when an
   inventory has `group_vars/` files. Then server 3 (2.16 counts an unreadable source as read
   with no hosts) and server 8 (an empty `sources:` runs with no inventory).
3. **The four failing documentation tests**, so the suite is green again (three routes are
   done; `cache_minutes`, `strategy` and four routes remain).
4. **Speed, cheapest first**: cache the accounts file by its modification time; HTTP/1.1 with
   ETag and gzip for static files; stop fetching the runs list on every poll.
5. **One vocabulary and one set of patterns** (UX 4), with the bar's labels kept at every
   window height (UX 1) and the review's actions placed under its summary (UX 3).
6. **Shared field helpers** (fields review, last section): a number-with-unit field, a
   principal picker, radio groups for two or three choices, one date formatter. Each fixes
   many forms at once.
7. **Structure**: one atomic writer and one "inside the root" helper (both touch security),
   then the packaging claims.

## Fixed today, in passing

`9ee3a90` (group priority in merged variables), `e2e8c61` (API page), `c918e02` (four
inventory-page defects). Everything else in these reports is as found.
