# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Nathan Wilkes
"""One list of the open problems of a score (DESIGN.md §12.7): what the operator must answer or
look at before the parts are right. Data only: it reads score.yaml as it is, prints nothing and
adds no analysis. The CLI (`partitor check`, review, the build report) and a platform page show
the same list."""
from __future__ import annotations

import re

from .bars import (
    bar_mismatches, doubtful_barlines, effective_systems, mismatch_text, renumber,
    _movements, system_dropped, zero_first,
)
from .clef import (
    AMB_SHOW, ambitus_candidates, ambitus_report, ambitus_shown, ledger_unread, part_clefs, side_checked,
)
from .proof import _proof_pages, candidate_view, proof_places, staff_place, unstroked_score

# kind -> (basis, severity). basis: uncertain (the analysis is not sure), missing (something is
# not there), conflict (two readings disagree). severity: blocks (the parts are wrong until it
# is answered), harm (the parts may be wrong), look (look at it once).
PROBLEM_KINDS = {
    "system.parts": ("uncertain", "blocks"),
    "bars.count": ("conflict", "blocks"),
    "bars.kept": ("conflict", "harm"),
    "bars.doubtful": ("uncertain", "harm"),
    "clef.odd": ("conflict", "harm"),
    "ambitus.doubt": ("uncertain", "harm"),
    "ambitus.unread": ("uncertain", "look"),
    "turn.playing": ("conflict", "harm"),
    "part.tacet": ("uncertain", "look"),
    "parts.name": ("uncertain", "look"),
}
PROBLEM_SEVERITY = ("blocks", "harm", "look")
STAFF_NAME = re.compile(r"Staff \d+")


def _problem(kind: str, key: str, place: dict, text: str, fixes: list[dict] | None = None,
             severity: str = "", data: "dict | None" = None) -> dict:
    basis, sev = PROBLEM_KINDS[kind]
    out = {"id": f"{kind}:{key}", "kind": kind, "basis": basis, "severity": severity or sev,
           "state": "open", "place": place, "text": text, "fixes": fixes or [], "help": kind}
    if data is not None:
        out["data"] = data
    return out


def _fix(label: str, answer: str, where: str, keep: bool = False, part: str = "") -> dict:
    """_fix -> one fix of a problem: the answer to type in the menu question `where`; part: the
    part to choose first in that menu (ambitus.part), then the answer."""
    out = {"label": label, "answer": answer, "in": where, "cost": "instant", "reversible": True}
    if keep:
        out["keep"] = True
    if part:
        out["part"] = part
    return out


def _place(sid: str, bar: str = "", box: "dict | None" = None, part: str = "") -> dict:
    out = {"system": sid, "bar": bar, "page": box["page"] if box else None,
           "box": {k: box[k] for k in ("x0", "x1", "top", "bottom")} if box else None}
    if part:
        out["part"] = part
    return out


def _system_box(boxes: list) -> "dict | None":
    if not boxes or any(b is None for b in boxes):
        return None
    return {**boxes[0], "x1": boxes[-1]["x1"]}


def _bar_name(e: dict, i: int) -> str:
    nums = e.get("bar_nums") or []
    return str(nums[i]) if 0 <= i < len(nums) else ""


def _checked_by_print(eff: list[dict], rules: dict) -> set[tuple[str, int]]:
    """_checked_by_print -> {(system id, barline)} of the barlines (from 0) that a printed number
    later in their movement checks: bar_mismatches compares that number with the count, and no
    difference means the barline counts right. Not in a movement with a pickup (those numbers
    are not compared). A split bar does not stop it (0.59.0: the check counts split bars)."""
    pick, fix = zero_first(rules), {str(k) for k in (rules.get("fix") or {})}
    out: set[tuple[str, int]] = set()
    for seg in _movements(eff):
        if any(eff[k]["id"] in pick for k in seg):
            continue
        later = False
        for k in reversed(seg):
            e = eff[k]
            at = [int(a[0]) for a in e.get("anchors") or []]
            for i in e.get("weak") or []:
                if later or any(a > int(i) for a in at):
                    out.add((e["id"], int(i)))
            later = later or bool(at) or e["id"] in fix
    return out


def _and(nums: list[int]) -> str:
    """'2', '2 and 4', '2, 3 and 4'."""
    t = [str(x) for x in nums]
    return t[0] if len(t) == 1 else ", ".join(t[:-1]) + " and " + t[-1]


def problems(data: dict) -> list[dict]:
    """problems -> the open problems of the score data, blocks first, then harm, then look; in
    each, in the order of the score. data: as load_item gives it (not changed)."""
    data = {**data, "systems": [dict(e) for e in data.get("systems") or []]}
    systems = data["systems"]
    rules = data.get("bar_rules") or {}
    if systems:
        renumber(data)
    eff = effective_systems(systems, rules)
    pages = _proof_pages(data)
    line = {e["id"]: n for n, e in enumerate(systems, 1)}
    pos = {e["id"]: k for k, e in enumerate(systems)}
    boxes = {e["id"]: proof_places(e, ef, pages) for e, ef in zip(systems, eff)}
    out: list[dict] = []
    order: list[tuple] = []

    def add(p: dict, sid: str, at: int = 0) -> None:
        out.append(p)
        order.append((PROBLEM_SEVERITY.index(p["severity"]), pos.get(sid, len(systems)), at, len(out)))

    known = set(data.get("parts") or []) | {"-", "?"}
    for e in systems:                                  # system.parts
        m = e.get("map") or []
        k = [j + 1 for j, x in enumerate(m) if x == "?"]
        stale = [j + 1 for j, x in enumerate(m) if x not in known]     # a name that is not a part (0.48.0)
        if k or stale:
            text = (f"{e['id']}: the part of staff {', '.join(map(str, k))} is not known." if k else
                    f"{e['id']}: staff {_and(stale)} name{'s' * (len(stale) == 1)} "
                    f"{'a part' if len(stale) == 1 else 'parts'} that "
                    f"{'is' if len(stale) == 1 else 'are'} not in the part list "
                    f"({', '.join(dict.fromkeys(m[j - 1] for j in stale))}).")
            add(_problem("system.parts", e["id"], _place(e["id"], box=_system_box(boxes[e["id"]])),
                         text, [_fix("Give the part of each staff", "", "parts.staff_numbers")]), e["id"])

    in_span: set[str] = set()
    ack = set(rules.get("bars_ack") or [])
    for m in bar_mismatches(eff, {**rules, "bars_ack": []}):  # bars.count, bars.kept
        sid, kept = m["id"], m["key"] in ack
        doubt = doubtful_barlines(systems, rules, m)
        in_span.update(m.get("span") or [])
        if kept and not doubt and m.get("short", 0) >= 0:
            continue                    # the count is behind: no bar is printed twice
        n = line.get(sid)
        b = boxes.get(sid) or []
        box = b[0] if b else None
        fixes = [_fix(f"Remove the barline after bar {_bar_name(eff[pos[s]], i - 1)} in {s}",
                      f"d {line[s]}:{i}", "bars.menu") for s, i in doubt if s in line]
        if kept and not doubt:
            # P-052: the count runs ahead and no barline before it is doubtful (a stroked false
            # barline, or an analysis without the doubtful barlines): the parts print the bars
            # from the printed number to the count twice. Never silent.
            lo = int(m["printed"])
            hi = lo - int(m["short"]) - 1          # short < 0: the bars the count runs ahead here
            twice = f"bar {lo}" if lo == hi else f"bars {lo} to {hi}"
            text = (f"{mismatch_text(m)}. The printed numbers were kept, so the parts show "
                    f"{twice} twice: at the end of the system before and at the start of {sid}. "
                    "Find the false barline before it on the proof and remove it. If the score "
                    "gives these bars their numbers twice on purpose (a first and a second ending), "
                    "nothing is wrong.")
            add(_problem("bars.kept", m["key"], _place(sid, _bar_name(eff[pos[sid]], 0), box),
                         text, [_fix("Find the false barline on the proof and remove it", "", "bars.menu")]), sid)
        elif kept:
            text = (f"{mismatch_text(m)}. The printed numbers were kept, but "
                    f"{len(doubt)} barline(s) before it may be false.")
            add(_problem("bars.kept", m["key"], _place(sid, _bar_name(eff[pos[sid]], 0), box),
                         text, fixes), sid)
        else:
            fixes.append(_fix("Keep the printed numbers as they are", f"k {n}", "bars.menu", keep=True))
            add(_problem("bars.count", m["key"], _place(sid, _bar_name(eff[pos[sid]], 0), box),
                         mismatch_text(m) + ".", fixes), sid)

    if not unstroked_score(systems):                   # bars.doubtful
        printed = _checked_by_print(eff, rules)
        for e, ef in zip(systems, eff):
            if system_dropped(e) or e["id"] in in_span:
                continue
            for i in sorted({int(x) for x in ef.get("weak") or []}):
                if not 0 <= i < int(ef.get("bars", ef.get("nbars", 0)) or 0) - 1:
                    continue
                left, right = _bar_name(ef, i), _bar_name(ef, i + 1)
                b = boxes[e["id"]]
                box = b[i] if i < len(b) and b[i] else None
                if box:                                # the barline itself, as the bar menu frames it
                    box = {**box, "x0": round(box["x1"] - .01, 4), "x1": round(box["x1"] + .01, 4)}
                n = line[e["id"]]
                seen = (e["id"], i) in printed
                add(_problem("bars.doubtful", f"{e['id']}:{left}", _place(e["id"], left, box),
                             f"{e['id']}: the barline between bar {left} and bar {right} has no "
                             "stroke between the staves. " + (
                                 "The printed bar numbers after it agree with the count: it is "
                                 "probably real." if seen else "It may be false."),
                             [_fix(f"Remove the barline (bar {left} and bar {right} become one bar)",
                                   f"d {n}:{i + 1}", "bars.menu"),
                              _fix("It is a real barline", f"r {n}:{i + 1}", "bars.menu", keep=True)],
                             severity="look" if seen else ""), e["id"], i)

    usual = part_clefs(data)                           # clef.odd: one per run of systems
    runs: dict[tuple, list] = {}                       # (part, clef) -> [[first k, last k, staff]]
    amb = data.get("ambitus") or {}                    # clefs_ok: the operator said the clef is right
    left_out = set(data.get("skip") or [])             # a part not extracted: no part file to harm
    for k, e in enumerate(systems):
        for j, (p, c) in enumerate(zip(e.get("map") or [], e.get("clefs") or [])):
            u = usual.get(p, "?")
            if p in ("?", "-") or p in left_out or "+" in u or "?" in (u, c) or c == u:
                continue
            if c in ((amb.get(p) or {}).get("clefs_ok") or []):
                continue
            r = runs.setdefault((p, c), [])
            if r and r[-1][1] == k - 1:
                r[-1][1] = k
            else:
                r.append([k, k, j])
    for (p, c), rs in runs.items():
        u = usual[p]
        octave = {c, u} == {"G2", "G8"}
        for k0, k1, j in rs:
            a, b = systems[k0]["id"], systems[k1]["id"]
            where = f"{a}, staff {j + 1}" if k0 == k1 else f"{a} to {b}"
            add(_problem("clef.odd", f"{p}:{a}", _place(a, box=_system_box(boxes[a]), part=p),
                         f"{where} ({p}): clef {c} was read; the usual clef of this part is {u}."
                         + (" Only the octave is different." if octave else
                            " If the score changes the clef here, this is correct."),
                         [_fix(f"The clef is correct ({c} for {p})", f"clef {c}", "ambitus.part",
                               keep=True, part=p)],
                         severity="look" if octave else ""), a, j)

    skip = set(data.get("skip") or [])
    from_notes = [p for p in data.get("parts") or [] if p not in skip and p != "-" and
                  ((data.get("ambitus") or {}).get(p) or {}).get("from", "auto") in ("auto", "on")]
    if from_notes and ledger_unread(data) and (data.get("layout") or {}).get("ambitus") != "off":
        add(_problem("ambitus.unread", "piece", _place(""),          # ambitus.unread (AMB-PICK)
                     "The notes on ledger lines are not read in this piece: the lowest and "
                     "highest notes may be wrong.",
                     [_fix("Type the ranges", "k", "ambitus.unread"),
                      _fix("Keep no ambitus", "off", "ambitus.unread"),
                      _fix("Use the ranges as read", "keep", "ambitus.unread", keep=True)]), "")
    for p in data.get("parts") or []:                  # ambitus.doubt, parts.name
        if STAFF_NAME.fullmatch(str(p)):
            sp_ = staff_place(data, p, pages)                # the staff framed on the proof
            at_ = _place(sp_["system"] if sp_ else "", box=sp_, part=p)
            add(_problem("parts.name", p, at_, f"{p} has no name.",
                         [_fix("Give the part a name", "", "parts.names")]), "")
        a_ = (data.get("ambitus") or {}).get(p) or {}
        if p in skip or a_.get("from", "auto") not in ("auto", "on") or not a_.get("range") \
                or not ambitus_shown(data, a_):
            continue
        rep = ambitus_report(data, p)
        for side, t in zip(rep["sides"], rep["doubts"]):
            if side_checked(data, p, side):
                continue                               # the operator used this side as it is
            add(_problem("ambitus.doubt", f"{p}:{side}", _place("", part=p),
                         f"{p}: the ambitus {a_['range']} may be wrong: {t}.",
                         [_fix("Look at the notes", "", "ambitus.check", part=p)],
                         data={"side": side, "cands": side_cands(data, p, side, pages)}), "")

    for r in (data.get("built") or {}).get("parts") or []:   # turn.playing
        if int(r.get("bad_turns") or 0):
            add(_problem("turn.playing", r["part"], _place("", part=r["part"]),
                         f"{r['part']}: {r['bad_turns']} page turn(s) while the part plays.",
                         [_fix("Change the layout of the part", "", "layout.pages")]), "")
    for r in (data.get("built") or {}).get("parts") or []:   # part.tacet
        for n in r.get("tacet") or []:
            whole = len(r.get("tacet") or []) == 1 and int(r.get("movements") or 0) <= 1
            add(_problem("part.tacet", f"{r['part']}:{n}", _place("", part=r["part"]),
                         f"{r['part']}: " + ("the piece" if whole else f"movement {n}")
                         + " prints Tacet (every bar of the part is a rest).",
                         [_fix("Keep the rests", f"{r['part']}:tacet=off", "item.set")]), "")
    return [out[t[-1] - 1] for t in sorted(order)]




def side_cands(data: dict, part: str, side: str, pages: "list[int] | None" = None) -> list[dict]:
    """side_cands -> the candidates of a doubtful part side to show (AMB-PICK): every struck one,
    then the first AMB_SHOW that are not struck, each with its number (from 1, in the list of
    clef.ambitus_candidates: the number that x N strikes), pitch, bar, page, system, system id,
    staff, x, step, struck and view (where it stands on the proof: proof.candidate_view)."""
    pages = _proof_pages(data) if pages is None else pages
    sysd = {e["id"]: e for e in data.get("systems") or []}
    out, left = [], AMB_SHOW
    for n, c in enumerate(ambitus_candidates(data, part, side), 1):
        if not c["struck"]:
            if left <= 0:
                continue
            left -= 1
        out.append({"number": n, "pitch": c["pitch"], "bar": c["bar"], "page": c["page"],
                    "system": c["system"], "sid": c["sid"], "staff": c["staff"], "x": c["x"],
                    "step": c["step"], "struck": c["struck"],
                    "view": candidate_view(data, sysd.get(c["sid"]) or {}, c, pages)})
    return out


# the steps of the work (a page shows them as a bar, `check` as lines): id, label, item menu key
JOB_STEPS = (("score", "Score", "t"), ("parts", "Parts", "p"), ("systems", "Systems", "p"),
             ("bars", "Bars", "b"), ("layout", "Layout", "f"), ("build", "Build", "r"),
             ("check", "Check the parts", ""))
# the step of a problem kind, by the start of the kind. Every kind has one row (a test checks).
STEP_OF = (("system.", "systems"), ("bars.", "bars"), ("clef.", "parts"), ("ambitus.", "parts"),
           ("parts.", "parts"), ("part.", "layout"), ("turn.", "check"))


def job_steps(data: dict, probs: list[dict]) -> list[dict]:
    """job_steps -> the steps of the work: id, label, the item menu key, the problem kinds of the
    step, the count of its open problems (for build, 1 while the parts are not built as the settings
    say) and its state: done, open, or not yet (no analysis; for build and check, no parts as set)."""
    read = bool(data.get("systems"))
    built = bool((data.get("built") or {}).get("parts")) and not data.get("pending")
    out = []
    for sid, label, key in JOB_STEPS:
        kinds = [k for k in PROBLEM_KINDS if any(k.startswith(pre) and to == sid for pre, to in STEP_OF)]
        n = sum(1 for p in probs if p["kind"] in kinds)
        if sid == "build":
            n, state = int(not built), "done" if built else "not yet"
        elif n:
            state = "open"
        else:
            state = "not yet" if not read or (sid == "check" and not built) else "done"
        out.append({"id": sid, "label": label, "key": key, "kinds": kinds, "open": n, "state": state})
    return out


def step_lines(data: dict, probs: list[dict]) -> list[str]:
    """step_lines -> one terminal line a step: "  Bars: 2 open"."""
    return [f"  {s['label']}: " + (f"{s['open']} open" if s["state"] == "open" else s["state"])
            for s in job_steps(data, probs)]


def built_parts(data: dict) -> list[dict]:
    """built_parts -> the part files of the last build for a page: part, pages, page turns, turns
    while the part plays, staff height in mm; [] before a build or when changes are not built."""
    if data.get("pending"):
        return []
    return [{"part": r["part"], "pages": int(r.get("pages") or 0), "turns": int(r.get("turns") or 0),
             "bad_turns": int(r.get("bad_turns") or 0), "staff_mm": float(r.get("staff_mm") or 0)}
            for r in (data.get("built") or {}).get("parts") or []]


def problem_lines(probs: list[dict]) -> list[str]:
    """problem_lines -> the problems as numbered lines for a terminal, with the fixes."""
    if not probs:
        return ["  no open problems"]
    out = []
    for k, p in enumerate(probs, 1):
        out.append(f"  {k:>3}  {p['severity']:<6}  {p['text']}")
        for f in p["fixes"]:
            if f["answer"]:
                part = f"{f['part']}, then " if f.get("part") else ""
                out.append(f"              {f['label']}: {part}{f['answer']} in the "
                           f"{f['in'].split('.')[0]} menu")
    return out


def problem_count(probs: list[dict]) -> str:
    """problem_count -> 'blocks 2, harm 5, look 1' (only those with a count)."""
    n = {s: sum(1 for p in probs if p["severity"] == s) for s in PROBLEM_SEVERITY}
    return ", ".join(f"{s} {v}" for s, v in n.items() if v) or "none"
