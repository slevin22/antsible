# Antsible development security

How Antsible keeps credentials and everything else safe, written before the code that needs it.
Every change that touches secrets, sign-in, access, running processes or fetching from the
network is checked against this file. A full **security audit** against it comes before the
first version is called final (section 12).

Version 0.1, 2026-12-02. Research for this version is listed in section 13. Each rule is marked
**Done** (in the code now), **Milestone n** (built in that milestone of the plan), or **Later**.

---

## 1. What we protect, and from whom

### 1.1 Assets, most valuable first

1. **Credentials** Antsible holds or can fetch: SSH private keys, become passwords, Ansible Vault
   passwords, API tokens, and the tokens that unlock outside secret managers (1Password and
   others). One of these is often the key to a whole fleet.
2. **The master key and organization keys** that protect them.
3. **The ability to run playbooks**, which is code execution on every managed host and on the
   Antsible server itself.
4. **Config files**, which decide who may do what.
5. **Run output and facts**, which may hold secrets a playbook printed.
6. **The activity log**, which is the record of who did what.

### 1.2 Who might attack

| Actor | Can | Must not be able to |
|---|---|---|
| Anyone on the network | Reach the sign-in page | Read anything, run anything, guess sessions |
| A signed-in person | Use what their grants allow | Exceed their grants, by URL, API, forged form, or crafted launch values |
| A member of another organization | Use their own organization | See, name or use anything in this one |
| An instance administrator | Everything in every organization, as an organization administrator there (they may already change every organization's files and the sign-in settings) | Act through an API token beyond that token's own grants |
| A playbook, role or collection author | Run code during a run they are part of | Read the vault, the master key, other runs' secrets, or other organizations' files |
| Someone with a copy of the disk or a backup | Read files at rest | Decrypt any secret |
| A local user on the server who is not root | Use the machine | Read secrets from process lists, environments or temporary files |
| Root on the running server | Everything | (Out of scope: root can read process memory. We limit how long secrets sit there.) |

### 1.3 Principles

- **Deny by default.** Nothing is allowed until a rule allows it. If a check cannot be made, the
  answer is no.
- **One place for each security decision:** one access check, one secret store interface, one
  module that starts processes, one module that fetches from the network.
- **Secrets are write-only.** Once saved, a secret is never shown again to anyone, through any
  page or API. It can be replaced, tested or removed.
- **Secrets live as short a time as possible in plain form,** and never in argv, environment
  variables, logs, run output, URLs, config files or the browser.
- **Use well-known libraries for cryptography.** We choose and combine primitives from
  `cryptography`; we never write them.
- **Say plainly what is not protected,** in this file and in the product.

---

## 2. Antsible's own vault

**Milestone 2.** The first place secrets live. Design below; any change to it updates this
section first. **Done:** sealing, envelope encryption, associated data, the store, and master
keys from a systemd credential or key file (`vault/`, tested in `tests/test_vault.py`, including
swapped ciphertexts, copied databases, other master keys and tampering). **Still to do:** the
passphrase option, rotation commands, and the write-only API (2.4).

### 2.1 Encryption at rest

- **Algorithm:** AES-256-GCM (`cryptography`'s `AESGCM`), a 96-bit random nonce from
  `os.urandom` for every encryption, and the full 128-bit tag. This is what OWASP's Secrets
  Management and Cryptographic Storage cheat sheets recommend, and what ASVS 5.0 11.3.2 to
  11.3.4 require (approved authenticated encryption, no nonce reuse).
- **Envelope encryption,** three layers:
  1. Each **secret version** is encrypted with its own random 256-bit **data key**.
  2. Each data key is wrapped (AES-256-GCM) by its **organization key**.
  3. Each organization key is wrapped by the **master key**.

  So a random nonce under any one key is used only a handful of times, far inside NIST
  SP 800-38D's limit of 2^32 random-nonce encryptions per key. Deleting an organization's key
  makes all of its secrets unreadable at once (crypto-erasure).
- **Associated data binds every ciphertext to its place.** The associated data is a canonical
  encoding of `(format version, organization, key name, field, secret version, wrapping key
  id)`. A ciphertext copied into another row, field or organization fails to decrypt. AWX was
  reported vulnerable for lacking this: ciphertexts could be replayed between fields of the
  same object (CVE-2026-84686).
- **Key ids on everything:** each wrapped key and ciphertext records the id of the key that
  wrapped it, so keys can be rotated without guessing.
- **Storage:** one SQLite file per organization in its state folder, mode 0600, in a folder
  only the service user can open (0700), with write-ahead logging. Rows hold metadata (name,
  kind, field names, who set it, when, version) beside the ciphertext. No plain secret, and no
  hash of one (which would allow guessing weak passwords offline), is ever written to it.
  Replacing a secret deletes the old version.
- **Nonce-misuse-resistant mode** (`AESGCMSIV`) is not needed with fresh random nonces and
  per-version data keys, so it is not used; it also depends on the OpenSSL build.

### 2.2 Where the master key lives

Antsible looks for the master key in this order and uses the first it finds. The Config page and
the server log say which one is in use.

1. **systemd encrypted credential** (recommended). Encrypted with
   `systemd-creds encrypt --with-key=host+tpm2` and loaded with `LoadCredentialEncrypted=`; the
   service reads it from `$CREDENTIALS_DIRECTORY`, which is unswappable, readable only by the
   service, and not inherited by child processes. The sealed file is `/etc/antsible-sealed/
   master-key.cred`, in a folder owned by root (0750 `root:antsible`), not in the config folder,
   which the service's user owns and could swap for a link. It decrypts only on this machine (TPM plus
   the host secret), so a stolen disk or backup holds nothing usable, and the service still
   restarts unattended. Without a TPM, `--with-key=host` gives the same handling with weaker
   binding.
2. **A key file outside the state folder,** for example `/etc/antsible-sealed/master.key`, mode 0400,
   owned by root and readable by the service through its group or `LoadCredential=`. Simple
   and unattended, but anyone with root or a full disk image has it. Keep it out of the config
   folder (the service's user owns and can write it), a repository, and environment variables. Antsible refuses a key file that every
   user can read. The default path is `/etc/antsible/master.key` (`DEFAULT_KEY_FILE`), inside
   the config folder, which is the weaker place; point `--master-key` at a root-owned folder
   instead. `python3 -m antsible make-master-key [path]` creates one (0400,
   never overwriting).
3. **A passphrase entered at start** (optional, for high-security installs). The master key is
   derived with Argon2id (`cryptography` 44.0 and later) using a random 16-byte salt and RFC
   9106's second recommended setting: 64 MiB memory, 3 passes, 4 lanes, 32-byte output. Until
   an administrator unlocks it after each restart, nothing that needs a secret can run, and
   Home says so.

Later, a **key management service** (HashiCorp Vault or OpenBao Transit, or a cloud KMS) can
hold the master key so that it never enters Antsible's memory at all; its own access token is
then the thing kept by option 1.

**The web-facing code never reads the key file directly.** One module loads the master key at
start, and only the vault module can ask it to wrap or unwrap. Semaphore UI's CVE-2026-73294
showed why: a command injection in its Git handling exposed the encryption key from readable
config, and with it every project's secrets.

### 2.3 Rotation

- **Master key:** re-wrap each organization key under the new master key. This is cheap and
  touches no secret. A command does it, with the old key still loaded.
- **Organization key:** re-wrap that organization's data keys.
- **A secret's data key:** replaced every time the secret is changed, since each version gets a
  new one.
- **After suspected compromise:** rotate the master and organization keys and also **change the
  credentials themselves** at their source, since an attacker may already hold them in plain
  form. The Credentials page lists every credential with when it was last changed.
- Retired keys are kept only as long as backups made with them, then destroyed. Rotation is
  tested in the test suite before it is ever needed (OWASP Key Management).

### 2.4 The write-only interface

- The browser sends a secret once, over HTTPS, in the body of a POST. The server encrypts it
  and keeps only metadata.
- Reads return the metadata and a placeholder, never the value. Sending the placeholder back
  means "unchanged".
- **There is no endpoint that returns a secret.** The only code that decrypts one is the code
  that hands it to a run or to a credential's Test action.
- Saving or changing a secret no longer asks for a fresh sign-in (removed by decision on
  2026-12-03; an unused sign-in ends after two hours). An API token changes one only when made
  at edit level or above.
- Every create, change, test, use in a run, failed use and deletion is written to the activity
  log with who, when, which credential, and which run. The value is never logged.
- Every vault endpoint checks access itself, for reads as well as writes. Semaphore UI's
  CVE-2026-91994 let low-privilege users read secrets because read requests skipped the check.

### 2.5 Secrets in memory

Python cannot reliably wipe memory: `str` and `bytes` are copied freely and never overwritten.
So, as best effort:

- Decrypt as late as possible, into `bytearray`, and overwrite it when done.
- Never put a secret in an exception message, a repr, a log call, or a cached object.
- The server process sets `PR_SET_DUMPABLE` to 0 and `RLIMIT_CORE` to 0 at start, so it leaves
  no core dumps and cannot be attached to by other processes of the same user. Under systemd,
  `LimitCORE=0` as well (the shipped unit sets it, with `ProtectHome=yes`). `NoNewPrivileges=`,
  `RestrictSUIDSGID=` and `RestrictAddressFamilies=` stay off: the first would stop `become`, and
  the seccomp filters of the other two stopped rootless Podman's `newuidmap` inside an LXC, so
  environments could not be built.
- The README recommends encrypted swap or no swap on the server.

---

## 3. Handing secrets to a run

**Milestone 2.** The runner is the only module that starts `ansible-playbook`, and the only one
that receives decrypted secrets.

- **Never on the command line or in the environment.** `/proc/<pid>/cmdline` is readable by
  every user, and `/proc/<pid>/environ` by the same user; the environment is also inherited by
  every module and callback the run starts.
- **Short secrets and host names:** the log hides known secrets of 4 characters or more, so a
  credential field or survey password shorter than that is refused. Host names in the log's host
  fields are shown in full, since inventories already show them, unless a whole name equals a
  secret; in free text every secret is hidden wherever it appears. A secret saved that is part of a
  host name is kept with a warning that it is probably easy to guess (which host is never said).
  (Due a review of its own for flaws; see the review decisions.)
- **Guessing by the mask** (`probes.py`): values a person types are checked against the secrets
  their run would mask, in every form the redactor masks (as typed, base64, URL and JSON
  escapes); a hit is refused and logged, and three in a day pause the person. Misses are limited
  by an hourly budget of 20,000 characters checked per person and organization, and previewing
  values other than a template's own needs `template.launch`. The run itself checks the names
  of the launcher's typed values (passed as `ANTSIBLE_TYPED_VARIABLES`, never the values) and
  the limit against every secret it learns before it learns the typed values, and writes only
  a count; the runner then counts a probe for that person.
- **The project's `ansible.cfg`:** Ansible reads only a configuration Antsible writes into the
  run's private folder (`ANSIBLE_CONFIG`), holding the repository's settings that are on a
  reviewed allowlist (`running/ansible_cfg.py`). Settings that write files (`log_path`, caches),
  load code from paths, run local commands (`ssh_args`), prompt, or weaken certificate checks are
  dropped and named on the template; an organization's administrators may allow one for a
  project by name. Every setting ansible-core 2.16 to 2.21 knows is listed as allowed or
  refused, and a test fails on any new one, so an upgrade cannot add an unreviewed setting.
- **Per-run private folder:** each run gets a folder under `$XDG_RUNTIME_DIR` (tmpfs), mode
  0700, removed when the run ends, whatever its outcome. A run, preview or inventory read that
  needs secrets is refused when that folder would not be in memory (the mount table decides),
  saying how to fix it.
- **Saved inventories:** each read keeps its source's whole listing (`ansible-inventory --list
  --export`, variables included) in the state folder, mode 0600 under 0700 folders, for runs to
  use instead of reading the source again. It holds what the source gave, which the inventory
  page already shows (but for variables that look like secrets); plugin credentials are never in
  it; vault-encrypted values stay encrypted; and values Ansible marked unsafe stay marked
  (`!unsafe`), so a host name or tag a cloud API returns is never run as a template. A filtered
  inventory is written the same way.
- **SSH host keys:** each organization has one `known_hosts` in the state folder (0600), which
  its runs use with `StrictHostKeyChecking=accept-new` (through `ANSIBLE_SSH_COMMON_ARGS`, which
  a project's `ansible.cfg` may not set): a host's key is recorded the first time and a changed
  key is refused. A run never has the organization's file: it is given a copy in its private
  folder, and when it ends the server takes from the copy only host keys for names and key
  types not recorded yet, so a playbook can neither remove nor replace a recorded key, and the
  server reads and writes the file refusing links. Forgetting a key, which lets the next one
  in, is for the organization's administrators and goes into its activity log.
- **SSH keys:** a separate `ssh-agent` for each run, its socket in that folder; the key is added
  through `ssh-add -` on standard input with a lifetime no longer than the run's time limit;
  the agent is killed when the run ends. ansible-core 2.19 and later can be pointed at it with
  `ANSIBLE_SSH_AGENT`; older versions with `SSH_AUTH_SOCK` (a path, not a secret).
- **Ansible Vault passwords (done, 2026-12-03):** a named pipe (FIFO, 0600) in the run's
  private folder, passed as `--vault-password-file`. A thread gives the password to the first
  reader (Ansible, as it starts), then removes the pipe; it gives up when the run ends unread.
  The password is never a file, not even in memory, and a second read finds nothing.
- **Become passwords and secret variables (done, 2026-12-03):** a vars file in the run's private
  folder, mode 0600, passed with `-e @file` (Ansible accepts only a regular file there), shredded as
  soon as the run's first play starts (Ansible has read it by then), or at the latest when the run
  ends. Credential types may still hand secrets over in environment variables or files; those stay
  in the run's 0700 private folder (in memory) until it ends, and are shredded then.
- **Child processes** inherit `RLIMIT_CORE=0`.
- **Output redaction:** every secret value handed to a run is also given to the callback
  plugin's redactor (which already hides `no_log` results, secret-looking keys and known vault
  values; **Done**), so a playbook that prints it is masked in the stored events and logs.
- **Launch values cannot change how Ansible connects.** Survey answers and launch variables may
  not set connection or privilege variables (`ansible_connection`, `ansible_ssh_*`,
  `ansible_*_args`, `ansible_become_*`, `ansible_python_interpreter`, and similar) unless the
  template's file explicitly allows a named variable. Semaphore UI had remote code execution
  through exactly this (`ansible_ssh_common_args` with a ProxyCommand).
- **Values handed on between workflow steps (2026-12-05).** What a step's playbook gives with
  `set_stats` is read from the end of its own run's events (masked like the rest, at most the
  last 1 MiB read) and handed on as extra variables to later steps, including those of a
  workflow it runs. It reaches only a template that already lets variables be set at launch:
  a playbook's output never changes what a template's author locked. Names must be plain
  variable names, never `ansible_` or `antsible_` ones, a masked value is never handed on, and
  the whole is held to the 32 KiB limit for launch variables; `Runner.launch` still refuses
  connection variables, and every string goes to Ansible as `!unsafe`, so none is templated.
- **Someone who may edit a template may give extra variables at launch (2026-12-05)**, even
  where its file does not let others: they could open them in the file anyway. The server
  checks `config.edit` on every launch (a token's own level and cap apply), and connection
  variables stay refused.
- **Arguments are lists.** `subprocess` is always called with a list, never `shell=True`. Values
  that come from config or people are placed after `--` where the command accepts it, and
  values starting with `-` are refused where they would be read as options.

---

## 4. Outside secret managers

**1Password: Milestone 5. Others: Later.** Every manager sits behind one interface: given a
credential's reference, return the secret for one run. Nothing else in Antsible knows which manager
is in use.

### 4.1 1Password

- **Service accounts** first (no extra infrastructure); **1Password Connect** as an option for
  heavy use, since Connect has no rate limits.
- A credential stores a **secret reference**, `op://vault/item/field` (and `?ssh-format=openssh` for
  SSH keys), never the value.
- The **service account token** is itself a secret in Antsible's vault, one per organization,
  so organizations never share 1Password access. Its vault access is fixed when it is created
  in 1Password, so the guide tells administrators to grant only the vaults that organization
  needs.
- Secrets are fetched **once per run**, at its start, and kept only for that run. A short
  in-memory cache (under a minute) may be used to stay inside rate limits when many runs start
  together; never written to disk.
- **Rate limits** (service accounts): 1,000 to 10,000 reads per hour per token, and a daily
  limit per account, depending on plan. The Credentials page shows recent use, and a run that hits a
  limit fails with that reason in plain words.
- **Client:** the official `onepassword-sdk` for Python (0.x, so pinned exactly and read before
  each update) or the `op` command; chosen when built.

### 4.2 Others, in order

1. HashiCorp Vault and OpenBao (KV v2; AppRole or JWT sign-in)
2. AWS Secrets Manager
3. Azure Key Vault
4. Google Secret Manager
5. Bitwarden Secrets Manager
6. CyberArk Conjur
7. Delinea Secret Server
8. Infisical
9. Keeper Secrets Manager
10. SOPS with age, for secrets kept encrypted in a project's repository

Each has an Ansible lookup plugin too; Antsible resolves secrets itself so that they reach the
run through section 3, rather than leaving playbooks to fetch them with credentials of their
own.

---

## 5. Organizations

**Milestone 1.**

- Every lookup of config, state, vault, runs and activity takes an organization; there is no
  function that searches across them, so code cannot leak by forgetting a filter. (**Done** for
  config, runs and activity.)
- Names, search, links and errors never reveal that another organization or its objects exist.
- **Known gap, critical (audit, 2026-12-03):** a playbook can read anything the service user
  can, which includes the master key: a key file, and also the decrypted copy of a systemd
  credential under `/run/credentials/<unit>/`, which systemd makes readable to the service's own
  user (corrected 2026-12-03; an earlier note here said runs could not read it). Credentials still
  keep the key encrypted at rest and from other users, so prefer them (`deploy/antsible.service`),
  but only separating runs (containers, without that folder) closes the gap.
- **Runs in containers (done, 2026-12-03):** with Podman, every run, preview and inventory read
  runs in a container of its project's environment that mounts only what that command needs,
  each at its own path: its private folder and run folder (read-write), its project's files,
  the library, inventories and Antsible's plugins (read-only). Other runs, other organizations,
  the state folder, the vault and its master key (a key file or `/run/credentials`) are not
  mounted. Containers run with `--cap-drop all`, `no-new-privileges`, `--userns=keep-id`
  (rootless) and a process limit where the cgroup controller is available, and are removed
  when the command ends. A run whose environment is not built is refused, never run outside a
  container.
- **Without Podman** runs are plain processes of the service user, as before: a playbook can read
  what that user can, the master key included. The server logs this when it starts, and the
  Configurations page tells administrators. It can also write another run's events, and so the
  `set_stats` values that run hands on to its workflow's later steps (in any organization):
  another reason a shared server needs Podman.

---

## 6. Signing in, sessions and access

| Rule | Status |
|---|---|
| Sign-in through PAM, LDAP or OIDC | Done |
| Local accounts: kept in the server's state (never config), scrypt N=2^17 r=8 p=1 with a salt each, NIST SP 800-63B rules (15+ characters, no composition rules, common and username-based refused) | Done |
| Temporary passwords must be changed before anything else; reset links single-use, 30 minutes, stored as SHA-256, in the URL fragment; forgot-password replies and takes the same time either way | Done |
| A stored secret (SMTP, LDAP, OIDC) is dropped when its server, URL or issuer changes | Done |
| OIDC: authorization code with PKCE (S256), exact redirects, `state` and `nonce`, fixed algorithms | Done |
| Session tokens 256 random bits, stored only as SHA-256 hashes, new one at each sign-in, ended on the server at sign-out | Done |
| Sessions end after a fixed time (8 hours by default, set in Settings) | Done |
| Sessions also end after a period without use | Done: 2 hours by default (`idle_minutes`, 0 for none); an open page that refreshes itself counts as use |
| Session cookie `HttpOnly`, `SameSite=Lax`, `Path=/`; `__Host-` prefix and `Secure` over HTTPS | Done |
| Same reply whether or not an account exists; attempts limited per account and per address (10 in 5 minutes) | Done |
| Same timing whether or not an account exists | Done: local accounts hash a stand-in for unknown names; LDAP sign-ins are padded to at least one second, whatever their outcome |
| Every change checks the `Origin` and a header a foreign page cannot set | Done |
| GET never changes anything | Done |
| One access check, `can(person, level, object)`, on every request that touches an organization's data, refusing by default | Done |
| A run or file someone may not see answers exactly like one that does not exist | Done |
| Tests prove refusals: signed out, not a member, too low a level, another organization's object | Done: every route is listed with the level it needs (`READS` and `CHANGES` in `server.py`), and `tests/test_route_access.py` walks each against a running server signed out, as a non-member, and as a viewer, runner, editor and organization administrator; reads about one run, workflow run, host or config version are asked about real ones, and an address that is not a webhook is answered before its body is read |
| Signing in again before changing secrets, grants or sign-in settings | Removed by decision (2026-12-03): asking for a sign-in within 15 minutes got in the way more than it protected, given idle sign-out after 2 hours. API tokens still cannot make tokens or webhook secrets, change `org.yml` (members and grants), change sign-in settings or accounts, or delete an organization; a token changes a credential's secret only at edit level or above |
| A new session when a person's access changes | Partly: every change is checked against the rules as they are now, and a changed or reset password ends the account's other sessions |
| Requests must name this server (an IP address, its own names, or the public address), against DNS rebinding | Done |
| API tokens: hashed, scoped to one organization and a level no higher than their person's, never acting through a group; refused while the person no longer passes the access rules or their local account is off or gone; removed when they are signed out everywhere or their password is reset; a token that does not work gets 401 | Done |

---

## 7. Config files and the editor

- **YAML is read safely** (**Done** in the config loader): safe loading only, no anchors or
  aliases (a few lines can otherwise expand to gigabytes), no merge keys, no tags, no repeated
  keys, files up to 256 KiB, nesting up to 32 levels. YAML 1.2 booleans only, so `on`, `no` and
  `yes` stay text.
- **No secrets in config.** The schema has no field that holds a secret value; credentials only name
  where a secret lives. The loader refuses known secret shapes (private key headers, tokens)
  in any field. (Milestone 2.)
- **Paths come from names, never from requests.** Organization and project folders must match
  `[a-z0-9][a-z0-9-]{0,62}`; the editor resolves the target, requires it to be inside the
  config folder, refuses links, and writes through a temporary file and rename. (Milestone 3.)
- **Editing config is powerful.** A grant can give anyone anything, and a template can run any
  playbook. Editing `org.yml` needs `admin`; editing a template, workflow or schedule needs
  `edit` on it, and saving one needs `run` on everything it would start: each template a step
  runs and, for a step that runs another workflow (2026-12-05), `run` on that workflow. A
  workflow's steps run as whoever launched it, so this check when it is saved is what keeps a
  workflow from reaching what its writer may not. Workflows that run workflows never loop, nest
  at most five deep, and one launch may lead to at most 50 workflow runs.
- **Resuming a workflow run (2026-12-05)** is for whoever started it or someone who may edit
  the workflow. It keeps steps that went well and still do what they did, never an approval
  (whoever resumes is asked again), and never its passwords, which were never kept.
- **An invalid file never replaces a valid one** (**Done**): each organization keeps its last
  good config.
- **`{{ }}` and workflow conditions** are worked out in Jinja's immutable sandbox, which is also
  capped in size, because anyone in an organization can have an expression worked out (the
  preview beside a field): no number over 4096 bits (`**`, `*`), no text over 10,000
  characters or list over 1,000 items (`*`, `%`, widths and counts given to filters and
  methods), no `lipsum`, and expressions of at most 500 characters.

---

## 8. Fetching from the network

**Milestone 2** (Git), **Milestone 5** (Galaxy), **Done 2026-12-03** (webhooks, through
`fetcher.py`), survey URLs next.

- One module makes all outgoing requests and starts all `git` commands.
- **Git:** only `https://` and `ssh://` (or `git@host:`) addresses; never `file://`, `ext::` or
  others (`-c protocol.allow=never` with `https` and `ssh` allowed). Addresses and branch names
  are validated by pattern and passed after `--`. Git runs with `GIT_TERMINAL_PROMPT=0`, a time
  limit, and no hooks (`-c core.hooksPath=/dev/null`). Semaphore UI's CVE-2026-73294 was an
  `--upload-pack` option injected through a repository address.
- **Links in repositories stay inside them.** Checkouts are made with `core.symlinks=false`, so a
  committed link is a plain file naming its target. For folders on the server, whose links are
  real, a playbook, playbook folder, layout path or `ansible.cfg` reached through a link that
  leaves the repository is not listed, read or used; layout paths with `..` are ignored. So a
  repository cannot read another organization's checkout or any file the server can.
- **Server-side request forgery:** an address a person supplies (survey option URLs, Galaxy servers)
  is resolved, every resolved address must be globally routable (so no private, shared
  100.64.0.0/10, loopback, link-local or cloud-metadata address), the connection is made to the
  checked address, and redirects are not followed. An administrator may allow named internal hosts.
  Where a token credential goes with the request (survey option URLs, webhook steps), the host is
  written in the config: `{{ }}` may fill in only the path and query, so the person launching cannot
  send the token elsewhere.
- **Certificates are always verified.** There is no setting to turn verification off.
- **Galaxy:** each install records the exact version of everything it put in place, and a
  reinstall installs exactly that set with `--no-deps`. Whether Galaxy has a signature for a
  version is recorded and shown ("Unsigned"); `require_signatures: true` in `library.yml` refuses
  unsigned versions; with `galaxy_keyring` in `instance.yml`, installs pass `--keyring` (and
  `--required-valid-signature-count +1` when signatures are required), so Galaxy's signatures
  are checked, and `GALAXY_DISABLE_GPG_VERIFY` is never set. (**Done**, 2026-12-03.) Adding
  to the library needs `admin` in the organization, shows every dependency it pulls in, and is
  logged. Roles and collections run as code during runs, so the library is treated as part of
  the codebase.
- **Credential types cannot change how the run finds code or what it trusts.** The environment a
  credential type sets may not name the run's own variables (`PATH`, `HOME`, `ANSIBLE_*`, `PYTHON*`,
  `LD_*`), nor those that make a shell, the C library or a tool load code (`BASH_ENV`, `ENV`,
  `GCONV_PATH`, `NODE_OPTIONS`, Perl and Ruby library paths, `GIT_*`), nor certificate bundles and
  resolver settings. Reading an inventory in a container sees only the projects its sources are in.

---

## 9. The web layer

| Rule | Status |
|---|---|
| Content Security Policy with no inline script or style, `frame-ancestors 'none'`, `base-uri 'none'` | Done, with one exception: the nine pages that can open the code editor (Launch, Projects, Inventory, Credentials, Schedules, People, Library, Configurations, Server settings) allow style *attributes* (`style-src-attr 'unsafe-inline'`) and `<style>` only with a per-response nonce. No page uses `innerHTML`. |
| `nosniff` and `no-referrer` on every response; `no-store` on every response but the pages' own scripts, styles and fonts (nothing private; kept with `no-cache`, so always asked again) and pages without run data or a nonce; HSTS when serving HTTPS | Done |
| Page changes through `textContent` and DOM methods only; task output is untrusted text | Done |
| Static files served from a list found at start; no request names a path | Done |
| Request bodies limited in size; idle connections closed | Done |
| Errors shown to people carry no stack, path or version | Done |
| `Cross-Origin-Opener-Policy`, `Cross-Origin-Resource-Policy`, `Permissions-Policy` headers | Done |
| API errors as `application/problem+json` | Done: every refusal, from one place (`problems.py`), with a fixed `code` and a Guide link where one helps; `error` repeats the detail for the pages |
| Rate limits on launches, vault writes and survey option fetches | Done: sign-in attempts (10 in 5 minutes per account and address); values checked against secrets (20,000 characters an hour per person and organization); one launch per webhook every 5 seconds; survey options from a URL or command kept briefly rather than fetched on each ask; 30 launches and 20 vault writes per person and organization in any ten minutes (`limits.py`, in memory) |
| Webhook calls | Done: signatures and tokens compared in constant time as bytes; each delivery (by its provider's id, or its body) answered once, so a replayed call launches nothing; launches use defaults only and refuse when a survey needs answers |
| Uploaded files | Done: up to 1 GiB each and 20 GiB per organization, and never when the disk would keep less than 1 GiB free; names and versions must match their rules whole |

---

## 10. Logging and the activity log

- **Activity log** (Done for config changes and refusals; launches, vault use and sign-ins as
  they are built): append-only, one per organization, JSON lines with UTC time,
  who, what, which object, outcome and request id. Records sign-ins, refusals, config loads and
  their problems, launches, cancels, vault changes and every use of a secret. Values never
  include secrets; line breaks in values are escaped by the JSON encoding.
- **Server log:** to standard output, no secrets, no session tokens, no request bodies.
- **Run output:** redacted by the callback plugin before it is written, and stored in a folder
  per run that only the service user can open (0700); the ordered log file is 0600 (**Done**).

---

## 11. Development practice

- Dependencies are pinned exactly in `pyproject.toml`, added only after checking they are
  needed, maintained and correctly named, and updated in their own commits after reading the
  release notes. Antsible's server relies on `cryptography` and `PyYAML`, both already installed
  wherever ansible-core is.
- Ruff runs with the `S` (Bandit) rules, and mypy on all source.
- **Security has tests:** refusals, escaping, cross-site requests, limits, headers, YAML
  refusals, path checks, and the vault's binding of ciphertexts to their place.
- **A secret scanner** runs before each commit once one is chosen and installed (needs a
  download, so it waits for approval). Until then, review staged diffs by eye.
- Every change that touches sections 2 to 8 updates this file in the same commit.

---

## 12. Audit before the first version

Before the first version is called final, Antsible gets a full audit against this file:

- [ ] Every rule marked Done or with a milestone that has shipped is true in the code
- [ ] Threat model (section 1) reread against what was actually built
- [ ] Vault: encryption, associated data, key loading, rotation, write-only API, logging
- [ ] Runner: no secret in argv, environment, logs or leftover files, checked with a real run
      and `/proc`
- [ ] Access: every route checked, refusal tests for each, organization isolation tested
- [ ] Network: Git argument injection, SSRF, certificate checks
- [ ] Config: YAML refusals, path traversal, editor permissions
- [ ] Web: headers, CSP, sessions, CSRF, error messages
- [ ] Dependencies: known vulnerabilities, pins, licenses
- [ ] The known gaps (section 5) are still stated plainly in the product
- [ ] Findings written up, fixed or accepted with a reason

---

## 13. Sources

Researched 2026-12-02. Some pages were read only in part; CVE details are as the linked records
describe them.

- OWASP Cheat Sheet Series: [Secrets Management](https://cheatsheetseries.owasp.org/cheatsheets/Secrets_Management_Cheat_Sheet.html),
  [Cryptographic Storage](https://cheatsheetseries.owasp.org/cheatsheets/Cryptographic_Storage_Cheat_Sheet.html),
  [Password Storage](https://cheatsheetseries.owasp.org/cheatsheets/Password_Storage_Cheat_Sheet.html),
  [Logging](https://cheatsheetseries.owasp.org/cheatsheets/Logging_Cheat_Sheet.html)
- [OWASP ASVS 5.0](https://github.com/OWASP/ASVS/tree/master/5.0/en): V7 Session Management,
  V8 Authorization, V11 Cryptography, V13 Configuration (13.3 Secret Management), V14 Data
  Protection, V16 Security Logging
- NIST [SP 800-38D](https://csrc.nist.gov/pubs/sp/800/38/d/r1/iprd) (GCM),
  [SP 800-132](https://csrc.nist.gov/pubs/sp/800/132/final) (password-based key derivation),
  SP 800-57 (key management)
- [RFC 9106](https://datatracker.ietf.org/doc/html/rfc9106) (Argon2)
- `cryptography`: [authenticated encryption](https://cryptography.io/en/latest/hazmat/primitives/aead/),
  [key derivation](https://cryptography.io/en/latest/hazmat/primitives/key-derivation-functions/),
  [Fernet](https://cryptography.io/en/latest/fernet/)
- systemd: [Credentials](https://systemd.io/CREDENTIALS/),
  [systemd-creds](https://www.freedesktop.org/software/systemd/man/latest/systemd-creds.html)
- Linux man pages: [proc_pid_environ(5)](https://man7.org/linux/man-pages/man5/proc_pid_environ.5.html),
  [PR_SET_DUMPABLE](https://man7.org/linux/man-pages/man2/PR_SET_DUMPABLE.2const.html)
- Ansible: [vault password clients](https://docs.ansible.com/ansible/latest/vault_guide/vault_managing_passwords.html),
  [configuration settings](https://docs.ansible.com/ansible-core/devel/reference_appendices/config.html),
  [verifying collections](https://docs.ansible.com/ansible/latest/collections_guide/collections_verifying.html),
  [lookup plugin index](https://docs.ansible.com/ansible/latest/collections/index_lookup.html)
- 1Password: [Secrets Automation](https://www.1password.dev/secrets-automation/),
  [service account rate limits](https://www.1password.dev/service-accounts/rate-limits/),
  [service account security](https://www.1password.dev/service-accounts/security/),
  [secret reference syntax](https://www.1password.dev/cli/secret-reference-syntax/),
  [onepassword-sdk on PyPI](https://pypi.org/project/onepassword-sdk/)
- Incidents in similar tools: AWX CVE-2026-84686
  ([Red Hat Bugzilla](https://bugzilla.redhat.com/show_bug.cgi?id=2527140)); Semaphore UI
  CVE-2026-73294 ([advisory](https://github.com/semaphoreui/semaphore/security/advisories/GHSA-xp7j-h7jc-4w8p)),
  CVE-2026-91994 ([OSV](https://osv.dev/vulnerability/CVE-2026-91994)), and remote code
  execution through variable overrides ([VulnCheck](https://www.vulncheck.com/advisories/semaphore-ui-through-2.19.16-rce-via-task-environment-ansible-variable-override))
- Project standards: `Web development standards.md` section 6 and `CODING_STANDARDS.md`
  section 10, in `3 Resources/Claude Standards`
