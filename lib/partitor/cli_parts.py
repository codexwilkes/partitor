# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Nathan Wilkes
"""The parts and groups commands, the ambitus menu and the short-name menu."""
from __future__ import annotations

import argparse
import copy
import re
import time
from pathlib import Path

from .checks import side_cands
from .clef import (
    CLEF_NAMES as VALID_CLEFS, ambitus_candidates, ambitus_report, ambitus_shown, check_side,
    enter_range, enter_strike, ledger_unread, part_clefs, side_checked, strike,
)
from .cli_common import _item_or_die, cmd_set, locks_item, note_time, saved
from .config import PART_LAYOUT_KEY, SKIP_KEY
from . import answers
from .console import Abort, DIM, GRN, RST, YLW, _die, _fail, _head, _note, _ok, _reset_counts, _warn, ask, block, yes
from .bars import system_dropped
from .library import (
    build_names, drop_systems, item_file, load_item, mark_pending, merge_item_keys, part_names, save_item,
)
from .cli_joins import JOIN_SAVED, reference_names, set_cut, set_join, system_cut
from .mapping import (clefs_compatible, default_suggestion, open_twice, reference_key, regroup_systems, reopen_systems,
                      split_is_exact)
from .proof import _proof_pages, annotate_proof, proof_from_preview, staff_place, system_view


def reanalyse(item: Path) -> int:
    """reanalyse -> 0 or 1: detect again and put back the operator's names,
    groups, skip list, ambitus, settings and system joins; previous answers
    become the suggestions of systems still uncertain. No question is asked.
    A failure is reported and the proof is drawn for it. score.yaml is written once, with the
    choices in it: a crash, or an analysis that fails, leaves the old file."""
    from .build import run_detect          # lazy: light commands load no image package
    data = load_item(item)
    back = data.get("join_restore")          # a join was taken back: the names from before it
    # a new join, or one taken back: the saved systems as this analysis takes them, so that the
    # names and the maps of the operator still fit (P-697)
    regrouped = regroup_systems(data, data.get("system_joins") or [], (back or {}).get("cut") or "",
                                data.get("system_cuts") or [])
    data = regrouped or data
    twice = open_twice(data)
    new: dict = {}
    rc = run_detect(item, data.get("pages"), data.get("title", ""),
                    data.get("composer", ""), back["names"] if back else reference_names(data), take=new)
    if rc:
        _reset_counts()
        if (item / "preview").is_dir():
            proof_from_preview(item)       # one place to look, also after a failure
        _fail(f"analyse:  {item.name} failed (see above; proof: "
              f"{item_file(item, 'proof.pdf').name})")
        return 1
    keep = {**data}
    if data.get("built"):
        keep["pending"] = list(data.get("pending") or []) + ["analysed again"]
    # the saved names are one for each staff of the reference (reference_names): they fit only
    # that staff count. 0.50.0: the label reference, as detect takes it; a later system with more
    # staves (a choir that starts later) made them "not fit" before
    count = len(back["names"].split(",")) if back else 0
    fits = bool(back) and count in (_reference_staves(new), _most_staves(new))
    if back and back.get("kept") and \
            [(x["id"], x["staves"]) for x in new["systems"]] != [(x["id"], x["staves"]) for x in data["systems"]]:
        _warn("join:  the systems of this analysis are not the ones the saved names were put on; "
              "check them: partitor parts " + str(data.get("id", "")))
    if fits:
        for k in JOIN_SAVED:
            if k in back:
                keep[k] = back[k]
            else:
                keep.pop(k, None)
        _ok("join:  names and settings are kept" if back.get("kept")
            else "join:  names and settings from before the join are back")
        if data.get("parts") != back.get("parts"):
            _note("join:  replaced: " + ", ".join(data.get("parts") or []))
    elif back:
        _warn("join:  the saved names do not fit this analysis; "
              "check them: partitor parts " + str(data.get("id", "")))
    # the old part list fits the new analysis only with the same staves (else it keeps
    # names that no system uses)
    merge_item_keys(item, keep, again=True,
                    old_parts=fits or _most_staves(data) == _most_staves(new), new=dict(new))
    if twice:                                # a part on two staves after a join: asked, not taken
        save_item(item, reopen_systems(load_item(item), twice))
    if data.get("cues"):
        if load_item(item).get("cues"):
            _warn("cues:  kept by bar number; check them against the new analysis: partitor cues " + data["id"])
        else:
            _warn("cues:  dropped, because the part names are not the same any more; they were: "
                  + "; ".join(f"{t}: {len(v)}" for t, v in data["cues"].items()))
    if regrouped:
        now = load_item(item)
        ask_ = [e["id"] for e in now.get("systems") or [] if "?" in (e.get("map") or [])]
        kept = len(set(data.get("parts") or []) & set(now.get("parts") or []))
        _ok(f"join:  names kept: {kept}, asked again: "
            + (f"systems {', '.join(ask_)}" if ask_ else "none"))
    proof_from_preview(item)
    _reset_counts()
    return 0


def _most_staves(data: dict) -> int:
    return max((len(e.get("map") or []) for e in data.get("systems") or []), default=0)


def _reference_staves(data: dict) -> int:
    """_reference_staves -> the staff count of the system that detect takes as the reference
    (mapping.reference_key, as reference_names picks it); 0 without systems."""
    systems = [e for e in data.get("systems") or [] if not system_dropped(e)]
    if not systems:
        return 0
    ref = max(systems, key=lambda e: reference_key(e, systems.index(e)))
    return reference_key(ref, 0)[1]


def set_drop(item: Path, ids: list[str], on: bool = True) -> str:
    """set_drop -> '' or an error: leave systems out (on) or put them back
    (off). A dropped system has '-' for every staff, counts no bars, and
    stays dropped through every analysis (`systems_drop`). Not analysed, not
    built; the proof is drawn again."""
    data = load_item(item)
    have = set(data.get("systems_drop") or [])
    same = [i for i in ids if (i in have) == on and i in {e["id"] for e in data.get("systems") or []}]
    if same:
        return f"{', '.join(same)} {'is dropped already' if on else 'is not dropped'}"
    bad = drop_systems(data, ids, on)
    if bad:
        return f"no such system: {', '.join(bad)} (the ids are on the proof, e.g. p1.s2)"
    mark_pending(data, "systems left out" if on else "systems put back")
    save_item(item, data)
    annotate_proof(item)
    return ""


def _from_notes(data: dict) -> list[str]:
    """_from_notes -> the parts whose ambitus is read from the notes and printed if read right
    (from auto or on, not left out); [] when the piece has ambitus off."""
    if (data.get("layout") or {}).get("ambitus") == "off":
        return []
    skip = set(data.get(SKIP_KEY) or [])
    return [p for p, a_ in (data.get("ambitus") or {}).items()
            if p not in skip and a_.get("from", "auto") in ("auto", "on")]


def ask_unread(item: Path) -> str:
    """The notes on ledger lines are not read in this piece (clef.ledger_health fails): no range
    from the notes is printed. Asks: keep (use the ranges as read: ambitus_ledger_ok), off (no
    ambitus for the piece: set ambitus=off), k (type the ranges now) or Enter (later; the problem
    ambitus.unread stays open). Returns the answer ('' or k: the caller goes on)."""
    data = load_item(item)
    if not (ledger_unread(data) and _from_notes(data)):
        return ""
    _head("Ambitus: the notes on ledger lines are not read")
    print("  The notes on ledger lines are not read in this piece: the lowest and highest notes "
          "may be wrong.\n  No range read from the notes is printed until you type the ranges "
          "or use them as read.")
    form = {"text": "The notes on ledger lines are not read in this piece: the lowest and highest "
                    "notes may be wrong.",
            "parts": [{"name": p, "range": ((data.get("ambitus") or {}).get(p) or {}).get("range") or ""}
                      for p in _from_notes(data)]}
    while True:
        v = ask("Enter = later, keep = use the ranges as read, off = no ambitus for this piece, "
                "k = type the ranges now", "", key="ambitus.unread", item=data.get("id"), data=form)
        f = answers.forms_of("ambitus.unread", v)
        if f is None:
            _warn(f"ambitus:  {v}: keep, off, k or Enter")
            continue
        break
    if f == ["keep"]:
        data["ambitus_ledger_ok"] = True
        save_item(item, data, "ambitus: the ranges as read are used")
        annotate_proof(item)
        _ok("ambitus:  the ranges as read are used")
    elif f == ["off"]:
        try:
            cmd_set(argparse.Namespace(id=data["id"], pairs=["ambitus=off"], build=False))
        except SystemExit:
            pass
    return v.strip().lower()


def _side_lines(data: dict, part: str, side: str, cands: list[dict], why: str) -> list[str]:
    """The candidate list of a doubtful side (AMB-PICK): number, pitch, bar, page, system; the
    doubt on the first that is not struck."""
    first = next((c for c in cands if not c["struck"]), None)
    rings = [str(c["number"]) for c in cands if not c["struck"]]
    head = (f"  {part}: {'lowest' if side == 'low' else 'highest'} note: "
            f"{first['pitch'] if first else 'none'} as read"
            + (f" (green ring{'s' if len(rings) > 1 else ''} {'-'.join([rings[0], rings[-1]][:len(rings)])}"
               " on the proof)" if rings else ""))
    out = [head]
    for c in cands:
        out.append(f"    {c['number']:>2}  {c['pitch']:<4} bar {c['bar'] if c['bar'] is not None else '?':<4} "
                   f"(page {c['page']}, system {c['system']})"
                   + ("   not a note" if c["struck"] else (f"   {why}" if c is first and why else "")))
    return out


def check_ambitus_side(item: Path, part: str, side: str) -> None:
    """One doubtful side of a part (AMB-PICK): its candidates, numbered as the proof rings them.
    xN: not a note; uN: take it back; Enter (or k): the range offered, side checked; a range, auto, off."""
    err = ""
    while True:
        data = load_item(item)
        a_ = (data.get("ambitus") or {}).get(part) or {}
        rng = a_.get("range") or "none"
        rep = ambitus_report(data, part)
        why = next((t.split("): ", 1)[-1] for s_, t in zip(rep["sides"], rep["doubts"]) if s_ == side), "")
        cands = side_cands(data, part, side)
        print()
        for ln in _side_lines(data, part, side, cands, why):
            print(ln)
        en, ern = enter_strike(data, part, side), enter_range(data, part, side)
        form = {"part": part, "side": side, "range": rng, "doubt": why, "cands": cands,
                "place": staff_place(data, part), "enter": {"strike": en, "range": ern}, **({"error": err} if err else {})}
        v = ask(f"Enter = {ern}" + (f" ({en} is not a note)" if en else "") + ", x1 = 1 is not a note, "
                "u1 = take it back, a range (G3-E5), off", "",
                key="ambitus.check", item=data.get("id"), _shown=ern, data=form)
        err = ""
        f = answers.forms_of("ambitus.check", v)
        if f in (["enter"], ["keep"]) or not v:
            if en:
                strike(data, part, side, en)
            check_side(data, part, side)
            save_item(item, data, f"{part}: the {'lowest' if side == 'low' else 'highest'} note checked")
            annotate_proof(item)
            return
        if f in (["strike"], ["unstrike"]):
            n = int(v.strip()[1:].strip())
            c = next((x for x in cands if x["number"] == n), None)
            err = strike(data, part, side, n, on=f == ["strike"])
            if err:
                _warn(f"ambitus:  {err}")
                continue
            c = ambitus_candidates(data, part, side)[n - 1] if c is None else c
            save_item(item, data, f"{part}: {c['pitch']} in bar {c['bar']} is "
                      + ("not a note" if f == ["strike"] else "a note again"))
            annotate_proof(item)
            continue
        try:
            cmd_set(argparse.Namespace(id=data["id"], pairs=[f"{part}:ambitus={v}"], build=False))
        except SystemExit:
            pass
        return


def open_sides(data: dict, part: str) -> list[str]:
    """open_sides -> the doubtful sides of a part that are not checked, while its range is
    printed (ambitus_shown) and read from the notes."""
    a_ = (data.get("ambitus") or {}).get(part) or {}
    if a_.get("from", "auto") not in ("auto", "on") or not ambitus_shown(data, a_):
        return []
    return [s_ for s_ in ambitus_report(data, part)["sides"] if not side_checked(data, part, s_)]


def confirm_ambitus(item: Path) -> None:
    """After an analysis (interactive): the ledger question when the notes on ledger lines are
    not read (ask_unread), then each doubtful side of each part with its candidates
    (check_ambitus_side: numbered rings on the proof). Answers are kept as by hand."""
    if ask_unread(item) == "k":
        ambitus_menu(load_item(item), unread_asked=True)     # the ledger question is answered
        return
    data = load_item(item)
    asks = [(p, s_) for p in (data.get("ambitus") or {}) for s_ in open_sides(data, p)]
    if not asks:
        return
    _head(f"Ambitus: {len(asks)} note(s) to check (numbered green rings on the proof)")
    for part, side in asks:
        check_ambitus_side(item, part, side)


def parts_data(data: dict, err: str = "") -> dict:
    """parts_data -> what a page needs for a form of the part names or the groups (DESIGN.md
    §12.6): each part with its number, name, clef, whether it is extracted and the place of
    its first staff on the proof (staff_place, or None); the groups by part numbers; the error
    of the last answer. 0.49.0: the systems and the staves of each part; 0.50.0: the joins of two
    systems (`unjoin p5:4` takes one back)."""
    clefs, skip, parts = part_clefs(data), set(data.get(SKIP_KEY) or []), data.get("parts") or []
    pages = _proof_pages(data)
    systems, dropped = data.get("systems") or [], set(data.get("systems_drop") or [])
    most = {p: max([(e.get("map") or []).count(p) for e in systems] or [0]) for p in parts}
    return {"parts": [{"number": i, "name": p, "clef": clefs.get(p, "?"), "skip": p in skip,
                       "place": staff_place(data, p, pages), "staves": most[p]}
                      for i, p in enumerate(parts, 1)],
            "groups": {g: [parts.index(x) + 1 for x in ps if x in parts]
                       for g, ps in (data.get("groups") or {}).items()},
            "systems": [{"id": e["id"], "where": system_where(data, e),
                         "staves": int(e.get("staves") or len(e.get("map") or [])),
                         "map": list(e.get("map") or []), "dropped": e["id"] in dropped} for e in systems],
            "joins": [{"cut": c, "where": "page {}, below staff {}".format(*c[1:].split(":"))}
                      for c in data.get("system_joins") or []],
            "cuts": [{"cut": c, "where": "page {}, below staff {}".format(*c[1:].split(":"))}
                     for c in data.get("system_cuts") or []],
            "cut_places": split_places(data),
            "error": err}


def split_places(data: dict) -> list[dict]:
    """split_places -> the places where a system can be cut, for a page's picker: for each
    system of two staves or more, one place below each staff but the last: {cut 'p5:2', system
    id, where}. The form of `system_cuts`."""
    out, seen = [], {}
    for e in data.get("systems") or []:
        m = re.fullmatch(r"p(\d+)\.s\d+", str(e.get("id") or ""))
        if not m:
            continue
        pno, n = int(m.group(1)), int(e.get("staves") or 0)
        start = seen.get(pno, 0)
        seen[pno] = start + n
        out += [{"cut": f"p{pno}:{start + k}", "system": e["id"], "below": k,
                 "where": f"{system_where(data, e)}, below staff {k}"} for k in range(1, n)]
    return out


def ask_system_again(data: dict, word: str) -> str:
    """ask_system_again -> '' or an error (0.49.0): names answer `s SYSTEM` (an id such as p7.s1,
    or the number of the system in the list). The system gets '?' for each staff, and its map
    becomes the suggestion; a system that was left out is put back (drop_systems). After the
    names, choose_maps asks it (cmd_parts)."""
    systems = data.get("systems") or []
    w = word.strip().lower()
    e = next((x for x in systems if x.get("id", "").lower() == w), None)
    if e is None and w.isdigit() and 1 <= int(w) <= len(systems):
        e = systems[int(w) - 1]
    if e is None:
        return f"no system {word.strip()} (p1.s1, or 1-{len(systems)})"
    if e["id"] in (data.get("systems_drop") or []):
        drop_systems(data, [e["id"]], on=False)
        return ""
    old, parts = list(e.get("map") or []), set(data.get("parts") or []) | {"-"}
    e["map"] = ["?"] * int(e.get("staves") or len(old))
    if old and "?" not in old and all(x in parts for x in old):
        e["suggest"] = old
    return ""


def show_parts(data: dict, new: list[str] | None = None) -> None:
    """The part list, numbered; a part made in this question (new) has no clef yet."""
    clefs = part_clefs(data)
    skip = set(data.get(SKIP_KEY) or [])
    for i, p in enumerate(data.get("parts") or [], 1):
        note = f"  {DIM}— not extracted{RST}" if p in skip else ""
        print(f"     {i}  {p}  " + ("(new part)" if p in (new or []) and p not in clefs
                                    else f"({clefs.get(p, '?')} clef)") + note)


def part_name_error(data: dict, name: str, own: str | None = None) -> str:
    """part_name_error -> '' when name is good for a part (a new part, or a rename of the part
    own), else the reason: not empty, not ? or -, not the name of another part or of a group (two
    outputs would have one name; 0.48.0)."""
    name = (name or "").strip()
    if not name:
        return "a part needs a name"
    if name in ("?", "-"):                  # in the maps: not named yet, a staff that is left out
        return f"{name} is not a name"
    parts = data.get("parts") or []
    if name in parts and name != own:
        return f"{name} is a part already (part {parts.index(name) + 1})"
    if name in (data.get("groups") or {}):
        return f"{name} is a group name"
    return ""


def open_systems(data: dict) -> list[dict]:
    """open_systems -> the systems to ask: a staff with '?', or with a name that is not in the
    part list (an older answer, a suggestion taken as it was; the build would drop its music)."""
    parts = set(data.get("parts") or []) | {"-"}
    return [e for e in data.get("systems") or []
            if any(x == "?" or x not in parts for x in e.get("map") or [])]


def system_where(data: dict, e: dict) -> str:
    """'source page 8, system 2 of 3 (proof page 1)' for a system entry."""
    m = re.fullmatch(r"p(\d+)\.s(\d+)", e.get("id", ""))
    if not m:
        return e.get("id", "")
    pno, sno = int(m.group(1)), int(m.group(2))
    n_on = sum(1 for x in data.get("systems") or [] if x.get("id", "").startswith(f"p{pno}."))
    pages = _proof_pages(data)
    pp = f" (proof page {pages.index(pno) + 1})" if pno in pages else ""
    return f"source page {pno}, system {sno} of {n_on} from the top{pp}"


def system_data(data: dict, e: dict, k: int, of: int, back: bool = False,
                new: list[str] | None = None) -> dict:
    """system_data -> what a page needs to ask about the parts of one system with its own form
    (DESIGN.md §12.6): the staves and their clefs, the parts, the suggestion as one part number
    per staff ('' unknown, '0' left out), whether a system below can be joined, and where the
    system stands on the proof (page from 0; top and bottom as fractions of the page height;
    None without positions). 0.48.0: `new`, the parts made in this question (answer n), and for
    each staff `was`, a name of its map or suggestion that is not a part now ('' else)."""
    parts = data.get("parts") or []
    clefs, sug, pclefs = e.get("clefs") or [], e.get("suggest") or [], part_clefs(data)
    n = int(e["staves"])
    nums = [str(parts.index(x) + 1) if x in parts else ("0" if x == "-" else "") for x in sug] \
        if len(sug) == n else [""] * n
    view = system_view(data, e)
    mp = e.get("map") or []
    stale = lambda x: x not in ("?", "-") and x not in parts        # noqa: E731
    was = [next((x for x in (mp[j] if j < len(mp) else "", sug[j] if j < len(sug) else "") if stale(x)), "")
           for j in range(n)]
    return {"system": e["id"], "number": k, "of": of, "where": system_where(data, e),
            "staves": [{"clef": clefs[j] if j < len(clefs) else "?", "suggest": nums[j], "was": was[j]}
                       for j in range(n)],
            "parts": [{"number": str(i), "name": p, "clef": pclefs.get(p, "?")} for i, p in enumerate(parts, 1)],
            "new": [p for p in new or [] if p in parts],
            "join": bool(system_cut(data, e["id"])), "back": back, "view": view}


def systems_above_title(data: dict) -> tuple[str, list[str]]:
    """systems_above_title -> (id of the system with a title, ids of the
    systems above it on its page) or ('', []). The title of a piece that
    begins low on the first page of the score (`title_above` of the
    analysis); what stands above it may be the end of the piece before.
    Nothing when a movement start (`restart`) comes earlier, when the title is
    on another page than the first system, or when the systems above are
    dropped already."""
    systems = data.get("systems") or []
    k = next((i for i, e in enumerate(systems) if e.get("title_above")), None)
    if not k:
        return "", []
    if any(e.get("restart") for e in systems[:k]):
        return "", []
    page = lambda e: (e.get("geom") or {}).get("page")      # noqa: E731
    above = [e["id"] for e in systems[:k] if page(e) == page(systems[k]) and not system_dropped(e)]
    if not above or page(systems[0]) != page(systems[k]):
        return "", []
    return systems[k]["id"], above


def offer_title_drop(item: Path) -> None:
    """After an analysis: when the first page shows a title low on the page
    with systems above it, ask whether those systems are another piece and
    to be dropped (default: no). The operator is told to look at the proof or
    the score first; nothing is dropped without the answer y. Asked once per
    analysis (`title_asked`)."""
    data = load_item(item)
    tid, above = systems_above_title(data)
    if not tid or tid in (data.get("title_asked") or []):
        return
    page = (next(e for e in data["systems"] if e["id"] == tid).get("geom") or {}).get("page", "?")
    _head("Title below the top of the page")
    print(f"     A title stands above {tid}, and {', '.join(above)} lie above it on source page {page}.")
    print("     They may be the end of another piece. Look at proof.pdf (item folder) or at the")
    print("     score before you answer; the proof marks every system with its id.")
    data["title_asked"] = [tid]
    views = [system_view(data, e) for e in data["systems"] if e["id"] in above]
    if yes(f"Drop {', '.join(above)} (no part reads them; undo with --undrop)", False,
           key="parts.drop_above", item=data.get("id"), data={"systems": above, "views": views}):
        drop_systems(data, above)
        _ok(f"drop:  {', '.join(above)} left out")
    save_item(item, data)
    annotate_proof(item)


def title_drop_note(data: dict) -> str:
    """The line for a run without questions (analyse --yes, --all): what the
    operator can drop. '' when there is nothing."""
    tid, above = systems_above_title(data)
    if not tid or tid in (data.get("title_asked") or []):
        return ""
    return (f"a title stands above {tid}; {', '.join(above)} lie above it and may be another "
            f"piece: look at the proof, then partitor analyse {data.get('id', '<id>')} "
            + " ".join(f"--drop {i}" for i in above))


def choose_maps(item: Path) -> bool:
    """Ask for every system marked '?'. For each: where it is (source and
    proof page, red frame on the proof), its clefs and printed labels, and
    the suggestion. Answer: Enter = suggestion, or one part number per
    staff, top staff first ('2 3 4'; 0 leaves a staff out), b: take back
    the answer before and ask that system again, or j: the
    system and the one below it on the page are one system (the analysis
    took them apart; it is run again and the questions start over). True
    when all systems are set. Before the first question: a title low on the
    first page with systems above it (offer_title_drop)."""
    offer_title_drop(item)
    while True:
        again = _choose_maps(item)
        if again is not None:
            return again


def _choose_maps(item: Path) -> bool | None:
    """One round of choose_maps: True when all are set; None when the
    operator joined two systems and the analysis ran again. A staff whose
    map names a part that is not in the part list is asked too (0.48.0).
    Answer n makes a new part (its name is asked); it is saved with the
    answer for the system, in score order, and goes when no staff uses it."""
    data = load_item(item)
    data["parts"] = list(data.get("parts") or [])
    todo = open_systems(data)
    if not todo:
        return True
    _head(f"Choices: {len(todo)} system(s) need their parts")
    print("     proof.pdf (item folder) frames these systems in red and labels")
    print("     every staff with its part. Parts and their clefs:")
    show_parts(data)
    order = [s_["id"] for s_ in todo]
    before: list[dict] = []             # the layout before each answer, for b
    k = 1
    while k <= len(order):
        todo = [next(x for x in data["systems"] if x["id"] == i) for i in order]
        s_ = todo[k - 1]
        n = s_["staves"]
        sug = default_suggestion(s_.get("suggest") or [], s_.get("why") or "")   # joined systems: no guessed repeats
        clefs = s_.get("clefs") or []
        labels = [x for x in (s_.get("labels") or []) if x]
        back = False
        was = copy.deepcopy(data)
        made: list[str] = []                # new parts of this question (n), saved with the answer
        while True:
            parts = data["parts"]
            offer = None                    # the suggestion as numbers, for a page's input field
            print(f"\n  [{k}/{len(todo)}] {s_['id']}: {system_where(data, s_)}")
            print(f"     {n} staves, clefs top to bottom: {' '.join(clefs) or '?'}"
                  + (f"; printed labels: {', '.join(labels)}" if labels else ""))
            for j, x in enumerate(s_.get("map") or []):
                if x not in ("?", "-") and x not in parts:
                    print(f"     staff {j + 1}: {x} is not a part now")
            nums = []
            if len(sug) == n:
                nums = [str(parts.index(x) + 1) if x in parts else ("0" if x == "-" else "?")
                        for x in sug]
                shown = ["(left out)" if x == "-" else x for x in sug]
                print(f"     suggestion: {', '.join(shown)}  (= {' '.join(nums)})")
                offer = " ".join(nums) if "?" not in nums else None
            if n > len(parts) or len(sug) != n or "?" in nums:
                print(f"     {n} staves, {len(parts)} parts: answer n to make a new part "
                      "(for example a choir that starts here).")
            ans = ask(f"part number for each of the {n} staves, top first "
                      "(Enter = suggestion; 0 = leave out; same number twice = "
                      "one part on two staves; j = join with the system below; "
                      "d = leave the whole system out; "
                      + ("b = back to the system before; " if before else "")
                      + "q = stop, continue later with rebuild)", key="parts.staff_numbers",
                      item=data.get("id"), data=system_data(data, s_, k, len(order), bool(before), made),
                      _shown=offer)
            words_ = ans.replace(",", " ").split()
            low = ans.strip().lower()
            form = answers.forms_of("parts.staff_numbers", ans)
            if form is not None and low == "n":
                name = _new_part_name(data, s_)
                if name:
                    parts.append(name)
                    made.append(name)
                    print(f"     {GRN}✔{RST} new part {len(parts)}: {name} (saved with the answer for this system)")
                    show_parts(data, made)
                continue
            if form is not None and low == "b":
                if not before:
                    print(f"     {YLW}no answer before this one{RST}")
                    continue
                back = True
                break
            if form is not None and (low == "d" or (len(words_) == n and set(words_) == {"0"})):
                for x in made:                      # no staff uses them: not saved
                    parts.remove(x)
                made = []
                drop_systems(data, [s_["id"]])      # no part reads it: dropped, kept by every analysis
                _ok(f"drop:  {s_['id']} is left out (undo: partitor analyse <id> --undrop {s_['id']})")
                break
            if form is not None and low == "j":
                cut = system_cut(data, s_["id"])
                if not cut:
                    print(f"     {YLW}no system below {s_['id']} on its page to join{RST}")
                    continue
                err = set_join(item, cut)
                if err:
                    print(f"     {YLW}{err}{RST}")
                    continue
                _ok(f"join:  {s_['id']} and the system below it are one system ({cut}); "
                    "analysing again")
                if reanalyse(item):
                    raise Abort()
                return None
            if form is not None and not ans and len(sug) == n and "?" in sug:
                print(f"     {YLW}no suggestion for every staff: give a number for each of the {n} staves{RST}")
                continue
            if form is not None and not ans and len(sug) == n:
                bad = [x for x in dict.fromkeys(sug) if x not in parts and x not in ("-", "?")]
                if bad:
                    print(f"     the suggestion names parts that are not in the part list: "
                          f"{', '.join(bad)}; give a number for each staff")
                    continue
                s_["map"] = list(sug)
                break
            nums = ans.replace(",", " ").split()
            if form is not None and len(nums) == n and all(x.isdigit() and int(x) <= len(parts) for x in nums):
                s_["map"] = [parts[int(x) - 1] if int(x) else "-" for x in nums]
                break
            sn = [str(parts.index(x) + 1) if x in parts else ("0" if x == "-" else "?")
                  for x in sug] if len(sug) == n else []
            ex = " ".join(sn) if sn and "?" not in sn else " ".join(["1"] * n)
            print(f"     {YLW}need {n} numbers from 0 to {len(parts)}, one per staff, "
                  f"e.g. {ex} (0 = staff left out), or j to join{RST}")
        if back:                            # the layout as it was before that answer
            data = before.pop()
            save_item(item, data)
            k -= 1
            continue
        before.append(was)
        if made:
            _place_new_parts(data, s_.get("map") or [], made)
        # the answer becomes the suggestion for the systems still to come
        # with the same staff count and clefs (operator request 2026-10-24: they kept
        # the wrong suggestion)
        if s_["map"] != sug and not system_dropped(s_):
            for later in todo[k:]:
                if later["staves"] == n and clefs_compatible(later.get("clefs") or [], clefs):
                    later["suggest"] = list(s_["map"])
        save_item(item, data)               # one history entry: the parts and the map together
        k += 1
    annotate_proof(item)
    return True


def _new_part_name(data: dict, e: dict) -> str:
    """The name of a new part (answer n): '' on Enter (cancel). A name that part_name_error
    refuses is asked again with the reason."""
    err = ""
    while True:
        name = ask("name of the new part (Enter = cancel)", "", key="parts.new_name", item=data.get("id"),
                   data={"system": e["id"], "parts": list(data.get("parts") or []), "error": err})
        if answers.forms_of("parts.new_name", name) is None or not name.strip():
            return ""
        err = part_name_error(data, name)
        if not err:
            return name.strip()
        print(f"     {YLW}{err}{RST}")


def _place_new_parts(data: dict, m: list[str], made: list[str]) -> None:
    """The new parts of one answer go into score order (D2 of the 0.48.0 spec): a part that no
    staff of the system uses goes; a used one stands after the part of the nearest staff above
    it (and after the new parts already placed there), else before the part of the nearest
    staff below, else at the end. The parts are built again (pending: part names)."""
    old = [p for p in data["parts"] if p not in made]
    used = sorted((x for x in made if x in m), key=m.index)
    out, placed = list(old), set()
    for x in used:
        j = m.index(x)
        above = next((m[i] for i in range(j - 1, -1, -1) if m[i] in old), None)
        below = next((m[i] for i in range(j + 1, len(m)) if m[i] in old), None)
        if above is not None:
            pos = out.index(above) + 1
            while pos < len(out) and out[pos] in placed:
                pos += 1
        elif below is not None:
            pos = out.index(below)
        else:
            pos = len(out)
        out.insert(pos, x)
        placed.add(x)
    data["parts"] = out
    if not used:
        return
    moved = any(out.index(p) != i for i, p in enumerate(old))
    print(f"     {GRN}✔{RST} parts: " + ", ".join(f"{out.index(x) + 1} {x}" for x in sorted(used, key=out.index))
          + " (new)" + ("; the numbers of the parts after them moved up" if moved else ""))
    mark_pending(data, "part names")


PART_OPS = re.compile(r"^\s*(\d+)\s*(?:(\+)\s*(\d+)|/\s*(\d+|last)|=\s*(.+?))\s*$", re.IGNORECASE)


def _move_cues(data: dict, target: dict[str, str]) -> None:
    """_move_cues: the cues follow a rename or a join (target: old part name -> new), those of the part and
    those that take their voice from it. A cue of a part from itself (after a join) is dropped."""
    moved: dict[str, list] = {}
    for old, mine in data["cues"].items():
        name = target.get(old, old)
        own = {name, *((data.get("groups") or {}).get(name) or [])}
        for c in mine or []:
            if c.get("src"):
                c = {**c, "src": target.get(c["src"], c["src"])}
                if c["src"] in own:
                    _warn(f"cues:  {name}: {c['src']} cannot cue itself; the cue of bars "
                          f"{'-'.join(str(b) for b in c['bars'])} is dropped")
                    continue
            if c not in moved.setdefault(name, []):
                moved[name].append(c)
    data["cues"] = {name: mine for name, mine in moved.items() if mine}
    if not data["cues"]:
        data.pop("cues")


def apply_part_ops(data: dict, line: str) -> str:
    """apply_part_ops -> '' or an error. One line of operations on the
    parts list, separated by ';', all numbered as the list is now:
      N=name   rename part N
      N=-      do not extract part N (no PDF); it stays in the list, so
               its staves can still be identified in choices
      N=+      extract part N again
      N+M      join part N into part M: one part on two staves (piano,
               organ); M keeps its name
      N/k      part N on two staves: keep only its staff k (from the top;
               N/last = the lowest) in every system, the others are left out
               ('-' in the maps), e.g. the continuo line of an organ part
    Every key that holds a part name follows (record.PART_NAME_KEYS); nothing changes when one item is bad."""
    parts = list(data.get("parts") or [])
    ren: dict[int, str] = {}
    drop: set[int] = set()
    undrop: set[int] = set()
    join: dict[int, int] = {}
    only: dict[int, str] = {}
    for op in (x for x in line.split(";") if x.strip()):
        m = PART_OPS.match(op)
        if not m:
            return f"not understood: {op.strip()} (N=name, N=-, N+M, N/k)"
        n = int(m.group(1))
        if not 1 <= n <= len(parts):
            return f"no part {n} (1-{len(parts)})"
        if m.group(2):
            t = int(m.group(3))
            if not 1 <= t <= len(parts) or t == n:
                return f"cannot join {n} into {t}"
            join[n - 1] = t - 1
        elif m.group(4):
            if m.group(4).lower() != "last" and int(m.group(4)) < 1:
                return f"no staff {m.group(4)} of part {n}"
            only[n - 1] = m.group(4).lower()
        elif m.group(5).strip() == "-":
            drop.add(n - 1)
        elif m.group(5).strip() == "+":
            undrop.add(n - 1)
        else:
            ren[n - 1] = m.group(5).strip()
    if set(join) & set(join.values()) or drop & undrop:
        return "a part cannot be joined twice, or left out and extracted at once"
    if set(only) & set(join):
        return "a part joined into another has no staff to choose"
    keep = [k for k in range(len(parts)) if k not in join]
    new_name = {k: ren.get(k, parts[k]) for k in keep}
    for k, name in ren.items():             # one name check for a rename and a new part (0.48.0)
        others = [new_name.get(i, parts[i]) for i in range(len(parts)) if i != k and i not in ren]
        err = part_name_error({**data, "parts": others}, name)
        if err:
            if name in others:              # the number as the list is now
                err = f"{name} is a part already (part {parts.index(name) + 1})" if name in parts else err
            return err
    if len(set(new_name.values())) != len(new_name):
        return "two parts would have the same name"
    skipped = {k for k in keep if parts[k] in set(data.get(SKIP_KEY) or [])}
    skipped = (skipped | drop) - undrop
    if not [k for k in keep if k not in skipped]:
        return "at least one part must be extracted"
    target = {parts[k]: new_name[k] for k in keep}
    for k, t in join.items():
        target[parts[k]] = new_name.get(t, parts[t])
    data["parts"] = [new_name[k] for k in keep]
    data[SKIP_KEY] = [new_name[k] for k in keep if k in skipped]
    if not data[SKIP_KEY]:
        data.pop(SKIP_KEY)
    groups = data.get("groups")
    if groups:                              # a group follows a rename or a join
        moved = {}
        for g, members in groups.items():
            seen: list[str] = []
            for x in members:
                x = target.get(x, x)
                if x not in seen:
                    seen.append(x)
            if seen:
                moved[g] = seen
        if moved:
            data["groups"] = moved
        else:
            data.pop("groups")
    if data.get("cues"):
        _move_cues(data, target)
    amb = data.get("ambitus")
    if amb:                                 # the ambitus (by hand or off) follows a rename;
        gone = {parts[k] for k in join}     # a joined part's entry goes, the target's stays
        data["ambitus"] = {target.get(n, n): v for n, v in amb.items() if n not in gone}
    pick = {new_name[k]: v for k, v in only.items()}
    for s_ in data.get("systems") or []:
        for key in ("map", "suggest"):
            if not s_.get(key):
                continue
            s_[key] = [target.get(x, x) for x in s_[key]]
            for name, which in pick.items():
                at = [i for i, x in enumerate(s_[key]) if x == name]
                if len(at) < 2:
                    continue
                keep_i = at[-1] if which == "last" else at[min(int(which), len(at)) - 1]
                for i in at:
                    if i != keep_i:
                        s_[key][i] = "-"
    pl = (data.get("layout") or {}).get(PART_LAYOUT_KEY)
    if pl:                                  # per-part layout follows a rename; a joined part's entry goes
        gone = {parts[k] for k in join}     # (else a part that gets the name later has it)
        data["layout"][PART_LAYOUT_KEY] = {target.get(n, n): v for n, v in pl.items() if n not in gone}
        if not data["layout"][PART_LAYOUT_KEY]:
            data["layout"].pop(PART_LAYOUT_KEY)
    return ""


DASH_OP = re.compile(r"^\s*(\d+)\s*-\s*(.*?)\s*$")        # '1-Canto', a typo of 1=Canto


def rename_parts(item: Path, again_pages: int = 0) -> list[str] | None:
    """Part names: operations as in apply_part_ops (rename, leave out,
    join two staves into one part), shown again after each line; a comma
    list replaces all names; Enter = done. A comma list with a different
    number of names needs detect again: returns that list then (the
    caller re-runs detect), else None. again_pages: the pages of that new
    detect; when set, it is asked about first (default no). An item that
    reads N-name is refused (the operation is N=name)."""
    data = load_item(item)
    err = ""
    while True:
        with block() as screen:
            _head("Parts (names come from the printed labels)")
            show_parts(data)
            print("     N=name rename   N=- do not extract   N=+ extract again   "
                  "N+M join N into M (two staves, e.g. piano)   "
                  "N/k keep only staff k of a two-staff part (N/last)   ; between several")
            if err:                     # after the list: a page shows the lines next to the question
                print(f"     {YLW}{err}{RST}")
        form, err = parts_data(data, err), ""
        ans = ask("change (Enter = done)", "", key="parts.names", item=data.get("id"),
                  context=screen.getvalue().strip("\n"), data=form)
        if not ans:
            break
        form_ = answers.forms_of("parts.names", ans)
        if form_ is None:                   # no form of the answer list: refused as before
            err = apply_part_ops(copy.deepcopy(data), ans) or f"not understood: {ans} (N=name, N=-, N+M, N/k)"
            continue
        if "unjoin" in form_:               # unjoin p5:4: take back a join, then analyse again (0.50.0)
            err = "give unjoin p5:4 alone" if len(form_) > 1 else unjoin_systems(item, data, ans.split(None, 1)[1])
            if err:
                continue
            data = load_item(item)
            continue
        if "split" in form_ or "unsplit" in form_:     # split p5:4 / unsplit p5:4: cut a system, or take the cut back
            err = "give split p5:4 alone" if len(form_) > 1 else split_systems(
                item, data, ans.split(None, 1)[1], on="unsplit" not in form_)
            if err:
                continue
            data = load_item(item)
            continue
        if "ask-system" in form_:           # s SYSTEM: ask that system again after the names (0.49.0)
            err = "give s SYSTEM alone" if len(form_) > 1 else ask_system_again(data, ans.strip()[1:])
            if err:
                data = load_item(item)
                continue
            save_item(item, data)
            err = f"{ans.strip()[1:].strip()}: asked again after the names (Enter)"
            continue
        if any(c in ans for c in "=+/"):
            err = apply_part_ops(data, ans)
            if err:
                data = load_item(item)
                continue
        else:
            parts = list(data.get("parts") or [])
            new = [x.strip() for x in ans.split(",") if x.strip()]
            typo = next((m for m in map(DASH_OP.match, new) if m), None)
            if typo:
                err = f"not understood: {typo.group(0).strip()} (did you mean {typo[1]}={typo[2] or '-'} ?)"
                continue
            if len(new) != len(parts):
                if again_pages:
                    note_time(item, data)
                if not again_pages or yes(
                        f"{len(new)} name{'s' * (len(new) != 1)} for {len(parts)} parts: analyse "
                        f"{again_pages} page{'s' * (again_pages != 1)} again?", False,
                        key="parts.redetect", item=data.get("id")):
                    return new
                continue
            err = apply_part_ops(data, ";".join(f"{k}={v}" for k, v in
                                                enumerate(new, 1)))
            if err:
                data = load_item(item)
                continue
        save_item(item, data)
    annotate_proof(item)
    return None


def unjoin_systems(item: Path, data: dict, cut: str) -> str:
    """unjoin_systems -> '' or an error: take back a join of two systems from the names question
    (`unjoin p5:4`, as analyse --unjoin): the time of an analysis, the yes/no `analyse.again`,
    then set_join(off) and the analysis. A no keeps the join (0.50.0)."""
    cut = cut.strip()
    if cut not in (data.get("system_joins") or []):
        return f"{cut} is not joined" + (f" (joins: {', '.join(data['system_joins'])})"
                                         if data.get("system_joins") else "")
    note_time(item, data)
    if not yes("Analyse again? Names, groups and settings are kept; choices and "
               "bar corrections are asked again", False, key="analyse.again", item=data.get("id")):
        return f"{cut}: still joined"
    err = set_join(item, cut, False)
    if err:
        return err
    _ok(f"join:  {cut} taken back; analysing again")
    if reanalyse(item):
        raise Abort()
    return ""


def split_systems(item: Path, data: dict, cut: str, on: bool = True) -> str:
    """split_systems -> '' or an error: cut a system in two from the names question (`split p5:4`,
    as analyse --split) or take the cut back (`unsplit p5:4`, as analyse --unsplit): the time of
    an analysis, the yes/no `analyse.again`, then set_cut and the analysis. A no changes nothing."""
    cut = cut.strip()
    cuts = data.get("system_cuts") or []
    if not on and cut not in cuts:
        return f"{cut} is not split" + (f" (splits: {', '.join(cuts)})" if cuts else "")
    note_time(item, data)
    if not yes("Analyse again? Names, groups and settings are kept; choices and "
               "bar corrections are asked again", False, key="analyse.again", item=data.get("id")):
        return f"{cut}: not changed"
    err = set_cut(item, cut, on)
    if err:
        return err
    _ok(f"split:  {cut} {'cut' if on else 'taken back'}; analysing again")
    if reanalyse(item):
        raise Abort()
    return ""


@locks_item
def cmd_parts(a: argparse.Namespace) -> int:
    """parts <id>: rename parts one at a time; saved, not built."""
    start = time.monotonic()
    item = _item_or_die(a.id)
    before = load_item(item)

    def pend() -> bool:
        """What changed since `before` is marked as not built, also after q: each answer is saved."""
        data = load_item(item)
        named = data.get("parts") != before.get("parts") or data.get(SKIP_KEY) != before.get(SKIP_KEY)
        maps = [[e.get("map") for e in d.get("systems") or []] for d in (before, data)]
        if named or maps[0] != maps[1]:
            mark_pending(data, "part names" if named else "parts")
            save_item(item, data)
        return named or maps[0] != maps[1]
    try:
        new = rename_parts(item)
    except Abort:
        pend()
        return 0
    if new:
        _die(f"{len(new)} names for {len(before.get('parts') or [])} parts",
             "Rename with number=name; a different number of parts needs "
             "partitor rebuild after detect (new item).")
    data = load_item(item)
    if data.get("parts") != before.get("parts") or data.get(SKIP_KEY) != before.get(SKIP_KEY):
        _ok(f"parts:  {', '.join(data['parts'])}")
    if open_systems(data):                  # then the systems that need their parts (0.48.0)
        try:
            choose_maps(item)
        except Abort:
            pass
    return saved(item, a, start) if pend() else 0


def apply_group_op(data: dict, line: str) -> str:
    """apply_group_op -> '' or an error. 'Name=4,5,6' sets group Name to
    parts 4, 5, 6 (numbers of the parts list; score order is kept);
    'Name=' deletes it."""
    name, eq, nums = line.partition("=")
    name = name.strip()
    if not eq or not name:
        return "use Name=4,5,6 (or Name= to delete)"
    parts = data.get("parts") or []
    groups = dict(data.get("groups") or {})
    if not nums.strip():
        if name not in groups:
            return f"no group {name}"
        groups.pop(name)
    else:
        try:
            ks = sorted({int(x) for x in nums.replace(" ", ",").split(",") if x.strip()})
        except ValueError:
            return "part numbers, e.g. 4,5,6"
        if not ks or not all(1 <= k <= len(parts) for k in ks):
            return f"part numbers from 1 to {len(parts)}"
        if name in parts:
            return f"{name} is already a part name"
        groups[name] = [parts[k - 1] for k in ks]
    data["groups"] = groups
    if not groups:
        data.pop("groups")
    return ""


@locks_item
def cmd_groups(a: argparse.Namespace) -> int:
    """groups <id>: group scores (DESIGN.md §4.3 item 11): a group prints
    the staves of its parts together, joined by a bracket (for example the
    trombones without voices and organ). Saved, not built."""
    start = time.monotonic()
    item = _item_or_die(a.id)
    data = load_item(item)
    before = dict(data.get("groups") or {})
    err = ""
    try:
        while True:
            _head(f"Groups: {data.get('id')}")
            show_parts(data)
            for gname, ps in (data.get("groups") or {}).items():
                print(f"     group {gname}: {', '.join(ps)}")
            print("     Name=4,5,6 set a group   Name= delete   Enter = done")
            ans = ask("change", "", key="groups.change", item=data.get("id"), data=parts_data(data, err))
            if not ans:
                break
            if answers.forms_of("groups.change", ans) is None:   # refused as before
                err = apply_group_op(copy.deepcopy(data), ans) or "use Name=4,5,6 (or Name= to delete)"
            else:
                err = apply_group_op(data, ans)
            if err:
                print(f"     {YLW}{err}{RST}")
    except Abort:
        return 0
    if (data.get("groups") or {}) == before:
        return 0
    mark_pending(data, "groups")
    save_item(item, data)
    _ok(f"groups:  {', '.join(data.get('groups') or {}) or '(none)'}")
    return saved(item, a, start)


def ask_part(data: dict) -> str | None:
    """ask_part -> one part or group by number or name, None for all (Enter).
    The numbers are those of the part files (build_names), as for `rebuild`: a part
    that is not extracted keeps its number and is not in the list."""
    names = part_names(data)
    by_num = {n: nm for n, nm in build_names(data) if nm in names}
    print("  " + "  ".join(f"{n} {nm}" for n, nm in by_num.items()))
    while True:
        v = ask("part (Enter = all parts)", "", key="part.pick", kind="part", item=data.get("id"),
                choices=[(str(n), nm) for n, nm in by_num.items()])
        if not v:
            return None
        if v.isdigit() and int(v) in by_num:
            return by_num[int(v)]
        if v in names:
            return v
        _warn(f"part:  no part {v}")


CLEF_OK = re.compile(r"^clef\s+(\S+)$", re.I)          # 'clef G2': the clef read is right (clef.odd)


def accept_clef(data: dict, part: str, clef_: str) -> bool:
    """accept_clef -> True when clef_ is now accepted for part, False when it was and is no
    longer (the answer again takes it back). Stored as ambitus[part].clefs_ok: problems
    gives no clef.odd for that part and clef. The parts do not change: nothing to build."""
    a_ = (data.setdefault("ambitus", {})).setdefault(part, {})
    ok = list(a_.get("clefs_ok") or [])
    on = clef_ not in ok
    ok = ok + [clef_] if on else [c for c in ok if c != clef_]
    if ok:
        a_["clefs_ok"] = ok
    else:
        a_.pop("clefs_ok", None)
    return on


def ambitus_menu(data: dict, unread_asked: bool = False) -> None:
    """Menu key k: each part's ambitus, numbered; pick one and give
    LOW-HIGH (C4-F5, F#3-Bb4; # sharp, b flat), auto (read from the notes), off or on (a continuo
    part), or clef G2 (the clef read for that part is right: the problem 'another clef than the
    usual clef' goes; the same answer takes it back). Saved, not built; the proof is redrawn.
    The ledger question (ask_unread) comes first, unless the caller has just asked it
    (unread_asked: confirm_ambitus, answer k)."""
    amb = data.get("ambitus") or {}
    names = [p for p in data.get("parts") or [] if p in amb]
    if not names:
        _warn("ambitus:  none yet (analyse again with partitor 0.3.0-dev.15 or later)")
        return
    if ledger_unread(data) and _from_notes(data) and not unread_asked:   # AMB-PICK: the ledger question first
        ask_unread(_item_or_die(data["id"]))
        data = load_item(_item_or_die(data["id"]))
        amb = data.get("ambitus") or {}
    for i, p_ in enumerate(names, 1):
        a_ = amb[p_]
        frm = a_.get("from", "auto")
        rp = ambitus_report(data, p_) if frm in ("auto", "on") else {"low": [], "high": [],
                                                                     "doubts": [], "low_at": []}
        bars = (f"  low {'; '.join(rp.get('low_at', [])[:2]) or '?'}; high "
                f"{'; '.join(rp.get('high_at', [])[:2]) or '?'}") if rp.get("low_at") else ""
        print(f"  {i}  {p_}: {a_.get('range') or 'none'}{bars}"
              + ("" if frm == "auto" else f"  ({'by hand' if frm == 'operator' else frm})")
              + ("" if ambitus_shown(data, a_) or frm == "off" else
                 "  (not printed: the piece has ambitus=off; on prints it)"))
        for d_ in rp["doubts"]:
            print(f"       {YLW}? {d_}{RST}")
        if rp.get("suggest"):
            print(f"       suggested: {rp['suggest']}  ({rp['why']})")
    err = ""                                # set refused the last range: the form says why (P-590)
    while True:
        form = []
        for i, p_ in enumerate(names, 1):
            a_ = amb.get(p_) or {}
            rp = ambitus_report(data, p_) if a_.get("from", "auto") in ("auto", "on") else {}
            form.append({"number": i, "name": p_, "range": a_.get("range") or "",
                         "from": a_.get("from", "auto"), "doubts": rp.get("doubts") or [],
                         "suggest": rp.get("suggest") or "", "place": staff_place(data, p_)})
        v = ask("part (Enter = done)", "", key="ambitus.part", kind="part", item=data.get("id"),
                choices=[(str(i), p_) for i, p_ in enumerate(names, 1)],
                data={"parts": form, **({"error": err} if err else {})})
        err = ""
        if not v:
            return
        part = names[int(v) - 1] if v.isdigit() and 1 <= int(v) <= len(names) else (
            v if v in names else None)
        if part is None:
            _warn(f"ambitus:  no part {v}")
            continue
        sides = open_sides(data, part)
        val = ask(f"{part}: LOW-HIGH (e.g. C4-F5, F#3-Bb4), auto, off, on, or clef G2 (the clef "
                  "is right) (Enter = " + ("look at the notes in doubt" if sides else "no change") + ")",
                  "", key="ambitus.value", item=data.get("id"))
        if not val:
            for side in sides:                  # AMB-PICK: the candidates of each doubtful side
                check_ambitus_side(_item_or_die(data["id"]), part, side)
            if sides:
                data = load_item(_item_or_die(data["id"]))
                amb = data.get("ambitus") or {}
            continue
        m_ = CLEF_OK.match(val.strip()) if answers.forms_of("ambitus.value", val) is not None else None
        if m_:                              # (an answer of no form: the setting below refuses it)
            c_ = m_.group(1).upper()
            if c_ not in VALID_CLEFS:
                _warn(f"ambitus:  no clef {c_} (G1, G2, G8, C1-C5, F3-F5)")
                continue
            item_ = _item_or_die(data["id"])
            data = load_item(item_)
            on = accept_clef(data, part, c_)
            save_item(item_, data, f"{part}: clef {c_} " + ("is right" if on else "checked again"))
            _ok(f"clef:  {c_} for {part} " + ("is right: no problem for it" if on else
                                              "is checked again"))
            amb = data.get("ambitus") or {}
            continue
        refused: list[str] = []
        cmd_set(argparse.Namespace(id=data["id"], pairs=[f"{part}:ambitus={val}"], build=False, refused=refused))
        err = refused[0] if refused else ""
        data = load_item(_item_or_die(data["id"]))
        amb = data.get("ambitus") or {}


def short_menu(data: dict) -> None:
    """Menu key h: the short form of each group staff label, numbered (the
    custom form, else the rule's); pick one and give the new text, or auto
    for the rule. Saved, not built (`set ID "Part:short=..."`)."""
    from .lines import short_name          # here: lines needs numpy and cv2, light commands do not
    members = []
    for g_ in (data.get("groups") or {}).values():
        members += [p_ for p_ in g_ if p_ not in members]
    names = members or [p_ for p_ in data.get("parts") or [] if p_ != "-"]
    if not names:
        _warn("short:  no parts")
        return

    def show(d: dict) -> None:
        own = {n_: (v_ or {}).get("short") for n_, v_ in
               ((d.get("layout") or {}).get(PART_LAYOUT_KEY) or {}).items()}
        for i, p_ in enumerate(names, 1):
            cur = own.get(p_)
            print(f"  {i}  {p_}: {short_name(p_, cur)}" + ("  (by hand)" if cur else "  (rule)"))
    show(data)
    while True:
        own = {n_: (v_ or {}).get("short") for n_, v_ in
               ((data.get("layout") or {}).get(PART_LAYOUT_KEY) or {}).items()}
        form = [{"number": i, "name": p_, "short": short_name(p_, own.get(p_)), "own": bool(own.get(p_))}
                for i, p_ in enumerate(names, 1)]             # the page's form (0.50.0)
        v = ask("part (Enter = done)", "", key="short.part", kind="part", item=data.get("id"),
                choices=[(str(i), p_) for i, p_ in enumerate(names, 1)], data={"parts": form})
        if not v:
            return
        part = names[int(v) - 1] if v.isdigit() and 1 <= int(v) <= len(names) else (
            v if v in names else None)
        if part is None:
            _warn(f"short:  no part {v}")
            continue
        val = ask(f"{part}: short form (auto = the rule; Enter = no change)", "", key="short.value",
                  item=data.get("id"))
        if not val:
            continue
        cmd_set(argparse.Namespace(id=data["id"], pairs=[f"{part}:short={val}"], build=False))
        data = load_item(_item_or_die(data["id"]))
        show(data)
