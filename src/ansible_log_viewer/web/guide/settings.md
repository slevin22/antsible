# Settings and retention

**Settings** is for instance administrators. Its tabs:

| Tab | Holds |
|---|---|
| Display | First view of a run, following, refresh rate; resetting your panels |
| Access | Whether sign-in is required, how long it lasts, who may view, who administers |
| Sign-in methods | PAM, LDAP, OpenID Connect, local accounts |
| Accounts | Local accounts |
| Email | The email server |
| HTTPS | Certificate, key, public address, trusted proxies |
| Instance | The instance's name, default organization, retention, and new organizations |

## Retention

How long things are kept is set in `instance.yml` (or under **Settings, Instance**):

```yaml
retention:
  runs: { days: 90, keep: 1000 }
  activity: { days: 365 }
```

- Runs older than `days`, or beyond the newest `keep` of each project, are removed, with what
  they left behind. A project may set its own (see [Projects](projects.md)).
- The activity log (the audit trail) is never kept for less than 30 days, so it cannot be
  quietly emptied.
- Nothing set means forever. A sweep applies these once a day, and notes in each organization's
  activity log what it removed.

## Colors

The **Colors** button in the bar chooses brightness and color scheme, and the accent for the
organization you are in (see [Organizations and people](organizations.md)).
