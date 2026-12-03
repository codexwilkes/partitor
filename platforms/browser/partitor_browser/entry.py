# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Nathan Wilkes and partitor contributors
"""Entry point of partitor in the browser: web/worker.js calls run("new", "1") and so on.

run sets the environment of the browser, installs the hooks of the pack and runs one command of
the normal CLI (cli_main.main). It returns the exit code; it does not raise SystemExit, so the
worker can run the next command in the same Python."""
from __future__ import annotations

import os
import sys

from partitor import cli_main, hooks
from partitor_browser import pack


def run(*args: str) -> int:
    """run <command and its arguments> -> exit code. PARTITOR_JOBS is 1: Pyodide has os.fork, but
    a fork cannot work in WebAssembly, so the engine must not try one. PARTITOR_CACHE is 0 unless
    set: the stage cache would fill the browser's storage."""
    os.environ["PARTITOR_JOBS"] = "1"
    os.environ.setdefault("PARTITOR_CACHE", "0")
    hooks.install(pack)
    sys.argv = ["partitor", *args]
    try:
        rc = cli_main.main()
    except SystemExit as e:
        rc = e.code
    if rc is None:
        return 0
    return rc if isinstance(rc, int) else 1
