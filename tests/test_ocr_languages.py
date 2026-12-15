# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Nathan Wilkes
"""Tests for the OCR languages (P-029): the library and piece keys `ocr_languages`, the tesseract
command, the stage-cache key, the warning for missing language data and the browser pack.

Run with the venv interpreter:

    venv/bin/python3 -m unittest -v tests/test_ocr_languages.py
"""
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(os.path.dirname(HERE), "lib"))

from partitor import cli_common, config, libsettings, stagecache, vision  # noqa: E402
from support import needs_deps, pt, setUpModule, tearDownModule  # noqa: E402,F401


class Keys(unittest.TestCase):
    def test_parse_langs_takes_commas_plus_and_spaces_once_each(self):
        for text in ("eng,deu", "eng+deu", "eng deu", " ENG , deu,deu"):
            self.assertEqual(libsettings.parse_langs(text), ["eng", "deu"], text)
        self.assertEqual(libsettings.parse_langs("lat"), ["lat"])
        for bad in ("", "  ", "eng,xxx", "german"):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                libsettings.parse_langs(bad)

    def test_the_piece_key_is_stored_as_text_and_default_removes_it(self):
        data = {"title": "A", "layout": {}, "parts": ["Canto"]}
        done = pt.apply_set(data, ["ocr_languages=deu, eng"])
        self.assertEqual(data["layout"]["ocr_languages"], "deu,eng")
        self.assertEqual(done, ["ocr_languages: (the library's) -> deu,eng"])
        pt.apply_set(data, ["ocr_languages=default"])
        self.assertNotIn("ocr_languages", data["layout"])
        with self.assertRaises(ValueError):
            pt.apply_set(data, ["ocr_languages=klingon"])
        with self.assertRaises(ValueError):                    # a piece key, not a part key
            pt.apply_set(data, ["Canto:ocr_languages=deu"])
        self.assertNotIn("ocr_languages", pt.PART_SET_KEYS)

    def test_the_library_key_is_a_list(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self.assertEqual(libsettings.apply(root, ["ocr_languages=eng,lat"]), ["ocr_languages: built-in -> eng,lat"])
            self.assertEqual(libsettings.load_settings(root), {"ocr_languages": ["eng", "lat"]})
            with self.assertRaises(ValueError):
                libsettings.apply(root, ["ocr_languages=eng,zzz"])
            libsettings.apply(root, ["ocr_languages=default"])
            self.assertEqual(libsettings.load_settings(root), {})

    def test_the_settings_form_lists_the_key_with_check_boxes(self):
        data = {"title": "A", "layout": {"ocr_languages": "eng,deu"}, "parts": ["Canto"]}
        with mock.patch.object(cli_common, "library_root", return_value=Path("/nonexistent-library")):
            keys = {k["key"]: k for k in pt.settings_data(data)["keys"]}
        k = keys["ocr_languages"]
        self.assertEqual((k["kind"], k["value"], k["default"], k["part"], k["set"]), ("langs", "eng,deu", "eng", False, True))
        self.assertEqual(k["choices"], ["eng", "deu", "lat", "ita", "fra"])


@needs_deps
class Reading(unittest.TestCase):
    def setUp(self):
        import numpy as np
        self.ink = np.zeros((10, 30), dtype=bool)
        self.ink[3:7, 5:25] = True
        p = mock.patch.dict(config.TUNE, {"ocr_languages": "eng"})
        p.start()
        self.addCleanup(p.stop)

    def run_line(self, langs, digits=False, **tess):
        config.TUNE["ocr_languages"] = langs
        done = mock.Mock(stdout=b"x")
        with mock.patch.dict(vision._TESS, {"path": "/usr/bin/tesseract", "runner": None, **tess}), \
                mock.patch.object(vision.subprocess, "run", return_value=done) as run:
            vision.ocr_line(self.ink, digits=digits)
        return run.call_args.args[0]

    def test_english_keeps_the_command_and_other_languages_add_l(self):
        self.assertEqual(self.run_line("eng"), ["/usr/bin/tesseract", "stdin", "stdout", "--psm", "7"])
        self.assertEqual(self.run_line("eng+deu"), ["/usr/bin/tesseract", "stdin", "stdout", "--psm", "7", "-l", "eng+deu"])

    def test_bar_numbers_are_read_in_english_whatever_the_languages(self):
        self.assertEqual(self.run_line("eng+deu", digits=True),
                         ["/usr/bin/tesseract", "stdin", "stdout", "--psm", "7", "-c", "tessedit_char_whitelist=0123456789"])

    def test_a_runner_gets_the_languages_only_when_they_are_not_english(self):
        seen = []

        def runner(gray, digits, langs="eng"):
            seen.append((digits, langs))
            return "t"
        config.TUNE["ocr_languages"] = "eng"
        with mock.patch.dict(vision._TESS, {"runner": runner}):
            vision.ocr_line(self.ink)
            config.TUNE["ocr_languages"] = "eng+ita"
            vision.ocr_line(self.ink)
            vision.ocr_line(self.ink, digits=True)
        self.assertEqual(seen, [(False, "eng"), (False, "eng+ita"), (True, "eng")])

    def test_the_stage_cache_key_is_the_old_one_for_english_and_changes_with_the_languages(self):
        base = stagecache.StageCache.__new__(stagecache.StageCache)
        base.base = "B"
        with mock.patch.dict(config.TUNE, {"ocr_languages": "eng", "page_header_sp": 6.0}):
            eng = base.raw(3, 0)
        self.assertEqual(eng, "B|page=3|sys_base=0|header_sp=6.0")
        with mock.patch.dict(config.TUNE, {"ocr_languages": "eng+deu", "page_header_sp": 6.0}):
            deu = base.raw(3, 0)
        self.assertEqual(deu, eng + "|ocr=eng+deu")


@needs_deps
class RealTesseract(unittest.TestCase):
    @unittest.skipIf(vision._TESS["path"] is None, "tesseract is missing")
    def test_german_data_reads_an_umlaut_that_english_does_not(self):
        import numpy as np
        import pymupdf
        if "deu" not in (libsettings.ocr_available() or []):
            self.skipTest("tesseract-ocr-deu is missing")
        doc = pymupdf.open()
        page = doc.new_page(width=310, height=40)
        page.insert_text((5, 28), "Flöte Über Mädchen", fontsize=22, fontname="tiro")
        pm = page.get_pixmap(dpi=144, colorspace=pymupdf.csGRAY)
        ink = np.frombuffer(pm.samples, np.uint8).reshape(pm.height, pm.width) < 128
        with mock.patch.dict(config.TUNE, {"ocr_languages": "eng"}):
            eng = vision.ocr_line(ink)
        with mock.patch.dict(config.TUNE, {"ocr_languages": "eng+deu"}):
            deu = vision.ocr_line(ink)
        self.assertNotIn("ä", eng)
        self.assertIn("ä", deu)


class MissingData(unittest.TestCase):
    def setUp(self):
        p = mock.patch.dict(config.TUNE, {"ocr_languages": "eng"})
        p.start()
        self.addCleanup(p.stop)
        self.root = Path("/nonexistent-library")

    def setup_with(self, have, layout_value="eng,deu,lat", **kw):
        with mock.patch.object(libsettings, "ocr_available", return_value=have), \
                mock.patch.object(libsettings, "_warn") as warn, mock.patch.object(libsettings, "_note") as note:
            got = libsettings.ocr_setup(layout_value, self.root, **kw)
        return got, warn, note

    def test_all_data_there_reads_all_languages(self):
        got, warn, _ = self.setup_with(["eng", "deu", "lat", "osd"])
        self.assertEqual((got, config.TUNE["ocr_languages"]), ("eng+deu+lat", "eng+deu+lat"))
        warn.assert_not_called()

    def test_missing_data_is_named_once_and_the_rest_is_read(self):
        got, warn, note = self.setup_with(["eng", "deu"])
        self.assertEqual(got, "eng+deu")
        self.assertEqual(warn.call_count, 1)
        self.assertIn("language data missing: lat", warn.call_args.args[0])
        self.assertIn("apt install tesseract-ocr-lat", note.call_args.args[0])

    def test_no_data_at_all_goes_on_in_english(self):
        got, warn, _ = self.setup_with(["eng"], "deu")
        self.assertEqual(got, "eng")
        self.assertEqual(warn.call_count, 1)

    def test_an_estimate_does_not_warn(self):
        _, warn, _ = self.setup_with(["eng"], "deu", warn=False)
        warn.assert_not_called()

    def test_english_asks_nothing_of_the_computer(self):
        with mock.patch.object(libsettings, "ocr_available") as asked:
            self.assertEqual(libsettings.ocr_setup(None, self.root), "eng")
        asked.assert_not_called()

    def test_the_library_value_applies_without_one_of_the_piece(self):
        with tempfile.TemporaryDirectory() as tmp:
            libsettings.apply(Path(tmp), ["ocr_languages=eng,fra"])
            with mock.patch.object(libsettings, "ocr_available", return_value=["eng", "fra"]):
                self.assertEqual(libsettings.ocr_setup(None, Path(tmp)), "eng+fra")
                self.assertEqual(libsettings.ocr_setup("eng", Path(tmp)), "eng")        # the piece goes first

    def test_languages_come_from_list_langs_asked_once(self):
        out = b"List of available languages in \"/x/\" (3):\neng\ndeu\nosd\n"
        with mock.patch.dict(vision._TESS, {"path": "/usr/bin/tesseract", "runner": None}), \
                mock.patch.dict(libsettings._HAVE, {"langs": None}), \
                mock.patch.object(libsettings.subprocess, "run", return_value=mock.Mock(stdout=out)) as run:
            self.assertEqual(libsettings.ocr_available(), ["eng", "deu", "osd"])
            self.assertEqual(libsettings.ocr_available(), ["eng", "deu", "osd"])
        self.assertEqual(run.call_count, 1)
        with mock.patch.dict(vision._TESS, {"path": None, "runner": None}), mock.patch.dict(libsettings._HAVE, {"langs": None}):
            self.assertIsNone(libsettings.ocr_available())

    def test_a_pack_with_a_runner_says_its_languages(self):
        from partitor import hooks
        with mock.patch.dict(vision._TESS, {"runner": lambda g, d: ""}), \
                mock.patch.object(hooks, "ocr_langs", return_value=["eng", "ita"]):
            self.assertEqual(libsettings.ocr_available(), ["eng", "ita"])


if __name__ == "__main__":
    unittest.main()
