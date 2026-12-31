# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Nathan Wilkes
"""Tests for the browser pack (platforms/browser/partitor_browser). They run on Linux with mocks:
fake `js` and `pyodide.ffi` modules stand for Pyodide; no browser is needed.
tests/test_packs.py loads them.

    venv/bin/python3 -m unittest -v tests/test_packs.py
"""
import json
import math
import io
import os
import re
import shutil
import subprocess
import sys
import types
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[3]
FORMS_JS = (ROOT / "platforms" / "browser" / "web" / "forms.js").read_text(encoding="utf-8")     # the answers of the forms
for p in (ROOT / "lib", ROOT / "platforms" / "browser"):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

from partitor import hooks  # noqa: E402
from partitor_browser import pack  # noqa: E402

try:
    import numpy as np
except ImportError:                                  # the tests that need it skip
    np = None


def fake_pyodide(ocr=None, version=None, ask=None, event=None, langs=None):
    """fake_pyodide -> sys.modules entries for `js` (the worker's globals) and `pyodide.ffi`."""
    js = types.ModuleType("js")
    if ask is not None:
        js.partitorAsk = ask
    if event is not None:
        js.partitorEvent = event
    if ocr is not None:
        js.partitorOcr = ocr
    if version is not None:
        js.partitorOcrVersion = lambda: version
    if langs is not None:
        js.partitorOcrLangs = lambda: langs
    ffi = types.ModuleType("pyodide.ffi")
    ffi.to_js = lambda v: ("to_js", bytes(v))
    pyo = types.ModuleType("pyodide")
    pyo.ffi = ffi
    return mock.patch.dict(sys.modules, {"js": js, "pyodide": pyo, "pyodide.ffi": ffi})


class PackShapeTests(unittest.TestCase):
    def test_pack_fits_the_core(self):
        self.assertEqual(pack.API, hooks.API)
        self.assertTrue(set(pack.HOOKS) <= set(hooks.HOOKS))
        for name in pack.HOOKS:
            self.assertTrue(callable(getattr(pack, name)), name)

    def test_pack_says_no_fork(self):
        self.assertIn("can_fork", pack.HOOKS)
        self.assertFalse(pack.can_fork())                       # Pyodide has os.fork; it cannot work
        try:
            hooks.install(pack)
            from partitor import parallel
            self.assertFalse(hooks.can_fork())
            got = list(parallel.fork_map(lambda x: os.getpid(), [1, 2], 2))   # in this process
            self.assertEqual(got, [os.getpid(), os.getpid()])
        finally:
            hooks.uninstall()

    def test_pack_names_the_ocr_hooks(self):
        self.assertIn("ocr_runner", pack.HOOKS)
        self.assertIn("ocr_id", pack.HOOKS)
        self.assertNotIn("tesseract_path", pack.HOOKS)          # no program in a browser

    def test_install_and_uninstall(self):
        try:
            hooks.install(pack)
            self.assertIs(hooks.PACK, pack)
            self.assertEqual(hooks.default_library(), "/partitor")
            self.assertIn("Reload the page", hooks.setup_hint())
        finally:
            hooks.uninstall()
        self.assertIsNone(hooks.PACK)


class ValueTests(unittest.TestCase):
    def test_library_is_the_idbfs_folder_not_lib(self):
        self.assertEqual(pack.default_library(), "/partitor")
        self.assertFalse(pack.default_library().startswith("/lib"))

    def test_memory_is_a_fixed_two_gib(self):
        self.assertEqual(pack.available_memory(), 2 << 30)
        self.assertLess(pack.available_memory(), 4 << 30)       # below the wasm32 limit

    def test_console_init_does_nothing(self):
        self.assertIsNone(pack.console_init())


class OcrHookTests(unittest.TestCase):
    def test_without_pyodide_there_is_no_ocr(self):
        with mock.patch.dict(sys.modules, {"js": None}):
            self.assertIsNone(pack.ocr_runner())
            self.assertIsNone(pack.ocr_id())

    def test_without_the_bridge_there_is_no_ocr(self):
        with fake_pyodide():
            self.assertIsNone(pack.ocr_runner())
            self.assertIsNone(pack.ocr_id())

    def test_ocr_langs_come_from_the_bridge(self):
        self.assertIn("ocr_langs", pack.HOOKS)
        with mock.patch.dict(sys.modules, {"js": None}):
            self.assertIsNone(pack.ocr_langs())
        with fake_pyodide():
            self.assertIsNone(pack.ocr_langs())                   # no bridge
        with fake_pyodide(ocr=lambda *a: ""):
            self.assertEqual(pack.ocr_langs(), ["eng"])           # a bridge that does not say: English
        with fake_pyodide(ocr=lambda *a: "", langs=["eng", "deu"]):
            self.assertEqual(pack.ocr_langs(), ["eng", "deu"])

    def test_id_names_the_tesseract_version(self):
        with fake_pyodide(ocr=lambda *a: "", version="5.1.0-284-g9c08"):
            self.assertEqual(pack.ocr_id(), "tesseract.js-core 5.1.0-284-g9c08")

    @unittest.skipIf(np is None, "numpy is missing")
    def test_runner_sends_bytes_width_height_and_digits(self):
        calls = []

        def ocr(data, w, h, digits):
            calls.append((data, w, h, digits))
            return "Tenore I"
        gray = np.full((3, 5), 255, dtype=np.uint8)
        gray[1, 2] = 0
        with fake_pyodide(ocr=ocr, version="5.1.0"):
            run = pack.ocr_runner()
            self.assertEqual(run(gray, False), "Tenore I")
            run(gray, 1)
        data, w, h, digits = calls[0]
        self.assertEqual((w, h, digits), (5, 3, False))
        self.assertEqual(data, ("to_js", gray.tobytes()))
        self.assertIs(calls[1][3], True)

    @unittest.skipIf(np is None, "numpy is missing")
    def test_runner_sends_the_languages_only_when_they_are_not_english(self):
        calls = []
        gray = np.full((3, 5), 255, dtype=np.uint8)
        with fake_pyodide(ocr=lambda *a: calls.append(a) or "x", version="5.1.0"):
            run = pack.ocr_runner()
            run(gray, False)
            run(gray, False, "eng")
            run(gray, False, "eng+deu")
        self.assertEqual([len(c) for c in calls], [4, 4, 5])          # an older bridge call stays as it was
        self.assertEqual(calls[2][4], "eng+deu")

    @unittest.skipIf(np is None, "numpy is missing")
    def test_runner_result_is_text(self):
        with fake_pyodide(ocr=lambda *a: 12, version="5.1.0"):
            self.assertEqual(pack.ocr_runner()(np.zeros((2, 2), np.uint8), True), "12")


class QuestionHookTests(unittest.TestCase):
    """The question protocol in the browser: the pack's ask_handler and event_handler call the
    worker's partitorAsk and partitorEvent (DESIGN.md §12.6)."""

    def setUp(self):
        from partitor import console
        self.console = console
        self.addCleanup(pack.BEFORE_ASK.clear)
        self.addCleanup(pack.ON_EVENT.clear)

    def question(self):
        return self.console.Question("pages", "  pages [1-9]: ", "1-9", "new.pages", "range")

    def test_without_the_worker_the_questions_go_to_input(self):
        with mock.patch.dict(sys.modules, {"js": None}):
            self.assertIsNone(pack.ask_handler())
            self.assertIsNone(pack.event_handler())
        with fake_pyodide():                                # Pyodide, but not the worker
            self.assertIsNone(pack.ask_handler())
            self.assertIsNone(pack.event_handler())

    def test_ask_sends_the_question_as_json_after_the_before_functions(self):
        sent, order = [], []
        pack.BEFORE_ASK.append(lambda q: order.append(("before", q.key)))
        with fake_pyodide(ask=lambda j: (order.append(("ask", None)), sent.append(j), "8-9")[-1]):
            self.assertEqual(pack.ask_handler()(self.question()), "8-9")
        self.assertEqual(order, [("before", "new.pages"), ("ask", None)])
        self.assertEqual(json.loads(sent[0])["key"], "new.pages")
        self.assertEqual(json.loads(sent[0])["text"], "  pages [1-9]: ")

    def test_a_failing_before_function_does_not_stop_the_question(self):
        pack.BEFORE_ASK.append(lambda q: 1 / 0)
        with fake_pyodide(ask=lambda j: "y"), mock.patch("sys.stdout", new_callable=__import__("io").StringIO) as o:
            self.assertEqual(pack.ask_handler()(self.question()), "y")
        self.assertIn("before the question", o.getvalue())

    def test_no_page_is_the_end_of_input(self):
        with fake_pyodide(ask=lambda j: None):
            with self.assertRaises(EOFError):
                pack.ask_handler()(self.question())

    def test_events_go_to_on_event_then_to_the_worker(self):
        got, sent = [], []
        pack.ON_EVENT.append(lambda k, d: got.append((k, d)))
        with fake_pyodide(event=lambda k, j: sent.append((k, json.loads(j)))):
            pack.event_handler()("analysis", {"page": 3, "step": 1, "steps": 2})
        self.assertEqual(got, [("analysis", {"page": 3, "step": 1, "steps": 2})])
        self.assertEqual(sent, got)

    def test_the_pack_answers_through_console_ask(self):
        from partitor import cli_main
        ui = dict(self.console._UI)
        self.addCleanup(self.console._UI.update, ui)
        self.addCleanup(hooks.uninstall)
        with fake_pyodide(ask=lambda j: "", event=lambda k, j: None):
            hooks.install(pack)
            cli_main.apply_pack()
            with mock.patch("builtins.input", side_effect=AssertionError("input() used")):
                self.assertEqual(self.console.ask("pages", "1-9", key="new.pages"), "1-9")


@unittest.skipIf(np is None, "numpy is missing")
class ApplyPackTests(unittest.TestCase):
    """The pack's runner reaches vision.ocr_line through cli_main.apply_pack."""

    def setUp(self):
        from partitor import cli_main, library, vision
        self.cli_main, self.library, self.vision = cli_main, library, vision
        self.tess = dict(vision._TESS)
        self.lib = library.LIBRARY_DEFAULT

    def tearDown(self):
        hooks.uninstall()
        self.vision._TESS.clear()
        self.vision._TESS.update(self.tess)
        self.library.LIBRARY_DEFAULT = self.lib

    def test_ocr_line_uses_the_bridge(self):
        seen = []
        ink = np.zeros((4, 6), dtype=bool)
        ink[1:3, 1:5] = True
        with fake_pyodide(ocr=lambda d, w, h, digits: seen.append((w, h, digits)) or " 42 ", version="5.1.0"):
            hooks.install(pack)
            self.cli_main.apply_pack()
            self.assertEqual(self.vision.ocr_line(ink, digits=True), "42")
        self.assertEqual(seen, [(46, 44, True)])                   # 20 px of paper on each side
        self.assertEqual(self.vision._TESS["id"], "tesseract.js-core 5.1.0")
        self.assertEqual(self.library.LIBRARY_DEFAULT, "/partitor")


class EntryTests(unittest.TestCase):
    def setUp(self):
        from partitor_browser import entry
        self.entry = entry
        env = mock.patch.dict(os.environ, {}, clear=False)
        env.start()
        self.addCleanup(env.stop)
        os.environ.pop("PARTITOR_JOBS", None)
        os.environ.pop("PARTITOR_CACHE", None)
        argv = mock.patch.object(sys, "argv", ["x"])
        argv.start()
        self.addCleanup(argv.stop)
        self.addCleanup(hooks.uninstall)

    def run_main(self, effect):
        seen = {}

        def fake_main():
            seen.update(pack=hooks.PACK, argv=list(sys.argv), jobs=os.environ.get("PARTITOR_JOBS"),
                        cache=os.environ.get("PARTITOR_CACHE"))
            return effect()
        with mock.patch.object(self.entry.cli_main, "main", side_effect=fake_main):
            rc = self.entry.run("new", "1")
        return rc, seen

    def test_run_installs_the_pack_and_sets_one_job(self):
        rc, seen = self.run_main(lambda: 0)
        self.assertEqual(rc, 0)
        self.assertIs(seen["pack"], pack)
        self.assertEqual(seen["argv"], ["partitor", "new", "1"])
        self.assertEqual(seen["jobs"], "1")
        self.assertIsNone(seen["cache"])                    # the engine's default: the cache is on

    def test_run_keeps_a_cache_setting(self):
        os.environ["PARTITOR_CACHE"] = "0"
        _, seen = self.run_main(lambda: 0)
        self.assertEqual(seen["cache"], "0")

    def test_run_sets_one_job_over_a_setting(self):
        os.environ["PARTITOR_JOBS"] = "4"
        _, seen = self.run_main(lambda: 0)
        self.assertEqual(seen["jobs"], "1")

    def test_run_returns_the_exit_code_of_system_exit(self):
        def die():
            raise SystemExit(2)
        self.assertEqual(self.run_main(die)[0], 2)

        def done():
            raise SystemExit(None)
        self.assertEqual(self.run_main(done)[0], 0)

        def msg():
            raise SystemExit("bad")
        self.assertEqual(self.run_main(msg)[0], 1)

    def test_warm_does_one_step_a_call_and_says_when_none_is_left(self):
        done = []
        steps = tuple((lambda n=n: done.append(n)) for n in range(3))
        with mock.patch.multiple(self.entry, WARM_STEPS=steps, _warmed=0):
            self.assertEqual([self.entry.warm() for _ in range(5)], [True, True, False, False, False])
        self.assertEqual(done, [0, 1, 2])                    # each step once, in order

    def test_a_warm_step_that_fails_is_not_done_again(self):
        done = []

        def bad():
            done.append("bad")
            raise RuntimeError("no font")
        with mock.patch.multiple(self.entry, WARM_STEPS=(bad, lambda: done.append("next")), _warmed=0):
            with self.assertRaises(RuntimeError):
                self.entry.warm()
            self.assertFalse(self.entry.warm())
        self.assertEqual(done, ["bad", "next"])

    def test_the_first_warm_step_installs_the_pack_before_its_values_are_applied(self):
        with mock.patch.object(self.entry.cli_main, "apply_pack", side_effect=lambda: self.assertIs(hooks.PACK, pack)) as ap, \
                mock.patch.object(self.entry, "_warmed", 0):
            self.assertTrue(self.entry.warm())
        ap.assert_called_once_with()

    def test_run_twice_in_one_python(self):
        self.assertEqual(self.run_main(lambda: 0)[0], 0)
        self.assertEqual(self.run_main(lambda: 3)[0], 3)
        self.assertIs(hooks.PACK, pack)


class WebFileTests(unittest.TestCase):
    """The worker and the bridge keep the settings of the Linux OCR and of the spike."""
    WEB = ROOT / "platforms" / "browser" / "web"

    def test_bridge_reads_one_line_with_the_digit_whitelist(self):
        js = (self.WEB / "ocr-bridge.js").read_text(encoding="utf-8")
        self.assertIn("SetPageSegMode(7)", js)
        self.assertIn('"0123456789"', js)
        self.assertIn("SetImage(p, w, h, 1, w)", js)

    def test_bridge_loads_a_tesseract_for_each_language_set_once_and_the_worker_all_five_files(self):
        js = (self.WEB / "ocr-bridge.js").read_text(encoding="utf-8")
        self.assertIn("partitorOcrLangs", js)
        self.assertIn("apis.get(langs)", js)                       # one api per set, made on first use
        self.assertIn('langs || "eng"', js)                        # bar numbers and English: the English api
        worker = (self.WEB / "worker.js").read_text(encoding="utf-8")
        for lang in ("eng", "deu", "lat", "ita", "fra"):
            self.assertIn(lang, worker)
        self.assertIn('fetchBytes("eng.traineddata")', worker)

    def test_the_page_has_a_back_button_that_sends_the_answer_less_than(self):
        """P-406: the Back button shows when the question says `back` (an answer of the new score can be taken back)."""
        html = (self.WEB / "index.html").read_text(encoding="utf-8")
        self.assertIn('id="qback"', html)
        self.assertIn('$("qback").onclick = () => answer("<");', html)
        self.assertIn('$("qbackrow").hidden = !(q && q.back);', html)
        from partitor import console
        q = console.Question("p", "p: ", back=True)
        self.assertTrue(__import__("json").loads(q.to_json())["back"])
        self.assertFalse(__import__("json").loads(console.Question("p", "p: ").to_json())["back"])

    def test_a_browser_too_old_for_pyodide_gets_a_plain_message(self):
        probe = "<script data-probe>self.partitorSyntaxOk = class { static { } };"
        for name in ("index.html", "dev.html"):
            html = (self.WEB / name).read_text(encoding="utf-8")
            self.assertIn(probe, html, name)
            check = html.index("if (!self.partitorSyntaxOk) {")
            self.assertLess(html.index(probe), html.index('<script src="ask.js'), name)   # the probe runs first
            self.assertLess(check, html.index("if (!self.crossOriginIsolated)"), name)
            self.assertLess(check, html.index("new Worker("), name)                         # no engine start
            block = html[check:html.index("}", check)]
            self.assertIn("too old for partitor", block, name)
            self.assertIn("Safari 16.4", block, name)
            self.assertIn("throw new Error(", block, name)
        asm = ROOT / "platforms" / "browser" / "dist" / "pyodide.asm.js"
        if asm.exists():                         # the reason: Pyodide's own code has class static blocks
            self.assertRegex(asm.read_text(encoding="utf-8", errors="replace"), r"class extends Error\{static\{")

    def test_worker_mounts_the_library_at_partitor_and_runs_the_entry(self):
        js = (self.WEB / "worker.js").read_text(encoding="utf-8")
        self.assertIn('py.FS.mount(py.FS.filesystems.IDBFS, {}, "/partitor")', js)
        self.assertIn('py.pyimport("partitor_browser.entry")', js)
        self.assertIn("entry.run(", js)
        self.assertIn("entry.setup_page(", js)
        self.assertIn("Atomics.wait", js)
        for f in ('"ocr-bridge.js" + V', '"build.json" + V', '"engine.zip" + V'):   # no old copies
            self.assertIn(f, js)
        html = (self.WEB / "dev.html").read_text(encoding="utf-8")
        self.assertIn('new Worker("worker.js?v=__BUILD__" + workerQuery)', html)
        self.assertNotRegex(js, r"https?://")                     # every file from the same origin

    @unittest.skipIf(shutil.which("node") is None, "needs node")
    def test_question_context_is_the_paragraph_before_the_prompt(self):
        prompt = "  part number for each of the 3 staves (Enter = suggestion): "
        cases = [
            ("result of [3/9]\n\n  [4/9] p9.s1: source page 9\n   3 staves\n   suggestion: Tenore (= 3 0 8)\n"
             + prompt, prompt, "  [4/9] p9.s1: source page 9\n   3 staves\n   suggestion: Tenore (= 3 0 8)"),
            ("".join(f"line {i}\n" for i in range(30)) + "menu key: ", "menu key: ",
             "\n".join(f"line {i}" for i in range(18, 30))),          # at most 12 lines
            ("title [T]: ", "title [T]: ", ""),
            ("text\n\n\n", "", "text"),                                  # empty lines at the end
        ]
        script = ("const {askContext} = require(process.argv[1]); const cases = JSON.parse(process.argv[2]);"
                  "console.log(JSON.stringify(cases.map(c => askContext(c[0], c[1]))));")
        r = subprocess.run(["node", "-e", script, str(self.WEB / "ask.js"), json.dumps(cases)],
                           capture_output=True, text=True, timeout=60)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(json.loads(r.stdout), [c[2] for c in cases])

    @unittest.skipIf(shutil.which("node") is None, "needs node")
    def test_output_box_hides_the_lines_that_the_question_box_shows(self):
        menu = "partitor 0.21.0\n  11  2026-11-0011 · Grillo\n  q quit\n  > [q]: "
        cases = [
            (menu, "partitor 0.21.0\n  11  2026-11-0011 · Grillo\n  q quit", "  > [q]: ", ""),
            ("old\n\n[4/9] p9\n   suggestion: 3 0 8\nnumbers: ", "[4/9] p9\n   suggestion: 3 0 8", "numbers: ",
             "old"),
            ("a\nb\ntitle [T]: ", "", "title [T]: ", "a\nb\ntitle [T]: "),          # no context: all stays
            ("a\nb\nc\nq: ", "x", "q: ", "a\nb\nc\nq: "),                           # not at the end: all stays
        ]
        script = ("const {withoutContext} = require(process.argv[1]); const cases = JSON.parse(process.argv[2]);"
                  "console.log(JSON.stringify(cases.map(c => withoutContext(c[0], c[1], c[2]))));")
        r = subprocess.run(["node", "-e", script, str(self.WEB / "ask.js"), json.dumps(cases)],
                           capture_output=True, text=True, timeout=60)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(json.loads(r.stdout), [c[3] for c in cases])
        html = (self.WEB / "dev.html").read_text(encoding="utf-8")
        self.assertIn('<script src="ask.js?v=__BUILD__"></script>', html)
        self.assertIn('$("log").textContent = withoutContext(logText, d.context || "", d.ask);', html)
        answer = html[html.index('$("q").onsubmit'):]
        self.assertIn('$("log").textContent = logText; $("log").hidden = false;',
                      answer[:answer.index("};")])                                  # the answer brings them back
        self.assertIn('$("log").hidden = !$("log").textContent;', html)              # empty: the question moves up

    def test_worker_works_ahead_while_a_question_waits(self):
        js = (self.WEB / "worker.js").read_text(encoding="utf-8")
        loop = js[js.index("function waitAnswer(msg)"):js.index("const answerText")]
        self.assertLess(loop.index("Atomics.load(flag, 0) === 0 && idleStep()"), loop.index("Atomics.wait(flag, 0, 0)"))
        # no answer is undefined (None in Python); a null would be jsnull, which is not None
        self.assertIn("Atomics.load(flag, 0) === 0 ? undefined : answerText(flag)", js)
        self.assertIn("if (ans === null) return undefined;", js)
        for name in ("index.html", "dev.html"):
            html = (self.WEB / name).read_text(encoding="utf-8")
            self.assertIn("if (d.proofPage) showPage(d.proofPage);", html, name)
            self.assertIn("title === proofTitle", html, name)               # a picture of another score is not shown

    def test_worker_and_page_speak_the_question_protocol(self):
        js = (self.WEB / "worker.js").read_text(encoding="utf-8")
        self.assertIn("self.partitorAsk = json =>", js)
        self.assertIn("postMessage({event: {kind, data: JSON.parse(json)}});", js)
        self.assertIn("self.partitorEvent = (kind, json) => {", js)
        self.assertIn('out(q.text + ans + "\\n")', js)                       # the log reads as a terminal
        html = (self.WEB / "dev.html").read_text(encoding="utf-8")
        self.assertIn("if (d.event) onEvent(d.event);", html)
        self.assertIn('if (kind === "analysis")', html)
        self.assertIn('<progress id="pg"', html)
        ask = html[html.index("if (d.ask !== undefined)"):html.index("if (d.error)")]
        self.assertIn('$("pg").hidden = true;', ask)                         # no stale bar at a question
        self.assertIn("showChoices(d.question);", html)
        self.assertIn('$("q").requestSubmit()', html)                         # a choice answers at once
        r = subprocess.run(["node", "--check", str(self.WEB / "worker.js")], capture_output=True, text=True) \
            if shutil.which("node") else None
        if r is not None:
            self.assertEqual(r.returncode, 0, r.stderr)

    def test_musician_page_uses_the_question_protocol(self):
        html = (self.WEB / "index.html").read_text(encoding="utf-8")
        self.assertIn('new Worker("worker.js?v=__BUILD__" + workerQuery)', html)
        rest = html.replace('href="https://partitor.ca/faq/"', "")  # the help link loads nothing
        self.assertNotRegex(rest, r"https?://")                              # every file from the same origin
        self.assertNotRegex(FORMS_JS, r"https?://")
        self.assertNotIn("innerHTML = `<h3>${it", html)                       # titles go through esc()
        self.assertIn("${esc(it.title || it.folder)}", html)
        self.assertIn('auto = [{key: "library.menu", form: "open", answer: it.id}, {key: "library.menu", answer: "q"}];', html)
        self.assertIn("const next = nextAnswer(auto, q); auto = next.auto;", html)
        self.assertIn("if (left.length && q && left[0].key === q.key && (left[0].prompt === undefined || left[0].prompt === q.prompt))", FORMS_JS)
        self.assertIn("if (next.answer !== null) { answer(next.answer); return; }", html)
        self.assertIn('$("stop").onclick = stopHere;', html)
        self.assertIn("start({partsZip: it.folder}", html)
        self.assertIn('if (kind === "analysis")', html)
        self.assertIn('$("qt").textContent = menu ? "Choose what to do next:"', html)  # not the bare ">"
        self.assertIn('$("ok").hidden = !!(yn || menu || only);', html)          # 0.50.0: a choice question has no box
        self.assertIn('${it.composer ? esc(it.composer) + " · " : ""}', html)
        self.assertNotIn("invited", html)
        self.assertIn('<header><h1>partitor</h1></header>', html)  # no A-, A+ or ?
        for gone in ('id="smaller"', 'id="bigger"', 'class="fsz"', 'class="btn help"'):
            self.assertNotIn(gone, html)
        self.assertIn('localStorage.removeItem("partitor-app-font-px")', html)    # a size kept from before goes
        self.assertIn('<a href="https://partitor.ca/faq/" target="_blank" rel="noopener">help</a></footer>', html)
        js = html[html.index("<script>") + 8:html.index("</script>")]
        if shutil.which("node"):
            r = subprocess.run(["node", "--check", "--input-type=commonjs", "-"], input=js, capture_output=True,
                               text=True, timeout=60)
            self.assertEqual(r.returncode, 0, r.stderr)

    def test_the_buttons_of_the_bar_form_rows_do_not_touch(self):
        html = (self.WEB / "index.html").read_text(encoding="utf-8")
        self.assertIn("#bars li { margin: var(--sp-1) 0; }", html)

    def test_musician_page_shows_the_default_in_the_box(self):
        html = (self.WEB / "index.html").read_text(encoding="utf-8")
        self.assertIn('$("a").placeholder = def && q.key === "new.pages" ? `${def} (all pages)` : def; $("qhint").hidden = !def;',
                      html)
        self.assertIn("#a::placeholder { font-style: italic;", html)
        self.assertNotIn("qdef", html)
        self.assertIn('<script src="ask.js?v=__BUILD__"></script>', html)
        self.assertIn('$("qc").textContent = menu ? "" : words(context);', html)
        self.assertIn("const words = t => places(pageText(t))", html)
        self.assertIn("pageText(q.prompt)", html)
        self.assertIn("const ask = splitQuestion(", html)
        self.assertIn('<ul id="qnotes"></ul>', html)
        self.assertNotIn("font-size: 1.15em", html)

    @unittest.skipIf(shutil.which("node") is None, "needs node")
    def test_musician_page_says_blank_where_the_engine_says_enter(self):
        cases = ["pages (Enter = all; a range such as 8-9)", "  Enter      save and finish",
                 "Title and composer (Enter accepts)", "Entering, Center", None]
        script = ("const {pageText} = require(process.argv[1]);"
                  "console.log(JSON.stringify(JSON.parse(process.argv[2]).map(pageText)));")
        r = subprocess.run(["node", "-e", script, str(self.WEB / "ask.js"), json.dumps(cases)],
                           capture_output=True, text=True, timeout=60)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(json.loads(r.stdout), ["pages (blank = all; a range such as 8-9)",
                                                "  blank      save and finish",
                                                "Title and composer (blank accepts)", "Entering, Center", ""])

    @unittest.skipIf(shutil.which("node") is None, "needs node")
    def test_the_end_line_names_the_build_after_build_now_yes(self):
        # P-596: a new score that goes on to the build said "Finished: reading the score."
        cases = [["Reading the score…", "new.build", ""], ["Reading the score…", "new.build", "y"],
                 ["Reading the score…", "new.build", "n"], ["Reading the score…", "new.build", " No"],
                 ["Reading the score…", "new.title", ""], ["", None, "x"]]
        script = ("const {labelAfter} = require(process.argv[1]);"
                  "console.log(JSON.stringify(JSON.parse(process.argv[2]).map(c => labelAfter(...c))));")
        r = subprocess.run(["node", "-e", script, str(self.WEB / "ask.js"), json.dumps(cases)],
                           capture_output=True, text=True, timeout=60)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(json.loads(r.stdout), ["Building the parts…", "Building the parts…", "Reading the score…",
                                                "Reading the score…", "Reading the score…", ""])
        html = (self.WEB / "index.html").read_text(encoding="utf-8")
        self.assertIn("lastLabel = labelAfter(lastLabel, lastQ && lastQ.key, text);", html)

    @unittest.skipIf(shutil.which("node") is None, "needs node")
    def test_a_long_question_splits_into_a_question_and_a_list(self):
        cases = ["part number for each of the 3 staves, top first (blank = suggestion; 0 = leave out; "
                 "same number twice = one part (two staves); j = join)",
                 "pages (blank = all; a range such as 8-9)", "title"]
        script = ("const {splitQuestion} = require(process.argv[1]);"
                  "console.log(JSON.stringify(JSON.parse(process.argv[2]).map(splitQuestion)));")
        r = subprocess.run(["node", "-e", script, str(self.WEB / "ask.js"), json.dumps(cases)],
                           capture_output=True, text=True, timeout=60)
        self.assertEqual(r.returncode, 0, r.stderr)
        got = json.loads(r.stdout)
        self.assertEqual(got[0], {"head": "part number for each of the 3 staves, top first",
                                  "notes": ["blank = suggestion", "0 = leave out",
                                            "same number twice = one part (two staves)", "j = join"]})
        self.assertEqual([g["notes"] for g in got[1:]], [[], []])
        self.assertEqual(got[1]["head"], cases[1])

    @unittest.skipIf(shutil.which("node") is None, "needs node")
    def test_the_journal_puts_back_the_last_complete_point(self):
        script = r"""
const J = require(process.argv[1]);
// a small file system with the calls of the Emscripten FS that journal.js uses
const files = new Map(), dirs = new Set(["/r"]); let clock = 0;
const FS = {
  readdir: d => [".", "..", ...new Set([...files.keys(), ...dirs].filter(p => p.startsWith(d + "/"))
    .map(p => p.slice(d.length + 1).split("/")[0]))],
  stat: p => dirs.has(p) ? {mode: 1, mtime: 0, size: 0} : {mode: 0, mtime: files.get(p).t, size: files.get(p).b.length},
  isDir: m => m === 1, readFile: p => files.get(p).b,
  writeFile: (p, b) => files.set(p, {b: Uint8Array.from(b), t: ++clock}),
  unlink: p => files.delete(p), mkdirTree: d => dirs.add(d),
  rmdir: d => { if ([...files.keys()].some(p => p.startsWith(d + "/"))) throw new Error("not empty"); dirs.delete(d); },
};
const put = (p, s) => FS.writeFile(p, new TextEncoder().encode(s));
const text = p => files.has(p) ? new TextDecoder().decode(files.get(p).b) : null;
dirs.add("/r/old"); put("/r/old/a.yaml", "a0"); put("/r/keep.txt", "k");
const known = J.scanTree(FS, "/r").files;            // the command starts here
const parts = [];
put("/r/old/a.yaml", "a1");
parts.push(...J.journalPoint(FS, "/r", known, "new score: x.pdf"));
dirs.add("/r/new"); put("/r/new/a.yaml", files.get("/r/old/a.yaml") && "a2"); put("/r/new/c.pcache", "page");
files.delete("/r/old/a.yaml"); dirs.delete("/r/old");          // the folder is renamed
parts.push(...J.journalPoint(FS, "/r", known, "new score: x.pdf"));
const extra = J.journalRecord({t: "f", p: "/r/half"}, new Uint8Array(9));
const bytes = Buffer.concat([...parts.map(Buffer.from), Buffer.from(extra).subarray(0, 7)]);
const fileCount = J.journalPoint(FS, "/r", known, "x").length;  // nothing changed: only the manifest
// the reload: the storage still has the state before the command
files.clear(); dirs.clear(); dirs.add("/r"); dirs.add("/r/old"); put("/r/old/a.yaml", "a0"); put("/r/keep.txt", "k");
const j = J.readJournal(new Uint8Array(bytes));
const n = J.restoreJournal(FS, "/r", j);
console.log(JSON.stringify({n, label: j.manifest.label, fileCount, old: text("/r/old/a.yaml"), oldDir: dirs.has("/r/old"),
  a: text("/r/new/a.yaml"), c: text("/r/new/c.pcache"), keep: text("/r/keep.txt"),
  empty: J.readJournal(new Uint8Array(0)), cut: J.readJournal(new Uint8Array(bytes).subarray(0, 10))}));
"""
        r = subprocess.run(["node", "-e", script, str(self.WEB / "journal.js")], capture_output=True, text=True, timeout=60)
        self.assertEqual(r.returncode, 0, r.stderr)
        got = json.loads(r.stdout)
        self.assertEqual(got, {"n": 2, "label": "new score: x.pdf", "fileCount": 1, "old": None, "oldDir": False,
                               "a": "a2", "c": "page", "keep": "k", "empty": None, "cut": None})

    def test_worker_keeps_a_journal_and_the_page_offers_to_continue(self):
        worker = (self.WEB / "worker.js").read_text(encoding="utf-8")
        for text in ('"journal.js" + V', "createSyncAccessHandle()", "jpoint();", "jclear();", "restoreJournal(",
                     'if (kind === "analysis" || kind === "stage") jpoint();', "recovered});"):
            self.assertIn(text, worker)
        html = (self.WEB / "index.html").read_text(encoding="utf-8")
        for text in ("Continue where you stopped?", "Not now", "remember(null)", "nextAnswer(auto, q)",
                     "if (rec) offerResume(rec, d.recovered);"):
            self.assertIn(text, html)
        self.assertIn("left[0].prompt === q.prompt", FORMS_JS)

    def test_musician_page_has_help_for_the_screen(self):
        """E1: the entries of Question.help (the ids of `?` in the terminal) and the help search."""
        html = (self.WEB / "index.html").read_text(encoding="utf-8")
        self.assertIn('<details id="qhelp" hidden><summary>Help for this screen</summary>', html)
        self.assertLess(html.index('<script src="minisearch.js?v=__BUILD__">'), html.index('<script src="help-search.js?v=__BUILD__">'))
        self.assertIn("const ids = (q && q.help || []).filter(id => HELP[id]);", html)
        self.assertIn("HELPIX = helpIndex(d, MiniSearch)", html)
        self.assertIn("helpSearch(HELPIX, $(\"hq\").value)", html)
        self.assertIn("  helpPanel(q);\n", html)

    def test_musician_page_shows_the_problems_beside_the_proof(self):
        html = (self.WEB / "index.html").read_text(encoding="utf-8")
        self.assertIn('const probs = q && q.key === "item.menu" && q.data && Array.isArray(q.data.problems);', html)
        self.assertIn('fetch("help.json?v=__BUILD__")', html)
        fmt = re.search(r"^HELP_FORMAT = (\d+)$", (ROOT / "lib" / "partitor" / "helptext.py").read_text(encoding="utf-8"), re.M)
        self.assertIn(f"d.format === {fmt[1]}) {{", html)                 # the page reads the format of the export
        self.assertIn("HELP = d.help;", html)
        for text in ("Problems to check", "Next problem", "Later", "All commands", "Undo", "Why: ", "Check: "):
            self.assertIn(text, html)
        self.assertIn('after.push({key: "bars.menu", answer: f.answer}, enter("bars.menu"));', FORMS_JS)
        self.assertIn('then({key: "history.back", answer: "y"}); answer("z");', html)
        self.assertIn('<div id="probwrap"></div>', html)

    def test_musician_page_shows_the_steps_and_forms_for_names_groups_ambitus(self):
        html = (self.WEB / "index.html").read_text(encoding="utf-8")
        for text in ("function stepBar(q)", "Steps of the work", "Save names", "Make the group",
                     "For experts: type a partitor command", '"parts.names": ["Part names", namesForm]',
                     '"groups.change": ["Groups", groupsForm]', '"ambitus.part": ["Ambitus", ambitusForm]'):
            self.assertIn(text, html)
        self.assertIn("const steps = nameSteps(fields.map(f => f()), done);", html)
        self.assertIn('[{key: "parts.names", form: "rename", answer: items.join(";")}', FORMS_JS)        # the typed command of the menu
        self.assertIn("send(rangeSteps(p.number, v));", html)
        self.assertIn('{key: "ambitus.value", form: "range", answer: range}', FORMS_JS)
        self.assertIn('<div id="form"></div>', html)

    def test_musician_page_done_saves_what_is_typed(self):
        """UX diagnostic A1: Done on a form lost the typed values. Done now answers the typed
        command first, then Enter; an answer the engine refuses (data.error) keeps the form."""
        html = (self.WEB / "index.html").read_text(encoding="utf-8")
        self.assertIn('...(done ? [leave("parts.names")] : [])', FORMS_JS)
        self.assertIn('...(how === "done" ? [leave("groups.change")] : [])', FORMS_JS)
        self.assertIn('const leave = key => ({key, answer: "", ok: accepted});', FORMS_JS)
        self.assertIn("const accepted = q => !(q.data && q.data.error);", FORMS_JS)
        self.assertIn("Tick the parts of the group", FORMS_JS)        # half a new group: said, not dropped
        self.assertIn("Give the new group a name.", FORMS_JS)
        self.assertIn('part, value]; }), leave("ambitus.part")];', FORMS_JS)      # ambitus: each changed range, then Enter
        # the answers of a form answer only their own questions, before the answers that wait (openItem's q)
        self.assertIn("auto = [...steps.map(s => ({...s, chain: true})), ...auto];", html)
        self.assertIn("while (left.length && left[0].chain) left.shift();", FORMS_JS)
        self.assertNotIn("auto = [{key: \"ambitus.value\"", html + FORMS_JS)

    def test_musician_page_says_changed_only_after_the_engine_saved_a_change(self):
        """UX diagnostic A2: "Changed" and Undo showed before the form was answered, also when
        nothing changed (and Undo then took back an older change). data.change of item.menu
        (cli_review.last_change) must rise."""
        html = (self.WEB / "index.html").read_text(encoding="utf-8")
        self.assertIn('fixFrom = {label: f.label, item: q.item, change: q.data.change};', html)
        self.assertIn("  send(steps);\n}", html[html.index("function fixProblem("):html.index("function problemCards(")])
        self.assertIn(': {key: "item.menu", form: "choice", answer: key}, ...after];', FORMS_JS)
        self.assertIn("Number.isInteger(q.data.change) && q.data.change > f.change", html)
        self.assertIn("No change was saved.", html)
        self.assertNotIn("lastFix", html + FORMS_JS)

    def test_musician_page_says_keys_codes_and_first_questions_in_plain_words(self):
        """UX diagnostic B1-B3: menu keys ("r: build"), clef codes (G1), places (p1.s1), the id on
        the card and the folder name as proof title. Every key of the item menu has words."""
        import re
        from partitor.cli_main import ITEM_MENU_CHOICES
        html = (self.WEB / "index.html").read_text(encoding="utf-8")
        block = html[html.index("const MENU_WORDS = {"):html.index("const MENU_HIDE")]
        named = set(re.findall(r'(?:^|[{,\s])"?([a-z]?)"?: "', block))
        hidden = set(re.findall(r'"([a-z])"', html[html.index("const MENU_HIDE"):html.index("const QWORDS")]))
        self.assertEqual({k for k, _ in ITEM_MENU_CHOICES} - named - hidden, set())
        self.assertIn('const places = t => String(t).replace(/\\bp(\\d+)\\.s(\\d+)\\b/g, "page $1, system $2");', html)
        self.assertIn("if (text) e.textContent = places(text);", html)
        for code in ("G1", "G2", "G8", "C1", "C2", "C3", "C4", "C5", "F3", "F4", "F5"):
            self.assertIn(f"{code}: ", html[html.index("const CLEF = {"):html.index("const clefName")])
        self.assertIn("(${clefName(p.clef)})", html)
        for key in ("new.pages", "new.title", "new.composer", "new.composer_short"):
            self.assertIn(f'"{key}": "', html)
        self.assertIn("c.title = `Piece ${it.id}`;", html)
        self.assertNotIn('${esc(it.id)}', html)
        self.assertIn("`Proof of ${it && it.title || folder", html)

    def test_musician_page_small_fixes_of_the_ux_diagnostic(self):
        """B4 expert folds named so; B5 the status names the piece and what finished; C7 large-print
        copies counted apart; C8 Stop, Later and Next problem say what they do; C9 "Names saved.";
        C11 "Bar numbers" when nothing is doubtful; D4 the one-column rule comes after #proofcol."""
        html = (self.WEB / "index.html").read_text(encoding="utf-8")
        for text in ("For experts: type a partitor command", "For experts: the bar commands as text",
                     "`${piece.title}: partitor asks`", "`Finished: ${lastLabel[0].toLowerCase()}",
                     "`, and ${it.large} large-print copies`", "What partitor saved stays.",
                     "Put this aside until you open the piece again", "this one stays in the list",
                     'savedNote("Names saved.")', 'savedNote("Group saved.")',
                     'q.data.joins.some(j => j.doubt) ? "Validate the barlines" : "Bar numbers"'):
            self.assertIn(text, html)
        self.assertNotIn("Collect your changes, then save", html)
        css = html[:html.index("</style>")]
        self.assertGreater(css.index("@media (max-width: 900px)"), css.index("#proofcol {"))
        self.assertIn("main { display: contents; }", css)
        self.assertIn("footer { order: 2; }", css)

    def test_musician_page_frames_the_staff_of_a_part(self):
        """UX diagnostic D2, D3: a name field (or a group or ambitus row) in focus frames the first
        staff of its part on the proof (parts_data place); "Staff N has no name" frames its staff."""
        html = (self.WEB / "index.html").read_text(encoding="utf-8")
        self.assertIn('lab.addEventListener("focusin", () => frameStaff(p.place));', html)
        self.assertIn('whole: ["system.parts", "clef.odd", "parts.name"].includes(p.kind)', html)

    def test_musician_page_shows_the_problems_before_the_first_build(self):
        """UX diagnostic C1: the wizard never showed the problems; a new score could be built with
        problems open. new.build data.problems shows them; a problem that blocks frames No."""
        html = (self.WEB / "index.html").read_text(encoding="utf-8")
        self.assertIn('const nb = q && q.key === "new.build" && q.data && Array.isArray(q.data.problems);', html)
        self.assertIn('"Build the parts now?"', html)
        self.assertIn("No opens the piece: fix the problems there, then choose Build.", html)
        self.assertIn('b.classList.toggle("def", b.dataset.v === "n")', html)
        self.assertIn("The review, as partitor prints it", html)

    def test_musician_page_groups_problems_of_one_kind_and_steps_open_their_step(self):
        """C2: "Staff N has no name" came once a staff, each opening the same form: one card now.
        C3: a step button was a filter with a second Open button; it opens its step now.
        C5: Build said (1) for "not built". UX4: a step with open problems opens its first problem."""
        html = (self.WEB / "index.html").read_text(encoding="utf-8")
        self.assertIn("function problemCards(list) {", html)
        self.assertIn("const form = p.fixes.length && p.fixes.every(f => !f.answer);", html)   # a fix with its answer stays alone
        self.assertIn("problems of one kind:", html)
        self.assertIn("c.list.forEach(x => probLater.add(x.id));", html)        # Later: the whole card
        self.assertIn('if (s.open && s.id !== "build") return openStepProblem(s, q);', html)
        self.assertIn('sendAnswer("item.menu", "choice", s.key);', html)
        for gone in ("probStep", "Open: ${s.label}"):
            self.assertNotIn(gone, html)

    def test_musician_page_shows_what_a_menu_command_printed(self):
        """UX diagnostic A4: a key that only prints (f, v, o) or stops with ERROR showed the same
        screen again; its text was only in the closed Log. item.menu data.said shows it."""
        html = (self.WEB / "index.html").read_text(encoding="utf-8")
        self.assertIn("if (q.data.said) {", html)
        self.assertIn('el("b", "partitor wrote:")', html)
        self.assertIn('const pre = el("pre", q.data.said);', html)    # text, not HTML

    def test_musician_page_opens_the_piece_after_no_and_offers_the_parts_after_a_build(self):
        """UX diagnostic A3: No at "Build now?" ended on the list of pieces, not at the edits it
        promises. C6: a build from the item menu said nothing and had no download there."""
        html = (self.WEB / "index.html").read_text(encoding="utf-8")
        self.assertIn('if (lastQ && lastQ.key === "new.build" && /^n/i.test(text.trim())) afterDone = {open: lastQ.item};',
                      html)
        self.assertIn("const it = (d.info || []).find(x => x.id === next.open); if (it) openItem(it);", html)
        self.assertIn("Parts built: ${built}.", html)
        self.assertIn('afterDone = {msg: {partsZip: itemFolder}, label: "Making the zip of the parts…"};', html)
        self.assertIn('then({key: "library.menu", answer: "q"}); answer("");', html)   # leave the menu, then zip
        self.assertIn('if (kind === "item") itemFolder = data.folder;', html)
        self.assertIn("if (d.error) { resume = null; remember(null); running = false; afterDone = null;", html)

    def test_musician_page_lists_the_built_parts_with_a_way_to_fix_a_turn(self):
        html = (self.WEB / "index.html").read_text(encoding="utf-8")
        self.assertIn("const parts = q.data.built || [];", html)
        self.assertIn('sendAnswer("item.menu", "plan-table",\n      `f ${outputNumber(q, p.part) || p.part}`)', html)
        for text in ("Your parts", "Fix page turns", "while the part plays"):
            self.assertIn(text, html)

    def test_musician_page_offers_the_bar_edits_as_forms(self):
        html = (self.WEB / "index.html").read_text(encoding="utf-8")
        self.assertIn('const bars = q && q.key === "bars.menu" && q.data;', html)
        for text in ("Combine two bars", "Split a bar", "Changes not saved", "Save changes", "For experts: the bar commands as text"):
            self.assertIn(text, html)
        self.assertIn('sendAnswer("bars.menu", "delete-barline", j.cmd)', html)
        self.assertIn('sendAnswer("bars.menu", "leave", "x")', html)
        self.assertIn('$("qrow").hidden = !!(bars || sys || form || yn || menu);', html)   # no bare command field

    def test_musician_page_changes_bars_by_a_tap_on_the_proof(self):
        html = (self.WEB / "index.html").read_text(encoding="utf-8")
        self.assertIn("let marks = bars ? barSpots(q.data) : [];", html)
        for text in ("Remove the barline", "Split the bar", "Cancel", "tap a barline to remove it"):
            self.assertIn(text, html)
        self.assertIn("send(splitSteps(b.cmd, pct))", html)
        self.assertIn('[{key: "bars.menu", form: "add-barline", answer: `${cmd} ${percent}`}]', FORMS_JS)
        self.assertIn('q.key === "bars.remove_barline"', html)
        self.assertIn("setMarks([]); $(\"q\").hidden = true;", html)      # no stale tap places

    def test_a_bar_question_without_a_default_frames_and_focuses_no_answer(self):
        html = (self.WEB / "index.html").read_text(encoding="utf-8")
        self.assertIn('if (v === q.default) b.className = "def";', html)      # "" frames no button
        self.assertIn("(yn && !q.default ? null : $(\"qch\").querySelector(\"button\"))", html)
        for text in ("const count = q && q.data && q.data.count;", '"The count proves it: "',
                     '"No default: choose Yes or No. "'):
            self.assertIn(text, html)

    def test_musician_page_validates_the_barlines_one_by_one(self):
        html = (self.WEB / "index.html").read_text(encoding="utf-8")
        for text in ('"Validate the barlines"', "Is there a barline between bar", "No, remove it",
                     "Yes, it is real", "Later", "Confirmed barlines", "Ask again"):
            self.assertIn(text, html)
        self.assertIn("() => checkBarline(d, j)", html)             # a button asks before it changes
        self.assertIn('reply("real", j.real)', html)
        self.assertNotIn("Mend the bars", html)

    def test_musician_page_yes_no_has_no_letters_and_stop_comes_last(self):
        html = (self.WEB / "index.html").read_text(encoding="utf-8")
        self.assertIn('said.replace(/\\s*\\[[yn]\\/[yn]\\]\\s*$/i, "")', html)
        self.assertIn('if (yn || menu) $("qch").append(stopButton("Stop"));', html)
        self.assertLess(html.index('$("qch").replaceChildren(...(q ? q.choices : [])'),
                        html.index('$("qch").append(stopButton("Stop"));'))                # after the choices

    def test_musician_page_says_when_a_page_comes_from_the_saved_analysis(self):
        html = (self.WEB / "index.html").read_text(encoding="utf-8")
        for text in ("from the saved analysis", "Analysing page", 'kind === "stage"'):
            self.assertIn(text, html)

    def test_musician_page_keeps_the_framed_place_in_view_while_the_proof_loads(self):
        html = (self.WEB / "index.html").read_text(encoding="utf-8")
        self.assertIn("img.onload = () => { drawMarks(i); scrollToMark(false); }", html)
        self.assertIn("if (!list.length) markFocus = null;", html)          # an answer ends it

    def test_musician_page_says_the_time_of_a_build_on_the_card(self):
        html = (self.WEB / "index.html").read_text(encoding="utf-8")
        self.assertIn("Build parts: ${esc(it.analyse)}", html)

    def test_musician_page_focuses_the_default_choice(self):
        html = (self.WEB / "index.html").read_text(encoding="utf-8")
        self.assertIn('$("qch").querySelector("button.def") || (yn && !q.default ? null : $("qch").querySelector("button"))', html)
        self.assertIn("if (f) f.focus({preventScroll: !!probs});", html)

    def test_musician_page_asks_about_a_system_with_lists(self):
        html = (self.WEB / "index.html").read_text(encoding="utf-8")
        self.assertIn('const sys = q && q.key === "parts.staff_numbers" && q.data;', html)
        for text in ("Which parts are these?", "Accept the suggestion", "Join with the system below",
                     "Leave the whole system out", "leave this staff out", "Back to the system before"):
            self.assertIn(text, html)
        self.assertIn("s.value = st.suggest", html)
        self.assertIn("systemCrop(d.view)", html)
        self.assertIn('$("qc").textContent = ""; $("qhint").hidden = true; }', html)   # no grey-value hint

    def test_musician_page_warns_before_it_is_left_during_a_command(self):
        html = (self.WEB / "index.html").read_text(encoding="utf-8")
        self.assertIn('addEventListener("beforeunload", e => { if (running) {', html)
        self.assertIn("running = true; setBusy(true);", html)
        for key in ("if (d.error) { resume = null; remember(null); running = false;", "running = false; $(\"q\").hidden = true;"):
            self.assertIn(key, html)
        self.assertIn('$("logbox").open = true', html)                      # a failure opens the log

    def test_musician_page_help_goes_to_the_website_in_a_new_tab(self):
        html = (self.WEB / "index.html").read_text(encoding="utf-8")
        header = html[html.index("<header>"):html.index("</header>")]
        footer = html[html.index("<footer>"):html.index("</footer>")]
        # a new tab: the page keeps the running engine. The header has no ? (0.46.0): the footer
        # link and "Help for this screen" of each question remain
        self.assertIn('href="https://partitor.ca/faq/" target="_blank" rel="noopener"', footer)
        self.assertNotIn("partitor.ca/faq/", header)
        self.assertIn("Help for this screen", html)
        self.assertNotIn("dev.html", footer)            # the developer page is not linked; /dev still works
        self.assertIn("<summary>Log</summary>", html)

    def test_musician_page_shows_the_version_and_the_source(self):
        html = (self.WEB / "index.html").read_text(encoding="utf-8")
        self.assertIn('<a href="SOURCE.txt" title="Source code (AGPL-3.0-or-later)">source</a>', html)  # AGPL section 13
        self.assertIn('<a href="THIRD-PARTY.txt"', html)
        self.assertIn('$("ver").textContent = d.version', html)
        worker = (self.WEB / "worker.js").read_text(encoding="utf-8")
        self.assertIn("version: build.version", worker)

    def test_dev_page_says_it_is_for_developers(self):
        html = (self.WEB / "dev.html").read_text(encoding="utf-8")
        self.assertIn("Developer test page", html)
        self.assertIn("Not for musicians", html)
        self.assertNotRegex(html, r"https?://")

    def test_spinner_turns_only_while_the_engine_works(self):
        html = (self.WEB / "dev.html").read_text(encoding="utf-8")
        self.assertIn('<span id="spin" aria-hidden="true" hidden></span>', html)   # no script: no spinner
        self.assertIn("@keyframes spin", html)
        start = html[html.index("function start("):html.index("function onWorker")]
        self.assertIn("working(true)", start)                                       # a command starts it
        handler = html[html.index("function onWorker"):html.index("function startWorker")]
        blocks = handler.split("\n  if ")                                          # one block a message kind
        for key in ("(d.ready)", "(d.ask !== undefined)", "(d.error)", "(d.done)"):
            block = next(b for b in blocks if b.startswith(key))
            self.assertIn("working(false)", block, key)                              # a question or the end stops it
        answer = html[html.index('$("q").onsubmit'):]
        self.assertIn("working(true)", answer[:answer.index("};")])                 # the answer starts it again

    def test_form_rows_share_one_grid(self):
        # the fields and check boxes of all rows start at the same place (part names, ambitus, the
        # parts of a system): one grid, each row a subgrid; a narrow form puts the label above
        html = (self.WEB / "index.html").read_text(encoding="utf-8")
        css = html[html.index("<style>"):html.index("</style>")]
        self.assertIn("@supports (grid-template-columns: subgrid) {", css)
        self.assertIn("#form .rows > label, #sys .rows > label, #form .rows > .grp, #sys .rows > .grp "
                      "{ display: grid; grid-column: 1 / -1; grid-template-columns: subgrid;", css)      # .grp: check boxes (ocr_languages)
        self.assertIn("#form, #sys { container-type: inline-size; }", css)
        self.assertIn("@container (max-width: 560px) {", css)
        self.assertIn(".rows > label > .lab, .rows > .grp > .lab { text-align: right;", css)          # 0.47.0: and text-wrap: balance
        self.assertNotIn("#sys label span { min-width: 12rem; }", css)
        js = html[html.index("<script>"):]
        rows = js[js.index("function partRows"):js.index("function namesForm")]
        self.assertIn('g.className = "rows"', rows)
        self.assertIn("items.slice(0, cols)", rows)                                  # three columns (cols), the rest share a line
        form = js[js.index("function systemForm"):js.index("function barForms")]
        self.assertIn('rows.className = "rows two"', form)
        self.assertIn('lab.className = "lab"', form)
        self.assertIn('t.className = "range"', js)                                # the ambitus field is narrow

    def test_the_clef_is_correct_goes_through_the_ambitus_menu(self):
        # clef.odd: "The clef is correct" chooses the part in menu k, answers "clef G2", leaves the menu
        html = (self.WEB / "index.html").read_text(encoding="utf-8")
        self.assertIn('"ambitus.part": "k"', FORMS_JS)
        self.assertIn('after.push({key: "ambitus.part", answer: f.part}, {key: "ambitus.value", form: "clef", answer: f.answer}, '
                      'enter("ambitus.part"));', FORMS_JS)

    def test_text_size_buttons_keep_the_size_between_12_and_28_px(self):
        html = (self.WEB / "dev.html").read_text(encoding="utf-8")
        self.assertIn('id="smaller"', html)
        self.assertIn('id="bigger"', html)
        self.assertIn("Math.min(28, Math.max(12, px))", html)
        self.assertIn('localStorage.setItem("partitor-font-px"', html)
        self.assertRegex(html, r"#log \{[^}]*font-size: var\(--fs\)")
        self.assertRegex(html, r":root \{ --fs: 16px;")


if __name__ == "__main__":
    unittest.main()


# ---- the kernel hooks (1.2.0; dewarp and components 1.3.0): the pack's kernel hooks on a fake partitorKernels made of the native crate
sys.path.insert(0, str(ROOT / "tests"))
import kernels_lib  # noqa: E402


class _Out:
    def __init__(self, data):
        self.data = bytes(data)

    def to_py(self):
        return self.data


def fake_kernel_js(calls=None, fail=False):
    """fake_kernel_js -> sys.modules entries: js with partitorKernels over the native kernels. As web/kernels.js (1.3.0)
    it takes the numpy arrays themselves (C-contiguous only), and copies an image answer into `into`."""
    lib = kernels_lib.load()
    log = calls if calls is not None else []

    def boom(*a):
        raise RuntimeError("unreachable executed")

    def arr(a, dtype):
        if not (isinstance(a, np.ndarray) and a.flags.c_contiguous and a.dtype == dtype):
            raise TypeError(f"a kernel takes C-contiguous {dtype} arrays, got {type(a)} {getattr(a, 'dtype', None)}")
        return a

    def give(got, into):
        if into is None:
            return _Out(got.tobytes())
        into[...] = got
        return None

    def morph(src, h, w, runs, mode, into=None):
        log.append("morph")
        return give(lib.morph(arr(src, np.uint8).reshape(h, w), mode, arr(runs, np.int32).tolist()), into)

    def rotate(src, h, w, a, b, into=None):
        log.append("rotate")
        return give(lib.rotate(arr(src, np.uint8).reshape(h, w), a, b), into)

    def warp_y(src, h, w, mapy, into=None):
        log.append("warpY")
        return give(lib.warp_y(arr(src, np.uint8).reshape(h, w), arr(mapy, np.float32).reshape(h, w)), into)

    def dewarp(src, h, w, ya, da, into=None):
        log.append("dewarp")
        return give(lib.dewarp(arr(src, np.uint8).reshape(h, w), arr(ya, np.float64), arr(da, np.float64)), into)

    def components(src, h, w, conn, labels):
        log.append("components")
        n, lab, stats, cents = lib.components(arr(src, np.uint8).reshape(h, w), conn)
        arr(labels, np.int32)[...] = lab
        return [n, _Out(stats.tobytes()), _Out(cents.tobytes())]

    def binarize(norm, h, w, otsu, guard, into=None):
        log.append("binarize")
        return give(lib.binarize(arr(norm, np.uint8).reshape(h, w), otsu, guard).view(np.uint8), into)

    def divide(grey, bg, into=None):
        log.append("divide")
        return give(lib.divide(arr(grey, np.uint8), arr(bg, np.uint8)), into)

    def clef_scores(a, lines, colmask, h, w, m, taps, meta, bits, cand):
        log.append("clefScores")
        meta = arr(meta, np.int32).reshape(-1, 4)
        raw = arr(bits, np.uint8)
        tpls = [(int(t[0]), raw[t[3]:t[3] + t[1] * t[2]].reshape(t[1], t[2])) for t in meta]
        cd = arr(cand, np.int32).reshape(-1, 2)
        sh = (h, w)
        return _Out(lib.clef_scores(arr(a, np.uint8).reshape(sh), arr(lines, np.uint8).reshape(sh),
                                    arr(colmask, np.uint8).reshape(sh), m, arr(taps, np.float32), tpls, cd.tolist()).tobytes())
    js = types.ModuleType("js")
    js.partitorKernels = types.SimpleNamespace(morph=boom if fail else morph, rotate=rotate, warpY=warp_y, dewarp=dewarp,
                                               components=components, binarize=boom if fail else binarize, divide=divide,
                                               clefScores=clef_scores)
    return mock.patch.dict(sys.modules, {"js": js})


@unittest.skipIf(np is None, "numpy is missing")
class KernelHookTests(unittest.TestCase):
    def setUp(self):
        pack._KERNEL_STATE["failed"] = False
        self.addCleanup(pack._KERNEL_STATE.update, failed=False)

    def test_the_pack_names_the_kernel_hooks_and_they_are_none_without_kernels(self):
        for name in ("morph", "rotate", "warp_y", "dewarp", "components", "binarize", "divide", "clef_screen"):
            self.assertIn(name, pack.HOOKS)
            self.assertIsNone(getattr(pack, name)())                      # no module js
            with fake_pyodide():                                           # js without partitorKernels
                self.assertIsNone(getattr(pack, name)())

    def test_morph_equals_cv2_and_refuses_what_it_cannot_take(self):
        import cv2
        src = (np.random.default_rng(1).random((40, 50)) > 0.5).astype(np.uint8)
        k = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (9, 11))
        calls = []
        with fake_kernel_js(calls):
            fn = pack.morph()
            for mode in range(4):
                self.assertTrue(np.array_equal(fn(src, mode, k), cv2.morphologyEx(src, mode, k)))
            self.assertIsNone(fn(src.astype(bool), 0, k))                   # not uint8
            self.assertIsNone(fn(src[:, ::2], 0, k))                        # not contiguous
            self.assertIsNone(fn(src, 7, k))                                # unknown mode
            self.assertIsNone(fn(src, 0, np.array([[1, 0, 1]], np.uint8)))  # a row of two runs
            self.assertIsNone(fn(np.zeros((0, 4), np.uint8), 0, k))         # empty
        self.assertEqual(calls, ["morph"] * 4)

    def test_rotate_and_warp_y_equal_the_numpy_code(self):
        from partitor import accel, vision
        grey = np.random.default_rng(2).integers(0, 256, (37, 29), dtype=np.uint8)
        mapy = (np.arange(37, dtype=np.float32)[:, None] + np.random.default_rng(3).uniform(-4, 4, (1, 29)).astype(np.float32))
        mapy = np.ascontiguousarray(np.broadcast_to(mapy, (37, 29)), np.float32)
        saved = dict(accel.ACCEL)
        try:
            accel.ACCEL.update({k: None for k in accel.ACCEL})
            want_r = vision.rotate(grey, 1.3)
            X = np.arange(29, dtype=np.int64)[None, :] << vision.SUB_BITS
            Y = np.rint(mapy.astype(np.float64) * 1024).astype(np.int64)
            want_w = vision._sample(grey, np.broadcast_to(X, Y.shape), Y)
        finally:
            accel.ACCEL.update(saved)
        with fake_kernel_js():
            self.assertTrue(np.array_equal(pack.rotate()(grey, round(math.cos(math.radians(1.3)) * (1 << 30)),
                                                          round(math.sin(math.radians(1.3)) * (1 << 30))), want_r))
            self.assertTrue(np.array_equal(pack.warp_y()(grey, mapy), want_w))
            self.assertIsNone(pack.warp_y()(grey, mapy.astype(np.float64)))
            self.assertIsNone(pack.warp_y()(grey, mapy[:5]))
            self.assertIsNone(pack.rotate()(grey.astype(np.int16), 1, 0))

    def test_binarize_and_divide_equal_the_code_of_linux_and_decline_what_they_cannot_take(self):
        from partitor import accel, vision
        grey = np.random.default_rng(9).integers(150, 256, (52, 47), dtype=np.uint8)
        grey[::8] = 20
        saved = dict(accel.ACCEL)
        try:
            accel.ACCEL.update({k: None for k in accel.ACCEL})
            want = vision.flatten(grey)
            ink = vision.binarize(want)
            calls = []
            with fake_kernel_js(calls):
                accel.ACCEL.update(divide=pack.divide(), binarize=pack.binarize())
                got = vision.flatten(grey)
                got_ink = vision.binarize(got)
        finally:
            accel.ACCEL.update(saved)
        self.assertEqual(calls, ["divide", "binarize"])
        self.assertEqual(got.tobytes(), want.tobytes())
        self.assertEqual((got_ink.dtype, got_ink.tobytes()), (np.dtype(bool), ink.tobytes()))
        self.assertTrue(got_ink.flags.writeable and got_ink.flags.c_contiguous)
        calls = []
        with fake_kernel_js(calls):
            b, d = pack.binarize(), pack.divide()
            self.assertIsNone(b(grey[:40], 100, 230))                 # fewer rows than the window
            self.assertIsNone(b(np.zeros((60, 40), np.uint8), 100, 230))
            self.assertIsNone(b(grey.astype(np.float32), 100, 230))
            self.assertIsNone(d(grey, grey[:5]))                      # two shapes
            self.assertIsNone(d(grey, grey.astype(np.float32)))
            self.assertIsNone(d(grey[:, ::2], grey[:, ::2]))          # not contiguous
        self.assertEqual(calls, [])

    def test_a_binarize_that_fails_gives_none_and_turns_the_kernels_off(self):
        grey = np.full((50, 50), 200, np.uint8)
        with fake_kernel_js(fail=True), mock.patch("sys.stdout", new_callable=io.StringIO) as out:
            fn = pack.binarize()
            self.assertIsNone(fn(grey, 100, 230))
            self.assertIsNone(fn(grey, 100, 230))
        self.assertEqual(out.getvalue().count("kernel binarize failed"), 1)

    def test_dewarp_equals_the_numpy_code_and_declines_what_it_cannot_take(self):
        # 1.3.0: hooks.dewarp through the pack, against vision.dewarp without kernels (np.interp loop and sampler)
        from partitor import accel, vision
        rng = np.random.default_rng(4)
        grey = rng.integers(0, 256, (61, 23), dtype=np.uint8)
        tracks = [[(0, 0.0)], [(0, 0.0)], [(0, 0.0)]]
        fits = [10.0 + 3 * np.sin(np.arange(23) / 5.0), 30.25 + 0.0 * np.arange(23), 50.0 - 2 * np.cos(np.arange(23) / 7.0)]
        saved = dict(accel.ACCEL)
        try:
            accel.ACCEL.update({k: None for k in accel.ACCEL})
            order = iter(range(3))
            with mock.patch.object(vision, "track_fit", side_effect=lambda t, w: fits[next(order)]):
                want, dmax = vision.dewarp(grey, tracks, 23, 61)
            calls = []
            with fake_kernel_js(calls):
                accel.ACCEL["dewarp"] = pack.dewarp()
                order = iter(range(3))
                with mock.patch.object(vision, "track_fit", side_effect=lambda t, w: fits[next(order)]):
                    got, dmax2 = vision.dewarp(grey, tracks, 23, 61)
                fn = pack.dewarp()
                ya, da = np.array([1.0, 5.0]), rng.uniform(-3, 3, (2, 23))
                self.assertIsNotNone(fn(grey, ya, da))
                self.assertIsNone(fn(grey, np.array([5.0, 1.0]), da))                 # not increasing
                self.assertIsNone(fn(grey, np.array([1.0, 1.0]), da))                 # a repeated row
                self.assertIsNone(fn(grey, np.array([1.0, np.nan]), da))              # not finite
                self.assertIsNone(fn(grey, ya, np.where(da > 2, np.inf, da)))
                self.assertIsNone(fn(grey, ya, da[:, :5]))                           # wrong width
                self.assertIsNone(fn(grey, np.array([]), da[:0]))                     # no track
                self.assertIsNone(fn(grey.astype(np.int16), ya, da))
        finally:
            accel.ACCEL.update(saved)
        self.assertGreater(dmax, vision.DEWARP_MIN_PX)
        self.assertEqual((got.tobytes(), dmax2), (want.tobytes(), dmax))
        self.assertEqual(calls, ["dewarp", "dewarp"])

    def test_components_equal_cv2_and_decline_what_they_cannot_take(self):
        import cv2
        rng = np.random.default_rng(5)
        src = (rng.random((45, 70)) > 0.6).astype(np.uint8)
        with fake_kernel_js():
            fn = pack.components()
            for conn in (8, 4):
                got = fn(src, conn)
                want = cv2.connectedComponentsWithStats(src, connectivity=conn)
                self.assertEqual(got[0], want[0])
                for g, w in zip(got[1:], want[1:]):
                    self.assertEqual((g.dtype, g.shape, g.tobytes()), (w.dtype, w.shape, w.tobytes()))
            self.assertIsNone(fn(src, 6))
            self.assertIsNone(fn(src.astype(bool), 8))
            self.assertIsNone(fn(src[:, ::2], 8))

    def test_a_kernel_that_raises_turns_the_kernels_off_with_one_line(self):
        import cv2
        src = np.ones((8, 8), np.uint8)
        k = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (3, 3))
        out = io.StringIO()
        with fake_kernel_js(fail=True), mock.patch("sys.stdout", out):
            fn = pack.morph()
            self.assertIsNone(fn(src, 0, k))                                # the engine then calls cv2
            self.assertIsNone(fn(src, 0, k))
            self.assertIsNone(pack.rotate())                               # kernels are off for the rest of the run
        self.assertEqual(out.getvalue().count("kernel morph failed"), 1)
        self.assertIn("using OpenCV and numpy", out.getvalue())
