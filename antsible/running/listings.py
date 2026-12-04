"""Asking Ansible about a launch without running it: the hosts and tags a launch would reach,
and what an inventory holds.

Only vault passwords and the credentials inventory sources need are handed over, and the recording
plugin is never enabled, so a listing never becomes a run.
"""

# =============================================================================
# Imports
# =============================================================================

import json
import os
import re
import secrets
import shutil
import subprocess

from pathlib import Path
from typing  import Any

from antsible.config.model        import Organization
from antsible.handoff             import HandoffFailed, Handoff, hand_over, take_back
from antsible.inventories         import OWN_VARS_ONLY, credentials_for
from antsible.selection           import Fallback, inventory_from_listings, select
from antsible.tags                import playbook_parts
from antsible.running.commands    import (IMAGE_COLLECTIONS, command_for, environment_for,
                                          inventory_of, parse_listing)
from antsible.running.ansible_cfg import ProjectConfig, write_config
from antsible.running.containers  import (EnvironmentNotReady, podman_environment,
                                          remove, wrap)
from antsible.running.launches    import Launch
from antsible.running.preparation import Preparation, asker
from antsible.running.private     import NOT_IN_MEMORY, in_memory, make_private
from antsible.vault.store         import VaultClosed
from antsible.processes           import run_bounded, run_streaming


# =============================================================================
# Constants
# =============================================================================

# A selection check runs only when asked, and may read dynamic sources (a cloud API), so it gets
# as long as an inventory read.
PREVIEW_TIMEOUT_S   = 120
INVENTORY_TIMEOUT_S = 120
# How many of the last lines Ansible writes beside an inventory listing are kept for its read.
REPORT_LINES        = 40
# Lines of Ansible's messages said when it was stopped for taking too long.
TIMEOUT_LINES       = 6
# Ansible's words for an inventory source it gave up on, and before the reason it gives.
UNPARSED            = re.compile(r"\[WARNING\]: Unable to parse (.+) as an inventory source$")
CAUSED_BY           = "<<< caused by >>>"


# =============================================================================
# Helpers
# =============================================================================

def too_long(late: subprocess.TimeoutExpired) -> str:
    """Why a command was stopped, with the last of what Ansible had said (what it was waiting
    on, often: a dynamic source's API, a host's facts)."""
    said = (late.stderr.decode(errors="replace") if isinstance(late.stderr, bytes)
            else late.stderr or "")
    lines = [line.strip() for line in said.splitlines() if line.strip()][-TIMEOUT_LINES:]
    head = f"Ansible did not answer within {late.timeout:g} seconds and was stopped."
    return head + (" What it said last: " + " | ".join(lines) if lines
                   else " It said nothing before then.")


def last_error(done: subprocess.CompletedProcess[str]) -> str:
    """What Ansible said went wrong, or nothing when it succeeded: its last error line and where
    it points (``Origin:``), rather than the excerpt of a file it ends with ("^ column 3")."""
    if done.returncode == 0:
        return ""
    lines = [line.strip() for line in done.stderr.strip().splitlines()]
    at = next((index for index in range(len(lines) - 1, -1, -1)
               if lines[index].startswith(("[ERROR]", "ERROR!"))), None)
    if at is None:
        return (next((line for line in reversed(lines) if line), "failed"))[:500]
    origin = next((line for line in lines[at + 1:] if line.startswith("Origin:")), "")
    return (f"{lines[at]} ({origin})" if origin else lines[at])[:500]


def read_listing(done: subprocess.CompletedProcess[str]) -> dict[str, Any] | str:
    """An ``ansible-inventory --list`` answer, or why it could not be read."""
    if done.returncode != 0:
        return last_error(done)
    try:
        listing = json.loads(done.stdout)
    except ValueError:
        return "Ansible's inventory listing could not be read."
    return listing if isinstance(listing, dict) else "Ansible's inventory listing was empty."


def unparsed_of(lines: list[str]) -> dict[str, Any]:
    """The inventory sources Ansible said it could not parse (it then lists no hosts from them
    and still succeeds), and the first reason it gave, from its warnings."""
    unparsed = [found.group(1) for line in lines
                if (found := UNPARSED.match(line.strip()))]
    after  = [index for index, line in enumerate(lines) if line.strip() == CAUSED_BY]
    reason = next((lines[index].strip() for start in after[:1]
                   for index in range(start + 1, len(lines)) if lines[index].strip()), "")
    return {"unparsed": unparsed, "unparsed_reason": reason}


# =============================================================================
# Core Logic
# =============================================================================

class Listings:
    """Previews and inventory listings, with the same preparation runs get."""

    def __init__(self, preparation: Preparation, run_dir: Path) -> None:
        self._prep   = preparation
        self.run_dir = run_dir

    def _ask_ansible(self, launch: Launch, command_of: Any, seconds: float,
                     with_credentials: bool = True) -> subprocess.CompletedProcess[str] | str:
        """Run a listing command for a launch without starting a run, or say why it failed.
        Without ``with_credentials``, none of the template's secrets are handed over."""
        prep    = self._prep
        run_id  = f"preview-{secrets.token_hex(4)}"
        sources = prep.source_credentials(launch)
        credentials = [credential for credential in prep.credentials(launch)
                       if credential.kind == "vault" or credential.name in sources] \
            if with_credentials else []
        base    = prep.private_base(launch.organization)
        if credentials and not in_memory(base):
            return NOT_IN_MEMORY
        private = make_private(base, run_id)
        roots   = prep.files.roots(launch.organization, launch.project)
        try:
            handoff = hand_over(private, prep.vault.of(launch.organization), credentials, {},
                                prep.built_in_fields(), prep.credentials_of(launch.organization),
                                onepassword=prep.offers("onepassword"))
        except (HandoffFailed, VaultClosed) as error:
            shutil.rmtree(private, ignore_errors=True)
            return str(error) or "The vault is closed."
        sandbox = None
        try:
            root = roots[launch.template.repository]
            env  = environment_for(launch, run_id, self.run_dir, private, roots, handoff,
                                   prep.collections(launch, private))
            for name in ("ANSIBLE_CALLBACK_PLUGINS", "ANSIBLE_CALLBACKS_ENABLED"):
                env.pop(name)
            sandbox = prep.sandbox(launch, private)
            # Never reads an inventory's sources (a cloud's API, say): only as last read.
            command = command_of(root, handoff, prep.inventories(
                launch, private, env, asker(sandbox, root, seconds), reading=False))
            if sandbox is not None:
                command, env = wrap(command, env, root, sandbox), podman_environment(env)
            return run_bounded(command, cwd=root, env=env, capture_output=True,
                                  text=True, timeout=seconds, check=False)
        except subprocess.TimeoutExpired as late:
            return too_long(late)
        except (HandoffFailed, EnvironmentNotReady) as error:
            return str(error)
        finally:
            if sandbox is not None:
                remove(sandbox)
            take_back(handoff)
            shutil.rmtree(private, ignore_errors=True)

    def _worked_out(self, launch: Launch) -> dict[str, Any] | None:
        """The hosts and tags of a launch, worked out in the server from its inventories' saved
        listings and its playbook's files, or None when only Ansible can say (a pattern with a
        range, regular expression or variable, tags chosen, an inventory that needs filtering,
        a playbook that pulls in what cannot be followed)."""
        prep = self._prep
        if launch.tags or launch.skip_tags or not launch.template.inventories:
            return None
        run_id  = f"preview-{secrets.token_hex(4)}"
        private = make_private(prep.private_base(launch.organization), run_id)
        try:
            root = prep.files.roots(launch.organization, launch.project)[launch.template.repository]
            patterns, tags, complete = playbook_parts(root, launch.template.playbook)
            if not complete or not patterns:
                return None

            def never(_command: list[str], _env: dict[str, str]) -> Any:
                # Filtering an inventory is Ansible's work; the answer then comes from Ansible.
                raise Fallback
            paths = prep.inventories(launch, private, {}, never, reading=False)
            hosts = select(inventory_from_listings(paths or []), patterns, launch.limit)
        except (Fallback, KeyError, OSError):
            return None
        except HandoffFailed as error:
            return {"hosts": [], "tags": [], "error": str(error), "worked_out": "server"}
        finally:
            shutil.rmtree(private, ignore_errors=True)
        return {"hosts": hosts, "tags": tags, "error": "", "worked_out": "server"}

    def preview(self, launch: Launch) -> dict[str, Any]:
        """The hosts a launch would run on and the tags its playbook has: worked out in the
        server when that is plain, else from Ansible itself."""
        quick = self._worked_out(launch)
        if quick is not None:
            return quick

        def command_of(root: Path, handoff: Handoff, paths: list[str] | None) -> list[str]:
            command = command_for(launch, root, handoff, paths)
            command[-2:-2] = ["--list-hosts", "--list-tags"]
            return command
        done = self._ask_ansible(launch, command_of, PREVIEW_TIMEOUT_S)
        if isinstance(done, str):
            return {"hosts": [], "tags": [], "error": done}
        hosts, tags = parse_listing(done.stdout)
        return {"hosts": hosts, "tags": tags, "error": last_error(done), "worked_out": "ansible"}

    def inventory(self, launch: Launch, seconds: float) -> dict[str, Any] | str:
        """The template's inventory as ``ansible-inventory --list`` gives it, or why not."""
        def command_of(root: Path, handoff: Handoff, paths: list[str] | None) -> list[str]:
            places  = paths if paths is not None else inventory_of(launch.template, root)
            program = shutil.which("ansible-inventory") or "ansible-inventory"
            given   = [item for place in places for item in ("--inventory", place)]
            return [program, "--list", *given, *handoff.arguments]
        done = self._ask_ansible(launch, command_of, seconds)
        return done if isinstance(done, str) else read_listing(done)

    def command(self, launch: Launch, path: str, arguments: list[str], seconds: float,
                ) -> subprocess.CompletedProcess[str] | str:
        """A script in the template's repository, run as a run would be (in the project's
        environment) but with none of its secrets, for a survey question's options."""
        def command_of(root: Path, _handoff: Handoff, _paths: list[str] | None) -> list[str]:
            script = (root / path).resolve()
            if not script.is_relative_to(root.resolve()) or not script.is_file():
                raise HandoffFailed(f"There is no script “{path}” in the repository.")
            return [str(script), *arguments]
        return self._ask_ansible(launch, command_of, seconds, with_credentials=False)

    def list_inventory(self, organization: Organization, slug: str, export: bool,
                       seconds: float = INVENTORY_TIMEOUT_S, source: str = "",
                       report: dict[str, Any] | None = None, use_saved: bool = False,
                       saved_only: bool = False, own_vars: bool = False,
                       sources: tuple[str, ...] = (),
                       ) -> dict[str, Any] | str:
        """One named inventory as ``ansible-inventory --list`` gives it (``--export`` keeps
        group variables on their groups), with the credentials its sources need, or why not.
        Given a source's name, just that source of it. ``report``, when given, is filled with
        the paths read and what Ansible said besides the listing (its warnings). ``use_saved``
        reads the saved listings runs use (``saved_only``: and leaves out sources never read);
        ``own_vars`` lists only what the sources themselves say, without the ``group_vars/``
        and ``host_vars/`` beside them. ``sources`` lists just those named, together, in the
        inventory's order (a rules source with the sources before it, say)."""
        prep = self._prep
        if prep.inventory_paths is None:
            return "Named inventories cannot be read on this server."
        credentials = [organization.credentials[name]
                       for name in credentials_for(organization, [slug])
                       if name in organization.credentials]
        base = prep.private_base(organization.slug)
        if credentials and not in_memory(base):
            return NOT_IN_MEMORY
        private = make_private(base, f"inventory-{secrets.token_hex(4)}", "home")
        try:
            handoff = hand_over(private, prep.vault.of(organization.slug), credentials, {}, {},
                                organization.credentials, onepassword=prep.offers("onepassword"))
        except (HandoffFailed, VaultClosed) as error:
            shutil.rmtree(private, ignore_errors=True)
            return str(error) or "The vault is closed."
        sandbox = None
        env = {"PATH": os.environ.get("PATH", "/usr/bin:/bin"), "HOME": str(private / "home"),
               "LANG": "C.UTF-8", "ANSIBLE_NOCOLOR": "1", "ANSIBLE_LOCAL_TEMP": str(private),
               "ANSIBLE_INVENTORY_UNPARSED_WARNING": "False",
               # A source Ansible cannot parse at all fails the read, on every version (2.16
               # wraps its warning, so the warning alone cannot be relied on).
               "ANSIBLE_INVENTORY_UNPARSED_FAILED": "True",
               "ANSIBLE_CONFIG": str(write_config(private, ProjectConfig())), **handoff.env}
        try:
            # Where everything Ansible does for this read runs, filtering included.
            sandbox = prep.inventory_sandbox(organization.slug, private, slug)
            ask = asker(sandbox, private, seconds)
            inventory = organization.inventories.get(slug)
            if sources and inventory is not None:
                paths = prep.inventory_paths.some_paths(organization, inventory, list(sources),
                                                        private, env, use_saved, saved_only, ask)
            elif source and inventory is not None:
                paths = prep.inventory_paths.source_paths(organization, inventory, source,
                                                          private, env, use_saved, ask)
            else:
                paths = prep.inventory_paths.paths(organization, [slug], private, env,
                                                   use_saved=use_saved, saved_only=saved_only,
                                                   ask=ask)
            if not paths:
                return "Nothing of this inventory has been read yet."
            if own_vars:
                env.update(OWN_VARS_ONLY)
            # The plugins its dynamic sources name, from the library collections it lists.
            collections = prep.inventory_collections(organization.slug, slug, private)
            # Then those built into the environment, which this path would otherwise hide.
            env["ANSIBLE_COLLECTIONS_PATH"] = os.pathsep.join(
                [*([str(collections)] if collections is not None else []), IMAGE_COLLECTIONS])
            program = shutil.which("ansible-inventory") or "ansible-inventory"
            given   = [item for path in paths for item in ("--inventory", path)]
            # Of the handoff's arguments, ansible-inventory takes only vault password files.
            pairs   = zip(handoff.arguments, handoff.arguments[1:], strict=False)
            vaults  = [item for option, value in pairs if option == "--vault-password-file"
                       for item in (option, value)]
            command = [program, "--list", *(["--export"] if export else []), *given, *vaults]
            if sandbox is not None:
                command, env = wrap(command, env, private, sandbox), podman_environment(env)
            # A read watched as it happens gets Ansible's messages line by line; else at the end.
            live = report.get("live") if report is not None else None
            if callable(live):
                for path in paths:
                    live(f"Read {path} with ansible-inventory --list.")
                done = run_streaming(command, timeout=seconds, on_line=live, cwd=private,
                                     env=env)
            else:
                done = run_bounded(command, cwd=private, env=env, capture_output=True,
                                   text=True, timeout=seconds, check=False)
            if report is not None:
                lines = done.stderr.strip().splitlines()
                report.update(paths=paths, streamed=callable(live), said=lines[-REPORT_LINES:],
                              **unparsed_of(lines))
        except subprocess.TimeoutExpired as late:
            return too_long(late)
        except (HandoffFailed, EnvironmentNotReady) as error:
            return str(error)
        finally:
            if sandbox is not None:
                remove(sandbox)
            take_back(handoff)
            shutil.rmtree(private, ignore_errors=True)
        return read_listing(done)
