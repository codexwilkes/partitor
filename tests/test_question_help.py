# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Nathan Wilkes and partitor contributors
"""The engine sends help ids (DESIGN.md §12.8, A2): Question.help for each question, the event
"warning" with the id of a warning. help.json holds the text."""
from __future__ import annotations

import ast
import json
import os
import re
import sys
import unittest
from pathlib import Path
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import support  # noqa: E402
from support import needs_deps, pt, setUpModule, tearDownModule  # noqa: E402,F401

ROOT = Path(HERE).parent
PKG = ROOT / "lib" / "partitor"
HELP = json.loads((PKG / "help.json").read_text(encoding="utf-8"))["help"]
# Question keys with no help entry: plain values (titles, names), or a choice that the screen
# itself explains. Keep it short: a key with a real problem behind it gets an entry.
NO_HELP = {
    "new.pages": "the page range of the score (the question says how)",
    "new.title": "the title of the piece",
    "new.composer": "the composer",
    "new.composer_short": "the short composer name",
    "meta.": "title, subtitle and composer (meta.title, meta.subtitle, ...)",
    "meta.composer_short": "the short composer name",
    "item.rename": "a new folder name",
    "item.set": "one setting, named in the question",
    "part.pick": "which part, from a list",
    "short.part": "which part gets a short name",
    "short.value": "the short name",
    "groups.change": "the groups, from a list",
    "history.back": "yes or no to take a change back",
}


def question_calls():
    """-> (file:line, key, keywords) of every ask and yes call in cli_*.py; key "meta." for meta.{key}."""
    for f in sorted(PKG.glob("cli_*.py")):
        for node in ast.walk(ast.parse(f.read_text(encoding="utf-8"))):
            if isinstance(node, ast.Call) and getattr(node.func, "id", None) in ("ask", "yes"):
                kw = {k.arg: k.value for k in node.keywords}
                key = kw["key"]
                key = key.values[0].value if isinstance(key, ast.JoinedStr) else key.value
                yield f"{f.name}:{node.lineno}", key, kw


def warn_ids():
    """-> (file:line, id) of every _warn(..., help="id") in lib/partitor/."""
    for f in sorted(PKG.glob("*.py")):
        for node in ast.walk(ast.parse(f.read_text(encoding="utf-8"))):
            if isinstance(node, ast.Call) and getattr(node.func, "id", None) == "_warn":
                for k in node.keywords:
                    if k.arg == "help":
                        yield f"{f.name}:{node.lineno}", k.value


class SourceTest(unittest.TestCase):
    def test_every_question_key_has_help_or_is_on_the_no_help_list(self):
        screens = {s for e in HELP.values() for s in e["screens"]}
        missing = []
        for where, key, kw in question_calls():
            if key not in screens and "help" not in kw and key not in NO_HELP:
                missing.append(f"{where} {key}")
        self.assertEqual(missing, [], "give the key an entry (screens:) or add it to NO_HELP")

    def test_the_no_help_list_holds_only_keys_without_help(self):
        keys = {key for _, key, _ in question_calls()}
        screens = {s for e in HELP.values() for s in e["screens"]}
        for k in NO_HELP:
            with self.subTest(key=k):
                self.assertIn(k, keys)
                self.assertNotIn(k, screens)

    def test_every_screen_of_the_help_is_a_question_key(self):
        keys = {key for _, key, _ in question_calls()}
        for k, e in HELP.items():
            for s in e["screens"]:
                with self.subTest(id=k, screen=s):
                    self.assertIn(s, keys)

    def test_every_help_id_of_a_warning_exists(self):
        found = list(warn_ids())
        self.assertGreaterEqual(len(found), 8)
        for where, v in found:
            with self.subTest(where=where):
                self.assertIsInstance(v, ast.Constant)
                self.assertIn(v.value, HELP)

    def test_the_situation_ids_are_the_kinds_of_the_problems(self):
        """item.menu and new.build add the kinds of the open problems: each kind has an entry."""
        calls = {key: kw for _, key, kw in question_calls() if "help" in kw}
        self.assertEqual(set(calls), {"item.menu", "new.build"})
        for key, kw in calls.items():
            self.assertIn("pr['help']", ast.unparse(kw["help"]), key)

    def test_the_web_steps_name_the_buttons_of_the_page(self):
        """Each "Choose X" of a web step names a button of the page: an item menu label (MENU_WORDS
        of index.html) or a button of a form. The words after "then" in the steps (Save names,
        Yes, it is real, No, remove it) are buttons of a form too."""
        html = (ROOT / "platforms" / "browser" / "web" / "index.html").read_text(encoding="utf-8")
        menu = re.search(r"const MENU_WORDS = \{(.*?)\};", html, re.S)[1]
        labels = [x for x in re.findall(r'"([^"]+)"', menu) if len(x) > 2]
        self.assertIn("Bar numbers", labels)
        forms = ("Keep the printed numbers", "Save names", "Yes, it is real", "No, remove it", "Fix page turns",
                 "Use this option", "Cue in these bars", "Add the cue",
                 "✕ Not a note", "Undo", "Type a range…", "No ambitus", "Type the ranges", "Use the ranges as read")
        for b in forms:
            self.assertIn(f'"{b}"', html)
        labels += forms
        # the fix buttons of a problem card (checks._fix): the help of that problem names them
        for kid, buttons in (("system.parts", ("Give the part of each staff",)),
                             ("bars.doubtful", ("Remove the barline", "It is a real barline"))):
            for b in buttons:
                self.assertIn(b, HELP[kid].get("web") or HELP[kid].get("steps", {}).get("web", ""), kid)
                labels.append(b)
        for k, e in HELP.items():
            web = e.get("web") or e.get("steps", {}).get("web", "")
            for at in re.finditer(r"\bChoose ", web):
                with self.subTest(id=k, at=web[at.end():at.end() + 30]):
                    self.assertTrue(any(web.startswith(lb, at.end()) for lb in labels))
            self.assertNotIn("Validate the barlines", web, k)   # a title only when a barline is in doubt

    def test_every_action_is_a_command(self):
        cmds = {c["name"] for c in json.loads((ROOT / "docs" / "cli.json").read_text(encoding="utf-8"))["commands"]}
        for k, e in HELP.items():
            if "action" in e:
                with self.subTest(id=k):
                    self.assertIn(e["action"].split()[0], cmds)


@needs_deps
class ProtocolTest(unittest.TestCase):
    def ask_with(self, **kw):
        seen = []
        with mock.patch.dict(support.console._UI, {"ask": lambda q: seen.append(q) or "x"}):
            support.console.ask("?", **kw)
        return seen[0]

    def test_a_question_carries_the_ids_of_its_key_then_of_the_situation(self):
        q = self.ask_with(key="bars.menu", help=["parts.name", "bars.count"])
        self.assertEqual(q.help, (*pt.screen_help("bars.menu"), "parts.name"))   # bars.count only once
        self.assertEqual(q.help[:2], ("bars.off", "bars.count"))
        self.assertEqual(json.loads(q.to_json())["help"], list(q.help))

    def test_a_key_without_help_sends_none(self):
        self.assertEqual(self.ask_with(key="new.title").help, ())
        self.assertEqual(self.ask_with().help, ())

    def test_screen_help_is_in_page_order(self):
        ids = pt.screen_help("parts.staff_numbers")
        self.assertEqual(ids, ["part.missing", "part.new", "page.join", "system.parts"])   # part.new: 0.48.0
        self.assertEqual(pt.screen_help(None), [])

    def test_a_warning_is_an_event_with_its_help_id(self):
        got = []
        import contextlib
        import io
        with mock.patch.dict(support.console._UI, {"event": lambda k, d: got.append((k, d))}), \
                contextlib.redirect_stdout(io.StringIO()):
            support.console._warn("bars:  x", help="bars.count")
            support.console._warn("y")
        self.assertEqual(got, [("warning", {"text": "bars:  x", "help": "bars.count"}),
                               ("warning", {"text": "y", "help": None})])

    def run_answers(self, answers, **kw):
        import contextlib
        import io
        out, logged = io.StringIO(), []
        support.console._ANSWER_LOG.append(lambda prompt, ans: logged.append(ans))
        try:
            with mock.patch("builtins.input", side_effect=answers), contextlib.redirect_stdout(out):
                got = support.console.ask("names", **kw)
        finally:
            support.console._ANSWER_LOG.pop()
        return got, out.getvalue(), logged

    def test_a_question_mark_prints_the_help_and_asks_again(self):
        got, out, logged = self.run_answers(["?", "Flute"], key="parts.names")
        self.assertEqual(got, "Flute")
        self.assertIn("parts.name: A part has no name.", out)
        self.assertIn("Do: Press `p` and give the name.", out)
        self.assertEqual(logged, ["Flute"])                       # ? is not an answer of the run log

    def test_question_mark_words_searches_the_help(self):
        got, out, _ = self.run_answers(["? page turn while playing", ""], key="new.title", default="x")
        self.assertEqual(got, "x")
        self.assertIn("for 'page turn while playing'", out)
        self.assertIn("turn.playing: A page turn of a part comes while the part plays.", out)

    def test_no_help_names_the_faq(self):
        _, out, _ = self.run_answers(["?", "a"], key="new.title")
        self.assertIn("no help for this question. Questions and answers: https://partitor.ca/faq/", out)

    def test_a_page_gets_the_question_again_after_a_question_mark(self):
        import contextlib
        import io
        seen = []
        answers = iter(["?", "ok"])
        with mock.patch.dict(support.console._UI, {"ask": lambda q: seen.append(q) or next(answers)}), \
                contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(support.console.ask("names", key="parts.names"), "ok")
        self.assertEqual(len(seen), 2)
        self.assertEqual(seen[0], seen[1])

    def test_a_question_with_its_own_question_mark_gets_it(self):
        got, out, _ = self.run_answers(["?"], key="bars.menu", qhelp=False)
        self.assertEqual((got, out), ("?", ""))

    def test_the_bar_menu_prints_its_notes_and_the_same_help(self):
        src = (PKG / "cli_bars.py").read_text(encoding="utf-8")
        self.assertIn('show_help("bars.menu", (), arg.strip())', src)
        self.assertIn("qhelp=False", src)

    def test_help_pick_is_the_choice_of_both(self):
        self.assertEqual(pt.help_pick("bars.menu", ["parts.name"]), [*pt.screen_help("bars.menu"), "parts.name"])
        self.assertEqual(pt.help_pick("bars.menu", (), "multi-bar rest")[0], "part.rests")

    def test_linux_prints_the_same_line(self):
        import contextlib
        import io
        out = io.StringIO()
        with mock.patch("builtins.input", return_value="a") as inp, contextlib.redirect_stdout(out):
            self.assertEqual(support.console.ask("pages", key="new.pages", help=["page.join"]), "a")
        inp.assert_called_once_with("  pages: ")


if __name__ == "__main__":
    unittest.main()
