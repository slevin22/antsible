# Wiggle check, 2026-12-03

The thorough check from the GUI standards, after everything else was built.

**Content:** a template with a 90-character unbroken name and a long description in a long group
name; an inventory of 60 hosts with 70-character names; an empty inventory; a long key name; runs
in every state (finished, failed, interrupted, running); 41 hosts across inventories.

**States and sizes:** every page at full width; Launch, Inventory, Keys, Settings, the run page
and the Guide at phone width (375 px) and 320 px; a short window (1280 × 480); 200% text on
Settings; the template wizard, the workflow builder with its folds open, the Colors menu, a host
chosen, filters, and an inventory read. A script measured each; each finding was checked by eye.

## Found and fixed

| Found | Fix |
|---|---|
| The Schedules page did not load (a name declared twice in `scheduleform.js`) | Renamed; a test now loads every page script |
| Long host names in chips pushed the launch form to twice the phone's width | Chips wrap a name too long for their row inside themselves; the form's grid keeps to its width |
| The Run button's long name wrapped with its text touching the button's edges | Primary and danger buttons have vertical padding and wrap inside themselves |
| A long page heading squeezed its subtitle into a narrow column | Headings wrap onto their own line |
| Toggle buttons (All, Templates, Workflows; Settings tabs) were 3 px apart | 4 px |
| In a short window the page bar's icons made the page taller than the window | The icon-only bar scrolls by itself |
| At 200% text the organization badge cut its initials | The badge widens with its text |
| With the survey and presets open, the workflow builder squeezed the graph to nothing | The graph keeps its height; the builder scrolls as a whole |
| Diagram labels ran past their boxes in the secrets diagram | Shorter labels |

## Left, by design

- Borderless text buttons (fold headings, host names, table sort headings) sit at their text's
  edge; they have no box to crowd.
- The phone page bar scrolls sideways within itself.
- Wide host tables scroll sideways within their own area.
- On phones, three-panel pages stack into long scrolls (a single-panel mode is proposed in the UX
  review).
