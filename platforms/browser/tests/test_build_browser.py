# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Nathan Wilkes
"""Tests for platforms/browser/build-browser.py and serve.py: the manifest, the sha256 check,
_headers, engine.zip and the assembled folder. No download: fetch is replaced by a local copy.
tests/test_packs.py loads them.

    venv/bin/python3 -m unittest -v tests/test_packs.py
"""
import hashlib
import importlib.util
import io
import json
import shutil
import sys
import tarfile
import tempfile
import threading
import unittest
import urllib.request
import zipfile
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[3]
PACK = ROOT / "platforms" / "browser"


def load(name: str, file: str):
    mod = sys.modules.get(name)
    if mod is None:
        spec = importlib.util.spec_from_file_location(name, PACK / file)
        mod = importlib.util.module_from_spec(spec)
        sys.modules[name] = mod
        spec.loader.exec_module(mod)
    return mod


bb = load("partitor_build_browser", "build-browser.py")
serve = load("partitor_browser_serve", "serve.py")


def sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def entry(**kw):
    e = {"id": "x", "version": "1", "licence": "MIT", "project": "https://example.com",
         "url": "https://example.com/x.whl", "sha256": "0" * 64, "file": "x.whl"}
    e.update(kw)
    return e


class ManifestTests(unittest.TestCase):
    def write(self, data) -> Path:
        d = tempfile.mkdtemp(prefix="mf-")
        self.addCleanup(shutil.rmtree, d)
        p = Path(d, "manifest.json")
        p.write_text(data if isinstance(data, str) else json.dumps(data), encoding="utf-8")
        return p

    def bad(self, data, text):
        with self.assertRaises(bb.BuildError) as cm:
            bb.load_manifest(self.write(data))
        self.assertIn(text, str(cm.exception))

    def test_the_real_manifest_is_valid(self):
        items = bb.load_manifest(PACK / "manifest.json")
        ids = {it["id"]: it for it in items}
        self.assertEqual(ids["pyodide"]["version"], "0.29.5")
        self.assertEqual(ids["pymupdf"]["version"], "1.28.2")
        self.assertEqual(ids["tesseract.js-core"]["version"], "6.1.2")
        self.assertEqual(ids["numpy"]["version"], "2.2.5")
        self.assertEqual(ids["opencv-python"]["version"], "4.11.0.86")
        self.assertEqual(ids["pyyaml"]["version"], "6.0.2")
        # the OCR data equals Ubuntu's /usr/share/tesseract-ocr/5/tessdata/eng.traineddata
        self.assertEqual(ids["tessdata_fast eng"]["sha256"],
                         "7d4322bd2a7749724879683fc3912cb542f19906c83bcc1a52132556427170b2")

    def test_the_real_manifest_has_the_four_language_files_of_ubuntu(self):
        """P-029: deu, lat, ita and fra of tessdata_fast 4.1.0: Ubuntu's files, each far under 25 MiB (build-browser stops above)."""
        ids = {it["id"]: it for it in bb.load_manifest(PACK / "manifest.json")}
        want = {"deu": "19d219bbb6672c869d20a9636c6816a81eb9a71796cb93ebe0cb1530e2cdb22d",
                "lat": "3859d8ba60404f4b79830622625bbc76fb4ee2808eac1ad360ffa77f0a533328",
                "ita": "b8f89e1e785118dac4d51ae042c029a64edb5c3ee42ef73027a6d412748d8827",
                "fra": "ced037562e8c80c13122dece28dd477d399af80911a28791a66a63ac1e3445ca"}
        for lang, sha in want.items():
            it = ids[f"tessdata_fast {lang}"]
            self.assertEqual((it["sha256"], it["file"], it["version"]), (sha, f"{lang}.traineddata", "4.1.0"))
            self.assertIn(f"/{lang}.traineddata", it["url"])
            local = Path(f"/usr/share/tesseract-ocr/5/tessdata/{lang}.traineddata")
            if local.is_file():
                self.assertEqual(bb.sha256_of(local), sha)
                self.assertLess(local.stat().st_size, bb.MAX_FILE)

    def test_the_real_manifest_names_the_files_the_worker_loads(self):
        names = set()
        for it in bb.load_manifest(PACK / "manifest.json"):
            names |= {it["file"]} if "file" in it else set(it["extract"].values())
        lib = [it for it in bb.load_manifest(PACK / "manifest.json") if it.get("file") == "python_stdlib.zip"]
        self.assertEqual(len(lib), 1)
        self.assertIn("/pyc/", lib[0]["url"])                      # the compiled library, not the .py one of the npm file
        self.assertIs(lib[0]["deflate"], True)
        ids = {it["id"]: it["version"] for it in bb.load_manifest(PACK / "manifest.json")}
        self.assertEqual(ids["python_stdlib"], ids["pyodide"])     # one Pyodide release: one Python, one magic number
        for f in ("pyodide.js", "pyodide.asm.wasm", "pyodide-lock.json", "python_stdlib.zip",
                  "tesseract-core-simd.js", "tesseract-core-simd.wasm", "eng.traineddata", "deu.traineddata",
                  "lat.traineddata", "ita.traineddata", "fra.traineddata"):
            self.assertIn(f, names)

    def test_every_licence_is_in_the_readme_and_notice(self):
        readme = (PACK / "README.md").read_text(encoding="utf-8")
        notice = (ROOT / "NOTICE").read_text(encoding="utf-8")
        for it in bb.load_manifest(PACK / "manifest.json"):
            for text in (readme, notice):
                self.assertIn(it["id"], text)
                self.assertIn(it["version"], text)
                self.assertIn(it["licence"].split(" ")[0], text)

    def test_every_pack_file_has_the_spdx_line(self):
        """tools/check-repo.sh checks tracked files only; this checks new files before they are added."""
        skip = {"dist", "__pycache__"}
        vendor = {"web/vendor/minisearch.js", "web/vendor/LICENSE-minisearch.txt"}   # third-party, unchanged (NOTICE)
        vendor |= {f"web/vendor/{n}" for n in bb.FONT_FILES}                         # the fonts of the page (NOTICE)
        for f in sorted(PACK.rglob("*")):
            if f.is_file() and not skip & set(f.relative_to(PACK).parts) and f.relative_to(PACK).as_posix() not in vendor:
                head = f.read_text(encoding="utf-8").splitlines()[:6]
                self.assertTrue(any("SPDX-License-Identifier: AGPL-3.0-or-later" in x for x in head), f)

    def test_valid_entry(self):
        self.assertEqual(len(bb.load_manifest(self.write({"downloads": [entry()]}))), 1)

    def test_not_json(self):
        self.bad("{", "manifest")

    def test_no_downloads(self):
        self.bad({"downloads": []}, "no list 'downloads'")

    def test_missing_key(self):
        e = entry()
        del e["licence"]
        self.bad({"downloads": [e]}, "no 'licence'")

    def test_http_url_is_refused(self):
        self.bad({"downloads": [entry(url="http://example.com/x.whl")]}, "not https")

    def test_bad_sha256(self):
        self.bad({"downloads": [entry(sha256="ABC")]}, "64 lower-case hex")

    def test_file_and_extract_together(self):
        self.bad({"downloads": [entry(extract={"a": "b"})]}, "either 'file' or 'extract'")

    def test_path_in_a_name_is_refused(self):
        self.bad({"downloads": [entry(file="../x.whl")]}, "not a plain file name")
        self.bad({"downloads": [entry(file=".hidden")]}, "not a plain file name")

    def test_deflate_is_only_for_a_zip_file(self):
        self.assertEqual(len(bb.load_manifest(self.write({"downloads": [entry(file="x.zip", deflate=True)]}))), 1)
        self.bad({"downloads": [entry(deflate=True)]}, "'deflate' is only true")
        self.bad({"downloads": [entry(file="x.zip", deflate="yes")]}, "'deflate' is only true")
        e = entry(extract={"a": "b.zip"}, deflate=True)
        del e["file"]
        self.bad({"downloads": [e]}, "'deflate' is only true")

    def test_a_name_from_two_downloads(self):
        self.bad({"downloads": [entry(), entry(id="y")]}, "comes from two downloads")


class Sha256Tests(unittest.TestCase):
    def setUp(self):
        self.d = Path(tempfile.mkdtemp(prefix="sha-"))
        self.addCleanup(shutil.rmtree, self.d)
        self.data = b"partitor test file\n"
        self.src = self.d / "src.bin"
        self.src.write_bytes(self.data)
        out = mock.patch("sys.stdout", new_callable=io.StringIO)
        out.start()
        self.addCleanup(out.stop)

    def fake_fetch(self, url, dest):
        shutil.copyfile(self.src, dest)

    def test_check_passes_and_fails(self):
        bb.check_sha256(self.src, sha(self.data), "x")
        with self.assertRaises(bb.BuildError) as cm:
            bb.check_sha256(self.src, "0" * 64, "x")
        self.assertIn("sha256 mismatch", str(cm.exception))

    def test_download_is_kept_when_it_matches(self):
        cache = self.d / "cache"
        it = entry(sha256=sha(self.data))
        with mock.patch.object(bb, "fetch", side_effect=self.fake_fetch) as f:
            got = bb.obtain(it, cache)
            bb.obtain(it, cache)                          # second time: from the cache
        self.assertEqual(f.call_count, 1)
        self.assertEqual(got, cache / "x.whl")
        self.assertEqual(got.read_bytes(), self.data)
        self.assertFalse((cache / "x.whl.part").exists())

    def test_download_with_another_hash_stops_and_is_not_kept(self):
        cache = self.d / "cache"
        with mock.patch.object(bb, "fetch", side_effect=self.fake_fetch):
            with self.assertRaises(bb.BuildError) as cm:
                bb.obtain(entry(sha256="1" * 64), cache)
        self.assertIn("sha256 mismatch", str(cm.exception))
        self.assertEqual(list(cache.iterdir()), [])

    def test_changed_cache_file_stops_the_build(self):
        cache = self.d / "cache"
        cache.mkdir()
        (cache / "x.whl").write_bytes(b"changed")
        with mock.patch.object(bb, "fetch") as f, self.assertRaises(bb.BuildError):
            bb.obtain(entry(sha256=sha(self.data)), cache)
        f.assert_not_called()

    def test_failed_download_leaves_no_part_file(self):
        cache = self.d / "cache"
        with mock.patch.object(bb, "fetch", side_effect=OSError("no network")):
            with self.assertRaises(bb.BuildError) as cm:
                bb.obtain(entry(), cache)
        self.assertIn("download failed", str(cm.exception))
        self.assertEqual(list(cache.iterdir()), [])

    def test_deflate_keeps_the_members_and_gives_the_same_bytes_for_any_order_and_stamp(self):
        data = {"b/x.pyc": b"\0" * 5000, "a.pyc": b"abc" * 900}
        for n, (names, year) in enumerate(((["b/x.pyc", "a.pyc"], 2024), (["a.pyc", "b/x.pyc"], 2025))):
            with zipfile.ZipFile(self.d / f"s{n}.zip", "w", zipfile.ZIP_STORED) as z:
                for name in names:
                    z.writestr(zipfile.ZipInfo(name, (year, 1, 2, 3, 4, 6)), data[name])
            out = self.d / f"o{n}"
            out.mkdir()
            self.assertEqual(bb.place({"id": "p", "file": "lib.zip", "deflate": True}, self.d / f"s{n}.zip", out), ["lib.zip"])
        got = (self.d / "o0" / "lib.zip").read_bytes()
        self.assertEqual(got, (self.d / "o1" / "lib.zip").read_bytes())
        self.assertLess(len(got), (self.d / "s0.zip").stat().st_size // 4)
        with zipfile.ZipFile(self.d / "o0" / "lib.zip") as z:
            self.assertEqual(z.namelist(), ["a.pyc", "b/x.pyc"])
            self.assertEqual({n: z.read(n) for n in z.namelist()}, data)

    def test_deflate_of_a_file_that_is_no_zip_stops_the_build(self):
        with self.assertRaises(bb.BuildError) as cm:
            bb.deflate_zip(self.src, self.d / "out.zip", "lib")
        self.assertIn("lib: src.bin is not a zip file", str(cm.exception))

    def test_extract_takes_only_the_named_members(self):
        tgz = self.d / "p.tgz"
        with tarfile.open(tgz, "w:gz") as t:
            for name, data in (("package/a.js", b"a"), ("package/b.js", b"b")):
                info = tarfile.TarInfo(name)
                info.size = len(data)
                t.addfile(info, io.BytesIO(data))
        out = self.d / "out"
        out.mkdir()
        names = bb.place({"id": "p", "extract": {"package/a.js": "a.js"}}, tgz, out)
        self.assertEqual(names, ["a.js"])
        self.assertEqual(sorted(p.name for p in out.iterdir()), ["a.js"])
        with self.assertRaises(bb.BuildError):
            bb.place({"id": "p", "extract": {"package/c.js": "c.js"}}, tgz, out)


class OutputTests(unittest.TestCase):
    def test_headers_give_cross_origin_isolation(self):
        text = bb.headers_text()
        self.assertTrue(text.startswith("/*\n"))
        self.assertIn("  Cross-Origin-Opener-Policy: same-origin\n", text)
        self.assertIn("  Cross-Origin-Embedder-Policy: require-corp\n", text)

    def test_serve_reads_the_headers_that_build_writes(self):
        self.assertEqual(serve.parse_headers(bb.headers_text()), bb.HEADERS)

    def test_the_page_is_not_cached(self):
        text = bb.headers_text()
        for path in ("/", "/index.html", "/dev.html", "/dev"):
            self.assertIn(f"\n{path}\n  Cache-Control: no-cache\n", text)
        self.assertNotIn("Cache-Control", serve.parse_headers(text))      # only the /* rule

    def test_build_token_follows_the_files_of_partitor(self):
        d = Path(tempfile.mkdtemp(prefix="tok-"))
        self.addCleanup(shutil.rmtree, d)
        for name in (*bb.WEB_FILES, "engine.zip"):
            (d / name).write_bytes(name.encode())
        a = bb.build_token(d)
        self.assertRegex(a, r"^[0-9a-f]{12}$")
        self.assertEqual(bb.build_token(d), a)
        (d / "engine.zip").write_bytes(b"other engine")
        self.assertNotEqual(bb.build_token(d), a)
        b = bb.build_token(d)
        (d / bb.SITE_PYC).write_bytes(b"site pyc")                # a changed archive of .pyc files is a new build
        self.assertNotEqual(bb.build_token(d), b)
        c = bb.build_token(d)
        (d / bb.KERNELS_WASM).write_bytes(b"\0asm")                # so is a changed kernels.wasm
        self.assertNotEqual(bb.build_token(d), c)

    def test_the_site_root_is_the_musician_page_and_dev_the_test_page(self):
        self.assertEqual(bb.redirects_text(), "/dev  /dev.html  302\n")        # / serves index.html
        self.assertEqual(bb.PAGES, ("index.html", "dev.html"))
        self.assertTrue(set(bb.PAGES) <= set(bb.WEB_FILES))

    def test_serve_ignores_other_rules(self):
        got = serve.parse_headers("/x\n  A: 1\n# note\n/*\n  B: 2\n")
        self.assertEqual(got, {"B": "2"})

    def test_engine_zip_holds_the_engine_the_fonts_and_the_pack(self):
        d = Path(tempfile.mkdtemp(prefix="ez-"))
        self.addCleanup(shutil.rmtree, d)
        n = bb.write_engine_zip(ROOT, d / "engine.zip")
        with zipfile.ZipFile(d / "engine.zip") as z:
            names = z.namelist()
            self.assertEqual(len(names), n)
            self.assertEqual(z.read("VERSION"), (ROOT / "VERSION").read_bytes())
        for want in ("lib/partitor/__init__.py", "lib/partitor/cli_main.py", "lib/partitor/hooks.py",
                     "share/fonts/Bravura.otf", "platforms/browser/partitor_browser/pack.py",
                     "platforms/browser/partitor_browser/entry.py", "LICENSE", "NOTICE"):
            self.assertIn(want, names)
        self.assertFalse([n for n in names if "__pycache__" in n or n.endswith(".pyc")])
        self.assertFalse([n for n in names if n.startswith(("tests/", "platforms/windows/", "docs/"))])
        self.assertEqual(names, sorted(names))
        for py in (ROOT / "lib" / "partitor").glob("*.py"):
            self.assertIn(f"lib/partitor/{py.name}", names)      # stagecache hashes every module

    def test_engine_zip_is_the_same_for_the_same_tree(self):
        d = Path(tempfile.mkdtemp(prefix="ez-"))
        self.addCleanup(shutil.rmtree, d)
        bb.write_engine_zip(ROOT, d / "a.zip")
        bb.write_engine_zip(ROOT, d / "b.zip")
        self.assertEqual((d / "a.zip").read_bytes(), (d / "b.zip").read_bytes())

    def test_engine_zip_takes_the_pyc_files_in_sorted_order(self):
        d = Path(tempfile.mkdtemp(prefix="ez-"))
        self.addCleanup(shutil.rmtree, d)
        with zipfile.ZipFile(d / "pyc.zip", "w") as z:
            z.writestr("lib/partitor/__pycache__/zz.cpython-313.pyc", b"b")
            z.writestr("lib/partitor/__pycache__/aa.cpython-313.pyc", b"a")
        plain = bb.write_engine_zip(ROOT, d / "plain.zip")
        n = bb.write_engine_zip(ROOT, d / "with.zip", d / "pyc.zip")
        self.assertEqual(n, plain + 2)
        with zipfile.ZipFile(d / "with.zip") as z:
            names = z.namelist()
            self.assertEqual(z.read("lib/partitor/__pycache__/aa.cpython-313.pyc"), b"a")
        self.assertEqual(names, sorted(names))
        bb.write_engine_zip(ROOT, d / "again.zip", d / "pyc.zip")
        self.assertEqual((d / "with.zip").read_bytes(), (d / "again.zip").read_bytes())

    def test_compile_pyc_without_node_stops_with_a_clear_message(self):
        with mock.patch.object(bb.shutil, "which", return_value=None):
            with self.assertRaises(bb.BuildError) as cm:
                bb.compile_pyc(Path("x"), Path("y"), "z.whl", Path(tempfile.gettempdir()) / "pyc-none")
        self.assertIn("node is not on PATH", str(cm.exception))
        self.assertIn("--no-pyc", str(cm.exception))

    def test_main_knows_no_pyc(self):
        with mock.patch.object(bb, "build", return_value=[]) as b, mock.patch("sys.stdout", new_callable=io.StringIO):
            bb.main(["--out", tempfile.gettempdir() + "/x-dist", "--no-pyc"])
            self.assertIs(b.call_args.kwargs["pyc"], False)
            bb.main(["--out", tempfile.gettempdir() + "/x-dist"])
            self.assertIs(b.call_args.kwargs["pyc"], True)

    def test_file_size_limit(self):
        d = Path(tempfile.mkdtemp(prefix="sz-"))
        self.addCleanup(shutil.rmtree, d)
        (d / "small").write_bytes(b"x")
        bb.check_sizes(d)
        with open(d / "big", "wb") as f:
            f.truncate(bb.MAX_FILE + 1)
        with self.assertRaises(bb.BuildError) as cm:
            bb.check_sizes(d)
        self.assertIn("big", str(cm.exception))

    def test_dist_is_ignored_by_git(self):
        lines = (ROOT / ".gitignore").read_text(encoding="utf-8").splitlines()
        self.assertIn("/platforms/browser/dist/", lines)


class BuildTests(unittest.TestCase):
    """The whole build with a small manifest of local files."""

    def setUp(self):
        self.d = Path(tempfile.mkdtemp(prefix="bb-"))
        self.addCleanup(shutil.rmtree, self.d)
        self.files = {"pymupdf-1-wasm32.whl": b"wheel", "eng.traineddata": b"data"}
        items = [entry(id="pymupdf", file=name, url=f"https://example.com/{name}", sha256=sha(data))
                 if name.startswith("pymupdf") else
                 entry(id="tessdata", file=name, url=f"https://example.com/{name}", sha256=sha(data))
                 for name, data in self.files.items()]
        self.manifest = self.d / "manifest.json"
        self.manifest.write_text(json.dumps({"downloads": items}), encoding="utf-8")

    def fake_fetch(self, url, dest):
        Path(dest).write_bytes(self.files[url.rsplit("/", 1)[-1]])

    def test_build_writes_the_folder(self):
        out = self.d / "dist"
        with mock.patch.object(bb, "fetch", side_effect=self.fake_fetch), \
                mock.patch("sys.stdout", new_callable=io.StringIO):
            names = bb.build(ROOT, self.d / "cache", out, self.manifest, pyc=False, kernels=False)
        self.assertEqual(sorted(names), sorted(p.name for p in out.iterdir()))
        for f in ("index.html", "dev.html", "worker.js", "ocr-bridge.js", "engine.zip", "_headers", "_redirects",
                  "build.json", "SOURCE.txt", "THIRD-PARTY.txt", "LICENSE", "NOTICE", "eng.traineddata", "help.json",
                  "help-search.js", "minisearch.js", "LICENSE-minisearch.txt"):
            self.assertTrue((out / f).is_file(), f)
        self.assertEqual((out / "minisearch.js").read_bytes(), (ROOT / "platforms" / "browser" / "web" / "vendor" / "minisearch.js").read_bytes())
        self.assertIn("MiniSearch 7.2.0, MIT", (out / "THIRD-PARTY.txt").read_text(encoding="utf-8"))
        info = json.loads((out / "build.json").read_text(encoding="utf-8"))
        self.assertEqual(info["pymupdf"], "pymupdf-1-wasm32.whl")
        self.assertIsInstance(info["heavy"], list)                   # the files the worker loads after "ready"
        self.assertIn("pymupdf-1-wasm32.whl", info["heavy"])
        for name in bb.PAGES:
            page = (out / name).read_text(encoding="utf-8")
            self.assertNotIn(bb.BUILD_MARK, page, name)
            self.assertIn(f'new Worker("worker.js?v={info["token"]}" + workerQuery)', page)
        self.assertRegex(info["token"], r"^[0-9a-f]{12}$")
        self.assertIn(f'const BUILD = "{info["token"]}";', (out / "worker.js").read_text(encoding="utf-8"))
        self.assertEqual(info["engine"], hashlib.sha256((out / "engine.zip").read_bytes()).hexdigest())   # worker.js, fetchEngine
        self.assertEqual(info["version"], (ROOT / "VERSION").read_text(encoding="utf-8").strip())
        self.assertIn("github.com/codexwilkes/partitor", (out / "SOURCE.txt").read_text(encoding="utf-8"))
        self.assertIn("tessdata 1: MIT", (out / "THIRD-PARTY.txt").read_text(encoding="utf-8"))

    def test_build_without_kernels_says_so(self):
        out = self.build_out()
        self.assertFalse((out / bb.KERNELS_WASM).exists())
        self.assertIs(json.loads((out / "build.json").read_text(encoding="utf-8"))["kernels"], False)
        self.assertTrue((out / "kernels.js").is_file())              # the loader ships either way

    def test_build_with_kernels_ships_the_wasm_and_the_token_follows_it(self):
        tokens = []
        for blob in (b"\0asm\1\0\0\0 one", b"\0asm\1\0\0\0 two"):
            def fake_kernels(root, dest, work, blob=blob):
                self.assertEqual(root, ROOT)
                Path(dest).write_bytes(blob)
            out = self.d / "dist"
            with mock.patch.object(bb, "fetch", side_effect=self.fake_fetch), \
                    mock.patch.object(bb, "build_kernels", side_effect=fake_kernels), \
                    mock.patch("sys.stdout", new_callable=io.StringIO):
                names = bb.build(ROOT, self.d / "cache", out, self.manifest, pyc=False)
            self.assertIn(bb.KERNELS_WASM, names)
            self.assertEqual(sorted(names), sorted(p.name for p in out.iterdir()))    # the work folder is gone
            info = json.loads((out / "build.json").read_text(encoding="utf-8"))
            self.assertIs(info["kernels"], True)
            tokens.append(info["token"])
        self.assertNotEqual(tokens[0], tokens[1])                   # a new kernels.wasm is a new build

    def test_build_without_cargo_stops_with_a_clear_message(self):
        with mock.patch.object(bb, "cargo_path", return_value=None):
            with self.assertRaises(bb.BuildError) as cm:
                bb.build_kernels(ROOT, self.d / "k.wasm", self.d / "work")
        self.assertIn("cargo is not installed", str(cm.exception))
        self.assertIn("--no-kernels", str(cm.exception))
        self.assertIn("rust-toolchain.toml", str(cm.exception))

    def test_main_knows_no_kernels(self):
        with mock.patch.object(bb, "build", return_value=[]) as b, mock.patch("sys.stdout", new_callable=io.StringIO):
            bb.main(["--out", tempfile.gettempdir() + "/x-dist", "--no-kernels"])
            self.assertIs(b.call_args.kwargs["kernels"], False)
            bb.main(["--out", tempfile.gettempdir() + "/x-dist"])
            self.assertIs(b.call_args.kwargs["kernels"], True)

    def test_build_without_pyc_has_no_archive_and_no_python(self):
        out = self.build_out()
        self.assertFalse((out / bb.SITE_PYC).exists())
        info = json.loads((out / "build.json").read_text(encoding="utf-8"))
        self.assertNotIn("python", info)
        with zipfile.ZipFile(out / "engine.zip") as z:
            self.assertFalse([n for n in z.namelist() if n.endswith(".pyc")])

    def test_build_with_pyc_ships_the_archives_and_the_python_that_made_them(self):
        def fake_compile(out, engine_zip, pymupdf, work):
            self.assertEqual(pymupdf, "pymupdf-1-wasm32.whl")
            work.mkdir(parents=True, exist_ok=True)
            with zipfile.ZipFile(work / "engine-pyc.zip", "w") as z:
                z.writestr("lib/partitor/__pycache__/hooks.cpython-313.pyc", b"E")
            with zipfile.ZipFile(work / "site-pyc.zip", "w") as z:
                z.writestr("lib/python3.13/site-packages/yaml/__pycache__/x.cpython-313.pyc", b"S")
            return {"python": "3.13.2", "cache_tag": "cpython-313"}
        out = self.d / "dist"
        with mock.patch.object(bb, "fetch", side_effect=self.fake_fetch), \
                mock.patch.object(bb, "compile_pyc", side_effect=fake_compile), \
                mock.patch("sys.stdout", new_callable=io.StringIO):
            names = bb.build(ROOT, self.d / "cache", out, self.manifest, kernels=False)
        self.assertIn(bb.SITE_PYC, names)
        self.assertEqual(sorted(names), sorted(p.name for p in out.iterdir()))        # the work folder is gone
        info = json.loads((out / "build.json").read_text(encoding="utf-8"))
        self.assertEqual((info["python"], info["pyc_tag"]), ("3.13.2", "cpython-313"))
        with zipfile.ZipFile(out / "engine.zip") as z:
            self.assertEqual(z.read("lib/partitor/__pycache__/hooks.cpython-313.pyc"), b"E")
        with zipfile.ZipFile(out / bb.SITE_PYC) as z:
            self.assertEqual(z.read("lib/python3.13/site-packages/yaml/__pycache__/x.cpython-313.pyc"), b"S")

    # the fonts of the page (@fontsource 5.3.0, unchanged): VISUAL-CORRECTIONS V3
    FONT_SHA = {
        "eb-garamond-latin-600-normal.woff2": "6a195b7e4f518d53813581f415d7956e02049dd2762b4b9a3af80d56b4257e28",
        "atkinson-hyperlegible-latin-400-normal.woff2": "d64ba838ef5472bba248620ec4fd8b5aa7cf0db2908e0bb230600caf279ba7bc",
        "atkinson-hyperlegible-latin-400-italic.woff2": "bc8825fd435d4aa8e31449937826d583a7daaae15a83832c91b38375131ebf08",
        "atkinson-hyperlegible-latin-700-normal.woff2": "140e2bd25a7315c8a062508391426b0d8c3297400c947b8d847be28f73a199f0",
        "jetbrains-mono-latin-400-normal.woff2": "14425ba9c695763c1547f48a206b7aa60350a33ae23de09f0407877f3fcd89eb"}
    LICENCES = ("LICENSE-eb-garamond.txt", "LICENSE-atkinson-hyperlegible.txt", "LICENSE-jetbrains-mono.txt")

    def build_out(self) -> Path:
        out = self.d / "dist"
        with mock.patch.object(bb, "fetch", side_effect=self.fake_fetch), \
                mock.patch("sys.stdout", new_callable=io.StringIO):
            bb.build(ROOT, self.d / "cache", out, self.manifest, pyc=False, kernels=False)
        return out

    def test_the_fonts_of_the_page_are_in_dist_unchanged(self):
        self.assertEqual(set(bb.FONT_FILES), {*self.FONT_SHA, *self.LICENCES})
        out = self.build_out()
        for name, digest in self.FONT_SHA.items():
            self.assertEqual(sha((out / name).read_bytes()), digest, name)       # flat: no subfolder in dist
        for name in self.LICENCES:
            self.assertIn("SIL Open Font License, Version 1.1", (out / name).read_text(encoding="utf-8"), name)

    def test_third_party_names_each_font_and_its_licence(self):
        text = (self.build_out() / "THIRD-PARTY.txt").read_text(encoding="utf-8")
        for name in (*self.FONT_SHA, *self.LICENCES):
            self.assertIn(name, text)
        for family in ("EB Garamond", "Atkinson Hyperlegible", "JetBrains Mono"):
            self.assertIn(f"{family}, SIL OFL 1.1", text)
        self.assertIn("@fontsource 5.3.0", text)

    def test_third_party_names_every_file_of_the_folder(self):
        """The list of partitor's own files was typed by hand: kernels.js and help.json were not in it."""
        out = self.build_out()
        text = (out / "THIRD-PARTY.txt").read_text(encoding="utf-8")
        made = {"_headers", "_redirects", "build.json", "SOURCE.txt", "THIRD-PARTY.txt"}      # written by the build
        for name in {p.name for p in out.iterdir()} - made | {bb.KERNELS_WASM, bb.SITE_PYC}:
            self.assertIn(name, text)

    def test_notice_names_the_three_font_families_of_the_page(self):
        notice = (ROOT / "NOTICE").read_text(encoding="utf-8")
        page = notice[notice.index("Fonts of the browser page"):]
        for family in ("EB Garamond", "Atkinson Hyperlegible", "JetBrains Mono"):
            self.assertIn(family, page)
        for name in self.LICENCES:
            self.assertIn(name, page)

    def test_a_mismatch_leaves_dist_as_it_was(self):
        out = self.d / "dist"
        out.mkdir()
        (out / "build.json").write_text("{}", encoding="utf-8")
        self.files["eng.traineddata"] = b"other"
        with mock.patch.object(bb, "fetch", side_effect=self.fake_fetch), \
                mock.patch("sys.stdout", new_callable=io.StringIO), self.assertRaises(bb.BuildError):
            bb.build(ROOT, self.d / "cache", out, self.manifest, pyc=False, kernels=False)
        self.assertEqual([p.name for p in out.iterdir()], ["build.json"])

    def test_build_refuses_a_folder_it_did_not_make(self):
        out = self.d / "other"
        out.mkdir()
        (out / "keep.txt").write_text("x", encoding="utf-8")
        with mock.patch.object(bb, "fetch", side_effect=self.fake_fetch), \
                mock.patch("sys.stdout", new_callable=io.StringIO), self.assertRaises(bb.BuildError):
            bb.build(ROOT, self.d / "cache", out, self.manifest, pyc=False, kernels=False)
        self.assertTrue((out / "keep.txt").is_file())

    def test_main_exit_code_on_a_mismatch(self):
        self.files["eng.traineddata"] = b"other"
        err = io.StringIO()
        with mock.patch.object(bb, "fetch", side_effect=self.fake_fetch), \
                mock.patch("sys.stdout", new_callable=io.StringIO), mock.patch("sys.stderr", err):
            rc = bb.main(["--cache", str(self.d / "cache"), "--out", str(self.d / "dist"),
                          "--manifest", str(self.manifest)])
        self.assertEqual(rc, 1)
        self.assertIn("sha256 mismatch", err.getvalue())


class ServeTests(unittest.TestCase):
    def test_server_sends_the_headers_on_127_0_0_1(self):
        import http.server
        d = Path(tempfile.mkdtemp(prefix="srv-"))
        self.addCleanup(shutil.rmtree, d)
        (d / "a.wasm").write_bytes(b"\0asm")
        srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), serve.make_handler(d, bb.HEADERS))
        t = threading.Thread(target=srv.serve_forever, daemon=True)
        t.start()
        try:
            with urllib.request.urlopen(f"http://127.0.0.1:{srv.server_address[1]}/a.wasm", timeout=10) as r:
                self.assertEqual(r.headers["Cross-Origin-Opener-Policy"], "same-origin")
                self.assertEqual(r.headers["Cross-Origin-Embedder-Policy"], "require-corp")
                self.assertEqual(r.headers["Content-Type"], "application/wasm")
                self.assertEqual(r.read(), b"\0asm")
        finally:
            srv.shutdown()
            srv.server_close()

    def test_main_without_headers_file_fails(self):
        d = Path(tempfile.mkdtemp(prefix="srv-"))
        self.addCleanup(shutil.rmtree, d)
        with mock.patch("sys.stderr", new_callable=io.StringIO) as err:
            self.assertEqual(serve.main(["--dir", str(d), "--port", "0"]), 1)
        self.assertIn("run build-browser.py first", err.getvalue())


if __name__ == "__main__":
    unittest.main()
