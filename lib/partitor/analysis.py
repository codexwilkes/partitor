# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Nathan Wilkes
"""Page loop and preview: analyse_one, iter_pages, preview_page."""
from __future__ import annotations

import argparse
import html
import re
import time
from pathlib import Path

import cv2
import numpy as np
import pymupdf
import yaml

from .bars import MARK_BAR_SP, edit_barlines, edit_said
from .config import (D_BARNUM, D_EDGE, D_NOISE, D_NOMUSIC, LAYOUT_DEFAULTS, NOISE_WARN_FRAC, OWN_HEADER_BASE,
                     sha256)
from . import config, record
from .console import _fail, _ok, _progress, _progress_end, _skip, _warn, event
from .model import PageResult, Staff
from .stagecache import StageCache
from . import ownership


# =============================================================================
# Score analysis (page by page)
# =============================================================================
def parse_pages(spec: str | None, count: int) -> list[int]:
    """parse_pages 'A-B' | 'A' | 'all' | None -> zero-based page list."""
    if not spec or spec.strip().lower() == "all":       # the `new` prompt says "Enter = all"
        return list(range(count))
    m = re.fullmatch(r"\s*(\d+)\s*(?:-\s*(\d+))?\s*", spec)
    if not m:
        raise ValueError(f"bad page range: {spec}")
    a = int(m.group(1))
    b = int(m.group(2) or a)
    if not (1 <= a <= b <= count):
        raise ValueError(f"page range {spec} outside 1-{count}")
    return list(range(a - 1, b))


JOIN_RE = re.compile(r"p(\d+):(\d+)")


def parse_joins(items: "list[str] | None", cuts: "list[str] | None" = None) -> dict[int, tuple[int, ...]]:
    """parse_joins -> {zero-based page: signed staff numbers} from the layout keys
    `system_joins` (strings 'p5:4' = no system break after staff 4 of page
    5, staves counted from the top from 1) and `system_cuts` (the same form: a system
    ends after staff 4). A join is a positive number, a cut a negative one (vision.split_marks
    reads them); both are part of the cache key. A bad string is skipped. A place that is in
    both lists (a record that was edited by hand) counts as a join."""
    out: dict[int, set[int]] = {}
    for sign, lst in ((1, items), (-1, cuts)):
        for t in lst or []:
            m = JOIN_RE.fullmatch(str(t).strip())
            if m and int(m.group(1)) >= 1 and int(m.group(2)) >= 1:
                out.setdefault(int(m.group(1)) - 1, set()).add(sign * int(m.group(2)))
    for v in out.values():
        v -= {-k for k in v if k > 0}              # a join and a cut of one place: the join stays
    return {p: tuple(sorted(v)) for p, v in out.items() if v}


def analyse_one(doc: "pymupdf.Document", pno: int, dpi: int, nsys: int, ocr: bool = True,
                bar_edits: dict | None = None,
                cache: StageCache | None = None,
                joins: "dict[int, tuple[int, ...]] | None" = None) -> tuple[PageResult, list[dict]]:
    """analyse_one -> (PageResult, system records) of one page.

    nsys: the number of systems on the pages before (only a base for the
    global system index; nothing reads it across pages, so a worker that
    analyses a page alone passes 0 (detect with workers and build do). The
    index is only a key inside one page (barlines, repeats, system window,
    owner code OWN_HEADER_BASE + index); the records and ids use the place of
    the system on its page (p3.s2). bar_edits ({system id: [edit]},
    bar_edits_by_system): the operator's corrections are applied to the
    barlines of those systems (build). cache: the stage cache of the item (DESIGN.md
    §12.4); the result of analyse_page is read from it or stored in it, before
    bar_edits are applied. joins ({page: staff numbers}, parse_joins): the
    operator's system joins (positive) and cuts (negative); they are part of the cache key."""
    jn = (joins or {}).get(pno, ())
    res = cache.get(pno, nsys, jn) if cache is not None else None
    if res is None:
        t0 = time.monotonic()
        res = ownership.analyse_page_mixed(doc[pno], pno, dpi, nsys, ocr=ocr, joins=jn)
        if cache is not None:
            cache.put(pno, nsys, res, jn, seconds=time.monotonic() - t0)
    for j, grp in enumerate(res.systems):
        eds = (bar_edits or {}).get(f"p{pno + 1}.s{j + 1}")
        if not eds:
            continue
        sy = grp[0].system
        bl, rp, mn, nt = edit_barlines(eds, res.barlines.get(sy, []),
                                       min(s.x0 for s in grp),
                                       res.repeats.get(sy), res.mensur.get(sy),
                                       max(s.x1 for s in grp))
        res.barlines[sy] = bl
        if sy in res.repeats:
            res.repeats[sy] = [tuple(r) for r in rp]
        if sy in res.mensur:
            res.mensur[sy] = mn
        for t in nt:
            if not edit_said(t):                 # the layout step of a build may have said it
                _warn(f"bars:  {t}")
    recs = []
    titled = ownership.header_titles(res)        # a title above a system low on the page
    for j, grp in enumerate(res.systems):
        recs.append({"id": f"p{pno + 1}.s{j + 1}", "page": pno,
                     "staves": [s.idx for s in grp],
                     "labels": [s.label for s in grp],
                     "clefs": [s.clef for s in grp],
                     "braces": [s.brace for s in grp],
                     "steps": [list(s.steps) if s.steps else None for s in grp],
                     "ext": [[[list(p) for p in s.ext[0]], [list(p) for p in s.ext[1]]] if s.ext else None
                             for s in grp],
                     "ledger": [sum(int(s.ledger[0]) for s in grp), sum(int(s.ledger[1]) for s in grp)],
                     "ending": [bool(s.ending) for s in grp],
                     "nbars": len(res.barlines.get(grp[0].system, [])),
                     "anchors": [(sum(1 for b in res.barlines.get(grp[0].system, []) if b < x), n, st)
                                 for x, n, st in res.anchors.get(grp[0].system, [])],
                     "restart": grp[0].system in res.restart,
                     "title_above": grp[0].system in titled,
                     "tempo": mark_records(res, grp),
                     "finals": end_indices(res, grp, "final"),
                     "doubles": end_indices(res, grp, "double"),
                     "head_rows": [list(r) for r in res.head_rows] if j == 0 else [],
                     "head_frame": (res.shape[1], res.shape[0], res.sp,
                                    min(s.top for s in grp)) if j == 0 else None,
                     "widths": bar_widths(res, grp),
                     "tail": bar_tail(res, grp),
                     "maybe": bar_places(res, grp),
                     "geom": {"h": int(res.shape[0]),
                              "staves": [[int(st.x0), int(st.top), int(st.bottom)]
                                         for st in grp]},
                     "repeats": [list(r) for r in res.repeats.get(grp[0].system, [])],
                     "weak": [i for i, x in enumerate(res.barlines.get(grp[0].system, [])[:-1])
                              if x in res.weak.get(grp[0].system, [])]})
    return res, recs


def iter_pages(pdf: Path, dpi: int, pages: list[int], ocr: bool = True,
               bar_edits: dict | None = None, cache: StageCache | None = None,
               joins: "dict[int, tuple[int, ...]] | None" = None):
    """iter_pages -> yields (PageResult, system records of that page).

    One page at a time, in this process: the caller uses the owner image,
    then drops it. Callers: `pieces` (200 dpi, no OCR) and `detect` with one
    job. `detect` with more jobs and `build` use analyse_one in workers.
    With a cache the base is 0, as in the workers, so that detect and build
    share the entries (the base is only a key inside one page)."""
    doc = pymupdf.open(pdf)
    nsys = 0
    for k, pno in enumerate(pages):
        _progress(f"page {pno + 1} ({k + 1}/{len(pages)}): analysing")
        event("analysis", page=pno + 1, step=k + 1, steps=len(pages),
              saved=bool(cache is not None and cache.present([pno], 0, joins)))
        res, recs = analyse_one(doc, pno, dpi, 0 if cache is not None else nsys, ocr=ocr,
                                bar_edits=bar_edits, cache=cache, joins=joins)
        nsys += len(res.systems)
        _progress_end()
        yield res, recs


def bar_widths(res: PageResult, grp: list[Staff]) -> list[float]:
    """bar_widths -> width of each bar of a system in staff spaces, from the
    system start (clef, key and time signature included in bar 1) to each
    barline. One value per counted bar."""
    edges = [min(s.x0 for s in grp)] + res.barlines.get(grp[0].system, [])
    return [round((b - a) / res.sp, 2) for a, b in zip(edges, edges[1:])]


def mark_records(res: PageResult, grp: list[Staff]) -> list[dict]:
    """mark_records -> the tempo marks of a system for its record: x, text, ink box (analysis
    px) and the index (from 0) of the bar it stands over."""
    bl = res.barlines.get(grp[0].system, [])
    out = []
    for n, (x0, y0, x1, y1, text) in enumerate(res.tempo.get(grp[0].system, [])):
        rec = {"x": int(x0), "text": text, "box": [int(x0), int(y0), int(x1), int(y1)],
               "bar": sum(1 for b in bl if b < x0 + MARK_BAR_SP * res.sp)}
        own = res.tempo_own.get(grp[0].system, [])
        if n < len(own) and own[n]:
            rec["own"] = list(own[n])
        out.append(rec)
    return out


def end_indices(res: PageResult, grp: list[Staff], kind: str) -> list[int]:
    """end_indices -> the indices (from 0) of the bars of a system that end in a barline of
    this kind ("final", "double"); a barline that the operator removed is not one."""
    bl = res.barlines.get(grp[0].system, [])
    return [i for i, b in enumerate(bl)
            if any(k == kind and abs(b - x) <= res.sp for x, k in res.ends.get(grp[0].system, []))]


def bar_tail(res: PageResult, grp: list[Staff]) -> float:
    """bar_tail -> width in staff spaces from the last barline of a system to
    the end of its staves (0 without a barline)."""
    bl = res.barlines.get(grp[0].system, [])
    return round(max(0, max(s.x1 for s in grp) - bl[-1]) / res.sp, 2) if bl else 0.0


def bar_places(res: PageResult, grp: list[Staff]) -> list[list[int]]:
    """bar_places -> [bar, percent of its width] of each possible barline, as
    an `a` bar edit takes it. The bar after the last barline (bars + 1) runs
    to the end of the staves."""
    bl = res.barlines.get(grp[0].system, [])
    edges = [min(s.x0 for s in grp)] + bl + [max(s.x1 for s in grp)]
    out = []
    for x in res.maybe.get(grp[0].system, []):
        n = sum(1 for b in bl if b < x) + 1
        left, right = edges[n - 1], edges[n]
        if right > left:
            pct = int(round(100.0 * (x - left) / (right - left)))
            if 5 <= pct <= 95:
                out.append([n, pct])
    return out


def check_page(res: PageResult) -> None:
    """Gate and summary line for one page (prints results)."""
    pid = f"page {res.page + 1}"
    for g in res.gate:
        _fail(f"gate: {pid}  ({g})")
    if not res.music:
        if not res.gate:
            _skip(f"{pid}: no music")
        return
    noise = res.discard.get(D_NOISE, 0)
    if res.ink_px and noise > NOISE_WARN_FRAC * res.ink_px:
        _warn(f"noise: {pid}  ({noise} px removed, "
              f"{100.0 * noise / res.ink_px:.1f}% of ink)")
    disc = sum(v for k, v in res.discard.items() if k != D_NOMUSIC)
    odd = bool(res.review) or abs(res.skew) >= 0.1 or res.dewarp >= 1
    _ok(f"{pid}:  {len(res.staves)} staves  {len(res.systems)} systems"
        + (f"  sp={res.sp:.1f}px  skew={res.skew:+.1f}°  dewarp={res.dewarp:.0f}px  "
           f"discard={disc}px  review={len(res.review)}" if odd else ""))


# =============================================================================
# Preview
# =============================================================================
PALETTE = [(31, 119, 180), (214, 39, 40), (44, 160, 44), (148, 103, 189),
           (255, 127, 14), (23, 190, 207), (140, 86, 75), (227, 119, 194)]


def _owner_colours(o: np.ndarray, nstaves: int) -> np.ndarray:
    """_owner_colours -> the (h, w, 3) BGR image of the preview before its marks: white, staff i in PALETTE[i % 8],
    a system header (OWN_HEADER_BASE and up) brown, a discard (-2 to D_BARNUM) grey, noise and edge light grey. One
    look-up in a table of the owner codes (1.2.6; before: one comparison of the page per staff and class). Codes are
    clipped to D_BARNUM - 1 .. OWN_HEADER_BASE first: every code below D_BARNUM is white, every code from
    OWN_HEADER_BASE up is a header, as in the comparisons."""
    lo = D_BARNUM - 1
    lut = np.full((OWN_HEADER_BASE - lo + 1, 3), 255, np.uint8)
    for i in range(min(nstaves, OWN_HEADER_BASE)):
        lut[i - lo] = PALETTE[i % len(PALETTE)][::-1]
    lut[OWN_HEADER_BASE - lo] = (60, 90, 120)
    lut[D_BARNUM - lo:-2 - lo + 1] = (190, 190, 190)
    lut[D_NOISE - lo] = (225, 225, 225)
    lut[D_EDGE - lo] = (225, 225, 225)
    return np.take(lut, np.clip(o, lo, OWN_HEADER_BASE) - lo, axis=0)      # lut[...]; take is faster


def preview_page(res: PageResult, recs: list[dict], pdir: Path) -> str:
    """preview_page -> HTML section; writes page-NN.png. Colours: one per
    staff, brown = system header, grey = discard (lighter = noise/edge),
    red box = review, red band = safety gate failure."""
    h, w = res.shape
    img = _owner_colours(res.owner, len(res.staves))
    for (x, y, cw, ch, why) in res.review:
        cv2.rectangle(img, (x - 6, y - 6), (x + cw + 6, y + ch + 6), (0, 0, 255), 4)
    for (x, y, cw, ch) in res.gate_boxes:
        ov = img.copy()
        cv2.rectangle(ov, (x, y), (x + cw, y + ch), (0, 0, 255), -1)
        img = cv2.addWeighted(ov, 0.25, img, 0.75, 0)
    for st in res.staves:
        # the number is large, right-aligned in the margin left of the staff
        # (shrunk to fit it); the clef stands small below it
        avail = max(1.0, st.x0 - 0.4 * res.sp)
        num = str(st.idx + 1)
        scale, thick = res.sp / STAFF_TAG_DIV, max(2, int(res.sp / 6))
        (tw, _), _ = cv2.getTextSize(num, cv2.FONT_HERSHEY_SIMPLEX, scale, thick)
        if tw > avail:
            scale *= avail / tw
        (tw, _), _ = cv2.getTextSize(num, cv2.FONT_HERSHEY_SIMPLEX, scale, thick)
        x_r = int(max(0, st.x0 - 0.4 * res.sp))
        cv2.putText(img, num, (max(0, x_r - tw), int(st.lines[3])),
                    cv2.FONT_HERSHEY_SIMPLEX, scale, (0, 0, 0), thick)
        cs = res.sp / 11
        (cw_, _), _ = cv2.getTextSize(st.clef, cv2.FONT_HERSHEY_SIMPLEX, cs, 2)
        cv2.putText(img, st.clef, (max(0, x_r - cw_), int(st.lines[3] + 1.1 * res.sp)),
                    cv2.FONT_HERSHEY_SIMPLEX, cs, (0, 0, 0), 2)
    f = PROOF_H / h
    small = cv2.resize(img, (int(w * f), PROOF_H), interpolation=cv2.INTER_AREA)
    name = f"page-{res.page + 1:02d}.png"
    # not cv2.imwrite: it gives False and no error (a full disk; on Windows a path outside the code page)
    (pdir / name).write_bytes(cv2.imencode(".png", small)[1].tobytes())
    desc = ", ".join(f"{r['id']}: {len(r['staves'])} staves" for r in recs) or "no music"
    rows = "".join(
        f"<li class=g>gate: {html.escape(g)}</li>" for g in res.gate) + "".join(
        f"<li>{html.escape(why)} at x={x}, y={y}</li>" for (x, y, _, _, why) in res.review)
    lbl = "".join(f"<li class=l>staff {s.idx + 1}: {html.escape(s.label)}</li>"
                  for s in res.staves if s.label)
    title = f" — {html.escape(res.title)}" if res.title else ""
    return (f"<section><h2>Page {res.page + 1}{title}</h2><p>{desc}</p>"
            f"<ul>{rows}{lbl}</ul><img src='{name}'></section>")


def write_preview_index(pdir: Path, items: list[str], pdfname: str) -> Path:
    idx = pdir / "index.html"
    idx.write_text(
        "<!doctype html><meta charset='utf-8'><title>partitor preview</title>"
        "<style>body{font:14px sans-serif;margin:16px}img{max-width:100%;"
        "border:1px solid #ccc}section{margin-bottom:32px}"
        "li{color:#c00}li.l{color:#555}li.g{font-weight:bold}</style>"
        f"<h1>{html.escape(pdfname)}</h1><p>Colour = staff number on page "
        "(with clef). Brown = system header (copied to every part). Grey = "
        "discarded (light grey = noise / page edge). Red box = check by eye. "
        "Red band = safety gate failure.</p>" + "".join(items), encoding="utf-8", newline="\n")
    return idx


PROOF_H = 1400        # preview page height (px); a constant, nothing sets it
STAFF_TAG_DIV = 5.0      # staff number drawn at sp / STAFF_TAG_DIV (cv2 font scale; 7.0 before 0.31.0)


def read_layout(path: Path) -> dict:
    """_read_layout -> the saved layout record of a work folder; {} when it is absent or not YAML."""
    if path.is_file():
        try:
            return config.yaml_load(path.read_text(encoding="utf-8")) or {}
        except yaml.YAMLError:
            return {}
    return {}


def entry_fields(entries: list[dict], sysrecs: list[dict], bars: list[int]) -> None:
    """_entry_fields: copy what the analysis found on each system record (bars, widths, repeats,
    steps, ext, tempo ...) into its layout entry, in place. A key is written only when it has a value."""
    for e, r, b in zip(entries, sysrecs, bars):
        e["bar"] = b
        e["bars"] = r["nbars"]
        e["widths"] = r.get("widths", [])
        if r.get("repeats"):
            e["repeats"] = r["repeats"]
        if r.get("weak"):
            e["weak"] = [int(i) for i in r["weak"]]
        if r.get("maybe"):
            e["maybe"] = [[int(n), int(p)] for n, p in r["maybe"]]
        if r.get("tail", 0) >= 3:             # room for a barline after the last
            e["tail"] = float(r["tail"])
        if r.get("anchors"):
            e["anchors"] = [[int(x[0]), int(x[1])] for x in r["anchors"]]
        if any(r.get("steps") or []):
            e["steps"] = r["steps"]
        if any(r.get("ext") or []):
            e["ext"] = r["ext"]                 # the candidate notes of each staff (AMB-PICK)
        if r.get("restart"):
            e["restart"] = True
        if r.get("title_above"):
            e["title_above"] = True
        if r.get("tempo"):
            e["tempo"] = r["tempo"]
        for k_ in ("finals", "doubles"):
            if r.get(k_):
                e[k_] = r[k_]
        if r.get("geom"):
            e["geom"] = {"page": int(r["page"]) + 1, **r["geom"]}


def layout_record(pdf: Path, a: argparse.Namespace, pages: list[int], titles: list[str],
                   composers: list[str], names: list[str], bar_rules: dict, rules_status: str,
                   entries: list[dict], sysrecs: list[dict], sys_joins: list[str],
                   sys_cuts: list[str], old_data: dict) -> dict:
    """_layout_record -> the layout record that detect writes (stamped as an analysis)."""
    lay = {
        "source": pdf.name, "sha256": sha256(pdf), "dpi": a.dpi,
        "pages": f"{pages[0] + 1}-{pages[-1] + 1}",
        "title": a.title or (titles[0] if titles else ""),
        "subtitle": a.subtitle,
        "composer": a.composer or (composers[0] if composers else ""),
        "parts": names,
        "page_header_sp": a.page_header_sp,
        "bar_rules": bar_rules,
        "bar_rules_status": rules_status,
        "systems": entries,
        "layout": {},
    }
    if sysrecs and all(isinstance(r.get("ledger"), list) for r in sysrecs):
        # the ledger health of the piece (clef.ledger_health, AMB-PICK): heads at step -2
        # and 10 with the ledger-line rule, and without it
        lay["ledger"] = [sum(int(r["ledger"][0]) for r in sysrecs),
                         sum(int(r["ledger"][1]) for r in sysrecs)]
    lay.update({k: v for k, v in (("system_joins", sys_joins), ("system_cuts", sys_cuts)) if v})
    # the stamp: this analysis; the format never lower than the file had (record.stamped)
    return record.stamped({**lay, "format": record.format_of(old_data)}, analysed=True)


def layout_options(lay: dict, a: argparse.Namespace) -> tuple[dict, set]:
    """_layout_options -> (the layout options of a build, the keys the command line set): the
    defaults, then the saved layout, then the command-line options."""
    opts = dict(LAYOUT_DEFAULTS)
    opts.update({k: v for k, v in (lay.get("layout") or {}).items() if k in LAYOUT_DEFAULTS})
    cli_set = set()
    for key in LAYOUT_DEFAULTS:
        v = getattr(a, key, None)
        if v is not None:
            opts[key] = v
            cli_set.add(key)
    return opts, cli_set


def float_gaps(opts: dict) -> None:
    """_float_gaps: the number options as floats; gap_min never above gap (in place)."""
    for key in ("gap", "gap_min", "bar_raise", "bar_size", "max_staff_mm"):
        opts[key] = float(opts[key])
    if opts["gap_min"] > opts["gap"]:
        opts["gap_min"] = opts["gap"]


def system_maps(lay: dict) -> tuple[dict, bool]:
    """_system_maps -> ({system id: map}, bad). bad is True when a map is missing, has the wrong
    length, holds '?' or names a part that does not exist; each fault prints a `map:` failure."""
    sysmaps = {}
    bad = False
    for srec in lay["systems"]:
        m = srec.get("map")
        if m is None or len(m) != srec["staves"] or "?" in m:
            _fail(f"map:  {srec['id']}  ({srec['staves']} staves, map {m})")
            bad = True
        else:                            # a name that is not a part: its music would be lost (0.48.0)
            for k, name in enumerate(m, 1):
                if name != "-" and name not in (lay.get("parts") or []):
                    _fail(f"map:  {srec['id']}  (staff {k}: '{name}' is not a part)")
                    bad = True
        sysmaps[srec["id"]] = m
    return sysmaps, bad


def bar_spans(eff_sys: list[dict]) -> dict[str, int]:
    """_bar_spans -> {system id: bars} for multi-bar rests: from the line-start numbers when the next
    system of the movement has one (a printed number corrected a wrong barline count), else the
    counted bars."""
    span: dict[str, int] = {}
    for k_, s_ in enumerate(eff_sys):
        nb_ = int(s_.get("bars") or 0)
        nx_ = eff_sys[k_ + 1] if k_ + 1 < len(eff_sys) else None
        if nx_ is not None and not nx_.get("restart") and isinstance(s_.get("bar"), int) \
           and isinstance(nx_.get("bar"), int) and nx_["bar"] > s_["bar"]:
            nb_ = nx_["bar"] - s_["bar"]
        span[s_["id"]] = nb_
    return span
