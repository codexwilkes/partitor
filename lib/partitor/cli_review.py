# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Nathan Wilkes and partitor contributors
"""The review of one item (show) and its problem list (check)."""
from __future__ import annotations

import argparse
import json
from pathlib import Path

from .checks import problem_count, problem_lines, problems
from .clef import ambitus_report, part_clefs
from .cli_common import _item_or_die, bar_summary
from .helptext import help_entries, help_lines
from .config import PART_LAYOUT_KEY, SKIP_KEY, composer_surname
from .console import BOLD, RST, YLW, _die, _head, _note
from .library import (
    PINS_KEY, build_names, item_file, item_line, item_status, load_item, set_name, set_value,
)


def review_lines(item: Path, data: dict) -> list[str]:
    """The review screen (DESIGN.md §6.2): everything a build will use."""
    lay = data.get("layout") or {}
    skip = set(data.get(SKIP_KEY) or [])
    clefs = part_clefs(data)
    joined = {p for p, c in clefs.items() if "+" in c}
    out = [f"{BOLD}{item_line(item, data)}{RST}",
           f"  status:    {item_status(data)}",
           f"  folder:    {item}",
           f"  proof:     {item_file(item, 'proof.pdf').name}",
           f"  source:    pages {data.get('pages', '') or 'all'} of {data.get('source', '')}",
           f"  title:     {data.get('title', '')}",
           f"  subtitle:  {data.get('subtitle', '')}",
           f"  composer:  {data.get('composer', '')}",
           f"  short:     {data.get('composer_short') or composer_surname(data.get('composer', ''))}"
           f"{'' if data.get('composer_short') else '  (from the composer)'}",
           "  parts:"]
    for i, p in enumerate(data.get("parts") or [], 1):
        tags = (["not extracted"] if p in skip else []) + (["two staves"] if p in joined else [])
        a_ = (data.get("ambitus") or {}).get(p) or {}
        if p not in skip:
            frm = a_.get("from", "auto")
            extra = ""
            if frm in ("auto", "on") and a_.get("range"):
                rp = ambitus_report(data, p)
                lb = "; ".join(rp["low_at"][:2])
                hb = "; ".join(rp["high_at"][:2])
                extra = f" [low {lb or '?'}; high {hb or '?'}]" + (" ?" if rp["doubts"] else "")
            tags.append(f"ambitus {a_.get('range') or 'none'}{extra}"
                        + ("" if frm == "auto" else f" ({'by hand' if frm == 'operator' else frm})"))
        out.append(f"     {i}  {p}  ({clefs.get(p, '?')}){'  — ' + ', '.join(tags) if tags else ''}")
    nums = {nm: n for n, nm in build_names(data)}
    for g, ps in (data.get("groups") or {}).items():
        out.append(f"  group:     {g}: {', '.join(ps)}"
                   + (f"  (no. {nums[str(g)]})" if str(g) in nums else ""))
    if data.get("systems"):
        out.append(f"  bars:      {bar_summary(data)}")
        open_ = [e["id"] for e in data["systems"] if "?" in (e.get("map") or [])]
        if open_:
            out.append(f"  choices:   {len(open_)} open ({', '.join(open_[:6])}"
                       f"{' …' if len(open_) > 6 else ''})")
    # settings by their `set` names; pages always shown (operator request 2026-10-24:
    # "how do I view the pages=auto or pages=5 setting?")
    item_lay = {k: v for k, v in lay.items() if k != PART_LAYOUT_KEY}
    out.append("  settings:  " + "  ".join(
        [f"pages={set_value('pages', item_lay.get('page_count'))}"] +
        [f"{set_name(k)}={v}" for k, v in item_lay.items() if k != "page_count"]) +
        "  (others default; partitor set <id> key=value)")
    for pname, pl in (lay.get(PART_LAYOUT_KEY) or {}).items():
        out.append(f"  {pname}:  " + "  ".join(
            f"pins={pl[k].get('bars')}" if k == PINS_KEY and isinstance(pl[k], dict) else
            f"{set_name(k)}={set_value(set_name(k), v)}" for k, v in pl.items()))
    if data.get("systems"):
        out.append(f"  problems:  {problem_count(problems(data))}  (partitor check {data.get('id')})")
    if data.get("pending"):
        out.append(f"  {YLW}not built: {', '.join(data['pending'])}{RST}")
    b = data.get("built") or {}
    if b.get("parts"):
        out.append(f"  built:     {b.get('date', '')}")
        for r in b["parts"]:
            out.append(f"     {r['part']}: {r['pages']} p  staff {r['staff_mm']:.1f} mm  "
                       f"gap {r['gap']:.1f} sp")
    return out


def cmd_show(a: argparse.Namespace) -> int:
    """show <id>: review before a build."""
    item = _item_or_die(a.id)
    for line in review_lines(item, load_item(item)):
        print(line)
    return 0



def cmd_check(a: argparse.Namespace) -> int:
    """check <id>: the open problems of the item, worst first, each with its place and the
    answers that fix it (DESIGN.md §12.7). --json: the list as JSON."""
    item = _item_or_die(a.id)
    data = load_item(item)
    probs = problems(data)
    if getattr(a, "json", False):
        print(json.dumps(probs, indent=1, ensure_ascii=False))
        return 0
    show_problems(item, data, probs)
    return 0


def problem_report(probs: list[dict]) -> list[str]:
    """problem_report -> the problem list for a terminal, then what to do for each kind in it."""
    out = problem_lines(probs)
    kinds = [k for k in dict.fromkeys(p["kind"] for p in probs) if k in help_entries()]
    if kinds:
        out += ["", "  What to do:"]
        out += [f"  {k}: {help_entries()[k]['steps']['cli']}" for k in kinds]
        out.append("  More about one kind: partitor help KIND")
    return out


def show_problems(item: Path, data: dict | None = None, probs: list[dict] | None = None) -> None:
    """show_problems: `check` and menu key o."""
    data = data if data is not None else load_item(item)
    probs = probs if probs is not None else problems(data)
    _head(f"Problems: {item.name} ({problem_count(probs)})")
    for line in problem_report(probs):
        print(line)


def cmd_help(a: argparse.Namespace) -> int:
    """help [kind]: what a problem of `check` means, why it comes, what to check and what to do
    (DESIGN.md §12.8). Without a kind: every kind with one sentence."""
    key = getattr(a, "kind", None)
    if not key:
        _head("Help: the kinds of problem (partitor help KIND)")
        for k, e in help_entries().items():
            print(f"  {k:<15} {e['see']}")
        return 0
    lines = help_lines(key)
    if not lines:
        _die(f"help: no help for {key!r}", "partitor help (lists the kinds)")
    _head(f"Help: {key}")
    for ln in lines:
        print(f"  {ln}")
    return 0


def problem_note(item: Path) -> None:
    """problem_note: after a build, the count of open problems and the command that lists them."""
    data = load_item(item)
    probs = problems(data)
    _note(f"problems:  {problem_count(probs)}" + (f"  (partitor check {data.get('id')})" if probs else ""))
