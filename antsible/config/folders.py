"""``.d`` folders: one thing split into one file per piece, so pieces can be shared.

A template is either ``templates/<name>.yml`` or a folder ``templates/<name>.d/`` holding
``template.yml`` plus ``survey.d/`` (one question per file) and ``presets.d/`` (one preset per
file). Credentials may likewise be split into ``credentials.d/`` beside ``credentials.yml``. A
piece's name is its file name, less any leading number used to order it (``10-ticket.yml`` is the
question ``ticket``). Because each piece is a file of its own, one piece can be a link to a file
under the organization's ``shared/`` folder, and many templates then use the same question."""

# =============================================================================
# Imports
# =============================================================================

import re

from collections.abc import Callable
from dataclasses     import dataclass
from pathlib         import Path
from typing          import Any, Protocol

from antsible.config.kinds      import CREDENTIAL, VARIABLE
from antsible.config.model      import FileProblem
from antsible.config.schema     import Record
from antsible.config.schedules  import SCHEDULE_FILE, schedule_fits
from antsible.config.survey     import PRESET, QUESTION, survey_fits
from antsible.config.workflows  import STEP, STEP_NAME, WORKFLOW_FILE, workflow_fits
from antsible.config.yaml_lines import Located


# =============================================================================
# Constants
# =============================================================================

TEMPLATE_PIECE = "template.yml"
SURVEY_FOLDER  = "survey.d"
PRESETS_FOLDER = "presets.d"
STEPS_FOLDER   = "steps.d"
WORKFLOW_PIECE = "workflow.yml"
CREDENTIALS_FOLDER = "credentials.d"
FOLDER_SUFFIX  = ".d"
SHARED_FOLDER  = "shared"

ORDER_PREFIX = re.compile(r"^\d+[-_ ]")
PRESET_NAME  = re.compile(r"[a-z0-9][a-z0-9_-]{0,62}")
CREDENTIAL_NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,62}")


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

@dataclass(frozen=True)
class Part:
    """One kind of piece a ``.d`` folder may hold: the field it fills and how to read it."""

    field  : str
    folder : str
    spec   : Record
    pattern: re.Pattern[str]
    what   : str


QUESTION_PART = Part("survey", SURVEY_FOLDER, QUESTION, re.compile(VARIABLE.pattern or ""),
                     "question")
PRESET_PART   = Part("presets", PRESETS_FOLDER, PRESET, PRESET_NAME, "preset")


def assemble(kind: str, base: Path, folder: Path | None, spec: Record, parts: tuple[Part, ...],
             whole: Callable[[dict[str, Any], tuple[Any, ...]], list[Any]], reader: Reader,
             inside: Callable[[Path], bool]) -> tuple[dict[str, Any] | None,
                                                      list[tuple[str, Path, Read]]]:
    """Read a thing from one file or a ``.d`` folder of pieces, then check it as a whole.

    Returns its values (``None`` when anything is wrong) and every file read, with its
    problems, for the Config page. Problems from ``whole`` are shown in the piece they concern.
    """
    base_read = reader(base, spec)
    reads: list[tuple[str, Path, Read]] = [(kind, base, base_read)]
    gathered = {part.field: _gather(folder / part.folder, part.spec, part.pattern, part.what,
                                    reader, inside, reads) if folder is not None else {}
                for part in parts}
    located = base_read.clean()
    if located is None or any(read.problems for _, _, read in reads):
        return None, reads

    merged = dict(located.value)
    for field, pieces in gathered.items():
        written = dict(merged.get(field, {}))
        for name, (read, piece) in pieces.items():
            if name in written:
                _problem(read, piece, (), f"“{name}” is also in {base_read.relative}.")
            written[name] = piece.value
        if written:
            merged[field] = written
    if any(read.problems for _, _, read in reads):
        return None, reads

    for problem in whole(merged, ()):
        path  = problem.path
        owner = gathered.get(str(path[0]), {}).get(str(path[1])) if len(path) > 1 else None
        if owner is not None:
            _problem(owner[0], owner[1], path[2:], problem.message)
        else:
            _problem(base_read, located, path, problem.message)
    return (None if any(read.problems for _, _, read in reads) else merged), reads


def assemble_workflow(base: Path, folder: Path | None, reader: Reader,
                      inside: Callable[[Path], bool]) -> tuple[dict[str, Any] | None,
                                                               list[tuple[str, Path, Read]]]:
    """A workflow, from ``<name>.yml`` or ``<name>.d/`` with ``workflow.yml`` and ``steps.d/``."""
    steps = Part("steps", STEPS_FOLDER, STEP, re.compile(STEP_NAME), "step")
    return assemble("workflow", base, folder, WORKFLOW_FILE, (steps, QUESTION_PART, PRESET_PART),
                    workflow_fits, reader, inside)


def assemble_schedule(base: Path, folder: Path | None, reader: Reader,
                      inside: Callable[[Path], bool]) -> tuple[dict[str, Any] | None,
                                                               list[tuple[str, Path, Read]]]:
    """A schedule, from ``<name>.yml`` (a schedule has no pieces)."""
    return assemble("schedule", base, None, SCHEDULE_FILE, (), schedule_fits, reader, inside)


def assemble_template(base: Path, folder: Path | None, spec: Record, reader: Reader,
                      inside: Callable[[Path], bool]) -> tuple[dict[str, Any] | None,
                                                               list[tuple[str, Path, Read]]]:
    """A template, from ``<name>.yml`` or ``<name>.d/`` with ``template.yml``."""
    return assemble("template", base, folder, spec, (QUESTION_PART, PRESET_PART), survey_fits,
                    reader, inside)


def gather_credentials(folder: Path, reader: Reader, inside: Callable[[Path], bool],
                ) -> tuple[dict[str, tuple[Read, Located]], list[tuple[str, Path, Read]]]:
    """Credentials written one per file in ``credentials.d/``."""
    reads: list[tuple[str, Path, Read]] = []
    return _gather(folder / CREDENTIALS_FOLDER, CREDENTIAL, CREDENTIAL_NAME, "credential", reader,
                   inside, reads), reads
