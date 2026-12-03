# Signing in and accounts

Sign-in is set under **Settings, Sign-in methods**. Antsible can use system accounts (PAM), a
directory (LDAP or Active Directory), single sign-on (OpenID Connect), and its own **local
accounts**. Step-by-step setup for each identity provider is in the [sign-in setup guide](help.html).

## Who may sign in

**Settings, Access** has two lists of rules: who may view, and who may change settings (instance
administrators). A rule is `method:name`, `method:@group`, or `method:*`.

## Local accounts

Switch them on under Sign-in methods, then make accounts under **Settings, Accounts**. Add
`local:*` (or `local:name`) to an access rule, and the person to an organization's members.

- Passwords are at least 15 characters; a few ordinary words together are strong and easy to
  remember. Common passwords, and ones containing the username, are refused.
- Passwords are hashed (scrypt) and kept in the server's state, never in the config.
- **Temporary password** makes one to pass on by a safe route; it is shown once, and the person
  must choose their own at the next sign-in. Nothing else works until they do.
- **Email a link** sends a link to choose a password, which works once, for 30 minutes.
- **Forgot your password?** on the sign-in page sends the same link. It says the same thing
  whether or not the account exists.
- Changing or resetting a password signs that account out everywhere else.
- Local users change their own password from **Password** in the page bar.

## Email

**Settings, Email** sets the server, encryption (STARTTLS or TLS; unencrypted only to this
machine) and the From address. **Send a test email** tries the saved settings. Reset links point
at the public address set under **Settings, HTTPS**.
