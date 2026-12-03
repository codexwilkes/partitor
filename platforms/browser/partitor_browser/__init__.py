# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Nathan Wilkes and partitor contributors
"""partitor_browser: the browser platform pack (experimental; platforms/browser/README.md).

The engine runs inside a web browser with Pyodide (Python built for WebAssembly), in a Web Worker
of a static page. The pack depends on the core package `partitor`; the core never imports it.
web/worker.js calls entry.run(...), which installs the hooks of `pack` and runs one command."""
