# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Nathan Wilkes and partitor contributors
"""The help of partitor (DESIGN.md §12.8): one entry per id in help.json beside this file, a data
file that the website can read without the engine. help.json is built by tools/help-export.py
from docs/operator/help/*.md. The engine sends ids; the terminal and a page look the text up
here."""
from __future__ import annotations

import json
from pathlib import Path

HELP_FILE = Path(__file__).with_name("help.json")
HELP_FORMAT = 2
_HELP: dict = {}


def help_entries() -> dict:
    """help_entries -> {id: entry}, every entry of help.json in page order, read once. A problem
    kind (kind "problem") has see, why, check and steps {cli, web}; a question or a symptom (kind
    "faq", "symptom") has answer."""
    if not _HELP:
        data = json.loads(HELP_FILE.read_text(encoding="utf-8"))
        if data.get("format") != HELP_FORMAT:
            raise ValueError(f"{HELP_FILE.name}: format {data.get('format')}, not {HELP_FORMAT}")
        _HELP.update(data["help"])
    return _HELP


def kind_entries() -> dict:
    """kind_entries -> {id: entry} of the problem kinds only (DESIGN.md §12.7)."""
    return {k: e for k, e in help_entries().items() if e["kind"] == "problem"}


def screen_help(key: str | None) -> list[str]:
    """screen_help -> the ids of the entries whose `screens` name this question key, in page order
    (DESIGN.md §12.8). [] for None or a key without help."""
    if not key:
        return []
    return [k for k, e in help_entries().items() if key in e.get("screens", ())]


def help_lines(key: str, ui: str = "cli") -> list[str]:
    """help_lines -> the help of one id for a terminal. A problem kind: what you see, why, what
    to check, what to do. A question or a symptom: the title, then each paragraph of the answer.
    [] for an unknown id."""
    e = help_entries().get(key)
    if not e:
        return []
    if e["kind"] != "problem":
        return [e["title"], *e["answer"].split("\n\n")]
    return [e["see"], f"Why: {e['why']}", f"Check: {e['check']}", f"Do: {e['steps'][ui]}"]
