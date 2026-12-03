# Security

Antsible holds credentials and runs code on many machines, so it is built to keep both safe.
The full rules are in `docs/SECURITY.md`; the latest audit is in `docs/2026-12-03 Security audit.md`.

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

## Known gap: runs share the server's user

Until runs are separated (a container runner, or a system user per organization), every
playbook runs as Antsible's own service user and can read what that user can: other
organizations' files, and the vault's master key **if it is kept in a key file**.

> Keep the master key in systemd's credentials (`LoadCredential=`), which runs cannot read, and
> let only people you trust with the server write playbooks until runs are separated.
