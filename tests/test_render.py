# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Nathan Wilkes
"""Tests for rendering, layout model, batch extras, ledger and repage.

Needs the venv packages (numpy, opencv, pymupdf, PyYAML); without them every test
is skipped. Run with the venv interpreter:

    venv/bin/python3 -m unittest -v tests/test_render.py

Shared helpers: tests/support.py.
"""
import argparse
import contextlib
import dataclasses
import io
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest import mock
from pathlib import Path

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

from support import (  # noqa: E402,F401
    LIB,
    SRC,
    build,
    cli_items,
    library,
    lines,
    make_logo_png,
    make_score_pdf,
    mock_attr,
    needs_deps,
    np,
    pt,
    pymupdf,
    render,
    yaml,
    setUpModule,
    tearDownModule,
)


@needs_deps
class TestRendering(unittest.TestCase):
    def test_header_left_of_staff_moves_right(self):
        # header text starting left of the staff start must not indent the
        # staff: the strip starts at the staff ink, the header moves right
        sp = 10.0
        owner = np.full((200, 400), pt.OWN_NONE, np.int32)
        st = pt.Staff(0, 0, [100 + 10 * k for k in range(5)], 100, 380, system=0)
        for ly in st.lines:
            owner[int(ly), 100:381] = 0
        owner[70:80, 40:90] = pt.OWN_HEADER_BASE       # "Allemande" left of x0
        res = pt.PageResult(0, owner.shape, sp, 1, 0.0, 0.0, [st], [[st]], owner)
        s = pt.make_strip(res, [0], pt.OWN_HEADER_BASE)
        self.assertEqual(s.staff_x0, 0)
        self.assertEqual(int(np.flatnonzero(s.hdr.any(axis=0)).min()), 0)

    def test_duplex_pages_shift_by_gutter(self):
        img = np.zeros((120, 600), bool)
        for k in range(5):
            img[40 + 10 * k, :] = True
        strips = [pt.Strip(img.copy(), 0, 40, 80, 10.0, np.zeros_like(img)) for _ in range(40)]
        opts = {**pt.LAYOUT_DEFAULTS, "scale": 2.0, "gap": 6.0, "gutter": 6.0}
        with tempfile.TemporaryDirectory() as d:
            out = Path(d, "p.pdf")
            n = pt.render_part("X", strips, {"title": "T"}, 400, opts, out)
            self.assertGreater(n, 3)
            doc = pymupdf.open(out)
            # 3+ pages of music: p1 is a title page (no music), the music
            # starts on p2 (verso) facing p3 (recto)
            # the title page holds no music: its only image is the logo (0.3.0-dev.40)
            self.assertEqual(len(doc[0].get_image_info()), 1)
            self.assertIn("X", doc[0].get_text())
            self.assertTrue(pt.LAST_RENDER["title_page"])
            self.assertEqual(pt.LAST_RENDER["content"], n - 1)
            xs = [min(i["bbox"][0] for i in doc[p].get_image_info()) for p in (1, 2)]
            self.assertAlmostEqual(xs[1] - xs[0], pt.mm2pt(6.0), delta=0.05)
            out2 = Path(d, "q.pdf")
            n2 = pt.render_part("X", strips, {}, 400, {**opts, "title_page": "off"}, out2)
            self.assertFalse(pt.LAST_RENDER["title_page"])
            self.assertNotEqual(pymupdf.open(out2)[0].get_image_info(), [])
            del n2

    def test_part_marks_go_to_a_listening_page_and_change_nothing(self):
        """UX5: the render tells a platform page where the multi-bar rests and the cues stand, as
        fractions of the page. Without a listener nothing is computed, and the PDF is the same."""
        img = np.zeros((120, 600), bool)
        for k in range(5):
            img[60 + 10 * k, :] = True

        def strips():
            out = [pt.Strip(img.copy(), 0, 60, 100, 10.0, np.zeros_like(img)) for _ in range(3)]
            out[1].rest_label = (300.0, "12")
            out[2].cue_boxes = [(100, 10, 250, 50)]
            out[2].cue_labels = [(100.0, 20.0, 9.0, "Alto")]
            return out
        opts = {**pt.LAYOUT_DEFAULTS, "scale": 1.0, "gap": 6.0, "logo": "off"}
        events = []
        with tempfile.TemporaryDirectory() as d:
            quiet, heard = Path(d, "quiet.pdf"), Path(d, "heard.pdf")
            pt.render_part("X", strips(), {}, 400, opts, quiet)
            self.assertEqual(events, [])
            with mock.patch.dict(pt._UI, {"event": lambda kind, data: events.append((kind, data))}):
                pt.render_part("X", strips(), {}, 400, opts, heard)
            a, b = pymupdf.open(quiet), pymupdf.open(heard)
            self.assertEqual([p.get_pixmap().samples for p in a], [p.get_pixmap().samples for p in b])
            boxes = [i["bbox"] for i in b[0].get_image_info()]
            pw, ph = b[0].rect.width, b[0].rect.height
        got = [data for kind, data in events if kind == "part_marks"]
        self.assertEqual(len(got), 1)
        self.assertEqual(got[0]["pdf"], str(heard))
        self.assertEqual(got[0]["turns"], pt.LAST_RENDER["turns"])
        rest, cue = got[0]["marks"]
        self.assertEqual((rest["kind"], rest["page"], rest["text"]), ("rest", 0, "12 bars rest"))
        self.assertEqual((cue["kind"], cue["page"], cue["text"]), ("cue", 0, "Cue: Alto"))
        k = 72.0 / 400
        x0, y0 = boxes[2][0], boxes[2][1]                  # the image of the third line
        for have, want in zip(cue["box"], ((x0 + 100 * k) / pw, (y0 + 10 * k) / ph,
                                           (x0 + 250 * k) / pw, (y0 + 50 * k) / ph)):
            self.assertAlmostEqual(have, want, places=3)
        self.assertAlmostEqual((rest["box"][0] + rest["box"][2]) / 2, (boxes[1][0] + 300 * k) / pw, places=3)
        self.assertLess(rest["box"][1], rest["box"][3])

    def test_part_marks_give_each_cue_its_own_name(self):
        """The names were taken by their place in the list: a cue without a name moved the later ones."""
        from partitor import cueplace, cues, render
        img = np.zeros((160, 900), bool)
        for k in range(5):
            img[80 + 10 * k, :] = True
        line = pt.Strip(img, 0, 80, 120, 10.0, np.zeros_like(img), bars_x=[300, 600, 890], bar_nums=[1, 2, 3])
        c = np.zeros((60, 120), bool)
        c[10:50, 5:110] = True
        cue = cues.CueImg(c, 0, 10.0, 10, (119,))
        page = pymupdf.open().new_page()

        def names(s):
            return [m["text"] for m in render.line_marks(page, s, 0, 0, 0.5)]
        a, _ = cueplace.draw_cue(line, cue, 20, 0.6, "")
        a, _ = cueplace.draw_cue(a, cue, 320, 0.6, "Alto")
        self.assertEqual(names(a), ["Cue", "Cue: Alto"])
        b, _ = cueplace.draw_cue(cueplace.draw_label(line, 20, "Canto"), cue, 320, 0.6, "Alto")
        self.assertEqual(names(b), ["Cue: Alto"])

    def _page_with_two_staves(self):
        """A page 1200 x 900 px: staff 0 at rows 100-140, staff 1 at rows 700-740, a header of
        system 0 above staff 0 and a printed bar number box on staff 0."""
        owner = np.full((1200, 900), pt.OWN_NONE, np.int32)
        st0 = pt.Staff(0, 0, [100.0 + 10 * k for k in range(5)], 50, 850, system=0)
        st1 = pt.Staff(0, 1, [700.0 + 10 * k for k in range(5)], 50, 850, system=0)
        for st in (st0, st1):
            for ly in st.lines:
                owner[int(ly), 50:851] = st.idx
        owner[90:150, 300:310] = 0                       # a stem of staff 0
        owner[60:75, 400:500] = pt.OWN_HEADER_BASE       # header text of system 0
        res = pt.PageResult(0, owner.shape, 10.0, 1, 0.0, 0.0, [st0, st1], [[st0, st1]], owner,
                            num_boxes={0: [(295, 95, 312, 105)]})
        return res

    def test_owner_boxes_one_pass(self):
        res = self._page_with_two_staves()
        boxes = pt.owner_boxes(res.owner)
        self.assertEqual(boxes[0], (90, 149, 50, 850))
        self.assertEqual(boxes[1], (700, 740, 50, 850))
        self.assertEqual(boxes[pt.OWN_HEADER_BASE], (60, 74, 400, 499))
        self.assertNotIn(pt.OWN_NONE, boxes)
        self.assertIs(pt.owner_boxes(res.owner), boxes)            # same page: kept
        self.assertIsNot(pt.owner_boxes(res.owner.copy()), boxes)  # another array: new pass

    def test_make_strip_reads_the_box_of_its_staves_only(self):
        """0.8.33: make_strip read the whole owner image once per part and system (198 s of
        a warm build of a 70-page score); it now reads the box of its own staves."""
        res = self._page_with_two_staves()
        seen = []
        real = np.isin

        def spy(a, *args, **kw):
            seen.append(a.shape)
            return real(a, *args, **kw)
        with mock.patch.object(np, "isin", spy):
            pt.make_strip(res, [1], pt.OWN_HEADER_BASE)
        self.assertTrue(seen)
        self.assertTrue(all(s[0] * s[1] < res.owner.size // 10 for s in seen), seen)

    def test_make_strip_keeps_every_pixel(self):
        res = self._page_with_two_staves()
        for idx in ([0], [1], [0, 1]):
            s = pt.make_strip(res, idx, pt.OWN_HEADER_BASE)
            own = int(np.isin(res.owner, idx).sum())
            hdr = int((res.owner == pt.OWN_HEADER_BASE).sum())
            self.assertEqual(int(s.img.sum()), own + hdr, idx)
            self.assertEqual(int(s.hdr.sum()), hdr, idx)
        s0 = pt.make_strip(res, [0], pt.OWN_HEADER_BASE)
        self.assertIsNotNone(s0.num_mask)                          # the bar number box
        # own ink of staff 0 inside the box (rows 95-105, columns 295-312, inclusive)
        self.assertEqual(int(s0.num_mask.sum()), int((res.owner[95:106, 295:313] == 0).sum()))

    def test_darker_adds_ink(self):
        owner = np.full((200, 400), pt.OWN_NONE, np.int32)
        st = pt.Staff(0, 0, [60.0 + 10 * k for k in range(5)], 20, 380, system=0)
        for k in range(5):
            owner[60 + 10 * k, 20:380] = 0
        res = pt.PageResult(0, (200, 400), 10.0, 1, 0.0, 0.0, [st], [[st]], owner)
        a = pt.make_strip(res, [0], pt.OWN_HEADER_BASE, darker=False)
        b = pt.make_strip(res, [0], pt.OWN_HEADER_BASE, darker=True)
        self.assertGreater(b.img.sum(), 2 * a.img.sum())

    def test_nested_strip_does_not_hide_ink_above(self):
        """Paper of a strip is transparent: ink of the strip above stays."""
        def strip(low_note):
            img = np.zeros((120, 600), bool)
            for k in range(5):
                img[40 + 10 * k, :] = True
            if low_note:
                img[110:118, 300:310] = True          # low note, bottom edge
            return pt.Strip(img, 0, 40, 80, 10.0, np.zeros_like(img))
        with tempfile.TemporaryDirectory() as d:
            out = Path(d) / "p.pdf"
            opts = {**pt.LAYOUT_DEFAULTS, "clearance": 0.0, "gap": 0.5}
            pt.render_part("X", [strip(True), strip(False)], {}, 400, opts, out)
            pix = pymupdf.open(out)[0].get_pixmap(dpi=400, colorspace=pymupdf.csGRAY)
            g = np.frombuffer(pix.samples, np.uint8).reshape(pix.h, pix.w)
            # the low note must still be visible as a dark blob
            self.assertGreater(int((g < 100).sum()), 0)
            pages = pt.plan_pages([strip(True), strip(False)], 400, opts, False)[0]
            self.assertEqual(len(pages), 1)
            (s1, y1), (s2, y2) = pages[0]
            k = 72.0 / 400
            self.assertLess(y2, y1 + 120 * k)        # strips do overlap (nested)
            # pixel under the low note's centre is ink
            x = int(round((pt.MARGIN + 305 * k) * 400 / 72))
            y = int(round((pt.MARGIN + pt.TITLE_BAND + y1 + 114 * k) * 400 / 72))
            self.assertLess(int(g[y - 3:y + 4, x - 3:x + 4].min()), 100)


@needs_deps
class TestStaffSize(unittest.TestCase):
    """PRINT-1: the printed staff is the size stated, also when the lines stand a half pixel off."""

    PITCH = 27.5                # px at 400 dpi; the page's whole-pixel staff space is 27

    def page_strip(self):
        owner = np.full((600, 2000), pt.OWN_NONE, np.int32)
        st = pt.Staff(0, 0, [200 + self.PITCH * k for k in range(5)], 100, 1900, system=0)
        for ly in st.lines:
            owner[int(ly), 100:1901] = 0
        res = pt.PageResult(0, (600, 2000), 27.0, 3, 0.0, 0.0, [st], [[st]], owner)
        return pt.make_strip(res, [0], pt.OWN_NONE - 1)

    def test_strip_keeps_the_measured_line_distance(self):
        self.assertAlmostEqual(self.page_strip().line_sp, self.PITCH, places=2)

    def test_printed_staff_and_plan_match_the_stated_size(self):
        strips, dpi = [self.page_strip()], 400
        opts = {**pt.LAYOUT_DEFAULTS, "max_staff_mm": 7.0}
        sc = render.fit_scale(strips, dpi, opts)
        printed = 4 * self.PITCH * sc * 25.4 / dpi
        self.assertLess(abs(printed - 7.0) / 7.0, 0.005)
        from partitor import partplan
        src = partplan.read_source(strips, opts, dpi)
        self.assertAlmostEqual(src.sp, self.PITCH, places=2)

    def test_line_distance_far_from_the_page_is_not_trusted(self):
        from partitor.strips import line_pitch_px
        st = pt.Staff(0, 0, [10, 20, 30, 40, 60], 0, 100)
        self.assertEqual(line_pitch_px([st], 10.0), 10.0)


@needs_deps
class TestLayoutModel(unittest.TestCase):
    def strip(self, low=False, sp=10.0):
        img = np.zeros((120, 600), bool)
        for k in range(5):
            img[40 + 10 * k, :] = True
        if low:
            img[110:118, 300:310] = True
        return pt.Strip(img, 0, 40, 80, sp, np.zeros_like(img))

    def test_constant_pitch_without_collisions(self):
        opts = {**pt.LAYOUT_DEFAULTS}
        p = pt.pitches([self.strip(), self.strip(), self.strip()], opts)
        self.assertEqual(p[0], p[1])
        self.assertAlmostEqual(p[0], 40 + opts["gap"] * 10)

    def test_pitch_grows_only_where_ink_collides(self):
        opts = {**pt.LAYOUT_DEFAULTS, "gap": 1.0}
        p = pt.pitches([self.strip(low=True), self.strip(), self.strip()], opts)
        self.assertGreater(p[0], p[1])
        self.assertAlmostEqual(p[1], 40 + 1.0 * 10)

    def test_last_page_never_holds_one_line(self):
        strips = [self.strip() for _ in range(40)]
        opts = {**pt.LAYOUT_DEFAULTS, "gap": 6.0, "scale": 2.0}
        # DESIGN.md §5.2 item 5: for every line count, a part of more than one
        # page ends on a page of at least MIN_LAST_LINES lines (none lost)
        multi = 0
        for k in range(1, len(strips) + 1):
            pages = pt.plan_pages(strips[:k], 400, opts, False)[0]
            self.assertEqual(sum(len(p) for p in pages), k)
            if len(pages) > 1:
                multi += 1
                self.assertGreaterEqual(len(pages[-1]), min(pt.MIN_LAST_LINES, k // len(pages)))
        self.assertGreater(multi, 0)                      # the range does reach a second page

    def test_no_greedy_packer(self):
        """0.8.91: the page packer from before the planner of 0.8.41 had no caller in the engine."""
        render = sys.modules["partitor.render"]
        self.assertFalse(hasattr(render, "pack"))
        self.assertFalse(hasattr(render, "_pack"))
        self.assertFalse(hasattr(pt, "pack"))

    def test_two_staff_part_uses_one_staff_height(self):
        img = np.zeros((300, 600), bool)
        for t in (40, 160):
            for k in range(5):
                img[t + 10 * k, :] = True
        # 60 two-staff lines force shrinking; the floor applies to one staff
        # (4 sp), not to the two staves together
        two = [pt.Strip(img.copy(), 0, 40, 200, 10.0, np.zeros_like(img)) for _ in range(60)]
        opts = {**pt.LAYOUT_DEFAULTS, "min_staff_mm": 4.5, "scale": 2.0}
        sc, _, _ = pt.choose_layout(two, 400, opts)
        mm = 40 * 72.0 / 400 * sc * 25.4 / 72.0     # 4 sp of 10 px
        self.assertLess(sc, 2.0)                     # it did shrink
        self.assertGreaterEqual(mm, 4.5 - 0.1)

    def test_turns(self):
        self.assertEqual([pt.turns(n) for n in (1, 2, 3, 4, 5)], [0, 0, 1, 1, 2])

    def test_choose_layout_prefers_fewer_turns_over_gap(self):
        strips = [self.strip() for _ in range(60)]
        opts = {**pt.LAYOUT_DEFAULTS, "min_staff_mm": 1.0}
        sc, gap, n = pt.choose_layout(strips, 400, opts)
        self.assertLessEqual(n, 2)          # fits 2 pages by a smaller gap
        self.assertLess(gap, opts["gap"])
        self.assertGreaterEqual(gap, opts["gap_min"])

    def test_page_box_duplex_spine_wider_same_width(self):
        o = {**pt.LAYOUT_DEFAULTS, "margin_side": 15.0, "gutter": 6.0}
        l1, r1, _, _ = pt.page_box(o, 0, True)       # recto: spine left
        l2, r2, _, _ = pt.page_box(o, 1, True)       # verso: spine right
        self.assertAlmostEqual(l1 - r1, pt.mm2pt(6.0))
        self.assertAlmostEqual(r2 - l2, pt.mm2pt(6.0))
        self.assertAlmostEqual(l1 + r1, l2 + r2)
        l3, r3, _, _ = pt.page_box(o, 1, False)
        self.assertAlmostEqual(l3, r3)

    def test_page_box_binding_adds_room_at_the_spine_only(self):
        o = {**pt.LAYOUT_DEFAULTS, "margin_side": 8.0, "binding": 12.7}
        l1, r1, _, _ = pt.page_box(o, 0, True)       # recto: spine left
        l2, r2, _, _ = pt.page_box(o, 1, True)       # verso: spine right
        self.assertAlmostEqual(r1, pt.mm2pt(8.0))    # outer margin as set
        self.assertAlmostEqual(l1, pt.mm2pt(8.0 + 12.7))
        self.assertAlmostEqual(l2, pt.mm2pt(8.0))
        self.assertAlmostEqual(r2, pt.mm2pt(8.0 + 12.7))
        self.assertAlmostEqual(l1 + r1, l2 + r2)     # the same text width on every page
        l3, r3, _, _ = pt.page_box(o, 0, False)      # single-sided: no spine
        self.assertAlmostEqual(l3, pt.mm2pt(8.0))
        self.assertAlmostEqual(r3, pt.mm2pt(8.0))

    def test_binding_replaces_the_gutter(self):
        o = {**pt.LAYOUT_DEFAULTS, "margin_side": 8.0, "gutter": 5.0, "binding": 12.7}
        l1, r1, _, _ = pt.page_box(o, 0, True)
        self.assertAlmostEqual(r1, pt.mm2pt(8.0))    # the gutter does not shrink the outer margin
        self.assertAlmostEqual(l1, pt.mm2pt(20.7))

    def test_without_binding_the_gutter_model_is_unchanged(self):
        o = {**pt.LAYOUT_DEFAULTS, "margin_side": 15.0, "gutter": 6.0, "binding": 0.0}
        l1, r1, _, _ = pt.page_box(o, 0, True)
        self.assertAlmostEqual(l1, pt.mm2pt(18.0))
        self.assertAlmostEqual(r1, pt.mm2pt(12.0))

    def test_usable_width_takes_the_binding_unless_duplex_is_off(self):
        o = {**pt.LAYOUT_DEFAULTS, "margin_side": 8.0, "binding": 12.7}
        pw = pt.PAPER["letter"][0]
        self.assertAlmostEqual(pt.usable_width(o, pw), pw - pt.mm2pt(2 * 8.0 + 12.7))
        self.assertAlmostEqual(pt.usable_width({**o, "duplex": "off"}, pw), pw - pt.mm2pt(16.0))
        self.assertAlmostEqual(pt.usable_width({**pt.LAYOUT_DEFAULTS}, pw), pw - pt.mm2pt(30.0))

    def test_check_margins_binding(self):
        o = {**pt.LAYOUT_DEFAULTS}
        self.assertEqual(pt.check_margins(o), "")
        self.assertIn("binding", pt.check_margins({**o, "binding": -1.0}))
        # with a binding the gutter is not used: a small side margin and the default gutter is fine
        self.assertNotEqual(pt.check_margins({**o, "margin_side": 6.0}), "")
        self.assertEqual(pt.check_margins({**o, "margin_side": 6.0, "binding": 12.7}), "")
        self.assertIn("margin_side", pt.check_margins({**o, "margin_side": 3.0, "binding": 12.7}))

    def test_duplex_auto_over_two_pages(self):
        o = {**pt.LAYOUT_DEFAULTS}
        self.assertEqual([pt.is_duplex(o, n) for n in (1, 2, 3)], [False, False, True])
        self.assertTrue(pt.is_duplex({**o, "duplex": "on"}, 1))
        self.assertFalse(pt.is_duplex({**o, "duplex": "off"}, 4))

    def test_check_margins(self):
        o = {**pt.LAYOUT_DEFAULTS}
        self.assertEqual(pt.check_margins(o), "")
        self.assertIn("outer margin", pt.check_margins({**o, "gutter": 22.0}))
        self.assertIn("margin_top", pt.check_margins({**o, "margin_top": 2.0}))
        self.assertIn("duplex", pt.check_margins({**o, "duplex": "yes"}))

    def test_bar_mark_clears_clef_and_keeps_raise(self):
        s = self.strip()                     # staff top row 40, sp 10
        s.bar_no = 12
        base, top, wpx = pt.bar_mark(s)
        self.assertAlmostEqual(base, 40 - 1.0 * 10)       # bar_raise only
        self.assertGreater(wpx, 0)
        s.img[20:90, 0:15] = True            # clef reaching 2 sp above the staff
        base, top, _ = pt.bar_mark(s)
        self.assertLessEqual(base, 20 - pt.BAR_CLEAR_SP * 10 + 1e-9)
        self.assertLess(top, base)
        s.bar_raise = 3.0
        self.assertLessEqual(pt.bar_mark(s)[0], 40 - 30 + 1e-9)

    def test_bar_number_space_reserved_in_pitch(self):
        a, b = self.strip(), self.strip()
        b.img[20:90, 0:15] = True            # tall clef on the next line
        b.bar_no = 7
        b.bar_size = 4.0
        opts = {**pt.LAYOUT_DEFAULTS, "gap": 1.0}
        p_num = pt.pitches([a, b], opts)[0]
        b.bar_no = None
        b._prof = None
        p_none = pt.pitches([a, b], opts)[0]
        self.assertGreater(p_num, p_none)

    def test_refine_start_skips_bracket_gap(self):
        raw = np.zeros((200, 400), bool)
        grp = [(50.0 + 10 * k, 0, 0) for k in range(5)]
        for g in grp:
            raw[int(g[0]), 130:390] = True      # lines start at 130
        self.assertEqual(pt.refine_start(raw, grp, 1, 10.0, 115), 130)
        self.assertEqual(pt.refine_start(raw, grp, 1, 10.0, 60), 60)   # none within 2.5 sp


@needs_deps
class TestBatchExtras(unittest.TestCase):
    """Groups, parts not extracted, fonts, title-page rule, staff ceiling."""

    def test_group_ops(self):
        data = {"parts": ["S", "A", "T1", "T2", "Org"]}
        self.assertEqual(pt.apply_group_op(data, "Trbs=4,3"), "")
        self.assertEqual(data["groups"], {"Trbs": ["T1", "T2"]})       # score order
        for bad in ("Trbs", "=1", "X=9", "S=1,2", "X=a", "Nope="):
            with self.subTest(bad=bad):
                self.assertNotEqual(pt.apply_group_op(data, bad), "")
        self.assertEqual(pt.apply_group_op(data, "Trbs="), "")
        self.assertNotIn("groups", data)

    def strips(self, n):
        img = np.zeros((120, 600), bool)
        for k in range(5):
            img[40 + 10 * k, :] = True
        return [pt.Strip(img.copy(), 0, 40, 80, 10.0, np.zeros_like(img)) for _ in range(n)]

    def test_two_pages_of_music_get_no_title_page(self):
        opts = {**pt.LAYOUT_DEFAULTS, "scale": 2.0, "gap": 6.0}
        n1 = len(pt.plan_pages(self.strips(1), 400, opts, False)[0])
        per = 1
        while len(pt.plan_pages(self.strips(per + 1), 400, opts, False)[0]) == n1:
            per += 1
        with tempfile.TemporaryDirectory() as d:
            n = pt.render_part("X", self.strips(per + 1), {"title": "T"}, 400, opts,
                               Path(d, "p.pdf"))
        self.assertEqual(n, 2)
        self.assertFalse(pt.LAST_RENDER["title_page"])

    def test_planner_keeps_three_lines_on_the_last_page_with_the_same_page_count(self):
        """0.8.41: one planner (turnplan) for every part. The old plan_pages added SHORT_LAST after
        its search and gave [17, 1] for 18 lines and [17, 18, 1] for 36 (§5.2 rule 5 broken)."""
        for dup in ("auto", "off"):
            opts = {**pt.LAYOUT_DEFAULTS, "scale": 2.0, "gap": 6.0, "logo": "off", "duplex": dup}
            for n, npages in ((18, 2), (19, 2), (36, 3), (37, 3)):
                with self.subTest(duplex=dup, n=n):
                    pages, _ = pt.plan_pages(self.strips(n), 400, opts, False)
                    self.assertEqual(len(pages), npages)
                    self.assertGreaterEqual(len(pages[-1]), pt.MIN_LAST_LINES)
                    self.assertEqual(sum(len(p) for p in pages), n)

    def test_a_two_page_part_has_a_turn_only_when_printed_double_sided(self):
        """0.8.42 (§5.1): 1-2 pages print single-sided and lie side by side; `duplex: on` keeps the turn."""
        opts = {**pt.LAYOUT_DEFAULTS, "scale": 2.0, "gap": 6.0, "logo": "off"}
        for dup, want in (("auto", 0), ("off", 0), ("on", 1)):
            with self.subTest(duplex=dup):
                o = {**opts, "duplex": dup}
                pages, bad = pt.plan_pages(self.strips(24), 400, o, False)
                self.assertEqual(len(pages), 2)
                self.assertEqual(bad, want)
                self.assertEqual(len(pt.turn_list(self.strips(24), pages, False, o)), want)
                with tempfile.TemporaryDirectory() as d:
                    pt.render_part("X", self.strips(24), {"title": "T"}, 400, o, Path(d, "p.pdf"))
                self.assertEqual(len(pt.LAST_RENDER["turns"]), want)

    def _logo_boxes(self, page):
        """Bounding boxes of the logo images on a page (found by aspect ratio)."""
        path = pt.logo_path()
        pix = pymupdf.Pixmap(str(path))
        asp = pix.width / pix.height
        return [pymupdf.Rect(i["bbox"]) for i in page.get_image_info()
                if abs(i["width"] / i["height"] - asp) < 0.01]

    def _render(self, n_strips, **kw):
        opts = {**pt.LAYOUT_DEFAULTS, "scale": 2.0, "gap": 6.0, **kw.pop("opts", {})}
        with tempfile.TemporaryDirectory() as d:
            out = Path(d, "p.pdf")
            pt.LAST_RENDER.clear()
            n = pt.render_part("X", self.strips(n_strips), {"title": "T", **kw}, 400, opts, out)
            doc = pymupdf.open(out)
            boxes = [self._logo_boxes(p) for p in doc]
            size = (doc[0].rect.width, doc[0].rect.height)
        return n, boxes, size

    def test_logo_on_title_page_centred_low_and_on_back_page_centred(self):
        n, boxes, (pw, ph) = self._render(40)
        self.assertTrue(pt.LAST_RENDER["title_page"])
        self.assertEqual([len(b) for b in boxes], [1] + [0] * (n - 2) + [1])
        t, b = boxes[0][0], boxes[-1][0]
        opts = {**pt.LAYOUT_DEFAULTS, "scale": 2.0, "gap": 6.0}
        c0 = lambda pi: (lambda ml, mr, *_: (ml + pw - mr) / 2)(*pt.page_box(opts, pi, True))
        self.assertAlmostEqual((t.x0 + t.x1) / 2, c0(0), delta=1.0)    # centred on the text block
        self.assertGreater((t.y0 + t.y1) / 2, ph * 0.65)                # towards the bottom
        self.assertLess(t.y1, ph - 40.0)
        self.assertAlmostEqual((b.x0 + b.x1) / 2, c0(n - 1), delta=1.0)   # centred, as the folio
        self.assertLessEqual(b.height, pt.LOGO_LAST_H + 0.1)            # not too big

    def test_logo_not_on_page_1_band_and_sits_above_the_folio(self):
        opts = {**pt.LAYOUT_DEFAULTS, "scale": 2.0, "gap": 6.0}
        per = 1
        while len(pt.plan_pages(self.strips(per + 1), 400, opts, False)[0]) == 1:
            per += 1
        n, boxes, _ = self._render(per + 1)
        self.assertEqual(n, 2)
        self.assertEqual([len(b) for b in boxes], [0, 1])               # no logo in the title band
        with tempfile.TemporaryDirectory() as d:
            out = Path(d, "p.pdf")
            pt.render_part("X", self.strips(per + 1), {"title": "T"}, 400, opts, out)
            page = pymupdf.open(out)[1]
            folio = [w for w in page.get_text("words") if "/" in w[4]][0]
            logo = self._logo_boxes(page)[0]
            self.assertLessEqual(logo.y1, folio[1])                     # above the page number
            self.assertGreater(logo.y1, folio[1] - 16.0)                # and close to it

    def test_one_page_part_has_the_logo_on_its_only_page_once(self):
        n, boxes, _ = self._render(1)
        self.assertEqual((n, [len(b) for b in boxes]), (1, [1]))

    def _render_quiet(self, n_strips=40):
        with contextlib.redirect_stdout(io.StringIO()) as buf:
            with tempfile.TemporaryDirectory() as d:
                n = pt.render_part("X", self.strips(n_strips), {"title": "T"}, 400,
                                   {**pt.LAYOUT_DEFAULTS, "scale": 2.0, "gap": 6.0},
                                   Path(d, "p.pdf"))
                doc = pymupdf.open(Path(d, "p.pdf"))
                images = sum(len(p.get_image_info()) for p in doc)
                texts = [p.get_text() for p in doc]
        return n, images, buf.getvalue(), texts

    def test_logo_off(self):
        _, boxes, _ = self._render(40, opts={"logo": "off"})
        self.assertEqual(sum(len(b) for b in boxes), 0)

    def test_no_logo_configured_is_silent_and_keeps_no_room(self):
        old = os.environ.pop("PARTITOR_LOGO")
        try:
            pt._LOGO_WARNED.clear()
            self.assertIsNone(pt.logo_path())
            self.assertFalse(pt.logo_wanted({}))
            n, _, out, _ = self._render_quiet()
            self.assertEqual(out.count("logo:"), 0)                      # no warning
            opts = {**pt.LAYOUT_DEFAULTS, "scale": 2.0, "gap": 6.0}
            for k in range(30, 60):                                      # same plan as logo off
                a, _ = pt.plan_pages(self.strips(k), 400, opts, False)
                b, _ = pt.plan_pages(self.strips(k), 400, {**opts, "logo": "off"}, False)
                self.assertEqual(len(a), len(b))
        finally:
            os.environ["PARTITOR_LOGO"] = old

    def test_logo_configured_but_missing_warns_once(self):
        old = os.environ["PARTITOR_LOGO"]
        os.environ["PARTITOR_LOGO"] = old + ".missing"
        try:
            pt._LOGO_WARNED.clear()
            n, images, out, _ = self._render_quiet()
        finally:
            os.environ["PARTITOR_LOGO"] = old
        self.assertGreaterEqual(n, 3)                                    # no logo, no failure
        self.assertEqual(out.count("logo:"), 1)                          # one warning only
        self.assertIn(".missing", out)

    def test_logo_path_is_the_env_file(self):
        self.assertEqual(pt.logo_path(), Path(os.environ["PARTITOR_LOGO"]))
        self.assertTrue(pt.logo_wanted({}))
        self.assertFalse(pt.logo_wanted({"logo": "off"}))

    def test_logo_set_key(self):
        self.assertEqual(pt.LAYOUT_DEFAULTS["logo"], "on")
        self.assertIn("logo", pt.SET_KEYS)

    def test_logo_stays_inside_the_margins(self):
        n, boxes, (pw, ph) = self._render(40)
        for r in (boxes[0][0], boxes[-1][0]):
            self.assertGreaterEqual(r.x0, 14.0)                         # printer edge (5 mm)
            self.assertLessEqual(r.x1, pw - 14.0)
            self.assertLessEqual(r.y1, ph - 14.0)

    def test_last_page_room_for_the_logo_is_planned(self):
        # a last page that the logo would not fit under costs LOGO_COST, so the
        # page breaks move lines forward when that saves the room
        opts = {**pt.LAYOUT_DEFAULTS, "scale": 2.0, "gap": 6.0}
        _, ph = pt.PAPER["letter"]
        self.assertGreater(pt.logo_room(ph, 42.5), 0.0)
        for n in range(30, 60):
            pages, _ = pt.plan_pages(self.strips(n), 400, opts, False)
            pages_off, _ = pt.plan_pages(self.strips(n), 400, {**opts, "logo": "off"}, False)
            self.assertLessEqual(len(pages), len(pages_off) + 1)

    def test_fonts_embedded(self):
        if not any(Path(f, "EBGaramond-Regular.ttf").is_file() for f in pt.font_dirs()):
            self.skipTest("EB Garamond not installed")
        with tempfile.TemporaryDirectory() as d:
            out = Path(d, "p.pdf")
            pt.render_part("Alto", self.strips(3), {"title": "T", "composer": "C"}, 400,
                           {**pt.LAYOUT_DEFAULTS}, out)
            names = {f[3] for f in pymupdf.open(out)[0].get_fonts()}
        self.assertTrue(any("Garamond" in n for n in names), names)

    def test_bar_number_and_rehearsal_letter_are_set_in_source_sans(self):
        # 0.8.73: an upright sans, not Garamond italic / SemiBold, for the two small marks
        if pt.missing_fonts():
            self.skipTest("fonts not installed")
        s = dataclasses.replace(self.strips(1)[0], bar_no=12, marks=[(0, "A")])
        with tempfile.TemporaryDirectory() as d:
            out = Path(d, "p.pdf")
            pt.render_part("Alto", [s], {"title": "T", "composer": "C"}, 400,
                           {**pt.LAYOUT_DEFAULTS}, out)
            spans = [(sp["text"].strip(), sp["font"])
                     for pg in pymupdf.open(out) for b in pg.get_text("dict")["blocks"]
                     for ln in b.get("lines", []) for sp in ln["spans"]]
        font_of = dict(spans)
        self.assertIn("SourceSans3-Medium", font_of.get("12", ""), spans)
        self.assertIn("SourceSans3-Semibold", font_of.get("A", ""), spans)

    def test_default_staff_ceiling(self):
        opts = {**pt.LAYOUT_DEFAULTS}
        self.assertIsNone(opts["scale"])
        sc = pt.fit_scale(self.strips(1), 400, opts)     # short line: width allows more
        mm = 40 * 72.0 / 400 * sc * 25.4 / 72.0
        self.assertAlmostEqual(mm, opts["max_staff_mm"], delta=0.05)

    def test_build_skips_part_and_prints_group(self):
        with tempfile.TemporaryDirectory() as d:
            pdf = os.path.join(d, "s.pdf")
            make_score_pdf(pdf)
            env = dict(os.environ, PARTITOR_ALLOW_ROOT="1")
            run = lambda *a: subprocess.run([sys.executable, SRC, *a], capture_output=True,
                                            text=True, env=env)
            r = run("detect", pdf, "--dpi", "300")
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
            lp = Path(d, "s.partitor", "layout.yaml")
            lay = yaml.safe_load(lp.read_text())
            lay["skip"] = ["Alto"]
            lay["groups"] = {"Low": ["Tenor", "Bass"]}
            lp.write_text(yaml.safe_dump(lay, sort_keys=False))
            r = run("build", pdf, "--large", "off")
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
            self.assertIn("not extracted", r.stdout)
            parts = sorted(p.name for p in Path(d, "s.partitor", "parts").iterdir())
            self.assertEqual(parts, ["02-Tenor.pdf", "03-Bass.pdf", "04-Low.pdf"])
            doc = pymupdf.open(Path(d, "s.partitor", "parts", "04-Low.pdf"))
            self.assertIn("Tenor", doc[0].get_text())          # members line
            self.assertTrue(doc[0].get_drawings())              # bracket


    def test_build_group_labels(self):
        # CL-2: the key of a group reaches the build; `all` (and no key) print the names as before
        with tempfile.TemporaryDirectory() as d:
            pdf = os.path.join(d, "s.pdf")
            make_score_pdf(pdf)
            env = dict(os.environ, PARTITOR_ALLOW_ROOT="1")
            run = lambda *a: subprocess.run([sys.executable, SRC, *a], capture_output=True,
                                            text=True, env=env)
            self.assertEqual(run("detect", pdf, "--dpi", "300").returncode, 0)
            lp = Path(d, "s.partitor", "layout.yaml")
            lay = yaml.safe_load(lp.read_text())
            lay["groups"] = {"Low": ["Tenor", "Bass"]}
            text = {}
            for mode in (None, "all", "first", "none"):
                lay["layout"] = {pt.PART_LAYOUT_KEY: {"Low": {"group_labels": mode}} if mode else {}}
                lp.write_text(yaml.safe_dump(lay, sort_keys=False))
                r = run("build", pdf, "--large", "off")
                self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
                text[mode] = pymupdf.open(next(Path(d, "s.partitor", "parts").glob("*Low.pdf")))[0].get_text()
            self.assertEqual(text[None], text["all"])
            self.assertIn("Ten.", text["all"])                  # the short form on a later system
            self.assertNotIn("Ten.", text["first"])
            self.assertNotIn("\nBass\n", text["none"])


    def test_long_strip(self):
        # P-057: `strip: on`: no turn, no title page, the order mark and the tape marks, the assembly text
        opts = {**pt.LAYOUT_DEFAULTS, "scale": 2.0, "gap": 6.0}
        with tempfile.TemporaryDirectory() as d:
            off, on = Path(d, "off.pdf"), Path(d, "on.pdf")
            self.assertEqual(pt.LAYOUT_DEFAULTS["strip"], "off")
            pt.render_part("X", self.strips(40), {"title": "T"}, 400, opts, off)
            pt.render_part("X", self.strips(40), {"title": "T"}, 400, {**opts, "strip": "off"}, Path(d, "off2.pdf"))
            a, b = pymupdf.open(off), pymupdf.open(Path(d, "off2.pdf"))      # the key missing = off: the same pages
            self.assertEqual([p.read_contents() for p in a], [p.read_contents() for p in b])
            n = pt.render_part("X", self.strips(40), {"title": "T"}, 400, {**opts, "strip": "on"}, on)
            self.assertEqual(pt.LAST_RENDER["turns"], [])
            self.assertFalse(pt.LAST_RENDER["title_page"])
            doc = pymupdf.open(on)
            self.assertEqual(len(doc), n)
            self.assertGreaterEqual(n, 3)
            for i, page in enumerate(doc):
                txt = page.get_text()
                self.assertIn(f"{i + 1}/{n}", txt)                              # the order mark
                self.assertEqual("tape here" in txt, i < n - 1)               # not on the last page
                pw = page.rect.width
                dots = [d_ for d_ in page.get_drawings() if d_.get("dashes") and d_.get("dashes") != "[] 0"]
                self.assertEqual(len(dots) > 0, i < n - 1)
                for d_ in dots:                                               # 2 mm in from the right edge
                    self.assertAlmostEqual(d_["rect"].x0, pw - 2.0 * 72.0 / 25.4, delta=1.0)
            note = Path(d, "on-assemble.txt").read_text()
            self.assertIn("tape", note)
            self.assertIn(f"{n} pages", note)
            self.assertEqual(pt.LAST_RENDER["assemble"], "on-assemble.txt")
            self.assertFalse(Path(d, "off-assemble.txt").exists())
            # no turn is planned: the choice of size does not rank by turns, and the page turns of the build are none
            sc, g, np_ = pt.choose_layout(self.strips(40), 400, {**opts, "scale": None, "strip": "on"})
            self.assertEqual(pt.layout_turns(self.strips(40), 400, {**opts, "strip": "on"})[1], (0, 0))
            self.assertEqual(pt.turn_list(self.strips(40), [[], [], []], False, {**opts, "strip": "on"}), [])
            self.assertGreater(np_, 0)
            self.assertFalse(pt.folds_wanted({**opts, "strip": "on", "foldouts": "on"}))


@needs_deps
class TestLedger(unittest.TestCase):
    """Paper ledger: 17 x 11 in landscape (0.3.0-dev.35)."""

    def wide(self, n=1, px=4000):
        img = np.zeros((120, px), bool)
        for k in range(5):
            img[40 + 10 * k, :] = True
        return [pt.Strip(img.copy(), 0, 40, 80, 10.0, np.zeros_like(img)) for _ in range(n)]

    def test_table_and_set_key(self):
        self.assertEqual(pt.PAPER["ledger"], (1224.0, 792.0))
        data = {"title": "A", "layout": {}}
        pt.apply_set(data, ["paper=ledger"])
        self.assertEqual(data["layout"]["paper"], "ledger")
        with self.assertRaises(ValueError):
            pt.apply_set(data, ["paper=a3"])
        from partitor.library import SET_KEYS
        self.assertEqual(SET_KEYS["paper"][1], ("letter", "a4", "ledger"))     # menu l offers these

    def test_paper_is_a_per_part_key(self):
        """0.8.4: one part on Letter while the item is on ledger, and the other way round."""
        data = {"parts": ["Canto"], "layout": {"paper": "ledger"}}
        pt.apply_set(data, ["Canto:paper=letter"])
        self.assertEqual(pt.part_layout(data, "Canto")["paper"], "letter")
        self.assertEqual(pt.part_layout(data, None)["paper"], "ledger")
        with self.assertRaises(ValueError):
            pt.apply_set(data, ["Canto:paper=a3"])

    def test_width_fit_is_the_page_width_ratio(self):
        # a line 720 pt wide: Letter holds 527 pt, ledger 1139 pt (margins 15 mm)
        s = self.wide()
        lt = pt.fit_scale(s, 400, {**pt.LAYOUT_DEFAULTS})
        lg = pt.fit_scale(s, 400, {**pt.LAYOUT_DEFAULTS, "paper": "ledger"})
        usable = lambda w: w - 2 * pt.mm2pt(15.0)
        self.assertAlmostEqual(lg / lt, usable(1224.0) / usable(612.0), places=6)

    def test_max_staff_cap_binds_on_a_short_line(self):
        sc = pt.fit_scale(self.wide(px=600), 400, {**pt.LAYOUT_DEFAULTS, "paper": "ledger"})
        mm = 40 * 72.0 / 400 * sc * 25.4 / 72.0
        self.assertAlmostEqual(mm, 8.0, delta=0.01)

    def test_lines_per_page_fall_with_the_larger_staff(self):
        opts = {**pt.LAYOUT_DEFAULTS, "paper": "ledger", "gap": 6.0}
        strips = self.wide(60)
        o_lt = {**pt.LAYOUT_DEFAULTS, "gap": 6.0}
        n_lt = len(pt.plan_pages(strips, 400, {**o_lt, "scale": pt.fit_scale(strips, 400, o_lt)},
                                 False)[0])
        n_lg = len(pt.plan_pages(strips, 400, {**opts, "scale": pt.fit_scale(strips, 400, opts)},
                                 False)[0])
        self.assertGreater(n_lg, n_lt)

    def test_render_geometry_and_footer_on_a_landscape_page(self):
        strips = self.wide(80, px=3000)
        opts = {**pt.LAYOUT_DEFAULTS, "paper": "ledger", "gap": 6.0, "duplex": "on",
                "scale": pt.fit_scale(self.wide(1, px=3000), 400,
                                      {**pt.LAYOUT_DEFAULTS, "paper": "ledger"})}
        with tempfile.TemporaryDirectory() as d:
            out = Path(d, "p.pdf")
            n = pt.render_part("Alto", strips, {"title": "T", "composer": "C D",
                                                "composer_short": "D"}, 400, opts, out)
            doc = pymupdf.open(out)
            self.assertEqual(len(doc), n)
            self.assertGreater(n, 2)
            ml0, mr0, _, mb = pt.page_box(opts, 0, True)
            for i, page in enumerate(doc):
                self.assertEqual((page.rect.width, page.rect.height), (1224.0, 792.0))
                ml, mr, _, _ = pt.page_box(opts, i, True)
                pix = page.get_pixmap(dpi=72)
                ink = np.frombuffer(pix.samples, np.uint8).reshape(pix.height, pix.width, -1)[..., 0] < 128
                cols = np.where(ink.any(axis=0))[0]
                if i == 0:
                    continue                                    # title page: text only
                self.assertGreaterEqual(cols.min(), int(ml) - 1)    # the spine side margin
                self.assertLessEqual(cols.max(), int(1224 - mr) + 1)
                words = [w for w in page.get_text("words") if "/" in w[4]]
                self.assertEqual(len(words), 1)                 # the folio "n/N"
                cx = (words[0][0] + words[0][2]) / 2
                self.assertAlmostEqual(cx, (ml + 1224 - mr) / 2, delta=2.0)
                self.assertGreater(words[0][3], 792 - mb)       # in the bottom margin
            # recto head at the outer (right) side, verso at the left
            head2 = [w for w in doc[2].get_text("words") if w[4] == "T"][0]
            head1 = [w for w in doc[1].get_text("words") if w[4] == "T"][0]
            self.assertGreater(head2[0], 612)
            self.assertLess(head1[0], 612)

    def test_expand_steps_the_gap_on_ledger_and_on_small_letter_print(self):
        """0.39.0: the small-print offer is gone; expand gives a wider gap in both cases."""
        rec = lambda mm, w: {"part": "A", "pages": 5, "content_pages": 5, "staff_mm": mm,
                             "staff_max_mm": mm, "width_mm": w}
        for lay, r in (({"paper": "ledger"}, rec(8.0, 8.0)), ({}, rec(3.7, 3.7))):
            with self.subTest(lay=lay):
                data = {"layout": {**lay, "gap": 10.0}, "built": {"parts": [r]}}
                self.assertEqual(pt.step_size(data, True)[0], ["gap=11.0"])

    def test_build_ledger_has_no_large_copy_and_workers_match(self):
        with tempfile.TemporaryDirectory() as d:
            pdf = os.path.join(d, "s.pdf")
            make_score_pdf(pdf)
            env = dict(os.environ, PARTITOR_ALLOW_ROOT="1")
            run = lambda *a: subprocess.run([sys.executable, SRC, *a], capture_output=True,
                                            text=True, env=env)
            r = run("detect", pdf, "--dpi", "300")
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
            pages = {}
            for jobs in ("1", "2"):
                out = Path(d, "s.partitor")
                r = run("build", pdf, "--paper", "ledger", "--jobs", jobs)
                self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
                self.assertIn("large copy: skipped (paper ledger is already 11x17)", r.stdout)
                names = sorted(p.name for p in Path(out, "parts").iterdir())
                self.assertEqual(names, ["01-Alto.pdf", "02-Tenor.pdf", "03-Bass.pdf"])
                doc = pymupdf.open(Path(out, "parts", "01-Alto.pdf"))
                self.assertEqual((doc[0].rect.width, doc[0].rect.height), (1224.0, 792.0))
                pages[jobs] = doc[0].get_pixmap(dpi=72).samples
            self.assertEqual(pages["1"], pages["2"])             # serial = workers
            r = run("build", pdf, "--paper", "letter")
            self.assertNotIn("large copy: skipped", r.stdout)
            self.assertTrue(Path(d, "s.partitor", "parts", "01-Alto-11x17.pdf").is_file())


@needs_deps
class TestGuideLabels(unittest.TestCase):
    """PRINT-2 (0.61.5): the labels of a flap page and a fold-out sheet stand 5 mm or more
    inside the page; a printer leaves about 5 mm at each edge blank (before: 1 to 2 mm)."""

    def spans(self, page):
        return [sp["bbox"] for b in page.get_text("dict")["blocks"] for ln in b.get("lines", [])
                for sp in ln["spans"] if sp["text"].strip()]

    def assert_inside(self, page):
        w, h = page.rect.width, page.rect.height
        edge = 5.0 * 72 / 25.4 - 0.5
        for x0, y0, x1, y1 in self.spans(page):
            self.assertGreaterEqual(min(x0, y0, w - x1, h - y1), edge, (x0, y0, x1, y1))

    def test_flap_labels_stay_inside_the_printer_edge(self):
        from partitor import typography
        for tape_x, cut_x in ((0.0, 612.0 - 36), (612.0, 36.0)):        # flap right of its page, left
            doc = pymupdf.open()
            page = doc.new_page(width=612, height=792)
            typography.flap_guides(page, cut_x, tape_x, 792.0, 40.0, "Flap 1 of 1.", "Print on one side only.")
            self.assertEqual(len(self.spans(page)), 4)
            self.assert_inside(page)

    def test_sheet_labels_stay_inside_the_printer_edge(self):
        from partitor import typography
        doc = pymupdf.open()
        page = doc.new_page(width=1224, height=792)
        typography.sheet_guides(page, 612.0, 792.0, 1224.0 - 36, 40.0, "Sheet 1 of 1.", "Flip on the short edge.")
        self.assertEqual(len(self.spans(page)), 4)
        self.assert_inside(page)


@needs_deps
class TestFoldoutRender(unittest.TestCase):
    """foldouts=on (0.8.5): turnplan chooses spreads and fold-outs; the part PDF holds
    the Letter pages, <part>-foldout-sheets.pdf one ledger sheet per fold-out (DESIGN.md §5.7)."""

    OPTS = {**pt.LAYOUT_DEFAULTS, "paper": "letter", "scale": 1.0, "foldouts": "on",
            "margin_side": 8.0, "binding": 12.7, "turns": "rest"}

    def line(self, **kw):
        return TestRepage.line(**kw)

    def music(self, n, rests=()):
        return TestRepage().music(n, rests)

    def render(self, d, strips, **extra):
        out = Path(d, "p.pdf")
        n = pt.render_part("P", strips, {"title": "T", "composer": "C D"}, 400,
                           {**self.OPTS, **extra}, out)
        return out, n, dict(pt.LAST_RENDER)

    def test_a_stretch_of_three_pages_without_a_rest_gets_a_fold_out(self):
        with tempfile.TemporaryDirectory() as d:
            out, n, info = self.render(d, self.music(56))
            sheet = Path(d, "p-foldout-sheets.pdf")
            self.assertTrue(sheet.is_file())
            self.assertEqual(info["foldouts"], 1)
            self.assertEqual(info["foldout"], "p-foldout-sheets.pdf")
            sh = pymupdf.open(sheet)
            self.assertEqual(len(sh), 2)                              # front and back
            self.assertEqual([(round(p.rect.width), round(p.rect.height)) for p in sh],
                             [(1224, 792)] * 2)
            txt = sh[0].get_text()
            self.assertIn("2a/2", txt)                                # the bound face
            self.assertIn("2b/2", txt)                                # the flap
            self.assertEqual(len(pymupdf.open(out)) % 2, 0)           # leaves print in pairs

    def test_a_part_with_fold_outs_reports_marks_on_its_own_pages_only(self):
        """UX5: the marks of a fold-out part are the same as those of the same part drawn without fold-outs
        on the same pages; the sheets and flaps add none (a mark has a page of the part file)."""
        strips = self.music(56, rests=(5,))
        for s_ in strips[:3]:
            s_.rest_label = (200.0, "7")
        events = []
        with tempfile.TemporaryDirectory() as d, \
                mock.patch.dict(pt._UI, {"event": lambda kind, data: events.append((kind, data))}):
            out, n, info = self.render(d, strips)
            self.assertEqual(info["foldouts"], 1)
            got = [data for kind, data in events if kind == "part_marks"]
            self.assertEqual(len(got), 1)
            marks = got[0]["marks"]
            self.assertEqual(len(marks), 3)
            self.assertTrue(all(m["kind"] == "rest" and 0 <= m["page"] < len(pymupdf.open(out)) for m in marks))
            self.assertEqual(len({(m["page"], tuple(m["box"])) for m in marks}), 3)
        self.assertEqual(pt._MARKS, [])

    def test_assemble_text_gives_both_ways_and_where_each_fold_out_goes(self):
        import re
        for side in ("right", "left"):
            with tempfile.TemporaryDirectory() as d:
                _, _, info = self.render(d, self.music(120, rests={38, 95}), foldside=side)
                self.assertEqual(info["assemble"], "p-assemble.txt")
                self.assertEqual(info["flaps"], "p-foldout-flaps.pdf")
                txt = Path(d, "p-assemble.txt").read_text(encoding="utf-8")
                n = info["foldouts"]
                self.assertIn(f"{n} fold-out", txt)
                for name in ("p.pdf", "p-foldout-sheets.pdf", "p-foldout-flaps.pdf"):
                    self.assertIn(name, txt)
                self.assertIn("A. With a ledger printer", txt)
                self.assertIn("B. With a Letter printer only", txt)
                self.assertIn("flip on the long edge", txt.lower())
                self.assertIn("flip on the short edge", txt.lower())
                self.assertIn("17 x 11 in", txt)
                sheets = re.findall(r"Sheet (\d+) of (\d+): in place of pages? ([\d and]+) of the part file "
                                    r"\(pages ([\w/ and]+)\)\.", txt)
                flaps = re.findall(r"Flap (\d+) of (\d+): tape its (left|right) edge to the (left|right) edge of "
                                   r"page (\w+/\d+) \(page (\d+) of the part file\)\.", txt)
                self.assertEqual(len(sheets), n, txt)
                self.assertEqual(len(flaps), n, txt)
                total = len(pymupdf.open(Path(d, "p.pdf")))
                for (_, _, pages, labels), fl in zip(sheets, flaps):
                    nums = [int(x) for x in re.findall(r"\d+", pages)]
                    self.assertTrue(all(1 <= x <= total for x in nums))
                    self.assertEqual(fl[2], "left" if side == "right" else "right")   # flap edge vs page edge
                    self.assertEqual(fl[3], side)
                pdf = pymupdf.open(Path(d, "p.pdf"))
                for fl in flaps:                      # the page the flap is taped to is that page
                    self.assertIn(fl[4], pdf[int(fl[5]) - 1].get_text())

    def test_the_part_file_is_complete_and_the_flaps_are_separate(self):
        import re
        for side in ("right", "left"):
            with tempfile.TemporaryDirectory() as d:
                out, _, info = self.render(d, self.music(120, rests={38, 95}), foldside=side)
                word = lambda pg: [w[4] for w in pg.get_text("words") if re.fullmatch(r"\d+[ab]?/\d+", w[4])]
                main = [w for pg in pymupdf.open(out) for w in word(pg)]
                flaps = pymupdf.open(Path(d, "p-foldout-flaps.pdf"))
                self.assertEqual(len(flaps), info["foldouts"])
                flap = re.search(r"flap (\d+[ab]/\d+)\.", " ".join(flaps[0].get_text().split())).group(1)
                self.assertNotIn(flap, main)                        # a flap is not in the part file
                leaves = sorted(int(re.match(r"\d+", w).group()) for w in main)
                total = int(main[0].split("/")[1])
                self.assertEqual(sorted(set(leaves)), list(range(1, total + 1)))   # every leaf is there

    def test_the_flap_page_is_letter_with_a_cut_line_and_a_tape_edge(self):
        for side in ("right", "left"):
            with tempfile.TemporaryDirectory() as d:
                self.render(d, self.music(120, rests={38, 95}), foldside=side)
                pg = pymupdf.open(Path(d, "p-foldout-flaps.pdf"))[0]
                self.assertEqual((round(pg.rect.width), round(pg.rect.height)), (612, 792))
                dashed = [x for x in pg.get_drawings() if x.get("dashes") and "[" in x["dashes"]]
                self.assertEqual(len(dashed), 1, side)                           # the cut only
                cut = dashed[0]["rect"].x0
                self.assertAlmostEqual(cut, 612.0 - pt.TRIM_PT if side == "right" else pt.TRIM_PT, delta=1.0)
                txt = " ".join(pg.get_text().split())
                self.assertIn("tape edge", txt)
                self.assertIn("Print on one side only", txt)
                boxes = [pymupdf.Rect(b["bbox"]) for b in pg.get_image_info()]
                self.assertTrue(boxes)
                if side == "right":      # fold edge at the left of the page, free edge inside the cut
                    self.assertLessEqual(max(b.x1 for b in boxes), cut - pt.mm2pt(5.0) + 0.5)
                else:
                    self.assertGreaterEqual(min(b.x0 for b in boxes), cut + pt.mm2pt(5.0) - 0.5)

    def test_large_copy_of_a_fold_out_part_has_its_flaps(self):
        """0.8.36: the large copy was made from the part file only, so the music of every flap
        was missing at the large size. The flaps now have their own large file."""
        with tempfile.TemporaryDirectory() as d:
            out, _, info = self.render(d, self.music(120, rests={38, 95}))
            self.assertGreater(info["foldouts"], 0)
            got = pt.large_copies(out, {**self.OPTS, "large": "on"})
            self.assertEqual(got, {"large": "p-11x17.pdf", "large_flaps": "p-foldout-flaps-11x17.pdf"})
            flaps = pymupdf.open(Path(d, got["large_flaps"]))
            self.assertEqual(len(flaps), info["foldouts"])
            self.assertEqual([(round(p.rect.width), round(p.rect.height)) for p in flaps],
                             [(792, 1224)] * info["foldouts"])
            self.assertEqual(len(pymupdf.open(Path(d, got["large"]))), len(pymupdf.open(out)))
            self.assertEqual(pt.large_copies(out, {**self.OPTS, "large": "off"}), {})

    def test_large_copy_without_fold_outs_has_no_flap_file(self):
        with tempfile.TemporaryDirectory() as d:
            out, _, info = self.render(d, self.music(12), foldouts="off")
            self.assertFalse(info.get("flaps"))
            self.assertEqual(pt.large_copies(out, {**self.OPTS, "large": "on"}), {"large": "p-11x17.pdf"})

    def test_assemble_text_has_the_large_way_when_the_large_copy_is_made(self):
        with tempfile.TemporaryDirectory() as d:
            self.render(d, self.music(120, rests={38, 95}), large="on")
            txt = Path(d, "p-assemble.txt").read_text(encoding="utf-8")
            self.assertIn("C. Large copy on 11 x 17 in paper (cut and tape)", txt)
            self.assertIn("p-11x17.pdf", txt)
            self.assertIn("p-foldout-flaps-11x17.pdf", txt)
            self.assertIn("This takes 0.65 in off the flap.", txt)
            self.assertIn("Cut off the blank strip at the foot at the dotted line across the sheet.", txt)
        with tempfile.TemporaryDirectory() as d:
            self.render(d, self.music(120, rests={38, 95}), large="off")
            self.assertNotIn("C. Large copy", Path(d, "p-assemble.txt").read_text(encoding="utf-8"))
        with tempfile.TemporaryDirectory() as d:
            self.render(d, self.music(120, rests={38, 95}), large="on", paper="a4")
            txt = Path(d, "p-assemble.txt").read_text(encoding="utf-8")
            self.assertIn("C. Large copy on A3 paper (cut and tape)", txt)
            self.assertIn("p-foldout-flaps-A3.pdf", txt)
            self.assertIn("This takes 0.71 in off the flap.", txt)
            self.assertNotIn("blank strip", txt)                 # A4 fills A3: nothing to cut off

    def test_page_ranges_skip_the_sheet_pages(self):
        self.assertEqual(pt.page_ranges([5, 6], 10), "1-4, 7-10")
        self.assertEqual(pt.page_ranges([1, 2], 4), "3-4")
        self.assertEqual(pt.page_ranges([3], 4), "1-2, 4")
        self.assertEqual(pt.page_ranges([], 3), "1-3")

    def test_the_print_range_leaves_out_exactly_the_sheet_pages(self):
        import re
        with tempfile.TemporaryDirectory() as d:
            out, _, info = self.render(d, self.music(120, rests={38, 95}))
            txt = Path(d, "p-assemble.txt").read_text(encoding="utf-8")
            rng = re.search(r"Print only these pages: ([\d, -]+)\.", txt).group(1)
            printed = set()
            for part in rng.split(", "):
                a, _, b = part.partition("-")
                printed |= set(range(int(a), int(b or a) + 1))
            total = len(pymupdf.open(out))
            skipped = sorted(set(range(1, total + 1)) - printed)
            listed = sorted(int(x) for m in re.findall(r"in place of pages? ([\d and]+) of", txt)
                            for x in re.findall(r"\d+", m))
            self.assertEqual(skipped, listed)

    def test_every_sheet_page_carries_the_printing_line(self):
        with tempfile.TemporaryDirectory() as d:
            self.render(d, self.music(56))
            for page in pymupdf.open(Path(d, "p-foldout-sheets.pdf")):
                t = " ".join(page.get_text().split())
                self.assertIn("Sheet 1 of 1. Print double-sided, flip on the short edge. Bind", t)
            self.assertIn("Sheet 1 of 1", Path(d, "p-assemble.txt").read_text(encoding="utf-8"))

    def test_no_fold_out_means_no_sheet_file_and_no_assemble_text(self):
        with tempfile.TemporaryDirectory() as d:
            _, _, info = self.render(d, self.music(40, rests={9, 17, 25, 33}))
            self.assertIsNone(info["assemble"])
            self.assertIsNone(info["flaps"])
            self.assertFalse(Path(d, "p-assemble.txt").exists())
            self.assertFalse(Path(d, "p-foldout-flaps.pdf").exists())

    def test_cutline_choice_shapes_the_foldout_cut_lines(self):
        import re
        want = {"dotted": (1, 0), "marks": (2, 0), "off": (0, 0)}    # cut drawings beyond the fold
        for c in ("dotted", "marks", "off"):
            with tempfile.TemporaryDirectory() as d:
                self.render(d, self.music(56), cutline=c)
                front = pymupdf.open(Path(d, "p-foldout-sheets.pdf"))[0]
                flap = pymupdf.open(Path(d, "p-foldout-flaps.pdf"))[0]
                txt = Path(d, "p-assemble.txt").read_text(encoding="utf-8")
                with self.subTest(cutline=c):
                    n = len(front.get_drawings())
                    self.assertEqual(n, 1 + want[c][0])               # the fold line + the cut
                    self.assertEqual(len(flap.get_drawings()), want[c][0])
                    self.assertEqual("cut 1/2 in" in front.get_text(), c != "off")
                    self.assertEqual("crop marks" in txt, c == "marks")
                    self.assertEqual("No cut line is printed" in txt, c == "off")
                    self.assertEqual("dotted line marked" in txt, c == "dotted")

    def test_the_dotted_guides_are_on_the_front_only(self):
        for side in ("right", "left"):
            with tempfile.TemporaryDirectory() as d:
                self.render(d, self.music(120, rests={38, 95}), foldside=side)
                sh = pymupdf.open(Path(d, "p-foldout-sheets.pdf"))
                dashed = lambda pg: [x for x in pg.get_drawings() if x.get("dashes") and "[" in x["dashes"]]
                self.assertEqual(len(dashed(sh[0])), 2, side)             # the fold and the cut
                self.assertEqual(len(dashed(sh[1])), 0, side)             # none on the back
                self.assertIn("cut", sh[0].get_text())
                self.assertNotIn("cut 1/2 in", sh[1].get_text())
                self.assertIn("front lines", sh[1].get_text())

    def test_sheet_text_names_the_sheet_size(self):
        self.assertEqual(pt.sheet_text("letter", 0), "")
        self.assertIn("1 fold-out sheet (17 x 11 in", pt.sheet_text("letter", 1))
        self.assertIn("2 fold-out sheets (A3", pt.sheet_text("a4", 2))
        self.assertIn("or 2 Letter flaps to tape", pt.sheet_text("a4", 2))
        self.assertIn("or 1 Letter flap to tape", pt.sheet_text("letter", 1))

    def test_folio_numbers_count_leaves_and_the_flap_is_b(self):
        with tempfile.TemporaryDirectory() as d:
            _, _, info = self.render(d, self.music(56))
            sh = pymupdf.open(Path(d, "p-foldout-sheets.pdf"))
            import re
            labels = [w[4] for w in sh[0].get_text("words") if re.fullmatch(r"\d+[ab]/\d+", w[4])]
            total = int(labels[0].split("/")[1])
            self.assertEqual(sorted(labels), sorted([f"2a/{total}", f"2b/{total}"]))

    def test_the_flap_holds_the_same_text_width_inside_the_trimmed_edge(self):
        with tempfile.TemporaryDirectory() as d:
            self.render(d, self.music(56))
            front = pymupdf.open(Path(d, "p-foldout-sheets.pdf"))[0]
            boxes = [pymupdf.Rect(b["bbox"]) for b in front.get_image_info()]
            left = [b for b in boxes if b.x1 <= 612.5]
            right = [b for b in boxes if b.x0 >= 611.5]
            self.assertTrue(left and right)
            cut = 1224.0 - pt.TRIM_PT
            self.assertLessEqual(max(b.x1 for b in right), cut - pt.mm2pt(5.0) + 0.5)   # outside margin >= 5 mm
            self.assertAlmostEqual(left[0].width, right[0].width, places=1)           # same text width

    def left(self, d, **extra):
        return self.render(d, self.music(120, rests={38, 95}), foldside="left", **extra)

    def test_a_left_fold_out_holds_the_flap_and_the_verso_and_the_previous_recto(self):
        """Leaves 1-2 are a spread, 3-4 the left fold-out group (flap, verso 3, recto 4)."""
        import re
        with tempfile.TemporaryDirectory() as d:
            out, n, info = self.left(d)
            self.assertEqual(info["foldouts"], 1)
            sh = pymupdf.open(Path(d, "p-foldout-sheets.pdf"))
            self.assertEqual(len(sh), 2)
            word = lambda pg, rx: [w[4] for w in pg.get_text("words") if re.fullmatch(rx, w[4])]
            total = int(word(sh[0], r"\d+[ab]/\d+")[0].split("/")[1])
            self.assertEqual(sorted(word(sh[0], r"\d+[ab]/\d+")), sorted([f"3a/{total}", f"3b/{total}"]))
            self.assertEqual(word(sh[1], r"\d+/\d+")[:1] or [], [f"2/{total}"])      # the previous recto
            main = pymupdf.open(out)
            labels = {w for pg in main for w in word(pg, r"\d+[ab]?/\d+")}
            for lab in (f"1/{total}", f"2/{total}", f"3b/{total}", f"4/{total}"):    # the part file is complete
                self.assertIn(lab, labels)
            self.assertNotIn(f"3a/{total}", labels)                                  # but for the flap

    def test_the_left_flap_is_on_the_left_inside_the_trimmed_edge(self):
        with tempfile.TemporaryDirectory() as d:
            self.left(d)
            front = pymupdf.open(Path(d, "p-foldout-sheets.pdf"))[0]
            boxes = [pymupdf.Rect(b["bbox"]) for b in front.get_image_info()]
            flap = [b for b in boxes if b.x1 <= 612.5]
            verso = [b for b in boxes if b.x0 >= 611.5]
            self.assertTrue(flap and verso)
            self.assertGreaterEqual(min(b.x0 for b in flap), pt.TRIM_PT + pt.mm2pt(5.0) - 0.5)   # outside margin >= 5 mm
            self.assertAlmostEqual(flap[0].width, verso[0].width, places=1)                      # same text width
            self.assertLessEqual(max(b.x1 for b in verso), 1224.0 - pt.mm2pt(8.0 + 12.7) + 0.5)  # spine at the right edge

    def test_the_left_sheet_back_has_the_recto_on_the_left_and_a_blank_flap_outside(self):
        with tempfile.TemporaryDirectory() as d:
            self.left(d)
            back = pymupdf.open(Path(d, "p-foldout-sheets.pdf"))[1]
            boxes = [pymupdf.Rect(b["bbox"]) for b in back.get_image_info()]
            self.assertTrue(boxes and all(b.x1 <= 612.5 for b in boxes))          # nothing on the right half
            self.assertGreaterEqual(min(b.x0 for b in boxes), pt.mm2pt(8.0 + 12.7) - 0.5)   # recto: spine at the left

    def test_auto_takes_the_right_side_on_a_tie_and_the_sides_are_keys(self):
        with tempfile.TemporaryDirectory() as d:
            self.render(d, self.music(120, rests={38, 95}), foldside="auto")
            front = pymupdf.open(Path(d, "p-foldout-sheets.pdf"))[0]
            self.assertIn("a/", front.get_text())
        self.assertEqual(pt.fold_sides({}), ("right",))
        self.assertEqual(pt.fold_sides({"foldside": "left"}), ("left",))
        self.assertEqual(pt.fold_sides({"foldside": "auto"}), ("right", "left"))

    def test_a_part_with_rests_needs_no_fold_out(self):
        with tempfile.TemporaryDirectory() as d:
            st = self.music(40, rests={9, 17, 25, 33})
            _, _, info = self.render(d, st)
            self.assertEqual(info["foldouts"], 0)
            self.assertFalse(Path(d, "p-foldout-sheets.pdf").exists())
            self.assertTrue(info["turns"] and all(t["cls"] == "rest" for t in info["turns"]))

    def test_turn_classes_are_listed_and_bad_turns_counted(self):
        with tempfile.TemporaryDirectory() as d:
            _, _, info = self.render(d, self.music(70))
            tl = info["turns"]
            self.assertTrue(tl and all("cls" in t for t in tl))
            self.assertEqual(pt.count_bad_turns(tl, {**self.OPTS}),
                             sum(1 for t in tl if t["cls"] in ("bad", "bridge")))

    def test_foldouts_off_does_not_use_the_planner(self):
        with tempfile.TemporaryDirectory() as d:
            _, _, info = self.render(d, self.music(56), foldouts="off")
            self.assertEqual(info["foldouts"], 0)
            self.assertFalse(Path(d, "p-foldout-sheets.pdf").exists())

    def test_single_sided_print_never_uses_the_planner(self):
        with tempfile.TemporaryDirectory() as d:
            self.assertFalse(pt.folds_wanted({**self.OPTS, "duplex": "off"}))
            _, _, info = self.render(d, self.music(56), duplex="off")
            self.assertEqual(info["foldouts"], 0)

    def test_flap_margins_keep_the_text_width(self):
        o = {**self.OPTS}
        fm, em = pt.flap_margins(o, 612.0, 612.0 - pt.TRIM_PT)
        self.assertAlmostEqual(fm + em + pt.usable_width(o, 612.0), 612.0 - pt.TRIM_PT, places=3)
        self.assertAlmostEqual(fm, pt.mm2pt(8.0), places=3)
        self.assertAlmostEqual(em, pt.mm2pt(8.0), places=3)         # binding 12.7 mm = the trim
        wide = {**o, "binding": 20.0}
        fm, em = pt.flap_margins(wide, 612.0, 612.0 - pt.TRIM_PT)
        self.assertGreater(em, pt.mm2pt(8.0))                       # more binding: narrower text, more room outside
        self.assertAlmostEqual(fm + em + pt.usable_width(wide, 612.0), 612.0 - pt.TRIM_PT, places=3)


@needs_deps
class TestRepage(unittest.TestCase):
    """turns=rest, manual breaks, saved lines and `repage` (0.3.0-dev.37)."""

    OPTS = {**pt.LAYOUT_DEFAULTS, "paper": "letter", "scale": 1.0}

    @staticmethod
    def line(rest=0, bars=(1, 2), movement=False, mark=False, h=300):
        img = np.zeros((h, 400), bool)
        s = pt.Strip(img, 0, 100, 180, 10.0, np.zeros_like(img), movement=movement)
        if rest:
            s = dataclasses.replace(s, rest_src=(None, 0, pt.RestRun(rest, bars[0])))
        else:
            s = dataclasses.replace(s, bar_nums=list(range(bars[0], bars[1] + 1)), bar_no=bars[0])
        if mark:
            s = dataclasses.replace(s, marks=[(0, "A")])
        return s

    def music(self, n=40, rests=()):
        out, bar = [], 1
        for i in range(n):
            if i in rests:
                out.append(self.line(rest=6, bars=(bar, bar + 5)))
                bar += 6
            else:
                out.append(self.line(bars=(bar, bar + 3)))
                bar += 4
        return out

    def test_rest_turn_is_stricter_than_good_turn(self):
        st = [self.line(), self.line(movement=True), self.line(mark=True),
              self.line(rest=6, bars=(9, 14)), self.line(), self.line(rest=1, bars=(20, 20)),
              self.line()]
        self.assertTrue(pt.good_turn(st, 1) and not pt.rest_turn(st, 1))   # movement start
        self.assertTrue(pt.good_turn(st, 2) and not pt.rest_turn(st, 2))   # rehearsal letter
        self.assertTrue(pt.rest_turn(st, 3) and pt.rest_turn(st, 4))       # rest on either side
        self.assertFalse(pt.rest_turn(st, 6))                              # a one-bar rest

    def test_any_is_unchanged_and_rest_turns_only_at_rests(self):
        st = self.music(40, rests={9, 17, 25, 33})
        base, bad0 = pt.plan_pages(st, 400, dict(self.OPTS), False)
        same, _ = pt.plan_pages(st, 400, {**self.OPTS, "turns": "any"}, False)
        self.assertEqual([len(p) for p in base], [len(p) for p in same])
        pages, bad = pt.plan_pages(st, 400, {**self.OPTS, "turns": "rest"}, False)
        self.assertEqual(bad, 0)
        self.assertGreaterEqual(len(pages), 3)
        j = 0
        for c, pg in enumerate(pages[:-1]):
            j += len(pg)
            if (1 + c) % 2 == 1:                     # a turn follows each recto
                self.assertTrue(pt.rest_turn(st, j), f"turn after page {c + 1} at line {j}")

    def test_no_rest_available_counts_turns_while_playing(self):
        st = self.music(40, rests=())
        pages, bad = pt.plan_pages(st, 400, {**self.OPTS, "turns": "rest"}, False)
        self.assertEqual(bad, len(pages[:-1][::2]))          # every recto turn

    def test_manual_break_and_fill(self):
        st = self.music(40, rests={9, 17, 25, 33})
        pages, _ = pt.plan_pages(st, 400, {**self.OPTS, "turns": "rest", "_breaks": [7]}, False)
        ends, j = set(), 0
        for pg in pages:
            j += len(pg)
            ends.add(j)
        self.assertIn(7, ends)
        free = lambda pg: len(pg)                            # noqa: E731
        no_fill_gap = [free(p) for p in pages[:-1]]
        self.assertTrue(all(n >= 2 for n in no_fill_gap))

    def test_break_lines(self):
        st = self.music(10, rests={3})
        js, warns = pt.break_lines(st, [4, 12])
        self.assertEqual(pt.line_bars(st[0]), (1, 4))
        self.assertEqual(js, [1, 3])                        # bars 4 and 12 end lines 0 and 2
        self.assertEqual(warns, [])
        js, warns = pt.break_lines(st, [15])                # inside the rest line (bars 13-18)
        self.assertEqual(js, [])
        self.assertEqual(len(warns), 1)
        self.assertIn("inside a system", warns[0])
        js, warns = pt.break_lines(st, [999])
        self.assertEqual(js, [])
        self.assertIn("no system ends", warns[0])

    def test_set_turns_and_breaks(self):
        data = {"parts": ["Alto", "Bass"], "layout": {}}
        pt.apply_set(data, ["Alto:turns=rest", "Alto:breaks=45,60"])
        self.assertEqual(data["layout"]["parts"]["Alto"], {"turns": "rest", "breaks": [45, 60]})
        pt.apply_set(data, ["Alto:breaks=+50", "Alto:breaks=-45"])
        self.assertEqual(data["layout"]["parts"]["Alto"]["breaks"], [50, 60])
        pt.apply_set(data, ["Alto:breaks=none"])
        self.assertNotIn("breaks", data["layout"]["parts"]["Alto"])
        with self.assertRaises(ValueError):
            pt.apply_set(data, ["breaks=45"])                # per part only
        with self.assertRaises(ValueError):
            pt.apply_set(data, ["Alto:breaks=abc"])
        with self.assertRaises(ValueError):
            pt.apply_set(data, ["turns=sometimes"])

    def test_lines_are_on_the_disk_before_the_rename(self):
        # 0.56.0 (P-153): save_lines syncs the finished gzip file, then renames it
        from partitor import lines as lines_mod
        st = self.music(3)
        seen = []
        real_replace = os.replace
        with tempfile.TemporaryDirectory() as tmp:
            f = Path(tmp, "x.lines")
            with mock.patch.object(lines_mod.outfile.os, "fsync", side_effect=lambda fd: seen.append("fsync")), \
                    mock.patch.object(lines_mod.os, "replace",
                                      side_effect=lambda a, b: (seen.append("replace"), real_replace(a, b))):
                pt.save_lines(f, "Alto", 400, {}, {}, st)
            self.assertEqual(seen, ["fsync", "replace"])
            self.assertEqual(pt.load_lines(f)["name"], "Alto")

    def test_lines_round_trip_and_safe_load(self):
        st = self.music(5, rests={2})
        with tempfile.TemporaryDirectory() as tmp:
            f = Path(tmp, "x.lines")
            pt.save_lines(f, "Alto", 400, {"title": "T"}, {"paper": "letter", "_x": 1}, st)
            d = pt.load_lines(f)
            self.assertEqual(d["name"], "Alto")
            self.assertNotIn("_x", d["opts"])
            self.assertTrue(all((a.img == b.img).all() for a, b in zip(st, d["strips"])))
            self.assertEqual(d["strips"][2].rest_src[2].bars, 6)
            self.assertEqual(pt.line_bars(d["strips"][2]), (9, 14))
            # a pickle that calls os.system is refused
            import gzip
            import pickle

            class Evil:
                def __reduce__(self):
                    return (os.system, ("true",))
            with gzip.open(Path(tmp, "bad.lines"), "wb") as g:
                pickle.dump({"format": pt.LINES_FORMAT, "x": Evil()}, g)
            with self.assertRaises(ValueError):
                pt.load_lines(Path(tmp, "bad.lines"))
            with self.assertRaises(ValueError):
                pt.load_lines(Path(tmp, "missing.lines"))
            with gzip.open(Path(tmp, "old.lines"), "wb") as g:
                pickle.dump({"format": 0}, g)
            with self.assertRaises(ValueError):
                pt.load_lines(Path(tmp, "old.lines"))

    def test_repage_warns_when_a_font_is_missing(self):
        with tempfile.TemporaryDirectory() as tmp:
            one = Path(tmp, "page.pdf")
            make_score_pdf(str(one), systems=2, staves=2, labels=("Alto", "Bass"), title="")
            doc = pymupdf.open()
            for _ in range(2):
                doc.insert_pdf(pymupdf.open(str(one)))
            share = Path(tmp, "share")
            (share / "inbox").mkdir(parents=True)
            item = share / "library" / "2026-10-0001-c-t"
            item.mkdir(parents=True)
            doc.save(str(item / "2026-10-0001-source.pdf"))
            pt.save_item(item, {"id": "2026-10-0001", "slug": "c-t", "created": "2026-10-27"})
            with contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(pt.run_detect(item, None, "T", "C D"), 0)
                self.assertEqual(build.run_build(item), 0)
            empty = Path(tmp, "no-fonts")
            empty.mkdir()
            buf = io.StringIO()
            old_share = os.environ.get("PARTITOR_LIBRARY")
            os.environ["PARTITOR_LIBRARY"] = str(share)
            saved = dict(pt._FONTS)
            pt._FONTS.clear()
            try:
                with mock_attr(pt, "font_dirs", lambda: [empty]), contextlib.redirect_stdout(buf):
                    rc = pt._engine_step(pt.cmd_repage,
                                         argparse.Namespace(id="2026-10-0001", parts=["Alto"]))
                warned = [w for w in pt._WARNINGS if w.startswith("fonts:")]
            finally:
                pt._FONTS.clear()
                pt._FONTS.update(saved)
                if old_share is None:
                    os.environ.pop("PARTITOR_LIBRARY", None)
                else:
                    os.environ["PARTITOR_LIBRARY"] = old_share
            self.assertEqual(rc, 0, buf.getvalue())
            self.assertEqual(len(warned), 1)

    def test_build_saves_lines_and_repage_replans(self):
        with tempfile.TemporaryDirectory() as tmp:
            one = Path(tmp, "page.pdf")
            make_score_pdf(str(one), systems=2, staves=2, labels=("Alto", "Bass"), title="")
            doc = pymupdf.open()
            for _ in range(6):
                doc.insert_pdf(pymupdf.open(str(one)))
            share = Path(tmp, "share")
            (share / "inbox").mkdir(parents=True)
            item = share / "library" / "2026-10-0001-c-t"
            item.mkdir(parents=True)
            doc.save(str(item / "2026-10-0001-source.pdf"))
            pt.save_item(item, {"id": "2026-10-0001", "slug": "c-t", "created": "2026-10-27"})
            with contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(pt.run_detect(item, None, "T", "C D"), 0)
                d = pt.load_item(item)
                pt.apply_set(d, ["pages=5", "max_staff_mm=8"])
                pt.save_item(item, d)
                self.assertEqual(build.run_build(item), 0)
            self.assertTrue(any((item / "lines").glob("*.lines")))
            self.assertFalse((item / pt.LINES_NEW).exists())
            before = pt.load_item(item)["built"]["parts"]
            self.assertTrue(all("bad_turns" in r for r in before))
            d = pt.load_item(item)
            pt.apply_set(d, ["Alto:breaks=4"])
            pt.mark_pending(d, "Alto:breaks")
            pt.save_item(item, d)
            buf = io.StringIO()
            old_share = os.environ.get("PARTITOR_LIBRARY")
            os.environ["PARTITOR_LIBRARY"] = str(share)
            try:
                with contextlib.redirect_stdout(buf):
                    rc = pt._engine_step(pt.cmd_repage,
                                         argparse.Namespace(id="2026-10-0001", parts=["Alto"]))
            finally:
                if old_share is None:
                    os.environ.pop("PARTITOR_LIBRARY", None)
                else:
                    os.environ["PARTITOR_LIBRARY"] = old_share
            out = buf.getvalue()
            self.assertEqual(rc, 0, out)
            after = pt.load_item(item)
            self.assertEqual(after["layout"]["parts"]["Alto"]["turns"], "rest")
            self.assertNotIn("Alto:breaks", after.get("pending") or [])
            self.assertTrue((item / "parts.prev").is_dir())
            self.assertEqual({r["part"] for r in after["built"]["parts"]},
                             {r["part"] for r in before})
            for r in after["built"]["parts"]:
                self.assertTrue((item / "parts" / r["file"]).is_file())
            self.assertIn("pages of music", out)

    def test_build_saves_plan_data_and_plan_lists_and_sets_options(self):
        with tempfile.TemporaryDirectory() as tmp:
            one = Path(tmp, "page.pdf")
            make_score_pdf(str(one), systems=2, staves=2, labels=("Alto", "Bass"), title="")
            doc = pymupdf.open()
            for _ in range(6):
                doc.insert_pdf(pymupdf.open(str(one)))
            share = Path(tmp, "share")
            (share / "inbox").mkdir(parents=True)
            item = share / "library" / "2026-10-0001-c-t"
            item.mkdir(parents=True)
            doc.save(str(item / "2026-10-0001-source.pdf"))
            pt.save_item(item, {"id": "2026-10-0001", "slug": "c-t", "created": "2026-10-27"})
            with contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(pt.run_detect(item, None, "T", "C D"), 0)
                d = pt.load_item(item)
                pt.apply_set(d, ["pages=5", "max_staff_mm=8"])
                pt.save_item(item, d)
                self.assertEqual(build.run_build(item), 0)
            self.assertEqual(sorted(p.name for p in (item / "lines").iterdir()), ["Alto.lines", "Bass.lines"])
            for nm in ("Alto", "Bass"):
                plan_data = pt.load_lines(pt.lines_path(item / "lines", nm))["plan"]
                self.assertEqual(plan_data["format"], pt.SOURCE_FORMAT)
                self.assertTrue(plan_data["lines"])
            old_share = os.environ.get("PARTITOR_LIBRARY")
            os.environ["PARTITOR_LIBRARY"] = str(share)

            def plan(*words, all_=False):
                buf = io.StringIO()
                with contextlib.redirect_stdout(buf), contextlib.redirect_stderr(buf):
                    rc = pt._engine_step(pt.cmd_plan, argparse.Namespace(
                        id="2026-10-0001", words=list(words), **({"all": True} if all_ else {})))
                return rc, buf.getvalue()
            try:
                rc, short = plan("Alto")                                        # the short view
                self.assertEqual(rc, 0, short)
                rc, out = plan("Alto", all_=True)
                self.assertEqual(rc, 0, out)
                nrow = lambda s: len(re.findall(r"^[* ]\s*\d+\s+(?:letter|ledger)\s", s, re.M))
                self.assertLess(nrow(short), nrow(out))
                self.assertIn("more options: add --all", short)
                self.assertNotIn("more options", out)
                self.assertIn("best", short)
                self.assertRegex(short, r"For example: partitor plan 2026-10-0001 Alto \d+")
                self.assertIn("short", short.splitlines()[next(i for i, x in enumerate(short.splitlines())
                                                                 if "paper" in x and "staff" in x)])
                rc, out = plan("Alto")
                self.assertEqual(rc, 0, out)
                self.assertIn("Plan: Alto", out)
                self.assertIn("fold-out", out)
                self.assertIn("letter", out)
                self.assertIn("ledger", out)
                self.assertIn("* = as built", out)
                before = pt.load_item(item)
                self.assertNotIn("Alto", (before["layout"].get(pt.PART_LAYOUT_KEY) or {}))   # read-only
                rc, out = plan("Alto", "2", all_=True)
                self.assertEqual(rc, 0, out)
                self.assertIn("option 2", out)
                own = pt.load_item(item)["layout"][pt.PART_LAYOUT_KEY]["Alto"]
                self.assertEqual(own["foldouts"], "on")
                self.assertIn(own["paper"], ("letter", "ledger"))
                self.assertIn("page_count", own)
                rc, again = plan("Alto", all_=True)                              # the numbers do not move
                rows = lambda s: {m[0]: m[1:] for m in
                                  re.findall(r"^[* ]\s*(\d+)\s+(\w+)\s+([\d.]+) mm", s, re.M)}
                self.assertTrue(rows(out))
                self.assertEqual(rows(again), rows(out))
                self.assertIn("Alto:paper", pt.load_item(item).get("pending") or [])
                self.assertEqual(pt.load_item(item)["layout"].get("paper", "letter"),
                                 before["layout"].get("paper", "letter"))           # other parts: untouched
                # a single part (one staff) gets the whole benefit: the build follows the chosen row
                with contextlib.redirect_stdout(io.StringIO()):
                    self.assertEqual(build.run_build(item, only=["Alto"]), 0)
                rec = next(r for r in pt.load_item(item)["built"]["parts"] if r["part"] == "Alto")
                self.assertLessEqual(rec["staff_mm"], own["max_staff_mm"] + 0.06)
                self.assertNotIn("reflow", rec)                                  # 0.39.0: no re-flow
                self.assertNotIn("reflow", own)
                self.assertTrue((item / "parts" / rec["file"]).is_file())
                rc, out = plan("Alto", "99")                                    # no such option
                self.assertNotEqual(rc, 0)
                self.assertIn("no such option", out)
            finally:
                if old_share is None:
                    os.environ.pop("PARTITOR_LIBRARY", None)
                else:
                    os.environ["PARTITOR_LIBRARY"] = old_share

    def test_plan_group_tries_a_group_in_a_temporary_copy(self):
        import glob
        with tempfile.TemporaryDirectory() as tmp:
            one = Path(tmp, "page.pdf")
            make_score_pdf(str(one), systems=2, staves=2, labels=("Alto", "Bass"), title="")
            doc = pymupdf.open()
            for _ in range(6):
                doc.insert_pdf(pymupdf.open(str(one)))
            share = Path(tmp, "share")
            (share / "inbox").mkdir(parents=True)
            item = share / "library" / "2026-10-0001-c-t"
            item.mkdir(parents=True)
            doc.save(str(item / "2026-10-0001-source.pdf"))
            pt.save_item(item, {"id": "2026-10-0001", "slug": "c-t", "created": "2026-10-27"})
            with contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(pt.run_detect(item, None, "T", "C D"), 0)
                d = pt.load_item(item)
                pt.apply_set(d, ["pages=5", "max_staff_mm=8"])
                pt.save_item(item, d)
                self.assertEqual(build.run_build(item), 0)
            snap = lambda: sorted((str(f.relative_to(item)), f.stat().st_size) for f in item.rglob("*") if f.is_file())
            yaml_before = (item / "2026-10-0001-score.yaml").read_bytes()
            files_before = snap()
            temps_before = set(glob.glob(os.path.join(tempfile.gettempdir(), "partitor-plan-*")))
            old_share = os.environ.get("PARTITOR_LIBRARY")
            os.environ["PARTITOR_LIBRARY"] = str(share)
            try:
                buf = io.StringIO()
                with contextlib.redirect_stdout(buf), contextlib.redirect_stderr(buf):
                    rc = pt._engine_step(pt.cmd_plan, argparse.Namespace(
                        id="2026-10-0001", words=[], group=["AB=Alto,Bass"]))
                out = buf.getvalue()
                self.assertEqual(rc, 0, out)
                self.assertIn("Plan: AB", out)
                self.assertIn("trial build", out)
                self.assertIn("fold-out", out)
                self.assertIn("temporary copy", out)
                self.assertEqual((item / "2026-10-0001-score.yaml").read_bytes(), yaml_before)   # item untouched
                self.assertEqual(snap(), files_before)
                self.assertEqual(set(glob.glob(os.path.join(tempfile.gettempdir(), "partitor-plan-*"))), temps_before)
                buf = io.StringIO()
                with contextlib.redirect_stdout(buf), contextlib.redirect_stderr(buf):
                    rc = pt._engine_step(pt.cmd_plan, argparse.Namespace(
                        id="2026-10-0001", words=[], group=["AB=Alto"]))
                self.assertNotEqual(rc, 0)                                  # one part is not a group
                self.assertIn("two parts or more", buf.getvalue())
                self.assertEqual(set(glob.glob(os.path.join(tempfile.gettempdir(), "partitor-plan-*"))), temps_before)
            finally:
                if old_share is None:
                    os.environ.pop("PARTITOR_LIBRARY", None)
                else:
                    os.environ["PARTITOR_LIBRARY"] = old_share

    def test_movement_start_is_second_choice(self):
        st = self.music(40, rests=())
        for i in (8, 16, 24, 32):
            st[i] = self.line(bars=(1, 4), movement=True)
        pages, bad = pt.plan_pages(st, 400, {**self.OPTS, "turns": "rest"}, False)
        self.assertEqual(bad, 0)                      # a movement start is not a turn while playing
        j = 0
        for c, pg in enumerate(pages[:-1]):
            j += len(pg)
            if (1 + c) % 2 == 1:
                self.assertTrue(st[j].movement, f"turn after page {c + 1} at line {j}")
        tl = pt.turn_list(st, pages, False, {**self.OPTS, "turns": "rest"})
        self.assertTrue(all(t["movement"] for t in tl))
        self.assertEqual(pt.count_bad_turns(tl, {"turns": "rest"}), 0)
        self.assertIn("attacca", pt.turn_text({**tl[0], "resting": False}))

    def test_rest_beats_movement_and_letter_is_not_a_turn(self):
        st = self.music(40, rests={9, 17, 25, 33})
        for i in (8, 16, 24, 32):
            st[i] = self.line(bars=(1, 4), movement=True)
        pages, bad = pt.plan_pages(st, 400, {**self.OPTS, "turns": "rest"}, False)
        self.assertEqual(bad, 0)
        j = 0
        for c, pg in enumerate(pages[:-1]):
            j += len(pg)
            if (1 + c) % 2 == 1:
                self.assertTrue(pt.rest_turn(st, j))
        lt = [self.line(bars=(4 * i + 1, 4 * i + 4), mark=(i % 2 == 0)) for i in range(40)]
        _, bad = pt.plan_pages(lt, 400, {**self.OPTS, "turns": "rest"}, False)
        self.assertGreater(bad, 0)                    # letters give no place to turn

    def test_wrapper_lists_every_library_command(self):
        eng = (Path(SRC).parent / "partitor" / "cli_main.py").read_text()
        cmds = set(re.findall(r'"(\w+)": [\w.]*cmd_\w+', eng.split("cmds = {", 1)[1].split("}", 1)[0]))
        run = (Path(SRC).parent.parent / "bin" / "partitor").read_text()
        line = next(ln for ln in run.splitlines() if "needs_lib=1 ;;" in ln and "|" in ln)
        listed = set(line.split(")")[0].strip().split("|"))
        for c in (cmds | {"plan"}) - {"pieces", "detect", "build"}:     # plan has its own parser, not a cmds entry
            self.assertIn(c, listed, f"bin/partitor does not list {c}")

    def test_partitor_color_gives_colour_without_a_terminal(self):
        code = ("import sys; sys.path.insert(0, sys.argv[1]);"
                "import partitor.cli_main as m, partitor.console as c;"
                "print(repr(m.BOLD), c._TTY)")
        for val, want in (("1", ("'\\x1b[1m'", "True")), ("0", ("''", "False")), (None, ("''", "False"))):
            env = {k: v for k, v in os.environ.items() if k != "PARTITOR_COLOR"}
            if val is not None:
                env["PARTITOR_COLOR"] = val
            r = subprocess.run([sys.executable, "-I", "-c", code, LIB], env=env,
                               capture_output=True, text=True, stdin=subprocess.DEVNULL)
            self.assertEqual(r.returncode, 0, r.stderr)
            self.assertEqual(r.stdout.split(), list(want), f"PARTITOR_COLOR={val}")

    def test_console_alone_gives_colour_by_environment(self):
        # the module owns the colours; it does not need the script (import-time state)
        code = ("import sys; sys.path.insert(0, sys.argv[1]); import partitor.console as c;"
                "print(repr(c.BOLD), c._TTY)")
        for val, want in (("1", ("'\\x1b[1m'", "True")), ("0", ("''", "False"))):
            env = {k: v for k, v in os.environ.items() if k != "PARTITOR_COLOR"}
            env["PARTITOR_COLOR"] = val
            r = subprocess.run([sys.executable, "-I", "-c", code, LIB], env=env,
                               capture_output=True, text=True, stdin=subprocess.DEVNULL)
            self.assertEqual(r.returncode, 0, r.stderr)
            self.assertEqual(r.stdout.split(), list(want), f"PARTITOR_COLOR={val}")

    def test_repage_without_lines_asks_for_a_build(self):
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(ValueError):
                pt.load_lines(Path(tmp, "none.lines"))


@needs_deps
class TestFonts(unittest.TestCase):
    """font_dirs moved to lib/partitor/typography.py: the search path must not change."""

    def test_font_dirs_keep_the_order_and_list_the_repo_fonts(self):
        root = Path(HERE).parent
        old = os.environ.pop("PARTITOR_FONTS", None)
        try:
            dirs = pt.font_dirs()
        finally:
            if old is not None:
                os.environ["PARTITOR_FONTS"] = old
        self.assertEqual(dirs, [root / "share" / "fonts", Path("/opt/partitor/fonts"),
                                root / "lib" / "fonts"])
        self.assertTrue((root / "share" / "fonts" / "EBGaramond-Regular.ttf").is_file())

    def test_missing_fonts_lists_the_files_the_text_falls_back_from(self):
        self.assertEqual(pt.missing_fonts(), [])                        # the repo has them all
        saved = dict(pt._FONTS)
        try:
            pt._FONTS["music"] = ("tibo", None, pt._FONTS["music"][2])
            self.assertEqual(pt.missing_fonts(), ["Bravura.otf"])
        finally:
            pt._FONTS.clear()
            pt._FONTS.update(saved)

    def test_sans_kinds_are_in_the_repo_with_their_licence(self):
        fonts = Path(HERE).parent / "share" / "fonts"
        self.assertEqual(pt.FONT_FILES["sans"][0], "SourceSans3-Medium.ttf")
        self.assertEqual(pt.FONT_FILES["sansbold"][0], "SourceSans3-Semibold.ttf")
        licence = (fonts / "SourceSans3-OFL.txt").read_text(encoding="utf-8")
        self.assertIn("SIL OPEN FONT LICENSE Version 1.1", licence)
        self.assertIn("Reserved Font Name 'Source'", licence)

    def test_sans_kinds_fall_back_to_helvetica_and_are_listed_as_missing(self):
        self.assertEqual(pt.FONT_FILES["sans"][1], "helv")              # the built-in sans
        self.assertEqual(pt.FONT_FILES["sansbold"][1], "hebo")
        saved = dict(pt._FONTS)
        try:
            for kind in ("sans", "sansbold"):
                pt._FONTS[kind] = (pt.FONT_FILES[kind][1], None, pt._font(kind)[2])
            self.assertEqual(pt.missing_fonts(), ["SourceSans3-Medium.ttf",
                                                  "SourceSans3-Semibold.ttf"])
        finally:
            pt._FONTS.clear()
            pt._FONTS.update(saved)

    def test_sans_digits_and_capitals_stay_under_the_clearance_height(self):
        # bar_mark and reh_boxes reserve 0.72 em above the baseline: the fonts must fit in it
        for kind in ("sans", "sansbold"):
            _, path, _ = pt._font(kind)
            self.assertIsNotNone(path)
            doc = pymupdf.open()
            page = doc.new_page(width=900, height=400)
            page.insert_text((20, 250), "0123456789ABCDEFGH", fontsize=200,
                             fontname="x", fontfile=path)
            pm = page.get_pixmap(dpi=72)
            ink = np.frombuffer(pm.samples, np.uint8).reshape(pm.h, pm.w, pm.n)[:, :, 0] < 128
            top = 250 - np.flatnonzero(ink.any(axis=1)).min()
            with self.subTest(kind=kind):
                self.assertLess(top / 200, 0.72)
                self.assertGreater(top / 200, 0.60)

    def test_environment_folder_comes_first(self):
        old = os.environ.get("PARTITOR_FONTS")
        os.environ["PARTITOR_FONTS"] = "/tmp/fonts-example"
        try:
            self.assertEqual(pt.font_dirs()[0], Path("/tmp/fonts-example"))
        finally:
            if old is None:
                os.environ.pop("PARTITOR_FONTS", None)
            else:
                os.environ["PARTITOR_FONTS"] = old

    def test_every_font_kind_loads_from_the_repo_not_the_fallback(self):
        # the fallback (built-in Times, file None) would change every drawn page
        root = Path(HERE).parent
        for kind in pt.FONT_FILES:
            with self.subTest(kind=kind):
                name, path, _ = pt._font(kind)
                self.assertIsNotNone(path, f"{kind}: font file not found, fallback used")
                self.assertEqual(Path(path).parent, root / "share" / "fonts")


@needs_deps
class TestLinesFileCompatibility(unittest.TestCase):
    """Saved lines (.lines) pickle Strip and RestRun. After the move they live in
    partitor.model; files of earlier engines say __main__. Both must load."""

    FIXTURE = Path(HERE, "data", "lines-0.4.2.lines")

    def test_a_file_written_before_the_move_loads(self):
        import gzip
        with gzip.open(self.FIXTURE, "rb") as fh:
            self.assertIn(b"__main__", fh.read())            # the fixture holds the old path
        d = pt.load_lines(self.FIXTURE)
        self.assertEqual(d["format"], pt.LINES_FORMAT)
        self.assertEqual(d["name"], "A")
        self.assertTrue(d["strips"])
        for st in d["strips"]:
            self.assertIs(type(st), pt.Strip)
            self.assertEqual(st.__class__.__module__, "partitor.model")

    def test_one_changed_bit_is_refused(self):
        import random
        img = np.random.default_rng(3).integers(0, 2, (80, 900)).astype(bool)
        st = pt.Strip(img, 5, 20, 40, 5.0, np.zeros_like(img))
        random.seed(7)
        with tempfile.TemporaryDirectory() as tmp:
            f = Path(tmp, "a.lines")
            for trial in range(200):
                pt.save_lines(f, "A", 400, {}, {"gap": 10.0}, [st, st])
                b = bytearray(f.read_bytes())
                i = random.randrange(40, len(b) - 8)
                b[i] ^= 1 << random.randrange(8)
                f.write_bytes(bytes(b))
                try:
                    d = pt.load_lines(f)
                except ValueError:
                    continue                                # refused: the wanted result
                self.assertTrue(all(np.array_equal(x.img, img) for x in d["strips"]), trial)

    def test_a_damaged_file_is_refused_at_once_wherever_the_bit_is(self):
        import signal
        img = np.random.default_rng(3).integers(0, 2, (80, 900)).astype(bool)
        st = pt.Strip(img, 5, 20, 40, 5.0, np.zeros_like(img))

        def stuck(*_a):
            raise AssertionError("load_lines did not end")
        old = signal.signal(signal.SIGALRM, stuck)
        try:
            with tempfile.TemporaryDirectory() as tmp:
                f = Path(tmp, "a.lines")
                pt.save_lines(f, "A", 400, {}, {"gap": 10.0}, [st, st])
                raw = f.read_bytes()
                for i in range(max(40, len(raw) - 1200), len(raw) - 8):    # the end of the stream, where pickle once hung
                    for bit in (0, 5, 6, 7):
                        b = bytearray(raw)
                        b[i] ^= 1 << bit
                        f.write_bytes(bytes(b))
                        signal.alarm(5)
                        try:
                            d = pt.load_lines(f)
                        except ValueError:
                            pass                                # refused: the wanted result
                        else:                                   # a bit that changes nothing (padding): the same strips
                            self.assertTrue(all(np.array_equal(x.img, img) for x in d["strips"]), i)
                        finally:
                            signal.alarm(0)
        finally:
            signal.signal(signal.SIGALRM, old)

    def _two_strips(self):
        img = np.zeros((40, 300), bool)
        return [pt.Strip(img, 5, 20, 30, 5.0, np.zeros_like(img), bar_no=n) for n in (12, 17)]

    def test_saved_lines_hold_no_profile_cache(self):
        st = self._two_strips()
        pt.pitch_terms(st, {"clearance": 1.0})
        self.assertTrue(all(hasattr(s, "_prof") for s in st))
        with tempfile.TemporaryDirectory() as tmp:
            f = Path(tmp, "x.lines")
            pt.save_lines(f, "Alto", 400, {}, {"paper": "letter"}, st)
            back = pt.load_lines(f)["strips"]
        self.assertEqual(len(back), 2)
        self.assertFalse(any(hasattr(s, "_prof") for s in back))
        self.assertTrue(all(hasattr(s, "_prof") for s in st))      # the caller's strips keep theirs

    def test_old_lines_file_with_profile_cache_is_cleaned(self):
        import gzip
        import pickle
        st = self._two_strips()
        for s in st:
            s._prof = ("old", "old", "old")
        payload = {"format": pt.LINES_FORMAT, "fields": pt.strip_fields(), "version": "0.8.73",
                   "name": "Alto", "dpi": 400, "meta": {}, "opts": {}, "strips": st}
        with tempfile.TemporaryDirectory() as tmp:
            f = Path(tmp, "old.lines")
            with gzip.open(f, "wb") as fh:
                pickle.dump(payload, fh)
            with gzip.open(f, "rb") as fh:
                self.assertIn(b"_prof", fh.read())               # the file holds the cache
            back = pt.load_lines(f)["strips"]
        self.assertFalse(any(hasattr(s, "_prof") for s in back))

    def test_a_new_file_names_the_model_module_and_loads(self):
        import gzip
        st = [pt.Strip(np.zeros((10, 30), bool), 0, 2, 6, 2.0, np.zeros((10, 30), bool))]
        with tempfile.TemporaryDirectory() as tmp:
            f = Path(tmp, "x.lines")
            pt.save_lines(f, "Alto", 400, {}, {"paper": "letter"}, st)
            with gzip.open(f, "rb") as fh:
                raw = fh.read()
            self.assertIn(b"partitor.model", raw)
            self.assertNotIn(b"__main__", raw)
            self.assertIs(type(pt.load_lines(f)["strips"][0]), pt.Strip)

    def test_a_file_from_before_a_field_gets_its_default(self):
        """rest_labels came after the fixture: the old lines have none, and load."""
        d = pt.load_lines(self.FIXTURE)
        for st in d["strips"]:
            self.assertEqual(st.rest_labels, [])
            self.assertEqual((st.rest_in, st.rest_out), (0, 0))
            self.assertEqual(st.rest_bar, "engraved")        # 0.8.31: the H-bar look of a line saved before

    def test_a_file_with_an_unknown_field_is_refused(self):
        import gzip
        import pickle
        st = [pt.Strip(np.zeros((10, 30), bool), 0, 2, 6, 2.0, np.zeros((10, 30), bool))]
        with tempfile.TemporaryDirectory() as tmp:
            f = Path(tmp, "x.lines")
            pt.save_lines(f, "Alto", 400, {}, {"paper": "letter"}, st)
            with gzip.open(f, "rb") as fh:
                d = pt._LinesUnpickler(fh).load()
            d["fields"] = list(d["fields"]) + ["from_the_future"]
            with gzip.open(f, "wb") as fh:
                pickle.dump(d, fh)
            with self.assertRaises(ValueError) as cm:
                pt.load_lines(f)
            self.assertIn("another partitor", str(cm.exception))

    def test_a_saved_line_keeps_its_merged_rest_counts(self):
        st = [pt.Strip(np.zeros((10, 30), bool), 0, 2, 6, 2.0, np.zeros((10, 30), bool),
                       rest_labels=[(12.0, "3")])]
        with tempfile.TemporaryDirectory() as tmp:
            f = Path(tmp, "x.lines")
            pt.save_lines(f, "Alto", 400, {}, {"paper": "letter"}, st)
            self.assertEqual(pt.load_lines(f)["strips"][0].rest_labels, [(12.0, "3")])

    def test_reader_accepts_old_and_package_paths_for_the_two_classes_only(self):
        import pickle
        u = pt._LinesUnpickler(io.BytesIO(b""))
        for module in ("__main__", "partitor", "pt", "partitor.model", "partitor.later"):
            for name, cls in (("Strip", pt.Strip), ("RestRun", pt.RestRun)):
                with self.subTest(module=module, name=name):
                    self.assertIs(u.find_class(module, name), cls)
        for module, name in (("os", "system"), ("builtins", "eval"), ("partitor.model", "PageResult"),
                             ("partitor.model", "Staff"), ("partitorx.model", "Strip"),
                             ("evil.partitor", "Strip"), ("subprocess", "run")):
            with self.subTest(module=module, name=name):
                with self.assertRaises(pickle.UnpicklingError):
                    u.find_class(module, name)

    def test_os_system_in_a_lines_file_is_refused(self):
        import gzip
        import pickle

        class Evil:
            def __reduce__(self):
                return (os.system, ("true",))
        with tempfile.TemporaryDirectory() as tmp:
            f = Path(tmp, "bad.lines")
            with gzip.open(f, "wb") as g:
                pickle.dump({"format": pt.LINES_FORMAT, "x": Evil()}, g)
            with self.assertRaises(ValueError) as cm:
                pt.load_lines(f)
            self.assertIn("not allowed in a lines file", str(cm.exception))


@needs_deps
class TestRenderAndLinesModules(unittest.TestCase):
    """Step M4: `lines` and `render` own their names. State and patched names follow rule R1
    (docs/DESIGN.md section 12.3)."""

    def three_system_strips(self):
        img = np.zeros((300, 400), bool)
        for t in (40, 120, 200):
            for k in range(5):
                img[t + 10 * k, :] = True
        g = pt.Strip(img, 0, 40, 240, 10.0, np.zeros_like(img))
        g.staff_labels = [("A", 40, 80), ("B", 120, 160), ("C", 200, 240)]
        return [g, g]

    def system_height(self):
        opts = {**pt.LAYOUT_DEFAULTS, "gap": 6.0}
        pages, _ = pt.plan_pages(self.three_system_strips(), 400, opts, False)
        self.assertEqual(len(pages), 1)
        (_, y0), (_, y1) = pages[0]
        return y1 - y0

    def test_system_gap_last_is_read_in_render_and_the_view_writes_to_it(self):
        """A patch of render.SYSTEM_GAP_LAST changes the plan (the fake is in force). The test
        view `pt` writes to the owner, so the same patch through `pt` has the same effect; a
        name that no module defines is refused (a typo cannot make a dead patch)."""
        spread = self.system_height()
        with mock_attr(render, "SYSTEM_GAP_LAST", pt.SYSTEM_GAP_FACTOR):
            self.assertEqual(render.SYSTEM_GAP_LAST, pt.SYSTEM_GAP_FACTOR)
            plain = self.system_height()
        self.assertGreater(spread, plain)
        old = render.SYSTEM_GAP_LAST
        with mock_attr(pt, "SYSTEM_GAP_LAST", pt.SYSTEM_GAP_FACTOR):
            self.assertEqual(render.SYSTEM_GAP_LAST, pt.SYSTEM_GAP_FACTOR)    # reached the owner
            self.assertEqual(self.system_height(), plain)
        self.assertEqual(render.SYSTEM_GAP_LAST, old)
        self.assertEqual(self.system_height(), spread)
        with self.assertRaises(AttributeError):
            pt.SYSTEM_GAP_LAST_TYPO = 1
        self.assertEqual(self.system_height(), spread)

    def test_last_render_is_state_of_render_and_changed_in_place(self):
        """render_part fills render.LAST_RENDER; the script shares the same dict (never rebound)."""
        import ast
        self.assertIs(pt.LAST_RENDER, render.LAST_RENDER)
        self.assertIs(pt._LOGO_WARNED, render._LOGO_WARNED)
        img = np.zeros((100, 400), bool)
        for k in range(5):
            img[40 + 10 * k, :] = True
        strips = [pt.Strip(img.copy(), 0, 40, 80, 10.0, np.zeros_like(img)) for _ in range(3)]
        opts = {**pt.LAYOUT_DEFAULTS, "scale": 2.0, "gap": 6.0, "gutter": 6.0}
        render.LAST_RENDER.clear()
        with tempfile.TemporaryDirectory() as tmp:
            n = pt.render_part("X", strips, {"title": "T"}, 400, opts, Path(tmp, "p.pdf"))
        self.assertIn("turns", render.LAST_RENDER)
        self.assertEqual(render.LAST_RENDER["content"] + int(render.LAST_RENDER["title_page"]), n)
        self.assertIs(pt.LAST_RENDER, render.LAST_RENDER)
        with open(os.path.join(LIB, "partitor", "render.py"), encoding="utf-8") as fh:
            tree = ast.parse(fh.read())
        self.assertEqual([n_ for n_ in ast.walk(tree) if isinstance(n_, ast.Global)], [])
        binds = [n_ for n_ in tree.body if isinstance(n_, (ast.Assign, ast.AnnAssign))
                 and any(isinstance(t, ast.Name) and t.id == "LAST_RENDER"
                         for t in (n_.targets if isinstance(n_, ast.Assign) else [n_.target]))]
        self.assertEqual(len(binds), 1)

    def test_lines_unpickler_and_file_functions_belong_to_lines(self):
        """The reader class, the writer and the reader of .lines files live in `lines`; a class path
        of the new module (partitor.lines) is accepted like every partitor.* path."""
        self.assertEqual(lines._LinesUnpickler.__module__, "partitor.lines")
        self.assertIs(pt._LinesUnpickler, lines._LinesUnpickler)
        self.assertIs(pt.load_lines, lines.load_lines)
        u = lines._LinesUnpickler(io.BytesIO(b""))
        for module in ("__main__", "partitor", "pt", "partitor.model", "partitor.lines", "partitor.render"):
            with self.subTest(module=module):
                self.assertIs(u.find_class(module, "Strip"), pt.Strip)
        d = lines.load_lines(Path(HERE, "data", "lines-0.4.2.lines"))
        self.assertEqual(d["format"], lines.LINES_FORMAT)
        self.assertTrue(d["strips"])

    def test_page_turn_costs_stay_in_typography_and_render_reads_them_from_there(self):
        """Decision of step M4: the turn costs are constants of typography; `render` imports them by name
        (nothing rebinds or patches them), so the two modules never hold different values."""
        from partitor import typography
        for name in ("TURN_BAD", "TURN_HARD", "TURN_MOVE", "PAGE_COST", "SHORT_LAST", "FILL_COST",
                     "REPAGE_FILL", "REST_TURN_MIN"):
            with self.subTest(name=name):
                self.assertIs(getattr(render, name), getattr(typography, name))



@needs_deps
class TestLogoInLibrary(unittest.TestCase):
    """0.6.0: the logo may be a file `logo.png` in the library folder (DESIGN.md §5.5).
    `build` finds it and gives it to `render` as opts["_logo_file"]; PARTITOR_LOGO wins."""

    def test_unreadable_library_folder_gives_a_warning_not_a_traceback(self):
        """0.10.2: library_logo on a folder this user may not enter: None and one warning."""
        d = Path(self.tmp.name, "locked")
        d.mkdir()
        d.chmod(0)
        self.addCleanup(d.chmod, 0o755)
        if os.access(d, os.R_OK | os.X_OK):
            self.skipTest("this user ignores the folder mode (root)")
        pt._reset_counts()
        self.assertIsNone(pt.library_logo(d))
        self.assertEqual(len(pt._WARNINGS), 1)
        self.assertIn("library folder not readable", pt._WARNINGS[0])

    def test_the_layout_help_names_both_logo_sources(self):
        """The `logo` line of the layout help (copied into every layout.yaml and score.yaml)
        names PARTITOR_LOGO and the library file."""
        text = pt.LAYOUT_HELP
        i = text.index("#   logo:")
        entry = text[i:text.index("#   min_staff_mm", i)]
        self.assertIn("PARTITOR_LOGO", entry)
        self.assertIn("logo.png in the library folder", entry)

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.env_logo = os.environ["PARTITOR_LOGO"]
        self.env_lib = os.environ.get("PARTITOR_LIBRARY")
        self.addCleanup(self.restore_env)
        self.lib_logo = Path(self.tmp.name, "other.png")
        make_logo_png(self.lib_logo, 200, 300)

    def restore_env(self):
        os.environ["PARTITOR_LOGO"] = self.env_logo
        if self.env_lib is None:
            os.environ.pop("PARTITOR_LIBRARY", None)
        else:
            os.environ["PARTITOR_LIBRARY"] = self.env_lib

    def logo_warnings(self, jobs):
        """Lines '⚠  logo:' of a build of 3 parts with a logo file that is not there."""
        pdf = os.path.join(self.tmp.name, f"s{jobs}.pdf")
        make_score_pdf(pdf, systems=1, staves=3, lyrics=False)
        env = dict(os.environ, PARTITOR_ALLOW_ROOT="1", PARTITOR_JOBS=str(jobs),
                   PARTITOR_LOGO=os.path.join(self.tmp.name, "nowhere.png"))
        run = lambda *a: subprocess.run([sys.executable, SRC, *a], capture_output=True,
                                        text=True, env=env)
        r = run("detect", pdf, "--dpi", "300")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        r = run("build", pdf, "--large", "off")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        return [ln for ln in (r.stdout + r.stderr).splitlines() if "logo:" in ln and "⚠" in ln]

    def test_missing_logo_warns_once_with_workers(self):
        """0.8.90: each render worker warned for itself (3 parts, 3 jobs: 3 times, +1 in the summary)."""
        got = self.logo_warnings(3)
        self.assertEqual(len(got), 2, got)               # the warning and its copy in the summary

    def test_missing_logo_warns_once_with_one_job(self):
        got = self.logo_warnings(1)
        self.assertEqual(len(got), 2, got)

    def test_logo_check_warns_in_the_parent_only_when_pages_carry_a_logo(self):
        os.environ["PARTITOR_LOGO"] = os.path.join(self.tmp.name, "nowhere.png")
        for opts, want in (({}, 1), ({"logo": "off"}, 0)):
            with self.subTest(opts=opts):
                pt._LOGO_WARNED.clear()
                before = len(pt._WARNINGS)
                with contextlib.redirect_stdout(io.StringIO()):
                    render.logo_check(opts)
                    render.logo_check(opts)                  # a second call: no second warning
                self.assertEqual(len(pt._WARNINGS) - before, want)
        pt._LOGO_WARNED.clear()

    def strips(self, n):
        return TestBatchExtras.strips(self, n)

    def render_part(self, opts_extra, out_name="p.pdf"):
        opts = {**pt.LAYOUT_DEFAULTS, "scale": 2.0, "gap": 6.0, **opts_extra}
        out = Path(self.tmp.name, out_name)
        with contextlib.redirect_stdout(io.StringIO()) as buf:
            n = pt.render_part("X", self.strips(40), {"title": "T"}, 400, opts, out)
        return n, self.logo_counts(out), buf.getvalue()

    @staticmethod
    def logo_counts(pdf):
        """Per page: images with the aspect of one of the two test logos (the music strips differ)."""
        asp = [200 / 300, 400 / 457]
        return [sum(1 for i in p.get_image_info()
                    if any(abs(i["width"] / i["height"] - a) < 0.01 for a in asp))
                for p in pymupdf.open(pdf)]

    def test_library_file_is_found_by_name_in_the_root(self):
        root = Path(self.tmp.name, "lib")
        root.mkdir()
        self.assertIsNone(pt.library_logo(root))
        (root / "logo.png").write_bytes(b"x")
        self.assertEqual(pt.library_logo(root), root / "logo.png")
        self.assertEqual(library.LOGO_FILE, "logo.png")

    def test_no_setting_and_no_library_file_means_no_logo(self):
        del os.environ["PARTITOR_LOGO"]
        self.assertIsNone(pt.logo_path({}))
        self.assertFalse(pt.logo_wanted({}))
        n, images, _ = self.render_part({})
        self.assertEqual((len(images), sum(images)), (n, 0))

    def test_library_file_gives_a_logo_when_the_setting_is_unset(self):
        del os.environ["PARTITOR_LOGO"]
        opts = {"_logo_file": str(self.lib_logo)}
        self.assertEqual(pt.logo_path(opts), self.lib_logo)
        self.assertTrue(pt.logo_wanted(opts))
        n, images, _ = self.render_part(opts)
        self.assertEqual([images[0], images[-1]], [1, 1])        # title page and back page
        self.assertEqual(sum(images[1:-1]), 0)

    def test_setting_wins_over_the_library_file(self):
        opts = {"_logo_file": str(self.lib_logo)}
        self.assertEqual(pt.logo_path(opts), Path(self.env_logo))
        pix = pymupdf.Pixmap(self.env_logo)
        n, images, _ = self.render_part(opts)
        page = pymupdf.open(Path(self.tmp.name, "p.pdf"))[0]
        asp = [i["width"] / i["height"] for i in page.get_image_info()]
        self.assertTrue(any(abs(a - pix.width / pix.height) < 0.01 for a in asp))
        self.assertFalse(any(abs(a - 200 / 300) < 0.01 for a in asp))

    def test_logo_off_wins_over_both(self):
        for env in (True, False):
            with self.subTest(setting=env):
                if not env:
                    del os.environ["PARTITOR_LOGO"]
                opts = {"_logo_file": str(self.lib_logo), "logo": "off"}
                self.assertFalse(pt.logo_wanted(opts))
                n, images, _ = self.render_part(opts)
                self.assertEqual(sum(images), 0)
                os.environ["PARTITOR_LOGO"] = self.env_logo

    def test_unreadable_library_file_warns_once_and_builds(self):
        del os.environ["PARTITOR_LOGO"]
        bad = Path(self.tmp.name, "bad.png")
        bad.write_text("not a png")
        pt._LOGO_WARNED.clear()
        n, images, out = self.render_part({"_logo_file": str(bad)})
        self.assertGreaterEqual(n, 3)
        self.assertEqual(sum(images), 0)
        self.assertEqual(out.count("logo:"), 1)
        self.assertIn("library logo is not a readable image", out)

    def test_plan_pages_keeps_room_for_the_library_logo_as_for_the_setting(self):
        opts = {**pt.LAYOUT_DEFAULTS, "scale": 2.0, "gap": 6.0}
        plans = {}
        for k in range(30, 60):
            plans[k] = [len(p) for p in pt.plan_pages(self.strips(k), 400, opts, False)[0]]
        del os.environ["PARTITOR_LOGO"]
        lib = {k: [len(p) for p in pt.plan_pages(self.strips(k), 400,
                                                 {**opts, "_logo_file": str(self.lib_logo)}, False)[0]]
               for k in plans}
        self.assertEqual(lib, plans)                       # same room as the setting

    def make_item(self):
        one = Path(self.tmp.name, "page.pdf")
        make_score_pdf(str(one), systems=2, staves=2, labels=("Alto", "Bass"), title="")
        doc = pymupdf.open()
        for _ in range(6):
            doc.insert_pdf(pymupdf.open(str(one)))
        share = Path(self.tmp.name, "share")
        (share / "inbox").mkdir(parents=True)
        item = share / "library" / "2026-10-0001-c-t"
        item.mkdir(parents=True)
        doc.save(str(item / "2026-10-0001-source.pdf"))
        pt.save_item(item, {"id": "2026-10-0001", "slug": "c-t", "created": "2026-10-27"})
        return share, item

    def test_build_and_repage_pass_the_library_file_to_render(self):
        share, item = self.make_item()
        shutil.copy(self.lib_logo, share / "logo.png")
        del os.environ["PARTITOR_LOGO"]
        os.environ["PARTITOR_LIBRARY"] = str(share)
        seen = Path(self.tmp.name, "seen.txt")
        real = render.put_logo

        def spy(page, x, y, h, align="left", opts=None):   # a file: workers fork
            with open(seen, "a") as fh:
                fh.write(f"{(opts or {}).get('_logo_file')}\n")
            return real(page, x, y, h, align, opts)

        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(pt.run_detect(item, None, "T", "C D"), 0)
            d = pt.load_item(item)
            pt.apply_set(d, ["pages=5", "max_staff_mm=8"])
            pt.save_item(item, d)
            with mock_attr(render, "put_logo", spy):
                self.assertEqual(build.run_build(item), 0)
        wanted = str(share / "logo.png")
        self.assertTrue(seen.is_file())
        self.assertEqual(set(seen.read_text().split()), {wanted})
        pdfs = sorted((item / "parts").glob("*.pdf"))
        self.assertTrue(pdfs)
        self.assertTrue(any(sum(self.logo_counts(f)) for f in pdfs))
        for f in (item / "lines").glob("*.lines"):               # never stored
            self.assertNotIn("_logo_file", lines.load_lines(f)["opts"])
        seen.unlink()
        d = pt.load_item(item)
        pt.apply_set(d, ["Alto:breaks=4"])
        pt.mark_pending(d, "Alto:breaks")
        pt.save_item(item, d)
        with contextlib.redirect_stdout(io.StringIO()):
            with mock_attr(render, "put_logo", spy):
                rc = pt._engine_step(pt.cmd_repage,
                                     argparse.Namespace(id="2026-10-0001", parts=["Alto"]))
        self.assertEqual(rc, 0)
        self.assertEqual(set(seen.read_text().split()), {wanted})


@needs_deps
class TestTurnWhere(unittest.TestCase):
    """A page turn is reported as the player reads it: the printed page and the next bar (0.8.17)."""

    def test_the_printed_page_and_the_next_bar(self):
        t = {"pdf_page": 27, "page": "26/30", "bar": None, "next_bar": 45}
        self.assertEqual(pt.turn_where(t), "page 26/30, before bar 45")
        self.assertEqual(pt.turn_where({**t, "next_bar": None, "bar": 44}), "page 26/30, after bar 44")
        self.assertEqual(pt.turn_where({**t, "next_bar": None}), "page 26/30")
        self.assertNotIn("None", pt.turn_where({**t, "next_bar": None}))

    def test_an_older_turn_without_a_printed_page_names_the_pdf_page(self):
        self.assertEqual(pt.turn_where({"pdf_page": 27, "bar": 9, "next_bar": None}),
                         "page (PDF page 27), after bar 9")

    def test_the_turn_text_of_repage_uses_it(self):
        t = {"pdf_page": 27, "page": "26/30", "bar": 44, "next_bar": 45, "rest": 0, "resting": False,
             "ok": False, "manual": False}
        self.assertEqual(pt.turn_text(t), "page 26/30, before bar 45  PLAYING")

    def test_a_render_gives_every_turn_its_printed_page(self):
        import re
        with tempfile.TemporaryDirectory() as d:
            out = Path(d, "p.pdf")
            pt.render_part("P", TestFoldoutRender().music(70), {"title": "T"}, 400,
                           {**TestFoldoutRender.OPTS, "foldouts": "off"}, out)
            tl = pt.LAST_RENDER["turns"]
            self.assertTrue(tl)
            for t in tl:
                self.assertRegex(t["page"], r"^\d+/\d+$")
            pdf = pymupdf.open(out)
            first = int(tl[0]["page"].split("/")[0])
            self.assertIn(tl[0]["page"], pdf[tl[0]["pdf_page"] - 1].get_text())     # the page it names is that page
            self.assertGreaterEqual(first, 1)


@needs_deps
class TestFoldSize(unittest.TestCase):
    """0.8.44 (F7): with `foldouts: on` the size and gap are ranked by the turns of the plan, then its
    fold-outs (layout_turns), not by turns(pages): a fold-out shows three faces with no turn."""

    OPTS = {**pt.LAYOUT_DEFAULTS, "paper": "letter", "foldouts": "on", "logo": "off", "min_staff_mm": 4.0}

    def chosen(self, opts, n=29):
        st = TestRepage().music(n)                          # no rest anywhere
        sc, g, faces = pt.choose_layout(st, 400, opts)
        _, _, plan = pt.layout_plan(st, 400, {**opts, "scale": sc, "gap": g})
        return sc, faces, sum(1 for x in plan.groups if x.turn.cls != "end"), plan.folds

    def test_a_fold_out_that_saves_the_turn_wins(self):
        sc, faces, nturns, folds = self.chosen(self.OPTS)
        self.assertEqual((faces, nturns, folds), (3, 0, 1))   # 0.8.43: 4 faces, 1 turn while playing

    def test_layout_turns_counts_the_plan_with_fold_outs_and_the_pages_without(self):
        st = TestRepage().music(29)
        o = {**self.OPTS, "scale": 2.29, "gap": 7.0}
        self.assertEqual(pt.layout_turns(st, 400, o), (3, (0, 1)))
        n = len(pt.layout_pages(st, 400, {**o, "foldouts": "off"})[0])
        self.assertEqual(pt.layout_turns(st, 400, {**o, "foldouts": "off"}), (n, (pt.turns(n), 0)))

    def test_without_fold_outs_the_choice_does_not_change(self):
        o = {**self.OPTS, "foldouts": "off"}
        st = TestRepage().music(29)
        sc, g, n = pt.choose_layout(st, 400, o)
        self.assertEqual(pt.turns(n), min(pt.turns(len(pt.layout_pages(st, 400, {**o, "scale": s_, "gap": 7.0})[0]))
                                          for s_ in (sc, sc * 0.9, sc * 0.8)))


@needs_deps
class TestPagesReport(unittest.TestCase):
    """The pages table and `pages --move` (0.8.19)."""

    def music(self, n=40, rests=()):
        return TestRepage().music(n, rests)

    OPTS = {**pt.LAYOUT_DEFAULTS, "paper": "letter", "scale": 1.0, "turns": "rest", "title_page": "off"}

    def test_the_last_bar_of_a_line_without_bar_numbers_is_the_one_before_the_next_line(self):
        a = dataclasses.replace(TestRepage.line(bars=(5, 8)), bar_nums=[], bar_no=5)
        b = dataclasses.replace(TestRepage.line(bars=(9, 12)), bar_nums=[], bar_no=9)
        c = dataclasses.replace(TestRepage.line(bars=(1, 4)), bar_nums=[], bar_no=1, movement=True)
        spans = pt.line_spans([a, b, c])
        self.assertEqual(spans[0], (5, 8))                       # next line starts at 9
        self.assertEqual(spans[1], (9, None))                    # a movement starts again at 1: unknown
        self.assertEqual(spans[2], (1, None))

    def test_a_break_after_a_bar_works_on_lines_cut_by_re_flow(self):
        st = [dataclasses.replace(TestRepage.line(bars=(1 + 4 * k, 4 + 4 * k)), bar_nums=[], bar_no=1 + 4 * k)
              for k in range(6)]
        out, warn = pt.break_lines(st, [12])
        self.assertEqual((out, warn), ([3], []))                 # the line of bars 9-12 is line 2; break before line 3

    def test_the_report_has_a_row_per_page_and_covers_every_line(self):
        st = self.music(40, rests={9, 17, 25, 33})
        rows = pt.page_report(st, 400, self.OPTS)
        self.assertEqual(rows[0]["i"], 0)
        self.assertEqual(rows[-1]["j"], len(st))
        self.assertEqual(sum(r["systems"] for r in rows), len(st))
        for a, b in zip(rows, rows[1:]):
            self.assertEqual(a["j"], b["i"])
        self.assertTrue(all(r["free"] >= 0.0 for r in rows))
        self.assertTrue(all(r["page"] for r in rows))
        self.assertEqual(sum(1 for r in rows if r["turn"] is not None) >= 1, True)

    def test_a_manual_break_is_marked_and_ends_its_page(self):
        st = self.music(40)
        rows = pt.page_report(st, 400, self.OPTS)
        first = rows[0]
        bar = first["last"] - 4 if first["systems"] > 1 else None
        if bar is None:
            self.skipTest("first page has one line")
        rows2 = pt.page_report(st, 400, {**self.OPTS, "breaks": [bar]})
        marked = [r for r in rows2 if r["manual"]]
        self.assertEqual(len(marked), 1)
        self.assertEqual(marked[0]["last"], bar)

    def test_the_turn_words(self):
        w = cli_items._turn_word
        self.assertEqual(w(None), "-")
        self.assertEqual(w({"resting": True, "rest": 7, "ok": True}), "rest 7")
        self.assertEqual(w({"resting": False, "ok": True}), "section")
        self.assertEqual(w({"resting": False, "ok": False}), "PLAYING")
        self.assertEqual(w({"resting": False, "ok": True, "movement": True}), "movement")

    def test_a_part_with_no_rest_has_a_turn_while_playing_in_the_report(self):
        rows = pt.page_report(self.music(50), 400, self.OPTS)          # no rests anywhere, 3 pages
        words = [cli_items._turn_word(r["turn"]) for r in rows if r["turn"] is not None]
        self.assertIn("PLAYING", words)
        two = pt.page_report(self.music(30), 400, self.OPTS)           # 2 pages lie side by side (0.8.42)
        self.assertEqual(len(two), 2)
        self.assertEqual([r["turn"] for r in two], [None, None])

    def test_the_pages_command_shows_the_table_and_moves_a_system(self):
        with tempfile.TemporaryDirectory() as tmp:
            one = Path(tmp, "page.pdf")
            make_score_pdf(str(one), systems=2, staves=2, labels=("Alto", "Bass"), title="")
            doc = pymupdf.open()
            for _ in range(6):
                doc.insert_pdf(pymupdf.open(str(one)))
            share = Path(tmp, "share")
            (share / "inbox").mkdir(parents=True)
            item = share / "library" / "2026-10-0001-c-t"
            item.mkdir(parents=True)
            doc.save(str(item / "2026-10-0001-source.pdf"))
            pt.save_item(item, {"id": "2026-10-0001", "slug": "c-t", "created": "2026-10-27"})
            with contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(pt.run_detect(item, None, "T", "C D"), 0)
                d = pt.load_item(item)
                pt.apply_set(d, ["pages=5", "max_staff_mm=8"])
                pt.save_item(item, d)
                self.assertEqual(build.run_build(item), 0)
            old_share = os.environ.get("PARTITOR_LIBRARY")
            os.environ["PARTITOR_LIBRARY"] = str(share)

            def run(**kw):
                buf = io.StringIO()
                with contextlib.redirect_stdout(buf):
                    rc = pt._engine_step(pt.cmd_pages, argparse.Namespace(
                        id="2026-10-0001", part="Alto", move=kw.get("move"), clear=kw.get("clear", False)))
                return rc, buf.getvalue()
            try:
                rc, out = run()
                self.assertEqual(rc, 0, out)
                self.assertIn("turn after it", out)
                rows = [ln.split() for ln in out.splitlines() if "/" in ln[:15] and ln.strip()[:1].isdigit()]
                self.assertTrue(rows, out)
                self.assertEqual(pt.load_item(item).get("layout", {}).get("parts", {}).get("Alto", {}).get("breaks"), None)  # read-only
                page = next((r[0].split("/")[0] for r in rows if int(r[2]) > 1), None)
                self.assertIsNotNone(page, out)
                rc, out = run(move=[f"{page}=1"])
                self.assertEqual(rc, 0, out)
                self.assertTrue(pt.load_item(item)["layout"]["parts"]["Alto"]["breaks"])           # a break was saved
                self.assertIn("[manual]", out)
                rc, out = run(clear=True)
                self.assertEqual(rc, 0, out)
                self.assertNotIn("breaks", pt.load_item(item)["layout"]["parts"]["Alto"])
                self.assertNotIn("[manual]", out)
                rc, out = run(move=["99=1"])                                                    # no such page
                self.assertNotEqual(rc, 0)
            finally:
                if old_share is None:
                    os.environ.pop("PARTITOR_LIBRARY", None)
                else:
                    os.environ["PARTITOR_LIBRARY"] = old_share


class _PagesItem(unittest.TestCase):
    """A built item for the `pages` and `plan` commands. SHEETS pages of SYSTEMS systems."""
    SYSTEMS, SHEETS = 2, 6
    __test__ = False

    @classmethod
    def setUpClass(cls):
        """The item is built once per class (a detect and a build take 25-60 s); each test gets a
        copy of the built share (setUp), so a test still starts from the same clean item (0.8.49)."""
        cls._built = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls._built.cleanup)
        tmp = cls._built.name
        one = Path(tmp, "page.pdf")
        make_score_pdf(str(one), systems=cls.SYSTEMS, staves=2, labels=("Alto", "Bass"), title="")
        doc = pymupdf.open()
        for _ in range(cls.SHEETS):
            doc.insert_pdf(pymupdf.open(str(one)))
        share = Path(tmp, "share")
        (share / "inbox").mkdir(parents=True)
        item = share / "library" / "2026-10-0001-c-t"
        item.mkdir(parents=True)
        doc.save(str(item / "2026-10-0001-source.pdf"))
        pt.save_item(item, {"id": "2026-10-0001", "slug": "c-t", "created": "2026-10-27"})
        with contextlib.redirect_stdout(io.StringIO()):
            if pt.run_detect(item, None, "T", "C D") != 0:
                raise AssertionError("detect of the fixture item failed")
            d = pt.load_item(item)
            pt.apply_set(d, ["pages=30", "max_staff_mm=8"])
            pt.save_item(item, d)
            if build.run_build(item) != 0:
                raise AssertionError("build of the fixture item failed")
        pt._reset_counts()
        cls._share = share

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.share = Path(self.tmp.name, "share")
        shutil.copytree(self._share, self.share, symlinks=True)
        self.item = self.share / "library" / "2026-10-0001-c-t"
        old = os.environ.get("PARTITOR_LIBRARY")
        os.environ["PARTITOR_LIBRARY"] = str(self.share)
        self.addCleanup(lambda: os.environ.pop("PARTITOR_LIBRARY", None) if old is None
                        else os.environ.__setitem__("PARTITOR_LIBRARY", old))

    def run_pages(self, part="Alto", **kw):
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf), contextlib.redirect_stderr(buf):
            rc = pt._engine_step(pt.cmd_pages, argparse.Namespace(
                id="2026-10-0001", part=part, move=kw.get("move"), clear=kw.get("clear", False),
                dry_run=kw.get("dry_run", False)))
        return rc, buf.getvalue()

    def breaks(self):
        return pt.load_item(self.item).get("layout", {}).get("parts", {}).get("Alto", {}).get("breaks")

    def pins(self):
        pin = pt.load_item(self.item).get("layout", {}).get("parts", {}).get("Alto", {}).get("pins")
        return pin["bars"] if pin else None

    def table(self, out):
        """-> {page number: (first bar, last bar)} read from the printed table."""
        rows = [ln.split() for ln in out.splitlines() if "/" in ln[:15] and ln.strip()[:1].isdigit()]
        return {r[0].split("/")[0]: tuple(int(x) for x in r[1].split("-")) for r in rows}

    def multi_page(self):
        rc, out = self.run_pages()
        rows = [ln.split() for ln in out.splitlines() if "/" in ln[:15] and ln.strip()[:1].isdigit()]
        page = next((r[0].split("/")[0] for r in rows if int(r[2]) > 1), None)
        self.assertIsNotNone(page, out)
        return page


@needs_deps
class TestPagesSafety(_PagesItem):
    """0.8.20: `pages` pins earlier pages, takes one move, rolls back, has a dry run."""
    __test__ = True

    def test_all_is_not_one_part(self):
        rc, out = self.run_pages(part="all")
        self.assertNotEqual(rc, 0)
        self.assertNotIn("Traceback", out)
        self.assertIn("one built part", out)

    def test_two_moves_in_one_call_are_refused_and_nothing_is_saved(self):
        page = self.multi_page()
        rc, out = self.run_pages(move=[f"{page}=1", f"{page}=1"])
        self.assertNotEqual(rc, 0)
        self.assertIn("one --move", out)
        self.assertIsNone(self.breaks())

    def test_a_dry_run_saves_nothing(self):
        page = self.multi_page()
        before = (self.item / "score.yaml").read_bytes() if (self.item / "score.yaml").exists() else None
        rc, out = self.run_pages(move=[f"{page}=1"], dry_run=True)
        self.assertEqual(rc, 0, out)
        self.assertIn("dry run", out)
        self.assertIn("[manual]", out)
        self.assertIsNone(self.breaks())
        if before is not None:
            self.assertEqual((self.item / "score.yaml").read_bytes(), before)

    def test_a_failed_repage_puts_the_settings_back(self):
        page = self.multi_page()
        orig = cli_items.cmd_repage
        cli_items.cmd_repage = lambda a: 1
        try:
            rc, out = self.run_pages(move=[f"{page}=1"])
        finally:
            cli_items.cmd_repage = orig
        self.assertNotEqual(rc, 0)
        self.assertIsNone(self.breaks())

    def test_pending_settings_are_named(self):
        d = pt.load_item(self.item)
        pt.mark_pending(d, "Alto:paper")
        pt.save_item(self.item, d)
        rc, out = self.run_pages()
        self.assertIn("not built yet", out)

    def test_the_move_mark_needs_room_on_the_next_page(self):
        def row(page, free, systems=3, turn_ok=False):
            return {"page": page, "first": 1, "last": 9, "systems": systems, "free": free,
                    "manual": False, "role": "normal", "turn": {"resting": False, "ok": turn_ok}}
        for free, shown in ((0.2, False), (1.5, True)):
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                cli_items.pages_table("A", [row("1/2", 0.0), row("2/2", free)])
            self.assertEqual("move a system?" in buf.getvalue(), shown, buf.getvalue())


class TestPagesPins(unittest.TestCase):
    """A move must not change earlier pages (0.8.20)."""

    @needs_deps
    def test_pins_limit_the_pages_and_are_marked_apart_from_breaks(self):
        T = TestPagesReport("test_the_turn_words")
        st = T.music(60, rests={9, 17, 25, 33, 41, 49})
        base = pt.page_report(st, 400, T.OPTS)
        bar = pt.line_spans(st)[base[0]["j"] - 2][1]                     # one line earlier than now
        pinned = pt.page_report(st, 400, {**T.OPTS, "_pins": [bar]})
        broken = pt.page_report(st, 400, {**T.OPTS, "breaks": [bar]})
        self.assertNotEqual([r["j"] for r in broken], [r["j"] for r in base])
        self.assertEqual([r["j"] for r in pinned], [r["j"] for r in broken])   # the same limit
        self.assertEqual([r["pin"] for r in pinned], [r["manual"] for r in broken])
        self.assertFalse(any(r["manual"] for r in pinned))
        both = pt.page_report(st, 400, {**T.OPTS, "breaks": [bar], "_pins": [bar]})
        self.assertEqual([r["manual"] for r in both], [r["manual"] for r in broken])
        self.assertFalse(any(r["pin"] for r in both))                        # a break wins the mark

    @needs_deps
    def test_lines_sig_follows_the_bar_spans_of_the_lines(self):
        T = TestPagesReport("test_the_turn_words")
        st = T.music(20)
        self.assertEqual(pt.lines_sig(st), pt.lines_sig(T.music(20)))
        self.assertNotEqual(pt.lines_sig(st), pt.lines_sig(T.music(21)))
        self.assertNotEqual(pt.lines_sig(st), pt.lines_sig(st[:-1]))

    @needs_deps
    def test_a_trial_break_on_the_last_page_changes_earlier_pages_unless_pinned(self):
        T = TestPagesReport("test_the_turn_words")
        st = T.music(60, rests={9, 17, 25, 33, 41, 49})
        base = pt.page_report(st, 400, T.OPTS)
        last = base[-2]
        bar = pt.line_spans(st)[last["j"] - 2][1]
        free = pt.page_report(st, 400, {**T.OPTS, "breaks": [bar]})
        pins = [r["last"] for r in base if r["j"] < last["j"]]
        pinned = pt.page_report(st, 400, {**T.OPTS, "breaks": sorted(set(pins) | {bar})})
        self.assertNotEqual([r["j"] for r in free[:3]], [r["j"] for r in base[:3]])   # the defect
        self.assertEqual([r["j"] for r in pinned[:len(base) - 2]], [r["j"] for r in base[:-2]])


@needs_deps
class TestPagesPinning(_PagesItem):
    """0.8.20: a move on a part with many pages keeps the earlier pages (the command, end to end).
    0.8.21: `plan` keeps the manual breaks in its estimates."""
    SYSTEMS, SHEETS = 3, 14
    __test__ = True

    def test_a_move_pins_the_earlier_pages_and_they_do_not_change(self):
        rc, out = self.run_pages()
        before = self.table(out)
        self.assertGreaterEqual(len(before), 5, out)
        last = str(len(before))
        rc, out = self.run_pages(move=[f"{last}=1"])          # the last system of the last page to a new page
        self.assertEqual(rc, 0, out)
        after = self.table(out)
        self.assertEqual(len(after), len(before) + 1, out)
        saved = set(self.breaks() or []) | set(self.pins() or [])
        for p in before:
            if p != last:
                self.assertEqual(after[p], before[p], out)     # earlier pages: the same bars
                self.assertIn(before[p][1], saved)             # and pinned (0.8.39: a pin or a break)
        rc, out = self.run_pages(clear=True)
        self.assertEqual(self.table(out), before)              # --clear brings back the first paging

    def test_a_move_saves_one_break_and_the_pins_apart(self):
        """0.8.39: the pins of a move were saved as breaks, and a later build with other lines
        kept them (a break inside a line, short pages). Now: one break, the pins on their own."""
        before = self.table(self.run_pages()[1])
        last = str(len(before))
        rc, out = self.run_pages(move=[f"{last}=1"])
        self.assertEqual(rc, 0, out)
        self.assertEqual(len(self.breaks()), 1, out)                  # the move only
        self.assertTrue(self.pins(), out)
        self.assertFalse(set(self.breaks()) & set(self.pins()))
        self.assertIn("[pin]", out)
        self.assertIn("[manual]", out)
        self.assertIn("pinned (page ends kept for the move)", out)
        rc, out = self.run_pages(clear=True)
        self.assertIsNone(self.breaks())
        self.assertIsNone(self.pins())
        self.assertNotIn("[pin]", out)

    def test_pins_made_for_other_lines_are_dropped_by_repage_and_breaks_stay(self):
        before = self.table(self.run_pages()[1])
        self.run_pages(move=[f"{len(before)}=1"])
        d = pt.load_item(self.item)
        pt.set_pins(d, "Alto", self.pins(), "other-lines")              # as if the lines changed
        pt.save_item(self.item, d)
        rc, out = self.run_pages()
        self.assertNotIn("[pin]", out)                                   # not applied
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf), contextlib.redirect_stderr(buf):
            rc = pt._engine_step(pt.cmd_repage, argparse.Namespace(id="2026-10-0001", parts=["Alto"]))
        self.assertEqual(rc, 0, buf.getvalue())
        self.assertIn("pins) are dropped; your breaks stay", buf.getvalue())
        self.assertIsNone(self.pins())
        self.assertEqual(len(self.breaks()), 1)

    def test_a_move_up_to_a_page_with_no_room_is_refused(self):
        rc, out = self.run_pages()
        self.assertEqual(rc, 0, out)
        rc, out = self.run_pages(move=["2=-1"])               # every page is full
        self.assertNotEqual(rc, 0)
        self.assertIn("no room", out)
        self.assertIsNone(self.breaks())

    def test_plan_keeps_the_manual_breaks_in_its_estimates(self):
        rc, out = self.run_pages(move=[f"{len(self.table(self.run_pages()[1]))}=1"])
        self.assertEqual(rc, 0, out)
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf), contextlib.redirect_stderr(buf):
            pt._engine_step(cli_items.cmd_plan, argparse.Namespace(id="2026-10-0001", words=["Alto"], group=[], all=True))
        txt = buf.getvalue()
        self.assertIn("keep the manual page breaks", txt)
        self.assertNotIn("Traceback", txt)
