#!/bin/sh
# Install a built package in a clean container and check it: the user, the service file, the
# command, a server answering, and what removal and purge leave behind.
#
#   podman run --rm -v "$PWD/dist":/dist:ro,z IMAGE sh /dist/check-package.sh PACKAGE
#
# PACKAGE is a path inside the container (/dist/...). Run as root in the container; no systemd
# needs to be running, so the server is started by hand as the antsible user.
set -eu


# =============================================================================
# Constants
# =============================================================================

PACKAGE=${1:?PACKAGE}
SESSION_URL=https://127.0.0.1:8765/api/session


# =============================================================================
# Helpers
# =============================================================================

pass() { echo "PASS  $*"; }
fail() { echo "FAIL  $*"; exit 1; }

install_package() {
    case "$PACKAGE" in
        *.deb) export DEBIAN_FRONTEND=noninteractive
               apt-get update -qq
               apt-get install -qq -y "$PACKAGE" curl >/dev/null ;;
        *.rpm) # EL10's python3-jwt, which the package recommends, is in EPEL.
               if grep -q 'platform:el10' /etc/os-release; then
                   dnf -q -y install epel-release >/dev/null
               fi
               # EL9's image has curl-minimal, which the full curl conflicts with.
               command -v curl >/dev/null || dnf -q -y install curl >/dev/null
               dnf -q -y install "$PACKAGE" >/dev/null ;;
    esac
}

remove_package() {  # remove | purge
    case "$PACKAGE" in
        *.deb) apt-get "$1" -qq -y antsible >/dev/null ;;
        *.rpm) dnf -q -y remove antsible >/dev/null ;;
    esac
}


# =============================================================================
# Checks
# =============================================================================

install_package
pass "installed $(basename "$PACKAGE")"

id antsible >/dev/null 2>&1 || fail "no antsible user"
pass "user: $(id antsible)"

id -nG antsible | tr ' ' '\n' | grep -qx dialout || fail "antsible is not in dialout"
pass "antsible is in dialout"

[ "$(stat -c %U /etc/antsible)" = antsible ] || fail "/etc/antsible is not antsible's"
pass "/etc/antsible belongs to antsible"

if [ -e /etc/antsible-sealed/master-key.cred ]; then
    pass "master key sealed"
    [ -e /etc/systemd/system/antsible.service.d/master-key.conf ] || fail "no drop-in for the key"
    pass "the service loads the sealed key (drop-in)"
else
    echo "NOTE  no sealed master key: systemd-creds could not seal one here"
fi

systemd-analyze verify /usr/lib/systemd/system/antsible.service || fail "systemd-analyze verify"
pass "systemd-analyze verify"

antsible-server --help >/dev/null || fail "antsible-server --help"
pass "antsible-server --help"

/usr/lib/antsible/bin/ansible-playbook --version >/dev/null || fail "bundled ansible-playbook"
pass "bundled $(/usr/lib/antsible/bin/ansible-playbook --version | head -1)"

runuser -u antsible -- env XDG_RUNTIME_DIR=/tmp antsible-server --run-dir /var/lib/antsible/runs \
    serve --config-dir /etc/antsible --state-dir /var/lib/antsible >/tmp/server.log 2>&1 &
server=$!
answered=""
for _ in $(seq 1 60); do
    if curl -ksf "$SESSION_URL" >/tmp/session.json 2>/dev/null; then answered=yes; break; fi
    sleep 0.5
done
kill "$server" 2>/dev/null || true
[ -n "$answered" ] || { cat /tmp/server.log; fail "no answer from $SESSION_URL"; }
pass "server answered /api/session: $(head -c 120 /tmp/session.json)"

remove_package remove
[ -d /etc/antsible ] || fail "removal deleted /etc/antsible"
pass "removal kept /etc/antsible"

case "$PACKAGE" in
    *.deb) remove_package purge
           [ ! -e /etc/antsible ] || fail "purge left /etc/antsible"
           pass "purge removed /etc/antsible" ;;
esac
echo "ALL PASSED"
