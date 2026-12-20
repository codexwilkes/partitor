# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Nathan Wilkes
"""The answers of each question (DESIGN.md §12.6): every form that an answer can take, once.

A question with more than one form checks its answer here first (`forms_of`): an answer that
matches no form is refused with the text that the question printed before this list existed.
Each form says how the musician page sends it (`web`), or why the page does not. A new answer
of the CLI thus needs a Form here, and the parity test (platforms/browser/tests/
test_browser_parity.py) then asks for its page path.

Patterns are written from the parsers, not from the help text, and are at least as wide as the
parser: the parser still refuses a bad value (a part number out of range, a bar that does not
exist) with its own text. Level 0: data and one pure function; no partitor import."""
from __future__ import annotations

import re
from dataclasses import dataclass


@dataclass(frozen=True)
class Form:
    id: str        # stable, kebab-case: "new-part", "join-below", "rename"
    pattern: str   # full match on the stripped answer, re.IGNORECASE
    means: str     # plain words: docs and help
    example: str   # one answer that the parser takes on the fixture of its test
    web: str       # "form" | "button" | "text" | "fold" | "n/a"
    why: str = ""  # needed for "text", "fold", "n/a": the reason, or the release that adds a form


WEB = ("form", "button", "text", "fold", "n/a")

# console.ask reads these itself (q stops, ? and "? words" show the help); Enter is the default
COMMON: tuple[Form, ...] = (
    Form("enter", r"", "Enter: the default answer", "", "button"),
    Form("stop", r"q", "stop; what is saved stays", "q", "button"),
    Form("back", r"<", "take the last answer of a new score back (while it has one)", "<", "button",
         "the page shows Back under the question"),
    Form("help", r"\?", "the help of this question", "?", "n/a",
         "the page shows Help for this screen from help.json and does not ask the engine"),
    Form("help-search", r"\?\s+.+", "search the help", "? bar numbers", "n/a",
         "the page searches help.json itself"),
)

_YES = (Form("yes", r"y.*", "yes", "y", "button"),
        Form("no", r"n.*", "no", "n", "button"),
        Form("other", r".+", "another answer: the default, or asked again where there is none", "x",
             "n/a", "the page shows Yes and No only"))
_TEXT = (Form("text", r".+", "the text", "Magnificat", "form"),)
_PART = (Form("part", r".+", "a part by its number or its name", "1", "button"),)

ITEM_KEYS = "tpbgkhlecsavozrufmx"           # cli_main.ITEM_MENU_CHOICES (a test checks)
_ITEM_WORDS = "lecumrxf"                    # keys that read the words after them

ANSWERS: dict[str, tuple[Form, ...]] = {
    "parts.staff_numbers": (
        Form("numbers", r"[\d\s,]*\d[\d\s,]*", "one part number for each staff, top first; 0 leaves a "
             "staff out; the same number twice is one part on two staves", "1 2", "form"),
        Form("new-part", r"n", "make a new part, then give its name", "n", "form"),
        Form("back", r"b", "back to the system before", "b", "button"),
        Form("join-below", r"j", "this system and the one below it are one system", "j", "button"),
        Form("drop-system", r"d", "leave the whole system out", "d", "button"),
    ),
    "parts.new_name": (
        Form("name", r".+", "the name of the new part", "Chor I", "form"),
    ),
    "parts.names": (
        Form("no-extract", r"\d+\s*=\s*-", "do not extract part N", "3=-", "form"),
        Form("extract", r"\d+\s*=\s*\+", "extract part N again", "3=+", "form"),
        Form("rename", r"\d+\s*=\s*.+", "give part N a new name", "1=Soprano", "form"),
        Form("join", r"\d+\s*\+\s*\d+", "part N goes into part M: one part on two staves", "2+1", "form"),
        Form("keep-staff", r"\d+\s*/\s*(\d+|last)", "of a part on two staves, keep only staff k", "1/last",
             "form"),
        Form("unjoin", r"unjoin\s+\S+", "take back the join of two systems (as analyse --unjoin p5:4); "
             "the score is analysed again after a yes", "unjoin p1:3", "form"),
        Form("split", r"split\s+\S+", "cut a system in two after a staff (as analyse --split p5:4); "
             "the score is analysed again after a yes", "split p1:2", "form"),
        Form("unsplit", r"unsplit\s+\S+", "take back a cut of a system (as analyse --unsplit p5:4); "
             "the score is analysed again after a yes", "unsplit p1:2", "form"),
        Form("ask-system", r"s\s+\S+", "ask system S again after the names (an id such as p7.s1, or its "
             "number)", "s p1.s1", "form"),
        Form("all-names", r"[^=+/]*[^=+/\s][^=+/]*", "a comma list: a new name for each part", "A,T,B",
             "fold", "the name fields of the form do the same"),
    ),
    "item.menu": tuple(
        Form(f"key-{k}", rf"{k}(\s+.*)?", f"menu key {k}", k,
             "n/a" if k == "o" else "button",
             "the page shows the problems already" if k == "o" else "")
        for k in ITEM_KEYS if k not in _ITEM_WORDS + "z") + (
        Form("take-back-n", r"z\s+\d+", "take back change N of the history", "z 1", "form"),
        Form("key-z", r"z(\s+.*)?", "menu key z: take back the last change", "z", "button"),
        Form("with-parts", r"[rx]\s+.+", "build or repage only these parts", "r 1", "form"),
        Form("plan-group", r"f\s+--group\s+.+", "try a group that the item does not have (as plan "
             "--group): its page-turn options, nothing saved", "f --group Trial=1,2", "form"),
        Form("plan-option", r"f\s+.+\s+\d+", "set a page-turn option of a part", "f A 1", "n/a",
             "the page sends f PART, then the number of the row at plan.option"),
        Form("plan-table", r"f\s+.+", "the page-turn plan of one part", "f A", "button"),
        Form("with-part", r"[lecum]\s+.+", "the key for one part", "l A", "n/a",
             "the page sends the key alone; the engine then asks part.pick or cues.part"),
    ) + tuple(Form(f"key-{k}", k, f"menu key {k}", k, "button") for k in _ITEM_WORDS),
    "library.menu": (
        Form("open", r"\d{1,4}|\d{4}-\d{1,2}-\d{1,4}|\d{4}-\d{1,4}|[a-e]", "open a piece by its "
             "number, or one of the five changed last by its letter", "1", "form"),
        Form("new", r"n", "a new score from the inbox", "n", "n/a",
             "the page starts a new score with its file picker (New score from a PDF)"),
        Form("filter", r"/.*", "show only the pieces with these words", "/Schein", "n/a",
             "the page lists the pieces of one browser, which are few"),
        Form("next-page", r"\+", "the next page of the list", "+", "n/a", "the page lists every piece"),
        Form("previous-page", r"-", "the page before", "-", "n/a", "the page lists every piece"),
    ),
    "bars.menu": (
        Form("delete-barline", r"d(\s.*)?", "remove a barline: two bars become one", "d 1:2", "form"),
        Form("add-barline", r"a(\s.*)?", "add a barline: a bar becomes two", "a 1:2 60", "form"),
        Form("undo", r"u(\s.*)?", "take back the last a or d of a system", "u 1", "form"),
        Form("real", r"r(\s.*)?", "a doubtful barline is real", "r 1:2", "form"),
        Form("keep-printed", r"k(\s.*)?", "keep the printed numbers of a system", "k 1", "form"),
        Form("pickup", r"p(\s.*)?", "the first bar of a movement is a pickup, or not", "p 1", "form"),
        Form("incipit", r"i(\s.*)?", "the first bar of a movement is an incipit, or not", "i 1", "form"),
        Form("completes", r"s(\s.*)?", "a bar completes the bar before it", "s 1:2", "form"),
        Form("first-bar", r"f(\s.*)?", "the number of the first bar of a system", "f 1=17", "form"),
        Form("letters", r"m(\s.*)?", "rehearsal letters at these bars", "m 2 3", "form"),
        Form("tempo", r"t(\s.*)?", "add or remove a tempo mark at a bar", "t 17 Allegro", "form"),
        Form("list", r"b(\s.*)?", "list the bars of a system", "b 1", "n/a", "the proof shows the bars"),
        Form("draw", r"v(\s.*)?", "draw the proof with the changes", "v", "button"),
        Form("leave", r"x", "leave and save nothing", "x", "button"),
    ),
    "ambitus.check": (
        Form("strike", r"x\s*\d+", "candidate N is not a note: the range ends at the next one", "x1",
             "button"),
        Form("unstrike", r"u\s*\d+", "take back the strike of candidate N", "u1", "button"),
        Form("keep", r"k", "keep the ambitus as read (as Enter)", "k", "n/a",
             "Use (Enter) takes the range as it is (0.63.0)"),
        Form("auto", r"auto|on", "read the ambitus from the notes", "auto", "n/a",
             "the ambitus of this question is read from the notes already: Use or Keep"),
        Form("off", r"off", "no ambitus for this part", "off", "form"),
        Form("range", r"[^-]*-.*", "the lowest and the highest note, such as G3-E5", "G3-E5", "form"),
    ),
    "ambitus.value": (
        Form("clef", r"clef\s+\S+", "the clef read for this part is right", "clef G2", "button"),
        Form("auto", r"auto", "read the ambitus from the notes", "auto", "form"),
        Form("off", r"off", "no ambitus", "off", "form"),
        Form("on", r"on", "an ambitus also for a continuo part", "on", "form"),
        Form("range", r"[^-]*-.*", "the lowest and the highest note, such as G3-E5", "G3-E5", "form"),
    ),
    "ambitus.unread": (
        Form("keep", r"keep", "use the ranges as read (the notes on ledger lines are read right)",
             "keep", "button"),
        Form("off", r"off", "no ambitus for this piece", "off", "button"),
        Form("type", r"k", "type the ranges now, part by part", "k", "button"),
    ),
    "groups.change": (
        Form("delete", r"[^=]*[^=\s][^=]*=\s*", "delete the group", "Low=", "button"),
        Form("make", r"[^=]*[^=\s][^=]*=.+", "make a group of these part numbers", "Low=2,3", "form"),
    ),
    "cues.cue": (
        Form("remove", r"d\s.*", "remove cue N", "d 1", "form"),
        Form("word-cue", r"[\"'][^=]*[\"']\s*=.*", "a word at a bar", "\"Tutti\"=2", "form"),
        Form("cue", r"[^=]*\S[^=]*=.*", "the voice of a part above a rest, at these bars", "1=2", "form"),
    ),
    "pages.move": (
        Form("clear", r"clear", "clear the manual page breaks of the part (as pages --clear)", "clear", "form"),
        Form("move", r".*=.*", "move the last systems of a page to the next page", "1=1", "form"),
    ),
    "item.set": (
        Form("part-pairs", r"[^=]*:[^=]*=.*", "a setting of one part", "A:gap=11", "form"),
        Form("pairs", r".*=.*", "settings as key=value", "gap=11", "form"),
    ),
    "new.pages": (
        Form("all", r"all", "all pages", "all", "form"),
        Form("pieces", r"pieces", "find the pieces of the PDF first (as partitor pieces), then asked again",
             "pieces", "form"),
        Form("range", r"\d+\s*-\s*\d+", "a range of pages, such as 8-9", "1-1", "form"),
        Form("pages", r"\d+", "one page", "1", "form"),
    ),
    "layout.pages": (
        Form("auto", r"auto", "as many pages as the music needs", "auto", "form"),
        Form("pages", r"[+-]?[\d_]+", "this number of pages", "2", "form"),
    ),
    "new.pdf": (
        Form("number", r"[+-]?[\d_]+", "the number of a PDF of the inbox", "1", "n/a",
             "the file picker gives the PDF"),
    ),
    "bars.pickup": (
        Form("incipit", r"i.*", "an incipit", "i", "button"),
        Form("neither", r"n.*", "neither", "n", "button"),
        Form("pickup", r".*", "a pickup (also any other answer, as before)", "p", "button"),
    ),
    "plan.option": (
        Form("number", r"\d+", "the number (#) of a row: set that option", "1", "form"),
    ),
    "layout.paper": (
        Form("paper", r".+", "a paper size", "a4", "button"),
    ),
    "new.title": _TEXT, "new.composer": _TEXT, "new.composer_short": _TEXT, "meta.": _TEXT,
    "meta.composer_short": _TEXT, "short.value": _TEXT,
    "part.pick": _PART, "cues.part": _PART, "short.part": _PART, "ambitus.part": _PART,
    "analyse.again": _YES, "bars.add_barline": _YES, "bars.keep_printed": _YES,
    "bars.remove_barline": _YES, "bars.split": _YES, "history.back": _YES, "item.rename": _YES,
    "new.build": _YES, "parts.drop_above": _YES, "parts.redetect": _YES,
}

SPLIT: dict[str, str] = {"parts.names": ";"}      # keys whose answer holds several items

# the keys whose parser checks forms_of first (DESIGN.md §12.6); the others the console reads
GATED = ("item.menu", "library.menu", "bars.menu", "parts.staff_numbers", "parts.names",
         "parts.new_name", "groups.change", "ambitus.check", "ambitus.value", "ambitus.unread",
         "cues.cue", "pages.move", "item.set", "new.pages", "layout.pages", "bars.pickup", "new.pdf", "plan.option")

_RE: dict[str, list[tuple[str, re.Pattern]]] = {}


def _compiled(key: str) -> list[tuple[str, re.Pattern]]:
    if key not in _RE:
        _RE[key] = [(f.id, re.compile(f.pattern, re.IGNORECASE | re.DOTALL))
                    for f in COMMON + ANSWERS[key]]
    return _RE[key]


def forms_of(key: str, text: str, forms: dict[str, tuple[Form, ...]] | None = None) -> list[str] | None:
    """forms_of -> the form id of each item of the answer (first Form that matches wins);
    None when an item matches no Form of the key. COMMON is matched first. An answer of a key
    in SPLIT is cut into its items there; empty items are skipped. forms: another table (tests)."""
    if forms is not None:
        pats = [(f.id, re.compile(f.pattern, re.IGNORECASE | re.DOTALL)) for f in COMMON + forms[key]]
    else:
        pats = _compiled(key)
    text = (text or "").strip()
    sep = SPLIT.get(key)
    items = [x.strip() for x in text.split(sep) if x.strip()] if sep and text else [text]
    out = []
    for it in items:
        hit = next((i for i, p in pats if p.fullmatch(it)), None)
        if hit is None:
            return None
        out.append(hit)
    return out
