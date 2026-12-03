"""``.d`` folders: one thing split into one file per piece, so pieces can be shared.

A template is either ``templates/<name>.yml`` or a folder ``templates/<name>.d/`` holding
``template.yml`` plus ``survey.d/`` (one question per file) and ``presets.d/`` (one preset per
file). Keys may likewise be split into ``keys.d/`` beside ``keys.yml``. A piece's name is its
file name, less any leading number used to order it (``10-ticket.yml`` is the question
``ticket``). Because each piece is a file of its own, one piece can be a link to a file under the
organization's ``shared/`` folder, and many templates then use the same question.
"""

# =============================================================================
# Imports
# =============================================================================

import re

from collections.abc import Callable
from pathlib         import Path
from typing          import Any, Protocol

from ansible_log_viewer.config.kinds      import KEY, VARIABLE
from ansible_log_viewer.config.model      import FileProblem
from ansible_log_viewer.config.schema     import Record
from ansible_log_viewer.config.survey     import PRESET, QUESTION, survey_fits
from ansible_log_viewer.config.yaml_lines import Located


# =============================================================================
# Constants
# =============================================================================

TEMPLATE_PIECE = "template.yml"
SURVEY_FOLDER  = "survey.d"
PRESETS_FOLDER = "presets.d"
KEYS_FOLDER    = "keys.d"
FOLDER_SUFFIX  = ".d"
SHARED_FOLDER  = "shared"

ORDER_PREFIX = re.compile(r"^\d+[-_ ]")
PRESET_NAME  = re.compile(r"[a-z0-9][a-z0-9-]{0,62}")
KEY_NAME     = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,62}")


# =============================================================================
# Types
# =============================================================================

class Read(Protocol):
    """One file read and checked, as the loader keeps it."""

    relative: str
    located : Located | None
    problems: list[FileProblem]

    def clean(self) -> Located | None: ...


Reader = Callable[[Path, Record], Read]


# =============================================================================
# Helpers
# =============================================================================

def piece_name(path: Path) -> str:
    """A piece's name: its file name without the suffix or a leading ordering number."""
    return ORDER_PREFIX.sub("", path.stem)


def pieces_in(folder: Path, inside: Callable[[Path], bool]) -> list[Path]:
    """The YAML files directly in a folder, in name order, that stay inside the config."""
    if not folder.is_dir():
        return []
    return sorted(path for path in folder.iterdir()
                  if path.suffix in (".yml", ".yaml") and path.is_file()
                  and not path.name.startswith(".") and inside(path))


def _problem(read: Read, located: Located, path: tuple[Any, ...], message: str) -> None:
    read.problems.append(FileProblem(read.relative, located.line_of(path), message))


def _gather(folder: Path, spec: Record, pattern: re.Pattern[str], what: str,
            reader: Reader, inside: Callable[[Path], bool], reads: list[tuple[str, Path, Read]],
            ) -> dict[str, tuple[Read, Located]]:
    """Read each piece in a folder, keyed by its name."""
    found: dict[str, tuple[Read, Located]] = {}
    for path in pieces_in(folder, inside):
        read = reader(path, spec)
        reads.append((what, path, read))
        name = piece_name(path)
        if not pattern.fullmatch(name):
            read.problems.append(FileProblem(read.relative, 1,
                                             f"“{name}” is not a usable {what} name."))
        located = read.clean()
        if located is not None:
            found[name] = (read, located)
    return found


# =============================================================================
# Core Logic
# =============================================================================

def assemble_template(base: Path, folder: Path | None, spec: Record, reader: Reader,
                      inside: Callable[[Path], bool]) -> tuple[dict[str, Any] | None,
                                                               list[tuple[str, Path, Read]]]:
    """Read a template, from one file or a ``.d`` folder, and check it as a whole.

    Returns the template's values (``None`` when anything is wrong) and every file read, with
    its problems, for the Config page.
    """
    base_read = reader(base, spec)
    reads: list[tuple[str, Path, Read]] = [("template", base, base_read)]
    questions: dict[str, tuple[Read, Located]] = {}
    presets  : dict[str, tuple[Read, Located]] = {}
    if folder is not None:
        variable  = re.compile(VARIABLE.pattern or "")
        questions = _gather(folder / SURVEY_FOLDER, QUESTION, variable, "question",
                            reader, inside, reads)
        presets   = _gather(folder / PRESETS_FOLDER, PRESET, PRESET_NAME, "preset",
                            reader, inside, reads)
    located = base_read.clean()
    if located is None or any(read.problems for _, _, read in reads):
        return None, reads

    merged = dict(located.value)
    for part, pieces in (("survey", questions), ("presets", presets)):
        written = dict(merged.get(part, {}))
        for name, (read, piece) in pieces.items():
            if name in written:
                _problem(read, piece, (), f"“{name}” is also in {base_read.relative}.")
            written[name] = piece.value
        if written:
            merged[part] = written
    if any(read.problems for _, _, read in reads):
        return None, reads

    for problem in survey_fits(merged, ()):
        path   = problem.path
        pieces = questions if path[:1] == ("survey",) else presets if path[:1] == ("presets",) \
            else {}
        owner  = pieces.get(str(path[1])) if len(path) > 1 else None
        if owner is not None:
            _problem(owner[0], owner[1], path[2:], problem.message)
        else:
            _problem(base_read, located, path, problem.message)
    return (None if any(read.problems for _, _, read in reads) else merged), reads


def gather_keys(folder: Path, reader: Reader, inside: Callable[[Path], bool],
                ) -> tuple[dict[str, tuple[Read, Located]], list[tuple[str, Path, Read]]]:
    """Keys written one per file in ``keys.d/``."""
    reads: list[tuple[str, Path, Read]] = []
    return _gather(folder / KEYS_FOLDER, KEY, KEY_NAME, "key", reader, inside, reads), reads
