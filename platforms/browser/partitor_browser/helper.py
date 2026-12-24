# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Nathan Wilkes
"""The helper: the second worker of the page analysis (pool.py, web/pool.js). web/worker.js calls these functions in a
Web Worker with its own Pyodide. It has no library, asks nothing, and shows nothing."""
from __future__ import annotations

import json
import shutil
from pathlib import Path

from partitor_browser import pack
from partitor_browser.ahead import Leave

FOLDER = Path("/tmp/partitor-helper")
_now: dict = {"doc": None, "info": None, "seconds": 0.0}


def setup() -> None:
    """setup: the hooks of the pack, and the imports and values that the first page needs (entry.WARM_STEPS)."""
    from partitor_browser import entry
    while entry.warm():
        pass


def open_score(text: str, data) -> None:
    """open_score: the score of the next pages. text: the settings as JSON (pool.begin), data: the bytes of the PDF."""
    import pymupdf
    close()
    _now["info"] = json.loads(text)
    _now["doc"] = pymupdf.open(stream=bytes(data.to_bytes()) if hasattr(data, "to_bytes") else bytes(data), filetype="pdf")


def close() -> None:
    """close: forget the score."""
    _now.update(doc=None, info=None)
    shutil.rmtree(FOLDER, ignore_errors=True)


def _poll() -> None:
    """_poll (pack.POLL): leave the page when the main worker does not need it any more."""
    if pack._js().partitorHelperLeave():
        raise Leave


def analyse(pno: int) -> "bytes | None":
    """analyse -> the cache file of page pno (from 0), or None when the page was left. ValueError: the name of the file is not
    the one that the main worker expects, so an input differs (another version of a file, for example)."""
    from partitor import analysis, config, stagecache
    info = _now["info"]
    config.TUNE.update(info["tune"])
    joins = {int(p): tuple(j) for p, j in info["joins"].items()}
    cache = stagecache.StageCache(FOLDER, info["sha"], info["dpi"], info["ocr"], stagecache.environment_id())
    path = cache.path(pno, 0, joins.get(pno, ()))
    if path.name != info["names"][pno]:
        raise ValueError(f"page {pno + 1}: another key than the main worker")
    pack.POLL["fn"] = _poll
    try:
        analysis.analyse_one(_now["doc"], pno, info["dpi"], 0, ocr=info["ocr"], cache=cache, joins=joins)
        data = path.read_bytes()
    except Leave:
        return None
    finally:
        pack.POLL["fn"] = None
        path.unlink(missing_ok=True)
    _now["seconds"] = float(stagecache._timing(FOLDER).get(str(pno + 1), 0.0))
    return data


def seconds() -> float:
    """seconds -> how long the last page took."""
    return _now["seconds"]
