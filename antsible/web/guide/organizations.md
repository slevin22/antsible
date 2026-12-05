# Organizations and people

Each organization is a folder, `orgs/<name>/`, with an `org.yml` that says who belongs and what
each may do. A new install starts with one, `default`, which everyone who may sign in can view.

Instance administrators enter every organization and may do anything in it, member or not. They
make and delete organizations on **Admin, Orgs** (*Review and create*, or *Start
from an example*). Its table lists every organization; choosing one opens its **This
organization** page (members, teams and who can do what), or, for one whose files do not load,
the Config page. Everyone else moves between the organizations they belong to with the
organization menu at the top of the bar.

## People and teams

`members` lists who may enter the organization, by **rule**:

| Rule | Means |
|---|---|
| `pam:sam` | The system account sam |
| `ldap:@admins` | Anyone in the directory group admins |
| `oidc:sam@example.com` | That single sign-on account |
| `local:sam` | The local account sam |
| `everyone` | Anyone who may sign in |

`teams` names groups of rules, so a grant can say `team:web-ops`.

## Grants

A grant gives a **level** on some **things**:

```yaml
grants:
  - to: team:web-ops
    can: run
    on: project:Website
  - to: everyone
    can: view
    on: projects
```

Levels rise, and each includes those before it:

| Level | Lets a person |
|---|---|
| view | see things and their runs |
| use | use credentials and inventories in what they write |
| run | launch, cancel and run again; sync projects |
| edit | change config files, delete runs, upload artifacts |
| admin | change who belongs and may do what, credentials, credential types and the library |

Things are `all`, a kind (`projects`, `templates`, `workflows`, `schedules`, `credentials`,
`inventories`), or one object (`project:Website`, `credential:deploy-ssh`, `inventory:Datacenter`).

![How access is decided](access.svg)

## The People page

People shows members and teams, and a grid of who holds which level on the organization and on
each project. Choose a cell to see *why*: every grant that gives it, with the file and line.
**Edit people and access** changes `org.yml` through a form, or as text. Wherever the form (or
an approver or recipient field) asks for a person, it suggests the people Antsible knows: the
local accounts the members admit (even when the members are `local:*`), people named in the
organization's rules, and you. Type a name such as `pat` and, if it matches one account, that
account is chosen; anything else valid (`oidc:sam`, `ldap:@ops`) can still be typed in full.

## What an editor may not do

Editing config is powerful, so Antsible checks what a change would reach:

- `org.yml`, credentials, credential types and the library need **admin** on the organization.
- A template may only use credentials and inventories its editor may **use**; a workflow or schedule
  may only start what its editor may **run**.
- Pointing anything at a file or folder on the server (a project's `path:`, a credential kept in a
  file or environment variable, an inventory named by an absolute path) needs an
  **instance administrator**.

## Accent colors

An organization may set `accent: "#2f9e8f"` in `org.yml` (or in the People form). Antsible shows
it in every color scheme, adjusting its lightness so text stays readable, so it is plain which
organization a page belongs to.

Each person may choose another for each organization from the **Accent** row at the top of the
**Colors** menu: the organization's own (the default, a ring), the color scheme's own (half
filled), eight ready-made colors, or **+** to add a color of their own, which stays in their row.
The choice, and the colors they added, live in their preferences file.

## Deleting an organization

Server administrators delete an organization with the **×** beside its name in Configurations
(Instance). A pop-up says what goes, and asks for the organization's name to be typed. It
takes everything: its config, its secrets, its runs and workflow runs, its activity log and the
images built for its environments. Nothing of it may be running at the time. The config's
removal is kept in the config history, and the deletion is written to the server's log.

Ticking several organizations in the list and choosing **Delete** deletes them together:
the pop-up lists each one and asks for the number of them to be typed, instead of a name.
