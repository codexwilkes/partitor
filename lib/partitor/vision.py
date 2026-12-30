# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Nathan Wilkes
"""Page render, tracking, dewarp, staff and system detection, OCR."""
from __future__ import annotations

import math
import os
import re
import shutil
import subprocess
import tempfile

import cv2
import numpy as np
import pymupdf

from . import npkernels
from .accel import ACCEL, morph_ex
from .config import DEWARP_MIN_PX, MAX_SKEW_DEG, PAPER_GUARD, TRACK_BANDS, TUNE
from .mapping import _NUMERALS, fold_accents
from .model import Staff
from .npkernels import COEF_BITS, SUB_BITS


# =============================================================================
# Page rendering and conditioning
# =============================================================================
def render_page(page: pymupdf.Page, dpi: int) -> np.ndarray:
    """render_page <page> <dpi> -> uint8 grey image (0 black, 255 white)."""
    pix = page.get_pixmap(dpi=dpi, colorspace=pymupdf.csGRAY, alpha=False)
    return np.frombuffer(pix.samples, dtype=np.uint8).reshape(pix.h, pix.w).copy()


def flatten(grey: np.ndarray) -> np.ndarray:
    """flatten <grey> -> grey with an even background (shading, grey paper
    and spine shadow divided out). The background estimate is a grey
    closing at 1/8 scale, which removes all ink smaller than about 8 mm."""
    h, w = grey.shape
    small = cv2.resize(grey, (max(1, w // 8), max(1, h // 8)),
                       interpolation=cv2.INTER_AREA)
    k = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (15, 15))
    bg = morph_ex(small, cv2.MORPH_CLOSE, k)
    bg = cv2.GaussianBlur(bg, (0, 0), 3)
    bg = cv2.resize(bg, (w, h), interpolation=cv2.INTER_LINEAR)
    fast = ACCEL["divide"]                          # a platform kernel: the same bytes (hooks.divide)
    if fast is not None:
        out = fast(grey, bg)
        if out is not None:
            return out
    norm = grey.astype(np.float32) / np.maximum(bg.astype(np.float32), 1.0) * 255.0
    return np.clip(norm, 0, 255).astype(np.uint8)


def sauvola(img: np.ndarray, win: int = 41, k: float = 0.2,
            r: float = 128.0) -> np.ndarray:
    """sauvola <img> -> bool ink mask by local mean and deviation."""
    f = img.astype(np.float32)
    m = cv2.boxFilter(f, -1, (win, win))
    m2 = cv2.boxFilter(f * f, -1, (win, win))
    s = np.sqrt(np.maximum(m2 - m * m, 0))
    return f < m * (1 + k * (s / r - 1))


def binarize(norm: np.ndarray) -> np.ndarray:
    """binarize <flattened grey> -> bool ink mask.

    Otsu ink, united with local (Sauvola) ink that is at least 10% darker
    than the paper (paper is about 255 after flatten). The union never
    makes print lighter than plain Otsu, and it keeps light grey print
    that a global threshold drops (Otsu is low on a page with very dark
    ink, so the paper guard must not depend on it)."""
    otsu, _ = cv2.threshold(norm, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
    fast = ACCEL["binarize"]                        # a platform kernel: the same bytes (hooks.binarize)
    if fast is not None:
        out = fast(norm, int(otsu), PAPER_GUARD)      # otsu of a uint8 image is a whole number
        if out is not None:
            return out
    out = npkernels.binarize(norm, int(otsu), PAPER_GUARD)
    if out is not None:
        return out
    glob = norm < otsu                              # a page smaller than the window
    loc = sauvola(norm) & (norm < PAPER_GUARD)
    return glob | loc


def estimate_skew(ink: np.ndarray) -> float:
    """estimate_skew <ink> -> degrees. Maximises row-projection sharpness."""
    h, w = ink.shape
    f = 1000.0 / max(h, w)
    small = cv2.resize(ink.astype(np.uint8) * 255, (int(w * f), int(h * f)),
                       interpolation=cv2.INTER_AREA)
    best, best_a = -1.0, 0.0
    for a in np.arange(-MAX_SKEW_DEG, MAX_SKEW_DEG + 0.001, 0.1):
        m = cv2.getRotationMatrix2D((small.shape[1] / 2, small.shape[0] / 2), a, 1)
        r = cv2.warpAffine(small, m, (small.shape[1], small.shape[0]),
                           flags=cv2.INTER_NEAREST, borderValue=0)
        prof = r.sum(axis=1, dtype=np.float64)
        score = float(np.sum(np.diff(prof) ** 2))
        if score > best:
            best, best_a = score, a
    return float(best_a)


# Resampling (deskew and dewarp) with integer arithmetic only: the same pixels on every CPU, every
# OpenCV version and in WebAssembly. cv2.warpAffine and cv2.remap are not bit-exact: OpenCV 4.11
# and 5.0 differ by up to 5 grey levels on 6% of a deskewed page, and the SIMD and the plain path
# of one build differ too; a clef read on a near tie then changed (DESIGN.md §12.6).
# The numpy code that does it fast is in npkernels; _sample is the plain form of it.
_STRIP = 256                   # rows a step: bounded memory (WebAssembly)


def _sample(grey: np.ndarray, X: np.ndarray, Y: np.ndarray) -> np.ndarray:
    """_sample -> uint8 bilinear samples of grey at the fixed-point
    positions X, Y (int64, SUB_BITS fraction bits). Outside the image the
    page is white (255), as borderValue=255. Rounded half up."""
    S = 1 << SUB_BITS
    h, w = grey.shape
    pad = np.pad(grey, 1, constant_values=255).astype(np.int64)
    xi, yi = X >> SUB_BITS, Y >> SUB_BITS          # floor, also below 0
    fx, fy = X & (S - 1), Y & (S - 1)
    inside = (xi >= -1) & (xi <= w - 1) & (yi >= -1) & (yi <= h - 1)
    xa, ya = np.clip(xi + 1, 0, w), np.clip(yi + 1, 0, h)
    top = pad[ya, xa] * (S - fx) + pad[ya, xa + 1] * fx
    bot = pad[ya + 1, xa] * (S - fx) + pad[ya + 1, xa + 1] * fx
    v = (top * (S - fy) + bot * fy + (1 << (2 * SUB_BITS - 1))) >> (2 * SUB_BITS)
    v[~inside] = 255
    return v.astype(np.uint8)


def rotate(grey: np.ndarray, deg: float) -> np.ndarray:
    """rotate <grey> <deg> -> grey turned by deg about the image centre
    (counter-clockwise for deg > 0, the sense of cv2.getRotationMatrix2D),
    bilinear, white outside. Integer arithmetic (npkernels.rotate)."""
    if abs(deg) < 0.05:
        return grey
    a = round(math.cos(math.radians(deg)) * (1 << COEF_BITS))
    b = round(math.sin(math.radians(deg)) * (1 << COEF_BITS))
    fast = ACCEL["rotate"]                          # a platform kernel: the same bytes (hooks.rotate)
    if fast is not None:
        got = fast(grey, a, b)
        if got is not None:
            return got
    return npkernels.rotate(grey, a, b)


def run_lengths(ink: np.ndarray) -> tuple[int, int]:
    """run_lengths <ink> -> (line thickness, staff space gap) in px.

    Most common vertical black run = line thickness; most common white run
    = gap between lines. Classic OMR estimate."""
    h, w = ink.shape
    cols = ink[:, :: max(1, w // 300)].T
    black, white = np.zeros(h + 1, np.int64), np.zeros(h + 1, np.int64)
    for col in cols:
        d = np.diff(np.concatenate(([0], col.astype(np.int8), [0])))
        starts, ends = np.flatnonzero(d == 1), np.flatnonzero(d == -1)
        if len(starts) == 0:
            continue
        np.add.at(black, ends - starts, 1)
        if len(starts) > 1:
            np.add.at(white, starts[1:] - ends[:-1], 1)
    thick = int(np.argmax(black[1:]) + 1)
    gap = int(np.argmax(white[1:]) + 1)
    return thick, gap


def line_mask(ink: np.ndarray, sp: float, open_len: float) -> np.ndarray:
    """line_mask -> bool mask of horizontal line pixels. Small breaks
    (faint or dotted lines in scans) are bridged before the opening."""
    closed = hclose(ink, max(3, int(0.6 * sp)))
    return hopen(closed, max(15, int(open_len)))


# Morphology with a 1 x length rectangle, in numpy. OpenCV in Pyodide has no SIMD and runs one
# thread: a long kernel there was up to 140 times slower than native (the gate below took 18 s a
# page). These give the same pixels as cv2.morphologyEx with cv2.getStructuringElement(
# MORPH_RECT, (length, 1)): the anchor at length // 2 and OpenCV's default border (outside the
# page, an erosion sees ink and a dilation sees paper). Unit tests compare them with OpenCV,
# natively and in Pyodide (0.45.5).
def _hwindow(a: np.ndarray, length: int, ink: bool) -> np.ndarray:
    """_hwindow -> per pixel, the AND (ink=True: erosion) or the OR (ink=False: dilation) of the
    `length` pixels from x - length // 2 on; outside the page counts as `ink`. A window minimum
    or maximum by doubling: log2(length) steps."""
    fast = ACCEL["morph"]                           # a platform kernel: the same bytes (hooks.morph)
    if fast is not None:
        # a C-contiguous bool array goes in as its own bytes (0 and 1) without a copy; the kernel gives 0 and 1 back
        # for 0/1 input (hooks.morph), so its array is read as bool without a copy either (1.2.6)
        src = a.view(np.uint8) if a.dtype == np.bool_ and a.flags.c_contiguous else a.astype(np.uint8)
        got = fast(src, 0 if ink else 1, np.ones((1, length), np.uint8))
        if got is not None:
            if got.dtype == np.uint8 and got.flags.c_contiguous and got.flags.writeable:
                return got.view(bool)
            return got.astype(bool)
    op = np.logical_and if ink else np.logical_or
    cur = np.pad(a, ((0, 0), (length // 2, length - 1 - length // 2)), constant_values=ink)
    n = 1
    while 2 * n <= length:
        cur = op(cur[:, :-n], cur[:, n:])
        n *= 2
    if n < length:
        cur = op(cur[:, :-(length - n)], cur[:, length - n:])
    return cur


def hopen(ink: np.ndarray, length: int) -> np.ndarray:
    """hopen -> bool mask: an opening of `ink` with a 1 x `length` rectangle (runs of ink at
    least `length` long; at the page edge, as OpenCV)."""
    ink = ink.astype(bool, copy=False)
    return _hwindow(_hwindow(ink, length, True), length, False)


def hclose(ink: np.ndarray, length: int) -> np.ndarray:
    """hclose -> bool mask: a closing of `ink` with a 1 x `length` rectangle (gaps shorter
    than `length` filled; at the page edge, as OpenCV)."""
    ink = ink.astype(bool, copy=False)
    return _hwindow(_hwindow(ink, length, False), length, True)


def rows_with_run(ink: np.ndarray, length: int) -> np.ndarray:
    """rows_with_run -> bool per row: hopen(ink, length) keeps ink in the row: a run of `length`
    pixels, or a shorter run that touches the left edge (length - length // 2) or the right edge
    (length // 2 + 1), or a full row. Only the rows with at least length // 2 ink pixels (or a
    full row) can pass, so only those are eroded: the missed-staff gate with a kernel of 35% of
    the page width runs in milliseconds, also on Linux."""
    ink = ink.astype(bool, copy=False)
    out = np.zeros(ink.shape[0], bool)
    cand = np.flatnonzero(np.count_nonzero(ink, axis=1) >= min(length // 2, ink.shape[1]))
    if len(cand):
        out[cand] = _hwindow(ink[cand], length, True).any(axis=1)
    return out


# =============================================================================
# Staff tracking (bands) and dewarp
# =============================================================================
def staff_tracks(ink: np.ndarray, thick: int, sp: float,
                 nb: int = TRACK_BANDS) -> list[list[tuple[float, list[float]]]]:
    """staff_tracks -> staff tracks across the page.

    Each band (1/nb of the width) gives 5-line staff candidates from its
    own row projection, so a bent staff is still straight inside one band.
    Candidates are linked band to band (slope-predicted, within 0.8 sp).
    A track = [(band centre x, 5 line rows), ...]; kept with >= nb/4 bands."""
    h, w = ink.shape
    lm = line_mask(ink, sp, 2.5 * sp)
    bw = w / nb
    cands: list[list[tuple[float, list[float]]]] = []
    for b in range(nb):
        x0, x1 = int(b * bw), int((b + 1) * bw)
        prof = lm[:, x0:x1].sum(axis=1) / max(1, x1 - x0)
        rows = prof > 0.45
        d = np.diff(np.concatenate(([0], rows.astype(np.int8), [0])))
        st, en = np.flatnonzero(d == 1), np.flatnonzero(d == -1)
        ls = [(a + z - 1) / 2.0 for a, z in zip(st, en) if z - a <= 2.5 * thick + 3]
        found = []
        i = 0
        while i + 4 < len(ls):
            g = ls[i:i + 5]
            if np.all(np.abs(np.diff(g) - sp) < 0.25 * sp):
                found.append(((x0 + x1) / 2.0, g))
                i += 5
            else:
                i += 1
        cands.append(found)
    tracks: list[list[tuple[int, float, list[float]]]] = []
    for b in range(nb):
        for xc, g in cands[b]:
            best, bd = None, 1e9
            for t in tracks:
                lb, _, ll = t[-1]
                if lb == b or b - lb > 4:
                    continue
                pred = ll[2]
                if len(t) >= 2:
                    pb, _, pl = t[-2]
                    pred = ll[2] + (ll[2] - pl[2]) / (lb - pb) * (b - lb)
                dd = abs(g[2] - pred)
                if dd < 0.8 * sp and dd < bd:
                    best, bd = t, dd
            if best is not None:
                best.append((b, xc, g))
            else:
                tracks.append([(b, xc, g)])
    keep = [t for t in tracks if len(t) >= max(3, nb // 4)]
    return [[(xc, g) for _, xc, g in t] for t in keep]


def track_fit(track: list[tuple[float, list[float]]], w: int) -> np.ndarray:
    """track_fit -> middle-line row for every column.

    Piecewise linear between the band points (a page curl is not a clean
    parabola), lightly smoothed, constant beyond the first/last band."""
    bx = np.array([c[0] for c in track])
    by = np.array([c[1][2] for c in track], dtype=np.float64)
    if len(by) >= 5:
        by = np.convolve(np.pad(by, 1, mode="edge"), [0.25, 0.5, 0.25], mode="valid")
    return np.interp(np.arange(w, dtype=np.float64), bx, by)


def dewarp(grey: np.ndarray, tracks: list, w: int, h: int
           ) -> tuple[np.ndarray, float]:
    """dewarp -> (straightened grey, max correction px).

    Vertical displacement per column, from the fitted staff tracks,
    interpolated between staves (constant above the first and below the
    last). No change below DEWARP_MIN_PX."""
    if not tracks:
        return grey, 0.0
    Y, D = [], []
    for t in tracks:
        yfit = track_fit(t, w)
        mean = float(np.mean(yfit))
        Y.append(mean)
        D.append(yfit - mean)
    order = np.argsort(Y)
    Ya = np.array(Y)[order]
    Da = np.array(D)[order]
    dmax = float(np.abs(Da).max())
    if dmax < DEWARP_MIN_PX:
        return grey, 0.0
    fast = ACCEL["dewarp"]                          # a platform kernel: all of what follows (hooks.dewarp)
    if fast is not None:
        got = fast(grey, Ya, Da)
        if got is not None:
            return got, dmax
    got = npkernels.dewarp(grey, Ya, Da)
    if got is not None:
        return got, dmax
    rows = np.arange(h, dtype=np.float32)           # two tracks at one row: np.interp decides
    mapy = np.empty((h, w), np.float32)
    for x in range(w):
        mapy[:, x] = rows + np.interp(rows, Ya, Da[:, x])
    fast = ACCEL["warp_y"]                          # a platform kernel: the same bytes (hooks.warp_y)
    if fast is not None:
        got = fast(grey, mapy)
        if got is not None:
            return got, dmax
    X = np.arange(w, dtype=np.int64)[None, :] << SUB_BITS
    out = np.empty_like(grey)
    for y0 in range(0, h, _STRIP):                  # mapy rounded to 1/1024 px (exact float64)
        Y = np.rint(mapy[y0:y0 + _STRIP].astype(np.float64) * (1 << SUB_BITS)).astype(np.int64)
        out[y0:y0 + Y.shape[0]] = _sample(grey, np.broadcast_to(X, Y.shape), Y)
    return out, dmax


# =============================================================================
# Staff and system detection
# =============================================================================
LOW_SINGLE = 0.05    # one gap may be this fraction of sp below the lower bound if the mean is above it
LOW_GAP = 0.35       # a line gap may be this fraction of sp below sp (see gaps_fit)


def gaps_fit(gaps, sp: float, up: float) -> bool:
    """gaps_fit -> True when every line gap of a 5-line group is a staff gap
    of the page: up to `up` x sp above sp and up to LOW_GAP x sp below it.
    The bounds are not equal on purpose. A staff 1.3 x larger than the page
    size (an organ realization) has to stay outside, so that it is read as a
    second size (analyse_page_mixed); a smaller staff (score E: 17.5 px
    on a page of 23) has to be found, and the centres of its lines are
    measured to about 1 px, so its first gap stood 0.1 px outside the old
    bound (0.8.57, 0.8.60)."""
    g = np.asarray(gaps, float)
    low = sp - LOW_GAP * sp
    # the lower bound holds for the mean gap; a single gap may stand
    # LOW_SINGLE below it (a bowed line near the page edge: 14.5 px against
    # 14.95, score E p4, 0.8.65)
    return bool(np.all(g < sp + up * sp) and np.all(g > low - LOW_SINGLE * sp)
                and g.mean() > low)


def detect_staves(ink: np.ndarray, thick: int, gap: int, page: int
                  ) -> tuple[list[Staff], np.ndarray]:
    """detect_staves -> (staves, long-horizontal-line mask).

    Runs on a straightened page. Lines = row runs of the line mask longer
    than 25% of the longest; 5 lines at staff spacing = one staff. A staff
    must be at least 8 sp long. Each line gap
    must fit gaps_fit()."""
    sp = gap + thick
    hmask = line_mask(ink, sp, max(6 * sp, 15))
    # unbridged lines for the staff extent: bridging would join a bracket
    # or brace to the line ends and move the staff start left
    raw = hopen(ink, max(9, int(2 * sp)))
    prof = hmask.sum(axis=1)
    if prof.max() == 0:
        return [], hmask
    rows = prof > 0.25 * prof.max()
    d = np.diff(np.concatenate(([0], rows.astype(np.int8), [0])))
    starts, ends = np.flatnonzero(d == 1), np.flatnonzero(d == -1)
    runs: list[list[int]] = []
    for s0, e0 in zip(starts, ends):            # merge runs split by a
        if runs and s0 - runs[-1][1] <= thick \
                and e0 - runs[-1][0] <= 3 * thick + 4:   # residual bend; not two lines
            runs[-1][1] = int(e0)
        else:
            runs.append([int(s0), int(e0)])
    lines = [((s0 + e0 - 1) / 2.0, s0, e0) for s0, e0 in runs
             if e0 - s0 <= 3 * thick + 4]
    staves: list[Staff] = []
    used: set[int] = set()
    i = 0
    while i + 4 < len(lines):
        grp = lines[i:i + 5]
        ds = np.diff([g[0] for g in grp])
        if gaps_fit(ds, sp, 0.3) and (_weak_first(lines, i, prof, sp) or _ledger_first(lines, i, prof, sp)):
            i += 1                               # a beam or ledger lines above the staff, not its first line
            continue
        if gaps_fit(ds, sp, 0.3):
            ext = staff_extent(hmask, grp, thick, sp)
            if ext is not None:
                ext = (refine_start(raw, grp, thick, sp, ext[0]), ext[1])
            if ext is not None and ext[1] - ext[0] >= 8 * sp:
                staves.append(Staff(page, len(staves), [g[0] for g in grp],
                                    ext[0], ext[1], x0_found=ext[0]))
                used.update(range(i, i + 5))
                i += 5
                continue
        i += 1
    extra = _beam_staves(hmask, raw, lines, runs, used, staves, thick, sp, page)
    if extra:
        staves = sorted(staves + extra, key=lambda st: st.lines[0])
        for k, st in enumerate(staves):
            st.idx = k
    extend_starts(ink, staves, thick, sp)
    follow_lost_starts(raw, staves, thick, sp)
    return staves, hmask


def _weak_first(lines: list, i: int, prof: np.ndarray, sp: float) -> bool:
    """_weak_first -> True when the five runs from i fit the line gaps, the five from i + 1 fit
    them too with gaps more even by 0.1 sp or more, and run i is weaker in the line mask than run
    i + 5: run i is a beam above the staff (VEC-1, 0.61.4; Op. 18/4-4 p4: a beam of 13 px, weight
    763 against 2837, was line 1 and the real line 5 was left out). Staves of a page stand 4 sp
    or more apart, so on a healthy page the five runs from i + 1 never fit."""
    if i + 5 >= len(lines):
        return False
    a = np.diff([g[0] for g in lines[i:i + 5]])
    b = np.diff([g[0] for g in lines[i + 1:i + 6]])
    if not gaps_fit(b, sp, 0.3):
        return False
    if (a.max() - a.min()) - (b.max() - b.min()) < 0.1 * sp:
        return False
    w = lambda g: int(prof[g[1]:g[2]].max())          # noqa: E731
    return w(lines[i]) < w(lines[i + 5])


LEDGER_ROW_SHARE = 0.75   # a top line weaker than this share of the lines under it is no staff line


def _ledger_first(lines: list, i: int, prof: np.ndarray, sp: float) -> bool:
    """_ledger_first -> True when the five runs from i + 1 fit the line gaps too and run i is under
    LEDGER_ROW_SHARE of their median weight in the line mask: run i is a row of short ledger lines
    (a high passage fills enough of the width to pass as a line) at the staff spacing, so it was
    line 1 and the real fifth line was left out: every note on the staff read two steps too low.
    Staves of a page stand 4 sp or more apart, so on a healthy page the five runs from i + 1
    never fit."""
    if i + 5 >= len(lines) or not gaps_fit(np.diff([g[0] for g in lines[i + 1:i + 6]]), sp, 0.3):
        return False
    w = [int(prof[g[1]:g[2]].max()) for g in lines[i:i + 6]]
    return w[0] < LEDGER_ROW_SHARE * float(np.median(w[1:]))


BEAM_SKIP = 2         # _beam_staves: at most this many runs inside one staff are passed over


def _beam_staves(hmask: np.ndarray, raw: np.ndarray, lines: list, runs: list, used: set,
                 staves: list, thick: int, sp: float, page: int) -> list:
    """_beam_staves -> staves found among the line runs that the first pass left (VEC-1, 0.61.4).

    Dense beams of an engraved score are long horizontal runs too. A beam between two lines of a
    staff is a sixth run, and no five runs in a row fit the line gaps; a beam that touches a line
    makes one run too tall to be a line (score Op. 18/4, a beam of 23 px on a line of 3). Here a
    staff is five runs at line gaps among the next 5 + BEAM_SKIP runs that no staff took: runs
    between them are passed over (they lie inside the staff), and a tall run takes the place of
    a line when the rows it covers hold the row the gaps of the other lines give. A staff found
    must not overlap a staff of the first pass. Pages the first pass reads whole add nothing."""
    from itertools import combinations
    free = [k for k in range(len(lines)) if k not in used]
    if len(free) < 3:
        return []
    tall = [((s0 + e0 - 1) / 2.0, s0, e0) for s0, e0 in runs if e0 - s0 > 3 * thick + 4
            and e0 - s0 <= 2 * sp]
    taken = [(st.lines[0] - 0.5 * sp, st.lines[-1] + 0.5 * sp) for st in staves]
    out: list[Staff] = []
    j = 0
    while j < len(free):
        k0 = free[j]
        top = lines[k0][0]
        if any(a <= top <= b for a, b in taken):
            j += 1
            continue
        near = [lines[k] for k in free[j + 1:j + 5 + BEAM_SKIP] if lines[k][0] - top < 4.6 * sp]
        near += [t for t in tall if 0.5 * sp < abs(t[0] - top) < 4.6 * sp]
        near.sort(key=lambda g: g[0])
        found = None
        for n_tall in (0, 1):
            for pick in combinations(range(len(near)), 4):
                grp = sorted([lines[k0]] + [near[q] for q in pick], key=lambda g: g[0])
                if sum(1 for g in grp if g[2] - g[1] > 3 * thick + 4) != n_tall:
                    continue
                ys = [g[0] for g in grp]
                if n_tall:                       # the tall run: the row the other lines give
                    q = next(i_ for i_, g in enumerate(grp) if g[2] - g[1] > 3 * thick + 4)
                    thin = [(i_, y) for i_, y in enumerate(ys) if i_ != q]
                    a, b = np.polyfit([t[0] for t in thin], [t[1] for t in thin], 1)
                    yq = a * q + b
                    if not grp[q][1] - thick <= yq <= grp[q][2] + thick:
                        continue
                    ys[q] = float(yq)
                    grp[q] = (float(yq), int(yq) - thick // 2, int(yq) + thick // 2 + 1)
                if not gaps_fit(np.diff(ys), sp, 0.3):
                    continue
                ext = staff_extent(hmask, grp, thick, sp)
                if ext is None or ext[1] - ext[0] < 8 * sp:
                    continue
                found = (ys, (refine_start(raw, grp, thick, sp, ext[0]), ext[1]))
                break
            if found:
                break
        if not found:
            j += 1
            continue
        ys, ext = found
        if any(not (ys[-1] < a or ys[0] > b) for a, b in taken):
            j += 1
            continue
        out.append(Staff(page, 0, ys, ext[0], ext[1], x0_found=ext[0]))
        taken.append((ys[0] - 0.5 * sp, ys[-1] + 0.5 * sp))
        while j < len(free) and lines[free[j]][0] <= ys[-1] + thick:
            j += 1
    return out


def follow_lost_starts(raw: np.ndarray, staves: list[Staff], thick: int, sp: float) -> None:
    """A staff that still starts more than 4 sp right of the median start of the page after
    extend_starts lost its start: follow_start follows its lines to the left (0.59.1). It runs
    after extend_starts, so a followed start is not extended again (a scan of two pages: the
    facing page's lines stand on the same rows past the gutter). Nearer starts are left to
    align_system_start, which joins starts within 4 sp; an indent has no lines to follow."""
    if len(staves) < 3:
        return
    med = float(np.median([st.x0 for st in staves]))
    for st in staves:
        if st.x0 - med > 4 * sp:
            st.x0 = st.x0_found = follow_start(raw, [(y,) for y in st.lines], thick, sp, st.x0)


def extend_starts(ink: np.ndarray, staves: list[Staff], thick: int, sp: float) -> None:
    """extend_starts: move staff starts left over faint or dotted lines.

    staff_extent needs 4 of 5 lines solid at the same column. On a faded
    scan the left part of the lines is dotted: the longest solid run starts
    far right of the real start and the staves of one system start at
    scattered x (0.8.1: Schuetz, In lectulo, pages 2, 4, 6). Engraved
    systems of a page start at about one x, the page edge L: the first
    column where the line rows of all staves together hold ink (window 1 sp,
    at least 20%; then the first column with ink on 30% of the rows). A staff more than 4 sp right of L moves its start to L
    when the stretch from L to its start holds ink on each of its 5 line
    rows (at least 10% of the columns) and on average 20%, and the spaces
    between its lines are (nearly) blank there. An indent is blank there, a
    label is text with ink in the spaces too: both keep their start.
    Healthy pages move nothing."""
    if not staves:
        return
    n = ink.shape[1]
    w = max(1, int(sp))
    bands = [[ink[max(0, int(l - thick)):int(l + thick) + 1].any(axis=0) for l in st.lines]
             for st in staves]
    agg = np.mean([b for bb in bands for b in bb], axis=0)
    cs = np.concatenate(([0.0], np.cumsum(agg)))
    win = (cs[w:] - cs[:-w]) / w
    hit = np.flatnonzero(win >= 0.2)
    if not hit.size:
        return
    # the left-aligned window sees a barline or bracket up to 1 sp early:
    # take the first column inside it that holds ink on 30% of the rows
    first = int(hit[0])
    col = np.flatnonzero(agg[first:first + w] >= 0.3)
    left = first + int(col[0]) if col.size else first
    for st, bb in zip(staves, bands):
        if st.x0 - left <= 4 * sp:
            continue
        dens = [float(b[left:st.x0].mean()) for b in bb]
        if min(dens) >= 0.10 and float(np.mean(dens)) >= 0.20:
            # faint lines leave the spaces between the lines blank; a label
            # (text 2-3 sp high) has ink there too. 0.8.29: a label of two
            # lines kept in the staff gave the staff the start of the label
            gaps = [float(ink[int(a + thick) + 1:int(b - thick), left:st.x0].any(axis=0).mean())
                    for a, b in zip(st.lines, st.lines[1:])]
            if float(np.mean(gaps)) <= 0.5 * float(np.mean(dens)):
                st.x0 = left


FOLLOW_MAX = 8.0      # follow_start: at most this many sp left of the start as found
FOLLOW_STEP = 2       # ... a line row moves at most this many px from one column to the next


def follow_start(raw: np.ndarray, grp: list, thick: int, sp: float, x0: int) -> int:
    """follow_start -> the staff start, left of x0 where the lines go on: each line is followed
    column by column to the left in the unbridged line mask, its row moving with the line (at most
    FOLLOW_STEP px a column), so a line that a scan curl bends away from its row is still seen
    (staff_extent looks only within one line thickness of the row: the start came after the
    bend). It ends where fewer than 4 of the 5 lines are seen for 1 sp; x0 when nothing is
    found. Clefs, noteheads and label letters are not in the mask (no long horizontal run)."""
    h = raw.shape[0]
    lo = max(0, int(x0 - FOLLOW_MAX * sp))
    rows = [float(g[0]) for g in grp]
    band = thick + FOLLOW_STEP
    seen_at = x0
    miss = 0
    for x in range(x0 - 1, lo - 1, -1):
        hits = 0
        for j, y in enumerate(rows):
            r0, r1 = max(0, int(round(y - band))), min(h, int(round(y + band)) + 1)
            ys = np.flatnonzero(raw[r0:r1, x])
            if ys.size:
                c = r0 + float(ys.mean())
                rows[j] = y + max(-FOLLOW_STEP, min(FOLLOW_STEP, c - y))
                hits += 1
        if hits >= 4:
            seen_at, miss = x, 0
        else:
            miss += 1
            if miss >= sp:
                break
    return seen_at


def refine_start(raw: np.ndarray, grp: list, thick: int, sp: float, x0: int) -> int:
    """refine_start -> first column at or right of x0 (within 2.5 sp) where
    4 of 5 line rows hold unbridged line pixels. Bridging joins a bracket
    or barline to the line ends; this finds where the lines really start.
    Returns x0 when no such column is found (broken scan lines)."""
    x1 = min(raw.shape[1], int(x0 + 2.5 * sp))
    cnt = np.zeros(max(0, x1 - x0), np.int16)
    for g in grp:
        r0, r1 = max(0, int(g[0] - thick)), int(g[0] + thick) + 1
        cnt += raw[r0:r1, x0:x1].any(axis=0)
    hit = np.flatnonzero(cnt >= 4)
    return int(x0 + hit[0]) if hit.size else x0


def staff_extent(hmask: np.ndarray, grp: list, thick: int, sp: float
                 ) -> tuple[int, int] | None:
    """staff_extent -> (x0, x1) of a staff: the longest run of columns
    where at least 4 of the 5 line rows hold line pixels (gaps below 1 sp
    bridged: broken scan lines). Label text and incipit staves to the left
    drop out. The start is then refined with refine_start()."""
    cnt = np.zeros(hmask.shape[1], np.int16)
    for g in grp:
        r0, r1 = max(0, int(g[0] - thick)), int(g[0] + thick) + 1
        cnt += hmask[r0:r1].any(axis=0)
    cov = cnt >= 4
    d = np.diff(np.concatenate(([0], cov.astype(np.int8), [0])))
    st, en = np.flatnonzero(d == 1), np.flatnonzero(d == -1)
    if st.size == 0:
        return None
    runs = [[int(st[0]), int(en[0])]]
    for a, b in zip(st[1:], en[1:]):
        if a - runs[-1][1] < sp:
            runs[-1][1] = int(b)
        else:
            runs.append([int(a), int(b)])
    best = max(runs, key=lambda r: r[1] - r[0])
    return best[0], best[1] - 1


def gap_column_fraction(ink: np.ndarray, a: Staff, b: Staff, thick: int
                        ) -> np.ndarray:
    """Ink fraction per column over the gap between staff a and staff b."""
    g0, g1 = int(a.bottom + thick) + 1, int(b.top - thick) - 1
    if g1 <= g0:
        return np.zeros(ink.shape[1])
    return ink[g0:g1 + 1].mean(axis=0)


def staff_barline_xs(ink: np.ndarray, st: Staff, sp: float) -> list[float]:
    """staff_barline_xs -> x of the thin columns that stand over the whole height of one staff
    (a barline drawn on this staff alone, or a stem that crosses it), right of its clef zone."""
    top, bot = int(st.top), int(st.bottom) + 1
    if bot <= top or st.x1 <= st.x0:
        return []
    cov = ink[top:bot, st.x0:st.x1 + 1].mean(axis=0) >= 0.85
    d = np.diff(np.concatenate(([0], cov.astype(np.int8), [0])))
    out = []
    for u, v in zip(np.flatnonzero(d == 1), np.flatnonzero(d == -1)):
        xc = st.x0 + (u + v - 1) / 2.0
        if v - u <= 1.2 * sp and xc > st.x0 + 3.5 * sp:
            out.append(float(xc))
    return out


def barlines_disagree(ink: np.ndarray, a: Staff, b: Staff, sp: float) -> bool:
    """barlines_disagree -> True when the barlines drawn on staff a and on staff b do not stand at
    the same x: two staves of one system have the same bars, two systems do not. Needs 4 or more
    columns on each staff, and at most a quarter of the fewer of them in common (the end of the
    system may stand at one x on both; so may a stem)."""
    xa, xb = staff_barline_xs(ink, a, sp), staff_barline_xs(ink, b, sp)
    if min(len(xa), len(xb)) < 4:
        return False
    common = sum(1 for x in xa if any(abs(x - y) <= 0.6 * sp for y in xb))
    return 4 * common <= min(len(xa), len(xb))


def break_evidence(ink: np.ndarray, staves: list[Staff], i: int, sp: float, fracs: list,
                   conn: list) -> str:
    """break_evidence -> why the gap after staff i is a break between two systems, or ''.

    Musical structure first, spacing last (0.65 order of evidence): (1) the system-start line,
    bracket or brace, of a neighbouring gap runs solid at some columns and the gap here is blank
    at those columns: the line ends above and starts again below; (2) the barlines of the two
    staves do not stand at one x; (3) the two staves start 3 sp or more apart. Evidence 1 or 2
    overrides rule (c) of group_systems, a gap size and a few marks in the gap (a clef that
    reaches up into it). Padouana 22 p1: gap 204 px against 264 px in the systems, a clef above
    staff 5 makes 0.26 ink in the zone."""
    a, b = staves[i], staves[i + 1]
    cols = sorted({int(c) for k in (i - 1, i + 1) if 0 <= k < len(conn) for c in conn[k]})
    if cols and float(fracs[i][cols].max()) < 0.15:
        return "start line ends"
    if barlines_disagree(ink, a, b, sp):
        return "barlines differ"
    if a.x0_found >= 0 and b.x0_found >= 0 and abs(a.x0_found - b.x0_found) >= 3 * sp \
            and abs(a.x0 - b.x0) >= 3 * sp:
        return "starts differ"
    return ""


def group_systems(ink: np.ndarray, staves: list[Staff], sp: float, thick: int
                  ) -> list[list[Staff]]:
    """group_systems -> staves grouped into systems.

    A gap is joined when (a) the system-start zone has a column that is
    at least 50% ink across the gap (solid, dotted or broken barline,
    bracket), or (b) two or more columns across the staff are at least 60%
    ink (Mensurstriche), or (c) it has no evidence but is no wider than
    1.2 x the median joined gap on the page, and (d) none of the structure evidence of
    break_evidence() (a start line that ends, barlines that differ, starts that differ) shows a
    break between the two staves. A page with no joined gap
    falls back to gap-size clustering. Rule (c) needs some ink (0.15) in
    the system-start zone when two or more gaps on the page have a bracket
    or barline (0.3.0-dev.21). On a page where eight or more gaps have one
    and each is solid (90% or more: a clean engraved full score), rule (c)
    joins nothing: a gap without it is between two systems. Two small neighbouring groups that
    make a full system of the page are joined (_join_by_rhythm, 0.8.53)."""
    if not staves:
        return []
    joined: list[bool | None] = []
    zone_max: list[float] = []
    fracs: list[np.ndarray] = []
    conn: list[np.ndarray] = []                   # columns of a solid start line, by gap
    for a, b in zip(staves, staves[1:]):
        frac = gap_column_fraction(ink, a, b, thick)
        fracs.append(frac)
        conn.append(np.zeros(0, int))
        # the starts as found count too: extend_starts may have moved a start
        # left over the connector (score A p17: staves start at x 404, the system
        # barline stands there, the start moved to 346)
        xs = [x for s_ in (a, b) for x in (s_.x0, s_.x0_found) if x >= 0]
        zx0 = max(0, min(xs) - int(3 * sp))
        zx1 = min(ink.shape[1], max(xs) + int(1 * sp))
        zm = float(frac[zx0:zx1].max()) if frac[zx0:zx1].size else 0.0
        zone_max.append(zm)
        if zm >= 0.5:
            conn[-1] = np.flatnonzero(frac[zx0:zx1] >= 0.5) + zx0
            joined.append(True)
            continue
        inner = frac[max(a.x0, b.x0) + int(1 * sp):min(a.x1, b.x1)] >= 0.6
        d = np.diff(np.concatenate(([0], inner.astype(np.int8), [0])))
        positions = int((d == 1).sum())
        joined.append(True if positions >= 2 else None)
    gaps_all = [b.top - a.bottom for a, b in zip(staves, staves[1:])]
    known = [g for g, j in zip(gaps_all, joined) if j]
    if known:
        # a gap without evidence joins when it is no wider than the joined
        # gaps on the same page (lyrics may widen a gap by about 20%)
        lim = 1.2 * float(np.median(known))
        # ... but not a gap with no connecting ink at all at the system
        # start when other gaps on the page have a bracket or barline: the
        # bracket shows where a system ends (operator request 2026-10-25; score A p53:
        # four small systems joined into one of 18 staves). Broken scan
        # barlines leave some ink (0.15 or more).
        n_bar = sum(1 for zm in zone_max if zm >= 0.5)
        # many solid connectors and no weak one: two systems of a full score whose gap is as
        # narrow as the gaps in them, with a few marks in it, stay two (MFO, 14 + 14 staves)
        clean = n_bar >= 8 and min(zm for zm in zone_max if zm >= 0.5) >= 0.9
        # musical structure first: a start line that ends, barlines that differ or starts that
        # differ prove a break, whatever the gap size and the marks in the gap say
        proved = [not j and bool(break_evidence(ink, staves, i, sp, fracs, conn))
                  for i, j in enumerate(joined)]
        joined = [True if j else bool(not clean and not pr and g <= lim and (zm >= 0.15 or n_bar < 2))
                  for g, j, zm, pr in zip(gaps_all, joined, zone_max, proved)]
        # ... and not a cut inside a run of equal gaps: a gap with no ink at
        # all that equals (within 3%) a neighbouring gap the rules above
        # joined, and that has no ink at the system start either, stays
        # joined (a neighbour with a bracket or barline makes the blank gap a
        # real break: score A p38, systems of 4 and 3 staves). A blank system start (the connector missing on
        # some pages, or measured left of it after extend_starts) must not cut
        # seven equal gaps at the one place (score A p5: 4 + 13 staves instead
        # of 17). A real cut between systems is wider than the gaps in them.
        for _ in range(len(joined)):
            more = False
            for i, (g, zm) in enumerate(zip(gaps_all, zone_max)):
                if joined[i] or zm >= 0.15 or g > lim or proved[i]:
                    continue
                for k in (i - 1, i + 1):
                    if 0 <= k < len(joined) and joined[k] and zone_max[k] < 0.15 \
                            and abs(gaps_all[k] - g) <= 0.03 * g:
                        joined[i] = more = True
                        break
            if not more:
                break
    if not any(j for j in joined) and len(staves) > 1:
        gaps = np.array([b.top - a.bottom for a, b in zip(staves, staves[1:])])
        if gaps.max() / max(gaps.min(), 1.0) >= 1.4:
            cut = float(np.sqrt(gaps.max() * gaps.min()))
            joined = [bool(g < cut) for g in gaps]
        else:
            joined = [True] * len(gaps)
    groups, cur = [], [staves[0]]
    for st, j in zip(staves[1:], joined):
        if j:
            cur.append(st)
        else:
            groups.append(cur)
            cur = [st]
    groups.append(cur)
    return _join_by_rhythm(groups, gaps_all, zone_max, sp)


def _join_by_rhythm(groups: list[list[Staff]], gaps_all: list[float],
                    zone_max: list[float], sp: float) -> list[list[Staff]]:
    """_join_by_rhythm -> groups, two small neighbours joined into one system.

    Two neighbouring groups are one system when together they have as many
    staves as the full systems of the page (the size 2 or more groups have,
    the largest such size), both are smaller, they start at one x, and the
    gap between them is no wider than the widest gap a connector proves to
    be inside a system. score E p1: the first system has no
    connector between its instrument staves and its organ staves (2 + 2),
    the others have (4 + 4 + 4); the gap is 131 px against 150 connected and
    193 between systems (0.8.53). score A p38 (two systems of two staves, one
    size only) stays cut."""
    from collections import Counter
    sizes = Counter(len(g) for g in groups)
    full = [n for n, c in sizes.items() if c >= 2 and n >= 3]
    proven = [g for g, zm in zip(gaps_all, zone_max) if zm >= 0.5]
    if not full or not proven:
        return groups
    n = max(full)
    wmax = 1.1 * max(proven)
    out: list[list[Staff]] = []
    k = 0
    pos = 0                                       # staff index of groups[k][0]
    while k < len(groups):
        g = groups[k]
        if k + 1 < len(groups) and len(g) < n and len(g) + len(groups[k + 1]) == n and \
                len(groups[k + 1]) < n and gaps_all[pos + len(g) - 1] <= wmax and \
                abs(g[0].x0 - groups[k + 1][0].x0) <= 4 * sp:
            out.append(g + groups[k + 1])
            pos += len(g) + len(groups[k + 1])
            k += 2
            continue
        out.append(g)
        pos += len(g)
        k += 1
    return out


def split_marks(marks: "tuple[int, ...] | list[int]") -> tuple[tuple[int, ...], tuple[int, ...]]:
    """split_marks -> (joins, cuts): the operator's corrections of the systems of one page as one
    signed tuple (the analysis and its cache key carry one list): +N = `system_joins` 'pP:N',
    -N = `system_cuts` 'pP:N'. Both lists come back as plain staff numbers."""
    return (tuple(sorted(m for m in marks if m > 0)), tuple(sorted(-m for m in marks if m < 0)))


def join_groups(groups: list[list[Staff]], cuts: "tuple[int, ...] | list[int]"
                ) -> list[list[Staff]]:
    """join_groups -> systems with the breaks after the given staves removed.

    cuts: staff numbers on the page, counted from the top from 1; "after
    staff 4" joins the system that ends with staff 4 to the one below it.
    This is the operator's correction of a wrong split (`system_joins` in the
    layout). A number that is no system end is ignored."""
    if not cuts:
        return groups
    out: list[list[Staff]] = []
    seen = 0
    for g in groups:
        if out and seen in cuts:
            out[-1] = out[-1] + g
        else:
            out.append(list(g))
        seen += len(g)
    return out


def cut_groups(groups: list[list[Staff]], cuts: "tuple[int, ...] | list[int]"
               ) -> list[list[Staff]]:
    """cut_groups -> systems with a break put after the given staves: the reverse of join_groups.

    cuts: staff numbers on the page, counted from the top from 1; "after staff 4" ends a system
    there when staff 4 is an inner staff of a system (the system is cut in two). This is the
    operator's correction of a wrong join (`system_cuts` in the layout). A number that is no
    inner staff (a system end already, or not on the page) is ignored."""
    cuts = set(cuts)
    if not cuts:
        return groups
    out: list[list[Staff]] = []
    seen = 0
    for g in groups:
        part: list[Staff] = []
        for k, st in enumerate(g):
            part.append(st)
            if seen + k + 1 in cuts and k + 1 < len(g):
                out.append(part)
                part = []
        out.append(part)
        seen += len(g)
    return out


# =============================================================================
# OCR and text layer
# =============================================================================
# path: the tesseract program (None: not found). runner: a function (gray, digits) -> str of a
# platform pack that reads the line instead of the program (hooks.ocr_runner; None on Linux);
# id: name and version of that OCR engine, for the stage-cache key. cli_main.apply_pack sets them.
_TESS = {"path": shutil.which("tesseract"), "runner": None, "id": None}


# (PNG, arguments of tesseract) -> its output, for the lines that ocr_ahead has read
_AHEAD: dict = {}


def _ocr_gray(img: np.ndarray) -> np.ndarray:
    """_ocr_gray -> the image that the OCR reads: ink 0, paper 255, 20 px of paper on each side"""
    return np.where(np.pad(img, 20, constant_values=False), 0, 255).astype(np.uint8)


def _ocr_job(gray: np.ndarray, digits: bool) -> tuple[bytes, tuple[str, ...]] | None:
    """_ocr_job -> (PNG, arguments of tesseract) of one line, None when the image gives no PNG"""
    ok, png = cv2.imencode(".png", gray)
    if not ok:
        return None
    langs = "eng" if digits else TUNE["ocr_languages"]       # digits: the same reading in every language
    return png.tobytes(), ("--psm", "7", *(("-l", langs) if langs != "eng" else ()),
                           *(("-c", "tessedit_char_whitelist=0123456789") if digits else ()))


def ocr_ahead(crops: list, digits: bool = False) -> None:
    """ocr_ahead <list of bool ink crops>: reads the lines with one tesseract process (a list file), so that ocr_line
    finds their texts. tesseract needs about 0.12 s to start and 0.02 s for a line.

    It only saves time: ocr_line looks for the same image and arguments, and starts one process for a line that is not
    there. So a caller may give lines that it does not read later. With a runner of a pack, without tesseract, and with
    fewer than two lines it does nothing. After any fault (no exit code 0, a timeout, a wrong number of texts) it keeps
    nothing. ocr_forget empties the store."""
    if _TESS.get("runner") is not None or _TESS["path"] is None:
        return
    jobs = [_ocr_job(_ocr_gray(img), digits) for img in crops if img.size and img.any()]
    jobs = [j for j in dict.fromkeys(jobs) if j is not None and j not in _AHEAD]
    if len(jobs) < 2:
        return
    try:
        with tempfile.TemporaryDirectory(prefix="partitor-ocr-") as d:
            names = [os.path.join(d, f"{i}.png") for i in range(len(jobs))]
            for name, (png, _) in zip(names, jobs):
                with open(name, "wb") as f:
                    f.write(png)
            with open(os.path.join(d, "lines.txt"), "w", encoding="utf-8", newline="\n") as f:
                f.write("\n".join(names) + "\n")
            r = subprocess.run([_TESS["path"], f.name, "stdout", *jobs[0][1]], capture_output=True,
                               timeout=30 + 5 * len(jobs))
    except (OSError, subprocess.TimeoutExpired):
        return
    # A form feed stands between two pages, or after each one. An image that tesseract cannot read ends the run with
    # exit code 1, so with code 0 no text is missing and the texts have the order of the list.
    texts = r.stdout.split(b"\f")
    if len(texts) == len(jobs) + 1 and not texts[-1].strip():
        texts.pop()
    if r.returncode == 0 and len(texts) == len(jobs):
        _AHEAD.update(zip(jobs, texts))


def ocr_forget() -> None:
    """ocr_forget: empties the store of ocr_ahead (at the start and the end of a page)"""
    _AHEAD.clear()


def ocr_line(img: np.ndarray, digits: bool = False) -> str:
    """ocr_line <bool ink crop> -> text (one line), '' when no OCR is there or it reads
    nothing. digits: read 0-9 only (bar numbers). With a runner of a pack (_TESS["runner"]),
    the runner reads the gray image; else tesseract reads it as PNG on stdin (--psm 7), or
    ocr_ahead has read it before."""
    runner = _TESS.get("runner")
    if (runner is None and _TESS["path"] is None) or img.size == 0 or not img.any():
        return ""
    gray = _ocr_gray(img)
    if runner is not None:
        langs = "eng" if digits else TUNE["ocr_languages"]   # digits: the same reading in every language
        got = runner(gray, bool(digits)) if langs == "eng" else runner(gray, bool(digits), langs)
        return re.sub(r"\s+", " ", str(got)).strip()
    job = _ocr_job(gray, digits)
    if job is None:
        return ""
    out = _AHEAD.get(job)
    if out is None:
        try:
            out = subprocess.run([_TESS["path"], "stdin", "stdout", *job[1]], input=job[0], capture_output=True, timeout=30).stdout
        except (OSError, subprocess.TimeoutExpired):
            return ""
    return re.sub(r"\s+", " ", out.decode("utf-8", "replace")).strip()


# Matched against fold_accents(text): write the words without accents.
# edizion/edicion: Italian and Spanish publisher; editeur/editrice: French and
# Italian "publisher"; the next four are "all rights reserved".
FOOTER_RE = re.compile(r"©|@|\(c\)|copyright|verlag|edition|edizion|edicion|editeur|editrice|"
                       r"publish|droits reserve|diritti riservat|derechos reservad|rechte vorbehalten|"
                       r"rights reserved|\bprinted in\b|"
                       r"\bby\b.*\b(1[89]|20)\d\d\b|\b(1[89]|20)\d\d\b.*\bby\b|^\*",
                       re.IGNORECASE)


# A publisher's plate or edition number alone: 1 to 4 short capitalised abbreviations, then 3 to 6
# digits ("E.M. Nr. 2093", "B. & H. 1234", "BA 4567"). The text reader gives a comma for a full stop.
PLATE_RE = re.compile(r"(?:[A-Z][A-Za-z]{0,2}[.,]?\s*(?:&\s*)?){1,4}\d{3,6}[a-z]?")


def is_footer_text(txt: str) -> bool:
    """is_footer_text -> True for page-foot text: copyright, publisher, a plate
    number, a page number (digits alone), a footnote ("*) ...")."""
    t = txt.strip()
    return bool(t) and (bool(FOOTER_RE.search(fold_accents(t))) or bool(re.fullmatch(r"\d{1,4}", t))
                        or bool(PLATE_RE.fullmatch(t)))


def is_cue_text(txt: str) -> bool:
    """is_cue_text -> True for a header that is not a movement title: a
    voice cue in brackets, with or without a bar number before it
    ("35 (Alto I)", "(Canto I)"), or a bar number alone."""
    t = txt.strip()
    # any bracket: OCR reads "35(Alto I)" as "Farce I)"; movement titles
    # do not hold brackets
    return bool(t) and (bool(re.search(r"[()\[\]{}]", t))
                        or bool(re.fullmatch(r"\d{1,4}", t)))


def doubled(crop: np.ndarray) -> np.ndarray:
    """doubled <bool ink crop> -> the crop at double size: small print, for the OCR"""
    return cv2.resize(crop.astype(np.uint8), None, fx=2, fy=2, interpolation=cv2.INTER_NEAREST) > 0


def read_text(page: pymupdf.Page, rect_px: tuple[int, int, int, int], dpi: int,
              crop: np.ndarray, vector_text: bool, scale_up: bool = False) -> str:
    """read_text -> text of a region: the PDF text layer when the page has
    one and it holds words there, else OCR of the ink crop."""
    if vector_text:
        t = text_in_rect(page, rect_px, dpi)
        if t.strip():
            return t
    return ocr_line(doubled(crop) if scale_up else crop)


def drawn_box(page: pymupdf.Page, box: tuple) -> tuple:
    """drawn_box -> a box of the text layer (points) as it stands on the drawn page: PyMuPDF gives text
    in the page before its /Rotate, and draws the page turned."""
    return tuple((pymupdf.Rect(box) * page.rotation_matrix).normalize()) if page.rotation else tuple(box)


def layer_words(page: pymupdf.Page, clip: "pymupdf.Rect | None" = None) -> list:
    """layer_words -> the words of the text layer (page.get_text("words")), their boxes and clip in
    points of the drawn page (drawn_box)."""
    if clip is not None and page.rotation:
        clip = (clip * page.derotation_matrix).normalize()
    words = page.get_text("words", clip=clip)
    return [(*drawn_box(page, w[:4]), *w[4:]) for w in words] if page.rotation else words


def text_in_rect(page: pymupdf.Page, rect_px: tuple[int, int, int, int],
                 dpi: int) -> str:
    """Text-layer words inside a pixel rectangle (vector pages)."""
    k = 72.0 / dpi
    x0, y0, x1, y1 = rect_px
    r = pymupdf.Rect(x0 * k, y0 * k, x1 * k, y1 * k)
    words = layer_words(page, r)
    return " ".join(w[4] for w in sorted(words, key=lambda w: (w[5], w[6], w[0])))


def looks_like_text(widths: list[int], height: float) -> bool:
    """A text line is several glyphs (3+ components), none much wider than
    the line is high (4x); a scan's page edge or a rule is one long
    stroke (score C p2: one component 1465 x 21 px read as a title)."""
    return len(widths) >= 3 and max(widths) <= 4 * height


def clean_title(text: str) -> str:
    """clean_title -> title text without OCR debris at the ends."""
    t = re.sub(r"\s+", " ", text).strip(" .,;:-_|'\"")
    return t if re.search(r"[A-Za-zÀ-ÿ]{3}", t) else ""


def clean_label(text: str) -> str:
    """clean_label -> label text without OCR debris: keeps words of 2+
    letters and roman/arabic numbers; '' when no word of 3+ letters. One
    letter repeated ("eee") is debris. A bare numeral in brackets stays as
    "[I]", "[II]", "[III]", "[IV]" or "[V]" (0.8.54)."""
    m = re.fullmatch(r"\s*[\[(]\s*([Il1|!]{1,3}|IV|V)\s*[\])]\s*", text)
    if m:                                             # "[I]" (read "[1]", "[11]"): a bare
        n = len(m.group(1))                           # numeral in brackets is a name (0.8.54)
        return "[" + ("I" * n if m.group(1) not in ("IV", "V") else m.group(1)) + "]"
    t = re.sub(r"\bII[\]\|l1!]", "III", text)        # OCR reads I as ] | l 1 !
    t = re.sub(r"\bI[\]\|l1!](?![a-z])", "II", t)
    toks = re.findall(r"[A-Za-zÀ-ÿ]+|\d+", t.replace("[", "").replace("]", ""))
    keep = [t for t in toks if (len(t) >= 2 or t.lower() in _NUMERALS)
            and not (len(t) >= 3 and len(set(t.lower())) == 1 and t.lower() not in _NUMERALS)]
    if not any(len(t) >= 3 and t.isalpha() for t in keep):
        return ""
    return " ".join(keep)
