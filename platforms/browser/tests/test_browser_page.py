# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Nathan Wilkes
"""Tests for platforms/browser/partitor_browser/page.py and the page functions of entry.py: the
proof column, import and export of an item folder, the command line. They run natively, with
temporary folders and real PyMuPDF; no browser. MusicianPageStyleTests reads the style block of
web/index.html (fonts, colour tokens, the three sizes). tests/test_packs.py loads them.

    venv/bin/python3 -m unittest -v tests/test_packs.py
"""
import builtins
import importlib.util
import io
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
import zipfile
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[3]
for p in (ROOT / "lib", ROOT / "platforms" / "browser"):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

from partitor import hooks, library  # noqa: E402
from partitor_browser import entry, page  # noqa: E402

try:
    import pymupdf
except ImportError:                                  # the tests that need it skip
    pymupdf = None


def make_pdf(path: Path, pages: int = 2) -> None:
    doc = pymupdf.open()
    for i in range(pages):
        doc.new_page(width=200, height=280).insert_text((20, 40), f"proof page {i + 1}")
    doc.save(path)
    doc.close()


class Tmp(unittest.TestCase):
    def setUp(self):
        self.d = Path(tempfile.mkdtemp(prefix="page-"))
        self.addCleanup(shutil.rmtree, self.d)
        self.lib = self.d / "library"
        self.lib.mkdir()

    def item(self, folder: str, proof: bool = True, extra=()) -> Path:
        it = self.lib / folder
        (it / "parts").mkdir(parents=True)
        iid = page.item_id(folder)
        (it / f"{iid}-score.yaml").write_text("title: T\n", encoding="utf-8")
        (it / f"{iid}-source.pdf").write_bytes(b"%PDF-source")
        (it / "parts" / "Alto.pdf").write_bytes(b"%PDF-alto")
        if proof:
            (it / f"{iid}-proof.pdf").write_bytes(b"%PDF-proof " + folder.encode())
        for name in extra:
            (it / name).write_bytes(b"x")
        return it


class ItemIdTests(unittest.TestCase):
    def test_ids_as_the_engine_reads_them(self):
        self.assertEqual(page.item_id("2026-12-0001-maria"), "2026-12-0001")
        self.assertEqual(page.item_id("2026-12-0001"), "2026-12-0001")
        self.assertEqual(page.item_id("2025-007-old"), "2025-007")
        self.assertIsNone(page.item_id("inbox"))
        self.assertIsNone(page.item_id("2026-12-00011"))

    def test_same_pattern_as_the_library(self):
        self.assertEqual(page.ITEM_RE.pattern, library.ITEM_RE.pattern)


class ProofTests(Tmp):
    def test_newest_proof_is_the_last_changed(self):
        a = self.item("2026-12-0001-a")
        b = self.item("2026-12-0002-b")
        self.lib.joinpath("notes").mkdir()
        os.utime(a / "2026-12-0001-proof.pdf", (1, 1))
        self.assertEqual(page.newest_proof(self.lib), b / "2026-12-0002-proof.pdf")
        os.utime(a / "2026-12-0001-proof.pdf", None)
        os.utime(b / "2026-12-0002-proof.pdf", (1, 1))
        self.assertEqual(page.newest_proof(self.lib), a / "2026-12-0001-proof.pdf")

    def test_no_proof(self):
        self.item("2026-12-0001-a", proof=False)
        self.assertIsNone(page.newest_proof(self.lib))
        self.assertIsNone(page.newest_proof(self.d / "none"))
        self.assertIsNone(page.ProofWatcher(self.lib).check())

    def test_watcher_draws_only_after_a_change(self):
        it = self.item("2026-12-0001-a")
        calls = []
        w = page.ProofWatcher(self.lib, render=lambda p: calls.append(p) or [b"png1", b"png2"])
        title, pages, pdf = w.check()
        self.assertEqual((title, pages), ("Proof: 2026-12-0001-a", [b"png1", b"png2"]))
        self.assertTrue(pdf.startswith(b"%PDF-proof"))
        self.assertIsNone(w.check())
        (it / "2026-12-0001-proof.pdf").write_bytes(b"%PDF-proof again, longer")
        self.assertIsNotNone(w.check())
        self.assertEqual(len(calls), 2)

    def test_focus_shows_the_named_item_until_another_proof_changes(self):
        a = self.item("2026-12-0001-a")
        self.item("2026-12-0002-b")
        os.utime(a / "2026-12-0001-proof.pdf", (1, 1))
        w = page.ProofWatcher(self.lib, render=lambda p: [b"png"])
        self.assertEqual(w.check()[0], "Proof: 2026-12-0002-b")
        w.focus("2026-12-0001-a")
        self.assertEqual(w.check()[0], "Proof: 2026-12-0001-a")
        self.assertIsNone(w.check())
        time.sleep(0.02)
        (self.lib / "2026-12-0002-b" / "2026-12-0002-proof.pdf").write_bytes(b"%PDF new")
        self.assertEqual(w.check()[0], "Proof: 2026-12-0002-b")          # a newer proof wins
        self.assertIsNone(w.focus_folder)

    def test_focus_on_an_item_without_proof_shows_the_newest(self):
        self.item("2026-12-0001-a", proof=False)
        self.item("2026-12-0002-b")
        w = page.ProofWatcher(self.lib, render=lambda p: [b"png"])
        w.focus("2026-12-0001-a")
        self.assertEqual(w.check()[0], "Proof: 2026-12-0002-b")

    def test_score_is_shown_until_a_proof_changes(self):
        self.item("2026-12-0001-a")
        score = self.d / "inbox" / "new score.pdf"
        score.parent.mkdir()
        score.write_bytes(b"%PDF-score")
        w = page.ProofWatcher(self.lib, render=lambda p: [b"png"])
        w.show_score(score)
        title, _, pdf = w.check()
        self.assertEqual((title, pdf), ("Score: new score.pdf", b"%PDF-score"))
        score.unlink()                                       # `new` moves the score into the item
        self.assertIsNone(w.check())
        time.sleep(0.02)
        self.item("2026-12-0002-b")                          # the analysis draws the proof
        self.assertEqual(w.check()[0], "Proof: 2026-12-0002-b")
        self.assertIsNone(w.score)

    def test_focus_ends_the_score(self):
        self.item("2026-12-0001-a")
        w = page.ProofWatcher(self.lib, render=lambda p: [b"png"])
        w.show_score(self.d / "missing.pdf")
        w.focus("2026-12-0001-a")
        self.assertEqual(w.check()[0], "Proof: 2026-12-0001-a")

    @unittest.skipIf(pymupdf is None, "needs pymupdf")
    def test_render_gives_one_png_a_page(self):
        p = self.d / "proof.pdf"
        make_pdf(p, pages=3)
        pngs = page.render_pdf(p, dpi=36)
        self.assertEqual(len(pngs), 3)
        self.assertTrue(all(x.startswith(b"\x89PNG") for x in pngs))
        first = page.render_pdf(p, dpi=36, first=2)
        self.assertEqual(first, [*pngs[:2], b""])            # the third picture comes later (ahead.py)

    def test_the_score_and_the_proof_are_drawn_by_their_own_functions(self):
        self.item("2026-12-0001-a")
        score = self.d / "s.pdf"
        score.write_bytes(b"%PDF-score")
        w = page.ProofWatcher(self.lib, render=lambda p: [b"proof"], render_score=lambda p: [b"score", b""])
        w.show_score(score)
        self.assertEqual(w.check()[1], [b"score", b""])
        w.focus("2026-12-0001-a")
        self.assertEqual(w.check()[1], [b"proof"])

    @unittest.skipIf(pymupdf is None, "needs pymupdf")
    def test_clean_pages_hold_no_label(self):
        doc = pymupdf.open()
        pg = doc.new_page(width=200, height=100)
        white = pymupdf.Pixmap(pymupdf.csRGB, pymupdf.IRect(0, 0, 200, 100), False)
        white.clear_with(255)
        pg.insert_image(pg.rect, pixmap=white)
        pg.insert_text((20, 50), "Canto high E5", fontsize=20)
        got = page.clean_pages(doc.tobytes())
        self.assertEqual(len(got), 1)
        self.assertEqual(set(pymupdf.Pixmap(got[0]).samples), {255})
        self.assertNotEqual(set(pg.get_pixmap().samples), {255})          # the proof page has the label


class InputHookTests(Tmp):
    def test_hook_sends_a_changed_proof_before_the_question(self):
        self.item("2026-12-0001-a")
        sent, order = [], []
        w = page.ProofWatcher(self.lib, render=lambda p: [b"png"])
        with mock.patch.object(builtins, "input", side_effect=lambda prompt="": order.append("ask") or "yes"):
            remove = page.install_input_hook(w, lambda *a: (order.append("proof"), sent.append(a)))
            try:
                self.assertEqual(input("q? "), "yes")
                self.assertEqual(input("q? "), "yes")
            finally:
                remove()
            self.assertIsInstance(builtins.input, mock.Mock)          # the hook is gone
        self.assertEqual(order, ["proof", "ask", "ask"])
        self.assertEqual(sent[0][0], "Proof: 2026-12-0001-a")

    def test_a_drawing_failure_does_not_stop_the_question(self):
        self.item("2026-12-0001-a")

        def bad(p):
            raise RuntimeError("no memory")
        w = page.ProofWatcher(self.lib, render=bad)
        with mock.patch.object(builtins, "input", return_value="ok"), \
                mock.patch("sys.stdout", new_callable=io.StringIO) as out:
            remove = page.install_input_hook(w, lambda *a: None)
            try:
                self.assertEqual(input(), "ok")
            finally:
                remove()
        self.assertIn("proof not shown: no memory", out.getvalue())


class ExportImportTests(Tmp):
    def test_export_has_the_folder_at_the_top(self):
        self.item("2026-12-0001-maria")
        z = zipfile.ZipFile(io.BytesIO(page.export_item(self.lib, "2026-12-0001-maria")))
        self.assertEqual(sorted(z.namelist()), [
            "2026-12-0001-maria/2026-12-0001-proof.pdf", "2026-12-0001-maria/2026-12-0001-score.yaml",
            "2026-12-0001-maria/2026-12-0001-source.pdf", "2026-12-0001-maria/parts/Alto.pdf"])

    def test_a_zip_holds_no_list_of_changes_and_opens_without_one(self):
        """P-538 (0.58.0): Save zip leaves out <id>-history.jsonl (the list of changes of the
        choices); the zip opens as before and the piece starts a new list."""
        src = self.item("2026-12-0001-maria")
        (src / "2026-12-0001-history.jsonl").write_text('{"n": 1}\n', encoding="utf-8")
        data = page.export_item(self.lib, "2026-12-0001-maria")
        names = zipfile.ZipFile(io.BytesIO(data)).namelist()
        self.assertNotIn("2026-12-0001-maria/2026-12-0001-history.jsonl", names)
        self.assertIn("2026-12-0001-maria/2026-12-0001-score.yaml", names)
        other = self.d / "other"
        self.assertEqual(page.import_zip(other, data), "2026-12-0001-maria")
        self.assertFalse((other / "2026-12-0001-maria" / "2026-12-0001-history.jsonl").exists())
        self.assertEqual(page.HISTORY_NAME, __import__("partitor.library", fromlist=["x"]).HISTORY_NAME)

    def test_export_refuses_other_names(self):
        for bad in ("inbox", "../x", "2026-12-0009-none"):
            with self.assertRaises(ValueError):
                page.export_item(self.lib, bad)

    def test_round_trip_through_a_zip(self):
        src = self.item("2026-12-0001-maria")
        data = page.export_item(self.lib, "2026-12-0001-maria")
        other = self.d / "other"
        self.assertEqual(page.import_zip(other, data), "2026-12-0001-maria")
        for f in src.rglob("*"):
            if f.is_file():
                self.assertEqual((other / "2026-12-0001-maria" / f.relative_to(src)).read_bytes(), f.read_bytes())

    def test_import_gives_the_warning_for_an_item_of_a_later_partitor(self):
        files = [("2026-12-0005-x/2026-12-0005-score.yaml", b"format: 99\nwritten_by: 99.0.0\ntitle: T\n")]
        self.assertEqual(page.import_files(self.lib, files), "2026-12-0005-x")
        note = page.import_notice(self.lib, "2026-12-0005-x")
        self.assertIn("2026-12-0005 was saved by partitor 99.0.0", note)
        self.assertEqual(note, library.record_notice(self.lib / "2026-12-0005-x"))   # the engine's text
        with mock.patch.object(entry.pack, "LIBRARY", str(self.d)):
            r = json.loads(entry.import_item(
                ["2026-12-0006-y/2026-12-0006-score.yaml"], [b"title: T\n"]))
        self.assertEqual(r["notice"], "")                     # no stamp: an item before 0.38.0
        bad = [("2026-12-0007-z/2026-12-0007-score.yaml", b"title: [\n")]
        self.assertEqual(page.import_files(self.lib, bad), "2026-12-0007-z")
        self.assertEqual(page.import_notice(self.lib, "2026-12-0007-z"), "")     # never a stop

    def test_folder_choice_with_windows_side_files(self):
        files = [("2026-11-0011/2026-11-0011-score.yaml", b"y"),
                 ("2026-11-0011/2026-11-0011-score.yaml:Zone.Identifier", b"z"),
                 ("2026-11-0011/2026-11-0011-proof.pdf", b"p"),
                 ("2026-11-0011/.DS_Store", b"d"), ("2026-11-0011/parts/Thumbs.db", b"t")]
        self.assertEqual(page.import_files(self.lib, files), "2026-11-0011")
        got = sorted(p.name for p in (self.lib / "2026-11-0011").rglob("*") if p.is_file())
        self.assertEqual(got, ["2026-11-0011-proof.pdf", "2026-11-0011-score.yaml"])

    def test_flat_zip_takes_the_id_of_the_score_file(self):
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w") as z:
            z.writestr("2026-12-0003-score.yaml", "y")
            z.writestr("parts/Bass.pdf", "b")
        self.assertEqual(page.import_zip(self.lib, buf.getvalue()), "2026-12-0003-item")
        self.assertTrue((self.lib / "2026-12-0003-item" / "parts" / "Bass.pdf").is_file())

    def test_top_folder_without_an_id_takes_the_id_of_the_score_file(self):
        files = [("My copy/2026-12-0004-score.yaml", b"y")]
        self.assertEqual(page.import_files(self.lib, files), "2026-12-0004-item")

    def test_an_existing_id_stops_the_import_unless_replace(self):
        old = self.item("2026-12-0001-old-name")
        files = [("2026-12-0001-new-name/2026-12-0001-score.yaml", b"new")]
        with self.assertRaises(page.ItemImportError) as cm:
            page.import_files(self.lib, files)
        self.assertTrue(cm.exception.exists)
        self.assertIn("2026-12-0001-old-name", str(cm.exception))
        self.assertTrue(old.is_dir())
        self.assertEqual(page.import_files(self.lib, files, replace=True), "2026-12-0001-new-name")
        self.assertFalse(old.exists())
        self.assertEqual(page.item_folders(self.lib), ["2026-12-0001-new-name"])

    def test_not_an_item(self):
        cases = [[], [("x/notes.txt", b"n")], [("x/score.yaml", b"y")],
                 [("a/2026-12-0001-score.yaml", b"y"), ("b/2026-12-0002-score.yaml", b"y")]]
        for files in cases:
            with self.subTest(files=files), self.assertRaises(page.ItemImportError) as cm:
                page.import_files(self.lib, files)
            self.assertFalse(cm.exception.exists)
        self.assertEqual(page.item_folders(self.lib), [])

    def test_unsafe_names_are_refused(self):
        for rel in ("../2026-12-0001-score.yaml", "/etc/2026-12-0001-score.yaml", "a/../../b"):
            with self.subTest(rel=rel), self.assertRaises(page.ItemImportError):
                page.import_files(self.lib, [(rel, b"y"), ("2026-12-0001-score.yaml", b"y")])

    def test_size_limit(self):
        with mock.patch.object(page, "MAX_IMPORT", 10):
            with self.assertRaises(page.ItemImportError):
                page.import_files(self.lib, [("2026-12-0001-score.yaml", b"y" * 11)])

    def test_a_damaged_or_locked_zip_is_refused_with_its_reason(self):
        """Only the end of the zip was checked: the other errors came out as "Something went wrong"."""
        name = "2026-12-0005-x/2026-12-0005-score.yaml"

        def made(method=zipfile.ZIP_STORED):
            b = io.BytesIO()
            with zipfile.ZipFile(b, "w", method) as z:
                z.writestr(name, "title: T\n" * 30)
            return bytearray(b.getvalue())

        def put(data, local, central, value):              # a field of both headers of the entry
            c = data.find(b"PK\x01\x02")
            data[local:local + 2] = data[c + central:c + central + 2] = value.to_bytes(2, "little")
            return data
        crc = made()
        crc[crc.find(b"title: T")] ^= 1
        packed = made(zipfile.ZIP_DEFLATED)
        packed[30 + len(name):36 + len(name)] = b"\xff" * 6
        for data, words in ((crc, "CRC"), (packed, "decompressing"),
                            (put(made(), 6, 8, 1), "password"), (put(made(), 8, 10, 99), "compression")):
            with self.assertRaises(page.ItemImportError) as cm:
                page.import_zip(self.lib, bytes(data))
            self.assertIn(f"cannot read {name} in the zip: ", str(cm.exception))
            self.assertIn(words, str(cm.exception))
        self.assertEqual(page.item_folders(self.lib), [])
        self.assertEqual(page.import_zip(self.lib, bytes(made())), "2026-12-0005-x")

    def test_not_a_zip(self):
        with self.assertRaises(page.ItemImportError):
            page.import_zip(self.lib, b"not a zip")


class CacheTests(Tmp):
    def cached(self, folder: str, size: int, age: int) -> Path:
        it = self.item(folder)
        (it / "cache").mkdir()
        f = it / "cache" / "p0001-x.pcache"
        f.write_bytes(b"x" * size)
        os.utime(f, (time.time() - age, time.time() - age))
        return it

    def test_the_oldest_cache_goes_first_when_over_the_limit(self):
        old = self.cached("2026-12-0001-a", 600, 100)
        new = self.cached("2026-12-0002-b", 600, 10)
        self.assertEqual(page.prune_cache(self.lib, 2000), [])
        self.assertEqual(page.prune_cache(self.lib, 1000), ["2026-12-0001-a"])
        self.assertFalse((old / "cache").exists())
        self.assertTrue((new / "cache").exists())
        self.assertTrue((old / "parts" / "Alto.pdf").is_file())        # only the cache goes

    def test_a_zip_holds_no_cache_and_brings_none(self):
        self.cached("2026-12-0001-a", 10, 1)
        data = page.export_item(self.lib, "2026-12-0001-a")
        names = zipfile.ZipFile(io.BytesIO(data)).namelist()
        self.assertFalse([n for n in names if "pcache" in n])
        folder = page.import_files(self.d / "other", [("2026-12-0001-a/2026-12-0001-score.yaml", b"title: T\n"),
                                                      ("2026-12-0001-a/cache/p0001-x.pcache", b"x")])
        self.assertFalse((self.d / "other" / folder / "cache").exists())


class PiecesTests(Tmp):
    """item_info and parts_zip: the list and the part PDFs of the musician page (index.html)."""

    def test_item_info_lists_the_pieces_newest_first(self):
        a = self.item("2026-11-0001-a")
        (a / "2026-11-0001-score.yaml").write_text("title: Canzon\ncomposer: G. B. Grillo\n", encoding="utf-8")
        b = self.item("2026-12-0002-b")
        (b / "2026-12-0002-score.yaml").write_text(": : not yaml [\n", encoding="utf-8")
        got = page.item_info(self.lib)
        self.assertEqual([i["folder"] for i in got], ["2026-12-0002-b", "2026-11-0001-a"])
        self.assertEqual(got[1], {"folder": "2026-11-0001-a", "id": "2026-11-0001", "title": "Canzon",
                                  "composer": "G. B. Grillo", "status": "not analysed", "parts": 1,
                                  "large": 0, "analyse": "",
                                  "find": "2026-11-0001-a 2026-11-0001 g. b. grillo  canzon "})
        self.assertEqual(got[0]["status"], "unreadable")                     # the list still shows it
        self.assertEqual(page.item_info(self.lib / "none"), [])

    def test_the_filter_words_match_as_list_words_does(self):
        """G11 (0.53.0): the filter of the page shows a piece when every word is in `find`; that
        gives the same pieces as cli_items.item_matches (`list WORDS`)."""
        from partitor import cli_items
        a = self.item("2026-11-0001-a")
        (a / "2026-11-0001-score.yaml").write_text(
            "id: 2026-11-0001\ntitle: Canzon la Rubina\nsubtitle: a 4\ncomposer: Giovanni Battista Riccio\n"
            "composer_short: Riccio\nparts: [Cornetto, Trombone]\n", encoding="utf-8")
        b = self.item("2026-12-0002-magnificat")
        (b / "2026-12-0002-score.yaml").write_text("title: Magnificat\ncomposer: Schein\n", encoding="utf-8")
        info = page.item_info(self.lib)
        for words in ("rubina", "RICCIO trombone", "a 4", "0001", "magnificat", "schein canzon", "cornetto",
                      "2026-12", "x", ""):
            with self.subTest(words=words):
                page_hits = {i["folder"] for i in info if all(w in i["find"] for w in words.lower().split())}
                cli_hits = {d.name for d in (a, b) if cli_items.item_matches(d, words)}
                self.assertEqual(page_hits, cli_hits)

    def test_item_info_says_the_time_of_the_analysis_a_build_needs(self):
        a = self.item("2026-11-0001-a")
        (a / "2026-11-0001-score.yaml").write_text(
            "title: T\npages: 1-2\nsha256: " + "a" * 64 + "\ndpi: 400\nsystems: [{id: p1.s1}]\n", encoding="utf-8")
        self.assertEqual(page.item_info(self.lib)[0]["analyse"],
                         "2 of 2 page(s) to analyse (no time measured yet on this computer)")
        (a / "cache").mkdir()
        (a / "cache" / "timing.json").write_text('{"1": 90.0}', encoding="utf-8")
        self.assertIn("2 of 2 page(s) to analyse", page.item_info(self.lib)[0]["analyse"])
        self.assertIn("minute(s) on this computer", page.item_info(self.lib)[0]["analyse"])

    def test_item_info_counts_the_large_print_copies_apart(self):
        """UX diagnostic C7: 8 parts with large copies showed as "16 part file(s)"."""
        from partitor.render import LARGE, large_path
        a = self.item("2026-12-0001-a")
        for paper in LARGE:                                   # the names that render gives them
            large_path(a / "parts" / "Alto.pdf", paper).write_bytes(b"%PDF-large")
        got = page.item_info(self.lib)[0]
        self.assertEqual((got["parts"], got["large"]), (1 + len(LARGE), len(LARGE)))

    def test_parts_zip_holds_the_part_pdfs_flat(self):
        import zipfile
        a = self.item("2026-12-0001-a")
        (a / "parts" / "Basso.pdf").write_bytes(b"%PDF-basso")
        (a / "parts" / "note.txt").write_bytes(b"x")
        with zipfile.ZipFile(io.BytesIO(page.parts_zip(self.lib, a.name))) as z:
            self.assertEqual(sorted(z.namelist()), ["Alto.pdf", "Basso.pdf"])
            self.assertEqual(z.read("Basso.pdf"), b"%PDF-basso")

    def test_parts_zip_refuses_an_item_without_parts_or_a_bad_name(self):
        a = self.item("2026-12-0001-a")
        for f in (a / "parts").iterdir():
            f.unlink()
        for folder in (a.name, "../x", "not-an-item"):
            with self.assertRaises(ValueError):
                page.parts_zip(self.lib, folder)


@unittest.skipIf(pymupdf is None, "PyMuPDF is not installed")
class PartViewTests(Tmp):
    """UX5: the part viewer reads the built PDFs and the marks that the build reported."""
    FOLDER = "2026-12-0001-piece"

    def setUp(self):
        super().setUp()
        it = self.lib / self.FOLDER
        (it / "parts").mkdir(parents=True)
        (it / "parts.new").mkdir()
        rows = []
        for n, (name, pages) in enumerate((("Canto", 3), ("Basso", 1)), 1):
            f = f"{n:02d}-{name}.pdf"
            make_pdf(it / "parts.new" / f, pages)
            rows.append(f"  - {{part: {name}, pages: {pages}, staff_mm: 7.0, gap: 9.0, file: {f}}}\n")
        (it / "2026-12-0001-score.yaml").write_text(
            "title: T\nbuilt:\n  date: x\n  parts:\n" + "".join(rows), encoding="utf-8")
        self.it = it
        turns = [{"pdf_page": 1, "bar": 24, "rest": 0, "resting": False, "movement": False},
                 {"pdf_page": 2, "bar": 57, "rest": 6, "resting": True, "movement": False}]
        marks = [{"kind": "rest", "page": 1, "box": [.2, .3, .3, .35], "text": "6 bars rest"},
                 {"kind": "cue", "page": 0, "box": [.1, .1, .4, .2], "text": "Cue: Basso"}]
        page.save_marks(it / "parts.new" / "01-Canto.pdf", marks, turns)
        for f in (it / "parts.new").iterdir():
            f.rename(it / "parts" / f.name)

    def view(self, part=0, pg=0, width=240):
        return page.part_view(self.lib, self.FOLDER, part, pg, width)

    def test_page_1_of_each_part_renders(self):
        for i, name in enumerate(("Canto", "Basso")):
            info, png = self.view(i)
            self.assertEqual((info["parts"], info["part"], info["page"]), (["Canto", "Basso"], i, 0))
            self.assertTrue(png.startswith(page.PNG_MAGIC))
            self.assertEqual(pymupdf.Pixmap(png).width, 240)

    def test_the_marks_of_a_page_come_from_the_build(self):
        info, _ = self.view(0, 0)
        self.assertEqual(info["pages"], 3)
        self.assertEqual([(m["kind"], m["text"], m.get("bad", False)) for m in info["marks"]],
                         [("cue", "Cue: Basso", False), ("turn", "Page turn after bar 24, while the part plays", True)])
        info, _ = self.view(0, 1)
        self.assertEqual([(m["kind"], m["text"], m.get("bad", False)) for m in info["marks"]],
                         [("rest", "6 bars rest", False), ("turn", "Page turn after bar 57, in a rest", False)])
        self.assertEqual(self.view(0, 2)[0]["marks"], [])
        self.assertTrue(info["known"])

    def test_a_part_without_marks_or_with_another_file_shows_no_marks(self):
        self.assertFalse(self.view(1)[0]["known"])
        make_pdf(self.it / "parts" / "01-Canto.pdf", 2)                 # built again elsewhere
        info, _ = self.view(0, 0)
        self.assertEqual((info["known"], info["marks"]), (False, []))

    def test_numbers_out_of_range_give_the_nearest_page_and_part(self):
        info, _ = self.view(9, 99)
        self.assertEqual((info["part"], info["page"]), (1, 0))
        self.assertLessEqual(pymupdf.Pixmap(self.view(0, 0, 999999)[1]).width, page.VIEW_MAX_PX)

    def test_no_parts_is_an_error_in_words(self):
        for f in (self.it / "parts").glob("*.pdf"):
            f.unlink()
        with self.assertRaisesRegex(ValueError, "build first"):
            self.view()
        with self.assertRaises(ValueError):
            page.part_view(self.lib, "../x", 0, 0, 100)

    def test_the_entry_saves_the_marks_of_a_build_and_answers_the_page(self):
        pdf = self.it / "parts" / "02-Basso.pdf"
        with mock.patch.object(entry, "_watcher", None):
            entry._on_event("part_marks", {"pdf": str(pdf), "turns": [],
                                           "marks": [{"kind": "rest", "page": 0, "box": [0, 0, 1, 1], "text": "2 bars rest"}]})
        with mock.patch.object(entry, "_library", lambda: self.lib):
            info = json.loads(entry.part_view(json.dumps({"folder": self.FOLDER, "part": 1, "page": 0, "width": 200})))
            self.assertEqual([m["text"] for m in info["marks"]], ["2 bars rest"])
            self.assertTrue(entry.part_png().startswith(page.PNG_MAGIC))
            bad = json.loads(entry.part_view(json.dumps({"folder": "nope", "part": 0, "page": 0, "width": 200})))
            self.assertIn("error", bad)


@unittest.skipIf(pymupdf is None, "PyMuPDF is not installed")
class PartViewRebuildTests(Tmp):
    """UX5: a part built elsewhere (Linux, or before the marks were kept) has no view/ file: the viewer
    draws its saved systems again and keeps the marks, which equal those of the build itself."""
    FOLDER = "2026-12-0002-piece"

    def strips(self, n=3, h=120):
        import numpy as np
        from partitor import strips as st
        if h >= 300:                      # tall systems: a long stretch with no rest needs fold-outs
            img = np.zeros((h, 400), bool)
            out = [st.Strip(img.copy(), 0, 100, 180, 10.0, np.zeros_like(img), bar_nums=[4 * i + 1, 4 * i + 4],
                            bar_no=4 * i + 1) for i in range(n)]
        else:
            img = np.zeros((h, 600), bool)
            for k in range(5):
                img[60 + 10 * k, :] = True
            out = [st.Strip(img.copy(), 0, 60, 100, 10.0, np.zeros_like(img)) for _ in range(n)]
        out[1].rest_label = (300.0, "12")
        out[2].cue_boxes = [(100, 10, 250, 50)]
        out[2].cue_labels = [(100.0, 20.0, 9.0, "Alto")]
        return out

    def built(self, n=3, h=120, **extra):
        """A built item: the part file and its saved systems, as the build writes them; the marks
        that the build itself reported are returned."""
        from partitor import config, console, lines, render
        it = self.lib / self.FOLDER
        for sub in ("parts", "lines"):
            (it / sub).mkdir(parents=True, exist_ok=True)
        opts = {**config.LAYOUT_DEFAULTS, "scale": 1.0, "gap": 6.0, "logo": "off", **extra}
        meta, got = {"title": "T"}, []
        pdf = it / "parts" / "01-Canto.pdf"
        with mock.patch.dict(console._UI, {"event": lambda k, d: got.append(d) if k == "part_marks" else None}):
            pages = render.render_part("Canto", self.strips(n, h), meta, 400, opts, pdf)
        lines.save_lines(lines.lines_path(it / "lines", "Canto"), "Canto", 400, meta, opts, self.strips(n, h))
        (it / "2026-12-0002-score.yaml").write_text(
            "title: T\nbuilt:\n  date: x\n  parts:\n"
            f"  - {{part: Canto, pages: {pages}, staff_mm: 7.0, gap: 6.0, file: 01-Canto.pdf}}\n", encoding="utf-8")
        return it, got[0]

    def test_the_marks_are_the_marks_of_the_build(self):
        _, built = self.built()
        self.assertGreaterEqual(len(built["marks"]), 2)
        info, _ = page.part_view(self.lib, self.FOLDER, 0, 0, 300)
        self.assertTrue(info["known"])
        self.assertEqual([m for m in info["marks"] if m["kind"] != "turn"], [m for m in built["marks"] if m["page"] == 0])
        saved = json.loads((self.lib / self.FOLDER / "view" / "01-Canto.json").read_text(encoding="utf-8"))
        self.assertEqual((saved["marks"], saved["turns"]), (built["marks"], built["turns"]))

    def test_the_marks_of_a_part_with_fold_outs_equal_the_build_too(self):
        from partitor import render
        it, built = self.built(56, 300, foldouts="on", paper="letter", turns="rest", margin_side=8.0, binding=12.7)
        self.assertTrue((it / "parts" / "01-Canto-foldout-sheets.pdf").is_file())
        self.assertTrue(built["marks"])
        self.assertTrue(page.rebuild_marks(it, it / "parts" / "01-Canto.pdf", "Canto"))
        saved = json.loads((it / "view" / "01-Canto.json").read_text(encoding="utf-8"))
        self.assertEqual(saved["marks"], built["marks"])
        self.assertEqual(render._MARKS, [])

    def test_no_saved_systems_or_another_file_keeps_the_note(self):
        it, _ = self.built()
        for f in (it / "lines").iterdir():
            f.unlink()
        self.assertFalse(page.part_view(self.lib, self.FOLDER, 0, 0, 300)[0]["known"])
        self.assertFalse((it / "view").exists())

    def test_systems_of_another_page_count_give_no_marks(self):
        from partitor import lines
        it, _ = self.built()
        pl = lines.load_lines(lines.lines_path(it / "lines", "Canto"))
        lines.save_lines(lines.lines_path(it / "lines", "Canto"), "Canto", 400, pl["meta"], pl["opts"],
                         self.strips(40))
        self.assertFalse(page.part_view(self.lib, self.FOLDER, 0, 0, 300)[0]["known"])


class PartViewerPageTests(unittest.TestCase):
    """The viewer of the musician page: its functions run in Node with a small DOM."""
    html = (ROOT / "platforms" / "browser" / "web" / "index.html").read_text(encoding="utf-8")

    def test_the_worker_answers_a_viewer_request_while_the_question_waits(self):
        w = (ROOT / "platforms" / "browser" / "web" / "worker.js").read_text(encoding="utf-8")
        f = w[w.index("function waitAnswer(msg)"):w.index("self.partitorAsk =")]
        self.assertIn('text.startsWith("\\u0000")', f)
        self.assertIn("partView(", f)

    def test_the_menu_has_the_way_to_the_viewer(self):
        f = self.html[self.html.index("function builtList(q)"):self.html.index("// Resume after a reload: the command")]
        self.assertIn('button("See the parts", () => openViewer(q))', f)

    @unittest.skipUnless(shutil.which("node"), "node is not installed")
    def test_the_problems_of_a_mark(self):
        start = self.html.index("function viewerProblems(")
        code = self.html[start:self.html.index("\n}\n", start) + 3] + r"""
const q = {data: {problems: [{id: "turn.playing:Canto", kind: "turn.playing", place: {part: "Canto"}},
  {id: "part.tacet:Basso:2", kind: "part.tacet", place: {part: "Basso"}}, {id: "x", kind: "bars.count", place: {}}]}};
console.log(JSON.stringify([viewerProblems(q, "Canto").map(p => p.id), viewerProblems(q, "Basso").map(p => p.id), viewerProblems(q, "Alto")]));
"""
        r = subprocess.run(["node", "-"], input=code, capture_output=True, text=True, timeout=60)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(json.loads(r.stdout), [["turn.playing:Canto"], ["part.tacet:Basso:2"], []])


class MusicianPageStyleTests(unittest.TestCase):
    """The style block of the musician page (web/index.html) after 0.47.0: the type and colours of
    partitor.ca. The fonts come from the page's own origin (COEP), the colours are tokens of :root,
    and the text has three sizes."""

    @classmethod
    def setUpClass(cls):
        cls.html = (ROOT / "platforms" / "browser" / "web" / "index.html").read_text(encoding="utf-8")
        css = cls.html[cls.html.index("<style>") + 7:cls.html.index("</style>")]
        cls.css = re.sub(r"/\*.*?\*/", "", css, flags=re.S)                   # no comments
        cls.root = re.search(r":root\s*\{[^}]*\}", cls.css).group(0)
        cls.rest = cls.css.replace(cls.root, "")
        spec = importlib.util.spec_from_file_location("partitor_build_browser_style",
                                                      ROOT / "platforms" / "browser" / "build-browser.py")
        bb = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(bb)
        cls.font_files = bb.FONT_FILES

    def test_each_font_face_names_a_bundled_file_of_the_same_origin(self):
        faces = re.findall(r"@font-face\s*\{([^}]*)\}", self.css)
        self.assertEqual(len(faces), 5)
        urls = [u.strip("'\"") for f in faces for u in re.findall(r"url\(([^)]+)\)", f)]
        self.assertEqual(sorted(urls), sorted(n for n in self.font_files if n.endswith(".woff2")))
        self.assertTrue(all("font-display: swap" in f for f in faces))
        self.assertNotRegex(self.css, r"url\(\s*['\"]?(https?:)?//")
        for family in ('"EB Garamond"', '"Atkinson Hyperlegible"', '"JetBrains Mono"'):
            self.assertIn(family, self.root)
        self.assertNotIn("system-ui, ", self.rest)                             # the body takes --body

    def test_no_colour_literal_outside_root(self):
        lits = re.findall(r"#[0-9a-fA-F]{3,8}\b|\brgba?\(|\bhsla?\(", self.rest)
        self.assertEqual(lits, [])
        for token in ("--paper: #f7f8f6", "--ink: #1d2427", "--accent: #23566e", "--warn: #8a4b00",
                      "--field-line: #6b777c", "color-scheme: light"):
            self.assertIn(token, self.root)

    def test_each_token_of_root_has_a_use(self):
        defined = set(re.findall(r"(--[a-z0-9-]+)\s*:", self.root))
        used = set(re.findall(r"var\(\s*(--[a-z0-9-]+)", self.css))
        self.assertGreater(len(defined), 10)
        self.assertEqual(sorted(defined - used), [])                           # 0.47.2: --sp-4 removed

    def test_web_help_names_the_coloured_default_answer(self):
        # From 0.47.0 the default answer of a question has a fill in the accent colour, not a frame.
        text = json.dumps(json.loads((ROOT / "lib" / "partitor" / "help.json").read_text(encoding="utf-8")))
        self.assertNotIn("framed answer", text)
        self.assertIn("A question without a coloured answer means the count proves neither", text)
        self.assertIn("#qch button.def", self.css)

    def test_three_font_sizes_only(self):
        fs = dict(re.findall(r"(--fs-[a-z]+)\s*:\s*([0-9.]+)rem", self.root))
        self.assertEqual(fs, {"--fs-small": "0.875", "--fs-text": "1.0625", "--fs-display": "1.3125"})
        self.assertEqual(len(re.findall(r"--fs-[a-z-]*\s*:", self.root)), 3)          # no fourth size
        self.assertGreaterEqual(min(map(float, fs.values())), 0.875)
        self.assertNotRegex(self.css, r"--fs\s*:")                                   # the old --fs is gone
        allowed = ("var(--fs-small)", "var(--fs-text)", "var(--fs-display)", "inherit", "0.9em")
        bad = [v.strip() for v in re.findall(r"font-size:\s*([^;}]+)", self.rest) if v.strip() not in allowed]
        bad += [v.strip() for v in re.findall(r"(?<![-\w])font:\s*([^;}]+)", self.rest)
                if v.strip() != "inherit" and not re.search(r"var\(--fs-(small|text|display)\)(/|\s|$)", v)]
        self.assertEqual(bad, [])

    def test_one_control_height_and_a_default_choice_that_is_not_a_focus_ring(self):
        # one control height; the one exception: the buttons of the note pictures (AMB-PICK,
        # an operator decision of 2026-12-12: 44 px or higher)
        self.assertEqual(self.css.count("min-height: 44px"), 1)
        self.assertIn(".pick button { min-height: 44px; }", self.css)
        rules = [body for sel, body in re.findall(r"([^{}]*)\{([^{}]*)\}", self.css) if "button.def" in sel]
        self.assertTrue(rules)
        for body in rules:                                  # no own frame (V2): a colour only, not a width
            self.assertNotRegex(body, r"border(-width)?\s*:")
        self.assertIn(":focus-visible { outline: var(--bw-2) solid var(--accent); outline-offset: 2px; }", self.css)
        # the default choice is the main action only alone; #ok (primary) stays in #q, hidden at a choice
        self.assertIn("#q:not(:has(button.primary:not([hidden], [hidden] *))) #qch button.def {", self.css)
        self.assertIn('<button class="primary" id="ok">OK</button>', self.html)

    def test_the_markup_that_the_style_block_needs(self):
        js = self.html[self.html.index("<script>"):]
        rows = js[js.index("function partRows"):js.index("function namesForm")]
        self.assertIn("function partRows(d, extra, cls, cols = 3) {", rows)
        self.assertIn('g.className = "rows" + (cls ? " " + cls : "");', rows)
        names = js[js.index("function namesForm"):js.index("function groupsForm")]
        self.assertIn('return [t, cl, join, ...(keep ? [keep] : [])]; }, "names", 2));', names)
        self.assertIn(".rows.names { grid-template-columns: fit-content(15rem) minmax(8rem, 1fr) max-content; }",
                      self.css)
        self.assertNotIn('class="note"', self.html)
        self.assertNotRegex(self.css, r"\.note\b")
        self.assertIn('<p class="lede">Your scores stay on this computer', self.html)
        self.assertEqual(self.html.count('<p class="meta">No piece yet.</p>'), 2)
        self.assertIn('<p class="meta">Build parts: ${esc(it.analyse)}.</p>', self.html)


class MusicianPageScriptTests(unittest.TestCase):
    """The script of the musician page after 0.47.1: one main action on a screen, the dialog about
    the proof over the proof column, a red rule for an error or a stop, progress on the first step."""

    @classmethod
    def setUpClass(cls):
        html = (ROOT / "platforms" / "browser" / "web" / "index.html").read_text(encoding="utf-8")
        cls.js = html[html.index('<script>\n"use strict";'):]

    def part(self, start, end):
        return self.js[self.js.index(start):self.js.index(end)]

    def test_one_button_of_the_first_card_is_the_main_action(self):
        f = self.part("function showList(items)", "function openItem(it)")
        self.assertIn("items.map((it, i) => {", f)
        self.assertIn('const main = i ? "" : it.status === "ready to build" || it.status === "changes not built" ? "build"', f)
        self.assertIn(': it.status === "built" && it.parts ? "download" : "continue";', f)
        self.assertIn('add("Continue", () => openItem(it), main === "continue");', f)
        self.assertIn('main === "build");', f)
        self.assertIn('"Making the zip of the parts…"), main === "download");', f)
        self.assertNotIn('it.status !== "built");', f)                       # no primary on each card

    def test_new_score_is_the_main_action_only_when_the_list_is_empty(self):
        f = self.part("function showList(items)", "function openItem(it)")
        toggle = '$("f").parentElement.classList.toggle("primary", !items.length);'
        self.assertIn(toggle, f)
        self.assertLess(f.index(toggle), f.index("if (!items.length)"))       # also for the empty list

    def test_after_a_build_download_parts_is_the_main_action_not_the_fix(self):
        f = self.part("function problemPanel(q)", "let resume = null")
        self.assertIn("!f.keep && f === fixes[0] && !(afterBuild && built)", f)

    def test_build_the_parts_is_the_main_action_of_a_piece_that_is_ready(self):
        """S-16: the default of item.menu is the empty answer (Back to your pieces), and it was the
        filled button also when the piece waited for a build."""
        ready = self.part("const readyToBuild", "function problemPanel(q)")
        self.assertIn('!q.data.problems.some(p => p.severity === "blocks")', ready)
        self.assertIn('(q.data.steps || []).some(s => s.id === "build" && s.open)', ready)
        self.assertIn('b.classList.toggle("def", b.dataset.v === "r");', self.js)
        f = self.part("function problemPanel(q)", "let resume = null")
        self.assertIn("!(afterBuild && built) && !readyToBuild(q)", f)

    @unittest.skipUnless(shutil.which("node"), "node is not installed")
    def test_the_step_bar_says_each_state_and_opens_the_first_open_problem(self):
        """UX4: the functions of the page run in Node, with the parts of the page they call."""
        code = self.part("// The job as steps", "// A field of a part in focus") + r"""
let probAt = 0, probLater = new Set(["b2"]), sent = [], shown = 0, viewed = 0;
const sendAnswer = (...a) => sent.push(a), showQuestion = () => { shown++; }, openViewer = () => { viewed++; };
const problemCards = l => l.map(p => ({p, list: [p]}));
const made = [];
const el = (t, text) => ({t, text, append() {}, setAttribute() {}});
const button = (text, fn) => { const b = {text, onclick: fn, setAttribute() {}}; made.push(b); return b; };
const q = {data: {problems: [{id: "a1", kind: "parts.name"}, {id: "b1", kind: "clef.odd"}, {id: "b2", kind: "bars.count"}],
  steps: [{id: "score", label: "Score", key: "t", kinds: [], open: 0, state: "done"},
          {id: "bars", label: "Bars", key: "b", kinds: ["bars.count"], open: 1, state: "open"},
          {id: "build", label: "Build", key: "r", kinds: [], open: 1, state: "not yet"},
          {id: "check", label: "Check the parts", key: "", kinds: ["turn.playing"], open: 0, state: "not yet"}]}};
stepBar(q);
const out = {labels: made.map(b => b.text), disabled: made.map(b => !!b.disabled)};
made[1].onclick(); out.at = probAt; out.later = [...probLater]; out.shown = shown; out.sentAfterProblem = sent.length;
made[0].onclick(); made[2].onclick(); out.sent = sent;
q.data.steps[3].state = "done"; made.length = 0; stepBar(q); made[3].onclick(); out.viewed = viewed;
console.log(JSON.stringify(out));
"""
        r = subprocess.run(["node", "-"], input=code, capture_output=True, text=True, timeout=60)
        self.assertEqual(r.returncode, 0, r.stderr)
        out = json.loads(r.stdout)
        self.assertEqual(out["labels"], ["Score ✓", "Bars: 1 open", "Build: not yet", "Check the parts: not yet"])
        self.assertEqual(out["disabled"], [False, False, False, True])
        self.assertEqual((out["at"], out["later"], out["shown"], out["sentAfterProblem"]), (2, [], 1, 0))
        self.assertEqual(out["sent"], [["item.menu", "choice", "t"], ["item.menu", "choice", "r"]])
        self.assertEqual(out["viewed"], 1)

    def test_a_question_about_the_proof_stands_over_the_proof(self):
        self.assertIn('p.classList.toggle("onproof", true);', self.part("function propose(", "let markFocus"))
        self.assertIn('p.classList.toggle("onproof", !!onproof);', self.part("function ask2(text, choices, onproof)", "function barSpots"))
        self.assertIn('["Close", () => setMarks(barSpots(d))]], true);', self.part("function checkBarline(", "function ask2("))
        self.assertIn('["Not now", () => remember(null)]], false);', self.part("function offerResume(", "function start("))

    def test_an_error_or_a_stop_has_the_red_rule_and_work_ends_it(self):
        add = '$("status").classList.add("stop");'
        for text in ("This browser is too old for partitor.", "This page cannot start here"):
            at = self.js.index(text)
            self.assertIn(add, self.js[at:self.js.index("throw new Error", at)], text)
        self.assertIn('working(false, "Something went wrong: " + d.error);\n    ' + add, self.js)
        done = self.part("  if (d.done) {", "if (d.done.rc && d.done.rc !== STOPPED && !d.importError && !d.logoError)")
        self.assertIn("if (d.done.rc || stopped) " + add, done)
        self.assertLess(done.index("working(false, d.done.rc"), done.index("if (d.done.rc || stopped) " + add))
        self.assertIn('$("status").classList.remove("stop");', self.part("function working(on, text)", "working(true);"))

    def test_the_progress_bar_shows_half_of_the_step_that_runs(self):
        self.assertIn(": data.step - 0.5; pg.hidden = false;", self.js)
        self.assertNotIn("data.step - 1;", self.js)

    def test_the_progress_bar_does_not_go_back_for_a_page_from_the_saved_analysis(self):
        """The two workers count the pages up; the page loop then reads each page again (saved)."""
        self.assertIn("pg.value = data.saved && !pg.hidden ? Math.max(pg.value, data.step - 0.5) : data.step - 0.5;", self.js)
        self.assertLess(self.js.index("pg.max = data.steps;"), self.js.index("pg.value = data.saved"))


class SplitLineTests(unittest.TestCase):
    def test_split(self):
        self.assertEqual(page.split_line("rebuild 2026-12-0001"), ["rebuild", "2026-12-0001"])
        self.assertEqual(page.split_line("partitor set 1 'title=A B'"), ["set", "1", "title=A B"])
        self.assertEqual(page.split_line("   "), [])

    def test_bad_quote(self):
        with self.assertRaises(ValueError):
            page.split_line("set 1 'title=A")


class EntryPageTests(Tmp):
    """entry.py functions of the page, with the library in a temporary folder."""

    def setUp(self):
        super().setUp()
        for name, value in (("_watcher", None), ("_post", None)):
            p = mock.patch.object(entry, name, value)
            p.start()
            self.addCleanup(p.stop)
        for name, value in (("LIBRARY", str(self.d)), ("BEFORE_ASK", []), ("ON_EVENT", [])):
            p = mock.patch.object(entry.pack, name, value)
            p.start()
            self.addCleanup(p.stop)
        self.addCleanup(hooks.uninstall)
        real_input = builtins.input
        self.addCleanup(setattr, builtins, "input", real_input)
        self.sent = []
        entry.setup_page(lambda *a: self.sent.append(a))
        entry._watcher.render = lambda p: [b"png"]

    def test_after_command_lists_items_and_sends_the_proof_once(self):
        self.item("2026-12-0001-a")
        for _ in range(2):
            got = json.loads(entry.after_command())
            self.assertEqual(got["items"], ["2026-12-0001-a"])
            self.assertEqual([i["folder"] for i in got["info"]], ["2026-12-0001-a"])
        self.assertEqual([s[0] for s in self.sent], ["Proof: 2026-12-0001-a"])

    def test_the_start_without_the_packages_leaves_the_newest_proof_to_show(self):
        """The start looked for a proof before PyMuPDF was there: the newest one counted as shown,
        and Show proof of that piece sent nothing."""
        a = self.item("2026-12-0001-a")
        for _ in range(2):                                             # the start, then a light command (Save zip)
            self.assertEqual(json.loads(entry.after_command(False))["items"], [a.name])
        self.assertEqual(self.sent, [])
        entry.focus_item(a.name)                                       # Show proof, the packages are loaded
        entry.after_command(True)
        self.assertEqual([s[0] for s in self.sent], [f"Proof: {a.name}"])

    def test_run_line(self):
        with mock.patch.object(entry, "run", return_value=0) as run:
            self.assertEqual(entry.run_line("partitor rebuild 0001"), 0)
        run.assert_called_once_with("rebuild", "0001")
        with mock.patch("sys.stdout", new_callable=io.StringIO) as out:
            self.assertEqual(entry.run_line(""), 2)
            self.assertEqual(entry.run_line("set 1 'x"), 2)
        self.assertIn("no command", out.getvalue())

    def test_the_item_menu_event_shows_that_items_proof_before_the_question(self):
        a = self.item("2026-12-0001-a")
        self.item("2026-12-0002-b")
        os.utime(next(a.glob("*proof.pdf")), (1, 1))                 # a: the older proof
        self.assertEqual(len(entry.pack.BEFORE_ASK), 1)
        self.assertEqual(len(entry.pack.ON_EVENT), 1)
        for fn in entry.pack.ON_EVENT:
            fn("item", {"folder": a.name, "id": "2026-12-0001"})       # menu opened item a
        for fn in entry.pack.BEFORE_ASK:
            fn(None)                                                   # the menu asks its key
        self.assertEqual([x[0] for x in self.sent], [f"Proof: {a.name}"])
        for fn in entry.pack.ON_EVENT:
            fn("item", {"folder": a.name, "id": "2026-12-0001"})       # drawn again: no second send
            fn("analysis", {"page": 1, "step": 1, "steps": 1})
        for fn in entry.pack.BEFORE_ASK:
            fn(None)
        self.assertEqual(len(self.sent), 1)

    def test_a_command_that_names_an_item_shows_its_proof(self):
        a = self.item(f"{time.localtime().tm_year}-12-0001-a")
        self.item(f"{time.localtime().tm_year}-12-0002-b")
        os.utime(next(a.glob("*proof.pdf")), (1, 1))
        with mock.patch.object(entry, "run", return_value=0):
            entry.run_line(f"build {a.name[:12]}")
        self.assertEqual(self.sent[-1][0], f"Proof: {a.name}")

    def test_new_from_inbox_finds_the_number_of_the_file(self):
        inbox = self.d / "inbox"
        inbox.mkdir()
        for n in ("b.pdf", "a10.pdf", "a9.pdf"):
            (inbox / n).write_bytes(b"%PDF")
        with mock.patch.object(entry, "run", return_value=0) as run:
            self.assertEqual(entry.new_from_inbox("a10.pdf"), 0)
        run.assert_called_once_with("new", "2")                   # natural order: a9, a10, b
        self.assertEqual(entry._watcher.score, inbox / "a10.pdf")  # the page shows the score
        with mock.patch("sys.stdout", new_callable=io.StringIO):
            self.assertEqual(entry.new_from_inbox("none.pdf"), 2)

    def test_import_and_export(self):
        self.item("2026-12-0001-a")
        data = entry.export_item("2026-12-0001-a")
        shutil.rmtree(self.lib / "2026-12-0001-a")
        r = json.loads(entry.import_item(["2026-12-0001-a.zip"], [data]))
        self.assertEqual(r, {"folder": "2026-12-0001-a", "notice": ""})
        r = json.loads(entry.import_item(["2026-12-0001-a.zip"], [data]))
        self.assertTrue(r["exists"])
        r = json.loads(entry.import_item(["2026-12-0001-a.zip"], [data], True))
        self.assertEqual(r, {"folder": "2026-12-0001-a", "notice": ""})
        r = json.loads(entry.import_item(["x/2026-12-0002-score.yaml"], [b"y"]))
        self.assertEqual(r, {"folder": "2026-12-0002-item", "notice": ""})

    def test_focus_item(self):
        a = self.item("2026-12-0001-a")
        self.item("2026-12-0002-b")
        os.utime(next(a.glob("*proof.pdf")), (1, 1))
        entry.focus_item("2026-12-0001-a")
        entry.after_command()
        self.assertEqual(self.sent[-1][0], "Proof: 2026-12-0001-a")

    def test_bytes_of_a_js_array(self):
        class Js:
            def to_bytes(self):
                return memoryview(b"abc")
        self.assertEqual(entry._bytes(Js()), b"abc")
        self.assertEqual(entry._bytes(bytearray(b"x")), b"x")



class NewPartPageTests(unittest.TestCase):
    """0.48.0: New part… in the system form, the name question, the fix of system.parts."""

    @classmethod
    def setUpClass(cls):
        cls.html = (ROOT / "platforms" / "browser" / "web" / "index.html").read_text(encoding="utf-8")
        js = cls.html[cls.html.index("<script>\n"):]
        cls.form = js[js.index("function systemForm"):js.index("function barForms")]

    def test_each_staff_list_offers_a_new_part_after_the_parts(self):
        self.assertIn('["n", "New part…"], ["0", "leave this staff out"]]', self.form)
        self.assertIn('isNew.has(p.name) ? "new part" : clefName(p.clef)', self.form)

    def test_add_the_part_chains_the_name_and_is_not_the_main_action(self):
        self.assertIn('button("Add the part", () =>', self.form)
        add = self.form[self.form.index('button("Add the part"'):self.form.index('const cancel')]
        self.assertNotIn(", true)", add)                       # not primary
        self.assertIn('then({key: "parts.new_name", form: "name", answer: n, ok: q => !(q.data && q.data.error)});', add)
        self.assertIn('pendingPicks = {system: d.system, picks: picks.map(s => s.value), staff, name: n};', add)
        self.assertIn("pendingPicks && pendingPicks.system === d.system", self.form)
        self.assertIn('use.disabled = picks.some(s => !s.value || s.value === "n")', self.form)

    def test_the_rows_name_the_staves_in_words_and_say_a_stale_part(self):
        self.assertIn('"Twelfth staff"]', self.html)
        self.assertIn("`: was ${st.was}, not a part now`", self.form)
        self.assertIn("To print two staves as one part (for example an organ), choose the same part for both.", self.form)

    def test_the_name_question_has_words_and_shows_the_error(self):
        self.assertIn('"parts.new_name": "Name of the new part"', self.html)
        self.assertIn('if (q && q.key === "parts.new_name" && q.data && q.data.error) $("qnotes").append(el("li", q.data.error));',
                      self.html)

    def test_the_fix_of_a_system_passes_the_names_form(self):
        self.assertIn('if (f.in === "parts.staff_numbers")             // menu p: Enter passes the names, then the systems are asked\n'
                      '    then({key: "parts.names", answer: ""});', self.html)


class ActionsPageTests(unittest.TestCase):
    """0.49.0: every CLI action of the score process on the musician page (P1 to P6, P8)."""

    @classmethod
    def setUpClass(cls):
        cls.html = (ROOT / "platforms" / "browser" / "web" / "index.html").read_text(encoding="utf-8")
        cls.js = cls.html[cls.html.index("<script>\n"):]

    def part(self, start, end):
        return self.js[self.js.index(start):self.js.index(end)]

    def test_p1_the_page_turn_options_of_a_part(self):
        plan = self.part("function planForm", "const shq")
        self.assertIn('sendAnswer("plan.option", "number", String(o.n))', plan)
        self.assertIn("if (o.ok && !o.now && !trial)", plan)                  # not possible: its note, no button
        self.assertIn('" (as built now)"', plan)
        self.assertIn('"plan.option": [d => `Page turns of ${d.part}`, planForm]', self.js)
        fix = self.part("function fixProblem", "// Problems of one kind")
        self.assertIn('p.kind === "turn.playing" && p.place && outputNumber(q, p.place.part)', fix)
        self.assertIn("() => fixProblem(f, q, p),", self.js)

    def test_p2_some_parts_under_all_commands(self):
        self.assertIn('someParts(q, "Build some parts…", "r", "Build these parts", all)', self.js)
        some = self.part("function someParts", "// The parts of the last build")
        self.assertIn("(q.data.outputs || []).filter(o => o.extracted)", some)
        self.assertIn('say.textContent = "Tick a part."', some)

    def test_p3_the_history_fold(self):
        h = self.part("function historyFold", "// Some parts")
        self.assertIn("`History of changes (${q.data.history_count})`", h)
        self.assertIn("if (!e.analysis)", h)
        self.assertEqual(self.js.count("...historyFold(q)"), 2)       # with problems and without

    def test_p4_p6_the_names_form_asks_a_system_again_and_joins_staves(self):
        names = self.part("function namesForm", "function planForm")
        self.assertIn('sendAnswer("parts.names", "ask-system", `s ${x.id}`)', names)
        self.assertIn('"(left out)"', names)
        self.assertIn('op("parts.names", "join", `${p.number}+${join.value}`)', names)
        self.assertIn('op("parts.names", "keep-staff", `${p.number}/${keep.value}`)', names)
        self.assertIn("most > 1 ?", names)                            # only a part on two staves or more

    def test_p5_the_settings_form_quotes_as_shlex_reads(self):
        form = self.part("function settingsForm", "function groupsForm")
        self.assertIn('[["", "All parts"], ...d.parts.map(p => [p.name, p.name])]', form)
        self.assertIn('sendAnswer("item.set", "part-pairs", p.join(" "))', form)
        self.assertIn("if (k.kind === \"choice\")", form)
        self.assertIn("""const shq = t => /^[\\w@%+=:,./-]+$/.test(t)""", self.js)

    def test_p8_delete_a_piece_is_a_dialog_and_not_the_main_action(self):
        self.assertIn('      button("Delete this piece…", () => deletePiece(it)));', self.js)
        cards = self.part("function showList", "function deletePiece")
        self.assertNotIn("row(button(", cards)            # `row` is the card's own div there, not row()
        d = self.part("function deletePiece", "function openItem")
        self.assertIn('["Save zip first", () => start({exportItem: it.folder}', d)
        self.assertIn('["Delete", () => start({deleteItem: it.folder}', d)
        self.assertIn('.className = "danger"', d)
        self.assertIn("button.danger { color: var(--proof); border-color: var(--proof); }", self.html)
        worker = (ROOT / "platforms" / "browser" / "web" / "worker.js").read_text(encoding="utf-8")
        self.assertIn("entry.delete_item(data.deleteItem)", worker)
        self.assertLess(worker.index("entry.delete_item"), worker.index("await keepWork(py);\n"))


class TypedFormsPageTests(unittest.TestCase):
    """0.50.0: forms in place of typed answers (Q1 to Q9)."""

    @classmethod
    def setUpClass(cls):
        cls.html = (ROOT / "platforms" / "browser" / "web" / "index.html").read_text(encoding="utf-8")
        cls.js = cls.html[cls.html.index("<script>\n"):]

    def part(self, start, end):
        return self.js[self.js.index(start):self.js.index(end)]

    def test_the_pickup_question_in_plain_words(self):
        # 0.51.1: the question names the place in words, the buttons say Pickup, Incipit, Neither
        # (no "p: pickup"), and the first bar is framed (data.at, as bars.split).
        self.assertIn('"bars.pickup": q => `${places(q.data && q.data.system || "")}: the first bar is short.', self.html)
        self.assertIn("const plain = q && (typeof QWORDS[q.key] === \"function\" ? QWORDS[q.key](q) : QWORDS[q.key]);", self.html)
        self.assertIn("only && label !== v ? label[0].toUpperCase() + label.slice(1)", self.html)

    def test_the_frame_comes_back_after_a_resize(self):
        # 0.51.1: a resize (a phone that turns) scrolls the proof to the framed place again.
        self.assertIn('addEventListener("resize", () => { clearTimeout(resized); resized = setTimeout(() => scrollToMark(false), 200); });', self.html)

    def test_a_bar_number_field_is_narrow_in_the_bar_menu(self):
        # The bar-number field of the bar menu is in #bars, not in #form: at 390 px it went 48 px past the page.
        self.assertRegex(self.html, r"#form input\.bar, #bars input\.bar \{ width: 5em; \}")

    def test_the_forms_of_the_question_keys(self):
        for pin in ('"ambitus.check": [d => `${d.part}: ${d.side === "low" ? "lowest" : "highest"} note`, ambitusCheckForm]',
                    '"ambitus.unread": ["Notes on ledger lines", ambitusUnreadForm]', '"short.part": ["Short names", shortForm]',
                    '"cues.cue": [d => `Cues of ${d.target}`, cuesForm]', '"pages.move": [d => `Pages of ${d.part}`, pagesForm]'):
            self.assertIn(pin, self.js)
        self.assertIn("const form = q && q.data && FORMS[q.key];", self.js)

    def test_q1_the_ambitus_check_and_the_list_beside_each_range(self):
        f = self.part("function ambitusCheckForm", "// The short names")
        # AMB-PICK (0.63.0): one side; a picture of the bar of each note in doubt; strike and undo
        self.assertIn("button(`Use ${dash(en.range || d.range)}`, () => answer(\"\"), true)", f)
        self.assertIn("d.enter || {}", f)                       # S18: Use says when it strikes ring 1
        self.assertIn("Use takes ring ${hit.number}", f)
        self.assertNotIn('"ambitus.check", "keep"', f)                 # Enter (Use) takes the range as it is
        self.assertIn('sendAnswer("ambitus.check", "strike", `x${c.number}`)', f)
        self.assertIn('sendAnswer("ambitus.check", "unstrike", `u${c.number}`)', f)
        self.assertIn('button("✕ Not a note"', f)
        self.assertIn('button("Undo"', f)
        self.assertIn('button("Type a range…"', f)
        self.assertIn(".filter(c => !c.struck).slice(0, 2)", f)          # at most 2 pictures
        self.assertIn("`the ringed sign on the staff of ${d.part}`", f)  # the alt text of the mock
        self.assertIn("noteCrop(c.view, ", f)
        self.assertIn('el("span", `${c.number}: ${c.pitch}`)', f)       # the number of its ring on the proof
        self.assertIn('sendAnswer("ambitus.check", "off", "off")', f)
        self.assertIn('sendAnswer("ambitus.check", "range", v)', f)
        a = self.part("function ambitusForm", "function ambitusCheckForm")
        self.assertIn('[["operator", "by hand"], ["auto", "from the notes"]', a)
        for v in ("auto", "on", "off"):
            self.assertIn(f'{{key: "ambitus.value", form: "{v}", answer: "{v}"}}', a)

    def test_the_unread_form_and_the_note_picture(self):
        u = self.part("function ambitusUnreadForm", "function noteCrop")
        for pin in ('sendAnswer("ambitus.unread", "type", "k")', 'sendAnswer("ambitus.unread", "keep", "keep")',
                    'sendAnswer("ambitus.unread", "off", "off")', 'button("Later", () => answer(""))'):
            self.assertIn(pin, u)
        self.assertIn('"ambitus.unread": "k"', self.js)                 # the fix opens the ambitus menu
        n = self.part("function noteCrop", "function systemCrop")
        self.assertIn('c.setAttribute("aria-label", alt)', n)
        self.assertIn("@container (min-width: 34rem) { .pick .pair { grid-template-columns: 1fr 1fr; } }", self.html)

    def test_q2_the_bar_commands_as_forms(self):
        b = self.part("function barNumberForms", "$(\"q\").onsubmit")
        for pin in ('sendAnswer("bars.menu", "pickup", `p ${s.value}`)', 'sendAnswer("bars.menu", "incipit", `i ${s.value}`)',
                    'sendAnswer("bars.menu", "first-bar", `f ${s.value}=${b.value}`)', 'sendAnswer("bars.menu", "letters", `m ${v}`)',
                    'sendAnswer("bars.menu", "completes", s.value)', "sys.filter(x => x.movement)"):
            self.assertIn(pin, b)
        self.assertIn("out.push(...barNumberForms(d));", self.part("function barForms", "function barNumberForms"))

    def test_q3_the_cue_form_and_also_for_these_parts(self):
        c = self.part("function cuesForm", "// The pages of one built part")
        self.assertIn('sendAnswer("cues.cue", "remove", `d ${c.n}`)', c)
        self.assertIn('sendAnswer("cues.cue", "word-cue", L)', c)
        self.assertIn('sendAnswer("cues.cue", "cue", L)', c)
        self.assertIn('...more.flatMap(n => [{key: "cues.part", answer: n}, {key: "cues.cue", answer: L}, {key: "cues.cue", answer: ""}])', c)
        self.assertIn('{key: "cues.part", answer: d.target}', c)              # back to the form of the first part
        self.assertIn('shq(`label=${label.value.trim()}`)', c)

    def test_q4_change_a_group(self):
        g = self.part("function groupsForm", "function ambitusForm")
        self.assertIn('button("Change", () => { name.value = g; boxes.forEach(([p, c]) => { c.checked = nums.includes(p.number); });', g)
        self.assertIn("A group with the same name as a group above replaces it.", g)

    def test_q5_the_place_of_a_question_is_framed(self):
        sq = self.part("function showQuestion", "// The bar menu as forms")
        self.assertIn("if (qd.at) marks = [{...qd.at, ...(qd.at.x0 === qd.at.x1 ?", sq)
        self.assertIn("else if (qd.view || qd.views) marks = (qd.views || [qd.view]).filter(Boolean)", sq)
        self.assertIn("else if (qd.place) marks = [{...qd.place, cls: \"mark\", whole: true}];", sq)

    def test_q6_the_pages_form(self):
        p = self.part("function pagesForm", "// The pieces of the PDF")
        self.assertIn('sendAnswer("pages.move", "move", `${pg.value}=${n.value || 1}`)', p)
        self.assertIn('sendAnswer("pages.move", "clear", "clear")', p)
        self.assertIn("d.pages.slice(0, -1).filter(r => r.systems > 1)", p)      # the last page moves nothing

    def test_q7_plain_words_and_no_text_box_for_a_choice(self):
        for k in ("meta.title", "meta.subtitle", "meta.composer", "meta.composer_short", "item.rename", "short.value"):
            self.assertIn(f'"{k}": ', self.part("const QWORDS", "const esc"))
        self.assertIn('"item.rename": "Name the files of this piece after the new title?"', self.js)
        self.assertIn('const only = q && q.kind === "choice" && q.choices.length && q.key !== "new.pdf";', self.js)
        self.assertIn('$("a").hidden = !!(yn || menu || only);', self.js)
        self.assertIn('  s: "Settings",', self.js)
        sh = self.part("function shortForm", "// The cues of one part")
        self.assertIn('{key: "short.value", form: "text", answer: v}', sh)
        self.assertIn('{key: "short.value", form: "text", answer: "auto"}', sh)

    def test_q8_take_back_a_join(self):
        n = self.part("function namesForm", "function planForm")
        self.assertIn('sendAnswer("parts.names", "unjoin", `unjoin ${j.cut}`)', n)

    def test_q9_the_pieces_of_the_pdf(self):
        p = self.part("function piecesButtons", "function historyFold")
        self.assertIn('button("Find the pieces of this PDF", () => sendAnswer("new.pages", "pieces", "pieces"))', p)
        self.assertIn('sendAnswer("new.pages", "range", `${p.from}-${p.to}`)', p)
        self.assertIn('if (q && q.key === "new.pages") $("qch").append(...piecesButtons(q.data));', self.js)


class DeleteItemTests(Tmp):
    """P8: delete_item removes the folder of one piece and nothing else."""

    def test_the_folder_goes_and_the_others_stay(self):
        lib = self.lib
        for n in ("2026-10-0001-a", "2026-10-0002-b"):
            (lib / n / "parts").mkdir(parents=True)
            (lib / n / "parts" / "x.pdf").write_bytes(b"x")
        page.delete_item(lib, "2026-10-0001-a")
        self.assertEqual(sorted(p.name for p in lib.iterdir()), ["2026-10-0002-b"])
        self.assertTrue((lib / "2026-10-0002-b" / "parts" / "x.pdf").is_file())
        with mock.patch.object(entry, "_library", return_value=lib):
            self.assertEqual(json.loads(entry.delete_item("2026-10-0009-none")),
                             {"error": "no item folder 2026-10-0009-none"})
            self.assertEqual(json.loads(entry.delete_item("2026-10-0002-b")), {})
        self.assertEqual(list(lib.iterdir()), [])

    def test_a_name_with_a_path_is_refused(self):
        lib = self.lib
        (lib / "2026-10-0001-a").mkdir(parents=True)
        (self.d / "2026-10-0003-out").mkdir()
        for bad in ("../2026-10-0003-out", "2026-10-0001-a/..", "2026-10-0001-a/parts", "x", ""):
            with self.subTest(bad=bad):
                with self.assertRaises(ValueError):
                    page.delete_item(lib, bad)
        self.assertTrue((self.d / "2026-10-0003-out").is_dir())
        self.assertTrue((lib / "2026-10-0001-a").is_dir())



class StopPageTests(unittest.TestCase):
    """G2 (0.52.0): Stop while the engine works. The page writes 2 into a shared byte that the
    worker gives to Pyodide as its interrupt buffer; the engine stops as at Ctrl-C (130). A stopped
    command ends as any command: the worker syncs and clears the journal, and the page forgets the
    resume record, so a reload offers no "Continue where you stopped?"."""

    @classmethod
    def setUpClass(cls):
        web = ROOT / "platforms" / "browser" / "web"
        cls.html = (web / "index.html").read_text(encoding="utf-8")
        cls.js = cls.html[cls.html.index('<script>\n"use strict";'):]
        cls.worker = (web / "worker.js").read_text(encoding="utf-8")

    def part(self, start, end):
        return self.js[self.js.index(start):self.js.index(end)]

    def test_the_button_is_in_the_status_line_and_hidden_at_first(self):
        status = self.html[self.html.index('<div id="status"'):self.html.index("</div>", self.html.index('<div id="status"'))]
        self.assertIn('<button type="button" id="halt" hidden', status)
        self.assertIn(">Stop</button>", status)
        self.assertIn("#halt[hidden]", self.html)                        # the button style must not show it

    def test_the_button_writes_2_into_the_shared_byte_and_says_stopping(self):
        self.assertIn("const intr = new Int8Array(new SharedArrayBuffer(1));", self.js)
        click = self.part('$("halt").onclick', "function onWorker")
        self.assertIn("Atomics.store(intr, 0, 2);", click)
        self.assertIn('$("halt").disabled = true;', click)
        self.assertIn('"Stopping… A step that runs now ends first."', click)
        self.assertNotIn("confirm(", click)                              # no dialog, as the Stop of a question
        self.assertIn("w.postMessage({sab, intr, two: TWO_WORKERS});", self.part("function startWorker", "function logLine"))

    def test_it_shows_while_the_engine_works_and_not_at_a_question(self):
        self.assertIn("halt(true); w.postMessage(msg);", self.part("function start(", "let menuKey"))
        self.assertIn('working(true, "Working…"); halt(true);', self.part("function answer(", "function then("))
        self.assertIn("halt(false);", self.part("function showQuestion(", "const yn = q &&"))
        self.assertIn("halt(false);", self.part("  if (d.error) {", "  if (d.done) {"))
        self.assertIn("halt(false);", self.part("  if (d.done) {", "const next = afterDone"))

    def test_a_stop_says_what_stays_and_opens_no_log(self):
        done = self.part("  if (d.done) {", "const next = afterDone")
        self.assertIn('d.done.rc === STOPPED || (stopped && !d.done.rc) ? "Stopped. What partitor saved before stays;', done)
        self.assertIn("if (d.done.rc && d.done.rc !== STOPPED && !d.importError && !d.logoError)", done)
        self.assertIn("const STOPPED = 130;", self.js)
        sys.path.insert(0, str(ROOT / "lib"))
        from partitor import cli_main
        self.assertEqual(cli_main.STOPPED_EXIT, 130)

    def test_a_stop_at_a_question_says_stopped_too(self):
        """Its exit code is 0, so the page said "Finished: reading the score." (1.6.0). A new command and one more
        question clear the mark: only a Stop that ends the command counts."""
        self.assertIn('function stopHere() { stopped = true; answer("q"); }', self.js)
        for at in ('$("stop").onclick = stopHere;', "const s = button(text, stopHere);", 'stopButton("Stop")', 'stopButton("Stop for now")'):
            self.assertIn(at, self.js)
        self.assertNotIn('() => answer("q")', self.js)                    # no Stop without the mark
        self.assertIn("stopped = true;", self.part('$("halt").onclick', "// The files were of two builds"))
        self.assertIn("stopped = false;", self.part("function start(", "let menuKey"))
        ask = self.part("function showQuestion(", "const yn = q &&")
        self.assertLess(ask.index("answer(auto.shift().answer); return; }"), ask.index("stopped = false;"))   # an automatic answer is not a question

    def test_every_form_has_a_way_to_stop(self):
        """A form hides the row with the Stop of a typed answer. Part names and the two ambitus questions of a new score had no
        Stop at all (before 1.7.2). Each other form has a button that leaves the step, as a stop does."""
        table = self.part('const FORMS = {', "const form = q && q.data && FORMS[q.key];")
        forms = dict(re.findall(r'"([a-z_.]+)": \[.*?, (\w+Form)\]', table))
        self.assertEqual(len(forms), table.count("Form]"))
        m = re.search(r"const STOP_FORMS = new Set\((\[.*?\])\);", self.js)
        stops = set(json.loads(m.group(1)))
        leave = {"groups.change": "Done", "ambitus.part": "Done", "item.set": "Cancel", "plan.option": "Keep it as it is",
                 "short.part": "Done", "cues.cue": "Done", "pages.move": "Done"}
        self.assertEqual(stops, {"parts.names", "ambitus.check", "ambitus.unread"})
        self.assertEqual(set(forms), stops | set(leave))                     # a new form must choose one of the two
        for key, text in leave.items():
            body = self.js[self.js.index(f"function {forms[key]}("):]
            self.assertIn(f'button("{text}"', body[:body.index("\n}\n")], key)
        ask = self.part("function showQuestion(", 'const gap = q && q.key === "bars.remove_barline"')
        self.assertIn('if (STOP_FORMS.has(q.key)) $("form").append(row(stopButton("Stop for now")));', ask)
        self.assertLess(ask.index('$("form").replaceChildren('), ask.index("STOP_FORMS.has(q.key)"))
        self.assertIn('stopButton("Stop for now")', self.part("function systemForm(", "function barForms("))

    def test_a_stopped_command_leaves_no_resume_offer(self):
        done = self.part("  if (d.done) {", "const next = afterDone")
        self.assertIn("resume = null; remember(null);", done)             # for every exit code
        run = self.worker[self.worker.index("onmessage = async"):]
        self.assertIn("rc = entry.run(", run)
        after = run[run.index("rc = entry.run("):]
        self.assertIn("async function keepWork(py) { await sync(py, false); jclear(); }", self.worker)
        self.assertNotIn("if (rc", after[:after.index("await keepWork(py);")])     # no branch on rc before it

    @unittest.skipUnless(shutil.which("node"), "node is not installed")
    def test_a_command_with_an_error_stores_the_work_too(self):
        """The error skipped the copy into IndexedDB; the next command then emptied the journal, the only other copy."""
        w = self.worker
        code = """
const said = [], did = [];
let intr = null, sab = null, heavyDone = true, full = false, onmessage;
const heavyReady = Promise.resolve(), postMessage = m => said.push(m), out = () => {}, jstart = () => did.push("jstart"), jclear = () => did.push("jclear");
const sync = async () => { did.push("sync"); if (full) throw new Error("no room"); };
const py = {FS: {}, _module: {HEAPU8: []}};
const entry = {run: name => { if (name === "bad") throw new Error("boom"); return 0; }, after_command: () => '{"items": [], "info": []}'};
let ready = Promise.resolve({py, entry});
""" + "".join(w[w.index(a):w.index(b, w.index(a))] for a, b in (
            ("async function keepWork", "\n"), ("onmessage = async", "\n};\n"))) + """
};
(async () => {
  const r = [], run = async d => { did.length = said.length = 0; await onmessage({data: d}); r.push([[...did], said.map(m => m.error || "done")]); };
  await run({args: ["good"]}); await run({args: ["bad"]});
  full = true; await run({args: ["bad"]});
  ready = Promise.reject(new Error("no engine")); await run({args: ["good"]});
  console.log(JSON.stringify(r));
})();
"""
        r = subprocess.run(["node", "-"], input=code, capture_output=True, text=True, timeout=60)
        self.assertEqual(r.returncode, 0, r.stderr[-800:])
        self.assertEqual(json.loads(r.stdout.splitlines()[-1]), [
            [["jstart", "sync", "jclear"], ["done"]],
            [["jstart", "sync", "jclear"], ["Error: boom"]],
            [["jstart", "sync"], ["Error: boom"]],                       # the storage fails: the journal stays
            [[], ["Error: no engine"]]])

    def test_the_worker_sets_the_buffer_and_clears_it_around_each_command(self):
        self.assertIn("py.setInterruptBuffer(intr)", self.worker)
        run = self.worker[self.worker.index("onmessage = async"):]
        self.assertLess(run.index("if (intr) intr[0] = 0;"), run.index("rc = entry.run("))
        self.assertEqual(run.count("if (intr) intr[0] = 0;"), 2)
        self.assertIn("{sab, intr, two}", self.worker[:self.worker.index('"use strict"')])   # the message list


class OneTabTests(unittest.TestCase):
    """G3 (0.52.0): one tab only, with an escape. Both pages hold the same Web Lock (onetab.js)."""

    @classmethod
    def setUpClass(cls):
        cls.web = ROOT / "platforms" / "browser" / "web"
        cls.onetab = (cls.web / "onetab.js").read_text(encoding="utf-8")

    def test_both_pages_load_it_and_start_the_worker_only_through_it(self):
        for name in ("index.html", "dev.html"):
            html = (self.web / name).read_text(encoding="utf-8")
            with self.subTest(page=name):
                self.assertIn('<script src="onetab.js?v=__BUILD__"></script>', html)
                self.assertIn("partitorOneTab({start: startWorker,", html)
                self.assertEqual(html.count('new Worker("worker.js?v=__BUILD__" + workerQuery)'), 1)
                self.assertIn('new Worker("worker.js?v=__BUILD__" + workerQuery)', html[html.index("function startWorker"):])
                self.assertIn("Use this tab anyway", html)
                self.assertIn("w.terminate();", html[html.index("lost: () =>"):])

    def test_the_lock_name_is_one_and_the_requests_are_as_planned(self):
        self.assertIn('const LOCK_NAME = "partitor-library";', self.onetab)
        self.assertIn("{steal: true} : {ifAvailable: true}", self.onetab)
        self.assertIn('e.name === "AbortError"', self.onetab)

    def test_the_build_copies_it(self):
        spec = importlib.util.spec_from_file_location("bb_onetab", ROOT / "platforms" / "browser" / "build-browser.py")
        bb = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(bb)
        self.assertIn("onetab.js", bb.WEB_FILES)

    @unittest.skipIf(shutil.which("node") is None, "needs node")
    def test_the_lock_in_node_with_a_stub_of_navigator_locks(self):
        """Each path of onetab.js with a stub lock manager: no Web Locks and a failed request start
        the page (fail open); a held lock blocks, and Use this tab anyway steals it; a steal by
        another tab calls lost."""
        import subprocess
        script = r"""
const src = require("fs").readFileSync(process.argv[1], "utf8");
const run = (locks, steps) => {
  const ev = [];
  Object.defineProperty(globalThis, "navigator", {value: locks === undefined ? {} : {locks}, configurable: true, writable: true});   // Node 21+ has its own navigator
  globalThis.self = globalThis;
  new Function(src)();
  self.partitorOneTab({start: () => ev.push("start"), blocked: use => { ev.push("blocked"); steps.use = use; },
                       lost: () => ev.push("lost"), log: t => ev.push("log")});
  return ev;
};
const tick = () => new Promise(r => setTimeout(r, 0));
(async () => {
  const out = {};
  out.none = run(undefined, {}); await tick();
  out.fails = run({request: () => Promise.reject(new TypeError("x"))}, {}); await tick();
  let held = null;                                   // a stub: ifAvailable gets null while another tab holds it
  const mgr = {request: (name, opt, cb) => {
    if (opt.ifAvailable && held) return Promise.resolve(cb(null));
    if (held && opt.steal) held.reject(Object.assign(new Error("stolen"), {name: "AbortError"}));
    return new Promise((ok, no) => { held = {reject: no}; Promise.resolve(cb({name})).then(ok, no); });
  }};
  const first = run(mgr, {}); await tick();
  const steps = {}; const second = run(mgr, steps); await tick();
  out.secondBefore = [...second];
  steps.use(); await tick(); await tick();
  out.first = first; out.second = second;
  console.log(JSON.stringify(out));
})();
"""
        r = subprocess.run(["node", "-e", script, str(self.web / "onetab.js")], capture_output=True, text=True, timeout=60)
        self.assertEqual(r.returncode, 0, r.stderr)
        got = json.loads(r.stdout.strip().splitlines()[-1])
        self.assertEqual(got["none"], ["log", "start"])
        self.assertEqual(got["fails"], ["log", "start"])
        self.assertEqual(got["secondBefore"], ["blocked"])
        self.assertEqual(got["second"], ["blocked", "start"])
        self.assertEqual(got["first"], ["start", "lost"])



class PageControlsTests(unittest.TestCase):
    """Release 0.53.0: controls of the musician page for gaps G4, G8, G9, G11, G12, G14, G16, G17 of
    docs/CLI-WEB-PARITY.md. Each sends an answer that the engine takes, runs a command line, or is
    page code."""

    @classmethod
    def setUpClass(cls):
        cls.html = (ROOT / "platforms" / "browser" / "web" / "index.html").read_text(encoding="utf-8")
        cls.js = cls.html[cls.html.index('<script>\n"use strict";'):]

    def part(self, start, end):
        return self.js[self.js.index(start):self.js.index(end)]

    def test_a_refused_answer_shows_in_the_settings_and_ambitus_forms(self):
        # P-590: the engine asks the form again with data.error; the form shows it as an alert
        for start, end in (("function settingsForm", "function groupsForm"), ("function ambitusForm", "function ambitusCheckForm")):
            self.assertIn("if (d.error) out.push(alertText(d.error));", self.part(start, end), start)
        self.assertIn('function alertText(text) { const e = el("p", text); e.setAttribute("role", "alert"); return e; }', self.js)

    @unittest.skipUnless(shutil.which("node"), "node is not installed")
    def test_done_of_the_ambitus_form_stops_at_a_refused_range(self):
        """Done sent every range and then Enter: the form closed over the error of the engine."""
        chain = re.search(r"  if \(auto\.length && auto\[0\]\.chain && .*?answer\(auto\.shift\(\)\.answer\); return; \}",
                          self.js, re.S).group(0)
        code = """
let auto = [], sent = [];
const el = (tag, text) => ({tag, text, value: "", kids: [], setAttribute() {}, append(...k) { this.kids.push(...k); }, addEventListener() {}});
const button = (text, onclick) => ({text, onclick}), row = (...k) => ({kids: k}), picker = () => el("select"), alertText = t => ({alert: t});
const answer = t => sent.push(t), sendAnswer = (key, form, text) => answer(text), frameStaff = () => {}, clefName = c => c;
""" + self.part("function then(...steps)", "// One answer of a form") + self.part("function partRows(d", "function namesForm(d)") \
            + self.part("let ranges = {}", "// One doubtful side of a part") + """
const deep = x => [x, ...(x.kids || []).flatMap(deep)];
const open = d => { const all = ambitusForm(d).flatMap(deep);
  return {fields: all.filter(x => x.className === "range"), alert: all.filter(x => x.alert).map(x => x.alert),
          done: all.find(x => x.text === "Done")}; };
let form = null;
function ask(q) { (function (q) {
""" + chain + """
  form = q.key === "ambitus.part" ? open(q.data) : null; })(q); }
const parts = ranges => ranges.map((range, i) => ({number: i + 1, name: "P" + (i + 1), range}));
const out = [];
form = open({parts: parts(["C4-C5", "D4-D5", "E4-E5"])});
form.fields.forEach((f, i) => { f.value = ["C4-F5", "X9", "E4-G5"][i]; });
form.done.onclick();
ask({key: "ambitus.value"}); ask({key: "ambitus.part", data: {parts: parts(["C4-F5", "D4-D5", "E4-E5"])}});
ask({key: "ambitus.value"}); ask({key: "ambitus.part", data: {error: "bad", parts: parts(["C4-F5", "D4-D5", "E4-E5"])}});
out.push(sent, form.alert, form.fields.map(f => f.value), auto.length);
sent = []; form.fields[1].value = "D4-F5"; form.done.onclick();
ask({key: "ambitus.value"}); ask({key: "ambitus.part", data: {parts: []}}); ask({key: "ambitus.value"}); ask({key: "ambitus.part", data: {parts: []}});
out.push(sent, open({parts: parts(["C4-C5"])}).fields.map(f => f.value));
console.log(JSON.stringify(out));
"""
        r = subprocess.run(["node", "-"], input=code, capture_output=True, text=True, timeout=60)
        self.assertEqual(r.returncode, 0, r.stderr[-800:])
        sent, alert, fields, left, again, later = json.loads(r.stdout)
        self.assertEqual(sent, ["1", "C4-F5", "2", "X9"])                 # not on to part 3, and no Enter
        self.assertEqual((alert, fields, left), (["bad"], ["C4-F5", "X9", "E4-G5"], 0))
        self.assertEqual(again, ["2", "D4-F5", "3", "E4-G5", ""])         # corrected: the rest, then out
        self.assertEqual(later, ["C4-C5"])                                # another time: the ranges of the engine

    def test_g4_bring_the_first_systems_of_the_next_page_up(self):
        from partitor import answers
        f = self.part("function pagesForm", "// The pieces of the PDF")
        self.assertIn('sendAnswer("pages.move", "move", `${pu.value}=-${v}`)', f)
        self.assertIn('"Bring the first systems of the next page up"', f)
        self.assertIn("d.pages.slice(0, -1).map((r, k) => ({r, max: d.pages[k + 1].systems - 1}))", f)
        self.assertEqual(answers.forms_of("pages.move", "3=-2"), ["move"])

    def test_g8_the_cue_options_with_the_words_of_the_parser(self):
        from partitor import cues
        f = self.part("function cuesForm", "// The pages of one built part")
        self.assertIn(f"const CUE_SIZE = [{cues.CUE_SIZE_RANGE[0]}, {cues.CUE_SIZE_RANGE[1]}];", self.js)
        for tok in ('`size=${size.value}`', '`anchor=${anchor.value}`', '`align=${align.value}`', 'el("summary", "More options")'):
            self.assertIn(tok, f)
        parts = ["Alto", "Tenor"]
        # the parser's words, which the page repeats (its templates in optError)
        self.assertEqual(cues.parse_cue_line(parts, "1=3-4 size=2")[1], "size 2.0: from 0.3 to 1.0")
        self.assertIn("return `size ${fmt(Number(size.value))}: from ${CUE_SIZE[0]} to ${fmt(CUE_SIZE[1])}`;", f)
        self.assertEqual(cues.parse_cue_line(parts, "1=3-4 anchor=9")[1], "anchor=9: a bar of the cue, 3 to 4")
        self.assertIn("return `anchor=${anchor.value}: a bar of the cue, ${f} to ${l}`;", f)
        msg = "align moves the cue as it is; it does not go with fit or sync"
        self.assertEqual(cues.parse_cue_line(parts, "1=3-4 fit align=2")[1], msg)
        self.assertIn(f'return "{msg}";', f)
        entry_, err = cues.parse_cue_line(parts, "1=3-4 size=0.5 anchor=4 align=2")   # what the form sends
        self.assertEqual(err, "")
        self.assertEqual((entry_["size"], entry_["anchor"], entry_["align"]), (0.5, 4, 2))
        self.assertIn('opts.hidden = voice.value === "word";', f)              # a word takes no options

    def test_g9_g14_proof_and_rename_under_more(self):
        from partitor import cli_main
        f = self.part("function showList(items)", "function applyFind()")
        self.assertIn('button("Draw the proof again", () => start({line: `proof ${it.id}`}', f)
        self.assertIn('button("Name the files after the title", () => start({line: `rename ${it.id}`}', f)
        sub = next(a for a in cli_main.build_parser()._actions if hasattr(a, "choices") and a.choices and "proof" in a.choices)
        self.assertIn("rename", sub.choices)

    def test_g11_the_filter_above_the_cards(self):
        self.assertIn('<input type="search" id="find"', self.html)
        f = self.part("function applyFind()", '$("find").oninput')
        self.assertIn('words.every(w => c.dataset.find.includes(w))', f)
        self.assertIn('c.dataset.find = it.find || "";', self.js)
        self.assertIn('$("find").hidden = items.length < 2;', self.js)

    def test_g12_save_the_log_downloads_the_text_and_uploads_nothing(self):
        self.assertIn('id="logsave"', self.html)
        f = self.part('$("logsave").onclick', "// G16")
        self.assertIn('new Blob([partitorLog.join("")], {type: "text/plain"})', f)
        self.assertNotIn("fetch(", f)

    def test_g16_the_logo_control_and_its_messages(self):
        for tok in ('id="logoin" accept="image/png"', 'id="logooff"', "Save zip</b> holds one piece, not the logo"):
            self.assertIn(tok, self.html)
        self.assertIn('start({logoPut: await file.arrayBuffer()}, "Saving the logo…")', self.js)
        self.assertIn('start({logoRemove: true}, "Removing the logo…")', self.js)
        self.assertIn("const LOGO_LIMIT = 1024 * 1024;", self.js)
        self.assertEqual(page.LOGO_LIMIT, 1024 * 1024)
        self.assertIn("showLogo(d.logo);", self.js)
        worker = (ROOT / "platforms" / "browser" / "web" / "worker.js").read_text(encoding="utf-8")
        self.assertIn("entry.logo_put(new Uint8Array(data.logoPut))", worker)
        self.assertIn("entry.logo_remove()", worker)
        self.assertIn("logo: logoNow(entry)", worker)

    def test_g17_open_a_folder(self):
        self.assertIn('<input type="file" id="dirin" webkitdirectory hidden>', self.html)
        f = self.part('$("dirin").onchange', "// G12")
        self.assertIn("f.webkitRelativePath || f.name", f)
        self.assertIn('start({importItem: lastImport}, "Opening the folder…")', f)


class LogoTests(Tmp):
    """G16 (0.53.0): the library logo of the browser, /partitor/logo.png (pack.LIBRARY)."""

    def png(self, w=20, h=10) -> bytes:
        pix = pymupdf.Pixmap(pymupdf.csRGB, pymupdf.IRect(0, 0, w, h), False)
        return pix.tobytes("png")

    @unittest.skipIf(pymupdf is None, "needs PyMuPDF")
    def test_logo_error_takes_a_readable_png_of_1_mib_at_most(self):
        self.assertEqual(page.logo_error(self.png()), "")
        self.assertEqual(page.logo_error(b"GIF89a" + b"x" * 20), "The logo must be a PNG file.")
        self.assertEqual(page.logo_error(page.PNG_MAGIC + b"broken"), "partitor cannot read this PNG file.")
        big = page.PNG_MAGIC + b"x" * page.LOGO_LIMIT
        self.assertIn("a logo can have 1 MiB at most", page.logo_error(big))

    @unittest.skipIf(pymupdf is None, "needs PyMuPDF")
    def test_put_and_remove_where_the_build_finds_it(self):
        root = self.d / "partitor"
        root.mkdir()
        with mock.patch.object(entry.pack, "LIBRARY", str(root)):
            self.assertIsNone(entry.logo_bytes())
            self.assertEqual(json.loads(entry.logo_put(b"not a png")), {"error": "The logo must be a PNG file."})
            self.assertIsNone(library.library_logo(root))
            b = self.png()
            self.assertEqual(json.loads(entry.logo_put(b)), {})
            self.assertEqual(library.library_logo(root), root / "logo.png")       # what build.py and cli_items read
            self.assertEqual(entry.logo_bytes(), b)
            self.assertEqual(sorted(p.name for p in root.iterdir()), ["logo.png"])  # no temporary file left
            self.assertEqual(json.loads(entry.logo_remove()), {})
            self.assertIsNone(library.library_logo(root))
            self.assertEqual(json.loads(entry.logo_remove()), {})                 # none: no error



class EngineDataPageTests(unittest.TestCase):
    """Release 0.54.0: engine data that the page shows (G6 every plan option, G10 the whole
    history, G18 the notes before the item menu)."""

    @classmethod
    def setUpClass(cls):
        html = (ROOT / "platforms" / "browser" / "web" / "index.html").read_text(encoding="utf-8")
        cls.js = html[html.index('<script>\n"use strict";'):]

    def part(self, start, end):
        return self.js[self.js.index(start):self.js.index(end)]

    def test_g6_the_default_view_and_show_every_option(self):
        f = self.part("function planForm", "const shq")
        self.assertIn("d.options.filter(o => o.default !== false).map(o => planRow(o))", f)
        self.assertIn("button(`Show every option (${d.options.length})`", f)
        self.assertIn("ul.replaceChildren(...d.options.map(o => planRow(o)))", f)

    def test_the_sizes_left_out_are_one_line_under_the_options(self):
        """P-579 (0.58.0): the data has no size that the music is too wide for; the page shows the
        `left_out` line of plan_menu under the list, before Show every option."""
        f = self.part("function planForm", "const shq")
        self.assertIn('if (d.left_out) out.push(el("p", d.left_out));', f)
        self.assertLess(f.index("out.push(ul);"), f.index("d.left_out"))
        self.assertLess(f.index("d.left_out"), f.index("button(`Show every option"))

    def test_g10_the_newest_first_then_show_all_changes(self):
        f = self.part("function historyFold(q)", "// Some parts (P2)")
        self.assertIn("const first = q.data.history_shown || 20;", f)
        self.assertIn("ul.append(...h.slice(0, first).map(item));", f)
        self.assertIn("button(`Show all changes (${h.length})`", f)
        from partitor import cli_review
        self.assertEqual(cli_review.HISTORY_SHOWN, 20)

    def test_g7_try_as_a_group_leaves_the_groups_and_sends_f_group(self):
        """G7 (0.60.0): Try as a group checks the fields as Make the group does, saves nothing,
        and answers the item menu with f --group NAME=PARTS (Form plan-group)."""
        f = self.part("function groupsForm(d)", "function ambitusForm(d)")
        self.assertIn('then({key: "item.menu", form: "plan-group", answer: `f --group ${g}`}); answer(""); };', f)
        self.assertIn('button("Try as a group", tryIt)', f)
        self.assertLess(f.index('button("Make the group"'), f.index('button("Try as a group"'))
        self.assertNotIn("formSaved", f[f.index("const tryIt"):f.index('out.push(say')])

    def test_g7_the_trial_is_read_only_and_keep_makes_the_group(self):
        f = self.part("function trialBox(t)", "// The settings of the piece")
        self.assertIn("planRow(o, true)", f)
        self.assertNotIn("planRow(o))", f)
        self.assertIn("Not saved.", f)
        self.assertIn("button(`Show every option (${g.options.length})`", f)
        self.assertIn('then({key: "groups.change", form: "make", answer: g.keep}', f)
        self.assertIn('answer("g"); }, true)', f)
        row = self.part("function planRow(o, trial = false)", "function trialBox(t)")
        self.assertIn("if (o.ok && !o.now && !trial) li.append(button(\"Use this option\"", row)
        panel = self.part("function problemPanel(q)", "const built = (q.data.built")
        self.assertIn("...(q.data.trial ? trialBox(q.data.trial) : [])", panel)

    def test_g18_the_notes_stand_above_the_problems(self):
        f = self.part("function menuNotes(q)", "function problemPanel(q)")
        self.assertIn("(q.data.notes || []).map(n =>", f)
        self.assertIn('if (n.kind === "warning") p.setAttribute("role", "alert");', f)
        panel = self.part("function problemPanel(q)", "const built = (q.data.built")
        self.assertLess(panel.index("...menuNotes(q)"), panel.index("...problemCount(probs)"))


class StartUpTests(unittest.TestCase):
    """The start-up order of the musician page (docs/BROWSER-INTERNALS.md, "Limits in detail", Start-up): the library list needs neither
    OpenCV nor PyMuPDF, so the worker loads them after it says ready, and the page shows the list of the
    last visit at once."""

    WEB = ROOT / "platforms" / "browser" / "web"

    def test_the_entry_module_imports_without_the_heavy_libraries(self):
        code = (
            "import sys, importlib.abc\n"
            "class Block(importlib.abc.MetaPathFinder):\n"
            "    def find_spec(self, name, path, target=None):\n"
            "        if name.split('.')[0] in ('cv2', 'numpy', 'pymupdf', 'fitz'):\n"
            "            raise ImportError('blocked ' + name)\n"
            "sys.meta_path.insert(0, Block())\n"
            f"sys.path[:0] = [{str(ROOT / 'lib')!r}, {str(ROOT / 'platforms' / 'browser')!r}]\n"
            "import partitor_browser.entry\n"
            "print('ok')\n")
        r = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, timeout=120)
        self.assertEqual(r.stdout.strip(), "ok", r.stderr[-400:])

    def test_the_library_list_works_without_the_heavy_libraries(self):
        code = (
            "import sys, importlib.abc, tempfile, os\n"
            "class Block(importlib.abc.MetaPathFinder):\n"
            "    def find_spec(self, name, path, target=None):\n"
            "        if name.split('.')[0] in ('cv2', 'numpy', 'pymupdf', 'fitz'):\n"
            "            raise ImportError('blocked ' + name)\n"
            "sys.meta_path.insert(0, Block())\n"
            f"sys.path[:0] = [{str(ROOT / 'lib')!r}, {str(ROOT / 'platforms' / 'browser')!r}]\n"
            "from pathlib import Path\n"
            "from partitor_browser import page\n"
            "d = Path(tempfile.mkdtemp())\n"
            "print(page.item_info(d), page.item_folders(d))\n")
        r = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, timeout=120)
        self.assertEqual(r.stdout.strip(), "[] []", r.stderr[-400:])

    def test_the_worker_says_ready_before_the_heavy_packages(self):
        w = (self.WEB / "worker.js").read_text(encoding="utf-8")
        self.assertEqual(w[:w.index("async function helperStart")].count("loadPackage("), 2)    # the helper loads all at once
        self.assertEqual(w.count("loadPackage("), 3)
        self.assertIn('py.loadPackage(["pyyaml"])', w)              # the list needs only this
        self.assertLess(w.index('py.loadPackage(["pyyaml"])'), w.index("postMessage({ready"))
        self.assertGreater(w.index('py.loadPackage(["numpy"'), w.index("function startHeavy"))
        self.assertIn("startHeavy(py, build, t0, entry);", w)
        self.assertLess(w.index("postMessage({ready"), w.index("startHeavy(py, build, t0, entry);"))
        self.assertEqual(w.count("setupOcr("), 1)                           # in loadOcr
        self.assertNotIn("await loadOcr()", w[:w.index("function startHeavy")])   # OCR starts with the heavy part

    def test_the_worker_warms_up_after_the_start_and_a_waiting_command_goes_first(self):
        """entry.warm runs in tasks of its own (setTimeout) after the page is told that everything is loaded; a failure
        stops neither the start nor a command."""
        w = (self.WEB / "worker.js").read_text(encoding="utf-8")
        start = w[w.index("function startHeavy"):w.index("const ready = ")]
        self.assertLess(start.index("postMessage({heavy"), start.index("warmUp(entry, mark);"))
        self.assertNotIn("await warmUp", w)
        fn = w[w.index("function warmUp"):w.index("// The heavy part")]
        self.assertEqual(fn.count("setTimeout(step, 0)"), 2)                    # the first step, too, is a later task
        self.assertRegex(fn, r"try \{ more = entry\.warm\(\); \} catch \(e\) \{ console\.debug\(")
        self.assertEqual(w.count("entry.warm()"), 1)

    @unittest.skipUnless(shutil.which("node"), "node is not installed")
    def test_files_of_two_builds_do_not_start_the_engine(self):
        """For a moment after a new version goes online, the host can give files of two builds. The worker compares the token of its
        address (from the page), its own token, the token of build.json, and the sum of engine.zip."""
        w = (self.WEB / "worker.js").read_text(encoding="utf-8")
        guard = w[w.index("class MixedBuild"):w.index("// The big files start")]
        code = """
const self = globalThis, QUERY = new URLSearchParams("?v=new"), V = "?v=new";
let BUILD = "new", zip = new Uint8Array([1, 2, 3]);
const fetchBytes = async name => { if (name !== "engine.zip?v=new") throw new Error(name); return zip; };
""" + guard + """
const SUM = "039058c6f2c0cb492c533b0a4d14ef77cc0f78abccced5287d84a1a2011cfb81";     // sha256 of the bytes 1 2 3
const run = async f => { try { return await f(); } catch (e) { return e instanceof MixedBuild ? "mixed" : String(e); } };
(async () => {
  const r = [];
  r.push(await run(() => oneBuild({token: "new"})) === undefined);
  r.push(await run(() => oneBuild({token: "old"})));                                   // build.json of the old build
  BUILD = "old"; r.push(await run(() => oneBuild({token: "new"})));                    // worker.js of the old build
  r.push((await run(() => fetchEngine({engine: SUM}))).length);
  zip = new Uint8Array([1, 2, 4]); r.push(await run(() => fetchEngine({engine: SUM})));   // engine.zip of the old build
  r.push((await run(() => fetchEngine({}))).length);                                   // a build.json without the sum
  console.log(JSON.stringify(r));
})();
"""
        r = subprocess.run(["node", "-"], input=code, capture_output=True, text=True, timeout=60)
        self.assertEqual(r.returncode, 0, r.stderr[-800:])
        self.assertEqual(json.loads(r.stdout), [True, "mixed", "mixed", 3, "mixed", 3])
        start = w[w.index("const ready = "):w.index("ready.catch(")]
        self.assertLess(start.index("oneBuild(build);"), start.index("prefetch(build);"))       # before the big downloads
        self.assertIn("await fetchEngine(build)", start)
        self.assertIn("ready.catch(e => postMessage(e instanceof MixedBuild ? {mixed: true} : {error: String(e)}));", w)

    @unittest.skipUnless(shutil.which("node"), "node is not installed")
    def test_the_page_loads_again_after_a_mixed_build_but_not_for_ever(self):
        h = (self.WEB / "index.html").read_text(encoding="utf-8")
        part = h[h.index('const LOADS = "partitor-loads";'):h.index("function onWorker(")]
        code = """
const kept = {}, said = [], red = [];
let on = true, loads = 0;
const store = {getItem: k => { if (!on) throw new Error("off"); return kept[k] ?? null; },
               setItem: (k, v) => { if (!on) throw new Error("off"); kept[k] = v; }, removeItem: k => { delete kept[k]; }};
Object.defineProperty(globalThis, "sessionStorage", {value: store});
globalThis.location = {reload: () => { loads++; }};
const setTimeout = f => f(), working = (busy, text) => said.push([busy, text]);
const $ = () => ({classList: {add: c => red.push(c)}});
""" + part + """
for (let i = 0; i < 5; i++) loadAgain();
const first = [loads, said.map(s => s[0]), red.length, kept[LOADS]];
keepLoads(0);
const cleared = LOADS in kept;
on = false; loads = 0; loadAgain();
console.log(JSON.stringify([first, cleared, loads, said.at(-1)[1]]));
"""
        r = subprocess.run(["node", "-"], input=code, capture_output=True, text=True, timeout=60)
        self.assertEqual(r.returncode, 0, r.stderr[-800:])
        first, cleared, loads, text = json.loads(r.stdout)
        self.assertEqual(first, [3, [True, True, True, False, False], 2, "3"])      # three times, then the user decides
        self.assertFalse(cleared)
        self.assertEqual(loads, 0)                                                  # no storage: no count, so no automatic load
        self.assertIn("Reload this page in a minute", text)
        self.assertIn("if (d.ready) { keepLoads(0);", h)
        self.assertIn("if (d.mixed) loadAgain();", h)
        self.assertIn("if (d.mixed)", (self.WEB / "dev.html").read_text(encoding="utf-8"))

    def test_only_the_light_commands_skip_the_wait(self):
        w = (self.WEB / "worker.js").read_text(encoding="utf-8")
        m = re.search(r"if \(!\(([^)]*)\)\) await heavyReady;", w)
        self.assertIsNotNone(m)
        self.assertEqual(sorted(re.findall(r"data\.(\w+)", m.group(1))), ["deleteItem", "exportItem"])
        self.assertIn("entry.after_command(false)", w[w.index("const ready = "):w.index("startHeavy(py, build, t0, entry);")])
        self.assertIn("entry.after_command(heavyDone)", w[w.index("onmessage = async"):])
        self.assertLess(w.index("await loadOcr(); }\n    catch"), w.index("heavyDone = true;"))

    def test_the_worker_starts_the_big_downloads_at_once(self):
        w = (self.WEB / "worker.js").read_text(encoding="utf-8")
        self.assertLess(w.index("prefetch(build);"), w.index("await loadPyodide"))

    def test_the_worker_reads_english_at_start_and_the_other_languages_on_first_use(self):
        w = (self.WEB / "worker.js").read_text(encoding="utf-8")
        start = w[w.index("function startHeavy"):w.index("const ready = ")]
        self.assertEqual(start.count("await loadOcr()"), 1)
        ocr = w[w.index("async function loadOcr"):w.index("// The heavy part")]
        self.assertEqual(w.count('fetchBytes("eng.traineddata")'), 1)
        self.assertIn('fetchBytes("eng.traineddata")', ocr)
        for lang in ("deu", "lat", "ita", "fra"):
            self.assertNotIn(f'fetchBytes("{lang}', w)                          # no read of them at start-up
        self.assertIn('const OCR_LANGS = ["eng", "deu", "lat", "ita", "fra"];', w)
        self.assertIn("langs: OCR_LANGS, loadLang", ocr)
        self.assertIn("x.open(\"GET\", lang + \".traineddata\", false);", w)    # a synchronous request on the warm cache
        self.assertLess(start.index('mark("ocr ready")'), start.index('fetch(l + ".traineddata", {priority: "low"})'))
        self.assertIn('"eng.traineddata"', w[w.index("const prefetch"):w.index("// The OCR languages")])   # B4

    def test_the_worker_unpacks_the_package_pyc_only_for_the_python_that_made_them(self):
        w = (self.WEB / "worker.js").read_text(encoding="utf-8")
        start = w[w.index("function startHeavy"):w.index("const ready = ")]
        self.assertLess(start.index('py.loadPackage(["numpy"'), start.index("await unpackSitePyc(py, build);"))
        fn = w[w.index("async function unpackSitePyc"):w.index("// The heavy part")]
        self.assertIn("build.python", fn)
        self.assertIn("build.pyc_tag", fn)
        self.assertIn('extractDir: "/"', fn)
        self.assertIn('"site-pyc.zip" + V', w[w.index("const prefetch"):w.index("// The OCR languages")])

    def test_the_page_keeps_and_shows_the_list_of_the_last_visit(self):
        h = (self.WEB / "index.html").read_text(encoding="utf-8")
        self.assertIn("function showSnapshot()", h)
        self.assertIn('if (!keepSnapshot) saveSnapshot(items);', h)
        self.assertRegex(h, r"function startWorker\(\) \{\n  showSnapshot\(\);")
        self.assertIn('snap.build !== "__BUILD__"', h)             # a list of another build is not shown
        self.assertRegex(h, r'for \(const el of document.querySelectorAll\("#home input, #home button"\)\) el.disabled = true;')


class NumberFieldTest(unittest.TestCase):
    def test_number_fields_are_styled_as_the_other_fields(self):
        """The settings form makes number inputs; they had the small default look of the browser."""
        css = (Path(__file__).resolve().parent.parent / "web" / "index.html").read_text(encoding="utf-8")
        self.assertIn("input[type=text], input[type=number], input[type=search], select {", css)
        self.assertIn(".rows input[type=number] { width: 100%; }", css)


if __name__ == "__main__":
    unittest.main()
