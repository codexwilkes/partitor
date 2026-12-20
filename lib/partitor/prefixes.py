# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Nathan Wilkes
"""The clef and key signature at the start of each line of a part (find_prefixes, DESIGN.md
§4.2 item 2): where the music of a line starts, and which line holds a clean copy of its clef
and key. The rest merge and the cues use it."""
from __future__ import annotations

import contextlib
from dataclasses import replace as dc_replace

import cv2
import numpy as np

from .model import Strip


PREFIX_MAX_SP = 12.0     # clef + key signature: never wider than this
PREFIX_SAME_SP = 1.2            # lines equal this far past the gap (sp) look like one structure (a longer key)
PREFIX_CLEAR_SP = 2.5           # but a blank this wide after the gap ends the key signature
PREFIX_STACK_SP = 0.3           # a line borrows a prefix from a line whose staves lie this close (sp)
PREFIX_AGREE_CLEF_SP = 2.4      # structure match (0.8.32): the clef is not compared (a scan blots it); the key signature after it is
PREFIX_AGREE_TAIL_SP = 0.8      # ... up to this far past the donor's prefix end
PREFIX_AGREE_MAX_SP2 = 0.8      # mismatch on any one staff, sp^2: equal keys on blotchy scans <= 0.65, an accidental missing or added >= 0.84
PREFIX_AGREE_INK = 0.4          # and the smaller ink of the two lines over the larger: equal keys >= 0.64, an accidental missing <= 0.04


def _x0(s: Strip) -> int:
    """Staff start in the strip image; a scan's staff can start left of the
    crop (negative staff_x0)."""
    return max(0, s.staff_x0)


def _single(s: Strip) -> bool:
    return abs((s.staff_bottom - s.staff_top) - 4 * s.sp) <= 0.8 * s.sp


# find_prefixes compares each line with its neighbours many times; while it runs, the band of a
# line is made once (0.8.34). The key is every input of _band_now (_line_key); the image arrays are
# kept in "keep", so no id is reused. Inside prefix_session (0.8.88) the memo, and the memo of
# _diverge, live over several find_prefixes calls for one part.
_BAND_MEMO: dict = {}


def _line_key(s: Strip) -> tuple:
    """The inputs of _band_now and _aligned_bands for one line; the arrays are kept."""
    _BAND_MEMO.setdefault("keep", {})[id(s.img), id(s.hdr)] = (s.img, s.hdr)
    return (id(s.img), id(s.hdr), s.staff_top, s.staff_bottom, _x0(s), s.sp)


def _band(s: Strip) -> np.ndarray:
    """_band -> _band_now(s); inside find_prefixes, made once per line (read-only array)."""
    if not _BAND_MEMO.get("on"):
        return _band_now(s)
    key = ("band", _line_key(s))
    hit = _BAND_MEMO.get(key)
    if hit is not None:
        return hit
    out = _band_now(s)
    out.flags.writeable = False
    _BAND_MEMO[key] = out
    return out


@contextlib.contextmanager
def prefix_session():
    """Inside it, find_prefixes keeps the bands and the _diverge results of its lines for the
    next call (a line is the same when its image arrays, staff rows, staff x and sp are the
    same). Outside, each call starts empty and ends empty. Not nested."""
    _BAND_MEMO.clear()
    _BAND_MEMO["session"] = True
    _BAND_MEMO["on"] = True
    try:
        yield
    finally:
        _BAND_MEMO.clear()


def _band_now(s: Strip) -> np.ndarray:
    """Own ink around the staff (1.5 sp above and below), staff lines
    removed, rows relative to the top line; header text and a system
    barline at the staff start excluded."""
    sp = s.sp
    h = int((s.staff_bottom - s.staff_top) + 3 * sp)
    r0 = int(round(s.staff_top - 1.5 * sp))
    img = s.img & ~s.hdr
    out = np.zeros((h, img.shape[1]), bool)
    a0, a1 = max(0, r0), min(img.shape[0], r0 + h)
    out[a0 - r0:a1 - r0] = img[a0:a1]
    # system barline left of the clef: ink over the whole staff height
    # (measured before the staff lines go)
    x0 = _x0(s)
    t, b = int(1.5 * sp), int(1.5 * sp + (s.staff_bottom - s.staff_top))
    hit = [x for x in range(max(0, x0 - int(0.3 * sp)), min(out.shape[1], x0 + int(0.6 * sp)))
           if out[t:b, x:x + 3].any(axis=1).mean() > 0.6]   # scans: slanted, broken
    # staff lines: long horizontal runs (also on a skewed scan), and their
    # antialiased edges
    u8 = out.astype(np.uint8)
    lines = cv2.morphologyEx(u8, cv2.MORPH_OPEN,
                             np.ones((1, max(3, int(2 * sp))), np.uint8))
    lines = cv2.dilate(lines, np.ones((5, 1), np.uint8)) > 0
    out &= ~lines
    # what is left of a slanted staff line: strokes under 3 px high
    out = cv2.morphologyEx(out.astype(np.uint8), cv2.MORPH_OPEN,
                           np.ones((3, 1), np.uint8)) > 0
    for x in hit:
        out[:, x:x + 3] = False
    return out


def _best_shift_loop(A: np.ndarray, Bf: np.ndarray, h: int, v: int, m: int, w0: int) -> tuple[int, int]:
    """_best_shift_loop -> (dy, dx): the shift of the padded band Bf with the fewest differing
    pixels against A over its first w0 columns; the first of equal ones (dy outer, dx inner).
    The plain search over every shift; the reference of _best_shift."""
    best, shift = None, (v, m)
    for dy in range(2 * v + 1):
        for dx in range(2 * m + 1):
            Bc = Bf[dy:dy + h, dx:dx + w0]
            e = int((A[:, :w0] ^ Bc).sum())
            if best is None or e < best:
                best, shift = e, (dy, dx)
    return shift


def _best_shift(A: np.ndarray, Bf: np.ndarray, h: int, v: int, m: int, w0: int) -> tuple[int, int]:
    """_best_shift -> the same (dy, dx) as _best_shift_loop, found in one pass (P-154, TK-D4). The
    number of differing pixels is sum(A) + sum(window of B) - 2 * overlap: the window sums come from
    an integral image (integers), the overlaps from one cross-correlation (float32, rounded: the
    counts stay far below 2**24, so the rounded values are the exact integers)."""
    if w0 <= 0:
        return _best_shift_loop(A, Bf, h, v, m, w0)
    ny, nx = 2 * v + 1, 2 * m + 1
    a32 = np.ascontiguousarray(A[:, :w0], dtype=np.float32)
    corr = cv2.matchTemplate(np.ascontiguousarray(Bf[:, :nx - 1 + w0], dtype=np.float32), a32,
                             cv2.TM_CCORR)
    ii = cv2.integral(np.ascontiguousarray(Bf[:, :nx - 1 + w0], dtype=np.uint8))
    win = (ii[h:h + ny, w0:w0 + nx] - ii[0:ny, w0:w0 + nx]
           - ii[h:h + ny, 0:nx] + ii[0:ny, 0:nx]).astype(np.int64)
    err = int(A[:, :w0].sum()) + win - 2 * np.rint(corr).astype(np.int64)
    dy, dx = np.unravel_index(int(np.argmin(err)), err.shape)
    return int(dy), int(dx)


def _aligned_bands(a: Strip, b: Strip, cap_px: float):
    """_aligned_bands -> (A, B, k) or None: the own ink (_band) of two lines over the
    first L px from the staff start (L at most cap_px), B moved onto A by the clef
    (scans: clefs move a few px); k is the dilation kernel (about 0.3 sp). None:
    nothing to compare."""
    A, B = _band(a), _band(b)
    h = min(A.shape[0], B.shape[0])
    ax, bx = _x0(a), _x0(b)
    L = int(min(A.shape[1] - ax, B.shape[1] - bx, cap_px))
    if L <= 0 or h <= 0:
        return None
    sp = a.sp
    m = int(round(0.4 * sp))                 # scans: clefs move a few px
    A = A[:h, ax:ax + L]
    v = max(2, int(round(0.2 * sp)))        # rows +-v
    Bf = np.zeros((h + 2 * v, L + 2 * m), bool)  # B padded: rows +-v, cols +-m
    seg = B[:h, max(0, bx - m):bx + L + m]
    c0 = m - (bx - max(0, bx - m))
    Bf[v:v + h, c0:c0 + seg.shape[1]] = seg
    if A.size == 0 or not Bf.any():
        return None
    t_ = max(5, int(round(0.3 * sp)) | 1)    # +-3 px at 400 dpi; a pitch step is 0.5 sp
    k = np.ones((t_, t_), np.uint8)
    w0 = min(L, int(3 * sp))                 # the clef decides the shift
    shift = _best_shift(A, Bf, h, v, m, w0)
    return A, Bf[shift[0]:shift[0] + h, shift[1]:shift[1] + L], k


def _diverge(a: Strip, b: Strip) -> float:
    """_diverge -> _diverge_now(a, b); in a prefix_session a pair of lines is compared once."""
    if not _BAND_MEMO.get("session"):
        return _diverge_now(a, b)
    key = ("div", _line_key(a), _line_key(b))
    if key not in _BAND_MEMO:
        _BAND_MEMO[key] = _diverge_now(a, b)
    return _BAND_MEMO[key]


def _diverge_now(a: Strip, b: Strip) -> float:
    """Distance (px, from the staff start) where the music of two lines of
    the same part stops being identical: clef and key signature are the
    same on every line, the first note is not."""
    got = _aligned_bands(a, b, PREFIX_MAX_SP * 1.6 * a.sp)
    if got is None:
        return 0.0
    A, B, k = got
    sp = a.sp
    L = A.shape[1]
    dA = cv2.dilate(A.astype(np.uint8), k) > 0
    dB = cv2.dilate(B.astype(np.uint8), k) > 0
    mis = ((A & ~dB) | (B & ~dA)).sum(axis=0).astype(float)
    win = max(2, int(round(sp)))
    run = np.convolve(mis, np.ones(win), mode="full")[:len(mis) + win - 1]
    hit = np.flatnonzero(run >= 0.3 * sp * sp)   # a hollow note: ~0.5 sp^2
    if not hit.size:
        return float(L)
    j = max(0, int(hit[0]) - win + 1)        # window start
    first = np.flatnonzero(mis[j:j + win] > 0)
    return float(j + (first[0] if first.size else 0))


def _prefix_candidates(s_: Strip, d: float) -> list[float]:
    """Possible prefix ends (px from the staff start) of one line: the start
    of each blank gap (0.3 sp) past the clef, before the line differs from
    the others (d). With no gap at all (time signature touching the clef),
    the point where the line differs."""
    sp = s_.sp
    band = _band(s_)
    cols = band[:, _x0(s_):_x0(s_) + int(d)].any(axis=0)
    gap = max(2, int(0.3 * sp))
    lo, hi = 2.5 * sp, PREFIX_MAX_SP * sp
    out: list[float] = []
    run = 0
    for x in range(len(cols)):
        run = run + 1 if not cols[x] else 0
        if run == gap and x - gap + 1 >= int(lo):
            c = x - gap + 1 + int(0.15 * sp)
            if c <= hi:
                out.append(float(c))
    if not out and lo <= d - 1 <= hi:
        out.append(d - 1)
    return out


def _next_ink(s_: Strip, x: int) -> int:
    """First ink column (px from the staff start) at or after x."""
    band = _band(s_)
    cols = band[:, _x0(s_) + x:].any(axis=0)
    nz = np.flatnonzero(cols)
    return x + int(nz[0]) if nz.size else x + len(cols)


def _staff_set(s: Strip) -> tuple:
    """Names of the staves of a group line (() for a part): lines with
    other staves never share a prefix or a line."""
    return tuple(n for n, _, _ in s.staff_labels) if len(s.staff_labels) > 1 else ()


def _staff_offs(s: Strip) -> tuple:
    """Row of each group staff below the top staff line."""
    return tuple(int(t - s.staff_top) for _, t, _ in s.staff_labels) if len(s.staff_labels) > 1 else ()


def _same_stack(a: Strip, b: Strip, tol_sp: float = 0.07) -> bool:
    """Same staves at the same distances (within tol_sp, 0.07 sp unless said)."""
    if _staff_set(a) != _staff_set(b):
        return False
    tol = max(1.0, tol_sp * a.sp)
    return all(abs(x - y) <= tol for x, y in zip(_staff_offs(a), _staff_offs(b)))


def _group_view(s: Strip) -> Strip:
    """_group_view -> a one-staff Strip for the prefix search: the ink around
    each staff of a group line (2 sp above and below), all put on one staff
    (OR). A gap that is blank in the view is blank on every staff; lines
    differ in the view when they differ on any staff."""
    if len(s.staff_labels) < 2:
        return s
    pad = int(round(2 * s.sp))
    h = int(s.staff_labels[0][2] - s.staff_labels[0][1]) + 2 * pad
    img = np.zeros((h, s.img.shape[1]), bool)
    hdr = np.zeros_like(img)
    num = np.zeros_like(img)
    for k, (_, t, b) in enumerate(s.staff_labels):
        a0 = int(t) - pad
        r0, r1 = max(0, a0), min(s.img.shape[0], a0 + h)
        sl = slice(r0 - a0, r1 - a0)
        # the staves' own ink only: the first one keeps the header
        img[sl] |= s.img[r0:r1]
        if k == 0:
            hdr[sl] |= s.hdr[r0:r1]
        if s.num_mask is not None:
            num[sl] |= s.num_mask[r0:r1]
    st = dc_replace(s, img=img, hdr=hdr, num_mask=num if num.any() else None,
                    staff_top=pad, staff_bottom=pad + int(s.staff_labels[0][2] - s.staff_labels[0][1]),
                    staff_labels=[], bracket=False)
    return st


def _staff_view(s: Strip, m: int) -> Strip:
    """_staff_view -> a one-staff Strip of staff m of a group line (the ink around
    that staff, 2 sp above and below); the line itself when it has one staff."""
    if len(s.staff_labels) < 2:
        return s
    pad = int(round(2 * s.sp))
    _, t, b = s.staff_labels[m]
    h = int(b - t) + 2 * pad
    a0 = int(t) - pad
    r0, r1 = max(0, a0), min(s.img.shape[0], a0 + h)

    def cut(a):
        out = np.zeros((h, s.img.shape[1]), bool)
        out[r0 - a0:r1 - a0] = a[r0:r1]
        return out
    return dc_replace(s, img=cut(s.img), hdr=cut(s.hdr), num_mask=None, staff_top=pad,
                      staff_bottom=pad + int(b - t), staff_labels=[], bracket=False)


def _prefix_agrees(a: Strip, b: Strip, plen: float) -> bool:
    """_prefix_agrees -> True when the key signature of line a is that of line b, staff
    by staff, although the pixels of the clef are not (a faded or dotted scan blots the
    clef, so the exact test of _diverge stops after a few px). The ink between
    PREFIX_AGREE_CLEF_SP and the donor's prefix end plen (plus a tail) is compared,
    within the tolerance of _aligned_bands (about 0.3 sp). On every staff the mismatch
    must stay under PREFIX_AGREE_MAX_SP2 (sp^2) and the two lines must hold about the
    same amount of ink (PREFIX_AGREE_INK): an accidental missing or added fails both. The
    same staves are needed on both lines. Fitted on two faded scans (tests, DESIGN.md §4.2)."""
    if len(a.staff_labels) != len(b.staff_labels):
        return False
    sp = a.sp
    x0 = int(PREFIX_AGREE_CLEF_SP * sp)
    for m in range(max(1, len(a.staff_labels))):
        got = _aligned_bands(_staff_view(a, m), _staff_view(b, m), plen + PREFIX_AGREE_TAIL_SP * sp)
        if got is None or got[0].shape[1] <= x0:
            return False
        A, B, k = got
        dA, dB = cv2.dilate(A.astype(np.uint8), k) > 0, cv2.dilate(B.astype(np.uint8), k) > 0
        mis = ((A & ~dB) | (B & ~dA))[:, x0:].sum() / (sp * sp)
        ia, ib = int(A[:, x0:].sum()), int(B[:, x0:].sum())
        if mis > PREFIX_AGREE_MAX_SP2 or min(ia, ib) < PREFIX_AGREE_INK * max(ia, ib):
            return False
    return True


class _Prefixes(list):
    """The result of find_prefixes. borrowed: {line: donor line} for the lines that
    took the prefix of a donor by the structure match (_prefix_agrees)."""
    borrowed: dict


def find_prefixes(strips: list[Strip]) -> _Prefixes:
    """find_prefixes -> _find_prefixes(strips), with the band of each line made once
    (_BAND_MEMO; the same result, 0.8.34). In a prefix_session the memo is kept for the next call."""
    if _BAND_MEMO.get("session"):
        return _find_prefixes(strips)
    _BAND_MEMO.clear()
    _BAND_MEMO["on"] = True
    try:
        return _find_prefixes(strips)
    finally:
        _BAND_MEMO.clear()


def _find_prefixes(strips: list[Strip]) -> _Prefixes:
    """_find_prefixes -> per strip (start, donor) or None.
    start: x (img) where the music of the line's first bar starts; donor:
    the strip whose columns 0..its start are the clef + key signature copied
    to the front of a continuation line. None: the line is never cut.

    Clef and key signature are the same on every line of a movement; the
    first notes are not. The prefix ends at a blank gap (0.3 sp) that at
    least half of the movement's lines (2 or more) have at the same x
    (0.4 sp), the last such gap. A line takes it only when its music
    differs right after the gap (else its key signature can be longer);
    a movement's first line (time signature, range marks) is exempt. A
    line with no such gap (a note close to the clef) keeps its own clef
    in its first bar and borrows the copy from a line of the movement
    that is identical up to that line's prefix. One-line movements give None.
    Group lines (several staves, 0.3.0-dev.34) are searched in a one-staff
    view of all their staves (_group_view); a movement is also split where
    the staves of the lines change, and a line borrows a prefix only from a
    line with the same staves at distances within PREFIX_STACK_SP (0.3 sp)."""
    out: list[tuple[int, int] | None] = [None] * len(strips)
    owns: dict[int, int] = {}          # line -> its own prefix end (img px from the staff start)
    orig = strips
    strips = [_group_view(s_) for s_ in orig]
    segs: list[list[int]] = []
    for i, s_ in enumerate(orig):
        if not segs or s_.movement or _staff_set(s_) != _staff_set(orig[segs[-1][-1]]):
            segs.append([i])
        else:
            segs[-1].append(i)
    for seg in segs:
        cand = [i for i in seg if _single(strips[i])]
        if len(cand) < 2:
            continue
        sp = strips[cand[0]].sp
        tol = 0.4 * sp
        cs, dd, f0 = {}, {}, {}
        for i in cand:
            # compared with the 6 nearest lines of the movement (enough for a
            # median; all pairs cost minutes on a long piece)
            near = sorted((j for j in cand if j != i), key=lambda j: abs(j - i))[:6]
            dd[i] = float(np.median([_diverge(strips[i], strips[j]) for j in near]))
            f0[i] = _next_ink(strips[i], 0)   # clef start: steadier than the staff start on scans
            cs[i] = [c - f0[i] for c in _prefix_candidates(strips[i], dd[i])]
        core = [i for i in cand if not strips[i].movement]
        if len(core) < 2:
            core = cand
        need = max(2, (len(core) + 1) // 2)
        allc = sorted({round(x) for i in core for x in cs[i]})
        common = [x for x in allc
                  if sum(any(abs(x - y) <= tol for y in cs[j]) for j in core) >= need]
        if not common:
            continue
        own: dict[int, int] = {}
        for i in cand:
            # the highest common gap this line has (a line may lack the top
            # one: a time signature or a note in another place)
            for X in sorted(common, reverse=True):
                near = [y for y in cs[i] if abs(y - X) <= tol]
                if near:
                    break
            else:
                continue
            y = int(min(near, key=lambda v: abs(v - X)) + f0[i])
            nxt = _next_ink(strips[i], y)
            if not strips[i].movement and dd[i] > nxt + PREFIX_SAME_SP * sp \
               and nxt - y < PREFIX_CLEAR_SP * sp:
                continue                      # same music after the gap: too short
            own[i] = y
        if not own:
            continue
        owns.update(own)
        for i in cand:
            if i in own:
                out[i] = (_x0(strips[i]) + own[i], i)
                continue
            # nearest line with its own prefix that matches this one up to it
            for k in sorted(own, key=lambda k: abs(k - i)):
                if _same_stack(orig[i], orig[k], PREFIX_STACK_SP) \
                   and _diverge(strips[i], strips[k]) >= own[k] - 0.5 * sp:
                    out[i] = (0, k)
                    break
    # A line that stands alone in its segment (a multi-bar rest line on each
    # side splits the movement): it borrows from a line of the same movement
    # with the same staves, by the same test.
    mv, m = [], 0
    for s_ in orig:
        m += 1 if s_.movement else 0
        mv.append(m)
    for i, s_ in enumerate(orig):
        if out[i] is not None or s_.rest_src is not None or not _single(strips[i]):
            continue
        for k in sorted(owns, key=lambda k: abs(k - i)):
            if mv[k] == mv[i] and _same_stack(orig[i], orig[k], PREFIX_STACK_SP) \
               and _diverge(strips[i], strips[k]) >= owns[k] - 0.5 * s_.sp:
                out[i] = (0, k)
                break
    # Structure match (0.8.32): a line whose clef is blotted (faded or dotted scan) has no
    # prefix gap and does not match any line pixel for pixel. It takes the prefix of the
    # nearest lines of its own segment (same staves, no rest line between) when its key
    # signature agrees with every one of the two nearest, staff by staff. A key change,
    # or a donor that disagrees, leaves the line without a prefix.
    segof = {i: n for n, seg in enumerate(segs) for i in seg}
    res = _Prefixes(out)
    res.borrowed = {}
    for i, s_ in enumerate(orig):
        if out[i] is not None or s_.rest_src is not None or not _single(strips[i]):
            continue
        donors = [k for k in sorted(owns, key=lambda k: abs(k - i))
                  if segof[k] == segof[i] and _same_stack(s_, orig[k], PREFIX_STACK_SP)][:2]
        if donors and all(_prefix_agrees(s_, orig[k], owns[k]) for k in donors):
            res[i] = (0, donors[0])
            res.borrowed[i] = donors[0]
    return res
