# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Nathan Wilkes
"""Run inside Pyodide by node-kernels.mjs (test_browser_node.py): the browser pack's kernel hooks, with the real
kernels.wasm behind js.partitorKernels, against cv2 4.11 and the numpy code of vision on random arrays. Prints one
JSON object of counts: {"checked": {...}, "bad": {...}}."""
import json
import math

import cv2
import numpy as np

from partitor import accel, clef, hooks, vision
from partitor_browser import pack
from partitor.model import Staff

hooks.install(pack)
fast = {n: getattr(hooks, n)() for n in ("morph", "rotate", "warp_y", "clef_screen")}
assert all(f is not None for f in fast.values()), fast
rng = np.random.default_rng(1234)
checked = {"morph": 0, "rotate": 0, "warp_y": 0, "hwindow": 0, "clef_calls": 0}
bad = {k: 0 for k in checked}

for h, w in ((1, 1), (5, 9), (47, 61), (120, 200)):
    for src in (rng.integers(0, 2, (h, w), dtype=np.uint8), rng.integers(0, 256, (h, w), dtype=np.uint8)):
        for kh, kw in ((3, 3), (9, 9), (15, 17), (21, 5)):
            k = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (kw, kh))
            for mode in (cv2.MORPH_ERODE, cv2.MORPH_DILATE, cv2.MORPH_OPEN, cv2.MORPH_CLOSE):
                got = fast["morph"](src, mode, k)
                checked["morph"] += 1
                if got is None or not np.array_equal(got, cv2.morphologyEx(src, mode, k)):
                    bad["morph"] += 1

for h, w in ((3, 5), (60, 40), (300, 70)):
    grey = rng.integers(0, 256, (h, w), dtype=np.uint8)
    for deg in (0.06, -0.8, 3.0, -17.5):
        accel.ACCEL.update({k: None for k in accel.ACCEL})
        want = vision.rotate(grey, deg)
        accel.ACCEL["rotate"] = fast["rotate"]
        checked["rotate"] += 1
        if not np.array_equal(vision.rotate(grey, deg), want):
            bad["rotate"] += 1
    rows = np.arange(h, dtype=np.float32)[:, None]
    for mapy in (rows + rng.uniform(-9, 9, (1, w)).astype(np.float32),
                 rows + (rng.integers(-6, 6, (h, w)) + 0.5 / 1024).astype(np.float32)):
        mapy = np.ascontiguousarray(np.broadcast_to(mapy, (h, w)), np.float32)
        X = np.arange(w, dtype=np.int64)[None, :] << vision.SUB_BITS
        Y = np.rint(mapy.astype(np.float64) * (1 << vision.SUB_BITS)).astype(np.int64)
        want = vision._sample(grey, np.broadcast_to(X, Y.shape), Y)
        checked["warp_y"] += 1
        got = fast["warp_y"](grey, mapy)
        if got is None or not np.array_equal(got, want):
            bad["warp_y"] += 1

for h, w in ((4, 70), (30, 257)):
    a = rng.random((h, w)) > 0.5
    for length in (1, 2, 5, 16, 31, 100):
        for ink in (True, False):
            accel.ACCEL.update({k: None for k in accel.ACCEL})
            want = vision._hwindow(a, length, ink)
            accel.ACCEL["morph"] = fast["morph"]
            checked["hwindow"] += 1
            if not np.array_equal(vision._hwindow(a, length, ink), want):
                bad["hwindow"] += 1

# the clef search on synthetic staff starts: the shortlist equals the full search, in Pyodide's cv2
def staff_start(kind, line, sp):
    thick = max(2, int(round(sp / 7)))
    x0, top = 30, int(sp * 5)
    h, w = int(sp * 14), int(sp * 9) + x0
    owner = np.full((h, w), -1, np.int32)
    line_px = np.zeros((h, w), bool)
    st = Staff(0, 0, [top + sp * k for k in range(5)], x0, w - 4)
    for y in st.lines:
        owner[y:y + thick, x0:w - 4] = 0
        line_px[y:y + thick, x0:w - 4] = True
    tpl, base = clef._clef_template(kind, sp, 1.0)
    th, tw = tpl.shape
    cy = max(0, min(h - th, int(top + (5 - line) * sp) - base))
    cx = x0 + int(0.6 * sp)
    owner[cy:cy + th, cx:cx + tw][tpl] = 0
    return owner, line_px, st, sp, thick

for i, (kind, line) in enumerate((("G", 2), ("F", 4), ("C", 3), ("G", 2), ("C", 1), ("F", 4))):
    sp = (14, 18, 22, 27, 31, 36)[i]
    owner, line_px, st, sp, thick = staff_start(kind, line, sp)
    accel.ACCEL.update({k: None for k in accel.ACCEL})
    want = clef._clef_once(owner, line_px, st, 0, sp, thick)
    accel.ACCEL["clef_screen"] = fast["clef_screen"]
    got = clef._clef_once(owner, line_px, st, 0, sp, thick)
    checked["clef_calls"] += 1
    if got != want:
        bad["clef_calls"] += 1
print(json.dumps({"checked": checked, "bad": bad, "clef_screen": dict(accel.CLEF_SCREEN)}))
