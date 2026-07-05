"""Output formatting for calctl: human-readable, table, and JSON."""

from __future__ import annotations

import json
import os
import re
import sys
from datetime import datetime, date, timedelta

RESET = "\033[0m"
BOLD = "\033[1m"
DIM = "\033[2m"
CYAN = "\033[36m"
YELLOW = "\033[33m"
MAGENTA = "\033[35m"
GREEN = "\033[32m"
RED = "\033[31m"


def use_color(stream=None) -> bool:
    if os.environ.get("NO_COLOR"):
        return False
    if os.environ.get("CLICOLOR_FORCE"):
        return True
    stream = stream or sys.stdout
    return hasattr(stream, "isatty") and stream.isatty()


def paint(text: str, code: str, enabled: bool) -> str:
    return f"{code}{text}{RESET}" if enabled else text


def parse_iso(s: str) -> datetime:
    """Parse a bridge timestamp (ISO8601 with offset) into naive local time."""
    dt = datetime.fromisoformat(s.replace("Z", "+00:00"))
    if dt.tzinfo is not None:
        dt = dt.astimezone().replace(tzinfo=None)
    return dt


def fmt_day(d: date, today: date | None = None) -> str:
    today = today or date.today()
    if d == today:
        label = "Today"
    elif d == today + timedelta(days=1):
        label = "Tomorrow"
    elif d == today - timedelta(days=1):
        label = "Yesterday"
    else:
        label = d.strftime("%A")
    suffix = d.strftime("%b %-d") if d.year == today.year else d.strftime("%b %-d %Y")
    return f"{label} {suffix}"


def fmt_time_range(ev: dict) -> str:
    if ev.get("allDay"):
        return "all-day"
    start = parse_iso(ev["start"])
    end = parse_iso(ev["end"])
    s = start.strftime("%H:%M")
    if end.date() == start.date():
        return f"{s}–{end.strftime('%H:%M')}"
    return f"{s}–{end.strftime('%b %-d %H:%M')}"


def event_badges(ev: dict) -> str:
    badges = []
    if ev.get("hasRecurrence"):
        badges.append("↻")  # ↻
    if ev.get("alarms"):
        badges.append("⏰")  # ⏰
    if ev.get("attendees"):
        badges.append(f"\U0001f465{len(ev['attendees'])}")  # 👥
    if ev.get("status") == "canceled":
        badges.append("CANCELED")
    elif ev.get("status") == "tentative":
        badges.append("tentative")
    return " ".join(badges)


def print_events(events: list[dict], ids: dict[str, int], *, heading_dates: bool = True,
                 show_calendar: bool = True, stream=None) -> None:
    """Human-readable event listing, grouped by day."""
    stream = stream or sys.stdout
    color = use_color(stream)
    if not events:
        print("No events.", file=stream)
        return
    today = date.today()
    current_day = None
    for ev in events:
        d = parse_iso(ev["start"]).date()
        if heading_dates and d != current_day:
            current_day = d
            if color:
                print(f"\n{BOLD}{fmt_day(d, today)}{RESET}", file=stream)
            else:
                print(f"\n{fmt_day(d, today)}", file=stream)
        num = ids.get(ev["id"])
        idtxt = paint(f"[{num}]", CYAN, color) if num is not None else ""
        timetxt = paint(f"{fmt_time_range(ev):>13}", YELLOW, color)
        title = ev.get("title") or "(untitled)"
        line = f"  {idtxt:>{14 if color else 6}} {timetxt}  {title}"
        extras = []
        if show_calendar and ev.get("calendar"):
            extras.append(paint(ev["calendar"], MAGENTA, color))
        if ev.get("location"):
            extras.append(paint(f"\U0001f4cd {ev['location']}", DIM, color))
        badges = event_badges(ev)
        if badges:
            extras.append(badges)
        if extras:
            line += "  " + paint("· ", DIM, color).join(e + " " for e in extras).rstrip()
        print(line, file=stream)


def print_events_table(events: list[dict], ids: dict[str, int], stream=None) -> None:
    stream = stream or sys.stdout
    rows = [("ID", "DATE", "TIME", "TITLE", "CALENDAR", "LOCATION")]
    for ev in events:
        start = parse_iso(ev["start"])
        rows.append((
            str(ids.get(ev["id"], "")),
            start.strftime("%Y-%m-%d"),
            "all-day" if ev.get("allDay") else fmt_time_range(ev),
            (ev.get("title") or "(untitled)")[:48],
            ev.get("calendar", "")[:20],
            (ev.get("location") or "")[:28],
        ))
    print_table(rows, stream=stream)


_ANSI_RE = re.compile(r"\033\[[0-9;]*m")


def _visible_len(text: str) -> int:
    return len(_ANSI_RE.sub("", text))


def print_table(rows: list[tuple], stream=None) -> None:
    stream = stream or sys.stdout
    if not rows:
        return
    widths = [max(_visible_len(str(r[i])) for r in rows) for i in range(len(rows[0]))]
    color = use_color(stream)
    for i, row in enumerate(rows):
        cells = [str(c) + " " * (w - _visible_len(str(c))) for c, w in zip(row, widths)]
        line = "  ".join(cells).rstrip()
        if i == 0 and color:
            line = f"{BOLD}{line}{RESET}"
        print(line, file=stream)


def events_json(events: list[dict], ids: dict[str, int]) -> str:
    out = []
    for ev in events:
        item = dict(ev)
        item["identifier"] = ev["id"]
        item["id"] = ids.get(ev["id"])
        out.append(item)
    return json.dumps(out, indent=2, ensure_ascii=False)


def print_event_detail(ev: dict, num: int | None, stream=None) -> None:
    stream = stream or sys.stdout
    color = use_color(stream)
    title = ev.get("title") or "(untitled)"
    header = f"{title}"
    if num is not None:
        header += f"  {paint(f'[{num}]', CYAN, color)}"
    print(paint(header, BOLD, color), file=stream)

    start = parse_iso(ev["start"])
    end = parse_iso(ev["end"])
    if ev.get("allDay"):
        if (end - start) <= timedelta(days=1):
            when = f"{fmt_day(start.date())} (all-day)"
        else:
            when = f"{fmt_day(start.date())} → {fmt_day((end - timedelta(seconds=1)).date())} (all-day)"
    else:
        when = f"{fmt_day(start.date())} {fmt_time_range(ev)}"
    fields = [("When", when), ("Calendar", ev.get("calendar"))]
    if ev.get("location"):
        fields.append(("Location", ev["location"]))
    if ev.get("url"):
        fields.append(("URL", ev["url"]))
    if ev.get("recurrence"):
        fields.append(("Repeats", ev["recurrence"]))
    if ev.get("alarms"):
        fields.append(("Alerts", ", ".join(_fmt_alarm(m) for m in ev["alarms"])))
    if ev.get("organizer"):
        fields.append(("Organizer", ev["organizer"]))
    for a in ev.get("attendees") or []:
        status = a.get("status", "")
        mark = {"accepted": "✓", "declined": "✗", "tentative": "?"}.get(status, "·")
        fields.append(("Attendee", f"{mark} {a.get('name', '?')}"))
    if ev.get("status") and ev["status"] not in ("none", "confirmed"):
        fields.append(("Status", ev["status"]))
    if ev.get("notes"):
        fields.append(("Notes", ev["notes"]))
    fields.append(("Identifier", ev["id"]))

    label_w = max(len(k) for k, v in fields if v)
    for k, v in fields:
        if not v:
            continue
        label = paint(f"{k:>{label_w}}", DIM, color)
        first, *rest = str(v).splitlines() or [""]
        print(f"  {label}  {first}", file=stream)
        for extra in rest:
            print(f"  {' ' * label_w}  {extra}", file=stream)


def _fmt_alarm(minutes_before) -> str:
    m = int(minutes_before)
    if m == 0:
        return "at time of event"
    if m % 1440 == 0:
        return f"{m // 1440}d before"
    if m % 60 == 0:
        return f"{m // 60}h before"
    return f"{m}m before"


def print_calendars(cals: list[dict], stream=None) -> None:
    stream = stream or sys.stdout
    color = use_color(stream)
    rows = [("", "TITLE", "SOURCE", "WRITABLE")]
    for c in cals:
        dot = paint("●", _hex_to_ansi(c.get("color")), color) if color else "*"
        rows.append((
            dot + (" (default)" if c.get("isDefault") else ""),
            c["title"],
            c.get("source", ""),
            "yes" if c.get("editable") else "read-only",
        ))
    print_table(rows, stream=stream)


def _hex_to_ansi(hex_color) -> str:
    """Map a #RRGGBB calendar color to a truecolor ANSI code."""
    if not hex_color or not hex_color.startswith("#") or len(hex_color) != 7:
        return CYAN
    try:
        r, g, b = (int(hex_color[i:i + 2], 16) for i in (1, 3, 5))
    except ValueError:
        return CYAN
    return f"\033[38;2;{r};{g};{b}m"
