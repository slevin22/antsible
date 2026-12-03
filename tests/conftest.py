"""Shared fixtures."""

# =============================================================================
# Imports
# =============================================================================

import json
import os
import shutil
import subprocess
import tempfile

from dataclasses import dataclass
from pathlib     import Path
from typing      import Any

import pytest

from ansible_log_viewer.activity       import ActivityLog
from ansible_log_viewer.auth.service   import AuthService
from ansible_log_viewer.config.watcher import ConfigWatcher
from ansible_log_viewer.org_routes     import OrgRoutes


# =============================================================================
# Constants
# =============================================================================

TESTS       = Path(__file__).parent
PLUGIN_DIR  = TESTS.parent / "src" / "ansible_log_viewer" / "callback_plugins"
VAULT_VALUE = "canary-vault-file-value"
INLINE      = "canary-vault-inline-value"


# =============================================================================
# Types
# =============================================================================

@dataclass
class PlaybookRun:
    """The outcome of running the fixture playbook."""

    run_dir: Path
    output : str
    events : list[dict[str, Any]]
    log    : str


# =============================================================================
# Helpers
# =============================================================================

def encrypt(work: Path, *arguments: str) -> str:
    """Run ansible-vault and return its output."""
    command = ["ansible-vault", *arguments, "--vault-password-file", str(work / "vault-pass")]
    return subprocess.run(command, cwd=work, check=True, text=True, capture_output=True).stdout


def prepare(work: Path) -> None:
    """Copy the fixture playbook and give it vault-encrypted variables."""
    shutil.copytree(TESTS / "fixture", work, dirs_exist_ok=True)
    (work / "vault-pass").write_text("fixture-vault-password\n", encoding="utf-8")

    key = "-----BEGIN RSA PRIVATE KEY-----\ncanarykeyline0001\n-----END RSA PRIVATE KEY-----\n"
    (work / "key.pem").write_text(key, encoding="utf-8")

    variables = work / "group_vars" / "app"
    variables.mkdir(parents=True)
    (variables / "vault.yml").write_text(f"vaulted_word: {VAULT_VALUE}\n", encoding="utf-8")
    encrypt(work, "encrypt", str(variables / "vault.yml"))

    inline = encrypt(work, "encrypt_string", INLINE, "--name", "inline_word")
    (variables / "inline.yml").write_text(inline, encoding="utf-8")


def settings(runs: Path) -> dict[str, str]:
    """Return the environment that enables the plugin."""
    return {
        **os.environ,
        "ANSIBLE_CALLBACK_PLUGINS"  : str(PLUGIN_DIR),
        "ANSIBLE_CALLBACKS_ENABLED" : "log_viewer",
        "ANSIBLE_LOG_VIEWER_DIR"    : str(runs),
        "ANSIBLE_NOCOLOR"           : "1",
        "ANSIBLE_FORKS"             : "10",
        "ANSIBLE_INJECT_INVOCATION" : "1",
        "LC_ALL"                    : "C.UTF-8",
    }


# =============================================================================
# Fixtures
# =============================================================================

@pytest.fixture(autouse=True)
def runtime_in_memory(monkeypatch: pytest.MonkeyPatch, tmp_path_factory: pytest.TempPathFactory,
                      ) -> None:
    """Runs with secrets start only with their private folders in memory, so tests give them
    a folder in /dev/shm (tmpfs) where there is one, and otherwise say the folder is."""
    shm = Path("/dev/shm")
    if shm.is_dir() and os.access(shm, os.W_OK):
        folder = Path(tempfile.mkdtemp(prefix="antsible-test-", dir=shm))
        monkeypatch.setenv("XDG_RUNTIME_DIR", str(folder))
    else:
        from ansible_log_viewer.running import private
        monkeypatch.setattr(private, "in_memory", lambda _path: True)


@pytest.fixture(scope="session")
def playbook_run(tmp_path_factory: pytest.TempPathFactory) -> PlaybookRun:
    """Run the fixture playbook once under real Ansible."""
    if shutil.which("ansible-playbook") is None:
        pytest.skip("ansible-core is not installed")

    work = tmp_path_factory.mktemp("playbook")
    runs = tmp_path_factory.mktemp("runs")
    prepare(work)
    for marker in Path("/tmp").glob("alv-*"):
        marker.unlink()

    result = subprocess.run(
        ["ansible-playbook", "-i", "inventory.ini", "site.yml",
         "--vault-password-file", "vault-pass"],
        cwd=work, env=settings(runs), text=True, capture_output=True,
    )
    output = result.stdout + result.stderr
    found  = list(runs.iterdir())
    assert len(found) == 1, output

    lines = (found[0] / "events.jsonl").read_text(encoding="utf-8").splitlines()
    return PlaybookRun(
        run_dir = found[0],
        output  = output,
        events  = [json.loads(line) for line in lines],
        log     = (found[0] / "ordered.log").read_text(encoding="utf-8"),
    )


def org_routes(folder: Path, auth: AuthService) -> OrgRoutes:
    """Organization routes over a config and state folder of their own, for a test server."""
    return OrgRoutes(ConfigWatcher(folder / "antsible.d"), ActivityLog(folder / "state"), auth)
