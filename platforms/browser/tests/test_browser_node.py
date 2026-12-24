# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Nathan Wilkes
"""Integration test of the browser pack: `detect` on a small synthetic score, run with Pyodide in
Node (node-run.mjs), gives the same layout.yaml as the native engine: once on the vector score
(text layer), once on a raster copy (OCR through web/ocr-bridge.js). A second test makes the calls
of the test page (node-page.mjs): import (with the warning for an item of a later partitor),
proof, export. A third runs some engine unit tests in Pyodide (node-unittest.mjs). A fourth runs
the hybrid cycle: analyse on Linux, edit in the browser, build on Linux (0.38.0). tests/test_packs.py loads it.

It needs a built platforms/browser/dist/ (build-browser.py) and `node` on PATH; without them it
skips. CI does not download the browser files, so it skips there. The engine comes from the
working tree (a fresh engine.zip), the runtime from dist/. No PDF is in the repo: the score is
drawn by tests/support.make_score_pdf.

    venv/bin/python3 -m unittest -v tests/test_packs.py
"""
import importlib.util
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
PACK = ROOT / "platforms" / "browser"
DIST = PACK / "dist"
NODE = shutil.which("node")


def _skip_reason() -> str | None:
    if not (DIST / "build.json").is_file():
        return "platforms/browser/dist/ is not built (run platforms/browser/build-browser.py)"
    if NODE is None:
        return "node is not on PATH"
    for mod in ("numpy", "pymupdf", "cv2", "yaml"):
        if importlib.util.find_spec(mod) is None:
            return f"{mod} is missing"
    return None


@unittest.skipIf(_skip_reason(), _skip_reason())
class NodeDetectTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        sys.path.insert(0, str(ROOT / "tests"))
        try:
            import support
        finally:
            sys.path.remove(str(ROOT / "tests"))
        cls.support = support
        bb = sys.modules.get("partitor_build_browser")
        if bb is None:
            spec = importlib.util.spec_from_file_location("partitor_build_browser", PACK / "build-browser.py")
            bb = importlib.util.module_from_spec(spec)
            sys.modules["partitor_build_browser"] = bb
            spec.loader.exec_module(bb)
        cls.work = Path(tempfile.mkdtemp(prefix="browser-node-"))
        support.make_score_pdf(str(cls.work / "score.pdf"), systems=2, staves=3)
        support.rasterize(str(cls.work / "score.pdf"), str(cls.work / "scan.pdf"))
        bb.write_engine_zip(ROOT, cls.work / "engine.zip")

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.work, ignore_errors=True)

    def detect_both(self, name: str) -> tuple[str, str, str]:
        """detect_both -> (native layout.yaml, browser layout.yaml, Node output) of work/<name>.pdf."""
        work = self.work
        env = dict(os.environ, PARTITOR_CACHE="0", PARTITOR_JOBS="1")
        native = subprocess.run([sys.executable, self.support.SRC, "detect", str(work / f"{name}.pdf"),
                                 "--out", str(work / f"{name}-native"), "--force", "--jobs", "1"],
                                capture_output=True, text=True, env=env, timeout=600)
        self.assertEqual(native.returncode, 0, native.stdout[-2000:] + native.stderr[-2000:])
        web = subprocess.run([NODE, str(PACK / "tests" / "node-run.mjs"), str(DIST), str(work / "engine.zip"),
                              str(work), "detect", f"/work/{name}.pdf", "--out", f"/work/{name}-browser",
                              "--force"], capture_output=True, text=True, timeout=900)
        self.assertEqual(web.returncode, 0, web.stdout[-2000:] + web.stderr[-2000:])
        self.assertIn("RC 0", web.stdout.splitlines()[-1], web.stdout[-2000:])
        a = (work / f"{name}-native" / "layout.yaml").read_text(encoding="utf-8")
        b = (work / f"{name}-browser" / "layout.yaml").read_text(encoding="utf-8")
        return a, b, web.stdout

    def test_detect_of_a_vector_score_equals_native(self):
        a, b, _ = self.detect_both("score")
        self.assertIn("systems", a)
        self.assertEqual(a, b)

    def test_detect_of_a_scan_with_ocr_equals_native(self):
        a, b, out = self.detect_both("scan")              # no text layer: the labels need OCR
        self.assertRegex(out, r'OCR \{"calls":[1-9]')     # the WebAssembly Tesseract was used
        self.assertIn("systems", a)
        self.assertEqual(a, b)

    def test_a_stop_after_the_first_page_ends_detect_with_130(self):
        """G2: the Stop button of the page writes 2 into the interrupt buffer of Pyodide; Python
        raises KeyboardInterrupt, and cli_main stops as at Ctrl-C (STOPPED_EXIT, 130)."""
        sys.path.insert(0, str(ROOT / "lib"))
        from partitor import cli_main
        work = self.work
        env = dict(os.environ, PARTITOR_STOP_AT="analysis:1")
        web = subprocess.run([NODE, str(PACK / "tests" / "node-run.mjs"), str(DIST), str(work / "engine.zip"),
                              str(work), "detect", "/work/score.pdf", "--out", "/work/stopped", "--force"],
                             capture_output=True, text=True, timeout=900, env=env)
        self.assertEqual(web.returncode, 0, web.stdout[-2000:] + web.stderr[-2000:])
        self.assertIn("STOP", web.stdout.splitlines())
        self.assertEqual(web.stdout.splitlines()[-1], f"RC {cli_main.STOPPED_EXIT}", web.stdout[-2000:])
        self.assertIn("stopped (Ctrl-C).", web.stdout + web.stderr)
        self.assertFalse((work / "stopped" / "layout.yaml").exists())


@unittest.skipIf(_skip_reason(), _skip_reason())
class NodeQuestionTests(unittest.TestCase):
    """The question protocol in Pyodide: `new` asks through partitorAsk (as in web/worker.js), not
    input(), and sends the analysis and proof events."""

    def test_new_runs_on_questions_as_data(self):
        sys.path.insert(0, str(ROOT / "tests"))
        try:
            import support
        finally:
            sys.path.remove(str(ROOT / "tests"))
        bb = sys.modules.get("partitor_build_browser")
        if bb is None:
            spec = importlib.util.spec_from_file_location("partitor_build_browser", PACK / "build-browser.py")
            bb = importlib.util.module_from_spec(spec)
            sys.modules["partitor_build_browser"] = bb
            spec.loader.exec_module(bb)
        work = Path(tempfile.mkdtemp(prefix="browser-ask-"))
        self.addCleanup(shutil.rmtree, work, True)
        (work / "lib" / "inbox").mkdir(parents=True)
        (work / "lib" / "library").mkdir()
        support.make_score_pdf(str(work / "lib" / "inbox" / "chorale.pdf"))
        bb.write_engine_zip(ROOT, work / "engine.zip")
        answers = {"new.title": "Test Chorale", "new.composer": "J. H. Schein", "parts.names": "A,T,B",
                   "new.build": "n"}
        env = dict(os.environ, PARTITOR_ANSWERS=json.dumps(answers), PARTITOR_LIBRARY="/work/lib")
        r = subprocess.run([NODE, str(PACK / "tests" / "node-run.mjs"), str(DIST), str(work / "engine.zip"),
                            str(work), "new", "1"], capture_output=True, text=True, timeout=900, env=env)
        self.assertEqual(r.returncode, 0, r.stdout[-3000:] + r.stderr[-3000:])
        self.assertEqual(r.stdout.splitlines()[-1], "RC 0", r.stdout[-3000:])
        asks = [ln.split() for ln in r.stdout.splitlines() if ln.startswith("ASK ")]
        keys = [a[1] for a in asks]
        self.assertEqual(keys[:5], ["new.pages", "new.title", "new.composer", "new.composer_short", "parts.names"])
        self.assertEqual(asks[0][2:], ["range", "null"])                 # before the item exists
        self.assertEqual(keys[-1], "new.build")
        self.assertRegex(asks[-1][3], r"^\d{4}-\d{2}-0001$")                      # the new item's id
        self.assertRegex(r.stdout, r'EVENT analysis \{"page": 1, "step": 1, "steps": 1, "saved": false\}')
        self.assertRegex(r.stdout, r'EVENT proof \{"folder": "\d{4}-\d{2}-0001-')
        item = next((work / "lib" / "library").iterdir())
        self.assertIn("title: Test Chorale", (item / f"{item.name[:12]}-score.yaml").read_text(encoding="utf-8"))


    def test_work_ahead_of_the_page_question_gives_the_same_item(self):
        # the page question answered at once (nothing ahead) and after 8 s: the same record
        sys.path.insert(0, str(ROOT / "tests"))
        try:
            import support
        finally:
            sys.path.remove(str(ROOT / "tests"))
        import pymupdf
        bb = sys.modules.get("partitor_build_browser")
        if bb is None:
            spec = importlib.util.spec_from_file_location("partitor_build_browser", PACK / "build-browser.py")
            bb = importlib.util.module_from_spec(spec)
            sys.modules["partitor_build_browser"] = bb
            spec.loader.exec_module(bb)
        work = Path(tempfile.mkdtemp(prefix="browser-ahead-"))
        self.addCleanup(shutil.rmtree, work, True)
        bb.write_engine_zip(ROOT, work / "engine.zip")
        support.make_score_pdf(str(work / "one.pdf"), systems=1)
        with pymupdf.open() as d, pymupdf.open(work / "one.pdf") as one:
            for _ in range(3):
                d.insert_pdf(one)
            d.save(work / "s.pdf")
        env = {k: v for k, v in os.environ.items() if k != "PARTITOR_LIBRARY"}        # the library of the page: /partitor
        got = {}
        for name, ms in (("plain", "0"), ("ahead", "8000")):
            lib = work / name / "lib"
            (lib / "inbox").mkdir(parents=True)
            (lib / "library").mkdir()
            shutil.copy(work / "s.pdf", lib / "inbox")
            answers = {"new.title": "T", "new.composer": "C", "parts.names": "A,T,B", "new.build": "n"}
            r = subprocess.run([NODE, str(PACK / "tests" / "node-run.mjs"), str(DIST), str(work / "engine.zip"),
                                str(work / name), "new", "s.pdf"], capture_output=True, text=True, timeout=600,
                               env=dict(env, PARTITOR_ANSWERS=json.dumps(answers), PARTITOR_AHEAD=ms))
            self.assertEqual(r.stdout.splitlines()[-1], "RC 0", r.stdout[-3000:] + r.stderr[-2000:])
            got[name] = r.stdout
            item = next((lib / "library").iterdir())
            got[name + " item"] = {f.name: f.read_bytes() for f in item.glob("*-score.yaml")}, sorted(
                f.name for f in (item / "cache").glob("*.pcache"))
        self.assertIn("PROOF Score: s.pdf [true,true,false]", got["ahead"])     # the third picture comes later
        self.assertIn("PAGE Score: s.pdf 2 137", got["ahead"])                  # 137: a PNG
        self.assertIn("PAGE Score: s.pdf 2 137", got["plain"])                  # with the analysis, when the answer came first
        self.assertNotIn("analysis cache:", got["plain"])
        if "kernels" in json.loads((DIST / "build.json").read_text(encoding="utf-8")) and "KERNELS ok" in got["ahead"]:
            self.assertRegex(got["ahead"], r"analysis cache: [123] of 3 page\(s\) found")
        self.assertEqual(got["plain item"], got["ahead item"])

    def test_two_workers_give_the_same_item_also_when_the_helper_dies(self):
        """web/pool.js with a real second Pyodide (a thread, node-helper.mjs): the same record and the same names in the
        stage cache as one worker; the helper did at least one page. A helper that ends in the middle of a page costs time only."""
        if "kernels" not in json.loads((DIST / "build.json").read_text(encoding="utf-8")):
            self.skipTest("the build has no kernels: one worker only")
        sys.path.insert(0, str(ROOT / "tests"))
        try:
            import support
        finally:
            sys.path.remove(str(ROOT / "tests"))
        import pymupdf
        bb = sys.modules.get("partitor_build_browser")
        if bb is None:
            spec = importlib.util.spec_from_file_location("partitor_build_browser", PACK / "build-browser.py")
            bb = importlib.util.module_from_spec(spec)
            sys.modules["partitor_build_browser"] = bb
            spec.loader.exec_module(bb)
        work = Path(tempfile.mkdtemp(prefix="browser-two-"))
        self.addCleanup(shutil.rmtree, work, True)
        bb.write_engine_zip(ROOT, work / "engine.zip")
        support.make_score_pdf(str(work / "one.pdf"), systems=2)
        support.rasterize(str(work / "one.pdf"), str(work / "scan.pdf"))
        with pymupdf.open() as d, pymupdf.open(work / "scan.pdf") as one:
            for _ in range(4):
                d.insert_pdf(one)
            for i, page in enumerate(d):                                 # pages that differ: no page is done by another's entry
                page.draw_line((20, 20 + 3 * i), (40, 20 + 3 * i))
            d.save(work / "s.pdf")
        env = {k: v for k, v in os.environ.items() if k not in ("PARTITOR_LIBRARY", "PARTITOR_TWO")}
        got = {}
        for name, two in (("one", {}), ("ready", {"PARTITOR_TWO": "ready"}), ("dies", {"PARTITOR_TWO": "dies"})):
            lib = work / name / "lib"
            (lib / "inbox").mkdir(parents=True)
            (lib / "library").mkdir()
            shutil.copy(work / "s.pdf", lib / "inbox")
            answers = {"new.title": "T", "new.composer": "C", "parts.names": "A,T,B", "new.build": "n"}
            r = subprocess.run([NODE, str(PACK / "tests" / "node-run.mjs"), str(DIST), str(work / "engine.zip"),
                                str(work / name), "new", "s.pdf"], capture_output=True, text=True, timeout=600,
                               env=dict(env, PARTITOR_ANSWERS=json.dumps(answers), PARTITOR_AHEAD="0", **two))
            self.assertEqual(r.stdout.splitlines()[-1], "RC 0", r.stdout[-3000:] + r.stderr[-2000:])
            item = next((lib / "library").iterdir())
            got[name] = {f.name: f.read_bytes() for f in item.glob("*-score.yaml")}, sorted(
                f.name for f in (item / "cache").glob("*.pcache"))
            helped = [json.loads(ln[7:]) for ln in r.stdout.splitlines() if ln.startswith("HELPER ")]
            self.assertEqual(len(helped), 1 if two else 0)
            if name == "ready":
                self.assertGreaterEqual(len(helped[0]), 1, r.stdout[-3000:] + r.stderr[-2000:])
            if name == "dies":
                self.assertEqual(helped, [[]])
        self.assertEqual(len(got["one"][1]), 4)
        self.assertEqual(got["one"], got["ready"])
        self.assertEqual(got["one"], got["dies"])


@unittest.skipIf(_skip_reason(), _skip_reason())
class NodePageTests(unittest.TestCase):
    """The calls of web/worker.js for the test page cross from JavaScript to Python and back:
    import of an item zip, the proof as PNG pages and PDF (toJs gives Uint8Array), export."""

    def test_import_proof_and_export_in_pyodide(self):
        import json
        import zipfile
        import pymupdf
        sys.path.insert(0, str(PACK))
        try:
            from partitor_browser import page
        finally:
            sys.path.remove(str(PACK))
        bb = sys.modules.get("partitor_build_browser")
        if bb is None:
            spec = importlib.util.spec_from_file_location("partitor_build_browser", PACK / "build-browser.py")
            bb = importlib.util.module_from_spec(spec)
            sys.modules["partitor_build_browser"] = bb
            spec.loader.exec_module(bb)
        work = Path(tempfile.mkdtemp(prefix="browser-page-"))
        self.addCleanup(shutil.rmtree, work, True)
        src = work / "src"
        item = src / "2026-12-0001-test"
        (item / "parts").mkdir(parents=True)
        # saved by a later partitor (0.38.0): the import gives the engine's warning
        (item / "2026-12-0001-score.yaml").write_text("written_by: 99.0.0\ntitle: T\n",
                                                      encoding="utf-8")
        (item / "parts" / "Alto.pdf").write_bytes(b"%PDF-alto")
        doc = pymupdf.open()
        for _ in range(2):
            doc.new_page(width=200, height=280)
        doc.save(item / "2026-12-0001-proof.pdf")
        doc.close()
        (work / "item.zip").write_bytes(page.export_item(src, item.name))
        libdir = work / "lib"
        (libdir / "library").mkdir(parents=True)
        bb.write_engine_zip(ROOT, work / "engine.zip")
        r = subprocess.run([NODE, str(PACK / "tests" / "node-page.mjs"), str(DIST), str(work / "engine.zip"),
                            str(libdir), str(work / "item.zip")], capture_output=True, text=True, timeout=600)
        self.assertEqual(r.returncode, 0, r.stdout[-2000:] + r.stderr[-2000:])
        got = json.loads(r.stdout.strip().splitlines()[-1])
        self.assertEqual(got["imported"]["folder"], "2026-12-0001-test")
        self.assertIn("2026-12-0001 was saved by partitor 99.0.0; this is",
                      got["imported"]["notice"])
        self.assertEqual(got["items"], ["2026-12-0001-test"])
        self.assertTrue(got["again"]["exists"])
        self.assertEqual(got["proofs"], [{"title": "Proof: 2026-12-0001-test", "pages": 2, "typed": True,
                                          "png": True, "pdf": "%PDF"}])
        self.assertTrue(got["zipTyped"])
        with zipfile.ZipFile(libdir / "export.zip") as z, zipfile.ZipFile(work / "item.zip") as y:
            self.assertEqual(sorted(z.namelist()), sorted(y.namelist()))
            for n in y.namelist():
                self.assertEqual(z.read(n), y.read(n), n)


@unittest.skipIf(_skip_reason(), _skip_reason())
class NodeHybridTests(unittest.TestCase):
    """The hybrid cycle (0.38.0, docs/SCORE-YAML.md): analyse on Linux, edit in the browser,
    build on Linux gives the same parts and the same item record as all on Linux. The browser
    copy has no page cache (an export leaves it out), so its Linux build analyses again."""

    def test_linux_analyse_browser_edit_linux_build_equals_all_linux(self):
        import pymupdf
        import yaml
        sys.path.insert(0, str(ROOT / "tests"))
        try:
            import support
        finally:
            sys.path.remove(str(ROOT / "tests"))
        bb = sys.modules.get("partitor_build_browser")
        if bb is None:
            spec = importlib.util.spec_from_file_location("partitor_build_browser", PACK / "build-browser.py")
            bb = importlib.util.module_from_spec(spec)
            sys.modules["partitor_build_browser"] = bb
            spec.loader.exec_module(bb)
        work = Path(tempfile.mkdtemp(prefix="browser-hybrid-"))
        self.addCleanup(shutil.rmtree, work, True)
        bb.write_engine_zip(ROOT, work / "engine.zip")

        def linux(lib, *args, stdin=""):
            env = dict(os.environ, PARTITOR_ALLOW_ROOT="1", PARTITOR_LIBRARY=str(lib), PARTITOR_JOBS="1")
            r = subprocess.run([sys.executable, support.SRC, *args], input=stdin, capture_output=True,
                               text=True, env=env, cwd=work, timeout=600)
            self.assertEqual(r.returncode, 0, r.stdout[-3000:] + r.stderr[-3000:])
        a = work / "linux"
        (a / "inbox").mkdir(parents=True)
        (a / "library").mkdir()
        support.make_score_pdf(str(a / "inbox" / "piece.pdf"))
        linux(a, "new", stdin="1\n\nTest Piece\nA. Composer\n\nA,T,B\n\nn\n")
        item = next((a / "library").iterdir())
        for lib in ("hybrid", "all"):                    # the copy an export gives: no page cache
            shutil.copytree(item, work / lib / "library" / item.name, ignore=shutil.ignore_patterns("cache"))
            (work / lib / "inbox").mkdir()
        edit = ["set", "1", "title=Edited", "gap=12", "T:ambitus=C3-G4"]
        web = subprocess.run([NODE, str(PACK / "tests" / "node-run.mjs"), str(DIST), str(work / "engine.zip"),
                              str(work), *edit], capture_output=True, text=True, timeout=900,
                             env=dict(os.environ, PARTITOR_LIBRARY="/work/hybrid"))
        self.assertEqual(web.returncode, 0, web.stdout[-3000:] + web.stderr[-3000:])
        self.assertEqual(web.stdout.splitlines()[-1], "RC 0", web.stdout[-3000:])
        linux(work / "all", *edit)
        for lib in ("hybrid", "all"):
            linux(work / lib, "rebuild", "1", stdin="\n\n")

        def record(lib):
            d = yaml.safe_load(next((work / lib / "library").glob("*/*-score.yaml")).read_text(encoding="utf-8"))
            (d.get("built") or {}).pop("date", None)
            return d

        def pages(lib):
            out = {}
            for f in sorted((work / lib / "library").glob("*/parts/*.pdf")):
                with pymupdf.open(f) as doc:
                    out[f.name] = [p.get_pixmap(dpi=50).samples for p in doc]
            return out
        h, n = record("hybrid"), record("all")
        self.assertEqual(h["title"], "Edited")
        self.assertEqual(h, n)                       # the same record, the stamp included
        ph, pn = pages("hybrid"), pages("all")
        self.assertTrue(ph)
        self.assertEqual(sorted(ph), sorted(pn))
        for name in ph:
            self.assertEqual(ph[name], pn[name], name)


    def test_a_linux_scan_item_built_first_in_the_browser(self):
        # P-605 (DESIGN-faq-search 2a): a scan analysed on Linux, its folder without cache/ (as Save zip
        # and the zip of the help give it), built first in the browser. Measured 2026-12-10 (0.57.0):
        # the build analyses the page again and reads its text again (OCR); the title, the composer and
        # the part names stay as score.yaml has them; "systems differ from layout" does not come; the
        # parts and the record equal a Linux build of the same folder.
        import pymupdf
        import yaml
        sys.path.insert(0, str(ROOT / "tests"))
        try:
            import support
        finally:
            sys.path.remove(str(ROOT / "tests"))
        bb = sys.modules.get("partitor_build_browser")
        if bb is None:
            spec = importlib.util.spec_from_file_location("partitor_build_browser", PACK / "build-browser.py")
            bb = importlib.util.module_from_spec(spec)
            sys.modules["partitor_build_browser"] = bb
            spec.loader.exec_module(bb)
        work = Path(tempfile.mkdtemp(prefix="browser-p605-"))
        self.addCleanup(shutil.rmtree, work, True)
        bb.write_engine_zip(ROOT, work / "engine.zip")

        def linux(lib, *args, stdin=""):
            env = dict(os.environ, PARTITOR_ALLOW_ROOT="1", PARTITOR_LIBRARY=str(lib), PARTITOR_JOBS="1")
            r = subprocess.run([sys.executable, support.SRC, *args], input=stdin, capture_output=True,
                               text=True, env=env, cwd=work, timeout=600)
            self.assertEqual(r.returncode, 0, r.stdout[-3000:] + r.stderr[-3000:])
            return r.stdout
        a = work / "linux"
        (a / "inbox").mkdir(parents=True)
        (a / "library").mkdir()
        support.make_score_pdf(str(work / "score.pdf"))
        support.rasterize(str(work / "score.pdf"), str(a / "inbox" / "piece.pdf"))
        linux(a, "new", stdin="1\n\nTest Piece\nA. Composer\n\nA,T,B\n\nn\n")
        item = next((a / "library").iterdir())
        for lib in ("web", "lin"):
            shutil.copytree(item, work / lib / "library" / item.name, ignore=shutil.ignore_patterns("cache"))
            (work / lib / "inbox").mkdir()
        web = subprocess.run([NODE, str(PACK / "tests" / "node-run.mjs"), str(DIST), str(work / "engine.zip"),
                              str(work), "rebuild", "1"], capture_output=True, text=True, timeout=900,
                             env=dict(os.environ, PARTITOR_LIBRARY="/work/web", PARTITOR_ANSWERS="{}"))
        out = web.stdout
        self.assertEqual(out.splitlines()[-1], "RC 0", out[-3000:] + web.stderr[-2000:])
        self.assertIn("1 of 1 page(s) to analyse", out)                   # no cache/: analysed again
        self.assertIn('EVENT analysis {"page": 1', out)
        ocr = json.loads(next(ln for ln in out.splitlines() if ln.startswith("OCR "))[4:])
        self.assertGreater(ocr["calls"], 0)                               # a scan: its text is read again
        self.assertNotIn("differ from layout", out)
        self.assertIn("Composer · Test Piece · 3 parts", out)
        linux(work / "lin", "rebuild", "1", stdin="\n\n")

        def record(lib):
            d = yaml.safe_load(next((work / lib / "library").glob("*/*-score.yaml")).read_text(encoding="utf-8"))
            (d.get("built") or {}).pop("date", None)
            return d

        def pages(lib):
            got = {}
            for f in sorted((work / lib / "library").glob("*/parts/*.pdf")):
                with pymupdf.open(f) as doc:
                    got[f.name] = [p_.get_pixmap(dpi=50).samples for p_ in doc]
            return got
        w, n = record("web"), record("lin")
        self.assertEqual((w["title"], w["composer"], w["parts"]), ("Test Piece", "A. Composer", ["A", "T", "B"]))
        self.assertEqual(w, n)
        pw, pn = pages("web"), pages("lin")
        self.assertEqual(sorted(pw), sorted(pn))
        self.assertTrue(pw)
        for name in pw:
            self.assertEqual(pw[name], pn[name], name)


@unittest.skipIf(_skip_reason(), _skip_reason())
class NodeEngineTests(unittest.TestCase):
    """Engine unit tests run inside Pyodide (node-unittest.mjs). In WebAssembly the native integer
    (numpy intp) is int32, on 64-bit Linux int64: a fault of that kind shows only here. For
    example np.repeat refused int64 counts, and `build` failed in the browser (lines.justify)."""

    TESTS = (
        "test_layout.TestEngravedLook.test_justify_adds_space_in_gaps_only",
        "test_layout.TestEngravedLook.test_justify_keeps_a_final_barline_together",
        "test_layout.TestMergeRestBars.test_justify_stretches_the_h_bar_and_keeps_the_count_in_its_middle",
        "test_cues.TestJustifyKeepsTheCueBars.test_the_bars_under_a_cue_get_no_extra_space_from_justify",
        # the same pixels as on Linux: deskew and dewarp do not use OpenCV's resampling
        "test_analysis.TestExactResampling.test_rotate_gives_the_pinned_pixels",
        "test_analysis.TestExactResampling.test_sample_is_bilinear_rounded_half_up_and_white_outside",
        "test_analysis.TestExactResampling.test_dewarp_gives_the_pinned_pixels",
        # the openings in numpy (0.45.5) equal Pyodide's OpenCV too
        "test_analysis.TestRowsWithRun.test_equals_the_opencv_opening",
        "test_analysis.TestRowsWithRun.test_edge_runs_follow_the_opencv_border",
        "test_analysis.TestRowsWithRun.test_a_page_wide_run_as_the_gate_uses_it",
        "test_analysis.TestHorizontalMorphology.test_open_and_close_equal_opencv",
        "test_analysis.TestHorizontalMorphology.test_line_mask_on_a_scan_like_page",
        # the np.int64 arrays of vision and ownership (0.56.0, P-315): values and lookups only, no
        # np.repeat count or np.bincount input; these run them in WebAssembly
        "test_analysis.TestRunLengths.test_line_thickness_and_gap_of_a_staff",
        "test_analysis.TestChainOwners.test_same_owners_and_rest_as_the_plain_loop",
        "test_analysis.TestChainOwners.test_chain_runs_through_a_row_in_later_passes",
        "test_layout.TestHeaderTitles.test_a_centred_title_over_the_second_system_is_found",
        "test_layout.TestMixedStaffSizes.test_both_sizes_found_in_one_system",
        # the clef template drawn with a TextWriter and one Font (1.1.3, B5): the pixels of insert_text(fontfile=)
        "test_clef.TestClefModuleState.test_template_pixels_equal_the_insert_text_render",
        # the exact numpy of 1.2.6 equals the code of 1.2.5 in 32-bit WebAssembly too
        "test_exact_speed.TestHwindowViews.test_views_and_pixels",
        "test_exact_speed.TestLabelMask.test_empty_image_and_negative_ids",
        "test_exact_speed.TestLabelMask.test_random_label_images",
        "test_exact_speed.TestLabelMask.test_the_engine_has_no_isin_on_a_label_image",
        "test_exact_speed.TestOwnershipLoops.test_band_pass",
        "test_exact_speed.TestOwnershipLoops.test_band_pass_ties_take_the_first_staff",
        "test_exact_speed.TestOwnershipLoops.test_barnum_candidates",
        "test_exact_speed.TestOwnershipLoops.test_finish_discard",
        "test_exact_speed.TestOwnershipLoops.test_in_word",
        "test_exact_speed.TestOwnershipLoops.test_labels_above",
        "test_exact_speed.TestOwnershipLoops.test_mark_bracket_tip",
        "test_exact_speed.TestOwnershipLoops.test_staff_dots",
        "test_exact_speed.TestOwnershipLoops.test_word_starts",
        "test_exact_speed.TestPreviewColours.test_owner_colours",
        "test_exact_speed.TestPreviewColours.test_preview_png_bytes",
        "test_exact_speed.TestSourceHash.test_same_imports_for_every_module",
        "test_exact_speed.TestSourceHash.test_same_module_list_and_hash",
        "test_exact_speed.TestSourceHash.test_tricky_syntax",
        # the numpy form of the kernels (1.7.4): a browser without SIMD runs it, with the numpy and the cv2 of Pyodide
        "test_exact_speed.TestNumpyKernels.test_binarize",
        "test_exact_speed.TestNumpyKernels.test_binarize_leaves_a_page_smaller_than_the_window",
        "test_exact_speed.TestNumpyKernels.test_dewarp",
        "test_exact_speed.TestNumpyKernels.test_dewarp_takes_only_finite_rows_that_increase",
        "test_exact_speed.TestNumpyKernels.test_rotate",
        "test_exact_speed.TestNumpyKernels.test_rotate_of_a_white_and_of_a_black_page",
        "test_exact_speed.TestNumpyKernels.test_vision_dewarp_of_two_tracks_at_one_row_is_the_loop",
    )

    def test_justify_tests_pass_in_32_bit_webassembly(self):
        bb = sys.modules.get("partitor_build_browser")
        if bb is None:
            spec = importlib.util.spec_from_file_location("partitor_build_browser", PACK / "build-browser.py")
            bb = importlib.util.module_from_spec(spec)
            sys.modules["partitor_build_browser"] = bb
            spec.loader.exec_module(bb)
        work = Path(tempfile.mkdtemp(prefix="browser-unit-"))
        self.addCleanup(shutil.rmtree, work, True)
        bb.write_engine_zip(ROOT, work / "engine.zip")
        r = subprocess.run([NODE, str(PACK / "tests" / "node-unittest.mjs"), str(DIST), str(work / "engine.zip"),
                            str(ROOT / "tests"), *self.TESTS], capture_output=True, text=True, timeout=900)
        self.assertEqual(r.returncode, 0, r.stdout[-3000:] + r.stderr[-3000:])
        self.assertEqual(r.stdout.strip().splitlines()[-1], f"RESULT {len(self.TESTS)} 0 0", r.stdout[-3000:])


@unittest.skipIf(_skip_reason() or not (DIST / "deu.traineddata").is_file(), _skip_reason() or "dist/ has no deu.traineddata")
class NodeOcrLanguagesTests(unittest.TestCase):
    """P-029: the WebAssembly Tesseract reads German with deu.traineddata, as the tesseract program does."""

    def test_eng_plus_deu_reads_the_umlaut_that_english_does_not(self):
        import pymupdf
        with tempfile.TemporaryDirectory(prefix="browser-ocr-") as tmp:
            doc = pymupdf.open()
            page = doc.new_page(width=310, height=40)
            page.insert_text((5, 28), "Flöte Über Mädchen", fontsize=22, fontname="tiro")
            pm = page.get_pixmap(dpi=144, colorspace=pymupdf.csGRAY)
            raw = Path(tmp, "line.raw")
            raw.write_bytes(pm.samples)
            r = subprocess.run([NODE, str(PACK / "tests" / "node-ocr-langs.mjs"), str(DIST), str(raw),
                                str(pm.width), str(pm.height), "eng", "eng+deu"],
                               capture_output=True, text=True, timeout=300)
            self.assertEqual(r.returncode, 0, r.stdout[-1500:] + r.stderr[-1500:])
            got = json.loads(r.stdout.strip().splitlines()[-1])
        self.assertEqual(got["_langs"][0], "eng")
        self.assertIn("deu", got["_langs"])
        self.assertNotIn("ä", got["eng"])
        self.assertIn("ä", got["eng+deu"])
        self.assertEqual(got["_loads_start"], [])                                  # only eng is read at start-up
        self.assertEqual(got["_loads_after"]["eng"], [])                          # English needs no other language
        self.assertEqual(got["_loads_after"]["eng+deu"], ["deu"])                 # German loads on first use

    def test_a_language_loads_once_and_a_failed_load_gives_the_old_error(self):
        import pymupdf
        with tempfile.TemporaryDirectory(prefix="browser-ocr-") as tmp:
            doc = pymupdf.open()
            page = doc.new_page(width=200, height=40)
            page.insert_text((5, 28), "Flute", fontsize=22, fontname="tiro")
            pm = page.get_pixmap(dpi=144, colorspace=pymupdf.csGRAY)
            raw = Path(tmp, "line.raw")
            raw.write_bytes(pm.samples)
            r = subprocess.run([NODE, str(PACK / "tests" / "node-ocr-langs.mjs"), str(DIST), str(raw),
                                str(pm.width), str(pm.height), "eng+deu", "eng+deu", "eng+lat", "eng+xxx"],
                               capture_output=True, text=True, timeout=300, env={**os.environ, "LOAD_FAIL": "lat"})
            self.assertEqual(r.returncode, 0, r.stdout[-1500:] + r.stderr[-1500:])
            got = json.loads(r.stdout.strip().splitlines()[-1])
        self.assertEqual(got["_loads_after"]["eng+deu"], ["deu"])                 # the second read of deu loads nothing
        self.assertEqual(got["eng+lat"], "ERROR tesseract: no data for eng+lat")  # the text of today
        self.assertEqual(got["_loads_after"]["eng+lat"], ["deu", "lat"])
        self.assertEqual(got["eng+xxx"], "ERROR tesseract: no data for eng+xxx")  # a language nobody lists: no load call
        self.assertEqual(got["_loads_after"]["eng+xxx"], ["deu", "lat"])

    def test_eng_plus_deu_matches_the_tesseract_program(self):
        import pymupdf
        with tempfile.TemporaryDirectory(prefix="browser-ocr-") as tmp:
            doc = pymupdf.open()
            page = doc.new_page(width=310, height=40)
            page.insert_text((5, 28), "Flöte Über Mädchen", fontsize=22, fontname="tiro")
            pm = page.get_pixmap(dpi=144, colorspace=pymupdf.csGRAY)
            raw = Path(tmp, "line.raw")
            raw.write_bytes(pm.samples)
            r = subprocess.run([NODE, str(PACK / "tests" / "node-ocr-langs.mjs"), str(DIST), str(raw),
                                str(pm.width), str(pm.height), "eng+deu"], capture_output=True, text=True, timeout=300)
            self.assertEqual(r.returncode, 0, r.stdout[-1500:] + r.stderr[-1500:])
            got = json.loads(r.stdout.strip().splitlines()[-1])
        tess = shutil.which("tesseract")
        if tess and Path("/usr/share/tesseract-ocr/5/tessdata/deu.traineddata").is_file():
            nat = subprocess.run([tess, "stdin", "stdout", "--psm", "7", "-l", "eng+deu"],
                                 input=pm.tobytes("png"), capture_output=True, timeout=120)
            self.assertEqual(got["eng+deu"], " ".join(nat.stdout.decode("utf-8").split()))     # as on Linux


@unittest.skipIf(_skip_reason(), _skip_reason())
class NodePycTests(unittest.TestCase):
    """B1, B2 (1.1.3): the .pyc files are compiled by Pyodide, are the same bytes on a second build, give the same
    modules, and an archive of another Python is not unpacked."""

    @classmethod
    def setUpClass(cls):
        spec = importlib.util.spec_from_file_location("partitor_build_browser_pyc", PACK / "build-browser.py")
        cls.bb = bb = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(bb)
        cls.work = Path(tempfile.mkdtemp(prefix="browser-pyc-"))
        bb.write_engine_zip(ROOT, cls.work / "engine-src.zip")
        build = json.loads((DIST / "build.json").read_text(encoding="utf-8"))
        cls.info = bb.compile_pyc(DIST, cls.work / "engine-src.zip", build["pymupdf"], cls.work / "a")
        bb.compile_pyc(DIST, cls.work / "engine-src.zip", build["pymupdf"], cls.work / "b")
        bb.write_engine_zip(ROOT, cls.work / "engine.zip", cls.work / "a" / "engine-pyc.zip")

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.work, True)

    def test_the_build_gives_the_same_bytes_twice(self):
        for name in ("engine-pyc.zip", "site-pyc.zip", "pyc-info.json"):
            self.assertEqual((self.work / "a" / name).read_bytes(), (self.work / "b" / name).read_bytes(), name)

    def test_the_archives_hold_the_pyc_files_of_pyodide(self):
        self.assertRegex(self.info["python"], r"^3\.13\.\d+$")
        self.assertEqual(self.info["cache_tag"], "cpython-313")
        with zipfile.ZipFile(self.work / "a" / "engine-pyc.zip") as z:
            names = z.namelist()
        self.assertIn("lib/partitor/__pycache__/hooks.cpython-313.pyc", names)
        self.assertIn("platforms/browser/partitor_browser/__pycache__/pack.cpython-313.pyc", names)
        with zipfile.ZipFile(self.work / "a" / "site-pyc.zip") as z:
            names = z.namelist()
            self.assertEqual(names, sorted(names))
        for pkg in ("numpy", "cv2", "yaml", "pymupdf"):
            self.assertTrue([n for n in names if n.startswith(f"lib/python3.13/site-packages/{pkg}/") and n.endswith(".cpython-313.pyc")], pkg)
        self.assertFalse([n for n in names if not n.endswith(".pyc")])

    def cold(self, site: str, *extra: str) -> dict:
        r = subprocess.run([NODE, str(PACK / "tests" / "node-cold.mjs"), str(DIST), str(self.work / "engine.zip"), site, *extra],
                           capture_output=True, text=True, timeout=600)
        self.assertEqual(r.returncode, 0, r.stdout[-1500:] + r.stderr[-1500:])
        return json.loads(r.stdout.strip().splitlines()[-1])

    def test_a_cold_import_gives_the_same_modules_with_and_without_the_archives(self):
        site = str(self.work / "a" / "site-pyc.zip")
        build = json.loads((DIST / "build.json").read_text(encoding="utf-8"))
        bj = self.work / "build-ok.json"
        bj.write_text(json.dumps({**build, "python": self.info["python"], "pyc_tag": self.info["cache_tag"]}), encoding="utf-8")
        without = self.cold("-")
        with_ = self.cold(site, str(bj))
        self.assertEqual(with_["unpack"], "unpacked")
        self.assertEqual(with_["modules"], without["modules"])
        print(f"\ncold import (s) without {without['seconds']}\n                with    {with_['seconds']}", file=sys.stderr)

    def test_the_standard_library_is_compiled_and_the_warm_up_leaves_nothing_to_load(self):
        """The start compiles no module of the standard library: python_stdlib.zip holds no .py file, and each .pyc is of this Python.
        entry.warm does its steps in Pyodide with the real packages."""
        r = subprocess.run([NODE, str(PACK / "tests" / "node-start.mjs"), str(DIST), str(self.work / "engine.zip")],
                           capture_output=True, text=True, timeout=600)
        self.assertEqual(r.returncode, 0, r.stdout[-1500:] + r.stderr[-1500:])
        got = json.loads(r.stdout.strip().splitlines()[-1])
        self.assertGreater(got["members"], 400)
        self.assertEqual(got["bad"], [])
        self.assertGreater(got["loaded"], 100)
        self.assertEqual(got["compiled"], [])
        self.assertEqual(got["steps"], 4)
        self.assertEqual(got["state"], {"pack": "partitor_browser.pack", "build": True, "font": True, "hash": 1})

    def test_an_archive_of_another_python_is_not_unpacked(self):
        site = str(self.work / "a" / "site-pyc.zip")
        build = json.loads((DIST / "build.json").read_text(encoding="utf-8"))
        bad = self.work / "build-old.json"
        bad.write_text(json.dumps({**build, "python": "3.12.1", "pyc_tag": "cpython-312"}), encoding="utf-8")
        got = self.cold(site, str(bad))
        self.assertTrue(got["unpack"].startswith("skipped: compiled for 3.12.1 cpython-312, running 3.13"), got["unpack"])
        none = self.work / "build-none.json"
        none.write_text(json.dumps({k: v for k, v in build.items() if k not in ("python", "pyc_tag")}), encoding="utf-8")                      # a build without .pyc: no "python"
        self.assertEqual(self.cold(site, str(none))["unpack"], "skipped: build.json names no Python")
        self.assertEqual(self.cold(site, str(bad))["modules"], self.cold("-")["modules"])    # the packages still import


def _kernels_reason() -> str | None:
    if _skip_reason():
        return _skip_reason()
    if not (DIST / "kernels.wasm").is_file():
        return "dist/ has no kernels.wasm (built with --no-kernels)"
    return None


@unittest.skipIf(_kernels_reason(), _kernels_reason())
class NodeKernelTests(unittest.TestCase):
    """1.2.0: the real kernels.wasm behind the pack's hooks, in Pyodide, against cv2 4.11 and the numpy code; and a whole
    analysis with the kernels, without them and with a broken file gives the same output."""

    @classmethod
    def setUpClass(cls):
        sys.path.insert(0, str(ROOT / "tests"))
        try:
            import support
        finally:
            sys.path.remove(str(ROOT / "tests"))
        spec = importlib.util.spec_from_file_location("partitor_build_browser_k", PACK / "build-browser.py")
        bb = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(bb)
        cls.work = Path(tempfile.mkdtemp(prefix="browser-kern-"))
        support.make_score_pdf(str(cls.work / "score.pdf"), systems=2, staves=3)
        support.rasterize(str(cls.work / "score.pdf"), str(cls.work / "scan.pdf"))
        bb.write_engine_zip(ROOT, cls.work / "engine.zip")

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.work, ignore_errors=True)

    def test_the_hooks_equal_cv2_and_numpy_in_pyodide(self):
        r = subprocess.run([NODE, str(PACK / "tests" / "node-kernels.mjs"), str(DIST), str(self.work / "engine.zip"),
                            str(PACK / "tests" / "pyodide-kernel-checks.py")], capture_output=True, text=True, timeout=900)
        self.assertEqual(r.returncode, 0, r.stdout[-2000:] + r.stderr[-2000:])
        lines = r.stdout.strip().splitlines()
        self.assertEqual(lines[0], "KERNELS ok", r.stdout[-1500:])
        got = json.loads(lines[-1])
        self.assertTrue(all(n > 0 for n in got["checked"].values()), got)
        self.assertEqual(sum(got["bad"].values()), 0, got)
        self.assertEqual(got["clef_screen"]["fallbacks"], 0)

    def run_detect(self, mode: str, name: str) -> tuple[str, str]:
        out = f"{name}-{mode or 'on'}"
        env = dict(os.environ, PARTITOR_CACHE="0", PARTITOR_JOBS="1", PARTITOR_KERNELS=mode, PARTITOR_STATS="1")
        r = subprocess.run([NODE, str(PACK / "tests" / "node-run.mjs"), str(DIST), str(self.work / "engine.zip"),
                            str(self.work), "detect", f"/work/{name}.pdf", "--out", f"/work/{out}", "--force"],
                           capture_output=True, text=True, timeout=900, env=env)
        self.assertEqual(r.returncode, 0, r.stdout[-2000:] + r.stderr[-2000:])
        self.assertIn("RC 0", r.stdout.splitlines()[-1])
        return (self.work / out / "layout.yaml").read_text(encoding="utf-8"), r.stdout

    def test_a_whole_run_is_the_same_with_without_and_with_broken_kernels(self):
        for name in ("scan", "score"):
            on, out_on = self.run_detect("", name)
            off, out_off = self.run_detect("off", name)
            broken, out_broken = self.run_detect("broken", name)
            self.assertIn("KERNELS ok", out_on)
            self.assertNotIn("KERNELS", out_off)
            self.assertIn("kernels not loaded", out_broken)           # one line, and the analysis went on
            self.assertEqual(on, off, name)
            self.assertEqual(on, broken, name)
            for out in (out_on, out_off, out_broken):
                self.assertIn('"fallbacks": 0', out)


if __name__ == "__main__":
    unittest.main()
