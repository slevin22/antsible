# Credentials and credential types

A credential is a secret runs use: an SSH key, a password, a token. Its definition says what kind it
is and where its secret lives; the secret itself never appears in any config file.

![Where secrets go on their way to a run](secrets.svg)

## Making a credential

**New credential** on the Credentials page asks for a name, a kind, and where the secret is kept:

| Kept in | Written | Notes |
|---|---|---|
| Antsible's vault | (the default) | Set it on the Credentials page; it is sealed and never shown again |
| 1Password | `stored: op://Vault/Item/field` | Read once per run with the organization's service account |
| A file on the server | `stored: file:/path` | Instance administrators only |
| An environment variable | `stored: env:NAME` | Instance administrators only |

Secrets typed into the Credentials page go to the server once, are sealed at once, and are cleared
from the form. Changing a secret asks you to sign in again if your sign-in is old.

Tick credentials in the table to **Clone** or **Delete** several at once. A clone copies the
settings, never the secret: set each copy's secret. Deleting removes the stored secrets first.

## Built-in kinds

`ssh` (private key, passphrase, username), `password` (password, username), `become`
(password), `vault` (an Ansible Vault password) and `token`.

## Credential types

A **credential type** is a kind of your own, like AWX's credential types: the fields its credentials
hold, and what a run is given from them. **New…, Credential type** builds one; it is kept in
`credential-types/<name>.yml`. Tick types in the table to **Clone** or **Delete** them
together; built-in kinds can be neither, and a type a credential uses cannot be deleted.

```yaml
name: Example cloud
fields:
  endpoint:
    label: Endpoint
    secret: false
    required: true
  token:
    label: API token
    required: true
inject:
  files:
    config: |
      endpoint = {{ fields.endpoint }}
      token = {{ fields.token }}
  env:
    EXAMPLE_CONFIG: "{{ files.config }}"
  vars:
    example_token: "{{ fields.token }}"
```

Templates read `fields.<name>` and `files.<name>` only, in a sandbox. Environment variables
Ansible and Antsible depend on (`PATH`, `ANSIBLE_*`, `LD_*` and the like) cannot be set. Every
secret value handed over is masked in the log, however it was given.

On a credential's page, optional fields of its type are added with **Add a field**.

## Linking fields

Any field can be read from another credential instead: **Link…** beside a field opens a list of the
organization's other credentials and their fields to choose from. Change the secret in one place and
every credential linked to it follows. In the file, each field names another credential (the same
field of it) or a credential and its field:

```yaml
links:
  password: database-admin
  token: cloud.api_token
```

## SSH host keys

An `ssh` credential gives a run its key (in an agent of its own) and its username (`--user`), as
AWX's Machine credential does; `password` and `become` credentials give the rest.

Each organization keeps the SSH host keys its runs have met. The first time a run connects to a
host, its key is recorded; after that, a host offering a different key is refused, and the run
says it failed host-key verification (with **Forget its old key** beside the host in its log).
When you know why a key changed (the host was built again, say), open **Known hosts** at the foot
of the Credentials list and choose **Forget** beside the host: the next run records the key it
meets. Only the organization's administrators may forget a key. A project whose `ansible.cfg`
sets `host_key_checking = False` still connects without checking.

## 1Password

Antsible reads secrets kept in 1Password with a **service account**: a token that reads only the
vaults it is given, one per organization, so organizations never share 1Password access.

1. Have 1Password's `op` command on the server. The container image includes it. The packages
   recommend it (`1password-cli`), so it comes with them once 1Password's repository is added
   (see [Installing and running](install.md#1password)); it is in no distribution's own. The
   Credentials page, and **Server settings, Secret integrations**, say when it is missing.
2. In 1Password, make a service account with read access to the vaults holding your secrets, and
   copy its token (it starts with `ops_`).
3. On **Credentials**, choose **New…, Connect 1Password**, paste the token and choose **Connect**. The
   token is tried first, and the page says which vaults it reads; then the change to
   `credentials.yml` is shown for review, and on saving the token goes into Antsible's vault.
4. Make a credential with **Kept in: 1Password**, and choose its **Vault**, **Item** and
   **Field** from the lists, which fill in its reference (`op://Vault/Item/field`). Only names
   reach the page; a field's value never leaves the server.

Once the organization uses 1Password (its token credential is named, or a credential is kept
there), a 1Password card at the top of Credentials says whether it is connected. **Test** on it
checks the token still works; **Change token** replaces it. Values are read once per run, with a
cache of under a minute in memory.

### Where 1Password is switched on or off

The server's administrators decide whether 1Password is offered at all, under **Server settings,
Secret integrations** (see [Settings](settings.md#secret-integrations)); it is on unless switched
off. Each organization still connects its own account here. While it is switched off:

- **Connect 1Password**, the 1Password card and the **1Password** choice in **Kept in** are not
  shown (a credential already kept there keeps its choice);
- a credential kept in 1Password says **1Password switched off** in its row, linked to the switch
  for server administrators;
- a run or an inventory read that needs one stops with "1Password is switched off on this server
  (Server settings, Secret integrations)", and `op` is not asked.

Nothing is removed: switching it on again restores everything as it was.

As text, `credentials.yml` names the credential that holds the token:

```yaml
onepassword:
  token: onepassword-token
```

## Short secrets

A secret field must be 4 characters or more: the run log hides each secret wherever it appears,
and a shorter one could not be hidden without hiding ordinary words. A secret that turns out to
be part of a host name is saved with a warning that it is probably easy to guess.
