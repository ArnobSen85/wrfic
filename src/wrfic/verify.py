"""`wrfic verify`: check GFS and FNL files that are already on disk."""
from __future__ import annotations

import threading
from datetime import datetime, timezone
from pathlib import Path

from . import UserError, grib
from .datasets import identify, label_for
from .download import NETWORK_ERRORS, find_remote, human, remote_size, run_parallel, short
from .record import Record
from .sources import SOURCES


def run(args) -> int:
    folder = Path(args.folder).expanduser()
    if not folder.is_dir():
        raise UserError(f"'{folder}' is not a folder.")
    now = datetime.now(timezone.utc)
    info = {p: identify(p.name, now) for p in sorted(folder.iterdir()) if p.is_file()}
    info = {p: i for p, i in info.items() if i}
    files = list(info)
    parts = sorted(folder.glob("*.part"))
    if not files and not parts:
        raise UserError(f"no GFS or FNL files (gfs.0p25.*, gdas1.fnl0p25.*, fnl_*) in '{folder}'.")
    record = Record(folder)
    where = "on this computer only" if args.offline else "and comparing sizes with the server"
    print(f"Checking {len(files)} file{'' if len(files) == 1 else 's'} in {folder.resolve()} {where}...\n")

    def check(path: Path):
        size = path.stat().st_size
        ok, why = grib.check(path)
        if not ok:
            return path, "BAD", why
        entry = record.get(path.name)
        if args.offline:
            if entry and entry.get("size") != size:
                return path, "BAD", f"{size} bytes now, {entry['size']} when downloaded"
            return path, "ok", "GRIB structure complete" + ("" if entry else " (no download record)")
        remote, label, note = -1, "", ""
        if entry and entry.get("url"):
            src = entry.get("source")
            label = SOURCES[src].label if src in SOURCES else "server"
            try:
                remote = remote_size(entry["url"])
            except NETWORK_ERRORS as e:
                note = short(e)
            if remote is None:
                remote, note = -1, f"no longer on {label}"
        else:
            hit, notes = find_remote(info[path].cands)
            if hit:
                remote, label = hit[2], SOURCES[hit[0]].label
            else:
                note = "; ".join(notes) or "no archive has this run"
        if remote >= 0:
            if remote == size:
                return path, "ok", f"same size as on {label}"
            return path, "BAD", f"{size} bytes here, {remote} bytes on {label}"
        return path, "ok", f"GRIB structure complete; server size not checked ({note})"

    results = sorted(run_parallel(files, check, 4, threading.Event()), key=lambda r: r[0].name)
    bad = 0
    for path, status, why in results:
        bad += status == "BAD"
        print(f"  {status:<4} {path.name}  {human(path.stat().st_size):>9}  {why}")

    # gaps: files missing between the first and last file of each run or analysis series
    series = {}
    for p in files:
        series.setdefault(info[p].series, []).append(info[p])
    gaps = {}
    for name, items in series.items():
        hrs = sorted(i.index for i in items)
        if len(hrs) > 1:
            step = min(b - a for a, b in zip(hrs, hrs[1:]))
            missing = sorted(set(range(hrs[0], hrs[-1] + 1, step)) - set(hrs))
            if missing:
                gaps[name] = [label_for(items[0], h) for h in missing]

    print(f"\n{len(files) - bad}/{len(files)} file{'' if len(files) == 1 else 's'} complete.")
    for name, missing in gaps.items():
        print(f"Missing in {name}: " + ", ".join(missing))
    if parts:
        print(f"{len(parts)} unfinished download{'' if len(parts) == 1 else 's'} (.part). Run the same `wrfic get` command again to finish them.")
    if bad:
        print("Delete the BAD files, or run the same `wrfic get` command again: it redoes them.")
    return 0 if not (bad or gaps or parts) else 1
