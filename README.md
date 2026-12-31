# wrfic

[![PyPI](https://img.shields.io/pypi/v/wrfic.svg)](https://pypi.org/project/wrfic/)
[![tests](https://github.com/ArnobSen85/wrfic/actions/workflows/tests.yml/badge.svg)](https://github.com/ArnobSen85/wrfic/actions/workflows/tests.yml)
[![Python 3.10+](https://img.shields.io/badge/python-3.10%2B-blue.svg)](https://www.python.org/)
[![DOI](https://zenodo.org/badge/DOI/10.5281/zenodo.25608824.svg)](https://doi.org/10.5281/zenodo.25608824)
[![License: MIT](https://img.shields.io/badge/license-MIT-green.svg)](LICENSE)

Download **GFS** and **FNL** initial and boundary condition data for **WRF** with one command in the Ubuntu terminal.

```bash
wrfic get --init 2024090712 --hours 66                    # GFS 0.25° forecast run
wrfic get --dataset fnl --init 2024090712 --hours 66      # FNL 0.25° analyses
```

No Jupyter, no conda environment, no clicking through websites. `wrfic` picks the right archive for your date,
continues interrupted downloads, checks every file is complete, and tells you what to put in `namelist.wps`.

> **Version 1.2.0.** See what changed in the [changelog](CHANGELOG.md). Please report problems in
> [Issues](https://github.com/ArnobSen85/wrfic/issues).

📖 **[Installation guide](docs/INSTALL.md)** (step by step, for first-time terminal users) ·
**[User guide](docs/USER_GUIDE.md)** (everything wrfic can do)

## Install

Needs Ubuntu 22.04 or newer (Python 3.10+). Nothing else.

```bash
sudo apt update && sudo apt install pipx    # once
pipx ensurepath                            # once, then open a new terminal
pipx install wrfic
```

Check it works: `wrfic --version`. Update later with `pipx upgrade wrfic`.

**Or with apt** (Tab completion included):

```bash
wget https://github.com/ArnobSen85/wrfic/releases/latest/download/wrfic.deb
sudo apt install ./wrfic.deb
```

**Tab completion** for the pipx install: run `wrfic completion --install` once, then open a new terminal.

## Use

```bash
# GFS run 2024-09-07 12 UTC, 66 hours (f000 to f066, every 3 h)
wrfic get --init 2024090712 --hours 66

# the same, giving the end time instead
wrfic get --init 2024090712 --end 2024091006

# dates copied straight from namelist.wps work too
wrfic get --init "2024-09-07_12:00:00" --end "2024-09-10_06:00:00"

# 6-hourly files only (half the download), into a folder of your choice
wrfic get --init 2024090712 --hours 66 --step 6 --out ~/wrf_data/event3

# see how many files and how many GB, without downloading
wrfic get --init 2024090712 --hours 66 --dry-run

# check files you already have
wrfic verify ./gfs_2024090712
```

| Option | Meaning | Default |
|---|---|---|
| `--init` | GFS start time, `YYYYMMDDHH` or `YYYY-MM-DD_HH:MM:SS` (00, 06, 12 or 18 UTC) | required |
| `--hours` / `--end` | how far to download (up to 240 h) | one is required |
| `--step` | 3 or 6 hours between files | 3 |
| `--out` | folder to save into | `./gfs_YYYYMMDDHH` |
| `--source` | `auto`, `aws`, `gdex` or `nomads` | `auto` |
| `--workers` | files downloaded at once (1 to 8) | 2 |
| `--dry-run` | list the files and total size, download nothing | |
| `--urls-only` | only print the download links (e.g. for `aria2c -i -`) | |

Files are saved as `gfs.0p25.YYYYMMDDHH.fFFF.grib2`, whichever archive they came from.

## Datasets

| Dataset (`--dataset`) | What it is | Files | From | Archive |
|---|---|---|---|---|
| `gfs` (default) | GFS 0.25° forecasts: one run, f000 to the end time | every 3 or 6 h, ~0.5 GB each | 2015-01-15 | NOAA on AWS, NCAR GDEX, NOAA NOMADS |
| `fnl` | GDAS/FNL 0.25° analyses | every 6 h, 0.2–0.5 GB each | 2015-07-08 | NOAA on AWS (2021 on), NCAR GDEX (d083003), NOAA NOMADS (last ~10 days) |
| `fnl-1deg` | FNL 1° analyses | every 6 h, ~40 MB each | 2007-12-06 | NOAA on AWS (2021 on), NCAR GDEX (d083002), NOAA NOMADS (last ~10 days) |

All three use `Vtable.GFS` in WPS. FNL analyses are 6-hourly, so `--step` is 6 for them.
NCAR's FNL files are byte-for-byte the same as NCEP's GDAS analysis files on AWS, so wrfic uses the faster
AWS copy from 2021 on and NCAR GDEX before that, and always saves them under NCAR's FNL names.

## Where the data comes from

For GFS, with `--source auto`, wrfic chooses by date and falls back to the next archive if a file is missing:

| Run date | Tried in this order |
|---|---|
| 2021 to now | NOAA on AWS, then NCAR GDEX (plus NOAA NOMADS for the last ~10 days) |
| 2015-01-15 to 2020 | NCAR GDEX |

## How wrfic knows a file is complete

Each file downloads as `NAME.part` and gets its real name only when:

1. its size in bytes is exactly what the server reported, and
2. it is a whole GRIB file: every message starts with `GRIB`, ends with `7777`, and the messages add up to the
   file size. This catches cut-off files and error pages saved as data.

If a download stops (Ctrl+C, network drop, power cut), run the same command again: it continues from where it
stopped and skips files that are already complete.

## After downloading

wrfic prints the next steps, for example:

```
./link_grib.csh /home/you/gfs_2024090712/gfs.0p25.2024090712.f*
ln -sf ungrib/Variable_Tables/Vtable.GFS Vtable
start_date = '2024-09-07_12:00:00',
end_date   = '2024-09-10_06:00:00',
interval_seconds = 10800
```

## Planned

- 1.3: ERA5 reanalysis
- Later: `--namelist namelist.wps` to read the dates from your namelist, and `wrfic subset` to download only
  the fields WRF needs

## Citing wrfic

If wrfic helps your research, please cite it. Use the **Cite this repository** button on GitHub,
or the DOI [10.5281/zenodo.25608824](https://doi.org/10.5281/zenodo.25608824), which always points to the latest version.

## Data credit

Please cite the data you use:

- NCEP GFS 0.25 Degree Global Forecast Grids Historical Archive, NSF NCAR GDEX, https://doi.org/10.5065/D65D8PWK
- NOAA Global Forecast System (GFS), accessed from https://registry.opendata.aws/noaa-gfs-bdp-pds
- NCEP GDAS/FNL 0.25 Degree Global Tropospheric Analyses and Forecast Grids, NSF NCAR GDEX, https://doi.org/10.5065/D65Q4T4Z
- NCEP FNL Operational Model Global Tropospheric Analyses, continuing from July 1999, NSF NCAR GDEX, https://doi.org/10.5065/D6M043C6

## License

MIT
