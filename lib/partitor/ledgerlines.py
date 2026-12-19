# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Nathan Wilkes
"""Ledger lines beside a notehead, a head joined to its ledger line, the strokes of a sharp (notehead steps, clef.note_steps) and the 8 under a G clef (clef.clef_signature)."""
from __future__ import annotations


NOTE_STEP_LO, NOTE_STEP_HI = -11, 19   # the steps a head may stand at (C7 above a treble staff)
LEDGER_STUB_SP = 0.15                  # the clean ledger line beside a head that _ledger_stub needs
LEDGER_SKIP_SP = 0.2                   # ... and how far from the blob it may start


def _ledger_beside(own: np.ndarray, ly: float, x: int, w: int, sp: float,
                   thick: int) -> bool:
    """A ledger line at row ly: on both sides of the head (0.3 sp beside
    it), ink in a thin band around ly and none 0.35 sp above or below it
    (letters and figures have tall strokes there)."""
    H, W = own.shape
    r0, r1 = int(ly - thick - 1), int(ly + thick + 2)
    q0, q1 = int(ly - 0.45 * sp), int(ly + 0.45 * sp)
    if q0 < 0 or q1 > H:
        return False
    for c0, c1 in ((int(x - 0.3 * sp), x - 1), (x + w + 1, int(x + w + 0.3 * sp))):
        c0, c1 = max(0, c0), min(W, c1)
        if c1 - c0 < 2:
            return False
        band = own[r0:r1, c0:c1].any(axis=0)
        if band.mean() < 0.8:
            return False
        outside = own[q0:q1, c0:c1].copy()
        outside[r0 - q0:r1 - q0] = False
        if outside.any(axis=0).mean() > 0.3:
            return False
    return True


def _ledger_stub(own: np.ndarray, ly: float, x: int, w: int, sp: float,
                 thick: int) -> bool:
    """The second ledger test, for a short ledger line (LilyPond draws it
    0.2-0.3 sp past the head): on both sides of the head a thin line at row ly,
    unbroken from the head, LEDGER_STUB_SP wide or more (2 columns at least) with
    no ink 0.45 sp above or below it. It starts LEDGER_SKIP_SP from the blob at
    most (a stem there, or head ink that the opened blob does not cover)."""
    H, W = own.shape
    r0, r1 = int(ly - thick - 1), int(ly + thick + 2)
    q0, q1 = int(ly - 0.45 * sp), int(ly + 0.45 * sp)
    if q0 < 0 or q1 > H:
        return False
    need = max(2, int(LEDGER_STUB_SP * sp))
    skip = max(2, int(LEDGER_SKIP_SP * sp))
    for c, d in ((x - 1, -1), (x + w, 1)):
        run = 0
        for k in range(skip + need):
            col = c + d * k
            if not (0 <= col < W and own[r0:r1, col].any()):
                return False
            clean = not (own[q0:r0, col].any() or own[r1:q1, col].any())
            run = run + 1 if clean else 0
            if run >= need:
                break
        if run < need:
            return False
    return True


def _ledgers_there(own: np.ndarray, bot_y: float, half: float, step: int, x: int, w: int,
                   sp: float, thick: int, stub: bool = False) -> bool:
    """Every ledger line between the staff and the head at `step` is there
    (a lyric under a ledger note passed with the first one only: score C p11
    F1). stub: a short line (_ledger_stub) counts too."""
    need = range(10, step + 1, 2) if step >= 10 else range(-2, step - 1, -2)
    return all(_ledger_beside(own, bot_y - ls * half, x, w, sp, thick)
               or (stub and _ledger_stub(own, bot_y - ls * half, x, w, sp, thick))
               for ls in need)


def _joined_head(own: np.ndarray, ink: np.ndarray, blob: np.ndarray, x: int, y: int, bot_y: float,
                 half: float, sp: float, thick: int) -> tuple[float, int] | None:
    """A head in the space beyond a ledger line, joined to that line into one
    blob (too high for its width): the blob (`blob`, its box at x, y) is cut at
    the line, and the part away from the staff must pass the head tests.
    Returns (row, step) or None."""
    import numpy as np
    h, w = blob.shape
    cut = y <= 0 or y + h >= own.shape[0]     # by the window: the fill of the rest says nothing
    up = y + h / 2.0 < bot_y - 4 * half
    edge = y + h if up else y
    for ls in (range(10, NOTE_STEP_HI, 2) if up else range(-2, NOTE_STEP_LO, -2)):
        ly = bot_y - ls * half
        if abs(edge - ly) > thick + 2:
            continue
        r0, r1 = max(0, int(ly - thick - 1)), int(ly + thick + 2)
        sides = [own[r0:r1, max(0, a):max(0, b)].any(axis=1) for a, b in ((x - 3, x - 1), (x + w + 1, x + w + 3))]
        if not (sides[0].any() and sides[1].any()):
            return None
        rows = np.flatnonzero(sides[0] | sides[1])
        top, end = (y, r0 + int(rows[0])) if up else (r0 + int(rows[-1]) + 1, y + h)
        part = blob[max(0, top - y):max(0, end - y)]
        cols = np.flatnonzero(part.any(axis=0))
        if not cols.size:
            return None
        a0, a1 = int(cols[0]), int(cols[-1]) + 1
        ph, pw = part.shape[0], a1 - a0
        area = int(part.sum())
        if not (0.7 * sp <= ph <= 1.4 * sp and 1.1 * ph <= pw <= 2.0 * sp and pw >= 0.9 * sp
                and area >= 0.5 * pw * ph and not (not cut and area > 0.88 * pw * ph and ph < 0.9 * sp)):
            return None
        if ink[top:end, x + a0:x + a1][part[:, a0:a1]].mean() < 0.35:
            return None
        yc = top + ph / 2.0
        step = int(round((bot_y - yc) / half))
        if step != ls + (1 if up else -1):
            return None
        if not _ledgers_there(own, bot_y, half, step, x, w, sp, thick, stub=True):
            return None
        return yc, step
    return None


SIGN_REACH_SP = 0.65            # sp: each stroke of a sharp goes this far above and below a "head" in it
SIGN_STROKE_SP = (0.1, 0.45, 0.15)  # sp: the narrowest and widest stroke, and the narrowest space between the two
SIGN_LONG_SP = (2.2, 4.2)       # sp: the length of each stroke
SIGN_TWIN_SP = 0.6              # sp: the two strokes end this near each other, at the top and at the bottom


def _two_strokes(ink: np.ndarray, x: int, w: int, yc: float, sp: float) -> bool:
    """_two_strokes -> True when two thin strokes of about the same length and height run
    through the candidate head at columns x..x+w: each goes SIGN_REACH_SP above and below its
    row yc. That is a sharp (its bars and the filled space between them read as a head: S-13),
    not a head: a head has one stem, and a flag or a second stem ends elsewhere."""
    import numpy as np
    r0, r1 = int(yc - SIGN_REACH_SP * sp), int(yc + SIGN_REACH_SP * sp) + 1
    if r0 < 0 or r1 > ink.shape[0]:
        return False
    pad = int(0.2 * sp)
    c0 = max(0, x - pad)
    cols = np.flatnonzero(ink[r0:r1, c0:x + w + pad].all(axis=0))
    if cols.size < 2:
        return False
    strokes = []                                   # (left, right, top, end) of each thin long stroke
    for g in np.split(cols, np.flatnonzero(np.diff(cols) > 1) + 1):
        if not SIGN_STROKE_SP[0] * sp <= g.size <= SIGN_STROKE_SP[1] * sp:
            continue
        col = ink[:, c0 + int(g[g.size // 2])]
        above, below = np.flatnonzero(~col[:r0]), np.flatnonzero(~col[r1:])
        top = int(above[-1]) + 1 if above.size else 0
        end = r1 + (int(below[0]) if below.size else col.size - r1)
        if SIGN_LONG_SP[0] * sp <= end - top <= SIGN_LONG_SP[1] * sp:
            strokes.append((int(g[0]), int(g[-1]), top, end))
    end_rows = max(2, int(0.5 * sp))
    for i, (_, right, top, end) in enumerate(strokes):
        for left, _, top2, end2 in strokes[i + 1:]:
            if left - right < SIGN_STROKE_SP[2] * sp or abs(top - top2) > SIGN_TWIN_SP * sp \
                    or abs(end - end2) > SIGN_TWIN_SP * sp:
                continue
            between = ink[:, c0 + right + 1:c0 + left]
            a, b = max(top, top2), min(end, end2)          # the ends of a sharp stand free; a chord
            if not between[a:a + end_rows].any(axis=1).all() \
                    and not between[b - end_rows:b].any(axis=1).all():   # of round heads closes them
                return True
    return False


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
    (benchmark score p12, P-662): one blob over 2 sp high. Its top 1.6 sp are taken as the 8: they must be 0.6-1.4 sp wide,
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
