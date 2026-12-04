# Signing in and accounts

Sign-in is set under **Server settings, Sign-in methods**. Antsible can use system accounts (PAM), a
directory (LDAP or Active Directory), single sign-on (OpenID Connect), and its own **local
accounts**. Step-by-step setup for each identity provider is in [Setting up sign-in](sign-in-setup.md).

## Who may sign in

**Server settings, Access** has two lists of rules: who may view, and who may change settings (instance
administrators). A rule is `method:name`, `method:@group`, or `method:*`.

## How long a sign-in lasts

A sign-in lasts 8 hours, and ends sooner when the browser goes unused for 2 hours (an open page that
refreshes itself counts as use); both are set under **Server settings, Access**. API tokens cannot
make tokens or webhook secrets, change an organization's members and grants, or change sign-in
settings and accounts; those are for people.

One person may launch at most 30 runs, and change secrets at most 20 times, in any ten minutes
in one organization.

## Local accounts

The first administrator is made with the setup code ([Setting up sign-in](sign-in-setup.md)).
After that, administrators make accounts under **People, Accounts**, each with its password.
Add `local:*` (or `local:name`) to an access rule, and the person to an organization's members.

- **Must choose their own at the next sign-in** makes the password a temporary one.
- **Administrator** adds the account's own rule (`local:name`) to Administrators under
  **Server settings, Access**, or takes it away. An account that is an administrator through another rule shows it,
  greyed; change that rule under **Server settings, Access**. Nobody takes away their own
  administrator rights; another administrator does.
- **Edit** changes the name, email, password, administrator rights and whether the account may
  sign in. Leave **New password** empty to keep the current one.

- Passwords are at least 15 characters; a few ordinary words together are strong and easy to
  remember. Common passwords, and ones containing the username, are refused.
- Passwords are hashed (scrypt) and kept in the server's state, never in the config.
- **Temporary password** makes one to pass on by a safe route; it is shown once, and the person
  must choose their own at the next sign-in. Nothing else works until they do.
- **Email a link** sends a link to choose a password, which works once, for 30 minutes.
- **Forgot your password?** on the sign-in page sends the same link. It says the same thing
  whether or not the account exists.
- Changing or resetting a password signs that account out everywhere else.
- Local users change their own password on their **Profile**.
- Tick accounts in the table to **Make administrator**, **Remove administrator** or **Delete**
  several at once, with one confirmation. Your own account is left out of all three.
- **People, Accounts** also lists who is signed in now, by any method, and can sign someone out
  everywhere.

## Email

**Server settings, Email** sets the server, encryption (STARTTLS or TLS; unencrypted only to this
machine) and the From address. **Send a test email** tries the saved settings. Reset links point
at the public address set under **Server settings, HTTPS**.

## API tokens

Scripts and pipelines call Antsible with a token, made in **Profile, API tokens**: a name, one
organization, a level no higher than your own there, optionally only some templates, and an
expiry of up to a year. The token is shown once; Antsible keeps only its hash. Tick several
tokens in the table to **Revoke** them together.

```bash
curl -H "Authorization: Bearer ant_…" "https://antsible.example.com/api/templates?org=web"
```

A token acts as you, as you are now: if the access rules stop letting you in, or your local
account is switched off or deleted, it stops working too, and your tokens are removed when you
are signed out everywhere or an administrator or a reset link gives you a new password
(changing your own password keeps them). A token never acts through a group: what it may do is
what you hold as yourself, since your groups are only known when you sign in. With templates named, it can do no more than view everything else. It is never a
server administrator, and cannot make tokens, sign in or change passwords. It changes a credential's
secret only when made at edit level or above. Making and revoking tokens, and every change made with
one, are written to the organization's activity log. Server administrators see and may revoke
everyone's tokens.

A request with a token that does not work (wrong, revoked or expired) is refused with 401, even
on a server with sign-in off.
