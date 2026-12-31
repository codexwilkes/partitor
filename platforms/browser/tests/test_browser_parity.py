# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Nathan Wilkes
"""Parity of the CLI and the musician page (0.48.0, the guard for the next missed function): every
question key, menu key, fix target and answer form of the engine has its path on the page
(web/index.html and web/forms.js, the answers of its forms), and the table "What the page shows for each question" of docs/BROWSER-PAGE.md
says it. Source tests: no browser runs."""
from __future__ import annotations

import ast
import re
import sys
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
PKG = ROOT / "lib" / "partitor"
sys.path.insert(0, str(ROOT / "lib"))

from partitor import answers  # noqa: E402

HTML = (HERE.parent / "web" / "index.html").read_text(encoding="utf-8")
FORMS_JS = (HERE.parent / "web" / "forms.js").read_text(encoding="utf-8")
PAGE = HTML + FORMS_JS
README = (HERE.parents[2] / "docs" / "BROWSER-PAGE.md").read_text(encoding="utf-8")
SHOWS = ("form", "buttons", "yes/no", "text", "auto")

# Forms that the page sends by its generic controls, not by a named call: "choice" is a button of
# the question's own choices (Question.choices: showQuestion sends sendAnswer(q.key, "choice", v));
# "box" is the text box of a text question (its OK sends sendAnswer(lastQ.key, "box", text)).
_YES = ("yes", "no")
GENERIC = {
    "choice": {"item.menu": tuple(f"key-{k}" for k in answers.ITEM_KEYS if k != "o"),
               "bars.pickup": ("incipit", "neither", "pickup"), "layout.paper": ("paper",),
               "part.pick": ("part",), "cues.part": ("part",), "short.part": ("part",),
               **{k: _YES for k, v in answers.ANSWERS.items() if v is answers._YES}},
    "box": {"new.pages": ("all", "range", "pages"), "layout.pages": ("auto", "pages"),
            "parts.new_name": ("name",),
            **{k: ("text",) for k, v in answers.ANSWERS.items() if v is answers._TEXT}},
}
GENERIC_CALL = {"choice": 'sendAnswer(q.key, "choice", v)', "box": 'sendAnswer(lastQ ? lastQ.key : "", "box",'}
PAIR = re.compile(r'(?:sendAnswer|op|saveThenLeave)\("([\w.]+)", "([\w-]+)"|\{key: "([\w.]+)", form: "([\w-]+)"')


def question_calls():
    """-> (file:line, key, keywords) of every ask and yes call in cli_*.py; key "meta." for
    meta.{key} (a copy of tests/test_question_help.question_calls: the folder differs)."""
    for f in sorted(PKG.glob("cli_*.py")):
        for node in ast.walk(ast.parse(f.read_text(encoding="utf-8"))):
            if isinstance(node, ast.Call) and getattr(node.func, "id", None) in ("ask", "yes"):
                kw = {k.arg: k.value for k in node.keywords}
                key = kw["key"]
                key = key.values[0].value if isinstance(key, ast.JoinedStr) else key.value
                yield f"{f.name}:{node.lineno}", key, kw


def table() -> dict[str, list[str]]:
    """-> {question key: the cells of its row} of the README table."""
    at = README.index("## What the page shows for each question")
    rows = {}
    for line in README[at:].splitlines()[1:]:
        if line.startswith("## "):
            break
        m = re.match(r"\| `([^`]+)` \|(.*)\|\s*$", line)
        if m:
            rows[m.group(1)] = [c.strip() for c in m.group(2).split("|")]
    return rows


def js_object_keys(name: str) -> set[str]:
    """-> the keys of `const NAME = {...}` in the page script (one level; strings or bare words)."""
    m = re.search(rf"const {name} = \{{(.*?)\}};", PAGE, re.S)
    assert m, name
    return set(re.findall(r'(?:^|[{,\s])"?([\w.]*)"?:\s', m.group(1)))


def page_pairs() -> set[tuple[str, str]]:
    return {(m[0] or m[2], m[1] or m[3]) for m in PAIR.findall(PAGE)}


class QuestionTableTest(unittest.TestCase):
    def test_every_question_key_has_a_row_and_every_row_a_key(self):
        keys = {k for _, k, _ in question_calls()}
        rows = table()
        self.assertEqual(sorted(keys - set(rows)), [], "add a row to the README table")
        self.assertEqual(sorted(set(rows) - keys), [], "a row names no question key")

    def test_each_row_says_what_the_page_shows_and_whether_a_run_reached_it(self):
        for key, cells in table().items():
            with self.subTest(key=key):
                self.assertEqual(len(cells), 4)
                self.assertIn(cells[1].split(" ")[0], SHOWS)
                self.assertTrue(cells[3], "Exercised in a browser run: the run, or `not yet`")

    def test_a_row_marked_form_names_its_form_in_the_page(self):
        forms = js_object_keys("FORMS")
        special = {"parts.staff_numbers": "systemForm", "bars.menu": "barForms"}
        for key, cells in table().items():
            if not cells[1].startswith("form"):
                continue
            with self.subTest(key=key):
                named = re.findall(r"`(\w+)`", cells[1])
                self.assertTrue(named, "name the function of the form in the row")
                self.assertTrue(all(f"function {n}(" in HTML for n in named), named)
                self.assertTrue(key in forms or key in special or named[0] == "systemForm", key)

    def test_the_answer_column_lists_the_forms_that_the_page_sends(self):
        for key, cells in table().items():
            with self.subTest(key=key):
                want = [f.id for f in answers.ANSWERS[key] if f.web in ("form", "button")]
                got = re.findall(r"`([\w-]+)`", cells[2])
                self.assertEqual(got, want)


class MenuAndFixTest(unittest.TestCase):
    def test_every_item_menu_key_has_words_or_is_hidden(self):
        from partitor import cli_main
        words, hide = js_object_keys("MENU_WORDS"), set(re.findall(r'"(\w)"', re.search(
            r"const MENU_HIDE = new Set\(\[(.*?)\]\)", HTML).group(1)))
        for k, _ in cli_main.ITEM_MENU_CHOICES:
            with self.subTest(key=k):
                self.assertTrue(k in words or k in hide or k == "")

    def test_every_fix_target_of_the_problems_is_a_key_of_menu_for(self):
        src = (PKG / "checks.py").read_text(encoding="utf-8")
        targets = set()
        for node in ast.walk(ast.parse(src)):
            if isinstance(node, ast.Call) and getattr(node.func, "id", None) == "_fix" and len(node.args) >= 3:
                targets.add(node.args[2].value)
        self.assertTrue(targets)
        self.assertEqual(sorted(targets - js_object_keys("MENU_FOR")), [])


# P7 (0.49.0): each item-menu key that takes words, and the page path that sends them or asks for
# them (the engine then asks part.pick, cues.part or layout questions for a key sent alone)
WORD_KEYS = {
    "r": '{key: "item.menu", form: "with-parts", answer: `${key} ${numbers.join(" ")}`}',     # Build some parts…
    "x": 'someParts(q, "Page turns where the part rests, some parts…", "x"',
    "f": '{key: "item.menu", form: "plan-table", answer: `f ${plan}`}',          # the fix of turn.playing
    "z": 'sendAnswer("item.menu", "take-back-n", `z ${e.n}`)',                 # History of changes
    "e": 'sendAnswer(q.key, "choice", v)',                                        # then part.pick
    "c": 'sendAnswer(q.key, "choice", v)',
    "l": 'sendAnswer(q.key, "choice", v)',
    "u": 'sendAnswer(q.key, "choice", v)',                                        # then cues.part
    "m": 'sendAnswer(q.key, "choice", v)',
}


class WordKeyTest(unittest.TestCase):
    def test_every_item_menu_key_that_takes_words_has_a_page_path(self):
        self.assertEqual(set(WORD_KEYS), set(answers._ITEM_WORDS) | {"z"})
        for k, path in WORD_KEYS.items():
            with self.subTest(key=k):
                self.assertIn(path, PAGE)


class AnswerFormTest(unittest.TestCase):
    """N9.5 of the 0.48.0 spec: the Forms of the answer list and the page."""

    def test_the_answer_list_has_every_question_key_and_no_other(self):
        keys = {k for _, k, _ in question_calls()}
        self.assertEqual(keys, set(answers.ANSWERS))

    def test_each_form_or_button_has_its_path_on_the_page(self):
        pairs = page_pairs()
        generic = {(k, i) for way in GENERIC.values() for k, ids in way.items() for i in ids}
        for key, forms in answers.ANSWERS.items():
            for f in forms:
                if f.web not in ("form", "button"):
                    continue
                with self.subTest(key=key, form=f.id):
                    self.assertTrue((key, f.id) in pairs or (key, f.id) in generic,
                                    f'the page needs sendAnswer("{key}", "{f.id}", ...) or a generic path')

    def test_the_generic_paths_are_in_the_page_and_name_forms_of_the_page(self):
        for way, keys in GENERIC.items():
            with self.subTest(way=way):
                self.assertIn(GENERIC_CALL[way], HTML)
                for key, ids in keys.items():
                    have = {f.id: f.web for f in answers.ANSWERS[key]}
                    for i in ids:
                        self.assertIn(have.get(i), ("form", "button"), f"{key} {i}")
        kinds = {k: kw.get("choices") is not None for _, k, kw in question_calls()}
        for key in GENERIC["choice"]:
            yes_no = answers.ANSWERS[key] is answers._YES           # console.yes gives y and n as choices
            self.assertTrue(kinds[key] or yes_no, f"{key}: a choice button needs the question's choices")

    def test_each_pair_in_the_page_names_a_form(self):
        known = {(k, f.id) for k, v in answers.ANSWERS.items() for f in v}
        for key, form in sorted(page_pairs()):
            with self.subTest(key=key, form=form):
                self.assertTrue(form in ("choice", "box") or (key, form) in known, f"{key} {form}")

    def test_a_form_that_the_page_does_not_send_says_why(self):
        for key, forms in answers.ANSWERS.items():
            for f in forms:
                if f.web in ("text", "fold", "n/a"):
                    with self.subTest(key=key, form=f.id):
                        self.assertTrue(f.why)

    def test_the_new_part_path(self):
        self.assertIn('["n", "New part…"]', HTML)
        self.assertIn("send(newPartSteps(n));", HTML)
        self.assertIn('{key: "parts.staff_numbers", form: "new-part", answer: "n"}', FORMS_JS)
        self.assertIn('{key: "parts.new_name", form: "name", answer: name, ok: accepted}', FORMS_JS)


if __name__ == "__main__":
    unittest.main()
