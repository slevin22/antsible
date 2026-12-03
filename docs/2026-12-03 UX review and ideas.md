# UX and UI review, and ideas, 2026-12-03

Written after building and using every page in the demo, in light and dark, with 30 to 41 hosts.
Ordered by how much each would help, most first, within each part.

## What works well

- **Editable both ways** holds everywhere: every form ends in the same reviewed file change, and
  *Start from an example* makes the text side approachable.
- **The run page** reads well at 30 hosts: the map, Now and Needs attention carry most of what
  people look for, and the log stays calm.
- **Explanations at the point of use:** People's "why" for each cell, the selection check before
  a launch, the confirmation listing hosts and values.
- **The organization accent** makes switching organizations obvious at a glance.

## UX feedback

1. **The page bar is getting long.** Sixteen entries plus Guide, Colors, Password and Sign out.
   On a laptop it already drops to icons. Proposal: three named groups (Work, Things, Admin)
   that fold, or keep the bar to the eight most used and put the rest behind a "More" entry,
   with a **Ctrl+K command palette** (pages, templates, hosts, runs, Guide pages) for everything.
2. **Creating things is spread across buttons.** Launch has New template, New workflow and New
   group side by side; Keys has New key and New key type in two places. A single **New…** button
   per page, opening a small menu, is calmer and scales.
3. **"New group" is only in the browser until something moves into it.** Easy to lose.
   Either make it a real folder at once (with a `.keep` file the loader ignores), or say plainly
   "this group appears once something is in it".
4. **The review step shows a code diff to everyone.** People who never open the text side would
   be better served by a short summary first ("Adds the key deploy-ssh; changes Limit from web1
   to web1,web2"), with the diff one click away.
5. **Wizard steps don't show where problems are.** When *Review and save* finds a problem, the
   wizard jumps to its step; a dot on each step pill with a problem, and on each with changes,
   would show it before then.
6. **Settings mixes server settings and the instance's files.** The Instance tab now holds
   organizations and retention, which are config, not server settings. A small **Admin** page
   (organizations, retention, accounts, email) would be easier to find.
7. **Inventories need a freshness cue.** All hosts shows hosts from inventories read at different
   times; show "read 3 days ago" per inventory chip, and offer reading inventories on a schedule.
8. **The host tables show variable names, not values.** Hovering a row, or a column chooser for
   a few variables (such as `ansible_host`, `tier`), would make the table answer more at once.
9. **Professional's accent row and the organization accent overlap.** When an organization has an
   accent, Professional's own accent choices no longer show; hide them then, or say why.
10. **Empty states and errors should link to the Guide.** Each now explains itself; a "How?"
    link to the right Guide page would close the loop (the plan's intent).
11. **Small screens:** pages are usable at tablet width, but on a phone the three-panel pages
    stack into long scrolls. A single-panel mode with the panels as tabs would suit phones.
12. **Keyboard:** the plan's `/` to search and `?` for keys are not built yet; the workflow
    builder needs keyboard ways to add and connect steps.

## UI feedback

1. **Field alignment** is consistent now that every form uses the same pieces; check boxes in a
   row of fields still sit lower than the fields beside them in a few forms (survey cards, the
   defaults step). Give the tick rows the same top offset as the fields' label line.
2. **Lists of rows with buttons** (accounts, link rows, artifacts) want one shared "row with
   actions" component, so buttons always sit at the same place and size.
3. **The confirmation dialog** could show what differs from the template's defaults in a
   different weight, so the unusual parts of a launch stand out.
4. **Charts:** the agenda on Schedules and the time panel on runs are good; the Home page could
   use a small 14-day run history (successes, failures) per project.

## Feature ideas

1. **Runs in containers (Podman)**, one per run or organization. This closes the main security
   gap, and gives each project its own execution environment (collections, Python packages).
2. **Notifications by email** (SMTP is in place): on failure, on success after a failure, or on
   every run, chosen per template, schedule or workflow, and per person.
3. **Approvals**, as planned: a workflow step that waits for a named group to approve, with the
   approval and its reason in the activity log.
4. **Config history and undo:** keep `antsible.d/` in Git, with each saved change a commit by the
   person who made it. Every file then has a history page, a diff of any two versions, and
   "restore this version", for free with "editable both ways".
5. **Templating in text fields** (asked for): allow `{{ }}` in descriptions, limits, step answers
   and schedule values, with a live preview beside the field showing what it becomes, and the
   variables available listed in a popover.
6. **Host pages:** one page per host, from All hosts, with every run that touched it, its last
   result per template, and its facts when gathered.
7. **Compare two runs** of the same template: what changed in hosts, outcomes and timings.
8. **Run time limits and a queue view:** a time limit per template (with the SSH agent's lifetime
   tied to it), and a view of queued runs with their place and why they wait.
9. **API tokens and webhooks:** per-person tokens with a level and expiry, and a webhook that
   launches a template from Git pushes.
10. **Survey options from URLs and commands**, as planned, through the SSRF-checked fetcher.
11. **AWX import:** read an AWX export and write the matching config files.

## Structural changes

1. **A route table for GET requests**, like the one for changes, listing each route's access
   action, with one test that walks every route signed out, as a non-member and as a viewer.
2. **Split `launch.js` and `runner.py`**, the two largest modules (see the structure review).
3. **One "row with actions" and one "tree" component** in the web code, used by Launch, Keys,
   Inventory, Library and Artifacts.
4. **Problem replies as `application/problem+json`** everywhere, as `SECURITY.md` asks, with a
   link to the Guide page that helps.
