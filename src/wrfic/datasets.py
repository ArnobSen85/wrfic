"""The datasets wrfic can download, and everything that differs between them.

  gfs       GFS 0.25° forecasts: one run, f000 to the end time       (AWS, GDEX, NOMADS)
  fnl       GDAS/FNL 0.25° analyses: one file every 6 hours           (AWS, NCAR GDEX d083003, NOMADS)
  fnl-1deg  FNL 1° analyses: one file every 6 hours                   (AWS, NCAR GDEX d083002, NOMADS)

All three use Vtable.GFS in WPS.

NCAR's FNL files are NCEP's GDAS analysis files under another name: a byte-for-byte comparison
(December 2026) found gdas1.fnl0p25.YYYYMMDDHH.f00.grib2 identical to gdas.tHHz.pgrb2.0p25.f000,
and fnl_YYYYMMDD_HH_00.grib2 identical to gdas.tHHz.pgrb2.1p00.f000. So wrfic can take FNL from
NOAA's archives too, and still saves it under NCAR's name.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

from . import UserError
from .dates import compact, forecast_hours, namelist
from .download import Job
from .sources import (AWS_START, GFS_V16, SOURCES, candidates, choose, covers, local_name,
                      parse_local_name)

UTC = timezone.utc
from .sources import GDEX_FILES as GDEX
MAX_ANALYSIS_HOURS = 24 * 366  # at most a year of analyses in one command


@dataclass(frozen=True)
class Dataset:
    name: str
    label: str        # e.g. "FNL 0.25°"
    steps: tuple      # allowed --step values
    start: datetime   # first time in the archive
    coverage: str     # for messages
    folder: str       # default output folder prefix
    pattern: str      # file pattern for link_grib.csh, with {init}


DATASETS = {
    "gfs": Dataset("gfs", "GFS 0.25°", (3, 6), datetime(2015, 1, 15, tzinfo=UTC),
                   "2015-01-15 to now", "gfs", "gfs.0p25.{init}.f*"),
    "fnl": Dataset("fnl", "FNL 0.25°", (6,), datetime(2015, 7, 8, tzinfo=UTC),
                   "2015-07-08 to now", "fnl", "gdas1.fnl0p25.*"),
    "fnl-1deg": Dataset("fnl-1deg", "FNL 1°", (6,), datetime(2007, 12, 6, tzinfo=UTC),
                        "2007-12-06 to now", "fnl1deg", "fnl_*"),
}


# ---------------------------------------------------------------- FNL file names and links

def fnl_name(t: datetime) -> str:
    return f"gdas1.fnl0p25.{compact(t)}.f00.grib2"


def fnl_url(t: datetime) -> str:
    return f"{GDEX}/d083003/{t:%Y}/{t:%Y%m}/{fnl_name(t)}"


def fnl1_name(t: datetime) -> str:
    return f"fnl_{t:%Y%m%d_%H}_00.grib2"


def fnl1_url(t: datetime) -> str:
    return f"{GDEX}/d083002/grib2/{t:%Y}/{t:%Y.%m}/{fnl1_name(t)}"


def gdas_urls(source: str, t: datetime, res: str) -> list:
    """Links to the NCEP GDAS analysis file (identical to NCAR's FNL) on AWS or NOMADS. res: 0p25 or 1p00."""
    name = f"gdas.t{t:%H}z.pgrb2.{res}.f000"
    if source == "aws":
        base = f"https://noaa-gfs-bdp-pds.s3.amazonaws.com/gdas.{t:%Y%m%d}/{t:%H}"
        with_atmos, without = f"{base}/atmos/{name}", f"{base}/{name}"
        return [with_atmos, without] if t >= GFS_V16 else [without, with_atmos]
    if source == "nomads":
        return [f"https://nomads.ncep.noaa.gov/pub/data/nccf/com/gfs/prod/gdas.{t:%Y%m%d}/{t:%H}/atmos/{name}"]
    return []


def fnl_candidates(dataset: str, t: datetime, order: list) -> list:
    """All (archive, url) pairs to try for one FNL time, in order."""
    res, gdex = ("0p25", fnl_url) if dataset == "fnl" else ("1p00", fnl1_url)
    out = []
    for source in order:
        out += [(source, gdex(t))] if source == "gdex" else [(source, u) for u in gdas_urls(source, t, res)]
    return out


def fnl_order(source: str, ds: "Dataset", t: datetime, now: datetime) -> list:
    """Archives that have the analysis at time t, in the order to try: AWS is fastest, GDEX goes furthest back."""
    def has(n):
        return t >= ds.start and (n != "aws" or t >= AWS_START) and (n != "nomads" or covers("nomads", t, now))
    return [n for n in ("aws", "gdex", "nomads") if has(n) and source in ("auto", n)]


_FNL = re.compile(r"^gdas1\.fnl0p25\.(\d{10})\.f00\.grib2$")
_FNL1 = re.compile(r"^fnl_(\d{8})_(\d{2})_00\.grib2$")


def short_time(t: datetime) -> str:
    """Label for one analysis time in progress lines, e.g. 09-07 12Z"""
    return f"{t:%m-%d %H}Z"


# ---------------------------------------------------------------- planning a download

@dataclass
class Plan:
    dataset: Dataset
    init: datetime
    end: datetime
    step: int
    order: list       # archive names to try
    jobs: list

    def header(self) -> str:
        n = len(self.jobs)
        if self.dataset.name == "gfs":
            span = (f"f000 only (1 file)" if n == 1
                    else f"f000 to f{self.jobs[-1].fhr:03d} every {self.step} h = {n} files")
            return f"GFS 0.25° run {namelist(self.init)} UTC: {span}"
        if n == 1:
            return f"{self.dataset.label} analysis {namelist(self.init)} UTC (1 file)"
        return (f"{self.dataset.label} analyses {namelist(self.init)} to {namelist(self.end)} UTC, "
                f"every {self.step} h = {n} files")

    def link_pattern(self) -> str:
        return self.dataset.pattern.format(init=compact(self.init))


def plan(dataset: str, init: datetime, step, hours, end, source: str, now: datetime) -> Plan:
    ds = DATASETS[dataset]
    step = step or ds.steps[0]
    if step not in ds.steps:
        raise UserError(f"{ds.label} analyses are 6-hourly: use --step 6, or leave --step out.")

    if dataset == "gfs":
        fhrs = forecast_hours(init, step, hours, end, now)
        order = choose(source, init, now)
        jobs = [Job(f, local_name(init, f), candidates(order, init, f), f"f{f:03d}") for f in fhrs]
        return Plan(ds, init, init + timedelta(hours=fhrs[-1]), step, order, jobs)

    # FNL: one analysis file every 6 hours from --init to the end time
    if init < ds.start:
        raise UserError(f"{ds.label} starts on {ds.start:%Y-%m-%d}; {compact(init)} is earlier. "
                        f"Its archive covers {ds.coverage}.")
    offsets = forecast_hours(init, step, hours, end, now, max_hours=MAX_ANALYSIS_HOURS)
    times = [init + timedelta(hours=h) for h in offsets]
    if times[-1] > now:
        raise UserError(f"the last analysis, {compact(times[-1])}, is in the future.")
    name = fnl_name if dataset == "fnl" else fnl1_name
    jobs, order = [], []
    for h, t in zip(offsets, times):
        archives = fnl_order(source, ds, t, now)
        if not archives:
            s = SOURCES[source]
            raise UserError(f"{s.label} does not have {ds.label} for {compact(t)}; it covers {s.coverage}. "
                            "Leave out --source to let wrfic choose.")
        order += [a for a in archives if a not in order]
        jobs.append(Job(h, name(t), fnl_candidates(dataset, t, archives), short_time(t)))
    return Plan(ds, init, times[-1], step, order, jobs)


# ---------------------------------------------------------------- recognising files on disk (for verify)

@dataclass
class FileInfo:
    series: str      # what the file belongs to, e.g. "GFS run 2024090712" or "FNL 0.25°"
    index: int       # hours, used to find gaps in the series
    label: str       # how to name a missing file in messages
    cands: list      # (archive, url) pairs to ask for the size


def identify(name: str, now: datetime):
    """Recognise a wrfic file name; None if it isn't one."""
    hit = parse_local_name(name)
    if hit:
        init, fhr = hit
        try:
            order = choose("auto", init, now)
        except UserError:
            order = []
        return FileInfo(f"GFS run {compact(init)}", fhr, f"f{fhr:03d}", candidates(order, init, fhr))
    m = _FNL.match(name)
    if m:
        t = datetime.strptime(m.group(1), "%Y%m%d%H").replace(tzinfo=UTC)
        return FileInfo("FNL 0.25°", _hours(t), compact(t),
                        fnl_candidates("fnl", t, fnl_order("auto", DATASETS["fnl"], t, now)))
    m = _FNL1.match(name)
    if m:
        t = datetime.strptime(m.group(1) + m.group(2), "%Y%m%d%H").replace(tzinfo=UTC)
        return FileInfo("FNL 1°", _hours(t), compact(t),
                        fnl_candidates("fnl-1deg", t, fnl_order("auto", DATASETS["fnl-1deg"], t, now)))
    return None


def _hours(t: datetime) -> int:
    return int((t - datetime(2000, 1, 1, tzinfo=UTC)).total_seconds() // 3600)


def label_for(info: FileInfo, index: int) -> str:
    """Name of a missing file at `index` in the same series as `info`."""
    if info.series.startswith("GFS"):
        return f"f{index:03d}"
    return compact(datetime(2000, 1, 1, tzinfo=UTC) + timedelta(hours=index))


__all__ = ["DATASETS", "Plan", "plan", "identify", "label_for", "SOURCES"]
