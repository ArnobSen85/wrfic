import io
import os
import shutil
import subprocess
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest import mock

from wrfic.cli import main
from wrfic.completion import BASH_SCRIPT, LOADER


def run(*argv):
    out = io.StringIO()
    with redirect_stdout(out):
        code = main(list(argv))
    return code, out.getvalue()


class TestCompletion(unittest.TestCase):
    def test_prints_script(self):
        code, out = run("completion")
        self.assertEqual(code, 0)
        self.assertIn("complete -F _wrfic wrfic", out)

    def test_install_and_uninstall(self):
        with tempfile.TemporaryDirectory() as d, mock.patch.dict(os.environ, {"XDG_DATA_HOME": d}):
            target = Path(d, "bash-completion", "completions", "wrfic")
            code, out = run("completion", "--install")
            self.assertEqual(code, 0)
            self.assertEqual(target.read_text(), LOADER)
            code, out = run("completion", "--uninstall")
            self.assertFalse(target.exists())

    @unittest.skipUnless(shutil.which("bash"), "bash not available")
    def test_tab_in_bash(self):
        with tempfile.TemporaryDirectory() as d:
            script = Path(d, "c.bash")
            script.write_text(BASH_SCRIPT + """
COMP_WORDS=(wrfic get --source ""); COMP_CWORD=3; _wrfic; echo "${COMPREPLY[*]}"
COMP_WORDS=(wrfic get --init ""); COMP_CWORD=3; _wrfic; echo "${#COMPREPLY[@]}"
COMP_WORDS=(wrfic get --init 2026122512 --hours 48 --); COMP_CWORD=6; _wrfic; echo "${COMPREPLY[*]}"
COMP_WORDS=(wrfic get --dataset ""); COMP_CWORD=3; _wrfic; echo "${COMPREPLY[*]}"
""")
            out = subprocess.run(["bash", str(script)], capture_output=True, text=True, check=True).stdout.split("\n")
            self.assertEqual(out[0], "auto aws gdex nomads")
            self.assertEqual(out[1], "8")  # the 8 latest GFS runs
            self.assertEqual(out[2], "--dataset --step --out --source --workers --patient --dry-run --urls-only --help")  # used ones hidden
            self.assertEqual(out[3], "gfs fnl fnl-1deg")


if __name__ == "__main__":
    unittest.main()
