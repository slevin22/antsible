"""Each organization's library of Ansible collections: installed from Galaxy, kept on disk, and
given to each run only as its project ticked them.

``library.yml`` says which collections and versions the library holds; installing fetches each
with ``ansible-galaxy`` (and what it depends on) into its own folder, in the background. A run
gets a collections folder of its own that links in just its project's collections, so runs
never wait on Galaxy and see nothing they did not ask for. Galaxy searches go to one fixed
address, with a time limit and a size cap.
"""

# =============================================================================
# Imports
# =============================================================================

import json
import os
import shutil
import subprocess
import threading
import time
import urllib.parse
import urllib.request

from dataclasses import asdict, dataclass
from pathlib     import Path
from typing      import Any


# =============================================================================
# Constants
# =============================================================================

GALAXY          = "https://galaxy.ansible.com"
SEARCH_PATH     = "/api/v3/plugin/ansible/search/collection-versions/"
SEARCH_LIMIT    = 25
SEARCH_TIMEOUT  = 10
SEARCH_BYTES    = 2 * 1024 * 1024
SEARCH_CACHE_S  = 300
INSTALL_TIMEOUT = 600
OUTPUT_LIMIT    = 4000
ORGS_FOLDER     = "orgs"
LIBRARY_FOLDER  = "library"
STATUS_FILE     = "status.json"

NEVER      = "not installed"
INSTALLING = "installing"
INSTALLED  = "installed"
FAILED     = "failed"


# =============================================================================
# Types
# =============================================================================

@dataclass(frozen=True)
class InstallStatus:
    """How one collection version's install went."""

    state  : str
    at     : str = ""
    message: str = ""


# =============================================================================
# Helpers
# =============================================================================

def _now() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())


def _result_view(item: dict[str, Any]) -> dict[str, Any] | None:
    found = item.get("collection_version")
    if not isinstance(found, dict):
        return None
    return {
        "name"        : f"{found.get('namespace', '')}.{found.get('name', '')}",
        "version"     : str(found.get("version", "")),
        "description" : str(found.get("description", ""))[:400],
        "tags"        : [tag.get("name", "") for tag in found.get("tags", [])
                         if isinstance(tag, dict)][:10],
        "dependencies": list((found.get("dependencies") or {}).keys())[:20],
        "requires"    : str(found.get("requires_ansible", "")),
        "deprecated"  : bool(item.get("is_deprecated")),
        "signed"      : bool(item.get("is_signed")),
    }


# =============================================================================
# Core Logic
# =============================================================================

class Library:
    """Installs library collections and builds each run's collections folder."""

    def __init__(self, state_dir: Path) -> None:
        self._root    = state_dir / ORGS_FOLDER
        self._lock    = threading.Lock()
        self._busy    : set[tuple[str, str, str]] = set()
        self._searches: dict[str, tuple[float, list[dict[str, Any]]]] = {}

    # -- installed collections ------------------------------------------------

    def _folder(self, organization: str, name: str, version: str) -> Path:
        return self._root / organization / LIBRARY_FOLDER / name / version

    def status(self, organization: str, name: str, version: str) -> InstallStatus:
        """How a collection version's install stands."""
        if (organization, name, version) in self._busy:
            return InstallStatus(INSTALLING)
        try:
            folder = self._folder(organization, name, version)
            saved  = json.loads((folder / STATUS_FILE).read_text())
            return InstallStatus(**saved)
        except (OSError, ValueError, TypeError):
            return InstallStatus(NEVER)

    def install(self, organization: str, name: str, version: str) -> bool:
        """Start installing a collection version and what it needs. False when it is already
        being installed."""
        key = (organization, name, version)
        with self._lock:
            if key in self._busy:
                return False
            self._busy.add(key)
        threading.Thread(target=self._install, args=key, daemon=True,
                         name=f"install-{name}").start()
        return True

    def _install(self, organization: str, name: str, version: str) -> None:
        folder = self._folder(organization, name, version)
        try:
            staging = folder.with_name(f".{version}.installing")
            shutil.rmtree(staging, ignore_errors=True)
            staging.mkdir(mode=0o700, parents=True)
            program = shutil.which("ansible-galaxy") or "ansible-galaxy"
            env = {"PATH": os.environ.get("PATH", "/usr/bin:/bin"), "HOME": str(staging),
                   "LANG": "C.UTF-8", "ANSIBLE_GALAXY_SERVER": GALAXY}
            try:
                # A list, never a shell; the name and version were checked by the config schema.
                done = subprocess.run([program, "collection", "install", f"{name}:=={version}",  # noqa: S603
                                       "-p", str(staging / "collections")], env=env,
                                      capture_output=True, text=True, timeout=INSTALL_TIMEOUT,
                                      check=False)
                ok, said = done.returncode == 0, (done.stdout + done.stderr)[-OUTPUT_LIMIT:]
            except subprocess.TimeoutExpired:
                ok, said = False, "ansible-galaxy took too long and was stopped."
            if ok:
                shutil.rmtree(folder, ignore_errors=True)
                os.replace(staging, folder)
            else:
                shutil.rmtree(staging, ignore_errors=True)
                folder.mkdir(mode=0o700, parents=True, exist_ok=True)
            status = InstallStatus(INSTALLED if ok else FAILED, _now(), said.strip())
            (folder / STATUS_FILE).write_text(json.dumps(asdict(status)))
        finally:
            with self._lock:
                self._busy.discard((organization, name, version))

    def collections_path(self, organization: str, wanted: dict[str, str], into: Path) -> Path:
        """Make ``into`` a collections folder holding just the wanted collections (and what
        they pulled in), as links to the library's installed copies. Returns it."""
        target = into / "ansible_collections"
        target.mkdir(mode=0o700, parents=True, exist_ok=True)
        for name, version in wanted.items():
            folder    = self._folder(organization, name, version)
            installed = folder / "collections" / "ansible_collections"
            if not installed.is_dir():
                continue
            for namespace in installed.iterdir():
                for collection in namespace.iterdir() if namespace.is_dir() else []:
                    link = target / namespace.name / collection.name
                    if link.exists() or link.is_symlink():
                        continue
                    link.parent.mkdir(mode=0o700, exist_ok=True)
                    link.symlink_to(collection, target_is_directory=True)
        return into

    # -- Galaxy ---------------------------------------------------------------

    def search(self, query: str) -> tuple[list[dict[str, Any]], str]:
        """Galaxy's latest versions matching a query, and an error message when it failed."""
        query = " ".join(query.split())[:100]
        if not query:
            return [], ""
        now = time.monotonic()
        cached = self._searches.get(query)
        if cached is not None and now - cached[0] < SEARCH_CACHE_S:
            return cached[1], ""
        parameters = {"is_highest": "true", "is_deprecated": "false", "limit": str(SEARCH_LIMIT)}
        if "." in query and " " not in query:
            namespace, _, name = query.partition(".")
            parameters.update(namespace=namespace, name=name)
        else:
            parameters["keywords"] = query
        address = f"{GALAXY}{SEARCH_PATH}?{urllib.parse.urlencode(parameters)}"
        try:
            # The address is fixed but for the query, which is encoded.
            with urllib.request.urlopen(address, timeout=SEARCH_TIMEOUT) as reply:  # noqa: S310
                body = reply.read(SEARCH_BYTES + 1)
        except OSError as error:
            return [], f"Galaxy could not be reached: {error}"
        if len(body) > SEARCH_BYTES:
            return [], "Galaxy's answer was too large."
        try:
            data = json.loads(body).get("data", [])
        except (ValueError, AttributeError):
            return [], "Galaxy's answer could not be read."
        results = [view for item in data if isinstance(item, dict)
                   if (view := _result_view(item)) is not None]
        with self._lock:
            if len(self._searches) > 200:
                self._searches.clear()
            self._searches[query] = (now, results)
        return results, ""
