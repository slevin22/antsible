# Security

Antsible holds credentials and runs code on many machines, so it is built to keep both safe.
The full rules are in `docs/SECURITY.md`; the latest audit is in `docs/reviews/2026-12-03-security-audit.md`.

## What it does

- **Secrets** live in an encrypted vault, in 1Password, or on the server, never in config.
  They reach a run through its private folder, never on a command line, and are masked in its log.
- **Access** is checked on every request: an object you may not see answers exactly like one
  that does not exist, in any organization.
- **Changes** come only from Antsible's own pages (a foreign web page cannot make one), and are
  checked against the rules as they stand.
- **Launch values** cannot change how Ansible connects, and are never treated as templates.
- **Editing config** cannot give its editor more than they already hold.
- **Pages** load only Antsible's own files, and show task output as text.

## Runs in containers

With Podman on the server, every run, selection check and inventory read runs in a container of its
project's environment (see [Library](library.md)). The container sees only what that command needs,
each at the same path as on the server: its private folder (credentials, variables), its own run
folder, its project's files, the library and Antsible's plugins, read-only where it only reads.
Other runs, other organizations, the vault and its master key are not there. It runs with every
capability dropped and cannot gain privileges.

Without Podman, runs are plain processes of Antsible's own user, as before, and can read what that
user can, the master key included; the Configurations page tells administrators so, and the
server says so when it starts. Let only people you trust with the server write playbooks then.

## Guessing secrets by their masks

The log hides every secret it knows as `********`, the same mask whatever the secret. That
tells whoever chose a value it was a secret, so values people give are checked first: a
launch's limit, tags, variables and answers (against the secrets its run would hide), a
workflow's answers, and inventory files changed through Antsible (against the organization's
secrets). One that holds a secret, as typed or in a form the log would also hide (base64, URL
or JSON escapes), is refused, as any other wrong value is, and written to the activity log as a
possible probe, with who and where but never the value. The run checks again once it starts,
against every secret it learns (vaulted project values, sensitive inventory variables, the
credentials' secrets): a typed value that holds one counts as a probe too, though the run goes on.

Three in a day pause that person's launches and inventory changes. The organization's
administrators see who is paused at the top of the People page and can let them go on.

Guesses that miss are limited too: the values a person may have checked add up to 20,000
characters an hour, after which they wait. And trying values other than a template's own on
Launch (its preview of hosts and tags) needs the right to launch it.

New secrets must be 8 characters or more and not one of the passwords everyone tries first;
**Generate** beside a secret field makes a strong one. The warning that a secret appears in a
host name goes only to the person saving it, who may change the credential anyway.
