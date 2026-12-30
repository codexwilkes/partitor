# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Nathan Wilkes
"""History of the saved choices of an item (DESIGN.md §12.9): each save of score.yaml that
changes a choice of the operator appends one entry to <id>-history.jsonl, with the values before
and after. `partitor history ID` lists them; `--back N` puts the values before entry N back.
Data only, no output; library.save_item writes the entries."""
from __future__ import annotations

import copy
import json
import os
import time
from pathlib import Path

from . import VERSION

HISTORY_FORMAT = 1
# keys that the analysis or the build set, not the operator: not in the history
NOT_CHOICES = frozenset({"id", "slug", "created", "source", "sha256", "dpi", "systems", "built",
                         "pending", "bar_rules_status", "page_header_sp", "join_undo",
                         "format", "written_by", "analysed_by", "ledger"})
MAP_KEY = "map:"                     # map:p3.s2 = the parts of the staves of that system
# the words of `history` for a key (the list never shows a key of score.yaml)
KEY_WORDS = {"title": "title", "subtitle": "subtitle", "composer": "composer",
             "composer_short": "short composer", "parts": "part names", "groups": "groups",
             "skip": "parts not extracted", "ambitus": "ambitus", "bar_rules": "bar numbers",
             "layout": "settings", "cues": "cues", "systems_drop": "systems left out",
             "pages": "pages of the score", "ambitus_ledger_ok": "ambitus"}


def choices(data: dict) -> dict:
    """choices -> {key: value} of the operator's choices in score data: the top-level keys that
    are not NOT_CHOICES, and the map of each system as `map:<id>`."""
    out = {k: v for k, v in data.items() if k not in NOT_CHOICES}
    for e in data.get("systems") or []:
        if e.get("id") and e.get("map") is not None:
            out[MAP_KEY + str(e["id"])] = e["map"]
    return out


def changes(old: dict, new: dict) -> list[dict]:
    """changes -> [{key, before, after}] of the choices that differ (None: the key is not there),
    in the order of the keys of new, then of old."""
    a, b = choices(old), choices(new)
    keys = list(dict.fromkeys([*b, *a]))
    return [{"key": k, "before": copy.deepcopy(a.get(k)), "after": copy.deepcopy(b.get(k))}
            for k in keys if a.get(k) != b.get(k)]


def read_history(path: Path) -> list[dict]:
    """read_history -> the entries of a history file, oldest first; [] without a file. A line of
    another format or that does not parse is left out."""
    try:
        raw = path.read_bytes()
    except OSError:
        return []
    out = []
    for ln in raw.split(b"\n"):               # not splitlines of the text: a title can hold U+2028
        try:
            e = json.loads(ln.decode("utf-8"))
        except ValueError:
            continue
        if isinstance(e, dict) and e.get("format") == HISTORY_FORMAT:
            out.append(e)
    return out


def _cut(path: Path) -> bool:
    """_cut -> the last line of the file has no end (a full disk or a crash cut its write)."""
    try:
        with open(path, "rb") as fh:
            fh.seek(-1, os.SEEK_END)
            return fh.read(1) != b"\n"
    except OSError:                            # no file, or an empty one
        return False


def record(path: Path, old: dict, new: dict, what: str = "", version: str = VERSION) -> int:
    """record -> the number of the entry appended for the changed choices, 0 when none changed."""
    ch = changes(old, new)
    if not ch:
        return 0
    entries = read_history(path)
    n = (entries[-1]["n"] + 1) if entries else 1
    entry = {"format": HISTORY_FORMAT, "n": n, "time": time.strftime("%Y-%m-%d %H:%M:%S"),
             "version": version, "what": what, "changes": ch}
    cut = _cut(path)
    with open(path, "a", encoding="utf-8", newline="\n") as fh:
        fh.write("\n" * cut + json.dumps(entry, ensure_ascii=False, separators=(",", ":")) + "\n")
    return n


def _value(data: dict, key: str):
    if key.startswith(MAP_KEY):
        sid = key[len(MAP_KEY):]
        return next((e.get("map") for e in data.get("systems") or [] if e.get("id") == sid), None)
    return data.get(key)


def take_back(entries: list[dict], n: int, data: dict) -> dict:
    """take_back -> a copy of data with the values before entry n. Raises ValueError when there
    is no entry n, when a key changed again after it (the error names that entry), or when a
    system of the entry is gone (a new analysis)."""
    entry = next((e for e in entries if e["n"] == n), None)
    if entry is None:
        raise ValueError(f"no entry {n}")
    if entry.get("what") == "analysis":
        raise ValueError(f"entry {n} is an analysis: it cannot be taken back")
    for key, undo in (("system_joins", "analyse --unjoin pP:N"), ("system_cuts", "analyse --unsplit pP:N")):
        if any(c["key"] == key for c in entry["changes"]):      # the systems changed with it: not a value to put back
            raise ValueError(f"entry {n} changed the systems of the score: take it back with {undo}")
    out = copy.deepcopy(data)
    for c in entry["changes"]:
        k = c["key"]
        if _value(out, k) != c["after"]:
            later = [e["n"] for e in entries if e["n"] > n and any(x["key"] == k for x in e["changes"])]
            raise ValueError(f"{k} changed again after entry {n}"
                             + (f" (entry {later[-1]}): take that back first" if later else
                                " (by an analysis)"))
        if k.startswith(MAP_KEY):
            sid = k[len(MAP_KEY):]
            e = next((e for e in out.get("systems") or [] if e.get("id") == sid), None)
            if e is None or c["before"] is None:
                raise ValueError(f"system {sid} of entry {n} is not in the score now (a new analysis)")
            e["map"] = copy.deepcopy(c["before"])
        elif c["before"] is None:
            out.pop(k, None)
        else:
            out[k] = copy.deepcopy(c["before"])
    return out


def history_line(e: dict) -> str:
    """history_line -> one line of `history`: number, time, what changed."""
    keys = [c["key"] for c in e["changes"]]
    maps = [k[len(MAP_KEY):] for k in keys if k.startswith(MAP_KEY)]
    plain = [KEY_WORDS.get(k, "other") for k in keys if not k.startswith(MAP_KEY)]
    plain = list(dict.fromkeys(plain))
    words = plain + ([f"parts of {', '.join(maps[:3])}{' …' if len(maps) > 3 else ''}"] if maps else [])
    return f"{e['n']:>4}  {e['time']}  {e.get('what') or 'saved'}: {', '.join(words)}"
