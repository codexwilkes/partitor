<!-- SPDX-License-Identifier: AGPL-3.0-or-later -->
<!-- Copyright (C) 2026 Nathan Wilkes -->
# kernels

Our own Rust code for the browser version of partitor (`platforms/browser/`). It is compiled to one
WebAssembly file, `kernels.wasm` (about 30 KB, simd128), that the worker loads after the packages.
Every kernel gives the same bytes as the code of `lib/partitor` that it replaces (integer arithmetic;
cv2 and numpy stay the reference), except `clef_scores`, whose approximate scores only choose which
candidates cv2 computes exactly (`docs/DESIGN.md`, "Kernels of the browser").

- `morph`: erode, dilate, open, close with a kernel given as horizontal runs.
- `rotate`, `warp_y`: the integer bilinear sampler of `vision._sample` (deskew, dewarp).
- `clef_scores`: approximate scores of all clef template candidates of `clef._clef_once`.
- `alloc`, `dealloc`: buffers in the WebAssembly memory (the caller copies in and out).

C ABI, no wasm-bindgen, no state, no threads. Build (needs the toolchain of `rust-toolchain.toml`, installed by
`rustup`): `platforms/browser/build-browser.py` runs
`RUSTFLAGS="-C target-feature=+simd128" cargo build --release --target wasm32-unknown-unknown` and copies the file to
`dist/kernels.wasm` (`--no-kernels` skips it). The Python tests build `libkernels.so` the same way for the host
(`tests/kernels_lib.py`, ctypes). Tests: `cargo test` and `cargo clippy -- -D warnings` in this folder.
