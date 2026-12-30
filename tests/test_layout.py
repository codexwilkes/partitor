# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Nathan Wilkes
"""Tests for the clef and key prefix, rests, titles and group layout.

Needs the venv packages (numpy, opencv, pymupdf, PyYAML); without them every test
is skipped. Run with the venv interpreter:

    venv/bin/python3 -m unittest -v tests/test_layout.py

Shared helpers: tests/support.py.
"""
import builtins
import contextlib
import io
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import test_analysis  # noqa: E402  (TestSystemWindow.make_pdf; the module, not the class: no second run)
from support import (  # noqa: E402,F401
    SP,
    SRC,
    build,
    config,
    flow_line,
    make_score_pdf,
    mock_attr,
    needs_deps,
    np,
    pt,
    pymupdf,
    rasterize,
    yaml,
    setUpModule,
    tearDownModule,
)


@needs_deps
class TestRepeatsAndExtras(unittest.TestCase):
    """Repeat signs, composer, letters, movement spacing, large copies."""

    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.pdf = os.path.join(cls.tmp.name, "rep.pdf")

        def extra(page, tops):
            bx = 110 + 170                       # the first barline: make it ':||'
            for t in tops:
                page.draw_line((bx + 2.5, t), (bx + 2.5, t + 4 * SP), width=2.2)
                for yy in (t + 1.5 * SP, t + 2.5 * SP):
                    page.draw_circle((bx - 3.5, yy), 1.0, fill=(0, 0, 0))
            for a, b in zip(tops, tops[1:]):     # through the system, as engraved
                if b - a < 20 * SP:
                    page.draw_line((bx, a + 4 * SP), (bx, b), width=0.8)
                    page.draw_line((bx + 2.5, a + 4 * SP), (bx + 2.5, b), width=2.2)
            w = pymupdf.get_text_length("J. Tester", fontsize=10)
            page.insert_text((560 - w, tops[0] - 30), "J. Tester", fontsize=10)
        make_score_pdf(cls.pdf, extra=extra, lyrics=False)
        cls.res = pt.analyse_page(pymupdf.open(cls.pdf)[0], 0, 400, 0)

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def test_end_repeat_found_on_every_system(self):
        for g in self.res.barlines:
            self.assertIn((0, "end"), self.res.repeats[g])
        self.assertEqual(self.res.gate, [])

    def test_composer_from_page(self):
        self.assertEqual(self.res.composer, "J. Tester")

    def test_plain_barlines_and_mensurstriche_are_not_repeats(self):
        res = pt.analyse_page(pymupdf.open(test_analysis.TestSystemWindow.make_pdf(self.tmp.name))[0], 0, 400, 0)
        self.assertTrue(all(not v for v in res.repeats.values()), res.repeats)

    def strip(self, **kw):
        img = np.zeros((120, 600), bool)
        for k in range(5):
            img[40 + 10 * k, :] = True
        return pt.Strip(img, 0, 40, 80, 10.0, np.zeros_like(img), **kw)

    def test_rehearsal_box_above_staff_and_number_beside_it(self):
        s = self.strip(bar_no=12, marks=[(0, "A"), (300, "B")])
        boxes = pt.reh_boxes(s)
        self.assertEqual([b[4] for b in boxes], ["A", "B"])
        self.assertTrue(all(b[3] <= 40 - 10 for b in boxes))     # above the staff
        self.assertGreater(pt.bar_x(s), boxes[0][2])              # number right of A

    def test_movement_gets_double_leading(self):
        opts = {**pt.LAYOUT_DEFAULTS}
        p = pt.pitches([self.strip(), self.strip(), self.strip(movement=True)], opts)
        self.assertAlmostEqual(p[1] - p[0], opts["gap"] * 10)

    def test_large_copies(self):
        with tempfile.TemporaryDirectory() as d:
            for paper, size, marks in (("letter", (792.0, 1224.0), 1), ("a4", (841.89, 1190.55), 0)):
                src = Path(d, f"{paper}.pdf")
                doc = pymupdf.open()
                doc.new_page(width=pt.PAPER[paper][0], height=pt.PAPER[paper][1])
                doc.save(src)
                out = pt.large_copy(src, paper)
                big = pymupdf.open(out)[0]
                with self.subTest(paper=paper):
                    self.assertAlmostEqual(big.rect.width, size[0], places=1)
                    self.assertAlmostEqual(big.rect.height, size[1], places=1)
                    lines = [dr for dr in big.get_drawings()]
                    self.assertEqual(len(lines), marks)
                    if marks:
                        y = 792.0 * 792.0 / 612.0
                        self.assertAlmostEqual(lines[0]["rect"].y0, y, delta=0.5)
                        self.assertAlmostEqual(lines[0]["rect"].width, size[0], delta=0.5)

    def test_large_copy_cutline_choices(self):
        with tempfile.TemporaryDirectory() as d:
            src = Path(d, "p.pdf")
            doc = pymupdf.open()
            doc.new_page(width=612.0, height=792.0)
            doc.save(src)
            got = {}
            for c in ("dotted", "marks", "off"):
                got[c] = pymupdf.open(pt.large_copy(src, "letter", c))[0].get_drawings()
        self.assertEqual([len(got[c]) for c in ("dotted", "marks", "off")], [1, 2, 0])
        self.assertLess(got["marks"][0]["rect"].width, 100)

    def test_large_copy_cut_line_is_dotted(self):
        with tempfile.TemporaryDirectory() as d:
            src = Path(d, "p.pdf")
            doc = pymupdf.open()
            doc.new_page(width=612.0, height=792.0)
            doc.save(src)
            dr = pymupdf.open(pt.large_copy(src, "letter"))[0].get_drawings()
        self.assertEqual(len(dr), 1)
        self.assertTrue(dr[0].get("dashes"), dr[0].get("dashes"))
        self.assertNotIn("[] 0", dr[0]["dashes"])


@needs_deps
class TestPrefixes(unittest.TestCase):
    """The clef and key prefix of each line (DESIGN.md §4.2 item 2; the rest merge and the cues
    use it), and the expand step and the `reflow` key after the removal of re-flow (0.39.0)."""

    def lines(self):
        return [flow_line([(70, 44), (110, 60)], [100, 140, 198], key=True, first=True),
                flow_line([(75, 60), (120, 52)], [105, 150, 198], key=True),
                flow_line([(72, 52), (125, 44)], [110, 160, 198], key=True)]

    def test_prefix_ends_after_the_key_signature(self):
        pre = pt.find_prefixes(self.lines())
        for i, p in enumerate(pre):
            with self.subTest(line=i):
                self.assertIsNotNone(p)
                self.assertEqual(p[1], i)                 # own prefix
                self.assertTrue(54 <= p[0] <= 60, p)      # after the last key stroke (x 52-53)

    def test_key_change_line_is_never_cut(self):
        ls = self.lines() + [flow_line([(70, 60)], [100, 198])]   # no key signature
        self.assertIsNone(pt.find_prefixes(ls)[3])

    def test_damaged_clef_of_a_part_takes_the_prefix_when_the_key_agrees(self):
        """0.8.32: one-staff lines too. A faded clef stops the exact test after a few px; the
        key signature still agrees with the two nearest lines, so the line is cut."""
        lone = flow_line([(72, 52), (125, 44)], [110, 160, 198], key=True)
        lone.img[28:94, 13:16] = False                       # the middle stroke of the clef is gone
        ls = self.lines() + [lone]
        self.assertLess(pt._diverge(lone, ls[0]), 3 * lone.sp)
        pre = pt.find_prefixes(ls)
        self.assertEqual(pre.borrowed, {3: 2})
        self.assertEqual(pre[3], (0, 2))                    # the clef and key of line 2
        nokey = flow_line([(72, 52), (125, 44)], [110, 160, 198], key=False)
        nokey.img[28:94, 13:16] = False
        self.assertIsNone(pt.find_prefixes(self.lines() + [nokey])[3])      # a missing key is a key change

    def test_one_line_movement_is_not_cut(self):
        self.assertEqual(pt.find_prefixes([flow_line([(70, 44)], [100, 198], first=True)]),
                         [None])

    def test_blank_after_the_key_ends_the_prefix_even_when_lines_look_alike(self):
        """Every line has the same marks (x 100-128, no gap in them) after the
        key and differs only from x 130 on: the lines look alike for a long
        way, but a blank of 4 sp after the key still ends the key."""
        def mk(dy, first=False):
            s = flow_line([(130, dy)], [170, 198], key=True, first=first)
            for x0 in range(100, 128, 5):            # strokes 2 px apart: no gap of 0.3 sp
                s.img[42:62, x0:x0 + 3] = True
            return s
        ls = [mk(44, True), mk(52), mk(60)]
        for i, p in enumerate(pt.find_prefixes(ls)):
            with self.subTest(line=i):
                self.assertIsNotNone(p)
                self.assertTrue(54 <= p[0] <= 60, p)

    def test_line_without_the_highest_common_gap_takes_a_lower_one(self):
        """Two lines have a time signature after the key (a second gap at x 68),
        the third has none: it keeps its own prefix, ending after the key."""
        def mk(sig, notes):
            s = flow_line(notes, [150, 198], key=True)
            if sig:
                s.img[44:60, 62:65] = True
            return s
        ls = [mk(True, [(90, 44)]), mk(True, [(90, 52)]), mk(False, [(80, 60)])]
        pre = pt.find_prefixes(ls)
        self.assertTrue(all(p is not None for p in pre), pre)
        self.assertTrue(54 <= pre[2][0] <= 60, pre[2])
        self.assertGreater(pre[0][0], pre[2][0])

    def _six_lines(self):
        return self.lines() + [flow_line([(73, 44), (115, 60)], [102, 145, 198], key=True),
                               flow_line([(74, 60), (118, 52)], [104, 150, 198], key=True),
                               flow_line([(71, 52), (121, 44)], [106, 155, 198], key=True)]

    def test_find_prefixes_makes_each_band_once(self):
        """0.8.34: find_prefixes compared each line with 6 neighbours and made the band of both
        lines for each pair (about 15 bands per line). Now one band per line and view."""
        pfx = sys.modules["partitor.prefixes"]
        ls = self._six_lines()
        seen = []
        real = pfx._band_now

        def count(s):
            seen.append(id(s))
            return real(s)
        with mock_attr(pfx, "_band_now", count):
            pre = pt.find_prefixes(ls)
        self.assertTrue(all(p is not None for p in pre))
        self.assertEqual(len(seen), len(set(seen)))          # no band made twice
        self.assertLessEqual(len(seen), 2 * len(ls))

    def test_band_memo_gives_the_same_prefixes_and_ends_with_the_call(self):
        pfx = sys.modules["partitor.prefixes"]
        ls = self._six_lines()
        self.assertEqual(list(pt.find_prefixes(ls)), list(pfx._find_prefixes(ls)))
        self.assertEqual(pfx._BAND_MEMO, {})             # nothing kept after the call
        self.assertTrue(pt._band(ls[0]).flags.writeable)    # outside it: a new array each time

    def test_band_memo_ends_when_find_prefixes_fails(self):
        pfx = sys.modules["partitor.prefixes"]

        def boom(strips):
            pfx._band(strips[0])
            raise RuntimeError("stop")
        with mock_attr(pfx, "_find_prefixes", boom):
            with self.assertRaises(RuntimeError):
                pt.find_prefixes(self._six_lines())
        self.assertEqual(pfx._BAND_MEMO, {})

    def test_prefix_session_makes_each_band_once(self):
        """0.8.88: each call of find_prefixes made every band again, also for the same lines."""
        from dataclasses import replace as dc_replace
        pfx = sys.modules["partitor.prefixes"]
        ls = self._six_lines()
        seen = []
        real = pfx._band_now

        def count(s):
            seen.append(id(s))
            return real(s)
        with mock_attr(pfx, "_band_now", count), pfx.prefix_session():
            pt.find_prefixes(ls)
            n = len(seen)
            pt.find_prefixes([dc_replace(x) for x in ls])    # new Strip objects, same images
            pt.find_prefixes(ls)
        self.assertEqual(len(seen), n)                       # no band made again
        self.assertEqual(len(seen), len(set(seen)))          # one band for each line
        self.assertEqual(pfx._BAND_MEMO, {})              # the session ends empty

    def test_prefix_session_result_is_the_same(self):
        pfx = sys.modules["partitor.prefixes"]
        for ls in (self._six_lines(), self.lines()):
            plain = pt.find_prefixes(ls)
            with pfx.prefix_session():
                first = pt.find_prefixes(ls)
                again = pt.find_prefixes(ls)
            self.assertEqual(list(first), list(plain))
            self.assertEqual(list(again), list(plain))
            self.assertEqual(again.borrowed, plain.borrowed)
            self.assertEqual(first.borrowed, plain.borrowed)

    def test_prefix_session_sees_a_changed_line(self):
        from dataclasses import replace as dc_replace
        pfx = sys.modules["partitor.prefixes"]
        ls = self._six_lines()
        seen = []
        real = pfx._band_now

        def count(s):
            seen.append(id(s.img))
            return real(s)
        with mock_attr(pfx, "_band_now", count), pfx.prefix_session():
            pt.find_prefixes(ls)
            n = len(seen)
            other = ls[2].img.copy()
            other[60:70, 100:104] = ~other[60:70, 100:104]       # another picture, same place
            ls2 = list(ls)
            ls2[2] = dc_replace(ls[2], img=other)
            pre2 = pt.find_prefixes(ls2)
        self.assertGreater(len(seen), n)                     # the changed line is read again
        self.assertIn(id(other), seen[n:])
        self.assertEqual(list(pre2), list(pfx._find_prefixes(ls2)))   # as with no memo at all

    def test_band_ignores_skewed_staff_lines_and_system_barline(self):
        s = flow_line([], [198])
        s.img[40:81, 0:2] = True                      # system barline at the start
        for k in range(5):                            # a slanted staff line, 1 px per 30 px
            for x in range(0, 200, 30):
                s.img[41 + 10 * k, x:x + 30] = True
        b = pt._band(s)
        self.assertFalse(b[:, 0:3].any())
        self.assertFalse(b[:, 30:190].any())          # nothing left between clef and end

    def built(self, staff=5.9, width=5.9, reflow=None):
        lay = {"gap": 10.0}
        if reflow:
            lay["reflow"] = reflow
        return {"layout": lay, "built": {"parts": [
            {"part": "A", "pages": 2, "content_pages": 2, "staff_mm": staff,
             "staff_max_mm": staff, "width_mm": width, "gap": 10.0}]}}

    def test_expand_step_never_suggests_reflow(self):
        """0.39.0: a staff held by the source system width (5.9 mm of 8) gave `reflow=on`; now
        the next step is a wider gap, also when an old item still has reflow=on."""
        self.assertEqual(pt.step_size(self.built(), True), (["gap=11.0"], "staff at full width; more space"))
        self.assertEqual(pt.step_size(self.built(reflow="on"), True)[0], ["gap=11.0"])
        self.assertNotIn("reflow", pt.LAYOUT_DEFAULTS)
        self.assertNotIn("reflow_offer", pt.LAYOUT_DEFAULTS)
        self.assertNotIn("small_mm", pt.LAYOUT_DEFAULTS)

    def test_set_refuses_reflow_on_and_off_drops_an_old_value(self):
        """0.39.0: `reflow=on` is refused with the reason; `reflow=off` removes the value an
        older version stored (item and part); a value that is not there changes nothing."""
        for pair in ("reflow=on", "A:reflow=on", "reflow_offer=on"):
            with self.subTest(pair=pair), self.assertRaises(ValueError) as cm:
                pt.apply_set({"parts": ["A"], "layout": {}}, [pair])
            self.assertIn("re-flow was removed in 0.39.0", str(cm.exception))
            self.assertIn("paper=ledger", str(cm.exception))
        d = {"parts": ["A"], "layout": {"reflow": "on", "parts": {"A": {"reflow": "on", "gap": 9.0}}}}
        self.assertEqual(pt.apply_set(d, ["reflow=off", "A:reflow=off"]),
                         ["reflow: on -> (removed)", "A:reflow: on -> (removed)"])
        self.assertEqual(d["layout"], {"parts": {"A": {"gap": 9.0}}})
        self.assertEqual(pt.apply_set(d, ["reflow=off"]), [])
        with self.assertRaises(ValueError):
            pt.apply_set(d, ["small_mm=6"])                   # never a `set` key

    def test_cli_has_no_reflow_option(self):
        p = pt.build_parser()
        self.assertEqual(p.parse_args(["build", "x.pdf", "--max-staff-mm", "7"]).max_staff_mm, 7.0)
        with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
            p.parse_args(["build", "x.pdf", "--reflow", "on"])
        self.assertEqual(pt.step_size(self.built(staff=8.0, width=8.0), True)[0],
                         ["gap=11.0"])                # page width allows the maximum

@needs_deps
class TestVerdict(unittest.TestCase):
    """0.8.45 (F10): the last verdict of a command keeps the warnings of its build step; Ctrl-C
    prints one line and exits 130."""

    def test_reset_can_keep_the_warnings(self):
        from partitor import console
        pt._reset_counts()
        with contextlib.redirect_stdout(io.StringIO()):
            pt._ok("x")
            pt._warn("w: one")
        pt._reset_counts(keep_warnings=True)
        self.assertEqual((console._counts["pass"], console._counts["warn"]), (0, 1))
        self.assertEqual(list(console._WARNINGS), ["w: one"])
        pt._reset_counts()
        self.assertEqual((console._counts["warn"], list(console._WARNINGS)), (0, []))

    def test_summary_is_one_line_when_all_is_well(self):
        pt._reset_counts()
        with contextlib.redirect_stdout(io.StringIO()) as out:
            pt._ok("x")
            rc = pt._summary(0.0)
        self.assertEqual(rc, 0)
        self.assertRegex(out.getvalue(), r"ALL OK  \(\d")
        self.assertNotIn("PASS", out.getvalue())
        pt._reset_counts()

    def test_summary_keeps_the_counts_for_a_failure_and_for_a_warning(self):
        for kind, word in ((pt._fail, "NOT OK"), (pt._warn, "OK with 1 warning")):
            pt._reset_counts()
            with contextlib.redirect_stdout(io.StringIO()) as out:
                kind("x")
                rc = pt._summary(0.0)
            self.assertIn("PASS: 0", out.getvalue())
            self.assertIn(word, out.getvalue())
            self.assertEqual(rc, int(kind is pt._fail))
        pt._reset_counts()

    def test_quiet_summary_prints_nothing_unless_a_check_failed(self):
        pt._reset_counts()
        with contextlib.redirect_stdout(io.StringIO()) as out:
            pt._ok("x")
            pt._warn("w")
            self.assertEqual(pt._summary(0.0, quiet=True), 0)
        self.assertEqual(out.getvalue().count("x") + out.getvalue().count("Summary"), out.getvalue().count("x"))
        self.assertNotIn("Summary", out.getvalue())
        pt._reset_counts()
        with contextlib.redirect_stdout(io.StringIO()) as out:
            pt._fail("f")
            self.assertEqual(pt._summary(0.0, quiet=True), 1)
        self.assertIn("NOT OK", out.getvalue())
        pt._reset_counts()

    def test_build_report_lists_only_the_parts_kept_from_before(self):
        with tempfile.TemporaryDirectory() as d:
            item = Path(d, "2026-10-0001-x-y")
            item.mkdir()
            pt.save_item(item, {"id": "2026-10-0001", "parts": ["A", "B"], "title": "Y", "composer": "X",
                                "built": {"parts": [
                                    {"part": "A", "pages": 1, "staff_mm": 6.5, "gap": 10.0},
                                    {"part": "B", "pages": 2, "staff_mm": 6.0, "gap": 9.0}]}})
            saved = list(build.LAST_BUILD)
            try:
                build.LAST_BUILD[:] = [{"part": "A"}]
                with contextlib.redirect_stdout(io.StringIO()) as out:
                    build.build_report(item)
                build.LAST_BUILD[:] = [{"part": "A"}, {"part": "B"}]
                with contextlib.redirect_stdout(io.StringIO()) as all_built:
                    build.build_report(item)
            finally:
                build.LAST_BUILD[:] = saved
        self.assertIn("B: 2 p", out.getvalue())
        self.assertNotIn("A: 1 p", out.getvalue())
        self.assertEqual(all_built.getvalue(), "")

    def test_a_rebuild_with_a_warning_does_not_end_with_all_ok(self):
        with tempfile.TemporaryDirectory() as d:
            item = Path(d, "2026-10-0001-x-y")
            item.mkdir()
            pt.save_item(item, {"id": "2026-10-0001", "parts": ["A"], "title": "Y", "composer": "X",
                                **TestPrefixes().built()})

            def fake_build(it, only=None, jobs=None):
                with contextlib.redirect_stdout(io.StringIO()):
                    pt._warn("turn-while-playing:  A  page 1")
                return 0
            pt._reset_counts()
            with mock_attr(build, "run_build", fake_build), \
                 contextlib.redirect_stdout(io.StringIO()) as out:
                build._rebuild_report(item, None)
                rc = pt._summary(0.0)
        self.assertEqual(rc, 0)
        self.assertIn("OK with 1 warning(s)", out.getvalue())
        self.assertNotIn("ALL OK", out.getvalue())
        pt._reset_counts()

    def test_ctrl_c_prints_one_line_and_exits_130(self):
        from partitor import cli_main

        def stop():
            raise KeyboardInterrupt
        with mock_attr(cli_main, "_main", stop), contextlib.redirect_stderr(io.StringIO()) as err:
            self.assertEqual(cli_main.main(), 130)
        text = err.getvalue().strip()
        self.assertEqual(len(text.splitlines()), 1)
        self.assertIn("stopped (Ctrl-C)", text)
        self.assertNotIn("Traceback", text)


@needs_deps
class TestUnseenStaves(unittest.TestCase):
    """The gate fails a page with a staff of another size (0.8.51)."""

    def gate(self, extra=None):
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "s.pdf")
            make_score_pdf(path, extra=extra)
            return pt.analyse_page(pymupdf.open(path)[0], 0, 400, 0).gate

    def test_staff_of_another_size_fails_the_page(self):
        def big(page, tops):                  # a 1.4 x larger staff under the systems
            for ln in range(5):
                page.draw_line((110, 700 + ln * 1.4 * SP), (560, 700 + ln * 1.4 * SP), width=0.6)
        g = self.gate(big)
        self.assertTrue(any("no staff explains" in m for m in g), g)

    def test_normal_page_passes(self):
        self.assertEqual(self.gate(), [])


@needs_deps
class TestMixedStaffSizes(unittest.TestCase):
    """A page with two staff sizes: each size is analysed as a page of its own and merged (0.8.52)."""

    def page(self):
        def big(page, tops):            # two staves 1.4 x larger, under the 3-staff system
            for y0 in (430, 500):
                for ln in range(5):
                    page.draw_line((110, y0 + ln * 1.4 * SP), (560, y0 + ln * 1.4 * SP), width=0.6)
                for bx in (280, 420, 560):
                    page.draw_line((bx, y0), (bx, y0 + 4 * 1.4 * SP), width=0.8)
            page.draw_line((110, 430), (110, 500 + 4 * 1.4 * SP), width=0.8)
        d = tempfile.mkdtemp()
        self.addCleanup(__import__("shutil").rmtree, d, True)
        path = os.path.join(d, "s.pdf")
        make_score_pdf(path, systems=1, staves=3, extra=big)
        return pymupdf.open(path)[0]

    def test_both_sizes_found_in_one_system(self):
        res = pt.analyse_page_mixed(self.page(), 0, 400, 0)
        self.assertEqual(res.gate, [])
        self.assertEqual(len(res.staves), 5)
        self.assertEqual([len(g) for g in res.systems], [5])
        self.assertEqual([st.idx for st in res.staves], [0, 1, 2, 3, 4])
        small, big = res.staves[:3], res.staves[3:]
        self.assertTrue(all(st.sp == 0 for st in small))
        self.assertTrue(all(abs(st.sp / res.sp - 1.4) < 0.08 for st in big), [st.sp for st in big])
        self.assertTrue(all(st.system == res.staves[0].system for st in res.staves))

    def test_larger_staff_inside_the_gap_bound_is_a_second_size(self):
        """score E p2: one organ staff, 1.2 to 1.26 x larger, passed the staff test at
        the page size and was kept out of the bands; the other organ staves of the page were
        not merged and the page kept the gate failure (0.8.61)."""
        def big(page, tops):            # 1.2 x and 1.4 x larger: the first one passes the staff test
            for y0, f in ((430, 1.2), (500, 1.4)):
                for ln in range(5):
                    page.draw_line((110, y0 + ln * f * SP), (560, y0 + ln * f * SP), width=0.6)
                for bx in (280, 420, 560):
                    page.draw_line((bx, y0), (bx, y0 + 4 * f * SP), width=0.8)
            page.draw_line((110, 430), (110, 500 + 4 * 1.4 * SP), width=0.8)
        d = tempfile.mkdtemp()
        self.addCleanup(__import__("shutil").rmtree, d, True)
        path = os.path.join(d, "s.pdf")
        make_score_pdf(path, systems=1, staves=3, extra=big)
        res = pt.analyse_page_mixed(pymupdf.open(path)[0], 0, 400, 0)
        self.assertEqual(res.gate, [])
        self.assertEqual(len(res.staves), 5)
        self.assertEqual([len(g) for g in res.systems], [5])

    def test_owner_has_no_unowned_staff_ink(self):
        res = pt.analyse_page_mixed(self.page(), 0, 400, 0)
        for st in res.staves[3:]:       # the big staff lines belong to their own staff
            y = int(st.lines[2])
            self.assertGreater(int((res.owner[y - 1:y + 2, 1000:2000] == st.idx).sum()), 600)

    def test_strip_of_the_other_size_has_its_own_sp(self):
        res = pt.analyse_page_mixed(self.page(), 0, 400, 0)
        stp = pt.make_strip(res, [3, 4], pt.OWN_HEADER_BASE + res.staves[0].system)
        self.assertAlmostEqual(stp.sp, res.staves[3].sp)
        self.assertGreater(stp.sp, 1.3 * res.sp)
        self.assertEqual(pt.make_strip(res, [0], pt.OWN_HEADER_BASE + res.staves[0].system).sp, res.sp)

    def result(self, rows, sp):
        """A PageResult of one pass: one system of staves at `rows`, header ink above it in row 2."""
        from partitor.model import Staff
        sts = [Staff(0, k, [float(y + n * sp) for n in range(5)], 10, 90, system=7) for k, y in enumerate(rows)]
        res = pt.PageResult(0, (400, 100), float(sp), 1, 0.0, 0.0, sts, [sts], np.full((400, 100), -1, np.int32))
        res.owner[2, 10:90] = pt.OWN_HEADER_BASE + 7
        res.barlines[7], res.anchors[7], res.num_boxes[7] = [50, 90], [(50, 5, False)], [(50, 1, 54, 4)]
        res.tempo[7], res.tempo_own[7] = [(10, 1, 30, 4, "Allegro")], [[1, 2]]
        res.restart.add(7)
        return res

    def test_a_cut_leaves_what_stands_above_the_system_with_the_upper_half(self):
        a, b = self.result([20, 60, 100, 140], 4), self.result([200, 260], 8)
        b.owner[:] = -1
        res = pt.merge_sizes(a, b, 0, (-2,))
        self.assertEqual([len(g) for g in res.systems], [2, 4])
        self.assertEqual((sorted(res.tempo), sorted(res.anchors), sorted(res.num_boxes)), ([0], [0], [0]))
        self.assertEqual(res.restart, {0})
        self.assertEqual(res.barlines, {0: [50, 90], 1: [50, 90]})             # one row of music: both halves have them
        self.assertEqual(set(res.owner[2, 10:90].tolist()), {pt.OWN_HEADER_BASE})
        self.assertEqual(res.tempo_own, {0: [[1]]})                           # staff 3 is in the other half

    def test_text_over_the_larger_staves_goes_to_them_not_to_the_first_system(self):
        a, b = self.result([20, 60], 4), self.result([200, 260], 8)
        b.owner[:] = -1
        a.tempo_own[7] = b.tempo_own[7] = [[1]]
        b.owner[185, 20:40] = pt.OWN_HEADER_BASE + 7                          # as "Organo" over the organ staves
        res = pt.merge_sizes(a, b, 3)                                         # 3 systems on the pages before
        self.assertEqual([len(g) for g in res.systems], [4])
        self.assertEqual(set(res.owner[185, 20:40].tolist()), {2})

    def test_a_staff_of_the_other_size_above_moves_the_staves_that_print_a_tempo_mark(self):
        a, b = self.result([60, 100, 140], 4), self.result([10], 8)
        b.owner[:] = -1
        res = pt.merge_sizes(a, b, 0, (1,))                                   # the large staff is joined to the system below
        self.assertEqual([len(g) for g in res.systems], [4])
        self.assertEqual(res.tempo_own, {0: [[2, 3]]})

    def test_one_size_page_is_the_plain_analysis(self):
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "s.pdf")
            make_score_pdf(path)
            page = pymupdf.open(path)[0]
            a = pt.analyse_page(page, 0, 400, 0)
            b = pt.analyse_page_mixed(page, 0, 400, 0)
            self.assertEqual(len(a.staves), len(b.staves))
            self.assertTrue((a.owner == b.owner).all())

    @staticmethod
    def organ_page(staff_sp):
        """A page of staff space 20 with two staves (one part on two staves) of
        staff space staff_sp (0: the page's own)."""
        from partitor import model
        sp, h, w = 20.0, 600, 1400
        res = model.PageResult(0, (h, w), sp, 2, 0.0, 0.0, [], [], np.full((h, w), -1, np.int32))
        kw = {"sp": staff_sp} if staff_sp else {}
        for i, t0 in enumerate((100.0, 330.0)):
            ls = [t0 + k * (staff_sp or sp) for k in range(5)]
            for y in ls:
                res.owner[int(y) - 1:int(y) + 1, 100:1300] = i
            res.staves.append(model.Staff(0, i, ls, 100, 1300, system=0, thick=2, **kw))
        res.systems = [list(res.staves)]
        return res

    def test_two_staff_part_of_another_size_keeps_its_staff_space_with_group_gap(self):
        """0.8.89: with group_gap the stacked line took the page's staff space (20), not 26."""
        res = self.organ_page(26.0)
        runs = [("Organ", [0]), ("Organ", [1])]
        a = pt.group_strip(res, [0, 1], runs, 100000, gap_sp=None, labels=False)
        b = pt.group_strip(res, [0, 1], runs, 100000, gap_sp=5.0, labels=False)
        self.assertEqual(a.sp, 26.0)
        self.assertEqual(b.sp, 26.0)
        self.assertEqual(b.staff_bottom - b.staff_top - 8 * 26, 5 * 26)     # the gap, in their staff space

    def test_group_strip_one_size_is_unchanged(self):
        import hashlib
        res = self.organ_page(0)
        runs = [("O", [0]), ("O", [1])]
        got = []
        for gap in (None, 5.0):
            b = pt.group_strip(res, [0, 1], runs, 100000, gap_sp=gap, labels=False)
            got.append((hashlib.md5(b.img.tobytes()).hexdigest(), b.img.shape, b.sp,
                        b.staff_top, b.staff_bottom))
        self.assertEqual(got, [("46753b6d6e57868da1b6a285fec24eb9", (312, 1200), 20.0, 1, 311),
                               ("7c409eebc5d71eca3dfc1208efdafa67", (262, 1200), 20.0, 1, 261)])    # as 0.8.88


@needs_deps
class TestHeaderTitles(unittest.TestCase):
    """A centred title over a system low on the page is a hint for the CLI (0.8.64)."""

    def titled(self, text, x=236.0, size=18, systems=2, dy=30):
        def extra(page, tops):
            if text:
                page.insert_text((x, tops[min(3, len(tops) - 1)] - dy), text, fontsize=size)
        d = tempfile.mkdtemp()
        self.addCleanup(__import__("shutil").rmtree, d, True)
        path = os.path.join(d, "s.pdf")
        make_score_pdf(path, systems=systems, staves=3, extra=extra)
        res = pt.analyse_page(pymupdf.open(path)[0], 0, 400, 0)
        return res, pt.header_titles(res)

    def test_a_centred_title_over_the_second_system_is_found(self):
        res, got = self.titled("Canzon La Finetta")
        self.assertEqual(got, {res.systems[1][0].system})

    def test_no_text_no_title(self):
        self.assertEqual(self.titled("")[1], set())

    def test_text_not_centred_is_no_title(self):          # a composer line, a tempo mark
        self.assertEqual(self.titled("Canzon La Finetta", x=60.0)[1], set())

    def test_small_text_is_no_title(self):                # a cue, a bar number
        self.assertEqual(self.titled("Canzon La Finetta", size=7, x=262.0)[1], set())

    def test_one_system_has_no_second_one(self):
        self.assertEqual(self.titled("Canzon La Finetta", systems=1)[1], set())


@needs_deps
class TestLabelJoinedInk(unittest.TestCase):
    """A word of the staff above that touches a bracketed label (P-237)."""

    def test_a_word_joined_to_the_label_goes_to_the_staff_above(self):
        def extra(page, tops):
            t = tops[1]
            page.insert_text((114, t - 4), "(Tenor)", fontsize=8)
            page.insert_text((128, t - 40), "Man", fontsize=8)
            w = pymupdf.get_text_length("(Tenor)", fontsize=8)
            page.draw_line((138, t - 40), (114 + w - 1.0, t - 6.5), width=0.9)   # to ")"
        d = tempfile.mkdtemp()
        self.addCleanup(__import__("shutil").rmtree, d, True)
        path = os.path.join(d, "s.pdf")
        make_score_pdf(path, systems=1, staves=3, lyrics=False, labels=(), extra=extra)
        res = pt.analyse_page(pymupdf.open(path)[0], 0, 400, 0)
        self.assertEqual(res.staves[1].label, "Tenor")
        k, t = 400 / 72, res.staves[1].top
        word = res.owner[int(t - 47 * k):int(t - 38 * k), int(126 * k):int(150 * k)]
        owners = {int(v) for v in np.unique(word)} - {pt.OWN_NONE}
        self.assertEqual(owners, {0})               # 0.60.0: {1}, the staff below


@needs_deps
class TestBracketNumeral(unittest.TestCase):
    """Labels "[I]", "[II]", "[III]" read from their strokes (P-086)."""

    @staticmethod
    def label(n, sp=18):
        h, sw, gap = 53, 6, 10
        w = 2 * sw + n * sw + (n + 1) * gap
        img = np.zeros((h, w), bool)
        img[:, :sw] = img[:, w - sw:] = True                     # the brackets
        img[:4, :2 * sw] = img[-4:, :2 * sw] = True              # their serifs
        img[:4, w - 2 * sw:] = img[-4:, w - 2 * sw:] = True
        for k in range(n):
            x = sw + gap + k * (sw + gap)
            img[6:h - 6, x:x + sw] = True                        # an upright stroke
        return img

    def test_one_to_three_strokes_in_brackets(self):
        for n in (1, 2, 3):
            with self.subTest(n=n):
                self.assertEqual(pt.bracket_numeral(self.label(n), 18.0), "[" + "I" * n + "]")

    def test_other_ink_is_no_numeral(self):
        word = self.label(2)
        word[20:30, :] = True                                    # a bar across: not upright strokes
        self.assertEqual(pt.bracket_numeral(word, 18.0), "")
        self.assertEqual(pt.bracket_numeral(self.label(1)[:20], 18.0), "")     # too low for a label


@needs_deps
class TestRestsAndTitles(unittest.TestCase):
    """Multi-bar rests for systems without a part's staff; no false title."""

    def line(self, k=0):
        notes = ([(70, 44), (110, 60)], [(75, 60), (120, 52)], [(72, 52), (125, 44)])[k]
        return flow_line(notes, [100, 140, 198], key=True)

    def test_runs_merge_and_movement_splits(self):
        a, b = self.line(0), self.line(1)
        items = [a, pt.RestRun(3, 5), pt.RestRun(2, 8), b, pt.RestRun(1, 20),
                 pt.RestRun(4, 1, movement=True)]
        out = pt.fill_rests(items, {**pt.LAYOUT_DEFAULTS})
        self.assertEqual(len(out), 5)
        self.assertIs(out[0], a)
        self.assertIs(out[2], b)
        r1, r2, r3 = out[1], out[3], out[4]
        self.assertEqual((r1.bar_no, r1.rest_label[1]), (5, "5"))     # 3 + 2 bars from 5
        self.assertEqual((r2.bar_no, r2.rest_label), (20, None))      # one bar: whole rest
        self.assertEqual((r3.bar_no, r3.rest_label[1], r3.movement), (None, "4", True))
        # clef and key copied, staff lines across, closing barline
        self.assertTrue(r1.img[r1.staff_top - 12:r1.staff_top - 4, 6:25].any())   # clef
        self.assertTrue(r1.img[r1.staff_top + 4:r1.staff_top + 22, 36:56].any())  # key
        for kk in range(5):
            self.assertTrue(r1.img[r1.staff_top + 10 * kk, 60:r1.img.shape[1] - 10].all())
        self.assertTrue(r1.img[r1.staff_top:r1.staff_bottom, -2].all())
        self.assertTrue(pt.rest_box(r1)[3] < r1.staff_top)           # count above the staff

    def test_movement_rest_keeps_its_title(self):
        title = np.zeros((20, 60), bool)
        title[2:18, 5:55] = True                        # "Allemande"
        out = pt.fill_rests([self.line(0), self.line(1),
                             pt.RestRun(22, 1, movement=True, header=(title, 0, 15))], {})
        r = out[2]
        self.assertTrue(r.movement)
        self.assertEqual(int(r.hdr.sum()), int(title.sum()))
        rows = np.flatnonzero(r.hdr.any(axis=1))
        self.assertLessEqual(rows.max(), r.staff_top - 15)   # above the staff, gap kept

    def test_run_at_start_takes_clef_from_next_line(self):
        a, b = self.line(0), self.line(2)
        out = pt.fill_rests([pt.RestRun(6, 1), a, b], {**pt.LAYOUT_DEFAULTS})
        self.assertEqual(len(out), 3)
        self.assertTrue(out[0].img[out[0].staff_top - 12:out[0].staff_top - 4, 6:25].any())
        # one line only: clef and key cannot be told; staff and rest only
        one = pt.fill_rests([self.line(0), pt.RestRun(3, 4)], {})
        self.assertFalse(one[1].img[:one[1].staff_top - 2].any())
        self.assertEqual(one[1].rest_label[1], "3")
        self.assertEqual(pt.fill_rests([pt.RestRun(2, 1)], {}), [])     # never a staff: none

    def test_build_writes_rest_line_for_missing_staff(self):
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
            lay["systems"][1]["map"] = ["Alto", "Tenor", "-"]     # Bass rests in system 2
            nb = lay["systems"][1]["bars"]
            lp.write_text(yaml.safe_dump(lay, sort_keys=False))
            r = run("build", pdf, "--large", "off")
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
            self.assertIn("Bass:  2 systems", r.stdout)
            text = pymupdf.open(Path(d, "s.partitor", "parts", "03-Bass.pdf"))[0].get_text()
            want = pt.rest_text(str(nb))[0]          # Bravura time-signature digits
            self.assertIn(want, text.split())

    def _rests_run(self, d, quiet, build_args=(), extra=None, groups=None):
        pdf = os.path.join(d, "s.pdf")
        make_score_pdf(pdf, quiet=quiet, extra=extra)
        env = dict(os.environ, PARTITOR_ALLOW_ROOT="1")
        run = lambda *a: subprocess.run([sys.executable, SRC, *a], capture_output=True,
                                        text=True, env=env)
        r = run("detect", pdf, "--dpi", "300")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        lp = Path(d, "s.partitor", "layout.yaml")
        lay = yaml.safe_load(lp.read_text())
        if groups:
            lay["groups"] = groups
            lp.write_text(yaml.safe_dump(lay, sort_keys=False))
        r = run("build", pdf, "--large", "off", *build_args)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        digits = pt.rest_text(str(lay["systems"][1]["bars"]))[0]
        text = lambda n: " ".join(pg.get_text() for pg in
                                  pymupdf.open(Path(d, "s.partitor", "parts", n)))
        return r, digits, text

    def test_empty_staff_becomes_rest_and_group_follows(self):
        q = {(1, 1), (1, 2)}                       # Tenor and Bass empty in system 2
        with tempfile.TemporaryDirectory() as d:
            r, digits, text = self._rests_run(d, q, groups={"Low": ["Tenor", "Bass"]})
            self.assertIn(digits, text("03-Bass.pdf").split())
            self.assertIn(digits, text("02-Tenor.pdf").split())
            self.assertIn(digits, text("04-Low.pdf").split())    # all its staves rest
            self.assertNotIn(digits, text("01-Alto.pdf").split())
        with tempfile.TemporaryDirectory() as d:     # keep: as engraved
            r, digits, text = self._rests_run(d, q, ("--rests", "keep"),
                                              groups={"Low": ["Tenor", "Bass"]})
            for n in ("03-Bass.pdf", "02-Tenor.pdf", "04-Low.pdf"):
                self.assertNotIn(digits, text(n).split())

    def test_group_stays_whole_when_one_staff_plays(self):
        with tempfile.TemporaryDirectory() as d:
            r, digits, text = self._rests_run(d, {(1, 2)}, groups={"Low": ["Tenor", "Bass"]})
            self.assertIn(digits, text("03-Bass.pdf").split())      # the part compresses
            self.assertNotIn(digits, text("02-Tenor.pdf").split())
            self.assertNotIn(digits, text("04-Low.pdf").split())    # the group does not

    def test_stem_without_head_keeps_staff_as_engraved(self):
        def stem(page, tops):
            top = tops[3 + 2]                       # Bass, system 2
            page.draw_line((350, top + 2 * SP), (350, top - 2 * SP), width=0.7)
        with tempfile.TemporaryDirectory() as d:
            r, digits, text = self._rests_run(d, {(1, 2)}, extra=stem)
            self.assertIn("ink that is not a rest", r.stdout + r.stderr)
            self.assertNotIn(digits, text("03-Bass.pdf").split())

    def test_stemless_note_without_ledger_keeps_staff_as_engraved(self):
        # score D p32 Bassus: whole notes (no stem) below the staff, no
        # ledger line printed; the staff was compressed to a multi-bar rest
        def whole(page, tops):
            bot = tops[3 + 2] + 4 * SP              # Bass, system 2: bottom line
            for x in (300, 400):
                page.draw_oval(pymupdf.Rect(x, bot + 0.8 * SP, x + 1.5 * SP, bot + 1.9 * SP),
                               width=1.0)
        with tempfile.TemporaryDirectory() as d:
            r, digits, text = self._rests_run(d, {(1, 2)}, extra=whole)
            self.assertIn("ink that is not a rest", r.stdout + r.stderr)
            self.assertNotIn(digits, text("03-Bass.pdf").split())

    def test_text_line_shape(self):
        self.assertTrue(pt.looks_like_text([30, 25, 40, 28, 60], 40))
        self.assertFalse(pt.looks_like_text([1465], 21))            # page edge
        self.assertFalse(pt.looks_like_text([30, 900, 25], 40))     # a rule through words
        self.assertFalse(pt.looks_like_text([30, 25], 40))

    def test_page_edge_is_no_title_and_no_movement_start(self):
        with tempfile.TemporaryDirectory() as d:
            src, scan = os.path.join(d, "v.pdf"), os.path.join(d, "r.pdf")

            def edge(page, tops):
                page.draw_rect(pymupdf.Rect(150, 40, 470, 48), fill=(0, 0, 0))
            make_score_pdf(src, title=None, extra=edge)
            rasterize(src, scan, dpi=200)
            res = pt.analyse_page(pymupdf.open(scan)[0], 1, 400, 0)
            self.assertEqual(res.title, "")
            self.assertEqual(res.restart, set())


@needs_deps
class TestRestLinePrefix(unittest.TestCase):
    def test_a_rest_line_copies_no_word_from_above_the_clef(self):
        # the clef and key of a rest line are cut from a line of the part; a tempo word above
        # that clef was cut with them and printed half ("Adagio" on the line at bar 8)
        from partitor import lines
        from partitor.model import RestRun
        img = np.zeros((140, 300), bool)
        for k in range(5):
            img[60 + 10 * k, :] = True
        img[45:105, 10:20] = True                  # the clef: it crosses the staff
        img[28:44, 5:50] = True                    # a word above it
        src = pt.Strip(img, 0, 60, 100, 10.0, np.zeros_like(img))
        out = lines.make_rest_strip(src, src, 40, RestRun(4, 9, False, None, None), dict(pt.LAYOUT_DEFAULTS))
        top = out.staff_top
        self.assertFalse(out.img[:top - 16, :40].any())      # the word is gone
        self.assertTrue(out.img[top - 10:top, 10:20].all())  # the top of the clef stays


class TestEngravedLook(unittest.TestCase):
    """One line width, first-line indent, group labels, dust, gap barline."""

    def line(self, notes, bars, width=200, lyric=None, movement=False):
        s = flow_line(notes, bars, width=width, key=True)
        s.movement = movement
        if lyric:                                     # a word: letters 2 px apart
            for x in range(lyric, lyric + 30, 6):
                s.img[100:108, x:x + 4] = True
        return s

    def test_justify_adds_space_in_gaps_only(self):
        s = self.line([(70, 44), (110, 60)], [100, 150], width=160, lyric=112)
        out = pt.justify(s, 190)
        self.assertEqual(pt.staff_end(out) - out.staff_x0, 190)
        nonstaff = lambda st: int(st.img[85:].sum() + st.img[:38].sum())
        self.assertEqual(nonstaff(out), nonstaff(s))           # glyphs not stretched
        span = lambda st: np.ptp(np.flatnonzero(st.img[100:108].any(axis=0)))
        self.assertEqual(span(out), span(s))                      # word intact
        self.assertGreater(out.bars_x[0], s.bars_x[0])
        self.assertEqual(pt.justify(s, 150), s)                  # long enough already

    def test_justify_keeps_a_final_barline_together(self):
        """A thin line, a small gap and a thick line (final barline) are not pulled apart."""
        s = self.line([(70, 44), (110, 60)], [100, 150], width=160)
        top, bot = int(s.staff_top), int(s.staff_top + 4 * s.sp) + 1
        end = pt.staff_end(s)
        s.img[top:bot, end - 10:end - 8] = True                   # thin line
        s.img[top:bot, end - 3:end + 1] = True                    # thick line, a gap of 5 px
        s.img[top + 8:bot - 8, end - 4] = True                    # a partly inked edge column
        s = pt.dc_replace(s, img=s.img[:, :end + 1].copy()) if hasattr(pt, "dc_replace") else s
        bars = lambda st: [x for x in range(st.img.shape[1]) if st.img[top:bot, x].mean() > 0.9]
        before = bars(s)
        out = pt.justify(s, 250)
        self.assertGreater(pt.staff_end(out) - out.staff_x0, pt.staff_end(s) - s.staff_x0)   # it was stretched
        after = bars(out)
        self.assertEqual(after[-1] - after[-5], before[-1] - before[-5])       # thin to thick: same distance

    def test_finish_lines_indent_name_and_ragged_last(self):
        a = self.line([(70, 44), (110, 60), (300, 52)], [100, 250, 500], width=510)
        b = self.line([(75, 60), (120, 52), (400, 44)], [105, 300, 598], width=600)
        c = self.line([(72, 52)], [100], width=102)              # short last line
        out = pt.finish_lines([a, b, c], "Alto", False)
        self.assertEqual(out[0].name_label, "Alto")
        self.assertGreater(out[0].indent, 0)
        right = [pt.staff_end(o) - pt.anchor(o) for o in out[:2]]
        self.assertEqual(right[0], right[1])                     # right edges align
        self.assertIs(out[2], c)                                 # movement end: stays short
        labels = pt.line_labels(out[0])
        self.assertEqual(labels[0][0], "Alto")
        self.assertTrue(labels[0][4])                            # small caps

    def test_finish_lines_stretches_to_a_given_width(self):
        # P-046 (ledger): the lines are justified to `width`; the first-line indent and the short
        # last line of a movement are measured on the longest staff, as without it
        a = self.line([(70, 44), (110, 60), (300, 52)], [100, 250, 500], width=510)
        b = self.line([(75, 60), (120, 52), (400, 44)], [105, 300, 598], width=600)
        c = self.line([(72, 52)], [100], width=102)
        plain = pt.finish_lines([a, b, c], "Alto", False)
        base = pt.staff_end(plain[1]) - plain[1].staff_x0
        wide = pt.finish_lines([a, b, c], "Alto", False, width=int(base * 1.3))
        self.assertEqual(pt.staff_end(wide[1]) - wide[1].staff_x0, int(base * 1.3))
        right = [pt.staff_end(o) - pt.anchor(o) for o in wide[:2]]
        self.assertEqual(right[0], right[1])                     # right edges still align
        self.assertEqual(wide[0].indent, plain[0].indent)        # the indent of the name is the same
        self.assertIs(wide[2], c)                                # movement end: stays short
        self.assertEqual([pt.staff_end(o) for o in pt.finish_lines([a, b, c], "Alto", False, width=10)],
                         [pt.staff_end(o) for o in plain])       # a width under the longest staff: no change

    def test_ledger_width_stretches_up_to_1_35_within_the_text(self):
        def strip(w):
            img = np.zeros((120, w), bool)
            for k in range(5):
                img[40 + 10 * k, :] = True
            return pt.Strip(img, 0, 40, 80, 10.0, np.zeros_like(img))
        narrow = [strip(600) for _ in range(4)]
        self.assertIsNone(pt.ledger_width(narrow, 400, {**pt.LAYOUT_DEFAULTS, "paper": "letter"}))
        led = {**pt.LAYOUT_DEFAULTS, "paper": "ledger"}
        base = pt.staff_end(narrow[0]) - narrow[0].staff_x0
        self.assertEqual(pt.ledger_width(narrow, 400, led), int(base * pt.LEDGER_STRETCH))
        wide = [strip(1900) for _ in range(4)]                    # near the text width: up to it, not past
        lw = pt.ledger_width(wide, 400, led)
        cap = led["max_staff_mm"] * 400 / (4 * 10.0 * 25.4)
        room = pt.usable_width(led, pt.PAPER["ledger"][0]) * 400 / (72.0 * cap)
        self.assertIsNotNone(lw)
        self.assertLess(lw, int((pt.staff_end(wide[0]) - wide[0].staff_x0) * pt.LEDGER_STRETCH))
        self.assertLessEqual(lw, room)
        self.assertIsNone(pt.ledger_width(narrow, 400, led, extra_px=room))   # no room left: no stretch

    def test_ledger_block_is_centred(self):
        # P-046: on ledger a block narrower than the text is centred: equal room left and right
        img = np.zeros((120, 600), bool)
        for k in range(5):
            img[40 + 10 * k, :] = True
        strips = [pt.Strip(img.copy(), 0, 40, 80, 10.0, np.zeros_like(img)) for _ in range(3)]
        for paper in ("ledger", "letter"):
            opts = {**pt.LAYOUT_DEFAULTS, "paper": paper, "scale": 1.0, "logo": "off", "binding": 0.0, "gutter": 0.0}
            with self.subTest(paper=paper), tempfile.TemporaryDirectory() as d:
                out = Path(d, "p.pdf")
                pt.render_part("X", strips, {}, 400, opts, out)
                page = pymupdf.open(out)[0]
                xs = [i["bbox"] for i in page.get_image_info()]
                x0, x1 = min(b[0] for b in xs), max(b[2] for b in xs)
                ml, mr, _, _ = pt.page_box(opts, 0, False)
                left, right = x0 - ml, page.rect.width - mr - x1
                if paper == "ledger":
                    self.assertAlmostEqual(left, right, delta=1.0)
                else:
                    self.assertAlmostEqual(left, 0.0, delta=1.0)     # Letter: at the left margin, as before

    def test_rest_line_takes_the_full_width(self):
        a = self.line([(70, 44), (110, 60)], [100, 198])
        b = self.line([(75, 60), (120, 52)], [105, 198])
        items = pt.fill_rests([a, pt.RestRun(14, 9), b], {})
        out = pt.finish_lines(items, "T", False)
        r = out[1]
        self.assertEqual(pt.staff_end(r) - r.staff_x0, pt.staff_end(out[2]) - out[2].staff_x0)
        hbar = r.img[r.staff_top + 20 - 4:r.staff_top + 20 + 5].all(axis=0).sum()
        self.assertGreaterEqual(hbar, r.img.shape[1] - r.rest_src[1] - 45)  # across the measure
        if pt._font("music")[1]:
            self.assertEqual(pt.rest_text("14")[0], "\ue081\ue084")

    def test_group_labels(self):
        self.assertEqual(pt.short_name("Basso Trombone grosso"), "Bas. Tro. gro.")
        self.assertEqual(pt.short_name("Tenore II"), "Ten. II")

        def g(parts):
            s = self.line([(70, 44)], [198])
            s.bracket = True
            s.staff_labels = [(p, 40, 80) for p in parts]
            return s
        # one label column on every line, so the right edges align
        same = pt.finish_lines([g(["Alto", "Basso"]), g(["Alto", "Basso"])], "G", True)
        self.assertEqual([len(s.staff_labels) for s in same], [2, 2])
        self.assertEqual(same[0].indent, same[1].indent)
        self.assertEqual(same[0].img.shape[1], same[1].img.shape[1])
        vary = pt.finish_lines([g(["Alto", "Basso"]), g(["Basso"])], "G", True)
        self.assertEqual([n for n, *_ in vary[1].staff_labels], ["Bas."])   # short names
        self.assertEqual(vary[0].indent, vary[1].indent)
        self.assertGreater(vary[1].indent, 0)

    def test_plan_offers_a_long_strip_when_no_turn_rests(self):
        # P-057: no option has a turn in a rest: `plan` says so and names the typed command
        from types import SimpleNamespace as NS
        from partitor import partplan as cli_items
        row = lambda **c: NS(ok=True, counts=c)                       # noqa: E731
        self.assertTrue(cli_items.strip_hint([row(bad=2), row(bad=1, attacca=1)]))
        self.assertFalse(cli_items.strip_hint([row(bad=2), row(rest=1)]))     # one option turns in a rest
        self.assertFalse(cli_items.strip_hint([row(rest1=1)]))
        self.assertFalse(cli_items.strip_hint([row()]))                       # no turn at all: nothing to offer
        self.assertFalse(cli_items.strip_hint([]))
        self.assertIn("a long strip lays the pages side by side", cli_items.STRIP_LINE)

    def test_group_labels_first_none_all(self):
        # CL-2: `first` = full names on the first line of each movement, the set short
        # forms (or nothing) on the others; `none` = no names; `all` = as before
        def g(mvt=False):
            s = self.line([(70, 44)], [198])
            s.bracket = True
            s.movement = mvt
            s.staff_labels = [(p, 40, 80) for p in ("Trombone I", "Trombone II")]
            return s
        lines = [g(), g(), g(True), g()]
        base = pt.finish_lines(lines, "G", True)
        self.assertEqual(pt.finish_lines(lines, "G", True, group_labels="all")[1].staff_labels,
                         base[1].staff_labels)                      # the default is `all`
        out = pt.finish_lines(lines, "G", True, group_labels="first")
        names = [[n for n, *_ in s.staff_labels] for s in out]
        self.assertEqual(names, [["Trombone I", "Trombone II"], [], ["Trombone I", "Trombone II"], []])
        self.assertGreater(out[0].indent, 0)
        self.assertEqual(out[1].indent, 0)                          # no name, no indent
        self.assertEqual(out[0].indent, out[2].indent)
        self.assertEqual({s.img.shape[1] for s in out}, {out[0].img.shape[1]})   # right edges align
        self.assertEqual(pt.staff_end(out[1]), pt.staff_end(out[0]))   # the same right edge
        self.assertGreater(pt.staff_end(out[1]) - out[1].staff_x0, pt.staff_end(out[0]) - out[0].staff_x0)
        sm = {"Trombone II": "Tr. II"}
        out = pt.finish_lines(lines, "G", True, short_map=sm, group_labels="first")
        self.assertEqual([n for n, *_ in out[1].staff_labels], ["Tr. II"])
        self.assertGreater(out[1].indent, 0)
        self.assertEqual({s.img.shape[1] for s in out}, {out[0].img.shape[1]})
        out = pt.finish_lines(lines, "G", True, short_map=sm, group_labels="none")
        self.assertEqual([s.staff_labels for s in out], [[]] * 4)
        self.assertEqual([s.indent for s in out], [0] * 4)
        amb = {"Trombone I": ("C3", 21, 37), "Trombone II": ("F2", 14, 30)}
        out = pt.finish_lines(lines, "G", True, amb_map=amb, group_labels="first")
        self.assertEqual(len(out[0].ambitus_marks), 2)              # the ambitus stays on the first line
        self.assertEqual([n for n, *_ in out[0].name_labels], ["Trombone I", "Trombone II"])
        self.assertEqual(out[2].ambitus_marks, [])
        self.assertEqual(pt.label_column(lines, 10.0, None, None, "none"), 0)
        self.assertGreater(pt.label_column(lines, 10.0, None, None, "first"), 0)
        self.assertEqual(pt.label_column(lines, 10.0, None, None, "all"), pt.label_column(lines, 10.0))

    def test_group_first_line_names_only_when_there_is_room(self):
        # 0.8.29: the ambitus always shows; the full names stand left of it
        # only when the first line is short enough to hold them
        amb = {"Alto": ("C3", 21, 37), "Basso": ("F2", 14, 30)}

        def g(width, bars):
            s = self.line([(70, 44)], bars, width=width)
            s.bracket = True
            s.sp = 4.0
            s.staff_labels = [(p, 40, 80) for p in ("Alto", "Basso")]
            return s
        full = [g(1200, [198, 1100]), g(1200, [198, 1100])]
        out = pt.finish_lines(full, "G", True, amb_map=amb)
        self.assertEqual(out[0].name_labels, [])                  # no room: no names
        self.assertEqual(len(out[0].ambitus_marks), 2)            # the ambitus stays
        short = [g(700, [198, 600]), g(1200, [198, 1100])]
        out = pt.finish_lines(short, "G", True, amb_map=amb)
        self.assertEqual([n for n, *_ in out[0].name_labels], ["Alto", "Basso"])
        self.assertEqual(len(out[0].ambitus_marks), 2)            # both are drawn
        self.assertEqual(out[1].name_labels, [])
        names = [lb for lb in pt.line_labels(out[0]) if lb[0] in ("Alto", "Basso")]
        amb_left = min(m[0] for m in out[0].ambitus_marks)
        self.assertTrue(all(x < amb_left for _, x, *_ in names), (names, amb_left))
        self.assertGreaterEqual(min(x - pt.text_len(n, "regular", f) for n, x, _, f, _ in names), 0)

    def test_group_short_names_default_rule_and_custom(self):
        # 0.8.30: `Part:short=...` replaces the rule for one part; the rule stays the default
        self.assertEqual(pt.short_name("Bass Trombone Grosso"), "Bass Tro. Gro.")
        self.assertEqual(pt.short_name("Bass Trombone Grosso", None), "Bass Tro. Gro.")
        self.assertEqual(pt.short_name("Bass Trombone Grosso", ""), "Bass Tro. Gro.")
        self.assertEqual(pt.short_name("Bass Trombone Grosso", "B.Tbn."), "B.Tbn.")

        def g(parts):
            s = self.line([(70, 44)], [198])
            s.bracket = True
            s.staff_labels = [(p, 40, 80) for p in parts]
            return s
        lines = [g(["Alto Trombone", "Bass Trombone"]), g(["Alto Trombone", "Bass Trombone"])]
        plain = pt.finish_lines(lines, "G", True)
        self.assertEqual([n for n, *_ in plain[1].staff_labels], ["Alto Tro.", "Bass Tro."])
        own = pt.finish_lines([g(["Alto Trombone", "Bass Trombone"]),
                               g(["Alto Trombone", "Bass Trombone"])], "G", True,
                              short_map={"Bass Trombone": "B.Tbn."})
        self.assertEqual([n for n, *_ in own[1].staff_labels], ["Alto Tro.", "B.Tbn."])
        # the label column is as wide as the longest short form
        wide = pt.label_column(lines, 10.0, None, {"Bass Trombone": "Bass Trombone Grosso!"})
        self.assertGreater(wide, pt.label_column(lines, 10.0))

    def test_group_staves_close_up(self):
        with tempfile.TemporaryDirectory() as d:
            pdf = os.path.join(d, "s.pdf")
            make_score_pdf(pdf, lyrics=False)
            res = pt.analyse_page(pymupdf.open(pdf)[0], 0, 400, 0)
            grp = [st.idx for st in res.systems[0]]
            step = res.staves[grp[1]].top - res.staves[grp[0]].top
            g = pt.group_strip(res, grp, [("A", [grp[0]]), ("B", [grp[2]])],
                               pt.OWN_HEADER_BASE + res.staves[grp[0]].system)
            (_, t1, _), (_, t2, _) = g.staff_labels
            self.assertAlmostEqual(t2 - t1, step, delta=0.5 * res.sp)   # no gap for staff 2

    def test_page_turns_at_section_boundaries(self):
        def strip(mark=False):
            img = np.zeros((120, 600), bool)
            for k in range(5):
                img[40 + 10 * k, :] = True
            return pt.Strip(img, 0, 40, 80, 10.0, np.zeros_like(img),
                            marks=[(0, "A")] if mark else [])
        opts = {**pt.LAYOUT_DEFAULTS, "scale": 2.0, "gap": 6.0}
        per = len(pt.plan_pages([strip() for _ in range(40)], 400, {**opts, "_no_band": True},
                                False)[0][0])
        # music before the section, then a section of 2 pages (letter A)
        before, sect = 2 * per + 1, 2 * per
        lines = [strip() for _ in range(before)] + [strip(True)] + \
                [strip() for _ in range(sect - 1)]
        for title_page in (False, True):
            pages, bad = pt.plan_pages(lines, 400, opts, title_page)
            first = 2 if title_page else 1
            j = 0
            for c, pg in enumerate(pages[:-1]):
                j += len(pg)
                if (first + c) % 2 == 1:                 # a turn after a recto
                    with self.subTest(title_page=title_page, page=c):
                        self.assertTrue(j <= before or pt.good_turn(lines, j),
                                        f"turn inside the section before line {j}")
        pages, tp = pt.layout_pages(lines, 400, opts)
        sizes = [len(p) for p in pages]
        start = before                                   # the section starts a verso
        first = 2 if tp else 1
        acc, c = 0, 0
        while acc < start:
            acc += sizes[c]
            c += 1
        self.assertEqual(acc, start)
        self.assertEqual((first + c) % 2, 0)

    def test_header_dust_and_gap_barline(self):
        with tempfile.TemporaryDirectory() as d:
            pdf = os.path.join(d, "s.pdf")

            def extra(page, tops):
                page.draw_circle((480, tops[3] - 3 * SP), 0.5, fill=(0, 0, 0))  # dust
                # broken system barline under staff 1, attached to the staff
                page.draw_line((110.4, tops[0] + 4 * SP), (110.4, tops[0] + 7 * SP), width=0.8)
            make_score_pdf(pdf, extra=extra, connector="none", lyrics=False)
            res = pt.analyse_page(pymupdf.open(pdf)[0], 0, 400, 0)
            k = 400 / 72
            y, x = int((tops_y := res.staves[3].top) - 3 * res.sp), int(480 * k)
            self.assertFalse(((res.owner[y - 4:y + 5, x - 4:x + 5] >= pt.OWN_HEADER_BASE)).any())
            st = res.staves[0]
            col = res.owner[int(st.bottom + 0.5 * res.sp):int(st.bottom + 2.5 * res.sp),
                            int(110.4 * k) - 3:int(110.4 * k) + 4]
            self.assertFalse(((col >= 0) & (col < len(res.staves))).any())
            del tops_y


def group_line(notes, bars, width=200, key=True, first=False, parts=("A", "B", "C"),
               tops=(40, 170, 300), nums=None, why=""):
    """Synthetic group line, sp 10: one staff per part at rows tops (clef,
    key signature, note heads (x, dy below the staff top) per staff, barlines
    through every staff), bracket, labels."""
    img = np.zeros((tops[-1] + 90, width), bool)
    for t in tops[:len(parts)]:
        for k in range(5):
            img[t + 10 * k, :] = True
        for x0 in (6, 13, 20):
            img[t - 12:t + 54, x0:x0 + 3] = True
        if key:
            for x0 in (36, 40, 48, 52):
                img[t + 4:t + 22, x0:x0 + 2] = True
        for x, dy in notes:
            img[t + dy:t + dy + 7, x:x + 8] = True
        for b in bars:
            img[t:t + 41, b:b + 2] = True
    ts = list(tops[:len(parts)])
    return pt.Strip(img, 0, ts[0], ts[-1] + 40, 10.0, np.zeros_like(img), bars_x=list(bars),
                    bar_nums=list(nums or range(1, len(bars) + 1)), ends_at_bar=not why,
                    movement=first, bracket=True, bars_why=why,
                    staff_labels=[(n, t, t + 40) for n, t in zip(parts, ts)])


@needs_deps
class TestLabelAtThePageEdge(unittest.TestCase):
    """0.63.7 (LBL-1): the first letter of a label printed to the page edge was dropped as an edge
    artefact ("Bass Trombone" read as "ass Trombone")."""

    def test_the_label_keeps_its_first_letter(self):
        def extra(page, tops):
            page.insert_text((1, tops[0] + 2.5 * 6), "Bass Trombone", fontsize=11)
        with tempfile.TemporaryDirectory() as tmp:
            pdf = os.path.join(tmp, "s.pdf")
            make_score_pdf(pdf, labels=("", "Tenor", "Bass"), extra=extra)
            doc = pymupdf.open(pdf)
            res = pt.analyse_page(doc[0], 0, 400, 0)
            self.assertEqual(res.staves[0].label, "Bass Trombone")


class TestLineEndAtBarline(unittest.TestCase):
    """A final or repeat barline (thin + thick) is found at its middle, up to
    2.2 sp before the staff end: the line still ends at a barline."""

    def ends(self, gap_sp):
        from types import SimpleNamespace
        res = SimpleNamespace(staves=[SimpleNamespace(x0=0, x1=1000)], sp=10.0,
                              barlines={0: [300, 600, int(1000 - gap_sp * 10)]}, courtesy=set())
        s = flow_line([], [10], width=1000)
        pt.set_bar_geometry(s, res, [0], 0, [1, 2, 3])
        return s

    def test_final_barline_found_at_its_middle_ends_the_line(self):
        for gap in (0.1, 2.0, 2.2, 2.5):
            with self.subTest(gap=gap):
                self.assertTrue(self.ends(gap).ends_at_bar)

    def test_a_partial_bar_does_not_end_the_line(self):
        for gap in (2.6, 5.0, 20.0):
            with self.subTest(gap=gap):
                self.assertFalse(self.ends(gap).ends_at_bar)
        self.assertAlmostEqual(self.ends(5.0).end_gap_sp, 5.0, places=1)

    def test_the_limit_is_one_constant(self):
        self.assertEqual(pt.BAR_END_SP, 2.5)


@needs_deps
class TestGroupPrefixes(unittest.TestCase):
    """The clef and key prefix of group lines and the group lines themselves (DESIGN.md §4.3
    item 11, 0.3.0-dev.34; re-flow of groups was removed in 0.39.0)."""

    def lines(self):
        return [group_line([(70, 4), (110, 20)], [100, 140, 198], first=True),
                group_line([(75, 20), (120, 12)], [105, 150, 198]),
                group_line([(72, 12), (125, 4)], [110, 160, 198])]

    def test_prefix_is_found_for_group_lines(self):
        pre = pt.find_prefixes(self.lines())
        for i, p in enumerate(pre):
            with self.subTest(line=i):
                self.assertIsNotNone(p)
                self.assertTrue(54 <= p[0] <= 60, p)

    def test_line_alone_between_rest_lines_borrows_the_prefix_of_its_movement(self):
        """A multi-bar rest line has no staff labels, so it splits the movement
        into segments; a line that stands alone in its segment still gets the
        clef and key of the movement (and is cut), a line of another movement
        does not borrow."""
        from types import SimpleNamespace
        a = self.lines()
        rest = group_line([], [198])
        rest.staff_labels = []
        rest.rest_src = (None, None, SimpleNamespace(bars=6))
        lone = group_line([(72, 12), (125, 4)], [110, 160, 198])
        ls = a[:2] + [rest, lone]
        pre = pt.find_prefixes(ls)
        self.assertIsNone(pre[2])
        self.assertIsNotNone(pre[3])
        self.assertIn(pre[3][1], (0, 1))
        ls[3].movement = True                                       # another movement: no donor
        self.assertIsNone(pt.find_prefixes(ls)[3])

    def damaged(self, key_fix=None):
        """Three lines with a clean prefix and a fourth in the same segment whose clef is damaged
        (a stroke of the clef is faded away, as a faded or dotted scan makes it): the exact test of
        `_diverge` stops after a few px, so no prefix gap is found. key_fix(img, tops) changes
        the key signature of the fourth line."""
        ls = self.lines()
        lone = group_line([(72, 12), (125, 4)], [110, 160, 198])
        for t in (40, 170, 300):
            lone.img[t - 12:t + 54, 12:16] = False                   # a broken clef: its middle stroke is gone
        if key_fix:
            key_fix(lone.img, (40, 170, 300))
        return ls + [lone]

    def test_damaged_clef_takes_the_prefix_of_its_neighbours_when_the_key_agrees(self):
        """Real item (a trombone group on a faded scan): two lines had a clef the exact test could
        not match, stayed whole, and their width held the staff of the whole part at 5 mm."""
        ls = self.damaged()
        g = [pt._group_view(x) for x in ls]
        self.assertLess(pt._diverge(g[3], g[0]), 3 * ls[0].sp)       # the exact test fails at once
        pre = pt.find_prefixes(ls)
        self.assertIsNotNone(pre[3])
        self.assertEqual(pre.borrowed, {3: 2})                       # from the nearest line
        self.assertEqual(pre[3][0], 0)                               # it keeps its own clef in the first bar

    def test_a_key_change_on_one_staff_is_not_borrowed(self):
        """One staff of three has another key signature (a key change, here an accidental more):
        the mismatch of that staff alone refuses the line."""
        def key_change_on_b(img, tops):
            img[tops[1] - 4:tops[1] + 44, 56:63] = True
        ls = self.damaged(key_change_on_b)
        pre = pt.find_prefixes(ls)
        self.assertIsNone(pre[3])
        self.assertEqual(pre.borrowed, {})

    def test_an_added_accidental_is_not_borrowed(self):
        def one_more(img, tops):
            img[tops[2] - 4:tops[2] + 44, 56:63] = True
        self.assertIsNone(pt.find_prefixes(self.damaged(one_more))[3])

    def test_prefix_agrees_compares_the_key_staff_by_staff_and_not_the_clef(self):
        ls = self.damaged()
        lone, donor = ls[3], ls[2]
        self.assertTrue(pt._prefix_agrees(lone, donor, 55))          # the clef differs, the key does not
        other = group_line([(72, 12), (125, 4)], [110, 160, 198])
        other.img[36:84, 56:63] = True                               # another key on the first staff
        self.assertFalse(pt._prefix_agrees(lone, other, 55))
        self.assertFalse(pt._prefix_agrees(other, donor, 55))        # and the other way round
        two = group_line([(72, 12)], [110, 198], parts=("A", "B"), tops=(40, 170))
        self.assertFalse(pt._prefix_agrees(lone, two, 55))           # not the same staves

    def test_a_damaged_line_in_another_segment_gets_no_donor(self):
        from types import SimpleNamespace
        ls = self.damaged()
        rest = group_line([], [198])
        rest.staff_labels = []
        rest.rest_src = (None, None, SimpleNamespace(bars=6))
        ls.insert(3, rest)                                           # a rest line splits the segment
        self.assertIsNone(pt.find_prefixes(ls)[4])

    def odd_lone(self, tops):
        """Two lines, a multi-bar rest line, and a lone line whose staves lie a few px off the
        others (scan jitter). The lone line has no gap of its own to compare: it must borrow."""
        from types import SimpleNamespace
        ls = self.lines()[:2]
        rest = group_line([], [198])
        rest.staff_labels = []
        rest.rest_src = (None, None, SimpleNamespace(bars=6))
        return ls + [rest, group_line([(72, 12), (125, 4)], [110, 160, 198], tops=tops)]

    def test_line_with_staves_a_few_px_off_still_borrows_a_prefix(self):
        """Real item: one line of a trombone group had its staves 2 and 3 px off
        (0.2 sp) from every other line, so no line could lend it a prefix: it
        stayed whole and its width capped the staff of the whole part."""
        ls = self.odd_lone((40, 168, 298))
        self.assertFalse(pt._same_stack(ls[0], ls[3]))              # beyond the join tolerance
        self.assertTrue(pt._same_stack(ls[0], ls[3], pt.PREFIX_STACK_SP))
        pre = pt.find_prefixes(ls)
        self.assertIsNotNone(pre[3])
        self.assertIn(pre[3][1], (0, 1))

    def test_a_staff_far_off_gets_no_prefix(self):
        ls = self.odd_lone((40, 176, 300))                          # 6 px: 0.6 sp
        self.assertIsNone(pt.find_prefixes(ls)[3])

    def test_a_barline_may_lie_inside_the_prefix(self):
        """A line whose first barline lies inside its own prefix (a bar cut by a line
        break leaves no music after the key signature) still gets its prefix."""
        ls = self.lines()
        ls[1] = group_line([(75, 20), (120, 12)], [50, 150, 198])
        pre = pt.find_prefixes(ls)
        self.assertGreater(pre[1][0], 50)                           # the barline is inside the prefix

    def test_label_column_is_equal_on_every_group_line(self):
        ls = self.lines()
        out = pt.finish_lines(ls, "G", True)
        self.assertEqual(len({o.indent for o in out}), 1)
        self.assertGreater(out[0].indent, 0)
        self.assertEqual(len({pt.anchor(o) for o in out}), 1)       # staves start at one column

    def test_other_staves_never_share_a_prefix(self):
        ls = self.lines()
        ls[1] = group_line([(75, 20), (120, 12)], [105, 150, 198], parts=("A", "C"),
                           tops=(40, 170))
        self.assertFalse(pt._same_stack(ls[0], ls[1]))
        pre = pt.find_prefixes(ls)
        self.assertTrue(pre[1] is None or pre[1][1] == 1)           # never the prefix of another stack
        stack = group_line([(75, 20)], [105, 198], tops=(40, 176, 300))   # staff 2 moved 6 px
        self.assertFalse(pt._same_stack(ls[0], stack))

    def test_rest_line_has_no_prefix_and_keeps_its_bracket(self):
        ls = self.lines()
        items = pt.fill_rests([ls[0], pt.RestRun(8, 4), ls[1]], {})
        items[1].bracket = True
        pre = pt.find_prefixes(items)
        self.assertIsNone(pre[1])                                   # a rest line has no prefix
        self.assertIsNotNone(items[1].rest_src)
        self.assertTrue(items[1].bracket)

    def test_group_bars_only_where_every_staff_has_the_stroke(self):
        with tempfile.TemporaryDirectory() as d:
            pdf = os.path.join(d, "s.pdf")
            make_score_pdf(pdf, lyrics=False)
            res = pt.analyse_page(pymupdf.open(pdf)[0], 0, 400, 0)
            grp = [st.idx for st in res.systems[0]]
            g0 = res.staves[grp[0]].system
            bx, nn, why = pt.group_bars(res, grp, g0, [1, 2, 3])
            self.assertEqual((len(bx), nn, why), (3, [1, 2, 3], ""))
            st = res.staves[grp[2]]                     # erase barline 2 on the last staff
            x = res.barlines[g0][1]
            w = int(res.sp)
            res.owner[int(st.top - 5):int(st.bottom + 6), x - w:x + w] = pt.OWN_NONE
            bx, nn, why = pt.group_bars(res, grp, g0, [1, 2, 3])
            self.assertEqual(len(bx), 2)
            self.assertEqual(nn, [1, 2])                # merged bars 2+3 keep the number 2
            self.assertEqual(pt.group_bars(res, grp, g0, [1, 2])[2],
                             "bar numbers do not match the barlines")

    def test_group_bars_numbers_a_line_whose_last_bar_has_no_closing_barline(self):
        # one bar more than barlines and the line ends inside a bar: the barlines still carry the numbers
        with tempfile.TemporaryDirectory() as d:
            pdf = os.path.join(d, "s.pdf")
            make_score_pdf(pdf, lyrics=False)
            res = pt.analyse_page(pymupdf.open(pdf)[0], 0, 400, 0)
            grp = [st.idx for st in res.systems[0]]
            g0 = res.staves[grp[0]].system
            res.barlines[g0] = res.barlines[g0][:2]               # the last bar is not closed
            bx, nn, why = pt.group_bars(res, grp, g0, [1, 2, 3])
            self.assertEqual((len(bx), nn, why), (2, [1, 2], ""))

    def test_group_bars_gives_no_number_when_a_closed_line_has_one_number_too_many(self):
        # a barline stands at the end: the extra number is a stub bar at the start (a false barline
        # next to the clef); the barlines are not given a number that may be one too low
        with tempfile.TemporaryDirectory() as d:
            pdf = os.path.join(d, "s.pdf")
            make_score_pdf(pdf, lyrics=False)
            res = pt.analyse_page(pymupdf.open(pdf)[0], 0, 400, 0)
            grp = [st.idx for st in res.systems[0]]
            g0 = res.staves[grp[0]].system
            bx, nn, why = pt.group_bars(res, grp, g0, [1, 2, 3, 4])
            self.assertEqual((len(bx), nn, why), (3, [], ""))

    def test_pages_and_page_turns_treat_group_lines_as_ordinary_lines(self):
        opts = {**pt.LAYOUT_DEFAULTS, "scale": 1.0}
        ls = self.lines() * 6
        for s_ in ls[1:]:
            s_.movement = False
        self.assertGreater(pt.pitches(ls, opts)[0], 0)
        pages, _ = pt.layout_pages(ls, 400, {**opts, "scale": 0.3})[:2]
        self.assertGreaterEqual(len(pages), 1)
        self.assertEqual(sum(len(pg) for pg in pages), len(ls))    # no line lost
        self.assertEqual([pt.turns(n) for n in (1, 2, 3, 5)], [0, 0, 1, 2])

@needs_deps
class TestGroupBuildReal(unittest.TestCase):
    """The real engine on a synthetic 3-staff score: a group build, workers give the same file
    as the serial build, part keys change only that part, and an old reflow=on is ignored."""

    def run_build(self, d, systems, jobs, *args, layout=None):
        pdf = os.path.join(d, "s.pdf")
        make_score_pdf(pdf, systems=systems, staves=3, lyrics=False)
        env = dict(os.environ, PARTITOR_ALLOW_ROOT="1", PARTITOR_JOBS=str(jobs))
        run = lambda *a: subprocess.run([sys.executable, SRC, *a], capture_output=True,
                                        text=True, env=env)
        r = run("detect", pdf, "--dpi", "300")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        lp = Path(d, "s.partitor", "layout.yaml")
        lay = yaml.safe_load(lp.read_text())
        lay["groups"] = {"G": ["Alto", "Tenor", "Bass"]}
        if layout:
            lay.setdefault("layout", {}).update(layout)
        lp.write_text(yaml.safe_dump(lay, sort_keys=False))
        r = run("build", pdf, "--large", "off", *args)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        return r.stdout + r.stderr, Path(d, "s.partitor", "parts", "04-G.pdf")

    @staticmethod
    def sig(f):
        import hashlib
        return [hashlib.md5(pg.get_pixmap(dpi=50).samples).hexdigest() for pg in pymupdf.open(str(f))]

    def test_workers_give_the_same_group_file(self):
        args = ("--max-staff-mm", "12", "--page-count", "3")
        with tempfile.TemporaryDirectory() as a, tempfile.TemporaryDirectory() as b:
            txt, f1 = self.run_build(a, 2, 1, *args)
            self.assertIn("G:  2 systems  ", txt)
            _, f2 = self.run_build(b, 2, 2, *args)
            self.assertEqual(self.sig(f1), self.sig(f2))

    def test_a_part_can_have_its_own_paper(self):
        """0.8.4: the group on ledger while the item is on Letter."""
        with tempfile.TemporaryDirectory() as a:
            txt, f = self.run_build(a, 1, 1, layout={"parts": {"G": {"paper": "ledger"}}})
            self.assertIn("G: own layout paper=ledger", txt)
            r = pymupdf.open(str(f))[0].rect
            self.assertEqual((round(r.width), round(r.height)), (1224, 792))
        with tempfile.TemporaryDirectory() as b:
            _, f = self.run_build(b, 1, 1)
            self.assertEqual(round(pymupdf.open(str(f))[0].rect.width), 612)

    def part_pages(self, layout=None):
        """Page signatures of Alto and Tenor of a 2-system build."""
        with tempfile.TemporaryDirectory() as d:
            _, g = self.run_build(d, 2, 1, layout=layout)
            return {n: self.sig(g.parent / f) for n, f in
                    (("Alto", "01-Alto.pdf"), ("Tenor", "02-Tenor.pdf"))}

    def test_part_ink_changes_only_that_part(self):
        """0.8.86: Alto:ink=darker reached no strip (the item value was read)."""
        base = self.part_pages()
        dark = self.part_pages({"parts": {"Alto": {"ink": "darker"}}})
        self.assertNotEqual(dark["Alto"], base["Alto"])
        self.assertEqual(dark["Tenor"], base["Tenor"])

    def test_part_bar_number_size_and_height_change_only_that_part(self):
        base = self.part_pages()
        for key, val in (("bar_size", 4.0), ("bar_raise", 3.0)):
            with self.subTest(key=key):
                new = self.part_pages({"parts": {"Alto": {key: val}}})
                self.assertNotEqual(new["Alto"], base["Alto"])
                self.assertEqual(new["Tenor"], base["Tenor"])

    def test_binding_narrows_the_text_and_the_staff(self):
        def staff(d, *args, layout=None):
            txt, _ = self.run_build(d, 1, 1, *args, layout=layout)
            import re
            return float(re.search(r"G:  .*staff ([0-9.]+) mm", txt).group(1))
        with tempfile.TemporaryDirectory() as a, tempfile.TemporaryDirectory() as b:
            wide = staff(a, "--margin-side", "8", "--duplex", "on")
            bound = staff(b, "--margin-side", "8", "--duplex", "on", layout={"binding": 60.0})
            self.assertLess(bound, wide)

    def test_an_old_reflow_setting_is_ignored_with_a_note(self):
        """0.39.0: reflow=on of an older version (item or part) changes nothing; the build says so."""
        with tempfile.TemporaryDirectory() as a, tempfile.TemporaryDirectory() as b:
            txt, f1 = self.run_build(a, 1, 1, layout={"reflow": "on", "parts": {"G": {"reflow": "on"}}})
            self.assertIn("layout: reflow=on is ignored (G): re-flow was removed in 0.39.0", txt)
            self.assertNotIn("re-flow:", txt)
            txt0, f0 = self.run_build(b, 1, 1)
            self.assertNotIn("reflow", txt0)
            self.assertEqual(self.sig(f1), self.sig(f0))


@needs_deps
class TestGroupGapAndSizeFirst(unittest.TestCase):
    """group_gap (stacked staves) and size-first layout on ledger (0.3.0-dev.36)."""

    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.pdf = os.path.join(cls.tmp.name, "s.pdf")
        make_score_pdf(cls.pdf, lyrics=False)
        cls.res = pt.analyse_page(pymupdf.open(cls.pdf)[0], 0, 400, 0)
        cls.grp = [st.idx for st in cls.res.systems[0]]

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def stack(self, gap, runs=None, **kw):
        g, res = self.grp, self.res
        runs = runs or [("A", [g[0]]), ("B", [g[2]])]
        return pt.group_strip(res, g, runs, pt.OWN_HEADER_BASE + res.staves[g[0]].system,
                              gap_sp=gap, **kw)

    def test_group_gap_sets_the_space_between_staves(self):
        sp = self.res.sp
        for gap in (6.0, 20.0):                      # wider than the ink guard needs
            with self.subTest(gap=gap):
                (_, t1, _), (_, t2, _) = self.stack(gap).staff_labels
                self.assertAlmostEqual((t2 - t1) / sp, 4 + gap, delta=0.6)
        # a small gap: the staves come closer than the source, never closer than the ink guard
        (_, t1, _), (_, t2, _) = self.stack(1.0).staff_labels
        (_, u1, _), (_, u2, _) = self.stack(None).staff_labels
        self.assertLess(t2 - t1, u2 - u1)
        self.assertGreaterEqual((t2 - t1) / sp, 4 + 1.0)

    def test_a_group_line_knows_its_staves(self):
        g = self.grp
        for gap in (None, 6.0):
            for runs, want in (([("A", [g[0]]), ("P", [g[1], g[2]])], 3), ([("A", [g[0]]), ("B", [g[2]])], 2)):
                with self.subTest(gap=gap, staves=want):
                    self.assertEqual(self.stack(gap, runs=runs).n_staves, want)

    def test_no_group_gap_keeps_the_source_distance(self):
        g, res = self.grp, self.res
        a = pt.group_strip(res, g, [("A", [g[0]]), ("B", [g[2]])],
                           pt.OWN_HEADER_BASE + res.staves[g[0]].system)
        b = self.stack(None)
        self.assertEqual(a.staff_labels, b.staff_labels)
        self.assertTrue((a.img == b.img).all())

    def test_two_staff_part_without_labels(self):
        g = self.grp
        runs = [("P", [g[0]]), ("P", [g[1]])]
        two = self.stack(30.0, runs=runs, labels=False)
        self.assertEqual(two.staff_labels, [])
        src = pt.make_strip(self.res, [g[0], g[1]],
                            pt.OWN_HEADER_BASE + self.res.staves[g[0]].system)
        self.assertGreater(two.img.shape[0], src.img.shape[0])       # 30 sp apart
        near = self.stack(1.0, runs=runs, labels=False)
        self.assertLessEqual(near.img.shape[0], src.img.shape[0])

    def test_set_key_and_per_part_value(self):
        data = {"parts": ["A", "B"], "groups": {"Trbs": ["A", "B"]}, "layout": {}}
        ch = pt.apply_set(data, ["group_gap=5", "Trbs:group_gap=3"])
        self.assertEqual(data["layout"]["group_gap"], 5.0)
        self.assertEqual(data["layout"]["parts"]["Trbs"]["group_gap"], 3.0)
        self.assertIn("group_gap: source -> 5.0", ch)
        opts = {**pt.LAYOUT_DEFAULTS, "group_gap": 5.0}
        self.assertEqual(pt.own_group_gap(data, "Trbs", opts), 3.0)
        self.assertEqual(pt.own_group_gap(data, "A", opts), 5.0)
        self.assertIsNone(pt.own_group_gap({}, "A", {**pt.LAYOUT_DEFAULTS}))
        pt.apply_set(data, ["group_gap=source", "Trbs:group_gap=source"])
        self.assertNotIn("group_gap", data["layout"])
        for bad in (["group_gap=0.5"], ["group_gap=99"], ["group_gap=x"]):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                pt.apply_set(data, bad)

    def test_ledger_takes_the_largest_staff_first(self):
        def strip():
            img = np.zeros((120, 2000), bool)
            for k in range(5):
                img[40 + 10 * k, :] = True
            return pt.Strip(img, 0, 40, 80, 10.0, np.zeros_like(img))
        strips = [strip() for _ in range(60)]
        opts = {**pt.LAYOUT_DEFAULTS, "paper": "ledger"}
        smax = pt.fit_scale(strips, 400, opts)
        sc, _, n = pt.choose_layout(strips, 400, opts)
        self.assertAlmostEqual(sc, smax, places=6)
        class Asked(set):                                   # call assertion: choose_layout
            asked = 0                                       # reads config.SIZE_FIRST

            def __contains__(self, item):
                Asked.asked += 1
                return super().__contains__(item)
        saved = config.SIZE_FIRST
        try:
            config.SIZE_FIRST = Asked()                     # the page-turn rule first
            sc2, _, n2 = pt.choose_layout(strips, 400, opts)
        finally:
            config.SIZE_FIRST = saved
        self.assertGreater(Asked.asked, 0)
        self.assertLess(sc2, smax)                           # it gave staff size for turns
        self.assertLessEqual(pt.turns(n2), pt.turns(n))
        lt = {**pt.LAYOUT_DEFAULTS}                          # Letter keeps its rule
        self.assertLess(pt.fit_scale(strips, 400, lt), smax)

    def test_build_with_group_gap_makes_a_shorter_group_line(self):
        with tempfile.TemporaryDirectory() as d:
            pdf = os.path.join(d, "s.pdf")
            make_score_pdf(pdf, lyrics=False)
            env = dict(os.environ, PARTITOR_ALLOW_ROOT="1")
            run = lambda *a: subprocess.run([sys.executable, SRC, *a], capture_output=True,
                                            text=True, env=env)
            self.assertEqual(run("detect", pdf, "--dpi", "300").returncode, 0)
            lp = Path(d, "s.partitor", "layout.yaml")
            lay = yaml.safe_load(lp.read_text())
            lay["groups"] = {"Low": ["Alto", "Bass"]}
            heights = {}
            for gap in (None, 2.0):
                lay["layout"] = {"group_gap": gap} if gap else {}
                lp.write_text(yaml.safe_dump(lay, sort_keys=False))
                r = run("build", pdf, "--large", "off")
                self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
                page = pymupdf.open(Path(d, "s.partitor", "parts", "04-Low.pdf"))[0]
                pix = page.get_pixmap(dpi=72)
                ink = np.frombuffer(pix.samples, np.uint8).reshape(pix.height, pix.width, -1)[..., 0] < 128
                rows = np.where(ink[60:700, :].any(axis=1))[0]      # not the folio
                heights[gap] = rows.max() - rows.min()
            self.assertLess(heights[2.0], heights[None])


@needs_deps
class TestMergeRestBars(unittest.TestCase):
    """Bars that hold only measure rests on every staff become one multi-bar rest."""

    BARS = [130, 230, 330, 430]       # barline x: bar 0 starts at PRE
    PRE = 30

    def line(self, staves=1, hollow=None, note=None, mark=None, rests=(0, 1, 2),
             kind="whole", dot=None, remnant=False):
        """sp 10; remnant: a run of one row beside line 2 through each rest bar, joined to
        its rest (a thick staff line of a scan); a staff top at 40, 140, ...; a whole rest hangs under line 2 in each
        bar of `rests`; `note` (bar, staff): a quarter note instead; `hollow`
        (bar, staff): a whole note."""
        h = 40 + 100 * staves
        img = np.zeros((h, 440), bool)
        tops = [40 + 100 * k for k in range(staves)]
        for t0 in tops:
            for k in range(5):
                img[t0 + 10 * k, :] = True
        starts = [self.PRE] + [b + 2 for b in self.BARS[:-1]]
        for b in rests:
            for k, t0 in enumerate(tops):
                cx = starts[b] + 40
                if (b, k) == note:
                    img[t0 + 20:t0 + 28, cx:cx + 9] = True
                    img[t0 - 5:t0 + 24, cx + 8:cx + 10] = True       # a stem
                elif (b, k) == hollow:
                    img[t0 + 20:t0 + 30, cx:cx + 13] = True
                    img[t0 + 22:t0 + 28, cx + 3:cx + 10] = False
                elif kind == "breve":
                    img[t0 + 10:t0 + 21, cx:cx + 11] = True          # a block filling a space, 1 sp
                else:
                    img[t0 + 11:t0 + 16, cx:cx + 14] = True          # whole rest, 0.5 sp
                if remnant and (b, k) != note:
                    img[t0 + 12, starts[b] + 22:starts[b] + 72] = True
                if dot and (b, k) != note:
                    dx = cx + (14 if kind == "whole" else 11) + (8 if dot == "near" else 80)
                    img[t0 + 12:t0 + 15, dx:dx + 3] = True           # the dot of a dotted rest
        for b in self.BARS:
            img[tops[0]:tops[-1] + 41, b:b + 2] = True
        s = pt.Strip(img, 0, tops[0], tops[0] + 40, 10.0, np.zeros_like(img),
                     bars_x=list(self.BARS), bar_nums=[10, 11, 12, 13], ends_at_bar=True)
        if mark is not None:
            s.marks = [mark]
        return s

    def test_a_run_of_rest_bars_is_found(self):
        self.assertEqual(pt.rest_bar_runs(self.line(), self.PRE), [(0, 2)])
        self.assertEqual(pt.rest_bar_runs(self.line(staves=3), self.PRE), [(0, 2)])

    def test_the_first_bar_needs_a_known_start(self):
        self.assertEqual(pt.rest_bar_runs(self.line(), None), [(1, 2)])

    def test_a_bar_with_a_note_is_never_merged(self):
        self.assertEqual(pt.rest_bar_runs(self.line(note=(1, 0)), self.PRE), [])
        self.assertEqual(pt.rest_bar_runs(self.line(staves=3, note=(2, 2)), self.PRE), [(0, 1)])
        self.assertEqual(pt.rest_bar_runs(self.line(rests=(0, 1, 2, 3)), self.PRE), [(0, 3)])

    def test_a_whole_note_is_not_a_rest(self):
        """A hollow whole note on one staff keeps its bar."""
        self.assertEqual(pt.rest_bar_runs(self.line(staves=3, hollow=(0, 1)), self.PRE), [(1, 2)])

    def test_breve_and_dotted_rests_are_merged(self):
        # score D Bassus: a block filling a space, and dotted whole rests
        self.assertEqual(pt.rest_bar_runs(self.line(kind="breve"), self.PRE), [(0, 2)])
        self.assertEqual(pt.rest_bar_runs(self.line(dot="near"), self.PRE), [(0, 2)])
        self.assertEqual(pt.rest_bar_runs(self.line(staves=3, kind="breve", dot="near"), self.PRE),
                         [(0, 2)])

    def test_a_staff_line_remnant_joined_to_the_rest_is_no_ink(self):
        # P-091, score D p28 Bassus bar 74: a thick line left a run of one row through the bar,
        # joined to the rest block (0.60.0: a block 5 sp wide, the bar was not a rest bar)
        self.assertEqual(pt.rest_bar_runs(self.line(remnant=True), self.PRE), [(0, 2)])
        self.assertEqual(pt.rest_bar_runs(self.line(remnant=True, note=(1, 0)), self.PRE), [])

    def test_a_dot_far_from_the_rest_keeps_the_bar(self):
        self.assertEqual(pt.rest_bar_runs(self.line(dot="far"), self.PRE), [])

    def test_a_single_rest_bar_is_kept(self):
        self.assertEqual(pt.rest_bar_runs(self.line(rests=(0,)), self.PRE), [])

    def test_a_rehearsal_mark_keeps_its_bar(self):
        """The mark stands at the start of bar 2: that bar stays."""
        self.assertEqual(pt.rest_bar_runs(self.line(mark=(240, "A")), self.PRE), [(0, 1)])

    def merged(self, **kw):
        return pt.merge_rest_bars([self.line(**kw)], {"rests": "compress"}, pre=[(self.PRE, 0)])[0]

    def rest_line(self, bar_no, **kw):
        s = self.merged(rests=(0, 1, 2, 3), **kw)
        s.bar_no = bar_no
        return s

    def test_lines_of_rests_become_one_line(self):
        # score D Bassus: lines "2", "2" and "4" are one line "8"
        a, b, c = self.rest_line(71), self.rest_line(73), self.rest_line(75)
        self.assertEqual(a.rest_counts, [4])
        out = pt.coalesce_rest_lines([a, b, c], {"rests": "compress"})
        self.assertEqual(len(out), 1)
        self.assertEqual(out[0].rest_label[1], "12")
        self.assertEqual(out[0].bar_no, 71)
        self.assertIsNotNone(out[0].rest_src)

    def test_a_line_with_a_note_ends_the_run(self):
        note = self.line(note=(1, 0))
        note.bar_no = 73
        out = pt.coalesce_rest_lines([self.rest_line(71), note, self.rest_line(75), self.rest_line(77)],
                                     {"rests": "compress"})
        self.assertEqual(len(out), 3)
        self.assertIs(out[1], note)
        self.assertEqual(out[2].rest_label[1], "8")

    def test_rest_lines_stay_when_rests_are_kept_or_marked(self):
        a, b = self.rest_line(71), self.rest_line(73)
        self.assertEqual(len(pt.coalesce_rest_lines([a, b], {"rests": "keep"})), 2)
        b.marks = [(120, "B")]
        self.assertEqual(len(pt.coalesce_rest_lines([a, b], {"rests": "compress"})), 2)
        c = self.rest_line(75)
        c.movement = True
        self.assertEqual(len(pt.coalesce_rest_lines([self.rest_line(71), c], {"rests": "compress"})), 2)

    def test_the_merge_rebuilds_the_line(self):
        s = self.line(staves=3)
        out = self.merged(staves=3)
        self.assertEqual(len(out.bars_x), 2)
        self.assertEqual(out.bar_nums, [10, 13])                      # the merged bar keeps its first number
        self.assertLess(out.img.shape[1], s.img.shape[1])
        self.assertEqual([(tx, off) for _, tx, off in out.rest_labels], [("3", 0), ("3", 100), ("3", 200)])
        self.assertTrue(all(self.PRE < cx < out.bars_x[0] for cx, _, _ in out.rest_labels))
        for t0 in (40, 140, 240):                                     # an H-bar on every staff
            self.assertGreater(int(out.img[t0 + 20, self.PRE + 30:out.bars_x[0] - 30].sum()), 0)
        d = out.bars_x[1] - s.bars_x[3]                               # the last bar is the old one, moved
        self.assertTrue((out.img[:, s.bars_x[2] + 10 + d:s.bars_x[3] + 2 + d]
                         == s.img[:, s.bars_x[2] + 10:s.bars_x[3] + 2]).all())
        self.assertEqual(out.img.shape, out.hdr.shape)
        self.assertEqual(len(pt.rest_boxes(out)), 3)                  # a count above every staff

    def test_the_count_stands_above_every_staff(self):
        out = self.merged(staves=3)
        boxes = pt.rest_boxes(out)
        bases = sorted(b[3] for b in boxes)
        self.assertEqual(len(bases), 3)
        for base, t0 in zip(bases, (40, 140, 240)):
            self.assertLess(base, t0)                                   # above its staff ...
            self.assertGreater(base, t0 - 100 + 40)                     # ... and below the staff above it
        self.assertEqual(len(pt.rest_boxes(out, top_only=True)), 1)     # line spacing keeps only the top one free

    def test_a_count_a_pixel_off_the_top_line_keeps_its_place_free(self):
        """The row of a count is measured from the ink: on a scan it is often 1 or 2 px off the top line."""
        import dataclasses
        s = self.merged(staves=3)
        want = pt.profiles(s, 400, 4.0)[1]
        for off in (1, 2, -1):
            near = dataclasses.replace(s, rest_labels=[(cx, tx, row + off) for cx, tx, row in s.rest_labels])
            self.assertEqual(len(pt.rest_boxes(near, top_only=True)), 1, off)
            got = pt.profiles(near, 400, 4.0)[1]
            self.assertEqual((got < s.staff_top - 10).tolist(), (want < s.staff_top - 10).tolist(), off)

    def test_a_count_without_a_row_is_above_the_top_staff(self):
        """Saved lines of 0.8.11 have (x, text) counts."""
        s = self.merged(staves=3)
        import dataclasses
        old = dataclasses.replace(s, rest_labels=[(cx, tx) for cx, tx, _ in s.rest_labels[:1]])
        box = pt.rest_boxes(old)[0]
        self.assertLess(box[3], old.staff_top)

    def test_every_staff_line_runs_across_the_new_measure(self):
        out = self.merged(staves=3)
        for t0 in (40, 140, 240):
            for k in range(5):
                self.assertTrue(out.img[t0 + 10 * k, 5:out.img.shape[1] - 5].all())

    def test_rests_keep_leaves_the_lines_alone(self):
        s = self.line()
        self.assertIs(pt.merge_rest_bars([s], {"rests": "keep"}, pre=[(self.PRE, 0)])[0], s)

    def test_a_line_without_a_run_keeps_its_image(self):
        s = self.line(note=(1, 0))
        out = pt.merge_rest_bars([s], {}, pre=[(self.PRE, 0)])[0]
        self.assertIs(out.img, s.img)                                 # nothing merged
        self.assertEqual(out.bars_x, s.bars_x)
        self.assertEqual((out.rest_in, out.rest_out), (1, 0))         # but bar 0 is a one-bar rest at the edge

    def test_a_single_rest_bar_at_either_edge_is_a_one_bar_rest(self):
        a = pt.merge_rest_bars([self.line(rests=(0,), note=(0, 0))], {}, pre=[(self.PRE, 0)])[0]
        self.assertEqual((a.rest_in, a.rest_out), (0, 0))             # a note in bar 0: no rest
        b = pt.merge_rest_bars([self.line(rests=(0, 1, 2, 3), note=(1, 0))], {}, pre=[(self.PRE, 0)])[0]
        self.assertEqual((b.rest_in, b.rest_out), (1, 2))             # bar 0 alone; bars 2-3 at the end
        c = pt.merge_rest_bars([self.line(rests=(0,))], {"rests": "keep"}, pre=[(self.PRE, 0)])[0]
        self.assertEqual((c.rest_in, c.rest_out), (0, 0))             # rests: keep records nothing

    def test_a_letter_cuts_the_rest_of_an_absent_part(self):
        from partitor.build import rest_runs
        runs = rest_runs(6, 55, True, None, [[3, "C"]], [55, 56, 57, 58, 59, 60])
        self.assertEqual([(r.bars, r.first, r.movement, r.mark) for r in runs],
                         [(3, 55, True, None), (3, 58, False, "C")])
        self.assertEqual([(r.bars, r.mark) for r in rest_runs(4, 9, False, None, [[0, "B"]], [])],
                         [(4, "B")])

    def test_a_letter_on_a_shared_bar_moves_to_the_next_system(self):
        from partitor.build import late_marks
        sy = [{"id": "p7.s3", "map": ["Canto"]}, {"id": "p7.s4", "map": ["Canto", "Alto"]}]
        marks = {"p7.s3": [[1, "C"]]}
        self.assertEqual(late_marks(sy, marks, {"p7.s3": 1}), {"p7.s4": [("C", ["Canto"])]})
        self.assertEqual(late_marks(sy, marks, {"p7.s3": 2}), {})       # the bar is its own
        self.assertEqual(late_marks(sy, marks, {}), {})

    def test_a_rest_line_with_a_letter_shows_it_and_is_not_joined(self):
        from partitor.model import RestRun
        plain = self.rest_line(71)
        out = pt.fill_rests([self.line(), RestRun(3, 14), RestRun(5, 17, mark="C"),
                             RestRun(2, 22)], {})
        self.assertEqual([[t for _, t in s.marks] for s in out], [[], [], ["C"]])
        self.assertEqual([s.rest_src[2].bars for s in out[1:]], [3, 7])
        wide = pt.justify(out[2], out[2].img.shape[1] + 50)
        self.assertEqual([t for _, t in wide.marks], ["C"])             # kept when drawn again
        joined = pt.coalesce_rest_lines([out[1], out[2], plain], {})
        self.assertEqual(len(joined), 3)

    def test_a_merge_that_saves_nothing_is_not_made(self):
        import dataclasses
        narrow = dataclasses.replace(self.line(), bars_x=[60, 90, 120, 150])
        self.assertIs(pt._merge_run(narrow, 0, 1, 10), narrow)

    def test_the_count_moves_with_justify_and_indent(self):
        out = self.merged()
        j = pt.justify(out, out.img.shape[1] + 80)
        self.assertEqual(len(j.rest_labels), 1)
        self.assertGreaterEqual(j.rest_labels[0][0], out.rest_labels[0][0])
        self.assertEqual(pt.pad_left(j, 12).rest_labels[0][0], j.rest_labels[0][0] + 12)

    def test_the_planner_sees_the_shorter_line(self):
        s = self.line(staves=3)
        before = pt.read_source([s], {}, 150).lines[0]["whole"]
        after = pt.read_source([self.merged(staves=3)], {}, 150).lines[0]["whole"]
        self.assertLess(after, before)

    def test_justify_stretches_the_h_bar_and_keeps_the_count_in_its_middle(self):
        """A merged rest that fills most of the line: its H-bar is not mistaken for a staff line,
        takes most of the extra space, and the count stays centred over it."""
        s = self.merged(staves=3)
        wide = pt.justify(s, s.img.shape[1] + 200)
        self.assertGreater(pt.staff_end(wide) - wide.staff_x0, pt.staff_end(s) - s.staff_x0)
        mid = 40 + 20
        band = lambda st: st.img[mid - 4:mid + 5].all(axis=0)

        def hbar(st):
            cx = int(st.rest_labels[0][0])
            b = band(st)
            a = z = cx
            while a > 0 and b[a - 1]:
                a -= 1
            while z + 1 < len(b) and b[z + 1]:
                z += 1
            return a, z + 1
        a0, z0 = hbar(s)
        a1, z1 = hbar(wide)
        self.assertGreater(z1 - a1, z0 - a0 + 100)                    # most of the 200 px went into the bar
        self.assertLessEqual(abs(wide.rest_labels[0][0] - (a1 + z1) / 2.0), 1.0)    # the count is centred
        self.assertEqual(len({round(c) for c, _, _ in wide.rest_labels}), 1)        # one column for all staves

    def test_justify_gives_the_blank_beside_an_h_bar_no_share(self):
        """0.39.1: the gap between an H-bar and the barline of its bar stays as engraved; the
        H-bar takes all the extra space (before, that gap took one share of four)."""
        s = self.merged(rests=(0, 1, 2, 3), staves=3)
        a0, z0 = pt._hbar_spans(s)[0]
        wide = pt.justify(s, s.img.shape[1] + 200)
        a1, z1 = pt._hbar_spans(wide)[0]
        self.assertEqual(a1, a0)                                              # the H-bar starts where it did
        self.assertEqual(wide.bars_x[-1] - z1, s.bars_x[-1] - z0)             # the gap to the barline is kept
        self.assertGreaterEqual(z1 - a1, z0 - a0 + 195)                       # the H-bar took the 200 px

    def test_a_rest_that_fills_the_line_keeps_its_staff_lines(self):
        """Few bars, mostly H-bar: the staff lines are still found from the staff, not the ink."""
        s = self.merged(staves=3)
        self.assertEqual(len(pt.staff_lines(s)), 3)
        wide = pt.justify(s, s.img.shape[1] + 120)
        self.assertEqual(len(pt.staff_lines(wide)), 3)

    def courtesy_line(self):
        """The line ends 40 px after its last barline: room for a warning sign."""
        s = self.line()
        s.img[:, 432:] = False
        for k in range(5):
            s.img[40 + 10 * k, 430:] = True
        s.img[42:79, 430 + 8:430 + 9] = False
        s.ends_at_bar, s.courtesy = False, True
        return s

    def test_a_warning_sign_after_the_last_barline_does_not_stop_the_merge(self):
        s = self.courtesy_line()
        self.assertEqual(pt.rest_bar_runs(s, self.PRE), [(0, 2)])
        s.courtesy = False
        self.assertEqual(pt.rest_bar_runs(s, self.PRE), [])

    def test_a_line_with_a_warning_sign_keeps_its_own_line(self):
        s = self.rest_line(71)
        s.courtesy = True
        self.assertEqual(pt.coalesce_rest_lines([s, self.rest_line(75)], {"rests": "compress"})[0].courtesy,
                         True)
        self.assertEqual(len(pt.coalesce_rest_lines([s, self.rest_line(75)], {})), 2)

    def test_justify_adds_nothing_after_the_barline_before_a_warning_sign(self):
        s = self.courtesy_line()
        s.img = s.img[:, :440]
        tail = pt.staff_end(s) - s.bars_x[-1]
        wide = pt.justify(s, s.img.shape[1] + 120)
        self.assertEqual(pt.staff_end(wide) - wide.bars_x[-1], tail)
        self.assertGreater(pt.staff_end(wide), pt.staff_end(s) + 100)

    def test_a_merged_rest_at_a_line_edge_is_recorded(self):
        out = self.merged(staves=3)                                   # bars 0-2 merged, bar 3 music
        self.assertEqual((out.rest_in, out.rest_out), (3, 0))
        mid = pt.merge_rest_bars([self.line(rests=(0, 1, 2, 3), note=(0, 0))], {}, pre=[(self.PRE, 0)])[0]
        self.assertEqual((mid.rest_in, mid.rest_out), (0, 3))         # bars 1-3: a rest at the end
        both = pt.merge_rest_bars([self.line(rests=(1, 2), note=(0, 0))], {}, pre=[(self.PRE, 0)])[0]
        self.assertEqual((both.rest_in, both.rest_out), (0, 0))       # a run in the middle: no edge
        self.assertEqual(self.line().rest_in, 0)

    def test_a_line_with_no_barline_and_one_rest_per_staff_is_a_one_bar_rest(self):
        s = self.line(staves=3, rests=(1,))                           # a rest in the middle of the line
        import dataclasses
        one = dataclasses.replace(s, bars_x=[], bar_nums=[], ends_at_bar=False)
        out = pt.merge_rest_bars([one], {}, pre=[None])[0]
        self.assertEqual((out.rest_in, out.rest_out), (1, 1))
        self.assertIs(out.img, one.img)                               # nothing is drawn again
        note = dataclasses.replace(self.line(staves=3, rests=(1,), note=(1, 1)), bars_x=[], bar_nums=[], ends_at_bar=False)
        self.assertEqual(pt.merge_rest_bars([note], {}, pre=[None])[0].rest_in, 0)     # a note: not a rest
        two = dataclasses.replace(self.line(staves=3, rests=(1, 2)), bars_x=[], bar_nums=[], ends_at_bar=False)
        self.assertEqual(pt.merge_rest_bars([two], {}, pre=[None])[0].rest_in, 0)      # two blocks: not read

    def test_the_rest_count_of_each_bar_is_kept_for_the_cues(self):
        out = self.merged(staves=3)                                   # bars 0-2 merged, bar 3 music
        self.assertEqual(out.rest_counts, [3, 0])
        one = pt.merge_rest_bars([self.line(rests=(0, 1, 2, 3), note=(1, 0))], {}, pre=[(self.PRE, 0)])[0]
        self.assertEqual(len(one.rest_counts), len(one.bars_x))       # one count per bar left
        self.assertEqual(one.rest_counts[:2], [1, 0])                 # bar 0 a one-bar rest, bar 1 notes
        self.assertEqual(sum(one.rest_counts), 3)                     # bars 2-3 add two more bars of rest

    def test_a_multi_bar_rest_block_is_drawn_for_a_span_and_none_for_a_narrow_one(self):
        img = np.zeros((140, 500), bool)
        for k in range(5):
            img[40 + 10 * k, :] = True
        wide = pt.rest_bar_block(img, 30, 430, [40], 10.0)
        self.assertEqual(wide.shape, (140, 260))                      # at most REST_BAR_SP
        self.assertTrue(wide[60, 30:230].all())                       # the H-bar on the middle line
        mid = pt.rest_bar_block(img, 30, 230, [40], 10.0)
        self.assertEqual(mid.shape[1], 170)                           # 0.85 of the span
        self.assertIsNone(pt.rest_bar_block(img, 30, 100, [40], 10.0))    # saves too little

    def hbar(self, style=None, sp=20.0, top=40):
        img = np.zeros((int(top + 6 * sp), 600), bool)
        if style is None:
            pt.draw_hbar(img, top, 100, 400, sp)
        else:
            pt.draw_hbar(img, top, 100, 400, sp, style)
        return img

    def staff_strip(self, **kw):
        img = np.zeros((120, 600), bool)
        for k in range(5):
            img[40 + 10 * k, :] = True
        return pt.Strip(img, 0, 40, 80, 10.0, np.zeros_like(img), **kw)

    def test_the_engraved_h_bar_has_thin_serifs_from_line_2_to_line_4(self):
        img = self.hbar("engraved")                                    # sp 20: top line row 40, middle line row 80
        self.assertEqual(int(img[65, 100:110].sum()), 3)               # the left serif: 0.16 sp is 3 px
        self.assertEqual(int(img[65, 390:400].sum()), 3)               # the right serif ends at the bar's end
        col = img[:, 100]
        self.assertFalse(col[:60].any())                               # nothing above line 2
        self.assertTrue(col[60:102].all())                             # line 2 to line 4 with its thickness
        self.assertFalse(col[102:].any())                              # nothing below line 4
        self.assertEqual(int(img[:, 250].sum()), 21)                   # the bar is 1 sp thick
        self.assertTrue(img[80, 100:400].all())                        # across, on the middle line

    def test_the_heavy_h_bar_is_the_look_of_0_8_30(self):
        img = self.hbar("heavy")
        self.assertEqual(int(img[45, 100:130].sum()), 10)              # a bracket 0.5 sp wide
        self.assertTrue(img[40:122, 100].all())                        # the full staff height
        self.assertEqual(int(img[:, 250].sum()), 19)                   # a bar 0.9 sp thick

    def test_the_bold_h_bar_has_serifs_of_0_35_sp_over_the_full_staff_height(self):
        img = self.hbar("bold")
        self.assertEqual(int(img[45, 100:130].sum()), 7)
        self.assertTrue(img[40:122, 100].all())
        self.assertEqual(int(img[:, 250].sum()), 21)

    def test_an_unknown_h_bar_style_draws_the_default_and_a_small_staff_keeps_a_serif(self):
        self.assertTrue((self.hbar("nonsense") == self.hbar("engraved")).all())
        self.assertTrue((self.hbar(None) == self.hbar("engraved")).all())
        tiny = self.hbar("engraved", sp=6.0, top=10)                   # 0.16 sp is 1 px: the serif keeps 2
        self.assertEqual(int(tiny[17, 100:110].sum()), 2)

    def test_a_merged_block_and_a_rest_line_take_the_h_bar_style(self):
        img = np.zeros((140, 500), bool)
        for k in range(5):
            img[40 + 10 * k, :] = True
        eng = pt.rest_bar_block(img, 30, 430, [40], 10.0)
        hvy = pt.rest_bar_block(img, 30, 430, [40], 10.0, "heavy")
        self.assertFalse(eng[41:49, 20].any())                         # engraved: no serif above line 2
        self.assertTrue(eng[50:71, 20].all())
        self.assertTrue(hvy[40:81, 20].all())                          # heavy: a bracket over the full height
        for style in ("engraved", "bold", "heavy"):
            s = pt.make_rest_strip(self.staff_strip(), None, 0, pt.RestRun(5, 3), {"rest_bar": style})
            self.assertEqual(s.rest_bar, style)
            self.assertEqual(pt.justify(s, 400).rest_bar, style)       # drawn again at the width, same look
        s = pt.make_rest_strip(self.staff_strip(rest_bar="bold"), None, 0, pt.RestRun(5, 3), {})
        self.assertEqual(s.rest_bar, "bold")                           # no option: the line's own

    def test_the_rest_bar_key_is_a_layout_default_and_a_set_key(self):
        self.assertEqual(pt.LAYOUT_DEFAULTS["rest_bar"], "engraved")
        self.assertEqual(pt.SET_KEYS["rest_bar"], ("rest_bar", ("engraved", "bold", "heavy")))
        self.assertEqual(set(pt.REST_BAR_STYLES), {"engraved", "bold", "heavy"})
        self.assertEqual(pt.Strip.__dataclass_fields__["rest_bar"].default, "engraved")


class TestBestShift(unittest.TestCase):
    """prefixes._best_shift (one pass) gives the shift of the plain search over every shift (P-154, TK-D4)."""

    def test_same_shift_as_the_plain_search_on_random_bands(self):
        from partitor import prefixes
        rng = np.random.default_rng(7)
        for t in range(400):
            h, L = int(rng.integers(5, 50)), int(rng.integers(1, 200))
            v, m = int(rng.integers(1, 6)), int(rng.integers(1, 12))
            w0 = int(rng.integers(1, L + 1))
            dens = float(rng.choice([0.02, 0.2, 0.5]))
            A = rng.random((h, L)) < dens
            B = rng.random((h + 2 * v, L + 2 * m)) < dens
            if t % 5 == 0:
                B[:] = False                       # no ink: every shift ties, the first one wins
            self.assertEqual(prefixes._best_shift(A, B, h, v, m, w0),
                             prefixes._best_shift_loop(A, B, h, v, m, w0), t)

    def test_a_moved_copy_is_found(self):
        from partitor import prefixes
        rng = np.random.default_rng(3)
        A = rng.random((20, 60)) < 0.3
        v, m = 2, 4
        B = np.zeros((20 + 2 * v, 60 + 2 * m), bool)
        B[v + 1:v + 1 + 20, m - 2:m - 2 + 60] = A        # A sits 1 row down, 2 columns left
        self.assertEqual(prefixes._best_shift(A, B, 20, v, m, 60), (v + 1, m - 2))
