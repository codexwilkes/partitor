// SPDX-License-Identifier: AGPL-3.0-or-later
// Copyright (C) 2026 Nathan Wilkes
// The WebAssembly kernels of partitor (kernels/ in the repository: Rust, simd128, about 71 KB). Runs in the Web
// Worker (worker.js) or in Node (tests). setupKernels(bytes) -> Promise<string> loads kernels.wasm and, when every
// export is there, sets the global partitorKernels (below) and answers "ok". It answers "no-simd" (and sets nothing)
// when the browser cannot run WebAssembly SIMD: the kernels are then only 3.6 times faster than OpenCV in Pyodide, and
// the engine keeps OpenCV and numpy. A file that does not load or lacks an export throws (the worker logs one line and
// goes on without kernels). The calls copy their input in and their output out; no state stays between them.
// An input is a C-contiguous numpy array (a PyProxy: its bytes are read through getBuffer(), 1.3.0) or a TypedArray.
// `into` is a C-contiguous, writable numpy array of the answer's size: the answer is copied into it (and the call
// gives undefined); without it the call gives a new TypedArray.
//   partitorKernels.morph(src, h, w, runs, mode, into)   src uint8 h*w, runs int32 (dy, x0, x1)*n, mode 0-3
//   partitorKernels.rotate(src, h, w, a, b, into)        a, b Number (round(cos|sin * 2^30)); answer uint8 h*w
//   partitorKernels.warpY(src, h, w, mapy, into)         mapy float32 h*w; answer uint8 h*w
//   partitorKernels.dewarp(src, h, w, ya, da, into)      ya float64 n, da float64 n*w; answer uint8 h*w (1.3.0)
//   partitorKernels.components(src, h, w, conn, labels)  labels int32 h*w (filled); -> [n, stats Int32Array 5n,
//                                                        centroids Float64Array 2n] (1.3.0)
//   partitorKernels.binarize(norm, h, w, otsu, guard, into)  norm uint8 h*w, otsu and guard whole numbers; answer
//                                                        uint8 h*w, 0 or 1
//   partitorKernels.divide(grey, bg, into)               grey and bg uint8 of one size; answer uint8 of that size
//   partitorKernels.clefScores(a, lines, colmask, h, w, m, taps, meta, bits, cand)
//                                                        taps float32, meta int32 (ty, th, tw, offset)*t,
//                                                        bits uint8, cand int32 (template, tx)*n; -> Float64Array n
"use strict";
// the module of wasm-feature-detect "simd": one function that makes a v128 value
const SIMD_PROBE = new Uint8Array([0, 97, 115, 109, 1, 0, 0, 0, 1, 5, 1, 96, 0, 1, 123, 3, 2, 1, 0, 10, 10, 1, 8, 0, 65, 0, 253, 15, 253, 98, 11]);
const KERNEL_EXPORTS = ["memory", "alloc", "dealloc", "morph", "rotate", "warp_y", "dewarp", "components", "binarize", "divide", "clef_scores"];
async function setupKernels(bytes) {
  if (!WebAssembly.validate(SIMD_PROBE)) return "no-simd";
  const { instance } = await WebAssembly.instantiate(bytes, {});
  const X = instance.exports;
  for (const name of KERNEL_EXPORTS) if (!(name in X)) throw new Error(`kernels.wasm has no export ${name}`);
  // the bytes of an argument and the function that releases them: a numpy array (PyProxy) through its buffer, or a
  // TypedArray. The view is used at once: nothing runs in Pyodide while a kernel call is going on.
  const bytesOf = arr => {
    if (arr && typeof arr.getBuffer === "function") {
      const b = arr.getBuffer();
      if (!b.c_contiguous) { b.release(); throw new Error("a kernel takes C-contiguous arrays only"); }
      return [new Uint8Array(b.data.buffer, b.data.byteOffset, b.data.byteLength), () => b.release()];
    }
    return [new Uint8Array(arr.buffer, arr.byteOffset, arr.byteLength), () => {}];
  };
  // a buffer in the module's memory with a copy of arr; the views are made after every alloc (a call may grow the memory)
  const put = arr => {
    const [src, release] = bytesOf(arr);
    try {
      const n = src.byteLength, p = X.alloc(n);
      new Uint8Array(X.memory.buffer, p, n).set(src);
      return [p, n];
    } finally { release(); }
  };
  const size = arr => {
    const [src, release] = bytesOf(arr);
    release();
    return src.byteLength;
  };
  const take = (p, n, Type) => new Type(new Uint8Array(X.memory.buffer, p, n).slice().buffer);
  // the answer: into the numpy array `into` when there is one (then undefined), else a new TypedArray
  const give = (p, n, Type, into) => {
    if (into === undefined || into === null) return take(p, n, Type);
    const [dst, release] = bytesOf(into);
    try {
      if (dst.byteLength !== n) throw new Error(`the answer has ${n} bytes, the array ${dst.byteLength}`);
      dst.set(new Uint8Array(X.memory.buffer, p, n));
    } finally { release(); }
    return undefined;
  };
  const free = bufs => { for (const [p, n] of bufs) X.dealloc(p, n); };
  const out = (bufs, f) => { try { return f(); } finally { free(bufs); } };
  globalThis.partitorKernels = {
    morph(src, h, w, runs, mode, into) {
      const bufs = [put(src), put(runs), [X.alloc(h * w), h * w]];
      return out(bufs, () => {
        X.morph(bufs[0][0], bufs[2][0], h, w, bufs[1][0], bufs[1][1] / 12, mode);
        return give(bufs[2][0], h * w, Uint8Array, into);
      });
    },
    rotate(src, h, w, a, b, into) {
      const bufs = [put(src), [X.alloc(h * w), h * w]];
      return out(bufs, () => {
        X.rotate(bufs[0][0], bufs[1][0], h, w, BigInt(a), BigInt(b));
        return give(bufs[1][0], h * w, Uint8Array, into);
      });
    },
    warpY(src, h, w, mapy, into) {
      const bufs = [put(src), put(mapy), [X.alloc(h * w), h * w]];
      return out(bufs, () => {
        X.warp_y(bufs[0][0], bufs[2][0], h, w, bufs[1][0]);
        return give(bufs[2][0], h * w, Uint8Array, into);
      });
    },
    dewarp(src, h, w, ya, da, into) {
      const bufs = [put(src), put(ya), put(da), [X.alloc(h * w), h * w]];
      return out(bufs, () => {
        X.dewarp(bufs[0][0], bufs[3][0], h, w, bufs[1][0], bufs[1][1] / 8, bufs[2][0]);
        return give(bufs[3][0], h * w, Uint8Array, into);
      });
    },
    components(src, h, w, conn, labels) {
      if (size(labels) !== 4 * h * w) throw new Error("components: labels must hold h * w int32");
      const bufs = [put(src), [X.alloc(4 * h * w), 4 * h * w]];
      return out(bufs, () => {
        const p = X.components(bufs[0][0], h, w, conn, bufs[1][0]);
        const n = new Uint32Array(X.memory.buffer, p, 1)[0];
        try {
          give(bufs[1][0], 4 * h * w, Int32Array, labels);
          return [n, take(p + 8 + 16 * n, 20 * n, Int32Array), take(p + 8, 16 * n, Float64Array)];
        } finally { X.dealloc(p, 8 + 36 * n); }
      });
    },
    binarize(norm, h, w, otsu, guard, into) {
      const bufs = [put(norm), [X.alloc(h * w), h * w]];
      return out(bufs, () => {
        X.binarize(bufs[0][0], bufs[1][0], h, w, otsu, guard);
        return give(bufs[1][0], h * w, Uint8Array, into);
      });
    },
    divide(grey, bg, into) {
      const n = size(grey);
      if (size(bg) !== n) throw new Error("divide: grey and bg have different sizes");
      const bufs = [put(grey), put(bg), [X.alloc(n), n]];
      return out(bufs, () => {
        X.divide(bufs[0][0], bufs[1][0], bufs[2][0], n);
        return give(bufs[2][0], n, Uint8Array, into);
      });
    },
    clefScores(a, lines, colmask, h, w, m, taps, meta, bits, cand) {
      const bufs = [put(a), put(lines), put(colmask), put(taps), put(meta), put(bits), put(cand)];
      const n = bufs[6][1] / 8;
      bufs.push([X.alloc(8 * n), 8 * n]);
      return out(bufs, () => {
        X.clef_scores(bufs[0][0], bufs[1][0], bufs[2][0], h, w, m, bufs[3][0], bufs[3][1] / 4, bufs[4][0], bufs[5][0],
                      n, bufs[6][0], bufs[7][0]);
        return take(bufs[7][0], 8 * n, Float64Array);
      });
    },
  };
  return "ok";
}
if (typeof module !== "undefined") module.exports = { setupKernels };
