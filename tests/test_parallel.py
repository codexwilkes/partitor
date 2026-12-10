# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Nathan Wilkes and partitor contributors
"""Tests for fork_map and the part selection.

Needs the venv packages (numpy, opencv, pymupdf, PyYAML); without them every test
is skipped. Run with the venv interpreter:

    venv/bin/python3 -m unittest -v tests/test_parallel.py

Shared helpers: tests/support.py.
"""
import argparse
import contextlib
import io
import os
import sys
import tempfile
import time
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

from support import (  # noqa: E402,F401
    console,
    cv2,
    mock_attr,
    needs_deps,
    np,
    parallel,
    pt,
    setUpModule,
    tearDownModule,
)


@needs_deps
class TestSelection(unittest.TestCase):
    """rebuild <id> [parts]: which parts and groups a build is asked for."""

    DATA = {"parts": ["Canto", "Alto", "Tenor", "Bass Trombone", "Continuo"],
            "skip": ["Continuo"], "groups": {"Trombones": ["Tenor", "Bass Trombone"]}}

    def p(self, *words):
        return pt.parse_parts(self.DATA, list(words))

    def test_numbers_ranges_and_names(self):
        # numbers are those of the part files and of `show`: parts, then groups
        self.assertEqual(self.p("6"), ["Trombones"])
        self.assertEqual(self.p("2-3"), ["Alto", "Tenor"])
        self.assertEqual(self.p("3,1"), ["Canto", "Tenor"])              # file order, once each
        self.assertEqual(self.p("trombones"), ["Trombones"])
        self.assertEqual(self.p("Bass", "Trombone", "Alto"), ["Alto", "Bass Trombone"])
        self.assertEqual(self.p("Can"), ["Canto"])                         # a start no other name has
        self.assertEqual(self.p("Alto", "2"), ["Alto"])

    def test_all_and_everything_are_a_full_build(self):
        self.assertIsNone(self.p("all"))
        self.assertIsNone(self.p("1-4", "Trombones"))

    def test_errors_name_the_problem(self):
        for words, text in ((("7",), "no part number 7"), (("Tenorr",), "no part or group"),
                            (("T",), "more than one"), (("5",), "not extracted"),
                            (("4-2",), "backwards"), ((), "no part named")):
            with self.subTest(words=words):
                with self.assertRaises(ValueError) as cm:
                    self.p(*words)
                self.assertIn(text, str(cm.exception))

    def test_numbers_keep_not_extracted_parts(self):
        d = {**self.DATA, "skip": ["Alto"]}
        self.assertEqual(pt.parse_parts(d, ["3"]), ["Tenor"])             # NN as in the file name
        self.assertIn("2 Alto (not extracted)", pt.selection_help(d))
        self.assertIn("6 Trombones (group)", pt.selection_help(d))

    def test_page_worker_gb_grows_with_the_page(self):
        class Rect:
            def __init__(self, w, h):
                self.width, self.height = w, h

        class Page:
            def __init__(self, w, h):
                self.rect = Rect(w, h)

        doc = [Page(595, 842), Page(1224, 792), Page(100, 100)]    # A4, ledger, tiny
        a4 = pt.page_worker_gb(doc, [0], 400)
        ledger = pt.page_worker_gb(doc, [1], 400)
        self.assertTrue(0.5 < a4 < 0.8, a4)                  # measured 0.46 GB (A4, 400 dpi)
        self.assertTrue(0.9 < ledger < 1.4, ledger)          # measured 0.89 GB at twice the pixels
        self.assertEqual(pt.page_worker_gb(doc, [0, 1], 400), ledger)   # largest page decides
        self.assertEqual(pt.page_worker_gb(doc, [2], 200), parallel.PAGE_WORKER_MIN_GB)
        base = parallel.PAGE_WORKER_BASE_GB
        self.assertAlmostEqual(pt.page_worker_gb(doc, [0], 800) - base, 4 * (a4 - base))   # dpi squared

    def test_job_count(self):
        env = dict(os.environ)
        try:
            os.environ["PARTITOR_MEMORY_MAX"] = "8G"
            os.environ.pop("PARTITOR_JOBS", None)
            cpus = (len(os.sched_getaffinity(0))
                    if hasattr(os, "sched_getaffinity")
                    else (os.cpu_count() or 1))
            self.assertEqual(pt.job_count(None, 1.5, 1), 1)                  # one item: no workers
            self.assertEqual(pt.job_count("3", 1.5, 10), 3)                  # a number is taken as it is
            self.assertEqual(pt.job_count("9", 1.5, 4), 4)                   # never more than the items
            self.assertEqual(pt.job_count("1", 1.5, 10), 1)
            self.assertEqual(pt.job_count(None, 1.5, 10), max(1, min(cpus - 1, 4)))   # (8-2)/1.5
            os.environ["PARTITOR_MEMORY_MAX"] = "3G"
            self.assertEqual(pt.job_count("auto", 1.5, 10), 1)               # the cap holds one
            os.environ["PARTITOR_JOBS"] = "2"
            self.assertEqual(pt.job_count(None, 1.5, 10), 2)
            self.assertEqual(pt.parse_size("1500M"), 1500 * 1024 ** 2)
            self.assertIsNone(pt.parse_size("infinity"))
        finally:
            os.environ.clear()
            os.environ.update(env)


@needs_deps
class TestForkMap(unittest.TestCase):
    """Workers: order, replayed output, failures."""

    def run_map(self, fn, items, jobs):
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            out = list(parallel.fork_map(fn, items, jobs))
        return out, buf.getvalue()

    def setUp(self):
        self.counts = dict(pt._counts)

    def tearDown(self):
        pt._reset_counts()

    def test_results_in_order_with_their_output_and_counts(self):
        def fn(i):
            time.sleep(0.05 * (4 - i))            # the last item ends first
            pt._ok(f"item {i}")
            if i == 2:
                pt._warn("two")
            return i * i
        pt._reset_counts()
        out, text = self.run_map(fn, range(4), 3)
        self.assertEqual(out, [0, 1, 4, 9])
        self.assertEqual([l.split()[-1] for l in text.splitlines()], ["0", "1", "2", "two", "3"])
        self.assertEqual((pt._counts["pass"], pt._counts["warn"]), (4, 1))
        self.assertEqual(pt._WARNINGS, ["two"])

    def test_children_work_after_the_parent_used_opencv_threads(self):
        # A fork copies OpenCV's thread pool without its threads: a child that
        # then used OpenCV waited for ever once (cv2 setNumThreads in the child
        # of a process that had analysed before). Timing decides, so this is a
        # guard, not a proof; fork_map stops the pool in the parent before it forks.
        import signal as sg
        img = (np.random.rand(3000, 3000) * 255).astype(np.uint8)
        cv2.setNumThreads(4)
        expected_threads = cv2.getNumThreads()
        cv2.GaussianBlur(img, (0, 0), 3)                  # the parent starts the pool

        def fn(i):
            return int(cv2.GaussianBlur(img, (0, 0), 3).sum() % 7) + i * 0

        def late(*_):
            raise AssertionError("worker hangs")
        sg.signal(sg.SIGALRM, late)
        sg.alarm(60)
        try:
            out, _ = self.run_map(fn, range(3), 2)
        finally:
            sg.alarm(0)
        self.assertEqual(len(out), 3)
        self.assertEqual(cv2.getNumThreads(), expected_threads)  # pool size restored to what this build accepted

    def test_the_worker_memory_is_a_range_with_the_shared_part(self):
        """0.8.48: the peak resident size of a forked worker counts the pages it shares with the main
        process; the message gives its own memory as a range, not the peak alone."""
        saved = list(parallel._AT_FORK)
        try:
            parallel._AT_FORK.clear()
            with mock_attr(parallel, "worker_peak_mb", lambda: 1225):
                self.assertEqual(parallel.worker_memory(),
                                 "the largest peaked at 1225 MB (includes memory shared with the main process)")
                parallel._AT_FORK.extend([400 * 1024, 610 * 1024])
                self.assertEqual(parallel.worker_memory(),
                                 "the largest peaked at 1225 MB, of which up to 610 MB is shared with the "
                                 "main process: its own memory 615 MB to 1225 MB")
                parallel._AT_FORK.append(2000 * 1024)
                self.assertIn("own memory 0 MB to 1225 MB", parallel.worker_memory())
        finally:
            parallel._AT_FORK[:] = saved

    def test_each_command_counts_only_its_own_workers(self):
        """0.56.0 (P-151): a menu session runs several builds in one process; the record of the
        forks and of the child peaks starts empty for each, so `workers:` is about this one."""
        saved = list(parallel._AT_FORK), list(parallel._CHILD_PEAK)
        try:
            parallel.reset_fork_record()
            self.run_map(lambda i: bytearray(i * 1024 * 1024)[:1], [1, 40], 2)
            if hasattr(os, "wait4"):
                self.assertEqual(len(parallel._CHILD_PEAK), 2)          # one peak per child
                self.assertEqual(parallel.worker_peak_mb(), max(parallel._CHILD_PEAK) // 1024)
            parallel._CHILD_PEAK.append(900 * 1024 * 1024)              # a large worker of a build before
            parallel._AT_FORK.append(800 * 1024 * 1024)
            parallel.reset_fork_record()
            self.assertEqual((parallel._AT_FORK, parallel._CHILD_PEAK), ([], []))
            self.run_map(lambda i: i, [1, 2], 2)
            self.assertLess(parallel.worker_peak_mb() if hasattr(os, "wait4") else 0, 900 * 1024)
        finally:
            parallel._AT_FORK[:], parallel._CHILD_PEAK[:] = saved

    def test_detect_and_build_start_a_new_record(self):
        from partitor import build
        for cmd in (build.cmd_detect, build.cmd_build):
            with self.subTest(cmd=cmd.__name__):
                parallel._AT_FORK.append(1)
                with mock.patch.object(build, "workdir", side_effect=SystemExit(9)), \
                        contextlib.redirect_stdout(io.StringIO()), self.assertRaises(SystemExit):
                    cmd(argparse.Namespace(pdf="missing.pdf", out=None, pages=None))   # stops at once
                self.assertEqual(parallel._AT_FORK, [])

    def test_fork_map_records_the_main_process_at_each_fork(self):
        if parallel.rss_kb() is None:
            self.skipTest("no /proc/self/status")
        n0 = len(parallel._AT_FORK)
        out, _ = self.run_map(lambda i: i, range(3), 2)
        self.assertEqual(out, [0, 1, 2])
        self.assertEqual(len(parallel._AT_FORK) - n0, 3)
        self.assertGreater(parallel._AT_FORK[-1], 1024)            # KB: more than 1 MB

    def test_one_job_runs_here(self):
        pid = os.getpid()
        out, _ = self.run_map(lambda i: os.getpid() == pid, range(3), 1)
        self.assertEqual(out, [True] * 3)
        out, _ = self.run_map(lambda i: os.getpid() == pid, range(3), 2)
        self.assertEqual(out, [False] * 3)

    def test_a_failing_worker_raises_with_its_traceback(self):
        def fn(i):
            if i == 1:
                raise KeyError("boom")
            return i
        with self.assertRaises(RuntimeError) as cm:
            self.run_map(fn, range(3), 2)
        self.assertIn("KeyError", str(cm.exception))
        self.assertIn("item 2 of 3", str(cm.exception))

    def test_die_in_a_worker_ends_the_run(self):
        def fn(i):
            if i == 1:
                raise SystemExit(1)
            return i
        with self.assertRaises(SystemExit):
            self.run_map(fn, range(3), 2)

    def test_a_killed_worker_is_named(self):
        def fn(i):
            if i == 1:
                os.kill(os.getpid(), 9)
            return i
        with self.assertRaises(RuntimeError) as cm:
            self.run_map(fn, range(3), 2)
        self.assertIn("killed by SIGKILL", str(cm.exception))
        self.assertIn("PARTITOR_MEMORY_MAX", str(cm.exception))

    def test_a_worker_turns_progress_lines_off_in_the_console_module(self):
        # _child_run rebinds _TTY. Written as `console._TTY = False` it reaches the module
        # that console functions read; a `global _TTY` in this module would make a new
        # variable and change nothing. The parent keeps its own value.
        with mock_attr(console, "_TTY", True):
            out, _ = self.run_map(lambda i: console._TTY, range(2), 2)
            self.assertEqual(out, [False, False])
            self.assertTrue(console._TTY)

    def test_reset_counts_keeps_the_objects_that_other_modules_hold(self):
        # parallel and the script hold the console objects by name: reset in place only
        before = (id(console._counts), id(console._FAILURES), id(console._WARNINGS))
        with contextlib.redirect_stdout(io.StringIO()):
            console._fail("x")
            console._warn("y")
        console._reset_counts()
        self.assertEqual((id(console._counts), id(console._FAILURES), id(console._WARNINGS)),
                         before)
        self.assertEqual((console._counts["fail"], console._FAILURES, console._WARNINGS),
                         (0, [], []))
        self.assertIs(parallel._counts, console._counts)
        self.assertIs(parallel._FAILURES, console._FAILURES)

    def test_workers_return_page_results_and_strips(self):
        img = np.zeros((8, 40), bool)
        strip = pt.Strip(img, 0, 1, 5, 2.0, img.copy())
        staff = pt.Staff(0, 0, [1, 2, 3, 4, 5], 0, 39)
        res = pt.PageResult(0, img.shape, 2.0, 1, 0.0, 0.0, [staff], [[staff]],
                            np.full(img.shape, -1, np.int32))
        out, _ = self.run_map(lambda i: (res, strip, pt.RestRun(3, 1))[i], range(3), 2)
        self.assertIs(type(out[0]), pt.PageResult)
        self.assertIs(type(out[1]), pt.Strip)
        self.assertIs(type(out[2]), pt.RestRun)
        self.assertEqual(out[0].staves[0].lines, [1, 2, 3, 4, 5])
        self.assertTrue((out[1].img == img).all())
        self.assertEqual(type(out[1]).__module__, "partitor.model")

    def test_closing_early_stops_the_workers_and_cleans_up(self):
        def tmp_dirs():
            return {d for d in os.listdir(tempfile.gettempdir()) if d.startswith("partitor-")}
        before = tmp_dirs()
        t = time.monotonic()
        with contextlib.redirect_stdout(io.StringIO()):
            gen = parallel.fork_map(lambda i: i if i == 0 else (time.sleep(30), i)[1], range(3), 2)
            self.assertEqual(next(gen), 0)
            gen.close()                      # item 1 still sleeps: its worker is stopped
        self.assertLess(time.monotonic() - t, 5)
        self.assertEqual(tmp_dirs(), before)
