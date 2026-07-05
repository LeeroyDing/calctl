# calctl command reference

Global: `calctl --version`, `calctl <command> --help`.

Listing commands share these flags:

- `-c, --calendar NAME` — restrict to a calendar (repeatable, case-insensitive)
- `--json` — machine-readable output (numeric `id` + raw `identifier`)
- `--format table` — aligned columns instead of the grouped view

Date expressions (`WHEN`) accept: `today`, `tomorrow`, `yesterday`,
weekday names (`fri`, `monday` = the upcoming one, `next monday` = the
one after), `jul 10`, `10 jul 2026`, `2026-07-10`, times (`3pm`,
`15:00`, `noon`, `midnight`), combinations (`tomorrow 3pm`,
`mon at 09:00`, `2026-07-10 14:00`), and relative forms (`in 2 hours`,
`in 30 min`, `+3d`, `in 1 week`). Durations: `45`, `90m`, `1h30m`, `2h`, `1d`.

## Viewing

### `calctl today` / `calctl tomorrow`
Events for that day, all-day events first.

### `calctl upcoming [--days N]`
From now through the next N days (default 7).

### `calctl week [--next]` / `calctl month [--next]`
Current (or next) week/month. Week start follows the `week_start`
config key.

### `calctl agenda <from> [to]`
Arbitrary inclusive range of days: `calctl agenda monday friday`,
`calctl agenda "jul 10"`.

### `calctl next [N]`
The next N timed events (default 1), looking up to 90 days ahead.

### `calctl now`
Timed events happening at this moment.

### `calctl free [day] [--from TIME] [--to TIME] [--min MINUTES]`
Gaps between busy events within a working window (default 9:00–18:00).
Events marked *free* (availability) and all-day events don't block.

### `calctl search <query> [--days N] [--past N]`
Case-insensitive substring match on title, location, and notes, from N
days back (default 30) to N days ahead (default 90).

### `calctl show <id>`
Full detail view: time, calendar, location, URL, recurrence, alerts,
organizer, attendees with RSVP status, notes, raw identifier.

### `calctl calendars`
Every calendar with its account, color, writability, and which one is
the system default.

## Creating and editing

### `calctl add TITLE -s WHEN [...]`

| Flag | Meaning |
| --- | --- |
| `-s, --start WHEN` | required; no time of day ⇒ all-day event |
| `-e, --end WHEN` / `-d, --duration DUR` | otherwise `default_duration_minutes` applies |
| `--all-day`, `--days N` | force all-day / multi-day |
| `-c, --calendar NAME` | otherwise `default_calendar`, otherwise the system default |
| `--location`, `--notes`, `--url` | metadata |
| `--alarm LEAD` | repeatable; `15m`, `1h`, `1d`, `0` = at event time |
| `--repeat FREQ` | `daily`, `weekly`, `biweekly`, `monthly`, `yearly` |
| `--every N` | interval, e.g. `--repeat weekly --every 3` |
| `--until WHEN` / `--count N` | end of the recurrence |

Examples:

```sh
calctl add "Standup" -s "mon 9:30" -d 15m --repeat daily --count 5
calctl add "Vacation" -s "jul 20" --days 14 -c Home
calctl add "1:1 Sam" -s "in 2 hours" --alarm 10m --url https://meet.example/sam
```

### `calctl edit <id> [...]`
Same field flags as `add`, plus `--clear-location`, `--clear-notes`,
`--clear-url`, `--no-alarms`, and `-c` to move the event to another
calendar. Changing `-s` without `-e`/`-d` keeps the event's length.
For recurring events, `--future` applies the change to this and all
future occurrences (default: only this one).

### `calctl move <id> <when> [--future]`
Reschedule keeping duration. A day without a time (`calctl move 3
friday`) keeps the original clock time.

### `calctl delete <id> [--future] [-y]`
Asks for confirmation on a TTY; requires `-y/--yes` when scripted.

## Calendars

- `calctl calendar-create TITLE [--color '#RRGGBB'] [--source NAME]` —
  the source defaults to the account of your default calendar.
- `calctl calendar-rename TITLE NEW_TITLE`
- `calctl calendar-delete TITLE [-y]` — deletes its events too.

## Import / export

- `calctl export [-s WHEN] [-e WHEN] [--days N] [-c NAME] [-o FILE]` —
  RFC 5545 ICS on stdout (or `-o file.ics`); defaults to the next 30
  days.
- `calctl import FILE [-c NAME] [--dry-run]` — imports VEVENTs
  (SUMMARY, DTSTART, DTEND/DURATION, LOCATION, DESCRIPTION, URL, basic
  RRULE). `-` reads stdin.

## Setup & diagnostics

- `calctl onboard` — request Calendar access, choose the default
  calendar for new events.
- `calctl doctor` — verifies Python, the compiled bridge, EventKit
  reachability, and the authorization state; exits non-zero on problems.
- `calctl config` — print config; `calctl config KEY` / `calctl config
  KEY VALUE` to read/set one key (`null` clears).
- `calctl open <id>` — reveal an event in Calendar.app.

## Exit codes

`0` success · `1` runtime error (bridge, unknown event, refusal) ·
`2` unparsable date/duration · `130` interrupted.
