"""Runs' secrets go only to folders in memory: the mount table decides, and a run with secrets
is refused, saying how to fix it, when its folder would be on disk."""

from pathlib import Path

import pytest

from ansible_log_viewer.running         import private
from ansible_log_viewer.running.private import NOT_IN_MEMORY, _mount_type, in_memory

TABLE = """\
22 1 0:21 / / rw,relatime shared:1 - ext4 /dev/sda1 rw
30 22 0:27 / /run rw,nosuid shared:5 - tmpfs tmpfs rw,mode=755
31 30 0:28 / /run/user/1000 rw,nosuid shared:6 - tmpfs tmpfs rw,size=812k,mode=700
40 22 0:33 / /home rw,relatime shared:9 - btrfs /dev/sda2 rw
41 22 0:34 / /srv/my\\040disk rw shared:10 - xfs /dev/sdb1 rw
"""


def test_the_deepest_mount_holding_a_path_decides() -> None:
    assert _mount_type(Path("/run/user/1000/antsible/web"), TABLE) == "tmpfs"
    assert _mount_type(Path("/run/antsible"), TABLE) == "tmpfs"
    assert _mount_type(Path("/home/sam/.local/state"), TABLE) == "btrfs"
    assert _mount_type(Path("/srv/my disk/x"), TABLE) == "xfs"
    assert _mount_type(Path("/runner"), TABLE) == "ext4"


def test_without_a_mount_table_nothing_counts_as_memory(monkeypatch: pytest.MonkeyPatch,
                                                         tmp_path: Path) -> None:
    monkeypatch.setattr(private, "MOUNT_TABLE", tmp_path / "missing")
    assert not in_memory(tmp_path)


def test_the_refusal_says_how_to_fix_it() -> None:
    assert "XDG_RUNTIME_DIR" in NOT_IN_MEMORY and "tmpfs" in NOT_IN_MEMORY
