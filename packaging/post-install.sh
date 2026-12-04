#!/bin/sh
# The steps every package runs after installing or upgrading Antsible, before its service is
# started: the antsible user and its serial-device group, its configuration folder, room for
# rootless containers, the vault's master key, and compiled Python for the bundled code.
#
#   /usr/lib/antsible/post-install
#
# Each step checks what is already there, so running it again changes nothing. The .deb's
# postinst and the .rpm's %post both call it; starting the service is left to each package's
# own systemd handling.
set -eu


# =============================================================================
# Constants
# =============================================================================

HOME_DIR=/usr/lib/antsible
CONFIG_DIR=/etc/antsible
STATE_DIR=/var/lib/antsible
SYSUSERS=/usr/lib/sysusers.d/antsible.conf
SUBID_COUNT=65536
SUBID_FLOOR=100000
SERIAL_GROUP=dialout
PORT=8765


# =============================================================================
# Steps
# =============================================================================

# The service's user, from the sysusers file; useradd where systemd-sysusers is missing.
make_user() {
    if id antsible >/dev/null 2>&1; then
        return
    fi
    if command -v systemd-sysusers >/dev/null 2>&1; then
        systemd-sysusers "$SYSUSERS"
    else
        useradd --system --user-group --home-dir "$STATE_DIR" --no-create-home \
                --shell /usr/sbin/nologin --comment Antsible antsible
    fi
}

# Serial devices belong to dialout. sysusers adds the membership on a new install; this also
# covers upgrades from a version without it, and systems without systemd-sysusers.
join_serial_group() {
    getent group "$SERIAL_GROUP" >/dev/null || groupadd --system "$SERIAL_GROUP"
    id -nG antsible | tr ' ' '\n' | grep -qx "$SERIAL_GROUP" && return 0
    usermod --append --groups "$SERIAL_GROUP" antsible
}

# The pages edit the configuration, so the service's user owns it. Only the top folder is
# changed: anything an admin put inside keeps its owner.
own_folders() {
    install -d -m 0750 -o antsible -g antsible "$CONFIG_DIR"
    chown antsible:antsible "$CONFIG_DIR"
    install -d -m 0700 -o antsible -g antsible "$STATE_DIR"
}

# The service makes config folders 0750, so the antsible group may read the config; older
# releases made them 0700. Opens those once more on each upgrade; the config history (.git)
# stays the service's own.
open_config_folders() {
    [ -d "$CONFIG_DIR/antsible.d" ] || return 0
    find "$CONFIG_DIR/antsible.d" -name .git -prune -o -type d -user antsible -perm 0700 \
        -exec chmod 0750 {} +
}

# The first free subordinate ID in a file such as /etc/subuid: past every range there.
next_free_subid() {  # file
    awk -F: -v floor="$SUBID_FLOOR" '
        NF >= 3 && $2 + $3 > floor { floor = $2 + $3 }
        END                        { print floor }' "$1"
}

# Rootless Podman needs ranges of subordinate user and group IDs. Added only when Podman is
# here and the user has none, after every range already given out.
give_subids() {
    command -v podman >/dev/null 2>&1 || return 0
    for file in /etc/subuid /etc/subgid; do
        touch "$file"
        grep -q '^antsible:' "$file" && continue
        echo "antsible:$(next_free_subid "$file"):$SUBID_COUNT" >> "$file"
    done
}

# Compiled Python beside the bundled code: the launchers run isolated (-I) as a user who cannot
# write there, so without this every start would compile everything again.
compile_python() {
    python=$(sed -n '1s/^#!\([^ ]*\).*/\1/p' /usr/bin/antsible-server)
    "$python" -m compileall -q -j 0 "$HOME_DIR/lib" >/dev/null || \
        echo "antsible: compiling the bundled Python failed; it still runs, more slowly." >&2
}


# =============================================================================
# Entry point
# =============================================================================

make_user
join_serial_group
own_folders
open_config_folders
give_subids
compile_python
"$HOME_DIR/first-install"
echo "antsible: open https://$(hostname -f 2>/dev/null || uname -n):$PORT/ and sign in with the setup code"
echo "antsible: the server writes to its log: sudo journalctl -u antsible | grep 'Setup code'"
