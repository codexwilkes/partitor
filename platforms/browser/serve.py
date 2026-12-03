#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Nathan Wilkes and partitor contributors
"""Serve the built browser version (dist/) on this computer only, for tests (README.md here).

    python3 platforms/browser/serve.py [--dir DIR] [--port N]

It listens on 127.0.0.1 and sends the headers of DIR/_headers (written by build-browser.py),
so the page gets the same cross-origin isolation as on the host. It is a test tool: the browser
version itself needs no server program, only static files."""
from __future__ import annotations

import argparse
import functools
import http.server
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
TYPES = {".wasm": "application/wasm", ".mjs": "text/javascript", ".js": "text/javascript",
         ".whl": "application/zip", ".zip": "application/zip", ".traineddata": "application/octet-stream"}


def parse_headers(text: str) -> dict[str, str]:
    """parse_headers -> the headers of the rule '/*' of a _headers file (Cloudflare Pages format:
    a path line, then indented 'Name: value' lines)."""
    found: dict[str, str] = {}
    rule = None
    for line in text.splitlines():
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        if not line[0].isspace():
            rule = line.strip()
        elif rule == "/*" and ":" in line:
            name, value = line.split(":", 1)
            found[name.strip()] = value.strip()
    return found


def make_handler(directory: Path, headers: dict[str, str]):
    """make_handler -> a request handler class for directory that adds headers to every answer."""
    class Handler(http.server.SimpleHTTPRequestHandler):
        extensions_map = {**http.server.SimpleHTTPRequestHandler.extensions_map, **TYPES}

        def end_headers(self):
            for k, v in headers.items():
                self.send_header(k, v)
            self.send_header("Cache-Control", "no-store")
            super().end_headers()

        def log_message(self, *args):
            pass
    return functools.partial(Handler, directory=str(directory))


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Serve dist/ on 127.0.0.1 with the headers of _headers")
    ap.add_argument("--dir", default=str(HERE / "dist"), help="folder to serve (default: platforms/browser/dist)")
    ap.add_argument("--port", type=int, default=8765, help="port (default 8765; 0: a free port)")
    a = ap.parse_args(argv)
    d = Path(a.dir)
    try:
        headers = parse_headers((d / "_headers").read_text(encoding="utf-8"))
    except OSError:
        print(f"serve: {d / '_headers'} not found; run build-browser.py first", file=sys.stderr)
        return 1
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", a.port), make_handler(d, headers))
    print(f"serve: http://127.0.0.1:{srv.server_address[1]}/dev.html (Ctrl-C stops)", flush=True)
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        srv.server_close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
