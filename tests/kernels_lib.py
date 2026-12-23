# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Nathan Wilkes
"""kernels_lib: the Rust kernels (kernels/) built for this computer and called through ctypes, for the tests.

    lib = kernels_lib.load()      # builds kernels/target/release/libkernels.so once per run (needs cargo)
    lib.morph(src, mode, runs), lib.rotate(grey, a, b), lib.warp_y(grey, mapy), lib.dewarp(grey, ya, da),
    lib.components(src, connectivity), lib.binarize(norm, otsu, guard), lib.divide(grey, bg), lib.clef_scores(...)

The tests need `cargo` (CI has it). A computer without it fails the tests with a message: they do not skip, so a
missing toolchain cannot hide a missing test. `adapter(lib)` gives the hook functions of the browser pack's
shape, so the same arrays can go through vision, clef and the pack on Linux."""
from __future__ import annotations

import ctypes
import os
import shutil
import subprocess
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
CRATE = ROOT / "kernels"
_LIB: "Native | None" = None


class KernelsUnavailable(RuntimeError):
    """cargo is missing or the crate does not build."""


def _cargo() -> str:
    for cand in (shutil.which("cargo"), str(Path.home() / ".cargo" / "bin" / "cargo")):
        if cand and Path(cand).is_file():
            return cand
    raise KernelsUnavailable("cargo is not installed: the kernel tests need the Rust toolchain of kernels/rust-toolchain.toml "
                             "(rustup, https://rustup.rs). They do not skip.")


def build() -> Path:
    """build -> the path of libkernels.so (host build, release)."""
    cargo = _cargo()
    env = {**os.environ, "PATH": f"{Path(cargo).parent}{os.pathsep}{os.environ.get('PATH', '')}"}
    r = subprocess.run([cargo, "build", "--release", "--manifest-path", str(CRATE / "Cargo.toml")], capture_output=True,
                       text=True, env=env, timeout=1200, cwd=CRATE)       # cwd: rustup reads rust-toolchain.toml here
    if r.returncode != 0:
        raise KernelsUnavailable(f"cargo build of kernels/ failed:\n{r.stderr[-2000:]}")
    for name in ("libkernels.so", "libkernels.dylib", "kernels.dll"):
        p = CRATE / "target" / "release" / name
        if p.is_file():
            return p
    raise KernelsUnavailable("cargo built kernels/ but no libkernels file is in target/release")


class Native:
    """The kernels as Python functions of numpy arrays (what pack.py does with partitorKernels)."""

    def __init__(self, path: Path):
        self.lib = ctypes.CDLL(str(path))
        sz, vp = ctypes.c_size_t, ctypes.c_void_p
        self.lib.morph.argtypes = [vp, vp, sz, sz, vp, sz, ctypes.c_uint32]
        self.lib.rotate.argtypes = [vp, vp, sz, sz, ctypes.c_int64, ctypes.c_int64]
        self.lib.warp_y.argtypes = [vp, vp, sz, sz, vp]
        self.lib.clef_scores.argtypes = [vp, vp, vp, sz, sz, sz, vp, sz, vp, vp, sz, vp, vp]
        self.lib.dewarp.argtypes = [vp, vp, sz, sz, vp, sz, vp]
        self.lib.binarize.argtypes = [vp, vp, sz, sz, ctypes.c_int32, ctypes.c_int32]
        self.lib.divide.argtypes = [vp, vp, vp, sz]
        for f in (self.lib.morph, self.lib.rotate, self.lib.warp_y, self.lib.dewarp, self.lib.binarize, self.lib.divide,
                  self.lib.clef_scores):
            f.restype = None
        self.lib.components.argtypes = [vp, sz, sz, ctypes.c_uint32, vp]
        self.lib.components.restype = vp
        self.lib.dealloc.argtypes = [vp, sz]
        self.lib.dealloc.restype = None

    def morph(self, src: np.ndarray, mode: int, runs: list[int]) -> np.ndarray:
        src = np.ascontiguousarray(src, np.uint8)
        r = np.array(runs, np.int32)
        dst = np.zeros_like(src)
        self.lib.morph(src.ctypes.data, dst.ctypes.data, src.shape[0], src.shape[1], r.ctypes.data, len(runs) // 3, mode)
        return dst

    def rotate(self, grey: np.ndarray, a: int, b: int) -> np.ndarray:
        grey = np.ascontiguousarray(grey, np.uint8)
        dst = np.zeros_like(grey)
        self.lib.rotate(grey.ctypes.data, dst.ctypes.data, grey.shape[0], grey.shape[1], a, b)
        return dst

    def warp_y(self, grey: np.ndarray, mapy: np.ndarray) -> np.ndarray:
        grey = np.ascontiguousarray(grey, np.uint8)
        mapy = np.ascontiguousarray(mapy, np.float32)
        dst = np.zeros_like(grey)
        self.lib.warp_y(grey.ctypes.data, dst.ctypes.data, grey.shape[0], grey.shape[1], mapy.ctypes.data)
        return dst

    def dewarp(self, grey: np.ndarray, ya, da) -> np.ndarray:
        grey = np.ascontiguousarray(grey, np.uint8)
        ya = np.ascontiguousarray(ya, np.float64).ravel()
        da = np.ascontiguousarray(da, np.float64)
        dst = np.zeros_like(grey)
        self.lib.dewarp(grey.ctypes.data, dst.ctypes.data, grey.shape[0], grey.shape[1], ya.ctypes.data, len(ya),
                        da.ctypes.data)
        return dst

    def components(self, src: np.ndarray, connectivity: int = 8) -> tuple:
        src = np.ascontiguousarray(src, np.uint8)
        h, w = src.shape
        labels = np.zeros((h, w), np.int32)
        p = self.lib.components(src.ctypes.data, h, w, connectivity, labels.ctypes.data)
        n = ctypes.cast(p, ctypes.POINTER(ctypes.c_uint32))[0]
        raw = ctypes.string_at(p, 8 + 36 * n)
        self.lib.dealloc(p, 8 + 36 * n)
        cents = np.frombuffer(raw[8:8 + 16 * n], np.float64).reshape(n, 2).copy()
        stats = np.frombuffer(raw[8 + 16 * n:], np.int32).reshape(n, 5).copy()
        return n, labels, stats, cents

    def binarize(self, norm: np.ndarray, otsu: int, guard: int) -> np.ndarray:
        norm = np.ascontiguousarray(norm, np.uint8)
        dst = np.zeros_like(norm)
        self.lib.binarize(norm.ctypes.data, dst.ctypes.data, norm.shape[0], norm.shape[1], otsu, guard)
        return dst.view(bool)

    def divide(self, grey: np.ndarray, bg: np.ndarray) -> np.ndarray:
        grey, bg = np.ascontiguousarray(grey, np.uint8), np.ascontiguousarray(bg, np.uint8)
        dst = np.zeros_like(grey)
        self.lib.divide(grey.ctypes.data, bg.ctypes.data, dst.ctypes.data, grey.size)
        return dst

    def clef_scores(self, a, lines, colmask, m, taps, templates, cand) -> np.ndarray:
        a, lines, colmask = (np.ascontiguousarray(x, np.uint8) for x in (a, lines, colmask))
        h, w = a.shape
        taps = np.ascontiguousarray(taps, np.float32)
        meta, bits, off = [], [], 0
        for ty, tpl in templates:
            th, tw = tpl.shape
            meta += [int(ty), th, tw, off]
            bits.append(np.ascontiguousarray(tpl, np.uint8).ravel())
            off += th * tw
        meta = np.array(meta, np.int32)
        bits = np.concatenate(bits) if bits else np.zeros(1, np.uint8)
        cd = np.array(cand, np.int32).ravel()
        out = np.zeros(len(cand), np.float64)
        self.lib.clef_scores(a.ctypes.data, lines.ctypes.data, colmask.ctypes.data, h, w, m, taps.ctypes.data, len(taps),
                             meta.ctypes.data, bits.ctypes.data, len(cand), cd.ctypes.data, out.ctypes.data)
        return out


def load() -> Native:
    """load -> the kernels of this computer (built once per process)."""
    global _LIB
    if _LIB is None:
        _LIB = Native(build())
    return _LIB


def runs_of(kernel: np.ndarray) -> list[int]:
    """runs_of -> the (dy, x0, x1) runs of a structuring element, anchor at its centre (cv2's default)."""
    ay, ax = kernel.shape[0] // 2, kernel.shape[1] // 2
    out: list[int] = []
    for i in range(kernel.shape[0]):
        nz = np.flatnonzero(kernel[i])
        if len(nz):
            out += [i - ay, int(nz[0]) - ax, int(nz[-1]) + 1 - ax]
    return out


def adapter(lib: Native) -> dict:
    """adapter -> the accel.ACCEL functions on top of the native kernels (what apply_pack puts there)."""
    def morph(src, mode, kernel):
        if not (isinstance(src, np.ndarray) and src.dtype == np.uint8 and src.ndim == 2 and src.size):
            return None
        return lib.morph(src, mode, runs_of(kernel))
    return {"morph": morph,
            "rotate": lambda grey, a, b: lib.rotate(grey, a, b),
            "warp_y": lambda grey, mapy: lib.warp_y(grey, mapy),
            "dewarp": lambda grey, ya, da: lib.dewarp(grey, ya, da),
            "components": lambda src, connectivity: lib.components(src, connectivity),
            "binarize": lambda norm, otsu, guard: lib.binarize(norm, otsu, guard) if min(norm.shape) >= 41 else None,
            "divide": lambda grey, bg: lib.divide(grey, bg),
            "clef_screen": lib.clef_scores}
