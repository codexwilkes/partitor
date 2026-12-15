# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Nathan Wilkes
"""The rows of `plan`: the option table as text and as data, and the trial groups."""
from __future__ import annotations

import re

from .config import PART_LAYOUT_KEY, SKIP_KEY
from .library import parse_parts


def left_out_text(opts_list: list) -> str:
    """left_out_text -> the line under the table of `plan` for the sizes that are left out because
    the music is too wide there (P-579, 0.58.0: systems are never cut), '' when none. It names the
    smallest of them and its note (which system, how wide, the text width)."""
    wide = [o for o in opts_list if not o.ok]
    if not wide:
        return ""
    o = min(wide, key=lambda r: (r.staff_mm, r.n))
    return (f"{len(wide)} size{'s' if len(wide) > 1 else ''} left out: too wide (the smallest: {o.paper}, "
            f"staff {o.staff_mm:g} mm: {o.note})")


def plan_rows(opts_list: list, old: dict, lay: dict, show_all: bool = True) -> list[str]:
    """plan_rows -> the table of options of one part, as text lines. show_all False: only the
    row as built and the best row of each paper (the numbers of the rows stay). A size that the
    music is too wide for is not a row (0.58.0): one line under the table counts them."""
    from .partplan import as_built, best_rows
    best = best_rows(opts_list)
    out = [f"  {'#':>2}  {'paper':<6} {'staff':>7} {'pages':>5} {'rest':>5} {'short':>5} {'attacca':>7} "
           f"{'fold-out':>8} {'bad':>4}  note"]
    shown = 0
    usable = [o for o in opts_list if o.ok]          # as_built is never true for a size that is too wide
    for o in usable:
        mark = "*" if as_built(o, old, lay) else " "
        if not show_all and mark == " " and o.n not in best:
            continue
        shown += 1
        c = o.counts
        note = ", ".join(x for x in ("best" if o.n in best else "",
                                     "no title page" if not o.title_page else "",
                                     f"{len(o.lost)} break(s) end no system" if o.lost else "") if x)
        out.append(f"{mark} {o.n:>2}  {o.paper:<6} {o.staff_mm:>4.1f} mm {o.pages:>5} {c.get('rest', 0):>5} "
                   f"{c.get('rest1', 0):>5} {c.get('attacca', 0):>7} {o.folds:>8} "
                   f"{c.get('bad', 0) + c.get('bridge', 0):>4}  {note}")
    if shown < len(usable):
        out.append(f"  {len(usable) - shown} more options: add --all")
    if left_out_text(opts_list):
        out.append(f"  {left_out_text(opts_list)}")
    return out


def plan_options(opts_list: list, old: dict, lay: dict, show_all: bool = True) -> list[dict]:
    """plan_options -> the rows that plan_rows prints, as data for the question plan.option
    (DESIGN.md §12.6): number, paper, staff size, pages, turns, turns while the part plays,
    ok (always true since 0.58.0), note (best or ''), whether it is the option as built (now), and
    `default`: a row of the default view (as built, or the best of its paper; 0.54.0). show_all
    False leaves out the rows that are not in the default view. A size that the music is too wide
    for is left out, as plan_rows does (0.58.0; left_out_text says how many)."""
    from .partplan import as_built, best_rows
    best = best_rows(opts_list)
    out = []
    for o in opts_list:
        if not o.ok:
            continue
        now = bool(as_built(o, old, lay))
        if not show_all and not now and o.n not in best:
            continue
        c = o.counts
        out.append({"n": o.n, "paper": o.paper, "staff_mm": round(float(o.staff_mm), 1),
                    "pages": o.pages, "turns": sum(c.values()), "bad_turns": c.get("bad", 0) + c.get("bridge", 0),
                    "ok": True, "note": "best" if o.n in best else "",
                    "now": now, "default": now or o.n in best})
    return out


def trial_data(data: dict, specs: list[str]) -> tuple[dict, list[str]]:
    """trial_data -> (data for a temporary copy of the item, the names of the trial
    groups). specs: 'Name=Alto,Tenor' (part names or numbers, top staff first).
    The copy has only the trial groups; every part is skipped (extracted by no
    one: only the groups are built) and nothing is built yet. The layout of the
    first group of the item (margins, `group_gap`, ...) is the layout of the trial
    groups, so their lines are made as that group's are."""
    out = dict(data)
    groups, names = {}, []
    like = next(iter(data.get("groups") or {}), None)
    for spec in specs:
        name, eq, words = spec.partition("=")
        name = name.strip()
        if not eq or not name or not words.strip():
            raise ValueError(f"{spec}: use Name=Alto,Tenor (part names or numbers)")
        if name in (data.get("parts") or []):
            raise ValueError(f"{name} is already a part name")
        got = parse_parts(data, [w for w in re.split(r"[,\s]+", words) if w])
        if got is None:                            # parse_parts: None = every part
            got = [nm for nm in data.get("parts") or [] if nm not in (data.get(SKIP_KEY) or [])]
        if len(got) < 2:
            raise ValueError(f"{spec}: a group needs two parts or more")
        if len(got) != len(set(got)) or any(g not in (data.get("parts") or []) for g in got):
            raise ValueError(f"{spec}: parts of the item, once each")
        order = {nm: i for i, nm in enumerate(data.get("parts") or [])}
        groups[name] = sorted(got, key=lambda g: order[g])               # score order
        names.append(name)
    out["groups"] = groups
    out[SKIP_KEY] = list(data.get("parts") or [])
    out.pop("built", None)
    out.pop("pending", None)
    lay = {k: v for k, v in (data.get("layout") or {}).items() if k != PART_LAYOUT_KEY}
    plays = (data.get("layout") or {}).get(PART_LAYOUT_KEY) or {}
    if like and plays.get(like):
        lay[PART_LAYOUT_KEY] = {n: dict(plays[like]) for n in names}
    out["layout"] = lay
    return out, names
