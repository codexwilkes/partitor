# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Nathan Wilkes
"""Tests that the documents match the code (a document that contradicts the
code is a defect). No packages needed.

Run: python3 -m unittest -v tests/test_docs.py
"""
import ast
import os
import re
import unittest
from pathlib import Path

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, ".."))
DOCS = os.path.join(ROOT, "docs")


def read(*parts):
    with open(os.path.join(ROOT, *parts), encoding="utf-8") as f:
        return f.read()


def doc_files():
    out = [os.path.join(ROOT, n) for n in
           ("README.md", "SECURITY.md", "CONTRIBUTING.md", "CHANGELOG.md", "NOTICE")]
    out += [os.path.join(DOCS, n) for n in sorted(os.listdir(DOCS))
            if os.path.isfile(os.path.join(DOCS, n))]
    op = os.path.join(DOCS, "operator")                   # the sources of the operator guide
    out += [os.path.join(op, n) for n in sorted(os.listdir(op)) if n.endswith(".md")]
    return out


def tests_source():
    """The text of all test files except this one (a checker must not satisfy itself)."""
    names = sorted(n for n in os.listdir(os.path.join(ROOT, "tests"))
                   if n.endswith(".py") and n != "test_docs.py")
    return "\n".join(read("tests", n) for n in names)


def engine_sources():
    """The engine as text: the script and every module of lib/partitor, in name order.
    Each text is one file (python needs that for ast: `from __future__` must come first)."""
    pkg = os.path.join(ROOT, "lib", "partitor")
    names = sorted(n for n in os.listdir(pkg) if n.endswith(".py"))
    return [read("lib", "partitor-engine")] + [read("lib", "partitor", n) for n in names]


ENGINE = "\n".join(engine_sources())
WRAPPER = read("bin", "partitor")
INSTALLER = read("bin", "partitor-install")
DEPLOYER = read("platforms", "browser", "deploy-browser.sh")
DESIGN = read("docs", "DESIGN.md")


def literal_dict(name):
    """The dict assigned to NAME in the engine, with literal values only."""
    for text in engine_sources():
        for node in ast.parse(text).body:
            if isinstance(node, ast.Assign) and any(
                    isinstance(t, ast.Name) and t.id == name for t in node.targets):
                return node.value
    raise AssertionError(f"{name} not found in the engine")


class TestDocFiles(unittest.TestCase):
    def test_all_documents_exist(self):
        for n in ("README.md", "SECURITY.md", "CONTRIBUTING.md", "CHANGELOG.md", "NOTICE",
                  "LICENSE"):
            self.assertTrue(os.path.isfile(os.path.join(ROOT, n)), n)
        for n in ("INSTALL.md", "STORAGE-LOCAL.md", "STORAGE-SMB.md", "OPERATING.md",
                  "SANDBOX.md", "DESIGN.md", "KNOWN-LIMITS.md", "LIBRARY-LAYOUT.md",
                  "OVERLAYS.md", "operator-flow.html"):
            self.assertTrue(os.path.isfile(os.path.join(DOCS, n)), n)

    def test_spdx_in_markdown(self):
        for p in doc_files():
            if p.endswith(".md"):
                with self.subTest(file=os.path.basename(p)):
                    with open(p, encoding="utf-8") as fh:
                        self.assertIn("SPDX-License-Identifier: AGPL-3.0-or-later", fh.read(400))

    def test_referenced_documents_exist(self):
        names = set(os.listdir(DOCS)) | set(os.listdir(ROOT))
        for p in doc_files():
            with open(p, encoding="utf-8") as fh:
                text = fh.read()
            for ref in set(re.findall(r"\b([A-Z][A-Z0-9-]+\.md|operator-flow\.html)\b", text)):
                with self.subTest(file=os.path.basename(p), ref=ref):
                    self.assertIn(ref, names)

    @unittest.skipUnless(os.environ.get("PARTITOR_SCRUB_TOKENS"),
                         "PARTITOR_SCRUB_TOKENS not set (maintainer's private word list)")
    def test_no_site_references(self):
        """The maintainer keeps a private list of words (one regex per line) that
        must not appear in the public documents. The list is not in the repo."""
        with open(os.environ["PARTITOR_SCRUB_TOKENS"], encoding="utf-8") as f:
            pats = [re.compile(x.strip(), re.I) for x in f if x.strip()]
        for p in doc_files():
            with open(p, encoding="utf-8") as fh:
                text = fh.read().replace("codexwilkes", "")
            if os.path.basename(p) == "STORAGE-SMB.md":
                # the NAS guide names one vendor as its worked example, on the line that
                # introduces it; every other line is checked
                text = "\n".join(ln for ln in text.splitlines() if "The example is" not in ln)
            for pat in pats:
                with self.subTest(file=os.path.basename(p), pattern=pat.pattern):
                    self.assertIsNone(pat.search(text))

    def test_no_private_addresses(self):
        pat = re.compile(r"\b(10\.\d+\.\d+\.\d+|192\.168\.\d+\.\d+|172\.(1[6-9]|2\d|3[01])\.\d+\.\d+)\b")
        for p in doc_files():
            with self.subTest(file=os.path.basename(p)):
                with open(p, encoding="utf-8") as fh:
                    self.assertIsNone(pat.search(fh.read()))


class TestVersionInDocs(unittest.TestCase):
    def test_operator_flow_version(self):
        v = read("VERSION").strip()
        html = read("docs", "operator-flow.html")
        self.assertEqual(len(re.findall(r"partitor " + re.escape(v), html)), 2)
        self.assertNotRegex(html.replace("partitor " + v, ""), r"partitor \d+\.\d+")  # only VERSION

    def test_changelog_has_current_version(self):
        v = read("VERSION").strip()
        self.assertIn(f"## {v}", read("CHANGELOG.md"))


class TestNumbersInDocs(unittest.TestCase):
    """A number that a document gives for the code is the number of the code (0.8.92)."""

    def test_analyse_page_line_count(self):
        tree = ast.parse(read("lib", "partitor", "ownership.py"))
        fn = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == "analyse_page")
        n = fn.end_lineno - fn.lineno + 1
        self.assertIn(f"one {n}-line function", read("tools", "modules.txt"))
        self.assertIn(f"one function of {n} lines", DESIGN)

    def test_preview_height_is_written_once(self):
        tree = ast.parse(read("lib", "partitor", "analysis.py"))
        hits = [x for x in ast.walk(tree) if isinstance(x, ast.Constant) and x.value == 1400]
        self.assertEqual(len(hits), 1)          # PROOF_H = 1400; the resize uses the name


class TestPublicRepoText(unittest.TestCase):
    """The repository names no real score of the author's collection (0.8.94): a comment cites
    one as `score A`, `score B`, ... The test looks for the form of such a citation, a capitalised
    name and a page: `Name p12`."""

    def test_no_named_score_pages(self):
        pkg = os.path.join(ROOT, "lib", "partitor")
        texts = {n: read("lib", "partitor", n) for n in os.listdir(pkg) if n.endswith(".py")}
        texts["DESIGN.md"] = DESIGN
        for n in os.listdir(os.path.join(ROOT, "tests")):
            if n.endswith(".py") and n != "test_docs.py":
                texts[n] = read("tests", n)
        found = [f"{n}: {m.group(0)}" for n, t in texts.items()
                 for m in re.finditer(r"\b[A-Z][a-z]+ p[0-9]+", t)]
        self.assertEqual(found, [])

    def test_gate_notes_is_not_written(self):
        """ownership wrote `res.gate_notes`; nothing read it (removed in 0.8.94)."""
        self.assertNotIn("gate_notes", ENGINE)


class TestTestsSource(unittest.TestCase):
    def test_helper_reads_every_test_file_but_this_one(self):
        src = tests_source()
        self.assertIn("class TestCommands", src)                 # tests/test_cli.py
        self.assertIn("class TestWrapper", src)                  # tests/test_partitor_setup.py
        self.assertNotIn("def test_helper_reads_every_test_file_but_this_one", src)


class TestCodeMap(unittest.TestCase):
    """The module table of docs/DESIGN.md §12 and of CONTRIBUTING.md follows tools/modules.txt."""

    def listed(self):
        rows = {}
        with open(os.path.join(ROOT, "tools", "modules.txt"), encoding="utf-8") as fh:
            for line in fh:
                f = line.split("#", 1)[0].split()
                if len(f) >= 3:
                    rows[f[1]] = int(f[0])
        return rows

    def table(self, text):
        return {m: int(lv) for lv, m in re.findall(r"^\|\s*(\d)\s*\|\s*`(\w+)`\s*\|", text, re.M)}

    def test_design_code_map_matches_modules_txt(self):
        part = DESIGN.split("## 12. ", 1)[1]
        self.assertEqual(self.table(part), self.listed())

    def test_contributing_module_table_matches_modules_txt(self):
        self.assertEqual(self.table(read("CONTRIBUTING.md")), self.listed())


class TestEngineSources(unittest.TestCase):
    def test_every_package_file_is_read_as_engine_text(self):
        pkg = os.path.join(ROOT, "lib", "partitor")
        files = [n for n in os.listdir(pkg) if n.endswith(".py")]
        self.assertGreater(len(files), 1)
        sources = engine_sources()
        self.assertEqual(len(sources), 1 + len(files))
        for n in files:
            with self.subTest(module=n):
                self.assertIn(read("lib", "partitor", n), sources)
        self.assertEqual(ENGINE, "\n".join(sources))

    def test_a_dict_in_a_module_is_found(self):
        # the layout keys live in a module, not in the script
        self.assertTrue(literal_dict("SET_KEYS") is not None)


class TestCommandsInDesign(unittest.TestCase):
    def test_every_subcommand_is_named_in_design_6_2(self):
        """0.8.46 (F9): a command of the CLI that DESIGN §6.2 does not name is a doc defect."""
        src = Path(ROOT, "lib", "partitor", "cli_main.py").read_text(encoding="utf-8")
        names = set(re.findall(r'add_parser\("([a-z-]+)"', src))
        loop = re.search(r'for name in \(([^)]*)\):\s*\n\s*sp_ = sub.add_parser\(name', src)
        self.assertIsNotNone(loop)
        names |= set(re.findall(r'"([a-z-]+)"', loop.group(1)))
        self.assertIn("plan", names)
        design = Path(ROOT, "docs", "DESIGN.md").read_text(encoding="utf-8")
        sec = design[design.index("### 6.2 Commands"):design.index("### 6.3")]
        missing = sorted(n for n in names           # as a command: `partitor NAME`, `| NAME` or `NAME`
                         if not re.search(rf"(partitor\s+|\|\s*|`){re.escape(n)}\b(?![=-])", sec))
        self.assertEqual(missing, [])


class TestDesignSections(unittest.TestCase):
    def headings(self):
        return set(re.findall(r"^#+ (\d+(?:\.\d+)?)\.? ", DESIGN, re.M))

    def test_cited_sections_exist(self):
        cites = set()
        for src in (ENGINE, tests_source(), WRAPPER, INSTALLER):
            cites |= set(re.findall(r"DESIGN\.md\s+§(\d+(?:\.\d+)?)", src))
        self.assertTrue(cites)
        for c in cites:
            with self.subTest(section=c):
                self.assertIn(c, self.headings())

    def test_cited_items_exist(self):
        cites = set()
        for src in (ENGINE, tests_source()):
            cites |= set(re.findall(r"§(4\.[23]) item (\d+)", src))
        for sec, item in cites:
            start = DESIGN.index(f"### {sec} ")
            nxt = re.search(r"^#{2,3} ", DESIGN[start + 5:], re.M)
            body = DESIGN[start:start + 5 + nxt.start()] if nxt else DESIGN[start:]
            with self.subTest(section=sec, item=item):
                self.assertRegex(body, rf"(?m)^{item}\. \*\*")

    def test_set_keys_listed(self):
        node = literal_dict("SET_KEYS")
        keys = {k.value for k in node.keys}
        m = re.search(r"- `set` keys: (.*?)\n- `bars", DESIGN, re.S)
        self.assertTrue(m)
        listed = set(re.findall(r"[a-z_]+", re.sub(r"\([^)]*\)", "", m.group(1).split("Bad keys")[0])))
        listed -= {"and", "per", "part"}
        self.assertEqual(keys - listed, set(), "set keys missing in DESIGN 6.2")
        self.assertEqual(listed - keys, set(), "DESIGN 6.2 lists keys that do not exist")

    def test_layout_defaults_in_design(self):
        node = literal_dict("LAYOUT_DEFAULTS")
        d = {k.value: ast.literal_eval(v) for k, v in zip(node.keys, node.values)}
        self.assertEqual((d["min_staff_mm"], d["max_staff_mm"]), (5.0, 8.0))
        self.assertNotIn("small_mm", d)                    # removed with re-flow (0.39.0)
        self.assertEqual((d["gap"], d["gap_min"]), (10.0, 7.0))
        self.assertEqual((d["margin_side"], d["gutter"]), (15.0, 5.0))
        self.assertIn("`min_staff_mm`, `max_staff_mm` | `5`, `8`", DESIGN)
        self.assertNotIn("`small_mm` (6.5 mm)", DESIGN)
        self.assertIn("`gap` 10 sp (floor `gap_min` 7 sp", DESIGN)
        self.assertIn("`margin_top`, `margin_bottom`, `margin_side` (mm, default 15), floor 5 mm", DESIGN)
        self.assertIn("`gutter` mm (default 5)", DESIGN)


class TestSettingsDocs(unittest.TestCase):
    def wrapper_defaults(self):
        return dict(re.findall(r'^(PARTITOR_[A-Z_]+)="([^"]*)"$', WRAPPER, re.M))

    def test_sandbox_defaults(self):
        d = self.wrapper_defaults()
        sandbox = read("docs", "SANDBOX.md")
        for key in ("PARTITOR_MEMORY_MAX", "PARTITOR_JOBS", "PARTITOR_CPU_WEIGHT",
                    "PARTITOR_IO_WEIGHT", "PARTITOR_RUNTIME_MAX",
                    "PARTITOR_MENU_RUNTIME_MAX"):
            with self.subTest(key=key):
                m = re.search(rf"\| `{key}` \| `?([^|`]+?)`? \|", sandbox)
                self.assertTrue(m, key)
                self.assertEqual(m.group(1).strip(), d[key])

    def test_install_lists_every_setting(self):
        install = read("docs", "INSTALL.md")
        d = self.wrapper_defaults()
        for key in list(d) + ["PARTITOR_SMB_HOST", "PARTITOR_SMB_SHARE", "PARTITOR_LOGO"]:
            with self.subTest(key=key):
                self.assertTrue(key in install, key)

    def test_documented_keys_exist_in_code(self):
        code = ENGINE + WRAPPER + INSTALLER + DEPLOYER + tests_source()
        for p in doc_files():
            with open(p, encoding="utf-8") as fh:
                keys = set(re.findall(r"\bPARTITOR_[A-Z_]+\b", fh.read()))
            for key in keys:
                with self.subTest(file=os.path.basename(p), key=key):
                    self.assertTrue(key in code, key)

    def test_logo_wording(self):
        # no logo set and no library file: no logo, no warning (DESIGN 5.5, CHANGELOG)
        self.assertIn("Neither: no logo, no room kept, no warning", DESIGN)
        self.assertIn("`PARTITOR_LOGO` (a file named in the settings); else the file\n  `logo.png` in the library folder", DESIGN)

    def test_storage_defaults(self):
        self.assertIn('LIBRARY="$(cfg PARTITOR_LIBRARY)"; LIBRARY="${LIBRARY:-/var/lib/partitor/library}"',
                      INSTALLER)
        for n in ("STORAGE-LOCAL.md", "INSTALL.md", "DESIGN.md"):
            self.assertIn("/var/lib/partitor/library", read("docs", n))
        self.assertIn("PARTITOR_SMB_SHARE=partitor", read("docs", "STORAGE-SMB.md"))


class TestCommandsInDocs(unittest.TestCase):
    def test_commands_exist(self):
        sub = {c for c in re.findall(r"[a-z]+", " ".join(re.findall(r'"([a-z]+)"', ENGINE)))}
        ops = read("docs", "OPERATING.md")
        table = ops.split("## Commands")[1].split("## The work folder")[0]
        for c in re.findall(r"`partitor (\w+)", table):
            with self.subTest(command=c):
                self.assertTrue(c in sub or c in ("pieces", "detect", "build"), c)

    def test_init_options_in_docs(self):
        init = read("bin", "partitor-init")
        install = read("docs", "INSTALL.md")
        for flag in re.findall(r"^#\s+(--[a-z-]+)", init.split("# Usage:")[1].split("# Exit codes")[0], re.M):
            with self.subTest(flag=flag):
                self.assertIn(flag, init)
                self.assertTrue(flag in install, flag)

    def test_installer_flags_in_docs(self):
        for flag in ("--check", "--dry-run", "--config"):
            self.assertIn(flag, INSTALLER)
            self.assertIn(flag, read("docs", "INSTALL.md"))


if __name__ == "__main__":
    unittest.main()
