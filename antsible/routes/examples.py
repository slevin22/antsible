"""The example config files, for pages that start a new file from one (``/api/examples``).

Every page reads the same files the server copies into ``<config dir>/examples/``, so what the
pages offer and what is on disk never differ. They hold nothing private: anyone signed in may
read them.
"""

# =============================================================================
# Imports
# =============================================================================

from http import HTTPStatus

from antsible.auth.identity   import Identity
from antsible.config.examples import KINDS, example_text
from antsible.routes.auth     import Reply, problem


# =============================================================================
# Core Logic
# =============================================================================

class ExampleRoutes:
    """Answers with Antsible's example config files."""

    def example(self, _person: Identity | None, kind: str) -> Reply:
        """The example of one kind ({kind, path, text}), or, with no kind, every kind there is
        and where its example is."""
        if not kind:
            return Reply({"kinds": dict(KINDS)})
        text = example_text(kind)
        if text is None:
            return problem(f"There is no example of a “{kind[:60]}”.", HTTPStatus.NOT_FOUND)
        return Reply({"kind": kind, "path": KINDS[kind], "text": text})
