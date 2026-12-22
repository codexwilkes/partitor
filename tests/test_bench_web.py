# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Nathan Wilkes
"""Tests for tools/bench-web.sh and tools/bench-web-bundle.sh. A temporary tree holds copies of
the scripts, a fake dist/ and a stub `node` that records its arguments, so the run is fast and
needs neither Node nor the web build.

Run: python3 -m unittest -v tests/test_bench_web.py
"""
import os
import re
import shutil
import stat
import subprocess
import tarfile
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, ".."))
SCRIPT = os.path.join(ROOT, "tools", "bench-web.sh")
BUNDLE = os.path.join(ROOT, "tools", "bench-web-bundle.sh")

STUB = """#!/bin/sh
d="$(dirname "$0")"
if [ "$1" = "--version" ]; then echo "$STUB_VERSION"; exit 0; fi
echo "$@" >> "$d/args"
if [ -n "$FAIL" ]; then echo "boom" >&2; exit 3; fi
exit 0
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
        open(os.path.join(self.tests, "node-run.mjs"), "w").close()
        open(os.path.join(self.tests, "site-pyc.mjs"), "w").close()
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


class TestBenchWeb(Base):
    def run_b(self, *args, script=None, env=None):
        e = dict(os.environ, TMPDIR=self.tmp, BENCH_WEB_NODE_DIR=os.path.join(self.tmp, "nodedir"))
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
        for key in ("date", "host", "cpu", "cores", "node", "web", "scan", "load"):
            self.assertRegex(r.stdout, rf"(?m)^# {key}: ", key)
        self.assertIn("# node: v20.1.0", r.stdout)
        self.assertIn("# web: 9.9.9, kernels true", r.stdout)
        self.assertRegex(r.stdout, r"(?m)^# scan: scan\.pdf sha256 [0-9a-f]{16}$")

    def test_header_says_that_the_kernels_are_off(self):
        for value, want in (("off", "off"), ("", "true")):
            with self.subTest(PARTITOR_KERNELS=value):
                r = self.run_b("--node", self.node, "--runs", "1", self.pdf, env={"PARTITOR_KERNELS": value})
                self.assertRegex(r.stdout, rf"(?m)^# web: 9\.9\.9, kernels {want}$")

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
        for want in ("bench-web.sh", "node-run.mjs", "site-pyc.mjs", "dist/build.json", "dist/engine.zip"):
            self.assertIn(want, names)

    def test_bundle_runs_after_it_is_unpacked(self):
        out = os.path.join(self.tmp, "b.tgz")
        self.assertEqual(self.run_b(out).returncode, 0)
        dest = os.path.join(self.tmp, "unpacked")
        os.makedirs(dest)
        with tarfile.open(out) as tf:
            tf.extractall(dest, filter="data")
        r = subprocess.run(["bash", os.path.join(dest, "bench-web.sh"), "--node", self.node, "--runs", "1", self.pdf],
                           capture_output=True, text=True, env=dict(os.environ, TMPDIR=self.tmp))
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("# web: 9.9.9", r.stdout)

    def test_no_web_files_fail(self):
        os.remove(os.path.join(self.dist, "build.json"))
        r = self.run_b(os.path.join(self.tmp, "b.tgz"))
        self.assertEqual(r.returncode, 1)
        self.assertIn("build-browser.py", r.stderr)

    def test_usage_error(self):
        for args in ([], ["a.tgz", "b.tgz"], ["--x"]):
            with self.subTest(args=args):
                self.assertEqual(self.run_b(*args).returncode, 2)


if __name__ == "__main__":
    unittest.main()
