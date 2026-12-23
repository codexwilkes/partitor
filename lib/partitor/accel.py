# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Nathan Wilkes
"""Accelerators of the analysis (DESIGN.md §12.6, "Kernels of the browser"): functions that a platform
pack may give for a few heavy pixel operations. On Linux every entry is None and the code of the
analysis runs as it always did (cv2, numpy).

The modules of the stage-cache hash may not import `hooks`, so `cli_main.apply_pack` copies the
functions of the hooks `morph`, `rotate`, `warp_y`, `dewarp`, `components`, `binarize`, `divide` and `clef_screen`
into ACCEL, as it does for vision._TESS. A function returns the array (or scores) or None for an input it does not take (the
caller then uses the code below). A function that gives an answer gives the same bytes as the code it
replaces (all but clef_screen); the scores of clef_screen are approximate and only choose
which candidates cv2 computes exactly (clef._clef_once).

This module imports no image package at the top: a light command does not load them."""
from __future__ import annotations

import math

ACCEL: dict = {"morph": None, "rotate": None, "warp_y": None, "dewarp": None, "components": None,
               "binarize": None, "divide": None, "clef_screen": None}


def morph_ex(src, mode: int, kernel):
    """morph_ex <uint8 image> <cv2.MORPH_ERODE|DILATE|OPEN|CLOSE> <structuring element> -> the image after
    cv2.morphologyEx(src, mode, kernel) (anchor at the centre of the kernel, OpenCV's default border). With a
    pack's morph function that takes the input: the same bytes from that function. A full rectangle goes here too
    since 1.3.0: the web kernel was 2 to 10 times as fast as cv2 4.11 in Pyodide on the rectangles of clef.note_steps
    (9 x 1 close, 336 x 1938 image), clef._rest_bars (5 x 1 open) and ownership.header_titles (12 x 52 dilate, a
    whole page), and on Linux it is the same cv2 call."""
    fn = ACCEL["morph"]
    if fn is not None:
        out = fn(src, int(mode), kernel)
        if out is not None:
            return out
    import cv2
    return cv2.morphologyEx(src, mode, kernel)


def components(src, connectivity: int = 8):
    """components <uint8 image> [8|4] -> (n, labels, stats, centroids) of cv2.connectedComponentsWithStats(src,
    connectivity=connectivity). With a pack's components function that takes the input (hooks.components, 1.3.0): the
    same bytes from that function, else cv2."""
    fn = ACCEL["components"]
    if fn is not None:
        out = fn(src, int(connectivity))
        if out is not None:
            return out
    import cv2
    return cv2.connectedComponentsWithStats(src, connectivity=connectivity)


def label_mask(lab, ids):
    """label_mask <label image> <component ids> -> bool array of the shape of lab: True where lab holds one of ids.
    The same array as np.isin(lab, ids) for a label image (non-negative integers, as
    cv2.connectedComponentsWithStats gives them): one look-up in a table of the labels, not a sort or a range test.
    ids may be a list, a set or an array, empty or with repeats; a negative id matches nothing (as in np.isin, whose
    label image holds none)."""
    import numpy as np
    if isinstance(ids, (set, frozenset)):
        ids = sorted(ids)
    ids = np.asarray(ids, dtype=np.intp).ravel()
    ids = ids[ids >= 0]
    if lab.size == 0 or ids.size == 0:
        return np.zeros(lab.shape, bool)
    lut = np.zeros(max(int(lab.max()), int(ids.max())) + 1, bool)
    lut[ids] = True
    return lut[lab]


CLEF_SCREEN_EPS = 1e-3     # a platform's approximate score may miss the exact one by this much (A3)
CLEF_SCREEN: dict = {"calls": 0, "candidates": 0, "exact": 0, "fallbacks": 0, "max_error": 0.0}   # counters (diagnosis)


def _screen_scores(plan: list, args: tuple):
    """_screen_scores -> the approximate score of each candidate of plan from the platform's clef_screen
    function (hooks.clef_screen), a list of floats, or None without the function or when it gives none."""
    fn = ACCEL["clef_screen"]
    if fn is None or not plan:
        return None
    import numpy as np
    import cv2
    A, lines, colmask, m, sig = args
    ks = int(round(sig * 8 + 1)) | 1               # the taps of cv2.GaussianBlur(src, (0, 0), sig) on float32
    taps = cv2.getGaussianKernel(ks, sig, cv2.CV_32F).ravel().astype(np.float32)
    index: dict = {}
    templates: list = []
    cand: list = []
    for kind, line, scale, tx, ty, _, _, tpl in plan:
        key = (kind, line, scale)
        if key not in index:
            index[key] = len(templates)
            templates.append((ty, tpl))
        cand.append((index[key], tx))
    got = fn(A, lines, colmask, m, taps, templates, cand)
    if got is None or len(got) != len(plan):
        return None
    return [float(v) for v in got]


def _shortlist(plan: list, approx: list) -> list[int]:
    """_shortlist -> indexes of the candidates whose exact score is needed, in plan order: per label (kind and
    line), every candidate whose approximate score is at least the label's approximate maximum minus
    CLEF_SCREEN_EPS, and every candidate whose approximate score is not finite or below 1e-9 in absolute value
    (a zero or undefined score cannot be ranked). The best candidate of each label is always in."""
    top: dict[str, float] = {}
    for p_, v in zip(plan, approx):
        lab_ = f"{p_[0]}{p_[1]}"
        if math.isfinite(v) and v > top.get(lab_, -math.inf):
            top[lab_] = v
    return [i for i, (p_, v) in enumerate(zip(plan, approx))
            if not math.isfinite(v) or abs(v) < 1e-9 or v >= top[f"{p_[0]}{p_[1]}"] - CLEF_SCREEN_EPS]


def _scored(plan: list, exact, screen_args: tuple):
    """_scored -> [(plan index, exact score)] in plan order of the candidates that the choice reads. Without
    a platform function all candidates (the full search). With one, the shortlist; and when the exact score
    of a shortlisted candidate differs from the approximate one by more than CLEF_SCREEN_EPS / 4 (the function
    is not to be trusted for this call), all candidates."""
    approx = _screen_scores(plan, screen_args)
    if approx is None:
        return [(i, exact(p_)) for i, p_ in enumerate(plan)]
    sel = _shortlist(plan, approx)
    CLEF_SCREEN["calls"] += 1
    CLEF_SCREEN["candidates"] += len(plan)
    got = {}
    trusted = True
    for i in sel:
        got[i] = exact(plan[i])
        err = abs(got[i] - approx[i]) if math.isfinite(approx[i]) else 0.0
        CLEF_SCREEN["max_error"] = max(CLEF_SCREEN["max_error"], err)
        if err > CLEF_SCREEN_EPS / 4:
            trusted = False
            break
    if not trusted:
        CLEF_SCREEN["fallbacks"] += 1
        got = {i: got[i] if i in got else exact(p_) for i, p_ in enumerate(plan)}
        sel = list(range(len(plan)))
    CLEF_SCREEN["exact"] += len(got)
    return [(i, got[i]) for i in sel]
