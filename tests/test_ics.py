import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import calctl_ics as ics

SAMPLE = "\r\n".join([
    "BEGIN:VCALENDAR",
    "VERSION:2.0",
    "PRODID:-//Test//Test//EN",
    "BEGIN:VEVENT",
    "UID:abc-123",
    "DTSTAMP:20260701T120000Z",
    "DTSTART:20260710T120000Z",
    "DTEND:20260710T130000Z",
    "SUMMARY:Lunch with Sam\\, maybe",
    "LOCATION:Café Central",
    "DESCRIPTION:Bring the\\nreport",
    "END:VEVENT",
    "BEGIN:VEVENT",
    "UID:def-456",
    "DTSTART;VALUE=DATE:20260712",
    "DTEND;VALUE=DATE:20260713",
    "SUMMARY:Conference day",
    "RRULE:FREQ=WEEKLY;INTERVAL=2;COUNT=5",
    "END:VEVENT",
    "END:VCALENDAR",
]) + "\r\n"


class ImportTests(unittest.TestCase):
    def test_parse_basic(self):
        events, warnings = ics.parse_ics(SAMPLE)
        self.assertEqual(warnings, [])
        self.assertEqual(len(events), 2)

        lunch = events[0]
        self.assertEqual(lunch["title"], "Lunch with Sam, maybe")
        self.assertEqual(lunch["location"], "Café Central")
        self.assertEqual(lunch["notes"], "Bring the\nreport")
        self.assertFalse(lunch["allDay"])
        # UTC times get converted to local wall clock; just check shape
        self.assertRegex(lunch["start"], r"^2026-07-\d{2}T\d{2}:\d{2}:\d{2}$")

        conf = events[1]
        self.assertTrue(conf["allDay"])
        self.assertEqual(conf["start"], "2026-07-12T00:00:00")
        self.assertEqual(conf["end"], "2026-07-13T00:00:00")
        self.assertEqual(conf["recurrence"], {"freq": "weekly", "interval": 2, "count": 5})

    def test_folded_lines(self):
        text = SAMPLE.replace(
            "SUMMARY:Lunch with Sam\\, maybe",
            "SUMMARY:Lunch with\r\n  Sam\\, maybe",
        )
        events, _ = ics.parse_ics(text)
        self.assertEqual(events[0]["title"], "Lunch with Sam, maybe")

    def test_duration_instead_of_dtend(self):
        text = SAMPLE.replace("DTEND:20260710T130000Z", "DURATION:PT90M")
        events, _ = ics.parse_ics(text)
        from datetime import datetime
        start = datetime.fromisoformat(events[0]["start"])
        end = datetime.fromisoformat(events[0]["end"])
        self.assertEqual((end - start).total_seconds(), 90 * 60)

    def test_event_without_dtstart_is_skipped(self):
        text = "\r\n".join([
            "BEGIN:VCALENDAR",
            "BEGIN:VEVENT",
            "SUMMARY:Broken",
            "END:VEVENT",
            "END:VCALENDAR",
        ])
        events, warnings = ics.parse_ics(text)
        self.assertEqual(events, [])
        self.assertEqual(len(warnings), 1)

    def test_unsupported_rrule_warns(self):
        text = SAMPLE.replace(
            "RRULE:FREQ=WEEKLY;INTERVAL=2;COUNT=5",
            "RRULE:FREQ=HOURLY;COUNT=5",
        )
        events, warnings = ics.parse_ics(text)
        self.assertEqual(len(events), 2)
        self.assertNotIn("recurrence", events[1])
        self.assertTrue(any("RRULE" in w for w in warnings))


class ExportTests(unittest.TestCase):
    EVENTS = [
        {
            "id": "abc-123",
            "title": "Lunch, with; specials",
            "start": "2026-07-10T12:00:00+00:00",
            "end": "2026-07-10T13:00:00+00:00",
            "allDay": False,
            "location": "Café",
            "notes": "line1\nline2",
        },
        {
            "id": "def-456",
            "title": "Holiday",
            "start": "2026-07-12T00:00:00+02:00",
            "end": "2026-07-13T00:00:00+02:00",
            "allDay": True,
        },
    ]

    def test_export_shape(self):
        text = ics.events_to_ics(self.EVENTS)
        self.assertTrue(text.startswith("BEGIN:VCALENDAR\r\n"))
        self.assertTrue(text.endswith("END:VCALENDAR\r\n"))
        self.assertEqual(text.count("BEGIN:VEVENT"), 2)
        self.assertIn("SUMMARY:Lunch\\, with\\; specials", text)
        self.assertIn("DESCRIPTION:line1\\nline2", text)
        self.assertIn("DTSTART:20260710T120000Z", text)
        self.assertIn("DTSTART;VALUE=DATE:20260712", text)
        self.assertIn("DTEND;VALUE=DATE:20260713", text)

    def test_lines_folded_to_75_octets(self):
        long_ev = [{
            "id": "x",
            "title": "A" * 300,
            "start": "2026-07-10T12:00:00+00:00",
            "end": "2026-07-10T13:00:00+00:00",
            "allDay": False,
        }]
        text = ics.events_to_ics(long_ev)
        for line in text.split("\r\n"):
            self.assertLessEqual(len(line.encode("utf-8")), 75, repr(line))

    def test_roundtrip(self):
        text = ics.events_to_ics(self.EVENTS)
        events, warnings = ics.parse_ics(text)
        self.assertEqual(warnings, [])
        self.assertEqual(len(events), 2)
        self.assertEqual(events[0]["title"], "Lunch, with; specials")
        self.assertTrue(events[1]["allDay"])


if __name__ == "__main__":
    unittest.main()
