"""`wrfic get`: download one GFS run, or a series of FNL analyses."""
from __future__ import annotations

import threading
from datetime import datetime, timezone
from pathlib import Path

from . import UserError
from .datasets import plan
from .dates import compact, namelist, parse_time
from .download import Console, Context, download_file, find_remote, human, run_parallel
from .record import Record
from .sources import SOURCES


def run(args) -> int:
    now = datetime.now(timezone.utc)
    init = parse_time(args.init)
    end = parse_time(args.end) if args.end else None
    if not 1 <= args.workers <= 8:
        raise UserError("--workers must be between 1 and 8.")
    p = plan(args.dataset, init, args.step, args.hours, end, args.source, now)
    order, jobs = p.order, p.jobs

    if args.urls_only:  # just the first-choice link for each file, nothing checked or downloaded
        for job in jobs:
            print(job.cands[0][1])
        return 0

    out = Path(args.out or f"{p.dataset.folder}_{compact(init)}").expanduser()
    print(p.header())
    print("Archives to try, in order: " + ", ".join(SOURCES[n].label for n in order))

    if args.dry_run:
        return _dry_run(jobs, args.workers)

    out.mkdir(parents=True, exist_ok=True)
    print(f"Saving to: {out.resolve()}\n")

    console = Console(len(jobs))
    # --patient is gentle: one download at a time from any archive that limits busy users
    limits = {n: threading.Semaphore(1 if args.patient else SOURCES[n].max_parallel)
              for n in order if SOURCES[n].max_parallel}
    ctx = Context(record=Record(out), console=console, limits=limits, patient=args.patient)
    if args.patient:
        print("Patient mode: if a server is busy, wrfic waits longer between tries (up to an hour per file).\n")
    console.start()
    try:
        results = run_parallel(jobs, lambda j: download_file(j, out, ctx), args.workers, ctx.stop)
    except KeyboardInterrupt:
        console.stop()
        print("\nStopped. Complete files are kept; unfinished ones are saved as .part files.\n"
              "Run the same command again to continue where it stopped.")
        return 130
    finally:
        console.stop()

    good = [r for r in results if r.status in ("done", "have")]
    failed = sorted((r for r in results if r.status == "failed"), key=lambda r: r.name)
    total = sum(r.size for r in good)
    print(f"\n{len(good)}/{len(jobs)} files complete ({human(total)}) in {out.resolve()}")
    used = {}
    for r in good:
        if r.source:
            used[r.source] = used.get(r.source, 0) + 1
    if used:
        print("Came from: " + ", ".join(f"{k} ({v})" for k, v in used.items()))

    if failed:
        print("\nNot complete:")
        for r in failed:
            print(f"  {r.name}: {r.reason}")
        print("Run the same command again to retry them; complete files are skipped.")
        if all(r.busy for r in failed):
            _busy_advice(failed, p, args)
        return 1

    print("\nNext, in your WPS folder:")
    print(f"  ./link_grib.csh {out.resolve()}/{p.link_pattern()}")
    print("  ln -sf ungrib/Variable_Tables/Vtable.GFS Vtable")
    print("In namelist.wps (&share), for every domain:")
    print(f"  start_date = '{namelist(init)}',")
    print(f"  end_date   = '{namelist(p.end)}',")
    print(f"  interval_seconds = {p.step * 3600}")
    return 0


def _busy_advice(failed: list, p, args):
    """Every failure was a busy server: say so, and what can be done."""
    from .sources import AWS_START
    archives = sorted({a for r in failed for a in r.busy})
    codes = sorted({c for r in failed for cs in r.busy.values() for c in cs})
    print(f"\n{' and '.join(archives)} was busy or down the whole time (errors {', '.join(map(str, codes))}). "
          "This is on the server's side, not yours.")
    if p.init >= AWS_START and "aws" not in p.order:
        print("- For dates from 2021 on, AWS is an alternative: add --source aws")
    print("- Try again later: complete files are kept and unfinished ones continue.")
    if not args.patient:
        print("- Or add --patient: wrfic then keeps trying gently, for up to an hour per file.")
    if "GDEX" in archives:
        print("- Check NCAR's news for outages: https://gdex.ucar.edu")


def _dry_run(jobs: list, workers: int) -> int:
    """Ask the archives which files they have and how big they are. Downloads nothing."""
    print("Checking which files are available (nothing is downloaded)...\n")
    stop = threading.Event()
    found = run_parallel(jobs, lambda j: (j, *find_remote(j.cands)), workers, stop)
    found.sort(key=lambda x: x[0].fhr)
    total = have = 0
    for job, hit, notes in found:
        if hit:
            source, _, size = hit
            have += 1
            total += max(size, 0)
            shown = human(size) if size >= 0 else "size unknown"
            print(f"  {job.label:<9} {shown:>12}  {SOURCES[source].label}")
        else:
            print(f"  {job.label:<9} {'not found':>12}  ({'; '.join(notes)})")
    print(f"\n{have}/{len(jobs)} files available, {human(total)} in total. Nothing was downloaded.")
    return 0 if have == len(jobs) else 1
