# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Nathan Wilkes
"""Accelerators of the analysis (DESIGN.md §12.6, "Rust kernels on Linux" and "Kernels of the browser"): functions that a
platform pack may give for a few heavy pixel operations. Without a pack every entry is None and the code of the
analysis runs (cv2, numpy, and the numpy form of a kernel in npkernels).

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


CLEF_SCREEN_EPS = 1e-3     # an approximate score may miss the exact one by this much (A3)
CLEF_SCREEN: dict = {"calls": 0, "candidates": 0, "exact": 0, "fallbacks": 0, "max_error": 0.0}   # counters (diagnosis)


def _screen_scores(plan: list, args: tuple, screen):
    """_screen_scores -> the approximate score of each candidate of plan, a list of floats, from the platform's
    clef_screen function (hooks.clef_screen); without one, or when it gives none, from screen (the numpy form,
    npkernels.clef_screen, or None). None when neither gives scores."""
    fns = [fn for fn in (ACCEL["clef_screen"], screen) if fn is not None]
    if not fns or not plan:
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
    for fn in fns:
        got = fn(A, lines, colmask, m, taps, templates, cand)
        if got is not None and len(got) == len(plan):
            return [float(v) for v in got]
    return None


def _label(cand: tuple) -> str:
    """_label <candidate of the plan> -> its clef, 'G2'"""
    return f"{cand[0]}{cand[1]}"


def _rankable(v: float) -> bool:
    """_rankable <approximate score> -> False when it cannot be ranked: not finite, or below 1e-9 in absolute value"""
    return math.isfinite(v) and abs(v) >= 1e-9


def _shortlist(plan: list, approx: list) -> list[int]:
    """_shortlist -> indexes of the candidates that can give the best score of their label (kind and line), in plan
    order: every candidate whose approximate score is at least the label's approximate maximum minus
    CLEF_SCREEN_EPS, and every candidate whose approximate score cannot be ranked. The best candidate of each label is
    always in."""
    top: dict[str, float] = {}
    for p_, v in zip(plan, approx):
        lab_ = _label(p_)
        if math.isfinite(v) and v > top.get(lab_, -math.inf):
            top[lab_] = v
    return [i for i, (p_, v) in enumerate(zip(plan, approx))
            if not _rankable(v) or v >= top[_label(p_)] - CLEF_SCREEN_EPS]


class Untrusted(Exception):
    """An exact score differs from the approximate one by more than CLEF_SCREEN_EPS / 4: the approximate
    scores of this call are not to be used (LabelScores.all_exact)."""


class LabelScores:
    """The exact scores of one clef search, by label. best() gives the best score and its label, get(label, default)
    the best score of one label, as a loop over all candidates of the plan would (bit for bit).

    screen: the numpy form of the platform's clef_screen (npkernels.clef_screen), used when the platform gives none.
    Without approximate scores best() computes every candidate. With them, a score is computed when
    it is asked for, and only for the candidates that can win: in a label its shortlist, for best() the labels
    whose approximate maximum is within CLEF_SCREEN_EPS of the best one (or that hold a score that cannot be ranked).
    Each computed score checks its approximation; a miss raises Untrusted."""

    def __init__(self, plan: list, exact, screen_args: tuple, screen=None) -> None:
        self._plan, self._exact = plan, exact
        self._got: dict[int, float] = {}                 # plan index -> exact score
        self._approx = _screen_scores(plan, screen_args, screen)
        self._counted = self._approx is not None
        if self._counted:
            CLEF_SCREEN["calls"] += 1
            CLEF_SCREEN["candidates"] += len(plan)
            self._group(_shortlist(plan, self._approx))
        else:
            self._group(range(len(plan)))

    def _group(self, idx) -> None:
        self._of: dict[str, list[int]] = {}              # label -> the plan indexes that count, in plan order
        for i in idx:
            self._of.setdefault(_label(self._plan[i]), []).append(i)

    def all_exact(self) -> "LabelScores":
        """all_exact -> self, from now on without the approximate scores: the full search"""
        CLEF_SCREEN["fallbacks"] += 1
        self._approx = None
        self._group(range(len(self._plan)))
        return self

    def _score(self, i: int) -> float:
        if i not in self._got:
            v = self._got[i] = self._exact(self._plan[i])
            CLEF_SCREEN["exact"] += self._counted
            if self._approx is not None and math.isfinite(self._approx[i]):
                err = abs(v - self._approx[i])
                CLEF_SCREEN["max_error"] = max(CLEF_SCREEN["max_error"], err)
                if err > CLEF_SCREEN_EPS / 4:
                    raise Untrusted
        return self._got[i]

    def get(self, label: str, default: float) -> float:
        """get -> the best score of label; default when the plan has no candidate of it"""
        idx = self._of.get(label)
        return default if idx is None else max(-1.0, *(self._score(i) for i in idx))

    def best(self) -> tuple[float, str]:
        """best -> (score, label) of the best candidate, the first one in plan order; (-1.0, '?') without one"""
        idx = [i for of in self._of.values() for i in of]
        if self._approx is not None:
            top = {lab_: max(self._approx[i] if _rankable(self._approx[i]) else math.inf for i in of)
                   for lab_, of in self._of.items()}
            ranked = [v for v in top.values() if v < math.inf]
            floor = max(ranked, default=math.inf) - CLEF_SCREEN_EPS
            idx = [i for lab_, of in self._of.items() if top[lab_] >= floor for i in of]
        best, label = -1.0, "?"
        for i in sorted(idx):
            sc = self._score(i)
            if sc > best:
                best, label = sc, _label(self._plan[i])
        return best, label
