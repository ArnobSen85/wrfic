"""Downloading files: resume, retries, several files at once, and the completeness checks.

A file is downloaded to NAME.part. It gets its real name only when
  1. its size in bytes equals the size the server reported, and
  2. the GRIB check (see grib.py) passes.
If the download stops for any reason, the .part file stays and the next run continues from it.
"""
from __future__ import annotations

import http.client
import os
import queue
import re
import select
import shutil
import sys
import threading
import time
import urllib.error
import urllib.request
from dataclasses import dataclass, field
from pathlib import Path

from . import __version__, grib
from .record import Record
from .sources import SOURCES

USER_AGENT = f"wrfic/{__version__} (+https://github.com/ArnobSen85/wrfic)"
TIMEOUT = 60            # seconds without data before a connection counts as dropped
CHUNK = 1024 * 1024     # read 1 MB at a time
ATTEMPTS = 3            # tries per link before moving to the next archive
BUSY = {429, 502, 503, 504}  # server codes meaning "busy or limiting requests: try again later"
BUSY_ATTEMPTS = 4       # tries per link when the server says it is busy
MAX_RETRY_AFTER = 300   # never wait longer than this, whatever the server asks
PATIENT_WAITS = (60, 120, 240, 480, 900)  # --patient: growing waits, then every 15 min
PATIENT_LIMIT = 3600    # --patient: keep trying a busy server for up to an hour per file
MISSING = {403, 404, 410}  # server codes meaning "this file is not here"
NETWORK_ERRORS = (OSError, http.client.HTTPException)


class Missing(Exception):
    """The file is not on this server."""


class Stopped(Exception):
    """The user pressed Ctrl+C."""


def human(n: int) -> str:
    size = float(n)
    for unit in ("B", "KB", "MB", "GB"):
        if size < 1024 or unit == "GB":
            return f"{size:.0f} {unit}" if unit == "B" else f"{size:.1f} {unit}"
        size /= 1024
    return f"{n} B"


def short(err: Exception) -> str:
    if isinstance(err, urllib.error.HTTPError):
        if err.code == 429:
            return "server is limiting requests (error 429)"
        if err.code in BUSY:
            return f"server is busy (error {err.code})"
        return f"server error {err.code}"
    if isinstance(err, urllib.error.URLError):
        return f"connection problem ({err.reason})"
    return str(err) or type(err).__name__


def busy_wait(err: Exception, attempt: int, waits: tuple):
    """Seconds to wait if err means the server is busy; None if it doesn't."""
    if not (isinstance(err, urllib.error.HTTPError) and err.code in BUSY):
        return None
    asked = (err.headers or {}).get("Retry-After", "") if hasattr(err, "headers") else ""
    if asked and asked.strip().isdigit():
        return min(int(asked), MAX_RETRY_AFTER)
    return waits[min(attempt - 1, len(waits) - 1)]


# ---------------------------------------------------------------- talking to servers

def _request(url: str, method: str = "GET", headers: dict | None = None):
    req = urllib.request.Request(url, method=method, headers={"User-Agent": USER_AGENT, **(headers or {})})
    return urllib.request.urlopen(req, timeout=TIMEOUT)


_RANGE = re.compile(r"bytes (\d+)-(\d+)/(\d+|\*)")


def _size_from_headers(headers) -> int:
    m = _RANGE.match(headers.get("Content-Range", "") or "")
    if m:
        return int(m.group(3)) if m.group(3) != "*" else -1
    n = headers.get("Content-Length")
    return int(n) if n and n.isdigit() else -1


def remote_size(url: str):
    """Size the server reports for url: an int (-1 if it doesn't say), or None if the file isn't there."""
    try:
        with _request(url, "HEAD") as r:
            return _size_from_headers(r.headers)
    except urllib.error.HTTPError as e:
        if e.code in MISSING:
            return None
        if e.code not in (405, 501):  # 405/501: this server doesn't answer HEAD, so ask for 1 byte instead
            raise
    try:
        with _request(url, headers={"Range": "bytes=0-0"}) as r:
            return _size_from_headers(r.headers)
    except urllib.error.HTTPError as e:
        if e.code in MISSING:
            return None
        raise


def find_remote(cands: list):
    """First (archive, url, size) that exists, and notes about the ones that didn't work."""
    notes = []
    for source, url in cands:
        label = SOURCES[source].label if source in SOURCES else source
        try:
            size = remote_size(url)
        except NETWORK_ERRORS as e:
            notes.append(f"{label}: {short(e)}")
            continue
        if size is None:
            notes.append(f"{label}: not there")
            continue
        return (source, url, size), notes
    return None, notes


# ---------------------------------------------------------------- progress display

class Console:
    """Prints one line per finished file, plus a live status line when run in a terminal."""

    def __init__(self, total_files: int):
        self.total = total_files
        self.done = 0
        self.received = 0
        self.t0 = time.monotonic()
        self.live = sys.stdout.isatty()
        self._lock = threading.Lock()
        self._shown = False
        self._quit = threading.Event()
        self._thread = None
        self.active = {}  # file key -> [bytes on disk, full size or -1], for files downloading now
        self.labels = {}  # file key -> short label
        self.paused = False  # True while wrfic asks the user something
        self._held = []      # messages from other downloads while a question is open

    def begin(self, key: str, have: int, total: int):
        with self._lock:
            self.active[key] = [have, total]

    def end(self, key: str):
        with self._lock:
            self.active.pop(key, None)

    def add_bytes(self, n: int, key: str = ""):
        with self._lock:
            self.received += n
            if key in self.active:
                self.active[key][0] += n

    def _active_text(self) -> str:
        parts = []
        width = 20 if len(self.active) == 1 else 10  # one file: a longer bar (5% per block)
        for key in sorted(self.active):
            have, total = self.active[key]
            label = self.labels.get(key, key)
            if total > 0:
                pct = min(100 * have // total, 100)
                filled = pct * width // 100
                parts.append(f"{label} {pct:3d}% [{'█' * filled}{'░' * (width - filled)}]")
            else:
                parts.append(f"{label} {human(have)}")
        return "  ".join(parts)

    def file_finished(self):
        with self._lock:
            self.done += 1

    def pause(self):
        with self._lock:
            self.paused = True
            if self._shown:
                sys.stdout.write("\r\033[K")
                self._shown = False

    def resume(self):
        with self._lock:
            self.paused, held, self._held = False, self._held, []
        for text in held:
            self.say(text)

    def say(self, text: str):
        with self._lock:
            if self.paused:  # a question is waiting for an answer: show this after it
                self._held.append(text)
                return
            if self._shown:
                sys.stdout.write("\r\033[K")
                self._shown = False
            print(text, flush=True)

    def _status(self):
        if self.paused:
            return
        with self._lock:
            secs = max(time.monotonic() - self.t0, 0.001)
            active = self._active_text()
            line = (f"  {self.done}/{self.total} files done | {active + ' | ' if active else ''}"
                    f"{human(self.received / secs)}/s")
            width = shutil.get_terminal_size((100, 20)).columns
            if len(line) >= width:  # a wrapped line can't be redrawn in place, so shorten it
                line = line[: max(width - 2, 10)] + "…"
            sys.stdout.write("\r\033[K" + line)
            sys.stdout.flush()
            self._shown = True

    def start(self):
        if not self.live:
            return

        def loop():
            while not self._quit.wait(1.0):
                self._status()
        self._thread = threading.Thread(target=loop, daemon=True)
        self._thread.start()

    def stop(self):
        self._quit.set()
        if self._thread:
            self._thread.join(2)
        with self._lock:
            if self._shown:
                sys.stdout.write("\r\033[K")
                sys.stdout.flush()
                self._shown = False


# ---------------------------------------------------------------- one file

@dataclass
class Job:
    fhr: int
    name: str
    cands: list  # [(archive, url), ...] in the order to try
    label: str = ""  # short name for progress lines, e.g. f006 or 09-07 12Z


@dataclass
class Result:
    name: str
    status: str   # "done", "have" (already complete) or "failed"
    source: str = ""
    size: int = 0
    reason: str = ""
    busy: dict = field(default_factory=dict)  # archive label -> set of busy error codes, when only busy errors happened


@dataclass
class Context:
    record: Record
    console: Console
    stop: threading.Event = field(default_factory=threading.Event)
    waits: tuple = (5, 15, 30)  # seconds to wait before retry 1, 2, 3
    busy_waits: tuple = (30, 60, 120)  # longer waits when the server says it is busy
    patient: bool = False  # --patient: keep trying busy servers gently for up to an hour per file
    limits: dict = field(default_factory=dict)  # archive name -> Semaphore
    ask: bool = None  # offer patient mode when a server is very busy (None: only if someone can answer)
    ask_timeout: int = 60
    gates: dict = field(default_factory=dict)  # archive name -> Gate
    _gates_lock: threading.Lock = field(default_factory=threading.Lock)
    _asked: bool = False

    def gate(self, source: str) -> "Gate":
        with self._gates_lock:
            if source not in self.gates:
                self.gates[source] = Gate()
            return self.gates[source]


SLOW_RECOVERY = 3  # successful downloads in a row before a slowed-down archive returns to normal speed


@dataclass
class Gate:
    """Shared state for one archive: when it says it is busy, every worker slows down together."""
    lock: threading.Lock = field(default_factory=threading.Lock)
    one_at_a_time: threading.Semaphore = field(default_factory=lambda: threading.Semaphore(1))
    slow: bool = False
    cool_until: float = 0.0  # time.monotonic() before which nobody asks this archive again
    ok_streak: int = 0
    announced: bool = False

    def wait_turn(self, stop: threading.Event):
        """Wait until the shared cool-down is over. Returns False if the user pressed Ctrl+C."""
        while True:
            left = self.cool_until - time.monotonic()
            if left <= 0:
                return True
            if stop.wait(min(left, 1.0)):
                return False

    def busy(self, wait: float) -> bool:
        """The archive said it is busy: slow down and cool off. Returns True the first time."""
        with self.lock:
            first = not self.slow
            self.slow, self.ok_streak = True, 0
            self.cool_until = max(self.cool_until, time.monotonic() + wait)
            return first

    def success(self) -> bool:
        """A download from this archive worked. Returns True when it goes back to normal speed."""
        with self.lock:
            if not self.slow:
                return False
            self.ok_streak += 1
            if self.ok_streak >= SLOW_RECOVERY:
                self.slow, self.ok_streak = False, 0
                return True
            return False


def offer_patient(ctx: Context, label: str, codes: set) -> bool:
    """Ask once per run whether to switch to patient mode. Returns True if it is (now) on."""
    with ctx._gates_lock:
        if ctx.patient or ctx._asked:
            return ctx.patient
        ctx._asked = True
    errors = ", ".join(str(c) for c in sorted(codes))
    can_ask = ctx.ask if ctx.ask is not None else (sys.stdin.isatty() and sys.stdout.isatty())
    if not can_ask:
        ctx.console.say(f"  Tip: {label} is very busy (errors {errors}). For long downloads, run with --patient "
                        "to keep trying for up to an hour per file.")
        return False
    ctx.console.pause()
    try:
        print(f"\n  {label} is very busy (errors {errors}). Switch to patient mode?\n"
              "  Patient mode asks the server much less often, so each file can take up to an hour.")
        sys.stdout.write(f"  Switch? [y/N] (continuing normally in {ctx.ask_timeout} s): ")
        sys.stdout.flush()
        answer, deadline = "", time.monotonic() + ctx.ask_timeout
        while time.monotonic() < deadline and not ctx.stop.is_set():
            ready, _, _ = select.select([sys.stdin], [], [], 0.5)
            if ready:
                answer = sys.stdin.readline().strip().lower()
                break
        else:
            print()
        if answer in ("y", "yes"):
            ctx.patient = True
            print("  Patient mode on: one file at a time, waiting 1, 2, 4, 8, then 15 min between tries "
                  "(up to 1 hour per file).\n", flush=True)
        else:
            print("  Continuing normally.\n", flush=True)
    finally:
        ctx.console.resume()
    return ctx.patient


def _fetch(url: str, part: Path, ctx: Context, _again: bool = False) -> int:
    """Download url into part, continuing from what part already holds. Returns the full size (-1 if unknown)."""
    have = part.stat().st_size if part.exists() else 0
    headers = {"Range": f"bytes={have}-"} if have else {}
    try:
        resp = _request(url, headers=headers)
    except urllib.error.HTTPError as e:
        e.close()
        if e.code in MISSING:
            raise Missing() from None
        if e.code == 416 and have and not _again:  # we already hold everything, or more than the server has
            total = remote_size(url)
            if total is None:
                raise Missing() from None
            if total == have:
                return total
            part.unlink()
            return _fetch(url, part, ctx, _again=True)
        raise
    with resp:
        total = _size_from_headers(resp.headers)
        if resp.status == 206:
            m = _RANGE.match(resp.headers.get("Content-Range", "") or "")
            if not m or int(m.group(1)) != have:  # server answered with a different piece: start over
                resp.close()
                part.unlink()
                if _again:
                    raise http.client.HTTPException("server sent the wrong part of the file")
                return _fetch(url, part, ctx, _again=True)
            mode = "ab"
        else:
            mode = "wb"  # server sent the whole file: start from zero
        key = part.name
        ctx.console.begin(key, have if mode == "ab" else 0, total)
        try:
            with open(part, mode) as f:
                while True:
                    if ctx.stop.is_set():
                        raise Stopped()
                    chunk = resp.read(CHUNK)
                    if not chunk:
                        break
                    f.write(chunk)
                    ctx.console.add_bytes(len(chunk), key)
        finally:
            ctx.console.end(key)
    return total


def _already_complete(final: Path, job: Job, ctx: Context):
    """If final is already a complete file, return its Result; otherwise None (it will be redone)."""
    ok, _ = grib.check(final)
    size = final.stat().st_size
    entry = ctx.record.get(job.name)
    if ok and entry and entry.get("size") == size:
        src = entry.get("source")
        return Result(job.name, "have", SOURCES[src].label if src in SOURCES else "", size)
    if ok and not entry:  # a file from before wrfic: compare its size with the server's
        found, _ = find_remote(job.cands)
        if found is None:
            return Result(job.name, "have", "", size, "size not confirmed: no server answered")
        source, url, remote = found
        if remote in (size, -1):
            ctx.record.add(job.name, source, url, size)
            return Result(job.name, "have", SOURCES[source].label, size)
    return None


def download_file(job: Job, out: Path, ctx: Context) -> Result:
    try:
        return _download_file(job, out, ctx)
    except Stopped:
        raise
    except Exception as e:  # a bug, a full disk, a permission problem...: report it, keep going with other files
        return Result(job.name, "failed", reason=f"unexpected problem: {e!r}")
    finally:
        ctx.console.file_finished()


def _download_file(job: Job, out: Path, ctx: Context) -> Result:
    final = out / job.name
    part = out / (job.name + ".part")
    ctx.console.labels[part.name] = job.label or job.name

    if final.exists():
        res = _already_complete(final, job, ctx)
        if res:
            note = f"  ({res.reason})" if res.reason else ""
            ctx.console.say(f"  have  {job.name}  {human(res.size):>9}  already complete{note}")
            return res
        if part.exists():
            part.unlink()
        kept = final.stat().st_size
        os.replace(final, part)  # incomplete or damaged: continue or redo it as a .part
        ctx.console.say(f"  redo  {job.name}  the existing file is incomplete or damaged; "
                        f"continuing from {human(kept)}")

    notes = []
    busy, other_trouble = {}, False
    for source, url in job.cands:
        label = SOURCES[source].label
        gate = ctx.gate(source)
        waited, busy_tries = 0, 0
        missing = False
        attempt, limit = 0, ATTEMPTS
        while attempt < limit:
            attempt += 1
            if ctx.stop.is_set() or not gate.wait_turn(ctx.stop):
                raise Stopped()
            # a busy archive gets one download at a time from everyone; otherwise its usual limit, if any
            sem = gate.one_at_a_time if (gate.slow or (ctx.patient and source in ctx.limits)) else ctx.limits.get(source)
            try:
                if sem:
                    with sem:
                        if not gate.wait_turn(ctx.stop):
                            raise Stopped()
                        total = _fetch(url, part, ctx)
                else:
                    total = _fetch(url, part, ctx)
            except Missing:
                missing = True
                break
            except NETWORK_ERRORS as e:
                notes.append(f"{label}: {short(e)}")
                busy_err = isinstance(e, urllib.error.HTTPError) and e.code in BUSY
                if busy_err:
                    busy_tries += 1
                    busy.setdefault(label, set()).add(e.code)
                    if busy_tries == 2 and not ctx.patient:  # very busy: offer patient mode, once per run
                        offer_patient(ctx, label, busy[label])
                    wait = busy_wait(e, busy_tries, PATIENT_WAITS if ctx.patient else ctx.busy_waits)
                    if ctx.patient:  # keep going until an hour of waiting is used up
                        limit = attempt + 1 if waited + wait <= PATIENT_LIMIT else attempt
                    else:
                        limit = attempt - busy_tries + BUSY_ATTEMPTS  # a busy server gets more patience
                    if attempt < limit and gate.busy(wait) and not gate.announced:
                        gate.announced = True
                        ctx.console.say(f"  {label} is busy: slowing down (one file at a time, pausing between tries).")
                else:
                    other_trouble = True
                    wait = ctx.waits[min(attempt - 1, len(ctx.waits) - 1)]
                if attempt < limit:
                    waited += wait
                    when = f"{wait // 60} min" if wait >= 120 else f"{wait} s"
                    if ctx.patient and busy_err:
                        count = f"waited {waited // 60} of 60 min"
                    elif busy_err:
                        count = f"{busy_tries}/{BUSY_ATTEMPTS - 1}"
                    else:
                        count = f"{attempt}/{ATTEMPTS - 1}"
                    ctx.console.say(f"  wait  {job.name}  {label} {short(e)}; trying again in {when} ({count})")
                    if busy_err:
                        continue  # the shared cool-down does the waiting, for every worker together
                    if ctx.stop.wait(wait):
                        raise Stopped()
                continue

            # ---- the completeness checks
            have = part.stat().st_size if part.exists() else 0
            if total >= 0 and have != total:
                other_trouble = True
                notes.append(f"{label}: got {have} bytes, server says {total}")
                if have > total:
                    part.unlink()
                continue  # if short, the next attempt continues from where it stopped
            ok, why = grib.check(part)
            if not ok:
                other_trouble = True
                notes.append(f"{label}: {why}")
                part.unlink()
                continue
            os.replace(part, final)
            if gate.success():
                gate.announced = False
                ctx.console.say(f"  {label} is answering normally again: back to normal speed.")
            ctx.record.add(job.name, source, url, have)
            ctx.console.say(f"  done  {job.name}  {human(have):>9}  from {label}")
            return Result(job.name, "done", label, have)

        if missing:
            notes.append(f"{label}: not there")
        elif part.exists():
            part.unlink()  # don't mix pieces from two different servers

    labels = []
    for n, _ in job.cands:
        if SOURCES[n].label not in labels:
            labels.append(SOURCES[n].label)
    if all(n.endswith("not there") for n in notes):
        reason = "not found on " + ", ".join(labels)
    else:
        seen = []
        for n in notes:
            if n not in seen:
                seen.append(n)
        reason = "; ".join(seen[-3:])
    ctx.console.say(f"  FAIL  {job.name}  {reason}")
    only_busy = busy and not other_trouble and all(("busy" in n or "limiting" in n or n.endswith("not there"))
                                                    for n in notes)
    return Result(job.name, "failed", reason=reason, busy=busy if only_busy else {})


# ---------------------------------------------------------------- several at once

def run_parallel(items: list, func, workers: int, stop: threading.Event) -> list:
    """Run func on every item using up to `workers` threads. Ctrl+C sets `stop` and re-raises."""
    todo = queue.Queue()
    for it in items:
        todo.put(it)
    results, lock = [], threading.Lock()

    def worker():
        while not stop.is_set():
            try:
                it = todo.get_nowait()
            except queue.Empty:
                return
            try:
                r = func(it)
            except Stopped:
                return
            with lock:
                results.append(r)

    threads = [threading.Thread(target=worker, daemon=True) for _ in range(max(1, min(workers, len(items))))]
    for t in threads:
        t.start()
    try:
        while any(t.is_alive() for t in threads):
            for t in threads:
                t.join(0.2)
    except KeyboardInterrupt:
        stop.set()
        for t in threads:
            t.join(3)
        raise
    return results
