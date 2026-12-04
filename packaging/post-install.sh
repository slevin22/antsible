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
# Runs, outside the private state folder: the antsible group may record runs here too
# (ants-playbook), so they show on the Runs page.
RUNS_DIR=/var/lib/antsible-runs
SYSUSERS=/usr/lib/sysusers.d/antsible.conf
SUBID_COUNT=65536
SUBID_FLOOR=100000
# Inside an unprivileged container (an LXC, say) only the IDs its map holds exist, often just
# 0-65535: then antsible gets this block below 65534 (nobody) instead, if no one uses it.
SMALL_START=40000
SMALL_MIN=10000
STORAGE_CONF=$STATE_DIR/.config/containers/storage.conf
CONTAINERS_CONF=$STATE_DIR/.config/containers/containers.conf
# Rootless Podman gives containers their own network through /dev/net/tun; where there is none
# (an unprivileged LXC, often) builds and runs use the server's network instead, set by this.
NETWORK_DROP_IN=/etc/systemd/system/antsible.service.d/network.conf
SERIAL_GROUP=dialout
PORT=8765


# =============================================================================
# Steps
# =============================================================================

# Write standard input to a file in the antsible user's own folder, as that user (0600, its
# folders 0700). Never as root: the folder is the service user's, so root following a link left
# there would write, and then give away, a file anywhere on the system. As the user, a link
# reaches nothing the user could not already write; one in the file's place is removed first.
write_as_antsible() {
    runuser -u antsible -- sh -c '
        umask 077
        mkdir -p "$(dirname "$1")" && rm -f "$1" && cat > "$1"' sh "$1"
}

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

# The shared runs folder: the service's, and the antsible group's to add runs to (setgid, so
# what they add stays the group's, and sticky, so each removes only their own runs; the
# service owns the folder and may remove any). Runs kept in the state folder by older releases move here,
# moved by the service's user, never root, since that folder is the service's own.
shared_runs() {
    install -d -m 3770 -o antsible -g antsible "$RUNS_DIR"
    [ -d "$STATE_DIR/runs" ] && [ ! -L "$STATE_DIR/runs" ] || return 0
    runuser -u antsible -- sh -c '
        set -e
        for item in "$1"/* "$1"/.[!.]*; do
            [ -e "$item" ] || continue
            [ -e "$2/${item##*/}" ] || mv "$item" "$2/"
        done
        rmdir "$1" 2>/dev/null || true' sh "$STATE_DIR/runs" "$RUNS_DIR"
}

# The service makes config folders 0750, so the antsible group may read the config; older
# releases made them 0700. Each upgrade lets the group open any of the service's folders it
# cannot (0700, or a hand-made 0760), changing nothing else; the config history (.git) stays
# the service's own.
open_config_folders() {
    [ -d "$CONFIG_DIR/antsible.d" ] || return 0
    # The antsible user owns these folders, so it could swap one for a link while this runs.
    # -P never follows a link while walking, and -execdir runs chmod from inside the folder
    # that holds the entry, on its bare name, so no swapped parent folder can redirect it
    # (only the entry's own name could be swapped, in the instant between find's test and chmod).
    find -P "$CONFIG_DIR/antsible.d" -name .git -prune -o -type d -user antsible ! -perm -g=rx \
        -execdir chmod g+rx {} +
}

# The first free subordinate ID in a file such as /etc/subuid: past every range there.
next_free_subid() {  # file
    awk -F: -v floor="$SUBID_FLOOR" '
        NF >= 3 && $2 + $3 > floor { floor = $2 + $3 }
        END                        { print floor }' "$1"
}

# How many user IDs exist here: all of them on a host, only what the map holds in a container.
id_space() {
    awk '$1 == 0 { print $3; found = 1; exit } END { if (!found) print 4294967295 }' \
        /proc/self/uid_map 2>/dev/null || echo 4294967295
}

# Whether any account, group or other user's range already uses an ID in start..start+count-1.
ids_taken() {  # start count
    getent passwd | awk -F: -v a="$1" -v b="$(($1 + $2))" '$3 >= a && $3 < b { t = 1 } END { exit !t }' && return 0
    getent group  | awk -F: -v a="$1" -v b="$(($1 + $2))" '$3 >= a && $3 < b { t = 1 } END { exit !t }' && return 0
    cat /etc/subuid /etc/subgid 2>/dev/null | awk -F: -v a="$1" -v b="$(($1 + $2))" \
        '$1 != "antsible" && NF >= 3 && $2 < b && $2 + $3 > a { t = 1 } END { exit !t }'
}

# Rootless Podman needs ranges of subordinate user and group IDs. Added when Podman is here
# and the user has none, after every range already given out; replaced when the range it has
# lies outside the IDs this system has, as in a container whose map is small.
give_subids() {
    command -v podman >/dev/null 2>&1 || return 0
    space=$(id_space)
    changed=""
    small=""
    for file in /etc/subuid /etc/subgid; do
        touch "$file"
        end=$(awk -F: '$1 == "antsible" { print $2 + $3; exit }' "$file")
        if [ -n "$end" ] && [ "$end" -le "$space" ]; then
            continue
        fi
        start=$(next_free_subid "$file")
        count=$SUBID_COUNT
        if [ $((start + count)) -gt "$space" ]; then
            start=$SMALL_START
            count=$((space - 2 - SMALL_START))
            if [ "$count" -lt "$SMALL_MIN" ] || ids_taken "$start" "$count"; then
                echo "antsible: this system has too few free user IDs for rootless Podman;" \
                     "runs in containers will not start. See the Guide, Installing." >&2
                continue
            fi
            small=yes
        fi
        sed -i '/^antsible:/d' "$file"
        echo "antsible:$start:$count" >> "$file"
        changed=yes
    done
    if [ -n "$small" ] && [ ! -e "$STORAGE_CONF" ] && [ ! -L "$STORAGE_CONF" ]; then
        # With fewer than 65536 IDs, an image file owned by a higher one is kept as root's
        # rather than failing the whole pull.
        printf '[storage]\ndriver = "overlay"\n\n[storage.options.overlay]\nignore_chown_errors = "true"\n' \
            | write_as_antsible "$STORAGE_CONF" \
            || echo "antsible: $STORAGE_CONF could not be written as the antsible user." >&2
    fi
    if [ -n "$changed" ]; then
        # Podman keeps the old ranges in its running state until told they changed.
        (cd "$STATE_DIR" && runuser -u antsible -- env HOME="$STATE_DIR" podman system migrate) \
            >/dev/null 2>&1 || true
    fi
}

# Compiled Python beside the bundled code: the launchers run isolated (-I) as a user who cannot
# write there, so without this every start would compile everything again.
compile_python() {
    python=$(sed -n '1s/^#!\([^ ]*\).*/\1/p' /usr/bin/antsible-server)
    "$python" -m compileall -q -j 0 "$HOME_DIR/lib" >/dev/null || \
        echo "antsible: compiling the bundled Python failed; it still runs, more slowly." >&2
}


# Podman's settings for the antsible user, in a file the package keeps up to date while its
# first line marks it as the package's (an administrator's own file is left alone):
#  - The service has no systemd user session (no login, no lingering), so asking systemd for
#    each container's cgroup fails ("Interactive authentication required"): Podman manages
#    cgroups itself, and logs its events to a file rather than the journal.
#  - Containers' output goes to Antsible, which masks secrets in it, and to a log file removed
#    with the container; never also to the system journal, Podman's default.
#  - In a system that is itself a container (an LXC), the antsible user's containers cannot
#    get Podman's default sysctls when they have a network of their own, and fail to start, so
#    they are given none.
PODMAN_MARK="# Written by Antsible's package, which keeps this file up to date while this line is here."
# The file 0.9.0 and its first fixes wrote, before it had the mark: replaced as the package's own.
PODMAN_EARLIER='[engine]
cgroup_manager = "cgroupfs"
events_logger = "file"'
podman_settings() {
    command -v podman >/dev/null 2>&1 || return 0
    # A file someone wrote themselves is left alone. A link is not read (root would read
    # whatever it points at); it is replaced by the package's file.
    if [ -f "$CONTAINERS_CONF" ] && [ ! -L "$CONTAINERS_CONF" ] \
            && [ "$(head -n 1 "$CONTAINERS_CONF")" != "$PODMAN_MARK" ] \
            && [ "$(cat "$CONTAINERS_CONF")" != "$PODMAN_EARLIER" ]; then
        return 0
    fi
    # Root inside such a container may well write /proc/sys; the antsible user's containers
    # cannot. So it is whether this system is itself a container that decides.
    sysctls=""
    if systemd-detect-virt --container --quiet 2>/dev/null \
            || grep -qa 'container=' /proc/1/environ 2>/dev/null; then
        sysctls='default_sysctls = []\n'
    fi
    printf '%s\n[containers]\nlog_driver = "k8s-file"\n%b\n[engine]\ncgroup_manager = "cgroupfs"\nevents_logger = "file"\n' \
        "$PODMAN_MARK" "$sysctls" | write_as_antsible "$CONTAINERS_CONF" \
        || echo "antsible: $CONTAINERS_CONF could not be written as the antsible user;" \
                "runs in containers may not start. Check who owns $STATE_DIR/.config." >&2
}

# Without /dev/net/tun no container gets a network of its own, so environment builds cannot
# reach their package mirrors: builds and runs share the server's network instead. A drop-in
# already there (or one an administrator wrote) is left alone.
use_host_network() {
    command -v podman >/dev/null 2>&1 || return 0
    [ -e /dev/net/tun ] && return 0
    [ -e "$NETWORK_DROP_IN" ] && return 0
    mkdir -p "$(dirname "$NETWORK_DROP_IN")"
    cat > "$NETWORK_DROP_IN" <<CONF
# Written by Antsible's package: this system has no /dev/net/tun, which rootless Podman needs
# to give containers their own network, so builds and runs use the server's. Runs can then
# reach what listens on this machine's loopback. Remove this once the device is there.
[Service]
Environment=ANTSIBLE_CONTAINER_NETWORK=host
CONF
    chmod 0644 "$NETWORK_DROP_IN"
    if [ -d /run/systemd/system ]; then
        systemctl daemon-reload || true
    fi
    echo "antsible: no /dev/net/tun here, so containers use the server's network ($NETWORK_DROP_IN)" >&2
}

# =============================================================================
# Entry point
# =============================================================================

make_user
join_serial_group
own_folders
shared_runs
open_config_folders
give_subids
podman_settings
use_host_network
compile_python
"$HOME_DIR/first-install"
echo "antsible: open https://$(hostname -f 2>/dev/null || uname -n):$PORT/ and sign in with the setup code"
echo "antsible: the server writes to its log: sudo journalctl -u antsible | grep 'Setup code'"
