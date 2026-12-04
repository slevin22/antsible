#!/bin/sh
# Start Antsible's server in the container, with the master key from a Podman or Docker secret.
#
#   entrypoint.sh                  serve, with the image's folders and the secret
#   entrypoint.sh serve [FLAGS]    the same, with more flags (--port, --host)
#   entrypoint.sh COMMAND ...      any other antsible-server command (make-master-key, log)
set -eu


# =============================================================================
# Constants
# =============================================================================

SECRET=/run/secrets/antsible-master-key
RUN_DIR=/var/lib/antsible/runs
CONFIG_DIR=/etc/antsible
STATE_DIR=/var/lib/antsible
TMPFS=/run/antsible:U
KEY_COPY=${XDG_RUNTIME_DIR:-/run/antsible}/master-key


# =============================================================================
# Steps
# =============================================================================

missing_secret() {
    cat >&2 <<MESSAGE
antsible: no master key at $SECRET, so the vault cannot start.

Make one (64 hex characters) and store it as a secret; it is never written to disk:

    podman run --rm --entrypoint sh antsible:0.10.0 -c \\
        'antsible-server make-master-key /tmp/key >&2 && cat /tmp/key' \\
        | podman secret create antsible-master-key -
    (or: openssl rand -hex 32 | podman secret create antsible-master-key -)

The secret then holds the only copy of the key, which seals the vault: back it up. Give it to
the container, with a tmpfs, owned by the antsible user (:U, Podman's chown), for secrets in memory:

    podman run -d --name antsible --secret antsible-master-key --tmpfs $TMPFS \\
        -p 127.0.0.1:8765:8765 -v antsible-config:/etc/antsible -v antsible-state:/var/lib/antsible \\
        antsible:0.10.0

(Docker: no :U there, so --tmpfs /run/antsible:uid=10001,gid=10001,mode=0700, and bind-mount
a file holding the key, read-only, at $SECRET.)
MESSAGE
    exit 78
}

# Antsible refuses a key file anyone else could read, and a secret is mounted world-readable,
# so the server gets a private copy in memory (the tmpfs), never on disk.
private_copy_of_secret() {
    # The image makes /run/antsible, so the copy would succeed on the container's own disk
    # layer; only a tmpfs keeps the key in memory.
    kind=$(stat -f -c %T "${KEY_COPY%/*}" 2>/dev/null || echo unknown)
    if [ "$kind" != tmpfs ]; then
        echo "antsible: ${KEY_COPY%/*} is not in memory (it is $kind), so the master key would" >&2
        echo "antsible: be copied to disk. Run the container with --tmpfs $TMPFS (or --tmpfs /run)." >&2
        exit 73
    fi
    ( umask 077 && cat "$SECRET" > "$KEY_COPY" ) || {
        echo "antsible: cannot copy the master key into ${KEY_COPY%/*}: run with --tmpfs $TMPFS" >&2
        exit 73
    }
}

serve() {
    [ -r "$SECRET" ] || missing_secret
    private_copy_of_secret
    exec antsible-server --run-dir "$RUN_DIR" serve --config-dir "$CONFIG_DIR" \
        --state-dir "$STATE_DIR" --master-key "$KEY_COPY" "$@"
}


# =============================================================================
# Entry Point
# =============================================================================

if [ $# -eq 0 ]; then
    serve
elif [ "$1" = serve ]; then
    shift
    serve "$@"
else
    exec antsible-server "$@"
fi
