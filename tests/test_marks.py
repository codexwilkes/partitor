# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Nathan Wilkes
"""Tempo marks, final and double barlines, the parts of a movement and page numbers above the
first staff: analysis, record and parts.

    venv/bin/python3 -m unittest -v tests/test_marks.py
"""
import argparse
import contextlib
import io
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

from support import SP, make_score_pdf, needs_deps, pt, setUpModule, tearDownModule  # noqa: E402,F401

X1 = 560        # the right end of the staves of make_score_pdf


def closing(page, tops, kind):
    """Make the last barline of system 1 (staves tops[:3]) a double or a final barline."""
    for t in tops[:3]:
        x, width = (X1 - 3.5, 0.8) if kind == "double" else (X1 - 4.5, 0.8)
        page.draw_line((x, t), (x, t + 4 * SP), width=width)
        if kind == "final":
            page.draw_line((X1 - 1.2, t), (X1 - 1.2, t + 4 * SP), width=2.4)


@needs_deps
class SectionTest(unittest.TestCase):
    """section_breaks and section_cuts: records only."""

    def rec(self, sid, **kw):
        return {"id": sid, "bars": 3, **kw}

    def breaks(self, a, b):
        from partitor.bars import section_breaks
        return section_breaks([self.rec("p1.s1", **a), self.rec("p1.s2", **b)])

    def test_only_a_final_barline_and_a_mark_start_a_movement(self):
        mark = {"tempo": [{"bar": 0}]}
        self.assertEqual(self.breaks({"finals": [2]}, mark), ({"p1.s2"}, {"p1.s1": "final"}))
        self.assertEqual(self.breaks({"doubles": [2]}, mark), (set(), {"p1.s1": "double"}))
        # no mark (or an unknown word): no movement start, but no rest goes past the barline
        self.assertEqual(self.breaks({"finals": [2]}, {}), (set(), {"p1.s1": "final"}))
        self.assertEqual(self.breaks({"doubles": [2]}, {}), (set(), {"p1.s1": "double"}))
        self.assertEqual(self.breaks({}, mark), (set(), {}))                     # no barline
        self.assertEqual(self.breaks({"finals": [1]}, mark), (set(), {}))        # not at the end
        self.assertEqual(self.breaks({"finals": [2]}, {"tempo": [{"bar": 1}]}),
                         (set(), {"p1.s1": "final"}))

    def test_inside_a_system(self):
        from partitor.bars import section_cuts
        rec = {"finals": [0], "doubles": [1, 2], "tempo": [{"bar": 1}, {"bar": 2}]}
        self.assertEqual(section_cuts(rec, 3), [(0, "final"), (1, "double")])
        self.assertEqual(section_cuts({"finals": [0]}, 3), [(0, "final")])

    def test_a_rest_is_cut_at_the_new_part(self):
        from partitor.build import rest_runs
        runs = rest_runs(5, 10, False, None, [], [], [(1, "final"), (2, "double")], "double")
        self.assertEqual([(r.bars, r.first, r.movement, r.final) for r in runs],
                         [(2, 10, False, "final"), (1, 12, True, "double"), (2, 13, False, "double")])

    def test_a_final_barline_without_a_mark_starts_no_movement(self):
        from partitor.build import rest_runs
        runs = rest_runs(3, 1, False, None, [], [], [(0, "final")], "", (), set())
        self.assertEqual([(r.bars, r.movement, r.final) for r in runs], [(1, False, "final"), (2, False, "")])

    def test_bar_edits_move_the_end_barlines(self):
        from partitor.bars import edit_bars, parse_bar_edit
        e = {"id": "p1.s1", "bars": 3, "finals": [2], "doubles": [1]}
        out, _ = edit_bars(e, [parse_bar_edit("p1.s1:j1/3")])
        self.assertEqual((out["finals"], out["doubles"]), ([1], [0]))

    def test_rest_bars_are_not_merged_across(self):
        from partitor.lines import _runs_of
        self.assertEqual(_runs_of([True] * 5), [(0, 4)])
        self.assertEqual(_runs_of([True] * 5, [(1, "double")]), [(0, 1), (2, 4)])


@needs_deps
class EndBarlineTest(unittest.TestCase):
    def kinds(self, kind):
        import pymupdf
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "s.pdf")
            make_score_pdf(path, extra=(lambda p, t: closing(p, t, kind)) if kind else None)
            res = pt.analyse_page(pymupdf.open(path)[0], 0, 200, 0, ocr=False)
        return [sorted({k for _, k in res.ends.get(g[0].system, [])}) for g in res.systems]

    def test_final_double_and_single(self):
        self.assertEqual(self.kinds("final"), [["final"], []])
        self.assertEqual(self.kinds("double"), [["double"], []])
        self.assertEqual(self.kinds(None), [[], []])


@needs_deps
class UnlayeredMarkTest(unittest.TestCase):
    """A page with a text layer whose mark is not in it (music text drawn as shapes). The text
    reader is a stub: the test is which ink is read, also where no OCR is installed."""

    def marks(self, near=None):
        import pymupdf

        def extra(page, tops):
            with pymupdf.open() as word:
                w = word.new_page(width=40, height=12)
                w.insert_text((2, 9), "Allegro", fontsize=9)
                pix = w.get_pixmap(dpi=600)
            page.insert_image(pymupdf.Rect(112, tops[3] - 18, 152, tops[3] - 6), pixmap=pix)
            if near:                                   # a real word beside the drawn one
                page.insert_text((300, tops[3] - 9), near, fontsize=7)

        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "s.pdf")
            make_score_pdf(path, extra=extra)
            page = pymupdf.open(path)[0]
            self.assertTrue(page.get_text("words"))
            with mock.patch("partitor.vision.ocr_line", return_value="Allegro"):
                res = pt.analyse_page(page, 0, 200, 0, ocr=True)
        return [[m[4] for m in res.tempo.get(g[0].system, [])] for g in res.systems]

    def test_a_drawn_mark_is_read(self):
        self.assertEqual(self.marks(), [[], ["Allegro"]])

    def test_a_drawn_mark_beside_a_layer_word_is_read(self):
        self.assertEqual(self.marks(near="dolce"), [[], ["Allegro"]])


@needs_deps
class PartsTest(unittest.TestCase):
    """A two-page score: page numbers on both, "Allegro" over system 2 of page 1, the Tenor
    at rest on page 1."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.share = Path(self.tmp.name)
        for d in ("inbox", "library"):
            (self.share / d).mkdir()
        self.env = mock.patch.dict(os.environ, {"PARTITOR_LIBRARY": str(self.share), "PARTITOR_JOBS": "1"})
        self.env.start()

    def tearDown(self):
        self.env.stop()
        self.tmp.cleanup()

    def score(self, kind, lower=False, text="Allegro", x=112, lower_text=None):
        import pymupdf

        def page(number, mark):
            def extra(pg, tops):
                pg.insert_text((X1 - 6, tops[0] - 5 * SP), str(number), fontsize=9)
                if mark:
                    if kind != "none":
                        closing(pg, tops, kind)
                    pg.insert_text((x, tops[3] - 9), text, fontsize=7)
                    if lower:                # the Bass staff prints the mark itself
                        pg.insert_text((x, tops[5] - 9), lower_text or text, fontsize=7)
            path = str(self.share / f"{number}.pdf")
            make_score_pdf(path, title="", extra=extra, quiet={(0, 1), (1, 1)} if number == 1 else ())
            return pymupdf.open(path)
        doc = page(1, True)
        doc.insert_pdf(page(2, False))
        doc.save(str(self.share / "inbox" / "two.pdf"))

    def new(self):
        out = io.StringIO()
        with mock.patch("builtins.input", lambda *_: ""), contextlib.redirect_stdout(out), \
                contextlib.redirect_stderr(out):
            pt._engine_step(pt.cmd_new, argparse.Namespace(n="1", jobs=None))
        item = next((self.share / "library").iterdir())
        return item, pt.load_item(item), out.getvalue()

    def rest_bars(self, item):
        """The bar counts of the rest lines of the Tenor part."""
        from partitor.lines import load_lines
        path = next((item / "lines").glob("*Tenor*.lines"))
        return [s.rest_src[2].bars for s in load_lines(path)["strips"] if s.rest_src is not None]

    def test_record_and_parts_with_a_double_barline(self):
        self.score("double")
        item, data, out = self.new()
        first, second = data["systems"][0], data["systems"][1]
        self.assertEqual(first["doubles"], [2], out)
        self.assertEqual([(t["text"], t["bar"]) for t in second["tempo"]], [("Allegro", 0)], out)
        self.assertEqual(len(second["tempo"][0]["box"]), 4)
        self.assertEqual([s["id"] for s in data["systems"] if s.get("head_drop")],
                         ["p1.s1", "p2.s1"], out)
        self.assertEqual(self.rest_bars(item), [3, 3], out)

    def test_a_mark_without_a_barline_starts_its_own_rest(self):
        self.score("none")
        item, data, out = self.new()
        self.assertNotIn("doubles", data["systems"][0])
        self.assertEqual(self.rest_bars(item), [3, 3], out)

    def marked(self, item, part):
        """(lines of a part with a tempo mark, how many of them carry a copy)."""
        from partitor.lines import load_lines
        strips = load_lines(next((item / "lines").glob(f"*{part}*.lines")))["strips"]
        return [s for s in strips if s.tempo_x]

    def test_a_build_of_some_parts_keeps_the_mark_of_the_others(self):
        # the Tenor prints the mark itself and is built first: the Bass keeps the one of the system header
        def extra(pg, tops):
            for t in tops[:2]:
                pg.insert_text((112, t - 9), "Allegro", fontsize=7)
        make_score_pdf(str(self.share / "inbox" / "two.pdf"), title="", extra=extra)
        item, data, out = self.new()

        def ink():
            return {p: [int(s.hdr.sum()) for s in self.marked(item, p)] for p in ("Tenor", "Bass")}
        full = ink()
        self.assertTrue(all(full["Bass"]), out)
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            pt._engine_step(pt.cmd_rebuild, argparse.Namespace(id=data["id"], build=False, parts=["Tenor", "Bass"],
                                                               jobs=None))
        self.assertEqual(ink(), full)

    def test_a_build_of_one_part_keeps_the_time_signature_of_its_rest(self):
        # page 2 has no staff of the Tenor; after bar 2 a double barline and a C on each staff
        import pymupdf
        from partitor.lines import load_lines

        def signature(pg, tops):
            for x in (416.5, 420):
                pg.draw_line((x, tops[0]), (x, tops[1] + 4 * SP), width=0.8)
            for y in (t + 2 * SP for t in tops[:2]):                # a C on both staves
                pg.draw_sector((439, y), (442.5, y - 3.6), 270, fullSector=False, width=1.4)
        one, two = str(self.share / "1.pdf"), str(self.share / "2.pdf")
        make_score_pdf(one, systems=1, title="")
        make_score_pdf(two, systems=1, staves=2, labels=("Alto", "Bass"), title="", lyrics=False, dot=False,
                       extra=signature, quiet={(0, 0), (0, 1)})
        with pymupdf.open(one) as doc, pymupdf.open(two) as more:
            doc.insert_pdf(more)
            doc.save(str(self.share / "inbox" / "two.pdf"))
        item, data, out = self.new()

        def signatures():
            strips = load_lines(next((item / "lines").glob("*Tenor*.lines")))["strips"]
            return [s.rest_src[2].timesig is not None for s in strips if s.rest_src is not None]
        full = signatures()
        self.assertIn(True, full, out)
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            pt._engine_step(pt.cmd_rebuild, argparse.Namespace(id=data["id"], build=False, parts=["Tenor"], jobs=None))
        self.assertEqual(signatures(), full)

    def test_every_part_has_the_mark_once(self):
        self.score("double")
        item, data, out = self.new()
        for part in ("Alto", "Tenor", "Bass"):
            self.assertEqual(len(self.marked(item, part)), 1, f"{part}\n{out}")
        # the same ink once in every part: the header of the source, or a copy (the resting Tenor)
        counts = []
        for part in ("Alto", "Tenor", "Bass"):
            line = self.marked(item, part)[0]
            self.assertFalse(line.hdr[int(line.staff_top):].any(), part)
            counts.append(int(line.hdr[:int(line.staff_top)].sum()))
        self.assertGreater(min(counts), 0)
        self.assertLess(max(counts), 1.2 * min(counts), counts)

    def test_a_staff_that_prints_the_mark_gets_no_second_copy(self):
        self.score("double", lower=True)
        item, data, out = self.new()
        self.assertEqual(data["systems"][1]["tempo"][0].get("own"), [2], out)
        line = self.marked(item, "Bass")[0]
        self.assertFalse(line.hdr.any(), "the header copy is printed above the own one")

    def test_a_gradual_change_is_copied_and_starts_no_movement(self):
        self.score("final", text="poco rit.")
        item, data, out = self.new()
        self.assertEqual([t["text"] for t in data["systems"][1]["tempo"]], ["poco rit."], out)
        self.assertEqual([s["bar"] for s in data["systems"]][:2], [1, 4], out)     # the count goes on
        for part in ("Alto", "Tenor", "Bass"):
            line = self.marked(item, part)
            self.assertEqual(len(line), 1, part)
            self.assertTrue(line[0].hdr[:int(line[0].staff_top)].any(), part)

    def test_a_gradual_change_over_two_staves_prints_once_in_each_part(self):
        self.score("none", lower=True, text="rit.", x=150, lower_text="ritard.")
        item, data, out = self.new()
        self.assertEqual(data["systems"][1]["tempo"][0].get("own"), [2], out)
        self.assertFalse(self.marked(item, "Bass")[0].hdr.any(), "a second copy above the own one")

    def test_the_proof_names_the_mark_and_its_bar(self):
        import pymupdf
        self.score("double")
        item, data, out = self.new()
        with pymupdf.open(next(item.glob("*proof.pdf"))) as doc:
            text = doc[0].get_text()
        self.assertIn("tempo: Allegro (bar 4)", text)

    def bars_menu(self, data, *answers):
        replies = iter([*answers, ""])
        out = io.StringIO()
        with mock.patch("builtins.input", lambda *_: next(replies, "")), contextlib.redirect_stdout(out), \
                contextlib.redirect_stderr(out):
            pt._engine_step(pt.cmd_bars, argparse.Namespace(id=data["id"], build=False, jobs=None))
        return out.getvalue()

    def test_the_bar_menu_adds_and_removes_a_mark(self):
        self.score("double")
        item, data, out = self.new()
        screen = self.bars_menu(data, "t 1 Adagio molto", "t 4", "t 999 Presto")
        rules = pt.load_item(item)["bar_rules"]
        self.assertEqual(rules["tempo_add"], ["p1.s1:0 Adagio molto"], screen)
        self.assertEqual(rules["tempo_drop"], ["p1.s2:0"], screen)
        self.assertIn("no bar 999", screen)
        with contextlib.redirect_stdout(io.StringIO()):
            pt._engine_step(pt.cmd_rebuild, argparse.Namespace(id=data["id"], jobs=None))
        for part in ("Alto", "Tenor", "Bass"):
            self.assertEqual(len(self.marked(item, part)), 1, part)
            line = self.marked(item, part)[0]
            self.assertTrue(line.hdr[:int(line.staff_top)].any(), part)

    def test_analyse_again_keeps_a_removed_and_a_typed_mark(self):
        self.score("double")
        item, data, out = self.new()
        self.bars_menu(data, "t 1 Adagio molto", "t 4")
        rules = pt.load_item(item)["bar_rules"]
        want = {k: rules[k] for k in ("tempo_add", "tempo_drop")}
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            pt._engine_step(pt.cmd_analyse, argparse.Namespace(id=data["id"], all=False, yes=True))
            pt._engine_step(pt.cmd_rebuild, argparse.Namespace(id=data["id"], jobs=None))
        rules = pt.load_item(item)["bar_rules"]
        self.assertEqual({k: rules.get(k) for k in want}, want)
        for part in ("Alto", "Tenor", "Bass"):
            self.assertEqual(len(self.marked(item, part)), 1, part)     # the typed one only

    def test_a_removed_mark_is_in_no_part(self):
        self.score("double")
        item, data, out = self.new()
        data["bar_rules"] = {**(data.get("bar_rules") or {}), "tempo_drop": ["p1.s2:0"]}
        pt.save_item(item, data)
        with contextlib.redirect_stdout(io.StringIO()):
            pt._engine_step(pt.cmd_rebuild, argparse.Namespace(id=data["id"], jobs=None))
        for part in ("Alto", "Tenor", "Bass"):
            self.assertEqual(self.marked(item, part), [], part)


@needs_deps
class OwnTitleTest(unittest.TestCase):
    """A title of the system header that a lower staff prints above itself too: its part
    prints it once."""

    def taken(self, own_text, part=1):
        import types

        import cv2
        import numpy as np
        from partitor.config import OWN_HEADER_BASE, OWN_NONE
        from partitor.markcopy import own_copy_only
        owner = np.full((900, 700), OWN_NONE, np.int32)

        def write(text, y, code):
            img = np.zeros(owner.shape, np.uint8)
            cv2.putText(img, text, (100, y), cv2.FONT_HERSHEY_DUPLEX, 0.6, 1, 1)
            owner[img > 0] = code
        write("3. Laetatus Sum.", 150, OWN_HEADER_BASE)
        if own_text:
            write(own_text, 552, 1)
        staves = [types.SimpleNamespace(idx=i, top=t, sp=12.0, system=0)
                  for i, t in enumerate((200.0, 600.0))]
        res = types.SimpleNamespace(owner=owner, staves=staves, sp=12.0)
        head = owner == OWN_HEADER_BASE
        with own_copy_only(res, {"staves": [0, 1]}, [part], 0, []):
            left = int((owner == OWN_HEADER_BASE).sum())
        self.assertTrue((owner[head] == OWN_HEADER_BASE).all(), "the header is put back")
        return 1 - left / int(head.sum())

    def test_the_same_title_above_the_staff_leaves_the_header(self):
        self.assertGreater(self.taken("3. Laetatus Sum."), 0.99)

    def test_another_text_above_the_staff_keeps_the_header(self):
        self.assertEqual(self.taken("Organo tacet ad lib"), 0)

    def test_no_text_above_the_staff_keeps_the_header(self):
        self.assertEqual(self.taken(None), 0)

    def test_the_top_staff_keeps_its_header(self):
        self.assertEqual(self.taken("3. Laetatus Sum.", part=0), 0)


class SetTempoTest(unittest.TestCase):
    """The operator's changes: tempo_add and tempo_drop."""

    E = {"id": "p1.s2", "bars": 3, "widths": [20.0, 20.0, 20.0],
         "tempo": [{"bar": 0, "x": 100, "text": "Allegro", "box": [100, 0, 160, 20]}],
         "geom": {"staves": [[100, 40, 80]]}}

    def test_remove_add_and_replace(self):
        from partitor.bars import set_tempo, tempo_of
        rules: dict = {}
        texts = lambda: [(m["bar"], m["text"], bool(m["box"])) for m in tempo_of(self.E, self.E, rules)]
        self.assertEqual(texts(), [(0, "Allegro", True)])
        self.assertEqual(set_tempo(rules, self.E, self.E, 0, "Allegro"), "as printed")
        self.assertEqual(rules, {})
        self.assertEqual(set_tempo(rules, self.E, self.E, 0), "removed")
        self.assertEqual((rules, texts()), ({"tempo_drop": ["p1.s2:0"]}, []))
        set_tempo(rules, self.E, self.E, 2, "Più  mosso")
        self.assertEqual(texts(), [(2, "Più mosso", False)])
        self.assertEqual(set_tempo(rules, self.E, self.E, 2), "removed")
        set_tempo(rules, self.E, self.E, 0, "Adagio")
        self.assertEqual(texts(), [(0, "Adagio", False)])
        for bar in (1, 3):
            with self.assertRaises(ValueError):
                set_tempo(rules, self.E, self.E, bar)

    def test_the_bar_follows_the_barlines(self):
        from partitor.bars import detected_bar
        t = {"bar": 1, "x": 300, "text": "Presto"}
        self.assertEqual(detected_bar(self.E, self.E, t), 1)
        self.assertEqual(detected_bar(self.E, {**self.E, "widths": [40.0, 20.0]}, t), 0)

    def test_an_added_mark_starts_a_movement(self):
        from partitor.bars import section_breaks
        a, b = {"id": "a", "bars": 1, "finals": [0]}, {"id": "b", "bars": 1}
        self.assertEqual(section_breaks([a, b], {"b": {0}}), ({"b"}, {"a": "final"}))
        self.assertEqual(section_breaks([a, {**b, "tempo": [{"bar": 0}]}], {"b": set()}),
                         (set(), {"a": "final"}))
        self.assertEqual(section_breaks([a, {**b, "tempo": [{"bar": 0, "text": "Adagio"}]}])[0], {"b"})
        self.assertEqual(section_breaks([a, {**b, "tempo": [{"bar": 0, "text": "rit."}]}])[0], set())


@needs_deps
class TextInkTest(unittest.TestCase):
    def test_stamp_stands_above_the_staff(self):
        import numpy as np
        from partitor.model import Strip
        from partitor.strips import stamp_mark, text_ink
        mask = text_ink("Allegro", 10.0)
        self.assertGreater(mask.shape[1], 2 * mask.shape[0])
        img = np.zeros((60, 400), bool)
        line = stamp_mark(Strip(img, 0, 10, 50, 10.0, img.copy()), 390, mask)
        self.assertEqual(line.img.shape[1], 400)                      # moved left, not wider
        rows = np.flatnonzero(line.img.any(axis=1))
        self.assertLessEqual(rows.max(), line.staff_top - 17)
        self.assertEqual(line.staff_bottom - line.staff_top, 40)


if __name__ == "__main__":
    unittest.main()


@needs_deps
class TimeSigOnRestLineTest(unittest.TestCase):
    """The time signature that the source prints after a double barline reaches the rest line
    of a part that has no staff there (markcopy.timesig_ink, RestRun.timesig)."""

    SP = 18

    def res(self, sig=True, notes=False):
        import numpy as np
        from types import SimpleNamespace
        sp = self.SP
        top = 20
        bot = top + 4 * sp
        owner = np.full((bot + 20, 700), -1, np.int32)
        for k in range(5):
            owner[top + k * sp, 10:690] = 0
        owner[top:bot + 1, 300:304] = 0                  # a double barline: two strokes
        owner[top:bot + 1, 311:315] = 0
        if sig:                                            # a C: ring open to the right, centred
            c = top + 2 * sp
            owner[c - 14:c + 15, 330:334] = 0
            owner[c - 14:c - 10, 330:346] = 0
            owner[c + 11:c + 15, 330:346] = 0
        if notes:
            owner[top + 10:top + 40, 380:384] = 0        # a stem close behind: notes, not a signature
        st = SimpleNamespace(top=float(top), bottom=float(bot), sp=float(sp), x0=10, system=0)
        return SimpleNamespace(staves=[st], owner=owner, barlines={0: [157, 313, 600]}, sp=float(sp))

    def test_the_signature_after_a_double_barline_is_cut(self):
        from partitor.markcopy import timesig_ink
        out = timesig_ink(self.res(), 0, 0, 2)
        self.assertIsNotNone(out)
        mask, sp = out
        self.assertEqual(sp, self.SP)
        self.assertEqual(mask.shape[0], 4 * self.SP + 1)
        self.assertTrue(10 <= mask.shape[1] <= 3 * self.SP)

    def test_no_signature_no_copy(self):
        from partitor.markcopy import timesig_ink
        self.assertIsNone(timesig_ink(self.res(sig=False), 0, 0, 2))
        self.assertIsNone(timesig_ink(self.res(), 0, 0, 0))

    def test_notes_close_behind_are_no_signature(self):
        from partitor.markcopy import timesig_ink
        self.assertIsNone(timesig_ink(self.res(notes=True), 0, 0, 2))

    def staves(self, *kinds, gap=0):
        """staves -> a system of staves after a double barline; each kind: a time signature ("C", "3/2",
        "6/8"), "note", "rest4", "rest8" (music font), or "" (nothing). gap: moves the glyph (px)."""
        import numpy as np
        import pymupdf
        from types import SimpleNamespace
        from partitor.clef import _font
        sp, font = self.SP, pymupdf.Font(fontfile=_font("music")[1])
        with pymupdf.open() as doc:
            pg = doc.new_page(width=700, height=10 * sp * len(kinds))
            for k, kind in enumerate(kinds):
                top = (10 * k + 3) * sp
                for i in range(5):
                    pg.draw_line((10, top + i * sp), (690, top + i * sp), width=2)
                for x in (302, 312):
                    pg.draw_line((x, top), (x, top + 4 * sp), width=4)
                x = 328 + gap
                rows = {"C": "\ue08a", "note": "\ue1d5", "rest4": "\ue4e5", "rest8": "\ue4e6", "": ""}.get(kind) \
                    if "/" not in kind else [chr(0xE080 + int(c)) for c in kind.split("/")]
                w = pymupdf.TextWriter(pg.rect)
                for j, text in enumerate(rows):
                    w.append((x, top + (1 + 2 * j if "/" in kind else 3 if kind == "note" else 2) * sp), text, font=font,
                             fontsize=4 * sp)
                w.write_text(pg)
            px = pg.get_pixmap(colorspace="gray")
        black = np.frombuffer(px.samples, np.uint8).reshape(px.h, px.stride)[:, :px.w] < 128
        owner = np.full(black.shape, -1, np.int32)
        for k in range(len(kinds)):
            owner[10 * k * sp:10 * (k + 1) * sp][black[10 * k * sp:10 * (k + 1) * sp]] = k
        return SimpleNamespace(staves=[SimpleNamespace(top=float((10 * k + 3) * sp), bottom=float((10 * k + 7) * sp),
                                                       sp=float(sp), x0=10, system=0) for k in range(len(kinds))],
                               owner=owner, barlines={0: [157, 313, 600]}, sp=float(sp))

    def found(self, *kinds, **kw):
        from partitor.markcopy import timesig_ink
        res, system = self.staves(*kinds, **kw), list(range(len(kinds)))
        return [timesig_ink(res, i, 0, 2, system) is not None for i in system]

    def test_a_signature_on_every_staff_is_found(self):
        for kind in ("C", "3/2", "6/8", "4/4"):
            self.assertEqual(self.found(kind, kind, kind), [True] * 3, kind)

    def test_a_signature_on_most_staves_is_found_there_only(self):
        self.assertEqual(self.found("C", "", "C"), [True, False, True])

    def test_a_note_is_no_signature(self):
        self.assertEqual(self.found("note", "", ""), [False] * 3)
        self.assertEqual(self.found("note", "note", "note"), [False] * 3)          # the stem says it
        self.assertEqual(self.found("note"), [False])

    def test_a_glyph_on_one_staff_of_several_is_no_signature(self):
        self.assertEqual(self.found("C", "", ""), [False] * 3)

    def test_the_rest_of_a_tutti_is_no_signature(self):
        for kind in ("rest4", "rest8"):
            self.assertEqual(self.found(kind, kind, kind), [False] * 3, kind)

    def test_a_sign_where_another_staff_has_a_note_is_no_signature(self):
        self.assertEqual(self.found("C", "C", "note"), [False] * 3)

    def test_a_stem_before_the_glyph_makes_it_a_rest(self):
        res = self.staves("C", "C", gap=18)
        from partitor.markcopy import timesig_ink
        self.assertIsNotNone(timesig_ink(res, 0, 0, 2, [0, 1]))
        for st in res.staves:                             # a stem that comes down from a note above the staff
            res.owner[int(st.top):int(st.top) + 40, 330:333] = res.staves.index(st)
        self.assertIsNone(timesig_ink(res, 0, 0, 2, [0, 1]))

    def test_the_dots_of_a_repeat_sign_are_not_part_of_the_signature(self):
        from partitor.markcopy import timesig_ink
        plain = timesig_ink(self.staves("C", "C", gap=18), 0, 0, 2, [0, 1])[0].shape
        res = self.staves("C", "C", gap=18)
        for k, st in enumerate(res.staves):
            for d in (1.5, 2.5):
                y = int(st.top + d * self.SP)
                res.owner[y - 4:y + 5, 322:331] = k
        self.assertEqual(timesig_ink(res, 0, 0, 2, [0, 1])[0].shape, plain)

    def test_a_part_without_a_staff_reads_the_system_staves(self):
        from partitor.markcopy import timesig_runs
        res = self.res()
        self.assertEqual(timesig_runs(res, [], 0, [(1, "double")]), {})        # nothing to read on
        out = timesig_runs(res, [], 0, [(1, "double")], [0])                   # the staves of the system
        self.assertEqual(list(out), [2])
        self.assertEqual(timesig_runs(res, [0], 0, [(1, "double")], [0]).keys(), out.keys())
        self.assertEqual(timesig_runs(self.res(sig=False), [], 0, [(1, "double")], [0]), {})

    def test_the_run_carries_it_and_a_run_with_it_is_not_merged(self):
        from partitor.markcopy import rest_runs
        sig = (object(), 18.0)
        runs = rest_runs(4, 1, False, None, [], [], [(1, "double")], "", sigs={2: sig})
        self.assertEqual([r.timesig for r in runs], [None, sig])

    def test_the_rest_line_shows_it_before_the_bar(self):
        import numpy as np
        from partitor import lines
        from partitor.model import RestRun, Strip
        img = np.zeros((140, 300), bool)
        for k in range(5):
            img[60 + 10 * k, :] = True
        src = Strip(img, 0, 60, 100, 10.0, np.zeros_like(img))
        glyph = np.zeros((41, 8), bool)
        glyph[10:30, 2:4] = True
        plain = lines.make_rest_strip(src, src, 40, RestRun(4, 9, False, None, None), {})
        with_sig = lines.make_rest_strip(src, src, 40,
                                         RestRun(4, 9, False, None, None, timesig=(glyph, 10.0)), {})
        top = with_sig.staff_top
        self.assertTrue(with_sig.img[top + 10:top + 30, 40 + 8 + 2:40 + 8 + 4].all())   # stamped after the prefix
        self.assertFalse(plain.img[top + 12:top + 18, 40 + 8 + 2:40 + 8 + 4].any())
        first = int(np.flatnonzero(with_sig.img[top + 22, 40 + 8 + 8:])[0])
        self.assertGreaterEqual(first, 8)                 # the H-bar starts after the signature
        self.assertEqual(int(np.flatnonzero(plain.img[top + 22, 40:])[0]), 20)

    def test_ink_at_the_end_of_the_prefix_does_not_fill_the_rest_line(self):
        import numpy as np
        from partitor import lines
        from partitor.model import RestRun, Strip
        img = np.zeros((140, 300), bool)
        for k in range(5):
            img[60 + 10 * k, :] = True
        img[55:105, 38:40] = True                         # a stroke in the last column of the prefix
        src = Strip(img, 0, 60, 100, 10.0, np.zeros_like(img))
        out = lines.make_rest_strip(src, src, 40, RestRun(1, 9, False, None, None), {})
        top = out.staff_top
        col = out.img[top:top + 41, 70]
        self.assertEqual(int(col.sum()), 5)               # five staff lines, nothing more
