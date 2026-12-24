#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Nathan Wilkes
"""Run the unit tests in N processes (local gate only; CI stays serial).

Usage:
  tools/test-parallel.py [--jobs N] [--shard K/N] [--root DIR] [--record-weights FILE]
  (run from anywhere; default N=4)

--shard K/N (K from 1 to N) runs only the K-th of N balanced groups of classes, for one CI
runner of a matrix of N. The groups come from the same split, so every class is in exactly
one group; the check "tests that ran = tests found" is made on the classes of the group.

--record-weights FILE writes the seconds of each test class of this run to FILE, in the format of
tools/test-weights.txt (a class under 0.5 s is left out). The time between two tests counts for
the class of the test that ends it, so the class and module set-up are included. The seconds come
from a parallel run: they are a little longer than in a serial run, and only their relation
matters for the split. Copy the file to tools/test-weights.txt to balance the next runs.

Same discovery as CI (`unittest discover -s tests`). The test CLASSES are split over N
processes, the slowest first, by the seconds in tools/test-weights.txt (a class that is
not listed counts 0.05 second per test). One class is never split, so setUpClass runs
once per class, as in a serial run. setUpModule runs once per process that holds a class
of that file.

The run fails (exit 1) when a test fails or errors, when a child process dies, or when
the number of tests that ran differs from the number that discovery finds: no test may
fall out of a split. Output ends like unittest: `Ran N tests in Ts` and `OK` or `FAILED`.
It also prints the time of each process and the peak memory use of the machine.

Tests of different files must not share a temp or library folder: every test makes its
own with tempfile. This is checked by running them in parallel.
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path

MARK = "TEST-PARALLEL-RESULT "


def class_key(test: unittest.TestCase) -> str:
    """class_key -> `module.Class` of a test, the unit of the split."""
    return ".".join(test.id().split(".")[:2])


def discover(root: Path) -> tuple[dict[str, int], list[str]]:
    """discover -> ({`module.Class`: number of tests}, ids of files that do not import),
    found as CI finds them."""
    tests = root / "tests"
    before = set(sys.modules)
    sys.path.insert(0, str(tests))
    try:
        suite = unittest.defaultTestLoader.discover(str(tests), top_level_dir=str(tests))
    finally:
        sys.path.remove(str(tests))
        for name in set(sys.modules) - before:           # leave no test module behind
            f = getattr(sys.modules[name], "__file__", None) or ""
            if f.startswith(str(tests) + os.sep):
                del sys.modules[name]
    counts: dict[str, int] = {}
    broken: list[str] = []

    def walk(s):
        for t in s:
            if isinstance(t, unittest.TestSuite):
                walk(t)
            elif type(t).__name__ == "_FailedTest":
                broken.append(t.id())
            else:
                key = class_key(t)
                counts[key] = counts.get(key, 0) + 1

    walk(suite)
    return counts, broken


def read_weights(path: Path) -> dict[str, float]:
    """read_weights -> {`module.Class`: seconds}; lines `name seconds`, # starts a comment."""
    out: dict[str, float] = {}
    if path.is_file():
        for line in path.read_text(encoding="utf-8").splitlines():
            line = line.split("#", 1)[0].split()
            if len(line) == 2:
                out[line[0]] = float(line[1])
    return out


def split(counts: dict[str, int], weights: dict[str, float], jobs: int,
          keep_empty: bool = False) -> list[list[str]]:
    """split -> `jobs` lists of `module.Class` names, balanced by weight (largest first, each
    to the lightest list). An empty list is dropped unless keep_empty. Every class is in
    exactly one list."""
    bins: list[list[str]] = [[] for _ in range(max(1, jobs))]
    load = [0.0] * len(bins)
    for mod in sorted(counts, key=lambda m: (-weights.get(m, 0.05 * counts[m]), m)):
        i = min(range(len(bins)), key=lambda k: (load[k], k))
        bins[i].append(mod)
        load[i] += weights.get(mod, 0.05 * counts[mod])
    return bins if keep_empty else [b for b in bins if b]


class TimedResult(unittest.TextTestResult):
    """TextTestResult that adds the time between two tests to the class of the test that ends it."""

    def __init__(self, *a, **k):
        super().__init__(*a, **k)
        self.seconds: dict[str, float] = {}
        self._mark = time.perf_counter()

    def startTestRun(self):
        super().startTestRun()
        self._mark = time.perf_counter()

    def stopTest(self, test):
        super().stopTest(test)
        now = time.perf_counter()
        key = class_key(test)
        self.seconds[key] = self.seconds.get(key, 0.0) + now - self._mark
        self._mark = now


def child(root: Path, modules: list[str], record: Path | None = None) -> int:
    """Run the test classes in this process. Print one result line for the parent. With `record`,
    write the seconds of each class to that file as JSON."""
    tests = root / "tests"
    sys.path.insert(0, str(tests))
    # found by discovery, as in the parent: a class that a load_tests loader brings in
    # (the platform packs, tests/test_packs.py) has a module name that no import finds
    found: dict[str, list] = {}
    todo = [unittest.defaultTestLoader.discover(str(tests), top_level_dir=str(tests))]
    while todo:
        t = todo.pop(0)
        if isinstance(t, unittest.TestSuite):
            todo[:0] = list(t)
        else:
            found.setdefault(class_key(t), []).append(t)
    suite = unittest.TestSuite(t for m in modules for t in found.get(m, []))
    res = unittest.TextTestRunner(stream=sys.stderr, verbosity=0, resultclass=TimedResult).run(suite)
    if record:
        record.write_text(json.dumps(res.seconds), encoding="utf-8")
    print(MARK + json.dumps({"ran": res.testsRun, "skipped": len(res.skipped),
                             "failures": len(res.failures), "errors": len(res.errors)}))
    return 0 if res.wasSuccessful() else 1


def write_weights(path: Path, seconds: dict[str, float], today: str) -> int:
    """write_weights -> number of classes written: `module.Class seconds` lines, the slowest first,
    classes under 0.5 s left out, with a header that says how the numbers were made. No class
    left: nothing is written."""
    rows = sorted(((k, v) for k, v in seconds.items() if v >= 0.5), key=lambda kv: (-kv[1], kv[0]))
    if not rows:
        return 0
    head = ["# SPDX-License-Identifier: AGPL-3.0-or-later",
            "# Copyright (C) 2026 Nathan Wilkes",
            "# Seconds per test class (its class and module set-up included) in a parallel run of",
            f"# tools/test-parallel.py --record-weights ({today}), rounded to 0.1, classes under 0.5 s left out.",
            "# tools/test-parallel.py uses them to balance its processes. A class that is not listed counts",
            "# 0.05 s per test. Old numbers only make the split less even; they never change what runs.",
            "# Make a new file: tools/test-parallel.py --record-weights tools/test-weights.txt",
            "# Format: MODULE.CLASS SECONDS"]
    path.write_text("\n".join(head + [f"{k} {v:.1f}" for k, v in rows]) + "\n", encoding="utf-8")
    return len(rows)


def mem_used_mb() -> float:
    """mem_used_mb -> MemTotal minus MemAvailable, in MB (0.0 where /proc is missing)."""
    try:
        kb = {}
        for line in Path("/proc/meminfo").read_text().splitlines():
            k, _, v = line.partition(":")
            kb[k] = int(v.split()[0])
        return (kb["MemTotal"] - kb["MemAvailable"]) / 1024
    except (OSError, KeyError, ValueError):
        return 0.0


def run(root: Path, jobs: int, shard: tuple[int, int] | None = None, record: Path | None = None) -> int:
    counts, broken = discover(root)
    if broken:
        print("FAILED: a test file does not import: " + ", ".join(broken))
        return 1
    if shard:
        k, n = shard
        mine = split(counts, read_weights(root / "tools" / "test-weights.txt"), n, True)[k - 1]
        counts = {m: counts[m] for m in mine}
        print(f"shard {k}/{n}: {len(counts)} class(es), {sum(counts.values())} test(s)")
    expected = sum(counts.values())
    bins = split(counts, read_weights(root / "tools" / "test-weights.txt"), jobs)
    peak = [mem_used_mb()]
    stop = threading.Event()

    def sample():
        while not stop.wait(1.0):
            peak[0] = max(peak[0], mem_used_mb())

    threading.Thread(target=sample, daemon=True).start()
    base = peak[0]
    t0 = time.perf_counter()
    with tempfile.TemporaryDirectory(prefix="test-parallel-") as tmp:
        procs = []
        for i, mods in enumerate(bins):
            log = open(os.path.join(tmp, f"{i}.log"), "w+", encoding="utf-8")
            extra = ["--record", os.path.join(tmp, f"{i}.json")] if record else []
            p = subprocess.Popen([sys.executable, os.path.abspath(__file__), "--root", str(root),
                                  *extra, "--child", *mods], cwd=root, stdout=log, stderr=subprocess.STDOUT,
                                 text=True)
            procs.append((i, mods, p, log, time.perf_counter()))
        done: dict[int, float] = {}
        while len(done) < len(procs):                    # poll: each process gets its own time
            for i, mods, p, log, started in procs:
                if i not in done and p.poll() is not None:
                    done[i] = time.perf_counter() - started
            time.sleep(0.2)
        results = []
        for i, mods, p, log, started in procs:
            log.seek(0)
            text = log.read()
            log.close()
            res = None
            for line in text.splitlines():
                if line.startswith(MARK):
                    res = json.loads(line[len(MARK):])
            results.append((i, mods, p.returncode, done[i], res, text))
        seconds: dict[str, float] = {}
        if record:
            for i in range(len(procs)):
                part = os.path.join(tmp, f"{i}.json")
                if os.path.isfile(part):
                    seconds.update(json.loads(Path(part).read_text(encoding="utf-8")))
    stop.set()
    total = time.perf_counter() - t0
    ran = skipped = bad = 0
    for i, mods, rc, took, res, text in results:
        print(f"process {i}: {took:6.1f} s  {len(mods)} class(es)")
        if res is None:
            bad += 1
            print(f"process {i} died (exit {rc}) without a result:\n{text}")
            continue
        ran += res["ran"]
        skipped += res["skipped"]
        if rc != 0 or res["failures"] or res["errors"]:
            bad += res["failures"] + res["errors"] or 1
            print(text.replace(MARK + json.dumps(res), "").rstrip())
    if record:
        n = write_weights(record, seconds, time.strftime("%Y-%m-%d"))
        print(f"weights: {n} class(es) written to {record}" if n else f"weights: nothing recorded, {record} not written")
    print(f"peak memory use: {max(peak[0] - base, 0.0) / 1024:.1f} GB above the start")
    print("-" * 70)
    print(f"Ran {ran} tests in {total:.3f}s")
    if ran != expected:
        print(f"FAILED: discovery finds {expected} tests, {ran} ran")
        return 1
    if bad:
        print(f"FAILED ({bad} problem(s))")
        return 1
    print("OK" + (f" (skipped={skipped})" if skipped else ""))
    return 0


def main(argv: list[str] | None = None) -> int:
    os.environ.setdefault("OPENBLAS_NUM_THREADS", "1")       # for the workers, as the entry points of the engine do
    ap = argparse.ArgumentParser(description="Run the unit tests in N processes.")
    ap.add_argument("--jobs", type=int, default=4, help="processes (default 4)")
    ap.add_argument("--root", default=str(Path(__file__).resolve().parent.parent),
                    help="repo root (default: the folder above tools/)")
    ap.add_argument("--shard", metavar="K/N", help="run only group K of N (1-based), for a CI matrix")
    ap.add_argument("--record-weights", metavar="FILE", help="write the seconds of each class to FILE")
    ap.add_argument("--record", metavar="FILE", help=argparse.SUPPRESS)
    ap.add_argument("--child", nargs="+", metavar="MODULE.CLASS", help=argparse.SUPPRESS)
    a = ap.parse_args(argv)
    root = Path(a.root).resolve()
    if a.child:
        return child(root, a.child, Path(a.record) if a.record else None)
    if a.jobs < 1:
        ap.error("--jobs must be 1 or more")
    shard = None
    if a.shard:
        try:
            k, n = (int(x) for x in a.shard.split("/"))
        except ValueError:
            ap.error("--shard must look like 2/3")
        if not 1 <= k <= n:
            ap.error("--shard K/N needs 1 <= K <= N")
        shard = (k, n)
    return run(root, a.jobs, shard, Path(a.record_weights) if a.record_weights else None)


if __name__ == "__main__":
    sys.exit(main())
