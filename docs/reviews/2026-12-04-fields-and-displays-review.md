# Fields and displays review (2026-12-04)

Every input field and every data display in Antsible's web interface, judged for whether it is the
best way to take or show that kind of data. Read-only review of `antsible/web/` (plain ES modules)
as of the checkout on 2026-12-04, after the layout commits that landed during the review; every
file:line below was re-checked against that state. Judged against `GUI standards.md` sections 7 to
11 and 13 (cited as §7 to §13). It builds on `2026-12-04-ux-ui-audit.md`; findings there are
referred to as "audit N" and are not repeated: audit 4 (vocabulary), 5 (forms show everything, radio
buttons for two or three choices, hide fields that do not apply), 8 (file words), 17 (totals columns
unexplained, recap cut), 16 (schedule examples).

Not run in a browser: every claim is from the source. Where a claim depends on what the server
sends (a list a picker could use) it says so.

## How to read it

Catalogue rows say what the control is now and give a verdict. **Fine** means no change worth making.
"Server offers" says whether the values are already in a response the page has (so a picker costs no
new route) or would need a new one. Rows are numbered I1.. (inputs) and D1.. (displays) so the
ranked lists at the end can point at them.

What the code already does well, so it is not "fixed" by accident: `survey.js` picks a control from
the question's type (number with min/max, password with `new-password`, list as textarea, filter box
over twelve options); `pickmany.js` is a proper accessible combobox with chips; `forms.js` marks
required fields with `aria-required` and a group name; the schedule form previews the next run
times from the server; the template form offers the project's playbooks and inventory files; the
credential form offers 1Password vault, item and field once connected; `settings.js` uses `type=number`
with min and max and radio buttons for its choices; the confirm dialog's type-the-name box is right.

---

# Part 1: inputs

## 1.1 Findings that repeat (read these first)

**R1. Numbers are text boxes with `inputMode="numeric"` and a unit in the label, nothing else.**
`projectform.js:117,120`, `templateform.js:297,300`, `inventoryform.js:171`, `instanceform.js:66`
(three fields), `tokenpanel.js:91`, `builder.js:509`, `surveyeditor.js:99,100`. None has
`type=number`, `min`, `max`, `step`, a unit beside the box, or an error at the field. Typed junk is
dropped silently: `whole()` in `projectform.js:115` turns "7d" into "not set", `forks` in
`templateform.js:299` turns "0" into 5 (`parseInt || 5`), `timeLimit` at `:302` turns "0" into
"none". Placeholders say "The instance's", "5", "90", "None" and read as values (§10 "placeholder
is an example, never the label"; "state formats up front"; §11 "every number has a unit").
`settings.js:74` already does it right (`type=number`, `min`, `max`), so the pattern exists in the
tree and is not shared.

**R2. Two or three choices are selects, not radio buttons (§10, audit 5).** Sixteen places; listed
in 1.2. A select hides the other choices behind a click; these lists are short and the choice
usually changes what the rest of the form shows.

**R3. Lists typed as comma-separated text.** Tags, skipped tags, allowed variables, a host's groups,
a group's children, credential-type choices, switch cases, system packages: `templateform.js:288,290,372`,
`hostseditor.js:215,245`, `credentialtypeform.js:103`, `builder.js:468`, `envtab.js:337`, and the
launch form's `launchvalues.js:117`. `pickmany.js` with `free` already does chips with Enter or comma
(used for principals and credentials); these should use it. The two datalist uses make it worse: a
`<datalist>` on a comma-separated box (`hostseditor.js:216`, `:246`) completes only the whole value,
so the suggestion never appears after the first comma.

**R4. Principals are typed where the server already lists them.** `projectform.js:113` (Owner) and
`orgform.js:138` (grant "Who") are single text boxes. `principals.js` (`principalsOf`) already fetches
the people, teams and `everyone` for the email pickers, and `orgform.js` already feeds a datalist
with them. Typing `local:pat` is recall, not recognition (§7). Server settings' "Who may sign in
and view" and "Administrators" are textareas of one principal per line (`settings.js:68`), with no
per-line validation.

**R5. Typed controls lost when a value moves to another editor.** The Launch survey picks the right
control for each question type (`survey.js:104`). Every other place that sets the same answers
falls back to a text box: the preset editor (`preseteditor.js:121`), the schedule form
(`scheduleform.js:221`), the workflow step (`builder.js:395`, where expressions are allowed so text is
defensible), and the survey editor's own Default (`surveyeditor.js:114`) which is free text even for a
choice (should be a select of its options), a number (should be a number box) and a multiple choice.

**R6. Four editors for "name = value" variables, each different.** Template defaults: a row editor
with a free-text value read as JSON/number/bool (`templateform.js:351`, `readValue` at `:44`); host and
group variables: the same idea with another component (`hostseditor.js:106`); workflow step: a third
copy (`builder.js:375`); launch form: a `name = value` textarea (`launchvalues.js:22,95`). A string "5"
cannot be written, a JSON list is a single-line box, duplicate names are silently merged by
`Object.fromEntries`. §8 consistency; §7 Tesler.

**R7. Fields shown disabled or hidden by a note instead of removed.** Branch for a folder repository
(`projectform.js:167`, audit 5), webhook Branch while no provider is chosen (`webhookfields.js:42`).

**R8. No Enter to submit, and validation is one note at the bottom.** The `*form.js` screens build
their fields in `div`s, not a `<form>`, so Enter in a text box does nothing and phones show no
"Next"/"Done" key (`enterkeyhint`). A refused form shows one `p.failed` at the bottom and `pointAt`
focuses the first bad field (`forms.js:116`, `:130`); individual fields do not say what is wrong
beside themselves (§10 "message at each field"; §9 "beside the cause"). The pieces for it exist
(`aria-invalid`, `.field-problem`); they are used only after a Review click.

**R9. Typing aids missing on identifiers and addresses.** `input()` sets `spellcheck=false` only.
No `autocapitalize="none"` (except `folderName`), `autocomplete="off"`, `inputmode="url"` or
`type="url"`/`email`/`search` outside the account email boxes. On a phone the first letter of a
username, a host pattern, a branch or a variable name is capitalised, and a browser may offer
the user's own name or address for a "Name" box.

**R10. Placeholders that behave as values.** `hostseditor.js:367` uses the placeholder "constructed"
as the file's name when the box is left empty (so what looks like an example is applied). `login.html`
admin "Username" placeholder `admin`. `tokenpanel.js:91` prefilled `90` with placeholder `90`.

## 1.2 Catalogue

Columns: **#**, **where**, **label** (as written), **data**, **control now**, **placeholder / help /
validation**, **server offers values**, **verdict**. "Req" = required mark. Pickers named below are
`pickMany` unless stated.

### Project (`projectform.js`)

| # | Where | Label | Data | Control now | Placeholder / help / validation | Server offers | Verdict |
|---|---|---|---|---|---|---|---|
| I1 | :109 | Name | free text | text | "Website"; Req | n/a | Fine |
| I2 | :126 | Folder name (new only) | slug | text, `folderName` lowercases as typed, follows Name | "website"; help; regex checked on Review | n/a | Fine as a control; derivable from Name, so hide under More (audit 4, 8) |
| I3 | :111 | Description | free text | text | "What it holds, in a sentence" | n/a | Fine |
| I4 | :113 | Owner | principal (`team:web-ops`, `local:pat`) | text | help names the grammar; no validation | yes: `principalsOf` (people, teams) | Single-principal picker (R4); §7 recognition |
| I5 | :117 | Keep runs for (days) | number, days, 0 = forever, empty = instance's | text, numeric inputmode | placeholder "The instance's" (reads as a value); help says empty and 0 mean different things | instance value is in the orgs reply (`instanceform.js:42` reads it) | Number-with-unit (R1); show the actual inherited value ("30 days, from the instance") |
| I6 | :120 | Keep at most (runs) | number, runs, 0 = no limit | text, numeric | as I5 | as I5 | as I5 |
| I7 | :82 | Runs in | one-of-few environments | select | help | yes | Fine (select is right: an open-ended list); but it sits above Repositories, the thing that matters (audit 5) |
| I8 | :141 | Name (repository) | slug | text, disabled when one repository | title says "calls it main" | n/a | Fine; hide rather than disable (R7) |
| I9 | :145 | Kind | one-of-two (Git address / Folder on the server) | select | none | n/a | Radio buttons (R2, §10) |
| I10 | :160 | Address / Folder | URL or server path | text | placeholders `https://git.example.com/web/site.git`, `/srv/playbooks/website`; help "Starts with /" or "https://, ssh:// or git@"; Req; no inline check | paths: no listing route; URLs: none | Keep text, add `autocapitalize=none`, `inputmode=url`, `autocomplete=off` (R9); validate at the field; for a folder, suggest directories under the server's configured roots (new route) |
| I11 | :166 | Branch | branch name | text, disabled for a folder | "Its default branch" placeholder | no route; `git ls-remote` after a sync could list them | Hide for a folder (R7); datalist of branches once synced |
| I12 | :102 | Add a collection (pickMany) | many-of-many | chips | "Search the library's collections" | yes | Fine |

### Template (`templateform.js`, wizard)

| # | Where | Label | Data | Control now | Placeholder / help / validation | Server offers | Verdict |
|---|---|---|---|---|---|---|---|
| I13 | :200 | Name | free text | text | "Deploy web"; Req | n/a | Fine |
| I14 | :202 | Description | free text | text | sentence | n/a | Fine |
| I15 | :207 | Project (new) | one-of-many | select | Req | yes | Fine |
| I16 | :216 | File name (new) | slug | text, follows Name | Req; help | n/a | Fine; derivable (audit 4, 8) |
| I17 | :220 | Group | one-of-many existing folders | select, "No group" first | help "make one with New group" | yes (`groups`) | Fine (and better than the Builder's I180) |
| I18 | :229 | Repository | one-of-few | select, only when several | none | yes | Fine |
| I19 | :238 / :241 | Playbook | path in repository | select of found playbooks, else text | Req; help differs by case | yes (`project.playbooks`) | Fine; best field in the app |
| I20 | :246 | Hosts from | one-of-two | select | Req | n/a | Radio buttons (R2) |
| I21 | :262 | Inventory file | repository or server path | text + datalist of found files | Req; help | yes (`inventory_files`) | Fine |
| I22 | :271 | Add an inventory | many-of-many | chips | search | yes | Fine |
| I23 | :286 | Limit | host pattern (`web:&prod`, `{{ survey.x }}`) | text | placeholder "Every host"; help lists `{{ }}` names; `attachFill` preview | yes: hosts and groups of the chosen inventories | Free-chip picker offering hosts and groups, patterns still allowed (R4 idea); help at launch says "separated by commas" (`launchvalues.js:16`) but this form's help does not: say one thing |
| I24 | :288 | Tags | list of tags | text, comma/space split | "All tasks"; help "Separated by commas" | yes after a selection check (`launchcheck.js` returns tags) | Chips, offering the playbook's tags (R3) |
| I25 | :290 | Skipped tags | list of tags | text | "None" | as I24 | as I24 |
| I26 | :297 | Forks | number, hosts at once | text, numeric | placeholder "5"; help "Hosts worked on at once"; 0 silently becomes 5 | n/a | Number-with-unit (R1) |
| I27 | :293 | Strategy | one-of-three | select with 60-character options | help | n/a | Radio buttons with the explanation under each (R2) |
| I28 | :300 | Time limit (minutes) | number, minutes | text, numeric | "None"; 0 silently becomes none | n/a | Number-with-unit (R1) |
| I29 | :303 | Verbosity | one-of-five | select "Normal, -v ... -vvvv" | none | n/a | Fine as a select; but the same field is `0..4` on Launch (`launchvalues.js:88`) and "Detail" in the run's facts: pick one wording |
| I30 | :331,340 | Add to survey toggles | boolean | toggle buttons with `aria-pressed` | title says what it does | n/a | Fine |
| I31 | :340-342 | Check mode, Diff, Become | boolean | checkbox + help | help | n/a | Fine |
| I32 | :351-358 | Variable / Value rows | key/value map | two text boxes per row | placeholders `http_port`, `8080`; help "true, false, numbers and JSON are read as such" | n/a | One shared variables editor (R6) |
| I33 | :367 | Email (notify) | many principals/addresses | `pickPeople` chips | help | yes | Fine |
| I34 | :368 | When | one-of-three | select | none | n/a | Radio buttons (R2) |
| I35 | :372 | Variables that may be set at launch | list of names | text, commas | "Any variable"; shown only when ticked | yes: the names in the rows above | Chips offering the variable rows (R3) |
| I36 | `webhookfields.js:35` | Launched by | one-of-six, first is "No: not launched by webhook" | select | help | n/a | A checkbox "Launch by webhook" that reveals the provider select; a "No" inside a list of providers is a boolean in disguise |
| I37 | `webhookfields.js:36` | Only for the branch | branch name or `*` | text, disabled without provider | "Any branch"; help | as I11 | Hide when no provider (R7); branches datalist |
| I38 | :384 | Add a credential | many-of-many | chips | search | yes | Fine |
| I39 | `surveyeditor.js:70` | Variable | identifier | text | "variable_name"; Req; checked on save only | n/a | Validate at the field (R8) |
| I40 | :72 | Question | free text | text | "What the person is asked" | n/a | Fine |
| I41 | :74 | Type | one-of-eight | select | none | n/a | Fine (eight) |
| I42 | :78 | Help | free text | text | hint | n/a | Fine |
| I43 | :88 | Options | list, one per line | textarea 3 rows | help "One per line"; Req | n/a | Fine; note credential types ask the same question with commas (I63): use one-per-line there too |
| I44 | :99,100 | Smallest / Largest | number | text, `inputmode=decimal` | placeholder "None"; no unit | n/a | `type=number step=any`, and say what it counts (characters, items, value) as `survey.js:39` does for the answer |
| I45 | :108 | Must match | regular expression | text | "Any text"; help "A regular expression" | n/a | Add a "Try it" sample box showing whether the sample matches; bad regex reported at the field |
| I46 | :114 | Default | typed value | text for every type | "Nothing"; comma split for lists | options are in the card | Typed control per question type (R5): select, checkboxes, number |
| I47 | :124 | Required | boolean | checkbox | none | n/a | Fine |
| I48 | `preseteditor.js:67` | Label | free text | text | "Nightly, EU hosts"; Req | n/a | Fine |
| I49 | :68 | Name | slug | text, follows Label | Req | n/a | Derivable; hide (audit 4) |
| I50 | :85 | Check mode / Diff (per preset) | tri-state (template's / on / off) | select, three options | "The template's" | n/a | Radio buttons (R2) |
| I51 | :97 | Verbosity (per preset) | tri-state + 5 | select | none | n/a | Fine |
| I52 | :109 | Limit / Tags / Skipped tags (per preset) | as I23/I24 | text | "The template's" | as I23 | as I23, I24 |
| I53 | :121 | Each survey answer | typed | text for every type; the options are printed in the help | "Its default" | options known | Reuse `survey.js` fields (R5) |

### Inventory (`inventoryform.js`, `hostseditor.js`)

| # | Where | Label | Data | Control now | Placeholder / help / validation | Server offers | Verdict |
|---|---|---|---|---|---|---|---|
| I54 | inv:167 | Name | free text | text | "Datacenter"; Req | n/a | Fine |
| I55 | inv:169 | Description | free text | text | sentence | n/a | Fine |
| I56 | inv:171 | Cache timeout (minutes) | three states: only when read / before every run (0) / older than N | text, numeric | placeholder "Only when asked"; 0 and empty both meaningful, explained in a 150-character help | n/a | Three radio buttons ("Only when I read them", "Before every run", "When older than [N] minutes") with a number box on the third (R1, R2) |
| I57 | inv:180 | Folder name (new) | slug | text | Req | n/a | Derivable (audit 4, 8) |
| I58 | inv:190 | Name (source) | free text | text | "Hosts" | n/a | Fine |
| I59 | inv:192 | Hosts come from | one-of-three | select | none | n/a | Radio buttons (R2) |
| I60 | inv:201 | Folder or file | path inside the inventory's folder | text | "hosts"; long help; Req; checked on save | files in the folder via `api/inventory/files` | Datalist of existing files and folders; keep text |
| I61 | inv:206,212 | Project / Repository | one-of-many | select | Req | yes | Fine |
| I62 | inv:216 | File | repository path | text + datalist | help | yes | Fine |
| I63 | inv:234 | Inventory (source) | one-of-many | select, "No other inventories" | Req | yes | Fine |
| I64 | inv:236 | Matching | host pattern | text | "All of them"; help `web:&prod, db*, !staging` | yes: hosts and groups of that inventory | As I23 |
| I65 | inv:273,281 | credentials, collections | many-of-many | chips | search | yes | Fine |
| I66 | host:212 | Host name | hostname | text per row | "web01"; `aria-label` | n/a | Fine |
| I67 | host:215 | Groups of (host) | list of group names | text, comma, datalist of groups | "web, prod" | yes (the groups on the page) | Chips (R3); the datalist cannot work after a comma |
| I68 | host:237 | Group name | identifier | text | "web" | n/a | Fine |
| I69 | host:245 | Groups inside it | list of group names | text, comma, datalist | "Groups inside it" | yes | Chips (R3) |
| I70 | host:329 | Add several (hosts) | list of names, ranges `web[01:20]` | textarea | placeholder shows the range form | n/a | Fine; show a count/preview ("20 hosts") before Add them |
| I71 | host:332 | Groups for all of them | list of groups | text, comma, datalist | placeholder | yes | Chips |
| I72 | host:106,108 | Variable name / Value | key/value | text pairs with aria-labels | `http_port`, `8080` | n/a | R6 |
| I73 | host:358 | Source file name | slug | text; empty uses the placeholder "constructed" | `aria-label` | n/a | Prefill instead of relying on the placeholder (R10) |

### Schedule (`scheduleform.js`)

| # | Where | Label | Data | Control now | Placeholder / help / validation | Server offers | Verdict |
|---|---|---|---|---|---|---|---|
| I74 | :98 | Name / Description | text | text | examples | n/a | Fine |
| I75 | :103 | Project | one-of-many | select | Req | yes | Fine |
| I76 | :105,110 | File name | slug | text | Req | n/a | Derivable (audit 4, 8) |
| I77 | :121 | Runs | one-of-three (template, workflow, inventory read) | select | none | n/a | Radio buttons (R2) |
| I78 | :127 | Template / Workflow / Inventory | one-of-many | select | Req | yes | Fine |
| I79 | :132 | Sources | one-of-many or all | select | help | yes | Fine |
| I80 | :134 | If the last run is still going | one-of-three | select | none | n/a | Radio buttons (R2) |
| I81 | :177 | Written | one-of-two (In words / Cron) | select | none | n/a | Radio buttons (R2) |
| I82 | :183 | Rule | date/time rule (`day at 02:00`, `weekday at 02:00`, `15 minutes`) or cron | text with a 400 ms server preview of next times | help lists six example phrases (audit 16 on their order); Req | preview yes | Preview is good. Add a builder for the common shapes: how often (every N minutes / hourly / daily / on days) with day checkboxes and `<input type=time>`, writing the phrase; keep the text box for the rest (§7 Tesler, recognition over recall). Cron mode needs a field hint per box or a 5-field assist |
| I83 | :185 | Timezone | IANA zone | text + datalist of ~420 zones | "UTC"; no validation until the preview errors | browser `Intl.supportedValuesOf` | Select/combobox defaulting to "Europe/Berlin (your time)" plus UTC; an invalid zone cannot be typed; show the zone name next to the preview times (`:166` prints no zone) |
| I84 | :191 | Paused | boolean | checkbox | "Kept, but does not run" | n/a | Fine |
| I85 | :206 | Limit | host pattern | text | "Every host" | yes | as I23 |
| I86 | :221 | Survey answers | typed | text, except choice with options | question help | options known | R5; multiple choice, whole number, decimal all become free text |

### Credential, type, kept-in (`credentialform.js`, `credentialtypeform.js`, `credentials.js`, `onepassword.js`)

| # | Where | Label | Data | Control now | Placeholder / help / validation | Server offers | Verdict |
|---|---|---|---|---|---|---|---|
| I87 | cred:103 | Name (new) | identifier with capitals and dots | text | "web-ssh"; Req; help "Letters, digits, dots and dashes" | n/a | Fine; note it is the one name field that allows capitals and dots, unlike every folder name (audit 4) |
| I88 | cred:107 | Kind | one-of-many | select, custom types shown as "Name (slug)" | none | yes | Fine |
| I89 | cred:114 | Description | free text | text | sentence | n/a | Fine |
| I90 | cred:128 | Kept in | one-of-four, changes the rest of the form | select | long help per option | n/a | Radio buttons with a line under each: it is the form's main decision (§10, audit 6) |
| I91 | cred:129 | A file on the server / An environment variable / 1Password | server path, variable name, `op://` reference | text, changes label with the choice | placeholders `/etc/antsible/secret`, `WEB_TOKEN`, `op://Vault/Item/field`; Req; only "starts with /" and "capital letters, digits and _" in help | 1Password: yes (vault, item, field pickers, I93) | Validate path and variable name at the field; the pickers in I93 are right |
| I92 | cred:163 | Fields from other credentials (3 selects per row: "Comes from", "Its field") | link | select pair per field | headers; "Its own value" default | yes | Fine as controls; show only when another credential exists (audit 5) |
| I93 | op:225 | Vault / Item / Field | one-of-many, dependent | three selects | "Choose the vault" | yes | Fine for short lists; use a searchable list when a vault has dozens of items |
| I94 | op:144 | Service account token | secret | `type=password`, `autocomplete=off`, Req | "ops_…"; help "Starts with ops_" | n/a | Fine: `off` is right for a pasted token |
| I95 | `credentials.js:99` | A secret field (select form) | one-of-few | select with "Choose…" / "None" | help | n/a | Radio when 2 or 3 choices (R2) |
| I96 | :107 | A multiline secret (SSH key) | multi-line secret | plain textarea, 8 rows, visible while typed | help from the type | n/a | Offer "Choose a key file" (`<input type=file>`, read in the page, never uploaded as a file), and a stored-and-masked state; a pasted private key sits readable on screen |
| I97 | :110 | A secret field | secret | `type=password`, `autocomplete=new-password`, `spellcheck=false`, `required` from type; Generate button reveals the value | placeholder shows the type's default | n/a | Fine. Add `autocapitalize=none`; Generate toggling to text is the right idea |
| I98 | :179 | Field to add (select + Add a field) | one-of-many | select + button | `aria-label` | yes | Fine |
| I99 | ct:97 | Field | identifier | text | "token"; Req; regex checked on Review | n/a | Field-level check (R8) |
| I100 | ct:99,101 | Label, Help | text | text | placeholders | n/a | Fine |
| I101 | ct:103 | Choices | list | text, commas | "Any value" | n/a | One per line like the survey (I43), or chips (R3) |
| I102 | ct:105 | Default | text or one of the choices | text | "None" | choices known | Select of the choices when there are any (R5) |
| I103 | ct:108 | Secret, Required, Multiline | booleans | three checkboxes | none | n/a | Fine |
| I104 | ct:130-138 | Files / Environment variables / Extra variables (name + value) | key/value with `{{ fields.x }}` templates | text and mono textarea | placeholders show the syntax | field names known | Offer the type's own field names as insert chips (as `attachFill` does for `{{ }}` elsewhere) |

### People, organizations, instance, settings

| # | Where | Label | Data | Control now | Placeholder / help / validation | Server offers | Verdict |
|---|---|---|---|---|---|---|---|
| I105 | `orgform.js:63,65` | Name, Description | text | text | examples | n/a | Fine |
| I106 | :68 | Accent | colour or "none" | `type=color` + tick "None: the color scheme's own" | help | n/a | Fine; "None" as one of two radios would be clearer than a tick that unticks when the picker moves |
| I107 | :99 | Members | many principals | chips, local accounts offered (administrators only), free `ldap:@ops` typing validated by `memberFits` | long help line of examples | yes (accounts for admins) | Fine; best principal field in the app |
| I108 | :119 | Team | slug | text | "web-ops"; Req | n/a | Fine |
| I109 | :121 | Members (team) | many principals | chips | help | yes | Fine |
| I110 | :138 | Who (grant) | one principal | text + datalist | placeholder lists four forms; Req; no validation | yes (`principals`, already fed) | Single-principal picker, grouped People / Teams / Everyone (R4) |
| I111 | :140 | Can | one-of-five levels | select | help "Each level includes those before" | n/a | Fine; show each level's one-line meaning in the option text as the token form does for two of five (`tokenpanel.js:23`) |
| I112 | :144 | On | many scopes (`all`, `project:Name`, `credential:x`) | chips, free text validated by pattern | placeholder; Req | yes (`targets`) | Fine |
| I113 | `orgsform.js:92,94,97` | Name, Folder name, Description (new organization) | text, slug, text | text | Req on two | n/a | Fine; folder name derivable |
| I114 | `instanceform.js:53` | Instance name | free text | text | "Antsible" | n/a | Fine |
| I115 | :55 | Default organization | one-of-many | select, "None" first | help | yes | Fine |
| I116 | :73,75,77 | Keep runs for (days), Keep at most (runs per project), Keep the activity log for (days) | numbers; 0 and empty both "forever" | text, numeric | placeholders "Forever", "No limit"; the "at least 30" rule only in help text | rule is the server's | Number-with-unit with a visible minimum; one way to say "forever" (R1) |
| I117 | `settings.js:70` | Bool settings ("Enabled", "Use StartTLS", "Require sign-in"...) | boolean | checkbox | help | n/a | Fine |
| I118 | :74 | Integer settings (Port, Sign-in lasts (hours), Refresh during a run (ms)) | number with unit in label | `type=number`, `min`, `max` | help with "Default: n" | limits in schema | Fine. Could show the unit after the box instead of in the label |
| I119 | :46 | Choice settings ("First view", "Encryption") | one-of-few | radio group, option text is the raw value (`log`, `latest`, `starttls`) | help | schema | Control is right; show words, not stored values ("Log", "Latest output"; "STARTTLS") |
| I120 | :82 | Text settings: Public address, Server (LDAP), Issuer | URL | text | help | n/a | `type=url`, `autocapitalize=none`, `spellcheck=false` (R9) |
| I121 | :82 | Certificate file, Key file, CA file (x2), PAM service | server path / file name | text | "PEM file on the server" | no route | Keep text; existence check at the field ("Test saved connection" already exists for some) |
| I122 | :82 | SMTP Server, Username, From address | host, text, `Name <addr>` | text | examples in help | n/a | `autocomplete=off`, no capitals; Port and Encryption could preset each other (587/STARTTLS, 465/TLS) |
| I123 | :82 | Search account DN, User base DN, User filter, attributes, Scopes (`openid profile email`), claims | DN, LDAP filter, attribute names, space-separated list | text | help for a few | n/a | Scopes as chips; the Active Directory helper (`:157`) is the right way to avoid typing DNs |
| I124 | :78 | Passwords and secrets (Search account password, SMTP Password, Client secret) | secret | `type=password`, `autocomplete=new-password`, placeholder "Stored. Leave empty to keep it." | placeholder is the only sign it is stored | n/a | Fine; the state "Stored" should also be a help line, since placeholders disappear on typing |
| I125 | :68 | Who may sign in and view, Administrators, Trusted reverse proxies | list of principals / IPs | textarea, one per line | help `RULE_HELP` | principals yes | Chips with per-item validation (R4) |
| I126 | :157 | Domain, Domain controller, Search account (AD helper) | host, host, text | text, placeholder "For example ..." | label present | n/a | Fine |
| I127 | `accounts.js:237` | Send a test to | email | `type=email`, `aria-label` | "you@example.com" | n/a | Fine |

### Accounts, profile, sign-in

| # | Where | Label | Data | Control now | Placeholder / help / validation | Server offers | Verdict |
|---|---|---|---|---|---|---|---|
| I128 | `accounts.js:136` | Username | slug | text, disabled when editing | "sam"; help; Req | n/a | Add `autocapitalize=none` (R9) |
| I129 | :138 | Name | text | text | "Sam Levine" | n/a | Fine |
| I130 | :139 | Email | email | `type=email` | help | n/a | Fine |
| I131 | :140 | Password / New password | secret | `type=password`, `autocomplete=new-password` | "Leave empty to keep it"; help "At least 15 characters" | n/a | Fine |
| I132 | :145-159 | Administrator, Must choose their own, Switched off | booleans | checkboxes | help | n/a | Fine |
| I133 | `login.html:26` | Account type | one-of-few | select, hidden when one | none | yes | Radio buttons when 2 or 3 (R2) |
| I134 | :27 | Username | slug | text, `autocomplete=username`, Req | none | n/a | Add `autocapitalize=none`, `spellcheck=false`, `autofocus` (R9) |
| I135 | :28 | Password | secret | `type=password`, `current-password`, Req | none | n/a | Fine; no show-password toggle (optional) |
| I136 | :36 | Username (forgot) | slug | text, `username` | none | n/a | as I134 |
| I137 | :46-49 | Current / New password / again | secrets | `type=password`, correct autocomplete, `minlength=15` | help "At least 15 characters. A few ordinary words..." | n/a | Fine; `minlength` message is the browser's, not the page's (R8) |
| I138 | :55,57 | Admin Username, Name | slug, text | text, `autocomplete=username` / `name`, Req on first | placeholder `admin`, help | n/a | Placeholder reads as a value (R10); `autocapitalize=none` |
| I139 | :72 | Setup code | one-time code read from the server log | `type=password`, `autocomplete=off` | none | n/a | `type=text`, `autocapitalize=none`, `spellcheck=false`, `inputmode=text`: a code copied from a log is verified by eye, and a masked box makes a typo unfindable (§13 "no memory test", §10 paste allowed) |
| I140 | `profile.html:36-41` | Current / New password / again | secrets | as I137 | as I137 | n/a | Fine |
| I141 | `profile.html:73,75` | Vim keys, line-by-line change | booleans | checkboxes | text | n/a | Fine |
| I142 | `accent.js:130` | Accent per organization | colour | `type=color` | none | n/a | Fine |
| I143 | `tokenpanel.js:85` | Name (token) | free text | text | "deploy bot"; Req | n/a | Fine |
| I144 | :86 | Organization | one-of-many | select | none | yes | Hide when one organization |
| I145 | :88 | Level | one-of-five | select, two options carry text, three do not | help "At most your own there" | n/a | Give every level its meaning (R2 not needed: five options) |
| I146 | :91 | Expires in (days) | number, days | text, numeric, prefilled `90` and placeholder `90` | help "1 to N"; Req | `max_days` known | Number-with-unit with `min=1 max=N`; show the resulting date ("expires 4 Mar 2027") (R1, R10) |
| I147 | :99 | Only these templates | many-of-many | chips | "Every template (or search to name some)" | yes | Fine |

### Launch, runs, run page, tables, search

| # | Where | Label | Data | Control now | Placeholder / help / validation | Server offers | Verdict |
|---|---|---|---|---|---|---|---|
| I148 | `survey.js:104` | Survey questions | typed | control by type (number min/max/step, password `new-password`, textarea for list and long text, select, checkbox list, filter over 12+ options) | help built from type, required, min/max with units | yes | Fine. Choice questions with 2 or 3 options should be radio (R2); text inputs lack `autocapitalize` |
| I149 | `launchvalues.js:116` | Limit | host pattern | text | help "Hosts or groups, separated by commas" | yes (selection check returns hosts) | as I23: offer the hosts the check found |
| I150 | :116 | Only tags / Skip tags | tag lists | text, commas, plus tag chips from the selection check (`launchcheck.js:36`) | help | yes | Chips are there but the text boxes stay as the control; make the chip row the editor |
| I151 | :83 | Check run / Show changes | booleans | checkbox | help | n/a | Fine |
| I152 | :88 | Detail | one-of-five | select `0..4` | help "0 is normal, 4 is everything" | n/a | Option text "0 Normal", "1 -v ... 4 -vvvv" (I29) |
| I153 | :95 | Variables | key/value | textarea `name = value` | secret-name warning | n/a | R6 |
| I154 | `launch.js:232` | Email me | one-of-four | select, "No" first | title | n/a | Fine; label should say about what ("about runs of this template") |
| I155 | `launch.html:38-40` | New group: Project / Group name | one-of-many; path with " / " | select + text | "Deploys / Web" | yes (existing groups) | Parent-group select plus a name, as the template form's Group does; typing `A / B` invents nesting |
| I156 | `launch.html:22` | Search templates and workflows | search | `type=search`, placeholder, `aria-label` | none | n/a | Fine |
| I157 | `runs.js` (datatable) | Find runs..., toggles Result, selects Project/Template | search + filters | `type=search` with regex toggle, buttons `aria-pressed`, selects with "Every project" | hint in `title` only (`datatable.js:117`) | yes | Fine; the regex/wildcard hint should be visible help, not only a title (§7); no Clear filters; state in the URL only for runs |
| I158 | `datatable.js:152` | Variable, or name=value (hosts) | key[=value] | text filter | placeholder is the label | n/a | Fine |
| I159 | `datatable.js:128,193` | Hide expired, Columns… checkboxes | booleans | tick, popover with ticks | none | n/a | Fine |
| I160 | `run.html:30` | Run (picker) | one-of-many runs | select of every run, "playbook · date · outcome" | `aria-label` | yes | A select of hundreds of runs; use a searchable list or the Runs page, with the raw outcome word shown as the user's words |
| I161 | `run.html:87` | Search output | text | `type=search`, placeholder, `aria-label` | none | n/a | Fine; hit count is shown (`#hits`) |
| I162 | `run.html:88` | Hosts (filter) | host pattern | `type=search` | placeholder "Hosts" | yes (the run's hosts) | Fine; offer the run's hosts |
| I163 | `run.html:58` | Follow the workflow from step to step | boolean | checkbox | none | n/a | Fine |
| I164 | `palette.js:119` | Go to | search over pages, templates, hosts, runs | combobox with `aria-label`, listbox | placeholder | yes | Fine |
| I165 | `linkpicker.js:24` | Search credentials and fields | search | `type=search`, `aria-label` | placeholder | yes | Fine |
| I166 | `approvals.js:45` | Why (reason) | free text, optional | text | "Why (optional; kept in the activity log)": the placeholder is the only label, no `aria-label` | n/a | Visible label (§10) |
| I167 | `confirm.js:30` | Type the name to confirm | exact name | text, `autocomplete=off`, label, Enter confirms when it matches | none | n/a | Fine |

### Artifacts, environments, workflow builder, history

| # | Where | Label | Data | Control now | Placeholder / help / validation | Server offers | Verdict |
|---|---|---|---|---|---|---|---|
| I168 | `artifacts.html:34` | Name | identifier | text + datalist of existing names, `required` | "installer"; help "Letters, digits, dots, dashes and _"; no `pattern` | yes (existing names) | Add `pattern` and `autocapitalize=none` so the browser says it at the field |
| I169 | :35 | Version | free text | text, `required` | "1.2.0"; help "kept once and never replaced" | existing versions known | Fine; `autocapitalize=none`; say if the version already exists, at the field |
| I170 | :36 | File | file | `type=file`, `required` | help "Up to 1 GiB" | n/a | Fine; check the size against 1 GiB before sending |
| I171 | :37 | Note | free text | text | "What changed", empty help line | n/a | Fine |
| I172 | `envtab.js:303,306,308` | File name, Name, Description | slug, text, text | text | Req | n/a | Fine; File name derivable |
| I173 | :309 | Ansible | one-of-few releases | select | none | yes | Fine |
| I174 | :312 | Starts from | image reference | text | "docker.io/library/python:3.12-slim"; help | other environments' bases | Datalist of bases in use |
| I175 | :320 | Package | PyPI name | text per row | "boto3" | PyPI search exists on the Python tab (`pythontab.js`) | Offer that search in the row |
| I176 | :321 | Version | version or `latest` | text | placeholder "latest"; empty is stored as the word "latest" | PyPI versions known on the Python tab (`pythontab.js:75`) | Select of versions, "latest" first, as the Python tab does |
| I177 | :337 | System packages | list | text, commas | "rsync, jq" | n/a | Chips (R3) |
| I178 | `environments.html:45,57` | Search, PyPI name | search | `type=search`, `autocomplete=off`, `spellcheck=false` | placeholders; no `aria-label` visible in the markup | n/a | Add `aria-label` |
| I179 | `builder.js:175,177` | Name, Description | text | text | examples | n/a | Fine |
| I180 | :179 | Group | folder path | text, `/` separated | "Deploys / Web"; help | yes | A select, as the template form's I17: here it invents folders by typing |
| I181 | :183,185 | Project, File name | select, slug | as I15, I16 | Req | yes | Fine |
| I182 | :425 | Step name | identifier | text | help "Lowercase, digits, - and _"; Req | n/a | Fine |
| I183 | :447 | Does | one-of-few step kinds | select | none | n/a | Fine |
| I184 | :459 | Template (step) | one-of-many | select | Req | yes | Fine |
| I185 | :348,357,363 | Per-step Limit / Tags, Check mode / Diff (tri-state), Verbosity | as the template's | text; selects of three | "The template's" | as I23, I24, I50 | as those rows |
| I186 | :375,377 | Extra variables name / value | key/value with `{{ }}` | text pairs with `attachFill` on the value | placeholders | n/a | R6 |
| I187 | :395 | Answer: (question) | expression or typed | text | placeholder shows the expression form | n/a | Defensible (expressions); show the typed control beside it for literals |
| I188 | :466 | Choose by | expression | text | "workflow.environment" | answers known | Offer `workflow.*` names (as `attachFill` does for other fields) |
| I189 | :468 | Cases | list | text, commas | "staging, production"; Req | n/a | Chips (R3) |
| I190 | :480 | To / Subject / Text | principals / text / multiline | chips / text / textarea | help | yes | Fine |
| I191 | :495 | Address (webhook step) | URL | text | "https://hooks.example.com/release"; help; Req; checked by regex on save | n/a | `type=url`, `inputmode=url`, `autocapitalize=none` (R9) |
| I192 | :497 | Method | one-of-four | select | none | n/a | Fine (four short words) |
| I193 | :499 | Token credential | one-of-many credentials | text | placeholder "None" | yes (`api/credentials`, token kind) | A select of token credentials; typing a name that does not exist is a failure waiting for the save |
| I194 | :507,509,512 | Asks, Waits (minutes), When nobody answers in time | text, number, one-of-two | text, text numeric, select | "For ever"; help "Empty waits for ever" | n/a | Number-with-unit; radio for the two outcomes (R1, R2) |
| I195 | :538,548 | Wait for..., Convergence | one-of-many / one-of-two | selects | help | yes | Radio for Convergence (R2) |
| I196 | :552 | Only if | expression | text | `workflow.environment == 'production'` | n/a | Fine |
| I197 | `history.js:59,60` | Compare versions (from / to) | one-of-many | two selects | none | yes | Fine |

That is **197 inputs** catalogued (rows I1 to I197, counting each row as one field or one tightly
bound set such as a Variable/Value pair; the survey editor, preset editor, source cards and
variable rows repeat per item).

## 1.3 Input-by-input detail worth stating beyond the table

- **`forms.js:60` `input()`** is the shared point: add options `type`, `inputmode`, `autocapitalize`,
  `autocomplete`, `enterkeyhint`, `min`, `max`, `step`, `pattern`, `unit`, `describedBy`. Today it
  takes `label`, `list`, `type` only, and forces `spellcheck=false` on every box including free
  prose such as Description and Why, where spell checking would help (§10 "field type matches
  the answer").
- **Required marks** are consistent through `labelled(..., {required})`, but the survey editor's
  "Question" label is not marked and is in effect optional (it defaults to the variable name), and a
  group of fields with an `or` relationship (Hosts from: path or inventories) marks the select only.
- **Help lines** are always present to keep rows level (`forms.js:23`), which is right, but several
  are two sentences of grammar (`inventoryform.js:178`, `:203`) in 12 px muted text. Move the long
  ones behind a visible "What is this?" under the field, not a tooltip (§7 progressive disclosure,
  not hover-only).
- **Field widths** are all `.field` at the grid column width, so a two-digit Forks box is as wide as
  a repository address. Short numeric fields should take 6 to 8 characters and sit beside their unit
  (§10 "field size and type match the answer").
- **Saved state** (§10 "show whether a setting is saved, when it takes effect"): server settings and
  the instance form say so on save; the profile checkboxes (I141) and accents save on change
  without a word.

---

# Part 2: data displays

## 2.1 Findings that repeat

**S1. Twelve ways of writing a time, none showing the zone or the exact time on request.** §11
"Show the time zone and exact time on request wherever a relative time is shown." `format.js`
now owns `dateText` (three styles, year added when not this year) and the rest of the tree moves to
it, but these variants remain; collected side by side:

| Where | Written as | Example (en-US) | Zone | Exact time on request |
|---|---|---|---|---|
| `format.js:49` `dateText` "short" (config, artifacts, credentials, tokens, history, envs, inventory, workflow, host, app run picker, palette) | day, month, 2-digit hour and minute | "Dec 3, 12:29 PM" | no | no |
| `dateText` "day" (`schedules.js:49`, `inventory.js:361`) | weekday added | "Thu, Dec 3, 12:29 PM" | no | no |
| `dateText` "exact" (`runs.js:95`, only as the `title` of the playbook link) | seconds added | "Dec 3, 12:29:41 PM" | no | hover only, on a different element from the one showing the time |
| `ago()` (`homeview.js:28`; Home lists, Runs "Started" `runs.js:142`, run delete tick label) | "just now", "5 min ago", "3 h ago", "2 days ago" | | no | none anywhere |
| `freshness()` (`homeview.js:39`) | "read 3 days ago" | | no | none |
| `approvals.js:38` | "just now", "5 minutes ago", "3 minutes left" | | no | none |
| `home.js:88` | `toLocaleTimeString()`: "Updated 12:29:41 PM" | | no | n/a |
| `home.js:146`, `runs.js:151`, `schedules.js:97` | `toLocaleDateString` weekday, month, day | "Thu, Dec 3" (schedules: "Thu, 3 Dec" order by locale) | no | no |
| `home.js:201` Coming list | weekday + 2-digit time, no date | "Fri, 02:00 AM" | no | no |
| `scheduleform.js:166` preview chips | weekday, day, month, time **in the schedule's own zone** | "Fri, Dec 4, 02:00 AM" | the zone is applied but not named | no |
| `schedules.js:119` agenda ticks | hand-built 24 h `00:00`, `06:00` | | no | n/a (the rest follow the user's 12 or 24 h locale) |
| `host.js:53` uptime | "N days" | "0 days" for a host up 20 hours | n/a | n/a |

Durations are as inconsistent: `formatSeconds` (`dom.js:30`) gives "<0.1 s", "1.3 s", "2 min 5 s",
"1 h 3 min" (units with a non-breaking space: good), while Home's running row uses it for a
live count and `ago` drops to whole units with "h" for hours; the workflow page calls its own
`seconds()` (`workflow.js:43`). Fix: one `<time datetime title>` renderer (see 3.3).

**S2. Numbers are left-aligned in tables and carry no alignment hook.** `datatable.js` has no
numeric column kind: "Took" (`runs.js:143`), "Size" (`artifacts.js:87`), counts in "Variables", durations
all sit left in `td`, so units and digits do not line up and columns cannot be compared (§11 "aligned
numbers"). `base.css:59` already sets `tabular-nums` globally; only the alignment is missing.

**S3. Status is a shape beside a word in tables, but a shape alone in lists.** `statusShape` is
`aria-hidden` (`shapes.js:43`) by design, so every use must bring its word. Runs and host tables do
(`runs.js:85`); `listRow` marks do not: the project list draws "ok" for every row that has no problem
and the word is part of a detail line only sometimes, Schedules (`schedules.js:71`) draws the same ok
shape for every active schedule and "skipped" for paused with no word on the row beyond "Paused ·"
in the detail, Credentials (`credentials.js:83`) says "set"/"on the server" at the end (fine),
Artifacts' project rows draw "ok" for "has artifacts". §13 "never color, shape ... alone"; §11 "normal is
quiet": an "ok" shape on every healthy row is noise, and it should be absent, with only the
exceptions marked.

**S4. Truncated and long values have a hover title as the only way to see or copy them.** SHA-256
(`artifacts.js:90`, `launched.js`), commit (`projects.js:121`), image ref (`envtab.js:115`),
fingerprints (`knownhosts.js:30`), `arch`/`ring` details. Hover is not available on touch and cannot
be copied from (§7, §13 "hover content ... kept open"). Offer a copy button and full text on focus or
click.

**S5. Variables are shown as JSON or as `name = value` text blobs.** `varsList`
(`hosttable.js:31`) stringifies objects with `JSON.stringify`; the run's "What was asked" prints
variable values as JSON text (`launched.js:62`); the launch confirmation prints
`Array.join(", ")` (`launchconfirm.js:89`); the "Variables" column of hosts lists names only and
cuts at four. Secret values are the literal string "(hidden)" matched by equality
(`hosttable.js:36`), so a variable whose value really is "(hidden)" looks masked.

**S6. Counts without a unit or with their own plural logic.** `{done}/{hosts}` in task headings
(`logpane.js:112`, `lanemap.js:158`, e.g. "3/5 1.3 s") has no unit on the fraction, and the time
that follows has none separating it. Local plural code: `homeview.js:23` (a copy of
`format.js:35`), `people.js:77` (`member rule${...}`), `runs.js` Clear history text
(`finished run${count === 1 ? "" : "s"}`), `workflow.js:55` ("step was/steps were"). `plural(n, word)` is
right and should be the only one.

**S7. Table states are not told apart.** `datatable.js:292` distinguishes empty from no match (good) but
not loading: before the first fetch the holder is blank (`runs.js` draws only after the reply), so
"No runs yet." can flash or the area is simply empty (§9 "never flash 'no results' while loading").
There is a count ("3 of 41 hosts"), sticky headers and a sort arrow (`pages.css:885,894`), a Show-all
at 300 rows; there is no Clear filters, no filtered-by chips, no deep link to the filter state except
Runs, and filters are not remembered per person while columns are.

## 2.2 Catalogue

| # | Where | Data | Shown now | Verdict and change |
|---|---|---|---|---|
| D1 | `runs.js:134` Runs table | runs | data table; columns Result (shape + word), Run (playbook link with date as title), Started (relative only), Took (left aligned), hidden: Launched by, Template, Inventory, Hosts | Started shows only "5 min ago" and the exact time is a `title` on another cell (S1); right-align Took (S2); hosts column button is good; row count and sort are there |
| D2 | `hosttable.js:59` Host table | hosts, groups, variables | data table; Variables column lists up to four names; any variable can be a column | Fine, with S5 for the values; names beyond four are cut without "+3 more" |
| D3 | `host.js:96` host's runs | runs | data table; "Started" `dateText` | Fine; no Took column that the Runs table has |
| D4 | `accounts.js:53` Accounts | accounts | data table with a State column of joined phrases ("Switched off · Must choose a new password") | Phrases fine; use a word-and-mark per state so "Can sign in" is quiet and the rest stand out (§11) |
| D5 | `tokenpanel.js:46` API tokens | tokens | data table; "Until" shows a date or "expired" in red; "Last used" a date or "never" | Fine; "Until" next to "Level" order puts the permission after the owner; consider "Expires in 54 days" with the date on hover (S1) |
| D6 | `config.js:140` Activity | audit entries | data table; When (date), Who (mono principal), What (action), To (raw `file:orgs/...` string), hidden Outcome, Detail | "To" shows the stored reference not a name; "Outcome" hidden by default though a failed action should be loud; show `local:pat` as the person's name (accounts labels exist in `orgform.js:180`) |
| D7 | `artifacts.js:76` Artifacts | versions | data table; Size via `sizeText`, SHA-256 first 16 chars + `…` with full in `title` | Size left aligned (S2); SHA-256 not copyable (S4); "Kept" `dateText` |
| D8 | `environments.js:117` Collections | library | data table; State, Signature chip, Used by chips | Fine; no Version column (the version appears only in the install button title) |
| D9 | `history.js:88` file history | versions | data table; "When" `dateText`, hash | Fine |
| D10 | `datatable.js` engine | every table | search with regex toggle, filter selects/toggles/ticks, Columns… per person, sort arrow, count, Show all after 300 | S7; rows are rebuilt on each refresh so a held selection or an open menu depends on `rowKey` (works); add numeric kind, loading state, Clear filters |
| D11 | `listrow.js` users: Projects, Launch templates, Schedules, Credentials, Environments, Inventories, Artifacts projects, Config files | name, detail line, end text, mark | left list rows | S3: marks with no word; "end" text mixes states ("set"), counts ("2 plays"), times ("Thu, Dec 3, 2:00 AM") in one right column with no heading |
| D12 | `addFact` / `dl.facts` users (projects, launch, inventory, schedule, host, environment, profile, run's asked) | facts | `dt`/`dd` pairs; empty values skipped (good) | Values are not consistently monospace: paths and addresses are plain at `projects.js:114`, mono at `envtab.js:96`; ids, commit and URL values should always be mono and copyable (S4); `launch.js:210` says "Host pinned: each host at its own pace" where the form says "free, on at most Forks hosts at once" (`templateform.js:295`): same setting, two descriptions |
| D13 | `launched.js:19` What was asked | launch values | facts; booleans as "yes", detail as a bare digit, secret as "given, never kept" | "yes"/blank for Check run and Show changes: say "On"/"Off"; Detail "2" means -vv (the form says "Normal/-v"); "given, never kept" vs "Given (not shown, never kept)" in `launchconfirm.js:88`: one wording; it never says when the run started (see D26) |
| D14 | `shapes.js` status marks | status | ten shapes, `aria-hidden`, colour by class | Sound; shape and colour are redundant; see S3 for missing words |
| D15 | `format.js` / `dom.js` / `homeview.js` | times and durations | S1 | one formatter; "<0.1 s" and "1.3 s" mix precision (one decimal under a minute is right; "<0.1 s" should read "under 0.1 s" or "0 s") |
| D16 | `home.js:85` Home headline | one line answer | "3 runs going, 2 things to look at" | Fine (§11 summary first); "Updated 12:29:41 PM" is the only freshness cue and is not a relative time: say "Updated 12:29" or "just now" |
| D17 | `home.js:66` finished/running rows | runs | `listRow`-like rows; "Finished" / "2 hosts in trouble" / elapsed or `ago` | Fine; times as S1 |
| D18 | `home.js:137` Last two weeks | per project, 14 squares | colour squares that link to the Runs page; day, counts in `title` and `aria-label` | Colour with counts only on hover and in the label; no legend; a small table of counts per day (or the number inside the square when above zero) gives both (§13, §11 "color separates categories, never carries magnitude alone") |
| D19 | `home.js:178` Coming | next 8 scheduled runs | rows: name, project, target, "Fri, 02:00 AM" | Date missing: "Fri" is ambiguous after six days; add the day number |
| D20 | `home.js:108` Get started | five steps ticked when done | list with links (audit 9) | Fine as data |
| D21 | `app.js` run header and `summary.js:68` | outcome, elapsed, version | "Running 3.4 s · ansible-core 2.17", headline in largest words | No start time, no finish time, no date of the run anywhere on the page except the picker option (I160): add "Started 4 Dec 14:03 · took 1 min 5 s" with the zone in the title |
| D22 | `summary.js:89` Now | per-host current task, output line, timer | lines; arch drawing; groups past 12 hosts | Fine; timer units come from `formatSeconds` |
| D23 | `summary.js:166` Needs attention | problems, slow tasks | list; "task, note" | Fine |
| D24 | `summary.js:188` Totals | per host: ok, changed, failed, ignored, skipped | grid of numbers; head cells are shape + visually-hidden word + title (`:192`) | Words not shown (audit 17); zero is quiet (good); the counts are right-aligned (`run.css:170`) |
| D25 | `summary.js:230` Ring and marker bar | host states past 12 hosts | half ring + text, markers | Ring has its text under it (good); marker labels switch to counts above 8 hosts |
| D26 | `summary.js:283` Where the time went | five longest tasks | bar drawing plus list "1.3 s  name" | The heading does not say "five longest tasks"; no share of the run total; fine otherwise |
| D27 | `logpane.js:112`, `lanemap.js:158` | per-task done/hosts and longest time | "3/5  1.3 s" | S6: say "3 of 5 hosts · 1.3 s"; the double space is the only separator |
| D28 | `logpane.js:178` Log | output lines | numbered, status shape and colour, wrapped, headings fold, count and "secrets masked" in the bar (`describeLog`) | Matches §11.1. Only the first line of a task carries a time; there are no per-line timestamps (acceptable); the "hidden" count lacks a way to show them from the note |
| D29 | `result.js:86` result detail | one result | blocks: Message, Output, Error output, Exception, Diff, Result (JSON), Module arguments; peers list with status word and elapsed | Good: status as shape and word (`statusWords`); "Result" is a JSON block of the leftover keys: acceptable for debugging, but `rc` already shown, repeat in JSON |
| D30 | `lanemap.js` Task map | host x task grid | buttons with `title` and `aria-label` "host: task: status" | Colour grid with labels; fine |
| D31 | `graph.js`, `builder.js`, `stepworkflow.js` workflow graph | steps, edges, state | SVG with `<title>` per step ("name: action, only if ...") and a badge word for state (`graph.js:251`) | State has a word (good); the edge label "on failure"/"either way" is text. Titles are the only full description of a step (hover); the step form beside is the other way, so acceptable |
| D32 | `schedules.js:90` Agenda | next 7 days, one row per day, mark per run | coloured marks along a 24 h bar, legend below, `title` and `aria-label` per mark | Colour identifies the schedule and the legend names it (good) but five hues cycle, so six schedules share a colour; the time is hover/aria only; a list of the same times is on the detail panel (D33). Add the clock time inside the mark or a table view |
| D33 | `schedules.js:137` schedule detail | rule words, overlap, limit, answers, last time, next times | facts + chips for the next times "(your time)" | Good: states "(your time)"; the form's preview prints times in the schedule's zone without naming it (I83) |
| D34 | `people.js:89` Who can do what | principals x org and projects, level | `table.access-grid`, sticky first column and header; each cell a button with the level word ("View", "—") coloured by class; click explains in a panel | Words in cells (good); row heads print `local:pat`, not the person's name; no legend of level colours; "—" is fine |
| D35 | `people.js:61` members and teams | principals | mono chips, title explains the rule | Fine; a member who is a local account links to Accounts |
| D36 | `inventory.js:329` Inventory facts | folder, cache policy, credentials, used by | facts; "The hosts as last read, read again first when older than 5 minutes" | Good sentences; "Last read" time shown elsewhere with `dateText`, plus `freshness` ("read 3 days ago", marked stale after 7) with no zone or exact time |
| D37 | `inventory.js:309` read output | live log of a read | "Read output: name · reading now" / date | Fine |
| D38 | `hosttable.js:31` `varsList` | variables | `dl.facts.mono`, values as `valueText` | S5 |
| D39 | `host.js:44` host facts | gathered facts | `dt/dd`; memory "7.7 GB" from MB/1024 (`:52`), uptime in whole days only (`:53`), addresses joined | "GB" is GiB (`value / 1024`); "0 days" for a young host: use `formatSeconds`-style "20 h"; show when the facts were gathered (it does, in the line above) |
| D40 | `editor.js:36` `lineDiff`, `filereview.js:66`, `changesummary.js` | file changes | `+ ` / `- ` text prefix and colour per line; unchanged lines within two of a change kept, others dropped; "N lines change"; words first, diff folded | Prefix text plus colour is right (§13); no line numbers and no marker where unchanged lines were dropped, so two hunks look adjacent; add "… 40 unchanged lines" rows and line numbers |
| D41 | `configview.js` read-only YAML | file text | numbered lines, tokens coloured by kind, indent guides, problem lines marked with shape and message | Good (`config.js:72` `codeLine`); long files cut with a note |
| D42 | `markdown.js` Guide | prose, tables, code | headings, lists, `md-table` in a scroll holder, `pre.md-code` | Fine; code blocks have no copy button (the Guide is full of commands and curl lines) |
| D43 | `knownhosts.js:30` known hosts | host, key type, fingerprint | mono rows; fingerprint cut by CSS, full in `title` | S4 |
| D44 | `approvals.js:38` approvals | waiting requests | rows "asked 5 minutes ago · 3 minutes left, then it is denied" | Good wording; third local `ago` (S1) |
| D45 | `runs.js:239` queue | waiting runs | "2nd in line · project · started by who", ordinal helper | Fine; the only ordinal; `Waiting for one of 4 run slots` good |
| D46 | `launchcheck.js:25` selection check | hosts, tags | host chips (cap 60, "and N more"), natural sort, tag chips with state word | Good (`aria-label` carries the state); chips are the clearest display of a host list in the app |
| D47 | `launchconfirm.js:54` confirmation | values, changed marks | facts, "changed" tag with the default in a title | "changed" is a tag (word) good; default only on hover |
| D48 | `webhookpanel.js`, `onepassword.js` | webhook address and secret, 1Password state | facts / text | Secret shown once with Copy (tokens, accounts temporary password): the right pattern; the same pattern is missing for hash/commit values (S4) |
| D49 | `credentials.js:59` credential state sentence | where a secret is kept, who set it and when | "Secret stored (a, b), set by pat on Dec 3, 12:29 PM." | Good; "(a, b)" are field names with no label |
| D50 | `projects.js:109` repository facts | address, branch, files state, commit | `dl.facts`; commit `slice(0, 10)` + subject; `sync-output` pre for a failed sync | Commit hash cut with no copy (S4); "the default branch" word is good |
| D51 | `layoutpanel.js:60` layout scan | playbooks, roles, collections | facts with counts "name/ (3)" | Count without a unit: "(3)" means files |
| D52 | `envtab.js:94` environment facts | description, ansible, base image, collections, packages, used by, image | facts, chips, mono | Good; "Image" an unreadable digest in mono, no copy |
| D53 | `tokenpanel.js:119` new token | the secret, once | note with `code` and Copy, "shown only now" | Right pattern (§10 "saved secrets never shown again") |
| D54 | Counts across pages (`plural`, "N of M", `setText(page.count, ...)`) | counts | "3 projects", "2 plays", "3 of 41 hosts" | Mostly fine; S6 for the exceptions; `Hosts (3)` in `hostseditor.js:198` parentheses vs "3 hosts" elsewhere |
| D55 | `navbar.js` bar, org switcher, colours menu | navigation state | labelled items (audit 1) | Not data |

That is **55 display areas** (D1 to D55) catalogued. Several cover a family (D11 is eight lists;
D12 is eight fact lists; D10 is every table, some twenty).

## 2.3 Display details worth stating beyond the table

- **Relative-first.** Runs "Started" (D1) and Home (D17) show relative times only; the exact moment
  is unavailable on Runs, Home, host results and the run delete label. Every relative time should be
  a `<time datetime>` whose `title` is the full date with zone, and also reachable by keyboard
  (focusable with the title text as an accessible description) (§11, §13 hover).
- **Home polls and redraws every few seconds** (`home.js:166`, `LIVE_MS`) and rewrites `ago` text; a
  screen reader's live region is the headline only (`role=status`), good, but "5 min ago" ticking to
  "6 min ago" is never announced, which is right.
- **Empty states.** Most pages follow "No X yet." plus a Guide link (audit 4 asks for the sentence
  about what X is); filtered states say "No host matches these filters." (good). The lists built
  from `listRow` have no filtered state of their own: Launch's template search counts "N of M to
  launch" (`launch.js:100`), Schedules and Projects lists do not search.
- **Charts versus numbers.** The ring (D25) and the time drawing (D26) are glance aids with the
  numbers printed beside them, as §3 allows. The 14-day squares (D18) and the agenda (D32) carry
  data in colour and position and print the numbers only on hover; of the two charts, the squares
  are the one where a number would do (counts per day) and the agenda is the one where a drawing is
  right but needs its time written.
- **Sizes.** `sizeText` (`format.js:22`) prints "812 B", "3.4 KiB" (binary units, correct), while
  `host.js:52` prints "7.7 GB" for MiB/1024 (binary value, decimal name).

---

# Part 3: the ranked lists

## (a) The 15 input changes that would help most

1. **A number input with its unit and limits** (`numberField`): `type=number`, `min`, `max`, `step`,
   unit text after the box, an empty meaning stated ("Empty: the instance's, 30 days now"), and an
   error at the field. Replaces I5, I6, I26, I28, I56, I116, I146, I194, I44 and fixes R1, R10.
2. **A principal picker** (single and multiple) over `principalsOf`, with typed fallback and per-item
   validation: Owner (I4), grant Who (I110), Who may sign in and Administrators (I125), and the
   `team:`/`local:` examples disappear from help lines (R4).
3. **A radio-group helper** replacing selects of two or three options: I9, I20, I27, I34, I50, I56 (as
   three radios with a number), I59, I77, I80, I81, I90, I95, I133, I194, I195 and the webhook "No"
   (I36 as a checkbox) (R2).
4. **Chips for every comma list** using `pickMany` with `free`: I24, I25, I35, I67, I69, I71, I101,
   I123 (Scopes), I177, I189 (R3). Drops the datalist-after-comma bug.
5. **A schedule builder and a zone combobox** over the existing preview: frequency select, day
   checkboxes, `<input type=time>`, writing the phrase; zone defaults to the browser's, named in the
   preview (I82, I83).
6. **Host and group suggestions for Limit and Matching** from the inventory and the selection check:
   I23, I64, I85, I149, I185, plus tag suggestions I24, I25, I150.
7. **Typed answer controls everywhere an answer is set**: factor `survey.js`'s `inputFor` into
   `answerField(question, value)` and use it in the preset editor (I53), the schedule form (I86), and
   the survey editor's Default (I46); choices become a select or radio, numbers `type=number` (R5).
8. **One variables editor** (name, typed value: text / number / yes-no / JSON), with a "paste as YAML"
   toggle, used by the template (I32), host (I72), workflow (I186) and launch (I153) forms; detects
   duplicate names; a string "5" is expressible (R6).
9. **Typing attributes by data kind** in `input()`: `kind: "name" | "url" | "path" | "host" | "email" |
   "secret" | "code"` sets `type`, `inputmode`, `autocapitalize`, `autocomplete`, `spellcheck`, and
   `enterkeyhint` once; applied to login username and setup code (I134, I139), accounts (I128),
   addresses (I10, I120, I191), artifacts (I168, I169) (R9). Make the setup code visible text.
10. **Remove instead of disable**: Branch on a folder repository and webhook Branch with no provider
    (I11, I37), the "Hosts from" half that does not apply, linked-fields table with nothing to link
    (I92) (R7, audit 5).
11. **Validate at the field**: on blur and on Review, write the message under the field using
    `aria-invalid` and `aria-describedby`, keep the summary at the bottom: slugs, names, paths,
    variable names, regexes (I45), cron, zones, URLs, env var names (I91), numbers. The helpers
    already exist in `forms.js:116`; they run only after a Review click today (R8).
12. **Real `<form>` elements with Enter to submit and `enterkeyhint`** around the `*form.js` panels,
    default button Review/Save, so Enter in a text box does what a person expects (R8, §8 expert speed).
13. **No placeholder that acts as a value**: show inherited values as help text with the number
    ("The instance's: 30 days"), prefill defaults you apply (I73 "constructed", I146 "90", I138
    `admin`) (R10).
14. **Path, reference and group suggestions**: server folders under configured roots for a repository folder
    (I10) and TLS/CA files (I121), existing files for an inventory source (I60), environment bases in
    use (I174), PyPI search and versions in the package row (I175, I176), token credentials for the
    webhook step (I193), and the select of existing groups the template form has (I17) instead of typed
    paths in Launch's New group and the Builder (I155, I180). Most are one new read-only route or data
    already on the page.
15. **Credential secret entry**: Kept in as radios with a line under each (I90), a key-file chooser for
    multiline secrets (I96), a masked "Stored" state beside the field rather than only in a
    placeholder (I124), and the secret entered in the same form that makes the credential (audit 6).

## (b) The 15 display changes that would help most

1. **One time component.** `timeText(value, { relative, style })` returns `<time datetime title>`;
   relative text for fresh events, absolute for old ones, the title always the full date with zone
   ("Fri 4 Dec 2026, 14:03:22 CET"), focusable. Replace the twelve variants of S1, including Home's
   "Updated", Coming, the agenda, the schedule preview and approvals.
2. **State on the run page when it started and how long it took**, with date and zone in the title
   (D21); the run picker option shows the same text (I160).
3. **A numeric column kind in `datatable.js`** (`numeric: true`): right-aligned, tabular, header
   aligned with the cells, applied to Took, Size, counts, Totals (D1, D7; S2).
4. **Status word with the mark, or no mark.** `listRow` takes `status` and prints the word for any
   non-normal state; healthy rows draw no "ok" shape (D11, S3, §11 "normal is quiet").
5. **One duration formatter and one `ago`**, in `format.js`, with fixed precision rules ("under 0.1 s",
   "1.3 s", "2 min 5 s", "1 h 3 min"; "just now" only under 10 s; abbreviations the same everywhere),
   used by Home, Runs, approvals, workflow, host uptime (D15, D39, S1).
6. **Table states**: skeleton or "Reading..." before the first reply, the three empty/filtered/loading
   texts distinct, a **Clear filters** button and filter chips, filter state in the URL for every table
   (D10, S7).
7. **Copyable long values**: a `copyable(value, { head })` fact value (mono, truncated visibly, Copy
   button, full text on focus) for SHA-256, commits, image digests, fingerprints, run ids (D7, D43, D50,
   D52, S4).
8. **Typed variable display**: a table of name and value with strings, numbers, booleans and
   structured values shown differently, masked values as a labelled "hidden" chip, used by `varsList`,
   What was asked, and the launch confirmation (D13, D38, S5).
9. **"3 of 5 hosts" and units on every fraction and count**: task headings and lane map (D27), layout
   scan "(3)" (D51), "Hosts (3)" (D54) (S6). Use `plural` only.
10. **Home's squares and agenda carry their numbers**: print the run count inside a square above zero
    or add a day table; print the clock time inside agenda marks or offer the list view (D18, D32, D19).
11. **Totals columns with words** (audit 17) and the "5 longest tasks" heading with each task's share
    of the run (D24, D26).
12. **People grid names**: show the person's name (and `local:pat` as the second line), add a level
    legend (D34); activity "Who" and "To" likewise name people and link what exists (D6).
13. **Activity outcome visible, failures loud**: show Outcome by default with a word and mark, make
    failed actions the only coloured rows (D6, §11).
14. **Diff with line numbers and gap markers**: "… 40 unchanged lines" between hunks (D40).
15. **Correct units and wording in facts**: GiB for binary memory, uptime in hours under a day,
    "Strategy" described once, "yes" as On/Off, verbosity words, one wording for "given, never kept"
    (D12, D13, D39).

## (c) Shared-helper changes that fix many places at once

**`forms.js`**

- `input(value, placeholder, { kind, unit, min, max, step, inputmode, autocomplete, autocapitalize,
  enterkeyhint, pattern, describedBy })` with `kind` presets (name, slug, url, path, host, email, secret,
  code, number). One place sets the attributes of R9 for every field.
- `numberField(value, { unit, min, max, empty, placeholder })` returning the labelled control (R1).
- `radios(options, value, { label, help })` and a `choice()` that returns a radio group when the list is
  two or three and a select otherwise, so call sites need no change (R2). Add `legend`/`fieldset`
  handling to `labelled`, which already knows groups.
- `listField(value, { options, free, validate })`: `pickMany` with free entry for comma lists (R3).
- `principalField({ many })` over `principals.js` (R4); `hostPatternField(inventorySlugs)` over the
  hosts the page already has.
- `answerField(question, value)` extracted from `survey.js:104` (R5).
- `variablesField(vars, { allowExpressions })` (R6).
- `fieldError(field, message)` writing under the field with `aria-describedby`; `pointAt` calls it;
  `labelled` reserves the space so rows stay level (R8).
- `formOf(container, { submit })` wrapping a panel in a real `<form>` with Enter to the primary button.
- Remove-not-disable: `showWhen(field, predicate)`.

**`format.js`**

- `timeText(value, opts)` returning `<time>`; `dateText` becomes its string form; delete `toLocale*`
  calls in `home.js:88,146,201`, `runs.js:151`, `schedules.js:97`, `scheduleform.js:166`.
- `ago(seconds)` and `duration(seconds)` moved here (from `homeview.js` and `dom.js`), plus
  `since(value)` returning "5 min ago" for use by approvals.
- `count(n, word, many)`: keep `plural`; delete the copies in `homeview.js:23` and inline ones.
- `bytes` with binary units used by host facts; `copyable(text, { head })` for long values.

**`datatable.js`**

- Column option `numeric: true` (right align, `tabular-nums`, header aligned) and `kind: "time"`
  (renders `timeText`, sorts by value).
- A `loading` state (`draw(null)`), "Clear filters", filter chips, filter state to the URL hash
  per table `id`, and the search hint as visible help beside the box.
- `listRow` (`listrow.js:17`): accept `status` and print its word; draw nothing for the normal state.
- `addFact` (`dom.js:89`): accept `{ mono, copy }` so paths, ids and hashes are consistent.
