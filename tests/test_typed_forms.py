# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Nathan Wilkes and partitor contributors
"""Forms in place of typed answers (0.50.0, DESIGN.md §12.6): the data that the questions send to
a page (ambitus.check, the bar questions, bars.menu, cues.cue, pages.move, short.part, parts.names
joins, parts.drop_above), and the new answers `unjoin p5:4` (parts.names), `clear` (pages.move)
and `pieces` (new.pages)."""
import argparse
import os
import sys
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

from support import needs_deps, pt, setUpModule, tearDownModule  # noqa: E402,F401
from test_menu_actions import _Base  # noqa: E402

sys.path.insert(0, os.path.join(os.path.dirname(HERE), "lib"))

GEOM = {"page": 1, "h": 1000.0, "staves": [[100.0, 200.0, 240.0], [100.0, 300.0, 340.0], [100.0, 400.0, 440.0]]}


def _with_geom(data):
    """Both systems on source page 1, the proof of page 1; a staff space of 10 units."""
    data["pages"] = "1-1"
    for k, e in enumerate(data["systems"]):
        g = {**GEOM, "staves": [[x0, top + 400 * k, bot + 400 * k] for x0, top, bot in GEOM["staves"]][:e["staves"]]}
        e["geom"] = g
    return data


class AnswerFormsTest(unittest.TestCase):
    def test_the_new_answers_have_forms_of_the_page(self):
        from partitor import answers
        self.assertEqual(answers.forms_of("parts.names", "unjoin p5:4"), ["unjoin"])
        self.assertEqual(answers.forms_of("pages.move", "clear"), ["clear"])
        self.assertEqual(answers.forms_of("pages.move", "26=1"), ["move"])
        self.assertEqual(answers.forms_of("new.pages", "pieces"), ["pieces"])
        for key in ("ambitus.check", "ambitus.value", "cues.cue", "pages.move", "bars.menu"):
            with self.subTest(key=key):
                self.assertFalse([f.id for f in answers.ANSWERS[key] if "(0.50.0)" in f.why])


@needs_deps
class AmbitusCheckTest(_Base):
    def test_the_question_sends_the_part_its_side_range_doubt_and_candidates(self):
        from partitor import cli_parts
        rep = {"doubts": ["high E5 (bar 2 (page 1, system 1)): seen once"], "sides": ["high"],
               "suggest": "C4-E5", "why": "w"}
        s = self.ask(["k"])
        with mock.patch.object(cli_parts, "ambitus_report", return_value=rep):
            s.run(cli_parts.confirm_ambitus, self.item)
        d = s.q("ambitus.check")[0].data
        self.assertEqual({k: d[k] for k in ("part", "side", "range", "doubt")},
                         {"part": "A", "side": "high", "range": "none", "doubt": "seen once"})
        self.assertIn("place", d)
        self.assertIsInstance(d["cands"], list)
        self.assertEqual(pt.load_item(self.item)["ambitus"]["A"]["from"], "auto")       # k keeps it

    def test_off_and_a_range_are_set(self):
        from partitor import cli_parts
        rep = {"doubts": ["low C4 (bar 1): seen once"], "sides": ["low"], "suggest": "", "why": ""}
        for answer, want in (("off", "off"), ("D4-G5", "operator")):
            with self.subTest(answer=answer):
                self.tearDown()
                self.setUp()
                s = self.ask([answer])
                with mock.patch.object(cli_parts, "ambitus_report", return_value=rep):
                    s.run(cli_parts.confirm_ambitus, self.item)
                self.assertEqual(s.q("ambitus.check")[0].data["side"], "low")
                self.assertEqual(pt.load_item(self.item)["ambitus"]["A"]["from"], want)


@needs_deps
class PlacesTest(_Base):
    def setUp(self):
        super().setUp()
        data = _with_geom(pt.load_item(self.item))
        pt.save_item(self.item, data)

    def test_bar_place_is_the_bar_box_or_a_line_at_its_percent(self):
        from partitor import cli_bars
        data = pt.load_item(self.item)
        sy = data["systems"]
        self.assertEqual(cli_bars.bar_place(data, sy, {}, "p1.s1", 2),
                         {"page": 0, "x0": 0.3, "x1": 0.5, "top": 0.2, "bottom": 0.44})
        p = cli_bars.bar_place(data, sy, {}, "p1.s1", 2, 50)
        self.assertEqual((p["x0"], p["x1"]), (0.4, 0.4))
        self.assertIsNone(cli_bars.bar_place(data, sy, {}, "p1.s1", 9))
        self.assertIsNone(cli_bars.bar_place(data, sy, {}, "p9.s9", 1))

    def test_the_split_question_sends_the_place_of_its_bar(self):
        from partitor import cli_bars
        data = pt.load_item(self.item)
        data["bar_rules"] = {"pickup": [], "split": ["p1.s1:1"], "fix": {}}
        data.pop("bar_rules_status", None)
        pt.save_item(self.item, data)
        s = self.ask(["n"])
        s.run(cli_bars.confirm_bar_rules, self.item)
        q = s.q("bars.split")
        self.assertEqual(len(q), 1)
        self.assertEqual(q[0].data, {"system": "p1.s1", "at": cli_bars.bar_place(data, data["systems"], {}, "p1.s1", 2)})

    def test_the_pickup_question_sends_the_place_of_the_first_bar(self):
        from partitor import cli_bars
        data = pt.load_item(self.item)
        data["bar_rules"] = {"pickup": ["p1.s1"], "split": [], "fix": {}}
        data.pop("bar_rules_status", None)
        pt.save_item(self.item, data)
        s = self.ask(["i"])
        s.run(cli_bars.confirm_bar_rules, self.item)
        q = s.q("bars.pickup")
        self.assertEqual(len(q), 1)
        self.assertEqual(q[0].data, {"system": "p1.s1", "at": cli_bars.bar_place(data, data["systems"], {}, "p1.s1", 1)})
        self.assertIsNotNone(q[0].data["at"])
        self.assertEqual(pt.load_item(self.item)["bar_rules"]["incipit"], ["p1.s1"])   # the answer works as before

    def test_system_view_is_the_system_with_a_margin(self):
        from partitor import cli_parts
        from partitor.proof import system_view
        data = pt.load_item(self.item)
        v = system_view(data, data["systems"][0])
        self.assertEqual(v, {"page": 0, "top": 0.112, "bottom": 0.528})
        self.assertEqual(cli_parts.system_data(data, data["systems"][0], 1, 2)["view"], v)   # the same box
        self.assertIsNone(system_view(data, {"id": "p1.s9"}))

    def test_the_drop_question_sends_the_systems_above_the_title_and_their_boxes(self):
        from partitor import cli_parts
        from partitor.proof import system_view
        data = pt.load_item(self.item)
        data["systems"][1]["title_above"] = True
        data["systems"][0].pop("restart", None)             # a movement start before the title: no question
        pt.save_item(self.item, data)
        s = self.ask(["n"])
        with mock.patch.object(cli_parts, "annotate_proof"):
            s.run(cli_parts.offer_title_drop, self.item)
        q = s.q("parts.drop_above")
        self.assertEqual(len(q), 1)
        self.assertEqual(q[0].data, {"systems": ["p1.s1"], "views": [system_view(data, data["systems"][0])]})


class BarMenuDataTest(unittest.TestCase):
    def test_the_menu_data_has_the_systems_and_the_bars_that_complete_the_bar_before(self):
        from partitor import cli_bars
        sy = [{"id": "p1.s1", "staves": 1, "bars": 3, "widths": [10, 10, 10], "bar_nums": [1, 2, 3]},
              {"id": "p1.s2", "staves": 1, "bars": 2, "widths": [10, 10], "bar_nums": [4, 5], "restart": True},
              {"id": "p2.s1", "staves": 1, "bars": 2, "widths": [10, 10], "bar_nums": [1, 2]}]
        rules = {"pickup": ["p1.s2"], "split": ["p2.s1:1"], "fix": {"p2.s1": 1}}
        d = cli_bars.menu_data(sy, sy, rules, [], cli_bars._proof_base({"systems": sy}, {}), False,
                               cands=["p1.s1:2", "p2.s1:1"])
        self.assertEqual(d["systems"][0], {"n": 1, "id": "p1.s1", "where": "page 1, system 1", "first": "1",
                                           "pickup": False, "incipit": False, "movement": True, "fixed": False})
        self.assertEqual([(r["movement"], r["pickup"], r["fixed"]) for r in d["systems"][1:]],
                         [(True, True, False), (False, False, True)])
        self.assertEqual(d["completes"], [{"cmd": "s 1:3", "system": "p1.s1", "bar": "3", "on": False},
                                          {"cmd": "s 3:2", "system": "p2.s1", "bar": "2", "on": True}])
        self.assertEqual(cli_bars.menu_data(sy, sy, {}, [], cli_bars._proof_base({"systems": sy}, {}),
                                            False)["completes"], [])


@needs_deps
class CueDataTest(_Base):
    def test_the_cue_question_sends_the_parts_the_long_rests_and_the_cues(self):
        from partitor import cli_cues
        data = pt.load_item(self.item)
        self.assertEqual(cli_cues.add_cue(data, "A", "2=3-4"), "")
        pt.save_item(self.item, data)
        rests = [{"first": 2, "last": 4, "n": 3, "letters": []}]
        s = self.ask([""])
        with mock.patch.object(cli_cues, "rest_rows", return_value=rests), \
                mock.patch.object(cli_cues, "prune_cues", return_value=[]):
            s.run(cli_cues.cmd_cues, argparse.Namespace(id=self.iid, build=False, part="A"))
        d = s.q("cues.cue")[0].data
        self.assertEqual(d["target"], "A")
        self.assertEqual(d["parts"], [{"number": 1, "name": "A"}, {"number": 2, "name": "B"}, {"number": 3, "name": "C"}])
        self.assertEqual(d["rests"], rests)
        self.assertEqual(d["cues"], [{"n": 1, "text": cli_cues.cues.entry_text(data["cues"]["A"][0])}])
        self.assertEqual((d["others"], d["error"]), ([], ""))        # a part given: no part list after it

    def test_from_the_part_list_the_data_names_the_other_parts_and_the_error_of_the_last_line(self):
        from partitor import cli_cues
        s = self.ask(["1", "1=2", ""])
        with mock.patch.object(cli_cues, "rest_rows", return_value=None):
            s.run(cli_cues.cmd_cues, argparse.Namespace(id=self.iid, build=False, part=None))
        q = s.q("cues.cue")
        self.assertEqual(q[0].data["others"], ["B", "C"])
        self.assertEqual(q[0].data["rests"], [])
        self.assertEqual(q[1].data["error"], "A cannot cue itself")

    def test_rest_table_is_made_from_the_rest_rows(self):
        from partitor import cli_cues
        rows = [{"first": 2, "last": 9, "n": 8, "letters": ["B at bar 5"]}]
        with mock.patch.object(cli_cues, "rest_rows", return_value=rows):
            out = cli_cues.rest_table(None, {}, "A")
        self.assertIn("bars 2-9  (8 bars)", out[0])
        self.assertIn("holds letter B at bar 5", out[0])
        with mock.patch.object(cli_cues, "rest_rows", return_value=None):
            self.assertIn("no built systems of A", cli_cues.rest_table(None, {}, "A")[0])


@needs_deps
class PagesMoveTest(_Base):
    ROWS = [{"page": "1", "bars": "1-20", "systems": 6, "room": 0.0, "turn": "PLAYING", "manual": False,
             "pin": False, "move": True}]

    def menu(self, answers_):
        from partitor import cli_main
        calls = []

        def pages(a):
            calls.append(a)
            if getattr(a, "rows_out", None) is not None:
                a.rows_out[:] = self.ROWS
            return 0
        s = self.ask(answers_)
        with mock.patch.object(cli_main, "cmd_pages", side_effect=pages):
            s.run(cli_main.item_menu, self.item)
        return s, calls

    def test_the_move_question_sends_the_pages_of_the_part(self):
        s, calls = self.menu(["m A", "", ""])
        self.assertEqual(s.q("pages.move")[0].data, {"part": "A", "pages": self.ROWS})
        self.assertEqual(len(calls), 1)

    def test_clear_clears_the_page_breaks_and_a_move_moves(self):
        _, calls = self.menu(["m A", "clear", ""])
        self.assertEqual((calls[1].clear, calls[1].move), (True, []))
        _, calls = self.menu(["m A", "2=1", ""])
        self.assertEqual((calls[1].clear, calls[1].move), (False, ["2=1"]))

    def test_page_rows_are_the_rows_of_the_table(self):
        from partitor import cli_items
        rows = [{"page": "1", "first": 1, "last": 20, "systems": 6, "free": 0.04, "turn": None, "manual": True,
                 "role": "page"},
                {"page": "2", "first": 21, "last": None, "systems": 2, "free": 2.5, "turn": None, "manual": False,
                 "pin": True, "role": "page"}]
        with mock.patch.object(cli_items, "_turn_word", side_effect=["PLAYING", "end"]):
            got = cli_items.page_rows(rows)
        self.assertEqual(got[0], {"page": "1", "bars": "1-20", "systems": 6, "room": 0.0, "turn": "PLAYING",
                                  "manual": True, "pin": False, "move": True})
        self.assertEqual((got[1]["bars"], got[1]["pin"], got[1]["move"]), ("21-", True, False))


@needs_deps
class ShortNamesTest(_Base):
    def test_the_part_question_sends_each_part_with_its_short_name(self):
        from partitor import cli_parts
        data = pt.load_item(self.item)
        pt.apply_set(data, ["B:short=Bb."])
        pt.save_item(self.item, data)
        s = self.ask([""])
        s.run(cli_parts.short_menu, pt.load_item(self.item))
        d = s.q("short.part")[0].data
        self.assertEqual([p["name"] for p in d["parts"]], ["A", "B", "C"])
        self.assertEqual((d["parts"][1]["short"], d["parts"][1]["own"]), ("Bb.", True))
        self.assertFalse(d["parts"][0]["own"])


@needs_deps
class UnjoinTest(_Base):
    def setUp(self):
        super().setUp()
        data = pt.load_item(self.item)
        data["system_joins"] = ["p1:3"]
        pt.save_item(self.item, data)

    def names(self, answers_):
        from partitor import cli_parts
        s = self.ask(answers_)
        with mock.patch.object(cli_parts, "reanalyse", return_value=0) as again:
            out = s.run(cli_parts.rename_parts, self.item)
        return s, out, again

    def test_unjoin_asks_then_takes_the_join_back_and_analyses_again(self):
        s, out, again = self.names(["unjoin p1:3", "y", ""])
        self.assertEqual(len(s.q("analyse.again")), 1)
        self.assertNotIn("system_joins", pt.load_item(self.item))
        self.assertEqual(again.call_count, 1)
        self.assertIn("join:  p1:3 taken back; analysing again", out)

    def test_no_keeps_the_join_and_an_unknown_join_is_refused(self):
        _, out, again = self.names(["unjoin p1:3", "n", ""])
        self.assertIn("p1:3: still joined", out)
        self.assertEqual(pt.load_item(self.item)["system_joins"], ["p1:3"])
        self.assertEqual(again.call_count, 0)
        s, out, _ = self.names(["unjoin p2:1", ""])
        self.assertIn("p2:1 is not joined (joins: p1:3)", out)
        self.assertEqual(s.q("analyse.again"), [])
        _, out, _ = self.names(["unjoin p1:3;1=X", ""])
        self.assertIn("give unjoin p5:4 alone", out)

    def test_the_names_data_lists_the_joins(self):
        from partitor import cli_parts
        d = cli_parts.parts_data(pt.load_item(self.item))
        self.assertEqual(d["joins"], [{"cut": "p1:3", "where": "page 1, below staff 3"}])


@needs_deps
class JoinRestoreTest(_Base):
    """Fix (0.50.0): the names from before a join are the names of the label reference
    (reference_names, 0.48.0). Their count is the staff count of that system, not of the fullest
    one: a choir that starts later made them "not fit", and the names and maps were lost."""

    def test_the_names_of_the_label_reference_fit_when_a_later_system_has_more_staves(self):
        from partitor import cli_parts
        data = pt.load_item(self.item)
        data["systems"][0]["labels"] = ["A", "B", "C"]
        data["systems"][1].update(staves=4, map=["A", "B", "C", "D"], clefs=["G2", "C4", "F4", "F4"])
        data["systems"][1].pop("suggest", None)
        data["parts"] = ["A", "B", "C", "D"]
        data["join_restore"] = {"cut": "p1:3", "names": "A,B,C", "parts": ["A", "B", "C", "D"]}
        pt.save_item(self.item, data)
        self.assertEqual(cli_parts.reference_names(data), "A,B,C")

        def detect(item, pages, title, composer, names):     # the analysis takes the names of its reference
            d = pt.load_item(item)
            d["parts"] = list(dict.fromkeys(names.split(",")))
            for e in d["systems"]:
                e["map"] = ["?"] * int(e["staves"])
            pt.save_item(item, d)
            return 0
        s = self.ask([])
        with mock.patch("partitor.build.run_detect", side_effect=detect), \
                mock.patch.object(cli_parts, "proof_from_preview"):
            out = s.run(cli_parts.reanalyse, self.item)
        self.assertIn("join:  names and settings from before the join are back", out)
        self.assertNotIn("do not fit", out)
        self.assertEqual(pt.load_item(self.item)["parts"], ["A", "B", "C", "D"])


    def test_a_reference_asked_again_gives_its_suggestion_as_the_names(self):
        from partitor import cli_parts
        data = pt.load_item(self.item)
        data["systems"][0]["labels"] = ["A", "B", "C"]
        data["systems"][1].update(staves=4, map=["A", "B", "C", "C"], clefs=["G2", "C4", "F4", "F4"])
        self.assertEqual(cli_parts.ask_system_again(data, "p1.s1"), "")       # s p1.s1: ? for each staff
        self.assertEqual(data["systems"][0]["map"], ["?", "?", "?"])
        self.assertEqual(cli_parts.reference_names(data), "A,B,C")            # not the 4 of the fullest map
        data["systems"][0]["suggest"] = ["A", "?", "C"]                       # no full suggestion: as before
        self.assertEqual(cli_parts.reference_names(data), "A,B,C,C")

@needs_deps
class PiecesTest(_Base):
    def test_pieces_reads_the_pdf_then_asks_the_pages_again_with_the_pieces(self):
        import pymupdf
        from partitor import build, cli_items
        doc = pymupdf.open()
        doc.new_page()
        doc.save(str(self.lib / "inbox" / "a.pdf"))
        stop = RuntimeError("stop after the pages")
        s = self.ask(["", "pieces", "1-1"])
        with mock.patch.object(build, "find_pieces", return_value=([[0, 0, "Magnificat"]], [(0, True, "Magnificat")])), \
                mock.patch.object(cli_items, "suggest_meta", side_effect=stop):
            try:
                out = s.run(cli_items.cmd_new, argparse.Namespace(n=None))
            except RuntimeError:
                out = ""
        q = s.q("new.pages")
        self.assertEqual(len(q), 2)
        self.assertIsNone(q[0].data)
        self.assertEqual(q[1].data, {"pieces": [{"from": 1, "to": 1, "title": "Magnificat"}]})
        self.assertTrue(out == "" or "Magnificat" in out)

    def test_find_pieces_cuts_the_runs_of_music_at_a_title(self):
        from partitor import build
        res = [mock.Mock(page=k, music=m, title=t, gate=[]) for k, m, t in
               ((0, True, "A"), (1, True, ""), (2, False, ""), (3, True, ""), (4, True, "B"))]
        with mock.patch.object(build, "iter_pages", return_value=[(r, None) for r in res]), \
                mock.patch.object(build.pymupdf, "open", return_value=mock.Mock(page_count=5)):
            pieces, rows = build.find_pieces("x.pdf")
        self.assertEqual(pieces, [[0, 1, "A"], [3, 3, ""], [4, 4, "B"]])
        self.assertEqual(len(rows), 5)


@needs_deps
class FramedPlaceTest(_Base):
    """Q5 (P-704, P-715): synthetic scores that ask bars.add_barline, bars.keep_printed and
    parts.drop_above in `new`, each with the place that a page frames on the proof (`at`, `view`,
    `views`). Checked in Chromium on 2026-12-10: the frames hold the barline and the systems."""

    ANSWERS = {"new.composer": "A. Composer", "bars.add_barline": "n", "bars.keep_printed": "y",
               "parts.drop_above": "n", "new.build": "n"}

    def new(self, make):
        """Run `new` on the score that make draws; each question gets the answer of its key (else Enter)."""
        from partitor import cli_items
        make(str(self.lib / "inbox" / "s.pdf"))
        s = self.ask([])

        class Keyed(list):                     # _Ask pops the answers: give the one of each question's key
            def pop(self_, _i=0):
                q = s.asked[-1]
                return self.ANSWERS.get(q.key, "")

            def __bool__(self_):
                return len(s.asked) < 80
        s.left = Keyed()
        with mock.patch.dict(os.environ, {"PARTITOR_JOBS": "1"}):
            s.run(cli_items.cmd_new, argparse.Namespace(n=None, jobs=None))
        return s

    def test_two_uncertain_barlines_for_one_missing_bar_are_asked_with_their_place(self):
        from support import make_uncertain_barline_pdf
        s = self.new(make_uncertain_barline_pdf)
        add = s.q("bars.add_barline")
        self.assertEqual(len(add), 2, [q.key for q in s.asked])
        x = [q.data["at"]["x0"] * 792 / 612 for q in add]     # at: in units of the page height
        self.assertAlmostEqual(x[0], (110 + 232) / 612, delta=0.012)
        self.assertAlmostEqual(x[1], (110 + 266) / 612, delta=0.012)
        self.assertEqual({q.data["system"] for q in add}, {"p1.s1"})
        self.assertLess(add[0].data["at"]["top"], 170 / 792 + 0.01)
        keep = s.q("bars.keep_printed")
        self.assertEqual(len(keep), 1)
        self.assertEqual(keep[0].data["system"], "p1.s2")
        v = keep[0].data["view"]
        self.assertLess(v["top"], 452 / 792)                    # system 2: 452-632 pt of 792
        self.assertGreater(v["bottom"], 632 / 792)

    def test_a_title_low_on_the_page_asks_to_drop_the_systems_above_it(self):
        from support import make_low_title_pdf
        s = self.new(make_low_title_pdf)
        drop = s.q("parts.drop_above")
        self.assertEqual(len(drop), 1, [q.key for q in s.asked])
        self.assertEqual(drop[0].data["systems"], ["p1.s1"])
        v = drop[0].data["views"][0]
        self.assertLess(v["top"], 170 / 792)                    # system 1: 170-350 pt of 792
        self.assertGreater(v["bottom"], 350 / 792)


if __name__ == "__main__":
    unittest.main()
