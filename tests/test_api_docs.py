"""The API page in the Guide names every route, so nothing the pages can do goes undocumented."""

from pathlib import Path

from ansible_log_viewer.server import CHANGES, READS

API_PAGE = Path(__file__).parent.parent / "src/ansible_log_viewer/web/guide/api.md"


def test_every_route_is_in_the_api_page() -> None:
    page = API_PAGE.read_text(encoding="utf-8")
    missing = [route for route in [*READS, *CHANGES] if f"`{route}`" not in page]
    assert missing == []
