"""How searches match, as the pages' search.js does: each word typed must be found, a plain
word anywhere in the text, a word with * or ? as a wildcard pattern against one of the text's
own words; or, asked for, one regular expression. Letter case never matters."""

# =============================================================================
# Imports
# =============================================================================

import fnmatch
import re

from collections.abc import Callable


# =============================================================================
# Constants
# =============================================================================

# A regular expression longer than this is refused, as is one that cannot be read.
MAX_PATTERN = 500


# =============================================================================
# Core Logic
# =============================================================================

def matcher(query: str, regex: bool = False) -> Callable[[str], bool]:
    """A test for ``query``; one that matches nothing when a regular expression cannot be read."""
    typed = query.strip()
    if not typed:
        return lambda _text: True
    if regex:
        if len(typed) > MAX_PATTERN:
            return lambda _text: False
        try:
            pattern = re.compile(typed, re.IGNORECASE)
        except re.error:
            return lambda _text: False
        return lambda text: pattern.search(text) is not None
    words = typed.lower().split()

    def test(text: str) -> bool:
        lower = text.lower()
        pieces = lower.split()
        return all(any(fnmatch.fnmatchcase(piece, word) for piece in pieces)
                   if ("*" in word or "?" in word) else word in lower for word in words)
    return test


__all__ = ["matcher"]
