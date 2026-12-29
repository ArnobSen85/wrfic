"""Test helpers: fake GRIB files and a small local web server that behaves like the archives."""
import http.server
import os
import threading


def grib_message(payload_len: int, fill: int = 1) -> bytes:
    length = 16 + payload_len + 4
    return b"GRIB" + b"\x00\x00" + bytes([0, 2]) + length.to_bytes(8, "big") + bytes([fill]) * payload_len + b"7777"


def grib_file(n_messages: int = 3, payload_len: int = 50_000) -> bytes:
    return b"".join(grib_message(payload_len, i + 1) for i in range(n_messages))


class FakeArchive:
    """Serves self.files {path: bytes}. Supports HEAD and Range. Can drop a connection partway."""

    def __init__(self):
        self.files = {}
        self.drop_once = set()   # paths whose first GET is cut off halfway
        self.requests = []       # (method, path, Range header)
        self.busy = {}           # path -> list of error codes to answer with first, e.g. [503, 429]
        archive = self

        class Handler(http.server.BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def _serve(self, body_wanted):
                archive.requests.append((self.command, self.path, self.headers.get("Range")))
                codes = archive.busy.get(self.path)
                if codes:
                    code = codes.pop(0)
                    self.send_response(code)
                    if code == 429:
                        self.send_header("Retry-After", "0")
                    self.send_header("Content-Length", "0")
                    self.end_headers()
                    return
                data = archive.files.get(self.path)
                if data is None:
                    self.send_response(404)
                    self.send_header("Content-Length", "0")
                    self.end_headers()
                    return
                start, status = 0, 200
                rng = self.headers.get("Range")
                if rng:
                    start = int(rng.split("=")[1].split("-")[0])
                    if start >= len(data):
                        self.send_response(416)
                        self.send_header("Content-Length", "0")
                        self.end_headers()
                        return
                    status = 206
                body = data[start:]
                self.send_response(status)
                self.send_header("Content-Length", str(len(body)))
                if status == 206:
                    self.send_header("Content-Range", f"bytes {start}-{len(data) - 1}/{len(data)}")
                self.end_headers()
                if not body_wanted:
                    return
                if self.path in archive.drop_once:
                    archive.drop_once.discard(self.path)
                    self.wfile.write(body[: len(body) // 2])
                    self.wfile.flush()
                    self.close_connection = True
                    return
                self.wfile.write(body)

            def do_GET(self):
                self._serve(True)

            def do_HEAD(self):
                self._serve(False)

        self.server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.url = f"http://127.0.0.1:{self.server.server_address[1]}"
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def close(self):
        self.server.shutdown()
        self.server.server_close()
