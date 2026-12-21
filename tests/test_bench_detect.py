# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Nathan Wilkes
"""Tests for tools/bench-detect.sh. A temporary tree holds a copy of the script and a
stub venv python that records its arguments and environment, so the run is fast and needs
no package.

Run: python3 -m unittest -v tests/test_bench_detect.py
"""
import os
import re
import shutil
import stat
import subprocess
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, ".."))
SCRIPT = os.path.join(ROOT, "tools", "bench-detect.sh")

STUB = """#!/bin/sh
d="$(dirname "$0")"
if [ "$2" = "--version" ]; then echo "partitor 9.9.9"; exit 0; fi
echo "$@" > "$d/args"
echo "$PARTITOR_CACHE $PARTITOR_JOBS" > "$d/env"
if [ -n "$FAIL" ]; then echo "boom" >&2; exit 3; fi
exit 0
"""


@unittest.skipIf(os.geteuid() == 0, "the script refuses to run as root")
class TestBenchDetect(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="pt-benchd-")
        os.makedirs(os.path.join(self.tmp, "tools"))
        os.makedirs(os.path.join(self.tmp, "venv", "bin"))
        os.makedirs(os.path.join(self.tmp, "lib"))
        self.script = os.path.join(self.tmp, "tools", "bench-detect.sh")
        shutil.copy(SCRIPT, self.script)
        self.py = os.path.join(self.tmp, "venv", "bin", "python")
        with open(self.py, "w", encoding="utf-8") as fh:
            fh.write(STUB)
        os.chmod(self.py, 0o755)
        self.engine = os.path.join(self.tmp, "lib", "partitor-engine")
        open(self.engine, "w").close()
        self.pdf = os.path.join(self.tmp, "scan.pdf")
        with open(self.pdf, "wb") as fh:
            fh.write(b"%PDF-1.4\n")

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def run_b(self, *args, env=None):
        e = dict(os.environ, TMPDIR=self.tmp)
        e.update(env or {})
        return subprocess.run(["bash", self.script, *args], capture_output=True, text=True, env=e)

    def read(self, name):
        with open(os.path.join(self.tmp, "venv", "bin", name), encoding="utf-8") as fh:
            return fh.read().split()

    def test_script_is_executable_and_parses(self):
        self.assertTrue(os.stat(SCRIPT).st_mode & stat.S_IXUSR)
        self.assertEqual(subprocess.run(["bash", "-n", SCRIPT]).returncode, 0)

    def test_default_is_one_job_and_two_runs_with_an_empty_cache(self):
        r = self.run_b(self.pdf)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(len(re.findall(r"^partitor 9\.9\.9\t", r.stdout, re.M)), 2)
        args = self.read("args")
        self.assertEqual(args[:3], [self.engine, "detect", self.pdf])
        self.assertEqual(args[args.index("--jobs") + 1], "1")
        self.assertIn("--force", args)
        self.assertEqual(self.read("env"), ["0", "1"])

    def test_jobs_option_reaches_the_engine_flag_and_the_environment(self):
        r = self.run_b("--jobs", "4", "--runs", "1", self.pdf)
        self.assertEqual(r.returncode, 0, r.stderr)
        args = self.read("args")
        self.assertEqual(args[args.index("--jobs") + 1], "4")
        self.assertEqual(self.read("env"), ["0", "4"])
        self.assertIn("# jobs: 4", r.stdout)

    def test_rows_are_tab_separated_and_the_median_follows(self):
        r = self.run_b("--runs", "3", self.pdf)
        rows = [ln for ln in r.stdout.splitlines() if ln and not ln.startswith(("#", "median"))]
        self.assertEqual(len(rows), 3, r.stdout)
        times = []
        for i, row in enumerate(rows, 1):
            f = row.split("\t")
            self.assertEqual(len(f), 6, row)
            self.assertEqual((f[0], f[3], f[4]), ("partitor 9.9.9", "1", str(i)))
            self.assertRegex(f[2], r"^[0-9a-f]{16}$")
            self.assertRegex(f[5], r"^\d+\.\d$")
            times.append(float(f[5]))
        median = float(re.search(r"^median: ([\d.]+) s$", r.stdout, re.M).group(1))
        self.assertEqual(median, sorted(times)[1])

    def test_header_names_version_scan_and_load(self):
        r = self.run_b("--runs", "1", self.pdf)
        for key in ("date", "host", "cpu", "cores", "engine", "version", "scan", "jobs", "load"):
            self.assertRegex(r.stdout, rf"(?m)^# {key}: ", key)
        self.assertIn("# version: partitor 9.9.9", r.stdout)
        self.assertRegex(r.stdout, r"(?m)^# scan: scan\.pdf sha256 [0-9a-f]{16}$")

    def test_bad_arguments_are_a_usage_error(self):
        for args in ([], ["--jobs", "0", self.pdf], ["--runs", "x", self.pdf], ["--jobs"],
                     ["--bogus", self.pdf], [self.pdf, self.pdf], ["--jobs", "2.5", self.pdf]):
            with self.subTest(args=args):
                r = self.run_b(*args)
                self.assertEqual(r.returncode, 2)
                self.assertEqual(r.stdout, "")

    def test_missing_scan_is_a_usage_error(self):
        r = self.run_b(os.path.join(self.tmp, "none.pdf"))
        self.assertEqual(r.returncode, 2)
        self.assertIn("no such file", r.stderr)

    def test_missing_venv_python_fails(self):
        os.remove(self.py)
        r = self.run_b(self.pdf)
        self.assertEqual(r.returncode, 1)
        self.assertIn("no venv python", r.stderr)

    def test_failed_run_stops_with_its_last_lines(self):
        r = self.run_b(self.pdf, env={"FAIL": "1"})
        self.assertEqual(r.returncode, 1)
        self.assertIn("run 1 failed (exit 3)", r.stderr)
        self.assertIn("boom", r.stderr)
        self.assertNotIn("median", r.stdout)

    def test_partitor_root_overrides_the_folder_of_the_script(self):
        elsewhere = os.path.join(self.tmp, "elsewhere")
        os.makedirs(elsewhere)
        copy = os.path.join(elsewhere, "bench-detect.sh")
        shutil.copy(SCRIPT, copy)
        e = dict(os.environ, TMPDIR=self.tmp, PARTITOR_ROOT=self.tmp)
        r = subprocess.run(["bash", copy, "--runs", "1", self.pdf], capture_output=True, text=True, env=e)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("# version: partitor 9.9.9", r.stdout)

    def test_temporary_folder_is_removed(self):
        self.run_b("--runs", "1", self.pdf)
        self.assertEqual([n for n in os.listdir(self.tmp) if n.startswith("bench-detect.")], [])


if __name__ == "__main__":
    unittest.main()
