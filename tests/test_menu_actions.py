# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Nathan Wilkes
"""Every CLI action of the score process as data of the question protocol (0.49.0, DESIGN.md
§12.6): the page-turn options of `f PART` (plan.option), the outputs and the history of the item
menu (`r 2 5`, `z N`), a system asked again from the names (`s p7.s1`), and the settings of
menu `s` (item.set)."""
import argparse
import contextlib
import io
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

from support import needs_deps, pt, setUpModule, tearDownModule  # noqa: E402,F401
from test_answers import _item  # noqa: E402

sys.path.insert(0, os.path.join(os.path.dirname(HERE), "lib"))


class _Ask:
    """The question protocol's handler: scripted answers; each Question is kept. EOF at the end."""

    def __init__(self, lib: Path, answers_):
        self.lib, self.left, self.asked = lib, list(answers_), []

    def run(self, fn, *args):
        from partitor import console
        ui, buf = dict(console._UI), io.StringIO()

        def reply(q):
            self.asked.append(q)
            if not self.left:
                raise EOFError
            return self.left.pop(0)
        console._reset_counts()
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

    def q(self, key):
        return [q for q in self.asked if q.key == key]


class _Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.lib = Path(self.tmp.name)
        (self.lib / "inbox").mkdir()
        self.item = _item(self.lib)
        self.iid = pt.load_item(self.item)["id"]

    def tearDown(self):
        self.tmp.cleanup()

    def ask(self, answers_):
        return _Ask(self.lib, answers_)


class PlanOptionTest(_Base):
    ROW = {"n": 2, "paper": "letter", "staff_mm": 6.0, "pages": 3, "turns": 2, "bad_turns": 0, "ok": True,
           "note": "best", "now": False}

    def plan(self, words, answers_):
        from partitor import cli_items, cli_main
        calls = []

        def fake(a):
            calls.append(list(a.words))
            if getattr(a, "rows_out", None) is not None:
                a.rows_out["A"] = [self.ROW]
            return 0
        s = self.ask(answers_)
        with mock.patch.object(cli_items, "cmd_plan", side_effect=fake):
            out = s.run(cli_main.plan_menu, self.iid, words)
        return s, calls, out

    def test_f_part_asks_an_option_with_the_rows_as_data_and_sets_it_as_plan_does(self):
        s, calls, _ = self.plan(["A"], ["2"])
        q = s.q("plan.option")
        self.assertEqual(len(q), 1)
        self.assertEqual(q[0].data, {"part": "A", "options": [self.ROW]})
        self.assertEqual(q[0].prompt.split(" (")[0], "option to set for A")
        self.assertEqual(calls, [["A"], ["A", "2"]])           # the table, then plan ID A 2

    def test_enter_sets_nothing(self):
        _, calls, _ = self.plan(["A"], [""])
        self.assertEqual(calls, [["A"]])

    def test_f_alone_and_f_with_a_number_do_not_ask(self):
        for words in ([], ["A", "2"]):
            with self.subTest(words=words):
                s, calls, _ = self.plan(words, ["1"])
                self.assertEqual(s.q("plan.option"), [])
                self.assertEqual(calls, [words])

    def test_an_answer_that_is_no_number_is_refused(self):
        _, calls, out = self.plan(["A"], ["two"])
        self.assertIn("plan:  option two: give the number of a row (#)", out)
        self.assertEqual(calls, [["A"]])

    def test_plan_options_are_the_rows_that_the_table_prints(self):
        from partitor import cli_items, partplan
        rows = [partplan.Option("letter", 6.0, True, n=1, pages=2), partplan.Option("ledger", 8.0, True, n=2, pages=4),
                partplan.Option("ledger", 7.5, False, "system 3 is too wide", n=3)]
        with mock.patch.object(partplan, "best_rows", return_value={1}), \
                mock.patch.object(partplan, "as_built", side_effect=lambda o, old, lay: o.n == 1):
            got = cli_items.plan_options(rows, {}, {}, show_all=True)
            short = cli_items.plan_options(rows, {}, {}, show_all=False)
        self.assertEqual(got[0], {"n": 1, "paper": "letter", "staff_mm": 6.0, "pages": 2, "turns": 0, "bad_turns": 0,
                                  "ok": True, "note": "best", "now": True, "default": True})
        self.assertFalse(got[1]["default"])                         # neither built nor best: Show every option
        self.assertEqual([r["n"] for r in got], [1, 2])             # too wide: not an option (P-579, 0.58.0)
        self.assertEqual([r["n"] for r in short], [1])          # as plan_rows: built and best rows only

    def test_the_sizes_that_are_too_wide_are_one_line_under_the_options(self):
        """P-579 (0.58.0): plan_menu sends `left_out`, the line under the table, when a size is
        too wide; without one the data is as before."""
        from partitor import cli_items, cli_main
        s = self.ask(["", ""])
        line = "2 sizes left out: too wide (the smallest: letter, staff 7 mm: system 3 is too wide)"

        def fake(a):
            a.rows_out["A"] = [self.ROW]
            a.left_out["A"] = line
            return 0
        with mock.patch.object(cli_items, "cmd_plan", side_effect=fake):
            s.run(cli_main.plan_menu, self.iid, ["A"])
        self.assertEqual(s.q("plan.option")[0].data, {"part": "A", "options": [self.ROW], "left_out": line})

    def test_the_page_gets_every_option_while_the_table_shows_the_default_view(self):
        """G6 (0.54.0): plan_menu's data has every option, each marked `default` or not; the
        printed table stays the default view (plan_table gets show_all False without --all)."""
        from partitor import cli_items, partplan
        rows = [partplan.Option("letter", 6.0, True, n=1, pages=2), partplan.Option("ledger", 8.0, True, n=2, pages=3)]
        seen = {}

        def table(item, data, built, nm, trial=False, show_all=True):
            seen["show_all"] = show_all
            return rows
        data = {"id": "2026-12-0001", "built": {"parts": [{"part": "A"}]}}
        with mock.patch.object(cli_items, "_item_or_die", return_value=Path("/x")), \
                mock.patch.object(cli_items, "load_item", return_value=data), \
                mock.patch.object(cli_items, "plan_names", return_value=["A"]), \
                mock.patch.object(cli_items, "plan_table", side_effect=table), \
                mock.patch.object(cli_items, "part_layout", return_value={}), \
                mock.patch.object(partplan, "best_rows", return_value={1}), \
                mock.patch.object(partplan, "as_built", side_effect=lambda o, old, lay: False), \
                contextlib.redirect_stdout(io.StringIO()):
            a = argparse.Namespace(id="2026-12-0001", words=["A"], group=None, all=False, rows_out={})
            cli_items.cmd_plan.__wrapped__(a) if hasattr(cli_items.cmd_plan, "__wrapped__") else cli_items.cmd_plan(a)
        self.assertFalse(seen["show_all"])
        self.assertEqual([(r["n"], r["default"]) for r in a.rows_out["A"]], [(1, True), (2, False)])

    def test_f_group_asks_nothing_and_gives_the_trial_for_the_page(self):
        """G7 (0.60.0): `f --group T=1,2` runs the trial as `plan --group` and asks no
        plan.option (a trial saves nothing); plan_menu gives its rows for the next menu."""
        from partitor import cli_items, cli_main
        calls = []

        def fake(a):
            calls.append(list(a.group))
            a.trial_out["T"] = {"parts": ["A", "B"], "options": [self.ROW], "left_out": ""}
            return 0
        s = self.ask(["1"])
        got = {}
        with mock.patch.object(cli_items, "cmd_plan", side_effect=fake):
            s.run(lambda: got.update(cli_main.plan_menu(self.iid, ["--group", "T=1,2"])))
        self.assertEqual(s.asked, [])
        self.assertEqual(calls, [["T=1,2"]])
        self.assertEqual(got, {"groups": [{"name": "T", "keep": "T=1,2", "parts": ["A", "B"],
                                           "options": [self.ROW], "left_out": ""}]})

    def test_f_group_takes_a_name_with_a_space(self):
        """The page sends the name as it is typed: `f --group High voices=1,2`."""
        from partitor import cli_items, cli_main
        calls = []
        for text, want in (("--group High voices=1,2", ["High voices=1,2"]),
                           ("--group Viola d'amore=1, 2", ["Viola d'amore=1, 2"]),
                           ("--group High voices=1,2 --group Low=3", ["High voices=1,2", "Low=3"]),
                           ('--group "High voices=1,2" --all', ["High voices=1,2"]),
                           ("--group=T=1,2", ["T=1,2"])):
            with mock.patch.object(cli_items, "cmd_plan", side_effect=lambda a: calls.append((a.words, a.group)) or 0):
                self.ask([]).run(lambda text=text: cli_main.plan_menu(self.iid, text.split()))
            self.assertEqual(calls.pop(), ([], want), text)

    def test_a_trial_that_builds_nothing_gives_no_trial(self):
        from partitor import cli_items, cli_main
        got = {"x": 1}
        with mock.patch.object(cli_items, "cmd_plan", return_value=1):
            self.ask([]).run(lambda: got.update(y=cli_main.plan_menu(self.iid, ["--group", "T=1,2"])))
        self.assertEqual(got["y"], {})

    def test_cmd_plan_gives_the_rows_of_each_trial_group(self):
        """G7: the trial branch of cmd_plan fills trial_out with the parts of the group and every
        option (with `default`), as plan_menu fills rows_out for a part (G6)."""
        from partitor import cli_items, partplan
        rows = [partplan.Option("letter", 6.0, True, n=1, pages=2), partplan.Option("ledger", 8.0, True, n=2, pages=3)]
        tmp = Path(self.tmp.name) / "trial"
        tmp.mkdir()
        tdata = {"groups": {"T": ["A", "B"]}, "built": {"parts": [{"part": "T"}]}}
        data = {"id": "2026-12-0001"}
        with mock.patch.object(cli_items, "_item_or_die", return_value=Path("/x")), \
                mock.patch.object(cli_items, "load_item", return_value=data), \
                mock.patch.object(cli_items, "plan_trial", return_value=(tmp, tdata, ["T"])), \
                mock.patch.object(cli_items, "plan_table", return_value=rows), \
                mock.patch.object(cli_items, "part_layout", return_value={}), \
                mock.patch.object(partplan, "best_rows", return_value={1}), \
                mock.patch.object(partplan, "as_built", side_effect=lambda o, old, lay: False), \
                contextlib.redirect_stdout(io.StringIO()):
            a = argparse.Namespace(id="2026-12-0001", words=[], group=["T=1,2"], all=False, trial_out={})
            getattr(cli_items.cmd_plan, "__wrapped__", cli_items.cmd_plan)(a)
        self.assertEqual(a.trial_out["T"]["parts"], ["A", "B"])
        self.assertEqual([(r["n"], r["default"]) for r in a.trial_out["T"]["options"]], [(1, True), (2, False)])
        self.assertEqual(a.trial_out["T"]["left_out"], "")
        self.assertFalse(tmp.exists())                              # the temporary copy is thrown away

    def test_plan_without_the_menu_gives_no_trial_data(self):
        """`partitor plan --group` (no trial_out) prints as before (G0)."""
        from partitor import cli_items
        tmp = Path(self.tmp.name) / "trial"
        tmp.mkdir()
        with mock.patch.object(cli_items, "_item_or_die", return_value=Path("/x")), \
                mock.patch.object(cli_items, "load_item", return_value={"id": "2026-12-0001"}), \
                mock.patch.object(cli_items, "plan_trial", return_value=(tmp, {"groups": {"T": ["A", "B"]},
                                  "built": {"parts": [{"part": "T"}]}}, ["T"])), \
                mock.patch.object(cli_items, "plan_table", return_value=None) as table, \
                contextlib.redirect_stdout(io.StringIO()):
            a = argparse.Namespace(id="2026-12-0001", words=[], group=["T=1,2"], all=False)
            getattr(cli_items.cmd_plan, "__wrapped__", cli_items.cmd_plan)(a)
        self.assertEqual(table.call_count, 1)
        self.assertFalse(hasattr(a, "trial_out"))


@needs_deps
class ItemMenuDataTest(_Base):
    def menu(self, answers_, **patch):
        from partitor import cli_main
        s = self.ask(answers_)
        with mock.patch.multiple(cli_main, **patch) if patch else contextlib.nullcontext():
            out = s.run(cli_main.item_menu, self.item)
        return s, out

    def test_the_menu_sends_the_outputs_and_the_history(self):
        data = pt.load_item(self.item)
        data["groups"] = {"Low": ["B", "C"]}
        data["skip"] = ["C"]
        data["analysed_by"] = pt.VERSION                            # no note "a new analysis finds more"
        pt.save_item(self.item, data)
        s, _ = self.menu([""])
        d = s.q("item.menu")[0].data
        self.assertEqual(d["outputs"], [
            {"number": 1, "name": "A", "extracted": True, "group": False},
            {"number": 2, "name": "B", "extracted": True, "group": False},
            {"number": 3, "name": "C", "extracted": False, "group": False},
            {"number": 4, "name": "Low", "extracted": True, "group": True}])
        self.assertGreaterEqual(d["history_count"], 1)
        self.assertEqual(d["history"][0]["n"], d["history_count"])     # newest first
        self.assertTrue(d["history"][0]["line"].startswith(str(d["history_count"])))
        self.assertEqual(len(d["history"]), d["history_count"])     # every entry (G10, 0.54.0)
        self.assertEqual(d["history_shown"], 20)
        self.assertEqual(d["notes"], [])                             # nothing printed before the menu

    def test_a_trial_is_in_the_next_menu_only(self):
        """G7 (0.60.0): the rows of `f --group` are data.trial of the menu after it, and of no
        other menu (the page shows them once; Keep this group saves the group)."""
        trial = {"groups": [{"name": "T", "keep": "T=1,2", "parts": ["A", "B"], "options": [], "left_out": ""}]}
        pm = mock.Mock(return_value=trial)
        s, _ = self.menu(["f --group T=1,2", "zz", ""], plan_menu=pm)
        menus = [q.data for q in s.q("item.menu")]
        self.assertEqual(len(menus), 3)
        self.assertNotIn("trial", menus[0])
        self.assertEqual(menus[1]["trial"], trial)
        self.assertNotIn("trial", menus[2])
        pm.assert_called_once_with(self.iid, ["--group", "T=1,2"])

    def test_the_menu_sends_every_history_entry_beyond_20(self):
        """G10 (0.54.0): the page can show the whole history, as `partitor history ID`."""
        from partitor import cli_review
        from partitor.history import read_history
        from partitor.library import HISTORY_NAME, item_file
        data = pt.load_item(self.item)
        for k in range(25):
            data["title"] = f"Title {k}"
            pt.save_item(self.item, data, what=f"title {k}")
        n = len(read_history(item_file(self.item, HISTORY_NAME)))
        self.assertGreater(n, cli_review.HISTORY_SHOWN)
        d = cli_review.history_data(self.item)
        self.assertEqual((len(d["history"]), d["history_count"]), (n, n))
        self.assertEqual([e["n"] for e in d["history"]], sorted((e["n"] for e in d["history"]), reverse=True))

    def test_the_notes_before_the_menu_are_in_its_data(self):
        """G18 (0.54.0): the note "a new analysis finds more" (record.analyse_note) goes with the
        item.menu data; the CLI prints it as before. The test patches its own key in."""
        from partitor import record
        data = pt.load_item(self.item)
        data["analysed_by"] = "0.1.0"
        pt.save_item(self.item, data)
        record.new_command()                                          # the note prints once per command
        with mock.patch.dict(record.DERIVED_SINCE, {"clefs": "9.0.0"}, clear=True):
            s, out = self.menu([""])
            note = record.analyse_note(pt.load_item(self.item))
        self.assertIn("can find more on this piece (clefs)", note)
        self.assertEqual(s.q("item.menu")[0].data["notes"], [{"kind": "note", "text": note}])
        self.assertIn(note, out)                                      # the printed text stays
        with mock.patch.dict(record.DERIVED_SINCE, {}, clear=True):
            s, _ = self.menu([""])
        self.assertEqual(s.q("item.menu")[0].data["notes"], [])

    def test_z_n_takes_back_change_n_after_the_question(self):
        data = pt.load_item(self.item)
        before = data["parts"]
        data["parts"] = ["A", "B2", "C"]
        pt.save_item(self.item, data)
        from partitor.history import read_history
        from partitor.library import HISTORY_NAME, item_file
        entry = read_history(item_file(self.item, HISTORY_NAME))[-1]["n"]
        data = pt.load_item(self.item)
        data["title"] = "Other"
        pt.save_item(self.item, data)
        s, out = self.menu([f"z {entry}", "y", ""])
        self.assertIn(f"change {entry}:", out)
        self.assertEqual(len(s.q("history.back")), 1)
        self.assertEqual(pt.load_item(self.item)["parts"], before)
        self.assertEqual(pt.load_item(self.item)["title"], "Other")            # a later change stays

    def test_z_n_of_no_entry_says_so_and_z_alone_takes_back_the_last(self):
        _, out = self.menu(["z 99", ""])
        self.assertIn("history:  no change 99", out)
        from partitor import cli_main
        with mock.patch.object(cli_main, "take_back_last") as last:
            self.menu(["z", ""])
        self.assertEqual(last.call_count, 1)

    def test_menu_s_prints_the_settings_and_sends_them_as_data(self):
        data = pt.load_item(self.item)
        pt.apply_set(data, ["A:gap=11"])
        pt.save_item(self.item, data)
        s, out = self.menu(["s", "", ""])
        self.assertIn("accepts", out)                              # settings_lines, as set ID prints
        d = s.q("item.set")[0].data
        keys = {k["key"]: k for k in d["keys"]}
        self.assertEqual(keys["paper"]["kind"], "choice")
        self.assertEqual(keys["paper"]["choices"], ["letter", "a4", "ledger"])
        self.assertEqual((keys["gap"]["kind"], keys["gap"]["min"], keys["gap"]["max"]), ("number", 1.0, 40.0))
        self.assertTrue(keys["gap"]["part"])
        self.assertFalse(keys["large"]["part"])
        self.assertEqual(keys["pages"]["kind"], "text")
        self.assertNotIn("title", keys)                            # the t menu has the metadata
        self.assertEqual(d["parts"][0], {"name": "A", "values": {"gap": 11.0}})

    def test_the_answer_of_the_settings_form_is_taken_by_set(self):
        self.menu(["s", "'A:gap=12' paper=a4", ""])
        data = pt.load_item(self.item)
        self.assertEqual(data["layout"]["paper"], "a4")
        self.assertEqual(data["layout"][pt.PART_LAYOUT_KEY]["A"]["gap"], 12.0)

    def test_a_refused_setting_asks_the_form_again_with_the_error(self):
        # P-590: set refuses a value (_die); the form asks again with the error (data.error),
        # it does not close for the item menu with the error only in the output
        before = pt.load_item(self.item).get("layout")
        s, out = self.menu(["s", "paper=a9", "paper=a4", ""])
        qs = s.q("item.set")
        self.assertEqual(len(qs), 2, [q.key for q in s.asked])
        self.assertNotIn("error", qs[0].data)
        self.assertIn("set:", qs[1].data["error"]); self.assertIn("paper", qs[1].data["error"])
        self.assertIn("ERROR:", out)                                    # the terminal says it as before
        self.assertEqual(pt.load_item(self.item)["layout"]["paper"], "a4")    # the second answer is taken
        self.assertNotEqual(before, pt.load_item(self.item)["layout"])

    def test_a_refused_ambitus_asks_the_ambitus_form_again_with_the_error(self):
        # P-590: the same for the ambitus form (menu k): a range that set refuses
        s, out = self.menu(["k", "1", "Q9-ZZ", "", ""])
        qs = s.q("ambitus.part")
        self.assertEqual(len(qs), 2, [q.key for q in s.asked])
        self.assertNotIn("error", qs[0].data)
        self.assertIn("set:", qs[1].data["error"])
        self.assertIn("ERROR:", out)


@needs_deps
class AskSystemAgainTest(_Base):
    def names(self, answers_):
        from partitor import cli_parts
        s = self.ask(answers_)
        out = s.run(cli_parts.cmd_parts, argparse.Namespace(id=self.iid, build=False))
        return s, out

    def test_s_system_asks_it_again_after_the_names_with_its_map_as_the_suggestion(self):
        data = pt.load_item(self.item)
        data["systems"][1]["map"] = ["A", "C"]
        data["systems"][1].pop("suggest", None)
        pt.save_item(self.item, data)
        s, out = self.names(["s p1.s1", "", "1 2 3", ""])
        self.assertIn("p1.s1: asked again after the names (Enter)", out)
        sysq = s.q("parts.staff_numbers")
        self.assertEqual([q.data["system"] for q in sysq[:1]], ["p1.s1"])
        self.assertEqual([st["suggest"] for st in sysq[0].data["staves"]], ["1", "2", "3"])
        self.assertEqual(pt.load_item(self.item)["systems"][0]["map"], ["A", "B", "C"])

    def test_s_takes_the_number_of_the_system_and_puts_a_dropped_system_back(self):
        from partitor import cli_parts
        from partitor.library import drop_systems
        data = pt.load_item(self.item)
        drop_systems(data, ["p1.s1"])
        self.assertEqual(cli_parts.ask_system_again(data, "1"), "")
        self.assertNotIn("p1.s1", data.get("systems_drop") or [])
        self.assertEqual(data["systems"][0]["map"], ["?", "?", "?"])

    def test_an_unknown_system_and_s_with_other_items_are_refused(self):
        from partitor import cli_parts
        data = pt.load_item(self.item)
        self.assertEqual(cli_parts.ask_system_again(data, "p9.s9"), "no system p9.s9 (p1.s1, or 1-2)")
        _, out = self.names(["s p1.s1;1=X", ""])
        self.assertIn("give s SYSTEM alone", out)
        self.assertEqual(pt.load_item(self.item)["parts"], ["A", "B", "C"])

    def test_the_names_data_has_the_systems_and_the_staves_of_each_part(self):
        from partitor import cli_parts
        data = pt.load_item(self.item)
        data["systems"][1]["map"] = ["A", "A"]
        d = cli_parts.parts_data(data)
        self.assertEqual([p["staves"] for p in d["parts"]], [2, 1, 1])
        self.assertEqual(d["systems"][0], {"id": "p1.s1", "where": cli_parts.system_where(data, data["systems"][0]),
                                           "staves": 3, "map": ["A", "B", "C"], "dropped": False})


if __name__ == "__main__":
    unittest.main()
