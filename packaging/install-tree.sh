#!/bin/sh
# Lay Antsible out under DESTDIR as every package installs it, from a source tree.
#
#   packaging/install-tree.sh DESTDIR PYTHON
#
# DESTDIR is the package's build root; PYTHON is the interpreter the commands run with
# (/usr/bin/python3, or /usr/bin/python3.12 on RHEL 9). Run from the source tree's top. Needs
# only a POSIX shell, tar and that Python: the bundled packages come from packaging/vendor/,
# checked against their hashes, so a build needs no network.
set -eu

DEST=${1:?DESTDIR}
PY=${2:?PYTHON}
HOME_DIR=/usr/lib/antsible
LIB=$DEST$HOME_DIR/lib
BIN=$DEST$HOME_DIR/bin

# The bundled packages are exactly the pinned ones.
(cd packaging/vendor && sha256sum --quiet -c SHA256SUMS)

mkdir -p "$LIB" "$BIN" "$DEST/usr/bin"

# Antsible itself, without caches.
cp -r antsible "$LIB/"
find "$LIB/antsible" -name __pycache__ -prune -exec rm -rf {} +

# ansible-core, Jinja2, resolvelib and packaging, unpacked from their wheels; ansible-test (a
# developer tool, a third of the size) is left out.
for wheel in packaging/vendor/*.whl; do
    "$PY" -m zipfile -e "$wheel" "$LIB"
done
rm -rf "$LIB/ansible_test"

# MarkupSafe in its pure-Python form: its C speed-up is optional, and not every target has a
# packaged one for this Python.
tar -xzf packaging/vendor/markupsafe-*.tar.gz -C "$LIB" --strip-components=2 \
    --wildcards '*/src/markupsafe/*.py' '*/src/markupsafe/py.typed'
mkdir -p "$DEST/usr/share/licenses/antsible/vendor"
tar -xzf packaging/vendor/markupsafe-*.tar.gz -O --wildcards '*/LICENSE.txt' \
    > "$DEST/usr/share/licenses/antsible/vendor/MarkupSafe-LICENSE.txt"

# A command: this Python, isolated from the environment (PYTHONPATH, user packages), with
# Antsible's packages first and the bundled Ansible commands first on PATH.
launcher() {  # path module function
    cat > "$1" <<LAUNCHER
#!$PY -I
import os, sys
sys.path.insert(0, "$HOME_DIR/lib")
os.environ["PATH"] = "$HOME_DIR/bin" + os.pathsep + os.environ.get("PATH", "/usr/bin:/bin")
from $2 import $3
sys.exit($3())
LAUNCHER
    chmod 0755 "$1"
}

# Ansible's own commands, for Antsible's runs and for people, from ansible-core's entry points.
for pair in ansible:adhoc ansible-config:config ansible-console:console ansible-doc:doc \
            ansible-galaxy:galaxy ansible-inventory:inventory ansible-playbook:playbook \
            ansible-pull:pull ansible-vault:vault; do
    launcher "$BIN/${pair%%:*}" "ansible.cli.${pair#*:}" main
done

# The server, and Ansible's commands with Antsible's features (antsible-*, ants-*).
launcher "$DEST/usr/bin/antsible-server" antsible.cli main
for tool in antsible antsible-playbook antsible-inventory antsible-galaxy antsible-vault \
            antsible-config antsible-doc antsible-pull antsible-console \
            ants-playbook ants-inventory ants-galaxy ants-vault ants-config ants-doc \
            ants-pull ants-console; do
    launcher "$DEST/usr/bin/$tool" antsible.wrappers main
done

# The service, its user, and the steps each package runs after installing.
install -Dm0644 packaging/antsible.service "$DEST/usr/lib/systemd/system/antsible.service"
install -Dm0644 packaging/sysusers.conf    "$DEST/usr/lib/sysusers.d/antsible.conf"
install -Dm0755 packaging/first-install.sh "$DEST$HOME_DIR/first-install"
install -Dm0755 packaging/post-install.sh  "$DEST$HOME_DIR/post-install"
install -dm0750 "$DEST/etc/antsible"
# Runs, shared with the antsible group (ants-playbook records there); post-install owns it.
install -dm3770 "$DEST/var/lib/antsible-runs"

# Licences: Antsible's, and each bundled package's.
install -Dm0644 LICENSE "$DEST/usr/share/licenses/antsible/LICENSE"
install -Dm0644 antsible/web/fonts/OFL.txt "$DEST/usr/share/licenses/antsible/fonts-OFL.txt"
install -Dm0644 antsible/web/vendor/codemirror-LICENSES.txt \
    "$DEST/usr/share/licenses/antsible/codemirror-LICENSES.txt"
for license in "$LIB"/*.dist-info/licenses/* "$LIB"/*.dist-info/LICENSE*; do
    [ -f "$license" ] || continue
    name=$(basename "$(dirname "$license")" | sed 's/\.dist-info$//; s/^licenses$//')
    [ -n "$name" ] || name=$(basename "$(dirname "$(dirname "$license")")" .dist-info)
    cp "$license" "$DEST/usr/share/licenses/antsible/vendor/$name-$(basename "$license")"
done
