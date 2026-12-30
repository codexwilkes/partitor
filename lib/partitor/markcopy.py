# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Nathan Wilkes
"""Marks that every part prints: rehearsal letters and tempo marks, in the lines and the rests."""
from __future__ import annotations

import contextlib
from dataclasses import replace as dc_replace

import cv2
import numpy as np

from .clef import REST_GLYPHS, _clef_template
from .config import D_HEADER, OWN_HEADER_BASE
from .console import _warn
from .model import PageResult, RestRun, Strip
from .strips import MarkInk, mark_ink, owner_boxes, stamp_mark, text_ink


def system_tempo(res: PageResult, srec: dict, stored: dict, marks: list) -> list:
    """system_tempo -> [(mark, MarkInk)] of the tempo marks of an analysed system. A detected
    mark that the operator removed leaves the system header too (the parts that print their
    own staff keep it)."""
    st_top = min((res.staves[i] for i in srec["staves"]), key=lambda s: s.top)
    gsys, sp = st_top.system, st_top.sp or res.sp
    kept = [m["box"] for m in marks if m["box"]]
    for t in stored.get("tempo") or []:
        if t.get("box") and t["box"] not in kept:
            ink = mark_ink(res, gsys, st_top.idx, t["box"], sp)
            if ink is not None:
                x0, y0 = ink.x, max(0, int(t["box"][1] - sp))
                blk = res.owner[y0:int(t["box"][3] + sp), x0:x0 + ink.mask.shape[1]]
                blk[blk == OWN_HEADER_BASE + gsys] = D_HEADER
    out = []
    for m in marks:
        if m["box"] is None:
            out.append((m, MarkInk(text_ink(m["text"], sp), -1)))
            continue
        ink = mark_ink(res, gsys, st_top.idx, m["box"], sp)
        if ink is None:
            _warn(f"tempo:  {srec['id']}  \"{m['text']}\": no ink found, not copied")
        else:
            out.append((m, ink))
    return out


TWIN_MIN_W_SP, TWIN_MAX_H_SP = 4.0, 4.0    # a text of the header: at least this wide, at most this high (sp)
TWIN_ABOVE_SP, TWIN_SIDE_SP = 10.0, 3.0    # where the part's own copy is looked for (sp)
TWIN_SCORE = 0.8                           # normalised correlation of the two printings


def header_twins(res: PageResult, srec: dict, idx: list, gsys: int) -> list:
    """header_twins -> [(row, column, mask)] of the texts of the system header that the staff
    of the part prints above itself too (a movement title over a lower staff)."""
    sts = [res.staves[i] for i in srec["staves"]]
    top = min((res.staves[i] for i in idx), key=lambda s: s.top)
    if top.top <= min(s.top for s in sts):
        return []
    head = res.owner == OWN_HEADER_BASE + gsys
    if not head.any():
        return []
    sp = top.sp or res.sp
    k = np.ones((max(1, int(0.2 * sp)), int(1.5 * sp) | 1), np.uint8)
    n, lab, stats, _ = cv2.connectedComponentsWithStats(cv2.dilate(head.astype(np.uint8), k), connectivity=8)
    r0, r1 = max(0, int(top.top - TWIN_ABOVE_SP * sp)), int(top.top)
    out = []
    for j in range(1, n):
        x, y, w, h = (int(v) for v in stats[j][:4])
        sel = head[y:y + h, x:x + w] & (lab[y:y + h, x:x + w] == j)
        ys, xs = np.nonzero(sel)
        if not ys.size:
            continue
        mask = sel[ys.min():ys.max() + 1, xs.min():xs.max() + 1]
        my, mx = y + int(ys.min()), x + int(xs.min())
        mh, mw = mask.shape
        if mw < TWIN_MIN_W_SP * sp or mh > TWIN_MAX_H_SP * sp:
            continue
        c0 = max(0, int(mx - TWIN_SIDE_SP * sp))
        own = np.isin(res.owner[r0:r1, c0:int(mx + mw + TWIN_SIDE_SP * sp)], idx)
        if own.shape[0] < mh or own.shape[1] < mw or not own.any():
            continue
        score = cv2.matchTemplate(own.astype(np.float32), mask.astype(np.float32), cv2.TM_CCOEFF_NORMED)
        if float(score.max()) >= TWIN_SCORE:
            out.append((my, mx, mask))
    return out


@contextlib.contextmanager
def own_copy_only(res: PageResult, srec: dict, idx: list, gsys: int, inks: list):
    """own_copy_only: while the line of a part is cut, a mark or a text that stands in the system
    header and above the part's own staff too is taken out of the header: the part prints it once."""
    owner_boxes(res.owner)          # the boxes of the page are kept for every part: made with the header whole
    head = OWN_HEADER_BASE + gsys
    taken = []
    for m, ink in inks:
        if ink.header > 0.5 and any(srec["staves"][j] in idx for j in m["own"] if j < len(srec["staves"])):
            h, w = ink.mask.shape
            blk = res.owner[ink.y:ink.y + h, ink.x:ink.x + w]
            sel = ink.mask & (blk == head)
            blk[sel] = D_HEADER
            taken.append((blk, sel))
    for y, x, mask in header_twins(res, srec, idx, gsys):
        blk = res.owner[y:y + mask.shape[0], x:x + mask.shape[1]]
        sel = mask & (blk == head)
        blk[sel] = D_HEADER
        taken.append((blk, sel))
    try:
        yield
    finally:
        for blk, sel in taken:
            blk[sel] = head


def copy_tempo(stp: Strip, res: PageResult, srec: dict, idx: list, gsys: int, inks: list) -> Strip:
    """copy_tempo -> the line with the tempo marks its staves do not print themselves; every
    marked bar is noted (tempo_x), so that no rest runs past it."""
    if not inks:
        return stp
    x0 = min(res.staves[i].x0 for i in idx)
    shift = stp.staff_x0 - x0
    edges = [x0] + res.barlines.get(gsys, [])
    own = {i for j, i in enumerate(srec["staves"]) if i in idx}
    at = []
    for m, ink in inks:
        if not 0 <= m["bar"] < len(edges):
            continue
        x = max(0, (edges[m["bar"]] if ink.x < 0 else ink.x) + shift)
        at.append(max(0, edges[m["bar"]] + shift))
        lower = any(srec["staves"][j] in own for j in m["own"] if j < len(srec["staves"]))
        if not (lower or ink.held_by(idx)):
            stp = stamp_mark(stp, x, ink.mask)
    return dc_replace(stp, tempo_x=at)


SIG_MIN_H_SP, SIG_MAX_H_SP = 1.2, 4.6      # a time signature: this high (sp) ...
SIG_MIN_W_SP, SIG_MAX_W_SP = 0.5, 4.0      # ... and this wide
SIG_GAP_SP, SIG_REACH_SP = 0.3, 6.0        # it stands right of the barline: from, up to (sp)
SIG_DOUBLE_SP = 0.8   # the strokes of a double barline are nearer to each other than this
SIG_STEM_SP, SIG_STEM_EDGE_SP = 2.2, 0.2   # a stroke this long at the left or right edge: a note with its stem
SIG_BEFORE_SP = 1.3   # ... and a stroke this long between the barline and the glyph: a stem too
SIG_SAME = 0.45       # the glyphs of two staves are one sign: their ink covers each other this far (Dice)
SIG_REST = 0.6        # ... and a glyph that covers a rest of the music font this far is a rest
SIG_CELL = 16         # ... compared at this many pixels a staff space


def _sig_zone(res: PageResult, idx: int, edge: int):
    """_sig_zone -> (ink of the staff `idx`, its ink without the staff lines, last column of the barline
    at `edge`, sp): the staff height only, top line to bottom line; None: no such staff on the page."""
    st = res.staves[idx]
    sp = st.sp or res.sp
    own = res.owner[int(round(st.top)):int(round(st.bottom)) + 1] == idx
    if own.shape[0] < 3:
        return None
    # the vertical strokes of the barline (a double one has two, less than SIG_DOUBLE_SP apart): walk
    # right over them, but not over the stem of a note or the bowls of a 6 over an 8 (not in one piece)
    full = own.sum(0) >= 0.8 * own.shape[0]
    end = edge
    for xx in range(max(0, edge - int(0.5 * sp)), min(own.shape[1], int(edge + 1.5 * sp))):
        if full[xx] and (end == edge or xx < end + SIG_DOUBLE_SP * sp) \
                and _longest_run(own[:, xx:xx + 1], True) >= 0.6 * own.shape[0]:
            end = xx + 1
    k = max(1, int(0.2 * sp))
    lines = cv2.morphologyEx(own.astype(np.uint8), cv2.MORPH_OPEN,
                             np.ones((1, max(3, int(3 * sp))), np.uint8)) > 0
    ink = own & ~cv2.dilate(lines.astype(np.uint8), np.ones((2 * k + 1, 1), np.uint8)).astype(bool)
    return own, ink, end, sp


def _longest_run(own: np.ndarray, whole: bool = False) -> int:
    """_longest_run -> the length in pixels of the longest vertical stroke in the picture; without `whole`, one
    that goes from the top line to the bottom line does not count."""
    best = 0
    for col in own.T:
        if not whole and col.mean() >= 0.95:                       # top line to bottom line: a barline or a clef, no stem
            continue
        run = 0
        for v in col:
            run = run + 1 if v else 0
            best = max(best, run)
    return best


def _has_stem(own: np.ndarray, x0: int, x1: int, sp: float, reach: float = SIG_STEM_EDGE_SP) -> bool:
    """_has_stem -> True when a vertical stroke of SIG_STEM_SP stands at the left or right edge of the
    glyph in the columns x0 to x1 (staff lines included): a note. reach: how far from the edge (sp). The
    stroke of a cut C, or of a 1 below a 3, is in the middle."""
    edge = max(1, int(reach * sp))
    return max(_longest_run(own[:, x0:min(x1, x0 + edge)]),
               _longest_run(own[:, max(x0, x1 - edge):x1])) >= int(SIG_STEM_SP * sp)


def _rest_likeness(own: np.ndarray, ink: np.ndarray, box: tuple, sp: float) -> float:
    """_rest_likeness -> 0.0 to 1.0: how far the glyph in box (x0, y0, x1, y1) and a quarter, eighth or
    16th rest cover each other (Dice). The rows of the staff lines (in own, not in ink) are not compared."""
    pad = int(0.6 * sp)
    x0, y0, x1, y1 = max(0, box[0] - pad), max(0, box[1] - pad), box[2] + pad, box[3] + pad
    f = SIG_CELL / sp
    size = (max(1, int((min(x1, ink.shape[1]) - x0) * f)), max(1, int((min(y1, ink.shape[0]) - y0) * f)))
    small = lambda m: cv2.resize(m[y0:y1, x0:x1].astype(np.float32), size, interpolation=cv2.INTER_AREA) > 0.5     # noqa: E731
    glyph, free = small(ink), ~small((own & ~ink).mean(axis=1, keepdims=True).repeat(own.shape[1], 1) > 0.5)
    glyph &= free
    best = 0.0
    for kind in REST_GLYPHS:
        got = _clef_template(kind, float(SIG_CELL), 1.0)
        if got is None:                          # no music font: no comparison
            return 0.0
        tpl = got[0]
        h, w = tpl.shape
        for y in range(0, glyph.shape[0] - h + 1):
            for x in range(0, glyph.shape[1] - w + 1):
                there = tpl & free[y:y + h, x:x + w]
                both = int((there & glyph[y:y + h, x:x + w]).sum())
                best = max(best, 2.0 * both / max(1, int(there.sum() + glyph.sum())))
    return best


def _same_sign(a: np.ndarray, b: np.ndarray, x0: int, x1: int) -> float:
    """_same_sign -> 0.0 to 1.0: how far the picture b shows the glyph of a (columns x0 to x1) at the same
    place, up to half a staff space to a side and a little up or down (Dice)."""
    glyph, best = a[:, x0:x1], 0.0
    for s in range(-SIG_CELL // 2, SIG_CELL // 2 + 1):
        if x0 + s < 0 or x1 + s > b.shape[1]:
            continue
        for v in range(-6, 7, 2):
            other = np.roll(b[:, x0 + s:x1 + s], v, 0)
            best = max(best, 2.0 * float((glyph & other).sum()) / max(1, int(glyph.sum() + other.sum())))
    return best


def on_the_other_staves(res: PageResult, idx: int, system: list, gsys: int, bar: int, x0: int, x1: int) -> bool:
    """on_the_other_staves -> True when at least half of the other staves of the system show the glyph of
    the staff `idx` (columns x0 to x1) at the same distance from the barline that starts bar `bar`, and
    none of them has a stem there instead. A time signature stands on every staff; a note or a rest does
    not. A system of one staff: True."""
    others = [i for i in system if i != idx]
    if not others:
        return True
    edge = int(res.barlines[gsys][bar - 1])

    def picture(i: int):
        got = _sig_zone(res, i, edge)
        if got is None:
            return None
        own, ink, end, sp = got
        cut = ink[:, end:end + int((SIG_REACH_SP + SIG_MAX_W_SP) * sp)].astype(np.float32)
        size = (max(1, int(round(cut.shape[1] * SIG_CELL / sp))), 4 * SIG_CELL)
        return cv2.resize(cut, size, interpolation=cv2.INTER_AREA) > 0.4, own, end, sp

    mine, own, end, sp = picture(idx)
    at = ((x0 - end) / sp, (x1 - end) / sp)          # the glyph, in staff spaces from the barline
    a, b = max(0, int(at[0] * SIG_CELL) - 1), int(at[1] * SIG_CELL) + 2
    same = 0
    for i in others:
        got = picture(i)
        if got is None:
            continue
        if _same_sign(mine, got[0], a, b) >= SIG_SAME:
            same += 1
        elif _has_stem(got[1], got[2] + int(at[0] * got[3]), got[2] + int(at[1] * got[3]), got[3],
                       0.35 * (at[1] - at[0])):
            return False                             # a note stands there on the other staff
    return 2 * same >= len(others)


def timesig_ink(res: PageResult, idx: int, gsys: int, bar: int, system: list = ()):
    """timesig_ink -> (mask, sp) of the ink that the staff `idx` prints right after the barline
    that starts bar `bar` of the system (the time signature of a new section), or None. The
    mask is the staff height (top line to bottom line) and has the staff lines in it. system: the
    staves of the system; at least half of the others must show the same sign (on_the_other_staves)."""
    edges = [min(s.x0 for s in res.staves if s.system == gsys)] + res.barlines.get(gsys, [])
    if not 0 < bar < len(edges):
        return None
    zone = _sig_zone(res, idx, int(edges[bar]))
    if zone is None:
        return None
    own, ink, end, sp = zone
    a0 = end + max(2, int(SIG_GAP_SP * sp))
    a1 = min(own.shape[1], end + int(SIG_REACH_SP * sp))
    if a1 <= a0:
        return None
    ink[:, :a0] = False
    ink[:, a1:] = False
    n, lab, stats, _ = cv2.connectedComponentsWithStats(ink.astype(np.uint8), connectivity=8)
    keep = [j for j in range(1, n) if stats[j][3] >= 0.2 * sp and stats[j][2] >= 0.2 * sp]
    keep.sort(key=lambda j: int(stats[j][0]))

    def sign(js: list) -> list:                      # the pieces of the first sign of js: they nearly touch
        out = js[:1]                                 # (the staff lines cut a C in pieces)
        for j in js[1:]:
            if stats[j][0] < max(stats[i][0] + stats[i][2] for i in out) + 0.4 * sp:
                out.append(j)
        return out
    first = sign(keep)
    mid = own.shape[0] / 2
    if first and max(stats[j][0] + stats[j][2] for j in first) - stats[first[0]][0] <= 0.6 * sp \
            and all(mid - 1.1 * sp <= stats[j][1] and stats[j][1] + stats[j][3] <= mid + 1.1 * sp for j in first):
        keep = [j for j in keep if j not in first]   # the dots of a repeat sign: in the two middle spaces
        first = sign(keep)
    if not keep:
        return None
    group = [keep[0]]                                # the glyph: pieces that touch or nearly
    edge = int(stats[keep[0]][0] + stats[keep[0]][2])
    rest_ = []
    for j in keep[1:]:
        if not rest_ and int(stats[j][0]) <= edge + int(1.2 * sp):
            group.append(j)
            edge = max(edge, int(stats[j][0] + stats[j][2]))
        else:
            rest_.append(j)
    xs0 = min(int(stats[j][0]) for j in group)
    xs1 = max(int(stats[j][0] + stats[j][2]) for j in group)
    ys0 = min(int(stats[j][1]) for j in group)
    ys1 = max(int(stats[j][1] + stats[j][3]) for j in group)
    w, h = xs1 - xs0, ys1 - ys0
    if not (SIG_MIN_H_SP * sp <= h <= SIG_MAX_H_SP * sp and SIG_MIN_W_SP * sp <= w <= SIG_MAX_W_SP * sp):
        return None
    if abs((ys0 + ys1) / 2 - mid) > 0.8 * sp:      # centred on the middle line
        return None
    if any(stats[j][3] >= 0.5 * sp and int(stats[j][0]) < xs1 + int(3 * sp) for j in rest_):
        return None                                  # more ink follows closely: notes, not a signature
    if _longest_run(own[:, min(xs0, end + max(2, int(0.1 * sp))):xs0]) >= SIG_BEFORE_SP * sp:
        return None                                  # a stem stands before it: a rest or a note, not a signature
    if _has_stem(own, xs0, xs1, sp) or not on_the_other_staves(res, idx, list(system), gsys, bar, xs0, xs1):
        return None
    box = (xs0, min(int(stats[j][1]) for j in first), max(int(stats[j][0] + stats[j][2]) for j in first),
           max(int(stats[j][1] + stats[j][3]) for j in first))
    if _rest_likeness(own, ink, box, sp) >= SIG_REST:                        # the rest of a tutti
        return None
    return own[:, max(0, xs0 - 1):xs1 + 1].copy(), sp


def timesig_runs(res, idx: list, gsys: int, cuts_at: list, system: list = ()) -> dict:
    """timesig_runs -> {bar index: (mask, sp)} of the time signature at the start of each section that
    cuts_at opens, read on the first staff of idx (a part's staves in the system). A part with no staff
    in the system (idx empty) reads the staves of `system`, top down, until one shows it."""
    staves = list(idx) or list(system)
    if res is None or not staves:
        return {}
    out = {}
    for b, _k in cuts_at:
        sg = next((s for s in (timesig_ink(res, i, gsys, b + 1, system) for i in (staves[:1] if idx else staves))
                   if s is not None), None)
        if sg is not None:
            out[b + 1] = sg
    return out


def rest_runs(bars: int, first: int | None, movement: bool, header: tuple | None,
              marks: list, nums: list, cuts_at: list = (), closes: str = "",
              tempo: list = (), marked: "set | None" = None, sigs: "dict | None" = None) -> list[RestRun]:
    """rest_runs -> the rest of a part in a system without its staff: one
    run, cut before each bar with a rehearsal letter, which that run carries.
    marks: [[bar index, letter]] of the system; nums: its bar numbers.
    cuts_at: [(bar index, "final" or "double")] inside the system (section_cuts): cut after
    each, and a movement starts after a final one (with marked, the bars with a tempo mark:
    only before such a bar); closes: the kind for the last bar.
    tempo: [(bar index, image)] of the tempo marks to copy: cut at each, as for a letter."""
    at = {int(i): str(t) for i, t in marks if 0 <= int(i) < bars}
    end_at = {int(i) + 1: k for i, k in cuts_at if 0 <= int(i) < bars - 1}
    copies: dict = {}
    for i, mask in tempo:
        if 0 <= i < bars:
            copies.setdefault(i, []).append(mask)
    cuts = sorted({0, *at, *end_at, *copies})
    out = []
    for i, end in zip(cuts, [*cuts[1:], bars]):
        n = first if i == 0 else (int(nums[i]) if i < len(nums) else
                                  None if first is None else first + i)
        out.append(RestRun(end - i, n, movement and i == 0 or end_at.get(i) == "final" and (marked is None or i in marked),
                           header if i == 0 else None, at.get(i),
                           final=closes if end == bars else end_at.get(end, ""),
                           tempo=copies.get(i, []), timesig=(sigs or {}).get(i)))
    return out


def late_marks(systems: list[dict], marks_of: dict, span: dict) -> dict:
    """late_marks -> {system id: [(letter, map of the system before)]} for
    each letter on a bar that the system before shares with it (a bar cut by
    the line break): a part without a staff there rests past that bar only in
    this system, so the letter stands at its start."""
    out: dict[str, list[tuple[str, list]]] = {}
    for a, b in zip(systems, systems[1:]):
        n = span.get(a["id"], 0)
        for i, t in marks_of.get(a["id"]) or []:
            if 0 < n <= int(i):
                out.setdefault(b["id"], []).append((str(t), list(a.get("map") or [])))
    return out
