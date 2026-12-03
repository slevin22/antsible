"""Deleting a whole organization, for server administrators: its config folder (the removal
committed to the config's history), everything Antsible keeps for it (secrets, records,
workflow runs, inventories read, environments, the library, artifacts and its activity log),
its runs, and the images built for its environments. The person types its name to confirm,
nothing of it may be running, and the deletion is written to the server's log, since the
organization's own activity log goes with it."""

# =============================================================================
# Imports
# =============================================================================

import json
import logging
import re
import shutil
import subprocess
import threading

from http    import HTTPStatus
from pathlib import Path
from typing  import Any

from ansible_log_viewer.activity          import who
from ansible_log_viewer.auth.identity     import Identity
from ansible_log_viewer.auth_routes       import Reply, problem
from ansible_log_viewer.environments      import IMAGE_PREFIX, STATUS_FILE, podman
from ansible_log_viewer.key_routes        import RECENT_SIGN_IN_SECONDS
from ansible_log_viewer.org_routes        import NOT_FOUND, OrgRoutes
from ansible_log_viewer.processes         import run_bounded
from ansible_log_viewer.running           import Runner
from ansible_log_viewer.runs              import RunStore


# =============================================================================
# Constants
# =============================================================================

ORGS_FOLDER = "orgs"
SLUG        = re.compile(r"[a-z0-9][a-z0-9-]{0,62}")
SIGN_IN_AGAIN = "Sign in again to delete an organization; your sign-in is more than 15 minutes old."
IMAGE_TIMEOUT_S = 60

LOGGER = logging.getLogger(__name__)


# =============================================================================
# Helpers
# =============================================================================

def _images_of(state: Path) -> list[str]:
    """The images the organization's environments were built as, by their exact names, so no
    other organization's image is touched."""
    found = []
    for status in sorted(state.glob(f"environments/*/{STATUS_FILE}")):
        try:
            image = json.loads(status.read_text()).get("image", "")
        except (OSError, ValueError, AttributeError):
            continue
        if isinstance(image, str) and image.startswith(f"{IMAGE_PREFIX}-"):
            found.append(image)
    return found


def _remove_images(images: list[str]) -> None:
    """Remove images in the background; one in use or already gone is left, quietly."""
    command = podman()
    if command is None or not images:
        return

    def work() -> None:
        for image in images:
            try:
                run_bounded([command, "rmi", "--", image], IMAGE_TIMEOUT_S, capture_output=True)
            except (OSError, subprocess.SubprocessError):
                LOGGER.warning("The image %s could not be removed", image)
    threading.Thread(target=work, daemon=True, name="remove-images").start()


# =============================================================================
# Core logic
# =============================================================================

class OrgRemoval:
    """Answers the request to delete an organization."""

    def __init__(self, orgs: OrgRoutes, store: RunStore, runner: Runner | None,
                 state_dir: Path) -> None:
        self.orgs   = orgs
        self.store  = store
        self.runner = runner
        self.state  = state_dir / ORGS_FOLDER

    def _going(self, slug: str) -> bool:
        """Whether a run or workflow run of the organization is waiting or going."""
        if any(run.get("organization") == slug and run["outcome"] == "running"
               for run in self.store.list_runs()):
            return True
        if self.runner is not None and self.runner.queue.waiting(slug):
            return True
        workflows = self.state / slug / "workflow-runs"
        for path in workflows.glob("wf-*.json") if workflows.is_dir() else []:
            try:
                if json.loads(path.read_text()).get("state") == "running":
                    return True
            except (OSError, ValueError, AttributeError):
                continue
        return False

    def delete(self, person: Identity | None, signed_in_for: float | None,
               body: dict[str, Any]) -> Reply:
        """Delete the organization ``org`` once ``confirm`` is its name (or, for one whose files
        do not load, its folder name)."""
        slug = body.get("org")
        root = self.orgs.watcher.root
        # Only a real organization's folder name: never empty, never a path.
        if not self.orgs.is_admin(person) or not isinstance(slug, str) \
                or not SLUG.fullmatch(slug) or not (root / ORGS_FOLDER / slug).is_dir():
            return problem(NOT_FOUND, HTTPStatus.NOT_FOUND)
        if self.orgs.requires_sign_in(person) and (
                signed_in_for is None or signed_in_for > RECENT_SIGN_IN_SECONDS):
            return Reply({"error": SIGN_IN_AGAIN, "sign_in_again": True}, HTTPStatus.FORBIDDEN)
        loaded = self.orgs.watcher.config.organizations.get(slug)
        name   = loaded.name if loaded is not None else slug
        if body.get("confirm") != name:
            return problem(f"Type the organization's name, {name}, to delete it.",
                           HTTPStatus.UNPROCESSABLE_ENTITY)
        if self._going(slug):
            return problem("Runs of this organization are waiting or going. Cancel them, or "
                           "let them end, then delete it.", HTTPStatus.CONFLICT)
        folder = root / ORGS_FOLDER / slug
        if folder.is_symlink():
            folder.unlink()
        else:
            shutil.rmtree(folder)
        if self.orgs.history is not None:
            self.orgs.history.commit([f"{ORGS_FOLDER}/{slug}"], person,
                                     f"Deleted the organization {name}")
        runs = [run["id"] for run in self.store.list_runs() if run.get("organization") == slug]
        for run_id in runs:
            self.store.delete(run_id)
        state  = self.state / slug
        images = _images_of(state)
        shutil.rmtree(state, ignore_errors=True)
        _remove_images(images)
        LOGGER.warning("Organization %r (%s) deleted by %s, with %d runs and %d images",
                       name, slug, who(person), len(runs), len(images))
        self.orgs.watcher.check()
        return Reply({"deleted": slug, "runs": len(runs), "images": len(images)})


__all__ = ["OrgRemoval"]
