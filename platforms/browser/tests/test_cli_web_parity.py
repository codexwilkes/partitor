# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Nathan Wilkes
"""The table docs/CLI-WEB-PARITY.md stays complete (gap G1 of that table).

The inventory of the command line comes from the code, never from a list in this test:
`cli_main.build_parser` and `cli_main.plan_parser` (commands and options),
`cli_main.ITEM_MENU_CHOICES` (menu keys), `answers.ANSWERS` and `answers.COMMON` (answer forms),
the option words of `cli_cues.CUE_OPTIONS`, `library.SET_KEYS`, `library.REMOVED_KEYS` and `short`
(settings), `library.PART_SET_KEYS` (the "One part" column), each `PARTITOR_*` name in `lib/` and
`bin/`, and the options of `bin/partitor-init` and `bin/partitor-install`. Each item needs a row,
and each row a status of the legend.

Why the cue options are checked one word at a time: `test_browser_parity.py` checks the page at
the level of answer forms, and one form can hold several options. The form `cues.cue` `cue` matches
`size=`, `anchor=` and `align=`; the form `pages.move` `move` matches a negative move too. So that
test passed while those options had no control on the page. This test needs a row for each word.

Source tests: no browser runs."""
from __future__ import annotations

import argparse
import re
import sys
import unittest
from collections import Counter
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
sys.path.insert(0, str(ROOT / "lib"))

from partitor import answers, checks, cli_cues, cli_main, library  # noqa: E402

DOC = (ROOT / "docs" / "CLI-WEB-PARITY.md").read_text(encoding="utf-8")
HTML = (HERE.parent / "web" / "index.html").read_text(encoding="utf-8")
DEV_HTML = (HERE.parent / "web" / "dev.html").read_text(encoding="utf-8")
STATUSES = ("Yes", "Typed", "Partial", "No", "Dev", "N/A")
ROW = re.compile(r"^\| ([CKMSEBW]\d\d) \|(.*)\|\s*$")
GAP = re.compile(r"^\| (G\d+) \| ([^|]*) \|")
CUE_WORD = re.compile(r"\b(size=|noclef|nolabel|label=|anchor=|fit|sync=|align=)")

# Bold names of the last column that are not literal text of the page, with the reason.
# The labels of the job steps come from checks.JOB_STEPS (data); they are added in bold_names_ok.
NOT_LITERAL = {
    "Neither": "a button made from the choice word `neither` of bars.pickup (first letter upper case)",
}


def rows() -> list[tuple[str, list[str], str]]:
    """-> [(id, cells after the id, heading of its section)] of the tables of the doc."""
    out, heading = [], ""
    for line in DOC.splitlines():
        if line.startswith("#"):
            heading = line
        m = ROW.match(line)
        if m:
            out.append((m[1], [c.strip() for c in m[2].split(" | ")], heading))
    return out


ROWS = rows()
STATUS_ROWS = [(r, c, h) for r, c, h in ROWS if r[0] != "W"]


def tick(tok: str) -> str:
    return f"`{tok}`"


def commands() -> dict[str, argparse.ArgumentParser]:
    parser = cli_main.build_parser()
    sub = next(a for a in parser._actions if isinstance(a, argparse._SubParsersAction))
    cmds = dict(sub.choices)
    cmds["plan"] = cli_main.plan_parser()
    return cmds


def env_names() -> set[str]:
    names: set[str] = set()
    for d in ("lib", "bin"):
        for p in (ROOT / d).rglob("*"):
            if p.is_file() and p.suffix in ("", ".py", ".sh") and "__pycache__" not in p.parts:
                names |= set(re.findall(r"PARTITOR_[A-Z_]*[A-Z]",
                                        p.read_text(encoding="utf-8", errors="ignore")))
    return names - {"PARTITOR_SMB"}      # a prefix in bin/ (PARTITOR_SMB_*), not a variable


class Missing:
    """Collects the items without a row, so that one failure lists all of them."""

    def __init__(self):
        self.items: list[str] = []

    def need(self, pred, what: str) -> None:
        if not any(pred(rid, cells, head) for rid, cells, head in ROWS):
            self.items.append(what)


class StatusTest(unittest.TestCase):
    def test_every_status_is_a_word_of_the_legend(self):
        legend = set(re.findall(r"^\| \*\*([^*]+)\*\* \|", DOC, re.M))
        self.assertEqual(legend, set(STATUSES))
        bad = [f"{r}: {c[-2]!r}" for r, c, _ in STATUS_ROWS if c[-2] not in STATUSES]
        self.assertEqual(bad, [])

    def test_no_id_is_used_twice(self):
        dups = [i for i, n in Counter(r for r, _, _ in ROWS).items() if n > 1]
        self.assertEqual(dups, [])

    def test_the_summary_counts_the_rows(self):
        counts = Counter(c[-2] for _, c, _ in STATUS_ROWS)
        want = {**{s: str(counts[s]) for s in STATUSES}, "Total": str(sum(counts.values()))}
        got = dict(re.findall(r"^\| (Yes|Typed|Partial|No|Dev|N/A|Total) \| (\d+) \|$", DOC, re.M))
        self.assertEqual(got, want)
        web_only = len(re.findall(r"^\| W\d+ \|", DOC, re.M))
        self.assertIn(f"Section 7 lists {web_only} functions of the web app only.", DOC)


class InventoryTest(unittest.TestCase):
    def test_every_command_and_option_has_a_row(self):
        miss = Missing()
        for name, p in commands().items():
            miss.need(lambda r, c, h, n=name: r[0] == "C" and (
                f"partitor {n}" in c[1] or tick(n) in c[1] or (n == "menu" and "`partitor`" in c[1])),
                f"command {name}")
            for act in p._actions:
                for opt in act.option_strings:
                    if opt not in ("-h", "--help"):
                        miss.need(lambda r, c, h, n=name, o=opt: o in c[1] and (
                            f"partitor {n}" in c[1] or tick(n) in c[1]), f"option {name} {opt}")
        for opt in ("--version", "--help", "--sandbox-check"):
            miss.need(lambda r, c, h, o=opt: o in c[1], f"global {opt}")
        self.assertEqual(miss.items, [])

    def test_every_key_of_the_item_menu_has_a_row(self):
        miss = Missing()
        for k, _ in cli_main.ITEM_MENU_CHOICES:
            if k:
                miss.need(lambda r, c, h, k=k: r[0] == "K" and f"menu key `{k}`" in c[1], f"menu key {k}")
            else:
                miss.need(lambda r, c, h: r[0] == "K" and "Enter at the item menu" in c[1], "menu Enter")
        self.assertEqual(miss.items, [])

    def test_every_answer_form_has_a_row(self):
        miss = Missing()
        for key, forms in list(answers.ANSWERS.items()) + [("COMMON", answers.COMMON)]:
            for f in forms:
                if forms is answers._YES:
                    if f.id == "other":
                        miss.need(lambda r, c, h: tick("other") in c[1], f"{key} other")
                    else:
                        miss.need(lambda r, c, h, k=key: tick(k) in c[1] and "yes or no" in c[1],
                                  f"{key} {f.id}")
                elif key == "item.menu" and f.id.startswith("key-"):
                    miss.need(lambda r, c, h, k=f.id[4:]: r[0] == "K" and f"menu key `{k}`" in c[1],
                              f"item.menu {f.id}")
                elif key == "meta.":
                    miss.need(lambda r, c, h: "`meta.title`" in " ".join(c), "meta. text")
                else:
                    def ok(r, c, h, k=key, i=f.id):
                        row = " ".join(c)
                        return (tick(k) in row or tick(k) in h or (k == "COMMON" and "`COMMON`" in row)) \
                            and tick(i) in row
                    miss.need(ok, f"{key} {f.id}")
        self.assertEqual(miss.items, [])

    def test_every_cue_option_word_has_its_own_row(self):
        words = sorted(set(CUE_WORD.findall(cli_cues.CUE_OPTIONS)))
        self.assertGreaterEqual(len(words), 8, "CUE_OPTIONS changed its form: update CUE_WORD")
        miss = Missing()
        for t in words:
            miss.need(lambda r, c, h, t=t: r[0] == "M" and re.search(rf"`{re.escape(t)}[^`]*`", c[1]),
                      f"cue option {t}")
        self.assertEqual(miss.items, [])

    def test_every_setting_has_a_row(self):
        miss = Missing()
        for k in list(library.SET_KEYS) + list(library.REMOVED_KEYS) + ["short"]:
            miss.need(lambda r, c, h, k=k: r[0] == "S" and tick(k) in c[0], f"set key {k}")
        self.assertEqual(miss.items, [])

    def test_the_one_part_column_is_part_set_keys(self):
        marked = {c[0].strip("`") for r, c, _ in ROWS if r[0] == "S" and c[1].startswith("yes")}
        self.assertEqual(marked, set(library.PART_SET_KEYS))

    def test_every_environment_variable_has_a_row(self):
        miss = Missing()
        for v in sorted(env_names()):
            miss.need(lambda r, c, h, v=v: tick(v) in " ".join(c), f"env {v}")
        self.assertEqual(miss.items, [])

    def test_every_linux_tool_and_its_options_have_a_row(self):
        miss = Missing()
        for tool in ("partitor-init", "partitor-install", "partitor-quick-install"):
            miss.need(lambda r, c, h, t=tool: r[0] == "E" and f"bin/{t}" in c[1], f"tool {tool}")
        for tool in ("partitor-init", "partitor-install"):
            src = (ROOT / "bin" / tool).read_text(encoding="utf-8")
            for alt in sorted(set(re.findall(r"^\s+((?:--[a-z-]+\|?)+)\)", src, re.M))):
                for o in alt.split("|"):
                    miss.need(lambda r, c, h, t=tool, o=o: r[0] == "E" and f"bin/{t}" in c[1]
                              and tick(o) in c[1], f"{tool} {o}")
        self.assertEqual(miss.items, [])


class GapTest(unittest.TestCase):
    def test_every_gap_names_rows_that_exist(self):
        ids = {r for r, _, _ in ROWS}
        gaps = [GAP.match(line) for line in DOC[DOC.index("## 9 Gaps"):].splitlines()]
        gaps = [g for g in gaps if g]
        self.assertGreaterEqual(len(gaps), 18)
        bad = []
        for g in gaps:
            cited = re.findall(r"\b[CKMSEB]\d\d\b", g[2])
            if g[2].strip() != "all" and not cited:
                bad.append(f"{g[1]}: no row")
            bad += [f"{g[1]}: {i}" for i in cited if i not in ids]
        self.assertEqual(bad, [])

    def test_every_row_that_names_a_gap_names_one_of_section_9(self):
        gaps = set(re.findall(r"^\| (G\d+) \|", DOC, re.M))
        bad = [f"{r}: {g}" for r, c, _ in STATUS_ROWS for g in re.findall(r"\bG\d+\b", c[-1])
               if g not in gaps and g != "G0"]
        self.assertEqual(bad, [])


class ControlNameTest(unittest.TestCase):
    def test_bold_names_of_rows_with_a_page_path_are_text_of_the_page(self):
        """A **bold** name in the last column of a Yes, Typed or Partial row is a control of the
        page: text of web/index.html, a label of checks.JOB_STEPS, or, in a row that names
        `/dev`, text of web/dev.html."""
        steps = {label for _, label, _ in checks.JOB_STEPS}
        bad = []
        for r, c, _ in STATUS_ROWS:
            if c[-2] not in ("Yes", "Typed", "Partial"):
                continue
            for name in re.findall(r"\*\*(.+?)\*\*", c[-1]):
                if name in HTML or name in steps or name in NOT_LITERAL:
                    continue
                if "/dev" in c[-1] and name in DEV_HTML:
                    continue
                bad.append(f"{r}: {name}")
        self.assertEqual(bad, [])


if __name__ == "__main__":
    unittest.main()
