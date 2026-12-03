# Code structure and optimization review, 2026-12-03

Done after the security audit, over the whole codebase: about 14,000 lines of Python in 78
modules and 13,000 lines of JavaScript in 70 modules, with 437 Python and 63 JavaScript tests.

## What was changed

| Change | Why |
|---|---|
| `web/forms.js` holds the form pieces (`labelled`, `input`, `choice`, `tick`, `checkField`) | Copied into 13 modules, in five slightly different versions; fields now line up the same everywhere (every field keeps its help line) |
| `fetchJson` lives once, in `session.js` | Copied into 11 modules; it now works out the page to come back to after signing in |
| `OrgRoutes.member_of` is the one organization check | Seven route modules repeated the same lookup; one place means one way to refuse a non-member |
| The code editor (CodeMirror, ~170 KB gzipped) loads the first time an editor opens | It was loaded by 15 page types whether or not anyone edited anything |
| This machine's names are looked up once | The new Host check called `getfqdn()`, which may ask DNS, on every request |
| `reach.py` holds what a config change may reach | One module for the rule, rather than checks spread through the editor routes |

## Measured

Every API read in the demo answers in under 8 ms (runs, templates, all hosts, config, projects,
schedules, workflows, people, inventories, library). The editor's live check, which loads a
private copy of the organization's config, takes about 57 ms and runs 0.7 s after typing stops.
Nothing needed caching beyond what is there (run descriptions are kept until their file changes;
Galaxy searches for five minutes; 1Password reads for 45 seconds).

## Structure as it stands

- **Python** keeps to one responsibility per module: config reading (`config/`), each page's
  routes (`*_routes.py`), the runner and handoff, stores (`artifacts`, `inventory_store`,
  `library`, `preferences`), and the auth package. `server.py` (≈600 lines) is routing and
  sending; each route module answers for one page.
- **JavaScript** has a module per page and per form, with shared pieces (`dom`, `forms`,
  `session`, `orgs`, `panels`, `graph`, `yamlout`).

## Worth doing next

1. **Split `launch.js` (≈800 lines)** into the tree (groups, drag and drop, links), the launch
   form and the confirmation. It is the largest page and the one that changes most.
2. **Split `runner.py` (≈600 lines)**: records, starting runs, and previews and inventory
   listings are three jobs.
3. **One `Reply` for problems everywhere**: `SECURITY.md` asks for `application/problem+json`;
   routes now return `{"error"}` in a common shape, so this is a small change in `_send_reply`.
4. **A route table for GETs**, like `CHANGES` for POSTs, so every route's access action is
   listed in one place and can be checked by a test that walks them all.
5. **The editor's live check** copies the organization's folder each time. For very large
   organizations, an in-memory overlay of the changed files would avoid the copy.
