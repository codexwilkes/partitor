# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Nathan Wilkes
"""Entry point of partitor on Windows: install the Windows hooks, then run the normal CLI.

From a source tree:  set PYTHONPATH=lib;platforms\\windows  then  py -3.12 -m partitor_windows
partitor.exe (build-windows.py) starts here too."""
import os
import sys

os.environ.setdefault("OPENBLAS_NUM_THREADS", "1")       # before numpy, as in lib/partitor-engine
from partitor import cli_main, hooks  # noqa: E402
from partitor_windows import pack  # noqa: E402


def main() -> int:
    hooks.install(pack)
    return cli_main.main()


if __name__ == "__main__":
    sys.exit(main())
