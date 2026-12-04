# Settings and retention

The page bar has two named groups at its foot.

- **Admin**: **Server** (Server settings), for server administrators, and **Configs**
  (Configurations), for them and for each organization's administrators.
- **Settings**: **Colors** and **Profile**, for everyone.

## Server settings

How the server itself works. They are kept in the server's private `settings.json`, changed only
here. Its tabs:

| Tab | Holds |
|---|---|
| Antsible settings | The instance's name, its default organization, how long runs and the activity log are kept (`instance.yml`) |
| Display | First view of a run, following, refresh rate |
| Access | Whether sign-in is required, how long it lasts, who may view, who administers |
| Sign-in methods | PAM, LDAP, OpenID Connect, local accounts |
| Email | The email server |
| HTTPS | Certificate, key, public address, trusted proxies |

Accounts are on **People, Accounts**; organizations are on **Oversight, Organizations**.
**Antsible settings** is a config file, `instance.yml`, with a form: **Review the change**
shows what saving would change, as for every config file, and it can also be edited as text in
**Configurations**.

## Profile

Yours alone: who you are and how you signed in, your password (local accounts), your accent for
each organization you are in, whether the code editor opens with Vim keys, and resetting the
panels you resized or moved. The choices live in your preferences file.

## Retention

How long things are kept is set in `instance.yml` (or under **Server settings, Antsible settings**):

```yaml
retention:
  runs:
    days: 90
    keep: 1000
  activity:
    days: 365
```

- Runs older than `days`, or beyond the newest `keep` of each project, are removed, with what
  they left behind. A project may set its own (see [Projects](projects.md)).
- The activity log (the audit trail) is never kept for less than 30 days, so it cannot be
  quietly emptied.
- Nothing set, or 0, means forever. A sweep applies these once a day, and notes in each
  organization's activity log what it removed.

## Colors

The **Colors** button in the bar chooses brightness and color scheme, and the accent for the
organization you are in (see [Organizations and people](organizations.md)). There are 14 schemes: six of Antsible's own and eight after published terminal themes.
