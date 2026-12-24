# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Nathan Wilkes
"""Tests of the Linux pack (platforms/linux, DESIGN.md §12.6): the Rust kernels called through ctypes, how they are
built and found, and that a run gives the same output with them, without them, and after a fault.

The kernels themselves are tested in tests/test_kernels.py, through the functions of this pack."""
import contextlib
import importlib.util
import io
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[3]
for _p in (str(ROOT / "platforms" / "linux"), str(ROOT / "lib"), str(ROOT / "tests")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import numpy as np  # noqa: E402
import kernels_lib  # noqa: E402
from support import make_score_pdf  # noqa: E402
import partitor_linux  # noqa: E402
from partitor import accel, cli_main, hooks, kernelcalls  # noqa: E402
from partitor_linux import native, pack  # noqa: E402

_spec = importlib.util.spec_from_file_location("build_kernels", ROOT / "platforms" / "linux" / "build-kernels.py")
bk = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(bk)
SOURCES = [Path("kernels") / n for n in native.SOURCES]


def crate_at(root: Path) -> Path:
    """crate_at -> root with a copy of the sources of the crate."""
    for rel in (*SOURCES, Path("kernels/rust-toolchain.toml")):
        (root / rel).parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(ROOT / rel, root / rel)
    return root


class PackCase(unittest.TestCase):
    """A temp partitor folder with the crate; native.find looks there. The state of the pack is fresh."""

    def setUp(self):
        td = tempfile.TemporaryDirectory()
        self.addCleanup(td.cleanup)
        self.root = crate_at(Path(td.name))
        find = native.find
        for p in (mock.patch.object(native, "find", lambda root=self.root: find(root)),
                  mock.patch.dict(pack._STATE, {"lib": None, "failed": False}),
                  mock.patch.dict(os.environ)):
            p.start()
            self.addCleanup(p.stop)
        os.environ.pop("PARTITOR_KERNELS", None)
        saved = dict(accel.ACCEL)
        self.addCleanup(lambda: (hooks.uninstall(), accel.ACCEL.update(saved)))

    def put(self, data: bytes | None = None) -> Path:
        """put -> the library path of the temp folder, filled with the kernels of this computer (or with data)."""
        path = native.library(self.root)
        path.parent.mkdir(exist_ok=True)
        path.write_bytes(kernels_lib.build().read_bytes() if data is None else data)
        return path


class TestFind(PackCase):
    def test_no_library_no_pack(self):
        self.assertIsNone(native.find())
        self.assertFalse(partitor_linux.install())
        self.assertIsNone(hooks.PACK)
        for name in pack.HOOKS:
            self.assertIsNone(getattr(pack, name)())

    def test_the_library_of_these_sources_is_used(self):
        path = self.put()
        self.assertEqual(native.find(), path)
        self.assertTrue(partitor_linux.install())
        self.assertIs(hooks.PACK, pack)

    def test_a_library_of_other_sources_is_not_used(self):
        self.put()
        with open(self.root / "kernels/src/lib.rs", "a", encoding="utf-8") as fh:
            fh.write("// changed\n")
        self.assertIsNone(native.find())
        self.assertFalse(partitor_linux.install())

    def test_the_setting_turns_the_kernels_off(self):
        path = self.put()
        for value, want in (("0", None), (" Off ", None), ("no", None), ("false", None), ("1", path), ("", path)):
            os.environ["PARTITOR_KERNELS"] = value
            self.assertEqual(native.find(), want, value)

    def test_the_id_follows_every_source_file(self):
        ids = {native.source_id(self.root)}
        for rel in SOURCES:
            with open(self.root / rel, "a", encoding="utf-8") as fh:
                fh.write("\n")
            ids.add(native.source_id(self.root))
        self.assertEqual(len(ids), 1 + len(SOURCES))
        (self.root / "kernels/native").mkdir()
        (self.root / SOURCES[0]).unlink()
        self.assertIsNone(native.find())                               # no sources: no answer, no error


class TestPack(PackCase):
    def test_the_pack_has_the_kernel_hooks_only_and_the_api_of_the_core(self):
        self.assertEqual(pack.API, hooks.API)
        self.assertEqual(pack.HOOKS, kernelcalls.NAMES)
        self.assertEqual(set(pack.HOOKS), set(accel.ACCEL))
        for name in pack.HOOKS:
            self.assertEqual(getattr(pack, name).__name__, name)

    def test_apply_pack_puts_the_kernels_into_the_core_and_loads_the_library_at_the_first_call(self):
        self.put()
        partitor_linux.install()
        cli_main.apply_pack()
        self.assertIsNone(pack._STATE["lib"])
        self.assertTrue(all(callable(fn) for fn in accel.ACCEL.values()))
        grey, bg = np.full((3, 4), 100, np.uint8), np.full((3, 4), 200, np.uint8)
        self.assertEqual(accel.ACCEL["divide"](grey, bg).tolist(), [[127] * 4] * 3)
        self.assertIsNotNone(pack._STATE["lib"])

    def test_a_file_that_is_no_library_gives_one_line_and_no_kernels(self):
        self.put(b"no library")
        fns = [getattr(pack, name)() for name in ("rotate", "divide")]
        page = np.zeros((50, 50), np.uint8)
        with contextlib.redirect_stdout(io.StringIO()) as out:
            self.assertIsNone(fns[0](page, 1 << 30, 0))
            self.assertIsNone(fns[1](page, page))
            self.assertIsNone(pack.rotate())                           # off for the rest of the process
        self.assertEqual(out.getvalue().count("kernel library failed"), 1)
        self.assertEqual(len(out.getvalue().splitlines()), 1)

    def test_a_call_that_raises_gives_one_line_and_turns_the_kernels_off(self):
        self.put()
        page = np.zeros((50, 50), np.uint8)
        fns = [getattr(pack, name)() for name in ("rotate", "binarize")]
        with mock.patch.object(native.Native, "rotate", side_effect=ValueError("no")), \
                contextlib.redirect_stdout(io.StringIO()) as out:
            self.assertIsNone(fns[0](page, 1 << 30, 0))
            self.assertIsNone(fns[1](page, 100, 200))
        self.assertEqual(out.getvalue(), "(kernel rotate failed: ValueError: no; using OpenCV and numpy)\n")

    def test_the_clef_screen_declines_what_would_leave_the_arrays(self):
        fn = kernels_lib.adapter(kernels_lib.load())["clef_screen"]
        one, taps, tpl = np.ones((9, 12), np.uint8), np.ones(3, np.float32), [(0, np.ones((4, 5), bool))]
        self.assertIsNotNone(fn(one, one, one, 2, taps, tpl, [(0, 2)]))
        self.assertIsNone(fn(one, one, one, 2, taps, tpl, [(1, 2)]))    # no template 1
        self.assertIsNone(fn(one, one, one, 2, taps, tpl, [(-1, 2)]))
        self.assertIsNone(fn(one, one, one, 2, taps, tpl, []))
        self.assertIsNone(fn(one, one, one, 2, taps, [], [(0, 2)]))
        self.assertIsNone(fn(one, one, one, -1, taps, tpl, [(0, 2)]))
        self.assertIsNone(fn(one, one[:5], one, 2, taps, tpl, [(0, 2)]))
        wide = np.ones((9, 6000), np.uint8)                            # a matrix of 6000 x 6000 float64
        self.assertIsNone(fn(wide, wide, wide, 2, taps, tpl, [(0, 2)]))


class TestBuild(PackCase):
    def setUp(self):
        super().setUp()
        p = mock.patch.object(bk, "ROOT", self.root)
        p.start()
        self.addCleanup(p.stop)

    def run_main(self, *argv, cargo="cargo", build=None) -> tuple[int, str]:
        with mock.patch.object(bk, "find_cargo", return_value=cargo), \
                mock.patch.object(bk, "build", side_effect=build or (lambda cargo, work: kernels_lib.build())), \
                contextlib.redirect_stdout(io.StringIO()) as out:
            return bk.main(list(argv)), out.getvalue()

    def test_builds_checks_and_installs_once(self):
        old = self.root / "kernels/native/libkernels-0123456789abcdef.so"
        old.parent.mkdir()
        old.write_bytes(b"old")
        self.assertEqual(self.run_main("--check"), (3, "kernels are not built for the current sources\n"))
        mask = os.umask(0o077)                                         # a strict umask: the service user must read it
        self.addCleanup(os.umask, mask)
        rc, out = self.run_main()
        self.assertEqual(rc, 0, out)
        path = native.library(self.root)
        self.assertEqual([p.name for p in path.parent.iterdir()], [path.name])      # the old library is gone, no temp file
        self.assertEqual((path.stat().st_mode & 0o777, path.parent.stat().st_mode & 0o777), (0o644, 0o755))
        self.assertEqual(out, f"built the kernels: kernels/native/{path.name}\n")
        rc, out = self.run_main("--check", cargo=None)
        self.assertEqual((rc, out), (0, f"kernels are built: kernels/native/{path.name}\n"))
        self.assertEqual(self.run_main(build=AssertionError("built again"))[0], 0)

    def test_no_cargo_is_an_answer_of_its_own(self):
        for argv in ((), ("--check",)):
            self.assertEqual(self.run_main(*argv, cargo=None), (4, "kernels are not built: cargo 1.88 or later is missing\n"))

    def test_the_newest_cargo_that_is_new_enough_is_taken(self):
        a, b, home = (self.root / x for x in ("a", "b", "home/.cargo/bin"))

        def cargo(folder, name, version):
            folder.mkdir(parents=True, exist_ok=True)
            (folder / name).write_text(f"#!/bin/sh\necho 'cargo {version} (x)'\n")
            (folder / name).chmod(0o755)
        os.environ.update(PATH=os.pathsep.join(["", "rel", str(a), str(b)]), HOME=str(self.root / "home"))
        self.assertIsNone(bk.find_cargo())
        cargo(a, "cargo", "1.75.0")
        self.assertIsNone(bk.find_cargo())                             # the cargo package of Ubuntu 24.04
        cargo(a, "cargo-1.89", "1.89.0")
        cargo(b, "cargo-1.91", "1.91.1")
        cargo(b, "cargo-1.99-doc", "1.99.0")                           # another program
        self.assertEqual(bk.find_cargo(), str(b / "cargo-1.91"))
        cargo(home, "cargo", "1.100.1")
        self.assertEqual(bk.find_cargo(), str(home / "cargo"))
        (home / "cargo").write_text("#!/bin/sh\nexit 1\n")              # rustup without a default toolchain
        self.assertEqual(bk.find_cargo(), str(b / "cargo-1.91"))
        for folder in ("home/.rustup", "elsewhere"):                   # its toolchains are found without it
            cargo(self.root / folder / "toolchains/1.100.1-x/bin", "cargo", "1.100.1")
            self.assertEqual(bk.find_cargo(), str(self.root / folder / "toolchains/1.100.1-x/bin/cargo"))
            os.environ["RUSTUP_HOME"] = str(self.root / "elsewhere")

    def test_a_build_that_fails_installs_nothing(self):
        rc, out = self.run_main(build=RuntimeError("cargo build failed:\n  error: lock file version 4"))
        self.assertEqual(rc, 1)
        self.assertIn("lock file version 4", out)
        self.assertFalse((self.root / "kernels/native").exists())

    def test_a_kernel_with_another_answer_is_not_installed(self):
        real = native.Native.binarize

        def wrong(self, norm, h, w, otsu, guard, out):
            real(self, norm, h, w, otsu, guard, out)
            out[-1, -1] ^= 1
        with mock.patch.object(native.Native, "binarize", wrong):
            rc, out = self.run_main()
        self.assertEqual(rc, 1)
        self.assertIn("other output than OpenCV and numpy in binarize\n", out)
        self.assertEqual(list((self.root / "kernels/native").iterdir()), [])

    def test_the_comparison_sees_each_kernel(self):
        path = kernels_lib.build()
        self.assertEqual(bk.differences(path), [])
        for method, name in (("morph", "morph"), ("rotate", "rotate"), ("warpY", "warp_y"), ("dewarp", "dewarp"),
                             ("divide", "divide"), ("components", "components"), ("clefScores", "clef_screen")):
            real = getattr(native.Native, method)

            def wrong(self, *args, real=real, method=method):
                got = real(self, *args)
                if method == "clefScores":
                    got[0] += 0.01
                else:
                    args[-1][5, 5] ^= 1                                # the image or the labels
                return got
            with self.subTest(name), mock.patch.object(native.Native, method, wrong):
                self.assertEqual(bk.differences(path), [name])

    def test_cargo_gets_a_copy_of_the_crate_and_no_network(self):
        seen = {}

        def run(cmd, cwd, env, **kw):
            seen.update(cmd=cmd, env=env, files=sorted(p.name for p in Path(cwd).iterdir()), cwd=Path(cwd))
            rel = Path(env["CARGO_TARGET_DIR"]) / "release"
            rel.mkdir(parents=True)
            (rel / "libkernels.so").write_bytes(b"x")
            return subprocess.CompletedProcess(cmd, 0, "", "")
        (self.root / "kernels/target").mkdir()
        with tempfile.TemporaryDirectory() as td, mock.patch.object(bk.subprocess, "run", run):
            lib = bk.build("/opt/x/cargo", Path(td), self.root)
            self.assertEqual(lib, Path(td) / "target/release/libkernels.so")
            self.assertEqual(seen["cwd"], Path(td) / "kernels")
        self.assertEqual(seen["cmd"], ["/opt/x/cargo", "build", "--release", "--locked", "--offline"])
        self.assertEqual(seen["files"], ["Cargo.lock", "Cargo.toml", "src"])
        self.assertTrue(seen["env"]["PATH"].startswith("/opt/x" + os.pathsep))
        self.assertNotIn("RUSTC", seen["env"])
        for name in ("cargo-1.91", "rustc-1.91"):
            (self.root / name).write_text("")
        with tempfile.TemporaryDirectory() as td, mock.patch.object(bk.subprocess, "run", run):
            bk.build(str(self.root / "cargo-1.91"), Path(td), self.root)
        self.assertEqual(seen["env"]["RUSTC"], str(self.root / "rustc-1.91"))
        fail = subprocess.CompletedProcess([], 101, "", "a\nerror: no\n")
        with tempfile.TemporaryDirectory() as td, mock.patch.object(bk.subprocess, "run", return_value=fail), \
                self.assertRaisesRegex(RuntimeError, "error: no") as got:
            bk.build("cargo", Path(td), self.root)
        self.assertNotIn("linker", str(got.exception))
        with tempfile.TemporaryDirectory() as td, mock.patch.object(bk.subprocess, "run", return_value=fail), \
                mock.patch.object(bk.shutil, "which", return_value=None), \
                self.assertRaisesRegex(RuntimeError, r"the linker cc is missing \(sudo apt install gcc libc6-dev\)"):
            bk.build("cargo", Path(td), self.root)


class TestWholeRun(PackCase):
    """The launcher in a copy of the partitor folder: with kernels, switched off, and with a file that is no library."""

    def setUp(self):
        super().setUp()
        skip = shutil.ignore_patterns("__pycache__")
        shutil.copytree(ROOT / "lib", self.root / "lib", ignore=skip)
        shutil.copytree(ROOT / "platforms/linux", self.root / "platforms/linux", ignore=skip)
        shutil.copytree(ROOT / "share", self.root / "share", ignore=skip)
        shutil.copyfile(ROOT / "VERSION", self.root / "VERSION")

    def engine(self, *args, **env) -> subprocess.CompletedProcess:
        full = {k: v for k, v in os.environ.items() if not k.startswith("PARTITOR_")}
        full.update(PARTITOR_ALLOW_ROOT="1", PARTITOR_CACHE="0", PARTITOR_JOBS="1", **env)
        return subprocess.run([sys.executable, str(self.root / "lib/partitor-engine"), *args], cwd=self.root, env=full,
                              capture_output=True, text=True, stdin=subprocess.DEVNULL, timeout=300)

    def kernels_line(self, **env) -> str:
        return next(x for x in self.engine("--sandbox-check", **env).stdout.splitlines() if " kernels:" in x)

    def test_the_self_test_names_the_kernels(self):
        none = "ok   kernels: none (OpenCV and numpy, the same output)"
        self.assertEqual(self.kernels_line(), none)
        self.put()
        self.assertEqual(self.kernels_line(), "ok   kernels: Rust")
        self.assertEqual(self.kernels_line(PARTITOR_KERNELS="0"), none)
        self.put(b"no library")                                        # the check calls a kernel, not only looks for the file
        self.assertEqual(self.kernels_line(), "ok   kernels: built, but they do not run (OpenCV and numpy, the same output)")

    def test_the_output_is_the_same_with_and_without_kernels_and_after_a_fault(self):
        make_score_pdf(self.root / "score.pdf", curve=6.0)
        runs = {}
        for name, data, env in (("off", None, {"PARTITOR_KERNELS": "0"}), ("on", None, {}), ("broken", b"no library", {})):
            self.put(data)
            r = self.engine("detect", "score.pdf", "--out", name, **env)
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
            self.assertEqual("kernel library failed" in r.stdout, name == "broken", r.stdout)
            out = self.root / name
            runs[name] = {str(p.relative_to(out)): p.read_bytes() for p in sorted(out.rglob("*")) if p.is_file()}
        self.assertIn("layout.yaml", runs["off"])
        self.assertEqual(runs["on"], runs["off"])
        self.assertEqual(runs["broken"], runs["off"])

    def test_a_pack_that_cannot_be_imported_does_not_stop_a_command(self):
        self.put()
        (self.root / "platforms/linux/partitor_linux/__init__.py").write_text("raise RuntimeError('broken pack')\n")
        r = self.engine("--version")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("(kernels not used: RuntimeError: broken pack; using OpenCV and numpy)", r.stderr)

    def test_a_light_command_with_kernels_loads_no_image_package(self):
        self.put()
        for d in ("inbox", "library"):
            (self.root / "store" / d).mkdir(parents=True)
        code = ("import runpy, sys\nsys.argv = ['partitor-engine', 'list']\n"
                "try:\n    runpy.run_path(%r, run_name='__main__')\nexcept SystemExit as e:\n    rc = e.code\n"
                "print(rc, sorted(m for m in ('cv2', 'numpy', 'pymupdf', 'ctypes') if m in sys.modules),"
                " 'partitor_linux.pack' in sys.modules)") % str(self.root / "lib/partitor-engine")
        env = {k: v for k, v in os.environ.items() if not k.startswith("PARTITOR_")}
        env.update(PARTITOR_ALLOW_ROOT="1", PARTITOR_LIBRARY=str(self.root / "store"))
        r = subprocess.run([sys.executable, "-c", code], env=env, capture_output=True, text=True, stdin=subprocess.DEVNULL, timeout=60)
        self.assertEqual(r.stdout.strip().splitlines()[-1], "0 [] True", r.stdout + r.stderr)


if __name__ == "__main__":
    unittest.main()
