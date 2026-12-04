# Setting up sign-in

Step-by-step setup for each way of signing in. What signing in means once it works (who may
enter, how long it lasts, local accounts) is in [Signing in and accounts](accounts.md).

## First steps

1. Open Antsible over HTTPS. It serves HTTPS with a self-signed certificate until you set your
   own (see [HTTPS](sign-in-setup.md#https)), and refuses sign-in over plain HTTP unless you open
   it on the server itself as `localhost`.
2. On the sign-in page, open **Use a setup code** and enter the code the server writes to its log
   when it starts (`journalctl -u antsible`). That code works only until an administrator
   exists.
3. **Make the administrator account**: a username, a name and a password. Antsible switches local
   accounts on, makes the account an administrator and signs you in with it.
4. To sign in with system, directory or OpenID Connect accounts instead, choose **Skip: set up
   another sign-in method**, configure it under **Server settings**, use **Test saved
   connection**, and add yourself under **Access**, Administrators.

If a setting locks you out, or an administrator forgets their password, run
`sudo antsible-server setup-code` on the server. It prints a code that works once, for 15
minutes; while it does, the sign-in page shows **Use the setup code from the server**, and making
the administrator account again with the same username sets a new password. The rest of the
time the sign-in page has no setup-code box at all.

Some methods need packages on the server:

| Method | Needs on the server |
|---|---|
| PAM | Nothing more |
| LDAP | `python3-ldap` (or `pip install .[ldap]`) |
| OpenID Connect | `python3-jwt` and `python3-cryptography` (or `pip install .[oidc]`) |

The settings, including the LDAP password and the OpenID Connect client secret, are kept in
`/etc/antsible/settings.json`, readable only by the user running the server. If they become
unusable the server refuses to start rather than opening up.

## Access rules

One rule per line. Nobody is let in by default: an account that signs in but matches no rule is
refused.

| Rule | Matches |
|---|---|
| `pam:sam` | The system account sam |
| `ldap:@admins` | The LDAP group whose CN is admins, directly under the group base |
| `ldap:@cn=ops,ou=teams,dc=example,dc=com` | An LDAP group by its full DN |
| `oidc:sam` | The single sign-on account whose username claim (`preferred_username`, or `email` with Google) is sam |
| `oidc:@antsible-admins` | A value in the OpenID Connect groups claim |
| `oidc:*` | Anyone your provider lets sign in (viewers only) |

Prefer group rules with OpenID Connect. Some providers let people change their own username.

## HTTPS

Antsible serves HTTPS by default. With no certificate set, it makes a self-signed one.

**Built in:** set the certificate and key files under **Server settings, HTTPS**, then restart
Antsible.

**Behind a reverse proxy:** list the proxy's address under **Trusted reverse proxies**. It must
keep the original `Host` header, set `X-Forwarded-Proto`, and append to `X-Forwarded-For`. With
nginx:

```
proxy_pass http://127.0.0.1:8765;
proxy_set_header Host              $host;
proxy_set_header X-Forwarded-Proto $scheme;
proxy_set_header X-Forwarded-For   $proxy_add_x_forwarded_for;
```

Then start Antsible with `--host 127.0.0.1` so that it can only be reached through the proxy.

## OpenID Connect providers

Set the **Public address** first. In every provider, register a confidential web application
with this redirect address:

```
https://antsible.example.com/auth/oidc/callback
```

Menu names change between provider versions. The issuer must match the `issuer` value on the
provider's `/.well-known/openid-configuration` page exactly, including any final slash.

## Authentik

1. Applications, Applications, **Create with provider**. Name it Antsible; note the slug.
2. Choose **OAuth2/OpenID Provider**, client type **Confidential**.
3. Add the redirect address with **Strict** matching, and choose a signing key. Without one,
   Authentik signs with the client secret, which Antsible refuses.
4. Keep the openid, profile and email scopes, and bind the groups that may use the application.

| Setting | Value |
|---|---|
| Issuer | `https://auth.example.com/application/o/antsible/` (the slug, with the final slash) |
| Scopes | `openid profile email` |
| Username and groups claims | `preferred_username` and `groups` |

Authentik can also act as an LDAP server; see [LDAP](sign-in-setup.md#ldap).

## Keycloak

1. In your realm, Clients, **Create client**, type OpenID Connect. Turn on **Client
   authentication** and the standard flow, and add the redirect address.
2. Copy the secret from the Credentials tab.
3. For group rules, add a **Group Membership** mapper to the client's dedicated scope: claim
   name `groups`, full group path off, added to the ID token.

| Setting | Value |
|---|---|
| Issuer | `https://keycloak.example.com/realms/REALM` |
| Username and groups claims | `preferred_username` and `groups` |

## Authelia

Add a client to `identity_providers.oidc.clients`. Authelia stores a hash of the secret;
Antsible needs the original.

```yaml
- client_id: 'antsible'
  client_name: 'Antsible'
  client_secret: 'HASH OF THE SECRET'
  redirect_uris:
    - 'https://antsible.example.com/auth/oidc/callback'
  scopes:
    - 'openid'
    - 'profile'
    - 'email'
    - 'groups'
  authorization_policy: 'two_factor'
  require_pkce: true
  pkce_challenge_method: 'S256'
  token_endpoint_auth_method: 'client_secret_basic'
```

| Setting | Value |
|---|---|
| Issuer | `https://auth.example.com` |
| Scopes | `openid profile email groups` |
| Username and groups claims | `preferred_username` and `groups` |

## Microsoft Entra ID

1. App registrations, **New registration**, single tenant, with the redirect address as a
   **Web** platform.
2. Certificates and secrets, **New client secret**; copy its value.
3. Token configuration, **Add groups claim**, groups assigned to the application.

| Setting | Value |
|---|---|
| Issuer | `https://login.microsoftonline.com/TENANT-ID/v2.0` (your tenant's ID, not "common") |
| Username and groups claims | `preferred_username` and `groups` |

Groups arrive as object IDs, so write `oidc:@` followed by the ID. People in very many groups
(about 200) get no group list, and group rules then refuse them.

## Google

In the Google Cloud console, create an OAuth client of type **Web application** with the
redirect address.

| Setting | Value |
|---|---|
| Issuer | `https://accounts.google.com` |
| Username claim | `email` (accepted only when Google says it is verified) |
| Groups | Not provided. List people: `oidc:sam@example.com` |

**Never use `oidc:*` with Google** unless the consent screen is limited to your organization: it
would admit every Google account.

## Okta

Create an OIDC **Web Application** with the redirect address, and assign people to it. For group
rules, add a groups claim filter on the application's Sign On tab and add `groups` to the scopes.

| Setting | Value |
|---|---|
| Issuer | `https://ORG.okta.com` |
| Username and groups claims | `preferred_username` and `groups` |

## Active Directory

1. Install `python3-ldap` on the Antsible server.
2. In **Server settings**, under LDAP, open **Set up for Active Directory**. Enter the domain, a
   domain controller's full name, and a search account. An ordinary domain user with no special
   rights will do.
3. Press **Fill in**, enter the search account's password, then Save and **Test saved
   connection**.
4. If the certificate is refused, export your domain's root certificate as PEM (Base-64) to the
   server and set it as the CA file. The controller must accept LDAPS, on port 636.
5. Under **Access**, add rules such as `ldap:sam` or `ldap:@Antsible Admins`.

People sign in as `sam` or `sam@example.com`. Rules use the pre-Windows 2000 name of users and
groups, ignore capitals, and include groups inside groups. The primary group, normally Domain
Users, is not counted.

## LDAP

Needs `python3-ldap` on the server. Create a search account that can only read users and groups.

| Directory | User filter | Username attribute | Notes |
|---|---|---|---|
| Active Directory | | | See [Active Directory](sign-in-setup.md#active-directory) |
| FreeIPA | `(uid={username})` | `uid` | Users `cn=users,cn=accounts,…`, groups `cn=groups,cn=accounts,…` |
| OpenLDAP | `(uid={username})` | `uid` | Without the memberOf overlay, set the group filter to `(member={dn})` |
| Authentik LDAP | `(cn={username})` | `cn` | Base `dc=ldap,dc=goauthentik,dc=io` unless changed, users under `ou=users`, groups under `ou=groups`. Give the search account the **Search full LDAP directory** permission. |

## PAM

PAM uses the server's own accounts. Antsible does not need to be root, and should not be: then
`pam_unix` can check only the account Antsible runs as. Accounts from SSSD (FreeIPA, Active
Directory) do not have that limit.

To choose the rules yourself, create `/etc/pam.d/antsible` and set the service to `antsible`.
Accounts that need a one-time code cannot sign in this way; use OpenID Connect.

## Problems

- **Sign-in failed:** the reason is in the server's output, not on the page.
- **The provider calls itself something else:** copy that text into the issuer setting.
- **Cross-site request refused:** the proxy is not passing the original `Host` or
  `X-Forwarded-Proto`.
- **Too many attempts:** wait five minutes, or ask for a setup code on the server
  (`sudo antsible-server setup-code`).
