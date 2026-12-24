# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Nathan Wilkes
"""The built kernels/ crate of this computer: where it is, and its functions through ctypes.

The file is kernels/native/libkernels-<id>.so (platforms/linux/build-kernels.py makes it). <id> comes from the sources of
the crate, so a library of other sources is never used: after an update of partitor the engine runs without the kernels
until partitor-install has built them again.

Native has the methods that partitor.kernelcalls calls, as web/kernels.js gives them in the browser. It checks nothing:
partitor.kernelcalls does."""
from __future__ import annotations

import os
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]          # the partitor folder
OFF = ("0", "off", "no", "false")                   # values of PARTITOR_KERNELS, as of PARTITOR_CACHE
SOURCES = ("Cargo.toml", "Cargo.lock", "src/lib.rs")


def source_id(root: Path = ROOT) -> str:
    """source_id -> 16 hexadecimal digits of the SHA-256 of the sources of the crate."""
    import hashlib
    h = hashlib.sha256()
    for name in SOURCES:
        data = (root / "kernels" / name).read_bytes()
        h.update(f"{name} {len(data)}\n".encode() + data)
    return h.hexdigest()[:16]


def library(root: Path = ROOT) -> Path:
    """library -> the path of the library that fits the sources (it need not exist)."""
    return root / "kernels" / "native" / f"libkernels-{source_id(root)}.so"


def find(root: Path = ROOT) -> Path | None:
    """find -> the library to use; None when there is none, or when PARTITOR_KERNELS is 0 (also off, no, false)."""
    if os.environ.get("PARTITOR_KERNELS", "").strip().lower() in OFF or not (root / "kernels" / "native").is_dir():
        return None
    try:
        path = library(root)
    except OSError:                    # the sources cannot be read: no way to know that a library fits
        return None
    return path if path.is_file() else None


class Native:
    """The kernels in the library at path. OSError or AttributeError when it does not load or lacks a function."""

    def __init__(self, path: Path):
        import ctypes
        self._c = ctypes
        lib = ctypes.CDLL(str(path))
        n, p, i32, i64, u32 = ctypes.c_size_t, ctypes.c_void_p, ctypes.c_int32, ctypes.c_int64, ctypes.c_uint32
        for name, res, args in (("morph", None, [p, p, n, n, p, n, u32]), ("rotate", None, [p, p, n, n, i64, i64]),
                                ("warp_y", None, [p, p, n, n, p]), ("dewarp", None, [p, p, n, n, p, n, p]),
                                ("binarize", None, [p, p, n, n, i32, i32]), ("divide", None, [p, p, p, n]),
                                ("components", p, [p, n, n, u32, p]), ("dealloc", None, [p, n]),
                                ("clef_scores", None, [p, p, p, n, n, n, p, n, p, p, n, p, p])):
            fn = getattr(lib, name)
            fn.restype, fn.argtypes = res, args
        self._lib = lib

    def morph(self, src, h, w, runs, mode, out) -> None:
        self._lib.morph(src.ctypes.data, out.ctypes.data, h, w, runs.ctypes.data, runs.size // 3, mode)

    def rotate(self, grey, h, w, a, b, out) -> None:
        self._lib.rotate(grey.ctypes.data, out.ctypes.data, h, w, a, b)

    def warpY(self, grey, h, w, mapy, out) -> None:
        self._lib.warp_y(grey.ctypes.data, out.ctypes.data, h, w, mapy.ctypes.data)

    def dewarp(self, grey, h, w, ya, da, out) -> None:
        self._lib.dewarp(grey.ctypes.data, out.ctypes.data, h, w, ya.ctypes.data, ya.size, da.ctypes.data)

    def binarize(self, norm, h, w, otsu, guard, out) -> None:
        self._lib.binarize(norm.ctypes.data, out.ctypes.data, h, w, otsu, guard)

    def divide(self, grey, bg, out) -> None:
        self._lib.divide(grey.ctypes.data, bg.ctypes.data, out.ctypes.data, grey.size)

    def components(self, src, h, w, connectivity, labels) -> tuple:
        p = self._lib.components(src.ctypes.data, h, w, connectivity, labels.ctypes.data)
        n = self._c.c_uint32.from_address(p).value
        size = 8 + 36 * n                            # n, padding, n centroids (2 float64), n rows of stats (5 int32)
        try:
            raw = self._c.string_at(p, size)
        finally:
            self._lib.dealloc(p, size)
        return n, raw[8 + 16 * n:], raw[8:8 + 16 * n]

    def clefScores(self, a, lines, colmask, h, w, m, taps, meta, bits, cand):
        import numpy as np
        out = np.zeros(cand.size // 2, np.float64)
        self._lib.clef_scores(a.ctypes.data, lines.ctypes.data, colmask.ctypes.data, h, w, m, taps.ctypes.data, taps.size,
                              meta.ctypes.data, bits.ctypes.data, out.size, cand.ctypes.data, out.ctypes.data)
        return out
