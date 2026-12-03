"""Launch records on disk: one JSON file per launch, and its output, in the organization's state
folder. Readable only by the server's user."""

# =============================================================================
# Imports
# =============================================================================

import json
import os
import tempfile

from dataclasses import asdict
from pathlib     import Path

from antsible.running.launches import LaunchRecord


# =============================================================================
# Constants
# =============================================================================

ORGS_FOLDER   = "orgs"
LAUNCH_FOLDER = "launches"


# =============================================================================
# Core Logic
# =============================================================================

class LaunchRecords:
    """Every organization's launch records, under ``state_dir``."""

    def __init__(self, state_dir: Path) -> None:
        self.root = state_dir / ORGS_FOLDER

    def folder(self, organization: str) -> Path:
        """The organization's launches folder, made on first use."""
        folder = self.root / organization / LAUNCH_FOLDER
        folder.mkdir(mode=0o700, parents=True, exist_ok=True)
        return folder

    def every_folder(self) -> list[Path]:
        """Every organization's launches folder that exists."""
        return [*self.root.glob(f"*/{LAUNCH_FOLDER}")]

    def output(self, organization: str, run_id: str) -> Path:
        """Where a launch's errors from Ansible are written (its console output is not kept)."""
        return self.folder(organization) / f"{run_id}.out"

    def save(self, record: LaunchRecord) -> None:
        """Replace a launch's record in one step."""
        path = self.folder(record.organization) / f"{record.run_id}.json"
        # A temporary file of its own (made readable only by the server's user), so two saves
        # at once never share one.
        handle, temporary = tempfile.mkstemp(dir=path.parent, prefix=f".{record.run_id}.",
                                             suffix=".tmp")
        try:
            with os.fdopen(handle, "w") as out:
                out.write(json.dumps(asdict(record)))
            os.replace(temporary, path)
        except BaseException:
            Path(temporary).unlink(missing_ok=True)
            raise

    def every_record(self) -> list[LaunchRecord]:
        """Every organization's launch records that can be read."""
        found = []
        for folder in self.every_folder():
            for path in folder.glob("*.json"):
                record = self.read(folder.parent.name, path.stem)
                if record is not None:
                    found.append(record)
        return found

    def read(self, organization: str, run_id: str) -> LaunchRecord | None:
        """How a launch in this organization went, or ``None`` for a run Antsible did not start."""
        path = self.root / organization / LAUNCH_FOLDER / f"{run_id}.json"
        try:
            return LaunchRecord(**json.loads(path.read_text()))
        except (OSError, ValueError, TypeError):
            return None

    def remove(self, organization: str, run_id: str) -> None:
        """Remove a launch's record and output."""
        for suffix in (".json", ".out"):
            (self.folder(organization) / f"{run_id}{suffix}").unlink(missing_ok=True)
