# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Nathan Wilkes
"""The bars command."""
from __future__ import annotations

import argparse
import contextlib
import io
import re
import time
from pathlib import Path

from . import answers
from .bars import (
    set_tempo, tempo_of,
    _boundaries, _flat_bars, _movements, bar_edits_by_system, bar_evidence, bar_mismatches, barline_edits, barline_now, confirmed_barlines, doubtful_barlines, edited_labels, format_bar_real,
    effective_systems, format_bar_edit, possible_barlines, propose_bar_rules,
    mismatch_text, parse_bar_edit, renumber, toggle_mark,
)
from .cli_common import _item_or_die, bar_summary, locks_item, saved
from .console import Abort, DIM, RST, YLW, _head, _note, _ok, _warn, ask, block, columns, show_help, yes
from .library import item_file, load_item, mark_pending, save_item
from .proof import _proof_pages, annotate_proof, proof_places, system_view, unstroked_score


def confirm_bar_mismatches(item: Path) -> None:
    """Where the printed bar numbers of the source disagree with the count
    of barlines, ask the operator, one place at a time. The parts should
    follow the source score. Where bars are too many, each doubtful
    barline is offered first, the latest first (remove it?), named by the
    bar numbers of the proof. Where bars are missing, each possible
    barline is offered first (default no); then the question to keep the
    printed numbers, which adds no barline. Y keeps them (recorded, not
    asked again); n leaves the place open (the build stops until it is
    settled: partitor bars). The two questions have a default only where
    the count proves it (bars.bar_evidence; default yes); else none:
    Enter asks again and the reason is printed (0.45.0)."""
    data = load_item(item)
    systems = data.get("systems") or []
    rules = dict(data.get("bar_rules") or {})
    ack = list(rules.get("bars_ack") or [])
    asked: set[str] = set()
    declined: set[str] = set()
    renumber(data)
    shown = {e["id"]: [str(x) for x in e.get("bar_nums") or []] for e in systems}      # as the proof
    first = bar_edits_by_system(rules)
    changed = False
    headed = False
    while True:                 # an added barline changes the later places
        ms = [m for m in bar_mismatches(effective_systems(systems, rules), rules)
              if m["key"] not in asked]
        if not ms:
            break
        m = ms[0]
        asked.add(m["key"])
        if not headed:
            _head("Bar numbers: the barline count and the printed numbers differ")
            headed = True
        _warn(f"bars:  {mismatch_text(m)}")
        short = m.get("short", 0)
        removed = 0
        cands = doubtful_barlines(systems, rules, m)

        def kept(sid: str, n: int) -> bool:         # the operator kept it (a no), here or before
            names = edited_labels(shown.get(sid, []),
                                  bar_edits_by_system(rules).get(sid, [])[len(first.get(sid, [])):])
            return n >= len(names) or f"{sid}:{names[n - 1]}|{names[n]}" in declined

        for sid, n in cands:
            if removed >= -short:
                break
            now = bar_edits_by_system(rules).get(sid, [])
            names = edited_labels(shown.get(sid, []), now[len(first.get(sid, [])):])
            if kept(sid, n):
                continue
            ev = bar_evidence(systems, rules, m,
                              {p for p in doubtful_barlines(systems, rules, m) if kept(*p)}, (sid, n))
            e_, ef_ = next((x, y) for x, y in zip(systems, effective_systems(systems, rules))
                           if x["id"] == sid)
            at = proof_places(e_, ef_, _proof_pages(data))
            if yes(f"{sid}: remove the doubtful barline between bar {names[n - 1]} and bar {names[n]}?",
                   True if ev["remove"] else None, key="bars.remove_barline", item=data.get("id"),
                   why=ev["why"],
                   data={"system": sid, "at": at[n - 1] if n <= len(at) else None,
                         "count": {k: ev[k] for k in ("excess", "doubtful", "open", "why")}
                         | {"proves": "remove" if ev["remove"] else ""}}):
                raw = next(int(e.get("bars") or 0) for e in systems if e["id"] == sid)
                rules["bar_edits"] = list(rules.get("bar_edits") or []) + \
                    [format_bar_edit(sid, "j", n, raw)]
                removed += 1
                changed = True
            else:
                declined.add(f"{sid}:{names[n - 1]}|{names[n]}")
        if removed:
            asked.discard(m["key"])
            if any(x["key"] == m["key"] for x in bar_mismatches(effective_systems(systems, rules), rules)):
                asked.add(m["key"])
            else:
                continue
        if short > 0:
            places = possible_barlines(systems, rules, m)
            _warn(f"bars:  {short} barline(s) may be missing in {', '.join(m['span'])}; "
                  f"{len(places)} uncertain barline(s) found there")
            picked = [pl for pl in places
                      if yes(f"{pl[0]}: add the uncertain barline in bar {pl[1]} at {pl[2]} % "
                             "of its width?", False, key="bars.add_barline", item=data.get("id"),
                             data={"system": pl[0], "at": bar_place(data, systems, rules, *pl)})]
            if picked:
                rules["bar_edits"] = list(rules.get("bar_edits") or []) + \
                    barline_edits(systems, picked)
                changed = True
                if len(picked) >= short:
                    continue
            _note("Keeping the printed numbers adds no barline: where one is missed, "
                  "two bars stay one. See the proof; add it with partitor bars (a)")
        ev = bar_evidence(systems, rules, m)
        if yes(f"{m['id']}: keep the printed numbers (the source's own numbering)?",
               True if ev["keep"] else None, key="bars.keep_printed", item=data.get("id"), why=ev["why"],
               data={"count": {k: ev[k] for k in ("excess", "missing", "doubtful", "why")}
                     | {"proves": "keep" if ev["keep"] else ""}, "system": m["id"],
                     "view": next((system_view(data, e) for e in systems if e["id"] == m["id"]), None)}):
            ack.append(m["key"])
            rules["bars_ack"] = ack
            changed = True
        else:
            _note(f"{m['id']}: left open. Mend the barlines (partitor bars: d delete, a add), "
                  "keep the printed numbers (k), or set the number (f N=B); the build stops until then")
    if changed:
        data["bar_rules"] = rules
        mark_pending(data, "bar numbers")
        save_item(item, data)


def bar_place(data: dict, systems: list[dict], rules: dict, sid: str, n: int,
              pct: "int | None" = None) -> "dict | None":
    """bar_place -> where bar n (from 1) of a system stands on the proof, as proof_places gives
    it; with pct a line at that percent of the bar's width (x0 = x1). None without positions.
    The page frames it and scrolls to it (0.50.0: bars.add_barline, bars.split)."""
    pair = next(((x, y) for x, y in zip(systems, effective_systems(systems, rules)) if x["id"] == sid), None)
    at = proof_places(*pair, _proof_pages(data)) if pair else []
    if not 1 <= n <= len(at) or at[n - 1] is None:
        return None
    p = dict(at[n - 1])
    if pct is not None:
        x = round(p["x0"] + (p["x1"] - p["x0"]) * float(pct) / 100.0, 4)
        p.update(x0=x, x1=x)
    return p


def _answered(rules: dict, place: str) -> None:
    """_answered: the operator answered the bar question of a place (a system id for a pickup or
    an incipit, '<id>:<bar index>' for a split): an analysis again keeps the answer (0.38.0)."""
    if place not in rules["answered"]:
        rules["answered"].append(place)


def drop_stale_splits(data: dict) -> list[str]:
    """drop_stale_splits -> the proposed split bars (not answered yet) that the bar widths do not
    propose any more after the barline edits (bar_rules.bar_edits), dropped from
    data['bar_rules']['split']. A false barline cuts a bar in two short pieces; after its removal
    the bar is a full bar, not the half of a split bar (SPLIT-1)."""
    rules = data.get("bar_rules") or {}
    answered = set(rules.get("answered") or [])
    ask_s = [k for k in rules.get("split") or [] if k not in answered]
    if not ask_s or not rules.get("bar_edits"):
        return []
    fresh = set(propose_bar_rules(effective_systems(data.get("systems") or [], rules))["split"])
    stale = [k for k in ask_s if k not in fresh]
    split = [k for k in rules.get("split") or [] if k not in stale]
    for k in stale:
        sid, i = k.split(":")
        if int(i) == 1 and f"{sid}:0" not in split:
            # the short bar before the repeat is the first bar of its system: it completes the
            # last bar of the system before (a split across the system break)
            split.append(f"{sid}:0")
            _note(f"bars:  {k}: the bar after the repeat is a full bar now; the first bar of {sid} "
                  "may complete the last bar of the system before")
        else:
            _note(f"bars:  {k}: no split bar after the barline edits (the bars are full bars now)")
    if stale:
        data["bar_rules"] = {**rules, "split": split}
    return stale


def confirm_bar_rules(item: Path) -> None:
    """Ask about each proposed pickup (a pickup, an incipit or neither) and
    split bar (detect proposes them from bar widths), then renumber and save."""
    confirm_bar_mismatches(item)
    data = load_item(item)
    rules = data.get("bar_rules") or {"pickup": [], "split": [], "fix": {}}
    if drop_stale_splits(data):
        # a split proposed from the widths before a false barline was removed: the bar after the
        # repeat is a full bar now (SPLIT-1, 0.61.1: the halves of a bar cut by a false barline
        # looked short, and the default yes shifted the numbers by one). The count changed:
        # the bar number questions come again.
        save_item(item, data)
        confirm_bar_mismatches(item)
        data = load_item(item)
        rules = data.get("bar_rules") or {"pickup": [], "split": [], "fix": {}}
    if data.get("bar_rules_status") == "confirmed":
        return
    keep_i = list(rules.get("incipit") or [])
    answered = list(rules.get("answered") or [])   # kept from an earlier analysis (0.38.0)
    ask_p = [s for s in rules.get("pickup") or [] if s not in answered]
    ask_s = [k for k in rules.get("split") or [] if k not in answered]
    keep_p = [s for s in rules.get("pickup") or [] if s in answered]
    keep_s = [k for k in rules.get("split") or [] if k in answered]
    if ask_p or ask_s:
        _head("Bar numbers (see proof.pdf)")
        for sid in ask_p:
            answered.append(sid)
            ans = ask(f"{sid}: the first bar is short. p = a pickup (bar 0, the next bar is 1); "
                      "i = an incipit (the original notation: kept in the part, no number, "
                      "the next bar is 1); n = neither  [P/i/n]", "p", key="bars.pickup", kind="choice",
                      item=data.get("id"),
                      choices=[("p", "pickup"), ("i", "incipit"), ("n", "neither")],
                      data={"system": sid, "at": bar_place(data, data.get("systems") or [], rules, sid, 1)}).lower()
            form = (answers.forms_of("bars.pickup", ans) or ["pickup"])[0]
            if form == "incipit":
                keep_i.append(sid)
            elif form != "neither":             # p, and any other answer, as before
                keep_p.append(sid)
        for key in ask_s:
            answered.append(key)
            sid, i = key.split(":")
            text = (f"{sid}, bar 1: before a repeat, completes the last bar of the system before. "
                    "Count the two as one bar?" if int(i) == 0 else
                    f"{sid}, bar {int(i) + 1}: after a repeat, completes the short bar "
                    "before it. Count the two as one bar?")
            if yes(text, key="bars.split", item=data.get("id"),
                   data={"system": sid, "at": bar_place(data, data.get("systems") or [], rules, sid,
                                                        int(i) + 1)}):
                keep_s.append(key)
    data["bar_rules"] = {**rules, "pickup": keep_p, "split": keep_s,
                         "fix": rules.get("fix") or {}}
    if keep_i:
        data["bar_rules"]["incipit"] = keep_i
    if answered:
        data["bar_rules"]["answered"] = answered
    data["bar_rules_status"] = "confirmed"
    renumber(data)
    save_item(item, data)
    print(f"     bars: {bar_summary(data)}")


STUB_SP = 8.0     # a first bar this narrow (a clef, no music) before a repeat start is a stub
# a large key signature makes the stub wider: up to STUB_KEY_SP, and then clearly
# narrower than the other bars of its system (measured: stubs 8.9-9.6 sp, bars with music 15 sp)
STUB_KEY_SP = 12.0
STUB_SHARE = 0.85

_COL = 40     # width of the left column of the help; the right column is 40 wide too (80 in all)

_HELP_LEFT = [
    "NUMBERS",
    "k N        keep the printed numbers",
    "f N=B      fix: system N starts at B",
    "f N=       clear that number",
    "p N        pickup: starts at bar 0",
    "i N        incipit: shown, no number",
    "s N:I      split bar: bar I ends the",
    "           bar before (one number)",
    "(the same command again = off)",
    "",
    "CHECK",
    "v [N]      draw proof.pdf (not saved)",
    "x          leave, save nothing",
    "?          notes, an example and help",
    "Enter      save and finish",
]
_HELP_RIGHT = [
    "BARLINES (a wrong one in the proof)",
    "a N:I [P]  add a barline in bar I at P %",
    "d N:I      delete barline after bar I",
    "u N        undo the last a / d of N",
    "b N        list the bars of system N",
    "r N:I      the ? after bar I is real",
    "",
    "REHEARSAL LETTERS",
    "m B [B..]  letter on/off at bar B",
    "m N:I      letter at bar I of system N",
    "",
    "TEMPO MARKS (in every part)",
    "t B TEXT   mark at bar B (or t N:I TEXT)",
    "t B        remove the mark at bar B",
]
_HELP_LEGEND = "N system (number or p8.s2)  I bar in system  B bar number  P percent"


BARS_HELP = columns(_HELP_LEFT, _HELP_RIGHT, _COL) + f"\n  {_HELP_LEGEND}\n"

BARS_NOTES = """\
  N     the number of the system in the list, or its name on the proof (p8.s2).
  k N   keep the printed numbers of the source at system N (when the count and the
        source differ and the source is right).
  i N   incipit: the first bar of the movement at system N shows the original
        notation. It stays in the part with no number; the next bar is 1.
        p and i on the same system replace each other; the same command again = off.
  s N:I bar I of system N completes the bar before it: both keep one number (a bar
        cut by a system break, a repeat sign or a change of mensuration).
        The same command again = off.
  a N:I [P]  add a barline in bar I at P % of its width (50 without P). I
        may also be the bar after the last barline (a barline missed before a
        sign at the end of the system). Uncertain barlines (with a time or mensuration sign
        close beside them) stand under a difference.
  d N:I delete the barline after bar I. For a clef stub before a repeat sign (a
        narrow first bar with no music; the list names it): d N:1; the repeat sign stays.
  r N:I the barline after bar I of system N is real: its orange ? goes away and no
        question offers to remove it. The same command again = doubtful again.
  t B TEXT  put a tempo mark at bar B (or N:I); it takes the place of a mark that was
        read there. t B without a text removes the mark: its copies, and the mark
        where it is printed over the whole system. A part keeps what the source
        prints above its own staff.
  x     leave the menu without saving the edits made in it.
  v     bar numbers in magenta above the top staff, a tick at each barline, boxed
        letters. v N tells the proof page of system N.
"""

BARS_EXAMPLE = """\
  Example: the last bar of system 21 (p7.s4) is a half bar. Its other half is the
  first bar after the clef and the repeat sign on system 22 (p8.s1, a new
  mensuration). Both halves are bar 48. A letter E marks the start of system 22.
    b 22      bar 1 is only 5.7 sp wide: a clef stub, not a bar
    d 22:1    delete the barline after the stub (the repeat sign stays)
    s 22:1    bar 1 of system 22 completes the bar before it (both are 48)
    m 22:1    letter at bar 1 of system 22 (m 48 would mark the half bar of system 21)
    m 22:2    the automatic letter after a repeat sign now stands on bar 2 of
              system 22 (the first full bar): remove it. The list below each m
              shows where the letters stand.
    v         draw proof.pdf, look at the proof page, then Enter to save
"""


def bar_span_text(nums: list[int]) -> str:
    """'bars 48-50' for counting numbers, 'bars 48 48 49 50' otherwise."""
    if not nums:
        return ""
    if len(nums) == 1:
        return f"bar {nums[0]}"
    if all(b - a == 1 for a, b in zip(nums, nums[1:])):
        return f"bars {nums[0]}-{nums[-1]}"
    return "bars " + " ".join(str(n) for n in nums)


def stub_bar(e: dict) -> bool:
    """A system's first bar is a stub (the clef and key before the repeat sign, no music):
    it ends at a repeat start and is under STUB_SP wide, or under STUB_KEY_SP and
    narrower than STUB_SHARE of the median of the other bars."""
    w = [float(x) for x in e.get("widths") or []]
    if not w or not any(int(r[0]) == 0 and r[1] == "start" for r in e.get("repeats") or []):
        return False
    rest = sorted(w[1:])
    med = (rest[(len(rest) - 1) // 2] + rest[len(rest) // 2]) / 2 if rest else 0.0
    return w[0] < STUB_SP or (w[0] < STUB_KEY_SP and w[0] < STUB_SHARE * med)


def bars_listing(sy: dict, ef: dict, rules: dict, ln: int) -> list[str]:
    """Lines of `b N`: every bar of line ln with its number, width, printed
    number of the source, split and letter. sy: stored entry (renumbered);
    ef: the entry with the bar edits applied."""
    nums = sy.get("bar_nums") or []
    wd = ef.get("widths") or []
    printed = {int(a[0]): int(a[1]) for a in ef.get("anchors") or []}
    marks = {int(m[0]): m[1] for m in sy.get("marks") or []}
    raw, cur = int(sy.get("bars") or 0), int(ef.get("bars") or 0)
    out = [f"system {ln} {sy['id']}: {cur} bar(s)"
           + (f" (detected {raw})" if raw != cur else "")]
    for i, num in enumerate(nums):
        tags = []
        if f"{sy['id']}:{i}" in (rules.get("split") or []):
            tags.append("completes the bar before it")
        if i in printed:
            tags.append(f"source prints {printed[i]}")
        if i in marks:
            tags.append(f"letter {marks[i]}")
        if i == 0 and stub_bar(ef):
            tags.append(f"clef stub: d {ln}:1")
        out.append(f"   {i + 1}: bar {num}  width {wd[i]:g}" if i < len(wd)
                   else f"   {i + 1}: bar {num}")
        if tags:
            out[-1] += "   " + "; ".join(tags)
    return out


def _line(arg: str, systems: list[dict]) -> int:
    """_line -> the list number (from 1) of the system that `arg` names: its number in the
    list or its id (p8.s2). Else ValueError (0 or a negative number must not reach the last
    systems)."""
    word = arg.strip()
    for n, e in enumerate(systems, 1):
        if e["id"] == word:
            return n
    v = int(word)
    if not 1 <= v <= len(systems):
        raise ValueError(arg)
    return v


def _at(word: str, systems: list[dict]) -> tuple[int, int]:
    """_at 'N:I' -> (list number, I); N as in _line, I = a bar of the system, from 1."""
    n, sep, i = word.rpartition(":")
    if not sep or not i.isdigit():
        raise ValueError(word)
    return _line(n, systems), int(i)


def menu_data(systems: list[dict], eff: list[dict], rules: dict, ms: list[dict],
              base: dict, changed: bool, pages: "list[int] | None" = None,
              cands: "list[str] | None" = None) -> dict:
    """menu_data -> what a page needs to offer the bar edits as forms (DESIGN.md §12.6): every
    barline that can be removed and every bar that can be split, named by the numbers of the
    proof on the screen, the edits made since then, and the open differences. Each entry holds
    the menu command that does it. base: {system id: (edits in the proof, bar names there)}.
    0.50.0: `systems`, each system with its first bar, pickup, incipit and whether it starts a
    movement (p N, i N, f N=B), and `completes`, the bars after a repeat sign that may complete
    the bar before them (cands, 'id:i'; s N:I)."""
    by = bar_edits_by_system(rules)
    joins, bars, pending, line_of = [], [], [], {e["id"]: n for n, e in enumerate(systems, 1)}
    confirmed, plain = [], unstroked_score(systems)
    rows, completes, tempos = [], [], []
    for n, (e, ef) in enumerate(zip(systems, eff), 1):
        sid = e["id"]
        old, names = base[sid]
        mine = by.get(sid, [])
        kept = [x["text"] for x in mine[:len(old)]] == old
        new = mine[len(old):] if kept else []
        if kept:
            labels = edited_labels(names, new)
        else:                                   # an edit that the proof shows was taken back
            labels = [str(x) for x in e.get("bar_nums") or []]
        weak = set() if plain else {int(i) for i in ef.get("weak") or []}
        for r in confirmed_barlines(e, rules):
            at = barline_now(e, mine, r)
            if at is not None and at + 1 < len(labels):
                confirmed.append({"cmd": f"r {n}:{at + 1}", "system": sid, "left": labels[at],
                                  "right": labels[at + 1]})
        tempos += [{"cmd": f"t {n}:{m['bar'] + 1}", "system": sid, "text": m["text"],
                    "bar": labels[m["bar"]]} for m in tempo_of(e, ef, rules) if m["bar"] < len(labels)]
        places = proof_places(e, ef, pages or [])
        m_ = re.fullmatch(r"p(\d+)\.s(\d+)", sid)
        rows.append({"n": n, "id": sid, "where": f"page {m_[1]}, system {m_[2]}" if m_ else sid,
                     "first": labels[0] if labels else str(e.get("bar", "")),
                     "pickup": sid in (rules.get("pickup") or []), "incipit": sid in (rules.get("incipit") or []),
                     "movement": n == 1 or bool(e.get("restart")), "fixed": sid in (rules.get("fix") or {})})
        for c in cands or []:
            csid, _, ci = c.rpartition(":")
            if csid == sid and int(ci) < len(labels):
                completes.append({"cmd": f"s {n}:{int(ci) + 1}", "system": sid, "bar": labels[int(ci)],
                                  "on": c in (rules.get("split") or [])})
        for i, name in enumerate(labels, 1):
            bars.append({"cmd": f"a {n}:{i}", "system": sid, "bar": name,
                         "at": places[i - 1] if len(places) == len(labels) else None})
            if i < len(labels):
                joins.append({"cmd": f"d {n}:{i}", "system": sid, "left": name, "right": labels[i],
                              "doubt": i - 1 in weak})
                if i - 1 in weak:
                    joins[-1]["real"] = f"r {n}:{i}"
        for k, ed in enumerate(new):
            before = edited_labels(names, new[:k])
            if ed["op"] == "j" and ed["n"] < len(before):
                text = f"combine bar {before[ed['n'] - 1]} and bar {before[ed['n']]}"
            else:
                what = before[ed["n"] - 1] if ed["n"] <= len(before) else "after the last barline"
                text = f"split bar {what} at {ed['pct']} %"
            pending.append({"system": sid, "text": text, "undo": f"u {n}" if k == len(new) - 1 else ""})
        if not kept:
            pending.append({"system": sid, "text": "a saved bar edit was taken back: show the changes "
                            "on the proof for its numbers", "undo": ""})
    return {"changed": changed, "joins": joins, "bars": bars, "pending": pending,
            "confirmed": confirmed, "systems": rows, "completes": completes, "tempo": tempos,
            "differences": [{"text": mismatch_text(m), "keep": f"k {line_of[m['id']]}"} for m in ms
                            if m["id"] in line_of]}


def _proof_base(data: dict, rules: dict) -> dict:
    """_proof_base -> {system id: (edit texts, bar names)} of a proof drawn from data."""
    by = bar_edits_by_system(rules)
    return {e["id"]: ([x["text"] for x in by.get(e["id"], [])], [str(x) for x in e.get("bar_nums") or []])
            for e in data.get("systems") or []}


@locks_item
def cmd_bars(a: argparse.Namespace) -> int:
    """bars <id>: set pickups, split bars, barlines, system-start numbers and
    rehearsal letters by hand; saved, not built. v draws proof.pdf with the
    unsaved edits; x leaves without saving. Each line: one key and a value."""
    start = time.monotonic()
    item = _item_or_die(a.id)
    data = load_item(item)
    systems = data.get("systems") or []
    rules = data.get("bar_rules") or {}
    rules = {**rules, "pickup": list(rules.get("pickup") or []),
             "incipit": list(rules.get("incipit") or []),
             "split": list(rules.get("split") or []), "fix": dict(rules.get("fix") or {}),
             "bar_edits": list(rules.get("bar_edits") or []),
             "bars_ack": list(rules.get("bars_ack") or []),
             "bars_real": list(rules.get("bars_real") or []),
             "answered": list(rules.get("answered") or [])}
    movement_first = [e["id"] for k, e in enumerate(systems) if k == 0 or e.get("restart")]
    line_of = {e["id"]: n_ for n_, e in enumerate(systems, 1)}
    changed = False
    base: "dict | None" = None            # the bars as the proof on the screen names them
    last: list[str] = []                 # output of the last command, shown again under the help
    buf, out = io.StringIO(), contextlib.ExitStack()
    try:
        while True:
            out.close()                  # the last command is done: its output moves under the help
            last, buf = buf.getvalue().splitlines(), io.StringIO()
            data["bar_rules"] = rules
            renumber(data)
            edit_notes: list[str] = []
            eff = effective_systems(systems, rules, edit_notes)
            cands = []                   # bars after a repeat sign: split candidates
            for seg in _movements(eff):
                flat = _flat_bars(eff, seg)
                for b in _boundaries(eff, seg, flat):
                    k, i = flat[b]
                    cands.append(f"{eff[k]['id']}:{i}")
            with block() as screen:
                ms = bar_mismatches(eff, rules)
                if base is None:
                    base = _proof_base(data, rules)
                _head(f"Bar numbers: {data.get('id')}   "
                      + ("(edits not saved: Enter saves)" if changed else "(no edits yet)"))
                for t in edit_notes:
                    _warn(f"bars:  {t}")
                for n_, e in enumerate(systems, 1):
                    tags = []
                    if e["id"] in rules["pickup"]:
                        tags.append("pickup")
                    if e["id"] in rules["incipit"]:
                        tags.append("incipit")
                    if e["id"] in rules["fix"]:
                        tags.append("fixed")
                    mine_ = [t for t in rules["bar_edits"]
                             if parse_bar_edit(t) and parse_bar_edit(t)["sid"] == e["id"]]
                    found_ = rules.get("bars_found") or []
                    if any(t in found_ for t in mine_):
                        tags.append("barline added from printed numbers")
                    if any(t not in found_ for t in mine_):
                        tags.append("bars edited")
                    if confirmed_barlines(e, rules):
                        tags.append("barline confirmed")
                    bn_ = e.get("bar_nums") or []
                    if any(k_.startswith(e["id"] + ":") for k_ in rules["split"]):
                        tags.append("split bar")
                    tags += [f"mark {m[1]} at bar {bn_[m[0]]}" for m in (e.get("marks") or [])
                             if m[0] < len(bn_)]
                    tags += [f"tempo \"{m['text']}\" at bar {bn_[m['bar']]}"
                             for m in tempo_of(e, eff[n_ - 1], rules) if m["bar"] < len(bn_)]
                    span = bar_span_text(bn_) if bn_ else f"starts at bar {e['bar']}"
                    print(f"  {n_:2d}  {e['id']:7s} {span}"
                          f"{'  (' + ', '.join(tags) + ')' if tags else ''}")
                if ms:
                    print(f"  {YLW}The barline count and the printed numbers of the source differ "
                          f"(the build stops until each is settled):{RST}")
                    for m in ms:
                        ln_ = line_of.get(m['id'], '?')
                        print(f"     system {ln_}: {mismatch_text(m)}")
                        ef_ = eff[ln_ - 1] if isinstance(ln_, int) else {}
                        for sid_, n_, p_ in possible_barlines(systems, rules, m):
                            print(f"       uncertain barline in {sid_}: a {line_of[sid_]}:{n_} {p_}")
                        if ef_ and stub_bar(ef_):
                            print(f"       its first bar is only {float(ef_['widths'][0]):g} sp wide "
                                  f"(a clef before a repeat sign, no music): d {ln_}:1 removes it")
                    print("     The parts should follow the source. Fix with:")
                    print("       k N  keep the printed numbers      f N=B  set the number of system N")
                    print("       a / d  mend a barline")
                    print("       s N:I  split bar: the halves get one number")
                print(BARS_HELP, end="")
                if cands:
                    places = []
                    for c in cands:
                        sid_, _, i_ = c.rpartition(":")
                        places.append(f"{line_of[sid_]}:{int(i_) + 1}{'*' if c in rules['split'] else ''}")
                    print("  Repeat signs (s N:I): " + "  ".join(places) + "   (* = on)")
                for t_ in last:
                    print(t_)
            cmd = ask(">", "", key="bars.menu", kind="menu", item=data.get("id"), context=screen.getvalue().rstrip(),
                      data=menu_data(systems, eff, rules, ms, base, changed,
                                     _proof_pages(data), cands), qhelp=False).strip()
            if not cmd:
                break
            if answers.forms_of("bars.menu", cmd) is None:      # no form of the answer list
                out.enter_context(contextlib.redirect_stdout(buf))
                print(f"     {YLW}unknown: {cmd}   (? = help){RST}")
                continue
            if cmd == "x":
                if changed:
                    annotate_proof(item)            # `v` may have drawn the edits: the saved proof again
                    _note("bars:  nothing saved")
                return 0
            op, _, arg = cmd.partition(" ")
            out.enter_context(contextlib.redirect_stdout(buf))
            try:
                if op == "?":                       # the notes of this menu, then its help (console.show_help)
                    if not arg.strip():
                        print(BARS_NOTES + "\n" + BARS_EXAMPLE, end="")
                    show_help("bars.menu", (), arg.strip())
                    continue
                if op == "v":
                    ln_ = _line(arg, systems) if arg.strip() else None
                    if not item_file(item, "proof.pdf").is_file():
                        print(f"     {YLW}no proof.pdf: analyse again makes it{RST}")
                        continue
                    annotate_proof(item, data)
                    base = _proof_base(data, rules)
                    g_ = (systems[ln_ - 1].get("geom") or {}).get("page") if ln_ else None
                    first_ = (_proof_pages(data) or [1])[0]
                    _ok("proof.pdf drawn with the edits (not saved yet)"
                        + (f": system {ln_} is on proof page {int(g_) - first_ + 1} "
                           f"(source page {g_})" if g_ else ""))
                    continue
                if op == "p":
                    sid = systems[_line(arg, systems) - 1]["id"]
                    if sid not in movement_first:
                        print(f"     {YLW}system {arg} does not start a movement{RST}")
                        continue
                    if sid in rules["incipit"]:
                        rules["incipit"].remove(sid)
                    if sid in rules["pickup"]:
                        rules["pickup"].remove(sid)
                    else:
                        rules["pickup"].append(sid)
                    _answered(rules, sid)
                elif op == "i":
                    sid = systems[_line(arg, systems) - 1]["id"]
                    if sid not in movement_first:
                        print(f"     {YLW}system {arg} does not start a movement{RST}")
                        continue
                    if sid in rules["pickup"]:
                        rules["pickup"].remove(sid)
                    if sid in rules["incipit"]:
                        rules["incipit"].remove(sid)
                    else:
                        rules["incipit"].append(sid)
                    _answered(rules, sid)
                elif op == "s":
                    word_, = arg.split()                   # s N:I: bar I of system N
                    ln, i = _at(word_, systems)
                    sy, ef = systems[ln - 1], eff[ln - 1]
                    key = f"{sy['id']}:{i - 1}"
                    if key in rules["split"]:              # off needs no check: a bar edit may
                        rules["split"].remove(key)         # have made the place wrong
                        _answered(rules, key)
                        print(f"     split off: {ln}:{i}")
                    else:
                        cur = int(ef.get("bars") or 0)
                        if not 1 <= i <= cur:
                            print(f"     {YLW}system {ln} has {cur} bar(s): bar 1-{cur}{RST}")
                            continue
                        if i == 1 and (ln == 1 or sy.get("restart")):
                            print(f"     {YLW}system {ln} starts a movement: no bar before it{RST}")
                            continue
                        if i == 2 and stub_bar(ef):
                            print(f"     {YLW}bar 1 of system {ln} is a clef stub: delete its barline "
                                  f"first (d {ln}:1), then s {ln}:1{RST}")
                            continue
                        rules["split"].append(key)
                        _answered(rules, key)
                        print(f"     split on: {ln}:{i} completes the bar before it")
                elif op == "m":
                    words_ = arg.replace(",", " ").split()
                    if not words_:
                        raise ValueError(arg)
                    for w_ in words_:
                        if ":" in w_:                      # m N:I
                            ln, i = _at(w_, systems)
                            if i < 1:
                                raise ValueError(w_)
                            tgt = (systems[ln - 1]["id"], i - 1)
                            label = f"bar {i} of system {ln}"
                        else:
                            tgt, label = int(w_), f"bar {int(w_)}"
                        try:
                            res = toggle_mark(rules, systems, tgt)
                        except ValueError:
                            print(f"     {YLW}no {label} (bars "
                                  f"{min(min(e.get('bar_nums') or [0]) for e in systems)}-"
                                  f"{max(max(e.get('bar_nums') or [0]) for e in systems)}){RST}")
                            continue
                        print(f"     mark at {label}: {res}")
                        data["bar_rules"] = rules
                        renumber(data)          # the next bar sees the new letters
                        changed = True
                        print("     letters now: " + (", ".join(
                            f"{m_[1]} = bar {e_['bar_nums'][m_[0]]} (system {n_}, bar {m_[0] + 1})"
                            for n_, e_ in enumerate(systems, 1) for m_ in e_.get("marks") or []
                            if m_[0] < len(e_.get("bar_nums") or [])) or "none"))
                elif op == "t":
                    word_, _, text_ = arg.strip().partition(" ")
                    if ":" in word_:
                        ln, i = _at(word_, systems)
                    else:                                  # the first bar with that number
                        ln, i = next(((n_, e_["bar_nums"].index(int(word_)) + 1)
                                      for n_, e_ in enumerate(systems, 1)
                                      if int(word_) in (e_.get("bar_nums") or [])), (0, 0))
                        if not ln:
                            print(f"     {YLW}no bar {int(word_)}{RST}")
                            continue
                    try:
                        done = set_tempo(rules, systems[ln - 1], eff[ln - 1], i - 1, text_)
                    except ValueError as e_:
                        print(f"     {YLW}{e_}{RST}")
                        continue
                    print(f"     tempo mark at bar {i} of system {ln}: {done}")
                elif op in ("d", "a"):
                    w_ = arg.split()
                    if not 1 <= len(w_) <= (2 if op == "a" else 1):
                        raise ValueError(arg)
                    ln, n = _at(w_[0], systems)
                    sy = systems[ln - 1]
                    raw = int(sy.get("bars") or 0)
                    cur = int(eff[ln - 1].get("bars") or 0)
                    if op == "d":                          # stored as op j (config.py)
                        if not 1 <= n <= cur - 1:
                            print(f"     {YLW}system {ln} has {cur} bar(s): no barline to delete "
                                  f"after bar {n}{RST}")
                            continue
                        if n == 1 and stub_bar(eff[ln - 1]):
                            print("     clef stub removed; the repeat sign stays at the start "
                                  "of bar 1")
                        rules["bar_edits"].append(format_bar_edit(sy["id"], "j", n, raw))
                    else:
                        pc = int(w_[1]) if len(w_) > 1 else 50
                        after = n == cur + 1 and float(eff[ln - 1].get("tail") or 0) > 0
                        if not (1 <= n <= cur or after) or not 5 <= pc <= 95:
                            print(f"     {YLW}system {ln} has {cur} bar(s); place 5-95 %{RST}")
                            continue
                        rules["bar_edits"].append(format_bar_edit(sy["id"], "a", n, raw, pc))
                elif op == "r":
                    word_, = arg.split()
                    ln, n = _at(word_, systems)
                    sy = systems[ln - 1]
                    mine = bar_edits_by_system(rules).get(sy["id"], [])
                    hit = next((i for i in range(int(sy.get("bars") or 0) - 1)
                                if barline_now(sy, mine, i) == n - 1), None)
                    text = format_bar_real(sy, hit) if hit is not None else ""
                    if text in rules["bars_real"]:
                        rules["bars_real"].remove(text)
                        print(f"     doubtful again: {ln}:{n}")
                    elif hit is not None and hit in (sy.get("weak") or []) and not unstroked_score(systems):
                        rules["bars_real"].append(text)
                        print(f"     barline confirmed: {ln}:{n}")
                    else:
                        print(f"     {YLW}system {ln} has no doubtful barline after bar {n}{RST}")
                        continue
                elif op == "u":
                    sid = systems[_line(arg, systems) - 1]["id"]
                    mine = [t for t in rules["bar_edits"]
                            if parse_bar_edit(t) and parse_bar_edit(t)["sid"] == sid]
                    if not mine:
                        print(f"     {YLW}no a or d edit on system {arg}{RST}")
                        continue
                    rules["bar_edits"].remove(mine[-1])
                elif op == "b":
                    ln = _line(arg, systems)
                    for t_ in bars_listing(systems[ln - 1], eff[ln - 1], rules, ln):
                        print(f"     {t_}")
                    continue
                elif op == "k":
                    sid = systems[_line(arg, systems) - 1]["id"]
                    hit = [m for m in ms if m["id"] == sid]
                    if not hit:
                        print(f"     {YLW}no difference at system {arg}{RST}")
                        continue
                    rules["bars_ack"].extend(m["key"] for m in hit)
                elif op == "f":
                    ln, _, val = arg.partition("=")
                    sid = systems[_line(ln, systems) - 1]["id"]
                    if val.strip():
                        rules["fix"][sid] = int(val)
                    else:
                        rules["fix"].pop(sid, None)
                else:
                    print(f"     {YLW}unknown: {cmd}   (? = help){RST}")
                    continue
                changed = True
                _ok(cmd)
            except (ValueError, IndexError):
                print(f"     {YLW}not understood: {cmd}   (? = help){RST}")
    except Abort:
        pass
    finally:
        out.close()
    if not changed:
        return 0
    rules["bars_found"] = [t for t in rules.get("bars_found") or [] if t in rules["bar_edits"]]
    for k_ in ("bar_edits", "bars_ack", "bars_found", "bars_real", "incipit", "answered"):
        if not rules.get(k_):
            rules.pop(k_, None)
    data["bar_rules"] = rules
    data["bar_rules_status"] = "confirmed"
    renumber(data)
    mark_pending(data, "bar numbers")
    save_item(item, data)
    annotate_proof(item)                 # proof.pdf shows the saved numbers and letters
    _ok(f"bars:  {bar_summary(data)}")
    return saved(item, a, start)
