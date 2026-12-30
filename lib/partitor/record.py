# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Nathan Wilkes
"""The item record across versions (docs/SCORE-YAML.md, docs/DESIGN.md §12.10): the stamp of
<id>-score.yaml (`format`, `written_by`, `analysed_by`), the migrations of an older format, the
notice for an item that a newer partitor saved, and the keys this version knows. Data only:
library.py reads and writes the file, the CLI prints the notices."""
from __future__ import annotations

import re
from typing import Callable

from . import VERSION

FORMAT = 1                 # the schema number; + 1 only for a change that needs a migration
STAMP_KEYS = ("format", "written_by", "analysed_by")

# migrate_<n>_to_<n+1>: MIGRATIONS[n] takes the data of format n and gives format n + 1. It runs
# on load, in memory, and must give the same result when it runs again. None exist yet.
MIGRATIONS: dict[int, Callable[[dict], dict]] = {}

# derived key -> the version whose analysis first writes it. An item analysed by an older
# version lacks it until an analysis again; the item menu says so (analyse_note).
# Keys from before the stamp (0.38.0) are not listed: an item cannot show their absence.
DERIVED_SINCE: dict[str, str] = {"ledger": "0.63.0"}   # the ledger health (AMB-PICK)

# The top-level keys of score.yaml that this version knows (docs/SCORE-YAML.md, "Top level").
# An analysis again keeps every other key as it is (merge_item_keys).
KNOWN_KEYS = frozenset({
    *STAMP_KEYS, "id", "slug", "created", "source", "sha256", "dpi", "pages", "title", "subtitle",
    "composer", "composer_short", "parts", "page_header_sp", "bar_rules", "bar_rules_status",
    "systems", "layout", "system_joins", "system_cuts", "built", "pending", "groups", "skip", "ambitus", "cues",
    "systems_drop", "title_asked", "join_undo", "join_restore", "ledger", "ambitus_ledger_ok"})
# The top-level keys that hold a part name. A new key with a part name goes into one of the two; tests/test_record.py
# fails for a known key that it does not know, and for a name that a rename or a join leaves behind.
PART_NAME_KEYS = frozenset({"parts", "skip", "groups", "ambitus", "cues", "systems", "layout"})   # follow: cli_parts.apply_part_ops
PART_NAME_AS_WAS = frozenset({"built", "pending", "join_undo", "join_restore"})   # what was built or saved then: the old names stay
# The keys of bar_rules that this version knows; an analysis again keeps every other one.
BAR_RULES_KEYS = frozenset({"pickup", "split", "fix", "incipit", "marks_add", "marks_drop",
                            "tempo_add", "tempo_drop",
                            "bar_edits", "bars_ack", "bars_found", "bars_real", "answered"})

_FORMAT_LINE = re.compile(r"(?m)^format:\s*(\S+)\s*$")
_WARNED: set = set()       # (item id, kind) warned in this command (reset by new_command)


def version_tuple(v: object) -> tuple[int, int, int, int]:
    """version_tuple -> (major, minor, patch, 1 for a release / 0 for a pre-release) of a
    version text; (0, 0, 0, 0) when it is no version."""
    m = re.match(r"\s*(\d+)\.(\d+)\.(\d+)(\S*)", str(v or ""))
    if not m:
        return (0, 0, 0, 0)
    return (int(m.group(1)), int(m.group(2)), int(m.group(3)), 0 if m.group(4) else 1)


def newer(v: object, than: str = VERSION) -> bool:
    """newer -> True when version v is later than `than`."""
    return version_tuple(v) > version_tuple(than)


def format_of(data: dict | None) -> int:
    """format_of -> the format of score data; 1 when it has none (every item before 0.38.0)."""
    try:
        return int((data or {}).get("format", 1))
    except (TypeError, ValueError):
        return 1


def format_in_text(text: str) -> int:
    """format_in_text -> the format of a score.yaml text, read from its top-level line (the
    whole file is not parsed); 1 when there is none."""
    m = _FORMAT_LINE.search(text)
    try:
        return int(m.group(1)) if m else 1
    except ValueError:
        return 1


def upgrade(data: dict) -> dict:
    """upgrade -> the data in format FORMAT: each migration from its format on runs once. Data
    of a newer format stays as it is (an older partitor does its best with it)."""
    f = format_of(data)
    while f < FORMAT:
        step = MIGRATIONS.get(f)
        if step is None:
            raise ValueError(f"score.yaml format {f}: no migration to format {f + 1}")
        data = step(data)
        f += 1
        data["format"] = f
    return data


def copy_name(score_name: str, fmt: int) -> str:
    """copy_name -> the name of the copy kept before the first save in a new format:
    <id>-score.yaml -> <id>-score.format<n>.yaml."""
    stem = score_name[:-5] if score_name.endswith(".yaml") else score_name
    return f"{stem}.format{fmt}.yaml"


def stamped(data: dict, analysed: bool = False) -> dict:
    """stamped -> a copy of data with the stamp at the top: `format` (never lower than the
    format of the data: an older partitor does not label a newer file as its own format),
    `written_by` (this version) and `analysed_by` (this version for an analysis, else as it
    was; none for an item never analysed with a stamp)."""
    out = {"format": max(FORMAT, format_of(data)), "written_by": VERSION}
    ab = VERSION if analysed else data.get("analysed_by")
    if ab:
        out["analysed_by"] = ab
    out.update((k, v) for k, v in data.items() if k not in STAMP_KEYS)
    return out


def newer_notice(data: dict, iid: str = "") -> str:
    """newer_notice -> the warning for an item that a newer partitor saved (a higher format, or
    a later `written_by`); '' when this version wrote it or a version before."""
    wb, fmt = data.get("written_by"), format_of(data)
    if not (fmt > FORMAT or newer(wb)):
        return ""
    who = f"partitor {wb}" if newer(wb) else f"a newer partitor (format {fmt})"
    return (f"record:  {iid or data.get('id') or 'this piece'} was saved by {who}; this is "
            f"{VERSION}. Settings it does not know are kept but not used. Update partitor "
            "for the same result.")


def analyse_note(data: dict) -> str:
    """analyse_note -> the note for derived keys that an analysis of this version would write
    and the last analysis of the item did not; '' when there are none."""
    ab = data.get("analysed_by") or "0.0.0"
    keys = sorted(k for k, v in DERIVED_SINCE.items() if version_tuple(ab) < version_tuple(v))
    if not keys:
        return ""
    return (f"partitor {VERSION} can find more on this piece ({', '.join(keys)}) than its "
            "last analysis did: Analyse again (a) to get it.")


def new_command() -> None:
    """new_command: a command starts; every notice may be given once again."""
    _WARNED.clear()


def first_time(iid: str, kind: str) -> bool:
    """first_time -> True the first time in this command for (item, kind)."""
    if (iid, kind) in _WARNED:
        return False
    _WARNED.add((iid, kind))
    return True
