#!/usr/bin/env python3
"""Build Antsible's .deb or .rpm in a clean container, into dist/.

    packaging/build.py deb  [--image ubuntu:24.04] [--worktree]
    packaging/build.py rpm  [--image fedora:43]    [--worktree]

The source is a ``git archive`` of HEAD, so nothing uncommitted ships; ``--worktree`` takes the
tracked and new (not ignored) files as they are instead, for trying a change before committing
it. The build itself needs no network (the bundled packages are in packaging/vendor/), but the
container installs its build tools from the distribution's mirrors first.
"""

# =============================================================================
# Imports
# =============================================================================

import argparse
import re
import subprocess
import sys
import tempfile
from pathlib import Path


# =============================================================================
# Constants
# =============================================================================

ROOT    = Path(__file__).resolve().parent.parent
DIST    = ROOT / "dist"
VERSION = re.findall(r'__version__ = "([^"]+)"', (ROOT / "antsible" / "__init__.py").read_text())[0]

DEFAULT_IMAGES = {
    "deb": "docker.io/library/ubuntu:24.04",
    "rpm": "registry.fedoraproject.org/fedora:43",
}

# Each runs in the container with the source tarball at /in/source.tar.gz and writes to /out.
DEB_SCRIPT = """
set -eu
export DEBIAN_FRONTEND=noninteractive
apt-get update -qq
apt-get install -qq -y --no-install-recommends build-essential debhelper python3 >/dev/null
mkdir /build && cd /build && tar --no-same-owner -xzf /in/source.tar.gz
cd antsible-{version}
dpkg-buildpackage -us -uc -b
cp ../*.deb /out/
"""

RPM_SCRIPT = """
set -eu
dnf -q -y install rpm-build systemd-rpm-macros tar gzip {python} >/dev/null
mkdir -p ~/rpmbuild/SOURCES
cp /in/source.tar.gz ~/rpmbuild/SOURCES/antsible-{version}.tar.gz
top=antsible-{version}/packaging
tar -xzf /in/source.tar.gz -O $top/sysusers.conf > ~/rpmbuild/SOURCES/antsible-sysusers.conf
tar -xzf /in/source.tar.gz -O $top/rpm/antsible.spec > /tmp/antsible.spec
rpmbuild -bb --quiet /tmp/antsible.spec
cp ~/rpmbuild/RPMS/noarch/*.rpm /out/
"""


# =============================================================================
# Helpers
# =============================================================================

def make_source(tarball: Path, worktree: bool) -> None:
    """Write the source tarball, its files under antsible-<version>/."""
    prefix = f"antsible-{VERSION}/"
    if not worktree:
        subprocess.run(["git", "archive", "--format=tar.gz", f"--prefix={prefix}",
                        "-o", str(tarball), "HEAD"], cwd=ROOT, check=True)
        return
    listed = subprocess.run(["git", "ls-files", "-z", "--cached", "--others", "--exclude-standard"],
                            cwd=ROOT, check=True, capture_output=True).stdout
    names   = [name for name in listed.split(b"\0") if name]
    present = b"\0".join(name for name in names if (ROOT / name.decode()).exists())
    subprocess.run(["tar", "-czf", str(tarball), "--owner=0", "--group=0", "--null", "-T", "-",
                    f"--transform=s,^,{prefix},"], cwd=ROOT, input=present, check=True)


def build_script(kind: str, image: str) -> str:
    """The shell script that builds one kind of package in its container."""
    if kind == "deb":
        return DEB_SCRIPT.format(version=VERSION)
    python = "python3.12" if re.search(r"(almalinux|rocky|rhel|centos)\S*:9", image) else "python3"
    return RPM_SCRIPT.format(version=VERSION, python=python)


# =============================================================================
# Entry point
# =============================================================================

def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("kind", choices=sorted(DEFAULT_IMAGES))
    parser.add_argument("--image", help="the container image to build in (default per kind)")
    parser.add_argument("--worktree", action="store_true", help="build the working tree, not HEAD")
    arguments = parser.parse_args()
    image     = arguments.image or DEFAULT_IMAGES[arguments.kind]

    with tempfile.TemporaryDirectory() as scratch:
        incoming = Path(scratch)
        make_source(incoming / "source.tar.gz", arguments.worktree)
        output = DIST / image.rsplit("/", 1)[-1].replace(":", "-")
        output.mkdir(parents=True, exist_ok=True)
        subprocess.run(["podman", "run", "--rm",
                        "-v", f"{incoming}:/in:ro,z", "-v", f"{output}:/out:z",
                        image, "sh", "-c", build_script(arguments.kind, image)], check=True)
    for package in sorted(output.iterdir()):
        print(package.relative_to(ROOT))
    return 0


if __name__ == "__main__":
    sys.exit(main())
