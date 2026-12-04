# Wiggle check, 2026-12-04

The thorough check from the GUI standards, after the second computer's work was pulled in
(1Password, inventory sources, server settings, single sign-on).

**Content:** an `awkward` organization (unbroken 60-character names, 25 projects, 40 templates in
deep folders, 30 credentials, a 200-host inventory, an empty inventory, a schedule with a very
long name, a run with long play and task names, unbroken output and every result on 30 hosts);
`web-team` (realistic runs in every state, a workflow); `empty-org` (empty states); `data-team`
(a broken config).

**States and sizes:** every page, with its panels folded and open, tabs, New… and ⋯ menus, forms
opened and cancelled, filters typed with nothing matching and with very long text, at 1440 × 900,
1024 × 768, 375 × 812, 320 × 640, a short window (1280 × 480) and 200% text (640 × 450). Three
agents took a third of the pages each; a script measured every state and each finding was
checked by eye.

## Found and fixed

| Found | Fix |
|---|---|
| Inventory's middle panel squeezed to 30–120 px between 800 and 1150 px wide | The side panels narrow to 16rem in that band |
| Single-column grids grew to their widest content (Email settings, account editing, Antsible settings, Environments and Artifacts lists at 320, hosts editor groups) | `minmax(0, 1fr)` tracks |
| Run log on phones taller than its pane; toolbar buttons squashed | The log fills what is left; toolbar items keep their size and scroll |
| The Columns menu was cut by its table on phones | It opens as a popover |
| Table row actions (Runs select boxes, Accounts ⋯) off the right edge on phones | The actions column sticks to the right of the table's scroll box |
| Hosts editor rows 100–160 px wider than a phone | Name and buttons on one line, groups below; variables share the width |
| Credential field links ran 73–128 px past the panel on phones | Shrinkable columns, the field name sized to itself |
| Grant, team and repository rows overflowed at 1024 | They stack when their box is narrow (container query) |
| A long schedule name wrapped a word per line beside its next run | The next run goes below the name |
| Agenda hour labels touched at 320 | Narrower day labels and smaller hours on narrow phones |
| Long unbroken text ran out of errors, the playbook breadcrumb, Link… and the Layout buttons | They wrap anywhere |
| The task map's "28/30 1 min 30 s" wrapped | The count column fits it, with an ellipsis beyond |
| Guide code blocks and history cells ran wide | They scroll or wrap inside themselves |

## Left

- The page bar scrolls sideways on phones and has no scroll cue in a short window.
- Data tables, the Guide's config reference table and the run log's PLAY RECAP scroll sideways
  inside their own box, by design.
- At 640 × 450 (200% text) the panels get about 190 px of height under the page bar; usable.
- The sign-in page scrolls a little at 1280 × 480.
- Repository rows' Address and Branch fields are about 140 px wide on a phone, so their
  placeholders are cut; usable.
- `document.body.style.zoom = 2` at desktop width keeps the desktop layout and squeezes panels;
  a test artifact (real 200% text switches layouts, and is clean).
