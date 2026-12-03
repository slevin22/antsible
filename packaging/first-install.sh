#!/bin/sh
# Make the vault's master key on first install, sealed with systemd-creds (bound to this
# machine, and its TPM where there is one), unless one is already there. The plain key exists
# only in memory (/run), and only for the moment it takes to seal it.
set -eu
SEALED=/etc/antsible/master-key.cred
[ -e "$SEALED" ] && exit 0
if ! command -v systemd-creds >/dev/null 2>&1; then
    echo "antsible: systemd-creds is not here, so no master key was made." >&2
    echo "antsible: see /usr/share/doc/antsible/README.md (Secrets) to make one." >&2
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
    echo "antsible: made the vault's master key, sealed in $SEALED. Back it up with the host's"
    echo "antsible: credential key; without both, stored secrets cannot be read."
else
    echo "antsible: the master key could not be sealed; see README.md (Secrets)." >&2
fi
