"""The artifact store: files runs leave behind, and versioned files people keep for runs.

*From runs:* each run gets a private folder named in ``ANTSIBLE_ARTIFACTS``; when the run ends,
the plain files a playbook left there are kept with the run (links and special files are
not), each with its size and SHA-256, within a size limit, and offered on the run page.

*For runs:* people upload named, versioned files to a project (installers, bundles). A run of
that project may read them, by name and version, through the ``antsible_artifact`` lookup,
which finds them in the folder named in ``ANTSIBLE_ARTIFACT_LIBRARY``. Uploads stream to disk
with their SHA-256 worked out on the way, and a version, once kept, is never overwritten.
"""

# =============================================================================
# Imports
# =============================================================================

import hashlib
import json
import os
import re
import shutil
import tempfile
import time

from pathlib import Path
from typing  import Any, Protocol


# =============================================================================
# Constants
# =============================================================================

ORGS_FOLDER     = "orgs"
FOLDER          = "artifacts"
RUNS_FOLDER     = "runs"
LIBRARY_FOLDER  = "library"
MANIFEST        = "manifest.json"
META            = "meta.json"
RUN_LIMIT       = 256 * 1024 * 1024
RUN_FILES       = 200
UPLOAD_LIMIT    = 1024 * 1024 * 1024
CHUNK           = 1024 * 1024
NAME            = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,99}$")
VERSION         = re.compile(r"^[0-9A-Za-z][0-9A-Za-z.+_-]{0,63}$")
FILE_NAME       = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._ +-]{0,199}$")
SLUG            = re.compile(r"^[a-z0-9][a-z0-9-]{0,62}$")
RUN_ID          = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,200}$")


# =============================================================================
# Types
# =============================================================================

class Readable(Protocol):
    """Anything bytes can be read from, such as a request body."""

    def read(self, size: int = -1, /) -> bytes: ...


class ArtifactProblem(Exception):
    """An artifact could not be kept or found. The message is safe to show."""


# =============================================================================
# Helpers
# =============================================================================

def _now() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())


def version_key(version: str) -> list[tuple[int, Any]]:
    """Sorts versions as people expect: 1.10 after 1.9, numbers before words."""
    return [(0, int(part)) if part.isdigit() else (1, part)
            for part in re.split(r"[.+_-]", version)]


def _sha256(path: Path) -> str:
    found = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(CHUNK), b""):
            found.update(chunk)
    return found.hexdigest()


def _write_json(path: Path, value: Any) -> None:
    temporary = path.with_suffix(".tmp")
    temporary.write_text(json.dumps(value))
    os.chmod(temporary, 0o600)
    os.replace(temporary, path)


# =============================================================================
# Core Logic
# =============================================================================

class ArtifactStore:
    """Keeps run artifacts and each project's library of versioned files."""

    def __init__(self, state_dir: Path) -> None:
        self._root = state_dir / ORGS_FOLDER

    def _base(self, organization: str) -> Path:
        if not SLUG.match(organization):
            raise ArtifactProblem("There is no such organization.")
        return self._root / organization / FOLDER

    # -- from runs ------------------------------------------------------------

    def _run_folder(self, organization: str, run_id: str) -> Path:
        if not RUN_ID.match(run_id):
            raise ArtifactProblem("There is no such run.")
        return self._base(organization) / RUNS_FOLDER / run_id

    def keep_run(self, organization: str, run_id: str, left: Path) -> list[dict[str, Any]]:
        """Keep the plain files a run left in ``left``, up to the limits. Returns what was
        kept, and notes what was not."""
        if not left.is_dir():
            return []
        kept: list[dict[str, Any]] = []
        skipped: list[str] = []
        total = 0
        target = self._run_folder(organization, run_id) / "files"
        for path in sorted(left.rglob("*")):
            relative = path.relative_to(left).as_posix()
            if path.is_symlink() or not path.is_file():
                if path.is_symlink() or (path.exists() and not path.is_dir()):
                    skipped.append(f"{relative} (not a plain file)")
                continue
            if any(part.startswith(".") for part in path.relative_to(left).parts):
                continue
            size = path.stat().st_size
            if len(kept) >= RUN_FILES or total + size > RUN_LIMIT:
                skipped.append(f"{relative} (over the limit)")
                continue
            landing = target / relative
            landing.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
            shutil.copyfile(path, landing, follow_symlinks=False)
            os.chmod(landing, 0o600)
            total += size
            kept.append({"name": relative, "size": size, "sha256": _sha256(landing)})
        if kept or skipped:
            _write_json(self._run_folder(organization, run_id) / MANIFEST,
                        {"files": kept, "skipped": skipped, "at": _now()})
        return kept

    def run_files(self, organization: str, run_id: str) -> dict[str, Any]:
        """What a run left, as kept."""
        try:
            found = json.loads((self._run_folder(organization, run_id) / MANIFEST).read_text())
        except (OSError, ValueError, ArtifactProblem):
            return {"files": [], "skipped": []}
        return found if isinstance(found, dict) else {"files": [], "skipped": []}

    def run_file(self, organization: str, run_id: str, name: str) -> Path | None:
        """One kept file of a run, only if the manifest lists it."""
        listed = {item["name"] for item in self.run_files(organization, run_id)["files"]}
        if name not in listed:
            return None
        path = self._run_folder(organization, run_id) / "files" / name
        return path if path.is_file() and not path.is_symlink() else None

    def forget_run(self, organization: str, run_id: str) -> None:
        """Remove what a run left, with the run."""
        try:
            shutil.rmtree(self._run_folder(organization, run_id), ignore_errors=True)
        except ArtifactProblem:
            return

    # -- for runs -------------------------------------------------------------

    def library_folder(self, organization: str, project: str) -> Path:
        """Where a project's versioned files are, as runs see it."""
        if not SLUG.match(project):
            raise ArtifactProblem("There is no such project.")
        return self._base(organization) / LIBRARY_FOLDER / project

    def library(self, organization: str, project: str) -> list[dict[str, Any]]:
        """A project's artifacts, each with its versions, newest first."""
        folder = self.library_folder(organization, project)
        found = []
        for named in sorted(folder.iterdir()) if folder.is_dir() else []:
            versions = []
            for version in named.iterdir() if named.is_dir() else []:
                try:
                    versions.append(json.loads((version / META).read_text()))
                except (OSError, ValueError):
                    continue
            if versions:
                versions.sort(key=lambda item: version_key(item["version"]), reverse=True)
                found.append({"name": named.name, "versions": versions})
        return found

    def save(self, organization: str, project: str, name: str, version: str, file_name: str,
             stream: Readable, length: int, who: str, note: str = "") -> dict[str, Any]:
        """Keep an uploaded file as a new version. Read from ``stream``, ``length`` bytes."""
        if not NAME.match(name):
            raise ArtifactProblem("A name is letters, digits, dots, dashes and _.")
        if not VERSION.match(version):
            raise ArtifactProblem("A version is letters, digits and . + - _, such as 1.2.0.")
        file_name = os.path.basename(file_name or name)
        if not FILE_NAME.match(file_name):
            file_name = name
        if not 0 < length <= UPLOAD_LIMIT:
            raise ArtifactProblem(f"A file may be up to {UPLOAD_LIMIT // (1024 * 1024)} MiB.")
        if len(note) > 500:
            raise ArtifactProblem("A note is at most 500 characters.")
        folder = self.library_folder(organization, project) / name / version
        if folder.exists():
            raise ArtifactProblem(f"{name} {version} is already kept; give the new one another "
                                  f"version.")
        folder.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        staging = Path(tempfile.mkdtemp(prefix=".upload-", dir=folder.parent))
        try:
            digest, left = hashlib.sha256(), length
            with (staging / file_name).open("wb") as sink:
                while left:
                    chunk = stream.read(min(CHUNK, left))
                    if not chunk:
                        raise ArtifactProblem("The upload stopped before the end.")
                    digest.update(chunk)
                    sink.write(chunk)
                    left -= len(chunk)
            os.chmod(staging / file_name, 0o600)
            meta = {"name": name, "version": version, "file": file_name, "size": length,
                    "sha256": digest.hexdigest(), "by": who, "at": _now(), "note": note}
            _write_json(staging / META, meta)
            try:
                os.rename(staging, folder)
            except OSError as error:
                raise ArtifactProblem(f"{name} {version} is already kept.") from error
        finally:
            shutil.rmtree(staging, ignore_errors=True)
        return meta

    def file_of(self, organization: str, project: str, name: str,
                version: str) -> tuple[Path, dict[str, Any]] | None:
        """One version's file and what is known of it."""
        if not NAME.match(name) or not VERSION.match(version):
            return None
        folder = self.library_folder(organization, project) / name / version
        try:
            meta = json.loads((folder / META).read_text())
        except (OSError, ValueError):
            return None
        path = folder / meta.get("file", "")
        if not FILE_NAME.match(meta.get("file", "")) or path.is_symlink() or not path.is_file():
            return None
        return path, meta

    def delete(self, organization: str, project: str, name: str, version: str) -> bool:
        """Remove one version. False when there was none."""
        if self.file_of(organization, project, name, version) is None:
            return False
        folder = self.library_folder(organization, project) / name
        shutil.rmtree(folder / version)
        if folder.is_dir() and not any(folder.iterdir()):
            folder.rmdir()
        return True
