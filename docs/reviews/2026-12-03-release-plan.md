# Release plan (2026-12-03)

Antsible ships as three things: a `.deb`, an `.rpm` and a container image. This plan says what
each holds, how it is built and tested, and what needs deciding first.

## What every package does the same way

| | |
|---|---|
| **Version** | Taken from `antsible/__init__.py`: 0.9.0, the first release candidate. |
| **Code** | The `antsible` package, pure Python, installed as is (no compiling). |
| **Command** | `antsible-server` (and the `antsible-*` / `ants-*` wrappers) in `/usr/bin`, from `packaging/install-tree.sh`. |
| **Service** | `packaging/antsible.service`: runs as a system user `antsible` (made by `sysusers.d`), listens on port 8765. |
| **Config** | `/etc/antsible/` (`antsible.d` and its Git history), owned by `antsible`, kept on upgrade and removal. |
| **State and runs** | `/var/lib/antsible/` (`StateDirectory=`), mode 0700, kept on removal unless purged. |
| **Secrets in memory** | `/run/antsible` (`RuntimeDirectory=`, tmpfs), as SEC5 requires. |
| **Master key** | Made on first install if none exists, sealed with `systemd-creds` into `/etc/antsible/master-key.cred` (bound to this host; to the TPM where there is one). The plain key never stays on disk. |
| **Podman** | Recommended, not required. When present, the package adds `/etc/subuid` and `/etc/subgid` ranges for `antsible` so runs go in rootless containers; without it, runs are plain processes and the server says so (SECURITY.md section 5). |
| **Licence** | AGPL-3.0-or-later, with the fonts' and CodeMirror's own licence files. |
| **After install** | `packaging/post-install.sh` (run by the postinst and `%post`) makes the user, gives it `/etc/antsible`, adds subordinate IDs when Podman is there, compiles the bundled Python and seals the master key. The service is then **enabled and started**: HTTPS and sign-in are on by default, and the one-time setup code is in its journal. |

## The `.deb`

- **Targets:** Debian 13 and Ubuntu 24.04 LTS (Python 3.12+). Debian 12 has Python 3.11 and
  ansible-core 2.14, below what Antsible is tested with.
- **Built with** `debhelper` (compat 13) from the source package in `debian/` (format
  `3.0 (native)`), so Launchpad can build it offline: `debian/rules` runs `install-tree.sh`, and
  `dh_installsystemd` enables and starts the service. `packaging/build.py deb` builds
  `antsible_<version>_all.deb` in a clean container.
- **Depends:** `python3 (>= 3.10)`, `python3-yaml`, `python3-cryptography`, `git`,
  `openssh-client`, `systemd`, `libpam0g`, `passwd` (ansible-core, Jinja2 and the rest are
  bundled). **Recommends:** `podman`, `uidmap`, `sshpass`, `python3-ldap`, `python3-jwt` (LDAP
  and OIDC sign-in).
- **Tested** with `packaging/check-package.sh` in clean `ubuntu:24.04` and `debian:13`
  containers: install, the user, `/etc/antsible` owned by it, the sealed master key,
  `systemd-analyze verify`, `antsible-server --help`, the bundled `ansible-playbook`, a server
  started by hand serving `/api/session`, removal keeping `/etc/antsible`, purge removing it.
  All pass on both.

## The `.rpm`

- **Targets:** Fedora 43 and newer, and RHEL / AlmaLinux / Rocky 9 and 10 (Python 3.12 from
  AppStream on 9, since its default 3.9 is too old).
- **Built with** `rpmbuild` from `packaging/rpm/antsible.spec` (`noarch`), with
  `%{_sysusersdir}`, `%sysusers_create_compat` and the `%systemd_*` macros. `%post` runs
  `post-install` and, on first install, enables and starts the service. `packaging/build.py rpm
  --image …` builds it in a clean container for each target.
- **Requires:** `python3` (`python3.12` on EL9), `python3-pyyaml`, `python3-cryptography`
  (the `python3.12-` ones on EL9), `git-core`, `openssh-clients`, `pam`, `shadow-utils`,
  `systemd`. **Recommends:** `podman`, `shadow-utils-subid`, `sshpass`, and `python3-ldap`,
  `python3-jwt` except on EL9, which has neither for Python 3.12 (LDAP and OIDC sign-in need pip
  there). On EL10 `python3-jwt` is in EPEL.
- **Tested** in clean `fedora:43`, `almalinux:10` and `almalinux:9` containers, the same checks as
  the `.deb` (no purge on RPM systems).

## The container image

- **Base:** `python:3.12-slim`, laid out by the same `install-tree.sh` as the packages (so
  ansible-core 2.21.7 and its pure-Python dependencies come from `packaging/vendor/`), with
  `git`, `openssh-client`, `sshpass`, and PyYAML, cryptography, `python-ldap` and `PyJWT` at the
  pins in `packaging/container/requirements.txt`. `python-ldap` is compiled in a builder stage,
  so no compiler ships. About 280 MB.
- **Runs as** the non-root user `antsible` (uid 10001); `/etc/antsible` and `/var/lib/antsible`
  are volumes; port 8765.
- **The master key** comes from a Podman or Docker secret (`/run/secrets/antsible-master-key`),
  never baked in; the image refuses to start without one (exit 78) and says how to make it.
  Secrets are mounted world-readable, which Antsible refuses, so `entrypoint.sh` copies the key
  into the tmpfs with mode 0600 and passes that copy.
- **Secrets in memory:** the image needs `--tmpfs /run/antsible:U` on Podman (rootless Podman
  mounts a plain tmpfs as root, which the server's user cannot write), or
  `--tmpfs /run/antsible:uid=10001,gid=10001,mode=0700` on Docker. Without it the entrypoint
  stops (exit 73) and says so.
- **Runs inside the image are plain processes** (no Podman inside Podman): the container is
  their boundary. Separate containers per run need the host's Podman socket, which is left for
  later and documented.
- **Built with** `podman build` from `packaging/container/Containerfile`; tagged
  `antsible:<version>` and `antsible:latest` locally.
- **Tested** by starting it with a test secret and a tmpfs: `/api/session` answers over HTTPS,
  the vault opens, it runs as uid 10001, a local playbook runs, and without the secret it stops
  with the instructions.

## Building

- `packaging/build.py deb|rpm [--image …]` builds into `dist/<image>/` (git-ignored). Each
  package is built from a `git archive` of HEAD, so nothing uncommitted ships; `--worktree`
  builds the working tree instead, for trying a change.
- A `CHANGELOG.md` starts with the first release; the packages' changelogs come from it.
- Packages are not signed in this plan (see decisions).

## What this needs from the network (each asked before downloading)

| What | Why | About |
|---|---|---|
| `debian:13`, `fedora:43`, `almalinux:10` images | Testing the packages on clean systems | 50–80 MB each |
| PyPI: `ansible-core`, `PyYAML`, `Jinja2`, `python-ldap`, `PyJWT` (pinned) | The container image | about 10 MB |
| Distribution packages inside the test containers | Installing each package's dependencies | varies |
| `hatchling` (pinned) | Checking the wheel builds (for PyPI, if wanted) | under 1 MB |

`ubuntu:24.04` and `python:3.12-slim` are already here.

## Decisions (made 2026-12-03)

1. **Version:** `0.9.0`, a release candidate; `1.0.0` once it has run for real for a while.
2. **ansible-core:** bundled and pinned (2.21) in a private environment, `/usr/lib/antsible`,
   with its pure-Python dependencies (Jinja2, resolvelib, packaging). Its compiled ones
   (cryptography, PyYAML, MarkupSafe) come from the distribution, which keeps them patched and
   keeps the packages `noarch`/`all`. The environment sees the system's packages for those.
3. **Targets:** Ubuntu 24.04 LTS, Debian 13, Fedora 43 and newer, RHEL / Alma / Rocky 9 and 10.
4. **Publishing:** yes. The container image on a registry (GHCR), the `.rpm` through a Fedora
   COPR project, the `.deb` through a Launchpad PPA (Ubuntu) and as files on a release page for
   Debian. Each needs an account of yours, set up by you; nothing is published without your
   go-ahead.
5. **Signing:** by the services: COPR and Launchpad sign what they build; the image is pinned
   by its registry digest. A key of your own can be added later (at 1.0.0, say).
6. **Master key:** made and sealed with `systemd-creds` on first install when there is none.

### What the decisions change

- **Builds from source, without a network.** Launchpad builds PPAs from a Debian *source*
  package on machines with no network, and COPR builds without one by default. So the bundled
  Python packages travel as pinned wheel files inside the source (`packaging/vendor/`, with
  their hashes and licences), and the package's build installs them from there. That means a
  real Debian source package (`debian/` with `debhelper`) rather than a folder tree for
  `dpkg-deb`, and an `.spec` that installs from `vendor/`.
- **A home for the code.** Only the release page needs a repository, and it may be private
  (its releases are then seen only by those with access). GHCR, COPR and the PPA take uploads
  without one: COPR and the PPA build from an uploaded source package, and both publish that
  source beside the binaries, which meets the AGPL. The code is in a private GitHub repository
  (private).
- **Order of work:** packaging files and local builds first (tested in clean containers),
  then the image, then each publishing account as you set it up.

## Decisions that were needed

1. **Version of the first release:** `1.0.0`, or a `0.9.0` release candidate first?
2. **ansible-core:** depend on the distribution's package (smaller, updated by the OS, but
   Ubuntu 24.04 ships 2.16 and RHEL 9 ships 2.14), or bundle a pinned ansible-core in a
   private virtual environment under `/usr/lib/antsible` (same version everywhere, larger
   packages, updated with Antsible)?
3. **Targets:** the distributions above, or fewer (for example Fedora and Ubuntu only)?
4. **Publishing:** build locally only for now, or also publish (a container registry such as
   GHCR, a Fedora COPR, an Ubuntu PPA)? Publishing is outward-facing and would be done only
   with your go-ahead, account by account.
5. **Signing:** leave packages unsigned for now, or sign them with a key of yours?
6. **Master key on install:** make and seal it automatically (above), or leave it to the admin
   with instructions?

## Publishing 0.9.0 (each step needs your go-ahead)

Everything below is outward-facing; each step waits for a go-ahead. `<owner>` is the GitHub
account or organization, `<lp-user>` the Launchpad name. COPR projects and PPAs are always
public; a private GHCR image needs a token to pull.

1. **The tag.** Done for 0.9.0 (`v0.9.0`, pushed to the private GitHub repository with
   `main`):

   ```sh
   git tag -a v0.9.0 -m "Antsible 0.9.0, first release candidate"
   git push origin main v0.9.0
   ```

2. **Container image on GHCR.** Sign in with a token that has `write:packages`, then push both
   tags and record the digest the push prints (the release notes pin it):

   ```sh
   podman build -t ghcr.io/<owner>/antsible:0.9.0 -t ghcr.io/<owner>/antsible:latest \
       -f packaging/container/Containerfile .
   podman login ghcr.io
   podman push ghcr.io/<owner>/antsible:0.9.0
   podman push ghcr.io/<owner>/antsible:latest
   ```

   Then set the package's visibility to public in its GitHub settings, and link it to the
   repository.

3. **The .rpm through COPR.** With a Fedora account and `~/.config/copr` from
   copr.fedorainfracloud.org/api, make the project once, then build from a source RPM (COPR
   builds and signs it for each target):

   ```sh
   copr-cli create antsible --chroot fedora-43-x86_64 --chroot epel-9-x86_64 \
       --chroot epel-10-x86_64 --description "Web front end for running Ansible playbooks"
   rpmbuild -bs packaging/rpm/antsible.spec   # with the git archive and sysusers file in SOURCES
   copr-cli build antsible ~/rpmbuild/SRPMS/antsible-0.9.0-1.*.src.rpm
   ```

   People then install with `dnf copr enable <owner>/antsible && dnf install antsible`.

4. **The .deb through a Launchpad PPA (Ubuntu).** Launchpad only accepts source uploads signed
   with an OpenPGP key registered to your account, so this step needs a key of yours after all.
   Make the PPA `antsible` on Launchpad, then build the source package and upload it:

   ```sh
   dpkg-buildpackage -S -sa -k<key-id>
   dput ppa:<lp-user>/antsible ../antsible_0.9.0_source.changes
   ```

   For uploads to more than one Ubuntu series, give each its own version in
   `debian/changelog` (`0.9.0~noble1`, and so on). People install with
   `add-apt-repository ppa:<lp-user>/antsible && apt install antsible`.

5. **The release page.** Attach the .deb (for Debian 13), the .rpm files and their checksums,
   marked as a pre-release:

   ```sh
   (cd dist && sha256sum */*.deb */*.rpm > SHA256SUMS)
   gh release create v0.9.0 --prerelease --title "Antsible 0.9.0" --notes-file <(sed -n '/## \[0.9.0\]/,$p' CHANGELOG.md) \
       dist/*/*.deb dist/*/*.rpm dist/SHA256SUMS
   ```
