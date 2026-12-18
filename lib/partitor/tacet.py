# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Nathan Wilkes
"""A part that does not play in a movement: the word "Tacet" with the movement title, in place of
the lines of rests (layout key `tacet`, DESIGN.md §4.2 item 9)."""
from __future__ import annotations

from dataclasses import replace as dc_replace

import numpy as np

from .lines import make_rest_strip, rest_only_bars
from .model import RestRun, Strip
from .prefixes import find_prefixes


def _rests_only(s: Strip, pre_x: int | None) -> bool:
    """_rests_only -> True when every bar of the line holds only measure rests (the test of the
    merged rests, lines.rest_only_bars). A line of the source that cannot be read, a bar with a
    note, a mark, a number or a doubtful rest: False."""
    if s.rest_src is not None:
        return True                      # a line made of RestRun items: no staff in the source
    if s.heads:
        return False                     # the analysis read a notehead here (systems[].steps)
    ok = rest_only_bars(s, pre_x)
    return bool(ok) and all(ok)


def movements(strips: list[Strip]) -> list[tuple[int, int]]:
    """movements -> [(first, last)] strip index of each movement of the part: a new one at each
    line that starts a movement."""
    cuts = [i for i, s in enumerate(strips) if s.movement and i > 0]
    return list(zip([0, *cuts], [c - 1 for c in cuts] + [len(strips) - 1]))


def find_tacets(strips: list[Strip]) -> list[tuple[int, int, int]]:
    """find_tacets -> [(movement number from 1, first, last)] of the movements of the part in which
    every bar passes the rest test. Never from a doubt: one line that is not certain, and the
    movement is printed as it is."""
    if not strips:
        return []
    pre = find_prefixes(strips)
    out = []
    for n, (a, b) in enumerate(movements(strips), 1):
        if all(_rests_only(strips[i], pre[i][0] if pre[i] is not None else None) for i in range(a, b + 1)):
            out.append((n, a, b))
    return out


def _title(s: Strip) -> tuple | None:
    """_title -> (bool image, dx from the staff start, gap above the staff) of the movement title
    on the line `s` (what fill_rests keeps in a RestRun), or None without one."""
    if s.rest_src is not None:
        return s.rest_src[2].header
    rows = np.flatnonzero(s.hdr[:s.staff_top].any(axis=1)) if s.hdr.any() else []
    if len(rows) == 0:
        return None
    cols = np.flatnonzero(s.hdr[rows[0]:rows[-1] + 1].any(axis=0))
    img = s.hdr[rows[0]:rows[-1] + 1, cols[0]:cols[-1] + 1].copy()
    return img, int(cols[0]) - s.staff_x0, int(s.staff_top - (rows[-1] + 1))


def tacet_strip(first: Strip, opts: dict) -> Strip:
    """tacet_strip -> the line "Tacet" of a movement, with the title of the line `first` and its
    movement mark; it is drawn again at any width like a line of rests."""
    run = RestRun(1, None, movement=first.movement, header=_title(first) if first.movement else None,
                  tacet=True)
    return make_rest_strip(first, None, 0, run, {**opts, "rest_bar": first.rest_bar})


def apply_tacet(strips: list[Strip], opts: dict) -> tuple[list[Strip], list[int], int]:
    """apply_tacet -> (the lines with each tacet movement made one line "Tacet", the movement
    numbers, the number of movements of the part). Without a tacet the same list. `tacet: off` (the default of a piece made before
    1.0.0) leaves the lines alone."""
    if opts.get("tacet", "off") != "auto":
        return strips, [], 0
    found = find_tacets(strips)
    if not found:
        return strips, [], 0
    out: list[Strip] = []
    last = 0
    for _, a, b in found:
        out.extend(strips[last:a])
        out.append(tacet_strip(strips[a], opts))
        last = b + 1
    out.extend(strips[last:])
    return out, [n for n, _, _ in found], len(movements(strips))


def whole_piece_tacet(part: str, part_strips: dict, opts: dict) -> list[Strip] | None:
    """whole_piece_tacet -> the one line "Tacet" of a part that the source never prints (no staff of
    any system is mapped to it: the caller checks), or None: with `tacet: off`, or when no
    other part has a line to take the staff and the title block from. The part stays in the part
    list that the operator wrote (`parts`)."""
    if opts.get("tacet", "off") != "auto":
        return None
    tpl = next((s for strips in part_strips.values() for s in strips
                if isinstance(s, Strip) and s.rest_src is None and s.movement and s.hdr.any()), None) \
        or next((s for strips in part_strips.values() for s in strips if isinstance(s, Strip)), None)
    if tpl is None:
        return None
    return [tacet_strip(dc_replace(tpl, movement=True), opts)]
