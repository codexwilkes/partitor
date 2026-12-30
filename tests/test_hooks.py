# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Nathan Wilkes
"""Tests for the platform seam (lib/partitor/hooks.py), lib/partitor/outfile.py and the rules
that keep platform code out of the core (DESIGN.md §12.6). The Windows pack has its own tests
in platforms/windows/tests (loaded by tests/test_packs.py).

    venv/bin/python3 -m unittest -v tests/test_hooks.py
"""
import contextlib
import io
import os
import re
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

from support import LIB, config, console, library, needs_deps, parallel, stagecache, vision  # noqa: E402

if LIB not in sys.path:
    sys.path.insert(0, LIB)
from partitor import accel, hooks, outfile  # noqa: E402

PKG = Path(LIB) / "partitor"


def fake_pack(**fns):
    """A pack module with API 1 and the given hooks."""
    m = types.ModuleType("fake_pack")
    m.API = hooks.API
    m.HOOKS = tuple(fns)
    for k, v in fns.items():
        setattr(m, k, v)
    return m


class LinuxDefaultTests(unittest.TestCase):
    """Without a pack the hooks are the Linux behaviour of main."""

    def test_no_pack_on_linux(self):
        self.assertIsNone(hooks.PACK)

    def test_memory_is_memavailable(self):
        if not Path("/proc/meminfo").exists():
            self.skipTest("no /proc")
        got = hooks.available_memory()
        want = next(int(ln.split()[1]) * 1024 for ln in Path("/proc/meminfo").read_text().splitlines()
                    if ln.startswith("MemAvailable:"))
        self.assertLess(abs(got - want), 512 << 20)      # the value moves between two reads

    def test_memory_without_proc_is_four_gib(self):
        with mock.patch.object(Path, "read_text", side_effect=OSError):
            self.assertEqual(hooks.available_memory(), 4 << 30)

    def test_data_hooks_keep_the_core_values(self):
        self.assertIsNone(hooks.tesseract_path())
        self.assertIsNone(hooks.default_library())
        self.assertIsNone(hooks.console_init())
        self.assertEqual(library.LIBRARY_DEFAULT, "/var/lib/partitor/library")

    def test_ocr_hooks_are_none_on_linux(self):
        self.assertIsNone(hooks.ocr_runner())
        self.assertIsNone(hooks.ocr_id())
        self.assertIsNone(hooks.ocr_langs())

    def test_locked_hint_is_not_about_a_viewer(self):
        self.assertIn("write to the folder", hooks.locked_hint())

    def test_setup_hint_names_partitor_init(self):
        self.assertEqual(hooks.setup_hint(), "Run: partitor-init (see docs/INSTALL.md).")

    def test_library_not_ready_gives_the_platform_hint(self):
        from partitor import cli_common
        with tempfile.TemporaryDirectory() as d, \
                mock.patch.object(cli_common, "library_root", return_value=Path(d)):
            hooks.install(fake_pack(setup_hint=lambda: "Run the installer again."))
            try:
                err = io.StringIO()
                with contextlib.redirect_stderr(err), self.assertRaises(SystemExit):
                    cli_common._lib_or_die()
            finally:
                hooks.uninstall()
        self.assertIn("needs inbox/ and library/", err.getvalue())
        self.assertIn("Run the installer again.", err.getvalue())
        self.assertNotIn("partitor-init", err.getvalue())


class InstallTests(unittest.TestCase):
    def tearDown(self):
        hooks.uninstall()

    def test_install_replaces_only_the_named_hooks(self):
        hooks.install(fake_pack(locked_hint=lambda: "pack hint"))
        self.assertEqual(hooks.locked_hint(), "pack hint")
        self.assertIsNone(hooks.default_library())          # not named: Linux value
        self.assertIsNotNone(hooks.PACK)

    def test_uninstall_restores_linux(self):
        hooks.install(fake_pack(locked_hint=lambda: "x", available_memory=lambda: 1))
        hooks.uninstall()
        self.assertIsNone(hooks.PACK)
        self.assertIn("write to the folder", hooks.locked_hint())
        self.assertNotEqual(hooks.available_memory(), 1)

    def test_wrong_api_is_refused(self):
        pack = fake_pack()
        pack.API = hooks.API + 1
        with self.assertRaises(hooks.PackError) as cm:
            hooks.install(pack)
        self.assertIn(f"needs API {hooks.API}", str(cm.exception))
        self.assertIsNone(hooks.PACK)

    def test_api_10_names_the_ocr_question_fork_kernel_and_pool_hooks(self):
        self.assertEqual(hooks.API, 10)
        for name in ("ocr_runner", "ocr_id", "ocr_langs", "ask_handler", "event_handler", "can_fork",
                     "morph", "rotate", "warp_y", "dewarp", "components", "binarize", "divide", "clef_screen", "page_pool"):
            self.assertIn(name, hooks.HOOKS)

    def test_there_is_no_page_pool_on_linux(self):
        """Linux has worker processes (fork): detect and build do not change there."""
        self.assertIsNone(hooks.page_pool())

    def test_kernel_hooks_are_none_on_linux(self):
        for name in ("morph", "rotate", "warp_y", "dewarp", "components", "binarize", "divide", "clef_screen"):
            self.assertIsNone(getattr(hooks, name)(), name)

    def test_can_fork_on_linux_is_the_fork_check(self):
        self.assertIsNone(hooks.PACK)
        self.assertEqual(hooks.can_fork(), hasattr(os, "fork"))

    def test_a_pack_of_api_2_is_refused(self):
        pack = fake_pack(ocr_runner=lambda: None)
        pack.API = 2
        with self.assertRaises(hooks.PackError) as cm:
            hooks.install(pack)
        self.assertIn(f"has API 2; this partitor needs API {hooks.API}", str(cm.exception))
        self.assertIsNone(hooks.PACK)

    def test_unknown_hook_name_is_refused(self):
        with self.assertRaises(hooks.PackError) as cm:
            hooks.install(fake_pack(tesseract_paht=lambda: "x"))
        self.assertIn("tesseract_paht", str(cm.exception))
        self.assertIsNone(hooks.PACK)


class QuestionTests(unittest.TestCase):
    """The question protocol (console.ask, console.yes, console.event; DESIGN.md §12.6)."""

    def setUp(self):
        self.ui = dict(console._UI)
        self.addCleanup(console._UI.update, self.ui)
        self.got = []

    def handler(self, answer):
        def h(q):
            self.got.append(q)
            if isinstance(answer, BaseException):
                raise answer
            return answer
        console._UI["ask"] = h

    def test_linux_reads_input_with_the_same_line(self):
        self.assertIsNone(console._UI["ask"])
        with mock.patch("builtins.input", return_value="") as inp:
            self.assertEqual(console.ask("title", "T", key="new.title", item="2026-12-0001"), "T")
        inp.assert_called_once_with("  title [T]: ")              # the keywords change nothing here

    def test_handler_gets_the_question_as_data(self):
        self.handler("  Bach ")
        got = console.ask("composer", "X", key="new.composer", kind="text", item="2026-12-0001",
                          context="page 1: J. S. Bach", choices=[("Bach", "J. S. Bach")])
        self.assertEqual(got, "Bach")
        q = self.got[0]
        self.assertEqual((q.prompt, q.text, q.default, q.key, q.kind, q.item, q.context, q.choices),
                         ("composer", "  composer [X]: ", "X", "new.composer", "text", "2026-12-0001",
                          "page 1: J. S. Bach", (("Bach", "J. S. Bach"),)))

    def test_handler_answers_go_the_typed_path(self):
        self.handler("")
        self.assertEqual(console.ask("pages", "1-3"), "1-3")         # Enter: the default
        for stop in ("q", "Q", EOFError(), KeyboardInterrupt()):
            self.handler(stop)
            with contextlib.redirect_stdout(io.StringIO()), self.assertRaises(console.Abort):
                console.ask("pages", "1-3")

    def test_handler_answers_reach_the_answer_log(self):
        log = []
        console._ANSWER_LOG.append(lambda p, a: log.append((p, a)))
        self.addCleanup(console._ANSWER_LOG.pop)
        self.handler("8-9")
        console.ask("pages", "1-3")
        self.assertEqual(log, [("pages", "8-9")])

    def test_said_keeps_what_is_printed_after_the_last_answer_and_the_errors(self):
        """item.menu data.said (UX diagnostic A4): a command that only prints shows its result."""
        self.handler("x")
        out, err, n = io.StringIO(), io.StringIO(), len(console._ANSWER_LOG)
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            with console.said() as copy:
                print("the form")
                console.ask("change", key="parts.names")
                print("saved")
                print("ERROR: bad range", file=sys.stderr)
        self.assertEqual(copy.getvalue(), "saved\nERROR: bad range\n")
        self.assertEqual((out.getvalue(), err.getvalue()), ("the form\nsaved\n", "ERROR: bad range\n"))
        self.assertEqual(len(console._ANSWER_LOG), n)              # its callback is gone

    def test_yes_is_a_yesno_question_with_its_default(self):
        self.handler("")
        self.assertTrue(console.yes("Build now?", True, key="new.build"))
        self.assertFalse(console.yes("Drop?", False))
        a, b = self.got
        self.assertEqual((a.kind, a.default, a.key, a.choices), ("yesno", "y", "new.build", (("y", "yes"), ("n", "no"))))
        self.assertEqual((b.default, b.text), ("n", "  Drop? [y/N]: "))
        self.handler("n")
        self.assertFalse(console.yes("Build now?", True))

    def test_unknown_kind_is_refused(self):
        with self.assertRaises(ValueError):
            console.ask("x", kind="slider")

    def test_question_to_json(self):
        import json
        q = console.Question("pages", "  pages [1-3]: ", "1-3", "new.pages", "range", (("1-3", "all"),), "0001", None)
        self.assertEqual(json.loads(q.to_json()), {"prompt": "pages", "text": "  pages [1-3]: ", "default": "1-3",
                                                   "key": "new.pages", "kind": "range", "choices": [["1-3", "all"]],
                                                   "item": "0001", "context": None, "data": None, "help": [], "back": False})

    def test_progress_line_is_also_an_event(self):
        got = []
        console._UI["event"] = lambda kind, data: got.append((kind, data))
        with contextlib.redirect_stdout(io.StringIO()):
            console._progress("page 3 (1/2): analysing")
        self.assertEqual(got, [("progress", {"text": "page 3 (1/2): analysing"})])

    def test_event_does_nothing_on_linux_and_reaches_a_handler(self):
        console.event("analysis", page=1, pages=9)                    # Linux: no handler, no output
        got = []
        console._UI["event"] = lambda kind, data: got.append((kind, data))
        console.event("analysis", page=2, pages=9)
        self.assertEqual(got, [("analysis", {"page": 2, "pages": 9})])


class QuestionKeyTests(unittest.TestCase):
    """Every question of the CLI has a key (a page needs it to draw a form) and a known kind."""

    def calls(self):
        import ast
        for f in sorted(PKG.glob("cli_*.py")):
            for node in ast.walk(ast.parse(f.read_text(encoding="utf-8"))):
                if isinstance(node, ast.Call) and getattr(node.func, "id", None) in ("ask", "yes"):
                    yield f.name, node

    def test_every_question_has_a_key_and_a_known_kind(self):
        import ast
        keys = set()
        for name, call in self.calls():
            kw = {k.arg: k.value for k in call.keywords}
            where = f"{name}:{call.lineno}"
            self.assertIn("key", kw, where)
            key = kw["key"]
            if isinstance(key, ast.JoinedStr):                     # meta.{key}: a constant prefix
                key = key.values[0]
            self.assertIsInstance(key, ast.Constant, where)
            self.assertRegex(key.value, r"^[a-z]+\.[a-z_]*$", where)
            keys.add(key.value)
            if "kind" in kw:
                self.assertIn(kw["kind"].value, console.KINDS, where)
        self.assertGreaterEqual(len(keys), 30)
        for k in ("new.pdf", "new.pages", "new.build", "parts.staff_numbers", "item.menu", "library.menu"):
            self.assertIn(k, keys)

    def test_item_menu_choices_are_the_keys_of_its_help(self):
        from partitor import cli_main
        keys = [k for k, _ in cli_main.ITEM_MENU_CHOICES]
        self.assertEqual(keys[-1], "")                                        # Enter: back
        for k, label in cli_main.ITEM_MENU_CHOICES[:-1]:
            self.assertIn(f"{k}  {label}", cli_main.ITEM_MENU_HELP)
        self.assertEqual(len(keys), len(set(keys)))
        self.assertEqual(set(keys[:-1]), set("tpbgkhlecsavozurfmx"))

    def test_the_menus_are_menu_questions(self):
        menus = {kw.value.value for _, c in self.calls() for kw in c.keywords
                 if kw.arg == "key" and getattr(kw.value, "value", "").endswith(".menu")}
        kinds = {kw.value.value for _, c in self.calls() for kw in c.keywords if kw.arg == "kind"}
        self.assertEqual(menus, {"bars.menu", "item.menu", "library.menu"})
        self.assertIn("menu", kinds)


@needs_deps
class ApplyPackTests(unittest.TestCase):
    """cli_main.apply_pack puts the values of a pack into the core."""

    def setUp(self):
        from partitor import cli_main
        self.cli_main = cli_main
        self.tess = dict(vision._TESS)
        self.lib = library.LIBRARY_DEFAULT
        self.ui = dict(console._UI)
        self.accel = dict(accel.ACCEL)

    def tearDown(self):
        hooks.uninstall()
        console._UI.update(self.ui)
        vision._TESS.clear()
        vision._TESS.update(self.tess)
        library.LIBRARY_DEFAULT = self.lib
        accel.ACCEL.update(self.accel)

    def test_pack_values_reach_the_core(self):
        calls = []
        hooks.install(fake_pack(console_init=lambda: calls.append("console"),
                                tesseract_path=lambda: "/pack/tesseract",
                                default_library=lambda: "/pack/library"))
        self.cli_main.apply_pack()
        self.assertEqual(calls, ["console"])
        self.assertEqual(vision._TESS["path"], "/pack/tesseract")
        self.assertEqual(library.LIBRARY_DEFAULT, "/pack/library")
        with mock.patch.dict(os.environ, {}, clear=True):
            self.assertEqual(library.library_root(), Path("/pack/library"))

    def test_pack_without_values_keeps_the_core_values(self):
        hooks.install(fake_pack())
        self.cli_main.apply_pack()
        self.assertEqual(vision._TESS, self.tess)
        self.assertIsNone(vision._TESS["runner"])
        self.assertEqual(library.LIBRARY_DEFAULT, self.lib)

    def test_pack_ocr_runner_and_id_reach_the_core(self):
        def run(gray, digits):
            return ""
        hooks.install(fake_pack(ocr_runner=lambda: run, ocr_id=lambda: "wasm 5.1.0"))
        self.cli_main.apply_pack()
        self.assertIs(vision._TESS["runner"], run)
        self.assertEqual(vision._TESS["id"], "wasm 5.1.0")
        self.assertEqual(vision._TESS["path"], self.tess["path"])     # the program stays as it was

    def test_pack_runner_none_keeps_no_runner(self):
        hooks.install(fake_pack(ocr_runner=lambda: None, ocr_id=lambda: "x"))
        self.cli_main.apply_pack()
        self.assertIsNone(vision._TESS["runner"])
        self.assertIsNone(vision._TESS["id"])

    def test_pack_question_and_event_handlers_reach_the_console(self):
        def answer(q):
            return ""

        def note(kind, data):
            pass
        hooks.install(fake_pack(ask_handler=lambda: answer, event_handler=lambda: note))
        self.cli_main.apply_pack()
        self.assertIs(console._UI["ask"], answer)
        self.assertIs(console._UI["event"], note)
        hooks.uninstall()
        hooks.install(fake_pack())
        self.cli_main.apply_pack()
        self.assertEqual(console._UI, {"ask": None, "event": None})    # a pack without them: input()

    def test_pack_kernel_functions_reach_accel(self):
        def morph(src, mode, kernel):
            return None
        hooks.install(fake_pack(morph=lambda: morph, clef_screen=lambda: None))
        self.cli_main.apply_pack()
        self.assertIs(accel.ACCEL["morph"], morph)
        self.assertIsNone(accel.ACCEL["rotate"])           # a hook the pack does not replace: the Linux default
        self.assertIsNone(accel.ACCEL["warp_y"])
        self.assertIsNone(accel.ACCEL["clef_screen"])
        hooks.uninstall()
        hooks.install(fake_pack())
        self.cli_main.apply_pack()
        self.assertEqual(set(accel.ACCEL.values()), {None})

    def test_main_applies_the_pack_only_when_one_is_installed(self):
        with mock.patch.object(self.cli_main, "apply_pack") as ap, \
                mock.patch.object(sys, "argv", ["partitor", "--version"]), \
                contextlib.redirect_stdout(io.StringIO()):
            with self.assertRaises(SystemExit):
                self.cli_main._main()
            ap.assert_not_called()
            hooks.install(fake_pack())
            with self.assertRaises(SystemExit):
                self.cli_main._main()
            ap.assert_called_once()


@needs_deps
class OcrRunnerTests(unittest.TestCase):
    """vision.ocr_line with and without the OCR runner of a pack (hooks.ocr_runner)."""

    def setUp(self):
        import numpy as np
        self.np = np
        self.ink = np.zeros((10, 30), dtype=bool)
        self.ink[3:7, 5:25] = True

    def tess(self, **kw):
        state = {"path": None, "runner": None, "id": None}
        state.update(kw)
        return mock.patch.dict(vision._TESS, state)

    def test_linux_default_runs_the_program_as_before(self):
        import cv2
        done = mock.Mock(stdout=b" 12 \n")
        with self.tess(path="/usr/bin/tesseract"), \
                mock.patch.object(vision.subprocess, "run", return_value=done) as run:
            self.assertEqual(vision.ocr_line(self.ink, digits=True), "12")
            self.assertEqual(vision.ocr_line(self.ink), "12")
        cmd = run.call_args_list[0].args[0]
        self.assertEqual(cmd, ["/usr/bin/tesseract", "stdin", "stdout", "--psm", "7",
                               "-c", "tessedit_char_whitelist=0123456789"])
        self.assertEqual(run.call_args_list[1].args[0], ["/usr/bin/tesseract", "stdin", "stdout", "--psm", "7"])
        png = run.call_args_list[0].kwargs["input"]
        img = cv2.imdecode(self.np.frombuffer(png, self.np.uint8), cv2.IMREAD_GRAYSCALE)
        self.assertEqual(img.shape, (50, 70))                       # 20 px of paper on each side
        self.assertEqual(int(img[23, 25]), 0)
        self.assertEqual(int(img[0, 0]), 255)

    def test_no_program_and_no_runner_reads_nothing(self):
        with self.tess(), mock.patch.object(vision.subprocess, "run") as run:
            self.assertEqual(vision.ocr_line(self.ink), "")
        run.assert_not_called()

    def test_runner_gets_the_gray_image_and_the_digits_flag(self):
        seen = []

        def runner(gray, digits):
            seen.append((gray.copy(), digits))
            return "  Tenore \n I "
        with self.tess(path="/usr/bin/tesseract", runner=runner), \
                mock.patch.object(vision.subprocess, "run") as run:
            self.assertEqual(vision.ocr_line(self.ink), "Tenore I")
            vision.ocr_line(self.ink, digits=1)
        run.assert_not_called()                                    # the runner replaces the program
        gray, digits = seen[0]
        self.assertEqual((gray.dtype, gray.ndim, gray.shape), (self.np.uint8, 2, (50, 70)))
        self.assertEqual(set(self.np.unique(gray).tolist()), {0, 255})
        self.assertEqual(int((gray == 0).sum()), int(self.ink.sum()))
        self.assertIs(digits, False)
        self.assertIs(seen[1][1], True)

    def test_runner_is_not_called_for_an_empty_crop(self):
        runner = mock.Mock(return_value="x")
        with self.tess(runner=runner):
            self.assertEqual(vision.ocr_line(self.np.zeros((5, 5), dtype=bool)), "")
            self.assertEqual(vision.ocr_line(self.np.zeros((0, 5), dtype=bool)), "")
        runner.assert_not_called()

    def test_cache_id_follows_the_runner(self):
        with self.tess(runner=lambda g, d: "", id="wasm 5.1.0"):
            a = stagecache.tesseract_id()
            env_a = stagecache.environment_id()
        with self.tess(runner=lambda g, d: "", id="wasm 5.3.4"):
            b = stagecache.environment_id()
        with self.tess(runner=lambda g, d: ""):
            self.assertEqual(stagecache.tesseract_id(), "runner unknown")
        with self.tess():
            none = stagecache.environment_id()
        self.assertEqual(a, "runner wasm 5.1.0")
        self.assertEqual(len({env_a, b, none}), 3)

    def test_cache_id_without_runner_is_the_program(self):
        with self.tess():
            self.assertEqual(stagecache.tesseract_id(), "none")


class BoundaryTests(unittest.TestCase):
    """The rules of DESIGN.md §12.6, checked on the source."""

    def sources(self):
        return {p.name: p.read_text(encoding="utf-8") for p in sorted(PKG.glob("*.py"))}

    def test_core_has_no_os_checks_and_no_windows_code(self):
        bad = re.compile(r"\bos\.name\b|\bsys\.platform\b|platform\.system|\bmsvcrt\b|\bctypes\b|\bwindll\b|startfile")
        for name, code in self.sources().items():
            self.assertIsNone(bad.search(code), f"{name}: OS check or Windows code in the core")

    def test_core_never_imports_a_platform_pack(self):
        for name, code in self.sources().items():
            self.assertNotRegex(code, r"(import|from)\s+partitor_\w+", name)

    def test_hashed_modules_do_not_import_the_seam(self):
        hashed = stagecache.analysis_modules()
        self.assertNotIn("hooks", hashed)
        self.assertNotIn("outfile", hashed)
        for name in hashed:
            code = (PKG / f"{name}.py").read_text(encoding="utf-8")
            self.assertNotRegex(code, r"from \. import [^\n]*\bhooks\b|from \.hooks import", name)

    def test_accel_loads_no_image_package_and_names_the_hooks(self):
        code = (PKG / "accel.py").read_text(encoding="utf-8")
        self.assertNotRegex(code, r"(?m)^(import|from)\s+(cv2|numpy|pymupdf)")
        self.assertEqual(sorted(accel.ACCEL), sorted(["morph", "rotate", "warp_y", "dewarp", "components", "binarize", "divide", "clef_screen"]))
        self.assertTrue(set(accel.ACCEL) <= set(hooks.HOOKS))      # one function per hook, same name

    def test_hooks_imports_nothing_from_the_package(self):
        code = (PKG / "hooks.py").read_text(encoding="utf-8")
        self.assertNotRegex(code, r"^from \.|^import partitor", )

    def test_every_hook_has_a_linux_default(self):
        for name in hooks.HOOKS:
            self.assertTrue(callable(getattr(hooks, name)), name)

    def test_platform_docs_live_in_their_pack(self):
        root = PKG.parent.parent
        name = re.compile(r"windows|win32|macos|darwin|osx|browser|wasm|pyodide", re.I)
        core_docs = [p for p in (root / "docs").rglob("*") if p.is_file()] + list(root.glob("*.md"))
        # The three reference docs of the browser version live in docs/ on purpose (the README of the pack links them).
        allowed = {"BROWSER-PAGE.md", "BROWSER-INTERNALS.md", "BROWSER-DEPLOY.md"}
        for p in core_docs:
            if p.name in allowed:
                continue
            self.assertIsNone(name.search(p.name), f"{p.name}: a platform doc belongs in platforms/<os>/")

    def test_every_pack_has_its_own_readme(self):
        packs = [p for p in (PKG.parent.parent / "platforms").iterdir() if p.is_dir()]
        self.assertTrue(packs)
        for p in packs:
            self.assertTrue((p / "README.md").is_file(), f"{p.name}: no README.md")

    def test_render_and_proof_write_through_outfile(self):
        render = (PKG / "render.py").read_text(encoding="utf-8")
        self.assertNotIn(".save(", render)
        self.assertIn("outfile.save_pdf(", render)
        proof = (PKG / "proof.py").read_text(encoding="utf-8")
        self.assertNotIn("os.replace(tmp", proof)


class OutfileTests(unittest.TestCase):
    def test_write_text_leaves_the_old_file_when_the_write_fails(self):
        with tempfile.TemporaryDirectory() as td:
            p = Path(td, "x-score.yaml")
            outfile.write_text(p, "title: é\nkept: 1\n")
            self.assertEqual(p.read_bytes(), "title: é\nkept: 1\n".encode())
            with mock.patch.object(outfile, "sync", side_effect=OSError(28, "No space left on device")):
                with self.assertRaises(OSError):
                    outfile.write_text(p, "title: b\n")
            self.assertEqual(p.read_text(encoding="utf-8"), "title: é\nkept: 1\n")

    def test_replace_file_moves_a_file(self):
        with tempfile.TemporaryDirectory() as td:
            a, b = Path(td, "a"), Path(td, "b")
            a.write_text("1")
            outfile.replace_file(a, b)
            self.assertEqual(b.read_text(), "1")
            self.assertFalse(a.exists())

    def test_replace_file_names_the_file(self):
        with mock.patch.object(outfile.os, "replace", side_effect=PermissionError(13, "x", "/lib/parts/Flute.pdf")):
            with self.assertRaises(outfile.WriteDenied) as cm:
                outfile.replace_file("a.tmp", "Flute.pdf")
        self.assertIn("cannot write Flute.pdf", str(cm.exception))
        self.assertNotIn("/lib/", str(cm.exception))

    def test_replace_file_names_the_folder(self):
        with tempfile.TemporaryDirectory() as td:
            src = Path(td, "parts")
            src.mkdir()
            with mock.patch.object(outfile.os, "replace", side_effect=PermissionError(13, "x", str(src / "a.pdf"))):
                with self.assertRaises(outfile.WriteDenied) as cm:
                    outfile.replace_file(src, Path(td, "parts.prev"))
        self.assertIn("cannot move the folder parts", str(cm.exception))

    def test_replace_file_passes_other_errors(self):
        with mock.patch.object(outfile.os, "replace", side_effect=FileNotFoundError(2, "x")):
            with self.assertRaises(FileNotFoundError):
                outfile.replace_file("a", "b")

    def test_save_pdf_writes_the_file(self):
        doc = mock.Mock()
        outfile.save_pdf(doc, "a.pdf")
        doc.save.assert_called_once_with("a.pdf", garbage=3, deflate=True)

    def test_save_pdf_names_the_file(self):
        doc = mock.Mock()
        doc.save.side_effect = RuntimeError("code=2: cannot remove file 'parts\\01-Alto.pdf': Permission denied")
        with self.assertRaises(outfile.WriteDenied) as cm:
            outfile.save_pdf(doc, Path("parts/01-Alto.pdf"))
        self.assertIn("cannot write 01-Alto.pdf", str(cm.exception))

    def test_save_pdf_passes_other_errors(self):
        doc = mock.Mock()
        doc.save.side_effect = RuntimeError("disk full")
        with self.assertRaises(RuntimeError) as cm:
            outfile.save_pdf(doc, "a.pdf")
        self.assertNotIsInstance(cm.exception, outfile.WriteDenied)

    def test_save_pdf_on_a_read_only_folder(self):
        if hasattr(os, "geteuid") and os.geteuid() == 0:
            self.skipTest("root can write everywhere")
        import pymupdf
        with tempfile.TemporaryDirectory() as td:
            ro = Path(td, "ro")
            ro.mkdir()
            ro.chmod(0o500)
            try:
                doc = pymupdf.open()
                doc.new_page()
                with self.assertRaises(outfile.WriteDenied):
                    outfile.save_pdf(doc, ro / "a.pdf")
            finally:
                ro.chmod(0o700)


class TextFileNewlineTests(unittest.TestCase):
    """Text files that partitor writes have LF on every system (Windows would write CRLF)."""

    def test_every_write_text_sets_newline(self):
        for path in sorted(PKG.glob("*.py")):
            code = path.read_text(encoding="utf-8")
            for m in re.finditer(r"(?<!\btw)(?<!\boutfile)\.write_text\(", code):      # not the TextWriter of pymupdf (clef._clef_template)
                depth, i = 1, m.end()
                while depth:
                    depth += {"(": 1, ")": -1}.get(code[i], 0)
                    i += 1
                self.assertIn('newline="\\n"', code[m.end():i], f"{path.name}: write_text without newline")

    def test_write_text_with_newline_gives_lf(self):
        with tempfile.TemporaryDirectory() as td:
            p = Path(td, "a.yaml")
            p.write_text("a: 1\nb: 2\n", encoding="utf-8", newline="\n")
            self.assertEqual(p.read_bytes(), b"a: 1\nb: 2\n")
            outfile.write_text(p, "c: 3\nd: 4\n")                    # the writer of the files with work in them
            self.assertEqual(p.read_bytes(), b"c: 3\nd: 4\n")


@needs_deps
class WindowsFileNameTests(unittest.TestCase):
    """The names that partitor writes are safe on Windows without a name function."""
    FORBIDDEN = set('<>:"/\\|?*') | {chr(c) for c in range(32)}
    RESERVED = {"CON", "PRN", "AUX", "NUL", *(f"COM{n}" for n in range(1, 10)),
                *(f"LPT{n}" for n in range(1, 10))}

    def test_slug_has_no_forbidden_character(self):
        for title in ('Sonate: Allegro? "Zürich" <1>*', "a/b\\c|d", "Gegrüßet seist du...  "):
            slug = config.slugify(title)
            self.assertFalse(set(slug) & self.FORBIDDEN, slug)
            self.assertFalse(slug.endswith((".", " ")), slug)

    def test_part_file_name_is_not_a_reserved_name(self):
        for part in ("Con", "NUL", "aux", "Com1", "LPT9", "Flute: I?"):
            name = config.part_file_name(1, part, "")
            self.assertNotIn(name.split(".")[0].upper(), self.RESERVED, name)
            self.assertFalse(set(name) & self.FORBIDDEN, name)

    def test_part_file_name_has_a_number_before_the_slug(self):
        self.assertTrue(config.part_file_name(7, "Con", "").startswith("07-"))


@needs_deps
class CapabilityTests(unittest.TestCase):
    """No fork, no flock, no geteuid: the core checks the capability, not the OS."""

    def setUp(self):
        console._reset_counts()
        parallel._NO_FORK_WARNED.clear()

    def tearDown(self):
        parallel._NO_FORK_WARNED.clear()
        console._reset_counts()

    def no_fork(self):
        return mock.patch.object(hooks, "can_fork", return_value=False)

    def test_no_fork_gives_one_job_and_one_warning_when_more_were_asked(self):
        with self.no_fork(), contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(parallel.job_count("4", 1.0, 10), 1)       # --jobs above 1: one job
            self.assertEqual(parallel.job_count("3", 1.0, 10), 1)
        self.assertEqual(len(console._WARNINGS), 1)                     # one warning for the run
        self.assertIn("cannot fork", console._WARNINGS[0])

    def test_no_fork_and_no_request_gives_one_job_and_no_warning(self):
        with self.no_fork(), contextlib.redirect_stdout(io.StringIO()), \
                mock.patch.dict(os.environ, {"PARTITOR_JOBS": "1"}):
            self.assertEqual(parallel.job_count(None, 1.0, 10), 1)      # PARTITOR_JOBS=1 (the browser)
            self.assertEqual(parallel.job_count("auto", 1.0, 10), 1)
            self.assertEqual(parallel.job_count("1", 1.0, 10), 1)
        self.assertEqual(console._WARNINGS, [])

    def test_a_pack_that_cannot_fork_gives_one_job(self):
        try:
            hooks.install(fake_pack(can_fork=lambda: False))
            self.assertFalse(hooks.can_fork())
            with contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(parallel.job_count("4", 1.0, 10), 1)
            got = list(parallel.fork_map(lambda x: (x, os.getpid()), [1, 2], 2))
            self.assertEqual(got, [(1, os.getpid()), (2, os.getpid())])
        finally:
            hooks.uninstall()
        self.assertEqual(hooks.can_fork(), hasattr(os, "fork"))

    def test_one_item_needs_no_warning(self):
        with self.no_fork():
            self.assertEqual(parallel.job_count("4", 1.0, 1), 1)
        self.assertEqual(console._WARNINGS, [])

    def test_with_fork_the_count_is_as_before(self):
        with mock.patch.object(parallel, "mem_available", return_value=64 << 30):
            self.assertEqual(parallel.job_count("3", 1.0, 10), 3)
        self.assertEqual(console._WARNINGS, [])

    def test_fork_map_runs_in_this_process_without_fork(self):
        with self.no_fork():
            got = list(parallel.fork_map(lambda x: (x, os.getpid()), [1, 2, 3], 3))
        self.assertEqual(got, [(1, os.getpid()), (2, os.getpid()), (3, os.getpid())])

    def test_memory_comes_from_the_hook(self):
        try:
            hooks.install(fake_pack(available_memory=lambda: 123))
            self.assertEqual(parallel.mem_available(), 123)
        finally:
            hooks.uninstall()

    def test_worker_peak_without_resource_module(self):
        parallel.reset_fork_record()          # an earlier fork_map of this process left its child peaks
        with mock.patch.object(parallel, "resource", None):
            self.assertEqual(parallel.worker_peak_mb(), 0)

    def test_item_lock_without_flock_gives_no_lock(self):
        with tempfile.TemporaryDirectory() as td, mock.patch.object(library, "fcntl", None):
            with library.item_lock(Path(td)):
                pass

    def test_a_denied_output_gives_one_error_with_the_platform_hint(self):
        from partitor import cli_main
        for pack, hint in ((None, "write to the folder"), (fake_pack(locked_hint=lambda: "Close it."), "Close it.")):
            if pack:
                hooks.install(pack)
            try:
                err = io.StringIO()
                with mock.patch.object(cli_main, "_main", side_effect=outfile.WriteDenied("cannot write Flute.pdf: permission denied")), \
                        contextlib.redirect_stderr(err):
                    with self.assertRaises(SystemExit) as cm:
                        cli_main._guarded()
            finally:
                hooks.uninstall()
            self.assertEqual(cm.exception.code, 1)
            self.assertIn("Flute.pdf", err.getvalue())
            self.assertIn(hint, err.getvalue())
            self.assertEqual(err.getvalue().count("ERROR:"), 1)

    def test_swap_parts_reports_a_denied_folder(self):
        with tempfile.TemporaryDirectory() as td:
            item = Path(td)
            (item / "parts").mkdir()
            (item / library.PARTS_NEW).mkdir()
            with mock.patch.object(outfile.os, "replace",
                                   side_effect=PermissionError(13, "x", str(item / "parts" / "Flute.pdf"))):
                with self.assertRaises(outfile.WriteDenied) as cm:
                    library.swap_parts(item)
            self.assertIn("cannot move the folder parts", str(cm.exception))


if __name__ == "__main__":
    unittest.main()
