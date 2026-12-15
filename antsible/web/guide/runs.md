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

At the right, a grid of tasks by host shows the whole run at a glance: a column per host for a
few hosts, and for more a row per task with a box per host, the map widening to hold them.
Below it, **Where the time went** shows the slowest tasks, as shapes sized by time and as a
list. Pointing at a task in the list lights its shape and fades the others, and pointing at a
shape lights its task in the list; choosing either shows that task in the log. The map goes above the log instead
when there is not room for both side by side; there, when even the whole width cannot hold a
box per host, each task is a bar. **Auto**,
**Top** and **Right**, at the top of the map, choose its place: Top and Right keep it there,
whatever the width, and the choice is kept in this browser.

## Reading the log

- Choosing a box in the task map goes to its lines; choosing a line opens its **Result**.
  Headings fold.
- The task map has a lane for each host: slim beside the log, wide above it for many hosts, and
  bars when even that does not fit. Choose a host's name to see it alone.
- **Now** shows what each host is doing, with an arch for its place among the tasks seen so far.
  Above 12 hosts, hosts on the same task share a line.
- **Needs attention** collects failures, unreachable hosts, and tasks much slower than on other
  hosts. Failures a host carried on from are dimmed.
- **Latest output** shows the last line each host printed. Ansible reports output when a task or
  loop item finishes, so it does not change in the middle of one.
- **Follow** keeps the view at the bottom. Scrolling up or opening a task turns it off, as does
  opening a finished run at its first failure.
- **Log** opens the run as text with a download button. **Order** switches between playbook order
  and as it happened, which is how Ansible prints free mode.
- **Skipped** brings back skipped rows, and tasks every host skipped.
- Most areas fold away (the arrows, **Filters**, **Hide**); the headline and log stay. The choice is
  kept in that browser.

## Panels

Every page with several panels lets you drag the gap between two to resize them, drag a panel's
corner grip onto another to swap them, and fold one away. Your layout is kept in your
preferences file; **Profile, Reset panel sizes and order** puts everything back.

## Relaunching from the Runs page

At the right of each finished run of a template, for those who may launch it: **Relaunch** is
**Edit and relaunch**, the Launch page with the form filled in from that run. **Relaunch
failed**, shown when some hosts failed or could not be reached, runs it again at once with the
same values on only those hosts (after a confirmation listing them), even when the template does
not let its limit be changed. Like **Run again**, it cannot repeat a run that was given a
password.

## Deleting runs

On the Runs page, tick the runs and choose **Delete** in the bar above the table, or **Clear
history**; a confirmation comes first. A running run cannot be deleted. The same bar has **Run
again…** (each with the values it was given; a run that was given a password is left out) and
**Cancel** for running ones. See [Acting on several rows](conventions.md#acting-on-several-rows).
How long runs are kept otherwise is a setting: see [Settings and retention](settings.md).

## Waiting to start

At most a few runs go at once (four by default); the rest wait their turn, first come, first
served. The Runs page lists them above the others under **Waiting to start**, each with its
place in the line. **Cancel** takes one out before it starts. **Run next** moves one forward:
a server administrator's to the front of the line, an organization's administrator's ahead of
that organization's other waiting runs only, never past another organization's.

## Inventory reads

Each read of an inventory's source (**Read again** on the Inventory page, or a schedule) is a
run of its own, called *Read <inventory>: <source>*, with the inventory's name under it. Its
log says what was read, how many hosts and which groups were found (or why it could not be
read), and anything Ansible warned about; a read that could not read its source shows as
*Failed*. **Output** beside the source on the Inventory page opens its last read. Those who may
see the inventory see its reads, and they are kept and cleared as runs of no project are.

## More on the Runs page

**Columns…** adds columns to the Runs page, remembered for you: *Launched by* (who, or
`schedule:…`, `webhook:…`; *by hand* for a run started outside Antsible), *Template*,
*Inventory*, and *Hosts*, a button that opens each host the run reached with its result,
linked to the host's page.
