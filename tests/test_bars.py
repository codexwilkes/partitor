# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Nathan Wilkes
"""Tests for bar numbers, barline edits, bar rules and the proof.

Needs the venv packages (numpy, opencv, pymupdf, PyYAML); without them every test
is skipped. Run with the venv interpreter:

    venv/bin/python3 -m unittest -v tests/test_bars.py

Shared helpers: tests/support.py.
"""
import argparse
import builtins
import contextlib
import io
import os
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

from support import (  # noqa: E402,F401
    SRC,
    make_score_pdf,
    needs_deps,
    np,
    pt,
    pymupdf,
    setUpModule,
    tearDownModule,
)
from partitor import bars, cli_bars, cli_main, console  # noqa: E402


@needs_deps
class TestBarNumbers(unittest.TestCase):
    def rec(self, rid, nbars, anchors=(), restart=False):
        return {"id": rid, "nbars": nbars, "anchors": list(anchors), "restart": restart}

    def test_plain_count(self):
        bars, changed, used = pt.assign_bars([self.rec("a", 4), self.rec("b", 3), self.rec("c", 3)])
        self.assertEqual(bars, [1, 5, 8])
        self.assertEqual((changed, used), ([], 0))

    def test_printed_number_corrects_missed_barline(self):
        # count says system c starts at 8, the printed 10 (2nd bar) says 9
        recs = [self.rec("a", 4), self.rec("b", 3), self.rec("c", 3, [(1, 10, False)])]
        bars, changed, _ = pt.assign_bars(recs)
        self.assertEqual(bars, [1, 5, 9])
        self.assertEqual(changed, ["c"])

    def test_pickup_bar_is_zero(self):
        recs = [self.rec("a", 4), self.rec("b", 4, [(0, 4, True)])]
        self.assertEqual(pt.assign_bars(recs)[0], [0, 4])

    def test_missed_barline_does_not_move_earlier_systems(self):
        recs = [self.rec("a", 4), self.rec("b", 3), self.rec("c", 3, [(0, 10, True)])]
        self.assertEqual(pt.assign_bars(recs)[0], [1, 5, 10])

    def dropped(self, *recs):
        recs = list(recs)
        n = bars.drop_fingerings(recs)
        return n, [[a[:2] for a in r["anchors"]] for r in recs], pt.assign_bars(recs)[0]

    def test_a_fingering_five_is_no_bar_number(self):
        # over bar 2 of the first system: 1.8.4 started the count at bar 4
        self.assertEqual(self.dropped(self.rec("a", 4, [(1, 5, False)]), self.rec("b", 4)), (1, [[], []], [1, 5]))
        # over bar 8 (the third of system b), and in a system far behind
        self.assertEqual(self.dropped(self.rec("a", 5), self.rec("b", 4, [(2, 5, False)])), (1, [[], []], [1, 6]))
        self.assertEqual(self.dropped(self.rec("a", 5, [(0, 18, True), (3, 5, False)]), self.rec("b", 4)),
                         (1, [[(0, 18)], []], [1, 6]))

    def test_a_printed_five_stays_a_bar_number(self):
        self.assertEqual(self.dropped(self.rec("a", 6, [(4, 5, False)]))[0], 0)                    # bar 5
        self.assertEqual(self.dropped(self.rec("a", 6, [(5, 5, False)])), (0, [[(5, 5)]], [0]))    # an upbeat is bar 0
        self.assertEqual(self.dropped(self.rec("a", 2), self.rec("b", 3, [(2, 5, False)])),        # one bar off the count
                         (0, [[], [(2, 5)]], [1, 3]))
        self.assertEqual(self.dropped(self.rec("a", 4), self.rec("b", 3, [(0, 5, True)]))[0], 0)   # at the staff start

    def test_a_five_that_another_number_agrees_with_stays(self):
        # two barlines missed before the 5: the 10 five bars behind it says so too
        recs = [self.rec("a", 4, [(2, 5, False)]), self.rec("b", 4, [(3, 10, False)])]
        self.assertEqual(self.dropped(*recs), (0, [[(2, 5)], [(3, 10)]], [3, 7]))
        # the 10 of the next movement does not count
        recs = [self.rec("a", 4, [(1, 5, False)]), {**self.rec("b", 9, [(3, 12, False)]), "restart": True}]
        self.assertEqual(self.dropped(*recs)[0], 1)

    def test_the_ink_of_a_fingering_five_stays_in_the_parts(self):
        def res():
            return argparse.Namespace(anchors={0: [(304, 5, False), (454, 10, False)], 1: [(60, 5, True)]},
                                      num_boxes={0: [(300, 178, 308, 192), (450, 178, 458, 192)]})
        r = res()
        bars.uncounted_boxes(r, 0, {"anchors": [[3, 10]]})
        self.assertEqual(r.num_boxes, {0: [(450, 178, 458, 192)]})
        r = res()
        bars.uncounted_boxes(r, 0, {"anchors": [[1, 5], [3, 10]]})          # a bar number: replaced by the part's own
        bars.uncounted_boxes(r, 1, {})
        self.assertEqual(r.num_boxes, res().num_boxes)

    def test_movement_restarts_at_one(self):
        recs = [self.rec("a", 4), self.rec("b", 4), self.rec("c", 3, restart=True)]
        self.assertEqual(pt.assign_bars(recs)[0], [1, 5, 1])

    def movement_by_mark(self, anchors, **end):
        # MFO overture: a double barline, a tempo mark, then numbers that count from 1. The
        # number on the new movement's first system is a catalogue number, read by mistake
        return [{**self.rec("a", 7), **end}, self.rec("b", 8, anchors=[(0, 8)]),
                {**self.rec("c", 4, anchors=[(3, 620)]), "tempo": [{"bar": 0, "text": "Allegro"}]},
                self.rec("d", 5, anchors=anchors), self.rec("e", 5)]

    def test_numbers_start_again_after_a_double_barline_and_a_mark(self):
        for kind in ("doubles", "finals"):
            recs = self.movement_by_mark([(0, 5)])
            recs[1][kind] = [7]
            recs[3]["anchors"] = [(0, 5, 0.9)]                 # as the analysis gives them
            self.assertEqual(pt.assign_bars(recs)[0], [1, 8, 1, 5, 10])

    def test_numbers_go_on_without_all_three_signs(self):
        for anchors, end, mark in (([(0, 5)], None, True), ([(0, 5)], [7], False),
                                   ([], [7], True), ([(0, 20)], [7], True)):
            recs = self.movement_by_mark(anchors)
            recs[1]["doubles"] = end or []
            if not mark:
                del recs[2]["tempo"]
            self.assertEqual(pt.assign_bars(recs)[0][2], 16, (anchors, end, mark))

    def test_far_misread_needs_confirmation(self):
        # "45" where the count says 9: ignored without a second agreeing number
        recs = [self.rec("a", 4), self.rec("b", 4), self.rec("c", 4, [(0, 45, True)]),
                self.rec("d", 4)]
        self.assertEqual(pt.assign_bars(recs)[0], [1, 5, 9, 13])
        recs[3]["anchors"] = [(0, 49, True)]
        self.assertEqual(pt.assign_bars(recs)[0][2:], [45, 49])

    def test_detect_barlines_rules(self):
        sp, th = 20.0, 2
        h, w = 400, 1200
        owner = np.full((h, w), pt.OWN_NONE, np.int32)
        conn = np.zeros((h, w), bool)
        sts = [pt.Staff(0, 0, [100 + 20 * k for k in range(5)], 100, 1100),
               pt.Staff(0, 1, [250 + 20 * k for k in range(5)], 100, 1100)]
        for i, st in enumerate(sts):
            for ly in st.lines:
                owner[int(ly), 100:1101] = i
            for x in (130, 136):                       # C clef bars (clef zone)
                owner[int(st.top):int(st.bottom) + 1, x:x + 3] = i
            for x in (500, 800):                       # real barlines
                owner[int(st.top) - 1:int(st.bottom) + 2, x:x + 2] = i
            owner[int(st.top):int(st.bottom), 650:652] = i     # a stem ...
            owner[int(st.top) + 25:int(st.top) + 33, 652:662] = i  # ... with its notehead
        ink = owner != pt.OWN_NONE
        xs = pt.detect_barlines(owner, conn, ink, sts, [0, 1], sp, th)
        self.assertEqual(len(xs), 2, xs)
        self.assertTrue(abs(xs[0] - 501) <= 2 and abs(xs[1] - 801) <= 2, xs)


    def _per_staff_system(self, n):
        """n staves, a barline on each at 500 and 800 (nothing between the staves)."""
        owner = np.full((150 + 150 * n, 1200), pt.OWN_NONE, np.int32)
        sts = [pt.Staff(0, i, [100 + 150 * i + 20 * k for k in range(5)], 100, 1100) for i in range(n)]
        for i, st in enumerate(sts):
            for ly in st.lines:
                owner[int(ly), 100:1101] = i
            for x in (500, 800):
                owner[int(st.top) - 1:int(st.bottom) + 2, x:x + 2] = i
        return owner, sts

    def test_barlines_without_a_stroke_through_the_gap_are_reported_as_weak(self):
        # three staves: the barline at 500 stands on two of them only (a stem or a digit looks so),
        # the one at 800 runs through the gap
        sp, th = 20.0, 2
        owner, sts = self._per_staff_system(3)
        owner[int(sts[2].top) - 1:int(sts[2].bottom) + 2, 500:502] = pt.OWN_NONE
        for ly in sts[2].lines:
            owner[int(ly), 500:502] = 2
        conn = np.zeros(owner.shape, bool)
        conn[int(sts[0].bottom) + 3:int(sts[1].top) - 3, 800:802] = True
        ink = owner != pt.OWN_NONE
        weak: list[int] = []
        xs = pt.detect_barlines(owner, conn, ink | conn, sts, [0, 1, 2], sp, th, None, weak)
        self.assertEqual(len(xs), 2, xs)
        self.assertEqual(len(weak), 1, weak)
        self.assertTrue(abs(weak[0] - 501) <= 2, weak)

    def test_barlines_drawn_on_every_staff_at_one_x_are_confirmed(self):
        # an engraving with no connector (Padouana 22): every barline stands on each staff alone,
        # at one x on all of them. Before: all were weak (an orange "?" on each real barline)
        sp, th = 20.0, 2
        owner, sts = self._per_staff_system(4)
        conn = np.zeros(owner.shape, bool)
        weak: list[int] = []
        xs = pt.detect_barlines(owner, conn, owner != pt.OWN_NONE, sts, [0, 1, 2, 3], sp, th, None, weak)
        self.assertEqual(len(xs), 2, xs)
        self.assertEqual(weak, [])

    def test_a_line_where_a_staff_starts_is_not_confirmed_by_it(self):
        # the start line of a staff that begins at 500 stands on every staff, and is no bar
        sp, th = 20.0, 2
        owner, sts = self._per_staff_system(2)
        sts[1].x0 = 500
        conn = np.zeros(owner.shape, bool)
        weak: list[int] = []
        pt.detect_barlines(owner, conn, owner != pt.OWN_NONE, sts, [0, 1], sp, th, None, weak)
        self.assertTrue(any(abs(w - 501) <= 2 for w in weak), weak)
        self.assertFalse(any(abs(w - 801) <= 2 for w in weak), weak)

    def test_clef_tails_in_two_gaps_are_no_barline(self):
        # score B p4.s1: G clefs stacked at one x reach into the gaps
        # (ink in the top and bottom fifth of both gaps): not a barline
        sp, th = 20.0, 2
        owner = np.full((600, 1200), pt.OWN_NONE, np.int32)
        conn = np.zeros(owner.shape, bool)
        tops = (100, 250, 400)
        sts = [pt.Staff(0, k, [t + 20 * j for j in range(5)], 100, 1100)
               for k, t in enumerate(tops)]
        for i, st in enumerate(sts):
            for ly in st.lines:
                owner[int(ly), 100:1101] = i
            owner[int(st.top) - 1:int(st.bottom) + 2, 800:802] = i       # a real barline
        ink = owner != pt.OWN_NONE
        for k in (0, 1):
            g0, g1 = int(sts[k].bottom) + 3, int(sts[k + 1].top) - 3
            n = (g1 - g0) // 4
            for x in range(173, 176):                                 # 3.65 sp from the start
                ink[g0:g0 + n, x] = True
                ink[g1 - n:g1, x] = True
        xs = pt.detect_barlines(owner, conn, ink, sts, [0, 1, 2], sp, th)
        self.assertEqual(len(xs), 1, xs)
        self.assertTrue(abs(xs[0] - 801) <= 2, xs)
        # the same columns far from the start (8 sp): a dotted barline
        ink2 = owner != pt.OWN_NONE
        for k in (0, 1):
            g0, g1 = int(sts[k].bottom) + 3, int(sts[k + 1].top) - 3
            n = (g1 - g0) // 4
            for x in range(260, 263):
                ink2[g0:g0 + n, x] = True
                ink2[g1 - n:g1, x] = True
        xs2 = pt.detect_barlines(owner, conn, ink2, sts, [0, 1, 2], sp, th)
        self.assertEqual(len(xs2), 2, xs2)
        self.assertTrue(abs(xs2[0] - 261) <= 3, xs2)


@needs_deps
class TestBarEdits(unittest.TestCase):
    """The operator mends a misread barline (bar_rules.bar_edits)."""

    def systems(self):
        # score B p4: 3 bars counted in p4.s1, 2 printed; p5.s1 prints 25
        return [{"id": "p3.s1", "bars": 19, "widths": [30.0] * 19, "restart": True,
                 "anchors": [[0, 1]]},
                {"id": "p4.s1", "bars": 3, "widths": [3.65, 55.26, 60.52]},
                {"id": "p4.s2", "bars": 3, "widths": [52.5, 32.4, 34.6]},
                {"id": "p5.s1", "bars": 3, "widths": [45.4, 34.2, 39.0], "anchors": [[0, 25]]}]

    def test_parse_and_format(self):
        ed = pt.parse_bar_edit("p4.s1:j1/3")
        self.assertEqual((ed["sid"], ed["op"], ed["n"], ed["pct"], ed["raw"]),
                         ("p4.s1", "j", 1, None, 3))
        ed = pt.parse_bar_edit("p5.s1:a2@40/3")
        self.assertEqual((ed["op"], ed["n"], ed["pct"]), ("a", 2, 40))
        self.assertEqual(pt.format_bar_edit("p5.s1", "a", 2, 3, 40), "p5.s1:a2@40/3")
        self.assertEqual(pt.format_bar_edit("p4.s1", "j", 1, 3), "p4.s1:j1/3")
        for bad in ("p4.s1:j1", "p4.s1:j1@50/3", "p4.s1:a1/3", "x", "p4.s1:z1/3"):
            self.assertIsNone(pt.parse_bar_edit(bad), bad)

    def test_join_and_split_shift_widths_anchors_repeats(self):
        e = {**self.systems()[1], "repeats": [[0, "start"], [1, "end"]], "anchors": [[2, 22]]}
        j, notes = pt.edit_bars(e, [pt.parse_bar_edit("p4.s1:j1/3")])
        self.assertEqual((j["bars"], j["widths"]), (2, [58.91, 60.52]))
        self.assertEqual(j["anchors"], [[1, 22]])                 # bar 3 is bar 2 now
        # the joined barline's mark goes; a repeat start right after the clef
        # stays, in front of bar 1 (index -1)
        self.assertEqual(j["repeats"], [[-1, "start"], [0, "end"]])
        self.assertEqual(notes, [])
        a, _ = pt.edit_bars(e, [pt.parse_bar_edit("p4.s1:a2@25/3")])
        self.assertEqual((a["bars"], a["widths"]), (4, [3.65, 13.81, 41.45, 60.52]))
        self.assertEqual(a["anchors"], [[3, 22]])
        self.assertEqual(a["repeats"], [[0, "start"], [2, "end"]])
        self.assertEqual(e["bars"], 3)                            # the stored entry is not changed
        # in order: join, then add in the joined bar
        both, _ = pt.edit_bars(e, [pt.parse_bar_edit("p4.s1:j1/3"),
                                   pt.parse_bar_edit("p4.s1:a1@50/3")])
        self.assertEqual(both["bars"], 3)

    def test_edit_for_other_bar_count_is_skipped(self):
        e = self.systems()[1]
        out, notes = pt.edit_bars(e, [pt.parse_bar_edit("p4.s1:j1/4")])    # made for 4 bars
        self.assertEqual(out["bars"], 3)
        self.assertEqual(len(notes), 1)
        self.assertIn("has 3 bar(s) now", notes[0])
        out, notes = pt.edit_bars(e, [pt.parse_bar_edit("p4.s1:j3/3")])    # no bar after bar 3
        self.assertEqual((out["bars"], len(notes)), (3, 1))
        out, notes = pt.edit_bars(e, [pt.parse_bar_edit("p4.s1:a1@2/3")])  # 2 % is out of range
        self.assertEqual((out["bars"], len(notes)), (3, 1))

    def test_edit_barlines_on_the_page(self):
        bl, rp, mn, notes = pt.edit_barlines([pt.parse_bar_edit("p4.s1:j1/3")],
                                             [503, 1774, 3166], 419, [(0, "start")], [503])
        self.assertEqual((bl, rp, mn, notes), ([1774, 3166], [[-1, "start"]], [], []))
        bl, rp, mn, _ = pt.edit_barlines([pt.parse_bar_edit("p4.s1:a2@50/3")],
                                         [503, 1774, 3166], 419, [(1, "end")], [])
        self.assertEqual(bl, [503, 1138, 1774, 3166])             # half way through bar 2
        self.assertEqual(rp, [[2, "end"]])
        bl, *_ , notes = pt.edit_barlines([pt.parse_bar_edit("p4.s1:a1@50/3")],
                                          [503, 1774, 3166], 419)
        self.assertEqual(bl[0], 461)                              # bar 1 starts at the staff start
        _, _, _, notes = pt.edit_barlines([pt.parse_bar_edit("p4.s1:j1/3")], [503, 1774], 419)
        self.assertIn("has 2 bar(s) now", notes[0] if notes else "")

    def test_renumber_follows_the_edit(self):
        lay = {"systems": self.systems(), "bar_rules": {"pickup": [], "split": [], "fix": {}}}
        pt.renumber(lay)
        self.assertEqual([e["bar"] for e in lay["systems"]], [1, 20, 23, 25])   # p5.s1 follows its printed 25
        lay["bar_rules"]["bar_edits"] = ["p4.s1:j1/3"]
        pt.renumber(lay)
        self.assertEqual([e["bar"] for e in lay["systems"]], [1, 20, 22, 25])
        self.assertEqual(lay["systems"][1]["bar_nums"], [20, 21])
        self.assertEqual(lay["systems"][1]["bars"], 3)                       # as detected
        lay["bar_rules"]["marks_add"] = [22]
        pt.renumber(lay)
        self.assertEqual(lay["systems"][2]["marks"], [[0, "A"]])             # first bar of p4.s2

    def test_dropped_systems_count_no_bars(self):
        """A system with '-' for every staff holds no bars; the next one starts the count (0.8.63)."""
        def sysrec(i, m, bars, **kw):
            return {"id": f"p1.s{i}", "staves": 2, "map": m, "bars": bars,
                    "widths": [20.0] * bars, **kw}
        lay = {"systems": [sysrec(1, ["-", "-"], 5), sysrec(2, ["-", "-"], 7),
                           sysrec(3, ["A", "B"], 4), sysrec(4, ["A", "B"], 3)],
               "bar_rules": {"pickup": [], "split": [], "fix": {}}}
        pt.renumber(lay)
        self.assertEqual([e["bar"] for e in lay["systems"]][2:], [1, 5])
        self.assertEqual(lay["systems"][2]["bar_nums"], [1, 2, 3, 4])
        self.assertEqual(lay["systems"][0]["bar_nums"], [])
        lay["systems"][0]["map"] = ["A", "B"]                        # not dropped: the count runs on
        pt.renumber(lay)
        self.assertEqual(lay["systems"][2]["bar"], 6)
        self.assertTrue(pt.system_dropped({"map": ["-", "-"]}))
        self.assertFalse(pt.system_dropped({"map": ["-", "A"]}))
        self.assertFalse(pt.system_dropped({"map": []}))

    def test_movement_start_of_a_dropped_system_passes_on(self):
        def sysrec(i, m, bars, **kw):
            return {"id": f"p1.s{i}", "staves": 1, "map": m, "bars": bars,
                    "widths": [20.0] * bars, **kw}
        lay = {"systems": [sysrec(1, ["A"], 4), sysrec(2, ["-"], 5, restart=True),
                           sysrec(3, ["A"], 3), sysrec(4, ["A"], 3)],
               "bar_rules": {"pickup": [], "split": [], "fix": {}}}
        pt.renumber(lay)
        self.assertEqual([e["bar"] for e in lay["systems"]], [1, lay["systems"][1]["bar"], 1, 4])

    def test_mismatch_found_reported_once_and_cleared(self):
        sy, rules = self.systems(), {"pickup": [], "split": [], "fix": {}}
        ms = pt.bar_mismatches(pt.effective_systems(sy, rules), rules)
        self.assertEqual([(m["id"], m["counted"], m["printed"]) for m in ms],
                         [("p5.s1", 26, 25)])                  # only where the difference starts
        self.assertEqual(ms[0]["prev"], "p4.s2")
        self.assertIn("count bar 26", pt.mismatch_text(ms[0]))
        self.assertIn("say bar 25", pt.mismatch_text(ms[0]))
        # an edit that makes the count agree clears it
        r2 = {**rules, "bar_edits": ["p4.s1:j1/3"]}
        self.assertEqual(pt.bar_mismatches(pt.effective_systems(sy, r2), r2), [])
        # the operator keeps the printed numbers: not asked again; a changed case asks again
        r3 = {**rules, "bars_ack": [ms[0]["key"]]}
        self.assertEqual(pt.bar_mismatches(pt.effective_systems(sy, r3), r3), [])
        sy2 = self.systems()
        sy2[2]["bars"], sy2[2]["widths"] = 4, [20, 20, 20, 20]
        r4 = {**rules, "bars_ack": [ms[0]["key"]]}
        self.assertEqual(len(pt.bar_mismatches(pt.effective_systems(sy2, r4), r4)), 1)

    def test_a_split_bar_later_in_the_movement_does_not_hide_an_earlier_mismatch(self):
        sy = self.systems() + [{"id": "p6.s1", "bars": 3, "widths": [40.0, 40.0, 40.0]}]
        rules = {"pickup": [], "split": ["p6.s1:1"], "fix": {}}
        ms = pt.bar_mismatches(pt.effective_systems(sy, rules), rules)
        self.assertEqual([(m["id"], m["counted"], m["printed"]) for m in ms], [("p5.s1", 26, 25)])
        # nothing from the system with the split on: its numbers differ from the count on purpose
        rules2 = {"pickup": [], "split": ["p4.s1:1"], "fix": {}}
        self.assertEqual(pt.bar_mismatches(pt.effective_systems(sy, rules2), rules2), [])
        # a pickup no longer leaves the whole movement out (0.61.4): its false barline is asked
        rules3 = {"pickup": ["p3.s1"], "split": [], "fix": {}}
        ms = pt.bar_mismatches(pt.effective_systems(sy, rules3), rules3)
        self.assertEqual([(m["id"], m["counted"], m["printed"]) for m in ms], [("p5.s1", 26, 25)])

    def test_weak_barlines_follow_the_bar_edits(self):
        e = {"id": "p1.s1", "bars": 4, "widths": [20.0, 20.0, 20.0, 20.0], "weak": [0, 2]}
        ed = lambda s: [pt.parse_bar_edit(s)]
        out, _ = pt.edit_bars(e, ed("p1.s1:j2/4"))                  # barline 1 goes: the one after it moves up
        self.assertEqual(out["weak"], [0, 1])
        out, _ = pt.edit_bars(e, ed("p1.s1:j1/4"))                  # a weak barline joined away is gone
        self.assertEqual(out["weak"], [1])
        out, _ = pt.edit_bars(e, ed("p1.s1:a1@50/4"))               # a new barline in bar 1: the others move down
        self.assertEqual(out["weak"], [1, 3])

    def test_mismatch_settled_by_a_fix(self):
        sy, rules = self.systems(), {"pickup": [], "split": [], "fix": {}}
        ms = pt.bar_mismatches(pt.effective_systems(sy, rules), rules)
        self.assertEqual(len(ms), 1)
        for val in (25, 26):                          # printed number or the barline count
            r = {**rules, "fix": {ms[0]["id"]: val}}
            self.assertEqual(pt.bar_mismatches(pt.effective_systems(sy, r), r), [])
        r = {**rules, "fix": {"p4.s1": 10}}           # a fix elsewhere does not hide it
        self.assertEqual(len(pt.bar_mismatches(pt.effective_systems(sy, r), r)), 1)

    def test_mismatch_left_out_with_a_pickup_rule(self):
        sy = [{"id": "a", "bars": 3, "widths": [10, 40, 40], "restart": True},
              {"id": "b", "bars": 3, "widths": [40, 40, 40], "anchors": [[0, 3]]}]
        self.assertTrue(pt.bar_mismatches(sy, {"pickup": []}))
        self.assertEqual(pt.bar_mismatches(sy, {"pickup": ["a"]}), [])

    def test_iter_pages_applies_edits_to_the_page(self):
        with tempfile.TemporaryDirectory() as d:
            pdf = os.path.join(d, "s.pdf")
            make_score_pdf(pdf)
            res0, recs0 = next(pt.iter_pages(Path(pdf), 300, [0], ocr=False))
            n = recs0[0]["nbars"]
            ed = {"p1.s1": [pt.parse_bar_edit(f"p1.s1:j1/{n}")]}
            res1, recs1 = next(pt.iter_pages(Path(pdf), 300, [0], ocr=False, bar_edits=ed))
            self.assertEqual(recs1[0]["nbars"], n - 1)
            self.assertEqual(recs1[1]["nbars"], n)                  # other systems untouched
            self.assertEqual(len(res1.barlines[res1.systems[0][0].system]), n - 1)


def half_bar_like():
    """score B p7.s4 / p8.s1 in small: the last bar of line 2 is a half
    bar; line 3 starts with a clef stub (5.7 sp), a repeat start and the
    other half (new mensuration). The source prints 8 at bar 4 of line 3
    (stub counted); the halves are bar 6. Line 4 prints 10 at its bar 2."""
    return [{"id": "p1.s1", "bars": 3, "widths": [40.0, 40.0, 40.0], "restart": True,
             "geom": {"page": 1, "h": 4678, "staves": [[165, 400, 495]]}},
            {"id": "p1.s2", "bars": 3, "widths": [40.0, 40.0, 16.9], "anchors": [[0, 4]],
             "geom": {"page": 1, "h": 4678, "staves": [[165, 800, 895]]}},
            {"id": "p2.s1", "bars": 4, "widths": [5.7, 32.7, 37.5, 37.0],
             "repeats": [[0, "start"]], "anchors": [[3, 8]],
             "geom": {"page": 2, "h": 4678, "staves": [[165, 400, 495]]}},
            {"id": "p2.s2", "bars": 3, "widths": [40.0, 38.0, 39.0], "anchors": [[1, 10]],
             "geom": {"page": 2, "h": 4678, "staves": [[165, 800, 895]]}}]


@needs_deps
class TestHalfBarOverStub(unittest.TestCase):
    """A half bar at a line end, its other half after a clef stub and a repeat
    sign at the start of the next line (score B p7.s4 / p8.s1)."""

    def lay(self, **rules):
        return {"systems": half_bar_like(),
                "bar_rules": {"pickup": [], "split": [], "fix": {}, **rules}}

    def nums(self, lay):
        pt.renumber(lay)
        return {e["id"]: e["bar_nums"] for e in lay["systems"]}

    def test_stub_is_found(self):
        sy = half_bar_like()
        self.assertTrue(pt.stub_bar(sy[2]))
        self.assertFalse(pt.stub_bar(sy[1]))                   # no repeat start
        stub = lambda *w: pt.stub_bar({**sy[2], "widths": list(w)})
        self.assertTrue(stub(8.85, 6.52, 11.48, 11.22))        # clef and three flats
        self.assertTrue(stub(9.63, 16.85, 15.52))              # clef and four flats
        self.assertFalse(stub(15.26, 20.09, 20.0))             # a bar with music
        self.assertFalse(stub(10.0, 10.5, 11.0))               # no narrower than its neighbours

    def test_join_keeps_the_repeat_start_in_front_of_bar_one(self):
        r = {"bar_edits": ["p2.s1:j1/4"]}
        eff = pt.effective_systems(half_bar_like(), r)[2]
        self.assertEqual((eff["bars"], eff["widths"]), (3, [38.4, 37.5, 37.0]))
        self.assertEqual(eff["repeats"], [[-1, "start"]])
        self.assertEqual(eff["anchors"], [[2, 8]])
        # the bar after that repeat sign is bar 1 of the line: a split candidate
        flat = pt._flat_bars(pt.effective_systems(half_bar_like(), r), [0, 1, 2, 3])
        cands = [flat[b] for b in pt._boundaries(pt.effective_systems(half_bar_like(), r),
                                                 [0, 1, 2, 3], flat)]
        self.assertEqual(cands, [(2, 0)])

    def test_count_and_print_differ_without_edits(self):
        lay = self.lay()
        eff = pt.effective_systems(lay["systems"], lay["bar_rules"])
        ms = pt.bar_mismatches(eff, lay["bar_rules"])
        self.assertEqual([(m["id"], m["counted"], m["printed"]) for m in ms], [("p2.s1", 7, 5)])

    def test_join_and_split_give_the_printed_numbers(self):
        lay = self.lay(bar_edits=["p2.s1:j1/4"], split=["p2.s1:0"])
        n = self.nums(lay)
        self.assertEqual(n["p1.s2"], [4, 5, 6])
        self.assertEqual(n["p2.s1"], [6, 7, 8])              # the half bar and its other half: 6
        self.assertEqual(n["p2.s2"], [9, 10, 11])
        self.assertEqual([e["bar"] for e in lay["systems"]], [1, 4, 6, 9])
        eff = pt.effective_systems(lay["systems"], lay["bar_rules"])
        self.assertEqual(pt.bar_mismatches(eff, lay["bar_rules"]), [])

    def test_split_without_the_join_keeps_the_stub_and_the_check_says_so(self):
        # the stub is counted as a bar: this is why s N:I asks for d first. Since 0.59.0 the
        # printed numbers set the later lines right, and the check names the line (before: the
        # next line was misnumbered, 8 9 10, and no difference was reported)
        lay = self.lay(split=["p2.s1:1"])
        n = self.nums(lay)
        self.assertEqual(n["p2.s1"], [6, 6, 7, 8])              # the stub is still a bar of its own
        self.assertEqual(n["p2.s2"], [9, 10, 11])
        eff = pt.effective_systems(lay["systems"], lay["bar_rules"])
        self.assertEqual([(m["id"], m["counted"], m["printed"]) for m in pt.bar_mismatches(eff, lay["bar_rules"])],
                         [("p2.s1", 7, 6)])

    def test_keeping_printed_numbers_also_closes_the_mismatch(self):
        lay = self.lay(bar_edits=["p2.s1:j1/4"])
        eff = pt.effective_systems(lay["systems"], lay["bar_rules"])
        ms = pt.bar_mismatches(eff, lay["bar_rules"])
        self.assertEqual([(m["counted"], m["printed"]) for m in ms], [(7, 6)])
        lay["bar_rules"]["bars_ack"] = [ms[0]["key"]]
        self.assertEqual(self.nums(lay)["p2.s1"], [6, 7, 8])
        self.assertEqual(pt.bar_mismatches(eff, lay["bar_rules"]), [])

    def test_letters_by_bar_position(self):
        lay = self.lay(bar_edits=["p2.s1:j1/4"], split=["p2.s1:0"])
        pt.renumber(lay)
        by = {e["id"]: e.get("marks") for e in lay["systems"]}
        self.assertEqual(by["p2.s1"], [[1, "A"]])             # automatic: first full bar after the repeat
        self.assertEqual(pt.toggle_mark(lay["bar_rules"], lay["systems"], ("p2.s1", 0)), "added")
        pt.renumber(lay)
        self.assertEqual(lay["systems"][2]["marks"], [[0, "A"], [1, "B"]])
        self.assertEqual(pt.toggle_mark(lay["bar_rules"], lay["systems"], ("p2.s1", 1)), "removed")
        pt.renumber(lay)
        self.assertEqual(lay["systems"][2]["marks"], [[0, "A"]])
        self.assertEqual(lay["bar_rules"]["marks_add"], ["p2.s1:0"])
        self.assertEqual(lay["bar_rules"]["marks_drop"], ["p2.s1:1"])
        # again: both switch off
        self.assertEqual(pt.toggle_mark(lay["bar_rules"], lay["systems"], ("p2.s1", 0)), "removed")
        self.assertEqual(pt.toggle_mark(lay["bar_rules"], lay["systems"], ("p2.s1", 1)), "added")
        self.assertNotIn("marks_add", lay["bar_rules"])
        self.assertNotIn("marks_drop", lay["bar_rules"])

    def test_a_number_two_bars_share_marks_the_first(self):
        lay = self.lay(bar_edits=["p2.s1:j1/4"], split=["p2.s1:0"])
        pt.renumber(lay)
        pt.toggle_mark(lay["bar_rules"], lay["systems"], 6)
        pt.renumber(lay)
        self.assertEqual(lay["systems"][1]["marks"], [[2, "A"]])    # the half bar of line 2

    def test_toggle_mark_errors_and_mixed_list_order(self):
        lay = self.lay(bar_edits=["p2.s1:j1/4"], split=["p2.s1:0"])
        pt.renumber(lay)
        with self.assertRaises(ValueError):
            pt.toggle_mark(lay["bar_rules"], lay["systems"], ("p2.s1", 9))
        with self.assertRaises(ValueError):
            pt.toggle_mark(lay["bar_rules"], lay["systems"], ("p9.s9", 0))
        with self.assertRaises(ValueError):
            pt.toggle_mark(lay["bar_rules"], lay["systems"], 99)
        r = lay["bar_rules"]
        pt.toggle_mark(r, lay["systems"], ("p2.s1", 0))
        pt.toggle_mark(r, lay["systems"], 9)
        self.assertEqual(r["marks_add"], [9, "p2.s1:0"])           # numbers first
        self.assertEqual(pt.mark_items([3, "p2.s1:0", "7", "junk", "x:y"]),
                         ({3, 7}, {("p2.s1", 0)}))

    def test_bar_span_text(self):
        self.assertEqual(pt.bar_span_text([48, 49, 50]), "bars 48-50")
        self.assertEqual(pt.bar_span_text([48, 48, 49, 50]), "bars 48 48 49 50")
        self.assertEqual(pt.bar_span_text([7]), "bar 7")
        self.assertEqual(pt.bar_span_text([]), "")

    def test_bars_listing(self):
        lay = self.lay(bar_edits=["p2.s1:j1/4"], split=["p2.s1:0"])
        pt.renumber(lay)
        eff = pt.effective_systems(lay["systems"], lay["bar_rules"])
        txt = "\n".join(pt.bars_listing(lay["systems"][2], eff[2], lay["bar_rules"], 3))
        self.assertIn("system 3 p2.s1: 3 bar(s) (detected 4)", txt)
        self.assertIn("1: bar 6  width 38.4   completes the bar before it", txt)
        self.assertIn("3: bar 8  width 37   source prints 8", txt)
        raw = "\n".join(pt.bars_listing(lay["systems"][2], half_bar_like()[2], {}, 3))
        self.assertIn("clef stub: d 3:1", raw)


@needs_deps
class TestProofBars(unittest.TestCase):
    """proof.pdf shows the bar numbers, barline ticks and rehearsal letters."""

    def make_item(self, d, rules):
        item = Path(d, "2026-004-x")
        item.mkdir()
        doc = pymupdf.open()
        for _ in range(2):
            page = doc.new_page(width=600, height=840)
            page.insert_image(page.rect, pixmap=pymupdf.Pixmap(pymupdf.csRGB,
                                                               pymupdf.IRect(0, 0, 60, 84), 1))
        doc.save(item / "2026-004-proof.pdf")
        sy = half_bar_like()
        for e in sy:
            e["map"] = ["A"]
        pt.save_item(item, {"id": "2026-004", "slug": "x", "pages": "1-2", "systems": sy,
                            "bar_rules": {"pickup": [], "split": [], "fix": {}, **rules}})
        return item

    def texts(self, item):
        doc = pymupdf.open(pt.item_file(item, "proof.pdf"))
        return [p.get_text() for p in doc]

    def test_numbers_letters_and_split_label_drawn(self):
        with tempfile.TemporaryDirectory() as d:
            item = self.make_item(d, {"bar_edits": ["p2.s1:j1/4"], "split": ["p2.s1:0"],
                                      "marks_add": ["p2.s1:0"], "marks_drop": ["p2.s1:1"]})
            pt.annotate_proof(item)
            p1, p2 = self.texts(item)
            self.assertIn("magenta", p1)
            for n in ("1", "2", "3", "4", "5", "6"):
                self.assertIn(n, p1.split())
            self.assertIn("6 cont.", p2)
            self.assertEqual(p2.split().count("A"), 3)           # the letter, and the part label of 2 systems
            self.assertIn("9", p2.split())
            self.assertNotIn("B", p2.split())                    # the automatic letter was dropped

    def test_a_ring_label_at_the_right_edge_stays_on_the_page(self):
        """S-39 (0.58.2): a ring near the right edge gets its label moved left; a ring with
        room keeps the label just right of it."""
        from partitor import proof
        with tempfile.TemporaryDirectory() as d:
            item = self.make_item(d, {})
            data = pt.load_item(item)
            data["ambitus"] = {"A": {"range": "C4-F5", "from": "auto"}}
            data["systems"][0]["steps"] = [[0, 8, 1500, 3300]]
            f = 840 / 4678                                   # page pt per image px (geom h)
            ext = [("p1.s1", 0, "high", 3300, 40, 8, 0), ("p1.s1", 0, "low", 1500, 30, 0, 0)]   # sid, staff, side, x, pitch, step, bar index
            with mock.patch.object(proof, "part_extremes", side_effect=lambda dt, part: ext):
                pt.annotate_proof(item, data)
            pg = pymupdf.open(pt.item_file(item, "proof.pdf"))[0]
            spans = {s["text"].split(",")[0]: s["bbox"] for b in pg.get_text("dict")["blocks"]
                     for ln in b.get("lines", []) for s in ln["spans"] if s["text"].startswith("A ")}
            self.assertIn("A high A5", spans, "the page edge cuts the label")   # before: only "A" was on the page
            high, low = spans["A high A5"], spans["A low E4"]
            self.assertLessEqual(high[2], pg.rect.width - 4)                 # inside the page
            self.assertLess(high[0], 3300 * f)                               # moved left of the ring
            self.assertAlmostEqual(low[0], 1500 * f + 1, delta=0.5)          # room: as before

    def test_a_ring_label_does_not_cover_a_bar_number(self):
        """A ringed high note at the top of a staff had its label over the bar numbers."""
        from partitor import proof
        with tempfile.TemporaryDirectory() as d:
            item = self.make_item(d, {})
            data = pt.load_item(item)
            data["ambitus"] = {"A": {"range": "C4-F5", "from": "auto"}}
            data["systems"][0]["steps"] = [[0, 8, 1500, 3300]]
            ext = [("p1.s1", 0, "high", 1050, 40, 8, 0)]          # just left of the number of bar 2
            with mock.patch.object(proof, "part_extremes", side_effect=lambda dt, part: ext):
                pt.annotate_proof(item, data)
            pg = pymupdf.open(pt.item_file(item, "proof.pdf"))[0]
            spans = [s for b in pg.get_text("dict")["blocks"] for ln in b.get("lines", []) for s in ln["spans"]]
            label = next(s for s in spans if s["text"].startswith("A high"))
            number = next(s for s in spans if s["text"] == "2")
            left, base = label["origin"]
            self.assertLess(left, number["bbox"][2])              # they share a column
            self.assertGreater(label["bbox"][2], number["bbox"][0])
            self.assertLess(base, number["origin"][1] - 12)       # the label stands above the digits

    def test_a_number_that_differs_from_the_printed_one_is_red(self):
        with tempfile.TemporaryDirectory() as d:
            item = self.make_item(d, {})
            data = pt.load_item(item)
            data["systems"][1]["anchors"] = [[0, 9]]            # the source prints 9, the count says 4 (too far to be trusted)
            pt.annotate_proof(item, data)
            p1 = self.texts(item)[0]
            self.assertIn("(printed 9)", p1)
            doc = pymupdf.open(pt.item_file(item, "proof.pdf"))
            reds = [s for b in doc[0].get_text("dict")["blocks"] for ln in b.get("lines", [])
                    for s in ln["spans"] if "printed 9" in s["text"]]
            self.assertEqual(reds[0]["color"], 0xD90000)         # red

    def test_a_system_that_does_not_follow_the_one_before_is_marked(self):
        with tempfile.TemporaryDirectory() as d:
            item = self.make_item(d, {"fix": {"p1.s2": 9}})      # p1.s1 ends at 2; p1.s2 starts at 9
            data = pt.load_item(item)
            data["systems"][1]["anchors"] = []                   # (no printed number to compare with)
            pt.annotate_proof(item, data)
            self.assertIn("(after 2)", self.texts(item)[0])
            item2 = self.make_item(tempfile.mkdtemp(dir=d), {})
            pt.annotate_proof(item2)
            self.assertNotIn("(after", self.texts(item2)[0])    # the count follows on page 1: nothing marked

    def test_the_bar_count_of_each_system_is_written_next_to_its_name(self):
        with tempfile.TemporaryDirectory() as d:
            item = self.make_item(d, {})
            pt.annotate_proof(item)
            p1, p2 = self.texts(item)
            self.assertIn("3 bars", p1)                           # p1.s1 and p1.s2
            self.assertIn("4 bars", p2)                           # p2.s1

    def test_a_barline_without_a_stroke_through_the_gap_is_drawn_orange_with_a_question_mark(self):
        with tempfile.TemporaryDirectory() as d:
            item = self.make_item(d, {})
            data = pt.load_item(item)
            data["systems"][0]["weak"] = [0]                     # the first barline of p1.s1
            pt.annotate_proof(item, data)
            doc = pymupdf.open(pt.item_file(item, "proof.pdf"))
            weak = [dr for dr in doc[0].get_drawings() if dr["color"]
                    and all(abs(a - b) < 0.01 for a, b in zip(dr["color"], pt.PROOF_WEAK)) and dr["rect"].height > 5]
            self.assertEqual(len(weak), 1)
            self.assertRegex(doc[0].get_text(), r"\d \?")            # the bar after that barline

    def test_ticks_stand_at_the_barlines(self):
        with tempfile.TemporaryDirectory() as d:
            item = self.make_item(d, {})
            pt.annotate_proof(item)
            page = pymupdf.open(pt.item_file(item, "proof.pdf"))[0]
            f = page.rect.height / 4678.0
            sp = (495 - 400) / 4.0
            want = sorted(round((165 + 40.0 * i * sp) * f, 1) for i in (1, 2))   # line 1: bars at 40 sp
            ticks = sorted(round(dr["rect"].x0, 1) for dr in page.get_drawings()
                           if dr["color"] and abs(dr["color"][0] - pt.PROOF_BAR[0]) < 0.01
                           and dr["rect"].height > 5)
            for w in want:
                self.assertTrue(any(abs(w - t) < 0.7 for t in ticks), (w, ticks))

    def test_preview_draws_unsaved_rules_and_saved_file_is_untouched(self):
        with tempfile.TemporaryDirectory() as d:
            item = self.make_item(d, {})
            data = pt.load_item(item)
            data["bar_rules"] = {**data["bar_rules"], "bar_edits": ["p2.s1:j1/4"],
                                 "split": ["p2.s1:0"]}
            pt.annotate_proof(item, data)
            self.assertIn("6 cont.", self.texts(item)[1])
            self.assertNotIn("bar_edits", pt.load_item(item)["bar_rules"])   # not saved
            pt.annotate_proof(item)                                           # back to saved
            self.assertNotIn("6 cont.", self.texts(item)[1])

    def test_no_proof_is_no_error(self):
        with tempfile.TemporaryDirectory() as d:
            item = Path(d, "2026-004-x")
            item.mkdir()
            pt.annotate_proof(item)                       # nothing to draw on


def bach_like(anchors=((8,), (16,))):
    """Systems like the Bach chorale p8-9: pickup, repeat after bar 2 of
    line 2 with a split bar, printed line-start numbers 8 and 16 (plain
    count)."""
    sy = [{"id": "p1.s1", "bars": 7, "widths": [18.2, 10.9, 13.3, 12.7, 12.6, 13.3, 13.1],
           "restart": True},
          {"id": "p1.s2", "bars": 8, "widths": [23.1, 8.8, 5.7, 12.5, 13.1, 12.5, 10.6, 12.5],
           "repeats": [[1, "end"]]},
          {"id": "p1.s3", "bars": 6, "widths": [26.4, 13.8, 15.1, 15.5, 14.8, 13.2]},
          {"id": "p2.s1", "bars": 6, "widths": [25.4, 19.1, 12.9, 15.2, 12.9, 13.3]}]
    for e, a in zip(sy[1:], anchors):
        e["anchors"] = [[0, a[0]]]
    return sy


@needs_deps
class TestBarRules(unittest.TestCase):
    """Pickups, split bars at repeats, fixes, rehearsal letters."""

    def run_bars_menu(self, *answers):
        """cmd_bars on a saved item with the given menu lines (then Enter). -> the item data."""
        import builtins
        import contextlib
        import io
        import tempfile
        import argparse
        with tempfile.TemporaryDirectory() as tmp:
            share = Path(tmp, "share")
            item = share / "library" / "2026-10-0001-c-t"
            item.mkdir(parents=True)
            (share / "inbox").mkdir()
            pt.save_item(item, {"id": "2026-10-0001", "slug": "c-t", "created": "2026-10-27",
                                "systems": bach_like()})
            it = iter(list(answers) + [""])
            real_input, old_share = builtins.input, os.environ.get("PARTITOR_LIBRARY")
            builtins.input = lambda prompt="": next(it)
            os.environ["PARTITOR_LIBRARY"] = str(share)
            self.out = io.StringIO()
            try:
                with contextlib.redirect_stdout(self.out):
                    pt.cmd_bars(argparse.Namespace(id="2026-10-0001"))
            finally:
                builtins.input = real_input
                if old_share is None:
                    os.environ.pop("PARTITOR_LIBRARY", None)
                else:
                    os.environ["PARTITOR_LIBRARY"] = old_share
            pt._reset_counts()
            return pt.load_item(item)

    def test_bars_help_is_two_aligned_columns_within_80(self):
        from partitor import cli_bars
        lines = cli_bars.BARS_HELP.splitlines()
        self.assertLessEqual(max(len(x) for x in lines), 80)
        text = cli_bars.BARS_HELP
        for key in ("k N", "f N=B", "p N", "i N", "s N:I", "d N:I", "a N:I [P]",
                    "u N", "b N", "m B [B..]", "m N:I", "v [N]", "?", "Enter", "p8.s2"):
            self.assertIn(key, text)
        for gone in ("s K", "j N I", "K repeat sign", "s N I", "a N I"):
            self.assertNotIn(gone, text + cli_bars.BARS_NOTES + cli_bars.BARS_EXAMPLE)
        # P-609 (0.58.0): `?` also prints the help of the menu (console.show_help); the hint says so
        self.assertIn("?          notes, an example and help", text)

    def test_bars_help_notes_keep_the_long_explanations(self):
        from partitor import cli_bars
        for word in ("incipit", "clef stub", "magenta", "mensuration"):
            self.assertIn(word, cli_bars.BARS_NOTES + cli_bars.BARS_EXAMPLE)

    def test_bars_menu_shows_saved_state_and_last_result_under_the_help(self):
        self.run_bars_menu("b 1", "p 1")
        out = self.out.getvalue()
        self.assertIn("(no edits yet)", out)
        self.assertIn("(edits not saved: Enter saves)", out)
        legend = "N system (number or p8.s2)"
        self.assertEqual(out.count(legend), 3)          # a draw before each of two commands, and one after
        at = [i for i in range(len(out)) if out.startswith(legend, i)]
        self.assertIn("system 1 p1.s1:", out[at[1]:at[2]])     # the result stands under the next help
        self.assertIn("✔  p 1", out)

    def test_bars_menu_refuses_line_zero(self):
        data = self.run_bars_menu("f 0=5", "b 0", "d 0:1", "k 0", "u 0", "m 0:1", "s 0:1", "a 0:1")
        self.assertNotIn("bar_rules", data)             # nothing changed, nothing saved
        self.assertFalse(data.get("pending"))

    def test_bars_menu_refuses_a_negative_line(self):
        data = self.run_bars_menu("p -1", "i -1", "f -2=5")
        self.assertNotIn("bar_rules", data)
        self.assertFalse(data.get("pending"))

    def test_bars_menu_takes_a_system_id(self):
        data = self.run_bars_menu("p p1.s1", "f p2.s1=30", "b p1.s2", "i p1.s1", "i p1.s1", "p p1.s1")
        br = data["bar_rules"]
        self.assertEqual((br["pickup"], br["fix"]), (["p1.s1"], {"p2.s1": 30}))
        self.assertIn("system 2 p1.s2:", self.out.getvalue())
        data = self.run_bars_menu("f p2.s1=30", "f p2.s1=", "k p1.s2", "u p1.s2", "v p1.s2")
        self.assertEqual(data["bar_rules"]["fix"], {})
        out = self.out.getvalue()
        self.assertIn("no difference at system p1.s2", out)
        self.assertIn("no a or d edit on system p1.s2", out)
        self.assertIn("no proof.pdf", out)

    def test_bars_menu_id_and_number_save_the_same(self):
        by_n = self.run_bars_menu("d 2:1", "a 3:2 40", "s 4:2", "m 2:2")
        by_id = self.run_bars_menu("d p1.s2:1", "a p1.s3:2 40", "s p2.s1:2", "m p1.s2:2")
        self.assertEqual(by_n["bar_rules"], by_id["bar_rules"])
        self.assertEqual(by_n["bar_rules"]["bar_edits"], ["p1.s2:j1/8", "p1.s3:a2@40/6"])

    def test_bars_menu_unknown_id_and_old_forms_change_nothing(self):
        data = self.run_bars_menu("b p9.s9", "d p9.s9:1", "j 2 1", "a 2 1", "s 2 1", "s 1")
        self.assertNotIn("bar_rules", data)
        self.assertIn("unknown: j 2 1", self.out.getvalue())

    def test_bars_menu_bad_bar_words_change_nothing(self):
        bad = ("d 2", "d 2:", "d 2:-1", "d 2:1 5", "s 2:1 2", "a 2:1 40 9", "d", "a", "s")
        data = self.run_bars_menu(*bad)
        self.assertNotIn("bar_rules", data)
        self.assertEqual(self.out.getvalue().count("not understood:"), len(bad))

    def test_bars_menu_delete_needs_a_barline(self):
        data = self.run_bars_menu("d 2:8", "d 2:0")
        self.assertNotIn("bar_rules", data)
        self.assertEqual(self.out.getvalue().count("no barline to delete after bar"), 2)

    def test_bars_menu_add_takes_a_percent(self):
        data = self.run_bars_menu("a 2:1 40", "a 3:1")
        self.assertEqual(data["bar_rules"]["bar_edits"], ["p1.s2:a1@40/8", "p1.s3:a1@50/6"])

    def test_bars_menu_undo_takes_back_add_then_delete(self):
        data = self.run_bars_menu("d 2:1", "a 2:1 40", "u 2")
        self.assertEqual(data["bar_rules"]["bar_edits"], ["p1.s2:j1/8"])
        data = self.run_bars_menu("d 2:1", "a 2:1 40", "u 2", "u 2")
        self.assertNotIn("bar_edits", data["bar_rules"])

    def test_bars_menu_lists_repeat_places_that_can_be_typed(self):
        data = self.run_bars_menu("s 2:3")
        self.assertIn("Repeat signs (s N:I):", self.out.getvalue())
        self.assertIn("2:3*", self.out.getvalue())
        self.assertIn("split on: 2:3", self.out.getvalue())
        self.assertEqual(data["bar_rules"]["split"], ["p1.s2:2"])
        data = self.run_bars_menu("s 2:3", "s 2:3")
        self.assertEqual(data["bar_rules"]["split"], [])
        self.assertIn("split off: 2:3", self.out.getvalue())

    def test_proposals_from_widths(self):
        r = pt.propose_bar_rules(bach_like())
        self.assertEqual(r["pickup"], ["p1.s1"])
        self.assertEqual(r["split"], ["p1.s2:2"])

    def test_no_proposal_for_even_bars(self):
        sy = [{"id": f"p1.s{k}", "bars": 4, "widths": [20.0, 14.0, 14.5, 13.8],
               "restart": k == 1} for k in (1, 2, 3)]
        sy[1]["repeats"] = [[1, "end"]]
        r = pt.propose_bar_rules(sy)
        self.assertEqual((r["pickup"], r["split"]), ([], []))

    def test_justified_lines_no_false_pickup(self):
        # Suite 1: line 1 has 4 bars, later lines 3 (wider bars); the short
        # first bar is only the denser line
        sy = [{"id": "p1.s1", "bars": 4, "widths": [29.1, 27.0, 35.4, 29.2], "restart": True},
              {"id": "p1.s2", "bars": 3, "widths": [45.3, 43.5, 37.0]},
              {"id": "p1.s3", "bars": 3, "widths": [48.6, 38.6, 38.6]},
              {"id": "p2.s1", "bars": 3, "widths": [54.1, 47.2, 47.0]}]
        self.assertEqual(pt.propose_bar_rules(sy)["pickup"], [])

    @staticmethod
    def menuetto():
        # a minuet with an upbeat: the first system also holds the time signature, its last bar
        # before the repeat is short, system 2 starts with a repeat-sign stub and the upbeat
        return [{"id": "p1.s1", "bars": 9, "widths": [15.52, 10.3, 9.78, 10.96, 11.19, 10.56, 9.96, 10.22, 6.78],
                 "repeats": [[8, "end"]], "restart": True},
                {"id": "p1.s2", "bars": 10, "widths": [8.85, 6.52, 11.48, 11.22, 11.04, 11.81, 10.59, 10.59,
                                                      10.59, 12.19], "repeats": [[0, "start"]]},
                {"id": "p2.s1", "bars": 8, "widths": [19.81, 11.85, 11.85, 14.33, 11.81, 11.67, 11.7, 11.85]},
                {"id": "p2.s2", "bars": 9, "widths": [18.33, 10.89, 10.41, 10.33, 10.93, 10.33, 11.04, 11.81, 10.81]},
                {"id": "p2.s3", "bars": 9, "widths": [17.78, 11.15, 10.48, 11.04, 10.93, 10.89, 10.56, 10.74, 11.33]}]

    def test_pickup_beside_a_time_signature(self):
        self.assertEqual(pt.propose_bar_rules(self.menuetto())["pickup"], ["p1.s1"])

    def test_time_signature_alone_makes_no_pickup(self):
        # no short bar before a repeat: a narrow first bar stays a bar (a page from mid-piece)
        sy = self.menuetto()
        sy[0]["repeats"], sy[1]["repeats"] = [], []
        self.assertEqual(pt.propose_bar_rules(sy)["pickup"], [])

    def test_pickup_completed_by_the_last_bar_without_a_repeat(self):
        # no repeat, no tempo mark: a short first bar and a short last bar that ends the movement
        # (final barline) add up to one bar
        sy = self.menuetto()
        sy[0]["repeats"], sy[1]["repeats"] = [], []
        sy[0]["widths"] = sy[0]["widths"][:-1] + [10.2]
        sy[-1]["widths"] = sy[-1]["widths"][:-1] + [5.5]
        self.assertEqual(pt.propose_bar_rules(sy)["pickup"], [])            # no final barline: no evidence
        sy[-1]["finals"] = [8]
        self.assertEqual(pt.propose_bar_rules(sy)["pickup"], ["p1.s1"])
        sy[-1]["widths"] = sy[-1]["widths"][:-1] + [11.3]                   # a full last bar: no upbeat
        self.assertEqual(pt.propose_bar_rules(sy)["pickup"], [])
        sy[-1]["widths"] = sy[-1]["widths"][:-1] + [2.0]                    # too short to complete it
        self.assertEqual(pt.propose_bar_rules(sy)["pickup"], [])

    def test_pickup_under_a_tempo_mark_without_a_repeat(self):
        sy = self.menuetto()
        sy[0]["repeats"], sy[1]["repeats"] = [], []
        sy[0]["tempo"] = [{"bar": 0, "text": "Allegro"}]
        self.assertEqual(pt.propose_bar_rules(sy)["pickup"], ["p1.s1"])
        sy[0]["tempo"] = [{"bar": 3, "text": "Allegro"}]
        self.assertEqual(pt.propose_bar_rules(sy)["pickup"], [])
        sy[0]["tempo"], sy[0]["widths"][0] = [{"bar": 0}], 19.0     # a full bar stays a bar
        self.assertEqual(pt.propose_bar_rules(sy)["pickup"], [])

    def test_repeat_stub_and_upbeat_get_one_letter(self):
        sy = self.menuetto()
        rules = pt.propose_bar_rules(sy)
        self.assertEqual(rules["split"], ["p1.s2:0", "p1.s2:1"])
        _, marks, _ = pt.number_bars(sy, rules)
        self.assertEqual(marks, {"p1.s2": [[2, "A"]]})   # the first full bar

    def test_no_question_where_no_number_is_printed(self):
        # the pickup is bar 0; the first system prints no number, so nothing there can differ
        sy = self.menuetto()
        sy[2]["anchors"], sy[3]["anchors"] = [[0, 16]], [[0, 24]]
        rules = pt.propose_bar_rules(sy)
        self.assertEqual([m["id"] for m in pt.bar_mismatches(sy, rules)], ["p2.s1"])

    def test_naive_source_numbers_converted(self):
        sy = bach_like()
        starts, marks, scheme = pt.number_bars(sy, pt.propose_bar_rules(sy))
        self.assertEqual(scheme, "naive")
        self.assertEqual(starts, [0, 7, 14, 20])
        self.assertEqual(marks, {"p1.s2": [[3, "A"]]})   # first full bar after repeat

    def test_standard_source_numbers_not_corrected_twice(self):
        sy = bach_like(anchors=((7,), (14,)))
        starts, _, scheme = pt.number_bars(sy, pt.propose_bar_rules(sy))
        self.assertEqual(scheme, "standard")
        self.assertEqual(starts, [0, 7, 14, 20])

    def test_without_rules_plain_count(self):
        starts, marks, _ = pt.number_bars(bach_like(), None)
        self.assertEqual(starts, [1, 8, 16, 22])
        self.assertEqual(marks, {"p1.s2": [[2, "A"]]})

    def test_fix_moves_following_lines(self):
        sy = bach_like()
        rules = {"pickup": ["p1.s1"], "split": ["p1.s2:2"], "fix": {"p1.s3": 20}}
        self.assertEqual(pt.number_bars(sy, rules)[0], [0, 7, 20, 26])

    def test_letters_restart_per_movement(self):
        sy = bach_like() + [dict(e, id=e["id"].replace("p1", "p3").replace("p2", "p4"))
                            for e in bach_like()]
        _, marks, _ = pt.number_bars(sy, {"pickup": [], "split": [], "fix": {}})
        self.assertEqual(marks["p1.s2"][0][1], "A")
        self.assertEqual(marks["p3.s2"][0][1], "A")

    def test_renumber_sets_layout(self):
        lay = {"systems": bach_like(), "bar_rules": {"pickup": ["p1.s1"], "split": [], "fix": {}}}
        pt.renumber(lay)
        self.assertEqual([e["bar"] for e in lay["systems"]], [0, 7, 15, 21])
        self.assertIn("marks", lay["systems"][1])

    def test_incipit_numbers_like_a_pickup(self):
        sy = bach_like()
        base = pt.number_bars(sy, {"pickup": ["p1.s1"], "split": [], "fix": {}})[0]
        inc = pt.number_bars(sy, {"pickup": [], "incipit": ["p1.s1"], "split": [], "fix": {}})[0]
        self.assertEqual(inc, base)
        self.assertEqual(inc[0], 0)
        self.assertEqual(pt.zero_first({"pickup": ["a"], "incipit": ["b"]}), {"a", "b"})
        self.assertEqual(pt.zero_first(None), set())

    def test_mismatch_kept_with_an_incipit_rule(self):
        # 0.61.4: a movement with an incipit or pickup rule is checked too (before: left out)
        sy = [{"id": "a", "bars": 4, "anchors": [[0, 2]], "restart": True}]
        self.assertTrue(pt.bar_mismatches(sy, {"incipit": []}))
        self.assertEqual([m["key"] for m in pt.bar_mismatches(sy, {"incipit": ["a"]})], ["a:1:2"])

    def test_kept_printed_numbers_resync_after_a_drift_of_more_than_3_bars(self):
        # 0.61.6, a vector shape score: each system counts one bar more than the print (numbers
        # kept); after the 4th the drift from the plain count passed 3 and the numbers were left out
        sy = [{"id": "p1.s1", "bars": 5, "widths": [8.0] + [20.0] * 4, "restart": True}]
        for k in range(1, 7):
            sy.append({"id": f"p{k + 1}.s1", "bars": 5, "widths": [20.0] * 5, "anchors": [[0, 4 * k + 1]]})
        rules = {"pickup": ["p1.s1"], "split": [], "fix": {}}
        starts = pt.number_bars(sy, rules)[0]
        self.assertEqual(starts[1:], [4 * k + 1 for k in range(1, 7)])

    def test_a_false_barline_after_a_pickup_is_asked(self):
        # VEC-1 (0.61.4), the vector benchmark: printed numbers count the pickup as bar 0; a false
        # barline in the third system made every later system start one bar late, and nothing asked
        sy = [{"id": "p1.s1", "bars": 5, "widths": [8.0] + [20.0] * 4, "restart": True},
              {"id": "p1.s2", "bars": 5, "widths": [20.0] * 5, "anchors": [[0, 5]]},
              {"id": "p2.s1", "bars": 6, "widths": [20.0] * 4 + [2.4, 18.0], "weak": [4],
               "anchors": [[0, 10]]},
              {"id": "p2.s2", "bars": 5, "widths": [20.0] * 5, "anchors": [[0, 15]]}]
        rules = {"pickup": ["p1.s1"], "split": [], "fix": {}}
        self.assertEqual(pt.number_bars(sy, rules)[2], "standard")
        ms = pt.bar_mismatches(pt.effective_systems(sy, rules), rules)
        self.assertEqual([(m["id"], m["counted"], m["printed"]) for m in ms], [("p2.s2", 16, 15)])
        self.assertEqual(pt.doubtful_barlines(sy, rules, ms[0]), [("p2.s1", 5)])   # `d 5` of p2.s1

    def test_confirm_bar_rules_incipit_answer(self):
        with tempfile.TemporaryDirectory() as d:
            item = Path(d)
            pt.save_item(item, {"id": "2026-001", "slug": "x", "systems": bach_like(),
                                "bar_rules": pt.propose_bar_rules(bach_like()),
                                "bar_rules_status": "proposed"})
            answers = iter(["i", "n"])           # incipit, split no
            real = builtins.input
            builtins.input = lambda prompt="": next(answers)
            try:
                with open(os.devnull, "w") as dn, contextlib.redirect_stdout(dn):
                    pt.confirm_bar_rules(item)
            finally:
                builtins.input = real
            data = pt.load_item(item)
            self.assertEqual(data["bar_rules"]["incipit"], ["p1.s1"])
            self.assertEqual(data["bar_rules"]["pickup"], [])
            self.assertEqual([e["bar"] for e in data["systems"]], [0, 7, 15, 21])
            self.assertEqual(data["systems"][0]["bar_nums"][0], 0)

    def test_bars_menu_incipit_and_pickup_replace_each_other(self):
        with tempfile.TemporaryDirectory() as d:
            item, env = self.half_bar_item(d)
            r = subprocess.run([sys.executable, SRC, "bars", "4"], input="i 1\ni 2\n\n",
                               capture_output=True, text=True, env=env, timeout=120)
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
            self.assertIn("(incipit)", r.stdout)
            self.assertIn("system 2 does not start a movement", r.stdout)
            self.assertEqual(pt.load_item(item)["bar_rules"]["incipit"], ["p1.s1"])
            r = subprocess.run([sys.executable, SRC, "bars", "4"], input="p 1\n\n",
                               capture_output=True, text=True, env=env, timeout=120)
            br = pt.load_item(item)["bar_rules"]
            self.assertEqual((br["pickup"], br.get("incipit")), (["p1.s1"], None))
            r = subprocess.run([sys.executable, SRC, "bars", "4"], input="i 1\ni 1\n\n",
                               capture_output=True, text=True, env=env, timeout=120)
            br = pt.load_item(item)["bar_rules"]
            self.assertEqual((br["pickup"], br.get("incipit")), ([], None))     # i then off

    def test_proof_marks_an_incipit(self):
        with tempfile.TemporaryDirectory() as d:
            item, env = self.half_bar_item(d)
            data = pt.load_item(item)
            data["bar_rules"]["incipit"] = ["p1.s1"]
            pt.save_item(item, data)
            r = subprocess.run([sys.executable, SRC, "proof", "4"], capture_output=True,
                               text=True, env=env, timeout=120)
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
            self.assertIn("inc.", pymupdf.open(pt.item_file(item, "proof.pdf"))[0].get_text())

    def test_confirm_bar_rules_asks_each(self):
        with tempfile.TemporaryDirectory() as d:
            item = Path(d)
            pt.save_item(item, {"id": "2026-001", "slug": "x", "systems": bach_like(),
                                "bar_rules": pt.propose_bar_rules(bach_like()),
                                "bar_rules_status": "proposed"})
            answers = iter(["", "n"])            # pickup yes, split no
            real = builtins.input
            builtins.input = lambda prompt="": next(answers)
            try:
                with open(os.devnull, "w") as dn, contextlib.redirect_stdout(dn):
                    pt.confirm_bar_rules(item)
            finally:
                builtins.input = real
            data = pt.load_item(item)
            self.assertEqual(data["bar_rules"]["pickup"], ["p1.s1"])
            self.assertEqual(data["bar_rules"]["split"], [])
            self.assertEqual(data["bar_rules_status"], "confirmed")
            self.assertEqual([e["bar"] for e in data["systems"]], [0, 7, 15, 21])

    def test_bars_screen(self):
        with tempfile.TemporaryDirectory() as d:
            share = Path(d, "share")
            (share / "inbox").mkdir(parents=True)
            year = time.localtime().tm_year
            item = share / "library" / f"{year}-004-x"
            item.mkdir(parents=True)
            sy = bach_like()
            for e in sy:
                e["map"] = ["?"]                 # needs choices: no rebuild
            pt.save_item(item, {"id": f"{year}-004", "slug": "x", "systems": sy,
                                "bar_rules": {"pickup": [], "split": [], "fix": {}}})
            env = dict(os.environ, PARTITOR_ALLOW_ROOT="1", PARTITOR_LIBRARY=str(share))
            r = subprocess.run([sys.executable, SRC, "bars", "4"], input="p 1\ns 2:3\nf 4=30\n\n",
                               capture_output=True, text=True, env=env, timeout=120)
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
            data = pt.load_item(item)
            # answered (0.38.0): the places the operator answered, kept by an analysis again
            self.assertEqual(data["bar_rules"], {"pickup": ["p1.s1"], "split": ["p1.s2:2"],
                                                 "fix": {"p2.s1": 30},
                                                 "answered": ["p1.s1", "p1.s2:2"]})
            self.assertEqual(data["format"], pt.FORMAT)
            self.assertEqual([e["bar"] for e in data["systems"]], [0, 7, 14, 30])

    def half_bar_item(self, d):
        share = Path(d, "share")
        (share / "inbox").mkdir(parents=True)
        year = time.localtime().tm_year
        item = share / "library" / f"{year}-004-x"
        item.mkdir(parents=True)
        doc = pymupdf.open()
        for _ in range(2):
            page = doc.new_page(width=600, height=840)
            page.insert_image(page.rect, pixmap=pymupdf.Pixmap(pymupdf.csRGB,
                                                               pymupdf.IRect(0, 0, 60, 84), 1))
        doc.save(item / f"{year}-004-proof.pdf")
        sy = half_bar_like()
        for e in sy:
            e["map"] = ["A"]
        pt.save_item(item, {"id": f"{year}-004", "slug": "x", "pages": "1-2", "systems": sy,
                            "bar_rules": {"pickup": [], "split": [], "fix": {}}})
        env = dict(os.environ, PARTITOR_ALLOW_ROOT="1", PARTITOR_LIBRARY=str(share))
        return item, env

    def test_bars_menu_half_bar_over_a_clef_stub(self):
        with tempfile.TemporaryDirectory() as d:
            item, env = self.half_bar_item(d)
            script = ("b 3\ns 3:2\nd 3:1\ns 3:1\nm 3:1\nm 3:2\nv 3\nb 3\n?\n\n")
            r = subprocess.run([sys.executable, SRC, "bars", "4"], input=script,
                               capture_output=True, text=True, env=env, timeout=120)
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
            out = r.stdout
            self.assertIn("clef stub: d 3:1", out)                    # b 3 before the delete
            self.assertIn("delete its barline first (d 3:1)", out)    # s 3:2 refused
            self.assertIn("clef stub removed", out)
            self.assertIn("split on: 3:1 completes the bar before it", out)
            self.assertIn("mark at bar 1 of system 3: added", out)
            self.assertIn("mark at bar 2 of system 3: removed", out)
            self.assertIn("letters now: A = bar 6 (system 3, bar 1)", out)
            self.assertIn("proof.pdf drawn with the edits (not saved yet): system 3 is on proof page 2",
                          out)
            self.assertIn("Example: the last bar of system 21", out)    # ? prints the example
            self.assertIn("NUMBERS", out)                             # the help text
            data = pt.load_item(item)
            br = data["bar_rules"]
            self.assertEqual((br["split"], br["bar_edits"]), (["p2.s1:0"], ["p2.s1:j1/4"]))
            self.assertEqual((br["marks_add"], br["marks_drop"]), (["p2.s1:0"], ["p2.s1:1"]))
            self.assertEqual([e["bar"] for e in data["systems"]], [1, 4, 6, 9])
            self.assertEqual(data["bar_rules_status"], "confirmed")
            doc = pymupdf.open(pt.item_file(item, "proof.pdf"))
            self.assertIn("6 cont.", doc[1].get_text())               # saved: proof shows it

    def test_bars_menu_bad_commands(self):
        with tempfile.TemporaryDirectory() as d:
            item, env = self.half_bar_item(d)
            r = subprocess.run([sys.executable, SRC, "bars", "4"],
                               input="s 1:1\ns 3:9\nm 9:1\nm 3:9\nm x\ns\nz\n\n",
                               capture_output=True, text=True, env=env, timeout=120)
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
            self.assertIn("system 1 starts a movement: no bar before it", r.stdout)
            self.assertIn("system 3 has 4 bar(s): bar 1-4", r.stdout)
            self.assertIn("not understood: m 9:1", r.stdout)
            self.assertIn("no bar 9 of system 3", r.stdout)
            self.assertIn("not understood: m x", r.stdout)
            self.assertIn("unknown: z   (? = help)", r.stdout)
            self.assertEqual(pt.load_item(item)["bar_rules"].get("split"), [])

    def test_mismatch_text_names_the_stub(self):
        with tempfile.TemporaryDirectory() as d:
            item, env = self.half_bar_item(d)
            r = subprocess.run([sys.executable, SRC, "bars", "4"], input="\n",
                               capture_output=True, text=True, env=env, timeout=120)
            self.assertIn("its first bar is only 5.7 sp wide", r.stdout)
            self.assertIn("d 3:1 removes it", r.stdout)
            self.assertIn("s N:I  split bar: the halves get one number", r.stdout)

    def test_a_stored_split_can_be_turned_off_when_the_checks_refuse_it(self):
        for key, word in (("p2.s1:1", "s 3:2"), ("p2.s1:8", "s 3:9")):     # behind a stub; out of range
            with self.subTest(key=key), tempfile.TemporaryDirectory() as d:
                item, env = self.half_bar_item(d)
                data = pt.load_item(item)
                data["bar_rules"]["split"] = [key]
                pt.save_item(item, data)
                r = subprocess.run([sys.executable, SRC, "bars", "4"], input=word + "\n\n",
                                   capture_output=True, text=True, env=env, timeout=120)
                self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
                self.assertEqual(pt.load_item(item)["bar_rules"]["split"], [])

    def test_proof_command_draws_again(self):
        with tempfile.TemporaryDirectory() as d:
            item, env = self.half_bar_item(d)
            data = pt.load_item(item)
            data["bar_rules"].update(bar_edits=["p2.s1:j1/4"], split=["p2.s1:0"])
            pt.save_item(item, data)
            r = subprocess.run([sys.executable, SRC, "proof", "4"], capture_output=True,
                               text=True, env=env, timeout=120)
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
            self.assertIn("proof.pdf drawn again", r.stdout)
            self.assertIn("6 cont.", pymupdf.open(pt.item_file(item, "proof.pdf"))[1].get_text())
            pt.item_file(item, "proof.pdf").unlink()
            r = subprocess.run([sys.executable, SRC, "proof", "4"], capture_output=True,
                               text=True, env=env, timeout=120)
            self.assertNotEqual(r.returncode, 0)
            self.assertIn("no proof.pdf", r.stdout + r.stderr)


@needs_deps
class TestStaleSplit(unittest.TestCase):
    """SPLIT-1: a split bar proposed from the widths of a bar cut by a false barline."""

    @staticmethod
    def data(split, edits):
        systems = [{"id": "p1.s1", "bars": 4, "widths": [30, 20, 20, 20]},
                   {"id": "p1.s2", "bars": 3, "widths": [30, 20, 20]},
                   {"id": "p1.s3", "bars": 5, "widths": [16, 7, 13, 20, 20],
                    "repeats": [[0, "start"]]}]
        return {"systems": systems, "bar_rules": {"pickup": [], "split": list(split), "fix": {},
                                                  "bar_edits": list(edits)}}

    def test_the_split_moves_to_the_first_bar_after_the_false_barline_goes(self):
        # bar 2 of p1.s3 is cut in two by a false barline (7 + 13): its first half looked like the
        # short half of a split bar. Once removed, bar 2 is full; the short first bar before the
        # repeat completes the last bar of p1.s2 (benchmark score p10.s3: 89 for 88 with the default yes)
        self.assertEqual(pt.propose_bar_rules(self.data([], [])["systems"])["split"], ["p1.s3:1"])
        d = self.data(["p1.s3:1"], ["p1.s3:j2/5"])
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(pt.drop_stale_splits(d), ["p1.s3:1"])
        self.assertEqual(d["bar_rules"]["split"], ["p1.s3:0"])

    def test_a_split_that_stays_short_or_was_answered_stays(self):
        d = self.data(["p1.s3:1"], [])
        self.assertEqual(pt.drop_stale_splits(d), [])                  # no edit: nothing changes
        d = self.data(["p1.s3:1"], ["p1.s3:j2/5"])
        d["bar_rules"]["answered"] = ["p1.s3:1"]                        # the operator said yes
        self.assertEqual(pt.drop_stale_splits(d), [])
        self.assertEqual(d["bar_rules"]["split"], ["p1.s3:1"])


@needs_deps
class TestExtraBarlines(unittest.TestCase):
    """The count runs ahead of a printed number: a barline is false."""

    def systems(self):
        return [{"id": "p1.s1", "bars": 4, "widths": [20.0] * 4, "restart": True, "weak": [0, 2],
                 "anchors": [[0, 1]]},
                {"id": "p1.s2", "bars": 4, "widths": [20.0] * 4, "anchors": [[0, 3]], "weak": []}]

    def test_the_doubtful_barlines_latest_first(self):
        m = pt.bar_mismatches(self.systems(), {})[0]
        self.assertEqual(m["short"], -2)
        self.assertEqual(bars.doubtful_barlines(self.systems(), {}, m), [("p1.s1", 3), ("p1.s1", 1)])

    def test_a_doubtful_barline_before_the_printed_number_in_its_own_line(self):
        # R7: the printed 6 stands on the third bar of p1.s2, and the barline after its first bar
        # is weak; before, only the lines before p1.s2 were searched (benchmark score p10.s3, before 90)
        sy = [{"id": "p1.s1", "bars": 4, "widths": [20.0] * 4, "restart": True, "weak": [],
               "anchors": [[0, 1]]},
              {"id": "p1.s2", "bars": 5, "widths": [20.0] * 5, "weak": [0, 3], "anchors": [[2, 6]]}]
        m = pt.bar_mismatches(sy, {})[0]
        self.assertEqual((m["id"], m["short"]), ("p1.s2", -1))
        self.assertEqual(bars.doubtful_barlines(sy, {}, m), [("p1.s2", 1)])     # not the one after it (3)
        sy[1]["maybe"] = [[1, 50], [4, 50]]
        self.assertEqual(bars.possible_barlines(sy, {}, {**m, "short": 1}), [("p1.s2", 1, 50)])

    def test_none_where_no_barline_has_a_stroke_or_bars_are_missing(self):
        sy = self.systems()
        sy[0]["weak"], sy[1]["weak"] = [0, 1, 2], [0, 1, 2]
        m = pt.bar_mismatches(sy, {})[0]
        self.assertEqual(bars.doubtful_barlines(sy, {}, m), [])
        self.assertEqual(bars.doubtful_barlines(self.systems(), {}, {"short": 1, "span": ["p1.s1"]}), [])

    def test_labels_keep_the_numbers_of_the_proof(self):
        edits = [pt.parse_bar_edit(t) for t in ("p1.s1:j3/4", "p1.s1:j1/4", "p1.s1:a2@50/4")]
        self.assertEqual(bars.edited_labels(["74", "75", "76", "77"], edits[:2]), ["74+75", "76+77"])
        self.assertEqual(bars.edited_labels(["74", "75", "76", "77"], edits),
                         ["74+75", "76+77 (first part)", "76+77 (second part)"])

    def ask_all(self, answer):
        asked = []
        with tempfile.TemporaryDirectory() as d:
            item = Path(d, "2026-005-x")
            item.mkdir()
            pt.save_item(item, {"id": "2026-005", "slug": "x", "parts": ["A"], "systems": self.systems()})
            ui = dict(console._UI)
            console._UI["ask"] = lambda q: asked.append(q.prompt) or answer(q)
            try:
                with contextlib.redirect_stdout(io.StringIO()):
                    cli_bars.confirm_bar_mismatches(item)
            finally:
                console._UI.update(ui)
            return asked, pt.load_item(item).get("bar_rules") or {}

    def test_each_bar_has_its_place_on_the_proof(self):
        e = {"id": "p5.s1", "bars": 2, "widths": [10.0, 30.0],
             "geom": {"page": 5, "h": 1000, "staves": [[100, 200, 240], [100, 300, 340]]}}
        places = cli_bars.proof_places(e, e, [4, 5])
        self.assertEqual(places[0], {"page": 1, "x0": 0.1, "x1": 0.2, "top": 0.2, "bottom": 0.34})
        self.assertEqual((places[1]["x0"], places[1]["x1"]), (0.2, 0.5))
        self.assertEqual(cli_bars.proof_places({"id": "p1.s1"}, {"bars": 2}, []), [None, None])

    def test_the_question_about_a_doubtful_barline_gives_its_place(self):
        seen = []
        self.ask_all(lambda q: seen.append(q) or "n")
        first = next(q for q in seen if q.key == "bars.remove_barline")
        self.assertEqual({k: first.data[k] for k in ("system", "at")},
                         {"system": "p1.s1", "at": None})                   # no positions in this score
        self.assertEqual(first.data["count"]["proves"], "remove")
        self.assertEqual(first.default, "y")

    def test_the_wizard_offers_to_remove_them_by_the_proof_numbers(self):
        asked, rules = self.ask_all(lambda q: "y" if q.key == "bars.remove_barline" else "")
        self.assertEqual([a.split(" [")[0] for a in asked],
                         ["p1.s1: remove the doubtful barline between bar 3 and bar 4?",
                          "p1.s1: remove the doubtful barline between bar 1 and bar 2?"])
        self.assertEqual(rules["bar_edits"], ["p1.s1:j3/4", "p1.s1:j1/4"])

    def test_a_no_removes_nothing_and_is_asked_once(self):
        asked, rules = self.ask_all(lambda q: "n")
        self.assertEqual(sum("doubtful" in a for a in asked), 2)
        self.assertFalse(rules.get("bar_edits"))

    def test_x_leaves_the_bar_menu_and_saves_nothing(self):
        answers = iter(["d 1:3", "x"])
        with tempfile.TemporaryDirectory() as d:
            Path(d, "inbox").mkdir()
            item = Path(d, "library", "2026-007-x")
            item.mkdir(parents=True)
            data = {"id": "2026-007", "slug": "x", "parts": ["A"], "systems": self.systems()}
            pt.renumber(data)
            pt.save_item(item, data)
            before = pt.load_item(item)
            ui = dict(console._UI)
            console._UI["ask"] = lambda q: next(answers)
            out = io.StringIO()
            try:
                with contextlib.redirect_stdout(out), mock.patch.dict(os.environ, {"PARTITOR_LIBRARY": d}):
                    self.assertEqual(cli_bars.cmd_bars(argparse.Namespace(id="2026-007", build=False)), 0)
            finally:
                console._UI.update(ui)
            self.assertEqual(pt.load_item(item), before)
            self.assertIn("nothing saved", out.getvalue())

    def test_the_menu_gives_a_page_its_forms_and_its_whole_text(self):
        seen = []
        answers = iter(["d 1:3", "d 1:1", "u 1", ""])
        with tempfile.TemporaryDirectory() as d:
            Path(d, "inbox").mkdir()
            item = Path(d, "library", "2026-006-x")
            item.mkdir(parents=True)
            data = {"id": "2026-006", "slug": "x", "parts": ["A"], "systems": self.systems()}
            pt.renumber(data)
            pt.save_item(item, data)
            ui = dict(console._UI)
            console._UI["ask"] = lambda q: seen.append(q) or next(answers)
            try:
                with contextlib.redirect_stdout(io.StringIO()), \
                     mock.patch.dict(os.environ, {"PARTITOR_LIBRARY": d}):
                    cli_bars.cmd_bars(argparse.Namespace(id="2026-006", build=False))
            finally:
                console._UI.update(ui)
        first, two = seen[0], seen[2]
        self.assertIn("BARLINES (a wrong one in the proof)", first.context)       # above the last lines
        self.assertIn("NUMBERS", first.context)
        self.assertEqual([j["cmd"] for j in first.data["joins"] if j["doubt"]], ["d 1:1", "d 1:3"])
        self.assertEqual([p["text"] for p in two.data["pending"]],
                         ["combine bar 3 and bar 4", "combine bar 1 and bar 2"])
        self.assertEqual([p["undo"] for p in two.data["pending"]], ["", "u 1"])
        names = [b["bar"] for b in two.data["bars"] if b["system"] == "p1.s1"]
        self.assertEqual(names, ["1+2", "3+4"])
        self.assertEqual(len(seen[3].data["pending"]), 1)


@needs_deps
class TestConfirmedBarlines(unittest.TestCase):
    """The operator says a doubtful barline is real (bar_rules.bars_real)."""

    systems = TestExtraBarlines.systems

    def menu(self, answers, rules=None):
        seen, out = [], io.StringIO()
        replies = iter(answers)
        with tempfile.TemporaryDirectory() as d:
            Path(d, "inbox").mkdir()
            item = Path(d, "library", "2026-008-x")
            item.mkdir(parents=True)
            data = {"id": "2026-008", "slug": "x", "parts": ["A"], "systems": self.systems()}
            if rules:
                data["bar_rules"] = rules
            pt.renumber(data)
            pt.save_item(item, data)
            ui = dict(console._UI)
            console._UI["ask"] = lambda q: seen.append(q) or next(replies)
            try:
                with contextlib.redirect_stdout(out), mock.patch.dict(os.environ, {"PARTITOR_LIBRARY": d}):
                    cli_bars.cmd_bars(argparse.Namespace(id="2026-008", build=False))
            finally:
                console._UI.update(ui)
            return seen, pt.load_item(item).get("bar_rules") or {}, out.getvalue()

    def test_a_confirmed_barline_is_not_weak_and_not_offered(self):
        rules = {"bars_real": ["p1.s1:3/4"]}
        eff = bars.effective_systems(self.systems(), rules)
        self.assertEqual(eff[0]["weak"], [0])
        m = pt.bar_mismatches(eff, rules)[0]
        self.assertEqual(m["short"], -2)                      # the numbers still differ
        self.assertEqual(bars.doubtful_barlines(self.systems(), rules, m), [("p1.s1", 1)])
        self.assertEqual(self.systems()[0]["weak"], [0, 2])   # the detection stays as detected

    def test_it_keeps_its_barline_through_other_edits(self):
        rules = {"bars_real": ["p1.s1:3/4"], "bar_edits": ["p1.s1:j1/4"]}
        self.assertEqual(bars.effective_systems(self.systems(), rules)[0]["weak"], [])
        e = self.systems()[0]
        self.assertEqual(bars.barline_now(e, [pt.parse_bar_edit("p1.s1:j1/4")], 2), 1)
        self.assertIsNone(bars.barline_now(e, [pt.parse_bar_edit("p1.s1:j3/4")], 2))

    def test_another_number_of_detected_bars_drops_it(self):
        rules = {"bars_real": ["p1.s1:3/4", "p1.s1:1/5", "p9.s9:1/4"]}
        self.assertEqual(bars.confirmed_barlines(self.systems()[0], rules), [2])
        self.assertEqual(bars.stale_reals(self.systems(), rules), ["p1.s1:1/5", "p9.s9:1/4"])

    def test_the_menu_confirms_and_saves(self):
        seen, rules, out = self.menu(["r 1:3", ""])
        self.assertEqual(rules["bars_real"], ["p1.s1:3/4"])
        self.assertNotIn("bar_edits", rules)
        data = seen[1].data
        self.assertEqual([j["cmd"] for j in data["joins"] if j["doubt"]], ["d 1:1"])
        self.assertEqual([(c["cmd"], c["left"], c["right"]) for c in data["confirmed"]], [("r 1:3", "3", "4")])
        self.assertEqual([j.get("real") for j in seen[0].data["joins"] if j["doubt"]], ["r 1:1", "r 1:3"])
        self.assertIn("barline confirmed", seen[1].context)

    def test_the_same_command_makes_it_doubtful_again(self):
        _, rules, out = self.menu(["r 1:3", ""], {"bars_real": ["p1.s1:3/4"]})
        self.assertNotIn("bars_real", rules)

    def test_only_a_doubtful_barline_can_be_confirmed(self):
        _, rules, out = self.menu(["r 1:2", "r 1:9", ""])
        self.assertNotIn("bars_real", rules)
        self.assertIn("no doubtful barline after bar 2", out)

    def test_the_menu_help_names_the_command(self):
        self.assertIn("r N:I      the ? after bar I is real", cli_bars.BARS_HELP)
        self.assertIn("r N:I the barline after bar I", cli_bars.BARS_NOTES)

    def test_the_item_menu_names_the_staff_size_and_the_cues_apart(self):
        labels = dict(cli_main.ITEM_MENU_CHOICES)
        self.assertEqual((labels["e"], labels["c"], labels["u"]),
                         ("larger staff size", "smaller staff size", "cues: another voice above a rest"))

    def test_a_score_without_any_stroke_offers_no_doubtful_barline(self):
        sy = [{"id": f"p1.s{i}", "bars": 4, "weak": [0, 1, 2]} for i in range(1, 4)]
        pt.renumber({"systems": sy})
        data = cli_bars.menu_data(sy, sy, {}, [], cli_bars._proof_base({"systems": sy}, {}), False)
        self.assertEqual([j for j in data["joins"] if j["doubt"]], [])


class TestBarEvidence(unittest.TestCase):
    """Option D (0.45.0): the bar questions have a default only where the count proves it."""

    def systems(self, weak=(0, 2), printed=3, bars_real=None):
        return [{"id": "p1.s1", "bars": 4, "widths": [20.0] * 4, "restart": True, "weak": list(weak),
                 "anchors": [[0, 1]]},
                {"id": "p1.s2", "bars": 4, "widths": [20.0] * 4, "anchors": [[0, printed]], "weak": []}]

    def ev(self, sy, rules=None, skip=frozenset()):
        rules = rules or {}
        m = pt.bar_mismatches(bars.effective_systems(sy, rules), rules)[0]
        return bars.bar_evidence(sy, rules, m, skip)

    def test_a_remove_is_proven_when_the_doubtful_barlines_match_the_bars_too_many(self):
        ev = self.ev(self.systems())                      # 2 too many, 2 doubtful
        self.assertEqual((ev["excess"], ev["doubtful"], ev["remove"], ev["keep"]), (2, 2, True, False))
        self.assertIn("without them the count equals the printed number", ev["why"])

    def test_more_doubtful_barlines_than_bars_too_many_prove_nothing(self):
        ev = self.ev(self.systems(printed=4))             # 1 too many, 2 doubtful: one is real
        self.assertEqual((ev["excess"], ev["open"], ev["remove"], ev["keep"]), (1, 2, False, False))
        self.assertIn("does not tell which is false", ev["why"])

    def test_a_kept_barline_leaves_the_other_one_proven(self):
        ev = self.ev(self.systems(printed=4), skip={("p1.s1", 3)})
        self.assertEqual((ev["open"], ev["remove"], ev["keep"]), (1, True, False))

    def test_fewer_doubtful_barlines_than_bars_too_many_prove_nothing(self):
        ev = self.ev(self.systems(weak=(0,), printed=2))  # 3 too many, 1 doubtful
        self.assertEqual((ev["excess"], ev["open"], ev["remove"]), (3, 1, False))
        self.assertIn("does not prove this one false", ev["why"])

    def test_a_printed_number_without_a_doubtful_barline_before_it_is_kept(self):
        ev = self.ev(self.systems(weak=()))
        self.assertEqual((ev["doubtful"], ev["remove"], ev["keep"]), (0, False, True))

    def test_a_printed_number_with_a_kept_doubtful_barline_before_it_is_not(self):
        sy = self.systems()
        ev = self.ev(sy, skip={("p1.s1", 3), ("p1.s1", 1)})
        self.assertEqual((ev["doubtful"], ev["open"], ev["remove"], ev["keep"]), (2, 0, False, False))
        self.assertIn("would hide a false barline", ev["why"])

    def test_a_confirmed_barline_is_no_doubt(self):
        ev = self.ev(self.systems(weak=(2,)), {"bars_real": ["p1.s1:3/4"]})
        self.assertEqual((ev["doubtful"], ev["keep"]), (0, True))

    def test_missing_bars_prove_neither(self):
        sy = self.systems(weak=(), printed=7)
        ev = self.ev(sy)
        self.assertEqual((ev["missing"], ev["remove"], ev["keep"]), (2, False, False))

    def test_a_mismatch_at_the_first_system_of_a_movement_has_evidence(self):
        sy = [{"id": "p1.s1", "bars": 4, "anchors": [], "weak": [1]},   # printed 0: an upbeat
              {"id": "p1.s2", "bars": 4, "anchors": [[0, 4]], "weak": []}]
        m = pt.bar_mismatches(sy, {})[0]
        self.assertEqual((m["id"], m["span"], m["short"]), ("p1.s1", [], -1))
        ev = bars.bar_evidence(sy, {}, m)                 # empty span: the stretch is the line of m
        self.assertEqual((ev["excess"], ev["doubtful"], ev["keep"]), (1, 0, True))

    def test_a_settled_place_needs_no_answer(self):
        sy = self.systems()
        m = pt.bar_mismatches(sy, {})[0]
        ev = bars.bar_evidence(sy, {"bar_edits": ["p1.s1:j3/4", "p1.s1:j1/4"]}, m)
        self.assertEqual((ev["excess"], ev["remove"], ev["keep"]), (0, False, False))

    def test_a_false_barline_before_a_printed_number_in_its_line_counts(self):
        sy = self.systems()                               # 2 too many: weak 0 and 2 of p1.s1 ...
        sy[1]["anchors"], sy[1]["weak"] = [[2, 5]], [0]   # ... and weak 0 of p1.s2, before its "5"
        m = pt.bar_mismatches(sy, {})[0]
        self.assertEqual(m["id"], "p1.s2")
        ev = bars.bar_evidence(sy, {}, m, at=("p1.s1", 3))
        self.assertEqual((ev["excess"], ev["doubtful"], ev["remove"]), (2, 3, False))

    def test_a_barline_before_the_first_printed_number_is_outside(self):
        sy = self.systems()
        sy[0]["anchors"] = [[2, 3]]                       # p1.s1 prints 3 at its bar 3
        sy[1]["anchors"] = [[0, 4]]                       # 1 too many after it
        rules = {}
        m = pt.bar_mismatches(sy, rules)[0]
        ev = bars.bar_evidence(sy, rules, m, at=("p1.s1", 1))
        self.assertEqual((ev["excess"], ev["doubtful"], ev["remove"]), (1, 1, False))
        self.assertIn("outside the bars", ev["why"])
        self.assertTrue(bars.bar_evidence(sy, rules, m, at=("p1.s1", 3))["remove"])

    def test_a_short_bar_after_a_repeat_left_as_a_bar_proves_nothing(self):
        rules = {"answered": ["p1.s1:2"], "split": []}
        ev = self.ev(self.systems(), rules)
        self.assertEqual((ev["remove"], ev["keep"]), (False, False))
        self.assertIn("short bar after a repeat", ev["why"])
        self.assertTrue(self.ev(self.systems(), {"answered": ["p1.s1"]})["remove"])    # a pickup answer

    def ask_all(self, sy, answer):
        seen = []
        with tempfile.TemporaryDirectory() as d:
            item = Path(d, "2026-009-x")
            item.mkdir()
            pt.save_item(item, {"id": "2026-009", "slug": "x", "parts": ["A"], "systems": sy})
            ui = dict(console._UI)
            console._UI["ask"] = lambda q: seen.append(q) or answer(q)
            out = io.StringIO()
            try:
                with contextlib.redirect_stdout(out):
                    cli_bars.confirm_bar_mismatches(item)
            finally:
                console._UI.update(ui)
            return seen, pt.load_item(item).get("bar_rules") or {}, out.getvalue()

    def test_accepting_every_default_removes_the_proven_barlines(self):
        seen, rules, _ = self.ask_all(self.systems(), lambda q: "")
        self.assertEqual([q.default for q in seen], ["y", "y"])
        self.assertEqual(rules["bar_edits"], ["p1.s1:j3/4", "p1.s1:j1/4"])

    def test_an_unproven_remove_has_no_default_and_enter_asks_again(self):
        answers = iter(["", "n", ""])                     # Enter, then no; the other one is proven
        seen, rules, out = self.ask_all(self.systems(printed=4), lambda q: next(answers))
        self.assertEqual([(q.key, q.default) for q in seen],
                         [("bars.remove_barline", ""), ("bars.remove_barline", ""),
                          ("bars.remove_barline", "y")])
        self.assertTrue(seen[0].prompt.endswith("[y/n]"))
        self.assertEqual(seen[0].data["count"]["proves"], "")
        self.assertIn("No default here: type y or n.", out)
        self.assertEqual(rules["bar_edits"], ["p1.s1:j1/4"])

    def test_a_no_to_each_doubtful_barline_leaves_the_keep_question_without_default(self):
        answers = iter(["n", "n", ""])                     # both kept: the keep question has no default
        seen, rules, _ = self.ask_all(self.systems(), lambda q: next(answers, "y"))
        keep = [q for q in seen if q.key == "bars.keep_printed"]
        self.assertEqual([q.default for q in keep], ["", ""])          # Enter asked again
        self.assertEqual(keep[0].data["count"]["doubtful"], 2)
        self.assertEqual(rules["bars_ack"], ["p1.s2:5:3"])

    def test_yes_without_a_default(self):
        seen = []
        replies = iter(["", "maybe", "N"])
        ui = dict(console._UI)
        console._UI["ask"] = lambda q: seen.append(q) or next(replies)
        try:
            with contextlib.redirect_stdout(io.StringIO()) as out:
                self.assertFalse(console.yes("go?", None, why="the reason"))
        finally:
            console._UI.update(ui)
        self.assertEqual([q.default for q in seen], ["", "", ""])
        self.assertEqual(out.getvalue().count("type y or n. The reason."), 2)


@needs_deps
class TestUnstrokedScore(unittest.TestCase):
    """No barline of a score has a stroke between the staves: none is marked."""

    def systems(self, n=3, weak=(0, 1, 2)):
        return [{"id": f"p1.s{i + 1}", "bars": 4, "weak": list(weak)} for i in range(n)]

    def test_all_weak(self):
        self.assertTrue(pt.unstroked_score(self.systems()))

    def test_one_stroked_barline_keeps_the_marks(self):
        sy = self.systems()
        sy[1]["weak"] = [0, 2]
        self.assertFalse(pt.unstroked_score(sy))

    def test_too_few_barlines_to_tell(self):
        self.assertFalse(pt.unstroked_score(self.systems(n=2)))
        self.assertFalse(pt.unstroked_score([]))


@needs_deps
class TestMissedBarlines(unittest.TestCase):
    """A printed bar number that is ahead of the count shows missed barlines."""

    def systems(self, maybe_a=((3, 32),), maybe_b=()):
        return [{"id": "p1.s1", "bars": 4, "widths": [20.0] * 4, "restart": True},
                {"id": "p1.s2", "bars": 6, "widths": [20.0] * 6, "anchors": [[0, 5]],
                 "maybe": [list(x) for x in maybe_a]},
                {"id": "p2.s1", "bars": 5, "anchors": [[0, 12]],
                 "maybe": [list(x) for x in maybe_b]}]

    def test_mismatch_says_how_many_are_short_and_where(self):
        m = pt.bar_mismatches(self.systems(), {})[0]
        self.assertEqual((m["id"], m["short"], m["span"]), ("p2.s1", 1, ["p1.s2"]))

    def test_exact_count_is_recovered(self):
        found = pt.recover_barlines(self.systems(), {})
        self.assertEqual([f[2] for f in found], [["p1.s2:a3@32/6"]])
        rules = {"bar_edits": found[0][2]}
        self.assertEqual(pt.bar_mismatches(pt.effective_systems(self.systems(), rules), rules), [])

    def test_earlier_keep_answer_does_not_stop_the_search(self):
        self.assertTrue(pt.recover_barlines(self.systems(), {"bars_ack": ["p2.s1:11:12"]}))

    def test_other_counts_are_left_to_the_operator(self):
        self.assertEqual(pt.recover_barlines(self.systems(maybe_a=()), {}), [])
        two = self.systems(maybe_a=((2, 40), (3, 32)))
        self.assertEqual(pt.recover_barlines(two, {}), [])
        m = pt.bar_mismatches(two, {})[0]
        self.assertEqual(len(pt.possible_barlines(two, {}, m)), 2)

    def test_no_search_where_the_count_is_right(self):
        sy = self.systems(maybe_b=((2, 50),))
        sy[2]["anchors"] = [[0, 11]]
        self.assertEqual(pt.recover_barlines(sy, {}), [])

    def test_an_edited_line_is_left_alone(self):
        rules = {"bar_edits": ["p1.s2:a1@50/6", "p1.s2:j1/6"]}
        self.assertEqual(pt.recover_barlines(self.systems(), rules), [])

    def test_two_places_in_one_bar(self):
        edits = pt.barline_edits([{"id": "p1.s1", "bars": 3}],
                                 [("p1.s1", 2, 25), ("p1.s1", 2, 75)])
        self.assertEqual(edits, ["p1.s1:a2@75/3", "p1.s1:a2@33/3"])
        bl, *_ = pt.edit_barlines([pt.parse_bar_edit(t) for t in edits], [100, 500, 600], 0)
        for got, want in zip(bl, [100, 200, 400, 500, 600], strict=True):
            self.assertAlmostEqual(got, want, delta=1)     # whole percents

    def test_add_after_the_last_barline(self):
        e = {"id": "p8.s1", "bars": 2, "widths": [20.0, 20.0], "tail": 10.0}
        ed = [pt.parse_bar_edit("p8.s1:a3@80/2")]
        out, notes = pt.edit_bars(e, ed)
        self.assertEqual((out["bars"], out["widths"], out["tail"], notes),
                         (3, [20.0, 20.0, 8.0], 2.0, []))
        bl, *_ = pt.edit_barlines(ed, [100, 200], 0, x1=300)
        self.assertEqual(bl, [100, 200, 280])
        del e["tail"]                              # no room: refused
        out, notes = pt.edit_bars(e, ed)
        self.assertEqual((out["bars"], len(notes)), (2, 1))

    def test_stale_edits(self):
        rules = {"bar_edits": ["p1.s2:a3@32/6", "p1.s2:a3@32/5", "p9.s9:j1/3"]}
        self.assertEqual(pt.stale_edits(self.systems(), rules), ["p1.s2:a3@32/5", "p9.s9:j1/3"])

    @staticmethod
    def split_score(false_barline=True, printed=10):
        """One movement: p1.s1 bars 1-4 (printed 1); p1.s2 bars 5-8, with a false barline (5
        bars counted, the third barline weak); p1.s3: bar 9 split around a repeat (bar
        indexes 0 and 1), then 10 (printed at index 2) and 11."""
        return [{"id": "p1.s1", "bars": 4, "anchors": [[0, 1]], "restart": True},
                {"id": "p1.s2", "bars": 5 if false_barline else 4, "weak": [2] if false_barline else []},
                {"id": "p1.s3", "bars": 4, "anchors": [[2, printed]]}]

    def test_a_false_barline_before_a_split_bar_is_found(self):
        """0.59.0 (P-615): the check counts the split bar as the build does and no longer stops at
        the split system; before, this false barline was never asked."""
        rules = {"split": ["p1.s3:1"]}
        ms = pt.bar_mismatches(self.split_score(), rules)
        self.assertEqual([(m["id"], m["short"], m["counted"], m["printed"]) for m in ms],
                         [("p1.s3", -1, 10, 9)])
        self.assertEqual(ms[0]["span"], ["p1.s1", "p1.s2"])
        self.assertEqual(pt.doubtful_barlines(self.split_score(), rules, ms[0]), [("p1.s2", 3)])

    def test_a_split_bar_alone_is_no_difference(self):
        self.assertEqual(pt.bar_mismatches(self.split_score(false_barline=False), {"split": ["p1.s3:1"]}), [])

    def test_printed_numbers_that_count_the_halves_are_compared_with_the_plain_count(self):
        sy = self.split_score(false_barline=False, printed=11)
        self.assertTrue(pt.printed_counts_halves(sy, {"split": ["p1.s3:1"]}))
        self.assertEqual(pt.bar_mismatches(sy, {"split": ["p1.s3:1"]}), [])
        self.assertFalse(pt.printed_counts_halves(self.split_score(false_barline=False), {"split": ["p1.s3:1"]}))

    def test_a_tie_of_the_printed_numbers_takes_the_halves_as_one_bar(self):
        """0.59.0: no printed number after the split fits either count (a false barline before
        it): the build numbers as the check counts, the split bar as one bar."""
        sy, rules = self.split_score(), {"split": ["p1.s3:1"]}
        starts, _, scheme = pt.number_bars(sy, rules)
        self.assertEqual((scheme, starts[2]), ("standard", 9))     # before: naive, 8
        self.assertFalse(pt.printed_counts_halves(sy, rules))
        starts, _, scheme = pt.number_bars(sy, {})                  # no split: not this rule
        self.assertEqual(scheme, "none")

    def test_without_a_split_the_check_is_as_before(self):
        ms = pt.bar_mismatches(self.split_score(printed=11), {})
        self.assertEqual([(m["id"], m["short"], m["counted"], m["printed"]) for m in ms],
                         [("p1.s3", -1, 10, 9)])
        self.assertEqual(pt.split_offsets(self.split_score(), [0, 1, 2], {"p1.s3:1"}),
                         [0] * 10 + [1] * 3)

    def test_the_bars_menu_names_an_added_barline(self):
        with tempfile.TemporaryDirectory() as d:
            share = Path(d, "share")
            (share / "inbox").mkdir(parents=True)
            item = share / "library" / f"{time.localtime().tm_year}-004-x"
            item.mkdir(parents=True)
            sy = bach_like()
            for e in sy:
                e["map"] = ["?"]
            a, b = (f"{sy[i]['id']}:a1@50/{sy[i]['bars']}" for i in (0, 1))
            pt.save_item(item, {"id": f"{time.localtime().tm_year}-004", "slug": "x",
                                "systems": sy, "bar_rules": {
                                    "pickup": [], "split": [], "fix": {},
                                    "bar_edits": [a, b], "bars_found": [a]}})
            env = dict(os.environ, PARTITOR_ALLOW_ROOT="1", PARTITOR_LIBRARY=str(share))
            r = subprocess.run([sys.executable, SRC, "bars", "4"], input="u 1\n\n",
                               capture_output=True, text=True, env=env, timeout=120)
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
            self.assertEqual(r.stdout.count("(barline added from printed numbers)"), 1)
            self.assertIn("(bars edited", r.stdout)
            rules = pt.load_item(item)["bar_rules"]
            self.assertEqual(rules["bar_edits"], [b])
            self.assertNotIn("bars_found", rules)          # undone: no longer listed

    def ask_item(self, answers, systems):
        with tempfile.TemporaryDirectory() as d:
            item = Path(d)
            pt.save_item(item, {"id": "2026-001", "slug": "x", "systems": systems,
                                "bar_rules": {}, "bar_rules_status": "confirmed"})
            it, prompts = iter(answers), []
            real = builtins.input
            builtins.input = lambda prompt="": (prompts.append(prompt), next(it))[1]
            try:
                with open(os.devnull, "w") as dn, contextlib.redirect_stdout(dn):
                    pt.confirm_bar_rules(item)
            finally:
                builtins.input = real
            return pt.load_item(item)["bar_rules"], prompts

    def test_the_uncertain_barline_hint_works_as_typed(self):
        with tempfile.TemporaryDirectory() as d:
            share = Path(d, "share")
            (share / "inbox").mkdir(parents=True)
            item = share / "library" / f"{time.localtime().tm_year}-004-x"
            item.mkdir(parents=True)
            sy = self.systems()
            for e in sy:
                e["map"] = ["?"]
            pt.save_item(item, {"id": f"{time.localtime().tm_year}-004", "slug": "x",
                                "systems": sy, "bar_rules": {}})
            env = dict(os.environ, PARTITOR_ALLOW_ROOT="1", PARTITOR_LIBRARY=str(share))
            r = subprocess.run([sys.executable, SRC, "bars", "4"], input="a 2:3 32\n\n",
                               capture_output=True, text=True, env=env, timeout=120)
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
            self.assertIn("uncertain barline in p1.s2: a 2:3 32", r.stdout)
            self.assertEqual(pt.load_item(item)["bar_rules"]["bar_edits"], ["p1.s2:a3@32/6"])

    def test_an_open_mismatch_names_the_delete_and_add_keys(self):
        with tempfile.TemporaryDirectory() as d:
            item = Path(d)
            pt.save_item(item, {"id": "2026-001", "slug": "x", "systems": self.systems(maybe_a=()),
                                "bar_rules": {}, "bar_rules_status": "confirmed"})
            real, buf = builtins.input, io.StringIO()
            builtins.input = lambda prompt="": "n"
            try:
                with contextlib.redirect_stdout(buf):
                    pt.confirm_bar_rules(item)
            finally:
                builtins.input = real
            self.assertIn("partitor bars: d delete, a add", buf.getvalue())

    def test_prompt_offers_each_uncertain_barline_first(self):
        rules, prompts = self.ask_item(["n", "y"], self.systems(maybe_a=((2, 40), (3, 32))))
        self.assertEqual(rules["bar_edits"], ["p1.s2:a3@32/6"])
        self.assertNotIn("bars_ack", rules)
        self.assertEqual(len(prompts), 2)
        self.assertIn("uncertain barline", prompts[0])

    def test_prompt_does_not_keep_by_default_when_bars_are_missing(self):
        rules, prompts = self.ask_item(["", "n"], self.systems(maybe_a=()))   # Enter asks again
        self.assertNotIn("bars_ack", rules)
        self.assertIn("[y/n]", prompts[0])
        self.assertEqual(len(prompts), 2)
