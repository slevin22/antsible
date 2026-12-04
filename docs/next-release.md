# Next release: to do

What is planned for the release after 0.10.0. Finished items move to `CHANGELOG.md`.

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

## Activity

Build out the activity (audit) log. Today each organization has one append-only JSON-lines
file (`antsible/activity.py`) that nothing shows yet: the Activity entry in the bar is dimmed.
Retention is a number of days in `instance.yml` (`retention.activity.days`, never under 30),
applied by the daily sweep (`antsible/retention.py`).

- **The Activity page**: who launched, approved, changed or signed in, when and from where,
  with a link to the thing and the config diff when there is one; filtered like Runs, and
  exportable.
- **Remote syslog**: send each entry as it is written to a syslog server (RFC 5424, over UDP,
  TCP or TLS), set in `instance.yml`, with the same fields as the file and never a secret. A
  server that cannot be reached must not lose entries or stop the action being logged: queue
  and send again, and say so on Home.
- **Retention and rotation settings built in**: besides days, a size limit; rotate each
  organization's file daily or at a size (compressing old files, keeping a set number), so a
  busy log is never one ever-growing file; shown and changed on the Server settings page.

## Server log viewer

A page for server administrators only that shows Antsible's own log (what the service writes:
startup, errors, warnings, reads and syncs that failed), newest first, with a level filter,
search, live follow and download. Today the log goes to standard error, so under systemd it is
only in the journal. Antsible would also keep it in a file it rotates itself (with the same
retention settings as above) so the page can read it on every install, packages and container
alike. Never shown to organization administrators: it can name every organization.

## SAML sign-in

Add SAML 2.0 as a sign-in method beside local accounts, PAM, LDAP and OpenID Connect, for
identity providers that offer only SAML (ADFS, Shibboleth, older Okta and Azure AD set-ups).

- **The flow**: Antsible as a service provider, with SP-initiated sign-in (redirect binding out,
  POST binding back), signed assertions required, the audience and recipient checked, replays
  refused, and clock skew allowed for. IdP-initiated sign-in off by default.
- **Settings** in `instance.yml` beside `oidc`: the IdP's metadata (a URL or a file), the
  attribute that names the person and the one listing their groups, and the button's label; the
  service provider's metadata (entity ID, ACS address, certificate) shown on Server settings to
  register with the IdP, as the OIDC redirect address is.
- **Rules**: people as `saml:<name>` and groups as `saml:@<group>` in members, grants and Who may
  view, like `oidc:`.
- **Library**: XML signature checking is easy to get wrong; use a maintained library
  (`python3-saml` or `pysaml2`, with `xmlsec`) as an optional dependency, as LDAP and OIDC are,
  rather than writing it. Packages recommend it; the image includes it.
- **Single logout** later, if wanted.

## CyberArk secrets

Let a credential keep its secret in CyberArk, as one can in 1Password today
(`antsible/secret_managers.py`): the credential stores a reference, never the value, and the
value is read when a run starts.

- **Which CyberArk**: the Central Credential Provider's REST API (AIM / CCP: an app ID, safe and
  object, over HTTPS with a client certificate) first, as the usual way for an application to
  fetch passwords; Conjur (secrets manager, API key or JWT authentication) as a second kind if
  wanted. Ansible's `cyberark.pas` / `cyberark.conjur` collections show the shapes.
- **Kept in: CyberArk** beside Antsible's vault, 1Password, a file and an environment variable,
  with a reference such as `cyberark://<safe>/<object>` (and the field, for SSH keys).
- **Connecting**: per organization, as 1Password is: the CCP address, the app ID, and the client
  certificate and key (or Conjur's account and API key), kept in Antsible's vault, with a Test
  button and a picker that lists safes and objects the app ID may see, never values.
- **Safety**: values only in memory, never logged, masked in run output like every secret; a
  short in-memory cache so many runs starting together stay inside the provider's limits; the
  address held to the organization's outbound allowlist and checked TLS (its CA settable).
- **On the Server settings integrations page** (from the audit decisions) with its on/off switch.
