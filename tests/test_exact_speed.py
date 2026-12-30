# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Nathan Wilkes
"""Tests of the exact speed-ups of 1.2.6 and later (numpy in lib/partitor): each new function gives what the code before
it gave.

The old code stays here as reference functions (`ref_*`, copied unchanged apart from the arguments that the
inline loops read from analyse_page). The data are synthetic: stats with values exactly on every bound of the tests
(the `<=` and `<` edges), staff rows and sp values that are not integers, empty and one-component sets, labels in
the gaps between the staff bands. Outputs are compared whole: arrays by bytes, lists and dicts with their order."""
from __future__ import annotations

import ast
import copy
import hashlib
import math
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import cv2  # noqa: E402
import numpy as np  # noqa: E402
import pymupdf  # noqa: E402
from support import LIB, make_score_pdf, rasterize  # noqa: E402

if LIB not in sys.path:
    sys.path.insert(0, LIB)
from partitor import accel, analysis, config, npkernels, ownership, stagecache, vision  # noqa: E402
from partitor.config import (  # noqa: E402
    BAND_MARGIN, BARNUM_ZONE_SP, BRACKET_MAX_SP, BRACKET_ZONE_SP, D_BARNUM, D_BRACKET, D_EDGE, D_LABEL, D_NOISE,
    DISCARD_NAMES, GATE_CLASSES, LABEL_ABOVE_SP, OWN_DISCARD, OWN_HEADER_BASE, OWN_NONE, THIN_VERTICAL_SP,
)
from partitor.model import PageResult, Staff  # noqa: E402

SPS = (8.0, 10.0, 12.5, 9.37, 11.25)


# ---------------------------------------------------------------- reference code of 1.2.5
def ref_band_pass(n, stats, labels, lab_owner, staves, bands, sp, review):
    """analyse_page of 1.2.5, step 2: the loop over components (lines 1036-1092)."""
    split_labels: list[int] = []
    gap_comps: list[int] = []
    label_boxes: dict[int, list[int]] = {}

    def is_left_bracket(c, x, y, cw, ch, left, hit):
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

    centres = np.array([(st.top + st.bottom) / 2 for st in staves])
    brace_id = 0
    for c in range(1, n):
        x, y, cw, ch, area = stats[c]
        y1 = y + ch - 1
        si = int(np.argmin(np.abs(centres - (y + y1) / 2)))
        near = staves[si]
        if x + cw < near.x0 - 0.3 * sp and \
           near.top - 2.5 * sp <= (y + y1) / 2 <= near.bottom + 1.5 * sp:
            lab_owner[c] = D_LABEL
            label_boxes.setdefault(si, []).append(c)
            continue
        hit = [i for i, (b0, b1) in enumerate(bands) if y <= b1 and y1 >= b0]
        if len(hit) == 1:
            lab_owner[c] = hit[0]
        elif len(hit) > 1:
            left = min(staves[i].x0 for i in hit)
            if cw <= THIN_VERTICAL_SP * sp:
                split_labels.append(c)
            elif is_left_bracket(c, x, y, cw, ch, left, hit):
                lab_owner[c] = D_BRACKET
                for i in hit:
                    if staves[i].brace < 0:
                        staves[i].brace = brace_id
                brace_id += 1
            else:
                sub = labels[y:y1 + 1, x:x + cw] == c
                cnt = [int(sub[max(0, int(bands[i][0]) - y):
                               max(0, int(bands[i][1]) - y + 1)].sum())
                       for i in hit]
                lab_owner[c] = hit[int(np.argmax(cnt))]
                review.append((int(x), int(y), int(cw), int(ch), "cross-staff"))
        else:
            gap_comps.append(c)
    return split_labels, gap_comps, label_boxes


def ref_labels_above(n, stats, lab_owner, staves, sp):
    """analyse_page of 1.2.5, lines 1110-1123."""
    cand, cand_staff = [], {}
    for c in range(1, n):
        if lab_owner[c] not in (OWN_NONE,) and not (0 <= lab_owner[c] < len(staves)):
            continue
        x, y, cw, ch, _ = stats[c]
        if ch >= 2.6 * sp:
            continue
        for k, stv in enumerate(staves):
            if stv.top - LABEL_ABOVE_SP * sp <= y + ch - 1 <= stv.top + 0.3 * sp and \
               y < stv.top - 0.2 * sp and \
               stv.x0 - 0.5 * sp <= x <= stv.x0 + 16 * sp:
                cand.append(c)
                cand_staff[c] = k
                break
    return cand, cand_staff


def ref_barnum_candidates(n, stats, top, zone_y0, zone_y1, sp):
    """analyse_page of 1.2.5, lines 1567-1570."""
    return [c for c in range(1, n)
            if stats[c][1] >= zone_y0 and stats[c][1] + stats[c][3] <= zone_y1 + 1
            and 0.7 * sp <= stats[c][3] <= 2.4 * sp and stats[c][2] <= 1.6 * sp
            and top.x0 - 1.0 * sp <= stats[c][0] <= top.x1]


def ref_in_word(n, stats, members, cset, box, sp):
    """analyse_page of 1.2.5, lines 1584-1598 (wd None)."""
    gx0, gy0, gx1, gy1 = box
    mset = set(members)
    word = False
    for c in range(1, n):
        if c in mset or (c not in cset and stats[c][4] < 0.06 * sp * sp):
            continue
        x, y, cw, ch, _ = stats[c]
        ov = min(y + ch, gy1) - max(y, gy0)
        hh = gy1 - gy0
        if y > gy0 + 0.2 * hh and y + ch > gy1 + 0.35 * hh:
            continue
        if ov >= 0.5 * (gy1 - gy0) and (gx0 - 0.8 * sp <= x + cw and x <= gx1 + 0.8 * sp) \
           and ch < 2.6 * sp:
            word = True
            break
    return word


def ref_staff_dots(n, stats, lab_owner, i, mids, sp):
    """analyse_page of 1.2.5, lines 1668-1676."""
    dots: list[list[float]] = [[], []]
    for c in range(1, n):
        if int(lab_owner[c]) != i:
            continue
        x, y, cw, ch, area = stats[c]
        if not (0.2 * sp <= cw <= 0.7 * sp and 0.2 * sp <= ch <= 0.7 * sp
                and abs(cw - ch) <= 0.2 * sp and area >= 0.5 * cw * ch):
            continue
        yc = y + ch / 2
        for q in (0, 1):
            if abs(yc - mids[q]) <= 0.3 * sp:
                dots[q].append(x + cw / 2)
    return dots


def ref_word_starts(stats, lab_owner, staves, win, sp):
    """ownership.word_starts of 1.2.5."""
    out: dict[int, int] = {}
    for o, st in enumerate(staves):
        a = win[st.system][0]
        comps = [c for c in range(1, len(stats))
                 if int(lab_owner[c]) in (o, D_LABEL)
                 and stats[c][1] + stats[c][3] <= st.top - 0.5 * sp
                 and stats[c][1] >= st.top - 6 * sp and stats[c][3] <= 3 * sp]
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


def ref_mark_bracket_tip(owner, labels, stats, n, grp, sp):
    """ownership.mark_bracket_tip of 1.2.5."""
    if len(grp) < 2:
        return
    top, x0 = grp[0], int(min(st.x0 for st in grp))
    y1, xa = int(top.top - 0.2 * sp), int(x0 + 1.5 * sp)
    for c in range(1, n):
        x, y, _, ch, _ = stats[c]
        if x >= x0 - 0.2 * sp or y >= y1 or y + ch < top.bottom:
            continue
        sel = labels[y:y1, x:xa] == c
        owner[y:y1, x:xa][sel] = ownership.D_CONNECTOR


def ref_finish_discard(res):
    """ownership._finish_discard of 1.2.5."""
    o = res.owner
    for code in DISCARD_NAMES:
        cnt = int((o == code).sum())
        if cnt:
            res.discard[code] = cnt
    if res.discard.get(OWN_DISCARD):
        res.gate.append(f"{res.discard[OWN_DISCARD]} px unclassified discard")
    if (o == OWN_NONE).sum() != o.size - res.ink_px:
        res.gate.append("ink without owner")


def ref_gate_classes(owner):
    """The mask of ownership._gate_discards of 1.4.0."""
    return np.isin(owner, GATE_CLASSES)


def ref_paint_window(owner, kept, staves, win, sp):
    """Step 4b of ownership._paint_owners of 1.4.0: one pass per staff."""
    w = owner.shape[1]
    for i, st in enumerate(staves):
        a_, b_ = win[st.system]
        zb = max(0, int(a_ - BRACKET_ZONE_SP * sp))
        for c0, c1, code in ((0, zb, D_EDGE), (zb, max(0, int(a_)), D_BRACKET), (min(w, int(b_) + 1), w, D_EDGE)):
            if c1 > c0:
                blk = owner[:, c0:c1]
                blk[(blk == i) & ~kept[:, c0:c1]] = code


def ref_owner_colours(o, nstaves):
    """The first lines of analysis.preview_page of 1.2.5."""
    h, w = o.shape
    img = np.full((h, w, 3), 255, np.uint8)
    for i in range(nstaves):
        img[o == i] = analysis.PALETTE[i % len(analysis.PALETTE)][::-1]
    img[o >= OWN_HEADER_BASE] = (60, 90, 120)
    img[(o <= -2) & (o >= D_BARNUM)] = (190, 190, 190)
    img[(o == D_NOISE) | (o == D_EDGE)] = (225, 225, 225)
    return img


def ref_analysis_modules(pkg, root="ownership"):
    """stagecache.analysis_modules of 1.2.5 (ast.walk)."""
    seen: set[str] = set()
    todo = [root]
    while todo:
        name = todo.pop()
        if name in seen or not (pkg / f"{name}.py").is_file():
            continue
        seen.add(name)
        tree = ast.parse((pkg / f"{name}.py").read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if isinstance(node, ast.ImportFrom) and node.level == 1:
                if node.module:
                    todo.append(node.module.split(".")[0])
                else:
                    todo.extend(a.name for a in node.names)
    return sorted(seen)


def ref_relative_imports(tree):
    """The import scan of stagecache.analysis_modules of 1.2.5, for one tree."""
    out = []
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom) and node.level == 1:
            if node.module:
                out.append(node.module.split(".")[0])
            else:
                out.extend(a.name for a in node.names)
    return out


def ref_source_hash(pkg):
    """stagecache.source_hash of 1.2.5."""
    h = hashlib.sha256()
    for name in ref_analysis_modules(pkg):
        h.update(name.encode() + b"\0" + (pkg / f"{name}.py").read_bytes() + b"\0")
    return h.hexdigest()


# ---------------------------------------------------------------- synthetic pages
def staves_for(rng, sp, k, x0s=None, frac=True):
    """k staves, lines sp apart; rows with a fraction when frac (0.5 or .37), integers else."""
    out = []
    top = 3.5 * sp + (0.37 if frac else 0.0)
    for i in range(k):
        x0 = int(x0s[i]) if x0s is not None else int(rng.integers(5, 40))
        lines = [top + j * sp for j in range(5)]
        if frac and i % 2:
            lines = [v + 0.5 for v in lines]
        out.append(Staff(page=0, idx=i, lines=lines, x0=x0, x1=int(x0 + rng.integers(200, 400)), system=i // 2))
        top += (4 + float(rng.choice([2.0, 3.0, 4.5]))) * sp
    return out


def edges(values):
    """Integers on and next to each bound: floor - 1 .. ceil + 1 (a bound that is an integer is hit exactly)."""
    out = set()
    for v in values:
        f = int(np.floor(v))
        out.update((f - 1, f, f + 1, f + 2))
    return sorted(out)


def stats_on_bounds(rng, staves, sp, n, w=None):
    """n - 1 components (row 0 the background) whose x, y, w, h take values on the bounds of the tests."""
    ys, xs, hs, ws = [], [], [], []
    for st in staves:
        ys += edges([st.top - BAND_MARGIN * sp, st.bottom + BAND_MARGIN * sp, st.top - LABEL_ABOVE_SP * sp,
                     st.top + 0.3 * sp, st.top - 0.2 * sp, st.top - 0.5 * sp, st.top - 6 * sp,
                     st.top - BARNUM_ZONE_SP * sp, st.top - 2.5 * sp, st.bottom + 1.5 * sp, st.lines[1], st.lines[2]])
        xs += edges([st.x0 - 0.3 * sp, st.x0 - 0.5 * sp, st.x0 + 16 * sp, st.x0 - 1.0 * sp, st.x1, st.x0 - 0.2 * sp,
                     st.x0 + 1.5 * sp])
    hs = edges([2.6 * sp, 0.7 * sp, 2.4 * sp, 3 * sp, 0.2 * sp, 0.5 * sp, sp]) + [1, 2, int(4 * sp), int(12 * sp)]
    ws = edges([1.6 * sp, THIN_VERTICAL_SP * sp, BRACKET_MAX_SP * sp, 0.2 * sp, 0.7 * sp]) + [1, int(20 * sp)]
    ys = [v for v in ys if v >= 0] or [0]
    xs = [v for v in xs if v >= 0] or [0]
    st = np.zeros((n, 5), np.int32)
    st[0] = (0, 0, w or 1000, 1000, 10 ** 6)
    for c in range(1, n):
        cw, ch = int(rng.choice(ws)), int(rng.choice(hs))
        if rng.random() < 0.3:              # a dot: square, filled
            cw = ch = int(rng.choice(edges([0.2 * sp, 0.5 * sp, 0.7 * sp])))
        y = int(rng.choice(ys)) - (ch - 1 if rng.random() < 0.3 else 0)
        st[c] = (int(rng.choice(xs)), max(0, y), max(1, cw), max(1, ch),
                 int(rng.choice([1, max(1, cw * ch // 2), cw * ch, int(0.06 * sp * sp)])))
    return st


def page_for(rng, sp, k, n):
    staves = staves_for(rng, sp, k, frac=bool(rng.integers(2)))
    stats = stats_on_bounds(rng, staves, sp, n)
    h = int(staves[-1].bottom + 10 * sp)
    w = int(max(s.x1 for s in staves) + 30 * sp)
    labels = rng.integers(0, max(2, n), size=(h, w)).astype(np.int32)
    return staves, stats, labels


def bands_of(staves, sp):
    return [(st.top - BAND_MARGIN * sp, st.bottom + BAND_MARGIN * sp) for st in staves]


class TestOwnershipLoops(unittest.TestCase):
    """The loops over components of analyse_page and its helpers (D1, D6): new == 1.2.5."""

    def pages(self, count=40):
        rng = np.random.default_rng(1206)
        for t in range(count):
            sp = SPS[t % len(SPS)]
            k = 1 + t % 5
            n = (1, 2, 3, 50, 400)[t % 5]
            yield rng, sp, *page_for(rng, sp, k, n)

    def test_band_pass(self):
        for rng, sp, staves, stats, labels in self.pages():
            n = len(stats)
            lo_a = np.full(n, OWN_NONE, np.int64)
            lo_b = lo_a.copy()
            st_a, st_b = copy.deepcopy(staves), copy.deepcopy(staves)
            rev_a, rev_b = [], []
            want = ref_band_pass(n, stats, labels, lo_a, st_a, bands_of(st_a, sp), sp, rev_a)
            got = ownership._band_pass(n, stats, labels, lo_b, st_b, bands_of(st_b, sp), sp, rev_b)
            self.assertEqual(want[0], got[0])
            self.assertEqual(want[1], got[1])
            self.assertEqual(list(want[2].items()), list(got[2].items()))
            self.assertEqual(lo_a.tobytes(), lo_b.tobytes())
            self.assertEqual(rev_a, rev_b)
            self.assertEqual([s.brace for s in st_a], [s.brace for s in st_b])

    def test_band_pass_ties_take_the_first_staff(self):
        # a component whose centre row lies exactly between two staff centres: np.argmin takes the first
        rng = np.random.default_rng(3)
        staves = staves_for(rng, 10.0, 2, x0s=[50, 50], frac=False)
        mid = (staves[0].top + staves[0].bottom + staves[1].top + staves[1].bottom) / 4
        stats = np.array([(0, 0, 900, 900, 1), (10, int(mid) - 2, 5, 5, 25), (10, int(mid) - 3, 5, 6, 30)], np.int32)
        labels = np.zeros((900, 900), np.int32)
        for which in (ref_band_pass, ownership._band_pass):
            lo = np.full(3, OWN_NONE, np.int64)
            out = which(3, stats, labels, lo, copy.deepcopy(staves), bands_of(staves, 10.0), 10.0, [])
            if which is ref_band_pass:
                want = (out, lo.copy())
            else:
                self.assertEqual(list(want[0][2].items()), list(out[2].items()))
                self.assertEqual(want[1].tobytes(), lo.tobytes())

    def test_labels_above(self):
        for rng, sp, staves, stats, labels in self.pages():
            n = len(stats)
            lo = rng.choice([OWN_NONE, D_LABEL, 0, 1, 2, 7, OWN_HEADER_BASE], size=n).astype(np.int64)
            self.assertEqual(ref_labels_above(n, stats, lo, staves, sp), ownership._labels_above(n, stats, lo, staves, sp))
            self.assertEqual(list(ref_labels_above(n, stats, lo, staves, sp)[1].items()),
                             list(ownership._labels_above(n, stats, lo, staves, sp)[1].items()))

    def test_barnum_candidates(self):
        for rng, sp, staves, stats, labels in self.pages():
            n = len(stats)
            top = staves[0]
            z0, z1 = top.top - BARNUM_ZONE_SP * sp, top.top - 0.2 * sp
            self.assertEqual(ref_barnum_candidates(n, stats, top, z0, z1, sp),
                             ownership._barnum_candidates(n, stats, top, z0, z1, sp))

    def test_in_word(self):
        for rng, sp, staves, stats, labels in self.pages():
            n = len(stats)
            for _ in range(8):
                if n <= 1:
                    self.assertFalse(ownership._in_word(n, stats, [], set(), (0, 0, 1, 1), sp))
                    break
                members = sorted(set(rng.integers(1, n, size=int(rng.integers(1, 4))).tolist()))
                cset = set(members) | set(rng.integers(1, n, size=int(rng.integers(0, 5))).tolist())
                gx0 = int(min(stats[c][0] for c in members))
                gy0 = int(min(stats[c][1] for c in members))
                gx1 = int(max(stats[c][0] + stats[c][2] for c in members))
                gy1 = int(max(stats[c][1] + stats[c][3] for c in members))
                box = (gx0, gy0, gx1, gy1)
                self.assertEqual(ref_in_word(n, stats, members, cset, box, sp),
                                 ownership._in_word(n, stats, members, cset, box, sp))

    def test_staff_dots(self):
        for rng, sp, staves, stats, labels in self.pages():
            n = len(stats)
            lo = rng.choice([OWN_NONE, 0, 1, 2], size=n).astype(np.int64)
            like = ownership._dot_like(n, stats, sp)
            for st in staves:
                mids = [(st.lines[1] + st.lines[2]) / 2, (st.lines[2] + st.lines[3]) / 2]
                self.assertEqual(ref_staff_dots(n, stats, lo, st.idx, mids, sp),
                                 ownership._staff_dots(n, stats, lo, like, st.idx, mids, sp))

    def test_word_starts(self):
        for rng, sp, staves, stats, labels in self.pages():
            n = len(stats)
            lo = rng.choice([OWN_NONE, D_LABEL, 0, 1, 2], size=n).astype(np.int64)
            win = {st.system: (float(st.x0 - 2.0 * sp + 0.25), float(st.x1 + sp)) for st in staves}
            want = ref_word_starts(stats, lo, staves, win, sp)
            got = ownership.word_starts(stats, lo, staves, win, sp)
            self.assertEqual(list(want.items()), list(got.items()))

    def test_mark_bracket_tip(self):
        for rng, sp, staves, stats, labels in self.pages():
            n = len(stats)
            own_a = rng.integers(-3, 4, size=labels.shape).astype(np.int32)
            own_b = own_a.copy()
            ref_mark_bracket_tip(own_a, labels, stats, n, staves, sp)
            ownership.mark_bracket_tip(own_b, labels, stats, n, staves, sp)
            self.assertEqual(own_a.tobytes(), own_b.tobytes())

    def test_paint_owners_cuts_at_the_window_as_one_pass_per_staff_did(self):
        rng = np.random.default_rng(21)
        cut = 0
        for t in range(24):
            sp = float(rng.choice([8.0, 10.5]))
            staves = staves_for(rng, sp, int(rng.integers(1, 7)))
            if t % 4 == 3:                                       # a system whose staves are not side by side in the list
                for i, st in enumerate(staves):
                    st.system = i % 2
            h, w = int(staves[-1].bottom + 5 * sp), 460
            labels = rng.integers(0, 40, (h, w)).astype(np.int32)
            stats = np.zeros((40, 5), np.int32)
            lab_owner = rng.integers(-9, len(staves), 40)
            win = {s: (float(rng.uniform(-5, 90)), float(rng.uniform(300, 470))) for s in {st.system for st in staves}}
            letters = {int(c): 0 for c in rng.integers(1, 40, 3)}
            rest = rng.random((h, w)) < 0.7
            a = rng.integers(-3, len(staves), (h, w)).astype(np.int32)
            b = a.copy()
            mask = rest & (labels > 0)
            a[mask] = lab_owner[labels[mask]]
            before = a.copy()
            ref_paint_window(a, np.isin(labels, list(letters)), staves, win, sp)
            ownership._paint_owners(b, rest, labels, stats, lab_owner, staves, [], win, letters, [], sp, 2)
            self.assertEqual(a.tobytes(), b.tobytes())
            cut += int((a != before).sum())
        self.assertGreater(cut, 1000)

    def test_gate_discards_looks_at_the_same_pixels(self):
        rng = np.random.default_rng(22)
        codes = [0, 3, OWN_HEADER_BASE + 1, OWN_NONE, -40, *DISCARD_NAMES]
        for t in range(20):
            shape = ((1, 1), (6, 9), (45, 31))[t % 3]
            o = rng.choice(codes if t % 2 else [0, OWN_NONE, D_BRACKET], size=shape).astype(np.int32)
            res = PageResult(0, shape, 10.0, 2, 0.0, 0.0, [], [], o)
            want = ref_gate_classes(o)
            with mock.patch.object(ownership, "staff_tracks", return_value=[]) as tracks:
                ownership._gate_discards(res, o != OWN_NONE, 2, 10.0)
            if not want.any():
                tracks.assert_not_called()
                continue
            got = tracks.call_args.args[0]
            self.assertEqual((got.dtype, got.shape, got.tobytes()), (want.dtype, want.shape, want.tobytes()))
            self.assertTrue(got.flags.c_contiguous)

    def test_finish_discard(self):
        rng = np.random.default_rng(9)
        codes = sorted(DISCARD_NAMES) + [OWN_NONE, -12, -40, 0, 3, OWN_HEADER_BASE + 2]
        for t in range(30):
            shape = ((1, 1), (7, 5), (40, 33))[t % 3]
            pick = codes if t % 2 else rng.choice(codes, size=3)
            o = rng.choice(pick, size=shape).astype(np.int32)
            a = PageResult(0, shape, 10.0, 2, 0.0, 0.0, [], [], o)
            a.ink_px = int(rng.integers(0, o.size + 1)) if t % 4 else int((o != OWN_NONE).sum())
            b = copy.deepcopy(a)
            ref_finish_discard(a)
            ownership._finish_discard(b)
            self.assertEqual(list(a.discard.items()), list(b.discard.items()))
            self.assertEqual(a.gate, b.gate)


class TestLabelMask(unittest.TestCase):
    """accel.label_mask == np.isin for label images (D2)."""

    def test_random_label_images(self):
        rng = np.random.default_rng(5)
        for t in range(200):
            shape = ((1, 1), (1, 9), (9, 1), (13, 21), (64, 48))[t % 5]
            n = int(rng.integers(1, 60))
            lab = rng.integers(0, n, size=shape).astype(np.int32)
            if t % 7 == 0:
                lab = lab[::2, 1:]          # a view that is not contiguous
            kind = t % 6
            ids = ([] if kind == 0 else list(range(n)) if kind == 1
                   else rng.integers(0, n + 5, size=int(rng.integers(1, 12))).tolist())
            if kind == 3:
                ids = ids + ids             # repeats
            if kind == 4:
                ids = np.array(ids, np.int64)
            if kind == 5:
                ids = set(ids)
            want = np.isin(lab, list(ids) if isinstance(ids, set) else ids)
            got = accel.label_mask(lab, ids)
            self.assertEqual(got.dtype, np.bool_)
            self.assertEqual(want.shape, got.shape)
            self.assertEqual(want.tobytes(), got.tobytes())

    def test_empty_image_and_negative_ids(self):
        lab = np.zeros((0, 4), np.int32)
        self.assertEqual(accel.label_mask(lab, [1, 2]).shape, (0, 4))
        lab = np.array([[0, 1, 2]], np.int32)
        self.assertEqual(accel.label_mask(lab, [-1, 2]).tolist(), np.isin(lab, [-1, 2]).tolist())

    def test_the_engine_has_no_isin_on_a_label_image(self):
        # np.isin stays only where the image holds owner codes (negative values): markcopy, strips, the gate
        left = []
        for f in sorted(Path(LIB, "partitor").glob("*.py")):
            for i, line in enumerate(f.read_text(encoding="utf-8").splitlines(), 1):
                if "np.isin(" in line and not line.lstrip().startswith(("#", '"')) and f.name != "accel.py":
                    left.append(f"{f.name}:{i}")
        self.assertEqual(len(left), 3, left)
        for where in left:
            self.assertTrue(where.split(":")[0] in ("markcopy.py", "strips.py", "ownership.py"), where)


class TestPreviewColours(unittest.TestCase):
    """analysis._owner_colours == the masks of 1.2.5, and preview_page writes the same PNG bytes (D5)."""

    def test_owner_colours(self):
        rng = np.random.default_rng(12)
        codes = list(range(-14, 12)) + [OWN_HEADER_BASE - 1, OWN_HEADER_BASE, OWN_HEADER_BASE + 7, 2 ** 31 - 1, -2 ** 31]
        for t in range(40):
            shape = ((1, 1), (5, 9), (31, 17))[t % 3]
            o = rng.choice(codes, size=shape).astype(np.int32)
            for nst in (0, 1, 3, 9, 20):
                self.assertEqual(ref_owner_colours(o, nst).tobytes(), analysis._owner_colours(o, nst).tobytes())

    def test_preview_png_bytes(self):
        rng = np.random.default_rng(13)
        staves = staves_for(rng, 12.0, 3, x0s=[80, 80, 80], frac=True)
        h, w = 600, 700
        o = rng.choice([OWN_NONE, OWN_NONE, OWN_NONE, 0, 1, 2, D_NOISE, D_EDGE, D_LABEL, OWN_HEADER_BASE + 1],
                       size=(h, w)).astype(np.int32)
        res = PageResult(0, (h, w), 12.0, 2, 0.0, 0.0, staves, [staves], o)
        res.review = [(100, 120, 30, 40, "cross-staff")]
        res.gate_boxes = [(0, 300, w, 50)]
        with tempfile.TemporaryDirectory() as d:
            a, b = Path(d, "a"), Path(d, "b")
            a.mkdir()
            b.mkdir()
            html_b = analysis.preview_page(res, [], b)
            orig = analysis._owner_colours
            try:
                analysis._owner_colours = ref_owner_colours
                html_a = analysis.preview_page(res, [], a)
            finally:
                analysis._owner_colours = orig
            self.assertEqual(html_a, html_b)
            self.assertEqual((a / "page-01.png").read_bytes(), (b / "page-01.png").read_bytes())

    def test_a_picture_that_cannot_be_written_is_an_error(self):
        """cv2.imwrite gave False and no error, and the proof had no pages. The bytes are the same."""
        import cv2
        staves = staves_for(np.random.default_rng(14), 12.0, 3, x0s=[80, 80, 80], frac=True)
        res = PageResult(0, (600, 700), 12.0, 2, 0.0, 0.0, staves, [staves], np.zeros((600, 700), np.int32))
        with tempfile.TemporaryDirectory() as d:
            with self.assertRaises(FileNotFoundError):
                analysis.preview_page(res, [], Path(d, "none"))
            there = Path(d, "Zoë Δ")
            there.mkdir()
            analysis.preview_page(res, [], there)
            got = (there / "page-01.png").read_bytes()
            cv2.imwrite(str(Path(d, "x.png")), cv2.imread(str(there / "page-01.png")))
            self.assertEqual(got, Path(d, "x.png").read_bytes())


class TestSourceHash(unittest.TestCase):
    """stagecache: the import scan and the hash of 1.2.6 equal those of 1.2.5 (D4)."""

    def test_same_imports_for_every_module(self):
        for f in sorted(stagecache._PKG.glob("*.py")):
            tree = ast.parse(f.read_text(encoding="utf-8"))
            self.assertEqual(sorted(ref_relative_imports(tree)), sorted(stagecache._relative_imports(tree)), f.name)

    def test_tricky_syntax(self):
        src = '''
"""from .fake import x"""
from . import a, b
from .c import (d,
                e)
from .. import up
from .f.g import h
import os
s = "from .str_import import y"
def fn():
    from .inner import z
    class K:
        from .incls import q
        def m(self):
            if True:
                from .deep import r
            else:
                from .other import t
x = (lambda: None)
try:
    from .tryb import u
except ImportError:
    from .exc import v
else:
    from .tryelse import w
finally:
    from .fin import fi
for i in range(1):
    from .forb import fb
else:
    from .forelse import fe
while False:
    from .wh import wh
with open(__file__) as fh:
    from .wi import wi
match 1:
    case 1:
        from .mt import mt
async def af():
    async with x:
        from .aw import aw
    async for i in x:
        from .af import af2
'''
        tree = ast.parse(src)
        self.assertEqual(sorted(ref_relative_imports(tree)), sorted(stagecache._relative_imports(tree)))
        self.assertIn("deep", stagecache._relative_imports(tree))
        self.assertNotIn("fake", stagecache._relative_imports(tree))

    def test_same_module_list_and_hash(self):
        self.assertEqual(ref_analysis_modules(stagecache._PKG), stagecache.analysis_modules())
        self.assertEqual(ref_source_hash(stagecache._PKG), stagecache.source_hash())
        self.assertEqual(stagecache.source_hash(), stagecache.source_hash())


class TestHwindowViews(unittest.TestCase):
    """vision._hwindow with a platform morph function: the bool image goes in as its bytes, the answer is read as bool
    without a copy, and the pixels equal the numpy code (D3)."""

    def test_views_and_pixels(self):
        seen = []

        def fake(src, mode, kernel):
            seen.append((src.dtype, src.base is not None))
            return cv2.morphologyEx(np.ascontiguousarray(src), {0: cv2.MORPH_ERODE, 1: cv2.MORPH_DILATE}[mode], kernel,
                                    borderType=cv2.BORDER_CONSTANT, borderValue=255 if mode == 0 else 0)

        rng = np.random.default_rng(21)
        old = accel.ACCEL["morph"]
        try:
            for t in range(30):
                a = rng.random((int(rng.integers(1, 30)), int(rng.integers(1, 60)))) < 0.6
                if t % 5 == 0:
                    a = a[:, ::2]                   # not contiguous: the copy of 1.2.5
                for length in (1, 2, 3, 8, 17):
                    for ink in (True, False):
                        accel.ACCEL["morph"] = None
                        want = vision._hwindow(a, length, ink)
                        accel.ACCEL["morph"] = fake
                        got = vision._hwindow(a, length, ink)
                        self.assertEqual(got.dtype, np.bool_)
                        self.assertEqual(np.asarray(want, bool).tobytes(), got.tobytes())
        finally:
            accel.ACCEL["morph"] = old
        self.assertTrue(any(view for _, view in seen))
        self.assertTrue(all(dt == np.uint8 for dt, _ in seen))


# ---- 1.7.4: rotate, dewarp and binarize of npkernels against the code of vision in 1.7.3
def ref_rotate(grey, a, b):
    """the loop of vision.rotate: 256 rows a step, int64"""
    h, w = grey.shape
    sh = 30 + 1 - vision.SUB_BITS
    half = 1 << (sh - 1)
    dx = 2 * np.arange(w, dtype=np.int64) - w
    out = np.empty_like(grey)
    for y0 in range(0, h, 256):
        dy = 2 * np.arange(y0, min(h, y0 + 256), dtype=np.int64)[:, None] - h
        X = (a * dx[None, :] - b * dy + (w << 30) + half) >> sh
        Y = (b * dx[None, :] + a * dy + (h << 30) + half) >> sh
        out[y0:y0 + dy.shape[0]] = vision._sample(grey, X, Y)
    return out


def ref_dewarp(grey, ya, da):
    """the loop of vision.dewarp: np.interp for each column, then the samples"""
    h, w = grey.shape
    rows = np.arange(h, dtype=np.float32)
    mapy = np.empty((h, w), np.float32)
    for x in range(w):
        mapy[:, x] = rows + np.interp(rows, ya, da[:, x])
    X = np.arange(w, dtype=np.int64)[None, :] << vision.SUB_BITS
    out = np.empty_like(grey)
    for y0 in range(0, h, 256):
        Y = np.rint(mapy[y0:y0 + 256].astype(np.float64) * (1 << vision.SUB_BITS)).astype(np.int64)
        out[y0:y0 + Y.shape[0]] = vision._sample(grey, np.broadcast_to(X, Y.shape), Y)
    return out


def ref_binarize(norm, otsu, guard):
    """the last lines of vision.binarize: the Sauvola window of the whole page"""
    return (norm < otsu) | (vision.sauvola(norm) & (norm < guard))


class TestNumpyKernels(unittest.TestCase):
    """npkernels.rotate, dewarp and binarize: the bytes of the code before 1.7.4 (the reference functions)."""

    def pages(self, seed, n, low=1, high=200):
        """n pages: noise, print on white paper, and print on grey paper; sizes low to high, and around the step of 32 rows"""
        rng = np.random.default_rng(seed)
        for i in range(n):
            h, w = (int(v) for v in rng.integers(low, high, 2))
            if i % 4 == 0:
                h = max(low, int(rng.choice([31, 32, 33, 63, 64, 65, 96])))
            page = np.full((h, w), 255, np.uint8)
            if i % 3 == 0:
                page = rng.integers(0, 256, (h, w), np.uint8)
            else:
                for _ in range(10):
                    y, x = int(rng.integers(0, h)), int(rng.integers(0, w))
                    page[y:y + int(rng.integers(1, 9)), x:x + int(rng.integers(1, 50))] = rng.integers(0, 255)
                if i % 3 == 2:
                    page = np.minimum(page, rng.integers(225, 256, (h, w), np.uint8))
                page = cv2.blur(page, (3, 3)) if min(h, w) > 3 else page
            yield rng, page

    def same(self, got, want, *what):
        self.assertEqual((got.dtype, got.shape), (want.dtype, want.shape), what)
        self.assertEqual(got.tobytes(), want.tobytes(), what)

    def test_rotate(self):
        for i, (rng, page) in enumerate(self.pages(31, 120)):
            deg = (0.05, -0.05, 1.3, -2.9, 45.0, 90.0, 180.0, -7.0)[i % 8] if i % 2 else float(rng.uniform(-3, 3))
            a, b = (round(f(math.radians(deg)) * (1 << 30)) for f in (math.cos, math.sin))
            self.same(npkernels.rotate(page, a, b), ref_rotate(page, a, b), page.shape, deg)

    def test_rotate_of_a_white_and_of_a_black_page(self):
        a, b = (round(f(math.radians(1.7)) * (1 << 30)) for f in (math.cos, math.sin))
        for grey in (0, 255):
            page = np.full((70, 90), grey, np.uint8)
            self.same(npkernels.rotate(page, a, b), ref_rotate(page, a, b), grey)
        self.assertTrue((npkernels.rotate(page, a, b) == 255).all())

    def test_dewarp(self):
        for i, (rng, page) in enumerate(self.pages(32, 160)):
            h, w = page.shape
            n = i % 5 + 1
            if i % 2:                              # rows of tracks on whole numbers: a row exactly on a track
                ya = np.sort(rng.choice(np.arange(-4, h + 12), n, replace=False)).astype(np.float64)
            else:
                ya = np.sort(rng.uniform(-5, h + 5, n))
            amp = (0.4, 3.0, 25.0, 400.0)[i % 4]   # 400: far outside the page
            da = np.array([amp * np.sin(np.arange(w) / rng.uniform(9, 90) + rng.uniform(0, 6)) for _ in range(n)])
            self.assertTrue((np.diff(ya) > 0).all())
            self.same(npkernels.dewarp(page, ya, da), ref_dewarp(page, ya, da), page.shape, n, amp)

    def test_dewarp_takes_only_finite_rows_that_increase(self):
        page = np.zeros((40, 30), np.uint8)
        flat = np.zeros((2, 30))
        for ya in ([5.0, 5.0], [9.0, 5.0], [5.0, float("nan")], [5.0, float("inf")]):
            self.assertIsNone(npkernels.dewarp(page, np.array(ya), flat), ya)
        self.assertIsNone(npkernels.dewarp(page, np.array([5.0, 9.0]), flat + float("nan")))
        self.assertIsNone(npkernels.dewarp(page, np.zeros(0), flat[:0]))

    def test_vision_dewarp_of_two_tracks_at_one_row_is_the_loop(self):
        rng = np.random.default_rng(33)
        page = rng.integers(0, 256, (90, 80), np.uint8)
        fits = [40 + 5 * np.sin(np.arange(80) / 9.0), 40 + 5 * np.sin(np.arange(80) / 9.0)]
        with mock.patch.object(vision, "track_fit", lambda t, w: fits[t]):
            got, dmax = vision.dewarp(page, [0, 1], 80, 90)
        mean = float(np.mean(fits[0]))
        self.same(got, ref_dewarp(page, np.array([mean, mean]), np.array([f - mean for f in fits])))
        self.assertGreater(dmax, 4)

    def test_binarize(self):
        for i, (rng, page) in enumerate(self.pages(34, 150, low=41, high=170)):
            otsu = int(cv2.threshold(page, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)[0])
            for o, guard in ((otsu, vision.PAPER_GUARD), (int(rng.integers(0, 256)), 230), (240, 230), (0, 256), (0, 0)):
                self.same(npkernels.binarize(page, o, guard), ref_binarize(page, o, guard), page.shape, o, guard)

    def test_binarize_leaves_a_page_smaller_than_the_window(self):
        page = np.random.default_rng(35).integers(0, 256, (90, 90), np.uint8)
        for shape in ((40, 90), (90, 40), (40, 40), (1, 1)):
            small = page[:shape[0], :shape[1]].copy()
            self.assertIsNone(npkernels.binarize(small, 128, 230))
            otsu = int(cv2.threshold(small, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)[0])
            with mock.patch.dict(accel.ACCEL, {k: None for k in accel.ACCEL}):
                self.same(vision.binarize(small), ref_binarize(small, otsu, vision.PAPER_GUARD), shape)
        for shape in ((41, 41), (41, 90), (42, 60)):
            part = page[:shape[0], :shape[1]].copy()
            self.same(npkernels.binarize(part, 128, 230), ref_binarize(part, 128, 230), shape)

    def test_vision_asks_the_numpy_form_with_the_arguments_of_the_hook(self):
        page = cv2.blur(np.random.default_rng(36).integers(0, 256, (80, 70), np.uint8), (5, 5))
        asked = []

        def spy(name):
            real = getattr(npkernels, name)
            return mock.patch.object(npkernels, name, lambda *a: (asked.append((name, a[1:])), real(*a))[1])
        with mock.patch.dict(accel.ACCEL, {k: None for k in accel.ACCEL}), spy("rotate"), spy("binarize"):
            vision.rotate(page, 1.0)
            vision.binarize(page)
        otsu = int(cv2.threshold(page, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)[0])
        self.assertEqual(asked, [("rotate", (round(math.cos(math.radians(1)) * (1 << 30)), round(math.sin(math.radians(1)) * (1 << 30)))),
                                 ("binarize", (otsu, vision.PAPER_GUARD))])


class TestOneBlasThread(unittest.TestCase):
    """1.7.4: the entry points set OPENBLAS_NUM_THREADS=1 before numpy is loaded; a value of the operator stays."""

    CODE = """import os, runpy, sys
seen = []
class Watch:
    def find_spec(self, name, path=None, target=None):
        if name in ("numpy", "partitor.cli_main"):
            seen.append(os.environ.get("OPENBLAS_NUM_THREADS"))
sys.meta_path.insert(0, Watch())
runpy.run_path(sys.argv[1], run_name="not_main")
print(seen[0], os.environ["OPENBLAS_NUM_THREADS"])"""

    def run_entry(self, path, **env):
        clean = {k: v for k, v in os.environ.items() if k != "OPENBLAS_NUM_THREADS"}
        root = Path(LIB).parent
        clean["PYTHONPATH"] = os.pathsep.join([LIB, str(root / "platforms" / "windows")])
        r = subprocess.run([sys.executable, "-c", self.CODE, str(root / path)], capture_output=True, text=True, env={**clean, **env})
        self.assertEqual(r.returncode, 0, r.stderr[-1500:])
        return r.stdout.split()

    def test_each_entry_point(self):
        for path in ("lib/partitor-engine", "lib/partitor/__main__.py", "platforms/windows/partitor_windows/__main__.py"):
            self.assertEqual(self.run_entry(path), ["1", "1"], path)
            self.assertEqual(self.run_entry(path, OPENBLAS_NUM_THREADS="3"), ["3", "3"], path)


# ---- 1.7.5: the lines of text of a loop are read by one tesseract process
class TestOcrAhead(unittest.TestCase):
    """vision.ocr_ahead and ocr_line: the texts of one process a line, whatever happens to the process of the list."""

    def setUp(self):
        for p in (mock.patch.dict(vision._TESS, {"path": "/usr/bin/tesseract", "runner": None}),
                  mock.patch.dict(config.TUNE, {"ocr_languages": "eng"})):
            p.start()
            self.addCleanup(p.stop)
        vision.ocr_forget()
        self.addCleanup(vision.ocr_forget)
        self.calls = []

    def crops(self, n):
        """n different crops; the number of ink columns of crop i is i + 1"""
        out = []
        for i in range(n):
            ink = np.zeros((9, n + 6), bool)
            ink[2:7, 3:4 + i] = True
            out.append(ink)
        return out

    def tesseract(self, end=b"\f", code=0, change=None, fault=None, word=b""):
        """a stand-in for subprocess.run: the text of an image is word and its number of ink columns.
        end: after the last page."""
        def text(png):
            img = cv2.imdecode(np.frombuffer(png, np.uint8), cv2.IMREAD_GRAYSCALE)
            return b"%sn%d \n" % (word, int((img == 0).any(axis=0).sum()))

        def run(cmd, input=None, capture_output=False, timeout=None):
            self.calls.append(cmd)
            if cmd[1] == "stdin":
                return mock.Mock(stdout=text(input), returncode=0)
            names = Path(cmd[1]).read_text(encoding="utf-8").splitlines()
            self.folder = Path(cmd[1]).parent
            self.timeout = timeout
            if fault is not None:
                raise fault
            texts = [text(Path(n).read_bytes()) for n in names]
            return mock.Mock(stdout=b"\f".join(change(texts) if change else texts) + end, returncode=code)
        return mock.patch.object(vision.subprocess, "run", run)

    def singles(self):
        return sum(c[1] == "stdin" for c in self.calls)

    def test_one_process_reads_all_lines(self):
        for end in (b"\f", b""):                   # a form feed after each page, or only between two
            self.calls.clear()
            vision.ocr_forget()
            with self.tesseract(end):
                crops = self.crops(5)
                vision.ocr_ahead(crops)
                self.assertEqual(len(self.calls), 1)
                self.assertEqual(self.calls[0][2:], ["stdout", "--psm", "7"])
                self.assertEqual([vision.ocr_line(c) for c in crops], ["n1", "n2", "n3", "n4", "n5"])
                self.assertEqual(vision.ocr_line(crops[2]), "n3")                # a line may be read again
            self.assertEqual(len(self.calls), 1)
            self.assertFalse(self.folder.exists())
        self.assertEqual(self.timeout, 55)

    def test_lines_without_text_keep_their_place(self):
        for texts in ([b"a\n", b"", b"b\n"], [b"", b"a\n", b"b\n"], [b"a\n", b"b\n", b""], [b"", b"", b""]):
            for end in (b"\f", b""):
                vision.ocr_forget()
                self.calls.clear()
                with self.tesseract(end, change=lambda _, t=texts: t):
                    crops = self.crops(3)
                    vision.ocr_ahead(crops)
                    self.assertEqual([vision.ocr_line(c) for c in crops], [t.decode().strip() for t in texts], (texts, end))
                self.assertEqual(len(self.calls), 1)

    def test_digits_and_languages_are_part_of_the_key(self):
        with self.tesseract():
            crops = self.crops(2)
            config.TUNE["ocr_languages"] = "eng+deu"
            vision.ocr_ahead(crops, digits=True)
            self.assertEqual(self.calls[0][3:], ["--psm", "7", "-c", "tessedit_char_whitelist=0123456789"])
            vision.ocr_ahead(crops)
            self.assertEqual(self.calls[1][3:], ["--psm", "7", "-l", "eng+deu"])
            for c in crops:
                vision.ocr_line(c)
                vision.ocr_line(c, digits=True)
            self.assertEqual(self.singles(), 0)
            config.TUNE["ocr_languages"] = "eng"
            self.assertEqual(vision.ocr_line(crops[1]), "n2")
            self.assertEqual(self.singles(), 1)                                  # not read with these languages

    def test_after_a_fault_each_line_gets_its_own_process(self):
        faults = (dict(code=1), dict(change=lambda t: t[:-1], end=b""), dict(change=lambda t: t + [b"x"]),
                  dict(fault=OSError("no memory")), dict(fault=subprocess.TimeoutExpired("tesseract", 40)))
        for kw in faults:
            self.calls.clear()
            with self.tesseract(**kw):
                crops = self.crops(3)
                vision.ocr_ahead(crops)
                self.assertEqual(vision._AHEAD, {}, kw)
                self.assertEqual([vision.ocr_line(c) for c in crops], ["n1", "n2", "n3"], kw)
            self.assertEqual((len(self.calls), self.singles()), (4, 3), kw)
            self.assertFalse(self.folder.exists(), kw)

    def test_when_nothing_is_read_ahead(self):
        two = self.crops(2)
        empty = np.zeros((5, 5), bool)
        with self.tesseract():
            for crops in ([], two[:1], [two[0], two[0].copy()], [two[0], empty, np.zeros((0, 4), bool)]):
                vision.ocr_ahead(crops)
            with mock.patch.dict(vision._TESS, {"path": None}):
                vision.ocr_ahead(two)
            with mock.patch.dict(vision._TESS, {"runner": lambda gray, digits: "r"}):
                vision.ocr_ahead(two)
                self.assertEqual(vision.ocr_line(two[0]), "r")
        self.assertEqual((self.calls, vision._AHEAD), ([], {}))

    @unittest.skipIf(not os.path.exists("/usr/bin/tesseract"), "tesseract is missing")
    def test_the_real_tesseract_reads_the_same_in_a_list(self):
        doc = pymupdf.open()
        page = doc.new_page(width=420, height=300)
        words = ["Violino I", "(Tenore II)", "Basso continuo", "12", "Flauto traverso", "105", "Alto.", "Allegro ma non troppo"]
        crops = []
        for i, word in enumerate(words):
            page.insert_text((10, 30 + 34 * i), word, fontsize=20, fontname="tiro")
        pm = page.get_pixmap(dpi=150, colorspace=pymupdf.csGRAY)
        ink = np.frombuffer(pm.samples, np.uint8).reshape(pm.height, pm.width) < 128
        k = 150 / 72
        for i in range(len(words)):
            crops.append(ink[int((8 + 34 * i) * k):int((37 + 34 * i) * k)])
        real, seen = subprocess.run, []

        def run(cmd, **kw):
            seen.append(cmd[1])
            return real(cmd, **kw)
        for digits in (False, True):
            vision.ocr_forget()
            single = [vision.ocr_line(c, digits) for c in crops]
            with mock.patch.object(vision.subprocess, "run", run):
                vision.ocr_ahead(crops, digits)
                ahead = [vision.ocr_line(c, digits) for c in crops]
                vision.ocr_forget()
                vision.ocr_ahead(crops[::-1], digits)                            # no line changes the next one
                back = [vision.ocr_line(c, digits) for c in crops]
            self.assertEqual((ahead, back), (single, single))
            self.assertEqual((len(seen), "stdin" in seen), (2, False))
            seen.clear()
        self.assertEqual(single[3], "12")

    def test_a_page_with_and_without_reading_ahead(self):
        """analyse_page on a scan with labels and a title: the same result; the lines come from the list; the store is empty
        after the page."""
        with tempfile.TemporaryDirectory() as td:
            vec, scan = os.path.join(td, "v.pdf"), os.path.join(td, "s.pdf")
            make_score_pdf(vec)
            rasterize(vec, scan, dpi=150, angle=0.8, curve_px=9)

            def page():
                self.calls.clear()
                return ownership.analyse_page(pymupdf.open(scan)[0], 0, 200, 0)
            with self.tesseract(word=b"Voce "):
                got = page()
                one, listed = self.singles(), len(self.calls) - self.singles()
                self.assertEqual(vision._AHEAD, {})
                with mock.patch.object(vision, "ocr_ahead", lambda *a: None):
                    want = page()
        self.assertEqual(got.owner.tobytes(), want.owner.tobytes())
        self.assertEqual(repr([(s.label, s.x0, s.lines) for s in got.staves]), repr([(s.label, s.x0, s.lines) for s in want.staves]))
        self.assertEqual((got.anchors, got.num_boxes, got.gate, got.review), (want.anchors, want.num_boxes, want.gate, want.review))
        self.assertTrue(any(s.label for s in got.staves))
        self.assertGreaterEqual(listed, 1)
        self.assertLess(one + listed, self.singles())


if __name__ == "__main__":
    unittest.main()
