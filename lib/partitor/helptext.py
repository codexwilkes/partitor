# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Nathan Wilkes and partitor contributors
"""The help of partitor (DESIGN.md §12.8): one entry per id in help.json beside this file, a data
file that the website can read without the engine. The engine sends ids; the terminal and a page
look the text up here."""
from __future__ import annotations

import json
from pathlib import Path

HELP_FILE = Path(__file__).with_name("help.json")
HELP_FORMAT = 1
_HELP: dict = {}


def help_entries() -> dict:
    """help_entries -> {id: {see, why, check, steps: {cli, web}}}, read once."""
    if not _HELP:
        data = json.loads(HELP_FILE.read_text(encoding="utf-8"))
        if data.get("format") != HELP_FORMAT:
            raise ValueError(f"{HELP_FILE.name}: format {data.get('format')}, not {HELP_FORMAT}")
        _HELP.update(data["help"])
    return _HELP


def help_lines(key: str, ui: str = "cli") -> list[str]:
    """help_lines -> the help of one id for a terminal: what you see, why, what to check, what to
    do. [] for an unknown id."""
    e = help_entries().get(key)
    if not e:
        return []
    return [e["see"], f"Why: {e['why']}", f"Check: {e['check']}", f"Do: {e['steps'][ui]}"]
