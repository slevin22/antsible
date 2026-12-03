# Release plan (2026-12-03)

Antsible ships as three things: a `.deb`, an `.rpm` and a container image. This plan says what
each holds, how it is built and tested, and what needs deciding first.

## What every package does the same way

| | |
|---|---|
| **Version** | Taken from `antsible/__init__.py` (now 0.1.0); the first release sets it (see decisions). |
| **Code** | The `antsible` package, pure Python, installed as is (no compiling). |
| **Command** | `antsible-server` (and the `antsible-*` / `ant-*` wrappers) in `/usr/bin`. |
| **Service** | `antsible.service` from `deploy/`, adjusted for package paths: runs as a system user `antsible` (made by `sysusers.d`), listens on port 8765. |
| **Config** | `/etc/antsible/` (`antsible.d` and its Git history), owned by `antsible`, kept on upgrade and removal. |
| **State and runs** | `/var/lib/antsible/` (`StateDirectory=`), mode 0700, kept on removal unless purged. |
| **Secrets in memory** | `/run/antsible` (`RuntimeDirectory=`, tmpfs), as SEC5 requires. |
| **Master key** | Made on first install if none exists, sealed with `systemd-creds` into `/etc/antsible/master-key.cred` (bound to this host; to the TPM where there is one). The plain key never stays on disk. |
| **Podman** | Recommended, not required. When present, the package adds `/etc/subuid` and `/etc/subgid` ranges for `antsible` so runs go in rootless containers; without it, runs are plain processes and the server says so (SECURITY.md section 5). |
| **Licence** | AGPL-3.0-or-later, with the fonts' and CodeMirror's own licence files. |
| **After install** | The service is enabled but **not started** until the admin has looked at `/etc/antsible` (Debian starts services by default; this package will not). `antsible-server` prints the one-time setup code on first start. |

## The `.deb`

- **Targets:** Debian 13 and Ubuntu 24.04 LTS (Python 3.12+). Debian 12 has Python 3.11 and
  ansible-core 2.14, below what Antsible is tested with.
- **Built with** `dpkg-deb` from a plain folder tree (no `debhelper` needed): `packaging/deb/`
  holds `control`, `postinst`, `prerm`, `postrm`, `conffiles`; a script lays the tree out and
  builds `antsible_<version>_all.deb`.
- **Depends:** `python3 (>= 3.10)`, `python3-yaml`, `python3-jinja2`, `git`, `ansible-core`
  (see the decision on its version). **Recommends:** `podman`, `uidmap`. **Suggests:**
  `python3-ldap`, `python3-jwt` (LDAP and OIDC sign-in).
- **Tested** in a clean `ubuntu:24.04` container (already here) and `debian:13`: install,
  service file valid (`systemd-analyze verify`), `antsible-server --help`, a server started by
  hand serving `/api/session`, removal leaves `/etc/antsible`, purge removes everything.

## The `.rpm`

- **Targets:** Fedora 43 and newer, and RHEL / AlmaLinux / Rocky 9 and 10 (Python 3.12 from
  AppStream on 9, since its default 3.9 is too old).
- **Built with** `rpmbuild` from `packaging/rpm/antsible.spec` (`noarch`), with
  `%{_sysusersdir}` and `%systemd_post` macros, so the service follows the distribution's
  presets (not started by default).
- **Requires:** `python3 >= 3.10` (`python3.12` on EL9), `python3-pyyaml`, `python3-jinja2`,
  `git-core`, `ansible-core`. **Recommends:** `podman`, `shadow-utils-subid`.
  **Suggests:** `python3-ldap`, `python3-jwt`.
- **Tested** in clean `fedora:43` and `almalinux:10` containers, the same checks as the `.deb`.

## The container image

- **Base:** `python:3.12-slim` (Debian, already here), with `ansible-core`, `git`, `openssh-
  client`, PyYAML, Jinja2, `python-ldap` and `PyJWT` installed at pinned versions.
- **Runs as** a non-root user; `/etc/antsible` and `/var/lib/antsible` are volumes; port 8765.
- **The master key** comes from a Podman or Docker secret (`/run/secrets/antsible-master-key`),
  never baked in; the image refuses to start without one and says how to make it.
- **Secrets in memory:** the image expects `--tmpfs /run/antsible`; the documented run command
  includes it, and Antsible refuses runs with secrets without it (as everywhere).
- **Runs inside the image are plain processes** (no Podman inside Podman): the container is
  their boundary. Separate containers per run need the host's Podman socket, which is left for
  later and documented.
- **Built with** `podman build` from `packaging/container/Containerfile`; tagged
  `antsible:<version>` and `antsible:latest` locally.
- **Tested** by starting it with a test secret and a tmpfs, and checking `/api/session`, a
  launch of a local playbook, and that it runs as non-root.

## Building

- `packaging/build.sh deb|rpm|image|all` builds into `dist/` (git-ignored). Each package is
  built from a clean `git archive` of a commit, so nothing uncommitted ships.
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
- **A home for the code.** Publishing needs the source somewhere public that COPR and the
  release page can read: a GitHub (or other forge) repository. This repository has no remote
  yet; making one is yours to do, and pushing to it is your go-ahead.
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
