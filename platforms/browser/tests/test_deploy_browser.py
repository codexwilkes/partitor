# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Nathan Wilkes and partitor contributors
"""Tests for platforms/browser/deploy-browser.sh: settings, the env file, the clean-tree check,
the Node check and the dry run. Nothing is built or uploaded: each test runs a copy of the
script in a temporary git repository, with stub programs on PATH. tests/test_packs.py loads them.

    venv/bin/python3 -m unittest -v tests/test_packs.py
"""
import shutil
import stat
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
SCRIPT = ROOT / "platforms" / "browser" / "deploy-browser.sh"
TOKEN = "tok-SECRET-1234"
SETTINGS = {"CLOUDFLARE_API_TOKEN": TOKEN, "CLOUDFLARE_ACCOUNT_ID": "acct-5678",
            "CF_BROWSER_PROJECT": "partitor-test"}


@unittest.skipUnless(shutil.which("bash") and shutil.which("git"), "needs bash and git")
class DeployBrowserTests(unittest.TestCase):
    def setUp(self):
        self.d = Path(tempfile.mkdtemp(prefix="deploy-"))
        self.addCleanup(shutil.rmtree, self.d)
        self.repo = self.d / "repo"
        pack = self.repo / "platforms" / "browser"
        pack.mkdir(parents=True)
        self.script = pack / "deploy-browser.sh"
        shutil.copyfile(SCRIPT, self.script)
        self.script.chmod(0o755)
        (self.repo / ".gitignore").write_text("/.local/\n/platforms/browser/dist/\n", encoding="utf-8")
        git = ["git", "-C", str(self.repo), "-c", "user.name=t", "-c", "user.email=you@example.com"]
        subprocess.run(git[:3] + ["init", "-q"], check=True)
        subprocess.run(git + ["add", "-A"], check=True)
        subprocess.run(git + ["commit", "-q", "-m", "x"], check=True)
        self.bin = self.d / "bin"
        self.bin.mkdir()
        self.calls = self.d / "calls.txt"
        self.stub("node", 'echo "${NODE_VERSION:-v22.12.0}"')
        # The stub build makes the files that the script checks; the stub wrangler records its arguments.
        self.stub("fakepython", 'd="$(dirname "$1")/dist"; mkdir -p "$d"\n'
                  'for f in _headers _redirects build.json SOURCE.txt; do : > "$d/$f"; done\n'
                  f'echo "build $*" >> "{self.calls}"')
        self.stub("fakewrangler", f'echo "wrangler $*" >> "{self.calls}"; '
                  f'[ "$CLOUDFLARE_API_TOKEN" = "{TOKEN}" ] && echo "token ok" >> "{self.calls}"')

    def stub(self, name: str, body: str) -> None:
        p = self.bin / name
        p.write_text(f"#!/bin/sh\n{body}\n", encoding="utf-8")
        p.chmod(0o755)

    def run_script(self, *args, settings=SETTINGS, extra=None):
        env = {"PATH": f"{self.bin}:/usr/bin:/bin", "HOME": str(self.d),
               "PYTHON": str(self.bin / "fakepython"), "WRANGLER": str(self.bin / "fakewrangler")}
        env.update(settings)
        env.update(extra or {})
        return subprocess.run(["bash", str(self.script), *args], env=env, capture_output=True,
                              text=True, timeout=60)

    def env_file(self, text: str, mode: int = 0o600) -> Path:
        d = self.repo / ".local"
        d.mkdir(exist_ok=True)
        p = d / "browser-deploy.env"
        p.write_text(text, encoding="utf-8")
        p.chmod(mode)
        return p

    def calls_text(self) -> str:
        return self.calls.read_text(encoding="utf-8") if self.calls.exists() else ""

    def test_missing_settings_are_named_and_nothing_runs(self):
        r = self.run_script(settings={})
        self.assertEqual(r.returncode, 1)
        self.assertIn("CLOUDFLARE_API_TOKEN CLOUDFLARE_ACCOUNT_ID CF_BROWSER_PROJECT", r.stderr)
        self.assertEqual(self.calls_text(), "")

    def test_unknown_option_is_exit_2(self):
        self.assertEqual(self.run_script("--now").returncode, 2)

    def test_help_prints_the_usage(self):
        r = self.run_script("--help", settings={})
        self.assertEqual(r.returncode, 0)
        self.assertIn("deploy-browser.sh [--dry-run] [--allow-dirty]", r.stdout)

    def test_dry_run_prints_the_commands_and_not_the_token(self):
        r = self.run_script("--dry-run")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("pages deploy", r.stdout)
        self.assertIn("--project-name partitor-test --branch main", r.stdout)
        self.assertIn("--commit-dirty=false", r.stdout)
        self.assertNotIn(TOKEN, r.stdout + r.stderr)
        self.assertEqual(self.calls_text(), "")

    def test_deploy_builds_then_uploads_dist(self):
        r = self.run_script()
        self.assertEqual(r.returncode, 0, r.stderr)
        lines = self.calls_text().splitlines()
        self.assertTrue(lines[0].startswith("build ") and lines[0].endswith("build-browser.py"), lines)
        self.assertIn("pages deploy", lines[1])
        self.assertIn(str(self.script.parent / "dist"), lines[1])
        self.assertEqual(lines[2], "token ok")
        self.assertNotIn(TOKEN, r.stdout + r.stderr)

    def test_settings_come_from_the_env_file_without_running_it(self):
        mark = self.d / "ran"
        lines = [f"{k}={v}" for k, v in SETTINGS.items()] + [f"X=$(touch {mark})", f"touch {mark}"]
        self.env_file("\n".join(lines) + "\n")
        r = self.run_script(settings={})
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("token ok", self.calls_text())
        self.assertFalse(mark.exists())

    def test_quoted_value_in_the_env_file(self):
        self.env_file("".join(f'{k}="{v}"\n' for k, v in SETTINGS.items()))
        r = self.run_script("--dry-run", settings={})
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("--project-name partitor-test ", r.stdout)

    def test_env_file_that_others_can_read_is_refused(self):
        self.env_file("".join(f"{k}={v}\n" for k, v in SETTINGS.items()), mode=0o644)
        r = self.run_script("--dry-run", settings={})
        self.assertEqual(r.returncode, 1)
        self.assertIn("chmod 600", r.stderr)
        self.assertNotIn(TOKEN, r.stdout + r.stderr)

    def test_bad_project_name_is_refused(self):
        r = self.run_script("--dry-run", settings=dict(SETTINGS, CF_BROWSER_PROJECT="Bad Name"))
        self.assertEqual(r.returncode, 1)
        self.assertIn("not a Pages project name", r.stderr)

    def test_local_changes_are_refused(self):
        (self.repo / "new.txt").write_text("x", encoding="utf-8")
        r = self.run_script()
        self.assertEqual(r.returncode, 1)
        self.assertIn("local changes", r.stderr)
        self.assertEqual(self.calls_text(), "")

    def test_allow_dirty_uploads_and_says_so(self):
        (self.repo / "new.txt").write_text("x", encoding="utf-8")
        r = self.run_script("--allow-dirty")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("--commit-dirty=true", self.calls_text())

    def test_old_node_is_refused_before_the_build(self):
        r = self.run_script(extra={"NODE_VERSION": "v22.11.0"})
        self.assertEqual(r.returncode, 1)
        self.assertIn("Node 22.12 or later", r.stderr)
        self.assertEqual(self.calls_text(), "")

    def test_newer_node_is_accepted(self):
        self.assertEqual(self.run_script(extra={"NODE_VERSION": "v26.1.0"}).returncode, 0)

    def test_missing_build_output_stops_before_the_upload(self):
        self.stub("fakepython", f'echo "build $*" >> "{self.calls}"')
        r = self.run_script()
        self.assertEqual(r.returncode, 1)
        self.assertIn("missing after the build", r.stderr)
        self.assertNotIn("pages deploy", self.calls_text())

    def test_script_is_executable_in_the_repo(self):
        self.assertTrue(SCRIPT.stat().st_mode & stat.S_IXUSR)


if __name__ == "__main__":
    unittest.main()
