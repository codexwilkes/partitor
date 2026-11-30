# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Nathan Wilkes and partitor contributors
"""tools/test-live.sh, run without sudo: the engine of this tree on a temporary library."""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from support import SRC, needs_deps, setUpModule, tearDownModule  # noqa: E402,F401

SCRIPT = Path(__file__).resolve().parent.parent / "tools" / "test-live.sh"
ENGINE = os.path.abspath(SRC)
BASH = shutil.which("bash")


@unittest.skipUnless(BASH and sys.platform.startswith("linux"), "the live test is for Linux")
@needs_deps
class TestLiveScript(unittest.TestCase):
    def setUp(self):
        td = tempfile.TemporaryDirectory()
        self.addCleanup(td.cleanup)
        self.root = Path(td.name)
        self.lib = self.root / "library"
        for d in (self.lib / "inbox", self.lib / "library", self.root / "work", self.root / "tmp"):
            d.mkdir(parents=True)

    def run_script(self, *args, command=None, **env):
        command = command or (f"env PARTITOR_ALLOW_ROOT=1 PARTITOR_LIBRARY={self.lib} "
                              f"{sys.executable} {ENGINE}")
        full = dict(os.environ, PARTITOR_LIVE_CMD=command, PARTITOR_LIVE_LIBRARY=str(self.lib),
                    PARTITOR_LIVE_WORK=str(self.root / "work"), PYTHON=sys.executable,
                    TMPDIR=str(self.root / "tmp"), **env)
        return subprocess.run([BASH, str(SCRIPT), *args], capture_output=True, text=True,
                              env=full, timeout=900)

    def test_the_script_parses(self):
        r = subprocess.run([BASH, "-n", str(SCRIPT)], capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stderr)

    def test_a_full_run_passes_every_command(self):
        r = self.run_script("--make-pdf", str(self.root / "work" / "test-live.pdf"))
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        r = self.run_script()
        self.assertEqual(r.returncode, 0, r.stdout[-6000:] + r.stderr)
        self.assertIn(" 0 failed, 0 skipped", r.stdout)
        self.assertIn("PASS  analyse --all", r.stdout)
        self.assertEqual(list((self.lib / "inbox").iterdir()), [])

    def test_other_items_stay_and_a_missing_test_fails(self):
        other = self.lib / "library" / "2025-01-0001-other"
        other.mkdir()
        (other / "keep.txt").write_text("as it was", encoding="utf-8")
        cli = self.root / "cli.json"
        cli.write_text(json.dumps({"commands": [{"name": "zzz"}], "menu_keys": ["z"]}),
                       encoding="utf-8")
        r = self.run_script(PARTITOR_LIVE_CLI=str(cli))
        self.assertEqual(r.returncode, 1, r.stdout[-6000:] + r.stderr)
        self.assertIn("no test for the command: zzz", r.stdout)
        self.assertIn("no test for the item menu key: z", r.stdout)
        self.assertIn(" 2 failed, 4 skipped", r.stdout)      # only those two fail
        self.assertIn("SKIP  analyse --all", r.stdout)
        self.assertIn("PASS  no other item changed", r.stdout)
        self.assertEqual([p.name for p in other.iterdir()], ["keep.txt"])
        self.assertEqual((other / "keep.txt").read_text(encoding="utf-8"), "as it was")

    def test_it_does_not_start_with_a_pdf_in_the_inbox(self):
        (self.lib / "inbox" / "mine.pdf").write_bytes(b"x")
        r = self.run_script()
        self.assertEqual(r.returncode, 2, r.stdout + r.stderr)
        self.assertIn("empty inbox", r.stderr)
        self.assertEqual([p.name for p in (self.lib / "inbox").iterdir()], ["mine.pdf"])
        self.assertEqual(list((self.lib / "library").iterdir()), [])

    def test_it_does_not_start_when_another_version_is_installed(self):
        r = self.run_script(command="echo partitor 0.0.1")
        self.assertEqual(r.returncode, 2, r.stdout + r.stderr)
        self.assertIn("install this tree first", r.stderr)
        self.assertEqual(list((self.lib / "inbox").iterdir()), [])


if __name__ == "__main__":
    unittest.main()
