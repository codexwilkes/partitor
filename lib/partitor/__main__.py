# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Nathan Wilkes
"""python -m partitor: the same entry point as lib/partitor-engine (PYTHONPATH must hold lib/)."""
import os
import sys

os.environ.setdefault("OPENBLAS_NUM_THREADS", "1")       # before numpy, as in lib/partitor-engine
from partitor.cli_main import main  # noqa: E402

if __name__ == "__main__":
    sys.exit(main())
