# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Nathan Wilkes
"""Shared helpers for the engine tests (tests/test_*.py) and for tools/g0_golden.py.

What is here: the loader that makes the engine script importable as `pt`, the package
modules that tests patch or read state from (`analysis`, `build`, `clef`, `cli_items`, `cli_parts`, `config`, `console`, `library`, `lines`, `parallel`, `render`,
`vision`, `ownership`, `stagecache`; patch the
owner, never a copy: rule R1 in CONTRIBUTING.md), `HAVE_DEPS` and `needs_deps`, the synthetic score and scan drawers
(`make_score_pdf`, `rasterize`), `mock_attr`, and the module fixtures
`setUpModule` and `tearDownModule` (a synthetic logo in PARTITOR_LOGO). A test
file imports the two fixture names from here, so every file runs with a logo.

Import errors: only a missing third-party package (cv2, numpy, pymupdf, yaml)
sets HAVE_DEPS to False and skips the engine tests. An import error of the
engine itself is not caught here: it stops the test run.

Run a test file by its path or with `unittest discover -s tests`; both find
this module, because tests/ is put on sys.path.
"""
import atexit
import contextlib
import os
import shutil
import sys
import tempfile
import types
import unittest
from pathlib import Path

# The tests never read the host's library (a sandbox install owns /var/lib/partitor, and an
# unreadable folder stops every build). Without an own PARTITOR_LIBRARY, each run gets an
# empty folder; a test that needs a library sets its own (mock.patch.dict, env=).
if "PARTITOR_LIBRARY" not in os.environ:
    _EMPTY_LIBRARY = tempfile.mkdtemp(prefix="partitor-test-library-")
    os.environ["PARTITOR_LIBRARY"] = _EMPTY_LIBRARY
    atexit.register(shutil.rmtree, _EMPTY_LIBRARY, True)

HERE = os.path.dirname(os.path.abspath(__file__))
SRC = os.path.join(HERE, "..", "lib", "partitor-engine")
LIB = os.path.abspath(os.path.join(HERE, "..", "lib"))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

try:
    import cv2  # noqa: F401
    import numpy as np
    import pymupdf
    import yaml  # noqa: F401
    HAVE_DEPS = True
except ImportError:          # system python without the venv packages
    cv2 = np = pymupdf = yaml = None
    HAVE_DEPS = False

pt = analysis = build = clef = cli_items = cli_parts = config = console = lines = library = ownership = parallel = render = stagecache = vision = None


class _View(types.ModuleType):
    """`pt`: one object over the whole package (plan 5.2). A read finds the module that
    defines the name; a write goes to that module, so `mock_attr(pt, NAME, fake)` and
    `pt.NAME = fake` patch the owner, the only place the code reads the name from (R1).
    A name that no module defines raises AttributeError (a typo would make a dead patch).
    The table is built from the source of the modules; a name defined in two modules is
    refused when it is used."""

    def __init__(self, owners):
        super().__init__("partitor_view")
        object.__setattr__(self, "_owners", owners)

    def _owner(self, name):
        found = object.__getattribute__(self, "_owners").get(name, [])
        if len(found) != 1:
            raise AttributeError(f"{'no module defines' if not found else 'several modules define'}"
                                 f" {name!r}: {found}")
        return found[0]

    def __getattr__(self, name):             # only when the normal lookup fails
        return getattr(self._owner(name), name)

    def __setattr__(self, name, value):
        setattr(self._owner(name), name, value)

    def __delattr__(self, name):
        raise AttributeError("pt: delete the name on its module, not on the view")


def _package_view():
    """Import every module of lib/partitor and return the view over them."""
    import ast
    import importlib
    pkg = os.path.join(LIB, "partitor")
    names = sorted(f[:-3] for f in os.listdir(pkg) if f.endswith(".py") and f != "__main__.py")
    owners = {}
    for n in names:
        mod = importlib.import_module("partitor" if n == "__init__" else f"partitor.{n}")
        with open(os.path.join(pkg, n + ".py"), encoding="utf-8") as fh:
            tree = ast.parse(fh.read())
        for node in tree.body:
            for sub in ast.walk(node) if isinstance(node, (ast.If, ast.Try)) else [node]:
                if isinstance(sub, (ast.FunctionDef, ast.ClassDef)):
                    bound = [sub.name]
                elif isinstance(sub, ast.Assign):
                    bound = [t.id for t in sub.targets if isinstance(t, ast.Name)]
                elif isinstance(sub, ast.AnnAssign) and isinstance(sub.target, ast.Name):
                    bound = [sub.target.id]
                else:
                    continue
                for name in bound:
                    if not name.startswith("__") and mod not in owners.setdefault(name, []):
                        owners[name].append(mod)
    return _View(owners)


def package_holders(name):
    """The package modules whose namespace holds NAME. One entry (the owner) means that no
    module keeps a copy made by `from x import NAME` (rule R1). Needs the modules imported."""
    return sorted(k for k, m in sys.modules.items() if k.startswith("partitor.") and name in vars(m))


if HAVE_DEPS:
    if LIB not in sys.path:
        sys.path.insert(0, LIB)              # the launcher does this for the engine itself
    pt = _package_view()                     # an import error of a module must show here
    from partitor import analysis, build, clef, cli_items, cli_parts, config, console, library, lines, ownership, parallel, render, stagecache, vision  # noqa: E402,F401

needs_deps = unittest.skipUnless(HAVE_DEPS, "partitor venv packages not installed")

_LOGO_TMP = None
_LOGO_OLD = None


def make_logo_png(path, w=400, h=457):
    """Write a plain synthetic PNG (aspect about 0.88, like a tall mark) for the logo tests."""
    pix = pymupdf.Pixmap(pymupdf.csRGB, pymupdf.IRect(0, 0, w, h), False)
    pix.set_rect(pix.irect, (20, 20, 20))
    pix.save(str(path))


def setUpModule():
    """The logo is optional (PARTITOR_LOGO). Tests run with a synthetic one;
    LogoOptionalTests removes it for single tests."""
    global _LOGO_TMP, _LOGO_OLD
    _LOGO_OLD = os.environ.get("PARTITOR_LOGO")
    if HAVE_DEPS:
        _LOGO_TMP = tempfile.mkdtemp(prefix="pt-logo-")
        make_logo_png(Path(_LOGO_TMP, "logo.png"))
        os.environ["PARTITOR_LOGO"] = str(Path(_LOGO_TMP, "logo.png"))


def tearDownModule():
    if _LOGO_TMP:
        shutil.rmtree(_LOGO_TMP, ignore_errors=True)
    if _LOGO_OLD is None:
        os.environ.pop("PARTITOR_LOGO", None)
    else:
        os.environ["PARTITOR_LOGO"] = _LOGO_OLD


SP = 6.0          # staff space in points for synthetic pages (~33 px at 400 dpi)


def make_score_pdf(path, systems=2, staves=3, curve=0.0, labels=("Alto", "Tenor", "Bass"),
                   title="Test Chorale", lyrics=True, dot=True, connector="solid",
                   extra=None, quiet=(), rest_bars=None, skip_bars=()):
    """Write a synthetic one-page vector score. quiet: {(system, staff)}
    drawn with a half-rest block in each bar instead of notes. rest_bars:
    {(system, staff): {bar, ...}} (bars 0, 1, 2 of the system) drawn with the
    block and no notes; the other bars of that staff keep their notes.

    systems x staves, staff lines 6 pt apart, a bracket and system barline,
    barlines, noteheads, one ledger note above staff 1, a staccato dot, a
    lyric row under staff 1, labels left, a title, a page number. curve
    bends every staff line (pt) to test dewarp on a raster copy. skip_bars:
    {(system, staff, n)}: the barline n (0, 1, 2) is not drawn on that staff (a
    barline on two of three staves is no barline "on every staff": it stays doubtful)."""
    doc = pymupdf.open()
    page = doc.new_page(width=612, height=792)
    x0, x1 = 110, 560
    y = 170
    tops = []
    for s in range(systems):
        sys_top = y
        for k in range(staves):
            tops.append(y)
            for ln in range(5):
                yy = y + ln * SP
                if curve:
                    pts = [pymupdf.Point(x, yy + curve * np.sin((x - x0) / (x1 - x0) * np.pi))
                           for x in np.linspace(x0, x1, 40)]
                    page.draw_polyline(pts, width=0.6)
                else:
                    page.draw_line((x0, yy), (x1, yy), width=0.6)
            for n_bx, bx in enumerate((x0 + 170, x0 + 310, x1)):
                if (s, k, n_bx) not in skip_bars:
                    page.draw_line((bx, y), (bx, y + 4 * SP), width=0.8)
            cells = ((x0, x0 + 170), (x0 + 170, x0 + 310), (x0 + 310, x1))
            rests_here = set(range(3)) if (s, k) in quiet else set((rest_bars or {}).get((s, k), ()))
            for b_i in sorted(rests_here):
                a_, b_ = cells[b_i]
                mid = (a_ + b_) / 2
                page.draw_rect(pymupdf.Rect(mid - 5, y + 2 * SP - 3, mid + 5, y + 2 * SP),
                               fill=(0, 0, 0))
            if (s, k) not in quiet:
                for nx in range(x0 + 40, x1 - 20, 35):
                    if any(cells[b_i][0] <= nx < cells[b_i][1] for b_i in rests_here):
                        continue
                    cy = y + ((nx // 35) % 5) * SP
                    page.draw_oval(pymupdf.Rect(nx, cy - 2.6, nx + 7.5, cy + 2.6),
                                   fill=(0, 0, 0))
                    page.draw_line((nx + 7.2, cy), (nx + 7.2, cy - 3.3 * SP), width=0.7)
            if s == 0 and k < len(labels):
                page.insert_text((40, y + 2.5 * SP), labels[k], fontsize=9)
            y += 4 * SP + 9 * SP
        sys_bottom = y - 9 * SP
        if connector == "solid":
            page.draw_line((x0, sys_top), (x0, sys_bottom), width=1.0)
            page.draw_rect(pymupdf.Rect(x0 - 6, sys_top - 2, x0 - 3, sys_bottom + 2), fill=(0, 0, 0))
        elif connector == "dotted":
            yy = sys_top
            while yy < sys_bottom:
                page.draw_line((x0, yy), (x0, min(yy + 3, sys_bottom)), width=1.0)
                yy += 5
        y += 8 * SP
    first = tops[0]
    if title:
        page.insert_text((230, first - 70), title, fontsize=20)
    # ledger note above staff 1 (one ledger line 1 sp above the top line)
    page.draw_line((x0 + 200, first - SP), (x0 + 214, first - SP), width=0.6)
    page.draw_oval(pymupdf.Rect(x0 + 203, first - SP - 2.6, x0 + 210.5, first - SP + 2.6),
                   fill=(0, 0, 0))
    if dot:          # staccato dot just above staff 1 (belongs to staff 1)
        page.draw_circle((x0 + 252, first - 0.8 * SP), 0.9, fill=(0, 0, 0))
    if lyrics:       # lyric row in the upper part of the gap under staff 1
        for i, w in enumerate(["Wie", "sich", "ein", "Vater", "er", "barmt"]):
            page.insert_text((x0 + 40 + i * 60, first + 4 * SP + 2.5 * SP), w, fontsize=8)
    page.insert_text((300, 770), "1", fontsize=9)
    if extra:
        extra(page, tops)
    doc.save(path)
    return tops


def make_live_pdf(path):
    """The score of tools/test-live.sh: the unit-test score, with the first barline of each system left
    off its third staff, so that it is found on two of three staves only and stays doubtful (a barline
    on every staff at one x is confirmed: `bars r` needs a doubtful one)."""
    return make_score_pdf(path, skip_bars={(s, 2, 0) for s in range(2)})


def make_uncertain_barline_pdf(path):
    """A score that asks bars.add_barline and bars.keep_printed (P-715, Q5): the printed number 5 on
    system 2, where the barlines count bar 4 (a bar is missing in system 1), and in system 1 two
    uncertain barlines (a staff-high line with a notehead close beside it on every staff: possible,
    not counted; detect_barlines `maybe`). Two places for one missing bar: the engine asks."""
    x0 = 110

    def extra(page, tops):
        page.insert_text((x0 + 2, tops[3] - 4), "5", fontsize=9)
        for t in tops[:3]:
            for xx in (x0 + 232, x0 + 266):
                page.draw_line((xx, t), (xx, t + 4 * SP), width=0.8)
                cy = t + 2 * SP
                page.draw_oval(pymupdf.Rect(xx + 1.0, cy - 2.6, xx + 8.5, cy + 2.6), fill=(0, 0, 0))
    return make_score_pdf(path, systems=2, staves=3, extra=extra)


def make_low_title_pdf(path):
    """A score that asks parts.drop_above (P-704, Q5): no title on top, a centred title over system 2
    (a piece that begins low on the page; system 1 may be the end of the piece before)."""
    def extra(page, tops):
        page.insert_text((236, tops[3] - 30), "Second Piece", fontsize=18)
    return make_score_pdf(path, systems=2, staves=3, title="", extra=extra)


def make_late_part_pdf(path):
    """A score whose fullest system is not the label reference (0.48.0): page 1 has one system of
    three labelled staves (Alto, Tenor, Bass), page 2 one system of five unlabelled staves (a part
    on two staves joins later, as a choir does)."""
    with tempfile.TemporaryDirectory() as d:
        a, b = os.path.join(d, "a.pdf"), os.path.join(d, "b.pdf")
        make_score_pdf(a, systems=1, staves=3)
        make_score_pdf(b, systems=1, staves=5, labels=(), title="")
        doc = pymupdf.open(a)
        doc.insert_pdf(pymupdf.open(b))
        doc.save(path)


def _join_pdfs(path, *makers):
    """Write one PDF from pages that make_score_pdf calls draw: each maker takes the path of its page."""
    with tempfile.TemporaryDirectory() as d, pymupdf.open() as doc:
        for i, make in enumerate(makers):
            one = os.path.join(d, f"{i}.pdf")
            make(one)
            with pymupdf.open(one) as page:
                doc.insert_pdf(page)
        doc.save(path)


BRAVURA = str(Path(__file__).resolve().parent.parent / "share" / "fonts" / "Bravura.otf")


def make_keyboard_pdf(path):
    """A voice and a keyboard (G0 lib:keyboard): 2 pages, 2 systems a page, 3 staves with their clefs
    (G2; G2 and F4 of the keyboard). The highest note of the keyboard, A5, stands once: in the second system."""
    def clefs(page, tops):
        for i, top in enumerate(tops):
            glyph, line = ("\ue062", 4) if i % 3 == 2 else ("\ue050", 2)       # SMuFL fClef, gClef
            page.insert_text((114, top + (5 - line) * SP), glyph, fontsize=4 * SP, fontname="brav", fontfile=BRAVURA)

    def high_note(page, tops):
        clefs(page, tops)
        x, y = 303, tops[4] - SP                                               # one ledger line above the staff
        page.draw_line((x - 3, y), (x + 10.5, y), width=0.6)
        page.draw_oval(pymupdf.Rect(x, y - 2.6, x + 7.5, y + 2.6), fill=(0, 0, 0))
    _join_pdfs(path, lambda p: make_score_pdf(p, labels=("Alto", "", ""), title="Keyboard Song", extra=high_note),
               lambda p: make_score_pdf(p, labels=(), title="", extra=clefs))


def make_marks_pdf(path):
    """A score for a build of some parts (G0 lib:some-parts): page 1 has a tempo mark over the first two of
    three staves; page 2 has no staff of the Tenor, and after bar 2 a double barline and a new time signature."""
    def tempo(page, tops):
        for t in tops[:2]:
            page.insert_text((112, t - 9), "Allegro", fontsize=7)

    def signature(page, tops):
        for x in (416.5, 420):
            page.draw_line((x, tops[0]), (x, tops[1] + 4 * SP), width=0.8)
        for top in tops:                                                       # SMuFL timeSigCommon
            page.insert_text((424, top + 2 * SP), "\ue08a", fontsize=4 * SP, fontname="brav", fontfile=BRAVURA)
    _join_pdfs(path, lambda p: make_score_pdf(p, systems=1, title="Marks Chorale", extra=tempo),
               lambda p: make_score_pdf(p, systems=1, staves=2, labels=("Alto", "Bass"), title="", lyrics=False,
                                        dot=False, extra=signature, quiet={(0, 0)}, rest_bars={(0, 1): {2}}))


def make_turned_pdf(path):
    """A vector score whose page is stored turned (/Rotate 90) and shows upright (G0 build:turned), with a
    tempo mark, a fingering 0 over bar 2, and the printed bar number 4 of the second system."""
    def extra(page, tops):
        page.insert_text((112, tops[0] - 9), "Allegro", fontsize=7)
        page.insert_text((330, tops[0] - 8), "0", fontsize=7)
        page.insert_text((112, tops[3] - 4), "4", fontsize=9)
    with tempfile.TemporaryDirectory() as d:
        up = os.path.join(d, "up.pdf")
        make_score_pdf(up, extra=extra)
        with pymupdf.open(up) as src, pymupdf.open() as doc:
            page = doc.new_page(width=src[0].rect.height, height=src[0].rect.width)
            page.show_pdf_page(page.rect, src, 0, rotate=90)
            page.set_rotation(90)
            doc.save(path)


def rasterize(src, dst, dpi=200, angle=0.0, curve_px=0):
    """Raster copy of a PDF (scan simulation): grey image, optional
    rotation and vertical sine bend, JPEG-free (PNG) for determinism."""
    s = pymupdf.open(src)
    out = pymupdf.open()
    for p in s:
        pix = p.get_pixmap(dpi=dpi, colorspace=pymupdf.csGRAY)
        g = np.frombuffer(pix.samples, np.uint8).reshape(pix.h, pix.w).copy()
        if angle:
            m = cv2.getRotationMatrix2D((pix.w / 2, pix.h / 2), angle, 1)
            g = cv2.warpAffine(g, m, (pix.w, pix.h), borderValue=255)
        if curve_px:
            h, w = g.shape
            mapx = np.tile(np.arange(w, dtype=np.float32), (h, 1))
            mapy = (np.arange(h, dtype=np.float32)[:, None]
                    + curve_px * np.sin(np.arange(w) / w * np.pi)[None, :]).astype(np.float32)
            g = cv2.remap(g, mapx, mapy, cv2.INTER_LINEAR, borderValue=255)
        ok, png = cv2.imencode(".png", g)
        pg = out.new_page(width=p.rect.width, height=p.rect.height)
        pg.insert_image(pg.rect, stream=png.tobytes())
    out.save(dst)


def flow_line(notes, bars, width=200, key=False, first=False, nums=None):
    """Synthetic one-staff line, sp 10: clef strokes (x 6-25, above and
    below the staff), optional key signature strokes (x 36-56), 8x7 note
    heads at (x, y), barlines at bars (2 px), last barline at the end."""
    img = np.zeros((130, width), bool)
    for k in range(5):
        img[40 + 10 * k, :] = True
    for x0 in (6, 13, 20):                       # clef: thin strokes, tall
        img[28:94, x0:x0 + 3] = True
    if key:
        for x0 in (36, 40, 48, 52):
            img[44:62, x0:x0 + 2] = True
    for x, y in notes:
        img[y:y + 7, x:x + 8] = True
    for b in bars:
        img[40:81, b:b + 2] = True
    return pt.Strip(img, 0, 40, 80, 10.0, np.zeros_like(img), bars_x=list(bars),
                    bar_nums=list(nums or range(1, len(bars) + 1)), ends_at_bar=True,
                    movement=first)


@contextlib.contextmanager
def mock_attr(obj, name, value):
    old = getattr(obj, name)
    setattr(obj, name, value)
    try:
        yield
    finally:
        setattr(obj, name, old)
