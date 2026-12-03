"""The config folder's history, in Git: every change, who made it, and any version back.

The folder is a Git repository of its own. A change made in Antsible's pages is committed at
once, as the person who made it, with only the files it touched; a change made by hand is
committed when the watcher notices it, as "changed outside Antsible". So every file has a history
to read, compare and restore, however it was edited.

Git runs with a fixed identity and no user configuration, never asks for input, and is never
pointed at a remote here.
"""

# =============================================================================
# Imports
# =============================================================================

import logging
import os
import re
import shutil
import subprocess
import threading

from dataclasses import dataclass
from pathlib     import Path

from ansible_log_viewer.auth.identity import Identity
from ansible_log_viewer.processes     import run_bounded


# =============================================================================
# Constants
# =============================================================================

GIT_TIMEOUT  = 60
MAX_ENTRIES  = 200
MAX_SHOWN    = 1024 * 1024
COMMIT       = re.compile(r"^[0-9a-f]{7,64}$")
FIELD        = "\x1f"
OUTSIDE_NAME = "Outside Antsible"
OUTSIDE_MAIL = "outside@antsible.invalid"
SERVER_NAME  = "Antsible"
SERVER_MAIL  = "antsible@antsible.invalid"
SAFE_PART    = re.compile(r"[^A-Za-z0-9._-]")

LOGGER = logging.getLogger(__name__)


# =============================================================================
# Types
# =============================================================================

@dataclass(frozen=True)
class Version:
    """One commit touching a file or folder."""

    commit : str
    author : str
    at     : str
    message: str
    path   : str = ""   # The file's name in this commit (it may have moved since).


# =============================================================================
# Helpers
# =============================================================================

def author_of(person: Identity | None) -> tuple[str, str]:
    """The name and address a person's changes are committed as."""
    if person is None:
        return SERVER_NAME, SERVER_MAIL
    name = f"{person.method}:{person.username}"
    mail = f"{SAFE_PART.sub('_', person.username)}.{person.method}@antsible.invalid"
    return name, mail


# =============================================================================
# Core Logic
# =============================================================================

class ConfigHistory:
    """Commits the config folder's changes and reads its history."""

    def __init__(self, root: Path) -> None:
        self.root   = root
        self._lock  = threading.Lock()
        self._git   = shutil.which("git")
        self.ready  = False

    def _run(self, *arguments: str, author: tuple[str, str] | None = None,
             ) -> subprocess.CompletedProcess[str]:
        name, mail = author or (SERVER_NAME, SERVER_MAIL)
        env = {"PATH": os.environ.get("PATH", "/usr/bin:/bin"), "HOME": str(self.root),
               "LANG": "C.UTF-8", "GIT_TERMINAL_PROMPT": "0", "GIT_CONFIG_NOSYSTEM": "1",
               "GIT_CONFIG_GLOBAL": os.devnull,
               "GIT_AUTHOR_NAME": name, "GIT_AUTHOR_EMAIL": mail,
               "GIT_COMMITTER_NAME": SERVER_NAME, "GIT_COMMITTER_EMAIL": SERVER_MAIL}
        return run_bounded([self._git or "git", "-C", str(self.root), "-c", "core.quotepath=off",
                            "-c", "commit.gpgsign=false", *arguments], timeout=GIT_TIMEOUT,
                           env=env, capture_output=True, text=True)

    def start(self) -> None:
        """Make the folder a repository when it is not one, and commit what is there."""
        if self._git is None or not self.root.is_dir():
            LOGGER.warning("Config history is off: %s",
                           "git is not installed" if self._git is None else "no config folder")
            return
        with self._lock:
            if not (self.root / ".git").exists():
                self._run("init", "--quiet", "--initial-branch=main")
            self.ready = (self.root / ".git").is_dir()
        self.commit_outside("Config as it was when Antsible started")

    def commit(self, paths: list[str], person: Identity | None, message: str) -> None:
        """Commit the files a change in the pages touched, as the person who made it."""
        if not self.ready or not paths:
            return
        with self._lock:
            self._run("add", "--all", "--", *paths)
            staged = self._run("diff", "--cached", "--quiet", "--", *paths)
            if staged.returncode == 1:
                done = self._run("commit", "--quiet", "--message", message, "--", *paths,
                                 author=author_of(person))
                if done.returncode != 0:
                    LOGGER.warning("Config history: could not commit: %s", done.stderr.strip())

    def commit_outside(self, message: str = "Changed outside Antsible") -> None:
        """Commit whatever changed in the folder without going through the pages."""
        if not self.ready:
            return
        with self._lock:
            self._run("add", "--all")
            if self._run("diff", "--cached", "--quiet").returncode == 1:
                self._run("commit", "--quiet", "--message", message,
                          author=(OUTSIDE_NAME, OUTSIDE_MAIL))

    def log(self, path: str, limit: int = MAX_ENTRIES, follow: bool = True) -> list[Version]:
        """The commits touching a file (following it when it moved) or a folder, newest first."""
        if not self.ready:
            return []
        found = self._run("log", f"--max-count={min(limit, MAX_ENTRIES)}",
                          f"--format={FIELD}%H{FIELD}%an{FIELD}%aI{FIELD}%s",
                          *(["--follow", "--name-only"] if follow else []), "--", path)
        versions: list[Version] = []
        for block in found.stdout.split(f"\n{FIELD}") if found.stdout else []:
            lines = block.lstrip(FIELD).split("\n")
            parts = lines[0].split(FIELD)
            if len(parts) != 4:
                continue
            named = next((line for line in lines[1:] if line.strip()), path) if follow else path
            versions.append(Version(parts[0], parts[1], parts[2], parts[3], path=named))
        return versions

    def show(self, commit: str, path: str) -> str | None:
        """A file's text as a commit had it; None when it had no such file."""
        if not self.ready or not COMMIT.match(commit) or ".." in path.split("/") \
                or path.startswith(("/", "-")):
            return None
        found = self._run("show", f"{commit}:{path}")
        if found.returncode != 0 or len(found.stdout) > MAX_SHOWN:
            return None
        return found.stdout
