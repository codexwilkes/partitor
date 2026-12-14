# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Nathan Wilkes
"""0.51.0: the proof legend in plain words (R1 to R3)."""

import os
import sys
import unittest

import pymupdf

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), "lib"))

from partitor import proof  # noqa: E402

# The texts of 0.50.0, for the length rule: the new line is not longer for the same page,
# so the font of the line does not get smaller.
OLD_TICKS = "orange tick, ?: no stroke between the staves"
OLD_PLAIN = "no barline has a stroke between the staves: none is marked"


def old_head(pno, need, plain):
    return (f"source page {pno}" + (f"  -  {need} system(s) to choose (red)" if need else "")
            + f"  |  bars: magenta numbers (red: not the printed number; {OLD_PLAIN if plain else OLD_TICKS}),"
            " boxed letters")


def old_amb(amb):
    return "ambitus: " + "  ·  ".join(
        f"{p} {a.get('range') or 'none'}" + (" (by hand)" if a.get("from") == "operator" else "")
        for p, a in amb.items() if a.get("from") != "off")


def width(text, font="hebo"):
    return pymupdf.get_text_length(text, fontname=font, fontsize=10)


class HeadTest(unittest.TestCase):
    def test_systems_to_choose(self):
        self.assertEqual(proof.proof_head(7, 2, False),
                         "source page 7  ·  2 systems: choose the parts (red)  |  bar numbers in magenta"
                         " (red: not as printed)  ·  orange ?: maybe no barline  ·  letter in a box: rehearsal letter")

    def test_one_system_to_choose(self):
        self.assertTrue(proof.proof_head(3, 1, False).startswith(
            "source page 3  ·  1 system: choose the parts (red)  |  "))

    def test_no_system_to_choose(self):
        self.assertEqual(proof.proof_head(4, 0, False),
                         "source page 4  |  bar numbers in magenta (red: not as printed)  ·  orange ?: maybe no"
                         " barline  ·  letter in a box: rehearsal letter")

    def test_plain_score(self):
        head = proof.proof_head(4, 0, True)
        self.assertIn("  ·  no barline is marked: none has a stroke  ·  ", head)
        self.assertNotIn("orange", head)

    def test_no_code_words(self):
        for need in (0, 1, 2):
            for plain in (False, True):
                head = proof.proof_head(9, need, plain)
                for word in ("system(s)", "tick", "boxed", "magenta numbers", "printed number"):
                    self.assertNotIn(word, head)

    def test_the_length_rule(self):
        for pno in (1, 9, 17, 123):
            for need in (0, 1, 2, 12):
                for plain in (False, True):
                    with self.subTest(pno=pno, need=need, plain=plain):
                        self.assertLessEqual(width(proof.proof_head(pno, need, plain)),
                                             width(old_head(pno, need, plain)))


class AmbitusTest(unittest.TestCase):
    AMB = {"Canto": {"range": "C4-F5", "from": "operator"}, "Tenore": {"range": "C3-G4", "from": "auto"},
           "Basso": {"range": "", "from": "auto"}, "Orgel": {"range": "G1-D6", "from": "off"}}

    def test_the_label_has_no_system_id(self):
        self.assertEqual(proof.ambitus_label("Canto", "high", "G5", 12), "Canto high G5, bar 12")
        self.assertEqual(proof.ambitus_label("Canto", "low", "C4", None), "Canto low C4")

    def test_the_line_of_page_one(self):
        self.assertEqual(proof.ambitus_line(self.AMB),
                         "range: Canto C4-F5 (by hand)  ·  Tenore C3-G4  ·  Basso none")

    def test_no_line_when_no_part_prints_a_range(self):
        for amb in ({}, {"Orgel": {"range": "G1-D6", "from": "off"}, "Canto": {"range": "", "from": "off"}},
                    {"Basso": {"range": "", "from": "auto"}}):
            with self.subTest(amb=list(amb)):
                self.assertEqual(proof.ambitus_line(amb), "")

    def test_the_length_rule(self):
        cases = [self.AMB, {"Canto": {"range": "D4-B5", "from": "auto"}},
                 {"A": {"range": "C4-F5", "from": "operator"}, "B": {"range": "C3-G4", "from": "operator"}}]
        for amb in cases:
            with self.subTest(amb=list(amb)):
                self.assertLessEqual(width(proof.ambitus_line(amb), "helv"), width(old_amb(amb), "helv"))



class RingLabelTest(unittest.TestCase):
    """0.58.2 (S-39): the label of a ringed note stays inside the page."""
    W, H = 600.0, 840.0

    def test_a_label_with_room_starts_right_of_the_ring_as_before(self):
        self.assertEqual(proof.ring_label_at(300.0, 400.0, 120.0, self.W, self.H), (301.0, 400.0))

    def test_near_the_right_edge_the_label_moves_left_and_ends_inside(self):
        x, y = proof.ring_label_at(590.0, 400.0, 120.0, self.W, self.H)
        self.assertEqual(y, 400.0)
        self.assertAlmostEqual(x + 120.0 + 2.0, self.W - proof.RING_EDGE)     # its white box too
        self.assertLess(x, 590.0)

    def test_a_label_wider_than_the_page_starts_at_the_left_edge(self):
        x, _ = proof.ring_label_at(100.0, 400.0, 700.0, self.W, self.H)
        self.assertEqual(x, proof.RING_EDGE + 2.0)

    def test_at_the_top_and_bottom_the_label_moves_in(self):
        _, top = proof.ring_label_at(300.0, 3.0, 80.0, self.W, self.H)
        _, bot = proof.ring_label_at(300.0, 845.0, 80.0, self.W, self.H)
        self.assertGreaterEqual(top - 1.2 * proof.AMBITUS_FS, proof.RING_EDGE - 1e-9)
        self.assertLessEqual(bot + 0.4 * proof.AMBITUS_FS, self.H - proof.RING_EDGE + 1e-9)


class LiftedLabelTest(unittest.TestCase):
    """A label of the proof moves up off a tempo mark or an earlier label."""

    def test_a_free_label_stays(self):
        self.assertEqual(proof.lifted(10.0, 80.0, 60.0, 100.0, [(200.0, 80.0, 260.0, 100.0)]), 97.0)

    def test_a_covering_label_moves_above_every_box_in_the_way(self):
        taken = [(20.0, 90.0, 40.0, 110.0), (30.0, 65.0, 50.0, 85.0)]
        self.assertEqual(proof.lifted(10.0, 80.0, 60.0, 100.0, taken), 61.0)

    def test_with_no_room_above_it_stays(self):
        self.assertEqual(proof.lifted(10.0, 5.0, 60.0, 25.0, [(0.0, 8.0, 99.0, 30.0)]), 22.0)


class MarksLineTest(unittest.TestCase):
    """A score of two or more parts says on the proof what is not carried into every part."""

    def test_two_parts_are_warned(self):
        line = proof.marks_line(["Violino I", "Viola"])
        self.assertIn("tempo mark that the program does not know", line)
        self.assertNotIn("top part", line)          # fixed: every part prints a known mark
        self.assertNotIn("movement", line)          # fixed: the barline and the mark split the rests

    def test_one_part_is_not(self):
        self.assertEqual(proof.marks_line(["Viola"]), "")


if __name__ == "__main__":
    unittest.main()
