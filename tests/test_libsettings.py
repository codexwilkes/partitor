# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Nathan Wilkes
"""Tests for the library settings (`set key=value` with no piece id; DESIGN.md §3).

Run with the venv interpreter:

    venv/bin/python3 -m unittest -v tests/test_libsettings.py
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
sys.path.insert(0, os.path.join(os.path.dirname(HERE), "lib"))

from partitor import build, libsettings  # noqa: E402
from support import pt, setUpModule, tearDownModule  # noqa: E402,F401


class LibraryFile(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)

    def test_no_file_is_the_built_in_value(self):
        self.assertEqual(libsettings.load_settings(self.root), {})
        self.assertIsNone(libsettings.default_header_sp(self.root))

    def test_apply_writes_reads_and_removes(self):
        self.assertEqual(libsettings.apply(self.root, ["page_header_sp=8"]), ["page_header_sp: built-in -> 8"])
        self.assertEqual(libsettings.default_header_sp(self.root), 8.0)
        self.assertIn("page_header_sp: 8.0", (self.root / libsettings.FILE).read_text(encoding="utf-8"))
        self.assertEqual(libsettings.apply(self.root, ["page_header_sp=default"]), ["page_header_sp: 8 -> built-in"])
        self.assertIsNone(libsettings.default_header_sp(self.root))

    def test_a_wrong_pair_writes_nothing(self):
        for bad in ("page_header_sp=1", "page_header_sp=21", "page_header_sp=abc", "page_header_sp=nan", "colour=red", "gap"):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                libsettings.apply(self.root, ["page_header_sp=7", bad])
            self.assertFalse((self.root / libsettings.FILE).exists())

    def test_a_bad_value_in_the_file_gives_one_warning_and_is_not_used(self):
        (self.root / libsettings.FILE).write_text("page_header_sp: 99\nother: 1\n", encoding="utf-8")
        with mock.patch.object(libsettings, "_warn") as warn:
            self.assertEqual(libsettings.load_settings(self.root), {})
        self.assertEqual(warn.call_count, 2)
        (self.root / libsettings.FILE).write_text("[1, 2]\n", encoding="utf-8")
        with mock.patch.object(libsettings, "_warn") as warn:
            self.assertEqual(libsettings.load_settings(self.root), {})
        self.assertEqual(warn.call_count, 1)


class SetCommand(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        root = Path(self.tmp.name)
        (root / "inbox").mkdir()
        (root / "library").mkdir()
        self.root = root
        p = mock.patch.dict(os.environ, {"PARTITOR_LIBRARY": str(root)})
        p.start()
        self.addCleanup(p.stop)

    def run_set(self, id_, pairs):
        out = io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
            rc = pt.cmd_set(argparse.Namespace(id=id_, pairs=pairs, build=False))
        return rc, out.getvalue()

    def test_set_with_no_id_lists_the_library_settings(self):
        rc, text = self.run_set(None, [])
        self.assertEqual(rc, 0)
        self.assertRegex(text, r"page_header_sp +built-in")
        self.assertFalse((self.root / libsettings.FILE).exists())

    def test_the_first_word_with_an_equals_sign_is_a_pair_not_an_id(self):
        rc, text = self.run_set("page_header_sp=9", [])
        self.assertEqual(rc, 0)
        self.assertIn("library page_header_sp: built-in -> 9", text)
        self.assertEqual(libsettings.default_header_sp(self.root), 9.0)
        rc, text = self.run_set(None, [])
        self.assertRegex(text, r"page_header_sp +9 ")

    def test_a_wrong_value_stops_with_the_range(self):
        with self.assertRaises(SystemExit):
            self.run_set("page_header_sp=40", [])
        self.assertFalse((self.root / libsettings.FILE).exists())

    def test_a_form_of_the_item_menu_gets_the_refusal_back(self):
        refused = []
        out = io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
            rc = pt.cmd_set(argparse.Namespace(id=None, pairs=["page_header_sp=40"], build=False, refused=refused))
        self.assertEqual(rc, 1)
        self.assertEqual(len(refused), 1)

    def test_a_new_piece_takes_the_library_value_else_the_built_in_one(self):
        seen = []

        def step(fn, ns):
            seen.append(ns.page_header_sp)
            return 0
        item = self.root / "library" / "2026-10-0001-c-t"
        item.mkdir()
        (item / "2026-10-0001-source.pdf").write_bytes(b"%PDF-1.4\n")
        with mock.patch.object(build, "_engine_step", step):
            pt.run_detect(item, None, "T", "C D")
            libsettings.apply(self.root, ["page_header_sp=9"])
            pt.run_detect(item, None, "T", "C D")
        self.assertEqual(seen, [pt.PAGE_HEADER_SP, 9.0])


if __name__ == "__main__":
    unittest.main()
