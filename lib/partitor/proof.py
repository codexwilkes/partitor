# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Nathan Wilkes
"""Proof PDF: bar marks, rings and the ambitus on the preview pages."""
from __future__ import annotations

import os
import re
import shutil
from pathlib import Path

from . import outfile
from .bars import effective_systems, renumber, system_dropped, tempo_of
from .clef import (
    AMB_SHOW, ambitus_candidates, ambitus_report, ambitus_shown, part_extremes, pitch_name,
    side_checked,
)
from .config import SCORE_FILE
from .console import event
from .library import item_file, load_item, natural_key, part_names


def proof_from_preview(item: Path) -> Path | None:
    """Join preview/page-*.png into proof.pdf (one page each), remove
    preview/, then label it (annotate_proof). proof.pdf opens in File
    Station and on a phone."""
    import pymupdf
    pdir = item / "preview"
    pngs = sorted(pdir.glob("page-*.png"), key=lambda p: natural_key(p.name))
    if not pngs:
        return None
    doc = pymupdf.open()
    for png in pngs:
        img = pymupdf.open(png)
        r = img[0].rect
        page = doc.new_page(width=r.width, height=r.height)
        page.insert_image(page.rect, filename=str(png))
    out = item_file(item, "proof.pdf")
    tmp = out.with_name(out.name + ".tmp")
    doc.save(tmp, garbage=3, deflate=True)
    outfile.replace_file(tmp, out)
    shutil.rmtree(pdir, ignore_errors=True)
    annotate_proof(item)
    return out


def _proof_pages(data: dict) -> list[int]:
    """Source page numbers (1-based) of the proof pages, in order."""
    m = re.fullmatch(r"\s*(\d+)\s*-\s*(\d+)\s*", str(data.get("pages") or ""))
    return list(range(int(m.group(1)), int(m.group(2)) + 1)) if m else []


def proof_places(e: dict, ef: dict, pages: list[int]) -> list["dict | None"]:
    """proof_places -> where each bar of an effective system stands on the proof: page (from 0),
    left and right edge, top of the top staff and bottom of the lowest one. x and y are all
    fractions of the page HEIGHT (the proof page keeps the shape of the source page). None per
    bar without positions."""
    g = e.get("geom") or {}
    st, wd = g.get("staves") or [], [float(w) for w in ef.get("widths") or []]
    count = int(ef.get("bars", ef.get("nbars", 0)) or 0)
    if not (st and g.get("h") and g.get("page")) or len(wd) != count:
        return [None] * count
    h, pno = float(g["h"]), int(g["page"])
    sp = (float(st[0][2]) - float(st[0][1])) / 4.0
    edge = min(float(s[0]) for s in st)
    page = pages.index(pno) if pno in pages else pno - 1
    out: list["dict | None"] = []
    for w in wd:
        out.append({"page": page, "x0": round(edge / h, 4), "x1": round((edge + w * sp) / h, 4),
                    "top": round(float(st[0][1]) / h, 4), "bottom": round(float(st[-1][2]) / h, 4)})
        edge += w * sp
    return out


CROP_W_SP = 26.0        # a candidate picture: at most this wide (staff spaces), about 2 bars
CROP_ABOVE_SP, CROP_BELOW_SP = 3.0, 2.6     # and from this far above the staff (or the head) to below


def candidate_view(data: dict, e: dict, c: dict, pages: "list[int] | None" = None) -> "dict | None":
    """candidate_view -> where a candidate note (clef.ambitus_candidates: staff, x, step) stands
    on the proof, for its picture (AMB-PICK): page (from 0); x and y of the head; x0, x1, top,
    bottom of the crop (the head's bar and the nearer neighbour bar, at most CROP_W_SP wide, from
    CROP_ABOVE_SP above the staff or the head to CROP_BELOW_SP below); sp. All fractions of the
    page HEIGHT, as proof_places and the rings of annotate_proof (x and y of the analysis page
    times the proof page height / geom h). None without positions."""
    g = e.get("geom") or {}
    st = g.get("staves") or []
    k = int(c.get("staff", 0))
    if not (st and g.get("h") and g.get("page")) or k >= len(st):
        return None
    pages = _proof_pages(data) if pages is None else pages
    h, pno = float(g["h"]), int(g["page"])
    x0s, top, bot = (float(v) for v in st[k][:3])
    sp = (bot - top) / 4.0
    x, y = float(c["x"]), bot - int(c["step"]) * (bot - top) / 8.0
    edges = [min(float(s_[0]) for s_ in st)]
    for w in e.get("widths") or []:
        edges.append(edges[-1] + float(w) * (float(st[0][2]) - float(st[0][1])) / 4.0)
    i = max([j for j, v in enumerate(edges) if v <= x] or [0])
    a, b = (edges[i], edges[i + 1]) if i + 1 < len(edges) else (x - 6 * sp, x + 6 * sp)
    if i > 0 and x - a < b - x:                     # the nearer neighbour bar
        a = edges[i - 1]
    elif i + 2 < len(edges):
        b = edges[i + 2]
    half = CROP_W_SP / 2.0 * sp
    a, b = max(a, x - half), min(b, x + half)
    if b - a < 10 * sp:
        a, b = x - 5 * sp, x + 5 * sp
    r = lambda v: round(v / h, 4)
    return {"page": pages.index(pno) if pno in pages else pno - 1, "x": r(x), "y": r(y),
            "x0": r(max(0.0, a - 0.6 * sp)), "x1": r(b + 0.6 * sp),
            "top": r(max(0.0, min(top, y) - CROP_ABOVE_SP * sp)),
            "bottom": r(min(h, max(bot, y) + CROP_BELOW_SP * sp)), "sp": r(sp)}


def system_view(data: dict, e: dict) -> "dict | None":
    """system_view -> where a system stands on the proof, with a margin of 2.2 staff heights above
    and below: page (from 0), top and bottom as fractions of the page height. None without
    positions. A page frames the system and scrolls to it (DESIGN.md §12.6)."""
    g = e.get("geom") or {}
    st = g.get("staves") or []
    if not (st and g.get("h") and g.get("page")):
        return None
    h, hgt = float(g["h"]), max(4.0, float(st[0][2]) - float(st[0][1]))
    pages, pno = _proof_pages(data), int(g["page"])
    return {"page": pages.index(pno) if pno in pages else pno - 1,
            "top": round(max(0.0, (float(st[0][1]) - 2.2 * hgt) / h), 4),
            "bottom": round(min(1.0, (float(st[-1][2]) + 2.2 * hgt) / h), 4)}


def staff_place(data: dict, part: str, pages: "list[int] | None" = None) -> "dict | None":
    """staff_place -> where the first staff of a part stands on the proof: the system id, page
    (from 0), left and right edge, top and bottom of the staff, as proof_places gives them
    (fractions of the page HEIGHT). From the first system that has the part; None without
    positions. A page frames it while a problem or a form names the part (DESIGN.md §12.6)."""
    pages = _proof_pages(data) if pages is None else pages
    for e in data.get("systems") or []:
        m = list(e.get("map") or [])
        if part not in m:
            continue
        g = e.get("geom") or {}
        st, k = g.get("staves") or [], m.index(part)
        if k >= len(st) or not (g.get("h") and g.get("page")):
            return None
        h, pno = float(g["h"]), int(g["page"])
        x0, top, bottom = (float(v) for v in st[k][:3])
        sp = (float(st[0][2]) - float(st[0][1])) / 4.0
        width = sum(float(w) for w in e.get("widths") or []) * sp
        return {"system": e["id"], "page": pages.index(pno) if pno in pages else pno - 1,
                "x0": round(x0 / h, 4), "x1": round((x0 + width) / h, 4),
                "top": round(top / h, 4), "bottom": round(bottom / h, 4)}
    return None


PROOF_BAR = (0.62, 0.0, 0.62)       # bar numbers and barline ticks (magenta)
PROOF_WEAK = (0.95, 0.5, 0.0)       # a barline without a stroke through the gaps between the staves (orange)
PROOF_ALERT = (0.85, 0.0, 0.0)      # a bar number that differs from the number printed in the source (red)
PROOF_LETTER = (0.85, 0.38, 0.0)    # rehearsal letters (orange)
PROOF_TEMPO = (0.0, 0.42, 0.45)     # tempo marks (teal)
# Label sizes (pt on the proof page, which has the size of the source page). 0.31.0: larger, so
# that a laptop shows them readable in a proof column half the screen wide (operator, 2026-12-05).
NAME_FS = 15.0     # part name above a staff
BAR_FS = 17.0      # bar numbers
LETTER_FS = 17.0   # rehearsal letters
ID_FS = 20.0       # system id (p3.s1)
COUNT_FS = 13.0    # "3 bars" under the system id
AMBITUS_FS = 11.0  # the label of a ringed lowest or highest note
HEAD_FS = 14.0     # the line at the top of a page (shrunk to the page width)
TICK = 14.0        # length of the barline tick above the top staff


UNSTROKED_MIN = 8   # barlines a score needs before "no stroke anywhere" is trusted


def unstroked_score(systems: list[dict]) -> bool:
    """unstroked_score -> no barline of the score has a stroke through the
    gaps between the staves (barlines drawn per staff; one-staff scores):
    the mark then says nothing about any one of them. systems: as detected."""
    total = 0
    for e in systems:
        inner = max(0, int(e.get("bars", 0) or 0) - 1)     # barlines between two bars
        if len(set(e.get("weak") or [])) < inner:
            return False
        total += inner
    return total >= UNSTROKED_MIN


def proof_bars(page, e: dict, ef: dict, rules: dict, f: float, sts: list, prev_last: int | None = None,
               plain: bool = False, tempo: "list | None" = None, taken: "list | None" = None) -> None:
    """Draw the bars of one system on a proof page: a tick at each barline
    above the top staff, the bar number after it (magenta; '48 cont.' for a
    bar that completes the bar before it) and a boxed rehearsal letter
    (orange). Barlines: the system's widths (staff spaces from the staff
    start, bar edits applied) times the staff space. The first bar's number
    stands right of the part name above the staff. A number is red when it differs
    from the one the source prints at that bar ('(printed N)'), and the first
    number of a system is red when it does not follow the last one of the
    system before it ('(after N)', prev_last): the places where the count of
    barlines is probably wrong. A label moves up off a printed tempo mark (tempo box);
    taken: gets the marks and the labels drawn, so that later labels stay off them."""
    import pymupdf
    g = e["geom"]
    nums = e.get("bar_nums") or []
    wd = [float(w) for w in ef.get("widths") or []]
    if not nums or len(wd) != len(nums) or not sts:
        return
    x0 = min(float(st[0]) for st in g["staves"])
    top, bot = float(g["staves"][0][1]), float(g["staves"][0][2])
    sp = (bot - top) / 4.0
    ty = top * f                                  # top line of the top staff
    letters = {int(m[0]): m[1] for m in e.get("marks") or []}
    # barlines that may be false; plain: the whole score has no stroke, none is marked
    weak = set() if plain else {int(i) for i in ef.get("weak") or []}
    printed = {int(a[0]): int(a[1]) for a in ef.get("anchors") or []}     # bar index -> the number the source prints there
    split = set(rules.get("split") or [])
    incipit = set(rules.get("incipit") or [])
    maps = e.get("map") or []
    nm = maps[0] if maps else ""
    name_w = pymupdf.get_text_length(nm if nm not in ("?", "-") else "(left out)",
                                     fontname="helv", fontsize=NAME_FS) + 8
    edge = x0
    base = ty - TICK - 3                          # baseline of the labels
    end = 0.0                                     # right end of the label before: labels do not overlap
    taken = [] if taken is None else taken
    marked = [tuple(v * f for v in m["box"]) for m in tempo or [] if m.get("box")]
    taken += marked
    for i, n in enumerate(nums):
        left = edge * f
        edge += wd[i] * sp
        if i > 0:                                 # tick at the barline before bar i
            page.draw_line((left, ty - TICK), (left, ty - 1), color=PROOF_WEAK if i - 1 in weak else PROOF_BAR,
                           width=2.4 if i - 1 in weak else 1.4)
        lab = str(n) + (" cont." if f"{e['id']}:{i}" in split else "")
        if i > 0 and i - 1 in weak:
            lab += " ?"                                   # no stroke through the gaps: check this barline
        off = i in printed and printed[i] != n
        if off:
            lab += f" (printed {printed[i]})"             # the count and the source disagree here
        elif i == 0 and prev_last is not None and n not in (prev_last, prev_last + 1) \
                and e["id"] not in incipit and e["id"] not in (rules.get("pickup") or []):
            off = True
            lab += f" (after {prev_last})"                # the system before ended at another number
        if i == 0 and e["id"] in incipit:
            lab = "inc."                           # an incipit has no number
        x = max(left + 2 + (name_w if i == 0 else 0), end + 4)
        if i in letters:
            fs = LETTER_FS
            tw = pymupdf.get_text_length(letters[i], fontname="hebo", fontsize=fs)
            box = pymupdf.Rect(x, base - fs - 1, x + tw + 6, base + 3)
            page.draw_rect(box, color=PROOF_LETTER, fill=(1, 1, 1), width=1.4)
            page.insert_text((x + 3, base), letters[i], fontsize=fs, fontname="hebo",
                             color=PROOF_LETTER)
            x = box.x1 + 2
        lw = pymupdf.get_text_length(lab, fontname="hebo", fontsize=BAR_FS)
        by = lifted(x - 1, base - BAR_FS + 1, x + lw + 1, base + 3, marked)
        page.draw_rect(pymupdf.Rect(x - 1, by - BAR_FS + 1, x + lw + 1, by + 3), color=None,
                       fill=(1, 1, 1), fill_opacity=0.6)
        taken.append((x - 1, by - BAR_FS + 1, x + lw + 1, by + 3))
        page.insert_text((x, by), lab, fontsize=BAR_FS, fontname="hebo",
                         color=PROOF_ALERT if off else PROOF_BAR)
        for k, text in enumerate(m["text"] for m in tempo or [] if m["bar"] == i):
            tl = f"tempo: {text} (bar {n})"
            tw = pymupdf.get_text_length(tl, fontname="hebo", fontsize=BAR_FS)
            ty_ = by - (k + 1) * (BAR_FS + 4)            # above the bar number
            tx = max(2.0, min(x, page.rect.width - tw - 4))
            ty_ = lifted(tx - 1, ty_ - BAR_FS + 1, tx + tw + 1, ty_ + 3, marked)
            page.draw_rect(pymupdf.Rect(tx - 1, ty_ - BAR_FS + 1, tx + tw + 1, ty_ + 3), color=None,
                           fill=(1, 1, 1), fill_opacity=0.85)
            page.insert_text((tx, ty_), tl, fontsize=BAR_FS, fontname="hebo", color=PROOF_TEMPO)
            taken.append((tx - 1, ty_ - BAR_FS + 1, tx + tw + 1, ty_ + 3))
        end = x + lw


def lifted(x0: float, y0: float, x1: float, y1: float, taken: list) -> float:
    """lifted -> the baseline of a label (box x0 y0 x1 y1, baseline 3 pt above y1), moved
    up until it covers none of the boxes of taken. It stays on the page: with no room above,
    where it was."""
    h, at = y1 - y0, y1
    while True:
        hit = [b for b in taken if b[0] < x1 and b[2] > x0 and b[1] < at and b[3] > at - h]
        if not hit:
            return at - 3
        at = min(b[1] for b in hit) - 1
        if at - h < 0:
            return y1 - 3


def proof_head(pno: int, need: int, plain: bool) -> str:
    """The line at the top of a proof page, in plain words: the source page, the systems whose parts
    must be chosen, and what the marks of the bars mean. plain: no barline of the score has a stroke
    between the staves, so none is marked orange. The line is not longer than the line of 0.50.0 for
    the same page (it is scaled to the page width: a longer line has a smaller font)."""
    marks = "no barline is marked: none has a stroke" if plain else "orange ?: maybe no barline"
    return (f"source page {pno}"
            + (f"  ·  {need} system{'s' if need != 1 else ''}: choose the parts (red)" if need else "")
            + f"  |  bar numbers in magenta (red: not as printed)  ·  {marks}  ·  letter in a box: rehearsal letter")


def ambitus_line(amb: dict) -> str:
    """The line of page 1: the lowest and highest note of each part (not the parts with ambitus off).
    Empty when no part prints a range: a bare "range:" says nothing."""
    shown = [a_ for a_ in amb.values() if a_.get("from") != "off"]
    if not any(a_.get("range") for a_ in shown):
        return ""
    return "range: " + "  ·  ".join(
        f"{p_} {a_.get('range') or 'none'}" + (" (by hand)" if a_.get("from") == "operator" else "")
        for p_, a_ in amb.items() if a_.get("from") != "off")


def marks_line(parts: list) -> str:
    """The warning of page 1 for a score of two or more parts: what the program does not carry
    into every part, and gives no other sign of. Empty for one part."""
    if len(parts) < 2:
        return ""
    return ("check each part: a tempo mark that the program does not know can be missing "
            "(rit. and accel. are not copied)")


RING_EDGE = 4.0    # pt: the white box of a ring label stays this far inside the page edge


def ring_label_at(cx: float, ly: float, width: float, page_w: float, page_h: float) -> tuple[float, float]:
    """ring_label_at -> (x, baseline y) of the label of a ringed note. The label starts just
    right of the ring centre and stands below (low) or above (high) the ring; near an edge of
    the page it moves in, so that the text and its white box stay inside the page (S-39).
    width: the text width at AMBITUS_FS."""
    x = max(RING_EDGE + 2.0, min(cx + 1.0, page_w - RING_EDGE - 2.0 - width))
    y = max(RING_EDGE + 1.2 * AMBITUS_FS, min(ly, page_h - RING_EDGE - 0.4 * AMBITUS_FS))
    return x, y


def ambitus_label(part: str, which: str, pitch: str, bar, number: int = 0) -> str:
    """The label of a ringed lowest or highest note. It stands on its system: no system id.
    number: a candidate of a doubtful side (AMB-PICK), as the CLI lists it (x N strikes it)."""
    return f"{part} {which}" + (f" {number}:" if number else "") + f" {pitch}" + (
        f", bar {bar}" if bar else "")


def annotate_proof(item: Path, data: dict | None = None) -> None:
    """Redraw proof.pdf from its page images with labels from score.yaml:
    a header per page (source page), each system's name (p8.s2) in blue,
    each staff's part above its start in black; a system that needs a
    choice gets a red frame and '? suggestion' per staff; each part's
    lowest and highest note is ringed in green and named; the bars of each
    system: a tick at each barline, the bar number (magenta) and the
    rehearsal letters (orange, boxed), as the parts will print them; and
    page 1 lists the ambitus of every part. Run after detect and again
    after every change to the maps, part names, ambitus or bar rules.
    data: the layout to draw (the bars menu shows edits not yet saved);
    default: the saved score.yaml."""
    import pymupdf
    proof = item_file(item, "proof.pdf")
    if not proof.is_file() or not item_file(item, SCORE_FILE).is_file():
        return
    if data is None:
        data = load_item(item)
    rules_ = data.get("bar_rules") or {}
    renumber(data)                      # bar numbers and letters follow the bar rules
    eff_ = {e["id"]: e for e in effective_systems(data.get("systems") or [], rules_)}
    plain = unstroked_score(data.get("systems") or [])
    src = pymupdf.open(proof)
    pages = _proof_pages(data)
    out = pymupdf.open()
    by_page: dict[int, list[dict]] = {}
    for e in data.get("systems") or []:
        g = e.get("geom")
        if g:
            by_page.setdefault(int(g["page"]), []).append(e)
    # ambitus: where each part's lowest and highest note stands (checked on
    # the proof before printing; operator request 2026-10-25)
    amb = {p_: (a_ if ambitus_shown(data, a_) else {**a_, "from": "off"})
           for p_, a_ in (data.get("ambitus") or {}).items()}      # not printed: not on the proof
    ext: dict[tuple[str, int], list[tuple]] = {}
    for part, a_ in amb.items():
        if a_.get("from") == "off":
            continue
        # a doubtful side that is not checked: each candidate to look at gets a numbered ring
        # (struck ones none); the other sides: the lowest and highest note (AMB-PICK)
        doubt = [s_ for s_ in ambitus_report(data, part)["sides"] if not side_checked(data, part, s_)]
        for sid, kk, which, xx, d, stp, bi in part_extremes(data, part):
            if which not in doubt:
                ext.setdefault((sid, kk), []).append((part, which, xx, d, stp, bi, 0))
        for side in doubt:
            shown = [(n, c) for n, c in enumerate(ambitus_candidates(data, part, side), 1)
                     if not c["struck"]][:AMB_SHOW]
            for n, c in shown:
                ext.setdefault((c["sid"], c["staff"]), []).append(
                    (part, side, c["x"], c["d"], c["step"], c["bi"], n))
    amb_line = ambitus_line(amb)
    prev_last: dict[str, int] = {}              # system id -> the last number of the system before it (same movement)
    last = None
    for e in data.get("systems") or []:
        nums_ = e.get("bar_nums") or []
        if e.get("restart"):
            last = None
        if system_dropped(e) or not nums_:
            continue
        if last is not None:
            prev_last[e["id"]] = last
        last = int(nums_[-1])
    for k, sp_page in enumerate(src):
        imgs = sp_page.get_images(full=True)
        if not imgs:
            continue
        pix = pymupdf.Pixmap(src, imgs[0][0])
        page = out.new_page(width=sp_page.rect.width, height=sp_page.rect.height)
        page.insert_image(page.rect, pixmap=pix)
        pno = pages[k] if k < len(pages) else k + 1
        need = [e for e in by_page.get(pno, []) if "?" in (e.get("map") or [])]
        head = proof_head(pno, len(need), plain)
        hw = pymupdf.get_text_length(head, fontname="hebo", fontsize=HEAD_FS)
        hfs = min(HEAD_FS, HEAD_FS * (page.rect.width - 16) / max(hw, 1.0))
        page.insert_text((8, 18), head, fontsize=hfs, fontname="hebo",
                         color=(0.8, 0, 0) if need else (0, 0, 0.6))
        if k == 0 and amb:
            aw = pymupdf.get_text_length(amb_line, fontname="helv", fontsize=AMBITUS_FS)
            afs = min(AMBITUS_FS, AMBITUS_FS * (page.rect.width - 16) / max(aw, 1.0))
            page.insert_text((8, 32), amb_line, fontsize=afs, fontname="helv",
                             color=(0, 0.45, 0))
        warn = marks_line(part_names(data)) if k == 0 else ""
        if warn:
            ww = pymupdf.get_text_length(warn, fontname="helv", fontsize=AMBITUS_FS)
            wfs = min(AMBITUS_FS, AMBITUS_FS * (page.rect.width - 16) / max(ww, 1.0))
            page.insert_text((8, 44 if amb_line else 32), warn, fontsize=wfs, fontname="helv",
                             color=(0.8, 0, 0))
        taken: list = []                        # boxes of the marks and labels of this page
        for e in by_page.get(pno, []):
            g = e["geom"]
            f = page.rect.height / float(g["h"])
            sts = [(x0 * f, t * f, b * f) for x0, t, b in g["staves"]]
            uncertain = "?" in (e.get("map") or [])
            col = (0.8, 0, 0) if uncertain else (0, 0, 0.6)
            hgt = max(4.0, sts[0][2] - sts[0][1])
            if uncertain:
                x0 = min(s_[0] for s_ in sts) - 0.6 * hgt
                page.draw_rect(pymupdf.Rect(x0, sts[0][1] - TICK - BAR_FS - 6,
                                            page.rect.width - 4, sts[-1][2] + 0.5 * hgt),
                               color=col, width=2)
            page.insert_text((max(2.0, sts[0][0] - 3.2 * hgt), sts[0][1] - 0.5 * hgt),
                             e["id"] + (" dropped" if system_dropped(e) else ""),
                             fontsize=ID_FS, fontname="hebo", color=col)
            nb = len(eff_.get(e["id"], e).get("widths") or [])
            if nb and not system_dropped(e):               # how many bars the program counts here
                # under the top staff: the margin beside it holds the large staff number
                page.insert_text((max(2.0, sts[0][0] - 3.2 * hgt), sts[0][2] + COUNT_FS + 2),
                                 f"{nb} bar" + ("s" if nb != 1 else ""), fontsize=COUNT_FS, fontname="helv",
                                 color=PROOF_BAR)
            maps = e.get("map") or []
            sug = e.get("suggest") or []
            proof_bars(page, e, eff_.get(e["id"], e), rules_, f, sts, prev_last.get(e["id"]), plain,
                       tempo_of(e, eff_.get(e["id"], e), rules_), taken)
            for j, (x0, t, b) in enumerate(sts):
                name = maps[j] if j < len(maps) else "?"
                if name == "?":
                    txt = f"? {sug[j]}" if j < len(sug) else "?"
                elif name == "-":
                    txt = "(left out)"
                else:
                    txt = name
                fs = NAME_FS
                w = pymupdf.get_text_length(txt, fontname="helv", fontsize=fs)
                r = pymupdf.Rect(x0 + 2, t - fs - 3, x0 + w + 6, t - 1)
                page.draw_rect(r, color=None, fill=(1, 1, 1), fill_opacity=0.85)
                page.insert_text((x0 + 4, t - 3), txt, fontsize=fs, fontname="helv",
                                 color=(0.8, 0, 0) if name == "?" else (0, 0, 0))
                bnums = e.get("bar_nums") or []
                for part, which, xx, d, stp, bi, num in ext.get((e["id"], j), []):
                    if not xx:
                        continue
                    cx, cy = xx * f, b - stp * (b - t) / 8.0
                    rad = max(3.0, 0.22 * (b - t))
                    page.draw_circle((cx, cy), rad, color=(0, 0.55, 0), width=1.5)
                    bn = int(bnums[min(int(bi), len(bnums) - 1)]) if bnums and bi is not None else None
                    lbl = ambitus_label(part, which, pitch_name(d), bn, num)
                    ly = cy + rad + AMBITUS_FS if which == "low" else cy - rad - 3
                    lw_ = pymupdf.get_text_length(lbl, fontname="helv", fontsize=AMBITUS_FS)
                    lx, ly = ring_label_at(cx, ly, lw_, page.rect.width, page.rect.height)
                    ly = lifted(lx - 2, ly - AMBITUS_FS, lx + lw_ + 2, ly + 3, taken)
                    taken.append((lx - 2, ly - AMBITUS_FS, lx + lw_ + 2, ly + 2))
                    page.draw_rect(pymupdf.Rect(lx - 2, ly - AMBITUS_FS, lx + lw_ + 2, ly + 2),
                                   color=None, fill=(1, 1, 1), fill_opacity=0.85)
                    page.insert_text((lx, ly), lbl, fontsize=AMBITUS_FS, fontname="helv",
                                     color=(0, 0.45, 0))
    tmp = proof.with_name(proof.name + ".tmp")
    out.save(tmp, garbage=3, deflate=True)
    src.close()
    outfile.replace_file(tmp, proof)
    event("proof", folder=item.name)
