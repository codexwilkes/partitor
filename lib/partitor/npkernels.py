# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Nathan Wilkes
"""The numpy form of four heavy pixel steps (DESIGN.md §12.6, "Two forms of a kernel"): `rotate`, `dewarp`, `binarize`
and `clef_screen`. The Rust form is in kernels/; a platform pack gives it through the hooks of the same names.

A function here takes the same arguments as the function of its hook and gives the same answer: the same bytes
(clef_screen: approximate scores, which only choose the candidates that cv2 computes exactly), or None for an input it
does not take. The caller asks the pack's function first (accel.ACCEL), then this one, then runs its general code.

Everything but clef_screen is exact: integer arithmetic, or single float operations in a fixed order and type. No matrix
product there: BLAS may add in another order on another computer. clef_screen uses matrix products; the entry points
of the engine set OPENBLAS_NUM_THREADS=1, because threads make the small products of this module slower."""
from __future__ import annotations

import cv2
import numpy as np

SUB_BITS = 10                  # source positions in 1/1024 px
COEF_BITS = 30                 # cos and sin of the deskew angle, rounded to 2^-30
WINDOW = 41                    # the window of vision.sauvola
_ONE = 1 << SUB_BITS
_ROWS = 32                     # rows a step of the resampling: the work arrays stay in the processor cache


# =============================================================================
# Resampling (deskew and dewarp): the samples of vision._sample
# =============================================================================
class _Source:
    """The source page with a white border of 2 pixels, so that a position outside the page reads white."""

    def __init__(self, grey: np.ndarray) -> None:
        self.h, self.w = grey.shape
        pad = np.pad(grey, 2, constant_values=255)
        self.stride = pad.shape[1]
        self.px = pad.astype(np.int32).ravel()
        row = pad == 255
        row = row[:, :-1] & row[:, 1:]
        white = np.ones(pad.shape, bool)           # True: the 2 x 2 pixels from here on are all white
        white[:-1, :-1] = row[:-1] & row[1:]
        self.white = white.ravel()

    def cols(self, xi: np.ndarray) -> np.ndarray:
        """cols -> columns in px of the source columns xi; far outside the page: a white column"""
        return np.clip(xi + 2, 0, self.w + 2)

    def rows(self, yi: np.ndarray) -> np.ndarray:
        """rows -> rows in px of the source rows yi; far outside the page: a white row"""
        return np.clip(yi + 2, 0, self.h + 2)

    def sample(self, out: np.ndarray, at: np.ndarray, fy: np.ndarray, fx: np.ndarray | None) -> None:
        """sample: writes the bilinear samples into out, which is white before. at: index in px of the upper left
        pixel of each sample; fy, fx: its fractions in 1/1024 px (fx None: 0 everywhere). Rounded half up. A sample
        from 4 white pixels is white: it needs no arithmetic, and on a page that is most of them."""
        need = np.flatnonzero(~self.white.take(at))
        if not len(need):
            return
        at, fy, px = at.reshape(-1)[need], fy.reshape(-1)[need], self.px
        below = at + self.stride
        if fx is None:
            v = (px.take(at) * (_ONE - fy) + px.take(below) * fy + (_ONE >> 1)) >> SUB_BITS
        else:
            fx = fx.reshape(-1)[need]
            top = px.take(at) * (_ONE - fx) + px.take(at + 1) * fx
            bot = px.take(below) * (_ONE - fx) + px.take(below + 1) * fx
            v = (top * (_ONE - fy) + bot * fy + (1 << (2 * SUB_BITS - 1))) >> (2 * SUB_BITS)
        out.reshape(-1)[need] = v


def rotate(grey: np.ndarray, a: int, b: int) -> np.ndarray:
    """rotate <grey> <a> <b> -> the page turned about its centre, a and b: cos and sin times 2^COEF_BITS (hooks.rotate).

    The source of the target pixel (x, y), centre c = (w/2, h/2), in doubled coordinates (2x - w), so that a half-pixel
    centre stays exact: sx = a(x - cx) - b(y - cy) + cx, sy = b(x - cx) + a(y - cy) + cy. Each sum is split into its
    1/1024 px part and the bits below, so that a row needs 32-bit additions only."""
    h, w = grey.shape
    src = _Source(grey)
    sh = COEF_BITS + 1 - SUB_BITS
    half = 1 << (sh - 1)

    def split(v: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
        return (v >> sh).astype(np.int32), (v & ((1 << sh) - 1)).astype(np.int32)
    dx = 2 * np.arange(w, dtype=np.int64) - w
    dy = (2 * np.arange(h, dtype=np.int64) - h)[:, None]
    xx, xx_low = split(a * dx + (w << COEF_BITS) + half)
    xy, xy_low = split(-b * dy)
    yx, yx_low = split(b * dx + (h << COEF_BITS) + half)
    yy, yy_low = split(a * dy)
    out = np.full_like(grey, 255)
    for y0 in range(0, h, _ROWS):
        s = slice(y0, min(h, y0 + _ROWS))
        X = xx + xy[s] + ((xx_low + xy_low[s]) >> sh)
        Y = yx + yy[s] + ((yx_low + yy_low[s]) >> sh)
        at = src.rows(Y >> SUB_BITS) * src.stride + src.cols(X >> SUB_BITS)
        src.sample(out[s], at, Y & (_ONE - 1), X & (_ONE - 1))
    return out


def dewarp(grey: np.ndarray, ya: np.ndarray, da: np.ndarray) -> np.ndarray | None:
    """dewarp <grey> <rows of the tracks> <displacement of each track, a column for each x> -> the straightened page
    (hooks.dewarp), None when the rows are not finite or not strictly increasing.

    The source row of a pixel is float32(y + np.interp(y, ya, da[:, x])), rounded to 1/1024 px. The interval of the
    track rows is the same in every column, so it is found once for a group of rows, not once for each column."""
    ya, da = np.asarray(ya, np.float64), np.asarray(da, np.float64)
    n = len(ya)
    if not n or not np.isfinite(ya).all() or not np.isfinite(da).all() or not (np.diff(ya) > 0).all():
        return None
    h, w = grey.shape
    src = _Source(grey)
    cols = src.cols(np.arange(w, dtype=np.int32))[None, :]
    slope = (da[1:] - da[:-1]) / (ya[1:] - ya[:-1])[:, None]
    y = np.arange(h, dtype=np.float64)
    track = np.searchsorted(ya, y, side="right") - 1           # ya[track] <= y < ya[track + 1]; -1: above the first
    cuts = sorted({*range(0, h, _ROWS), *(np.flatnonzero(np.diff(track)) + 1).tolist(), h})
    out = np.full_like(grey, 255)
    for y0, y1 in zip(cuts, cuts[1:]):
        j = int(track[y0])
        if 0 <= j < n - 1:
            d = slope[j] * (y[y0:y1, None] - ya[j]) + da[j]    # the formula and the order of np.interp
        else:                                                  # above the first track, or from the last one on
            d = np.broadcast_to(da[max(j, 0)], (y1 - y0, w))
        row = (y[y0:y1, None] + d).astype(np.float32)
        Y = np.rint(row.astype(np.float64) * _ONE).astype(np.int32)
        src.sample(out[y0:y1], src.rows(Y >> SUB_BITS) * src.stride + cols, Y & (_ONE - 1), None)
    return out


# =============================================================================
# Ink mask
# =============================================================================
def binarize(norm: np.ndarray, otsu: int, guard: int) -> np.ndarray | None:
    """binarize <flattened grey> <Otsu threshold> <paper guard> -> bool ink mask (hooks.binarize), None for a page with
    fewer than 41 rows or columns.

    (norm < otsu) | (vision.sauvola(norm) & (norm < guard)). Only a pixel between the two thresholds needs its window.
    The window sums are whole numbers; a sum times 1/1681 in float64, rounded to float32, is what cv2.boxFilter gives for
    the mean. The other steps are those of vision.sauvola, in float32."""
    if min(norm.shape) < WINDOW:
        return None
    ink = norm < otsu
    between = np.flatnonzero(~ink & (norm < guard))
    if len(between):
        size, area = (WINDOW, WINDOW), WINDOW * WINDOW
        total = cv2.boxFilter(norm, cv2.CV_32S, size, normalize=False).reshape(-1)[between]
        squares = cv2.sqrBoxFilter(norm, cv2.CV_32S, size, normalize=False).reshape(-1)[between]
        mean = (total * (1 / area)).astype(np.float32)
        dev = np.sqrt(np.maximum((squares * (1 / area)).astype(np.float32) - mean * mean, 0))
        ink.reshape(-1)[between] = norm.reshape(-1)[between].astype(np.float32) < mean * (1 + 0.2 * (dev / 128.0 - 1))
    return ink


# =============================================================================
# Clef search: approximate scores of all candidates
# =============================================================================
_BLUR: dict = {}                   # (taps, n) -> the matrix of _blur_matrix; (taps, n, "rows") -> the products of _row_blur


def _blur_matrix(taps: np.ndarray, n: int) -> np.ndarray:
    """_blur_matrix -> the n x n matrix of the blur of n pixels with taps; border as cv2 (reflected, the edge pixel once)"""
    key = (taps.tobytes(), n)
    got = _BLUR.get(key)
    if got is None:
        reach = len(taps) // 2
        got = np.zeros((n, n), np.float32)
        at = np.arange(n)
        for j in range(-reach, reach + 1):
            src = np.abs(at + j) % max(1, 2 * n - 2)
            np.add.at(got, (at, np.where(src >= n, 2 * n - 2 - src, src)), taps[j + reach])
        if len(_BLUR) >= 64:
            _BLUR.clear()
        _BLUR[key] = got
    return got


def _row_blur(taps: np.ndarray, n: int) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """_row_blur -> (V, V'V, V'1) of the blur matrix V"""
    V = _blur_matrix(taps, n)
    key = (taps.tobytes(), n, "rows")
    if key not in _BLUR:
        _BLUR[key] = V, V.T @ V, V.sum(axis=0)
    return _BLUR[key]


def clef_screen(a: np.ndarray, lines: np.ndarray, colmask: np.ndarray, m: int, taps: np.ndarray, templates: list,
                cand: list) -> np.ndarray | None:
    """clef_screen -> an approximate score of each candidate of a clef search (hooks.clef_screen), or None when the staff
    lines are not whole rows, the mask is not whole columns, or nothing is left between the margins.

    The score is the correlation of the blurred ink with the blurred drawing T (glyph and staff lines). The blur is linear
    and separable, B(T) = V T H': the product with the blurred ink is a sum over T of one fixed image, and the length of
    B(T) is a quadratic form of the columns of the glyph. Its matrix does not depend on the shift of the glyph. So no
    candidate needs a blur. The form is that of `clef_scores` in kernels/src/lib.rs, in float32."""
    h, w = a.shape
    row, col = lines.any(axis=1), colmask.any(axis=0)
    if w <= 2 * m or not len(cand) or not np.array_equal(lines.astype(bool), row[:, None] & col[None, :]) \
            or not np.array_equal(colmask.astype(bool), np.broadcast_to(col, (h, w))):
        return None
    f4 = np.float32
    V, VV, v1 = _row_blur(taps, h)
    H = _blur_matrix(taps, w)[m:w - m]
    n = h * (w - 2 * m)
    c, r = col.astype(f4), row.astype(f4)
    ink = V @ a.astype(f4) @ H.T
    ink -= ink.mean()
    ink_len = np.sqrt((ink * ink).sum())
    # Zeros to the right of the page: a glyph may stand out there, and those columns do not count.
    wide = w + max(tpl.shape[1] for _, tpl in templates)
    hh = (H.T @ H) * c[:, None] * c[None, :]
    HH, P = np.zeros((wide, wide), f4), np.zeros((h, wide), f4)
    h1, lh = np.zeros(wide, f4), np.zeros(wide, f4)
    HH[:w, :w], P[:, :w], h1[:w], lh[:w] = hh, (V.T @ ink @ H) * c, H.sum(axis=0) * c, hh.sum(axis=1)
    lv = VV @ r
    # the parts of the staff lines alone: product with the ink, sum, squared length
    s_ink, s_sum, s_len = float((r @ P).sum()), float(r @ v1) * float(h1.sum()), float(r @ lv) * float(hh.sum())
    cand = np.asarray(cand, np.intp).reshape(-1, 2)
    out = np.empty(len(cand))
    order = np.argsort(cand[:, 0], kind="stable")
    cuts = np.searchsorted(cand[order, 0], np.arange(len(templates) + 1))
    shifts: dict = {}                              # (glyph width, shifts) -> the parts that only depend on them
    for ti, (ty, tpl) in enumerate(templates):
        idx = order[cuts[ti]:cuts[ti + 1]]
        if not len(idx):
            continue
        tx, tw = cand[idx, 1], tpl.shape[1]
        y0, y1 = max(0, ty), min(h, ty + tpl.shape[0])
        g = (tpl[y0 - ty:y1 - ty] * (1 - r[y0:y1, None])).T    # the glyph without the rows of the staff lines
        key = (tw, tx.tobytes())
        if key not in shifts:
            J = tx[:, None] + np.arange(tw)
            shifts[key] = J, HH[J[:, :, None], J[:, None, :]].reshape(len(tx), -1), h1[J], lh[J]
        J, K, h1_j, lh_j = shifts[key]
        prod = s_ink + (g @ P[y0:y1])[np.arange(tw), J].sum(axis=1)
        total = s_sum + h1_j @ (g @ v1[y0:y1])
        square = s_len + 2 * (lh_j @ (g @ lv[y0:y1])) + K @ (g @ (VV[y0:y1, y0:y1] @ g.T)).ravel() - total * total / n
        with np.errstate(all="ignore"):
            out[idx] = np.where(square > 0, prod / (np.sqrt(square) * ink_len), 0.0)
    return out
