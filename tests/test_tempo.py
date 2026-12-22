# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Nathan Wilkes
"""Tests of the tempo word list and the metronome pattern (lib/partitor/tempo.py)."""
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, "..", "lib"))

from partitor import tempo  # noqa: E402


class TempoMarkTest(unittest.TestCase):
    def test_tempo_words_of_four_languages(self):
        for text in ("Adagio", "Allegro", "Allegro ma non tanto", "Andante con moto",
                     "Tempo I", "a tempo", "Più mosso", "Meno mosso", "Allegro.",
                     "Tempo di Menuetto", "Sehr langsam", "Mäßig", "Très vif",
                     "Modéré", "Lively", "Very slow"):
            self.assertTrue(tempo.is_tempo_mark(text), text)

    def test_metronome_marks(self):
        for text in ("= 120", "♩ = 120", "Allegro (♩ = 132)", "M.M. ♩ = 60", "J = c. 66",
                     "Andante = 72-80"):
            self.assertTrue(tempo.is_tempo_mark(text), text)

    def test_a_gradual_change_is_a_mark(self):
        for text in ("rit.", "poco rit.", "Rit. - - -", "molto rall.", "accel.", "ritardando", "poco a poco accelerando",
                     "ritard.", "riten.", "Ritenuto", "allargando", "stringendo", "un poco rit."):
            self.assertTrue(tempo.is_tempo_mark(text), text)
            self.assertTrue(tempo.is_gradual(text), text)
        for text in ("Adagio", "a tempo", "Tempo I", "Più mosso", "= 120", ""):
            self.assertFalse(tempo.is_gradual(text), text)

    def test_a_syllable_is_no_gradual_change(self):
        # the text of a real psalm: "ve - lo - ci - ter cur - rit,", "ae - di - fi - ca - ve - rit"
        for text in ("rit", "rit,", "- rit", "cur - rit,", "rall", "accel", "riten", "string", "string."):
            self.assertFalse(tempo.is_tempo_mark(text), text)

    def test_two_printings_of_one_mark(self):
        for a, b in (("rit.", "Rit."), ("rit.", "ritard."), ("Allegro", "Allegro."), ("a tempo", "A Tempo,")):
            self.assertTrue(tempo.same_mark(a, b), (a, b))
        for a, b in (("rit.", "a tempo"), ("Allegro", "Adagio")):
            self.assertFalse(tempo.same_mark(a, b), (a, b))

    def test_other_text_is_no_tempo_mark(self):
        for text in ("dolce", "Solo", "Solo II", "a 2", "a2", "cresc.", "sempre più f.", "più",
                     "meno", "mosso", "con brio", "p", "sf", "A", "12", "Sinfon.", "Concert.",
                     "Cap.", "(Tenore I)", "Dialogo", "KV 620", "Sinfonia Allegro",
                     "Allegro Flauti", "Allegr", "= 5", "= 1600", "x = 120 y", "espressivo"):
            self.assertFalse(tempo.is_tempo_mark(text), text)


if __name__ == "__main__":
    unittest.main()
