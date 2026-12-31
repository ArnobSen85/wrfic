"""The `wrfic` command: reads the options and runs `get` or `verify`."""
from __future__ import annotations

import argparse
import sys

from . import UserError, __version__

EXAMPLES = """\
examples:
  wrfic get --init 2024090712 --hours 66
  wrfic get --init 2024090712 --end 2024091006 --step 6
  wrfic get --init "2024-09-07_12:00:00" --end "2024-09-10_06:00:00"
  wrfic get --init 2024090712 --hours 66 --dry-run
  wrfic get --dataset fnl --init 2024090712 --hours 66      # FNL 0.25° analyses
  wrfic verify ./gfs_2024090712
  wrfic completion --install          # Tab completion, once
"""


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="wrfic",
        description="Download GFS and FNL initial and boundary condition data for WRF.",
        epilog=EXAMPLES, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--version", action="version", version=f"wrfic {__version__}")
    sub = p.add_subparsers(dest="command", metavar="COMMAND")

    g = sub.add_parser(
        "get", help="download the GFS files for one run",
        description="Download GFS 0.25° forecast files for one run, or FNL analyses for a period.",
        epilog=EXAMPLES, formatter_class=argparse.RawDescriptionHelpFormatter)
    g.add_argument("--init", metavar="TIME",
                   help="required. Start time: 2024090712 or 2024-09-07_12:00:00 (hour 00, 06, 12 or 18 UTC)")
    span = g.add_mutually_exclusive_group()
    span.add_argument("--hours", type=int, metavar="N", help="how many hours after --init to download, up to 240 for gfs (this or --end is required)")
    span.add_argument("--end", metavar="TIME", help="last time to download, same formats as --init")
    g.add_argument("--dataset", choices=("gfs", "fnl", "fnl-1deg"), default="gfs",
                   help="gfs: GFS 0.25° forecasts (default); fnl: GDAS/FNL 0.25° analyses; "
                        "fnl-1deg: FNL 1° analyses")
    g.add_argument("--step", type=int, choices=(3, 6), default=None,
                   help="hours between files (default: 3 for gfs, 6 for fnl and fnl-1deg)")
    g.add_argument("--out", metavar="DIR", help="folder to save into (default: ./gfs_YYYYMMDDHH, ./fnl_..., ./fnl1deg_...)")
    g.add_argument("--source", choices=("auto", "aws", "gdex", "nomads"), default="auto",
                   help="archive to use (default: auto, chosen by date)")
    g.add_argument("--workers", type=int, default=2, metavar="N",
                   help="files downloaded at once, 1 to 8 (default: 2)")
    g.add_argument("--patient", action="store_true",
                   help="if a server is busy, keep trying gently for up to an hour per file")
    mode = g.add_mutually_exclusive_group()
    mode.add_argument("--dry-run", action="store_true",
                      help="show which files exist and their total size; download nothing")
    mode.add_argument("--urls-only", action="store_true", help="only print the download links")

    v = sub.add_parser(
        "verify", help="check GFS files already downloaded",
        description="Check that every gfs.0p25.*.grib2 file in a folder is complete: its GRIB structure, "
                    "and its size compared with the server's.")
    v.add_argument("folder", help="folder with the GFS files")
    v.add_argument("--offline", action="store_true", help="don't contact the servers; only check the files")

    c = sub.add_parser(
        "completion", help="turn on Tab completion in the terminal",
        description="Tab completion for bash. Run `wrfic completion --install` once, then open a new terminal.")
    c.add_argument("shell", nargs="?", choices=("bash",), default="bash", help="only bash for now")
    act = c.add_mutually_exclusive_group()
    act.add_argument("--install", action="store_true", help="turn Tab completion on for your user")
    act.add_argument("--uninstall", action="store_true", help="turn it off again")
    return p


def _latest_run() -> str:
    """The newest GFS run that has had about 4 hours to appear, e.g. 2026122706: for examples in messages."""
    from datetime import datetime, timedelta, timezone
    t = datetime.now(timezone.utc) - timedelta(hours=4)
    return t.replace(hour=t.hour - t.hour % 6, minute=0, second=0, microsecond=0).strftime("%Y%m%d%H")


def _check_get_args(args):
    """Clear messages for the two things `wrfic get` always needs."""
    from datetime import timedelta
    from .dates import compact, parse_time
    if not args.init:
        what = "which GFS run?" if args.dataset == "gfs" else "from when?"
        raise UserError(f"{what} Add --init with the start time, e.g. --init {_latest_run()}")
    if args.hours is None and args.end is None:
        try:
            example_end = compact(parse_time(args.init) + timedelta(hours=48))
        except UserError:
            example_end = "2026122712"
        raise UserError(f"how far should it download? Add --hours (e.g. --hours 48) or --end (e.g. --end {example_end})")


def main(argv=None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    if not args.command:
        parser.print_help()
        return 0
    try:
        if args.command == "get":
            _check_get_args(args)
            from . import get
            return get.run(args)
        if args.command == "completion":
            from . import completion
            return completion.run(args)
        from . import verify
        return verify.run(args)
    except UserError as e:
        print(f"wrfic: {e}", file=sys.stderr)
        return 2
    except KeyboardInterrupt:
        print("\nStopped.", file=sys.stderr)
        return 130
