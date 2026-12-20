# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Nathan Wilkes
"""Tests for the tacet movement (a part with rests only in a movement prints "Tacet"; DESIGN.md §4.2).

Run with the venv interpreter:

    venv/bin/python3 -m unittest -v tests/test_tacet.py
"""
import os
import sys
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(os.path.dirname(HERE), "lib"))

import numpy as np  # noqa: E402

from partitor import checks, tacet  # noqa: E402
from support import flow_line, pt  # noqa: E402

ON = {**pt.LAYOUT_DEFAULTS, "tacet": "auto"}


def music(first=False):
    return flow_line([(70, 44), (110, 60)], [100, 140, 198], key=True, first=first)


def rests(first=False, n=3):
    """a line whose bars all pass the rest test (the test itself is lines.rest_only_bars)."""
    return flow_line([], [100, 140, 198][:n], key=True, first=first)


def only_rests(ok):
    return mock.patch.object(tacet, "rest_only_bars",
                             side_effect=lambda s, pre_x, *a, **k: list(ok(s)))


class TestTacet(unittest.TestCase):
    def test_default_is_off_and_new_pieces_write_auto(self):
        self.assertEqual(pt.LAYOUT_DEFAULTS["tacet"], "off")
        data = {"title": "A", "layout": {}, "parts": ["Canto"]}
        pt.apply_set(data, ["Canto:tacet=auto"])
        self.assertEqual(data["layout"][pt.PART_LAYOUT_KEY]["Canto"], {"tacet": "auto"})
        with self.assertRaises(ValueError):
            pt.apply_set(data, ["Canto:tacet=maybe"])
        self.assertIn("tacet", pt.PART_SET_KEYS)

    def test_key_missing_or_off_keeps_the_lines(self):
        strips = [music(), rests(first=True)]
        with only_rests(lambda s: [s is strips[1]] * len(s.bars_x)):
            for opts in ({**pt.LAYOUT_DEFAULTS}, {**ON, "tacet": "off"}):
                out, nums, n = tacet.apply_tacet(strips, opts)
                self.assertIs(out, strips)
                self.assertEqual((nums, n), ([], 0))

    def test_movement_of_rest_bars_is_tacet(self):
        strips = [music(), rests(first=True), rests()]
        with only_rests(lambda s: [s is not strips[0]] * len(s.bars_x)):
            out, nums, n = tacet.apply_tacet(strips, ON)
        self.assertEqual((nums, n), ([2], 2))
        self.assertEqual(len(out), 2)
        self.assertIs(out[0], strips[0])
        t = out[1]
        self.assertTrue(t.movement)
        self.assertEqual([lb[1] for lb in t.rest_labels], ["Tacet"])
        self.assertIsNone(t.rest_label)
        self.assertTrue(t.rest_src[2].tacet)
        # no staff lines, no barline: the word only
        self.assertFalse(t.img[t.staff_top:t.staff_bottom + 1].any())
        self.assertEqual(pt.rest_box(t, t.rest_labels[0])[5], "Tacet")

    def test_whole_piece_is_one_line(self):
        strips = [rests(), rests(), rests()]
        with only_rests(lambda s: [True] * len(s.bars_x)):
            out, nums, n = tacet.apply_tacet(strips, ON)
        self.assertEqual((len(out), nums, n), (1, [1], 1))

    def test_a_bar_with_a_head_or_a_doubt_is_no_tacet(self):
        strips = [rests(first=True), rests()]
        for ok in ([True, True, False], [False, True, True]):
            with self.subTest(ok=ok), only_rests(lambda s, ok=ok: ok if s is strips[1] else [True] * len(s.bars_x)):
                out, nums, _ = tacet.apply_tacet(strips, ON)
                self.assertIs(out, strips)
                self.assertEqual(nums, [])
        with only_rests(lambda s: []):          # a line that cannot be read: no tacet
            self.assertEqual(tacet.apply_tacet(strips, ON)[1], [])

    def test_a_notehead_read_by_the_analysis_is_no_tacet(self):
        """the rest test passes, but the analysis read a notehead on the staff (systems[].steps): no tacet."""
        strips = [music(), rests(first=True), rests()]
        strips[2].heads = True
        with only_rests(lambda s: [s is not strips[0]] * len(s.bars_x)):
            out, nums, _ = tacet.apply_tacet(strips, ON)
        self.assertIs(out, strips)
        self.assertEqual(nums, [])
        strips[2].heads = False
        with only_rests(lambda s: [s is not strips[0]] * len(s.bars_x)):
            self.assertEqual(tacet.apply_tacet(strips, ON)[1], [2])

    def test_title_of_the_movement_stays(self):
        title = np.zeros((20, 60), bool)
        title[2:18, 5:55] = True
        r = pt.fill_rests([music(), pt.RestRun(5, 1, movement=True, header=(title, 0, 15))], {**pt.LAYOUT_DEFAULTS})
        out, nums, _ = tacet.apply_tacet(r, ON)
        self.assertEqual(nums, [2])
        self.assertEqual(int(out[1].hdr.sum()), int(title.sum()))
        # drawn again at another width: still the word, still no staff
        w = pt.justify(out[1], 600)
        self.assertEqual([lb[1] for lb in w.rest_labels], ["Tacet"])
        self.assertTrue(w.img.shape[1] > out[1].img.shape[1])
        self.assertFalse(w.img[w.staff_top:w.staff_bottom + 1].any())

    def test_a_part_the_source_never_prints_gets_one_tacet_line(self):
        import dataclasses
        m = music(first=True)
        hdr = np.zeros_like(m.img)
        hdr[2:10, 5:55] = True                                         # the movement title above the staff
        tpl = [dataclasses.replace(m, movement=True, hdr=hdr, img=m.img | hdr)]
        parts = {"Flute": tpl, "Tacet part": []}
        out = tacet.whole_piece_tacet("Tacet part", parts, ON)
        self.assertEqual(len(out), 1)
        self.assertEqual([lb[1] for lb in out[0].rest_labels], ["Tacet"])
        self.assertTrue(out[0].movement)
        self.assertFalse(out[0].img[out[0].staff_top:out[0].staff_bottom + 1].any())
        self.assertEqual(tacet.apply_tacet(out, ON)[1], [1])          # the build records it as a tacet
        self.assertIsNone(tacet.whole_piece_tacet("Tacet part", parts, {**ON, "tacet": "off"}))
        self.assertIsNone(tacet.whole_piece_tacet("Tacet part", parts, pt.LAYOUT_DEFAULTS))
        self.assertIsNone(tacet.whole_piece_tacet("Tacet part", {"Tacet part": [pt.RestRun(2, 1)]}, ON))

    def test_problem_part_tacet(self):
        data = {"built": {"parts": [{"part": "Canto", "tacet": [2], "movements": 3},
                                    {"part": "Bass", "tacet": [1], "movements": 1}]}}
        probs = [p for p in checks.problems(data) if p["kind"] == "part.tacet"]
        self.assertEqual([p["id"] for p in probs], ["part.tacet:Canto:2", "part.tacet:Bass:1"])
        self.assertEqual({p["severity"] for p in probs}, {"look"})
        self.assertIn("movement 2", probs[0]["text"])
        self.assertIn("the piece", probs[1]["text"])
        self.assertEqual((probs[0]["fixes"][0]["answer"], probs[0]["fixes"][0]["in"]),
                         ("Canto:tacet=off", "item.set"))


class TestIdleEverywhere(unittest.TestCase):
    """A part with a staff in every system, idle in all of them, gets a part file with the page "Tacet"."""

    def setUp(self):
        import contextlib, io, argparse, tempfile
        from pathlib import Path
        from support import make_score_pdf
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.share = Path(self.tmp.name)
        for d in ("inbox", "library"):
            (self.share / d).mkdir()
        make_score_pdf(str(self.share / "inbox" / "idle.pdf"), systems=2, quiet={(0, 1), (1, 1)})
        env = mock.patch.dict(os.environ, {"PARTITOR_LIBRARY": str(self.share), "PARTITOR_JOBS": "1"})
        env.start()
        self.addCleanup(env.stop)
        self.out = io.StringIO()
        with mock.patch("builtins.input", lambda *_: ""), contextlib.redirect_stdout(self.out), \
                contextlib.redirect_stderr(self.out):
            pt._engine_step(pt.cmd_new, argparse.Namespace(n="1", jobs=None))
        self.item = next((self.share / "library").iterdir())

    def test_the_idle_part_has_a_file_with_the_word_tacet(self):
        data = pt.load_item(self.item)
        rec = {r["part"]: r for r in data["built"]["parts"]}
        self.assertEqual(rec["Tenor"].get("tacet"), [1], self.out.getvalue())
        self.assertNotIn("tacet", rec["Alto"])
        self.assertTrue(list((self.item / "parts").glob("*tenor*.pdf")))
        self.assertNotIn("only rests on these pages", self.out.getvalue())

    def test_with_tacet_off_the_idle_part_has_no_file(self):
        import contextlib, io, argparse
        data = pt.load_item(self.item)
        data["layout"]["tacet"] = "off"
        pt.save_item(self.item, data)
        out = io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
            pt._engine_step(pt.cmd_rebuild, argparse.Namespace(id=data["id"], parts=None, all=False, yes=True, jobs=None))
        self.assertIn("only rests on these pages: no part file", out.getvalue())
        self.assertFalse(list((self.item / "parts").glob("*tenor*.pdf")))


if __name__ == "__main__":
    unittest.main()
