# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Nathan Wilkes
"""Tests for the CI files: the workflow parses, runs only scripts that exist,
keeps minimal permissions, and uses pinned action versions. Needs PyYAML
(skipped without it).

The last class guards the test count: discovery must find at least MIN_TESTS tests.

Run: python3 -m unittest -v tests/test_ci.py
"""
import os
import re
import unittest
from pathlib import Path

try:
    import yaml
except ImportError:                      # pragma: no cover
    yaml = None

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, ".."))
WF = os.path.join(ROOT, ".github", "workflows", "ci.yml")

# Discovered tests (skipped ones count) at the last step. Raise it with every step that adds
# tests; never lower it (CONTRIBUTING.md: the number of tests must not fall). The one exception
# is a feature that is removed with the operator's word: 0.39.0 removed re-flow and its 36 tests
# (1725 -> 1692, 3 new tests of the removal).
MIN_TESTS = 2445


def text(*parts):
    with open(os.path.join(ROOT, *parts), encoding="utf-8") as f:
        return f.read()


@unittest.skipUnless(yaml, "PyYAML not installed")
class TestWorkflow(unittest.TestCase):
    def setUp(self):
        self.wf = yaml.safe_load(text(".github", "workflows", "ci.yml"))
        # YAML 1.1 reads the key "on" as True
        self.on = self.wf.get("on", self.wf.get(True))

    def test_repo_gate_passes_on_the_tracked_files(self):
        """The CI gate (tools/check-repo.sh) on the tracked files; it failed on the icon files of 0.9.0."""
        import shutil
        import subprocess
        if shutil.which("git") is None or not os.path.isdir(os.path.join(ROOT, ".git")) and not os.path.isfile(os.path.join(ROOT, ".git")):
            self.skipTest("no git checkout")
        r = subprocess.run(["bash", os.path.join(ROOT, "tools", "check-repo.sh")], cwd=ROOT,
                           capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)

    def test_triggers(self):
        self.assertIn("pull_request", self.on)
        self.assertIn("push", self.on)

    def test_read_only_permissions(self):
        self.assertEqual(self.wf["permissions"], {"contents": "read"})

    def test_actions_have_version_tags(self):
        for job in self.wf["jobs"].values():
            for step in job["steps"]:
                if "uses" in step:
                    with self.subTest(uses=step["uses"]):
                        self.assertRegex(step["uses"], r"^[\w./-]+@(v\d+|[0-9a-f]{40})$")

    def test_scripts_run_by_ci_exist(self):
        blob = text(".github", "workflows", "ci.yml")
        for path in re.findall(r"\b((?:bin|tools|tests)/[\w./-]+)", blob):
            with self.subTest(path=path):
                self.assertTrue(os.path.isfile(os.path.join(ROOT, path)), path)

    def test_shellcheck_covers_every_shell_script(self):
        shell = [f"bin/{n}" for n in os.listdir(os.path.join(ROOT, "bin"))] + \
                [f"tools/{n}" for n in os.listdir(os.path.join(ROOT, "tools")) if n.endswith(".sh")]
        blob = text(".github", "workflows", "ci.yml")
        for s in shell:
            with self.subTest(script=s):
                self.assertIn(s, blob)

    def test_ubuntu_matrix_has_312(self):
        self.assertIn("3.12", self.wf["jobs"]["test-ubuntu"]["strategy"]["matrix"]["python"])

    def test_ubuntu_shards_cover_the_whole_suite(self):
        job = self.wf["jobs"]["test-ubuntu"]
        shards = job["strategy"]["matrix"]["shard"]
        run = " ".join(str(st.get("run", "")) for st in job["steps"])
        self.assertEqual(shards, list(range(1, len(shards) + 1)))
        self.assertIn("tools/test-parallel.py", run)
        self.assertIn(f"--shard ${{{{ matrix.shard }}}}/{len(shards)}", run)    # N of K/N = the matrix size
        self.assertNotIn("unittest discover", run)    # a plain discover run would repeat all tests per shard
        self.assertIn("shard", job["name"])           # a job name holds the shard: release.yml lists jobs by name

    def test_macos_does_not_block(self):
        self.assertTrue(self.wf["jobs"]["test-macos"]["continue-on-error"])

    def test_only_a_best_effort_job_may_fail(self):
        # release.yml makes the draft when every job without "best effort" in its name passed
        for jid, job in self.wf["jobs"].items():
            with self.subTest(job=jid):
                self.assertIn("name", job)
                self.assertEqual(bool(job.get("continue-on-error")), "best effort" in job["name"])

    def test_macos_runner_is_pinned_not_latest(self):
        # GitHub retires runner images (macos-14 on 2026-11-02): a pinned image is a decision
        self.assertRegex(self.wf["jobs"]["test-macos"]["runs-on"], r"^macos-\d+$")

    def test_gate_runs_the_module_check(self):
        steps = " ".join(str(st.get("run", "")) for st in self.wf["jobs"]["gate"]["steps"])
        self.assertIn("tools/check-modules.py --static", steps)
        self.assertIn("check-modules.py --static", text("tools", "check-repo.sh"))

    def test_repo_gate_checks_versions_in_the_user_docs(self):
        gate = text("tools", "check-repo.sh")
        for doc in ("README.md", "docs/INSTALL.md", "docs/operator/guide.md", "docs/operator/advanced.md"):
            self.assertIn(doc, gate.split("No other version in the user docs", 1)[1].split("The command reference", 1)[0])
        self.assertIn('names version ${v}, VERSION is ${ver}', gate)

    def test_repo_gate_skips_the_licence_line_for_binary_and_third_party_files_only(self):
        gate = text("tools", "check-repo.sh")
        self.assertIn("tests/data/*) continue", gate)
        self.assertIn("platforms/*.png|platforms/*.ico) continue", gate)
        self.assertIn("platforms/browser/web/vendor/minisearch.js|platforms/browser/web/vendor/LICENSE-minisearch.txt) continue", gate)
        self.assertIn("platforms/browser/web/vendor/*.woff2|platforms/browser/web/vendor/LICENSE-*.txt) continue", gate)
        # LICENSE/fonts, tests/data, platform icons, MiniSearch, the fonts of the browser page (0.47.0): no more
        self.assertEqual(gate.count("continue ;;"), 5)
        self.assertTrue(os.path.isfile(os.path.join(ROOT, "tests", "data", "lines-0.4.2.lines")))

    def test_wheels_only(self):
        self.assertGreaterEqual(text(".github", "workflows", "ci.yml").count("--only-binary=:all:"), 2)

    def test_windows_setup_takes_a_pre_release_tag(self):
        pat = re.search(r"-notmatch '([^']+)'", text(".github", "workflows", "windows-release.yml")).group(1)
        for tag in ("0.9.0", "1.0.0-rc.1", "0.19.0-beta.2"):
            self.assertRegex(tag, pat)
        for tag in ("v1.0.0", "1.0", "1.0.0-rc", "1.0.0; rm x"):
            self.assertNotRegex(tag, pat)

    def test_version_checks_take_a_pre_release(self):
        self.assertIn(r"\d+\.\d+\.\d+(-(beta|rc)\.\d+)?", text("tools", "build-operator-doc.py"))
        self.assertIn("(-(beta|rc)\\.[0-9]+)?' \"$doc\"", text("tools", "check-repo.sh"))

    def test_tag_pattern_matches_release_tags(self):
        pat = self.on["push"]["tags"][0]
        self.assertEqual(pat, "[0-9]*")        # glob: 0.4.0 and 0.4.0-rc.1, no "v" prefix

    def test_dependabot_and_templates_exist(self):
        for p in ((".github", "dependabot.yml"), (".github", "PULL_REQUEST_TEMPLATE.md"),
                  (".github", "ISSUE_TEMPLATE", "bug.md")):
            self.assertTrue(os.path.isfile(os.path.join(ROOT, *p)), p)


class TestTestCount(unittest.TestCase):
    def test_discovered_test_count_does_not_fall(self):
        suite = unittest.defaultTestLoader.discover(HERE, pattern="test*.py", top_level_dir=HERE)

        def leaves(s):
            for t in s:
                if isinstance(t, unittest.TestSuite):
                    yield from leaves(t)
                else:
                    yield t

        tests = list(leaves(suite))
        failed = [t.id() for t in tests if type(t).__name__ == "_FailedTest"]
        self.assertEqual(failed, [], "a test file does not import")
        self.assertGreaterEqual(len(tests), MIN_TESTS, "tests were removed or are not found")


class TestDocGate(unittest.TestCase):
    """tools/doc-gate.sh runs the tests that read docs/. A new test that reads docs/ must be on its list."""

    def test_every_test_that_reads_docs_is_in_the_doc_gate(self):
        root = Path(HERE).parent
        script = (root / "tools" / "doc-gate.sh").read_text(encoding="utf-8")
        m = re.search(r"^DOC_TESTS=\((.*?)\)$", script, re.M)
        self.assertIsNotNone(m, "DOC_TESTS list not found in tools/doc-gate.sh")
        listed = set(m.group(1).split())
        reading = {p.stem for p in Path(HERE).glob("test_*.py")
                   if p.stem != "test_ci" and '"docs"' in p.read_text(encoding="utf-8")}
        self.assertEqual(sorted(reading - listed), [], "add these to DOC_TESTS in tools/doc-gate.sh")
        for name in listed:
            self.assertTrue((Path(HERE) / f"{name}.py").is_file(), f"{name}: no such test file")

    def test_every_pack_test_that_reads_docs_is_in_the_doc_gate(self):
        root = Path(HERE).parent
        script = (root / "tools" / "doc-gate.sh").read_text(encoding="utf-8")
        m = re.search(r"^PACK_DOC_TESTS=\((.*?)\)$", script, re.M)
        self.assertIsNotNone(m, "PACK_DOC_TESTS list not found in tools/doc-gate.sh")
        listed = set(m.group(1).split())
        reading = {p.relative_to(root).as_posix() for p in root.glob("platforms/*/tests/test_*.py")
                   if '"docs"' in (t := p.read_text(encoding="utf-8")) or '"README.md"' in t}
        self.assertEqual(sorted(reading - listed), [], "add these to PACK_DOC_TESTS in tools/doc-gate.sh")
        for name in listed:
            self.assertTrue((root / name).is_file(), f"{name}: no such test file")

    def test_doc_gate_page_variant_is_documented_and_checks_its_argument(self):
        import subprocess
        root = Path(HERE).parent
        r = subprocess.run(["bash", str(root / "tools" / "doc-gate.sh"), "--nonsense"],
                           capture_output=True, text=True)
        self.assertEqual(r.returncode, 2)
        self.assertIn("usage", r.stderr)
        script = (root / "tools" / "doc-gate.sh").read_text(encoding="utf-8")
        self.assertIn("platforms/browser/(web|tests)/", script)
        self.assertIn("tools/doc-gate.sh --page", (root / "docs" / "RELEASING.md").read_text(encoding="utf-8"))

    def test_doc_gate_takes_the_readme_of_a_platform_pack(self):
        # 2026-12-21: platforms/browser/README.md and platforms/windows/README.md are docs (the website
        # shows them), but the gate refused them and no row of RELEASING.md covered them.
        root = Path(HERE).parent
        script = (root / "tools" / "doc-gate.sh").read_text(encoding="utf-8")
        self.assertIn("platforms/[a-z]+/README\\.md", script)
        self.assertIn("`platforms/<os>/README.md`", (root / "docs" / "RELEASING.md").read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
