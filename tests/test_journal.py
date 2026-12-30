# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Nathan Wilkes
"""P-689: an interrupted `new` keeps the answers given (journal.py, DESIGN.md §12.11).

    venv/bin/python3 -m unittest -v tests/test_journal.py
"""
import argparse
import contextlib
import io
import json
import os
import select
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

from support import LIB, console, make_score_pdf, needs_deps, pt, setUpModule, tearDownModule  # noqa: E402,F401

sys.path.insert(0, os.path.join(os.path.dirname(HERE), "lib"))

from partitor import outfile  # noqa: E402

GIVEN = {"new.title": "Test Chorale", "new.composer": "J. H. Schein", "new.composer_short": "Schein",
         "parts.names": "A,T,B", "new.build": "n"}


class Reload(BaseException):
    """The process ends at a question (a closed terminal, a reload of the web page)."""


class JournalTest(unittest.TestCase):
    def setUp(self):
        from partitor import journal
        self.journal = journal
        self.tmp = tempfile.TemporaryDirectory()
        self.item = Path(self.tmp.name)

    def tearDown(self):
        self.journal.close()
        self.tmp.cleanup()

    def lines(self):
        return [json.loads(x) for x in (self.item / "journal.jsonl").read_text().splitlines()]

    def test_one_line_per_answer_and_a_stopped_question_only_before_another_answer(self):
        j = self.journal
        j.begin(self.item, {"start": "id: x\n"})
        j.stopped("new.title", "a")
        j.answer("new.composer", "Bach", "b")
        j.stopped("parts.names", "c")
        self.assertEqual([(e["q"], e["a"]) for e in self.lines()[1:]],
                         [("new.title", "q"), ("new.composer", "Bach")])

    def test_a_line_cut_short_is_left_out(self):
        self.journal.begin(self.item, {"start": "id: x\n"})
        self.journal.answer("new.title", "A", "a")
        with open(self.item / "journal.jsonl", "a") as fh:
            fh.write('{"q":"new.comp')
        self.assertEqual(len(self.journal.load(self.item)["answers"]), 1)

    def test_an_answer_after_a_cut_line_is_kept(self):
        j = self.journal
        j.begin(self.item, {"start": "id: x\n"})
        j.answer("new.title", "A", "a")
        with open(self.item / "journal.jsonl", "a") as fh:
            fh.write('{"q":"new.comp')
        j.close()
        j.resume(self.item, j.load(self.item))
        j.answer("new.composer", "Bach", "b")
        self.assertEqual([e["a"] for e in j.load(self.item)["answers"]], ["A", "Bach"])

    def test_a_save_outside_the_wizard_removes_the_journal(self):
        self.journal.begin(self.item, {"start": "id: x\n"})
        self.journal.saved_outside(self.item)               # the wizard itself: kept
        self.assertIsNotNone(self.journal.load(self.item))
        self.journal.close()
        self.journal.saved_outside(self.item)
        self.assertIsNone(self.journal.load(self.item))


class _Wizard(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.share = Path(self.tmp.name)
        for d in ("inbox", "library"):
            (self.share / d).mkdir()
        make_score_pdf(str(self.share / "inbox" / "chorale.pdf"))
        self.env = mock.patch.dict(os.environ, {"PARTITOR_LIBRARY": str(self.share), "PARTITOR_JOBS": "1"})
        self.env.start()

    def tearDown(self):
        self.env.stop()
        self.tmp.cleanup()

    def item(self):
        return next((self.share / "library").iterdir())

    def record(self):
        data = pt.load_item(self.item())
        return {k: v for k, v in data.items() if k not in ("created", "written_by", "analysed_by")}

    def run_(self, fn, *args, given=None, stop_after=None, stop=Reload, back_at=None, then=None):
        """fn with scripted answers -> (keys asked, output); after stop_after answers: stop.
        back_at: the first time this question is asked the answer is `<` (Back); then: answers added after it."""
        asked, buf, asked_back = [], io.StringIO(), []
        left = dict(GIVEN if given is None else given)

        def reply(q):
            asked.append(q.key)
            if q.key == "item.menu":
                return ""
            if back_at is not None and q.key == back_at and "<" not in asked_back:
                asked_back.append("<")
                left.update(then or {})
                return "<"
            if stop_after is not None and len(asked) > stop_after:
                raise stop
            return left.pop(q.key, "")
        ui = dict(console._UI)
        console._UI["ask"] = reply
        try:
            with contextlib.redirect_stdout(buf), contextlib.redirect_stderr(buf):
                try:
                    fn(*args)
                except Reload:
                    pass
        finally:
            console._UI.update(ui)
        return asked, buf.getvalue()

    def new(self, **kw):
        return self.run_(pt._engine_step, pt.cmd_new, argparse.Namespace(n="1", jobs=None), **kw)


@needs_deps
class ResumeTest(_Wizard):
    def straight(self):
        pdf = (self.share / "inbox" / "chorale.pdf").read_bytes()
        self.new()
        rec = self.record()
        shutil.rmtree(self.item())
        (self.share / "inbox" / "chorale.pdf").write_bytes(pdf)      # the same source again
        return rec

    def test_the_menu_asks_the_next_question_and_the_record_is_the_same(self):
        want = self.straight()
        asked, _ = self.new(stop_after=4)                 # pages, title, composer, short
        self.assertEqual(asked[-1], "parts.names")
        asked, out = self.run_(pt.item_menu, self.item())
        self.assertEqual(asked[0], "parts.names")
        self.assertIn("Resumed at question 4 (3 answers kept).", out)
        got = self.record()
        got["id"] = want["id"]
        self.assertEqual(got, want)
        self.assertFalse((self.item() / "journal.jsonl").exists())

    def test_reload_after_two_answers_shows_question_three(self):
        self.new(stop_after=3)                            # pages, title, composer
        asked, out = self.run_(pt.item_menu, self.item())
        self.assertEqual(asked[0], "new.composer_short")
        self.assertIn("Resumed at question 3 (2 answers kept).", out)

    def test_rebuild_resumes_too(self):
        self.new(stop_after=4, stop=KeyboardInterrupt)
        iid = pt.load_item(self.item())["id"]
        asked, _ = self.run_(pt._engine_step, pt.cmd_rebuild,
                             argparse.Namespace(id=iid, parts=[], jobs=None, build=False))
        self.assertEqual(asked[0], "parts.names")

    def test_an_answer_that_does_not_fit_stops_the_replay(self):
        self.new(stop_after=4)
        path = self.item() / "journal.jsonl"
        lines = [json.loads(x) for x in path.read_text().splitlines()]
        lines[2]["f"] = "other"                           # the composer question changed
        path.write_text("".join(json.dumps(x) + "\n" for x in lines))
        asked, out = self.run_(pt.item_menu, self.item(), stop_after=0)
        self.assertEqual(asked[0], "new.composer")
        self.assertIn("The saved answer to question 2 does not fit now (1 answer kept).", out)
        self.assertEqual(len(path.read_text().splitlines()), 2)

    def test_a_write_that_fails_keeps_the_score_file(self):
        # score.yaml was written in place by an analysis and by a resume: a full disk cut it
        self.new(stop_after=4)
        item = self.item()
        iid = pt.load_item(item)["id"]
        score = pt.item_file(item, pt.SCORE_FILE)
        before = score.read_bytes()
        full = mock.patch.object(outfile, "sync", side_effect=OSError(28, "No space left on device"))
        with full, self.assertRaises(OSError):
            self.run_(pt.cmd_rebuild, argparse.Namespace(id=iid, parts=[], jobs=None, build=False))
        self.assertEqual(score.read_bytes(), before)
        with full, self.assertRaises(OSError):
            self.run_(pt.run_detect, item, None, "T", "C D")
        self.assertEqual(score.read_bytes(), before)

    def test_a_change_by_a_command_ends_the_resume(self):
        self.new(stop_after=4)
        iid = pt.load_item(self.item())["id"]
        self.run_(pt._engine_step, pt.cmd_set,
                  argparse.Namespace(id=iid, pairs=["gap=11"], build=False))
        asked, _ = self.run_(pt.item_menu, self.item())
        self.assertEqual(asked, ["item.menu"])
        self.assertEqual(pt.load_item(self.item())["layout"]["gap"], 11.0)

    def test_an_item_without_a_journal_opens_its_menu_as_before(self):
        self.new(stop_after=4)
        (self.item() / "journal.jsonl").unlink()
        asked, _ = self.run_(pt.item_menu, self.item())
        self.assertEqual(asked, ["item.menu"])


@needs_deps
class BackTest(_Wizard):
    """P-406: `<` (the Back button) takes the last answer back."""

    def test_back_after_the_composer_asks_the_composer_again_and_the_record_is_the_straight_one(self):
        pdf = (self.share / "inbox" / "chorale.pdf").read_bytes()
        asked, out = self.new(back_at="new.composer_short", then={"new.composer": "J. S. Bach"})
        self.assertEqual(asked[1:7], ["new.title", "new.composer", "new.composer_short",     # the 3rd answer is `<`
                                      "new.composer", "new.composer_short", "parts.names"])
        self.assertIn("back:  the last answer is taken back", out)
        got = self.record()
        self.assertEqual((got["title"], got["composer"]), ("Test Chorale", "J. S. Bach"))
        self.assertFalse((self.item() / "journal.jsonl").exists())
        shutil.rmtree(self.item())
        (self.share / "inbox" / "chorale.pdf").write_bytes(pdf)
        self.new(given={**GIVEN, "new.composer": "J. S. Bach"})            # the same answers, no Back
        want = self.record()
        got["id"] = want["id"]
        self.assertEqual(got, want)

    def test_back_at_the_first_question_of_the_journal_says_so_and_asks_again(self):
        asked, out = self.new(back_at="new.title")
        self.assertEqual(asked[1:4], ["new.title", "new.title", "new.composer"])
        self.assertIn("There is no earlier answer to take back.", out)

    def test_a_back_after_a_resume_works_too(self):
        self.new(stop_after=4)                                      # pages, title, composer, short
        asked, _ = self.run_(pt.item_menu, self.item(), back_at="parts.names", then={"new.composer_short": "Bach"})
        self.assertEqual(asked[:3], ["parts.names", "new.composer_short", "parts.names"])


@needs_deps
class JoinedSystemJournalTest(unittest.TestCase):
    """The question of a joined system (Enter refused, then the numbers) keeps one journal line for each answer."""

    def test_a_refused_enter_and_the_numbers_are_two_lines(self):
        from partitor import journal
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.addCleanup(journal.close)
        item = Path(tmp.name) / "2026-001-x"
        item.mkdir()
        pt.save_item(item, {"id": "2026-001", "slug": "x", "parts": ["S", "A"], "system_joins": ["p1:2"],
                            "systems": [{"id": "p1.s1", "staves": 4, "map": ["?"] * 4, "suggest": ["S", "A", "S", "A"],
                                         "why": "joined systems"}]})
        journal.begin(item, {"start": "id: x\n"})
        replies = iter(["", "1 2 1 2"])
        ui = dict(console._UI)
        console._UI["ask"] = lambda q: next(replies)
        try:
            with contextlib.redirect_stdout(io.StringIO()):
                self.assertTrue(pt.choose_maps(item))
        finally:
            console._UI.update(ui)
        self.assertEqual([e["q"] for e in journal.load(item)["answers"]], ["parts.staff_numbers"] * 2)
        self.assertEqual([e["a"] for e in journal.load(item)["answers"]], ["", "1 2 1 2"])
        self.assertEqual(pt.load_item(item)["systems"][0]["map"], ["S", "A", "S", "A"])


class BackUnitTest(unittest.TestCase):
    def setUp(self):
        from partitor import journal
        self.journal = journal
        self.tmp = tempfile.TemporaryDirectory()
        self.item = Path(self.tmp.name)

    def tearDown(self):
        self.journal.close()
        self.tmp.cleanup()

    def test_can_back_and_back_one_take_the_last_answer_out(self):
        j = self.journal
        self.assertFalse(j.can_back())
        j.begin(self.item, {"start": "id: x\n"})
        self.assertTrue(j.active())
        self.assertFalse(j.can_back())
        self.assertIsNone(j.back_one())
        j.answer("new.title", "A", "a")
        j.answer("new.composer", "B", "b")
        self.assertTrue(j.can_back())
        self.assertEqual(j.back_one(), "new.composer")
        self.assertEqual([e["q"] for e in j.load(self.item)["answers"]], ["new.title"])
        self.assertEqual(j.back_one(), "new.title")
        self.assertEqual(j.load(self.item)["answers"], [])
        self.assertFalse(j.can_back())

    def test_ask_raises_back_only_while_a_journal_has_an_answer(self):
        j = self.journal
        seen = []

        def reply(q):
            seen.append(q.back)
            return "<" if len(seen) < 3 else "x"
        ui = dict(console._UI)
        console._UI["ask"] = reply
        try:
            self.assertEqual(console.ask("p", key="k"), "<")                  # no journal: an ordinary answer
            j.begin(self.item, {"start": "id: x\n"})
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                self.assertEqual(console.ask("p", key="k"), "x")              # the first: nothing to take back, asked again
            self.assertIn("no earlier answer", buf.getvalue())
            j.answer("k", "y", "f")
            seen.clear()
            console._UI["ask"] = lambda q: (seen.append(q.back), "<")[1]
            with self.assertRaises(console.Back):
                console.ask("p", key="k")
            self.assertEqual(seen, [True])
        finally:
            console._UI.update(ui)
        self.assertNotIsInstance(console.Back(), Exception)                  # an error handler does not swallow it


def waits_for_input(pid: int, before: "tuple | None") -> "tuple[bool, tuple | None]":
    """waits_for_input -> (the process sleeps and used no processor time since `before`, the state for the next call). Linux
    only: without /proc the answer is always True (the silence of the output must do). A program that works, or that a busy
    computer does not let run, is in state R (or D for the disk); one that waits for a child process has a child."""
    try:
        with open(f"/proc/{pid}/stat", encoding="ascii", errors="replace") as f:
            field = f.read().rpartition(")")[2].split()
        with open(f"/proc/{pid}/task/{pid}/children", encoding="ascii") as f:
            child = bool(f.read().split())
    except OSError:
        return True, None
    now = (field[11], field[12])                          # utime, stime
    return field[0] == "S" and not child and now == before, now


class WaitsForInputTest(unittest.TestCase):
    @unittest.skipUnless(os.path.exists("/proc/self/stat"), "needs /proc")
    def test_a_silent_program_that_works_does_not_wait_for_input(self):
        code = "import time\nprint('x', flush=True)\nt = time.time()\nwhile time.time() - t < 1.5: pass\ninput()"
        with subprocess.Popen([sys.executable, "-c", code], stdin=subprocess.PIPE, stdout=subprocess.PIPE) as p:
            p.stdout.readline()
            t0, seen, state = time.monotonic(), [], None
            while time.monotonic() - t0 < 10 and True not in seen:
                time.sleep(0.2)
                ok, state = waits_for_input(p.pid, state)
                seen.append(ok)
            waited = time.monotonic() - t0
            p.communicate(b"\n")
        self.assertTrue(seen[-1])
        self.assertGreater(waited, 1.3)                   # silent for 1.5 s, but it worked


@needs_deps
@unittest.skipUnless(os.name == "posix", "needs a terminal")
class TerminalTest(_Wizard):
    """Ctrl-C at a real terminal, then `partitor rebuild`."""

    def drive(self, args, script, end=None):
        """script: (text to wait for, keys to send). -> the whole output."""
        import pty
        pid, fd = pty.fork()
        if pid == 0:
            os.execv(sys.executable, [sys.executable, os.path.join(LIB, "partitor-engine"), *args])
        out, done = b"", 0
        limit = time.monotonic() + 240      # no output for 240 s: the program hangs (a busy machine slows it, it does not stop it)
        last = time.monotonic()        # when the output last grew
        state = None
        try:
            while time.monotonic() < limit:
                # keys go out when the prompt text is there, the program has stopped writing, and it sleeps (it waits
                # for input): under load the text can come long before the program reads, and a Ctrl-C then
                # would interrupt the step before the answer is kept
                asleep, state = waits_for_input(pid, state)
                if script and script[0][0].encode() in out[done:] and time.monotonic() - last >= 0.5 and asleep:
                    done = len(out)
                    os.write(fd, script.pop(0)[1])
                if select.select([fd], [], [], 0.2)[0]:
                    try:
                        chunk = os.read(fd, 4096)
                    except OSError:
                        break
                    if not chunk:
                        break
                    out += chunk
                    last = time.monotonic()
                    limit = last + 240
        finally:
            with contextlib.suppress(ProcessLookupError):
                if time.monotonic() >= limit:
                    os.kill(pid, 9)
            os.waitpid(pid, 0)
            os.close(fd)
        self.assertEqual(script, [], out.decode(errors="replace")[-2000:])
        return out.decode(errors="replace")

    def test_ctrl_c_after_three_answers_then_question_four(self):
        out = self.drive(["new", "1"], [("pages (", b"\n"), ("title [", b"Test Chorale\n"),
                                        ("composer, full", b"J. H. Schein\n"),
                                        ("composer, short", b"Schein\n"), ("change", b"\x03")])
        self.assertIn("Continue: partitor rebuild", out)
        iid = pt.load_item(self.item())["id"]
        out = self.drive(["rebuild", iid], [("change", b"\x03")])
        self.assertIn("Resumed at question 4 (3 answers kept).", out)
        data = pt.load_item(self.item())
        self.assertEqual((data["title"], data["composer"]), ("Test Chorale", "J. H. Schein"))


if __name__ == "__main__":
    unittest.main()
