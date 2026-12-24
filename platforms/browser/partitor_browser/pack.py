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

API = 10
HOOKS = ("available_memory", "console_init", "ocr_runner", "ocr_id", "ocr_langs", "default_library", "setup_hint",
         "ask_handler", "event_handler", "can_fork", "page_pool", "morph", "rotate", "warp_y", "dewarp", "components",
         "binarize", "divide", "clef_screen")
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


# ---- the kernels (kernels/, web/kernels.js): morph, rotate, warp_y, dewarp, components, clef_screen ----
# The numpy arrays go to JavaScript as they are (web/kernels.js reads their bytes through getBuffer, 1.3.0), and an
# image answer is copied into a numpy array made here: one copy each way.
KERNEL_LIMIT = 1 << 28           # bytes of one array that goes to the module: 256 MiB (wasm32 has 4 GiB at most)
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


def _u8_2d(a, limit: int = KERNEL_LIMIT) -> bool:
    """_u8_2d -> True when a is a 2-D C-contiguous uint8 numpy array that the kernels take (not empty, inside limit)."""
    import numpy as np
    return (isinstance(a, np.ndarray) and a.dtype == np.uint8 and a.ndim == 2 and a.size > 0
            and a.flags.c_contiguous and a.size <= limit)


def _kernel_failed(name: str, e: Exception) -> None:
    """_kernel_failed: one line in the log, the kernels off; the engine runs the code of Linux from here on."""
    if not _KERNEL_STATE["failed"]:
        _KERNEL_STATE["failed"] = True
        print(f"(kernel {name} failed: {type(e).__name__}: {str(e)[:120]}; using OpenCV and numpy)")


def _c(a, dtype):
    """_c -> a C-contiguous numpy array of dtype (a itself when it is one)."""
    import numpy as np
    return np.ascontiguousarray(a, dtype)


def _runs(kernel):
    """_runs -> the kernel as a flat list of (dy, x0, x1) runs relative to the anchor (cv2's default: the centre,
    (rows // 2, cols // 2)), or None when a row of the kernel is not one run of ones, or the kernel is empty."""
    import numpy as np
    if kernel.ndim != 2 or kernel.size == 0:
        return None
    ay, ax = kernel.shape[0] // 2, kernel.shape[1] // 2
    out: list[int] = []
    for i in range(kernel.shape[0]):
        nz = np.flatnonzero(kernel[i])
        if len(nz) == 0:
            continue
        if nz[-1] - nz[0] + 1 != len(nz):
            return None
        out += [i - ay, int(nz[0]) - ax, int(nz[-1]) + 1 - ax]
    return out or None


def morph():
    """morph -> a function (src, mode, kernel) -> uint8 array or None, using partitorKernels.morph; None
    without the kernels. The function gives None (the engine then calls cv2) for a src that is not a 2-D uint8
    C-contiguous array, a mode outside 0..3, or a kernel that is not one run of ones in each row."""
    if _kernels() is None:
        return None

    def run(src, mode, kernel):
        k = _kernels()
        if k is None or not _u8_2d(src) or mode not in (0, 1, 2, 3):
            return None
        import numpy as np
        runs = _runs(np.asarray(kernel))
        if runs is None:
            return None
        out = np.empty_like(src)
        try:
            k.morph(src, src.shape[0], src.shape[1], np.array(runs, np.int32), int(mode), out)
            return out
        except Exception as e:             # noqa: BLE001 - never fail the analysis because of a kernel
            _kernel_failed("morph", e)
            return None
    return run


def rotate():
    """rotate -> a function (grey, a, b) -> uint8 array or None, using partitorKernels.rotate; None without
    the kernels. The function gives None for a grey that is not a 2-D uint8 C-contiguous array."""
    if _kernels() is None:
        return None

    def run(grey, a, b):
        k = _kernels()
        if k is None or not _u8_2d(grey):
            return None
        import numpy as np
        out = np.empty_like(grey)
        try:
            k.rotate(grey, grey.shape[0], grey.shape[1], int(a), int(b), out)
            return out
        except Exception as e:             # noqa: BLE001
            _kernel_failed("rotate", e)
            return None
    return run


def warp_y():
    """warp_y -> a function (grey, mapy) -> uint8 array or None, using partitorKernels.warpY; None without the
    kernels. The function gives None unless grey is a 2-D uint8 C-contiguous array and mapy a float32
    C-contiguous array of the same shape."""
    if _kernels() is None:
        return None

    def run(grey, mapy):
        k = _kernels()
        import numpy as np
        if (k is None or not _u8_2d(grey) or not isinstance(mapy, np.ndarray) or mapy.dtype != np.float32
                or mapy.shape != grey.shape or not mapy.flags.c_contiguous):
            return None
        out = np.empty_like(grey)
        try:
            k.warpY(grey, grey.shape[0], grey.shape[1], mapy, out)
            return out
        except Exception as e:             # noqa: BLE001
            _kernel_failed("warp_y", e)
            return None
    return run


def dewarp():
    """dewarp -> a function (grey, ya, da) -> uint8 array or None, using partitorKernels.dewarp (1.3.0); None
    without the kernels. The function gives None unless grey is a 2-D uint8 C-contiguous array, ya holds one or
    more finite, strictly increasing values and da is a finite (len(ya), width) array: then the core runs the
    np.interp loop and warp_y."""
    if _kernels() is None:
        return None

    def run(grey, ya, da):
        k = _kernels()
        if k is None or not _u8_2d(grey):
            return None
        import numpy as np
        ya, da = _c(ya, np.float64).ravel(), _c(da, np.float64)
        if (not len(ya) or da.shape != (len(ya), grey.shape[1]) or not np.isfinite(ya).all()
                or not np.isfinite(da).all() or (len(ya) > 1 and not (np.diff(ya) > 0).all())
                or da.nbytes > KERNEL_LIMIT):
            return None
        out = np.empty_like(grey)
        try:
            k.dewarp(grey, grey.shape[0], grey.shape[1], ya, da, out)
            return out
        except Exception as e:             # noqa: BLE001
            _kernel_failed("dewarp", e)
            return None
    return run


def components():
    """components -> a function (src, connectivity) -> (n, labels, stats, centroids) or None, using
    partitorKernels.components (1.3.0); None without the kernels. The function gives None unless src is a 2-D uint8
    C-contiguous array whose labels fit KERNEL_LIMIT and connectivity is 8 or 4; then the core calls cv2."""
    if _kernels() is None:
        return None

    def run(src, connectivity):
        k = _kernels()
        if k is None or not _u8_2d(src, KERNEL_LIMIT // 4) or connectivity not in (8, 4):
            return None
        import numpy as np
        h, w = src.shape
        labels = np.empty((h, w), np.int32)
        try:
            r = k.components(src, h, w, int(connectivity), labels)
            n = int(r[0])
            stats = np.frombuffer(r[1].to_py(), np.int32).reshape(n, 5).copy()
            cents = np.frombuffer(r[2].to_py(), np.float64).reshape(n, 2).copy()
            return n, labels, stats, cents
        except Exception as e:             # noqa: BLE001
            _kernel_failed("components", e)
            return None
    return run


def binarize():
    """binarize -> a function (norm, otsu, guard) -> bool array or None, using partitorKernels.binarize; None without
    the kernels. The function gives None (the engine then runs cv2.boxFilter) unless norm is a 2-D uint8 C-contiguous
    array with at least 41 rows and columns, the window of vision.sauvola."""
    if _kernels() is None:
        return None

    def run(norm, otsu, guard):
        k = _kernels()
        if k is None or not _u8_2d(norm) or min(norm.shape) < 41:
            return None
        import numpy as np
        out = np.empty_like(norm)
        try:
            k.binarize(norm, norm.shape[0], norm.shape[1], int(otsu), int(guard), out)
            return out.view(bool)
        except Exception as e:             # noqa: BLE001
            _kernel_failed("binarize", e)
            return None
    return run


def divide():
    """divide -> a function (grey, bg) -> uint8 array or None, using partitorKernels.divide; None without the
    kernels. The function gives None unless grey and bg are 2-D uint8 C-contiguous arrays of one shape."""
    if _kernels() is None:
        return None

    def run(grey, bg):
        k = _kernels()
        if k is None or not _u8_2d(grey) or not _u8_2d(bg) or grey.shape != bg.shape:
            return None
        import numpy as np
        out = np.empty_like(grey)
        try:
            k.divide(grey, bg, out)
            return out
        except Exception as e:             # noqa: BLE001
            _kernel_failed("divide", e)
            return None
    return run


def clef_screen():
    """clef_screen -> a function (a, lines, colmask, m, taps, templates, cand) -> float64 array or None, using
    partitorKernels.clefScores; None without the kernels."""
    if _kernels() is None:
        return None

    def run(a, lines, colmask, m, taps, templates, cand):
        k = _kernels()
        if k is None:
            return None
        import numpy as np
        try:
            h, w = a.shape
            if not (lines.shape == colmask.shape == (h, w)) or a.size > KERNEL_LIMIT or not templates or not len(cand):
                return None
            meta, bits, off = [], [], 0
            for ty, tpl in templates:
                th, tw = tpl.shape
                meta += [int(ty), th, tw, off]
                bits.append(np.ascontiguousarray(tpl, np.uint8).ravel())
                off += th * tw
            u8 = lambda x: _c(x, np.uint8)     # noqa: E731
            res = k.clefScores(u8(a), u8(lines), u8(colmask), h, w, int(m), _c(taps, np.float32),
                               np.array(meta, np.int32), np.concatenate(bits), np.array(cand, np.int32).ravel())
            return np.frombuffer(res.to_py(), np.float64).copy()
        except Exception as e:             # noqa: BLE001
            _kernel_failed("clef_screen", e)
            return None
    return run
