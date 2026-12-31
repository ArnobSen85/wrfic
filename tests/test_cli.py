import io
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

from wrfic.cli import main

from helpers import grib_file


def run(*argv):
    out, err = io.StringIO(), io.StringIO()
    with redirect_stdout(out), redirect_stderr(err):
        code = main(list(argv))
    return code, out.getvalue(), err.getvalue()


class TestCli(unittest.TestCase):
    def test_urls_only(self):
        code, out, _ = run("get", "--init", "2024090712", "--hours", "6", "--urls-only")
        self.assertEqual(code, 0)
        lines = out.split()
        self.assertEqual(len(lines), 3)
        self.assertEqual(lines[0], "https://noaa-gfs-bdp-pds.s3.amazonaws.com/gfs.20240907/12/atmos/"
                                   "gfs.t12z.pgrb2.0p25.f000")

    def test_old_date_goes_to_gdex(self):
        code, out, _ = run("get", "--init", "2019-06-01_00:00:00", "--hours", "0", "--urls-only")
        self.assertEqual(code, 0)
        self.assertIn("tds.gdex.ucar.edu/thredds/fileServer/files/d084001/2019/20190601/gfs.0p25.2019060100.f000.grib2",
                      out)

    def test_forced_source_outside_coverage(self):
        code, _, err = run("get", "--init", "2019060100", "--hours", "6", "--source", "aws", "--urls-only")
        self.assertEqual(code, 2)
        self.assertIn("AWS does not have", err)

    def test_user_errors_are_short(self):
        code, _, err = run("get", "--init", "2024090703", "--hours", "6")
        self.assertEqual(code, 2)
        self.assertIn("00, 06, 12 or 18", err)

    def test_missing_init_is_explained(self):
        code, _, err = run("get", "--hours", "6")
        self.assertEqual(code, 2)
        self.assertIn("which GFS run? Add --init", err)

    def test_missing_hours_is_explained(self):
        code, _, err = run("get", "--init", "2026122512", "--urls-only")
        self.assertEqual(code, 2)
        self.assertIn("Add --hours (e.g. --hours 48) or --end (e.g. --end 2026122712)", err)

    def test_fnl_links_prefer_aws(self):
        # NCAR's FNL files are byte-identical to NCEP's GDAS files, so the faster AWS copy comes first
        code, out, _ = run("get", "--dataset", "fnl", "--init", "2024090712", "--hours", "6", "--urls-only")
        self.assertEqual(code, 0)
        self.assertEqual(out.split(), [
            "https://noaa-gfs-bdp-pds.s3.amazonaws.com/gdas.20240907/12/atmos/gdas.t12z.pgrb2.0p25.f000",
            "https://noaa-gfs-bdp-pds.s3.amazonaws.com/gdas.20240907/18/atmos/gdas.t18z.pgrb2.0p25.f000"])

    def test_fnl_links_from_gdex(self):
        code, out, _ = run("get", "--dataset", "fnl", "--init", "2024090712", "--hours", "12",
                           "--source", "gdex", "--urls-only")
        self.assertEqual(code, 0)
        self.assertEqual(out.split(), [
            "https://tds.gdex.ucar.edu/thredds/fileServer/files/d083003/2024/202409/gdas1.fnl0p25.2024090712.f00.grib2",
            "https://tds.gdex.ucar.edu/thredds/fileServer/files/d083003/2024/202409/gdas1.fnl0p25.2024090718.f00.grib2",
            "https://tds.gdex.ucar.edu/thredds/fileServer/files/d083003/2024/202409/gdas1.fnl0p25.2024090800.f00.grib2"])

    def test_fnl_1deg_links_cross_month(self):
        code, out, _ = run("get", "--dataset", "fnl-1deg", "--init", "2024-09-30_18:00:00",
                           "--end", "2024-10-01_00:00:00", "--source", "gdex", "--urls-only")
        self.assertEqual(code, 0)
        self.assertEqual(out.split(), [
            "https://tds.gdex.ucar.edu/thredds/fileServer/files/d083002/grib2/2024/2024.09/fnl_20240930_18_00.grib2",
            "https://tds.gdex.ucar.edu/thredds/fileServer/files/d083002/grib2/2024/2024.10/fnl_20241001_00_00.grib2"])

    def test_fnl_before_2021_comes_from_gdex(self):
        code, out, _ = run("get", "--dataset", "fnl-1deg", "--init", "2019060100", "--hours", "0", "--urls-only")
        self.assertEqual(code, 0)
        self.assertIn("tds.gdex.ucar.edu/thredds/fileServer/files/d083002/grib2/2019/2019.06/fnl_20190601_00_00.grib2", out)

    def test_fnl_old_aws_folders_have_no_atmos(self):
        code, out, _ = run("get", "--dataset", "fnl", "--init", "2021011500", "--hours", "0", "--urls-only")
        self.assertEqual(out.split(), ["https://noaa-gfs-bdp-pds.s3.amazonaws.com/gdas.20210115/00/gdas.t00z.pgrb2.0p25.f000"])

    def test_fnl_rules(self):
        code, _, err = run("get", "--dataset", "fnl", "--init", "2024090712", "--hours", "12", "--step", "3")
        self.assertEqual(code, 2)
        self.assertIn("6-hourly", err)
        code, _, err = run("get", "--dataset", "fnl", "--init", "2014010100", "--hours", "6")
        self.assertEqual(code, 2)
        self.assertIn("starts on 2015-07-08", err)
        code, _, err = run("get", "--dataset", "fnl", "--init", "2019060100", "--hours", "6", "--source", "aws",
                           "--urls-only")
        self.assertEqual(code, 2)
        self.assertIn("AWS does not have FNL 0.25° for 2019060100", err)

    def test_verify_fnl_gap(self):
        with tempfile.TemporaryDirectory() as d:
            for t in ("2024090712", "2024090718", "2024090806"):  # 2024090800 missing
                Path(d, f"gdas1.fnl0p25.{t}.f00.grib2").write_bytes(grib_file(2))
            code, out, _ = run("verify", d, "--offline")
            self.assertEqual(code, 1)
            self.assertIn("Missing in FNL 0.25°: 2024090800", out)

    def test_verify_offline(self):
        with tempfile.TemporaryDirectory() as d:
            good = grib_file(3)
            for h in (0, 3, 9):  # f006 missing
                Path(d, f"gfs.0p25.2024090712.f{h:03d}.grib2").write_bytes(good)
            Path(d, "gfs.0p25.2024090712.f012.grib2").write_bytes(good[:-50])  # cut off
            code, out, _ = run("verify", d, "--offline")
            self.assertEqual(code, 1)
            self.assertIn("BAD  gfs.0p25.2024090712.f012.grib2", out)
            self.assertIn("Missing in GFS run 2024090712: f006", out)
            self.assertIn("3/4 files complete", out)


if __name__ == "__main__":
    unittest.main()
