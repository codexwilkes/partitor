# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Nathan Wilkes
"""Clef signature, notehead steps and ambitus maths."""
from __future__ import annotations

import copy
import re

from .config import OWN_NONE, SKIP_KEY
from .ledgerlines import NOTE_STEP_HI, NOTE_STEP_LO, _joined_head, _ledgers_there, _two_strokes
from .mapping import CONTINUO_RE
from .model import Staff
from .typography import _font


# =============================================================================
# Clef signature
# =============================================================================
def clef_features(owner: np.ndarray, line_px: np.ndarray, st: Staff,
                  idx: int, sp: float, thick: int) -> tuple[float, float, float] | None:
    """clef_features -> (top, bottom, has_bar) of the clef blob: top
    relative to the top line, bottom relative to the bottom line, in
    staff spaces (negative = above); has_bar 1.0 when a column in the left
    part covers 80% of the blob height (C clef), else 0.0. None if no
    blob.

    The staff's own ink without staff lines, in the first 3.5 sp; barline
    columns (vertical cover >= 85% of the staff height) are removed; a
    vertical closing rejoins pieces cut by line removal; the largest blob
    is the clef."""
    import cv2
    import numpy as np
    x0 = max(0, int(st.x0 - 0.2 * sp))
    x1 = int(st.x0 + 3.5 * sp)
    y0 = max(0, int(st.top - 3 * sp))
    y1 = int(st.bottom + 3 * sp)
    blk = ((owner[y0:y1, x0:x1] == idx) & ~line_px[y0:y1, x0:x1]).astype(np.uint8)
    if blk.sum() < 0.5 * sp * sp:
        return None
    r0, r1 = int(st.top - y0), int(st.bottom - y0)
    cover = blk[r0:r1 + 1].sum(axis=0) / max(1, r1 - r0 + 1)
    bar = cover >= 0.85
    bar[int(st.x0 + 0.5 * sp) - x0:] = False      # barline only at the start
    blk[:, bar] = 0
    k = cv2.getStructuringElement(cv2.MORPH_RECT, (1, 2 * thick + 3))
    blk = cv2.morphologyEx(blk, cv2.MORPH_CLOSE, k)
    n, lab, stt, _ = cv2.connectedComponentsWithStats(blk, connectivity=8)
    if n <= 1:
        return None
    c = 1 + int(np.argmax(stt[1:, cv2.CC_STAT_AREA]))
    x, y, cw, ch, area = stt[c]
    if area < 0.5 * sp * sp or ch < 2.0 * sp:
        return None
    top = (y + y0 - st.top) / sp
    bot = (y + ch - 1 + y0 - st.bottom) / sp
    sub = lab[y:y + ch, x:x + cw] == c
    colcov = sub.sum(axis=0) / ch                 # tall bar in the left part?
    has_bar = bool((colcov[: max(1, int(0.45 * cw))] >= 0.8).any())
    return top, bot, (1.0 if has_bar else 0.0)


CLEF_GLYPHS = {"G": 0xE050, "C": 0xE05C, "F": 0xE062}   # SMuFL gClef, cClef, fClef
# clef and line (1 = bottom line) that scores use: G2 treble, G1 French
# violin; C1 soprano, C2 mezzo, C3 alto, C4 tenor, C5 baritone; F3
# baritone, F4 bass, F5 sub-bass (operator request 2026-10-24)
CLEF_CANDIDATES = [("G", 2), ("G", 1), ("C", 1), ("C", 2), ("C", 3), ("C", 4), ("C", 5),
                   ("F", 3), ("F", 4), ("F", 5)]
CLEF_NAMES = frozenset({f"{k}{n}" for k, n in CLEF_CANDIDATES} | {"G8"})   # the clefs a staff can have
_CLEF_TPL: dict = {}
_TPL_DOC: dict = {}         # "doc" -> one kept PDF document: the music font is read once
CLEF_MIN_NCC = 0.55         # score C (scan): right reads 0.66-0.98
CLEF_COMMON = {"G2", "G8", "C1", "C3", "C4", "F4"}
CLEF_RARE_LEAD = 0.05       # a rare clef (G1, C2, C5, F3, F5) must lead the best common one
CLEF_LAST: dict = {}        # idx -> (label, score, margin) of the last page (diagnosis)
CLEF_BAR_SPAN = 0.97        # a barline that ends at the staff: ink share of its half window


def _clef_template(kind: str, sp: float, scale: float) -> tuple[np.ndarray, int] | None:
    """_clef_template -> (bool glyph, row of its reference line) from
    Bravura at staff space sp (SMuFL: em = 4 sp, the glyph's baseline is
    the clef's line); None without the font."""
    import numpy as np
    import pymupdf
    key = (kind, round(sp * scale, 1))
    if key in _CLEF_TPL:
        return _CLEF_TPL[key]
    _, file, _ = _font("music")
    if not file:
        _CLEF_TPL[key] = None
        return None
    fs = 4.0 * sp * scale                      # px at 72 dpi = pt
    # one document for all templates: a new document read the width of every
    # character of the font again for each template (about 0.2 s each)
    if "doc" not in _TPL_DOC:
        _TPL_DOC["doc"] = pymupdf.open()
    doc = _TPL_DOC["doc"]
    page = doc.new_page(width=fs * 2, height=fs * 3)
    try:
        base = fs * 1.6
        page.insert_text((fs * 0.2, base), chr(CLEF_GLYPHS[kind]), fontsize=fs,
                         fontname="pt-music", fontfile=file)
        pix = page.get_pixmap(dpi=72, colorspace=pymupdf.csGRAY)
    finally:
        doc.delete_page(page.number)
    g = np.frombuffer(pix.samples, np.uint8).reshape(pix.h, pix.w)
    m = g < 128
    rows, cols = np.flatnonzero(m.any(axis=1)), np.flatnonzero(m.any(axis=0))
    if not rows.size:
        _CLEF_TPL[key] = None
        return None
    tpl = m[rows[0]:rows[-1] + 1, cols[0]:cols[-1] + 1]
    _CLEF_TPL[key] = (tpl, int(round(base)) - rows[0])
    return _CLEF_TPL[key]


def clef_blob(owner: np.ndarray, line_px: np.ndarray, st: Staff, idx: int, sp: float,
              thick: int) -> dict | None:
    """clef_blob -> the clef's ink at the staff start (first 3.3 sp; a
    barline or bracket at the start removed; gaps from line removal
    closed): main (largest blob), dots (small pieces right of its centre,
    inside the staff: an F clef's dots), raw (main and dots with the staff
    lines kept, for the comparison with glyphs), x0, y0 (page position of
    the masks). None when there is no clef-sized blob."""
    import cv2
    import numpy as np
    # from 0.25 sp after the staff start: the system barline and bracket
    # stand there, a clef never
    x0 = max(0, int(st.x0 + 0.25 * sp))
    x1 = int(st.x0 + 3.4 * sp)
    y0 = max(0, int(st.top - 3 * sp))
    y1 = int(st.bottom + 3 * sp)
    blk = ((owner[y0:y1, x0:x1] == idx) & ~line_px[y0:y1, x0:x1]).astype(np.uint8)
    # barline or bracket: ink through the whole window height (3 sp above
    # to 3 sp below the staff); a clef never. Its bars matched a C clef
    # (score B p2: G2 read as C3)
    anyink = owner[y0:y1, x0:x1] != OWN_NONE
    r0, r1 = int(st.top - y0), int(st.bottom - y0)
    full = anyink.mean(axis=0) >= 0.9
    # a barline or bracket that ends at this staff (bottom staff of a bracket or of the
    # system): ink from the window top to the bottom line, or from the top line to the
    # window bottom. A clef starts about 2.3 sp above the staff at most, so it covers
    # at most 0.9 of the upper span (score with a bracket: the barline beside an F clef
    # read as G2 and C3)
    full |= anyink[:r1 + 1].mean(axis=0) >= CLEF_BAR_SPAN
    full |= anyink[r0:].mean(axis=0) >= CLEF_BAR_SPAN
    if full.any():
        full = cv2.dilate(full.astype(np.uint8)[None, :],
                          np.ones((1, 2 * thick + 1), np.uint8))[0] > 0
        blk[:, full] = 0
    if blk.sum() < 0.5 * sp * sp:
        return None
    k =cv2.getStructuringElement(cv2.MORPH_RECT, (1, 2 * thick + 3))
    blk = cv2.morphologyEx(blk, cv2.MORPH_CLOSE, k)
    n, lab, stt, _ = cv2.connectedComponentsWithStats(blk, connectivity=8)
    if n <= 1:
        return None
    c = 1 + int(np.argmax(stt[1:, cv2.CC_STAT_AREA]))
    bx, by, bw, bh, area = stt[c]
    if area < 0.5 * sp * sp or bh < 2.0 * sp:
        return None
    dots = []
    for j in range(1, n):
        x, y, w, h, a = stt[j]
        cx, cy = x + w / 2, y + h / 2
        if j != c and 0.02 * sp * sp <= a <= 0.6 * sp * sp and bx + bw / 2 < cx <= bx + bw + 0.9 * sp \
           and r0 - 0.3 * sp <= cy <= r1 + 0.3 * sp and max(w, h) <= 1.4 * sp:
            dots.append(j)
    keep = np.zeros(n, bool)
    keep[[c] + dots] = True
    mask = keep[lab]
    own = owner[y0:y1, x0:x1] == idx
    if full.any():
        own[:, full] = False
    raw = own.copy()
    raw[:, ~mask.any(axis=0)] = False
    near = cv2.dilate(mask.astype(np.uint8), np.ones((int(sp) | 1, int(sp) | 1), np.uint8)) > 0
    raw &= near
    mm = (lab == c)[by:by + bh, bx:bx + bw]
    sym = float((mm & mm[::-1]).sum()) / max(1, int((mm | mm[::-1]).sum()))
    # a C clef's bars: columns in its left part covering most of its height
    colcov = mm.sum(axis=0) / max(1, bh)
    barcov = float(colcov[:max(1, int(0.45 * bw))].max())
    return {"main": lab == c, "box": (bx, by, bw, bh), "dots": [stt[j] for j in dots],
            "raw": raw, "x0": x0, "y0": y0, "sym": sym, "barcov": barcov}


# ── Ambitus (DESIGN.md §4.3 item 13): noteheads per staff ───────────────────
# staff step 0 = bottom line, 1 = the space above it, ...; diatonic number
# of the bottom line per clef (C0 = 0, 7 per octave). Names are the pitch on
# the staff: G8 has the bottom line of G2 (E4); no clef transposes.
CLEF_BOTTOM = {"G2": 30, "G8": 30, "G1": 32, "C1": 28, "C2": 26, "C3": 24, "C4": 22,
               "C5": 20, "F3": 20, "F4": 18, "F5": 16}
NOTE_NAMES = "CDEFGAB"


def pitch_name(d: int) -> str:
    """pitch_name 30 -> 'E4' (diatonic number, scientific pitch)."""
    return f"{NOTE_NAMES[d % 7]}{d // 7}"


ACC_MARK = {0: "", 1: "#", -1: "b"}
ACC_GLYPH = {1: "\ue262", -1: "\ue260"}      # SMuFL accidentalSharp, accidentalFlat


def parse_pitch(name: str) -> tuple[int, int]:
    """parse_pitch 'F#3' -> (diatonic number, alteration +1 / 0 / -1).
    Accepts # and b (or the symbols); ValueError on a bad name."""
    m = re.fullmatch(r"([A-Ga-g])([#b\u266f\u266d]?)(-?\d)", name.strip())
    if not m:
        raise ValueError(f"not a note: {name!r} (letter, optional # or b, octave; "
                         "e.g. C4, F#3, Bb2)")
    alt = {"#": 1, "\u266f": 1, "b": -1, "\u266d": -1}.get(m.group(2), 0)
    return int(m.group(3)) * 7 + NOTE_NAMES.index(m.group(1).upper()), alt


def pitch_num(name: str) -> int:
    """pitch_num 'E4' -> 30; 'F#3' -> 24 (the staff position; the
    accidental is dropped, see parse_pitch). ValueError on a bad name."""
    return parse_pitch(name)[0]


def pitch_str(d: int, alt: int = 0) -> str:
    """pitch_str 24, 1 -> 'F#3'."""
    return pitch_name(d)[0] + ACC_MARK[alt] + pitch_name(d)[1:]


def order_pitches(a: tuple[int, int], b: tuple[int, int]) -> tuple[tuple[int, int], tuple[int, int]]:
    """order_pitches -> (lower, higher); equal staff positions: flat < natural < sharp."""
    return (a, b) if a <= b else (b, a)


AMBITUS_FROM = ("auto", "on", "operator", "off")


def part_clef_steps(data: dict, part: str) -> tuple[str | None, list[int]]:
    """part_clef_steps -> (first clef of the part, diatonic numbers of its
    lowest and highest noteheads per staff) from the systems' maps.
    Clefs are smoothed along the part (a misread clef shifts every note):
    a clef unlike both neighbouring systems of the part, which agree (at
    either end: unlike the next three, which agree), takes theirs. A clef is
    never changed to G8: the clef is the one read from the score. Real clef
    changes last. A place the operator struck out (not a note) does not
    count: the staff's end is its next candidate (_staff_ends)."""
    clef = next((c for c, _, _, _ in part_clef_seq(data, part) if c in CLEF_BOTTOM), None)
    nums = []
    for c, _, _, lo, hi in _staff_ends(data, part):
        nums += [CLEF_BOTTOM[c] + int(p[0]) for p in (lo, hi) if p]
    return clef, nums


def part_clef_seq(data: dict, part: str) -> list[list]:
    """part_clef_seq -> [[clef (smoothed), steps, system id, staff], ...]
    of a part in score order (see part_clef_steps)."""
    seq = []
    for e in data.get("systems") or []:
        steps = e.get("steps") or []
        clefs = e.get("clefs") or []
        for k, x in enumerate(e.get("map") or []):
            if x == part:
                seq.append([clefs[k] if k < len(clefs) else "?",
                            steps[k] if k < len(steps) else None, e["id"], k])
    cl = [it[0] for it in seq]
    n_ = len(cl)
    for i, c in enumerate(cl):
        if 0 < i < n_ - 1:
            a_, b_ = cl[i - 1], cl[i + 1]
            if a_ == b_ and a_ in CLEF_BOTTOM and c != a_:
                seq[i][0] = a_
        elif n_ >= 4:                         # an end: the next three agree
            nxt = cl[1:4] if i == 0 else cl[-4:-1]
            if len(set(nxt)) == 1 and nxt[0] in CLEF_BOTTOM and c != nxt[0]:
                seq[i][0] = nxt[0]
    return seq


def extreme_bar(data: dict, sid: str, st_: list, which: str) -> int | None:
    """extreme_bar -> the bar number of a staff's lowest or highest note
    (bar index stored at analysis, numbered with the system's bar_nums)."""
    k = 4 if which == "low" else 5
    if len(st_) <= k:
        return None
    e = next((x for x in data.get("systems") or [] if x["id"] == sid), None)
    nums = (e or {}).get("bar_nums") or []
    i = int(st_[k])
    return int(nums[min(i, len(nums) - 1)]) if nums else None


def ambitus_report(data: dict, part: str) -> dict:
    """ambitus_report -> {'low': [bars], 'high': [bars], 'doubts': [text]}
    for a part's computed extremes. An extreme is doubtful when it is seen
    on one staff only and stands 3 or more steps beyond the next, or 2 or
    more ledger lines out, or 4 or more steps beyond the next at all
    (lyrics, figures, "Cap." gave such values; 0.3.0-dev.19). A doubt is
    a question, not a cut: every note counts. Each staff gives its end that
    is not struck out (_staff_ends). 'sides': the doubtful sides."""
    ends_ = _staff_ends(data, part)
    out = {"low": [], "high": [], "doubts": [], "low_at": [], "high_at": [],
           "suggest": "", "why": "", "sides": []}
    if not ends_:
        return out
    ends = {}
    for which, sign in (("low", 1), ("high", -1)):
        vals = []
        for c, sid, k, lo, hi in ends_:
            p = lo if which == "low" else hi
            if not p:
                continue
            st_ = [int(p[0]), int(p[0]), int(p[1]), int(p[1])] + (
                [int(p[2]), int(p[2])] if p[2] is not None else [])
            vals.append((CLEF_BOTTOM[c] + int(p[0]), int(p[0]), sid, st_))
        if not vals:
            continue
        vals.sort(key=lambda v: sign * v[0])
        ext = vals[0][0]
        at = [v for v in vals if v[0] == ext]
        out[which] = sorted({b for b in (extreme_bar(data, v[2], v[3], which) for v in at) if b})
        out[which + "_at"] = [f"bar {extreme_bar(data, v[2], v[3], which) or '?'} "
                              f"(page {v[2][1:].split('.')[0]}, system {v[2].split('.s')[-1]})"
                              for v in at][:3]
        nxt = next((v[0] for v in vals if v[0] != ext), None)
        gap = abs(ext - nxt) if nxt is not None else 0
        ledgers = max(0, (-at[0][1] if which == "low" else at[0][1] - 8) // 2)
        bars = "; ".join(out[which + "_at"]) or "?"
        ends[which] = ext
        if len(at) == 1 and (gap >= 3 or ledgers >= 2) or gap >= 4:
            if nxt is not None:
                # if the doubtful note is wrong (a letter, a beam, a sharp),
                # the range ends at the next note found
                ends[which] = nxt
                out["why"] += (f"{'; ' if out['why'] else ''}{which} {pitch_name(ext)} left "
                               f"out: next {'lowest' if which == 'low' else 'highest'} "
                               f"{pitch_name(nxt)}")
            why = []
            if len(at) == 1:
                why.append("seen once")
            if gap >= 3:
                why.append(f"{gap} steps beyond the next ({pitch_name(nxt)})")
            if ledgers >= 2:
                why.append(f"{ledgers} ledger lines")
            out["doubts"].append(f"{which} {pitch_name(ext)} ({bars}): {', '.join(why)}")
            out["sides"].append(which)
    if out["doubts"] and out["why"] and "low" in ends and "high" in ends:
        out["suggest"] = f"{pitch_name(ends['low'])}-{pitch_name(ends['high'])}"
    return out


def part_extremes(data: dict, part: str) -> list[tuple]:
    """part_extremes -> [(system id, staff, 'low' | 'high', x, diatonic, step, bar index)]:
    where the part's computed lowest and highest notes stand (for the proof). Struck places
    do not count (_staff_ends)."""
    ends_ = _staff_ends(data, part)
    lows = [CLEF_BOTTOM[c] + int(lo[0]) for c, _, _, lo, _ in ends_ if lo]
    highs = [CLEF_BOTTOM[c] + int(hi[0]) for c, _, _, _, hi in ends_ if hi]
    if not lows or not highs:
        return []
    lo_, hi_ = min(lows), max(highs)
    out = []
    for c, sid, k, lo, hi in ends_:
        if lo and CLEF_BOTTOM[c] + int(lo[0]) == lo_:
            out.append((sid, k, "low", int(lo[1]), lo_, int(lo[0]), lo[2]))
        if hi and CLEF_BOTTOM[c] + int(hi[0]) == hi_:
            out.append((sid, k, "high", int(hi[1]), hi_, int(hi[0]), hi[2]))
    return out


AMB_CANDS = 3                # distinct steps kept on each side of a staff (Staff.ext, systems[].ext)
LEDGER_FIRST = (-2, 10)      # the first ledger step below and above the staff (the ledger health)
LEDGER_FAIL_SHARE = 0.10     # heads accepted there / heads read without the ledger rule: under this
LEDGER_MIN_LOOSE = 30        # ... with this many loose heads or more, the health fails; fewer: too few
AMB_SHOW = 2                 # candidates of a doubtful side to look at, before any strike


def staff_ext(heads: list, barxs: list | None = None) -> tuple | None:
    """staff_ext -> ([[step, x, bar index], ...], [...]): the AMB_CANDS lowest and the AMB_CANDS
    highest distinct steps of a staff's noteheads (note_steps heads_out: (x, y, step)), extreme
    first, each with its first place in read order (the place `steps` keeps for an extreme);
    bar index = the barlines left of x. None without heads. The candidates of a part side are the merge of its staves (AMB-PICK)."""
    if not heads:
        return None
    first: dict[int, float] = {}
    for x, _, s in heads:
        s = int(s)
        if s not in first:          # the first in read order: the place steps keeps
            first[s] = float(x)
    bls = sorted(barxs or [])
    def one(s: int) -> list:
        x = first[s]
        return [s, int(x), sum(1 for b in bls if b < x)]
    steps = sorted(first)
    return ([one(s) for s in steps[:AMB_CANDS]], [one(s) for s in steps[::-1][:AMB_CANDS]])


def ledger_counts(heads: list, loose: list) -> tuple[int, int]:
    """ledger_counts -> (heads at LEDGER_FIRST with the ledger rule, heads there without it)."""
    return (sum(1 for h in heads if int(h[2]) in LEDGER_FIRST),
            sum(1 for h in loose if int(h[2]) in LEDGER_FIRST))


def ledger_health(data: dict) -> str | None:
    """ledger_health -> 'ok', 'fail' or 'few' for a piece; None when it is not judged (an item
    analysed before AMB-PICK has no `ledger`). Of the heads at the first ledger step (-2 and 10)
    read without the ledger-line rule, the share that the rule accepts: under LEDGER_FAIL_SHARE
    with LEDGER_MIN_LOOSE or more loose heads is 'fail' (the notes on ledger lines are not read:
    a range from the notes may be too narrow); under LEDGER_MIN_LOOSE loose heads is 'few'."""
    led = data.get("ledger")
    if not isinstance(led, (list, tuple)) or len(led) != 2:
        return None
    acc, loose = int(led[0] or 0), int(led[1] or 0)
    if loose < LEDGER_MIN_LOOSE:
        return "few"
    return "fail" if acc < LEDGER_FAIL_SHARE * loose else "ok"


def ledger_unread(data: dict) -> bool:
    """ledger_unread -> True when the ledger health fails and the operator has not accepted the
    ranges as read (ambitus_ledger_ok): no range from the notes is printed."""
    return ledger_health(data) == "fail" and not data.get("ambitus_ledger_ok")


def _staff_sp(e: dict, k: int) -> float:
    st = ((e.get("geom") or {}).get("staves") or [])
    if k < len(st):
        return max(1.0, (float(st[k][2]) - float(st[k][1])) / 4.0)
    return 1.0


def _same_place(s: list, sid: str, k: int, step: int, x: float, sp: float) -> bool:
    """A stored place [system id, staff, step, x] is the candidate: same system, staff and step,
    and x within 1 staff space (a new analysis may move x a little)."""
    try:
        return (str(s[0]) == sid and int(s[1]) == k and int(s[2]) == step
                and abs(float(s[3]) - float(x)) <= sp)
    except (TypeError, ValueError, IndexError):
        return False


def _staff_cands(data: dict, part: str) -> list[list]:
    """_staff_cands -> [[clef, system entry, staff, low places, high places], ...] of a part in
    score order (clef smoothed as part_clef_seq), only staves with a known clef and notes. Places
    are [step, x, bar index]: systems[].ext, or for an item analysed before AMB-PICK the one end
    of steps."""
    sysd = {e["id"]: e for e in data.get("systems") or []}
    out = []
    for c, st_, sid, k in part_clef_seq(data, part):
        if not st_ or c not in CLEF_BOTTOM:
            continue
        e = sysd[sid]
        ext = e.get("ext")
        ex = ext[k] if isinstance(ext, list) and k < len(ext) else None
        if ex:
            lo, hi = [list(p) for p in ex[0]], [list(p) for p in ex[1]]
        else:
            g = lambda i, z=0: int(st_[i]) if len(st_) > i else z
            lo, hi = [[g(0), g(2), g(4, None)]], [[g(1), g(3), g(5, None)]]
        out.append([c, e, k, lo, hi])
    return out


def ambitus_candidates(data: dict, part: str, side: str) -> list[dict]:
    """ambitus_candidates -> the candidate notes of a part side ('low' or 'high'), extreme first
    (then score order): the merge of the places its staves keep (systems[].ext), each with
    d (diatonic number, clef smoothed), pitch, step, system id, staff, x, bar index, bar
    (printed number), page (source, from 1), system (number on its page) and struck (the operator
    said it is not a note: ambitus.<part>.struck). An old item gives one place a staff."""
    a_ = (data.get("ambitus") or {}).get(part) or {}
    strikes = a_.get("struck") or []
    sign = 1 if side == "low" else -1
    out = []
    for n_, (c, e, k, lo, hi) in enumerate(_staff_cands(data, part)):
        sp = _staff_sp(e, k)
        nums = e.get("bar_nums") or []
        for step, x, bi in (lo if side == "low" else hi):
            out.append({"d": CLEF_BOTTOM[c] + int(step), "pitch": pitch_name(CLEF_BOTTOM[c] + int(step)),
                        "step": int(step), "sid": e["id"], "staff": k, "x": int(x),
                        "bi": None if bi is None else int(bi),
                        "bar": int(nums[min(int(bi), len(nums) - 1)]) if nums and bi is not None else None,
                        "page": int(e["id"][1:].split(".")[0]), "system": int(e["id"].split(".s")[-1]),
                        "struck": any(_same_place(s, e["id"], k, int(step), x, sp) for s in strikes),
                        "_order": n_})
    out.sort(key=lambda c_: (sign * c_["d"], c_["_order"], c_["x"]))
    for c_ in out:
        del c_["_order"]
    return out


def _staff_ends(data: dict, part: str) -> list[tuple]:
    """_staff_ends -> [(clef, system id, staff, low, high), ...]: for each staff of the part its
    lowest and highest place that is not struck ([step, x, bar index]), or None for a side whose
    places are all struck. Without strikes these are the stored steps (systems[].steps)."""
    strikes = ((data.get("ambitus") or {}).get(part) or {}).get("struck") or []
    out = []
    for c, e, k, lo, hi in _staff_cands(data, part):
        sp = _staff_sp(e, k)
        ok = lambda p: not any(_same_place(s, e["id"], k, int(p[0]), p[1], sp) for s in strikes)
        out.append((c, e["id"], k, next((p for p in lo if ok(p)), None),
                    next((p for p in hi if ok(p)), None)))
    return out


def side_checked(data: dict, part: str, side: str) -> bool:
    """side_checked -> True when the operator confirmed this side (ambitus.<part>.checked holds
    [side, system id, staff, step, x]) and the best candidate that is not struck is still at
    that place (a new analysis that moves the extreme asks again)."""
    a_ = (data.get("ambitus") or {}).get(part) or {}
    best = next((c_ for c_ in ambitus_candidates(data, part, side) if not c_["struck"]), None)
    if best is None:
        return False
    sysd = {e["id"]: e for e in data.get("systems") or []}
    sp = _staff_sp(sysd.get(best["sid"], {}), best["staff"])
    return any(isinstance(ch, list) and ch and ch[0] == side
               and _same_place(ch[1:], best["sid"], best["staff"], best["step"], best["x"], sp)
               for ch in a_.get("checked") or [])


def check_side(data: dict, part: str, side: str) -> None:
    """check_side: the operator uses the range of a side as it is now (the best candidate that
    is not struck): ambitus.<part>.checked gets [side, system id, staff, step, x] (one per side)."""
    a_ = data.setdefault("ambitus", {}).setdefault(part, {})
    best = next((c_ for c_ in ambitus_candidates(data, part, side) if not c_["struck"]), None)
    ch = [x for x in a_.get("checked") or [] if not (isinstance(x, list) and x and x[0] == side)]
    if best is not None:
        ch.append([side, best["sid"], best["staff"], best["step"], best["x"]])
    if ch:
        a_["checked"] = ch
    else:
        a_.pop("checked", None)


def strike(data: dict, part: str, side: str, n: int, on: bool = True) -> str:
    """strike -> '' or an error: candidate n (from 1, as ambitus_candidates lists it) of a part
    side is not a note (on), or is a note again (off). Stored by place in ambitus.<part>.struck
    as [system id, staff, step, x], never by number."""
    cands = ambitus_candidates(data, part, side)
    if not 1 <= n <= len(cands):
        return f"no candidate {n} (1-{len(cands)})" if cands else "no candidates"
    c_ = cands[n - 1]
    if c_["struck"] == on:
        return f"candidate {n} is {'struck out' if on else 'not struck out'} already"
    a_ = data.setdefault("ambitus", {}).setdefault(part, {})
    sysd = {e["id"]: e for e in data.get("systems") or []}
    sp = _staff_sp(sysd.get(c_["sid"], {}), c_["staff"])
    keep = [s for s in a_.get("struck") or []
            if not _same_place(s, c_["sid"], c_["staff"], c_["step"], c_["x"], sp)]
    if on:
        keep.append([c_["sid"], c_["staff"], c_["step"], c_["x"]])
    if keep:
        a_["struck"] = keep
    else:
        a_.pop("struck", None)
    return ""


def enter_strike(data: dict, part: str, side: str) -> int:
    """enter_strike -> the number (as ambitus_candidates lists it) of the candidate that Enter strikes at a
    doubtful side, or 0: the best live one, when seen once, 3 or more steps beyond the next, and that next is
    seen at 2 places or more (a beam or a rest block read as a head). Typing the range keeps a real note."""
    if side not in ambitus_report(data, part)["sides"]:
        return 0
    cands = ambitus_candidates(data, part, side)
    live = [c_ for c_ in cands if not c_["struck"]]
    nxt = next((c_ for c_ in live if live and c_["d"] != live[0]["d"]), None)
    if nxt is None or abs(live[0]["d"] - nxt["d"]) < 3:
        return 0
    if sum(1 for c_ in live if c_["d"] == live[0]["d"]) != 1 or sum(1 for c_ in live if c_["d"] == nxt["d"]) < 2:
        return 0
    return cands.index(live[0]) + 1


def enter_range(data: dict, part: str, side: str) -> str:
    """enter_range -> the range after Enter at a doubtful side (what the question offers)."""
    n = enter_strike(data, part, side)
    if not n:
        return ((data.get("ambitus") or {}).get(part) or {}).get("range") or "none"
    d2 = copy.deepcopy(data)
    strike(d2, part, side, n)
    return (refresh_ambitus(d2).get(part) or {}).get("range") or "none"


def refresh_ambitus(data: dict) -> dict:
    """refresh_ambitus -> data['ambitus']: {part: {range, from}} for every
    extracted part. from: auto (computed from the noteheads), on (computed
    for a continuo-like part), operator (set by hand: kept), off (none; the
    default for continuo-like names: figures and realisations mislead). Other keys of an
    entry (a later partitor wrote them) stay (0.38.0)."""
    old = data.get("ambitus") or {}
    skip = set(data.get(SKIP_KEY) or [])
    out = {}
    for part in data.get("parts") or []:
        if part in skip or part == "-":
            continue
        o = old.get(part) or {}
        frm = o.get("from") if o.get("from") in AMBITUS_FROM else (
            "off" if CONTINUO_RE.search(part) else "auto")
        if frm in ("operator", "off"):
            out[part] = {**o, "range": o.get("range", "") if frm == "operator" else "", "from": frm}
            continue
        _, nums = part_clef_steps(data, part)
        rng = f"{pitch_name(min(nums))}-{pitch_name(max(nums))}" if nums else ""
        out[part] = {**o, "range": rng, "from": frm}
    data["ambitus"] = out
    for part, a_ in out.items():        # a check holds while its side's best candidate stays (AMB-PICK)
        if a_.get("checked"):
            keep = [ch for ch in a_["checked"] if isinstance(ch, list) and ch
                    and ch[0] in ("low", "high") and side_checked(
                        {**data, "ambitus": {part: {**a_, "checked": [ch]}}}, part, ch[0])]
            if keep:
                a_["checked"] = keep
            else:
                a_.pop("checked")
    return out


def ambitus_shown(data: dict, a: dict) -> bool:
    """ambitus_shown -> False when the ambitus entry a of a part is not printed: from off, or
    from auto in a piece whose layout key `ambitus` is off (the default of a piece made from
    0.61.0 to 1.0.0-rc.2; a new piece has auto). A range by hand is always printed, on also
    in a piece with ambitus off. A piece without the key keeps the ambitus it had. auto and
    on are not printed while the notes on ledger lines are not read and the operator has not
    accepted the ranges as read (ledger_unread, 0.63.0)."""
    frm = a.get("from") or "auto"
    if frm == "off":
        return False
    if frm in ("auto", "on") and ledger_unread(data):
        return False                    # the notes on ledger lines are not read (AMB-PICK)
    return not (frm == "auto" and (data.get("layout") or {}).get("ambitus") == "off")


def ambitus_for(data: dict, part: str) -> tuple[str, int, int, int, int] | None:
    """ambitus_for -> (clef, lowest, highest, lowest alteration, highest
    alteration) to print, or None (see ambitus_shown)."""
    a = (data.get("ambitus") or {}).get(part) or {}
    rng = a.get("range") or ""
    if not ambitus_shown(data, a) or "-" not in rng:
        return None
    clef, _ = part_clef_steps(data, part)
    try:
        lo, hi = order_pitches(*(parse_pitch(x) for x in rng.split("-", 1)))
    except ValueError:
        return None
    return (clef or "G2", lo[0], hi[0], lo[1], hi[1])


def _wide_run(ink: np.ndarray, x: int, y: int, w: int, h: int, sp: float,
              thick: int) -> float:
    """Height (px) of the run of rows through a candidate head where the ink
    in its columns is 0.35 sp wide or more, gaps from staff-line removal
    (up to 2 thick + 3) bridged. A head gives about 1 sp (its stem is
    narrow); a digit 2 sp, a stacked time signature 4 sp."""
    r0, r1 = max(0, int(y - 2.5 * sp)), min(ink.shape[0], int(y + h + 2.5 * sp))
    wide = ink[r0:r1, x:x + w].sum(axis=1) >= 0.35 * sp
    gap = 2 * thick + 3
    c = int(y + h / 2) - r0
    if c < 0 or c >= wide.size:
        return float(h)
    if not wide[c]:                     # the centre on a removed staff line
        near = [k for k in range(max(0, c - gap), min(wide.size, c + gap + 1)) if wide[k]]
        if not near:
            return float(h)
        c = min(near, key=lambda k: abs(k - c))
    top = c
    while top > 0:
        k = top - 1
        while k >= 0 and not wide[k] and top - k <= gap:
            k -= 1
        if k >= 0 and wide[k]:
            top = k
        else:
            break
    bot = c
    while bot < wide.size - 1:
        k = bot + 1
        while k < wide.size and not wide[k] and k - bot <= gap:
            k += 1
        if k < wide.size and wide[k]:
            bot = k
        else:
            break
    return float(bot - top + 1)


REST_BAR_BLOCK_W = (0.8, 2.2)   # sp: width of the one block of a rest bar (as lines._only_measure_rests)
REST_BAR_BLOCK_H = (0.25, 1.2)  # sp: its height (whole rest 0.5 sp, a block that fills a space 0.9 sp)
REST_BAR_BLOCK_FILL = 0.85      # the block fills its box this much or more (a filled head: about 0.78)
REST_BAR_SPECK = 0.06           # sp^2: smaller ink pieces of a bar are scan noise
REST_BAR_CENTRE = (0.25, 0.75)  # the block's middle lies in the middle half of the bar (a bar rest is centred)


def _rest_bars(ink: np.ndarray, edges: list[int], top: float, bottom: float,
               sp: float) -> list[tuple[int, int]]:
    """_rest_bars -> the column spans (window columns) of the bars that hold only a rest
    block: the staff's real ink of the bar (staff lines removed; window rows 6 sp above and
    below the staff) is one filled block REST_BAR_BLOCK_W wide, REST_BAR_BLOCK_H high,
    filling REST_BAR_BLOCK_FILL of its box, with its middle inside the staff and in the middle
    half of the bar (REST_BAR_CENTRE: a rest that fills the bar is centred), and at most
    the dot of a dotted rest (0.6 sp or less, up to 1.5 sp right of it). Pieces 0.2 sp high
    or less (remnants of a staff line) and specks under REST_BAR_SPECK sp^2 do not count.
    Any other ink (a note, stem, text, key or time signature) makes the bar a bar of music.
    The same rule as the rest-bar test of build (lines._only_measure_rests), read on the
    page at analysis time, where note_steps runs (P-088)."""
    import cv2
    import numpy as np
    k = int(0.2 * sp) + 1
    thin = cv2.morphologyEx(ink.astype(np.uint8), cv2.MORPH_OPEN,
                            cv2.getStructuringElement(cv2.MORPH_RECT, (1, k)))
    out = []
    for a, b in zip(edges, edges[1:]):
        if b - a < 2 * sp:
            continue
        n, _, stt, _ = cv2.connectedComponentsWithStats(thin[:, a:b], connectivity=8)
        keep = [tuple(int(v) for v in stt[j]) for j in range(1, n)
                if stt[j][4] >= REST_BAR_SPECK * sp * sp]
        if len(keep) not in (1, 2):
            continue
        keep.sort(key=lambda c: -c[4])
        x, y, w, h, area = keep[0]
        if not (REST_BAR_BLOCK_W[0] * sp <= w <= REST_BAR_BLOCK_W[1] * sp
                and REST_BAR_BLOCK_H[0] * sp <= h <= REST_BAR_BLOCK_H[1] * sp
                and area >= REST_BAR_BLOCK_FILL * w * h and top <= y + h / 2.0 <= bottom
                and REST_BAR_CENTRE[0] <= (x + w / 2.0) / (b - a) <= REST_BAR_CENTRE[1]):
            continue
        if len(keep) == 2:
            dx, _, dw, dh, _ = keep[1]
            if not (dw <= 0.6 * sp and dh <= 0.6 * sp and 0 <= dx - (x + w) <= 1.5 * sp):
                continue
        out.append((a, b))
    return out


def note_steps(owner: np.ndarray, line_px: np.ndarray, st: "Staff", idx: int,
               sp: float, thick: int, heads_out: list | None = None,
               blank: list | None = None, barxs: list | None = None,
               ledgers: bool = True) -> tuple | None:
    """note_steps -> (lowest step, highest step, noteheads found) of a staff,
    or None. Noteheads: the staff's ink after the clef without its staff
    lines, holes filled (half and whole notes), opened with an ellipse
    0.8 x 0.7 sp (stems, beams, slurs and text strokes go); blobs 0.7 sp
    or more high and 0.9-2.0 sp wide. A stacked chord gives a taller blob:
    its top and bottom head count; a lower run counts only if its widest
    row is 0.75 of the widest row above it or more (the flag curl of a
    stem-down eighth is narrower and gave a false head 3 steps low). A head 1 sp or more outside the staff
    needs the ledger line nearest the staff beside it (lyrics and figures
    have none). A single head is 1.1 times as wide as high or more
    (letters and time-signature digits are not); printed bar numbers and
    the barlines (1.2 sp each side) are blanked. A bar that holds only a
    rest block (_rest_bars) gives no head: a block that fills a space read
    as a head at step 5 (P-088, score D p27-28). Accidentals are not
    read: the steps are letter names. ledgers=False drops the ledger-line
    rule: a head far outside the staff counts without a ledger line (the
    empty-staff check of build: a breve or whole note under a staff whose
    ledger line the print left out, score D p32, is a note, not a
    rest; lyrics there only keep a staff as engraved).
    Returns (lowest, highest, count, x of the lowest, x of the highest)."""
    import cv2
    import numpy as np
    x0 = int(st.x0 + 3.5 * sp)
    x1 = int(st.x1)
    y0 = max(0, int(st.top - 6 * sp))
    y1 = min(owner.shape[0], int(st.bottom + 6 * sp))
    if x1 - x0 < 2 * sp:
        return None
    own = owner[y0:y1, x0:x1] == idx
    full = own.copy()       # before blanking: the blank of a barline cuts the ledger line of a note beside it
    for bx0, by0, bx1, by1 in blank or []:     # printed bar numbers
        own[max(0, by0 - y0):max(0, by1 - y0 + 1), max(0, bx0 - x0):max(0, bx1 - x0 + 1)] = False
    m = (own & ~line_px[y0:y1, x0:x1]).astype(np.uint8)
    orig = m.astype(bool)
    edges = [0] + sorted(int(b) - x0 for b in barxs or [] if x0 < b < x1) + [x1 - x0]
    rests = _rest_bars(orig, edges, st.top - y0, st.bottom - y0, sp)
    # rejoin a head cut by line removal (thick + 2: a larger kernel bridged
    # line remnants into blobs on empty staves, score C p7 Tenore I)
    m = cv2.morphologyEx(m, cv2.MORPH_CLOSE,
                         cv2.getStructuringElement(cv2.MORPH_RECT, (1, thick + 2)))
    # close the ring of a half or whole note broken by line removal (a
    # small round kernel; score C p10 Tenore II: most half notes missed)
    rk = max(3, int(round(0.4 * sp)) | 1)
    m = cv2.morphologyEx(m, cv2.MORPH_CLOSE,
                         cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (rk, rk)))
    # fill holes: half and whole noteheads become solid. The fill starts at the
    # top left corner of the window. Ink at that corner stopped the fill, and the
    # whole background became "inside a head" (P-167): then the fill starts in a
    # border of background round the window. Only that case: a border fill also
    # reaches background that the corner fill does not reach, and that read a
    # whole rest as a head on a real page.
    inv = (1 - m).astype(np.uint8)
    if inv[0, 0]:
        ff = inv.copy()
        msk = np.zeros((ff.shape[0] + 2, ff.shape[1] + 2), np.uint8)
        cv2.floodFill(ff, msk, (0, 0), 0)
    else:
        ff = cv2.copyMakeBorder(inv, 1, 1, 1, 1, cv2.BORDER_CONSTANT, value=1)
        msk = np.zeros((ff.shape[0] + 2, ff.shape[1] + 2), np.uint8)
        cv2.floodFill(ff, msk, (0, 0), 0)
        ff = ff[1:-1, 1:-1]
    m = m | ff
    kw, kh = max(3, int(round(0.8 * sp))), max(3, int(round(0.7 * sp)))
    m = cv2.morphologyEx(m, cv2.MORPH_OPEN,
                         cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (kw, kh)))
    n, lab, stt, _ = cv2.connectedComponentsWithStats(m, connectivity=8)
    top_y, bot_y = st.top - y0, st.bottom - y0
    lo = hi = None
    xlo = xhi = 0
    count = 0
    cands: list[tuple[float, float, int]] = []
    # heads that only the newer rules find (a short ledger line, a head joined to
    # its ledger line, steps beyond -8..16): added at the end, so that they never
    # remove a head of `cands`
    extra: list[tuple[float, float, int]] = []
    # half a line spacing from the staff's own lines: sp (line thickness +
    # gap) can differ from it by 3 % and put a ledger line 4 px off at step 12
    # (cb-003 Alto: every head on a ledger line was missed)
    half = (st.bottom - st.top) / 8.0 if st.bottom - st.top > 2 * sp else sp / 2.0
    for j in range(1, n):
        x, y, w, h, a = stt[j]
        if not (0.9 * sp <= w <= 2.0 * sp and 0.7 * sp <= h <= 6.0 * sp):
            continue
        if any(ra <= x + w / 2.0 < rb for ra, rb in rests):
            continue                               # a rest bar: its block is no head (P-088)
        if a < 0.5 * w * h:
            continue
        if a > 0.88 * w * h and h < 0.9 * sp:
            continue                               # a block: whole or half rest
        if h <= 1.4 * sp and _wide_run(orig, x, y, w, h, sp, thick) >= 1.7 * sp:
            continue                               # a digit (time signature): wide ink
                                                   # 2 sp or more high (score C p10 3/2)
        if h <= 1.4 * sp and w < 1.1 * h:
            # a head is wider than high; letters ("Cap."), digits are not (score
            # C p10). A head joined to its ledger line is cut from it
            got = _joined_head(full, orig, lab[y:y + h, x:x + w] == j, x, y, bot_y, half, sp, thick)
            if got:
                extra.append((x0 + x + w / 2.0, y0 + got[0], got[1]))
            continue
        if orig[y:y + h, x:x + w][lab[y:y + h, x:x + w] == j].mean() < 0.35:
            continue                               # mostly filled space, little ink
        if h > 1.4 * sp:
            # a chord, or a head with ledger lines filled between them: a
            # head is a band of real ink 0.45 sp or more high (a ledger
            # line is a few rows; score C p1.s2 gave G1 for C2)
            rw = (orig[y:y + h, x:x + w] & (lab[y:y + h, x:x + w] == j)).sum(axis=1)
            rows = rw >= 0.4 * sp
            # a head cut by a removed staff line is two short runs: join two
            # runs a gap of thick + 2 rows or less apart if together they are
            # no higher than one head (1.3 sp; two stacked heads are 2 sp).
            # cb-003 Tenor II: both halves were under 0.45 sp, the head was
            # lost and the flag curl of the eighth counted as two heads
            # (low A2 for a head on the 2nd line).
            raw, k_ = [], 0
            while k_ < len(rows):
                if rows[k_]:
                    e_ = k_
                    while e_ < len(rows) and rows[e_]:
                        e_ += 1
                    if raw and k_ - raw[-1][1] <= thick + 2 and e_ - raw[-1][0] <= 1.3 * sp:
                        raw[-1] = (raw[-1][0], e_)
                    else:
                        raw.append((k_, e_))
                    k_ = e_
                else:
                    k_ += 1
            rows = np.zeros(len(rows), bool)
            for a_, b_ in raw:
                rows[a_:b_] = True
            runs, r0_, dropped = [], None, False
            for r_, ok in enumerate(list(rows) + [False]):
                if ok and r0_ is None:
                    r0_ = r_
                elif not ok and r0_ is not None:
                    # a lower run is no head if its widest row is under 0.75 of
                    # the widest row above it: the flag curl of a stem-down
                    # eighth (0.6 of its head) gave a false head 3 steps low;
                    # the two parts of a head split by line removal are as
                    # wide as each other
                    wmax = int(rw[r0_:r_].max())
                    if r_ - r0_ >= 0.45 * sp:
                        if runs and wmax < 0.75 * max(w_ for _, _, w_ in runs):
                            dropped = True
                        else:
                            runs.append((r0_, r_, wmax))
                    r0_ = None
            if not runs:
                continue
            heads = [y + max(runs[0][0] + 0.5 * sp, (runs[0][0] + runs[0][1]) / 2.0)]
            if not (dropped and len(runs) == 1):   # a dropped flag leaves its head alone
                heads.append(y + min(runs[-1][1] - 0.5 * sp, (runs[-1][0] + runs[-1][1]) / 2.0))
        else:
            heads = [y + h / 2.0]
        for yc in heads:
            step = int(round((bot_y - yc) / half))
            if step == 9 and y + h < top_y - 2 * thick:
                continue                           # floats above: text, not a head
            if step == -1 and y > bot_y + 2 * thick:
                continue
            newer = step > 16 or step < -8
            if step > NOTE_STEP_HI or step < NOTE_STEP_LO:
                continue
            if _two_strokes(own, x, w, yc, sp):
                continue                           # inside a sharp or natural (S-13)
            if ledgers and (step >= 10 or step <= -2) and not _ledgers_there(
                    own, bot_y, half, step, x, w, sp, thick):
                if not _ledgers_there(full, bot_y, half, step, x, w, sp, thick, stub=True):
                    continue
                newer = True
            (extra if newer else cands).append((x0 + x + w / 2.0, y0 + yc, step))
    # a time signature after the clef or a barline: two "heads" at one x,
    # one in the upper half of the staff, one in the lower (score C p10 3/2)
    starts = [st.x0 + 3.5 * sp] + [float(b) for b in barxs or []]
    drop = set()
    half_rows = int(2 * sp)

    def near_start(xa: float) -> bool:
        return any(0 <= xa - b <= 7 * sp for b in starts)

    def stacked(xa: float) -> bool:
        # stacked digits fill both halves of the staff in these columns
        # (rows 0.2 sp wide or more; a stem is narrower)
        ca, cb = int(xa - 0.6 * sp - x0), int(xa + 0.6 * sp - x0)
        band = orig[:, max(0, ca):max(0, cb)].sum(axis=1) >= max(4, 0.2 * sp)
        t_, b_ = int(top_y), int(bot_y)
        mid = (t_ + b_) // 2
        return bool(band[t_:mid].sum() >= 0.45 * half_rows and band[mid:b_].sum() >= 0.45 * half_rows)

    for i_, (xa, _, sa) in enumerate(cands):
        if not near_start(xa):
            continue
        if stacked(xa):
            drop.add(i_)
            continue
        for j_, (xb, _, sb) in enumerate(cands):
            if j_ != i_ and abs(xa - xb) <= 0.4 * sp and 5 <= sa <= 7 and 1 <= sb <= 3:
                drop |= {i_, j_}
    kept = [c for i_, c in enumerate(cands) if i_ not in drop]
    for c in extra:
        if not (near_start(c[0]) and stacked(c[0])) and not any(
                abs(c[0] - k[0]) < 0.5 * sp and abs(c[2] - k[2]) <= 1 for k in kept):
            kept.append(c)
    cands = kept
    for xc, yc, step in cands:
        count += 1
        if heads_out is not None:
            heads_out.append((xc, yc, step))
        if lo is None or step < lo:
            lo, xlo = step, int(xc)
        if hi is None or step > hi:
            hi, xhi = step, int(xc)
    return (lo, hi, count, xlo, xhi) if count else None


CLEF_SHIFTS = (0.0, 0.5, 1.0)   # staff start offsets tried, sp (right only: left takes in the barline)
CLEF_BEND_MIN = 0.15            # sp: a smaller offset of the local line rows is not a bend
CLEF_TRACE_FROM = 40.0          # sp after the staff start: the furthest start of the line trace
CLEF_OWN_SP = 0.08              # a staff's line spacing this far from the page's space: read at its own


def local_lines(owner: np.ndarray, line_px: np.ndarray, st: Staff, idx: int, sp: float,
                thick: int) -> list[float] | None:
    """local_lines -> the 5 line rows in the clef window (centre 1.8 sp
    after the staff start), or None when they are within CLEF_BEND_MIN sp
    of the staff's rows or cannot be traced. A scanned page bends or turns:
    the rows are fitted along the whole staff, and at its start the lines
    can run up to a space off them. The clef was then matched one line off
    (G2 read as G1, F4 as F3 or C3; R8).

    The trace starts at the first column band (from 3.4 sp after the start,
    up to CLEF_TRACE_FROM sp) where the staff-line pixels cover all 5 rows,
    and moves left in steps of half a space. At each step one common shift
    (within 0.3 sp) puts the 5 rows on the profile of the staff's ink in
    horizontal runs (the 5 lines vote together, so a clef stroke does not
    pull one line away). A shift of a whole space cannot happen in one step."""
    import cv2
    import numpy as np
    H, W = owner.shape
    half = max(2, int(round(0.5 * sp)))
    m = int(round(1.6 * sp)) + thick
    y0, y1 = max(0, int(st.top) - m), min(H, int(st.bottom) + m + 1)
    rows = [ly - y0 for ly in st.lines]
    band = owner[y0:y1] == idx
    lp = line_px[y0:y1]
    xs = int(st.x0 + 3.4 * sp)
    xe = min(W - half, int(st.x0 + CLEF_TRACE_FROM * sp))
    start = None
    for x in range(xs, xe, half):
        ok = 0
        for r in rows:
            a, b = max(0, int(r) - thick), int(r) + thick + 1
            ok += lp[a:b, x:x + half].any(axis=0).mean() >= 0.8
        if ok == 5:
            start = x
            break
    if start is None:
        return None
    k = cv2.getStructuringElement(cv2.MORPH_RECT, (max(3, half), 1))
    lim = max(1, int(round(0.3 * sp)))
    cur = list(rows)
    target = int(st.x0 + 1.8 * sp)
    x = start
    while x > target:
        x = max(target, x - half)
        a, b = max(0, x - half), min(W, x + half)
        prof = cv2.morphologyEx(band[:, a:b].astype(np.uint8), cv2.MORPH_OPEN, k).sum(axis=1).astype(float)

        def score(d: int) -> float:
            return float(sum(prof[int(round(r + d))] for r in cur if 0 <= int(round(r + d)) < len(prof)))
        best = max(range(-lim, lim + 1), key=lambda v: (score(v), -abs(v)))
        if score(best) < 2.5 * (b - a):          # fewer than about half the lines seen: keep the rows
            continue
        cur = [r + best for r in cur]
    out = [y0 + r for r in cur]
    if max(abs(p - q) for p, q in zip(out, st.lines)) < CLEF_BEND_MIN * sp:
        return None
    return out


def _clef_best(owner: np.ndarray, line_px: np.ndarray, st: Staff, idx: int, sp: float,
               thick: int, rows: list[float] | None) -> tuple[str, float, Staff]:
    """_clef_best -> (clef, score, staff copy) of the best start offset (CLEF_SHIFTS)."""
    best_lab, best_sc, best_st = "?", -1.0, st
    for d in CLEF_SHIFTS:
        s2 = copy.copy(st)
        s2.x0 = int(round(st.x0 + d * sp))
        lab, sc = _clef_once(owner, line_px, s2, idx, sp, thick, rows)
        if sc > best_sc + 0.01:                 # ties: the measured start
            best_lab, best_sc, best_st = lab, sc, s2
    return best_lab, best_sc, best_st


def clef_signature(owner: np.ndarray, line_px: np.ndarray, st: Staff,
                   idx: int, sp: float, thick: int = 3) -> str:
    """clef_signature -> the clef read at several staff-start offsets
    (CLEF_SHIFTS), the one with the best glyph match. A start 0.57 sp off
    turned G2 and F4 into C3 (score B p6.s1, 0.3.0-dev.12): the
    window is fixed to the measured start. At a bent staff start the clef
    is read against the local line rows (local_lines). A staff whose line
    spacing differs from sp by more than CLEF_OWN_SP is read at its own
    spacing (a page of staves in three sizes: the clef of a 1.3 x larger
    staff, matched at the page's space, read G2 as G1; P-685)."""
    own = (st.bottom - st.top) / 4.0
    if sp > 0 and abs(own - sp) > CLEF_OWN_SP * sp:
        sp = own
    loc = local_lines(owner, line_px, st, idx, sp, thick)
    best_lab, best_sc, best_st = _clef_best(owner, line_px, st, idx, sp, thick, None)
    if loc is not None:
        # a bent start: the reading against the local rows wins when it is a common clef that
        # matches (score X: G2 at 0.79 where the staff's rows gave G1 at 0.86). A start that
        # curves inside the clef window fits neither row set well and gave a rare clef (C5 for
        # G2): the staff's rows then stay.
        s_loc = copy.copy(st)
        s_loc.lines = loc
        lab2, sc2, st2 = _clef_best(owner, line_px, s_loc, idx, sp, thick, loc)
        if lab2 in CLEF_COMMON and sc2 >= CLEF_MIN_NCC:
            best_lab, best_sc, best_st = lab2, sc2, st2
            st = s_loc
    if best_lab == "G2":
        eight = _octave_eight_below(owner, st, idx, sp)
        if not eight:                            # the 8 under the clef as found (it may start late)
            b = clef_blob(owner, line_px, best_st, idx, sp, thick)
            if b is not None:
                bx, _, bw, _ = b["box"]
                eight = _octave_eight_below(owner, st, idx, sp, (b["x0"] + int(bx), b["x0"] + int(bx + bw)))
        if eight:
            best_lab = "G8"                      # tenor clef: treble, an octave lower
    CLEF_LAST[idx] = (best_lab, round(best_sc, 3))
    return best_lab if best_sc >= CLEF_MIN_NCC else "?"


def _octave_eight_below(owner: np.ndarray, st: Staff, idx: int, sp: float,
                        clef_x: "tuple[int, int] | None" = None) -> bool:
    """A small '8' under a G clef (vocal tenor): a piece 0.5-1.7 sp high,
    0.3-1.2 sp wide, with a hole (up to 2.0 x 1.4 sp when 1.35 times as
    high as wide: a scan with a large 8), 1.2-4 sp below the bottom line, centred
    under the clef (0.8-2.6 sp after the staff start; lyrics start later).
    Some engravings let the 8 touch the clef's curl: the window then cuts
    the curl and the blob is curl + 8, too wide. A second window starts
    1.7 sp below the line, under the curl, and takes the 8 alone.
    clef_x: the page columns of the clef as found. The 8 is then centred
    from the clef's left edge to 0.3 sp past its right edge, in a window to
    0.6 sp past it and 4.6 sp below the line: a clef that starts about 1 sp
    after the staff start has its 8 near 2.8 sp, past the fixed range, and
    its 8 may reach 4 sp below the line (0.46.2). There a label can stand
    under the clef too: the 8 must then be 1.3 sp high or more and 1.35
    times as high as wide (the o of "[o Cembalo]" is 0.9 sp, 1.24)."""
    import cv2
    import numpy as np
    x0, x1 = max(0, int(st.x0 + 0.25 * sp)), int(st.x0 + 3.4 * sp)
    lo, hi, deep = 0.8 * sp, 2.6 * sp, 4.0       # centre of the 8, after the staff start; window depth
    if clef_x is not None:
        x0, x1 = max(0, int(clef_x[0] - 0.3 * sp)), int(clef_x[1] + 0.6 * sp)
        lo, hi, deep = clef_x[0] - st.x0, clef_x[1] + 0.3 * sp - st.x0, 4.6
    for top in (1.2, 1.7):
        y0, y1 = int(st.bottom + top * sp), min(owner.shape[0], int(st.bottom + deep * sp))
        if y1 <= y0:
            continue
        m = (owner[y0:y1, x0:x1] == idx).astype(np.uint8)
        n, lab, stt, _ = cv2.connectedComponentsWithStats(m, connectivity=8)
        for j in range(1, n):
            x, y, w, h, a = stt[j]
            if not (0.5 * sp <= h <= 2.0 * sp and 0.3 * sp <= w <= 1.4 * sp):
                continue
            if (h > 1.7 * sp or w > 1.2 * sp) and h < 1.35 * w:
                continue                              # a large 8 (score X: 1.8 x 1.2 sp) is tall, a letter not
            cx = x0 + x + w / 2.0 - st.x0
            if not lo <= cx <= hi:
                continue
            if y + h >= m.shape[0] - 1:
                continue                              # runs on down: not a small digit
            if clef_x is not None and (h < 1.3 * sp or h < 1.35 * w):
                continue                              # a letter of a label (o: 0.9 sp, h/w 1.2); an 8: 1.6 sp, 1.4-1.6
            blob = (lab[y:y + h, x:x + w] == j).astype(np.uint8)
            inv = 1 - blob
            k_, _, _, _ = cv2.connectedComponentsWithStats(np.pad(inv, 1, constant_values=1), connectivity=4)
            if k_ - 1 >= 2:                           # outside + at least one hole
                return True
    return _eight_on_next_clef(owner, st, idx, sp, x0, x1, lo, hi)


def _eight_on_next_clef(owner: np.ndarray, st: Staff, idx: int, sp: float,
                        x0: int, x1: int, lo: float, hi: float) -> bool:
    """The 8 touches the top of the clef of the staff below, and the ink of the pair is owned by that staff
    (Schein p12, P-662): one blob over 2 sp high. Its top 1.6 sp are taken as the 8: they must be 0.6-1.4 sp wide,
    centred like an 8, 1.2 times as high as wide, and have a hole."""
    import cv2
    import numpy as np
    y0, y1 = int(st.bottom + 1.2 * sp), min(owner.shape[0], int(st.bottom + 4.6 * sp))
    if y1 <= y0:
        return False
    m = ((owner[y0:y1, x0:x1] == idx) | (owner[y0:y1, x0:x1] == idx + 1)).astype(np.uint8)
    n, lab, stt, _ = cv2.connectedComponentsWithStats(m, connectivity=8)
    for j in range(1, n):
        x, y, w, h, a = stt[j]
        if h <= 2.0 * sp or w > 2.2 * sp:
            continue
        hs = int(1.6 * sp)
        top8 = (lab[y:y + hs, x:x + w] == j).astype(np.uint8)
        rows = np.flatnonzero(top8.any(axis=1))
        cols = np.flatnonzero(top8.any(axis=0))
        if len(rows) == 0:
            continue
        w8, h8 = cols[-1] - cols[0] + 1, rows[-1] + 1
        if not 0.6 * sp <= w8 <= 1.4 * sp or h8 < 1.2 * w8:
            continue
        if not lo <= x0 + x + (cols[0] + cols[-1] + 1) / 2.0 - st.x0 <= hi:
            continue
        inv = 1 - top8
        k_, _, _, _ = cv2.connectedComponentsWithStats(np.pad(inv, 1, constant_values=1), connectivity=4)
        if k_ - 1 >= 2:
            return True
    return False


def _clef_once(owner: np.ndarray, line_px: np.ndarray, st: Staff,
               idx: int, sp: float, thick: int = 3,
               rows: list[float] | None = None) -> tuple[str, float]:
    """_clef_once -> (clef, match score) at one staff start:
    'G2', 'G1', 'C1'..'C5', 'F3', 'F4', 'F5' or '?'.

    Family from robust shape facts: a G clef reaches far above and below
    the staff; an F clef has its two dots to the right of its body; else a
    C clef. The line: F from the dots (the F line runs between them), G
    and C by comparing the clef with the Bravura glyph at each line where
    that clef is used (normalised cross-correlation of blurred images,
    staff lines drawn into both). score C (scan): mensuration signs, scan
    tails and taller old C clefs no longer mislead."""
    import cv2
    import numpy as np
    b = clef_blob(owner, line_px, st, idx, sp, thick)
    if b is None:
        return "?", -1.0
    # line rows: the local rows at a bent start (local_lines), else evenly spaced from the top line
    rows = rows if rows is not None else [st.top + kk * sp for kk in range(5)]
    cands = list(CLEF_CANDIDATES)
    if _clef_template("G", sp, 1.0) is None:
        lab = clef_signature_rules(owner, line_px, st, idx, sp, thick)
        return lab, (1.0 if lab != "?" else -1.0)
    A, ay0 = b["raw"], b["y0"]
    cols = np.flatnonzero(A.any(axis=0))
    m = int(round(0.6 * sp))                       # template slides +-0.6 sp
    A = np.pad(A[:, cols[0]:cols[-1] + 1], ((0, 0), (m, m)))
    h, w = A.shape
    sig = max(1.0, 0.25 * sp)
    bA = cv2.GaussianBlur(A.astype(np.float32), (0, 0), sig)[:, m:w - m]
    bA -= bA.mean()
    nA = float(np.sqrt((bA * bA).sum()))
    colmask = np.zeros_like(A)
    colmask[:, m:w - m] = True
    lines = np.zeros_like(A)
    for kk in range(5):
        y = int(round(rows[kk] - ay0))
        lines[max(0, y - thick // 2):y + thick - thick // 2 + 1, :] = True
    lines &= colmask
    step = max(1, int(round(0.2 * sp)))
    best, label = -1.0, "?"
    per: dict[str, float] = {}
    for kind, line in cands:
        for scale in (0.85, 1.0, 1.15):
            tpl, base = _clef_template(kind, sp, scale)
            ty = int(round(rows[5 - line] - ay0 - base))
            th, tw = tpl.shape
            ys0, ys1 = max(0, ty), min(h, ty + th)
            if ys1 <= ys0:
                continue
            for tx in range(0, 2 * m + 1, step):
                T = lines.copy()
                xs1 = min(w, tx + tw)
                T[ys0:ys1, tx:xs1] |= tpl[ys0 - ty:ys1 - ty, :xs1 - tx]
                T &= colmask
                bT = cv2.GaussianBlur(T.astype(np.float32), (0, 0), sig)[:, m:w - m]
                bT -= bT.mean()
                den = float(np.sqrt((bT * bT).sum()) * nA)
                sc = float((bA * bT).sum()) / den if den > 0 else 0.0
                lab_ = f"{kind}{line}"
                per[lab_] = max(per.get(lab_, -1.0), sc)
                if sc > best:
                    best, label = sc, lab_
    # F clef dots: two small pieces one above the other, 0.6-1.4 sp apart,
    # at the clef's right end (or both merged by line removal into one
    # piece 0.8-1.6 sp high); the F line runs between them
    bx, by, bw, bh = b["box"]
    dl = [d_ for d_ in b["dots"] if d_[0] + d_[2] / 2 >= bx + 0.6 * bw]
    fline = None
    if len(dl) == 2:
        (xa, ya, wa, ha, _), (xb, yb, wb, hb, _) = dl
        dy = abs((ya + ha / 2) - (yb + hb / 2)) / sp
        if 0.6 <= dy <= 1.4 and abs((xa + wa / 2) - (xb + wb / 2)) <= 0.5 * sp:
            fline = ((ya + ha / 2) + (yb + hb / 2)) / 2
    elif len(dl) == 1 and 0.8 <= dl[0][3] / sp <= 1.6 and dl[0][2] <= 0.7 * sp:
        fline = dl[0][1] + dl[0][3] / 2
    if fline is not None:
        ln = int(round(5 - (fline + b["y0"] - rows[0]) / ((rows[4] - rows[0]) / 4)))
        if ln in (3, 4, 5):
            label = f"F{ln}"
            best = max(best, per.get(label, best))
    # a G clef reaches more than 1 sp beyond both staff edges; C and F never
    top = (by + b["y0"] - st.top) / sp
    bot = (by + bh - 1 + b["y0"] - st.bottom) / sp
    if top <= -1.0 and bot >= 1.0 and not label.startswith("G"):
        label = max(("G2", "G1"), key=lambda k_: per.get(k_, -1.0))
        best = per.get(label, best)
    # rare clefs only with a clear lead (scattered misreads into rare clefs
    # break the part mapping, which compares clefs from system to system)
    if label not in CLEF_COMMON:
        common = max(CLEF_COMMON, key=lambda k_: per.get(k_, -1.0))
        if best - per.get(common, -1.0) < CLEF_RARE_LEAD:
            label, best = common, per.get(common, -1.0)
    return label, best


def clef_signature_rules(owner: np.ndarray, line_px: np.ndarray, st: Staff,
                         idx: int, sp: float, thick: int = 3) -> str:
    """Fallback without Bravura: shape rules (G2, F4, C1..C5 or '?')."""
    f = clef_features(owner, line_px, st, idx, sp, thick)
    if f is None:
        return "?"
    top, bot, has_bar = f
    height = 4.0 + bot - top                     # blob height in sp
    if top < -0.8 and bot > 0.5:
        return "G2"
    if has_bar and 3.3 <= height <= 5.0:
        centre = (top + 4.0 + bot) / 2           # sp below the top line
        line = int(round(5 - centre))
        if 1 <= line <= 5:
            return f"C{line}"
    if not has_bar and -0.6 <= top <= 0.8 and height <= 4.3:
        return "F4"
    return "?"


def part_clefs(data: dict) -> dict[str, str]:
    """Clef of each part, from the systems where it is mapped (most common
    clef read there; a part on two staves: 'G+F'); '?' when none was read."""
    seen: dict[str, dict[str, int]] = {}
    for e in data.get("systems") or []:
        per: dict[str, list[str]] = {}
        for name, clef in zip(e.get("map") or [], e.get("clefs") or []):
            if name not in ("?", "-"):
                per.setdefault(name, []).append(clef or "?")
        for name, cl in per.items():
            if all(c == "?" for c in cl):
                continue
            key = "+".join(cl)
            seen.setdefault(name, {}).setdefault(key, 0)
            seen[name][key] += 1
    return {p: (max(seen[p], key=seen[p].get) if p in seen else "?")
            for p in data.get("parts") or []}
