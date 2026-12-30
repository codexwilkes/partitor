# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Nathan Wilkes
"""Tests for the library, safe builds and partial builds.

Needs the venv packages (numpy, opencv, pymupdf, PyYAML); without them every test
is skipped. Run with the venv interpreter:

    venv/bin/python3 -m unittest -v tests/test_library.py

Shared helpers: tests/support.py.
"""
import argparse
import builtins
import contextlib
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

from support import (  # noqa: E402,F401
    LIB,
    SRC,
    build,
    cli_items,
    cli_parts,
    console,
    cv2,
    make_score_pdf,
    mock_attr,
    needs_deps,
    np,
    package_holders,
    pt,
    pymupdf,
    setUpModule,
    tearDownModule,
)


@needs_deps
class TestSafeBuild(unittest.TestCase):
    """A build writes parts.new/ and replaces parts/ only when it succeeds."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.item = Path(self.tmp.name, "2026-10-0004-x")
        self.item.mkdir()
        pt.save_item(self.item, {"id": "2026-10-0004", "slug": "x", "composer": "Schein",
                                 "title": "Nun", "parts": ["A"], "layout": {}})
        (self.item / "2026-10-0004-source.pdf").write_bytes(b"%PDF")
        self.real = build.cmd_build
        self.mode = "ok"
        self.calls = 0
        build.cmd_build = self.fake

    def tearDown(self):
        build.cmd_build = self.real
        self.tmp.cleanup()

    def fake(self, ns):
        self.calls += 1
        d = Path(ns.parts_dir)
        d.mkdir(exist_ok=True)
        (d / f"01-a-gen{self.calls}.pdf").write_bytes(b"x")
        if self.mode == "fail":
            return 1
        if self.mode == "kill":
            raise KeyboardInterrupt
        build.LAST_BUILD.clear()
        build.LAST_BUILD.append({"part": "A", "pages": 2, "content_pages": 2, "staff_mm": 6.0,
                              "staff_max_mm": 6.0, "width_mm": 6.0, "gap": 10.0,
                              "file": f"01-a-gen{self.calls}.pdf"})
        return 0

    def names(self, sub="parts"):
        d = self.item / sub
        return sorted(p.name for p in d.iterdir()) if d.is_dir() else None

    def build(self):
        before = self.calls
        with open(os.devnull, "w") as dn, contextlib.redirect_stdout(dn):
            rc = build.run_build(self.item)
        self.assertEqual(self.calls, before + 1)         # run_build reached the fake cmd_build
        return rc

    def test_first_build_makes_parts_and_no_stage(self):
        self.assertEqual(self.build(), 0)
        self.assertEqual(self.names(), ["01-a-gen1.pdf"])
        self.assertIsNone(self.names("parts.new"))
        self.assertIsNone(self.names("parts.prev"))
        self.assertEqual(pt.load_item(self.item)["built"]["parts"][0]["file"], "01-a-gen1.pdf")

    def test_second_build_keeps_the_set_before_and_drops_the_older(self):
        self.build()
        self.build()
        self.assertEqual(self.names(), ["01-a-gen2.pdf"])
        self.assertEqual(self.names("parts.prev"), ["01-a-gen1.pdf"])
        self.build()
        self.assertEqual(self.names("parts.prev"), ["01-a-gen2.pdf"])      # one generation back

    def test_failed_build_leaves_parts_and_built_as_they_were(self):
        self.build()
        self.mode = "fail"
        self.assertEqual(self.build(), 1)
        self.assertEqual(self.names(), ["01-a-gen1.pdf"])
        self.assertEqual(self.names("parts.new"), ["01-a-gen2.pdf"])        # partial, for a look
        self.assertEqual(pt.load_item(self.item)["built"]["parts"][0]["file"], "01-a-gen1.pdf")
        self.mode = "ok"                                                     # the next build cleans up
        self.build()
        self.assertEqual(self.names(), ["01-a-gen3.pdf"])
        self.assertIsNone(self.names("parts.new"))

    def test_killed_build_leaves_parts(self):
        self.build()
        self.mode = "kill"
        with self.assertRaises(KeyboardInterrupt):
            self.build()
        self.assertEqual(self.names(), ["01-a-gen1.pdf"])

    def test_recover_after_a_stop_between_the_renames(self):
        self.build()
        self.build()
        os.replace(self.item / "parts", self.item / "gone")      # parts missing, prev + stage left
        (self.item / "parts.new").mkdir()
        with open(os.devnull, "w") as dn, contextlib.redirect_stdout(dn):
            pt.recover_parts(self.item)
        self.assertEqual(self.names(), ["01-a-gen1.pdf"])

@needs_deps
class TestPartialBuild(unittest.TestCase):
    """A build of some parts replaces only those; the other files stay."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.item = Path(self.tmp.name, "2026-10-0004-x")
        self.item.mkdir()
        self.tail = "-Schein-Nun--2026-10-0004"
        names = ["A", "B", "C"]
        pt.save_item(self.item, {"id": "2026-10-0004", "slug": "x", "composer": "Schein",
                                 "title": "Nun", "parts": names, "groups": {"G": ["B", "C"]},
                                 "layout": {}})
        (self.item / "2026-10-0004-source.pdf").write_bytes(b"%PDF")
        self.real = build.cmd_build
        self.gen = 0
        self.asked = []
        self.folds: set = set()                                # parts that get fold-out files
        build.cmd_build = self.fake
        self.build()                                           # the first, full build

    def tearDown(self):
        build.cmd_build = self.real
        self.tmp.cleanup()

    def fake(self, ns):
        """A build that writes one file per part asked for (all when only is None)."""
        self.gen += 1
        self.asked.append(ns.only)
        d = Path(ns.parts_dir)
        d.mkdir(exist_ok=True)
        build.LAST_BUILD.clear()
        data = pt.load_item(self.item)
        for num, nm in pt.build_names(data):
            if ns.only and nm not in ns.only:
                continue
            fn = pt.part_file_name(num, nm, ns.tail)
            (d / fn).write_bytes(f"g{self.gen}".encode())            # the generation is the content
            (d / fn.replace(".pdf", "-11x17.pdf")).write_bytes(f"g{self.gen}".encode())
            rec = {"part": nm, "pages": 2, "content_pages": 2, "staff_mm": 6.0,
                   "staff_max_mm": 6.0, "width_mm": 6.0, "gap": 10.0,
                   "file": fn, "large": fn.replace(".pdf", "-11x17.pdf")}
            if nm in self.folds:
                stem = fn[:-4]
                more = {"foldout": f"{stem}-foldout-sheets.pdf", "flaps": f"{stem}-foldout-flaps.pdf",
                        "assemble": f"{stem}-assemble.txt", "large_flaps": f"{stem}-foldout-flaps-11x17.pdf"}
                for f in more.values():
                    (d / f).write_bytes(f"g{self.gen}".encode())
                rec.update(foldouts=1, **more)
            build.LAST_BUILD.append(rec)
        return 0

    def build(self, only=None):
        before = len(self.asked)
        with open(os.devnull, "w") as dn, contextlib.redirect_stdout(dn):
            rc = build.run_build(self.item, only)
        self.assertEqual(len(self.asked), before + 1)    # run_build reached the fake cmd_build
        return rc

    def files(self, sub="parts"):
        return sorted(p.name for p in (self.item / sub).iterdir())

    def gens(self, sub="parts"):
        """{part file: generation that wrote it}, large copies left out."""
        return {f.split("--")[0]: (self.item / sub / f).read_text()
                for f in self.files(sub) if "11x17" not in f}

    def test_a_partial_build_keeps_the_fold_out_files_of_the_other_parts(self):
        """0.8.37: keep_other_parts copied `file` and `large` only; the fold-out sheet, flap and
        assembly files of the other parts were lost, while their records still named them."""
        self.folds = {"C"}
        self.build()                                           # full: C gets its fold-out files
        c_files = [f for f in self.files() if f.startswith("03-c-")]
        self.assertEqual(len(c_files), 6, c_files)
        self.build(["A"])
        self.assertEqual(self.asked[-1], ["A"])                # a partial build, not a full one
        self.assertEqual([f for f in self.files() if f.startswith("03-c-")], c_files)
        rec = {r["part"]: r for r in pt.load_item(self.item)["built"]["parts"]}["C"]
        for k in pt.PART_FILE_KEYS:
            self.assertTrue((self.item / "parts" / rec[k]).is_file(), k)

    def test_a_build_drops_the_pins_of_a_part_whose_lines_changed(self):
        """0.8.39: emit marks the record (pins_dropped) when the pins were made for other lines;
        run_build then removes the pins from the settings, keeps the breaks, and the mark."""
        d = pt.load_item(self.item)
        pt.apply_set(d, ["A:breaks=5"])
        pt.set_pins(d, "A", [3, 4], "old-lines")
        pt.set_pins(d, "B", [7], "old-lines")
        pt.save_item(self.item, d)
        real = self.fake

        def fake(ns):
            rc = real(ns)
            for r in build.LAST_BUILD:
                if r["part"] == "A":
                    r["pins_dropped"] = True
            return rc
        build.cmd_build = fake
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            build.run_build(self.item, ["A"])
        d = pt.load_item(self.item)
        self.assertIsNone(pt.part_pins(d, "A"))
        self.assertEqual(d["layout"]["parts"]["A"]["breaks"], [5])
        self.assertEqual(pt.part_pins(d, "B")["bars"], [7])               # another part: kept
        self.assertFalse(any("pins_dropped" in r for r in d["built"]["parts"]))
        self.assertIn("A: the systems changed", out.getvalue())

    def test_set_pins_and_part_pins(self):
        d = {"layout": {}}
        pt.set_pins(d, "A", [9, 3, 3], "sig")
        self.assertEqual(pt.part_pins(d, "A"), {"bars": [3, 9], "lines": "sig"})
        pt.set_pins(d, "A", [])
        self.assertIsNone(pt.part_pins(d, "A"))
        self.assertEqual(d["layout"], {})                                 # nothing empty is left

    def test_a_missing_fold_out_file_makes_the_build_whole(self):
        self.folds = {"C"}
        self.build()
        next(f for f in (self.item / "parts").iterdir() if f.name.endswith("-assemble.txt")).unlink()
        self.build(["A"])
        self.assertIsNone(self.asked[-1])                      # a set that cannot keep C: built whole

    def test_part_file_keys_name_every_file_of_a_record(self):
        """Every file a build or repage records (render_plan, large_copies) is a PART_FILE_KEY."""
        import re
        src = "".join(Path(SRC).parent.joinpath("partitor", m + ".py").read_text(encoding="utf-8")
                      for m in ("build", "render", "cli_items"))
        named = set(re.findall(r'"(\w+)": (?:LAST_RENDER\["\w+"\]|fn\.name|large_copy\()', src))
        named |= {"large", "large_flaps"}
        self.assertTrue({"file", "foldout", "flaps", "assemble"} <= named, named)
        self.assertTrue(named - {"foldouts"} <= set(pt.PART_FILE_KEYS), named - set(pt.PART_FILE_KEYS))

    def test_only_the_asked_parts_are_new_and_the_others_stay(self):
        self.build()                                           # full again: generation 2 everywhere
        self.assertEqual(set(self.gens().values()), {"g2"})
        self.assertEqual(self.build(["B"]), 0)
        self.assertEqual(self.gens(), {"01-a-Schein-Nun": "g2", "02-b-Schein-Nun": "g3",
                                       "03-c-Schein-Nun": "g2", "04-g-Schein-Nun": "g2"})
        self.assertEqual(len(self.files()), 8)                 # four parts, four large copies
        self.assertEqual(self.asked[-1], ["B"])
        built = pt.load_item(self.item)["built"]["parts"]
        self.assertEqual([r["part"] for r in built], ["A", "B", "C", "G"])    # file order kept
        self.assertEqual(set(self.gens("parts.prev").values()), {"g2"})       # the whole old set
        self.assertEqual(len(self.files("parts.prev")), 8)
        self.assertIsNone(pt.load_item(self.item).get("pending"))

    def test_pending_of_the_built_parts_goes_the_others_stay(self):
        d = pt.load_item(self.item)
        pt.mark_pending(d, "B:gap", "A:pages", "paper")
        pt.save_item(self.item, d)
        self.build(["B"])
        self.assertEqual(pt.load_item(self.item)["pending"], ["A:pages", "paper"])
        self.build(["A"])
        self.assertEqual(pt.load_item(self.item)["pending"], ["paper"])
        self.build()
        self.assertNotIn("pending", pt.load_item(self.item))

    def test_a_group_alone(self):
        self.build(["G"])
        self.assertEqual(self.asked[-1], ["G"])
        self.assertEqual(sorted(self.gens().values()), ["g1", "g1", "g1", "g2"])

    def test_a_changed_file_name_builds_everything(self):
        d = pt.load_item(self.item)
        d["title"] = "Neu"
        pt.save_item(self.item, d)
        self.build(["A"])
        self.assertIsNone(self.asked[-1])                      # whole set: the others' names change
        self.assertTrue(all("Neu" in f for f in self.files()))

    def test_a_missing_file_builds_everything(self):
        os.unlink(self.item / "parts" / pt.load_item(self.item)["built"]["parts"][2]["file"])
        self.build(["A"])
        self.assertIsNone(self.asked[-1])

    def test_nothing_built_yet_builds_everything(self):
        shutil.rmtree(self.item / "parts")
        shutil.rmtree(self.item / "parts.prev", ignore_errors=True)
        d = pt.load_item(self.item)
        d.pop("built")
        pt.save_item(self.item, d)
        self.build(["A"])
        self.assertIsNone(self.asked[-1])
        self.assertEqual(len(self.files()), 8)

    def test_a_failed_partial_build_leaves_parts_as_they_were(self):
        before = self.files()
        build.cmd_build = lambda ns: self.asked.append(ns.only) or 1     # fails, and is seen
        self.assertEqual(self.build(["B"]), 1)
        self.assertEqual(self.asked[-1], ["B"])
        self.assertEqual(self.files(), before)

    def test_menu_r_with_words(self):
        calls = []
        real = cli_items.cmd_rebuild
        cli_items.cmd_rebuild = lambda ns: calls.append((ns.parts, ns.jobs)) or 0
        answers = iter(["r Trombones 2-3", "R", ""])
        real_in = builtins.input
        builtins.input = lambda prompt="": next(answers)
        try:
            with open(os.devnull, "w") as dn, contextlib.redirect_stdout(dn):
                pt.item_menu(self.item)
        finally:
            builtins.input = real_in
            cli_items.cmd_rebuild = real
        self.assertEqual(calls, [(["Trombones", "2-3"], None), ([], None)])

    def test_the_item_menu_sends_what_the_last_command_printed(self):
        """data.said (UX diagnostic A4): a page shows the result of a key that only prints (o, v,
        f), and the error of a command that stops with ERROR."""
        def fails(ns):
            print("building")
            pt._die("no paper for B")
        real = cli_items.cmd_rebuild
        cli_items.cmd_rebuild = fails
        said, keys = [], iter(["o", "r", "zz", ""])
        ui = dict(console._UI)
        console._UI["ask"] = lambda q: said.append(q.data["said"]) or next(keys)
        try:
            with open(os.devnull, "w") as dn, contextlib.redirect_stdout(dn), contextlib.redirect_stderr(dn):
                pt.item_menu(self.item)
        finally:
            console._UI.update(ui)
            cli_items.cmd_rebuild = real
        self.assertEqual(said[0], "")                                   # nothing before the first key
        self.assertIn("problem", said[1].lower())                       # o: the problem list
        self.assertTrue(said[2].startswith("building") and "ERROR: no paper for B" in said[2], said[2])
        self.assertIn("no key zz", said[3])


@needs_deps
class TestPartialBuildReal(unittest.TestCase):
    """The real engine on a 3-page synthetic score: parallel = serial, a build of one
    part gives the same part as a full build, pages without it are not analysed."""

    def test_workers_and_one_part_give_the_same_files(self):
        with tempfile.TemporaryDirectory() as tmp:
            one = Path(tmp, "page.pdf")
            make_score_pdf(str(one), systems=1, staves=2, labels=("Alto", "Bass"), title="")
            doc = pymupdf.open()
            for _ in range(3):
                doc.insert_pdf(pymupdf.open(str(one)))
            item = Path(tmp, "2026-10-0001-c-t")
            item.mkdir()
            doc.save(str(item / "2026-10-0001-source.pdf"))
            pt.save_item(item, {"id": "2026-10-0001", "slug": "c-t", "created": "2026-10-26"})
            quiet = contextlib.redirect_stdout(io.StringIO())
            env = os.environ.get("PARTITOR_JOBS")
            try:
                with quiet:
                    self.assertEqual(pt.run_detect(item, None, "T", "C D"), 0)
                    # Alto is on pages 1 and 3 only; page 2 has the staves of Bass alone
                    d = pt.load_item(item)
                    for e in d["systems"]:
                        if e["id"].startswith("p2."):
                            e["map"] = ["-", "Bass"]
                    pt.save_item(item, d)
                    os.environ["PARTITOR_JOBS"] = "1"
                    self.assertEqual(build.run_build(item), 0)
                    serial = self.sig(item)
                    os.environ["PARTITOR_JOBS"] = "2"
                    self.assertEqual(build.run_build(item), 0)
                    self.assertEqual(self.sig(item), serial)             # workers: the same files
                buf = io.StringIO()
                with contextlib.redirect_stdout(buf):
                    self.assertEqual(build.run_build(item, ["Alto"]), 0)
                self.assertIn("analysing 2 of 3 page(s)", buf.getvalue())   # page 2 only rests
                self.assertEqual(self.sig(item), serial)                 # Alto the same, Bass kept
            finally:
                if env is None:
                    os.environ.pop("PARTITOR_JOBS", None)
                else:
                    os.environ["PARTITOR_JOBS"] = env

    def test_a_short_name_reaches_the_group_part(self):
        """`Part:short=...` is in the labels of the group's later lines (the build
        passes it to finish_lines); without it the rule's form stands."""
        with tempfile.TemporaryDirectory() as tmp:
            one = Path(tmp, "page.pdf")
            make_score_pdf(str(one), systems=1, staves=2,
                           labels=("Alto Trombone", "Bass Trombone"), title="")
            doc = pymupdf.open()
            for _ in range(3):
                doc.insert_pdf(pymupdf.open(str(one)))
            item = Path(tmp, "2026-10-0001-c-t")
            item.mkdir()
            doc.save(str(item / "2026-10-0001-source.pdf"))
            pt.save_item(item, {"id": "2026-10-0001", "slug": "c-t", "created": "2026-10-26"})
            env = os.environ.get("PARTITOR_JOBS")
            os.environ["PARTITOR_JOBS"] = "1"
            try:
                with contextlib.redirect_stdout(io.StringIO()):
                    self.assertEqual(pt.run_detect(item, None, "T", "C D"), 0)
                    d = pt.load_item(item)
                    d["groups"] = {"Duo": list(d["parts"])}
                    self.assertEqual(d["parts"], ["Alto Trombone", "Bass Trombone"])
                    pt.save_item(item, d)
                    self.assertEqual(build.run_build(item, ["Duo"]), 0)
                    rule = self.text(item, "duo")
                    pt.apply_set(d, ["Alto Trombone:short=A. Tbn."])
                    pt.save_item(item, d)
                    self.assertEqual(build.run_build(item, ["Duo"]), 0)
                    own = self.text(item, "duo")
            finally:
                if env is None:
                    os.environ.pop("PARTITOR_JOBS", None)
                else:
                    os.environ["PARTITOR_JOBS"] = env
        self.assertIn("Alto Tro.", rule)
        self.assertNotIn("A. Tbn.", rule)
        self.assertIn("A. Tbn.", own)
        self.assertNotIn("Alto Tro.", own)
        self.assertIn("Bass Tro.", own)                      # the other staff keeps the rule

    @staticmethod
    def text(item, name):
        f = next(p for p in sorted((item / "parts").glob(f"*-{name}-*.pdf"))
                 if "11x17" not in p.name)
        return " ".join(pg.get_text() for pg in pymupdf.open(str(f)))

    @staticmethod
    def sig(item):
        import hashlib
        return {p.name: [hashlib.md5(pg.get_pixmap(dpi=40).samples).hexdigest()
                         for pg in pymupdf.open(str(p))]
                for p in sorted((item / "parts").glob("*.pdf"))}


@needs_deps
@needs_deps
class TestLatePartReal(unittest.TestCase):
    """The real engine on a score whose fullest system is not the label reference (0.48.0): the
    warning of the names that detect does not use, a new part from the later system, an analysis
    again that keeps it, and a build that stops on a map name that is not a part."""

    def answer(self, fn, answers, *args):
        left, buf = list(answers), io.StringIO()
        ui = dict(console._UI)
        console._UI["ask"] = lambda q: left.pop(0) if left else (_ for _ in ()).throw(EOFError)
        try:
            with contextlib.redirect_stdout(buf):
                rc = fn(*args)
        finally:
            console._UI.update(ui)
        self.assertEqual(left, [])
        return rc, buf.getvalue()

    def test_a_new_part_from_a_later_system_survives_an_analysis_again(self):
        from support import make_late_part_pdf
        with tempfile.TemporaryDirectory() as tmp:
            item = Path(tmp, "2026-10-0001-c-t")
            item.mkdir()
            make_late_part_pdf(str(item / "2026-10-0001-source.pdf"))
            pt.save_item(item, {"id": "2026-10-0001", "slug": "c-t", "created": "2026-10-30"})
            rc, out = self.answer(pt.run_detect, [], item, None, "T", "C", "S1,S2,S3,S4,S5")
            self.assertEqual(rc, 0)
            self.assertIn("parts:  5 names given; the reference system p1.s1 has 3 staves; "
                          "names taken from labels", out)
            data = pt.load_item(item)
            self.assertEqual(data["parts"], ["Alto", "Tenor", "Bass"])
            self.assertEqual(data["systems"][1]["map"], ["?"] * 5)
            rc, out = self.answer(pt.choose_maps, ["n", "Chor", "1 2 3 4 4"], item)
            self.assertTrue(rc)
            self.assertEqual(pt.load_item(item)["parts"], ["Alto", "Tenor", "Bass", "Chor"])
            rc, out = self.answer(pt.reanalyse, [], item)
            self.assertEqual(rc, 0)
            self.assertNotIn("names given", out)                 # the names of p1.s1 are used
            data = pt.load_item(item)
            self.assertEqual(data["parts"], ["Alto", "Tenor", "Bass", "Chor"])
            self.assertEqual((data["systems"][1]["map"], data["systems"][1]["why"]),
                             (["Alto", "Tenor", "Bass", "Chor", "Chor"], "earlier answer"))
            self.assertEqual(cli_parts.open_systems(data), [])
            data["systems"][1]["map"][3] = "Gone"
            pt.save_item(item, data)
            rc, out = self.answer(build.run_build, [], item)
            self.assertNotEqual(rc, 0)
            self.assertIn("map:  p2.s1  (staff 4: 'Gone' is not a part)", out)
            self.assertFalse(list((item / "parts").glob("*.pdf")) if (item / "parts").is_dir() else [])

    def test_an_analysis_again_writes_the_score_once_with_the_choices_in_it(self):
        """A stop between the write of detect and the write with the operator's choices lost the groups and the cues."""
        from partitor import outfile
        with tempfile.TemporaryDirectory() as tmp:
            item = Path(tmp, "2026-10-0001-c-t")
            item.mkdir()
            make_score_pdf(str(item / "2026-10-0001-source.pdf"))
            pt.save_item(item, {"id": "2026-10-0001", "slug": "c-t", "created": "2026-10-30", "source": "x.pdf"})
            self.assertEqual(self.answer(pt.run_detect, [], item, None, "T", "C", "A,T,B")[0], 0)
            pt.save_item(item, {**pt.load_item(item), "groups": {"Low": ["T", "B"]}, "layout": {"gap": 12.0}})
            f = item / "2026-10-0001-score.yaml"
            before, seen, source = f.read_bytes(), [], pt.load_item(item)["source"]

            def stopped(*a, **k):                          # a kill after the analysis, before the choices go in
                seen.append(f.read_bytes())
                raise KeyboardInterrupt
            with mock.patch.object(cli_parts, "merge_item_keys", stopped), self.assertRaises(KeyboardInterrupt):
                self.answer(pt.reanalyse, [], item)
            self.assertEqual((seen, f.read_bytes()), ([before], before))
            writes, log = [], item / "2026-10-0001-history.jsonl"
            entries = log.read_bytes()
            real = outfile.write_text

            def spy(path, text, *a, **k):
                writes.append((Path(path).name, "Low" in text))
                return real(path, text, *a, **k)
            with mock.patch.object(outfile, "write_text", spy):
                self.assertEqual(self.answer(pt.reanalyse, [], item)[0], 0)
            self.assertEqual([w for w in writes if w[0] == f.name], [(f.name, True)])
            self.assertEqual(log.read_bytes(), entries)     # no choice changed: no entry (1.8.4: "saved: settings")
            data = pt.load_item(item)
            self.assertEqual((data["groups"], data["layout"], data["source"]), ({"Low": ["T", "B"]}, {"gap": 12.0}, source))
            with mock.patch("partitor.build.cmd_detect", lambda ns: 1):     # an analysis that fails changes nothing
                before = f.read_bytes()
                self.assertEqual(self.answer(pt.reanalyse, [], item)[0], 1)
                self.assertEqual(f.read_bytes(), before)


class TestLibrary(unittest.TestCase):
    """Library model and CLI (DESIGN.md §2, §3, §6)."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.share = Path(self.tmp.name, "share")
        (self.share / "inbox").mkdir(parents=True)
        (self.share / "library").mkdir()

    def tearDown(self):
        self.tmp.cleanup()

    def test_slugs(self):
        self.assertEqual(pt.slugify("Heinrich Schütz"), "heinrich-schuetz")
        self.assertEqual(pt.slugify("Maria, gegrüßet seist du"), "maria-gegruesset-seist-du")
        self.assertEqual(pt.slugify("Café"), "cafe")
        self.assertEqual(pt.make_slug("Johann Hermann Schein", "23. Komm, heiliger Geist"),
                         "schein-komm-heiliger-geist")
        self.assertEqual(pt.make_slug("", ""), "untitled")
        self.assertEqual(pt.slugify("Wie sich ein Vat'r erbarmet"), "wie-sich-ein-vatr-erbarmet")
        self.assertLessEqual(len(pt.slugify("word " * 40, 30)), 30)

    def test_ids(self):
        lib = self.share / "library"
        for n in ("2026-001-a", "2026-10-0007-b", "2025-030-c", "notes"):
            (lib / n).mkdir()
        # YYYY-MM-NNNN; the serial counts on through the year (old YYYY-NNN too)
        self.assertEqual(pt.next_id(lib, 2026, 11), "2026-11-0008")
        self.assertEqual(pt.next_id(lib, 2027, 1), "2027-01-0001")
        self.assertEqual(pt.resolve_id("7", 2026), (2026, None, 7))
        self.assertEqual(pt.resolve_id("2025-30", 2026), (2025, None, 30))
        self.assertEqual(pt.resolve_id("2026-10-0007", 2026), (2026, 10, 7))
        with self.assertRaises(ValueError):
            pt.resolve_id("x7", 2026)
        self.assertEqual(pt.find_item(lib, "2026-7").name, "2026-10-0007-b")
        self.assertEqual(pt.find_item(lib, "2025-30").name, "2025-030-c")      # old id
        self.assertEqual(pt.item_id(lib / "2026-10-0007-b"), "2026-10-0007")
        self.assertEqual(pt.piece_tag("Johann Hermann Schein", "11. Maria, gegrüßet"),
                         "Schein-Maria")
        self.assertEqual(pt.part_file_name(6, "Bass Trombone grosso", "-Schein-Maria--2026-10-0001"),
                         "06-bass-trombone-grosso-Schein-Maria--2026-10-0001.pdf")
        # P-216 (2026-12-10): punctuation of the title gives no hyphen of its own; the one `--` is the
        # separator before the id of the stable layout (LIBRARY-LAYOUT.md: scripts match *--<id>.pdf)
        self.assertEqual(pt.piece_tag("", "Sonate: Allegro? Zürich"), "Sonate")
        self.assertEqual(pt.piece_tag("J.-S. Bach", "Sonate: Allegro"), "Bach-Sonate")
        name = pt.part_file_name(1, "Alto: 1.", f"-{pt.piece_tag('', 'Sonate: Allegro? Zürich')}--2026-11-0001")
        self.assertEqual(name, "01-alto-1-Sonate--2026-11-0001.pdf")
        self.assertEqual(name.count("--"), 1)
        self.assertTrue(name.endswith("--2026-11-0001.pdf"))
        # old plain item files are renamed to <id>-<file> on first use
        old = lib / "2025-030-c"
        (old / "score.yaml").write_text("id: 2025-030\n")
        self.assertEqual(pt.load_item(old)["id"], "2025-030")
        self.assertTrue((old / "2025-030-score.yaml").is_file())
        self.assertFalse((old / "score.yaml").exists())

    def test_inbox_natural_order_and_meta(self):
        for n in ("b10.pdf", "b2.pdf", "notes.txt"):
            (self.share / "inbox" / n).write_bytes(b"%PDF-1.4\n")
        self.assertEqual([p.name for p in pt.inbox_pdfs(self.share)], ["b2.pdf", "b10.pdf"])
        pdf = Path(self.tmp.name, "IMSLP123-PMLP45-Schein_Banchetto_22.pdf")
        make_score_pdf(str(pdf))
        self.assertEqual(pt.suggest_meta(pdf)[0], "Schein Banchetto 22")

    def test_apply_set(self):
        data = {"title": "A", "layout": {}}
        ch = pt.apply_set(data, ["gap=12", "paper=a4", "pages=2", "title=B"])
        self.assertEqual(data["layout"], {"gap": 12.0, "paper": "a4", "page_count": 2})
        self.assertEqual(data["title"], "B")
        self.assertEqual(len(ch), 4)
        pt.apply_set(data, ["pages=auto"])
        self.assertNotIn("page_count", data["layout"])
        for bad in (["nokey=1"], ["paper=a3"], ["gap"], ["gutter=40"], ["pages=0"]):
            with self.subTest(bad=bad):
                before = dict(data["layout"])
                with self.assertRaises(ValueError):
                    pt.apply_set(data, bad)
                self.assertEqual(data["layout"], before)

    def test_apply_set_part_paper_and_binding(self):
        data = {"title": "A", "layout": {}, "parts": ["Trombones"]}
        pt.apply_set(data, ["Trombones:paper=letter", "Trombones:binding=12.7",
                            "Trombones:margin_side=8", "paper=ledger", "binding=0"])
        self.assertEqual(data["layout"]["paper"], "ledger")
        self.assertEqual(data["layout"]["binding"], 0.0)
        self.assertEqual(data["layout"][pt.PART_LAYOUT_KEY]["Trombones"],
                         {"paper": "letter", "binding": 12.7, "margin_side": 8.0})
        pt.apply_set(data, ["Trombones:foldside=left", "Trombones:foldouts=on"])
        self.assertEqual(data["layout"][pt.PART_LAYOUT_KEY]["Trombones"]["foldside"], "left")
        for bad in (["Trombones:paper=a3"], ["Trombones:binding=x"], ["Trombones:binding=-2"],
                    ["Trombones:foldside=up"], ["foldside=up"]):
            with self.subTest(bad=bad):
                before = repr(data["layout"])
                with self.assertRaises(ValueError):
                    pt.apply_set(data, bad)
                self.assertEqual(repr(data["layout"]), before)

    def test_apply_set_group_labels(self):
        data = {"title": "A", "layout": {}, "parts": ["Alto", "Basso"], "groups": {"Trombones": ["Alto", "Basso"]}}
        pt.apply_set(data, ["Trombones:group_labels=first"])
        self.assertEqual(data["layout"][pt.PART_LAYOUT_KEY]["Trombones"], {"group_labels": "first"})
        self.assertIn("group_labels", pt.PART_SET_KEYS)
        pt.apply_set(data, ["Trombones:group_labels=none"])
        self.assertEqual(data["layout"][pt.PART_LAYOUT_KEY]["Trombones"]["group_labels"], "none")
        self.assertEqual(pt.LAYOUT_DEFAULTS["group_labels"], "all")      # key missing = the old output
        with self.assertRaises(ValueError):
            pt.apply_set(data, ["Trombones:group_labels=some"])
        self.assertEqual(data["layout"][pt.PART_LAYOUT_KEY]["Trombones"]["group_labels"], "none")

    def test_apply_set_strip(self):
        data = {"title": "A", "layout": {}, "parts": ["Canto"]}
        pt.apply_set(data, ["Canto:strip=on"])
        self.assertEqual(data["layout"][pt.PART_LAYOUT_KEY]["Canto"], {"strip": "on"})
        self.assertIn("strip", pt.PART_SET_KEYS)
        self.assertEqual(pt.LAYOUT_DEFAULTS["strip"], "off")
        with self.assertRaises(ValueError):
            pt.apply_set(data, ["Canto:strip=yes"])
        pt.apply_set(data, ["Canto:strip=off"])
        self.assertEqual(pt.part_layout(data, "Canto")["strip"], "off")

    def test_expand_contract_ladder(self):
        def d(pages, staff, smax, gap=10.0):
            return {"layout": {"gap": gap},
                    "built": {"parts": [{"pages": pages, "staff_mm": staff,
                                         "staff_max_mm": smax}]}}
        self.assertEqual(pt.step_size(d(2, 6.0, 7.0), True)[0], ["pages=3"])
        self.assertEqual(pt.step_size(d(2, 7.0, 7.0), True)[0], ["gap=11.0"])
        with self.assertRaises(ValueError):
            pt.step_size(d(2, 7.0, 7.0, gap=pt.GAP_MAX), True)
        self.assertEqual(pt.step_size(d(3, 7.0, 7.0), False)[0], ["pages=2"])
        self.assertEqual(pt.step_size(d(1, 7.0, 7.0), False)[0], ["gap=9.0"])
        with self.assertRaises(ValueError):
            pt.step_size(d(1, 7.0, 7.0, gap=7.0), False)

    def test_apply_set_short_name(self):
        data = {"parts": ["Alto", "Org R", "Continuo"], "skip": ["Org R"],
                "groups": {"Trbs": ["Alto"]}, "layout": {}}
        self.assertEqual(pt.apply_set(data, ["Alto:short=A. Tbn."]), ["Alto:short: auto -> A. Tbn."])
        self.assertEqual(data["layout"]["parts"], {"Alto": {"short": "A. Tbn."}})
        # a part not extracted on its own (a group member) can have one too
        pt.apply_set(data, ["Org R:short=Org."])
        self.assertEqual(data["layout"]["parts"]["Org R"], {"short": "Org."})
        self.assertEqual(pt.apply_set(data, ["Alto:short=auto"]), ["Alto:short: A. Tbn. -> auto"])
        self.assertNotIn("Alto", data["layout"]["parts"])          # back to the rule, nothing kept
        for bad in (["Nobody:short=x"], ["short=x"], ["Alto:short=" + "x" * 25],
                    ["Alto:short=a\nb"]):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                pt.apply_set(data, bad)
        self.assertIn("short", pt.PART_SET_KEYS)

    def test_short_name_follows_a_rename(self):
        data = {"parts": ["S", "A", "Org R"], "layout": {"parts": {"A": {"short": "Alt."}}},
                "systems": [{"map": ["S", "A", "Org R"], "clefs": ["G", "C3", "G"]}]}
        self.assertEqual(pt.apply_part_ops(data, "2=Altus"), "")
        self.assertEqual(data["layout"]["parts"], {"Altus": {"short": "Alt."}})

    def test_a_joined_part_leaves_no_settings_for_the_next_part_of_that_name(self):
        """Alto (2 pages) joined into the Tenor, then the Bass renamed to Alto: it had 2 pages too."""
        data = {"parts": ["Alto", "Tenor", "Bass"], "layout": {"gap": 8, "parts": {"Alto": {"pages": 2}, "Tenor": {"pages": 3}}},
                "systems": [{"map": ["Alto", "Tenor", "Bass"]}]}
        self.assertEqual(pt.apply_part_ops(data, "1+2"), "")
        self.assertEqual(pt.apply_part_ops(data, "2=Alto"), "")
        self.assertEqual(data["layout"], {"gap": 8, "parts": {"Tenor": {"pages": 3}}})
        data = {"parts": ["Alto", "Tenor"], "layout": {"parts": {"Alto": {"pages": 2}}}, "systems": []}
        self.assertEqual(pt.apply_part_ops(data, "1+2"), "")
        self.assertEqual(data["layout"], {})

    def test_short_menu_sets_and_clears(self):
        item = self.item_with_choice()
        data = pt.load_item(item)
        data["groups"] = {"Low": ["Tenor", "Bass"]}
        pt.save_item(item, data)
        env = {"PARTITOR_LIBRARY": str(self.share)}
        with mock.patch.dict(os.environ, env):
            _, out = self.quiet_input(["1", "Te.", "", ""], cli_parts.short_menu, data)
        self.assertEqual(pt.load_item(item)["layout"]["parts"], {"Tenor": {"short": "Te."}})
        self.assertIn("Tenor: Ten.  (rule)", out)             # shown by the rule first
        self.assertIn("Tenor: Te.  (by hand)", out)
        data = pt.load_item(item)
        with mock.patch.dict(os.environ, env):
            self.quiet_input(["Tenor", "auto", ""], cli_parts.short_menu, data)
        self.assertNotIn("parts", pt.load_item(item).get("layout") or {})

    def test_item_menu_key_h_sets_a_short_name(self):
        item = self.item_with_choice()
        data = pt.load_item(item)
        data["groups"] = {"Low": ["Tenor", "Bass"]}
        pt.save_item(item, data)
        with mock.patch.dict(os.environ, {"PARTITOR_LIBRARY": str(self.share)}):
            self.quiet_input(["h", "2", "B.", "", ""], pt.item_menu, item)
        self.assertEqual(pt.load_item(item)["layout"]["parts"], {"Bass": {"short": "B."}})

    def menu(self, item, *answers):
        """item_menu with typed answers; every one must be used. -> the output."""
        left = list(answers)
        real = builtins.input
        builtins.input = lambda prompt="": left.pop(0)
        buf = io.StringIO()
        try:
            with mock.patch.dict(os.environ, {"PARTITOR_LIBRARY": str(self.share)}), \
                    contextlib.redirect_stdout(buf), contextlib.redirect_stderr(buf):
                pt.item_menu(item)
        finally:
            builtins.input = real
        self.assertEqual(left, [])
        return buf.getvalue()

    def item_with_layout(self, layout):
        item = self.item_with_choice()
        data = pt.load_item(item)
        data["layout"] = layout
        pt.save_item(item, data)
        return item

    def test_item_menu_part_prompt_uses_the_part_file_numbers(self):
        item = self.item_with_choice()
        data = pt.load_item(item)
        data["parts"], data["skip"] = ["Canto", "Alto", "Bass"], ["Alto"]
        data.pop("groups", None)
        pt.save_item(item, data)
        out = self.menu(item, "l", "2", "3", "a4", "", "")      # 2 is not extracted
        self.assertIn("1 Canto  3 Bass", out)
        self.assertIn("no part 2", out)
        self.assertEqual(pt.load_item(item)["layout"]["parts"], {"Bass": {"paper": "a4"}})

    def test_item_menu_l_enter_keeps_the_page_count_of_a_part(self):
        layout = {"paper": "a4", "parts": {"Bass": {"page_count": 4}}}
        item = self.item_with_layout(layout)
        self.menu(item, "l Bass", "", "", "")
        data = pt.load_item(item)
        self.assertEqual(data["layout"], layout)        # no new override, pages=4 stays
        self.assertFalse(data.get("pending"))

    def test_item_menu_l_enter_keeps_the_values_of_all_parts(self):
        layout = {"paper": "a4", "page_count": 4, "parts": {"Bass": {"page_count": 2}}}
        item = self.item_with_layout(layout)
        out = self.menu(item, "l", "", "", "", "")
        self.assertEqual(pt.load_item(item)["layout"], layout)
        self.assertIn("Bass: own paper or pages", out)
        self.menu(item, "l all", "ledger", "", "")
        self.assertEqual(pt.load_item(item)["layout"], {**layout, "paper": "ledger"})

    def test_item_menu_l_sets_only_what_changed_for_one_part(self):
        item = self.item_with_layout({"paper": "a4"})
        self.menu(item, "l 3", "", "2", "")             # 3: the number of Bass
        self.assertEqual(pt.load_item(item)["layout"]["parts"], {"Bass": {"page_count": 2}})
        self.menu(item, "l ten", "LETTER", "", "")      # the start of a name
        self.assertEqual(pt.load_item(item)["layout"]["parts"]["Tenor"], {"paper": "letter"})

    def test_item_menu_l_bad_value_or_q_saves_nothing(self):
        item = self.item_with_layout({"paper": "a4"})
        for answers in (("ledger", "100"), ("a3", ""), ("ledger", "many"), ("ledger", "q")):
            with self.subTest(answers=answers):
                self.menu(item, "l Bass", *answers, "")
                self.assertEqual(pt.load_item(item)["layout"], {"paper": "a4"})
        self.menu(item, "l Bass", "q", "")
        self.assertEqual(pt.load_item(item)["layout"], {"paper": "a4"})

    def test_item_menu_e_c_l_take_a_part_or_ask(self):
        from partitor import cli_main
        item = self.item_with_choice()
        for key, name in (("e", "cmd_expand"), ("c", "cmd_contract")):
            with self.subTest(key=key), mock.patch.object(cli_main, name) as run:
                self.menu(item, f"{key} Tenor", f"{key} all", key, "3", "")
                self.assertEqual([c.args[0].part for c in run.call_args_list], ["Tenor", None, "Bass"])

    def test_item_menu_wrong_part_changes_nothing(self):
        from partitor import cli_main
        item = self.item_with_choice()
        for line in ("e Oboe", "c 1-2", "l Oboe"):
            with self.subTest(line=line), mock.patch.object(cli_main, "cmd_expand") as e, \
                    mock.patch.object(cli_main, "cmd_contract") as c, \
                    mock.patch.object(cli_main, "layout_menu") as lay:
                out = self.menu(item, line, "")
                self.assertIn("part:", out)
                self.assertEqual((e.call_count, c.call_count, lay.call_count), (0, 0, 0))

    def test_item_menu_reused_letters_do_their_new_job(self):
        from partitor import cli_main
        item = self.item_with_choice()
        names = ("cmd_meta", "cmd_parts", "cmd_bars", "cmd_analyse", "cmd_pages")
        for line, want in (("t", "cmd_meta"), ("p", "cmd_parts"), ("b", "cmd_bars"),
                           ("a", "cmd_analyse"), ("m Bass", "cmd_pages")):
            with self.subTest(line=line):
                patches = {n: mock.DEFAULT for n in names}
                with mock.patch.multiple(cli_main, **patches) as got:
                    self.menu(item, line, *([""] if line.startswith("m") else []), "")
                self.assertEqual([n for n in names if got[n].called], [want])

    def test_item_menu_names_an_unknown_key(self):
        item = self.item_with_choice()
        before = pt.load_item(item)
        out = self.menu(item, "y", "n", "")
        self.assertIn("no key y", out)
        self.assertIn("no key n", out)
        self.assertEqual(pt.load_item(item), before)

    def test_per_part_layout(self):
        data = {"parts": ["Canto", "Continuo"], "groups": {"Tutti": ["Canto"]},
                "layout": {"gap": 10.0},
                "built": {"parts": [
                    {"part": "Canto", "pages": 2, "staff_mm": 7.0, "staff_max_mm": 7.0},
                    {"part": "Continuo", "pages": 3, "staff_mm": 6.0, "staff_max_mm": 7.0}]}}
        self.assertEqual(pt.step_size(data, False, "Continuo")[0], ["Continuo:pages=2"])
        self.assertEqual(pt.step_size(data, True, "Canto")[0], ["Canto:gap=11.0"])
        pt.apply_set(data, ["Continuo:pages=2", "Tutti:gap=9"])
        self.assertEqual(data["layout"]["parts"], {"Continuo": {"page_count": 2},
                                                   "Tutti": {"gap": 9.0}})
        self.assertEqual(data["layout"]["gap"], 10.0)          # item value unchanged
        self.assertEqual(pt.part_layout(data, "Tutti")["gap"], 9.0)
        pt.apply_set(data, ["Continuo:pages=auto"])
        self.assertNotIn("Continuo", data["layout"]["parts"])
        for bad in (["Nobody:gap=9"], ["Canto:large=off"], ["Canto:title=x"]):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                pt.apply_set(data, bad)
        with self.assertRaises(ValueError):
            pt.step_size({"layout": {}}, True)

    def test_choose_maps_suggestion_and_numbers(self):
        item = self.share / "library" / "2026-001-x"
        item.mkdir()
        pt.save_item(item, {"id": "2026-001", "slug": "x", "parts": ["A", "B", "C"],
                            "systems": [
                                {"id": "p1.s1", "staves": 2, "map": ["?", "?"],
                                 "suggest": ["B", "C"]},
                                {"id": "p1.s2", "staves": 2, "map": ["?", "?"],
                                 "suggest": ["A", "B"]}]})
        answers = iter(["", "9 9", "1 0"])     # suggestion; bad; numbers with a drop
        real = builtins.input
        builtins.input = lambda prompt="": next(answers)
        try:
            with open(os.devnull, "w") as devnull, contextlib.redirect_stdout(devnull):
                self.assertTrue(pt.choose_maps(item))
        finally:
            builtins.input = real
        maps = [s["map"] for s in pt.load_item(item)["systems"]]
        self.assertEqual(maps, [["B", "C"], ["A", "-"]])
        self.assertEqual(pt.item_status(pt.load_item(item)), "ready to build")

    def test_system_cut_and_set_join(self):
        item = self.share / "library" / "2026-004-j"
        item.mkdir()
        pt.save_item(item, {"id": "2026-004", "slug": "j", "parts": ["A", "B"],
                            "systems": [{"id": "p5.s1", "staves": 4, "map": ["?"] * 4},
                                        {"id": "p5.s2", "staves": 13, "map": ["B"] * 13},
                                        {"id": "p6.s1", "staves": 17, "map": ["B"] * 17}]})
        data = pt.load_item(item)
        self.assertEqual(pt.system_cut(data, "p5.s1"), "p5:4")
        self.assertEqual(pt.system_cut(data, "p5.s2"), "")        # nothing below it
        self.assertEqual(pt.system_cut(data, "p6.s1"), "")
        self.assertEqual(pt.system_cut(data, "p9.s1"), "")
        self.assertEqual(pt.system_cut(data, "nonsense"), "")
        self.assertEqual(pt.set_join(item, "p5:4"), "")
        self.assertEqual(pt.set_join(item, "p2:3"), "")
        self.assertEqual(pt.load_item(item)["system_joins"], ["p2:3", "p5:4"])   # page order
        self.assertIn("already", pt.set_join(item, "p5:4"))
        self.assertIn("not a join", pt.set_join(item, "5:4"))
        self.assertEqual(pt.set_join(item, "p5:4", False), "")
        self.assertIn("not joined", pt.set_join(item, "p5:4", False))
        self.assertEqual(pt.set_join(item, "p2:3", False), "")
        self.assertNotIn("system_joins", pt.load_item(item))

    def drop_item(self):
        item = self.share / "library" / "2026-006-d"
        item.mkdir()
        sysd = lambda i, m, **kw: {"id": i, "staves": 2, "map": m, "clefs": ["G2", "F4"],   # noqa: E731
                                   "bars": 4, "widths": [20.0] * 4, **kw}
        pt.save_item(item, {"id": "2026-006", "slug": "d", "parts": ["A", "B"],
                            "systems": [sysd("p1.s1", ["A", "B"]), sysd("p1.s2", ["A", "B"]),
                                        sysd("p1.s3", ["A", "B"])]})
        return item

    def test_set_drop_and_undrop(self):
        item = self.drop_item()
        self.assertEqual(pt.set_drop(item, ["p1.s1", "p1.s2"]), "")
        data = pt.load_item(item)
        self.assertEqual(data["systems_drop"], ["p1.s1", "p1.s2"])
        self.assertEqual(data["systems"][0]["map"], ["-", "-"])
        self.assertEqual(data["systems"][2]["bar"], 1)               # the count starts here
        self.assertIn("systems left out", data["pending"])
        self.assertIn("dropped already", pt.set_drop(item, ["p1.s1"]))
        self.assertIn("no such system", pt.set_drop(item, ["p9.s1"]))
        self.assertEqual(pt.set_drop(item, ["p1.s2"], False), "")
        data = pt.load_item(item)
        self.assertEqual(data["systems_drop"], ["p1.s1"])
        self.assertEqual(data["systems"][1]["map"], ["?", "?"])
        self.assertEqual(data["systems"][1]["suggest"], ["A", "B"])   # the map of a like system
        self.assertEqual(data["systems"][2]["bar"], 5)
        self.assertIn("is not dropped", pt.set_drop(item, ["p1.s2"], False))
        self.assertEqual(pt.set_drop(item, ["p1.s1"], False), "")
        self.assertNotIn("systems_drop", pt.load_item(item))

    def test_dropped_systems_survive_a_new_analysis(self):
        item = self.drop_item()
        self.assertEqual(pt.set_drop(item, ["p1.s1"]), "")
        keep = pt.load_item(item)
        fresh = {"id": "2026-006", "slug": "d", "parts": ["A", "B"],
                 "systems": [{"id": "p1.s1", "staves": 2, "map": ["A", "B"], "clefs": ["G2", "F4"],
                              "bars": 4, "widths": [20.0] * 4},
                             {"id": "p1.s2", "staves": 2, "map": ["A", "B"], "clefs": ["G2", "F4"],
                              "bars": 4, "widths": [20.0] * 4}]}
        pt.save_item(item, fresh)
        data = pt.merge_item_keys(item, keep, again=True)
        self.assertEqual(data["systems_drop"], ["p1.s1"])
        self.assertEqual(data["systems"][0]["map"], ["-", "-"])
        self.assertEqual(data["systems"][1]["bar"], 1)

    def test_reference_names_skips_dropped_systems(self):
        """0.8.69: the first systems were dropped (map '-' for every staff) and tied with the
        others on the staff count: the names for detect were '-,-,-,-' and an analysis
        again left every system out."""
        parts = ["Violin", "Trombone", "Staff 3", "Continuo"]
        sysd = lambda i, m: {"id": i, "staves": 4, "map": m}                 # noqa: E731
        data = {"parts": parts, "systems": [sysd("p1.s1", ["-"] * 4), sysd("p1.s2", ["-"] * 4),
                                            sysd("p1.s3", parts), sysd("p1.s4", parts)]}
        self.assertEqual(cli_parts.reference_names(data), ",".join(parts))
        data["systems"][2]["map"] = ["Violin", "Trombone", "-", "Continuo"]   # a staff left out
        self.assertEqual(cli_parts.reference_names(data), "Violin,Trombone,-,Continuo")

    def test_reference_names_falls_back_to_the_parts_when_all_are_dropped_or_unsure(self):
        parts = ["A", "B"]
        sysd = lambda i, m: {"id": i, "staves": 2, "map": m}                 # noqa: E731
        self.assertEqual(cli_parts.reference_names(
            {"parts": parts, "systems": [sysd("p1.s1", ["-", "-"])]}), "A,B")
        self.assertEqual(cli_parts.reference_names(
            {"parts": parts, "systems": [sysd("p1.s1", ["?", "?"])]}), "A,B")

    def test_choose_maps_d_and_all_zeros_drop_without_a_suggestion(self):
        item = self.share / "library" / "2026-007-e"
        item.mkdir()
        q = lambda i: {"id": i, "staves": 2, "map": ["?", "?"], "clefs": ["G2", "F4"],  # noqa: E731
                       "bars": 4, "widths": [20.0] * 4}
        pt.save_item(item, {"id": "2026-007", "slug": "e", "parts": ["A", "B"],
                            "systems": [q("p1.s1"), q("p1.s2"), q("p1.s3")]})
        answers = iter(["d", "0 0", "1 2"])
        real = builtins.input
        builtins.input = lambda prompt="": next(answers)
        try:
            with open(os.devnull, "w") as devnull, contextlib.redirect_stdout(devnull):
                self.assertTrue(pt.choose_maps(item))
        finally:
            builtins.input = real
        data = pt.load_item(item)
        self.assertEqual([s["map"] for s in data["systems"]], [["-", "-"], ["-", "-"], ["A", "B"]])
        self.assertEqual(data["systems_drop"], ["p1.s1", "p1.s2"])
        self.assertEqual(data["systems"][2]["bar"], 1)

    def test_choose_maps_b_takes_back_the_last_answer(self):
        item = self.share / "library" / "2026-007-b"
        item.mkdir()
        q = lambda i: {"id": i, "staves": 2, "map": ["?", "?"], "clefs": ["G2", "F4"],  # noqa: E731
                       "bars": 4, "widths": [20.0] * 4}
        pt.save_item(item, {"id": "2026-007", "slug": "b", "parts": ["A", "B"],
                            "systems": [q("p1.s1"), q("p1.s2")]})
        _, out = self.quiet_input(["b", "d", "b", "2 1", "1 2"], pt.choose_maps, item)
        data = pt.load_item(item)
        self.assertEqual([s["map"] for s in data["systems"]], [["B", "A"], ["A", "B"]])
        self.assertFalse(data.get("systems_drop"))                 # the drop was taken back
        self.assertIn("no answer before this one", out)            # on the first system

    def test_choose_maps_offers_b_from_the_second_system_on(self):
        item = self.share / "library" / "2026-007-c"
        item.mkdir()
        q = lambda i: {"id": i, "staves": 2, "map": ["?", "?"], "clefs": ["G2", "F4"],  # noqa: E731
                       "bars": 4, "widths": [20.0] * 4}
        pt.save_item(item, {"id": "2026-007", "slug": "c", "parts": ["A", "B"],
                            "systems": [q("p1.s1"), q("p1.s2")]})
        seen = []
        answers = iter(["1 2", "b", "1 2", "1 2"])
        ui = dict(console._UI)
        console._UI["ask"] = lambda x: seen.append(x) or next(answers)
        try:
            with contextlib.redirect_stdout(io.StringIO()):
                self.assertTrue(pt.choose_maps(item))
        finally:
            console._UI.update(ui)
        asked = [x for x in seen if x.key == "parts.staff_numbers"]
        self.assertEqual([x.data["back"] for x in asked], [False, True, False, True])
        self.assertEqual(["b = back" in x.prompt for x in asked], [False, True, False, True])

    def test_a_part_that_only_rests_is_not_called_unmapped(self):
        from partitor import build, model
        rest = object.__new__(model.RestRun)
        self.assertIn("only rests", build.why_no_part([rest]))
        self.assertEqual(build.why_no_part([]), "no staves mapped")

    def title_item(self, n=8, **top):
        item = self.share / "library" / f"2026-{n:03d}-t"
        item.mkdir()
        sysd = lambda i, page, **kw: {"id": i, "staves": 2, "map": ["A", "B"], "clefs": ["G2", "F4"],  # noqa: E731
                                      "bars": 4, "widths": [20.0] * 4, "geom": {"page": page}, **kw}
        pt.save_item(item, {"id": f"2026-{n:03d}", "slug": "t", "parts": ["A", "B"],
                            "systems": [sysd("p1.s1", 1, **top), sysd("p1.s2", 1), sysd("p1.s3", 1, title_above=True),
                                        sysd("p2.s1", 2)]})
        return item

    def test_systems_above_title(self):
        data = pt.load_item(self.title_item())
        self.assertEqual(pt.systems_above_title(data), ("p1.s3", ["p1.s1", "p1.s2"]))
        data["systems"][0]["restart"] = True              # a movement starts above: not another piece
        self.assertEqual(pt.systems_above_title(data), ("", []))
        data["systems"][0].pop("restart")
        data["systems"][2]["geom"]["page"] = 2            # the title on another page than the first system
        self.assertEqual(pt.systems_above_title(data), ("", []))
        data["systems"][2]["geom"]["page"] = 1
        data["systems"][2].pop("title_above")
        self.assertEqual(pt.systems_above_title(data), ("", []))
        data["systems"][2]["title_above"] = True
        data["systems"][0]["map"] = ["-", "-"]            # dropped already: only the other one is asked
        self.assertEqual(pt.systems_above_title(data), ("p1.s3", ["p1.s2"]))
        data["systems"][2]["title_above"] = False
        data["systems"][0]["title_above"] = True          # a title on the first system: nothing above
        self.assertEqual(pt.systems_above_title(data), ("", []))

    def ask_title(self, item, answer):
        real = builtins.input
        builtins.input = lambda prompt="": answer
        try:
            with open(os.devnull, "w") as devnull, contextlib.redirect_stdout(devnull):
                pt.offer_title_drop(item)
        finally:
            builtins.input = real
        return pt.load_item(item)

    def test_title_drop_is_asked_and_dropped_only_on_yes(self):
        item = self.title_item()
        data = self.ask_title(item, "")                   # Enter = no
        self.assertNotIn("systems_drop", data)
        self.assertEqual(data["title_asked"], ["p1.s3"])
        item = self.title_item(9)
        data = self.ask_title(item, "y")
        self.assertEqual(data["systems_drop"], ["p1.s1", "p1.s2"])
        self.assertEqual(data["systems"][2]["bar"], 1)
        self.assertEqual(self.ask_title(item, "y")["systems_drop"], ["p1.s1", "p1.s2"])   # asked once: no change

    def test_title_asked_once_and_note_for_runs_without_questions(self):
        item = self.title_item()
        data = pt.load_item(item)
        note = pt.title_drop_note(data)
        self.assertIn("--drop p1.s1 --drop p1.s2", note)
        self.assertIn("look at the proof", note)
        self.ask_title(item, "")
        self.assertEqual(pt.title_drop_note(pt.load_item(item)), "")

    def test_choose_maps_asks_about_the_title_first(self):
        item = self.title_item()
        answers = iter(["y"])
        real = builtins.input
        builtins.input = lambda prompt="": next(answers)
        try:
            with open(os.devnull, "w") as devnull, contextlib.redirect_stdout(devnull):
                self.assertTrue(pt.choose_maps(item))
        finally:
            builtins.input = real
        self.assertEqual(pt.load_item(item)["systems_drop"], ["p1.s1", "p1.s2"])

    def test_choose_maps_j_joins_and_asks_again(self):
        item = self.share / "library" / "2026-005-k"
        item.mkdir()
        pt.save_item(item, {"id": "2026-005", "slug": "k", "parts": ["A", "B", "C"],
                            "systems": [{"id": "p1.s1", "staves": 1, "map": ["?"],
                                         "suggest": ["C"]},
                                        {"id": "p1.s2", "staves": 2, "map": ["A", "B"]}]})
        calls = []

        def fake_reanalyse(it):
            # what the real analysis gives after the join: one system of three staves
            calls.append(pt.load_item(it).get("system_joins"))
            d = pt.load_item(it)
            d["systems"] = [{"id": "p1.s1", "staves": 3, "map": ["?"] * 3,
                             "suggest": ["A", "B", "C"]}]
            pt.save_item(it, d)
            return 0
        with mock_attr(cli_parts, "reanalyse", fake_reanalyse):
            # j on the one-staff system; then Enter on the joined system
            _, out = self.quiet_input(["j", ""], pt.choose_maps, item)
        self.assertEqual(calls, [["p1:1"]])          # the join was stored before the analysis
        self.assertIn("p1.s1 and the system below it are one system (p1:1)", out)
        data = pt.load_item(item)
        self.assertEqual([s["map"] for s in data["systems"]], [["A", "B", "C"]])
        self.assertEqual(data["system_joins"], ["p1:1"])

    def test_choose_maps_enter_takes_a_piano_but_does_not_guess_a_repeated_choir(self):
        for key, sug, answers_, want in (
                ("pf", ["P", "P"], [""], ["P", "P"]),                      # the suggestion is the grouping
                ("ch", ["S", "A", "S", "A"], ["", "1 2 1 2"], ["S", "A", "S", "A"])):   # Enter: no default
            item = self.share / "library" / f"2026-0{len(key)}-{key}"
            item.mkdir(exist_ok=True)
            pt.save_item(item, {"id": f"2026-0{len(key)}", "slug": key, "parts": ["P", "S", "A"] if key == "pf" else ["S", "A"],
                                "system_joins": ["p1:1"],
                                "systems": [{"id": "p1.s1", "staves": len(sug), "map": ["?"] * len(sug), "suggest": sug,
                                             "why": "joined systems"}]})
            _, out = self.quiet_input(answers_, pt.choose_maps, item)
            self.assertEqual(pt.load_item(item)["systems"][0]["map"], want, key)
            if key == "ch":
                self.assertIn("no suggestion for every staff", out)

    def test_choose_maps_j_on_the_last_system_is_refused(self):
        item = self.share / "library" / "2026-006-l"
        item.mkdir()
        pt.save_item(item, {"id": "2026-006", "slug": "l", "parts": ["A", "B"],
                            "systems": [{"id": "p1.s1", "staves": 2, "map": ["?", "?"],
                                         "suggest": ["A", "B"]}]})
        with mock_attr(cli_parts, "reanalyse", lambda it: self.fail("no analysis")):
            _, out = self.quiet_input(["j", ""], pt.choose_maps, item)
        self.assertIn("no system below p1.s1 on its page to join", out)
        self.assertEqual(pt.load_item(item)["systems"][0]["map"], ["A", "B"])
        self.assertNotIn("system_joins", pt.load_item(item))

    def test_choose_maps_answer_becomes_later_suggestion(self):
        item = self.share / "library" / "2026-003-z"
        item.mkdir()
        sysm = lambda i, cl: {"id": f"p1.s{i}", "staves": 2, "map": ["?", "?"],
                              "suggest": ["C", "B"], "clefs": cl}
        pt.save_item(item, {"id": "2026-003", "slug": "z", "parts": ["A", "B", "C"],
                            "systems": [sysm(1, ["G2", "F4"]), sysm(2, ["G2", "F4"]),
                                        sysm(3, ["C3", "F4"])]})
        answers = iter(["1 2", "", ""])        # correct the first; Enter on the rest
        real = builtins.input
        builtins.input = lambda prompt="": next(answers)
        try:
            with contextlib.redirect_stdout(io.StringIO()):
                self.assertTrue(pt.choose_maps(item))
        finally:
            builtins.input = real
        maps = [s["map"] for s in pt.load_item(item)["systems"]]
        # same clefs: the answer; other clefs: its own suggestion
        self.assertEqual(maps, [["A", "B"], ["A", "B"], ["C", "B"]])

    # 0.48.0: a new part from a system (answer n), and map names that are not parts
    def late_item(self, systems=1, **kw):
        """Parts Canto, Tenore, Orgel; `systems` open systems of 5 staves (more than the parts)."""
        item = self.share / "library" / "2026-005-late"
        item.mkdir()
        sysm = lambda i: {"id": f"p7.s{i}", "staves": 5, "map": ["?"] * 5,     # noqa: E731
                          "clefs": ["G2", "C4", "G2", "F4", "F4"],
                          "why": "more staves than the reference (3)"}
        pt.save_item(item, {"id": "2026-005", "slug": "late", "parts": ["Canto", "Tenore", "Orgel"],
                            "groups": {"Tutti": ["Canto", "Tenore"]},
                            "systems": [sysm(i) for i in range(1, systems + 1)], **kw})
        return item

    def choose(self, item, answers, fn=None):
        """-> (result, output, questions) of choose_maps (or fn) with these answers; EOF after them."""
        seen, left, buf = [], list(answers), io.StringIO()

        def reply(q):
            seen.append(q)
            if not left:
                raise EOFError
            return left.pop(0)
        ui = dict(console._UI)
        console._UI["ask"] = reply
        try:
            with contextlib.redirect_stdout(buf), mock.patch.dict(os.environ, {"PARTITOR_LIBRARY": str(self.share)}):
                try:
                    res = (fn or pt.choose_maps)(item)
                except pt.Abort:
                    res = "abort"
        finally:
            console._UI.update(ui)
        return res, buf.getvalue(), seen

    def test_choose_maps_n_makes_a_new_part_in_score_order(self):
        item = self.late_item()
        res, out, seen = self.choose(item, ["n", "Chor I", "1 2 4 3 3"])
        self.assertTrue(res)
        data = pt.load_item(item)
        self.assertEqual(data["parts"], ["Canto", "Tenore", "Chor I", "Orgel"])    # after Tenore, above Orgel
        self.assertEqual(data["systems"][0]["map"], ["Canto", "Tenore", "Chor I", "Orgel", "Orgel"])
        self.assertIn("part names", data["pending"])
        self.assertIn("5 staves, 3 parts: answer n to make a new part", out)
        self.assertIn("new part 4: Chor I (saved with the answer for this system)", out)
        self.assertIn("parts: 3 Chor I (new); the numbers of the parts after them moved up", out)
        self.assertEqual([q.key for q in seen], ["parts.staff_numbers", "parts.new_name", "parts.staff_numbers"])
        self.assertEqual(seen[1].data, {"system": "p7.s1", "parts": ["Canto", "Tenore", "Orgel"], "error": ""})
        again = seen[2].data                                  # the same system, with the new part
        self.assertEqual((again["system"], again["new"]), ("p7.s1", ["Chor I"]))
        self.assertEqual(again["parts"][-1]["name"], "Chor I")

    def test_choose_maps_new_part_below_every_old_part_goes_last(self):
        item = self.late_item()
        self.choose(item, ["n", "Chor", "1 2 3 4 4"])
        self.assertEqual(pt.load_item(item)["parts"], ["Canto", "Tenore", "Orgel", "Chor"])

    def test_choose_maps_n_then_enter_changes_nothing(self):
        item = self.late_item()
        res, out, seen = self.choose(item, ["n", ""])
        self.assertEqual(res, "abort")
        self.assertEqual([q.key for q in seen], ["parts.staff_numbers", "parts.new_name", "parts.staff_numbers"])
        self.assertEqual(pt.load_item(item)["parts"], ["Canto", "Tenore", "Orgel"])

    def test_choose_maps_new_part_name_rules(self):
        item = self.late_item()
        res, out, seen = self.choose(item, ["n", "Canto", "Tutti", " Tenore ", ""])
        self.assertIn("Canto is a part already (part 1)", out)
        self.assertIn("Tutti is a group name", out)
        errs = [q.data["error"] for q in seen if q.key == "parts.new_name"]
        self.assertEqual(errs, ["", "Canto is a part already (part 1)", "Tutti is a group name",
                                "Tenore is a part already (part 2)"])
        # "?" alone is the help of the question (console.ask); the rule is for a page and for a rename
        self.assertEqual(cli_parts.part_name_error(pt.load_item(item), "?"), "? is not a name")
        self.assertEqual(cli_parts.part_name_error(pt.load_item(item), "  "), "a part needs a name")
        self.assertEqual(cli_parts.part_name_error(pt.load_item(item), "Canto", own="Canto"), "")
        self.assertEqual(pt.load_item(item)["parts"], ["Canto", "Tenore", "Orgel"])

    def test_choose_maps_a_new_part_is_not_named_dash(self):
        """ "-" stands for a staff that is left out: as a name it dropped the staff without a word."""
        item = self.late_item()
        res, out, seen = self.choose(item, ["n", "-", ""])
        self.assertIn("- is not a name", out)
        self.assertEqual([q.data["error"] for q in seen if q.key == "parts.new_name"], ["", "- is not a name"])
        self.assertEqual(pt.load_item(item)["parts"], ["Canto", "Tenore", "Orgel"])
        self.assertEqual(cli_parts.part_name_error(pt.load_item(item), "-", own="Canto"), "- is not a name")

    def test_choose_maps_an_unused_new_part_is_gone_when_the_answer_is_saved(self):
        item = self.late_item()
        self.choose(item, ["n", "Chor I", "1 2 3 3 3"])
        data = pt.load_item(item)
        self.assertEqual(data["parts"], ["Canto", "Tenore", "Orgel"])
        self.assertNotIn("part names", data.get("pending") or [])

    def test_choose_maps_b_after_a_new_part_takes_it_back(self):
        item = self.late_item(systems=2)
        res, out, _ = self.choose(item, ["n", "Chor I", "1 2 4 3 3", "b", "1 2 3 3 3", ""])
        self.assertTrue(res)
        data = pt.load_item(item)
        self.assertEqual(data["parts"], ["Canto", "Tenore", "Orgel"])
        self.assertEqual([e["map"] for e in data["systems"]], [["Canto", "Tenore", "Orgel", "Orgel", "Orgel"]] * 2)

    def test_choose_maps_q_or_d_after_n_saves_no_new_part(self):
        for stop in ("q", "d"):
            with self.subTest(stop=stop):
                item = self.late_item()
                self.choose(item, ["n", "Chor I", stop])
                data = pt.load_item(item)
                self.assertEqual(data["parts"], ["Canto", "Tenore", "Orgel"])
                self.assertEqual(data["systems"][0]["map"], ["?"] * 5 if stop == "q" else ["-"] * 5)
                shutil.rmtree(item)

    def test_choose_maps_the_new_part_is_the_suggestion_of_the_next_system(self):
        item = self.late_item(systems=2)
        res, out, seen = self.choose(item, ["n", "Chor I", "1 2 4 3 3", ""])
        self.assertTrue(res)
        self.assertEqual(seen[-1].data["staves"][2]["suggest"], "3")          # Chor I, now part 3
        self.assertEqual([e["map"] for e in pt.load_item(item)["systems"]],
                         [["Canto", "Tenore", "Chor I", "Orgel", "Orgel"]] * 2)

    def test_z_takes_back_the_new_part_and_the_map_together(self):
        item = self.late_item()
        self.choose(item, ["n", "Chor I", "1 2 4 3 3"])
        self.choose(item, ["y"], fn=pt.take_back_last)
        data = pt.load_item(item)
        self.assertEqual((data["parts"], data["systems"][0]["map"]), (["Canto", "Tenore", "Orgel"], ["?"] * 5))

    def test_system_data_marks_a_name_that_is_not_a_part(self):
        data = {"parts": ["A", "B"], "systems": []}
        e = {"id": "p2.s1", "staves": 3, "map": ["Bass Trombone", "A", "?"], "suggest": ["A", "B", "Continuo"],
             "clefs": ["F4", "G2", "F4"]}
        d = pt.system_data(data, e, 1, 1, new=["B", "Gone"])
        self.assertEqual([s["was"] for s in d["staves"]], ["Bass Trombone", "", "Continuo"])
        self.assertEqual([s["suggest"] for s in d["staves"]], ["1", "2", ""])
        self.assertEqual(d["new"], ["B"])

    def test_a_map_name_that_is_not_a_part_is_asked_and_enter_does_not_take_it(self):
        item = self.share / "library" / "2026-006-stale"
        item.mkdir()
        stale = ["Bass Trombone", "Canto"]
        pt.save_item(item, {"id": "2026-006", "slug": "stale", "parts": ["Canto", "Basso"],
                            "systems": [{"id": "p2.s1", "staves": 2, "map": stale, "suggest": stale,
                                         "clefs": ["F4", "G2"]},
                                        {"id": "p2.s2", "staves": 2, "map": ["Basso", "Canto"], "clefs": ["F4", "G2"]}]})
        self.assertEqual([e["id"] for e in cli_parts.open_systems(pt.load_item(item))], ["p2.s1"])
        res, out, seen = self.choose(item, ["", "2 1"])
        self.assertTrue(res)
        self.assertIn("staff 1: Bass Trombone is not a part now", out)
        self.assertIn("the suggestion names parts that are not in the part list: Bass Trombone; "
                      "give a number for each staff", out)
        self.assertIsNone(seen[0].default or None)                 # no suggestion offered for Enter
        self.assertEqual(pt.load_item(item)["systems"][0]["map"], ["Basso", "Canto"])

    def test_partitor_parts_asks_an_open_system_after_the_names(self):
        item = self.late_item()
        res, out, seen = self.choose(item, ["", "1 2 3 3 3"],
                                     fn=lambda it: cli_parts.cmd_parts(argparse.Namespace(id="2026-005", build=False)))
        self.assertEqual([q.key for q in seen], ["parts.names", "parts.staff_numbers"])
        self.assertEqual(pt.load_item(item)["systems"][0]["map"], ["Canto", "Tenore", "Orgel", "Orgel", "Orgel"])

    def test_the_cues_follow_a_part_name(self):
        def item():
            return {"parts": ["Alto", "Tenor", "Bass"], "groups": {"Low": ["Tenor", "Bass"]}, "systems": [],
                    "cues": {"Alto": [{"src": "Tenor", "bars": [3, 4]}, {"text": "Canto", "bar": 9}],
                             "Tenor": [{"src": "Alto", "bars": [5, 6], "clef": False}],
                             "Low": [{"src": "Alto", "bars": [7, 8]}]}}
        d = item()
        self.assertEqual(pt.apply_part_ops(d, "1=Viola"), "")
        self.assertEqual(d["cues"], {"Viola": [{"src": "Tenor", "bars": [3, 4]}, {"text": "Canto", "bar": 9}],
                                     "Tenor": [{"src": "Viola", "bars": [5, 6], "clef": False}],
                                     "Low": [{"src": "Viola", "bars": [7, 8]}]})
        d = item()
        self.assertEqual(pt.apply_part_ops(d, "1=Tenor; 2=Alto"), "")
        self.assertEqual((d["cues"]["Tenor"][0]["src"], d["cues"]["Alto"][0]["src"]), ("Alto", "Tenor"))
        d, out = item(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
            self.assertEqual(pt.apply_part_ops(d, "2+1"), "")             # Tenor into Alto
        self.assertEqual(d["cues"], {"Alto": [{"text": "Canto", "bar": 9}]})
        self.assertIn("Alto cannot cue itself; the cue of bars 3-4 is dropped", out.getvalue())

    def test_partitor_parts_marks_every_change_as_not_built(self):
        def run(answers, maps):
            item = self.late_item()
            data = pt.load_item(item)
            data["systems"][0].update(map=list(maps), staves=len(maps), why="")
            data["built"] = {"date": "2026-12-01 10:00", "parts": [{"part": "Canto", "file": "01.pdf", "pages": 1}]}
            pt.save_item(item, data)
            self.choose(item, answers, fn=lambda it: cli_parts.cmd_parts(argparse.Namespace(id="2026-005", build=False)))
            pending = pt.load_item(item).get("pending")
            shutil.rmtree(item)
            return pending
        five = ["Canto", "Tenore", "Orgel", "Orgel", "-"]
        self.assertEqual(run([""], five), None)
        self.assertEqual(run(["3/last", ""], five), ["parts"])
        self.assertEqual(run(["s p7.s1", "", "1 2 3 3 0"], five), None)            # the same answer again
        self.assertEqual(run(["s p7.s1", "", "1 2 0 3 3"], five), ["parts"])
        self.assertEqual(run(["2=Altus", "q"], five), ["part names"])

    def test_rename_to_a_group_name_or_to_a_question_mark_is_refused(self):
        data = {"parts": ["A", "B"], "groups": {"Low": ["A", "B"]}, "systems": []}
        self.assertEqual(pt.apply_part_ops(data, "1=Low"), "Low is a group name")
        self.assertEqual(pt.apply_part_ops(data, "1=?"), "? is not a name")
        self.assertEqual(pt.apply_part_ops(data, "1=B"), "B is a part already (part 2)")
        self.assertEqual(pt.apply_part_ops(data, "1=X;2=X"), "two parts would have the same name")
        self.assertEqual(pt.apply_part_ops(data, "1=B;2=A"), "")          # a swap is still one line
        self.assertEqual(data["parts"], ["B", "A"])

    def test_merge_again_keeps_an_earlier_answer_that_still_fits(self):
        item = self.share / "library" / "2026-007-again"
        item.mkdir()
        e = lambda i, n, m, cl, **kw: {"id": i, "staves": n, "map": m, "clefs": cl, **kw}     # noqa: E731
        new = {"id": "2026-007", "parts": ["Canto", "Basso"],
               "systems": [e("p1.s1", 2, ["Canto", "Basso"], ["G2", "F4"], why="reference"),
                           e("p2.s1", 3, ["?"] * 3, ["G2", "F4", "F4"], suggest=["Canto", "Basso", "Basso"]),
                           e("p3.s1", 3, ["Canto", "Basso", "Basso"], ["G2", "F4", "F4"], why="labels/clefs"),
                           e("p4.s1", 3, ["?"] * 3, ["G2", "F4", "F4"]),
                           e("p5.s1", 3, ["?"] * 3, ["G2", "F4", "F4"]),
                           e("p6.s1", 3, ["?"] * 3, ["G2", "F4", "F4"])]}
        pt.save_item(item, new)
        old = {"id": "2026-007", "parts": ["Canto", "Basso", "Chor"],
               "systems": [e("p1.s1", 2, ["Canto", "Basso"], ["G2", "F4"]),
                           e("p2.s1", 3, ["Canto", "Chor", "Basso"], ["G2", "?", "F4"]),     # fits
                           e("p3.s1", 3, ["Canto", "Chor", "Chor"], ["G2", "F4", "F4"]),      # certain now, fits
                           e("p4.s1", 3, ["Canto", "Chor", "Basso"], ["C3", "F4", "F4"]),     # other clefs
                           e("p5.s1", 3, ["Canto", "Trombone", "Basso"], ["G2", "F4", "F4"]),  # not a part
                           e("p6.s1", 2, ["Canto", "Chor"], ["G2", "F4"])]}                   # other staves
        with contextlib.redirect_stdout(io.StringIO()):
            got = pt.merge_item_keys(item, old, again=True)
        by = {s["id"]: s for s in got["systems"]}
        self.assertEqual(got["parts"], ["Canto", "Basso", "Chor"])
        self.assertEqual((by["p2.s1"]["map"], by["p2.s1"]["why"]), (["Canto", "Chor", "Basso"], "earlier answer"))
        self.assertNotIn("suggest", by["p2.s1"])
        self.assertEqual((by["p3.s1"]["map"], by["p3.s1"]["why"]), (["Canto", "Chor", "Chor"], "earlier answer"))
        self.assertEqual(by["p1.s1"]["why"], "reference")                   # the same map: unchanged
        self.assertEqual(by["p4.s1"]["map"], ["?"] * 3)
        self.assertEqual(by["p4.s1"]["suggest"], ["Canto", "Chor", "Basso"])   # still the suggestion
        self.assertEqual(by["p5.s1"]["map"], ["?"] * 3)
        self.assertNotIn("suggest", by["p5.s1"])                            # Trombone is not a part
        self.assertEqual(by["p6.s1"]["map"], ["?"] * 3)

    def test_reference_names_takes_the_system_with_the_most_labels(self):
        data = {"parts": ["Canto", "Basso", "Orgel"], "systems": [
            {"id": "p1.s1", "staves": 3, "map": ["Canto", "Basso", "Orgel"], "labels": ["Canto", "Basso", ""]},
            {"id": "p7.s1", "staves": 5, "map": ["Canto", "Basso", "Chor", "Chor", "Orgel"]}]}
        self.assertEqual(cli_parts.reference_names(data), "Canto,Basso,Orgel")
        data["systems"][0]["map"] = ["?", "Basso", "Orgel"]                 # no map there: the fullest
        self.assertEqual(cli_parts.reference_names(data), "Canto,Basso,Chor,Chor,Orgel")
        import inspect
        self.assertIn("reference_key", inspect.getsource(cli_parts.reference_names))
        self.assertIn("reference_key", inspect.getsource(pt.build_reference))

    def test_rename_item(self):
        lib = self.share / "library"
        item = lib / "2026-10-0007-schein-maria-gegriibet"
        item.mkdir(parents=True)
        pt.save_item(item, {"id": "2026-10-0007", "slug": "schein-maria-gegriibet",
                            "composer": "Johann Hermann Schein",
                            "title": "11. Maria, gegrüßet seist du"})
        dst = pt.rename_item(lib, item)
        self.assertEqual(dst.name, "2026-10-0007-schein-maria-gegruesset-seist-du")
        self.assertTrue(pt.item_file(dst, pt.SCORE_FILE).is_file())
        self.assertEqual(pt.load_item(dst)["slug"], "schein-maria-gegruesset-seist-du")
        self.assertEqual(pt.rename_item(lib, dst), dst)           # already matches

    def test_reid_old_item(self):
        lib = self.share / "library"
        old = lib / "2026-001-schein-maria"
        (old / "parts").mkdir(parents=True)
        pt.save_item(old, {"id": "2026-001", "slug": "schein-maria", "created": "2026-10-23",
                           "source": "source.pdf",
                           "built": {"parts": [{"part": "A", "file": "01-a-Schein-Maria--2026-001.pdf"}]}})
        (old / "2026-001-source.pdf").write_bytes(b"%PDF")
        (old / "parts" / "01-a-Schein-Maria--2026-001.pdf").write_bytes(b"%PDF")
        (lib / "2026-10-0002-x").mkdir()                       # serial 2 taken, 1 free
        dst = pt.reid_item(lib, old)
        self.assertEqual(dst.name, "2026-10-0001-schein-maria")
        self.assertTrue((dst / "2026-10-0001-source.pdf").is_file())
        self.assertTrue((dst / "parts" / "01-a-Schein-Maria--2026-10-0001.pdf").is_file())
        data = pt.load_item(dst)
        self.assertEqual((data["id"], data["source"]), ("2026-10-0001", "2026-10-0001-source.pdf"))
        self.assertEqual(data["built"]["parts"][0]["file"], "01-a-Schein-Maria--2026-10-0001.pdf")
        with self.assertRaises(ValueError):
            pt.reid_item(lib, dst)

    def test_menu_keys_and_order(self):
        lib = self.share / "library"
        a = lib / "2026-10-0012-x"
        b = lib / "2025-11-0014-y"
        c = lib / "2026-10-0003-z"
        for d in (a, b, c):
            d.mkdir(parents=True)
        self.assertEqual(pt.menu_key(a, 2026), "12")
        self.assertEqual(pt.menu_key(b, 2026), "2025-14")
        self.assertEqual(sorted([b, c, a], key=pt.id_order, reverse=True), [a, c, b])
        pt.save_item(a, {"id": "2026-10-0012", "systems": [{"map": ["?"]}]})
        self.assertEqual(pt.work_mark(a), "*")

    def count_menu_loads(self, *answers):
        """load_item calls of cmd_menu on 3 items with the given menu lines. -> the count."""
        from partitor import cli_main, library
        for n in (1, 2, 3):
            d = self.share / "library" / f"2026-11-{n:04d}-x"
            d.mkdir()
            pt.save_item(d, {"id": f"2026-11-{n:04d}", "title": f"T{n}", "parts": ["A"]})
        count = {"n": 0}
        real = library.load_item

        def counting(item):
            count["n"] += 1
            return real(item)

        mods = (library, cli_main, cli_items)
        saved = [(m, m.load_item) for m in mods if hasattr(m, "load_item")]
        it = iter(list(answers))
        real_input = builtins.input
        builtins.input = lambda prompt="": next(it)
        try:
            for m, _ in saved:
                m.load_item = counting
            with mock.patch.dict(os.environ, {"PARTITOR_LIBRARY": str(self.share)}), \
                    contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(cli_main.cmd_menu(argparse.Namespace()), 0)
        finally:
            builtins.input = real_input
            for m, f in saved:
                m.load_item = f
        return count["n"]

    def test_menu_reads_each_item_once(self):
        self.assertEqual(self.count_menu_loads("q"), 3)

    def test_item_menu_lists_every_key_in_two_columns_within_80(self):
        from partitor import cli_main
        lines = cli_main.ITEM_MENU_HELP.splitlines()
        self.assertLessEqual(max(len(x) for x in lines), 80)
        import re
        keys = set(re.findall(r"(?:^  |(?<=\s{2}))([a-z])  (?=\S)", cli_main.ITEM_MENU_HELP, re.M))
        self.assertEqual(keys, set("tpbgkhlecsavozurfmx"))        # Enter is not a letter
        self.assertIn("Enter  back", cli_main.ITEM_MENU_HELP)

    def test_menu_names_the_documentation_once(self):
        from partitor import cli_main
        d = self.share / "library" / "2026-11-0001-x"
        d.mkdir()
        pt.save_item(d, {"id": "2026-11-0001", "title": "T", "parts": ["A"]})
        it = iter(["/t", "q"])                  # a second draw after the filter
        real_input, out = builtins.input, io.StringIO()
        builtins.input = lambda prompt="": next(it)
        try:
            with mock.patch.dict(os.environ, {"PARTITOR_LIBRARY": str(self.share)}), \
                    contextlib.redirect_stdout(out):
                cli_main.cmd_menu(argparse.Namespace())
        finally:
            builtins.input = real_input
        self.assertEqual(out.getvalue().count("https://partitor.ca"), 1)

    def library_menu(self, *answers):
        """cmd_menu with typed answers. -> the text of each draw."""
        from partitor import cli_main
        left, out = list(answers), io.StringIO()
        with mock.patch.dict(os.environ, {"PARTITOR_LIBRARY": str(self.share), "PARTITOR_LIST_PAGE": "5"}), \
                mock.patch("builtins.input", lambda prompt="": left.pop(0)), \
                contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
            self.assertEqual(cli_main.cmd_menu(argparse.Namespace()), 0)
        self.assertEqual(left, [])
        return out.getvalue().split("partitor " + pt.VERSION)[1:]

    def test_a_damaged_score_file_does_not_stop_the_list_or_the_menu(self):
        """Not UTF-8, no YAML, or no keys: the piece is shown as such, the others stay in reach."""
        from partitor import cli_main, library
        lib = self.share / "library"
        for n, raw in ((1, b"title: caf\xe9\n"), (2, b"title: [a\n"), (3, b"- a\n- b\n"), (4, None), (5, b"title: Good\n")):
            d = lib / f"2026-11-{n:04d}-x"
            d.mkdir()
            if raw is not None:
                (d / f"2026-11-{n:04d}-score.yaml").write_bytes(raw)
        out = io.StringIO()
        with mock.patch.dict(os.environ, {"PARTITOR_LIBRARY": str(self.share)}), contextlib.redirect_stdout(out):
            self.assertEqual(pt.cmd_list(argparse.Namespace(words=[])), 0)
            self.assertEqual(pt.cmd_list(argparse.Namespace(words=["good"])), 0)
        text = out.getvalue()
        for n, want in ((1, "score.yaml cannot be read"), (2, "score.yaml cannot be read"),
                        (3, "score.yaml cannot be read"), (4, "no score.yaml")):
            self.assertIn(f"2026-11-{n:04d}-x · ({want})", text)
        self.assertEqual(text.count("Good"), 2)
        draws = self.library_menu("2026-3", "/good", "q")
        self.assertEqual(len(draws), 3)
        self.assertIn("2026-11-0003-score.yaml cannot be read: no keys in it", draws[0])
        self.assertIn("Good", draws[2])
        self.assertEqual(library.work_mark(lib / "2026-11-0001-x"), "*")
        err = io.StringIO()
        with mock.patch.object(cli_main, "_main", lambda: library.load_item(lib / "2026-11-0001-x")), \
                contextlib.redirect_stderr(err), self.assertRaises(SystemExit):
            cli_main._guarded()
        self.assertIn("2026-11-0001-score.yaml cannot be read", err.getvalue())

    def test_menu_legend_of_the_star_follows_the_rows_shown(self):
        """The legend looked at page 1 only, on every page."""
        for n in range(1, 8):                              # page 1: 7 to 3, page 2: 2 and 1
            d = self.share / "library" / f"2026-11-{n:04d}-x"
            d.mkdir()
            pt.save_item(d, {"id": f"2026-11-{n:04d}", "parts": ["A"], "built": {"parts": []},
                             "systems": [{"id": "p1.s1", "map": ["?" if n == 1 else "A"]}]})
        for draw in self.library_menu("+", "-", "q"):
            star = "\n  * " in draw
            self.assertEqual(star, "page 2/2" in draw, draw)
            self.assertEqual("* = work pending" in draw, star, draw)

    def test_menu_with_filter_reads_each_item_once_for_a_draw(self):
        self.assertEqual(self.count_menu_loads("/t", "q"), 6)       # a draw before and one after

    def test_item_matches_and_page_size(self):
        item = self.share / "library" / "2026-10-0005-schein-x"
        item.mkdir()
        pt.save_item(item, {"id": "2026-10-0005", "composer": "Johann Hermann Schein",
                            "title": "Nun ist das Heil", "parts": ["Alto I", "Continuo"]})
        self.assertTrue(pt.item_matches(item, "schein"))
        self.assertTrue(pt.item_matches(item, "Schein continuo"))
        self.assertFalse(pt.item_matches(item, "Schein Bach"))
        self.assertIn(" · Schein · Nun ist das Heil · ", pt.item_line(item, pt.load_item(item)))
        old = os.environ.get("PARTITOR_LIST_PAGE")
        try:
            for v, want in (("50", 50), ("2", 5), ("999", 200), ("x", 20)):
                os.environ["PARTITOR_LIST_PAGE"] = v
                self.assertEqual(pt.list_page_size(), want)
        finally:
            if old is None:
                os.environ.pop("PARTITOR_LIST_PAGE", None)
            else:
                os.environ["PARTITOR_LIST_PAGE"] = old

    def test_item_without_id_keys_after_failed_detect(self):
        item = self.share / "library" / "2026-10-0003-new"
        item.mkdir()
        pt.save_item(item, {"title": "Psalmi", "parts": ["A"]})   # detect left no id
        self.assertEqual(pt.load_item(item)["id"], "2026-10-0003")
        self.assertTrue(pt.item_line(item, pt.load_item(item)).startswith("2026-10-0003 · "))

    def test_set_and_show_use_set_names(self):
        data = {"parts": ["A"], "layout": {"page_count": 5}}
        self.assertEqual(pt.apply_set(data, ["pages=auto"]), ["pages: 5 -> auto"])
        self.assertEqual(pt.apply_set(data, ["gap=11"]), ["gap: 10.0 (default) -> 11.0"])
        self.assertEqual(pt.set_name("page_count"), "pages")

    def test_scale_auto_goes_back_to_the_default(self):
        data = {"parts": ["A"], "layout": {"scale": 1.2, "parts": {"A": {"scale": 0.9}}}}
        self.assertEqual(pt.apply_set(data, ["A:scale=auto", "scale=AUTO"]), ["A:scale: 0.9 -> auto", "scale: 1.2 -> auto"])
        self.assertEqual(data["layout"], {})
        self.assertEqual(pt.apply_set(data, ["scale=1.1"]), ["scale: auto -> 1.1"])
        with self.assertRaises(ValueError):
            pt.apply_set(data, ["scale=big"])

    def item_with_choice(self):
        item = self.share / "library" / f"{time.localtime().tm_year}-002-y"
        item.mkdir()
        pt.save_item(item, {
            "id": f"{time.localtime().tm_year}-002", "slug": "y", "pages": "3-3",
            "parts": ["Alto", "Tenor", "Bass"],
            "systems": [
                {"id": "p3.s1", "staves": 3, "map": ["Alto", "Tenor", "Bass"],
                 "clefs": ["C3", "C4", "F"],
                 "geom": {"page": 3, "h": 400, "staves": [[40, 50, 90], [40, 120, 160],
                                                          [40, 190, 230]]}},
                {"id": "p3.s2", "staves": 2, "map": ["?", "?"], "suggest": ["Tenor", "Bass"],
                 "clefs": ["C4", "F"], "labels": ["Ten.", ""],
                 "geom": {"page": 3, "h": 400, "staves": [[40, 280, 320], [40, 340, 380]]}}]})
        (item / "preview").mkdir()
        cv2.imwrite(str(item / "preview" / "page-03.png"), np.full((400, 300), 255, np.uint8))
        return item

    def quiet_input(self, answers, fn, *args):
        it = iter(answers)
        real = builtins.input
        builtins.input = lambda prompt="": next(it)
        buf = __import__("io").StringIO()
        try:
            with contextlib.redirect_stdout(buf):
                out = fn(*args)
        finally:
            builtins.input = real
        return out, buf.getvalue()

    def test_proof_labels_systems_parts_and_choices(self):
        item = self.item_with_choice()
        pt.proof_from_preview(item)
        text = pymupdf.open(pt.item_file(item, "proof.pdf"))[0].get_text()
        for want in ("source page 3", "1 system: choose the parts (red)", "p3.s1", "p3.s2", "Alto",
                     "? Tenor", "? Bass"):
            self.assertIn(want, text)
        _, out = self.quiet_input(["1 0"], pt.choose_maps, item)
        self.assertIn("source page 3, system 2 of 2 from the top (proof page 1)", out)
        self.assertIn("clefs top to bottom: C4 F; printed labels: Ten.", out)
        self.assertIn("(= 2 3)", out)
        self.assertIn("Tenor  (C4 clef)", out)
        text = pymupdf.open(pt.item_file(item, "proof.pdf"))[0].get_text()   # redrawn
        self.assertNotIn("choose the parts", text)
        self.assertIn("(left out)", text)

    def test_proof_labels_are_large(self):
        # part names 13 pt, system ids 14 pt (they were 9 and 11)
        item = self.item_with_choice()
        pt.proof_from_preview(item)
        sizes = {}
        for blk in pymupdf.open(pt.item_file(item, "proof.pdf"))[0].get_text("dict")["blocks"]:
            for ln in blk.get("lines", []):
                for sp_ in ln["spans"]:
                    sizes[sp_["text"].strip()] = sp_["size"]
        self.assertGreaterEqual(sizes["p3.s1"], 14.0)
        self.assertGreaterEqual(sizes["Alto"], 13.0)
        self.assertGreaterEqual(sizes["? Tenor"], 13.0)

    def test_a_suggestion_is_the_default_a_page_sees(self):
        """The handler of a pack gets the suggestion as the default; an empty answer still takes it."""
        item = self.item_with_choice()
        sug = pt.load_item(item)["systems"][1]["suggest"]
        seen = []
        ui = dict(console._UI)
        console._UI["ask"] = lambda q: seen.append((q.key, q.default, q.text)) or ""
        try:
            with contextlib.redirect_stdout(io.StringIO()):
                self.assertTrue(pt.choose_maps(item))
        finally:
            console._UI.update(ui)
        parts = pt.load_item(item)["parts"]
        key, default, text = next(s for s in seen if s[0] == "parts.staff_numbers")
        self.assertEqual(default, " ".join(str(parts.index(x) + 1) for x in sug))
        self.assertNotIn("[", text)                                  # the terminal line is unchanged
        self.assertEqual(pt.load_item(item)["systems"][1]["map"], sug)

    def test_a_system_question_gives_a_page_its_form(self):
        item = self.item_with_choice()
        seen = []
        ui = dict(console._UI)
        console._UI["ask"] = lambda q: seen.append(q) or ""
        try:
            with contextlib.redirect_stdout(io.StringIO()):
                pt.choose_maps(item)
        finally:
            console._UI.update(ui)
        d = next(q.data for q in seen if q.key == "parts.staff_numbers")
        self.assertEqual((d["system"], d["number"]), (pt.load_item(item)["systems"][1]["id"], 1))
        self.assertEqual([p["name"] for p in d["parts"]], pt.load_item(item)["parts"])
        self.assertEqual(" ".join(s["suggest"] for s in d["staves"]), next(
            q.default for q in seen if q.key == "parts.staff_numbers"))

    def test_system_data_places_the_system_on_the_proof(self):
        from partitor import cli_parts
        data = {"pages": "8-9", "parts": ["A", "B"], "systems": [
            {"id": "p9.s2", "staves": 2, "clefs": ["G2", "F4"], "suggest": ["B", "?"],
             "geom": {"page": 9, "h": 1000, "staves": [[10, 500, 540], [10, 600, 640]]}}]}
        d = cli_parts.system_data(data, data["systems"][0], 2, 5)
        self.assertEqual(d["view"], {"page": 1, "top": 0.412, "bottom": 0.728})
        self.assertEqual([s["suggest"] for s in d["staves"]], ["2", ""])
        self.assertFalse(d["join"])
        data["systems"][0].pop("geom")
        self.assertIsNone(cli_parts.system_data(data, data["systems"][0], 1, 1)["view"])

    def test_rename_one_part(self):
        item = self.item_with_choice()
        res, _ = self.quiet_input(["2=Tenore", "9=X", "3=Alto", "3=Basso; 1=Altus", ""],
                                  pt.rename_parts, item)
        self.assertIsNone(res)
        data = pt.load_item(item)
        self.assertEqual(data["parts"], ["Altus", "Tenore", "Basso"])
        self.assertEqual(data["systems"][0]["map"], ["Altus", "Tenore", "Basso"])
        self.assertEqual(data["systems"][1]["suggest"], ["Tenore", "Basso"])
        res, _ = self.quiet_input(["A, B"], pt.rename_parts, item)
        self.assertEqual(res, ["A", "B"])            # other count: detect again

    def test_rename_refuses_a_dash_for_equals(self):
        """'1-Canto' was read as a list of one name: all pages were analysed again."""
        item = self.item_with_choice()
        before = pt.load_item(item)["parts"]
        for typed, hint in (("1-Canto", "1=Canto"), ("1 - Canto", "1=Canto"), ("2-", "2=-"),
                            ("A, 2-B, C", "2=B")):
            res, out = self.quiet_input([typed, ""], pt.rename_parts, item, 12)
            self.assertIsNone(res, typed)
            self.assertIn(f"did you mean {hint} ?", out)
            self.assertEqual(pt.load_item(item)["parts"], before)

    def test_rename_asks_before_a_new_analysis(self):
        item = self.item_with_choice()
        before = pt.load_item(item)["parts"]
        for no in ("", "n"):                          # Enter is no
            res, _ = self.quiet_input(["Canto", no, ""], pt.rename_parts, item, 12)
            self.assertIsNone(res)
            self.assertEqual(pt.load_item(item)["parts"], before)
        prompts = []
        it = iter(["A, B", "y"])
        with mock_attr(builtins, "input", lambda p="": prompts.append(p) or next(it)), \
             contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(pt.rename_parts(item, 12), ["A", "B"])
        self.assertIn(f"2 names for {len(before)} parts: analyse 12 pages again? [y/N]", prompts[-1])

    def test_leave_out_and_join_parts(self):
        data = {"parts": ["S", "A", "Org R", "BC"],
                "systems": [{"map": ["S", "A", "Org R", "BC"], "clefs": ["G", "C3", "G", "F"]},
                            {"map": ["?", "?"], "suggest": ["Org R", "BC"],
                             "clefs": ["G", "F"]}]}
        d1 = __import__("copy").deepcopy(data)
        self.assertEqual(pt.apply_part_ops(d1, "3=-; 4=Continuo"), "")
        # a part not extracted stays in the list (its staves are still named)
        self.assertEqual(d1["parts"], ["S", "A", "Org R", "Continuo"])
        self.assertEqual(d1["skip"], ["Org R"])
        self.assertEqual(d1["systems"][0]["map"], ["S", "A", "Org R", "Continuo"])
        self.assertEqual(pt.apply_part_ops(d1, "3=Organ"), "")     # rename keeps the mark
        self.assertEqual(d1["skip"], ["Organ"])
        self.assertEqual(pt.apply_part_ops(d1, "3=+"), "")
        self.assertNotIn("skip", d1)
        d2 = __import__("copy").deepcopy(data)
        self.assertEqual(pt.apply_part_ops(d2, "3+4; 4=Organ"), "")
        self.assertEqual(d2["parts"], ["S", "A", "Organ"])
        self.assertEqual(d2["systems"][0]["map"], ["S", "A", "Organ", "Organ"])
        self.assertEqual(pt.part_clefs(d2)["Organ"], "G+F")
        for bad in ("9=-", "3+3", "1=-; 2=-; 3=-; 4=-", "3+4; 4+1", "3=-; 3=+", "2=S", "x"):
            d3 = __import__("copy").deepcopy(data)
            with self.subTest(bad=bad):
                self.assertNotEqual(pt.apply_part_ops(d3, bad), "")
                self.assertEqual(d3, data)

    def test_rename_keeps_the_part_in_its_groups(self):
        data = {"parts": ["A", "B", "C"], "groups": {"G": ["A", "B"]},
                "systems": [{"map": ["A", "B", "C"]}]}
        self.assertEqual(pt.apply_part_ops(data, "1=Alpha"), "")
        self.assertEqual(data["groups"], {"G": ["Alpha", "B"]})

    def test_join_moves_the_group_member_to_the_target(self):
        data = {"parts": ["A", "B", "C"], "groups": {"G": ["A", "B"], "H": ["A"]},
                "systems": [{"map": ["A", "B", "C"]}]}
        self.assertEqual(pt.apply_part_ops(data, "1+2"), "")
        self.assertEqual(data["groups"], {"G": ["B"], "H": ["B"]})
        self.assertEqual(data["parts"], ["B", "C"])

    def test_rename_keeps_an_ambitus_set_by_hand(self):
        data = {"parts": ["A", "B"], "ambitus": {"A": {"range": "C4-F5", "from": "operator"}},
                "systems": [{"id": "p1.s1", "map": ["A", "B"], "clefs": ["G2", "F4"], "steps": [[0, 8], [-4, 2]]}]}
        self.assertEqual(pt.apply_part_ops(data, "1=Alpha"), "")
        pt.refresh_ambitus(data)
        self.assertEqual(data["ambitus"]["Alpha"], {"range": "C4-F5", "from": "operator"})
        self.assertNotIn("A", data["ambitus"])

    def test_rename_keeps_ambitus_off(self):
        data = {"parts": ["A", "B"], "ambitus": {"A": {"range": "", "from": "off"}},
                "systems": [{"id": "p1.s1", "map": ["A", "B"], "clefs": ["G2", "F4"], "steps": [[0, 8], [-4, 2]]}]}
        self.assertEqual(pt.apply_part_ops(data, "1=Alpha"), "")
        pt.refresh_ambitus(data)
        self.assertEqual(data["ambitus"]["Alpha"], {"range": "", "from": "off"})
        d2 = {"parts": ["A", "B"], "ambitus": {"A": {"range": "C4-F5", "from": "operator"},
                                               "B": {"range": "C3-G3", "from": "operator"}}}
        self.assertEqual(pt.apply_part_ops(d2, "1+2"), "")      # the target's entry stays
        self.assertEqual(d2["ambitus"], {"B": {"range": "C3-G3", "from": "operator"}})

    def test_set_refuses_numbers_that_are_not_finite(self):
        for bad in ("gap=nan", "gap=inf", "max_staff_mm=-inf"):
            data = {"layout": {"paper": "letter"}}
            with self.subTest(bad=bad):
                with self.assertRaises(ValueError):
                    pt.apply_set(data, [bad])
                self.assertEqual(data, {"layout": {"paper": "letter"}})

    def test_set_refuses_numbers_outside_the_range(self):
        for bad in ("bar_size=-3", "min_staff_mm=0", "gap=500"):
            data = {"layout": {}}
            with self.subTest(bad=bad):
                with self.assertRaisesRegex(ValueError, "a number from"):
                    pt.apply_set(data, [bad])
                self.assertEqual(data, {"layout": {}})
        data = {"layout": {}}
        pt.apply_set(data, ["gap=11", "bar_size=2.5"])
        self.assertEqual(data["layout"]["gap"], 11.0)
        self.assertEqual(data["layout"]["bar_size"], 2.5)

    def test_keep_one_staff_of_a_two_staff_part(self):
        # score E: Violin, Trombone and the organ twice (right and left hand);
        # only the left hand (the continuo line) is wanted
        data = {"parts": ["Violin", "Trombone", "Organ"],
                "systems": [{"map": ["Violin", "Trombone", "Organ", "Organ"]},
                            {"map": ["?", "?", "?"], "suggest": ["Trombone", "Organ", "Organ"]},
                            {"map": ["Violin", "Trombone", "Organ"]}]}
        d1 = __import__("copy").deepcopy(data)
        self.assertEqual(pt.apply_part_ops(d1, "3/last"), "")
        self.assertEqual(d1["systems"][0]["map"], ["Violin", "Trombone", "-", "Organ"])
        self.assertEqual(d1["systems"][1]["suggest"], ["Trombone", "-", "Organ"])
        self.assertEqual(d1["systems"][2]["map"], ["Violin", "Trombone", "Organ"])   # one staff: kept
        d2 = __import__("copy").deepcopy(data)
        self.assertEqual(pt.apply_part_ops(d2, "3/1; 3=Continuo"), "")
        self.assertEqual(d2["systems"][0]["map"], ["Violin", "Trombone", "Continuo", "-"])
        for bad in ("3/0", "3/x", "9/1"):
            d3 = __import__("copy").deepcopy(data)
            with self.subTest(bad=bad):
                self.assertNotEqual(pt.apply_part_ops(d3, bad), "")
                self.assertEqual(d3, data)

    def test_proof_from_preview(self):
        item = Path(self.tmp.name, "item")
        (item / "preview").mkdir(parents=True)
        for k in (1, 2):
            img = np.full((40, 30), 255, np.uint8)
            cv2.imwrite(str(item / "preview" / f"page-{k:02d}.png"), img)
        out = pt.proof_from_preview(item)
        self.assertEqual(len(pymupdf.open(out)), 2)
        self.assertFalse((item / "preview").exists())

    def run_cli(self, *args, stdin=""):
        env = dict(os.environ, PARTITOR_ALLOW_ROOT="1", PARTITOR_LIBRARY=str(self.share))
        return subprocess.run([sys.executable, SRC, *args], input=stdin, capture_output=True,
                              text=True, env=env, cwd=self.tmp.name, timeout=600)

    def test_new_wizard_end_to_end(self):
        make_score_pdf(str(self.share / "inbox" / "chorale.pdf"))
        # pages, title, composer, short composer, part names, (no choices), build now
        r = self.run_cli("new", stdin="1\n\nTest Chorale\nJ. H. Schein\n\nA,T,B\n\n\n")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        now = time.localtime()
        iid = f"{now.tm_year}-{now.tm_mon:02d}-0001"
        item = self.share / "library" / f"{iid}-schein-test-chorale"
        self.assertTrue((item / f"{iid}-source.pdf").is_file())
        self.assertFalse((self.share / "inbox" / "chorale.pdf").exists())
        self.assertTrue((item / f"{iid}-proof.pdf").is_file())
        self.assertTrue((item / f"{iid}-score.yaml").is_file())
        data = pt.load_item(item)
        self.assertEqual((data["id"], data["parts"]), (iid, ["A", "T", "B"]))
        self.assertEqual(pt.item_status(data), "built")
        self.assertEqual(data["layout"]["ambitus"], "auto")  # a new piece prints the ambitus from the notes
        self.assertIsNone(pt.ambitus_for(data, "A"))
        self.assertEqual(sorted(p.name for p in (item / "parts").iterdir()),
                         sorted(f"0{k}-{n}-Schein-Test--{iid}{x}.pdf"
                                for k, n in ((1, "a"), (2, "t"), (3, "b"))
                                for x in ("", "-11x17")))
        self.assertIn("Review:", r.stdout)                  # shown before "Build now?"
        self.assertIn("problems:", r.stdout)                # in the review and after the build
        r = self.run_cli("check", "1")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("Problems:", r.stdout)
        r = self.run_cli("check", "1", "--json")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual(json.loads(r.stdout), pt.problems(pt.load_item(item)))
        # edits are saved, not built (operator request 2026-10-24)
        before = {p.name: p.stat().st_mtime for p in (item / "parts").iterdir()}
        r = self.run_cli("set", "1", "title=Other Title", "gap=12")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("saved, not built", r.stdout)
        data = pt.load_item(item)
        self.assertEqual((data["title"], data["layout"]["gap"]), ("Other Title", 12.0))
        self.assertEqual(pt.item_status(data), "changes not built")
        self.assertEqual(data["pending"], ["title", "gap"])
        self.assertEqual({p.name: p.stat().st_mtime for p in (item / "parts").iterdir()}, before)
        r = self.run_cli("show", "1")
        self.assertIn("not built: title, gap", r.stdout)
        self.assertIn("short:     Schein", r.stdout)
        r = self.run_cli("rebuild", "1")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        data = pt.load_item(item)
        self.assertNotIn("pending", data)
        self.assertEqual(pt.item_status(data), "built")
        self.assertEqual(data["id"], iid)                    # id and slug never change
        self.assertEqual(len(list((item / "parts").glob("*.pdf"))), 6)   # renamed, none left over
        self.assertTrue(any("Other" in p.name for p in (item / "parts").iterdir()))
        r = self.run_cli("set", "1", "composer_short=J.H. Schein", "--build")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        data = pt.load_item(item)
        self.assertEqual((data["composer_short"], pt.item_status(data)), ("J.H. Schein", "built"))
        r = self.run_cli("list")
        self.assertIn("Other Title", r.stdout)
        # analyse again: groups and title kept, a new proof, not built
        r = self.run_cli("groups", "1", stdin="Low=2,3\n\n")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        r = self.run_cli("analyse", "1", "--yes", stdin="\n")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        data = pt.load_item(item)
        self.assertEqual(data["groups"], {"Low": ["T", "B"]})
        self.assertEqual(data["title"], "Other Title")
        self.assertIn("analysed again", data["pending"])

    def test_analyse_join_and_unjoin_end_to_end(self):
        # two systems of three staves; `analyse --join p1:3` makes one of six,
        # every later analysis keeps it, `--unjoin` takes it back
        make_score_pdf(str(self.share / "inbox" / "chorale.pdf"))
        r = self.run_cli("new", stdin="1\n\nTest Chorale\nJ. H. Schein\n\nA,T,B\n\n\n")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        item = next((self.share / "library").iterdir())
        self.assertEqual([s["staves"] for s in pt.load_item(item)["systems"]], [3, 3])
        r = self.run_cli("analyse", "1", "--join", "p1:3", "--yes")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("join:  p1:3 joined", r.stdout)
        data = pt.load_item(item)
        self.assertEqual([s["staves"] for s in data["systems"]], [6])
        self.assertEqual(data["system_joins"], ["p1:3"])
        r = self.run_cli("analyse", "1", "--yes")                  # kept by a later analysis
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("1 join(s) kept", r.stdout)
        data = pt.load_item(item)
        self.assertEqual([s["staves"] for s in data["systems"]], [6])
        self.assertEqual(data["system_joins"], ["p1:3"])
        r = self.run_cli("analyse", "1", "--join", "p1:3")          # twice: refused
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("joined already", r.stdout + r.stderr)
        r = self.run_cli("analyse", "1", "--unjoin", "p1:3", "--yes")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        data = pt.load_item(item)
        self.assertEqual([s["staves"] for s in data["systems"]], [3, 3])
        self.assertNotIn("system_joins", data)

    def test_analyse_drop_and_undrop_end_to_end(self):
        # `analyse --drop p1.s1` leaves the system out without an analysis, every later
        # analysis keeps it, the next system starts at bar 1; `--undrop` puts it back
        make_score_pdf(str(self.share / "inbox" / "chorale.pdf"))
        r = self.run_cli("new", stdin="1\n\nTest Chorale\nJ. H. Schein\n\nA,T,B\n\n\n")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        item = next((self.share / "library").iterdir())
        r = self.run_cli("analyse", "1", "--drop", "p1.s1")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("drop:  p1.s1 left out", r.stdout)
        data = pt.load_item(item)
        self.assertEqual(data["systems_drop"], ["p1.s1"])
        self.assertEqual(data["systems"][0]["map"], ["-", "-", "-"])
        self.assertEqual(data["systems"][1]["bar"], 1)
        r = self.run_cli("analyse", "1", "--yes", stdin="\n")          # kept by a later analysis
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        data = pt.load_item(item)
        self.assertEqual(data["systems_drop"], ["p1.s1"])
        self.assertEqual(data["systems"][0]["map"], ["-", "-", "-"])
        r = self.run_cli("analyse", "1", "--drop", "p1.s1")             # twice: refused
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("dropped already", r.stdout + r.stderr)
        r = self.run_cli("analyse", "1", "--drop", "p9.s1")
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("no such system", r.stdout + r.stderr)
        r = self.run_cli("analyse", "1", "--undrop", "p1.s1")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        data = pt.load_item(item)
        self.assertNotIn("systems_drop", data)
        self.assertNotIn("-", data["systems"][0]["map"])

    def test_bars_menu_marks_by_bar_number(self):
        make_score_pdf(str(self.share / "inbox" / "chorale.pdf"))
        r = self.run_cli("new", stdin="1\n\nTest Chorale\nJ. H. Schein\n\nA,T,B\n\n\n")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        r = self.run_cli("bars", "1", stdin="m 2 3\nm 99\n\n")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("bars 1-", r.stdout)                       # bar range of each line
        self.assertIn("mark at bar 2: added", r.stdout)
        self.assertIn("mark at bar 3: added", r.stdout)
        self.assertIn("no bar 99", r.stdout)
        self.assertIn("mark B at bar 3", r.stdout)                # letter and real bar number
        data = pt.load_item(next((self.share / "library").iterdir()))
        self.assertEqual(data["bar_rules"]["marks_add"], [2, 3])

    def test_bars_menu_delete_add_undo_and_build(self):
        make_score_pdf(str(self.share / "inbox" / "chorale.pdf"))
        r = self.run_cli("new", stdin="1\n\nTest Chorale\nJ. H. Schein\n\nA,T,B\n\n\n")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        item = next((self.share / "library").iterdir())
        raw = pt.load_item(item)["systems"][0]["bars"]
        r = self.run_cli("bars", "1", stdin="d 1:1\nb 1\nd 1:9\na 1:1 40\nu 1\n\n")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("bars edited", r.stdout)
        self.assertIn("no barline to delete after bar 9", r.stdout)  # bar 9 does not exist
        data = pt.load_item(item)
        self.assertEqual(data["bar_rules"]["bar_edits"], [f"p1.s1:j1/{raw}"])   # a: then u removed it
        self.assertEqual(data["systems"][0]["bars"], raw)           # detection stays as detected
        self.assertEqual(len(data["systems"][0]["bar_nums"]), raw - 1)
        # the build applies the edit to the barlines (one bar less in line 1)
        r = self.run_cli("rebuild", "1", stdin="\n\n")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        # analyse again: the edit stays while the line has the same bars
        r = self.run_cli("analyse", "1", "--yes", stdin="\n")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual(pt.load_item(item)["bar_rules"]["bar_edits"], [f"p1.s1:j1/{raw}"])
        r = self.run_cli("bars", "1", stdin="u 1\n\n")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertNotIn("bar_edits", pt.load_item(item)["bar_rules"])

    def test_build_stops_on_printed_number_mismatch_until_kept(self):
        make_score_pdf(str(self.share / "inbox" / "chorale.pdf"))
        r = self.run_cli("new", stdin="1\n\nTest Chorale\nJ. H. Schein\n\nA,T,B\n\n\n")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        item = next((self.share / "library").iterdir())
        data = pt.load_item(item)
        # two printed numbers agree: line 2 starts at bar 9, the count says 4
        data["systems"][1]["anchors"] = [[0, 9], [1, 10]]
        pt.renumber(data)
        pt.save_item(item, data)
        ms = pt.bar_mismatches(pt.effective_systems(data["systems"], data["bar_rules"]),
                               data["bar_rules"])
        self.assertEqual([m["id"] for m in ms], [data["systems"][1]["id"]])
        parts_before = sorted(p.name for p in (item / "parts").glob("*.pdf"))
        r = self.run_cli("rebuild", "1", stdin="n\n\n")           # asked; left open
        self.assertIn("keep the printed numbers", r.stdout)
        self.assertIn("left open", r.stdout)
        self.assertIn("printed", r.stdout + r.stderr)
        # the stopped build leaves the earlier parts alone (0.3.0-dev.32)
        self.assertEqual(sorted(p.name for p in (item / "parts").glob("*.pdf")), parts_before)
        self.assertFalse((item / "parts.new").exists())
        r = self.run_cli("bars", "1", stdin="k 2\n\n")           # keep the printed numbers
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual(len(pt.load_item(item)["bar_rules"]["bars_ack"]), 1)
        r = self.run_cli("rebuild", "1", stdin="\n\n")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertTrue(any((item / "parts").glob("*.pdf")))

    def test_new_keeps_the_typed_title_when_stopped_at_the_composer(self):
        make_score_pdf(str(self.share / "inbox" / "chorale.pdf"))
        r = self.run_cli("new", stdin="1\n\nMy Own Title\n")            # end of input at the composer
        self.assertIn("answers given are kept", r.stdout)
        item = next((self.share / "library").iterdir())
        self.assertEqual(pt.load_item(item)["title"], "My Own Title")

    def test_new_saves_the_title_before_it_asks_for_the_composer(self):
        # a browser reload during the composer question keeps the files as they are then
        make_score_pdf(str(self.share / "inbox" / "chorale.pdf"))
        env = dict(os.environ, PARTITOR_ALLOW_ROOT="1", PARTITOR_LIBRARY=str(self.share))
        p = subprocess.Popen([sys.executable, SRC, "new"], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                             stderr=subprocess.STDOUT, env=env, cwd=self.tmp.name)
        seen = bytearray()

        def read():
            for ch in iter(lambda: p.stdout.read(1), b""):
                seen.extend(ch)
        threading.Thread(target=read, daemon=True).start()
        try:
            p.stdin.write(b"1\n\nMy Own Title\n")
            p.stdin.flush()
            end = time.monotonic() + 120
            while b"composer, full name" not in seen and time.monotonic() < end and p.poll() is None:
                time.sleep(0.1)
            self.assertIn(b"composer, full name", bytes(seen))
            item = next((self.share / "library").iterdir())
            self.assertEqual(pt.load_item(item)["title"], "My Own Title")    # saved while the question waits
        finally:
            p.kill()
            p.wait()
            p.stdin.close()
            p.stdout.close()

    def test_analyse_again_says_the_time_first(self):
        make_score_pdf(str(self.share / "inbox" / "chorale.pdf"))
        r = self.run_cli("new", stdin="1\n\nTest Chorale\nJ. H. Schein\n\nA,T,B\n\nn\n")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        item = next((self.share / "library").iterdir())
        self.assertTrue((item / "cache" / "timing.json").is_file())       # the page time is kept
        r = self.run_cli("analyse", "1", stdin="n\n")
        self.assertIn("analysis time: all 1 page(s) are in the saved analysis", r.stdout)
        self.assertLess(r.stdout.index("analysis time:"), r.stdout.index("Analyse again?"))
        for f in (item / "cache").glob("*.pcache"):
            f.unlink()
        r = self.run_cli("analyse", "1", stdin="n\n")
        self.assertIn("analysis time: 1 of 1 page(s) to analyse, under a minute on this computer", r.stdout)

    def test_time_text(self):
        from partitor import cli_common, hooks
        self.assertEqual(cli_common.time_text(0, 12, 70.0),
                         "analysis time: all 12 page(s) are in the saved analysis: a few seconds")
        self.assertIn("no time measured yet", cli_common.time_text(3, 12, None))
        with mock.patch.object(hooks, "can_fork", return_value=False):
            self.assertEqual(cli_common.time_text(12, 12, 70.0),
                             "analysis time: 12 of 12 page(s) to analyse, about 14 minute(s) on this computer")
        with mock.patch.object(hooks, "can_fork", return_value=True):
            self.assertIn("up to about 14 minute(s)", cli_common.time_text(12, 12, 70.0))

    def test_new_build_later(self):
        make_score_pdf(str(self.share / "inbox" / "chorale.pdf"))
        r = self.run_cli("new", stdin="1\n\nTest Chorale\nJ. H. Schein\nSchein\n\nn\n")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        item = next((self.share / "library").iterdir())
        data = pt.load_item(item)
        self.assertEqual(pt.item_status(data), "ready to build")
        self.assertFalse((item / "parts").exists() and any((item / "parts").iterdir()))

    def test_new_jobs_reaches_the_detect_and_build_steps(self):
        one = self.share / "one.pdf"
        make_score_pdf(str(one))
        doc = pymupdf.open()
        for _ in range(2):
            doc.insert_pdf(pymupdf.open(str(one)))
        doc.save(str(self.share / "inbox" / "chorale.pdf"))
        one.unlink()
        r = self.run_cli("new", "--jobs", "2", stdin="1\n\nTest Chorale\nJ. H. Schein\n\nA,T,B\n\n\n")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("analysing 2 page(s) with 2 worker(s)", r.stdout)     # detect
        self.assertIn("analysing 2 of 2 page(s) with 2 worker(s)", r.stdout)  # build
        item = next((self.share / "library").iterdir())
        self.assertEqual(pt.item_status(pt.load_item(item)), "built")
        h = self.run_cli("new", "--help")
        self.assertIn("--jobs", h.stdout)

    def test_composer_short(self):
        self.assertEqual(pt.composer_surname("Johann Hermann Schein"), "Schein")
        self.assertEqual(pt.composer_surname("J.S. Bach"), "Bach")
        self.assertEqual(pt.composer_surname("W. A. Mozart (1756-1791)"), "Mozart")     # not the years
        self.assertEqual(pt.composer_surname("Giovanni Gabrieli [c. 1555-1612]"), "Gabrieli")
        self.assertEqual(pt.composer_surname("Orlando Gibbons 1583-1625"), "Gibbons")
        self.assertEqual(pt.composer_surname(""), "")
        data = {"parts": ["A"], "systems": [{"map": ["A"]}], "built": {"parts": []}}
        pt.mark_pending(data, "gap", "gap", "title")
        self.assertEqual(data["pending"], ["gap", "title"])
        self.assertEqual(pt.item_status(data), "changes not built")

    def flock_state(self, path):
        """'free' or 'busy': whether a second file description can take the flock of a folder."""
        import fcntl
        fd = os.open(path, os.O_RDONLY)
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            return "free"
        except BlockingIOError:
            return "busy"
        finally:
            os.close(fd)

    def test_new_holds_the_item_lock_while_it_works(self):
        """0.8.93: `new` made the item and ran detect and build for minutes with no lock."""
        make_score_pdf(str(self.share / "inbox" / "chorale.pdf"))
        seen = []

        def detect(item, *a, **k):
            seen.append(self.flock_state(item))
            return 1                                   # detect failed: new stops at once
        old = os.environ.get("PARTITOR_LIBRARY")
        os.environ["PARTITOR_LIBRARY"] = str(self.share)
        try:
            with mock_attr(build, "run_detect", detect), \
                 mock_attr(builtins, "input", lambda *_: ""), \
                 contextlib.redirect_stdout(io.StringIO()):
                pt._engine_step(pt.cmd_new, argparse.Namespace(n="1", jobs=None))
        finally:
            if old is None:
                os.environ.pop("PARTITOR_LIBRARY", None)
            else:
                os.environ["PARTITOR_LIBRARY"] = old
        self.assertEqual(seen, ["busy"])
        item = next((self.share / "library").iterdir())
        self.assertEqual(self.flock_state(item), "free")      # released when new ends

    def test_new_asks_its_questions_as_data_through_a_handler(self):
        """The question protocol (DESIGN.md §12.6): with a handler, `new` runs on the answers it
        returns, and each question carries its key, kind and item."""
        make_score_pdf(str(self.share / "inbox" / "chorale.pdf"))
        answers = {"new.title": "Test Chorale", "new.composer": "J. H. Schein", "parts.names": "A,T,B",
                   "new.build": "n"}
        asked = []

        def handler(q):
            asked.append((q.key, q.kind, q.item))
            if q.key == "item.menu":
                menu_data.append(q.data)
            if q.key == "new.build":                           # C1: the problems before the build
                build_data.append(q.data)
            if len(asked) > 40:
                raise AssertionError(f"too many questions: {asked[-5:]}")
            return answers.pop(q.key, "")                      # once each; then Enter
        from partitor import cli_common, cli_main, cli_review
        events, menu_data, build_data = [], [], []
        ui = dict(console._UI)
        console._UI["ask"] = handler
        console._UI["event"] = lambda kind, data: events.append((kind, data))
        old = os.environ.get("PARTITOR_LIBRARY")
        os.environ["PARTITOR_LIBRARY"] = str(self.share)
        try:
            with mock_attr(builtins, "input", lambda *_: self.fail("input() on a handler run")), \
                 contextlib.redirect_stdout(io.StringIO()):
                pt._engine_step(pt.cmd_new, argparse.Namespace(n=None, jobs=None))
                pt.item_menu(next((self.share / "library").iterdir()))   # Enter: back at once
        finally:
            console._UI.update(ui)
            if old is None:
                os.environ.pop("PARTITOR_LIBRARY", None)
            else:
                os.environ["PARTITOR_LIBRARY"] = old
        item = next((self.share / "library").iterdir())
        data = pt.load_item(item)
        self.assertEqual((data["title"], data["parts"]), ("Test Chorale", ["A", "T", "B"]))
        self.assertEqual(pt.item_status(data), "ready to build")
        iid = data["id"]
        keys = [k for k, _, _ in asked]
        self.assertEqual(keys[:6], ["new.pdf", "new.pages", "new.title", "new.composer", "new.composer_short",
                                    "parts.names"])
        self.assertEqual(keys[-2], "new.build")
        kinds = {k: (kind, it) for k, kind, it in asked}
        self.assertEqual(kinds["new.pdf"], ("choice", None))           # before the item exists
        self.assertEqual(kinds["new.pages"], ("range", None))
        self.assertEqual(kinds["new.title"], ("text", iid))
        self.assertEqual(kinds["new.build"], ("yesno", iid))
        self.assertEqual(keys[-1], "item.menu")
        steps = [d for k, d in events if k == "analysis"]                # the page's progress bar
        self.assertTrue(steps)
        self.assertEqual(steps[-1]["step"], steps[-1]["steps"])
        self.assertIn(("proof", {"folder": item.name}), events)
        self.assertEqual(events[-2], ("item", {"folder": item.name, "id": iid}))
        probs = pt.problems(data)                                       # the page's problem list
        self.assertEqual(events[-1], ("problems", {"id": iid, "problems": probs}))
        self.assertEqual(menu_data, [{"problems": probs, "steps": pt.job_steps(data, probs),
                                      "built": pt.built_parts(data), "change": pt.last_change(item),
                                      "said": "", "outputs": cli_main.menu_outputs(data),
                                      **cli_review.history_data(item),
                                      "notes": cli_common.menu_notes(item, data)}])
        self.assertEqual(build_data, [{"problems": probs}])

    def test_the_item_lock_survives_the_rename_of_the_folder(self):
        """`new` renames the folder (slug) while it holds the lock: the lock is on the folder itself."""
        old = Path(self.tmp.name, "2026-11-0001-new")
        old.mkdir()
        with pt.item_lock(old):
            final = Path(self.tmp.name, "2026-11-0001-schein-x")
            os.replace(old, final)
            self.assertEqual(self.flock_state(final), "busy")
        self.assertEqual(self.flock_state(final), "free")

    def test_new_stopped_keeps_pdf_in_inbox(self):
        make_score_pdf(str(self.share / "inbox" / "chorale.pdf"))
        r = self.run_cli("new", stdin="1\nq\n")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("stays in the inbox", r.stdout)
        self.assertTrue((self.share / "inbox" / "chorale.pdf").is_file())
        self.assertEqual(list((self.share / "library").iterdir()), [])

    def test_library_folder_not_set_up(self):
        (self.share / "library").rmdir()
        r = self.run_cli("list")
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("library folder not set up", r.stderr)
        self.assertIn("partitor-init", r.stderr)

    def test_library_folder_not_found(self):
        shutil.rmtree(self.share)
        r = self.run_cli("list")
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("library folder not found", r.stderr)
        self.assertIn("NAS", r.stderr)
        self.assertNotIn("partitor-init", r.stderr)

    def test_library_folder_not_readable(self):
        """0.10.2: a library folder the user may not enter gave a PermissionError traceback."""
        self.share.chmod(0)
        try:
            if os.access(self.share, os.R_OK | os.X_OK):
                self.skipTest("this user ignores the folder mode (root)")
            r = self.run_cli("list")
        finally:
            self.share.chmod(0o755)
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("library folder not readable", r.stderr)
        self.assertNotIn("Traceback", r.stderr)
        self.assertNotIn("not set up", r.stderr)

    def test_engine_refuses_root(self):
        if os.geteuid() != 0:
            self.skipTest("not root")
        env = {k: v for k, v in os.environ.items() if k != "PARTITOR_ALLOW_ROOT"}
        r = subprocess.run([sys.executable, SRC, "list"], capture_output=True, text=True,
                           env=env)
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("does not run as root", r.stderr)


@needs_deps
class TestJoinKeepsNames(unittest.TestCase):
    """analyse --join, then --unjoin: the operator's names and settings come back."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.share = Path(self.tmp.name, "share")
        (self.share / "inbox").mkdir(parents=True)
        (self.share / "library").mkdir()

    def cli(self, *args, stdin="", ok=True):
        env = dict(os.environ, PARTITOR_ALLOW_ROOT="1", PARTITOR_LIBRARY=str(self.share))
        r = subprocess.run([sys.executable, SRC, *args], input=stdin, capture_output=True,
                           text=True, env=env, cwd=self.tmp.name, timeout=600)
        if ok:
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        return r

    def make(self, systems=2):
        make_score_pdf(str(self.share / "inbox" / "chorale.pdf"), systems=systems)
        self.cli("new", stdin="1\n\nTest Chorale\nJ. H. Schein\n\nB1,A1,C1\n\n\n")
        self.item = next((self.share / "library").iterdir())

    def data(self):
        return pt.load_item(self.item)

    def unused(self):
        d = self.data()
        used = {x for e in d["systems"] for x in e["map"]}
        return [x for x in d["parts"] if x not in used]

    def edit(self):
        """Work that a join must not lose."""
        self.cli("groups", "1", stdin="Low=2,3\n\n")
        self.cli("cue", "1", "1=2", "--parts", "C1")
        self.cli("set", "1", "A1:ambitus=C4-F5", "B1:short=Bs")
        d = self.data()
        d["skip"] = ["C1"]
        pt.save_item(self.item, d)

    def saved_work(self):
        d = self.data()
        return {k: d.get(k) for k in ("parts", "groups", "cues", "ambitus", "skip")} | {
            "maps": [e["map"] for e in d["systems"]], "short": d["layout"]["parts"]["B1"]}

    def test_unjoin_brings_back_names_and_settings(self):
        self.make()
        self.edit()
        before = self.saved_work()
        self.assertEqual(before["parts"], ["B1", "A1", "C1"])
        self.cli("analyse", "1", "--join", "p1:3", "--yes")
        self.assertEqual(self.data()["parts"], before["parts"])   # the names stay, the joined system is asked
        self.assertEqual(self.data()["systems"][0]["map"], ["?"] * 6)
        self.assertEqual([j["cut"] for j in self.data()["join_undo"]], ["p1:3"])
        r = self.cli("analyse", "1", "--unjoin", "p1:3", "--yes")
        self.assertEqual(self.saved_work(), before)
        self.assertIn("names and settings from before the join", r.stdout)
        self.assertNotIn("join_undo", self.data())
        self.assertNotIn("join_restore", self.data())

    def test_the_snapshot_stays_through_another_analysis(self):
        self.make()
        self.cli("analyse", "1", "--join", "p1:3", "--yes")
        self.cli("analyse", "1", "--yes")
        self.cli("analyse", "1", "--unjoin", "p1:3", "--yes")
        self.assertEqual(self.data()["parts"], ["B1", "A1", "C1"])

    def test_j_in_the_choices_saves_a_snapshot(self):
        self.make()
        d = self.data()
        d["systems"][0]["map"] = ["?"] * 3
        pt.save_item(self.item, d)
        self.cli("rebuild", "1", stdin="j\nq\n", ok=False)
        self.assertEqual([j["cut"] for j in self.data()["join_undo"]], ["p1:3"])
        self.cli("analyse", "1", "--unjoin", "p1:3", "--yes")
        self.assertEqual(self.data()["parts"], ["B1", "A1", "C1"])

    def test_two_joins_undone_in_reverse_order(self):
        self.make(systems=3)
        self.cli("analyse", "1", "--join", "p1:3", "--yes")
        self.cli("parts", "1", stdin="1=First\n\n")
        middle = self.data()["parts"]
        self.cli("analyse", "1", "--join", "p1:6", "--yes")
        self.cli("analyse", "1", "--unjoin", "p1:6", "--yes")
        self.assertEqual(self.data()["parts"], middle)
        self.cli("analyse", "1", "--unjoin", "p1:3", "--yes")
        self.assertEqual(self.data()["parts"], ["B1", "A1", "C1"])

    def test_an_older_join_undone_first_leaves_no_unused_part(self):
        self.make(systems=3)
        self.cli("analyse", "1", "--join", "p1:3", "--yes")
        self.cli("analyse", "1", "--join", "p1:6", "--yes")
        r = self.cli("analyse", "1", "--unjoin", "p1:3", "--yes")
        self.assertNotIn("not the latest join", r.stdout)          # the split is exact: no warning (1.1.0)
        self.assertNotIn("join_undo", self.data())
        self.assertEqual(self.unused(), [])

    def test_a_join_with_no_snapshot_leaves_no_unused_part(self):
        self.make()
        self.cli("analyse", "1", "--join", "p1:3", "--yes")
        d = self.data()
        del d["join_undo"]                       # joined by an earlier version
        pt.save_item(self.item, d)
        self.cli("analyse", "1", "--unjoin", "p1:3", "--yes")
        self.assertEqual(len(self.data()["parts"]), 3)
        self.assertEqual(self.unused(), [])

    def test_a_failed_analysis_keeps_the_restore_for_the_next_one(self):
        self.make()
        self.cli("analyse", "1", "--join", "p1:3", "--yes")
        src = next(self.item.glob("*-source.pdf"))
        pdf = src.read_bytes()
        src.write_bytes(b"not a pdf")
        self.cli("analyse", "1", "--unjoin", "p1:3", "--yes", ok=False)
        self.assertIn("join_restore", self.data())
        src.write_bytes(pdf)
        self.cli("analyse", "1", "--yes")
        self.assertEqual(self.data()["parts"], ["B1", "A1", "C1"])
        self.assertNotIn("join_restore", self.data())


@needs_deps
class TestItemLock(unittest.TestCase):
    """item_lock and locks_item (0.8.38): one command at a time on one item."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        (self.root / "inbox").mkdir()
        self.item = self.root / "library" / "2026-10-0007-x"
        self.item.mkdir(parents=True)
        pt.save_item(self.item, {"id": "2026-10-0007", "slug": "x", "parts": ["A"], "layout": {}})
        self.env = mock.patch.dict(os.environ, {"PARTITOR_LIBRARY": str(self.root)})
        self.env.start()
        pt._reset_counts()                      # the verdict of `set` is about this test, not an earlier one of the process

    def tearDown(self):
        self.env.stop()
        self.tmp.cleanup()

    def holder(self):
        """A second process that holds the lock of the item until it is stopped."""
        code = ("import fcntl, os, sys, time; fd = os.open(sys.argv[1], os.O_RDONLY); "
                "fcntl.flock(fd, fcntl.LOCK_EX); print('held', flush=True); time.sleep(60)")
        p = subprocess.Popen([sys.executable, "-c", code, str(self.item)], stdout=subprocess.PIPE, text=True)
        self.addCleanup(self.stop, p)
        self.assertEqual(p.stdout.readline().strip(), "held")
        return p

    @staticmethod
    def stop(p):
        p.kill()
        p.wait()
        p.stdout.close()

    def test_a_second_process_cannot_take_the_lock(self):
        self.holder()
        with self.assertRaises(pt.ItemBusy) as cm:
            with pt.item_lock(self.item):
                self.fail("got the lock")
        self.assertEqual(str(cm.exception), "2026-10-0007")

    def test_the_same_process_may_lock_again_and_the_lock_ends_with_the_outer_one(self):
        lib = sys.modules["partitor.library"]
        with pt.item_lock(self.item):
            with pt.item_lock(self.item):
                self.assertEqual(len(lib._LOCKS), 1)
            self.assertEqual(len(lib._LOCKS), 1)
        self.assertEqual(lib._LOCKS, {})
        code = ("import fcntl, os, sys; fd = os.open(sys.argv[1], os.O_RDONLY); "
                "fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB); print('free')")
        r = subprocess.run([sys.executable, "-c", code, str(self.item)], capture_output=True, text=True)
        self.assertEqual(r.stdout.strip(), "free", r.stderr)

    def test_set_on_an_item_in_use_stops_and_changes_nothing(self):
        """A `set` during a rebuild was saved, then marked built by the rebuild (0.8.38)."""
        self.holder()
        before = Path(self.item, "2026-10-0007-score.yaml").read_text(encoding="utf-8")
        out = io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
            with self.assertRaises(SystemExit):
                pt.cmd_set(argparse.Namespace(id="2026-10-0007", pairs=["gap=12"], build=False))
        self.assertIn("item 2026-10-0007 is in use", out.getvalue())
        self.assertEqual(Path(self.item, "2026-10-0007-score.yaml").read_text(encoding="utf-8"), before)

    def menu(self, *answers, look=None):
        """item_menu with typed answers. look(answer) is called when an answer is taken. -> the output."""
        left = list(answers)

        def typed(prompt=""):
            if look:
                look(left[0])
            return left.pop(0)
        out = io.StringIO()
        with mock.patch("builtins.input", typed), contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
            pt.item_menu(self.item)
        return out.getvalue()

    def test_the_menu_key_k_stops_while_another_command_works_on_the_piece(self):
        """An answer of the ambitus menu was saved over the change of the command that ran meanwhile."""
        data = pt.load_item(self.item)
        pt.save_item(self.item, {**data, "ambitus": {"A": {"range": "C4-F5", "from": "operator"}}})
        self.holder()
        out = self.menu("k", "")
        self.assertIn("2026-10-0007: in use by another partitor command", out)
        self.assertNotIn("C4-F5", out)

    def test_the_menu_key_k_holds_the_lock_and_reads_the_piece_again(self):
        data = pt.load_item(self.item)
        pt.save_item(self.item, {**data, "ambitus": {"A": {"range": "C4-F5", "from": "operator"}}})
        locks = []

        def look(answer):
            if answer == "k":                          # another command saves while the menu waits
                d = pt.load_item(self.item)
                d["ambitus"]["A"]["range"] = "D4-G5"
                pt.save_item(self.item, d)
            locks.append((answer, len(sys.modules["partitor.library"]._LOCKS)))
        out = self.menu("k", "", "", look=look)
        self.assertIn("A: D4-G5", out)
        self.assertEqual(locks, [("k", 0), ("", 1), ("", 0)])

    def test_without_locks_on_the_file_system_the_command_goes_on(self):
        lib = sys.modules["partitor.library"]

        def no_locks(fd, op):
            raise OSError(95, "Operation not supported")
        with mock.patch.object(lib.fcntl, "flock", no_locks):
            with contextlib.redirect_stdout(io.StringIO()):
                rc = pt.cmd_set(argparse.Namespace(id="2026-10-0007", pairs=["gap=12"], build=False))
        self.assertEqual(rc, 0)
        self.assertEqual(pt.load_item(self.item)["layout"]["gap"], 12.0)

    def test_set_with_no_pairs_lists_every_key_and_changes_nothing(self):
        """0.8.46 (F9): `set ID` alone listed nothing (a usage error); now every key of `set`."""
        data = pt.load_item(self.item)
        data["layout"] = {"gap": 12.0, "parts": {"A": {"page_count": 4, "foldouts": "on"}}}
        pt.save_item(self.item, data)
        before = Path(self.item, "2026-10-0007-score.yaml").read_text(encoding="utf-8")
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            rc = pt.cmd_set(argparse.Namespace(id="2026-10-0007", pairs=[], build=False))
        self.assertEqual(rc, 0)
        text = out.getvalue()
        for name, (lk, _) in pt.SET_KEYS.items():
            if lk is not None:
                self.assertRegex(text, rf"\n[ *] {name} ", name)
        self.assertRegex(text, r"\n\* gap +12\.0 +10\.0 +1-40\n")
        self.assertRegex(text, r"foldouts +off +off +off \| on")
        self.assertIn("A: pages=4, foldouts=on", text)                       # the names `set` takes
        self.assertEqual(Path(self.item, "2026-10-0007-score.yaml").read_text(encoding="utf-8"), before)
        r = subprocess.run([sys.executable, str(Path(LIB, "partitor-engine")), "set", "--help"],
                           capture_output=True, text=True, env={**os.environ, "PARTITOR_ALLOW_ROOT": "1"})
        self.assertIn("none: list every key", " ".join(r.stdout.split()))

    def test_set_list_shows_the_ranges(self):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            self.assertEqual(pt.cmd_set(argparse.Namespace(id="2026-10-0007", pairs=[],
                                                           build=False)), 0)
        text = out.getvalue()
        for name, (lo, hi) in pt.SET_RANGES.items():
            self.assertRegex(text, rf"\n[ *] {name} +\S+ +\S+ +{lo:g}-{hi:g}\n", name)
        self.assertRegex(text, r"\n  margin_top +\S+ +\S+ +number\n")      # margins keep their own check
        self.assertIn("(10, 1-40; --gap)", pt.LAYOUT_HELP)

    def test_every_command_that_changes_an_item_holds_its_lock(self):
        for name in ("cmd_set", "cmd_rebuild", "cmd_repage", "cmd_pages", "cmd_plan", "cmd_parts",
                     "cmd_groups", "cmd_bars", "cmd_meta", "cmd_analyse", "cmd_proof", "cmd_rename",
                     "cmd_reid", "cmd_expand", "cmd_contract"):
            self.assertTrue(hasattr(getattr(pt, name), "__wrapped__"), name)
        self.assertFalse(hasattr(pt.cmd_show, "__wrapped__"))


class TestYamlLoad(unittest.TestCase):
    """config.yaml_load (0.8.35): the C loader of libyaml, the same data as yaml.safe_load."""

    DATA = {"id": "2026-10-0001", "title": "Maria, gegreüsset — “seist” du", "pages": "1-12",
            "dpi": 400, "gap": 10.0, "zero": "08", "flag": "on", "none": None, "date": "2026-10-28 00:05",
            "map": ["Alto", "-", "?"], "nested": {"Trombones": {"breaks": [35, 61], "short": "Trb."}},
            "built": {"parts": [{"part": "A", "staff_mm": 5.56, "reflow": False}]}}

    def test_same_data_as_safe_load_on_a_saved_item(self):
        import yaml
        with tempfile.TemporaryDirectory() as d:
            item = Path(d, "2026-10-0001-x")
            item.mkdir()
            pt.save_item(item, dict(self.DATA))
            text = Path(item, "2026-10-0001-score.yaml").read_text(encoding="utf-8")
            self.assertEqual(pt.yaml_load(text), yaml.safe_load(text))
            self.assertEqual(pt.load_item(item), yaml.safe_load(text))

    def test_uses_the_c_loader_when_there_is_one(self):
        import yaml
        if not getattr(yaml, "CSafeLoader", None):
            self.skipTest("PyYAML without libyaml")
        seen = []
        real = yaml.load

        def spy(text, Loader):
            seen.append(Loader)
            return real(text, Loader=Loader)
        with mock.patch.object(yaml, "load", spy):
            pt.yaml_load("a: 1\n")
        self.assertEqual(seen, [yaml.CSafeLoader])

    def test_pure_python_loader_without_libyaml_and_no_unsafe_tags(self):
        import yaml
        saved = getattr(yaml, "CSafeLoader", None)
        try:
            if hasattr(yaml, "CSafeLoader"):
                delattr(yaml, "CSafeLoader")
            self.assertEqual(pt.yaml_load("a: [1, 2]\n"), {"a": [1, 2]})
        finally:
            if saved is not None:
                yaml.CSafeLoader = saved
        with self.assertRaises(yaml.YAMLError):          # safe: no Python objects
            pt.yaml_load("x: !!python/object/apply:os.system ['true']\n")

    def test_load_item_reads_through_yaml_load(self):
        cfg = sys.modules["partitor.config"]
        seen = []
        real = cfg.yaml_load
        with tempfile.TemporaryDirectory() as d:
            item = Path(d, "2026-10-0001-x")
            item.mkdir()
            pt.save_item(item, {"id": "2026-10-0001"})
            with mock_attr(cfg, "yaml_load", lambda t: seen.append(1) or real(t)):
                pt.load_item(item)
        self.assertEqual(seen, [1])


class TestBuildModule(unittest.TestCase):
    """build owns run_build and cmd_build (R1 names, no shim) and the LAST_BUILD list."""

    def test_patched_names_are_held_by_the_build_module_only(self):
        self.assertEqual(package_holders("run_build"), ["partitor.build"])    # no copy anywhere
        self.assertEqual(package_holders("cmd_build"), ["partitor.build"])
        self.assertEqual(build.run_build.__module__, "partitor.build")
        self.assertEqual(build.cmd_build.__module__, "partitor.build")
        self.assertIs(pt.run_detect, build.run_detect)         # the view finds it on its owner
        self.assertIs(pt.annotate_proof, sys.modules["partitor.proof"].annotate_proof)

    def test_last_build_is_one_list_changed_in_place(self):
        self.assertIs(pt.LAST_BUILD, build.LAST_BUILD)
        build.LAST_BUILD.clear()
        build.LAST_BUILD.append({"part": "A"})
        self.assertEqual(pt.LAST_BUILD, [{"part": "A"}])
        build.LAST_BUILD.clear()
        self.assertIs(pt.LAST_BUILD, build.LAST_BUILD)

    def test_run_build_calls_the_cmd_build_of_the_build_module(self):
        seen = []
        real = build.cmd_build

        def spy(ns):
            seen.append(ns.parts_dir)
            return 1
        with tempfile.TemporaryDirectory() as tmp:
            item = Path(tmp, "2026-10-0007-x")
            item.mkdir()
            pt.save_item(item, {"id": "2026-10-0007", "slug": "x", "composer": "Schein",
                                "title": "Nun", "parts": ["A"], "layout": {}})
            (item / "2026-10-0007-source.pdf").write_bytes(b"%PDF")
            build.cmd_build = spy
            try:
                with open(os.devnull, "w") as dn, contextlib.redirect_stdout(dn):
                    rc = build.run_build(item)
            finally:
                build.cmd_build = real
        self.assertEqual(rc, 1)
        self.assertEqual(len(seen), 1)
        self.assertIs(build.cmd_build, real)

    def test_main_dispatches_build_through_the_module(self):
        if os.geteuid() == 0:
            self.skipTest("the engine refuses root")
        seen = []
        real_argv = sys.argv
        real = build.cmd_build
        build.cmd_build = lambda ns: seen.append(ns.pdf) or 7
        sys.argv = ["partitor", "build", "x.pdf"]
        try:
            rc = pt.main()
        finally:
            sys.argv = real_argv
            build.cmd_build = real
        self.assertEqual(rc, 7)
        self.assertEqual(seen, ["x.pdf"])


@needs_deps
class TestCliModules(unittest.TestCase):
    """The CLI helpers sit in cli_common; cmd_rebuild (an R1 name) sits in cli_items."""

    RING = ("saved", "_item_or_die", "_lib_or_die", "cmd_set", "_cmd_step", "bar_summary")

    def test_ring_helpers_are_one_set_of_objects_in_cli_common(self):
        common = sys.modules["partitor.cli_common"]
        for name in self.RING:
            with self.subTest(name=name):
                self.assertEqual(getattr(common, name).__module__, "partitor.cli_common")
                self.assertIs(getattr(pt, name), getattr(common, name))        # the view finds it
        for mod in ("cli_bars", "cli_parts", "cli_items"):
            m = sys.modules["partitor." + mod]
            for name in self.RING:
                self.assertNotIn(name, vars(m).get("__annotations__", {}))
                if name in vars(m):
                    self.assertIs(vars(m)[name], getattr(common, name))        # imported, not copied

    def test_cmd_rebuild_is_held_by_cli_items_only_and_main_dispatches_to_it(self):
        self.assertEqual(package_holders("cmd_rebuild"), ["partitor.cli_items"])
        self.assertEqual(cli_items.cmd_rebuild.__module__, "partitor.cli_items")
        if os.geteuid() == 0:
            self.skipTest("the engine refuses root")
        seen = []
        real_argv = sys.argv
        real = cli_items.cmd_rebuild
        cli_items.cmd_rebuild = lambda ns: seen.append(ns.id) or 5
        sys.argv = ["partitor", "rebuild", "2026-10-0001"]
        try:
            rc = pt.main()
        finally:
            sys.argv = real_argv
            cli_items.cmd_rebuild = real
        self.assertEqual(rc, 5)
        self.assertEqual(seen, ["2026-10-0001"])

    def test_the_menu_command_r_calls_the_cmd_rebuild_of_cli_items(self):
        seen = []
        real = cli_items.cmd_rebuild
        cli_items.cmd_rebuild = lambda ns: seen.append(ns.id) or 0
        answers = iter(["r", ""])
        real_in = builtins.input
        builtins.input = lambda prompt="": next(answers)
        with tempfile.TemporaryDirectory() as tmp:
            item = Path(tmp, "2026-10-0008-x")
            item.mkdir()
            pt.save_item(item, {"id": "2026-10-0008", "slug": "x", "composer": "Schein",
                                "title": "Nun", "parts": ["A"], "layout": {}})
            try:
                with open(os.devnull, "w") as dn, contextlib.redirect_stdout(dn):
                    pt.item_menu(item)
            finally:
                builtins.input = real_in
                cli_items.cmd_rebuild = real
        self.assertEqual(seen, ["2026-10-0008"])
