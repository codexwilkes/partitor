# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Nathan Wilkes
"""Marks that every part prints: rehearsal letters and tempo marks, in the lines and the rests."""
from __future__ import annotations

import contextlib
from dataclasses import replace as dc_replace

import cv2
import numpy as np

from .config import D_HEADER, OWN_HEADER_BASE
from .console import _warn
from .model import PageResult, RestRun, Strip
from .strips import MarkInk, mark_ink, stamp_mark, text_ink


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


def rest_runs(bars: int, first: int | None, movement: bool, header: tuple | None,
              marks: list, nums: list, cuts_at: list = (), closes: str = "",
              tempo: list = (), marked: "set | None" = None) -> list[RestRun]:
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
                           tempo=copies.get(i, [])))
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
