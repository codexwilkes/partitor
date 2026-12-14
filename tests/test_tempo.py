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

    def test_other_text_is_no_tempo_mark(self):
        for text in ("dolce", "Solo", "Solo II", "a 2", "a2", "cresc.", "sempre più f.", "più",
                     "meno", "mosso", "con brio", "p", "sf", "A", "12", "Sinfon.", "Concert.",
                     "Cap.", "(Tenore I)", "Dialogo", "KV 620", "Sinfonia Allegro",
                     "Allegro Flauti", "Allegr", "= 5", "= 1600", "x = 120 y", "espressivo"):
            self.assertFalse(tempo.is_tempo_mark(text), text)


if __name__ == "__main__":
    unittest.main()
