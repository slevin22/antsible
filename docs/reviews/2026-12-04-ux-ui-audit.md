# UX and UI audit (2026-12-04)

How Antsible feels to set up and use from nothing, where it is clunky or redundant, and what
would make it faster, more intuitive and more of one piece. It builds on
`2026-12-03-ux-review-and-ideas.md` and `2026-12-03-first-run-walkthroughs.md`; items from those
are named only where their state changed or they are still the largest problems.

## How it was done

A fresh server at HEAD (`048f740` plus the other session's later commits), no config but plain
HTTP, a folder `/srv/lab` with `site.yml` and `hosts.ini`. Walked in the browser at 1300×850,
1800×950 and 375×812: setup code, first administrator, project, template, first run, then
inventory (several sources, reads, editing a source's file), credential, schedule, People,
Server settings, Configurations. Every claim below was seen on screen; those marked *(code)*
were then confirmed in the source. Judged against `GUI standards.md` (sections 7 to 11 and the
checklist).

## Summary

| # | Finding | Kind | Size of gain | Effort |
|---|---|---|---|---|
| 1 | The page bar shows icons with no labels on any window under about 930 px tall | Intuitive | High | Small |
| 2 | A first run takes 11 clicks and two review screens; most of it can be one step | Faster | High | Medium |
| 3 | Review screens: Save sits at the bottom of an empty pane; new files get a review that says nothing | Faster | High | Small |
| 4 | Five ways of making a thing, three ways back, four words for saving | Cohesive | High | Medium |
| 5 | Forms show everything at once, in three columns | Intuitive | Medium | Medium |
| 6 | A new credential cannot be given its secret in the form that makes it | Clunky | High | Medium |
| 7 | Every launch asks "Run …?" and says the hosts were not checked | Redundant | Medium | Small |
| 8 | File and folder words reach people who never open a file | Intuitive | Medium | Small |
| 9 | Home is four empty panels on a new install, and loses its guide after one run | Intuitive | Medium | Small |
| 10 | Background drawings sit behind text and controls | UI | Medium | Small |
| 11 | Panel handles render as stray dots above headings | UI | Low | Small |
| 12 | Configurations' side panel holds three unrelated things, one a table too wide for it | UI | Low | Small |
| 13 | Dimmed bar entries for pages not built look broken | Intuitive | Low | Small |
| 14 | Who the administrators are is not on People | Intuitive | Medium | Small |
| 15 | Credentials' first screen leads with 1Password not being installed | Redundant | Low | Small |
| 16 | Stale words: "Configurations, Instance" in the default org.yml; empty states naming buttons that do not exist | Cohesive | Low | Small |
| 17 | The run page cuts the play recap and leaves icon columns unexplained | UI | Low | Small |
| 18 | Dark is never chosen from the system's setting | UI | Low | Small |

## What works well

- The setup code leads straight to making the administrator, who is signed in. Two screens.
- A saved project, template or inventory is now opened and selected (yesterday's top complaint).
- **Make a template** on a playbook fills the name, file name, project and playbook. The
  inventory file is now offered from the project (`hosts.ini` was found).
- A new inventory is read on saving and says what it found by name.
- The run page answers "did it work" in its largest words, with the log beside it.
- Phone width works: panels become tabs, the bar moves to the bottom, nothing scrolls sideways.
- Every empty state has a Guide link.

## Findings

### 1. The page bar loses its labels on ordinary laptops (High, small)

At 1300×850 the bar is a column of icons with no words; at 1800×950 the words are there. *(code)*
`base.css:242` hides every label when the window is under `58rem` tall (928 px), so 1366×768,
1440×900 and 1536×864 all get icons alone. The icons are abstract (three lines for Runs, an eye
for Oversight, a sun-like mark for Runners) and the tooltip is the only way to learn them, which
`GUI standards.md` section 7 rules out ("hover-only actions are never the only way").

Do instead: keep labels at every height. Make room by folding the groups (Resources,
Oversight, Admin are already groups: show a group's children only when it is open or current)
and by letting the bar scroll, rather than by dropping the words. The bar's other layouts (side
bar with words, across the top) could also be the default under 930 px.

### 2. First run: 11 clicks and 3 typed fields, where 4 and 2 would do (High, medium)

Counted from Home on a new install: Get started link, New project, type a name, Kind to Folder,
type the folder, Review and save, Save, open the playbook, Make a template, type the inventory
file, Review and save, Save, Run, Run again in the confirmation. The same information is two
paths and a name.

Do instead, in order of value:
- **One "Run a playbook" starter** on Home's Get started and on the empty Launch page: where
  the playbooks are (a folder or a Git address), which playbook (listed once the folder is
  read), which hosts (the files found, or "type them here"). It writes the project, the template
  and, if hosts were typed, an inventory in one review, then opens the template ready to run.
  The first-run testers asked for this by name yesterday.
- **Get started links open the form**, not the empty page: "Make a project" should land on New
  project (`projects.html#new`), as Schedule reads… now lands on a filled schedule form.
- **Prefill the only candidate**: when the project has one inventory-looking file, put it in
  the Inventory file box rather than only offering it.

### 3. Review screens cost a click and hide their own button (High, small)

Every save goes form, review, Save. On the review, **Save** is pinned to the bottom of the
pane, about 700 px below the one line it confirms ("Makes this file, for Lab"), on an otherwise
empty panel. For a new file the review carries no information the form did not: there is
nothing to compare.

Do instead:
- Put the actions directly under the summary (yesterday's item 6, still open).
- For a brand-new file with no problems, save from the form in one click ("Save"), with "Review
  first" as the quiet second button; keep the review for changes to existing files, where the
  summary earns its place.
- When the summary cannot say what changed ("Changes sources from (2 items) to (2 items)",
  "Changes grants from (1 items) to (2 items)"), name the items: "Moves Extra above Hosts",
  "Adds a grant: pat may run Lab". `change_summary.py` knows both lists.

### 4. One job, several paradigms (High, medium)

The pages were built at different times and it shows in the small things people learn by
repetition. Seen on screen and counted in the page sources *(code)*:

| Job | Variants in use | Choose |
|---|---|---|
| Make a thing | **New project**, **New inventory**, **New schedule** (a button that opens a form); **New…** (a menu: Launch, Credentials); **Make a template** (a link on a playbook); **Add a source**, **Add a repository** (inside forms); *Start from an example* (the text way) | **New …** naming the thing where there is one kind; **New…** menu only where there are several |
| Go back | **‹ Back** (button, forms), **‹ Back to the list** (template wizard), **← Lab** (link, playbook view), **‹ All runs** (link, run page), plus **Cancel** beside most of them | One breadcrumb link at the top (**‹ Lab**) for places; **Cancel** only for leaving a form. Not both in one form |
| Save | **Review and save** (15), **Review and save instance.yml**, **Save**, **Save this change**, **Save these changes**, **Save secret**, **Save and connect** | **Save** as the one main word; the review is a step, not a label |
| Name a thing | Name + **Folder name** (project, inventory), Name + **File name** (template, schedule), one **Name** limited to letters, digits, dots and dashes (credential) | Name everywhere, with the file's name filled in beside it and editable under "More" |
| Edit as text | **Edit the file as text**, **Edit as text**, **Edit hosts.yml as text**, **Start from an example** (same button on a new thing) | **Edit as text** always; **Start from an example** as its own action inside the editor |
| Read or refresh | **Read again**, **Read all again**, **Read hosts**, **Sync** (projects), **Run selection check** | "Read" for inventories and "Sync" for projects is fine; say so once in the Guide |
| Start a run | **Launch** (page), **Run Say hello** (button), **Run** (confirm), "Launch it with these values" (tooltip), **Run again**, **Edit and relaunch** | "Run" for the act; keep Launch as the page's name only |
| Empty state | "No X yet." + how, "No X yet. Each lives in `projects/<name>/schedules/`.", "Nothing running.", "Choose a host" | "No X yet." + one sentence on what X is + the button itself, as Projects does |

A short "interface conventions" page in the Guide's source section (one table like this, with
the chosen column only) would keep new pages in line; a web test can pin the button words.

### 5. Forms show everything at once (Medium, medium)

New project opens with eight fields in three columns (Name, Folder name, Description, Owner,
Keep runs for, Keep at most, Runs in) before the one that matters, where the playbooks are.
The repository row shows a **Name** ("main") and a **Branch** box that says "Folders have no
branch" for a folder. New credential shows a "Fields from other credentials" table of three
rows of empty selects when there is no other credential to link to. The template wizard is
better: five steps, the first one enough.

`GUI standards.md` section 10 asks for one column, only what is needed, and radio buttons for
two or three choices. Do instead: lead with the essential fields in one column (Name, where the
playbooks are with **Git** / **Folder on the server** as two radio buttons); put owner,
retention, environment, collections, repository name and extra repositories under one **More**
disclosure that says what it holds; hide fields that do not apply (Branch for a folder; linked
fields when nothing can be linked) instead of disabling them with a note.

### 6. A credential is made in one place and filled in another (High, medium)

New credential asks for a name and kind and says "Set it on the Credentials page once saved; it
is sealed and never shown again." So: New…, Credential, name, Review and save, Save, then find
the credential, then enter the secret, then Save secret. The person arrived holding the
password.

Do instead: when it is kept in Antsible's vault, show the kind's secret fields in the same
form and seal them as the file is saved (the file never holds them, so the config stays plain
text). If saving the file and sealing the secret must stay two requests, the form can still do
both and report one result.

### 7. Every launch is confirmed, and the confirmation admits it knows nothing (Medium, small)

**Run Say hello** opens "Run Say hello? Hosts: Not checked with these values (Run selection
check); Ansible will decide when it runs." then **Run**. Section 9 of the standards: confirm
only serious or irreversible actions. A dialog on every run trains people to click through the
one that will matter.

Do instead: run the selection check by itself when a template is opened and show "2 hosts:
lab1, lab2" beside the Run button with its age (for a named inventory the Inventory page's
last read could answer at once), and confirm only when something is unusual: more hosts than a
threshold, a limit that matches none, check mode off on a template marked careful, values that
differ from the defaults.

### 8. File words reach people who never open a file (Medium, small)

Config as plain text is the product's strength, and "every form is editable as text" keeps it
honest. But the file layer shows where a person is doing something else:
- "No schedules yet. Each lives in `projects/<name>/schedules/`." as the whole empty state.
- **Review and save instance.yml** on Server settings.
- "main / site.yml" for the playbook of a project with one repository.
- "Folder name" and "File name" as required fields with their own rules, beside Name.
- Credentials: "or list them in the organization's credentials.yml".
- People: `everyone` in monospace as the member list; grants typed as `local:pat`.

Do instead: say the thing first and the file second, in the place files already have (the
review, **Edit as text**, Configurations). Hide the repository's name when there is one.

### 9. Home on day one, and on day two (Medium, small)

On a new install Home is a narrow column with the five Get started sentences (each sentence
entirely a link) beside four large panels that each say nothing is there. After the first run
the list is gone for good ("All quiet"), though steps 2 and 5 (inventory, schedule) were never
done, and there is no way to bring it back.

Do instead: on an install with no runs, give the wide area to Get started (numbered steps with
a short label as the link and the explanation as plain text, each ticked when done) and fold
the four empty panels into it; keep the list, collapsed, until it is finished or dismissed.

### 10. Background drawings sit behind content (Medium, small)

The geometric drawings are the product's face and work on empty panels. But they also sit
behind live text: the circle behind **What was asked** on the run page, behind **Known hosts**
on Credentials, behind "Last two weeks" and its squares on a phone. The checklist's "important
messages never resemble decoration" cuts both ways: decoration must not pass through messages.

Do instead: draw a panel's backdrop only in the space its content leaves (the last child's
bottom edge to the panel's), or fade it out when content reaches it.

### 11. Panel handles look like stray marks (Low, small)

Above each panel's heading there is a row of dots and a dash ("····  –"): the move and fold
controls. They read as a rendering fault, sit on top of the heading on Projects and Credentials,
and are in every screenshot. Show them on hover and focus of the panel's top edge, or draw them
as two small icon buttons at the right of the heading like the other panel actions.

### 12. Configurations' side panel is three things (Low, small)

The left panel of Configurations lists the files, then a paragraph about runs not being kept
apart on this server, then **Recent activity**: a search box, two filters, a Columns… button
and a five-column table in a panel about 190 px wide, with its own sideways scrollbar. Activity
is also a (dimmed) entry in the bar. Give Activity its page, link it from here, and move the
separation notice to where runs are configured (Environments or Server settings), shown once.

*Checked and sound:* buttons keep their visible words as their accessible names; `tooltips.js`
adds only a `title`, which is read as a description. Two buttons in one form do share one
tooltip ("Leave without saving" on both **‹ Back** and **Cancel**), which is finding 4's
duplicate exit.

### 13. Pages not built yet (Low, small)

Runners, Alerts and Activity are dimmed in the bar and do nothing. With no labels (finding 1)
they are dim icons. Remove them until they exist, or give them one line under their group
("Alerts: planned"). Activity already exists inside Configurations; link it from the bar.

### 14. Administrators are invisible on People (Medium, small)

People, This organization shows "Everyone who may sign in: View". The account just made is an
instance administrator, which is set in Server settings, Access, and appears nowhere on People
or on Who can do what. Add a row "Instance administrators: admin (everything)", linked to where
it is changed. Yesterday's item 2 (grants far from accounts, typed identities) is still the
largest People problem.

### 15. Credentials opens with a notice about software most people do not use (Low, small)

"1Password: its op command is not installed on this server…" is the first block on the page,
above "No credentials yet", for everyone. Show it only when the organization names 1Password
(or under **Connect 1Password**), and let the page lead with its one job. The credential
types' triangle mark also reads as a warning sign; five warnings greet a new user.

### 16. Stale and mismatched words (Low, small)

- *(code)* `config/examples.py:61`: the default `org.yml` still says more organizations are
  added "under Configurations, Instance"; they moved to Organizations.
- Credentials' empty state says "Make one with New credential"; the button is **New…**, then
  **Credential**. Launch says "New, Template". Projects says "Make one on Launch" without a link.
- The schedule form's help still offers "weekday at 02:00" first in its examples, which is why
  it was kept by mistake; the default is now daily.

### 17. Run page details (Low, small)

- At 1300 px the log column is narrow enough that PLAY RECAP is cut at "unre…" with a sideways
  scrollbar. Wrap the recap or let it be a small table (it is five numbers per host).
- **Totals** has five icon columns (ok, changed, failed, unreachable, skipped) with no words or
  tooltips visible; the same marks filter the log above. Label the columns once.
- An inventory's read shows as a run with a play and no tasks; its page still offers **Replay**
  and the map panel. Hide what does not apply to a read.

### 18. Theme (Low, small)

*(code)* `theme.js:17` starts light unless dark was chosen, by design ("designed light first").
A person whose system is dark gets a bright page at night until they find Settings. Following
`prefers-color-scheme` until a choice is made costs one line and keeps the designed default
for everyone else.

## Making it feel faster

Measured numbers are in `2026-12-04-optimization-audit.md`. What a person feels:

- **Clicks before work**: findings 2, 3, 6 and 7 remove about half the clicks of first use.
- **Short waits made long**: Inventory says "Reading…" at once but learns the result only on
  its 2.5 s poll (`inventory.js` `POLL_MS`), so a read that took 1.3 s here felt like three.
  Poll at 0.5 s for the first few seconds, then back off.
- **Whole-page loads between pages**: every page is its own document with its own module graph,
  so moving from Launch to a run and back repaints everything, including the bar. Module
  preloads for the shared modules and a short cache for the lists (`api/templates`,
  `api/inventories`) would make moving between pages feel instant without changing the design.
- **Keyboard**: there is a palette and search; add `g` then a letter for pages, `n` for New on
  the page in view, and Enter to save from a review. Expert speed is in the standards
  (section 8) and costs little here.

## Suggested order

1. Labels on the bar at every height (1), actions under the review summary (3), stale words
   (16), panel handles (11): small, visible at once.
2. One vocabulary (4) with the conventions page and a test, then apply it page by page.
3. Save-in-one-click for new files and named change summaries (3); no confirmation on ordinary
   runs, with the host check run by itself (7).
4. The "Run a playbook" starter and a Get started that lasts (2, 9).
5. Credential secret in the form (6); forms led by essentials with **More** (5).
6. Backdrops clear of content (10), run page details (17), administrators on People (14).

## State of yesterday's open items

| Item (first-run walkthroughs) | Now |
|---|---|
| After saving, the item is not opened | Fixed: project, template and inventory open and are selected |
| Access far from the account | Open (see 14) |
| New project form | Open (see 5); the one-step starter is finding 2 |
| Inventory: read at once, Read hosts, files offered | Fixed |
| Schedules: dead end, default rule, preview lag | Fixed; examples line still leads with weekdays (16) |
| Review screens: Save far from the summary | Open (see 3) |
| Wording: Launch / Run; greyed entries | Open (see 4, 13) |
| Phones | Usable; backdrops behind text (10) |
