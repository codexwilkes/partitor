# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Nathan Wilkes
"""The hooks of the browser pack (partitor.hooks, DESIGN.md §12.6). Browser code lives only here.

The pack runs in Pyodide, in the Web Worker of web/worker.js. JavaScript values come through the
module `js` of Pyodide (the worker's global scope): `partitorOcr` and `partitorOcrVersion`, which
web/ocr-bridge.js sets when the WebAssembly Tesseract is loaded, and `partitorAsk` and
`partitorEvent`, which web/worker.js sets for the question protocol (DESIGN.md §12.6), and
`partitorKernels`, which web/kernels.js sets when kernels.wasm is loaded (the hooks morph, rotate,
warp_y, dewarp, components, binarize, divide and clef_screen). Outside Pyodide (the Linux tests) there is no `js` module: the OCR and
kernel hooks give None, and the questions go to input() as on Linux.

API must equal partitor.hooks.API; HOOKS names the hooks this pack replaces."""
from __future__ import annotations

from partitor import kernelcalls

API = 10
HOOKS = ("available_memory", "console_init", "ocr_runner", "ocr_id", "ocr_langs", "default_library", "setup_hint",
         "ask_handler", "event_handler", "can_fork", "page_pool", *kernelcalls.NAMES)
LIBRARY = "/partitor"            # the IndexedDB folder (IDBFS) that web/worker.js mounts
_GIB = 1 << 30
BEFORE_ASK: list = []            # functions (question) that run before each question (entry: the proof)
AFTER_ASK: list = []             # functions (question) that run when the answer is there; an error goes on (KeyboardInterrupt)
ON_EVENT: list = []              # functions (kind, data) that get each event (entry: the item to show)
POLL: dict = {"fn": None}        # a function that the kernels and the OCR call first while a page is analysed ahead of
                                 # its question (ahead.Ahead.poll: it raises Leave to stop that page), else None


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
    worker processes, and the browser runs one job (can_fork; PARTITOR_JOBS=1, entry.run)."""
    return 2 * _GIB


def can_fork() -> bool:
    """can_fork -> False. Pyodide has os.fork, but a fork cannot work in WebAssembly: the engine runs
    one job, also when --jobs asks for more (it then gives one `jobs:` warning)."""
    return False


def page_pool():
    """page_pool -> pool.analyse, which shares the pages with a second Web Worker; None when the page allows one worker."""
    from partitor_browser import pool
    return pool.analyse if pool._js_pool() is not None else None


def console_init() -> None:
    """console_init: nothing. web/worker.js sends stdout and stderr to the page."""


def ocr_runner():
    """ocr_runner -> a function (gray, digits[, langs]) -> str that calls js.partitorOcr(bytes, width,
    height, digits[, langs]) of web/ocr-bridge.js (langs 'eng+deu' only when it is not English); None when the bridge is not loaded (then the engine
    warns that OCR is missing, as on a computer without tesseract)."""
    js = _js()
    if js is None or getattr(js, "partitorOcr", None) is None:
        return None
    from pyodide.ffi import to_js  # type: ignore[import-not-found]

    def run(gray, digits: bool, langs: str | None = None) -> str:
        if POLL["fn"] is not None:
            POLL["fn"]()
        h, w = gray.shape
        data = memoryview(gray.astype("uint8", copy=False).tobytes())
        if langs and langs != "eng":
            return str(js.partitorOcr(to_js(data), w, h, bool(digits), langs))
        return str(js.partitorOcr(to_js(data), w, h, bool(digits)))
    return run


def ocr_id() -> str | None:
    """ocr_id -> 'tesseract.js-core <version of Tesseract>', for the stage-cache key; None
    without the bridge."""
    js = _js()
    if js is None or getattr(js, "partitorOcrVersion", None) is None:
        return None
    return f"tesseract.js-core {js.partitorOcrVersion()}"


def ocr_langs() -> list[str] | None:
    """ocr_langs -> the languages whose data the bundle carries (js.partitorOcrLangs of
    web/ocr-bridge.js), ['eng'] when the bridge does not say; None without the bridge."""
    js = _js()
    if js is None or getattr(js, "partitorOcr", None) is None:
        return None
    have = getattr(js, "partitorOcrLangs", None)
    return [str(x) for x in have()] if have is not None else ["eng"]


def default_library() -> str:
    """default_library -> /partitor, the folder that web/worker.js keeps in the browser's storage.
    Not /lib: a folder there hides the packages of Pyodide."""
    return LIBRARY


def setup_hint() -> str:
    """setup_hint -> the worker makes inbox and library at start; partitor-init is a Linux tool."""
    return "Reload the page: it makes the folders inbox and library in the browser's storage."


def ask_handler():
    """ask_handler -> a function (console.Question) -> str: the functions of BEFORE_ASK run, then
    js.partitorAsk(question as JSON) of web/worker.js waits for the answer of the page. None
    without partitorAsk (outside the worker: input() as on Linux). partitorAsk gives undefined when no
    page can answer: that is the end of input (EOFError, the wizard stops)."""
    js = _js()
    if js is None or getattr(js, "partitorAsk", None) is None:
        return None

    def ask(question) -> str:
        for fn in BEFORE_ASK:
            try:
                fn(question)
            except Exception as e:             # noqa: BLE001 - the question matters more
                print(f"(before the question: {e})")
        ans = js.partitorAsk(question.to_json())
        for fn in AFTER_ASK:
            fn(question)
        if ans is None:
            raise EOFError
        return str(ans)
    return ask


def event_handler():
    """event_handler -> a function (kind, data) that gives each event to the functions of ON_EVENT,
    then to js.partitorEvent(kind, data as JSON) of web/worker.js. None outside the worker."""
    js = _js()
    if js is None or getattr(js, "partitorEvent", None) is None:
        return None
    import json

    def event(kind: str, data: dict) -> None:
        for fn in ON_EVENT:
            try:
                fn(kind, data)
            except Exception as e:             # noqa: BLE001 - an event must not stop the engine
                print(f"(event {kind}: {e})")
        js.partitorEvent(kind, json.dumps(data, ensure_ascii=False))
    return event


# ---- the kernels (kernels/, web/kernels.js): the functions of partitor.kernelcalls, which the Linux pack has too ----
# The numpy arrays go to JavaScript as they are (web/kernels.js reads their bytes through getBuffer, 1.3.0), and an
# image answer is copied into a numpy array made in Python: one copy each way.
_KERNEL_STATE = {"failed": False}    # a kernel that raised: all kernels stay off for this run (one log line)


def _kernels():
    """_kernels -> the JavaScript object partitorKernels, or None (no module `js`, kernels not loaded, or a kernel
    failed earlier in this run)."""
    if POLL["fn"] is not None:
        POLL["fn"]()
    js = _js()
    if js is None or _KERNEL_STATE["failed"]:
        return None
    return getattr(js, "partitorKernels", None)


def _kernel_failed(name: str, e: Exception) -> None:
    """_kernel_failed: one line in the log, the kernels off; the engine runs OpenCV and numpy from here on."""
    if not _KERNEL_STATE["failed"]:
        _KERNEL_STATE["failed"] = True
        print(f"(kernel {name} failed: {type(e).__name__}: {str(e)[:120]}; using OpenCV and numpy)")


def _kernel_hook(name: str):
    """_kernel_hook -> the hook function `name`: it gives the function that calls the kernel, None without kernels."""
    def hook():
        return None if _kernels() is None else getattr(kernelcalls, name)(_kernels, _kernel_failed)
    hook.__name__ = hook.__qualname__ = name
    hook.__doc__ = f"{name} -> partitor.kernelcalls.{name} on partitorKernels; None without the kernels."
    return hook


morph, rotate, warp_y, dewarp, components, binarize, divide, clef_screen = (_kernel_hook(n) for n in kernelcalls.NAMES)
