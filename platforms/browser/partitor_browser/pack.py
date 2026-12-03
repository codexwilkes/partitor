# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Nathan Wilkes and partitor contributors
"""The hooks of the browser pack (partitor.hooks, DESIGN.md §12.6). Browser code lives only here.

The pack runs in Pyodide, in the Web Worker of web/worker.js. JavaScript values come through the
module `js` of Pyodide (the worker's global scope): `partitorOcr` and `partitorOcrVersion`, which
web/ocr-bridge.js sets when the WebAssembly Tesseract is loaded. Outside Pyodide (the Linux tests)
there is no `js` module and the OCR hooks give None.

API must equal partitor.hooks.API; HOOKS names the hooks this pack replaces."""
from __future__ import annotations

API = 3
HOOKS = ("available_memory", "console_init", "ocr_runner", "ocr_id", "default_library", "setup_hint")
LIBRARY = "/partitor"            # the IndexedDB folder (IDBFS) that web/worker.js mounts
_GIB = 1 << 30


def _js():
    """_js -> the `js` module of Pyodide, None outside Pyodide."""
    try:
        import js  # type: ignore[import-not-found]
    except ImportError:
        return None
    return js


def available_memory() -> int:
    """available_memory -> 2 GiB, a fixed value. A page cannot read the free memory of the computer,
    and Pyodide has no /proc/meminfo. WebAssembly (wasm32) can address at most 4 GiB, and a browser
    may give a tab less; the engine used 600 to 930 MB in tests. The value only caps the number of
    worker processes, and the browser runs one job (PARTITOR_JOBS=1, entry.run)."""
    return 2 * _GIB


def console_init() -> None:
    """console_init: nothing. web/worker.js sends stdout and stderr to the page."""


def ocr_runner():
    """ocr_runner -> a function (gray, digits) -> str that calls js.partitorOcr(bytes, width,
    height, digits) of web/ocr-bridge.js; None when the bridge is not loaded (then the engine
    warns that OCR is missing, as on a computer without tesseract)."""
    js = _js()
    if js is None or getattr(js, "partitorOcr", None) is None:
        return None
    from pyodide.ffi import to_js  # type: ignore[import-not-found]

    def run(gray, digits: bool) -> str:
        h, w = gray.shape
        data = memoryview(gray.astype("uint8", copy=False).tobytes())
        return str(js.partitorOcr(to_js(data), w, h, bool(digits)))
    return run


def ocr_id() -> str | None:
    """ocr_id -> 'tesseract.js-core <version of Tesseract>', for the stage-cache key; None
    without the bridge."""
    js = _js()
    if js is None or getattr(js, "partitorOcrVersion", None) is None:
        return None
    return f"tesseract.js-core {js.partitorOcrVersion()}"


def default_library() -> str:
    """default_library -> /partitor, the folder that web/worker.js keeps in the browser's storage.
    Not /lib: a folder there hides the packages of Pyodide."""
    return LIBRARY


def setup_hint() -> str:
    """setup_hint -> the worker makes inbox and library at start; partitor-init is a Linux tool."""
    return "Reload the page: it makes the folders inbox and library in the browser's storage."
