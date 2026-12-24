# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Nathan Wilkes
"""Shared CLI helpers and the set command."""
from __future__ import annotations

import argparse
import functools
import os
import time
from pathlib import Path

import yaml

from . import hooks, libsettings, record
from .config import LAYOUT_DEFAULTS, PART_LAYOUT_KEY
from .console import _die, _error, _head, _note, _ok, _summary, _warn
from .library import (
    PART_SET_KEYS, SET_KEYS, SET_RANGES, ItemBusy, apply_set, find_item, folder_name, item_id, item_lock,
    item_status, library_root, load_item, mark_pending, record_notice, save_item, step_size,
)
from .proof import annotate_proof


def bar_summary(data: dict) -> str:
    """'system starts 0, 7, 14 …; letters A (p8.s2)' for the CLI."""
    sy = data.get("systems") or []
    starts = ", ".join(str(e.get("bar")) for e in sy[:8]) + (" …" if len(sy) > 8 else "")
    lets = [f"{m[1]} ({e['id']})" for e in sy for m in (e.get("marks") or [])]
    return f"system starts {starts}" + (f"; letters {', '.join(lets)}" if lets else "")


def saved(item: Path, a: argparse.Namespace, start: float) -> int:
    """After an edit: the change is saved, not built (operator request 2026-10-24:
    make all edits, review, then build). --build builds at once."""
    data = load_item(item)
    if getattr(a, "build", False):
        if item_status(data) == "needs choices":
            _warn(f"map:  systems need choices first: partitor rebuild {data['id']}")
        else:
            from .build import _rebuild_report
            _rebuild_report(item, data.get("built"))
        return _summary(start)
    _note(f"saved, not built ({item_status(data)}). Review: partitor show {data['id']}"
          f"   Build: partitor rebuild {data['id']} (menu r)")
    return _summary(start)


# ── Library commands ────────────────────────────────────────────────────────
def _lib_or_die() -> tuple[Path, Path]:
    root = library_root()
    lib = root / "library"
    if not root.is_dir():                         # a NAS that is off, a wrong path: not a set-up problem
        _die(f"library folder not found: {root}",
             "Check that the folder or the NAS is connected, wait a minute, run partitor again. "
             "See docs/STORAGE-SMB.md.")
    if not os.access(root, os.R_OK | os.X_OK):    # exists, but this user may not enter it (0.10.2)
        _die(f"library folder not readable: {root}",
             "Your user needs read access to it: check the folder mode and group (docs/INSTALL.md), "
             "log in again after a change of group, run partitor again.")
    if not (root / "inbox").is_dir() or not lib.is_dir():
        _die(f"library folder not set up: {root} needs inbox/ and library/",
             hooks.setup_hint())
    return root, lib


def _item_or_die(ref: str) -> Path:
    _, lib = _lib_or_die()
    try:
        item = find_item(lib, ref)
    except ValueError as e:
        _die(str(e))
    record_warning(item)
    return item


def record_warning(item: Path, data: dict | None = None) -> None:
    """record_warning: one warning per command when a newer partitor saved the item (0.38.0;
    library.record_notice). The CLI, the web app and the run log show the same line."""
    try:
        note = record_notice(item, data)
    except (OSError, ValueError, yaml.YAMLError):
        return                       # no score.yaml or one that does not parse: the command says so
    if note and record.first_time(item_id(item), "newer"):
        _warn(note, help="record.newer")


def menu_notes(item: Path, data: dict) -> list[dict]:
    """menu_notes -> item.menu data `notes` (0.54.0, G18 of docs/CLI-WEB-PARITY.md): what the CLI
    prints before the item menu, for the page. {kind: "warning", text, help} when a newer partitor
    saved the item (record_warning), {kind: "note", text} when a new analysis finds more
    (record.analyse_note). The CLI prints each once per command; the data has them at each menu."""
    out = []
    try:
        newer = record_notice(item, data)
    except (OSError, ValueError, yaml.YAMLError):
        newer = ""
    if newer:
        out.append({"kind": "warning", "text": newer, "help": "record.newer"})
    if an_ := record.analyse_note(data):
        out.append({"kind": "note", "text": an_})
    return out


def locks_item(fn):
    """locks_item: the command holds the lock of its item (`a.id`) while it runs (0.8.38), so a
    second command on the same item stops at once, before it reads or writes anything (a `set`
    during a rebuild was saved, then shown as built). No id (`analyse --all`), or `key=value` in its place (`set`, a library default): no lock here."""
    @functools.wraps(fn)
    def run(a: argparse.Namespace) -> int:
        ref = getattr(a, "id", None)
        if not ref or "=" in ref:                  # `set key=value`: a library default, no piece
            return fn(a)
        item = _item_or_die(ref)
        try:
            with item_lock(item):
                return fn(a)
        except ItemBusy as e:
            _die(f"item {e} is in use: another partitor command is working on it",
                 "Wait until it ends, then run this command again")
            raise AssertionError from e
    return run


ACCEPTS = {"pages": "1-99 | auto", "gapsp": "1-40 (sp) | source", "ocrlangs": "eng,deu,lat,ita,fra | default",
           "breaks": "per part: 45,60 | +45 | -45 | none"}   # parsers of SET_KEYS in words


def settings_lines(data: dict) -> list[str]:
    """settings_lines -> the layout keys of an item as text lines (0.8.46): every key `set` takes
    (SET_KEYS, by the name `set` uses) with its value, its default and what it accepts (`*`: set
    for the item), then the keys set for single parts."""
    lay = {k: v for k, v in (data.get("layout") or {}).items() if k != PART_LAYOUT_KEY}
    keys = [(name, lk, how) for name, (lk, how) in SET_KEYS.items() if lk is not None]
    w = max(len(n) for n, _, _ in keys)

    def show(v) -> str:
        return "-" if v is None else str(v)
    out = [f"  {'key':<{w}}  {'value':<10} {'default':<10} accepts"]
    for name, lk, how in keys:
        d = LAYOUT_DEFAULTS.get(lk)
        acc = " | ".join(how) if isinstance(how, tuple) else \
            (f"{SET_RANGES[name][0]:g}-{SET_RANGES[name][1]:g}" if name in SET_RANGES else "number") \
            if how is float else ACCEPTS.get(how, str(how))
        out.append(f"{'*' if lk in lay else ' '} {name:<{w}}  {show(lay.get(lk, d)):<10} {show(d):<10} {acc}")
    back = {lk: name for name, lk, _ in keys}
    for part, own in sorted(((data.get("layout") or {}).get(PART_LAYOUT_KEY) or {}).items()):
        pairs = [f"{back.get(k, k)}={v}" for k, v in (own or {}).items() if k in LAYOUT_DEFAULTS]
        if pairs:
            out.append(f"  {part}: {', '.join(pairs)}")
    return out


def settings_data(data: dict) -> dict:
    """settings_data -> item.set data (0.49.0, DESIGN.md §12.6): each key of settings_lines with
    its value, its default, its kind (choice, number, text), its choices or range, whether a
    single part takes it (PART_SET_KEYS) and what it accepts as text; the parts with the keys
    set for them. A page sends the changed pairs as `set` reads them."""
    lay = {k: v for k, v in (data.get("layout") or {}).items() if k != PART_LAYOUT_KEY}
    own = (data.get("layout") or {}).get(PART_LAYOUT_KEY) or {}
    keys, back = [], {}
    for name, (lk, how) in SET_KEYS.items():
        if lk is None:
            continue
        back[lk] = name
        d = LAYOUT_DEFAULTS.get(lk)
        kind = "choice" if isinstance(how, tuple) else "number" if how is float else \
            "langs" if how == "ocrlangs" else "text"
        lo, hi = SET_RANGES.get(name, (None, None))
        if kind == "langs":                    # the value in force: the piece's, else the library's, else English
            d = ",".join(libsettings.load_settings(library_root()).get(lk) or ["eng"])
        keys.append({"key": name, "value": lay.get(lk, d), "default": d, "kind": kind,
                     "choices": list(libsettings.OCR_LANGS) if kind == "langs" else
                     list(how) if kind == "choice" else [], "min": lo, "max": hi,
                     "part": name in PART_SET_KEYS, "set": lk in lay,
                     "text": " | ".join(how) if kind == "choice" else
                     (f"{lo:g}-{hi:g}" if lo is not None else "number") if kind == "number" else
                     ACCEPTS.get(how, str(how))})
    parts = [{"name": p, "values": {back.get(k, k): v for k, v in (own.get(p) or {}).items() if k in back}}
             for p in data.get("parts") or []]
    parts += [{"name": g, "values": {back.get(k, k): v for k, v in (own.get(g) or {}).items() if k in back}}
              for g in data.get("groups") or {}]
    return {"keys": keys, "parts": parts}


@locks_item
def cmd_set(a: argparse.Namespace) -> int:
    """cmd_set -> `set ID key=value ...` changes one piece; `set key=value ...` (no piece id: the
    first word has `=`) changes a default of the whole library; `set` alone lists those."""
    if a.id is None or "=" in a.id:
        a.pairs = ([a.id] if a.id else []) + list(a.pairs)
        a.id = None
        return _set_library(a)
    return _set_item(a)


def _set_library(a: argparse.Namespace) -> int:
    """_set_library -> the library defaults (libsettings): list them, or change them and say what
    the piece does with the change."""
    root, _ = _lib_or_die()
    if not a.pairs:
        _head("Library settings")
        for line in libsettings.lines(root):
            print(line)
        _note("change: partitor set key=value (a piece with a value of its own keeps it); "
              "`key=default` takes the key out; one piece: partitor set ID key=value")
        return 0
    try:
        changes = libsettings.apply(root, a.pairs)
    except ValueError as e:
        refused = getattr(a, "refused", None)
        if refused is None:
            _die(f"set: {e}")
        _error(f"set: {e}")
        refused.append(f"set: {e}")
        return 1
    for c in changes:
        _ok(f"set:  library {c}")
    if any(c.startswith("page_header_sp:") for c in changes):
        _note("set:  a piece with no page_header_sp of its own takes it at its next analysis (analyse ID)")
    if any(c.startswith("ocr_languages:") for c in changes):
        _note("set:  a piece with no ocr_languages of its own reads its text in these languages and analyses its "
              "pages again at its next build (partitor set ID shows the pages first)")
    return 0


def _set_item(a: argparse.Namespace) -> int:
    start = time.monotonic()
    item = _item_or_die(a.id)
    data = load_item(item)
    if not a.pairs:                            # no pairs: list the keys (0.8.46)
        _head(f"Settings: {item.name}")
        for line in settings_lines(data):
            print(line)
        _note('change: partitor set ID key=value, or "Part:key=value" for one part; '
              "also title=, subtitle=, composer=. The meaning of each key: the comment block "
              "in score.yaml, or DESIGN.md §3")
        return 0
    try:
        changes = apply_set(data, a.pairs)
    except ValueError as e:
        refused = getattr(a, "refused", None)
        if refused is None:
            _die(f"set: {e}")
        _error(f"set: {e}")                    # a form of the item menu asks again with it (P-590)
        refused.append(f"set: {e}")
        return 1
    mark_pending(data, *(c.split(": ")[0] for c in changes))
    if any(c.startswith(("page_header_sp:", "ocr_languages:")) for c in changes):
        todo = analysis_estimate(item, data)[0]      # before the save: what the next build does
        if todo:
            _note(f"set:  {todo} page{'s' * (todo != 1)} will be analysed again at the next build")
    save_item(item, data)
    for c in changes:
        _ok(f"set:  {c}")
    if any(":ambitus:" in c for c in changes):
        annotate_proof(item)                   # the proof lists and rings the ambitus
    if folder_name(item, data) != item.name and any(
            c.startswith(("title:", "composer:")) for c in changes):
        _note(f"folder name follows with: partitor rename {data.get('id', item_id(item))}")
    return saved(item, a, start)


def _cmd_step(a: argparse.Namespace, bigger: bool) -> int:
    start = time.monotonic()
    item = _item_or_die(a.id)
    data = load_item(item)
    try:
        pairs, why = step_size(data, bigger, getattr(a, "part", None))
        changes = apply_set(data, pairs)
    except ValueError as e:
        _die(f"{'expand' if bigger else 'contract'}: {e}")
    if data.get("pending"):
        _warn("expand/contract:  sizes are from the last build; other changes are not built yet")
    mark_pending(data, *(c.split(": ")[0] for c in changes))
    save_item(item, data)
    _ok(f"{'expand' if bigger else 'contract'}:  {why} ({'; '.join(changes)})")
    return saved(item, a, start)


def analysis_estimate(item: Path, data: dict) -> tuple[int, int, "float | None"]:
    """analysis_estimate -> (pages to analyse, pages of the item, seconds a page on this computer
    or None): the pages whose saved analysis (stage cache) does not fit, as detect and build
    look it up. A cache that is off counts every page."""
    import re
    from . import config, stagecache
    from .analysis import parse_joins
    m = re.fullmatch(r"\s*(\d+)\s*-\s*(\d+)\s*", str(data.get("pages") or ""))
    pages = list(range(int(m.group(1)) - 1, int(m.group(2)))) if m else []
    if not pages or not data.get("sha256"):
        return 0, 0, None
    cache = stagecache.open_cache(item, data["sha256"], int(data.get("dpi") or 400))
    if cache is None:
        return len(pages), len(pages), None
    old, old_ocr = config.TUNE["page_header_sp"], config.TUNE["ocr_languages"]
    own = (data.get("layout") or {}).get("page_header_sp")                  # as detect and build key it
    config.TUNE["page_header_sp"] = float(data.get("page_header_sp", old) if own is None else own)
    try:
        libsettings.ocr_setup((data.get("layout") or {}).get("ocr_languages"), library_root(), warn=False)
        have = cache.present(pages, 0, parse_joins(data.get("system_joins"), data.get("system_cuts")))
    finally:
        config.TUNE["page_header_sp"], config.TUNE["ocr_languages"] = old, old_ocr
    return len(pages) - have, len(pages), stagecache.page_seconds(cache.folder)


def time_text(todo: int, total: int, secs: "float | None") -> str:
    """time_text -> the cost of an analysis in words, for the line before a question that starts
    one ("analysis time:", which G0 leaves out: it differs between computers)."""
    if not todo:
        return f"analysis time: all {total} page(s) are in the saved analysis: a few seconds"
    head = f"analysis time: {todo} of {total} page(s) to analyse"
    if secs is None:
        return head + " (no time measured yet on this computer)"
    sec = todo * secs
    span = "under a minute" if sec < 60 else f"about {round(sec / 60)} minute(s)"
    return head + f", {'up to ' if (hooks.can_fork() or hooks.page_pool()) and todo > 1 else ''}{span} on this computer"


def note_time(item: Path, data: dict, quiet_if_saved: bool = False) -> int:
    """note_time: the line of time_text before a step that analyses. -> pages to analyse."""
    todo, total, secs = analysis_estimate(item, data)
    if total and not (quiet_if_saved and not todo):
        _note(time_text(todo, total, secs))
    return todo
