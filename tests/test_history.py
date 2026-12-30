# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Nathan Wilkes
"""Tests of the history of saved choices (lib/partitor/history.py; DESIGN.md §12.9)."""
import argparse
import contextlib
import copy
import io
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

from support import needs_deps, pt, setUpModule, tearDownModule  # noqa: E402,F401


def score():
    return {"id": "2026-12-0001", "title": "T", "composer": "C", "parts": ["A", "B"],
            "systems": [{"id": "p1.s1", "map": ["A", "B"], "bars": 2},
                        {"id": "p1.s2", "map": ["A", "?"], "bars": 2}],
            "bar_rules": {"pickup": [], "split": [], "fix": {}}, "built": {"date": "x"}}


@needs_deps
class ChangesTest(unittest.TestCase):
    def test_only_choices_count_and_a_map_is_one_change(self):
        a, b = score(), score()
        b["built"] = {"date": "y"}                        # the build, not a choice
        b["ledger"] = [3, 40]                             # the analysis, not a choice (0.63.0)
        self.assertEqual(pt.changes(a, b), [])
        b["title"] = "U"
        b["systems"][1]["map"] = ["A", "B"]
        b["groups"] = {"Low": ["B"]}
        self.assertEqual([(c["key"], c["before"], c["after"]) for c in pt.changes(a, b)],
                         [("title", "T", "U"), ("groups", None, {"Low": ["B"]}),
                          ("map:p1.s2", ["A", "?"], ["A", "B"])])

    def test_every_key_of_a_choice_round_trips(self):
        a = score()
        b = copy.deepcopy(a)
        for k, v in (("title", "U"), ("subtitle", "S"), ("composer_short", "K"), ("parts", ["A", "Bass"]),
                     ("groups", {"G": ["A"]}), ("skip", ["B"]), ("ambitus", {"A": {"range": "C4-C5"}}),
                     ("bar_rules", {"fix": {"p1.s2": 9}}), ("layout", {"gap": 11.0}),
                     ("cues", {"A": ["3=5"]}), ("a_key_of_a_later_release", 1)):
            b[k] = v
        b["systems"][0]["map"] = ["A", "-"]
        entry = {"format": 1, "n": 1, "changes": pt.changes(a, b)}
        back = pt.take_back([entry], 1, b)
        self.assertEqual(back, a)


    def test_a_strike_and_the_ledger_answer_are_taken_back(self):
        # AMB-PICK (0.63.0): history --back takes back a strike (ambitus.<part>.struck) and
        # the answer "use the ranges as read" (ambitus_ledger_ok)
        a = score()
        a["ambitus"] = {"A": {"range": "B3-C5", "from": "auto"}}
        b = copy.deepcopy(a)
        b["ambitus"]["A"].update(range="D4-C5", struck=[["p1.s1", 0, -6, 100]])
        b["ambitus_ledger_ok"] = True
        ch = pt.changes(a, b)
        self.assertEqual([c["key"] for c in ch], ["ambitus", "ambitus_ledger_ok"])
        self.assertEqual(pt.take_back([{"format": 1, "n": 1, "changes": ch}], 1, b), a)
        self.assertIn("ambitus", pt.history_line({"n": 1, "time": "t", "changes": ch}))


@needs_deps
class FileTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.path = Path(self.tmp.name, "x-history.jsonl")

    def tearDown(self):
        self.tmp.cleanup()

    def test_record_appends_numbered_entries_with_a_format(self):
        a, b = score(), score()
        self.assertEqual(pt.record(self.path, a, b, version="0.34.0"), 0)
        self.assertFalse(self.path.exists())
        b["title"] = "U"
        self.assertEqual(pt.record(self.path, a, b, version="0.34.0"), 1)
        c = copy.deepcopy(b)
        c["composer"] = "D"
        self.assertEqual(pt.record(self.path, b, c, "back 1", version="0.34.0"), 2)
        lines = [json.loads(x) for x in self.path.read_text(encoding="utf-8").splitlines()]
        self.assertEqual([(e["format"], e["n"], e["version"]) for e in lines],
                         [(1, 1, "0.34.0"), (1, 2, "0.34.0")])
        self.assertEqual(lines[1]["what"], "back 1")

    def test_a_damaged_line_loses_itself_only(self):
        p = self.path
        for i, title in enumerate(("A", "B\u2028C", "D"), 1):
            self.assertEqual(pt.record(p, {"title": "x"}, {"title": title}), i)
        p.write_bytes(p.read_bytes()[:-9])                        # entry 3 was cut
        self.assertEqual(pt.record(p, {"title": "x"}, {"title": "E"}), 3)
        p.write_bytes(p.read_bytes().replace(b'"A"', b'"\xe9"'))
        self.assertEqual([e["changes"][0]["after"] for e in pt.read_history(p)], ["B\u2028C", "E"])

    def test_a_line_of_another_format_or_broken_is_left_out(self):
        self.path.write_text('{"format": 2, "n": 1}\nnot json\n{"format": 1, "n": 5, "changes": []}\n',
                             encoding="utf-8")
        self.assertEqual([e["n"] for e in pt.read_history(self.path)], [5])
        self.assertEqual(pt.read_history(Path(self.tmp.name, "none.jsonl")), [])

    def test_a_later_change_of_the_same_key_blocks_the_take_back(self):
        a = score()
        b = {**copy.deepcopy(a), "title": "U"}
        c = {**copy.deepcopy(b), "title": "V"}
        pt.record(self.path, a, b)
        pt.record(self.path, b, c)
        with self.assertRaisesRegex(ValueError, r"title changed again after entry 1 \(entry 2\)"):
            pt.take_back(pt.read_history(self.path), 1, c)
        self.assertEqual(pt.take_back(pt.read_history(self.path), 2, c)["title"], "U")
        with self.assertRaisesRegex(ValueError, "no entry 9"):
            pt.take_back(pt.read_history(self.path), 9, c)

    def test_a_join_or_a_split_is_not_taken_back_by_the_history(self):
        """the saved systems changed with the key: `analyse --unjoin` / `--unsplit` take it back, with an analysis"""
        for key, word in (("system_joins", "--unjoin"), ("system_cuts", "--unsplit")):
            with self.subTest(key=key):
                a = score()
                b = {**copy.deepcopy(a), key: ["p1:2"]}
                pt.record(self.path, a, b)
                with self.assertRaisesRegex(ValueError, f"changed the systems.*{word}"):
                    pt.take_back(pt.read_history(self.path)[-1:], pt.read_history(self.path)[-1]["n"], b)

    def test_the_list_names_no_key_of_score_yaml(self):
        a = score()
        b = {**copy.deepcopy(a), "bar_rules": {"fix": {"p1.s2": 9}}, "layout": {"gap": 11.0}}
        b["systems"][1]["map"] = ["A", "B"]
        pt.record(self.path, a, b)
        line = pt.history_line(pt.read_history(self.path)[0])
        self.assertIn("saved: bar numbers, settings, parts of p1.s2", line)
        self.assertNotIn("bar_rules", line)


@needs_deps
class CommandTest(unittest.TestCase):
    """save_item writes the entries; partitor history lists them and takes one back."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.item = Path(self.tmp.name, "2026-12-0001-c-t")
        self.item.mkdir()
        pt.save_item(self.item, score())

    def tearDown(self):
        self.tmp.cleanup()

    def run_history(self, back=None):
        out = io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out), \
                mock_item(self.item):
            rc = pt.cmd_history(argparse.Namespace(id="1", back=back))
        return rc, out.getvalue()

    def test_save_item_records_and_history_takes_back(self):
        hist = pt.item_file(self.item, pt.HISTORY_NAME)
        self.assertFalse(hist.exists())                   # the first save has nothing before it
        d = pt.load_item(self.item)
        d["title"] = "Other"
        pt.save_item(self.item, d)
        self.assertEqual(len(pt.read_history(hist)), 1)
        rc, out = self.run_history()
        self.assertEqual(rc, 0)
        self.assertIn("1  ", out)
        self.assertIn("saved: title", out)
        rc, out = self.run_history(back=1)
        self.assertEqual(rc, 0, out)
        self.assertEqual(pt.load_item(self.item)["title"], "T")
        e = pt.read_history(hist)
        self.assertEqual((len(e), e[-1]["what"]), (2, "back 1"))
        self.assertIn("title", pt.load_item(self.item).get("pending") or [])

    def test_menu_key_z_takes_back_the_last_change_after_a_yes(self):
        d = pt.load_item(self.item)
        d["title"] = "Other"
        pt.save_item(self.item, d)
        from unittest import mock
        out = io.StringIO()
        with contextlib.redirect_stdout(out), mock_item(self.item), \
                mock.patch("partitor.cli_review.yes", return_value=False) as ask:
            pt.take_back_last(self.item)
        self.assertIn("last change:", out.getvalue())
        self.assertEqual(ask.call_args.kwargs["key"], "history.back")
        self.assertEqual(pt.load_item(self.item)["title"], "Other")
        with contextlib.redirect_stdout(io.StringIO()), mock_item(self.item), \
                mock.patch("partitor.cli_review.yes", return_value=True):
            pt.take_back_last(self.item)
        self.assertEqual(pt.load_item(self.item)["title"], "T")

    def test_last_change_is_the_entry_that_key_z_takes_back(self):
        """item.menu sends it as data.change: a page says "Changed" only when it rose (DESIGN.md §12.6)."""
        from unittest import mock
        self.assertEqual(pt.last_change(self.item), 0)                 # no history yet
        d = pt.load_item(self.item)
        d["title"] = "Other"
        pt.save_item(self.item, d)
        self.assertEqual(pt.last_change(self.item), 1)
        d["systems"][1]["map"] = ["A", "B"]
        pt.save_item(self.item, d, "analysis")                        # an analysis is not taken back
        self.assertEqual(pt.last_change(self.item), 1)
        pt.save_item(self.item, pt.load_item(self.item))               # nothing changed: no entry
        self.assertEqual(pt.last_change(self.item), 1)
        with contextlib.redirect_stdout(io.StringIO()), mock_item(self.item), \
                mock.patch("partitor.cli_review.yes", return_value=True):
            pt.take_back_last(self.item)
        self.assertEqual(pt.last_change(self.item), 3)                 # the take-back is a change too

    def test_a_take_back_that_changes_the_number_of_part_names_is_refused(self):
        # refused when a map would then name a part that is not in the part list (0.48.0: a new
        # part saved with its map goes back with it, tests/test_library.py)
        d = pt.load_item(self.item)
        d["parts"] = ["A", "B", "C"]
        pt.save_item(self.item, d)
        d["systems"][0]["map"] = ["A", "C"][:len(d["systems"][0]["map"])]
        pt.save_item(self.item, d)
        with self.assertRaises(SystemExit):
            self.run_history(back=1)
        self.assertEqual(pt.load_item(self.item)["parts"], ["A", "B", "C"])

    def test_a_take_back_of_a_part_that_no_map_uses_is_taken(self):
        d = pt.load_item(self.item)
        d["parts"] = ["A", "B", "C"]
        pt.save_item(self.item, d)
        self.run_history(back=1)
        self.assertEqual(pt.load_item(self.item)["parts"], ["A", "B"])


@contextlib.contextmanager
def mock_item(item):
    from unittest import mock
    with mock.patch("partitor.cli_review._item_or_die", return_value=item), \
            mock.patch("partitor.cli_common._item_or_die", return_value=item):
        yield


if __name__ == "__main__":
    unittest.main()
