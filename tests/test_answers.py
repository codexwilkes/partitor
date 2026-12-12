# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Nathan Wilkes and partitor contributors
"""The answer list (lib/partitor/answers.py, DESIGN.md §12.6, 0.48.0): every form of each
question once; a question with more than one form refuses an answer of no form with the text
that it printed before the list existed."""
import argparse
import contextlib
import io
import os
import re
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

from support import needs_deps, pt, setUpModule, tearDownModule  # noqa: E402,F401
from test_question_help import question_calls  # noqa: E402

sys.path.insert(0, os.path.join(os.path.dirname(HERE), "lib"))
from partitor import answers  # noqa: E402

KEBAB = re.compile(r"[a-z][a-z0-9]*(-[a-z0-9]+)*")


class FormTableTest(unittest.TestCase):
    def test_each_question_key_has_forms_and_each_key_of_the_list_is_a_question(self):
        keys = {k for _, k, _ in question_calls()}
        self.assertEqual(sorted(keys - set(answers.ANSWERS)), [], "give the key its Forms")
        self.assertEqual(sorted(set(answers.ANSWERS) - keys), [], "a key that no question asks")

    def test_each_form_is_well_formed(self):
        for key, forms in [("COMMON", answers.COMMON), *answers.ANSWERS.items()]:
            ids = [f.id for f in forms]
            with self.subTest(key=key):
                self.assertEqual(len(ids), len(set(ids)), "an id twice")
                for f in forms:
                    self.assertRegex(f.id, KEBAB)
                    self.assertIn(f.web, answers.WEB)
                    self.assertTrue(f.means.strip())
                    re.compile(f.pattern)
                    if f.web in ("text", "fold", "n/a"):
                        self.assertTrue(f.why.strip(), f"{key} {f.id}: web {f.web} needs a why")
        self.assertTrue(set(answers.GATED) <= set(answers.ANSWERS))
        self.assertTrue(set(answers.SPLIT) <= set(answers.ANSWERS))

    def test_each_example_matches_its_own_form_and_no_form_before_it(self):
        for key, forms in answers.ANSWERS.items():
            for f in forms:
                with self.subTest(key=key, form=f.id):
                    got = answers.forms_of(key, f.example)
                    self.assertIsNotNone(got)
                    self.assertEqual(set(got), {f.id})

    def test_common_comes_first(self):
        self.assertEqual(answers.forms_of("parts.staff_numbers", ""), ["enter"])
        self.assertEqual(answers.forms_of("bars.menu", "q"), ["stop"])
        self.assertEqual(answers.forms_of("bars.menu", "? bar numbers"), ["help-search"])
        self.assertEqual(answers.forms_of("item.menu", "?"), ["help"])

    def test_split_items_and_case(self):
        self.assertEqual(answers.forms_of("parts.names", "1=A; 2+1;; 3/LAST"), ["rename", "join", "keep-staff"])
        self.assertEqual(answers.forms_of("parts.names", "3=-;3=+"), ["no-extract", "extract"])
        self.assertIsNone(answers.forms_of("parts.names", "1=A; zz="))
        self.assertEqual(answers.forms_of("parts.staff_numbers", "N"), ["new-part"])
        self.assertEqual(answers.forms_of("item.menu", "F Canto 3"), ["plan-option"])
        self.assertEqual(answers.forms_of("item.menu", "f --group Low=2, 3"), ["plan-group"])    # G7
        self.assertEqual(answers.forms_of("item.menu", "f Canto"), ["plan-table"])

    def test_the_answers_of_g0_are_forms(self):
        # tools/g0_golden.py LIB_STEPS; Enter at new.pages gives the default 1-N
        for key, text in (("new.pdf", "1"), ("new.pages", "1-3"), ("parts.names", "A,T,B"),
                          ("parts.names", "1=Soprano"), ("groups.change", "Low=2,3"), ("bars.menu", "m 2 3"),
                          ("parts.staff_numbers", ""), ("bars.menu", "")):
            with self.subTest(key=key, text=text):
                self.assertIsNotNone(answers.forms_of(key, text))

    def test_the_item_menu_keys_are_the_keys_of_the_menu(self):
        from partitor import cli_main
        self.assertEqual(set(answers.ITEM_KEYS), {k for k, _ in cli_main.ITEM_MENU_CHOICES if k})

    def test_a_form_taken_out_of_a_copy_is_refused(self):
        copy_ = {k: tuple(f for f in v if f.id != "new-part") for k, v in answers.ANSWERS.items()}
        self.assertIsNone(answers.forms_of("parts.staff_numbers", "n", forms=copy_))
        self.assertEqual(answers.forms_of("parts.staff_numbers", "n"), ["new-part"])


def _item(lib: Path) -> Path:
    """One piece: parts A, B, C; p1.s1 is certain (3 staves), p1.s2 open (2 staves)."""
    year = time.localtime().tm_year
    item = lib / "library" / f"{year}-001-x"
    item.mkdir(parents=True)
    sy = lambda i, n, m, **kw: {"id": i, "staves": n, "map": m, "clefs": ["G2", "C4", "F4"][:n],   # noqa: E731
                                "bars": 4, "widths": [20.0] * 4, **kw}
    data = {"id": f"{year}-001", "slug": "x", "parts": ["A", "B", "C"],
            "ambitus": {"A": {"range": "C4-F5", "from": "auto"}},
            "systems": [sy("p1.s1", 3, ["A", "B", "C"], restart=True), sy("p1.s2", 2, ["?", "?"], suggest=["A", "B"])]}
    pt.renumber(data)
    pt.save_item(item, data)
    return item


class _Run:
    """Run a question of the engine with scripted answers (the question protocol's handler);
    the end of the script is EOF (Abort). -> stdout and stderr."""

    def __init__(self, lib: Path):
        self.lib = lib

    def __call__(self, fn, answers_, *args):
        from partitor import console
        left = list(answers_)

        def reply(q):
            if not left:
                raise EOFError
            return left.pop(0)
        ui, buf = dict(console._UI), io.StringIO()
        console._reset_counts()                 # the summary lists the warnings of this run only
        console._UI["ask"] = reply
        try:
            with mock.patch.dict(os.environ, {"PARTITOR_LIBRARY": str(self.lib)}), \
                    contextlib.redirect_stdout(buf), contextlib.redirect_stderr(buf):
                try:
                    fn(*args)
                except (SystemExit, pt.Abort):
                    pass
        finally:
            console._UI.update(ui)
        return buf.getvalue()


@needs_deps
class GateTest(unittest.TestCase):
    """For each gated key: each example is taken by the real parser (its refusal does not show),
    and an answer of no form is refused with the text of 0.47.3."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.lib = Path(self.tmp.name)
        (self.lib / "inbox").mkdir()
        self.item = _item(self.lib)
        self.run_ = _Run(self.lib)

    def tearDown(self):
        self.tmp.cleanup()

    def ns(self):
        return argparse.Namespace(id=pt.load_item(self.item)["id"], build=False)

    def ask_key(self, key, text):
        """-> the output of the question `key` given `text` (and Enter / EOF after it)."""
        from partitor import cli_bars, cli_cues, cli_items, cli_main, cli_parts
        item, run = self.item, self.run_
        menu_cmds = ("cmd_meta", "cmd_parts", "cmd_bars", "cmd_groups", "ambitus_menu", "short_menu",
                     "layout_menu", "cmd_expand", "cmd_contract", "cmd_analyse", "cmd_show", "show_problems",
                     "take_back_last", "cmd_cues", "cmd_plan", "cmd_pages", "cmd_repage", "ask_part")
        if key == "parts.staff_numbers":
            return run(cli_parts.choose_maps, [text, "", "1 2"], item)
        if key == "parts.new_name":
            return run(cli_parts.choose_maps, ["n", text, "1 4"], item)
        if key == "parts.names":
            return run(cli_parts.rename_parts, [text, ""], item)
        if key == "groups.change":
            return run(cli_parts.cmd_groups, [text, ""], self.ns())
        if key == "item.menu":
            with mock.patch.multiple(cli_main, **{n: mock.DEFAULT for n in menu_cmds}), \
                    mock.patch.object(cli_items, "cmd_rebuild"), mock.patch.object(cli_items, "cmd_plan"):
                return run(cli_main.item_menu, [text, ""], item)       # f --group: no trial build (G7)
        if key == "library.menu":
            return run(cli_main.cmd_menu, [text, "q"], argparse.Namespace())
        if key == "bars.menu":
            return run(cli_bars.cmd_bars, [text, "x"], self.ns())
        if key == "ambitus.check":
            rep = {"doubts": ["high E5 (bar 2): seen once"], "sides": ["high"], "suggest": "C4-E5", "why": "w"}
            with mock.patch.object(cli_parts, "ambitus_report", return_value=rep):
                return run(cli_parts.confirm_ambitus, [text], item)
        if key == "ambitus.unread":                # AMB-PICK: the notes on ledger lines are not read
            data = pt.load_item(item)
            data["ledger"] = [0, 40]
            pt.save_item(item, data)
            return run(cli_parts.ask_unread, [text], item)
        if key == "ambitus.value":
            return run(cli_parts.ambitus_menu, ["1", text, ""], pt.load_item(item))
        if key == "cues.cue":
            with mock.patch.object(cli_cues, "rest_table", return_value=[]):
                return run(cli_cues.cmd_cues, [text, ""], argparse.Namespace(**vars(self.ns()), part="A"))
        if key == "pages.move":
            with mock.patch.object(cli_main, "cmd_pages") as pages:
                out = run(cli_main.item_menu, ["m A", text, ""], item)
            return out + "".join(f"\n[pages move={c.args[0].move}]" for c in pages.call_args_list)
        if key == "item.set":
            return run(cli_main.item_menu, ["s", text, ""], item)
        if key == "layout.pages":
            return run(cli_main.item_menu, ["l A", "", text, ""], item)
        if key == "bars.pickup":
            data = pt.load_item(item)
            data["bar_rules"] = {"pickup": ["p1.s1"], "split": [], "fix": {}}
            data.pop("bar_rules_status", None)
            pt.save_item(item, data)
            out = run(cli_bars.confirm_bar_rules, [text], item)
            return out + f"\n[rules {pt.load_item(item)['bar_rules']}]"
        if key in ("new.pdf", "new.pages"):
            import pymupdf
            doc = pymupdf.open()
            doc.new_page()
            doc.save(str(self.lib / "inbox" / "a.pdf"))
            stop = RuntimeError("stop after the pages")
            with mock.patch.object(cli_items, "suggest_meta", side_effect=stop):
                try:
                    return run(cli_items.cmd_new, [text, ""] if key == "new.pdf" else ["", text],
                               argparse.Namespace(n=None))
                except RuntimeError as e:
                    return f"[stopped: {e}]"
        if key == "plan.option":                 # 0.49.0: menu f PART, then the option
            calls = []

            def plan(a):
                calls.append(list(a.words))
                if getattr(a, "rows_out", None) is not None:
                    a.rows_out["A"] = [{"n": 1, "paper": "letter", "staff_mm": 6.0, "pages": 2, "turns": 1,
                                        "bad_turns": 0, "ok": True, "note": "best", "now": True}]
                return 0
            with mock.patch.object(cli_items, "cmd_plan", side_effect=plan):
                out = run(cli_main.plan_menu, [text], pt.load_item(item)["id"], ["A"])
            return out + "".join(f"\n[plan {c}]" for c in calls)
        raise AssertionError(f"no runner for {key}")

    # the text that 0.47.3 prints for an answer of no form, with one such answer
    REFUSED = {
        "item.menu": ("zz", "menu:  no key zz"),
        "library.menu": ("zz", "menu:  no item zz"),
        "bars.menu": ("zz", "unknown: zz   (? = help)"),
        "parts.staff_numbers": ("zz", "need 2 numbers from 0 to 3, one per staff"),
        "parts.names": ("zz=", "not understood: zz= (N=name, N=-, N+M, N/k)"),
        "groups.change": ("zz", "use Name=4,5,6 (or Name= to delete)"),
        "ambitus.check": ("zz", "set: ambitus: LOW-HIGH"),
        "ambitus.value": ("zz", "set: ambitus: LOW-HIGH"),
        "ambitus.unread": ("zz", "ambitus:  zz: keep, off, k or Enter"),      # new in 0.63.0
        "cues.cue": ("zz", 'use 3=97-98 (a voice and its bars) or "Canto"=97 (a word at a bar)'),
        "pages.move": ("zz", "[pages move=['zz']]"),
        "item.set": ("zz", "set: not key=value: zz"),
        "new.pages": ("zz", "bad page range: zz"),
        "layout.pages": ("zz", "set: invalid literal for int() with base 10: 'zz'"),
        "new.pdf": ("zz", "invalid literal for int() with base 10: 'zz'"),
        "plan.option": ("zz", "plan:  option zz: give the number of a row (#)"),     # new in 0.49.0
    }
    # keys whose every answer is a form (the parser takes any text, as in 0.47.3)
    TAKES_ALL = {"parts.new_name": "any name is a form; part_name_error checks it",
                 "bars.pickup": "any other answer than i or n is a pickup"}

    def test_each_gated_key_has_a_refused_answer_or_a_reason(self):
        self.assertEqual(set(self.REFUSED) | set(self.TAKES_ALL), set(answers.GATED))

    def test_an_answer_of_no_form_is_refused_with_the_old_text(self):
        for key, (text, said) in self.REFUSED.items():
            with self.subTest(key=key):
                self.assertIsNone(answers.forms_of(key, text))
                self.assertIn(said, self.ask_key(key, text))

    def test_each_example_is_taken_by_the_parser(self):
        for key in answers.GATED:
            refusal = self.REFUSED.get(key, (None, None))[1]
            for f in answers.COMMON[:1] + answers.ANSWERS[key]:
                with self.subTest(key=key, form=f.id):
                    self.tearDown()
                    self.setUp()
                    out = self.ask_key(key, f.example)
                    if refusal and key not in ("pages.move",):
                        self.assertNotIn(refusal, out)
                    self.assertNotIn("Traceback", out)

    def test_the_gate_takes_any_text_where_the_parser_did(self):
        for key in self.TAKES_ALL:
            with self.subTest(key=key):
                self.assertIsNotNone(answers.forms_of(key, "anything at all"))

    def test_n_is_refused_when_its_form_is_not_in_the_list(self):
        from partitor import cli_parts
        pats = [p for p in answers._compiled("parts.staff_numbers") if p[0] != "new-part"]
        with mock.patch.dict(answers._RE, {"parts.staff_numbers": pats}):
            out = self.run_(cli_parts.choose_maps, ["n", "1 2"], self.item)
        self.assertIn("need 2 numbers from 0 to 3", out)
        self.assertNotIn("name of the new part", out)

    def test_an_unclosed_quote_at_set_is_a_warning_not_a_crash(self):
        out = self.ask_key("item.set", 'title="A')
        self.assertIn("No closing quotation", out)
        self.assertNotIn("Traceback", out)


if __name__ == "__main__":
    unittest.main()
