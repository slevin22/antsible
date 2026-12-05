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
import secrets
import shutil
import stat
import tempfile
import threading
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
# All of an organization's kept files together, and the room an upload must leave on the disk
# for everything else (runs, logs, the config's history).
ORG_LIMIT       = 20 * 1024 * 1024 * 1024
KEEP_FREE       = 1024 * 1024 * 1024
CHUNK           = 1024 * 1024
NAME            = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,99}$")
VERSION         = re.compile(r"^[0-9A-Za-z][0-9A-Za-z.+_-]{0,63}$")
FILE_NAME       = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._ +-]{0,199}$")
SLUG            = re.compile(r"^[a-z0-9][a-z0-9_-]{0,62}$")
RUN_ID          = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,200}$")
RESERVED        = frozenset({META, "meta.tmp"})
# Which versions a run read (written by the antsible_artifact lookup in its artifacts folder),
# and where the server keeps when each version was last read, and by which templates.
READ_NOTE       = ".antsible-read"
READ_NOTE_LIMIT = 64 * 1024
USAGE_FOLDER    = "usage"
# The organization's public artifacts, tied to no project: each version has a link (a random
# token) that downloads it without signing in. ``PUBLIC`` stands for them where a project's
# slug would go.
PUBLIC          = ""
PUBLIC_FOLDER   = "public"
LINK            = re.compile(r"^[A-Za-z0-9_-]{32}$")
LINK_INDEX_S    = 2.0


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
        self._usage_lock = threading.Lock()
        # Public links to where they lead, worked out again when one is not found (at most so
        # often, so unknown links cannot keep the disk busy).
        self._links: dict[str, Path] = {}
        self._links_at = 0.0

    def _base(self, organization: str) -> Path:
        if not SLUG.fullmatch(organization):
            raise ArtifactProblem("There is no such organization.")
        return self._root / organization / FOLDER

    # -- from runs ------------------------------------------------------------

    def _run_folder(self, organization: str, run_id: str) -> Path:
        if not RUN_ID.fullmatch(run_id):
            raise ArtifactProblem("There is no such run.")
        return self._base(organization) / RUNS_FOLDER / run_id

    def keep_run(self, organization: str, run_id: str, left: Path) -> list[dict[str, Any]]:
        """Keep the plain files a run left in ``left``, up to the limits. Returns what was
        kept, and notes what was not.

        The folder is the run's, so nothing in it is trusted: folders are walked without
        following links, and each file is opened without following one and checked to be a
        plain file on the open handle itself, so it cannot be swapped between check and copy.
        """
        if left.is_symlink() or not left.is_dir():
            return []
        kept: list[dict[str, Any]] = []
        skipped: list[str] = []
        total = 0
        target = self._run_folder(organization, run_id) / "files"
        for folder, folders, files in os.walk(left, followlinks=False):
            folders[:] = sorted(name for name in folders if not name.startswith("."))
            for name in sorted(files):
                path = Path(folder) / name
                relative = path.relative_to(left).as_posix()
                if name.startswith("."):
                    continue
                if len(kept) >= RUN_FILES:
                    skipped.append(f"{relative} (over the limit)")
                    continue
                found = self._copy_plain(path, target / relative, RUN_LIMIT - total)
                if isinstance(found, str):
                    skipped.append(f"{relative} ({found})")
                    continue
                size, digest = found
                total += size
                kept.append({"name": relative, "size": size, "sha256": digest})
        if kept or skipped:
            _write_json(self._run_folder(organization, run_id) / MANIFEST,
                        {"files": kept, "skipped": skipped, "at": _now()})
        return kept

    @staticmethod
    def _copy_plain(source: Path, landing: Path, room: int) -> tuple[int, str] | str:
        """Copy one plain file without following links; its size and SHA-256, or why not."""
        try:
            descriptor = os.open(source, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
        except OSError:
            return "not a plain file"
        try:
            info = os.fstat(descriptor)
            if not stat.S_ISREG(info.st_mode):
                return "not a plain file"
            if info.st_size > room:
                return "over the limit"
            landing.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
            digest, copied = hashlib.sha256(), 0
            out = os.open(landing, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
            try:
                while chunk := os.read(descriptor, CHUNK):
                    copied += len(chunk)
                    if copied > room:
                        raise OSError("grew past the limit")
                    digest.update(chunk)
                    os.write(out, chunk)
            except OSError:
                os.close(out)
                landing.unlink(missing_ok=True)
                return "over the limit"
            os.close(out)
            return copied, digest.hexdigest()
        finally:
            os.close(descriptor)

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
        if not SLUG.fullmatch(project):
            raise ArtifactProblem("There is no such project.")
        return self._base(organization) / LIBRARY_FOLDER / project

    def _shelf(self, organization: str, project: str) -> Path:
        """Where a project's versioned files are kept, or (``PUBLIC``) the organization's
        public ones."""
        if project == PUBLIC:
            return self._base(organization) / PUBLIC_FOLDER
        return self.library_folder(organization, project)

    def library_size(self, organization: str) -> int:
        """The bytes every project of an organization keeps, from each version's record."""
        total = 0
        base  = self._base(organization)
        for meta in [*(base / LIBRARY_FOLDER).glob(f"*/*/*/{META}"),
                     *(base / PUBLIC_FOLDER).glob(f"*/*/{META}")]:
            try:
                size = json.loads(meta.read_text()).get("size", 0)
            except (OSError, ValueError, AttributeError):
                continue
            total += size if isinstance(size, int) and size > 0 else 0
        return total

    def library(self, organization: str, project: str) -> list[dict[str, Any]]:
        """A project's artifacts, each with its versions, newest first. Each version says when
        it was last read (``last_read``: by a run or a download, or None) and the templates whose
        runs read it (``read_by``, slugs)."""
        folder = self._shelf(organization, project)
        usage  = self._usage(organization, project)
        found = []
        for named in sorted(folder.iterdir()) if folder.is_dir() else []:
            versions = []
            for version in named.iterdir() if named.is_dir() else []:
                try:
                    meta = json.loads((version / META).read_text())
                except (OSError, ValueError):
                    continue
                used = usage.get(f"{named.name}@{version.name}", {})
                meta["last_read"] = used.get("read")
                meta["read_by"]   = sorted(used.get("templates", {}))
                versions.append(meta)
            if versions:
                versions.sort(key=lambda item: version_key(item["version"]), reverse=True)
                found.append({"name": named.name, "versions": versions})
        return found

    def _usage_file(self, organization: str, project: str) -> Path:
        if project == PUBLIC:
            return self._base(organization) / USAGE_FOLDER / ".public.json"
        if not SLUG.fullmatch(project):
            raise ArtifactProblem("There is no such project.")
        return self._base(organization) / USAGE_FOLDER / f"{project}.json"

    def _usage(self, organization: str, project: str) -> dict[str, Any]:
        try:
            found = json.loads(self._usage_file(organization, project).read_text())
        except (OSError, ValueError):
            return {}
        return found if isinstance(found, dict) else {}

    def note_read(self, organization: str, project: str, read: list[tuple[str, str]],
                  template: str = "") -> None:
        """Record that these (name, version) were read now: by a run of ``template``, or (with
        no template) downloaded. Versions not kept are left out."""
        kept = [(name, version) for name, version in dict.fromkeys(read)
                if NAME.fullmatch(name) and VERSION.fullmatch(version)
                and (self._shelf(organization, project) / name / version / META).is_file()]
        if not kept:
            return
        with self._usage_lock:
            usage = self._usage(organization, project)
            for name, version in kept:
                entry = usage.setdefault(f"{name}@{version}", {})
                entry["read"] = _now()
                if template and SLUG.fullmatch(template):
                    entry.setdefault("templates", {})[template] = _now()
            path = self._usage_file(organization, project)
            path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
            _write_json(path, usage)

    def note_run_reads(self, organization: str, project: str, template: str,
                       left: Path) -> None:
        """Record what a run's antsible_artifact lookups read, from the note they left in its
        artifacts folder. The folder is the run's, so the note is read without following a
        link, only so far, and only versions the project keeps count."""
        try:
            descriptor = os.open(left / READ_NOTE, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
        except OSError:
            return
        try:
            if not stat.S_ISREG(os.fstat(descriptor).st_mode):
                return
            text = os.read(descriptor, READ_NOTE_LIMIT).decode("utf-8", "replace")
        finally:
            os.close(descriptor)
        read = []
        for line in text.splitlines():
            try:
                item = json.loads(line)
            except ValueError:
                continue
            if isinstance(item, dict) and isinstance(item.get("name"), str) \
                    and isinstance(item.get("version"), str):
                read.append((item["name"], item["version"]))
        self.note_read(organization, project, read, template)

    def save(self, organization: str, project: str, name: str, version: str, file_name: str,
             stream: Readable, length: int, who: str, note: str = "") -> dict[str, Any]:
        """Keep an uploaded file as a new version. Read from ``stream``, ``length`` bytes."""
        if not NAME.fullmatch(name):
            raise ArtifactProblem("A name is letters, digits, dots, dashes and _.")
        if not VERSION.fullmatch(version):
            raise ArtifactProblem("A version is letters, digits and . + - _, such as 1.2.0.")
        file_name = os.path.basename(file_name or name)
        if not FILE_NAME.fullmatch(file_name) or file_name.lower() in RESERVED:
            file_name = f"{name}.bin" if file_name.lower() in RESERVED else name
        if not 0 < length <= UPLOAD_LIMIT:
            raise ArtifactProblem(f"A file may be up to {UPLOAD_LIMIT // (1024 * 1024)} MiB.")
        if len(note) > 500:
            raise ArtifactProblem("A note is at most 500 characters.")
        if self.library_size(organization) + length > ORG_LIMIT:
            raise ArtifactProblem(f"The organization's kept files would pass "
                                  f"{ORG_LIMIT // 1024 ** 3} GiB; remove old versions first.")
        base = self._base(organization)
        base.mkdir(mode=0o700, parents=True, exist_ok=True)
        if shutil.disk_usage(base).free - length < KEEP_FREE:
            raise ArtifactProblem("The server's disk is nearly full; this file is not kept.")
        folder = self._shelf(organization, project) / name / version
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
            if project == PUBLIC:
                meta["link"] = secrets.token_urlsafe(24)
                self._links_at = 0.0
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
        if not NAME.fullmatch(name) or not VERSION.fullmatch(version):
            return None
        folder = self._shelf(organization, project) / name / version
        try:
            meta = json.loads((folder / META).read_text())
        except (OSError, ValueError):
            return None
        path = folder / meta.get("file", "")
        if not FILE_NAME.fullmatch(meta.get("file", "")) or path.is_symlink() or not path.is_file():
            return None
        return path, meta

    def delete(self, organization: str, project: str, name: str, version: str) -> bool:
        """Remove one version. False when there was none."""
        if self.file_of(organization, project, name, version) is None:
            return False
        folder = self._shelf(organization, project) / name
        shutil.rmtree(folder / version)
        with self._usage_lock:
            usage = self._usage(organization, project)
            if usage.pop(f"{name}@{version}", None) is not None:
                _write_json(self._usage_file(organization, project), usage)
        if folder.is_dir() and not any(folder.iterdir()):
            folder.rmdir()
        return True

    # -- public links ---------------------------------------------------------

    def copy_public(self, organization: str, project: str, name: str, version: str,
                    public_name: str, who: str, note: str = "") -> dict[str, Any]:
        """Put a copy of a project's version among the organization's public artifacts, under
        ``public_name`` (the same name when empty) and the same version, with a link. The copy
        must have the checksum the original has, or it is not kept. Refused when that public
        name and version are already kept."""
        found = self.file_of(organization, project, name, version)
        if found is None or project == PUBLIC:
            raise ArtifactProblem("There is no such version.")
        path, source = found
        public_name = public_name or name
        with path.open("rb") as handle:
            meta = self.save(organization, PUBLIC, public_name, version, source["file"], handle,
                             source["size"], who, note)
        if meta["sha256"] != source["sha256"]:
            self.delete(organization, PUBLIC, public_name, version)
            raise ArtifactProblem(f"{name} {version} changed while it was copied; try again.")
        return meta

    def new_link(self, organization: str, name: str, version: str) -> str | None:
        """Give a public version a new link; the old one stops working. None when there is no
        such version."""
        found = self.file_of(organization, PUBLIC, name, version)
        if found is None:
            return None
        meta = {**found[1], "link": secrets.token_urlsafe(24)}
        _write_json(found[0].parent / META, meta)
        self._links_at = 0.0
        return str(meta["link"])

    def by_link(self, token: str) -> tuple[Path, dict[str, Any]] | None:
        """The public version a link leads to, and what is known of it, or None."""
        if not LINK.fullmatch(token):
            return None
        folder = self._links.get(token)
        if folder is None and time.monotonic() - self._links_at >= LINK_INDEX_S:
            self._links_at = time.monotonic()
            links: dict[str, Path] = {}
            for meta_file in self._root.glob(f"*/{FOLDER}/{PUBLIC_FOLDER}/*/*/{META}"):
                try:
                    link = json.loads(meta_file.read_text()).get("link")
                except (OSError, ValueError, AttributeError):
                    continue
                if isinstance(link, str) and LINK.fullmatch(link):
                    links[link] = meta_file.parent
            self._links = links
            folder = links.get(token)
        if folder is None:
            return None
        organization = folder.parents[3].name
        found = self.file_of(organization, PUBLIC, folder.parent.name, folder.name)
        # A link given a new one since the index was made leads nowhere.
        if found is None or found[1].get("link") != token:
            return None
        return found
