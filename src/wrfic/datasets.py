"""The datasets wrfic can download, and everything that differs between them.

  gfs       GFS 0.25° forecasts: one run, f000 to the end time       (AWS, GDEX, NOMADS)
  fnl       GDAS/FNL 0.25° analyses: one file every 6 hours           (NCAR GDEX d083003)
  fnl-1deg  FNL 1° analyses: one file every 6 hours                   (NCAR GDEX d083002)

All three use Vtable.GFS in WPS.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

from . import UserError
from .dates import compact, forecast_hours, namelist
from .download import Job
from .sources import SOURCES, candidates, choose, local_name, parse_local_name

UTC = timezone.utc
GDEX = "https://osdf-director.osg-htc.org/ncar/gdex"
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
                   "2015-07-08 onward (NCAR adds new months with some delay)", "fnl", "gdas1.fnl0p25.*"),
    "fnl-1deg": Dataset("fnl-1deg", "FNL 1°", (6,), datetime(2007, 12, 6, tzinfo=UTC),
                        "2007-12-06 onward (NCAR adds new days with some delay)", "fnl1deg", "fnl_*"),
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
    if source not in ("auto", "gdex"):
        raise UserError(f"{ds.label} is only archived on NCAR GDEX. Leave out --source.")
    if init < ds.start:
        raise UserError(f"{ds.label} starts on {ds.start:%Y-%m-%d}; {compact(init)} is earlier. "
                        f"Its archive covers {ds.coverage}.")
    offsets = forecast_hours(init, step, hours, end, now, max_hours=MAX_ANALYSIS_HOURS)
    times = [init + timedelta(hours=h) for h in offsets]
    if times[-1] > now:
        raise UserError(f"the last analysis, {compact(times[-1])}, is in the future.")
    name, url = (fnl_name, fnl_url) if dataset == "fnl" else (fnl1_name, fnl1_url)
    jobs = [Job(h, name(t), [("gdex", url(t))], short_time(t)) for h, t in zip(offsets, times)]
    return Plan(ds, init, times[-1], step, ["gdex"], jobs)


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
        return FileInfo("FNL 0.25°", _hours(t), compact(t), [("gdex", fnl_url(t))])
    m = _FNL1.match(name)
    if m:
        t = datetime.strptime(m.group(1) + m.group(2), "%Y%m%d%H").replace(tzinfo=UTC)
        return FileInfo("FNL 1°", _hours(t), compact(t), [("gdex", fnl1_url(t))])
    return None


def _hours(t: datetime) -> int:
    return int((t - datetime(2000, 1, 1, tzinfo=UTC)).total_seconds() // 3600)


def label_for(info: FileInfo, index: int) -> str:
    """Name of a missing file at `index` in the same series as `info`."""
    if info.series.startswith("GFS"):
        return f"f{index:03d}"
    return compact(datetime(2000, 1, 1, tzinfo=UTC) + timedelta(hours=index))


__all__ = ["DATASETS", "Plan", "plan", "identify", "label_for", "SOURCES"]
