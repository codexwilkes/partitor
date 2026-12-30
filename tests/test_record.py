# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Nathan Wilkes
"""Tests of the item record across versions (lib/partitor/record.py; docs/SCORE-YAML.md;
DESIGN.md §12.10): the stamp, the migration frame, the warning for a newer item, keys that this
version does not know, the bar answers that an analysis again keeps, the corpus of old items
(tests/data/items/), the key reference and the contract of the released keys."""
import contextlib
import copy
import hashlib
import io
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

from support import SRC, make_score_pdf, needs_deps, pt, setUpModule, tearDownModule, yaml  # noqa: E402,F401

ROOT = Path(HERE).parent
DOC = ROOT / "docs" / "SCORE-YAML.md"
CORPUS = Path(HERE) / "data" / "items"
CONTRACT = Path(HERE) / "data" / "score-yaml-contract.txt"


# ------------------------------------------------------------------ the key reference
SECTIONS = {"Top level": [""], "bar_rules": ["bar_rules."], "systems": ["systems[]."],
            "layout": ["layout.", "layout.parts.*."], "ambitus": ["ambitus.*."], "built": ["built."]}


def reference(text=None):
    """reference -> ({key path: type text}, {section: its text}) of docs/SCORE-YAML.md. A key
    path: `title`, `bar_rules.fix`, `systems[].map`, `layout.parts.*.short`, `ambitus.*.from`."""
    text = DOC.read_text(encoding="utf-8") if text is None else text
    keys, body, sec, table = {}, {}, None, -1
    for line in text.splitlines():
        if line.startswith("## "):
            sec, table = line[3:].strip(), -1
            continue
        if sec not in SECTIONS:
            continue
        body[sec] = body.get(sec, "") + line + "\n"
        if line.startswith("| Key |"):
            table += 1
        elif line.startswith("| `") and table >= 0:
            cells = [c.strip() for c in line.split(" | ")]
            for k in re.findall(r"`([^`]+)`", cells[0]):
                keys[SECTIONS[sec][table] + k] = cells[1]
    return keys, body


def key_paths(data):
    """key_paths -> the key paths of score data, as the reference names them."""
    out = set()
    for k, v in data.items():
        out.add(k)
        if k in ("bar_rules", "built") and isinstance(v, dict):
            out |= {f"{k}.{x}" for x in v}
        elif k == "systems":
            out |= {f"systems[].{x}" for e in v or [] for x in e}
        elif k == "ambitus":
            out |= {f"ambitus.*.{x}" for e in (v or {}).values() for x in e}
        elif k == "layout":
            out |= {f"layout.{x}" for x in v or {}}
            out |= {f"layout.parts.*.{x}" for e in ((v or {}).get("parts") or {}).values() for x in e}
    return out


def built_part_keys(data):
    return {x for r in (data.get("built") or {}).get("parts") or [] for x in r}


# --------------------------------------------------------------------------- units
class VersionTest(unittest.TestCase):
    def test_versions_compare_by_number_and_a_pre_release_comes_first(self):
        self.assertTrue(pt.newer("0.40.0", "0.38.0"))
        self.assertTrue(pt.newer("0.38.10", "0.38.9"))
        self.assertTrue(pt.newer("0.38.0", "0.38.0-rc.1"))
        self.assertFalse(pt.newer("0.38.0", "0.38.0"))
        self.assertFalse(pt.newer(None, "0.38.0"))
        self.assertFalse(pt.newer("not a version", "0.0.1"))

    def test_format_missing_or_unreadable_is_1(self):
        self.assertEqual(pt.format_of({}), 1)
        self.assertEqual(pt.format_of({"format": "x"}), 1)
        self.assertEqual(pt.format_of({"format": 3}), 3)
        self.assertEqual(pt.format_in_text("# c\nformat: 2\nid: x\n"), 2)
        self.assertEqual(pt.format_in_text("id: x\nlayout:\n  format: 5\n"), 1)   # top level only


class StampTest(unittest.TestCase):
    def test_stamp_is_on_top_and_never_lowers_the_format(self):
        s = pt.stamped({"id": "x", "format": 99, "written_by": "9.0.0", "title": "T"})
        self.assertEqual(list(s)[:3], ["format", "written_by", "id"])
        self.assertEqual((s["format"], s["written_by"]), (99, pt.VERSION))
        self.assertNotIn("analysed_by", s)
        s = pt.stamped({"id": "x", "analysed_by": "0.38.0"})
        self.assertEqual((s["format"], s["analysed_by"]), (pt.FORMAT, "0.38.0"))
        self.assertEqual(pt.stamped({"id": "x"}, analysed=True)["analysed_by"], pt.VERSION)

    def test_notice_for_a_newer_item_only(self):
        self.assertEqual(pt.newer_notice({"written_by": pt.VERSION}), "")
        self.assertEqual(pt.newer_notice({"written_by": "0.1.0"}), "")
        self.assertEqual(pt.newer_notice({}), "")
        n = pt.newer_notice({"written_by": "99.0.0"}, "2026-10-0012")
        self.assertIn("2026-10-0012 was saved by partitor 99.0.0; this is " + pt.VERSION, n)
        self.assertIn("Settings it does not know are kept but not used", n)
        self.assertIn("a newer partitor (format 99)", pt.newer_notice({"format": 99}, "x"))

    def test_analyse_note_names_derived_keys_of_a_later_analysis(self):
        self.assertEqual(pt.DERIVED_SINCE, {"ledger": "0.63.0"})                # the ledger health
        self.assertIn("(ledger)", pt.analyse_note({"analysed_by": "0.62.2"}))
        self.assertEqual(pt.analyse_note({"analysed_by": "0.63.0"}), "")
        with mock.patch.dict(pt.DERIVED_SINCE, {"newkey": "0.38.0"}, clear=True):
            self.assertIn("newkey", pt.analyse_note({"analysed_by": "0.37.0"}))
            self.assertIn("Analyse again", pt.analyse_note({}))
            self.assertEqual(pt.analyse_note({"analysed_by": "0.38.0"}), "")

    def test_each_notice_once_per_command(self):
        pt.new_command()
        self.assertTrue(pt.first_time("a", "newer"))
        self.assertFalse(pt.first_time("a", "newer"))
        self.assertTrue(pt.first_time("a", "analyse"))
        pt.new_command()
        self.assertTrue(pt.first_time("a", "newer"))


@needs_deps
class MigrationTest(unittest.TestCase):
    """The frame of the migrations (no real migration exists): a fake format 0 -> 1 step."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.item = Path(self.tmp.name, "2026-12-0001-c-t")
        self.item.mkdir()
        self.calls = 0

    def tearDown(self):
        self.tmp.cleanup()

    def step(self, data):
        self.calls += 1
        data = dict(data)
        data["title"] = data.pop("name", data.get("title"))
        return data

    def test_fake_migration_runs_once_is_idempotent_and_keeps_the_copy(self):
        f = pt.item_file(self.item, pt.SCORE_FILE)
        f.write_text("format: 0\nid: 2026-12-0001\nname: Old\n", encoding="utf-8")
        with mock.patch.dict(pt.MIGRATIONS, {0: self.step}):
            d = pt.load_item(self.item)
            self.assertEqual((d["format"], d["title"], self.calls), (1, "Old", 1))
            self.assertNotIn("name", d)
            again = pt.upgrade(copy.deepcopy(d))            # format 1 now: no step runs
            self.assertEqual((again, self.calls), (d, 1))
            pt.save_item(self.item, d)
            keep = self.item / "2026-12-0001-score.format0.yaml"
            self.assertEqual(keep.read_text(encoding="utf-8"),
                             "format: 0\nid: 2026-12-0001\nname: Old\n")
            d2 = pt.load_item(self.item)                    # saved in format 1: no step again
            self.assertEqual((d2["format"], d2["title"], self.calls), (1, "Old", 1))
            pt.save_item(self.item, {**d2, "title": "New"})
            self.assertIn("name: Old", keep.read_text(encoding="utf-8"))   # never overwritten

    def test_a_format_without_migration_stops_the_load(self):
        pt.item_file(self.item, pt.SCORE_FILE).write_text("format: 0\nid: x\n", encoding="utf-8")
        with self.assertRaises(ValueError):
            pt.load_item(self.item)


@needs_deps
class SaveTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.item = Path(self.tmp.name, "2026-12-0001-c-t")
        self.item.mkdir()

    def tearDown(self):
        self.tmp.cleanup()

    def test_save_writes_the_stamp_and_keeps_unknown_keys(self):
        pt.save_item(self.item, {"id": "2026-12-0001", "title": "T", "future": {"a": 1},
                                 "layout": {"gap": 12.0, "future_setting": "x"}})
        text = pt.item_file(self.item, pt.SCORE_FILE).read_text(encoding="utf-8")
        body = [ln for ln in text.splitlines() if not ln.startswith("#")]
        self.assertEqual(body[:2], ["format: 1", f"written_by: {pt.VERSION}"])
        d = pt.load_item(self.item)
        self.assertEqual((d["future"], d["layout"]["future_setting"]), ({"a": 1}, "x"))
        self.assertFalse(list(self.item.glob("*.format*.yaml")))     # format 1: no copy

    def test_save_puts_the_file_on_the_disk_before_the_rename(self):
        # 0.56.0 (P-153): os.fsync of the temporary file, then os.replace; a sync error is no error
        from partitor import library
        seen = []
        real_replace = os.replace
        with mock.patch.object(library.outfile.os, "fsync", side_effect=lambda fd: seen.append("fsync")), \
                mock.patch.object(library.os, "replace",
                                  side_effect=lambda a, b: (seen.append("replace"), real_replace(a, b))):
            pt.save_item(self.item, {"id": "2026-12-0001", "title": "T"})
        self.assertEqual(seen, ["fsync", "replace"])
        with mock.patch.object(library.outfile.os, "fsync", side_effect=OSError(22, "EINVAL")):
            pt.save_item(self.item, {"id": "2026-12-0001", "title": "U"})
        self.assertEqual(pt.load_item(self.item)["title"], "U")

    def test_stamp_changes_are_no_choice_in_the_history(self):
        pt.save_item(self.item, {"id": "2026-12-0001", "title": "T"})
        d = pt.load_item(self.item)
        d["written_by"], d["analysed_by"] = "0.1.0", "0.1.0"
        pt.save_item(self.item, d)
        self.assertEqual(pt.read_history(pt.item_file(self.item, pt.HISTORY_NAME)), [])

    def test_ambitus_keeps_unknown_keys_of_an_entry(self):
        data = {"parts": ["A"], "systems": [{"id": "p1.s1", "map": ["A"], "staves": 1}],
                "ambitus": {"A": {"range": "C4-F5", "from": "operator", "future": 7}}}
        pt.refresh_ambitus(data)
        self.assertEqual(data["ambitus"]["A"], {"range": "C4-F5", "from": "operator", "future": 7})
        pt.apply_set(data, ["A:ambitus=auto"])
        self.assertEqual(data["ambitus"]["A"]["future"], 7)


class BarAnswersTest(unittest.TestCase):
    """An analysis again keeps the answers to the bar questions where the system still fits."""

    OLD = {"bar_rules_status": "confirmed",
           "bar_rules": {"pickup": ["p1.s1"], "split": ["p2.s1:3"], "incipit": ["p3.s1"],
                         "fix": {"p2.s1": 30, "p4.s1": 50}, "answered": ["p5.s1", "p6.s1:1"]},
           "systems": [{"id": f"p{k}.s1", "bars": 4} for k in range(1, 7)]}

    def test_answers_of_fitting_systems_are_kept(self):
        now = [{"id": f"p{k}.s1", "bars": 4 if k != 4 else 5} for k in range(1, 7)]
        ans, dropped = pt.carry_bar_answers(self.OLD, now)
        self.assertEqual(ans["pickup"], ["p1.s1"])
        self.assertEqual((ans["split"], ans["incipit"]), (["p2.s1:3"], ["p3.s1"]))
        self.assertEqual(ans["fix"], {"p2.s1": 30})              # p4.s1 has 5 bars now
        self.assertEqual(set(ans["answered"]), {"p1.s1", "p2.s1:3", "p3.s1", "p5.s1", "p6.s1:1"})
        self.assertEqual(dropped, ["p4.s1"])

    def test_a_proposed_file_holds_no_answers(self):
        self.assertEqual(pt.carry_bar_answers({**self.OLD, "bar_rules_status": "proposed"},
                                              self.OLD["systems"]), ({}, []))

    def test_merge_asks_only_new_proposals(self):
        ans, _ = pt.carry_bar_answers(self.OLD, self.OLD["systems"])
        proposed = {"pickup": ["p1.s1", "p5.s1", "p7.s1"], "split": ["p6.s1:1"], "fix": {}}
        rules, open_ = pt.merge_bar_answers(proposed, ans)
        self.assertEqual(open_, ["p7.s1"])               # p5.s1: answered "neither" before
        self.assertEqual(rules["pickup"], ["p1.s1", "p7.s1"])
        self.assertEqual(rules["split"], ["p2.s1:3"])     # p6.s1:1 answered "no" before
        self.assertEqual(rules["incipit"], ["p3.s1"])
        self.assertEqual(rules["fix"], {"p2.s1": 30, "p4.s1": 50})
        self.assertIn("p5.s1", rules["answered"])
        rules, open_ = pt.merge_bar_answers({"pickup": ["p1.s1"], "split": [], "fix": {}}, {})
        self.assertEqual((rules["pickup"], open_), (["p1.s1"], ["p1.s1"]))
        self.assertNotIn("answered", rules)
        self.assertNotIn("incipit", rules)

    def test_confirm_asks_only_unanswered_places(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        item = Path(tmp.name, "2026-12-0001-c-t")
        item.mkdir()
        pt.save_item(item, {"id": "2026-12-0001", "bar_rules_status": "proposed",
                            "bar_rules": {"pickup": ["p1.s1", "p2.s1"], "split": [], "fix": {},
                                          "answered": ["p1.s1"]},
                            "systems": [{"id": "p1.s1", "bar": 0, "bars": 2, "map": ["A"]},
                                        {"id": "p2.s1", "bar": 2, "bars": 2, "map": ["A"]}],
                            "parts": ["A"]})
        asked = []

        def ask(prompt, default="", **kw):
            asked.append(prompt.split(":")[0])
            return "n"
        with mock.patch("partitor.cli_bars.ask", ask), \
                mock.patch("partitor.cli_bars.confirm_bar_mismatches"), \
                contextlib.redirect_stdout(io.StringIO()):
            pt.confirm_bar_rules(item)
        d = pt.load_item(item)
        self.assertEqual(asked, ["p2.s1"])
        self.assertEqual(d["bar_rules"]["pickup"], ["p1.s1"])
        self.assertEqual(d["bar_rules"]["answered"], ["p1.s1", "p2.s1"])
        self.assertEqual(d["bar_rules_status"], "confirmed")


# ------------------------------------------------------------------- reference and contract
class ReferenceTest(unittest.TestCase):
    def test_known_keys_equal_the_reference(self):
        keys, _ = reference()
        self.assertEqual({k for k in keys if "." not in k}, set(pt.KNOWN_KEYS))
        self.assertEqual({k.split(".", 1)[1] for k in keys if k.startswith("bar_rules.")},
                         set(pt.BAR_RULES_KEYS))

    def test_no_part_name_stays_behind_after_a_rename_or_a_join(self):
        """The cues (C-029) and the settings of a joined part were forgotten: each key with a part name was
        moved by hand. SAMPLE needs a value for a new key; one with a part name must follow, or be listed as kept."""
        from partitor import record
        with_name = {
            "parts": ["Alto", "Tenor", "Bass"], "skip": ["Alto"], "groups": {"High": ["Alto", "Tenor"]},
            "ambitus": {"Alto": {"from": "operator", "range": "G3-C5"}},
            "cues": {"Alto": [{"src": "Bass", "bars": [1, 2]}], "Bass": [{"src": "Alto", "bars": [3, 4]}]},
            "systems": [{"id": "p1.s1", "map": ["Alto", "Tenor", "Bass"], "suggest": ["Alto", "Tenor", "Bass"]}],
            "layout": {"gap": 8, "parts": {"Alto": {"pages": 2}}},
            "built": {"parts": [{"part": "Alto"}]}, "pending": ["Alto:cues"],
            "join_undo": [{"cut": "p1:2", "parts": ["Alto"]}], "join_restore": {"parts": ["Alto"]}}
        plain = set(pt.STAMP_KEYS) | {
            "id", "slug", "created", "source", "sha256", "dpi", "pages", "title", "subtitle", "composer", "composer_short",
            "page_header_sp", "bar_rules", "bar_rules_status", "system_joins", "system_cuts", "systems_drop", "title_asked",
            "ledger", "ambitus_ledger_ok"}
        self.assertEqual(set(with_name) | plain, set(pt.KNOWN_KEYS), "a new key: does it hold a part name?")
        self.assertEqual(set(with_name), record.PART_NAME_KEYS | record.PART_NAME_AS_WAS)
        self.assertFalse(record.PART_NAME_KEYS & record.PART_NAME_AS_WAS)
        for line, new in (("1=Viola", "Viola"), ("1+2", "Tenor")):
            data = copy.deepcopy(with_name)
            with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
                self.assertEqual(pt.apply_part_ops(data, line), "")
            for key in sorted(record.PART_NAME_KEYS):
                with self.subTest(line=line, key=key):
                    self.assertNotIn("Alto", yaml.safe_dump(data.get(key)))
            self.assertIn(new, data["systems"][0]["map"])
            for key in record.PART_NAME_AS_WAS:
                self.assertEqual(data[key], with_name[key])

    def test_corpus_keys_are_in_the_reference(self):
        keys, body = reference()
        for f in sorted(CORPUS.glob("*.yaml")):
            with self.subTest(file=f.name):
                self.assertEqual(key_paths(yaml.safe_load(f.read_text(encoding="utf-8")))
                                 - set(keys), set())

    def test_released_keys_stay_with_their_type(self):
        """Contract (DESIGN.md §12.10): a key of a released version is never removed, renamed
        or given another type. tests/data/score-yaml-contract.txt only grows (RELEASING.md)."""
        keys, _ = reference()
        for ln in CONTRACT.read_text(encoding="utf-8").splitlines():
            if not ln.strip() or ln.startswith("#"):
                continue
            path, typ = ln.split("\t")
            with self.subTest(key=path):
                self.assertIn(path, keys, "a released key left docs/SCORE-YAML.md")
                self.assertEqual(keys[path], typ, "a released key changed its type")

    def test_every_key_of_the_reference_is_in_the_contract(self):
        listed = {ln.split("\t")[0] for ln in CONTRACT.read_text(encoding="utf-8").splitlines()
                  if ln.strip() and not ln.startswith("#")}
        self.assertEqual(set(reference()[0]) - listed, set(),
                         "a new key: add its line to tests/data/score-yaml-contract.txt")


# --------------------------------------------------------------------- whole commands
@needs_deps
class CommandTest(unittest.TestCase):
    """The engine on a library with the synthetic score: the corpus, a file of a newer
    partitor, and the keys of a full run against the reference."""

    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.share = Path(cls.tmp.name, "share")
        (cls.share / "inbox").mkdir(parents=True)
        (cls.share / "library").mkdir()
        cls.pdf = Path(cls.tmp.name, "score.pdf")
        make_score_pdf(str(cls.pdf))
        cls.sha = hashlib.sha256(cls.pdf.read_bytes()).hexdigest()

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def setUp(self):
        for d in (self.share / "library").iterdir():
            shutil.rmtree(d)

    def run_cli(self, *args, stdin=""):
        env = dict(os.environ, PARTITOR_ALLOW_ROOT="1", PARTITOR_LIBRARY=str(self.share))
        r = subprocess.run([sys.executable, SRC, *args], input=stdin, capture_output=True,
                           text=True, env=env, cwd=self.tmp.name, timeout=600)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        return r.stdout + r.stderr

    def item_from(self, data):
        """item_from -> the folder of an item with this score data and the synthetic PDF."""
        item = self.share / "library" / f"{data['id']}-composer-test"
        item.mkdir()
        shutil.copy(self.pdf, item / f"{data['id']}-source.pdf")
        pt.item_file(item, pt.SCORE_FILE).write_text(
            yaml.safe_dump({**data, "sha256": self.sha}, sort_keys=False), encoding="utf-8")
        return item

    def test_corpus_items_open_check_build_and_keep_every_key(self):
        for f in sorted(CORPUS.glob("*.yaml")):
            with self.subTest(file=f.name):
                self.setUp()
                src = yaml.safe_load(f.read_text(encoding="utf-8"))
                item = self.item_from(src)
                self.run_cli("show", "1")
                self.run_cli("check", "1")
                out = self.run_cli("rebuild", "1", stdin="\n\n")
                self.assertNotIn("was saved by", out)
                self.assertTrue(list((item / "parts").glob("*.pdf")), out)
                after = pt.load_item(item)
                self.assertEqual(key_paths(src) - key_paths(after), set())
                for k in ("title", "composer", "parts", "layout", "groups", "cues"):
                    self.assertEqual(after.get(k), src.get(k), k)
                self.assertEqual((after["format"], after["written_by"]), (pt.FORMAT, pt.VERSION))

    def test_a_newer_file_warns_once_builds_and_keeps_what_it_does_not_know(self):
        src = yaml.safe_load((CORPUS / "0.38.0.yaml").read_text(encoding="utf-8"))
        src.update({"format": 99, "written_by": "99.0.0", "future_top": {"k": [1, 2]}})
        src["systems"][0]["future_sys"] = "s"
        src["layout"]["parts"]["A"]["future_part"] = 3
        src["ambitus"]["A"]["future_amb"] = True
        src["bar_rules"].update({"future_rule": [5], "fix": {"p1.s2": 4}, "answered": ["p1.s1"]})
        src["bar_rules_status"] = "confirmed"
        item = self.item_from(src)
        notice = "was saved by partitor 99.0.0; this is " + pt.VERSION
        out = self.run_cli("show", "1")
        self.assertEqual(out.count(notice), 1, out)
        out = self.run_cli("rebuild", "1", stdin="\n\n")
        self.assertEqual(out.count(notice), 1, out)
        self.assertTrue(list((item / "parts").glob("*.pdf")), out)
        self.run_cli("set", "1", "title=Other")

        def unknown_kept(d, system=True):
            self.assertEqual(d["future_top"], {"k": [1, 2]})
            self.assertEqual(d["layout"]["parts"]["A"]["future_part"], 3)
            self.assertIs(d["ambitus"]["A"]["future_amb"], True)
            self.assertEqual(d["bar_rules"]["future_rule"], [5])
            self.assertEqual(d["format"], 99)                     # never lowered
            if system:
                self.assertEqual(d["systems"][0]["future_sys"], "s")
        d = pt.load_item(item)
        unknown_kept(d)
        self.assertEqual((d["title"], d["written_by"]), ("Other", pt.VERSION))
        out = self.run_cli("analyse", "1", "--yes", stdin="\n")
        self.assertEqual(out.count("was saved by a newer partitor (format 99)"), 1, out)
        d = pt.load_item(item)
        unknown_kept(d, system=False)
        self.assertNotIn("future_sys", d["systems"][0])            # new systems (DESIGN §12.10)
        self.assertEqual(d["analysed_by"], pt.VERSION)
        self.assertEqual(d["bar_rules"]["fix"], {"p1.s2": 4})       # the operator's answers stay
        self.assertEqual(d["bar_rules"]["answered"], ["p1.s1"])
        self.assertEqual(d["bar_rules_status"], "confirmed")
        self.assertEqual((d["title"], d["groups"], d["cues"]), ("Other", src["groups"], src["cues"]))

    def test_keys_of_a_full_run_are_in_the_reference(self):
        shutil.copy(self.pdf, self.share / "inbox" / "piece.pdf")
        self.run_cli("new", stdin="1\n\nTest Piece\nA. Composer\n\nA,T,B\n\n\n")
        self.run_cli("groups", "1", stdin="Low=2,3\n\n")
        self.run_cli("set", "1", "A:ambitus=C4-F5", "T:gap=12", "B:short=Bs", "paper=a4")
        self.run_cli("bars", "1", stdin="m 2 3\n\n")
        self.run_cli("analyse", "1", "--yes", stdin="\n")
        self.run_cli("rebuild", "1", stdin="\n\n")
        item = next((self.share / "library").iterdir())
        d = pt.load_item(item)
        keys, body = reference()
        self.assertEqual(key_paths(d) - set(keys), set())
        missing = {k for k in built_part_keys(d) if f"`{k}`" not in body["built"]}
        self.assertEqual(missing, set())
        self.assertEqual(d["analysed_by"], pt.VERSION)


if __name__ == "__main__":
    unittest.main()
