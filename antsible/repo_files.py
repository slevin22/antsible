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
