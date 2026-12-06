# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Nathan Wilkes and partitor contributors
"""The help source docs/operator/help/*.md and its export lib/partitor/help.json
(tools/help-export.py; contract in docs/operator/README.md, "help/"). Standard library only."""
from __future__ import annotations

import importlib.util
import json
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TOOL = ROOT / "tools" / "help-export.py"
SRC = ROOT / "docs" / "operator" / "help"
_spec = importlib.util.spec_from_file_location("help_export", TOOL)
help_export = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(help_export)


class ExportTest(unittest.TestCase):
    def test_the_committed_export_is_current(self):
        r = subprocess.run([sys.executable, "-I", str(TOOL), "--check"], capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stderr)

    def test_the_export_is_the_same_twice(self):
        a, err = help_export.build()
        self.assertEqual(err, [])
        self.assertEqual(a, help_export.build()[0])
        self.assertEqual(a, (ROOT / "lib" / "partitor" / "help.json").read_text(encoding="utf-8"))

    def test_sections_and_entries_keep_the_source_order(self):
        data = json.loads(help_export.build()[0])
        self.assertEqual([s["id"] for s in data["sections"]], list(help_export.SECTIONS))
        order = []
        for sec in help_export.SECTIONS:
            order += re.findall(r"^## .+ \{#([^}]+)\}$", (SRC / f"{sec}.md").read_text(encoding="utf-8"), re.M)
        self.assertEqual(list(data["help"]), order)

    def test_the_general_questions_came_with_their_text(self):
        e = json.loads(help_export.build()[0])["help"]["general.browser"]
        self.assertEqual((e["section"], e["kind"]), ("general", "faq"))
        self.assertIn("[app.partitor.ca](https://app.partitor.ca/)", e["answer"])
        self.assertIn("web version", e["asked"])

    def test_a_symptom_answer_is_one_paragraph(self):
        """The guide page shows a symptom in one table cell (tools/build-operator-doc.py)."""
        for k, e in json.loads(help_export.build()[0])["help"].items():
            if e["kind"] == "symptom":
                with self.subTest(id=k):
                    self.assertNotIn("\n\n", e["answer"])


    def test_a_symptom_may_have_web_steps(self):
        h = json.loads(help_export.build()[0])["help"]
        self.assertTrue(h["part.cue"]["web"].startswith("Choose Cues: another voice above a rest"))
        self.assertNotIn("do.web", h["part.cue"]["answer"])
        self.assertNotIn("web", h["part.rests"])
        self.assertNotIn("web", h["general.to-web"])


class ContractTest(unittest.TestCase):
    def setUp(self):
        self._td = tempfile.TemporaryDirectory()
        self.addCleanup(self._td.cleanup)
        self.root = Path(self._td.name)
        shutil.copytree(SRC, self.root / "docs" / "operator" / "help")

    def edit(self, name, old, new):
        p = self.root / "docs" / "operator" / "help" / name
        t = p.read_text(encoding="utf-8")
        self.assertIn(old, t)
        p.write_text(t.replace(old, new, 1), encoding="utf-8")

    def test_contract_violations(self):
        cases = [
            ("bad id", "general.md", "{#general.windows}", "{#Windows}", "general.md:", "lower case"),
            ("same id", "general.md", "{#general.windows}", "{#general.systems}", "general.md:", "given twice"),
            ("same id in two files", "problems.md", "{#part.rests}", "{#general.systems}", "problems.md:1:", "also in"),
            ("no id", "general.md", " {#general.windows}", "", "general.md:", "## Title {#id}"),
            ("image", "general.md", "Yes, as an experimental console", "![x](a.png) Yes, as an experimental console", "general.md:", "no image"),
            ("other host", "general.md", "https://github.com/codexwilkes/partitor/issues", "https://example.com/", "general.md:", "only partitor.ca"),
            ("raw tag", "general.md", "Yes, as an experimental console", "<img src=a> Yes, as an experimental console", "general.md:", "raw HTML"),
            ("no answer", "general.md", "New versions appear", "asked: x\n\n## New versions appear {#general.x}\n\nNew", "general.md:", "no answer"),
            ("field in a question", "general.md", "New versions appear", "why: x.\n\nNew versions appear", "general.md:", "belong to a problem"),
            ("web in a question", "general.md", "New versions appear", "do.web: x.\n\nNew versions appear", "general.md:", "do.web to a problem or a symptom"),
            ("cli in a symptom", "problems.md", "Normal: those bars", "do.cli: x.\n\nNormal: those bars", "problems.md:", "belong to a problem"),
            ("missing field", "kinds.md", "do.web: Choose Part names, give the name, then Save names.", "", "kinds.md:", "missing do.web"),
            ("answer in a problem", "kinds.md", "do.web: Choose Part names, give the name, then Save names.", "do.web: Choose Part names, give the name, then Save names.\n\nMore text.", "kinds.md:", "only why"),
            ("text before", "kinds.md", "<!-- One entry", "Loose text.\n\n<!-- One entry", "kinds.md:", "text before the first entry"),
            ("front key", "problems.md", "kind: symptom", "kind: symptom\ncolour: red", "problems.md:", "unknown line"),
            ("no kind", "problems.md", "kind: symptom\n", "", "problems.md:1:", "'kind' is missing"),
            ("bad kind", "problems.md", "kind: symptom", "kind: recipe", "problems.md:1:", "is not one of"),
            ("other heading", "general.md", "Ubuntu LTS with systemd", "### More\n\nUbuntu LTS with systemd", "general.md:", "no other heading"),
        ]
        for label, name, old, new, where, msg in cases:
            with self.subTest(label):
                shutil.rmtree(self.root / "docs")
                shutil.copytree(SRC, self.root / "docs" / "operator" / "help")
                self.edit(name, old, new)
                _, err = help_export.build(self.root)
                text = "\n".join(err)
                self.assertIn(where, text)
                self.assertIn(msg, text)

    def test_an_unknown_or_missing_file_is_an_error(self):
        (self.root / "docs" / "operator" / "help" / "extra.md").write_text("x", encoding="utf-8")
        (self.root / "docs" / "operator" / "help" / "kinds.md").unlink()
        text = "\n".join(help_export.build(self.root)[1])
        self.assertIn("extra.md:1: not a known section", text)
        self.assertIn("kinds.md:1: missing", text)

    def test_an_error_names_the_real_line(self):
        self.edit("general.md", " {#general.windows}", " {#Windows}")
        err = help_export.build(self.root)[1]
        lines = (self.root / "docs" / "operator" / "help" / "general.md").read_text(encoding="utf-8").splitlines()
        n = int(re.search(r"general\.md:(\d+):", err[0])[1])
        self.assertIn("{#Windows}", lines[n - 1])

    def test_synonyms_are_groups_in_lower_case(self):
        groups = json.loads(help_export.build(self.root)[0])["synonyms"]
        self.assertIn(["barline", "bar line"], groups)
        self.assertIn(["nas", "network drive", "network storage"], groups)
        p = self.root / "docs" / "operator" / "help" / "synonyms.txt"
        p.write_text(p.read_text(encoding="utf-8") + "lonely\nturn = flip\n", encoding="utf-8")
        text = "\n".join(help_export.build(self.root)[1])
        self.assertRegex(text, r"synonyms\.txt:\d+: a group is two or more words")
        self.assertRegex(text, r"synonyms\.txt:\d+: 'turn' is also in the group of line \d+")
        p.unlink()
        self.assertIn("synonyms.txt:1: missing", "\n".join(help_export.build(self.root)[1]))

    def test_check_fails_on_an_old_export(self):
        with tempfile.TemporaryDirectory() as td:
            repo = Path(td)
            shutil.copytree(SRC, repo / "docs" / "operator" / "help")
            (repo / "tools").mkdir()
            (repo / "lib" / "partitor").mkdir(parents=True)
            shutil.copy(TOOL, repo / "tools")
            tool = [sys.executable, "-I", str(repo / "tools" / "help-export.py")]
            self.assertEqual(subprocess.run(tool, capture_output=True).returncode, 0)
            self.assertEqual(subprocess.run(tool + ["--check"], capture_output=True).returncode, 0)
            out = repo / "lib" / "partitor" / "help.json"
            out.write_text(out.read_text(encoding="utf-8") + " ", encoding="utf-8")
            r = subprocess.run(tool + ["--check"], capture_output=True, text=True)
            self.assertEqual(r.returncode, 1)
            self.assertIn("is old", r.stderr)


if __name__ == "__main__":
    unittest.main()
