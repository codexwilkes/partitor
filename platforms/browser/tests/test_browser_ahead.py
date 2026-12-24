# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Nathan Wilkes
"""Tests for the work ahead while the page question of `new` waits (partitor_browser/ahead.py). They run on Linux:
a fake `js` stands for the worker, and its partitorAsk calls entry.idle_step as web/worker.js does. tests/test_packs.py
loads them."""
import contextlib
import importlib.util
import io
import json
import os
import re
import shutil
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[3]
for p in (ROOT / "lib", ROOT / "platforms" / "browser"):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

from partitor import config, hooks, stagecache  # noqa: E402
from partitor_browser import ahead, pack, page  # noqa: E402

try:
    import pymupdf
except ImportError:                                  # the tests that need it skip
    pymupdf = None


def load_support():
    spec = importlib.util.spec_from_file_location("ahead_support", ROOT / "tests" / "support.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class AskedTests(unittest.TestCase):
    def test_the_answer_holds_the_page_or_not(self):
        for text, want in (("", True), ("all", True), ("1-3", True), ("2", True), ("2-2", True), ("1", False),
                           ("3-4", False), ("9", False), ("q", False), ("pieces", False), ("?", False), ("\0{}", False)):
            self.assertEqual(1 in ahead.asked(text, 4), want, repr(text))


@unittest.skipIf(pymupdf is None, "needs pymupdf")
class AheadTests(unittest.TestCase):
    """One score of four blank pages; the analysis of a page is a stand-in."""

    def setUp(self):
        self.dir = Path(tempfile.mkdtemp(prefix="ahead-"))
        self.addCleanup(shutil.rmtree, self.dir, True)
        self.addCleanup(stagecache.AHEAD.clear)
        self.pdf = self.dir / "s.pdf"
        with pymupdf.open() as d:
            for _ in range(4):
                d.new_page()
            d.save(self.pdf)
        self.sent, self.pages, self.told, self.answer = [], [], [], None

    def make(self, **kw):
        return ahead.Ahead(self.pdf, "Score: s.pdf", lambda t, i, b: self.sent.append((t, i, b[:4])),
                           lambda: self.answer, page.page_png, lambda *e: self.told.append(e), folder=self.dir / "ahead", **kw)

    def analysed(self, act=lambda pno: None):
        def one(doc, pno, dpi, nsys, cache=None):
            act(pno)
            self.pages.append((pno, dpi, nsys, config.TUNE["page_header_sp"]))
        return mock.patch("partitor.analysis.analyse_one", one)

    def test_the_pictures_come_first_then_the_pages(self):
        a = self.make()
        with self.analysed():
            more = [a.step() for _ in range(6)]
            self.assertFalse(a.step())
        self.assertEqual(more, [True] * 5 + [False])
        self.assertEqual(self.sent, [("Score: s.pdf", i, b"\x89PNG") for i in (2, 3)])       # 0 and 1 went with the question
        self.assertEqual([p[:3] for p in self.pages], [(i, 400, 0) for i in range(4)])

    def test_without_analysis_only_the_pictures(self):
        a = self.make(analyse=False)
        with self.analysed():
            self.assertEqual([a.step() for _ in range(3)], [True, True, False])
        self.assertEqual(self.pages, [])

    def test_the_cache_switched_off_leaves_the_analysis_out(self):
        a = self.make()
        with self.analysed(), mock.patch.dict(os.environ, {"PARTITOR_CACHE": "0"}):
            while a.step():
                pass
        self.assertEqual((self.pages, stagecache.AHEAD), ([], {}))

    def test_an_answer_without_the_page_in_work_leaves_it(self):
        a = self.make()
        a.picture = 4

        def act(pno):
            a.poll()                                 # no answer yet: go on
            self.answer = "3-4"
            a.poll()
            self.fail("the page went on")
        with self.analysed(act):
            self.assertFalse(a.step())
        self.assertEqual((a.page, self.pages, self.told), (0, [], []))

    def test_an_answer_with_the_page_in_work_lets_it_end(self):
        a = self.make()
        a.picture = 4

        def act(pno):
            self.answer = "1-2"
            a.poll()
            a.poll()
        with self.analysed(act):
            self.assertTrue(a.step())
        self.assertEqual((a.page, len(self.pages)), (1, 1))
        self.assertEqual(self.told, [("analysis", {"page": 1, "step": 1, "steps": 2, "saved": False})])      # once

    def test_poll_does_nothing_outside_a_page(self):
        a, self.answer = self.make(), "q"
        a.poll()                                     # the pictures and the engine itself are never left

    def test_the_settings_are_the_ones_of_a_new_score_and_are_put_back(self):
        a = self.make()
        a.picture = 4
        with self.analysed(), mock.patch.dict(config.TUNE, {"page_header_sp": 99.0}):
            a.step()
            self.assertEqual(config.TUNE["page_header_sp"], 99.0)
        self.assertEqual(self.pages[0][3], config.PAGE_HEADER_SP)

    def test_pictures_after_the_answer_a_few_at_a_time(self):
        a = self.make()
        self.assertFalse(a.pictures(3))
        self.assertEqual([s[1] for s in self.sent], [2, 3])
        a.release()
        self.assertFalse(a.data)
        with self.analysed():                        # the question is back (the answer `pieces`): the work goes on
            self.assertTrue(a.step())
        self.assertTrue(a.data)

    def test_clear_forgets_the_pages(self):
        a = self.make()
        a.picture = 4
        with self.analysed():
            a.step()
        (self.dir / "ahead").mkdir()
        self.assertEqual(list(stagecache.AHEAD.values()), [self.dir / "ahead"])
        ahead.clear(self.dir / "ahead")
        self.assertEqual((stagecache.AHEAD, (self.dir / "ahead").exists()), ({}, False))


@unittest.skipIf(pymupdf is None, "needs pymupdf")
class NewTests(unittest.TestCase):
    """`new` through entry.new_from_inbox with the questions of the worker. The item folder must be the same with and
    without the work ahead."""

    @classmethod
    def setUpClass(cls):
        cls.tmp = Path(tempfile.mkdtemp(prefix="ahead-new-"))
        cls.addClassCleanup(shutil.rmtree, cls.tmp, True)
        load_support().make_score_pdf(str(cls.tmp / "one.pdf"), systems=1)
        with pymupdf.open() as d, pymupdf.open(cls.tmp / "one.pdf") as one:
            for _ in range(3):
                d.insert_pdf(one)
            d.save(cls.tmp / "piece.pdf")

    def setUp(self):
        from partitor import accel, console, library
        from partitor_browser import entry
        self.entry = entry
        for obj, name, value in ((entry, "_watcher", None), (entry, "_post", None), (entry, "_post_page", None),
                                 (entry, "_ahead", None), (pack, "BEFORE_ASK", []), (pack, "AFTER_ASK", []),
                                 (pack, "ON_EVENT", []), (library, "LIBRARY_DEFAULT", library.LIBRARY_DEFAULT),
                                 (ahead, "FOLDER", ahead.FOLDER)):
            p = mock.patch.object(obj, name, value)
            p.start()
            self.addCleanup(p.stop)
        for d in (console._UI, accel.ACCEL, os.environ, stagecache.AHEAD):
            p = mock.patch.dict(d)
            p.start()
            self.addCleanup(p.stop)
        p = mock.patch("builtins.input", input)
        p.start()
        self.addCleanup(p.stop)
        self.addCleanup(hooks.uninstall)
        p = mock.patch.object(sys, "argv", sys.argv)
        p.start()
        self.addCleanup(p.stop)

    def worker_functions(self, work: bool) -> dict:
        """worker_functions -> more functions of the worker for the module js (test_browser_pool.py)."""
        return {}

    def new(self, name, *pages, work=True, during=None):
        """new -> (item folder as {file: content}, log, the pages sent late). pages: the answers to the page question.
        during: a page number (from 1): the answer comes while that page is analysed ahead (None: when nothing is left)."""
        lib = self.tmp / name
        (lib / "inbox").mkdir(parents=True)
        (lib / "library").mkdir()
        shutil.copy(self.tmp / "piece.pdf", lib / "inbox")
        answers = {"new.pages": list(pages), "new.title": ["Test Piece"], "new.composer": ["A. Composer"],
                   "parts.names": ["A,T,B"], "new.build": ["n"]}        # then "" (Enter)
        box, asked, late = {"text": None}, [], []

        def ask(js_text):
            q = json.loads(js_text)
            asked.append(q["key"])
            if len(asked) > 20:
                return None                          # the end of input: a test must not ask for ever
            box["text"] = None
            text = answers[q["key"]].pop(0) if answers.get(q["key"]) else ""
            if during is None or q["key"] != "new.pages":
                while work and self.entry.idle_step():
                    pass
            else:
                self.at = lambda: box.update(text=text)
                while box["text"] is None and self.entry.idle_step():
                    pass
            return text

        def in_page(*a, **k):                        # stands for a kernel: the first call of a page
            if pack.POLL["fn"] is not None and self.entry._ahead.page + 1 == during and box["text"] is None:
                self.at()
            pack._kernels()
            return None
        js = types.ModuleType("js")
        js.partitorAsk, js.partitorEvent = ask, lambda kind, data: None
        js.partitorAnswered = lambda: box["text"]
        js.partitorKernels = object()
        js.__dict__.update(self.worker_functions(work))
        out = io.StringIO()
        with mock.patch.dict(sys.modules, {"js": js}), mock.patch.object(pack, "LIBRARY", str(lib)), \
                mock.patch.object(pack, "morph", lambda: in_page), \
                mock.patch.multiple(pack, **{n: (lambda: None) for n in ("rotate", "warp_y", "dewarp", "components",
                                                                         "binarize", "divide", "clef_screen")}), \
                mock.patch.object(ahead, "FOLDER", lib / "ahead"), \
                mock.patch.object(ahead.Ahead.__init__, "__defaults__", (True, lib / "ahead")), \
                mock.patch.object(ahead.clear, "__defaults__", (lib / "ahead",)), \
                contextlib.redirect_stdout(out):
            os.environ.pop("PARTITOR_LIBRARY", None)
            self.entry._watcher = None
            pack.BEFORE_ASK.clear(), pack.AFTER_ASK.clear(), pack.ON_EVENT.clear()
            self.entry.setup_page(lambda *a: None, lambda t, i, b: late.append(i))
            self.rc = self.entry.new_from_inbox("piece.pdf")
            self.entry.after_command()
        self.asked = asked
        self.assertFalse((lib / "ahead").exists())
        files = {}
        for f in sorted((lib / "library").rglob("*")):
            if f.is_file() and f.name != "timing.json" and f.suffix != ".jsonl":
                files[str(f.relative_to(lib / "library"))] = f.read_bytes()
        return files, out.getvalue(), late

    def same(self, one, two):
        """same: the item folders are equal; the cache entries by their name (the name is the key), the proof by its
        pictures (a PDF holds its date)."""
        self.assertEqual(sorted(one), sorted(two))
        for f in one:
            if f.endswith(".pcache"):
                continue
            if f.endswith(".pdf"):
                a, b = ([p.get_pixmap(dpi=60).samples for p in pymupdf.open(stream=x[f], filetype="pdf")] for x in (one, two))
                self.assertEqual(a, b, f)
            else:
                self.assertEqual(one[f], two[f], f)

    def plain(self):
        """plain -> the item of pages 2-3 without work ahead (made once)."""
        cls = type(self)
        if not hasattr(cls, "_plain"):
            cls._plain = self.new("plain-range", "2-3", work=False)[0]
        return cls._plain

    def test_all_pages_ahead_give_the_same_item(self):
        plain, log, _ = self.new("plain-all", "", work=False)
        self.assertEqual(self.rc, 0, log[-2000:])
        got, log2, late = self.new("ahead-all", "")
        self.same(plain, got)
        self.assertIn("analysis cache: 3 of 3 page(s) found", log2)
        self.assertNotIn("analysis cache", log)
        self.assertEqual(late, [2])

    def test_a_range_that_leaves_out_the_page_in_work(self):
        plain = self.plain()
        got, log, _ = self.new("ahead-range", "2-3", during=1)
        self.same(plain, got)
        self.assertNotIn("analysis cache", log)              # page 1 was left

    def test_a_range_with_the_page_in_work_uses_it(self):
        plain = self.plain()
        got, log, _ = self.new("ahead-two", "2-3", during=2)
        self.same(plain, got)
        self.assertIn("analysis cache: 1 of 2 page(s) found", log)
        self.assertEqual(sum(f.endswith(".pcache") for f in got), 2)          # page 1 stays out of the item

    def test_a_stop_at_the_question(self):
        got, log, _ = self.new("stop", "q", during=1)
        self.assertEqual(got, {})
        self.assertIn("the PDF stays in the inbox", log)
        self.assertTrue((self.tmp / "stop" / "inbox" / "piece.pdf").is_file())

    def test_the_answer_pieces_goes_on_with_the_same_work(self):
        # the question comes twice; the second time the pages of the first are still there
        seen = []
        real = ahead.Ahead.__init__

        def init(self_, *a, **k):
            seen.append(1)
            real(self_, *a, **k)
        with mock.patch.object(ahead.Ahead, "__init__", init):
            got, log, _ = self.new("pieces", "pieces", "")
        self.assertEqual(self.asked.count("new.pages"), 2)
        self.assertEqual(len(seen), 1)
        self.assertIn("analysis cache: 3 of 3 page(s) found", log)
        self.assertNotIn("work ahead stopped", log)

    def test_ctrl_c_during_the_work_ahead_stops_after_the_question(self):
        with mock.patch.object(ahead.Ahead, "step", side_effect=KeyboardInterrupt):
            got, log, _ = self.new("ctrl-c", "")
        self.assertEqual(got, {})
        self.assertIn("the PDF stays in the inbox", log)

    def test_an_error_in_the_work_ahead_does_not_stop_the_command(self):
        with mock.patch.object(ahead.Ahead, "step", side_effect=RuntimeError("no room")):
            got, log, _ = self.new("error", "1")
        self.assertEqual(self.rc, 0)
        self.assertIn("(work ahead stopped: RuntimeError: no room)", log)
        self.assertTrue(any(re.search(r"score\.yaml$", f) for f in got))


if __name__ == "__main__":
    unittest.main()
