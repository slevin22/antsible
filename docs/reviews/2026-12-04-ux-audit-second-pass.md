# UX audit, second pass (2026-12-04)

A fresh look, made without the earlier audits: two reviewers were told not to read
`docs/reviews/` or the history. One did twelve real tasks in the browser on two servers (an
empty install and a populated one) at 1440×900 and 1280×720, counting every click and page
change. The other read every page's source and the routes behind it for how collections are
shown and how input is taken. Their reports follow as written. What they asked for: ease of
navigation, one design language, task flows that make sense with the fewest page changes,
tables in place of lists where items have comparable attributes, and search-and-select where
the valid values are known.

## The short version

**Page changes per task.** Making a template usable touches four pages (Launch, Inventory,
Credentials, Schedules) because each thing it needs is made somewhere else. The largest single
saving is making and attaching inventories, credentials (with the secret) and schedules from
inside the template's own form and page.

**What Home hides.** Workflow runs appear on neither Home nor Runs, and Home says "Nothing
needs you" while an approval waits for the signed-in person.

**One step to save.** Every form goes through a file-change review. Save should save; the
review stays as an option, worded in the user's terms.

**Tables.** Ten lists should be tables, first Schedules (Name, Project, Kind, Target, When,
Next run, Last run and result, State), workflow runs (listed nowhere else), Approvals (with
Approve and Deny in the row), the run's Totals, and Credentials, Inventories, Projects and
Environments. The table engine needs four things first: filters that follow new rows, a
checkbox column, a totals line, and a real link per row.

**Search-and-select.** Limit everywhere (hosts and groups from the inventories, with a match
count), tags from the playbook, a single-value search-and-select component (none exists;
about a dozen fields need one), token credentials in workflow steps, principals wherever
`local:pat` is typed, and chips for every comma-separated list.

**Defects found on the way** (seventeen, in Part 3 of the walkthrough): among them the run
page saying "No runs yet" for 5 to 10 seconds after every launch, the palette finding no
templates or hosts from the address `/`, a new inventory saved with example hosts in it, a
grant to a non-member saved but not shown, and the hosts form rewriting parts of a file the
person did not touch. These were reproduced by the reviewer in the browser; they have not
been checked a second time.

**Where the two passes agree** (found again without knowledge of the first): the page bar
loses its labels on laptop-height windows; the review screen costs a step on every save; the
first run should be one form; a credential's secret should be entered where the credential is
made; people should be picked, not typed.

**Left on the test servers** by the walkthrough: on the empty one a project, template,
inventory, credential, paused schedule and a second account; on the populated one a changed
`ansible_host` for web01, an approval step in the Release workflow, and Limit asked at launch
on Show hosts.

---

# Part A. Task walkthrough in the browser

Date of the walkthrough: 2026-12-04. Method: the built-in browser, driven by hand, at 1440x900, with three pages also looked at in 1280x720 (Inventory, Run, Home). Two servers: an empty install (127.0.0.1:8782) for tasks A to E and a populated one (localhost:8781) for tasks F to L. I read page sources only to explain three things I saw on screen (why the page bar had no labels, what the palette is meant to search, the shortcut list). I did not read docs/reviews or any history. Nothing in the repository was changed.

All twelve tasks were completed. Several needed a wrong guess or a detour first; those are recorded.

A note on evidence: the browser's screenshots lagged one step behind the page, so every statement below was checked against the page text or the DOM, not against a picture alone. Where I measured something (for example a table squeezed to zero height) I say so.

### Things that affect every page

1. **The page bar shows icons only at 1440x900 and 1280x720.** The labels are hidden whenever the window is shorter than about 928 px (a height rule in base.css). A new user on an ordinary laptop sees eleven unlabelled icons and must hover each one. At 1315x1054 the same bar shows "Home, Runs, Launch, Resources, Inventory, Oversight, Runners, Admin, Settings, Guide, Sign out, Hide". There is a wider "Side bar" layout, but it is hidden in the Colors menu and on Profile.
2. **Four of the eleven entries are folded groups.** Projects and Credentials are inside Resources; People, Schedules, Approvals and Organizations are inside Oversight; Server settings and Configurations are inside Admin; Profile and Colors are inside Settings. Every visit to one of those ten pages costs two clicks until the group has been opened once.
3. **Every saved change goes through two screens**: the form's "Review and save", then a second screen ("1 file change. Antsible would load this.") with the real Save button at the very bottom of the panel. In tasks A to E I passed through this review screen ten times. The review describes the change in file terms ("Makes this file", "Removes all.vars", "Changes grants from (1 items) to (2 items)"), which rarely told me anything I needed.
4. **After a launch, the Run page says "No runs yet" and "No runs recorded yet." for 5 to 10 seconds** before the run appears, with the run selector showing some other run. Seen on every one of the five launches, on both servers. For a first-time user this reads as "it did not work".
5. **Runs are named after the playbook, not the template.** A run of the template "Show hosts" is called "site.yml" on Home, on the Runs page, in the run selector and in the browser title. The template name is only in a breadcrumb on the run page and in an optional column that is off by default.

### Part 1. The tasks

Counts: "page changes" are loads of a different page (a different .html), counted from the page I was on when the task began. Opening a form or a detail inside the same page is not a page change.

#### A. First visit to first successful run (empty server)

Pages in order: Sign-in, Home, Projects, Launch, Run. **4 page changes. About 13 clicks. Two review screens.**

| Step | What I did | Notes |
|---|---|---|
| 1 | Sign-in page: typed the setup code, pressed Enter | The code field is masked like a password, so I could not check what I had typed. The hint names `journalctl -u antsible`, which is clear. |
| 2 | "Make the administrator account": typed password twice, pressed Enter | **Wrong guess.** The Username box shows "admin" in grey and the cursor starts in Password, so I took it as filled in. It is a placeholder. Submitting only moved the cursor back to Username with no message. Typed "admin", Enter. |
| 3 | Home | "No runs yet" and a numbered "Get started" list of five links. Good. Steps 3 and 4 both go to the same page (Launch). |
| 4 | Clicked step 1, landed on Projects, clicked "New project" | Form: Name, Folder name (filled in from Name, good), Description, Owner, Keep runs for, Keep at most, Runs in, then a Repositories row. |
| 5 | Typed "Lab"; set Kind to "Folder on the server"; typed "/srv/lab" | The folder is typed blind. The server could list or at least check the path as I type. "Owner" wants "team:web-ops, or a person" as free text. |
| 6 | "Review and save", then "Save" | First review screen. |
| 7 | Project page | Shows "Templates and workflows: No templates or workflows yet. Make one on Launch." and the playbook site.yml. **Hesitated**: Home had promised "On a project's playbook, Make a template does it in one click", but there is no such button on the row. I had to open the playbook first. hosts.ini is not shown anywhere on the project. |
| 8 | Clicked site.yml, then "Make a template" | Lands on Launch in a five-step form (1 What it runs, 2 Defaults, 3 Credentials, 4 Survey, 5 Presets). Name is pre-filled "Say hello" (the play's name). |
| 9 | Typed "hosts.ini" in "Inventory file" | The field has a suggestion list containing exactly one entry, hosts.ini, but it is left empty and required. The program knew the answer. |
| 10 | "Review and save", then "Save" | Second review screen. Not "one click": four clicks and one typed value. |
| 11 | Template page: "Run Say hello" | The first control on the template is an "Email me" dropdown. A panel called "Selection check" says "Not checked yet". |
| 12 | Confirmation: "Run Say hello? Hosts: Not checked with these values (Run selection check); Ansible will decide when it runs." Clicked Run | Confusing sentence for a first run. Buttons are "Go back" and "Run". |
| 13 | Run page | "No runs yet" for about five seconds, then "Finished, no failures" in large type with each host's output. Once it appears the end is unmistakable. |

Unclear or redundant: the placeholder that looks like a value; a review screen for creating a brand-new thing; three ways to leave the template form ("‹ Back to the list", a disabled "Back", "Cancel").

#### B. Inventory with three hosts in two groups and a group variable, used by the template (empty server)

Pages in order: Run (where A ended), Inventory, Launch, Run. **3 page changes. About 20 clicks. Three review screens.**

1. Inventory page. It says "No hosts yet" although the template I had just run uses hosts.ini with two hosts. Hosts from a project file are invisible here.
2. "New inventory". The form asks for Name, Description, Cache timeout (minutes), Folder name, then "Where its hosts come from" with a source named "Hosts", a kind, and "Folder or file: hosts", then credentials and collections. **There is nowhere to type a host.** I typed a name only. "Review and save" was below the fold at 900 px. Review screen: "2 files change", button "Save these changes".
3. After saving: four similar buttons (Read hosts, Edit hosts, Edit inventory, Delete…), a link "Schedule reads…", an "Edit file" on the source row, and "Not read yet." **Hesitated** between Edit hosts, Edit inventory and Edit file. Chose "Edit hosts".
4. **Surprise.** The form was already filled with example hosts web01, web02, db01, groups web, db and prod, and a variable ansible_user=deploy. The new inventory had been saved with sample data I never asked for (it was inside the folded "Show the file change" on the review screen). A real user would now have to delete it.
5. "Add a variable" on group web, then typed. **Went wrong.** The new row does not take the cursor. My typing went nowhere, Tab moved into the next group's name, and I overwrote the group name "db" with "8080". The empty new fields show grey placeholders "http_port" and "8080", so it looked as if my text had landed. I repaired the group name and filled the row by clicking.
6. Groups for a host are a comma-separated text box ("web, prod"). "Groups inside it" is the same. "Add several" (one host per line, ranges such as web[01:20]) is a good feature.
7. "Review and save". The review said "3 files change": hosts.yml "Removes all.vars", a new group_vars/web.yml and a new group_vars/all.yml. I had added one variable. "Save these changes".
8. The page still said "Not read yet" and showed no hosts. The program had just written them itself. Clicked "Read hosts" (the text beside it calls the action "Read again"). After about three seconds: a table Host, Groups, Variables with three rows, and a "Read output" log that opens by itself and contains a Python deprecation warning.
9. Page bar, Launch. The template was remembered. "Inventory hosts.ini" is plain text, not editable in place. "Edit template", changed "Hosts from" to "Inventories from the Inventory page", picked "Typed" from a search box (good control). "Review and save", "Save".
10. "Run selection check" showed "3 hosts db01 web01 web02" and the button became "Run Say hello on 3 hosts" (good). Clicked it; the confirmation repeated the same three hosts; "Run". Run page: empty for some seconds, then "Finished, no failures".

The run page's "What was asked" lists Template, Project and Started by, but not the inventory.

#### C. SSH key credential with its secret, attached to the template (empty server)

Pages in order: Run, Credentials, Launch. **2 page changes. About 14 clicks. Two review screens.**

1. Page bar: Resources (opens the group), Credentials.
2. The create button here is "New…" and opens a menu (Credential, Credential type). The menu appeared at the top-left corner of the window, over the page bar, not under the button. The empty-state text says "Make one with New credential", a button that does not exist.
3. Form: Name ("Letters, digits, dots and dashes"), Kind, Description, "Kept in", and a table "Fields from other credentials". **There is no field for the secret.** A hint says "Set it on the Credentials page once saved". So making a credential is always two separate saves.
4. "Review and save", "Save". Then the secret form: a plain "Private key" text area, a dropdown with "Passphrase / Username" beside an "Add a field" button. I pasted a dummy block of text; it was accepted with no check that it is a key. Added Username, typed it, "Save secret".
5. Result: "Secret stored (private_key, username), set by local:admin on Dec 4, 09:36 AM." Clear. The form below empties but still shows "Private key *" as required, which looks unfilled. The username is sealed too and can never be seen again, although it is not secret.
6. The credential page has no "use it in a template" action and does not list what uses it. Went to Launch, "Edit template", step "3. Credentials", search box, picked "lab-ssh". Escape did not close the "Nothing else matches." list, which covered the Back/Next/Review buttons; I had to click elsewhere. "Review and save", "Save".
7. The template now shows "Credentials lab-ssh" as plain text (the inventory beside it is a link). No "saved" message; the new row is the only sign.

#### D. Schedule every day at 02:00, then pause (empty server)

Pages in order: Launch, Schedules. **1 page change. About 7 clicks. One review screen.**

1. The template page has no "Schedule" action and never mentions schedules. Page bar: Oversight, Schedules.
2. Empty state: "No schedules yet. Each lives in projects/<name>/schedules/." A file path, where other pages say "Make one with New …".
3. "New schedule". Project and Template were pre-selected (only one of each). "Rule" was already "day at 02:00", with a live preview "Every day at 02:00 (America/New_York)" and the next five times. I only had to type a Name. Good.
4. The rule is a typed mini-language ("weekday at 02:00 · monday and thursday at 18:30 · first monday of the month at 09:00 · hour at :15 · 15 minutes"). The preview makes it workable, but nothing lets you pick days and a time. Timezone is free text.
5. The seven-day grid sits above the form, so "Review and save" was below the fold. Review, "Save".
6. Result page: Pause, Edit schedule, Delete…; "Runs next (your time)"; ticks in the week grid. Clicked "Pause": instant, no review, the list mark changes, the text reads "paused", the button becomes "Resume", the heading becomes "Would run next". Unmistakable. This is the only edit in the product that does not go through a review screen, and it is the pleasantest.

#### E. A second person who may run but not edit (empty server)

Pages in order: Schedules, People. **1 page change, two tabs. About 22 clicks. Two review screens plus one direct save.**

1. People page. There is no "New person" button. The left panel says "Members: everyone". The right panel has tabs "This organization" and "Accounts", a small "Who can do what" table and "Edit people and access". **Guessed** the Accounts tab.
2. Accounts tab: a table (Username, Name, Email, Administrator, State) and, below it, an always-open "Add an account" form with its own button "Add the account". No review screen here, unlike everywhere else. The password is typed once.
3. **Rejected**: "A password may not contain the username." The message is small plain text under the button; the rule is not in the field's hint. Changed the password; the row appeared with no message.
4. The accounts table says nothing about what the person may do. Back to "This organization", "Edit people and access".
5. That button opens the **organization's own form**: Name, Description, Accent colour, then Members, Teams and Grants. A grant row has Who, Can, On. **"Who" is a free-text box** with the hint "local:pat, oidc:sam, team:web-ops or oidc:@ops". The Members box directly above it is a search-and-select over the same accounts. I typed "local:operator", chose "Run" (the levels are View, Use, Run, Edit, Admin with only "Each level includes those before" as explanation; I could not tell Use from Run), picked "all" for On.
6. Review: "Changes grants from (1 items) to (2 items)". "Save".
7. **Dead end.** The "Who can do what" table still showed only "Everyone who may sign in: View". The operator was nowhere, even after reloading. A grant to someone who is not listed as a member is saved but not displayed.
8. Opened the form again, added local:operator under Members (the search found it from "oper"), review, save. Now the table shows "local:operator: Run, Run". Clicking a cell explains it ("Directly: View on all · orgs/default/org.yml, line 8").
9. The table still does not say in words what Run allows. I inferred "may launch, may not edit" from the order of the levels. The API-token form on Profile does explain the same levels ("Run: launch", "Edit: change the config"); the grants form does not.

#### F. Find the latest run of "Show hosts", read one host's output, run again on one host (populated server)

Pages in order: Home, Runs, Run, Launch, Run. **4 page changes. About 15 clicks. One review screen.**

1. Home. "Recently finished" is a list of five rows; four were inventory reads ("Read Mixed: Extra") and the fifth was "site.yml · Site". The words "Show hosts" are not on Home. **Hesitated**; went to "All runs".
2. Runs page: a table with Result, Run, Started, Took. The Run cell says "site.yml / Site". Template, Launched by, Inventory and Hosts exist as columns but are off. Typing "Show hosts" in the search box did find the row, although the name is not displayed. I tried to switch columns on: the column chooser moves when a column is ticked, so my next ticks missed.
3. Opened the run. This page is good: "Finished, no failures", one row per host with what it printed ("web01 rack=r3 tier=extra"), a totals table, the log with a host filter, a task-by-host map. Reading one host took no clicks; clicking the host narrowed the log ("web01 only · 11 lines · 3 hidden").
4. Three buttons: Replay, Run again, Edit and relaunch. Chose "Edit and relaunch". Launch page: "Filled in from run 20261204-022159-site-1-c0bbfc. Change anything, then run it." **Dead end: there was nothing to change.** No limit field, because this template did not ask for one.
5. Detour: "Edit template", step "2. Defaults", "+ Add to survey" beside Limit, "Review and save" (the review says "Adds ask: limit"; the form calls it "survey"), "Save". This is a permanent change to the template made only to run once on one host.
6. Now "Launch values: Limit" appeared, a free-text box ("Hosts or groups, separated by commas") with no suggestions. Typed "web01", "Run Show hosts", confirm, Run page (empty for about eight seconds), then "Finished, no failures" with one host and "Limit web01" under "What was asked".

#### G. Where web01 comes from, its variables, what last ran against it (populated server)

Pages in order: Run, Host, Inventory. **2 page changes (1 if started from Inventory). About 4 clicks.**

1. From the run's totals table the host name links to a Host page. It answers three of the four questions: "2 runs reached it; in 1 inventory", "Latest result per template", a table "Runs that reached it" (Result, Playbook, Template, Project, Started) and "Inventories: Mixed" with group chips and four variables.
2. It does not say **which source** of Mixed the host comes from. That is only on the Inventory page: choose Mixed, choose web01, and the side panel says "From Hosts, Extra." Neither place says which source or group each variable comes from.
3. Inventory, "All hosts" is a good table (Host, Inventories, Groups, Variables) with filters by inventory, group and "name=value". It shows variable names only and has no "last run" column.
4. The Host page is not in the page bar, has a bare "Back" button and no title, and uses a 490 px column on a 1440 px screen with the rest empty.

#### H. Change a host variable in Mixed and see the new value (populated server)

Pages: Inventory only. **0 page changes. 9 clicks. One review screen.**

1. Mixed, "Edit hosts". The form shows three hosts, although the inventory has six. It edits only the first source ("Hosts"). web01's rack and tier come from the source "Extra" and are not in the form; nothing says so. For those, the way in is "Edit file" on the Extra row, which opens the code editor. I changed ansible_host instead.
2. Opened the row's triangle, changed the value, "Review and save". The review: "Changes all.children.web.hosts.web01.ansible_host from 192.0.2.11 to 192.0.2.99", plus "Removes all.vars" and a new group_vars/all.yml that I had not asked for. "Save these changes".
3. "Saved. Its hosts are as last read; Read again reads them with this change." The old value was still shown. Clicked "Read all again" and waited about five seconds.
4. The "Read output" log opened by itself and **hid the hosts table completely** (measured: the table's scroll box had zero height at 1440x900 and at 1280x720, where the "Columns…" button also showed through the log text). Folded the log, clicked web01: the side panel shows 192.0.2.99. Done, but only after a manual re-read and a manual fold.

#### I. What runs by itself in the next week; what changed recently and who changed it (populated server)

Pages in order: Home, Schedules, Configurations. **2 page changes. About 6 clicks.**

1. Home "Coming up" lists the next eight items only and mixes template runs with inventory reads. "All schedules" leads to the Schedules page, whose seven-day grid answers the first question at a glance. There is no table of what is coming (when, what, on which hosts) and no count.
2. For changes there is nothing on Home, and "Activity" in the page bar is greyed out ("arrives with a later milestone"). **Hesitated.** Found it under Admin, Configurations: a "Recent activity" table at the bottom of the left panel, below the file list and a long warning box, so below the fold.
3. That table has five columns (When, Who, What, To, Detail) and is 977 px wide inside a panel about 290 px wide. Only When and Who are visible without scrolling sideways. The entries are machine words: config.save, config.loaded, inventory.sync, template.launch. Half the rows are "antsible config.loaded 0 problem(s)".
4. A file's "History" button is good: a from/to comparison, a coloured difference, and a Versions table (When, Who, Change) with "Compare with now" and "Restore…". It is reachable only from Configurations; the template, inventory and schedule pages have no "history" link.

#### J. Add an approval between the two steps of "Release", then launch (populated server)

Pages in order: Launch, Workflow run, Home, Approvals, Workflow run. **4 page changes. About 22 clicks. One review screen.**

1. Launch, Release, "Edit workflow". A drawing of the steps and a form for the chosen step. There is no "insert a step here". "Add a step" (below the fold) added "step-3" after "show", beside "again".
2. Set "Does" to "Wait for approval". "Who may approve" is a search box. **Wrong guess**: typing "adm" answered "Not a person (pam:sam, oidc:sam), group (ldap:@ops, oidc:@ops), team (team:web) or address". The local account admin is not offered and the hint does not mention "local:". Typed "local:admin" in full and pressed Enter.
3. Renamed the step to "approve", clicked "again" in the drawing, and used "Starts when: Wait for…". The list still offered the old name "step-3" and recorded an input called "step-3". Removed it; the list then offered "approve". Chose it.
4. Choosing it re-drew the diagram and moved the boxes, so my next click on "again" selected "approve" instead. Selected "again" properly and removed its input "show".
5. "Review and save" ("Adds steps.approve: (2 settings); Changes steps.again.after from show to approve"), "Save".
6. The workflow page lists "Steps show, again, approve" (file order). "Run Release, 3 steps" opens a confirmation that reads "1. show: run show-hosts 2. again: run show-hosts 3. approve: run". **The order is wrong and the approval is called "run".** Clicked Run anyway.
7. Workflow run page: "approve: waiting for approval · Waiting for local:admin to approve." I am local:admin, and **there is no Approve button on this page.**
8. Went to Home to see how I would be told. Home said "All quiet", "Nothing running. The last run ended just now." and "Needs you: Nothing needs you." I checked twice over eleven seconds. **The waiting approval and the running workflow are not on Home.** The page bar shows no count either.
9. Page bar, Oversight, Approvals: "1 approval waiting · 1 for you to answer", with Approve and Deny. Clicked Approve; the card stayed for three seconds with no change. Went back to the workflow run: "Succeeded 31.0 s", "All needed steps succeeded".
10. Afterwards: the workflow run is not in the Runs table (searching "Release" gives "0 of 15 runs") and not in Home's "Recently finished"; only its two step runs appear, as "site.yml".

#### K. Three settings (populated server)

Pages in order: Server settings, Profile. **2 page changes. About 6 clicks.**

- **How long runs are kept**: Admin, Server settings, first tab ("Antsible settings"), "How long things are kept". Found on the first try. A second place exists per project (the project form's "Keep runs for"). The save button here is an outlined "Review and save instance.yml" at the bottom.
- **Another sign-in method**: same page, tab "Sign-in methods". PAM, LDAP, Local accounts and OpenID Connect are all laid out in full, one long form, with every LDAP field visible while LDAP is off. The save button on this tab is a blue "Save" at the top right. One sentence says local accounts are "made under Settings, Accounts"; the next says "on People, Accounts".
- **My own password and colours**: Settings, Profile for the password and the accent colour. The colour scheme and light/dark are not on Profile; they are in the "Colors" pop-up in the page bar. So "colours" is in two places, and a third (an organization's accent) is in the People form.
- The naming trap: the page bar has a group called "Settings" that contains only Profile and Colors. The server's settings are under "Admin". My first click for "where do I change how long runs are kept" was Settings, which was wrong.

#### L. Keyboard only, and the palette (populated server)

Task chosen: launch "Show hosts" on web02 without the mouse. Pages: Runs, Launch, Run. **2 page changes.**

1. "?" lists the shortcuts; Ctrl+K opens a "go anywhere" box; "/" jumps to the page's own search box. None of this is advertised on screen; I found Ctrl+K in the Guide.
2. **On Home, the palette could not find hosts, templates or inventories.** "web01" gave "Nothing matches"; "show" gave only past runs; "mixed" gave nine inventory reads and not the inventory. Cause, seen in the network log: on the address `/` (where sign-in leaves you) the palette asks for api/templates, api/workflows, api/inventories and api/hosts without the organization and gets 404 for each. On any page whose address has `?org=default` the same searches work ("HOST web01", "TEMPLATE Show hosts · Site").
3. From Runs: Ctrl+K, "show", Enter opened the template. Good.
4. On Launch the first Tab stop is "Skip to the launch form". **Following it broke the page**: the address became #launch-panel, the heading changed to "Choose a template" and the launch form disappeared.
5. Ctrl+K, "show", Enter again. The page behind changed to the template, but **the palette stayed open** and Tab only cycled inside it. Escape closed it.
6. Without the skip link, the Limit box is the 31st Tab stop and the Run button the 34th. Typed "web02", Enter. The confirmation opens with the cursor on "Go back", so a second Enter cancels. Tab, Enter ran it. Run page: "Finished, no failures".
7. In forms, "Add a variable" does not move the cursor into the new row (task B), and Escape does not close a search-and-select list (task C).

### Part 2. Assessment

#### 1. Navigation

**Grouping and names.** The six top-level entries (Home, Runs, Launch, Inventory, Guide, Sign out) are sensible. The groups are less so:

- "Resources" holds Projects, Environments, Artifacts and Credentials, but not Inventory, which is as much a resource as a credential is.
- "Oversight" holds Organizations, People, Schedules and Approvals. Schedules is everyday work, not oversight, and Approvals is something that needs action now; both are two clicks away and carry no count.
- "Admin" and "Settings" split settings by who owns them, which is reasonable, but the word "Settings" on the smaller group sends people to the wrong place (task K).
- "Launch" is where templates and workflows are created, edited and deleted as well as launched. Nothing in the bar says "Templates". Home's steps 3 and 4 both point there.
- Three entries (Alerts, Activity, Runners) are greyed out. They take room and "Activity" is exactly what task I needed.

**Knowing where you are.** Mostly yes: the bar highlights the page and the browser title names it. Exceptions: the Host page has no title and highlights Inventory; the workflow run page highlights Launch while a run page highlights Runs; after a launch the run page shows another run's name for several seconds.

**Getting back.** There are seven different back controls (see the inconsistency table). The browser's Back button worked every time I used it, and addresses are real deep links: `launch.html#site/show-hosts`, `inventory.html#i:mixed|web01`, `schedules.html#site/nightly`, `run.html#<run id>`, `config.html#<file>` all reopened the same thing. Back from a run to Launch drops the values that were filled in.

**Page changes per task.**

| Task | Pages visited in order | Changes now | Would suffice | How |
|---|---|---|---|---|
| A. First run | Sign-in, Home, Projects, Launch, Run | 4 | 2 (Sign-in, Home, Run) | A first-run panel on Home: folder or Git address, pick the playbook and inventory file it finds, "Save and run". It makes the project and template in one save. |
| B. Typed inventory, use it, run | Run, Inventory, Launch, Run | 3 | 1 (Launch, Run) | In the template's "Hosts from" picker offer "New inventory…" with the hosts grid inline; let "Inventory" on the template page be changed in place. |
| C. Credential with secret, attach | Run, Credentials, Launch | 2 | 1 (Launch) | "New credential…" inside the template's credential picker, with the secret field in the same form. |
| D. Schedule daily, pause | Launch, Schedules | 1 | 0 | A "Schedule…" action and a "Schedules" line on the template page, with Pause beside each. |
| E. Second person, run only | Schedules, People (two tabs, three saves) | 1 | 1 (one form, one save) | One "Add a person" form: username, password, "may: View / Run / Edit / Admin", "on: everything / these projects". |
| F. Latest run, read host, rerun on one host | Home, Runs, Run, Launch, Run | 4 | 2 (Home, Run, Run) | Home lists runs by template name and links straight to the run; "Run again…" on the run page opens a small form with Limit pre-filled by clicking hosts. |
| G. Host's inventories, source, variables, last run | Run, Host, Inventory | 2 | 1 (Host) | Show sources per inventory and the origin of each variable on the Host page; show last run in the Inventory side panel. |
| H. Change a host variable | Inventory | 0 (9 clicks) | 0 (3 clicks) | Edit a value in the host side panel; re-read automatically after saving. |
| I. Next week, recent changes | Home, Schedules, Configurations | 2 | 0 or 1 | Home "Coming up" as a seven-day table with a count; a "Recent changes" table on Home or the promised Activity page. |
| J. Add approval, launch, approve | Launch, Workflow run, Home, Approvals, Workflow run | 4 | 1 (Launch, Workflow run) | Approve and Deny on the workflow run page and in Home's "Needs you". |
| K. Three settings | Server settings, Profile | 2 | 2 | Unavoidable, but let the palette find settings by name ("keep runs", "LDAP", "password"). |
| L. Keyboard launch | Runs, Launch, Run | 2 | 2 | Fix the skip link and the palette staying open. |

#### 2. Design language and cohesion

What is consistent and works: the three-panel shape (list, detail, sometimes a side panel) on Projects, Launch, Inventory, Credentials and Schedules; "Delete…" with an ellipsis and a preview of what goes; "Review and save" as the wording of the main save; search boxes with a ".*" toggle; the small status marks; "Help" links in empty states; sortable tables with a "Columns…" chooser where tables exist.

Inconsistencies seen:

| Thing | Variant A (page) | Variant B (page) | Keep |
|---|---|---|---|
| Create button | "New project", "New inventory", "New schedule" (Projects, Inventory, Schedules) | "New…" menu (Launch, Credentials); always-open inline form "Add an account" (People, Accounts) and "New organization" (Organizations); none at all (People, This organization) | "New <thing>" button; a menu only where there are real kinds |
| Create button position | Below the count line (Projects, Schedules) | Above the count line (Inventory, Credentials) | Below the title, above the count, everywhere |
| Empty-state text | "Make one with New project" (Projects) | "Make one with New credential" where the button says "New…" (Credentials); "Each lives in projects/<name>/schedules/" (Schedules) | Name the real button; no file paths |
| Empty detail panel | First item opened automatically (Projects, Launch, Schedules) | "Choose a credential", "Choose a host" (Credentials, Inventory) | Open the first or the last used item |
| Save on the form | "Review and save", blue (most forms) | "Review and save instance.yml", outlined (Server settings, first tab); "Save", blue, top right (Server settings, Sign-in methods); "Add the account" (People); "Review and create", outlined (Organizations); "Save secret" / "Replace secret" (Credentials); "Change your password" (Profile) | "Save" for direct saves, "Review and save" only where a review is wanted; always blue, always in the same place |
| Save on the review screen | "Save" (Projects, Launch, Credentials, Schedules, People) | "Save these changes" (Inventory) | "Save" |
| Text-editor escape on the review screen | "Edit as text" | "Edit the files as text" (Inventory, delete previews); on forms "Edit the file as text" (templates), "Edit hosts.yml as text" (hosts), "Edit org.yml as text" (People), "Edit the code" (workflows) | "Edit as text" |
| Cancel / back out | "Cancel" at the bottom plus "‹ Back" at the top of the same form (most forms) | "Go back" (run confirmation); "Keep it" (delete preview); "Back to the form" (review screen) | One "Cancel" per form; drop the duplicate "‹ Back" |
| Back control | "‹ Back" button (forms); "‹ Back to the list" button (template form) | "← Lab" link (playbook view); "Back" button, no arrow (Host page); "Back to the file" (file history); "‹ All runs" link (run and workflow run pages) | One style: "‹ <where it goes>" |
| "Cancel" meaning | Leave a form without saving | Stop a running workflow (workflow run page) | "Stop" for runs |
| Confirmation | A pop-up with "Go back / Run" (launch) | A full review panel (deletes and every save); no confirmation (Pause, Approve, Add the account) | Pop-up for launches and deletes; no second screen for ordinary saves |
| Delete | "Delete…" button in the detail header (Projects, Launch, Inventory, Credentials, Schedules) | "×" on a chip (Organizations); "Delete…" in each table row (Accounts); "Remove" on form rows; "Remove secret…"; "Clear history…" and "Select" (Runs) | "Delete…" for things, "Remove" for rows inside a form |
| Add-a-row control | Small button "Add a host", "Add a variable", "Add a source" (Inventory) | Full-width bar "Add a group" (Inventory), "Add a team", "Add a grant" (People), looking like a text box | Small button |
| Adding an optional field | "+ Add to survey" chip beside the label (template Defaults) | A dropdown of field names plus "Add a field" (credential secret); a "Wait for…" dropdown that adds a row when chosen (workflow step) | A plain "Add <thing>" button with a menu |
| Run-again wording | "Run again", "Edit and relaunch", "Replay" (Run page) | "Launch again" (Workflow run page); "Launch" link (Host page); "Run <name>" (Launch page) | "Run" everywhere |
| The feature that asks at launch | "Survey" (template form, "+ Add to survey") | "Launch values" (Launch page); "ask" (review text and file) | One word; "Ask at launch" reads best |
| Re-reading an inventory | "Read hosts" (button before first read) | "Read again", "Read all again" (after); "inventory.sync" (activity); "Read Mixed: Extra" (shown as a run) | "Read hosts" |
| Name of the thing | Display name "Typed", "Mixed" (Inventory list, some Runs rows) | Folder name "typed", "mixed" (template page, other Runs rows) | Display name |
| People's names | "admin" (Accounts table, Profile) | "local:admin" (grants, run page, approvals, activity) | Show the plain name; keep the prefix for typing only where needed |
| Link or plain text | "Inventories typed" is a link (template page) | "Credentials lab-ssh" and "Inventory hosts.ini" are plain text (same page) | Links |
| Lists of things | Tables (Runs, Accounts, Inventory hosts, file versions, activity) | Cards or rows (Home's two lists, Approvals, Projects' playbooks, templates in a project, credentials, schedules, steps of a workflow run) | Tables, see part 4 |
| Page shape | Panels (Projects, Launch, Inventory, Credentials, Schedules, People, Configurations, Run) | A single 490 px column on a wide page (Host, Approvals, Organizations, Server settings, Profile) | Use the width; at least let tables span it |
| Field order in "new" forms | Name, Folder name, Description (Projects, Organizations) | Name, Description, Cache timeout, Folder name (Inventory); Name, Description, Project, File name (Schedules, templates); Name only, which is also the id (Credentials) | Name, Description, then the derived file or folder name last |
| Feedback after saving | A sentence under the header ("Saved. Read hosts reads it…", "Secret stored…") (Inventory, Credentials) | Nothing; only the changed row (Launch, People, Schedules, Accounts) | A short line in the same place on every page |
| Error message | Browser's own bubble, or silent cursor move (sign-in setup) | Small plain text under the button (Accounts) | Red text beside the field |
| Status of a finished run | Heading "Now" over per-host results (Run page) | "Steps" (Workflow run page) | "Hosts" |
| Grammar of counts | "1 host", "6 hosts" (Runs) | "1 hosts" (Inventory groups), "(1 items)", "1 files:" (review, activity) | Proper singular |

#### 3. Whether each flow makes sense

**Order of steps.** The Get-started list is in the right order. The trouble is inside the steps:

- An inventory is created first as an empty shell about "sources" and only then are hosts typed, in a second form, behind a button among four. Someone who wants to type three hosts meets cache timeouts and source folders first.
- A credential is created without its secret, then the secret is a second save.
- A person is made in one tab, given a level in another form, and then must also be added as a member before the result shows.
- Running once on one host requires changing the template first.

**Asked for although the program knows it.**

- The administrator's username when the placeholder already says "admin".
- The inventory file when the project contains exactly one.
- A "Folder name" or "File name" on every new thing; it is derived and correct every time.
- A schedule's name ("Say hello, daily" would do).
- The hosts of an inventory after the program has just written them ("Not read yet").
- A host limit typed as text when the hosts are listed on the same page.
- The folder path of a project, typed blind.
- "local:" in front of an account name.

**Asked twice.** The confirmation before a launch repeats the hosts that the "Selection check" panel is already showing. Every save is confirmed on a second screen. A group's members can be set from the host row (its groups) and from the group row (groups inside it), in two free-text boxes.

**Dead ends.**

- "Edit and relaunch" with nothing to edit (F).
- A grant that is saved but not shown (E).
- The workflow run page that says it is waiting for you and offers no way to answer (J).
- "Edit hosts" on an inventory with several sources, which silently edits only the first (H).
- The skip link on Launch (L).
- Sample hosts saved into a new inventory (B).

**Success and failure feedback.** Good at the end of a run ("Finished, no failures", per-host results), after pausing a schedule and after storing a secret. Weak after most saves (no message), after Approve (three seconds of nothing), after "Add the account", and badly misleading in the seconds after a launch ("No runs yet"). Home's "All quiet / Nothing needs you" while an approval waits is the most serious feedback failure I saw.

#### 4. Information display

**Lists that should be tables.**

| Where | Now | Better |
|---|---|---|
| Home, "Recently finished" | Rows: name, "Finished", "4 h ago" | Table: Result, Template, Hosts (ok / failed), Started by, Started, Took. Leave inventory reads out or behind a toggle. |
| Home, "Coming up" | Rows: schedule name, "Site · show-hosts", "Fri 09:00 PM" | Table for seven days: When, Schedule, Runs what, Hosts, with a count in the heading. |
| Schedules, left list | Rows grouped by project | Table: Schedule, Runs what, Rule, Next run, Last run and result, Paused. The week grid can stay above it. |
| Launch, left list of templates | Rows: name, playbook | Table: Template, Project, Inventory, Last run and result, Next scheduled run, with a Run button per row. |
| Projects, "Templates and workflows" and "Playbooks" | Rows | Table of playbooks: Playbook, Plays, Template(s) that run it, Last run, with "Make a template" in the row. |
| Credentials, left list | Rows grouped by kind, "set / not set" | Table: Name, Kind, Kept in, Secret set, Set by, Set on, Used by. |
| Approvals | A card | Table: Workflow, Step, Asked by, Asked, Waiting for, with Approve and Deny in the row. |
| People, "Members" | Chips | Table: Person, Sign-in kind, Teams, Level on the organization, then one column per project (the existing matrix, but with every account as a row). |
| Organizations | Chips with "×" | Table: Name, Folder, Members, Projects. |
| Workflow run, "Steps" | Rows in file order | Table in run order: Step, Does, State, Started, Took, Who approved. |
| Inventory, "Sources, merged in this order" | Rows with three buttons each | Table: Order, Source, Kind, Hosts, Last read, Result. |
| Run, "Now" | One block per host | Fine as it is; it is in effect a table. Rename it for finished runs. |

**Tables missing a column people need.**

- Runs: Template is off by default and the run is named after the playbook. Also missing or off: Launched by (person or schedule), Hosts, ok/failed counts, Limit. There is no way to hide inventory reads, which were 12 of 15 rows after an hour's use.
- Runs and Home: workflow runs are absent altogether.
- Inventory hosts and All hosts: variable values (only names are shown; ansible_host and ansible_user are not even named), last run and its result, and for each variable where it comes from.
- Accounts: what the person may do, which organizations, last sign-in.
- "Who can do what": people who have a grant but are not members are missing; credentials and inventories are not columns.
- Recent activity: the table has the right columns but is 977 px wide in a 290 px panel.
- Host page, "Runs that reached it": no Took, no Launched by, no per-host result counts.

**Must click into each item to compare.** Schedules (rule and next run are in the list, but last result is nowhere); credentials (kind is a group heading, the rest needs a click); templates (inventory, credentials, limit, schedule all need a click per template); sources of an inventory (the hosts each one contributes need the filter); a workflow's steps on the editor (each step's settings need a click in the drawing).

**Missing summary, total, count or time.**

- No count of upcoming runs on Home or Schedules.
- Runs has "15 runs" but no split by result and no totals for the visible rows.
- Home's "Last two weeks" strip has no dates or numbers.
- A template page does not show its last run, its last result or its next scheduled run.
- A schedule page does not show its last run.
- A credential page does not show what uses it.
- An inventory page shows "Used by Show hosts" (good) but a host's panel shows no run information.
- Times mix forms: "4 h ago" (Home, Runs), "Dec 4, 09:40 AM" (Host, Inventory), "Fri 09:00 PM" (Coming up), and a schedule written in UTC beside "your time" on the same card.

#### 5. Inputs

**Typed although the valid values are known (search-and-select would be better).**

| Field | Page | Known values |
|---|---|---|
| Grant "Who" | People, organization form | Accounts, teams, groups; the Members field beside it already has the picker |
| Limit | Launch page; template Defaults; workflow step | Hosts and groups of the template's inventories |
| Tags, Skipped tags | Template Defaults | The playbook's tags; the selection check already reads them |
| Groups of a host; "Groups inside it" | Inventory, Edit hosts | The groups defined in the same form |
| Owner | Project form | Teams and people |
| Who may approve | Workflow step | Local accounts are not offered at all; the prefix must be typed |
| Folder on the server | Project form | The server's own folders |
| Inventory file | Template form | Offered as a suggestion list, but not pre-filled when there is one |
| Timezone | Schedule form | The list of zones |
| Variable names | Inventory, template | Names already used elsewhere in the inventory |

**Special syntax.**

- Schedule rule: "day at 02:00", "first monday of the month at 09:00", "hour at :15". The preview is good; a small builder (every / day, weekdays, chosen days / at time) would remove the need to learn it. "Cron" is the alternative.
- Principals: "local:pat, oidc:sam, team:web-ops, oidc:@ops, ldap:@admins, pam:sam".
- Grant "On": "all, projects, project:Name, credential:name…" (this one does have a picker).
- "Only if" on a workflow step: an expression such as `workflow.environment == 'production'`.
- "{{ survey.name }}, {{ now.date }}" inside Limit and other launch values, with a "{ }" helper button.
- Host ranges "web[01:20]" in "Add several".

**Free text for lists.** Tags and Skipped tags ("Separated by commas"), Limit ("separated by commas"), a host's groups, a group's child groups, OpenID scopes.

**Dropdowns.** None was too long to scan on these small servers. Two will be once there is real data: the run selector at the top of the Run page (every run, including inventory reads) and "Template" in the schedule and workflow-step forms (a plain dropdown, not a search). Two dropdowns are used as buttons, which is confusing: "Wait for…" on a workflow step and the field chooser on a credential's secret.

**Dates, times and numbers.** "Keep runs for (days)", "Keep at most (runs)", "Cache timeout (minutes)", "Time limit (minutes)", "Waits (minutes)", "Expires in (days)" are plain boxes with the unit in the label, which is fine; "empty" and "0" carry special meanings that differ between fields ("0: forever", "0: no limit", "0: before every run", "Empty: only when you read them"). There is no time or date picker anywhere; the schedule's time is part of the rule text.

**Other.** The setup code is masked. A private key is pasted into a plain box with no file chooser and no check. The new account's password is typed once, unmasked option absent. Placeholders are example values in the same grey for every field, and at least three times looked like real content ("admin" at setup, "http_port / 8080" in a new variable row, "day at 02:00" which in that case really was a value).

### Part 3. Defects found on the way

These are faults, not matters of taste. Each was reproduced or measured.

1. Home, Runs and the palette ignore workflow runs; Home shows "Nothing needs you" while an approval is waiting for the signed-in person.
2. On the address `/` the palette's requests for templates, workflows, inventories and hosts return 404, so it finds only pages, runs and Guide entries there.
3. Launch: the "Skip to the launch form" link replaces the template's address and blanks the launch form.
4. The palette stays open when the chosen result is on the current page.
5. Run page shows "No runs yet" for 5 to 10 seconds after every launch.
6. Inventory: an open "Read output" log squeezes the hosts table to zero height at 1440x900 and 1280x720, and it opens by itself after each read.
7. A new inventory is saved with example hosts, groups and a variable.
8. People: a grant to an account that is not a member is saved but not shown in "Who can do what".
9. Workflow editor: after renaming a step, another step's "Wait for…" list still offers the old name and records it.
10. Workflow launch confirmation lists the steps in file order and labels an approval step "run".
11. "Add a variable" (and the like) does not move the cursor into the new row.
12. Escape does not close a search-and-select list; the list covers the form's buttons.
13. The Credentials "New…" menu opens at the window's top-left corner.
14. The Runs column chooser moves as columns are ticked.
15. Saving the hosts form rewrites parts of the file the user did not touch ("Removes all.vars", new group_vars/all.yml); saving the template form reflowed `inventories: [mixed]`.
16. Server settings, Sign-in methods: "made under Settings, Accounts" contradicts "on People, Accounts".
17. The page bar loses its labels at common laptop heights.

### Part 4. The ten changes that would save the most effort

Ranked by how much clicking, page-flipping and wrong guessing each removes, most valuable first.

1. **Make and attach things from inside the template form** (Launch, Credentials, Inventory, Schedules). In the template's inventory and credential pickers add "New inventory…" and "New credential…", each opening its form in place (hosts grid; secret field included) and returning with the new thing selected. On the template page make Inventory, Credentials and Limit editable in place and add a "Schedules" line with "Schedule…" and Pause. Removes the page changes of tasks B, C and D and the second save of C.

2. **Put what needs you, and everything that ran, on Home** (Home, Approvals, Workflow run, Runs). Show waiting approvals in "Needs you" with Approve and Deny; show running and finished workflows; put Approve and Deny on the workflow run page; show a count on the page bar. Name every run by its template. Removes two page changes from J and the search in F.

3. **Save in one step; keep the file review as an option** (every form). "Save" saves. A "Review the file change" link, or the existing Profile switch, opens today's second screen for those who want it. Write the summary in the user's terms ("Adds http_port=8080 to group web"). After saving, show one line of confirmation in the same place on every page. Removes one screen from every edit: ten in tasks A to E alone.

4. **"Run again…" that asks for the limit without touching the template** (Run, Launch). On the run page and the launch page always offer Limit (and tags, check mode) as launch-time choices, chosen by ticking hosts and groups from the inventory, with "only the hosts that failed" one click away. Removes the template edit and two page changes from F.

5. **A first-run path of one form** (Sign-in, Home, Projects, Launch). After the administrator is made: "Where are your playbooks?" (folder or Git address, checked as typed), then the playbooks and inventory files found, each with "Run". One save makes the project and the template and goes to the run. Pre-fill the username "admin" and the only inventory file. Takes A from four page changes and 13 clicks to two page changes and about five clicks.

6. **Turn the card and row lists into sortable tables with the columns people compare** (Home, Launch, Schedules, Credentials, Approvals, People, Projects, Workflow run). In particular: Runs with Template, Hosts, ok/failed, Launched by on by default and inventory reads hidden by default; a seven-day "Coming up" table with a count; templates with Inventory, Last run, Next run and a Run button per row; schedules with Next run and Last result. Give the Recent activity table the full width of its own page (the greyed-out "Activity" entry).

7. **One "Add a person" form, and search-and-select wherever names are typed** (People, workflow step, project Owner). Username, password, level (with a sentence for each: "Run: may launch, may not change anything"), and scope, in one form and one save; membership added automatically. Replace the free-text "Who" with the picker already used for Members, and include local accounts in "Who may approve". Show every account with any grant in "Who can do what". Takes E from about 22 clicks and three saves to about six clicks and one save.

8. **Fix the page bar for ordinary screens** (every page). Keep the labels at 900 and 720 px high (use the side-bar layout by default when the window is wide enough, or scroll the bar instead of dropping labels). Unfold the groups, or at least promote Schedules, Approvals, Projects and Credentials to the top level. Rename the "Settings" group to "You" or "Profile" and call the other "Server settings". Remove greyed-out entries until they exist. Saves a click on most navigations and all the hovering.

9. **Inventory: type hosts when creating, edit a host where you see it, and re-read without being asked** (Inventory, Host). Put the hosts grid in the "New inventory" form, starting empty. Let a value be changed in the host side panel, with the source it belongs to named. After any save, read the inventory automatically and keep the table visible (log folded). Show on the Host page and in the side panel which source each host and each variable comes from, and the last run. Takes H from nine clicks to three and removes the wrong turns of B and G.

10. **Make the keyboard path and the palette dependable, and say they exist** (every page). Fix the four faults in task L (404s on `/`, palette staying open, the Launch skip link, cursor not entering new rows); let Escape close pickers; put the cursor on "Run" in the launch confirmation; show "Search… Ctrl+K" in the page bar; let the palette find settings and actions ("keep runs for", "new credential", "pause Nightly show"). This gives every task above a route of one keystroke and a few letters to the right page.

---

# Part B. Collections, inputs and page flips, from the page sources

Scope: `antsible/web/*.html|js|css`, read against `antsible/server.py` (READS/CHANGES and the `/api/runs`, `/api/home` cases) and `antsible/routes/*.py`. Nothing in `docs/reviews/` and no git history was read. No browser was used. No repository file was changed.

All paths are relative to `antsible/web/` unless they start with `routes/`. Line numbers are from the files as read.

### 0. What the table engine can and cannot do (read first)

`datatable.js` (310 lines) is the only table component. Options it has: `id` (remembers chosen columns per person in preferences), `columns[{key,label,value,render,shown,fixed,className,sortValue,searched}]`, `more(rows)` (extra columns such as host variables, picked in a Columns… menu), `moreLabel`, `search` (words, wildcards, regex toggle), `filters[{key,label,kind: select|text|tick|toggles,options(rows),match,value,all,always,when}]`, `rowKey`, `chosen`, `pick(row)` (row click/Enter), `actions(row)` (buttons in a last cell), `sort`, `down`, `rowClass`, `tools` (extra bar buttons), `noun`/`nouns` ("3 of 41 hosts"), `empty`/`howTo`/`noMatch`. It shows 300 rows then "Show all N". It returns `{draw(rows)}`.

What it lacks, each of which matters below:

| # | Missing | Where it shows | Effect |
|---|---|---|---|
| D1 | Filter option lists are built once (`datatable.js:160`, `filter.options(rows)` runs in the constructor only; `draw(next)` at the end of the file only swaps rows). | Runs refreshes every 5 s (`runs.js:287`); Project and Template filters never gain a value that appears after page load. Approvals, Schedules would have the same problem. | Needs filters re-evaluated on `draw(next)`. |
| D2 | No grouping or section rows (by project, by kind, by type). | Today's tree lists (`tree.js`/`drawTree`) group Templates by project/group, Credentials by type (`credentials.js:306`), Inventories by kind (`inventory.js:97`), Schedules by project. | A `groupBy` option (collapsible band rows, remembered like `CLOSED_STORAGE` in `launchtree.js:20`) is needed before the trees can become tables. A plain "Project" column with a select filter is the cheap substitute. |
| D3 | No checkbox/select column. | Runs hand-rolls "Select / Delete…" (`runs.js:103-118`, 163-171). | A `select: true` option with a Selected count would also serve Known hosts and Accounts. |
| D4 | No footer/totals row or aggregate in the count line. | Artifacts (total size), Run totals (sums), Queue. | A `summary(rows)` callback printing under the count. |
| D5 | No `href(row)`; a row's primary action is a JS click (`pick`, e.g. `runs.js:208` does `location.href = …`). | Rows cannot be opened in a new tab, middle-clicked, or copied as links. | Add `href(row)` so the first cell renders a real `<a>`, keeping `pick` for panel-selecting pages. |
| D6 | The whole `<table>` is rebuilt on every draw (`datatable.js` draw()). | Any input inside a cell loses focus and scroll resets on poll (Approvals' reason box, Accounts' temporary row, Runs' 5 s refresh). | Needs keyed row patching, or tables with inputs must not poll. |
| D7 | No numeric/date alignment, no widths, no sticky header. `className` is the only hook. | Hosts totals, sizes, durations. | `align: "right"` per column. |
| D8 | Filters are not settable from the address except at construction (`value`). Sort/filters are not remembered, only columns. | Home links into Runs with `#project=…&day=…`; `runs.js:304-307` special-cases it. | `initial` object from `location.hash`. |
| D9 | No date-range or numeric-range filter, no multi-select filter, no row-detail expansion. | Runs "Took" and "Started"; Schedules "Next". | Optional. |

Everything else below says "datatable.js as it is" only when D1-D9 do not block it.

Shared pickers that exist and can be reused: `pickMany.js` (multi-select chips with search, `free` for typed values, `labels`, `unknown`), `principals.js` (`pickPeople`, `principalsOf(org)` reads `api/people`), `linkpicker.js` (`pickLink`, dialog of credentials and fields), `forms.js` `suggest()` (datalist), `fillpreview.js` `attachFill()` (a `{ }` name menu plus a live "Becomes: …" line under a text field), `palette.js` (Ctrl+K), `launchcheck.js` `drawTagPicker` (tri-state tag chips). There is **no single-value search-and-select** component; `pickMany` with a limit of one chip would be it, and every "select with many options" below depends on adding it.

---

### 1. Part 1: every collection, page by page

Legend for the verdict column: **TABLE** = should be a table (reasons: three or more comparable attributes, sort/filter wanted, or must click in to compare). **keep** = a list/dl/chips is right. **fix** = already a table, needs the named change.

#### 1.1 Home (`index.html`, `home.js`, `homeview.js`)

| # | Collection | Items; server fields (route) | Shown | Form | Verdict |
|---|---|---|---|---|---|
| C1 | Running now (`home.js:59`) | Runs going. `/api/home` `running[]`: id, playbook, project, project_name, started, hosts, busy, trouble, tasks, task | name = playbook · project; task + "n of m hosts busy"; elapsed | `home-run` rows (hand-built, not `listRow`) | keep (dashboard glance, capped at 12). Add the template name (not sent by `/api/home`; `launch_facts` is only applied in `/api/runs`). |
| C2 | Needs you (`home.js:66`, config row `home.js:71`) | Finished runs with trouble in last 24 h. `needs_you[]`: id, playbook, project_name, outcome, trouble, ended | name, "n hosts in trouble", age | `home-run` rows | keep. Each row hides *which* hosts: the run record has `hosts{host: result}` but `/api/home` sends it too (it spreads `described`), so a title tooltip could list the failed host names. |
| C3 | Recently finished (`home.js:66`, 12 rows) | `finished[]` same fields | name, outcome text, age | `home-run` rows | keep; "All runs" chip leads to the Runs table. |
| C4 | Coming up (`home.js:182`) | `/api/schedules` `next[]` per schedule: name, project_name, target, next | name, "project · target", day+time | `home-run` rows, built from `listRow`-like markup by hand | keep (glance). |
| C5 | Get started steps (`home.js:108`) | static list | text | `<ol>` | keep. |
| C6 | Last two weeks (`home.js:137`) | `/api/home` `history[]`: project, runs[[started, went]] | one square per day | CSS strip chart | keep (chart). |

#### 1.2 Runs (`runs.html`, `runs.js`)

| # | Collection | Server | Shown | Form | Verdict |
|---|---|---|---|---|---|
| C7 | Runs (`runs.js:134` COLUMNS, `205`) | `/api/runs`: id, playbook, started, ended, outcome, trouble, hosts{host:result}, organization, project, project_name, read_inventory/read_source/read_by, can_cancel, can_delete, launched_by, template, template_slug, inventory | table: Result, Run (playbook + project stacked, fixed), Started, Took; hidden by default: Launched by, Template, Inventory, Hosts | `datatable.js` | **fix**: (a) Template, Launched by and Inventory are hidden by default but are the comparisons people make ("did my nightly template pass"); show Template and Launched by by default, move Run to second after Result only if Template is the name column; (b) no filter for Launched by or Inventory, only State/Project/Template (`runs.js:210-222`); (c) filter options go stale (D1); (d) no count of hosts in trouble as a number column (`run.trouble` is sent; the Result column prints "3 hosts in trouble" text but cannot be sorted by it); (e) Select mode instead of a checkbox column (D3); (f) project filter lists `project_name` but the Run cell shows project under the playbook, fine. Add columns: **Trouble** (`trouble` number, sort), **Hosts** count shown as a number (currently a button), **Ended**. |
| C8 | Waiting to start (`runs.js:239`) | `/api/queue`: run, place, template, project, template_slug, project_slug, who, queued_at, can_cancel, can_move; plus slots, running | template link, "3rd in line · project · started by who" | `actionRow` list | **TABLE** (small): Place, Template, Project, Started by, Waiting (from `queued_at`, **not shown today**), actions Run next / Cancel. datatable.js as it is (no search needed; `search` omitted, `noun: "waiting run"`). |

#### 1.3 Run (`run.html`, `app.js`, `summary.js`, `launched.js`, `latest.js`, `result.js`)

| # | Collection | Server | Shown | Form | Verdict |
|---|---|---|---|---|---|
| C9 | Run picker (`app.js:312-335`) | `/api/runs` all runs | `playbook · date · outcome` as `<option>` | plain `<select id="run-picker">` of every run | **keep as picker, but searchable** (see Part 2 I102). |
| C10 | Now: each host's activity (`summary.js:89`, `138`) | run model: host, state, current task, latest output, elapsed | progress arch, host, task, output, time; **above 12 hosts it collapses to one line per task group** (`summary.js:139-151`) | hand-built rows | keep ≤12; above 12 it hides which host is where. |
| C11 | Needs attention (`summary.js:166`) | derived list of slow/failed-continued cells | host (or "3 hosts"), task + note | button rows | keep. |
| C12 | Totals (`summary.js:206`) | counts per host per status (ok, changed, failed, ignored, skipped) | hand-built grid; **above 12 hosts it shows a single "N hosts" row** (`summary.js:208-210`) so the failing host cannot be found | `div.totals` grid | **TABLE** (see 1.14). |
| C13 | Files it left (`launched.js:84`) | `/api/runs/<id>/artifacts`: files[name,size,sha256], skipped | name link, "size · sha256 12…" | `div.artifact-file` rows | **TABLE**: Name (download link), Size, SHA-256 (short, full in title). datatable.js as it is (`noun: "file"`); add the total size (D4). |
| C14 | What was asked (`launched.js:38`) | `/api/launch-of`: asked{limit,tags,skip_tags,check,diff,verbosity,answers,variables,secret_answers,preset}, labels, who, template, project | label/value | `<dl class="facts">` | keep (key-value). |
| C15 | Latest output per host (`latest.js:36`) | per host: last output line, task, age, status | host, task·age, output | button rows | keep (it is a log view, not a record table). |
| C16 | This task on every host (`result.js:71`) | peers: host, status, elapsed | host, status word, time | `button.peer` list | **TABLE** for big runs: Host, Status, Took, with search; at 100+ hosts this list is unsearchable. Small panel, so datatable `search` only + sort. |
| C17 | Where the time went (`summary.js:283`) | 5 longest tasks | seconds + name | button list + drawing | keep. |
| C18 | Run links line (`app.js:312` `drawRunLinks`) | run→template/project/who | links | inline links | keep. |

#### 1.4 Launch (`launch.html`, `launch.js`, `launchtree.js`, `launchcheck.js`, `survey.js`)

| # | Collection | Server | Shown | Form | Verdict |
|---|---|---|---|---|---|
| C19 | Templates and workflows (`launchtree.js:54`, tree 91) | `/api/templates`: project, project_name, slug, name, description, group[], also_in, file, playbook, repository, inventory, inventories[], credentials[], ask[], defaults, survey[], presets[], can_launch, can_edit, forks, become, time_limit, strategy, webhook, notify, ansible_cfg, allow_vars, environment{slug,name}. `/api/workflows`: kind, project, name, description, group, steps[], survey, presets, notify, webhook, can_launch | name; one detail line = playbook (or "Workflow · n steps"); group shown only while searching; mark = can_launch | `listRow` rows inside a collapsible tree by project and group, with drag-to-move | **TABLE view in addition to the tree** (the tree is needed for groups and drag; see 1.14). |
| C20 | Template facts (`launch.js:186`) | same record | Playbook, Inventories (links), Credentials (**plain text, not links**, `launch.js:199`), Environment, Strategy, Webhook, Time limit, ansible.cfg notes, non-asked defaults | `<dl>` | keep as dl; link Credentials to the Credentials page (`credentials.html#<name>`) like Inventories are linked at `launch.js:191-197`; add a **Schedules** row (Part 3 F6). |
| C21 | Presets (`launch.js:125`) | `presets[]`: slug, label, answers, values | chip per preset | chip buttons | keep. |
| C22 | Survey questions (`survey.js:104-148`) | `survey[]`: name, label, type, default, required, options, worked_out, depends_on, min, max, pattern | one field per question | form fields | keep (see Part 2). |
| C23 | Selected hosts (`launchcheck.js:28`) | `/api/launch/preview` hosts[] | host name chips, natural sort, **capped at 60 with "and N more"** | chips | **TABLE** (small): Host, Groups (join with `/api/hosts` — groups per inventory), with search; removes the 60 cap. Cheap version: keep chips but the "and N more" becomes a button that opens a datatable dialog. |
| C24 | Playbook tags (`launchcheck.js:38`) | `tags[]` from the check | tri-state chips | chips | keep (good). Only available after a check that takes minutes. |
| C25 | Group form project select + name (`launch.html:38-41`) | `/api/groups` | — | `<select>` + text | see Part 2. |

#### 1.5 Projects (`projects.html`, `projects.js`)

| # | Collection | Server | Shown | Form | Verdict |
|---|---|---|---|---|---|
| C26 | Projects list, left (`projects.js:92`) | `/api/projects`: slug, name, description, owner, repositories[{name,kind,address or path,branch,layout,status{state,at,commit,subject,message}}], collections[], environment, cfg_allowed, retention, can_sync | name; one line: sync state + age ("3 repositories · Synced 2 h ago"); mark = worst state | `listRow` | **TABLE** (see 1.14). The list shows two of ~10 available attributes. |
| C27 | Repositories (`projects.js:109`) | repositories[] of the chosen project | per repository a `<dl>`: Repository, Branch, Files state, Commit | stacked `<section><dl>` | **TABLE only when there is more than one repository** (Name, Kind, Address/Folder, Branch, State, Last synced, Commit); one repository stays a dl. |
| C28 | Collections used (`projects.js:206`) | `collections[]` names | mono chips linking to Environments#collections | chips | keep. |
| C29 | Templates and workflows of the project (`projects.js:130`) | `/api/project`: templates[{slug,name,group}], workflows[...] | name, "Template · group" | `listRow` | **TABLE**: Name, Kind, Group (only three fields sent). Add Playbook, Inventories, Last run by joining `/api/templates` (already fetched by other pages) so this table is not thinner than Launch's. |
| C30 | Playbooks (`projects.js:100`) | `/api/project` playbooks[{repository,path,plays[]}] | path (mono), plays joined, "n plays" | `listRow` | **TABLE**: Playbook, Repository (if several), Plays (names), Plays count, **Run by** (templates using it: join `/api/templates` on repository+playbook; the playbook page already does this, `routes/projects.py` `playbook()`), primary action open playbook; secondary "Make a template". Highlights playbooks with no template. |
| C31 | Playbook "Run by" (`projects.js:243`) | `/api/playbook` templates[{slug,name}] | links | `link-list` | keep. |

#### 1.6 Environments (`environments.html`, `environments.js`, `envtab.js`, `pythontab.js`)

| # | Collection | Server | Shown | Form | Verdict |
|---|---|---|---|---|---|
| C32 | Environments list, left (`envtab.js:76`) | `/api/environments`: slug, name, description, ansible, base, collections[], python{}, system[], keep_conflicts, builtin, image, ready, status{state,image,at,message}, needed_by_collections, offered, projects[{slug,name}], file | name; "ansible-core X · n collections · n packages"; state word at the end | `listRow` | **TABLE** (see 1.14). Last build time, base image, used-by count are sent and not in the row. |
| C33 | Environment facts (`envtab.js:94`) | same | About, Ansible, Starts from, Collections (chips), Python packages (inline spans incl. "needed by"), System packages (comma text), Used by (chips), Image | `<dl>` | keep dl; Python packages as spans becomes a small table (Package, Version, Needed by) when more than ~8. |
| C34 | Collections table (`environments.js:117`, `154`) | `/api/library`: collections[{name,version,status{state,signed,verified,contents,message},projects[]}] | Collection, State, Signature, Used by; hidden: Namespace, Brought with it | `datatable.js` | **fix**: add **Version** as its own column (it is inside State text, so it cannot be sorted or filtered); show "Used by" count column; add filter "Used by no project"; it lives in the narrow left panel so only 2-3 columns show, give the table the main panel when the tab is Collections and put Galaxy search above it. |
| C35 | Galaxy search results (`environments.js:169`) | `/api/library/search`: results[{name,version,signed,requires,description,dependencies}] | name link, "version · signed · Ansible x", description, "Needs …" | `actionRow` | **TABLE**: Name, Version, Signed, Needs Ansible, Dependencies, Description; action Add / Update / In the library. datatable.js as it is (no `pick`). |
| C36 | Python packages (`pythontab.js:23`) | derived from environments | Package, Asked for, Environments, Needed by | `datatable.js` | fix: add **Count of environments** and a filter "Only conflicting versions" (the table already has `versions[]` per package; more than one distinct version across environments is a useful flag). |
| C37 | Package conflicts (`envtab.js:238`) | `/api/environments/check`: conflicts[{package, by[{by,spec}], have, suggestion}] | name, "X wants spec; …" | `actionRow` | **TABLE**: Package, Wanted by (list), Installed, Suggested pin; actions Pin/Drop/Move/Keep. Small, datatable.js as it is. |

#### 1.7 Artifacts (`artifacts.html`, `artifacts.js`)

| # | Collection | Server | Shown | Form | Verdict |
|---|---|---|---|---|---|
| C38 | Projects, left (`artifacts.js:46`) | `/api/artifacts`: projects[{slug,name,artifacts[{name,versions[{version,file,size,sha256,at,by,note}]}],can_upload}] | name; "n artifacts" / "None yet" | `listRow` | **TABLE** or fold into the main table (see 1.14). |
| C39 | Versions (`artifacts.js:73`) | versions of the chosen project | table: Artifact, Version, File, Size, SHA-256, Kept, By, Note | `datatable.js` | **fix**: no total size or count of artifacts (D4: "5 artifacts, 14 versions, 3.2 GB"); no "latest" marker per artifact (versions are sorted newest first per artifact server-side, then the table re-sorts by `at`); the table is per project so finding a file means clicking through projects: add a **Project** column and an "All projects" row at the top of the left list so one table covers the organization; size column right-aligned (D7). |

#### 1.8 Credentials (`credentials.html`, `credentials.js`, `knownhosts.js`, `onepassword.js`)

| # | Collection | Server | Shown | Form | Verdict |
|---|---|---|---|---|---|
| C40 | Credentials, left (`credentials.js:82`, tree in `drawCredentials`) | `/api/credentials`: name, kind, description, stored_in, needs[], may_have[], linked{}, set{fields,version,by,at}, file, line, manages, links, can_edit, can_change | name; description; "set"/"not set"/"on the server"; **type shown only as the folder name** | `listRow` inside a tree by type | **TABLE** (see 1.14). |
| C41 | Credential types, left (`credentials.js:199`) | `kinds{slug: {name, description, builtin, file, needs, may_have, fields[], inject}}` | name; "Built in / slug · n credentials" | `listRow` | **TABLE**: Type, Built in, Fields (count), Credentials (count), Injects (files/env/vars counts). datatable.js as it is; small (5 built-in + custom). |
| C42 | A type's fields (`credentials.js:215`) | `fields[]` name, label, secret, required, multiline, choices, default, help | Field, Label, Required, Secret | hand-built `<table class="type-fields">` | **fix**: already a table; add Multiline, Choices, Default columns (sent, not shown). Move to `datatable.js` for consistency (no search needed). |
| C43 | Injection maps (`credentials.js:226`) | inject.files/env/vars | name → template text | `<dl class="facts mono">` | keep. |
| C44 | Credentials of a type (`credentials.js:235-237`) | credentials of that kind | name chips | chips | keep, or drop once C40 has a Type filter. |
| C45 | Known hosts (`knownhosts.js:26`, inside `<details>` on Credentials) | `/api/known-hosts`: hosts[{host,names[],type,fingerprint}], can_forget | host (bold), "type fingerprint", Forget | `div.known-host` rows | **TABLE**: Host, Names, Key type, Fingerprint, Forget; search; link host to `host.html`. datatable.js as it is. Better placed under Inventory or Config than hidden in a `<details>` at the bottom of the Credentials list. |
| C46 | 1Password card (`onepassword.js:84`) | `onepassword{installed, token, connected}` | sentence | prose | keep. |

#### 1.9 Inventory and Host (`inventory.html`, `inventory.js`, `hosttable.js`, `host.html`, `host.js`)

| # | Collection | Server | Shown | Form | Verdict |
|---|---|---|---|---|---|
| C47 | Inventories, left (`inventory.js:86`) | `/api/inventories`: slug, name, description, kind, file, folder, sources[{name,kind,…,state,at,message,host_count,run}], credentials[], collections[], cache_minutes, state, at, message, host_count, templates[{project,slug,name}], can_sync, can_edit | name; "n hosts · read 3 days ago" or state; stale class | `listRow` in a tree by kind | **TABLE** (see 1.14). |
| C48 | All hosts / one inventory's hosts (`hosttable.js:59`) | `/api/hosts` and `/api/inventory`: name, in[{slug,name,kind,groups,vars,sources}] | Host, Inventories (chips, all-hosts view), Sources, Groups, Variables(first 4 names); variables addable as columns; filters Inventory, Source, Group, Variable text, In more than one inventory | `datatable.js` | **fix**: (a) **no last-run result column** although a host's latest result per template is one of the most asked things (needs a small addition to `/api/hosts`: last_run, last_result; `routes/hosts.py` already computes it per host); (b) the "Variable, or name=value" filter (`hosttable.js:84`) is free text, the names are known (see Part 2 I104); (c) no Group count column. |
| C49 | Inventory facts (`inventory.js:329`) | folder, cache_minutes, credentials[], templates[] | Folder link, Runs use, Credentials (links), Used by (links) | `<dl>` | keep; Used by becomes a count + expandable when > 6. |
| C50 | Sources (`inventory.js:188`) | `sources[]`: name, kind, files/project/path/inventory/limit, state, at, message, host_count, run | row: mark, "name · where", state sentence, buttons Output / Edit file / Read | `div.source-row` | **TABLE**: # (merge order), Name, Kind, From, Hosts (`host_count`), Last read (`at`), State, actions. Merge order matters (heading says "merged in this order") so default sort is order, no sort buttons needed. datatable.js as it is with `search` omitted. |
| C51 | Groups (`inventory.js:143`) | `/api/inventory` groups{name:{hosts[],children[],vars{}}} | `<details>` per group: name, "n hosts · groups: a, b", vars | `details` list inside collapsed `<details id="groups-part">` | **TABLE**: Group, Hosts (count), Child groups, Variables (count); row click filters the hosts table to that group (the host table already has a Group filter). datatable.js as it is. |
| C52 | Host panel, right (`inventory.js:110`) | `/api/hosts` entry.in[] | per inventory: link, group chips, variables `<dl>` | blocks | keep (detail). |
| C53 | Read output (`inventory.js:300`) | run lines | log | log div | keep. |
| C54 | Host: latest result per template (`host.js:62`) | `/api/host` latest[{id,playbook,started,outcome,result,project,project_name,template{project,slug,name}}] | template name, "when · project · result", Launch link | `actionRow` | **TABLE**: Template, Project, Result, When, Run (link), Launch (link). datatable.js as it is. |
| C55 | Host: runs that reached it (`host.js`, `draw`) | `/api/host` runs[] | Result, Playbook, Template, Project, Started | `datatable.js` | **fix**: add Duration (not sent: add `ended`) and an "Outcome of the run" column (sent: `outcome`) separate from the host's own `result`. |
| C56 | Host: gathered facts (`host.js:75`) | facts{} | label/value | `<dl>` | keep. |
| C57 | Host: inventories (`host.js:89`) | inventories[{slug,name,groups,vars,sources}] | block per inventory | blocks | keep; same as C52. |

#### 1.10 Schedules (`schedules.html`, `schedules.js`)

| # | Collection | Server | Shown | Form | Verdict |
|---|---|---|---|---|---|
| C58 | Schedules, left (`schedules.js:71`) | `/api/schedules`: project, project_name, slug, name, description, group, kind(template/workflow/read), target, source, rule, cron, timezone, words, if_running, paused, values, answers, file, next[3], week[], last_time, last_result, last_run, last_kind, can_edit | name; "words" (or "Paused · words"); next time | `listRow` in a tree by project | **TABLE** (see 1.14). Nine fields sent, three shown. |
| C59 | Agenda (`schedules.js:90`) | week[] per schedule | 7-day strip with marks | chart | keep (chart); its legend is the only place schedules are coloured. |
| C60 | Schedule detail (`schedules.js:137`) | same | dl: Runs, Sources, When, Overlap, Limit, answers, Last time | `<dl>` | keep. |
| C61 | Next run times (`schedules.js:173`) | next[] | chips | `ul.rule-times` | keep. |

#### 1.11 Workflow run, Approvals (`workflow.html`, `workflow.js`, `approvals.html`, `approvals.js`)

| # | Collection | Server | Shown | Form | Verdict |
|---|---|---|---|---|---|
| C62 | Steps of a workflow run (`workflow.js:72`) | `/api/workflow-run`: steps{name:{state,message,run,started,ended}}, definition.steps | name, "state · message", duration; link to the step's run | `home-run file-row` rows | **TABLE**: Step, State, Template/Action (`definition.steps[].action,target`), Started, Took, Message, Run (link). datatable.js as it is (`sort` omitted: keep definition order via an index column). The graph on the right stays. |
| C63 | What was asked (`workflow.js`) | answers, secret_names, preset, who | dl | `<dl>` | keep. |
| C64 | Other runs of workflows (`workflow.js:130`) | `/api/workflow-runs`: id, workflow, project_name, state, started, ended, who | name, "state · started" | `home-run` rows capped at 20 | **TABLE** (see 1.14): **the only place workflow runs are listed**; the Runs page lists only playbook runs. |
| C65 | Approvals (`approvals.js:44`) | `/api/approvals`: run, step, workflow, project, who, message, by[], asked_at, wait, when_late, can_answer, own | workflow link, message, "project · started by · asked/time left", reason box, Approve/Deny; or "Waiting for …" | `actionRow` | **TABLE** (see 1.14). |

#### 1.12 People, Organizations (`people.html`, `people.js`, `accounts.js`, `organizations.html`, `orgsform.js`)

| # | Collection | Server | Shown | Form | Verdict |
|---|---|---|---|---|---|
| C66 | Members, left (`people.js:62`) | `/api/people`: members[] (rules like local:sam, ldap:@ops, local:*, everyone) | the rule as a chip (tooltip = meaning); for admins a link to the account with "no account yet / switched off / no password yet" | chips | **TABLE** (see 1.14). |
| C67 | Teams, left (`people.js:75`) | teams{name:[rules]} | team name + chips of rules | blocks | **TABLE**: Team, Members (rules), Count; or fold teams into C66 as rows with Kind = team. |
| C68 | Who can do what (`people.js:89`) | grid[{principal, cells{key:{level,grants[]}}}], columns[{key,name}] | principals × (organization + each project) as a hand-built `<table class="access-grid">` of level buttons | hand-built table | **fix** (see 1.14): no sort, search or column choice; with 30 projects the grid is 31 columns wide. |
| C69 | Grants (`people.js` does not draw them) | `grants[]`: to, can, on[], file, line | **not shown on the page at all** (only in the edit form, `orgform.js:135`); each cell's "why" lists the grants that apply | — | **TABLE** (new): Who, Level, On, File:line (link to Config); the answer to "who has Run on credentials" without clicking cells. |
| C70 | Paused people (`people.js:165`) | `/api/probes`: paused[{person, probes, since}] | person, "n matching values · since", Let them go on | `actionRow` | **TABLE**: Person, Matching values, Since, action. Tiny; keep as rows is acceptable. |
| C71 | Accounts (`accounts.js:186`) | `/api/accounts`: accounts[{username,name,email,admin,admin_rule,disabled,must_change,has_password,allowed}], enabled, email, signed_in[{method,username,seconds,browsers}] | Username, Name, Email, Administrator, State | `datatable.js` | **fix**: add Last sign-in / Signed in now (sent in `signed_in`, shown in a separate list, join on username when method is local), Organizations (not sent; add), filter Administrators. |
| C72 | Signed in now (`accounts.js:211`) | signed_in[] | "method:user · n browsers · latest sign-in …", Sign out everywhere | `actionRow` | **TABLE**: Person (method:name), Browsers, Latest sign-in, action. Also covers pam/ldap/oidc people, which C71 does not. |
| C73 | Organizations (`orgsform.js:67`) | `/api/orgs`: slug, name, broken, accent, admin; instance, retention, default_organization | name as chip link to People; admins get × delete chip | chips | **TABLE**: Name, Folder (slug), You are (admin / member), Accent swatch, Status (broken), actions. Add counts (members, projects, templates, runs) to `/api/orgs`. |

#### 1.13 Config, Profile, Settings, Guide, Login

| # | Collection | Server | Shown | Form | Verdict |
|---|---|---|---|---|---|
| C74 | Config files, left (`config.js:49`) | `/api/config`: files[{path, kind, problems[{line,message}], …}] | short path, "n problems" or "not used yet", grouped by Instance/Organization/Project X | `a.file-row` in sections | **TABLE**: File, Group, Kind, Problems (count, sort by); filter "Has problems". The first row opened is already "first with problems" (`config.js:233`). datatable.js as it is. |
| C75 | Recent activity (`config.js:141`) | `/api/activity` | When, Who, What, To, Outcome(hidden), Detail | `datatable.js` | fix: Outcome is hidden by default but a refused action is the point of an activity log; show it with `rowClass` for refusals. |
| C76 | Config history (`history.js`) | `/api/config/history` | When, Who, Change, File then | `datatable.js` | ok. Compare "From/To" are `<select>` of every version (`history.js:59`): Part 2 I106. |
| C77 | API tokens (`tokenpanel.js:36`) | `/api/tokens`: id, name, organization, level, templates[], expires, last_used, owner | Name, Organization, Level, Only, Until, Last used, Owner (admins) | `datatable.js` | ok. Add Created and a count of templates instead of the joined text. |
| C78 | Email subscriptions (`profile.js:100`) | preferences.options.subscriptions[{thing: "template:project/slug", when}] | slug, "Template · When it fails", Stop | `actionRow` | **TABLE**: Name, Kind, Project (split `thing`), When (a select in the cell: failure/fixed/always), Stop. datatable.js as it is. (D6 if the select is in a cell.) |
| C79 | Accents (`profile.js:drawAccents`) | organizations[] | per organization colour picker | rows | keep. |
| C80 | Guide contents and results (`guide.js:95`, `124`) | markdown | tree/outline; result links with snippet | markdown / links | keep. |

Count: **80 collections** (C1-C80), of which 6 are charts/prose/dl that stay as they are.

#### 1.14 Table specifications for each TABLE verdict

"datatable.js as is" means: it can be built today with the listed options; D-numbers are the missing parts from section 0.

| For | Columns (field) | Default sort | Filters | Row's primary action | Engine |
|---|---|---|---|---|---|
| **Schedules** (C58) | Name (`name`, fixed); Project (`project_name`, blank = organization); Kind (`kind`: template/workflow/inventory read); Target (`target`, link as `targetAddress`); When (`words`); **Next run** (`next[0]`, `sortValue` = ISO string, shown as day + time); Last run (`last_time` + `last_result`, link `last_run`); Overlap (`if_running`, hidden); Timezone (hidden); State (Paused/Active) | Next run ascending (paused last) | toggles State (All / Active / Paused); selects Project, Kind; text search | `pick` selects the row and shows the detail panel on the right as today | as is, plus D2 only if grouping by project must stay (a Project filter replaces it). D1 (filter options refresh every 30 s, `schedules.js:REFRESH_MS`). Add `Last result` filter (failed last time). |
| **Workflow runs** (C64) | Workflow (`workflow`, fixed); Project (`project_name`); State (`state`, with shape); Started (`started`); Took (`ended - started`); Started by (`who`); Id (hidden) | Started descending | toggles State (Running / Failed / Succeeded / Cancelled / Waiting); select Workflow, Project, Started by | `pick` → show run (hash) | as is (D1 for poll); give it a tab "Workflow runs" on the Runs page so there is one place for history. |
| **Approvals** (C65) | Workflow (link, fixed); Step; Message; Project; Started by (`who`, "(you)" if `own`); Asked (`asked_at`, age); **Time left** (`wait` − elapsed; "never" when `wait` null; red when late); Approvers (`by[]`); Can you answer (`can_answer`) | Time left ascending, then asked ascending | toggle "For me / All" (`can_answer`); select Workflow | Approve / Deny buttons in `actions`, with a Reason input | engine OK except D6 (the Reason input is rebuilt by every draw; `approvals.js:85-86` already skips redraw while typing, keep that). |
| **Launch table view** (C19) | Name (fixed); Kind (template/workflow); Project; Group (`group` joined " / "); Playbook (`repository/playbook`); Inventories (`inventories` or `inventory`); Credentials (`credentials`); Asks (`ask` count); Environment (`environment.name`); Webhook (`webhook.provider`); Forks, Become (hidden); Can launch (`can_launch`) | Name | selects Project, Kind, Group, Inventory, Credential, Environment; toggle "I can launch" | `pick` selects (hash = template key) and fills the form on the right as today | as is; keep the tree as a second view (toggle "Tree / Table") because the tree does group moves by drag. Add **Last run** and **Last result** (not sent; `launch_facts` machinery exists, add to `/api/templates`) and **Schedules** (join `/api/schedules` `target`). |
| **Credentials** (C40) | Name (fixed); **Type** (`kind` → `kinds[kind].name`); Kept in (`stored_in`: vault / op:// / file / env); State (set / not set / on the server); Set by (`set.by`); Set on (`set.at`); Fields set (`set.fields`); Linked fields (`linked` count); Used by (join templates/inventories `credentials[]`, count) | Name | selects Type, Kept in, State | `pick` shows the secret form | as is; D2 for the by-type grouping if wanted. |
| **Inventories** (C47) | Name (fixed); Kind (`KINDS[kind]`); State (`state`); Hosts (`host_count`); **Read** (`at`, stale tint when older than 7 days, `sortValue` = ISO); Sources (`sources.length`, names in title); Credentials; Collections (hidden); Cache (`cache_minutes`, hidden); Used by (`templates.length`) | Name | toggles State (synced/failed/never); selects Kind, Credential | `pick` | as is. "All hosts" stays a pinned first row above the table. |
| **Run totals** (C12) | Host (link to `host.html`, fixed); ok; changed; failed (incl. unreachable, interrupted); ignored; skipped; Status/Now (running/done/stopped); Took | **failed descending**, then host | toggles "Only hosts with failures"; search | click row → show that host in the log (`dom.js hostButton` behaviour) | datatable.js: the cells need to be live (the run polls every 800 ms by default): needs D6 (patching) or draw only when counts change. For >12 hosts it replaces the single-row collapse (`summary.js:208`). |
| **Projects** (C26) | Name (fixed); Owner; Repos (`repositories.length`); Source (`address` or `path` of the first); Branch; **State** (worst of repos) with shape; Last synced (max `status.at`); Commit (`status.commit` short + `subject`, hidden); Environment; Collections (count); Templates (from `/api/templates` counts) | Name | toggles State; selects Owner, Environment | `pick` shows detail (as now) | as is. The left panel would become wider or hold only Name+State: allow a "Table" tab at the top of Projects with the full table, row click opens the detail. |
| **Playbooks** (C30) | Playbook (`path`, mono, fixed); Repository; Plays (names joined); Play count; **Run by** (template names joined; count); | Playbook | toggle "Not run by any template"; select Repository | open playbook (hash) | as is (join computed client-side from `/api/templates`). |
| **Project templates/workflows** (C29) | Name; Kind; Group; Playbook; Inventories; Credentials | Name | Kind, Group | open on Launch (`href`, D5) | as is, with D5. |
| **People: members** (C66, C67, C68 merged) | Who (rule, `sayPrincipal`, fixed); Kind (person / group / pattern / team / everyone, parsed from the rule); Method (local / pam / ldap / oidc); Account state (admins only, from `/api/accounts`); Teams (teams that list this rule, derived); **Organization** level (`cells.organization.level`) then one column per project through `more(rows)` ("Projects as columns", `moreLabel`); the cell is the existing level button | Who | select Kind, Method, Level (on the organization column); search | click a level cell → the "why" panel (as now) | datatable.js: `more` already exists for variable columns, so this is its intended use; cell render = `access-cell` button; `pick` not used (cell button is the action). |
| **Grants** (C69) | Who (`to`); Level (`can`); On (`on[]` joined); Where (`file:line` link to Config) | Who | select Level, Who | open the file at the line (`config.html#file`) | as is; new data already sent. |
| **Environments** (C32) | Name (fixed); State (`stateOf`: Ready / Building / Changed since build / Not built); ansible-core; Collections (count); Python packages (count); Used by (`projects.length`, names in title); Last build (`status.at`); Base image (hidden) | Name | select State; toggle "Used by no project" | `pick` | as is. |
| **Known hosts** (C45) | Host (link to host page); Key type; Fingerprint (short, full in title); Names (hidden) | Host | select Key type | Forget | as is (+ D3 to forget several). |
| **Run queue** (C8) | Place; Template (link); Project; Started by; Waiting (`queued_at`) | Place | none | Run next / Cancel | as is. |
| **Files a run left** (C13) | Name (download link); Size; SHA-256 | Name | none | download | as is (D4 total size). |
| **Sources** (C50), **Groups** (C51), **Host latest per template** (C54), **Package conflicts** (C37), **Galaxy results** (C35), **Selected hosts** (C23), **Peers** (C16), **Signed in** (C72), **Subscriptions** (C78), **Organizations** (C73), **Config files** (C74), **Step list** (C62) | as in the rows above | — | — | — | as is. |

##### Collections that are tables but are missing something (summary)

- Runs (C7): Template / Launched by / Inventory hidden by default; no trouble count column; filters lack Launched by.
- Collections (C34): Version is buried in State.
- Python packages (C36): no environment count, no version-conflict flag.
- Artifacts (C39): no total, no size alignment, no project column.
- Hosts (C48): no last-run result; variable filter is free text.
- Host runs (C55): no duration.
- Activity (C75): Outcome hidden.
- Accounts (C71): no last sign-in, no organizations.
- Tokens (C77): no Created.
- Type fields (C42): hand-built table without Multiline/Choices/Default.
- Access grid (C68): hand-built, no sort/search/column choice.

##### Left-side "list" panels that show a name and one line when the server sends much more

Launch templates (C19: 2 of 28 fields), Projects (C26: 2 of ~10), Environments (C32: 3 of ~12), Inventories (C47: 2 of ~14), Schedules (C58: 3 of ~20), Credentials (C40: 2 of ~12, and not the type), Artifacts projects (C38: 1), Approvals (C65: everything is in one line), Members (C66: the rule only), Config files (C74: path and problems only).

---

### 2. Part 2: every input

How to read: **Now** is what the field is today. **Should be** is the change. **Values from** names where the program already has the valid values (the page has fetched them, or an existing route returns them) or says **NEW ROUTE** when only the server knows. Components: `pickMany` = `pickmany.js`; `pickPeople` = `principals.js`; `suggest` = `forms.js:73` datalist; `attachFill` = `fillpreview.js`; **searchSelect** = a single-value version of `pickMany` that does not exist yet (needed by about a dozen rows; build it first).

Routes that already hold useful values and are fetched by several forms: `/api/projects` (names, repositories, owner), `/api/project?slug=` (playbooks with plays, inventory_files, templates, workflows), `/api/templates` and `/api/workflows` (everything about each), `/api/inventories`, `/api/inventory?slug=` (hosts, groups, variables of one), `/api/hosts` (every host with groups and variables per inventory), `/api/credentials` (names, kinds, fields, `kinds{}` with each type's fields), `/api/library` (collections), `/api/environments`, `/api/people` (members, teams, grants, targets), `/api/accounts` (instance admins only), `/api/groups` (template and workflow group folders), `/api/runs`, `/api/config` (every config file path), `/api/schedules`, `/api/survey/options`, `/api/pypi?name=`, `/api/library/search?q=`.

#### 2.1 Launch and surveys (`launch.js`, `launchvalues.js`, `launchcheck.js`, `survey.js`)

| # | File:line | Label as written | Now | Should be | Values from / component |
|---|---|---|---|---|---|
| I1 | `launchvalues.js:116` (field used at `launch.js:286`) | "Limit" | free text, hint "Hosts or groups, separated by commas"; `attachFill` adds `{ }` and "Becomes:" | `pickMany` with `free` (patterns allowed: `web:&prod`, `db*`, `!staging`), options = host names and group names of the template's inventories, a live "matches 14 hosts" line (Part 3 F2) | `template.inventories[]` slugs → `/api/inventory?slug=` (hosts[], groups{}) or `/api/hosts`. For a template that names an inventory **file** (`template.inventory`) the hosts exist only after the check: keep free text there. |
| I2 | `launchvalues.js:116` | "Only tags" | comma text; tag chips (tri-state) appear only after "Run selection check", which reads the inventory and "may take a minute" | `pickMany` (free) fed by the playbook's tags **before** any check | **NEW ROUTE**: tags of a playbook without reading the inventory (`ansible-playbook --list-tags` needs no hosts; or a static scan of `tags:` in the project's playbook, the server already reads the file in `/api/playbook`). Until then keep `drawTagPicker` (`launchcheck.js:38`). |
| I3 | same | "Skip tags" | same | same, in the same picker (tri-state chips already exist: `launchcheck.js:38` writes both boxes) | same |
| I4 | `launchvalues.js:88` | "Detail" | `<select>` 0,1,2,3,4 | segmented buttons / radio "Normal, -v, -vv, -vvv, -vvvv" (the builder and templates already label them `-v…`: `templateform.js:303`) | static |
| I5 | `launchvalues.js:95` | "Variables" | textarea, one `name = value` per line, free names; `template.allow_vars` is sent and **never used on this page** (`allow_vars` is read only in `builder.js:375` and the template form) | key/value rows (like `templateform.js:351`) whose name is a `searchSelect` of `template.allow_vars` when that list is non-empty, and of variable names found in the playbook/inventory otherwise | `template.allow_vars` (sent by `/api/templates`); inventory variable names from `/api/hosts` vars; playbook variables **NEW ROUTE** (optional) |
| I6 | `launch.js:232` | "Email me" | `<select>` No / When it fails / When it works again / After every run | radio group (4 short options, one choice, always visible) | static |
| I7 | `launch.html:38-40` | Project select (`group-project`) + "Group name" (`Deploys / Web`) | select + free text where `/` nests; existing groups are in `madeGroups` (`launch.js:51`) | project stays a select; "Group name" a `searchSelect` over that project's existing group paths with "Make “…”" for a new path | `/api/groups` (already read, `readGroups`) |
| I8 | `survey.js:64-97` | a "choice" question | `<select>`; from 12 options a "Filter n options" box above hides `<option>`s | `searchSelect` (one control) for every choice question | `question.options` or `/api/survey/options` |
| I9 | `survey.js:49-62` | a "multiple choice" question | checkbox list; "Filter" box from 12 | `pickMany` chips once more than ~8 options | same |
| I10 | `survey.js:109-113` | a "list" question | textarea, "One per line" | keep; note the inconsistency: the schedule form and preset editor ask for the same answer as comma-separated text (`scheduleform.js:222`, `preseteditor.js:121`) | — |

#### 2.2 Template, survey and preset forms (`templateform.js`, `surveyeditor.js`, `preseteditor.js`, `webhookfields.js`)

| # | File:line | Label | Now | Should be | Values from / component |
|---|---|---|---|---|---|
| I11 | `templateform.js:207` | "Project" (new template) | `<select>` | `searchSelect` when more than ~8 projects; last option "New project…" (F5) | `projects` passed in |
| I12 | `templateform.js:220` | "Group" | select of known groups + "No group"; help says "make one with New group" | keep select, add "New group…" inline (F5) | `groups` map passed in |
| I13 | `templateform.js:229` | "Repository" | select | keep (2-3 values) | project |
| I14 | `templateform.js:238` / `241` | "Playbook" | select of playbooks found, or **free text** when none were scanned ("sync the project to choose from a list") | `searchSelect` showing path + play names; when none scanned, a button "Sync project" next to the text box | `/api/project` playbooks[{repository,path,plays}] |
| I15 | `templateform.js:246` | "Hosts from" | `<select>` 2 options | radio | static |
| I16 | `templateform.js:262` | "Inventory file" | text + `suggest` of `inventory_files` | already right | — |
| I17 | `templateform.js:271` | inventories | `pickMany` | already right; add a count of hosts per option (`host_count`) in the label | `/api/inventories` |
| I18 | `templateform.js:286` | "Limit" (default) | text; `attachFill` only for saved templates (`templateform.js:338`) | same as I1, options from the inventories chosen in the same form (`draft.inventories`) | `/api/inventory?slug=` per chosen inventory |
| I19 | `templateform.js:288`, `290` | "Tags", "Skipped tags" | comma text | chips as I2/I3 | playbook tags (**NEW ROUTE**) |
| I20 | `templateform.js:293` | "Strategy" | select, three long sentences | radio with the sentences as labels | static |
| I21 | `templateform.js:303` | "Verbosity" | select 0-4 | segmented | static |
| I22 | `templateform.js:351`/`353` | "Variable" / "Value" rows | free text | name `suggest` from names found in the playbook and the chosen inventories' variables | `/api/hosts` vars; playbook scan **NEW ROUTE** |
| I23 | `templateform.js:367`-`368` | "Email" / "When" | `pickPeople` ✓ / select 3 | When → radio | `pickPeople` already right |
| I24 | `templateform.js:372` | "Variables that may be set at launch" | comma text | `pickMany` (free) whose options are the names in the Variables rows above it and the survey questions | draft in the same form |
| I25 | `templateform.js:384` | "Credentials it uses" | `pickMany` of names | right; show kind in each option (`labels: name → "name (SSH key)"`), "New credential…" (F1) | `/api/credentials` kind |
| I26 | `webhookfields.js:35` | "Launched by" | select 6 | keep select (6 named providers) | static |
| I27 | `webhookfields.js:36` | "Only for the branch" | free text ("Any branch") | `searchSelect` of the project's repository branches, free allowed (`*`) | **NEW ROUTE**: branches of a project's repository (`git ls-remote`, `git_sync.py`) |
| I28 | `surveyeditor.js:74` | "Type" | select 8 | keep (8 labelled types) | static |
| I29 | `surveyeditor.js:114` | "Default" | free text for every type; comma text for list/multiple choice | for choice a `searchSelect` of the options above it; for multiple choice `pickMany` of the options; for numbers a number input | the same card's Options textarea (`:88`) |
| I30 | `surveyeditor.js:88` | "Options" | textarea one per line | keep (or chips) | — |
| I31 | `preseteditor.js:85`, `97` | "Check mode", "Diff", "Verbosity" | select "The template's / On / Off" and the -v set | tri-state radio | static |
| I32 | `preseteditor.js:109` | preset "Limit", "Tags", "Skipped tags" | text | as I1-I3 | as I1-I3 |
| I33 | `preseteditor.js:121` | preset answer per survey question | **text for every question type**, even choice questions (options are printed as help text) | the survey's own control per type (`searchSelect` for choice, `pickMany` for multiple choice, number input for numbers) | `question.options` already passed to `drawPresetEditor(…, questions)` |

#### 2.3 Schedules (`scheduleform.js`)

| # | File:line | Label | Now | Should be | Values from / component |
|---|---|---|---|---|---|
| I34 | `scheduleform.js:103` | "Project" | select | keep; with I35 combine as one target picker: `searchSelect` over "project / name" for templates and workflows | `/api/templates`, `/api/workflows` (already loaded as `targets`) |
| I35 | `scheduleform.js:121`, `127` | "Runs" / "Template" (or Workflow, Inventory) | select of kinds (3) + select of that project's targets | "Runs" → radio; target → `searchSelect` | same |
| I36 | `scheduleform.js:134` | "If the last run is still going" | select 3 | radio, each option with its sentence (`RUNNING` at `schedules.js:31`) | static |
| I37 | `scheduleform.js:177` | "Written" | select In words / Cron | radio | static |
| I38 | `scheduleform.js:183` | "Rule" | free text; grammar `day at 02:00`, `weekday at 02:00`, `monday and thursday at 18:30`, `first monday of the month at 09:00`, `day 15 of the month at 06:00`, `hour at :15`, `15 minutes`, `day at 08:00 and 20:00`, or five cron fields; a live preview exists (`showPreview` via `/api/schedules/preview`) | a builder that writes the same text: [Every: day / weekday / weekend / chosen days / Nth weekday of month / day N of month / hour / N minutes / N hours] + day chips + time chips; Cron mode shows five labelled boxes. Keep the preview. | grammar in `schedule_rules.py:1-20`; static lists |
| I39 | `scheduleform.js:185` | "Timezone" | text + `suggest` of `Intl.supportedValuesOf("timeZone")` | already right | — |
| I40 | `scheduleform.js:206` | "Limit" | text | as I1, from the chosen target's inventories | `targets[].inventories` + `/api/inventory?slug=` |
| I41 | `scheduleform.js:219-229` | survey answers | `select` for single choice only; **comma text for multiple choice and lists**, text for everything else | per-type control as I33 | `question.options` (already used for choice) |

#### 2.4 Workflow builder (`builder.js`, `stepworkflow.js`)

| # | File:line | Label | Now | Should be | Values from / component |
|---|---|---|---|---|---|
| I42 | `builder.js:179` | "Group" | free text "Deploys / Web" (while the template form uses a select of known groups) | same control as I7/I12, list of the project's groups; the builder receives no groups map today (`launch.js:build`) | `/api/groups` |
| I43 | `builder.js:183` | "Project" | select | as I11 | — |
| I44 | `builder.js:459` | "Template" (step) | select of every template, own project first | `searchSelect`; "New template…" (F10) | `templates` already passed in |
| I45 | `builder.js:447` | "Does" | select (run, sync, switch, …) | radio/segmented | static |
| I46 | `builder.js:348` | step "Limit", "Tags", "Skipped tags" | text, comma text | as I1-I3, from the chosen template's inventories | `templateOf(step.target).inventories` |
| I47 | `builder.js:357`, `363` | step "Check mode", "Diff", "Verbosity" | selects with "The template's (on/off)" | tri-state radio | static |
| I48 | `builder.js:375` | "Variable" | text; placeholder is `template.allow_vars[0]` | `suggest` of `template.allow_vars` (all of them) | sent |
| I49 | `builder.js:395` | "Answer: <question>" | text, hint "Ask the workflow: {{ workflow.name }}" | text with `suggest` of `question.options` (choice) so values and `{{ workflow.x }}` both work | `template.survey[].options` |
| I50 | `builder.js:466` | "Choose by" | free expression | `attachFill` with `workflowNames()` (it is attached to limit, variables, answers and email text, **not to this field or to "Only if"**) | `workflowNames()` |
| I51 | `builder.js:468` | "Cases" | comma text | `pickMany` (free) | — |
| I52 | `builder.js:552` | "Only if" | free expression | `attachFill` as I50 | same |
| I53 | `builder.js:497` | "Method" | select POST/PUT/PATCH/GET | radio | static |
| I54 | `builder.js:499` | "Token credential" | **free text**, "None" | `searchSelect` of credentials whose kind is `token` | `/api/credentials` (`credentials[].kind`, `kinds`) |
| I55 | `builder.js:512` | "When nobody answers in time" | select 2 | radio | static |
| I56 | `builder.js:548` | "Convergence" | select 2 | radio | static |
| I57 | `builder.js:479`, `506` | step "To", "Who may approve" | `pickPeople` ✓ | right | — |

#### 2.5 Projects, inventories, hosts (`projectform.js`, `inventoryform.js`, `hostseditor.js`)

| # | File:line | Label | Now | Should be | Values from / component |
|---|---|---|---|---|---|
| I58 | `projectform.js:132` | "Owner" | free text "team:web-ops" ("a team, or a person") | single `pickPeople` (teams as `team:x`, member rules) | `/api/people` via `principalsOf` |
| I59 | `projectform.js:82` | "Runs in" | select of environments | right; "New environment…" (F5) | `/api/environments` |
| I60 | `projectform.js:145` | repository "Kind" | select 2 | radio | static |
| I61 | `projectform.js:160` | "Address" / "Folder" | free text | `suggest` of addresses other projects already use; folder stays free | `/api/projects` repositories |
| I62 | `projectform.js:166` | "Branch" | free text, "Its default branch" | `searchSelect` of branches of the address typed | **NEW ROUTE**: branches of a repository address (as I27) |
| I63 | `projectform.js:102` | collections | `pickMany` ✓ | right; "Add from Galaxy" inline (F7) | `/api/library` |
| I64 | `inventoryform.js:192` | "Hosts come from" | select 3 | radio | static |
| I65 | `inventoryform.js:201` | "Folder or file" | free text (`hosts`, `cloud/aws_ec2.yml`) | `suggest` of the files already in the inventory's folder when editing | `/api/inventory/files` (edit permission) exists; for a new inventory free |
| I66 | `inventoryform.js:206`, `234` | "Project", "Inventory" | selects | `searchSelect` for Inventory when many; Project select fine; the File path has `suggest` ✓ (`:222`) | `/api/inventories`, `/api/projects` |
| I67 | `inventoryform.js:236` | "Matching" | free text, Ansible host pattern "web:&prod, db*, !staging" | `pickMany` (free) of the source inventory's groups and hosts with a live "matches N hosts" line | `/api/inventory?slug=<source>` hosts/groups |
| I68 | `inventoryform.js:276`, `284` | "Credentials its sources need", "Collections its sources need" | `pickMany` ✓ | right; credential options show the kind; "New credential…" (F1), "Add from Galaxy" (F7) | `/api/credentials`, `/api/library` |
| I69 | `hostseditor.js:215` | host "Groups" | comma text with a datalist (a datalist completes only the first word, not after a comma) | `pickMany` of the inventory's groups, free to add (new groups appear in the Groups section) | the form's own `groups` |
| I70 | `hostseditor.js:245` | group "Groups inside it" | same | same | same |
| I71 | `hostseditor.js:332` | "Groups for all of them" (Add several) | same | same; also show "adds 20 hosts" for `web[01:20]` | same |
| I72 | `hostseditor.js:106` | "Variable name" | free text | `suggest` of names used on other hosts/groups of this inventory plus `ansible_host`, `ansible_user`, `ansible_port`, `ansible_connection`, `ansible_ssh_private_key_file`, `ansible_become` | `files.host_vars`, `files.group_vars` already read in `openHostsEditor` |

#### 2.6 Credentials, environments, artifacts (`credentialform.js`, `credentialtypeform.js`, `onepassword.js`, `envtab.js`, `pythontab.js`, `artifacts.html`)

| # | File:line | Label | Now | Should be | Values from / component |
|---|---|---|---|---|---|
| I73 | `credentialform.js:107` | "Kind" | select of all types (custom ones labelled `Name (slug)`) | keep; add the type's description under it | `view.kinds` |
| I74 | `credentialform.js:128` | "Kept in" | select 4 (vault / 1Password / file / environment variable) | radio with each place's help line | static |
| I75 | `credentialform.js:129` | file path / env variable name / op reference | free text; the op reference has a picker only when connected | path and variable name stay free; 1Password: see I80 | — |
| I76 | `credentialform.js:163`-`164` | "Comes from" + "Its field" | two selects per field | use the same dialog as `credentials.js` `pickLink` (searchable list of credentials with their fields) instead of two selects | `pickLink(field, credentials, fieldsOf)` exists |
| I77 | `credentialtypeform.js:103` | "Choices" | comma text | `pickMany` (free) | — |
| I78 | `credentialtypeform.js:133` | inject text (`{{ fields.token }}`) | plain text/textarea | `attachFill(value, null, ["fields.<name>…", "files.<name>…"])` from the same form's field names | `draft.fields` |
| I79 | `credentialtypeform.js:96-110` | "Field", "Label", "Help", "Default" | free text, one card per field | free text is right; lay the fields out as one editable table (Field, Label, Secret, Required, Multiline, Choices, Default) instead of a tall card each | `draft.fields` |
| I80 | `onepassword.js:225-228` | "Vault", "Item", "Field" | three `<select>`s filled by successive calls; items can number hundreds | `searchSelect` each | `api/credentials/onepassword` (exists) |
| I81 | `envtab.js:309` | "Ansible" | select of 6 hard-coded releases | right | — |
| I82 | `envtab.js:312` | "Starts from" | free text image | `suggest` of the bases other environments use | `context.view.environments[].base` |
| I83 | `envtab.js:320` | "Package" / "Version" rows | free text | package `suggest` from packages the project requirements offer (`environment.offered[].python`) and packages named in other environments; version from PyPI (`/api/pypi?name=` returns versions and is used on another tab: `pythontab.js:75`) | existing routes |
| I84 | `envtab.js:337` | "System packages" | comma text | `pickMany` (free) | — |
| I85 | `pythontab.js:75` | "Version" | select of every released version | `searchSelect` | `found.versions` |
| I86 | `artifacts.html:34`-`35` | "Name", "Version" | Name has a datalist ✓; Version free text | Version prefilled with the next one (bump of the newest of that name) | `project.artifacts[].versions[0].version` |

#### 2.7 People, organizations, settings, accounts, login, profile

| # | File:line | Label | Now | Should be | Values from / component |
|---|---|---|---|---|---|
| I87 | `orgform.js:138` | grant "Who" | text with a datalist (`list: principals.id`) of members, accounts, teams, "everyone" | single `pickPeople` (same chips and validation as team members, and typed `oidc:@ops` accepted) | `principalsOf` / the form's own lists |
| I88 | `orgform.js:140` | "Can" | select 5, help "Each level includes those before" | ordered segmented control (View, Use, Run, Edit, Admin) | static |
| I89 | `orgform.js:104` | "Members" | `pickMany` with local accounts (only if the person is an instance administrator: `fetch("api/accounts")` fails otherwise), free typed rules | right; for organization administrators who are not server administrators the account list is empty | **NEW ROUTE**: accounts (name, email) an organization administrator may add; plus, for LDAP/OIDC, group search (`ldap_login.py`) |
| I90 | `orgform.js:121` | team "Members" | `pickMany` ✓ | right | — |
| I91 | `settings.js:62` (`control`, kind list); `auth/settings.py:102-103` | "Who may sign in and view", "Administrators" | textarea, one rule per line, syntax in `RULE_HELP` | principal picker: `pickMany` with `fitsPrincipal` (plus `oidc:*`), accounts from `/api/accounts` for `local:` | `/api/accounts` |
| I92 | `settings.js:62`; `auth/settings.py:119` | "Trusted reverse proxies" | textarea, one IP address per line | `pickMany` (free) validated as an address | — |
| I93 | `settings.js:62`; `auth/settings.py:125` | "PAM service" (help: "A file name in /etc/pam.d") | free text | `searchSelect` | **NEW ROUTE** (admin-only): names in `/etc/pam.d` |
| I94 | `settings.js:62`; `auth/settings.py:112-114,131,170` | "Certificate file", "Key file", "CA file" | free text paths on the server | stay free; no safe route should list server directories | — |
| I95 | `settings.js:62`; `auth/settings.py:167` | "Scopes" | free text, space separated | chips (free) with `openid profile email groups` offered | static |
| I96 | `login.html:26` | "Account type" | select | radio (2-4 methods) | `method` list the page already has |
| I97 | `accounts.js:136`-`140` | Username, Name, Email, Password | free text | right; "Send a test to" (`accounts.js:237`) prefilled with the person's own address | session |
| I98 | `instanceform.js:55` | "Default organization" | select | right | `/api/orgs` |
| I99 | `tokenpanel.js:88` | "Level" | select 5, each with a sentence | radio list with the sentences | static |
| I100 | `tokenpanel.js:86` | "Organization" | select | right (few) | — |
| I101 | `tokenpanel.js:100` | "Only these templates" | `pickMany` ✓ | right | — |

#### 2.8 Search, filters, palette, other

| # | File:line | Label | Now | Should be | Values from / component |
|---|---|---|---|---|---|
| I102 | `app.js:312-335`, `run.html:30` | run picker (aria "Run") | one `<select>` of every run, text `playbook · date · outcome` | `searchSelect` that also finds template, person, host | `/api/runs` |
| I103 | `app.js:578` (`#host-filter`) | "Hosts" (run toolbar) | free text with wildcards | keep text, add a menu of the run's hosts | run model |
| I104 | `hosttable.js:84` | "Variable, or name=value" | free text filter | combobox of variable names, then the value box | `variables(found)` (`hosttable.js:60`) already lists every name |
| I105 | `datatable.js:160-170` | every `select` filter (Runs: Project, Template; Config activity: Person, Action, Outcome; Hosts: Inventory, Source, Group; Collections: Namespace) | plain select with every value | `searchSelect` when more than ~12 values | the rows |
| I106 | `history.js:59`-`60` | "From", "To" | select of every version "date · author" | right (a few versions); clicking a row's "Compare with now" already sets them | — |
| I107 | `palette.js:67-95` | Ctrl+K "Go to a page, template, host, run…" | gathers pages, templates, workflows, inventories, hosts (2000), runs (50), Guide | add: projects, credentials, schedules, environments, collections, teams/people, config files, playbooks, host groups, other organizations (switch) | `/api/projects`, `/api/credentials`, `/api/schedules`, `/api/environments`, `/api/library`, `/api/people`, `/api/config`, `/api/orgs` all exist |
| I108 | `editor.js:176` | "File name" (new file) | free text path | `suggest` of existing folders of the config tree | `/api/config` files |
| I109 | `layoutpanel.js:54` | repository select | select | right | — |
| I110 | `accent.js:130`, `orgform.js:68` | accent colour | native `<input type=color>` | right | — |

**Count: 110 inputs (I1-I110); about 26 are already right or acceptable as they are.**

#### 2.9 Cross-cutting findings for inputs

**Two-to-five option `<select>`s that should be radios (one click, all options visible):** I4, I6, I15, I20, I21, I31 (twice), I36, I37, I47, I53, I55, I56, I60, I64, I74, I88, I96, I99, `templateform.js:368` (notify When), `launchvalues.js:88`, `webhookfields.js:35` (only if kept to 6), `scheduleform.js:121`.

**Comma-separated text that should be chips (`pickMany` with `free`):** Tags and Skipped tags in the launch form, template defaults, presets and workflow steps (I2, I3, I19, I32, I46); "Variables that may be set at launch" (I24); Cases (I51); Choices of a credential field (I77); System packages (I84); host/group membership (I69-I71); Trusted reverse proxies (I92); Scopes (I95).

**Special syntaxes the person must type, and what would replace or assist them:**

| Syntax | Where | Replace or assist with |
|---|---|---|
| Principal strings `local:pat`, `pam:sam`, `oidc:sam`, `ldap:@ops`, `oidc:@ops`, `team:web`, `local:*`, `everyone` | `principals.js:41` message, `orgform.js:138` (grant Who, no validation until save), `projectform.js:132` (Owner), Settings Access lists (I91), `memberFits` | A two-part add: choose *Who is it* (a person / a group / everyone of a method / a team / an address), then pick or type the name; `pickMany` keeps validating with `fitsPrincipal`. Account names for `local:` from `/api/accounts` or the new candidates route (I89). `people.js:ruleMeaning` already says in words what each means: show that sentence under each chip. |
| Host patterns (`web:&prod`, `db*`, `!staging`, commas) | I1, I18, I40, I46, I67 | `pickMany` of groups and hosts, operator chips (and / not), live match count against saved inventory data, falling back to the selection check for file-based inventories |
| Schedule rule words and cron | I38 | the builder described there (preview exists) |
| Range host names `web[01:20]` | `hostseditor.js:329` | show "adds 20 hosts" before pressing Add them |
| `name = value` lines | I5 | key/value rows with name suggestions |
| `{{ … }}` fill-ins | `attachFill` where attached | attach to I50 and I52 (not attached today) |
| Path forms `op://Vault/Item/field` | I75, I80 | the picker exists; make it the default when connected |

**One field's choice should narrow another's and does not:**
- Template/step/schedule **Limit** does not narrow by the chosen inventories (I1, I18, I40, I46).
- Playbook should narrow **Tags** (I2, I19).
- Inventory source "Inventory" should narrow **Matching** (I67).
- Template **Variables rows** should narrow **allowed variables** (I24).
- Survey question **Options** should narrow its **Default** and each preset's answer (I29, I33).
- Schedule **Target** narrows survey answers ✓ and project ✓ (already works); it should also narrow Limit.
- Builder **Template** narrows launch values ✓ (already works); it should also narrow Limit hosts and variable names (I46, I48).
- Credential **Kind** narrows linkable fields ✓ (works).
- Token **Organization** narrows templates ✓ (works).

**Already right (keep as the model):** I16, I17, I23 (email), I25, I39, I57, I59, I63, I68, I86 (name), I90, I100, I101, `templateform.js:271`, `envtab.js:313`, `inventoryform.js` collections, `tokenpanel.js:100`, `settings.js` radio `choices`, `credentials.js` `pickLink`, the Link… dialog.

---

### 3. Part 3: page flips caused by inputs and displays

Each row says where a person must leave the page today, what in place would look like, and the existing code that does something close. "Server" says whether a new route is needed; blank means none.

| # | Flip today (file:line) | In place | Reuse | Server |
|---|---|---|---|---|
| F1 | **Create a credential while making a template, inventory or workflow step.** The credentials picker only says "This organization has no credentials yet." (`templateform.js:387`, `inventoryform.js:276`); a step's "Token credential" is free text (`builder.js:499`). The credential is made on `credentials.html`, then the form must be reopened. | In `pickMany`, when the typed name matches nothing, show "New credential “web-ssh”…" as the last list entry; it opens the credential form (kind, kept in, description) in a side dialog over the template form and returns the new name as a chip. Same entry in the builder's Token credential (kind preset to token). | `openCredentialForm(container, org, null, view, done)` (`credentialform.js:73`) already runs inside any container and reviews/saves through `openEditor`; `pickMany` already has `free`; `pickLink` (`linkpicker.js`) is a modal dialog precedent; `launch.js` `openAway` shows how a panel is swapped for a form and back. | none (writes config through the existing review) |
| F2 | **See which hosts a limit matches.** Launch only knows after "Run selection check", which reads the inventory and "can take a while" (`launch.html` selection section, `launchcheck.js:91`); the template default limit (`templateform.js:286`), the schedule limit (`scheduleform.js:206`), the workflow step limit (`builder.js:348`) and the inventory filter (`inventoryform.js:236`) show nothing at all. | A line under each limit field: "Matches 14 of 56 hosts: web01, web02, … [show]", computed in the browser from `/api/inventory?slug=` (hosts and groups of the target's inventories) with Ansible pattern rules; "show" opens the same small hosts table as C23. File-based inventories fall back to "Run selection check". | The "Becomes: …" line under a field is already built: `attachFill` (`fillpreview.js:30-32`) puts a `small fill-preview` line under the field with live updates; reuse its holder and 400 ms debounce. `hostChips` (`launchcheck.js:28`). | none for saved inventories (hosts and groups are in `/api/hosts`) |
| F3 | **See a host's groups and variables from a run.** The run page's host buttons, Totals names and result header only link to `host.html` (`summary.js:219`, `result.js:95`, `runs.js:67`). | Clicking "Host page" opens a side panel on the run page: the host's groups and variables per inventory, its latest results, and a link to the full page. | The inventory page's host panel (`inventory.js:110-145`) already renders exactly this (`varsList` from `hosttable.js:31`, group chips, link); extract it into a function that takes a host name and a container. | none (`/api/host?name=` returns inventories, runs, latest, facts) |
| F4 | **Make a team while naming one.** `team:<name>` appears in Owner (`projectform.js:132`), notification recipients (`templateform.js:367`), approvers (`builder.js:506`), grants (`orgform.js:138`) and Settings (`I91`); the team itself exists only in the People edit form. A typed `team:ops` that does not exist is accepted by `fitsPrincipal` and fails silently later. | In `pickPeople`: a typed `team:x` that is not in `people.teams` is shown with "New team “x”…" (members picker, then the org.yml review). Chips for existing teams get a tooltip listing the members (data is already in `principalsOf`'s reply). | `openOrgForm`'s team rows (`orgform.js:116-133`) and `orgYaml` (`orgform.js:35`), `reviewFiles` (`filereview.js`) | none |
| F5 | **Create a project, inventory, group or environment while filling a template or project form.** "make a project first" (`launch.js:105`), "No inventories yet; make one on the Inventory page." (`templateform.js:275`), the Group select says "make one with New group" (`templateform.js:223`), "Runs in … see Environments" (`projectform.js:88`), "Make a template" link in a schedule with no templates (`scheduleform.js:139-140`). | Last entry "New …" in each of the select/picker: group inline (one text box), inventory and project and environment via their existing forms opened in a panel over the current form. | Group: `makeGroup` (`launch.js:381`, posts `api/config/group`) is a ten-line function; `openInventoryForm` (`inventoryform.js`), `openProjectForm` (`projectform.js:61`), `openEnvironmentForm` (`envtab.js:297`). | none |
| F6 | **See a template's schedules, or schedule it.** A template page shows no schedules; they live on `schedules.html` keyed by target. The inventory page already does it right: "Next read … / Schedule reads…" (`inventory.js:367`). | A "Schedules" fact row on Launch listing each schedule that targets this template (name, words, next, paused) with links, and a "Schedule this…" button that opens `openScheduleForm` in the builder panel with kind, project and target preset. | `drawNextRead` (`inventory.js:367`); `openScheduleForm(container, org, null, targets, projects, done, start)` takes a `start` object (`scheduleform.js:68`) | none (`/api/schedules` has `target`, `kind`, `project`) |
| F7 | **Add a collection to the library while editing a project, inventory or environment.** Empty picker text sends to "the Environments page, Collections" (`inventoryform.js:284`, `projectform.js:95`, `envtab.js` "add them on the Collections tab"). | "Add from Galaxy…" under the picker opens the Galaxy search (the box and results of `environments.js:203-216`) in a dialog; Add writes `library.yml` through the same review and returns the name as a chip. | `search`, `resultRow`, `openText`, `libraryYaml` in `environments.js:53,169,203,218` (move to a module) | none (`/api/library/search`) |
| F8 | **Make a template from a playbook.** The Projects page's "Make a template" navigates to `launch.html?make=template…` (`projects.js:253-258`). | Open the template form in the project's own `project-form` panel, pre-filled. | `openTemplateForm(container, org, null, projects, groups, done, {fill})` (`templateform.js:101`) takes `fill` already; Projects has `#project-form` and the `DETAIL` away-list pattern (`projects.js:35`, `172`) | none |
| F9 | **Add an email subscription.** Profile says "Choose more on the Launch page, under Email me." (`profile.html:67`); the choice is one select per template at `launch.js:232`. | Profile's subscriptions table gets an "Add" row: `pickMany`-style search over templates and workflows plus the When radio. | `/api/templates`, `/api/workflows`; the preference write is the same `api/preferences/options` call (`launch.js:239`) | none |
| F10 | **Make the template a workflow step runs.** The step "Template" select (`builder.js:459`) lists existing ones; a missing one means leaving the builder, losing unsaved steps. | "New template…" opens the template form in a dialog over the builder and selects the result. | as F1/F5 | none |
| F11 | **See what uses a credential before deleting or changing it.** Credential detail has no "Used by"; the removal review stops if something uses it (`credentials.js` `openRemoval`), so the person learns by trying. | "Used by" on the credential detail: templates (`credentials[]` of each template) and inventories (`credentials[]`), each a link, plus counts in the C40 table column. | `/api/templates`, `/api/inventories` joined in the browser; Inventory's "Used by" links (`inventory.js:329`) | none |
| F12 | **Decide an approval without opening the workflow run.** The row links to `workflow.html` for context (`approvals.js:44`); "message" is the only context in the row. | An expandable row: What was asked (the workflow's answers and who), the step graph position, and the last step's result, then Approve/Deny with the reason box. | `/api/workflow-run?run=` (`workflow.js` already renders its "What was asked" dl and graph) | none |
| F13 | **See a template's recent runs.** Launch has "its runs" as a link to the Runs page filtered by template (`launch.js:269`). | A "Last 5 runs" mini table (Result, Started, Took, by) under the facts with "All runs" linking to the Runs page. | `/api/runs` filtered by `template_slug`+`project` (the Runs table already reads `#template=` from the address: `runs.js:307`); `statusShape` | none |
| F14 | **Choose the playbook when the project has not been synced.** "sync the project to choose from a list" (`templateform.js:244`), then leave to Projects. | A "Sync project now" button beside the Playbook field, polling `api/projects/sync` status, then the select fills. | `sync` and `SYNC_POLL_MS` in `projects.js:309`, `28` | none |
| F15 | **Connect 1Password while choosing a secret reference.** "Connect 1Password on the Credentials page to choose the vault, item and field from lists." (`credentialform.js:153`). | Show the connect form inline in the same panel. | `openConnectForm(container, org, view, done)` (`onepassword.js:140`) already takes a container | none |
| F16 | **Create the webhook address and secret.** Template form help: "Its address and secret are made on the Launch page once saved" (`webhookfields.js:44`). | After saving, show the Launch page's webhook panel (Address… / Make the address and secret) directly in the save confirmation. | `webhookFact` (`webhookpanel.js:34`) | none |
| F17 | **See a host's latest results from the inventory page.** The host panel shows groups and variables but not results; "Open its page" flips (`inventory.js:124`). | Add "Latest per template" (C54) to the host panel. | `/api/host` | none |
| F18 | **Schedule an inventory read from the inventory page.** "Schedule reads…" navigates to `schedules.html#read:<slug>` (`inventory.js:367-380`). | Same as F6 with `kind: "read"`, `target`, `source` in `start` (the form already supports them: `schedules.js:279-284`). | `openScheduleForm` | none |
| F19 | **Keep a file a run left as a project artifact.** "Files it left" can only be downloaded (`launched.js:84`); to version it you download, then upload on Artifacts (`artifacts.js:121`). | "Keep as artifact version…" next to each file (name, version prefilled with the next one). | `ArtifactStore.save` and `run_files` exist in `artifacts.py` | **NEW ROUTE**: copy a run's file into a project's library (needs `artifact.upload` on the run's project) |
| F20 | **Check a person's account state from a member chip.** `memberChip` links to the `#accounts` tab, a second view of the same page (`people.js:62`). | Row detail in the members table (C66) showing the account row actions (switch off, temporary password) in place. | `accountActions` (`accounts.js:65`) | none |

##### Smaller flips found while reading

- Run page: "Edit and relaunch" and "Run again" navigate to Launch (`launched.js:77`); acceptable because the form is large, but the "What was asked" dl could show the same Edit link inline per value.
- Credentials page hides Known hosts at the bottom of a `<details>` (`credentials.html`), though they belong to host and run failures; link from a run that failed on a host key (not implemented) and from the Host page.
- Projects page shows collections as chips that flip to the Environments Collections tab (`projects.js:209`); it could link to the collection's row (`#collections?name=`) once D8 allows an initial filter.
- Launch Credentials fact is plain text (`launch.js:199`): link to `credentials.html#<name>` as Inventories already are.
- The Runs queue links to Launch for the template (`runs.js:265`): fine.

---

### 4. Rankings

#### 4.1 The ten best list-to-table conversions

Ranked by how much the person must otherwise click into items to compare, then by how little the current list shows of what the server sends.

1. **Schedules left tree → table** (C58, `schedules.js:71`): Name, Project, Kind, Target, When, Next run, Last run and result, State; sort by Next run; filters State/Project/Kind. Nine fields sent, three shown; nothing today answers "what failed last night" or "what is paused".
2. **Workflow runs → table** (C64, `workflow.js:130`): Workflow, Project, State, Started, Took, Started by. It is the only workflow-run list anywhere (capped at 20, name and state only) and the Runs page cannot show these.
3. **Approvals → table** (C65, `approvals.js:44`): Workflow, Step, Message, Project, Started by, Asked, Time left, Approvers, with Approve/Deny and Reason in the row; "For me" toggle.
4. **Run Totals → table** (C12, `summary.js:206`): Host, ok, changed, failed, ignored, skipped, sorted by failed; replaces the single "N hosts" row past 12 hosts that hides which host failed.
5. **Launch templates → table view** (C19, `launchtree.js:54`): Name, Kind, Project, Group, Playbook, Inventories, Credentials, Environment; plus Last run and Schedules once added to `/api/templates`; the tree stays for groups and drag.
6. **Credentials tree → table** (C40, `credentials.js:82`): Name, Type, Kept in, State, Set by, Set on, Used by; the type is only a folder name today.
7. **Inventories tree → table** (C47, `inventory.js:86`): Name, Kind, State, Hosts, Read (stale tint), Sources, Credentials, Used by.
8. **Projects list and Playbooks → tables** (C26, C30, `projects.js:92`, `100`): Name, Owner, Repos, State, Last synced, Environment, Collections, Templates; Playbooks with Plays and **Run by** (flags playbooks no template runs).
9. **People: members chips + teams + access grid → one members table with projects as optional columns, plus a Grants table** (C66-C69, `people.js:62`, `75`, `89`): Who, Kind, Method, Account state, Teams, Organization level, then project levels via `more()`; Grants (Who, Level, On, File:line) which the page never shows today.
10. **Environments list → table** (C32, `envtab.js:76`): Name, State, ansible-core, Collections, Packages, Used by, Last build.

Next in line (also **TABLE**): Runs queue (C8), Files a run left (C13), Known hosts (C45), Host latest per template (C54), Inventory sources (C50) and groups (C51), Galaxy results (C35), Package conflicts (C37), Selected hosts (C23), Signed in now (C72), Subscriptions (C78), Organizations (C73), Config files (C74).

#### 4.2 The ten best field-to-picker conversions

1. **Limit everywhere** (I1, I18, I40, I46, I67): `pickMany` of hosts and groups from the template's inventories (`/api/inventory?slug=` or `/api/hosts`), patterns allowed, with a live match count (F2).
2. **Tags and Skipped tags** (I2, I3, I19, I32, I46): chips fed by the playbook's tags before any inventory check (**NEW ROUTE** for tags; the tri-state chips already exist in `launchcheck.js:38`).
3. **A single-value `searchSelect` component, used first for** the Template select in workflow steps (I44, `builder.js:459`), the schedule target (I35, `scheduleform.js:127`), the playbook (I14, `templateform.js:238`), and the run picker (I102, `app.js:312`).
4. **Workflow step "Token credential"** (I54, `builder.js:499`): free text today; a picker of credentials of kind token from `/api/credentials`.
5. **Per-type controls for survey answers, defaults and preset answers** (I8, I9, I29, I33, I41): choice → single picker, multiple choice → chips, everywhere the options are already in hand (`question.options`).
6. **Group fields** (I7, I42, `launch.html:40`, `builder.js:179`): free-text paths `Deploys / Web` replaced by a picker over `/api/groups` with "make a new group".
7. **Host and group membership in the hosts editor** (I69-I71): comma text → chips of the inventory's groups, with new group creation; plus variable-name suggestions (I72).
8. **Principals: Owner, grants, Settings access lists** (I58, I87, I91): one `pickPeople`-style control for `method:name`, groups and teams with validation and the `ruleMeaning` sentence.
9. **Comma lists to chips** (I24 allowed variables, I51 cases, I77 choices, I84 system packages, I92 trusted proxies, I95 scopes) using `pickMany` `free`.
10. **Schedule rule builder** (I38): frequency, days and times choosers that write the grammar text and keep the existing preview; same row group includes the radio conversions (I36, I37) and the webhook/project branch pickers (I27, I62, NEW ROUTE) as follow-ups.

Cheap bundle beside the ten: about twenty two-to-five option selects become radios (list in 2.9).

#### 4.3 The ten best in-place additions that remove a page flip

1. **New credential… inside the credentials pickers** (F1): templates, inventories, workflow step token.
2. **A "matches N hosts" line under every limit field** (F2), reusing `attachFill`'s preview holder.
3. **Template's schedules and "Schedule this…" on Launch** (F6), copying the inventory page's Next read / Schedule reads pattern; also for inventory (F18).
4. **Host panel on the run page** (F3), extracted from `inventory.js:110`.
5. **New group / inventory / project / environment inside the template and project forms** (F5).
6. **Add from Galaxy inside project, inventory and environment forms** (F7).
7. **Make a template from a playbook inside Projects** (F8) using the `fill` option that already exists.
8. **Add an email subscription in Profile** (F9).
9. **Approval rows that expand to show what the workflow was asked** (F12) so approving does not need the workflow page.
10. **"Used by" on the credential detail and a Last 5 runs table on Launch** (F11, F13): both are client joins over routes the pages already know.

Follow-ups that need a small server addition: playbook tags (I2), repository branches (I27, I62), accounts and groups an organization administrator may add (I89), `/etc/pam.d` names (I93), copying a run's file to artifacts (F19), last run and last result on `/api/templates` and `/api/hosts`, counts on `/api/orgs`.
