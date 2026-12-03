"""Every link into the Guide, from refusals and from the pages, names a page and heading it has."""

# =============================================================================
# Imports
# =============================================================================

import re
from pathlib import Path

from ansible_log_viewer.problems import HELP


# =============================================================================
# Constants
# =============================================================================

WEB   = Path(__file__).resolve().parents[1] / "src" / "ansible_log_viewer" / "web"
GUIDE = WEB / "guide"

# guide.html#page or guide.html#page/heading, and the Guide places given to howLink and
# emptyState, as "page" or "page/heading".
ADDRESS = re.compile(r"guide\.html#([a-z0-9-]+(?:/[a-z0-9-]+)?)")
PLACE   = re.compile(r"(?<!function )(?:howLink|emptyState)\([^;]*?"
                     r"\"([a-z0-9-]+(?:/[a-z0-9-]+)?)\"\)")


# =============================================================================
# Helpers
# =============================================================================

def slug(text: str) -> str:
    """A heading's anchor, as the Guide page makes it (markdown.js slug)."""
    return re.sub(r"^-+|-+$", "", re.sub(r"[^a-z0-9]+", "-", text.lower()))


def headings(page: str) -> set[str]:
    text = (GUIDE / f"{page}.md").read_text(encoding="utf-8")
    return {slug(line.lstrip("#").strip()) for line in text.splitlines() if line.startswith("#")}


def resolves(place: str) -> bool:
    page, _, heading = place.partition("/")
    if not (GUIDE / f"{page}.md").is_file():
        return False
    return not heading or heading in headings(page)


# =============================================================================
# Tests
# =============================================================================

def test_refusal_help_links_resolve() -> None:
    for code, address in HELP.items():
        place = address.removeprefix("guide.html#")
        assert resolves(place), f"{code}: {address}"


def test_page_guide_links_resolve() -> None:
    found: list[tuple[str, str]] = []
    for path in [*WEB.glob("*.js"), *WEB.glob("*.html")]:
        text = path.read_text(encoding="utf-8")
        found += [(path.name, place) for place in ADDRESS.findall(text)]
        found += [(path.name, place) for place in PLACE.findall(text)]
    assert found
    broken = [f"{name}: {place}" for name, place in found if not resolves(place)]
    assert not broken, broken
