# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Nathan Wilkes
"""Tests for clef signature, ambitus and spacing.

Needs the venv packages (numpy, opencv, pymupdf, PyYAML); without them every test
is skipped. Run with the venv interpreter:

    venv/bin/python3 -m unittest -v tests/test_clef.py

Shared helpers: tests/support.py.
"""
import inspect
import os
import re
import sys
import types
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

from support import (  # noqa: E402,F401
    SP,
    clef,
    cv2,
    flow_line,
    needs_deps,
    np,
    pt,
    pymupdf,
    render,
    setUpModule,
    tearDownModule,
)


@needs_deps
class TestClefsAndSpacing(unittest.TestCase):
    """Clef reading (G1/G2, C1-C5, F3-F5), rest brackets, group system gap."""

    def page_with_clef(self, kind, line):
        """A one-staff vector page with a Bravura clef on the given line."""
        font = next((d / "Bravura.otf" for d in pt.font_dirs() if (d / "Bravura.otf").is_file()), None)
        if font is None:
            self.skipTest("Bravura not installed")
        doc = pymupdf.open()
        page = doc.new_page(width=612, height=300)
        top, x0 = 120, 60
        for ln in range(5):
            page.draw_line((x0, top + ln * SP), (560, top + ln * SP), width=0.6)
        for bx in (x0, 300, 560):
            page.draw_line((bx, top), (bx, top + 4 * SP), width=0.8)
        y = top + (5 - line) * SP                 # the clef's line
        page.insert_text((x0 + 4, y), chr(pt.CLEF_GLYPHS[kind]), fontsize=4 * SP,
                         fontname="brav", fontfile=str(font))
        for nx in range(x0 + 60, 540, 40):
            page.draw_oval(pymupdf.Rect(nx, top + SP - 2.6, nx + 7.5, top + SP + 2.6), fill=(0, 0, 0))
        page.insert_text((x0 + 26, top + 2.6 * SP), "\ue08a", fontsize=4 * SP,
                         fontname="brav", fontfile=str(font))     # a common-time sign
        return doc

    def test_clef_kinds_and_lines(self):
        for kind, line in (("G", 2), ("C", 3), ("C", 4), ("C", 1), ("F", 4)):
            with self.subTest(clef=f"{kind}{line}"):
                doc = self.page_with_clef(kind, line)
                res = pt.analyse_page(doc[0], 0, 400, 0)
                self.assertEqual([st.clef for st in res.staves], [f"{kind}{line}"])

    def _barline_staff(self, kind, line, end, gap):
        """An owner image: one staff (sp 21) with a Bravura clef `gap` px right of a
        barline. end "bottom": the barline comes from above the clef window and ends at
        the bottom line (last staff of a bracket or of the system); "top": it starts at
        the top line and runs on below the window; None: no barline."""
        sp, x0, thick = 21, 60, 3
        tpl, base = clef._clef_template(kind, sp, 1.0)
        if tpl is None:
            self.skipTest("Bravura not installed")
        owner = np.full((420, 260), -1, np.int32)
        line_px = np.zeros(owner.shape, bool)
        st = pt.Staff(0, 0, [140 + sp * k for k in range(5)], x0, 250)
        for y in st.lines:
            owner[y:y + thick, x0:250] = 0
            line_px[y:y + thick, x0:250] = True
        bx = x0 + int(0.5 * sp)
        if end == "bottom":
            owner[:int(st.bottom) + thick, bx:bx + 5] = 0
        elif end == "top":
            owner[int(st.top):, bx:bx + 5] = 0
        cx, ty = bx + 5 + gap, int(st.top + (5 - line) * sp) - base
        th, tw = tpl.shape
        owner[ty:ty + th, cx:cx + tw][tpl] = 0
        return owner, line_px, st, sp, thick

    def test_barline_ending_at_the_staff_is_not_the_clef(self):
        # a barline that ends at the bottom line covers only part of the clef window
        # (3 sp above to 3 sp below the staff): it was kept, and with the F clef that
        # touches it read as G2 or C3 (scan p12.s2: Bass Trombone G2, Organ C3)
        for end in ("bottom", "top", None):
            for kind, line in (("F", 4), ("C", 3), ("G", 2)):
                with self.subTest(end=end, clef=f"{kind}{line}"):
                    owner, line_px, st, sp, thick = self._barline_staff(kind, line, end, 0)
                    self.assertEqual(clef.clef_signature(owner, line_px, st, 0, sp, thick),
                                     f"{kind}{line}")
                    b = clef.clef_blob(owner, line_px, st, 0, sp, thick)
                    bar_end = st.x0 + int(0.5 * sp) + 5           # first column right of the barline
                    first = b["x0"] + int(np.flatnonzero(b["raw"].any(axis=0))[0])
                    if end:
                        self.assertGreaterEqual(first, bar_end)     # the barline is not in the clef
                    else:                                           # no barline: the rule takes nothing
                        with mock.patch.object(clef, "CLEF_BAR_SPAN", 2.0):
                            off = clef.clef_blob(owner, line_px, st, 0, sp, thick)
                        self.assertTrue(np.array_equal(b["raw"], off["raw"]))

    def test_barline_span_leaves_a_treble_clef(self):
        # a G clef starts about 2.3 sp above the staff: its column covers at most about 0.9
        # of the window top to the bottom line, below the barline share
        self.assertGreater(pt.CLEF_BAR_SPAN, (3 + 4 - 0.7) / (3 + 4))

    def _bent_staff(self, kind, line, bend_sp, sp=21, page_sp=None):
        """An owner image: one staff whose 5 lines run bend_sp spaces low in the first 4 sp
        and rise back to the fitted rows by 12 sp (a scan that bends near the binding), with
        a Bravura clef on the local lines. Staff-line pixels only near the fitted rows, as
        ownership finds them."""
        x0, thick, w = 60, 3, 900
        tpl, base = clef._clef_template(kind, sp, 1.0)
        if tpl is None:
            self.skipTest("Bravura not installed")
        owner = np.full((420, w), -1, np.int32)
        line_px = np.zeros(owner.shape, bool)
        st = pt.Staff(0, 0, [140 + sp * k for k in range(5)], x0, w - 10)
        for x in range(x0, w - 10):
            t = (x - x0) / sp
            off = bend_sp * sp * (1.0 if t <= 4 else max(0.0, 1 - (t - 4) / 8))
            for y in st.lines:
                yy = int(round(y + off))
                owner[yy:yy + thick, x] = 0
                if abs(off) <= thick:
                    line_px[yy:yy + thick, x] = True
        cx = x0 + int(0.6 * sp)
        ty = int(round(st.top + bend_sp * sp + (5 - line) * sp)) - base
        th, tw = tpl.shape
        owner[ty:ty + th, cx:cx + tw][tpl] = 0
        return owner, line_px, st, sp, thick

    def test_clef_at_a_bent_staff_start(self):
        # R8: the lines at the start ran a space below the rows fitted along the staff, and
        # the clef was matched one line off (G2 read as G1, F4 as F3). The 5 lines are traced
        # from where the staff-line pixels are found, to the clef window.
        for kind, line in (("G", 2), ("F", 4)):
            with self.subTest(clef=f"{kind}{line}"):
                owner, line_px, st, sp, thick = self._bent_staff(kind, line, 1.0)
                loc = clef.local_lines(owner, line_px, st, 0, sp, thick)
                self.assertIsNotNone(loc)
                for a, b in zip(loc, st.lines):
                    self.assertAlmostEqual(a - b, sp, delta=0.2 * sp)
                self.assertEqual(clef.clef_signature(owner, line_px, st, 0, sp, thick), f"{kind}{line}")
                with mock.patch.object(clef, "local_lines", return_value=None):
                    self.assertNotEqual(clef.clef_signature(owner, line_px, st, 0, sp, thick),
                                        f"{kind}{line}")

    def test_straight_staff_has_no_local_rows(self):
        # a staff without a bend keeps its rows: local_lines gives None
        owner, line_px, st, sp, thick = self._bent_staff("G", 2, 0.0)
        self.assertIsNone(clef.local_lines(owner, line_px, st, 0, sp, thick))
        self.assertEqual(clef.clef_signature(owner, line_px, st, 0, sp, thick), "G2")

    def test_clef_read_at_the_staff_own_spacing(self):
        # P-685: a page of staves in three sizes; the clef of a staff 1.3 times the page's
        # space was matched at the page's space and read G2 as G1
        owner, line_px, st, sp, thick = self._bent_staff("G", 2, 0.0, sp=22)
        self.assertEqual(clef.clef_signature(owner, line_px, st, 0, 17, thick), "G2")
        self.assertGreater(abs(22 - 17), pt.CLEF_OWN_SP * 17)

    def test_rare_clef_needs_a_lead(self):
        self.assertIn("G2", pt.CLEF_COMMON)
        self.assertNotIn("G1", pt.CLEF_COMMON)
        self.assertGreater(pt.CLEF_RARE_LEAD, 0)

    def test_group_rest_line_keeps_bracket(self):
        a = flow_line([(70, 44), (110, 60)], [100, 198], key=True)
        b = flow_line([(75, 60), (120, 52)], [105, 198], key=True)
        r = pt.fill_rests([a, pt.RestRun(5, 3), b], {})[1]
        r.bracket = True
        self.assertTrue(pt.justify(r, r.img.shape[1] + 40).bracket)

    def test_rest_brackets_visible(self):
        a = flow_line([(70, 44), (110, 60)], [100, 198], key=True)
        b = flow_line([(75, 60), (120, 52)], [105, 198], key=True)
        r = pt.fill_rests([a, pt.RestRun(5, 3), b], {})[1]
        hb = r.img[r.staff_top + 20]
        xs = np.flatnonzero(r.img[r.staff_top + 12, :])     # between line 2 and 3
        # full staff height (line 1 to line 5), 0.5 sp thick
        bracket_cols = [x for x in xs if r.img[r.staff_top:r.staff_top + 41, x].all()]
        self.assertGreaterEqual(len(bracket_cols), 2 * 5)   # two brackets, 5+ px each
        del hb

    def test_cue_and_footer_text(self):
        for t in ("35(Alto I)", "(Canto I)", "Farce I)", "35"):
            self.assertTrue(pt.is_cue_text(t), t)
        for t in ("Sinfonia", "II. Teil", ""):
            self.assertFalse(pt.is_cue_text(t), t)
        for t in ("© 1986 by Bärenreiter-Verlag, Kassel", "@ 1986 by Barenreiter",
                  "254", "*) Das Pausenzeichen gilt nur"):
            self.assertTrue(pt.is_footer_text(t), t)
        for t in ("Concert.", "dar-um freu-et", ""):
            self.assertFalse(pt.is_footer_text(t), t)

    def test_rehearsal_marks_added_and_relettered(self):
        systems = [{"id": "a", "bars": 4}, {"id": "b", "bars": 4}, {"id": "c", "bars": 4}]
        nums = [[1, 2, 3, 4], [5, 6, 7, 8], [9, 10, 11, 12]]
        auto = {"b": [[2, "A"]]}                          # found at bar 7
        out = pt.apply_mark_rules(systems, auto, nums, {"marks_add": [3, 10]})
        self.assertEqual(out, {"a": [[2, "A"]], "b": [[2, "B"]], "c": [[1, "C"]]})
        out = pt.apply_mark_rules(systems, auto, nums, {"marks_add": [10], "marks_drop": [7]})
        self.assertEqual(out, {"c": [[1, "A"]]})
        rules = {}
        for e, n in zip(systems, nums):
            e["bar_nums"] = n
        systems[1]["marks"] = [[2, "A"]]
        self.assertEqual(pt.toggle_mark(rules, systems, 3), "added")
        self.assertEqual(pt.toggle_mark(rules, systems, 7), "removed")
        self.assertEqual(rules, {"marks_add": [3], "marks_drop": [7]})
        with self.assertRaises(ValueError):
            pt.toggle_mark(rules, systems, 99)

    def test_ambitus_pitch_names(self):
        self.assertEqual(pt.pitch_name(30), "E4")
        self.assertEqual(pt.pitch_num("C4"), 28)
        self.assertEqual(pt.pitch_num("g2"), 18)
        with self.assertRaises(ValueError):
            pt.pitch_num("H4")
        # accidentals: parsed, staff position unchanged
        for a, b in (("F#3", "F3"), ("Bb2", "B2"), ("eb4", "E4"),
                     ("C\u266f4", "C4"), ("B\u266d3", "B3"), ("b3", "B3")):
            self.assertEqual(pt.pitch_num(a), pt.pitch_num(b), a)
        self.assertEqual(pt.parse_pitch("F#3"), (24, 1))
        self.assertEqual(pt.parse_pitch("bb3"), (27, -1))
        self.assertEqual(pt.parse_pitch("b3"), (27, 0))
        self.assertEqual(pt.pitch_str(24, 1), "F#3")
        self.assertEqual(pt.pitch_str(27, -1), "Bb3")
        for bad in ("F##3", "Fx3", "F#", "bb"):
            with self.assertRaises(ValueError):
                pt.parse_pitch(bad)
        # bottom lines: treble E4, treble-8 E4 (no transposition), alto F3, tenor D3, bass G2
        self.assertEqual([pt.pitch_name(pt.CLEF_BOTTOM[c]) for c in ("G2", "G8", "C3", "C4", "F4")],
                         ["E4", "E4", "F3", "D3", "G2"])

    def test_template_bitmaps_are_unchanged(self):
        import hashlib
        # values recorded from the code before 0.8.76 (one new document for each template)
        want = {"G": ("5caac028a23901df1f4a26e60e1a88332a2191c8", 101),
                "C": ("5c0ab76a073e681452a59ec6f2205a7d543948c5", 47),
                "F": ("e19dc06633f98635deb36b6d0e15342ba5f3c740", 24)}
        clef._CLEF_TPL.clear()
        for kind, (sha, row) in want.items():
            tpl, ref = clef._clef_template(kind, 23.0, 1.0)
            self.assertEqual((hashlib.sha1(tpl.tobytes()).hexdigest(), ref), (sha, row), kind)

    def test_flute_gets_an_ambitus(self):
        data = {"parts": ["Flute"], "systems": [
            {"id": "p1.s1", "map": ["Flute"], "clefs": ["G2"], "steps": [[0, 8]]}]}
        self.assertEqual(pt.refresh_ambitus(data)["Flute"]["from"], "auto")

    def test_a_piece_with_ambitus_off_prints_only_on_and_by_hand(self):
        # a piece with layout ambitus off (0.61.0 to rc.2 made new ones so); without the key it prints as before
        data = {"parts": ["Canto", "Alto", "Tenor"],
                "systems": [{"id": "p1.s1", "map": ["Canto", "Alto", "Tenor"],
                             "clefs": ["G2", "C3", "C4"], "steps": [[0, 8], [2, 9], [1, 7]]}]}
        pt.refresh_ambitus(data)
        self.assertIsNotNone(pt.ambitus_for(data, "Canto"))             # no key: auto prints
        pt.apply_set(data, ["ambitus=off", "Alto:ambitus=on", "Tenor:ambitus=C3-G4"])
        self.assertEqual(data["layout"]["ambitus"], "off")
        pt.refresh_ambitus(data)
        self.assertIsNone(pt.ambitus_for(data, "Canto"))                 # auto: not printed
        self.assertIsNotNone(pt.ambitus_for(data, "Alto"))               # on: printed
        self.assertEqual(pt.ambitus_for(data, "Tenor")[0], "C4")         # by hand: printed
        self.assertEqual(data["ambitus"]["Canto"]["range"], "E4-F5")     # still read and saved
        pt.apply_set(data, ["ambitus=auto"])
        self.assertIsNotNone(pt.ambitus_for(data, "Canto"))

    def test_ambitus_from_staves_and_overrides(self):
        data = {"parts": ["Canto", "Alto", "Continuo", "Org"], "skip": ["Org"],
                "systems": [
                    {"id": "p1.s1", "map": ["Canto", "Alto", "Continuo"],
                     "clefs": ["G2", "C3", "F4"], "steps": [[0, 8], [2, 9], [-4, 6]]},
                    {"id": "p1.s2", "map": ["Canto", "Alto", "Continuo"],
                     "clefs": ["G2", "C3", "F4"], "steps": [[-2, 10], None, [-1, 3]]}]}
        amb = pt.refresh_ambitus(data)
        self.assertEqual(amb["Canto"], {"range": "C4-A5", "from": "auto"})
        self.assertEqual(amb["Alto"], {"range": "A3-A4", "from": "auto"})
        self.assertEqual(amb["Continuo"]["from"], "off")      # continuo-like name
        self.assertNotIn("Org", amb)                           # not extracted
        self.assertIsNone(pt.ambitus_for(data, "Continuo"))
        pt.apply_set(data, ["Alto:ambitus=G4-C3", "Continuo:ambitus=on"])
        self.assertEqual(data["ambitus"]["Alto"], {"range": "C3-G4", "from": "operator"})
        self.assertEqual(data["ambitus"]["Continuo"], {"range": "C2-F3", "from": "on"})
        data["systems"][0]["steps"][1] = [0, 0]                # map/steps change: by hand kept
        pt.refresh_ambitus(data)
        self.assertEqual(data["ambitus"]["Alto"]["range"], "C3-G4")
        self.assertEqual(pt.ambitus_for(data, "Alto"), ("C3", 21, 32, 0, 0))
        pt.apply_set(data, ["Alto:ambitus=auto"])
        self.assertEqual(data["ambitus"]["Alto"], {"range": "F3-F3", "from": "auto"})
        for bad in (["Alto:ambitus=C4"], ["Alto:ambitus=X1-C4"]):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                pt.apply_set(data, bad)
        doc = pymupdf.open()
        page = doc.new_page()
        pt.draw_ambitus(page, 50, 100, "F4", 14, 28)           # C2-C4: ledger lines both ways
        pt.draw_ambitus(page, 150, 100, "G8", 30, 37)
        self.assertGreater(len(page.get_drawings()), 5)

    def _eight_staff(self, touching: bool, eight: bool = True):
        """A staff (sp 13) with the ink of a G clef's curl and, below it, a
        ring (the 8). touching: a neck joins the curl and the ring (an
        engraving where the 8 touches the curl)."""
        sp, x0 = 13, 40
        owner = np.full((200, 160), -1, np.int32)
        st = pt.Staff(0, 0, [60 + sp * k for k in range(5)], x0, 150)
        bot = int(st.bottom)
        owner[bot + int(0.6 * sp):bot + int(1.5 * sp), x0 + 18:x0 + 36] = 0   # the curl's ball
        if eight:
            cx, top = x0 + 27, bot + int(1.8 * sp)
            cv2.circle(owner, (cx, top + 6), 5, 0, 2)                         # the 8: ring with a hole
        if touching:
            owner[bot + int(1.4 * sp):bot + int(1.85 * sp), x0 + 26:x0 + 29] = 0
        return owner, st, sp

    def test_eight_below_separate(self):
        owner, st, sp = self._eight_staff(touching=False)
        self.assertTrue(clef._octave_eight_below(owner, st, 0, sp))

    def test_eight_below_touching_the_curl(self):
        # the 8 joined to the curl: one blob in the first window, wider than a digit
        owner, st, sp = self._eight_staff(touching=True)
        self.assertTrue(clef._octave_eight_below(owner, st, 0, sp))

    def _late_eight_staff(self, cx_sp: float, depth_sp: float = 3.6):
        """A staff (sp 21) whose 8 is centred cx_sp after the staff start and reaches depth_sp
        below the bottom line: a clef that starts about 1 sp after the staff start (scan p12)."""
        sp, x0 = 21, 40
        owner = np.full((420, 260), -1, np.int32)
        st = pt.Staff(0, 0, [60 + sp * k for k in range(5)], x0, 250)
        bot = int(st.bottom)
        cx, h = x0 + int(cx_sp * sp), int(1.4 * sp)
        top = bot + int(depth_sp * sp) - h
        cv2.ellipse(owner, (cx, top + h // 4), (7, h // 4), 0, 0, 360, 0, 3)          # the 8: two rings
        cv2.ellipse(owner, (cx, top + 3 * h // 4), (8, h // 4), 0, 0, 360, 0, 3)
        return owner, st, sp

    def test_eight_below_a_clef_that_starts_late(self):
        # centred 2.8 sp after the staff start and reaching 4 sp below: past the fixed range and
        # depth; found under the clef as found (clef at 0.9-3.4 sp)
        owner, st, sp = self._late_eight_staff(2.8, 4.0)
        self.assertFalse(clef._octave_eight_below(owner, st, 0, sp))
        clef_x = (st.x0 + int(0.9 * sp), st.x0 + int(3.4 * sp))
        self.assertTrue(clef._octave_eight_below(owner, st, 0, sp, clef_x))

    def _eight_on_next_clef(self, with_eight: bool = True):
        """P-662: the 8 under a G clef touches the top of the clef of the staff below, and the ink of the pair
        belongs to the staff below (benchmark scan p12): one blob, 3 sp high, owned by index 1."""
        sp, x0 = 21, 40
        owner = np.full((520, 260), -1, np.int32)
        st = pt.Staff(0, 0, [60 + sp * k for k in range(5)], x0, 250)
        bot = int(st.bottom)
        cx, h = x0 + int(2.3 * sp), int(1.4 * sp)
        top = bot + int(2.1 * sp)
        if with_eight:
            cv2.ellipse(owner, (cx, top + h // 4), (7, h // 4), 0, 0, 360, 1, 3)       # the 8: two rings
            cv2.ellipse(owner, (cx, top + 3 * h // 4), (8, h // 4), 0, 0, 360, 1, 3)
        owner[top + h:top + h + int(1.1 * sp), cx - 5:cx + 6] = 1                      # the curl of the next clef
        return owner, st, sp

    def test_eight_below_joined_to_the_clef_of_the_next_staff(self):
        owner, st, sp = self._eight_on_next_clef()
        self.assertTrue(clef._octave_eight_below(owner, st, 0, sp))

    def test_no_eight_when_only_the_next_clef_stands_there(self):
        owner, st, sp = self._eight_on_next_clef(with_eight=False)
        self.assertFalse(clef._octave_eight_below(owner, st, 0, sp))

    def test_eight_below_not_right_of_the_clef(self):
        # a ring with a hole right of the clef (a lyric letter) is no 8
        owner, st, sp = self._late_eight_staff(4.2, 3.0)
        clef_x = (st.x0 + int(0.9 * sp), st.x0 + int(3.4 * sp))
        self.assertFalse(clef._octave_eight_below(owner, st, 0, sp, clef_x))

    def test_eight_below_not_a_letter_under_the_clef(self):
        # a label under the clef: its o (0.9 sp high, about as wide) is no 8 ("[o Cembalo]")
        sp, x0 = 21, 40
        owner = np.full((420, 260), -1, np.int32)
        st = pt.Staff(0, 0, [60 + sp * k for k in range(5)], x0, 250)
        cv2.ellipse(owner, (x0 + int(2.0 * sp), int(st.bottom + 2.5 * sp)), (8, 10), 0, 0, 360, 0, 3)
        clef_x = (st.x0 + int(0.9 * sp), st.x0 + int(3.4 * sp))
        self.assertFalse(clef._octave_eight_below(owner, st, 0, sp, clef_x))

    def test_eight_below_large_digit(self):
        # score X: a large 8 (1.8 x 1.2 sp) under the clef was over the size limit (1.7 x 1.2);
        # a piece of that size must be 1.35 times as high as wide (a letter is not)
        sp, x0 = 22, 40
        for (rx, ry), want in (((12, 18), True), ((15, 15), False)):
            with self.subTest(size=(rx, ry)):
                owner = np.full((440, 260), -1, np.int32)
                st = pt.Staff(0, 0, [60 + sp * k for k in range(5)], x0, 250)
                cv2.ellipse(owner, (x0 + int(1.8 * sp), int(st.bottom + 2.6 * sp)), (rx, ry), 0, 0, 360, 0, 3)
                self.assertEqual(clef._octave_eight_below(owner, st, 0, sp), want)

    def test_eight_below_plain_treble(self):
        # a plain treble clef (curl only): no 8
        owner, st, sp = self._eight_staff(touching=False, eight=False)
        self.assertFalse(clef._octave_eight_below(owner, st, 0, sp))

    def test_treble8_ambitus_names_the_staff_pitch(self):
        # the same steps give the same names: no clef transposes
        def sysm(c):
            return {"id": "p1.s1", "map": ["A"], "clefs": [c], "steps": [[4, 9]]}
        _, n2 = pt.part_clef_steps({"parts": ["A"], "systems": [sysm("G2")]}, "A")
        _, n8 = pt.part_clef_steps({"parts": ["A"], "systems": [sysm("G8")]}, "A")
        self.assertEqual([pt.pitch_name(x) for x in n2], ["B4", "G5"])
        self.assertEqual([pt.pitch_name(x) for x in n8], ["B4", "G5"])

    def test_ambitus_clef_smoothing(self):
        def sysm(i, clef, steps):
            return {"id": f"p{i}.s1", "map": ["T"], "clefs": [clef], "steps": [steps]}
        # one misread system (C3 among F4) and a missed tenor 8
        data = {"parts": ["T"], "systems": [sysm(1, "F4", [0, 4]), sysm(2, "C3", [0, 8]),
                                            sysm(3, "F4", [1, 5])]}
        self.assertEqual(pt.refresh_ambitus(data)["T"]["range"], "G2-A3")
        data = {"parts": ["T"], "systems": [sysm(1, "G8", [0, 4]), sysm(2, "G2", [0, 8]),
                                            sysm(3, "G8", [1, 5])]}
        self.assertEqual(pt.refresh_ambitus(data)["T"]["range"], "E4-F5")
        # G2 staves are not changed to G8 when part of the part reads G8
        data = {"parts": ["T"], "systems": [sysm(1, "G8", [0, 4]), sysm(2, "G8", [0, 8]),
                                            sysm(3, "G2", [1, 5]), sysm(4, "G2", [1, 5])]}
        self.assertEqual([it[0] for it in pt.part_clef_seq(data, "T")], ["G8", "G8", "G2", "G2"])
        # a real change lasts: C3 then G2 twice
        data = {"parts": ["T"], "systems": [sysm(1, "C3", [0, 2]), sysm(2, "G2", [0, 2]),
                                            sysm(3, "G2", [0, 2])]}
        self.assertEqual(pt.refresh_ambitus(data)["T"]["range"], "F3-G4")

    def test_the_clefs_of_a_part_on_two_staves_are_smoothed_staff_by_staff(self):
        read = [["G2", "F4"], ["G2", "F4"], ["F4", "F4"], ["G2", "F4"]]          # system 3: one misread
        data = {"systems": [{"id": f"p1.s{i}", "map": ["Solo", "Piano", "Piano"], "clefs": ["G2", *c],
                             "steps": [None] * 3} for i, c in enumerate(read, 1)]}
        self.assertEqual([it[0] for it in pt.part_clef_seq(data, "Piano")], ["G2", "F4"] * 4)
        self.assertEqual([it[2:] for it in pt.part_clef_seq(data, "Piano")][:3], [["p1.s1", 1], ["p1.s1", 2], ["p1.s2", 1]])

    def _four_heads_staff(self):
        sp, thick = 20.0, 2
        owner = np.full((600, 1400), pt.OWN_NONE, np.int32)
        line_px = np.zeros((600, 1400), bool)
        top = 250.0
        ls = [top + k * sp for k in range(5)]
        for y in ls:
            owner[int(y) - 1:int(y) + 1, 100:1300] = 0
            line_px[int(y) - 1:int(y) + 1, 100:1300] = True
        heads = np.zeros((600, 1400), np.uint8)
        for x, y in [(400, top + 1.5 * sp), (600, top + 2.5 * sp),
                     (800, top + 0.5 * sp), (1000, top + 3.5 * sp)]:
            cv2.ellipse(heads, (int(x), int(y)), (13, 9), -20, 0, 360, 1, -1)
        owner[(heads > 0) & ~line_px] = 0
        return owner, line_px, pt.Staff(0, 0, ls, 100, 1300), sp, thick

    def _first_bar_system(self, head_before):
        owner, line_px, st, sp, thick = self._four_heads_staff()
        for x in (300, 302):                                  # the start repeat after the time signature
            owner[int(st.top) - 1:int(st.bottom) + 2, x:x + 2] = 0
        if head_before:
            heads = np.zeros(owner.shape, np.uint8)
            cv2.ellipse(heads, (200, int(st.top + 2.5 * sp)), (13, 9), -20, 0, 360, 1, -1)
            owner[(heads > 0) & ~line_px] = 0
        res = types.SimpleNamespace(barlines={0: [301, 700, 1100]}, weak={0: [301]}, num_boxes={},
                                    repeats={0: [(0, "start"), (1, "end")]})
        return res, st, owner, line_px, sp, thick

    def test_start_repeat_after_the_time_signature_is_no_barline(self):
        res, st, owner, line_px, sp, thick = self._first_bar_system(False)
        pt.drop_empty_first_bar(res, 0, [st], owner, line_px, sp, thick)
        self.assertEqual(res.barlines[0], [700, 1100])
        self.assertEqual(res.weak[0], [])
        self.assertEqual(res.repeats[0], [(-1, "start"), (0, "end")])

    def test_start_repeat_after_a_note_stays_a_barline(self):
        res, st, owner, line_px, sp, thick = self._first_bar_system(True)
        pt.drop_empty_first_bar(res, 0, [st], owner, line_px, sp, thick)
        self.assertEqual(res.barlines[0], [301, 700, 1100])
        self.assertEqual(res.repeats[0], [(0, "start"), (1, "end")])

    def test_note_steps_unchanged_on_a_clean_staff(self):
        owner, line_px, st, sp, thick = self._four_heads_staff()
        self.assertEqual(pt.note_steps(owner, line_px, st, 0, sp, thick), (1, 7, 4, 1001, 801))

    def test_note_steps_with_ink_in_the_window_corner(self):
        # P-167: one ink pixel at the top-left corner of the search window (6 sp above the
        # staff, 3.5 sp after its start) gave None: the flood fill had no background seed
        owner, line_px, st, sp, thick = self._four_heads_staff()
        want = pt.note_steps(owner, line_px, st, 0, sp, thick)
        want_nl = pt.note_steps(owner, line_px, st, 0, sp, thick, ledgers=False)
        owner[int(st.top - 6 * sp), int(st.x0 + 3.5 * sp)] = 0
        self.assertEqual(pt.note_steps(owner, line_px, st, 0, sp, thick), want)
        self.assertEqual(pt.note_steps(owner, line_px, st, 0, sp, thick, ledgers=False), want_nl)

    def _ledger_staff(self, heads, ledger_px=4, joined=(), extra=(), blank=None):
        """A staff (sp 20) with filled heads of 25 x 19 px at (x, step), a short
        ledger line at every ledger step of each head (ledger_px past the head, as
        LilyPond draws it), and the boxes of `extra` as ink. `joined`: the x of
        heads that sit on their ledger line with no gap."""
        sp, thick, top = 20, 4, 260
        img = np.zeros((600, 900), bool)
        for k in range(5):
            img[top + k * sp - 2:top + k * sp + 2, 20:880] = True
        line_px = img.copy()
        for cx, step, ledgers in heads:
            cy = int(top + 4 * sp - step * sp / 2)
            tall = 11 if cx in joined else 9  # a joined head: its blob with the line is 1.25 sp high
            cv2.ellipse(img.view(np.uint8), (cx, cy), (12, tall), 0, 0, 360, 1, -1)
            need = range(10, step + 1, 2) if step > 8 else range(-2, step - 1, -2)
            for ls in need if ledgers else ():
                y = top + 4 * sp - ls * sp // 2
                img[y - 2:y + 2, cx - 12 - ledger_px:cx + 13 + ledger_px] = True
        for x0, y0, x1, y1 in extra:
            img[y0:y1, x0:x1] = True
        owner = np.where(img, 0, pt.OWN_NONE).astype(np.int32)
        st = pt.Staff(0, 0, [top + k * sp for k in range(5)], 20, 880)
        out: list = []
        pt.note_steps(owner, line_px, st, 0, float(sp), thick, out, blank=blank)
        return sorted((int(round(x)), s) for x, _, s in out)

    def _assert_heads(self, got, want):
        self.assertEqual([s for _, s in got], [s for _, s in want], got)
        for (x, _), (wx, _) in zip(got, want):
            self.assertLess(abs(x - wx), 6, got)

    def test_note_steps_short_ledger_lines(self):
        # LilyPond: the ledger line reaches only 0.2 sp past the head on each side
        got = self._ledger_staff([(200, 10, True), (400, 12, True), (600, -2, True), (700, -4, True)])
        self._assert_heads(got, [(200, 10), (400, 12), (600, -2), (700, -4)])

    def test_note_steps_short_ledger_with_a_stem_beside_the_blob(self):
        # a stem 3 px past the blob stays outside the ledger test (a real note of a scan)
        got = self._ledger_staff([(200, 10, True)], ledger_px=10, extra=[(184, 160, 187, 250)])
        self._assert_heads(got, [(200, 10)])

    def test_note_steps_no_head_without_its_ledger_line(self):
        # a lyric or figure at the height of a ledger note, and a ledger line alone
        self.assertEqual(self._ledger_staff([(200, 10, False), (400, -4, False)]), [])
        self.assertEqual(self._ledger_staff([], extra=[(280, 248, 330, 252)]), [])

    def test_note_steps_high_heads(self):
        # C7 above a treble staff (step 19) with its ledger lines; ink there without them is no note
        got = self._ledger_staff([(200, 17, True), (400, 19, True), (600, 19, False)], ledger_px=8)
        self._assert_heads(got, [(200, 17), (400, 19)])

    def test_note_steps_ledger_line_cut_by_a_barline_blank(self):
        # Op. 18/4-1 bar 194: the blank round the next barline took the right end of the ledger line
        got = self._ledger_staff([(200, 10, True)], ledger_px=10, blank=[(213, 0, 245, 599)])
        self._assert_heads(got, [(200, 10)])

    def test_note_steps_high_joined_head_cut_by_the_window(self):
        # Op. 18/4-1 bar 194, a C7: the search window cuts the top of the head, and the rest of it is as
        # full as a rest block
        lines = [(284, y - 3, 320, y + 3) for y in (240, 220, 200, 180, 160)]
        self._assert_heads(self._ledger_staff([], extra=lines + [(290, 134, 314, 160)]), [(302, 19)])

    def test_note_steps_head_joined_to_its_ledger_line(self):
        # a head in the space beyond a ledger line, joined to it into one blob:
        # too high for its width until it is cut at the line
        for step in (11, -3):
            got = self._ledger_staff([(300, step, True)], ledger_px=8, joined=(300,))
            self._assert_heads(got, [(300, step)])

    def test_note_steps_synthetic(self):
        sp, thick, idx = 20, 2, 0
        img = np.zeros((400, 700), bool)
        top = 150
        for k in range(5):
            img[top + k * sp - 1:top + k * sp + 1, 20:680] = True
        line_px = img.copy()
        def head(cx, step):                     # filled notehead at a staff step
            cy = int(top + 4 * sp - step * sp / 2)
            cv2.ellipse(img.view(np.uint8), (cx, cy), (13, 9), -20, 0, 360, 1, -1)
        head(200, 3)
        head(300, 8)
        head(400, -4)                           # C below a bass-like staff: 2 ledgers
        for ls in (-2, -4):
            y = int(top + 4 * sp - ls * sp / 2)
            img[y - 1:y + 1, 400 - 24:400 + 24] = True
        head(500, -4)                           # no ledger lines: lyric-like, ignored
        img[top + 4 * sp + 50:top + 4 * sp + 70, 560:600] = True   # text block below
        owner = np.where(img, idx, pt.OWN_NONE).astype(np.int32)
        st = pt.Staff(0, 0, [top + k * sp for k in range(5)], 20, 680)
        lo, hi, n, *_ = pt.note_steps(owner, line_px, st, idx, float(sp), thick)
        self.assertEqual((lo, hi), (-4, 8))
        self.assertEqual(n, 3)

    def test_ambitus_report_doubts(self):
        def sysm(i, steps):
            return {"id": f"p{i}.s1", "map": ["T"], "clefs": ["G2"], "steps": [steps],
                    "bar_nums": [10 * i, 10 * i + 1]}
        # highs 8, 8, 9 and one 13 (2 ledger lines, 4 beyond the next): doubtful
        data = {"parts": ["T"], "systems": [sysm(1, [2, 8, 0, 0, 0, 1]), sysm(2, [3, 8, 0, 0, 0, 0]),
                                            sysm(3, [2, 9, 0, 0, 1, 1]),
                                            sysm(4, [3, 13, 0, 0, 0, 1])]}
        rp = pt.ambitus_report(data, "T")
        self.assertEqual(rp["high"], [41])
        self.assertEqual(rp["low"], [10, 31])
        self.assertEqual(len(rp["doubts"]), 1)
        self.assertTrue(rp["doubts"][0].startswith("high D6 (bar 41 (page 4, system 1))"))

    def test_ambitus_suggestion(self):
        def sysm(i, steps):
            return {"id": f"p{i}.s1", "map": ["T"], "clefs": ["G2"], "steps": [steps],
                    "bar_nums": [10 * i, 10 * i + 1]}
        data = {"parts": ["T"], "systems": [sysm(1, [2, 8, 0, 0, 0, 1]), sysm(2, [3, 8, 0, 0, 0, 0]),
                                            sysm(3, [2, 9, 0, 0, 1, 1]),
                                            sysm(4, [3, 13, 0, 0, 0, 1])]}
        rp = pt.ambitus_report(data, "T")
        self.assertEqual(rp["suggest"], "G4-G5")          # D6 left out, next highest G5
        self.assertIn("high D6 left out", rp["why"])

    def test_ambitus_noteheads_stacked_cue_size(self):
        doc = pymupdf.open()
        page = doc.new_page(width=200, height=100)
        sp = 4.0
        pt.draw_ambitus(page, 10, 60, "G2", pt.pitch_num("C4"), pt.pitch_num("G5"), sp=sp)
        pt.draw_ambitus(page, 100, 60, "G2", pt.pitch_num("C4"), pt.pitch_num("D4"), sp=sp)
        heads = []
        for b in page.get_text("rawdict")["blocks"]:
            for ln in b.get("lines", []):
                for sp_ in ln["spans"]:
                    for ch in sp_["chars"]:
                        if ch["c"] in ("\ue0a4", "\ue0a2"):
                            heads.append((ch["c"], round(ch["origin"][0], 1), sp_["size"]))
        self.assertEqual(len(heads), 4)
        self.assertTrue(all(h[0] == "\ue0a4" for h in heads))      # black head, not whole
        self.assertTrue(all(abs(h[2] - 0.8 * 4 * sp) < 0.01 for h in heads))   # 80 %
        self.assertEqual(heads[0][1], heads[1][1])                 # a sixth+: one column
        self.assertGreater(heads[3][1], heads[2][1])               # a second: upper head moves

    def _glyphs(self, page, chars):
        out = []
        for b in page.get_text("rawdict")["blocks"]:
            for ln in b.get("lines", []):
                for sp_ in ln["spans"]:
                    for ch in sp_["chars"]:
                        if ch["c"] in chars:
                            out.append((ch["c"], ch["origin"][0], ch["origin"][1], sp_["size"]))
        return out

    def test_ambitus_accidentals_drawn(self):
        doc = pymupdf.open()
        page = doc.new_page(width=300, height=100)
        sp = 4.0
        pt.draw_ambitus(page, 10, 60, "G2", 24, 30, 1, 0, sp=sp)        # one sharp
        pt.draw_ambitus(page, 100, 60, "G2", 24, 40, 1, -1, sp=sp)      # 16 apart: one column
        pt.draw_ambitus(page, 200, 60, "G2", 28, 30, -1, 1, sp=sp)      # close: two columns
        g = self._glyphs(page, ("\ue262", "\ue260"))
        self.assertEqual([c for c, *_ in g], ["\ue262", "\ue260", "\ue262", "\ue262", "\ue260"])
        self.assertTrue(all(abs(h[3] - 0.8 * 4 * sp) < 0.01 for h in g))      # 80 %
        heads = self._glyphs(page, ("\ue0a4",))
        # one sharp: left of its head
        self.assertLess(g[0][1], heads[0][1])
        # far apart: both accidentals in one column
        self.assertAlmostEqual(g[1][1] + pt.text_len(g[1][0], "music", g[1][3]),
                               g[2][1] + pt.text_len(g[2][0], "music", g[2][3]), places=1)
        # close: lower accidental (flat) is left of the upper one (sharp)
        self.assertLess(g[4][1], g[3][1])
        # all accidentals inside the ambitus width
        self.assertLess(max(h[1] for h in heads) + 2 * sp, 200 + pt.ambitus_width(sp))
        self.assertGreater(min(h[1] for h in g[3:]), 200 + 3.0 * sp)           # clear of the clef

    def test_ambitus_accidentals_stored_and_returned(self):
        data = {"parts": ["T"], "systems": [{"id": "p1.s1", "map": ["T"], "clefs": ["C4"],
                                             "steps": [[0, 4]], "bar_nums": [1, 2]}],
                "ambitus": {"T": {"range": "E4-F#3", "from": "operator"}}}
        self.assertEqual(pt.ambitus_for(data, "T"), ("C4", 24, 30, 1, 0))
        data["ambitus"]["T"]["range"] = "Bb2-Bb3"
        self.assertEqual(pt.ambitus_for(data, "T")[1:], (20, 27, -1, -1))

    def test_first_line_ambitus_mark(self):
        a = flow_line([(70, 44), (110, 60)], [100, 198], key=True)
        b = flow_line([(75, 60), (120, 52), (160, 44), (200, 60), (240, 52), (280, 44)],
                      [100, 198, 300, 398], width=400, key=True)
        out = pt.finish_lines([a, b], "Alto", False, amb=("C3", 21, 37))
        self.assertTrue(out[0].ambitus_marks)
        self.assertIsNone(out[0].name_label)

    def test_wide_run(self):
        ink = np.zeros((200, 60), bool)
        ink[50:70, 10:40] = True                  # a head, 20 rows
        ink[70:140, 38:40] = True                 # its stem: narrow
        self.assertLess(pt._wide_run(ink, 10, 50, 30, 20, 20.0, 2), 1.7 * 20)
        ink[:] = False
        ink[40:60, 10:40] = True                  # a digit cut by a staff line
        ink[66:85, 10:40] = True
        self.assertGreaterEqual(pt._wide_run(ink, 10, 66, 30, 19, 20.0, 2), 1.7 * 20)

    def _stem_staff(self, flag: bool, sharp: bool = False, step: int = 5):
        """A staff (sp 20) with one head on `step` (5) and a stem down from it.
        flag: the curl of an eighth's flag at the stem's foot (narrower
        than a head). sharp: a sharp sign (two thin bars, two slanted
        bars) just left of the head."""
        sp, thick, idx, top = 20, 2, 0, 150
        img = np.zeros((400, 700), bool)
        for k in range(5):
            img[top + k * sp - 1:top + k * sp + 1, 20:680] = True
        line_px = img.copy()
        cx, cy = 300, int(top + 4 * sp - step * sp / 2)
        cv2.ellipse(img.view(np.uint8), (cx, cy), (13, 9), -20, 0, 360, 1, -1)
        img[cy:cy + 3 * sp, cx - 12:cx - 8] = True                 # stem down (left side)
        if flag:
            # a flag curl closes a loop with the stem: the print's hole is filled
            # and the foot of the stem becomes a solid mass 17 px = 0.85 sp wide
            fx0, fx1, fy0, fy1 = cx - 12, cx + 5, cy, cy + 3 * sp
            img[fy0:fy1, fx0:fx0 + 3] = True               # the stem
            img[fy0:fy1, fx1 - 4:fx1] = True               # the curl's outer edge
            img[fy1 - 10:fy1, fx0:fx1] = True              # the curl's foot
        if sharp:
            img[cy - 18:cy + 18, cx - 40:cx - 37] = True
            img[cy - 18:cy + 18, cx - 31:cx - 28] = True
            img[cy - 8:cy - 4, cx - 42:cx - 26] = True
            img[cy + 4:cy + 8, cx - 42:cx - 26] = True
        owner = np.where(img, idx, pt.OWN_NONE).astype(np.int32)
        st = pt.Staff(0, 0, [top + k * sp for k in range(5)], 20, 680)
        return pt.note_steps(owner, line_px, st, idx, float(sp), thick, barxs=[])

    def test_note_steps_flag_is_not_a_head(self):
        # the flag curl of a stem-down eighth is not a second, lower head
        r = self._stem_staff(flag=True)
        self.assertEqual(r[:2], (5, 5))

    def test_note_steps_head_cut_by_a_staff_line_keeps_its_flag_out(self):
        # a head on a line is cut by the removed line into two short runs (8 rows,
        # under 0.45 sp each): the head still counts, the flag curl does not
        r = self._stem_staff(flag=True, step=6)
        self.assertEqual(r[:3], (6, 6, 1))

    def test_note_steps_ledger_heads_when_sp_differs_from_staff_spacing(self):
        # sp (line thickness + gap) is 3-5 % off the real line spacing: the ledger
        # lines must be placed from the staff's own lines (cb-003 Alto: C6 missed)
        spacing, thick, idx, top = 20, 2, 0, 150
        img = np.zeros((400, 700), bool)
        for k in range(5):
            img[top + k * spacing - 1:top + k * spacing + 1, 20:680] = True
        line_px = img.copy()
        bot = top + 4 * spacing
        for step in (10, 12):                       # two ledger lines above the staff
            y = bot - step * spacing // 2
            img[y - 1:y + 1, 270:330] = True
        cy = bot - 12 * spacing // 2
        cv2.ellipse(img.view(np.uint8), (300, cy), (13, 9), -20, 0, 360, 1, -1)
        img[cy:cy + 3 * spacing, 288:292] = True    # stem down
        owner = np.where(img, idx, pt.OWN_NONE).astype(np.int32)
        st = pt.Staff(0, 0, [top + k * spacing for k in range(5)], 20, 680)
        r = pt.note_steps(owner, line_px, st, idx, 21.0, thick, barxs=[])
        self.assertEqual(r[:3], (12, 12, 1))

    def test_note_steps_plain_stem_head(self):
        r = self._stem_staff(flag=False)
        self.assertEqual(r[:3], (5, 5, 1))

    def test_note_steps_sharp_beside_head(self):
        r = self._stem_staff(flag=False, sharp=True)
        self.assertEqual(r[:3], (5, 5, 1))

    def test_note_steps_stacked_heads_still_both_count(self):
        sp, thick, idx, top = 20, 2, 0, 150
        img = np.zeros((400, 700), bool)
        for k in range(5):
            img[top + k * sp - 1:top + k * sp + 1, 20:680] = True
        line_px = img.copy()
        for step in (3, 5):
            cv2.ellipse(img.view(np.uint8), (300, int(top + 4 * sp - step * sp / 2)),
                        (13, 9), -20, 0, 360, 1, -1)
        img[int(top + 4 * sp - 5 * sp / 2):int(top + 4 * sp - 3 * sp / 2), 288:292] = True
        owner = np.where(img, idx, pt.OWN_NONE).astype(np.int32)
        st = pt.Staff(0, 0, [top + k * sp for k in range(5)], 20, 680)
        r = pt.note_steps(owner, line_px, st, idx, float(sp), thick, barxs=[])
        self.assertEqual(r[:2], (3, 5))

    def _rest_bar_staff(self, bar1: str, bar2: str = "block"):
        """A staff (sp 20) with three barlines and two bars. Each bar holds `block`
        (a rest block that fills the space under the 4th line, 1.25 x 0.9 sp, as score
        D p27), `dot` (the block and the dot of a dotted rest), `head` (one filled
        stemless notehead in that space), `block-left` (the block near the start of
        the bar, not centred), `block+note` (the block and a stemmed head
        on the 2nd line) or nothing. Barlines and the staff end are blanked as
        ownership blanks them. Returns note_steps of the staff."""
        sp, thick, idx, top = 20, 2, 0, 150
        img = np.zeros((400, 900), bool)
        for k in range(5):
            img[top + k * sp - 1:top + k * sp + 1, 20:880] = True
        line_px = img.copy()
        bars = [200, 520, 860]
        for b in bars:
            img[top:top + 4 * sp, b - 1:b + 2] = True
        y4, y3 = top + sp, top + 2 * sp        # the 4th and the 3rd line (from the bottom)
        for (xa, xb), kind in zip(((200, 520), (520, 860)), (bar1, bar2)):
            cx = (xa + xb) // 2 if kind != "block-left" else xa + 60
            if kind in ("block", "dot", "block+note", "block-left"):
                img[y4 - 1:y3 + 1, cx - 12:cx + 13] = True
            if kind == "dot":
                cv2.circle(img.view(np.uint8), (cx + 24, y4 + sp // 2), 3, 1, -1)
            if kind == "head":
                cv2.ellipse(img.view(np.uint8), (cx, y4 + sp // 2), (13, 9), -20, 0, 360, 1, -1)
            if kind == "block+note":
                hx, hy = cx + 80, top + 3 * sp
                cv2.ellipse(img.view(np.uint8), (hx, hy), (13, 9), -20, 0, 360, 1, -1)
                img[hy - 3 * sp:hy, hx + 10:hx + 13] = True
        owner = np.where(img, idx, pt.OWN_NONE).astype(np.int32)
        st = pt.Staff(0, 0, [top + k * sp for k in range(5)], 20, 880)
        blank = [(int(b - 1.2 * sp), int(top - 6 * sp), int(b + 1.2 * sp), int(top + 10 * sp)) for b in bars]
        return pt.note_steps(owner, line_px, st, idx, float(sp), thick, blank=blank, barxs=bars[:2])

    def test_note_steps_rest_bars_give_no_head(self):
        # P-088: a bar that holds only a rest block (score D p27-28, staves of rests) gave a
        # head at step 5; the part got a false lowest or highest note
        self.assertIsNone(self._rest_bar_staff("block", "block"))
        self.assertIsNone(self._rest_bar_staff("dot", "block"))

    def test_note_steps_rest_bar_test_keeps_real_heads(self):
        # a stemless filled head alone in its bar is an ellipse, not a block: it counts
        self.assertEqual(self._rest_bar_staff("head", "")[:3], (5, 5, 1))
        # a block that is not centred in its bar is not judged a bar rest (it stays as before)
        self.assertEqual(self._rest_bar_staff("block-left", "")[:3], (5, 5, 1))
        # a block in a bar with music is not judged: the heads of that bar stay as before
        self.assertEqual(self._rest_bar_staff("block+note", "block")[:3], (2, 5, 2))

    def _stroke_staff(self, sharp: bool, two_stems: bool = False, strokes=(359, 371), width=3):
        """A staff (sp 20) with a stemmed head on the 2nd line; before it a sharp (two strokes
        through two thick bars), or with two_stems one head that has a stem up and a stem down."""
        sp, thick, idx, top = 20, 2, 0, 150
        img = np.zeros((400, 700), np.uint8)
        for k in range(5):
            img[top + k * sp - 1:top + k * sp + 1, 20:680] = 1
        line_px = img.astype(bool)
        y = top + 3 * sp                       # the 2nd line (step 2)
        cv2.ellipse(img, (400, y), (13, 9), -20, 0, 360, 1, -1)
        img[y - 3 * sp:y, 410:413] = 1
        if two_stems:
            img[y:y + 3 * sp, 388:391] = 1
        if sharp:
            for x in strokes:
                img[y - 28:y + 29, x:x + width] = 1
            for yy in (y - 11, y + 11):
                cv2.line(img, (353, yy + 3), (380, yy - 3), 1, 7)
        img = img.astype(bool)
        owner = np.where(img, idx, pt.OWN_NONE).astype(np.int32)
        st = pt.Staff(0, 0, [top + k * sp for k in range(5)], 20, 680)
        heads: list = []
        pt.note_steps(owner, line_px, st, idx, float(sp), thick, heads_out=heads)
        return [(int(round(x)), s) for x, _, s in heads]

    def test_note_steps_a_sharp_is_no_head(self):
        # 0.63.8 (S-13): the sharp of a G sharp was read as the lowest note
        got = self._stroke_staff(sharp=True)
        self.assertEqual(len(got), 1, got)
        self.assertEqual(got[0][1], 2)

    def test_note_steps_a_heavy_sharp_is_no_head(self):
        # score D p27: thick strokes 0.18 sp apart
        got = self._stroke_staff(sharp=True, strokes=(362, 370), width=4)
        self.assertEqual([s for _, s in got], [2], got)

    def test_note_steps_a_chord_of_whole_notes_stays(self):
        sp, thick, idx, top = 20, 2, 0, 150
        img = np.zeros((400, 700), np.uint8)
        for k in range(5):
            img[top + k * sp - 1:top + k * sp + 1, 20:680] = 1
        line_px = img.astype(bool)
        for y in (top + 3 * sp, top + 2 * sp, top + sp):      # three heads, a third apart
            cv2.ellipse(img, (400, y), (14, 11), 0, 0, 360, 1, -1)
            cv2.ellipse(img, (400, y), (5, 7), 30, 0, 360, 0, -1)
        img = img.astype(bool)
        owner = np.where(img, idx, pt.OWN_NONE).astype(np.int32)
        st = pt.Staff(0, 0, [top + k * sp for k in range(5)], 20, 680)
        self.assertEqual(pt.note_steps(owner, line_px, st, idx, float(sp), thick)[:3], (2, 5, 2))

    def test_note_steps_a_head_with_two_stems_stays(self):
        self.assertEqual([s for _, s in self._stroke_staff(sharp=False, two_stems=True)], [2])

    def test_note_steps_ignores_letters_and_time_signature(self):
        sp, thick, idx = 20, 2, 0
        img = np.zeros((400, 700), bool)
        top = 150
        for k in range(5):
            img[top + k * sp - 1:top + k * sp + 1, 20:680] = True
        line_px = img.copy()
        # time signature 3/2 right after the clef: two blocks at one x
        img[top + 2:top + 2 * sp - 2, 100:122] = True
        img[top + 2 * sp + 2:top + 4 * sp - 2, 100:122] = True
        # a letter-like blob just above the staff (taller than wide)
        img[top - 22:top - 4, 300:314] = True
        # one real head on the middle line
        cv2.ellipse(img.view(np.uint8), (400, top + 2 * sp), (13, 9), -20, 0, 360, 1, -1)
        owner = np.where(img, idx, pt.OWN_NONE).astype(np.int32)
        st = pt.Staff(0, 0, [top + k * sp for k in range(5)], 20, 680)
        r = pt.note_steps(owner, line_px, st, idx, float(sp), thick, barxs=[])
        self.assertEqual(r[:3], (4, 4, 1))

    def test_group_systems_further_apart_than_staves(self):
        img = np.zeros((300, 400), bool)
        for t in (40, 120, 200):                 # three staves, 40 px apart
            for k in range(5):
                img[t + 10 * k, :] = True
        g = pt.Strip(img, 0, 40, 240, 10.0, np.zeros_like(img))
        g.staff_labels = [("A", 40, 80), ("B", 120, 160), ("C", 200, 240)]
        opts = {**pt.LAYOUT_DEFAULTS, "gap": 6.0}
        p = pt.pitches([g, g], opts)[0]
        between = p - (240 - 40)                 # bottom line to the next top line
        self.assertGreaterEqual(between, 1.5 * 40)  # inner gap 40 px

    def test_a_part_on_two_staves_does_not_widen_the_gap_of_a_group(self):
        img = np.zeros((300, 400), bool)
        voice_piano = pt.Strip(img, 0, 40, 240, 10.0, np.zeros_like(img), n_staves=3)     # 3 staves, 2 names
        voice_piano.staff_labels = [("Voice", 40, 80), ("Piano", 120, 160)]
        three = pt.Strip(img, 0, 40, 240, 10.0, np.zeros_like(img))
        three.staff_labels = [("A", 40, 80), ("B", 120, 160), ("C", 200, 240)]
        opts = {**pt.LAYOUT_DEFAULTS, "gap": 6.0}
        self.assertEqual(pt.pitches([voice_piano] * 2, opts), pt.pitches([three] * 2, opts))

        def ys(g):
            return [y for _, y in render.page_lines([g, g], pt.pitches([g, g], opts), 1.0, 0, 2, free=500.0)]
        self.assertEqual(ys(voice_piano), ys(three))

    def test_group_last_page_spreads_systems(self):
        img = np.zeros((300, 400), bool)
        for t in (40, 120, 200):
            for k in range(5):
                img[t + 10 * k, :] = True
        g = pt.Strip(img, 0, 40, 240, 10.0, np.zeros_like(img))
        g.staff_labels = [("A", 40, 80), ("B", 120, 160), ("C", 200, 240)]
        opts = {**pt.LAYOUT_DEFAULTS, "gap": 6.0}
        def dy():
            pages, _ = pt.plan_pages([g, g], 400, opts, False)
            self.assertEqual(len(pages), 1)
            (_, y0), (_, y1) = pages[0]
            return y1 - y0
        spread = dy()
        old = render.SYSTEM_GAP_LAST             # plan_pages reads it in `render` (rule R1)
        try:
            render.SYSTEM_GAP_LAST = pt.SYSTEM_GAP_FACTOR   # no widening
            self.assertEqual(render.SYSTEM_GAP_LAST, pt.SYSTEM_GAP_FACTOR)   # the fake is in force
            plain = dy()
        finally:
            render.SYSTEM_GAP_LAST = old
        self.assertEqual(render.SYSTEM_GAP_LAST, old)
        p = pt.pitches([g, g], opts)[0]          # px
        extra_max = (render.SYSTEM_GAP_LAST - pt.SYSTEM_GAP_FACTOR) * 40
        self.assertGreater(spread, plain)        # room on the page is used
        self.assertLessEqual(spread / plain, (p + extra_max) / p + 1e-6)


@needs_deps
class TestClefModuleState(unittest.TestCase):
    """Step M2: the clef caches live in `clef`; the script shares the objects (rule R1)."""

    def test_caches_are_changed_in_place_and_shared_with_the_script(self):
        # Never rebound, so the shim import by name stays valid (DESIGN §12.3).
        self.assertIs(pt.CLEF_LAST, clef.CLEF_LAST)
        self.assertIs(pt._CLEF_TPL, clef._CLEF_TPL)
        self.assertIsInstance(clef.CLEF_LAST, dict)
        self.assertIsInstance(clef._CLEF_TPL, dict)
        src = inspect.getsource(clef)
        for name in ("CLEF_LAST", "_CLEF_TPL"):          # no rebinding anywhere in the module
            self.assertIsNone(re.search(rf"(?m)^\s+global {name}\b|^\s*{name}\s*=(?!=)", src.split(
                "\n\n\n", 1)[1].replace(f"{name}: dict = {{}}", "")), name)

    def test_templates_share_one_document(self):
        import pymupdf
        clef._CLEF_TPL.clear()
        clef._TPL_DOC.clear()
        calls = []
        real = pymupdf.open

        def counting(*a, **k):
            calls.append(1)
            return real(*a, **k)

        try:
            pymupdf.open = counting
            for kind in "GCF":
                for sp in (7.0, 8.0, 9.0):
                    self.assertIsNotNone(clef._clef_template(kind, sp, 1.0))
        finally:
            pymupdf.open = real
            clef._CLEF_TPL.clear()
        self.assertEqual(len(calls), 1)
        self.assertEqual(sorted(clef._TPL_DOC), ["doc", "font", "font_file"])
        self.assertEqual(clef._TPL_DOC["doc"].page_count, 0)

    def test_templates_share_one_font_object(self):
        import pymupdf
        clef._CLEF_TPL.clear()
        clef._TPL_DOC.clear()
        calls = []
        real = pymupdf.Font

        def counting(*a, **k):
            calls.append(1)
            return real(*a, **k)

        try:
            pymupdf.Font = counting
            for kind in "GCF":
                for sp in (7.0, 8.0, 9.0):
                    self.assertIsNotNone(clef._clef_template(kind, sp, 1.0))
        finally:
            pymupdf.Font = real
            clef._CLEF_TPL.clear()
        self.assertEqual(len(calls), 1)

    def test_template_pixels_equal_the_insert_text_render(self):
        """B5: the TextWriter render gives the grey values of insert_text(fontfile=) (the render before 1.1.3)."""
        import numpy as np
        import pymupdf
        _, file, _ = clef._font("music")
        if not file:
            self.skipTest("no music font")
        doc = pymupdf.open()
        for kind in "GCF":
            for sp in (8.0, 10.3, 14.7, 21.2, 33.0, 47.5, 60.0):
                clef._CLEF_TPL.clear()
                fs = 4.0 * sp
                page = doc.new_page(width=fs * 2, height=fs * 3)
                base = fs * 1.6
                page.insert_text((fs * 0.2, base), chr(clef.CLEF_GLYPHS[kind]), fontsize=fs,
                                 fontname="pt-music", fontfile=file)
                pix = page.get_pixmap(dpi=72, colorspace=pymupdf.csGRAY)
                doc.delete_page(page.number)
                m = np.frombuffer(pix.samples, np.uint8).reshape(pix.h, pix.w) < 128
                rows, cols = np.flatnonzero(m.any(axis=1)), np.flatnonzero(m.any(axis=0))
                want = m[rows[0]:rows[-1] + 1, cols[0]:cols[-1] + 1]
                got, ref = clef._clef_template(kind, sp, 1.0)
                self.assertTrue(np.array_equal(got, want), (kind, sp))
                self.assertEqual(ref, int(round(base)) - rows[0])
        clef._CLEF_TPL.clear()

    def test_refresh_ambitus_has_no_cli_code(self):
        # It stays pure: the menu part (confirm_ambitus) is for cli_parts (step M7).
        src = inspect.getsource(clef.refresh_ambitus)
        self.assertIsNone(re.search(r"\b(ask|yes|_die|_ok|_warn|cmd_set|load_item|input)\(", src))
        self.assertFalse(hasattr(clef, "confirm_ambitus"))



def amb_score(**kw):
    """AMB-PICK: part A (G2) on three systems, staff space 10 px. systems[].ext holds the three
    lowest and highest places [step, x, bar index] of each staff; steps holds the extremes."""
    def sy(i, ext, clef="G2", bars=(1, 2, 3)):
        lo, hi = ext
        return {"id": f"p1.s{i}", "staves": 1, "map": ["A"], "clefs": [clef], "bar_nums": list(bars),
                "steps": [[lo[0][0], hi[0][0], lo[0][1], hi[0][1], lo[0][2], hi[0][2]]],
                "ext": [[lo, hi]], "geom": {"page": 1, "h": 1000, "staves": [[0, 100, 140]]}}
    systems = [
        sy(1, ([[-6, 100, 0], [-2, 300, 1], [0, 50, 0]], [[12, 400, 1], [8, 500, 2], [7, 90, 0]])),
        sy(2, ([[-1, 100, 0], [0, 200, 0], [1, 300, 1]], [[9, 150, 0], [8, 250, 1], [6, 350, 1]]), bars=(4, 5, 6)),
        sy(3, ([[0, 100, 0], [1, 200, 1], [2, 300, 2]], [[8, 150, 0], [7, 250, 1], [6, 350, 2]]), bars=(7, 8, 9)),
    ]
    d = {"id": "2026-12-0001", "parts": ["A"], "systems": systems, "ambitus": {"A": {"from": "auto"}}}
    d.update(kw)
    return d


@needs_deps
class TestAmbitusPick(unittest.TestCase):
    """AMB-PICK (0.63.0): candidates of each side, strikes by place, checked sides, ledger health."""

    def test_staff_ext_keeps_three_distinct_steps_a_side_at_their_first_place(self):
        heads = [(50, 0, 3), (60, 0, -1), (70, 0, 9), (80, 0, -1), (90, 0, 0), (95, 0, 1), (99, 0, 8), (120, 0, 10)]
        lo, hi = clef.staff_ext(heads, [65, 100])
        self.assertEqual(lo, [[-1, 60, 0], [0, 90, 1], [1, 95, 1]])   # -1 twice: the first place
        self.assertEqual(hi, [[10, 120, 2], [9, 70, 1], [8, 99, 1]])
        self.assertEqual(clef.AMB_CANDS, 3)
        self.assertIsNone(clef.staff_ext([]))

    def test_the_ledger_health_thresholds(self):
        h = lambda acc, loose: clef.ledger_health({"ledger": [acc, loose]})
        self.assertEqual(h(9, 100), "fail")                 # 9 % of 100
        self.assertEqual(h(10, 100), "ok")                  # 10 %: not under the share
        self.assertEqual(h(2, 30), "fail")                  # 30 loose heads: judged
        self.assertEqual(h(0, 29), "few")                   # 29: too few to judge
        self.assertIsNone(clef.ledger_health({}))           # analysed before 0.63.0
        self.assertEqual((clef.LEDGER_FAIL_SHARE, clef.LEDGER_MIN_LOOSE, clef.LEDGER_FIRST), (0.10, 30, (-2, 10)))

    def test_ledger_counts_take_the_first_ledger_step_only(self):
        self.assertEqual(clef.ledger_counts([(0, 0, -2), (0, 0, 10), (0, 0, 3)],
                                            [(0, 0, -2), (0, 0, -2), (0, 0, 10), (0, 0, -4), (0, 0, 12)]), (2, 3))

    def test_unread_hides_the_range_from_the_notes_until_it_is_accepted(self):
        d = amb_score(ledger=[0, 40])
        self.assertTrue(clef.ledger_unread(d))
        self.assertFalse(clef.ambitus_shown(d, {"from": "auto"}))
        self.assertFalse(clef.ambitus_shown(d, {"from": "on"}))
        self.assertTrue(clef.ambitus_shown(d, {"from": "operator", "range": "C4-C5"}))   # by hand: printed
        d["ambitus_ledger_ok"] = True
        self.assertFalse(clef.ledger_unread(d))
        self.assertTrue(clef.ambitus_shown(d, {"from": "auto"}))
        self.assertFalse(clef.ledger_unread(amb_score(ledger=[0, 29])))           # few: not judged

    def test_the_candidates_of_a_side_merge_the_staves_extreme_first(self):
        c = clef.ambitus_candidates(amb_score(), "A", "low")
        self.assertEqual([x["step"] for x in c], [-6, -2, -1, 0, 0, 0, 1, 1, 2])
        self.assertEqual((c[0]["sid"], c[0]["x"], c[0]["bar"], c[0]["pitch"]), ("p1.s1", 100, 1, clef.pitch_name(30 - 6)))
        self.assertEqual([x["sid"] for x in c if x["step"] == 0], ["p1.s1", "p1.s2", "p1.s3"])   # score order
        self.assertEqual((c[1]["page"], c[1]["system"], c[1]["bar"]), (1, 1, 2))
        self.assertFalse(any(x["struck"] for x in c))
        hi = clef.ambitus_candidates(amb_score(), "A", "high")
        self.assertEqual(hi[0]["step"], 12)

    def test_enter_strikes_a_note_that_nothing_supports_and_no_other(self):
        # S18: Enter at a doubtful side printed A5 for E5 (a beam read as a head). Rule: seen once,
        # 3 or more steps beyond the next candidate, the next candidate seen at 2 places or more.
        d = amb_score()
        clef.refresh_ambitus(d)
        self.assertEqual(clef.enter_strike(d, "A", "high"), 0)          # next (9) is seen once
        self.assertEqual(clef.enter_range(d, "A", "high"), d["ambitus"]["A"]["range"])
        d["systems"][2]["ext"][0][1][0] = [9, 150, 0]                   # 9 at two places now
        d["systems"][2]["steps"][0][1] = 9
        clef.refresh_ambitus(d)
        self.assertEqual(clef.enter_strike(d, "A", "high"), 1)
        before = d["ambitus"]["A"]["range"]
        after = clef.enter_range(d, "A", "high")
        self.assertNotEqual(after, before)
        self.assertTrue(after.endswith(clef.pitch_name(clef.CLEF_BOTTOM["G2"] + 9)))
        self.assertEqual(d["ambitus"]["A"].get("struck"), None)         # enter_range works on a copy
        d["systems"][0]["ext"][0][1].insert(1, [11, 450, 1])            # a neighbour 1 step below
        self.assertEqual(clef.enter_strike(d, "A", "high"), 0)
        self.assertEqual(clef.enter_strike(d, "A", "low"), 0)           # -6 once, next -2 once

    def test_enter_never_strikes_a_ledger_doubt_alone_or_a_struck_note(self):
        d = amb_score()
        d["systems"][2]["ext"][0][1][0] = [9, 150, 0]
        clef.refresh_ambitus(d)
        clef.strike(d, "A", "high", 1)
        self.assertEqual(clef.enter_strike(d, "A", "high"), 0)          # the struck one: the best is 9 now
        self.assertEqual(clef.enter_strike(d, "A", "nowhere"), 0)

    def test_a_clef_change_gives_the_pitch_of_its_own_clef(self):
        d = amb_score()
        d["systems"][1]["clefs"] = ["C3"]
        d["systems"][2]["clefs"] = ["C3"]              # two systems agree: a real change, not smoothed
        c = clef.ambitus_candidates(d, "A", "low")
        self.assertEqual(c[0]["sid"], "p1.s2")          # C3 step -1 is below G2 step -6
        self.assertEqual(c[0]["d"], clef.CLEF_BOTTOM["C3"] - 1)

    def test_a_strike_moves_the_end_to_the_next_candidate(self):
        d = amb_score()
        clef.refresh_ambitus(d)
        self.assertEqual(d["ambitus"]["A"]["range"].split("-")[0], clef.pitch_name(30 - 6))
        self.assertEqual(clef.strike(d, "A", "low", 1), "")
        self.assertEqual(d["ambitus"]["A"]["struck"], [["p1.s1", 0, -6, 100]])
        clef.refresh_ambitus(d)
        self.assertEqual(d["ambitus"]["A"]["range"].split("-")[0], clef.pitch_name(30 - 2))
        self.assertTrue(clef.ambitus_candidates(d, "A", "low")[0]["struck"])
        self.assertEqual(clef.strike(d, "A", "low", 1), "candidate 1 is struck out already")
        self.assertEqual(clef.strike(d, "A", "low", 1, on=False), "")
        self.assertNotIn("struck", d["ambitus"]["A"])
        self.assertEqual(clef.strike(d, "A", "low", 99), "no candidate 99 (1-9)")

    def test_a_strike_matches_by_place_not_by_number(self):
        for place, struck in ((["p1.s1", 0, -6, 108], True),     # x moved 0.8 staff space: the same place
                              (["p1.s1", 0, -6, 111], False),    # 1.1 staff space: another place
                              (["p1.s1", 0, -5, 100], False),    # another step
                              (["p9.s1", 0, -6, 100], False)):   # a new system id: the strike is lost
            with self.subTest(place=place):
                d = amb_score(ambitus={"A": {"from": "auto", "struck": [place]}})
                self.assertEqual(clef.ambitus_candidates(d, "A", "low")[0]["struck"], struck)

    def test_a_checked_side_holds_while_its_best_candidate_stays(self):
        d = amb_score()
        self.assertFalse(clef.side_checked(d, "A", "low"))
        clef.check_side(d, "A", "low")
        self.assertEqual(d["ambitus"]["A"]["checked"], [["low", "p1.s1", 0, -6, 100]])
        self.assertTrue(clef.side_checked(d, "A", "low"))
        self.assertFalse(clef.side_checked(d, "A", "high"))
        clef.strike(d, "A", "low", 1)                 # the best place changes: ask again
        self.assertFalse(clef.side_checked(d, "A", "low"))
        clef.refresh_ambitus(d)
        self.assertNotIn("checked", d["ambitus"]["A"])  # the old check is pruned

    def test_the_report_names_the_doubtful_sides_and_skips_struck_places(self):
        d = amb_score()
        rep = clef.ambitus_report(d, "A")
        self.assertIn("low", rep["sides"])            # -6 seen once, 4 steps beyond -2
        clef.strike(d, "A", "low", 1)
        self.assertNotIn("low", clef.ambitus_report(d, "A")["sides"])
        ext = clef.part_extremes(d, "A")
        self.assertIn(("p1.s1", 0, "low", 300, 30 - 2, -2, 1), ext)

    def test_an_item_analysed_before_ext_has_one_candidate_a_staff(self):
        d = amb_score()
        for e in d["systems"]:
            del e["ext"]
        c = clef.ambitus_candidates(d, "A", "low")
        self.assertEqual([(x["sid"], x["step"]) for x in c], [("p1.s1", -6), ("p1.s2", -1), ("p1.s3", 0)])
        self.assertEqual(c[0]["bar"], 1)
