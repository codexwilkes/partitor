<!-- SPDX-License-Identifier: AGPL-3.0-or-later -->
<!-- Copyright (C) 2026 Nathan Wilkes -->
# kernels

Our own Rust code for the heaviest pixel steps of partitor. For the browser version (`platforms/browser/`) it is compiled to one
WebAssembly file, `kernels.wasm` (about 71 KB, simd128), that the worker loads after the packages. On Linux
`partitor-install` can build it as a shared library (`platforms/linux/README.md`, 1.8.0); it is optional there.
Python calls it through `lib/partitor/kernelcalls.py`, which checks every input.
Every kernel gives the same bytes as the code of `lib/partitor` or the cv2 call that it replaces (integer arithmetic,
or floats with the same operations; cv2 and numpy stay the reference), except `clef_scores`, whose approximate scores only choose which
candidates cv2 computes exactly (`docs/DESIGN.md`, "Kernels of the browser").

- `morph`: erode, dilate, open, close with a kernel given as horizontal runs.
- `rotate`, `warp_y`: the integer bilinear sampler of `vision._sample` (deskew, dewarp). `rotate` finds the columns of each
  row whose source pixels are all in the image, and takes no edge test there; four white pixels give white (1.4.0).
- `dewarp` (1.3.0): the `np.interp` column loop of `vision.dewarp` and the sampler of `warp_y` in one call.
- `components` (1.3.0): `cv2.connectedComponentsWithStats` of OpenCV 4.11 (labels in its order, stats, centroids).
- `binarize` (1.5.0): the ink mask of `vision.binarize` (Otsu, or local ink below the paper guard).
- `divide` (1.5.0): the last step of `vision.flatten`, the page divided by its background.
- `clef_scores`: approximate scores of all clef template candidates of `clef._clef_once`. Since 1.5.0 no candidate is
  blurred: the score is a quadratic form of the glyph columns (the comment of the function gives the formula). Lines that are
  not whole rows, or a mask that is not whole columns, give NaN scores.
- `alloc`, `dealloc`: buffers in the WebAssembly memory (the caller copies in and out).

ABI of the functions since 1.3.0 (all pointers come from `alloc`; sizes in elements):

- `dewarp(src: *const u8, dst: *mut u8, h, w, ya: *const f64, n, da: *const f64)`: `src` and `dst` `h * w` bytes,
  `ya` `n` strictly increasing finite rows (at least 1), `da` `n * w` finite displacements (row `j` for track `j`).
- `components(src: *const u8, h, w, conn: u32, labels: *mut i32) -> *mut u8`: `conn` 8 or 4 (another value counts as
  8); `labels` gets `h * w` i32. The answer is a block of `8 + 36 * n` bytes: `n` (u32, then 4 bytes of padding), the
  `n` centroids (x, y as f64), the `n` stats rows (left, top, width, height, area as i32). The caller frees it with
  `dealloc(p, 8 + 36 * n)`.

- `binarize(src: *const u8, out: *mut u8, h, w, otsu: i32, guard: i32)`: `src` and `out` `h * w` bytes; `out` gets 1 for ink
  (`src < otsu`, or `src < guard` and local ink), else 0.
- `divide(grey: *const u8, bg: *const u8, out: *mut u8, n)`: `n` bytes each.

C ABI, no wasm-bindgen, no state, no threads. Build (needs the toolchain of `rust-toolchain.toml`, installed by
`rustup`): `platforms/browser/build-browser.py` runs
`RUSTFLAGS="-C target-feature=+simd128" cargo build --release --target wasm32-unknown-unknown` and copies the file to
`dist/kernels.wasm` (`--no-kernels` skips it). The Python tests build `libkernels.so` the same way for the host
(`tests/kernels_lib.py`, with the ctypes class of `platforms/linux`). Tests: `cargo test` and `cargo clippy -- -D warnings` in this folder.
