# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Nathan Wilkes
"""Ink ownership, safety gate and barline detection for one page."""
from __future__ import annotations

import itertools
import re

import cv2
import numpy as np
import pymupdf

from . import config, tempo, vision
from .accel import components, label_mask, morph_ex
from .clef import clef_signature, ledger_counts, note_steps, staff_ext
from .config import (
    BAND_MARGIN, BARNUM_ZONE_SP, BRACKET_MAX_SP, BRACKET_ZONE_SP, CHAIN_SP, CLOSE_SP,
    DISCARD_NAMES, DUST_AREA_SP2, D_BARNUM, D_BRACKET, D_CONNECTOR, D_EDGE, D_FOOTER, D_HEADER,
    D_LABEL, D_NOISE, D_NOMUSIC, EDGE_LEFT_SP, EDGE_RIGHT_SP, FOOTER_TEXT_SP, GATE_CLASSES,
    GROUP_GAP_SP, LABEL_ABOVE_SP, NOISE_AREA_SP2, OWN_DISCARD, OWN_HEADER_BASE, OWN_NONE,
    PAGE_FOOTER_SP, SP_MAX_PX, SP_MIN_PX, TEXT_ABOVE_FRAC, TEXT_REVIEW_FRAC, THIN_VERTICAL_SP,
)
from .model import PageResult, Staff
from .vision import (
    binarize, clean_label, clean_title, detect_staves, dewarp, drawn_box, estimate_skew, flatten,
    gap_column_fraction,
    cut_groups, group_systems, is_cue_text, is_footer_text, join_groups, layer_words, looks_like_text, ocr_line, split_marks,
    read_text, render_page, rotate, rows_with_run, run_lengths, staff_tracks, text_in_rect,
)


# =============================================================================
# Ownership
# =============================================================================
DOTTED_MIN_SP = 6.0       # least distance from the staff start of a barline known only from


MARGIN_NUMBER_W_SP = 5.0  # a lone page number is narrower than this ...
MARGIN_NUMBER_OFF = 0.3   # ... and this far from the page centre (page widths)


def margin_item(box: tuple[int, int, int, int], width: int, sp: float) -> bool:
    """margin_item -> a narrow item near an outer edge of the page (x0, y0,
    x1, y1): where a page number stands in a page header."""
    x0, _, x1, _ = box
    return x1 - x0 <= MARGIN_NUMBER_W_SP * sp \
        and abs((x0 + x1) / 2 - width / 2) > MARGIN_NUMBER_OFF * width


def running_head(title: str, pno: int, margin: bool = False) -> bool:
    """running_head -> the "title" of a later page is a page header, no
    movement start: it begins or ends with that page's number ("7 Canzon
    ..."), or with any number when its row has an item near an outer edge
    (margin: the printed number of a page can differ from the PDF page)."""
    words = title.split()
    if pno <= 0 or len(words) < 2:
        return False
    ends = (words[0], words[-1])
    return str(pno + 1) in ends or (margin and any(w.isdigit() for w in ends))


COURTESY_MIN_SP = 1.0     # a barline before a warning sign stands this far from the staff end ...
COURTESY_MAX_SP = 4.0     # ... and no farther


def courtesy_barline(ink: np.ndarray, sts: list[Staff], sp: float,
                     maybe: list[int], counted: list[int] = ()) -> int | None:
    """courtesy_barline -> x of the barline before a warning sign at the end
    of a system (a time or mensuration sign for the next system), else None.
    It is a possible barline (detect_barlines) 1-4 sp before the staff end,
    where no staff has a full-height line at the end itself: the staves run
    on past the barline to hold the sign. A line within 1.5 sp of a counted
    barline is that barline: no change."""
    xend = min(st.x1 for st in sts)
    near = [x for x in maybe if COURTESY_MIN_SP * sp <= xend - x <= COURTESY_MAX_SP * sp
            and all(abs(x - b) > 1.5 * sp for b in counted)]
    if not near:
        return None
    for st in sts:
        band = ink[int(st.top):int(st.bottom) + 1,
                   max(0, int(st.x1 - 0.8 * sp)):int(st.x1 + 0.3 * sp) + 1]
        if band.size and (band.mean(axis=0) >= 0.92).any():
            return None
    return max(near)


SIGN_GAP_SP = 0.6         # a sign "close beside" a barline starts within this distance ...
SIGN_W_SP = 2.5           # ... is no wider than this ...
SIGN_H_SP = 1.4           # ... at least this high (a notehead is about 1 sp; a C sign 1.6) ...
SIGN_CLEAR_SP = 1.0       # ... and has this much blank space after it
SIGN_ALIKE = 0.7          # median overlap of the sign between the staves (0-1)


def sign_barline(ink: np.ndarray, sts: list[Staff], sp: float, thick: int, x: int) -> bool:
    """sign_barline -> True when the possible barline at x is a barline with a
    time or mensuration sign close on its right. On every staff (2 or more):
    the line does not go past the outer staff lines (a stem mostly does); a
    narrow, high mark starts close beside it, with blank space after it; and
    the mark is nearly the same on the staves (notes differ)."""
    if len(sts) < 2:
        return False
    marks = []
    for st in sts:
        t, b = int(st.top), int(st.bottom)
        x0 = max(0, x - int(0.4 * sp))
        full = np.flatnonzero(ink[t:b + 1, x0:x + int(0.4 * sp) + 1].mean(axis=0) >= 0.92)
        if not full.size:
            return False
        c0, c1 = x0 + int(full[0]), x0 + int(full[-1]) + 1
        edge, far = max(2, int(0.2 * sp)), int(0.7 * sp)
        for out in (ink[max(0, t - far):max(0, t - edge), c0:c1], ink[b + edge + 1:b + far + 1, c0:c1]):
            if out.size and out.any(axis=1).mean() > 0.2:
                return False                       # the line goes past the staff
        right = ink[t:b + 1, c1:c1 + int((SIGN_GAP_SP + SIGN_W_SP + SIGN_CLEAR_SP) * sp) + 1].copy()
        for ly in st.lines:
            y = int(round(ly)) - t
            right[max(0, y - thick):max(0, y + thick + 1)] = False
        cols = np.flatnonzero(right.any(axis=0))
        if not cols.size or cols[0] > SIGN_GAP_SP * sp:
            return False
        first = end = int(cols[0])
        for c in cols:
            if c - end > SIGN_CLEAR_SP * sp:       # blank space: the sign has ended
                break
            end = int(c)
        mark = right[:, first:end + 1]
        rows = np.flatnonzero(mark.any(axis=1))
        if mark.shape[1] > SIGN_W_SP * sp or rows[-1] - rows[0] + 1 < SIGN_H_SP * sp:
            return False
        marks.append(cv2.resize(mark.astype(np.float32), (24, 64)) > 0.3)
    alike = [float((a & c).sum()) / max(1, int((a | c).sum()))
             for i, a in enumerate(marks) for c in marks[i + 1:]]
    return float(np.median(alike)) >= SIGN_ALIKE


def detect_barlines(owner: np.ndarray, conn: np.ndarray, ink: np.ndarray,
                    staves: list[Staff], idxs: list[int], sp: float,
                    thick: int, dotted_out: list[int] | None = None,
                    weak_out: list[int] | None = None,
                    maybe_out: list[int] | None = None) -> list[int]:
    """detect_barlines -> x of the barlines in one system (system start
    excluded), left to right. dotted_out (when given) receives the x of the
    barlines found by (D) only: Mensurstriche, drawn in the gaps. weak_out
    (when given) receives the x of the barlines kept without (C), no stroke
    through a gap, and not found by (B) on every staff of the system: a note
    stem, a digit or the edge of a clef that stands at one x on several staves
    looks the same (score C: five false bars). A line that (B) finds on every
    staff (2 or more) at one x is a barline drawn per staff (an engraving with
    no connector), unless a staff starts there (a system-start line).
    maybe_out (when given, 2+ staves) receives the x of possible barlines:
    lines as in (B) but clear on one side only, on every staff, and not kept
    (a barline with a mensuration sign close beside it). They are not
    counted: only a printed bar number or the operator adds one.

    Evidence: (C) connector pixels in a gap between two staves (barlines
    through the system); (D) a thin column at least 45% ink across a gap,
    with ink in its top and bottom fifth, broken (longest run under 60% of
    the gap: a stem is one stroke and touches one side), at one x in 2+
    gaps (dotted Mensurstriche in scans; with one gap
    only, together with B); (B) a thin column
    of the staff's own ink covering 92% of the staff height, with no ink
    0.25-0.6 sp on both sides inside the staff (a stem has its notehead
    on one side). A position is kept with (C), or (D), or with (B) on at least
    half of the staves (one staff: that staff). Positions within 0.8 sp
    merge (double bars, repeat signs). Nothing within 3.5 sp of the staff
    start counts: that is the clef zone (a C clef has two vertical bars).
    Dotted evidence (D) alone needs 6 sp: the tails of stacked G clefs
    reach into the gaps at one x and look like Mensurstriche (score B
    p4.s1: a false bar at 3.65 sp counted a bar too many)."""
    pts: list[tuple[float, str]] = []
    half: list[tuple[float, int]] = []            # (x, staff): clear on one side
    sts = [staves[i] for i in idxs]
    x0 = min(s.x0 for s in sts)
    x1 = max(s.x1 for s in sts)
    ngaps = 0
    for gi, (a, b) in enumerate(zip(sts, sts[1:])):
        g0, g1 = int(a.bottom + thick) + 1, int(b.top - thick) - 1
        if g1 <= g0:
            continue
        ngaps += 1
        seg = ink[g0:g1, x0:x1 + 1]
        e = max(1, (g1 - g0) // 5)                 # spans the gap: ink in
        spans = seg[:e].any(axis=0) & seg[-e:].any(axis=0)   # top and bottom fifth
        dot = (seg.mean(axis=0) >= 0.45) & spans
        for c in np.flatnonzero(dot):              # broken, not one stroke
            col = np.concatenate(([0], seg[:, c].astype(np.int8), [0]))
            dd = np.diff(col)
            runs = np.flatnonzero(dd == -1) - np.flatnonzero(dd == 1)
            if runs.max() > 0.6 * (g1 - g0):
                dot[c] = False
        for kind, cols in (("C", conn[g0:g1, x0:x1 + 1].any(axis=0)),
                           (f"D{gi}", dot)):
            d = np.diff(np.concatenate(([0], cols.astype(np.int8), [0])))
            for u, v in zip(np.flatnonzero(d == 1), np.flatnonzero(d == -1)):
                if v - u <= 0.6 * sp:
                    pts.append((x0 + (u + v) / 2.0, kind))
    for i in idxs:
        st = staves[i]
        r0, r1 = int(st.top - thick), int(st.bottom + thick) + 1
        band = owner[r0:r1, st.x0:st.x1 + 1] == i
        cov = band.mean(axis=0)
        cand = cov >= 0.92
        d = np.diff(np.concatenate(([0], cand.astype(np.int8), [0])))
        inner = band.copy()
        for ly in st.lines:                       # interior without lines
            a0 = max(0, int(ly - thick) - r0)
            inner[a0:int(ly + thick) + 1 - r0] = False
        icov = inner.mean(axis=0)
        for u, v in zip(np.flatnonzero(d == 1), np.flatnonzero(d == -1)):
            if v - u > 0.6 * sp:
                continue
            lo1, lo0 = int(u - 0.6 * sp), int(u - 0.25 * sp)
            hi0, hi1 = int(v + 0.25 * sp), int(v + 0.6 * sp)
            sides = [icov[max(0, lo1):max(0, lo0)], icov[hi0:hi1]]
            fill = [sd.mean() for sd in sides if sd.size]
            if max(fill, default=1.0) < 0.06:     # clear on both sides
                pts.append((st.x0 + (u + v) / 2.0, f"B{i}"))
            elif min(fill, default=1.0) < 0.06:   # one side only: possible
                half.append((st.x0 + (u + v) / 2.0, i))
    pts.sort()
    clusters: list[list[tuple[float, str]]] = []
    for p in pts:
        if clusters and p[0] - clusters[-1][-1][0] <= 0.8 * sp:
            clusters[-1].append(p)
        else:
            clusters.append([p])
    need_b = 1 if len(idxs) == 1 else max(2, int(np.ceil(0.5 * len(idxs))))
    need_d = min(2, max(1, ngaps))
    out = []
    for cl in clusters:
        has_c = any(t == "C" for _, t in cl)
        nd = len({t for _, t in cl if t.startswith("D")})
        nb = len({t for _, t in cl if t.startswith("B")})
        # dotted gap columns in 2+ gaps (a stem never crosses two gaps at
        # one x); with one gap only, a staff barline must agree
        dotted = nd >= need_d and (ngaps >= 2 or nb >= 1)
        xc = float(np.mean([x for x, _ in cl]))
        only_d = dotted and not has_c and nb < need_b
        if (has_c or dotted or nb >= need_b) and xc > x0 + (DOTTED_MIN_SP if only_d else 3.5) * sp:
            out.append(int(round(xc)))
            if dotted and not has_c and dotted_out is not None:
                dotted_out.append(int(round(xc)))
            # drawn on every staff and at one x: a barline, not a stem (a stem has its notehead on
            # one side) nor a digit; but not the start line of a staff that starts here
            all_b = len(idxs) >= 2 and nb >= len(idxs) and \
                all(abs(xc - v) > 2.0 * sp for i in idxs for v in (staves[i].x0, staves[i].x0_found))
            if not has_c and not all_b and weak_out is not None:
                weak_out.append(int(round(xc)))
    if maybe_out is not None and len(idxs) >= 2:
        groups_: list[list[tuple[float, int]]] = []
        for p_ in sorted(half):
            if groups_ and p_[0] - groups_[-1][-1][0] <= 0.8 * sp:
                groups_[-1].append(p_)
            else:
                groups_.append([p_])
        for cl_ in groups_:
            xc = float(np.mean([x for x, _ in cl_]))
            if len({i for _, i in cl_}) == len(idxs) and xc > x0 + DOTTED_MIN_SP * sp:
                maybe_out.append(int(round(xc)))
    return out


def _box_of(members, stats: np.ndarray) -> tuple[int, int, int, int]:
    """_box_of -> (x0, y0, x1, y1) of a group of components"""
    return (int(min(stats[c][0] for c in members)), int(min(stats[c][1] for c in members)),
            int(max(stats[c][0] + stats[c][2] for c in members)), int(max(stats[c][1] + stats[c][3] for c in members)))


def _read_ahead(labels: np.ndarray, lines: list, digits: bool = False) -> None:
    """_read_ahead <label image> <[((x0, y0, x1, y1), components)]>: gives the lines of text that the next loop reads to
    vision.ocr_ahead, as the crops that the loop makes: with vision.read_text at double size, digits at their own."""
    crops = [label_mask(labels[y0:y1, x0:x1], members) for (x0, y0, x1, y1), members in lines]
    vision.ocr_ahead(crops if digits else [vision.doubled(c) for c in crops], digits)


def _mark_barnum(owner: np.ndarray, labels: np.ndarray, stats: np.ndarray, members) -> None:
    """_mark_barnum: the ink of these components is a printed bar number at a system start."""
    for c in members:
        x, y, cw, ch, _ = stats[c]
        blk = owner[y:y + ch, x:x + cw]
        blk[labels[y:y + ch, x:x + cw] == c] = D_BARNUM


MUSIC_FONTS = re.compile(r"emmentaler|feta|parmesan|bravura|petaluma|leland|sebastian|gonville|"
                         r"musescore|maestro|opus|sonata|petrucci|engraver|lassus|aloisen|november",
                         re.I)


def mark_bracket_tip(owner: np.ndarray, labels: np.ndarray, stats: np.ndarray, n: int,
                     grp: list, sp: float) -> None:
    """mark_bracket_tip: the system bracket (ink that starts left of the staves and runs from
    above the top staff down to its bottom line) is no music above the top staff: its hook, and a
    digit of the source's bar number that touches the hook, would stay in the top part."""
    if len(grp) < 2:
        return
    top, x0 = grp[0], int(min(st.x0 for st in grp))
    y1, xa = int(top.top - 0.2 * sp), int(x0 + 1.5 * sp)
    st_ = stats[1:n]
    keep = ~((st_[:, 0] >= x0 - 0.2 * sp) | (st_[:, 1] >= y1) | (st_[:, 1] + st_[:, 3] < float(top.bottom)))
    for c in (np.flatnonzero(keep) + 1).tolist():     # the tests of each component as numpy columns (1.2.6)
        x, y, _, ch, _ = stats[c]
        sel = labels[y:y1, x:xa] == c
        owner[y:y1, x:xa][sel] = D_CONNECTOR


BRACKET_INK_SP = 1.6     # the hook of the bracket ends this far right of the staff start at most
BRACKET_STROKE_SP = 0.25 # ... and its stroke, on the rows of the staff, this far


def bracket_ink(owner: np.ndarray, kept: np.ndarray, st: Staff, xa: int, sp: float) -> int:
    """bracket_ink -> pixels of the system bracket taken from staff st (D_BRACKET).

    xa: the first column of the system window, where the bracket was cut. A piece of the staff is
    bracket when it starts at the cut, stands beside discarded bracket ink, ends within
    BRACKET_INK_SP of the staff start, and is not farther than 1 sp from the staff: the stroke
    between the cut and the start of the lines, and a hook above or below the staff. A clef, a
    note, or the start barline touches the staff lines, so it is one piece with them and longer.
    Broken staff lines do not hold it (Schütz, In lectulo, p2: a hook joined the bracket to the start
    barline and to the bar of a C clef), so on the rows of the staff the piece is one stroke that
    ends at BRACKET_STROKE_SP. kept: letters of words at the start of a system, never taken."""
    y0, y1 = max(0, int(st.top - 4 * sp)), int(st.bottom + 4 * sp)
    x1 = int(st.x0 + 3 * sp)
    if xa < 1 or x1 <= xa:
        return 0
    blk = owner[y0:y1, xa:x1]
    mine = blk == st.idx
    out = owner[y0:y1, xa - 1] == D_BRACKET
    if not (mine[:, 0] & out).any():
        return 0
    n, lab, stats, _ = cv2.connectedComponentsWithStats(mine.astype(np.uint8), connectivity=8)
    took = 0
    for c in np.unique(lab[mine[:, 0] & out, 0]).tolist():
        x, y, cw, ch, area = (int(v) for v in stats[c])
        if xa + x + cw > st.x0 + BRACKET_INK_SP * sp or y0 + y > st.bottom + sp or y0 + y + ch < st.top - sp:
            continue
        sel = lab == c
        if kept[y0:y1, xa:x1][sel].any():
            continue
        rows = sel[int(st.top) - y0:int(st.bottom) + 1 - y0]
        runs = rows[:, 0].astype(int) + (rows[:, 1:] & ~rows[:, :-1]).sum(axis=1)
        if rows[:, max(0, int(st.x0 + BRACKET_STROKE_SP * sp) + 1 - xa):].any() or (runs > 1).mean() > 0.2:
            continue
        blk[sel] = D_BRACKET
        took += area
    return took


def text_digit_words(page) -> list:
    """text_digit_words -> words of 1 to 3 digits of the text layer, set in a text font, as
    (x0, y0, x1, y1, text) in points. A music font encodes its glyphs as characters too (a
    notehead of LilyPond's font is "6"): words of a music font are never numbers (0.61.4)."""
    out = []
    for b in page.get_text("rawdict").get("blocks", []):
        for ln in b.get("lines", []):
            for sp_ in ln.get("spans", []):
                if MUSIC_FONTS.search(sp_.get("font", "")):
                    continue
                word: list = []
                for ch in sp_.get("chars", []) + [None]:
                    if ch is not None and not ch["c"].isspace():
                        word.append(ch)
                        continue
                    t = "".join(c["c"] for c in word)
                    if word and re.fullmatch(r"\d{1,3}", t):
                        out.append((*drawn_box(page, (min(c["bbox"][0] for c in word), min(c["bbox"][1] for c in word),
                                                      max(c["bbox"][2] for c in word), max(c["bbox"][3] for c in word))), t))
                    word = []
    return out


def digit_word_at(words: list, rect_px: tuple, dpi: int, page_w: float):
    """digit_word_at -> (digits, word box in points, at the left of the page) of the word of 1 to
    3 digits (`words`: page.get_text("words") entries) that the pixel rectangle overlaps most, or
    None. A clip of the text layer cuts a word at the rectangle, and a number set in small type
    has its digits more than 0.4 sp apart, so each digit was read alone ("10" read "1", Op. 18/4-1,
    0.61.4). The third value is True for a word in the left fifth of the page (a number at the
    system start; its other digit is marked as bar number ink too)."""
    k = 72.0 / dpi
    x0, y0, x1, y1 = (v * k for v in rect_px)
    best, area = None, 0.0
    for w in words:
        ov = (min(x1, w[2]) - max(x0, w[0])) * (min(y1, w[3]) - max(y0, w[1]))
        if min(x1, w[2]) > max(x0, w[0]) and min(y1, w[3]) > max(y0, w[1]) and ov > area:
            best, area = w, ov
    if best is None:
        return None
    box = tuple(round(v, 1) for v in best[:4])
    return best[4], box, best[0] < 0.2 * page_w


def track_explained(yc: float, staves: list, sp: float) -> bool:
    """track_explained -> True when a staff track centred at row yc is an accepted staff: a staff
    centre within 1.6 sp, or the lines of a staff (1.1 sp out) hold yc (0.61.4; see the gate in
    analyse_page). A centre 1 sp out is a track that shares two lines with the staff: rows of
    ledger lines over fast high notes."""
    return any(abs((s.top + s.bottom) / 2 - yc) < 1.6 * sp
               or s.top - 1.1 * sp <= yc <= s.bottom + 1.1 * sp for s in staves)


def final_barline(ink: np.ndarray, sts: list[Staff], sp: float) -> int | None:
    """final_barline -> x of a final barline (a thin line and, right of it, a
    thick one) at the end of every staff of the system, else None. The thick
    line stands 0.25-0.6 sp beside the thin one, so (B) of detect_barlines
    rejects the pair."""
    ends = []
    for st in sts:
        c0 = max(0, int(st.x1 - 2.0 * sp))
        band = ink[int(st.top):int(st.bottom) + 1, c0:int(st.x1 + 0.3 * sp) + 1]
        full = band.mean(axis=0) >= 0.92
        d = np.diff(np.concatenate(([0], full.astype(np.int8), [0])))
        runs = list(zip(np.flatnonzero(d == 1), np.flatnonzero(d == -1)))
        if len(runs) < 2:
            return None
        (u0, v0), (u1, v1) = runs[-2], runs[-1]
        if v1 - u1 < 0.3 * sp or v0 - u0 >= 0.7 * (v1 - u1) or u1 - v0 > sp:
            return None
        ends.append(c0 + int(v1) - 1)
    return int(round(float(np.mean(ends)))) if ends else None


END_GAP_SP = 1.0          # the two lines of a final or double barline stand this near


def _pair_kind(band: np.ndarray, sp: float) -> str:
    """"final" (a thin line and, right of it, a thick one of 0.3 sp or more), "double" (two
    thin lines) or "" for the full-height lines of a staff band."""
    full = band.mean(axis=0) >= 0.92
    d = np.diff(np.concatenate(([0], full.astype(np.int8), [0])))
    runs = list(zip(np.flatnonzero(d == 1), np.flatnonzero(d == -1)))
    for (u0, v0), (u1, v1) in zip(runs, runs[1:]):
        if u1 - v0 > END_GAP_SP * sp:
            continue
        if v1 - u1 >= 0.3 * sp and v0 - u0 < 0.7 * (v1 - u1):
            return "final"
        if max(v0 - u0, v1 - u1) <= 0.45 * sp:
            return "double"
    return ""


def end_barlines(ink: np.ndarray, sts: list[Staff], sp: float, barlines: list[int],
                 repeats: "list[tuple[int, str]]") -> list[tuple[int, str]]:
    """end_barlines -> [(x, "final" or "double")] of the counted barlines of a system that
    are final or double barlines on every staff. A repeat barline is neither."""
    skip = {i for i, _ in repeats}
    out = []
    for i, x in enumerate(barlines):
        if i in skip:
            continue
        c0, c1 = max(0, int(x - 1.2 * sp)), int(x + 1.2 * sp) + 1
        kinds = {_pair_kind(ink[int(st.top):int(st.bottom) + 1, c0:c1], sp) for st in sts}
        if len(kinds) == 1 and "" not in kinds:
            out.append((int(x), kinds.pop()))
    return out


def text_rows(boxes: "list[tuple[int, int, int, int]]", sp: float) -> list[list[int]]:
    """text_rows -> the indices of the boxes that stand in one row (half of the lower one
    overlaps) no farther than 2 sp apart: the words of a phrase. Each row left first."""
    rows: list[list[int]] = []
    for i in sorted(range(len(boxes)), key=lambda i: boxes[i][0]):
        _, y0, _, y1 = boxes[i]
        x0 = boxes[i][0]
        for row in rows:
            _, a0, a1, a3 = boxes[row[-1]]
            if x0 - a1 <= 2.0 * sp and min(y1, a3) - max(y0, a0) >= 0.5 * min(y1 - y0, a3 - a0):
                row.append(i)
                break
        else:
            rows.append([i])
    return rows


def _row_box(boxes: "list[tuple[int, int, int, int]]", row: list[int]) -> tuple[int, int, int, int]:
    return (min(boxes[i][0] for i in row), min(boxes[i][1] for i in row),
            max(boxes[i][2] for i in row), max(boxes[i][3] for i in row))


def _under_word(stat: np.ndarray, words: "list | None") -> bool:
    """True when the middle of a component lies in the box of a text-layer word."""
    x, y = stat[0] + stat[2] / 2, stat[1] + stat[3] / 2
    return any(w[0] <= x <= w[2] and w[1] <= y <= w[3] for w in words or ())


MARK_ABOVE_SP = 8.0      # a tempo mark stands within this distance above the top staff ...
MARK_LEFT_SP = 10.0      # ... and no farther left of the staff start


def tempo_marks(page: pymupdf.Page, dpi: int, words: "list | None", labels: np.ndarray,
                stats: np.ndarray, lab_owner: np.ndarray, staves: list[Staff], k: int,
                grp: list[Staff], sp: float, ocr: bool, lower: bool = False) -> list[tuple[int, int, int, int, str]]:
    """tempo_marks -> [(x0, y0, x1, y1, text)] of the tempo marks above the top staff of a
    system (tempo.is_tempo_mark), left first. words: the text layer in px (vector pages),
    else None (scans). Ink that no layer word covers is read: a page can have a text layer
    (a footer) and draw its music text as shapes. Nothing changes owner: the marks are only
    noted. A gradual change (tempo.is_gradual) nearer to the staff above is left out: it can be
    a syllable of that staff's text. lower: grp is a lower staff of a system (own_marks), where
    such a mark counts: its part must not get a second copy."""
    top = grp[0]
    above = max([st.bottom for st in staves if st.bottom < top.top], default=-1e9)
    y0 = max(top.top - MARK_ABOVE_SP * sp, above + 1.0 * sp)
    y1 = top.top - 0.4 * sp                              # the middle of the word, at least
    xa, xb = top.x0 - MARK_LEFT_SP * sp, top.x1
    found: list[tuple[int, int, int, int, str]] = []

    def is_mark(text: str, a: int, b: int) -> bool:
        """is_mark: a tempo mark in the rows a to b, and no text of the staff above."""
        return tempo.is_tempo_mark(text) and (
            lower or not tempo.is_gradual(text) or a - above >= top.top - b)

    if words is not None:
        cand = [w for w in words if w[1] >= y0 and (w[1] + w[3]) / 2 <= y1 and w[2] > xa and w[0] < xb]
        boxes = [tuple(int(round(v)) for v in w[:4]) for w in cand]
        for row in text_rows(boxes, sp):
            text = " ".join(cand[i][4] for i in row)
            box = _row_box(boxes, row)
            if is_mark(text, box[1], box[3]):
                found.append((*box, text))
    if ocr:
        comps = [c for c in range(1, len(stats))
                 if int(lab_owner[c]) in (OWN_HEADER_BASE + k, top.idx)
                 and not _under_word(stats[c], words)
                 and stats[c][1] >= y0 and stats[c][1] + stats[c][3] <= top.top - 0.3 * sp
                 and stats[c][3] <= 3.0 * sp and stats[c][2] <= 8.0 * sp
                 and stats[c][0] + stats[c][2] > xa and stats[c][0] < xb]
        groups = group_components(comps, stats, sp)
        boxes = [(int(min(stats[c][0] for c in m)), int(min(stats[c][1] for c in m)),
                  int(max(stats[c][0] + stats[c][2] for c in m)),
                  int(max(stats[c][1] + stats[c][3] for c in m))) for m in groups]
        for row in text_rows(boxes, sp):
            gx0, gy0, gx1, gy1 = _row_box(boxes, row)
            members = [c for i in row for c in groups[i]]
            if gx1 - gx0 < 2.5 * sp or not 0.7 * sp <= gy1 - gy0 <= 3.5 * sp or len(members) < 3:
                continue
            crop = label_mask(labels[gy0:gy1, gx0:gx1], members)
            text = read_text(page, (gx0, gy0, gx1, gy1), dpi, crop, False, scale_up=True)
            if is_mark(text, gy0, gy1):
                found.append((gx0, gy0, gx1, gy1, " ".join(text.split())))
    return sorted(found)


OWN_NEAR_SP = 6.0       # a lower staff's copy of a mark starts this near to it


def own_marks(page: pymupdf.Page, dpi: int, words: "list | None", labels: np.ndarray,
              stats: np.ndarray, lab_owner: np.ndarray, staves: list[Staff], k: int,
              grp: list[Staff], sp: float, ocr: bool, marks: list) -> list[list[int]]:
    """own_marks -> per mark of the system, the positions of the lower staves above which the
    source prints it too: the part of such a staff gets no second copy."""
    out: list[list[int]] = [[] for _ in marks]
    for j, st in enumerate(grp[1:], 1):
        got = tempo_marks(page, dpi, words, labels, stats, lab_owner, staves, k, [st], sp, ocr, lower=True)
        for n, m in enumerate(marks):
            if any(abs(g[0] - m[0]) <= OWN_NEAR_SP * sp and tempo.same_mark(g[4], m[4]) for g in got):
                out[n].append(j)
    return out


def head_rows(page: pymupdf.Page, dpi: int, ink: np.ndarray, groups: list, stats: np.ndarray,
              labels: np.ndarray, first: Staff, sp: float, vector_text: bool,
              ocr: bool) -> list[tuple[int, int, int, int, str]]:
    """head_rows -> [(x0, y0, x1, y1, text)] of the rows of text above the first staff of a
    page: a page number or a running head is one of them (headmarks.page_header_drops)."""
    groups = [m for m in groups
              if max(stats[c][1] + stats[c][3] for c in m) <= first.top - 2.0 * sp]
    boxes = [(int(min(stats[c][0] for c in m)), int(min(stats[c][1] for c in m)),
              int(max(stats[c][0] + stats[c][2] for c in m)),
              int(max(stats[c][1] + stats[c][3] for c in m))) for m in groups]
    if not (vector_text or ocr):
        return []
    lines_ = [(_row_box(boxes, row), [c for i in row for c in groups[i]]) for row in text_rows(boxes, sp)]
    lines_ = [(b, m) for b, m in lines_ if 0.7 * sp <= b[3] - b[1] <= 4.0 * sp]
    if not vector_text:
        _read_ahead(labels, lines_)
    out = []
    for box, members in lines_:
        gx0, gy0, gx1, gy1 = box
        crop = label_mask(labels[gy0:gy1, gx0:gx1], members)
        text = " ".join(read_text(page, box, dpi, crop, vector_text, scale_up=True).split())
        if text:
            out.append((*box, text))
    return out


def bracket_numeral(crop: np.ndarray, sp: float) -> str:
    """bracket_numeral -> "[I]", "[II]" or "[III]" for the ink of a label that is a bracket, one
    to three upright strokes and a bracket, else "". The strokes are read from the columns: a run of
    columns with ink in 0.55 of the height or more is one stroke, 0.6 sp wide at most; the first
    and the last stroke stand at the edges of the box (the brackets), and between the strokes a
    column has ink in 0.3 of the height at most (the serifs of the brackets). OCR reads these labels as
    "[1]" or nothing (P-086: "[III]" was read "[1]")."""
    h, w = crop.shape
    if not (1.8 * sp <= h <= 3.2 * sp) or w > 4.5 * sp:
        return ""
    full = list(crop.sum(axis=0) >= 0.55 * h) + [False]
    strokes, r0 = [], None
    for i, v in enumerate(full):
        if v and r0 is None:
            r0 = i
        elif not v and r0 is not None:
            strokes.append((r0, i))
            r0 = None
    if not 3 <= len(strokes) <= 5 or any(b - a > 0.6 * sp for a, b in strokes):
        return ""
    if strokes[0][0] > 1 or strokes[-1][1] < w - 1:
        return ""
    col = crop.sum(axis=0)
    inside = np.ones(w, bool)
    for a, b in strokes:
        inside[max(0, a - 2):b + 2] = False         # the shoulders of a stroke
    if (col[inside] > 0.3 * h).any():
        return ""                       # ink across between the strokes: a letter, not a numeral
    return "[" + "I" * (len(strokes) - 2) + "]"


def chain_owners(pending: list[int], stats: np.ndarray, lab_owner: np.ndarray,
                 sp: float) -> list[int]:
    """chain_owners -> the components still without owner.

    A pending component takes the owner of the first owned component, in
    order of arrival, that is within 0.5 sp across and CHAIN_SP * sp above
    or below. A component that got an owner can be the neighbour of a later
    one, in the same pass or the next; passes repeat until nothing changes.
    The boxes sit in numpy arrays, so one pending component costs one
    vector test, not a Python loop over every owned component."""
    owned = [c for c in range(1, len(stats)) if 0 <= lab_owner[c] < OWN_HEADER_BASE]
    box = np.zeros((len(owned) + len(pending), 4), np.int64)
    own = np.zeros(len(box), np.int64)
    k = len(owned)
    for i, c in enumerate(owned):
        box[i] = stats[c][:4]
        own[i] = lab_owner[c]
    changed = True
    while changed and pending:
        changed = False
        nxt = []
        for c in pending:
            x, y, cw, ch, _ = stats[c]
            ox, oy = box[:k, 0], box[:k, 1]
            hit = ((ox - 0.5 * sp <= x + cw) & (x - 0.5 * sp <= ox + box[:k, 2])
                   & (np.maximum(oy - (y + ch), y - (oy + box[:k, 3])) <= CHAIN_SP * sp))
            j = int(hit.argmax()) if k else 0
            if k and hit[j]:
                lab_owner[c] = own[j]
                box[k] = stats[c][:4]
                own[k] = own[j]
                k += 1
                changed = True
            else:
                nxt.append(c)
        pending = nxt
    return pending


WORD_PIECES, WORD_PIECE_SP = 3, 0.5     # a word: this many pieces, each at least this high (sp)
TITLE_ABOVE_SP = 4.0     # a title ends this far above the staff; a direction or a metronome mark is nearer


def whole_titles(before: list[int], pending: list[int], stats: np.ndarray, lab_owner: np.ndarray,
                 sp: float, y1: float) -> list[int]:
    """whole_titles -> the components without owner, after chain_owners split no title.

    before: the components without owner before the chaining. A text line that ends TITLE_ABOVE_SP or
    more above y1 (the top of the first staff of the page), with one word chained to the staff and
    another word not, is one title: the word goes back (a voice letter of the staff stood right
    under it, so the title was printed without the word). A line that is chained as a whole, a label, stays."""
    free = set(pending)
    back: set[int] = set()
    for g in group_components([c for c in before if stats[c][1] + stats[c][3] <= y1 - TITLE_ABOVE_SP * sp],
                              stats, sp):
        took = [c for c in g if c not in free]
        words = [sum(stats[c][3] >= WORD_PIECE_SP * sp for c in part)
                 for part in (took, [c for c in g if c in free])]
        if min(words) >= WORD_PIECES:
            back.update(took)
    if not back:
        return pending
    for c in back:
        lab_owner[c] = OWN_NONE
    return [c for c in before if c in free or c in back]


def group_components(comps: list[int], stats: np.ndarray, sp: float
                     ) -> list[list[int]]:
    """group_components -> lists of components forming one text line.

    Two components join when their row ranges overlap by at least 30% of
    the shorter one and the horizontal gap is below GROUP_GAP_SP."""
    parent = {c: c for c in comps}

    def find(c: int) -> int:
        while parent[c] != c:
            parent[c] = parent[parent[c]]
            c = parent[c]
        return c

    order = sorted(comps, key=lambda c: stats[c][0])
    for i, a in enumerate(order):
        ax, ay, aw, ah, _ = stats[a]
        for b in order[i + 1:]:
            bx, by, bw, bh, _ = stats[b]
            if bx - (ax + aw) > GROUP_GAP_SP * sp:
                break
            ov = min(ay + ah, by + bh) - max(ay, by)
            if ov >= 0.3 * min(ah, bh):
                parent[find(b)] = find(a)
    out: dict[int, list[int]] = {}
    for c in comps:
        out.setdefault(find(c), []).append(c)
    return list(out.values())


def prepare(page: pymupdf.Page, dpi: int, blank: "tuple | list" = ()
            ) -> tuple[np.ndarray, float, float, int, int, list]:
    """prepare -> (ink, skew, dewarp px, thick, gap, tracks).

    Render, flatten, binarize, deskew, track staves, straighten, and
    binarize again. Tracks are returned in straightened coordinates.
    blank: row ranges (y0, y1) of the render that are made white first (the
    other staff size of a page, analyse_page_mixed)."""
    grey = flatten(render_page(page, dpi))
    for y0_, y1_ in blank:
        grey[max(0, int(y0_)):max(0, int(y1_)), :] = grey.max()
    ink = binarize(grey)
    skew = estimate_skew(ink)
    if abs(skew) >= 0.05:
        grey = rotate(grey, skew)
        ink = binarize(grey)
    thick, gap = run_lengths(ink)
    sp = thick + gap
    scale = dpi / 400.0
    if not (SP_MIN_PX * scale <= sp <= SP_MAX_PX * scale):
        return ink, skew, 0.0, thick, gap, []
    h, w = ink.shape
    tracks = staff_tracks(ink, thick, sp)
    grey2, dmax = dewarp(grey, tracks, w, h)
    if dmax > 0:
        ink = binarize(grey2)
        thick, gap = run_lengths(ink)
        tracks = staff_tracks(ink, thick, thick + gap)
    return ink, skew, dmax, thick, gap, tracks


HEADER_START_SP = 10.0  # a movement header starts at most this far after the staff start
START_GAP_LINES = 0.8   # the page start rule moves a system start left only over this much line ink


def lines_cover(ink: np.ndarray, grp: list[Staff], xa: int, xb: int, thick: int) -> float:
    """lines_cover -> the part of the columns xa..xb-1 where at least 4 of the 5 lines of a staff
    have ink within 0.4 sp (at least one line thickness) of their row, over the staves of grp (1.0
    when the span is empty; the band takes in a line that a scan curl bends off its row). A clef
    that hid the short line start leaves the lines under it; a bracket before a later start has
    ink only in its own columns (a bent scan, two staves in a bracket, p1.s1: the start found at
    the bracket was moved 1.7 sp left onto it, and the clef read there lost its left part)."""
    h, w = ink.shape
    xa, xb = max(0, xa), min(w, xb)
    if xb <= xa:
        return 1.0
    seen = total = 0
    for st in grp:
        n = np.zeros(xb - xa, np.int32)
        band = max(float(thick), 0.4 * (st.lines[-1] - st.lines[0]) / 4)
        for y in st.lines:
            r0, r1 = max(0, int(round(y - band))), min(h, int(round(y + band)) + 1)
            n += ink[r0:r1, xa:xb].any(axis=0)
        seen += int((n >= 4).sum())
        total += xb - xa
    return seen / total


def align_system_start(grp: list[Staff], sp: float, ink: np.ndarray | None = None,
                       thick: int = 0) -> None:
    """Give the staves of one system a common start x.

    Engraved systems start together: the leftmost start within 4 sp of the
    median is used for every staff within 4 sp of the median (clefs and
    broken scan lines only push a measured start to the right). A staff
    more than 4 sp away keeps its own start (indent). With an even number
    of staves the median can lie between two distant starts; then no staff
    is within 4 sp and all keep their own start.

    A staff that starts more than 4 sp right of the system's start is an
    indent, unless a barline or bracket at the system start runs solid
    through the gap between it and its neighbour (ink given): then its start
    was lost (a tilted staff that no track straightened, the clef and key
    broken the lines: score E p3.s1, the Violin staff at x 515 against
    146) and it takes the start of the system (0.8.60)."""
    med = float(np.median([st.x0 for st in grp]))
    near = [st.x0 for st in grp if abs(st.x0 - med) <= 4 * sp]
    if not near:
        return
    x_sys = min(near)
    for k, st in enumerate(grp):
        if abs(st.x0 - med) <= 4 * sp:
            st.x0 = x_sys
        elif ink is not None and st.x0 - x_sys > 4 * sp and len(grp) > 1:
            a, b = (grp[k], grp[k + 1]) if k + 1 < len(grp) else (grp[k - 1], grp[k])
            fr = gap_column_fraction(ink, a, b, thick)[max(0, int(x_sys - sp)):int(x_sys + sp) + 1]
            if fr.size and float(fr.max()) >= 0.9:
                st.x0 = x_sys


def align_page_starts(systems: list[list[Staff]], sp: float, ink: np.ndarray, thick: int) -> None:
    """Systems of a page start at one x: a system starting 1-4 sp right of
    the others (the clef hid the short line start, score B p3.s1: clefs
    misread, brace lost) takes their median start. An indented system (more
    than 4 sp) keeps its own. So does a system whose lines are not in the
    gap (lines_cover below START_GAP_LINES): a bracket stands there, and its
    lines start where they were found (0.59.1)."""
    if len(systems) < 3:
        return
    starts = [min(st.x0 for st in grp) for grp in systems]
    for k, grp in enumerate(systems):
        others = [x for i, x in enumerate(starts) if i != k]
        med = float(np.median(others))
        if 1.0 * sp < starts[k] - med <= 4 * sp and \
                sum(abs(x - med) <= sp for x in others) >= 2 and \
                lines_cover(ink, grp, int(med), starts[k], thick) >= START_GAP_LINES:
            for st in grp:
                if abs(st.x0 - starts[k]) <= 4 * sp:
                    st.x0 = int(med)


def word_starts(stats: np.ndarray, lab_owner: np.ndarray, staves: list[Staff],
                win: dict[int, tuple[float, float]], sp: float) -> dict[int, int]:
    """word_starts -> {component: staff} for the first letters, left of or across the window edge, of
    a word above a staff ("Allegro" starts left of the staff start): wholly above the staff, at
    most 3 sp high, and followed within 0.7 sp by ink of that staff, also above it, that reaches
    into the window (straight or through more letters). They were taken as bracket pieces or as
    part of the staff name. A bracket and a staff name stand beside their staff, not above."""
    out: dict[int, int] = {}
    lo, ys, hs = lab_owner[1:len(stats)], stats[1:, 1], stats[1:, 3]
    for o, st in enumerate(staves):
        a = win[st.system][0]
        ok = (((lo == o) | (lo == D_LABEL)) & (ys + hs <= float(st.top - 0.5 * sp))
              & (ys >= float(st.top - 6 * sp)) & (hs <= 3 * sp))      # numpy columns (1.2.6)
        comps = (np.flatnonzero(ok) + 1).tolist()
        reached: list[int] = []
        for c in sorted(comps, key=lambda c: -int(stats[c][0])):
            x, y, cw, ch, _ = (int(v) for v in stats[c])
            if x >= a:
                if int(lab_owner[c]) == o:
                    reached.append(c)
                continue
            if any(-cw <= int(stats[d][0]) - (x + cw) <= 0.7 * sp
                   and min(y + ch, int(stats[d][1] + stats[d][3])) > max(y, int(stats[d][1]))
                   for d in reached):
                reached.append(c)
                out[c] = o
    return out


def _page_title(res: PageResult, page: pymupdf.Page, dpi: int, rest: np.ndarray, labels: np.ndarray,
                stats: np.ndarray, groups: list, heights: list, staves: list, sp: float, vector_text: bool) -> bool:
    """_page_title: the title and the composer line above the first staff (res.title, res.composer).
    True when an item near an outer edge of the page stands on the row of the title."""
    w = rest.shape[1]

    def find_composer(title_box: tuple[int, int, int, int]):
        """Composer: a text line above the first staff, below the title,
        in the right half, its right edge at the right end of the staves
        (engraver layout); the lowest such line. -> (members, box) or None."""
        sx_right = max(st.x1 for st in staves)
        cand = []
        for members in groups:
            gx0c = int(min(stats[c][0] for c in members))
            gy0c = int(min(stats[c][1] for c in members))
            gx1c = int(max(stats[c][0] + stats[c][2] for c in members))
            gy1c = int(max(stats[c][1] + stats[c][3] for c in members))
            if gy1c >= staves[0].top or gy0c <= title_box[1] or gx0c < 0.5 * w \
               or abs(gx1c - sx_right) > 3 * sp or gx1c - gx0c < 3 * sp \
               or gy1c - gy0c < 0.8 * sp:
                continue
            cand.append((gy1c, members, (gx0c, gy0c, gx1c, gy1c)))
        if not cand:
            return None
        _, mem_c, box = max(cand, key=lambda t: t[0])
        return mem_c, box

    # Title: the tallest centred text line above the first staff.
    at_margin = False              # the title row has an item near an outer edge
    if staves and groups:
        med = float(np.median(heights)) if heights else 0.0
        best = None
        top_line = None              # fallback: topmost centred line
        for members, hh in zip(groups, heights):
            gx0 = int(min(stats[c][0] for c in members))
            gy0 = int(min(stats[c][1] for c in members))
            gx1 = int(max(stats[c][0] + stats[c][2] for c in members))
            gy1 = int(max(stats[c][1] + stats[c][3] for c in members))
            if gy1 >= staves[0].top or hh < 1.0 * sp or \
               gx1 - gx0 < 6 * sp or abs((gx0 + gx1) / 2 - w / 2) > 0.2 * w:
                continue
            if not looks_like_text([stats[c][2] for c in members], max(hh, gy1 - gy0)):
                continue
            if hh >= 0.9 * med and (top_line is None or gy0 < top_line[2][1]):
                top_line = (hh, members, (gx0, gy0, gx1, gy1))
            if hh < 1.4 * med:
                continue
            if best is None or hh > best[0]:
                best = (hh, members, (gx0, gy0, gx1, gy1))
        if best is None and top_line is not None and find_composer(top_line[2]):
            # a title in the same size as other text (Suite 1): the topmost
            # centred line, when a composer line stands below it (a running
            # head on a later page has none)
            best = top_line
        if best is not None:
            gx0, gy0, gx1, gy1 = best[2]
            # the whole title line: other groups on the same row (wide word
            # spacing in large type splits a line into several groups)
            mem = list(best[1])
            for members in groups:
                if members is best[1]:
                    continue
                y0m = int(min(stats[c][1] for c in members))
                y1m = int(max(stats[c][1] + stats[c][3] for c in members))
                if min(y1m, gy1) - max(y0m, gy0) >= 0.5 * (gy1 - gy0):
                    mem += members
                    at_margin = at_margin or margin_item(
                        (int(min(stats[c][0] for c in members)), y0m,
                         int(max(stats[c][0] + stats[c][2] for c in members)), y1m), w, sp)
                    gx0 = min(gx0, int(min(stats[c][0] for c in members)))
                    gx1 = max(gx1, int(max(stats[c][0] + stats[c][2] for c in members)))
            best = (best[0], mem, (gx0, gy0, gx1, gy1))
            crop = rest[gy0:gy1, gx0:gx1] & label_mask(labels[gy0:gy1, gx0:gx1], best[1])
            res.title = clean_title(read_text(page, best[2], dpi, crop, vector_text))
            found = find_composer((gx0, gy0, gx1, gy1))
            if found:
                mem_c, box = found
                bx0, by0, bx1, by1 = box
                crop_c = rest[by0:by1, bx0:bx1] & label_mask(labels[by0:by1, bx0:bx1], mem_c)
                txt = clean_title(read_text(page, box, dpi, crop_c, vector_text))
                if len(re.findall(r"[A-Za-z]", txt)) >= 3:
                    res.composer = txt
    return at_margin


def _window_owners(labels: np.ndarray, stats: np.ndarray, lab_owner: np.ndarray, staves: list, systems: list,
                   groups: list, split_labels: list, sp: float) -> tuple[dict, dict, list]:
    """_window_owners -> (win, letters, split_labels): the ink outside the window of its system goes to the bracket
    or to the page edge (lab_owner). win: system -> (left, right) limit; letters: the first letters of words
    (word_starts) with their owner; split_labels: the connectors that are in a window."""
    # 3b. system window: a staff owns no ink wholly left of its system start
    #     (- EDGE_LEFT_SP) or right of the system's widest staff end
    #     (+ EDGE_RIGHT_SP). Left, within BRACKET_ZONE_SP: bracket pieces;
    #     farther: page edge, spine or a neighbour page. A header owns no
    #     lone stroke (group narrower than 1 sp) outside the window. Staff x1
    #     of one staff can be short (broken line ends), so the right limit
    #     is the widest staff of the system.
    win: dict[int, tuple[float, float]] = {}
    for grp in systems:
        win[grp[0].system] = (min(st.x0 for st in grp) - EDGE_LEFT_SP * sp,
                              max(st.x1 for st in grp) + EDGE_RIGHT_SP * sp)

    def outside_win(g: int, x: int, cw: int) -> bool:
        a, b = win[g]
        return x + cw - 1 < a or x > b

    def out_code(g: int, x_right: float) -> int:
        """Discard class for ink left or right of the window."""
        a, _ = win[g]
        return D_BRACKET if a - BRACKET_ZONE_SP * sp <= x_right < a else D_EDGE

    letters = word_starts(stats, lab_owner, staves, win, sp)
    for c, o in letters.items():
        lab_owner[c] = o
    for c in range(1, len(stats)):
        o = int(lab_owner[c])
        if c in letters:
            continue
        if 0 <= o < len(staves) and outside_win(staves[o].system, stats[c][0], stats[c][2]):
            lab_owner[c] = out_code(staves[o].system, stats[c][0] + stats[c][2] - 1)
        elif 0 <= o < len(staves) and stats[c][0] > win[staves[o].system][1] - \
                (EDGE_RIGHT_SP - 0.25) * sp and stats[c][4] < 0.6 * sp * sp \
                and max(stats[c][2], stats[c][3]) < 1.0 * sp:
            # a small speck wholly right of the staff end (score C: dots in a
            # column past the right margin, scan debris); larger marks stay
            lab_owner[c] = D_EDGE
        elif 0 <= o < len(staves):
            # bracket hook: a piece that crosses the system start with only
            # a small part (under 1.5 sp^2) inside it (the top or bottom
            # serif of a bracket, reaching over the clef)
            a_, _ = win[staves[o].system]
            x, y, cw, ch, area = stats[c]
            if x < a_ <= x + cw - 1 and ch < 1.5 * sp:
                inside = int((labels[y:y + ch, int(a_):x + cw] == c).sum())
                if inside < 1.5 * sp * sp:
                    lab_owner[c] = D_BRACKET
    for members in groups:
        o = int(lab_owner[members[0]])
        if o < OWN_HEADER_BASE:
            continue
        gx0 = int(min(stats[c][0] for c in members))
        gx1 = int(max(stats[c][0] + stats[c][2] for c in members))
        if gx1 - gx0 < 1.0 * sp and outside_win(o - OWN_HEADER_BASE, gx0, gx1 - gx0):
            for c in members:
                lab_owner[c] = D_EDGE
    split_edge = {c for c in split_labels
                  if all(outside_win(g, stats[c][0], stats[c][2]) for g in win)}
    for c in split_edge:
        lab_owner[c] = D_EDGE
    split_labels = [c for c in split_labels if c not in split_edge]
    return win, letters, split_labels


def _paint_owners(owner: np.ndarray, rest: np.ndarray, labels: np.ndarray, stats: np.ndarray, lab_owner: np.ndarray,
                  staves: list, systems: list, win: dict, letters: dict, split_labels: list, sp: float,
                  thick: int) -> None:
    """_paint_owners: the owner of each component goes to its pixels (owner); a connector is cut at the staves, and a
    component that crosses the window of its system (win) is cut there."""
    w = owner.shape[1]
    # 4. paint owners
    mask_rest = rest & (labels > 0)
    owner[mask_rest] = lab_owner[labels[mask_rest]].astype(np.int32)
    for c in split_labels:
        x, y, cw, ch, _ = stats[c]
        sub = labels[y:y + ch, x:x + cw] == c
        blk = owner[y:y + ch, x:x + cw]
        blk[sub] = D_CONNECTOR
        for i, st in enumerate(staves):
            r0 = max(y, int(st.top - thick))
            r1 = min(y + ch, int(st.bottom + thick) + 1)
            if r1 > r0:
                s2 = sub[r0 - y:r1 - y]
                blk[r0 - y:r1 - y][s2] = i

    # 4b. system window, pixel level: a component that reaches from the
    #     music into the page edge (spine joined to a slur or a border) is
    #     cut at the window; the part outside is bracket or edge. The first
    #     letters of a word (word_starts) stay whole.
    #     The staves of one system share its window and stand side by side in the list: one pass a system.
    kept = label_mask(labels, list(letters))
    for system, run in itertools.groupby(range(len(staves)), key=lambda i: staves[i].system):
        idxs = list(run)
        a_, b_ = win[system]
        zb = max(0, int(a_ - BRACKET_ZONE_SP * sp))
        for c0, c1, code in ((0, zb, D_EDGE), (zb, max(0, int(a_)), D_BRACKET),
                             (min(w, int(b_) + 1), w, D_EDGE)):
            if c1 > c0:
                blk = owner[:, c0:c1]
                blk[(blk >= idxs[0]) & (blk <= idxs[-1]) & ~kept[:, c0:c1]] = code
    for grp in systems:
        if len(grp) > 1:
            for st in grp:
                bracket_ink(owner, kept, st, max(0, int(win[st.system][0])), sp)


def _staff_labels(page: pymupdf.Page, dpi: int, labels: np.ndarray, stats: np.ndarray, label_boxes: dict,
                  staves: list, sp: float, thick: int, vector_text: bool) -> None:
    """_staff_labels: read the names left of the staves (Staff.label). label_boxes: staff index -> its components."""
    # 5. labels left of staves (OCR or text layer), clef signatures.
    #    Only text-like components (lower than 2.6 sp, narrower than 8 sp,
    #    not a thin line piece, not a dot) are read, so incipit staves and
    #    bracket pieces stay out of the OCR. A bracket reaches below and above the
    #    letters: a piece up to 3.2 sp high and 4 sp wide is text too (P-086: "[I]"
    #    printed as one piece 2.9 sp high was never read).
    names: dict[int, list] = {}                    # staff index -> its first three lines of text, (box, components)
    for si, comps in label_boxes.items():
        textish = [c for c in comps if (stats[c][3] < 2.6 * sp or
                                        (stats[c][3] < 3.2 * sp and stats[c][2] < 4 * sp))
                   and stats[c][2] < 8 * sp
                   and not (stats[c][3] <= 2 * thick + 1 and stats[c][2] >= 1.5 * sp)
                   and stats[c][4] >= 0.03 * sp * sp]   # no line pieces, no dots
        lines_ = group_components(textish, stats, sp)
        lines_.sort(key=lambda m: min(stats[c][1] for c in m))
        names[si] = [(b, m) for m in lines_[:3] for b in [_box_of(m, stats)] if b[2] - b[0] >= 1.2 * sp]
    if not vector_text:
        _read_ahead(labels, [line for lines_ in names.values() for line in lines_])
    for si, lines_ in names.items():
        parts_txt = []
        for (gx0, gy0, gx1, gy1), m in lines_:
            crop = label_mask(labels[gy0:gy1, gx0:gx1], m)
            t_ = read_text(page, (gx0, gy0, gx1, gy1), dpi, crop, vector_text, scale_up=True)
            if not re.search(r"[A-Za-zÀ-ÿ]{2}", t_):
                t_ = bracket_numeral(crop, sp) or t_
            parts_txt.append(t_)
        txt = clean_label(" ".join(t for t in parts_txt if t))
        if txt:
            staves[si].label = txt


def _start_barline(owner: np.ndarray, grp: list, n_staves: int, sp: float) -> None:
    """_start_barline: the barline at the start of a system belongs to no staff in the gaps (D_CONNECTOR)."""
    # the system barline in the gaps at the system start: a narrow
    # vertical run (1.5 sp or longer) that a staff owns would hang
    # below its staff in the part (Cesare: through the lyrics)
    sx0 = min(st.x0 for st in grp)
    ca, cb = max(0, int(sx0 - 0.6 * sp)), int(sx0 + 0.6 * sp) + 1
    for a, b in zip(grp, grp[1:]):
        r0, r1 = int(a.bottom + 0.3 * sp), int(b.top - 0.3 * sp)
        if r1 - r0 < 2 * sp:
            continue
        blk = owner[r0:r1, ca:cb]
        own_px = (blk >= 0) & (blk < n_staves)
        for j in range(own_px.shape[1]):
            col = own_px[:, j]
            if not col.any():
                continue
            # runs of own ink in this column
            d = np.diff(np.concatenate(([0], col.astype(np.int8), [0])))
            for s0, s1 in zip(np.flatnonzero(d == 1), np.flatnonzero(d == -1)):
                if s1 - s0 >= 1.5 * sp:
                    blk[s0:s1, j] = D_CONNECTOR


def _bar_numbers(res: PageResult, g: int, grp: list, page: pymupdf.Page, dpi: int, owner: np.ndarray,
                 labels: np.ndarray, stats: np.ndarray, staves: list, num_words: "list | None", sp: float,
                 ocr: bool) -> None:
    """_bar_numbers: the printed bar numbers of system g (res.anchors, res.num_boxes); the ink of a number at the
    system start goes to D_BARNUM. num_words: the words of 1 to 3 digits of the text layer; None: no text layer."""
    n, vector_text = len(stats), num_words is not None
    res.anchors[g] = []
    seen_words: set = set()
    top = grp[0]
    zone_y0, zone_y1 = top.top - BARNUM_ZONE_SP * sp, top.top - 0.2 * sp
    cand = _barnum_candidates(n, stats, top, zone_y0, zone_y1, sp)
    cset = set(cand)
    numbers = []                            # (box, components, word of the text layer or None)
    for members in group_components(cand, stats, 0.4 * sp):
        box = _box_of(members, stats)
        if box[2] - box[0] > 4 * sp or len(members) > 3:
            continue
        wd = None
        if vector_text:                     # the whole printed number of the text layer
            wd = digit_word_at(num_words, box, dpi, page.rect.width)
        # part of a word ("Violin." reads as "io" -> "10"): other ink on
        # the same row within 0.8 sp (a text-layer number is not part of a word)
        if wd is None and _in_word(n, stats, members, cset, box, sp):
            continue
        numbers.append((box, members, wd))
    if ocr and not vector_text:
        _read_ahead(labels, [(box, members) for box, members, _ in numbers], digits=True)
    for (gx0, gy0, gx1, gy1), members, wd in numbers:
        txt = ""
        if vector_text:
            if wd is not None:
                if wd[1] in seen_words:     # its other digit: one number, one anchor
                    if wd[2]:
                        _mark_barnum(owner, labels, stats, members)
                    continue
                seen_words.add(wd[1])
                txt = wd[0]
                gx0, gy0, gx1, gy1 = (int(round(v * dpi / 72.0)) for v in wd[1])
            else:
                txt = text_in_rect(page, (gx0, gy0, gx1, gy1), dpi).strip()
        if not re.fullmatch(r"\d{1,3}", txt) and ocr:
            crop = label_mask(labels[gy0:gy1, gx0:gx1], members)
            txt = ocr_line(crop, digits=True)
        if not re.fullmatch(r"\d{1,3}", txt):
            continue
        xc = (gx0 + gx1) // 2
        bl = res.barlines[g]
        # line-start number: in the first bar and near the staff start
        # (printed above the clef or first note)
        at_start = (not bl or xc < bl[0]) and xc < top.x0 + 7 * sp
        # a 0 is a fingering (an open string), no bar number; mid-line
        # numbers are printed every 5 or 10 bars: anything else there is
        # a misread (breath mark, label debris) or a fingering
        if int(txt) == 0 or not at_start and int(txt) % 5 != 0:
            continue
        res.anchors[g].append((xc, int(txt), at_start))
        if not at_start:
            res.num_boxes.setdefault(g, []).append((gx0, gy0, gx1, gy1))
        if at_start:                       # number at the system start:
            _mark_barnum(owner, labels, stats, members)   # replaced by the part's own
    if vector_text:                         # numbers no component group read (0.61.4)
        # a text-layer number may stand higher, over high notes, up to 8 sp above the top line
        # and below the staff above it; one that starts left of the staff may stand beside
        # its first line (Op. 18/4-1 p5: from 1.5 sp above to 0.3 sp below it)
        above = max([st.bottom for st in staves if st.bottom < top.top], default=-1e9)
        ty0 = max(top.top - 8.0 * sp, above + 1.0 * sp)
        for w in num_words:
            box = tuple(round(v, 1) for v in w[:4])
            bx0, by0, bx1, by1 = (int(round(v * dpi / 72.0)) for v in w[:4])
            low = top.top + 1.0 * sp if bx0 < top.x0 else zone_y1 + 1   # beside line 1
            if box in seen_words or not (ty0 <= by0 and by1 <= low
                                         and top.x0 - 3.0 * sp <= bx0 <= top.x1
                                         and 0.7 * sp <= by1 - by0 <= 2.4 * sp):
                continue
            xc = (bx0 + bx1) // 2
            bl = res.barlines[g]
            at_start = (not bl or xc < bl[0]) and xc < top.x0 + 7 * sp
            if int(w[4]) == 0 or not at_start and int(w[4]) % 5 != 0:
                continue
            seen_words.add(box)
            res.anchors[g].append((xc, int(w[4]), at_start))
            if not at_start:
                res.num_boxes.setdefault(g, []).append((bx0, by0, bx1, by1))
            else:                           # its ink: the components inside the box
                _mark_barnum(owner, labels, stats, [
                    c for c in range(1, n) if stats[c][0] >= bx0 - 2 and stats[c][1] >= by0 - 2
                    and stats[c][0] + stats[c][2] <= bx1 + 2
                    and stats[c][1] + stats[c][3] <= by1 + 2])


def _repeat_signs(res: PageResult, ink: np.ndarray, stats: np.ndarray, lab_owner: np.ndarray, staves: list,
                  systems: list, sp: float) -> None:
    """_repeat_signs: the repeat signs of each system as (bar index, "start" or "end") (res.repeats); a repeat
    barline that the barline rules missed is added to res.barlines."""
    n = len(stats)
    # repeat signs: a pair of dots, one in staff space 2 and one in space 3,
    # one above the other, next to a barline, on at least half the staves
    dot_like = _dot_like(n, stats, sp)
    for k, grp in enumerate(systems):
        g = staves[0].system + k
        pairs: list[float] = []
        for st in grp:
            i = st.idx
            mids = [(st.lines[1] + st.lines[2]) / 2, (st.lines[2] + st.lines[3]) / 2]
            dots = _staff_dots(n, stats, lab_owner, dot_like, i, mids, sp)
            for xa in dots[0]:
                if any(abs(xa - xb) <= 0.3 * sp for xb in dots[1]):
                    pairs.append(xa)
        need = max(1, int(np.ceil(0.5 * len(grp))))
        bls = list(res.barlines.get(g, []))
        dotted = res.mensur.get(g, [])
        found: dict[tuple[int, str], int] = {}
        hits: list[tuple[float, str]] = []
        for xp in sorted(pairs):
            # the repeat barline: full-height columns 0.35-1.8 sp beside the
            # dots with a thick line (a run of 0.3 sp or more): ":||" or
            # "||:". A thin line alone is an ordinary barline (chord notes
            # in spaces 2 and 3 are not dots); dots on a dotted line are a
            # Mensurstrich.
            best = None
            for side, c0, c1 in (("start", xp - 1.8 * sp, xp - 0.35 * sp),
                                 ("end", xp + 0.35 * sp, xp + 1.8 * sp)):
                c0i = max(0, int(c0))
                for st in grp:
                    band = ink[int(st.top):int(st.bottom) + 1, c0i:int(c1) + 1]
                    if not band.size:
                        continue
                    full = band.mean(axis=0) >= 0.9
                    d = np.diff(np.concatenate(([0], full.astype(np.int8), [0])))
                    runs = list(zip(np.flatnonzero(d == 1), np.flatnonzero(d == -1)))
                    if not any(v - u >= max(2, 0.3 * sp) for u, v in runs):
                        continue
                    u, v = runs[-1] if side == "start" else runs[0]   # line next to the dots
                    xc = float(c0i + (v - 1 if side == "start" else u))
                    if best is None or abs(xc - xp) < abs(best[1] - xp):
                        best = (side, xc)
                    break
            if best is None:
                continue
            side, xc = best
            if any(abs(xc - d) <= 0.6 * sp for d in dotted):
                continue
            hits.append((xc, side))
        # one entry per repeat barline (pairs of all staves agree within 1 sp)
        clusters: list[list[tuple[float, str]]] = []
        for xc, side in sorted(hits):
            if clusters and xc - clusters[-1][-1][0] <= 1.0 * sp and side == clusters[-1][-1][1]:
                clusters[-1].append((xc, side))
            else:
                clusters.append([(xc, side)])
        sys_x0 = min(s_.x0 for s_ in grp)
        reps = []
        for cl in clusters:
            if len(cl) < need:
                continue
            xc = float(np.median([c[0] for c in cl]))
            side = cl[0][1]
            # ':||:' (end and start on one barline): the two dot groups
            # find the thin line on their own side, 1-2 sp apart: one barline
            if not any(abs(b - xc) <= 2.0 * sp for b in bls):
                # a repeat barline the barline rules missed (its dots make
                # the side busy; no line between the staves): it ends a bar.
                # Not a start repeat in the opening clef area (no bar there).
                if side == "end" or xc > sys_x0 + 8 * sp:
                    bls = sorted(bls + [int(round(xc))])
                    res.barlines[g] = bls
            reps.append((xc, side))
        for xc, side in reps:
            on = [j for j, b in enumerate(bls) if abs(b - xc) <= 2.0 * sp]
            idx = on[0] if on else sum(1 for b in bls if b < xc) - 1
            if idx < 0 and side == "end":
                continue                    # an end repeat closes a bar
            found[(idx, side)] = found.get((idx, side), 0) + need
        res.repeats[g] = sorted(kk for kk, cnt in found.items() if cnt >= need)


def _footer_discards(owner: np.ndarray, staves: list, sp: float) -> None:
    """_footer_discards: ink below the last staff that does not reach up to it is a page footer (owner D_FOOTER)."""
    h = owner.shape[0]
    last = len(staves) - 1
    yb = int(staves[last].bottom + PAGE_FOOTER_SP * sp)
    if yb < h:
        sub = owner[yb:] == last
        if sub.any():
            nl, lb, sts, _ = cv2.connectedComponentsWithStats(sub.astype(np.uint8), 8)
            touch = set(np.unique(lb[0][lb[0] > 0]).tolist())   # reaches up: keep
            for c in range(1, nl):
                if c not in touch:
                    owner[yb:][lb == c] = D_FOOTER


def _barline_ends(res: PageResult, ink: np.ndarray, staves: list, sp: float, thick: float) -> None:
    """_barline_ends: the barline ends of each system: before a warning sign, a last wide bar, a final barline after a narrow bar (res.barlines, res.courtesy, res.maybe, res.weak)."""
    # the barline before a warning sign at the system end: it ends the last
    # bar; what follows is no bar (an "end" found at or after it is dropped)
    for g in sorted({st.system for st in staves}):
        grp = [st for st in staves if st.system == g]
        cx = courtesy_barline(ink, grp, sp, res.maybe.get(g, []), res.barlines.get(g, []))
        if cx is not None:
            res.barlines[g] = [b for b in res.barlines.get(g, []) if b < cx - 1.5 * sp] + [cx]
            res.courtesy.add(g)

    # a system end without its barline (page curl, score B p6.s1): a
    # last segment as wide as a bar is a bar, not a bar cut by the line
    # break (that bar lost its number before)
    for g in sorted({st.system for st in staves}):
        grp = [st for st in staves if st.system == g]
        bls = res.barlines.get(g) or []
        xend = min(st.x1 for st in grp)
        xs = min(st.x0 for st in grp) + 4 * sp          # after clef and key
        if not bls or bls[-1] >= xend - 3 * sp:
            continue
        widths = np.diff([xs] + list(bls))
        if len(widths) and xend - bls[-1] >= 0.75 * float(np.median(widths)):
            res.barlines[g] = list(bls) + [int(xend)]

    # a final barline after a narrow last bar (the rule above needs a wide
    # one); then drop the possible barlines that a rule did count
    for g in sorted({st.system for st in staves}):
        grp = [st for st in staves if st.system == g]
        bls = list(res.barlines.get(g) or [])
        fx = final_barline(ink, grp, sp)
        if fx is not None and bls and fx - bls[-1] >= 4 * sp:
            res.barlines[g] = bls = bls + [fx]
        left = [x for x in res.maybe.get(g, []) if all(abs(x - b) > 1.5 * sp for b in bls)]
        # a barline with a time or mensuration sign close beside it is counted
        signed = [x for x in left if sign_barline(ink, grp, sp, thick, x)]
        if signed:
            res.barlines[g] = sorted(bls + signed)
            res.weak[g] = sorted(res.weak.get(g, []) + signed)   # no stroke through the gaps
        res.maybe[g] = [x for x in left if x not in signed]


def _movement_starts(res: PageResult, page, dpi: int, ink: np.ndarray, owner: np.ndarray, labels: np.ndarray, stats: np.ndarray, lab_owner: np.ndarray, groups: list, staves: list, sp: float, vector_text: bool, ocr: bool) -> None:
    """_movement_starts: a movement starts at a page title or a large header text at a system start (res.restart); a voice cue is no movement."""
    # movement start: page title, or a large header text at a system start
    for members in groups:
        own = int(lab_owner[members[0]])
        if own < OWN_HEADER_BASE:
            continue
        gx0 = int(min(stats[c][0] for c in members))
        gx1 = int(max(stats[c][0] + stats[c][2] for c in members))
        gy0 = int(min(stats[c][1] for c in members))
        gy1 = int(max(stats[c][1] + stats[c][3] for c in members))
        gsys = own - OWN_HEADER_BASE
        first = next(st for st in staves if st.system == gsys)
        # the header stands over the first bar, after clef, key and time: up to 10 sp after
        # the staff start (0.59.2: 6.4-7.8 sp in a score with a long key and time signature
        # was missed; 6 sp before)
        if gy1 - gy0 >= 1.3 * sp and gx1 - gx0 >= 4 * sp and gx0 <= first.x0 + HEADER_START_SP * sp:
            # not a movement: a bar number with a voice cue, "35 (Alto I)"
            # (score B p6: the numbering restarted at 1)
            txt = read_text(page, (gx0, gy0, gx1, gy1), dpi,
                            ink[gy0:gy1, gx0:gx1], vector_text) if ocr else ""
            if not is_cue_text(txt):
                res.restart.add(gsys)
                continue
            # a voice cue is not copied into the parts (operator request 2026-10-25:
            # "35 (Alto I)" stood above the Continuo, with the source bar
            # number beside the part's own)
            sub = owner[gy0:gy1, gx0:gx1]
            sub[label_mask(labels[gy0:gy1, gx0:gx1], members)] = D_LABEL
            if not first.label:
                # the cue names the part of the top staff: a label for the
                # choices (score B p6.s3 "(Alto I)" was suggested as
                # Bass Trombone)
                t2 = read_text(page, (gx0, gy0, gx1, gy1), dpi,
                               ink[gy0:gy1, gx0:gx1], vector_text, scale_up=True)
                mb = re.search(r"[\(\[{]\s*([A-Za-zÀ-ÿ]{3}[^\)\]}]*)", t2)
                if mb:
                    first.label = clean_label(mb.group(1))


def _system_marks(res: PageResult, page, dpi: int, ink: np.ndarray, conn: np.ndarray, labels: np.ndarray, stats: np.ndarray, lab_owner: np.ndarray, groups: list, staves: list, systems: list, sp: float, vector_text: bool, ocr: bool) -> None:
    """_system_marks: tempo marks above each system, final barlines and the rows above the first staff (res.tempo, res.tempo_own, res.ends, res.head_rows)."""
    # tempo marks above each system, final barlines, the rows above the first staff
    words_px = None
    if vector_text:
        words_px = [(*(v * dpi / 72.0 for v in w_[:4]), w_[4]) for w_ in layer_words(page)]
    both = None                                 # ink | conn, made once (1.2.6; before: once per system)
    for k, grp in enumerate(systems):
        g = staves[0].system + k
        got = tempo_marks(page, dpi, words_px, labels, stats, lab_owner, staves, g, grp, sp, ocr)
        if got:
            res.tempo[g] = got
            res.tempo_own[g] = own_marks(page, dpi, words_px, labels, stats, lab_owner,
                                         staves, g, grp, sp, ocr, got)
        if both is None:
            both = ink | conn
        ends = end_barlines(both, grp, sp, res.barlines.get(g, []), res.repeats.get(g, []))
        if ends:
            res.ends[g] = ends
    res.head_rows = head_rows(page, dpi, ink, groups, stats, labels, staves[0], sp,
                              vector_text, ocr)


def _staff_steps(res: PageResult, owner: np.ndarray, line_px: np.ndarray, staves: list, systems: list, sp: float, thick: float) -> None:
    """_staff_steps: the first bar of each system, then clef, notes, ledger health and the end-of-staff heads of each staff (set on the staves)."""
    for k, grp in enumerate(systems):
        drop_empty_first_bar(res, staves[0].system + k, grp, owner, line_px, sp, thick)
    for i, st in enumerate(staves):
        st.clef = clef_signature(owner, line_px, st, i, sp, thick)
        # printed bar numbers and the barlines (with repeat dots and line
        # stubs: score C p10 a double barline gave E5 and a low note)
        bl_boxes = [(int(x - 1.2 * sp), int(st.top - 6 * sp), int(x + 1.2 * sp),
                     int(st.bottom + 6 * sp)) for x in res.barlines.get(st.system, [])]
        bl_boxes.append((int(st.x1 - 1.5 * sp), int(st.top - 6 * sp), int(st.x1 + sp),
                         int(st.bottom + 6 * sp)))
        heads_: list = []
        r_ = note_steps(owner, line_px, st, i, sp, thick,
                        blank=res.num_boxes.get(st.system, []) + bl_boxes,
                        barxs=res.barlines.get(st.system, []), heads_out=heads_)
        inner_ = [b for b in res.barlines.get(st.system, []) if b < st.x1 - 2 * sp]
        st.ending = any(h[0] > max(inner_, default=st.x0) for h in heads_)
        # the heads without the ledger-line rule, on every staff: the ledger health of the
        # piece (clef.ledger_health, AMB-PICK) and the stemless notes of an empty staff
        loose_: list = []
        r2_ = note_steps(owner, line_px, st, i, sp, thick,
                         blank=res.num_boxes.get(st.system, []) + bl_boxes,
                         barxs=res.barlines.get(st.system, []), ledgers=False, heads_out=loose_)
        st.ledger = ledger_counts(heads_, loose_)
        st.ext = staff_ext(heads_, res.barlines.get(st.system, []))
        if r_:
            bls_ = res.barlines.get(st.system, [])
            bix = lambda xx: sum(1 for b in bls_ if b < xx)      # bar index in the system
            st.steps = (r_[0], r_[1], r_[3], r_[4], bix(r_[3]), bix(r_[4]))
        else:
            st.steps = None
            # no head read: stemless notes far outside the staff with no
            # ledger line printed (score D p32 Bassus) are not rests
            # (build.staff_is_empty checks this count)
            st.loose_heads = r2_[2] if r2_ else 0


def _is_left_bracket(labels: np.ndarray, staves: list, sp: float, c: int, x: int, y: int, cw: int, ch: int,
                     left: int, hit: list[int]) -> bool:
    """True for a bracket/brace: starts within 1 sp of the staff start,
    at most BRACKET_MAX_SP wide, and (almost) no ink inside the staff
    interior right of left + 1.5 sp. The last test keeps a clef that
    touches the bracket from being discarded with it."""
    if x > left + 1.0 * sp or cw > BRACKET_MAX_SP * sp:
        return False
    sub = labels[y:y + ch, x:x + cw] == c
    xin = max(0, int(left + 1.5 * sp) - x)
    inner = 0
    for i in hit:
        r0 = max(0, int(staves[i].top) - y)
        r1 = max(0, int(staves[i].bottom) - y + 1)
        inner += int(sub[r0:r1, xin:].sum())
    return inner < 0.5 * sp * sp


def _f64(values) -> np.ndarray:
    """_f64 -> the values (one per staff, each computed in Python as the scalar code computes it) as float64. Exact for a
    Python float, a float32 or float64 value and an integer below 2**53, so a comparison with an int32 column of stats
    gives what the comparison of the scalars gives (numpy compares an int32 with a float in float64)."""
    return np.array([float(v) for v in values], np.float64)


def _band_pass(n: int, stats: np.ndarray, labels: np.ndarray, lab_owner: np.ndarray, staves: list,
               bands: list, sp: float, review: list) -> tuple[list[int], list[int], dict[int, list[int]]]:
    """_band_pass -> (split_labels, gap_comps, label_boxes): the first owner of each component 1..n-1 (step 2 of
    analyse_page). A component left of its nearest staff (by centre row) and level with it is an instrument label
    (lab_owner D_LABEL, label_boxes[staff] in component order). One that meets one staff band goes to that staff; one
    that meets none is a gap component. One that meets several is a barline through staves (split_labels, when thin), a
    bracket or brace at the left (D_BRACKET; staves[i].brace numbered in component order), or a cross-staff item (the
    band that holds most of its pixels; one line in review). The tests of every component run as numpy columns of
    stats (the same values and comparisons as the loop over components of 1.2.5: tests/test_exact_speed.py); only the
    components that meet several bands run the branches in Python, in component order."""
    split_labels: list[int] = []
    gap_comps: list[int] = []
    label_boxes: dict[int, list[int]] = {}      # staff index -> components
    if n <= 1:
        return split_labels, gap_comps, label_boxes
    st_ = stats[1:n]
    x, y, cw, ch = st_[:, 0], st_[:, 1], st_[:, 2], st_[:, 3]
    y1 = y + ch - 1
    mid = (y + y1) / 2
    centres = np.array([(st.top + st.bottom) / 2 for st in staves])
    si = np.argmin(np.abs(centres[None, :] - mid[:, None]), axis=1)   # first of equal distances, as np.argmin per row
    left_of = _f64(st.x0 - 0.3 * sp for st in staves)[si]
    lab_top = _f64(st.top - 2.5 * sp for st in staves)[si]
    lab_bot = _f64(st.bottom + 1.5 * sp for st in staves)[si]
    is_label = (x + cw < left_of) & (lab_top <= mid) & (mid <= lab_bot)
    b0, b1 = _f64(b[0] for b in bands), _f64(b[1] for b in bands)
    meets = (y[:, None] <= b1[None, :]) & (y1[:, None] >= b0[None, :])
    cnt = meets.sum(axis=1)
    for k in np.flatnonzero(is_label).tolist():
        lab_owner[k + 1] = D_LABEL               # instrument label, left
        label_boxes.setdefault(int(si[k]), []).append(k + 1)
    one = ~is_label & (cnt == 1)
    lab_owner[1:n][one] = meets[one].argmax(axis=1)
    gap_comps = (np.flatnonzero(~is_label & (cnt == 0)) + 1).tolist()
    brace_id = 0
    for k in np.flatnonzero(~is_label & (cnt > 1)).tolist():
        c = k + 1
        x_, y_, cw_, ch_, _ = stats[c]
        y1_ = y_ + ch_ - 1
        hit = np.flatnonzero(meets[k]).tolist()
        left = min(staves[i].x0 for i in hit)
        if cw_ <= THIN_VERTICAL_SP * sp:
            split_labels.append(c)          # barline through staves
        elif _is_left_bracket(labels, staves, sp, c, x_, y_, cw_, ch_, left, hit):
            lab_owner[c] = D_BRACKET         # bracket / brace at left
            for i in hit:
                if staves[i].brace < 0:
                    staves[i].brace = brace_id
            brace_id += 1
        else:
            # cross-staff item: staff band holding most of its pixels
            sub = labels[y_:y1_ + 1, x_:x_ + cw_] == c
            cnts = [int(sub[max(0, int(bands[i][0]) - y_):
                            max(0, int(bands[i][1]) - y_ + 1)].sum())
                    for i in hit]
            lab_owner[c] = hit[int(np.argmax(cnts))]
            review.append((int(x_), int(y_), int(cw_), int(ch_), "cross-staff"))
    return split_labels, gap_comps, label_boxes


def _labels_above(n: int, stats: np.ndarray, lab_owner: np.ndarray, staves: list,
                  sp: float) -> tuple[list[int], dict[int, int]]:
    """_labels_above -> (cand, cand_staff): the components that may be a label just above a staff start ("(Tenore II)"),
    in component order, and the first staff (top first) each one stands above. A candidate has no owner or a staff as
    owner, is lower than 2.6 sp, ends between LABEL_ABOVE_SP sp above the staff top and 0.3 sp below it, starts more
    than 0.2 sp above the top, and starts from 0.5 sp left of the staff start to 16 sp right of it. The tests run as
    numpy columns, one staff at a time (the same comparisons as the loop of 1.2.5: tests/test_exact_speed.py)."""
    cand: list[int] = []
    cand_staff: dict[int, int] = {}
    if n <= 1:
        return cand, cand_staff
    st_ = stats[1:n]
    x, y, ch = st_[:, 0], st_[:, 1], st_[:, 3]
    lo = lab_owner[1:n]
    todo = ((lo == OWN_NONE) | ((lo >= 0) & (lo < len(staves)))) & ~(ch >= 2.6 * sp)
    yb = y + ch - 1
    first = np.full(n - 1, -1, np.int64)
    for k, stv in enumerate(staves):
        a, b, t = float(stv.top - LABEL_ABOVE_SP * sp), float(stv.top + 0.3 * sp), float(stv.top - 0.2 * sp)
        l, r = float(stv.x0 - 0.5 * sp), float(stv.x0 + 16 * sp)
        ok = todo & (first < 0) & (a <= yb) & (yb <= b) & (y < t) & (l <= x) & (x <= r)
        first[ok] = k
    for j in np.flatnonzero(first >= 0).tolist():
        cand.append(j + 1)
        cand_staff[j + 1] = int(first[j])
    return cand, cand_staff


def _barnum_candidates(n: int, stats: np.ndarray, top, zone_y0: float, zone_y1: float, sp: float) -> list[int]:
    """_barnum_candidates -> the components, in order, that may be a digit of the bar number at a system start: in the
    zone above the top staff (zone_y0 to zone_y1), 0.7 to 2.4 sp high, at most 1.6 sp wide, from 1 sp left of the staff
    start to its end. Numpy columns, the comparisons of the list of 1.2.5 (tests/test_exact_speed.py)."""
    if n <= 1:
        return []
    st_ = stats[1:n]
    x, y, cw, ch = st_[:, 0], st_[:, 1], st_[:, 2], st_[:, 3]
    ok = ((y >= float(zone_y0)) & (y + ch <= float(zone_y1 + 1))
          & (float(0.7 * sp) <= ch) & (ch <= float(2.4 * sp)) & (cw <= float(1.6 * sp))   # score C: 2.05 sp
          & (float(top.x0 - 1.0 * sp) <= x) & (x <= float(top.x1)))
    return (np.flatnonzero(ok) + 1).tolist()


def _in_word(n: int, stats: np.ndarray, members: list[int], cset: set, box: tuple[int, int, int, int],
             sp: float) -> bool:
    """_in_word -> True when the group of components `members` (box gx0, gy0, gx1, gy1) is part of a word ("Violin." reads
    as "io" -> "10"): other ink on the same row within 0.8 sp. Ink that starts lower, as a cue after a raised number
    ("35(Alto I)"), does not count; a speck (under 0.06 sp^2) counts only when it is a candidate (cset). Numpy columns:
    any component that passes the tests of the loop of 1.2.5 (tests/test_exact_speed.py)."""
    if n <= 1:
        return False
    gx0, gy0, gx1, gy1 = box
    st_ = stats[1:n]
    x, y, cw, ch, area = st_[:, 0], st_[:, 1], st_[:, 2], st_[:, 3], st_[:, 4]
    mine = np.zeros(n, bool)
    mine[list(members)] = True
    cand = np.zeros(n, bool)
    cand[list(cset)] = True
    skip = mine[1:] | (~cand[1:] & (area < 0.06 * sp * sp))
    hh = gy1 - gy0
    ov = np.minimum(y + ch, gy1) - np.maximum(y, gy0)
    lower = (y > gy0 + 0.2 * hh) & (y + ch > gy1 + 0.35 * hh)
    near = ((ov >= 0.5 * (gy1 - gy0)) & (gx0 - 0.8 * sp <= x + cw) & (x <= gx1 + 0.8 * sp)
            & (ch < 2.6 * sp))
    return bool((~skip & ~lower & near).any())


def _staff_dots(n: int, stats: np.ndarray, lab_owner: np.ndarray, dot_like: np.ndarray, i: int, mids: list,
                sp: float) -> list[list[float]]:
    """_staff_dots -> [x centres of the dots in staff space 2, in space 3] of staff i: its components of dot size
    (dot_like) whose centre row is within 0.3 sp of the middle of the space (mids), in component order."""
    dots: list[list[float]] = [[], []]
    for c in (np.flatnonzero(dot_like & (lab_owner[1:n] == i)) + 1).tolist():
        x, y, cw, ch, area = stats[c]
        yc = y + ch / 2
        for q in (0, 1):
            if abs(yc - mids[q]) <= 0.3 * sp:
                dots[q].append(x + cw / 2)
    return dots


def _dot_like(n: int, stats: np.ndarray, sp: float) -> np.ndarray:
    """_dot_like -> bool per component 1..n-1: the size of a repeat dot (0.2 to 0.7 sp wide and high, width and height
    within 0.2 sp, at least half the box filled). Numpy columns, the comparisons of 1.2.5 (tests/test_exact_speed.py)."""
    st_ = stats[1:n]
    cw, ch, area = st_[:, 2], st_[:, 3], st_[:, 4]
    return ((0.2 * sp <= cw) & (cw <= 0.7 * sp) & (0.2 * sp <= ch) & (ch <= 0.7 * sp)
            & (np.abs(cw - ch) <= 0.2 * sp) & (area >= 0.5 * cw * ch))


def analyse_page(page: pymupdf.Page, pno: int, dpi: int, sys_base: int,
                 ocr: bool = True, joins: tuple[int, ...] = (),
                 blank: "tuple | list" = ()) -> PageResult:
    """analyse_page -> PageResult with a complete owner image.

    Every ink pixel gets exactly one owner: a staff index, the header of a
    system (OWN_HEADER_BASE + global system index), or a discard class.
    The safety gate results are in PageResult.gate. joins: staff numbers on
    this page after which the operator says no system ends (join_groups); a negative number is a
    staff after which a system ends (cut_groups, `system_cuts`)."""
    vision.ocr_forget()
    ink, skew, dmax, thick, gap, tracks = prepare(page, dpi, blank)
    sp = float(thick + gap)
    h, w = ink.shape
    owner = np.full((h, w), OWN_NONE, np.int32)
    res = PageResult(pno, (h, w), sp, thick, skew, dmax, [], [], owner,
                     ink_px=int(ink.sum()))
    vector_text = abs(skew) < 0.05 and dmax == 0 and bool(page.get_text("words"))

    staves, hmask = (detect_staves(ink, thick, gap, pno) if tracks else ([], None))
    if not staves:
        owner[ink] = D_NOMUSIC
        res.music = False
        if tracks:
            res.gate.append(f"{len(tracks)} staff track(s) but no staff accepted")
        _finish_discard(res)
        return res

    # Safety: every staff track must be an accepted staff.
    # Within 1.6 sp: beams under a dense continuo staff pull a track's
    # centre by about one line (score A p41: 15 px at sp 14, a false FAIL);
    # a missed staff is always 4 sp or more from any accepted one. Dense beams under an engraved
    # staff pull its centre down to the bottom line (Op. 18/4-1 p10: 56 px at sp 27): a centre on
    # the lines of an accepted staff (1.1 sp out) is that staff: a missed staff stands 2 sp or more
    # out of it (0.61.4).
    for t in tracks:
        yc = float(np.mean([c[1][2] for c in t]))
        if not track_explained(yc, staves, sp):
            res.gate.append(f"staff track at y={int(yc)} not accepted as a staff")
            res.gate_boxes.append((0, int(yc - 3 * sp), w, int(6 * sp)))

    _gate_unseen_staves(res, ink, staves, sp, thick)
    jn_, cut_ = split_marks(joins)
    systems = cut_groups(join_groups(group_systems(ink, staves, sp, thick), jn_), cut_)
    for k, grp in enumerate(systems):
        for st in grp:
            st.system = sys_base + k
        align_system_start(grp, sp, ink, thick)
    align_page_starts(systems, sp, ink, thick)
    res.staves, res.systems = staves, systems

    # 0. whole-component pre-pass on the full ink (before staff lines cut
    #    tall items into pieces): despeckle (noise) and page-edge artefacts
    #    (tall line outside the staff x-range = spine or scan border; item
    #    touching the page border outside every staff band = corner/curl).
    n0, lab0, st0, _ = components(ink.astype(np.uint8), 8)
    sx0 = min(s.x0 for s in staves)
    sx1 = max(s.x1 for s in staves)
    em = max(3, int(0.004 * max(h, w)))
    # the words of the text layer (px): a letter of a label printed to the page edge is text,
    # not an edge artefact (LBL-1, "ass Trombone")
    words = [[v * dpi / 72.0 for v in w_[:4]] for w_ in layer_words(page)] if vector_text else []
    noise_ids, edge_ids = [], []
    for c in range(1, n0):
        x, y, cw, ch, area = st0[c]
        if area < max(4.0, NOISE_AREA_SP2 * sp * sp):
            noise_ids.append(c)
            continue
        outside = x + cw < sx0 - 1.0 * sp or x > sx1 + 1.0 * sp
        right = x > sx1 + 1.0 * sp      # labels are left; spine pieces right
        if (outside and ch > 0.25 * h) or (right and cw < 0.6 * sp and ch > 0.4 * sp):
            edge_ids.append(c)          # spine / border, or a piece of it
            continue
        touches = x <= em or y <= em or x + cw >= w - em or y + ch >= h - em
        in_band = any(y <= s.bottom + sp and y + ch >= s.top - sp and
                      x <= s.x1 and x + cw >= s.x0 for s in staves)
        label_letter = (x + cw < sx0 - 0.3 * sp and ch < 3 * sp and cw < 8 * sp
                        and any(s.top - 2.5 * sp <= y + ch / 2 <= s.bottom + 1.5 * sp for s in staves)
                        and any(a <= x + cw / 2 <= b and t <= y + ch / 2 <= u for a, t, b, u in words))
        if touches and not in_band and not label_letter:
            edge_ids.append(c)
    for ids, code in ((noise_ids, D_NOISE), (edge_ids, D_EDGE)):
        if ids:
            msk = label_mask(lab0, ids)
            owner[msk] = code
            ink = ink & ~msk
    del lab0

    # 1. staff line pixels -> their staff (long horizontal runs in line
    #    rows, only inside the staff's own extent: label text and incipit
    #    staves on the same rows are not staff lines)
    line_px = np.zeros_like(ink)
    for s_i, st in enumerate(staves):
        c0, c1 = max(0, int(st.x0 - 0.3 * sp)), min(w, int(st.x1 + 0.3 * sp) + 1)
        for ly in st.lines:
            r0 = max(0, int(ly - thick))
            r1 = min(h, int(ly + thick) + 1)
            sl = hmask[r0:r1, c0:c1] & ink[r0:r1, c0:c1]
            line_px[r0:r1, c0:c1] |= sl
            owner[r0:r1, c0:c1][sl] = s_i
    rest = ink & ~line_px

    # 1b. connectors: columns solid (or dotted, >= 15% next to a solid
    #     one) across a whole gap between two staves. Removed like staff
    #     lines, so a clef touching a barline is not joined to other staves.
    conn = np.zeros_like(ink)
    for a, b in zip(staves, staves[1:]):
        g0, g1 = int(a.bottom + thick) + 1, int(b.top - thick) - 1
        if g1 <= g0:
            continue
        seg = rest[g0:g1 + 1]
        full = (~seg).sum(axis=0) <= 2
        if not full.any():
            continue
        reach = max(2, thick)
        near = np.convolve(full.astype(np.uint8), np.ones(2 * reach + 1),
                           mode="same") > 0
        full |= near & (seg.mean(axis=0) >= 0.15)
        conn[g0:g1 + 1, full] = seg[:, full]
    rest &= ~conn
    owner[conn] = D_CONNECTOR

    # 2. connected components of remaining ink
    n, labels, stats, _ = components(rest.astype(np.uint8), 8)
    lab_owner = np.full(n, OWN_NONE, np.int64)
    bands = [(st.top - BAND_MARGIN * sp, st.bottom + BAND_MARGIN * sp)
             for st in staves]
    split_labels, gap_comps, label_boxes = _band_pass(n, stats, labels, lab_owner, staves, bands, sp, res.review)

    # 3. gap components: close -> staff, then chain, then text rules
    def dists_box(y: int, y1: int) -> tuple[int | None, float, int | None, float]:
        """Nearest staff above and below a row range, distances in sp."""
        above = [i for i, st in enumerate(staves) if st.bottom < y]
        below = [i for i, st in enumerate(staves) if st.top > y1]
        ia = above[-1] if above else None
        ib = below[0] if below else None
        da = (y - staves[ia].bottom) / sp if ia is not None else np.inf
        db = (staves[ib].top - y1) / sp if ib is not None else np.inf
        return ia, da, ib, db

    # Labels just above a staff start, e.g. "(Tenore II)" (Bärenreiter
    # prints them on reduced systems). Checked before the near-ink rule,
    # because they sit within 1 sp of the staff. Accepted only when the
    # text reads as a bracketed word.
    if ocr:
        cand, cand_staff = _labels_above(n, stats, lab_owner, staves, sp)
        taken = set()
        label_cuts: list[tuple[int, int, int, int]] = []
        lines_ = [(_box_of(m, stats), m) for m in group_components(cand, stats, sp)]
        lines_ = [(b, m) for b, m in lines_ if b[0] <= staves[cand_staff[m[0]]].x0 + 6 * sp and b[2] - b[0] >= 2 * sp]
        if not vector_text:
            _read_ahead(labels, lines_)
        for (gx0, gy0, gx1, gy1), members in lines_:
            ib = cand_staff[members[0]]
            crop = label_mask(labels[gy0:gy1, gx0:gx1], members)
            txt = read_text(page, (gx0, gy0, gx1, gy1), dpi, crop, vector_text,
                            scale_up=True)
            mb = re.search(r"[\(\[{]\s*([A-Za-zÀ-ÿ]{3}[^\)\]}]*)", txt)
            if mb:
                for c in members:
                    lab_owner[c] = D_LABEL
                    taken.add(c)
                staves[ib].label = staves[ib].label or clean_label(mb.group(1))
                label_cuts.append((gx0, gy0, gx1, ib))
        gap_comps = [c for c in gap_comps if c not in taken]
        # Ink joined to an accepted label: a lyric of the staff above that touches
        # its closing bracket (a lyric "Man-" and "(Alto)", P-237). The joined
        # component reached the staff band and went to the staff below. It is cut
        # at the top of the label: the part from there down, right to 1.5 sp after
        # the label, is label; the part above is decided as text in the gap.
        for gx0, gy0, gx1, ib in label_cuts:
            cut_y = int(gy0 - 0.2 * sp)
            bx1 = int(gx1 + 1.5 * sp)
            for c in range(1, n):
                if c in taken or not (lab_owner[c] == OWN_NONE or
                                      0 <= lab_owner[c] < len(staves)):
                    continue
                x, y, cw, ch, _ = stats[c]
                if not (y < cut_y < y + ch and x < bx1 and x + cw > gx0):
                    continue
                if y + ch - 1 > staves[ib].top + 0.3 * sp:
                    continue                     # reaches into the staff: music
                sub = labels[y:y + ch, x:x + cw] == c
                low = sub.copy()
                low[:cut_y - y] = False
                low[:, max(0, bx1 - x):] = False
                up = sub & ~low
                if not low.any() or not up.any() or up[cut_y - y:].any():
                    continue                     # not a word above a label
                labels[y:y + ch, x:x + cw][low] = n
                rows_ = np.nonzero(up.any(axis=1))[0]
                cols_ = np.nonzero(up.any(axis=0))[0]
                lrows = np.nonzero(low.any(axis=1))[0]
                lcols = np.nonzero(low.any(axis=0))[0]
                stats = np.vstack([stats, [x + lcols[0], y + lrows[0], lcols[-1] - lcols[0] + 1,
                                           lrows[-1] - lrows[0] + 1, int(low.sum())]])
                stats[c] = [x + cols_[0], y + rows_[0], cols_[-1] - cols_[0] + 1,
                            rows_[-1] - rows_[0] + 1, int(up.sum())]
                lab_owner = np.append(lab_owner, D_LABEL)
                lab_owner[c] = OWN_NONE
                n += 1
                if c not in gap_comps:
                    gap_comps.append(c)

    pending = []
    for c in gap_comps:
        ia, da, ib, db = dists_box(int(stats[c][1]),
                                   int(stats[c][1] + stats[c][3] - 1))
        if min(da, db) <= CLOSE_SP:
            lab_owner[c] = ia if da <= db else ib
        else:
            pending.append(c)

    # chaining: an unresolved component next to an owned one inherits it
    loose = pending
    pending = chain_owners(loose, stats, lab_owner, sp)
    pending = whole_titles(loose, pending, stats, lab_owner, sp, staves[0].top)

    # Text lines are decided as a whole (a word is never split).
    groups = group_components(pending, stats, sp)
    heights = []
    rows_in_gap: dict[tuple[int, int], list[dict]] = {}
    for members in groups:
        gx0 = int(min(stats[c][0] for c in members))
        gy0 = int(min(stats[c][1] for c in members))
        gx1 = int(max(stats[c][0] + stats[c][2] for c in members))
        gy1 = int(max(stats[c][1] + stats[c][3] for c in members))
        heights.append(gy1 - gy0)
        ia, da, ib, db = dists_box(gy0, gy1 - 1)
        own = None
        if ia is None:                   # above first staff
            own = (D_HEADER if db > config.TUNE["page_header_sp"]
                   else OWN_HEADER_BASE + staves[ib].system)
        elif ib is None:                                 # below last staff
            own = D_FOOTER if da > PAGE_FOOTER_SP else ia
            # nearer: copyright, publisher, page number, footnote by its
            # text (score B p1: "(c) <year> by <publisher>" 6.0 sp below)
            # a wide text line nearer, as a footnote ("*) Das Pausenzeichen
            # ...", score B p8, on the row of the figures)
            if own == ia and ocr and da <= FOOTER_TEXT_SP and gx1 - gx0 >= 8 * sp:
                txt = read_text(page, (gx0, gy0, gx1, gy1), dpi,
                                ink[gy0:gy1, gx0:gx1], vector_text)
                if txt.strip().startswith(("*", "\u2020")) or (
                        is_footer_text(txt) and not txt.strip().isdigit()):
                    own = D_FOOTER
            if own == ia and ocr and da > FOOTER_TEXT_SP:
                txt = read_text(page, (gx0, gy0, gx1, gy1), dpi,
                                ink[gy0:gy1, gx0:gx1], vector_text)
                # digits alone: a page number only beyond 4.5 sp (figures
                # reach about 3.5 sp; score B page numbers at 5.0 sp)
                if is_footer_text(txt) and (da > 4.5 or not txt.strip().isdigit()):
                    own = D_FOOTER
        if own is not None:
            for c in members:
                lab_owner[c] = own
            continue
        rows_in_gap.setdefault((ia, ib), []).append(
            {"m": members, "box": (gx0, gy0, gx1, gy1), "da": da, "db": db,
             "yc": (gy0 + gy1) / 2.0})
    # Rows of text in one gap (lyric line, figured bass): an item joins a
    # row when its centre is within 0.6 sp of the row's last item or its
    # box overlaps the row's band by half its height (descenders, hyphens:
    # score C p10 "ja," and "al-le-lu-ja" were split between two staves). A
    # text line (3+ items over a quarter of the staff width) belongs to the
    # staff above (operator request 2026-10-25: a split word is worse than a stray
    # "Cap."); another row of 3+ items unless it sits in the lowest quarter
    # of the gap; single items use TEXT_ABOVE_FRAC.
    text_bands: list[tuple[int, int, int, int, int, int]] = []
    for (ia, ib), items in rows_in_gap.items():
        new_system = staves[ia].system != staves[ib].system
        items.sort(key=lambda it: it["yc"])
        rows: list[list[dict]] = []
        for it in items:
            if rows:
                band0 = min(x["box"][1] for x in rows[-1])
                band1 = max(x["box"][3] for x in rows[-1])
                ih = max(1, it["box"][3] - it["box"][1])
                ov = min(band1, it["box"][3]) - max(band0, it["box"][1])
                if it["yc"] - rows[-1][-1]["yc"] <= 0.6 * sp or ov >= 0.5 * ih:
                    rows[-1].append(it)
                    continue
            rows.append([it])
        swidth = max(1.0, float(staves[ia].x1 - staves[ia].x0))
        for row in rows:
            fr = [it["da"] / max(it["da"] + it["db"], 1e-6) for it in row]
            frac = float(np.median(fr))
            span = max(it["box"][2] for it in row) - min(it["box"][0] for it in row)
            text_line = len(row) >= 3 and span >= 0.25 * swidth
            limit = 0.75 if len(row) >= 3 else TEXT_ABOVE_FRAC
            if text_line or frac < limit:
                own = ia                                  # lyrics, figures
            elif new_system:
                own = OWN_HEADER_BASE + staves[ib].system
            else:
                own = ib
            if len(row) < 3 and not new_system and \
               abs(frac - TEXT_ABOVE_FRAC) < TEXT_REVIEW_FRAC:
                for it in row:
                    gx0, gy0, gx1, gy1 = it["box"]
                    res.review.append((gx0, gy0, gx1 - gx0, gy1 - gy0, "midpoint"))
            for it in row:
                for c in it["m"]:
                    lab_owner[c] = own
            if text_line and own == ia:
                text_bands.append((ia, ib, min(it["box"][0] for it in row),
                                   max(it["box"][2] for it in row),
                                   min(it["box"][1] for it in row),
                                   max(it["box"][3] for it in row)))
    # a syllable of a text line attached earlier to the staff below (its
    # high notes stand close to the line: score C p11 "al-le-lu" under the
    # Alto went to the Tenore) joins its line: small, inside the band and
    # span, clear of the lower staff
    for ia, ib, bx0, bx1, by0, by1 in text_bands:
        for c in range(1, len(lab_owner)):
            if lab_owner[c] != ib:
                continue
            x, y, cw, ch, _ = stats[c]
            if ch > 2.6 * sp or y + ch > staves[ib].top - 0.3 * sp:
                continue
            if x + cw < bx0 - sp or x > bx1 + sp:
                continue
            if y + ch > by1 + 0.25 * sp or y < by0 - 0.5 * sp:
                continue                    # reaches toward the staff: a note, not a syllable
            ov = min(by1, y + ch) - max(by0, y)
            if ov >= 0.5 * ch:
                lab_owner[c] = ia
    # scan dust: a lone speck given to a system header would be copied into
    # every part (score C p1). One small component with no text within 1 sp
    # (its own group) is noise; a full stop stays with its word.
    for members in groups:
        if len(members) == 1:
            c = members[0]
            x, y, cw, ch, area = stats[c]
            if lab_owner[c] >= OWN_HEADER_BASE and area < DUST_AREA_SP2 * sp * sp \
               and max(cw, ch) < 0.6 * sp:
                lab_owner[c] = D_NOISE

    at_margin = _page_title(res, page, dpi, rest, labels, stats, groups, heights, staves, sp, vector_text)

    win, letters, split_labels = _window_owners(labels, stats, lab_owner, staves, systems, groups, split_labels, sp)
    _paint_owners(owner, rest, labels, stats, lab_owner, staves, systems, win, letters, split_labels, sp, thick)

    if ocr:
        _staff_labels(page, dpi, labels, stats, label_boxes, staves, sp, thick, vector_text)
    # 6. barlines, printed bar numbers (anchors), movement starts
    # text-layer words of 1-3 digits (vector pages)
    num_words = text_digit_words(page) if vector_text and systems else None
    for k, grp in enumerate(systems):
        g = staves[0].system + k
        idxs = [st.idx for st in grp]
        dotted: list[int] = []
        weak: list[int] = []
        maybe: list[int] = []
        res.barlines[g] = detect_barlines(owner, conn, ink | conn, staves, idxs, sp,
                                          thick, dotted, weak, maybe)
        res.maybe[g] = maybe
        res.mensur[g] = dotted
        res.weak[g] = weak
        # Mensurstriche: their dashes in the gaps belong to no staff
        # (thin, within 0.6 sp of the barline, centre in a gap)
        for xb in dotted:
            for a, b in zip(grp, grp[1:]):
                for c in range(1, n):
                    x, y, cw, ch, _ = stats[c]
                    if cw > 0.6 * sp or abs(x + cw / 2 - xb) > 0.6 * sp:
                        continue
                    if y < a.bottom - 0.5 * sp or y + ch - 1 > b.top + 0.5 * sp:
                        continue
                    if not (a.bottom < y + ch / 2 < b.top):
                        continue
                    blk = owner[y:y + ch, x:x + cw]
                    sel = (labels[y:y + ch, x:x + cw] == c) & (blk >= 0) & (blk < len(staves))
                    blk[sel] = D_CONNECTOR
        _start_barline(owner, grp, len(staves), sp)
        _bar_numbers(res, g, grp, page, dpi, owner, labels, stats, staves, num_words, sp, ocr)
        mark_bracket_tip(owner, labels, stats, n, grp, sp)
    _repeat_signs(res, ink, stats, lab_owner, staves, systems, sp)

    # ink of the last staff wholly below PAGE_FOOTER_SP: page-edge lines and
    # curl shadows (score B p6, p8: lines 14-21 sp down made the strip
    # tall, a large gap in the part)
    _footer_discards(owner, staves, sp)

    _barline_ends(res, ink, staves, sp, thick)

    _movement_starts(res, page, dpi, ink, owner, labels, stats, lab_owner, groups, staves, sp, vector_text, ocr)
    if res.title and systems and not running_head(res.title, pno, at_margin):
        res.restart.add(staves[0].system)

    _system_marks(res, page, dpi, ink, conn, labels, stats, lab_owner, groups, staves, systems, sp, vector_text, ocr)

    _staff_steps(res, owner, line_px, staves, systems, sp, thick)

    _gate_discards(res, ink, thick, sp)
    _finish_discard(res)
    vision.ocr_forget()
    return res


def drop_empty_first_bar(res: PageResult, g: int, grp: list, owner: np.ndarray, line_px: np.ndarray,
                         sp: float, thick: int) -> None:
    """drop_empty_first_bar: a start repeat after the clef and the time signature is not the
    barline of a bar. When the first barline of system g is a start repeat and no staff has a
    notehead before it, it leaves `barlines` (and `weak`): the segment holds clef, key and time
    signature only, so it was counted as a short first bar, numbered 0 and asked about as a
    pickup (Padouana 22: the sign after a 4/2). The repeat stays in `repeats`, as index -1."""
    bls = list(res.barlines.get(g, []))
    reps = res.repeats.get(g, [])
    if not bls or (0, "start") not in reps:
        return
    x = bls[0]
    for st in grp:
        heads: list = []
        note_steps(owner, line_px, st, st.idx, sp, thick, heads_out=heads, ledgers=False,
                   blank=res.num_boxes.get(g, []) + [(int(x - 1.2 * sp), int(st.top - 6 * sp),
                                                     int(x + 1.2 * sp), int(st.bottom + 6 * sp))])
        if any(h[0] < x for h in heads):
            return
    res.barlines[g] = bls[1:]
    res.weak[g] = [w for w in res.weak.get(g, []) if w != x]
    res.repeats[g] = sorted((i - 1, side) for i, side in reps)


TITLE_MIN_W_SP = 12.0    # a title over a system: at least this wide, centred (header_titles)
TITLE_MIN_H_SP = 1.8     # and this high (a title line, not a tempo mark or a cue)
TITLE_CENTRE = 0.15      # the middle of the text within this fraction of the page width of the page's


def header_titles(res: PageResult) -> set[int]:
    """header_titles -> the system numbers of a page whose header holds a title:
    a wide (TITLE_MIN_W_SP), high (TITLE_MIN_H_SP) text line, centred on the
    page, above a system that is not the first of the page. A piece that
    begins low on a page has its title there; the systems above it can be
    the end of the piece before (0.8.64). The first system of a page has the
    page title (`res.title`), found by analyse_page. Only a hint: the CLI
    asks, it drops nothing."""
    if len(res.systems) < 2:
        return set()
    own = res.owner
    mask = own >= OWN_HEADER_BASE
    if not mask.any():
        return set()
    sp = res.sp
    k = cv2.getStructuringElement(cv2.MORPH_RECT, (max(3, int(2.5 * sp)), max(3, int(0.6 * sp))))
    # morph_ex with DILATE gives the bytes of a dilate with the default anchor, 1 iteration and border (test_kernels)
    n, lab, st, _ = components(morph_ex(mask.astype(np.uint8), cv2.MORPH_DILATE, k), 8)
    first = res.systems[0][0].system
    top = {g[0].system: min(s.top for s in g) for g in res.systems}
    out: set[int] = set()
    w = own.shape[1]
    for i in range(1, n):
        x, y, cw, ch, _a = st[i]
        sub_ = mask[y:y + ch, x:x + cw]
        if int(sub_.sum()) < 4 * sp * sp:
            continue
        ys, xs = np.nonzero(sub_)
        x0, x1, y0, y1 = x + xs.min(), x + xs.max() + 1, y + ys.min(), y + ys.max() + 1
        sysc = int(np.bincount(own[y:y + ch, x:x + cw][sub_] - OWN_HEADER_BASE).argmax())
        if sysc == first or sysc not in top or y1 >= top[sysc]:
            continue
        if x1 - x0 >= TITLE_MIN_W_SP * sp and y1 - y0 >= TITLE_MIN_H_SP * sp \
                and abs((x0 + x1) / 2 - w / 2) <= TITLE_CENTRE * w:
            out.add(sysc)
    return out


OTHER_SIZE = 1.15     # a staff with a pitch above this x sp belongs to the other size (_size_bands)


def _size_bands(res: PageResult) -> list[tuple[int, int]]:
    """_size_bands -> row ranges of the staves that no accepted staff
    explains (res.unseen), each cut half way to the nearest staff of the
    other size. Neighbours of one size share a band (the two organ staves
    of a system, score E). An accepted staff whose own line pitch is
    above OTHER_SIZE x sp is of the other size too: its gaps passed the
    staff test (gaps_fit allows 0.3 sp above sp) but it is no staff of the
    page size. Left out of the bands, it stayed in the pass of the page size
    and the merge was dropped (an organ staff 1.26 x larger, 0.8.61)."""
    h = res.shape[0]
    big = [(st.top, st.bottom) for st in res.staves
           if (st.bottom - st.top) / 4.0 > OTHER_SIZE * res.sp]
    ent = [(st.top, st.bottom, 0, res.sp) for st in res.staves
           if (st.top, st.bottom) not in big]
    ent += [(a, b, 1, (b - a) / 4.0) for a, b in big]
    ent += [(a, b, 1, (b - a) / 4.0) for a, b in res.unseen]
    ent.sort()
    bands: list[tuple[int, int]] = []
    i = 0
    while i < len(ent):
        j = i
        while j + 1 < len(ent) and ent[j + 1][2] == ent[i][2]:
            j += 1
        if ent[i][2] == 1:
            sp2 = ent[i][3]
            y0 = (ent[i - 1][1] + ent[i][0]) / 2 if i > 0 else ent[i][0] - 6 * sp2
            y1 = (ent[j][1] + ent[j + 1][0]) / 2 if j + 1 < len(ent) else ent[j][1] + 8 * sp2
            bands.append((max(0, int(y0)), min(h, int(y1))))
        i = j + 1
    return bands


def analyse_page_mixed(page: pymupdf.Page, pno: int, dpi: int, sys_base: int,
                       ocr: bool = True, joins: tuple[int, ...] = ()) -> PageResult:
    """analyse_page_mixed -> PageResult of a page whose staves have two sizes.

    analyse_page measures one staff size per page. When ruled staves are
    left that no accepted staff explains (res.unseen: an organ realization
    printed 1.3 x larger than the instrument staves, score E), the
    page is analysed twice more, as two ordinary pages: the staves of the
    first size with the bands of the other size blanked, and the other
    size alone. The two results are merged (merge_sizes): every staff keeps
    its own sp, each real system keeps all its staves. A page where this
    leaves ruled lines unexplained keeps the gate failure (0.8.52)."""
    res = analyse_page(page, pno, dpi, sys_base, ocr=ocr, joins=joins)
    if not res.unseen or not res.music:
        return res
    bands = _size_bands(res)
    h = res.shape[0]
    comp, y = [], 0
    for a, b in bands:
        if a > y:
            comp.append((y, a))
        y = b
    if y < h:
        comp.append((y, h))
    res_b = analyse_page(page, pno, dpi, sys_base, ocr=ocr, blank=comp)
    if res_b.unseen or not res_b.staves:
        return res
    res_a = analyse_page(page, pno, dpi, sys_base, ocr=ocr, blank=bands)
    if res_a.unseen or not res_a.staves:
        return res
    return merge_sizes(res_a, res_b, sys_base, joins)


def merge_sizes(a: PageResult, b: PageResult, sys_base: int,
                joins: tuple[int, ...] = ()) -> PageResult:
    """merge_sizes -> one PageResult from two passes of one page (a: the
    staves of the page's size, b: the staves of another size).

    Staves are renumbered top first; those of b keep their sp and line
    thickness (Staff.sp, Staff.thick). A system of b joins the system of a
    just above it when it stands nearer to it than to the next one (the
    organ staves under the instrument staves); the barlines of that system
    are a's. When a cut (`system_cuts`) divides a system, what stands above it (tempo marks,
    printed bar numbers, a movement start, header text) stays with the upper half. Owner
    pixels of b fill what a left empty. joins: the operator's system joins and cuts, counted
    on the merged staves."""
    for st in b.staves:
        st.sp, st.thick = b.sp, b.thick
    order = sorted([(st.top, 0, st) for st in a.staves] + [(st.top, 1, st) for st in b.staves],
                   key=lambda t: t[0])
    new_a = np.full(len(a.staves), -1, np.int64)
    new_b = np.full(len(b.staves), -1, np.int64)
    staves: list[Staff] = []
    for k, (_, src, st) in enumerate(order):
        (new_a if src == 0 else new_b)[st.idx] = k
        st.idx = k
        staves.append(st)
    # system pairing: groups of b under the nearest group of a above them
    ga = [list(g) for g in a.systems]
    gb = [list(g) for g in b.systems]
    paired: dict[int, int] = {}                    # index in gb -> index in ga
    for j, g in enumerate(gb):
        above = [i for i, x in enumerate(ga) if x[-1].bottom <= g[0].top]
        if not above:
            continue
        i = max(above, key=lambda q: ga[q][-1].bottom)
        nxt = [x[0].top for x in ga if x[0].top > g[0].top]
        d_up = g[0].top - ga[i][-1].bottom
        if (not nxt or d_up < min(nxt) - g[-1].bottom) and i not in paired.values():
            paired[j] = i
    merged: list[tuple[list[Staff], PageResult, int]] = []    # (staves, barline source, its old system)
    for i, g in enumerate(ga):
        mem = list(g)
        for j, q in paired.items():
            if q == i:
                mem += gb[j]
        mem.sort(key=lambda st: st.top)
        merged.append((mem, a, g[0].system))
    for j, g in enumerate(gb):
        if j not in paired:
            merged.append((list(g), b, g[0].system))
    merged.sort(key=lambda t: t[0][0].top)
    jn_, cut_ = split_marks(joins)
    groups = cut_groups(join_groups([m[0] for m in merged], jn_), cut_)
    srcs: list[list[tuple[PageResult, int]]] = []
    for gr in groups:                              # the sources inside a (joined or cut) group
        ids = {id(st) for st in gr}
        got = [(m[1], m[2]) for m in merged if any(id(st) in ids for st in m[0])]
        srcs.append(sorted(got, key=lambda t: t[0] is not a))    # a's barlines first
    res = PageResult(a.page, a.shape, a.sp, a.thick, a.skew, max(a.dewarp, b.dewarp),
                     staves, [], a.owner.copy(), list(a.review) + list(b.review),
                     list(a.gate) + list(b.gate), list(a.gate_boxes) + list(b.gate_boxes),
                     {k: a.discard.get(k, 0) + b.discard.get(k, 0)
                      for k in set(a.discard) | set(b.discard)},
                     a.ink_px + b.ink_px, a.title or b.title, a.composer or b.composer, True)
    sysmap_a: dict[int, int] = {}
    sysmap_b: dict[int, int] = {}
    old_staves = {(id(r_), g_[0].system): list(g_) for r_, gs_ in ((a, ga), (b, gb)) for g_ in gs_}
    was_b = [g_[0].system for g_ in gb]
    done: set[tuple[int, int]] = set()             # the sources whose upper part is placed
    for k, gr in enumerate(groups):
        gsys = sys_base + k
        for st in gr:
            st.system = gsys
        new_src = {(id(src_res), old) for src_res, old in srcs[k]} - done
        done |= new_src
        for src_res, old in srcs[k]:
            (sysmap_a if src_res is a else sysmap_b).setdefault(old, gsys)
        first = srcs[k][0]
        upper = ("anchors", "num_boxes", "tempo") if (id(first[0]), first[1]) in new_src else ()
        for fld in ("barlines", "mensur", "repeats", "weak", "maybe", "ends", *upper):
            d = getattr(first[0], fld).get(first[1])
            if d is not None:
                getattr(res, fld)[gsys] = d
        own = first[0].tempo_own.get(first[1])
        if upper and own is not None:              # positions in the old system -> in the merged one
            was = old_staves[(id(first[0]), first[1])]
            at = {id(st): n for n, st in enumerate(gr)}
            res.tempo_own[gsys] = [[at[id(was[p])] for p in ps if id(was[p]) in at] for ps in own]
        if any(old in src_res.courtesy for src_res, old in srcs[k]):
            res.courtesy.add(gsys)
        if any(old in src_res.restart and (id(src_res), old) in new_src for src_res, old in srcs[k]):
            res.restart.add(gsys)
    for j in paired:                               # b's own header text: to the system that has its staves now
        sysmap_b.setdefault(was_b[j], gb[j][0].system)
    res.systems = groups
    res.head_rows = list(a.head_rows)
    # owner: b fills what a left empty; staff and header codes are renumbered
    bo = b.owner
    take = (bo != OWN_NONE) & (res.owner == OWN_NONE)
    vals = bo[take]
    out = vals.copy()
    st_m = (vals >= 0) & (vals < OWN_HEADER_BASE)
    out[st_m] = new_b[vals[st_m]]
    hd_m = vals >= OWN_HEADER_BASE
    out[hd_m] = [OWN_HEADER_BASE + sysmap_b.get(int(v) - OWN_HEADER_BASE, 0) for v in vals[hd_m]]
    res.owner[take] = out
    # a's own codes: staff and header numbers follow the merge too
    ao = res.owner
    am = (ao >= 0) & (ao < OWN_HEADER_BASE) & ~take
    ao[am] = new_a[ao[am]]
    ah = (ao >= OWN_HEADER_BASE) & ~take
    ao[ah] = [OWN_HEADER_BASE + sysmap_a.get(int(v) - OWN_HEADER_BASE, 0) for v in ao[ah]]
    # text between the staves of a system (a title over the organ staves,
    # "Generalbassaussetzung") was the header of its system in a's pass: it
    # goes to the staff of the other size just below it (up to 6 of its sp)
    for k, gr in enumerate(groups):
        hm = ao == OWN_HEADER_BASE + sys_base + k
        if not hm.any():
            continue
        top = min(st.top for st in gr)
        ys, xs = np.nonzero(hm)
        for st in gr:
            if not st.sp:
                continue
            sel = (ys > top) & (ys < st.top) & (ys >= st.top - 6 * st.sp)
            if sel.any():
                ao[ys[sel], xs[sel]] = st.idx
    return res


def _gate_unseen_staves(res: PageResult, ink: np.ndarray, staves: list[Staff],
                        sp: float, thick: int) -> None:
    """Safety gate: ruled lines that no accepted staff explains.

    Staff tracks are searched at one line spacing per page. Staves printed
    at another size (an organ realization 1.3 x larger, score E p1)
    were never found, and their ink went to the nearest staff. A ruled
    line is a row with a horizontal run of 35% of the page width. Lines
    outside every accepted staff (2 line thicknesses of slack) that stand in
    a run of 4 or more, each within 3 sp of the next, are a staff that
    was missed: the page fails (0.8.51)."""
    w = ink.shape[1]
    lines = rows_with_run(ink, max(3, int(0.35 * w)))
    d = np.diff(np.concatenate(([0], lines.astype(np.int8), [0])))
    cs = [(a + z - 1) / 2.0 for a, z in zip(np.flatnonzero(d == 1), np.flatnonzero(d == -1))
          if z - a <= 3 * thick + 3]
    pad = 2 * thick
    cs = [y for y in cs if not any(st.top - pad <= y <= st.bottom + pad for st in staves)]
    run: list[float] = []
    for y in cs + [1e9]:
        if run and y - run[-1] > 3 * sp:
            if len(run) >= 4:
                res.unseen.append((float(run[0]), float(run[-1])))
                yc = int(np.mean(run))
                res.gate.append(f"ruled lines at y={yc} that no staff explains "
                                "(a staff of another size?)")
                res.gate_boxes.append((0, int(run[0] - sp), w, int(run[-1] - run[0] + 2 * sp)))
            run = []
        run.append(y)


def _gate_discards(res: PageResult, ink: np.ndarray, thick: int, sp: float) -> None:
    """Safety gate: staff-like lines must not be hidden in discarded ink."""
    # np.isin(res.owner, GATE_CLASSES), asked only of the pixels below OWN_NONE: few on a page
    own = res.owner.ravel()
    at = np.flatnonzero(own < OWN_NONE)
    hit = at[np.isin(own[at], GATE_CLASSES)]
    if not hit.size:
        return
    disc = np.zeros(own.shape, bool)
    disc[hit] = True
    disc = disc.reshape(res.owner.shape)
    tracks = staff_tracks(disc, thick, sp)
    for t in tracks:
        yc = int(np.mean([c[1][2] for c in t]))
        res.gate.append(f"staff-like lines in discarded ink at y={yc}")
        res.gate_boxes.append((0, int(yc - 3 * sp), res.shape[1], int(6 * sp)))


def _finish_discard(res: PageResult) -> None:
    o = res.owner
    # one count of the discard codes (all below OWN_NONE, few pixels on a page); codes below the lowest one share
    # bucket 0
    lo = min(DISCARD_NAMES) - 1
    cnts = np.bincount(np.maximum(o[o < OWN_NONE], lo) - lo, minlength=OWN_NONE - lo)
    for code in DISCARD_NAMES:
        cnt = int(cnts[code - lo])
        if cnt:
            res.discard[code] = cnt
    if res.discard.get(OWN_DISCARD):
        res.gate.append(f"{res.discard[OWN_DISCARD]} px unclassified discard")
    if np.count_nonzero(o == OWN_NONE) != o.size - res.ink_px:
        res.gate.append("ink without owner")
