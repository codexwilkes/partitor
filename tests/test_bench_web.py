# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Nathan Wilkes
"""Tests for tools/bench-web.sh and tools/bench-web-bundle.sh. A temporary tree holds copies of
the scripts, a fake dist/ and a stub `node` that records its arguments, so the run is fast and
needs neither Node nor the web build. One class runs the real node-run.mjs with a stub Pyodide; it skips without Node.

Run: python3 -m unittest -v tests/test_bench_web.py
"""
import json
import os
import re
import shutil
import stat
import subprocess
import tarfile
import tempfile
import unittest
from pathlib import Path

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, ".."))
SCRIPT = os.path.join(ROOT, "tools", "bench-web.sh")
BUNDLE = os.path.join(ROOT, "tools", "bench-web-bundle.sh")

STUB = """#!/bin/sh
d="$(dirname "$0")"
if [ "$1" = "--version" ]; then echo "$STUB_VERSION"; exit 0; fi
echo "$@" >> "$d/args"
echo "two=$PARTITOR_TWO" >> "$d/two"
if [ -n "$FAIL" ]; then echo "boom" >&2; exit 3; fi
case "$*" in *" detect "*) pages="${HELPED-2,3}" ;; *) pages="" ;; esac
if [ -n "$PARTITOR_TWO" ]; then
  if [ -z "$pages" ]; then echo "helper: Error: stub reason" >&2; fi
  echo "HELPER [$pages]"
fi
echo "RC 0"
"""


def make_stub(folder, version="v20.1.0"):
    os.makedirs(folder, exist_ok=True)
    path = os.path.join(folder, "node")
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(STUB.replace("$STUB_VERSION", version))
    os.chmod(path, 0o755)
    return path


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="pt-benchw-")
        self.repo = os.path.join(self.tmp, "repo")
        self.dist = os.path.join(self.repo, "platforms", "browser", "dist")
        self.tests = os.path.join(self.repo, "platforms", "browser", "tests")
        os.makedirs(os.path.join(self.repo, "tools"))
        os.makedirs(self.dist)
        os.makedirs(self.tests)
        for name in ("bench-web.sh", "bench-web-bundle.sh"):
            shutil.copy(os.path.join(ROOT, "tools", name), os.path.join(self.repo, "tools", name))
        with open(os.path.join(self.dist, "build.json"), "w", encoding="utf-8") as fh:
            fh.write('{\n "version": "9.9.9",\n "kernels": true\n}\n')
        open(os.path.join(self.dist, "engine.zip"), "w").close()
        open(os.path.join(self.dist, "pool.js"), "w").close()
        for name in ("node-run.mjs", "node-helper.mjs", "site-pyc.mjs"):
            open(os.path.join(self.tests, name), "w").close()
        self.pdf = os.path.join(self.tmp, "scan.pdf")
        with open(self.pdf, "wb") as fh:
            fh.write(b"%PDF-1.4\n")
        self.stubdir = os.path.join(self.tmp, "stub")
        self.node = make_stub(self.stubdir)

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def args(self):
        with open(os.path.join(self.stubdir, "args"), encoding="utf-8") as fh:
            return [ln.split() for ln in fh.read().splitlines()]

    def two(self):
        """two -> the values of PARTITOR_TWO that node got."""
        with open(os.path.join(self.stubdir, "two"), encoding="utf-8") as fh:
            return {ln[4:] for ln in fh.read().splitlines()}


class TestBenchWeb(Base):
    def run_b(self, *args, script=None, env=None):
        e = dict(os.environ, TMPDIR=self.tmp, BENCH_WEB_NODE_DIR=os.path.join(self.tmp, "nodedir"))
        e.pop("PARTITOR_TWO", None)
        e.update(env or {})
        s = script or os.path.join(self.repo, "tools", "bench-web.sh")
        return subprocess.run(["bash", s, *args], capture_output=True, text=True, env=e)

    def test_scripts_are_executable_and_parse(self):
        for path in (SCRIPT, BUNDLE):
            with self.subTest(script=path):
                self.assertTrue(os.stat(path).st_mode & stat.S_IXUSR)
                self.assertEqual(subprocess.run(["bash", "-n", path]).returncode, 0)

    def test_repo_layout_runs_version_and_detect_for_each_run(self):
        r = self.run_b("--node", self.node, "--runs", "2", self.pdf)
        self.assertEqual(r.returncode, 0, r.stderr)
        calls = self.args()
        self.assertEqual(len(calls), 4)                      # per run: --version, detect
        runner = os.path.join(self.tests, "node-run.mjs")
        for call in calls:
            self.assertEqual(call[:3], [runner, self.dist, os.path.join(self.dist, "engine.zip")])
        self.assertEqual(calls[0][4:], ["--version"])
        self.assertEqual(calls[1][4:], ["detect", "/work/scan.pdf", "--out", "/work/out", "--force"])

    def test_default_is_three_runs_and_rows_have_six_fields(self):
        r = self.run_b("--node", self.node, self.pdf)
        rows = [ln for ln in r.stdout.splitlines() if ln.startswith("web ")]
        self.assertEqual(len(rows), 3, r.stdout)
        times = []
        for i, row in enumerate(rows, 1):
            f = row.split("\t")
            self.assertEqual(len(f), 6, row)
            self.assertEqual((f[0], f[3], f[4]), ("web 9.9.9", "1", str(i)))
            self.assertRegex(f[2], r"^[0-9a-f]{16}$")
            self.assertRegex(f[5], r"^-?\d+\.\d$")
            times.append(float(f[5]))
        median = float(re.search(r"^median: (-?[\d.]+) s$", r.stdout, re.M).group(1))
        self.assertEqual(median, sorted(times)[1])
        self.assertEqual(len(re.findall(r"^# run \d: start-up [\d.]+ s, whole process [\d.]+ s$", r.stdout, re.M)), 3)

    def test_header_names_node_web_version_scan_and_load(self):
        r = self.run_b("--node", self.node, "--runs", "1", self.pdf)
        for key in ("date", "host", "cpu", "cores", "node", "web", "workers", "scan", "load"):
            self.assertRegex(r.stdout, rf"(?m)^# {key}: ", key)
        self.assertIn("# node: v20.1.0", r.stdout)
        self.assertIn("# web: 9.9.9, kernels true", r.stdout)
        self.assertRegex(r.stdout, r"(?m)^# scan: scan\.pdf sha256 [0-9a-f]{16}$")

    def test_header_says_that_the_kernels_are_off(self):
        for value, want in (("off", "off"), ("", "true")):
            with self.subTest(PARTITOR_KERNELS=value):
                r = self.run_b("--node", self.node, "--runs", "1", self.pdf, env={"PARTITOR_KERNELS": value})
                self.assertRegex(r.stdout, rf"(?m)^# web: 9\.9\.9, kernels {want}$")

    def test_one_worker_is_the_default_and_the_output_says_so(self):
        r = self.run_b("--node", self.node, "--runs", "1", self.pdf)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertRegex(r.stdout, r"(?m)^# workers: 1$")
        self.assertEqual(self.two(), {""})
        self.assertNotIn("helper", r.stdout)

    def test_two_workers_are_in_the_header_the_run_lines_and_the_rows(self):
        for args, env in ((["--workers", "2"], {}), ([], {"PARTITOR_TWO": "ready"})):
            with self.subTest(args=args, env=env):
                r = self.run_b("--node", self.node, "--runs", "2", *args, self.pdf, env=env)
                self.assertEqual(r.returncode, 0, r.stderr)
                self.assertRegex(r.stdout, r"(?m)^# workers: 2$")
                self.assertEqual(len(re.findall(r"(?m)^# run \d: .* s, helper pages 2,3$", r.stdout)), 2, r.stdout)
                rows = [ln.split("\t") for ln in r.stdout.splitlines() if ln.startswith("web ")]
                self.assertEqual([(len(f), f[3], f[4]) for f in rows], [(6, "2", "1"), (6, "2", "2")])
                self.assertRegex(r.stdout, r"(?m)^median: ")
                self.assertEqual(self.two(), {"ready"})

    def test_the_option_wins_over_the_variable(self):
        r = self.run_b("--node", self.node, "--runs", "1", "--workers", "1", self.pdf, env={"PARTITOR_TWO": "ready"})
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertRegex(r.stdout, r"(?m)^# workers: 1$")
        self.assertEqual(self.two(), {""})

    def test_a_helper_that_did_no_page_is_a_failed_run(self):
        r = self.run_b("--node", self.node, "--workers", "2", self.pdf, env={"HELPED": ""})
        self.assertEqual(r.returncode, 1)
        self.assertIn("the helper analysed no page", r.stderr)
        self.assertIn("fewer than 3 pages", r.stderr)
        self.assertIn("helper: Error: stub reason", r.stderr)        # why, from the log of the run
        self.assertNotIn("median", r.stdout)
        self.assertEqual([ln for ln in r.stdout.splitlines() if ln.startswith("web ")], [])
        self.assertEqual(len(self.args()), 2)                        # it stops at the first run

    def test_one_worker_does_not_look_at_the_helper(self):
        r = self.run_b("--node", self.node, "--runs", "1", self.pdf, env={"HELPED": ""})
        self.assertEqual(r.returncode, 0, r.stderr)

    def test_bundle_layout_uses_the_files_next_to_the_script(self):
        bundle = os.path.join(self.tmp, "bundle")
        os.makedirs(bundle)
        shutil.copytree(self.dist, os.path.join(bundle, "dist"))
        shutil.copy(os.path.join(self.tests, "node-run.mjs"), bundle)
        shutil.copy(SCRIPT, bundle)
        r = self.run_b("--node", self.node, "--runs", "1", self.pdf, script=os.path.join(bundle, "bench-web.sh"))
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(self.args()[0][:2], [os.path.join(bundle, "node-run.mjs"), os.path.join(bundle, "dist")])

    def test_node_20_on_the_path_is_used(self):
        r = self.run_b("--runs", "1", self.pdf, env={"PATH": self.stubdir + os.pathsep + os.environ["PATH"]})
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("# node: v20.1.0", r.stdout)

    def test_old_node_without_download_fails(self):
        old = os.path.join(self.tmp, "old")
        make_stub(old, "v12.22.9")
        r = self.run_b("--runs", "1", self.pdf, env={"PATH": old + os.pathsep + os.environ["PATH"],
                                                      "BENCH_WEB_NO_DOWNLOAD": "1"})
        self.assertEqual(r.returncode, 1)
        self.assertIn("BENCH_WEB_NO_DOWNLOAD=1", r.stderr)

    def test_downloaded_node_is_used_when_it_is_there(self):
        nodedir = os.path.join(self.tmp, "nodedir", "node-v20.20.2-linux-x64", "bin")
        make_stub(nodedir)
        old = os.path.join(self.tmp, "old")
        make_stub(old, "v12.22.9")
        r = self.run_b("--runs", "1", self.pdf, env={"PATH": old + os.pathsep + os.environ["PATH"],
                                                      "BENCH_WEB_NO_DOWNLOAD": "1"})
        self.assertEqual(r.returncode, 0, r.stderr)

    def test_bad_arguments_are_a_usage_error(self):
        for args in ([], ["--runs", "0", self.pdf], ["--runs", "x", self.pdf], ["--runs"], ["--node"],
                     ["--workers"], ["--workers", "3", self.pdf], ["--workers", "0", self.pdf], ["--workers", "12", self.pdf],
                     ["--bogus", self.pdf], [self.pdf, self.pdf]):
            with self.subTest(args=args):
                r = self.run_b(*args)
                self.assertEqual(r.returncode, 2)
                self.assertEqual(r.stdout, "")

    def test_missing_scan_is_a_usage_error(self):
        r = self.run_b("--node", self.node, os.path.join(self.tmp, "none.pdf"))
        self.assertEqual(r.returncode, 2)
        self.assertIn("no such file", r.stderr)

    def test_missing_web_files_fail_with_the_build_command(self):
        os.remove(os.path.join(self.dist, "build.json"))
        r = self.run_b("--node", self.node, self.pdf)
        self.assertEqual(r.returncode, 1)
        self.assertIn("build-browser.py", r.stderr)

    def test_failed_run_stops_with_its_last_lines(self):
        r = self.run_b("--node", self.node, self.pdf, env={"FAIL": "1"})
        self.assertEqual(r.returncode, 1)
        self.assertIn("a run failed", r.stderr)
        self.assertIn("boom", r.stderr)
        self.assertNotIn("median", r.stdout)

    def test_temporary_folder_is_removed(self):
        self.run_b("--node", self.node, "--runs", "1", self.pdf)
        self.assertEqual([n for n in os.listdir(self.tmp) if n.startswith("bench-web.")], [])


class TestBenchWebBundle(Base):
    def run_b(self, *args):
        return subprocess.run(["bash", os.path.join(self.repo, "tools", "bench-web-bundle.sh"), *args],
                              capture_output=True, text=True)

    def test_bundle_holds_the_script_the_runner_and_dist(self):
        out = os.path.join(self.tmp, "out", "b.tgz")
        os.makedirs(os.path.dirname(out))
        r = self.run_b(out)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("web 9.9.9", r.stdout)
        with tarfile.open(out) as tf:
            names = set(tf.getnames())
        for want in ("bench-web.sh", "node-run.mjs", "node-helper.mjs", "site-pyc.mjs", "dist/build.json", "dist/engine.zip",
                     "dist/pool.js"):
            self.assertIn(want, names)

    def test_bundle_runs_after_it_is_unpacked(self):
        out = os.path.join(self.tmp, "b.tgz")
        self.assertEqual(self.run_b(out).returncode, 0)
        dest = os.path.join(self.tmp, "unpacked")
        os.makedirs(dest)
        with tarfile.open(out) as tf:
            tf.extractall(dest, filter="data")
        for workers in ("1", "2"):
            with self.subTest(workers=workers):
                r = subprocess.run(["bash", os.path.join(dest, "bench-web.sh"), "--node", self.node, "--runs", "1",
                                    "--workers", workers, self.pdf],
                                   capture_output=True, text=True, env=dict(os.environ, TMPDIR=self.tmp))
                self.assertEqual(r.returncode, 0, r.stderr)
                self.assertIn("# web: 9.9.9", r.stdout)
                self.assertRegex(r.stdout, rf"(?m)^# workers: {workers}$")

    def test_a_missing_file_for_two_workers_fails(self):
        for path in (os.path.join(self.tests, "node-helper.mjs"), os.path.join(self.dist, "pool.js")):
            with self.subTest(path=os.path.basename(path)):
                os.rename(path, path + ".away")
                r = self.run_b(os.path.join(self.tmp, "b.tgz"))
                os.rename(path + ".away", path)
                self.assertEqual(r.returncode, 1)
                self.assertIn("missing platforms/browser/", r.stderr)
                self.assertIn(os.path.basename(path), r.stderr)
                self.assertFalse(os.path.exists(os.path.join(self.tmp, "b.tgz")))

    def test_no_web_files_fail(self):
        os.remove(os.path.join(self.dist, "build.json"))
        r = self.run_b(os.path.join(self.tmp, "b.tgz"))
        self.assertEqual(r.returncode, 1)
        self.assertIn("build-browser.py", r.stderr)

    def test_the_runner_needs_no_newer_node_than_the_check_asks_for(self):
        """import.meta.dirname came with Node 20.11; bench-web.sh takes each Node 20."""
        for f in sorted(Path(ROOT, "platforms", "browser").glob("**/*.mjs")):
            if "node_modules" not in f.parts and "dist" not in f.parts:
                self.assertNotRegex(f.read_text(encoding="utf-8"), r"import\.meta\.(dirname|filename)", f.name)

    def test_usage_error(self):
        for args in ([], ["a.tgz", "b.tgz"], ["--x"]):
            with self.subTest(args=args):
                self.assertEqual(self.run_b(*args).returncode, 2)


def _node_20() -> "str | None":
    """_node_20 -> node when it is 20 or later, as bench-web.sh asks for it, else None."""
    node = shutil.which("node")
    if node is None:
        return None
    m = re.match(r"v(\d+)\.", subprocess.run([node, "--version"], capture_output=True, text=True).stdout)
    return node if m and int(m[1]) >= 20 else None


NODE = _node_20()

# a Pyodide that takes every call; the engine command gives RC 0
PYODIDE = """
const any = new Proxy(function () {}, {
  get: (t, k) => k === "then" ? undefined : k === Symbol.toPrimitive ? () => "0" : any, apply: () => any });
exports.loadPyodide = async () => any;
"""
POOL_STUB = """
console.log("POOL %s");
module.exports = { POOL: {}, poolMain: () => ({ take: () => undefined, hold: () => true }) };
"""


@unittest.skipIf(NODE is None, "no node 20 or later on PATH")
class TestPoolOfTheRunner(unittest.TestCase):
    """Which pool.js the real node-run.mjs loads. PARTITOR_TWO=1: no helper starts, because the stub asks for none."""

    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="pt-benchw-")
        self.addCleanup(shutil.rmtree, self.tmp, True)

    def write(self, *path, text=""):
        path = os.path.join(self.tmp, *path)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as fh:
            fh.write(text)

    def pool_of(self, tests, dist):
        """pool_of -> the name of the pool.js that node-run.mjs in the folder tests loads, with the web files of dist."""
        for name in ("node-run.mjs", "site-pyc.mjs"):
            os.makedirs(os.path.join(self.tmp, *tests), exist_ok=True)
            shutil.copy(os.path.join(ROOT, "platforms", "browser", "tests", name), os.path.join(self.tmp, *tests))
        self.write(*dist, "build.json", text=json.dumps({"version": "9.9.9", "pymupdf": "p.whl"}))
        self.write(*dist, "pyodide.js", text=PYODIDE)
        self.write(*dist, "ocr-bridge.js", text="exports.setupOcr = async () => { globalThis.partitorOcrStats = () => ({}); };")
        self.write(*dist, "pool.js", text=POOL_STUB % "of dist")
        for name in ("tesseract-core-simd.js", "eng.traineddata", "engine.zip", "site-pyc.zip"):
            self.write(*dist, name)
        folder = os.path.join(self.tmp, *dist)
        r = subprocess.run([NODE, os.path.join(self.tmp, *tests, "node-run.mjs"), folder, os.path.join(folder, "engine.zip"),
                            self.tmp, "--version"], capture_output=True, text=True, timeout=60,
                           env=dict(os.environ, PARTITOR_TWO="1"))
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual(r.stdout.splitlines()[-2:], ["HELPER []", "RC 0"])
        return re.findall(r"(?m)^POOL (.*)$", r.stdout)

    def test_the_repository_uses_the_working_tree(self):
        self.write("platforms", "browser", "web", "pool.js", text=POOL_STUB % "of web")
        self.assertEqual(self.pool_of(("platforms", "browser", "tests"), ("platforms", "browser", "dist")), ["of web"])

    def test_a_bundle_uses_its_own_file_not_a_stray_one_beside_it(self):
        self.write("web", "pool.js", text=POOL_STUB % "stray")
        self.assertEqual(self.pool_of(("webbench",), ("webbench", "dist")), ["of dist"])


if __name__ == "__main__":
    unittest.main()
