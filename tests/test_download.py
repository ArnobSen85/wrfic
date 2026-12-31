import io
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path

import urllib.error

from wrfic.download import Console, Context, Job, busy_wait, download_file
from wrfic.record import Record

from helpers import FakeArchive, grib_file

NAME = "gfs.0p25.2024090712.f000.grib2"


class TestDownload(unittest.TestCase):
    def setUp(self):
        self.archive = FakeArchive()
        self.dir = tempfile.TemporaryDirectory()
        self.out = Path(self.dir.name)
        self.data = grib_file(4, 300_000)
        self.archive.files["/a/file"] = self.data

    def tearDown(self):
        self.archive.close()
        self.dir.cleanup()

    def run_job(self, cands=None):
        cands = cands or [("aws", self.archive.url + "/a/file")]
        ctx = Context(record=Record(self.out), console=Console(1), waits=(0, 0, 0), busy_waits=(0, 0, 0))
        with redirect_stdout(io.StringIO()):
            return download_file(Job(0, NAME, cands), self.out, ctx)

    def test_fresh_download(self):
        r = self.run_job()
        self.assertEqual(r.status, "done")
        self.assertEqual((self.out / NAME).read_bytes(), self.data)
        self.assertFalse((self.out / (NAME + ".part")).exists())
        self.assertEqual(Record(self.out).get(NAME)["size"], len(self.data))

    def test_resume_from_part(self):
        (self.out / (NAME + ".part")).write_bytes(self.data[:500_000])
        r = self.run_job()
        self.assertEqual(r.status, "done")
        self.assertEqual((self.out / NAME).read_bytes(), self.data)
        self.assertIn(("GET", "/a/file", "bytes=500000-"), self.archive.requests)

    def test_dropped_connection_is_resumed(self):
        self.archive.drop_once.add("/a/file")
        r = self.run_job()
        self.assertEqual(r.status, "done")
        self.assertEqual((self.out / NAME).read_bytes(), self.data)
        ranged = [q for q in self.archive.requests if q[2]]
        self.assertTrue(ranged, "the retry should continue with a Range request")

    def test_busy_server_gets_more_tries(self):
        self.archive.busy["/a/file"] = [503, 429, 502]  # three busy answers, then the file
        r = self.run_job()
        self.assertEqual(r.status, "done")
        self.assertEqual((self.out / NAME).read_bytes(), self.data)

    def test_always_busy_is_reported_as_busy(self):
        self.archive.busy["/a/file"] = [503] * 10
        r = self.run_job()
        self.assertEqual(r.status, "failed")
        self.assertEqual(r.busy, {"AWS": {503}})

    def test_patient_mode_keeps_trying(self):
        import wrfic.download as d
        old = d.PATIENT_WAITS
        d.PATIENT_WAITS = (0,)  # no real waiting in the test
        try:
            self.archive.busy["/a/file"] = [503] * 6  # more busy answers than normal mode accepts
            cands = [("aws", self.archive.url + "/a/file")]
            ctx = Context(record=Record(self.out), console=Console(1), waits=(0, 0, 0),
                          busy_waits=(0, 0, 0), patient=True)
            with redirect_stdout(io.StringIO()):
                r = download_file(Job(0, NAME, cands), self.out, ctx)
            self.assertEqual(r.status, "done")
        finally:
            d.PATIENT_WAITS = old

    def _ctx(self, **kw):
        return Context(record=Record(self.out), console=Console(2), waits=(0, 0, 0), busy_waits=(0, 0, 0), **kw)

    def test_busy_archive_slows_down_once_for_everyone(self):
        from wrfic.download import run_parallel
        self.archive.files["/a/file2"] = self.data
        self.archive.busy["/a/file"] = [503]
        self.archive.busy["/a/file2"] = [503]
        ctx = self._ctx(ask=False)
        jobs = [Job(0, NAME, [("gdex", self.archive.url + "/a/file")]),
                Job(3, "gfs.0p25.2024090712.f003.grib2", [("gdex", self.archive.url + "/a/file2")])]
        out = io.StringIO()
        with redirect_stdout(out):
            results = run_parallel(jobs, lambda j: download_file(j, self.out, ctx), 2, ctx.stop)
        self.assertEqual(sorted(r.status for r in results), ["done", "done"])
        self.assertEqual(out.getvalue().count("GDEX is busy: slowing down"), 1)

    def test_very_busy_without_a_terminal_gives_a_tip(self):
        self.archive.busy["/a/file"] = [503] * 10
        ctx = self._ctx(ask=False)
        out = io.StringIO()
        with redirect_stdout(out):
            r = download_file(Job(0, NAME, [("aws", self.archive.url + "/a/file")]), self.out, ctx)
        self.assertEqual(r.status, "failed")
        self.assertIn("Tip: AWS is very busy", out.getvalue())
        self.assertEqual(out.getvalue().count("Tip:"), 1)  # once, not for every try

    def _answer(self, text):
        import os, sys
        r, w = os.pipe()
        os.write(w, text.encode())
        os.close(w)
        old = sys.stdin
        sys.stdin = os.fdopen(r)
        return old

    def test_saying_yes_switches_to_patient_mode(self):
        import sys
        import wrfic.download as d
        old_waits, d.PATIENT_WAITS = d.PATIENT_WAITS, (0,)
        old_stdin = self._answer("y\n")
        try:
            self.archive.busy["/a/file"] = [503] * 6  # more than normal mode accepts
            ctx = self._ctx(ask=True)
            out = io.StringIO()
            with redirect_stdout(out):
                r = download_file(Job(0, NAME, [("aws", self.archive.url + "/a/file")]), self.out, ctx)
            self.assertEqual(r.status, "done")
            self.assertTrue(ctx.patient)
            self.assertIn("Patient mode on", out.getvalue())
        finally:
            sys.stdin = old_stdin
            d.PATIENT_WAITS = old_waits

    def test_no_answer_continues_normally(self):
        import sys
        old_stdin = self._answer("")  # nothing typed
        try:
            self.archive.busy["/a/file"] = [503] * 10
            ctx = self._ctx(ask=True, ask_timeout=1)
            out = io.StringIO()
            with redirect_stdout(out):
                r = download_file(Job(0, NAME, [("aws", self.archive.url + "/a/file")]), self.out, ctx)
            self.assertEqual(r.status, "failed")
            self.assertFalse(ctx.patient)
            self.assertIn("Continuing normally", out.getvalue())
        finally:
            sys.stdin = old_stdin

    def test_busy_wait_rules(self):
        def err(code, retry_after=None):
            headers = {"Retry-After": retry_after} if retry_after else {}
            return urllib.error.HTTPError("u", code, "x", headers, None)
        self.assertEqual(busy_wait(err(503), 1, (30, 60, 120)), 30)
        self.assertEqual(busy_wait(err(503), 2, (30, 60, 120)), 60)
        self.assertEqual(busy_wait(err(429, "45"), 1, (30, 60, 120)), 45)     # the server's own wait
        self.assertEqual(busy_wait(err(429, "9999"), 1, (30, 60, 120)), 300)  # but never more than 5 min
        self.assertIsNone(busy_wait(err(500), 1, (30, 60, 120)))              # not a busy code

    def test_missing_then_next_archive(self):
        r = self.run_job([("aws", self.archive.url + "/nothing"), ("gdex", self.archive.url + "/a/file")])
        self.assertEqual(r.status, "done")
        self.assertEqual(r.source, "GDEX")

    def test_missing_everywhere(self):
        r = self.run_job([("aws", self.archive.url + "/x"), ("gdex", self.archive.url + "/y")])
        self.assertEqual(r.status, "failed")
        self.assertIn("not found on AWS, GDEX", r.reason)
        self.assertFalse((self.out / NAME).exists())

    def test_damaged_on_server_is_rejected(self):
        self.archive.files["/a/file"] = self.data[:-10] + b"XXXXXXXXXX"  # right size, wrong ending
        r = self.run_job()
        self.assertEqual(r.status, "failed")
        self.assertFalse((self.out / NAME).exists())

    def test_existing_complete_file_is_kept(self):
        self.run_job()
        n = len(self.archive.requests)
        r = self.run_job()
        self.assertEqual(r.status, "have")
        self.assertEqual(len(self.archive.requests), n, "nothing should be downloaded again")

    def test_existing_cut_off_file_is_redone(self):
        (self.out / NAME).write_bytes(self.data[:400_000])  # e.g. from the old notebook
        r = self.run_job()
        self.assertEqual(r.status, "done")
        self.assertEqual((self.out / NAME).read_bytes(), self.data)


if __name__ == "__main__":
    unittest.main()
