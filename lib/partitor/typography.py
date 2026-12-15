# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Nathan Wilkes
"""Fonts and text measure; the cut and fold guides of printed sheets; the assembly text of fold-outs."""
from __future__ import annotations

import os
from pathlib import Path


# ── Typography (DESIGN.md §5.5): EB Garamond and Source Sans 3 (OFL), embedded ──
FONT_FILES = {"regular": ("EBGaramond-Regular.ttf", "tiro"),
              "italic": ("EBGaramond-Italic.ttf", "tiit"),
              "bold": ("EBGaramond-SemiBold.ttf", "tibo"),
              # Bravura (SMuFL, OFL): time-signature digits for multi-bar
              # rest counts, as engravers set them
              "music": ("Bravura.otf", "tibo"),
              # Source Sans 3 (OFL), upright: the bar numbers (Medium) and the boxed
              # rehearsal letters (Semibold), plain shapes that survive a copy of a copy.
              # Fallback: the built-in Helvetica.
              "sans": ("SourceSans3-Medium.ttf", "helv"),
              "sansbold": ("SourceSans3-Semibold.ttf", "hebo")}
_FONTS: dict[str, tuple[str, str | None, object]] = {}


def font_dirs() -> list[Path]:
    """Where the fonts are: PARTITOR_FONTS, share/fonts of the repo this
    script belongs to (clone, tests), /opt/partitor/fonts, the fonts/ folder
    next to this script."""
    out = []
    if os.environ.get("PARTITOR_FONTS"):
        out.append(Path(os.environ["PARTITOR_FONTS"]))
    here = Path(__file__).resolve().parents[1]   # lib/ (this file is lib/partitor/typography.py)
    out += [here.parent / "share" / "fonts", Path("/opt/partitor/fonts"), here / "fonts"]
    return out


def _font(kind: str) -> tuple[str, str | None, object]:
    """_font -> (fontname for insert_text, fontfile or None, measurer).
    Falls back to the built-in Times (Helvetica for the sans kinds) when the file is not found."""
    import pymupdf
    if kind not in _FONTS:
        fname, base = FONT_FILES[kind]
        path = next((d / fname for d in font_dirs() if (d / fname).is_file()), None)
        if path is not None:
            _FONTS[kind] = (f"pt-{kind}", str(path), pymupdf.Font(fontfile=str(path)))
        else:
            _FONTS[kind] = (base, None, pymupdf.Font(base))
    return _FONTS[kind]


def missing_fonts() -> list[str]:
    """missing_fonts -> the font files that are not found (the text then uses the built-in
    Times, which has no music glyphs: no clef in an ambitus, no digits in a multi-bar rest;
    Helvetica for the sans kinds)."""
    return [FONT_FILES[k][0] for k in FONT_FILES if _font(k)[1] is None]


def text_len(text: str, kind: str, size: float) -> float:
    return _font(kind)[2].text_length(text, fontsize=size)


def put_text(page: pymupdf.Page, xy: tuple[float, float], text: str, kind: str,
             size: float) -> None:
    name, file, _ = _font(kind)
    if file:
        page.insert_text(xy, text, fontsize=size, fontname=name, fontfile=file)
    else:
        page.insert_text(xy, text, fontsize=size, fontname=name)


TURN_BAD = 100.0        # a page turn that does not fall at a section boundary
PAGE_COST = 30.0        # each page of music
SHORT_LAST = 50.0       # last page with fewer than MIN_LAST_LINES lines
MIN_LAST_LINES = 3      # a part's last page holds at least this many lines
FILL_COST = 10.0        # unfilled share of a page (squared), pages before the last
# turns=rest (0.3.0-dev.37, `repage`): the player turns only while resting.
TURN_HARD = 1000.0      # a turn while playing (always worse than any other cost)
TURN_MOVE = 150.0       # turns=rest: a turn at a movement start, no rest (not always attacca)
REPAGE_FILL = 40.0      # unfilled share of a page (squared); medium weight
REST_TURN_MIN = 2       # a rest turn: a multi-bar rest of at least this many bars
# turnplan (0.8.3): turn classes of the spread / fold-out planner. A turn while
# playing is high but finite (a rehearsal part with a bad turn beats no part).
PLAN_REST_ONE = 100.0   # a turn at a one-bar rest (two bars or more: 0)
PLAN_FOLD = 300.0       # one fold-out (its two end turns are rest turns, counted apart)
PLAN_BRIDGE = 800.0     # a turn while playing, but one staff rests next to it (tape a few notes)
PLAN_BAD = 5000.0       # a turn while playing, no staff rests


CROP_MARK = (14.4, 50.4)   # pt from each side edge: the short cut marks (cutline marks)
CROP_LEN = 36.0            # pt: length of a crop mark at the top and foot of a fold-out sheet or flap
CUT_DASHES = "[4 3] 0"     # the dotted cut line


def cut_mark(page: pymupdf.Page, x: float, ph: float, cutline: str) -> bool:
    """cut_mark -> True when it drew a vertical cut line at x on a page of height ph, as the
    layout key cutline says: dotted = a dotted line over the full height; marks = a short
    mark at the top and one at the foot; off = nothing."""
    if cutline == "dotted":
        page.draw_line((x, 0), (x, ph), color=(0.5, 0.5, 0.5), width=0.6, dashes=CUT_DASHES)
    elif cutline == "marks":
        for a, b in ((0.0, CROP_LEN), (ph - CROP_LEN, ph)):
            page.draw_line((x, a), (x, b), color=(0, 0, 0), width=0.5)
    return cutline != "off"


def cut_words(cutline: str, where: str = "") -> str:
    """cut_words -> what the player does at the cut, as the printed notes say it
    ('Cut at the left dotted line', 'Cut at the crop marks', 'Trim 1/2 in off the edge').
    where: 'left', 'right' or '' (the free edge of a flap)."""
    side = f"{where} " if where else ""
    if cutline == "marks":
        return f"Cut at the {side}crop marks"
    if cutline == "off":
        return f"Trim 1/2 in off the {side}edge of the flap, no line is printed"
    return f"Cut at the {side}dotted line"


EDGE_PT = 5.0 * 72.0 / 25.4    # the guide labels stay this far inside the page (a printer edge, MIN_MARGIN_MM)
LABEL_TOP = EDGE_PT + 6.5     # baseline of a label at the top: its letters start EDGE_PT down
LABEL_FOOT = EDGE_PT + 2.5    # baseline of a label at the foot: its descenders end EDGE_PT up


def sheet_guides(page: pymupdf.Page, fold_x: float, ph: float, cut_x: float, mt: float,
                  note: str, hint: str = "", lines: bool = True, cutline: str = "dotted") -> None:
    """Dotted fold line and the cut line (cutline, see cut_mark) on a fold-out sheet,
    with a note and a line for the printer at the foot (sheet number, flip edge, place)."""
    if lines:                # front only: a second set on the back would never meet the first
        page.draw_line((fold_x, 0), (fold_x, ph), color=(0.5, 0.5, 0.5), width=0.6, dashes=CUT_DASHES)
        put_text(page, (fold_x + 3, ph - LABEL_FOOT), "fold", "regular", 6.5)
        if cut_mark(page, cut_x, ph, cutline):
            put_text(page, (cut_x + (3 if cut_x < fold_x else -34), LABEL_TOP), "cut 1/2 in", "regular", 6.5)
    put_text(page, (fold_x - text_len(note, "italic", 7) / 2, max(mt - 10, LABEL_TOP)), note, "italic", 7)
    if hint:
        put_text(page, (fold_x - text_len(hint, "italic", 7) / 2, ph - LABEL_FOOT - 1), hint, "italic", 7)


def flap_guides(page: pymupdf.Page, cut_x: float, tape_x: float, ph: float, mt: float,
                 note: str, hint: str, cutline: str = "dotted") -> None:
    """Cut line of a flap on a Letter page (cutline, see cut_mark; the 1/2 in beyond it is
    cut off), a mark at the tape edge, a note and a line for the printer at the foot."""
    if cut_mark(page, cut_x, ph, cutline):
        put_text(page, (cut_x + (3 if cut_x < tape_x else -34), LABEL_TOP), "cut 1/2 in", "regular", 6.5)
    on_left = tape_x < cut_x
    tw = text_len("tape edge", "regular", 6.5)
    put_text(page, (tape_x + EDGE_PT if on_left else tape_x - EDGE_PT - tw, ph - LABEL_FOOT - 9),
             "tape edge", "regular", 6.5)
    mid = (cut_x + tape_x) / 2
    put_text(page, (mid - text_len(note, "italic", 7) / 2, max(mt - 10, LABEL_TOP)), note, "italic", 7)
    put_text(page, (mid - text_len(hint, "italic", 7) / 2, ph - LABEL_FOOT - 1), hint, "italic", 7)


def page_ranges(pages: list[int], total: int) -> str:
    """page_ranges -> '1-4, 7-9' for the pages 1..total without `pages`."""
    skip = set(pages)
    out, a = [], None
    for n in range(1, total + 2):
        keep = n <= total and n not in skip
        if keep and a is None:
            a = n
        elif not keep and a is not None:
            out.append(str(a) if n - 1 == a else f"{a}-{n - 1}")
            a = None
    return ", ".join(out)


def strip_text(name: str, part_file: str, n: int, paper: str = "letter") -> str:
    """strip_text -> the text of <part>-assemble.txt of a long strip (P-057): what to print, the
    order of the pages and where to tape them."""
    sheet = {"letter": "Letter paper (8.5 x 11 in)", "a4": "A4 paper"}.get(paper, "the part paper")
    return "\n".join([
        f"{name}: print and assemble the long strip", "",
        f"This part has {n} page{'s' if n != 1 else ''} with no page turn. Lay them side by side, left to right,",
        "on the stands, or tape them into one strip.", "",
        "1. Print the part file", f"   {part_file}",
        f"   on {sheet}, one side only. Print all pages.",
        "2. Put the pages in order, page 1 on the left. Each page has its number at the top right",
        "   corner (for example 2/" + str(n) + ") and an arrow to the next page.",
        "3. Put the right edge of each page against the left edge of the next one, the printed sides up.",
        "   The right edge of each page but the last has a dotted line 2 mm from the edge, marked 'tape here'.",
        "4. Tape each joint on the back with narrow tape. Do not cover the music.", ""])


def assemble_text(name: str, part_file: str, sheet_file: str, flap_file: str, small: str, big: str,
                  places: dict, total: int, cutline: str = "dotted", large: tuple | None = None) -> str:
    """assemble_text -> the text of <part>-assemble.txt: the two ways to make the
    fold-outs, what to print for each, and where each one goes. cutline: the layout
    key of that name (how the cut is shown). small, big: the part paper and the sheet paper,
    as the text names them ("Letter paper (8.5 x 11 in)", "ledger paper (17 x 11 in)").
    large: (large part file, large flap file, large paper as named, the trim at that size in
    inches, True when a blank strip at the foot is cut off) when the large-print copy is made
    (0.8.36): a third way, cut and tape at the large size (no paper holds two large faces side
    by side, so no sheet). Moved from render in 0.8.36."""
    cut = {"dotted": "cut at the dotted line marked 'cut'. This takes 1/2 in off the flap.",
           "marks": "cut between the crop marks marked 'cut'. This takes 1/2 in off the flap.",
           "off": "trim 1/2 in off the free edge of the flap. No cut line is printed."}[cutline]
    n = len(places)
    plural = "s" if n != 1 else ""
    every = sorted(x for p in places.values() for x in p["pdf"])
    rng = page_ranges(every, total)
    out = [f"{name}: print and assemble", "",
           f"This part has {n} fold-out{plural}. A fold-out gives the player three pages with no page turn.",
           "Make each fold-out in one of two ways. Both ways give the same pages.", "",
           "A. With a ledger printer (cut and fold)", "",
           "1. Print the part file", f"   {part_file}",
           f"   on {small}, double-sided. Flip on the long edge.",
           f"   Print only these pages: {rng}. The other pages come from the sheets.",
           "2. Print the sheet file", f"   {sheet_file}",
           f"   on {big}, double-sided. Flip on the short edge.",
           "   Each sheet is two PDF pages: the front, then the back.",
           f"3. On each sheet, {cut}",
           "4. Fold each sheet at the dotted line in the middle. The flap folds forward over its page.",
           "5. Put each sheet in its place in the printed stack:", ""]
    for gi in sorted(places):
        p = places[gi]
        out.append(f"   Sheet {p['sheet']} of {n}: {p['where']} (pages {' and '.join(p['labels'])}).")
    out += ["", "B. With a Letter printer only (cut and tape)", "",
            "1. Print the part file", f"   {part_file}",
            f"   on {small}, double-sided, all pages. Flip on the long edge.",
            "2. Print the flap file", f"   {flap_file}",
            f"   on {small}, one side only. Each page is one flap.",
            f"3. On each flap page, {cut}",
            "4. Put the flap next to its page, edge to edge, the printed sides up. Tape the joint on",
            "   the back with narrow tape. Fold the flap forward over its page.",
            "5. Join each flap to its page:", ""]
    for gi in sorted(places):
        p = places[gi]
        out.append(f"   Flap {p['sheet']} of {n}: tape its {'left' if p['edge'] == 'right' else 'right'} "
                   f"edge to the {p['edge']} edge of page {p['bound_label']} (page {p['bound_pdf']} "
                   "of the part file).")
    if large:
        lpart, lflap, sheet, trim, foot = large
        across = ([] if not foot else
                  ["   " + {"dotted": "Cut off the blank strip at the foot at the dotted line across the sheet.",
                           "marks": "Cut off the blank strip at the foot between the marks at the side edges.",
                           "off": "Cut off the blank strip at the foot, 14.24 in from the top (no line is printed)."
                           }[cutline]])
        out += ["", f"C. Large copy on {sheet} (cut and tape)", "",
                "1. Print the large part file", f"   {lpart}",
                f"   on {sheet}, double-sided, all pages. Flip on the long edge.", *across,
                "2. Print the large flap file", f"   {lflap}",
                f"   on {sheet}, one side only. Each page is one flap.", *across,
                f"3. On each flap page, {cut.replace('1/2 in', f'{trim:.2f} in')}",
                "4. Tape each flap to its page as in B, step 5 (the same page numbers)."]
    out += ["", "Then punch or bind the stack.", "",
            "A fold-out needs a rest at both ends: unfold the flap at the start, fold it in before the turn."]
    return "\n".join(out) + "\n"
