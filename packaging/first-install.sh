#!/bin/sh
# Make the vault's master key on first install, sealed with systemd-creds (bound to this
# machine, and its TPM where there is one), unless one is already there. The plain key exists
# only in memory (/run), and only for the moment it takes to seal it.
#
# The service is told about the sealed key by a drop-in, written only once the key exists:
# systemd refuses to start a unit whose credential file is missing, and without a key the
# server should still start, with the vault closed, and say so.
set -eu


# =============================================================================
# Constants
# =============================================================================

SEALED=/etc/antsible/master-key.cred
DROP_IN_DIR=/etc/systemd/system/antsible.service.d
DROP_IN=$DROP_IN_DIR/master-key.conf


# =============================================================================
# Helpers
# =============================================================================

point_service_at_key() {
    [ -e "$DROP_IN" ] && return 0
    mkdir -p "$DROP_IN_DIR"
    cat > "$DROP_IN" <<CONF
# Written by Antsible's package once the vault's master key was sealed; removed on purge.
[Service]
LoadCredentialEncrypted=antsible-master-key:$SEALED
CONF
    chmod 0644 "$DROP_IN"
    if [ -d /run/systemd/system ]; then
        systemctl daemon-reload || true
    fi
}

say_how() {  # what went wrong
    echo "antsible: $1" >&2
    echo "antsible: the server starts with the vault closed; see Installing and running in" >&2
    echo "antsible: the Guide to make and seal a key." >&2
}


# =============================================================================
# Entry point
# =============================================================================

if [ -e "$SEALED" ]; then
    point_service_at_key
    exit 0
fi
if ! command -v systemd-creds >/dev/null 2>&1; then
    say_how "systemd-creds is not here, so no master key was made."
    exit 0
fi
umask 077
plain=$(mktemp /run/antsible-key.XXXXXX)
trap 'shred -u "$plain" 2>/dev/null || rm -f "$plain"' EXIT
rm -f "$plain"
/usr/bin/antsible-server make-master-key "$plain" >/dev/null
if systemd-creds encrypt --name=antsible-master-key "$plain" "$SEALED"; then
    chown root:antsible "$SEALED" 2>/dev/null || true
    chmod 0640 "$SEALED"
    point_service_at_key
    echo "antsible: made the vault's master key, sealed in $SEALED. Back it up with the host's"
    echo "antsible: credential key; without both, stored credentials cannot be read."
else
    rm -f "$SEALED"
    say_how "the master key could not be sealed."
fi
