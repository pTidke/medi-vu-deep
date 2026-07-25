"""
Static file server that supports HTTP Range requests.

    python web/serve.py          # serves web/ on http://localhost:8080

Python's built-in http.server ignores the Range header and answers every request
with the entire file and a 200. PMTiles depends on ranges: it reads a small
header, then fetches individual tiles by byte offset. Against a rangeless server
each of those turns into a full download of the whole archive, the browser aborts
once it has what it needs, and the server logs BrokenPipeError on repeat. The map
stays blank.

This handler answers with 206 Partial Content and the correct Content-Range, so
a tile fetch transfers a few hundred bytes instead of ten megabytes.

Only needed for local development. Object stores and static hosts (S3, R2,
Cloudflare, Netlify, Vercel, GitHub Pages) all support ranges already, which is
the whole reason PMTiles can be served as a single file with no tile server.
"""
from __future__ import annotations

import argparse
import os
import re
import sys
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer

RANGE_RE = re.compile(r"bytes=(\d*)-(\d*)")


class RangeHandler(SimpleHTTPRequestHandler):
    """SimpleHTTPRequestHandler plus single-range support."""

    def end_headers(self):
        # Advertise range support so clients do not have to probe for it.
        self.send_header("Accept-Ranges", "bytes")
        self.send_header("Cache-Control", "no-cache")
        super().end_headers()

    def send_head(self):
        rng = self.headers.get("Range")
        if not rng:
            return super().send_head()

        m = RANGE_RE.fullmatch(rng.strip())
        if not m:
            return super().send_head()

        path = self.translate_path(self.path)
        if os.path.isdir(path):
            return super().send_head()

        try:
            f = open(path, "rb")
        except OSError:
            self.send_error(404, "File not found")
            return None

        size = os.fstat(f.fileno()).st_size
        start_s, end_s = m.group(1), m.group(2)

        if start_s == "":
            # suffix form: bytes=-N means the final N bytes
            length = int(end_s or 0)
            start = max(size - length, 0)
            end = size - 1
        else:
            start = int(start_s)
            end = int(end_s) if end_s else size - 1

        if start >= size:
            f.close()
            self.send_response(416)
            self.send_header("Content-Range", f"bytes */{size}")
            self.end_headers()
            return None

        end = min(end, size - 1)
        length = end - start + 1

        self.send_response(206)
        self.send_header("Content-Type", self.guess_type(path))
        self.send_header("Content-Range", f"bytes {start}-{end}/{size}")
        self.send_header("Content-Length", str(length))
        self.end_headers()

        f.seek(start)
        return _Slice(f, length)

    def log_message(self, fmt, *args):
        # Quieter than the default: one line per request, no broken-pipe noise.
        sys.stderr.write(f"{self.command} {self.path} -> {args[1]}\n")

    def handle_one_request(self):
        try:
            super().handle_one_request()
        except (BrokenPipeError, ConnectionResetError):
            # A client that got its bytes and moved on is not an error.
            self.close_connection = True


class _Slice:
    """File wrapper that stops after `length` bytes, for copyfile()."""

    def __init__(self, f, length):
        self._f = f
        self._left = length

    def read(self, n=-1):
        if self._left <= 0:
            return b""
        if n < 0 or n > self._left:
            n = self._left
        data = self._f.read(n)
        self._left -= len(data)
        return data

    def close(self):
        self._f.close()


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=8080)
    ap.add_argument("--dir", default=os.path.dirname(os.path.abspath(__file__)))
    args = ap.parse_args()

    handler = partial(RangeHandler, directory=args.dir)
    srv = ThreadingHTTPServer(("127.0.0.1", args.port), handler)
    print(f"serving {args.dir} with range support")
    print(f"  http://localhost:{args.port}")
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        print("\nstopped")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
