#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Nathan Wilkes
"""G0: golden check for partitor builds and CLI behaviour (version 2).

Purpose: prove that a change that must not alter behaviour (scrub, move,
module split, a deployment change) did not alter it. It runs the engine on fixed
inputs and stores what it produces; `check` runs again and reports every
difference.

Usage (use the engine's venv python):
  g0_golden.py record    --engine ENGINE --tests tests/support.py --golden golden.json
  g0_golden.py check     --engine ENGINE --tests tests/support.py --golden golden.json
  g0_golden.py selfcheck --engine ENGINE --tests tests/support.py --golden golden.json
  g0_golden.py pages     --engine ENGINE --tests tests/support.py --golden golden.json
  options: --only a,b      run cases whose name starts with one of these
           --workers N     cases run in parallel (default 4)
           --timings       print the time of each case, slowest first, and the
                           sum against the wall time (to choose --workers)
           --corpus DIR    optional local corpus (see below)
           --fixtures DIR  stored input PDFs (default <golden>-fixtures)
           --diff-dir DIR  where `check` writes images of the changed pages
                           (emptied first; default a new folder for each run,
                           <golden>-diffs/<UTC time>/, so that nothing is overwritten)
ENGINE is a file (run as `python ENGINE ...`) or a command string such as
"python -m partitor" for the later modular layout.

What is recorded, per case
  pdf     every output PDF: page count; per page size and SHA-256 of the grey
          pixels at 100 dpi. PDF file bytes are never hashed (they carry dates).
  text    normalised stdout (and layout.yaml / score.yaml): ANSI codes, dates,
          times, durations, temp paths, version and item ids are replaced.
          `check` leaves out the comment lines ("#" in the first column) of the
          YAML files on both sides: the help text written into them. It says how
          many files differ in those lines only. Data lines are compared whole.
  names   sorted file names of an output folder (the library layout contract).

Case groups
  build:*   `detect` + `build` on synthetic PDFs: sizes, paper, ink, scale,
            page count, dpi, duplex, large print, bar numbers, title page,
            re-flow, a long score (title page, page turns), a raster scan,
            an H-bar in a stretched line (hbar-end, the 0.39.1 justify fix),
            a page stored turned (turned, 1.8.4), and 2 workers (must equal 1 worker: invariant).
  pieces:*  the `pieces` command on a two-piece PDF.
  help:*    `--help` of the program and of every subcommand (CLI surface).
  lib:*     a scripted library session (new, show, set, rebuild, groups,
            partial rebuild, paper, parts, bars, proof, expand, contract,
            analyse, re-flow, repage, list, rename). Steps and prompts are in
            LIB_STEPS. lib:fold: an 18-page score with foldouts=on for one
            part; it must make a real fold-out (invariant). lib:keyboard, lib:cues,
            lib:some-parts (1.8.4): a part on two staves, cues, a build of some parts.
  corpus:*  optional. DIR/corpus.yaml lists PDFs; a missing PDF or manifest is
            skipped; `check` fails for a skipped case that the golden holds:
              items:
                - {name: komm, pdf: komm.pdf, pages: "1-2", build: ["--paper","a4"]}
            `pdf` defaults to <name>.pdf. Other keys of an item are ignored, so the folder of
            real pages (tools/real-pages.py, 0.8.72) is a corpus as it is.

Page images (0.8.71): `record` also stores each page as a grey PNG named by its hash in
<golden>-pages/ (identical pages are stored once). When `check` finds a page whose hash
differs, it writes one image to the diff folder: golden | run | changed pixels in red, and
prints the number of changed pixels and their box. `pages` fills <golden>-pages/ for a golden
that was recorded before (it runs the cases and keeps the pages whose hash is in the golden;
a page that has changed since cannot be kept). The golden file does not change.

Fixtures: built once at `record` (generator output embeds a timestamp) and
stored; `check` reuses them. Golden values depend on pymupdf, OpenCV, numpy,
tesseract and fonts: record and check in the same environment.

Exit code: 0 same, 1 differences or invariant failure, 2 usage or run error.
"""
import argparse
import concurrent.futures as cf
import difflib
import hashlib
import importlib.machinery
import importlib.util
import json
import os
import threading
import re
import shlex
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import pymupdf
import yaml

DPI = 100
DEFAULT_WORKERS = 4      # measured on 8 cores: 2 workers 597 s, 4 workers (slow cases first) 347 s
STEP_TIMEOUT = 1800

# name -> (make_score_pdf kwargs, extra detect args, build options)
SYNTH = {
    "base":         ({}, [], []),
    "four-staves":  ({"systems": 3, "staves": 4, "labels": ("S", "A", "T", "B")}, [], []),
    "curved":       ({"curve": 2.0}, [], []),
    "no-lyrics":    ({"lyrics": False}, [], []),
    "rests":        ({"systems": 2, "quiet": {(1, 1)}}, [], []),
    "no-labels":    ({"labels": ("", "", ""), "title": ""}, [], []),
    "one-system":   ({"systems": 1, "staves": 2, "labels": ("Alto", "Bass"), "title": ""}, [], []),
    "a4":           ({}, [], ["--paper", "a4"]),
    "darker":       ({}, [], ["--ink", "darker"]),
    "scale":        ({}, [], ["--scale", "1.2"]),
    "pages2":       ({"systems": 2}, [], ["--page-count", "2"]),
    "dpi300":       ({}, ["--dpi", "300"], []),
    "duplex":       ({}, [], ["--duplex", "on", "--gutter", "20"]),
    "large-off":    ({}, [], ["--large", "off"]),
    "bars-none":    ({}, [], ["--bar-numbers", "none"]),
    "margins":      ({}, [], ["--margin-top", "30", "--margin-bottom", "25", "--margin-side", "10"]),
    # 0.58.1 (P-575): bars 2 and 3 of the Tenor rest in system 1, bar 1 has notes: the build
    # merges them to an H-bar and stretches the line. Without the 0.39.1 justify fix the blank
    # beside the H-bar takes a share of the space and the Tenor part differs.
    "hbar-end":     ({"systems": 2, "rest_bars": {(0, 1): {1, 2}}}, [], []),
}
# built from the long fixture (14 pages), name -> (detect args, build options, env)
LONG = {
    "long-default": ([], [], {}),
    "long-pages5":  ([], ["--page-count", "5"], {}),
    "long-duplex":  ([], ["--duplex", "on", "--page-count", "5"], {}),
    "long-notitle": ([], ["--duplex", "on", "--page-count", "5", "--title-page", "off"], {}),
    "long-jobs2":   ([], [], {"PARTITOR_JOBS": "2"}),
}
# a score whose second page has fewer staves: the missing part gets rest lines
LIB_STEPS_REDUCED = [
    ("new",        ["new"], "1\n\nReduced Chorale\nJ. H. Schein\n\n\n\n", True),
    ("groups",     ["groups", "1"], "Low=1,3\n\n", False),
    ("rebuild",    ["rebuild", "1"], "\n\n", True),
    ("rebuild-low", ["rebuild", "1", "Low"], "\n\n", True),
    ("show",       ["show", "1"], "", False),
]
# 0.58.1 (P-064): an 18-page score (36 systems, notes only). With foldouts=on the Tenor gets
# 3 pages of music and one fold-out (a real -foldout-sheets.pdf, -foldout-flaps.pdf and
# -assemble.txt); the 14-page long score gets 2 pages and no fold-out.
FOLD_PAGES = 18
LIB_STEPS_FOLD = [
    ("new",        ["new"], "1\n\nFold Chorale\nJ. H. Schein\n\nA,T,B\n\n\n", True),
    ("fold",       ["set", "1", "T:foldouts=on"], "", False),
    ("rebuild",    ["rebuild", "1"], "\n\n", True),
    ("pages",      ["pages", "1", "T"], "", False),
    ("plan",       ["plan", "1", "T"], "", False),
]
# 1.8.4: features that no case had, while the audit of 1.8.2 found 8 wrong outputs in and near them.
# A keyboard part on two staves (staves 2 and 3 joined) with its ambitus, alone and in a group.
LIB_STEPS_KEYBOARD = [
    ("new",        ["new"], "1\n\nKeyboard Song\nJ. H. Schein\n\nA,R,L\n\n\n", False),
    ("parts",      ["parts", "1"], "3+2; 2=Piano\n\n", False),
    ("groups",     ["groups", "1"], "Score=1,2\n\n", False),
    ("rebuild",    ["rebuild", "1"], "\n\n", True),
]
# Cues over the rests of the Tenor: notes with an anchor on their first bar, in a joined rest, and a word;
# then the source of the cue gets another name.
LIB_STEPS_CUES = [
    ("new",        ["new"], "1\n\nCue Chorale\nJ. H. Schein\n\nA,T,B\n\n\n", False),
    ("cue",        ["cue", "1", "1=2-3 anchor=2", '"Bassi"=4', "--parts", "2"], "", False),
    ("rebuild",    ["rebuild", "1", "T"], "\n\n", True),
    ("parts",      ["parts", "1"], "1=Viola\n\n", False),
    ("rebuild2",   ["rebuild", "1", "T"], "\n\n", True),
]
# A build of some parts keeps the tempo mark and the time signature that a build of all parts prints.
LIB_STEPS_SOME = [
    ("new",        ["new"], "1\n\nMarks Chorale\nJ. H. Schein\n\nA,T,B\n\n\n", True),
    ("rebuild",    ["rebuild", "1", "T", "B"], "\n\n", True),        # the tempo mark of T also stands in B
    ("rebuild2",   ["rebuild", "1", "T"], "\n\n", True),             # T has no staff on page 2: the sign comes from there
]
LONG_INVARIANT = ("build:long-jobs2", "build:long-default")     # same output expected
FOLD_INVARIANT = ("lib:fold", "rebuild:pdf:", "-foldout-sheets.pdf")   # case, key prefix, key end

SUBCOMMANDS = ["menu", "new", "list", "show", "rebuild", "repage", "proof", "bars", "parts",
               "groups", "meta", "analyse", "set", "expand", "contract", "reid", "rename",
               "check", "help", "history", "pieces", "detect", "build", "plan", "pages",
               "cues", "cue", "log"]

# (label, args, stdin, snapshot the item folder after this step)
LIB_STEPS = [
    ("new",        ["new"], "1\n\nTest Chorale\nJ. H. Schein\n\nA,T,B\n\n\n", True),
    ("show1",      ["show", "1"], "", False),
    ("set1",       ["set", "1", "A:ambitus=C4-F5", "T:gap=12", "large=off", "title=Other Title"], "", False),
    ("rebuild1",   ["rebuild", "1"], "\n\n", True),
    ("groups",     ["groups", "1"], "Low=2,3\n\n", False),
    ("rebuild2",   ["rebuild", "1"], "\n\n", True),
    ("rebuild-low", ["rebuild", "1", "Low"], "\n\n", True),
    ("paper-a4",   ["set", "1", "paper=a4", "--build"], "\n\n", True),
    ("parts",      ["parts", "1"], "1=Soprano\n\n", False),
    ("rebuild3",   ["rebuild", "1"], "\n\n", True),
    ("bars",       ["bars", "1"], "m 2 3\n\n", False),
    ("proof",      ["proof", "1"], "\n", True),
    ("expand",     ["expand", "1"], "", False),
    ("contract",   ["contract", "1"], "", False),
    ("analyse",    ["analyse", "1", "--yes"], "\n", False),
    ("rebuild4",   ["rebuild", "1"], "\n\n", True),
    ("reflow-gone", ["set", "1", "reflow=on"], "", False),      # 0.39.0: refused, re-flow removed
    ("repage",     ["repage", "1"], "\n\n", True),
    ("list",       ["list"], "", False),
    ("rename",     ["rename", "1"], "\n", True),
    ("show2",      ["show", "1"], "", False),
    ("check",      ["check", "1"], "", False),
    ("help",       ["help", "bars.count"], "", False),
    ("history",    ["history", "1"], "", False),
    # 0.8.46: the keys, the plan, the pages table, fold-outs, turns=rest, cut marks, bold rest bars
    ("set-list",   ["set", "1"], "", False),
    ("plan",       ["plan", "1", "T"], "", False),
    ("pages",      ["pages", "1", "T"], "", False),
    ("fold-rest",  ["set", "1", "T:foldouts=on", "T:turns=rest", "cutline=marks", "rest_bar=bold"], "", False),
    ("rebuild5",   ["rebuild", "1"], "\n\n", True),
    ("pages2",     ["pages", "1", "T"], "", False),
]

# ---------------------------------------------------------------- normalising
ANSI = re.compile(r"\x1b\[[0-9;?]*[A-Za-z]")
ITEM_ID = re.compile(r"\b(?:19|20)\d\d-\d\d-\d{4}\b")
DATE_TIME = re.compile(r"\b(?:19|20)\d\d-\d\d-\d\d(?:[ T]\d\d:\d\d(?::\d\d)?(?: ?[A-Z]{3,4})?)?\b")
DURATION = re.compile(r"\b\d+(?:\.\d+)?\s?(?:ms|s|sec|min)\b")
MEMORY = re.compile(r"\b\d+(?:\.\d+)?\s?(?:MB|MiB|GB|GiB)\b")
VERSION = re.compile(r"(partitor )\d+\.\d+\.\d+\S*")


def norm(text, tmp=None):
    t = ANSI.sub("", text).replace("\r", "")
    if tmp:
        t = t.replace(str(tmp), "<TMP>")
    t = re.sub(r"/tmp/[^\s'\"]*g0-[A-Za-z0-9_]+", "<TMP>", t)
    t = ITEM_ID.sub("<ID>", t)
    t = DATE_TIME.sub("<DATE>", t)
    t = DURATION.sub("<T>", t)
    t = MEMORY.sub("<MEM>", t)
    t = VERSION.sub(r"\1<VERSION>", t)
    # the lines of the stage cache (0.7.0) and the time estimate (0.31.0) are no part of the
    # contract: they differ between computers and runs
    lines = (l.rstrip() for l in t.splitlines()
             if not l.strip().startswith(("analysis cache:", "analysis time:")))
    return "\n".join(lines).strip() + "\n"


def norm_name(name):
    return ITEM_ID.sub("<ID>", name)


def in_cache(rel):
    """True for a file in a cache/ folder (the stage cache, 0.7.0): not an output."""
    return "cache" in rel.split("/")[:-1]


# ------------------------------------------------------------------- hashing
PAGE_STORE = None        # Path: every page that is hashed is also kept there as <hash>.png


def keep_page(digest, pix):
    """Store a page image under its hash (once; written aside and renamed, so two threads
    that write the same page do not meet)."""
    if PAGE_STORE is None:
        return
    f = Path(PAGE_STORE) / f"{digest}.png"
    if f.exists():
        return
    tmp = f.with_name(f"{digest}.{os.getpid()}.{threading.get_ident()}.tmp")
    pix.save(str(tmp), output="png")
    os.replace(tmp, f)


def pdf_hash(path):
    doc = pymupdf.open(path)
    pages = []
    for p in doc:
        pix = p.get_pixmap(dpi=DPI, colorspace=pymupdf.csGRAY, alpha=False)
        digest = hashlib.sha256(pix.samples).hexdigest()
        keep_page(digest, pix)
        pages.append([round(p.rect.width, 1), round(p.rect.height, 1), digest])
    return {"pdf": pages}


def artifacts(folder, prefix="", tmp=None, skip=("source",)):
    """pdf hashes, normalised yaml text (and the assembly steps of a fold-out) and the
    file-name list of a folder."""
    res = {}
    folder = Path(folder)
    names = []
    for f in sorted(p for p in folder.rglob("*") if p.is_file()):
        rel = f.relative_to(folder).as_posix()
        if in_cache(rel):
            continue
        names.append(norm_name(rel))
        if any(s in f.name for s in skip) and f.suffix == ".pdf":
            continue
        if f.suffix == ".pdf":
            res[f"{prefix}pdf:{norm_name(rel)}"] = pdf_hash(f)
        elif f.suffix in (".yaml", ".yml") or f.name.endswith("-assemble.txt"):
            res[f"{prefix}text:{norm_name(rel)}"] = {"text": norm(f.read_text(), tmp)}
    res[f"{prefix}names"] = {"names": sorted(names)}
    return res


# ------------------------------------------------------------------- running
def load_tests(path):
    ld = importlib.machinery.SourceFileLoader("g0_tests", str(path))
    sp = importlib.util.spec_from_loader("g0_tests", ld)
    m = importlib.util.module_from_spec(sp)
    sys.modules["g0_tests"] = m
    sys.path.insert(0, str(Path(path).parent))
    ld.exec_module(m)
    return m


def base_env(extra=None, share=None):
    env = dict(os.environ)
    if os.geteuid() == 0:
        env["PARTITOR_ALLOW_ROOT"] = "1"          # tests only (engine refuses root)
    env.update({"PARTITOR_JOBS": "1", "PARTITOR_COLOR": "0", "PYTHONUNBUFFERED": "1",
                "COLUMNS": "100", "LC_ALL": "C.UTF-8", "TZ": "UTC"})
    # Both names: PARTITOR_SHARE is what engines before 0.4.0 read. A run against
    # an old engine must never reach a real library; without a share, point both
    # at a folder that does not exist.
    lib = str(share) if share else "/nonexistent-g0-library"
    env["PARTITOR_LIBRARY"] = lib
    env["PARTITOR_SHARE"] = lib
    env.update(extra or {})
    return env


def run(engine_cmd, args, cwd, env, stdin=""):
    r = subprocess.run(engine_cmd + args, cwd=cwd, env=env, input=stdin,
                       capture_output=True, text=True, timeout=STEP_TIMEOUT)
    return r.returncode, r.stdout + r.stderr


def case_build(engine_cmd, pdf, detect_args=(), build_opts=(), env_extra=None, pages=None):
    with tempfile.TemporaryDirectory(prefix="g0-") as td:
        td = Path(td)
        shutil.copy(pdf, td / Path(pdf).name)          # relative path: layout.yaml
        name = Path(pdf).name                          # records `source:` verbatim
        env = base_env(env_extra)
        pg = ["--pages", pages] if pages else []
        rc, out = run(engine_cmd, ["detect", name, "--out", "out", *pg, *detect_args], td, env)
        if rc != 0:
            return {"error": f"detect exit {rc}: {norm(out, td)[-300:]}"}
        rc, out = run(engine_cmd, ["build", name, "--out", "out", *pg, *build_opts], td, env)
        if rc != 0:
            return {"error": f"build exit {rc}: {norm(out, td)[-300:]}"}
        res = artifacts(td / "out", tmp=td, skip=())
        res["text:build-stdout"] = {"text": norm(out, td)}
        return {"artifacts": res}


def case_pieces(engine_cmd, pdf):
    with tempfile.TemporaryDirectory(prefix="g0-") as td:
        td = Path(td)
        shutil.copy(pdf, td / Path(pdf).name)
        rc, out = run(engine_cmd, ["pieces", Path(pdf).name], td, base_env())
        return {"artifacts": {"text:pieces": {"text": f"exit {rc}\n" + norm(out, td)}}}


def case_help(engine_cmd, sub):
    with tempfile.TemporaryDirectory(prefix="g0-") as td:
        rc, out = run(engine_cmd, ([sub] if sub else []) + ["--help"], td, base_env())
        out = re.sub(r"usage: \S+", "usage: PROG", out)
        out = re.sub(r"\n\S*partitor\S* ", "\nPROG ", out)
        return {"artifacts": {"text:help": {"text": f"exit {rc}\n" + norm(out, td)}}}


def case_lib(engine_cmd, fixture, steps=None):
    with tempfile.TemporaryDirectory(prefix="g0-") as td:
        td = Path(td)
        share = td / "share"
        for d in ("inbox", "library"):
            (share / d).mkdir(parents=True)
        shutil.copy(fixture, share / "inbox" / "chorale.pdf")
        env = base_env(share=share)
        res = {}
        for label, args, stdin, snap in (steps or LIB_STEPS):
            rc, out = run(engine_cmd, args, td, env, stdin)
            res[f"{label}:text:stdout"] = {"text": f"exit {rc}\n" + norm(out, td)}
            items = sorted((share / "library").glob("*"))
            if snap and items:
                res.update(artifacts(items[-1], prefix=f"{label}:", tmp=td))
            elif items:
                res[f"{label}:names"] = {"names": sorted(
                    norm_name(p.relative_to(items[-1]).as_posix())
                    for p in items[-1].rglob("*")
                    if p.is_file() and not in_cache(p.relative_to(items[-1]).as_posix()))}
        res["share-names"] = {"names": sorted(norm_name(p.relative_to(share).as_posix())
                                              for p in share.rglob("*") if p.is_file()
                                              and not in_cache(p.relative_to(share).as_posix())
                                              and "/library/" in "/" + p.relative_to(share).as_posix())}
        return {"artifacts": res}


# ------------------------------------------------------------------ fixtures
def make_fixtures(tests, fx):
    fx.mkdir(parents=True, exist_ok=True)
    made = []

    def need(name):
        p = fx / name
        if p.exists():
            return None
        made.append(name)
        return p
    for name, (kw, _d, _b) in SYNTH.items():
        p = need(f"{name}.pdf")
        if p:
            tests.make_score_pdf(str(p), **kw)
    p = need("long.pdf")
    if p:
        tmp = fx / "_page.pdf"
        out = pymupdf.open()
        for k in range(14):
            tests.make_score_pdf(str(tmp), systems=2, title="Long Chorale" if k == 0 else "")
            out.insert_pdf(pymupdf.open(tmp))
        out.save(p)
        tmp.unlink()
    p = need("scan.pdf")
    if p:
        src = fx / "_scan_src.pdf"
        tests.make_score_pdf(str(src))
        tests.rasterize(str(src), str(p), dpi=200, angle=0.8, curve_px=9)
        src.unlink()
    p = need("reduced.pdf")
    if p:
        out = pymupdf.open()
        tmp = fx / "_page.pdf"
        tests.make_score_pdf(str(tmp), systems=1, title="Reduced Chorale")
        out.insert_pdf(pymupdf.open(tmp))
        tests.make_score_pdf(str(tmp), systems=2, staves=2, labels=("Alto", "Bass"), title="")
        out.insert_pdf(pymupdf.open(tmp))
        out.save(p)
        tmp.unlink()
    p = need("fold.pdf")
    if p:
        tmp = fx / "_page.pdf"
        out = pymupdf.open()
        for k in range(FOLD_PAGES):
            tests.make_score_pdf(str(tmp), systems=2, title="Fold Chorale" if k == 0 else "")
            out.insert_pdf(pymupdf.open(tmp))
        out.save(p)
        tmp.unlink()
    for name, make in (("keyboard", "make_keyboard_pdf"), ("marks", "make_marks_pdf"), ("turned", "make_turned_pdf")):
        p = need(f"{name}.pdf")
        if p:
            getattr(tests, make)(str(p))
    p = need("cues.pdf")
    if p:
        tests.make_score_pdf(str(p), title="Cue Chorale", quiet={(0, 1)}, rest_bars={(1, 1): {0}})
    p = need("multi.pdf")
    if p:
        out = pymupdf.open()
        tmp = fx / "_page.pdf"
        for t in ("First Chorale", "Second Chorale"):
            tests.make_score_pdf(str(tmp), title=t)
            out.insert_pdf(pymupdf.open(tmp))
        out.save(p)
        tmp.unlink()
    return made


# ------------------------------------------------------------------- driver
def build_cases(args, fx, engine_cmd):
    """-> list of (name, callable)."""
    cases = []
    for name, (_kw, dargs, bopts) in SYNTH.items():
        cases.append((f"build:{name}", lambda n=name, d=dargs, b=bopts:
                      case_build(engine_cmd, fx / f"{n}.pdf", d, b)))
    for name, (dargs, bopts, env) in LONG.items():
        cases.append((f"build:{name}", lambda d=dargs, b=bopts, e=env:
                      case_build(engine_cmd, fx / "long.pdf", d, b, e)))
    cases.append(("build:scan", lambda: case_build(engine_cmd, fx / "scan.pdf")))
    cases.append(("build:scan-a4", lambda: case_build(engine_cmd, fx / "scan.pdf", (), ["--paper", "a4"])))
    cases.append(("build:pages-range", lambda: case_build(engine_cmd, fx / "long.pdf", (), (), None, "2-5")))
    cases.append(("pieces:multi", lambda: case_pieces(engine_cmd, fx / "multi.pdf")))
    for sub in [""] + SUBCOMMANDS:
        cases.append((f"help:{sub or 'main'}", lambda s=sub: case_help(engine_cmd, s)))
    cases.append(("build:reduced", lambda: case_build(engine_cmd, fx / "reduced.pdf")))
    cases.append(("lib:session", lambda: case_lib(engine_cmd, fx / "base.pdf")))
    cases.append(("lib:reduced", lambda: case_lib(engine_cmd, fx / "reduced.pdf", LIB_STEPS_REDUCED)))
    cases.append(("lib:fold", lambda: case_lib(engine_cmd, fx / "fold.pdf", LIB_STEPS_FOLD)))
    cases.append(("build:turned", lambda: case_build(engine_cmd, fx / "turned.pdf")))
    cases.append(("lib:keyboard", lambda: case_lib(engine_cmd, fx / "keyboard.pdf", LIB_STEPS_KEYBOARD)))
    cases.append(("lib:cues", lambda: case_lib(engine_cmd, fx / "cues.pdf", LIB_STEPS_CUES)))
    cases.append(("lib:some-parts", lambda: case_lib(engine_cmd, fx / "marks.pdf", LIB_STEPS_SOME)))
    if args.corpus:
        man = Path(args.corpus) / "corpus.yaml"
        if man.is_file():
            for it in (yaml.safe_load(man.read_text()) or {}).get("items", []):
                pdf = Path(args.corpus) / it.get("pdf", f"{it['name']}.pdf")
                if pdf.is_file():
                    cases.append((f"corpus:{it['name']}", lambda p=pdf, i=it:
                                  case_build(engine_cmd, p, (), i.get("build", []), None, i.get("pages"))))
                else:
                    cases.append((f"corpus:{it['name']}", lambda: {"skipped": "pdf not present"}))
        else:
            print("g0: no corpus.yaml in corpus dir: corpus cases skipped", file=sys.stderr)
    if args.only:
        keys = args.only.split(",")
        cases = [c for c in cases if any(c[0].startswith(k) for k in keys)]
    return cases


# Prefixes of the slow cases (measured with --timings: a long score builds in 100 to 250 s,
# the library session in about 60 s, the rest in under 40 s). They start first, so that the
# slowest case does not start at the end and set the wall time.
SLOW_FIRST = ("build:long", "lib:")


def order_cases(cases):
    """Cases with a slow prefix first; the order inside each group stays as it was.
    The order does not change a result: every case runs in its own folder."""
    return sorted(cases, key=lambda c: not c[0].startswith(SLOW_FIRST))


def timed(name, fn, sink):
    """Run fn; store the seconds in sink[name] (also when fn raises)."""
    t0 = time.monotonic()
    try:
        return fn()
    finally:
        sink[name] = time.monotonic() - t0


def format_timings(times, wall):
    """Lines of the timing table: slowest case first, then the sum and the wall time.
    sum / wall is the mean number of cases that ran at once."""
    lines = [f"{sec:8.1f} s  {name}" for name, sec in sorted(times.items(), key=lambda kv: (-kv[1], kv[0]))]
    total = sum(times.values())
    ratio = total / wall if wall > 0 else 0.0
    lines.append(f"{total:8.1f} s  sum of {len(times)} cases; wall {wall:.1f} s; {ratio:.1f} at once")
    return lines


def run_all(args, times=None):
    tests = load_tests(args.tests)
    engine_cmd = shlex.split(args.engine)
    if len(engine_cmd) == 1:                      # a file: run with this python
        engine_cmd = [sys.executable, str(Path(engine_cmd[0]).resolve())]
    fx = Path(args.fixtures or (Path(args.golden).with_suffix("").as_posix() + "-fixtures"))
    if args.mode == "record" or not fx.exists():
        if args.mode != "record":
            raise SystemExit(f"g0: fixtures missing: {fx} (run record first)")
        make_fixtures(tests, fx)
    cases = build_cases(args, fx, engine_cmd)
    results = {}
    sink = times if times is not None else {}
    with cf.ThreadPoolExecutor(max_workers=args.workers) as ex:
        futs = {ex.submit(timed, name, fn, sink): name for name, fn in order_cases(cases)}
        for f in cf.as_completed(futs):
            name = futs[f]
            try:
                results[name] = f.result()
            except Exception as e:                # noqa: BLE001
                results[name] = {"error": f"runner: {e}"}
    out = {"version": 2, "dpi": DPI, "cases": dict(sorted(results.items()))}
    out["invariants"] = check_invariants(out)
    return out


def check_invariants(res):
    bad = []
    a, b = (res["cases"].get(k) for k in LONG_INVARIANT)
    if a and b and "artifacts" in a and "artifacts" in b:
        for k in sorted(set(a["artifacts"]) | set(b["artifacts"])):
            if k.startswith("text:build-stdout"):
                continue
            if a["artifacts"].get(k) != b["artifacts"].get(k):
                bad.append(f"{LONG_INVARIANT[0]} differs from {LONG_INVARIANT[1]}: {k}")
    name, start, end = FOLD_INVARIANT
    c = res["cases"].get(name)
    if c and "artifacts" in c and not any(k.startswith(start) and k.endswith(end) for k in c["artifacts"]):
        bad.append(f"{name} makes no fold-out: no {start}...{end} after the rebuild")
    return bad


# ---------------------------------------------------------------- comparing
def describe(k, x, y):
    if x is None or y is None:
        return f"{k}: {'new' if x is None else 'missing'}"
    if "pdf" in x and "pdf" in y:
        if len(x["pdf"]) != len(y["pdf"]):
            return f"{k}: page count {len(x['pdf'])} -> {len(y['pdf'])}"
        bad = [i + 1 for i, (p, q) in enumerate(zip(x["pdf"], y["pdf"])) if p != q]
        return f"{k}: pages differ {bad}"
    if "names" in x and "names" in y:
        a, b = set(x["names"]), set(y["names"])
        return f"{k}: names: +{sorted(b - a)[:6]} -{sorted(a - b)[:6]}"
    if "text" in x and "text" in y:
        d = list(difflib.unified_diff(x["text"].splitlines(), y["text"].splitlines(),
                                      "golden", "run", lineterm="", n=0))
        return f"{k}: text differs\n" + "\n".join("      " + l for l in d[2:12])
    return f"{k}: changed"


# the stamp of score.yaml and layout.yaml (0.38.0): format, the version that wrote the file and
# the version of its analysis. It changes at each release, and goldens recorded before it lack
# it; the unit tests check it (tests/test_record.py).
STAMP_LINE = re.compile(r"^(format|written_by|analysed_by): ")


def comparable(name, art):
    """comparable -> the artifact as compared. In layout.yaml and score.yaml the comment
    lines (a "#" in the first column) and the stamp lines (STAMP_LINE) are left out: the
    comments are the help text that the program writes into the file. A change there is no change of the layout; the data lines and
    every other artifact are compared whole. Done at compare time, for the golden and the
    run, so goldens keep the full text."""
    if art and "text" in art and name.endswith(".yaml"):
        return {**art, "text": "".join(l for l in art["text"].splitlines(True)
                                       if not l.startswith("#") and not STAMP_LINE.match(l))}
    return art


def comment_only(old, new):
    """comment_only -> ["case: artifact"] that differ in YAML comment lines alone."""
    out = []
    for k in sorted(set(old["cases"]) & set(new["cases"])):
        a, b = (c["cases"][k].get("artifacts") or {} for c in (old, new))
        out += [f"{k}: {f}" for f in sorted(set(a) & set(b))
                if a[f] != b[f] and comparable(f, a[f]) == comparable(f, b[f])]
    return out


def compare(old, new):
    diffs = []
    for k in sorted(set(old["cases"]) | set(new["cases"])):
        a, b = old["cases"].get(k), new["cases"].get(k)
        if a is None or b is None:
            diffs.append(f"{k}: case {'not in golden' if a is None else 'not run'}")
            continue
        if "skipped" in b and "skipped" not in a:      # nothing was checked: never a silent pass
            diffs.append(f"{k}: not checked ({b['skipped']}), but the golden has it")
            continue
        if "skipped" in a:
            continue
        if "error" in a or "error" in b:
            if a != b:
                diffs.append(f"{k}: error state differs: {a.get('error')} / {b.get('error')}")
            continue
        for f in sorted(set(a["artifacts"]) | set(b["artifacts"])):
            x, y = (comparable(f, c["artifacts"].get(f)) for c in (a, b))
            if x != y:
                diffs.append(f"{k}: " + describe(f, x, y))
    return diffs


# -------------------------------------------------------------- page images
def page_changes(old, new):
    """Pages whose hash differs, in cases and files that both runs have with the same page
    count: a list of (case, file, page number from 1, old hash, new hash)."""
    out = []
    for k in sorted(set(old["cases"]) & set(new["cases"])):
        a, b = old["cases"][k], new["cases"][k]
        if "artifacts" not in a or "artifacts" not in b:
            continue
        for f in sorted(set(a["artifacts"]) & set(b["artifacts"])):
            x, y = a["artifacts"][f], b["artifacts"][f]
            if "pdf" in x and "pdf" in y and len(x["pdf"]) == len(y["pdf"]):
                for i, (p, q) in enumerate(zip(x["pdf"], y["pdf"])):
                    if p[2] != q[2]:
                        out.append((k, f, i + 1, p[2], q[2]))
    return out


def _load_grey(path):
    import numpy as np
    pix = pymupdf.Pixmap(str(path))
    return np.frombuffer(pix.samples, dtype=np.uint8).reshape(pix.height, pix.width, pix.n)[:, :, 0]


def diff_image(old_png, new_png, out_png):
    """Write golden | run | changed pixels in red. Returns a one-line description."""
    import numpy as np
    a, b = _load_grey(old_png), _load_grey(new_png)
    gap = np.full((max(a.shape[0], b.shape[0]), 4, 3), 128, dtype=np.uint8)

    def rgb(g, h):
        out = np.full((h, g.shape[1], 3), 255, dtype=np.uint8)
        out[:g.shape[0]] = g[:, :, None]
        return out
    h = max(a.shape[0], b.shape[0])
    if a.shape == b.shape:
        mask = a != b
        over = rgb(b, h)
        over[mask] = (255, 0, 0)
        ys, xs = np.nonzero(mask)
        info = (f"{int(mask.sum())} px differ, box x {int(xs.min())}-{int(xs.max())}, "
                f"y {int(ys.min())}-{int(ys.max())}")
        panels = [rgb(a, h), gap, rgb(b, h), gap, over]
    else:
        info = f"size {a.shape[1]}x{a.shape[0]} -> {b.shape[1]}x{b.shape[0]}"
        panels = [rgb(a, h), gap, rgb(b, h)]
    img = np.concatenate(panels, axis=1)
    pymupdf.Pixmap(pymupdf.csRGB, img.shape[1], img.shape[0], img.tobytes(), False).save(str(out_png))
    return info


def diff_dir(arg: str | None, stem: str, now: float | None = None) -> Path:
    """The folder for the images of this check. arg (--diff-dir): that folder, emptied first.
    Else a new folder <stem>-diffs/<UTC time>/: the images of an earlier run stay."""
    if arg:
        out = Path(arg)
        if out.is_dir():
            shutil.rmtree(out)
        return out
    base = Path(stem + "-diffs") / time.strftime("%Y%m%d-%H%M%S", time.gmtime(now))
    out, n = base, 1
    while out.exists():
        n += 1
        out = base.with_name(f"{base.name}-{n}")
    return out


def write_diff_images(changes, ref_store, run_store, out_dir):
    """One image per changed page. -> (lines to print, number of images)."""
    lines, n = [], 0
    out_dir = Path(out_dir)
    for k, f, page, h_old, h_new in changes:
        a, b = Path(ref_store) / f"{h_old}.png", Path(run_store) / f"{h_new}.png"
        label = f"{k} {f} page {page}"
        if not a.is_file() or not b.is_file():
            lines.append(f"{label}: no image ({'golden' if not a.is_file() else 'run'} page not stored)")
            continue
        out_dir.mkdir(parents=True, exist_ok=True)
        name = re.sub(r"[^A-Za-z0-9._-]+", "_", f"{k}-{f}-p{page}") + ".png"
        lines.append(f"{label}: {diff_image(a, b, out_dir / name)} -> {name}")
        n += 1
    return lines, n


def prune_store(store, golden):
    """Remove stored pages whose hash is not in the golden. -> (kept, golden pages not stored)."""
    want = {pg[2] for c in golden["cases"].values() for v in c.get("artifacts", {}).values()
            if "pdf" in v for pg in v["pdf"]}
    have = {f.stem for f in Path(store).glob("*.png")}
    for h in have - want:
        (Path(store) / f"{h}.png").unlink()
    return len(have & want), len(want - have)


def main():
    global PAGE_STORE
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("mode", choices=["record", "check", "selfcheck", "pages"])
    ap.add_argument("--engine", required=True)
    ap.add_argument("--tests", default="tests/support.py")
    ap.add_argument("--corpus")
    ap.add_argument("--golden", default="golden.json")
    ap.add_argument("--fixtures")
    ap.add_argument("--only")
    ap.add_argument("--workers", type=int, default=DEFAULT_WORKERS)
    ap.add_argument("--timings", action="store_true")
    ap.add_argument("--diff-dir")
    a = ap.parse_args()
    mode = a.mode
    stem = Path(a.golden).with_suffix("").as_posix()
    ref_store, run_store = Path(stem + "-pages"), None
    try:
        if mode == "selfcheck":
            a.mode = "record"
            r1 = run_all(a)
            a.mode = "check"
            r2 = run_all(a)
            d = compare(r1, r2) + r1["invariants"]
            print("selfcheck:", "deterministic" if not d else "NOT deterministic")
            for x in d:
                print("  ", x)
            return 1 if d else 0
        if mode in ("record", "pages"):
            ref_store.mkdir(parents=True, exist_ok=True)
            PAGE_STORE = ref_store
        elif ref_store.is_dir():
            run_store = Path(tempfile.mkdtemp(prefix="g0-run-"))
            PAGE_STORE = run_store
        a.mode = "record" if mode == "record" else "check"   # `pages` needs the fixtures, as check
        times = {}
        t0 = time.monotonic()
        res = run_all(a, times)
        if a.timings:
            print("\n".join(format_timings(times, time.monotonic() - t0)))
        errs = [k for k, c in res["cases"].items() if "error" in c]
        if mode == "record":
            Path(a.golden).write_text(json.dumps(res, indent=1, sort_keys=True))
            n = sum(1 for c in res["cases"].values() if "artifacts" in c)
            print(f"recorded {n} cases to {a.golden}; errors: {errs or 'none'}; "
                  f"invariants: {res['invariants'] or 'ok'}; page images: {len(list(ref_store.glob('*.png')))}")
            return 1 if res["invariants"] else 0
        old = json.loads(Path(a.golden).read_text())
        if a.only:
            old["cases"] = {k: v for k, v in old["cases"].items()
                            if any(k.startswith(p) for p in a.only.split(","))}
        if mode == "pages":
            kept, missing = prune_store(ref_store, old)
            print(f"pages: {kept} page images kept in {ref_store}; {missing} golden pages not stored"
                  + (" (the run differs from the golden there)" if missing else ""))
            return 1 if missing else 0
        d = compare(old, res) + res["invariants"]
        n = len(comment_only(old, res))
        if n:                                       # said, so that it is never silent
            print(f"g0: {n} YAML file(s) differ in comment lines only (not counted)")
        print(f"g0 check: {len(res['cases'])} cases, {len(d)} difference(s)")
        for x in d:
            print("  ", x)
        if d and run_store is None:
            print(f"g0: no page images for this golden: run `pages` once to get them ({ref_store})")
        elif d:
            out = diff_dir(a.diff_dir, stem)
            lines, n = write_diff_images(page_changes(old, res), ref_store, run_store, out)
            for x in lines:
                print("  ", x)
            if n:
                print(f"g0: {n} diff image(s) in {out}")
        return 1 if d else 0
    except SystemExit:
        raise
    except Exception as e:                        # noqa: BLE001
        print(f"g0: error: {e}", file=sys.stderr)
        return 2
    finally:
        PAGE_STORE = None
        if run_store:
            shutil.rmtree(run_store, ignore_errors=True)


if __name__ == "__main__":
    sys.exit(main())
