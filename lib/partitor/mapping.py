# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Nathan Wilkes
"""Staff label to part map."""
from __future__ import annotations

import difflib
import itertools
import math
import re
import unicodedata


_NUMERALS = {"i": 1, "ii": 2, "iii": 3, "iv": 4, "v": 5, "1": 1, "2": 2,
             "3": 3, "4": 4, "5": 5}


# Letters that NFKD does not split into a base letter and a mark.
_LIGATURES = str.maketrans({"œ": "oe", "Œ": "OE", "æ": "ae", "Æ": "AE",
                            "ß": "ss", "ẞ": "SS"})


def fold_accents(text: str) -> str:
    """fold_accents -> text without accents: NFKD, combining marks dropped,
    and \u0153 \u00e6 \u00df written as oe ae ss. Other letters (\u00f8, non-Latin
    scripts) stay. Does not depend on the locale."""
    d = unicodedata.normalize("NFKD", text.translate(_LIGATURES))
    return "".join(c for c in d if not unicodedata.combining(c))


def norm_tokens(text: str) -> list[str]:
    t = re.sub(r"[^\w\s]", " ", fold_accents(text.lower()))
    return [x for x in t.split() if x]


def label_match(label: str, name: str) -> float:
    """label_match -> 0..1 similarity of a printed label and a part name.

    Numbers (I/II/III, 1/2/3) must agree when both have one. A short label
    (T1, A, B) matches by first letter plus number."""
    lt, nt = norm_tokens(label), norm_tokens(name)
    if not lt or not nt:
        return 0.0
    # continuo names are one part: Continuo, Basso continuo, Organo, B.C.
    # (score A: "Continuo" on later systems, "Organo BC" on page 1)
    if CONTINUO_RE.search(label) and CONTINUO_RE.search(name):
        return 1.0
    ln = {_NUMERALS[x] for x in lt if x in _NUMERALS}
    nn = {_NUMERALS[x] for x in nt if x in _NUMERALS}
    m = re.fullmatch(r"([a-z]+)(\d)", lt[0])
    if m:                                   # "t1" -> letter t, number 1
        ln.add(int(m.group(2)))
        lt = [m.group(1)] + lt[1:]
    if ln and nn and ln != nn:
        return 0.0
    if len(lt[0]) <= 2 and nt[0].startswith(lt[0]):
        return 0.9 if (ln == nn) else 0.6
    words = [x for x in lt if x not in _NUMERALS]
    names = [x for x in nt if x not in _NUMERALS]
    if not words or not names:
        return 0.0
    best = max(difflib.SequenceMatcher(None, a, b).ratio()
               for a in words for b in names)
    # an abbreviation: its letters in order in a name word with the same
    # first letter ("Vla" Viola, "Cornet" Cornetto), or the end of a
    # compound ("Pos" in "Altposaune"; numbers or the staff order decide)
    for a in words:
        for b in names:
            if len(a) >= 2 and a[0] == b[0] and _subseq(a, b):
                best = max(best, 0.8)
            elif len(a) >= 3 and a in b and not b.startswith(a):
                best = max(best, 0.7)
    return best if (ln == nn or not ln or not nn) else best * 0.8


def _subseq(a: str, b: str) -> bool:
    """True when the letters of a stand in b in the same order."""
    it = iter(b)
    return all(ch in it for ch in a)


CONTINUO_RE = re.compile(r"continuo|\bb\.?\s*c\.?\b|organ|cembalo|harpsichord|"
                         r"theorb|(?<!f)lute|basso\s+generale", re.IGNORECASE)


# =============================================================================
# Part mapping (per system)
# =============================================================================
def reference_key(rec: dict, index: int) -> tuple[int, int, int]:
    """reference_key -> the sort key of the reference system (the largest wins): the count
    of printed labels, then of staves, then the first. One key for `build_reference` (the
    records of an analysis: "labels", "staves" a list) and for `cli_parts.reference_names`
    (the entries of score.yaml: "labels" may be missing, "staves" a count), so that the names
    an analysis again passes fit the system that takes them (0.48.0)."""
    st = rec.get("staves")
    n = len(st) if isinstance(st, (list, tuple)) else int(st or len(rec.get("map") or []))
    return (sum(1 for x in rec.get("labels") or [] if x and str(x).strip()), n, -index)


def build_reference(sysrecs: list[dict], parts: list[str]) -> tuple[list[str], list[str], dict]:
    """build_reference -> (slot names, slot clefs, reference system record).

    The reference is the system with the most printed labels, then the
    most staves, then the first. Slot names come
    from --parts (one per staff; a repeated name = a two-staff part), else
    from its labels (a repeated label gets a number: two parts); an
    unlabeled staff in the same brace as a labeled one takes that name
    (a two-staff part); else "Staff N"."""
    # the system with the most printed labels (page 1 names every part),
    # then the most staves: a stray system with an extra staff (score A p53,
    # small systems joined) no longer names the parts (0.3.0-dev.21)
    ref = max(sysrecs, key=lambda r: reference_key(r, sysrecs.index(r)))
    n = len(ref["staves"])
    if parts and len(parts) == n:
        names = list(parts)
    else:
        names = [lbl.strip() for lbl in ref["labels"]]
        # Two staves with the same printed label (e.g. "Basso Trombone" and
        # "[Basso] Trombone") are two parts: number them.
        seen: dict[str, int] = {}
        for nm in names:
            if nm:
                seen[nm] = seen.get(nm, 0) + 1
        count: dict[str, int] = {}
        for i, nm in enumerate(names):
            if nm and seen[nm] > 1:
                count[nm] = count.get(nm, 0) + 1
                names[i] = f"{nm} {count[nm]}"
        for i, nm in enumerate(names):
            if not nm and ref["braces"][i] >= 0:
                for j, other in enumerate(names):
                    if other and ref["braces"][j] == ref["braces"][i]:
                        names[i] = other
                        break
        names = [nm if nm else f"Staff {i + 1}" for i, nm in enumerate(names)]
    return names, list(ref["clefs"]), ref


def map_system(rec: dict, slots: list[str], slot_clefs: list[str],
               prev: list[int] | None, slot_braces: list[int] | None = None, near: float = 0.0
               ) -> tuple[list[int], float, float]:
    """map_system -> (slot index per staff, best cost, second-best cost).

    Tries every ordered subset of the reference slots (a reduced system
    keeps score order). Cost per staff: label mismatch 2.0 (no label 0.3
    plus 0.3 per position away from bottom alignment, at most 0.9:
    continuo and bass sit at the bottom), clefs a hint (below), same
    slot as the previous system -0.2; a part in the previous system -0.4
    (also when the staff count changes; 0.3.0-dev.12); clef of another
    family +0.8, another line of the same clef +0.3 (clefs are often
    misread); a braced pair on slots not braced in the reference +1.0, the
    reverse +0.2 (braces are often missed); when the reference's lowest
    part is a continuo, a bottom staff on another part +1.0 and the
    continuo on a higher staff +1.0 (0.3.0-dev.21).

    near (the suggestion for an uncertain system): among the combinations
    within near of the best cost, the one whose clefs fit best is returned:
    fewest staves of another clef family, then of another clef. The two
    costs stay those of the cheapest."""
    n, m = len(rec["staves"]), len(slots)
    if n > m:
        return [], float("inf"), float("inf")
    # the continuo (Continuo, Basso continuo, Organo, B.C.) is the lowest
    # staff of a system (operator request 2026-10-25): the bottom staff takes it,
    # no other staff does
    cont = m - 1 if CONTINUO_RE.search(slots[-1] or "") else None
    # each printed label is compared with each part name once, not again for
    # every combination (24310 for 8 staves in 17 slots)
    ok = [[label_match(lbl, slots[j]) >= 0.7 for j in range(m)] if lbl else None
          for lbl in rec["labels"][:n]]
    rb = rec.get("braces") or []
    braced = bool(slot_braces) and len(rb) == n

    def cont_cost(c: float, k: int, j: int) -> float:
        """c plus the continuo cost of staff k on slot j; all of them are added first."""
        if cont is not None and (j != cont if k == n - 1 else j == cont):
            c += 1.0
        return c

    def staff_cost(c: float, k: int, j: int) -> float:
        """c plus the other cost of staff k on slot j."""
        if ok[k] is not None:
            c += 0.0 if ok[k][j] else 2.0
        else:
            # bottom alignment, capped: in a short system it outweighed
            # the labels below (score A p46: violins above "Vla I")
            c += 0.3 + min(0.9, 0.3 * abs((n - 1 - k) - (m - 1 - j)))
        ck, cj = rec["clefs"][k], slot_clefs[j]
        if not _clef_same(ck, cj):
            # another clef family (G / C / F) weighs more than another
            # line of the same clef (often a misread)
            c += 0.8 if ck[:1] != cj[:1] else 0.3
        if prev is not None:
            if len(prev) == n and prev[k] == j:
                c -= 0.2
            if j in prev:           # the part goes on from the system before
                c -= 0.4
        return c

    def brace_cost(k: int, j1: int, j2: int) -> float:
        """Staves k and k + 1 on the slots j1 and j2. Two staves in one brace (keyboard,
        continuo) map to two slots in one brace of the reference, and the reverse (score B
        p3.s1: misread clefs took the braced continuo for two trombones)."""
        if not braced:
            return 0.0
        br = rb[k] >= 0 and rb[k] == rb[k + 1]
        bs = slot_braces[j1] >= 0 and slot_braces[j1] == slot_braces[j2]
        if br and not bs:
            return 1.0              # a brace found is a strong sign
        return 0.2 if bs and not br else 0.0      # a brace missed is common

    def misfit(k: int, j: int) -> tuple[int, int]:
        a, b = rec["clefs"][k], slot_clefs[j]
        return (int(not _clef_same(a, b) and a[:1] != b[:1]), int("?" not in (a, b) and a != b))

    if math.comb(m, n) > EXHAUSTIVE_MAX:
        return _map_large(n, m, lambda c, k, j: staff_cost(cont_cost(c, k, j), k, j),
                          brace_cost, misfit, near)
    costs = []
    for combo in itertools.combinations(range(m), n):
        c = 0.0
        for k, j in enumerate(combo):
            c = cont_cost(c, k, j)
        for k, j in enumerate(combo):
            c = staff_cost(c, k, j)
        for k in range(n - 1):
            c += brace_cost(k, combo[k], combo[k + 1])
        costs.append((c, combo))
    costs.sort(key=lambda t: t[0])
    best = costs[0]
    second = costs[1][0] if len(costs) > 1 else float("inf")
    pick = best[1]
    if near > 0:
        def worst(t):
            each = [misfit(k, j) for k, j in enumerate(t[1])]
            return (sum(a for a, _ in each), sum(b for _, b in each), t[0])
        pick = min((t for t in costs if t[0] <= best[0] + near + 1e-9), key=worst)[1]
    return list(pick), best[0], second


EXHAUSTIVE_MAX = 1_000_000   # more ordered subsets than this: `_map_large` (C(28, 14) took 7 GB)


def _map_large(n: int, m: int, staff_cost, brace_cost, misfit, near: float
               ) -> tuple[list[int], float, float]:
    """_map_large -> the answer of `map_system` for a large system, staff by staff from the
    bottom (a full score: 14 staves in 28 slots). For each staff and slot it keeps only what can
    still win: the two cheapest rows below, and each row that no other row beats in clef family,
    clef and cost together."""
    order = lambda e: (round(e[0], 9), e[3])            # cost, then the slots, as the full list sorts
    rows: dict[int, list] = {}
    for k in range(n - 1, -1, -1):
        here = {}
        for j in range(k, m - n + k + 1):
            fam, clef = misfit(k, j)
            found = []
            for j2, below in (rows.items() if k < n - 1 else [(None, [(0.0, 0, 0, ())])]):
                if j2 is not None and j2 <= j:
                    continue
                for c, f, cl, slots in below:
                    total = staff_cost(c, k, j) + (brace_cost(k, j, j2) if j2 is not None else 0.0)
                    found.append((total, f + fam, cl + clef, (j, *slots)))
            here[j] = _can_win(found, order)
        rows = here
    ends = sorted((e for v in rows.values() for e in v), key=order)
    best = ends[0]
    second = ends[1][0] if len(ends) > 1 else float("inf")
    pick = best
    if near > 0:
        pick = min((e for e in ends if e[0] <= best[0] + near + 1e-9),
                   key=lambda e: (e[1], e[2], round(e[0], 9), e[3]))
    return list(pick[3]), best[0], second


def _can_win(found: list, order) -> list:
    found.sort(key=order)
    keep = found[:2]
    front = [(found[0][1], found[0][2])] if found else []
    for e in found[1:]:
        if not any(f <= e[1] and c <= e[2] for f, c in front):
            front.append((e[1], e[2]))
            if e not in keep:
                keep.append(e)
    return keep


SUGGEST_NEAR = 0.3      # a suggestion may cost this much more than the cheapest, for better clefs


def _clef_same(x: str, y: str) -> bool:
    """Same clef for the mapping: '?' is any; G2 and G8 are one (the 8 is
    often missed; score C p3.s1 G2 after G8 asked again)."""
    g = {"G2", "G8"}
    return x == "?" or y == "?" or x == y or (x in g and y in g)


def clefs_compatible(a: list[str], b: list[str]) -> bool:
    """True when no staff has two different, both-read clefs ('?' = any)."""
    return len(a) == len(b) and all(_clef_same(x, y) for x, y in zip(a, b))


def assign_maps(sysrecs: list[dict], parts: list[str]) -> tuple[list[str], list[dict]]:
    """assign_maps -> (part names in score order, system entries for the
    layout). Uncertain systems get map '?' entries plus `suggest`. The
    strongest clue for a suggestion: when as many parts have notes in the
    last bar of the system before as the system has staves, those parts go
    on (`ending` of a record: one flag a staff; the others rest and drop
    out). It changes no certain map."""
    slots, slot_clefs, ref = build_reference(sysrecs, parts)
    out = []
    prev = None
    prev_rec: dict | None = None
    prev_certain = False
    going: list[int] | None = None          # slots with notes in the last bar of the system before
    for rec in sysrecs:
        n = len(rec["staves"])
        entry = {"id": rec["id"], "staves": n}
        same_as_prev = (prev_rec is not None and prev_certain and prev is not None
                        and len(prev_rec["staves"]) == n
                        and clefs_compatible(rec["clefs"], prev_rec["clefs"])
                        and not any(rec["labels"]))
        if rec is ref:
            idx = list(range(n))
            entry["map"] = [slots[j] for j in idx]
            entry["why"] = "reference"
        elif same_as_prev:
            # continuity: same staff count, compatible clefs, no new labels
            # (editions print a label when the part on a staff changes)
            idx = list(prev)
            entry["map"] = [slots[j] for j in idx]
            entry["why"] = "same as previous system"
        else:
            idx, best, second = map_system(rec, slots, slot_clefs, prev,
                                           ref.get("braces"))
            if not idx:
                entry["map"] = ["?"] * n
                entry["why"] = f"more staves than the reference ({len(slots)})"
                idx = None
            else:
                names = [slots[j] for j in idx]
                labelled = [k for k, lb in enumerate(rec["labels"]) if lb]
                all_match = bool(labelled) and all(
                    label_match(rec["labels"][k], names[k]) >= 0.7 for k in labelled)
                certain = (n == len(slots)) or (second - best >= 1.0) or \
                          (all_match and second - best >= 0.25)
                # the same parts as the certain system before (one clef
                # misread breaks "same as previous"; score B p3, p6-p7)
                goes_on = (not certain and prev_certain and prev is not None
                           and idx == list(prev) and second - best >= 0.3)
                if certain or goes_on:
                    entry["map"] = names
                    entry["why"] = ("continues previous system" if goes_on else
                                    "labels/clefs" if any(rec["labels"]) else "clefs/order")
                else:
                    entry["map"] = ["?"] * n
                    fit = map_system(rec, slots, slot_clefs, prev, ref.get("braces"), near=SUGGEST_NEAR)[0]
                    if going is not None and len(going) == n and all(
                            not lb or label_match(lb, slots[j]) >= 0.7 for lb, j in zip(rec["labels"], going)):
                        fit = going
                    entry["suggest"] = [slots[j] for j in fit]
                    entry["why"] = f"uncertain (cost {best:.1f} vs {second:.1f})"
        if rec["labels"] and any(rec["labels"]):
            entry["labels"] = rec["labels"]
        entry["clefs"] = rec["clefs"]
        out.append(entry)
        at = idx if "?" not in entry["map"] else [slots.index(x) for x in entry.get("suggest") or []]
        ending = rec.get("ending") or []
        going = sorted({j for j, on in zip(at, ending) if on}) if at and len(ending) == len(at) else None
        prev = idx
        prev_rec = rec
        prev_certain = idx is not None and "?" not in entry["map"]
    return list(dict.fromkeys(slots)), out


# =============================================================================
# Saved systems across a join (P-697)
# =============================================================================
def _join_two(a: dict, b: dict) -> dict:
    """One saved system from two halves, staves in order from the top: the names of the upper
    system, then of the lower one."""
    na, nb = int(a.get("staves") or 0), int(b.get("staves") or 0)
    out = {**a, "staves": na + nb}
    for key, fill in (("map", "?"), ("suggest", "?"), ("clefs", "?"), ("labels", None)):
        if key not in a and key not in b:
            continue
        both = []
        for e, n in ((a, na), (b, nb)):
            v = list(e.get(key) or [])
            if key == "suggest" and len(v) != n:          # an answered half suggests its map
                v = list(e.get("map") or [])
            both += (v + [fill] * n)[:n]
        out[key] = both
    return out


def shared_names(a: dict, b: dict) -> list[str]:
    """The parts that both halves of a join name: their names cannot say what each staff is."""
    def names(e: dict) -> set[str]:
        m = e.get("map") or []
        return set(m if "?" not in m else e.get("suggest") or m) - {"-", "?"}
    return sorted(names(a) & names(b))


def _split_two(e: dict, k: int) -> tuple[dict, dict]:
    """The two halves of a saved system, the upper one with k staves."""
    a, b = {**e, "staves": k}, {**e, "staves": int(e.get("staves") or 0) - k}
    for key in ("map", "suggest", "clefs", "labels"):
        if key in e:
            a[key], b[key] = list(e[key] or [])[:k], list(e[key] or [])[k:]
    return a, b


def open_twice(data: dict) -> dict[str, list[str]]:
    """The open systems of an item with joins whose suggestion puts a part on two staves: id ->
    suggestion. The names given to detect would make that certain."""
    if not data.get("system_joins"):
        return {}
    out = {}
    for e in data.get("systems") or []:
        sug = list(e.get("suggest") or [])
        named = [x for x in sug if x != "-"]
        if "?" in (e.get("map") or []) and len(set(named)) < len(named):
            out[e["id"]] = sug
    return out


def reopen_systems(data: dict, asked: dict[str, list[str]]) -> dict:
    """reopen_systems -> data with each system of asked (id -> suggestion) open again: map '?',
    the suggestion as its answer."""
    for e in data.get("systems") or []:
        sug = asked.get(e["id"])
        if sug and len(sug) == len(e.get("map") or []):
            e["map"], e["suggest"], e["why"] = ["?"] * len(sug), sug, "joined systems"
    return data


def default_suggestion(sug: list[str], why: str = "") -> list[str]:
    """default_suggestion -> what Enter may take of the suggestion of a system. For joined systems
    (`why` 'joined systems') a name that repeats stays one part on two staves only on the next
    staff (a piano cut into two systems of one staff, a grand staff); any other repeat (two choirs
    with the same names) gives '?': that staff has no default, Enter asks for the numbers."""
    if why != "joined systems":
        return list(sug)
    out, last = [], {}
    for j, x in enumerate(sug):
        out.append("?" if x not in ("-", "?") and x in last and last[x] != j - 1 else x)
        last[x] = j
    return out


def split_is_exact(data: dict, cut: str) -> bool:
    """split_is_exact -> True when `cut` ('p5:4') falls inside one saved system whose per-staff lists
    (map, suggest, clefs, labels) all have one entry for each staff: the split of that system by
    regroup_systems then puts each saved answer on its staff with nothing guessed. An entry that
    an older version saved with other list lengths gives False."""
    m = re.fullmatch(r"p(\d+):(\d+)", cut or "")
    if not m:
        return False
    seen = 0
    for e in data.get("systems") or []:
        if not str(e.get("id") or "").startswith(f"p{int(m.group(1))}."):
            continue
        n = int(e.get("staves") or 0)
        if seen < int(m.group(2)) < seen + n:
            return all(len(e[k]) == n for k in ("map", "suggest", "clefs", "labels") if e.get(k))
        seen += n
    return False


def regroup_systems(data: dict, joins: list[str], unjoined: str = "", cuts: "list[str] | tuple" = (),
                    uncut: str = "") -> dict | None:
    """regroup_systems -> the saved score with its systems as the next analysis takes them, or
    None when it changes nothing: each cut of joins ('p5:4') at which a saved system still ends
    joins it to the one below; unjoined (a join taken back) splits the system that spans it. The
    ids of a page are numbered again, and systems_drop and title_asked follow (P-697). A copy;
    pure.

    system_cuts (cuts, 'p5:4' = a system ends after staff 4) split the saved system that spans
    each place, the saved names staying on their staves: both halves keep their maps, except
    that the reference system (the one detect takes its names from) was cut: its halves are
    asked again, the saved names as the suggestion. uncut (a split taken back) joins the two
    halves like a join does.

    Halves of a join that name the same part are joined open (map '?', the saved names as the
    suggestion): a part on two staves is the operator's answer, never a silent result."""
    pages: dict[int, list[tuple[list[str], dict]]] = {}
    for e in data.get("systems") or []:
        m = re.fullmatch(r"p(\d+)\.s\d+", str(e.get("id") or ""))
        if not m:
            return None
        pages.setdefault(int(m.group(1)), []).append(([e["id"]], dict(e)))
    live = [e for e in data.get("systems") or [] if not (e.get("map") and set(e["map"]) == {"-"})]
    ref_id = max(live, key=lambda e: reference_key(e, live.index(e)))["id"] if live else ""
    changed = False
    ops = [(c, "join") for c in joins] + [(unjoined, "split")] * bool(unjoined) \
        + [(c, "cut") for c in cuts] + [(uncut, "join")] * bool(uncut)
    for cut, op in ops:
        m = re.fullmatch(r"p(\d+):(\d+)", cut or "")
        if not m or int(m.group(1)) not in pages:
            continue
        row, k, seen = pages[int(m.group(1))], int(m.group(2)), 0
        for i, (ids, e) in enumerate(row):
            end = seen + int(e.get("staves") or 0)
            if op == "join" and end == k and i + 1 < len(row):
                both = shared_names(e, row[i + 1][1])
                one = _join_two(e, row[i + 1][1])
                if both:
                    one["suggest"] = [s if m == "?" else m for m, s in
                                      zip(one["map"], one.get("suggest") or one["map"])]
                    one["map"] = ["?"] * one["staves"]
                row[i:i + 2] = [(ids + row[i + 1][0], one)]
                changed = True
                break
            if op in ("split", "cut") and seen < k < end:
                halves = _split_two(e, k - seen)
                if op == "cut" and ref_id in ids and "?" not in (e.get("map") or ["?"]):
                    halves = tuple({**h, "suggest": list(h.get("map") or []), "map": ["?"] * int(h["staves"]),
                                    "why": "split system"} for h in halves)
                row[i:i + 1] = [(ids, part) for part in halves]
                changed = True
                break
            seen = end
    if not changed:
        return None
    systems, new_ids = [], {}
    for pno in pages:
        for n, (ids, e) in enumerate(pages[pno], 1):
            e["id"] = f"p{pno}.s{n}"
            systems.append(e)
            for old in ids:
                new_ids.setdefault(old, []).append(e["id"])
    out = {**data, "systems": systems}
    for key in ("systems_drop", "title_asked"):
        if key in data:
            out[key] = list(dict.fromkeys(x for old in data[key] for x in new_ids.get(old, [old])))
    if "systems_drop" in out:                 # a joined system is dropped only when both halves were
        out["systems_drop"] = [e["id"] for e in systems if e["id"] in out["systems_drop"]
                               and set(e.get("map") or ["-"]) <= {"-"}]
    return out
