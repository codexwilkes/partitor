# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Nathan Wilkes
"""kernels_lib: the Rust kernels (kernels/) built for this computer and called through ctypes, for the tests.

    lib = kernels_lib.load()      # builds kernels/target/release/libkernels.so once per run (needs cargo)
    lib.morph(src, mode, runs), lib.rotate(grey, a, b), lib.warp_y(grey, mapy), lib.dewarp(grey, ya, da),
    lib.components(src, connectivity), lib.binarize(norm, otsu, guard), lib.divide(grey, bg), lib.clef_scores(...)

The tests need `cargo` (CI has it). A computer without it fails the tests with a message: they do not skip, so a
missing toolchain cannot hide a missing test. `adapter(lib)` gives the hook functions that both packs make
(partitor.kernelcalls), so the tests run the code of the Linux pack."""
from __future__ import annotations

import os
import shutil
import subprocess
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
CRATE = ROOT / "kernels"
for _p in (str(ROOT / "platforms" / "linux"), str(ROOT / "lib")):
    if _p not in sys.path:
        sys.path.insert(0, _p)
from partitor import kernelcalls  # noqa: E402
from partitor_linux import native  # noqa: E402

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
    """The kernels as Python functions of numpy arrays that give their answer: the class of the Linux pack
    (platforms/linux, partitor_linux.native.Native), without the checks of partitor.kernelcalls. `k` is that object."""

    def __init__(self, path: Path):
        self.k = native.Native(path)

    def _image(self, name: str, page, *args) -> np.ndarray:
        page = np.ascontiguousarray(page, np.uint8)
        out = np.zeros_like(page)
        getattr(self.k, name)(page, page.shape[0], page.shape[1], *args, out)
        return out

    def morph(self, src: np.ndarray, mode: int, runs: list[int]) -> np.ndarray:
        return self._image("morph", src, np.array(runs, np.int32), mode)

    def rotate(self, grey: np.ndarray, a: int, b: int) -> np.ndarray:
        return self._image("rotate", grey, a, b)

    def warp_y(self, grey: np.ndarray, mapy: np.ndarray) -> np.ndarray:
        return self._image("warpY", grey, np.ascontiguousarray(mapy, np.float32))

    def dewarp(self, grey: np.ndarray, ya, da) -> np.ndarray:
        return self._image("dewarp", grey, np.ascontiguousarray(ya, np.float64).ravel(), np.ascontiguousarray(da, np.float64))

    def components(self, src: np.ndarray, connectivity: int = 8) -> tuple:
        src = np.ascontiguousarray(src, np.uint8)
        labels = np.zeros(src.shape, np.int32)
        n, stats, cents = self.k.components(src, *src.shape, connectivity, labels)
        return n, labels, np.frombuffer(stats, np.int32).reshape(n, 5).copy(), np.frombuffer(cents, np.float64).reshape(n, 2).copy()

    def binarize(self, norm: np.ndarray, otsu: int, guard: int) -> np.ndarray:
        return self._image("binarize", norm, otsu, guard).view(bool)

    def divide(self, grey: np.ndarray, bg: np.ndarray) -> np.ndarray:
        grey, bg = np.ascontiguousarray(grey, np.uint8), np.ascontiguousarray(bg, np.uint8)
        out = np.zeros_like(grey)
        self.k.divide(grey, bg, out)
        return out

    def clef_scores(self, a, lines, colmask, m, taps, templates, cand) -> np.ndarray:
        a, lines, colmask = (np.ascontiguousarray(x, np.uint8) for x in (a, lines, colmask))
        meta, bits, off = [], [np.zeros(1, np.uint8)], 1
        for ty, tpl in templates:
            meta += [int(ty), *tpl.shape, off]
            bits.append(np.ascontiguousarray(tpl, np.uint8).ravel())
            off += tpl.size
        return self.k.clefScores(a, lines, colmask, *a.shape, m, np.ascontiguousarray(taps, np.float32), np.array(meta, np.int32),
                                 np.concatenate(bits), np.array(cand, np.int32).ravel())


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
    """adapter -> the accel.ACCEL functions on top of the native kernels, as the Linux pack makes them (what apply_pack
    puts there). An exception in a call is an error of the test, not a reason to go on with the code of the core."""
    def failed(name: str, e: Exception) -> None:
        raise e
    return {name: getattr(kernelcalls, name)(lambda: lib.k, failed) for name in kernelcalls.NAMES}
