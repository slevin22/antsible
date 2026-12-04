"""How searches match, as the pages' search.js does: each word typed must be found, a plain
word anywhere in the text, a word with * or ? as a wildcard pattern against one of the text's
own words; or, asked for, one regular expression. Letter case never matters.

A regular expression from a viewer is never run in the server's own process: Python's ``re``
can backtrack for hours and holds the interpreter while it does, so one pattern would stall
every page. ``search`` runs it in a short-lived process of its own, with a deadline and a cap on
the text it is given, and refuses patterns that repeat a repeat (the usual runaway shape)."""

# =============================================================================
# Imports
# =============================================================================

import fnmatch
import json
import re
import subprocess
import sys

from collections.abc import Callable, Iterable


# =============================================================================
# Constants
# =============================================================================

# A regular expression longer than this is refused, as is one that cannot be read.
MAX_PATTERN = 500
# How long a regular expression search may take, and how much text it is given: each text's
# first part, and no more than this in all.
REGEX_SECONDS   = 2.0
REGEX_EACH      = 20_000
REGEX_ALL       = 4_000_000
# A group that repeats and holds a repeat of its own ((a+)+, (.*a){25}): refused.
REPEAT          = r"(?:[*+]|\{\d*,?\d*\})"
NESTED_REPEAT   = re.compile(rf"\((?:[^()\\]|\\.)*{REPEAT}[^()]*\)\s*{REPEAT}")
# What the separate process runs: the pattern and texts on stdin, matching positions out.
WORKER = """
import json, re, sys
asked = json.load(sys.stdin)
pattern = re.compile(asked["pattern"], re.IGNORECASE)
json.dump([at for at, text in enumerate(asked["texts"]) if pattern.search(text)], sys.stdout)
"""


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


def regex_problem(pattern: str) -> str:
    """Why a regular expression is refused, or nothing."""
    if len(pattern) > MAX_PATTERN:
        return f"A regular expression may be at most {MAX_PATTERN} characters."
    try:
        re.compile(pattern)
    except re.error as error:
        return f"The regular expression cannot be read: {error}."
    if NESTED_REPEAT.search(pattern):
        return "A regular expression may not repeat a group that itself repeats."
    return ""


def search(items: Iterable[tuple[str, str]], query: str, regex: bool = False) -> list[str]:
    """The names of ``items`` (name, text) whose text matches ``query``. A regular expression
    runs in a process of its own (see the module's note); one refused, too slow or failing
    matches nothing."""
    pairs = list(items)
    if not regex or not query.strip():
        test = matcher(query)
        return [name for name, text in pairs if test(text)]
    pattern = query.strip()
    if regex_problem(pattern):
        return []
    texts, total = [], 0
    for _, text in pairs:
        piece = text[:REGEX_EACH]
        total += len(piece)
        if total > REGEX_ALL:
            break
        texts.append(piece)
    try:
        # A list, never a shell; the pattern goes in on stdin. -I: nothing from the
        # environment or the current folder is imported.
        done = subprocess.run([sys.executable, "-I", "-c", WORKER],  # noqa: S603
                              input=json.dumps({"pattern": pattern, "texts": texts}),
                              capture_output=True, text=True, timeout=REGEX_SECONDS, check=False)
        found = json.loads(done.stdout) if done.returncode == 0 else []
    except (subprocess.TimeoutExpired, ValueError, OSError):
        return []
    return [pairs[at][0] for at in found if isinstance(at, int) and 0 <= at < len(pairs)]


__all__ = ["matcher", "regex_problem", "search"]
