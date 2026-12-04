# First-run walkthroughs (2026-12-03)

Fresh installs, driven through the GUI only: one walkthrough by the session doing the work, then
two rounds of three testers (Sonnet agents) given only an address, a setup code and a goal. The
first round was stopped by the test setup (instances on different ports of `localhost` shared
one sign-in cookie, and `*.localhost` was not trusted for sign-in over plain HTTP); the second
ran on separate host names after sign-in over plain HTTP was allowed.

## Scenarios and outcomes

| Scenario | Outcome (second round) |
|---|---|
| Run `/srv/homelab/ansible/site.yml` on the hosts in `hosts.ini` | Reached, about 12 steps, Guide never opened |
| Run it every night at 02:00, and see when it runs next | Reached, about 11 steps, one dead end (Schedules before a template existed) and one retry (address lost when switching Kind) |
| Give Pat an account that may run it but not change settings, and prove it | Pat could not sign in: a fresh install let only administrators in (fixed below) |

Where testers went first: Launch for "run a playbook" (then Projects through Launch's hint),
Resources, Projects for the playbook, Inventory for hosts, Oversight, Schedules for scheduling,
People, Accounts for Pat. Each was the right place except Launch before a project existed.

## Fixed

- The setup code led straight to Server settings: it now makes the first administrator, signs
  them in, and lets local accounts sign in (`local:*` in Who may view).
- A fresh install's sign-in page hid the setup code under an empty password form; it now leads
  with it.
- Accounts are made with a password; Edit sets a new one; an Administrator box and column; the
  ⋯ menu was clipped by its table; accounts the access rules keep out are flagged.
- Sign-in over plain HTTP is allowed with a warning (HTTPS stays the default).
- Launch built its project list from existing templates, so a first template could not be made.
- Home lists the way to a first run (Get started) until there is one.
- Folder names follow names as they are typed; a refused form points at the field.
- Empty Launch and Projects say what to do, not where files live; links read Help.
- A template made from a playbook is named after its play; hosts keep one order; a folder
  repository shows no branch hint; switching a repository's Kind keeps what was typed.

## Open, roughly by how often testers tripped on them

1. **After saving, the item is not opened** (project, inventory, template): the right pane goes
   blank under "New project" with no confirmation. Open what was saved and say so.
2. **Access is far from the account:** an account is made in People, Accounts, its rights in
   People, This organization, Edit people and access, by typing `local:pat` (an identity syntax
   nobody guessed without the hint). Offer a picker of accounts and teams in Who, a next step
   ("Now give pat access") after making an account, and show every grantee in Who can do what
   (it only lists member rules, so a new grant cannot be confirmed). The review of a grants
   change says "Changes grants from (1 items) to (2 items)"; name what was added.
3. **New project form:** the Git/Folder choice hides in a Kind dropdown; Folder name (the
   project's own) is confused with the repository's Folder; retention, owner, environment and
   collections could wait under "More". Testers asked for a one-step "run a playbook from this
   folder with this hosts file" that makes the project, inventory and template together.
4. **Inventory** (passed to the inventory session): read new sources at once; "Read again" for a
   never-read source; show files found in the project for inventory files, as for playbooks.
5. **Schedules** (passed on): link to making a template when there is none; the default rule
   (weekdays) is easy to keep by mistake; the preview lags behind the typed rule.
6. **Review screens:** Save sits at the bottom of a mostly empty pane, far from the summary;
   clicks missed while the form's layout shifted. Keep the actions next to what they confirm.
7. **Wording:** Launch, Run and "Launch it with these values" name one action; Resources holds
   Projects while Inventory is top-level; Schedules sits under Oversight; greyed Runners, Alerts
   and Activity look broken; Keep it / Make one in the temporary-password dialog.
8. **Sign-in failures** say only "Sign-in failed." (deliberately, to avoid revealing accounts);
   the Accounts row now shows the most common cause.
9. **Phones:** account actions sit off the right edge of the Accounts table; the background
   drawing shows through gaps in the Add form.

## Quick wiggle check

Run, Launch and People, Accounts at full width and 375 px. Nothing spills out of its panel and no
page scrolls sideways. The run log's PLAY RECAP scrolls sideways by design (it keeps its
columns; Totals shows the same counts). Item 9 above came from it.
