# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Nathan Wilkes
"""Tests for page analysis (staves, systems, ownership, scans, corpus).

Needs the venv packages (numpy, opencv, pymupdf, PyYAML); without them every test
is skipped. Run with the venv interpreter:

    venv/bin/python3 -m unittest -v tests/test_analysis.py

Corpus regression tests (slow, about 15 min) run only when PARTITOR_CORPUS
names a directory with the reference PDFs (see CORPUS below). The PDFs are
not in the repo (copyright).

Shared helpers: tests/support.py.
"""
import argparse
import contextlib
import io
import os
import re
import shutil
import subprocess
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

from support import (  # noqa: E402,F401
    LIB,
    SP,
    SRC,
    analysis,
    build,
    config,
    console,
    cv2,
    lines,
    make_score_pdf,
    mock_attr,
    needs_deps,
    np,
    ownership,
    package_holders,
    parallel,
    pt,
    pymupdf,
    rasterize,
    yaml,
    setUpModule,
    tearDownModule,
    vision,
)


@needs_deps
class TestConditioning(unittest.TestCase):
    def test_flatten_and_binarize_keep_light_print_on_shaded_paper(self):
        h, w = 600, 800
        bg = np.tile(np.linspace(255, 150, w, dtype=np.float32), (h, 1))   # shading
        g = bg.copy()
        g[100:104, 50:750] = 60            # dark stroke
        g[300:304, 50:750] = bg[300:304, 50:750] * 0.72   # light grey stroke
        g = g.astype(np.uint8)
        ink = vision.binarize(pt.flatten(g))       # hooks.binarize shares the name
        self.assertGreater(ink[100:104, 60:740].mean(), 0.95)
        self.assertGreater(ink[300:304, 60:740].mean(), 0.9)
        self.assertLess(ink[400:600].mean(), 0.01)       # no false ink on shading

    def test_union_never_lighter_than_otsu(self):
        rng = np.random.default_rng(3)
        g = np.full((300, 300), 245, np.uint8)
        g[100:104, 20:280] = 40
        g[150:153, 20:280] = 170
        g = np.clip(g.astype(int) + rng.integers(-8, 9, g.shape), 0, 255).astype(np.uint8)
        n = pt.flatten(g)
        ink = vision.binarize(n)
        _, otsu = cv2.threshold(n, 0, 255, cv2.THRESH_BINARY_INV + cv2.THRESH_OTSU)
        self.assertTrue(np.all(ink[otsu > 0]))
        self.assertLess(ink[200:300].mean(), 0.005)        # noise stays paper


@needs_deps
class TestExactResampling(unittest.TestCase):
    """vision.rotate and vision.dewarp resample with integer arithmetic only: the same pixels on
    every CPU, OpenCV version and in WebAssembly (OpenCV 4.11 and 5.0 differed by up to 5 grey
    levels). The pinned hashes are checked natively and in Pyodide (NodeEngineTests)."""

    @staticmethod
    def page():
        y, x = np.mgrid[0:300, 0:400]
        g = ((x * 7 + y * 13 + (x * y) // 5) % 256).astype(np.uint8)  # every grey level, no rng
        g[100:103, 20:380] = 0                                          # a staff line
        return g

    @staticmethod
    def sha(a):
        import hashlib
        return hashlib.sha1(np.ascontiguousarray(a).tobytes()).hexdigest()[:16]

    def test_rotate_gives_the_pinned_pixels(self):
        g = self.page()
        self.assertEqual(self.sha(vision.rotate(g, 0.4)), "21e6752532e54d03")
        self.assertEqual(self.sha(vision.rotate(g, -1.3)), "73262a920b4553d3")

    def test_rotate_has_the_geometry_of_opencv(self):
        g = self.page()
        for deg in (0.4, -1.3, 2.0):
            m = cv2.getRotationMatrix2D((g.shape[1] / 2, g.shape[0] / 2), deg, 1)
            ref = cv2.warpAffine(g, m, (g.shape[1], g.shape[0]), flags=cv2.INTER_LINEAR, borderValue=255)
            d = np.abs(vision.rotate(g, deg).astype(int) - ref.astype(int))
            self.assertLessEqual(int(d.max()), 1, deg)        # rounding only
            self.assertLess(float((d > 0).mean()), 0.05, deg)

    def test_rotate_below_the_threshold_returns_the_input(self):
        g = self.page()
        self.assertIs(vision.rotate(g, 0.04), g)

    def test_sample_is_bilinear_rounded_half_up_and_white_outside(self):
        g = np.array([[0, 100], [200, 255]], np.uint8)
        half = 1 << (vision.SUB_BITS - 1)
        X = np.array([[half, 0, -(4 << vision.SUB_BITS), half]], np.int64)
        Y = np.array([[half, 0, 0, (1 << vision.SUB_BITS) + half]], np.int64)
        # (0 + 100 + 200 + 255) / 4 = 138.75; a corner; far outside; half outside (border 255)
        self.assertEqual(vision._sample(g, X, Y).tolist(), [[139, 0, 255, 241]])

    def test_dewarp_gives_the_pinned_pixels(self):
        img, th, sp = TestStaffTracking.synthetic(None, 14)
        grey = np.where(img, 0, 255).astype(np.uint8)
        out, dmax = vision.dewarp(grey, vision.staff_tracks(img, th, sp), img.shape[1], img.shape[0])
        self.assertGreater(dmax, 2)
        self.assertEqual(self.sha(out), "67818f8463988dae")


@needs_deps
class TestRowsWithRun(unittest.TestCase):
    """vision.rows_with_run gives the rows of an OpenCV opening with a 1 x L rectangle, with
    numpy (OpenCV in Pyodide has no SIMD: the page-wide opening of the missed-staff gate took
    18 s a page). Checked natively and in Pyodide (NodeEngineTests)."""

    @staticmethod
    def opencv(ink, length):
        k = cv2.getStructuringElement(cv2.MORPH_RECT, (length, 1))
        return cv2.morphologyEx(ink.astype(np.uint8), cv2.MORPH_OPEN, k).any(axis=1)

    def test_equals_the_opencv_opening(self):
        rng = np.random.default_rng(7)
        for _ in range(1500):
            h, w = (int(v) for v in rng.integers(1, 80, 2))
            length = int(rng.integers(2, w + 20))
            ink = rng.random((h, w)) < rng.random()
            for y in rng.integers(0, h, 3):                  # long runs, some at an edge
                a = int(rng.integers(-w // 2, w))
                ink[y, max(0, a):max(0, a + int(rng.integers(1, w + 1)))] = True
            self.assertEqual(vision.rows_with_run(ink, length).tolist(),
                             self.opencv(ink, length).tolist(), (h, w, length))

    def test_edge_runs_follow_the_opencv_border(self):
        # length 10: a run inside needs 10, at the left edge 5 (10 - 10 // 2), at the right edge 6
        rows = [(2, 12, 10), (2, 11, 9), (0, 5, 5), (0, 4, 4), (14, 20, 6), (15, 20, 5)]
        ink = np.zeros((len(rows) + 1, 20), bool)
        for y, (a, z, _) in enumerate(rows):
            ink[y, a:z] = True
        want = [True, False, True, False, True, False, False]
        self.assertEqual(vision.rows_with_run(ink, 10).tolist(), want)
        self.assertEqual(self.opencv(ink, 10).tolist(), want)
        full = np.ones((2, 3), bool)                         # a full row narrower than length // 2
        self.assertEqual(vision.rows_with_run(full, 10).tolist(), [True, True])
        self.assertEqual(self.opencv(full, 10).tolist(), [True, True])

    def test_a_page_wide_run_as_the_gate_uses_it(self):
        rng = np.random.default_rng(8)
        ink = rng.random((1200, 900)) < 0.15                  # speckle: no row has a long run
        ink[300, 50:850] = True                              # a ruled line
        ink[600, :400] = True                                # a line from the left edge
        ink[900, 800:] = True                                # too short at the right edge (158)
        length = int(0.35 * 900)
        got = vision.rows_with_run(ink, length)
        self.assertEqual(np.flatnonzero(got).tolist(), [300, 600])
        self.assertEqual(got.tolist(), self.opencv(ink, length).tolist())

    def test_no_row_with_enough_ink(self):
        got = vision.rows_with_run(np.zeros((5, 40), bool), 12)
        self.assertEqual((got.shape, got.any()), ((5,), False))


@needs_deps
class TestHorizontalMorphology(unittest.TestCase):
    """vision.hopen and vision.hclose give the pixels of cv2.morphologyEx with a 1 x L rectangle
    (line_mask, detect_staves), in numpy: OpenCV in Pyodide has no SIMD. Checked natively and in
    Pyodide (NodeEngineTests)."""

    @staticmethod
    def opencv(ink, length, op):
        k = cv2.getStructuringElement(cv2.MORPH_RECT, (length, 1))
        return cv2.morphologyEx(ink.astype(np.uint8), op, k) > 0

    def test_open_and_close_equal_opencv(self):
        rng = np.random.default_rng(9)
        for _ in range(800):
            h, w = (int(v) for v in rng.integers(1, 60, 2))
            length = int(rng.integers(2, w + 20))
            ink = rng.random((h, w)) < rng.random()
            for fn, op in ((vision.hopen, cv2.MORPH_OPEN), (vision.hclose, cv2.MORPH_CLOSE)):
                self.assertTrue(np.array_equal(fn(ink, length), self.opencv(ink, length, op)),
                                (fn.__name__, h, w, length))

    def test_line_mask_on_a_scan_like_page(self):
        rng = np.random.default_rng(10)
        ink = rng.random((400, 700)) < 0.1
        ink[100:103, 30:650] = True
        ink[200, 0:500:7] = False                            # a dotted line: the bridge closes it
        ink[200, :500] = True
        ink[200, 3:500:9] = False
        sp, open_len = 24.0, 60.0
        bridge = cv2.getStructuringElement(cv2.MORPH_RECT, (max(3, int(0.6 * sp)), 1))
        closed = cv2.morphologyEx(ink.astype(np.uint8), cv2.MORPH_CLOSE, bridge)
        k = cv2.getStructuringElement(cv2.MORPH_RECT, (max(15, int(open_len)), 1))
        want = cv2.morphologyEx(closed, cv2.MORPH_OPEN, k) > 0
        got = vision.line_mask(ink, sp, open_len)
        self.assertTrue(np.array_equal(got, want))
        self.assertTrue(got[200, 10:490].all() and got[101, 40:640].all())


@needs_deps
class TestStaffTracking(unittest.TestCase):
    def synthetic(self, curve_px):
        h, w = 1600, 2000
        img = np.zeros((h, w), bool)
        sp, th = 24, 3
        for top in (300, 700, 1100):
            for ln in range(5):
                ys = top + ln * sp + curve_px * np.sin(np.arange(w) / w * np.pi)
                for x in range(150, 1850):
                    y = int(round(ys[x]))
                    img[y:y + th, x] = True
        return img, th, sp

    def test_tracks_found_on_bent_staves(self):
        img, th, sp = self.synthetic(14)
        tracks = pt.staff_tracks(img, th, sp)
        self.assertEqual(len(tracks), 3)

    def test_dewarp_straightens(self):
        img, th, sp = self.synthetic(14)
        grey = np.where(img, 0, 255).astype(np.uint8)
        tracks = pt.staff_tracks(img, th, sp)
        out, dmax = vision.dewarp(grey, tracks, img.shape[1], img.shape[0])   # hooks.dewarp shares the name (1.3.0)
        self.assertGreater(dmax, 2)
        ink = out < 128
        rows = [int(np.flatnonzero(ink[250:400, x])[0]) for x in (200, 600, 1000, 1400, 1800)]
        self.assertLessEqual(max(rows) - min(rows), 3, rows)   # was 14 px bent
        staves, _ = pt.detect_staves(ink, th, sp - th, 0)
        self.assertEqual(len(staves), 3)

    def test_straight_page_not_warped(self):
        img, th, sp = self.synthetic(0)
        grey = np.where(img, 0, 255).astype(np.uint8)
        out, dmax = vision.dewarp(grey, pt.staff_tracks(img, th, sp), img.shape[1], img.shape[0])
        self.assertEqual(dmax, 0.0)
        self.assertIs(out, grey)

    def test_staff_with_uneven_line_gaps_is_found(self):
        # a scan whose real pitch (about 17.5 px) is below the page estimate
        # (sp 23): line gaps 16, 19, 17.5, 17. One gap is 7 px off sp, over
        # 0.3 sp, yet the five lines are one even staff (a lost Violin staff).
        img = np.zeros((900, 2000), bool)
        for y in (336, 352, 371, 388, 405, 507, 525, 543, 561, 579):
            img[y - 4:y + 5, 300:1900] = True
        staves, _ = pt.detect_staves(img, 5, 18, 0)
        self.assertEqual(len(staves), 2)
        self.assertLess(staves[0].top, 340)

    def test_staff_of_smeared_thick_lines_is_found(self):
        # a scan whose staff lines are 9 to 12 px thick with white gaps of 5 px (pitch
        # 16.5, page sp 23): runs closer than one line thickness are merged for a
        # bend, which joined three neighbouring lines into one run too thick for a
        # line; two lines were left and the staff (a Violin staff) was lost (0.8.62).
        img = np.zeros((900, 2000), bool)
        for a, b in ((323, 335), (340, 352), (357, 368), (374, 385), (391, 400)):
            img[a:b, 300:1900] = True
        for y in (507, 530, 553, 576, 599):                  # a staff of the page size
            img[y - 2:y + 3, 300:1900] = True
        staves, _ = pt.detect_staves(img, 5, 18, 0)
        self.assertEqual(len(staves), 2)
        self.assertLess(staves[0].top, 340)

    def test_staff_one_third_larger_than_the_page_is_not_found(self):
        # gaps of 23-24 px on a page of sp 18: an organ-size staff. It stays
        # unseen so that the page is read as two sizes (0.8.57 let it in and
        # score E p2 fell apart into systems of 3, 2 and 1 staves).
        img = np.zeros((900, 2000), bool)
        for y in (300, 323, 346, 370, 393):      # gaps 23, 23, 24, 23
            img[y - 2:y + 3, 300:1900] = True
        staves, _ = pt.detect_staves(img, 5, 13, 0)
        self.assertEqual(len(staves), 0)

    @staticmethod
    def engraved(beam=None):
        """an engraved page: line 3 px, sp 27; staves at 300 and 700. beam (y0, y1): a beam
        900 px long in the first staff's rows y0..y1 (a run of the line mask too)."""
        img = np.zeros((1100, 2000), bool)
        for top in (300, 700):
            for k in range(5):
                y = top + int(round(27.5 * k))
                img[y - 1:y + 2, 200:1900] = True
        if beam:
            img[beam[0]:beam[1], 700:1600] = True
        return img

    def test_a_beam_between_two_lines_leaves_the_staff_found(self):
        # VEC-1, Op. 18/4-3 p4: a beam run between lines 2 and 3, five runs in a row did not fit
        staves, _ = pt.detect_staves(self.engraved((341, 344)), 3, 24, 0)
        self.assertEqual(len(staves), 2)
        self.assertAlmostEqual(staves[0].lines[2], 355, delta=1.5)

    def test_a_beam_joined_to_a_line_leaves_the_staff_found(self):
        # VEC-1, Op. 18/4-1 p10: line 5 inside a beam run of 23 px (too tall for a line)
        for beam in ((395, 418), (286, 301)):               # under line 5; over line 1
            staves, _ = pt.detect_staves(self.engraved(beam), 3, 24, 0)
            self.assertEqual(len(staves), 2, beam)
            self.assertAlmostEqual(staves[0].lines[0], 300, delta=1.5)
            self.assertAlmostEqual(staves[0].lines[4], 410, delta=1.5)

    def test_a_beam_above_the_staff_is_not_its_first_line(self):
        # VEC-1, Op. 18/4-4 p4: a beam run of 13 px, 22 px above line 1, was taken as line 1
        # and line 5 was left out (the staff was one line too high)
        img = self.engraved()
        img[272:285, 700:1300] = True
        staves, _ = pt.detect_staves(img, 3, 24, 0)
        self.assertEqual(len(staves), 2)
        self.assertAlmostEqual(staves[0].lines[0], 300, delta=1.5)

    def test_a_row_of_ledger_lines_above_the_staff_is_not_its_first_line(self):
        # Op. 18/4-1 p5: the ledger lines of a high passage, at the staff spacing above line 1, filled
        # half of the row: taken as line 1, so every note of the staff read two steps too low
        img = self.engraved()
        for x in range(230, 1760, 300):     # runs long enough for the line mask, over half the row
            img[272:275, x:x + 180] = True
        staves, _ = pt.detect_staves(img, 3, 24, 0)
        self.assertEqual(len(staves), 2)
        self.assertAlmostEqual(staves[0].lines[0], 300, delta=1.5)
        self.assertAlmostEqual(staves[0].lines[4], 410, delta=1.5)

    def test_a_track_pulled_onto_the_bottom_line_is_its_staff(self):
        # VEC-1, Op. 18/4-1 p10: the track of a staff 659-770 centred at 770 (beams under it)
        from partitor import ownership
        from partitor.model import Staff
        st = [Staff(0, 0, [659.0, 686.5, 714.0, 741.5, 769.0], 200, 1900)]
        self.assertTrue(ownership.track_explained(770.4, st, 27.0))
        self.assertFalse(ownership.track_explained(900.0, st, 27.0))   # a missed staff below

    def test_rows_of_ledger_lines_above_a_staff_are_no_missed_staff(self):
        # three rows of ledger lines and the top two lines of the staff track as five lines,
        # their centre one space above the staff (MFO overture p40, Violin I); a staff never
        # shares a line with another
        from partitor import ownership
        from partitor.model import Staff
        st = [Staff(0, 0, [2820.0, 2838.0, 2856.0, 2874.0, 2892.0], 157, 3151)]
        self.assertTrue(ownership.track_explained(2802.5, st, 18.0))
        self.assertFalse(ownership.track_explained(2784.0, st, 18.0))   # two spaces out: a staff

    def test_text_layer_numbers_come_from_a_text_font_only(self):
        # VEC-1 (0.61.4): LilyPond's music font encodes a notehead as "6"; the number "10" is text
        from partitor import ownership

        def ch(c, x):
            return {"c": c, "bbox": (x, 59.0, x + 4.8, 67.7)}

        class Page:
            rotation = 0

            def get_text(self, kind):
                return {"blocks": [{"lines": [{"spans": [
                    {"font": "Emmentaler-16", "chars": [ch("6", 99.0)]},
                    {"font": "CenturySchL-Roma", "chars": [ch("1", 37.2), ch("0", 42.0), ch(" ", 46.8),
                                                           ch("x", 49.0)]}]}]}]}
        words = ownership.text_digit_words(Page())
        self.assertEqual([w[4] for w in words], ["10"])
        self.assertAlmostEqual(words[0][0], 37.2)
        self.assertAlmostEqual(words[0][2], 46.8)

    def test_the_text_layer_of_a_turned_page_is_read_where_it_is_drawn(self):
        import cv2
        import pymupdf
        from partitor import ownership, vision
        dpi = 100
        for turn in (0, 90, 180, 270):
            with self.subTest(turn=turn), pymupdf.open() as doc:
                page = doc.new_page(width=300, height=200)
                page.insert_text((40, 60), "Allegro", fontsize=12)
                page.insert_text((200, 150), "125", fontsize=12)
                page.set_rotation(turn)
                pix = page.get_pixmap(dpi=dpi, colorspace=pymupdf.csGRAY)
                ink = np.frombuffer(pix.samples, np.uint8).reshape(pix.h, pix.w) < 128
                blobs = cv2.dilate(ink.astype(np.uint8), np.ones((9, 9), np.uint8))
                boxes = [(x, y, x + w, y + h) for x, y, w, h, _ in cv2.connectedComponentsWithStats(blobs)[2][1:].tolist()]
                read = {vision.text_in_rect(page, b, dpi): b for b in boxes}
                self.assertEqual(set(read), {"Allegro", "125"})
                (x0, y0, x1, y1, text), = ownership.text_digit_words(page)
                cx, cy = ((x0 + x1) / 2 * dpi / 72, (y0 + y1) / 2 * dpi / 72)
                bx0, by0, bx1, by1 = read[text]
                self.assertTrue(bx0 < cx < bx1 and by0 < cy < by1, (cx, cy, read[text]))

    def test_a_digit_alone_reads_its_whole_text_layer_number(self):
        # VEC-1 (0.61.4): the digits of a small "10" are 0.9 sp apart, two groups; the clip of
        # the left one read "1" (the anchor 1 for bar 10)
        from partitor import ownership
        words = [(37.2, 59.0, 46.8, 67.7, "10"), (37.2, 329.0, 46.8, 337.7, "15")]
        k = 400 / 72.0
        left = (int(37.2 * k), int(59.0 * k), int(41.5 * k), int(67.7 * k))     # the "1" only
        got = ownership.digit_word_at(words, left, 400, 595.0)
        self.assertEqual((got[0], got[2]), ("10", True))
        self.assertIsNone(ownership.digit_word_at(words, (900, 900, 950, 950), 400, 595.0))

    def test_gaps_fit_bounds(self):
        self.assertTrue(pt.gaps_fit([16, 19, 17.5, 17], 23.0, 0.3))
        self.assertFalse(pt.gaps_fit([13.5, 19, 17.5, 17], 23.0, 0.3))    # under 0.65 sp and the single-gap margin
        self.assertFalse(pt.gaps_fit([18, 18, 18, 24], 18.0, 0.3))        # over 1.3 sp
        self.assertTrue(pt.gaps_fit([18, 18, 18, 23], 18.0, 0.3))

    def test_one_gap_a_little_under_the_bound_is_fit_when_the_mean_is_not(self):
        # score E p4: gaps 16.5 16 18.5 14.5 on a page of 23 (bound 14.95)
        self.assertTrue(pt.gaps_fit([16.5, 16, 18.5, 14.5], 23.0, 0.3))
        self.assertFalse(pt.gaps_fit([16.5, 16, 18.5, 13.5], 23.0, 0.3))     # too far under
        self.assertFalse(pt.gaps_fit([14.5, 14.5, 14.5, 14.5], 23.0, 0.3))   # mean under the bound

    def test_irregular_five_lines_are_not_a_staff(self):
        img = np.zeros((900, 2000), bool)
        for y in (300, 330, 380, 400, 460):          # gaps 30, 50, 20, 60
            img[y - 4:y + 5, 300:1900] = True
        staves, _ = pt.detect_staves(img, 5, 18, 0)
        self.assertEqual(len(staves), 0)

    def test_staff_extent_ignores_label_text(self):
        img, th, sp = self.synthetic(0)
        # "label" blocks on two line rows left of the staff (bridged text)
        img[300:306, 20:140] = True
        img[348:354, 20:140] = True
        staves, _ = pt.detect_staves(img, th, sp - th, 0)
        self.assertEqual(len(staves), 3)
        self.assertGreaterEqual(staves[0].x0, 145)

    def test_group_systems_gap_clustering(self):
        st = [pt.Staff(0, i, [t + k * 24 for k in range(5)], 100, 1800)
              for i, t in enumerate((100, 300, 500, 900, 1100, 1300))]
        ink = np.zeros((1500, 1900), bool)
        groups = pt.group_systems(ink, st, 24, 3)
        self.assertEqual([len(g) for g in groups], [3, 3])

    def test_group_systems_dotted_connector(self):
        st = [pt.Staff(0, i, [t + k * 24 for k in range(5)], 100, 1800)
              for i, t in enumerate((100, 300))]
        ink = np.zeros((600, 1900), bool)
        for y in range(196, 300, 6):           # dotted vertical line, 50% ink
            ink[y:y + 3, 100:103] = True
        self.assertEqual([len(g) for g in pt.group_systems(ink, st, 24, 3)], [2])

    @staticmethod
    def _gap_staves(n):
        return [pt.Staff(0, i, [t + k * 24 for k in range(5)], 100, 1800)
                for i, t in enumerate(range(100, 100 + 200 * n, 200))]

    @staticmethod
    def _link(ink, st, i, x, w=3):
        """A vertical line over the gap between staff i and i + 1."""
        ink[int(st[i].bottom):int(st[i + 1].top) + 1, x:x + w] = True

    def test_group_systems_two_small_groups_make_a_full_system(self):
        # score E p1: the first system has no connector between its
        # 2 + 2 staves, the others have (4 + 4 + 4): the page shows the rhythm
        st = [pt.Staff(0, i, [t + k * 20 for k in range(5)], 100, 1800)
              for i, t in enumerate((100, 240, 440, 580, 1060, 1200, 1400, 1540, 2020, 2160, 2360, 2500))]
        ink = np.zeros((2700, 1900), bool)
        for i in (0, 2):                      # first system: a connector on each pair only
            self._link(ink, st, i, 100)
        for i in (4, 5, 6, 8, 9, 10):         # the others: connected the whole way
            self._link(ink, st, i, 100)
        self.assertEqual([len(g) for g in pt.group_systems(ink, st, 20, 3)], [4, 4, 4])

    def test_group_systems_small_groups_with_a_wide_gap_stay_cut(self):
        st = [pt.Staff(0, i, [t + k * 20 for k in range(5)], 100, 1800)
              for i, t in enumerate((100, 240, 700, 840, 1320, 1460, 1600, 1740, 2220, 2360, 2500, 2640))]
        ink = np.zeros((2800, 1900), bool)
        for i in (0, 2, 4, 5, 6, 8, 9, 10):
            self._link(ink, st, i, 100)
        self.assertEqual([len(g) for g in pt.group_systems(ink, st, 20, 3)], [2, 2, 4, 4])

    def test_group_systems_weak_ink_does_not_join_two_full_systems(self):
        # two systems of a full score, narrowly set: every gap inside a system has the solid
        # system barline, the gap between them only a few marks (names, a bracket end)
        st = [pt.Staff(0, i, [t + k * 20 for k in range(5)], 100, 1800)
              for i, t in enumerate(range(100, 100 + 160 * 12, 160))]
        ink = np.zeros((2200, 1900), bool)
        for i in range(11):
            if i != 5:
                self._link(ink, st, i, 100)
        top, bottom = int(st[5].bottom), int(st[6].top)
        ink[top:top + (bottom - top) // 3, 60:63] = True            # 0.15 to 0.5 of the column
        self.assertEqual([len(g) for g in pt.group_systems(ink, st, 20, 3)], [6, 6])

    def test_join_groups(self):
        st = self._gap_staves(7)
        groups = [st[:2], st[2:4], st[4:]]
        self.assertEqual([len(g) for g in pt.join_groups(groups, (2,))], [4, 3])
        self.assertEqual([len(g) for g in pt.join_groups(groups, (2, 4))], [7])
        self.assertEqual([len(g) for g in pt.join_groups(groups, (3, 7, 0))], [2, 2, 3])
        self.assertEqual([len(g) for g in pt.join_groups(groups, ())], [2, 2, 3])
        self.assertEqual([len(g) for g in groups], [2, 2, 3])          # the input is kept

    def test_cut_groups(self):
        st = self._gap_staves(7)
        groups = [st[:4], st[4:6], st[6:]]
        self.assertEqual([len(g) for g in pt.cut_groups(groups, (2,))], [2, 2, 2, 1])
        self.assertEqual([len(g) for g in pt.cut_groups(groups, (1, 3, 5))], [1, 2, 1, 1, 1, 1])
        self.assertEqual([len(g) for g in pt.cut_groups(groups, (4, 6, 7, 0, 9))], [4, 2, 1])   # a system end, or none
        self.assertEqual([len(g) for g in pt.cut_groups(groups, ())], [4, 2, 1])
        self.assertEqual([len(g) for g in groups], [4, 2, 1])          # the input is kept
        # a join and a cut of the page, as the analysis applies them
        joins, cuts = pt.split_marks((4, -2, -7))
        self.assertEqual((joins, cuts), ((4,), (2, 7)))
        self.assertEqual([len(g) for g in pt.cut_groups(pt.join_groups(groups, joins), cuts)], [2, 4, 1])

    def test_parse_joins_with_cuts(self):
        self.assertEqual(analysis.parse_joins(["p5:4"], ["p5:2", "p6:3", "p0:1", "x"]), {4: (-2, 4), 5: (-3,)})
        # a place in both lists (a record edited by hand) is a join
        self.assertEqual(analysis.parse_joins(["p5:4"], ["p5:4"]), {4: (4,)})
        self.assertEqual(analysis.parse_joins(None, None), {})

    def test_parse_joins(self):
        self.assertEqual(analysis.parse_joins(["p5:4", "p5:2", "p12:3", "x", "p0:1", "p3:0"]),
                         {4: (2, 4), 11: (3,)})
        self.assertEqual(analysis.parse_joins(None), {})

    def test_group_systems_blank_gap_between_blank_joined_gaps(self):
        # score A p5 after extend_starts: no ink at the system start in the
        # gaps 0-1 and 3-4 (joined by two barlines inside the staves), a
        # bracket on the gaps 5-6, and the equal gap 2 blank: one system
        st = self._gap_staves(8)
        ink = np.zeros((1800, 1900), bool)
        for i in (0, 1, 3, 4):
            self._link(ink, st, i, 600)
            self._link(ink, st, i, 1000)
        for i in (5, 6):
            self._link(ink, st, i, 100)
        self.assertEqual([len(g) for g in pt.group_systems(ink, st, 24, 3)], [8])

    def test_group_systems_connector_where_the_start_was_found(self):
        # score A p17: the staves start at x 404 where the system barline
        # stands; extend_starts moved the start 58 px left, out of the zone.
        # Staves 0-3 are one system (connector at the start as found), 4-6
        # another (bracket at the moved start).
        st = self._gap_staves(7)
        for s_ in st[:4]:
            s_.x0, s_.x0_found = 100, 400
        ink = np.zeros((1700, 1900), bool)
        for i in range(3):
            self._link(ink, st, i, 401)
        for i in (4, 5):
            self._link(ink, st, i, 100)
        self.assertEqual([len(g) for g in pt.group_systems(ink, st, 24, 3)], [4, 3])
        for s_ in st:                           # start not known: the connector is missed
            s_.x0_found = -1
        self.assertEqual([len(g) for g in pt.group_systems(ink, st, 24, 3)], [1, 1, 1, 1, 3])

    def test_detect_staves_keeps_the_start_as_found(self):
        img, th, sp = self.synthetic(0)
        staves, _ = pt.detect_staves(img, th, sp - th, 0)
        self.assertTrue(all(s.x0_found >= 0 and s.x0 <= s.x0_found for s in staves))

    def test_group_systems_blank_gap_next_to_bracket_stays_a_cut(self):
        # score A p38: the neighbours have a bracket, the blank gap between
        # them is a real break (two systems of two staves)
        st = self._gap_staves(4)
        ink = np.zeros((1000, 1900), bool)
        self._link(ink, st, 0, 100)
        self._link(ink, st, 2, 100)
        self.assertEqual([len(g) for g in pt.group_systems(ink, st, 24, 3)], [2, 2])

    def _two_systems_of_four(self, gap_between=200, gap_inside=264):
        """Staves of 96 px; system gaps `gap_inside`, the gap between the systems `gap_between`."""
        tops, y = [], 100
        for k in range(8):
            tops.append(y)
            y += 96 + (gap_between if k == 3 else gap_inside)
        st = [pt.Staff(0, i, [t + k * 24 for k in range(5)], 100, 1800) for i, t in enumerate(tops)]
        return st, np.zeros((y + 200, 1900), bool)

    def test_group_systems_start_line_that_ends_is_a_break_whatever_the_gap_size(self):
        # Padouana 22 p1: the gap between two systems of 4 is smaller than the gaps inside them,
        # the first system is indented, and a clef reaches up into the gap (0.3 ink in the zone)
        for indent in (300, 100):                  # indented, and the starts equal (evidence 1 alone)
            with self.subTest(indent=indent):
                st, ink = self._two_systems_of_four()
                for s_ in st[:4]:
                    s_.x0 = s_.x0_found = indent
                for i in (0, 1, 2):
                    self._link(ink, st, i, indent - 30, 8)
                for i in (4, 5, 6):
                    self._link(ink, st, i, 100, 8)
                g0, g1 = int(st[3].bottom), int(st[4].top)
                ink[g1 - int(0.3 * (g1 - g0)):g1, 140:146] = True          # the clef, in the zone
                self.assertEqual([len(g) for g in pt.group_systems(ink, st, 24, 3)], [4, 4])

    def test_group_systems_starts_that_differ_are_a_break(self):
        # no start line and no barlines on the neighbours: the starts, 6 sp apart, show the break
        st = self._gap_staves(10)
        for s_ in st:
            s_.x0 = s_.x0_found = 300 if s_.idx < 4 else 100
        ink = np.zeros((2300, 1900), bool)
        self._link(ink, st, 8, 100)
        self.assertEqual([len(g) for g in pt.group_systems(ink, st, 24, 3)], [4, 4, 2])   # the last cut: the start line of 8-9 ends

    def test_group_systems_start_line_with_ink_left_at_its_columns_stays_joined(self):
        # a start line that the scan broke between two systems of one page: ink left at its own
        # columns is no proof of an end (rule (c) decides as before)
        st, ink = self._two_systems_of_four(gap_between=264)
        for i in (0, 1, 2, 4, 5, 6):
            self._link(ink, st, i, 100, 8)
        g0, g1 = int(st[3].bottom), int(st[4].top)
        ink[g0:g0 + (g1 - g0) // 4, 100:108] = True
        self.assertEqual([len(g) for g in pt.group_systems(ink, st, 24, 3)], [8])

    def _barlined(self, st, ink, xs_by_staff):
        for i, xs in xs_by_staff.items():
            for x in xs:
                ink[int(st[i].top):int(st[i].bottom) + 1, x:x + 2] = True

    def test_group_systems_barlines_that_differ_are_a_break(self):
        # no start line on the neighbours (one page gap elsewhere has one): barlines per staff
        st = [pt.Staff(0, i, [t + k * 24 for k in range(5)], 100, 1800)
              for i, t in enumerate(range(100, 100 + 200 * 10, 200))]
        ink = np.zeros((2300, 1900), bool)
        self._link(ink, st, 8, 100)
        for i in range(4):
            self._barlined(st, ink, {i: (400, 700, 1000, 1300, 1600)})
        for i in range(4, 8):
            self._barlined(st, ink, {i: (550, 850, 1150, 1450, 1750)})
        self.assertEqual([len(g) for g in pt.group_systems(ink, st, 24, 3)], [4, 4, 2])
        # the same page with all barlines at one x: nothing proves a break
        ink2 = np.zeros_like(ink)
        self._link(ink2, st, 8, 100)
        for i in range(8):
            self._barlined(st, ink2, {i: (400, 700, 1000, 1300, 1600)})
        self.assertEqual([len(g) for g in pt.group_systems(ink2, st, 24, 3)], [8, 2])

    def test_barlines_disagree_needs_four_columns_on_each_staff(self):
        st = self._gap_staves(2)
        ink = np.zeros((600, 1900), bool)
        self._barlined(st, ink, {0: (400, 700, 1000), 1: (550, 850, 1150)})
        self.assertFalse(pt.barlines_disagree(ink, st[0], st[1], 24))
        self._barlined(st, ink, {0: (1300,), 1: (1450,)})
        self.assertTrue(pt.barlines_disagree(ink, st[0], st[1], 24))

    def test_group_systems_wider_blank_gap_stays_a_cut(self):
        st = self._gap_staves(6)
        for s_ in st[3:]:                      # gap 2 is 40% wider than the rest
            s_.lines = [x + 100 for x in s_.lines]
        ink = np.zeros((1800, 1900), bool)
        for i in (0, 1, 3, 4):
            self._link(ink, st, i, 600)
            self._link(ink, st, i, 1000)
        self.assertEqual([len(g) for g in pt.group_systems(ink, st, 24, 3)], [3, 3])


@needs_deps
class TestPageAnalysis(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.vec = os.path.join(cls.tmp.name, "score.pdf")
        cls.tops = make_score_pdf(cls.vec)
        cls.res = pt.analyse_page(pymupdf.open(cls.vec)[0], 0, 400, 0)

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def test_staves_and_systems(self):
        self.assertEqual(len(self.res.staves), 6)
        self.assertEqual([len(g) for g in self.res.systems], [3, 3])

    def test_one_start_per_system(self):
        for grp in self.res.systems:
            self.assertEqual(len({s.x0 for s in grp}), 1)

    def test_preview_staff_number_is_large_and_left_of_the_staff(self):
        # the number stands in the margin, over 2.4 staff spaces high (it was
        # 1.5 high with the clef beside it); no black ink touches the staff
        res, recs = pt.analyse_one(pymupdf.open(self.vec), 0, 400, 0)
        out = Path(self.tmp.name, "pv")
        out.mkdir(exist_ok=True)
        pt.preview_page(res, recs, out)
        png = cv2.imread(str(out / "page-01.png"))
        f = png.shape[0] / res.shape[0]
        st = res.staves[0]
        band = png[int((st.lines[0] - 4 * res.sp) * f):int((st.lines[4] + 2 * res.sp) * f),
                   :int(st.x0 * f)]
        ys = np.flatnonzero((band.max(axis=2) < 40).any(axis=1))
        self.assertGreater(len(ys), 0)
        self.assertGreater((ys.max() - ys.min() + 1) / (res.sp * f), 2.4)

    def test_a_tempo_word_that_starts_left_of_the_staff_keeps_its_first_letter(self):
        # "Allegro" of an engraved score starts left of the staff start; the "A" was taken
        # as a piece of the bracket and the part said "llegro" (MFO overture)
        pdf = os.path.join(self.tmp.name, "tempo.pdf")
        top = make_score_pdf(pdf, extra=lambda page, tops: page.insert_text(
            (110 - 7, tops[3] - 4), "Allegro", fontsize=8))[3]
        res = pt.analyse_page(pymupdf.open(pdf)[0], 0, 400, 0, ocr=False)
        px = 400 / 72
        box = res.owner[int((top - 10) * px):int((top - 3) * px), int(100 * px):int(150 * px)]
        ink = box[box != -1]
        self.assertGreater(ink.size, 500)
        self.assertEqual(set(ink.tolist()), {3})

    def test_joins_make_one_system(self):
        # the synthetic page has two systems of three staves; "no system
        # ends after staff 3" joins them (the operator's correction)
        res = pt.analyse_page(pymupdf.open(self.vec)[0], 0, 400, 0, joins=(3,))
        self.assertEqual([len(g) for g in res.systems], [6])
        self.assertEqual(len({s.x0 for s in res.systems[0]}), 1)     # one start
        self.assertEqual({s.system for s in res.systems[0]}, {0})

    def test_a_join_that_is_no_system_end_is_ignored(self):
        res = pt.analyse_page(pymupdf.open(self.vec)[0], 0, 400, 0, joins=(2, 5, 9))
        self.assertEqual([len(g) for g in res.systems], [3, 3])

    def test_barlines_found_and_clef_zone_ignored(self):
        # synthetic score: barlines at x0+150, x0+300 and the end per staff
        k = 400 / 72.0
        for g, xs in self.res.barlines.items():
            self.assertEqual(len(xs), 3, xs)
            self.assertAlmostEqual(xs[0] / k, 110 + 170, delta=3)

    def test_no_silent_loss(self):
        self.assertEqual(self.res.gate, [])
        o = self.res.owner
        self.assertEqual(int((o == pt.OWN_NONE).sum()), o.size - self.res.ink_px)
        self.assertNotIn(pt.OWN_DISCARD, self.res.discard)

    def test_labels_and_title_from_text_layer(self):
        self.assertEqual([s.label for s in self.res.staves[:3]], ["Alto", "Tenor", "Bass"])
        self.assertEqual(self.res.title, "Test Chorale")

    def test_lyrics_belong_to_staff_above(self):
        k = 400 / 72.0
        st0 = self.res.staves[0]
        y = int((self.tops[0] + 4 * SP + 2.5 * SP - 3) * k)
        row = self.res.owner[y - 10:y + 10, int(150 * k):int(500 * k)]
        vals = row[row != pt.OWN_NONE]
        self.assertGreater(vals.size, 50)
        self.assertTrue(np.all(vals == 0), set(np.unique(vals).tolist()))
        del st0

    def test_ledger_note_and_dot_belong_to_staff_1(self):
        k = 400 / 72.0
        y = int((self.tops[0] - SP) * k)
        blk = self.res.owner[y - 12:y + 12, int(313 * k):int(321 * k)]
        vals = blk[blk != pt.OWN_NONE]
        self.assertTrue(vals.size > 0 and np.all(vals == 0))
        yd = int((self.tops[0] - 0.8 * SP) * k)
        dot = self.res.owner[yd - 6:yd + 6, int(361 * k):int(363 * k) + 1]
        self.assertTrue(np.all(dot[dot != pt.OWN_NONE] == 0))

    def test_page_number_and_title_discarded_by_class(self):
        self.assertIn(pt.D_FOOTER, self.res.discard)
        self.assertIn(pt.D_HEADER, self.res.discard)

    def test_no_music_page(self):
        p = os.path.join(self.tmp.name, "text.pdf")
        d = pymupdf.open()
        pg = d.new_page()
        pg.insert_text((72, 100), "Introduction", fontsize=20)
        d.save(p)
        r = pt.analyse_page(pymupdf.open(p)[0], 0, 200, 0, ocr=False)
        self.assertFalse(r.music)
        self.assertEqual(r.gate, [])


@needs_deps
class TestCheckPageLine(unittest.TestCase):
    """The summary line of a page: the numbers only when something is unusual."""

    def line(self, **kw):
        from types import SimpleNamespace
        from partitor import analysis
        res = SimpleNamespace(page=13, music=True, gate=[], ink_px=0, discard={}, staves=[0] * 8,
                              systems=[0, 0], sp=27.0, skew=0.0, dewarp=0.0, review=[])
        for k, v in kw.items():
            setattr(res, k, v)
        with contextlib.redirect_stdout(io.StringIO()) as out:
            analysis.check_page(res)
        pt._reset_counts()
        return out.getvalue()

    def test_a_normal_page_has_a_short_line(self):
        text = self.line()
        self.assertIn("page 14:  8 staves  2 systems", text)
        self.assertNotIn("skew", text)

    def test_an_unusual_page_keeps_the_numbers(self):
        for kw in ({"skew": 0.4}, {"dewarp": 3.0}, {"review": [1]}):
            self.assertIn("skew=", self.line(**kw), kw)


class TestSystemWindow(unittest.TestCase):
    """Ink outside a system's x-range is never a staff's: bracket pieces at
    the left, page edge at the right; dotted Mensurstriche in the gaps are
    connectors."""
    X0, X1 = 110, 560

    @classmethod
    def make_pdf(cls, folder):
        """The test page of this class (also used by other tests)."""
        pdf = os.path.join(folder, "w.pdf")
        cls._extra_pdf(pdf)
        return pdf

    @classmethod
    def _extra_pdf(cls, pdf):
        def extra(page, tops):
            t = tops[0]
            # bracket piece in staff 1 only, 4 pt left of the start
            page.draw_line((cls.X0 - 4, t), (cls.X0 - 4, t + 4 * SP), width=1.2)
            # stroke from the music into the right margin, above staff 1
            page.draw_line((cls.X1 - 30, t - 0.6 * SP), (cls.X1 + 40, t - 0.6 * SP), width=0.8)
            # dotted Mensurstrich at x0+230 in both gaps of system 1
            for a, b in zip(tops[0:2], tops[1:3]):
                yy = a + 4 * SP + 1
                while yy < b - 1:
                    page.draw_line((cls.X0 + 230, yy), (cls.X0 + 230, min(yy + 3, b - 1)),
                                   width=0.8)
                    yy += 5
        return make_score_pdf(pdf, extra=extra, lyrics=False)

    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.pdf = os.path.join(cls.tmp.name, "w.pdf")
        cls.tops = cls._extra_pdf(cls.pdf)
        cls.res = pt.analyse_page(pymupdf.open(cls.pdf)[0], 0, 400, 0)
        cls.k = 400 / 72.0

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def px(self, x, y):
        return int(round(x * self.k)), int(round(y * self.k))

    def test_bracket_piece_left_of_start(self):
        x, y = self.px(self.X0 - 4, self.tops[0] + 1.5 * SP)
        blk = self.res.owner[y - 2:y + 3, x - 4:x + 5]
        self.assertTrue(np.isin(blk, (pt.D_BRACKET, pt.D_LABEL)).any())
        self.assertFalse(((blk >= 0) & (blk < len(self.res.staves))).any())

    def test_ink_past_right_end_is_edge_and_music_part_kept(self):
        o = self.res.owner
        x, y = self.px(self.X1 + 30, self.tops[0] - 0.6 * SP)
        self.assertTrue((o[y - 3:y + 4, x - 2:x + 3] == pt.D_EDGE).any())
        x, y = self.px(self.X1 - 20, self.tops[0] - 0.6 * SP)
        self.assertTrue((o[y - 3:y + 4, x - 2:x + 3] == 0).any())

    def test_mensurstrich_counted_and_gaps_not_owned(self):
        g = self.res.staves[0].system
        self.assertEqual(len(self.res.barlines[g]), 4, self.res.barlines[g])
        self.assertEqual(len(self.res.mensur[g]), 1, self.res.mensur)
        x, _ = self.px(self.X0 + 230, 0)
        _, y0 = self.px(0, self.tops[0] + 4 * SP + 2)
        _, y1 = self.px(0, self.tops[1] - 2)
        col = self.res.owner[y0:y1, x - 4:x + 5]
        ink = col != pt.OWN_NONE
        self.assertTrue(ink.any())
        self.assertFalse(((col >= 0) & (col < len(self.res.staves)) & ink).any())

    def test_no_gate(self):
        self.assertEqual(self.res.gate, [])


@needs_deps
class TestBracketTip(unittest.TestCase):
    """The hook of the system bracket above the top staff belongs to no staff (a digit of the
    source's bar number that touched it stayed in the top part)."""

    def test_hook_above_the_top_staff_is_in_no_part(self):
        x0 = TestSystemWindow.X0

        def extra(page, tops):
            top, low = tops[0], tops[2] + 4 * SP
            page.draw_line((x0 - 6, top - 2), (x0 - 6, low), width=3)
            page.draw_line((x0 - 6, top - 2), (x0 + 3, top - 9), width=1.5)

        with tempfile.TemporaryDirectory() as tmp:
            pdf = os.path.join(tmp, "b.pdf")
            tops = make_score_pdf(pdf, extra=extra, lyrics=False)
            res = pt.analyse_page(pymupdf.open(pdf)[0], 0, 400, 0)
        k = 400 / 72.0
        x, y = int((x0 + 1) * k), int((tops[0] - 7.4) * k)
        blk = res.owner[y - 8:y + 9, x - 8:x + 9]
        self.assertTrue((blk != pt.OWN_NONE).any())
        self.assertFalse(((blk >= 0) & (blk < len(res.staves))).any())


@needs_deps
class TestDottedStart(unittest.TestCase):
    """vision.extend_starts: a faded scan has dotted line starts (0.8.1)."""
    SP, TH, LEFT = 24, 3, 150

    def page(self, solid_from):
        """One staff per entry of solid_from: dotted (40 on, 30 off) from
        LEFT, solid from that x. None: blank until x 700 (an indent)."""
        img = np.zeros((1600, 2000), bool)
        for top, sx in zip((200, 600, 1000, 1400), solid_from):
            for ln in range(5):
                y = top + ln * self.SP
                if sx is None:
                    img[y:y + self.TH, 700:1850] = True
                    continue
                img[y:y + self.TH, sx:1850] = True
                for x in range(self.LEFT, sx, 70):
                    img[y:y + self.TH, x:min(x + 40, sx)] = True
        return img

    def starts(self, img):
        staves, _ = pt.detect_staves(img, self.TH, self.SP - self.TH, 0)
        return [s.x0 for s in staves]

    def test_dotted_starts_move_to_the_page_edge(self):
        xs = self.starts(self.page([900, 600, 1100, 750]))
        self.assertEqual(len(xs), 4)
        for x in xs:
            self.assertLessEqual(abs(x - self.LEFT), self.SP, xs)

    def test_indent_keeps_its_start(self):
        xs = self.starts(self.page([900, None, 600, 750]))
        self.assertLessEqual(abs(xs[0] - self.LEFT), self.SP, xs)
        self.assertGreaterEqual(xs[1], 690, xs)

    def test_label_with_ink_in_the_spaces_keeps_the_start(self):
        # 0.8.29: a two-line label left of a staff holds ink on all 5 line
        # rows and in the spaces between them. It is not a faint line start.
        img = self.page([900, 900, 900, 900])
        top = 600                                        # the second staff
        img[top - 10:top + 4 * self.SP + 14, self.LEFT:880] = False   # solid from 900
        for x in range(200, 800, 44):
            img[top - 10:top + 4 * self.SP + 14, x:x + 14] = True
        xs = self.starts(img)
        self.assertEqual(len(xs), 4, xs)
        self.assertGreaterEqual(xs[1], 880, xs)
        for k in (0, 2, 3):
            self.assertLessEqual(abs(xs[k] - self.LEFT), self.SP, xs)

    def test_solid_page_is_unchanged(self):
        xs = self.starts(self.page([self.LEFT] * 4))
        self.assertEqual(len(set(xs)), 1, xs)          # same start for all
        self.assertLessEqual(abs(xs[0] - self.LEFT), 3, xs)


@needs_deps
class TestBentStart(unittest.TestCase):
    """vision.follow_lost_starts / follow_start: a scan curl bends the line starts off their
    rows; the start was found far right of the lines (0.59.1)."""
    SP, TH, LEFT = 24, 3, 150
    TOPS = (150, 450, 750, 1050)

    def page(self, bend=0, bend_from=350, bent=(3,), bracket=None, gap=None):
        """Four staves from LEFT to 1850. Left of bend_from each line of the staves in bent
        moves down (bend > 0) or up, to bend px at LEFT. bracket: (x0, x1) of a solid bar over
        the bent staves. gap: columns without line ink."""
        img = np.zeros((1400, 2000), bool)
        for k, top in enumerate(self.TOPS):
            b = bend if k in bent else 0
            for ln in range(5):
                y = top + ln * self.SP
                for x in range(self.LEFT, 1850):
                    if gap and gap[0] <= x < gap[1]:
                        continue
                    dy = round(b * (bend_from - x) / (bend_from - self.LEFT)) if x < bend_from else 0
                    img[y + dy:y + dy + self.TH, x] = True
            if bracket and k in bent:
                img[top - 10:top + 4 * self.SP + 10, bracket[0]:bracket[1]] = True
        return img

    def starts(self, img):
        staves, _ = pt.detect_staves(img, self.TH, self.SP - self.TH, 0)
        return [s.x0 for s in staves]

    def test_a_bent_start_is_followed_to_the_line_end(self):
        # before 0.59.1 the start came where the line left its row: x 290
        for bend in (8, -8):
            xs = self.starts(self.page(bend))
            self.assertEqual(len(xs), 4, xs)
            for x in xs:
                self.assertLessEqual(abs(x - self.LEFT), 3, (bend, xs))

    def test_a_bracket_before_the_start_is_not_followed(self):
        xs = self.starts(self.page(8, bracket=(110, 118)))
        for x in xs:
            self.assertLessEqual(abs(x - self.LEFT), 3, xs)

    def test_a_start_near_the_others_is_not_followed(self):
        # 2 sp late: align_system_start joins it; the start as found stays
        xs = self.starts(self.page(5, bend_from=200))
        self.assertGreater(xs[3], self.LEFT + 3, xs)
        self.assertLessEqual(xs[3] - self.LEFT, 4 * self.SP, xs)

    def test_straight_lines_keep_their_start(self):
        xs = self.starts(self.page())
        self.assertEqual(len(set(xs)), 1, xs)
        self.assertLessEqual(abs(xs[0] - self.LEFT), 3, xs)

    def test_a_gap_of_one_space_ends_the_follow(self):
        from partitor import vision
        sp = self.SP
        for gap, want in (((300, 340), 340), ((300, 315), self.LEFT)):
            img = self.page(gap=gap)
            raw = vision.hopen(img, max(9, 2 * sp))
            grp = [(self.TOPS[0] + ln * sp + 1.0,) for ln in range(5)]
            got = vision.follow_start(raw, grp, self.TH, float(sp), gap[1] + 1)
            self.assertLessEqual(abs(got - want), 3, (gap, got))

    def test_the_follow_stops_after_its_reach(self):
        from partitor import vision
        sp = self.SP
        raw = vision.hopen(self.page(), max(9, 2 * sp))
        grp = [(self.TOPS[0] + ln * sp + 1.0,) for ln in range(5)]
        x0 = 1500
        got = vision.follow_start(raw, grp, self.TH, float(sp), x0)
        self.assertEqual(got, int(x0 - vision.FOLLOW_MAX * sp))


@needs_deps
class TestMovementHeader(unittest.TestCase):
    """ownership.analyse_page: a movement header ("2. Laudate Pueri") over the first bar of a
    system restarts the bar numbers. The header stands after clef, key and time: up to 10 sp
    after the staff start (0.59.2: one at 6.4-7.8 sp was missed)."""
    X0 = 110

    def restarts(self, at_sp):
        with tempfile.TemporaryDirectory() as td:
            pdf = os.path.join(td, "m.pdf")

            def extra(page, tops):
                page.insert_text((self.X0 + at_sp * SP, tops[0] - 5 * SP), "2. Laudate", fontsize=14)
            make_score_pdf(pdf, systems=2, staves=3, title="", lyrics=False, extra=extra)
            res = pt.analyse_page(pymupdf.open(pdf)[0], 0, 400, 0, ocr=False)
            return sorted(res.restart)

    def test_a_header_over_the_first_bar_restarts(self):
        for at in (5, 8):
            with self.subTest(at_sp=at):
                self.assertEqual(self.restarts(at), [0])

    def test_text_far_into_the_system_is_no_header(self):
        self.assertEqual(self.restarts(14), [])


@needs_deps
class TestPageStart(unittest.TestCase):
    """ownership.align_page_starts: a system 1-4 sp right of the others takes their
    median start only over line ink (0.59.1)."""
    SP, TH = 22, 3

    def systems(self, starts):
        out = []
        for k, x in enumerate(starts):
            lines = [100.0 + 200 * k + self.SP * j for j in range(5)]
            out.append([pt.Staff(0, k, lines, x, 1800)])
        return out

    def ink(self, starts, line_from=None, bracket=None):
        img = np.zeros((1000, 2000), bool)
        for k, x in enumerate(starts):
            x_ink = x if line_from is None or k != len(starts) - 1 else line_from
            for j in range(5):
                y = 100 + 200 * k + self.SP * j
                img[y - 1:y + 2, x_ink:1800] = True
            if bracket and k == len(starts) - 1:
                y = 100 + 200 * k
                img[y - 10:y + 4 * self.SP + 10, bracket[0]:bracket[1]] = True
        return img

    def test_a_late_start_over_its_lines_takes_the_page_start(self):
        # the clef hid the short line start: the lines run from 100
        starts = [100, 102, 98, 140]
        sy = self.systems(starts)
        ownership.align_page_starts(sy, float(self.SP), self.ink(starts, line_from=100), self.TH)
        self.assertEqual(sy[3][0].x0, 100)

    def test_a_late_start_after_a_bracket_keeps_its_start(self):
        # the lines start at 140; a bracket stands at 120 (organ scan p1.s1)
        starts = [100, 102, 98, 140]
        sy = self.systems(starts)
        ownership.align_page_starts(sy, float(self.SP), self.ink(starts, bracket=(118, 126)), self.TH)
        self.assertEqual(sy[3][0].x0, 140)

    def test_an_indent_keeps_its_start(self):
        starts = [100, 102, 98, 300]
        sy = self.systems(starts)
        ownership.align_page_starts(sy, float(self.SP), self.ink(starts, line_from=100), self.TH)
        self.assertEqual(sy[3][0].x0, 300)

    def test_lines_cover(self):
        starts = [100, 102, 98, 140]
        grp = self.systems(starts)[3]
        self.assertGreaterEqual(ownership.lines_cover(self.ink(starts, line_from=100), grp, 100, 140, self.TH), 0.95)
        self.assertEqual(ownership.lines_cover(self.ink(starts), grp, 100, 140, self.TH), 0.0)
        part = ownership.lines_cover(self.ink(starts, bracket=(118, 126)), grp, 100, 140, self.TH)
        self.assertAlmostEqual(part, 8 / 40, places=2)
        self.assertEqual(ownership.lines_cover(self.ink(starts), grp, 140, 140, self.TH), 1.0)


@needs_deps
class TestSystemStart(unittest.TestCase):
    """ownership.align_system_start: common start x of one system."""

    @staticmethod
    def staves(*x0s):
        return [pt.Staff(0, i, [0.0] * 5, x, 900) for i, x in enumerate(x0s)]

    def test_near_starts_take_the_leftmost(self):
        grp = self.staves(100, 104, 98)
        ownership.align_system_start(grp, 22.0)
        self.assertEqual([s.x0 for s in grp], [98, 98, 98])

    def test_indent_keeps_its_own_start(self):
        grp = self.staves(100, 100, 100, 400)
        ownership.align_system_start(grp, 22.0)
        self.assertEqual([s.x0 for s in grp], [100, 100, 100, 400])

    def test_a_staff_lost_from_its_system_takes_the_start_through_a_barline(self):
        # staves 4 sp or more right of the system start are indents, unless
        # a solid barline at the start runs through the gap beside them
        sp, th = 22, 5
        grp = [pt.Staff(0, i, [100.0 + 200 * i + sp * j for j in range(5)], x, 900)
               for i, x in enumerate((100, 100, 100, 500))]
        ink = np.zeros((1100, 1000), bool)
        ink[:, 97:103] = True
        ownership.align_system_start(grp, float(sp), ink, th)
        self.assertEqual([s.x0 for s in grp], [100, 100, 100, 100])
        grp = [pt.Staff(0, i, [100.0 + 200 * i + sp * j for j in range(5)], x, 900)
               for i, x in enumerate((100, 100, 100, 500))]
        ownership.align_system_start(grp, float(sp), np.zeros((1100, 1000), bool), th)
        self.assertEqual([s.x0 for s in grp], [100, 100, 100, 500])       # no barline: an indent

    def test_no_staff_near_the_median(self):
        # two staves 20 sp apart: the median lies between them, so no
        # staff is within 4 sp of it. Must not raise; starts stay.
        grp = self.staves(100, 600)
        ownership.align_system_start(grp, 22.0)
        self.assertEqual([s.x0 for s in grp], [100, 600])


@needs_deps
class TestScanPath(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        vec = os.path.join(cls.tmp.name, "score.pdf")
        make_score_pdf(vec, labels=("", "", ""), title="")
        cls.scan = os.path.join(cls.tmp.name, "scan.pdf")
        rasterize(vec, cls.scan, dpi=200, angle=0.8, curve_px=9)
        cls.res = pt.analyse_page(pymupdf.open(cls.scan)[0], 0, 400, 0, ocr=False)

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def test_skew_and_bend_corrected(self):
        # deskew takes part of the 0.8 deg; band tracking (dewarp) takes the
        # rest together with the 9 px bend
        self.assertGreater(abs(self.res.skew), 0.1)
        self.assertGreater(self.res.dewarp, 3)

    def test_all_staves_found_no_gate(self):
        self.assertEqual(len(self.res.staves), 6)
        self.assertEqual(self.res.gate, [])


@needs_deps
class TestSafetyGate(unittest.TestCase):
    def test_staff_in_discard_fails(self):
        h, w = 800, 1600
        owner = np.full((h, w), pt.OWN_NONE, np.int32)
        for ln in range(5):
            owner[300 + ln * 24:303 + ln * 24, 100:1500] = pt.D_HEADER
        res = pt.PageResult(0, (h, w), 24.0, 3, 0.0, 0.0, [], [], owner,
                            ink_px=int((owner != pt.OWN_NONE).sum()))
        pt._gate_discards(res, owner != pt.OWN_NONE, 3, 24.0)
        self.assertTrue(any("staff-like lines in discarded ink" in g for g in res.gate))

    def test_unclassified_discard_fails(self):
        owner = np.full((50, 50), pt.OWN_NONE, np.int32)
        owner[10:20, 10:20] = pt.OWN_DISCARD
        res = pt.PageResult(0, (50, 50), 24.0, 3, 0.0, 0.0, [], [], owner, ink_px=100)
        pt._finish_discard(res)
        self.assertTrue(any("unclassified" in g for g in res.gate))

    def test_ink_without_owner_fails(self):
        owner = np.full((50, 50), pt.OWN_NONE, np.int32)
        res = pt.PageResult(0, (50, 50), 24.0, 3, 0.0, 0.0, [], [], owner, ink_px=10)
        pt._finish_discard(res)
        self.assertIn("ink without owner", res.gate)


@needs_deps
class TestFooterWords(unittest.TestCase):
    """is_footer_text folds accents and knows publisher and rights words of
    French, Italian, Spanish and German (0.8.0)."""

    def test_footer_words_by_language(self):
        cases = [
            "\u00c9ditions Durand", "\u00c9diteur", "Tous droits r\u00e9serv\u00e9s",
            "Edizioni Ricordi", "Casa editrice", "Tutti i diritti riservati",
            "Ediciones Musicales", "Todos los derechos reservados",
            "Alle Rechte vorbehalten", "Verlag", "Editions Peters", "EDITION PETERS",
            "\u00a9 2001", "All rights reserved - Printed in Germany", "Printed in U.S.A.",
            "E.M. Nr. 2093", "E.M, Nr, 2093", "B. & H. 1234", "BA 4567", "H.M.B. 120a",
        ]
        for txt in cases:
            with self.subTest(txt=txt):
                self.assertTrue(pt.is_footer_text(txt))

    def test_labels_and_titles_are_not_footer(self):
        for txt in ["Violoncello", "Violonc\u00e9llo", "Stampa", "Imprim\u00e9 en France",
                    "Basse continue", "Trompeten in C", "", "6 5", "Ecco", "Tremolo", "Var. 2", "Canto 120",
                    "a 2", "T.S. 65"]:
            with self.subTest(txt=txt):
                self.assertFalse(pt.is_footer_text(txt))


class TestOcrState(unittest.TestCase):
    """_TESS lives in `vision` (step M2): the other modules reach it as `vision._TESS` (rule R1)."""

    def test_state_holds_the_path_and_the_runner(self):
        # The key "warned" was never read or written; it is gone. runner and id: hooks.ocr_runner.
        self.assertEqual(set(vision._TESS), {"path", "runner", "id"})
        self.assertIsNone(vision._TESS["runner"])                 # Linux: no pack, no runner

    def test_other_modules_read_it_through_the_owner(self):
        # cmd_detect reads it (since step M6 in build); no other file has a bare name or a shim
        pkg = Path(SRC).with_name("partitor")
        self.assertIn('vision._TESS["path"]', (pkg / "build.py").read_text(encoding="utf-8"))
        for path in [Path(SRC)] + sorted(pkg.glob("*.py")):
            if path.name == "vision.py":
                continue
            text = path.read_text(encoding="utf-8")
            code = "\n".join(ln for ln in text.split("\n") if not ln.lstrip().startswith("#"))
            self.assertIsNone(re.search(r"(?<!vision\.)\b_TESS\b", code), path.name)

    def test_detect_sees_a_change_of_the_owner_state(self):
        tmp = tempfile.mkdtemp(prefix="tess-")
        self.addCleanup(shutil.rmtree, tmp, ignore_errors=True)
        pdf = os.path.join(tmp, "one.pdf")
        make_score_pdf(pdf, systems=1, staves=2, labels=("Alto", "Bass"), title="")
        out = os.path.join(tmp, "out")
        ns = argparse.Namespace(pdf=pdf, pages=None, parts="", title="", subtitle="", composer="",
                                dpi=200, out=out, page_header_sp=pt.PAGE_HEADER_SP,
                                force=True, jobs="1")
        buf = io.StringIO()
        pt._reset_counts()
        with mock.patch.dict(vision._TESS, {"path": None}), contextlib.redirect_stdout(buf):
            rc = pt.cmd_detect(ns)
        pt._reset_counts()
        self.assertEqual(rc, 0)
        self.assertIn("tesseract not found", buf.getvalue())

    def test_detect_with_a_runner_calls_it_and_does_not_warn(self):
        tmp = tempfile.mkdtemp(prefix="tess-")
        self.addCleanup(shutil.rmtree, tmp, ignore_errors=True)
        vec, pdf = os.path.join(tmp, "vector.pdf"), os.path.join(tmp, "one.pdf")
        make_score_pdf(vec, systems=1, staves=2, labels=("Alto", "Bass"), title="")
        rasterize(vec, pdf)                     # a scan: no text layer, so the labels need OCR
        ns = argparse.Namespace(pdf=pdf, pages=None, parts="", title="", subtitle="", composer="",
                                dpi=200, out=os.path.join(tmp, "out"), page_header_sp=pt.PAGE_HEADER_SP,
                                force=True, jobs="1")
        calls = []

        def runner(gray, digits):
            calls.append(digits)
            return ""
        buf = io.StringIO()
        pt._reset_counts()
        with mock.patch.dict(vision._TESS, {"path": None, "runner": runner, "id": "test 1"}), \
                contextlib.redirect_stdout(buf):
            rc = pt.cmd_detect(ns)
        pt._reset_counts()
        self.assertEqual(rc, 0)
        self.assertNotIn("tesseract not found", buf.getvalue())
        self.assertTrue(calls, "the analysis did not call the runner")

    def test_detect_warns_when_the_music_font_is_missing(self):
        tmp = tempfile.mkdtemp(prefix="fonts-")
        self.addCleanup(shutil.rmtree, tmp, ignore_errors=True)
        pdf = os.path.join(tmp, "one.pdf")
        make_score_pdf(pdf, systems=1, staves=2, labels=("Alto", "Bass"), title="")
        ns = argparse.Namespace(pdf=pdf, pages=None, parts="", title="", subtitle="", composer="",
                                dpi=200, out=os.path.join(tmp, "out"), page_header_sp=pt.PAGE_HEADER_SP,
                                force=True, jobs="1")
        empty = os.path.join(tmp, "no-fonts")
        os.mkdir(empty)
        saved = dict(pt._FONTS)
        pt._FONTS.clear()
        buf = io.StringIO()
        pt._reset_counts()
        try:
            with mock_attr(pt, "font_dirs", lambda: [Path(empty)]), contextlib.redirect_stdout(buf):
                rc = pt.cmd_detect(ns)
            warned = [w for w in pt._WARNINGS if w.startswith("fonts:")]
        finally:
            pt._FONTS.clear()
            pt._FONTS.update(saved)
            pt._reset_counts()
        self.assertEqual(rc, 0)
        self.assertEqual(len(warned), 1)
        self.assertIn("shape rules", buf.getvalue())


@needs_deps
class TestDetectParallel(unittest.TestCase):
    """detect with workers (0.4.1): the same output as one process."""

    SYSTEMS = (1, 2, 3, 2)               # systems on pages 1-4 (base shifts on every page)

    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.mkdtemp(prefix="detpar-")
        doc = pymupdf.open()
        for i, n in enumerate(cls.SYSTEMS):
            one = os.path.join(cls.tmp, f"p{i}.pdf")
            make_score_pdf(one, systems=n, staves=2, labels=("Alto", "Bass"),
                           title="Test Chorale" if i == 0 else "")
            doc.insert_pdf(pymupdf.open(one))
        cls.pdf = os.path.join(cls.tmp, "score.pdf")
        doc.save(cls.pdf)

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def tearDown(self):
        pt._reset_counts()

    def detect(self, jobs, name, pages=None):
        out = os.path.join(self.tmp, name)
        ns = argparse.Namespace(pdf=self.pdf, pages=pages, parts="", title="", subtitle="",
                                composer="", dpi=200, out=out, page_header_sp=pt.PAGE_HEADER_SP,
                                force=True, jobs=jobs)
        buf = io.StringIO()
        pt._reset_counts()
        # No terminal: on a terminal one job prints "\r  · page n" progress lines that a
        # run with workers does not (console._TTY comes from isatty() at import).
        with mock_attr(console, "_TTY", False), contextlib.redirect_stdout(buf):
            self.assertIs(console._TTY, False)                 # the fake state is in force
            rc = pt.cmd_detect(ns)
        text = buf.getvalue().replace(out, "OUT")
        text = re.sub(r"\d{4}-\d\d-\d\d \d\d:\d\d:\d\d \w+", "DATE", text)
        text = re.sub(r"\(\d+(?:\.\d)? s\)|elapsed: \d+ms", "(T)", text)
        return rc, text, Path(out)

    @staticmethod
    def files(out):
        import hashlib
        return {p.name: hashlib.sha256(p.read_bytes()).hexdigest()
                for p in sorted((out / "preview").iterdir())}

    def test_parallel_equals_sequential(self):
        rc1, text1, o1 = self.detect("1", "seq")
        rc2, text2, o2 = self.detect("2", "par")
        self.assertEqual((rc1, rc2), (0, 0))
        self.assertEqual((o1 / "layout.yaml").read_text().replace(str(o1), "OUT"),
                         (o2 / "layout.yaml").read_text().replace(str(o2), "OUT"))
        self.assertEqual(self.files(o1), self.files(o2))       # names and bytes
        notes = ("worker", "analysis took")
        self.assertFalse(any(n in text1 for n in notes))        # one job: no new text
        self.assertIn("analysing 4 page(s) with 2 worker(s)", text2)
        self.assertEqual(text1, "\n".join(l for l in text2.split("\n")
                                          if not any(n in l for n in notes)))

    def test_system_ids_follow_the_pages(self):
        _, _, out = self.detect("2", "ids")
        lay = yaml.safe_load((out / "layout.yaml").read_text())
        want = [f"p{p + 1}.s{k + 1}" for p, n in enumerate(self.SYSTEMS) for k in range(n)]
        self.assertEqual([e["id"] for e in lay["systems"]], want)
        self.assertEqual([e["geom"]["page"] for e in lay["systems"]],
                         [p + 1 for p, n in enumerate(self.SYSTEMS) for _ in range(n)])

    def test_system_base_changes_no_record(self):
        # nsys is only the base of the system index: a worker passes 0, the old
        # loop passed the systems before. Pages with 1, 2 and 3 systems.
        doc = pymupdf.open(self.pdf)
        for pno, n in enumerate(self.SYSTEMS[:3]):
            r0, rec0 = analysis.analyse_one(doc, pno, 200, 0)
            r7, rec7 = analysis.analyse_one(doc, pno, 200, 7)
            self.assertEqual(len(rec0), n)
            self.assertEqual(rec0, rec7)
            self.assertEqual([[st.system for st in g] for g in r7.systems],
                             [[7 + k] * 2 for k in range(n)])
            self.assertEqual(list(r0.barlines.values()), list(r7.barlines.values()))
            self.assertTrue(np.array_equal(
                np.where(r0.owner >= pt.OWN_HEADER_BASE, 1, r0.owner),
                np.where(r7.owner >= pt.OWN_HEADER_BASE, 1, r7.owner)))

    def test_what_a_worker_returns_is_small_and_transferable(self):
        import pickle
        doc = pymupdf.open(self.pdf)
        res, recs = analysis.analyse_one(doc, 1, 200, 0)
        item = pt.preview_page(res, recs, Path(self.tmp))
        small = pickle.dumps((recs, item, res.title, res.composer))
        self.assertEqual(pickle.loads(small), (recs, item, res.title, res.composer))
        self.assertLess(len(small), 64 * 1024)
        self.assertGreater(len(pickle.dumps(res)), 20 * len(small))   # the image stays behind

    def test_one_job_uses_no_workers(self):
        def no_fork(*a, **k):
            raise AssertionError("fork_map called with one job")
        with mock_attr(parallel, "fork_map", no_fork):
            rc, _, _ = self.detect("1", "one")
        self.assertEqual(rc, 0)

    def test_two_jobs_reach_the_pool_through_the_parallel_module(self):
        # the call assertion of the patch above: fork_map is read as parallel.fork_map,
        # so a fake in that module is called (a copy of the name would never be)
        real, calls = parallel.fork_map, []

        def spy(fn, items, jobs):
            calls.append(jobs)
            return real(fn, items, jobs)
        with mock_attr(parallel, "fork_map", spy):
            rc, _, _ = self.detect("2", "spy")
        self.assertEqual(rc, 0)
        self.assertEqual(calls, [2])

    def test_jobs_from_the_environment(self):
        old = os.environ.get("PARTITOR_JOBS")
        os.environ["PARTITOR_JOBS"] = "2"
        try:
            _, text, _ = self.detect(None, "env")
        finally:
            if old is None:
                os.environ.pop("PARTITOR_JOBS", None)
            else:
                os.environ["PARTITOR_JOBS"] = old
        self.assertIn("with 2 worker(s)", text)

    def test_die_in_a_worker_stops_detect(self):
        real = analysis.analyse_one

        def die_on_page_two(doc, pno, dpi, nsys, **kw):
            if pno == 1:
                pt._die("page 2: test failure")
            return real(doc, pno, dpi, nsys, **kw)
        out = Path(self.tmp, "die")
        with mock_attr(analysis, "analyse_one", die_on_page_two), \
                contextlib.redirect_stderr(io.StringIO()):
            with self.assertRaises(SystemExit) as cm:
                self.detect("2", "die")
        self.assertEqual(cm.exception.code, 1)
        self.assertFalse((out / "layout.yaml").exists())      # nothing half written

    def test_error_in_a_worker_names_the_page_position(self):
        real = analysis.analyse_one

        def fail_on_page_three(doc, pno, dpi, nsys, **kw):
            if pno == 2:
                raise KeyError("boom")
            return real(doc, pno, dpi, nsys, **kw)
        with mock_attr(analysis, "analyse_one", fail_on_page_three):
            with self.assertRaises(RuntimeError) as cm:
                self.detect("2", "err")
        self.assertIn("item 3 of 4", str(cm.exception))
        self.assertIn("KeyError", str(cm.exception))

    def _spy(self, log):
        """A fork-safe fake of analyse_one: it appends the page number to a file, then calls the
        real function. A counter in memory would stay in the child."""
        real = analysis.analyse_one

        def spy(doc, pno, *a, **k):
            with open(log, "a", encoding="utf-8") as fh:
                fh.write(f"{pno}\n")
            return real(doc, pno, *a, **k)
        return spy

    @staticmethod
    def _pages_seen(log):
        if not os.path.exists(log):
            return []
        with open(log, encoding="utf-8") as fh:
            return sorted(int(x) for x in fh.read().split())

    def test_analyse_one_is_held_by_the_analysis_module_only(self):
        # R1: a patched name is read as analysis.analyse_one; no other module keeps a copy
        self.assertEqual(package_holders("analyse_one"), ["partitor.analysis"])
        self.assertTrue(callable(analysis.analyse_one))

    def test_one_job_reaches_analyse_one_through_the_analysis_module(self):
        # detect with one job: iter_pages (module analysis) reads its own name
        log = os.path.join(self.tmp, "spy-one.log")
        with mock_attr(analysis, "analyse_one", self._spy(log)):
            rc, _, _ = self.detect("1", "spy-one")
        self.assertEqual(rc, 0)
        self.assertEqual(self._pages_seen(log), [0, 1, 2, 3])

    def test_detect_workers_reach_analyse_one_through_the_analysis_module(self):
        # detect with workers: the reader in the script is analysis.analyse_one (a fork sees the fake)
        log = os.path.join(self.tmp, "spy-two.log")
        with mock_attr(analysis, "analyse_one", self._spy(log)):
            rc, _, _ = self.detect("2", "spy-two")
        self.assertEqual(rc, 0)
        self.assertEqual(self._pages_seen(log), [0, 1, 2, 3])

    def test_build_reaches_analyse_one_through_the_analysis_module(self):
        item = Path(self.tmp, "2026-10-0002-c-t")
        item.mkdir()
        shutil.copy(self.pdf, item / "2026-10-0002-source.pdf")
        pt.save_item(item, {"id": "2026-10-0002", "slug": "c-t", "created": "2026-10-30"})
        log = os.path.join(self.tmp, "spy-build.log")
        old = os.environ.get("PARTITOR_JOBS")
        os.environ["PARTITOR_JOBS"] = "2"
        try:
            with contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(pt.run_detect(item, None, "T", "C D"), 0)
                with mock_attr(analysis, "analyse_one", self._spy(log)):
                    self.assertEqual(build.run_build(item), 0)
        finally:
            if old is None:
                os.environ.pop("PARTITOR_JOBS", None)
            else:
                os.environ["PARTITOR_JOBS"] = old
        self.assertEqual(self._pages_seen(log), [0, 1, 2, 3])

    def test_rest_lines_are_made_in_the_render_worker(self):
        # 0.8.87: fill_rests ran in the parent, one part after the other, before the fork
        item = Path(self.tmp, "2026-10-0003-c-t")
        item.mkdir()
        shutil.copy(self.pdf, item / "2026-10-0003-source.pdf")
        pt.save_item(item, {"id": "2026-10-0003", "slug": "c-t", "created": "2026-10-30"})
        log = os.path.join(self.tmp, "rests.log")
        real = lines.fill_rests

        def spy(items, opts):
            with open(log, "a") as f:
                f.write(f"{os.getpid()}\n")
            return real(items, opts)
        old = os.environ.get("PARTITOR_JOBS")
        os.environ["PARTITOR_JOBS"] = "2"
        try:
            with contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(pt.run_detect(item, None, "T", "C D"), 0)
                with mock_attr(lines, "fill_rests", spy):
                    self.assertEqual(build.run_build(item), 0)
        finally:
            if old is None:
                os.environ.pop("PARTITOR_JOBS", None)
            else:
                os.environ["PARTITOR_JOBS"] = old
        pids = Path(log).read_text().split()
        self.assertTrue(pids)
        self.assertNotIn(str(os.getpid()), pids)

    def test_detect_then_build_in_one_process(self):
        # `new`: detect, then (after the prompts) build, in one process
        item = Path(self.tmp, "2026-10-0001-c-t")
        item.mkdir()
        shutil.copy(self.pdf, item / "2026-10-0001-source.pdf")
        pt.save_item(item, {"id": "2026-10-0001", "slug": "c-t", "created": "2026-10-30"})
        old = os.environ.get("PARTITOR_JOBS")
        os.environ["PARTITOR_JOBS"] = "2"
        threads = cv2.getNumThreads()
        try:
            with contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(pt.run_detect(item, None, "T", "C D"), 0)
                self.assertEqual(cv2.getNumThreads(), threads)   # pool restored after the fork
                self.assertEqual(build.run_build(item), 0)
        finally:
            if old is None:
                os.environ.pop("PARTITOR_JOBS", None)
            else:
                os.environ["PARTITOR_JOBS"] = old
        self.assertTrue(list((item / "parts").glob("*.pdf")))

    def test_help_lists_jobs(self):
        env = dict(os.environ, PARTITOR_ALLOW_ROOT="1")
        r = subprocess.run([sys.executable, SRC, "detect", "--help"], capture_output=True,
                           text=True, env=env)
        self.assertEqual(r.returncode, 0)
        self.assertIn("--jobs", r.stdout)


# ── Corpus regression (PARTITOR_CORPUS) ─────────────────────────────────────
# Reference values checked by eye against the source pages, 2026-10-22.
# staves per page and system sizes; pages not listed: no music.
CORPUS = {
    "suite1.pdf": {"pages": {1: [5, 5, 5], 2: [5, 5, 5], 3: [5, 5, 5], 4: [5, 5, 5],
                             5: [5, 5], 6: [4, 4, 4], 7: [4, 4, 4]}},
    "no22.pdf": {"pages": {1: [4, 4, 4], 2: [4, 4]}},
    "cesare.pdf": {"pages": {1: [5, 5, 5], 2: [5, 5, 5], 3: [5, 5, 5], 4: [5, 5, 5]}},
    "komm.pdf": {"pages": {p: [8, 8] for p in range(1, 20)}},
    "maria.pdf": {"pages": {7: [3, 4, 3, 8]}},
    "bach.pdf": {"pages": {8: [4, 4, 4], 9: [4, 4, 4], 10: [5, 5]},
                 "nomusic": [1, 2, 3, 4, 5, 6, 7, 18, 52, 66, 67, 68, 70]},
}


CORPUS_DIR = os.environ.get("PARTITOR_CORPUS")


@needs_deps
class TestUncertainBarlines(unittest.TestCase):
    """A barline with a sign close beside it, the thin and thick final barline,
    and a page header that is no title."""

    SP = 20

    def staves(self, n=2):
        """n synthetic staves 0-999 px wide, 5 lines 2 px thick, 20 px apart."""
        ink = np.zeros((200 * n + 100, 1000), bool)
        sts = []
        for i in range(n):
            lines = [100 + 200 * i + 20 * k for k in range(5)]
            for y in lines:
                ink[y - 1:y + 1, :] = True
            sts.append(types.SimpleNamespace(x0=0, x0_found=0, x1=999, top=lines[0], bottom=lines[-1],
                                             lines=lines))
        return ink, sts

    def bar(self, ink, sts, x, w=3):
        for s in sts:
            ink[s.top - 1:s.bottom + 2, x:x + w] = True

    def detect(self, ink, sts):
        owner = np.full(ink.shape, -1, np.int32)
        for i, s in enumerate(sts):
            sub = ink[s.top - 5:s.bottom + 6]
            owner[s.top - 5:s.bottom + 6][sub] = i
        maybe = []
        bl = pt.detect_barlines(owner, np.zeros_like(ink), ink, sts, list(range(len(sts))),
                                self.SP, 2, maybe_out=maybe)
        return bl, maybe

    def test_a_sign_beside_the_barline_makes_it_uncertain(self):
        ink, sts = self.staves()
        self.bar(ink, sts, 300)
        self.bar(ink, sts, 600)
        for s in sts:                                    # the sign, right of the second
            ink[s.top:s.bottom, 609:625] = True
        bl, maybe = self.detect(ink, sts)
        self.assertEqual(len(bl), 1)
        self.assertAlmostEqual(bl[0], 301, delta=2)
        self.assertEqual(len(maybe), 1)
        self.assertAlmostEqual(maybe[0], 601, delta=2)

    def test_not_uncertain_on_only_some_staves(self):
        ink, sts = self.staves()
        self.bar(ink, sts[:1], 600)
        ink[sts[0].top:sts[0].bottom, 609:625] = True
        self.assertEqual(self.detect(ink, sts)[1], [])

    def test_final_barline(self):
        ink, sts = self.staves()
        self.assertIsNone(ownership.final_barline(ink, sts, self.SP))
        self.bar(ink, sts, 996, 4)
        self.assertIsNone(ownership.final_barline(ink, sts, self.SP))   # one line only
        ink2, _ = self.staves()
        self.bar(ink2, sts, 978, 4)                       # thin, then thick
        self.bar(ink2, sts, 988, 12)
        self.assertAlmostEqual(ownership.final_barline(ink2, sts, self.SP), 999, delta=1)

    def courtesy(self, at, end_line=False):
        ink, sts = self.staves()
        self.bar(ink, sts, at)
        if end_line:
            self.bar(ink, sts, 996, 4)
        return ownership.courtesy_barline(ink, sts, self.SP, [at + 1])

    def test_the_barline_before_a_warning_sign(self):
        self.assertEqual(self.courtesy(940), 941)           # 2.9 sp before the end

    def test_no_courtesy_barline_far_from_the_end_or_before_an_end_barline(self):
        self.assertIsNone(self.courtesy(880))               # 5.9 sp before the end
        self.assertIsNone(self.courtesy(940, end_line=True))
        ink, sts = self.staves()
        self.assertIsNone(ownership.courtesy_barline(ink, sts, self.SP, []))

    def test_a_counted_barline_is_not_replaced(self):
        ink, sts = self.staves()
        self.bar(ink, sts, 940)
        self.assertIsNone(ownership.courtesy_barline(ink, sts, self.SP, [941], [942]))
        self.assertEqual(ownership.courtesy_barline(ink, sts, self.SP, [941], [600]), 941)

    def signed(self, rows=(10, 70), width=30, gap=6, shift=0, overshoot=0, staves=2):
        """A barline at x 600 with a block beside it on each staff; shift: the
        block of the second staff stands elsewhere in its rows."""
        ink, sts = self.staves(staves)
        self.bar(ink, sts, 600)
        for i, s in enumerate(sts):
            a, b = rows
            if i and shift:
                a, b = a + shift, b + shift
            ink[s.top + a:s.top + b, 603 + gap:603 + gap + width] = True
            if overshoot:
                ink[s.top - overshoot:s.top, 600:603] = True
        return ownership.sign_barline(ink, sts, self.SP, 2, 601)

    def test_a_barline_with_the_same_sign_on_every_staff_is_certain(self):
        self.assertTrue(self.signed())

    def test_a_line_past_the_staff_is_no_signed_barline(self):
        self.assertFalse(self.signed(overshoot=14))

    def test_a_low_mark_is_no_sign(self):
        self.assertFalse(self.signed(rows=(22, 38)))              # a notehead

    def test_a_wide_or_distant_mark_is_no_sign(self):
        self.assertFalse(self.signed(width=70))
        self.assertFalse(self.signed(gap=18))

    def test_marks_that_differ_between_staves_are_no_sign(self):
        self.assertFalse(self.signed(rows=(2, 36), shift=40))

    def test_one_staff_is_never_enough(self):
        self.assertFalse(self.signed(staves=1))

    def test_running_head(self):
        self.assertTrue(ownership.running_head("7 Canzon Prima", 6))
        self.assertTrue(ownership.running_head("Canzon Prima 3", 2))
        self.assertFalse(ownership.running_head("Canzon Prima 3", 0))     # page 1: a title
        self.assertFalse(ownership.running_head("Sonata 7", 2))

    def test_a_page_number_at_the_edge_makes_a_running_head(self):
        """The printed number need not be the PDF page number."""
        self.assertTrue(ownership.running_head("7 Canzon Prima", 2, True))
        self.assertFalse(ownership.running_head("7 Canzon Prima", 2, False))
        self.assertFalse(ownership.running_head("Canzon Prima", 2, True))      # no number
        self.assertFalse(ownership.running_head("7 Canzon Prima", 0, True))    # page 1

    def test_margin_item(self):
        self.assertTrue(ownership.margin_item((50, 0, 70, 20), 1000, 10.0))    # narrow, outer edge
        self.assertFalse(ownership.margin_item((480, 0, 500, 20), 1000, 10.0))  # centred
        self.assertFalse(ownership.margin_item((20, 0, 200, 20), 1000, 10.0))   # too wide

    def test_places_count_the_bar_after_the_last_barline(self):
        res = types.SimpleNamespace(barlines={0: [200, 400]}, maybe={0: [300, 480]}, sp=20.0)
        grp = [types.SimpleNamespace(x0=0, x1=500, system=0)]
        self.assertEqual(pt.bar_places(res, grp), [[2, 50], [3, 80]])
        self.assertEqual(pt.bar_tail(res, grp), 5.0)


def _chain_reference(pending, stats, lab_owner, sp):
    """The plain loop that chain_owners replaces (first owned box in order)."""
    owned = {c: stats[c] for c in range(1, len(stats))
             if 0 <= lab_owner[c] < config.OWN_HEADER_BASE}
    changed = True
    while changed and pending:
        changed = False
        nxt = []
        for c in pending:
            x, y, cw, ch, _ = stats[c]
            hit = None
            for oc, (ox, oy, ow, oh, _) in owned.items():
                if ox - 0.5 * sp <= x + cw and x - 0.5 * sp <= ox + ow:
                    if max(oy - (y + ch), y - (oy + oh)) <= config.CHAIN_SP * sp:
                        hit = lab_owner[oc]
                        break
            if hit is not None:
                lab_owner[c] = hit
                owned[c] = stats[c]
                changed = True
            else:
                nxt.append(c)
        pending = nxt
    return pending


@needs_deps
class TestRunLengths(unittest.TestCase):
    def test_line_thickness_and_gap_of_a_staff(self):
        # 0.56.0 (P-315): the histograms are int64 counts; NodeEngineTests runs this in WebAssembly
        ink = np.zeros((200, 600), np.uint8)
        for k in range(5):
            ink[40 + 20 * k:43 + 20 * k] = 1              # lines 3 px, 17 px apart
        self.assertEqual(vision.run_lengths(ink), (3, 17))


class TestChainOwners(unittest.TestCase):
    def _case(self, rng, n, sp):
        stats = np.zeros((n, 5), np.int32)
        stats[:, 0] = rng.integers(0, 400, n)
        stats[:, 1] = rng.integers(0, 400, n)
        stats[:, 2] = rng.integers(1, 30, n)
        stats[:, 3] = rng.integers(1, 30, n)
        lab = np.full(n, config.OWN_NONE, np.int64)
        owned = rng.random(n) < 0.3
        lab[owned] = rng.integers(0, 6, int(owned.sum()))
        head = rng.random(n) < 0.05
        lab[head & ~owned] = config.OWN_HEADER_BASE + 1
        pending = [c for c in range(1, n) if lab[c] == config.OWN_NONE]
        return stats, lab, pending

    def test_same_owners_and_rest_as_the_plain_loop(self):
        rng = np.random.default_rng(7)
        for n, sp in ((40, 12.0), (300, 13.0), (600, 21.0)):
            stats, lab, pending = self._case(rng, n, sp)
            lab_a, lab_b = lab.copy(), lab.copy()
            rest_a = _chain_reference(list(pending), stats, lab_a, sp)
            rest_b = ownership.chain_owners(list(pending), stats, lab_b, sp)
            self.assertEqual(rest_a, rest_b)
            self.assertTrue(np.array_equal(lab_a, lab_b))
            self.assertGreater(int((lab_b != lab).sum()), 0, "case chains nothing")

    def test_chain_runs_through_a_row_in_later_passes(self):
        # components 1 (owned), 3, 2 in pending order: 3 needs 2, 2 needs 1
        stats = np.array([[0, 0, 0, 0, 0], [0, 0, 10, 10, 0], [12, 0, 10, 10, 0],
                          [24, 0, 10, 10, 0]], np.int32)
        lab = np.array([config.OWN_NONE, 4, config.OWN_NONE, config.OWN_NONE], np.int64)
        rest = ownership.chain_owners([3, 2], stats, lab, 12.0)
        self.assertEqual(rest, [])
        self.assertEqual(list(lab[1:]), [4, 4, 4])

    def test_no_owned_component_leaves_all_pending(self):
        stats = np.array([[0, 0, 0, 0, 0], [0, 0, 5, 5, 0]], np.int32)
        lab = np.array([config.OWN_NONE, config.OWN_NONE], np.int64)
        self.assertEqual(ownership.chain_owners([1], stats, lab, 12.0), [1])

    def title(self, joined):
        """A title of two words of 3 letters over a label of staff 0 (Biber: "Dixit Dominus" over
        "S."); joined: the label is long and lies under both words."""
        w = 60 if joined else 10
        stats = np.array([[0, 0, 0, 0, 0], [0, 40, w, 12, 0]]
                         + [[x, 26, 8, 12, 0] for x in (0, 10, 20, 38, 48, 58)], np.int32)
        lab = np.full(8, config.OWN_NONE, np.int64)
        lab[1] = 0
        before = [2, 3, 4, 5, 6, 7]
        rest = ownership.chain_owners(before, stats, lab, 12.0)
        return before, rest, stats, lab

    def test_a_title_is_not_split_by_a_label_under_one_word(self):
        before, rest, stats, lab = self.title(False)
        self.assertEqual(rest, [5, 6, 7])                       # the chaining takes the first word
        self.assertEqual(ownership.whole_titles(before, rest, stats, lab, 12.0, 90.0), before)
        self.assertEqual(list(lab[2:]), [config.OWN_NONE] * 6)

    def test_a_text_chained_as_a_whole_or_near_the_first_staff_stays(self):
        before, rest, stats, lab = self.title(True)
        self.assertEqual((rest, ownership.whole_titles(before, rest, stats, lab, 12.0, 90.0)), ([], []))
        for top in (30.0, 60.0):       # below the first staff; 2 sp above it, "mit zartem Ausdruck"
            before, rest, stats, lab = self.title(False)
            self.assertEqual(ownership.whole_titles(before, rest, stats, lab, 12.0, top), rest)
            self.assertEqual(list(lab[2:5]), [0, 0, 0])

    def test_far_component_is_not_chained(self):
        stats = np.array([[0, 0, 0, 0, 0], [0, 0, 10, 10, 0], [0, 200, 10, 10, 0]], np.int32)
        lab = np.array([config.OWN_NONE, 2, config.OWN_NONE], np.int64)
        self.assertEqual(ownership.chain_owners([2], stats, lab, 12.0), [2])
        self.assertEqual(lab[2], config.OWN_NONE)


@needs_deps
class TestAnalysePagePasses(unittest.TestCase):
    """The passes that analyse_page calls after the text rules (1.4.0): title, window, paint, names."""
    SP = 10.0

    def setUp(self):
        self.staves = [pt.Staff(0, i, [t + 10.0 * k for k in range(5)], 100, 500, system=0)
                       for i, t in enumerate((200.0, 300.0))]

    def comps(self, *boxes):
        """labels, stats of solid boxes (x, y, w, h), component 1 first"""
        labels = np.zeros((400, 600), np.int32)
        stats = np.zeros((len(boxes) + 1, 5), np.int32)
        for c, (x, y, w, h) in enumerate(boxes, 1):
            labels[y:y + h, x:x + w] = c
            stats[c] = (x, y, w, h, w * h)
        return labels, stats

    def test_page_title_and_composer(self):
        # a centred line of large letters, a small line at the right end of the staves below it
        title = [(200 + 25 * i, 40, 18, 24) for i in range(8)]
        comp = [(420 + 14 * i, 120, 10, 9) for i in range(6)]
        labels, stats = self.comps(*title, *comp)
        res = types.SimpleNamespace(title="", composer="")
        with mock.patch.object(ownership, "read_text", side_effect=["Canzon", "Riccio"]) as rd:
            at_margin = ownership._page_title(res, None, 400, labels > 0, labels, stats,
                                              [list(range(1, 9)), list(range(9, 15))], [24, 9],
                                              self.staves, self.SP, False)
        self.assertEqual((res.title, res.composer, at_margin), ("Canzon", "Riccio", False))
        self.assertEqual(rd.call_args_list[0].args[1], (200, 40, 393, 64))
        self.assertEqual(rd.call_args_list[1].args[1], (420, 120, 500, 129))

    def test_window_owners(self):
        # in the window, bracket zone, page edge, a speck past the right end
        labels, stats = self.comps((200, 210, 12, 12), (85, 210, 5, 30), (5, 210, 5, 30), (504, 215, 2, 2))
        lab = np.array([config.OWN_NONE, 0, 0, 0, 0], np.int64)
        win, letters, split = ownership._window_owners(labels, stats, lab, self.staves, [self.staves], [], [], self.SP)
        self.assertEqual(list(lab[1:]), [0, config.D_BRACKET, config.D_EDGE, config.D_EDGE])
        self.assertEqual((letters, split), ({}, []))
        self.assertLess(win[0][0], 100)
        self.assertGreater(win[0][1], 500)

    def test_paint_owners_cuts_a_connector_at_the_staves(self):
        labels, stats = self.comps((300, 200, 3, 141), (400, 210, 12, 12))
        lab = np.array([config.OWN_NONE, config.OWN_NONE, 1], np.int64)
        owner = np.full(labels.shape, config.OWN_NONE, np.int32)
        ownership._paint_owners(owner, labels > 0, labels, stats, lab, self.staves, [self.staves],
                                {0: (97.0, 510.0)}, {}, [1], self.SP, 2)
        self.assertEqual([int(owner[y, 301]) for y in (210, 270, 320)], [0, config.D_CONNECTOR, 1])
        self.assertTrue((owner[labels == 2] == 1).all())

    def test_staff_labels_reads_only_text_pieces(self):
        # four letters, and a tall bracket piece that must stay out of the OCR
        labels, stats = self.comps(*[(40 + 10 * i, 212, 7, 12) for i in range(4)], (90, 200, 4, 60))
        with mock.patch.object(ownership, "read_text", return_value="Alto") as rd:
            ownership._staff_labels(None, 400, labels, stats, {0: [1, 2, 3, 4, 5]}, self.staves, self.SP, 2, False)
        self.assertEqual([st.label for st in self.staves], ["Alto", ""])
        self.assertEqual(rd.call_args.args[1], (40, 212, 77, 224))

    def test_start_barline_is_no_ink_of_a_staff_in_the_gap(self):
        owner = np.full((400, 600), config.OWN_NONE, np.int32)
        owner[200:300, 100:102] = 0                 # staff 0 down to staff 1
        owner[250:256, 104:110] = 0                 # a lyric letter: lower than 1.5 sp
        ownership._start_barline(owner, self.staves, 2, self.SP)
        self.assertEqual([int(owner[y, 100]) for y in (220, 270)], [0, config.D_CONNECTOR])
        self.assertTrue((owner[250:256, 104:110] == 0).all())

    def numbers(self, texts, *boxes):
        labels, stats = self.comps(*boxes)
        owner = np.where(labels > 0, 0, config.OWN_NONE).astype(np.int32)
        res = types.SimpleNamespace(anchors={}, num_boxes={}, barlines={0: [250, 400]})
        with mock.patch.object(ownership, "ocr_line", side_effect=texts):
            ownership._bar_numbers(res, 0, self.staves, None, 400, owner, labels, stats, self.staves, None,
                                   self.SP, True)
        return res, owner

    def test_bar_numbers_at_the_start_and_in_the_system(self):
        res, owner = self.numbers(["12", "15", "17"], (102, 178, 8, 14), (300, 178, 8, 14), (450, 178, 8, 14))
        self.assertEqual(sorted(res.anchors[0]), [(106, 12, True), (304, 15, False)])    # 17: no 5 or 10
        self.assertEqual(res.num_boxes, {0: [(300, 178, 308, 192)]})
        self.assertEqual((int(owner[180, 104]), int(owner[180, 304])), (config.D_BARNUM, 0))

    def test_a_zero_over_a_bar_is_a_fingering_and_no_bar_number(self):
        res, _ = self.numbers(["0", "15"], (300, 178, 8, 14), (450, 178, 8, 14))      # OCR
        self.assertEqual([a[1] for a in res.anchors[0]], [15])
        labels, stats = self.comps()
        res = types.SimpleNamespace(anchors={}, num_boxes={}, barlines={0: [250, 400]})
        words = [tuple(v * 72.0 / 400 for v in (x, 178, x + 8, 192)) + (t,) for x, t in ((300, "0"), (450, "10"))]
        ownership._bar_numbers(res, 0, self.staves, None, 400, np.where(labels > 0, 0, config.OWN_NONE), labels, stats,
                               self.staves, words, self.SP, False)                      # a text layer
        self.assertEqual([a[1] for a in res.anchors[0]], [10])

    def test_a_zero_at_the_staff_start_is_a_fingering_and_stays_in_the_part(self):
        res, owner = self.numbers(["0"], (102, 178, 8, 14))                            # OCR
        self.assertEqual((res.anchors, int(owner[180, 104])), ({0: []}, 0))
        labels, stats = self.comps()
        res = types.SimpleNamespace(anchors={}, num_boxes={}, barlines={0: [250, 400]})
        words = [tuple(v * 72.0 / 400 for v in (102, 178, 110, 192)) + ("0",)]
        ownership._bar_numbers(res, 0, self.staves, None, 400, np.where(labels > 0, 0, config.OWN_NONE), labels, stats,
                               self.staves, words, self.SP, False)                      # a text layer
        self.assertEqual(res.anchors, {0: []})

    def test_repeat_signs_need_dots_and_a_thick_line(self):
        dots = [(280, t + d, 4, 4) for t in (200, 300) for d in (13, 23)]
        labels, stats = self.comps(*dots)
        lab = np.array([config.OWN_NONE, 0, 0, 1, 1], np.int64)
        for thick, want in ((5, [(0, "end")]), (1, [])):
            ink = labels > 0
            ink[200:341, 292:292 + thick] = True
            res = types.SimpleNamespace(barlines={0: [292, 480]}, mensur={}, repeats={})
            ownership._repeat_signs(res, ink, stats, lab, self.staves, [self.staves], self.SP)
            self.assertEqual(res.repeats, {0: want})


@needs_deps
class TestBracketInk(unittest.TestCase):
    """ownership.bracket_ink: the stroke of the system bracket between the cut of the system window
    and the start of the staff, with its hook, is no ink of the staff."""
    def setUp(self):
        self.sp = 20.0
        self.st = pt.Staff(0, 0, [100.0 + 20 * i for i in range(5)], 60, 400)
        self.owner = np.full((300, 420), config.OWN_NONE, np.int32)
        for y in self.st.lines:
            self.owner[int(y):int(y) + 2, 60:400] = 0
        self.owner[100:182, 60:63] = 0                       # the start barline
        self.owner[85:200, 90:120] = 0                       # a clef on the lines
        self.kept = np.zeros(self.owner.shape, bool)

    def bracket(self, y0, y1):
        self.owner[y0:y1, 44:54] = config.D_BRACKET          # the bracket, cut at column 54
        self.owner[y0:y1, 54:57] = 0

    def take(self):
        before = self.owner.copy()
        n = ownership.bracket_ink(self.owner, self.kept, self.st, 54, self.sp)
        self.assertEqual(n, int((before != self.owner).sum()))
        self.assertTrue((self.owner[before != self.owner] == config.D_BRACKET).all())
        return before != self.owner

    def test_the_stroke_and_its_hook_go_to_the_bracket_and_the_staff_stays(self):
        self.bracket(100, 182)
        for i in range(24):
            self.owner[182 + i:185 + i, 54 + i:58 + i] = 0   # a hook below the staff
        took = self.take()
        self.assertTrue(took[100:182, 54:57].all() and took[205, 78])
        self.assertFalse(took[:, 58:][:180].any())

    def test_a_bracket_joined_to_the_start_barline_of_broken_lines_stays(self):
        # Schuetz, In lectulo, p2: the lines are broken, so the start barline and the bar of a C clef are one
        # piece with the bracket
        self.owner[:, :] = config.OWN_NONE
        self.bracket(100, 182)
        self.owner[182:185, 54:63] = 0
        self.owner[100:185, 60:63] = 0
        self.assertFalse(self.take().any())                  # two strokes
        self.owner[:, 57:] = config.OWN_NONE
        self.owner[140:142, 54:80] = 0
        self.owner[100:182, 74:80] = 0
        self.assertFalse(self.take().any())                  # ends right of the staff start

    def test_ink_without_a_bracket_beside_it_stays(self):
        self.owner[100:182, 54:57] = 0
        self.assertFalse(self.take().any())

    def test_a_piece_joined_to_the_staff_a_far_piece_and_a_kept_letter_stay(self):
        self.bracket(100, 182)
        self.owner[140:142, 54:62] = 0                       # joined to the start barline
        self.assertFalse(self.take().any())
        self.owner[:, 44:60] = config.OWN_NONE
        self.bracket(215, 240)                               # farther than 1 sp below the staff
        self.assertFalse(self.take().any())
        self.owner[:, 44:60] = config.OWN_NONE
        self.bracket(100, 182)
        self.kept[150, 55] = True
        self.assertFalse(self.take().any())


@needs_deps
@unittest.skipUnless(CORPUS_DIR, "PARTITOR_CORPUS not set (slow corpus tests)")
class TestCorpus(unittest.TestCase):
    """Needs the user's own score PDFs (none ship with the repo: copyright).
    A test whose PDF is missing is skipped, not failed."""

    def need(self, *names):
        for n in names:
            if not Path(CORPUS_DIR, n).is_file():
                self.skipTest(f"{n} not in the corpus folder {CORPUS_DIR}")

    def pages(self, name, nums):
        pdf = Path(CORPUS_DIR, name)
        doc = pymupdf.open(pdf)
        for pno in nums:
            yield pt.analyse_page(doc[pno - 1], pno - 1, 400, 0)

    def test_staff_and_system_counts(self):
        found = [n for n in CORPUS if Path(CORPUS_DIR, n).is_file()]
        if not found:
            self.skipTest(f"none of {', '.join(CORPUS)} in the corpus folder {CORPUS_DIR}")
        for name in found:
            ref = CORPUS[name]
            for res in self.pages(name, sorted(ref["pages"])):
                with self.subTest(file=name, page=res.page + 1):
                    self.assertEqual([len(g) for g in res.systems], ref["pages"][res.page + 1])
                    self.assertEqual(res.gate, [])

    def test_titles_composers_and_running_heads(self):
        # title in the same size as other text (Suite 1 p1) is found with
        # its composer line; a running head (p3) is no title (no restart)
        want = {("suite1.pdf", 1): ("Banchetto Musicale", "Johann Hermann Schein"),
                ("suite1.pdf", 3): ("", ""),
                ("bach.pdf", 8): ("Wie sich ein Vat'r erbarmet", "J.S. Bach"),
                # scan page edge at the top is no title (it restarted bars)
                ("maria.pdf", 2): ("", "")}
        want = {k: v for k, v in want.items() if Path(CORPUS_DIR, k[0]).is_file()}
        if not want:
            self.skipTest("no title PDFs in the corpus folder")
        for (name, pno), (title, comp) in want.items():
            res = pt.analyse_page(pymupdf.open(Path(CORPUS_DIR, name))[pno - 1], pno - 1, 400, 0)
            with self.subTest(file=name, page=pno):
                self.assertEqual((res.title, res.composer), (title, comp))

    def test_repeats_and_bar_rules_bach(self):
        self.need("bach.pdf")
        recs = []
        for _res, r in pt.iter_pages(Path(CORPUS_DIR, "bach.pdf"), 400, [7, 8]):
            recs += r
        sy = [{"id": r["id"], "bars": r["nbars"], "widths": r["widths"],
               "repeats": r["repeats"], "anchors": [list(a[:2]) for a in r["anchors"]],
               "restart": r["restart"]} for r in recs]
        rules = pt.propose_bar_rules(sy)
        self.assertEqual((rules["pickup"], rules["split"]), (["p8.s1"], ["p8.s2:2"]))
        self.assertEqual(pt.number_bars(sy, rules)[0], [0, 7, 14, 20, 26, 32])

    def test_bar_counts_with_repeat_barlines_suite1(self):
        self.need("suite1.pdf")
        # repeat barlines the barline rules miss are inserted (p2.s1:
        # ':||' at the line end); ':||:' is one barline; counts agree with
        # the printed numbers
        recs = []
        for _res, r in pt.iter_pages(Path(CORPUS_DIR, "suite1.pdf"), 400, [0, 1, 2]):
            recs += r
        self.assertEqual([r["nbars"] for r in recs], [4, 3, 4, 3, 2, 2, 3, 5, 5])

    def test_no_music_pages_skipped_without_gate(self):
        self.need("bach.pdf")
        ref = CORPUS["bach.pdf"]
        doc = pymupdf.open(Path(CORPUS_DIR, "bach.pdf"))
        for pno in ref["nomusic"]:
            r = pt.analyse_page(doc[pno - 1], pno - 1, 200, 0, ocr=False)
            with self.subTest(page=pno):
                self.assertFalse(r.music)
                self.assertEqual(r.gate, [])

    def test_peak_memory_one_page_at_a_time(self):
        self.need("komm.pdf")
        code = ("import resource,sys;"
                f"sys.path.insert(0,{LIB!r});"
                "from partitor.cli_main import main;from partitor.analysis import iter_pages;"
                f"from pathlib import Path;[None for _ in iter_pages(Path({os.path.join(CORPUS_DIR, 'komm.pdf')!r}),400,"
                "list(range(19)))];"
                "print(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss//1024)")
        r = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertLess(int(r.stdout.strip().splitlines()[-1]), 1500)
