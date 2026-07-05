import sys
import unittest
from datetime import datetime, date, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from calctl_dates import (
    DateParseError, day_range, month_range, parse_alarm, parse_duration,
    parse_when, week_range,
)

# A fixed reference point: Sunday 2026-07-05, 10:30.
BASE = datetime(2026, 7, 5, 10, 30)


class ParseWhenTests(unittest.TestCase):
    def when(self, text):
        return parse_when(text, base=BASE)

    def test_today_tomorrow_yesterday(self):
        self.assertEqual(self.when("today"), (datetime(2026, 7, 5), False))
        self.assertEqual(self.when("tomorrow"), (datetime(2026, 7, 6), False))
        self.assertEqual(self.when("yesterday"), (datetime(2026, 7, 4), False))

    def test_now(self):
        self.assertEqual(self.when("now"), (BASE, True))

    def test_weekday(self):
        # BASE is a Sunday; "monday" is the very next day.
        self.assertEqual(self.when("monday"), (datetime(2026, 7, 6), False))
        self.assertEqual(self.when("fri"), (datetime(2026, 7, 10), False))
        # bare weekday never means today
        self.assertEqual(self.when("sunday"), (datetime(2026, 7, 12), False))

    def test_next_weekday(self):
        self.assertEqual(self.when("next monday"), (datetime(2026, 7, 13), False))
        self.assertEqual(self.when("next sunday"), (datetime(2026, 7, 19), False))

    def test_iso_date(self):
        self.assertEqual(self.when("2026-12-24"), (datetime(2026, 12, 24), False))

    def test_iso_datetime(self):
        self.assertEqual(self.when("2026-07-10T14:00"), (datetime(2026, 7, 10, 14, 0), True))
        self.assertEqual(self.when("2026-07-10 14:00:30"), (datetime(2026, 7, 10, 14, 0), True))

    def test_month_day(self):
        self.assertEqual(self.when("jul 10"), (datetime(2026, 7, 10), False))
        self.assertEqual(self.when("10 jul"), (datetime(2026, 7, 10), False))
        self.assertEqual(self.when("july 10 2027"), (datetime(2027, 7, 10), False))

    def test_month_day_past_rolls_to_next_year(self):
        self.assertEqual(self.when("jan 5"), (datetime(2027, 1, 5), False))

    def test_day_with_time(self):
        self.assertEqual(self.when("tomorrow 3pm"), (datetime(2026, 7, 6, 15, 0), True))
        self.assertEqual(self.when("tomorrow at 3pm"), (datetime(2026, 7, 6, 15, 0), True))
        self.assertEqual(self.when("mon 09:00"), (datetime(2026, 7, 6, 9, 0), True))
        self.assertEqual(self.when("jul 10 14:30"), (datetime(2026, 7, 10, 14, 30), True))
        self.assertEqual(self.when("today noon"), (datetime(2026, 7, 5, 12, 0), True))

    def test_bare_time(self):
        self.assertEqual(self.when("3pm"), (datetime(2026, 7, 5, 15, 0), True))
        self.assertEqual(self.when("15:00"), (datetime(2026, 7, 5, 15, 0), True))
        # a time already past today rolls to tomorrow
        self.assertEqual(self.when("9am"), (datetime(2026, 7, 6, 9, 0), True))
        self.assertEqual(self.when("12:30am"), (datetime(2026, 7, 6, 0, 30), True))

    def test_noon_midnight(self):
        self.assertEqual(self.when("noon"), (datetime(2026, 7, 5, 12, 0), True))
        self.assertEqual(self.when("midnight"), (datetime(2026, 7, 6, 0, 0), True))

    def test_relative(self):
        self.assertEqual(self.when("in 2 hours"), (datetime(2026, 7, 5, 12, 30), True))
        self.assertEqual(self.when("in 30 min"), (datetime(2026, 7, 5, 11, 0), True))
        self.assertEqual(self.when("+3d"), (datetime(2026, 7, 8, 10, 30), False))
        self.assertEqual(self.when("in 1 week"), (datetime(2026, 7, 12, 10, 30), False))

    def test_twelve_handling(self):
        self.assertEqual(self.when("tomorrow 12pm"), (datetime(2026, 7, 6, 12, 0), True))
        self.assertEqual(self.when("tomorrow 12am"), (datetime(2026, 7, 6, 0, 0), True))

    def test_errors(self):
        for bad in ("", "banana", "2026-13-40", "jul 45", "25:00"):
            with self.assertRaises(DateParseError, msg=bad):
                self.when(bad)

    def test_bare_small_number_is_not_a_time(self):
        with self.assertRaises(DateParseError):
            self.when("7")


class DurationTests(unittest.TestCase):
    def test_minutes(self):
        self.assertEqual(parse_duration("90m"), timedelta(minutes=90))
        self.assertEqual(parse_duration("45"), timedelta(minutes=45))

    def test_compound(self):
        self.assertEqual(parse_duration("1h30m"), timedelta(hours=1, minutes=30))
        self.assertEqual(parse_duration("2h"), timedelta(hours=2))
        self.assertEqual(parse_duration("1d"), timedelta(days=1))

    def test_errors(self):
        for bad in ("", "abc", "h30", "-1h", "0"):
            with self.assertRaises(DateParseError, msg=bad):
                parse_duration(bad)


class AlarmTests(unittest.TestCase):
    def test_alarms(self):
        self.assertEqual(parse_alarm("15m"), 15)
        self.assertEqual(parse_alarm("1h"), 60)
        self.assertEqual(parse_alarm("1d"), 1440)
        self.assertEqual(parse_alarm("0"), 0)


class RangeTests(unittest.TestCase):
    def test_day_range(self):
        s, e = day_range(date(2026, 7, 5))
        self.assertEqual(s, datetime(2026, 7, 5))
        self.assertEqual(e, datetime(2026, 7, 6))

    def test_week_range_monday(self):
        s, e = week_range(date(2026, 7, 5))  # a Sunday
        self.assertEqual(s, datetime(2026, 6, 29))  # previous Monday
        self.assertEqual(e, datetime(2026, 7, 6))

    def test_week_range_sunday_start(self):
        s, e = week_range(date(2026, 7, 5), week_start="sunday")
        self.assertEqual(s, datetime(2026, 7, 5))
        self.assertEqual(e, datetime(2026, 7, 12))

    def test_month_range(self):
        s, e = month_range(date(2026, 12, 15))
        self.assertEqual(s, datetime(2026, 12, 1))
        self.assertEqual(e, datetime(2027, 1, 1))


if __name__ == "__main__":
    unittest.main()
