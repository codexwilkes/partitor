# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Nathan Wilkes
"""The operator's corrections of the systems in the saved score: a join (`system_joins`, set_join)
and its reverse, a split (`system_cuts`, set_cut), with the names and settings that hang on them.
The analysis itself is run by cli_parts.reanalyse."""
from __future__ import annotations

import copy
import re
from pathlib import Path

from .bars import system_dropped
from .config import SKIP_KEY
from .console import _note
from .library import load_item, save_item
from .mapping import reference_key, regroup_systems, split_is_exact


def reference_names(data: dict) -> str:
    """reference_names -> --parts for detect: one name per staff of the
    reference system, from its map ('-' for a staff left out, a name twice
    for a two-staff part). The parts list alone has fewer names when a
    staff is left out or joined, and detect then fell back to the printed
    labels (score C: "Canto I Yoce"; the operator's names, groups lost). A dropped
    system (`system_dropped`) is never the reference: its '-' for every staff
    would name every staff '-' and an analysis again would leave all systems out (0.8.69).
    The reference is the system that detect takes (mapping.reference_key: the most printed
    labels, then the most staves): detect uses the names only when their count is its staff
    count. The fullest system can have more staves (a choir that starts later), and its names
    were then dropped (0.48.0). A reference that waits for its answer (`?`) gives its full
    suggestion (0.50.0). Without a map there: the fullest map; else the part list."""
    systems = [e for e in data.get("systems") or [] if not system_dropped(e)]
    if systems:
        ref = max(systems, key=lambda e: reference_key(e, systems.index(e)))
        m = ref.get("map") or []
        if m and "?" not in m:
            return ",".join(m)
        sug = ref.get("suggest") or []            # asked again (s SYSTEM): the old map waits here (0.50.0)
        if m and len(sug) == len(m) and "?" not in sug and all(x in (data.get("parts") or []) or x == "-" for x in sug):
            return ",".join(sug)
        ref = max(systems, key=lambda e: (len(e.get("map") or []), -systems.index(e)))
        m = ref.get("map") or []
        if m and "?" not in m:
            return ",".join(m)
    return ",".join(data.get("parts") or [])



def system_cut(data: dict, system_id: str) -> str:
    """system_cut -> 'p5:4' for the end of a system: the page and the number of
    staves down to its last staff (from the top, from 1), the form of
    `system_joins`. '' when the id is unknown or no system follows it on the
    page (a join needs the system below)."""
    m = re.fullmatch(r"p(\d+)\.s(\d+)", system_id or "")
    if not m:
        return ""
    pno, sno = int(m.group(1)), int(m.group(2))
    on_page = [x for x in data.get("systems") or [] if x.get("id", "").startswith(f"p{pno}.")]
    if not 1 <= sno < len(on_page):
        return ""
    return f"p{pno}:{sum(int(x.get('staves') or 0) for x in on_page[:sno])}"


def set_join(item: Path, cut: str, on: bool = True) -> str:
    """set_join -> '' or an error: add (on) or remove a join ('p5:4') in the
    item's `system_joins`. The analysis is not run here. A join saves the names and the
    settings that hang on them (`join_undo`); taking back the latest join hands them to
    the next analysis (`join_restore`); taking back an older one hands it today's (`kept`)."""
    if not re.fullmatch(r"p[1-9]\d*:[1-9]\d*", cut or ""):
        return f"not a join: {cut!r} (p5:4 = no system ends after staff 4 of page 5)"
    data = load_item(item)
    joins = list(data.get("system_joins") or [])
    if on and cut in joins:
        return f"{cut} is joined already"
    if not on and cut not in joins:
        return f"{cut} is not joined"
    if on:
        if cut in (data.get("system_cuts") or []):          # a cut and a join of one place cancel: the later answer wins
            _drop_cut(data, cut)
        _save_before_join(data, cut)
        joins.append(cut)
    else:
        _take_before_join(data, cut)
        joins.remove(cut)
    if joins:
        data["system_joins"] = sorted(joins, key=lambda t: tuple(int(x) for x in t[1:].split(":")))
    else:
        data.pop("system_joins", None)
    save_item(item, data)
    return ""


def _drop_cut(data: dict, cut: str) -> None:
    """Remove `cut` from the `system_cuts` of the saved score (the key goes when it is empty)."""
    left = [c for c in data.get("system_cuts") or [] if c != cut]
    if left:
        data["system_cuts"] = left
    else:
        data.pop("system_cuts", None)


def set_cut(item: Path, cut: str, on: bool = True) -> str:
    """set_cut -> '' or an error: add (on) or remove a split ('p5:4' = a system ends after staff 4
    of page 5) in the item's `system_cuts`, the reverse of set_join. The analysis is not run here.
    The saved systems follow at once (mapping.regroup_systems): a split cuts the system that holds
    the staff, each name staying on its staff (the reference system is asked again); taking a
    split back joins the two halves. A join of the same place is taken back first (the later
    answer wins)."""
    if not re.fullmatch(r"p[1-9]\d*:[1-9]\d*", cut or ""):
        return f"not a split: {cut!r} (p5:4 = a system ends after staff 4 of page 5)"
    data = load_item(item)
    cuts = list(data.get("system_cuts") or [])
    if on and cut in cuts:
        return f"{cut} is split already"
    if not on and cut not in cuts:
        return f"{cut} is not split" + (f" (splits: {', '.join(cuts)})" if cuts else "")
    if on and cut in (data.get("system_joins") or []):
        err = set_join(item, cut, False)
        if err:
            return err
        data = load_item(item)
        cuts = list(data.get("system_cuts") or [])
    if on:
        cuts.append(cut)
        data["system_cuts"] = sorted(cuts, key=lambda t: tuple(int(x) for x in t[1:].split(":")))
        data.update(regroup_systems(data, [], "", [cut]) or {})
    else:
        _drop_cut(data, cut)
        data.update(regroup_systems(data, [], "", (), cut) or {})
    save_item(item, data)
    return ""


JOIN_SAVED = ("parts", "groups", SKIP_KEY, "cues", "ambitus")   # what hangs on the part names


def _save_before_join(data: dict, cut: str) -> None:
    """Add to `join_undo` what taking this join back must restore: one name for each
    staff (for the analysis) and the keys of JOIN_SAVED. A restore that still waits for
    its analysis is the state to save: the item itself does not hold it yet."""
    waiting = data.pop("join_restore", None)
    if waiting:
        entry = {**waiting, "cut": cut}
    else:
        entry = {"cut": cut, "names": reference_names(data),
                 **{k: copy.deepcopy(data[k]) for k in JOIN_SAVED if k in data}}
    data["join_undo"] = list(data.get("join_undo") or []) + [entry]


def _take_before_join(data: dict, cut: str) -> None:
    """The saved state of `cut` becomes `join_restore` when it is the latest join. Taking
    back an older one makes its state and the later ones wrong: they are removed, and
    `join_restore` holds the state of today."""
    undo = list(data.get("join_undo") or [])
    at = next((i for i, e in enumerate(undo) if e.get("cut") == cut), None)
    waiting = data.pop("join_restore", None)
    if at is None:                          # joined by a version that saved nothing
        return
    if at == len(undo) - 1:
        data["join_restore"] = undo[at]
    else:
        # an older join: nothing from before it fits now. The names and settings of today stay;
        # the saved systems are split at the cut, so each name stays on its staff
        exact = split_is_exact(data, cut) and (not waiting or split_is_exact(data, waiting["cut"]))
        if waiting:
            data.update(regroup_systems(data, [], waiting["cut"]) or {})
            data.update({k: waiting[k] for k in JOIN_SAVED if k in waiting})
        split = regroup_systems(data, [], cut) or data
        data["join_restore"] = {"cut": cut, "names": reference_names(split), "kept": True,
                                **{k: copy.deepcopy(data[k]) for k in JOIN_SAVED if k in data}}
        if not exact:                       # an exact split puts every saved answer back on its staff: nothing to check
            _note(f"join:  {cut} is not the latest join: the names and settings stay as they are now; "
                  "check them: partitor parts " + str(data.get("id", "")))
    data.pop("join_undo", None)
    if at:
        data["join_undo"] = undo[:at]


