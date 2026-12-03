# Schedules

A schedule runs a template or workflow at set times. Each is a file in a project's
`schedules/`; **New schedule** on the Schedules page makes one.

```yaml
name: Nightly patch
run: patch-fleet
every: weekday at 02:00
timezone: Europe/London
if_running: skip
```

## Rules in words

| Rule | Means |
|---|---|
| `day at 02:00` | every day |
| `weekday at 02:00` | Monday to Friday |
| `monday and thursday at 18:30` | those days |
| `first monday of the month at 09:00` | once a month |
| `hour at :15` | every hour at quarter past |
| `15 minutes` | every 15 minutes |

Or `cron: "0 2 * * 1-5"` for five cron fields. Times skipped by a clock change are not run twice
or lost. The form previews the next five times as you type.

A schedule's answers may hold `{{ }}`, filled in as it fires: `{{ now.date }}`, `now.time`,
`now.weekday`, `now.iso`, `{{ schedule.name }}` and `{{ project.name }}`. So a nightly run can
answer *Change ticket* with `nightly-{{ now.date }}`. The answers are checked after filling, as
typed ones are, and a schedule whose answer cannot be filled in is refused and says why.

## Reading inventories on a schedule

Inventories belong to the organization, so a schedule that reads one lives in the
organization's own `schedules/` folder:

```yaml
name: Read datacenter
read: datacenter
every: day at 05:00
```

Choose **An inventory read** in the form, or **Schedule reads…** on the inventory's page, which
fills it in. The inventory then says when it is next read. Inventories read more than a week
ago are shown in amber.

`if_running` says what happens when the last run is still going: `skip`, `queue`, or `run anyway`.
**Pause** keeps a schedule but stops it running.

The Schedules page shows the week ahead as a timeline, so clashes stand out.
