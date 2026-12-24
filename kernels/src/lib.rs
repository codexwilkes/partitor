// SPDX-License-Identifier: AGPL-3.0-or-later
// Copyright (C) 2026 Nathan Wilkes
//! Kernels of partitor, for the browser and for Linux (README.md).
//!
//! C ABI, no wasm-bindgen, no state. In the browser the caller (web/kernels.js) allocates with `alloc`, copies the
//! input in, calls, copies the output out and frees with `dealloc`; on Linux (partitor_linux/native.py) the pointers are
//! those of the numpy arrays. There is no check: a wrong size traps in WebAssembly and ends the process on Linux
//! (`panic = "abort"`). lib/partitor/kernelcalls.py checks dtype, shape and size before a call.
//!
//! Exact kernels (the same bytes as the Python code or the cv2 call they replace): `morph`, `rotate`, `warp_y`,
//! `dewarp` and `components` (1.3.0).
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

/// The columns `x` of `0..w` with `lo <= (p + q * x) >> sh <= hi`, as `(first, end)`: one interval, since the
/// value only rises or only falls with `x`.
fn span(p: i64, q: i64, sh: u32, lo: i64, hi: i64, w: i64) -> (i64, i64) {
    if hi < lo { return (0, 0); }
    let (l, u) = ((lo << sh) - p, ((hi + 1) << sh) - 1 - p); // l <= q * x <= u
    let (l, u, q) = if q < 0 { (-u, -l, -q) } else { (l, u, q) };
    if q == 0 { return if l <= 0 && u >= 0 { (0, w) } else { (0, 0) }; }
    let first = (l + q - 1).div_euclid(q).clamp(0, w);
    (first, (u.div_euclid(q) + 1).clamp(first, w))
}

/// `vision.rotate` for an angle of 0.05 degrees or more: the grey image turned about its centre with the
/// integer bilinear sampler (`vision._sample`, 10 fractional bits, paper 255 outside). `a` and `b` are
/// `round(cos * 2^30)` and `round(sin * 2^30)` of the angle, as the Python code computes them.
///
/// The columns of a row whose four source pixels are all in the image are one interval (`span`): there the
/// sampler needs no test of the edges, and four white pixels give white (1.4.0). The other columns go through `samp`.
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
    let whole = (sh + SB) as u32;                        // the shift to a whole pixel
    for y in 0..hi {
        let dy = 2 * y - hi;
        let row = &mut dst[(y * wi) as usize..((y + 1) * wi) as usize];
        let px = -a * wi - b * dy + (wi << 30) + half;   // sx = (px + 2 * a * x) >> sh
        let py = -b * wi + a * dy + (hi << 30) + half;   // sy = (py + 2 * b * x) >> sh
        let (f0, e0) = span(px, 2 * a, whole, 0, wi - 2, wi);
        let (f1, e1) = span(py, 2 * b, whole, 0, hi - 2, wi);
        let first = f0.max(f1);
        let end = e0.min(e1).max(first);
        for x in (0..first).chain(end..wi) {
            row[x as usize] = samp(src, hi, wi, (px + 2 * a * x) >> sh, (py + 2 * b * x) >> sh);
        }
        let (mut vx, mut vy) = (px + 2 * a * first, py + 2 * b * first);
        for o in &mut row[first as usize..end as usize] {
            let i = (vy >> whole) as usize * w + (vx >> whole) as usize;
            // SAFETY: span gives only columns with 0 <= column <= w - 2 and 0 <= row <= h - 2, so i + w + 1 < h * w.
            let four = u32::from_le_bytes([*src.get_unchecked(i), *src.get_unchecked(i + 1),
                                           *src.get_unchecked(i + w), *src.get_unchecked(i + w + 1)]);
            *o = if four == u32::MAX { 255 } else {
                const M: u32 = S as u32 - 1;
                let (fx, fy) = ((vx >> sh) as u32 & M, (vy >> sh) as u32 & M);
                let top = (four & 255) * (S as u32 - fx) + (four >> 8 & 255) * fx;
                let bot = (four >> 16 & 255) * (S as u32 - fx) + (four >> 24) * fx;
                ((top * (S as u32 - fy) + bot * fy + (1 << (2 * SB - 1))) >> (2 * SB)) as u8
            };
            vx += 2 * a;
            vy += 2 * b;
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

/// The whole of `vision.dewarp` after the track fit (1.3.0): the source row of pixel `(y, x)` is
/// `mapy = f32(y + interp(y, ya, da[.., x]))`, with `interp` as `np.interp` gives it for an increasing `ya` (left of
/// `ya[0]` the first value, from `ya[n - 1]` on the last, at a point of `ya` its value, else
/// `slope * (y - ya[j]) + da[j][x]` with `slope = (da[j + 1][x] - da[j][x]) / (ya[j + 1] - ya[j])`), and pixel `(y, x)`
/// of `dst` is the sample of `warp_y` at that row. f64 arithmetic, no fused operations (Rust does not fuse, and
/// WebAssembly has no FMA): the bits of numpy's interp.
///
/// `ya` holds `n` (at least 1) strictly increasing finite f64, `da` the `n` rows of `w` finite f64 (row `j` the
/// displacement of the track at `ya[j]`). The caller checks both.
///
/// # Safety
/// `src` and `dst` point to `h * w` bytes (not the same buffer), `ya` to `n` f64, `da` to `n * w` f64.
#[no_mangle]
pub unsafe extern "C" fn dewarp(src: *const u8, dst: *mut u8, h: usize, w: usize, ya: *const f64, n: usize,
                                da: *const f64) {
    let src = std::slice::from_raw_parts(src, h * w);
    let dst = std::slice::from_raw_parts_mut(dst, h * w);
    let ya = std::slice::from_raw_parts(ya, n);
    let da = std::slice::from_raw_parts(da, n * w);
    if n == 0 { return; }
    let mut slopes = vec![0f64; (n - 1) * w];
    for j in 0..n - 1 {
        let dx = ya[j + 1] - ya[j];
        for x in 0..w { slopes[j * w + x] = (da[(j + 1) * w + x] - da[j * w + x]) / dx; }
    }
    let (hi, wi) = (h as i64, w as i64);
    let mut d = vec![0f64; w];
    for y in 0..h {
        let yv = y as f64;
        let j = ya.partition_point(|&v| v <= yv);  // ya[j - 1] <= y < ya[j]
        if j == 0 {
            d.copy_from_slice(&da[..w]);
        } else if j >= n {
            d.copy_from_slice(&da[(n - 1) * w..]);
        } else if ya[j - 1] == yv {
            d.copy_from_slice(&da[(j - 1) * w..j * w]);
        } else {
            let (j0, x0) = (j - 1, yv - ya[j - 1]);
            let (fp0, fp1, sl) = (&da[j0 * w..j * w], &da[j * w..(j + 1) * w], &slopes[j0 * w..j * w]);
            let x1 = yv - ya[j];
            for x in 0..w {
                let mut v = sl[x] * x0 + fp0[x];
                if v.is_nan() {
                    v = sl[x] * x1 + fp1[x];
                    if v.is_nan() && fp0[x] == fp1[x] { v = fp0[x]; }
                }
                d[x] = v;
            }
        }
        let row = &mut dst[y * w..(y + 1) * w];
        for (x, o) in row.iter_mut().enumerate() {
            let m = (yv + d[x]) as f32;
            let yq = ((m as f64) * 1024.0).round_ties_even() as i64;
            *o = samp(src, hi, wi, (x as i64) << SB, yq);
        }
    }
}

// ---- binarize and divide: the ink mask and the flattened grey of vision.binarize and vision.flatten ----
const WIN: usize = 41;                                // the window of vision.sauvola
const HALF: isize = (WIN / 2) as isize;

/// The ink of one row (vision.binarize): v < otsu, or v < guard and v below the Sauvola threshold of its window. `p1` and
/// `p2` are the prefix sums of the column sums of v and of v * v over the row with its reflected border.
/// The steps are those of cv2.boxFilter on float32 (the exact sum times 1 / 1681 in f64, rounded to f32) and of numpy in float32.
fn ink_row(src: &[u8], out: &mut [u8], p1: &[u32], p2: &[u32], otsu: i32, guard: i32) {
    let sc = 1.0 / (WIN * WIN) as f64;
    let k = 0.2f64 as f32;
    let w = src.len();
    let (a1, b1) = (&p1[..w], &p1[WIN..WIN + w]);
    let (a2, b2) = (&p2[..w], &p2[WIN..WIN + w]);
    for x in 0..w {
        let v = src[x] as i32;
        out[x] = if v < otsu {
            1
        } else if v >= guard {
            0
        } else {
            let m = (b1[x].wrapping_sub(a1[x]) as f64 * sc) as f32;
            let m2 = (b2[x].wrapping_sub(a2[x]) as f64 * sc) as f32;
            let d = m2 - m * m;
            let s = if d > 0.0 { d.sqrt() } else { 0.0 };
            ((v as f32) < m * (1.0 + k * (s / 128.0 - 1.0))) as u8
        };
    }
}

/// The ink mask of vision.binarize (1 is ink): `src < otsu`, or `src < guard` and local (Sauvola, window 41, k 0.2, r 128)
/// ink. The window sums are exact integers (at most 1681 * 255 * 255, so u32 holds them; the prefix sums may wrap, their
/// differences are right). The border is cv2's default (reflect 101).
///
/// # Safety
/// `src` and `out` hold `h * w` bytes each and do not overlap.
#[no_mangle]
pub unsafe extern "C" fn binarize(src: *const u8, out: *mut u8, h: usize, w: usize, otsu: i32, guard: i32) {
    if h == 0 || w == 0 { return; }
    let src = std::slice::from_raw_parts(src, h * w);
    let out = std::slice::from_raw_parts_mut(out, h * w);
    let row = |y: isize| { let y = refl(y, h as isize); &src[y * w..(y + 1) * w] };
    let (mut c1, mut c2) = (vec![0u32; w], vec![0u32; w]);          // column sums of v and v * v over the 41 rows
    for y in -HALF..=HALF {
        for ((a, b), &v) in c1.iter_mut().zip(&mut c2).zip(row(y)) { *a += v as u32; *b += v as u32 * v as u32; }
    }
    let border: Vec<usize> = (w as isize..w as isize + HALF).map(|x| refl(x, w as isize)).collect();
    let left: Vec<usize> = (-HALF..0).map(|x| refl(x, w as isize)).collect();
    let (mut p1, mut p2) = (vec![0u32; w + WIN], vec![0u32; w + WIN]);
    for y in 0..h {
        if y > 0 {
            let (add, del) = (row(y as isize + HALF), row(y as isize - HALF - 1));
            for (((a, b), &v), &u) in c1.iter_mut().zip(&mut c2).zip(add).zip(del) {
                let (v, u) = (v as u32, u as u32);
                *a = *a + v - u;
                *b = *b + v * v - u * u;
            }
        }
        let (mut s1, mut s2, mut i) = (0u32, 0u32, 0usize);
        let mut push = |a: u32, b: u32| {
            s1 = s1.wrapping_add(a);
            s2 = s2.wrapping_add(b);
            i += 1;
            p1[i] = s1;
            p2[i] = s2;
        };
        for &x in &left { push(c1[x], c2[x]); }
        for (&a, &b) in c1.iter().zip(&c2) { push(a, b); }
        for &x in &border { push(c1[x], c2[x]); }
        ink_row(&src[y * w..(y + 1) * w], &mut out[y * w..(y + 1) * w], &p1, &p2, otsu, guard);
    }
}

/// grey / max(bg, 1) * 255, cut to 0..255 and truncated (vision.flatten, float32): both images are uint8, so a table of
/// the 65,536 pairs holds every answer.
///
/// # Safety
/// `grey`, `bg` and `out` hold `n` bytes each; `out` overlaps neither.
#[no_mangle]
pub unsafe extern "C" fn divide(grey: *const u8, bg: *const u8, out: *mut u8, n: usize) {
    let grey = std::slice::from_raw_parts(grey, n);
    let bg = std::slice::from_raw_parts(bg, n);
    let out = std::slice::from_raw_parts_mut(out, n);
    let mut table = vec![0u8; 1 << 16];
    for (i, t) in table.iter_mut().enumerate() {
        let (b, g) = ((i >> 8) as f32, (i & 255) as f32);
        *t = (g / b.max(1.0) * 255.0).clamp(0.0, 255.0) as u8;
    }
    let table: &[u8; 1 << 16] = table.as_slice().try_into().unwrap();
    for ((o, &g), &b) in out.iter_mut().zip(grey).zip(bg) { *o = table[(b as usize) << 8 | g as usize]; }
}

// ---- clef shortlist: approximate normalised cross-correlation scores of all template candidates ----
// Used only to choose which candidates of clef._clef_once the exact (cv2) score is computed for.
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

/// The sum of the products of two slices of one length (four f64 lanes).
#[inline(always)]
fn dot(a: &[f64], b: &[f64]) -> f64 {
    let mut s = [0f64; 4];
    let ((ca, ra), (cb, rb)) = (a.as_chunks::<4>(), b.as_chunks::<4>());
    let rest: f64 = ra.iter().zip(rb).map(|(x, y)| x * y).sum();
    for (x, y) in ca.iter().zip(cb) {
        for l in 0..4 { s[l] += x[l] * y[l]; }
    }
    (s[0] + s[1]) + (s[2] + s[3]) + rest
}

/// The blur of `n` pixels as a matrix, `n` rows of `n`: row `i` holds the weight of every source pixel in output `i`
/// (reflected border). A row is zero outside the columns `i - r ..= i + r`.
fn blur_matrix(k: &[f32], n: usize) -> Vec<f64> {
    let r = (k.len() / 2) as isize;
    let mut m = vec![0f64; n * n];
    for (i, row) in m.chunks_exact_mut(n).enumerate() {
        for (t, &kt) in k.iter().enumerate() { row[refl(i as isize + t as isize - r, n as isize)] += kt as f64; }
    }
    m
}

/// Approximate scores of the candidates of `clef._clef_once`: `out[i]` is the normalised cross-correlation of the
/// blurred ink `a` and the blurred template mask of candidate `i`. The error against the exact cv2 score (float32) was
/// 3.0e-7 at most on 699 real calls; the engine takes it as a screen only (`clef._clef_once`: the exact score is
/// computed for every candidate within EPS of the best of its label).
///
/// `a`, `lines`, `colmask`: `h * w` 0/1 bytes (`a` and `lines` padded by `m` columns each side; the score
/// uses the columns `m..w - m`). `taps`: the `ksize` float32 taps of the Gaussian (odd `ksize`). Templates:
/// `tpl_meta` has 4 i32 per template `(ty, th, tw, offset)`, `tpl_bits` holds each template as `th * tw`
/// 0/1 bytes at its offset. `cand` has `ncand` pairs `(template index, tx)`. A call with `w <= 2 * m` or no pixels gives
/// 0.0 for every candidate. `colmask` must be whole columns and `lines` whole rows of it (as `clef._clef_once` makes
/// them); else every score is NaN, and the engine computes all of them with cv2.
///
/// No candidate is blurred. The blur is linear and separable: `B(T) = V T H'` with the matrices `V` (rows) and `H` (the
/// columns of the crop). The mask `T` of a candidate is the staff lines `L` and the glyph pixels `G` that are on no line
/// row. With `a` the blurred ink minus its mean:
///
/// - the sum of `a * B(T)` is the sum over the pixels of `T` of `P1 = V' a H`, and the sum of `B(T)` that of `V' 1 H`;
/// - `|B(T)|^2 = |B(L)|^2 + 2 <V' B(L) H, G> + |V G H'|^2`, and the last term is the sum over the column pairs `(i, j)` of
///   `C[i][j] * (H' H)[tx + i][tx + j]` with `C = (V G)' (V G)`.
///
/// `L` is a product of a row and a column vector, so its terms are products of vectors, too. `V G` and `C` do not depend
/// on `tx`: they are computed once per template, and a shift costs one weighted sum of `C`.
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
    if h == 0 || w < 2 * m + 1 || ksize == 0 {
        out.fill(0.0);
        return;
    }
    // the line rows and the mask columns; every pixel must agree with them
    let col: Vec<bool> = colmask[..w].iter().map(|&c| c != 0).collect();
    let first = col.iter().position(|&c| c).unwrap_or(0);
    let line: Vec<bool> = (0..h).map(|y| lines[y * w + first] != 0).collect();
    let whole = (0..h).all(|y| (0..w).all(|x| {
        (colmask[y * w + x] != 0) == col[x] && (!col[x] || (lines[y * w + x] != 0) == line[y])
    }));
    if !whole {
        out.fill(f64::NAN);
        return;
    }
    let r = ksize / 2;
    let nc = w - 2 * m;                              // columns of the crop
    let n = (h * nc) as f64;
    let (v, hm) = (blur_matrix(k, h), blur_matrix(k, w));
    let hm = &hm[m * w..(w - m) * w];                // H: the rows of the crop only
    let band = |i: usize, n: usize| (i.saturating_sub(r), (i + r + 1).min(n));     // the columns of row i that are not zero
    // the blurred ink minus its mean, and P1 = V' a H as prefix sums down each column (row y: the rows above y)
    let af: Vec<f32> = a.iter().map(|&v| v as f32).collect();
    let ba = blur_full(&af, h, w, k);
    let crop = |y: usize| &ba[y * w + m..(y + 1) * w - m];
    let mean = (0..h).map(|y| crop(y).iter().map(|&v| v as f64).sum::<f64>()).sum::<f64>() / n;
    let mut na2 = 0f64;
    let mut p1 = vec![0f64; (h + 1) * w];
    let mut z = vec![0f64; w];
    for y in 0..h {
        z.fill(0.0);
        for (i, &b) in crop(y).iter().enumerate() {
            let b = b as f64 - mean;
            na2 += b * b;
            let (lo, hi) = band(i + m, w);
            for (o, e) in z[lo..hi].iter_mut().zip(&hm[i * w + lo..i * w + hi]) { *o += b * e; }
        }
        let (lo, hi) = band(y, h);
        for j in lo..hi {
            let f = v[y * h + j];
            for (o, e) in p1[(j + 1) * w..(j + 2) * w].iter_mut().zip(&z) { *o += f * e; }
        }
    }
    let na = na2.sqrt();
    // rows: the blurred line rows, V' 1 and V' (blurred line rows) as prefix sums, and V as prefix sums over the source rows
    let vr: Vec<f64> = (0..h).map(|y| (0..h).map(|j| if line[j] { v[y * h + j] } else { 0.0 }).sum()).collect();
    let (mut v1, mut vl) = (vec![0f64; h + 1], vec![0f64; h + 1]);
    let mut vp = vec![0f64; (h + 1) * h];            // vp[j][y]: the sum of V[y][0..j]
    for j in 0..h {
        let (done, next) = vp.split_at_mut((j + 1) * h);
        let (mut s1, mut sl) = (0f64, 0f64);
        for y in 0..h {
            let f = v[y * h + j];
            s1 += f;
            sl += f * vr[y];
            next[y] = done[j * h + y] + f;
        }
        v1[j + 1] = v1[j] + s1;
        vl[j + 1] = vl[j] + sl;
        for x in 0..w { p1[(j + 1) * w + x] += p1[j * w + x]; }
    }
    // columns, zero outside the mask: H' 1, the blurred mask columns hc, H' hc, and H' H
    let on = |x: usize| if col[x] { 1.0 } else { 0.0 };
    let hc: Vec<f64> = (0..nc).map(|i| (0..w).map(|x| on(x) * hm[i * w + x]).sum()).collect();
    let (mut h1, mut hl) = (vec![0f64; w], vec![0f64; w]);
    let mut hh = vec![0f64; w * w];
    for i in 0..nc {
        let (lo, hi) = band(i + m, w);
        for x in lo..hi {
            let f = on(x) * hm[i * w + x];
            h1[x] += f;
            hl[x] += f * hc[i];
            for (o, x2) in hh[x * w + lo..x * w + hi].iter_mut().zip(lo..hi) { *o += f * on(x2) * hm[i * w + x2]; }
        }
    }
    // the sums of the lines alone
    let line_a: f64 = (0..h).filter(|&y| line[y]).map(|y| (0..w).map(|x| on(x) * (p1[(y + 1) * w + x] - p1[y * w + x])).sum::<f64>()).sum();
    let line_1 = vr.iter().sum::<f64>() * hc.iter().sum::<f64>();
    let line_2 = dot(&vr, &vr) * dot(&hc, &hc);
    // the template of the last candidate: its runs (column, first row, end row), its sums a column, and C (upper part)
    let mut cur = usize::MAX;
    let mut runs: Vec<(usize, usize, usize)> = Vec::new();
    let (mut g1, mut gl, mut vg, mut c) = (Vec::new(), Vec::new(), Vec::new(), Vec::new());
    for (o, &[ti, tx]) in out.iter_mut().zip(cand.as_chunks::<2>().0) {
        let (ti, tx) = (ti as usize, tx as usize);
        let (ty, th, tw, off) = tm(ti);
        if ti != cur {
            cur = ti;
            let bits = std::slice::from_raw_parts(tpl_bits.add(off), th * tw);
            let y0 = ty.clamp(0, h as i32) as usize;
            let y1 = (ty as isize + th as isize).clamp(0, h as isize) as usize;
            let ink = |y: usize, x: usize| !line[y] && bits[(y as isize - ty as isize) as usize * tw + x] != 0;
            runs.clear();
            for x in 0..tw {
                let mut y = y0;
                while y < y1 {
                    let s = y;
                    while y < y1 && ink(y, x) { y += 1; }
                    if y > s { runs.push((x, s, y)); } else { y += 1; }
                }
            }
            for u in [&mut g1, &mut gl] { u.clear(); u.resize(tw, 0f64); }
            vg.clear();
            vg.resize(tw * h, 0f64);
            let lo = y0.saturating_sub(r);           // the rows that the blurred glyph can reach
            let hi = (y1 + r).min(h).max(lo);
            for &(x, s, e) in &runs {
                g1[x] += v1[e] - v1[s];
                gl[x] += vl[e] - vl[s];
                let (from, to) = (&vp[s * h + lo..s * h + hi], &vp[e * h + lo..e * h + hi]);
                for ((o, b), a) in vg[x * h + lo..x * h + hi].iter_mut().zip(to).zip(from) { *o += b - a; }
            }
            c.clear();
            c.resize(tw * tw, 0f64);
            for i in 0..tw {
                for j in i..tw.min(i + 2 * r + 1) {
                    c[i * tw + j] = dot(&vg[i * h + lo..i * h + hi], &vg[j * h + lo..j * h + hi]);
                }
            }
        }
        let tw_in = tw.min(w.saturating_sub(tx));    // the glyph columns inside the image
        let mut s_a = line_a;
        for &(x, s, e) in runs.iter().filter(|q| q.0 < tw_in && col[tx + q.0]) { s_a += p1[e * w + tx + x] - p1[s * w + tx + x]; }
        let s_1 = line_1 + dot(&g1[..tw_in], &h1[tx.min(w)..tx.min(w) + tw_in]);
        let mut s_2 = line_2 + 2.0 * dot(&gl[..tw_in], &hl[tx.min(w)..tx.min(w) + tw_in]);
        for i in 0..tw_in {
            let (ci, hi) = (&c[i * tw..], &hh[(tx + i) * w + tx..]);
            let end = tw_in.min(i + 2 * r + 1);
            s_2 += ci[i] * hi[i] + 2.0 * dot(&ci[i + 1..end], &hi[i + 1..end]);
        }
        let var = s_2 - s_1 * s_1 / n;
        let den = if var > 0.0 { var.sqrt() * na } else { 0.0 };
        *o = if den > 1e-300 { s_a / den } else { 0.0 };
    }
}

// ---- connected components (1.3.0): the same n, labels, stats and centroids as cv2.connectedComponentsWithStats of
// OpenCV 4.11 in Pyodide (8- and 4-connectivity, CV_32S labels). The label order was found by tests
// (tests/test_kernels.py, platforms/browser/tests/pyodide-kernel-checks.py): with 8-connectivity a component's
// number follows the first 2 x 2 block (rows 2r and 2r + 1, columns 2c and 2c + 1) that holds one of its pixels, in
// raster order of the blocks; with 4-connectivity its first pixel in raster order. A centroid is the sum of x (or y)
// divided by the area, in f64; a label without pixels (only the background can be one) has the stats
// (-1, i32::MAX, 0, 0, 0) and the centroid (NaN, NaN), as cv2 gives them. The kernel works on the runs of each row.

fn root(p: &mut [u32], mut i: u32) -> u32 {
    while p[i as usize] != i {
        let g = p[p[i as usize] as usize];
        p[i as usize] = g;
        i = g;
    }
    i
}

/// Connected components of the non-zero pixels of `src` (`h * w` bytes), as `cv2.connectedComponentsWithStats(src,
/// connectivity=conn)` gives them (`conn` 8 or 4; another value counts as 8): `labels` gets `h * w` i32 (0 the
/// background), and the function returns a pointer to a block of `8 + 36 * n` bytes made with `alloc`: `n` as u32 (then
/// 4 bytes of padding), the `n` centroids (x, y: f64), the `n` rows of stats (left, top, width, height, area: i32),
/// row 0 the background. The caller copies the block and frees it with `dealloc(p, 8 + 36 * n)`.
///
/// # Safety
/// `src` points to `h * w` bytes, `labels` to `h * w` i32 (not the same memory).
#[no_mangle]
pub unsafe extern "C" fn components(src: *const u8, h: usize, w: usize, conn: u32, labels: *mut i32) -> *mut u8 {
    let src = std::slice::from_raw_parts(src, h * w);
    let lab = std::slice::from_raw_parts_mut(labels, h * w);
    let eight = conn != 4;
    let reach = usize::from(eight);              // a run touches the runs of the row above that reach this far past it
    let bw = w.div_ceil(2) as u64;
    // the runs of all rows: (start, end, provisional label); row r has the runs rs[r]..rs[r + 1]
    let mut runs: Vec<(u32, u32, u32)> = Vec::new();
    let mut rs: Vec<usize> = Vec::with_capacity(h + 1);
    // per provisional label: parent, bounds, area, sums, order key
    let mut p: Vec<u32> = vec![0];
    let mut x0: Vec<u32> = vec![0];
    let mut x1: Vec<u32> = vec![0];
    let mut y0: Vec<u32> = vec![0];
    let mut y1: Vec<u32> = vec![0];
    let mut cnt: Vec<u64> = vec![0];
    let mut sx: Vec<u64> = vec![0];
    let mut sy: Vec<u64> = vec![0];
    let mut key: Vec<u64> = vec![0];
    for y in 0..h {
        rs.push(runs.len());
        let row = &src[y * w..(y + 1) * w];
        let (prev0, prev1) = if y > 0 { (rs[y - 1], rs[y]) } else { (0, 0) };
        let mut j = prev0;
        let mut x = 0usize;
        while x < w {
            if row[x] == 0 { x += 1; continue; }
            let s = x;
            while x < w && row[x] != 0 { x += 1; }
            let e = x;                                // the run [s, e)
            // runs of the row above that touch [s - reach, e + reach)
            while j < prev1 && (runs[j].1 as usize) + reach <= s { j += 1; }
            let mut l: u32 = 0;
            let mut k = j;
            while k < prev1 && (runs[k].0 as usize) < e + reach {
                let q = root(&mut p, runs[k].2);
                if l == 0 {
                    l = q;
                } else if q != l {
                    let (a, b) = if q < l { (q, l) } else { (l, q) };
                    p[b as usize] = a;
                    l = a;
                }
                k += 1;
            }
            let (su, eu, yu) = (s as u32, (e - 1) as u32, y as u32);
            let n = (e - s) as u64;
            let rsx = (s as u64 + e as u64 - 1) * n / 2;
            let kk = if eight { (y as u64 / 2) * bw + s as u64 / 2 } else { (y * w + s) as u64 };
            if l == 0 {
                l = p.len() as u32;
                p.push(l);
                x0.push(su); x1.push(eu); y0.push(yu); y1.push(yu);
                cnt.push(n); sx.push(rsx); sy.push(n * y as u64); key.push(kk);
            } else {
                let li = l as usize;
                if su < x0[li] { x0[li] = su; }
                if eu > x1[li] { x1[li] = eu; }
                y1[li] = yu;
                cnt[li] += n; sx[li] += rsx; sy[li] += n * y as u64;
                if kk < key[li] { key[li] = kk; }
            }
            runs.push((su, e as u32, l));
        }
    }
    rs.push(runs.len());
    // fold each provisional label into its root (a label's root is smaller, so it is final when the loop gets there)
    let np = p.len();
    for i in 1..np {
        let r = root(&mut p, i as u32) as usize;
        p[i] = r as u32;
        if r != i {
            if x0[i] < x0[r] { x0[r] = x0[i]; }
            if x1[i] > x1[r] { x1[r] = x1[i]; }
            if y0[i] < y0[r] { y0[r] = y0[i]; }
            if y1[i] > y1[r] { y1[r] = y1[i]; }
            cnt[r] += cnt[i]; sx[r] += sx[i]; sy[r] += sy[i];
            if key[i] < key[r] { key[r] = key[i]; }
        }
    }
    let mut roots: Vec<usize> = (1..np).filter(|&r| p[r] as usize == r).collect();
    roots.sort_unstable_by_key(|&r| key[r]);
    let mut fin = vec![0i32; np];
    for (j, &r) in roots.iter().enumerate() { fin[r] = j as i32 + 1; }
    // the labels, and the background (the pixels of no run) by rows
    lab.fill(0);
    let (mut bx0, mut bx1, mut by0, mut by1, mut bsx, mut bsy, mut bg) = (u32::MAX, 0u32, u32::MAX, 0u32, 0u64, 0u64, 0u64);
    let full = (w as u64) * (w as u64 - u64::from(w > 0)) / 2;       // 0 + 1 + ... + (w - 1)
    for y in 0..h {
        let (a, b) = (rs[y], rs[y + 1]);
        let mut fsum = 0u64;
        let mut fcnt = 0u64;
        for &(s, e, l) in &runs[a..b] {
            let v = fin[p[l as usize] as usize];
            lab[y * w + s as usize..y * w + e as usize].fill(v);
            let n = (e - s) as u64;
            fcnt += n;
            fsum += (s as u64 + e as u64 - 1) * n / 2;
        }
        let c = w as u64 - fcnt;
        if c == 0 { continue; }
        // the first and the last background pixel of the row
        let first = if a == b || runs[a].0 > 0 { 0 } else {
            let mut f = runs[a].1;
            for r in &runs[a + 1..b] { if r.0 == f { f = r.1; } else { break; } }
            f
        };
        let last = if a == b || (runs[b - 1].1 as usize) < w { w as u32 - 1 } else {
            let mut f = runs[b - 1].0;
            for r in runs[a..b - 1].iter().rev() { if r.1 == f { f = r.0; } else { break; } }
            f - 1
        };
        if first < bx0 { bx0 = first; }
        if last > bx1 { bx1 = last; }
        if (y as u32) < by0 { by0 = y as u32; }
        by1 = y as u32;
        bg += c;
        bsx += full - fsum;
        bsy += c * y as u64;
    }
    let n = roots.len() + 1;
    let size = 8 + 36 * n;
    let out = alloc(size);
    *(out as *mut u32) = n as u32;
    let ce = std::slice::from_raw_parts_mut(out.add(8) as *mut f64, 2 * n);
    let st = std::slice::from_raw_parts_mut(out.add(8 + 16 * n) as *mut i32, 5 * n);
    if bg == 0 {
        // OpenCV gives the quiet NaN (0x7ff8...), not the NaN of a division (its sign bit depends on the machine)
        st[..5].copy_from_slice(&[-1, i32::MAX, 0, 0, 0]);
        ce[0] = f64::NAN;
        ce[1] = f64::NAN;
    } else {
        st[..5].copy_from_slice(&[bx0 as i32, by0 as i32, (bx1 - bx0 + 1) as i32, (by1 - by0 + 1) as i32, bg as i32]);
        ce[0] = bsx as f64 / bg as f64;
        ce[1] = bsy as f64 / bg as f64;
    }
    for (j, &r) in roots.iter().enumerate() {
        let l = j + 1;
        st[5 * l..5 * l + 5].copy_from_slice(&[x0[r] as i32, y0[r] as i32, (x1[r] - x0[r] + 1) as i32,
                                               (y1[r] - y0[r] + 1) as i32, cnt[r] as i32]);
        ce[2 * l] = sx[r] as f64 / cnt[r] as f64;
        ce[2 * l + 1] = sy[r] as f64 / cnt[r] as f64;
    }
    out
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
    fn span_is_the_interval_of_the_columns_inside() {
        let mut rng = Rng(79);
        for n in 0..4000 {
            let r = rng.bytes(8, 3);
            let v = |i: usize| i64::from(i16::from_le_bytes([r[i], r[i + 1]]));
            let (p, q, lo, w) = (v(0), if n % 5 == 0 { 0 } else { v(2) >> 6 }, v(4) >> 9, 1 + i64::from(r[6]) % 60);
            let hi = lo + i64::from(r[7]) % 90 - 3;
            let (first, end) = span(p, q, 7, lo, hi, w);
            let want: Vec<i64> = (0..w).filter(|x| (lo..=hi).contains(&((p + q * x) >> 7))).collect();
            assert_eq!((first..end).collect::<Vec<i64>>(), want, "{p} {q} {lo} {hi} {w}");
        }
    }

    #[test]
    fn rotate_of_a_page_that_is_mostly_white_equals_the_naive_reference() {
        let mut rng = Rng(78);
        for &(h, w) in &[(2usize, 2usize), (2, 31), (31, 2), (61, 90)] {
            let src: Vec<u8> = rng.bytes(h * w, 3).iter().zip(rng.bytes(h * w, 3)).map(|(&v, k)| if k < 200 { 255 } else { v }).collect();
            for deg in [0.05f64, -0.05, 0.9, -3.0, 45.0, 90.0, -120.0, 180.0] {
                let t = deg.to_radians();
                let (a, b) = ((t.cos() * (1u64 << 30) as f64).round() as i64, (t.sin() * (1u64 << 30) as f64).round() as i64);
                let mut dst = vec![0u8; h * w];
                unsafe { rotate(src.as_ptr(), dst.as_mut_ptr(), h, w, a, b) };
                assert_eq!(dst, naive_rotate(&src, h, w, a, b), "{h}x{w} {deg} deg");
            }
        }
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

    // ---- dewarp: the interpolation written out per pixel, then the sampler of warp_y
    fn naive_interp(v: f64, xp: &[f64], fp: &[f64]) -> f64 {
        let n = xp.len();
        if v < xp[0] { return fp[0]; }
        if v >= xp[n - 1] { return fp[n - 1]; }
        let mut j = 0;
        while xp[j + 1] <= v { j += 1; }
        if xp[j] == v { return fp[j]; }
        (fp[j + 1] - fp[j]) / (xp[j + 1] - xp[j]) * (v - xp[j]) + fp[j]
    }

    #[test]
    fn dewarp_equals_the_naive_reference() {
        let mut rng = Rng(31);
        for &(h, w, n) in &[(1usize, 1usize, 1usize), (9, 1, 2), (1, 7, 3), (40, 23, 1), (60, 33, 2), (75, 17, 5), (50, 40, 7)] {
            let src = rng.bytes(h * w, 3);
            // increasing rows, some on a whole row (y == ya[j]), some outside the image
            let mut ya: Vec<f64> = Vec::new();
            let mut y = -5.0 + rng.below(8) as f64;
            for _ in 0..n {
                ya.push(if rng.below(3) == 0 { y.round() } else { y });
                y = ya[ya.len() - 1] + 1.0 + rng.below(25) as f64 + rng.below(1000) as f64 / 997.0;
            }
            let da: Vec<f64> = (0..n * w).map(|_| match rng.below(4) {
                0 => 0.0,
                1 => (rng.below(2001) as f64 - 1000.0) / 77.0,
                2 => (rng.below(9) as f64 - 4.0) * 1e-9,
                _ => (rng.below(41) as f64 - 20.0) / 8.0,
            }).collect();
            let mut dst = vec![0u8; h * w];
            unsafe { dewarp(src.as_ptr(), dst.as_mut_ptr(), h, w, ya.as_ptr(), n, da.as_ptr()) };
            for yy in 0..h {
                for x in 0..w {
                    let fp: Vec<f64> = (0..n).map(|j| da[j * w + x]).collect();
                    let m = (yy as f64 + naive_interp(yy as f64, &ya, &fp)) as f32;
                    let yq = (m as f64 * 1024.0).round_ties_even() as i64;
                    assert_eq!(dst[yy * w + x], naive_sample(&src, h as i64, w as i64, (x as i64) << 10, yq),
                               "{h}x{w} n {n} at {yy},{x}");
                }
            }
        }
    }

    // ---- components: a flood fill, numbered by the order rule, with the stats and centroids written out
    fn naive_components(src: &[u8], h: usize, w: usize, eight: bool) -> (usize, Vec<i32>, Vec<i32>, Vec<f64>) {
        let mut comp = vec![usize::MAX; h * w];
        let mut groups: Vec<Vec<usize>> = Vec::new();
        for start in 0..h * w {
            if src[start] == 0 || comp[start] != usize::MAX { continue; }
            let g = groups.len();
            let mut stack = vec![start];
            comp[start] = g;
            let mut px = Vec::new();
            while let Some(i) = stack.pop() {
                px.push(i);
                let (y, x) = ((i / w) as isize, (i % w) as isize);
                for dy in -1isize..=1 {
                    for dx in -1isize..=1 {
                        if (dy == 0 && dx == 0) || (!eight && dy != 0 && dx != 0) { continue; }
                        let (yy, xx) = (y + dy, x + dx);
                        if yy < 0 || xx < 0 || yy >= h as isize || xx >= w as isize { continue; }
                        let j = yy as usize * w + xx as usize;
                        if src[j] != 0 && comp[j] == usize::MAX { comp[j] = g; stack.push(j); }
                    }
                }
            }
            groups.push(px);
        }
        let bw = w.div_ceil(2);
        let keyof = |i: usize| if eight { (i / w / 2) * bw + (i % w) / 2 } else { i };
        let mut order: Vec<usize> = (0..groups.len()).collect();
        order.sort_by_key(|&g| groups[g].iter().map(|&i| keyof(i)).min().unwrap());
        let mut num = vec![0usize; groups.len()];
        for (k, &g) in order.iter().enumerate() { num[g] = k + 1; }
        let labels: Vec<i32> = comp.iter().map(|&c| if c == usize::MAX { 0 } else { num[c] as i32 }).collect();
        let n = groups.len() + 1;
        let (mut st, mut ce) = (vec![0i32; 5 * n], vec![0f64; 2 * n]);
        for l in 0..n {
            let px: Vec<usize> = (0..h * w).filter(|&i| labels[i] as usize == l).collect();
            if px.is_empty() {
                st[5 * l..5 * l + 5].copy_from_slice(&[-1, i32::MAX, 0, 0, 0]);
                ce[2 * l] = f64::NAN;
                ce[2 * l + 1] = f64::NAN;
                continue;
            }
            let xs: Vec<usize> = px.iter().map(|&i| i % w).collect();
            let ys: Vec<usize> = px.iter().map(|&i| i / w).collect();
            let (x0, x1) = (*xs.iter().min().unwrap(), *xs.iter().max().unwrap());
            let (y0, y1) = (*ys.iter().min().unwrap(), *ys.iter().max().unwrap());
            st[5 * l..5 * l + 5].copy_from_slice(&[x0 as i32, y0 as i32, (x1 - x0 + 1) as i32, (y1 - y0 + 1) as i32, px.len() as i32]);
            ce[2 * l] = xs.iter().sum::<usize>() as f64 / px.len() as f64;
            ce[2 * l + 1] = ys.iter().sum::<usize>() as f64 / px.len() as f64;
        }
        (n, labels, st, ce)
    }

    fn run_components(src: &[u8], h: usize, w: usize, conn: u32) -> (usize, Vec<i32>, Vec<i32>, Vec<f64>) {
        let mut lab = vec![-7i32; h * w];
        unsafe {
            let p = components(src.as_ptr(), h, w, conn, lab.as_mut_ptr());
            let n = *(p as *const u32) as usize;
            let ce = std::slice::from_raw_parts(p.add(8) as *const f64, 2 * n).to_vec();
            let st = std::slice::from_raw_parts(p.add(8 + 16 * n) as *const i32, 5 * n).to_vec();
            dealloc(p, 8 + 36 * n);
            (n, lab, st, ce)
        }
    }

    #[test]
    fn components_equal_a_flood_fill_numbered_by_the_order_rule() {
        let mut rng = Rng(4242);
        let mut cases = 0;
        for &(h, w) in &[(1usize, 1usize), (1, 9), (9, 1), (2, 2), (3, 8), (13, 31), (31, 13), (24, 24), (40, 57)] {
            for density in [0u64, 2, 4, 5, 7, 10] {
                for _ in 0..4 {
                    let src: Vec<u8> = (0..h * w).map(|_| if rng.below(10) < density { 1 + rng.below(255) as u8 } else { 0 }).collect();
                    for conn in [8u32, 4] {
                        let got = run_components(&src, h, w, conn);
                        let want = naive_components(&src, h, w, conn == 8);
                        assert_eq!((got.0, &got.1, &got.2), (want.0, &want.1, &want.2), "{h}x{w} density {density} conn {conn}");
                        let bits = |v: &[f64]| v.iter().map(|x| x.to_bits()).collect::<Vec<u64>>();
                        assert_eq!(bits(&got.3), bits(&want.3), "{h}x{w} density {density} conn {conn}: centroids");
                        cases += 1;
                    }
                }
            }
        }
        assert!(cases > 400);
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
        // 1.3.0: several seeds and sizes; candidates at both edges, so that runs of the glyph part meet the reflected
        // columns, and templates above the top and below the bottom
        for (seed, h, cols, m) in [(2024u64, 34usize, 30usize, 3usize), (7, 40, 25, 5), (99, 31, 44, 2), (5, 52, 30, 8)] {
            clef_scores_case(seed, h, cols, m);
        }
    }

    fn clef_scores_case(seed: u64, h: usize, cols: usize, m: usize) {
        let mut rng = Rng(seed);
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
        let last0 = (w - 9) as i32;
        let last1 = (w - 6) as i32;
        let cand: Vec<i32> = vec![0, 0, 0, 1, 0, 2, 0, 4, 0, last0, 1, 0, 1, 3, 1, 6, 1, 25.min(last1), 1, last1];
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
            assert!((out[ci] - want).abs() < 1e-5, "seed {seed} candidate {ci}: kernel {} reference {want}", out[ci]);
        }
    }

    // ---- binarize: the window sums written out, the float32 steps of vision.sauvola
    #[test]
    fn binarize_equals_the_window_sums_written_out() {
        let mut r = Rng(77);
        for (h, w) in [(1, 1), (3, 50), (41, 41), (47, 90), (90, 42)] {
            for kind in 0..5u8 {
                let src: Vec<u8> = match kind {
                    0 => vec![0; h * w],
                    1 => vec![255; h * w],
                    2 => (0..h * w).map(|_| 200 + r.below(56) as u8).collect(),
                    3 => (0..h * w).map(|i| if i % w < w / 2 { 40 } else { 235 - (i / w) as u8 }).collect(),
                    _ => r.bytes(h * w, 3),
                };
                for (otsu, guard) in [(0, 230), (128, 230), (231, 230), (90, 256)] {
                    let mut out = vec![9u8; h * w];
                    unsafe { binarize(src.as_ptr(), out.as_mut_ptr(), h, w, otsu, guard) };
                    for y in 0..h {
                        for x in 0..w {
                            let (mut s1, mut s2) = (0u64, 0u64);
                            for dy in -20..=20isize {
                                for dx in -20..=20isize {
                                    let v = src[refl(y as isize + dy, h as isize) * w + refl(x as isize + dx, w as isize)] as u64;
                                    s1 += v;
                                    s2 += v * v;
                                }
                            }
                            let sc = 1.0 / 1681.0f64;
                            let (m, m2) = ((s1 as f64 * sc) as f32, (s2 as f64 * sc) as f32);
                            let s = (m2 - m * m).max(0.0).sqrt();
                            let v = src[y * w + x];
                            let local = (v as f32) < m * (1.0 + 0.2f32 * (s / 128.0 - 1.0)) && (v as i32) < guard;
                            assert_eq!(out[y * w + x], ((v as i32) < otsu || local) as u8, "{h}x{w} kind {kind} at {y},{x}");
                        }
                    }
                }
            }
        }
    }

    #[test]
    fn divide_gives_every_pair_of_grey_and_background() {
        let grey: Vec<u8> = (0..1 << 16).map(|i| (i & 255) as u8).collect();
        let bg: Vec<u8> = (0..1 << 16).map(|i| (i >> 8) as u8).collect();
        let mut out = vec![0u8; 1 << 16];
        unsafe { divide(grey.as_ptr(), bg.as_ptr(), out.as_mut_ptr(), 1 << 16) };
        for i in 0..1 << 16 {
            let want = (grey[i] as f32 / (bg[i].max(1)) as f32 * 255.0).min(255.0) as u8;
            assert_eq!(out[i], want, "{} / {}", grey[i], bg[i]);
        }
        assert_eq!((out[0], out[5], out[200 << 8 | 200], out[255 << 8 | 254], out[100 << 8 | 101]), (0, 255, 255, 254, 255));
    }

    #[test]
    fn clef_scores_are_nan_when_the_lines_are_not_whole_rows() {
        // the engine computes every candidate without a finite score with cv2
        let (h, w, m) = (12usize, 14usize, 2usize);
        let ones = vec![1u8; h * w];
        let colmask: Vec<u8> = (0..h * w).map(|i| ((i % w) >= m && (i % w) < w - m) as u8).collect();
        let mut lines = vec![0u8; h * w];
        lines[5 * w..6 * w].copy_from_slice(&colmask[5 * w..6 * w]);
        let (taps, meta, bits, cand) = (gauss(1.0), [2i32, 4, 4, 0], vec![1u8; 16], [0i32, 1, 0, 3]);
        let run = |lines: &[u8], colmask: &[u8]| {
            let mut out = [7f64; 2];
            unsafe {
                clef_scores(ones.as_ptr(), lines.as_ptr(), colmask.as_ptr(), h, w, m, taps.as_ptr(), taps.len(), meta.as_ptr(), bits.as_ptr(),
                            2, cand.as_ptr(), out.as_mut_ptr());
            }
            out
        };
        assert!(run(&lines, &colmask).iter().all(|v| v.is_finite()));
        lines[5 * w + 6] = 0;                         // a gap in the line row
        assert!(run(&lines, &colmask).iter().all(|v| v.is_nan()));
        lines[5 * w + 6] = 1;
        let mut holes = colmask.clone();
        holes[3 * w + 4] = 0;                         // a column that is not whole
        assert!(run(&lines, &holes).iter().all(|v| v.is_nan()));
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
