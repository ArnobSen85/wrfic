import tempfile
import unittest
from pathlib import Path

from wrfic import grib

from helpers import grib_file


class TestGribCheck(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.path = Path(self.dir.name) / "x.grib2"

    def tearDown(self):
        self.dir.cleanup()

    def check(self, data):
        self.path.write_bytes(data)
        return grib.check(self.path)

    def test_complete(self):
        ok, why = self.check(grib_file(3))
        self.assertTrue(ok)
        self.assertEqual(why, "3 GRIB messages")

    def test_cut_off(self):
        data = grib_file(3)
        self.assertFalse(self.check(data[:-100])[0])
        self.assertFalse(self.check(data[:10])[0])

    def test_error_page(self):
        ok, why = self.check(b"<html>404 Not Found</html>")
        self.assertFalse(ok)
        self.assertIn("not a GRIB file", why)

    def test_junk_at_end(self):
        self.assertFalse(self.check(grib_file(2) + b"garbage")[0])

    def test_empty(self):
        self.assertFalse(self.check(b"")[0])


if __name__ == "__main__":
    unittest.main()
