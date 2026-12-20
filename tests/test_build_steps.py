# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Nathan Wilkes
"""Tests for the steps that `build.cmd_detect` calls (T5 split): input record to output record.

    venv/bin/python3 -m unittest -v tests/test_build_steps.py
"""
import argparse
import os
import sys
import tempfile
import unittest
from pathlib import Path

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import support  # noqa: E402,F401  (puts lib/ on the path)

from partitor import analysis, build  # noqa: E402


class ReadLayout(unittest.TestCase):
    def test_absent_and_bad_yaml_give_empty(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "layout.yaml"
            self.assertEqual(analysis.read_layout(p), {})
            p.write_text("a: [unclosed\n", encoding="utf-8")
            self.assertEqual(analysis.read_layout(p), {})

    def test_reads_a_mapping(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "layout.yaml"
            p.write_text("title: T\n", encoding="utf-8")
            self.assertEqual(analysis.read_layout(p), {"title": "T"})


class EntryFields(unittest.TestCase):
    def test_copies_only_values(self):
        entries = [{"id": "p1.s1"}, {"id": "p1.s2"}]
        recs = [{"nbars": 4, "widths": [1, 2], "weak": [1.0], "tail": 5, "steps": [[0, 0]],
                 "restart": True, "page": 0, "geom": {"y": 1}, "doubles": ["x"]},
                {"nbars": 2, "tail": 2, "steps": [[], []], "ext": [[]]}]
        analysis.entry_fields(entries, recs, [1, 5])
        a, b = entries
        self.assertEqual((a["bar"], a["bars"], a["weak"], a["tail"]), (1, 4, [1], 5.0))
        self.assertEqual(a["geom"], {"page": 1, "y": 1})
        self.assertTrue(a["restart"])
        self.assertEqual(a["doubles"], ["x"])
        self.assertEqual(b, {"id": "p1.s2", "bar": 5, "bars": 2, "widths": []})


class LayoutRecord(unittest.TestCase):
    def test_record_keys_and_ledger(self):
        with tempfile.TemporaryDirectory() as d:
            pdf = Path(d) / "s.pdf"
            pdf.write_bytes(b"x")
            a = argparse.Namespace(dpi=200, title="", subtitle="", composer="C", page_header_sp=0)
            recs = [{"ledger": [1, 2]}, {"ledger": [3, 4]}]
            lay = analysis.layout_record(pdf, a, [0, 2], ["T"], [], ["A"], {}, "proposed",
                                       [], recs, ["1+2"], [], {})
        self.assertEqual((lay["title"], lay["composer"], lay["pages"]), ("T", "C", "1-3"))
        self.assertEqual(lay["ledger"], [4, 6])
        self.assertEqual(lay["system_joins"], ["1+2"])
        self.assertNotIn("system_cuts", lay)


class BuildSteps(unittest.TestCase):
    def test_layout_options_order_and_cli_set(self):
        a = argparse.Namespace(**{k: None for k in analysis.LAYOUT_DEFAULTS})
        a.gap = 7
        lay = {"layout": {"gap_min": 2, "nonsense": 1}}
        opts, cli = analysis.layout_options(lay, a)
        self.assertEqual((opts["gap"], opts["gap_min"], cli), (7, 2, {"gap"}))
        self.assertNotIn("nonsense", opts)

    def test_float_gaps(self):
        o = {"gap": "3", "gap_min": 5, "bar_raise": 1, "bar_size": 2, "max_staff_mm": 9}
        analysis.float_gaps(o)
        self.assertEqual((o["gap"], o["gap_min"], o["bar_size"]), (3.0, 3.0, 2.0))

    def test_system_maps_names_each_fault(self):
        import contextlib
        import io
        lay = {"parts": ["A"], "systems": [
            {"id": "p1.s1", "staves": 2, "map": ["A", "-"]},
            {"id": "p1.s2", "staves": 2, "map": ["A", "?"]},
            {"id": "p1.s3", "staves": 1, "map": ["B"]}]}
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            maps, bad = analysis.system_maps(lay)
        self.assertTrue(bad)
        self.assertEqual(list(maps), ["p1.s1", "p1.s2", "p1.s3"])
        self.assertIn("p1.s2", out.getvalue())
        self.assertIn("'B' is not a part", out.getvalue())

    def test_bar_spans_use_the_next_line_start(self):
        eff = [{"id": "a", "bars": 3, "bar": 1}, {"id": "b", "bars": 2, "bar": 5},
               {"id": "c", "bars": 2, "bar": 7, "restart": True}, {"id": "d", "bars": 4, "bar": 1}]
        self.assertEqual(analysis.bar_spans(eff), {"a": 4, "b": 2, "c": 2, "d": 4})


class BarsMenuSteps(unittest.TestCase):
    """The step functions of cmd_bars (cli_bars): rules and systems in, rules and message out."""

    def rules(self):
        return {"pickup": [], "incipit": [], "split": [], "fix": {}, "bar_edits": [],
                "bars_ack": [], "bars_real": [], "answered": []}

    def test_row_tags(self):
        from partitor import cli_bars
        e = {"id": "p1.s1", "bar_nums": [1, 2], "marks": [[1, "A"]]}
        r = self.rules()
        r["pickup"].append("p1.s1")
        r["split"].append("p1.s1:1")
        tags, bn = cli_bars._row_tags(e, e, r, [e])
        self.assertEqual(bn, [1, 2])
        self.assertEqual(tags, ["pickup", "split bar", "mark A at bar 2"])

    def test_split_toggles_and_refuses(self):
        import contextlib
        import io
        from partitor import cli_bars
        systems = [{"id": "p1.s1", "bars": 3}, {"id": "p1.s2", "bars": 3}]
        r = self.rules()
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            self.assertTrue(cli_bars._op_split("2:2", systems, systems, r))
            self.assertEqual((r["split"], r["answered"]), (["p1.s2:1"], ["p1.s2:1"]))
            self.assertTrue(cli_bars._op_split("2:2", systems, systems, r))
            self.assertEqual(r["split"], [])
            self.assertFalse(cli_bars._op_split("2:9", systems, systems, r))
            self.assertFalse(cli_bars._op_split("1:1", systems, systems, r))
        self.assertIn("split on: 2:2", out.getvalue())

    def test_barline_delete_and_add(self):
        import contextlib
        import io
        from partitor import cli_bars
        systems = [{"id": "p1.s1", "bars": 3}]
        r = self.rules()
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertTrue(cli_bars._op_barline("d", "1:1", systems, systems, r))
            self.assertTrue(cli_bars._op_barline("a", "1:2 40", systems, systems, r))
            self.assertFalse(cli_bars._op_barline("d", "1:3", systems, systems, r))
            self.assertFalse(cli_bars._op_barline("a", "1:1 99", systems, systems, r))
        self.assertEqual(len(r["bar_edits"]), 2)


class PagePasses(unittest.TestCase):
    """Passes taken out of ownership.analyse_page (T5): a record in, the same record changed."""

    def test_footer_discards_drops_ink_that_does_not_reach_the_staff(self):
        import numpy as np
        from partitor import ownership as ow
        owner = np.full((200, 100), ow.OWN_NONE, np.int32)
        owner[150:160, 10:20] = 0          # a blob owned by staff 0, far under it
        owner[110:130, 40:42] = 0          # a stroke that starts right under the staff: kept
        st = type("S", (), {"bottom": 100.0})()
        ow._footer_discards(owner, [st], 5.0)
        self.assertTrue((owner[150:160, 10:20] == ow.D_FOOTER).all())
        self.assertTrue((owner[110:130, 40:42] == 0).all())

    def test_the_passes_exist_and_analyse_page_calls_them(self):
        import inspect
        from partitor import ownership as ow
        src = inspect.getsource(ow.analyse_page)
        for name in ("_footer_discards", "_barline_ends", "_movement_starts",
                     "_system_marks", "_staff_steps"):
            self.assertTrue(callable(getattr(ow, name)), name)
            self.assertIn(name + "(", src)


if __name__ == "__main__":
    unittest.main()
