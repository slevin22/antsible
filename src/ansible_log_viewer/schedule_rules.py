"""When schedules run: a small readable grammar, standard cron, and the times both give.

The readable forms (``every:`` in a schedule's file)::

    day at 02:00                      every day
    weekday at 02:00                  Monday to Friday
    weekend at 10:00                  Saturday and Sunday
    monday and thursday at 18:30      named days (also: mon, tue, …; "monday, wednesday")
    first monday of the month at 09:00     first, second, third, fourth or last
    day 15 of the month at 06:00      a day of the month
    hour at :15                       every hour, at a minute
    15 minutes                        every 15 minutes, from the top of the hour
    2 hours                           every 2 hours, on the hour
    "at" takes several times: "day at 08:00 and 20:00"

Anything harder uses ``cron:`` with five fields (minute hour day month weekday), each ``*``, a
number, a range ``a-b``, a list ``a,b`` or a step ``*/n`` / ``a-b/n``. As in cron, when both day
fields are restricted a day matches either.

Times are worked out in the schedule's timezone. A local time that does not exist (the hour
skipped when clocks go forward) is skipped; one that happens twice is used once.
"""

# =============================================================================
# Imports
# =============================================================================

import datetime
import re

from dataclasses import dataclass
from zoneinfo    import ZoneInfo, ZoneInfoNotFoundError


# =============================================================================
# Constants
# =============================================================================

DAYS      = ("monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday")
SHORT     = {day[:3]: index for index, day in enumerate(DAYS)}
ORDINALS  = {"first": 1, "second": 2, "third": 3, "fourth": 4, "last": -1}
MAX_DAYS  = 800
UTC       = datetime.timezone.utc

TIME      = re.compile(r"^([01]?\d|2[0-3]):([0-5]\d)$")
EVERY_N   = re.compile(r"^(\d{1,3}) (minute|minutes|hour|hours)$")
HOURLY    = re.compile(r"^hour at :([0-5]\d)$")
NTH       = re.compile(r"^(first|second|third|fourth|last) (\w+) of the month$")
DAY_OF    = re.compile(r"^day ([1-9]|[12]\d|3[01]) of the month$")


# =============================================================================
# Types
# =============================================================================

class RuleProblem(ValueError):
    """A rule that cannot be read. The message says why, in plain words."""


@dataclass(frozen=True)
class Rule:
    """When something runs, as sets: minutes, hours, days of the month, months, weekdays (0 is
    Monday). ``None`` means any. ``nth`` restricts to one weekday's nth (or last) in a month."""

    minutes : frozenset[int]
    hours   : frozenset[int]
    days    : frozenset[int] | None
    months  : frozenset[int] | None
    weekdays: frozenset[int] | None
    nth     : tuple[int, int] | None
    words   : str

    def day_matches(self, day: datetime.date) -> bool:
        if self.months is not None and day.month not in self.months:
            return False
        if self.nth is not None:
            weekday, which = self.nth
            if day.weekday() != weekday:
                return False
            if which == -1:
                return (day + datetime.timedelta(days=7)).month != day.month
            return (day.day - 1) // 7 + 1 == which
        if self.days is not None and self.weekdays is not None:
            return day.day in self.days or day.weekday() in self.weekdays
        if self.days is not None:
            return day.day in self.days
        if self.weekdays is not None:
            return day.weekday() in self.weekdays
        return True


# =============================================================================
# Helpers
# =============================================================================

def _day(word: str) -> int:
    word = word.strip().lower()
    if word in DAYS:
        return DAYS.index(word)
    if word[:3] in SHORT and DAYS[SHORT[word[:3]]].startswith(word):
        return SHORT[word[:3]]
    raise RuleProblem(f"“{word}” is not a day of the week.")


def _times(text: str) -> tuple[frozenset[int], frozenset[int], list[tuple[int, int]]]:
    pairs = []
    for part in re.split(r"\s*(?:,|\band\b)\s*", text.strip()):
        found = TIME.match(part)
        if not found:
            raise RuleProblem(f"“{part}” is not a time such as 02:00.")
        pairs.append((int(found.group(1)), int(found.group(2))))
    return (frozenset(minute for _, minute in pairs), frozenset(hour for hour, _ in pairs), pairs)


def _say_times(pairs: list[tuple[int, int]]) -> str:
    shown = [f"{hour:02d}:{minute:02d}" for hour, minute in sorted(pairs)]
    return shown[0] if len(shown) == 1 else ", ".join(shown[:-1]) + f" and {shown[-1]}"


def _field(text: str, low: int, high: int, name: str) -> frozenset[int] | None:
    """One cron field as a set, or ``None`` for ``*``."""
    if text == "*":
        return None
    found: set[int] = set()
    for part in text.split(","):
        step = 1
        if "/" in part:
            part, step_text = part.split("/", 1)
            if not step_text.isdigit() or int(step_text) < 1:
                raise RuleProblem(f"The {name} step “{step_text}” should be a whole number.")
            step = int(step_text)
        if part == "*":
            start, end = low, high
        elif "-" in part:
            first, last = part.split("-", 1)
            if not first.isdigit() or not last.isdigit():
                raise RuleProblem(f"“{part}” is not a range of {name}s.")
            start, end = int(first), int(last)
        elif part.isdigit():
            start = end = int(part)
            if step != 1:
                end = high
        else:
            raise RuleProblem(f"“{part}” is not a {name}.")
        if not low <= start <= end <= high:
            raise RuleProblem(f"{name.capitalize()}s go from {low} to {high}.")
        found.update(range(start, end + 1, step))
    return frozenset(found)


# =============================================================================
# Core Logic
# =============================================================================

@dataclass(frozen=True)
class Schedule:
    """A rule, and for the readable form the exact times of day it names (so "08:00 and
    20:30" means those two times, not every pairing of their hours and minutes)."""

    rule : Rule
    exact: tuple[tuple[int, int], ...] | None = None

    def times_of_day(self) -> list[tuple[int, int]]:
        if self.exact is not None:
            return sorted(self.exact)
        return sorted((hour, minute) for hour in self.rule.hours for minute in self.rule.minutes)


def parse_every(text: str) -> Schedule:
    """Read the readable grammar. Raises RuleProblem with a plain reason."""
    words = " ".join(text.lower().split())
    every_n = EVERY_N.match(words)
    if every_n:
        count, unit = int(every_n.group(1)), every_n.group(2)
        if unit.startswith("minute"):
            if not 1 <= count <= 59:
                raise RuleProblem("Every so many minutes takes 1 to 59.")
            rule = Rule(frozenset(range(0, 60, count)), frozenset(range(24)), None, None, None,
                        None, f"every {count} minute{'s' if count > 1 else ''}")
        else:
            if not 1 <= count <= 23:
                raise RuleProblem("Every so many hours takes 1 to 23.")
            rule = Rule(frozenset({0}), frozenset(range(0, 24, count)), None, None, None, None,
                        f"every {count} hour{'s' if count > 1 else ''}, on the hour")
        return Schedule(rule)
    hourly = HOURLY.match(words)
    if hourly:
        minute = int(hourly.group(1))
        return Schedule(Rule(frozenset({minute}), frozenset(range(24)), None, None, None, None,
                             f"every hour at :{minute:02d}"))
    if " at " not in words:
        raise RuleProblem("Say when, such as “weekday at 02:00”, “15 minutes” or “hour at :15”.")
    when, at = words.rsplit(" at ", 1)
    minutes, hours, pairs = _times(at)
    exact = tuple(pairs)
    said = _say_times(pairs)
    if when == "day":
        rule = Rule(minutes, hours, None, None, None, None, f"every day at {said}")
    elif when == "weekday":
        rule = Rule(minutes, hours, None, None, frozenset(range(5)), None,
                    f"every weekday at {said}")
    elif when == "weekend":
        rule = Rule(minutes, hours, None, None, frozenset({5, 6}), None,
                    f"every weekend day at {said}")
    elif found := NTH.match(when):
        weekday = _day(found.group(2))
        rule = Rule(minutes, hours, None, None, None, (weekday, ORDINALS[found.group(1)]),
                    f"the {found.group(1)} {DAYS[weekday].capitalize()} of each month at {said}")
    elif found := DAY_OF.match(when):
        rule = Rule(minutes, hours, frozenset({int(found.group(1))}), None, None, None,
                    f"day {found.group(1)} of each month at {said}")
    else:
        days = sorted({_day(part) for part in re.split(r"\s*(?:,|\band\b)\s*", when) if part})
        names = [DAYS[day].capitalize() for day in days]
        listed = names[0] if len(names) == 1 else ", ".join(names[:-1]) + f" and {names[-1]}"
        rule = Rule(minutes, hours, None, None, frozenset(days), None, f"every {listed} at {said}")
    return Schedule(rule, exact)


def parse_cron(text: str) -> Schedule:
    """Read a five-field cron rule. Raises RuleProblem with a plain reason."""
    fields = text.split()
    if len(fields) != 5:
        raise RuleProblem("Cron takes five fields: minute, hour, day, month and weekday.")
    minutes  = _field(fields[0], 0, 59, "minute")
    hours    = _field(fields[1], 0, 23, "hour")
    days     = _field(fields[2], 1, 31, "day")
    months   = _field(fields[3], 1, 12, "month")
    weekdays = _field(fields[4], 0, 7, "weekday")
    # Cron counts Sunday as 0 or 7; these rules count Monday as 0.
    weekdays = frozenset((day - 1) % 7 for day in weekdays) if weekdays is not None else None
    return Schedule(Rule(minutes if minutes is not None else frozenset(range(60)),
                         hours if hours is not None else frozenset(range(24)),
                         days, months, weekdays, None, f"cron “{text}”"))


def zone(name: str) -> ZoneInfo:
    """A timezone by its name, such as Europe/London. Raises RuleProblem."""
    try:
        return ZoneInfo(name)
    except (ZoneInfoNotFoundError, ValueError) as error:
        raise RuleProblem(f"“{name}” is not a timezone, such as Europe/London or UTC.") from error


def next_times(schedule: Schedule, timezone: ZoneInfo, after: datetime.datetime,
               count: int) -> list[datetime.datetime]:
    """The next ``count`` times (in UTC) strictly after ``after``."""
    found: list[datetime.datetime] = []
    local_after = after.astimezone(timezone)
    day = local_after.date()
    for _ in range(MAX_DAYS):
        if schedule.rule.day_matches(day):
            for hour, minute in schedule.times_of_day():
                wall = datetime.datetime(day.year, day.month, day.day, hour, minute,
                                         tzinfo=timezone)
                moment = wall.astimezone(UTC)
                if moment.astimezone(timezone).replace(tzinfo=None) != wall.replace(tzinfo=None):
                    continue  # This local time does not exist on this day.
                if moment > after.astimezone(UTC):
                    found.append(moment)
                    if len(found) == count:
                        return found
        day += datetime.timedelta(days=1)
    return found


def describe(schedule: Schedule, timezone_name: str) -> str:
    """The rule in plain words, with its timezone."""
    return f"{schedule.rule.words[0].upper()}{schedule.rule.words[1:]} ({timezone_name})"
