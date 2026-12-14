import unittest
from datetime import datetime, timezone

from wrfic import UserError
from wrfic.dates import forecast_hours, namelist, parse_time

UTC = timezone.utc
NOW = datetime(2026, 12, 14, tzinfo=UTC)


class TestDates(unittest.TestCase):
    def test_both_formats(self):
        a = parse_time("2024090712")
        self.assertEqual(a, datetime(2024, 9, 7, 12, tzinfo=UTC))
        self.assertEqual(parse_time("2024-09-07_12:00:00"), a)
        self.assertEqual(parse_time("'2024-09-07_12:00:00'"), a)  # pasted with quotes from namelist.wps
        self.assertEqual(parse_time("2024-09-07_12"), a)
        self.assertEqual(namelist(a), "2024-09-07_12:00:00")

    def test_bad_times(self):
        for bad in ("2024-09-07T12", "20240907", "2024-13-01_00:00:00", "2024-09-07_12:30:00"):
            with self.assertRaises(UserError, msg=bad):
                parse_time(bad)

    def test_hours(self):
        init = parse_time("2024090712")
        self.assertEqual(len(forecast_hours(init, 3, hours=66, now=NOW)), 23)
        self.assertEqual(forecast_hours(init, 6, hours=12, now=NOW), [0, 6, 12])
        self.assertEqual(len(forecast_hours(init, 3, end=parse_time("2024091006"), now=NOW)), 23)

    def test_rules(self):
        init = parse_time("2024090712")
        with self.assertRaises(UserError):
            forecast_hours(parse_time("2024090703"), 3, hours=6, now=NOW)   # 03 UTC is not a GFS run
        with self.assertRaises(UserError):
            forecast_hours(init, 6, hours=63, now=NOW)                    # 63 is not a multiple of 6
        with self.assertRaises(UserError):
            forecast_hours(init, 3, hours=243, now=NOW)                   # past f240
        with self.assertRaises(UserError):
            forecast_hours(init, 3, end=parse_time("2024090700"), now=NOW)  # end before init
        with self.assertRaises(UserError):
            forecast_hours(parse_time("2027010100"), 3, hours=6, now=NOW)   # future


if __name__ == "__main__":
    unittest.main()
