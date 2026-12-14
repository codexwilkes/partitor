# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Nathan Wilkes
"""Tempo marks, final and double barlines, the parts of a movement and page numbers above the
first staff: analysis, record and parts.

    venv/bin/python3 -m unittest -v tests/test_marks.py
"""
import argparse
import contextlib
import io
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

from support import SP, make_score_pdf, needs_deps, pt, setUpModule, tearDownModule  # noqa: E402,F401

X1 = 560        # the right end of the staves of make_score_pdf


def closing(page, tops, kind):
    """Make the last barline of system 1 (staves tops[:3]) a double or a final barline."""
    for t in tops[:3]:
        x, width = (X1 - 3.5, 0.8) if kind == "double" else (X1 - 4.5, 0.8)
        page.draw_line((x, t), (x, t + 4 * SP), width=width)
        if kind == "final":
            page.draw_line((X1 - 1.2, t), (X1 - 1.2, t + 4 * SP), width=2.4)


@needs_deps
class SectionTest(unittest.TestCase):
    """section_breaks and section_cuts: records only."""

    def rec(self, sid, **kw):
        return {"id": sid, "bars": 3, **kw}

    def breaks(self, a, b):
        from partitor.bars import section_breaks
        return section_breaks([self.rec("p1.s1", **a), self.rec("p1.s2", **b)])

    def test_only_a_final_barline_and_a_mark_start_a_movement(self):
        mark = {"tempo": [{"bar": 0}]}
        self.assertEqual(self.breaks({"finals": [2]}, mark), ({"p1.s2"}, {"p1.s1": "final"}))
        self.assertEqual(self.breaks({"doubles": [2]}, mark), (set(), {"p1.s1": "double"}))
        self.assertEqual(self.breaks({"finals": [2]}, {}), (set(), {}))          # no mark
        self.assertEqual(self.breaks({}, mark), (set(), {}))                     # no barline
        self.assertEqual(self.breaks({"finals": [1]}, mark), (set(), {}))        # not at the end
        self.assertEqual(self.breaks({"finals": [2]}, {"tempo": [{"bar": 1}]}), (set(), {}))

    def test_inside_a_system(self):
        from partitor.bars import section_cuts
        rec = {"finals": [0], "doubles": [1, 2], "tempo": [{"bar": 1}, {"bar": 2}]}
        self.assertEqual(section_cuts(rec, 3), [(0, "final"), (1, "double")])
        self.assertEqual(section_cuts({"finals": [0]}, 3), [])

    def test_a_rest_is_cut_at_the_new_part(self):
        from partitor.build import rest_runs
        runs = rest_runs(5, 10, False, None, [], [], [(1, "final"), (2, "double")], "double")
        self.assertEqual([(r.bars, r.first, r.movement, r.final) for r in runs],
                         [(2, 10, False, "final"), (1, 12, True, "double"), (2, 13, False, "double")])

    def test_rest_bars_are_not_merged_across(self):
        from partitor.lines import _runs_of
        self.assertEqual(_runs_of([True] * 5), [(0, 4)])
        self.assertEqual(_runs_of([True] * 5, [(1, "double")]), [(0, 1), (2, 4)])


@needs_deps
class EndBarlineTest(unittest.TestCase):
    def kinds(self, kind):
        import pymupdf
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "s.pdf")
            make_score_pdf(path, extra=(lambda p, t: closing(p, t, kind)) if kind else None)
            res = pt.analyse_page(pymupdf.open(path)[0], 0, 200, 0, ocr=False)
        return [sorted({k for _, k in res.ends.get(g[0].system, [])}) for g in res.systems]

    def test_final_double_and_single(self):
        self.assertEqual(self.kinds("final"), [["final"], []])
        self.assertEqual(self.kinds("double"), [["double"], []])
        self.assertEqual(self.kinds(None), [[], []])


@needs_deps
class PartsTest(unittest.TestCase):
    """A two-page score: page numbers on both, "Allegro" over system 2 of page 1, the Tenor
    at rest on page 1."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.share = Path(self.tmp.name)
        for d in ("inbox", "library"):
            (self.share / d).mkdir()
        self.env = mock.patch.dict(os.environ, {"PARTITOR_LIBRARY": str(self.share), "PARTITOR_JOBS": "1"})
        self.env.start()

    def tearDown(self):
        self.env.stop()
        self.tmp.cleanup()

    def score(self, kind):
        import pymupdf

        def page(number, mark):
            def extra(pg, tops):
                pg.insert_text((X1 - 6, tops[0] - 5 * SP), str(number), fontsize=9)
                if mark:
                    if kind != "none":
                        closing(pg, tops, kind)
                    pg.insert_text((112, tops[3] - 9), "Allegro", fontsize=7)
            path = str(self.share / f"{number}.pdf")
            make_score_pdf(path, title="", extra=extra, quiet={(0, 1), (1, 1)} if number == 1 else ())
            return pymupdf.open(path)
        doc = page(1, True)
        doc.insert_pdf(page(2, False))
        doc.save(str(self.share / "inbox" / "two.pdf"))

    def new(self):
        out = io.StringIO()
        with mock.patch("builtins.input", lambda *_: ""), contextlib.redirect_stdout(out), \
                contextlib.redirect_stderr(out):
            pt._engine_step(pt.cmd_new, argparse.Namespace(n="1", jobs=None))
        item = next((self.share / "library").iterdir())
        return item, pt.load_item(item), out.getvalue()

    def rest_bars(self, item):
        """The bar counts of the rest lines of the Tenor part."""
        from partitor.lines import load_lines
        path = next((item / "lines").glob("*Tenor*.lines"))
        return [s.rest_src[2].bars for s in load_lines(path)["strips"] if s.rest_src is not None]

    def test_record_and_parts_with_a_double_barline(self):
        self.score("double")
        item, data, out = self.new()
        first, second = data["systems"][0], data["systems"][1]
        self.assertEqual(first["doubles"], [2], out)
        self.assertEqual([(t["text"], t["bar"]) for t in second["tempo"]], [("Allegro", 0)], out)
        self.assertEqual(len(second["tempo"][0]["box"]), 4)
        self.assertEqual([s["id"] for s in data["systems"] if s.get("head_drop")],
                         ["p1.s1", "p2.s1"], out)
        self.assertEqual(self.rest_bars(item), [3, 3], out)

    def test_without_the_barline_the_rests_join_as_before(self):
        self.score("none")
        item, data, out = self.new()
        self.assertNotIn("doubles", data["systems"][0])
        self.assertEqual(self.rest_bars(item), [6], out)


if __name__ == "__main__":
    unittest.main()
