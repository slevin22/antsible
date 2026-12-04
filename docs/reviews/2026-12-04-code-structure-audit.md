# Code structure and best-practice audit, 2026-12-04

Scope: the Python package (about 24,500 lines), the web pages (101 JavaScript modules, about
19,600 lines), tests, and packaging. Audited against `CODING_STANDARDS.md` v1.3 and
`Web development standards.md` v1.0 (cited as CS and WS with the section number).

Method: read-only. I read the largest modules, ran `grep` and small AST scripts for counts, and
did not run the tests, `ruff` or `mypy` (neither is installed on this machine). Counts are from
the checkout as of this morning; web line numbers were re-checked after the layout commits.
Where a claim rests on reading rather than running (for example "no test imports this"), it says
so; `pytest --cov` would confirm it.

## Summary

| # | Finding | Severity |
|---|---|---|
| 1.1 | Route classes live outside `routes/`, and `Reply` lives in the sign-in module, so `config/` and others import upward | High |
| 1.2 | `server.py` (835 lines) is a handler, two route tables, a composition root and some business logic | High |
| 1.3 | Services are wired by assigning attributes after construction, in two files | Medium |
| 1.4 | `ConfigEdits` copies the organization's folder per check, in two near-identical places | Medium |
| 1.5 | JS layering: `format.js` imports run-page state; `editor.js` and `filereview.js` import each other | Medium |
| 1.6 | JS "open" functions are 190 to 590 lines of nested closures | Medium |
| 1.7 | 101 flat JS modules, 9 imports deep, served `no-store` | Medium |
| 1.8 | `guide/source.md` lists about 20 of about 50 top-level modules and nothing about `deploy/` | Low |
| 1.9 | `environments.py` mixes a pip-conflict resolver with build orchestration | Low |
| 2.1 | Atomic file writes written by hand 15 times; `atomic.py` is used by 4 | High |
| 2.2 | "Path stays inside root" written 8 times, with different error handling | High |
| 2.3 | Reading a config file in JS is inlined 15 times with a fallback that hides errors | Medium |
| 2.4 | Rules duplicated across Python and JS (`SLUG` 9 times in JS, `OWN_PATH`, `kind_of`, example sniffing) with no pin test | Medium |
| 2.5 | Card editors: Up / Down / Remove copied; 18 "Remove" buttons built by hand | Low |
| 2.6 | Small copies: YAML error text, `HOSTS_FOLDER`, `MAX_FILE_BYTES`, hand-built datalists | Low |
| 3.1 | A dead middle parameter (`_age`, `signed_in_for`) in 45 route signatures | Medium |
| 3.2 | Two conventions for route tables, one stringly typed | Medium |
| 3.3 | Status words ("failed", "synced", ...) repeated as constants in 7 Python modules and as literals in JS | Medium |
| 3.4 | 36 empty `.catch(() => {})` and 48 `.catch(() => [])`/`null` in JS | Medium |
| 3.5 | `Any` where a type exists; mypy is not strict | Low |
| 3.6 | Name collisions: `kind_of` x2, `fingerprint` x2, `_inside` x2, `inside` vs `within` | Low |
| 3.7 | Alignment rule broken in `config/loader.py` constants | Low |
| 4.1 | Stale docstring, stale test and stale `pyproject.toml` comment | Low |
| 4.2 | Dead JS: 2 unused functions, 24 needlessly exported names | Low |
| 4.3 | About 25 CSS rules with no user in JS, HTML or the Guide | Low |
| 4.4 | History-style comments ("written before sources existed") and a misplaced comment | Low |
| 4.5 | Two systemd units (`deploy/`, `packaging/`) that have drifted | Low |
| 5.1 | 70 of 101 web modules (13,300 lines) are only "loads" tested | Medium |
| 5.2 | Python modules and routes with no direct test (new inventory routes, `inventory_runs.py`, others) | Medium |
| 5.3 | Tests that reach into privates | Low |
| 5.4 | Tests import fixtures from other test files (about 50 imports) | Medium |
| 5.5 | Seven server fixtures and seven polling helpers | Low |
| 5.6 | About 11 seconds of fixed sleeps | Low |
| 6.1 | A `document` click listener leaks on every redraw (`fillpreview.js:93`) | Medium |
| 6.2 | `aria-selected` on plain table rows; a `role="menu"` without arrow keys | Low |
| 6.3 | 119 JS lines over 150 characters, 9 over 200 | Low |
| 6.4 | String-built URLs in about 50 places, three styles | Low |
| 6.5 | Every page script re-declares `organization` and re-runs the same start-up lines | Low |
| 7.1 | No JS linter, formatter or type check; no CI file in the repository | Medium |
| 7.2 | Ruff rules skip complexity, blind-except, unused-argument; mypy not strict and excludes tests | Medium |
| 7.3 | `pyproject.toml` declares no dependencies, but PyYAML and cryptography are imported at top level | Medium |
| 7.4 | Python floor is claimed as 3.10 in five places; the bundled ansible-core needs 3.12 | Medium |
| 7.5 | The version is written in four places with no test that they agree | Medium |
| 7.6 | Static files are `Cache-Control: no-store`, so 45 modules reload on every visit to Launch | Medium |
| 7.7 | `install-tree.sh` and `post-install.sh` are long POSIX shell scripts | Low |

## Earlier structure findings: status

From `2026-12-03-code-structure-and-optimization-review.md` ("Worth doing next") and the
Structure table in `2026-12-03-review-decisions.md`:

| Earlier item | Status |
|---|---|
| Split `launch.js` | Done: `launch.js` is 556 lines, with `launchtree.js`, `launchvalues.js`, `launchconfirm.js`, `launchcheck.js` |
| Split `runner.py` | Done: `running/` package, `runner.py` 434 lines |
| `application/problem+json` | Done: `problems.py`, applied in `_send_reply` |
| Route table for reads and an access test | Done: `READS` and `tests/test_route_access.py` |
| Shared tree and row with actions | Done for the tree and `actionrow.js`; other repeated patterns remain (2.3, 2.5) |
| Editor live check copies the organization's folder every time | **Still open** (1.4) |
| "`server.py` is routing and sending, about 600 lines" | No longer true: 835 lines (1.2) |

---

## 1. Module boundaries

### 1.1 Route classes outside `routes/`; `Reply` in the sign-in module (High)

Evidence:
- `Reply`, `problem` and `text_field` are defined in `antsible/routes/auth.py` (lines 45 to 66), the
  sign-in routes. Seven modules outside `routes/` import from `antsible.routes.*`:
  `config/edits.py:29,35,38`, `run_history.py:18-19`, `org_removal.py:25,27`,
  `preferences.py:24`, `retention.py:24`, `scheduler.py:33,38`, `cli.py:25`.
- `ConfigEdits`, `RunHistory`, `OrgRemoval` and `Preferences` are route classes (they take a
  person and a body and return a `Reply`; `server.py:137-190` lists them in `CHANGES`) but sit in
  `config/` and the package root. `config/edits.py` imports `OrgRoutes`, `NOT_FOUND` and
  `workflow_view` from `routes/`, so the layering the brief names (config, model, routes, server)
  is inverted for the one `config/` module that is not about reading config.
- `routes/inventories.py:30` imports `link_in` from `config/edits.py`, a path-safety helper that
  lives in an editor class's module (see 2.2).
- `reach.py:49` takes `orgs: Any` because importing `OrgRoutes` would be circular.

Violates: WS 3 (dependencies point one way; handlers thin), CS 3 (one clear responsibility per
file), and the source layout in `guide/source.md` ("`routes/`: the API, one module per area").

Refactor (two commits):
1. New `antsible/replies.py` holding `Reply`, `problem`, `text_field`; change the imports in the
   seven modules and `routes/*`. No behaviour change; `routes/auth.py` keeps only sign-in routes.
2. `git mv antsible/config/edits.py antsible/routes/config_edits.py`, and the same for
   `run_history.py`, `org_removal.py`, `preferences.py`; rename the matching tests to the
   `test_routes_<name>.py` rule in `source.md`. Then give `reach.py` a small `Protocol` for what
   it asks of `orgs` instead of `Any`.

### 1.2 `server.py` does four jobs (High)

Evidence (`antsible/server.py`, 835 lines, up from "about 600" in the last review):
- Request handling: `Handler` (`_get`, `_post`, `_upload`, `_send*`).
- Route tables: `CHANGES` (line 137) and `READS` (line 194) are about 120 lines of data.
- Composition root: `AntsibleServer.__init__` (lines 701-792, 92 lines, 8 parameters) builds 20
  services, with `if runner is not None else None` 15 times.
- Business logic in the handler: `_send_data` builds the runs list (`can_cancel`, `can_delete`,
  `launch_facts`) and the Home view inline (lines 515-531); `launch_facts` (line 808) is a
  per-run cache and a config lookup that reaches through `self.launches.runner.record(...)`.
- `_post` is 74 lines with eight early returns: webhook branch, cross-site check, token gate,
  sign-in check, body read, rate limit, dispatch, token audit.
- Response headers are written in two places: `_send_file` (line 470-484) and `_send`
  (line 652-670) both loop `SECURITY_HEADERS` and both emit HSTS (lines 478 and 658). WS 6.2 says
  headers go out "from one place in the code"; the two copies already differ (the CSP nonce
  rewrite exists only in `_send`).

Violates: WS 3 ("split a file when it gains a second reason to change", "server handlers are
thin"), CS 4 (functions short, one thing).

Refactor (one commit each, in this order):
1. Move `CHANGES`, `READS`, `Change` and the rate-limit tables to `antsible/routing.py` (pure
   move; `tests/test_route_access.py` imports them from `server` today, so re-export or update it).
2. Add `_send_headers(status, content_type, length, extra, nonce)` and call it from both senders.
3. Move the runs-list and Home views into `routes/runs.py` as `runs_of(...)`, and `launch_facts`
   with its cache into a small `RunFacts` class there.
4. Split `_post` into `_check_origin`, `_check_token`, `_rate_limited` and `_dispatch` methods.

### 1.3 Wiring by attribute assignment (Medium)

Evidence: after constructing objects, the code sets collaborators by assigning attributes:
`cli.py:149` (`orgs.history`), `:155` (`library.installed`), `:162-163` (`runner.environments`,
`runner.notifier`); `server.py:731,734` (`credentials.host_names`, `.group_names` as lambdas),
`:765` (`scheduler.inventories`), `:773-774` (`launches.guard`, `config_edits.guard`), `:776`
(`runner.on_probe`), `:778` (`config_edits.org_secrets`). `ConfigEdits.__init__` initializes
`org_secrets: Any = lambda _slug: []` (`config/edits.py:157`) as a placeholder. Wiring is split
between `cli.serve` (66 lines) and `AntsibleServer.__init__`.

Violates: WS 3 ("configuration is passed in, not read from deep inside the code"); the order of
assignments is hidden coupling, and a forgotten line leaves a silent no-op default.

Refactor: add `antsible/wiring.py` with `build_services(...) -> Services` (a dataclass), moving
the code out of both `serve` and `__init__`, passing guards and callbacks as constructor
arguments. `AntsibleServer` then takes `Services`. Do it after 1.2 step 1. Tests that build a
server without a runner (`tests/test_auth.py:65`, `test_server.py:50`) keep working by passing a
`Services` with `None` for the optional parts.

### 1.4 `ConfigEdits` trial copies (Medium; open from the last review)

Evidence: `config/edits.py:395-410` (`_trial_move`) and `:412-437` (`_trial_all`) both
`copytree` the organization and copy `instance.yml`, differing only in what they then do. Each
check copies the whole organization (the last review's item 5, still open). The class is 570
lines with 24 methods.

Refactor: extract `_private_copy(slug) -> contextmanager[Path]` used by both, one commit. The
in-memory overlay is a larger change and can wait.

### 1.5 JS layering (Medium)

Evidence:
- `format.js:8` imports `{ serverNow, state }` from `state.js` (the run page's state); `elapsed`
  (`format.js:14-19`) reads `state.run.outcome`. `format.js` has 33 importers, so every page that
  formats a size or a plural pulls in run-page state. WS 3: shared code never imports a feature.
- Circular import: `editor.js:9` imports `reviewFiles` from `filereview.js`, and
  `filereview.js:10` imports `colourLines, lineDiff` from `editor.js`. WS 3: "Circular imports
  are errors" (it works only because both use the names inside functions).
- `builder.js:20` imports `readValue, showValue` from `templateform.js` (feature to feature).

Refactor: (a) give `elapsed(item, running)` a parameter and update its callers in `summary.js`,
`result.js`, `lanemap.js`; (b) move `lineDiff` and `colourLines` to a new `diff.js`; (c) move
`readValue`/`showValue` to `forms.js` or `yamlout.js`. Three small commits.

### 1.6 Giant closure functions in JS (Medium)

Evidence (top-level function lengths): `openBuilder` 589 lines (`builder.js:117`),
`openTemplateForm` 432 (`templateform.js:101`), `openHostsEditor` 257, `dataTable` 220,
`openInventoryForm` 209, `openScheduleForm` 204, `openEditor` 191, `addGrips` 179,
`drawAccounts` 174, `drawGraph` 170. 59 of 780 top-level functions exceed 40 lines. Nested
closures share a dozen `const`s, which is why they cannot be split by moving code.

Violates: WS 2.1 (about 40 lines, 3 levels).

Refactor: start with `openBuilder`: move `stepYaml`-style pure parts (already outside) and the
survey/webhook "fold" helpers out, then split drawing into `drawHead`, `drawSteps`, `drawStepForm`
modules that take a `draft` object and callbacks. One function per commit, driven by the existing
`builder.test.mjs` and `templateform.test.mjs`. Add ESLint `max-lines-per-function` as a warning
first (7.1).

### 1.7 Flat, deep, unbundled modules (Medium)

Evidence: 101 modules in one folder (WS 4: group by feature). Import depth: `launch.js` is 9
levels deep and loads 45 modules; `config.js` 8 and 29; `app.js` 7 and 29. WS 8: "Bundle once there
are about 100 modules or imports run more than 5 deep." File names are lowercase run-together
(`credentialtypeform.js`), where WS 4 wants kebab-case.

Refactor: the cheap fix is 7.6 (caching). A bundle needs a build step, which the project has
decided against; record that decision in `guide/source.md` ("no build step; modules are served
as is; caching makes up for the depth") so the deviation from WS 8 is written down, as WS
precedence asks.

### 1.8 `source.md` out of date (Low)

Evidence: `antsible/web/guide/source.md` names `server.py`, `routes/`, `access.py`, `auth/`,
`config/`, `running/`, `vault/`, plugins, redaction, events, workflows and `packaging/`. Not
mentioned, though each is a real area: `environments.py` (606 lines), `library.py`,
`projects.py`, `git_sync.py`, `inventories.py`, `inventory_store.py`, `inventory_runs.py`,
`artifacts.py`, `handoff.py` (450), `fetcher.py`, `known_hosts.py`, `layouts.py`,
`schedule_rules.py`, `survey_options.py`, `templating.py`, `conditions.py`, `probes.py` is,
`reach.py`, `retention.py`, `wrappers.py`, `preferences.py`, `run_history.py`, `org_removal.py`,
`atomic.py`, `problems.py`, `deploy/`. The table says routes are "one module per area" (see 1.1).

Refactor: add rows for the missing areas in the same commit as 1.1 step 2, grouped by purpose.

### 1.9 `environments.py` (Low)

Evidence: lines 142-255 are pip-resolution helpers (`collection_requirements`, `conflicts_of`,
`clashes_of`, `suggest_version`, `project_requirements`); the `Environments` class starts at 261
and handles building, status, testing and resolving (`resolve`, 49 lines, line 558).
Refactor: move the helpers to `environments_check.py`. One commit, no behaviour change.

---

## 2. Duplication

### 2.1 Atomic writes, 15 hand-rolled copies (High)

`antsible/atomic.py` (`write_private`) is used by `environments.py:436`, `notifications.py:152`,
`library.py:225` and `routes/webhooks.py:303`. These write the same pattern themselves:

| Where | Pattern |
|---|---|
| `probes.py:115-118`, `scheduler.py:119-122`, `workflow_engine.py:186-189`, `artifacts.py:93-96`, `inventory_store.py:261-264` and `:409-413`, `known_hosts.py:124-127` | `path.with_suffix(".tmp")`, `write_text`, then `chmod 0o600` |
| `projects.py:277-279` | the same with no `chmod` at all |
| `auth/local.py:199-203`, `auth/tokens.py:103-107` | `os.open` with a fixed `.tmp` name (tokens add `O_NOFOLLOW`, local accounts do not) |
| `activity.py:154-158`, `preferences.py:175-180`, `log_writer.py:263-269`, `config/edits.py:131-143` (`_write`), `routes/inventories.py:80-92` (`_replace`) | `mkstemp`, write, `chmod`, `replace` |

Problems this causes: with `write_text` then `chmod`, the file exists with the umask's mode
(often 0644) until the `chmod` runs, for files that hold secret-adjacent data (account hashes
are the exception that uses `os.open(..., 0o600)`, but via a predictable temp name). A fixed
`.tmp` name is shared by two writers at once, which `atomic.py`'s own docstring says it exists to
prevent. A leftover `.tmp` from a crash keeps its old mode under `O_TRUNC`. None of the copies
fsyncs, so "never half of either" holds against a process crash but not a power cut. The
"keep the existing mode" variants (`edits._write`, `routes/inventories._replace`) are the same
function with a different mode argument.

Violates: CS 4 ("if code appears twice, it becomes a function"), WS 2.1/3 ("two copies of a
security rule is already one too many").

Refactor (one commit): `atomic.write_text(path, text, mode=0o600 | "keep")` using `mkstemp` in
the target folder (created 0600 already), optional `os.fsync`, and `os.replace`; keep
`write_private` as a thin call. Replace the 15 sites; delete `_write` and `_replace`. `tests/
test_atomic.py` gains a case for "keep" mode and for two threads writing at once.

### 2.2 "Inside the root" written 8 times (High)

| Where | Form |
|---|---|
| `projects.py:135` `within` | `resolve().is_relative_to(root.resolve())`, catches `OSError, RuntimeError` |
| `config/loader.py:121` `_inside` (and method `:456`) | same, catches `OSError` only |
| `routes/inventories.py:52` `_file_problem` | same plus `link_in`, catches `OSError` only |
| `config/edits.py:116` `inside` | the same test with the arguments reversed (folder in item) |
| `config/edits.py:121` `link_in` | first symlink below root |
| `survey_options.py:124`, `environments.py:156`, `running/listings.py:188`, `running/ansible_cfg.py:183` | inline, catch nothing |
| `inventories.py:213` | resolves both, compares |

The copies already differ: `Path.resolve()` raises `RuntimeError` on a symlink loop in Python
before 3.13, and only `within` catches it. A repository with a link loop turns the four inline
sites into a 500 instead of "no such file". The last audit fixed one symlink escape (Phase 7
security 4); this is the same rule in more places.

Violates: WS 3 and 6.6 (checked folder, never join unchecked), CS 4.

Refactor (one commit): new `antsible/paths.py` with `inside(root, path) -> bool` (catches
`OSError` and `RuntimeError`), `link_in(root, path)` and `checked_path(root, relative) -> Path |
None`. Replace the 8 sites, rename the reversed-argument one to `contains`, add a test with a
symlink loop and one with a link leaving the root.

### 2.3 Config-file read in JS, 15 times (Medium)

`filereview.js:20` already exports `readFile(organization, path)`. The same
`fetch(inOrganization("api/config/file?path=" ...))` appears in `builder.js:620`,
`config.js:181`, `credentialform.js:205`, `credentialtypeform.js:185`, `environments.js:220,257`,
`envtab.js:289`, `inventory.js:397`, `inventoryform.js:328`, `instanceform.js:43`, `orgform.js:163`,
`projectform.js:215`, `history.js`, and 16 of them continue with
`response.ok ? await response.json() : { text: "", base: "" }`. When the read fails (a 401, a 500,
a deleted file) the editor opens empty and the person can type over a file they never saw. The
server's `base` check will refuse the save with a conflict, but the cause is hidden.

Violates: WS 2.4 (check `response.ok`; never swallow), CS 4.

Refactor (one commit): make `readFile` the one function (it returns `null` on failure), add
`readFileOrEmpty` only for the "new file" case (404), and have every other failure show
`sayProblem`. Replace the 15 sites with calls; `forms.test.mjs`-style test for the 404 path.

### 2.4 Rules shared by Python and JS (Medium)

- `SLUG` (`[a-z0-9][a-z0-9_-]{0,62}`) is declared in Python at `config/kinds.py:23` and again as
  `CREDENTIAL_TYPE_SLUG` at `:169` (identical text), and in JS 9 times: `builder.js:33`,
  `credentialtypeform.js:22`, `examples.js:11` (exported, though only 1 other module could use
  it), `inventoryform.js:25`, `orgsform.js:23`, `preseteditor.js:17`, `projectform.js:22`,
  `scheduleform.js:23`, `templateform.js:29`, plus the same text inline in `forms.js:114`
  (`FOLDER_PATTERN`), `envtab.js:354` and `hostseditor.js:29`. Related variants
  (`{0,40}` in `builder.js:32`, `{0,30}` in `projectform.js:23`) are deliberate and unlabelled.
- `OWN_PATH`: `config/kinds.py:317` and `inventoryform.js:27`.
- `kind_of(sources)`: `config/loader.py:179` and `kindOf(sources)`: `inventoryform.js:54`, plus a
  third sniff of the same legacy forms in `examples.js:84-88` (`/^sources:/`, `/^source:/`,
  `/^from:/`, `/^combine:/`) and a fourth mapping in `inventoryform.js:36-37` (`EXAMPLE_OF`)
  against `config/examples.py:40-43`. Only `kindOf` has a JS test
  (`tests/web/inventoryform.test.mjs:31-35`); nothing compares it with Python.
- The path-to-kind regexes in `examples.js:76-83` repeat the folder layout that
  `config/folders.py` and `config/loader.py` define.

Violates: WS 2.1 ("one word per concept across client, server"), WS 3 (reuse; "two copies of a
security rule"; SLUG gates file names).

Refactor (two commits):
1. `web/rules.js` exports `SLUG`, `OWN_PATH`, `GROUP_NAME` and friends; the 12 sites import it.
   `tests/test_rules_match_web.py` reads `rules.js` as text, extracts each regex source, strips
   the anchors, and asserts equality with `kinds.SLUG`, `kinds.OWN_PATH`; this pins them without
   a shared file format. Make `CREDENTIAL_TYPE_SLUG = SLUG`.
2. `tests/fixtures/inventory-kinds.json`: a table of (sources, expected kind) read by both
   `test_config.py` and `inventoryform.test.mjs`, so `kind_of` and `kindOf` cannot drift.
   Better still, let the form send the draft to the server's existing check route and show the
   `kind` that comes back, deleting `kindOf`; weigh that against a round trip per keystroke.

### 2.5 Card editors (Low)

`surveyeditor.js:132-142` and `inventoryform.js:240-252` are the same block: `moves` div, Up,
Down, Remove buttons, `type = "button"`, disabled at the ends, `splice` handlers, then
`grid` and `append`. Eighteen `element("button", "button", "Remove")` calls exist across
`preseteditor.js`, `credentialtypeform.js` (x2), `projectform.js`, `templateform.js` (x2),
`hostseditor.js` (x3), and others.

Refactor: add `rowControls(list, index, redraw, { minimum = 0, noun })` to `forms.js` returning the
Up/Down/Remove group; use it in the two reordering editors first (one commit), the Remove-only
sites in a second. WS 3 says reuse after the third case; this is the third.

### 2.6 Small copies (Low)

- The text "This is not valid YAML: ..." is built in `config/loader.py:138-140` and
  `routes/inventories.py:74-76`.
- `HOSTS_FOLDER = "hosts"` in `config/loader.py:57`, `inventories.py:38` and
  `routes/inventories.py:43`.
- `MAX_FILE_BYTES` with four different values: `config/yaml_lines.py:25` (256 KiB),
  `routes/inventories.py` (1 MiB), `survey_options.py:42` (1 MiB), `ansible_vault_values.py:24`
  (2,000,000). Same name, different meaning; rename for what each limits.
- `forms.suggest` builds a datalist; `hostseditor.js:158`, `orgform.js:59`, `scheduleform.js:186`
  build theirs by hand.

---

## 3. Consistency

### 3.1 A dead parameter in 45 route signatures (Medium)

The change handlers all take `(self, person, <age>, body)` where the middle value is "seconds
since sign-in", computed in `server.py:438` (`auth.signed_in_for(...)`) and passed as
`change(answering, who, age, body)` (line 445). The recent-sign-in rule was removed
(`docs/SECURITY.md:335`, CHANGELOG 0.9.0 note), and no handler reads the value. 45 signatures
carry it: most as `_age` (`config/edits.py:232,276,321,351,370,499,608`, `preferences.py`,
`routes/environments.py`, `routes/workflows.py`, ...), some as `_signed_in_for`
(`routes/artifacts.py:99`, `routes/library.py:82`, `routes/projects.py:204`,
`routes/inventories.py:291,305,363`, `routes/credentials.py:201`), and three as a live-looking name
that is never used: `routes/tokens.py:51` `create(..., signed_in_for, ...)`,
`org_removal.py:107` `delete(..., signed_in_for, ...)`, and `routes/webhooks.py:191`. Only
`ConfigEdits.save`/`save_many` and `ScheduleRoutes.set_paused` (`routes/schedules.py:139`) pass it
along, to nobody. `AuthService.signed_in_for` (`auth/service.py:136`) and `Sessions.age`
(`auth/sessions.py:86`) exist only to feed it. The `Change` type alias
(`server.py:115`) has `float | None` and `Any` for the routes object. Tests still pass `age`
(`tests/test_config_edits.py:66-70,137,140`) and one test monkeypatches `signed_in_for`
(`tests/test_local_accounts.py:257-262`, "an older sign-in may still change accounts").

Refactor (one commit, mechanical): drop the parameter from the 45 signatures, from `Change`, from
`server.py:437-445`, and from `schedules.py:139`; delete `signed_in_for` and `Sessions.age` if
unused afterwards; delete the monkeypatch test (the rule no longer exists to test). The route
access test will catch any call site missed.

### 3.2 Two route-table conventions (Medium)

`CHANGES` (`server.py:137`) holds unbound methods (`CredentialRoutes.set_secret`) and the name of
the server attribute to call them on. `READS` (`:194`) holds strings for both the attribute and
the method (`"orgs", "config_overview"`), resolved by `getattr(self.server, attribute, None)` and
`getattr(routes, method)` (`:509-513`). A typo in `READS` fails at request time, not import time,
and the route names do not show up in "find usages". The access level is also duplicated:
the table says `"view"` and the handler checks its own action.

Refactor: one `Route` dataclass `(service: str, handler: Callable, access: str, params:
tuple[str, ...] = ())` used by both tables, with `READS` entries as `OrgRoutes.config_overview`
etc. The test in `test_route_access.py` already walks both tables, so it verifies the move.
Do it as part of 1.2 step 1.

### 3.3 Status vocabulary (Medium)

`FAILED = "failed"` is defined separately in `workflow_engine.py:47`, `projects.py:59`,
`inventory_store.py:37`, `inventory_runs.py:31`, `environments.py:74`, `library.py:54` and
`running/launches.py:24`; `SYNCED = "synced"` in two; `"not synced"`/`"syncing"` only in
`inventory_store.py:35-38`. `notifications.py:42` repeats the words as a frozenset. JS has them as
bare strings: `inventory.js:89,90,181,192,210,213,236,252,253,260,272` compare
`item.state === "syncing"`, `"not synced"`, `"failed"`, `"synced"`.

Refactor: `antsible/states.py` with the shared words imported by the seven modules, and
`web/states.js` with the same names; a test (`test_states_match_web.py`) compares the two
files' values. Then `inventory.js` compares against `STATE.syncing` and so on.

### 3.4 Swallowed JS errors (Medium)

36 `.catch(() => {})` and 48 `.catch(() => [])` / `.catch(() => null)`. Examples:
- Fire-and-forget actions: `inventory.js:206,214,269,276,320,470,475`, `credentials.js:486-494`,
  `navbar.js:266,543-545`, `panels.js:50` (saving panel layouts), `codeeditor.js:179` (Vim
  preference), `editor.js:255,316`, `fillpreview.js:98,101`.
- Fallbacks that turn a failed read into "nothing there": `launch.js:496,497,510` (workflows,
  projects, the launch of a run), `home.js:111`, `inventoryform.js:135`, `inventory.js:460`,
  `principals.js:35`, `people.js:204`.

A failed projects read on Launch shows "no projects"; a failed save shows nothing. `send()` in
`session.js:15-35` already turns network errors into a `{ ok: false }` reply, so most
`send(...).catch(() => {})` catches never fire and mean nothing; the `fetchJson` ones hide real
failures. Violates WS 2.4 ("never leave a promise unhandled... never leave `catch` empty"),
CS 6.

Refactor: add `reportFailure(error)` in `dom.js` (writes to a visible `role="status"` line and
`console.error`) and use it in place of the empty catches in one commit; replace fallbacks that
mean "an empty list" with a visible "could not be read" note, page by page. ESLint `no-empty` and
a `no-restricted-syntax` rule on `.catch(() => {})` keep it from returning (7.1).

### 3.5 `Any` where a type exists; mypy not strict (Low)

`routes/inventories.py:100` `files: Any = None` (it is `ProjectFiles`); `retention.py:46-47`
`config_of: Any`, `forget: Any`; `probes.py:83` `activity: Any, clock: Any` (an `ActivityLog` and
a `Callable[[], float]`); `reach.py:49` `orgs: Any`; `config/edits.py:157`
`org_secrets: Any`; `workflow_engine.py:173` `call_out: Any`; `routes/auth.py:48` `Reply.body: Any`;
`server.py:115` `Change` uses `Any` for the routes object. `inventory_store.py:339` uses
`getattr(self._runner, "run_dir", None)` because `runner` is untyped.

Refactor: replace the eight listed `Any`s with the real types or small `Protocol`s, one commit,
then turn on mypy `warn_return_any` and `disallow_any_generics` (7.2).

### 3.6 Name collisions (Low)

`kind_of` is a different function in `config/loader.py:179` (inventory kind) and
`config/schema.py:249` (a YAML value's type word); `fingerprint` in `config/watcher.py:36` (a tuple
of file stats) and `config/edits.py:80` (a text hash); `_inside` is a function
(`loader.py:121`) and a method (`:456`) that wraps it; `inside(folder, item)`
(`edits.py:116`) means the reverse of `within(root, path)` (`projects.py:135`); `_Read`
(`loader.py`) and `Read` (`config/folders.py`) are different classes. WS 2.1: one word per concept.
Refactor: rename in the same commits as 1.1 and 2.2.

### 3.7 Alignment (Low)

`config/loader.py:44-62` is a constants block whose columns are broken by three long names
(`CREDENTIAL_TYPES_FOLDER`, `ENVIRONMENTS_FOLDER`, `INVENTORIES_FOLDER`); the other lines align
to a narrower column. CS 2.1. Re-align in a style-only commit (kept apart from other changes, CS 9.1).

### Python error handling: mostly good

The 22 `except Exception` blocks I read are guards at a boundary (a workflow, a scheduler pass, a
run start, masking in `events.py:156`) and each says why in a comment and logs or records the
failure. The only one without a stated reason is `ansible_vault_values.py:104`, which records the
file as unreadable (acceptable); a one-line comment would finish it. Routes return `Reply`
everywhere; `routes/runs.py` view builders return dicts that the handler wraps, which is fine,
though 1.2 step 3 would move the wrapping into the route.

---

## 4. Dead or stale

### 4.1 Stale text (Low)

- `routes/tokens.py:2` still says "Making one needs a recent sign-in". That rule is gone.
- `pyproject.toml:67`: "S110/BLE: see vault_secrets and events". There is no `vault_secrets`
  module and `BLE` is not in `select`. Delete the sentence.
- `tests/test_local_accounts.py:257-262`: a test of the removed rule (see 3.1).
- `CHANGELOG.md` and `docs/SECURITY.md` mention the 15-minute rule only as removed, which is right.

### 4.2 Dead JS (Low)

Unused everywhere (checked across `antsible/web` and `tests/web`): `removal.js:32`
`deleteButton`, `state.js:64` `cellAt`. Exported but used only inside their own module (drop
`export`): `SWATCHES`, `INDENT_STEP`, `credentialTypeYaml`, `libraryYaml`, `environmentPath`,
`FOLDER_NAME_NOTE`, `REQUIRED_NOTE`, `matchesVariable`, `instanceYaml`, `askedHost`,
`SHOWN_HOSTS`, `launchSummary`, `median`, `TOKEN_CREDENTIAL`, `orgYaml`, `newOrganizationYaml`,
`SHORTCUTS`, `PRINCIPAL`, `principalsOf`, `removalOf`, `wantsSkipped`, `renderTime`, `TYPES`,
`scheduleYaml` (some are used only by their tests; keep those exported on purpose or test through
the public function). WS 2.1 ("delete dead code") and WS 3 ("small public surface").
Refactor: delete the two, trim the exports; one commit.

### 4.3 Dead CSS (Low)

Class selectors in `base.css` and `pages.css` with no match in any `.js`, `.html` or Guide file
(my scan allows dynamically built names such as `yaml-${kind}` and the Guide's SVG `dg-*`, which
are in use): `account-form`, `account-list`, `account-state`, `account-table-scroll`,
`activity-row`, `artifact-block`, `artifact-table`, `cancellable`, `collection-ticks`,
`host-filters`, `host-table-scroll`, `not-needed` (the `.wf-node.not-needed` pair at
`base.css:437` is half live), `runs-cancel`, `runs-col`, `runs-columns`, `runs-item`, `runs-row`,
`runs-titles`, `with-hosts`. The `runs-*` rules (`pages.css:177-206`) look like the old Runs table
before the data table replaced it. Re-check once the layout commits settle, then delete them in
one commit.

### 4.4 History comments and a misplaced one (Low)

CS 5.2 says comments never record history. "Written before sources existed" appears at
`config/loader.py:151,157`, `config/model.py:323`, `config/kinds.py:341,383`,
`inventory_store.py:220` and `web/inventoryform.js:74`. The code is a real compatibility path
(the short forms shipped in 0.9.0), so the comment should name it as such ("the short forms:
`source:`, `from:`, `combine:`") and not say "before". In `forms.js:111-114` the comment "A field a
form refused..." sits above `FOLDER_PATTERN` instead of `pointAt`.

### 4.5 Two systemd units (Low)

`deploy/antsible.service` (a from-source install, `python3 -m antsible ...`) and
`packaging/antsible.service` (the packages) have drifted: different `ExecStart`,
`ReadWritePaths=/etc/antsible` only in the packaged one, different credential setup.
`docs/SECURITY.md:298` points at the first; `source.md` mentions only `packaging/`. Either
generate one from the other or write at the top of each why both exist.

---

## 5. Tests

### 5.1 Web modules covered only by "loads" (Medium)

`tests/web/modules.test.mjs` imports each of the 101 modules and fails only on `SyntaxError`.
70 modules (13,300 of 19,600 lines) are named by no other test, including `dom.js`, `app.js`
(650), `launch.js`, `navbar.js`, `panels.js`, `graph.js`, `credentials.js`, `inventory.js`,
`summary.js`, `settings.js`, `runs.js`, `schedules.js`. Many of these are DOM code that needs a
browser, but each also holds pure decisions that do not: `panels.js` layout maths, `graph.js`
lanes, `summary.js` totals, `runs.js` host popups. WS 10 and CS 7: logic apart from drawing, then
tested.

Refactor: for each of the five largest, move the pure functions into a `*logic.js` neighbour and
test them (the pattern `logic.js` and `launchconfirm.js` already follow). Start with
`panels.js` and `inventory.js` (state text mapping, see 3.3).

### 5.2 Python code with no direct test (Medium)

"No test imports it" below is from searching `tests/*.py` for the module path and its main names;
some are covered indirectly, and `pytest --cov` should decide.
- `routes/inventories.py`: `files()` (line 168, including the `source` argument), `hosts()`
  (343), `sync()` (363) and `inventories_of`/`inventory` appear only in `test_route_access.py`
  (`:72` queries `/api/inventory/files` with `{"slug": "web"}` and no source; `:138` the sync
  route), which checks access, not answers. `source_file`, `check_source_file` and
  `save_source_file` do have tests (`test_inventory_sources.py:484-520`).
- `inventory_runs.py` (`ReadRun`, `found_note`): reached only through the store tests
  (`test_inventory_sources.py:314,358`); `found_note` has no case for several groups or the
  "and N more" wording.
- `routes/environments.py` (build, check, test, pypi), `routes/hosts.py`: access walk only
  (`test_known_hosts.py` matches `KnownHostRoutes`, not `HostRoutes`).
- `reach.py` (`refusals`, 85 lines, a security rule), `config/references.py` (387 lines),
  `config/injection.py`, `cli.py` (`serve`, 66 lines), `hardening.py`, `auth/mail.py`,
  `ordering.py` (only `test_run_model.py`).

Refactor: write `tests/test_routes_inventories.py` for the four reads and sync (use the fixtures
in `test_inventory_sources.py:470-481`, moved to `conftest.py`, see 5.4) and
`tests/test_inventory_runs.py` for `found_note` and `ReadRun.end`. Then `test_reach.py` with one
case per bullet in the module docstring (a template using a credential its editor may not use;
a `path:` for a non-administrator).

### 5.3 Tests that reach into privates (Low)

`monkeypatch.setattr` on private names: `test_environments.py:113` (`environments._build`),
`test_ldap_timing.py:21,34` (`ldap_login._authenticate`), `test_scheduler.py:142`
(`scheduler._fire`), plus `test_environments.py` (5 more sites), `test_runner.py` (3),
`test_webhooks.py` (2). Renaming an internal breaks them silently or loudly. Where a seam is
wanted, make it public (an injected `build=` argument, as `Retention` already takes `forget`).

### 5.4 Fixtures imported from other test files (Medium)

About 50 imports of helpers from sibling test modules: `from test_routes_orgs import FakeAuth`
(15 files), `from test_config import write` (about 31 files, under three spacings),
`from test_auth import request` (3), `from test_route_access import cookie`,
`from test_inventories import hosts_in, listing, load`, `test_survey`, `test_home`, `test_examples`.
This ties every file to those four, makes renaming a test file a refactor, and breaks if pytest's
rootdir or import mode changes. Refactor: move `write`, `FakeAuth`, `request`, `cookie` to
`tests/helpers.py` (imported as `from helpers import ...`, as `conftest` already is) in one
commit; the file moves are mechanical.

### 5.5 Duplicated fixtures and waiters (Low)

`AntsibleServer(("127.0.0.1", 0), ...)` is built in 7 places (`test_auth.py:65`,
`test_local_accounts.py:76,298`, `test_real_auth.py:251,386`, `test_route_access.py:198`,
`test_server.py:50`); six files define their own `routes(tmp_path)` fixture
(`test_survey.py:138`, `test_projects.py:66`, `test_workflows.py:192`, `test_routes_launch.py:83`,
`test_survey_options.py:63`, `test_routes_credentials.py:68`); and seven helpers poll for a state
(`wait_for` in `test_runner.py:84`, `test_real_auth.py:111`, `test_inventory_sources.py:81`;
`until` in `test_run_queue.py:10`; `_wait` in `test_library.py:163`; `wait_for_runs`
`test_scheduler.py:98`; `waiting_for` `test_workflows.py:313`). Refactor: a `serving(auth, ...)`
context manager and one `wait_until(condition, seconds)` in `tests/helpers.py`.

### 5.6 Fixed sleeps (Low)

`test_one_time.py:44` 3.5 s, `test_workflows.py:270` 3 s and `:280` 2 s, `test_runner.py:140`
1 s, `:119` 0.5 s, `:186` 0.6 s, about 11 s together, each waiting for "something has
started" or "something did not happen". Replace the "started" waits with `wait_until` on the
state (`test_workflows.py:270,280`); the "did not happen" ones need a short fixed wait but could
use a smaller timeout (`test_one_time.py:44` waits 3.5 s for a 3 s child; give the child 1 s).

I found no order-dependent Python test by reading. The fixture imports in 5.4 are the nearest
coupling. I did not run the suite in random order.

---

## 6. Web code practice

### 6.1 Listener leak (Medium)

`fillpreview.js:93` adds a `click` listener on `document` inside `attachFill`, which is called per
field on every redraw: `builder.js:353,383,403,490,491` (inside draw functions), `launch.js:289`,
`scheduleform.js`. Each call leaves a listener that closes a list that has left the page.
`dom.js:154-172` (`closeOnOutside`) exists to avoid exactly this: one pair of listeners and
forgetting entries whose element is gone. Violates WS 2.4 ("remove listeners... with the thing
that made them"). Refactor: use `closeOnOutside(list, () => { list.hidden = true; })` in
`attachFill`. One commit.

Also `forms.js:211-214` installs a `MutationObserver` on `documentElement` (subtree) and a window
`resize` listener at import time, for every page that imports `forms.js`. It is frame-throttled,
but it is a module-level side effect with no way to stop it; export `startAligning()` and call
it from the page entry points, or leave it with a comment saying why it must run on all mutations.

### 6.2 ARIA that promises behavior (Low)

- `datatable.js:272,276` sets `aria-selected` on plain `<tr>` rows that are not in a `grid` or
  `treegrid`; the attribute is not valid there. The rows are focusable and respond to Enter and
  Space, so use `aria-current="true"` for the chosen row. WS 2.2 ("no ARIA is better than wrong
  ARIA").
- `fillpreview.js:41` marks the `{ }` list `role="menu"` with `menuitem` buttons, but only handles
  Escape; `newmenu.js:48-58` implements the arrow keys for the same role. Either reuse
  `newmenu.js`'s key handling or drop the roles and leave a plain list of buttons.

The shared helpers are otherwise careful: `forms.js` pairs labels and `aria-required`,
`confirm.js` uses `<dialog>` with a typed-confirmation label, `pickmany.js` and `palette.js`
implement the combobox keys. No `on...` attributes, no inline scripts, no `innerHTML` anywhere in
`antsible/web/*.js`, which meets WS 2.4 and 6.1.

### 6.3 Long lines (Low)

119 lines over 150 characters, 9 over 200 (`envtab.js` 12 of them, `inventoryform.js` 9,
`templateform.js` 7, `inventory.js` 7, `environments.js` 7, `credentials.js` 7, `builder.js` 6).
Typical: `inventory.js:90`, a four-way nested ternary of 140+ characters mapping state to a mark
(repeated at `:192`). Refactor: after 3.3, `inventory.js` can use one `stateMark(state)` function;
then wrap the 9 longest by hand and add ESLint `max-len` at 160 as a warning.

### 6.4 String-built URLs (Low)

About 50 sites build `` `api/x?y=${encodeURIComponent(v)}` `` then pass the result to
`inOrganization`, which appends `&org=` by checking whether `?` is present (`orgs.js:84-87`). Three
styles exist: template literals with `encodeURIComponent`, `URLSearchParams` (`layoutpanel.js:40`,
`webhookpanel.js:49`, `orgs.js:95`), and concatenation (`hostseditor.js:129-130`). One is
unencoded: `history.js:27` `&commit=${commit}` (the value comes from the server's own list, so
it is low risk, but WS 6.1 says encode for the place a value goes). `layoutpanel.js:41-42`
calls `reply.json()` without checking `ok`.

Refactor: `apiUrl(path, params, organization)` in `orgs.js` built on `URLSearchParams`; convert
sites as the files are touched (a mass conversion in one commit is mechanical but large, so
start with the 15 `config/file` sites in 2.3).

### 6.5 Page boilerplate and module state (Low)

Twelve page scripts (`approvals.js:29`, `app.js:78`, `artifacts.js:29`, `config.js:33`,
`credentials.js:38`, `environments.js:41`, `home.js:28`, `host.js:38`, `inventory.js:47`,
`launch.js:43`, `projects.js:49`, `workflow.js:33`) declare `let organization = ""` and later run
`organization = chosenOrganization((await readOrganizations()).organizations)`. `launch.js` has
11 module-level `let`s, `app.js` 8, `inventory.js` 8. For page scripts this is acceptable
(one page, one script), but the repeated start-up line is a shared function waiting to exist:
`await currentOrganization()` in `orgs.js` returning `{ slug, organizations }`. Low value alone;
do it with 6.4.

---

## 7. Tooling and packaging

### 7.1 No JS lint, format, types or CI (Medium)

There is no `package.json`, ESLint config, `.editorconfig` or `.github/` in the repository.
JS is checked by `node --test` and the "loads" test. WS 2.4 asks for JSDoc types checked by `tsc`
once a project has more than a few modules, and WS 2.1 asks for `complexity` and `max-depth`
linting. With 19,600 lines and 101 modules, the checks that would catch this audit's JS
findings (empty `catch`, unused exports, cycles, long functions, `==`) are not run.

Refactor (one commit): `eslint.config.js` (flat config, no dependencies beyond ESLint as a dev
tool, pinned and with `min-release-age` per WS 6.8) enabling `no-empty`, `no-unused-vars`,
`eqeqeq`, `no-var`, `import/no-cycle` (via `eslint-plugin-import-x`), `complexity` and `max-depth`
as warnings. Add a `tsconfig.json` with `checkJs` and `noEmit` and run it on the shared modules
(`dom.js`, `forms.js`, `session.js`, `orgs.js`) first. Wire both into the Containerfile line in
`source.md`.

### 7.2 Ruff and mypy settings (Medium)

`pyproject.toml:62-70`: `select = ["E4","E5","E7","E9","F","W","B","UP","S","RUF"]`; `ignore`
S104, E402, UP037. Not selected: `C90` (complexity; `server.py:_post` is 74 lines with 8
branches), `PLR0912/0913/0915` (47 functions have more than 4 parameters, 37 are over 40 lines),
`BLE` (blind except; the 22 `except Exception` are all in good order today, but nothing keeps
them so), `ARG` (would flag the three unused `signed_in_for`), `SIM`, `RET`, `T20`, `PTH`,
`ERA` (commented-out code, CS 5.2), `ANN` for public functions (CS 8.1 asks for type hints on
all public functions). `tests/*` is exempt from `S` only, which is right.

mypy (`:76-86`): `files = ["antsible"]` so tests are not checked; no `disallow_untyped_defs`,
`warn_return_any`, `warn_unused_ignores`, `no_implicit_optional`; `follow_imports = "skip"` for
`ansible.*`, so the callback plugin's calls into Ansible are unchecked (reasonable, say so).
`python_version = "3.12"` while `requires-python` and ruff `target-version` say 3.10 (see 7.4).

Refactor (one commit): add `C90`, `BLE`, `ARG`, `ANN` (public only, `ANN` with
`ignore-fully-untyped`), and set `max-complexity = 12`; add per-file ignores where a comment
already justifies the exception; turn on `warn_unused_ignores` and `warn_return_any`. Fix what
they find in follow-up commits so the first one stays reviewable. Run in the test container, as
`source.md` documents.

### 7.3 Declared dependencies (Medium)

`pyproject.toml:13` is `dependencies = []`. PyYAML is imported at module top in
`config/loader.py`, `routes/inventories.py`, `preferences.py`, `projects.py`, `environments.py`,
`inventories.py`, `notifications.py`, `handoff.py`, `config/yaml_lines.py`; `cryptography` in
`vault/sealing.py` and `auth/tls.py`. `pip install antsible` yields a server that fails on first
import. The packages declare them (`debian/control`, the spec's `Requires`), and the container
installs them (`packaging/container/requirements.txt`), so only the wheel is wrong. ansible-core
is not declared at all (not even as an extra), and the dev tool pins (`pytest 9.2.0`, `ruff
0.17.6`, `mypy 2.4.1`) are written again in `tests/Containerfile`. `[project.urls]` and
`authors` are missing.

Refactor (one commit): `dependencies = ["PyYAML==6.0.4", "cryptography==51.0.0"]` (the versions
in `packaging/container/requirements.txt`; use ranges if the distros' versions matter),
`[project.optional-dependencies] ansible = ["ansible-core==2.21.7"]`, add `urls`, and have the
Containerfile install `.[ldap,oidc,dev,ansible]` so the pins live once.

### 7.4 Python floor (Medium)

The bundled `packaging/vendor/ansible_core-2.21.7-py3-none-any.whl` says `Requires-Python:
>=3.12`. The project says 3.10 in `README.md` ("Python 3.10 or newer"), `pyproject.toml:15`
(`requires-python`), `ruff target-version = "py310"`, and `debian/control` (`Build-Depends` and
`Depends: python3 (>= 3.10)`). The RPM already knows: it uses `python3.12` on EL9
(`packaging/rpm/antsible.spec:12-16`). Tests run only on 3.12 (`tests/Containerfile`,
`python:3.12-slim`). On a distribution with Python 3.10 or 3.11, the `.deb` installs and then the
bundled `ansible-playbook` refuses to start. mypy at 3.12 hides any 3.11 or 3.12 API use.

Refactor (one commit): set all of these to 3.12 (or test and keep 3.10 truthfully, which means
dropping the bundled ansible-core 2.21 on those systems, which the release plan does not intend).
Add one test that reads `requires-python` from `pyproject.toml` and compares it with the wheel's
`Requires-Python` and `debian/control`.

### 7.5 Version in four places (Medium)

`antsible/__init__.py:3` (`0.9.0`, read by `packaging/build.py:31` and hatch),
`packaging/rpm/antsible.spec` (`Version: 0.9.0`), the top entry of `debian/changelog`, and the
file names in `README.md:16-17`. Nothing checks they agree. `CHANGELOG.md`'s `[Unreleased]`
section is already about 160 lines, so the next release needs a rename of that heading plus all
four edits, in the right order, with the Debian entry in its own format.

Refactor (one commit): `tests/test_release_versions.py` that parses all four and the top
`CHANGELOG.md` heading; fails with the list of mismatches. A `packaging/bump-version.py` can
come later; the test alone prevents the mistake.

### 7.6 Static files: `no-store` (Medium)

`server.py:104` puts `Cache-Control: no-store` on every response, including the 101 JS modules,
CSS and fonts (`_send_static`, line 628). The Launch page loads 45 modules at import depth 9 on
every visit, as sequential round trips. WS 8: HTML `no-cache` with an `ETag`, personal data
`private` or `no-store`.

Refactor (one commit): in `static_files()` (line 270) compute an ETag (a hash of the bytes) once;
`_send_static` sends `Cache-Control: no-cache` and `ETag`, and answers `If-None-Match` with 304.
Keep `no-store` for `PRIVATE_PAGES` and every API reply. Add a test beside the security-header
tests in `test_server.py`.

### 7.7 Shell scripts (Low)

`packaging/install-tree.sh` (89 lines), `first-install.sh` (72), `post-install.sh` (227),
`check-package.sh` (104) are `#!/bin/sh` with `set -eu`. CS 8.3 asks for Bash with
`set -euo pipefail` and Python once a script passes about 100 lines; here portability to a
package builder's `sh` is a stated reason, so write that reason in each header and add
ShellCheck to the test line. `install-tree.sh:36` uses GNU `tar --wildcards`; the build images
are GNU, so it works, but say so. `post-install.sh` (227 lines) is the one to consider moving to
Python.

---

## The ten refactors worth doing first

Ordered by value for effort. Each is one commit unless it says otherwise.

| # | Refactor | Why first | Effort |
|---|---|---|---|
| 1 | **One atomic writer** (2.1): `atomic.write_text(path, text, mode)`; replace the 15 hand-rolled copies | Closes the umask window and the shared temp name for files holding accounts, tokens, probes and state; deletes about 90 lines | Small |
| 2 | **One `paths.py`** (2.2): `inside`, `link_in`, `checked_path`; replace 8 copies; catch `RuntimeError` | A security rule with diverging copies; fixes a 500 on a symlink loop | Small |
| 3 | **Make the declared floor true** (7.3, 7.4, 7.5): dependencies in `pyproject.toml`, Python 3.12 everywhere, a test that versions agree | Will bite at the next release; the `.deb` can install on a system where its own ansible-core will not run | Small |
| 4 | **`replies.py`, then move `edits.py`, `run_history.py`, `org_removal.py`, `preferences.py` into `routes/`** (1.1; two commits) | Restores config -> model -> routes -> server layering; unblocks 1.2 and 1.3 | Medium |
| 5 | **Drop the dead `_age`/`signed_in_for` parameter** (3.1) | 45 signatures, a type alias and a handler line imply a rule that was removed; the access test catches misses | Medium, mechanical |
| 6 | **`readFile` everywhere** (2.3) and stop opening editors on a failed read | 15 copies; removes a case where a person types over a file they could not read | Small |
| 7 | **`web/rules.js` plus the pin tests** (2.4): one `SLUG`/`OWN_PATH`, a Python test comparing them, a shared `kind` fixture | Nine copies of a rule that gates file names, with nothing comparing JS and Python | Small |
| 8 | **Lint configuration** (7.1, 7.2): ESLint `no-empty`, `no-unused-vars`, `import/no-cycle`, `complexity`; ruff `C90`, `BLE`, `ARG`, `ANN`; mypy `warn_return_any` | Turns this audit's JS and Python findings into checks, so they stay fixed; the first run lists the dead exports (4.2) and empty catches (3.4) | Small to add, then fix in follow-ups |
| 9 | **Split `server.py`** (1.2, 3.2): `routing.py` with one `Route` type, one `_send_headers`, runs and Home views into `routes/runs.py`; `wiring.py` next (1.3) | The largest file, grown 40% since the last review, with security headers written twice | Medium (4 commits) |
| 10 | **Tests for the new inventory routes and `inventory_runs.py`** (5.2), with fixtures moved to `tests/helpers.py` (5.4) | The newest code has only access-walk coverage; moving helpers first makes the new tests short | Small to medium |

Next after these: static-file caching with ETags (7.6), the `fillpreview` listener leak (6.1),
the `format.js` and `filereview` import fixes (1.5), card-editor controls (2.5), the status
vocabulary (3.3), and splitting `openBuilder` (1.6).
