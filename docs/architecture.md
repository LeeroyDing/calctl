# calctl architecture

calctl copies remctl's layered design, adapted from Reminders to
Calendar:

```
┌───────────────────────────────┐
│ calctl (Python)               │  argument parsing, date NLP, output,
│  calctl_dates / _ics / …      │  ICS import/export, numeric-ID map
└──────────────┬────────────────┘
               │ JSON over stdin/stdout, one action per process
┌──────────────▼────────────────┐
│ calctl-bridge (Swift)         │  EventKit: queries, writes, access
└──────────────┬────────────────┘
               │ public EventKit APIs
┌──────────────▼────────────────┐
│ macOS Calendar store          │  iCloud / Exchange / CalDAV / local
└───────────────────────────────┘
```

Unlike remctl, calctl has **no direct SQLite read path and no private
API layer**: EventKit's `predicateForEvents` is fast enough for
calendar-sized queries, and everything calctl does is possible with
public APIs. That keeps the tool resilient across macOS releases.

## Bridge protocol

The CLI runs `calctl-bridge <action>` with a JSON payload on stdin and
reads a single JSON object from stdout:

```json
{"ok": true,  "data": ...}
{"ok": false, "error": "human-readable message"}
```

### Dates on the wire

- CLI → bridge: naive local wall-clock, `"2026-07-10T14:00:00"`.
  The bridge interprets it in the machine's current timezone.
- Bridge → CLI: ISO 8601 with the local UTC offset,
  `"2026-07-10T14:00:00+02:00"`.

### Actions

| Action | Payload | Returns |
| --- | --- | --- |
| `status` | `{}` | `{authorization, macos, bridge}` |
| `request-access` | `{}` | `{granted, authorization}` — triggers the macOS prompt |
| `calendars` | `{}` | array of `{id, title, source, editable, isDefault, color}` |
| `events` | `{start, end, calendars?: [title]}` | array of serialized events |
| `get` | `{id}` | one serialized event |
| `create` | `{title, start, end, allDay, calendar?, location?, notes?, url?, alarms?: [minutes], recurrence?}` | the created event |
| `update` | `{id, span, fields: {...}}` | the updated event |
| `delete` | `{id, span}` | `{deleted: true}` |
| `calendar-create` | `{title, source?, color?}` | the calendar |
| `calendar-rename` | `{title, newTitle}` | the calendar |
| `calendar-delete` | `{title}` | `{deleted: true}` |

- `span` is `"this"` or `"future"` and maps to `EKSpan`.
- In `update.fields`, a JSON `null` clears a field; an absent key leaves
  it untouched.
- `recurrence` is `{freq: daily|weekly|monthly|yearly, interval, count?,
  until?}` and maps to `EKRecurrenceRule`.
- Event `id` is EventKit's `eventIdentifier`; for an occurrence of a
  recurring event it identifies that occurrence.

### Serialized event

```json
{
  "id": "5F2C…:ABC",           "title": "Design review",
  "calendar": "Work",          "calendarId": "…",
  "start": "2026-07-10T14:00:00+02:00",
  "end": "2026-07-10T15:00:00+02:00",
  "allDay": false,             "hasRecurrence": true,
  "recurrence": "every week until 2026-12-01",
  "location": "Room 4",        "notes": "…", "url": "…",
  "status": "confirmed",       "availability": "busy",
  "organizer": "Sam",          "attendees": [{"name": "…", "status": "accepted"}],
  "alarms": [15]
}
```

## Numeric IDs

EventKit identifiers are long opaque strings, so every listing assigns
small integers (stored in `~/.config/calctl/idmap.json`) that stay
stable across runs — `calctl today` then `calctl show 3`, exactly like
remctl. The map self-prunes past 5000 entries. `--json` output carries
both: `id` (numeric) and `identifier` (EventKit).

## Permissions

First write/read triggers the standard macOS calendar consent dialog
(`requestFullAccessToEvents` on macOS 14+, `requestAccess(to:)` before).
`calctl onboard` does this deliberately up front; `calctl doctor`
reports the current authorization state. There is no Full Disk Access
requirement because there is no direct database read path.

## Testing

Everything above the bridge is portable Python and covered by
`tests/` — `test_cli.py` substitutes a fake bridge executable that
replays canned JSON fixtures, so the whole CLI is exercised on any OS.
The Swift bridge itself only compiles on macOS.
