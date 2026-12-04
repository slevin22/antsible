# Installing and running

Antsible needs Python 3.10 or newer, Git and OpenSSH on the control node. The packages bring
ansible-core with them.

## Install

Packages are built for Ubuntu 24.04, Debian 13, Fedora 43 and newer, and RHEL, AlmaLinux and
Rocky 9 and 10:

```bash
sudo apt install ./antsible_0.10.0_all.deb               # Ubuntu, Debian
sudo dnf install ./antsible-0.10.0-1.fc43.noarch.rpm     # Fedora, RHEL and its rebuilds
```

A package installs Antsible under `/usr/lib/antsible`, with its commands in `/usr/bin`, and
brings the ansible-core it is tested with. On install it:

- makes the `antsible` user and gives it `/etc/antsible`;
- adds it to `dialout`, the group that owns serial devices (`/dev/ttyS*`, `/dev/ttyUSB*`);
- adds subordinate user and group IDs for it when Podman is installed, for rootless runs;
- makes the vault's master key, sealed with `systemd-creds`;
- enables and starts the `antsible` service, which runs as that user.

If you install Podman later, run `sudo /usr/lib/antsible/post-install` once to add the IDs; it
changes nothing that is already there.

LDAP and OpenID Connect sign-in need `python3-ldap` and `python3-jwt`, which the packages
recommend. EL9 has neither for its Python 3.12, so there they are installed with pip; on EL10,
`python3-jwt` comes from EPEL. See [Setting up sign-in](sign-in-setup.md).

Removing the package stops the service and keeps the configuration, the vault and past runs.
Purging it (`apt purge`) deletes `/etc/antsible` and `/var/lib/antsible` too. The `antsible` user
is kept either way.

From a copy of the source, the same layout is made by `packaging/install-tree.sh`, and
`packaging/build.py deb` or `rpm` builds the packages in a container. To run straight from the
source instead, with ansible-core installed:

```bash
cd /path/to/antsible && python3 -m antsible serve
```

## Container image

The image runs the server as a non-root user (uid 10001), with `/etc/antsible` and
`/var/lib/antsible` as volumes. Build it from the source with
`podman build -t antsible:0.10.0 -f packaging/container/Containerfile .`.

The master key comes from a secret, never from the image. Make one, keep a copy somewhere safe,
and start the server with a tmpfs for credentials in memory (`:U` gives it to the server's user):

```bash
openssl rand -hex 32 | podman secret create antsible-master-key -
podman run -d --name antsible --secret antsible-master-key --tmpfs /run/antsible:U \
    -p 8765:8765 -v antsible-config:/etc/antsible -v antsible-state:/var/lib/antsible \
    antsible:0.10.0
```

Without the secret the container stops and says how to make one. With Docker, use
`--tmpfs /run/antsible:uid=10001,gid=10001,mode=0700` and mount a file holding the key, read-only,
at `/run/secrets/antsible-master-key`. Runs inside the image are plain processes: the container is
their boundary.

## Run

A package starts the service on install. To start, stop or follow it:

```bash
sudo systemctl enable --now antsible
sudo systemctl stop antsible
sudo journalctl -u antsible -f
```

Then open `https://<control node>:8765/`. The server listens on every interface, over HTTPS with a
self-signed certificate until you set your own. Use `--host 127.0.0.1` to keep it local, and
`--port` to change the port. Sign-in is required. Each time it starts, the server writes a one-time
setup code to its log (`journalctl -u antsible`); see [Setting up sign-in](sign-in-setup.md) for
what to do with it.

## Where things are

Everything Antsible keeps is in a few folders. Only the configuration is meant to be edited by
hand (or kept in Git); the rest is the server's own.

| Where | What | Who may read it |
|---|---|---|
| `/etc/antsible/` | The configuration (`--config-dir`): `settings.json` (Server settings: sign-in, HTTPS, access), `antsible.d/` (everything set up in the pages), `examples/` (an example of every file, never read). See [Config files](config-files.md) | `antsible` user and group |
| `/etc/antsible/antsible.d/instance.yml` | The instance's own settings: name, default organization, retention, secret integrations, template defaults | `antsible` user and group |
| `/etc/antsible/antsible.d/orgs/<org>/` | One folder per organization: its people and grants, projects, templates, workflows, schedules, inventories, credentials (references, never secrets) and environments | `antsible` user and group |
| `/etc/antsible/tls/` | The self-signed HTTPS certificate, made when no other is set (its key readable only by the `antsible` user) | `antsible` user and group |
| `/etc/antsible-sealed/master-key.cred` | The vault's master key, sealed for this machine with `systemd-creds` | root |
| `/var/lib/antsible/` | The server's state (`--state-dir`), private to it; listed below | `antsible` user |
| `/var/lib/antsible-runs/` | Every run, one folder each (`--run-dir`); members of the `antsible` group may add runs from a shell (`ants-playbook`) | `antsible` user and group |
| `/run/antsible/` | In memory: the master key while the server runs, and each run's private folder of keys | `antsible` user |
| `/usr/lib/systemd/system/antsible.service` | The service; `/etc/systemd/system/antsible.service.d/` holds the drop-in that loads the sealed key, and your own overrides (`systemctl edit antsible`) | root |
| The journal | The server's log: `journalctl -u antsible` | root, and the `adm` or `systemd-journal` group |

Inside the state folder, `/var/lib/antsible/`:

| Where | What |
|---|---|
| `auth/` | Local accounts (`accounts.json`) and the one-time setup code |
| `tokens.json` | API tokens (their hashes, never the tokens) |
| `orgs/<org>/vault.db` | The organization's secrets, sealed with the master key |
| `orgs/<org>/activity.jsonl` | The organization's activity (audit) log |
| `orgs/<org>/projects/<project>/checkout/` | Copies of Git projects' repositories (a folder project is read where it is) |
| `orgs/<org>/library/` | Installed Galaxy collections |
| `orgs/<org>/environments/` | Each environment's build status and build log (the images are Podman's) |
| `orgs/<org>/inventories/` | Each inventory's last read, and the saved copies runs use |
| `orgs/<org>/artifacts/` | Artifacts: what runs left, versioned files, public files |
| `orgs/<org>/launches/`, `workflow-runs/` | What was asked of each run and workflow run |
| `orgs/<org>/ssh/known_hosts` | The SSH host keys the organization's runs have met |
| `~antsible/.local/share/containers/` | Podman's images and containers, under the service user's home (`/var/lib/antsible`) |

From source, without the packages, the same folders are the defaults, except that runs go to
`/var/lib/antsible/runs`; the server takes `--config-dir`, `--state-dir` and `--run-dir` (or
`ANTSIBLE_RUN_DIR`) to use other folders. The container image
keeps the configuration in the `antsible-config` volume (`/etc/antsible`) and the state and runs
in `antsible-state` (`/var/lib/antsible`).

## 1Password

Credentials kept in 1Password are read with 1Password's `op` command. The container image
includes it (build with `--build-arg ONEPASSWORD_CLI=no` to leave it out). The packages
recommend its package, `1password-cli`, which 1Password publishes in its own repository
rather than in any distribution's, so add that repository first and `op` comes with
Antsible (or with `sudo apt install 1password-cli` / `sudo dnf install 1password-cli` later).
1Password's guide gives the repository for Debian, Ubuntu, Fedora and RHEL:
<https://developer.1password.com/docs/cli/get-started/>. Then connect it on the Credentials
page ([Credentials](credentials.md#1password)).

## Podman

**Install Podman before you share a server.** With it, every run is a container of its project's
environment that sees only its own files. Without it, runs are plain processes of Antsible's user
and can read what that user can, the vault's master key included. See [Security](security.md).

Rootless Podman is fine. The service has no login session, so the package sets Podman, for the
antsible user, to manage cgroups itself (`/var/lib/antsible/.config/containers/containers.conf`),
to keep containers' output out of the system journal, and, where `/proc/sys` cannot be written (an
unprivileged LXC), to set no sysctls. Remove its first line to keep your own changes to it.
The environments runs will use are built in the background as soon as
the server starts (and when the config names a new one), once each: an environment is built by
itself only if it has never been built or tried. One whose build failed, or that has changed since
it was built, waits for **Build** on the Environments page, and Home lists it under what needs
you; meanwhile runs use its last good build, if it has one.
Runs in containers see no host devices, so serial devices reach only runs outside them. A server
that itself runs in a container may need `ANTSIBLE_CONTAINER_NETWORK=host` for its runs to reach
the network.

In an unprivileged container, such as a Proxmox LXC, only the user IDs in the container's map
exist, often just 0-65535, and the usual range for rootless Podman lies outside them (builds then
fail with `cannot set up namespace using "/usr/bin/newuidmap"`). The package then gives the
antsible user a free block below 65534 instead, and has Podman keep files owned by higher IDs as
root's. To give it a full range, map more IDs into the container on its host.

If builds still fail with `newuidmap: open of uid_map failed` (`Function not implemented` or
`Operation not permitted`), the container will not let its users make user namespaces at all.
On the host, turn on **Nesting** and **keyctl** in the container's Options, Features (in its
config: `features: keyctl=1,nesting=1`) and restart it. Then, in the container,
`sudo -u antsible podman unshare cat /proc/self/uid_map` should print two lines of mappings.

Such a container often has no `/dev/net/tun` either, which rootless Podman needs to give
containers a network of their own. The package then writes
`/etc/systemd/system/antsible.service.d/network.conf`, setting
`ANTSIBLE_CONTAINER_NETWORK=host`, so builds and runs use the server's network; they can then
reach what listens on its loopback. To keep them apart, pass the device into the container on its
host and remove that file.

## The master key

Runs that use credentials hand them over in a folder in memory, under `$XDG_RUNTIME_DIR` (a
tmpfs), and are refused without one, so credentials never touch the disk. A desktop session and
the systemd service both have one.

The vault is sealed with a master key. Keep it in systemd's credentials (encrypted at rest). To
make one by hand:

```bash
antsible-server make-master-key /path/to/key
```

The server starts with the vault closed when there is no key, and refuses to start when a key
exists but cannot be used. Back the key up: without it, stored credentials cannot be read.

## Recording runs started by hand

Antsible's own commands record the runs you start yourself ([Commands](commands.md)). To make a
plain `ansible-playbook` do the same, add to `ansible.cfg`:

```ini
[defaults]
callback_plugins  = /path/to/antsible/callback_plugins
callbacks_enabled = antsible
# ansible-core 2.21 and newer leave out module arguments unless this is set:
inject_invocation = True
```

`antsible-server plugin-path` prints the folder. A callback plugin writes each run to a folder
under the server's run folder; the server reads those folders and shows the page, and can stay
running between playbooks. `ordered.log` is written when the run ends or is interrupted. For a run
that was killed outright, rebuild its log with `antsible-server log <run>`. Your normal terminal
output is unchanged.
