# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Nathan Wilkes
"""The functions of the kernel hooks on top of a built kernels/ crate (DESIGN.md §12.6, "Rust kernels on Linux").

Two packs have the Rust kernels: the browser (WebAssembly, called through JavaScript) and Linux (a shared library,
platforms/linux). They differ only in the object that calls the crate. The checks of the input, the answer None for an
input that a kernel does not take, and what happens after a fault are here, once.

A function of this module takes get and failed and gives the function of the hook of the same name.
    get()          the object that calls the crate, or None: no kernels (then the function answers None too)
    failed(name, error)  is told about an exception; the function answers None, and the core runs its own code
The methods of the object take C-contiguous numpy arrays, with the sizes as numbers, and write an image answer into the
array `out`:
    morph(src, h, w, runs, mode, out)    rotate(grey, h, w, a, b, out)    warpY(grey, h, w, mapy, out)
    dewarp(grey, h, w, ya, da, out)      binarize(norm, h, w, otsu, guard, out)    divide(grey, bg, out)
    components(src, h, w, connectivity, labels) -> (n, stats, centroids)
    clefScores(a, lines, colmask, h, w, m, taps, meta, bits, cand) -> scores
An answer that is not written into `out` is a buffer, or a JavaScript proxy of one (to_py).

A kernel reads and writes memory without a check of its own, and on Linux a fault in it ends the process (in the browser
it raises an exception). So nothing goes to it that is not checked here. This module imports no image package at the
top: a light command does not load them."""
from __future__ import annotations

LIMIT = 1 << 28                # bytes of one array that goes to a kernel: 256 MiB (wasm32 has 4 GiB at most)
NAMES = ("morph", "rotate", "warp_y", "dewarp", "components", "binarize", "divide", "clef_screen")


def is_page(a, limit: int = LIMIT) -> bool:
    """is_page -> True when a is a 2-D C-contiguous uint8 numpy array that the kernels take (not empty, inside limit)."""
    import numpy as np
    return (isinstance(a, np.ndarray) and a.dtype == np.uint8 and a.ndim == 2 and a.size > 0
            and a.flags.c_contiguous and a.size <= limit)


def _c(a, dtype):
    """_c -> a C-contiguous numpy array of dtype (a itself when it is one)."""
    import numpy as np
    return np.ascontiguousarray(a, dtype)


def _array(buf, dtype):
    """_array -> a numpy array with a copy of the buffer (or JavaScript proxy) buf"""
    import numpy as np
    return np.frombuffer(buf.to_py() if hasattr(buf, "to_py") else buf, dtype).copy()


def runs_of(kernel):
    """runs_of -> the kernel as a flat list of (dy, x0, x1) runs relative to the anchor (cv2's default: the centre,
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


def _image(name: str, get, failed, take):
    """_image -> the function of a hook whose answer is an image of the size of its first argument. take(page, *args) gives
    the method of the kernel object and its arguments between the size and out, or None for an input it does not take."""
    def run(page, *args):
        k = get()
        if k is None or not is_page(page):
            return None
        import numpy as np
        call = take(page, *args)
        if call is None:
            return None
        out = np.empty_like(page)
        try:
            getattr(k, call[0])(page, page.shape[0], page.shape[1], *call[1:], out)
            return out
        except Exception as e:             # noqa: BLE001 - never fail the analysis because of a kernel
            failed(name, e)
            return None
    return run


def morph(get, failed):
    """morph -> a function (src, mode, kernel) -> uint8 array, or None (the core then calls cv2) for a src that is not a
    2-D uint8 C-contiguous array, a mode outside 0..3, or a kernel that is not one run of ones in each row."""
    def take(src, mode, kernel):
        import numpy as np
        runs = runs_of(np.asarray(kernel)) if mode in (0, 1, 2, 3) else None
        return None if runs is None else ("morph", np.array(runs, np.int32), int(mode))
    return _image("morph", get, failed, take)


def rotate(get, failed):
    """rotate -> a function (grey, a, b) -> uint8 array, or None for a grey that is not a 2-D uint8 C-contiguous array."""
    return _image("rotate", get, failed, lambda grey, a, b: ("rotate", int(a), int(b)))


def warp_y(get, failed):
    """warp_y -> a function (grey, mapy) -> uint8 array, or None unless mapy is a float32 C-contiguous array of the shape
    of grey."""
    def take(grey, mapy):
        import numpy as np
        if not isinstance(mapy, np.ndarray) or mapy.dtype != np.float32 or mapy.shape != grey.shape or not mapy.flags.c_contiguous:
            return None
        return "warpY", mapy
    return _image("warp_y", get, failed, take)


def dewarp(get, failed):
    """dewarp -> a function (grey, ya, da) -> uint8 array, or None unless ya holds one or more finite, strictly increasing
    values and da is a finite (len(ya), width) array."""
    def take(grey, ya, da):
        import numpy as np
        ya, da = _c(ya, np.float64).ravel(), _c(da, np.float64)
        if (not len(ya) or da.shape != (len(ya), grey.shape[1]) or not np.isfinite(ya).all()
                or not np.isfinite(da).all() or (len(ya) > 1 and not (np.diff(ya) > 0).all()) or da.nbytes > LIMIT):
            return None
        return "dewarp", ya, da
    return _image("dewarp", get, failed, take)


def binarize(get, failed):
    """binarize -> a function (norm, otsu, guard) -> bool array, or None for an image with fewer than 41 rows or columns,
    the window of vision.sauvola."""
    page = _image("binarize", get, failed,
                  lambda norm, otsu, guard: ("binarize", int(otsu), int(guard)) if min(norm.shape) >= 41 else None)

    def run(norm, otsu, guard):
        out = page(norm, otsu, guard)
        return None if out is None else out.view(bool)
    return run


def divide(get, failed):
    """divide -> a function (grey, bg) -> uint8 array, or None unless both are 2-D uint8 C-contiguous arrays of one shape."""
    def run(grey, bg):
        k = get()
        if k is None or not is_page(grey) or not is_page(bg) or grey.shape != bg.shape:
            return None
        import numpy as np
        out = np.empty_like(grey)
        try:
            k.divide(grey, bg, out)
            return out
        except Exception as e:             # noqa: BLE001
            failed("divide", e)
            return None
    return run


def components(get, failed):
    """components -> a function (src, connectivity) -> (n, labels, stats, centroids), or None unless src is a 2-D uint8
    C-contiguous array whose labels fit LIMIT, and connectivity is 8 or 4."""
    def run(src, connectivity):
        k = get()
        if k is None or not is_page(src, LIMIT // 4) or connectivity not in (8, 4):
            return None
        import numpy as np
        labels = np.empty(src.shape, np.int32)
        try:
            n, stats, cents = k.components(src, src.shape[0], src.shape[1], int(connectivity), labels)
            n = int(n)
            return n, labels, _array(stats, np.int32).reshape(n, 5), _array(cents, np.float64).reshape(n, 2)
        except Exception as e:             # noqa: BLE001
            failed("components", e)
            return None
    return run


def clef_screen(get, failed):
    """clef_screen -> a function (a, lines, colmask, m, taps, templates, cand) -> float64 array, or None for images of
    different shapes or too large ones, without templates or candidates, or with a candidate that names no template."""
    def run(a, lines, colmask, m, taps, templates, cand):
        k = get()
        if k is None:
            return None
        import numpy as np
        try:
            h, w = a.shape
            if (not (lines.shape == colmask.shape == (h, w)) or not a.size or 8 * max(h, w) ** 2 > LIMIT or m < 0
                    or not templates or not len(cand)):      # the kernel makes matrices of w x w and h x h float64
                return None
            pairs = np.array(cand, np.int32).reshape(-1, 2)
            if pairs[:, 0].min() < 0 or pairs[:, 0].max() >= len(templates):
                return None
            meta, bits, off = [], [], 0
            for ty, tpl in templates:
                th, tw = tpl.shape
                meta += [int(ty), th, tw, off]
                bits.append(np.ascontiguousarray(tpl, np.uint8).ravel())
                off += th * tw
            res = k.clefScores(_c(a, np.uint8), _c(lines, np.uint8), _c(colmask, np.uint8), h, w, int(m), _c(taps, np.float32),
                               np.array(meta, np.int32), np.concatenate(bits), pairs.ravel())
            return _array(res, np.float64)
        except Exception as e:             # noqa: BLE001
            failed("clef_screen", e)
            return None
    return run
