# wrfic user guide

Version 1.2.0. Not installed yet? See the [installation guide](INSTALL.md).

wrfic downloads **GFS 0.25°** forecasts or **FNL** analyses to use as initial and boundary conditions for **WRF**.
You give it the start time and how long your simulation is; it does the rest.

wrfic has two commands:

| Command | What it does |
|---|---|
| `wrfic get` | Downloads GFS files for one run, or FNL analyses for a period |
| `wrfic verify` | Checks GFS files you already have |
| `wrfic completion` | Turns on Tab completion |

Help is always available with `wrfic --help`, `wrfic get --help` and `wrfic verify --help`.

---

## 1. Downloading: `wrfic get`

### The simplest command

```bash
wrfic get --init 2024090712 --hours 66
```

This downloads the GFS run that started on **2024-09-07 at 12 UTC**, from forecast hour 0 to 66, one file every
3 hours: `f000, f003, ... f066` = 23 files.

### Giving the times

`--init` is the GFS start time. GFS runs start at **00, 06, 12 or 18 UTC** only.

Two ways to write a time, both accepted everywhere:

| Format | Example | Note |
|---|---|---|
| `YYYYMMDDHH` | `2024090712` | short |
| `YYYY-MM-DD_HH:MM:SS` | `2024-09-07_12:00:00` | the same as in `namelist.wps`, so you can copy it |

Then say how far to download, in **one** of two ways:

```bash
wrfic get --init 2024090712 --hours 66                 # 66 hours after the start
wrfic get --init 2024090712 --end 2024091006           # until 2024-09-10 06 UTC
```

Copying straight from `namelist.wps` works too:

```bash
wrfic get --init "2024-09-07_12:00:00" --end "2024-09-10_06:00:00"
```

Your WRF start time should be the GFS start time (`--init`), and your WRF end time should be `--end`.

### All options

| Option | What it does | Default |
|---|---|---|
| `--init TIME` | GFS start time | required |
| `--hours N` | how many hours to download, up to 240 | use this or `--end` |
| `--end TIME` | last time to download | use this or `--hours` |
| `--step 3` or `--step 6` | hours between files. `6` downloads half as many files | `3` |
| `--out FOLDER` | where to save | a new folder `gfs_YYYYMMDDHH` where you are |
| `--source NAME` | `auto`, `aws`, `gdex` or `nomads` | `auto` |
| `--workers N` | how many files download at the same time (1 to 8) | `2` |
| `--patient` | if a server is busy, keep trying gently for up to an hour per file | |
| `--dry-run` | only show which files exist and their total size | |
| `--urls-only` | only print the download links | |

### More examples

```bash
# Save into a folder of your choice
wrfic get --init 2024090712 --hours 66 --out ~/wrf_data/event3

# 6-hourly boundary data (use interval_seconds = 21600 in WPS)
wrfic get --init 2024090712 --hours 66 --step 6

# Slow or unstable internet: one file at a time
wrfic get --init 2024090712 --hours 66 --workers 1

# Fast internet: four at a time
wrfic get --init 2024090712 --hours 66 --workers 4
```

### Check before you download

Each file is about 0.5 GB. To see how much a run needs **without downloading anything**:

```bash
wrfic get --init 2024090712 --hours 66 --dry-run
```

It lists every file, the archive that has it, its size and the total.

### What you see while it downloads

```
  done  gfs.0p25.2025071400.f003.grib2   515.9 MB  from AWS
  done  gfs.0p25.2025071400.f000.grib2   481.6 MB  from AWS
  2/9 files done | 1.8 GB received | 6.8 MB/s
```

With more than one worker, files can finish out of order. That is normal.

At the end it prints a summary and **what to do next in WPS** (see section 4).

### Stopping and continuing

Press **Ctrl + C** to stop at any time. Then run **exactly the same command again**:

- finished files are skipped,
- unfinished files continue from where they stopped, they don't start over.

The same happens after a network drop or a power cut. If a file fails 3 times, wrfic tries the next archive.
If something still fails, the summary lists it, and running the command again retries only those files.

---

## 2. The files you get

All files go into one folder (default `gfs_YYYYMMDDHH`) with one naming pattern, whichever archive they came from:

```
gfs.0p25.2024090712.f000.grib2
gfs.0p25.2024090712.f003.grib2
...
```

`2024090712` is the GFS start time, `f003` is the forecast hour.

While downloading you may also see `NAME.grib2.part` files. These are unfinished. Don't use or delete them;
wrfic needs them to continue.

The folder also has a hidden file `.wrfic.json`, which records where each file came from. Leave it there.
It is hidden, so `link_grib.csh folder/*` doesn't pick it up.

### How wrfic decides a file is complete

A file gets its final `.grib2` name only when:

1. its size is **exactly** the size the server reported, byte for byte, and
2. it is a **whole GRIB file**: every message inside starts with `GRIB` and ends with `7777`, and the messages
   add up exactly to the file size.

So a file with the `.grib2` name is complete. A cut-off file or a server error page never gets that name.

---

## 3. Datasets: GFS or FNL

Choose with `--dataset`. Without it, wrfic downloads GFS.

| Dataset (`--dataset`) | What it is | Files | From | Archive |
|---|---|---|---|---|
| `gfs` (default) | GFS 0.25° forecasts: one run, f000 to the end time | every 3 or 6 h, ~0.5 GB each | 2015-01-15 | NOAA on AWS, NCAR GDEX, NOAA NOMADS |
| `fnl` | GDAS/FNL 0.25° analyses | every 6 h, 0.2–0.5 GB each | 2015-07-08 | NOAA on AWS (2021 on), NCAR GDEX (d083003), NOAA NOMADS (last ~10 days) |
| `fnl-1deg` | FNL 1° analyses | every 6 h, ~40 MB each | 2007-12-06 | NOAA on AWS (2021 on), NCAR GDEX (d083002), NOAA NOMADS (last ~10 days) |

```bash
# FNL 0.25° analyses every 6 hours, from 2024-09-07 12 UTC for 66 hours (12 files)
wrfic get --dataset fnl --init 2024090712 --hours 66

# FNL 1°, giving the end time instead
wrfic get --dataset fnl-1deg --init 2024090712 --end 2024091006
```

- **GFS** is one forecast run: every file comes from the run that started at `--init`.
- **FNL** is a series of analyses: each file is the best estimate of the atmosphere at its own time. Many
  hindcast (past-event) studies use FNL for this reason.
- FNL analyses are 6-hourly, so `--step` is always 6 for FNL (`interval_seconds = 21600` in WPS). With
  `--step 3`, wrfic stops and tells you.
- FNL files keep NCAR's own names (`gdas1.fnl0p25.2024090712.f00.grib2`, `fnl_20240907_12_00.grib2`).
  The default folders are `fnl_YYYYMMDDHH` and `fnl1deg_YYYYMMDDHH`.
- All three datasets use `Vtable.GFS`. wrfic prints the right `link_grib.csh` line for each.
- **Where FNL comes from:** NCAR's FNL files are byte-for-byte the same as NCEP's GDAS analysis files
  (`gdas.tHHz.pgrb2.0p25.f000` and `.1p00.f000`), which NOAA also keeps on AWS. So for 2021 onward wrfic takes
  the faster AWS copy, with NCAR GDEX as backup; before 2021 it uses GDEX; for the last ~10 days NOMADS is a
  last resort. Files are always saved under NCAR's FNL names, whichever archive they came from.
  `--source aws`, `--source gdex` or `--source nomads` force one archive.

---

## 4. Where the GFS data comes from

With the default `--source auto`, wrfic picks the archive by the date of the run and falls back to the next
one if a file is missing:

| GFS run date | Archives tried, in order |
|---|---|
| 2021 to today | NOAA on AWS, then NCAR GDEX (and NOAA NOMADS for runs from the last ~10 days) |
| 2015-01-15 to 2020 | NCAR GDEX |
| before 2015-01-15 | not available in GFS 0.25° |

The summary tells you which archive each file came from.

To force one archive, use `--source aws`, `--source gdex` or `--source nomads`. If that archive doesn't cover
your date, wrfic tells you instead of quietly switching. NOMADS always downloads one file at a time, because it
blocks users who send too many requests.

---

## 5. When a server is busy

Sometimes an archive is overloaded or limits how often you may ask. wrfic then shows lines like:

```
  wait  gdas1.fnl0p25.2024090800.f00.grib2  GDEX server is busy (error 503); trying again in 30 s (1/3)
```

What wrfic does by itself:

- **Slows down for that archive.** It downloads one file at a time from it, and all downloads pause together,
  so the server gets fewer requests. It returns to normal speed after a few successful downloads. From NCAR GDEX
  it never downloads more than 2 files at a time anyway.
- **Waits longer:** 30 s, 60 s and 2 min (or as long as the server asks, at most 5 min) before giving up on that
  archive and trying the next one.
- **Asks you once** if the server is still busy after the second wait:

```
  GDEX is very busy (errors 502, 503). Switch to patient mode?
  Patient mode asks the server much less often, so each file can take up to an hour.
  Switch? [y/N] (continuing normally in 60 s):
```

  Type `y` to switch for the rest of the download. With `n`, Enter or no answer within 60 s, wrfic continues
  normally. When nobody can answer (a script, a cluster job, output sent to a file), wrfic doesn't ask: it
  prints a tip instead.
- **Explains at the end** if a server stayed busy the whole time, and suggests what to do.

To start in patient mode straight away, for example for an overnight download, add `--patient`:

```bash
wrfic get --dataset fnl --init 2024090712 --hours 66 --patient
```

wrfic then keeps trying gently for up to an hour per file: one file at a time from a busy server, waiting
1, 2, 4 and 8 minutes, then every 15 minutes.

---

## 6. After downloading: running WPS

At the end wrfic prints the next steps for your run, for example:

```
Next, in your WPS folder:
  ./link_grib.csh /home/you/gfs_2024090712/gfs.0p25.2024090712.f*
  ln -sf ungrib/Variable_Tables/Vtable.GFS Vtable
In namelist.wps (&share), for every domain:
  start_date = '2024-09-07_12:00:00',
  end_date   = '2024-09-10_06:00:00',
  interval_seconds = 10800
```

Copy these into your WPS folder and `namelist.wps`, then run `ungrib.exe` and `metgrid.exe` as usual.
`interval_seconds` is 10800 for `--step 3` and 21600 for `--step 6`.

---

## 7. Checking files you already have: `wrfic verify`

```bash
wrfic verify ./gfs_2024090712
```

For every GFS or FNL file in the folder (`gfs.0p25.*`, `gdas1.fnl0p25.*`, `fnl_*`), it checks:

- the GRIB structure (is the file whole?), and
- the size against the server's size for the same file (needs internet).

It also reports **missing forecast hours** (for example f000, f003, f009: f006 is missing) and unfinished
`.part` files.

```
  ok   gfs.0p25.2024090712.f000.grib2   481.6 MB  same size as on AWS
  BAD  gfs.0p25.2024090712.f012.grib2   201.0 MB  cut off: message 312 needs ... bytes
```

Without internet, check the structure only:

```bash
wrfic verify ./gfs_2024090712 --offline
```

**To fix BAD or missing files**, run the `wrfic get` command for that run with `--out` pointing at the folder.
It keeps the good files and redoes only the bad and missing ones.

This also works on folders downloaded with other scripts, as long as the files are named
`gfs.0p25.YYYYMMDDHH.fFFF.grib2`.

---

## 8. Download links only: `--urls-only`

```bash
wrfic get --init 2024090712 --hours 66 --urls-only
```

This prints one link per file and downloads nothing. It is useful if you want your own download tool, for
example:

```bash
wrfic get --init 2024090712 --hours 66 --urls-only > links.txt
wget -c -i links.txt
```

Files downloaded this way keep the archive's own names (without the date) and are **not checked**.
Run `wrfic get` normally whenever you can.

---

## 9. Tab completion

Turn it on once:

```bash
wrfic completion --install
```

Then open a new terminal. Now press **Tab** to complete commands, options and values:

```
wrfic g<Tab>                  →  wrfic get
wrfic get --so<Tab>           →  wrfic get --source
wrfic get --source <Tab><Tab> →  auto  aws  gdex  nomads
wrfic get --init <Tab><Tab>   →  the 8 most recent GFS runs, e.g. 2026122412  2026122406 ...
wrfic get --dataset <Tab><Tab> →  gfs  fnl  fnl-1deg
wrfic verify <Tab><Tab>       →  your folders
```

If you installed wrfic from the `.deb` file, Tab completion is already on; there is nothing to do.
To turn it off: `wrfic completion --uninstall`.

---

## 10. Limits of this version

- GFS 0.25° and FNL (0.25° and 1°). ERA5 is planned.
- Forecast hours up to 240, every 3 or 6 hours.
- Runs from 2015-01-15 onward.
- Downloads the full global files with all variables (about 0.5 GB each). Downloading only your region or the
  fields WRF needs is planned.

## 11. Exit codes (for scripts)

| Code | Meaning |
|---|---|
| `0` | everything complete |
| `1` | some files missing or failed (or, for `verify`, bad or missing files found) |
| `2` | a mistake in the command, explained in the message |
| `130` | stopped with Ctrl + C |

## Problems and ideas

Open an issue at https://github.com/ArnobSen85/wrfic/issues and paste the full command and its output.
