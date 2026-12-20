# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Nathan Wilkes
"""Tests for name helpers and the staff-to-part mapping.

Needs the venv packages (numpy, opencv, pymupdf, PyYAML); without them every test
is skipped. Run with the venv interpreter:

    venv/bin/python3 -m unittest -v tests/test_mapping.py

Shared helpers: tests/support.py.
"""
import argparse
import contextlib
import io
import os
import random
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

from support import (  # noqa: E402,F401
    make_score_pdf,
    mock_attr,
    needs_deps,
    pt,
    setUpModule,
    tearDownModule,
)

try:
    from partitor import mapping  # noqa: E402
except ImportError:          # no venv packages: needs_deps skips
    mapping = None


@needs_deps
class TestMapLargeSystem(unittest.TestCase):
    """A full score whose reference has many more staves than a system: every ordered subset of
    the slots cannot be listed (C(28, 14) = 40 million, out of memory on the MFO overture)."""

    def test_the_large_path_answers_as_the_full_list_does(self):
        rng = random.Random(7)
        names = ["Flute", "Oboe", "Horn", "Viola", "Cello", "Basso continuo"]
        for _ in range(80):
            m = rng.randint(2, 8)
            n = rng.randint(1, m)
            slots = [rng.choice(names) for _ in range(m)]
            clefs = [rng.choice(["G2", "F4", "C3", "?"]) for _ in range(m)]
            rec = {"staves": list(range(n)), "labels": [rng.choice(["", "", *names]) for _ in range(n)],
                   "clefs": [rng.choice(["G2", "F4", "C3", "?"]) for _ in range(n)],
                   "braces": [rng.choice([-1, -1, 0, 1]) for _ in range(n)]}
            braces = [rng.choice([-1, -1, 0, 1]) for _ in range(m)]
            prev = rng.choice([None, sorted(rng.sample(range(m), n))])
            for near in (0.0, 0.3, 1.5):
                full = mapping.map_system(rec, slots, clefs, prev, braces, near=near)
                with mock.patch.object(mapping, "EXHAUSTIVE_MAX", 0):
                    large = mapping.map_system(rec, slots, clefs, prev, braces, near=near)
                # equal sums differ in the last bit by the order of the additions: the slots
                # may differ only where they cost the same
                costs = []
                for idx in (large[0], full[0]):
                    with mock.patch.object(mapping.itertools, "combinations", return_value=[tuple(idx)]):
                        costs.append(mapping.map_system(rec, slots, clefs, prev, braces)[1])
                self.assertAlmostEqual(costs[0], costs[1], msg=(rec, slots, clefs, prev, braces, near))
                self.assertAlmostEqual(large[1], full[1])
                self.assertAlmostEqual(large[2], full[2])

    def test_fourteen_staves_in_28_slots_are_mapped(self):
        slots = [f"Staff {i + 1}" for i in range(28)]
        rec = {"staves": list(range(14)), "labels": [""] * 14, "clefs": ["G2"] * 14}
        with mock.patch.object(mapping.itertools, "combinations", side_effect=AssertionError("full list")):
            idx, best, second = mapping.map_system(rec, slots, ["G2"] * 28, None)
        self.assertEqual(len(idx), 14)
        self.assertLessEqual(best, second)


@needs_deps
class TestHelpers(unittest.TestCase):
    def test_parse_pages(self):
        self.assertEqual(pt.parse_pages("3-5", 10), [2, 3, 4])
        self.assertEqual(pt.parse_pages("7", 10), [6])
        self.assertEqual(pt.parse_pages(None, 3), [0, 1, 2])

    def test_parse_pages_takes_the_word_all(self):
        """The `new` prompt says "Enter = all": the typed word is the same as Enter."""
        for spec in ("all", "All", " ALL "):
            self.assertEqual(pt.parse_pages(spec, 3), [0, 1, 2], spec)
        with self.assertRaises(ValueError):
            pt.parse_pages("allx", 3)
        with self.assertRaises(ValueError):
            pt.parse_pages("5-3", 10)
        with self.assertRaises(ValueError):
            pt.parse_pages("1-11", 10)
        with self.assertRaises(ValueError):
            pt.parse_pages("x", 10)

    def test_file_part_name(self):
        self.assertEqual(pt.file_part_name("Basso Trombone 1"), "Basso-Trombone-1")
        self.assertEqual(pt.file_part_name("Tenor (II)"), "Tenor-II")
        self.assertEqual(pt.file_part_name("???"), "part")

    def test_workdir_with_pages(self):
        self.assertEqual(pt.workdir(Path("/x/bach.pdf"), None, "8-9").name,
                         "bach.p8-9.partitor")
        self.assertEqual(pt.workdir(Path("/x/bach.pdf"), None).name, "bach.partitor")

    def test_fold_accents_table(self):
        # written as escapes: the result must not depend on the source encoding or the locale
        table = [
            ("", ""),
            ("Violonc\u00e9llo", "Violoncello"),
            ("Fl\u00fbte", "Flute"),
            ("C\u00f6r", "Cor"),
            ("C\u0153ur", "Coeur"),
            ("\u0152UVRE", "OEUVRE"),
            ("\u00e6ther", "aether"),
            ("Gru\u00df", "Gruss"),
            ("\ufb01n", "fin"),
            ("e\u0301", "e"),
            ("\u00f8", "\u00f8"),
            ("\u0394", "\u0394"),
        ]
        for text, want in table:
            with self.subTest(text=text):
                self.assertEqual(pt.fold_accents(text), want)

    def test_norm_tokens_fold_accents(self):
        self.assertEqual(pt.norm_tokens("Violonc\u00e9llo II"), ["violoncello", "ii"])
        self.assertEqual(pt.norm_tokens("C\u0152UR"), ["coeur"])

    def test_label_match_accents(self):
        # (printed label, part name): French, German, Italian, Spanish
        pairs = [("C\u00f6r", "Cor"), ("C\u0153ur", "Coeur"), ("Fl\u00fbte", "Flute"),
                 ("Violonc\u00e9llo", "Violoncello"), ("Bl\u00e4ser", "Blaser"),
                 ("Ten\u00f3r", "Tenor"), ("Sopr\u00e1no", "Soprano"),
                 ("Fag\u00f6tt", "Fagott")]
        for label, name in pairs:
            with self.subTest(label=label):
                self.assertGreaterEqual(pt.label_match(label, name), 0.7)
        self.assertEqual(pt.label_match("T\u00e9nor II", "Tenor III"), 0.0)

    def test_label_match_numbers_must_agree(self):
        self.assertEqual(pt.label_match("Tenore II", "Tenore III Trombone"), 0.0)
        self.assertGreaterEqual(pt.label_match("Tenore II", "Tenore II Trombone"), 0.7)

    def test_label_match_short_forms(self):
        self.assertGreaterEqual(pt.label_match("T1", "Tenor 1"), 0.7)
        self.assertLess(pt.label_match("T1", "Tenor 2"), 0.7)
        self.assertGreaterEqual(pt.label_match("B", "Bass"), 0.7)
        self.assertGreaterEqual(pt.label_match("Alto", "Alto Trombone"), 0.7)

    def test_clean_label_repairs_roman_numerals(self):
        self.assertEqual(pt.clean_label("Tenore I]"), "Tenore II")
        self.assertEqual(pt.clean_label("Tenore II|"), "Tenore III")
        self.assertEqual(pt.clean_label("_ a"), "")
        self.assertEqual(pt.clean_label("[BASSO] TROMBONE"), "BASSO TROMBONE")

    def test_clean_label_bracketed_numeral_and_debris(self):
        # score E: "[I] [II] [III]" label the three instrument staves
        self.assertEqual(pt.clean_label("[I]"), "[I]")
        self.assertEqual(pt.clean_label("[1]"), "[I]")
        self.assertEqual(pt.clean_label("[11]"), "[II]")
        self.assertEqual(pt.clean_label("[III]"), "[III]")
        self.assertEqual(pt.clean_label("[IV]"), "[IV]")
        self.assertEqual(pt.clean_label("eee"), "")           # one letter repeated: debris
        self.assertEqual(pt.clean_label("Tenore I]"), "Tenore II")
        self.assertEqual(pt.clean_label("Basso eee"), "Basso")

    def test_clean_title(self):
        self.assertEqual(pt.clean_title("  Ich will alle meine Tage. "), "Ich will alle meine Tage")
        self.assertEqual(pt.clean_title("|- ."), "")

    def test_clefs_compatible(self):
        self.assertTrue(pt.clefs_compatible(["G", "?", "F"], ["G", "C3", "F"]))
        self.assertFalse(pt.clefs_compatible(["G", "C3"], ["G", "F"]))
        self.assertFalse(pt.clefs_compatible(["G"], ["G", "F"]))


@needs_deps
class TestMapping(unittest.TestCase):
    def rec(self, rid, labels, clefs, braces=None):
        n = len(labels)
        return {"id": rid, "page": 0, "staves": list(range(n)), "labels": labels,
                "clefs": clefs, "braces": braces or [-1] * n}

    def test_map_system_matches_each_label_once(self):
        slots = [f"Part {chr(65 + i)}" for i in range(16)] + ["Continuo"]
        rec = self.rec("p1.s1", [f"Part {chr(65 + 2 * i)}" for i in range(7)] + ["Continuo"],
                       ["G2"] * 7 + ["F4"])
        calls = []
        real = pt.label_match

        def counting(label, name):
            calls.append((label, name))
            return real(label, name)

        with mock_attr(pt, "label_match", counting):
            pt.map_system(rec, slots, ["G2"] * 16 + ["F4"], None, [-1] * 17)
        self.assertLessEqual(len(calls), 8 * 17)

    def test_map_system_table_gives_the_same_map(self):
        # values recorded from the code before 0.8.74 (a label match per combination)
        s = ["Flute", "Oboe", "Violin I", "Violin II", "Viola", "Cello", "Continuo"]
        c = ["G2", "G2", "G2", "G2", "C3", "F4", "F4"]
        b = [-1, -1, -1, -1, -1, 5, 5]
        cases = [
            (["Flute", "Violin I", "Viola", "Continuo"], ["G2", "G2", "C3", "F4"], [-1] * 4,
             None, ([0, 2, 4, 6], 0.0, 0.8)),
            (["", "", ""], ["G2", "C3", "F4"], [-1] * 3, [0, 4, 6],
             ([0, 4, 6], 0.29999999999999993, 0.29999999999999993)),
            (["Oboe", "", "", ""], ["G2", "G2", "F4", "F4"], [-1, -1, 7, 7], None,
             ([1, 3, 5, 6], 1.2, 1.5)),
            (["Violin II", "Org."], ["G2", "F4"], [-1, -1], [2, 6],
             ([3, 6], 1.4, 2.1999999999999997)),
        ]
        for labels, clefs, braces, prev, want in cases:
            with self.subTest(labels=labels):
                r = self.rec("p1.s1", labels, clefs, braces)
                self.assertEqual(pt.map_system(r, s, c, prev, b), want)

    def test_flute_is_no_continuo(self):
        for name in ("Flute", "Flute II", "Flauto"):
            self.assertIsNone(pt.CONTINUO_RE.search(name), name)
        for name in ("Lute", "Archlute", "Theorbo", "Organo", "B.C."):
            self.assertIsNotNone(pt.CONTINUO_RE.search(name), name)

    def test_flute_numbers_are_compared(self):
        self.assertEqual(pt.label_match("Flute I", "Flute II"), 0.0)

    def test_reference_numbers_duplicate_labels(self):
        r = self.rec("p1.s1", ["Tenore", "Basso Trombone", "Basso Trombone", "Organo"],
                     ["G", "F", "F", "F"])
        names, _, _ = pt.build_reference([r], [])
        self.assertEqual(names, ["Tenore", "Basso Trombone 1", "Basso Trombone 2", "Organo"])

    def test_reference_parts_override(self):
        r = self.rec("p1.s1", ["x", "y", "z"], ["G", "G", "F"])
        names, _, _ = pt.build_reference([r], ["A", "B", "C"])
        self.assertEqual(names, ["A", "B", "C"])

    def test_names_for_a_fuller_system_do_not_make_it_the_reference(self):
        # 0.48.0: build_reference is not changed; the measured 9-slot reference mapped 9 of 29
        # systems wrongly and with certainty (SPEC N3, E5)
        lab = self.rec("p1.s1", ["Canto", "Tenore", "Basso"], ["G", "C4", "F"])
        full = self.rec("p7.s1", ["", "", "", "", ""], ["G", "C4", "F", "G", "F"])
        names, _, ref = pt.build_reference([lab, full], ["A", "B", "C", "D", "E"])
        self.assertIs(ref, lab)
        self.assertEqual(names, ["Canto", "Tenore", "Basso"])
        names, _, ref = pt.build_reference([lab, full], ["A", "B", "C"])
        self.assertEqual((names, ref), (["A", "B", "C"], lab))

    def test_reference_key_is_the_key_of_the_records_and_of_the_saved_systems(self):
        lab = self.rec("p1.s1", ["Canto", "", "Basso"], ["G", "C4", "F"])
        self.assertEqual(pt.reference_key(lab, 0), (2, 3, 0))
        self.assertEqual(pt.reference_key({"staves": 5, "map": ["?"] * 5}, 3), (0, 5, -3))
        self.assertEqual(pt.reference_key({"map": ["A", "B"], "labels": ["A", None]}, 1), (1, 2, -1))

    def test_reduced_system_by_labels(self):
        full = self.rec("p1.s1", ["Canto", "Alto", "Tenore", "Basso"], ["G", "C3", "C4", "F"])
        red = self.rec("p1.s2", ["Alto", "Basso"], ["C3", "F"])
        names, entries = pt.assign_maps([full, red], [])
        self.assertEqual(entries[1]["map"], ["Alto", "Basso"])

    def test_continuity_without_labels(self):
        full = self.rec("p1.s1", ["Canto", "Alto", "Tenore", "Basso"], ["G", "C3", "C4", "F"])
        red = self.rec("p1.s2", ["Tenore", "Basso"], ["C4", "F"])
        cont = self.rec("p1.s3", ["", ""], ["?", "F"])
        _, entries = pt.assign_maps([full, red, cont], [])
        self.assertEqual(entries[2]["map"], ["Tenore", "Basso"])
        self.assertEqual(entries[2]["why"], "same as previous system")

    def test_reference_by_labels_and_continuo(self):
        parts = ["Violine I", "Violine II", "Viola I", "Viola II", "Canto", "Organo BC"]
        full = self.rec("p1.s1", parts, ["G2", "G2", "C3", "C4", "G2", "F4"])
        # a stray system with one staff more and junk labels must not name the parts
        stray = self.rec("p9.s1", ["", "", "Continuo", "", "", "", "Continuo"],
                         ["G2"] * 6 + ["F4"])
        short = self.rec("p2.s1", ["", "", "Vla I", "Vla II", "Continuo"],
                         ["G2", "G2", "C3", "C4", "F4"])
        names, entries = pt.assign_maps([full, stray, short], [])
        self.assertEqual(names, parts)
        got = entries[2].get("suggest") or entries[2]["map"]
        self.assertEqual(got, ["Violine I", "Violine II", "Viola I", "Viola II", "Organo BC"])
        self.assertEqual(pt.label_match("Continuo", "Organo BC"), 1.0)
        self.assertGreaterEqual(pt.label_match("Vla I", "Viola I"), 0.7)
        self.assertEqual(pt.label_match("Vla I", "Viola II"), 0.0)
        self.assertGreaterEqual(pt.label_match("Cornet", "Cornetto"), 0.7)

    def test_part_goes_on_when_staff_count_changes(self):
        # score B p6: Canto, Alto, continuo (2 braced) -> 3 staves without
        # labels; the top one is the Alto, not the Bass (bottom alignment)
        parts = ["Canto I", "Canto II", "Alto I", "Alto II", "Tenor", "Bass", "Org", "Cont"]
        full = self.rec("p1.s1", parts, ["G2", "G2", "G2", "C3", "C4", "F4", "G2", "F4"],
                        [-1, -1, -1, -1, -1, -1, 0, 0])
        four = self.rec("p6.s2", ["Canto I", "Alto I", "", ""], ["G2", "G2", "G2", "F4"],
                        [-1, -1, 1, 1])
        three = self.rec("p6.s3", ["", "", ""], ["G2", "G2", "F4"], [-1, 2, 2])
        _, entries = pt.assign_maps([full, four, three], parts)
        got = entries[2].get("suggest") or entries[2]["map"]
        # Canto I and Alto I are both G2 and both in the system before; with
        # no label nothing tells them apart, so either is right here (the
        # operator answers the real case). The test is: not the Bass.
        self.assertIn(got[0], ("Canto I", "Alto I"))
        self.assertEqual(got[1:], ["Org", "Cont"])

    def test_braced_pair_maps_to_braced_slots(self):
        parts = ["Alto I", "Alto II", "Tenor", "Org", "Cont"]
        full = self.rec("p1.s1", parts, ["G2", "C3", "C4", "G2", "F4"], [-1, -1, -1, 0, 0])
        # clefs misread as the trombones' C3 C4; the brace tells the continuo
        red = self.rec("p3.s1", ["Alto I", "", ""], ["G2", "C3", "C4"], [-1, 1, 1])
        _, entries = pt.assign_maps([full, red], parts)
        got = entries[1].get("suggest") or entries[1]["map"]
        self.assertEqual(got, ["Alto I", "Org", "Cont"])

    def test_ambiguous_system_is_question_mark_with_suggestion(self):
        full = self.rec("p1.s1", ["Canto", "Alto", "Tenore", "Basso"], ["?", "?", "?", "?"])
        amb = self.rec("p1.s2", ["", ""], ["?", "?"])
        _, entries = pt.assign_maps([full, amb], [])
        self.assertEqual(entries[1]["map"], ["?", "?"])
        self.assertIn("suggest", entries[1])

    def test_a_suggestion_prefers_the_part_with_the_clef(self):
        """A tenor staff with its two organ staves was suggested as the bass trombone (F4 on a G8
        staff): the cheapest by 0.1, by the position in the score."""
        from partitor.mapping import map_system
        slots = ["Canto", "Alto", "Tenore I", "Tenore II", "Tenore III", "Basso", "Staff 7", "Staff 8"]
        clefs = ["G2", "C3", "G8", "C4", "F4", "F4", "G2", "F4"]
        rec = {"staves": [0, 1, 2], "labels": ["", "", ""], "clefs": ["G8", "G2", "F4"], "braces": [-1] * 3}
        cheapest = map_system(rec, slots, clefs, list(range(8)), [-1] * 8)
        fit = map_system(rec, slots, clefs, list(range(8)), [-1] * 8, near=0.3)
        self.assertEqual(cheapest[0], [5, 6, 7])
        self.assertEqual(fit[0], [2, 6, 7])
        self.assertEqual(fit[1:], cheapest[1:])                       # certainty is judged as before

    def test_a_suggestion_follows_the_parts_that_play_at_the_end_of_the_system_before(self):
        """Parts that rest drop out of the next system: the ones with notes in the last bar go on."""
        full = self.rec("p1.s1", ["Canto", "Alto", "Tenore", "Basso", "Organo"], ["?"] * 5)
        short = self.rec("p1.s2", ["", ""], ["?", "?"])
        full["ending"] = [False, True, False, False, True]
        _, entries = pt.assign_maps([full, short], [])
        self.assertEqual(entries[1]["map"], ["?", "?"])                  # still asked
        self.assertEqual(entries[1]["suggest"], ["Alto", "Organo"])
        full["ending"] = [True, True, False, False, True]                # three go on, two staves: no clue
        _, other = pt.assign_maps([full, short], [])
        self.assertNotEqual(other[1].get("suggest"), ["Canto", "Alto"])
        self.assertNotIn("ending", entries[0])                           # not stored in the score file

    def test_more_staves_than_reference_impossible(self):
        full = self.rec("p1.s1", ["A", "B"], ["G", "F"])
        idx, best, _ = pt.map_system(self.rec("x", ["", "", ""], ["?"] * 3),
                                     ["A", "B"], ["G", "F"], None)
        self.assertEqual(idx, [])
        self.assertEqual(best, float("inf"))
        del full


@needs_deps
class TestJoinKeepsMaps(unittest.TestCase):
    """P-697: a join that changes the reference system keeps the saved names and maps."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        share = Path(self.tmp.name)
        for d in ("inbox", "library"):
            (share / d).mkdir()
        make_score_pdf(str(share / "inbox" / "choirs.pdf"), systems=3)
        self.env = mock.patch.dict(os.environ, {"PARTITOR_LIBRARY": str(share), "PARTITOR_JOBS": "1"})
        self.env.start()
        with mock.patch("builtins.input", lambda *_: ""), contextlib.redirect_stdout(io.StringIO()):
            pt._engine_step(pt.cmd_new, argparse.Namespace(n="1", jobs=None))
        self.item = next((share / "library").iterdir())
        data = pt.load_item(self.item)
        # the answers of the operator: two choirs on the first two systems (one system, cut in two)
        data["parts"] = ["S1", "A1", "T1", "S2", "A2", "T2"]
        for e, m in zip(data["systems"], (["S1", "A1", "T1"], ["S2", "A2", "T2"], ["T2"])):         # the third: one staff
            e["map"] = m
            e.pop("suggest", None)
        pt.save_item(self.item, data)
        self.iid = data["id"]

    def tearDown(self):
        self.env.stop()
        self.tmp.cleanup()

    def analyse(self, **kw):
        out = io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
            pt._engine_step(pt.cmd_analyse, argparse.Namespace(id=self.iid, all=False, yes=True, **kw))
        data = pt.load_item(self.item)
        return data["parts"], [e["map"] for e in data["systems"]], out.getvalue()

    def test_join_of_the_reference_system_keeps_the_names_and_the_other_maps(self):
        parts, maps, out = self.analyse(join=["p1:3"])
        self.assertEqual(parts, ["S1", "A1", "T1", "S2", "A2", "T2"])
        self.assertEqual(maps, [["S1", "A1", "T1", "S2", "A2", "T2"], ["T2"]])
        self.assertIn("names kept: 6, asked again: none", out)
        # taken back: the names and the maps of before
        parts, maps, _ = self.analyse(unjoin=["p1:3"])
        self.assertEqual(parts, ["S1", "A1", "T1", "S2", "A2", "T2"])
        self.assertEqual(maps, [["S1", "A1", "T1"], ["S2", "A2", "T2"], ["T2"]])

    def test_an_older_join_taken_back_keeps_each_name_on_its_staff(self):
        data = pt.load_item(self.item)
        names = ["S1", "A1", "T1", "S2", "A2", "T2", "B"]          # the third system: one staff
        data["parts"] = names
        data["systems"][2]["map"] = ["B"]
        pt.save_item(self.item, data)
        self.analyse(join=["p1:3"])
        _, maps, _ = self.analyse(join=["p1:6"])
        self.assertEqual(maps, [names])
        parts, maps, out = self.analyse(unjoin=["p1:3"])          # not the latest join
        self.assertEqual(maps, [names[:3], names[3:]])
        self.assertEqual(parts, names)
        self.assertNotIn("is not the latest join", out)          # the split is exact: nothing to check
        self.assertNotIn("not the ones the saved names", out)
        # the system maps of the page equal a fresh run with the join of p1:6 only
        got = pt.load_item(self.item)["systems"]
        self.assertEqual([(e["id"], e["staves"], e["map"]) for e in got],
                         [("p1.s1", 3, names[:3]), ("p1.s2", 4, names[3:])])
        for e in got:                                              # every per-staff list fits its system
            self.assertTrue(all(len(e[k]) == e["staves"] for k in ("clefs", "labels") if e.get(k)))

    def test_an_older_join_with_lists_of_another_length_still_says_check(self):
        data = pt.load_item(self.item)
        names = ["S1", "A1", "T1", "S2", "A2", "T2", "B"]
        data["parts"] = names
        data["systems"][2]["map"] = ["B"]
        pt.save_item(self.item, data)
        self.analyse(join=["p1:3"])
        self.analyse(join=["p1:6"])
        data = pt.load_item(self.item)
        data["systems"][0]["clefs"] = data["systems"][0]["clefs"][:-1]     # saved by an older version
        pt.save_item(self.item, data)
        _, _, out = self.analyse(unjoin=["p1:3"])
        self.assertIn("is not the latest join: the names and settings stay", out)

    def test_split_is_exact(self):
        from partitor import mapping
        e = {"id": "p1.s1", "staves": 4, "map": ["A", "B", "C", "D"], "clefs": ["G2"] * 4, "labels": [None] * 4}
        self.assertTrue(mapping.split_is_exact({"systems": [e]}, "p1:2"))
        self.assertFalse(mapping.split_is_exact({"systems": [e]}, "p1:4"))      # a system end, not an inner staff
        self.assertFalse(mapping.split_is_exact({"systems": [e]}, "p2:2"))
        self.assertFalse(mapping.split_is_exact({"systems": [{**e, "clefs": ["G2"] * 3}]}, "p1:2"))

    def test_halves_with_the_same_parts_keep_the_names_and_are_asked(self):
        data = pt.load_item(self.item)
        names = ["S1", "A1", "T1", "T2"]
        data["parts"] = names
        for e, m in zip(data["systems"], (["S1", "A1", "T1"], ["S1", "A1", "T1"], ["T2"])):
            e["map"] = m
        pt.save_item(self.item, data)
        for again in (dict(join=["p1:3"]), {}):                  # the join, then a plain analysis again
            parts, maps, out = self.analyse(**again)
            self.assertEqual(parts, names)
            self.assertEqual(maps, [["?"] * 6, ["T2"]])
            self.assertEqual(pt.load_item(self.item)["systems"][0]["suggest"], ["S1", "A1", "T1"] * 2)

    def test_a_piano_cut_into_two_one_staff_systems_suggests_one_part_on_two_staves(self):
        from partitor import mapping
        data = {"systems": [{"id": "p1.s1", "staves": 1, "map": ["Piano"]},
                            {"id": "p1.s2", "staves": 1, "map": ["Piano"]}]}
        got = mapping.regroup_systems(data, ["p1:1"])
        self.assertEqual(got["systems"][0]["map"], ["?", "?"])
        self.assertEqual(got["systems"][0]["suggest"], ["Piano", "Piano"])

    def test_default_suggestion_of_joined_systems(self):
        from partitor import mapping
        d = mapping.default_suggestion
        j = "joined systems"
        self.assertEqual(d(["Piano", "Piano"], j), ["Piano", "Piano"])                  # one part on the next staff
        self.assertEqual(d(["Violin", "Piano", "Piano", "Cello"], j), ["Violin", "Piano", "Piano", "Cello"])
        self.assertEqual(d(["S", "A", "T", "S", "A", "T"], j), ["S", "A", "T", "?", "?", "?"])   # two choirs
        self.assertEqual(d(["A", "-", "-", "A"], j), ["A", "-", "-", "?"])
        self.assertEqual(d(["S", "A", "T", "S", "A", "T"], ""), ["S", "A", "T", "S", "A", "T"])  # an answer of the operator

    def test_regroup_renumbers_the_page_and_the_dropped_systems(self):
        from partitor import mapping
        data = {"systems": [{"id": "p1.s1", "staves": 1, "map": ["S"]},
                            {"id": "p1.s2", "staves": 1, "map": ["?"], "suggest": ["A"]},
                            {"id": "p1.s3", "staves": 1, "map": ["-"]}], "systems_drop": ["p1.s3"]}
        got = mapping.regroup_systems(data, ["p1:1"])
        self.assertEqual([(e["id"], e["map"]) for e in got["systems"]], [("p1.s1", ["S", "?"]), ("p1.s2", ["-"])])
        self.assertEqual(got["systems"][0]["suggest"], ["S", "A"])
        self.assertEqual(got["systems_drop"], ["p1.s2"])
        self.assertIsNone(mapping.regroup_systems(got, ["p1:5"]))

@needs_deps
class TestSplitSystems(unittest.TestCase):
    """A split (`system_cuts`) is the reverse of a join: the names stay on their staves."""

    def test_regroup_splits_the_saved_system_and_keeps_each_name_on_its_staff(self):
        data = {"systems": [{"id": "p1.s1", "staves": 4, "map": ["A", "B", "C", "D"], "clefs": ["G2", "G2", "F4", "F4"],
                             "labels": ["a", None, None, "d"]},
                            {"id": "p1.s2", "staves": 2, "map": ["A", "B"]},
                            {"id": "p2.s1", "staves": 2, "map": ["C", "D"]}], "title_asked": ["p1.s2"]}
        got = mapping.regroup_systems(data, [], "", ["p1:1", "p9:1"])        # p9: no such page; p1:1 cuts the first
        ids = [(e["id"], e["staves"], e["map"]) for e in got["systems"]]
        # the first system was the reference (most staves): its halves are asked, the names as suggestions
        self.assertEqual(ids[:2], [("p1.s1", 1, ["?"]), ("p1.s2", 3, ["?", "?", "?"])])
        self.assertEqual([e.get("suggest") for e in got["systems"][:2]], [["A"], ["B", "C", "D"]])
        self.assertEqual(got["systems"][1]["clefs"], ["G2", "F4", "F4"])
        self.assertEqual(got["systems"][1]["labels"], [None, None, "d"])
        self.assertEqual(ids[2:], [("p1.s3", 2, ["A", "B"]), ("p2.s1", 2, ["C", "D"])])
        self.assertEqual(got["title_asked"], ["p1.s3"])                       # follows the renumbering

    def test_a_system_that_is_not_the_reference_keeps_its_maps(self):
        data = {"systems": [{"id": "p1.s1", "staves": 4, "map": ["A", "B", "C", "D"]},
                            {"id": "p2.s1", "staves": 2, "map": ["C", "D"]}]}
        got = mapping.regroup_systems(data, [], "", ["p2:1"])
        self.assertEqual([(e["id"], e["map"]) for e in got["systems"]],
                         [("p1.s1", ["A", "B", "C", "D"]), ("p2.s1", ["C"]), ("p2.s2", ["D"])])

    def test_cuts_that_are_no_inner_staff_change_nothing(self):
        data = {"systems": [{"id": "p1.s1", "staves": 2, "map": ["A", "B"]}, {"id": "p1.s2", "staves": 2, "map": ["A", "B"]}]}
        self.assertIsNone(mapping.regroup_systems(data, [], "", ["p1:2", "p1:4", "p1:9", "bad"]))

    def test_uncut_joins_the_two_halves_again(self):
        data = {"systems": [{"id": "p1.s1", "staves": 1, "map": ["A"]}, {"id": "p1.s2", "staves": 2, "map": ["B", "C"]}]}
        got = mapping.regroup_systems(data, [], "", (), "p1:1")
        self.assertEqual([(e["id"], e["map"]) for e in got["systems"]], [("p1.s1", ["A", "B", "C"])])
        # the same part on both halves: asked, not joined silently
        data["systems"][1]["map"] = ["A", "C"]
        got = mapping.regroup_systems(data, [], "", (), "p1:1")
        self.assertEqual(got["systems"][0]["map"], ["?", "?", "?"])
        self.assertEqual(got["systems"][0]["suggest"], ["A", "A", "C"])


@needs_deps
class TestSplitEndToEnd(unittest.TestCase):
    """analyse --split / --unsplit on a page of six staves that the analysis takes as one system."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        share = Path(self.tmp.name)
        for d in ("inbox", "library"):
            (share / d).mkdir()
        make_score_pdf(str(share / "inbox" / "six.pdf"), systems=1, staves=6)
        self.env = mock.patch.dict(os.environ, {"PARTITOR_LIBRARY": str(share), "PARTITOR_JOBS": "1"})
        self.env.start()
        with mock.patch("builtins.input", lambda *_: ""), contextlib.redirect_stdout(io.StringIO()):
            pt._engine_step(pt.cmd_new, argparse.Namespace(n="1", jobs=None))
        self.item = next((share / "library").iterdir())
        data = pt.load_item(self.item)
        self.iid, self.names = data["id"], list(data["parts"])
        self.assertEqual(len(self.names), 6)

    def tearDown(self):
        self.env.stop()
        self.tmp.cleanup()

    def analyse(self, **kw):
        out = io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
            pt._engine_step(pt.cmd_analyse, argparse.Namespace(id=self.iid, all=False, yes=True, **kw))
        return pt.load_item(self.item), out.getvalue()

    def test_split_cuts_the_system_and_the_names_stay_on_their_staves(self):
        data, out = self.analyse(split=["p1:2"])
        self.assertEqual(data["system_cuts"], ["p1:2"])
        self.assertEqual([(e["id"], e["staves"]) for e in data["systems"]], [("p1.s1", 2), ("p1.s2", 4)])
        self.assertEqual([e["suggest"] for e in data["systems"]], [self.names[:2], self.names[2:]])
        self.assertEqual(data["parts"], self.names)
        # the cut is kept by every analysis again, and Enter takes the saved names
        data, _ = self.analyse()
        self.assertEqual(data["system_cuts"], ["p1:2"])
        with mock.patch("builtins.input", lambda *_: ""), contextlib.redirect_stdout(io.StringIO()):
            self.assertTrue(pt.choose_maps(self.item))
        data = pt.load_item(self.item)
        self.assertEqual([e["map"] for e in data["systems"]], [self.names[:2], self.names[2:]])

    def test_unsplit_gives_one_system_with_the_answers(self):
        self.analyse(split=["p1:2"])
        with mock.patch("builtins.input", lambda *_: ""), contextlib.redirect_stdout(io.StringIO()):
            pt.choose_maps(self.item)
        data, _ = self.analyse(unsplit=["p1:2"])
        self.assertNotIn("system_cuts", data)
        self.assertEqual([(e["id"], e["staves"], e["map"]) for e in data["systems"]], [("p1.s1", 6, self.names)])

    def test_a_join_of_the_same_place_takes_the_split_back_and_the_reverse(self):
        self.analyse(split=["p1:2"])
        data, _ = self.analyse(join=["p1:2"])                     # the later answer wins
        self.assertNotIn("system_cuts", data)
        self.assertEqual(data["system_joins"], ["p1:2"])
        data, _ = self.analyse(split=["p1:2"])
        self.assertNotIn("system_joins", data)
        self.assertEqual(data["system_cuts"], ["p1:2"])

    def test_bad_and_repeated_answers_are_refused(self):
        from partitor import cli_parts
        self.assertIn("not a split", cli_parts.set_cut(self.item, "5:4"))
        self.assertIn("is not split", cli_parts.set_cut(self.item, "p1:2", False))
        self.assertEqual(cli_parts.set_cut(self.item, "p1:2"), "")
        self.assertIn("split already", cli_parts.set_cut(self.item, "p1:2"))
        self.assertEqual(cli_parts.set_cut(self.item, "p1:2", False), "")

    def test_the_cache_key_names_the_cut(self):
        from partitor import analysis
        self.analyse(split=["p1:2"])
        data = pt.load_item(self.item)
        self.assertEqual(analysis.parse_joins(data.get("system_joins"), data.get("system_cuts")), {0: (-2,)})
