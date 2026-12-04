# Optimization audit, 2026-12-04

Read-only audit of Antsible for the goal "make the interface feel faster". Source was not changed. Numbers come from measurements in a scratch folder (synthetic runs, hosts and accounts built outside the repository), from `curl` against the demo at 127.0.0.1:8781, and from counting in the code. Anything not measured is marked **(guess)**. Web line numbers were re-checked after the checkout moved on; Python line numbers were read the same day.

## What the earlier review already covers

`2026-12-03-code-structure-and-optimization-review.md` recorded as done: the code editor loads on first use, `getfqdn()` is looked up once, run descriptions are kept until their file changes, Galaxy searches (5 min) and 1Password reads (45 s) are cached, and "every API read in the demo answers in under 8 ms". Still open from it: the editor's live check copies the organization folder each time (item 5). `2026-12-03-review-decisions.md` decides nothing about speed, caching, polling or compression, so every finding below is new.

The earlier "under 8 ms" holds for the demo's size. The measurements below show where it stops holding: runs, hosts, playbooks and accounts all grow, and several paths cost O(n) or worse per request.

## Summary

| # | Finding | Impact | Cheapest fix |
|---|---|---|---|
| 1 | Every `api/runs` request re-reads `accounts.json` about 3 times per run | High | Cache accounts by file mtime; compute `_everywhere` once per request |
| 2 | Run page polls the whole runs list every 0.8 s, and the server runs `runs_in` twice per request | High | Fetch the list rarely; build the allowed set once |
| 3 | Static files: `no-store`, no ETag, no gzip, HTTP/1.0 (one connection per file), backlog 5 | High | `protocol_version = "HTTP/1.1"`, ETag + `max-age=0`, gzip, `listen(128)` |
| 4 | 20-45 module requests per page in a 4-level waterfall, then 2-3 sequential API hops before data | High | `modulepreload` links in the HTML; start `api/orgs` in the head; fewer repeated `api/session` and `api/preferences` calls |
| 5 | `log_view` rebuilds every log line on every poll, even when nothing changed | High for big runs | Return early when `since` is current; cache groups per model version |
| 6 | Inventory reads: `saved()` merges everything several times per request; the host page builds all hosts to show one | High for large inventories | One merge per request; `host_count` and names without merging |
| 7 | Project page parses every playbook's YAML with the pure-Python loader on every click | Medium-High | Cache by (path, mtime, size); use `CSafeLoader` |
| 8 | Polls never pause in a hidden tab, and nothing sends 304 | Medium | `visibilitychange` guard; ETag on list replies |
| 9 | Config watcher fingerprints `.git`, so each save causes a second reload and two more git calls | Medium | Skip names starting with `.` in `fingerprint` |
| 10 | Inventory read runs `ansible-inventory` twice per source, each with full preparation | Medium | Prepare once and run both in parallel, or derive one from the other |
| 11 | Home polling with more than 8 running runs thrashes the 8-run model cache | Medium | Raise `MAX_CACHED_RUNS` above `RUNNING_LIMIT` |
| 12 | Runs table rebuilt whole every 5 s; filter redraws on every keystroke | Low-Medium | Skip draw when data is unchanged; debounce search |
| 13 | Scheduler writes each organization's state file every 15 s | Low | Save only when something besides `checked` changed |
| 14 | Startup imports take about 0.27 s; test suite has about 13 s of fixed sleeps | Low | Lazy-import `smtplib`/`cryptography`; leave tests alone |

---

## 1. Page load

### 1.1 Static files are sent in the slowest way available (High)

Evidence:

- `server.py:104` puts `Cache-Control: no-store` on every response, including scripts, styles, fonts and the icon. `PRIVATE_PAGES` (`server.py:111`) already separates the five HTML pages that show run data from everything else, so the JS, CSS and fonts hold nothing private. Confirmed with `curl -D -`: `/inventory.js`, `/base.css` and `/app.js` all answer `HTTP/1.0 200 OK`, `Cache-Control: no-store`, no `ETag`, no `Content-Encoding`, even with `Accept-Encoding: gzip`.
- `grep` for `ETag`, `If-None-Match`, `gzip` in `antsible/*.py` finds nothing.
- `_send_static` (`server.py:628`) reads the file from disk on every request (`read_bytes`), which is fine at 1 ms, but nothing lets the browser skip the download.
- The handler never sets `protocol_version`, so `BaseHTTPRequestHandler` speaks HTTP/1.0 and closes the connection after each reply (the curl output above shows `HTTP/1.0`). Every module, style and font pays a new TCP connection, and with TLS a new handshake. The TLS handshake is done in each connection's thread (`server.py:791`), so it costs CPU on a server that is already creating a thread per request.
- `ss -ltn` shows the demo listening with backlog 5 (`Send-Q 5`), the `socketserver` default for `request_queue_size`. A browser opens 6 connections at once and a page needs 40-60 requests, so on a busy or slow-accept moment the accept queue can fill and the client's SYN is retried after about 1 s **(guess: not reproduced on loopback)**.
- Page weight per visit, uncompressed against gzip level 6 (measured from the import graph): `index.html` 142 KB JS (48 gz) + 117 KB CSS (25 gz); `inventory.html` 361 KB JS (118 gz); `launch.html` 378 KB JS (123 gz). Fonts add 59 KB (woff2, already compressed). All JS and CSS together is 1,082 KB raw, 328 KB gzipped. With no-store, all of it is fetched again on every page change.

On loopback all of this costs under 10 ms per file, which is why it does not show in the demo. Over a LAN or the internet it is round trips: **(guess)** at 30 ms RTT, a page with 45 requests over mostly new connections spends several hundred ms in handshakes alone.

Fix, in order of value:

1. `Handler.protocol_version = "HTTP/1.1"`. Every reply already sets `Content-Length` (`_send`, `server.py:652`). Check the two error paths that reply before reading a POST body (`_refuse`, the cross-site refusal at the top of `_post`): send `Connection: close` there, or read and drop the body, so a kept-alive connection does not misparse the leftover body as the next request. The existing 30 s `timeout` ends idle connections.
2. For non-private static files send `Cache-Control: no-cache` (store, but always revalidate) plus an `ETag` built from the file's size and mtime (`f"{st.st_mtime_ns:x}-{st.st_size:x}"`), and answer `If-None-Match` with 304. Keep `no-store` on `PRIVATE_PAGES` and on `/api/`. A 304 costs one small request but no body, and the SECURITY.md line (`no-store` on every response) needs a one-line amendment saying "except unauthenticated static assets".
3. Compress text types (js, css, svg, html that is not private, `guide/*.md`) with gzip once at start-up, next to `STATIC_FILES`, keeping the compressed bytes in memory (`static_files()` already scans once). Serve it when `Accept-Encoding` contains gzip. This is stdlib `gzip`, about 30 lines. Also gzip the large JSON replies (`api/runs`, `api/hosts`, `api/inventory`, `lines`) when over 8 KB: `api/hosts` at 2,000 hosts is about 1.6 MB.
4. `request_queue_size = 128` on `AntsibleServer`.
5. A longer cache is possible later by putting a version in the file names, but that needs a build step the project does not have, so revalidation is the right fit.

### 1.2 Module waterfall and what happens before first data (High)

Measured from the import graph (`antsible/web/*.html` entry module, static `import` only):

| Page | Modules | JS raw / gz | Waterfall levels | Requests for the page (HTML, CSS, theme.js, icon, modules, fonts) |
|---|---|---|---|---|
| index.html (Home) | 18 | 142 KB / 48 KB | 4 | about 29 |
| runs.html | 23 | 174 / 58 | 4 | about 34 |
| run.html | 29 | 241 / 80 | 4 | about 40 |
| host.html | 20 | 138 / 47 | 4 | about 31 |
| projects.html | 34 | 273 / 91 | 4 | about 45 |
| inventory.html | 42 | 361 / 118 | 4 | about 53 |
| launch.html | 45 | 378 / 123 | 4 | about 56 |

The browser cannot fetch a module before it has parsed the one that imports it, so the entry is level 1 and its deepest dependency is level 4. Counting what comes before the page's own data:

1. HTML.
2. Entry module (plus the three style sheets and `theme.js`, in parallel).
3-5. Three more levels of modules.
6. `api/orgs`, awaited by every page's `start()` before anything else (for example `home.js:210`, `runs.js` start, `inventory.js` start). The navbar reads it too, memoized in `orgs.js`.
7. The page's data (`api/runs`, `api/inventories`, ...), after `chosenOrganization` returns.

So first data arrives after about 7 sequential round trips, each on its own connection today. Nothing is preloaded: no `modulepreload`, and fonts are discovered only after `base.css` is parsed (`base.css:39-42`), then fetched late with `font-display: swap`, so text first paints in a fallback face and then re-flows.

Also on every load, repeated reads of the same data:

- `api/session` is fetched at least twice by the navbar (`navbar.js` `adminEntries` and `accountEntry`, both through the unmemoized `readSession`, `session.js:7`), plus once more by `app.js`, `launch.js`, `people.js` or `profile.js`.
- `api/preferences` is fetched by `navbar.js:277`, `panels.js:40`, `accent.js:71`, `datatable.js:62` and `changesummary.js:21`: up to four or five times on one page.
- `home.js` "Get started" (`drawGetStarted`) fetches `api/projects`, `api/inventories`, `api/templates` and `api/schedules` for a new organization; `api/inventories` merges every inventory (see 2.3).
- The Ctrl+K palette (`palette.js:67`, `gather`) fetches templates, workflows, inventories, hosts, runs and `guide/contents.md` the first time it opens. `api/hosts` there is the heaviest (see 2.3).

Fix:

- Generate `<link rel="modulepreload" href="...">` for each page's module closure and add them to the page at serve time. The server already rewrites HTML for the CSP nonce (`_send_static`); a small table built at start-up from the same import scan as this audit (a test can check it stays current) turns 4 serial levels into one parallel batch. This is the stdlib-only equivalent of bundling and keeps the no-build rule. With HTTP/1.1 keep-alive and gzip this makes a full inventory page cost one batch of about 40 small cached 304s on a repeat visit.
- Add `<link rel="preload" as="font" type="font/woff2" crossorigin href="fonts/Inter-Regular.woff2">` for the two fonts used above the fold (Inter regular and 600) in every page head.
- In the head, a tiny inline-free approach: `theme.js` is already a blocking script, so it can also start `fetch("api/orgs")` and `fetch("api/session")` and park the promises on `window`; `orgs.js` and `session.js` then use them. That moves the data requests from step 6 to step 1. (The CSP allows only `'self'` scripts, so this must live in `theme.js`, not inline.)
- Make `readSession()` memoize like `readOrganizations()`, and add one shared `readPreferences()` in `session.js`, used by the five callers above. Saves 3-5 requests per page.
- Combine the repeated "get started" calls only if Home is slow in practice; it runs just for new organizations.

CSS: `tokens.css` 13 KB + `base.css` 39 KB + `pages.css` 66 KB are render-blocking on every page (117 KB raw, 25 KB gzipped); `run.html` loads `run.css` (33 KB) in place of `pages.css`. Gzip fixes the transfer. Splitting `pages.css` per page would be a larger job for a smaller gain **(guess)**; do it only if a coverage check shows most of it unused on most pages.

## 2. API cost per request

### 2.1 Accounts file re-read for every permission check (High)

`LocalAccounts._load` (`auth/local.py:188`) opens, reads and JSON-parses the whole accounts file and builds an `Account` for each entry on every call. It is reached by `must_change` (`auth/local.py:215`), called from `AuthService.needs_new_password` (`auth/service.py:117`), which `is_admin` (`service.py:80`) and `may_view` (`service.py:91`) call. `OrgRoutes._everywhere` (`routes/orgs.py:107`) calls `is_admin`, and `_can` (`routes/orgs.py:113`) calls `_everywhere` on every single check.

So every authenticated request reads `accounts.json` at least twice (`may_view` then `is_admin`), and each run in a list adds more.

Measured: `must_change` costs 30 µs with 5 accounts and 217 µs with 50 accounts. With 2,000 runs and 20 accounts, `OrgRoutes.runs_in` took **202 ms**; with `must_change` stubbed to a constant it took **6 ms**. A profile attributes 0.248 of 0.281 s to `must_change` / `_load`. That is 97% of the time.

Fix (smallest first):

1. Cache `_load` by the file's `(st_mtime_ns, st_size)`: `stat` once, and reuse the parsed dict when it matches. `_save` already uses `os.replace`, so the key changes on every write. This makes each check a `stat` (about 2 µs) and keeps "rules apply afresh" true, because a change still shows at once. Keep the lock.
2. In `runs_in` and `RunHistory._deletable`, call `self._everywhere(person)` once before the loop and pass the answer in, rather than once per run.

### 2.2 `api/runs` does the whole job twice (High)

`server.py:517-529` (the `api/runs` branch):

- `orgs.runs_in(who, org, store.list_runs())` runs once.
- `self.server.history.can_delete(who, org)` then calls `_deletable` (`run_history.py:49`), which calls `list_runs()` and `runs_in(...)` again, then `allows(...)` once more per finished run (`run_history.py:58`).
- `launch_facts(run)` per run (`server.py:808`): cached up to `MAX_FACTS` = 5000; when the cache is full it is cleared, and every run is read from disk again on the next request. A runs list longer than 5,000 therefore re-reads launch records on every request **(guess about how often, but the clear-on-full logic is in the code)**.
- `cancellable` (`routes/launch.py:509`) reads one launch record per running run, every request.
- The reply carries `hosts` for every run (`runs.py:223`, `host_results`), a map of every host's result. With 20 hosts a run entry is about 420 bytes; a run on 1,000 hosts is about 30 KB **(guess from entry shape)**.

Measured with 2,000 synthetic finished runs (200 events each): `list_runs` cold 613 ms (0.3 ms per run, one-time after start), warm 19-24 ms (glob, sort and a `stat` per run), JSON 838 KB and 6 ms. Add 2 x 200 ms for `runs_in` at 20 accounts (2.1) and the request is about **450-500 ms and 840 KB**, CPU-bound on the GIL, so it slows every other request while it runs.

Runs are kept forever by default (`config-reference.md`: `retention.runs.days` forever, `keep` all), and each inventory read adds a run (`inventory_store.py` `_start_run`), so this list only grows. At 10 runs a day it passes 2,000 in about 7 months.

Fix:

- After 2.1, compute `deletable` from the already filtered `runs` list: pass `runs` into `can_delete` (add an optional argument) so the listing and the filtering are not repeated.
- Page the list: `api/runs?limit=200&before=<id>`, with the page asking for more on "Show all". The table already shows 300 rows at a time (`datatable.js:36`), so the rest is wasted transfer.
- Send `hosts` only in `api/home` and `routes/hosts.py`, which need it. Add a `?hosts=0` default for the Runs page, or send only the count and the worst result.
- Prune `RunStore._described` when `list_runs` sees a path gone (it never forgets a removed run except through `delete`), and replace `_facts.clear()` with dropping the oldest half.

### 2.3 Inventory listings merged repeatedly (High with large inventories)

`InventoryStore.saved` (`inventory_store.py:211`) re-reads the JSON file, merges all sources (`merged`), then calls `merged` again per source just for `host_count` (`inventory_store.py` around the `entry["host_count"]` line). Callers:

- `InventoryRoutes._view` calls `saved` once per inventory. `inventories_of` (`routes/inventories.py:146`) therefore merges every inventory just to show names and counts.
- `inventory()` (`:157`) calls `_view` (one `saved`) and then `saved` again: 2 per request.
- `files()` (`:168`) calls `_view` only to read `can_edit`, a full merge to read one boolean.
- `hosts()` (`:343`) calls `saved` once per visible inventory, then again per inventory in the `inventories` list at the end: 2 per inventory, and `_visible` twice.
- `host()` in `routes/hosts.py:49` calls `hosts()` (all hosts in all inventories, with every host's effective variables) and then picks one by name with `next(...)`.
- `server.py` `host_names`/`group_names` (set around `server.py:731`) call `saved` for every inventory, and `CredentialRoutes.set_secret` calls `host_names` twice (`_routine_fields`, `_in_host_names`) and `group_names` once: three full passes per secret save.

The inventory page's `refresh()` (`inventory.js:456`) fetches `api/inventories`, `api/hosts` and `api/schedules` in parallel, then `drawMain` fetches `api/inventory?slug=` (`inventory.js:248`) after them. While a read is running it repeats all four every 2.5 s (`inventory.js:276`).

Measured on synthetic listings with 30 variables per host: 500 hosts: file 252 KB, parse 2 ms, merge 2 ms (9 ms with two sources). 2,000 hosts: file 1.5 MB, parse 14 ms, merge 7 ms (48 ms with two sources), reply 1.6 MB. 5,000 hosts: file 3.9 MB, parse 37 ms, merge 18 ms (238 ms with two sources), reply 4 MB. A single `saved()` at 2,000 hosts with one source is about 28 ms; the inventory page's four calls at 3 inventories do about 11 `saved()` = **about 300 ms of server CPU and 3+ MB per refresh**, every 2.5 s during a read. The listing file stores each host's variables twice (`host_vars` and `effective`) besides the separate saved export for runs.

Fix:

- Split `saved` into `summary()` (state, time, message, per-source states and host counts, read from the file but with the count taken from `len(listing["effective"])` or stored at write time in `_sync_source`) and `listing()` (the merge). `inventories_of`, `files`, `_view`, `hosts()`' inventory list and the credentials name checks use the summary or a name-only reader.
- Memoize the merged result per `(file mtime, size)` in the store, as `RunStore` does for descriptions. Writes already use `os.replace`, and `_busy` state is applied after the cached merge.
- `host()` should look for one host by name in the saved listings, not build the whole table. Store a `names` index at write time, or do the same loop `hosts()` does but keep only the match.
- On the inventory page, do not re-fetch `api/hosts` while a read is in progress; only `api/inventory` changes. Fetch `api/inventory` in parallel with the other three (the slug comes from the address hash).
- Drop `vars` from `api/hosts` rows and give the all-hosts table a variables request on demand, or limit it to the selected columns. The palette needs names only.

### 2.4 `log_view` rebuilds the whole log every poll (High for big runs)

`routes/runs.py:126`: `groups = log_groups(model, order)` is built before it checks `since`, so a poll with nothing new still formats every line (`cell_lines`, `dump` JSON, a dataclass `replace` per line). `server.py:595` (`_send_lines`) does this inside `run.lock`, which also blocks the run's `state` poll from other tabs. In arrival order, one new result sends every group (`routes/runs.py:134`, 616 KB at 5,000 results).

Measured (synthetic, `ok` results with an 80-character `stdout`):

| Results | `log_view` full | with nothing new | arrival order, one change | `state_view since=now` |
|---|---|---|---|---|
| 500 | 7 ms (68 KB) | 3 ms | 3 ms (68 KB) | 0.1 ms |
| 5,000 | 27 ms (616 KB) | 26 ms | 28 ms (616 KB) | 0.2 ms |
| 50,000 | 308 ms (6.2 MB) | 345 ms | 331 ms (6.2 MB) | 2.8 ms |

The page asks every 0.8 s while a run goes (`app.js:372`, `liveRefresh`), so a 5,000-result run costs the server about 3% of one core and a 50,000-result run (500 hosts x 100 tasks) most of one core per open tab.

Fix: return `{"version", "order": [...], "groups": []}` at once when `model.version <= since` (no formatting); for playbook order, build only groups whose task version is above `since` (the groups are per task; `Play.ordered_tasks()` already exists); cache `log_groups` per `(id(model), model.version, order)`; format outside `run.lock` by copying the changed cells first. For arrival order, send only groups after the first changed one **(guess: needs care, the order shifts)**.

### 2.5 Other per-request repetition

- **Run page poll.** `app.js:372` (`poll`) fetches `api/runs` (the full list from 2.2) every 0.8 s only to refill the run picker `<select>` and notice a deleted run (`app.js:312`). It does `JSON.stringify(runs)` on the reply as a change check. The run list needs refreshing every 15-30 s, or when the current run's outcome changes; the live loop should be `state` + `lines` only.
- **`api/templates`** (`routes/launch.py:209`) reads and parses each project's `ansible.cfg` once per request (`_cached_config`), plus builds a large dict per template. It is called by the palette, Home's get-started, the launch page. Cache `read_project_config` by file mtime.
- **`api/workflow-runs`** (`routes/workflows.py:194`; `workflow_engine.py:212`) reads and parses up to 200 JSON files per call. `workflow.js:171` calls it every 1 s while a workflow runs, then `api/workflow-run` after it. **(guess)** 10-30 ms per call. Fix: only fetch the list when the page loads or every 10 s; poll only `api/workflow-run`.
- **`api/schedules`** (`routes/schedules.py:50`) computes 200 future times per schedule (`AGENDA_MAX`) though the page uses 5 plus the next 7 days. Measured: 0.6-0.9 ms per schedule for daily/weekly/monthly rules (the monthly case hits `MAX_DAYS` 800). 100 schedules is about 100 ms per call, every 30-60 s per tab. Low; ask for the number of times that fit in a week, capped at 200.
- **Search** (`routes/runs.py:143`): `searchable_text` re-serializes every cell with `json.dumps` per query. Low, until runs reach tens of thousands of results; cache the lower-cased text per cell version.
- **Home** (`home.py:67`): `RUNNING_LIMIT` is 12, but `MAX_CACHED_RUNS` is 8 (`runs.py:26`). With 9-12 runs going, each `api/home` poll (2 s) evicts and rebuilds models from the start of `events.jsonl` for the oldest ones. Also `progress_of` walks all cells 4 times per running run. Fix: `MAX_CACHED_RUNS = 16`; `progress_of` in one pass.
- **Host page** (`routes/hosts.py:49`): if the host has no facts, `facts_of` reads up to 100 `facts.json` files in sequence (`FACTS_LOOK`). Fine for most; remember the newest run with facts per host (a small index file) if hosts without facts are common **(guess)**.

## 3. Polling and live updates

Every timer in `antsible/web/*.js`:

| Page | Interval | What it fetches | Stops when hidden | Incremental | Notes |
|---|---|---|---|---|---|
| run (`app.js:372`) | 0.8 s running (`display.refresh_ms`), 5 s idle | `api/runs` (full list), `state?since=`, `lines?since=`, `launch-of` on change | No | Yes for state and lines; no for the list | The list is the heavy part (2.2) |
| runs (`runs.js:274`) | 5 s | `api/runs`, `api/queue` | No | No | Redraws the table each time (4) |
| home (`home.js:166`) | 2 s with running runs, else 10 s | `api/home` | No | No | Plus `api/schedules` every 60 s (`home.js:180`) |
| workflow (`workflow.js:171`) | 1 s running, 10 s idle | `api/workflow-runs`, `api/workflow-run` | No | No | Two sequential requests |
| step workflow (`stepworkflow.js`) | 1.5 s | the run | No | No | Stops once ended |
| inventory (`inventory.js:276`, `:320`) | 2.5 s while syncing; 1 s for read output | four calls (2.3); `lines?since=` | No | Lines only | `drawOutput` rebuilds every output line |
| projects (`projects.js`) | 1.5 s while syncing | project list, one project | No | No | Each `api/project` parses all playbooks (2.6) |
| environments, envtab, library | 3-4 s while building | environment lists | No | No | |
| approvals (`approvals.js:98`) | 5 s | approvals | No | No | Good: skips redraw when the data key is the same |
| schedules (`schedules.js:290`) | 30 s | `api/schedules` | No | No | Skips while the form is open |

No file uses `visibilitychange` or `document.hidden` (grep over `antsible/web/*.js`). A forgotten tab on the run page keeps sending three requests every 0.8 s, and once a run ends, `api/runs` every 5 s forever. Several tabs multiply it.

Fixes:

1. One helper in `session.js`, for example `every(ms, fn)`, which runs `fn`, waits, skips the turn while `document.hidden`, and runs at once on `visibilitychange`. Replace the `setTimeout`/`setInterval` loops with it.
2. ETag/304 on the list replies (`api/runs`, `api/home`, `api/inventories`, `api/workflow-runs`): hash the JSON body (`hashlib.blake2b`, 16 bytes), send `ETag`, answer `If-None-Match` with 304. The browser's `fetch` revalidates automatically when the reply carries `Cache-Control: no-cache` with an ETag (these API replies carry `no-store`, so they need `no-cache, private` for this). This saves transfer and client parsing, not server CPU, unless the version is known without building the body: for `api/runs`, a cheap version key is the max `(mtime, size)` over `list_runs` plus the config's `loaded_at`.
3. SSE is a larger change (a long-lived thread per tab, since the server is thread-per-connection) and is not needed once the above is done. The run page already has `since=` and is cheap per poll after 2.4 and removing the list fetch.

## 4. DOM work

- **Runs table.** `runs.js:274` replaces `runs` and calls `table.draw(shown)` every 5 s (`draw`, `datatable.js:226`), which sorts, filters and rebuilds every row (up to `SHOWN_AT_ONCE` = 300 rows x columns of new elements, with listeners). It destroys hover, focus and the text selection and resets scroll in the table body each time. Fix: compare a key of `JSON.stringify(rows)` (as `approvals.js` and `app.js`' run picker already do) and skip when unchanged; for changes, update only rows whose key's data changed.
- **Show all** (`datatable.js:293`) renders every row with no virtualization: 10,000 runs or 5,000 hosts means tens of thousands of nodes. Fix: render in chunks of 300 with an "x more" row, or an `IntersectionObserver` sentinel.
- **Search typing.** `datatable.js:123`: each keystroke runs `draw()` over all rows, building a joined text per row per column (`searched`, `datatable.js:55`); the host table's variables column builds `key=value` strings for every variable of every host. At 2,000 hosts x 30 variables **(guess)** that is 50-100 ms per keystroke. Fix: debounce 120 ms, and cache the searchable string per row.
- **Inventory read output.** `inventory.js:292` `drawOutput` rebuilds every line each second while a read goes, and re-measures scroll. Fix: append only the new groups.
- **Run page log.** Good: `renderLog` (`logpane.js:178`) syncs children by key, long logs are cut to `MAX_LINES` = 4,000, and `cellsOfTask` uses an index. Remaining: `readLog` (`logpane.js:73`) rebuilds all group objects every render; `renderLog` calls `log.groups.find` per group id (O(groups²)); `redraw` (`app.js:132`) reads `getBoundingClientRect` for every line in `readingPosition` before drawing, a forced layout per poll. These are Low until runs have thousands of tasks.
- Listeners added per redraw: rows in `datatable.js` and `runs.js` add click/keydown listeners to every new row, but the rows are discarded with them, so there is no leak; the cost is the allocation per redraw.

## 5. Server concurrency

- **Thread per request.** `AntsibleServer(ThreadingHTTPServer)` with `daemon_threads` (`server.py:696`) and HTTP/1.0 means one thread created per request. Cheap in CPython; the real limit is the GIL, so the CPU-heavy paths in section 2 matter more than thread count. With keep-alive (1.1) threads become per connection and stay up to `IDLE_SECONDS` = 30 s.
- **Locks over slow work.** `run.lock` is held across `log_view`, `search_view` and `render` (`server.py:595-615`), so one slow build blocks every other request for that run. Format outside the lock from a snapshot (2.4). `Scheduler.tick` holds its `_lock` while it launches, preparing secrets and starting a process, so a slow launch delays other schedules in the same pass; fine at today's schedule counts.
- **Subprocesses on request paths.** Saving a config file runs three git commands under a lock in the request (`config/history.py:commit`: `add`, `diff --cached`, `commit`) **(guess)** 30-80 ms. The launch page's host check (`launchcheck.js:133` -> `Listings.preview`) runs `ansible-playbook --list-hosts` with full preparation, seconds, and only on the button, so acceptable; a short cache keyed by template, values and inventory read time would make repeat checks instant. Project sync, inventory reads and environment builds run in background threads, correct.
- **Blocking waits.** `InventoryStore._read_now` (`inventory_store.py`, around line 306) and `ready_for_use` can make a *launch* wait for an inventory read (up to `READ_WAIT_S` 180 s, polling every 0.2 s) when the saved copy is missing or past its cache time. By design, but it shows as a slow Launch click. Show "reading the inventory first" in the launch confirmation **(UX note)**.

## 6. Background work

- **Two `ansible-inventory` runs per source.** `_sync_source` (`inventory_store.py:358`) calls `list_inventory(..., export=False)` then `list_inventory(..., export=True)` one after the other. Each call (`running/listings.py:193`) builds a private folder, hands over secrets from the vault, resolves source paths (for a project source that can touch the project's files), builds collections and may build a sandbox. For a dynamic source (cloud API) the API is asked twice. Fix, easiest first: run both commands in two threads, sharing one preparation (halves wall time); or derive the effective view from the export with the existing `_effective()` (`inventory_store.py:107`), which already does this for several merged sources, and keep the second run only for cases it cannot match (`ansible_group_priority` is handled; vars plugins and `group_vars/` are applied by Ansible the same way in both modes **(guess: test against real Ansible before relying on it)**).
- **Config watcher.** `fingerprint` (`config/watcher.py:36`) walks the config folder every 2 s (`POLL_SECONDS`), skipping only `preferences`. `ConfigHistory` makes that folder a Git repository, so 28 of the 29 files in a fresh test copy were under `.git`, and the count grows with every saved change (loose objects, `logs`, refs). Tested: after a Git commit that touched no config file, the fingerprint changed; so after every save in the pages, about 2 s later the watcher reloads the whole config again and runs `commit_outside` (`routes/orgs.py:303`: `git add --all` and `git diff --cached`). A no-op `git add` changed the fingerprint once, then settled, so there is no loop. Fix: in `fingerprint`, drop names starting with `.` from `folders` and `names` (the loader already skips hidden names, `config/loader.py:195`).
- **Scheduler.** `tick` (`scheduler.py:144`) runs every 15 s and `_save`s each organization's state file even when only `checked` changed (`_due` always sets `record["checked"]`): a write, `chmod` and rename per organization every 15 s, 5,760 times a day per organization. Fix: save only when something other than `checked` changed, and store `checked` once per tick, not per schedule, or keep it in memory with the saved copy written on fire.
- **Retention** runs 10 minutes after start and then daily; it uses `list_runs`, which is cheap when warm. It does a cold scan of every run file after start (0.3 ms per run measured, so 600 ms for 2,000). Acceptable.
- **Workflow engine** loops every 0.5 s per running workflow (`workflow_engine.py:40`) and saves only on change: fine.

### 2.6 Project page parses every playbook (Medium-High; belongs with 2 but listed here for the project flow)

`ProjectFiles.playbooks` (`projects.py:281`) lists up to `MAX_PLAYBOOKS` = 200 files and calls `plays_of` on each (`projects.py:103`), which runs `yaml.compose(text, Loader=yaml.SafeLoader)`, the pure-Python loader. It runs for every `api/project` (each click on a project, and each sync poll) and again for every `api/playbook` click (`routes/projects.py:175`, which calls `playbooks()` only to check the path is a known playbook). `inventory_files` also walks the repository breadth-first, opening file heads.

Measured: 200 playbooks of 3.5 KB each take **1.49 s** (7.4 ms each). A real repository with 20 playbooks is about 150 ms per click **(extrapolated)**. `yaml.CSafeLoader` is available here (`hasattr(yaml, "CSafeLoader")` was true) but is not used.

Fix: (1) cache by `(path, st_mtime_ns, st_size)` inside `_playbooks_in`, a dict that holds the parsed `plays`; (2) use `getattr(yaml, "CSafeLoader", yaml.SafeLoader)` in `plays_of`; (3) in `playbook()`, check the path against the cached list. `compose` with `CSafeLoader` works the same way and keeps the "never constructed" safety property.

## 7. Startup and tests

- `import antsible.cli, antsible.server` takes 0.42 s wall (0.27 s of import time in `-X importtime`). The big parts: `antsible.auth.mail` 54 ms (`smtplib`), `antsible.auth.tls` 30 ms (`cryptography.x509`), `antsible.config.workflows` 29 ms (`jinja2` through `conditions`), `config.loader` 64 ms. Importing `smtplib` and `cryptography` where they are used would take about 85 ms off start, but only matters for the CLI commands that exit quickly (`antsible-playbook` and the like, which are meant to feel instant). Low.
- The server builds many objects before it serves, and runs `history.start()` (a `git init`/`add`/`diff`/`commit`, `cli.py:142`) synchronously before listening. With a large config folder that is the largest start-up cost **(guess; not measured, the demo config folder is not visible from here)**. Run it in a thread after the socket is open.
- Tests: 516 `def test_` functions in 71 files plus 26 web tests; the Python tests contain 27 `time.sleep` calls adding up to 13 s of fixed waiting (mostly `test_runner.py`, `test_workflows.py`, `test_one_time.py`, `test_library.py`). `pytest-xdist` is not in the dev dependencies. I did not run the suite, because the checkout is being edited. Suggestion: replace the fixed sleeps with polling for the condition (a `wait_until(predicate, timeout)` helper in `conftest.py`), which usually cuts them to a few hundred ms. Low value compared with everything above.

## Top 10 changes for a faster-feeling interface, quickest wins first

1. **`protocol_version = "HTTP/1.1"` and `request_queue_size = 128`** in `server.py` (about 5 lines, with the two body-less error paths set to close). Ends one connection and handshake per file, and the backlog of 5.
2. **Pause polls in hidden tabs** with one `every(ms, fn)` helper replacing the timers (about 25 lines in `session.js`, then a mechanical edit of the 10 pollers). Stops background load immediately.
3. **Cache the accounts file by mtime** in `auth/local.py` (`_load`) and compute `_everywhere` once per request in `runs_in` and `_deletable`. Measured 202 ms to 6 ms for 2,000 runs, and every request stops re-reading the file.
4. **Stop polling `api/runs` from the run page every 0.8 s** (`app.js:312`, `:372`): refresh the picker every 30 s. Removes the heaviest of the three requests per live poll.
5. **ETag, `no-cache` and gzip for static files** (`server.py:104`, `:628`), keeping `no-store` for private pages and `/api/`. Page weight falls from 1,082 KB to about 330 KB and repeat visits become 304s.
6. **`modulepreload` links, font preloads, and one shared `readSession`/`readPreferences`, with `api/orgs` and `api/session` started from `theme.js`.** Turns 4 serial module levels into one batch, and saves 3-5 duplicate requests per page.
7. **`log_view` early return and cache** (`routes/runs.py:126`): nothing new means no formatting. Keeps big live runs smooth (345 ms to under 1 ms per idle poll at 50,000 results).
8. **Run `runs_in` once in `api/runs` and page the list** (`server.py:517`, `run_history.py:49`): `limit`/`before`, drop `hosts` from the list reply. The list stays fast as runs accumulate (they are kept forever by default).
9. **Inventory store: one merge per request, cached by file mtime; `host()` finds one host without building all** (`inventory_store.py:211`, `routes/hosts.py:49`, `routes/inventories.py`). Takes the inventory page from about 11 merges and 3+ MB per refresh to one.
10. **Cache playbook scans and use `CSafeLoader`** (`projects.py:103`, `:281`): the project page goes from 1.5 s for 200 playbooks to a few ms on a repeat click. Skip hidden names in `config/watcher.py:fingerprint` in the same pass (one line; removes the second reload after every save).

Not recommended now: bundling or minifying (needs a build step; `modulepreload` and gzip get most of the gain), SSE (the `since=` polls are cheap once 2.4 and the list fetch are fixed), virtualised tables (render in chunks first).
