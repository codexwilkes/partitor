# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Nathan Wilkes
"""Prose rules of docs/operator/ (see the rules at the end of docs/operator/README.md)."""
from __future__ import annotations

import re
import unittest
from pathlib import Path

DOCS = Path(__file__).resolve().parent.parent / "docs" / "operator"
FILES = ["guide.md", "guide-web.md", "advanced.md", "advanced-web.md", "help/general.md", "help/problems.md", "help/kinds.md"]
BANNED = [r"\bmeasures?\b", r"\bcue lines?\b", r"\bstave\b", r"\bsounding pitch\b", r"\btranspos\w*", r"\bsound(s|ed) an octave\b"]
LINE_OK = [r"command-line", r"status line", r"heading line", r"dotted line", r"staff lines", r"ledger lines?", r"quoted line", r"`re-flow:` line", r"command line"]
MAX_PARAGRAPH_WORDS = 120
GUIDE_MAX_WORDS = 1850          # not a hard rule (maintainer, 2026-12-13)


def body(name: str) -> str:
    text = (DOCS / name).read_text(encoding="utf-8")
    return text.split("\n---\n", 1)[1] if text.startswith("---\n") else text


def paragraphs(text: str):
    text = re.sub(r"```.*?```", "", text, flags=re.S)
    text = re.sub(r'<div class="screen">.*?</div>', "", text, flags=re.S)
    for block in re.split(r"\n\s*\n", text):
        block = block.strip()
        if not block or block.startswith(("|", "#")):
            continue
        yield from (b.strip() for b in re.split(r"\n(?=- |\d+\. )", block))


class OperatorProse(unittest.TestCase):
    def test_one_word_for_one_thing(self):
        for name in FILES:
            for pat in BANNED:
                with self.subTest(file=name, pattern=pat):
                    self.assertIsNone(re.search(pat, body(name), re.I), f"{name}: {pat}")

    def test_no_line_for_a_system(self):
        """A row of music is a system. `line` stays for the text kinds listed in LINE_OK."""
        for name in FILES:
            text = body(name)
            for ok in LINE_OK:
                text = re.sub(ok, "", text, flags=re.I)
            with self.subTest(file=name):
                self.assertIsNone(re.search(r"\blines?\b", text, re.I), f"{name}: {re.search(r'.{30}lines?.{20}', text, re.I | re.S)}")

    def test_bars_help_says_system(self):
        src = (DOCS.parent.parent / "lib" / "partitor" / "cli_bars.py").read_text(encoding="utf-8")
        texts = re.findall(r'^BARS_(?:NOTES|EXAMPLE) = """\\\n(.*?)"""', src, re.S | re.M)
        self.assertEqual(len(texts), 2)
        import sys
        sys.path.insert(0, str(DOCS.parent.parent / "lib"))
        from partitor import cli_bars
        for txt in texts + [cli_bars.BARS_HELP]:
            self.assertIsNone(re.search(r"\bline\b|\blines\b", txt, re.I))

    def test_paragraphs_are_short(self):
        for name in FILES:
            for para in paragraphs(body(name)):
                with self.subTest(file=name, start=para[:40]):
                    self.assertLessEqual(len(para.split()), MAX_PARAGRAPH_WORDS)

    def test_guide_stays_short(self):
        for name in ("guide.md", "guide-web.md"):
            with self.subTest(file=name):
                self.assertLessEqual(len(body(name).split()), GUIDE_MAX_WORDS)

    def test_advanced_headings_have_ids(self):
        heads = [l for l in body("advanced.md").splitlines() if l.startswith("## ")]
        ids = [re.search(r'\{#([a-z][a-z0-9-]*) eyebrow="[^"]*"\}$', h) for h in heads]
        self.assertTrue(all(ids), heads)
        got = [m.group(1) for m in ids]
        self.assertEqual(len(got), len(set(got)))

    def test_every_guide_link_to_advanced_exists(self):
        self.assertTrue((DOCS / "advanced.md").is_file())
        self.assertIn("(advanced.md)", body("guide.md"))
        self.assertIn("(guide.md)", (DOCS / "advanced.md").read_text(encoding="utf-8"))


class WebGuide(unittest.TestCase):
    """guide-web.md: the same flow in the web app (the website shows it as the Web guide)."""
    WEB = DOCS.parent.parent / "platforms" / "browser" / "web"
    ENGINE = DOCS.parent.parent / "lib" / "partitor"
    PROSE = {"Normal copy", "Large-print copy"}       # emphasis in the text, not a label of the app

    @staticmethod
    def ids(name):
        text = (DOCS / name).read_text(encoding="utf-8")
        front, rest = text.split("\n---\n", 1)
        return (re.findall(r"\{id: ([a-z]+),", front), re.findall(r"^## .*\{#([a-z]+) ", rest, re.M))

    def test_same_stages_and_sections_as_the_guide(self):
        # the website keeps the anchors (#analyse) when the reader changes from Terminal to Web
        self.assertEqual(self.ids("guide-web.md"), self.ids("guide.md"))

    def test_every_label_is_in_the_app(self):
        self.check_labels("guide-web.md", self.PROSE)

    def check_labels(self, name, prose=frozenset()):
        src = "".join(p.read_text(encoding="utf-8") for p in sorted(self.WEB.glob("*.js")))
        src += (self.WEB / "index.html").read_text(encoding="utf-8")
        src += "".join(p.read_text(encoding="utf-8") for p in sorted(self.ENGINE.glob("*.py")))   # the steps come from the engine
        labels = {m for m in re.findall(r"\*\*([^*\n]+)\*\*", body(name)) if not m.endswith((":", "."))}
        self.assertGreaterEqual(len(labels), 40)
        for m in sorted(labels - prose):
            with self.subTest(label=m):
                self.assertTrue(m in src, f"{name} names **{m}**, but the web app has no such label")

    def test_no_terminal_keys(self):
        text = body("guide-web.md")
        self.assertNotIn("<kbd>", text)
        self.assertIsNone(re.search(r"\bpress\b|\bitem menu\b|`partitor ", text, re.I))


class WebAdvanced(unittest.TestCase):
    """advanced-web.md: advanced.md in the web app (the website shows it at /advanced/)."""
    WEB_ONLY = {"commands"}                           # the map of All commands and Steps
    TERMINAL_ONLY = {"keys", "macos"}                 # no menu keys and no install in a browser

    @staticmethod
    def ids(name):
        return re.findall(r'^## .*\{#([a-z][a-z0-9-]*) eyebrow="[^"]*"\}$', body(name), re.M)

    def test_sections_are_those_of_advanced(self):
        web, term = self.ids("advanced-web.md"), self.ids("advanced.md")
        self.assertEqual(len(web), sum(l.startswith("## ") for l in body("advanced-web.md").splitlines()))
        self.assertEqual(len(web), len(set(web)))
        self.assertEqual(set(web) - set(term), self.WEB_ONLY)
        self.assertEqual(set(term) - set(web), self.TERMINAL_ONLY)

    def test_every_label_is_in_the_app(self):
        WebGuide.check_labels(WebGuide("test_every_label_is_in_the_app"), "advanced-web.md")

    def test_no_terminal_keys(self):
        text = body("advanced-web.md")
        expert = "The fold **For experts: the bar commands as text** takes the terminal bar commands"
        self.assertEqual(text.count(expert), 1)
        text = text.replace(expert, "")
        self.assertNotIn("<kbd>", text)
        self.assertIsNone(re.search(r"\bpress\b|\bitem menu\b|`partitor\b|\bterminal bar commands\b", text, re.I))


if __name__ == "__main__":
    unittest.main()
