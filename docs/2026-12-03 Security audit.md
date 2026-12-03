# Security audit, 2026-12-03

The audit before the first version (`SECURITY.md` section 12), done after milestones 1 to 5,
the library, inventories, key types, local accounts, artifacts and retention were built.

## How

- Three independent reviews of the code, each given only the code and `SECURITY.md`:
  the web layer and access control; how runs get secrets and files; sign-in, accounts and email.
- A real run checked from the outside: while runs started (a vault key, thirty hosts), every
  Ansible process's command line and environment was read through `/proc` and searched for every
  secret in the organization's vault. **None was found in 513 processes**, and nothing was left
  in the private folders afterwards.
- Every finding was checked against the code, then fixed, or accepted with a reason below.

## Fixed

| Finding | Severity | Fix |
|---|---|---|
| DNS rebinding: the Host header was never checked, so a web page that rebound its name could reach an open (no sign-in) server | High | Requests must name this server: an IP address, its own names, or the public address |
| A session with a temporary password, or whose access was taken away, could still make changes (only page reads were gated) | High | Every change and upload checks the session against the rules as they are now |
| `config/link` could make a link whose folder was itself a link, reaching another organization's files | High | Folders reached through links are refused; a new link must resolve inside its own folder; the loader ignores files that resolve outside their organization |
| Anyone with `edit` could rewrite `org.yml` and give themselves `admin` | High | `org.yml`, keys, key types and the library need the organization's `admin` level |
| Saving a workflow, schedule or template could reach templates, keys or inventories its editor may not run or use | High | Saves check what a change adds against its editor's own rights |
| Survey answers and launch values could be rendered as Jinja (`{{ lookup('pipe', …) }}`) | High | Extra variables are written as YAML with every value `!unsafe` (tested with Ansible) |
| Project `path:`, key `stored: file:`/`env:` and absolute inventory paths let a project or key editor name any server file | High/Medium | Instance administrators only |
| The `ansible_` variable denylist missed variables that run commands | Medium | Every `ansible_` variable is refused unless the template allows it by name |
| Sign-in limits could be reset by a flood of refused attempts; keys were normalised differently | Medium | Refused attempts make no entries; only spent ones are evicted; names normalised alike |
| Forgot-password timing revealed which accounts exist | Medium | The email is sent in the background |
| A stored secret could be sent to a server of an attacker's choosing by changing the host | Medium | The secret is dropped when its host, URL or issuer changes |
| An administrator given a temporary password could not sign in to change it | Medium | Sign-in reads the admin rule directly |
| Secrets handed over through key types' environment variables and files were not masked in the log | Medium | Every secret field's value is given to the redactor through a private file |
| Key type template errors could quote a secret; other errors left runs queued | Medium | A plain message; every error caught |
| Cleanup followed links (a run could make the next start overwrite a file); copying run files could be raced | Low | `O_NOFOLLOW` everywhere, checks on the open handle, walks that never follow links |
| A limit could start with `@` (read hosts from a server file) or `-` | Low | Refused |
| Uploads: reserved names, unbounded concurrency, staging folders seen by the lookup | Low | Fixed |
| Error messages named server paths and other organizations' files | Low | Plain messages; a shared file's place is named only within its organization |
| Inventory files sent to the browser were read without the YAML limits | Low | The strict reader (no anchors or aliases) |
| Current-password guesses were unlimited; the reset token stayed in history after a failure; a carriage return in the sender broke sending | Low | Fixed |
| Library installs needed only `edit` (section 8 says `admin`) | Low | `admin` |
| Anonymous changes when sign-in is required (preferences, schedule preview) | Low | Refused |

## Accepted, with a reason, or planned

| Finding | Status |
|---|---|
| **Runs are not isolated from the server (critical).** A playbook runs as the service user and can read what it can: the master key (a key file, or the decrypted copy of a systemd credential, corrected after review), other runs' folders, other organizations' files. | Known gap, stated in `SECURITY.md` section 5, the README and on the Configurations page. Closed only by the Podman runner, which v1 waits for. |
| Vault passwords are a file for the whole run, not a one-time socket; `vars.yml` is kept until the run ends | Fixed after review: the vault password is a one-time named pipe; `vars.yml` is shredded once the first play starts |
| Galaxy installs are not signature-checked; dependencies are not pinned | Fixed after review: signatures are recorded and shown, an organization may require them, a keyring checks them, and each install's exact set is pinned for reinstalls |
| No time limit on runs; `ssh-add` lifetime is a fixed 12 hours; subprocess timeouts end only the direct child | Fixed after review: templates take a time limit, keys stay loaded only that long (and five minutes), and every helper's timeout ends its whole process group |
| Without `$XDG_RUNTIME_DIR` the private folder is on disk | Fixed after review: runs with secrets are refused unless their folder is in memory |
| `/api/activity` and `/api/launch-of` record refusals on GET | Accepted, and capped after review: each person's refusals are listed up to five a minute; the rest are counted in one entry |
| A repository's own `ansible.cfg` applies to runs (it could set `log_path`) | Fixed after review: Antsible writes the configuration each run uses, keeping only reviewed settings; a test makes an ansible-core upgrade's new settings wait for review |
| Short secrets (under 4 characters) are not masked | Fixed after review: such secrets are refused when saved, and survey passwords must be 4 or more characters |
| LDAP timing for unknown users; setup code in the server log | Accepted: inherent to the method / by design |

## Section 12 checklist

- [x] Every rule marked Done is true in the code, or now says how it is built
- [x] Threat model reread: the run-isolation gap is the one that matters most
- [x] Vault: encryption and write-only API unchanged since their own review; handoff checked
- [x] Runner: no secret in argv or environment (checked with a real run and `/proc`), nothing left
- [x] Access: every route reviewed; refusals tested for the new rules
- [x] Network: Git argument handling and certificates hold; Galaxy signatures planned
- [x] Config: YAML limits, path traversal, links and editor permissions
- [x] Web: headers, CSP (one documented exception), sessions, CSRF, Host, error messages
- [x] Dependencies: none beyond ansible-core's own (cryptography, PyYAML); the editor bundle is pinned exactly and built without install scripts
- [x] The known gaps are stated in the product: the Config page tells every administrator (and the README will, with the documentation)
- [x] Findings written up, fixed or accepted with a reason
