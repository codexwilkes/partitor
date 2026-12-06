# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Nathan Wilkes and partitor contributors
"""Re-flow of strips: move ink from one system into the previous one."""
from __future__ import annotations

import itertools
from dataclasses import replace as dc_replace

import numpy as np

from .hbars import MERGE_EDGE_SP, REST_BAR_DEFAULT, rest_bar_block
from .model import Strip
from .prefixes import PREFIX_STACK_SP, _diverge, _group_view, _same_stack, _staff_offs, _x0, find_prefixes


# =============================================================================
# Re-flow (DESIGN.md §4.2 item 2): offered when the print is small
# =============================================================================
def _restack(donor: Strip, target: Strip) -> Strip:
    """_restack -> the donor with each staff of a group moved up or down to the
    row it has in target (the lines of one scan lie a few px apart), so that
    the copied clef and key meet the music of target with the staff lines
    joined. The donor itself when the two stacks are the same already."""
    if _same_stack(donor, target):
        return donor
    h = donor.img.shape[0]
    lab = donor.staff_labels
    cuts = [0] + [(lab[m - 1][2] + lab[m][1]) // 2 for m in range(1, len(lab))] + [h]
    move = [t_ - d_ for t_, d_ in zip(_staff_offs(target), _staff_offs(donor))]

    def shift(a):
        out = np.zeros_like(a)
        for m, dy in enumerate(move):
            r0, r1 = int(cuts[m]), int(cuts[m + 1])
            a0, a1 = max(0, r0 + dy), min(h, r1 + dy)
            if a1 > a0:
                out[a0:a1] = a[a0 - dy:a1 - dy]
        return out
    num = None if donor.num_mask is None else shift(donor.num_mask)
    return dc_replace(donor, img=shift(donor.img), hdr=shift(donor.hdr), num_mask=num)


def _break_lines(widths: list[float], pre: float, W: float) -> list[int]:
    """Balanced line breaks: bar widths, prefix width, line width -> the
    index of the first bar of each line. Minimises the squared slack of
    every line but the last (a single bar wider than a line stands alone)."""
    n = len(widths)
    best = [0.0] + [float("inf")] * n
    prev = [0] * (n + 1)
    for j in range(1, n + 1):
        tot = pre
        for i in range(j, 0, -1):
            tot += widths[i - 1]
            if tot > W and i < j:
                break
            cost = 0.0 if j == n else (max(0.0, W - tot)) ** 2
            if best[i - 1] + cost < best[j]:
                best[j] = best[i - 1] + cost
                prev[j] = i - 1
    starts, j = [], n
    while j > 0:
        starts.append(prev[j])
        j = prev[j]
    return sorted(starts)


def _compose(pieces: list[tuple[Strip, int, int, bool]]) -> tuple[np.ndarray, np.ndarray, int]:
    """Join crops of strips side by side, aligned on the top staff line.
    pieces: (strip, x0, x1, keep header). -> (img, hdr, staff_top row)."""
    above = max(p[0].staff_top for p in pieces)
    below = max(p[0].img.shape[0] - p[0].staff_top for p in pieces)
    width = sum(p[2] - p[1] for p in pieces)
    img = np.zeros((above + below, width), bool)
    hdr = np.zeros_like(img)
    x = 0
    for s_, x0, x1, keep in pieces:
        y = above - s_.staff_top
        src, hsrc = s_.img, s_.hdr
        if s_.num_mask is not None:          # printed numbers: wrong place once re-flowed
            src, hsrc = src & ~s_.num_mask, hsrc & ~s_.num_mask
        part = src[:, x0:x1]
        hpart = hsrc[:, x0:x1]
        if not keep:
            part = part & ~hpart
            hpart = np.zeros_like(hpart)
        img[y:y + part.shape[0], x:x + part.shape[1]] |= part
        hdr[y:y + part.shape[0], x:x + part.shape[1]] |= hpart
        x += x1 - x0
    return img, hdr, above


def _starts_with_rest(s: Strip) -> bool:
    """_starts_with_rest -> True when the first bar of a line is a merged multi-bar
    rest. The left bracket of its H-bar stands at the end of the line's prefix
    (find_prefixes puts the gap after it), so the prefix is not a clean clef and
    key: copied to another line, it brings the bracket."""
    return bool(s.rest_labels) and bool(s.rest_counts) and s.rest_counts[0] > 1


def _join_rests(img: np.ndarray, hdr: np.ndarray, marks: list, labels: list,
                bars: list[tuple[int, int, int, int]], sp: float, top: int, bw: int,
                skip_first: bool, style: str = REST_BAR_DEFAULT) -> tuple[np.ndarray, np.ndarray, list, list]:
    """_join_rests -> (img, hdr, marks, labels) of a re-flowed line where each
    run of bars that hold only rests, and that come from two or more source
    lines, is one multi-bar rest: the two multi-bar rests that touch where two
    source lines meet ("2" and "6") become one ("8"). Runs inside one source line
    were merged already (merge_rest_bars). bars: per bar of the line (x0, x1,
    bars of rest it holds (0: it has notes), source line); x0 is where the
    bar starts, after its left barline; x1 is after its right barline. top: the
    row of the top staff line. skip_first: the first bar has its own clef; a run
    that starts there stays as it is. A run with no multi-bar rest among its bars
    (the staff rows are unknown) or with no saving stays as it is."""
    e = int(MERGE_EDGE_SP * sp)
    runs, cur = [], []
    for k, b in enumerate(bars):
        if b[2] > 0:
            cur.append(k)
        else:
            runs.append(cur)
            cur = []
    runs.append(cur)
    for run in reversed(runs):
        if len(run) < 2 or len({bars[k][3] for k in run}) < 2 or (skip_first and run[0] == 0):
            continue
        x0, x1 = bars[run[0]][0], bars[run[-1]][1]
        rows = sorted({r for cx, _, r in labels if x0 <= cx < x1})
        xa = x0 if run[0] == 0 else x0 - bw + e         # clear of the barline before the run
        xb = x1 - bw - e                                # and of the barline after it
        if not rows or xb <= xa:
            continue
        block = rest_bar_block(img, xa, xb, [int(round(top + r)) for r in rows], sp, style)
        if block is None:
            continue
        w, delta = block.shape[1], block.shape[1] - (xb - xa)
        n = sum(bars[k][2] for k in run)
        img = np.concatenate([img[:, :xa], block, img[:, xb:]], axis=1)
        hdr = np.concatenate([hdr[:, :xa], np.zeros((hdr.shape[0], w), bool), hdr[:, xb:]], axis=1)
        marks = [(mx if mx < xa else mx + delta, t) for mx, t in marks]
        labels = [(cx if cx < xa else cx + delta, *rest) for cx, *rest in labels if not xa <= cx < xb]
        labels += [(xa + w / 2.0, str(n), r) for r in rows]
        labels.sort()
    return img, hdr, marks, labels


def bar_ends(strips: list[Strip], bars: list[tuple[int, int]]) -> list[int | None]:
    """bar_ends -> the number of the last bar of each bar entry (line i, bar b) of a run: the
    number of the next entry less one, else its own number plus its merged rest (None when the
    lines carry no numbers)."""
    def first(i: int, b: int) -> int | None:
        s_ = strips[i]
        if b < len(s_.bar_nums):
            return int(s_.bar_nums[b])
        return None if s_.bar_no is None else int(s_.bar_no) + b
    starts = [first(i, b) for i, b in bars]
    out: list[int | None] = []
    for k, (i, b) in enumerate(bars):
        a = starts[k]
        nxt = starts[k + 1] if k + 1 < len(bars) else None
        if a is not None and nxt is not None and nxt > a:
            out.append(nxt - 1)
        elif a is not None:
            rc = strips[i].rest_counts
            out.append(a + max(1, int(rc[b]) if b < len(rc) else 1) - 1)
        else:
            out.append(None)
    return out


def forced_starts(widths: list[float], pre: float, W: float, cut_after: set) -> list[int]:
    """forced_starts -> _break_lines over the runs between the forced line ends: a line ends
    after each bar index in cut_after (a manual page break, 0.8.47)."""
    starts, a = [], 0
    for z in sorted(k + 1 for k in cut_after if 0 <= k < len(widths) - 1) + [len(widths)]:
        if z > a:
            starts += [a + x for x in _break_lines(widths[a:z], pre, W)]
            a = z
    return starts


def reflow(strips: list[Strip], W: float, pre: list | None = None,
           breaks: list | None = None) -> list[Strip]:
    """reflow -> new lines no wider than W (px, where possible), cut only
    at barlines. A continuation line starts with a copy of the clef and key
    signature of its source line (header text not copied). Lines that
    cannot be cut safely (no prefix found, not ending at a barline, two
    staves) stay whole. A movement always starts a new line; bars of two
    source lines join only when their prefixes are the same. breaks: bar
    numbers after which a page ends (`breaks`): a line ends after each, so the
    break can fall there (0.8.47; a bar number the lines do not carry is skipped)."""
    pre = find_prefixes(strips) if pre is None else pre
    bw = lambda s_: max(1, int(0.2 * s_.sp))         # barline width kept left
    donors: dict[int, int] = {}

    def donor(j: int) -> int:
        """The line whose clef and key a continuation of line j copies: the
        donor of find_prefixes, unless that line starts with a multi-bar rest
        (its prefix holds the left bracket of the H-bar). Then the nearest line of
        the same movement and staves with its own prefix and no such rest."""
        if j not in donors:
            k = pre[j][1]
            if _starts_with_rest(strips[k]):
                sp_ = strips[k].sp
                for q in sorted((q for q in range(len(strips)) if pre[q] is not None and pre[q][1] == q
                                 and not _starts_with_rest(strips[q])), key=lambda q: abs(q - j)):
                    lo, hi = min(q, j), max(q, j)
                    if any(strips[m].movement for m in range(lo + 1, hi + 1)):
                        break                            # a movement lies between: nothing nearer is the same
                    if _same_stack(strips[q], strips[k], PREFIX_STACK_SP) \
                       and _diverge(_group_view(strips[q]), _group_view(strips[k])) \
                       >= (pre[q][0] - _x0(strips[q])) - 0.5 * sp_:
                        k = q
                        break
            donors[j] = k
        return donors[j]
    units: list[list] = []        # runs of bars that may share lines
    for i, s_ in enumerate(strips):
        cut = pre[i] is not None and s_.ends_at_bar and len(s_.bars_x) >= 2
        cw = lambda j: pre[donor(j)][0]                 # copy width of line j
        if not cut:
            units.append([("whole", i)])
            continue
        # a line with a borrowed prefix keeps its own clef in its first
        # bar: that bar must start a line
        same = (units and units[-1][0][0] == "bar" and not s_.movement
                and pre[i][0] > 0)
        if same:
            j = units[-1][-1][1]
            dj, di = donor(j), donor(i)
            if abs((cw(j) - _x0(strips[dj])) - (cw(i) - _x0(strips[di]))) > 0.5 * s_.sp \
               or _diverge(_group_view(strips[dj]), _group_view(strips[di])) \
               < (cw(i) - _x0(strips[di])) - 0.5 * s_.sp \
               or not _same_stack(strips[j], s_):
                same = False
        if not same:
            units.append([])
        for b in range(len(s_.bars_x)):
            units[-1].append(("bar", i, b))
    out: list[Strip] = []
    for unit in units:
        if unit[0][0] == "whole":
            out.append(strips[unit[0][1]])
            continue
        bars = [(t[1], t[2]) for t in unit]

        def span(i, b):
            s_ = strips[i]
            x0 = pre[i][0] if b == 0 else s_.bars_x[b - 1] + bw(s_)
            if b == len(s_.bars_x) - 1:              # line end: whole final/repeat barline
                return x0, max(x0, s_.img.shape[1])
            x1 = min(s_.img.shape[1], s_.bars_x[b] + bw(s_))
            return x0, max(x0, x1)       # a barline inside the prefix: a bar with no width, not a negative one
        widths = [span(i, b)[1] - span(i, b)[0] for i, b in bars]
        i0 = bars[0][0]
        want = {int(x) for x in breaks or []}
        cut_after = {k for k, e in enumerate(bar_ends(strips, bars)) if e is not None and e in want}
        starts = forced_starts(widths, pre[donor(i0)][0], W, cut_after)
        for k, a in enumerate(starts):
            z = starts[k + 1] if k + 1 < len(starts) else len(bars)
            i, b = bars[a]
            s_ = strips[i]
            if b == 0:                               # real start: own clef, header
                pieces = [(s_, 0, pre[i][0], True)] if pre[i][0] > 0 else []
            else:                                    # continuation: copied clef + key
                k_ = donor(i)
                pieces = [(_restack(strips[k_], s_), 0, pre[k_][0], False)]
            for ii, bb in bars[a:z]:
                x0, x1 = span(ii, bb)
                pieces.append((strips[ii], x0, x1, True))
            img, hdr, top = _compose(pieces)
            # rehearsal marks move with their bars: a mark stands at the
            # barline before its bar (or the line start for bar 0); a copied
            # prefix carries none
            marks, labels, x = [], [], 0
            for n_, (ps, x0, x1, keep) in enumerate(pieces):
                lo = x0 - 2 * bw(ps) if n_ > 0 else 0
                hi = x1 - 2 * bw(ps)
                if n_ > 0 or keep:
                    for mx, t in ps.marks:
                        if (lo <= mx < hi) and not (n_ == 0 and mx >= x1):
                            marks.append((x + max(0, mx - x0), t))
                    for cx, *rest in ps.rest_labels:     # the count of a merged rest moves with its bar
                        if x0 <= cx < x1:
                            labels.append((x + cx - x0, *rest))
                x += x1 - x0
            rc = [strips[ii].rest_counts[bb] if bb < len(strips[ii].rest_counts) else 0
                  for ii, bb in bars[a:z]]          # a rest at the start and at the end of the line
            xs = list(itertools.accumulate((p[2] - p[1] for p in pieces), initial=0))
            n_pre = len(pieces) - len(rc)
            img, hdr, marks, labels = _join_rests(
                img, hdr, marks, labels,
                [(xs[n_pre + k], xs[n_pre + k + 1], c, bars[a + k][0]) for k, c in enumerate(rc)],
                s_.sp, top, bw(s_), skip_first=(b == 0), style=s_.rest_bar)
            if b < len(s_.bar_nums):
                num = s_.bar_nums[b]
            elif s_.bar_no is not None:
                num = s_.bar_no + b
            else:
                num = None
            first_of_mvt = s_.movement and b == 0
            show = None if (first_of_mvt or num is None or num < 1) else num
            r_in = sum(itertools.takewhile(lambda v: v > 0, rc))
            r_out = sum(itertools.takewhile(lambda v: v > 0, reversed(rc)))
            line = Strip(img, s_.staff_x0, top, top + (s_.staff_bottom - s_.staff_top),
                         s_.sp, hdr, show, s_.bar_raise, s_.bar_size,
                         rest_bar=s_.rest_bar,
                         marks=sorted(set(marks)), rest_labels=sorted(labels),
                         rest_in=r_in, rest_out=r_out,
                         movement=first_of_mvt,
                         bracket=s_.bracket,
                         staff_labels=[(n, t - s_.staff_top + top, b - s_.staff_top + top)
                                       for n, t, b in s_.staff_labels])
            out.append(line)
    return out


def whole_reason(s_: Strip, p) -> str:
    """whole_reason -> why re-flow keeps a line whole ('' when it is cut)."""
    if s_.rest_src is not None:
        return "multi-bar rest"
    if not s_.ends_at_bar:
        gap = f" (last barline {s_.end_gap_sp:.1f} sp before the staff end)" if s_.end_gap_sp >= 0 else ""
        return s_.bars_why or "the system does not end at a barline" + gap
    if len(s_.bars_x) < 2:
        return s_.bars_why or "one bar"
    if p is None:
        return "no clef and key prefix found"
    return ""


def reflow_report(strips: list[Strip], pre: list) -> str:
    """reflow_report -> one text line for the build: how many lines can be
    cut, the reasons for the others, and the widest line that stays whole
    (it sets the largest staff re-flow can reach)."""
    why = [whole_reason(s_, pre[i]) for i, s_ in enumerate(strips)]
    whole = [i for i, w in enumerate(why) if w]
    kinds: dict[str, int] = {}
    for i in whole:
        kinds[why[i]] = kinds.get(why[i], 0) + 1
    txt = f"re-flow: {len(strips) - len(whole)} of {len(strips)} systems can be cut"
    if not whole:
        return txt
    txt += "; whole: " + ", ".join(f"{n} {k}" for k, n in sorted(kinds.items(), key=lambda t: -t[1]))
    sp = strips[0].sp
    w = max((i for i in whole if strips[i].rest_src is None),
            key=lambda i: strips[i].img.shape[1], default=None)
    if w is not None:
        txt += (f"; widest whole system {strips[w].img.shape[1] / sp:.0f} sp "
                f"(system {w + 1}: {why[w]})")
    return txt


def reflow_caps(strips: list[Strip], pre: list | None = None) -> float:
    """Widest piece that can never be cut (px): a whole line that stays
    whole, or prefix + the widest bar. The line width may not be smaller."""
    pre = find_prefixes(strips) if pre is None else pre
    widest = 0.0
    for i, s_ in enumerate(strips):
        if pre[i] is None or not s_.ends_at_bar or len(s_.bars_x) < 2:
            widest = max(widest, s_.img.shape[1])
        else:
            edges = [pre[i][0]] + s_.bars_x
            copy = pre[pre[i][1]][0]
            widest = max(widest, pre[i][0] + edges[1] - edges[0],
                         copy + max(b - a for a, b in zip(edges[1:], edges[2:])))
    return widest
