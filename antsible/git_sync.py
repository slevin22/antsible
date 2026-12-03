"""The one place Antsible runs ``git``: fetching a project's branch into its checkout.

Repository addresses and branches come from config, but are still handled as untrusted
(docs/SECURITY.md section 8): arguments are a list, never a shell string, and come after ``--``;
only https and ssh are allowed, so ``file://``, ``ext::`` and the like are refused by git itself;
hooks, prompts, credential helpers and redirects are off; and every command has a time limit.
"""

# =============================================================================
# Imports
# =============================================================================

import os
import shutil
import subprocess

from dataclasses import dataclass
from pathlib     import Path

from antsible.processes import run_bounded


# =============================================================================
# Constants
# =============================================================================

TIMEOUT_SECONDS = 300
OUTPUT_LIMIT    = 8000

SAFE_SETTINGS = [
    "-c", "protocol.allow=never",
    "-c", "protocol.https.allow=always",
    "-c", "protocol.ssh.allow=always",
    "-c", "core.hooksPath=/dev/null",
    # A link in a repository is checked out as a plain file holding its target's name, so a
    # repository cannot reach another organization's checkout or the server's files.
    "-c", "core.symlinks=false",
    "-c", "credential.helper=",
    "-c", "http.followRedirects=false",
    "-c", "advice.detachedHead=false",
]


# =============================================================================
# Types
# =============================================================================

class GitFailed(Exception):
    """A git command failed. The message is git's own, cut short, safe to show an admin."""


@dataclass(frozen=True)
class Fetched:
    """What a checkout holds after a sync."""

    commit : str
    subject: str
    output : str


# =============================================================================
# Helpers
# =============================================================================

def _environment(home: Path) -> dict[str, str]:
    """A small environment: no prompts, no system or user git config, a home of its own."""
    return {
        "PATH"               : os.environ.get("PATH", "/usr/bin:/bin"),
        "HOME"               : str(home),
        "LANG"               : "C.UTF-8",
        "GIT_TERMINAL_PROMPT": "0",
        "GIT_ASKPASS"        : "/bin/false",
        "SSH_ASKPASS"        : "/bin/false",
        "GIT_CONFIG_NOSYSTEM": "1",
        "GIT_CONFIG_GLOBAL"  : "/dev/null",
        "GIT_SSH_COMMAND"    : "ssh -o BatchMode=yes -o StrictHostKeyChecking=accept-new",
    }


def _git(arguments: list[str], home: Path, cwd: Path | None = None,
         seconds: float = TIMEOUT_SECONDS, whole_output: bool = False) -> str:
    program = shutil.which("git")
    if program is None:
        raise GitFailed("git is not installed on this server.")
    command = [program, *SAFE_SETTINGS, *arguments]
    try:
        # A list, never a shell; addresses and branches are checked by the config schema and
        # placed after "--", so nothing from config can be read as an option.
        done = run_bounded(command, cwd=cwd, env=_environment(home),
                              capture_output=True, text=True, timeout=seconds, check=False)
    except subprocess.TimeoutExpired as error:
        raise GitFailed(f"git took longer than {seconds:g} s and was stopped.") from error
    output = (done.stdout + done.stderr)[-OUTPUT_LIMIT:]
    if done.returncode != 0:
        raise GitFailed(output.strip() or f"git stopped with code {done.returncode}.")
    return done.stdout if whole_output else output


# =============================================================================
# Core Logic
# =============================================================================

def is_available() -> bool:
    """Whether git can be run on this server."""
    return shutil.which("git") is not None


def fetch(address: str, branch: str | None, checkout: Path) -> Fetched:
    """Make ``checkout`` hold the tip of ``branch`` (or the default branch) of ``address``.

    The checkout belongs to Antsible: anything changed or added in it is thrown away.
    """
    home = checkout.parent / ".git-home"
    home.mkdir(mode=0o700, parents=True, exist_ok=True)
    picked = ["--branch", branch] if branch else []
    if not (checkout / ".git").is_dir():
        if checkout.exists():
            shutil.rmtree(checkout)
        output = _git(["clone", "--depth", "1", "--no-tags", *picked, "--", address,
                       str(checkout)], home)
    else:
        _git(["remote", "set-url", "--", "origin", address], home, checkout)
        wanted = [branch] if branch else ["HEAD"]
        output = _git(["fetch", "--depth", "1", "--no-tags", "--", "origin", *wanted], home,
                      checkout)
        _git(["reset", "--hard", "FETCH_HEAD"], home, checkout)
        _git(["clean", "-ffdx"], home, checkout)
    commit  = _git(["rev-parse", "HEAD"], home, checkout).strip()
    subject = _git(["log", "-1", "--format=%s"], home, checkout).strip()
    return Fetched(commit=commit, subject=subject, output=output.strip())


def list_refs(address: str, kind: str, home: Path, seconds: float) -> list[str]:
    """The branch or tag names of a repository, highest version first, without fetching it.

    ``address`` is a Git address or a folder on the server; ``kind`` is ``branches`` or ``tags``.
    """
    home.mkdir(mode=0o700, parents=True, exist_ok=True)
    option = "--heads" if kind == "branches" else "--tags"
    output = _git(["ls-remote", "--refs", "--sort=-version:refname", option, "--", address],
                  home, seconds=seconds, whole_output=True)
    prefix = "refs/heads/" if kind == "branches" else "refs/tags/"
    names  = []
    for line in output.splitlines():
        _, _, ref = line.partition("\t")
        if ref.startswith(prefix):
            names.append(ref[len(prefix):])
    return names
