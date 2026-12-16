# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Nathan Wilkes
"""Tests of the help registry (lib/partitor/help.json, helptext.py; DESIGN.md §12.8)."""
import argparse
import contextlib
import io
import json
import os
import re
import sys
import unittest
from pathlib import Path

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

from support import needs_deps, pt, setUpModule, tearDownModule  # noqa: E402,F401

ROOT = Path(HERE).parent
HELP_JSON = ROOT / "lib" / "partitor" / "help.json"
# words of score.yaml that the help never names: every fix is made in a menu or on the page
YAML_WORDS = ("score.yaml", "bar_rules", "bars_ack", "bars_real", "bar_edits", "weak", "anchors",
              "map", "pending", "yaml")


class RegistryTest(unittest.TestCase):
    """The data file alone: the website reads it without the engine."""

    def setUp(self):
        self.data = json.loads(HELP_JSON.read_text(encoding="utf-8"))

    def test_the_file_has_a_format_and_every_entry_every_field(self):
        self.assertEqual(self.data["format"], 2)
        self.assertIn("SPDX-License-Identifier", self.data["spdx"])
        self.assertEqual([s["id"] for s in self.data["sections"]], ["general", "problems", "kinds"])
        common = {"section", "kind", "title", "asked", "screens"}
        for k, e in self.data["help"].items():
            with self.subTest(id=k):
                self.assertRegex(k, r"^[a-z]+\.[a-z0-9-]+$")
                self.assertTrue(e["asked"], "every entry has other words for the search")
                if e["kind"] == "problem":
                    self.assertEqual(set(e), common | {"see", "why", "check", "steps"})
                    self.assertEqual(set(e["steps"]), {"cli", "web"})
                    self.assertEqual(e["see"], e["title"])
                    for t in (e["see"], e["why"], e["check"], *e["steps"].values()):
                        self.assertTrue(t.strip() and t.rstrip().endswith("."), t)
                else:
                    self.assertIn(e["kind"], ("faq", "symptom"))
                    web = {"web"} if e["kind"] == "symptom" and "web" in e else set()
                    self.assertEqual(set(e), common | {"answer"} | web)
                    if web:
                        self.assertTrue(e["web"].rstrip().endswith("."), e["web"])
                    self.assertTrue(e["answer"].strip())
                    self.assertNotIn("<!--", e["answer"])

    def test_the_help_names_no_key_of_score_yaml(self):
        text = json.dumps(self.data["help"]).lower()
        for w in YAML_WORDS:
            with self.subTest(word=w):
                self.assertIsNone(re.search(rf"\b{re.escape(w)}\b", text))

    def test_the_operator_doc_holds_the_same_text(self):
        doc = (ROOT / "docs" / "operator" / "advanced.md").read_text(encoding="utf-8")
        sec = doc.split("{#check ", 1)[1].split("\n## ", 1)[0]
        rows = {}
        for ln in sec.splitlines():
            m = re.match(r"^\| `([a-z.]+)` \| (.+) \| (.+) \|$", ln)
            if m:
                rows[m.group(1)] = (m.group(2), m.group(3))
        want = {k: (e["see"], e["steps"]["cli"]) for k, e in self.data["help"].items() if e["kind"] == "problem"}
        self.assertEqual(rows, want)


@needs_deps
class HelpTest(unittest.TestCase):
    def test_every_problem_kind_has_help_and_nothing_else(self):
        self.assertEqual(set(pt.kind_entries()), set(pt.PROBLEM_KINDS))
        self.assertGreater(len(pt.help_entries()), len(pt.PROBLEM_KINDS))   # the questions too

    def test_help_lines_of_a_question(self):
        lines = pt.help_lines("general.licence")
        self.assertEqual(lines[0], "What licence does partitor use?")
        self.assertEqual(len(lines), 4)                     # the title and three paragraphs
        self.assertTrue(lines[1].startswith("partitor is licensed under the AGPL"))

    def test_partitor_help_lists_only_the_kinds(self):
        rc, out = self.run_help()
        self.assertNotIn("general.licence", out)

    def test_help_lines(self):
        lines = pt.help_lines("bars.kept")
        self.assertEqual(len(lines), 4)
        self.assertTrue(lines[1].startswith("Why: ") and lines[3].startswith("Do: Press `b`."))
        self.assertIn("Choose Bar numbers.", pt.help_lines("bars.kept", "web")[3])
        self.assertEqual(pt.help_lines("no.such"), [])

    def test_help_lines_of_a_symptom_for_each_ui(self):
        """A symptom with web steps: the terminal gets the answer (its keys), a page the web steps."""
        cli, web = pt.help_lines("part.cue"), pt.help_lines("part.cue", "web")
        self.assertEqual(cli[0], web[0])
        self.assertIn("press <kbd>u</kbd>", cli[1])
        self.assertEqual(web[1:], [pt.help_entries()["part.cue"]["web"]])
        self.assertEqual(pt.help_lines("part.rests", "web"), pt.help_lines("part.rests"))   # no web steps

    def run_help(self, kind=None):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            rc = pt.cmd_help(argparse.Namespace(kind=kind))
        return rc, out.getvalue()

    def test_partitor_help_lists_the_kinds_and_prints_one(self):
        rc, out = self.run_help()
        self.assertEqual(rc, 0)
        for k in pt.PROBLEM_KINDS:
            self.assertIn(k, out)
        rc, out = self.run_help("clef.odd")
        self.assertEqual(rc, 0)
        self.assertIn("Check: The clef of that staff in the score.", out)

    def test_an_unknown_kind_stops_with_the_list_command(self):
        out = io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out), \
                self.assertRaises(SystemExit):
            pt.cmd_help(argparse.Namespace(kind="bars.nothing"))
        self.assertIn("partitor help", out.getvalue())

    def test_the_problem_report_says_what_to_do_once_per_kind(self):
        probs = [{"kind": "bars.doubtful", "severity": "harm", "text": "a.", "fixes": []},
                 {"kind": "bars.doubtful", "severity": "harm", "text": "b.", "fixes": []}]
        out = pt.problem_report(probs)
        self.assertIn("  What to do:", out)
        self.assertEqual(sum(ln.startswith("  bars.doubtful: ") for ln in out), 1)
        self.assertEqual(pt.problem_report([]), ["  no open problems"])

    def test_menu_key_o_shows_the_problems(self):
        out = io.StringIO()
        data = {"id": "2026-12-0001", "parts": ["A", "Staff 2"], "systems": []}
        with contextlib.redirect_stdout(out):
            pt.show_problems(Path("2026-12-0001-x"), data)
        self.assertIn("Problems: 2026-12-0001-x (look 1)", out.getvalue())
        self.assertIn("parts.name: Press `p`", out.getvalue())
        text = out.getvalue()                           # the steps of the work, above the list (UX4)
        self.assertIn("  Parts: 1 open", text)
        self.assertLess(text.index("Check the parts: not yet"), text.index("parts.name"))
        self.assertIn(("o", "open problems"), pt.ITEM_MENU_CHOICES)


if __name__ == "__main__":
    unittest.main()
