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
| Template defaults | Forks, strategy, time limit, verbosity, check mode, diff and become for templates that leave them out (`instance.yml`) |
| Secret integrations | Which outside secret managers this server offers, and whether each can work here (`instance.yml`) |
| Display | First view of a run, following, refresh rate |
| Access | Whether sign-in is required, how long it lasts, who may view, who administers |
| Sign-in methods | PAM, LDAP, OpenID Connect, local accounts |
| Email | The email server |
| HTTPS | Certificate, key, public address, trusted proxies |

Accounts are on **People, Accounts**; organizations are on **Admin, Orgs**.
**Antsible settings**, **Template defaults** and **Secret integrations** are a config file,
`instance.yml`, with forms: **Review the change** shows what saving would change, as for every
config file, and it can also be edited as text in **Configurations**. A save that the config's
checks refuse shows the change and says why instead.

### Template defaults

A row for each setting a template may leave out of its file: forks, strategy, time limit,
verbosity, run mode (check), diff and become. Each row shows the server's value, and how many
templates follow it and how many set their own. A template's own value always wins; a template
that leaves the setting out follows the value here, and Antsible's own default when this is empty
too (forks 5, Ansible's linear strategy, no time limit, normal verbosity, the rest off). **Save**
writes `template_defaults` in `instance.yml`; templates that follow a default use the new one
from their next launch. See [Templates](templates.md#settings-left-empty-follow-the-server).

### Secret integrations

A card for each outside manager a credential may keep its secret in:

- what it does;
- a switch that says whether this server offers it at all, saved at once as `integrations` in
  `instance.yml` (on unless switched off);
- whether it can work on this server: for 1Password, whether its `op` command is installed, and
  which version;
- which organizations have connected it, each linked to its Credentials page.

Each organization still connects its own account on its Credentials page (see
[Credentials](credentials.md#1password)); the switch only says whether the integration is offered.
Switching 1Password off hides **Connect 1Password** and the **1Password** choice in **Kept in**,
refuses browsing 1Password, and makes a run or an inventory read that needs a secret kept there
stop with "1Password is switched off on this server (Server settings, Secret integrations)"
instead of asking `op`. Nothing is removed: switching it on again restores everything.

**CyberArk (CCP)** is listed as coming in a later release; its switch cannot be used yet.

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
