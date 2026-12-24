# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Nathan Wilkes
"""Two workers analyse the pages of one score (docs/BROWSER-INTERNALS.md, "Two workers"). This is the side of the main
worker; web/pool.js holds the shared memory, partitor_browser/helper.py is the side of the helper.

The helper is a second Web Worker with its own Pyodide. It takes the next page that nobody has, and gives back the file
that the stage cache would have for this page. The name of the file is the hash of every input of the analysis (the PDF, the
settings, the sources, the versions of the libraries). The main worker sends the names that it expects, and the helper
gives nothing for a page whose name differs. So the result is the one that the main worker would make itself.

begin() opens a score: ahead.py does it while the page question waits, analyse() (hooks.page_pool) before the page loop
of detect and build. Both work on the same table when the names are the same. A helper that is not there, fails, or is
silent costs nothing: the main worker takes every page that is left."""
from __future__ import annotations

import json
import os
from pathlib import Path

MIN_PAGES = 3                    # fewer pages: the start of the helper (about 4 s) costs more than it saves
SLICE_MS = 200                   # one sleep while only the helper works: a Stop is seen after it
SILENT_MS = 15000                # no sign of the helper for so long: its pages are the main worker's again
FREE, MAIN, HELPER, DONE, LOST, TAKEN = range(6)      # web/pool.js, POOL: the claim of a page

_score: "Score | None" = None    # the score that both workers have now


class Score:
    """The table of one score. js: partitorPool of web/pool.js. names: {page: file name of its cache entry}."""

    def __init__(self, js, names: dict[int, str], sha: str) -> None:
        self.js = js
        self.names = names
        self.sha = sha
        self.wanted: set[int] = set()
        self.over = False                        # close(): the workers have no table of this score any more

    def want(self, pages) -> None:
        """want: the pages that are needed, and no others: the helper leaves a page that is not needed any more."""
        pages = set(pages)
        for p in self.wanted ^ pages:
            self.js.want(p, p in pages)
        self.wanted = pages
        self.js.go()

    def next(self) -> "int | None":
        """next -> the first wanted page that nobody has: now it is the main worker's. None: every page is taken."""
        for p in sorted(self.wanted):
            if self.js.claim(p):
                return p
        return None

    def free(self, pno: int) -> None:
        """free: the main worker left this page (or has no file of it): any worker may take it."""
        self.js.free(pno)

    def collect(self, folder: Path) -> int:
        """collect: write the pages that the helper finished to the cache folder. -> how many. A page that is not wanted (the
        answer left it out) goes to the folder of the pages analysed ahead (stagecache.AHEAD) or nowhere."""
        from partitor import stagecache
        n = 0
        self.js.quiet()                          # a helper that ended while this worker had a page is found sooner (wait)
        for p in sorted(self.names):
            data = self.js.take(p) if self.js.claimed(p) == DONE else None
            to = folder if p in self.wanted else stagecache.AHEAD.get(self.sha)
            if data is None or to is None:
                continue
            _write(Path(to) / self.names[p], bytes(data.to_bytes()) if hasattr(data, "to_bytes") else bytes(data))
            stagecache.record_seconds(Path(to), p, float(self.js.seconds(p)))
            n += 1
        return n

    def busy(self) -> list[int]:
        """busy -> the wanted pages that the helper has in work."""
        return [p for p in sorted(self.wanted) if self.js.claimed(p) in (HELPER, DONE)]

    def taken(self) -> int:
        """taken -> how many of the wanted pages have a worker or are done."""
        return sum(1 for p in self.wanted if self.js.claimed(p) not in (FREE, LOST))

    def wait(self) -> None:
        """wait: sleep until the helper finishes a page, SLICE_MS at most. A silent helper loses its page."""
        if self.js.wait(SLICE_MS) > SILENT_MS:
            for p in self.busy():
                self.js.lost(p)


def _write(path: Path, data: bytes) -> None:
    """_write: a file of the stage cache, complete or not at all (as StageCache.put)."""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    try:
        tmp.write_bytes(data)
        os.replace(tmp, path)
    except BaseException:
        tmp.unlink(missing_ok=True)
        raise


def _js_pool():
    """_js_pool -> partitorPool of the worker, or None: no module `js`, the page allows one worker only (too little memory or
    too few cores, ?workers=1), or no kernels (then the helper could not leave a page soon enough)."""
    from partitor_browser import pack
    js = pack._js()
    if js is None or getattr(js, "partitorPool", None) is None or getattr(js, "partitorKernels", None) is None:
        return None
    return js.partitorPool


def begin(cache, data, count: int, dpi: int, joins: "dict[int, tuple[int, ...]]") -> "Score | None":
    """begin -> the score of this PDF with these settings (config.TUNE, joins) at both workers, or None (one worker).
    cache: the StageCache that names the pages. data: a function that gives the bytes of the PDF (called for a new
    score only). count: the pages of the PDF. The score of before is used again when all names are the same."""
    global _score
    js = _js_pool()
    if js is None or count < MIN_PAGES:
        return None
    names = {p: cache.path(p, 0, joins.get(p, ())).name for p in range(count)}
    if not js.hold():
        _score = None
        return None
    if _score is not None and _score.names == names and js.has_score():
        return _score
    from partitor import config
    sha = cache.base.partition("|")[0]
    text = json.dumps({"sha": sha, "ocr": "|ocr=1|" in cache.base, "dpi": dpi, "names": [names[p] for p in range(count)],
                       "joins": {str(p): list(j) for p, j in joins.items() if j},
                       "tune": {k: config.TUNE[k] for k in ("page_header_sp", "ocr_languages")}})
    js.open(text, _to_js(data()), count)
    _score = Score(js, names, sha)
    return _score


def _to_js(data: bytes):
    """_to_js -> a JavaScript Uint8Array with a copy of the bytes (the bytes themselves outside Pyodide)."""
    try:
        from pyodide.ffi import to_js  # type: ignore[import-not-found]
    except ImportError:
        return data
    return to_js(memoryview(data))


def close() -> None:
    """close: the analysis is over; the helper leaves the score, and the page ends it after a while."""
    global _score
    if _score is not None:
        _score.over = True
    _score = None
    js = _js_pool()
    if js is not None:
        js.letGo()


def analyse(pdf: Path, dpi: int, pages: list[int], joins: "dict[int, tuple[int, ...]]", cache) -> None:
    """analyse (hooks.page_pool): both workers analyse the pages that the cache lacks. Every result is a file of the cache;
    the page loop of the caller reads it there. With fewer than MIN_PAGES such pages, and without a helper, it does nothing.
    An error ends it with one line in the log: the page loop then does what is left, and reports an error of the
    analysis itself."""
    todo = [p for p in pages if not cache.present([p], 0, joins)]
    try:
        if todo and (len(todo) >= MIN_PAGES or _score is not None):
            _analyse(Path(pdf), dpi, todo, len(pages), joins, cache)
    except Exception as e:                         # noqa: BLE001 - one worker does the work
        print(f"(two workers stopped: {type(e).__name__}: {str(e)[:120]})")
    finally:
        close()


def _analyse(pdf: Path, dpi: int, todo: list[int], steps: int, joins: "dict[int, tuple[int, ...]]", cache) -> None:
    """_analyse: the pages todo; steps: the pages of the piece, for the progress on the page."""
    import pymupdf

    from partitor import analysis
    from partitor.console import event
    with pymupdf.open(pdf) as doc:
        score = begin(cache, pdf.read_bytes, doc.page_count, dpi, joins)
        if score is None:
            return
        for p in todo:                             # a page that a worker did, but the cache lacks it: once more
            if score.js.claimed(p) in (MAIN, TAKEN):
                score.free(p)
        score.want(todo)
        while True:
            score.collect(cache.folder)
            pno = score.next()
            if pno is not None:
                event("analysis", page=pno + 1, step=steps - len(todo) + score.taken(), steps=steps, saved=False)
                analysis.analyse_one(doc, pno, dpi, 0, cache=cache, joins=joins)
            elif score.busy():
                score.wait()
            else:
                return
