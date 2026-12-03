"""Writing state files in one step."""

# =============================================================================
# Imports
# =============================================================================

import stat
import threading

from pathlib import Path

from antsible.atomic import write_private


# =============================================================================
# Tests
# =============================================================================

def test_a_file_is_replaced_whole_and_private(tmp_path: Path) -> None:
    path = tmp_path / "status.json"
    path.write_text("old")
    write_private(path, '{"state": "new"}')
    assert path.read_text() == '{"state": "new"}'
    assert stat.S_IMODE(path.stat().st_mode) == 0o600
    assert [item.name for item in tmp_path.iterdir()] == ["status.json"]


def test_writers_at_once_never_share_a_temporary_file(tmp_path: Path) -> None:
    path    = tmp_path / "status.json"
    threads = [threading.Thread(target=write_private, args=(path, chr(65 + number) * 1000))
               for number in range(20)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    text = path.read_text()
    assert len(set(text)) == 1 and len(text) == 1000
    assert [item.name for item in tmp_path.iterdir()] == ["status.json"]
