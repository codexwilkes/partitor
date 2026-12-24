# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Nathan Wilkes
"""Tests of the kernels (kernels/, DESIGN.md §12.6 "Kernels of the browser") and of the engine call sites that use them.

The Rust crate is built for this computer (tests/kernels_lib.py, needs cargo: no skip) and called through the same
functions that apply_pack puts into accel.ACCEL. Every exact kernel is compared with the code of the core (cv2, vision
and npkernels) on random and edge arrays; the clef screening, in both forms (Rust and npkernels), is compared with the
full search of clef._clef_once on synthetic staff starts (real Bravura templates), bit for bit."""
from __future__ import annotations

import math
import unittest
from unittest import mock

import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import cv2  # noqa: E402
import numpy as np  # noqa: E402
from support import LIB  # noqa: E402

import kernels_lib  # noqa: E402

if LIB not in sys.path:
    sys.path.insert(0, LIB)
from partitor import accel, clef, npkernels, vision  # noqa: E402
from partitor.model import Staff  # noqa: E402

CV = {0: cv2.MORPH_ERODE, 1: cv2.MORPH_DILATE, 2: cv2.MORPH_OPEN, 3: cv2.MORPH_CLOSE}


def lib():
    return kernels_lib.load()


class ForceAccel:
    """with ForceAccel(**fns): accel.ACCEL has these functions; the others are None."""

    def __init__(self, **fns):
        self.fns = fns

    def __enter__(self):
        self.saved = dict(accel.ACCEL)
        accel.ACCEL.update({k: None for k in accel.ACCEL})
        accel.ACCEL.update(self.fns)

    def __exit__(self, *a):
        accel.ACCEL.update(self.saved)


class TestMorph(unittest.TestCase):
    def test_equals_cv2_on_the_grid(self):
        rng = np.random.default_rng(1)
        n = bad = 0
        for h, w in ((1, 1), (1, 9), (9, 1), (7, 13), (23, 31), (40, 29)):
            for kind in ("zeros", "ones", "bits", "bytes"):
                src = {"zeros": np.zeros((h, w), np.uint8), "ones": np.ones((h, w), np.uint8),
                       "bits": rng.integers(0, 2, (h, w), dtype=np.uint8),
                       "bytes": rng.integers(0, 256, (h, w), dtype=np.uint8)}[kind]
                for shape in (cv2.MORPH_ELLIPSE, cv2.MORPH_RECT):
                    for kh, kw in ((1, 1), (2, 2), (3, 3), (4, 9), (9, 9), (15, 17), (21, 21), (30, 5), (5, 30)):
                        k = cv2.getStructuringElement(shape, (kw, kh))
                        for mode in range(4):
                            want = cv2.morphologyEx(src, CV[mode], k)
                            got = lib().morph(src, mode, kernels_lib.runs_of(k))
                            n += 1
                            if not np.array_equal(got, want):
                                bad += 1
                                self.fail(f"{h}x{w} {kind} shape {shape} kernel {kh}x{kw} mode {mode}")
        self.assertGreater(n, 1500)
        self.assertEqual(bad, 0)

    def test_morph_ex_uses_the_function_and_falls_back(self):
        src = (np.random.default_rng(2).random((30, 40)) > 0.6).astype(np.uint8)
        k = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (9, 9))
        want = cv2.morphologyEx(src, cv2.MORPH_CLOSE, k)
        calls = []

        def fast(s, mode, kernel):
            calls.append(mode)
            return lib().morph(s, mode, kernels_lib.runs_of(kernel))
        with ForceAccel(morph=fast):
            self.assertTrue(np.array_equal(accel.morph_ex(src, cv2.MORPH_CLOSE, k), want))
        self.assertEqual(calls, [cv2.MORPH_CLOSE])
        with ForceAccel(morph=lambda s, m, kk: None):                     # a function that takes no input
            self.assertTrue(np.array_equal(accel.morph_ex(src, cv2.MORPH_CLOSE, k), want))
        self.assertTrue(np.array_equal(accel.morph_ex(src, cv2.MORPH_CLOSE, k), want))     # Linux: no function

    def test_hwindow_equals_the_numpy_code(self):
        rng = np.random.default_rng(3)
        for h, w in ((1, 1), (3, 50), (17, 64), (5, 300)):
            a = rng.random((h, w)) > 0.5
            for length in (1, 2, 3, 4, 7, 8, 15, 16, 31, 40, 400):
                for ink in (True, False):
                    with ForceAccel():
                        want = vision._hwindow(a, length, ink)
                    with ForceAccel(**kernels_lib.adapter(lib())):
                        got = vision._hwindow(a, length, ink)
                    self.assertEqual(got.dtype, want.dtype)
                    self.assertTrue(np.array_equal(got, want), (h, w, length, ink))
                    self.assertEqual(got.tobytes(), np.asarray(want, bool).tobytes())   # the bool view holds 0 and 1

    def test_morph_of_0_and_1_gives_0_and_1(self):
        # the rule that lets vision._hwindow read the answer as bool without a copy (hooks.morph)
        rng = np.random.default_rng(8)
        k = lib()
        for h, w in ((1, 1), (1, 33), (33, 1), (9, 40), (40, 9)):
            src = (rng.random((h, w)) > 0.5).astype(np.uint8)
            for kh, kw in ((1, 1), (1, 2), (1, 7), (1, 64), (3, 3), (5, 9), (9, 5)):
                for shape in (cv2.MORPH_RECT, cv2.MORPH_ELLIPSE, cv2.MORPH_CROSS):
                    runs = kernels_lib.runs_of(cv2.getStructuringElement(shape, (kw, kh)))
                    for mode in range(4):
                        out = k.morph(src, mode, runs)
                        self.assertLessEqual(int(out.max()), 1, (h, w, kh, kw, shape, mode))

    def test_dilate_equals_morph_ex_dilate(self):
        # 1.3.0: ownership.header_titles calls morph_ex(DILATE) where it called cv2.dilate (default anchor, 1 iteration,
        # default border): the same bytes on Linux (no function) and through the kernel
        rng = np.random.default_rng(9)
        for h, w in ((1, 1), (3, 70), (40, 9), (61, 87)):
            for src in ((rng.random((h, w)) > 0.7).astype(np.uint8), rng.integers(0, 256, (h, w), dtype=np.uint8)):
                for kh, kw in ((1, 1), (3, 3), (12, 52), (13, 51), (2, 64), (80, 1)):
                    k = cv2.getStructuringElement(cv2.MORPH_RECT, (kw, kh))
                    want = cv2.dilate(src, k)
                    with ForceAccel():
                        self.assertEqual(accel.morph_ex(src, cv2.MORPH_DILATE, k).tobytes(), want.tobytes())
                    with ForceAccel(**kernels_lib.adapter(lib())):
                        self.assertEqual(accel.morph_ex(src, cv2.MORPH_DILATE, k).tobytes(), want.tobytes())

    def test_the_rectangle_sites_use_morph_ex(self):
        # 1.3.0: the rectangles of clef.note_steps, clef._rest_bars and ownership.header_titles go to the platform kernel
        import inspect
        from partitor import clef, ownership
        for fn, n in ((clef.note_steps, 3), (clef._rest_bars, 1), (ownership.header_titles, 1)):
            src = inspect.getsource(fn)
            self.assertNotIn("cv2.morphologyEx", src, fn.__name__)
            self.assertNotIn("cv2.dilate", src, fn.__name__)
            self.assertEqual(src.count("morph_ex("), n, fn.__name__)

    def test_hopen_hclose_and_line_mask_equal_the_numpy_code(self):
        rng = np.random.default_rng(4)
        ink = rng.random((60, 400)) > 0.45
        ink[20:23, :] = True
        for fn, arg in ((vision.hopen, 25), (vision.hclose, 9), (vision.line_mask, None)):
            def call():
                return fn(ink, 21.0, 40.0) if arg is None else fn(ink, arg)
            with ForceAccel():
                want = call()
            with ForceAccel(**kernels_lib.adapter(lib())):
                got = call()
            self.assertTrue(np.array_equal(got, want), fn.__name__)


class TestResample(unittest.TestCase):
    def test_rotate_equals_the_numpy_code(self):
        rng = np.random.default_rng(5)
        for h, w in ((1, 1), (2, 9), (9, 2), (31, 47), (260, 130)):          # 260 rows: more than one strip
            grey = rng.integers(0, 256, (h, w), dtype=np.uint8)
            for deg in (0.04, 0.05, 0.3, -0.3, 1.7, -4.2, 12.0, 45.0, -89.0, 179.5):
                with ForceAccel():
                    want = vision.rotate(grey, deg)
                with ForceAccel(**kernels_lib.adapter(lib())):
                    got = vision.rotate(grey, deg)
                self.assertTrue(np.array_equal(got, want), (h, w, deg))

    def test_warp_y_equals_the_numpy_resampling(self):
        rng = np.random.default_rng(6)
        for h, w in ((1, 1), (3, 5), (50, 40), (300, 20)):
            grey = rng.integers(0, 256, (h, w), dtype=np.uint8)
            rows = np.arange(h, dtype=np.float32)[:, None]
            maps = [rows + rng.uniform(-20, 20, (1, w)).astype(np.float32),
                    rows + (rng.integers(-8, 8, (h, w)) + 0.5 / 1024).astype(np.float32),   # ties of the rounding
                    rows + np.float32(0.5 / 1024) * rng.integers(-4000, 4000, (h, w)).astype(np.float32),
                    rows + np.float32(-5 * h) + np.zeros((1, w), np.float32),              # far outside
                    np.broadcast_to(rows, (h, w))]
            for mapy in maps:
                mapy = np.ascontiguousarray(np.broadcast_to(mapy, (h, w)), np.float32)
                X = np.arange(w, dtype=np.int64)[None, :] << vision.SUB_BITS
                Y = np.rint(mapy.astype(np.float64) * (1 << vision.SUB_BITS)).astype(np.int64)
                want = vision._sample(grey, np.broadcast_to(X, Y.shape), Y)
                self.assertTrue(np.array_equal(lib().warp_y(grey, mapy), want), (h, w))

    def test_dewarp_equals_the_numpy_code(self):
        rng = np.random.default_rng(7)
        h, w = 400, 300
        grey = rng.integers(0, 256, (h, w), dtype=np.uint8)
        xs = np.arange(w)
        tracks = []
        for y0 in (60, 160, 260):
            tracks.append([(int(x), float(y0 + 9 * math.sin(x / 40.0)), 0, 0, 0) for x in xs[::20]])
        with mock.patch.object(vision, "track_fit", side_effect=lambda t, w_: np.array([c[1] for c in t][:1] * w_) + 6.0 * np.sin(np.arange(w_) / 35.0)):
            with ForceAccel():
                want, dmax = vision.dewarp(grey, tracks, w, h)
            with ForceAccel(**kernels_lib.adapter(lib())):
                got, dmax2 = vision.dewarp(grey, tracks, w, h)
        self.assertGreater(dmax, vision.DEWARP_MIN_PX)
        self.assertEqual(dmax, dmax2)
        self.assertTrue(np.array_equal(got, want))

    def test_dewarp_kernel_equals_the_interp_loop_on_edge_input(self):
        # 1.3.0 (hooks.dewarp): the column loop of vision.dewarp (np.interp, float32 map) and the sampler, bit-equal:
        # rows outside the tracks, a track on a whole row, 1 and 2 tracks, large and tiny slopes
        def ref(grey, ya, da):
            h, w = grey.shape
            rows = np.arange(h, dtype=np.float32)
            mapy = np.empty((h, w), np.float32)
            for x in range(w):
                mapy[:, x] = rows + np.interp(rows, ya, da[:, x])
            X = np.arange(w, dtype=np.int64)[None, :] << vision.SUB_BITS
            Y = np.rint(mapy.astype(np.float64) * (1 << vision.SUB_BITS)).astype(np.int64)
            return vision._sample(grey, np.broadcast_to(X, Y.shape), Y)
        rng = np.random.default_rng(17)
        n_cases = 0
        for h, w in ((1, 1), (7, 1), (1, 9), (60, 33), (130, 17)):
            grey = rng.integers(0, 256, (h, w), dtype=np.uint8)
            for k in (1, 2, 3, 6):
                for kind in range(6):
                    ya = np.sort(rng.uniform(-10, h + 10, k))
                    if kind == 1:
                        ya = np.round(ya)                                  # a track on a whole row
                    if kind == 2:
                        ya = np.arange(k, dtype=np.float64) * 3.0 + 2.0     # close tracks, whole rows
                    ya = np.unique(ya)
                    da = {0: rng.uniform(-9, 9, (len(ya), w)), 1: rng.uniform(-30, 30, (len(ya), w)),
                          2: rng.uniform(-1e-9, 1e-9, (len(ya), w)), 3: np.zeros((len(ya), w)),
                          4: rng.integers(-5, 6, (len(ya), w)) / 1024.0 + 0.5 / 1024,
                          5: rng.uniform(-200, 200, (len(ya), w))}[kind]
                    want = ref(grey, ya, da)
                    got = lib().dewarp(grey, ya, da)
                    self.assertEqual(got.tobytes(), want.tobytes(), (h, w, k, kind))
                    n_cases += 1
        self.assertGreater(n_cases, 100)

    def test_a_function_that_gives_none_leaves_the_numpy_code(self):
        grey = np.random.default_rng(8).integers(0, 256, (20, 20), dtype=np.uint8)
        with ForceAccel():
            want = vision.rotate(grey, 1.0)
        with ForceAccel(rotate=lambda g, a, b: None):
            self.assertTrue(np.array_equal(vision.rotate(grey, 1.0), want))


class TestComponents(unittest.TestCase):
    """1.3.0 (hooks.components): the kernel gives the bytes of cv2.connectedComponentsWithStats: labels in the order of
    the first 2 x 2 block (8) or the first pixel (4), stats, centroids (sum / area), the empty background row."""

    def same(self, got, want, msg):
        self.assertEqual(got[0], want[0], msg)
        for g, w in zip(got[1:], want[1:]):
            self.assertEqual((g.dtype, g.shape), (w.dtype, w.shape), msg)
            self.assertEqual(g.tobytes(), w.tobytes(), msg)

    def test_equals_cv2_on_random_masks(self):
        rng = np.random.default_rng(11)
        n = 0
        for _ in range(1500):
            h, w = int(rng.integers(1, 70)), int(rng.integers(1, 70))
            src = (rng.random((h, w)) < rng.random()).astype(np.uint8) * np.uint8(rng.choice([1, 255]))
            for conn in (8, 4):
                self.same(lib().components(src, conn), cv2.connectedComponentsWithStats(src, connectivity=conn), (h, w, conn))
                n += 1
        self.assertEqual(n, 3000)

    def test_equals_cv2_on_shapes_that_merge_late(self):
        # a U, a spiral, diagonal chains (8 joins them, 4 does not), all ink, no ink, one pixel
        u = np.zeros((20, 30), np.uint8)
        u[2:18, 3] = u[2:18, 26] = u[17, 3:27] = 1
        spiral = np.zeros((25, 25), np.uint8)
        for k in range(0, 12, 2):
            spiral[k, k:25 - k] = spiral[k:25 - k, 24 - k] = spiral[24 - k, k + 2:25 - k] = spiral[k + 2:25 - k, k] = 1
        diag = np.eye(17, dtype=np.uint8) | np.fliplr(np.eye(17, dtype=np.uint8))
        for src in (u, spiral, diag, np.ones((9, 13), np.uint8), np.zeros((9, 13), np.uint8), np.ones((1, 1), np.uint8),
                    np.tile(np.array([[1, 0], [0, 1]], np.uint8), (12, 15))):
            for conn in (8, 4):
                self.same(lib().components(src, conn), cv2.connectedComponentsWithStats(src, connectivity=conn),
                          (src.shape, conn))

    def test_components_uses_the_function_and_falls_back(self):
        src = (np.random.default_rng(12).random((30, 40)) > 0.6).astype(np.uint8)
        want = cv2.connectedComponentsWithStats(src, connectivity=8)
        with ForceAccel(**kernels_lib.adapter(lib())):
            self.same(accel.components(src, 8), want, "kernel")
        with ForceAccel(components=lambda s, c: None):
            self.same(accel.components(src, 8), want, "declined")
        with ForceAccel():
            self.same(accel.components(src, 8), want, "Linux")

    def test_the_heavy_sites_use_accel_components(self):
        import inspect
        from partitor import clef, ownership
        for fn, n in ((clef.note_steps, 1), (clef._rest_bars, 1), (ownership.header_titles, 1), (ownership.analyse_page, 2)):
            src = inspect.getsource(fn)
            self.assertNotIn("connectedComponentsWithStats", src, fn.__name__)
            self.assertEqual(src.count(" components("), n, fn.__name__)


def staff_start(rng, kind: str, line: int, sp: int):
    """One synthetic staff start: five lines, a barline, the Bravura glyph of a clef at random shifts, and random specks."""
    thick = max(2, int(round(sp / 7)))
    x0 = 30
    top = int(sp * 5)
    h, w = int(sp * 14), int(sp * 9) + x0
    owner = np.full((h, w), -1, np.int32)
    line_px = np.zeros((h, w), bool)
    st = Staff(0, 0, [top + sp * k for k in range(5)], x0, w - 4)
    for y in st.lines:
        owner[y:y + thick, x0:w - 4] = 0
        line_px[y:y + thick, x0:w - 4] = True
    tpl, base = clef._clef_template(kind, sp, float(rng.choice([0.9, 1.0, 1.1])))
    th, tw = tpl.shape
    cx = x0 + int(rng.integers(int(0.3 * sp), int(1.2 * sp)))
    cy = int(top + (5 - line) * sp) - base + int(rng.integers(-int(0.3 * sp), int(0.3 * sp) + 1))
    cy = max(0, min(h - th, cy))
    owner[cy:cy + th, cx:cx + tw][tpl] = 0
    for _ in range(int(rng.integers(0, 40))):                              # specks and a stray stroke
        y, x = int(rng.integers(0, h - 3)), int(rng.integers(x0, w - 4))
        owner[y:y + int(rng.integers(1, 4)), x:x + int(rng.integers(1, 4))] = 0
    return owner, line_px, st, sp, thick


def choose(plan, pairs):
    """the choice of clef._clef_once on (plan index, score) pairs: per label, best, label"""
    best, label, per = -1.0, "?", {}
    for i, sc in pairs:
        lab = f"{plan[i][0]}{plan[i][1]}"
        per[lab] = max(per.get(lab, -1.0), sc)
        if sc > best:
            best, label = sc, lab
    return per, best, label


def grey_pages(rng):
    """small images as vision.flatten and vision.binarize meet them, and edge values"""
    for h, w in ((41, 41), (41, 90), (64, 47), (90, 60)):
        yield np.zeros((h, w), np.uint8)
        yield np.full((h, w), 255, np.uint8)
        yield rng.integers(0, 256, (h, w), dtype=np.uint8)
        yield rng.integers(222, 238, (h, w), dtype=np.uint8)            # around the paper guard
        page = np.clip(rng.normal(246, 6, (h, w)), 0, 255)              # paper with dark lines and light print
        page[::9] = 30
        page[:, w // 2:w // 2 + 3] = 205
        yield page.astype(np.uint8)
        yield np.tile(np.linspace(0, 255, w).astype(np.uint8), (h, 1))


class TestInk(unittest.TestCase):
    """hooks.binarize and hooks.divide: the ink mask and the flattened grey (vision.binarize, vision.flatten)."""

    def test_binarize_equals_the_code_of_linux(self):
        rng = np.random.default_rng(5)
        n = 0
        for norm in grey_pages(rng):
            with ForceAccel():
                want = vision.binarize(norm)
            with ForceAccel(binarize=lib().binarize):
                got = vision.binarize(norm)
            self.assertEqual((got.dtype, got.shape), (want.dtype, want.shape))
            self.assertEqual(got.tobytes(), want.tobytes())
            n += 1
        self.assertEqual(n, 24)

    def test_binarize_equals_sauvola_at_any_otsu_and_guard(self):
        rng = np.random.default_rng(6)
        for norm in grey_pages(rng):
            loc = vision.sauvola(norm)
            for otsu, guard in ((0, 230), (0, 256), (1, 1), (231, 230), (255, 0)):
                want = (norm < otsu) | (loc & (norm < guard))
                self.assertEqual(lib().binarize(norm, otsu, guard).tobytes(), want.tobytes(), (norm.shape, otsu, guard))

    def test_divide_equals_the_numpy_code_for_every_pair(self):
        bg, grey = (a.astype(np.uint8) for a in np.mgrid[0:256, 0:256])
        want = np.clip(grey.astype(np.float32) / np.maximum(bg.astype(np.float32), 1.0) * 255.0, 0, 255).astype(np.uint8)
        self.assertEqual(lib().divide(grey, bg).tobytes(), want.tobytes())

    def test_flatten_equals_the_code_of_linux(self):
        rng = np.random.default_rng(7)
        for grey in grey_pages(rng):
            with ForceAccel():
                want = vision.flatten(grey)
            with ForceAccel(divide=lib().divide):
                got = vision.flatten(grey)
            self.assertEqual((got.dtype, got.shape, got.tobytes()), (want.dtype, want.shape, want.tobytes()))

    def test_a_function_that_gives_none_leaves_the_code_of_linux(self):
        grey = np.random.default_rng(8).integers(0, 256, (50, 60), dtype=np.uint8)
        asked = []
        with ForceAccel():
            want = vision.flatten(grey), vision.binarize(grey)
        with ForceAccel(divide=lambda *a: asked.append("divide"), binarize=lambda *a: asked.append(a[1:])):
            got = vision.flatten(grey), vision.binarize(grey)
        self.assertEqual([g.tobytes() for g in got], [x.tobytes() for x in want])
        otsu, _ = cv2.threshold(grey, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
        self.assertEqual(asked, ["divide", (otsu, vision.PAPER_GUARD)])     # the whole threshold, not a rounded one


class TestClefShortlist(unittest.TestCase):
    CASES = (("G", 2), ("F", 4), ("C", 3), ("C", 1), ("C", 4), ("G", 2), ("F", 4))

    def setUp(self):
        self.saved = dict(accel.CLEF_SCREEN)
        for k in accel.CLEF_SCREEN:
            accel.CLEF_SCREEN[k] = 0 if k != "max_error" else 0.0

    def tearDown(self):
        accel.CLEF_SCREEN.update(self.saved)

    def calls(self, n, seed):
        rng = np.random.default_rng(seed)
        for i in range(n):
            kind, line = self.CASES[i % len(self.CASES)]
            yield staff_start(rng, kind, line, int(rng.integers(12, 41)))

    def run_once(self, call, screen, form=None):
        """one clef search with the platform function screen and the numpy form `form`; both None: the full search"""
        with ForceAccel(clef_screen=screen), mock.patch.object(npkernels, "clef_screen", form or (lambda *a: None)):
            return clef._clef_once(*call[:3], 0, call[3], call[4])

    def test_choice_equals_the_full_search_on_200_calls(self):
        self.choice_equals_the_full_search(dict(screen=lib().clef_scores))

    def test_the_numpy_form_gives_the_choice_of_the_full_search_on_200_calls(self):
        self.choice_equals_the_full_search(dict(screen=None, form=npkernels.clef_screen))

    FULL: list = []            # (call, its answer, its label scores) of 200 full searches: slow, so both forms use one set

    def full_searches(self):
        if not self.FULL:
            made = []
            real = accel.LabelScores

            def watch(*a):
                made.append((a[0], real(*a)))
                return made[-1][1]
            with mock.patch.object(accel, "LabelScores", watch):
                for call in self.calls(200, 11):
                    want = self.run_once(call, None)
                    plan, full = made.pop()
                    table = sorted(full._got.items())
                    self.assertEqual([i for i, _ in table], list(range(len(plan))))     # every candidate was computed
                    per, best, label = choose(plan, table)
                    self.assertEqual(full.best(), (best, label))
                    self.FULL.append((call, want, per, (best, label)))
            self.setUp()
        return self.FULL

    def choice_equals_the_full_search(self, forms):
        real, made = accel.LabelScores, []
        labels = [f"{k}{n}" for k, n in clef.CLEF_CANDIDATES]
        searches = self.full_searches()

        def watch(*a):
            made.append(real(*a))
            return made[-1]
        with mock.patch.object(accel, "LabelScores", watch):
            for call, want, per, best in searches:
                self.assertEqual(self.run_once(call, **forms), want)
                scores = made.pop()
                self.assertEqual(scores.best(), best)                           # bit for bit
                self.assertEqual({k: scores.get(k, None) for k in labels}, {k: per.get(k) for k in labels})
        c = accel.CLEF_SCREEN
        self.assertEqual((c["calls"], c["fallbacks"]), (200, 0))
        self.assertLess(c["max_error"], accel.CLEF_SCREEN_EPS / 4)
        self.assertLess(c["exact"], 0.25 * c["candidates"])                      # with every label asked for

    def test_the_shortlist_is_a_small_part_of_the_candidates(self):
        for screen, form in ((lib().clef_scores, None), (None, npkernels.clef_screen)):
            self.setUp()
            for call in self.calls(20, 12):
                self.run_once(call, screen, form)
            c = accel.CLEF_SCREEN
            self.assertGreater(c["candidates"], 0)
            self.assertLess(c["exact"], 0.05 * c["candidates"])                  # only the labels that can win

    def test_the_core_uses_the_numpy_form_without_a_pack_and_after_a_pack_that_gives_none(self):
        for screen in (None, lambda *a: None, lambda *a: [0.5]):                 # [0.5]: a wrong number of scores
            self.setUp()
            for call in self.calls(4, 21):
                with ForceAccel(clef_screen=screen):
                    got = clef._clef_once(*call[:3], 0, call[3], call[4])
                self.assertEqual(got, self.run_once(call, None))
            self.assertEqual((accel.CLEF_SCREEN["calls"], accel.CLEF_SCREEN["fallbacks"]), (4, 0))

    def test_the_two_forms_give_the_same_scores(self):
        native, form, seen = lib().clef_scores, npkernels.clef_screen, []

        def both(*a):
            seen.append(float(np.abs(np.asarray(native(*a)) - form(*a)).max()))
            return None
        for call in self.calls(40, 22):
            self.run_once(call, both)
        self.assertEqual(len(seen), 40)
        self.assertLess(max(seen), 5e-6)                                         # the limit of the core is 2.5e-4

    def test_the_numpy_form_does_not_take_other_lines_or_masks(self):
        got = []
        for call in self.calls(3, 23):
            self.run_once(call, lambda *a: got.append(a))
        self.assertEqual(len(got), 3)
        for a, lines, colmask, m, taps, templates, cand in got:
            args = (m, taps, templates, cand)
            self.assertEqual(len(npkernels.clef_screen(a, lines, colmask, *args)), len(cand))
            y, x = np.argwhere(lines)[0]
            holed, spot = lines.copy(), colmask.copy()
            holed[y, x], spot[0, m] = False, False
            self.assertIsNone(npkernels.clef_screen(a, holed, colmask, *args))   # a staff line that is not a whole row
            self.assertIsNone(npkernels.clef_screen(a, lines, spot, *args))      # a mask that is not whole columns
            self.assertIsNone(npkernels.clef_screen(a, lines, colmask, a.shape[1] // 2 + 1, taps, templates, cand))
            self.assertIsNone(npkernels.clef_screen(a, lines, colmask, m, taps, templates, []))

    def test_wrong_scores_start_the_safety_net_and_the_result_is_the_full_search(self):
        native = lib().clef_scores

        def biased(*a):
            return native(*a) + 0.01
        for call in self.calls(12, 13):
            want = self.run_once(call, None)
            before = accel.CLEF_SCREEN["fallbacks"]
            self.assertEqual(self.run_once(call, biased), want)
            self.assertEqual(accel.CLEF_SCREEN["fallbacks"], before + 1)

    def test_no_scores_leave_the_full_search(self):
        for call in self.calls(6, 14):
            want = self.run_once(call, None)
            self.assertEqual(self.run_once(call, lambda *a: None), want)
        self.assertEqual(accel.CLEF_SCREEN["calls"], 0)

    def test_scores_that_are_not_finite_are_all_computed(self):
        native = lib().clef_scores
        for call in self.calls(6, 15):
            want = self.run_once(call, None)
            self.assertEqual(self.run_once(call, lambda *a: np.full(len(native(*a)), np.nan)), want)
        self.assertEqual(accel.CLEF_SCREEN["exact"], accel.CLEF_SCREEN["candidates"])

    def test_shortlist_rules(self):
        plan = [("G", 2, 1.0, 0, 0, 0, 1, None)] * 4 + [("F", 4, 1.0, 0, 0, 0, 1, None)] * 3
        approx = [0.90, 0.9 - 0.0005, 0.9 - 0.002, 1e-10, 0.5, float("nan"), 0.2]
        # G2: top 0.9; kept: 0.90, 0.8995 (within 1e-3), the tiny score (below 1e-9 in absolute value, index 3: 1e-10)
        # F4: top 0.5; kept: 0.5 and the nan; 0.2 is out
        self.assertEqual(accel._shortlist(plan, approx), [0, 1, 3, 4, 5])
        self.assertEqual(accel._shortlist([], []), [])

    def scores_of(self, plan, table, approx):
        """LabelScores on a table of exact scores, with the list of the computed indexes"""
        done = []

        def exact(cand):
            done.append(cand[3])
            return table[cand[3]]
        with mock.patch.object(accel, "_screen_scores", lambda plan, args, screen: approx):
            return accel.LabelScores(plan, exact, ()), done

    def test_label_scores_equal_the_loop_over_all_candidates(self):
        rng = np.random.default_rng(17)
        kinds = [("G", 2), ("G", 1), ("C", 1), ("C", 3), ("F", 4)]
        for t in range(400):
            n = int(rng.integers(0, 40))
            plan = [(*kinds[int(rng.integers(len(kinds)))], 1.0, i, 0, 0, 1, None) for i in range(n)]
            table = rng.uniform(-0.2, 0.95, n) if t % 2 else rng.choice([0.0, 0.5, 0.5004, 0.9, 0.9002], n)     # ties
            table = [float(v) for v in table]
            approx = [v + float(rng.uniform(-3e-7, 3e-7)) for v in table]
            for i in range(n):
                if rng.random() < 0.05:
                    approx[i] = float(rng.choice([np.nan, np.inf, 0.0]))         # a score that cannot be ranked
            table = [0.0 if a == 0.0 else v for v, a in zip(table, approx)]
            per, best, label = choose(plan, list(enumerate(table)))
            for ap in (approx, None):
                scores, done = self.scores_of(plan, table, ap)
                asked = [f"{k}{line}" for k, line in kinds]
                rng.shuffle(asked)
                if t % 3 == 0:
                    self.assertEqual({k: scores.get(k, None) for k in asked}, {k: per.get(k) for k in asked})
                self.assertEqual(scores.best(), (best, label))
                self.assertEqual({k: scores.get(k, None) for k in asked}, {k: per.get(k) for k in asked})
                self.assertEqual(len(done), len(set(done)))                      # no score twice

    def test_best_computes_only_the_labels_that_can_win(self):
        plan = [("G", 2, 1.0, 0, 0, 0, 1, None), ("G", 2, 1.0, 1, 0, 0, 1, None), ("F", 4, 1.0, 2, 0, 0, 1, None),
                ("C", 1, 1.0, 3, 0, 0, 1, None), ("C", 3, 1.0, 4, 0, 0, 1, None)]
        table = [0.9, 0.2, 0.8995, 0.5, 0.1]
        scores, done = self.scores_of(plan, table, [0.9, 0.2, 0.8995, 0.5, float("nan")])
        self.assertEqual(scores.best(), (0.9, "G2"))
        self.assertEqual(done, [0, 2, 4])                    # G2, F4 (within 1e-3), C3 (cannot be ranked); not C1
        self.assertEqual(scores.get("C1", -1.0), 0.5)
        self.assertEqual(done, [0, 2, 4, 3])
        self.assertEqual(scores.get("F5", -7.0), -7.0)

    def test_a_missed_score_raises_and_all_exact_is_the_full_search(self):
        plan = [("G", 2, 1.0, 0, 0, 0, 1, None), ("F", 4, 1.0, 1, 0, 0, 1, None)]
        scores, done = self.scores_of(plan, [0.4, 0.7], [0.9, 0.7])
        with self.assertRaises(accel.Untrusted):
            scores.best()
        self.assertEqual(scores.all_exact().best(), (0.7, "F4"))
        self.assertEqual(done, [0, 1])                       # the score computed before is kept
        self.assertEqual(accel.CLEF_SCREEN["fallbacks"], 1)

    def test_the_screen_gets_the_plan_in_the_order_of_the_search(self):
        got = {}

        def spy(a, lines, colmask, m, taps, templates, cand):
            got.update(a=a, m=m, taps=taps, templates=templates, cand=cand)
            return None
        call = next(self.calls(1, 16))
        self.run_once(call, spy)
        self.assertEqual(got["taps"].dtype, np.float32)
        self.assertEqual(len(got["taps"]) % 2, 1)
        self.assertEqual(len(got["templates"]) % 3, 0)                           # 3 scales of each clef
        order = [c[1] for c in got["cand"]]
        self.assertEqual(got["cand"][0][1], 0)                                   # tx starts at 0
        self.assertTrue(all(0 <= t < len(got["templates"]) for t, _ in got["cand"]))
        self.assertEqual(sorted(set(t for t, _ in got["cand"])), sorted(set(range(len(got["templates"])))))
        self.assertTrue(order)


if __name__ == "__main__":
    unittest.main()
