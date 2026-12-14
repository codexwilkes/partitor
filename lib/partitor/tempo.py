# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Nathan Wilkes
"""Tempo words and metronome marks: which printed phrase above a system is a tempo mark.

A phrase is a tempo mark only when every word of it is in the lists below and at least one of
them names a tempo (or when it ends in a metronome mark). No fuzzy match: a word that the
reader misreads is a miss, never a wrong mark."""
from __future__ import annotations

import re
import unicodedata

# A word that names a tempo by itself. Italian, German, French, English.
HEADS = frozenset("""
grave largo larghetto lento adagio adagietto andante andantino moderato allegretto allegro
vivace vivacissimo presto prestissimo tempo
langsam lebhaft schnell rasch bewegt maessig massig gemaechlich gemachlich ruhig feierlich
zuegig zugig
lent modere vif anime vite
slow slowly fast moderately lively quickly brisk
""".split())

# A word that may stand with a tempo word, and never alone.
MODIFIERS = frozenset("""
a al alla assai ben brio comodo con cantabile commodo d da de di e ed espressivo fuoco
giusto grazia grazioso il in l la lo ma maestoso marcia meno menuetto minuetto molto mosso
moto ne non piu poco primo quasi scherzando sempre sostenuto spirito stesso tanto troppo un
uno agitato animato appassionato
nicht sehr etwas nicht zu und mit
pas tres peu et avec
ma very quite not too with
""".split())

# Two words that name a tempo together.
PAIRS = frozenset([("piu", "mosso"), ("meno", "mosso"), ("poco", "mosso")])

# "= 120", "= c. 60", "= 108-116": the number of a metronome mark, after its note sign (the
# sign is a glyph of a music font, or what the text reader makes of it: at most 3 characters).
_METRONOME = re.compile(
    r"^(?P<head>.*?)[\[(]?\s*(?:M\.\s?M\.\s*)?(?:(?<!\S)\S{1,3}\s?)?=\s*(?:ca?\.\s*)?"
    r"(?P<n>\d{2,3})(?:\s*[-–]\s*\d{2,3})?\s*[\])]?$")
BPM_MIN, BPM_MAX = 30, 250


def _phrase_words(text: str) -> list[str]:
    """_phrase_words -> the words of a phrase, lower case, without accents and punctuation."""
    t = text.lower().replace("ß", "ss")
    t = unicodedata.normalize("NFKD", t)
    t = "".join(c for c in t if not unicodedata.combining(c))
    return [w for w in re.split(r"[\s.,:;!'’\-–—()\[\]]+", t) if w]


def _words_are_tempo(words: list[str]) -> bool:
    """Every word known, and at least one of them (or a pair) names a tempo."""
    known = HEADS | MODIFIERS
    if not words or any(w not in known and w not in ("i", "ii", "1") for w in words):
        return False
    return any(w in HEADS for w in words) or any(p in PAIRS for p in zip(words, words[1:]))


def is_tempo_mark(text: str) -> bool:
    """is_tempo_mark -> True for a phrase that is a tempo mark: tempo words with their
    modifiers ("Allegro ma non tanto", "Tempo I", "Più mosso"), a metronome mark ("= 120"), or
    both. "dolce", "Solo II", "a 2", "cresc.", a dynamic, a rehearsal letter, a voice name and
    a title with other words ("Sinfonia Allegro") are not."""
    t = " ".join(text.split())
    m = _METRONOME.match(t)
    if m:
        if not BPM_MIN <= int(m.group("n")) <= BPM_MAX:
            return False
        head = _phrase_words(m.group("head"))
        return not head or _words_are_tempo(head)
    return _words_are_tempo(_phrase_words(t))
