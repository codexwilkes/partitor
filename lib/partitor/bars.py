# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Nathan Wilkes
"""Bar numbers, bar marks and barline edits."""
from __future__ import annotations

import re

from .tempo import is_gradual


# =============================================================================
# Bar numbers
# =============================================================================
def assign_bars(sysrecs: list[dict]) -> tuple[list[int], list[str], int]:
    """assign_bars -> (first bar number per system, ids of systems whose
    number differs from the plain count, number of printed numbers used).

    Count: a system with m barlines (after its start) holds m bars (a bar
    cut by the line break keeps its number). Numbering restarts at 1 at a
    movement start. Printed numbers (anchors: bars before it in its
    system, value) are trusted (misreads are filtered at detection): a
    system starts at its first anchor's value minus the bars before it;
    otherwise the count continues from the last anchor. An anchor more than
    3 bars away from the count needs a second anchor that agrees. A first
    anchor 1-3 bars below the count means a pickup bar: the systems before
    it count back from it (movement start = bar 0)."""
    changed: list[str] = []
    used = 0
    segs: list[list[int]] = []
    for i, r in enumerate(sysrecs):
        if not segs or r.get("restart"):
            segs.append([i])
        else:
            segs[-1].append(i)
    out = [0] * len(sysrecs)
    for seg in _split_at(segs, _restarts_by_print(sysrecs)):
        nb = [sysrecs[i].get("nbars", 0) for i in seg]
        anc = [sorted((a[0], a[1]) for a in sysrecs[i].get("anchors", [])) for i in seg]
        # starts implied by each anchor, in order (system pos, start value)
        implied = [(k, n - before) for k in range(len(seg)) for before, n in anc[k]]
        used += len(implied)
        starts: list[int | None] = [None] * len(seg)
        proj: int = 1                       # next start from the count
        plain = [1 + sum(nb[:k]) for k in range(len(seg))]
        first_k = None
        for k in range(len(seg)):
            cand = None
            for j, (kk, sv) in enumerate(implied):
                if kk != k:
                    continue
                ok = abs(sv - proj) <= 3 or any(
                    sv2 == sv + sum(nb[k:kk2]) for kk2, sv2 in implied[j + 1:])
                if ok:
                    cand = sv
                    break
            if cand is not None:
                starts[k] = cand
                first_k = k if first_k is None else first_k
            else:
                starts[k] = proj
            # end of this system: from its last trusted anchor, else count
            end = starts[k] + nb[k]
            for before, n in anc[k][::-1]:
                if abs((n - before) - starts[k]) <= 3:
                    end = n - before + nb[k]
                    break
            proj = end
        # a first printed number 1-3 bars below the count means a pickup
        # bar: count back from it to the movement start (bar 0)
        if first_k is not None and -3 <= starts[first_k] - plain[first_k] < 0:
            for k in range(first_k - 1, -1, -1):
                starts[k] = starts[k + 1] - nb[k]
            starts[0] = max(0, min(1, starts[0]))
        for k, i in enumerate(seg):
            out[i] = int(starts[k])
            if out[i] != plain[k]:
                changed.append(sysrecs[i]["id"])
    return out, changed, used


PICKUP_SHORT = 0.4    # a first bar this many bars short is a pickup
TIME_SIG_SP = 2.5     # a time signature: in a movement's first bar, in no other system's prefix
SPLIT_PART = 0.85     # each half of a split bar is at most this of a bar
SPLIT_SUM = 1.35      # ... and both halves together at most this
PICKUP_SUM_LOW, PICKUP_SUM_HIGH = 0.85, 1.15   # the upbeat and the last bar of the movement add up to one bar


def _nbars(r: dict) -> int:
    return int(r.get("nbars", r.get("bars", 0)) or 0)


def _after_break(a: dict, b: dict) -> bool:
    """True when a ends in a final or double barline and a tempo mark stands over b."""
    return bool(_end_bars(a).get(_nbars(a) - 1)) and _marked(b, 0)


def _restarts_by_print(systems: list[dict]) -> set[int]:
    """_restarts_by_print -> the indices of the systems where the numbering of the source
    starts again at 1 although no large title says so: a final or double barline, a tempo
    mark, and a printed number below it that counts back to 1. Without a printed number the
    count goes on."""
    out: set[int] = set()
    plain = 1                                   # the count at the start of this system
    for k, r in enumerate(systems):
        if r.get("restart"):
            plain = 1
        elif k and _after_break(systems[k - 1], r):
            before = 0
            for j in range(k, len(systems)):
                e = systems[j]
                if j > k and (e.get("restart") or _after_break(systems[j - 1], e)):
                    break
                # a number above the count is a page number or a misread
                # (the records of the analysis hold more than the bar and the number)
                starts = [int(x[1]) - int(x[0]) - before
                          for x in sorted(e.get("anchors") or [], key=lambda x: (x[0], x[1]))]
                starts = [v for v in starts if v <= plain + 3]
                if starts:
                    if starts[0] == 1 and plain > 1:
                        out.add(k)
                        plain = 1
                    break
                before += _nbars(e)
        plain += _nbars(r)
    return out


def drop_fingerings(sysrecs: list[dict]) -> int:
    """drop_fingerings: take the number 5 that is a fingering out of the printed numbers (`anchors`) of the
    records of an analysis, in place; -> how many. A 5 inside a system (its third field is False) is a bar
    number when another printed number of the movement counts back to the same start, or when its system
    has no other number and it is near the count: over the 5th bar after a start at bar 1 (or bar 0), or
    at most one bar off."""
    doubt = {k: [a for a in r.get("anchors") or [] if a[1] == 5 and len(a) > 2 and not a[2]]
             for k, r in enumerate(sysrecs)}
    if not any(doubt.values()):
        return 0
    sure = [{**r, "anchors": [a for a in r.get("anchors") or [] if a not in doubt[k]]}
            for k, r in enumerate(sysrecs)]
    count = assign_bars(sure)[0]
    seg_of = {k: seg for seg in _movements(sure) for k in seg}
    out = 0
    for k, fives in doubt.items():
        for a in fives:
            start = 5 - a[0]                                 # of this system, when the 5 is a bar number
            shift = {kk: sum(_nbars(sysrecs[i]) for i in range(k, kk)) if kk >= k
                     else -sum(_nbars(sysrecs[i]) for i in range(kk, k)) for kk in seg_of[k]}
            near = (k == seg_of[k][0] and start in (0, 1)) or abs(start - count[k]) <= 1
            if near and not sure[k]["anchors"] or any(
                    b[1] - b[0] == start + shift[kk] for kk in seg_of[k] for b in sure[kk]["anchors"]):
                continue
            sysrecs[k]["anchors"] = [b for b in sysrecs[k]["anchors"] if b != a]
            out += 1
    return out


def uncounted_boxes(res, gsys: int, entry: dict) -> None:
    """uncounted_boxes: the box of a 5 that is no printed bar number of the layout entry (drop_fingerings)
    leaves res.num_boxes, in place: the fingering stays in the parts."""
    if any(int(a[1]) == 5 for a in entry.get("anchors") or []):
        return
    at = {x for x, n, start in res.anchors.get(gsys, []) if n == 5 and not start}
    if at and res.num_boxes.get(gsys):
        res.num_boxes[gsys] = [b for b in res.num_boxes[gsys] if (b[0] + b[2]) // 2 not in at]


def _split_at(segs: list[list[int]], at: set[int]) -> list[list[int]]:
    """segs with a new run at each index in at."""
    out: list[list[int]] = []
    for seg in segs:
        out.append([])
        for i in seg:
            if i in at and out[-1]:
                out.append([])
            out[-1].append(i)
    return out


def _movements(systems: list[dict]) -> list[list[int]]:
    segs: list[list[int]] = []
    for i, r in enumerate(systems):
        if not segs or r.get("restart"):
            segs.append([i])
        else:
            segs[-1].append(i)
    return _split_at(segs, _restarts_by_print(systems))


def _flat_bars(systems: list[dict], seg: list[int]) -> list[tuple[int, int]]:
    """Bars of one movement in order: (system index, bar index in system)."""
    return [(k, i) for k in seg for i in range(int(systems[k].get("bars", 0) or 0))]


def _boundaries(systems: list[dict], seg: list[int], flat: list[tuple[int, int]]) -> list[int]:
    """Flat indices of the bars that follow a repeat sign (end or start)."""
    pos = {fb: b for b, fb in enumerate(flat)}
    out = set()
    for k in seg:
        nb = int(systems[k].get("bars", 0) or 0)
        for idx, _kind in systems[k].get("repeats") or []:
            j = int(idx) + 1                      # bar after the repeat barline
            if j < nb:
                b = pos.get((k, j))
            else:                                 # first bar of the next system
                nxt = [kk for kk in seg if kk > k]
                b = pos.get((nxt[0], 0)) if nxt else None
            if b is not None and 0 < b < len(flat):
                out.add(b)
    return sorted(out)


def zero_first(rules: dict | None) -> set:
    """zero_first -> the movement-first system ids whose first bar is bar 0:
    bar_rules `pickup` (a short bar before the first full bar) and `incipit`
    (the original notation of the opening, kept in the part, no number)."""
    r = rules or {}
    return set(r.get("pickup") or []) | set(r.get("incipit") or [])


def propose_bar_rules(systems: list[dict]) -> dict:
    """propose_bar_rules -> {'pickup': [movement-first system ids],
    'split': ['<system id>:<bar index>' of the bar that completes the bar
    before a repeat]} from bar widths (DESIGN.md §4.2 item 7). A first bar
    whose music is PICKUP_SHORT of a bar or more narrower than usual is a
    pickup; two short bars around a repeat are one bar."""
    import numpy as np
    rules: dict = {"pickup": [], "split": [], "fix": {}}
    all_int = [w for r in systems for w in (r.get("widths") or [])[1:]]
    if not all_int:
        return rules
    for seg in _movements(systems):
        flat = _flat_bars(systems, seg)
        if not flat:
            continue
        m_seg = float(np.median([w for k in seg for w in (systems[k].get("widths") or [])[1:]]
                                or all_int))

        def own(k: int) -> float | None:
            inner = (systems[k].get("widths") or [])[1:]
            return float(np.median(inner)) if inner else None

        def typical(k: int) -> float:
            """A full bar in line k. Lines are justified, so spacing differs
            per line: the line's own median from 3 inner bars; with 1-2 the
            mean (geometric) of the line's and the movement's median, so one
            unusually wide bar does not decide alone."""
            inner = (systems[k].get("widths") or [])[1:]
            if len(inner) >= 3:
                return float(np.median(inner))
            return float(np.sqrt(own(k) * m_seg)) if inner else m_seg

        # clef + key (+ time) width: first bar minus the line's own median
        # bar, over the lines that do not start the movement
        def pre_of(ks) -> list[float]:
            return [systems[k]["widths"][0] - own(k) for k in ks
                    if systems[k].get("widths") and own(k) is not None]
        pre = pre_of(seg[1:]) or pre_of([k for k in range(len(systems)) if k not in seg[:1]])
        if not pre:
            continue
        prefix = max(0.0, float(np.median(pre)))

        def content(k: int, i: int) -> float:
            w = (systems[k].get("widths") or [])[i]
            return ((w - prefix) if i == 0 else w) / typical(k)

        k0 = seg[0]
        if systems[k0].get("widths"):
            first = content(k0, 0)
            timed = first - TIME_SIG_SP / typical(k0)    # without the time signature (PU-1)
            # that alone is no evidence (a page from mid-piece has none): a tempo mark over this
            # bar, or a repeat sign that closes a short bar the upbeat completes
            closing = [content(k, int(i)) for k in seg for i, kind in systems[k].get("repeats") or []
                       if kind == "end" and 0 <= int(i) < int(systems[k].get("bars", 0) or 0)
                       and (int(i) > 0 or k != k0)]
            # a short last bar that ends the movement (final or double barline) and with the first
            # bar makes one bar: the upbeat and its completion (no repeat, no tempo mark)
            kl = seg[-1]
            wl = systems[kl].get("widths") or []
            ended = bool(wl) and len(wl) - 1 in {*(systems[kl].get("finals") or []),
                                                  *(systems[kl].get("doubles") or [])}
            last = wl[-1] / typical(kl) if ended and (kl != k0 or len(wl) > 1) else None
            completes = last is not None and PICKUP_SUM_LOW <= timed + last <= PICKUP_SUM_HIGH
            if first <= 1.0 - PICKUP_SHORT or (timed <= 1.0 - PICKUP_SHORT and (
                    _marked(systems[k0], 0) or completes
                    or any(c <= SPLIT_PART and timed + c <= SPLIT_SUM for c in closing))):
                rules["pickup"].append(systems[k0]["id"])
        for b in _boundaries(systems, seg, flat):
            before, after = content(*flat[b - 1]), content(*flat[b])
            if before <= SPLIT_PART and after <= SPLIT_PART and before + after <= SPLIT_SUM:
                k, i = flat[b]
                rules["split"].append(f"{systems[k]['id']}:{i}")
    return rules


def number_bars(systems: list[dict], rules: dict | None) -> tuple[list[int], dict, str]:
    """number_bars -> (first bar number per system, rehearsal marks
    {system id: [[bar index, letter], ...]}, anchor scheme).

    Without rules: assign_bars (plain count, printed numbers). With rules:
    a pickup is bar 0, and so is an incipit (the first bar of a movement
    that shows the original notation: kept, never numbered; the next bar is
    1); the bar that completes a split bar keeps the number
    of the bar before it; endings count on (each printed bar its own
    number). Printed numbers that follow the plain count ('naive' source)
    are converted; numbers that already follow these rules ('standard')
    are used as they are (in a score with a split bar a tie is 'standard',
    0.59.0). `fix` {system id: n} sets a system's first bar;
    the systems after it in the movement follow. Marks: A, B, ... per
    movement at the first full bar after each repeat."""
    rules = rules or {}
    pick = zero_first(rules)
    split = set(rules.get("split") or [])
    fix = {str(k): int(v) for k, v in (rules.get("fix") or {}).items()}
    marks: dict[str, list[list]] = {}
    scheme = "none"
    if not pick and not split:
        recs = [{**e, "nbars": int(e.get("bars", e.get("nbars", 0)) or 0),
                 "anchors": [(int(x[0]), int(x[1])) for x in e.get("anchors") or []]}
                for e in systems]
        starts = assign_bars(recs)[0]
    else:
        starts = [0] * len(systems)
        cn = cs = 0
        per_seg = []
        for seg in _movements(systems):
            flat = _flat_bars(systems, seg)
            off, o = [], 1 if systems[seg[0]]["id"] in pick else 0
            for b, (k, i) in enumerate(flat):
                if b > 0 and f"{systems[k]['id']}:{i}" in split:
                    o += 1
                off.append(o)
            first = {k: next((b for b, (kk, _) in enumerate(flat) if kk == k), None) for k in seg}
            anc = []
            for k in seg:
                for a in systems[k].get("anchors") or []:
                    b = (first[k] or 0) + int(a[0])
                    if first[k] is not None and b < len(flat):
                        anc.append((b, int(a[1])))
                        cn += int(a[1]) == b + 1
                        cs += int(a[1]) == b + 1 - off[b]
            per_seg.append((seg, flat, off, first, anc))
        # a tie (no printed number after a split fits either count) in a score with a split bar:
        # the halves are one bar, as the rule says (0.59.0; the check of bar_mismatches agrees)
        scheme = "standard" if cs > cn or (cs == cn and split) else "naive"
        for seg, flat, off, first, anc in per_seg:
            num = [b + 1 - off[b] for b in range(len(flat))]
            # printed numbers resync the count from their system on
            shifts = []
            for b, n in sorted(anc):
                want = n if scheme == "standard" else n - off[b]
                shifts.append((flat[b][0], want - num[b]))
            for k in seg:
                if first[k] is None:
                    starts[k] = starts[k - 1] if k else 0
                    continue
                # a printed number within 3 bars of the count as resynced so far moves it (0.61.6:
                # before, of the plain count from the movement start, so after a drift of 4 bars
                # every printed number was left out and the systems started late)
                sh = 0
                for kk, d in shifts:
                    if kk <= k and abs(d - sh) <= 3:
                        sh = d
                starts[k] = num[first[k]] + sh
            # rehearsal letters
            letter = 0
            used = set()
            for b in _boundaries(systems, seg, flat):
                k, i = flat[b]
                while f"{systems[k]['id']}:{i}" in split and b + 1 < len(flat):   # a repeat-sign stub and
                    b += 1                                                      # an upbeat stand together
                    k, i = flat[b]
                if b >= len(flat) or b in used:
                    continue
                used.add(b)
                k, i = flat[b]
                marks.setdefault(systems[k]["id"], []).append([i, chr(ord("A") + letter % 26)])
                letter += 1
    if fix:
        for seg in _movements(systems):
            delta = 0
            for k in seg:
                sid = systems[k]["id"]
                if sid in fix:
                    delta = fix[sid] - starts[k]
                starts[k] += delta
    if not pick and not split:
        for seg in _movements(systems):        # letters without bar rules
            flat = _flat_bars(systems, seg)
            for n_, b in enumerate(_boundaries(systems, seg, flat)):
                k, i = flat[b]
                marks.setdefault(systems[k]["id"], []).append([i, chr(ord("A") + n_ % 26)])
    return [int(x) for x in starts], marks, scheme


def bar_numbers(systems: list[dict], starts: list[int], rules: dict | None
                ) -> list[list[int]]:
    """Number of every bar of every system: the system's first bar number,
    +1 per bar, except a bar that completes a split bar (keeps the number
    of the bar before it)."""
    split = set((rules or {}).get("split") or [])
    out = []
    for e, st in zip(systems, starts):
        nums, n = [], int(st)
        for i in range(int(e.get("bars", 0) or 0)):
            if i > 0 and f"{e['id']}:{i}" not in split:
                n += 1
            nums.append(n)
        out.append(nums)
    return out


def mark_items(items) -> tuple[set[int], set[tuple[str, int]]]:
    """mark_items -> (bar numbers, {(system id, bar index)}) of a marks_add /
    marks_drop list. An entry is a bar number (12) or '<system id>:<bar
    index>' ('p8.s1:0': that very bar, index from 0); unreadable entries
    are left out."""
    nums: set[int] = set()
    spots: set[tuple[str, int]] = set()
    for x in items or []:
        if isinstance(x, int):
            nums.add(x)
            continue
        t = str(x).strip()
        if t.lstrip("-").isdigit():
            nums.add(int(t))
        elif ":" in t and t.rsplit(":", 1)[1].isdigit():
            spots.add((t.rsplit(":", 1)[0], int(t.rsplit(":", 1)[1])))
    return nums, spots


def apply_mark_rules(systems: list[dict], marks: dict, nums: list[list[int]],
                     rules: dict | None) -> dict:
    """apply_mark_rules -> marks with the operator's changes: bar_rules
    marks_add (a bar number: a mark at the first bar with that number; or
    '<system id>:<bar index>': a mark at that bar, for a number two bars
    share) and marks_drop (the same forms: no mark there). All marks of a
    movement are then lettered A, B, ... in bar order, so a mark added
    between two others moves the letters after it on."""
    add_n, add_p = mark_items((rules or {}).get("marks_add"))
    drop_n, drop_p = mark_items((rules or {}).get("marks_drop"))
    if not (add_n or add_p or drop_n or drop_p):
        return marks
    pos: set[tuple[int, int]] = set()
    for k, e in enumerate(systems):
        for i, _ in marks.get(e["id"]) or []:
            if i < len(nums[k]) and nums[k][i] not in drop_n and (e["id"], int(i)) not in drop_p:
                pos.add((k, int(i)))
    for b in sorted(add_n):
        hit = next(((k, i) for k in range(len(systems))
                    for i, n in enumerate(nums[k]) if n == b), None)
        if hit is not None:
            pos.add(hit)
    index = {e["id"]: k for k, e in enumerate(systems)}
    for sid, i in sorted(add_p):
        k = index.get(sid)
        if k is not None and i < len(nums[k]):
            pos.add((k, i))
    out: dict[str, list[list]] = {}
    for seg in _movements(systems):
        for n_, (k, i) in enumerate(sorted(p for p in pos if p[0] in seg)):
            out.setdefault(systems[k]["id"], []).append([i, chr(ord("A") + n_ % 26)])
    return out


def mark_bars(systems: list[dict]) -> list[int]:
    """mark_bars -> bar numbers that carry a rehearsal mark (after renumber)."""
    return [int(e["bar_nums"][m[0]]) for e in systems for m in e.get("marks") or []
            if m[0] < len(e.get("bar_nums") or [])]


def _mark_sorted(items: list) -> list:
    """Bar numbers first (ascending), then 'id:index' entries, for the yaml."""
    return sorted(items, key=lambda x: (isinstance(x, str), x if isinstance(x, str) else int(x)))


def toggle_mark(rules: dict, systems: list[dict], bar) -> str:
    """toggle_mark -> 'added' or 'removed': a mark at bar on or off in
    rules (marks_add / marks_drop). bar: a bar number, or a tuple (system
    id, bar index from 0) for one bar of two that share a number.
    systems: renumbered with rules. ValueError when there is no such bar."""
    add = list(rules.get("marks_add") or [])
    drop = list(rules.get("marks_drop") or [])
    if isinstance(bar, tuple):
        sid, i = bar
        key = f"{sid}:{i}"
        e = next((e for e in systems if e["id"] == sid), None)
        if e is None or not 0 <= i < len(e.get("bar_nums") or []):
            raise ValueError(f"no bar {i + 1} in {sid}")
        if any(m[0] == i for m in e.get("marks") or []):
            if key in add:
                add.remove(key)
            else:
                drop.append(key)
            done = "removed"
        else:
            if key in drop:
                drop.remove(key)
            else:
                add.append(key)
            done = "added"
    else:
        if bar in mark_bars(systems):
            if bar in add:
                add.remove(bar)
            else:
                drop.append(bar)
            done = "removed"
        else:
            if not any(bar in (e.get("bar_nums") or []) for e in systems):
                raise ValueError(f"no bar {bar}")
            if bar in drop:
                drop.remove(bar)
            else:
                add.append(bar)
            done = "added"
    rules["marks_add"], rules["marks_drop"] = _mark_sorted(add), _mark_sorted(drop)
    for k in ("marks_add", "marks_drop"):
        if not rules[k]:
            rules.pop(k)
    return done


# ── Bar edits: the operator corrects a misread barline (bar_rules.bar_edits) ─
# One string per edit, applied in order to the detected barlines of a line:
#   "<system id>:j<N>/<R>"        join bar N with the next one (a false barline;
#                                 bars menu: d SYSTEM:N)
#   "<system id>:a<N>@<P>/<R>"    add a barline in bar N at P % of its width
#                                 (a missed barline)
# N counts the bars of the line from 1 as they stand when the edit is made;
# R is the number of bars detected in the line when the edit was made. An
# edit whose R no longer fits (the line was detected again, the engine
# changed) is skipped with a warning: it would mend a bar that is right.
BAR_EDIT_RE = re.compile(r"^(?P<sid>[^:]+):(?P<op>[ja])(?P<n>\d+)(?:@(?P<pct>\d+))?/(?P<raw>\d+)$")


def parse_bar_edit(text: str) -> dict | None:
    """parse_bar_edit 'p4.s1:j1/3' -> {sid, op, n, pct, raw, text}, or None."""
    m = BAR_EDIT_RE.match(str(text).strip())
    if not m:
        return None
    pct = int(m.group("pct")) if m.group("pct") else None
    if (m.group("op") == "a") != (pct is not None):
        return None
    return {"sid": m.group("sid"), "op": m.group("op"), "n": int(m.group("n")),
            "pct": pct, "raw": int(m.group("raw")), "text": str(text).strip()}


def format_bar_edit(sid: str, op: str, n: int, raw: int, pct: int | None = None) -> str:
    return f"{sid}:{op}{n}" + (f"@{pct}" if op == "a" else "") + f"/{raw}"


def format_bar_real(e: dict, i: int) -> str:
    """format_bar_real -> the rule text 'p9.s4:2/3': the barline after detected bar i + 1 of this
    system (R = 3 bars detected) is real, whatever the detection doubts (bar_rules.bars_real)."""
    return f"{e['id']}:{i + 1}/{int(e.get('bars', e.get('nbars', 0)) or 0)}"


def confirmed_barlines(e: dict, rules: dict | None) -> list[int]:
    """confirmed_barlines -> the barlines of this system as detected (index from 0) that the
    operator confirmed. A rule made for another number of detected bars does not count."""
    real = set((rules or {}).get("bars_real") or [])
    return [i for i in range(int(e.get("bars", e.get("nbars", 0)) or 0) - 1)
            if format_bar_real(e, i) in real]


def barline_now(e: dict, edits: list[dict], i: int) -> int | None:
    """barline_now -> where the detected barline i (from 0) stands after these edits, as an index
    of the effective system; None when an edit removed it."""
    at = edit_bars({**e, "weak": [i]}, edits)[0]["weak"]
    return at[0] if at else None


def stale_reals(systems: list[dict], rules: dict | None) -> list[str]:
    """stale_reals -> the confirmed barlines that no longer fit their system (another number of
    detected bars, or the system is gone). systems: as detected."""
    fits = {format_bar_real(e, i) for e in systems for i in confirmed_barlines(e, rules)}
    return [t for t in (rules or {}).get("bars_real") or [] if t not in fits]


def bar_edits_by_system(rules: dict | None) -> dict[str, list[dict]]:
    """bar_edits_by_system -> {system id: [edit, ...]} in order; unreadable
    strings are left out."""
    out: dict[str, list[dict]] = {}
    for t in (rules or {}).get("bar_edits") or []:
        ed = parse_bar_edit(t)
        if ed:
            out.setdefault(ed["sid"], []).append(ed)
    return out


_SAID: set[str] = set()     # "<system>: edit <text>" of the edit notes warned in this command (0.56.0)


def reset_said() -> None:
    """reset_said: a new command warns each edit that does not fit again (cmd_detect, cmd_build)."""
    _SAID.clear()


def edit_said(note: str) -> bool:
    """edit_said -> True when this command warned the edit that the note names before. A build
    warns an edit that no longer fits in its layout step and again in its page analysis, which
    may run in a worker that inherits this set at the fork (0.56.0); else notes it, False."""
    key = note.split(" not applied", 1)[0]
    if key in _SAID:
        return True
    _SAID.add(key)
    return False


def edit_bars(e: dict, edits: list[dict]) -> tuple[dict, list[str]]:
    """edit_bars -> (copy of the system entry with its bars, widths,
    anchors and repeats edited, notes of edits not applied)."""
    out = dict(e)
    notes: list[str] = []
    if not edits:
        return out, notes
    raw = int(e.get("bars", e.get("nbars", 0)) or 0)
    widths = [float(w) for w in e.get("widths") or []]
    if len(widths) != raw:
        widths = []
    anchors = [(int(a[0]), int(a[1])) for a in e.get("anchors") or []]
    repeats = [(int(r[0]), r[1]) for r in e.get("repeats") or []]
    weak = [int(i) for i in e.get("weak") or []]            # barlines without a stroke through a gap
    ends = {k: [int(i) for i in e.get(k) or []] for k in ("finals", "doubles")}
    nb = raw
    tail = float(e.get("tail") or 0)         # sp after the last barline
    for ed in edits:
        if ed["raw"] != raw:
            notes.append(f"{e.get('id')}: edit {ed['text']} not applied: the system has {raw} "
                         f"bar(s) now, it had {ed['raw']}")
            continue
        n = ed["n"]
        if ed["op"] == "j":
            if not 1 <= n <= nb - 1:
                notes.append(f"{e.get('id')}: edit {ed['text']} not applied: no bar {n} "
                             f"with a bar after it")
                continue
            d = n - 1                                   # the barline between bar n, n+1
            if widths:
                widths[d:d + 2] = [widths[d] + widths[d + 1]]
            anchors = [(b if b <= d else b - 1, v) for b, v in anchors]
            stub = [(-1, k) for x, k in repeats if x == d == 0 and k == "start"]
            repeats = sorted([(x if x < d else x - 1, k) for x, k in repeats if x != d] + stub)
            weak = [i if i < d else i - 1 for i in weak if i != d]
            ends = {k: [i if i < d else i - 1 for i in v if i != d] for k, v in ends.items()}
            nb -= 1
        else:
            after = n == nb + 1 and tail > 0           # after the last barline
            if not (1 <= n <= nb or after) or not 5 <= ed["pct"] <= 95:
                notes.append(f"{e.get('id')}: edit {ed['text']} not applied: no bar {n}, "
                             "or a place outside 5-95 %")
                continue
            b, pc = n - 1, ed["pct"] / 100.0
            if after:
                if widths:
                    widths.append(tail * pc)
                tail *= 1 - pc
            elif widths:
                w = widths[b]
                widths[b:b + 1] = [w * pc, w * (1 - pc)]
            anchors = [(bb if bb <= b else bb + 1, v) for bb, v in anchors]
            repeats = [(x if x < b else x + 1, k) for x, k in repeats]
            weak = [i if i < b else i + 1 for i in weak]
            ends = {k: [i if i < b else i + 1 for i in v] for k, v in ends.items()}
            nb += 1
    out["bars"] = nb
    if "nbars" in out:
        out["nbars"] = nb
    if widths or "widths" in e:
        out["widths"] = [round(w, 2) for w in widths] if widths else list(e.get("widths") or [])
    if e.get("anchors") is not None:
        out["anchors"] = [[b, v] for b, v in anchors]
    if e.get("repeats") is not None:
        out["repeats"] = [[x, k] for x, k in repeats]
    if e.get("weak") is not None:
        out["weak"] = weak
    out.update({k: v for k, v in ends.items() if e.get(k) is not None})
    if e.get("tail") is not None:
        out["tail"] = round(tail, 2)
    return out, notes


def effective_systems(systems: list[dict], rules: dict | None,
                      notes: list[str] | None = None) -> list[dict]:
    """effective_systems -> the systems with the operator's bar edits applied
    (copies; the stored detection stays as detected). A confirmed barline is no
    longer weak."""
    by = bar_edits_by_system(rules)
    if not by and not (rules or {}).get("bars_real"):
        return list(systems)
    out = []
    for e in systems:
        real = confirmed_barlines(e, rules)
        if real:
            e = {**e, "weak": [int(i) for i in e.get("weak") or [] if int(i) not in real]}
        ne, nt = edit_bars(e, by.get(e["id"], []))
        out.append(ne)
        if notes is not None:
            notes.extend(nt)
    return out


def edit_barlines(edits: list[dict], barlines: list[int], x0: int,
                  repeats: list | None = None, mensur: list | None = None,
                  x1: int | None = None
                  ) -> tuple[list[int], list, list, list[str]]:
    """edit_barlines -> (barlines, repeats, mensur, notes) of one system
    with the same edits as edit_bars applied to the detected positions.
    x0: where the system's staves start (the left edge of bar 1); x1: where
    they end (needed to add a barline after the last one)."""
    bl = [int(x) for x in barlines]
    rp = [(int(r[0]), r[1]) for r in repeats or []]
    mn = [int(x) for x in mensur or []]
    notes: list[str] = []
    raw = len(bl)
    for ed in edits:
        if ed["raw"] != raw:
            notes.append(f"{ed['sid']}: edit {ed['text']} not applied: the system has {raw} "
                         f"bar(s) now, it had {ed['raw']}")
            continue
        n = ed["n"]
        if ed["op"] == "j":
            if not 1 <= n <= len(bl) - 1:
                continue
            d = n - 1
            x = bl.pop(d)
            mn = [m for m in mn if m != x]
            stub = [(-1, k) for i, k in rp if i == d == 0 and k == "start"]
            rp = sorted([(i if i < d else i - 1, k) for i, k in rp if i != d] + stub)
        else:
            after = n == len(bl) + 1 and x1 is not None and bool(bl)
            if not (1 <= n <= len(bl) or after) or not 5 <= ed["pct"] <= 95:
                continue
            b = n - 1
            left = bl[b - 1] if b > 0 else int(x0)
            right = int(x1) if after else bl[b]
            bl.insert(b, int(round(left + ed["pct"] / 100.0 * (right - left))))
            rp = [(i if i < b else i + 1, k) for i, k in rp]
    return bl, [[i, k] for i, k in rp], mn, notes


def split_offsets(systems: list[dict], seg: list[int], split: set[str]) -> list[int]:
    """split_offsets -> per bar of the movement seg (in _flat_bars order) the number of split
    bars up to it: a bar that completes a split bar keeps the number of the bar before it,
    so the count of bar b is b + 1 - off[b] (as number_bars counts)."""
    off, o = [], 0
    for b, (k, i) in enumerate(_flat_bars(systems, seg)):
        if b > 0 and f"{systems[k]['id']}:{i}" in split:
            o += 1
        off.append(o)
    return off


def printed_counts_halves(systems: list[dict], rules: dict | None) -> bool:
    """printed_counts_halves -> the printed numbers count the two halves of a split bar as two
    bars ('naive'): the anchor scheme of number_bars, so the check and the build agree. False
    without a split bar rule."""
    return bool((rules or {}).get("split")) and number_bars(systems, rules)[2] == "naive"


def bar_mismatches(systems: list[dict], rules: dict | None) -> list[dict]:
    """bar_mismatches -> the places where the printed bar numbers of the
    source disagree with the count of barlines: [{id, prev, counted,
    printed, key}], one per change of the difference. systems: effective.
    A movement with a pickup or incipit rule is checked too (0.61.4: before,
    it was left out, and its false barlines were never asked): when the
    printed numbers count the first bar as bar 0 (number_bars 'standard'),
    the count does too; else they follow the plain count. In a movement with a split bar rule
    the count takes the bar that completes a split bar as the bar before
    it, as the build does, so the whole movement is checked; a proposed
    split that is not answered yet counts the same (0.59.0: before, the
    check stopped at the first split system and a false barline before it
    was never asked). Printed numbers that count the two halves as two bars
    (printed_counts_halves) are compared with the plain count. Answers
    already given (bar_rules.bars_ack, the key of each) are left out, and
    so is a system with a number set by hand (bar_rules.fix); the lines
    after it follow that number, as in the build."""
    rules = rules or {}
    pick = zero_first(rules)
    split = set() if printed_counts_halves(systems, rules) else {str(k) for k in rules.get("split") or []}
    recs = [{**e, "nbars": int(e.get("bars", e.get("nbars", 0)) or 0),
             "anchors": [(int(x[0]), int(x[1])) for x in e.get("anchors") or []]}
            for e in systems]
    ack = set(rules.get("bars_ack") or [])
    out: list[dict] = []
    starts = list(assign_bars(recs)[0]) if recs else []
    fix = {str(k): int(v) for k, v in (rules.get("fix") or {}).items()}
    # printed numbers that count a pickup as bar 0 ('standard'), or as bar 1 ('naive', the plain count)
    scheme = number_bars(systems, rules)[2] if pick else "none"
    for seg in _movements(systems):
        off = split_offsets(systems, seg, split)
        if scheme == "standard" and any(systems[k]["id"] in pick for k in seg):
            n_ = sum(int(systems[k].get("bars", 0) or 0) for k in seg)   # the first bar is bar 0
            off = [o + 1 for o in off] if off else [1] * max(1, n_)
        at = lambda b: off[min(b, len(off) - 1)] if off else 0       # noqa: E731
        plain, delta, shift = 1, 0, 0
        ref = at(0)                           # splits up to the printed number the start of a line follows
                                              # (and the pickup: 1 from the start)
        seen = 0                              # last line with a printed number
        for j, k in enumerate(seg):
            sid = systems[k]["id"]
            b0 = plain - 1                    # flat index of the line's first bar
            s0 = int(starts[k])               # as assign_bars gives it (before a fix shifts it)
            implied = [b for b, n in sorted(recs[k]["anchors"]) if n - b == s0]
            if sid in fix:                  # `f N=B`: the operator set this number
                shift = fix[sid] - s0
                ref = at(b0)
            elif implied:
                ref = at(b0 + implied[0])
            starts[k] = int(starts[k]) + shift
            d = int(starts[k]) - plain + ref
            counted, printed = plain - at(b0), int(starts[k]) + ref - at(b0)
            if sid in fix:
                delta = d                   # settled: later lines follow it
            elif d != delta:
                m = {"id": systems[k]["id"], "prev": systems[seg[j - 1]]["id"] if j else None,
                     "counted": counted, "printed": printed,
                     "short": d - delta,
                     "span": [systems[i]["id"] for i in seg[seen:j]]}
                m["key"] = f"{m['id']}:{m['counted']}:{m['printed']}"
                invented = not j and not recs[k]["anchors"] and s0 == plain    # no number printed here
                if m["key"] not in ack and not invented:
                    out.append(m)
                delta = d
            if sid in fix or recs[k]["anchors"]:
                seen = j
            for b, n in sorted(recs[k]["anchors"], reverse=True):     # the next line follows this one
                if sid not in fix and abs((n - b) - s0) <= 3:
                    ref = at(b0 + b)
                    break
            plain += recs[k]["nbars"]
    return out


def possible_barlines(systems: list[dict], rules: dict | None, m: dict) -> list[tuple[str, int, int]]:
    """possible_barlines -> [(system id, bar, percent)] of the possible
    barlines in the lines where mismatch m lacks bars, and in its own line before its first
    printed number. systems: as detected.
    A line that has a bar edit is left out (its bar numbers changed)."""
    if m.get("short", 0) <= 0:
        return []
    edited = bar_edits_by_system(rules)
    span = set(m.get("span") or [])
    return [(e["id"], int(n), int(p)) for e in systems
            if (e["id"] in span or e["id"] == m.get("id")) and e["id"] not in edited
            for n, p in e.get("maybe") or []
            if e["id"] in span or int(n) <= _first_anchor(e)]


def doubtful_barlines(systems: list[dict], rules: dict | None, m: dict) -> list[tuple[str, int]]:
    """doubtful_barlines -> [(system id, bar)] of the barlines that may be false where mismatch m
    has bars too many: those without a stroke through a gap between the staves (`weak`), in the
    lines of the mismatch and in its own line before its first printed number, the latest first. bar: the barline after this bar of the effective
    system (the operand of `d N:I`), so edits applied in this order keep their numbers.
    systems: as detected. Empty when no bar is too many, and for a score without any stroked
    barline (every barline is weak there)."""
    if m.get("short", 0) >= 0:
        return []
    eff = effective_systems(systems, rules)
    weak = [(e, [int(i) for i in e.get("weak") or []]) for e in eff]
    inner = sum(max(0, int(e.get("bars", e.get("nbars", 0)) or 0) - 1) for e in eff)
    if inner and sum(len(w) for _, w in weak) >= inner:
        return []
    span = set(m.get("span") or [])
    # the line of the mismatch too, up to its first printed number (R7, 0.60.3: a false barline
    # before the printed number in that line was never offered)
    out = [(e["id"], i + 1) for e, w in weak if e["id"] in span or e["id"] == m.get("id")
           for i in sorted(set(w)) if 0 <= i < int(e.get("bars", e.get("nbars", 0)) or 0) - 1
           and (e["id"] in span or i < _first_anchor(e))]
    return out[::-1]


def _first_anchor(e: dict) -> int:
    """_first_anchor -> the index of the first bar of a system that carries a printed number
    (0 when none: no bar before it)."""
    return min((int(a[0]) for a in e.get("anchors") or []), default=0)


def _stretch_doubtful(eff: list[dict], m: dict) -> list[tuple[str, int]]:
    """_stretch_doubtful -> [(system id, bar)] of the doubtful barlines that move the count of
    mismatch m: those between the printed number of the first line of its span and the printed
    number of its own line (a printed number in the middle of a line counts from its bar: a
    false barline before it in the line of m lowers the start that it gives). Empty for a score
    without any stroked barline. An empty span (m on the first system of its movement): the
    stretch is the line of m alone. eff: effective systems."""
    inner = sum(max(0, int(e.get("bars", e.get("nbars", 0)) or 0) - 1) for e in eff)
    if inner and sum(len(e.get("weak") or []) for e in eff) >= inner:
        return []
    by = {e["id"]: e for e in eff}
    span = list(m.get("span") or [])

    def first_anchor(e: dict) -> int:
        return min((int(a[0]) for a in e.get("anchors") or []), default=0)

    out = []
    for sid in span + [m["id"]]:
        e = by.get(sid)
        if e is None:
            continue
        nb = int(e.get("bars", e.get("nbars", 0)) or 0)
        lo = first_anchor(e) if span and sid == span[0] and sid != m["id"] else 0
        hi = first_anchor(e) if sid == m["id"] else nb - 1
        out += [(sid, i + 1) for i in sorted({int(x) for x in e.get("weak") or []})
                if lo <= i < min(hi, nb - 1)]
    return out


def bar_evidence(systems: list[dict], rules: dict | None, m: dict,
                 skip: frozenset | set = frozenset(), at: tuple[str, int] | None = None) -> dict:
    """bar_evidence -> what the count proves at mismatch m now (rules with the edits made so far):
    {excess, missing, doubtful, open, remove, keep, why}. A default is offered only where the
    count proves it (option D, 0.45.0); else the question has no default.

    excess / missing: bars too many / too few between the printed number before m and the
    printed number of m. doubtful: the doubtful barlines in that stretch (_stretch_doubtful; a
    confirmed one is not doubtful); open: those of them not in skip (the operator kept them:
    (system id, bar) as doubtful_barlines). remove: each open doubtful barline is false by the
    count: as many of them as bars too many, and the barline asked about (at) is one of them.
    keep: the printed number is the only evidence: the count runs ahead and no doubtful barline
    stands in the stretch. Where bars are missing the count does not support the printed number.
    A short bar after a repeat that the operator chose not to join to the bar before it
    (bar_rules.answered, not in split) in the stretch proves neither: the count may be off by it.
    why: one short line for the operator (the reason, or why there is no default).
    systems: as detected."""
    eff = effective_systems(systems, rules)
    now = next((x for x in bar_mismatches(eff, rules) if x["id"] == m["id"]), None)
    short = int(now["short"]) if now else 0
    left = _stretch_doubtful(eff, now) if now and short < 0 else []
    n_open = sum(1 for p in left if p not in skip)
    excess, missing = max(0, -short), max(0, short)
    inside = at is None or at in left
    lines = set((now or {}).get("span") or []) | ({now["id"]} if now else set())
    split = {str(k) for k in (rules or {}).get("split") or []}
    short_bar = any(str(k).split(":")[0] in lines and str(k) not in split
                    for k in (rules or {}).get("answered") or [] if ":" in str(k))
    remove = bool(excess) and n_open == excess and inside and not short_bar
    keep = bool(excess) and not left and not short_bar
    if not now:
        why = "the count now equals the printed number"
    elif excess and short_bar:
        why = ("a short bar after a repeat stands in these bars, counted as a bar of its own: "
               "the count proves nothing; see the proof")
    elif remove:
        why = (f"{excess} bar(s) too many and {n_open} doubtful barline(s) before bar "
               f"{now['printed']}: without them the count equals the printed number")
    elif keep:
        why = "no doubtful barline stands before it: the printed number is the evidence"
    elif excess and not inside:
        why = "this barline is outside the bars that the count checks; see the proof"
    elif excess and n_open > excess:
        why = (f"{n_open} doubtful barlines and {excess} bar(s) too many: "
               "the count does not tell which is false; see the proof")
    elif excess and n_open:
        why = (f"{excess} bar(s) too many and only {n_open} doubtful barline(s): "
               "the count does not prove this one false; see the proof")
    elif excess:
        why = (f"{len(left)} doubtful barline(s) kept before it: the printed number "
               "would hide a false barline; see the proof")
    else:
        why = (f"{missing} bar(s) missing: keeping the numbers adds no barline; "
               "see the proof")
    return {"excess": excess, "missing": missing, "doubtful": len(left), "open": n_open,
            "remove": remove, "keep": keep, "why": why}


def edited_labels(labels: list[str], edits: list[dict]) -> list[str]:
    """edited_labels -> the names of the bars of one system after these edits, in the numbers of
    the proof that was drawn before them: a joined bar is '74+75', the halves of a split one
    '76 (first part)' and '76 (second part)'. An edit that does not fit is left out."""
    out = list(labels)
    for ed in edits:
        n = ed["n"]
        if ed["op"] == "j":
            if 1 <= n <= len(out) - 1:
                out[n - 1:n + 1] = [f"{out[n - 1]}+{out[n]}"]
        elif 1 <= n <= len(out):
            out[n - 1:n] = [f"{out[n - 1]} (first part)", f"{out[n - 1]} (second part)"]
        elif n == len(out) + 1:
            out.append("new last bar")
    return out


def barline_edits(systems: list[dict], places: list[tuple[str, int, int]]) -> list[str]:
    """barline_edits -> `a` edit strings that add all these places (as
    detected). Per line from right to left, so each bar number stays; a
    second place in one bar is measured in the part left of the first."""
    raw = {e["id"]: int(e.get("bars", e.get("nbars", 0)) or 0) for e in systems}
    out: list[str] = []
    cut: dict[tuple[str, int], int] = {}      # (line, bar) -> percent cut last
    for sid, n, pct in sorted(places, reverse=True):
        right = cut.get((sid, n), 100)
        cut[(sid, n)] = pct
        out.append(format_bar_edit(sid, "a", n, raw[sid],
                                   max(5, min(95, int(round(100.0 * pct / right))))))
    return out


def recover_barlines(systems: list[dict], rules: dict | None
                     ) -> list[tuple[dict, list[tuple[str, int, int]], list[str]]]:
    """recover_barlines -> [(mismatch, places, edits)]: where a printed number
    says N bars are missing and the lines in question hold exactly N possible
    barlines, those are the missing ones. The printed numbers are the proof:
    earlier `k` answers do not stop the search. Any other count is left to
    the operator."""
    rules = {**(rules or {}), "bars_ack": []}
    out = []
    for m in bar_mismatches(effective_systems(systems, rules), rules):
        places = possible_barlines(systems, rules, m)
        if places and len(places) == m["short"]:
            out.append((m, places, barline_edits(systems, places)))
    return out


def _sid_of(key: object) -> str:
    return str(key).split(":")[0]


def _place_order(key: object) -> tuple[int, ...]:
    return tuple(int(x) for x in re.findall(r"\d+", str(key)))


def carry_bar_answers(old: dict, systems: list[dict]) -> tuple[dict, list[str]]:
    """carry_bar_answers -> (answers, dropped) for an analysis again (0.38.0). answers: the
    operator's answers to the bar questions of the earlier analysis (old: the score data before
    it) for each system that has the same id and number of detected bars now: `pickup`,
    `incipit`, `split` (the places answered yes), `fix`, and `answered` (every place answered,
    "neither" and "no" too). dropped: the system ids whose answers no longer fit. Only a file
    with bar_rules_status confirmed holds answers. systems: as detected."""
    rules = old.get("bar_rules") or {}
    if old.get("bar_rules_status") != "confirmed":
        return {}, []
    was = {e["id"]: int(e.get("bars", e.get("nbars", 0)) or 0)
           for e in old.get("systems") or [] if e.get("id")}
    now = {e["id"]: int(e.get("bars", e.get("nbars", 0)) or 0) for e in systems}

    def fits(key: object) -> bool:
        sid = _sid_of(key)
        return sid in now and was.get(sid) == now[sid]
    yes = {k: list(rules.get(k) or []) for k in ("pickup", "incipit", "split")}
    answered = list(dict.fromkeys([*(rules.get("answered") or []), *yes["pickup"],
                                   *yes["incipit"], *yes["split"]]))
    fix = dict(rules.get("fix") or {})
    out = {k: [x for x in v if fits(x)] for k, v in yes.items()}
    out["fix"] = {s: v for s, v in fix.items() if fits(s)}
    out["answered"] = [x for x in answered if fits(x)]
    dropped = sorted({_sid_of(x) for x in [*answered, *fix] if not fits(x)}, key=_place_order)
    return out, dropped


def merge_bar_answers(proposed: dict, answers: dict) -> tuple[dict, list[str]]:
    """merge_bar_answers -> (bar_rules, open): the proposed rules of an analysis with the kept
    answers (carry_bar_answers) in; open: the proposed places that have no answer (their
    questions are asked)."""
    ans = set(answers.get("answered") or [])
    rules = dict(proposed)
    open_ = [x for x in [*(proposed.get("pickup") or []), *(proposed.get("split") or [])]
             if x not in ans]
    for k in ("pickup", "split", "incipit"):
        new = [x for x in proposed.get(k) or [] if x not in ans] + list(answers.get(k) or [])
        if new or k != "incipit":
            rules[k] = sorted(dict.fromkeys(new), key=_place_order)
    rules["fix"] = {**(proposed.get("fix") or {}), **(answers.get("fix") or {})}
    if ans:
        rules["answered"] = sorted(ans, key=_place_order)
    return rules, open_


def stale_edits(systems: list[dict], rules: dict | None) -> list[str]:
    """stale_edits -> the bar edits that no longer fit: their line has another
    number of detected bars than when the edit was made (or is gone). Such an
    edit is never applied. systems: as detected."""
    raw = {e["id"]: int(e.get("bars", e.get("nbars", 0)) or 0) for e in systems}
    out = []
    for t in (rules or {}).get("bar_edits") or []:
        ed = parse_bar_edit(t)
        if ed and raw.get(ed["sid"]) != ed["raw"]:
            out.append(t)
    return out


def mismatch_text(m: dict) -> str:
    where = f" (after {m['prev']})" if m.get("prev") else ""
    return (f"{m['id']}{where}: the barlines count bar {m['counted']}, the printed "
            f"numbers of the source say bar {m['printed']}")


def system_dropped(e: dict) -> bool:
    """system_dropped -> True for a system that no part reads: its map is '-'
    for every staff (a title or a piece of another work above the music, 0.8.63)."""
    m = e.get("map") or []
    return bool(m) and all(x == "-" for x in m)


def _without_dropped(eff: list[dict]) -> list[dict]:
    """The systems for the bar count: a dropped system holds no bars. A
    movement start (`restart`) on a dropped system passes to the next system."""
    out, carry = [], False
    for e in eff:
        if system_dropped(e):
            carry = carry or bool(e.get("restart"))
            out.append({**e, "bars": 0, "nbars": 0, "widths": [], "anchors": [],
                        "repeats": [], "restart": False})
        elif carry:
            out.append({**e, "restart": True})
            carry = False
        else:
            out.append(e)
    return out


def renumber(lay: dict) -> str:
    """Set `bar` and `marks` of every system in a layout from its stored
    widths, repeats, anchors and `bar_rules` (with the bar edits applied).
    A dropped system (system_dropped) counts no bars: the next system
    starts the count. Returns the anchor scheme."""
    systems = lay.get("systems") or []
    eff = _without_dropped(effective_systems(systems, lay.get("bar_rules")))
    starts, marks, scheme = number_bars(eff, lay.get("bar_rules"))
    nums = bar_numbers(eff, starts, lay.get("bar_rules"))
    marks = apply_mark_rules(eff, marks, nums, lay.get("bar_rules"))
    for e, b, bn in zip(systems, starts, nums):
        e["bar"] = b
        e["bar_nums"] = bn
        m = marks.get(e["id"])
        if m:
            e["marks"] = m
        else:
            e.pop("marks", None)
    return scheme


# =============================================================================
# Movement starts with only a tempo mark
# =============================================================================
def _end_bars(rec: dict) -> dict[int, str]:
    """{bar index: "final" or "double"} of a system record."""
    return {**{int(i): "double" for i in rec.get("doubles") or []},
            **{int(i): "final" for i in rec.get("finals") or []}}


def _marked(rec: dict, bar: int, marked: "set | None" = None) -> bool:
    """_marked -> True when a tempo mark that can start a movement stands over the bar (a gradual
    change, "rit.", cannot). marked: these bars, already chosen."""
    if marked is not None:
        return bar in marked
    return any(int(t["bar"]) == bar and not is_gradual(t.get("text") or "") for t in rec.get("tempo") or [])


# ── Tempo marks: the detected ones and the operator's changes ───────────────
MARK_BAR_SP = 3.0       # a mark this far left of a barline belongs to the bar after it


def tempo_items(items) -> dict[tuple[str, int], str]:
    """tempo_items -> {(system id, bar index): text} of a tempo_add or tempo_drop list:
    "<system id>:<bar index>" (index from 0), then the text of an added mark. Unreadable
    entries are left out."""
    out: dict[tuple[str, int], str] = {}
    for x in items or []:
        key, _, text = str(x).strip().partition(" ")
        sid, _, i = key.rpartition(":")
        if sid and i.isdigit():
            out[(sid, int(i))] = " ".join(text.split())
    return out


def detected_bar(e: dict, ef: dict, t: dict) -> int:
    """detected_bar -> the bar index of a detected mark, counted on the barlines of ef (the
    system with the bar edits applied); the stored index without positions."""
    g, wd = e.get("geom") or {}, ef.get("widths") or []
    if not g.get("staves") or not wd or t.get("x") is None:
        return int(t.get("bar") or 0)
    x0 = min(float(st[0]) for st in g["staves"])
    sp = (float(g["staves"][0][2]) - float(g["staves"][0][1])) / 4.0
    edge, bar = x0, 0
    for w in wd[:-1]:
        edge += float(w) * sp
        bar += edge < float(t["x"]) + MARK_BAR_SP * sp
    return bar


def tempo_of(e: dict, ef: dict, rules: dict | None) -> list[dict]:
    """tempo_of -> the tempo marks of a system as the parts print them, in bar order:
    {bar, text, box}; box None for a mark that the operator typed. e: the stored record,
    ef: the record with the bar edits."""
    add = tempo_items((rules or {}).get("tempo_add"))
    drop = tempo_items((rules or {}).get("tempo_drop"))
    out = []
    for t in e.get("tempo") or []:
        i = detected_bar(e, ef, t)
        if (e["id"], i) not in drop:
            out.append({"bar": i, "text": t.get("text") or "", "box": t.get("box"),
                        "own": t.get("own") or []})
    out += [{"bar": i, "text": text, "box": None, "own": []}
            for (sid, i), text in add.items() if sid == e["id"] and text]
    return sorted(out, key=lambda m: m["bar"])


def set_tempo(rules: dict, e: dict, ef: dict, i: int, text: str = "") -> str:
    """set_tempo: remove the tempo mark at bar index i of a system (text ""), or put text
    there in its place. Changes rules (tempo_add, tempo_drop); returns what it did.
    ValueError when there is no such bar, or nothing to remove."""
    sid = e["id"]
    if not 0 <= i < len(ef.get("widths") or e.get("bar_nums") or []):
        raise ValueError(f"no bar {i + 1} in {sid}")
    key = f"{sid}:{i}"
    text = " ".join(text.split())
    add = [x for x in rules.get("tempo_add") or [] if str(x).partition(" ")[0] != key]
    drop = [x for x in rules.get("tempo_drop") or [] if str(x) != key]
    found = [t for t in e.get("tempo") or [] if detected_bar(e, ef, t) == i]
    if text and any(" ".join(str(t.get("text")).split()) == text for t in found):
        done = "as printed"
    else:
        if found:
            drop.append(key)
        if text:
            add.append(f"{key} {text}")
            done = "added"
        elif found or len(add) < len(rules.get("tempo_add") or []):
            done = "removed"
        else:
            raise ValueError(f"no tempo mark at bar {i + 1} of {sid}")
    for k, v in (("tempo_add", add), ("tempo_drop", drop)):
        if v:
            rules[k] = sorted(v)
        else:
            rules.pop(k, None)
    return done


def section_cuts(rec: dict, nbars: int) -> list[tuple[int, str]]:
    """section_cuts -> [(bar index, kind)] of the bars inside a system that end in a final or
    double barline."""
    return sorted((i, k) for i, k in _end_bars(rec).items() if i + 1 < nbars)


def section_breaks(systems: list[dict], marked: "dict | None" = None
                   ) -> tuple[set[str], dict[str, str]]:
    """section_breaks -> (ids of the systems that start a movement, {id of a system whose
    last bar ends in a final or double barline: "final" or "double"}).

    No rest goes past such a barline, with or without a tempo mark after it. A movement
    starts only after a final barline with a tempo mark over the first bar of the next
    system. A mark without such a barline changes nothing."""
    starts: set[str] = set()
    ends: dict[str, str] = {}
    for a, b in zip(systems, systems[1:]):
        kind = _end_bars(a).get(int(a.get("bars") or 0) - 1)
        if kind:
            ends[a["id"]] = kind
            if kind == "final" and _marked(b, 0, None if marked is None else marked.get(b["id"], set())):
                starts.add(b["id"])
    return starts, ends
