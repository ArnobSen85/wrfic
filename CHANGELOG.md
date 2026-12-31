# Changelog

What changed in each released version of wrfic. Only changes a user would notice are listed.

## 1.2.0 (2026-12-28)

- Added: FNL analyses with `--dataset fnl` (GDAS/FNL 0.25°, from 2015-07-08) and `--dataset fnl-1deg`
  (FNL 1°, from 2007-12-06)
- Added: FNL also comes from NOAA on AWS (2021 on, faster) and NOMADS (last ~10 days). NCAR's FNL files are
  byte-for-byte the same as NCEP's GDAS analysis files there; wrfic saves them under NCAR's names.
- Added: when a server is busy, wrfic slows down by itself (one file at a time from that archive, pausing
  together) and, if it stays busy, asks once whether to switch to patient mode
- Added: `--patient` keeps trying a busy server gently for up to an hour per file
- Added: when a server stays busy, wrfic says so at the end and suggests what to do
- Added: `wrfic verify` also checks FNL files and finds missing analysis times
- Fixed: downloads from NCAR GDEX (GFS before 2021, and the backup when AWS lacks a file) failed, because
  NCAR's old download address stopped working. wrfic now uses NCAR's THREDDS server.
- Improved: when a server is busy or limiting requests (errors 429, 502, 503, 504), wrfic waits longer
  (30 s, 60 s, 120 s, or as long as the server asks) and downloads at most 2 files at once from GDEX.
- Fixed: Tab completion turned on with `wrfic completion --install` now stays up to date after upgrades.
  If you turned it on before, run `wrfic completion --install` once more.

## 1.1.1 (2026-12-27)

- Fixed: clear messages when `--init`, or `--hours`/`--end`, is missing, with an example to copy
- Fixed: Tab completion no longer suggests options you have already typed

## 1.1.0 (2026-12-26)

- Added: Tab completion for bash, turned on with `wrfic completion --install`
- Added: install with apt from a `.deb` file (Tab completion included):
  `wget https://github.com/ArnobSen85/wrfic/releases/latest/download/wrfic.deb && sudo apt install ./wrfic.deb`

## 1.0.1 (2026-12-24)

- Install with `pipx install wrfic` from PyPI; `git` is no longer needed
- Archived on Zenodo, so wrfic can be cited with a DOI

## 1.0.0 (2026-12-24)

First release.

- `wrfic get` downloads GFS 0.25° files for one run, from f000 up to f240, every 3 or 6 hours
- Times as `2024090712` or copied from `namelist.wps` (`2024-09-07_12:00:00`), with `--hours` or `--end`
- Picks the archive by date (NOAA on AWS, NCAR GDEX, NOAA NOMADS), falling back to the next if a file is missing
- A file counts as complete only when its size matches the server's byte for byte and its GRIB structure is whole
- Continues interrupted downloads instead of starting over, and skips files that are already complete
- Several files at once (`--workers`), with a progress bar for each file
- `--dry-run` shows the files and total size; `--urls-only` prints the download links
- Prints the WPS next steps and `namelist.wps` lines when the download finishes
- `wrfic verify` checks files already on disk, including ones from other scripts, and finds missing forecast hours
