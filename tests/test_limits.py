"""How often one person may launch or write to the vault."""

# =============================================================================
# Imports
# =============================================================================

from antsible.limits import RateLimit


# =============================================================================
# Tests
# =============================================================================

def test_a_window_holds_so_many_and_then_makes_room_again() -> None:
    clock = [0.0]
    limit = RateLimit(3, 60, clock=lambda: clock[0])
    assert [limit.allow("sam") for _ in range(4)] == [True, True, True, False]
    assert limit.allow("pat")               # Each person has a window of their own.
    clock[0] += 59
    assert not limit.allow("sam")
    clock[0] += 2                           # The first three have left the window.
    assert limit.allow("sam")
