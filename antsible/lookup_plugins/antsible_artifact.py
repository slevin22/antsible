"""Ansible lookup: the path of a file kept in Antsible's artifact store for this project.

    {{ lookup('antsible_artifact', 'installer', version='1.2.0') }}
    {{ lookup('antsible_artifact', 'installer') }}          # the newest version

The path is on the controller, so it suits ``copy: src=...`` and the like. Antsible names the
project's store in ANTSIBLE_ARTIFACT_LIBRARY for each run.
"""

# =============================================================================
# Imports
# =============================================================================

from __future__ import annotations

import json
import os
import re

from ansible.errors         import AnsibleLookupError
from ansible.plugins.lookup import LookupBase


DOCUMENTATION = """
name: antsible_artifact
short_description: the path of a file in Antsible's artifact store
description: Finds a named, versioned file kept for this project in Antsible.
options:
  _terms:
    description: The artifact's name.
    required: true
  version:
    description: Its version; the newest when left out.
    type: str
"""


# =============================================================================
# Helpers
# =============================================================================

def _key(version: str) -> list[tuple[int, object]]:
    return [(0, int(part)) if part.isdigit() else (1, part)
            for part in re.split(r"[.+_-]", version)]


# =============================================================================
# Core Logic
# =============================================================================

class LookupModule(LookupBase):
    """Find artifacts by name and version."""

    def run(self, terms, variables=None, **kwargs):
        self.set_options(var_options=variables, direct=kwargs)
        library = os.environ.get("ANTSIBLE_ARTIFACT_LIBRARY", "")
        if not library:
            raise AnsibleLookupError("antsible_artifact works in runs started by Antsible.")
        wanted = self.get_option("version")
        found = []
        for name in terms:
            if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]{0,99}", str(name)):
                raise AnsibleLookupError(f"{name!r} is not an artifact name.")
            folder = os.path.join(library, name)
            # Folders starting with a dot are uploads still arriving.
            versions = sorted((entry for entry in os.listdir(folder) if not entry.startswith(".")),
                              key=_key) if os.path.isdir(folder) else []
            version = wanted or (versions[-1] if versions else None)
            if version is None or version not in versions:
                raise AnsibleLookupError(f"Antsible keeps no {name} {wanted or ''} for this "
                                         f"project.".replace("  ", " "))
            with open(os.path.join(folder, version, "meta.json"), encoding="utf-8") as handle:
                meta = json.load(handle)
            found.append(os.path.join(folder, version, meta["file"]))
            _note_read(name, version)
        return found


def _note_read(name: str, version: str) -> None:
    """Say which version this run read, in a hidden file of its own artifacts folder (never
    kept as a file it left), so Antsible can show when each version was last used, and by which
    templates. Never stops the run."""
    folder = os.environ.get("ANTSIBLE_ARTIFACTS", "")
    if not folder:
        return
    try:
        with open(os.path.join(folder, ".antsible-read"), "a", encoding="utf-8") as handle:
            handle.write(json.dumps({"name": name, "version": version}) + "\n")
    except OSError:
        pass
