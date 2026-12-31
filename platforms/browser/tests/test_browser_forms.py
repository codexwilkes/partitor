# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Nathan Wilkes
"""The forms of the musician page, run (not only read): web/forms.js with values in and answers out, and the real page
(web/index.html on the small DOM of page-dom.mjs, in Node) against the real menus of the engine: the engine asks, a user
types and clicks in the form, the answer goes back, and the saved piece is checked. No browser and no Pyodide."""
from __future__ import annotations

import argparse
import importlib.util
import json
import re
import shlex
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
WEB = HERE.parent / "web"
for p in (ROOT / "lib", ROOT / "tests"):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

from support import needs_deps, pt, setUpModule, tearDownModule  # noqa: E402,F401
from test_menu_actions import _Ask  # noqa: E402
from test_answers import _item  # noqa: E402
from partitor import answers, cues  # noqa: E402

needs_node = unittest.skipUnless(shutil.which("node"), "node is not installed")
ERR = {"data": {"error": "refused"}}                      # a question after a refused answer


def forms_js(*calls):
    """-> the value of each JS expression, with the functions of web/forms.js."""
    code = (WEB / "forms.js").read_text(encoding="utf-8") + "\nconsole.log(JSON.stringify([" + ",\n".join(calls) + "]));"
    r = subprocess.run(["node", "-"], input=code, capture_output=True, text=True, timeout=60)
    if r.returncode:
        raise AssertionError(r.stderr[-800:])
    return json.loads(r.stdout)


def call(name, *args):
    return f"{name}({', '.join(json.dumps(a) for a in args)})"


@needs_node
class FormAnswerTest(unittest.TestCase):
    """web/forms.js: what a form holds -> its answers. Each step that names a form must match that form of answers.py."""

    def sent(self, *calls):
        """-> for each call, the answers in order as (key, answer); {say} as its text."""
        out = []
        for r in forms_js(*calls):
            steps = r if isinstance(r, list) else r.get("steps")
            if steps is None:
                out.append(r["say"])
                continue
            for s in steps:
                want = s.get("form")
                if want == "choice":                       # a key of the item menu
                    want = f"key-{s['answer']}"
                if want:
                    self.assertEqual(set(answers.forms_of(s["key"], s["answer"])) - {want, "extract", "no-extract", "join", "keep-staff"},
                                     set(), s)
            out.append([(s["key"], s["answer"]) for s in steps])
        return out

    def test_part_names(self):
        def field(n, name, skip=False, **now):
            return {"number": n, "name": name, "skip": skip, "typed": name, "extract": not skip, "join": "", "keep": "", **now}
        same = [field(1, "Canto"), field(2, "Alto", True)]
        every = [field(1, "Canto", typed=" Soprano "), field(2, "Alto", True, extract=True), field(3, "Tenor", extract=False),
                 field(4, "Organ", join="3"), field(5, "Bass", keep="last"), field(6, "Viola", typed=" ")]
        line = "1=Soprano;2=+;3=-;4+3;5/last"             # an empty name changes nothing
        self.assertEqual(self.sent(call("nameSteps", same, True), call("nameSteps", every, False), call("nameSteps", every, True)),
                         [[("parts.names", "")], [("parts.names", line)], [("parts.names", line), ("parts.names", "")]])
        self.assertEqual(answers.forms_of("parts.names", line), ["rename", "extract", "no-extract", "join", "keep-staff"])

    def test_groups(self):
        got = self.sent(*(call("groupSteps", how, name, nums) for how, name, nums in (
            ("make", " Low ", [2, 3]), ("done", "Low", [2, 3]), ("try", "Low", [2, 3]), ("make", "", []), ("done", " ", []),
            ("try", "", []), ("make", "Low", []), ("done", "", [1]), ("try", "", [1]))), call("keepGroupSteps", "Low=2,3"))
        self.assertEqual(got, [
            [("groups.change", "Low=2,3")], [("groups.change", "Low=2,3"), ("groups.change", "")],
            [("groups.change", ""), ("item.menu", "f --group Low=2,3")], [], [("groups.change", "")],
            "Give the group a name and tick its parts.", "Tick the parts of the group Low.", "Give the new group a name.",
            "Give the new group a name.", [("item.menu", "g"), ("groups.change", "Low=2,3"), ("groups.change", "")]])

    def test_ambitus(self):
        rows = [{"number": n, "name": f"P{n}", "range": "C4-C5", "typed": t} for n, t in ((1, "C4-F5"), (2, " C4-C5"), (3, "D4-D5 "), (4, ""))]
        got = self.sent(call("ambitusSteps", rows), call("ambitusSteps", rows[1:2]), call("rangeSteps", 2, "C4-F5"),
                        *(call("ambitusHowSteps", 2, h) for h in ("auto", "on", "off")), call("checkRangeSteps", " G3-E5 "), call("checkRangeSteps", "G3"))
        self.assertEqual(got[0], [("ambitus.part", "1"), ("ambitus.value", "C4-F5"), ("ambitus.part", "3"), ("ambitus.value", "D4-D5"),
                                  ("ambitus.part", "")])
        self.assertEqual(got[1:3], [[("ambitus.part", "")], [("ambitus.part", "2"), ("ambitus.value", "C4-F5")]])
        self.assertEqual([s[1] for s in got[3:6]], [("ambitus.value", h) for h in ("auto", "on", "off")])
        self.assertEqual(got[6:], [[("ambitus.check", "G3-E5")], "Give the lowest and the highest note, such as G3-E5."])

    def test_short_names_and_settings(self):
        rows = [{"number": 1, "short": "C.", "typed": "Ca."}, {"number": 2, "short": "A.", "typed": "A."}]
        fields = [{"key": "gap", "value": "9", "was": "11"}, {"key": "title", "value": "Vat'r unser", "was": ""}, {"key": "paper", "value": "a4", "was": "a4"}]
        short, none, own, every, part = self.sent(call("shortSteps", rows), call("shortSteps", rows[1:]), call("shortNameSteps", 2, "auto"),
                                                  call("settingSteps", "", fields), call("settingSteps", "Organ L", fields[:1]))
        self.assertEqual(short, [("short.part", "1"), ("short.value", "Ca."), ("short.part", "")])
        self.assertEqual((none, own), ([("short.part", "")], [("short.part", "2"), ("short.value", "auto")]))
        self.assertEqual(shlex.split(every[0][1]), ["gap=9", "title=Vat'r unser"])           # as the engine reads them
        self.assertEqual(shlex.split(part[0][1]), ["Organ L:gap=9"])
        self.assertEqual(self.sent(call("settingSteps", "", fields[2:])), [[("item.set", "")]])

    CUE = {"voice": "1", "word": "", "from": "3", "to": "4", "fit": False, "noclef": False, "nolabel": False, "label": "", "sync": "",
           "size": "", "anchor": "", "align": ""}

    def test_a_cue_line_is_what_the_parser_reads(self):
        parts = ["Alto", "Tenor"]
        lines = forms_js(*(call("cueLine", {**self.CUE, **c}) for c in (
            {}, {"to": "3"}, {"to": ""}, {"voice": "2", "fit": True, "noclef": True, "nolabel": True, "sync": "2"},
            {"label": "Chor I", "size": "0.5", "anchor": "4", "align": "2"}, {"voice": "word", "word": ' "Tutti" ', "size": "9"})))
        self.assertEqual([x["line"] for x in lines], ["1=3-4", "1=3", "1=3", "2=3-4 fit noclef nolabel sync=2",
                                                      "1=3-4 'label=Chor I' size=0.5 anchor=4 align=2", '"Tutti"=3'])
        for x in lines:
            self.assertEqual(cues.parse_cue_line(parts, x["line"])[1], "", x)
        entry = cues.parse_cue_line(parts, lines[4]["line"])[0]
        self.assertEqual((entry["size"], entry["anchor"], entry["align"], entry["label"]), (0.5, 4, 2, "Chor I"))

    def test_a_cue_that_the_parser_refuses_is_not_sent_and_the_words_are_the_same(self):
        parts = ["Alto", "Tenor"]
        for c, line in (({"size": "2"}, "1=3-4 size=2"), ({"anchor": "9"}, "1=3-4 anchor=9"), ({"align": "0"}, "1=3-4 align=0"),
                        ({"fit": True, "align": "2"}, "1=3-4 fit align=2"), ({"sync": "1", "align": "2"}, "1=3-4 sync=1 align=2")):
            with self.subTest(line=line):
                self.assertEqual(self.sent(call("cueSteps", {**self.CUE, **c}, [], "Alto")), [cues.parse_cue_line(parts, line)[1]])
        self.assertEqual(self.sent(call("cueSteps", {**self.CUE, "from": ""}, [], "Alto"), call("cueSteps", {**self.CUE, "voice": "word"}, [], "Alto")),
                         ["Give the first bar of the cue.", "Give the word."])
        self.assertEqual(forms_js("CUE_SIZE"), [list(cues.CUE_SIZE_RANGE)])

    def test_the_same_cue_for_more_parts(self):
        got = self.sent(call("cueSteps", self.CUE, ["Tenor", "Bass"], "Alto"))[0]
        self.assertEqual(got, [("cues.cue", "1=3-4"), ("cues.cue", ""), ("cues.part", "Tenor"), ("cues.cue", "1=3-4"), ("cues.cue", ""),
                               ("cues.part", "Bass"), ("cues.cue", "1=3-4"), ("cues.cue", ""), ("cues.part", "Alto")])

    def test_bars_pages_and_systems(self):
        got = self.sent(call("firstBarSteps", "2", "17"), call("firstBarSteps", "2", ""), call("letterSteps", " 17,33 50 "), call("letterSteps", " , "),
                        call("tempoSteps", "17", " Allegro "), call("tempoSteps", "17", " "), call("splitSteps", "a 1:2", 60),
                        call("pageDownSteps", "26", ""), call("pageUpSteps", "26", "9", 3), call("pageUpSteps", "26", "x", 3), call("stripSteps", "Alto:strip=on"),
                        call("systemSteps", ["1", "0"]), call("newPartSteps", "Chor I"), call("somePartsSteps", "r", ["2", "5"]), call("somePartsSteps", "x", []))
        self.assertEqual(got, [
            [("bars.menu", "f 2=17")], "Give the number of the first bar.", [("bars.menu", "m 17 33 50")], [],
            [("bars.menu", "t 17 Allegro")], "Give the bar and the text of the mark.", [("bars.menu", "a 1:2 60")],
            [("pages.move", "26=1")], [("pages.move", "26=-3")], [("pages.move", "26=-1")],
            [("plan.option", ""), ("item.menu", "s"), ("item.set", "Alto:strip=on")],
            [("parts.staff_numbers", "1 0")], [("parts.staff_numbers", "n"), ("parts.new_name", "Chor I")], [("item.menu", "r 2 5")], "Tick a part."])
        parts = [{"name": n} for n in "ABD"]            # the part made just now; none after a cancel
        self.assertEqual(forms_js(*(call("madePart", {"parts": parts, "new": new}, had) + " || null" for new, had in ((["D"], 0), (["D"], 1), ([], 0), (["B", "D"], 1)))),
                         [{"name": "D"}, None, None, {"name": "D"}])
        self.assertEqual(forms_js(*(call("splitPercent", x) for x in (-1, 0.333, 2))), [5, 33, 95])

    def test_the_fix_of_each_kind_of_problem(self):
        got = self.sent(*(call("fixSteps", f, plan) for f, plan in (
            ({"in": "bars.menu", "answer": "k 1"}, None), ({"in": "bars.menu", "answer": ""}, None),
            ({"in": "ambitus.part", "answer": "clef G2", "part": "Alto"}, None), ({"in": "ambitus.check", "part": "Alto"}, None),
            ({"in": "ambitus.unread", "answer": "off"}, None), ({"in": "ambitus.unread", "answer": "k"}, None),
            ({"in": "item.set", "answer": "Alto:tacet=off"}, None), ({"in": "parts.staff_numbers"}, None), ({"in": "layout.pages"}, 3), ({"in": "no.such"}, None))))
        self.assertEqual(got, [
            [("item.menu", "b"), ("bars.menu", "k 1"), ("bars.menu", "")], [("item.menu", "b")],
            [("item.menu", "k"), ("ambitus.part", "Alto"), ("ambitus.value", "clef G2"), ("ambitus.part", "")],
            [("item.menu", "k"), ("ambitus.part", "Alto"), ("ambitus.value", "")],
            [("item.menu", "k"), ("ambitus.unread", "off"), ("ambitus.part", "")], [("item.menu", "k"), ("ambitus.unread", "k")],
            [("item.menu", "s"), ("item.set", "Alto:tacet=off")], [("item.menu", "p"), ("parts.names", "")], [("item.menu", "f 3")], []])

    def test_what_a_refused_answer_stops(self):
        """The steps that wait for an accepted answer (ok): the way out of a form, the next range, the name of a new part. A question with
        an error then drops them and all after them (nextAnswer), so the form stays."""
        rows = [{"number": n, "name": f"P{n}", "range": "", "typed": "C4-C5"} for n in (1, 2)]
        name = {"number": 1, "name": "A", "skip": False, "typed": "B", "extract": True, "join": "", "keep": ""}
        got = forms_js(*(f"(s => (s.steps || s).map(x => x.ok ? [x.ok({{}}), x.ok({{data: {{}}}}), x.ok({json.dumps(ERR)})].join() : ''))({c})" for c in (
            call("nameSteps", [name], True), call("groupSteps", "done", "Low", [1]), call("keepGroupSteps", "Low=1"), call("ambitusSteps", rows),
            call("cueSteps", self.CUE, ["Tenor"], "Alto"), call("newPartSteps", "D"))))
        stops = "true,true,false"
        self.assertEqual(got, [["", stops], ["", stops], ["", "", stops], ["", "", stops, "", stops], ["", stops, "", "", "", ""], ["", stops]])

    def test_which_answer_waits_for_a_question(self):
        """nextAnswer: only the own question of a step; a refusal or another question drops the rest of the form, not the answers after it."""
        after = {"key": "library.menu", "answer": "q"}
        chain = "[{key: 'a', answer: '1', chain: true, ok: accepted}, {key: 'b', answer: '2', chain: true}, " + json.dumps(after) + "]"
        rest = [{"key": "b", "answer": "2", "chain": True}, after]
        old = [{"key": "a", "prompt": "p", "answer": "1"}, {"key": "b", "prompt": "p", "answer": "2"}]       # a command that goes on after a reload
        got = forms_js(f"nextAnswer({chain}, {{key: 'a', data: {{}}}})", f"nextAnswer({chain}, {{key: 'a', ...{json.dumps(ERR)}}})",
                       f"nextAnswer({chain}, {{key: 'b'}})", f"nextAnswer({chain}, null)", f"nextAnswer({chain}, {{key: 'library.menu'}})",
                       call("nextAnswer", old, {"key": "a", "prompt": "p"}), call("nextAnswer", old, {"key": "a", "prompt": "other"}), call("nextAnswer", [], {"key": "a"}))
        self.assertEqual(got, [{"answer": "1", "auto": rest}, {"answer": None, "auto": [after]}, {"answer": None, "auto": [after]},
                               {"answer": None, "auto": [after]}, {"answer": "q", "auto": []}, {"answer": "1", "auto": old[1:]},
                               {"answer": None, "auto": []}, {"answer": None, "auto": []}])


class Page:
    """The musician page in Node (page-dom.mjs). ask: a question as the engine sends it; do: what a user does."""

    def __init__(self):
        self.p = subprocess.Popen(["node", str(HERE / "page-dom.mjs")], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                  stderr=subprocess.PIPE, text=True, encoding="utf-8")

    def send(self, msg):
        self.p.stdin.write(json.dumps(msg) + "\n")
        self.p.stdin.flush()
        line = self.p.stdout.readline()
        r = json.loads(line) if line else {"error": self.p.stderr.read()[-1500:]}
        if "error" in r:
            raise AssertionError(r["error"])
        return r

    def ask(self, question):
        return self.send({"ask": json.loads(question.to_json())})["answer"]

    def do(self, js):
        r = self.send({"do": js})
        return r["answer"], r["value"]

    def close(self):
        self.p.stdin.close()
        self.p.wait(timeout=30)
        self.p.stdout.close()
        self.p.stderr.close()


class _User(_Ask):
    """The engine asks (tests/test_menu_actions._Ask), the page shows the question, and a user acts. steps: (key, [JS...]): what the
    user does when the question `key` waits; the last JS gives the answer. seen: what the JS before it gave. sent: (key, answer)
    of each answer, also those that the page gives itself. At the end of the steps: the end of input."""

    def __init__(self, lib, page, steps):
        super().__init__(lib, steps)
        self.page, self.seen, self.sent = page, [], []
        self.left = self
        self.steps, self.bool = list(steps), True

    def __bool__(self):
        return True

    def pop(self, _):
        q = self.asked[-1]
        ans = self.page.ask(q)
        if ans is None:
            if not self.steps:
                raise EOFError
            key, acts = self.steps.pop(0)
            if key != q.key:
                raise AssertionError(f"the engine asks {q.key}, the test expects {key}; sent: {self.sent}")
            for js in [acts] if isinstance(acts, str) else acts:
                if ans is not None:
                    raise AssertionError(f"an answer before the last act of {key}: {ans!r}")
                ans, value = self.page.do(js)
                if value is not None:
                    self.seen.append(value)
            if ans is None:
                raise AssertionError(f"no answer from the page at {key}: {acts}")
        if answers.forms_of(q.key, ans) is None:
            raise AssertionError(f"{q.key}: {ans!r} is no form of the answer list")
        self.sent.append((q.key, ans))
        return ans


@needs_node
@needs_deps
class EngineFormTest(unittest.TestCase):
    """The real menus of the engine, answered through the real forms of the page."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.lib = Path(tmp.name)
        (self.lib / "inbox").mkdir()
        self.item = _item(self.lib)
        data = pt.load_item(self.item)
        data["systems"][1].update(map=["A", "B"], suggest=None)        # every system has its parts
        data["ambitus"] = {p: {"range": r, "from": "operator"} for p, r in (("A", "C4-F5"), ("B", "C3-F4"), ("C", "F2-C4"))}
        pt.save_item(self.item, data)
        self.page = Page()
        self.addCleanup(self.page.close)

    def run_(self, fn, *args, steps):
        u = _User(self.lib, self.page, steps)
        u.out = u.run(fn, *args)
        self.assertEqual(u.steps, [], u.sent)              # every step was needed
        return u

    def ns(self, **kw):
        return argparse.Namespace(id=pt.load_item(self.item)["id"], build=False, **kw)

    def test_names_save_stays_and_done_leaves(self):
        from partitor import cli_parts
        u = self.run_(cli_parts.rename_parts, self.item, steps=[
            ("parts.names", ['type("Name of part 1", "Soprano")', 'tick("extract", false)', 'click("Save names")']),
            ("parts.names", ["text()", 'type("Name of part 2", "Tenore")', 'click("Done")'])])
        self.assertEqual(u.sent, [("parts.names", "1=Soprano;1=-"), ("parts.names", "2=Tenore"), ("parts.names", "")])
        self.assertIn("Names saved.", u.seen[0])
        data = pt.load_item(self.item)
        self.assertEqual((data["parts"], data["skip"]), (["Soprano", "Tenore", "C"], ["Soprano"]))

    def test_names_a_refused_name_keeps_the_form_open(self):
        from partitor import cli_parts
        u = self.run_(cli_parts.rename_parts, self.item, steps=[
            ("parts.names", ['type("Name of part 1", "B")', 'click("Done")']),
            ("parts.names", ["text()", 'type("Name of part 1", "Alto")', 'click("Done")'])])
        self.assertEqual(u.sent, [("parts.names", "1=B"), ("parts.names", "1=Alto"), ("parts.names", "")])
        self.assertIn(u.asked[1].data["error"], u.seen[0])
        self.assertTrue(u.asked[1].data["error"])
        self.assertEqual(pt.load_item(self.item)["parts"], ["Alto", "B", "C"])

    def test_groups_make_change_and_delete(self):
        from partitor import cli_parts
        u = self.run_(cli_parts.cmd_groups, self.ns(), steps=[
            ("groups.change", ['click("Make the group")', 'type("Name of the new group", "Low")', 'click("Make the group")', "alerts()",
                               'tick("2. (tenor clef) B")', 'tick("3. (bass clef) C")', 'click("Make the group")']),
            ("groups.change", ["text()", 'click("Change")', 'tick("2. (tenor clef) B", false)', 'tick("1. (treble clef) A")', 'click("Make the group")']),
            ("groups.change", ['type("Name of the new group", "High")', 'tick("1. (treble clef) A")', 'tick("2. (tenor clef) B")', 'click("Done")'])])
        self.assertEqual(u.seen[0], ["Tick the parts of the group Low."])
        self.assertIn("Group saved.", u.seen[1])
        self.assertEqual(pt.load_item(self.item)["groups"], {"Low": ["A", "C"], "High": ["A", "B"]})
        u = self.run_(cli_parts.cmd_groups, self.ns(), steps=[("groups.change", 'click("Delete")'), ("groups.change", 'click("Done")')])
        self.assertEqual((u.sent[0], pt.load_item(self.item)["groups"]), (("groups.change", "Low="), {"High": ["A", "B"]}))

    def test_ambitus_done_stops_at_the_range_that_the_engine_refuses(self):
        """C-040 of the audit: the form closed over the error. The engine refuses the second range: the form shows its words and
        what was typed, the third range waits; then Done sends the rest and leaves."""
        from partitor import cli_parts
        u = self.run_(cli_parts.ambitus_menu, pt.load_item(self.item), steps=[
            ("ambitus.part", ['type("Ambitus of A", "D4-G5")', 'type("Ambitus of B", "X9-F4")', 'type("Ambitus of C", "G2-D4")', 'click("Done")']),
            ("ambitus.part", ["alerts()", 'value("Ambitus of B")', 'type("Ambitus of B", "D3-F4")', 'click("Done")'])])
        self.assertEqual(u.sent, [("ambitus.part", "1"), ("ambitus.value", "D4-G5"), ("ambitus.part", "2"), ("ambitus.value", "X9-F4"),
                                  ("ambitus.part", "2"), ("ambitus.value", "D3-F4"), ("ambitus.part", "3"), ("ambitus.value", "G2-D4"), ("ambitus.part", "")])
        self.assertEqual(u.seen[0], [u.asked[4].data["error"]])
        self.assertEqual(u.seen[1], "X9-F4")
        self.assertEqual({p: a["range"] for p, a in pt.load_item(self.item)["ambitus"].items()}, {"A": "D4-G5", "B": "D3-F4", "C": "G2-D4"})

    def test_ambitus_off_from_the_list(self):
        from partitor import cli_parts
        self.run_(cli_parts.ambitus_menu, pt.load_item(self.item), steps=[
            ("ambitus.part", 'choose("How the ambitus of B is set", "no ambitus")'), ("ambitus.part", 'click("Done")')])
        self.assertEqual([a["from"] for a in pt.load_item(self.item)["ambitus"].values()], ["operator", "off", "operator"])

    def test_a_doubtful_note_with_a_typed_range(self):
        from partitor import cli_parts
        data = pt.load_item(self.item)
        data["ambitus"]["A"]["from"] = "auto"
        pt.save_item(self.item, data)
        rep = {"doubts": ["high F5 (bar 2): seen once"], "sides": ["high"], "suggest": "", "why": ""}
        with mock.patch.object(cli_parts, "ambitus_report", side_effect=lambda d, p: rep if p == "A" else {**rep, "sides": [], "doubts": []}):
            u = self.run_(cli_parts.confirm_ambitus, self.item, steps=[
                ("ambitus.check", ['click("Type a range…")', 'type("Ambitus of A", "D4")', 'click("Set this range")', "alerts()",
                                   'type("Ambitus of A", "D4-E5")', 'click("Set this range")'])])
        self.assertEqual(u.seen, [["Give the lowest and the highest note, such as G3-E5."]])
        self.assertEqual(pt.load_item(self.item)["ambitus"]["A"], {**pt.load_item(self.item)["ambitus"]["A"], "range": "D4-E5", "from": "operator"})

    def test_a_cue_for_two_parts(self):
        """Also for these parts: the page answers the questions of the other part itself, then the form of the first part is back."""
        from partitor import cli_cues
        u = self.run_(cli_cues.cmd_cues, self.ns(part=None), steps=[
            ("cues.part", 'click("1: A")'),
            ("cues.cue", ['choose("Cue from the part", "C")', 'type("First bar", "2")', 'type("Size of the cue", "3")', 'click("Add the cue")', "alerts()",
                          'type("Size of the cue", "0.5")', 'type("Last bar", "3")', 'tick("B")', 'click("Add the cue")']),
            ("cues.cue", ["text()", 'click("Done")'])])
        self.assertEqual(u.seen[0], ["size 3.0: from 0.3 to 1.0"])
        self.assertIn("Cues of A", u.seen[1])
        got = pt.load_item(self.item)["cues"]
        self.assertEqual({t: [(e["src"], e["bars"], e["size"]) for e in v] for t, v in got.items()},
                         {"A": [("C", [2, 3], 0.5)], "B": [("C", [2, 3], 0.5)]})

    def test_bar_numbers_saved_and_discarded(self):
        from partitor import cli_bars
        set17 = ['click("Set the number")', "alerts()", 'choose("System", "page 1, system 2 (bar 5)")', 'type("Number of its first bar", "17")', 'click("Set the number")']
        u = self.run_(cli_bars.cmd_bars, self.ns(), steps=[("bars.menu", set17), ("bars.menu", ["buttons()", 'click("Discard changes")'])])
        self.assertEqual(u.seen[0], ["Give the number of the first bar."])
        self.assertIn("Save changes", u.seen[1])
        self.assertFalse((pt.load_item(self.item).get("bar_rules") or {}).get("fix"))
        self.run_(cli_bars.cmd_bars, self.ns(), steps=[
            ("bars.menu", set17), ("bars.menu", ['type("Bars of the rehearsal letters", "2, 3")', 'click("Set the letters")']),
            ("bars.menu", ['type("Bar of the tempo mark", "2")', 'type("Text of the tempo mark", "Allegro")', 'click("Add the mark")']),
            ("bars.menu", 'click("Save changes")')])
        rules = pt.load_item(self.item)["bar_rules"]
        self.assertEqual(rules["fix"], {"p1.s2": 17})
        self.assertIn("Allegro", json.dumps(rules))

    def test_settings_a_refused_value_stays_in_the_form(self):
        from partitor import cli_main
        u = self.run_(cli_main.item_menu, self.item, steps=[
            ("item.menu", 'click("Settings")'),
            ("item.set", ['type("gap", "999")', 'click("Save settings")']),
            ("item.set", ["alerts()", 'choose("Settings for", "B")', 'type("gap", "9")', 'click("Save settings")']),
            ("item.menu", 'click("Back to your pieces")')])
        self.assertEqual(u.seen[0], [next(q for q in u.asked if q.key == "item.set" and q.data.get("error")).data["error"]])
        self.assertEqual(pt.load_item(self.item)["layout"], {"parts": {"B": {"gap": 9.0}}})

    def test_short_names(self):
        from partitor import cli_parts
        self.run_(cli_parts.short_menu, pt.load_item(self.item), steps=[
            ("short.part", ['type("Short name of A", "Al.")', 'type("Short name of C", "Ba.")', 'click("Done")'])])
        self.assertEqual({p: v["short"] for p, v in pt.load_item(self.item)["layout"]["parts"].items()}, {"A": "Al.", "C": "Ba."})

    def test_the_parts_of_a_system_with_a_new_part(self):
        """New part…: the name is refused (a part has it), then another one is taken: the list of that staff has the part that
        was made (to 1.9.0: the part with the refused name), and the other list keeps what was chosen before."""
        from partitor import cli_parts
        data = pt.load_item(self.item)
        data["systems"][1].update(map=["?", "?"], suggest=["A", "B"])
        pt.save_item(self.item, data)
        u = self.run_(cli_parts.choose_maps, self.item, steps=[
            ("parts.staff_numbers", ['choose("Part of staff 1", "3 · C (bass clef)")', 'choose("Part of staff 2", "New part…")',
                                     'type("Name of the new part", "A")', 'click("Add the part")']),
            ("parts.new_name", ["text()", 'type("Answer", "D")', 'click("OK")']),
            ("parts.staff_numbers", ['value("Part of staff 1") + " " + value("Part of staff 2")', 'click("Use these parts")'])])
        self.assertEqual(u.sent, [("parts.staff_numbers", "n"), ("parts.new_name", "A"), ("parts.new_name", "D"), ("parts.staff_numbers", "3 4")])
        self.assertIn(next(q for q in u.asked if q.key == "parts.new_name" and q.data and q.data.get("error")).data["error"], u.seen[0])
        self.assertEqual(u.seen[1], "3 4")
        data = pt.load_item(self.item)
        self.assertEqual((data["parts"], data["systems"][1]["map"]), (["A", "B", "C", "D"], ["C", "D"]))


class PageFilesTest(unittest.TestCase):
    def test_every_script_of_the_pages_is_in_the_build(self):
        """A script that build-browser.py does not copy is missing online only: forms.js holds every answer of the forms."""
        spec = importlib.util.spec_from_file_location("bb_forms", HERE.parent / "build-browser.py")
        bb = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(bb)
        for name in bb.PAGES:
            scripts = re.findall(r'<script src="([^"?]+)', (WEB / name).read_text(encoding="utf-8"))
            self.assertTrue(scripts, name)
            self.assertEqual([s for s in scripts if s not in bb.WEB_FILES + bb.VENDOR_FILES], [], name)


if __name__ == "__main__":
    unittest.main()
