# calctl

Control **Apple Calendar** from the command line.

calctl is a companion to [remctl](https://github.com/viticci/remctl) (the
Apple Reminders CLI) and follows the same design: a fast Python CLI in
front of a small compiled Swift bridge that talks to Apple's public
**EventKit** framework. Human-friendly output with colored numeric IDs for
command chaining, `--json` everywhere for scripting, and a
`doctor`/`onboard` flow for painless setup.

```
$ calctl today

Today Jul 5
  [1]       all-day  Sam's birthday        Home
  [2]   09:30–09:45  Standup               Work
  [3]   14:00–15:00  Design review         Work  📍 Room 4 · ↻ ⏰

$ calctl add "Lunch with Sam" -s "tomorrow 12pm" -d 1h --location "Café Central" --alarm 15m
Added [4] Lunch with Sam — Tomorrow Jul 6 12:00–13:00 (Work)

$ calctl move 4 "friday 12:30"
$ calctl delete 4
```

## Requirements

- macOS 13 or later (macOS 14+ recommended)
- Xcode command line tools (`xcode-select --install`) — used once, to
  compile the EventKit bridge
- Python 3.9+ (ships with macOS)

## Install

Pick whichever you prefer — all three end at the same place. Then run
`calctl onboard` to grant Calendar access and choose a default calendar.

### Homebrew (no clone)

This repo is its own [tap](https://docs.brew.sh/Taps), so there's no
separate `homebrew-calctl` repo to add:

```sh
brew tap leeroyding/calctl https://github.com/LeeroyDing/calctl.git
brew install leeroyding/calctl/calctl   # add --HEAD to track main
calctl onboard
```

Homebrew compiles the EventKit bridge during install, so the Xcode
command line tools are still required (`xcode-select --install`).
`brew upgrade calctl` updates it; `brew uninstall calctl` removes it.

### One-line script (no clone)

```sh
curl -fsSL https://raw.githubusercontent.com/LeeroyDing/calctl/main/bootstrap.sh | bash
calctl onboard
```

`bootstrap.sh` downloads a source tarball (no `git` needed), runs
`install.sh --bootstrap`, and cleans up after itself. Set `CALCTL_REF`
to install a specific tag/branch, or `PREFIX` to change the install
location.

### From a clone

```sh
git clone https://github.com/LeeroyDing/calctl.git
cd calctl
./install.sh --bootstrap
calctl onboard
```

`install.sh --bootstrap` copies the CLI to `~/.local/bin/calctl`, compiles
`calctl-bridge` (EventKit) to `~/.local/libexec/calctl/`, creates
`~/.config/calctl/`, and installs bash/zsh completions.

---

`calctl onboard` triggers the macOS Calendar-access prompt and lets you
pick a default calendar for new events. If anything misbehaves, run
`calctl doctor`.

## Commands

### Viewing

| Command | What it does |
| --- | --- |
| `calctl today` / `tomorrow` | events for the day |
| `calctl upcoming [--days N]` | next N days (default 7) |
| `calctl week [--next]` / `month [--next]` | this (or next) week / month |
| `calctl agenda <from> [to]` | any date range: `calctl agenda monday friday` |
| `calctl next [N]` | the next timed event(s) |
| `calctl now` | what's happening right now |
| `calctl free [day] [--from 9am --to 6pm] [--min 30]` | free slots in a day |
| `calctl search <query> [--days N] [--past N]` | search titles, locations, notes |
| `calctl show <id>` | full details of one event |
| `calctl calendars` | all calendars, sources, colors, default |

All listing commands accept `-c/--calendar NAME` (repeatable), `--json`,
and `--format table`.

### Creating and editing

```sh
calctl add "Title" -s WHEN [options]
```

- `-s/--start` — `"tomorrow 3pm"`, `"mon 09:00"`, `"jul 10 14:00"`,
  `"2026-07-10 14:00"`, `"in 2 hours"`, `"+3d"`. A start without a time
  (`-s "jul 10"`) creates an **all-day** event.
- `-e/--end` or `-d/--duration` (`90m`, `1h30m`); defaults to
  `default_duration_minutes` from config (60).
- `--all-day` / `--days N` — multi-day all-day events.
- `-c/--calendar`, `--location`, `--notes`, `--url`.
- `--alarm 15m` (repeatable; `0` = at time of event).
- `--repeat daily|weekly|biweekly|monthly|yearly` with `--every N`,
  `--until WHEN`, or `--count N`.

| Command | What it does |
| --- | --- |
| `calctl edit <id> [flags]` | change any field; `--clear-location`, `--no-alarms`, `--future` for recurring events |
| `calctl move <id> <when>` | reschedule, keeping the event's length |
| `calctl delete <id> [--future] [-y]` | delete (asks for confirmation) |

Numeric IDs come from any listing command and stay stable between runs
(they're a local mapping to EventKit identifiers, like remctl's).

### Calendar management

```sh
calctl calendar-create "Side projects" --color '#34C759' --source iCloud
calctl calendar-rename "Side projects" "Projects"
calctl calendar-delete "Projects"
```

### Import / export / misc

| Command | What it does |
| --- | --- |
| `calctl export [-s WHEN] [-e WHEN] [-o file.ics]` | export a range as ICS |
| `calctl import file.ics [-c NAME] [--dry-run]` | import ICS events |
| `calctl open <id>` | open the event in Calendar.app |
| `calctl config [key [value]]` | show or change settings |
| `calctl doctor` | check install, bridge, permissions |

## Scripting

Every read command takes `--json`; write commands accept it too and print
the resulting event. `identifier` is the raw EventKit ID, `id` the local
numeric one:

```sh
calctl today --json | jq -r '.[] | "\(.id)\t\(.title)"'
calctl add "Focus" -s 2pm -d 2h --json | jq .[0].identifier
```

## Configuration

`~/.config/calctl/config.json` (see `calctl config`):

| Key | Default | Meaning |
| --- | --- | --- |
| `default_calendar` | `null` | calendar for new events when `-c` is omitted |
| `default_duration_minutes` | `60` | event length when only a start is given |
| `default_alarm_minutes` | `null` | auto-add an alert to new timed events |
| `week_start` | `"monday"` | `"monday"` or `"sunday"` |

## Architecture

```
calctl                      Python CLI (argparse, no dependencies)
calctl_dates.py             natural date/time parsing
calctl_serialization.py     human / table / JSON output
calctl_ics.py               ICS import/export
calctl_runtime.py           config, numeric-ID map, bridge invocation
calctl-bridge.swift         EventKit bridge (compiled by install.sh)
```

The CLI never touches Calendar data itself: it sends one JSON action per
invocation to `calctl-bridge` on stdin and reads JSON back. See
[docs/architecture.md](docs/architecture.md) for the protocol, and
[docs/commands.md](docs/commands.md) for the full command reference.

## Development

The Python side is testable anywhere (the tests fake the bridge):

```sh
python3 -m unittest discover -s tests
```

## Privacy

calctl talks only to the local EventKit store via Apple's public APIs.
Nothing leaves your machine; access is governed by the standard macOS
calendar permission (System Settings → Privacy & Security → Calendars).
