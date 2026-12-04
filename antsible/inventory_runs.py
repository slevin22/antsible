"""Inventory reads as runs: each read of a source is kept in the run folder as a run of its own,
so the Runs page lists it beside playbook runs and its page shows what Ansible said.

A read's run names its inventory and source in its first event (``inventory``, ``source``); it
is seen by those who may see the inventory. It has one play, named for what was read, whose
notices say what was read, what was found or why not, and Ansible's warnings. Retention
treats it as any run of no project.
"""

# =============================================================================
# Imports
# =============================================================================

import os
import secrets
import socket
import time

from pathlib import Path
from typing  import Any

from antsible.events    import SCHEMA_VERSION, EventWriter, process_start_time
from antsible.redaction import Redactor
from antsible.runs      import keep_place


# =============================================================================
# Constants
# =============================================================================

FINISHED = "finished"
FAILED   = "failed"
# Groups named in a found note before it says "and N more".
NAMED_GROUPS = 8


# =============================================================================
# Helpers
# =============================================================================

def read_title(inventory: str, source: str) -> str:
    """What a read's run is called in the Runs list."""
    return f"Read {inventory}: {source}"


def found_note(listing: dict[str, Any]) -> str:
    """What a read found, in words."""
    hosts  = {host for group in listing["groups"].values() for host in group["hosts"]}
    hosts |= set(listing["effective"])
    groups = sorted(name for name in listing["groups"] if name not in ("all", "ungrouped"))
    named  = ", ".join(groups[:NAMED_GROUPS]) + (f" and {len(groups) - NAMED_GROUPS} more"
                                                  if len(groups) > NAMED_GROUPS else "")
    return (f"Found {len(hosts)} host{'' if len(hosts) == 1 else 's'}"
            + (f" in {len(groups)} group{'' if len(groups) == 1 else 's'}: {named}." if groups
               else "."))


# =============================================================================
# Core Logic
# =============================================================================

class ReadRun:
    """One read of an inventory's source, written as a run while it happens."""

    def __init__(self, run_dir: Path, organization: str, inventory: str, slug: str,
                 source: str, by: str = "") -> None:
        stem        = "".join(char if char.isalnum() else "-" for char in slug)[:40]
        self.run_id = f"{time.strftime('%Y%m%d-%H%M%S')}-read-{stem}-{secrets.token_hex(3)}"
        self._redactor = Redactor()
        keep_place(run_dir, self.run_id, organization, inventory=slug, source=source,
                   launched_by=by)
        self.writer = EventWriter(run_dir / self.run_id, self._redactor)
        pid = os.getpid()
        self.writer.write("run_start", schema=SCHEMA_VERSION,
                          playbook=read_title(inventory, source), ansible="",
                          organization=organization, project="", inventory=slug,
                          source=source, launched_by=by, machine=socket.gethostname(),
                          contained=False,
                          pid=pid, pid_started=process_start_time(pid))
        self.writer.write("play_start", name=read_title(inventory, source), hosts=[])

    def learn(self, values: list[str]) -> None:
        """Mask these secret values (the credentials handed to the read) wherever the run's
        notes or Ansible's warnings quote them, as they are as handed over."""
        for value in values:
            self._redactor.learn(value, literal=True)

    def note(self, text: str) -> None:
        """One line of what happened."""
        self.writer.write("notice", text=text)

    def end(self, failed: bool) -> None:
        """Close the run, as finished or failed."""
        self.writer.write("run_end", outcome=FAILED if failed else FINISHED)
        self.writer.close()
