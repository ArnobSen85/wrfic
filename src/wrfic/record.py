"""A small record, kept in each download folder, of where every file came from and its size.

It is saved as '.wrfic.json'. The leading dot hides it, so `link_grib.csh folder/*` never picks it up.
`wrfic verify` uses it to ask the same server for the same file's size later.
"""
from __future__ import annotations

import json
import os
import threading
from pathlib import Path

from . import __version__

NAME = ".wrfic.json"


class Record:
    def __init__(self, folder):
        self.path = Path(folder) / NAME
        self._lock = threading.Lock()
        self.files = {}
        try:
            data = json.loads(self.path.read_text())
            if isinstance(data.get("files"), dict):
                self.files = data["files"]
        except (OSError, ValueError):
            pass  # no record yet, or an unreadable one: start fresh

    def get(self, name: str):
        return self.files.get(name)

    def add(self, name: str, source: str, url: str, size: int):
        with self._lock:
            self.files[name] = {"source": source, "url": url, "size": size}
            tmp = self.path.with_name(NAME + ".tmp")
            tmp.write_text(json.dumps({"tool": "wrfic", "version": __version__, "files": self.files},
                                      indent=1, sort_keys=True))
            os.replace(tmp, self.path)
