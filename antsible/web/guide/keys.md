# Keys and key types

A key is a credential. Its definition says what kind it is and where its secret lives; the
secret itself never appears in any config file.

![Where secrets go on their way to a run](secrets.svg)

## Making a key

**New key** on the Keys page asks for a name, a kind, and where the secret is kept:

| Kept in | Written | Notes |
|---|---|---|
| Antsible's vault | (the default) | Set it on the Keys page; it is sealed and never shown again |
| 1Password | `stored: op://Vault/Item/field` | Read once per run with the organization's service account |
| A file on the server | `stored: file:/path` | Instance administrators only |
| An environment variable | `stored: env:NAME` | Instance administrators only |

Secrets typed into the Keys page go to the server once, are sealed at once, and are cleared from
the form. Changing a secret asks you to sign in again if your sign-in is old.

## Built-in kinds

`ssh` (private key, passphrase, username), `password` (password, username), `become`
(password), `vault` (an Ansible Vault password) and `token`.

## Key types

A **key type** is a kind of your own, like AWX's credential types: the fields its keys hold, and
what a run is given from them. **New…, Key type** builds one; it is kept in `key-types/<name>.yml`.

```yaml
name: Example cloud
fields:
  endpoint: { label: Endpoint, secret: false, required: true }
  token:    { label: API token, required: true }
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

On a key's page, optional fields of its type are added with **Add a field**.

## Linking fields

Any field can be read from another key instead: **Link…** beside a field opens a list of the
organization's other keys and their fields to choose from. Change the secret in one place and
every key linked to it follows. In the file: `links: { password: database-admin }` (the same
field) or `links: { token: cloud.api_token }`.

## 1Password

Name the key that holds the organization's service-account token in `keys.yml`:

```yaml
onepassword:
  token: op-token
```

## Short secrets

A secret field must be 4 characters or more: the run log hides each secret wherever it appears,
and a shorter one could not be hidden without hiding ordinary words. A secret that turns out to
be part of a host name is saved with a warning that it is probably easy to guess.
