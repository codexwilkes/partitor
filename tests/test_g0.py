# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Nathan Wilkes
"""Tests for the run control of tools/g0_golden.py: the timing table, the order in which cases
start, and the default number of workers. The cases themselves (the engine runs) are not run here.
They need the golden files and take minutes.

Run: python3 -m unittest -v tests/test_g0.py
"""
import hashlib
import importlib.util
import os
import tempfile
import unittest
from pathlib import Path

HERE = os.path.dirname(os.path.abspath(__file__))
TOOL = os.path.join(HERE, "..", "tools", "g0_golden.py")

try:
    import pymupdf  # noqa: F401
    import yaml  # noqa: F401
    HAVE_DEPS = True
except ImportError:                      # pragma: no cover
    HAVE_DEPS = False


def load_tool():
    spec = importlib.util.spec_from_file_location("g0_golden", TOOL)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


@unittest.skipUnless(HAVE_DEPS, "pymupdf or yaml missing")
class TestG0RunControl(unittest.TestCase):
    def setUp(self):
        self.g0 = load_tool()

    def test_a_check_does_not_overwrite_the_images_of_an_earlier_one(self):
        with tempfile.TemporaryDirectory() as tmp:
            stem = os.path.join(tmp, "golden-1.0.0")
            first = self.g0.diff_dir(None, stem, now=0)
            first.mkdir(parents=True)
            (first / "a.png").write_bytes(b"x")
            second = self.g0.diff_dir(None, stem, now=0)
            self.assertNotEqual(first, second)
            self.assertEqual(first.parent, Path(stem + "-diffs"))
            self.assertTrue((first / "a.png").is_file())

    def test_help_cases_cover_every_command(self):
        import argparse
        import sys
        sys.path.insert(0, os.path.join(HERE, "..", "lib"))
        from partitor import cli_main
        sp = next(a for a in cli_main.build_parser()._actions if isinstance(a, argparse._SubParsersAction))
        self.assertEqual(sorted(self.g0.SUBCOMMANDS), sorted(sp.choices))

    def test_norm_leaves_out_the_cache_and_time_lines(self):
        t = ("a\n     analysis cache: 2 of 2 page(s) found\n"
             "     analysis time: 3 of 12 page(s) to analyse, about 4 minute(s) on this computer\nb\n")
        self.assertEqual(self.g0.norm(t), "a\nb\n")

    def test_timed_stores_the_seconds_and_returns_the_result(self):
        sink = {}
        self.assertEqual(self.g0.timed("a", lambda: 7, sink), 7)
        self.assertIn("a", sink)
        self.assertGreaterEqual(sink["a"], 0.0)

    def test_timed_stores_the_seconds_when_the_case_raises(self):
        sink = {}

        def boom():
            raise ValueError("x")
        with self.assertRaises(ValueError):
            self.g0.timed("b", boom, sink)
        self.assertIn("b", sink)

    def test_timing_table_is_slowest_first_with_a_sum_line(self):
        lines = self.g0.format_timings({"fast": 1.0, "slow": 30.0, "mid": 5.0}, 18.0)
        self.assertEqual([l.split()[-1] for l in lines[:3]], ["slow", "mid", "fast"])
        self.assertIn("sum of 3 cases", lines[-1])
        self.assertIn("wall 18.0 s", lines[-1])
        self.assertIn("2.0 at once", lines[-1])

    def test_timing_table_ties_are_ordered_by_name(self):
        lines = self.g0.format_timings({"b": 1.0, "a": 1.0}, 2.0)
        self.assertEqual([l.split()[-1] for l in lines[:2]], ["a", "b"])

    def test_timing_table_with_zero_wall_time_does_not_divide(self):
        self.assertIn("0.0 at once", self.g0.format_timings({"a": 1.0}, 0.0)[-1])

    def test_slow_cases_start_first_and_keep_their_order(self):
        names = ["help:main", "build:base", "build:long-default", "lib:session",
                 "build:long-duplex", "pieces:multi", "lib:reduced"]
        got = [n for n, _ in self.g0.order_cases([(n, None) for n in names])]
        self.assertEqual(got, ["build:long-default", "lib:session", "build:long-duplex",
                               "lib:reduced", "help:main", "build:base", "pieces:multi"])

    def test_order_keeps_every_case_once(self):
        cases = [(f"c{i}", i) for i in range(5)] + [("lib:x", 9)]
        self.assertEqual(sorted(self.g0.order_cases(cases)), sorted(cases))

    def test_default_workers_is_four_and_the_help_says_so(self):
        self.assertEqual(self.g0.DEFAULT_WORKERS, 4)
        self.assertIn("--workers N     cases run in parallel (default 4)", self.g0.__doc__)
        self.assertIn("--timings", self.g0.__doc__)


def _png(path, w, h, fill, box=None, dark=0):
    """A grey page image: fill everywhere, `dark` inside box (x0, y0, x1, y1)."""
    import pymupdf
    px = bytearray([fill]) * (w * h)
    if box:
        for y in range(box[1], box[3]):
            for x in range(box[0], box[2]):
                px[y * w + x] = dark
    pymupdf.Pixmap(pymupdf.csGRAY, w, h, bytes(px), False).save(str(path))


@unittest.skipUnless(HAVE_DEPS, "pymupdf or yaml missing")
class TestG0PageImages(unittest.TestCase):
    def setUp(self):
        self.g0 = load_tool()
        self.tmp = tempfile.mkdtemp(prefix="pt-g0-")
        self.addCleanup(__import__("shutil").rmtree, self.tmp, True)
        self.ref, self.run, self.out = (Path(self.tmp, n) for n in ("ref", "run", "out"))
        self.ref.mkdir()
        self.run.mkdir()

    def golden(self, *hashes, case="build:x", art="pdf:a.pdf"):
        return {"cases": {case: {"artifacts": {art: {"pdf": [[10, 10, h] for h in hashes]}}}}}

    def test_page_changes_lists_only_the_pages_that_differ(self):
        old, new = self.golden("a", "b", "c"), self.golden("a", "x", "c")
        self.assertEqual(self.g0.page_changes(old, new), [("build:x", "pdf:a.pdf", 2, "b", "x")])

    def test_page_changes_ignores_a_changed_page_count_and_errors(self):
        self.assertEqual(self.g0.page_changes(self.golden("a"), self.golden("a", "b")), [])
        err = {"cases": {"build:x": {"error": "boom"}}}
        self.assertEqual(self.g0.page_changes(self.golden("a"), err), [])

    def test_diff_image_counts_changed_pixels_and_gives_the_box(self):
        _png(self.ref / "a.png", 40, 30, 255)
        _png(self.run / "b.png", 40, 30, 255, box=(5, 6, 9, 8), dark=0)
        info = self.g0.diff_image(self.ref / "a.png", self.run / "b.png", self.out.with_suffix(".png"))
        self.assertIn("8 px differ", info)
        self.assertIn("box x 5-8, y 6-7", info)
        import pymupdf
        pix = pymupdf.Pixmap(str(self.out.with_suffix(".png")))
        self.assertEqual((pix.width, pix.height), (40 * 3 + 8, 30))   # three panels, two gaps

    def test_diff_image_of_two_sizes_shows_the_sizes_and_two_panels(self):
        _png(self.ref / "a.png", 40, 30, 255)
        _png(self.run / "b.png", 50, 20, 255)
        info = self.g0.diff_image(self.ref / "a.png", self.run / "b.png", self.out.with_suffix(".png"))
        self.assertEqual(info, "size 40x30 -> 50x20")
        import pymupdf
        self.assertEqual(pymupdf.Pixmap(str(self.out.with_suffix(".png"))).width, 40 + 4 + 50)

    def test_write_diff_images_names_the_file_and_reports_a_missing_page(self):
        _png(self.ref / "a.png", 20, 20, 255)
        _png(self.run / "b.png", 20, 20, 0)
        ch = [("build:x", "pdf:p/a.pdf", 2, "a", "b"), ("build:x", "pdf:p/a.pdf", 3, "zz", "b")]
        lines, n = self.g0.write_diff_images(ch, self.ref, self.run, self.out)
        self.assertEqual(n, 1)
        self.assertTrue((self.out / "build_x-pdf_p_a.pdf-p2.png").is_file())
        self.assertIn("400 px differ", lines[0])
        self.assertIn("no image (golden page not stored)", lines[1])

    def test_keep_page_stores_by_hash_once_and_only_when_a_store_is_set(self):
        import pymupdf
        pix = pymupdf.Pixmap(pymupdf.csGRAY, 4, 4, bytes([7]) * 16, False)
        self.g0.PAGE_STORE = None
        self.g0.keep_page("h1", pix)
        self.assertEqual(list(self.ref.iterdir()), [])
        self.g0.PAGE_STORE = self.ref
        self.addCleanup(setattr, self.g0, "PAGE_STORE", None)
        self.g0.keep_page("h1", pix)
        self.g0.keep_page("h1", pix)
        self.assertEqual([f.name for f in self.ref.iterdir()], ["h1.png"])

    def test_pdf_hash_keeps_the_image_named_by_the_hash_it_returns(self):
        import pymupdf
        doc = pymupdf.open()
        doc.new_page(width=200, height=100).insert_text((20, 50), "g0")
        pdf = Path(self.tmp, "t.pdf")
        doc.save(str(pdf))
        self.g0.PAGE_STORE = self.ref
        self.addCleanup(setattr, self.g0, "PAGE_STORE", None)
        h = self.g0.pdf_hash(pdf)["pdf"][0][2]
        png = self.ref / f"{h}.png"
        self.assertTrue(png.is_file())
        self.assertEqual(hashlib.sha256(pymupdf.Pixmap(str(png)).samples).hexdigest(), h)

    def test_prune_store_drops_pages_that_are_not_in_the_golden(self):
        for h in ("a", "b", "stale"):
            _png(self.ref / f"{h}.png", 4, 4, 255)
        kept, missing = self.g0.prune_store(self.ref, self.golden("a", "b", "c"))
        self.assertEqual((kept, missing), (2, 1))
        self.assertEqual(sorted(f.stem for f in self.ref.glob("*.png")), ["a", "b"])

    def test_corpus_item_without_pdf_key_uses_the_name(self):
        from types import SimpleNamespace
        from unittest import mock
        corpus = Path(self.tmp, "corpus")
        corpus.mkdir()
        (corpus / "corpus.yaml").write_text(
            "items:\n  - {name: scan-a}\n  - {name: scan-b, note: x, expect: {systems: [3]}}\n")
        (corpus / "scan-b.pdf").write_bytes(b"%PDF-1.4\n")
        args = SimpleNamespace(corpus=str(corpus), only=None)
        cases = dict(self.g0.build_cases(args, Path("fx"), ["engine"]))
        self.assertEqual(cases["corpus:scan-a"](), {"skipped": "pdf not present"})
        with mock.patch.object(self.g0, "case_build", return_value={"ran": 1}) as cb:
            self.assertEqual(cases["corpus:scan-b"](), {"ran": 1})
        self.assertEqual(Path(cb.call_args.args[1]).name, "scan-b.pdf")

    def test_a_skipped_case_that_the_golden_holds_is_a_difference(self):
        ran, skip = {"artifacts": {}}, {"skipped": "pdf not present"}
        cmp = lambda a, b: self.g0.compare({"cases": {"corpus:x": a}}, {"cases": {"corpus:x": b}})
        self.assertEqual(cmp(ran, skip), ["corpus:x: not checked (pdf not present), but the golden has it"])
        self.assertEqual(cmp(skip, skip), [])
        self.assertEqual(cmp(skip, ran), [])

    def test_the_new_options_are_in_the_help_text(self):
        self.assertIn("--diff-dir", self.g0.__doc__)
        self.assertIn("pages     --engine", self.g0.__doc__)


@unittest.skipUnless(HAVE_DEPS, "pymupdf or yaml missing")
class TestG0YamlComments(unittest.TestCase):
    """The help comment of layout.yaml / score.yaml is not compared; their data is."""

    def setUp(self):
        self.g0 = load_tool()

    def case(self, text, art="text:layout.yaml"):
        return {"cases": {"build:x": {"artifacts": {art: {"text": text}}}}}

    def test_a_changed_comment_is_no_difference(self):
        old = self.case("# help\n# old words\nbars: 4\n")
        new = self.case("# help\n# new words\n# one more\nbars: 4\n")
        for art in ("text:layout.yaml", "lib:new:text:<ID>-score.yaml"):
            a, b = (self.case(c["cases"]["build:x"]["artifacts"]["text:layout.yaml"]["text"], art)
                    for c in (old, new))
            self.assertEqual(self.g0.compare(a, b), [], art)
            self.assertEqual(self.g0.comment_only(a, b), [f"build:x: {art}"], art)

    def test_a_changed_value_shows_beside_a_changed_comment(self):
        d = self.g0.compare(self.case("# old\nbars: 4\n"), self.case("# new\nbars: 5\n"))
        self.assertEqual(len(d), 1)
        self.assertIn("+bars: 5", d[0])
        self.assertNotIn("# new", d[0])                   # the diff shows data only

    def test_a_hash_inside_a_line_or_indented_is_data(self):
        for a, b in (("key: 'a # b'\n", "key: 'a # c'\n"), ("t: |\n  # one\n", "t: |\n  # two\n")):
            self.assertEqual(len(self.g0.compare(self.case(a), self.case(b))), 1, a)

    def test_the_stamp_is_no_difference_and_a_nested_format_is_data(self):
        """0.38.0: format, written_by and analysed_by change at each release; a golden recorded
        before them has no stamp lines."""
        old = self.case("# help\nbars: 4\n", "lib:new:text:<ID>-score.yaml")
        new = self.case("# help\nformat: 1\nwritten_by: 0.38.0\nanalysed_by: 0.38.0\nbars: 4\n",
                        "lib:new:text:<ID>-score.yaml")
        self.assertEqual(self.g0.compare(old, new), [])
        a, b = (self.case(t) for t in ("x:\n  format: 1\n", "x:\n  format: 2\n"))
        self.assertEqual(len(self.g0.compare(a, b)), 1)

    def test_other_text_keeps_its_comment_lines(self):
        a, b = (self.case(t, "text:build-stdout") for t in ("# one\n", "# two\n"))
        self.assertEqual(len(self.g0.compare(a, b)), 1)
        self.assertEqual(self.g0.comment_only(a, b), [])



@unittest.skipUnless(HAVE_DEPS, "pymupdf or yaml missing")
class TestG0GuardCases(unittest.TestCase):
    """0.58.1: the H-bar case (P-575) and the fold-out case (P-064) and its invariant."""

    def setUp(self):
        self.g0 = load_tool()
        self.tmp = tempfile.mkdtemp(prefix="g0-guard-")
        self.addCleanup(__import__("shutil").rmtree, self.tmp, True)

    def fold(self, keys):
        return {"cases": {"lib:fold": {"artifacts": {k: {} for k in keys}}}}

    def test_the_fold_case_without_fold_out_sheets_is_an_invariant_failure(self):
        bad = self.g0.check_invariants(self.fold(["rebuild:pdf:parts/02-t-x.pdf", "new:names"]))
        self.assertEqual(len(bad), 1)
        self.assertIn("lib:fold makes no fold-out", bad[0])

    def test_the_fold_case_with_fold_out_sheets_after_the_rebuild_passes(self):
        self.assertEqual(self.g0.check_invariants(self.fold(
            ["rebuild:pdf:parts/02-t-x.pdf", "rebuild:pdf:parts/02-t-x-foldout-sheets.pdf"])), [])

    def test_sheets_of_the_first_build_only_do_not_count(self):
        self.assertEqual(len(self.g0.check_invariants(self.fold(["new:pdf:parts/02-t-x-foldout-sheets.pdf"]))), 1)

    def test_no_fold_case_or_an_error_is_no_invariant_failure(self):
        self.assertEqual(self.g0.check_invariants({"cases": {}}), [])        # --only without lib:fold
        self.assertEqual(self.g0.check_invariants({"cases": {"lib:fold": {"error": "x"}}}), [])

    def test_the_fold_case_runs_its_own_steps_on_its_own_fixture(self):
        from types import SimpleNamespace
        from unittest import mock
        cases = dict(self.g0.build_cases(SimpleNamespace(corpus=None, only=None), Path("fx"), ["engine"]))
        with mock.patch.object(self.g0, "case_lib", return_value={"ran": 1}) as cl:
            cases["lib:fold"]()
        self.assertEqual(Path(cl.call_args.args[1]).name, "fold.pdf")
        steps = cl.call_args.args[2]
        self.assertIs(steps, self.g0.LIB_STEPS_FOLD)
        self.assertIn(("fold", ["set", "1", "T:foldouts=on"], "", False), steps)
        self.assertIn("build:hbar-end", cases)

    def test_the_cases_of_1_8_4_run_their_own_steps_on_their_own_fixtures(self):
        from types import SimpleNamespace
        from unittest import mock
        cases = dict(self.g0.build_cases(SimpleNamespace(corpus=None, only=None), Path("fx"), ["engine"]))
        for case, pdf, steps in (("lib:keyboard", "keyboard.pdf", self.g0.LIB_STEPS_KEYBOARD),
                                 ("lib:cues", "cues.pdf", self.g0.LIB_STEPS_CUES),
                                 ("lib:some-parts", "marks.pdf", self.g0.LIB_STEPS_SOME)):
            with self.subTest(case), mock.patch.object(self.g0, "case_lib", return_value={"ran": 1}) as cl:
                cases[case]()
                self.assertEqual(Path(cl.call_args.args[1]).name, pdf)
                self.assertIs(cl.call_args.args[2], steps)
                self.assertTrue(steps[-1][3], "the last build is in the golden")
        with mock.patch.object(self.g0, "case_build", return_value={"ran": 1}) as cb:
            cases["build:turned"]()
        self.assertEqual(Path(cb.call_args.args[1]).name, "turned.pdf")

    def test_the_fixtures_of_1_8_4_hold_what_their_cases_need(self):
        fx = Path(self.tmp, "fx4")
        tests = self.g0.load_tests(os.path.join(HERE, "support.py"))
        fx.mkdir()
        for n in [*self.g0.SYNTH, "long", "scan", "reduced", "fold", "multi"]:
            (fx / f"{n}.pdf").write_bytes(b"")
        self.assertEqual(sorted(self.g0.make_fixtures(tests, fx)), ["cues.pdf", "keyboard.pdf", "marks.pdf", "turned.pdf"])
        with pymupdf.open(fx / "keyboard.pdf") as d:
            clefs = [w[4] for p in d for w in p.get_text("words") if w[4] in "\ue050\ue062"]
            self.assertEqual((d.page_count, clefs.count("\ue050"), clefs.count("\ue062")), (2, 8, 4))
        with pymupdf.open(fx / "marks.pdf") as d:
            self.assertEqual([p.get_text().count("Allegro") for p in d], [2, 0])
        with pymupdf.open(fx / "turned.pdf") as d:
            self.assertEqual((d[0].rotation, tuple(d[0].rect)), (90, (0, 0, 612, 792)))
            x0, y0, x1, y1 = next(w[:4] for w in d[0].get_text("words") if w[4] == "Allegro")
            up = (pymupdf.Rect(x0, y0, x1, y1) * d[0].rotation_matrix).normalize()
            self.assertTrue(105 < up.x0 < 120 and up.width > 2 * up.height, up)      # it shows upright, over the first staff

    def test_the_assembly_steps_are_stored_as_text_and_other_txt_files_are_not(self):
        d = Path(self.tmp, "parts")
        d.mkdir()
        (d / "02-t-x-assemble.txt").write_text("Fold the flap\n")
        (d / "notes.txt").write_text("other\n")
        res = self.g0.artifacts(d)
        self.assertEqual(res["text:02-t-x-assemble.txt"], {"text": "Fold the flap\n"})
        self.assertNotIn("text:notes.txt", res)
        self.assertEqual(res["names"]["names"], ["02-t-x-assemble.txt", "notes.txt"])

    def test_the_new_fixtures_are_made_and_the_others_are_kept(self):
        fx = Path(self.tmp, "fx")
        fx.mkdir()
        keep = [f"{n}.pdf" for n in self.g0.SYNTH if n != "hbar-end"] + \
               ["long.pdf", "scan.pdf", "reduced.pdf", "multi.pdf", "keyboard.pdf", "marks.pdf", "turned.pdf", "cues.pdf"]
        for n in keep:                               # present: need() does not make them again
            (fx / n).write_bytes(b"")
        made = self.g0.make_fixtures(self.g0.load_tests(os.path.join(HERE, "support.py")), fx)
        self.assertEqual(sorted(made), ["fold.pdf", "hbar-end.pdf"])
        self.assertEqual(pymupdf.open(fx / "fold.pdf").page_count, self.g0.FOLD_PAGES)
        self.assertFalse((fx / "_page.pdf").exists())
        self.assertTrue(all((fx / n).stat().st_size == 0 for n in keep))


@unittest.skipUnless(HAVE_DEPS, "pymupdf or yaml missing")
class TestRestBars(unittest.TestCase):
    """tests/support.py make_score_pdf rest_bars (0.58.1): a rest block and no notes in the bars
    named, notes in the other bars of the staff; without it the page draws as before."""

    @staticmethod
    def counts(**kw):
        import sys
        sys.path.insert(0, HERE)
        import support
        with tempfile.TemporaryDirectory() as td:
            p = os.path.join(td, "s.pdf")
            support.make_score_pdf(p, systems=1, staves=2, labels=("Alto", "Bass"), title="", **kw)
            pg = pymupdf.open(p)[0]
            dr = pg.get_drawings()
            blocks = sum(1 for d in dr if d.get("fill") and any(i[0] == "re" for i in d["items"])
                         and abs(d["rect"].width - 10) < 0.5)
            ovals = sum(1 for d in dr if d.get("fill") and any(i[0] == "c" for i in d["items"]))
            return blocks, ovals, hashlib.sha256(pg.read_contents()).hexdigest()

    def test_the_bars_named_get_a_block_and_lose_their_notes(self):
        b0, o0, _ = self.counts()
        b1, o1, _ = self.counts(rest_bars={(0, 1): {1, 2}})
        self.assertEqual(b1 - b0, 2)
        self.assertLess(o1, o0)
        self.assertGreater(o1, 0)

    def test_without_rest_bars_the_page_is_the_same(self):
        self.assertEqual(self.counts()[2], self.counts(rest_bars=None)[2])
        self.assertEqual(self.counts(quiet={(0, 1)})[2], self.counts(quiet={(0, 1)}, rest_bars={})[2])


if __name__ == "__main__":
    unittest.main()
