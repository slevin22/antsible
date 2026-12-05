"""Changing a file in a project's folder on the server, from the pages: an inventory file a
source reads, or a playbook a template runs. Only an existing file inside its repository's
folder, reached through no link, is written, all at once, never left runnable; YAML must read.
A Git repository's files are a copy its next sync replaces, so callers write only where the
project's files are a folder on the server.
"""

# =============================================================================
# Imports
# =============================================================================

import os
import tempfile

from pathlib import Path
from typing  import Any

import yaml

from antsible.config.edits import link_in


# =============================================================================
# Core Logic
# =============================================================================

def file_problem(root: Path, path: Path) -> str:
    """Why a project's file cannot be edited here, or "": it must be a file already there,
    inside its repository's folder, reached through no link."""
    try:
        inside = path.resolve().is_relative_to(root.resolve())
    except OSError:
        inside = False
    if not inside or link_in(root, path) is not None:
        return "The file is outside the project's folder, or reached through a link."
    if not path.is_file():
        return "The file is not there; sync the project, or make the file in its folder."
    return ""


def text_problems(path: Path, text: str) -> list[dict[str, Any]]:
    """YAML that does not read, as the editor lists problems."""
    if path.suffix not in (".yml", ".yaml"):
        return []
    try:
        # Ansible's own file: anchors are allowed, as Ansible allows them, and so are its tags
        # (!vault, !unsafe), which only composing (never constructing) lets through.
        for _ in yaml.compose_all(text, Loader=getattr(yaml, "CSafeLoader", yaml.SafeLoader)):
            pass
    except yaml.YAMLError as wrong:
        mark = getattr(wrong, "problem_mark", None)
        return [{"file": path.name, "line": mark.line + 1 if mark else 1,
                 "message": f"This is not valid YAML: {getattr(wrong, 'problem', wrong)}."}]
    return []


def replace_text(path: Path, text: str) -> None:
    """Replace a file's text all at once, keeping its permissions but never letting it be run
    (an inventory file or playbook is read, not run; a script written here would run as
    whoever runs it)."""
    mode = path.stat().st_mode & 0o7777 & ~0o111
    handle, temporary = tempfile.mkstemp(dir=path.parent, prefix=f".{path.name}.")
    try:
        with os.fdopen(handle, "w", encoding="utf-8") as stream:
            stream.write(text)
        os.chmod(temporary, mode)
        os.replace(temporary, path)
    except OSError:
        Path(temporary).unlink(missing_ok=True)
        raise


# =============================================================================
# Readmes beside playbooks
# =============================================================================

# A playbook's readme: Markdown beside it with its name (site.yml → site.md), or else the
# README.md of the folder it is in, which then reads as that folder's.
FOLDER_READMES = ("README.md", "Readme.md", "readme.md")
MAX_README_BYTES = 256 * 1024


def readme_paths(playbook: str) -> tuple[str, list[str]]:
    """A playbook's own readme's path, and its folder's readme's possible paths, all relative to
    the repository, from the playbook's path alone (so no request names another file)."""
    path   = Path(playbook)
    folder = path.parent
    return (str(path.with_suffix(".md")),
            [str(folder / name) if str(folder) != "." else name for name in FOLDER_READMES])


def readme_problem(root: Path, path: Path, new: bool = False) -> str:
    """Why a readme cannot be read or written here, or "": Markdown, inside its repository's
    folder, reached through no link, and (unless ``new``) a file already there."""
    if path.suffix.lower() != ".md":
        return "A readme is a Markdown (.md) file."
    try:
        inside = path.resolve().is_relative_to(root.resolve())
    except OSError:
        inside = False
    if not inside or link_in(root, path.parent if new else path) is not None:
        return "The readme is outside the project's folder, or reached through a link."
    if new:
        there = path.exists() or path.is_symlink()
        return "A file of that name is there." if there else ""
    return "" if path.is_file() else "The readme is not there."


def create_text(path: Path, text: str) -> None:
    """Write a new file all at once, readable and never runnable, refusing one that appeared or
    a link in its place."""
    handle = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW | os.O_CLOEXEC,
                     0o644)
    with os.fdopen(handle, "w", encoding="utf-8") as stream:
        stream.write(text)



# =============================================================================
# A role's files
# =============================================================================

MAX_ROLE_FILES = 300
MAX_ROLE_FILE_BYTES = 256 * 1024


def role_files(root: Path, folder: Path) -> list[dict[str, Any]]:
    """The files of a role's folder, relative to the repository's ``root``, sorted: each with
    whether it can be edited here (plain text, not too large). Links are never followed and
    hidden files are left out, so only these can be read or written."""
    found: list[dict[str, Any]] = []
    if folder.is_symlink() or not folder.is_dir() or link_in(root, folder) is not None:
        return found
    for current, folders, files in os.walk(folder, followlinks=False):
        folders[:] = sorted(name for name in folders if not name.startswith(".")
                            and not (Path(current) / name).is_symlink())
        for name in sorted(files):
            path = Path(current) / name
            if name.startswith(".") or path.is_symlink() or not path.is_file():
                continue
            if len(found) >= MAX_ROLE_FILES:
                return found
            found.append({"path": str(path.relative_to(root)), "editable": _is_text(path)})
    return found


def _is_text(path: Path) -> bool:
    """Whether a file is text Antsible edits: under the size limit, with no NUL byte."""
    try:
        if path.stat().st_size > MAX_ROLE_FILE_BYTES:
            return False
        with path.open("rb") as handle:
            return b"\0" not in handle.read(8192)
    except OSError:
        return False
