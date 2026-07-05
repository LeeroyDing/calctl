"""Natural-language date/time parsing for calctl.

Pure Python, no dependencies. All datetimes are naive local time; the
Swift bridge interprets them in the machine's current timezone.

parse_when() returns (datetime, has_time) so callers can distinguish
"tomorrow" (a day, suitable for all-day events) from "tomorrow 3pm".
"""

from __future__ import annotations

import re
from datetime import datetime, date, time, timedelta


class DateParseError(ValueError):
    pass


WEEKDAYS = {
    "monday": 0, "mon": 0,
    "tuesday": 1, "tue": 1, "tues": 1,
    "wednesday": 2, "wed": 2,
    "thursday": 3, "thu": 3, "thur": 3, "thurs": 3,
    "friday": 4, "fri": 4,
    "saturday": 5, "sat": 5,
    "sunday": 6, "sun": 6,
}

MONTHS = {
    "january": 1, "jan": 1,
    "february": 2, "feb": 2,
    "march": 3, "mar": 3,
    "april": 4, "apr": 4,
    "may": 5,
    "june": 6, "jun": 6,
    "july": 7, "jul": 7,
    "august": 8, "aug": 8,
    "september": 9, "sep": 9, "sept": 9,
    "october": 10, "oct": 10,
    "november": 11, "nov": 11,
    "december": 12, "dec": 12,
}

_TIME_RE = re.compile(
    r"^(?P<h>\d{1,2})(?::(?P<m>\d{2}))?\s*(?P<ampm>am|pm)?$", re.IGNORECASE
)
_RELATIVE_RE = re.compile(
    r"^(?:in\s+|\+)(?P<n>\d+)\s*(?P<unit>m|min|mins|minute|minutes|h|hr|hrs|hour|hours|d|day|days|w|week|weeks)$",
    re.IGNORECASE,
)
_DURATION_PART_RE = re.compile(r"(\d+)\s*(d|h|m)", re.IGNORECASE)


def _parse_time_word(word: str):
    """Return a time or None."""
    lw = word.lower()
    if lw == "noon":
        return time(12, 0)
    if lw == "midnight":
        return time(0, 0)
    m = _TIME_RE.match(word)
    if not m:
        return None
    hour = int(m.group("h"))
    minute = int(m.group("m") or 0)
    ampm = (m.group("ampm") or "").lower()
    # A bare 1-2 digit number with no colon and no am/pm is too ambiguous
    # to treat as a time ("calctl agenda 7" should not mean 7am).
    if not ampm and m.group("m") is None:
        return None
    if ampm == "pm" and hour != 12:
        hour += 12
    elif ampm == "am" and hour == 12:
        hour = 0
    if hour > 23 or minute > 59:
        return None
    return time(hour, minute)


def _parse_day_words(words: list[str], base: datetime):
    """Try to interpret words as a calendar day. Return date or None."""
    text = " ".join(words).lower()
    today = base.date()

    if text in ("today", "tod"):
        return today
    if text in ("tomorrow", "tom", "tmr"):
        return today + timedelta(days=1)
    if text == "yesterday":
        return today - timedelta(days=1)

    # "monday" = the upcoming Monday (1-7 days ahead);
    # "next monday" = the one after that.
    m = re.match(r"^(next\s+)?([a-z]+)$", text)
    if m and m.group(2) in WEEKDAYS:
        target = WEEKDAYS[m.group(2)]
        delta = (target - today.weekday()) % 7
        if delta == 0:
            delta = 7
        if m.group(1):
            delta += 7
        return today + timedelta(days=delta)

    # ISO date: 2026-07-10
    m = re.match(r"^(\d{4})-(\d{1,2})-(\d{1,2})$", text)
    if m:
        try:
            return date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
        except ValueError:
            raise DateParseError(f"invalid date: {text!r}")

    # "jul 10", "10 jul", "jul 10 2026", "10 jul 2026"
    parts = text.split()
    if 2 <= len(parts) <= 3:
        month = day = year = None
        for p in parts:
            if p in MONTHS:
                month = MONTHS[p]
            elif p.isdigit():
                n = int(p)
                if n >= 1000:
                    year = n
                elif day is None:
                    day = n
                else:
                    return None
            else:
                return None
        if month and day:
            year = year or today.year
            try:
                d = date(year, month, day)
            except ValueError:
                raise DateParseError(f"invalid date: {text!r}")
            # A month/day with no year that already passed means next year.
            if len(parts) == 2 and d < today:
                d = date(year + 1, month, day)
            return d
    return None


def parse_when(text: str, base: datetime | None = None):
    """Parse a natural date/time expression.

    Returns (datetime, has_time). Raises DateParseError on failure.
    """
    base = base or datetime.now()
    text = text.strip()
    if not text:
        raise DateParseError("empty date expression")

    lw = text.lower()
    if lw == "now":
        return base.replace(second=0, microsecond=0), True

    # Relative: "in 2 hours", "+30m", "in 3 days"
    m = _RELATIVE_RE.match(lw)
    if m:
        n = int(m.group("n"))
        unit = m.group("unit")[0]
        if unit == "m":
            delta = timedelta(minutes=n)
        elif unit == "h":
            delta = timedelta(hours=n)
        elif unit == "d":
            delta = timedelta(days=n)
        else:
            delta = timedelta(weeks=n)
        result = (base + delta).replace(second=0, microsecond=0)
        return result, unit in ("m", "h")

    # Full ISO datetime: 2026-07-10T14:00[:ss] or "2026-07-10 14:00"
    m = re.match(r"^(\d{4}-\d{1,2}-\d{1,2})[T ](\d{1,2}:\d{2})(?::\d{2})?$", text)
    if m:
        d = _parse_day_words([m.group(1)], base)
        t = _parse_time_word(m.group(2))
        if d and t:
            return datetime.combine(d, t), True
        raise DateParseError(f"could not parse {text!r}")

    words = text.split()

    # Try: trailing time ("tomorrow 3pm", "jul 10 14:00", "mon at 9:00")
    for split in range(len(words), 0, -1):
        day_words = words[:split]
        rest = [w for w in words[split:] if w.lower() != "at"]
        t = None
        if len(rest) == 1:
            t = _parse_time_word(rest[0])
            if t is None:
                continue
        elif rest:
            continue
        if day_words and day_words[-1].lower() == "at":
            day_words = day_words[:-1]
        d = _parse_day_words(day_words, base) if day_words else base.date()
        if d is not None:
            if t is not None:
                return datetime.combine(d, t), True
            return datetime.combine(d, time(0, 0)), False

    # Bare time: "3pm", "15:00" -> today (or tomorrow if already past)
    t = _parse_time_word(text)
    if t is not None:
        result = datetime.combine(base.date(), t)
        if result < base:
            result += timedelta(days=1)
        return result, True

    raise DateParseError(
        f"could not parse date/time {text!r} "
        "(try: today, tomorrow 3pm, mon 09:00, 2026-07-10 14:00, in 2 hours)"
    )


def parse_duration(text: str) -> timedelta:
    """Parse a duration like '90m', '1h30m', '2h', '1d', or bare minutes."""
    text = text.strip().lower()
    if not text:
        raise DateParseError("empty duration")
    if text.isdigit():
        if int(text) <= 0:
            raise DateParseError("duration must be positive")
        return timedelta(minutes=int(text))
    parts = _DURATION_PART_RE.findall(text)
    if not parts or "".join(f"{n}{u}" for n, u in parts).lower() != re.sub(r"\s+", "", text):
        raise DateParseError(f"could not parse duration {text!r} (try: 30m, 1h30m, 2h, 1d)")
    total = timedelta()
    for n, unit in parts:
        n = int(n)
        unit = unit.lower()
        if unit == "d":
            total += timedelta(days=n)
        elif unit == "h":
            total += timedelta(hours=n)
        else:
            total += timedelta(minutes=n)
    if total <= timedelta():
        raise DateParseError("duration must be positive")
    return total


def parse_alarm(text: str) -> int:
    """Parse an alarm lead time ('15m', '1h', '1d', '0') into minutes before."""
    text = text.strip().lower()
    if text in ("0", "attime", "at-time"):
        return 0
    try:
        return int(parse_duration(text).total_seconds() // 60)
    except DateParseError:
        raise DateParseError(f"could not parse alarm {text!r} (try: 15m, 1h, 1d, 0)")


def day_range(d: date):
    """Return (start, end) datetimes covering the whole local day."""
    start = datetime.combine(d, time(0, 0))
    return start, start + timedelta(days=1)


def week_range(d: date, week_start: str = "monday"):
    """Return (start, end) covering the week containing d."""
    offset = d.weekday() if week_start != "sunday" else (d.weekday() + 1) % 7
    start_day = d - timedelta(days=offset)
    start = datetime.combine(start_day, time(0, 0))
    return start, start + timedelta(days=7)


def month_range(d: date):
    start = datetime.combine(d.replace(day=1), time(0, 0))
    if d.month == 12:
        nxt = date(d.year + 1, 1, 1)
    else:
        nxt = date(d.year, d.month + 1, 1)
    return start, datetime.combine(nxt, time(0, 0))
