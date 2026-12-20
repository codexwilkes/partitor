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

from partitor import build  # noqa: E402


class ReadLayout(unittest.TestCase):
    def test_absent_and_bad_yaml_give_empty(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "layout.yaml"
            self.assertEqual(build._read_layout(p), {})
            p.write_text("a: [unclosed\n", encoding="utf-8")
            self.assertEqual(build._read_layout(p), {})

    def test_reads_a_mapping(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "layout.yaml"
            p.write_text("title: T\n", encoding="utf-8")
            self.assertEqual(build._read_layout(p), {"title": "T"})


class EntryFields(unittest.TestCase):
    def test_copies_only_values(self):
        entries = [{"id": "p1.s1"}, {"id": "p1.s2"}]
        recs = [{"nbars": 4, "widths": [1, 2], "weak": [1.0], "tail": 5, "steps": [[0, 0]],
                 "restart": True, "page": 0, "geom": {"y": 1}, "doubles": ["x"]},
                {"nbars": 2, "tail": 2, "steps": [[], []], "ext": [[]]}]
        build._entry_fields(entries, recs, [1, 5])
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
            lay = build._layout_record(pdf, a, [0, 2], ["T"], [], ["A"], {}, "proposed",
                                       [], recs, ["1+2"], [], {})
        self.assertEqual((lay["title"], lay["composer"], lay["pages"]), ("T", "C", "1-3"))
        self.assertEqual(lay["ledger"], [4, 6])
        self.assertEqual(lay["system_joins"], ["1+2"])
        self.assertNotIn("system_cuts", lay)


if __name__ == "__main__":
    unittest.main()
