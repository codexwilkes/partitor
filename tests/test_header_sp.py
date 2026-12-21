# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Nathan Wilkes
"""P-677: `set ID page_header_sp=N`, the page-header distance of one piece.

    venv/bin/python3 -m unittest -v tests/test_header_sp.py
"""
import argparse
import contextlib
import io
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

from support import SP, make_score_pdf, needs_deps, pt, setUpModule, tearDownModule  # noqa: E402,F401


def near_header(page, tops):
    """Text whose foot is about 5 staff spaces above the top staff."""
    page.insert_text((400, tops[0] - 5 * SP), "Running head", fontsize=9)


@needs_deps
class HeaderDistanceTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.share = Path(self.tmp.name)
        for d in ("inbox", "library"):
            (self.share / d).mkdir()
        make_score_pdf(str(self.share / "inbox" / "head.pdf"), title="", extra=near_header)
        self.env = mock.patch.dict(os.environ, {"PARTITOR_LIBRARY": str(self.share), "PARTITOR_JOBS": "1"})
        self.env.start()
        self.tune = dict(pt.TUNE)

    def tearDown(self):
        pt.TUNE.clear()                  # an analysis sets TUNE["page_header_sp"]; the next test class must not see it
        pt.TUNE.update(self.tune)
        self.env.stop()
        self.tmp.cleanup()

    def cli(self, fn, **ns):
        out = io.StringIO()
        with mock.patch("builtins.input", lambda *_: ""), contextlib.redirect_stdout(out), \
                contextlib.redirect_stderr(out):
            rc = pt._engine_step(fn, argparse.Namespace(**ns))
        return rc, out.getvalue()

    def header_pixels(self, limit):
        """The pixels of the text that the analysis leaves out as page header."""
        import pymupdf
        doc = pymupdf.open(self.share / "inbox" / "head.pdf")
        with mock.patch.dict(pt.TUNE, {"page_header_sp": limit}):
            res = pt.analyse_page(doc[0], 0, 200, 0, ocr=False)
        k = 200 / 72
        top = int((170 - 5 * SP - 9) * k), int((170 - 5 * SP) * k)
        box = res.owner[top[0]:top[1], int(400 * k):int(460 * k)]
        return int((box == pt.D_HEADER).sum())

    def test_a_header_five_spaces_up_is_system_text_by_default(self):
        self.assertLess(self.header_pixels(pt.PAGE_HEADER_SP), 100)      # the dot of an i, no more
        self.assertGreater(self.header_pixels(4.0), 500)

    def item(self):
        self.cli(pt.cmd_new, n="1", jobs=None)
        return next((self.share / "library").iterdir())

    def test_set_keeps_the_value_through_an_analysis_and_undo_drops_it(self):
        item = self.item()
        iid = pt.load_item(item)["id"]
        self.assertEqual(pt.header_sp(pt.load_item(item)), 6.0)          # no key: as before
        rc, out = self.cli(pt.cmd_set, id=iid, pairs=["page_header_sp=4"], build=False)
        self.assertEqual(rc, 0)
        self.assertIn("1 page will be analysed again at the next build", out)
        _, out = self.cli(pt.cmd_analyse, id=iid, all=False, yes=True)
        data = pt.load_item(item)
        self.assertEqual(data["layout"]["page_header_sp"], 4.0)
        self.assertEqual(data["page_header_sp"], 6.0)                     # the built-in value, as before
        self.assertEqual(pt.header_sp(data), 4.0)
        self.assertEqual(pt.TUNE["page_header_sp"], 4.0)                  # the analysis used it
        rc, out = self.cli(pt.cmd_rebuild, id=iid, parts=[], jobs=None, build=False)
        self.assertEqual((rc, pt.TUNE["page_header_sp"]), (0, 4.0), out)

    def test_range(self):
        self.assertEqual(pt.LAYOUT_DEFAULTS["page_header_sp"], pt.PAGE_HEADER_SP)
        data = {"parts": ["A"]}
        for bad in ("1.9", "21", "x"):
            with self.assertRaises(ValueError):
                pt.apply_set(data, [f"page_header_sp={bad}"])
        pt.apply_set(data, ["page_header_sp=20"])
        self.assertEqual(data["layout"]["page_header_sp"], 20.0)
        with self.assertRaises(ValueError):
            pt.apply_set({"parts": ["A"]}, ["A:page_header_sp=4"])        # the piece, not one part


if __name__ == "__main__":
    unittest.main()
