# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Nathan Wilkes
"""Run inside Pyodide by node-kernels.mjs (test_browser_node.py): the browser pack's kernel hooks, with the real
kernels.wasm behind js.partitorKernels, against cv2 4.11 and the numpy code of vision and npkernels on random arrays; the
clef search with the kernel and with the numpy form against the full search. Prints one
JSON object of counts: {"checked": {...}, "bad": {...}}."""
import json
import math

import cv2
import numpy as np

from partitor import accel, clef, hooks, npkernels, vision
from partitor_browser import pack
from partitor.model import Staff

hooks.install(pack)
fast = {n: getattr(hooks, n)() for n in ("morph", "rotate", "warp_y", "dewarp", "components", "binarize", "divide", "clef_screen")}
assert all(f is not None for f in fast.values()), fast
rng = np.random.default_rng(1234)
checked = {"morph": 0, "rect": 0, "rotate": 0, "warp_y": 0, "dewarp": 0, "components": 0, "binarize": 0, "divide": 0, "hwindow": 0, "clef_calls": 0, "clef_numpy": 0}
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

# 1.3.0: rectangles go through morph_ex to the kernel (clef.note_steps 1 x N close, clef._rest_bars 1 x N open,
# ownership.header_titles dilate): even and odd sizes, 1 x N, N x 1, a kernel larger than the image; a dilate is morph_ex
accel.ACCEL.update({k: None for k in accel.ACCEL})
accel.ACCEL["morph"] = fast["morph"]
for h, w in ((1, 1), (4, 7), (36, 90), (120, 61)):
    for src in (rng.integers(0, 2, (h, w), dtype=np.uint8), rng.integers(0, 256, (h, w), dtype=np.uint8)):
        for kh, kw in ((5, 1), (9, 1), (4, 1), (1, 6), (1, 7), (12, 52), (13, 51), (2, 2), (130, 3), (3, 130)):
            k = cv2.getStructuringElement(cv2.MORPH_RECT, (kw, kh))
            for mode in (cv2.MORPH_ERODE, cv2.MORPH_DILATE, cv2.MORPH_OPEN, cv2.MORPH_CLOSE):
                checked["rect"] += 1
                if accel.morph_ex(src, mode, k).tobytes() != cv2.morphologyEx(src, mode, k).tobytes():
                    bad["rect"] += 1
            checked["rect"] += 1
            if accel.morph_ex(src, cv2.MORPH_DILATE, k).tobytes() != cv2.dilate(src, k).tobytes():
                bad["rect"] += 1
accel.ACCEL["morph"] = None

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

# 1.3.0: dewarp against the np.interp loop of vision.dewarp in this numpy (bit-equal): rows outside the tracks, a
# track on a whole row, 1 and 2 tracks, large and tiny slopes, ties of the 1/1024 rounding
def interp_loop(grey, ya, da):
    h, w = grey.shape
    rows = np.arange(h, dtype=np.float32)
    mapy = np.empty((h, w), np.float32)
    for x in range(w):
        mapy[:, x] = rows + np.interp(rows, ya, da[:, x])
    X = np.arange(w, dtype=np.int64)[None, :] << vision.SUB_BITS
    Y = np.rint(mapy.astype(np.float64) * (1 << vision.SUB_BITS)).astype(np.int64)
    return vision._sample(grey, np.broadcast_to(X, Y.shape), Y)


for h, w in ((1, 1), (7, 1), (1, 9), (60, 33), (130, 17)):
    grey = rng.integers(0, 256, (h, w), dtype=np.uint8)
    for k in (1, 2, 3, 6):
        for kind in range(6):
            ya = np.sort(rng.uniform(-10, h + 10, k))
            ya = np.round(ya) if kind == 1 else (np.arange(k, dtype=np.float64) * 3.0 + 2.0 if kind == 2 else ya)
            ya = np.unique(ya)
            da = {0: rng.uniform(-9, 9, (len(ya), w)), 1: rng.uniform(-30, 30, (len(ya), w)),
                  2: rng.uniform(-1e-9, 1e-9, (len(ya), w)), 3: np.zeros((len(ya), w)),
                  4: rng.integers(-5, 6, (len(ya), w)) / 1024.0 + 0.5 / 1024, 5: rng.uniform(-200, 200, (len(ya), w))}[kind]
            got = fast["dewarp"](grey, ya, da)
            checked["dewarp"] += 1
            if got is None or got.tobytes() != interp_loop(grey, ya, da).tobytes():
                bad["dewarp"] += 1

# 1.3.0: components against cv2 4.11: labels (order), stats, centroids (bytes), 8 and 4, random masks and edge shapes
def same_cc(got, want):
    return got is not None and got[0] == want[0] and all(
        g.dtype == x.dtype and g.shape == x.shape and g.tobytes() == x.tobytes() for g, x in zip(got[1:], want[1:]))


shapes = [np.ones((9, 13), np.uint8), np.zeros((9, 13), np.uint8), np.ones((1, 1), np.uint8),
          np.eye(17, dtype=np.uint8) | np.fliplr(np.eye(17, dtype=np.uint8)),
          np.tile(np.array([[1, 0], [0, 1]], np.uint8), (12, 15))]
for i in range(5000):
    h, w = int(rng.integers(1, 64)), int(rng.integers(1, 64))
    shapes.append((rng.random((h, w)) < rng.random()).astype(np.uint8) * np.uint8(rng.choice([1, 255])))
for src in shapes:
    for conn in (8, 4):
        checked["components"] += 1
        if not same_cc(fast["components"](src, conn), cv2.connectedComponentsWithStats(src, connectivity=conn)):
            bad["components"] += 1

# binarize and divide against the cv2.boxFilter and numpy code of vision in Pyodide; below 41 rows or columns the
# pack gives None and the engine runs that code
def ink_pages(h, w):
    page = np.clip(rng.normal(246, 6, (h, w)), 0, 255)
    page[::9] = 30
    page[:, w // 2:w // 2 + 3] = 205
    return (np.zeros((h, w), np.uint8), np.full((h, w), 255, np.uint8), rng.integers(0, 256, (h, w), dtype=np.uint8),
            rng.integers(222, 238, (h, w), dtype=np.uint8), page.astype(np.uint8))


for h, w in ((40, 60), (41, 41), (57, 90), (300, 211)):
    for img in ink_pages(h, w):
        for name, fn in (("binarize", vision.binarize), ("divide", vision.flatten)):
            accel.ACCEL.update({k: None for k in accel.ACCEL})
            want = fn(img)
            accel.ACCEL[name] = fast[name]
            got = fn(img)
            checked[name] += 1
            if (got.dtype, got.shape, got.tobytes()) != (want.dtype, want.shape, want.tobytes()):
                bad[name] += 1
    checked["binarize"] += 1
    if (fast["binarize"](img, 128, 230) is None) != (min(h, w) < 41):
        bad["binarize"] += 1
bg, grey = (np.ascontiguousarray(v, np.uint8) for v in np.mgrid[0:256, 0:256])
want = np.clip(grey.astype(np.float32) / np.maximum(bg.astype(np.float32), 1.0) * 255.0, 0, 255).astype(np.uint8)
checked["divide"] += 1
if fast["divide"](grey, bg).tobytes() != want.tobytes():
    bad["divide"] += 1
accel.ACCEL.update({k: None for k in accel.ACCEL})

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
    form, npkernels.clef_screen = npkernels.clef_screen, lambda *a: None
    want = clef._clef_once(owner, line_px, st, 0, sp, thick)       # no approximate scores: every candidate
    npkernels.clef_screen = form
    if accel.CLEF_SCREEN["calls"] != 2 * i:
        bad["clef_numpy"] += 1
    checked["clef_numpy"] += 1
    if clef._clef_once(owner, line_px, st, 0, sp, thick) != want or accel.CLEF_SCREEN["calls"] != 2 * i + 1:
        bad["clef_numpy"] += 1
    accel.ACCEL["clef_screen"] = fast["clef_screen"]
    got = clef._clef_once(owner, line_px, st, 0, sp, thick)
    checked["clef_calls"] += 1
    if got != want:
        bad["clef_calls"] += 1
print(json.dumps({"checked": checked, "bad": bad, "clef_screen": dict(accel.CLEF_SCREEN)}))
