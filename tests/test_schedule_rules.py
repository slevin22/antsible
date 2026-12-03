"""Schedule rules: the readable grammar, cron, timezones and the times they give."""

# =============================================================================
# Imports
# =============================================================================

import datetime

import pytest

from ansible_log_viewer.schedule_rules import (RuleProblem, describe, next_times, parse_cron,
                                               parse_every, zone)


# =============================================================================
# Helpers
# =============================================================================

UTC = datetime.timezone.utc
# A Wednesday.
START = datetime.datetime(2026, 12, 2, 12, 0, tzinfo=UTC)


def local(text: str, timezone: str = "UTC", count: int = 3, cron: bool = False) -> list[str]:
    schedule = parse_cron(text) if cron else parse_every(text)
    place = zone(timezone)
    return [moment.astimezone(place).strftime("%a %d %H:%M")
            for moment in next_times(schedule, place, START, count)]


# =============================================================================
# Tests
# =============================================================================

def test_the_readable_grammar() -> None:
    assert local("day at 02:00") == ["Thu 03 02:00", "Fri 04 02:00", "Sat 05 02:00"]
    assert local("weekday at 02:00") == ["Thu 03 02:00", "Fri 04 02:00", "Mon 07 02:00"]
    assert local("weekend at 10:00", count=2) == ["Sat 05 10:00", "Sun 06 10:00"]
    assert local("monday and thursday at 18:30") == ["Thu 03 18:30", "Mon 07 18:30",
                                                     "Thu 10 18:30"]
    assert local("first monday of the month at 09:00", count=2) == ["Mon 07 09:00", "Mon 04 09:00"]
    assert local("last friday of the month at 17:00", count=1) == ["Fri 25 17:00"]
    assert local("day 15 of the month at 06:00", count=1) == ["Tue 15 06:00"]
    assert local("hour at :15", count=2) == ["Wed 02 12:15", "Wed 02 13:15"]
    assert local("15 minutes", count=2) == ["Wed 02 12:15", "Wed 02 12:30"]
    assert local("day at 08:00 and 20:30", count=2) == ["Wed 02 20:30", "Thu 03 08:00"]


def test_cron() -> None:
    assert local("0 2 * * 1-5", cron=True) == ["Thu 03 02:00", "Fri 04 02:00", "Mon 07 02:00"]
    assert local("*/20 * * * *", cron=True, count=2) == ["Wed 02 12:20", "Wed 02 12:40"]
    assert local("0 9 1 * 0", cron=True, count=2) == ["Sun 06 09:00", "Sun 13 09:00"]
    assert local("0 9 * * 7", cron=True, count=1) == ["Sun 06 09:00"]


def test_timezones_and_daylight_saving() -> None:
    assert local("day at 02:00", "America/New_York", count=1) == ["Thu 03 02:00"]
    spring = parse_every("day at 02:30")
    place  = zone("America/New_York")
    before = datetime.datetime(2027, 3, 13, 12, 0, tzinfo=UTC)
    times  = [moment.astimezone(place).strftime("%d %H:%M")
              for moment in next_times(spring, place, before, 2)]
    assert times == ["15 02:30", "16 02:30"]


@pytest.mark.parametrize(("text", "message"), [
    ("day at 25:00", "not a time"), ("funday at 02:00", "not a day"), ("weekday", "Say when"),
    ("90 minutes", "1 to 59"),
])
def test_unreadable_rules_say_why(text: str, message: str) -> None:
    with pytest.raises(RuleProblem, match=message):
        parse_every(text)


def test_bad_cron_and_zones_say_why() -> None:
    with pytest.raises(RuleProblem, match="five fields"):
        parse_cron("0 2 * *")
    with pytest.raises(RuleProblem, match="go from 0 to 59"):
        parse_cron("75 2 * * *")
    with pytest.raises(RuleProblem, match="not a timezone"):
        zone("Mars/Olympus")


def test_rules_are_described_in_plain_words() -> None:
    assert describe(parse_every("weekday at 02:00"), "UTC") == "Every weekday at 02:00 (UTC)"
    assert describe(parse_every("monday and thursday at 18:30"), "Europe/London") == \
        "Every Monday and Thursday at 18:30 (Europe/London)"
