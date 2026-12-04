# Next release: to do

What is planned for the release after 0.9.0. Finished items move to `CHANGELOG.md`.

## Alerting

Build out alerting. Today Antsible can only tell people how a run went: a template's or
workflow's `notify: {when, to}` (on failure, when fixed, or always) and Profile subscriptions,
sent by email, plus a workflow's `email` and `webhook` steps (`antsible/notifications.py`).

To decide when this is picked up:

- **What raises an alert** beyond a run's outcome: a schedule that did not fire, a run waiting
  on an approval too long, an inventory read or project sync that fails, an environment build
  that fails, hosts unreachable, the vault left closed, disk or queue limits.
- **Where alerts go**: email as now, plus webhooks (Slack, Teams, Discord, ntfy, generic
  JSON), using the credentials and outbound allowlist already in place.
- **Rules and noise**: per-organization alert rules as config files, grouping repeats, quiet
  hours, snoozing, and sending again until someone acknowledges.
- **On the page**: a list of open alerts on Home (beside Needs you), with acknowledge and a
  history.
