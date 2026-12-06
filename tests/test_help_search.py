# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Nathan Wilkes and partitor contributors
"""The help search (platforms/browser/web/help-search.js with MiniSearch) on help.json, in Node:
every phrasing of tests/help-queries.yaml finds its entry in the top 3 (DESIGN.md §12.8)."""
from __future__ import annotations

import hashlib
import json
import re
import shutil
import subprocess
import sys
import unittest
from pathlib import Path

try:
    import yaml
except ImportError:                          # pragma: no cover - CI and the venv have PyYAML
    yaml = None

ROOT = Path(__file__).resolve().parent.parent
WEB = ROOT / "platforms" / "browser" / "web"
SEARCH = WEB / "help-search.js"
MINI = WEB / "vendor" / "minisearch.js"
HELP = ROOT / "lib" / "partitor" / "help.json"
QUERIES = ROOT / "tests" / "help-queries.yaml"
NODE = shutil.which("node")
# MiniSearch 7.2.0, dist/umd/index.js of the npm package, unchanged (NOTICE, vendor/README.md).
MINI_SHA256 = "03c27931eb603af1d3358579e9885eafdb6a2f5fa9929557b3e77d7e99d06d03"

RUN = r"""
const [mini, search, help, queries] = process.argv.slice(1);
const MiniSearch = require(mini);
const { helpIndex, helpSearch } = require(search);
const fs = require("fs");
const ix = helpIndex(JSON.parse(fs.readFileSync(help, "utf8")), MiniSearch);
const out = JSON.parse(queries).map(q => helpSearch(ix, q, 3).map(r => r.id));
console.log(JSON.stringify(out));
"""


def node_search(queries: list[str]) -> list[list[str]]:
    r = subprocess.run([NODE, "-e", RUN, str(MINI), str(SEARCH), str(HELP), json.dumps(queries)],
                       capture_output=True, text=True, timeout=60)
    if r.returncode:
        raise AssertionError(r.stderr)
    return json.loads(r.stdout)


class QueriesFileTest(unittest.TestCase):
    @unittest.skipUnless(yaml, "PyYAML not installed")
    def test_every_query_names_an_entry_and_every_entry_is_asked(self):
        data = json.loads(HELP.read_text(encoding="utf-8"))
        cases = yaml.safe_load(QUERIES.read_text(encoding="utf-8"))
        self.assertGreaterEqual(len(cases), 40)
        for c in cases:
            with self.subTest(q=c["q"]):
                self.assertEqual(set(c), {"q", "id"})
                self.assertIn(c["id"], data["help"])
        self.assertEqual(set(data["help"]) - {c["id"] for c in cases}, set(), "an entry without a query")

    def test_minisearch_is_the_pinned_file(self):
        self.assertEqual(hashlib.sha256(MINI.read_bytes()).hexdigest(), MINI_SHA256)
        self.assertTrue((WEB / "vendor" / "LICENSE-minisearch.txt").is_file())
        self.assertIn("MiniSearch", (ROOT / "NOTICE").read_text(encoding="utf-8"))


@unittest.skipIf(NODE is None, "needs node")
@unittest.skipUnless(yaml, "PyYAML not installed")
class SearchTest(unittest.TestCase):
    def test_every_query_finds_its_entry_in_the_top_3(self):
        cases = yaml.safe_load(QUERIES.read_text(encoding="utf-8"))
        got = node_search([c["q"] for c in cases])
        missed = [(c["q"], c["id"], g) for c, g in zip(cases, got) if c["id"] not in g]
        self.assertEqual(missed, [])

    def test_the_python_match_finds_the_same_entries(self):
        """`? words` of the terminal (helptext.search_help): every phrasing in its top 3, as MiniSearch."""
        sys.path.insert(0, str(ROOT / "lib"))
        from partitor import helptext
        cases = yaml.safe_load(QUERIES.read_text(encoding="utf-8"))
        mini = node_search([c["q"] for c in cases])
        py = [helptext.search_help(c["q"], 3) for c in cases]
        self.assertEqual([c["q"] for c, g in zip(cases, py) if c["id"] not in g], [])
        self.assertEqual([c["id"] in g for c, g in zip(cases, mini)], [c["id"] in g for c, g in zip(cases, py)])
        self.assertEqual(helptext.search_help(""), [])

    def test_a_synonym_widens_the_query(self):
        data = json.loads(HELP.read_text(encoding="utf-8"))
        self.assertTrue(any("bar line" in g and "barline" in g for g in data["synonyms"]))
        r = subprocess.run([NODE, "-e", "const s=require(process.argv[1]);"
                            "console.log(s.helpWiden({synonyms:[['bar line','barline']]}, 'A bar line'))",
                            str(SEARCH)], capture_output=True, text=True)
        self.assertEqual(r.stdout.strip(), "a bar line bar line barline")

    def test_an_empty_query_finds_nothing_and_max_holds(self):
        self.assertEqual(node_search(["", "   "]), [[], []])
        r = subprocess.run([NODE, "-e", RUN.replace("helpSearch(ix, q, 3)", "helpSearch(ix, q)"),
                            str(MINI), str(SEARCH), str(HELP), json.dumps(["bar"])],
                           capture_output=True, text=True)
        self.assertEqual(len(json.loads(r.stdout)[0]), 5)

    def test_the_search_file_needs_format_2(self):
        r = subprocess.run([NODE, "-e", "const s=require(process.argv[1]);s.helpIndex({format:1,help:{}},null)",
                            str(SEARCH)], capture_output=True, text=True)
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("not 2", r.stderr)

    def test_no_network_and_no_page_state_in_the_search_file(self):
        src = SEARCH.read_text(encoding="utf-8")
        for bad in ("fetch(", "XMLHttpRequest", "localStorage", "document.", "http://", "https://"):
            self.assertNotIn(bad, src)
        self.assertRegex(src, re.compile(r"^// SPDX-License-Identifier: AGPL-3.0-or-later", re.M))


if __name__ == "__main__":
    unittest.main()
