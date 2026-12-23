# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Nathan Wilkes
"""Work ahead while the page question of `new` waits (docs/BROWSER-INTERNALS.md, "Work while a question waits").

`new` asks for the pages (key new.pages) before it analyses them. web/worker.js would sleep until the answer
comes; it calls step() instead, as long as no answer is there:

1. The other score pictures. The first PICTURES go out with the question, one more a step after it. What is left
   when the answer comes goes out a few at a time while the pages are analysed (the event `analysis`).
2. The analysis of page 1, page 2, and so on, with the settings that `detect` takes for a new score. The result is
   a normal file of the stage cache in FOLDER, outside /partitor (the journal does not copy it).
   stagecache.AHEAD names the folder, and the analysis takes each page that it needs from there. The name of the
   file is the hash of every input, so a page that was analysed with another setting is not used.

An answer that comes during a page: the page is finished when the answer holds it, else it is left at once
(poll, called by the kernel and OCR functions of the pack, raises Leave). No output changes: only the time."""
from __future__ import annotations

import shutil
from pathlib import Path
from typing import Callable

FOLDER = Path("/tmp/partitor-ahead")
KEY = "new.pages"
DPI = 400                         # as build.run_detect: another value here is only a miss
PICTURES = 2                      # score pages that are drawn before the question
PICTURES_A_PAGE = 3               # score pages drawn at each `analysis` event, when the answer came first


class Leave(BaseException):
    """The answer leaves out the page in work. Not an Exception: no handler of the engine may keep it."""


class Ahead:
    """The work ahead for one score PDF. post(title, index, PNG bytes) sends one more score picture; answered() is
    the text of the answer, or None while there is none; tell(kind, data) sends an event to the page."""

    def __init__(self, pdf: Path, title: str, post: Callable[[str, int, bytes], None],
                 answered: Callable[[], "str | None"], draw: Callable,
                 tell: Callable[[str, dict], None], analyse: bool = True,
                 folder: Path = FOLDER) -> None:
        self.pdf, self.title, self.post, self.answered, self.draw = Path(pdf), title, post, answered, draw
        self.tell = tell
        self.analyse = analyse                   # False: the pictures only (no kernels: too few calls of poll in a page)
        self.waiting = False                     # the question waits (entry._begin_ahead, entry._end_ahead)
        self.folder = folder
        st = self.pdf.stat()
        self.stamp = (str(self.pdf), st.st_mtime, st.st_size)
        self.data = self.pdf.read_bytes()        # `new` moves the file while pictures are left
        self.doc = None
        self.cache = None
        self.picture = PICTURES
        self.page = 0
        self.busy = False                        # a page is in work, and no answer was seen yet
        self.stopped = False                     # Ctrl-C (the page's Stop) came during a step

    def _open(self):
        if self.doc is None:
            import pymupdf
            self.doc = pymupdf.open(stream=self.data, filetype="pdf")
        return self.doc

    def pictures(self, n: int) -> bool:
        """pictures: send the next n score pictures. -> True while one is left."""
        doc = self._open()
        for _ in range(n):
            if self.picture >= doc.page_count:
                break
            i, self.picture = self.picture, self.picture + 1
            self.post(self.title, i, self.draw(doc[i]))
        return self.picture < doc.page_count

    def release(self) -> None:
        """release: the score is not needed any more (the memory of a large PDF)."""
        self.data, self.doc, self.analyse = b"", None, False

    def step(self) -> bool:
        """step: one score picture, or the analysis of one page. -> True while there is work left."""
        doc = self._open()
        if self.picture < doc.page_count:
            self.pictures(1)
            return True
        if not self.analyse or self.page >= doc.page_count:
            return False
        try:
            self._analyse(self.page)
        except Leave:
            return False
        self.page += 1
        return self.page < doc.page_count

    def _analyse(self, pno: int) -> None:
        import hashlib

        from partitor import analysis, build, config, stagecache
        if not stagecache.cache_enabled():
            self.analyse = False
            return
        kept = dict(config.TUNE)
        try:
            build.analysis_settings({}, warn=False)
            if self.cache is None:
                sha = hashlib.sha256(self.data).hexdigest()
                self.cache = stagecache.StageCache(self.folder, sha, DPI, True, stagecache.environment_id())
                stagecache.AHEAD[sha] = self.folder
            self.busy = True
            analysis.analyse_one(self._open(), pno, DPI, 0, cache=self.cache)
        finally:
            self.busy = False
            config.TUNE.clear()
            config.TUNE.update(kept)

    def poll(self) -> None:
        """poll: when the answer is there, raise Leave if it leaves out the page in work; else say which page is in
        work (tell), as `detect` does when it starts a page."""
        if not self.busy:
            return
        text = self.answered()
        if text is None:
            return
        self.busy = False                        # one answer, one decision
        want = asked(text, self._open().page_count)
        if self.page not in want:
            raise Leave
        self.tell("analysis", {"page": self.page + 1, "step": want.index(self.page) + 1, "steps": len(want), "saved": False})


def asked(text: str, count: int) -> list[int]:
    """asked -> the pages (from 0) that the answer text of new.pages holds. `pieces`, a stop, and a text that is no
    page range hold none."""
    from partitor.analysis import parse_pages
    try:
        return parse_pages(text, count)
    except ValueError:
        return []


def clear(folder: Path = FOLDER) -> None:
    """clear: forget the pages analysed ahead (the command ended)."""
    from partitor import stagecache
    stagecache.AHEAD.clear()
    shutil.rmtree(folder, ignore_errors=True)
