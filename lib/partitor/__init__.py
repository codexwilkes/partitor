# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Nathan Wilkes and partitor contributors
"""partitor engine package.

The package is the engine (docs/DESIGN.md §12); `lib/partitor-engine` only
starts it. This file holds only `VERSION`. It must stay free of imports:
every start of the engine reads it.
"""

VERSION = "0.51.0"
