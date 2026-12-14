"""Checking that a GRIB file is whole.

A GRIB file is a chain of messages. Each message starts with the letters 'GRIB', says its own
length in its first 16 bytes, and ends with '7777'. Walking the chain from start to end catches
files that were cut off, files with junk at the end, and error pages saved under a .grib2 name.
Only the message headers are read, so even a 500 MB file is checked in a fraction of a second.
"""
from __future__ import annotations

import os


def check(path) -> tuple:
    """Return (True, 'N GRIB messages') or (False, reason)."""
    size = os.path.getsize(path)
    if size == 0:
        return False, "the file is empty"
    pos = count = 0
    with open(path, "rb") as f:
        while pos < size:
            f.seek(pos)
            head = f.read(16)
            if head[:4] != b"GRIB":
                if count == 0:
                    return False, "not a GRIB file (the server may have sent an error page)"
                return False, f"unexpected data after message {count} (at byte {pos})"
            if len(head) < 16:
                return False, f"cut off inside message {count + 1}"
            edition = head[7]
            if edition == 2:
                length = int.from_bytes(head[8:16], "big")
            elif edition == 1:
                length = int.from_bytes(head[4:7], "big")
            else:
                return False, f"message {count + 1} has an unknown GRIB edition ({edition})"
            if length < 20:
                return False, f"message {count + 1} has an impossible length ({length} bytes)"
            end = pos + length
            if end > size:
                return False, f"cut off: message {count + 1} needs {end} bytes but the file has {size}"
            f.seek(end - 4)
            if f.read(4) != b"7777":
                return False, f"message {count + 1} does not end with 7777"
            pos = end
            count += 1
    return True, f"{count} GRIB messages"
