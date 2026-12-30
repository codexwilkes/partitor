# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Nathan Wilkes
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
# the jobs of a CI run in which every required job passed; macOS (best effort) still runs
JOBS_OK = ("repo gate and shellcheck\tsuccess\ntests (Ubuntu 24.04, Python 3.12)\tsuccess\n"
           "tests (macOS, best effort)\t\n")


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
        shutil.copytree(SCRIPT.parent / "deploy", pack / "deploy")
        (self.repo / ".gitignore").write_text("/.local/\n/platforms/browser/dist/\n", encoding="utf-8")
        git = ["git", "-C", str(self.repo), "-c", "user.name=t", "-c", "user.email=you@example.com"]
        self.git = git
        subprocess.run(git[:3] + ["init", "-q"], check=True)
        subprocess.run(git + ["add", "-A"], check=True)
        subprocess.run(git + ["commit", "-q", "-m", "x"], check=True)
        subprocess.run(git + ["tag", "-a", "1.0.0", "-m", "one"], check=True)
        subprocess.run(git + ["tag", "light"], check=True)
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
        # The stub gh: `run list` prints the CI runs of the commit (GH_RUNS, default 11); `api` prints
        # the jobs of a run as "name<TAB>conclusion" lines (GH_JOBS_<run>, else GH_JOBS, else
        # JOBS_OK); GH_FAIL=1 makes gh fail.
        self.stub("gh", 'echo "gh $*" >> "' + str(self.calls) + '"\n'
                  '[ "${GH_FAIL:-}" = 1 ] && exit 1\n'
                  'case "$1" in\n'
                  '  run) printf "%s\\n" ${GH_RUNS-11} ;;\n'
                  '  api) id=$(echo "$2" | sed "s|.*/runs/\\([0-9]*\\)/jobs.*|\\1|")\n'
                  '       eval "j=\\${GH_JOBS_$id-\\${GH_JOBS-$JOBS_OK}}"; printf "%b" "$j" ;;\n'
                  'esac')

    def stub(self, name: str, body: str) -> None:
        p = self.bin / name
        p.write_text(f"#!/bin/sh\n{body}\n", encoding="utf-8")
        p.chmod(0o755)

    def run_script(self, *args, settings=SETTINGS, extra=None):
        env = {"PATH": f"{self.bin}:/usr/bin:/bin", "HOME": str(self.d), "JOBS_OK": JOBS_OK,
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

    def locked(self, version="4.166.0"):
        """locked -> the run settings without WRANGLER; the stub npm installs a wrangler that gives
        this version and records each install."""
        self.stub("npm", f'echo "npm $* in $(pwd)" >> "{self.calls}"\n'
                  'mkdir -p node_modules/.bin\n'
                  f'printf \'#!/bin/sh\\nif [ "$1" = --version ]; then echo {version}; '
                  f'else echo "wrangler $*" >> "{self.calls}"; fi\\n\' > node_modules/.bin/wrangler\n'
                  'chmod 755 node_modules/.bin/wrangler')
        return {"WRANGLER": "", "PARTITOR_DEPLOY_CACHE": str(self.d / "cache")}

    def test_the_lock_pins_the_version_of_the_script(self):
        import json
        pkg = json.loads((SCRIPT.parent / "deploy" / "package.json").read_text(encoding="utf-8"))
        lock = json.loads((SCRIPT.parent / "deploy" / "package-lock.json").read_text(encoding="utf-8"))
        want = next(ln.split("=")[1] for ln in SCRIPT.read_text(encoding="utf-8").splitlines()
                    if ln.startswith("WRANGLER_VERSION="))
        self.assertEqual(pkg["devDependencies"]["wrangler"], want)
        self.assertEqual(lock["packages"]["node_modules/wrangler"]["version"], want)
        self.assertTrue(all(v.get("integrity") for k, v in lock["packages"].items() if k))
        self.assertNotIn("npx", SCRIPT.read_text(encoding="utf-8").split("set -euo pipefail")[1])

    def test_the_locked_wrangler_is_installed_once_and_used(self):
        extra = self.locked()
        r = self.run_script("--dry-run", extra=extra)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("npm ci --no-audit --no-fund", r.stdout)
        self.assertEqual(self.calls_text(), "")
        for _ in range(2):
            r = self.run_script(extra=extra)
            self.assertEqual(r.returncode, 0, r.stderr)
        calls = self.calls_text()
        self.assertEqual(calls.count("npm ci --no-audit --no-fund"), 1, calls)
        self.assertEqual(calls.count("wrangler pages deploy"), 2, calls)

    def test_a_locked_wrangler_of_another_version_stops_the_deploy(self):
        r = self.run_script(extra=self.locked("4.1.0"))
        self.assertEqual(r.returncode, 1)
        self.assertIn("is not 4.166.0", r.stderr)
        self.assertNotIn("pages deploy", self.calls_text())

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
        self.assertIn("deploy-browser.sh [--dry-run] [--allow-dirty] [--ref TAG]", r.stdout)
        self.assertIn("passed CI", r.stdout)
        self.assertIn("--dry-run checks the settings and Node", r.stdout)
        self.assertTrue(r.stdout.rstrip().endswith("Exit codes: 0 ok; 1 a check or a step failed; 2 bad option."), r.stdout)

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
        self.assertIn("Access must ask for a log-in", r.stdout)  # the test project is behind Access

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

    def nvm_node(self, version: str) -> None:
        d = self.d / ".nvm" / "versions" / "node" / version / "bin"
        d.mkdir(parents=True)
        (d / "node").write_text(f'#!/bin/sh\necho "{version}"\n', encoding="utf-8")
        (d / "node").chmod(0o755)

    def test_old_node_uses_the_oldest_nvm_node_that_is_new_enough(self):
        # 2026-12-21: the default node was 20; the deploy stopped although nvm had 22 and later.
        for v in ("v20.20.2", "v22.11.0", "v22.23.5", "v24.22.3"):
            self.nvm_node(v)
        r = self.run_script(extra={"NODE_VERSION": "v20.20.2"})
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("using Node v22.23.5 of nvm", r.stdout)

    def test_old_node_without_nvm_says_how_to_get_one(self):
        r = self.run_script(extra={"NODE_VERSION": "v20.20.2"})
        self.assertEqual(r.returncode, 1)
        self.assertIn("nvm install 22", r.stderr)

    def test_dry_run_checks_node(self):
        r = self.run_script("--dry-run", extra={"NODE_VERSION": "v20.20.2"})
        self.assertEqual(r.returncode, 1)
        self.assertIn("Node 22.12 or later", r.stderr)

    def test_missing_build_output_stops_before_the_upload(self):
        self.stub("fakepython", f'echo "build $*" >> "{self.calls}"')
        r = self.run_script()
        self.assertEqual(r.returncode, 1)
        self.assertIn("missing after the build", r.stderr)
        self.assertNotIn("pages deploy", self.calls_text())

    def wrangler_line(self) -> str:
        return next(x for x in self.calls_text().splitlines() if x.startswith("wrangler "))

    def test_ref_builds_the_tag_in_a_worktree_and_removes_it(self):
        (self.repo / "new.txt").write_text("x", encoding="utf-8")  # local changes do not matter
        r = self.run_script("--ref", "1.0.0", extra={"TMPDIR": str(self.d)})
        self.assertEqual(r.returncode, 0, r.stderr)
        wt = self.d / "partitor-deploy-1.0.0-"
        build = next(x for x in self.calls_text().splitlines() if x.startswith("build "))
        self.assertIn(str(wt), build)
        self.assertIn(str(wt), self.wrangler_line())
        self.assertNotIn(str(self.script.parent), self.wrangler_line())
        head = subprocess.run(self.git[:3] + ["rev-parse", "1.0.0^{commit}"], capture_output=True,
                              text=True, check=True).stdout.strip()
        self.assertIn(f"--commit-hash {head} --commit-dirty=false", self.wrangler_line())
        self.assertEqual([x for x in self.d.iterdir() if x.name.startswith("partitor-deploy-")], [])
        wts = subprocess.run(self.git[:3] + ["worktree", "list"], capture_output=True, text=True).stdout
        self.assertEqual(len(wts.splitlines()), 1, wts)

    def test_ref_must_be_an_annotated_tag(self):
        for ref in ("light", "nope", "main"):
            r = self.run_script("--dry-run", "--ref", ref)
            self.assertEqual(r.returncode, 1, ref)
            self.assertIn("not an annotated tag", r.stderr)

    def test_ref_needs_a_tag_name_and_refuses_allow_dirty(self):
        self.assertEqual(self.run_script("--ref").returncode, 2)
        self.assertEqual(self.run_script("--ref", "--dry-run").returncode, 2)
        self.assertEqual(self.run_script("--dry-run", "--ref", "../x").returncode, 2)
        r = self.run_script("--dry-run", "--allow-dirty", "--ref", "1.0.0")
        self.assertEqual(r.returncode, 2)
        self.assertIn("does not go with --ref", r.stderr)

    def test_public_project_refuses_a_deploy_without_ref(self):
        r = self.run_script("--dry-run", settings=dict(SETTINGS, CF_BROWSER_PROJECT="partitor-app"))
        self.assertEqual(r.returncode, 1)
        self.assertIn("takes a tag only", r.stderr)

    def test_public_project_takes_a_tag_that_passed_ci(self):
        r = self.run_script("--ref", "1.0.0", settings=dict(SETTINGS, CF_BROWSER_PROJECT="partitor-app"),
                            extra={"TMPDIR": str(self.d)})
        self.assertEqual(r.returncode, 0, r.stderr)
        commit = subprocess.run(self.git + ["rev-parse", "1.0.0^{commit}"], capture_output=True, text=True,
                                check=True).stdout.strip()
        self.assertIn(f"gh run list --workflow ci.yml --commit {commit}", self.calls_text())
        self.assertNotIn("gh release", self.calls_text())
        self.assertIn("--project-name partitor-app", self.wrangler_line())

    def test_public_project_upload_says_no_log_in(self):
        r = self.run_script("--ref", "1.0.0", settings=dict(SETTINGS, CF_BROWSER_PROJECT="partitor-app"),
                            extra={"TMPDIR": str(self.d)})
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("no log-in", r.stdout)                     # the public project is open
        self.assertNotIn("Access must ask", r.stdout)

    def test_public_project_refuses_a_tag_without_a_passed_ci_run(self):
        app = dict(SETTINGS, CF_BROWSER_PROJECT="partitor-app")
        cases = {"no run": {"GH_RUNS": ""}, "gh fails": {"GH_FAIL": "1"},
                 "a required job failed": {"GH_JOBS": "repo gate and shellcheck\tsuccess\ntests (Ubuntu)\tfailure\n"},
                 "a required job runs": {"GH_JOBS": "repo gate and shellcheck\tsuccess\ntests (Ubuntu)\t\n"},
                 "no required job": {"GH_JOBS": "tests (macOS, best effort)\tsuccess\n"},
                 "no jobs": {"GH_JOBS": ""}}
        for why, extra in cases.items():
            with self.subTest(why=why):
                r = self.run_script("--ref", "1.0.0", settings=app, extra=extra)
                self.assertEqual(r.returncode, 1, why)
                self.assertIn("no CI run found whose required jobs all passed", r.stderr)
        self.assertNotIn("wrangler", self.calls_text())

    def test_public_project_does_not_wait_for_the_best_effort_job(self):
        # 0.56.0 (P-734): the macOS job runs or failed; the required jobs passed: deploy
        app = dict(SETTINGS, CF_BROWSER_PROJECT="partitor-app")
        for macos in ("", "failure", "success"):
            with self.subTest(macos=macos or "running"):
                jobs = f"repo gate and shellcheck\tsuccess\ntests (macOS, best effort)\t{macos}\n"
                r = self.run_script("--dry-run", "--ref", "1.0.0", settings=app, extra={"GH_JOBS": jobs})
                self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("gh api repos/{owner}/{repo}/actions/runs/11/jobs?filter=latest&per_page=100",
                      self.calls_text())

    def test_public_project_takes_a_commit_with_two_passed_runs(self):
        r = self.run_script("--dry-run", "--ref", "1.0.0", extra={"GH_RUNS": "11 12"},    # main and the tag
                            settings=dict(SETTINGS, CF_BROWSER_PROJECT="partitor-app"))
        self.assertEqual(r.returncode, 0, r.stderr)

    def test_public_project_takes_a_later_run_when_the_first_failed(self):
        r = self.run_script("--dry-run", "--ref", "1.0.0", settings=dict(SETTINGS, CF_BROWSER_PROJECT="partitor-app"),
                            extra={"GH_RUNS": "11 12", "GH_JOBS_11": "tests (Ubuntu)\tfailure\n"})
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("runs/12/jobs", self.calls_text())

    def test_public_project_name_can_be_set(self):
        r = self.run_script("--dry-run", settings=dict(SETTINGS, CF_BROWSER_PUBLIC="partitor-test"))
        self.assertEqual(r.returncode, 1)
        self.assertIn("partitor-test is the public project", r.stderr)

    def test_test_project_takes_a_tag_without_a_ci_check(self):
        subprocess.run(self.git + ["tag", "-a", "2.0.0", "-m", "two"], check=True)
        r = self.run_script("--dry-run", "--ref", "2.0.0")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("git worktree add --detach", r.stdout)
        self.assertNotIn("gh ", self.calls_text())

    def test_script_is_executable_in_the_repo(self):
        self.assertTrue(SCRIPT.stat().st_mode & stat.S_IXUSR)


if __name__ == "__main__":
    unittest.main()
