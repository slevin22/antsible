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

## Runs in containers

With Podman on the server, every run, selection check and inventory read runs in a container of
its project's environment (see [Library](library.md)). The container sees only what that command
needs, each at the same path as on the server: its private folder (keys, variables), its own run
folder, its project's files, the library and Antsible's plugins, read-only where it only reads.
Other runs, other organizations, the vault and its master key are not there. It runs with every
capability dropped and cannot gain privileges.

Without Podman, runs are plain processes of Antsible's own user, as before, and can read what that
user can, the master key included; the Configurations page tells administrators so, and the
server says so when it starts. Let only people you trust with the server write playbooks then.
