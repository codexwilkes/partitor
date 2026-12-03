# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Nathan Wilkes and partitor contributors
"""Integration test of the browser pack: `detect` on a small synthetic score, run with Pyodide in
Node (node-run.mjs), gives the same layout.yaml as the native engine: once on the vector score
(text layer), once on a raster copy (OCR through web/ocr-bridge.js). tests/test_packs.py loads it.

It needs a built platforms/browser/dist/ (build-browser.py) and `node` on PATH; without them it
skips. CI does not download the browser files, so it skips there. The engine comes from the
working tree (a fresh engine.zip), the runtime from dist/. No PDF is in the repo: the score is
drawn by tests/support.make_score_pdf.

    venv/bin/python3 -m unittest -v tests/test_packs.py
"""
import importlib.util
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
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

if __name__ == "__main__":
    unittest.main()
