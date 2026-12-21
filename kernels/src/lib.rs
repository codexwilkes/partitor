// SPDX-License-Identifier: AGPL-3.0-or-later
// Copyright (C) 2026 Nathan Wilkes
//! Kernels of the browser version of partitor (README.md).
//!
//! C ABI, no wasm-bindgen, no state. The caller (platforms/browser/partitor_browser/pack.py, through
//! web/worker.js) allocates with `alloc`, copies the input in, calls, copies the output out and frees with
//! `dealloc`. Every pointer must be valid for the sizes given: there is no check (a wrong size traps in
//! WebAssembly, `panic = "abort"`). The Python side checks dtype, shape and size before it calls.
//!
//! Exact kernels (the same bytes as the Python code they replace): `morph`, `rotate`, `warp_y`.
//! Approximate kernel: `clef_scores` (the engine computes the exact score with cv2 for every candidate that can win).

#[inline(always)]
fn fold(erode: bool, dst: &mut [u8], a: &[u8]) {
    if erode {
        for (d, s) in dst.iter_mut().zip(a) { *d = (*d).min(*s); }
    } else {
        for (d, s) in dst.iter_mut().zip(a) { *d = (*d).max(*s); }
    }
}

#[inline(always)]
fn step(erode: bool, out: &mut [u8], a: &[u8], b: &[u8]) {
    if erode {
        for ((o, x), y) in out.iter_mut().zip(a).zip(b) { *o = (*x).min(*y); }
    } else {
        for ((o, x), y) in out.iter_mut().zip(a).zip(b) { *o = (*x).max(*y); }
    }
}

/// hwin: per pixel x, the min (erode) or max over src[x + x0 .. x + x1 - 1], outside = fill.
fn hwin(erode: bool, src: &[u8], h: usize, w: usize, x0: i32, x1: i32, out: &mut [u8]) {
    let fill: u8 = if erode { 255 } else { 0 };
    let l = (x1 - x0) as usize;
    let pl = (-x0).max(0) as usize;
    let pr = (x1 - 1).max(0) as usize;
    let pw = w + pl + pr;
    let mut a = vec![fill; pw];
    let mut b = vec![fill; pw];
    let s = (x0 + pl as i32) as usize;
    for y in 0..h {
        a[..pl].fill(fill);
        a[pl..pl + w].copy_from_slice(&src[y * w..(y + 1) * w]);
        a[pl + w..].fill(fill);
        let mut len = pw;
        let mut n = 1usize;
        while 2 * n <= l {
            len -= n;
            step(erode, &mut b[..len], &a[..len], &a[n..n + len]);
            std::mem::swap(&mut a, &mut b);
            n *= 2;
        }
        if n < l {
            let m = l - n;
            len -= m;
            step(erode, &mut b[..len], &a[..len], &a[m..m + len]);
            std::mem::swap(&mut a, &mut b);
        }
        out[y * w..(y + 1) * w].copy_from_slice(&a[s..s + w]);
    }
}

fn pass(erode: bool, src: &[u8], dst: &mut [u8], h: usize, w: usize, runs: &[i32]) {
    let fill: u8 = if erode { 255 } else { 0 };
    dst.fill(fill);
    let mut cache: Vec<((i32, i32), Vec<u8>)> = Vec::new();
    for &[dy, x0, x1] in runs.as_chunks::<3>().0 {
        let idx = match cache.iter().position(|(k, _)| *k == (x0, x1)) {
            Some(i) => i,
            None => {
                let mut hw = vec![0u8; h * w];
                hwin(erode, src, h, w, x0, x1, &mut hw);
                cache.push(((x0, x1), hw));
                cache.len() - 1
            }
        };
        let hw = &cache[idx].1;
        let lo = (-dy).max(0) as usize;
        let hi = (h as i32 - dy).min(h as i32).max(0) as usize;
        for y in lo..hi {
            let sy = (y as i32 + dy) as usize;
            fold(erode, &mut dst[y * w..(y + 1) * w], &hw[sy * w..(sy + 1) * w]);
        }
    }
}

/// Grey-level morphology of a kernel given as horizontal runs, the same bytes as `cv2.morphologyEx`
/// (default anchor and border: a pixel outside the image is 255 for erode, 0 for dilate).
///
/// `runs` holds `nruns` triples `(dy, x0, x1)`: the kernel has the pixels `(dy, x)` for `x0 <= x < x1`
/// relative to the anchor (so a 1 x L rectangle is `(0, -(L/2), L - L/2)`). `mode`: 0 erode, 1 dilate,
/// 2 open (erode, then dilate), 3 close (dilate, then erode); another value leaves `dst` as it was.
/// Bool images go in as 0/1 bytes and come out the same.
///
/// # Safety
/// `src` and `dst` point to `h * w` bytes (not the same buffer), `runs` to `3 * nruns` i32.
#[no_mangle]
pub unsafe extern "C" fn morph(src: *const u8, dst: *mut u8, h: usize, w: usize,
                               runs: *const i32, nruns: usize, mode: u32) {
    let src = std::slice::from_raw_parts(src, h * w);
    let dst = std::slice::from_raw_parts_mut(dst, h * w);
    let runs = std::slice::from_raw_parts(runs, 3 * nruns);
    match mode {
        0 => pass(true, src, dst, h, w, runs),
        1 => pass(false, src, dst, h, w, runs),
        2 | 3 => {
            let first = mode == 2; // open: erode then dilate; close: dilate then erode
            let mut tmp = vec![0u8; h * w];
            pass(first, src, &mut tmp, h, w, runs);
            pass(!first, &tmp, dst, h, w, runs);
        }
        _ => {}
    }
}

/// A buffer of `n` bytes (at least 1) in the memory of the module, aligned to 8 bytes, for the caller to fill and
/// to pass back (the f32, i32 and f64 arrays of the other kernels are read from such buffers).
#[no_mangle]
pub extern "C" fn alloc(n: usize) -> *mut u8 {
    let mut v = Vec::<u64>::with_capacity(n.div_ceil(8).max(1));
    let p = v.as_mut_ptr() as *mut u8;
    std::mem::forget(v);
    p
}

/// Frees a buffer.
///
/// # Safety
/// `p` comes from `alloc(n)` with the same `n`, and is not used again.
#[no_mangle]
pub unsafe extern "C" fn dealloc(p: *mut u8, n: usize) {
    drop(Vec::from_raw_parts(p as *mut u64, 0, n.div_ceil(8).max(1)));
}

// ---- integer bilinear resampling: same arithmetic as vision._sample (SUB_BITS = 10) ----
const SB: i64 = 10;
const S: i64 = 1 << SB;

#[inline(always)]
fn samp(src: &[u8], h: i64, w: i64, x: i64, y: i64) -> u8 {
    let (xi, yi, fx, fy) = (x >> SB, y >> SB, x & (S - 1), y & (S - 1));
    if xi < -1 || xi > w - 1 || yi < -1 || yi > h - 1 {
        return 255;
    }
    let g = |yy: i64, xx: i64| -> i64 {
        if yy >= 0 && yy < h && xx >= 0 && xx < w { src[(yy * w + xx) as usize] as i64 } else { 255 }
    };
    let top = g(yi, xi) * (S - fx) + g(yi, xi + 1) * fx;
    let bot = g(yi + 1, xi) * (S - fx) + g(yi + 1, xi + 1) * fx;
    ((top * (S - fy) + bot * fy + (1 << (2 * SB - 1))) >> (2 * SB)) as u8
}

/// `vision.rotate` for an angle of 0.05 degrees or more: the grey image turned about its centre with the
/// integer bilinear sampler (`vision._sample`, 10 fractional bits, paper 255 outside). `a` and `b` are
/// `round(cos * 2^30)` and `round(sin * 2^30)` of the angle, as the Python code computes them.
///
/// # Safety
/// `src` and `dst` point to `h * w` bytes (not the same buffer).
#[no_mangle]
pub unsafe extern "C" fn rotate(src: *const u8, dst: *mut u8, h: usize, w: usize, a: i64, b: i64) {
    let src = std::slice::from_raw_parts(src, h * w);
    let dst = std::slice::from_raw_parts_mut(dst, h * w);
    let (hi, wi) = (h as i64, w as i64);
    let sh = 30 + 1 - SB;
    let half = 1i64 << (sh - 1);
    for y in 0..hi {
        let dy = 2 * y - hi;
        let row = &mut dst[(y * wi) as usize..((y + 1) * wi) as usize];
        for (x, o) in row.iter_mut().enumerate() {
            let dx = 2 * x as i64 - wi;
            let sx = (a * dx - b * dy + (wi << 30) + half) >> sh;
            let sy = (b * dx + a * dy + (hi << 30) + half) >> sh;
            *o = samp(src, hi, wi, sx, sy);
        }
    }
}

/// The resampling of `vision.dewarp`: pixel `(y, x)` of `dst` is the sample of `src` at column `x` and row
/// `rint(mapy[y, x] * 1024) / 1024` (ties to even, as `np.rint`), with the same sampler as `rotate`.
///
/// # Safety
/// `src` and `dst` point to `h * w` bytes (not the same buffer), `mapy` to `h * w` f32.
#[no_mangle]
pub unsafe extern "C" fn warp_y(src: *const u8, dst: *mut u8, h: usize, w: usize, mapy: *const f32) {
    let src = std::slice::from_raw_parts(src, h * w);
    let dst = std::slice::from_raw_parts_mut(dst, h * w);
    let mapy = std::slice::from_raw_parts(mapy, h * w);
    let (hi, wi) = (h as i64, w as i64);
    for y in 0..h {
        for x in 0..w {
            let yq = ((mapy[y * w + x] as f64) * 1024.0).round_ties_even() as i64;
            dst[y * w + x] = samp(src, hi, wi, (x as i64) << SB, yq);
        }
    }
}

// ---- clef shortlist: approximate normalised cross-correlation scores of all template candidates ----
// Approximation of clef._clef_once (GaussianBlur float32, reflect101): bT = blur(lines) + blur(P), P = the glyph part
// that is not already a line pixel. Only blur(P) is computed per candidate, on its support (glyph box + kernel radius).
// Sums in f64. Used only to choose which candidates the exact (cv2) score is computed for.
#[inline(always)]
fn refl(i: isize, n: isize) -> usize {
    // BORDER_REFLECT_101: gfedcb|abcdefgh|gfedcba
    if n == 1 { return 0; }
    let mut i = i;
    loop {
        if i < 0 { i = -i; } else if i >= n { i = 2 * (n - 1) - i; } else { return i as usize; }
    }
}

fn blur_full(src: &[f32], h: usize, w: usize, k: &[f32]) -> Vec<f32> {
    let r = (k.len() / 2) as isize;
    let mut hz = vec![0f32; h * w];
    let mut ext = vec![0f32; w + 2 * r as usize];
    for y in 0..h {
        for (e, i) in ext.iter_mut().zip(-r..(w as isize + r)) { *e = src[y * w + refl(i, w as isize)]; }
        let row = &mut hz[y * w..(y + 1) * w];
        for (t, kt) in k.iter().enumerate() {
            for (o, e) in row.iter_mut().zip(&ext[t..t + w]) { *o += kt * e; }
        }
    }
    let mut out = vec![0f32; h * w];
    for y in 0..h {
        let row = &mut out[y * w..(y + 1) * w];
        for (t, kt) in k.iter().enumerate() {
            let j = refl(y as isize + t as isize - r, h as isize);
            for (o, e) in row.iter_mut().zip(&hz[j * w..(j + 1) * w]) { *o += kt * e; }
        }
    }
    out
}

/// Approximate scores of the candidates of `clef._clef_once`: `out[i]` is the normalised cross-correlation of the
/// blurred ink `a` and the blurred template mask of candidate `i` (float32 blur as cv2, f64 sums). The error
/// against the exact cv2 score was 3.0e-7 at most on 699 real calls; the engine takes it as a screen only
/// (`clef._clef_once`: the exact score is computed for every candidate within EPS of the best of its label).
///
/// `a`, `lines`, `colmask`: `h * w` 0/1 bytes (`a` and `lines` padded by `m` columns each side; the score
/// uses the columns `m..w - m`). `taps`: the `ksize` float32 taps of the Gaussian (odd `ksize`). Templates:
/// `tpl_meta` has 4 i32 per template `(ty, th, tw, offset)`, `tpl_bits` holds each template as `th * tw`
/// 0/1 bytes at its offset. `cand` has `ncand` pairs `(template index, tx)`. A candidate without a window
/// (empty rows or columns), and a call with `w < 2 * m` or no pixels, give 0.0.
///
/// # Safety
/// All pointers are valid for the sizes given; template indexes and offsets are inside the arrays.
#[no_mangle]
pub unsafe extern "C" fn clef_scores(a: *const u8, lines: *const u8, colmask: *const u8, h: usize, w: usize, m: usize,
                                     taps: *const f32, ksize: usize, tpl_meta: *const i32, tpl_bits: *const u8,
                                     ncand: usize, cand: *const i32, out: *mut f64) {
    let a = std::slice::from_raw_parts(a, h * w);
    let lines = std::slice::from_raw_parts(lines, h * w);
    let colmask = std::slice::from_raw_parts(colmask, h * w);
    let k = std::slice::from_raw_parts(taps, ksize);
    let tm = |i: usize| -> (i32, usize, usize, usize) {
        let p = std::slice::from_raw_parts(tpl_meta.add(4 * i), 4);
        (p[0], p[1] as usize, p[2] as usize, p[3] as usize)
    };
    let cand = std::slice::from_raw_parts(cand, 2 * ncand);
    let out = std::slice::from_raw_parts_mut(out, ncand);
    let r = ksize / 2;
    if h == 0 || w < 2 * m + 1 || ksize == 0 {
        out.fill(0.0);
        return;
    }
    let (c0, c1) = (m, w - m);                       // crop columns
    let n = (h * (c1 - c0)) as f64;
    // blurs of A and of the lines, cropped sums
    let af: Vec<f32> = a.iter().map(|&v| v as f32).collect();
    let lf: Vec<f32> = lines.iter().zip(colmask).map(|(&l, &c)| (l != 0 && c != 0) as u8 as f32).collect();
    let ba = blur_full(&af, h, w, k);
    let lc = blur_full(&lf, h, w, k);
    let mut sum_a = 0f64;
    for y in 0..h { for x in c0..c1 { sum_a += ba[y * w + x] as f64; } }
    let mean_a = sum_a / n;
    let (mut na2, mut sla, mut sl, mut sl2) = (0f64, 0f64, 0f64, 0f64);
    let mut bap = vec![0f32; h * w];                  // bA - mean (crop)
    for y in 0..h {
        for x in c0..c1 {
            let i = y * w + x;
            let v = ba[i] as f64 - mean_a;
            bap[i] = v as f32;
            na2 += v * v;
            let l = lc[i] as f64;
            sla += v * l; sl += l; sl2 += l * l;
        }
    }
    let na = na2.sqrt();
    let mut ext = vec![0f32; w + 2 * r];
    let mut hz: Vec<f32> = Vec::new();
    let mut acc: Vec<f32> = Vec::new();
    for ci in 0..ncand {
        let (ti, tx) = (cand[2 * ci] as usize, cand[2 * ci + 1] as usize);
        let (ty, th, tw, off) = tm(ti);
        let bits = std::slice::from_raw_parts(tpl_bits.add(off), th * tw);
        let ys0 = ty.max(0) as usize;
        let ys1 = ((ty as isize + th as isize).min(h as isize)).max(0) as usize;
        let xs1 = w.min(tx + tw);
        // region of Q: glyph box + radius, inside the crop for columns
        let ry0 = ys0.saturating_sub(r);
        let ry1 = (ys1 + r).min(h);
        let rx0 = c0.max(tx.saturating_sub(r));
        let rx1 = c1.min(xs1 + r);
        if ys1 <= ys0 || rx1 <= rx0 { out[ci] = 0.0; continue; }
        let nc = rx1 - rx0;
        let nr = ys1 - ys0;
        hz.clear(); hz.resize(nr * nc, 0.0);
        // horizontal pass of the glyph rows (P = glyph & colmask & !lines)
        for j in ys0..ys1 {
            let base = rx0 as isize - r as isize;
            for (e, idx) in ext[..nc + 2 * r].iter_mut().zip(base..base + (nc + 2 * r) as isize) {
                let c = refl(idx, w as isize);
                *e = if c >= tx && c < xs1 {
                    let g = bits[(j as isize - ty as isize) as usize * tw + (c - tx)];
                    (g != 0 && colmask[j * w + c] != 0 && lines[j * w + c] == 0) as u8 as f32
                } else { 0.0 };
            }
            let row = &mut hz[(j - ys0) * nc..(j - ys0 + 1) * nc];
            for (t, kt) in k.iter().enumerate() {
                for (o, e) in row.iter_mut().zip(&ext[t..t + nc]) { *o += kt * e; }
            }
        }
        // vertical pass and sums
        let (mut sq, mut slq, mut sqq, mut saq) = (0f64, 0f64, 0f64, 0f64);
        acc.clear(); acc.resize(nc, 0.0);
        for y in ry0..ry1 {
            acc.fill(0.0);
            for (t, kt) in k.iter().enumerate() {
                let j = refl(y as isize + t as isize - r as isize, h as isize);
                if j >= ys0 && j < ys1 {
                    for (o, e) in acc.iter_mut().zip(&hz[(j - ys0) * nc..(j - ys0 + 1) * nc]) { *o += kt * e; }
                }
            }
            let (lrow, arow) = (&lc[y * w + rx0..y * w + rx1], &bap[y * w + rx0..y * w + rx1]);
            for ((q, l), a_) in acc.iter().zip(lrow).zip(arow) {
                let q = *q as f64;
                sq += q; slq += q * (*l as f64); sqq += q * q; saq += q * (*a_ as f64);
            }
        }
        let s1 = sl + sq;
        let s2 = sl2 + 2.0 * slq + sqq;
        let s3 = sla + saq;
        let var = s2 - s1 * s1 / n;
        let den = if var > 0.0 { var.sqrt() * na } else { 0.0 };
        out[ci] = if den > 1e-300 { s3 / den } else { 0.0 };
    }
}

#[cfg(test)]
mod tests {
    //! Each kernel against a naive reference, on random and edge input (the grids of the Python tests,
    //! `tests/test_kernels.py`, which compare with cv2 and with the numpy code of `lib/partitor`).
    use super::*;

    struct Rng(u64);
    impl Rng {
        fn next(&mut self) -> u64 {
            self.0 ^= self.0 << 13;
            self.0 ^= self.0 >> 7;
            self.0 ^= self.0 << 17;
            self.0
        }
        fn below(&mut self, n: u64) -> u64 { self.next() % n }
        fn bytes(&mut self, n: usize, kind: u8) -> Vec<u8> {
            (0..n).map(|_| match kind { 0 => 0, 1 => 1, 2 => self.below(2) as u8, _ => self.below(256) as u8 }).collect()
        }
    }

    // ---- morph: per pixel, min or max over the kernel pixels, written out
    fn naive_pass(erode: bool, src: &[u8], h: usize, w: usize, runs: &[i32]) -> Vec<u8> {
        let fill = if erode { 255u8 } else { 0 };
        let mut out = vec![0u8; h * w];
        for y in 0..h as i32 {
            for x in 0..w as i32 {
                let mut v = fill;
                for &[dy, rx0, rx1] in runs.as_chunks::<3>().0 {
                    for dx in rx0..rx1 {
                        let (sy, sx) = (y + dy, x + dx);
                        let p = if sy >= 0 && sy < h as i32 && sx >= 0 && sx < w as i32 { src[sy as usize * w + sx as usize] } else { fill };
                        v = if erode { v.min(p) } else { v.max(p) };
                    }
                }
                out[y as usize * w + x as usize] = v;
            }
        }
        out
    }

    fn naive_morph(mode: u32, src: &[u8], h: usize, w: usize, runs: &[i32]) -> Vec<u8> {
        match mode {
            0 => naive_pass(true, src, h, w, runs),
            1 => naive_pass(false, src, h, w, runs),
            2 => naive_pass(false, &naive_pass(true, src, h, w, runs), h, w, runs),
            _ => naive_pass(true, &naive_pass(false, src, h, w, runs), h, w, runs),
        }
    }

    fn rect_runs(kh: i32, kw: i32) -> Vec<i32> {
        (0..kh).flat_map(|i| [i - kh / 2, -(kw / 2), kw - kw / 2]).collect()
    }

    fn ellipse_runs(kh: i32, kw: i32) -> Vec<i32> {
        // a filled ellipse in a kh x kw box, one run a row (any shape with one run a row does)
        let (cy, cx) = ((kh - 1) as f64 / 2.0, (kw - 1) as f64 / 2.0);
        let mut v = Vec::new();
        for i in 0..kh {
            let dy = if kh > 1 { (i as f64 - cy) / (kh as f64 / 2.0) } else { 0.0 };
            let half = ((1.0 - dy * dy).max(0.0)).sqrt() * (kw as f64 / 2.0);
            let (a, b) = ((cx - half).round().max(0.0) as i32, (cx + half).round().min((kw - 1) as f64) as i32);
            v.extend([i - kh / 2, a - kw / 2, b + 1 - kw / 2]);
        }
        v
    }

    fn run_morph(mode: u32, src: &[u8], h: usize, w: usize, runs: &[i32]) -> Vec<u8> {
        let mut dst = vec![7u8; h * w];
        unsafe { morph(src.as_ptr(), dst.as_mut_ptr(), h, w, runs.as_ptr(), runs.len() / 3, mode) };
        dst
    }

    #[test]
    fn morph_equals_the_naive_reference_on_the_grid() {
        let mut rng = Rng(0x9E3779B97F4A7C15);
        let sizes = [(1, 1), (1, 9), (9, 1), (5, 7), (13, 31), (24, 17)];
        for &(h, w) in &sizes {
            for kind in 0..4u8 {
                let src = rng.bytes(h * w, kind);
                for kh in [1, 2, 3, 6, 9, 21, 30] {
                    for kw in [1, 2, 3, 8, 17, 21, 40] {
                        for runs in [rect_runs(kh, kw), ellipse_runs(kh, kw)] {
                            for mode in 0..4 {
                                assert_eq!(run_morph(mode, &src, h, w, &runs), naive_morph(mode, &src, h, w, &runs),
                                           "mode {mode} image {h}x{w} kind {kind} kernel {kh}x{kw}");
                            }
                        }
                    }
                }
            }
        }
    }

    #[test]
    fn morph_of_a_bool_image_stays_0_or_1_and_an_unknown_mode_changes_nothing() {
        let mut rng = Rng(5);
        let src = rng.bytes(20 * 20, 2);
        let out = run_morph(3, &src, 20, 20, &ellipse_runs(9, 9));
        assert!(out.iter().all(|&v| v <= 1));
        assert_eq!(run_morph(9, &src, 20, 20, &rect_runs(3, 3)), vec![7u8; 400]);
    }

    // ---- rotate and warp_y: the sampler with explicit corners and i128
    fn naive_sample(src: &[u8], h: i64, w: i64, x: i64, y: i64) -> u8 {
        let (xi, yi) = (x.div_euclid(1024), y.div_euclid(1024));
        let (fx, fy) = (x.rem_euclid(1024) as i128, y.rem_euclid(1024) as i128);
        if xi < -1 || xi > w - 1 || yi < -1 || yi > h - 1 { return 255; }
        let px = |yy: i64, xx: i64| -> i128 { if yy < 0 || yy >= h || xx < 0 || xx >= w { 255 } else { src[(yy * w + xx) as usize] as i128 } };
        let top = px(yi, xi) * (1024 - fx) + px(yi, xi + 1) * fx;
        let bot = px(yi + 1, xi) * (1024 - fx) + px(yi + 1, xi + 1) * fx;
        ((top * (1024 - fy) + bot * fy + (1 << 19)).div_euclid(1 << 20)) as u8
    }

    fn naive_rotate(src: &[u8], h: usize, w: usize, a: i64, b: i64) -> Vec<u8> {
        let (hi, wi) = (h as i64, w as i64);
        let mut out = vec![0u8; h * w];
        for y in 0..hi {
            for x in 0..wi {
                let (dx, dy) = (2 * x - wi, 2 * y - hi);
                let sx = (a as i128 * dx as i128 - b as i128 * dy as i128 + ((wi as i128) << 30) + (1i128 << 20)).div_euclid(1i128 << 21) as i64;
                let sy = (b as i128 * dx as i128 + a as i128 * dy as i128 + ((hi as i128) << 30) + (1i128 << 20)).div_euclid(1i128 << 21) as i64;
                out[(y * wi + x) as usize] = naive_sample(src, hi, wi, sx, sy);
            }
        }
        out
    }

    #[test]
    fn rotate_equals_the_naive_reference() {
        let mut rng = Rng(77);
        for &(h, w) in &[(1usize, 1usize), (1, 8), (8, 1), (13, 29), (40, 25)] {
            let src = rng.bytes(h * w, 3);
            for deg in [0.05f64, 0.3, 1.0, -0.7, 2.5, 7.0, -12.5] {
                let t = deg.to_radians();
                let (a, b) = ((t.cos() * (1u64 << 30) as f64).round() as i64, (t.sin() * (1u64 << 30) as f64).round() as i64);
                let mut dst = vec![0u8; h * w];
                unsafe { rotate(src.as_ptr(), dst.as_mut_ptr(), h, w, a, b) };
                assert_eq!(dst, naive_rotate(&src, h, w, a, b), "{h}x{w} {deg} deg");
            }
        }
    }

    #[test]
    fn warp_y_equals_the_naive_reference_with_ties_to_even() {
        let mut rng = Rng(99);
        for &(h, w) in &[(1usize, 1usize), (5, 1), (1, 6), (17, 23), (30, 11)] {
            let src = rng.bytes(h * w, 3);
            let mut mapy = vec![0f32; h * w];
            for (i, m) in mapy.iter_mut().enumerate() {
                let y = (i / w) as f32;
                *m = match rng.below(4) {
                    0 => y + (rng.below(9) as f32 - 4.0) + 0.5 / 1024.0,         // a tie of the rounding
                    1 => y + (rng.below(2000) as f32 - 1000.0) / 100.0,
                    2 => y - 3.0 * h as f32 + rng.below(100) as f32,             // far outside
                    _ => y,
                };
            }
            let mut dst = vec![0u8; h * w];
            unsafe { warp_y(src.as_ptr(), dst.as_mut_ptr(), h, w, mapy.as_ptr()) };
            for y in 0..h {
                for x in 0..w {
                    let yq = (mapy[y * w + x] as f64 * 1024.0).round_ties_even() as i64;
                    assert_eq!(dst[y * w + x], naive_sample(&src, h as i64, w as i64, (x as i64) << 10, yq), "{h}x{w} at {y},{x}");
                }
            }
        }
    }

    #[test]
    fn alloc_and_dealloc_round_trip() {
        for n in [0usize, 1, 7, 4096] {
            let p = alloc(n);
            assert!(!p.is_null());
            unsafe { std::slice::from_raw_parts_mut(p, n).fill(3); dealloc(p, n) };
        }
    }

    // ---- clef_scores: the score of every candidate with an f64 blur written out
    fn gauss(sig: f64) -> Vec<f32> {
        let ks = ((sig * 8.0 + 1.0).round() as usize) | 1;
        let r = (ks / 2) as f64;
        let v: Vec<f64> = (0..ks).map(|i| (-((i as f64 - r) * (i as f64 - r)) / (2.0 * sig * sig)).exp()).collect();
        let s: f64 = v.iter().sum();
        v.iter().map(|x| (x / s) as f32).collect()
    }

    fn blur64(src: &[f64], h: usize, w: usize, k: &[f32]) -> Vec<f64> {
        let r = (k.len() / 2) as isize;
        let at = |y: isize, x: isize| src[refl(y, h as isize) * w + refl(x, w as isize)];
        let mut hz = vec![0f64; h * w];
        for y in 0..h as isize {
            for x in 0..w as isize {
                hz[y as usize * w + x as usize] = k.iter().enumerate().map(|(t, kt)| *kt as f64 * at(y, x + t as isize - r)).sum();
            }
        }
        let at2 = |y: isize, x: usize| hz[refl(y, h as isize) * w + x];
        let mut out = vec![0f64; h * w];
        for y in 0..h as isize {
            for x in 0..w {
                out[y as usize * w + x] = k.iter().enumerate().map(|(t, kt)| *kt as f64 * at2(y + t as isize - r, x)).sum();
            }
        }
        out
    }

    #[test]
    fn clef_scores_equal_a_float64_reference() {
        let mut rng = Rng(2024);
        let (h, cols, m) = (34usize, 30usize, 3usize);
        let w = cols + 2 * m;
        let a: Vec<u8> = (0..h * w).map(|i| if (i % w) >= m && (i % w) < w - m && rng.below(5) == 0 { 1 } else { 0 }).collect();
        let colmask: Vec<u8> = (0..h * w).map(|i| ((i % w) >= m && (i % w) < w - m) as u8).collect();
        let mut lines = vec![0u8; h * w];
        for ly in [6usize, 10, 14, 18, 22] {
            for x in 0..w { for dy in 0..2 { lines[(ly + dy) * w + x] = colmask[ly * w + x]; } }
        }
        let taps = gauss(2.0);
        // two templates: a blob and a thin bar; one reaches above the top (ty < 0) and one below
        let tpls: Vec<(i32, usize, usize, Vec<u8>)> = vec![
            (-3, 12, 9, rng.bytes(12 * 9, 2)),
            (20, 18, 6, rng.bytes(18 * 6, 2)),
        ];
        let mut meta = Vec::new();
        let mut bits = Vec::new();
        for (ty, th, tw, b) in &tpls {
            meta.extend([*ty, *th as i32, *tw as i32, bits.len() as i32]);
            bits.extend_from_slice(b);
        }
        let cand: Vec<i32> = vec![0, 0, 0, 2, 0, 4, 1, 0, 1, 3, 1, 6, 1, 25];
        let ncand = cand.len() / 2;
        let mut out = vec![9f64; ncand];
        unsafe {
            clef_scores(a.as_ptr(), lines.as_ptr(), colmask.as_ptr(), h, w, m, taps.as_ptr(), taps.len(), meta.as_ptr(), bits.as_ptr(),
                        ncand, cand.as_ptr(), out.as_mut_ptr());
        }
        let af: Vec<f64> = a.iter().map(|&v| v as f64).collect();
        let ba_full = blur64(&af, h, w, &taps);
        let crop = |v: &[f64]| -> Vec<f64> { (0..h).flat_map(|y| (m..w - m).map(move |x| (y, x))).map(|(y, x)| v[y * w + x]).collect() };
        let mut ba = crop(&ba_full);
        let mean = ba.iter().sum::<f64>() / ba.len() as f64;
        ba.iter_mut().for_each(|v| *v -= mean);
        let na = ba.iter().map(|v| v * v).sum::<f64>().sqrt();
        for ci in 0..ncand {
            let (ti, tx) = (cand[2 * ci] as usize, cand[2 * ci + 1] as usize);
            let (ty, th, tw, ref b) = tpls[ti];
            let mut t: Vec<u8> = lines.clone();
            for yy in 0..th as i32 {
                let y = ty + yy;
                if y < 0 || y >= h as i32 { continue; }
                for xx in 0..tw {
                    if tx + xx < w && b[yy as usize * tw + xx] != 0 { t[y as usize * w + tx + xx] = 1; }
                }
            }
            let tf: Vec<f64> = t.iter().zip(&colmask).map(|(&v, &c)| (v != 0 && c != 0) as u8 as f64).collect();
            let mut bt = crop(&blur64(&tf, h, w, &taps));
            let mt = bt.iter().sum::<f64>() / bt.len() as f64;
            bt.iter_mut().for_each(|v| *v -= mt);
            let den = bt.iter().map(|v| v * v).sum::<f64>().sqrt() * na;
            let want = if den > 0.0 { ba.iter().zip(&bt).map(|(x, y)| x * y).sum::<f64>() / den } else { 0.0 };
            assert!((out[ci] - want).abs() < 1e-4, "candidate {ci}: kernel {} reference {want}", out[ci]);
        }
    }

    #[test]
    fn clef_scores_of_a_degenerate_call_are_zero() {
        let taps = gauss(1.0);
        let (a, lines, colmask) = (vec![0u8; 4], vec![0u8; 4], vec![0u8; 4]);
        let meta = [0i32, 1, 1, 0];
        let bits = [1u8];
        let cand = [0i32, 0];
        let mut out = [5f64; 1];
        // w = 2 * m: no column inside the crop
        unsafe { clef_scores(a.as_ptr(), lines.as_ptr(), colmask.as_ptr(), 2, 2, 1, taps.as_ptr(), taps.len(), meta.as_ptr(), bits.as_ptr(), 1, cand.as_ptr(), out.as_mut_ptr()) };
        assert_eq!(out[0], 0.0);
    }
}
