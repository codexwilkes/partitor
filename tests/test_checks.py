# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Nathan Wilkes
"""Tests of the problem list (lib/partitor/checks.py, DESIGN.md §12.7)."""
import copy
import os
import sys
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

from support import needs_deps, pt, setUpModule, tearDownModule  # noqa: E402,F401


def score(**kw):
    """Two systems of one movement: the barlines count bar 5 at p1.s2, the score prints 3; two
    barlines of p1.s1 have no stroke. A third system, stroked, with one doubtful barline."""
    sy = [{"id": "p1.s1", "staves": 2, "map": ["A", "B"], "clefs": ["G2", "F4"], "bars": 4,
           "widths": [20.0] * 4, "restart": True, "weak": [0, 2], "anchors": [[0, 1]]},
          {"id": "p1.s2", "staves": 2, "map": ["A", "B"], "clefs": ["G2", "F4"], "bars": 4,
           "widths": [20.0] * 4, "anchors": [[0, 3]], "weak": []},
          {"id": "p2.s1", "staves": 2, "map": ["A", "B"], "clefs": ["G2", "F4"], "bars": 3,
           "widths": [20.0] * 3, "restart": True, "weak": [1], "anchors": [[0, 1]]}]
    d = {"id": "2026-12-0001", "parts": ["A", "B"], "systems": sy,
         "bar_rules": {"pickup": [], "split": [], "fix": {}}}
    d.update(kw)
    return d


def kinds(probs):
    return [p["kind"] for p in probs]


@needs_deps
class ProblemsTest(unittest.TestCase):
    def test_a_bar_count_difference_blocks_and_offers_the_doubtful_barlines(self):
        ps = pt.problems(score())
        p = ps[0]
        self.assertEqual((p["kind"], p["severity"], p["basis"], p["state"]),
                         ("bars.count", "blocks", "conflict", "open"))
        self.assertEqual(p["id"], "bars.count:p1.s2:5:3")
        self.assertIn("the barlines count bar 5", p["text"])
        self.assertEqual([f["answer"] for f in p["fixes"]], ["d 1:3", "d 1:1", "k 2"])
        self.assertTrue(p["fixes"][-1]["keep"])
        self.assertEqual({f["in"] for f in p["fixes"]}, {"bars.menu"})

    def test_kept_numbers_with_doubtful_barlines_before_them_stay_in_the_list(self):
        d = score()
        d["bar_rules"]["bars_ack"] = ["p1.s2:5:3"]
        ps = pt.problems(d)
        self.assertNotIn("bars.count", kinds(ps))
        p = next(p for p in ps if p["kind"] == "bars.kept")
        self.assertEqual(p["severity"], "harm")
        self.assertIn("2 barline(s) before it may be false", p["text"])
        self.assertEqual([f["answer"] for f in p["fixes"]], ["d 1:3", "d 1:1"])

    def test_kept_numbers_with_the_count_ahead_and_no_doubtful_barline_are_a_problem(self):
        # P-052: the parts print bars 3 and 4 twice (end of p1.s1, start of p1.s2); before,
        # this was not in the list at all
        d = score()
        d["systems"][0]["weak"] = []
        d["bar_rules"]["bars_ack"] = ["p1.s2:5:3"]
        ps = pt.problems(d)
        self.assertNotIn("bars.count", kinds(ps))
        p = next(p for p in ps if p["kind"] == "bars.kept")
        self.assertEqual((p["severity"], p["id"]), ("harm", "bars.kept:p1.s2:5:3"))
        self.assertIn("the parts show bars 3 to 4 twice", p["text"])
        self.assertIn("first and a second ending", p["text"])
        self.assertEqual([(f["answer"], f["in"]) for f in p["fixes"]], [("", "bars.menu")])

    def test_kept_numbers_with_the_count_behind_are_not_a_problem(self):
        d = score()
        d["systems"][0]["weak"] = []
        d["systems"][1]["anchors"] = [[0, 7]]          # the barlines count bar 5, the score prints 7
        d["bar_rules"]["bars_ack"] = ["p1.s2:5:7"]
        self.assertFalse({"bars.count", "bars.kept"} & set(kinds(pt.problems(d))))

    def test_a_doubtful_barline_outside_a_difference(self):
        ps = [p for p in pt.problems(score()) if p["kind"] == "bars.doubtful"]
        self.assertEqual([p["id"] for p in ps], ["bars.doubtful:p2.s1:2"])
        self.assertEqual(ps[0]["place"]["system"], "p2.s1")
        self.assertEqual([f["answer"] for f in ps[0]["fixes"]], ["d 3:2", "r 3:2"])

    def test_a_doubtful_barline_that_a_later_printed_number_checks_is_look(self):
        d = score()
        d["systems"].append({"id": "p2.s2", "staves": 2, "map": ["A", "B"], "clefs": ["G2", "F4"],
                             "bars": 2, "widths": [20.0] * 2, "weak": [], "anchors": [[0, 4]]})
        p = next(p for p in pt.problems(d) if p["kind"] == "bars.doubtful")
        self.assertEqual(p["severity"], "look")
        self.assertIn("probably real", p["text"])
        d["systems"][-1]["anchors"] = []                 # no printed number after it: harm
        d["pages"] = "1-2"
        d["systems"][2]["geom"] = {"page": 2, "h": 1000.0, "staves": [[100.0, 200.0, 240.0], [100.0, 300.0, 340.0]]}
        p = next(p for p in pt.problems(d) if p["kind"] == "bars.doubtful")
        self.assertEqual(p["severity"], "harm")
        b = p["place"]["box"]
        self.assertAlmostEqual(b["x1"] - b["x0"], .02, places=3)      # the barline, not its bars

    def test_a_confirmed_barline_is_not_doubtful(self):
        d = score()
        d["bar_rules"]["bars_real"] = [pt.format_bar_real(d["systems"][2], 1)]
        self.assertNotIn("bars.doubtful", kinds(pt.problems(d)))

    def test_no_doubtful_barline_in_a_score_without_strokes(self):
        d = score()
        for e in d["systems"]:
            e["weak"] = list(range(int(e["bars"]) - 1))
        self.assertNotIn("bars.doubtful", kinds(pt.problems(d)))

    def test_a_staff_without_a_part_blocks(self):
        d = score()
        d["systems"][2]["map"] = ["A", "?"]
        p = next(p for p in pt.problems(d) if p["kind"] == "system.parts")
        self.assertEqual((p["id"], p["severity"]), ("system.parts:p2.s1", "blocks"))
        self.assertIn("staff 2", p["text"])
        self.assertEqual(p["fixes"][0]["in"], "parts.staff_numbers")

    def test_an_odd_clef_one_problem_per_run_of_systems(self):
        d = score()
        d["systems"].append(copy.deepcopy(d["systems"][2]))
        d["systems"][-1]["id"] = "p2.s2"
        d["systems"].append(copy.deepcopy(d["systems"][2]))
        d["systems"][-1]["id"] = "p2.s3"
        d["systems"][1]["clefs"] = ["G2", "C4"]
        d["systems"][2]["clefs"] = ["G2", "C4"]
        d["systems"][4]["clefs"] = ["G8", "F4"]
        ps = [p for p in pt.problems(d) if p["kind"] == "clef.odd"]
        self.assertEqual([(p["id"], p["severity"]) for p in ps],
                         [("clef.odd:B:p1.s2", "harm"), ("clef.odd:A:p2.s3", "look")])
        self.assertIn("p1.s2 to p2.s1 (B): clef C4 was read", ps[0]["text"])
        self.assertIn("Only the octave", ps[1]["text"])

    def _odd_clef_score(self):
        """Part B (usual F4) has C4 on p1.s2 and p2.s2; F4 on p1.s1, p2.s1 and p2.s3: two runs."""
        d = score()
        for sid in ("p2.s2", "p2.s3"):
            d["systems"].append(copy.deepcopy(d["systems"][2]))
            d["systems"][-1]["id"] = sid
        d["systems"][1]["clefs"] = ["G2", "C4"]
        d["systems"][3]["clefs"] = ["G2", "C4"]
        return d

    def test_an_odd_clef_offers_the_clef_is_correct(self):
        ps = [p for p in pt.problems(self._odd_clef_score()) if p["kind"] == "clef.odd"]
        self.assertEqual([p["id"] for p in ps], ["clef.odd:B:p1.s2", "clef.odd:B:p2.s2"])
        f, = ps[0]["fixes"]
        self.assertEqual((f["label"], f["answer"], f["in"], f["part"], f.get("keep")),
                         ("The clef is correct (C4 for B)", "clef C4", "ambitus.part", "B", True))
        line = "\n".join(pt.problem_lines(ps))
        self.assertIn("The clef is correct (C4 for B): B, then clef C4 in the ambitus menu", line)

    def test_an_accepted_clef_closes_every_run_of_that_part_and_clef(self):
        d = self._odd_clef_score()
        d["ambitus"] = {"B": {"range": "", "from": "auto", "clefs_ok": ["C4"]}}
        self.assertNotIn("clef.odd", kinds(pt.problems(d)))
        d["systems"][4]["clefs"] = ["G2", "C3"]          # another clef of the same part stays a problem
        self.assertEqual([p["id"] for p in pt.problems(d) if p["kind"] == "clef.odd"], ["clef.odd:B:p2.s3"])
        d["ambitus"] = {"A": {"range": "", "from": "auto", "clefs_ok": ["C4"]}}   # another part: no effect
        self.assertEqual(len([p for p in pt.problems(d) if p["kind"] == "clef.odd"]), 3)

    def test_no_odd_clef_for_a_part_that_is_not_extracted(self):
        # it has no part file to make wrong, and no ambitus entry to keep "the clef is correct"
        d = self._odd_clef_score()
        self.assertTrue([p for p in pt.problems(d) if p["kind"] == "clef.odd"])
        d["skip"] = ["B"]
        self.assertNotIn("clef.odd", kinds(pt.problems(d)))

    def test_accept_clef_toggles_and_the_ambitus_keeps_it(self):
        from partitor import cli_parts
        d = self._odd_clef_score()
        self.assertTrue(cli_parts.accept_clef(d, "B", "C4"))
        self.assertEqual(d["ambitus"]["B"]["clefs_ok"], ["C4"])
        pt.refresh_ambitus(d)                            # each save refreshes the ambitus: the key stays
        self.assertEqual(d["ambitus"]["B"]["clefs_ok"], ["C4"])
        self.assertFalse(cli_parts.accept_clef(d, "B", "C4"))   # the same answer takes it back
        self.assertNotIn("clefs_ok", d["ambitus"]["B"])

    def test_the_ambitus_menu_takes_clef_and_saves_it(self):
        from partitor import cli_parts
        d = self._odd_clef_score()
        pt.refresh_ambitus(d)
        saved = []
        answers = iter(["B", "clef c4", "B", "clef X9", ""])
        with mock.patch.object(cli_parts, "ask", lambda *a, **k: next(answers)), \
                mock.patch.object(cli_parts, "_item_or_die", lambda i: i), \
                mock.patch.object(cli_parts, "load_item", lambda i: copy.deepcopy(saved[-1] if saved else d)), \
                mock.patch.object(cli_parts, "save_item", lambda i, data, what="": saved.append(
                    (copy.deepcopy(data), what)) or None), \
                mock.patch.object(cli_parts, "ambitus_report", lambda *a: {"low": [], "high": [], "doubts": [], "sides": []}), \
                mock.patch.object(cli_parts, "staff_place", lambda *a: None), \
                mock.patch("builtins.print"):
            cli_parts.ambitus_menu(d)
        self.assertEqual(len(saved), 1)                  # X9 is no clef: not saved
        data, what = saved[0]
        self.assertEqual(data["ambitus"]["B"]["clefs_ok"], ["C4"])
        self.assertEqual(what, "B: clef C4 is right")

    def test_a_part_without_a_name_and_a_doubtful_ambitus(self):
        d = score(parts=["A", "Staff 2"], ambitus={"A": {"range": "C4-C6", "from": "auto"}})
        rep = {"doubts": ["high C6 (bar 3 (page 1, system 1)): seen once"], "sides": ["high"]}
        with mock.patch("partitor.checks.ambitus_report", return_value=rep):
            ps = pt.problems(d)
        self.assertIn("parts.name:Staff 2", [p["id"] for p in ps])
        p = next(p for p in ps if p["kind"] == "ambitus.doubt")
        self.assertEqual((p["id"], p["place"]["part"]), ("ambitus.doubt:A:high", "A"))
        self.assertIn("C4-C6 may be wrong", p["text"])

    def test_a_part_without_a_name_frames_its_first_staff(self):
        """UX diagnostic D2, D3: the problem "Staff 2 has no name" and the name form give the place
        of the part's first staff on the proof (fractions of the page height)."""
        d = score(parts=["A", "Staff 2"], pages="1-2")
        for e in d["systems"]:
            e["map"] = ["A", "Staff 2"]
        d["systems"][0]["geom"] = {"page": 1, "h": 1000, "staves": [[100, 200, 240], [100, 300, 340]]}
        want = {"system": "p1.s1", "page": 0, "x0": 0.1, "x1": 0.9, "top": 0.3, "bottom": 0.34}
        self.assertEqual(pt.staff_place(d, "Staff 2"), want)           # 4 bars of 20 spaces, space 10 px
        p = next(p for p in pt.problems(d) if p["kind"] == "parts.name")
        self.assertEqual((p["place"]["system"], p["place"]["page"], p["place"]["box"]),
                         ("p1.s1", 0, {k: want[k] for k in ("x0", "x1", "top", "bottom")}))
        self.assertEqual(pt.parts_data(d)["parts"][1]["place"], want)
        self.assertIsNone(pt.staff_place(d, "C"))                       # not in any system
        d["systems"][0].pop("geom")
        self.assertIsNone(pt.staff_place(d, "A"))                       # no positions

    def test_an_ambitus_by_hand_is_not_doubted(self):
        d = score(ambitus={"A": {"range": "C4-C6", "from": "operator"}})
        with mock.patch("partitor.checks.ambitus_report", return_value={"doubts": ["x"]}):
            self.assertNotIn("ambitus.doubt", kinds(pt.problems(d)))

    def test_a_page_turn_while_playing(self):
        d = score(built={"parts": [{"part": "A", "bad_turns": 2}, {"part": "B", "bad_turns": 0}]})
        ps = [p for p in pt.problems(d) if p["kind"] == "turn.playing"]
        self.assertEqual([p["id"] for p in ps], ["turn.playing:A"])
        self.assertIn("2 page turn(s)", ps[0]["text"])

    def test_numbers_after_a_split_bar_are_checked(self):
        """0.59.0: no bars.unchecked; a printed number after a split bar that agrees with the
        count checks the doubtful barline before it (look, not harm)."""
        d = score()
        d["systems"].append({"id": "p2.s2", "staves": 2, "map": ["A", "B"], "clefs": ["G2", "F4"],
                             "bars": 4, "widths": [20.0] * 4, "anchors": [[2, 5]], "weak": []})
        d["bar_rules"]["split"] = ["p2.s2:1"]
        probs = pt.problems(d)
        self.assertNotIn("bars.unchecked", kinds(probs))
        self.assertFalse([p for p in probs if p["kind"] == "bars.count" and "p2.s2" in p["id"]])
        p = next(p for p in probs if p["kind"] == "bars.doubtful" and "p2.s1" in p["id"])
        self.assertEqual(p["severity"], "look")                  # before 0.59.0: harm (not checked)

    def test_blocks_first_then_harm_then_look(self):
        d = score(parts=["A", "Staff 2"])
        d["systems"][2]["map"] = ["A", "?"]
        sev = [p["severity"] for p in pt.problems(d)]
        self.assertEqual(sev, sorted(sev, key=pt.PROBLEM_SEVERITY.index))
        self.assertEqual(sev[:2], ["blocks", "blocks"])

    def test_the_id_stays_after_an_edit_elsewhere_and_the_data_is_not_changed(self):
        d = score()
        before = copy.deepcopy(d)
        ids = [p["id"] for p in pt.problems(d)]
        self.assertEqual(d, before)
        d["title"] = "Other"
        d["bar_rules"]["bars_real"] = [pt.format_bar_real(d["systems"][2], 1)]
        self.assertEqual([p["id"] for p in pt.problems(d)], [i for i in ids if "p2.s1" not in i])

    def test_a_fix_answer_closes_the_problem(self):
        d = score()
        d["bar_rules"]["bar_edits"] = [pt.format_bar_edit("p1.s1", "j", 3, 4),
                                       pt.format_bar_edit("p1.s1", "j", 1, 4)]
        self.assertFalse({"bars.count", "bars.kept"} & set(kinds(pt.problems(d))))

    def test_every_kind_is_known_and_has_a_basis_and_severity(self):
        for k, (basis, sev) in pt.PROBLEM_KINDS.items():
            with self.subTest(kind=k):
                self.assertIn(basis, ("uncertain", "missing", "conflict"))
                self.assertIn(sev, pt.PROBLEM_SEVERITY)

    def test_the_steps_count_their_open_problems(self):
        stale = score(parts=["A", "Staff 2"])          # the maps name B, which is not a part (0.48.0)
        steps = {s["id"]: s for s in pt.job_steps(stale, pt.problems(stale))}
        self.assertEqual(steps["systems"]["open"], 3)  # 3 systems name B
        self.assertEqual(steps["parts"]["open"], 1)    # Staff 2 has no name
        d = score(parts=["A", "Staff 2"])
        for e in d["systems"]:
            e["map"] = ["A", "Staff 2"]
        ps = pt.problems(d)
        steps = {s["id"]: s for s in pt.job_steps(d, ps)}
        self.assertEqual(list(steps), ["score", "parts", "systems", "bars", "layout", "build", "check"])
        self.assertEqual([s["label"] for s in steps.values()],
                         ["Score", "Parts", "Systems", "Bars", "Layout", "Build", "Check the parts"])
        self.assertEqual((steps["parts"]["open"], steps["parts"]["key"]), (1, "p"))
        self.assertEqual(steps["bars"]["open"], 2)
        self.assertEqual(steps["build"]["open"], 1)                       # never built
        d["built"] = {"parts": [{"part": "A", "bad_turns": 0}]}
        self.assertEqual(pt.job_steps(d, ps)[5]["open"], 0)
        d["pending"] = ["title"]
        self.assertEqual(pt.job_steps(d, ps)[5]["open"], 1)

    def test_every_problem_kind_has_a_step(self):
        """A new kind without a row in STEP_OF fails here."""
        for kind in pt.PROBLEM_KINDS:
            with self.subTest(kind=kind):
                self.assertEqual(len([p for p, _ in pt.STEP_OF if kind.startswith(p)]), 1)
        ids = {s[0] for s in pt.JOB_STEPS}
        self.assertLessEqual({sid for _, sid in pt.STEP_OF}, ids)
        kinds_ = [k for s in pt.job_steps(score(), []) for k in s["kinds"]]
        self.assertEqual(sorted(kinds_), sorted(pt.PROBLEM_KINDS))

    def test_the_state_of_each_step(self):
        def states(d, probs):
            return {s["id"]: s["state"] for s in pt.job_steps(d, probs)}
        empty = {"id": "2026-12-0001", "systems": []}
        self.assertEqual(set(states(empty, []).values()), {"not yet"})
        d = score()
        bar = [{"kind": "bars.doubtful"}, {"kind": "bars.count"}]
        self.assertEqual(states(d, bar), {"score": "done", "parts": "done", "systems": "done", "bars": "open",
                                          "layout": "done", "build": "not yet", "check": "not yet"})
        d["built"] = {"parts": [{"part": "A", "bad_turns": 1}]}
        turn = [{"kind": "turn.playing"}]
        self.assertEqual(states(d, turn)["check"], "open")
        self.assertEqual(states(d, [])["check"], "done")
        self.assertEqual(states(d, [])["build"], "done")
        d["pending"] = ["title"]
        self.assertEqual(states(d, [])["check"], "not yet")

    def test_the_step_lines_of_check(self):
        d = score()
        self.assertEqual(pt.step_lines(d, [{"kind": "bars.doubtful"}, {"kind": "bars.count"}]),
                         ["  Score: done", "  Parts: done", "  Systems: done", "  Bars: 2 open",
                          "  Layout: done", "  Build: not yet", "  Check the parts: not yet"])

    def test_a_map_name_that_is_not_a_part_blocks(self):
        d = score()
        d["systems"][1]["map"] = ["Bass Trombone", "Continuo"]
        d["systems"][2]["map"] = ["A", "Continuo"]
        ps = [p for p in pt.problems(d) if p["kind"] == "system.parts"]
        self.assertEqual([(p["id"], p["severity"]) for p in ps],
                         [("system.parts:p1.s2", "blocks"), ("system.parts:p2.s1", "blocks")])
        self.assertEqual(ps[0]["text"], "p1.s2: staff 1 and 2 name parts that are not in the part list "
                                        "(Bass Trombone, Continuo).")
        self.assertEqual(ps[1]["text"], "p2.s1: staff 2 names a part that is not in the part list (Continuo).")
        self.assertEqual([f["in"] for f in ps[0]["fixes"]], ["parts.staff_numbers"])
        d["systems"][1]["map"] = ["?", "Continuo"]                 # one problem a system: ? first
        ps = [p for p in pt.problems(d) if p["id"] == "system.parts:p1.s2"]
        self.assertEqual([p["text"] for p in ps], ["p1.s2: the part of staff 1 is not known."])

    def test_lines_and_count(self):
        self.assertEqual(pt.problem_lines([]), ["  no open problems"])
        ps = pt.problems(score())
        lines = pt.problem_lines(ps)
        self.assertTrue(lines[0].startswith("    1  blocks"))
        self.assertIn("d 1:3 in the bars menu", "\n".join(lines))
        self.assertEqual(pt.problem_count(ps), "blocks 1, harm 1")
        self.assertEqual(pt.problem_count([]), "none")


@needs_deps
class BuiltTest(unittest.TestCase):
    def test_the_parts_of_the_last_build(self):
        d = score(built={"parts": [{"part": "A", "pages": 2, "turns": 1, "bad_turns": 1, "staff_mm": 6.1,
                                    "file": "x.pdf"}]})
        self.assertEqual(pt.built_parts(d), [{"part": "A", "pages": 2, "turns": 1, "bad_turns": 1,
                                              "staff_mm": 6.1}])
        d["pending"] = ["gap"]                         # changes not built: no list
        self.assertEqual(pt.built_parts(d), [])
        self.assertEqual(pt.built_parts(score()), [])


@needs_deps
class FormDataTest(unittest.TestCase):
    def test_the_names_and_groups_form_data(self):
        d = score(groups={"Low": ["B"]}, skip=["A"])
        f = pt.parts_data(d, "not understood: x")
        self.assertEqual(f["parts"], [{"number": 1, "name": "A", "clef": "G2", "skip": True, "place": None, "staves": 1},
                                      {"number": 2, "name": "B", "clef": "F4", "skip": False, "place": None,
                                       "staves": 1}])
        self.assertEqual([x["id"] for x in f["systems"]], [e["id"] for e in d["systems"]])     # 0.49.0
        self.assertEqual((f["groups"], f["error"]), ({"Low": [2]}, "not understood: x"))


if __name__ == "__main__":
    unittest.main()


@needs_deps
class AmbitusPickTest(unittest.TestCase):
    """AMB-PICK (0.63.0): the problems ambitus.unread and ambitus.doubt with candidates, the CLI
    loop of one doubtful side, and the ledger question."""

    def setUp(self):
        from test_clef import amb_score
        self.score = amb_score

    def test_unread_is_a_look_problem_with_three_fixes(self):
        d = self.score(ledger=[0, 40])
        pt.refresh_ambitus(d)
        p = next(p for p in pt.problems(d) if p["kind"] == "ambitus.unread")
        self.assertEqual((p["severity"], p["basis"]), ("look", "uncertain"))
        self.assertEqual(p["text"], "The notes on ledger lines are not read in this piece: "
                                    "the lowest and highest notes may be wrong.")
        self.assertEqual([f["answer"] for f in p["fixes"]], ["k", "off", "keep"])
        self.assertEqual({f["in"] for f in p["fixes"]}, {"ambitus.unread"})
        for kw in ({"ambitus_ledger_ok": True}, {"ledger": [10, 40]}, {"ledger": [0, 29]},
                   {"layout": {"ambitus": "off"}}):
            with self.subTest(kw=kw):
                d2 = {**d, **kw}
                self.assertNotIn("ambitus.unread", kinds(pt.problems(d2)))
        parts = next(s for s in pt.job_steps(d, []) if s["id"] == "parts")
        self.assertLessEqual({"clef.odd", "ambitus.unread", "ambitus.doubt"}, set(parts["kinds"]))

    def test_a_doubtful_side_carries_its_candidates_and_closes_when_checked(self):
        d = self.score()
        pt.refresh_ambitus(d)
        p = next(p for p in pt.problems(d) if p["id"] == "ambitus.doubt:A:low")
        self.assertEqual(p["data"]["side"], "low")
        self.assertEqual([c["number"] for c in p["data"]["cands"]], [1, 2])     # AMB_SHOW pictures
        self.assertEqual(p["fixes"][0]["in"], "ambitus.check")
        pt.strike(d, "A", "low", 1)
        pt.refresh_ambitus(d)
        self.assertNotIn("ambitus.doubt:A:low", [q["id"] for q in pt.problems(d)])   # -2 is no doubt
        pt.strike(d, "A", "low", 1, on=False)
        pt.check_side(d, "A", "low")
        pt.refresh_ambitus(d)
        self.assertNotIn("ambitus.doubt:A:low", [q["id"] for q in pt.problems(d)])   # checked

    def test_side_cands_lists_the_struck_ones_and_the_next_two(self):
        d = self.score()
        pt.strike(d, "A", "low", 1)
        cs = pt.side_cands(d, "A", "low", pages=[1])
        self.assertEqual([(c["number"], c["struck"]) for c in cs], [(1, True), (2, False), (3, False)])
        v = cs[1]["view"]
        self.assertEqual(v["page"], 0)
        self.assertAlmostEqual(v["x"], 0.3)                              # x 300 of a page 1000 high
        self.assertLess(v["x0"], v["x"])
        self.assertLess(v["top"], v["bottom"])

    def run_side(self, d, said):
        from partitor import cli_parts
        saved, store = [], [copy.deepcopy(d)]
        answers_ = iter(said)
        with mock.patch.object(cli_parts, "ask", lambda *a, **k: next(answers_)), \
                mock.patch.object(cli_parts, "load_item", lambda i: copy.deepcopy(store[-1])), \
                mock.patch.object(cli_parts, "save_item", lambda i, data, what="": (
                    store.append(copy.deepcopy(data)), saved.append(what))), \
                mock.patch.object(cli_parts, "annotate_proof", lambda *a, **k: None), \
                mock.patch("builtins.print"):
            cli_parts.check_ambitus_side("item", "A", "low")
        return store[-1], saved

    def test_the_cli_strikes_takes_back_and_checks_a_side(self):
        d = self.score()
        pt.refresh_ambitus(d)
        low = pt.pitch_name(30 - 6)
        data, saved = self.run_side(d, ["x1", "u1", "x 1", ""])
        self.assertEqual(saved, [f"A: {low} in bar 1 is not a note", f"A: {low} in bar 1 is a note again",
                                 f"A: {low} in bar 1 is not a note", "A: the lowest note checked"])
        self.assertEqual(data["ambitus"]["A"]["struck"], [["p1.s1", 0, -6, 100]])
        self.assertEqual(data["ambitus"]["A"]["checked"], [["low", "p1.s1", 0, -2, 300]])

    def test_the_cli_enter_strikes_a_note_that_nothing_supports(self):
        from partitor import cli_parts
        d = self.score()
        d["systems"][2]["ext"][0][1][0] = [9, 150, 0]
        pt.refresh_ambitus(d)
        store, said, asked = [copy.deepcopy(d)], [], []
        with mock.patch.object(cli_parts, "ask", lambda p, *a, **k: (asked.append((p, k)), "")[1]), \
                mock.patch.object(cli_parts, "load_item", lambda i: copy.deepcopy(store[-1])), \
                mock.patch.object(cli_parts, "save_item", lambda i, data, what="": (
                    store.append(copy.deepcopy(data)), said.append(what))), \
                mock.patch.object(cli_parts, "annotate_proof", lambda *a, **k: None), \
                mock.patch("builtins.print"):
            cli_parts.check_ambitus_side("item", "A", "high")
        self.assertIn("(1 is not a note)", asked[0][0])
        self.assertTrue(asked[0][0].startswith("Enter = "))
        self.assertEqual(asked[0][1]["data"]["enter"]["strike"], 1)
        self.assertEqual(store[-1]["ambitus"]["A"]["struck"], [["p1.s1", 0, 12, 400]])
        pt.refresh_ambitus(store[-1])                                   # save_item does it (mocked here)
        self.assertEqual(store[-1]["ambitus"]["A"]["range"], asked[0][1]["data"]["enter"]["range"])
        self.assertEqual(store[-1]["ambitus"]["A"]["checked"][0][:2], ["high", "p1.s2"])

    def test_the_cli_gives_a_wrong_number_back_as_an_error(self):
        d = self.score()
        pt.refresh_ambitus(d)
        with mock.patch("partitor.cli_parts._warn") as warn:
            data, saved = self.run_side(d, ["x99", ""])
        warn.assert_called_once_with("ambitus:  no candidate 99 (1-9)")
        self.assertEqual(saved, ["A: the lowest note checked"])

    def test_the_cli_takes_a_range_as_by_hand(self):
        from partitor import cli_parts
        d = self.score()
        pt.refresh_ambitus(d)
        with mock.patch.object(cli_parts, "cmd_set") as cs:
            self.run_side(d, ["G3-E5"])
        self.assertEqual(cs.call_args[0][0].pairs, ["A:ambitus=G3-E5"])

    def test_the_ledger_question_keep_and_off(self):
        from partitor import cli_parts
        d = self.score(ledger=[0, 40])
        pt.refresh_ambitus(d)
        for said, want in (("keep", True), ("", None)):
            with self.subTest(said=said):
                store = [copy.deepcopy(d)]
                with mock.patch.object(cli_parts, "ask", lambda *a, **k: said), \
                        mock.patch.object(cli_parts, "load_item", lambda i: copy.deepcopy(store[-1])), \
                        mock.patch.object(cli_parts, "save_item", lambda i, data, what="": store.append(data)), \
                        mock.patch.object(cli_parts, "annotate_proof", lambda *a, **k: None), \
                        mock.patch("builtins.print"):
                    cli_parts.ask_unread("item")
                self.assertEqual(store[-1].get("ambitus_ledger_ok"), want)
        with mock.patch.object(cli_parts, "ask", lambda *a, **k: "off"), \
                mock.patch.object(cli_parts, "load_item", lambda i: copy.deepcopy(d)), \
                mock.patch.object(cli_parts, "cmd_set") as cs, mock.patch("builtins.print"):
            self.assertEqual(cli_parts.ask_unread("item"), "off")
        self.assertEqual(cs.call_args[0][0].pairs, ["ambitus=off"])
        with mock.patch.object(cli_parts, "ask") as ask, \
                mock.patch.object(cli_parts, "load_item", lambda i: copy.deepcopy(self.score())):
            self.assertEqual(cli_parts.ask_unread("item"), "")          # health not judged: no question
        ask.assert_not_called()

    def test_a_numbered_ring_label(self):
        from partitor import proof
        self.assertEqual(proof.ambitus_label("A", "low", "B3", 4, 1), "A low 1: B3, bar 4")
        self.assertEqual(proof.ambitus_label("A", "low", "B3", 4), "A low B3, bar 4")


@needs_deps
class AmbitusUnreadOnceTest(unittest.TestCase):
    def test_k_after_an_analysis_asks_the_ledger_question_once(self):
        # 0.64.0: confirm_ambitus, answer k, opened menu k, which asked the same question again
        from partitor import cli_parts
        from test_clef import amb_score
        d = amb_score(ledger=[0, 40])
        pt.refresh_ambitus(d)
        keys = []

        def ask(prompt, default="", **kw):
            keys.append(kw.get("key"))
            return "k" if kw.get("key") == "ambitus.unread" else ""
        with mock.patch.object(cli_parts, "ask", ask), \
                mock.patch.object(cli_parts, "load_item", lambda i: copy.deepcopy(d)), \
                mock.patch.object(cli_parts, "_item_or_die", lambda i: i), \
                mock.patch.object(cli_parts, "staff_place", lambda *a: None), \
                mock.patch("builtins.print"):
            cli_parts.confirm_ambitus("item")
        self.assertEqual(keys.count("ambitus.unread"), 1, keys)
        self.assertIn("ambitus.part", keys)                       # then the ranges
