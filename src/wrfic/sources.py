"""Where GFS 0.25 deg files live, and which archive to try for a given date."""
from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Callable

from . import UserError
from .dates import compact

UTC = timezone.utc
GDEX_START = datetime(2015, 1, 15, tzinfo=UTC)  # NCAR GDEX d084001 begins here
AWS_START = datetime(2021, 1, 1, tzinfo=UTC)    # NOAA's AWS archive begins in early 2021
NOMADS_DAYS = 10                                # NOMADS keeps only about the last 10 days
GFS_V16 = datetime(2021, 3, 22, 12, tzinfo=UTC)  # from GFS v16, NOAA paths include 'atmos/'
# NCAR GDEX files are downloaded through its THREDDS server (the older OSDF address stopped working in 2026)
GDEX_FILES = "https://tds.gdex.ucar.edu/thredds/fileServer/files"


@dataclass(frozen=True)
class Source:
    name: str
    label: str
    coverage: str
    max_parallel: int  # 0 = no extra limit beyond --workers
    urls: Callable[[datetime, int], list]


def _noaa_name(init: datetime, fhr: int) -> str:
    return f"gfs.t{init:%H}z.pgrb2.0p25.f{fhr:03d}"


def _aws(init: datetime, fhr: int) -> list:
    base = f"https://noaa-gfs-bdp-pds.s3.amazonaws.com/gfs.{init:%Y%m%d}/{init:%H}"
    name = _noaa_name(init, fhr)
    with_atmos, without = f"{base}/atmos/{name}", f"{base}/{name}"
    return [with_atmos, without] if init >= GFS_V16 else [without, with_atmos]


def _gdex(init: datetime, fhr: int) -> list:
    return [f"{GDEX_FILES}/d084001/{init:%Y}/{init:%Y%m%d}/"
            f"gfs.0p25.{compact(init)}.f{fhr:03d}.grib2"]


def _nomads(init: datetime, fhr: int) -> list:
    return [f"https://nomads.ncep.noaa.gov/pub/data/nccf/com/gfs/prod/gfs.{init:%Y%m%d}/{init:%H}/atmos/"
            f"{_noaa_name(init, fhr)}"]


SOURCES = {
    "aws": Source("aws", "AWS", "2021 to now", 0, _aws),
    # NCAR's server limits busy users (error 429), so at most two downloads at a time there.
    "gdex": Source("gdex", "GDEX", "2015-01-15 to mid-2026", 2, _gdex),
    # NOMADS blocks users who send many requests at once, so only one download at a time there.
    "nomads": Source("nomads", "NOMADS", f"about the last {NOMADS_DAYS} days", 1, _nomads),
}


def covers(name: str, init: datetime, now: datetime) -> bool:
    if name == "aws":
        return init >= AWS_START
    if name == "gdex":
        return init >= GDEX_START
    if name == "nomads":
        return now - init <= timedelta(days=NOMADS_DAYS)
    return False


def choose(source: str, init: datetime, now: datetime | None = None) -> list:
    """Return the archive names to try, in order."""
    now = now or datetime.now(UTC)
    if source != "auto":
        if not covers(source, init, now):
            s = SOURCES[source]
            raise UserError(f"{s.label} does not have the run {compact(init)}; it covers {s.coverage}. "
                            "Leave out --source to let wrfic choose.")
        return [source]
    order = [n for n in ("aws", "gdex", "nomads") if covers(n, init, now)]
    if not order:
        raise UserError(f"no archive wrfic knows has GFS 0.25 deg data for {compact(init)}; "
                        "the 0.25 deg archive starts on 2015-01-15.")
    return order


def candidates(order: list, init: datetime, fhr: int) -> list:
    """All (archive, url) pairs to try for one file, in order."""
    return [(n, url) for n in order for url in SOURCES[n].urls(init, fhr)]


def local_name(init: datetime, fhr: int) -> str:
    """One file name whatever the source, e.g. gfs.0p25.2024090712.f003.grib2"""
    return f"gfs.0p25.{compact(init)}.f{fhr:03d}.grib2"


_LOCAL = re.compile(r"^gfs\.0p25\.(\d{10})\.f(\d{3})\.grib2$")


def parse_local_name(name: str):
    """'gfs.0p25.2024090712.f003.grib2' -> (datetime, 3), or None if the name doesn't match."""
    m = _LOCAL.match(name)
    if not m:
        return None
    return datetime.strptime(m.group(1), "%Y%m%d%H").replace(tzinfo=UTC), int(m.group(2))
