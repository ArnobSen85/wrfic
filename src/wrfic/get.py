"""`wrfic get`: download one GFS run."""
from __future__ import annotations

import threading
from datetime import datetime, timezone
from pathlib import Path

from . import UserError
from .dates import compact, end_time, forecast_hours, namelist, parse_time
from .download import Console, Context, Job, download_file, find_remote, human, run_parallel
from .record import Record
from .sources import SOURCES, candidates, choose, local_name


def run(args) -> int:
    now = datetime.now(timezone.utc)
    init = parse_time(args.init)
    end = parse_time(args.end) if args.end else None
    hours = forecast_hours(init, args.step, args.hours, end, now)
    if not 1 <= args.workers <= 8:
        raise UserError("--workers must be between 1 and 8.")
    order = choose(args.source, init, now)
    jobs = [Job(f, local_name(init, f), candidates(order, init, f)) for f in hours]

    if args.urls_only:  # just the first-choice link for each file, nothing checked or downloaded
        for job in jobs:
            print(job.cands[0][1])
        return 0

    out = Path(args.out or f"gfs_{compact(init)}").expanduser()
    span = ("f000 only (1 file)" if len(jobs) == 1
            else f"f000 to f{hours[-1]:03d} every {args.step} h = {len(jobs)} files")
    print(f"GFS 0.25° run {namelist(init)} UTC: {span}")
    print("Archives to try, in order: " + ", ".join(SOURCES[n].label for n in order))

    if args.dry_run:
        return _dry_run(jobs, args.workers)

    out.mkdir(parents=True, exist_ok=True)
    print(f"Saving to: {out.resolve()}\n")

    console = Console(len(jobs))
    ctx = Context(record=Record(out), console=console,
                  limits={n: threading.Semaphore(SOURCES[n].max_parallel)
                          for n in order if SOURCES[n].max_parallel})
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
        return 1

    end = end_time(init, hours)
    print("\nNext, in your WPS folder:")
    print(f"  ./link_grib.csh {out.resolve()}/gfs.0p25.{compact(init)}.f*")
    print("  ln -sf ungrib/Variable_Tables/Vtable.GFS Vtable")
    print("In namelist.wps (&share), for every domain:")
    print(f"  start_date = '{namelist(init)}',")
    print(f"  end_date   = '{namelist(end)}',")
    print(f"  interval_seconds = {args.step * 3600}")
    return 0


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
            print(f"  f{job.fhr:03d}  {shown:>12}  {SOURCES[source].label}")
        else:
            print(f"  f{job.fhr:03d}  {'not found':>12}  ({'; '.join(notes)})")
    print(f"\n{have}/{len(jobs)} files available, {human(total)} in total. Nothing was downloaded.")
    return 0 if have == len(jobs) else 1
