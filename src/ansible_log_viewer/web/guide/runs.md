# Reading a run

A run's page shows it live, and stays the same afterwards.

## The summary

At the left: how the run went, **Now** (what each host is doing, or did last), **Needs
attention** (failures and unreachable hosts), the workflow it belongs to, the files it left, and
**What was asked**: the template, project, preset, answers (never passwords) and who started it.
**Run again**, **Edit and relaunch**, **Cancel** and **Replay** are at the top. **Run again**
starts the same run at once. **Edit and relaunch** opens the Launch page with the form filled in
from this run (its launch values, answers and preset) to change before running; passwords were
never kept, so they are typed again. It also works for a run that was given a password, which
**Run again** cannot repeat.

## The log

The middle panel is the log, in playbook order or as it happened. **Expand all** opens every
task; **Follow** keeps the newest line in view; **Filters** narrow to hosts, outcomes or words.
Results open where they happened. Secrets are masked before anything is written.

## The map and the time

At the right, a grid of tasks by host shows the whole run at a glance; below it, **Where the
time went** shows the slowest tasks.

## Panels

Every page with several panels lets you drag the gap between two to resize them, drag a panel's
corner grip onto another to swap them, and fold one away. Your layout is kept in your
preferences file; **Profile, Reset panel sizes and order** puts everything back.

## Deleting runs

On the Runs page, choose runs and **Delete**, or **Clear history**; a confirmation comes first.
How long runs are kept otherwise is a setting: see [Settings and retention](settings.md).

## Waiting to start

At most a few runs go at once (four by default); the rest wait their turn, first come, first
served. The Runs page lists them above the others under **Waiting to start**, each with its
place in the line. **Cancel** takes one out before it starts. **Run next** moves one forward:
a server administrator's to the front of the line, an organization's administrator's ahead of
that organization's other waiting runs only, never past another organization's.

## More on the Runs page

**Columns…** adds columns to the Runs page, remembered for you: *Launched by* (who, or
`schedule:…`, `webhook:…`; *by hand* for a run started outside Antsible), *Template*,
*Inventory*, and *Hosts*, a button that opens each host the run reached with its result,
linked to the host's page.
