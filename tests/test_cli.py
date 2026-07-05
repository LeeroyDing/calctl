"""CLI tests that run without macOS by faking the bridge binary.

A tiny Python script stands in for calctl-bridge: it answers each action
from a canned JSON fixture, so we can exercise argument parsing, ID
mapping, and output formatting end to end.
"""

import json
import os
import subprocess
import sys
import tempfile
import unittest
from datetime import datetime, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CALCTL = ROOT / "calctl"

FAKE_BRIDGE = """#!/usr/bin/env python3
import json, sys
action = sys.argv[1]
payload = json.load(sys.stdin) if not sys.stdin.isatty() else {}
fixtures = json.load(open(__file__ + ".fixtures"))
data = fixtures.get(action)
if data is None:
    print(json.dumps({"ok": False, "error": "unexpected action " + action}))
    sys.exit(1)
open(__file__ + ".last", "w").write(json.dumps({"action": action, "payload": payload}))
print(json.dumps({"ok": True, "data": data}))
"""


def make_event(ident, title, start, end, **kw):
    ev = {
        "id": ident,
        "title": title,
        "calendar": kw.pop("calendar", "Work"),
        "calendarId": "CAL-1",
        "start": start,
        "end": end,
        "allDay": kw.pop("allDay", False),
        "hasRecurrence": False,
        "status": "confirmed",
        "availability": "busy",
    }
    ev.update(kw)
    return ev


class CLITestCase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        tmp = Path(self.tmp.name)
        self.bridge = tmp / "fake-bridge"
        self.bridge.write_text(FAKE_BRIDGE)
        self.bridge.chmod(0o755)
        self.config_dir = tmp / "config"
        self.env = dict(
            os.environ,
            CALCTL_BRIDGE=str(self.bridge),
            CALCTL_CONFIG_DIR=str(self.config_dir),
            NO_COLOR="1",
        )

    def tearDown(self):
        self.tmp.cleanup()

    def set_fixtures(self, fixtures):
        (Path(str(self.bridge) + ".fixtures")).write_text(json.dumps(fixtures))

    def last_call(self):
        return json.loads(Path(str(self.bridge) + ".last").read_text())

    def run_calctl(self, *args, expect=0, stdin=""):
        proc = subprocess.run(
            [sys.executable, str(CALCTL), *args],
            capture_output=True, text=True, env=self.env, input=stdin,
        )
        self.assertEqual(
            proc.returncode, expect,
            f"calctl {' '.join(args)}\nstdout: {proc.stdout}\nstderr: {proc.stderr}",
        )
        return proc

    def today_events(self):
        d = datetime.now().strftime("%Y-%m-%d")
        return [
            make_event("EK-AAA", "Standup", f"{d}T09:30:00+00:00", f"{d}T09:45:00+00:00"),
            make_event("EK-BBB", "Design review", f"{d}T14:00:00+00:00", f"{d}T15:00:00+00:00",
                       location="Room 4"),
        ]

    def test_today_human(self):
        self.set_fixtures({"events": self.today_events()})
        out = self.run_calctl("today").stdout
        self.assertIn("Standup", out)
        self.assertIn("Design review", out)
        self.assertIn("[1]", out)
        self.assertIn("[2]", out)
        self.assertIn("Room 4", out)
        call = self.last_call()
        self.assertEqual(call["action"], "events")
        self.assertIn("start", call["payload"])

    def test_today_json_ids_stable(self):
        self.set_fixtures({"events": self.today_events()})
        first = json.loads(self.run_calctl("today", "--json").stdout)
        second = json.loads(self.run_calctl("today", "--json").stdout)
        self.assertEqual([e["id"] for e in first], [1, 2])
        self.assertEqual(first[0]["identifier"], "EK-AAA")
        self.assertEqual([e["id"] for e in second], [1, 2])  # stable across runs

    def test_today_table(self):
        self.set_fixtures({"events": self.today_events()})
        out = self.run_calctl("today", "--format", "table").stdout
        self.assertIn("TITLE", out)
        self.assertIn("Standup", out)

    def test_empty_day(self):
        self.set_fixtures({"events": []})
        out = self.run_calctl("today").stdout
        self.assertIn("No events", out)

    def test_calendar_filter_passed_to_bridge(self):
        self.set_fixtures({"events": []})
        self.run_calctl("today", "-c", "Work", "-c", "Home")
        self.assertEqual(self.last_call()["payload"]["calendars"], ["Work", "Home"])

    def test_show_by_numeric_id(self):
        events = self.today_events()
        self.set_fixtures({"events": events, "get": events[1]})
        self.run_calctl("today")  # allocate ids 1 and 2
        out = self.run_calctl("show", "2").stdout
        self.assertIn("Design review", out)
        self.assertEqual(self.last_call()["payload"]["id"], "EK-BBB")

    def test_show_unknown_numeric_id(self):
        self.set_fixtures({"get": None})
        proc = self.run_calctl("show", "999", expect=1)
        self.assertIn("unknown event id", proc.stderr)

    def test_add_passes_payload(self):
        created = make_event("EK-NEW", "Lunch", "2026-07-10T12:00:00+00:00",
                             "2026-07-10T13:00:00+00:00")
        self.set_fixtures({"create": created})
        out = self.run_calctl(
            "add", "Lunch", "-s", "2026-07-10 12:00", "-d", "1h",
            "-c", "Work", "--location", "Café", "--alarm", "15m",
        ).stdout
        self.assertIn("Added", out)
        call = self.last_call()
        self.assertEqual(call["action"], "create")
        p = call["payload"]
        self.assertEqual(p["title"], "Lunch")
        self.assertEqual(p["start"], "2026-07-10T12:00:00")
        self.assertEqual(p["end"], "2026-07-10T13:00:00")
        self.assertEqual(p["calendar"], "Work")
        self.assertEqual(p["location"], "Café")
        self.assertEqual(p["alarms"], [15])
        self.assertFalse(p["allDay"])

    def test_add_all_day_when_no_time_given(self):
        created = make_event("EK-NEW", "Trip", "2026-07-10T00:00:00+00:00",
                             "2026-07-11T00:00:00+00:00", allDay=True)
        self.set_fixtures({"create": created})
        self.run_calctl("add", "Trip", "-s", "2026-07-10")
        p = self.last_call()["payload"]
        self.assertTrue(p["allDay"])
        self.assertEqual(p["start"], "2026-07-10T00:00:00")
        self.assertEqual(p["end"], "2026-07-11T00:00:00")

    def test_add_recurrence(self):
        created = make_event("EK-NEW", "Gym", "2026-07-10T18:00:00+00:00",
                             "2026-07-10T19:00:00+00:00")
        self.set_fixtures({"create": created})
        self.run_calctl("add", "Gym", "-s", "2026-07-10 18:00",
                        "--repeat", "biweekly", "--count", "10")
        rec = self.last_call()["payload"]["recurrence"]
        self.assertEqual(rec, {"freq": "weekly", "interval": 2, "count": 10})

    def test_add_bad_date_errors(self):
        self.set_fixtures({})
        proc = self.run_calctl("add", "X", "-s", "banana", expect=2)
        self.assertIn("could not parse", proc.stderr)

    def test_delete_requires_yes_when_not_tty(self):
        events = self.today_events()
        self.set_fixtures({"events": events, "get": events[0], "delete": {"deleted": True}})
        self.run_calctl("today")
        proc = self.run_calctl("delete", "1", expect=1)
        self.assertIn("--yes", proc.stderr)
        out = self.run_calctl("delete", "1", "--yes").stdout
        self.assertIn("Deleted", out)
        self.assertEqual(self.last_call()["payload"]["span"], "this")

    def test_delete_future_span(self):
        events = self.today_events()
        self.set_fixtures({"events": events, "get": events[0], "delete": {"deleted": True}})
        self.run_calctl("today")
        self.run_calctl("delete", "1", "--yes", "--future")
        self.assertEqual(self.last_call()["payload"]["span"], "future")

    def test_edit_clear_location(self):
        events = self.today_events()
        self.set_fixtures({"events": events, "get": events[1], "update": events[1]})
        self.run_calctl("today")
        self.run_calctl("edit", "2", "--clear-location", "--title", "Renamed")
        p = self.last_call()["payload"]
        self.assertIsNone(p["fields"]["location"])
        self.assertEqual(p["fields"]["title"], "Renamed")

    def test_edit_nothing_errors(self):
        self.set_fixtures({})
        proc = self.run_calctl("edit", "EK-AAA", expect=1)
        self.assertIn("nothing to change", proc.stderr)

    def test_move_keeps_duration(self):
        ev = make_event("EK-BBB", "Design review",
                        "2026-07-06T14:00:00+00:00", "2026-07-06T15:30:00+00:00")
        self.set_fixtures({"get": ev, "update": ev})
        self.run_calctl("move", "EK-BBB", "2026-07-08 10:00")
        fields = self.last_call()["payload"]["fields"]
        start = datetime.fromisoformat(fields["start"])
        end = datetime.fromisoformat(fields["end"])
        self.assertEqual(end - start, timedelta(minutes=90))
        self.assertEqual(fields["start"], "2026-07-08T10:00:00")

    def test_calendars(self):
        self.set_fixtures({"calendars": [
            {"id": "CAL-1", "title": "Work", "source": "iCloud",
             "editable": True, "isDefault": True, "color": "#FF0000"},
            {"id": "CAL-2", "title": "Holidays", "source": "Subscribed",
             "editable": False, "isDefault": False, "color": None},
        ]})
        out = self.run_calctl("calendars").stdout
        self.assertIn("Work", out)
        self.assertIn("read-only", out)

    def test_search_filters_locally(self):
        d = datetime.now().strftime("%Y-%m-%d")
        events = [
            make_event("EK-AAA", "Dentist", f"{d}T09:00:00+00:00", f"{d}T10:00:00+00:00"),
            make_event("EK-BBB", "Standup", f"{d}T10:00:00+00:00", f"{d}T10:15:00+00:00"),
        ]
        self.set_fixtures({"events": events})
        data = json.loads(self.run_calctl("search", "dent", "--json").stdout)
        self.assertEqual(len(data), 1)
        self.assertEqual(data[0]["title"], "Dentist")

    def test_export_produces_ics(self):
        self.set_fixtures({"events": self.today_events()})
        out = self.run_calctl("export").stdout
        self.assertIn("BEGIN:VCALENDAR", out)
        self.assertEqual(out.count("BEGIN:VEVENT"), 2)

    def test_import_dry_run(self):
        self.set_fixtures({})
        icspath = Path(self.tmp.name) / "in.ics"
        icspath.write_text(
            "BEGIN:VCALENDAR\r\nBEGIN:VEVENT\r\nUID:u1\r\n"
            "DTSTART:20260710T120000Z\r\nDTEND:20260710T130000Z\r\n"
            "SUMMARY:Imported\r\nEND:VEVENT\r\nEND:VCALENDAR\r\n"
        )
        out = self.run_calctl("import", str(icspath), "--dry-run").stdout
        self.assertIn("would import: Imported", out)

    def test_import_creates_events(self):
        created = make_event("EK-NEW", "Imported", "2026-07-10T12:00:00+00:00",
                             "2026-07-10T13:00:00+00:00")
        self.set_fixtures({"create": created})
        icspath = Path(self.tmp.name) / "in.ics"
        icspath.write_text(
            "BEGIN:VCALENDAR\r\nBEGIN:VEVENT\r\nUID:u1\r\n"
            "DTSTART:20260710T120000Z\r\nDTEND:20260710T130000Z\r\n"
            "SUMMARY:Imported\r\nEND:VEVENT\r\nEND:VCALENDAR\r\n"
        )
        out = self.run_calctl("import", str(icspath), "-c", "Work").stdout
        self.assertIn("Imported 1 event", out)
        self.assertEqual(self.last_call()["payload"]["calendar"], "Work")

    def test_config_set_get(self):
        self.set_fixtures({})
        self.run_calctl("config", "default_calendar", "Home")
        out = self.run_calctl("config", "default_calendar").stdout.strip()
        self.assertEqual(out, '"Home"')
        proc = self.run_calctl("config", "bogus_key", expect=1)
        self.assertIn("unknown config key", proc.stderr)

    def test_missing_bridge_message(self):
        env = dict(self.env)
        env["CALCTL_BRIDGE"] = "/nonexistent/bridge"
        proc = subprocess.run(
            [sys.executable, str(CALCTL), "today"],
            capture_output=True, text=True, env=env,
        )
        self.assertEqual(proc.returncode, 1)
        self.assertIn("install.sh", proc.stderr)

    def test_bridge_error_surfaces(self):
        bad = Path(self.tmp.name) / "bad-bridge"
        bad.write_text("#!/bin/sh\necho '{\"ok\": false, \"error\": \"access denied\"}'\n")
        bad.chmod(0o755)
        env = dict(self.env, CALCTL_BRIDGE=str(bad))
        proc = subprocess.run(
            [sys.executable, str(CALCTL), "today"],
            capture_output=True, text=True, env=env,
        )
        self.assertEqual(proc.returncode, 1)
        self.assertIn("access denied", proc.stderr)

    def test_help_lists_commands(self):
        proc = self.run_calctl("--help")
        for name in ("today", "upcoming", "add", "edit", "delete", "doctor", "onboard"):
            self.assertIn(name, proc.stdout)


if __name__ == "__main__":
    unittest.main()
