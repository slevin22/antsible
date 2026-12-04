"""Handing a run its credentials without putting secrets on the command line or in the environment
(docs/SECURITY.md section 3).

Each run gets a private folder (0700). SSH keys go into a separate ``ssh-agent`` for the run,
added through standard input with a lifetime. Vault passwords go into a file only the run can
read. Become passwords, SSH passwords and tokens go into a variables file only the run can
read. Buffers holding secrets are wiped as soon as they are written, and every file is
overwritten and removed when the run ends, whatever its outcome.
"""

# =============================================================================
# Imports
# =============================================================================

import errno
import json
import logging
import os
import shutil
import signal
import stat
import subprocess
import threading
import time

from collections.abc import Callable
from dataclasses     import dataclass, field
from pathlib         import Path
from typing          import Any

import yaml

from antsible.config.injection import (fields_used, reads_all_fields, render,
                                       values_view)
from antsible.config.model     import Credential, CredentialType
from antsible.secret_managers  import ONEPASSWORD_OFF, ManagerFailed, OnePassword
from antsible.vault.sealing    import wipe
from antsible.vault.store      import OrgVault
from antsible.processes        import run_bounded


# =============================================================================
# Constants
# =============================================================================

PRIVATE_DIR   = 0o700
PRIVATE_FILE  = 0o600
AGENT_WAIT_S  = 5.0
KEY_LIFETIME  = 12 * 3600
LOGGER        = logging.getLogger(__name__)
VARIABLES     = "vars.yml"
# How long a one-time hand-over waits for Ansible to read it.
ONE_TIME_WAIT_S = 300
SECRET_VALUES = "secret-values.json"  # noqa: S105 - a file name, not a secret
VAULT_FILE    = "vault-password"
AGENT_SOCKET  = "agent.sock"
ASKPASS_FILE  = "askpass"
PHRASE_FILE   = "passphrase"


# =============================================================================
# Types
# =============================================================================

class HandoffFailed(Exception):
    """A credential could not be handed to a run. The message names it, never its secret."""


@dataclass
class Handoff:
    """What a run is given: arguments, environment additions, variables, and what to undo."""

    arguments : list[str]            = field(default_factory=list)
    env       : dict[str, str]       = field(default_factory=dict)
    variables : dict[str, Any]       = field(default_factory=dict)
    files     : list[Path]           = field(default_factory=list)
    agent     : subprocess.Popen[bytes] | None = None
    # Extra variables that came from secret fields, so the log hides their values.
    secret_variables: set[str]       = field(default_factory=set)
    # Every secret field's value handed over, so the log hides it however it was given
    # (extra variable, environment variable or file). Wiped once written for the callback.
    secret_values: list[str]         = field(default_factory=list)
    # Set when the run ends, so one-time hand-overs still waiting for their reader give up.
    done      : threading.Event      = field(default_factory=threading.Event)
    # The extra-variables file, removed as soon as the run has read it.
    variables_file: Path | None      = None
    # How long SSH keys stay loaded in the run's agent: the run's time limit, and a little.
    lifetime  : int                  = KEY_LIFETIME


# =============================================================================
# Helpers
# =============================================================================

def private_file(path: Path, data: bytes | bytearray) -> Path:
    """Write ``data`` to a new file only its owner can read."""
    descriptor = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, PRIVATE_FILE)
    with os.fdopen(descriptor, "wb") as handle:
        handle.write(data)
    return path


def one_time_file(path: Path, data: bytes | bytearray, done: threading.Event,
                  seconds: float = ONE_TIME_WAIT_S) -> Path:
    """A named pipe that gives ``data`` to the first reader, then is gone: nothing is ever
    written to a file, and a second read finds nothing. Waits up to ``seconds`` for its reader,
    or until ``done`` is set, in the background."""
    os.mkfifo(path, PRIVATE_FILE)
    payload = bytearray(data)

    def give() -> None:
        deadline = time.monotonic() + seconds
        try:
            while not done.is_set() and time.monotonic() < deadline:
                try:
                    descriptor = os.open(path, os.O_WRONLY | os.O_NONBLOCK | os.O_NOFOLLOW)
                except OSError as error:
                    if error.errno != errno.ENXIO:
                        return
                    time.sleep(0.05)  # No reader yet.
                    continue
                try:
                    os.set_blocking(descriptor, True)
                    os.write(descriptor, payload)
                finally:
                    os.close(descriptor)
                return
        finally:
            wipe(payload)
            path.unlink(missing_ok=True)

    threading.Thread(target=give, daemon=True, name="one-time-file").start()
    return path


def forget_variables(handoff: Handoff) -> None:
    """Remove a run's extra-variables file once Ansible has read it (it reads it as it
    starts, before the first play)."""
    if handoff.variables_file is not None:
        shred(handoff.variables_file)


def shred(path: Path) -> None:
    """Overwrite a file with zeros, then remove it. Best effort on copy-on-write filesystems.

    A link is removed, never followed: a run may leave one in its folder, pointing anywhere.
    """
    try:
        descriptor = os.open(path, os.O_RDWR | os.O_NOFOLLOW)
    except FileNotFoundError:
        return
    except OSError:
        # A link (refused by O_NOFOLLOW) or something else that is not ours to overwrite.
        path.unlink(missing_ok=True)
        return
    try:
        info = os.fstat(descriptor)
        if stat.S_ISREG(info.st_mode):
            os.write(descriptor, b"\0" * info.st_size)
            os.fsync(descriptor)
    finally:
        os.close(descriptor)
    path.unlink(missing_ok=True)


# Reads an outside manager's secret reference (op://…) for one run; see secret_managers.py.
OutsideReader = Callable[[str], bytearray]


class _Unsafe(str):
    """Text written with YAML's !unsafe tag."""


class _UnsafeDumper(yaml.SafeDumper):
    """Writes every string as !unsafe."""


_UnsafeDumper.add_representer(
    _Unsafe, lambda dumper, value: dumper.represent_scalar("!unsafe", str(value)))


def unsafe_yaml(variables: dict[str, Any]) -> str:
    """Extra variables as YAML with every string marked !unsafe (keys stay plain)."""
    def mark(value: Any) -> Any:
        if isinstance(value, dict):
            return {str(key): mark(item) for key, item in value.items()}
        if isinstance(value, list):
            return [mark(item) for item in value]
        return _Unsafe(value) if isinstance(value, str) else value
    marked = {str(key): mark(value) for key, value in variables.items()}
    return yaml.dump(marked, Dumper=_UnsafeDumper, allow_unicode=True, sort_keys=False)


def outside_reader(vault: OrgVault, credentials: dict[str, Credential], offered: bool = True,
                   ) -> tuple[OutsideReader | None, Callable[[], None]]:
    """A reader for 1Password references using the organization's own token, and a function
    that forgets the token when the run has its secrets. When the server does not offer
    1Password (``offered``), a reader that refuses, without calling op."""
    if not offered:
        def refuse(_reference: str) -> bytearray:
            raise HandoffFailed(ONEPASSWORD_OFF)
        return refuse, lambda: None
    holder = next((credential for credential in credentials.values()
                   if credential.manages == "onepassword"), None)
    if holder is None:
        return None, lambda: None
    secret = secret_of(vault, holder, "token")
    manager = OnePassword(secret.get("token", bytearray()))
    for value in secret.values():
        wipe(value)

    def read(reference: str) -> bytearray:
        try:
            return manager.read(reference)
        except ManagerFailed as failed:
            raise HandoffFailed(str(failed)) from failed
    return read, manager.close


def secret_of(vault: OrgVault, credential: Credential, field_name: str,
              outside: OutsideReader | None = None) -> dict[str, bytearray]:
    """A credential's secret fields, from wherever its config says the secret lives."""
    stored = credential.stored
    if stored.startswith("op://"):
        if outside is None:
            raise HandoffFailed(f"The credential {credential.name} is kept in 1Password, but this "
                                f"organization names no credential holding its 1Password token.")
        if field_name == "private_key" and "ssh-format=" not in stored:
            # 1Password gives an SSH key item's private key as PKCS#8 unless asked for OpenSSH's
            # own format, which ssh-add reads for every kind of key.
            stored += ("&" if "?" in stored else "?") + "ssh-format=openssh"
        return {field_name: outside(stored)}
    if stored == "vault":
        found = vault.reveal(credential.name)
        if found is None:
            raise HandoffFailed(f"No secret is stored for the credential {credential.name}.")
        return found
    if stored.startswith("env:"):
        value = os.environ.get(stored.removeprefix("env:"))
        if value is None:
            raise HandoffFailed(f"The credential {credential.name} names {stored}, which is not "
                                f"set.")
        return {field_name: bytearray(value.encode("utf-8"))}
    try:
        return {field_name: bytearray(Path(stored.removeprefix("file:")).read_bytes())}
    except OSError as error:
        raise HandoffFailed(f"The credential {credential.name} names {stored}, which cannot be "
                            f"read.") from error


def linked_secret(vault: OrgVault, credential: Credential, first_fields: dict[str, str],
                  credentials: dict[str, Credential], outside: OutsideReader | None = None,
                  ) -> dict[str, bytearray]:
    """A credential's secret with each linked field read from the credential it links to.

    A credential whose needed fields are all linked needs no secret of its own.
    """
    needed = credential.needs
    if credential.links and set(needed) <= set(credential.links) and credential.stored == "vault" \
            and not any(info.name == credential.name for info in vault.list()):
        secret: dict[str, bytearray] = {}
    else:
        secret = secret_of(vault, credential,
                           first_fields.get(credential.kind, credential.first_field), outside)
    try:
        for own, (name, field) in credential.links.items():
            other = credentials.get(name)
            if other is None:
                raise HandoffFailed(f"The credential {credential.name} links to {name}, which is "
                                    f"not here.")
            theirs = secret_of(vault, other, first_fields.get(other.kind, other.first_field),
                               outside)
            try:
                if field not in theirs:
                    raise HandoffFailed(f"The credential {name} has no {field} stored, which "
                                        f"{credential.name} links to.")
                if own in secret:
                    wipe(secret[own])
                secret[own] = bytearray(theirs[field])
            finally:
                for value in theirs.values():
                    wipe(value)
        missing = [field for field in needed if field not in secret]
        if missing:
            raise HandoffFailed(f"The credential {credential.name} has no {', '.join(missing)}.")
    except BaseException:
        for value in secret.values():
            wipe(value)
        raise
    return secret


def _start_agent(folder: Path) -> tuple[subprocess.Popen[bytes], Path]:
    socket  = folder / AGENT_SOCKET
    program = shutil.which("ssh-agent")
    if program is None:
        raise HandoffFailed("ssh-agent is not installed on this server, so SSH keys cannot be "
                            "used.")
    agent = subprocess.Popen([program, "-D", "-a", str(socket)],  # noqa: S603 - fixed program
                             stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                             start_new_session=True)
    deadline = time.monotonic() + AGENT_WAIT_S
    while not socket.exists():
        if time.monotonic() > deadline or agent.poll() is not None:
            agent.kill()
            raise HandoffFailed("The run's ssh-agent did not start.")
        time.sleep(0.05)
    return agent, socket


def _add_ssh_key(folder: Path, handoff: Handoff, credential: Credential,
                 secret: dict[str, bytearray]) -> None:
    if handoff.agent is None:
        handoff.agent, socket = _start_agent(folder)
        handoff.env["SSH_AUTH_SOCK"] = str(socket)
    environment = {"SSH_AUTH_SOCK": handoff.env["SSH_AUTH_SOCK"],
                   "PATH"         : os.environ.get("PATH", "")}
    phrase = secret.get("passphrase")
    used: list[Path] = []
    if phrase:
        # ssh-add asks for a passphrase through a helper program; this one reads a private file.
        phrase_file = private_file(folder / PHRASE_FILE, phrase)
        helper      = folder / ASKPASS_FILE
        private_file(helper, f"#!/bin/sh\ncat '{phrase_file}'\n".encode())
        helper.chmod(PRIVATE_DIR)
        used += [phrase_file, helper]
        # Hidden in the log, whatever a task prints.
        handoff.secret_values.append(bytes(phrase).decode("utf-8", errors="replace"))
        environment |= {"SSH_ASKPASS": str(helper), "SSH_ASKPASS_REQUIRE": "force", "DISPLAY": ":0"}
    program = shutil.which("ssh-add") or "ssh-add"
    try:
        added = run_bounded([program, "-t", str(handoff.lifetime), "-"],
                            input=bytes(secret["private_key"]), env=environment,
                            capture_output=True, timeout=30, check=False)
    finally:
        # The agent has the key now: the passphrase file and its helper are of no further use,
        # so a playbook cannot read them. (On tmpfs, where private folders live, overwriting is
        # moot; the removal is what counts.)
        for path in used:
            shred(path)
    if added.returncode != 0:
        raise HandoffFailed(f"The SSH key of {credential.name} could not be loaded; check its "
                            f"passphrase.")
    if secret.get("username"):
        handoff.arguments += ["--user", secret["username"].decode("utf-8")]


def _inject(folder: Path, handoff: Handoff, kind: CredentialType,
            secret: dict[str, bytearray]) -> None:
    """Give a run a credential of a custom type, as its templates say: files first, so environment
    variables and extra variables can name their paths."""
    defaults = {item.name: item.default for item in kind.fields if item.default}
    values   = {**defaults, **values_view(secret)}
    secret_names = {item.name for item in kind.fields if item.secret}
    paths: dict[str, str] = {}
    for name, text in kind.files.items():
        written = bytearray(render(text, values, paths).encode("utf-8"))
        try:
            path = private_file(folder / f"credential-{len(handoff.files)}-{name}", written)
        finally:
            wipe(written)
        handoff.files.append(path)
        paths[name] = str(path)
    for name, text in kind.env.items():
        handoff.env[name] = render(text, values, paths)
    for name, text in kind.vars.items():
        handoff.variables[name] = render(text, values, paths)
        if fields_used(text) & secret_names or (secret_names and reads_all_fields(text)):
            handoff.secret_variables.add(name)
    handoff.secret_values += [values[name] for name in secret_names if values.get(name)]
    values.clear()


def _hand_one(folder: Path, handoff: Handoff, credential: Credential,
              secret: dict[str, bytearray]) -> None:
    """Give a run one credential, by its kind."""
    if credential.type is not None:
        try:
            _inject(folder, handoff, credential.type, secret)
        except Exception as failed:  # Any failure: said without the template's own words.
            LOGGER.warning("Credential %s could not be handed over: %s", credential.name,
                           type(failed).__name__)
            raise HandoffFailed(f"The credential {credential.name} could not be given to the run: "
                                f"its credential type's templates could not be filled.") from failed
    elif credential.kind == "ssh":
        _add_ssh_key(folder, handoff, credential, secret)
    elif credential.kind == "vault":
        # Read once, by Ansible as it starts; never a file on disk, even in memory.
        path = one_time_file(folder / f"{VAULT_FILE}-{len(handoff.files)}", secret["password"],
                             handoff.done)
        handoff.files.append(path)
        handoff.arguments += ["--vault-password-file", str(path)]
    elif credential.kind == "become":
        handoff.variables["ansible_become_password"] = secret["password"].decode("utf-8")
    elif credential.kind == "password":
        handoff.variables["ansible_password"] = secret["password"].decode("utf-8")
        if secret.get("username"):
            handoff.variables["ansible_user"] = secret["username"].decode("utf-8")
    elif credential.kind == "token":
        tokens = handoff.variables.setdefault("antsible_tokens", {})
        tokens[credential.name] = secret["token"].decode("utf-8")


# =============================================================================
# Core Logic
# =============================================================================

def hand_over(folder: Path, vault: OrgVault, credentials: list[Credential],
              launch_variables: dict[str, Any], first_fields: dict[str, str],
              all_credentials: dict[str, Credential] | None = None,
              lifetime: int | None = None, onepassword: bool = True) -> Handoff:
    """Prepare a run's credentials in ``folder``. Undo with ``take_back`` when the run ends.

    ``first_fields`` names, for each kind, the field a secret from a file or environment variable
    fills. ``all_credentials`` holds the organization's credentials, for fields linked to them.
    ``onepassword`` says whether the server offers 1Password; when not, a secret kept there
    stops the run with a plain reason."""
    handoff = Handoff(lifetime=lifetime or KEY_LIFETIME)
    in_manager = any(credential.stored.startswith("op://")
                     for credential in (all_credentials or {}).values())
    outside, forget = outside_reader(vault, all_credentials or {}, onepassword) if in_manager \
        else (None, lambda: None)
    try:
        for credential in credentials:
            secret = linked_secret(vault, credential, first_fields, all_credentials or {}, outside)
            try:
                _hand_one(folder, handoff, credential, secret)
            finally:
                for value in secret.values():
                    wipe(value)
        # Every value is marked !unsafe, so Ansible never treats text a person typed (or a
        # secret) as a template: "{{ lookup('pipe', ...) }}" in an answer stays text.
        payload = bytearray(unsafe_yaml({**launch_variables, **handoff.variables}).encode("utf-8"))
        handoff.variables.clear()
        try:
            handoff.variables_file = private_file(folder / VARIABLES, payload)
            handoff.files.append(handoff.variables_file)
        finally:
            wipe(payload)
        handoff.arguments += ["--extra-vars", f"@{folder / VARIABLES}"]
        if handoff.secret_values:
            listed = bytearray(json.dumps(handoff.secret_values).encode("utf-8"))
            try:
                handoff.files.append(private_file(folder / SECRET_VALUES, listed))
            finally:
                wipe(listed)
            handoff.secret_values.clear()
            handoff.env["ANTSIBLE_SECRET_VALUES_FILE"] = str(folder / SECRET_VALUES)
    except BaseException:
        take_back(handoff)
        raise
    finally:
        forget()
    return handoff


def take_back(handoff: Handoff) -> None:
    """Remove everything a run was given: overwrite its files and stop its agent."""
    handoff.done.set()
    for path in handoff.files:
        shred(path)
    if handoff.agent is not None and handoff.agent.poll() is None:
        handoff.agent.send_signal(signal.SIGTERM)
        try:
            handoff.agent.wait(timeout=5)
        except subprocess.TimeoutExpired:
            handoff.agent.kill()
