# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Nathan Wilkes
"""Line fitting, labels, multi-bar rests and saved lines files."""
from __future__ import annotations

import dataclasses
import gzip
import io
import os
import pickle
import zlib
from dataclasses import replace as dc_replace
from pathlib import Path

import cv2
import numpy as np
import pymupdf

from . import VERSION, outfile
from .accel import label_mask
from .config import file_part_name
from .hbars import MERGE_EDGE_SP, REST_BAR_SP, draw_hbar, rest_bar_block
from .mapping import _NUMERALS
from .model import RestRun, Strip
from .prefixes import _diverge, _single, _x0, find_prefixes
from .strips import stamp_mark, anchor
from .typography import put_text, text_len


# =============================================================================
# Line width, indent, labels (engraved-part look)
# =============================================================================
INDENT_MIN_SP = 4.0     # a first line this much shorter is indented, not stretched
INDENT_MAX = 0.15       # largest first-line indent, share of the line width
RAGGED_LAST = 0.6       # a movement's last line below this share of the width stays short
NAME_SP = (2.0, 1.2)    # part name in the indent: largest, smallest size (sp)
LABEL_SP = 1.5          # group staff label size (sp)


def pad_left(s: Strip, n: int) -> Strip:
    """pad_left -> strip with n blank columns at the left, kept as indent."""
    if n <= 0:
        return s
    pw = ((0, 0), (n, 0))
    return dc_replace(
        s, img=np.pad(s.img, pw), hdr=np.pad(s.hdr, pw),
        num_mask=None if s.num_mask is None else np.pad(s.num_mask, pw),
        staff_x0=s.staff_x0 + n, indent=s.indent + n,
        marks=[(mx + n, t) for mx, t in s.marks], tempo_x=[x + n for x in s.tempo_x],
        bars_x=[b + n for b in s.bars_x],
        rest_label=None if s.rest_label is None else (s.rest_label[0] + n, s.rest_label[1]),
        rest_labels=[(cx + n, *rest) for cx, *rest in s.rest_labels])


def staff_end(s: Strip) -> int:
    """Last column (img) where 3 of the 5 lines of the top staff have ink."""
    hits = np.zeros(s.img.shape[1], np.int16)
    for kk in range(5):
        y = int(round(s.staff_top + kk * s.sp))
        band = s.img[max(0, y - 1):y + 2]
        if band.size:
            hits += band.any(axis=0)
    cols = np.flatnonzero(hits >= 3)
    return int(cols.max()) if cols.size else s.img.shape[1] - 1


def justify(s: Strip, target: int) -> Strip:
    """justify -> the line stretched so its staff is target px long (from
    the staff start). Space is added only in blank gaps between glyphs
    (columns with staff lines only, 0.25 sp or wider), the same amount in
    each gap, after the clef (an H-bar of merged rests takes HBAR_WEIGHT
    shares, and the blank beside it in its bar none); engraved glyphs are never stretched, and the gap
    inside a final barline or a double bar (barlines on both sides, under 1 sp)
    stays as it is. A
    multi-bar rest line is drawn again at the width."""
    if s.rest_src is not None:
        src, cw, run = s.rest_src
        r = make_rest_strip(s, src, cw, run, {"bar_raise": s.bar_raise,
                                              "bar_size": s.bar_size,
                                              "rest_bar": s.rest_bar},
                            staff_len=target)
        r = dc_replace(r, bracket=s.bracket)     # drawn again: keep the group bracket
        return pad_left(dc_replace(r, name_label=s.name_label), s.indent) if s.indent else r
    sp = s.sp
    end = staff_end(s)
    extra = target - (end - s.staff_x0)
    if extra < 0.3 * sp:
        return s
    x0 = s.staff_x0 + int(4.5 * sp)
    x1 = end - int(0.3 * sp)
    if s.courtesy and s.bars_x:          # the warning sign stays beside its barline
        x1 = min(x1, s.bars_x[-1])
    if x1 <= x0:
        return s
    rows = s.img[:, x0:x1].mean(axis=1) > 0.6            # staff line rows
    if s.rest_labels:                    # a merged rest's H-bar can cover most of the line: take the rows
        sl = staff_lines(s)              # from the staff lines, not from the ink
        if sl:
            rows = np.zeros(s.img.shape[0], bool)
            for ln in sl:
                for c in ln:
                    rows[int(round(c))] = True
    rows = cv2.dilate(rows.astype(np.uint8)[:, None], np.ones((5, 1), np.uint8))[:, 0] > 0
    ink = s.img & ~rows[:, None]
    # text (lyrics, titles) lies outside the staff band: a gap between its
    # letters is no gap; widen that ink by 0.7 sp each side
    b0 = max(0, int(s.staff_top - 1.5 * sp))
    b1 = min(s.img.shape[0], int(s.staff_bottom + 1.5 * sp))
    outer = ink.copy()
    outer[b0:b1] = False
    k_ = np.ones((1, 2 * int(0.7 * sp) + 1), np.uint8)
    outer = cv2.dilate(outer.astype(np.uint8), k_) > 0
    other = ink[b0:b1].any(axis=0) | outer.any(axis=0)
    elig = np.zeros(s.img.shape[1], bool)
    elig[x0:x1] = ~other[x0:x1]
    d = np.diff(np.concatenate(([0], elig.astype(np.int8), [0])))
    runs = [(a, b) for a, b in zip(np.flatnonzero(d == 1), np.flatnonzero(d == -1))
            if b - a >= max(2, int(0.25 * sp))]
    # a gap that closes a barline cluster (thin + thick final barline, double bar) is not a gap:
    # staff-height ink stands on both sides and the gap is narrower than 1 sp
    t0, t1 = int(s.staff_top), int(s.staff_top + 4 * sp) + 1
    bar = lambda xs: any(0 <= x < s.img.shape[1] and s.img[t0:t1, x].mean() > 0.9 for x in xs)
    # (the edge column of a thick line is often only partly inked: look 3 columns in)
    runs = [(a, b) for a, b in runs
            if not (b - a < sp and bar(range(a - 3, a)) and bar(range(b, b + 4)))]
    hspans = _hbar_spans(s)               # the H-bars of merged rests take most of the extra space
    if hspans:                            # the blank beside an H-bar, up to its barlines, takes no share (0.39.1)
        edges = sorted(int(b) for b in s.bars_x)
        cells = [(max([e for e in edges if e <= a] or [x0]), min([e for e in edges if e >= b] or [x1]))
                 for a, b in hspans]
        runs = [(ra, rb) for ra, rb in runs if not any(lo <= ra and rb <= hi for lo, hi in cells)]
    spans = _cue_spans(s)
    kept_runs, kept_hspans = runs, hspans
    for pa, pb in spans:                  # the bars under a cue keep the width of the cue: its barlines meet the part's
        runs = [(a, b) for a, b in runs if not pa <= (a + b) // 2 < pb]
        hspans = [(a, b) for a, b in hspans if not pa <= (a + b) // 2 < pb]
    if spans and not runs and not hspans:  # no other room in the line: the bar under the cue takes the space
        runs, hspans = kept_runs, kept_hspans     # (draw_cues pads the cue to it, the barlines still meet)
    if not runs and not hspans:
        return s
    counts = np.ones(s.img.shape[1], np.intp)     # np.repeat takes intp only (int32 in WebAssembly)
    if not hspans:
        base, rem = divmod(int(extra), len(runs))
        for j, (a, b) in enumerate(runs):
            counts[(a + b) // 2] += base + (1 if j < rem else 0)
    else:
        points = [((a + b) // 2, 1) for a, b in runs] + [((a + b) // 2, HBAR_WEIGHT) for a, b in hspans]
        total = sum(w for _, w in points)
        done = 0
        for x_, w in sorted(points):
            counts[x_] += round(int(extra) * (done + w) / total) - round(int(extra) * done / total)
            done += w
    start = np.cumsum(counts) - counts                   # new x of each old column

    def centre(cx: float) -> float:                      # a count stays on the middle of its H-bar
        for a, b in hspans:
            if a <= cx < b:
                return (start[a] + start[b - 1] + counts[b - 1]) / 2.0
        return float(start[min(int(cx), len(start) - 1)])
    rp = lambda m: None if m is None else np.repeat(m, counts, axis=1)
    return dc_replace(
        s, img=rp(s.img), hdr=rp(s.hdr), num_mask=rp(s.num_mask),
        marks=[(int(start[min(mx, len(start) - 1)]), t) for mx, t in s.marks],
        tempo_x=[int(start[min(x, len(start) - 1)]) for x in s.tempo_x],
        bars_x=[int(start[min(b, len(start) - 1)]) for b in s.bars_x],
        rest_labels=[(centre(cx), *rest) for cx, *rest in s.rest_labels])


HBAR_WEIGHT = 3         # justify: an H-bar takes this many shares of the extra space, a blank gap one


def _cue_spans(s: Strip) -> list[tuple[int, int]]:
    """_cue_spans -> [(left barline x, right barline x)] of the bars under the cues of a line
    that are still to be drawn (Strip.cue_todo, cueplace): justify gives them no extra space."""
    out = []
    for img, _scale, number, _label, pre_w, _fit, _sync, _align in s.cue_todo:
        if img is None or number not in s.bar_nums:
            continue
        i = s.bar_nums.index(number)
        if i < len(s.bars_x) and i < len(s.rest_counts) and s.rest_counts[i] > 0:
            out.append((int(s.bars_x[i - 1]) if i > 0 else int(s.staff_x0) + pre_w, int(s.bars_x[i])))
    return out


def _hbar_spans(s: Strip) -> list[tuple[int, int]]:
    """_hbar_spans -> [(first column, end)] of the H-bar under each merged rest count of the
    line, read from the image (columns where the band around the middle line of the top staff
    is solid)."""
    sp = s.sp
    mid = int(round(s.staff_top + 2 * sp))
    band = s.img[max(0, mid - int(0.4 * sp)):mid + int(0.4 * sp) + 1].all(axis=0)
    out = []
    for cx in sorted({int(c) for c, *_ in s.rest_labels}):
        if not 0 <= cx < len(band) or not band[cx]:
            continue
        a = b = cx
        while a > 0 and band[a - 1]:
            a -= 1
        while b + 1 < len(band) and band[b + 1]:
            b += 1
        if (a, b + 1) not in out:
            out.append((a, b + 1))
    return out


def short_name(name: str, custom: str | None = None) -> str:
    """Abbreviation for a group staff label: words of 5+ letters cut to 3
    and a full stop; numbers, roman numerals and short words kept
    ('Basso Trombone grosso' -> 'Bas. Tro. gro.'). custom: the operator's
    short form of this part (`set ID "Part:short=..."`, 0.8.30); it replaces
    the rule."""
    if custom:
        return custom
    out = []
    for w in name.split():
        if len(w) >= 5 and w.isalpha() and w.lower() not in _NUMERALS:
            out.append(w[:3] + ".")
        else:
            out.append(w)
    return " ".join(out)


def line_labels(s: Strip) -> list[tuple[str, float, float, float, bool]]:
    """line_labels -> [(text, right x, baseline, size, small caps)] in strip
    px: the part name in the indent of the first line, or the label of
    each group staff, right-aligned 1 sp before the staff start and
    centred on the staff."""
    out = []
    xr = s.staff_x0 - (2.0 if s.bracket else 1.0) * s.sp     # clear of the bracket
    room = xr - (anchor(s) + 0.5 * s.sp)
    if s.name_label and room > 0:
        fs = NAME_SP[0] * s.sp
        w = smallcaps_len(s.name_label, fs)
        if w > room:
            fs *= room / w
        if fs >= NAME_SP[1] * s.sp:
            mid = (s.staff_top + s.staff_bottom) / 2
            out.append((s.name_label, xr, mid + 0.33 * fs, fs, True))
    for name, t, b in s.staff_labels:
        fs = LABEL_SP * s.sp
        out.append((name, xr, (t + b) / 2 + 0.35 * fs, fs, False))
    for name, t, b in s.name_labels:        # full name, left of the ambitus (0.8.29)
        fs = LABEL_SP * s.sp
        out.append((name, xr - (AMB_W_SP + 1.0) * s.sp, (t + b) / 2 + 0.35 * fs, fs, False))
    return out


def _smallcaps_runs(text: str, size: float) -> list[tuple[str, float]]:
    return [(ch.upper(), size * (0.78 if ch.islower() else 1.0)) for ch in text]


def smallcaps_len(text: str, size: float) -> float:
    return sum(text_len(ch, "regular", fs) for ch, fs in _smallcaps_runs(text, size))


def put_smallcaps(page: pymupdf.Page, x_right: float, base: float, text: str,
                  size: float) -> None:
    """Small caps from EB Garamond Regular (capitals at 78 % for lower
    case), right-aligned at x_right."""
    x = x_right - smallcaps_len(text, size)
    for ch, fs in _smallcaps_runs(text, size):
        put_text(page, (x, base), ch, "regular", fs)
        x += text_len(ch, "regular", fs)


AMB_W_SP = 8.0          # ambitus width in staff spaces (ambitus_width / sp)


GROUP_LABEL_MODES = ("all", "first", "none")


def line_columns(strips: list[Strip], sp: float, amb_map: dict | None = None,
                 short_map: dict | None = None, mode: str = "first") -> list[int]:
    """line_columns -> the label column (px) of each line of a group for the
    group_labels modes `first` and `none` (CL-2). first: the first line of the
    score and of each movement holds the full staff names (its ambitus, on the
    first line of the score, stands right of them); the other lines hold the
    short forms the operator set (`Part:short=`) and no column when none is set.
    none: no names; only the first line keeps the column its ambitus needs."""
    size = LABEL_SP * sp
    cols = []
    for i, s in enumerate(strips):
        labels = [n for n, *_ in s.staff_labels]
        amb = i == 0 and bool(amb_map) and any(amb_map.get(n) for n in labels)
        w = 0.0
        if labels and mode == "first" and (i == 0 or s.movement):
            w = max(text_len(n, "regular", size) for n in labels) + 3.0 * sp
            if amb:
                w += (AMB_W_SP + 1.0) * sp
        elif labels and mode == "first":
            set_ = [(short_map or {})[n] for n in labels if (short_map or {}).get(n)]
            if set_:
                w = max(text_len(v, "regular", size) for v in set_) + 3.0 * sp
        if amb:
            w = max(w, (AMB_W_SP + 3.0) * sp)
        cols.append(int(w))
    return cols


def label_column(strips: list[Strip], sp: float, amb_map: dict | None = None,
                 short_map: dict | None = None, mode: str = "all") -> int:
    """label_column -> width (px) of the label column finish_lines puts left of
    the lines of a group (short staff names; the ambitus of each staff on
    the first line needs AMB_W_SP + 3 sp); 0 when no line has labels. short_map:
    {part: the operator's short form}. mode: group_labels; `first` and `none`
    give the widest column of line_columns."""
    if not any(s.staff_labels for s in strips):
        return 0
    if mode != "all":
        return max(line_columns(strips, sp, amb_map, short_map, mode), default=0)
    size = LABEL_SP * sp
    shorts = {n: short_name(n, (short_map or {}).get(n)) for s in strips for n, *_ in s.staff_labels}
    col = int(max(text_len(v, "regular", size) for v in shorts.values()) + 3.0 * sp)
    if amb_map and any(amb_map.values()):
        # the first line shows each staff's ambitus instead of its name
        col = max(col, int((AMB_W_SP + 3.0) * sp))
    return col


def group_name_indent(s: Strip, room: int, target: int, amb_map: dict | None) -> int:
    """group_name_indent -> px of first-line indent that holds the full staff
    names left of the ambitus of a group; 0 when there is no room. room: how
    much shorter the first line is than the longest line. The ambitus stays
    (operator request 2026-10-25); the names are added only when the line is
    short enough by their width (and INDENT_MIN_SP) and the indent stays within
    INDENT_MAX of the line (0.8.29)."""
    if not s.staff_labels or not amb_map or not any(amb_map.get(n) for n, *_ in s.staff_labels):
        return 0
    size = LABEL_SP * s.sp
    need = int(max(text_len(n, "regular", size) for n, *_ in s.staff_labels) + 1.5 * s.sp)
    if room < max(need, int(INDENT_MIN_SP * s.sp)) or need > INDENT_MAX * target:
        return 0
    return need


def finish_lines(strips: list[Strip], name: str, group: bool,
                 amb: tuple | None = None, amb_map: dict | None = None,
                 short_map: dict | None = None, width: int | None = None,
                 group_labels: str = "all") -> list[Strip]:
    """finish_lines -> the lines of one part or group at one width: the
    longest staff sets it; other lines are justified (a movement's short
    last line stays short). A first line shorter by INDENT_MIN_SP or more
    is right-aligned (indented) with the part name in small caps. Group
    lines: when the staves differ from line to line, every staff is
    labelled (short names) in an indent; else the first line has the full
    names. amb (a part) / amb_map (a group: part -> ambitus): the ambitus
    takes the place of the name on the first line, as engravers set it
    (operator request 2026-10-25); the first line is indented for it when there is
    room (else the ambitus stays beside the part name in the heading).
    width: the line length to justify to when it is longer than the longest
    staff (ledger paper: render.ledger_width, P-046). group_labels (a group):
    `all` as above; `first` the full names on the first line of each movement
    and the set short forms (or nothing) on the others; `none` no names (CL-2,
    line_columns); each line is as long as the page width less its column."""
    if not strips:
        return strips
    sp = strips[0].sp
    cols = (line_columns(strips, sp, amb_map, short_map, group_labels)
            if group and group_labels in ("first", "none") and any(s.staff_labels for s in strips) else None)
    cmax = max(cols) if cols else 0
    ends = [staff_end(s) - s.staff_x0 for s in strips if s.rest_src is None]
    base = max(ends) if ends else max(s.img.shape[1] - s.staff_x0 for s in strips)
    # the line length; wider than the longest staff only on ledger (P-046). The indent of the
    # first line and the short last line of a movement are measured on the longest staff.
    target = max(base, int(width)) if width is not None else base
    out: list[Strip] = []
    for i, s in enumerate(strips):
        length = staff_end(s) - s.staff_x0
        last_of_mvt = i + 1 == len(strips) or strips[i + 1].movement
        if cols is not None:
            # CL-2: this line is as long as the width less its own column
            out.append(justify(s, target + cmax - cols[i])
                       if s.rest_src is not None or not (last_of_mvt and length < RAGGED_LAST * base) else s)
            continue
        amb_w = (AMB_W_SP + 1.5) * sp
        if i == 0 and not group and s.rest_src is None and amb \
           and base - length >= amb_w:
            # the ambitus in the first-line indent, in place of the name
            ind = int(min(max(base - length, amb_w), INDENT_MAX * base))
            if 0 < base - ind - length < 0.3 * sp:
                ind = base - length
            s = pad_left(justify(s, target - ind), ind)
            s = dc_replace(s, ambitus_marks=[(int(s.staff_x0 - 1.0 * sp - AMB_W_SP * sp),
                                              int(round(s.staff_bottom)), *amb)])
        elif i == 0 and not group and s.rest_src is None \
           and base - length >= INDENT_MIN_SP * sp:
            # engraved first line: indented by room for the name (at least
            # the source indent, at most INDENT_MAX of the width), the rest
            # justified
            want = smallcaps_len(name, NAME_SP[0] * sp) + 2.0 * sp
            ind = int(min(max(base - length, want), INDENT_MAX * base))
            if 0 < base - ind - length < 0.3 * sp:   # too little left to justify
                ind = base - length
            s = dc_replace(pad_left(justify(s, target - ind), ind), name_label=name)
        elif i == 0 and group and s.rest_src is None and \
                (ind := group_name_indent(s, base - length, base, amb_map)):
            # room: the full names in the indent, left of the ambitus
            s = dc_replace(pad_left(justify(s, target - ind), ind),
                           name_labels=[lb for lb in s.staff_labels if (amb_map or {}).get(lb[0])])
        elif s.rest_src is not None or not (last_of_mvt and length < RAGGED_LAST * base):
            s = justify(s, target)
        out.append(s)
    if cols is not None:
        fin = []
        for j, s in enumerate(out):
            names, full, marks = [], [], []
            p_ = pad_left(s, cols[j])
            for n, t_, b_ in s.staff_labels:
                a_ = (amb_map or {}).get(n) if j == 0 else None
                if a_:
                    xl = p_.staff_x0 - (2.0 if p_.bracket else 1.0) * sp - AMB_W_SP * sp
                    marks.append((int(xl), int(round(b_)), *a_))
                    if group_labels == "first":
                        full.append((n, t_, b_))
                elif group_labels == "first" and (j == 0 or s.movement):
                    names.append((n, t_, b_))
                elif group_labels == "first" and (short_map or {}).get(n):
                    names.append(((short_map or {})[n], t_, b_))
            fin.append(dc_replace(p_, staff_labels=names, name_labels=full, ambitus_marks=marks))
        out = fin
    elif group and any(s.staff_labels for s in out):
        # one label column on every line (else the lines with names would
        # stick out at the right): short names, full names on the first
        # line where they fit the column
        size = LABEL_SP * sp
        shorts = {n: short_name(n, (short_map or {}).get(n)) for s in out for n, *_ in s.staff_labels}
        col_w = max(text_len(v, "regular", size) for v in shorts.values())
        col = label_column(out, sp, amb_map, short_map)
        fin = []
        for j, s in enumerate(out):
            names, marks = [], []
            p_ = pad_left(s, col)
            for n, t, b in s.staff_labels:
                a_ = (amb_map or {}).get(n) if j == 0 else None
                if a_:
                    xl = p_.staff_x0 - (2.0 if p_.bracket else 1.0) * sp - AMB_W_SP * sp
                    marks.append((int(xl), int(round(b)), *a_))
                    continue
                full_fits = text_len(n, "regular", size) <= col_w
                names.append((n if (j == 0 and full_fits) else shorts[n], t, b))
            fin.append(dc_replace(p_, staff_labels=names, ambitus_marks=marks))
        out = fin
    return out


# =============================================================================
# Multi-bar rests
# =============================================================================
REST_ONE_SP = 12.0      # width of a one-bar rest measure
TACET_WORD = "Tacet"    # the word of a part that does not play in a movement (tacet.py)
TACET_ROWS_SP = 2.8     # its baseline, below the top staff line position (sp)


def _on_the_staff(part: np.ndarray, staff_top: int, sp: float) -> np.ndarray:
    """_on_the_staff -> the clef and key columns without ink that stands wholly above the
    staff (0.6 sp or more over its top line): a tempo word of the source line."""
    n, lab, stats, _ = cv2.connectedComponentsWithStats(part.astype(np.uint8), connectivity=8)
    above = [j for j in range(1, n)
             if stats[j, cv2.CC_STAT_TOP] + stats[j, cv2.CC_STAT_HEIGHT] <= staff_top - 0.6 * sp]
    return part & ~label_mask(lab, above) if above else part


FINAL_THICK_SP = 0.5     # the thick line of a final barline ...
FINAL_GAP_DRAW_SP = 0.4  # ... and the space between it and the thin one


def make_rest_strip(tpl: Strip, src: Strip | None, cw: int, run: RestRun,
                    opts: dict, staff_len: int | None = None) -> Strip:
    """make_rest_strip -> one line with a multi-bar rest: clef and key
    signature copied from src (columns 0..cw; none when src is None), an
    H-bar with the bar count above it (one bar: a whole rest), and a
    barline. Staff lines as in tpl (a part's nearest line)."""
    sp = tpl.sp
    top = int(round(3.5 * sp))
    if run.header is not None:                     # movement title above
        himg, hdx, hgap = run.header
        top = max(top, himg.shape[0] + max(hgap, int(round(3.5 * sp))))
    h4 = int(round(4 * sp))
    h = top + h4 + int(round(2.5 * sp))
    wr = int(round((REST_BAR_SP if run.bars > 1 else REST_ONE_SP) * sp))
    th = max(1, int(round(0.1 * sp)))
    if src is None or cw <= 0 or not _single(src):
        src, cw = None, 0
    x_staff = max(0, src.staff_x0) if src is not None else 0
    if staff_len is not None:                      # line width of the part
        wr = max(int(6 * sp), staff_len + x_staff - cw + 1)   # staff_len: to the last column
    img = np.zeros((h, cw + wr), bool)
    col = np.zeros(h, bool)
    if src is not None:
        clean = src.img & ~src.hdr
        if src.num_mask is not None:
            clean &= ~src.num_mask
        r0 = src.staff_top - top                   # src row of img row 0
        a0, a1 = max(0, r0), min(src.img.shape[0], r0 + h)
        img[a0 - r0:a1 - r0, :cw] = _on_the_staff(clean[a0:a1, :cw], src.staff_top - a0, sp)
        col = img[:, cw - 1].copy()                # the prefix ends in a blank gap:
    seg = col[top:top + h4 + 1]
    runs = np.diff(np.flatnonzero(np.diff(np.r_[0, seg.astype(np.int8), 0])))[::2] if seg.any() else []
    if not seg.any() or max(runs, default=0) > max(3, 0.35 * sp):   # none, or ink that is no staff line
        col = np.zeros(h, bool)
        for kk in range(5):
            y = top + int(round(kk * sp))
            col[y:y + th] = True
    if not run.tacet:                              # the word of a tacet has no staff, no barline (tacet.py)
        img[:, cw:] |= col[:, None]
    x0, x1 = cw, cw + wr
    if run.timesig is not None and not run.tacet:   # the time signature of the section, then the rest
        sm, ssp = run.timesig
        f = sp / ssp
        if abs(f - 1) > 0.02:
            sm = cv2.resize(sm.astype(np.uint8), (max(1, int(round(sm.shape[1] * f))),
                                                  max(1, int(round(sm.shape[0] * f)))),
                            interpolation=cv2.INTER_AREA) > 0
        sx = cw + int(round(0.8 * sp))
        sh = min(sm.shape[0], img.shape[0] - top)
        if sx + sm.shape[1] + int(3 * sp) < x1:
            img[top:top + sh, sx:sx + sm.shape[1]] |= sm[:sh]
            x0 = sx + sm.shape[1] + int(1.2 * sp)
    style = opts.get("rest_bar", tpl.rest_bar)
    if run.tacet:
        pass
    elif run.bars > 1:                             # H-bar on the middle line
        draw_hbar(img, top, x0 + int(2 * sp), x1 - int(2 * sp), sp, style)   # across the measure (engraving)
    else:                                          # whole rest: hangs from the 2nd line
        c = (x0 + x1) // 2
        y = top + int(round(sp))
        img[y:y + int(round(0.5 * sp)), c - int(0.6 * sp):c + int(0.6 * sp)] = True
    bw = max(2, int(round(0.16 * sp)))
    if run.tacet:
        pass
    elif run.final:                                # as the source: final or double barline
        thick = max(bw + 2, int(round(FINAL_THICK_SP * sp))) if run.final == "final" else bw
        thin = x1 - thick - max(2, int(round(FINAL_GAP_DRAW_SP * sp)))
        img[top:top + h4 + 1, x1 - thick:x1] = True
        img[top:top + h4 + 1, thin - bw:thin] = True
    else:
        img[top:top + h4 + 1, x1 - bw:x1] = True   # closing barline
    hdr = np.zeros_like(img)
    if run.header is not None:
        hx = max(0, x_staff + hdx)
        if hx + himg.shape[1] > img.shape[1]:      # a long title widens the line
            pad = hx + himg.shape[1] - img.shape[1]
            img = np.pad(img, ((0, 0), (0, pad)))
            hdr = np.pad(hdr, ((0, 0), (0, pad)))
        y1 = top - max(hgap, int(round(3.5 * sp)))
        hdr[y1 - himg.shape[0]:y1, hx:hx + himg.shape[1]] = himg
        img |= hdr
    line = Strip(img, x_staff, top, top + h4, sp, hdr,
                 None if run.movement or run.first is None else run.first,
                 opts.get("bar_raise", 1.0), opts.get("bar_size", 2.0),
                 rest_bar=style,
                 movement=run.movement,
                 rest_label=((x0 + x1) / 2, str(run.bars)) if run.bars > 1 and not run.tacet else None,
                 rest_labels=[((x0 + x1) / 2, TACET_WORD, TACET_ROWS_SP * sp)] if run.tacet else [],
                 rest_src=(src, cw, run), line_sp=tpl.line_sp,
                 marks=[(x_staff, run.mark)] if run.mark else [], tempo_x=[x_staff] if run.tempo else [])
    for mask in run.tempo:
        line = stamp_mark(line, x_staff, mask)
    return line


def fill_rests(items: list, opts: dict) -> list[Strip]:
    """fill_rests -> strips of one part with each run of RestRun items
    (systems without the part's staff) made one multi-bar rest line; a
    movement start begins a new run. The clef and key come from the
    part's line before the run (after it, for a run at the start)."""
    real = [x for x in items if isinstance(x, Strip)]
    if not real:
        return []
    if not any(isinstance(x, RestRun) for x in items):
        return real
    pre = find_prefixes(real)
    where = {id(x): i for i, x in enumerate(real)}
    out: list[Strip] = []
    run: RestRun | None = None
    run_at = 0

    def flush(k_next: int) -> None:
        nonlocal run
        if run is None:
            return
        before = [x for x in items[:run_at] if isinstance(x, Strip)]
        after = [x for x in items[k_next:] if isinstance(x, Strip)]
        tpl = before[-1] if before else after[0]
        ti = where[id(tpl)]
        p = pre[ti]
        src, cw = (real[p[1]], pre[p[1]][0]) if p else (None, 0)
        if p is None and _single(tpl):
            # no prefix for the line (one line in its movement): borrow the
            # nearest line's clef and key if this line starts the same way
            for j in sorted(range(len(real)), key=lambda j: abs(j - ti)):
                q = pre[j]
                if q is None:
                    continue
                d_, c_ = real[q[1]], pre[q[1]][0]
                if _diverge(tpl, d_) >= (c_ - _x0(d_)) - 0.5 * tpl.sp:
                    src, cw = d_, c_
                    break
        out.append(make_rest_strip(tpl, src, cw, run, opts))
        run = None

    for k, x in enumerate(items):
        if isinstance(x, RestRun):
            if run is not None and not x.movement and not x.mark and not x.tempo and not x.timesig and not run.final:  # a mark starts a line
                run.bars += x.bars
                run.final = x.final
            else:
                flush(k)
                run, run_at = RestRun(x.bars, x.first, x.movement, x.header, x.mark,
                                      final=x.final, tempo=list(x.tempo), timesig=x.timesig), k
        else:
            flush(k)
            out.append(x)
    flush(len(items))
    return out


# =============================================================================
# Bars of rests inside a line, merged (0.8.11)
# =============================================================================
REST_BLOCK_MAX_SP = 1.2   # a measure rest block is up to this high: a whole rest 0.5 sp, a breve rest a space (0.8.56)
MERGE_MIN_BARS = 2      # a run of this many rest-only bars becomes one multi-bar rest


def staff_lines(s: Strip) -> list[list[float]]:
    """staff_lines -> per staff of a line (top first) the rows of its five
    lines, read from the image: a row with ink over most of the staff is a
    staff line; five lines one sp apart make a staff."""
    sp = s.sp
    x1 = staff_end(s)
    x0 = _x0(s) + int(2 * sp)
    if x1 - x0 < 6 * sp:
        return []
    frac = s.img[:, x0:x1].mean(axis=1)
    rows = np.flatnonzero(frac >= 0.6)
    if not rows.size:
        return []
    cents, cur = [], [int(rows[0])]
    for r in rows[1:]:
        if r - cur[-1] <= 1:
            cur.append(int(r))
        else:
            cents.append(sum(cur) / len(cur))
            cur = [int(r)]
    cents.append(sum(cur) / len(cur))
    out, k = [], 0
    while k + 4 < len(cents):
        seg = cents[k:k + 5]
        if all(abs((b - a) - sp) <= 0.25 * sp for a, b in zip(seg, seg[1:])):
            out.append(seg)
            k += 5
        else:
            k += 1
    return out


def _only_measure_rests(s: Strip, lines: list[list[float]], xa: int, xb: int, text_ok: bool = False) -> bool:
    """True when columns xa..xb of the line hold, on every staff, one filled
    rest block (a whole, half or breve rest, with the dot of a dotted rest) and
    nothing else but staff lines. Any other ink (note, stem, rest of another
    length, text, a number) makes it False: a bar is merged only when this is
    certain. text_ok: text and numbers outside the staves do not count (a cue asks whether
    the part plays; a printed voice name between the staves is no note)."""
    sp = s.sp
    tops = [int(round(ln[0])) for ln in lines]
    if xb - xa < 2 * sp or not tops:
        return False
    for m in (s.num_mask, s.hdr):
        if not text_ok and m is not None and m[:, xa:xb].any():
            return False
    reg = s.img[:, xa:xb].copy()
    y0, y1 = tops[0], min(reg.shape[0], tops[-1] + int(round(4 * sp)) + 1)
    bar_cols = reg[y0:y1].mean(axis=0) >= 0.85       # a barline (thick, double) crosses all staves
    inked = reg.mean(axis=1)
    reg[inked >= 0.95] = False                 # staff lines run across the bar
    for ln in lines:                           # (a line may break around a rest: clear its rows)
        for c in ln:
            reg[max(0, int(round(c)) - 1):int(round(c)) + 2] = False
    reg[:, bar_cols] = False
    th = max(1, int(round(0.3 * sp)))
    near = np.zeros(reg.shape[0], bool)
    for t in tops:                             # rows of each staff, with the edge of a line
        near[max(0, t - th):min(len(near), t + int(round(4 * sp)) + th + 1)] = True
    if not text_ok and reg[~near].any():       # ink above, below or between the staves
        return False
    # a thick or bent staff line leaves runs of a few rows beside its centre; one that touches
    # the rest block joined them into one block many spaces wide, and the bar was not a rest
    # bar (P-091, score D p28 bar 74). Pieces 0.2 sp high or less go before the blocks are read.
    k_ = int(0.2 * sp) + 1
    thin = cv2.morphologyEx(reg.astype(np.uint8), cv2.MORPH_OPEN,
                            cv2.getStructuringElement(cv2.MORPH_RECT, (1, k_))).astype(bool)
    for t in tops:
        y0, y1 = max(0, t - th), min(reg.shape[0], t + int(round(4 * sp)) + th + 1)
        part = thin[y0:y1]
        if not reg[y0:y1].any():
            return False
        n, lab, stats, _ = cv2.connectedComponentsWithStats(part.astype(np.uint8), connectivity=8)
        # pieces of a staff line left by a faint scan (0.2 sp high or less) are not ink
        # here; what is left is one block, and a dot at most
        keep = [j for j in range(1, n) if stats[j, cv2.CC_STAT_HEIGHT] > 0.2 * sp
                and not (stats[j, cv2.CC_STAT_WIDTH] > 4 * sp          # or a long sparse run of
                         and stats[j, cv2.CC_STAT_AREA] < 0.4 * stats[j, cv2.CC_STAT_WIDTH]
                         * stats[j, cv2.CC_STAT_HEIGHT])]               # such pieces joined
        if len(keep) not in (1, 2):
            return False
        k = max(keep, key=lambda j: stats[j, cv2.CC_STAT_AREA])
        w, h, area = (int(stats[k, cv2.CC_STAT_WIDTH]), int(stats[k, cv2.CC_STAT_HEIGHT]),
                      int(stats[k, cv2.CC_STAT_AREA]))
        if not (0.8 * sp <= w <= 2.2 * sp and 0.25 * sp <= h <= REST_BLOCK_MAX_SP * sp
                and area >= 0.85 * w * h):
            return False
        if len(keep) == 2:                     # the dot of a dotted rest: small, right of the block
            j = keep[0] if keep[1] == k else keep[1]
            dx, dy, dw, dh, da = (int(v) for v in stats[j])
            bx = int(stats[k, cv2.CC_STAT_LEFT]) + w
            if not (dw <= 0.6 * sp and dh <= 0.6 * sp and da >= 0.04 * sp * sp
                    and 0 <= dx - bx <= 1.5 * sp):
                return False
    return True


def rest_only_bars(s: Strip, pre_x: int | None, need_end: bool = True, text_ok: bool = False) -> list[bool]:
    """rest_only_bars -> per bar of a line: True when it holds only measure rests on every
    staff (see _only_measure_rests). pre_x: where the music of bar 0 starts (None: bar 0 is
    never judged). [] for a line that is not read: a rest line, no final barline, no staff.
    need_end False: a line that does not end at a barline is read too (a cue only asks which of
    its bars are rests; merge_rest_bars asks for need_end)."""
    ends = s.ends_at_bar or s.courtesy       # a warning sign may follow the last barline
    if s.rest_src is not None or (need_end and not ends) or not s.bars_x:
        return []
    lines = staff_lines(s)
    if not lines or abs(lines[0][0] - s.staff_top) > max(2, int(0.2 * s.sp)):   # (the line centre is off by a pixel)
        return []
    e = int(MERGE_EDGE_SP * s.sp)
    ok = []
    for b, bx in enumerate(s.bars_x):
        if b == 0:
            xa = pre_x
            lo = 0
        else:
            xa = s.bars_x[b - 1] + e
            lo = s.bars_x[b - 1] - int(1.5 * s.sp)
        if xa is None or any(lo <= mx < bx for mx in [*(m for m, _ in s.marks), *s.tempo_x]):
            ok.append(False)
            continue
        ok.append(_only_measure_rests(s, lines, xa, bx - e, text_ok))
    return ok


ONE_BAR_START_SP = 16.0     # a line with no barline is read from here (clef and key are before it)


def _one_bar_rest(s: Strip) -> bool:
    """_one_bar_rest -> True when a line with no barline of its own holds, after its clef and
    key, one filled rest block on each staff and nothing else: one bar of rests."""
    lines = staff_lines(s)
    if not lines or abs(lines[0][0] - s.staff_top) > max(2, int(0.2 * s.sp)):
        return False
    xa = _x0(s) + int(ONE_BAR_START_SP * s.sp)
    xb = staff_end(s) - int(MERGE_EDGE_SP * s.sp)
    return xb - xa > 6 * s.sp and not any(mx >= xa for mx, _ in s.marks) and not any(x >= xa for x in s.tempo_x) \
        and _only_measure_rests(s, lines, xa, xb)


def _runs_of(ok: list[bool], finals: "list[tuple[int, str]]" = ()) -> list[tuple[int, int]]:
    """_runs_of -> [(first, last)] of the runs of MERGE_MIN_BARS or more True values."""
    runs, b = [], 0
    stops = {i for i, _ in finals}
    while b < len(ok):
        if not ok[b]:
            b += 1
            continue
        z = b
        while z + 1 < len(ok) and ok[z + 1] and z not in stops:     # not across a new movement or part
            z += 1
        if z - b + 1 >= MERGE_MIN_BARS:
            runs.append((b, z))
        b = z + 1
    return runs


def rest_bar_runs(s: Strip, pre_x: int | None) -> list[tuple[int, int]]:
    """rest_bar_runs -> [(first bar, last bar)] runs of MERGE_MIN_BARS or more
    bars of a line that hold only measure rests on every staff. pre_x: where
    the music of bar 0 starts (None: bar 0 is never merged)."""
    return _runs_of(rest_only_bars(s, pre_x))


def merge_rest_bars(strips: list[Strip], opts: dict, pre: list | None = None) -> list[Strip]:
    """merge_rest_bars -> the lines with each run of bars that hold only
    measure rests on every staff made one multi-bar rest (an H-bar on each
    staff, the count above the top staff). `rests: keep` leaves the lines
    alone. Never a bar with a note, a mark or a number. A line that is only
    rests has its own treatment (RestRun); lines that cannot be cut are kept."""
    if opts.get("rests", "compress") != "compress":
        return strips
    pre = find_prefixes(strips) if pre is None else pre
    out = []
    for i, s in enumerate(strips):
        pre_x = pre[i][0] if pre[i] is not None else None
        if not s.bars_x and s.rest_src is None and _one_bar_rest(s):
            out.append(dc_replace(s, rest_in=1, rest_out=1))        # a line with no barline: one bar of rests
            continue
        ok = rest_only_bars(s, pre_x)
        runs = _runs_of(ok, s.finals)
        last = len(s.bars_x) - 1
        edge = {}
        lead = next((n for n, v in enumerate(ok) if not v), len(ok))        # rest-only bars at the start
        trail = next((n for n, v in enumerate(reversed(ok)) if not v), len(ok))     # and at the end
        if lead:                             # merged or not (a single bar, or too narrow to save): a rest
            edge["rest_in"] = lead           # at the edge of the line, for the page turn
        if trail:
            edge["rest_out"] = trail
        made = []
        for b0, b1 in reversed(runs):
            s2 = _merge_run(s, b0, b1, pre_x or 0)
            if s2 is not s:                  # made: the run is a rest at the line edge when it starts or ends it
                made.append((b0, b1))
                if b0 == 0:
                    edge["rest_in"] = b1 - b0 + 1
                if b1 == last:
                    edge["rest_out"] = b1 - b0 + 1
            s = s2
        if ok:                               # the bars that are left, each with its bars of rest
            counts, b = [], 0
            while b <= last:
                run = next(((x, z) for x, z in made if x == b), None)
                counts.append(run[1] - run[0] + 1 if run else (1 if ok[b] else 0))
                b = run[1] + 1 if run else b + 1
            edge["rest_counts"] = counts
        if s.finals and made:                # (_merge_run keeps the indices as they came)
            edge["finals"] = [(f - sum(z - x for x, z in made if z <= f), k) for f, k in s.finals]
        out.append(dc_replace(s, **edge) if edge else s)
    return out


def _all_rest_bars(s: Strip) -> int:
    """_all_rest_bars -> the bars of rest a one-staff line holds when it is
    nothing else: a rest line, or a line whose every bar was merged or is a
    rest bar (rest_counts), with no mark, number or title; else 0."""
    if not _single(s):
        return 0
    if s.rest_src is not None:
        return 0 if s.marks or s.tempo_x else int(s.rest_src[2].bars)    # a mark keeps its own line
    if not s.rest_counts or not s.bars_x or not all(c > 0 for c in s.rest_counts):
        return 0
    if any(f < len(s.bars_x) - 1 for f, _ in s.finals):     # a part ends inside the line
        return 0
    if s.courtesy:                       # a rest line would lose the warning sign
        return 0
    if s.marks or s.movement or s.hdr.any() or (s.num_mask is not None and s.num_mask.any()):
        return 0
    return int(sum(s.rest_counts))


def _closes(s: Strip) -> str:
    """"final" or "double" when the last bar of a line ends a movement or a part of one,
    else ""."""
    if s.rest_src is not None:
        return s.rest_src[2].final
    return next((k for f, k in s.finals if f >= len(s.bars_x) - 1), "")


def coalesce_rest_lines(strips: list[Strip], opts: dict) -> list[Strip]:
    """coalesce_rest_lines -> the lines with each run of two or more lines
    that hold only rests made one multi-bar rest line (the bars add up).

    A part with a long rest was printed as several lines "2", "2", "4": one
    line "8" saves lines, and so page turns (score D Bassus, bars 71 to
    74; 0.8.56). One-staff lines only; a movement start (title) or a line
    with a mark or a number ends the run and keeps its own line.
    `rests: keep` leaves the lines alone."""
    if opts.get("rests", "compress") != "compress" or len(strips) < 2:
        return strips
    n = [_all_rest_bars(s) for s in strips]
    if sum(1 for v in n if v) < 2:
        return strips
    pre = find_prefixes(strips)
    out: list[Strip] = []
    i = 0
    while i < len(strips):
        if not n[i]:
            out.append(strips[i])
            i += 1
            continue
        j = i
        while j + 1 < len(strips) and n[j + 1] and not strips[j + 1].movement \
                and not _closes(strips[j]):
            j += 1
        if j == i or (strips[i].hdr.any() and strips[i].rest_src is None):
            out.extend(strips[i:j + 1])
            i = j + 1
            continue
        a = strips[i]
        if a.rest_src is not None:
            src, cw, run0 = a.rest_src
            run = RestRun(sum(n[i:j + 1]), run0.first, run0.movement, run0.header,
                          final=_closes(strips[j]), tempo=list(run0.tempo), timesig=run0.timesig)
        else:
            p = pre[i]
            src, cw = (strips[p[1]], pre[p[1]][0]) if p else (None, 0)
            run = RestRun(sum(n[i:j + 1]), a.bar_no, a.movement, None, final=_closes(strips[j]))
        out.append(make_rest_strip(a, src, cw, run, opts))
        i = j + 1
    return out


def _merge_run(s: Strip, b0: int, b1: int, pre_x: int) -> Strip:
    """_merge_run -> the line with bars b0..b1 (a run found by rest_bar_runs)
    made one measure."""
    sp = s.sp
    e = int(MERGE_EDGE_SP * sp)
    xa = pre_x if b0 == 0 else s.bars_x[b0 - 1] + e
    xb = s.bars_x[b1] - e
    tops = [int(round(ln[0])) for ln in staff_lines(s)]
    block = rest_bar_block(s.img, xa, xb, tops, sp, s.rest_bar)
    if block is None:
        return s
    orig = xb - xa
    w = block.shape[1]
    h = s.img.shape[0]

    def splice(m: np.ndarray | None, fill: np.ndarray | None) -> np.ndarray | None:
        if m is None:
            return None
        return np.concatenate([m[:, :xa], np.zeros((h, w), bool) if fill is None else fill,
                               m[:, xb:]], axis=1)
    delta = w - orig
    img = splice(s.img, block)
    inner = set(range(b0, b1))                    # barlines inside the run go
    bars_x = [x if k < b0 else x + delta for k, x in enumerate(s.bars_x) if k not in inner]
    # the merged bar keeps the number of its first bar
    nums = [n for k, n in enumerate(s.bar_nums) if not (b0 < k <= b1)]
    marks = [(mx if mx < xa else mx + delta, t) for mx, t in s.marks]
    tempo_x = [x if x < xa else x + delta for x in s.tempo_x]
    labels = [(cx if cx < xa else cx + delta, *rest) for cx, *rest in s.rest_labels]
    labels += [(xa + w / 2.0, str(b1 - b0 + 1), t - s.staff_top) for t in tops]     # a count above each staff
    labels.sort()
    return dc_replace(s, img=img, hdr=splice(s.hdr, None), num_mask=splice(s.num_mask, None),
                      bars_x=bars_x, bar_nums=nums, marks=marks, rest_labels=labels,
                      tempo_x=tempo_x)


# =============================================================================
# Cached lines (0.3.0-dev.37, `repage`)
# =============================================================================
# A build keeps the finished lines of each part (after finish_lines: justified,
# indented, labelled) in <item>/lines/<part>.lines. `repage` loads them and
# plans the page breaks again; nothing is analysed or built again. The file is
# a gzip pickle read by a restricted unpickler (numpy arrays and the Strip and
# RestRun classes only). LINES_FORMAT changes with the fields of Strip.
LINES_FORMAT = 1
# Fields added to Strip after the format shipped, with their defaults: a file
# written before the field loads (the lines have none of it); any other
# difference in the fields still means "rebuild the part".
_FIELD_DEFAULTS = {"name_labels": list, "rest_labels": list, "rest_in": int, "rest_out": int, "rest_counts": list,
                   "rest_bar": lambda: "engraved", "courtesy": bool, "cue_labels": list, "cue_todo": list, "cue_boxes": list, "line_sp": float, "finals": list,
                   "tempo_x": list, "heads": bool, "n_staves": int}
_NP_OK = {"_reconstruct", "ndarray", "dtype", "scalar", "_frombuffer"}


class _LinesUnpickler(pickle.Unpickler):
    def find_class(self, module: str, name: str):
        if name in ("Strip", "RestRun") and (module in ("__main__", "partitor", "pt", __name__)
                                             or module.startswith("partitor.")):
            return {"Strip": Strip, "RestRun": RestRun}[name]
        if module.split(".")[0] == "numpy" and name in _NP_OK:
            return super().find_class(module, name)
        if module == "builtins" and name in ("set", "frozenset", "slice", "complex"):
            return super().find_class(module, name)
        raise pickle.UnpicklingError(f"not allowed in a lines file: {module}.{name}")


def lines_path(lines_dir: Path, name: str) -> Path:
    return lines_dir / f"{file_part_name(name)}.lines"


def strip_fields() -> list[str]:
    return sorted(f.name for f in dataclasses.fields(Strip))


def save_lines(path: Path, name: str, dpi: int, meta: dict, opts: dict,
               strips: list[Strip], plan: dict | None = None) -> None:
    """save_lines: write the finished lines of one part (atomic). The source
    image of a rest line is dropped (the line is not drawn again). plan: the
    lines before justify as `partitor plan` needs them (partplan.Source.to_dict).
    A copy holds the fields only: the cached ink profile (`_prof`, set by
    `strips.pitch_terms`) depends on fonts and code and is computed again."""
    slim = [dc_replace(s, rest_src=(None, 0, s.rest_src[2])) if s.rest_src is not None
            else dc_replace(s) for s in strips]
    payload = {"format": LINES_FORMAT, "fields": strip_fields(), "version": VERSION,
               "name": name, "dpi": dpi, "meta": dict(meta),
               "opts": {k: v for k, v in opts.items() if not k.startswith("_")},
               "strips": slim, **({"plan": plan} if plan else {})}
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    with open(tmp, "wb") as raw:
        with gzip.GzipFile(fileobj=raw, mode="wb", compresslevel=3) as f:
            pickle.dump(payload, f, protocol=pickle.HIGHEST_PROTOCOL)
        outfile.sync(raw)                     # on the disk before the rename (0.56.0)
    os.replace(tmp, path)


def load_lines(path: Path) -> dict:
    """load_lines -> the payload of save_lines. Raises ValueError (what is
    wrong) for a missing, damaged or foreign file."""
    if not path.is_file():
        raise ValueError(f"no saved systems ({path.name}): rebuild the part once")
    try:
        with gzip.open(path, "rb") as f:
            raw = f.read()      # the whole stream first: gzip checks its CRC at the end, so a damaged
        #                         file is refused before pickle reads it (pickle did not end on some)
        d = _LinesUnpickler(io.BytesIO(raw)).load()
    except (OSError, EOFError, zlib.error, MemoryError, pickle.UnpicklingError, AttributeError,
            ValueError, ImportError, IndexError, TypeError, KeyError) as e:
        raise ValueError(f"saved systems cannot be read ({path.name}: {e}): rebuild the part")
    cur = strip_fields()
    fields = d.get("fields") if isinstance(d, dict) else None
    missing = [f for f in cur if isinstance(fields, list) and f not in fields]
    if not isinstance(d, dict) or d.get("format") != LINES_FORMAT or not isinstance(fields, list) \
       or any(f not in cur for f in fields) or any(f not in _FIELD_DEFAULTS for f in missing):
        raise ValueError(f"saved systems are from another partitor ({d.get('version', '?') if isinstance(d, dict) else '?'} "
                         f"{path.name}): rebuild the part")
    for s in d.get("strips", []):                  # a file from before the field: the default
        s.__dict__.pop("_prof", None)              # files of earlier releases hold a profile cache
        for f in missing:
            s.__dict__.setdefault(f, _FIELD_DEFAULTS[f]())
    return d


def count_bad_turns(turns_: list[dict], opts: dict) -> int:
    """Turns where the player is playing (turns=rest), or where no section
    starts and no rest stands (turns=any)."""
    if opts.get("turns", "any") == "rest":
        return sum(1 for t in turns_ if not t["resting"] and not t.get("movement"))
    return sum(1 for t in turns_ if not t["ok"])


def turn_where(t: dict) -> str:
    """turn_where -> where a page turn is, as the player reads it: "page 26/30, before bar 45".
    The page is the printed number; the PDF page when a saved turn has none."""
    page = t.get("page") or f"(PDF page {t['pdf_page']})"
    if t.get("next_bar") is not None:
        return f"page {page}, before bar {t['next_bar']}"
    if t.get("bar") is not None:
        return f"page {page}, after bar {t['bar']}"
    return f"page {page}"


def turn_text(t: dict) -> str:
    """One page turn as a line for the report."""
    why = (f"rest {t['rest']} bars" if t["resting"] else
           "movement start, no rest: check that it is not attacca" if t.get("movement") else
           "section start (player may be playing)" if t["ok"] else "PLAYING")
    return f"{turn_where(t)}  {why}" + \
        ("  [manual break]" if t["manual"] else "")
