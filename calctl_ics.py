"""Minimal ICS (RFC 5545) export/import for calctl.

Export writes a valid VCALENDAR with UTC timestamps. Import handles the
common VEVENT fields (SUMMARY, DTSTART, DTEND/DURATION, LOCATION,
DESCRIPTION, URL, basic RRULE) — enough for files produced by Calendar,
Google Calendar, and Outlook. Exotic features (VTIMEZONE-dependent
recurrences, attachments) are ignored with a warning.
"""

from __future__ import annotations

import re
from datetime import date, datetime, timedelta, timezone

from calctl_serialization import parse_iso

PRODID = "-//calctl//calctl//EN"


# ---------------------------------------------------------------------------
# Export

def _escape(text: str) -> str:
    return (
        text.replace("\\", "\\\\")
        .replace(";", "\\;")
        .replace(",", "\\,")
        .replace("\r\n", "\\n")
        .replace("\n", "\\n")
    )


def _fold(line: str) -> str:
    """Fold lines longer than 75 octets per RFC 5545."""
    out = []
    raw = line.encode("utf-8")
    while len(raw) > 75:
        cut = 75
        # don't split a UTF-8 sequence
        while cut > 1 and (raw[cut] & 0xC0) == 0x80:
            cut -= 1
        out.append(raw[:cut].decode("utf-8"))
        raw = b" " + raw[cut:]
    out.append(raw.decode("utf-8"))
    return "\r\n".join(out)


def _utc(dt_str: str) -> str:
    dt = datetime.fromisoformat(dt_str.replace("Z", "+00:00"))
    if dt.tzinfo is None:
        dt = dt.astimezone()
    return dt.astimezone(timezone.utc).strftime("%Y%m%dT%H%M%SZ")


def events_to_ics(events: list[dict]) -> str:
    now = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    lines = [
        "BEGIN:VCALENDAR",
        "VERSION:2.0",
        f"PRODID:{PRODID}",
        "CALSCALE:GREGORIAN",
    ]
    for ev in events:
        lines.append("BEGIN:VEVENT")
        uid = ev.get("id") or f"calctl-{now}"
        lines.append(_fold(f"UID:{_escape(uid)}"))
        lines.append(f"DTSTAMP:{now}")
        if ev.get("allDay"):
            # All-day events are calendar dates, not instants: take the
            # date straight from the string so no timezone shift applies.
            start = date.fromisoformat(ev["start"][:10])
            end = date.fromisoformat(ev["end"][:10])
            # EventKit reports an all-day end as the last second of the
            # final day; ICS DTEND is an exclusive midnight.
            if ev["end"][11:19] not in ("", "00:00:00"):
                end += timedelta(days=1)
            if end <= start:
                end = start + timedelta(days=1)
            lines.append(f"DTSTART;VALUE=DATE:{start.strftime('%Y%m%d')}")
            lines.append(f"DTEND;VALUE=DATE:{end.strftime('%Y%m%d')}")
        else:
            lines.append(f"DTSTART:{_utc(ev['start'])}")
            lines.append(f"DTEND:{_utc(ev['end'])}")
        lines.append(_fold(f"SUMMARY:{_escape(ev.get('title') or '')}"))
        if ev.get("location"):
            lines.append(_fold(f"LOCATION:{_escape(ev['location'])}"))
        if ev.get("notes"):
            lines.append(_fold(f"DESCRIPTION:{_escape(ev['notes'])}"))
        if ev.get("url"):
            lines.append(_fold(f"URL:{ev['url']}"))
        if ev.get("rrule"):
            lines.append(f"RRULE:{ev['rrule']}")
        lines.append("END:VEVENT")
    lines.append("END:VCALENDAR")
    return "\r\n".join(lines) + "\r\n"


# ---------------------------------------------------------------------------
# Import

def _unescape(text: str) -> str:
    out, i = [], 0
    while i < len(text):
        c = text[i]
        if c == "\\" and i + 1 < len(text):
            nxt = text[i + 1]
            out.append("\n" if nxt in "nN" else nxt)
            i += 2
        else:
            out.append(c)
            i += 1
    return "".join(out)


def _unfold(text: str) -> list[str]:
    lines = []
    for raw in text.replace("\r\n", "\n").replace("\r", "\n").split("\n"):
        if raw[:1] in (" ", "\t") and lines:
            lines[-1] += raw[1:]
        else:
            lines.append(raw)
    return [l for l in lines if l]


def _parse_ics_dt(value: str, params: dict) -> tuple[str, bool]:
    """Return (ISO local string for the bridge, is_date_only)."""
    value = value.strip()
    if params.get("VALUE") == "DATE" or re.fullmatch(r"\d{8}", value):
        dt = datetime.strptime(value, "%Y%m%d")
        return dt.strftime("%Y-%m-%dT%H:%M:%S"), True
    if value.endswith("Z"):
        dt = datetime.strptime(value, "%Y%m%dT%H%M%SZ").replace(tzinfo=timezone.utc)
        return dt.astimezone().replace(tzinfo=None).strftime("%Y-%m-%dT%H:%M:%S"), False
    # Floating or TZID-qualified local time: treat as local wall clock.
    dt = datetime.strptime(value, "%Y%m%dT%H%M%S")
    return dt.strftime("%Y-%m-%dT%H:%M:%S"), False


def _parse_ics_duration(value: str) -> timedelta:
    m = re.fullmatch(
        r"(?P<sign>[+-])?P(?:(?P<d>\d+)D)?(?:T(?:(?P<h>\d+)H)?(?:(?P<m>\d+)M)?(?:(?P<s>\d+)S)?)?(?:(?P<w>\d+)W)?",
        value.strip(),
    )
    if not m:
        raise ValueError(f"bad DURATION: {value!r}")
    td = timedelta(
        days=int(m.group("d") or 0),
        hours=int(m.group("h") or 0),
        minutes=int(m.group("m") or 0),
        seconds=int(m.group("s") or 0),
        weeks=int(m.group("w") or 0),
    )
    return -td if m.group("sign") == "-" else td


def parse_rrule(value: str) -> dict | None:
    """Convert an RRULE string into the bridge's recurrence payload."""
    parts = {}
    for chunk in value.split(";"):
        if "=" in chunk:
            k, v = chunk.split("=", 1)
            parts[k.upper()] = v
    freq = parts.get("FREQ", "").lower()
    if freq not in ("daily", "weekly", "monthly", "yearly"):
        return None
    rec = {"freq": freq, "interval": int(parts.get("INTERVAL", 1))}
    if "COUNT" in parts:
        rec["count"] = int(parts["COUNT"])
    if "UNTIL" in parts:
        until, _ = _parse_ics_dt(parts["UNTIL"], {})
        rec["until"] = until
    return rec


def parse_ics(text: str) -> tuple[list[dict], list[str]]:
    """Parse ICS text into bridge `create` payloads.

    Returns (events, warnings).
    """
    events, warnings = [], []
    current = None
    for line in _unfold(text):
        if ":" not in line:
            continue
        head, value = line.split(":", 1)
        name, *param_parts = head.split(";")
        name = name.upper()
        params = {}
        for pp in param_parts:
            if "=" in pp:
                k, v = pp.split("=", 1)
                params[k.upper()] = v

        if name == "BEGIN" and value.upper() == "VEVENT":
            current = {}
            continue
        if name == "END" and value.upper() == "VEVENT":
            if current is not None:
                ev = _finish_event(current, warnings)
                if ev:
                    events.append(ev)
            current = None
            continue
        if current is None:
            continue

        try:
            if name == "SUMMARY":
                current["title"] = _unescape(value)
            elif name == "DTSTART":
                current["start"], current["allDay"] = _parse_ics_dt(value, params)
            elif name == "DTEND":
                current["end"], _ = _parse_ics_dt(value, params)
            elif name == "DURATION":
                current["_duration"] = _parse_ics_duration(value)
            elif name == "LOCATION":
                current["location"] = _unescape(value)
            elif name == "DESCRIPTION":
                current["notes"] = _unescape(value)
            elif name == "URL":
                current["url"] = value.strip()
            elif name == "RRULE":
                rec = parse_rrule(value)
                if rec:
                    current["recurrence"] = rec
                else:
                    warnings.append(f"skipped unsupported RRULE: {value}")
        except ValueError as e:
            warnings.append(f"{current.get('title', '(untitled)')}: {e}")
    return events, warnings


def _finish_event(ev: dict, warnings: list[str]) -> dict | None:
    if "start" not in ev:
        warnings.append(f"skipped event without DTSTART: {ev.get('title', '(untitled)')}")
        return None
    ev.setdefault("title", "(untitled)")
    duration = ev.pop("_duration", None)
    if "end" not in ev:
        start = datetime.fromisoformat(ev["start"])
        if duration is not None:
            end = start + duration
        elif ev.get("allDay"):
            end = start + timedelta(days=1)
        else:
            end = start + timedelta(hours=1)
        ev["end"] = end.strftime("%Y-%m-%dT%H:%M:%S")
    return ev
