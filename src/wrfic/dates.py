"""Reading the times given on the command line and working out which forecast hours to fetch."""
from __future__ import annotations

import re
from datetime import datetime, timedelta, timezone

from . import UserError

MAX_HOURS = 240  # GFS 0.25 deg files are 3-hourly only up to f240
FORMATS = "YYYYMMDDHH (e.g. 2024090712) or the namelist.wps form YYYY-MM-DD_HH:MM:SS (e.g. 2024-09-07_12:00:00)"

_COMPACT = re.compile(r"^(\d{4})(\d{2})(\d{2})(\d{2})$")
_NAMELIST = re.compile(r"^(\d{4})-(\d{2})-(\d{2})_(\d{2})(?::(\d{2})(?::(\d{2}))?)?$")


def parse_time(text: str) -> datetime:
    """Turn '2024090712' or '2024-09-07_12:00:00' into a UTC datetime."""
    s = text.strip().strip("'\"")
    m = _COMPACT.match(s) or _NAMELIST.match(s)
    if not m:
        raise UserError(f"cannot read the time '{text}'. Use {FORMATS}.")
    parts = [int(g) if g else 0 for g in m.groups()]
    parts += [0] * (6 - len(parts))
    year, month, day, hour, minute, second = parts
    try:
        t = datetime(year, month, day, hour, minute, second, tzinfo=timezone.utc)
    except ValueError:
        raise UserError(f"'{text}' is not a real date and time.") from None
    if minute or second:
        raise UserError(f"'{text}': GFS files are on whole hours, so minutes and seconds must be 00.")
    return t


def compact(t: datetime) -> str:
    return t.strftime("%Y%m%d%H")


def namelist(t: datetime) -> str:
    return t.strftime("%Y-%m-%d_%H:%M:%S")


def forecast_hours(init: datetime, step: int, hours: int | None = None,
                   end: datetime | None = None, now: datetime | None = None,
                   max_hours: int = MAX_HOURS) -> list[int]:
    """Check the request and return the forecast hours to download, e.g. [0, 3, ..., 66]."""
    now = now or datetime.now(timezone.utc)
    if init.hour not in (0, 6, 12, 18):
        raise UserError(f"--init must be at 00, 06, 12 or 18 UTC; {compact(init)} is at {init.hour:02d} UTC.")
    if init > now:
        raise UserError(f"{compact(init)} is in the future.")

    if end is not None:
        if end < init:
            raise UserError("--end is before --init.")
        hours = int((end - init).total_seconds() // 3600)
        what = f"--end is {hours} h after --init, which"
    else:
        if hours is None or hours < 0:
            raise UserError("--hours must be 0 or more.")
        what = f"--hours {hours}"

    if hours > max_hours:
        if max_hours == MAX_HOURS:
            raise UserError(f"{what} goes past {MAX_HOURS} h; GFS 0.25 deg is 3-hourly only up to f{MAX_HOURS}.")
        raise UserError(f"{what} is more than {max_hours // 24} days; download it in parts.")
    if hours % step:
        low, high = hours - hours % step, hours - hours % step + step
        raise UserError(f"{what} is not a multiple of --step {step}. Use {low} or {high} hours instead.")
    return list(range(0, hours + 1, step))


def end_time(init: datetime, hours: list[int]) -> datetime:
    return init + timedelta(hours=hours[-1])
