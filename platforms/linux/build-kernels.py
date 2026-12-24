#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Nathan Wilkes
"""build-kernels — build the Rust kernels (kernels/) for this computer (platforms/linux/README.md)

partitor-install runs it. It builds the crate with cargo in a temporary folder (no network: the crate uses no other
crate), compares every kernel with the code of the core on made-up images, and only then installs
kernels/native/libkernels-<id>.so. <id> comes from the sources of the crate; libraries of other sources are removed.
Without the library partitor gives the same output, slower. After the build cargo is not needed any more.

Usage (the python of the venv: it needs numpy and OpenCV):
  venv/bin/python platforms/linux/build-kernels.py [--check]
  --check   report only, build nothing

Exit codes: 0 the library is there; 1 the build or the comparison failed; 2 usage; 3 --check: not built, cargo is there;
4 not built, cargo is missing or too old."""
from __future__ import annotations

import argparse
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
for _p in (str(HERE), str(ROOT / "lib")):
    if _p not in sys.path:
        sys.path.insert(0, _p)
from partitor_linux import native  # noqa: E402

MIN_RUST = (1, 88)               # the crate uses slice::as_chunks
TIMEOUT = 900                    # seconds for cargo (about 10 s on a laptop)


def _version(cargo: str) -> tuple[int, int]:
    """_version -> (1, 93) from `cargo --version`; (0, 0) when it does not answer."""
    try:
        r = subprocess.run([cargo, "--version"], capture_output=True, text=True, timeout=60, cwd="/")
    except (OSError, subprocess.TimeoutExpired):
        return 0, 0
    m = re.match(r"cargo (\d+)\.(\d+)", r.stdout)
    return (int(m[1]), int(m[2])) if m else (0, 0)


def find_cargo() -> str | None:
    """find_cargo -> the newest cargo of version MIN_RUST or later: `cargo` or `cargo-1.N` on the PATH (Ubuntu has packages
    of both names), or one of rustup. None without one. The toolchains of rustup are asked in their own folders: the `cargo`
    that rustup puts on the PATH fails without a default toolchain, and may load one from the network."""
    found = []
    rustup = Path(os.environ.get("RUSTUP_HOME") or Path.home() / ".rustup")
    for folder in [*filter(os.path.isabs, os.environ.get("PATH", os.defpath).split(os.pathsep)), str(Path.home() / ".cargo" / "bin"),
                   *(str(p) for p in sorted(rustup.glob("toolchains/*/bin")))]:
        for p in [Path(folder, "cargo"), *Path(folder).glob("cargo-1.*")]:
            if re.fullmatch(r"cargo(-1\.\d+)?", p.name) and os.access(p, os.X_OK) and str(p) not in found:
                found.append(str(p))
    best = max(((_version(c), -i, c) for i, c in enumerate(found)), default=((0, 0), 0, ""))      # the first of the newest
    return best[2] if best[0] >= MIN_RUST else None


def build(cargo: str, work: Path, root: Path = ROOT) -> Path:
    """build -> the library that cargo made in work. RuntimeError with the last lines of cargo when it fails.
    The crate is copied to work first: cargo writes nothing into the partitor folder."""
    crate = work / "kernels"
    shutil.copytree(root / "kernels", crate, ignore=shutil.ignore_patterns("target", "native"))
    env = {**os.environ, "PATH": f"{Path(cargo).parent}{os.pathsep}{os.environ.get('PATH', '')}",
           "CARGO_TARGET_DIR": str(work / "target"), "CARGO_NET_OFFLINE": "true"}
    rustc = Path(cargo).with_name(Path(cargo).name.replace("cargo", "rustc", 1))        # cargo-1.91 needs rustc-1.91
    if rustc.name != "rustc" and rustc.exists():
        env["RUSTC"] = str(rustc)
    # rust-toolchain.toml names the version that builds kernels.wasm; rustup would load it from the network
    (crate / "rust-toolchain.toml").unlink(missing_ok=True)
    try:
        r = subprocess.run([cargo, "build", "--release", "--locked", "--offline"], cwd=crate, env=env, text=True,
                           capture_output=True, timeout=TIMEOUT)
    except (OSError, subprocess.TimeoutExpired) as e:
        raise RuntimeError(f"cargo did not run: {e}") from None
    if r.returncode != 0:
        why = "the linker cc is missing (sudo apt install gcc libc6-dev)\n" if shutil.which("cc") is None else "\n"
        raise RuntimeError(f"cargo build failed: {why}" + "\n".join("  " + x for x in r.stderr.strip().splitlines()[-8:]))
    for name in ("libkernels.so", "libkernels.dylib"):
        if (work / "target" / "release" / name).is_file():
            return work / "target" / "release" / name
    raise RuntimeError("cargo made no library")


def differences(path: Path) -> list[str]:
    """differences -> the kernels of the library at path that do not give the answer of the core (OpenCV and numpy)."""
    import cv2
    import numpy as np
    from partitor import kernelcalls, npkernels, vision

    def failed(name, e):
        raise RuntimeError(f"{name}: {type(e).__name__}: {e}")
    k = native.Native(path)
    fn = {name: getattr(kernelcalls, name)(lambda: k, failed) for name in kernelcalls.NAMES}
    rng = np.random.default_rng(1)
    grey = cv2.GaussianBlur(rng.integers(0, 256, (241, 187), dtype=np.uint8), (0, 0), 1.5)
    grey = np.where(rng.random(grey.shape) < 0.5, 255, grey).astype(np.uint8)
    ink = (rng.random(grey.shape) < 0.4).astype(np.uint8)
    out = []

    def same(name, got, want):
        ok = got is not None and all(np.asarray(g).tobytes() == np.asarray(w).tobytes() for g, w in zip(got, want))
        if not ok and name not in out:
            out.append(name)
    for shape in ((cv2.MORPH_RECT, (1, 9)), (cv2.MORPH_RECT, (23, 1)), (cv2.MORPH_ELLIPSE, (7, 5))):
        el = cv2.getStructuringElement(*shape)
        for img in (grey, ink):
            for mode in range(4):
                same("morph", [fn["morph"](img, mode, el)], [cv2.morphologyEx(img, mode, el)])
    for conn in (8, 4):
        same("components", fn["components"](ink, conn), cv2.connectedComponentsWithStats(ink, connectivity=conn))
    a, b = round(0.9998 * (1 << npkernels.COEF_BITS)), round(-0.02 * (1 << npkernels.COEF_BITS))
    same("rotate", [fn["rotate"](grey, a, b)], [npkernels.rotate(grey, a, b)])
    ya, da = np.array([20.0, 90.5, 200.0]), rng.normal(0, 3, (3, grey.shape[1])).cumsum(1) / 4
    same("dewarp", [fn["dewarp"](grey, ya, da)], [npkernels.dewarp(grey, ya, da)])
    mapy = (np.arange(grey.shape[0])[:, None] + da[0][None, :]).astype(np.float32)
    x = np.broadcast_to(np.arange(grey.shape[1], dtype=np.int64)[None, :] << vision.SUB_BITS, grey.shape)
    y = np.rint(mapy.astype(np.float64) * (1 << vision.SUB_BITS)).astype(np.int64)
    same("warp_y", [fn["warp_y"](grey, np.ascontiguousarray(mapy))], [vision._sample(grey, x, y)])
    same("binarize", [fn["binarize"](grey, 120, 230)], [npkernels.binarize(grey, 120, 230)])
    bg = cv2.GaussianBlur(grey, (0, 0), 9)
    want = np.clip(grey.astype(np.float32) / np.maximum(bg.astype(np.float32), 1) * 255, 0, 255).astype(np.uint8)
    same("divide", [fn["divide"](grey, bg)], [want])
    lines, col = np.zeros((60, 48), np.uint8), np.zeros((60, 48), np.uint8)
    lines[10:50:9], col[:, 5:43] = 1, 1
    lines &= col
    taps = cv2.getGaussianKernel(9, 1.0, cv2.CV_32F).ravel().astype(np.float32)
    tpl = [(8, rng.random((30, 14)) < 0.5), (15, rng.random((22, 17)) < 0.5)]
    args = ((ink[:60, :48] | lines), lines, col, 4, taps, tpl, [(t, tx) for t in (0, 1) for tx in range(6, 24)])
    got, ref = fn["clef_screen"](*args), npkernels.clef_screen(*args)
    if got is None or ref is None or not np.allclose(got, ref, rtol=0, atol=1e-5):      # a screen: not the same bits
        out.append("clef_screen")
    return out


def install(lib: Path, dest: Path) -> None:
    """install: compare the library with the core, put it at dest (0644, in one step), and remove the libraries of other
    sources. RuntimeError when a kernel gives another answer. The comparison loads the file from its last folder: /tmp
    may be mounted noexec."""
    dest.parent.mkdir(mode=0o755, exist_ok=True)
    dest.parent.chmod(0o755)                         # the service user reads it, whatever the umask of root
    part = dest.with_name(f".{dest.name}.{os.getpid()}")
    try:
        shutil.copyfile(lib, part)
        part.chmod(0o644)
        bad = differences(part)
        if bad:
            raise RuntimeError(f"not installed: other output than OpenCV and numpy in {', '.join(bad)}")
        os.replace(part, dest)
    finally:
        part.unlink(missing_ok=True)
    for old in dest.parent.glob("libkernels-*.so"):
        if old != dest:
            old.unlink()


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="build-kernels.py", description="Build the Rust kernels for this computer.")
    p.add_argument("--check", action="store_true", help="report only, build nothing")
    a = p.parse_args(argv)
    dest = native.library(ROOT)
    rel = dest.relative_to(ROOT)
    if dest.is_file():
        print(f"kernels are built: {rel}")
        return 0
    cargo = find_cargo()
    if cargo is None:
        print(f"kernels are not built: cargo {MIN_RUST[0]}.{MIN_RUST[1]} or later is missing")
        return 4
    if a.check:
        print("kernels are not built for the current sources")
        return 3
    try:
        with tempfile.TemporaryDirectory(prefix="partitor-kernels-") as td:
            install(build(cargo, Path(td)), dest)
    except (RuntimeError, OSError, AttributeError, ImportError) as e:
        print(f"kernels are not built: {e}")
        return 1
    print(f"built the kernels: {rel}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
