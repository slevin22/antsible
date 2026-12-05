# Artifacts

Artifacts are files, in two directions.

## Files runs leave

Every run gets a private folder named in the environment variable `ANTSIBLE_ARTIFACTS`. Files a
playbook writes there are kept with the run when it ends, each with its size and SHA-256, and
listed under **Files it left** on the run page to download. Links and hidden files are not kept;
a run keeps at most 200 files and 256 MiB.

```yaml
- name: Keep a report
  ansible.builtin.copy:
    content: "{{ report }}"
    dest: "{{ lookup('env', 'ANTSIBLE_ARTIFACTS') }}/report.txt"
  delegate_to: localhost
```

A run that left no files says so on its page, with a reminder of this folder. From a playbook,
`lookup('env', 'ANTSIBLE_ARTIFACTS')` gives its path.

They are removed with the run.

Files a run leaves are kept **exactly as written**: unlike the log, they are not searched for
secrets, so anyone who can see the run can download whatever is in them. Leave secrets out of
them (write a rendered config with its passwords elsewhere, or not at all).

## Files kept for runs

The Artifacts page keeps named, versioned files for each project: installers, bundles, anything
a playbook needs. **Upload a version** takes a name, a version and a file (up to 1 GiB); its
SHA-256 is worked out as it arrives, and a version, once kept, is never replaced. Uploading and
removing need **edit** on the project.

A run of that project reads them with the `antsible_artifact` lookup, which gives the file's
path on the server:

```yaml
- ansible.builtin.copy:
    src: "{{ lookup('antsible_artifact', 'installer', version='1.2.0') }}"
    dest: /opt/installer.sh
```

Leave out the version for the newest.

Tick versions in the table to **Download** them (one file each), or **Delete** them in one
confirmation, where you may upload.

Each version's row says when it was **Last accessed** (read by a run's lookup, or downloaded;
*Never* until then) and what it is **Used by**: a count of templates that opens their list,
each linked to its Launch page. A template uses a version when one of its runs read it, or when
its playbook names it in an `antsible_artifact` lookup (that version, or the artifact with no
version, which is the newest). Only the playbook's own file is read for that, not the roles or
files it includes, so a template that reads an artifact from a role shows once it has run.

## Public artifacts

**Public**, at the top of the Artifacts page's list, holds files tied to no project: an agent's
installer, a bundle to hand to another team. Each version has a link that downloads it **without
signing in**, so anyone on the local network who has the link can fetch the file; **Copy link** puts it on the
clipboard. Uploading, removing and **New link** (which gives a version a fresh link and stops
the old one at once) need upload on the whole organization; every member sees the list. Tick several public
versions to **Copy links** (one to a line), or give them all **New link** together. Links are
long and random, so they cannot be guessed, but treat one like a password-protected share: give
it only to those who should have the file, and give the version a new link if it went further.
Links work only from the local network: private addresses (10.0.0.0/8, 172.16.0.0/12,
192.168.0.0/16, fc00::/7), this machine and link-local ones. From anywhere else a link answers as
if it did not exist. Behind a reverse proxy, list the proxy in `trusted_proxies` (Server settings,
HTTPS) so Antsible knows where each request really came from; a request a proxy relays without
being listed is refused, since its origin cannot be told.

A version a project already keeps can be made public with **Make public** on its row (when you
may upload on the whole organization and see the project): a copy, with the same checksum, goes
among the public artifacts under a name you choose (the same name by default) and the same
version, and the page shows its link. The original stays in the project. It is refused when that
public name and version already exist. **Copy link** shows the link in a field below the title
as well, to select and copy by hand where the browser will not use the clipboard.

Runs do not read public artifacts with `antsible_artifact`; that lookup reads the project's own.

