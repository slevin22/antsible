"""Sign-in with the operating system's accounts."""

# =============================================================================
# Imports
# =============================================================================

import grp
import json
import os
import pwd
import subprocess
import sys

from pathlib import Path
from typing  import Any

from ansible_log_viewer.auth.identity import Identity, SignInFailed
from ansible_log_viewer.processes import run_bounded


# =============================================================================
# Constants
# =============================================================================

HELPER          = Path(__file__).with_name("pam_helper.py")
TIMEOUT_SECONDS = 30


# =============================================================================
# Helpers
# =============================================================================

def group_names(account: pwd.struct_passwd) -> frozenset[str]:
    """Return the names of an account's groups."""
    names = set()
    for group_id in os.getgrouplist(account.pw_name, account.pw_gid):
        try:
            names.add(grp.getgrgid(group_id).gr_name)
        except KeyError:
            continue
    return frozenset(names)


# =============================================================================
# Core Logic
# =============================================================================

def authenticate(settings: dict[str, Any], username: str, password: str) -> Identity:
    """Return the identity for a correct password, or raise SignInFailed."""
    if not username or not password or "\0" in username + password:
        raise SignInFailed("empty or malformed credentials")

    request = {"service": settings["service"], "user": username, "password": password}
    try:
        # A fixed command; the credentials travel on stdin, never in the arguments.
        result = run_bounded(
            [sys.executable, "-I", str(HELPER)],
            input=json.dumps(request), capture_output=True, text=True,
            timeout=TIMEOUT_SECONDS, check=False,
        )
    except subprocess.TimeoutExpired as error:
        raise SignInFailed("PAM did not answer in time") from error
    if result.returncode != 0:
        raise SignInFailed("PAM refused the password or account")

    # The account database's own spelling is used, since some modules accept variations.
    try:
        account = pwd.getpwnam(result.stdout.strip())
    except KeyError as error:
        raise SignInFailed("no such account") from error
    return Identity("pam", account.pw_name, group_names(account))
