// SPDX-License-Identifier: AGPL-3.0-or-later
// Copyright (C) 2026 Nathan Wilkes
// The WebAssembly kernels of partitor (kernels/ in the repository: Rust, simd128, about 30 KB). Runs in the Web
// Worker (worker.js) or in Node (tests). setupKernels(bytes) -> Promise<string> loads kernels.wasm and, when every
// export is there, sets the global partitorKernels (below) and answers "ok". It answers "no-simd" (and sets nothing)
// when the browser cannot run WebAssembly SIMD: the kernels are then only 3.6 times faster than OpenCV in Pyodide, and
// the engine keeps OpenCV and numpy. A file that does not load or lacks an export throws (the worker logs one line and
// goes on without kernels). The calls copy their input in and their output out; no state stays between them.
//   partitorKernels.morph(src, h, w, runs, mode)       src Uint8Array h*w, runs Int32Array (dy, x0, x1)*n, mode 0-3
//   partitorKernels.rotate(src, h, w, a, b)            a, b Number (round(cos|sin * 2^30)); -> Uint8Array h*w
//   partitorKernels.warpY(src, h, w, mapy)             mapy Float32Array h*w; -> Uint8Array h*w
//   partitorKernels.clefScores(a, lines, colmask, h, w, m, taps, meta, bits, cand)
//                                                      taps Float32Array, meta Int32Array (ty, th, tw, offset)*t,
//                                                      bits Uint8Array, cand Int32Array (template, tx)*n; -> Float64Array n
"use strict";
// the module of wasm-feature-detect "simd": one function that makes a v128 value
const SIMD_PROBE = new Uint8Array([0, 97, 115, 109, 1, 0, 0, 0, 1, 5, 1, 96, 0, 1, 123, 3, 2, 1, 0, 10, 10, 1, 8, 0, 65, 0, 253, 15, 253, 98, 11]);
const KERNEL_EXPORTS = ["memory", "alloc", "dealloc", "morph", "rotate", "warp_y", "clef_scores"];
async function setupKernels(bytes) {
  if (!WebAssembly.validate(SIMD_PROBE)) return "no-simd";
  const { instance } = await WebAssembly.instantiate(bytes, {});
  const X = instance.exports;
  for (const name of KERNEL_EXPORTS) if (!(name in X)) throw new Error(`kernels.wasm has no export ${name}`);
  // a buffer in the module's memory; the views are made after every alloc (a call may grow the memory)
  const put = arr => {
    const n = arr.byteLength, p = X.alloc(n);
    new Uint8Array(X.memory.buffer, p, n).set(new Uint8Array(arr.buffer, arr.byteOffset, n));
    return [p, n];
  };
  const take = (p, n, Type) => new Type(new Uint8Array(X.memory.buffer, p, n).slice().buffer);
  const free = bufs => { for (const [p, n] of bufs) X.dealloc(p, n); };
  const out = (bufs, f) => { try { return f(); } finally { free(bufs); } };
  globalThis.partitorKernels = {
    morph(src, h, w, runs, mode) {
      const bufs = [put(src), put(runs), [X.alloc(h * w), h * w]];
      return out(bufs, () => {
        X.morph(bufs[0][0], bufs[2][0], h, w, bufs[1][0], runs.length / 3, mode);
        return take(bufs[2][0], h * w, Uint8Array);
      });
    },
    rotate(src, h, w, a, b) {
      const bufs = [put(src), [X.alloc(h * w), h * w]];
      return out(bufs, () => {
        X.rotate(bufs[0][0], bufs[1][0], h, w, BigInt(a), BigInt(b));
        return take(bufs[1][0], h * w, Uint8Array);
      });
    },
    warpY(src, h, w, mapy) {
      const bufs = [put(src), put(mapy), [X.alloc(h * w), h * w]];
      return out(bufs, () => {
        X.warp_y(bufs[0][0], bufs[2][0], h, w, bufs[1][0]);
        return take(bufs[2][0], h * w, Uint8Array);
      });
    },
    clefScores(a, lines, colmask, h, w, m, taps, meta, bits, cand) {
      const n = cand.length / 2;
      const bufs = [put(a), put(lines), put(colmask), put(taps), put(meta), put(bits), put(cand), [X.alloc(8 * n), 8 * n]];
      return out(bufs, () => {
        X.clef_scores(bufs[0][0], bufs[1][0], bufs[2][0], h, w, m, bufs[3][0], taps.length, bufs[4][0], bufs[5][0],
                      n, bufs[6][0], bufs[7][0]);
        return take(bufs[7][0], 8 * n, Float64Array);
      });
    },
  };
  return "ok";
}
if (typeof module !== "undefined") module.exports = { setupKernels };
