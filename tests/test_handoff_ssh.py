"""An SSH key's passphrase is given to ssh-add, then removed, and hidden from the log."""

# =============================================================================
# Imports
# =============================================================================

import subprocess

from pathlib import Path
from typing  import Any

import pytest

from antsible import handoff as handoff_module
from antsible.config.model import Credential
from antsible.handoff import Handoff, _add_ssh_key


# =============================================================================
# Tests
# =============================================================================

@pytest.mark.parametrize("worked", [True, False])
def test_the_passphrase_file_and_helper_are_gone_once_ssh_add_has_run(
        tmp_path: Path, monkeypatch: pytest.MonkeyPatch, worked: bool) -> None:
    seen: list[list[str]] = []

    def fake(command: list[str], **kwargs: Any) -> subprocess.CompletedProcess[bytes]:
        env = kwargs["env"]
        seen.append([path.name for path in tmp_path.iterdir()])
        assert Path(env["SSH_ASKPASS"]).exists()
        return subprocess.CompletedProcess(command, 0 if worked else 1)

    monkeypatch.setattr(handoff_module, "run_bounded", fake)
    handoff = Handoff()
    handoff.env["SSH_AUTH_SOCK"] = str(tmp_path / "agent")
    handoff.agent = object()  # type: ignore[assignment]  # Already started.
    credential = Credential.__new__(Credential)
    object.__setattr__(credential, "name", "deploy")
    secret = {"private_key": bytearray(b"KEY"), "passphrase": bytearray(b"correct horse")}
    if worked:
        _add_ssh_key(tmp_path, handoff, credential, secret)
    else:
        with pytest.raises(handoff_module.HandoffFailed):
            _add_ssh_key(tmp_path, handoff, credential, secret)
    assert sorted(seen[0]) == ["askpass", "passphrase"]
    assert list(tmp_path.iterdir()) == []
    assert handoff.files == []
    assert handoff.secret_values == ["correct horse"]
