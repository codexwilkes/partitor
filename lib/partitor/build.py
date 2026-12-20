# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Nathan Wilkes
"""The pieces, detect and build commands, run helpers and build reports."""
from __future__ import annotations

import argparse
import os
import re
import shutil
import time
from dataclasses import replace as dc_replace
from pathlib import Path

import numpy as np
import pymupdf
import yaml

from . import VERSION, analysis, config, cueplace, cues, libsettings, lines, parallel, prefixes, record, render, stagecache, vision
from .analysis import (
    check_page, iter_pages, parse_joins, parse_pages, preview_page, write_preview_index,
)
from .bars import (
    assign_bars, bar_edits_by_system, bar_mismatches, carry_bar_answers, effective_systems,
    edit_said, merge_bar_answers, mismatch_text, section_breaks, section_cuts, recover_barlines, reset_said, stale_edits, stale_reals,
    propose_bar_rules, renumber, tempo_of,
)
from .clef import ambitus_for, refresh_ambitus
from .config import (D_HEADER, LAYOUT_DEFAULTS, LAYOUT_HELP, LINES_NEW, OWN_HEADER_BASE, PAGE_HEADER_SP, PART_LAYOUT_KEY,
    SCORE_FILE, SKIP_KEY, check_margins, file_part_name, part_file_name, sha256,
)
from .console import (
    BOLD, RST, _counts, _die, _fail, _head, _note, _ok, _progress, _progress_end, _reset_counts,
    _skip, _summary, _warn, event,
)
from .library import (
    PARTS_NEW, PARTS_PREV, PINS_KEY, build_names, item_file, item_id, item_line, keep_lines,
    keep_other_parts, library_logo, library_root, load_item, part_layout, partial_blocker,
    piece_tag, recover_parts, save_item, score_name, set_pins, swap_parts,
)
from .headmarks import page_header_drops
from .lines import (
    coalesce_rest_lines, count_bad_turns, finish_lines, label_column, lines_path, merge_rest_bars, save_lines, turn_where,
)
from .partplan import read_source, with_drawn_cues
from .mapping import assign_maps, reference_key
from .markcopy import copy_tempo, late_marks, own_copy_only, rest_runs, system_tempo, timesig_runs
from .model import PageResult, RestRun, Strip
from .typography import missing_fonts
from .parallel import RENDER_WORKER_GB, job_count, page_worker_gb, worker_memory
from .prefixes import find_prefixes
from .render import (
    LARGE, LAST_RENDER, choose_layout, fit_scale, large_copies, ledger_width, lines_sig, render_part, sheet_text,
    staff_sp, turns,
)
from .strips import group_strip, make_strip, own_group_gap, set_bar_geometry
from .tacet import apply_tacet, whole_piece_tacet


# =============================================================================
# Commands
# =============================================================================
LAST_BUILD: list[dict] = []     # per-part results of the last build (library CLI)


def workdir(pdf: Path, out: str | None, pages: str | None = None) -> Path:
    if out:
        return Path(out)
    if pages:
        tag = re.sub(r"\s+", "", pages)
        return pdf.with_name(f"{pdf.stem}.p{tag}.partitor")
    return pdf.with_suffix(".partitor")


def find_pieces(pdf: Path) -> tuple[list[list], list[tuple[int, bool, str]]]:
    """find_pieces -> (pieces [[first page, last page, title]] from 0, rows [(page, music?, title)]):
    runs of music pages; a page with a title starts a new piece. 200 dpi, no label OCR. A page
    that the gate refuses is warned about here (cmd_pieces, and new.pages `pieces`: 0.50.0)."""
    doc = pymupdf.open(pdf)
    rows: list[tuple[int, bool, str]] = []
    for res, _ in iter_pages(pdf, 200, list(range(doc.page_count)), ocr=False):
        title = res.title
        rows.append((res.page, res.music, title))
        for g in res.gate:
            _warn(f"page {res.page + 1}: {g}")
            _note("Likely an illustration or manuscript facsimile. "
                  "`detect` fails on this page; leave it out with --pages.")
    pieces: list[list] = []
    for pno, music, title in rows:
        if not music:
            continue
        if not pieces or title or pieces[-1][1] != pno - 1:
            pieces.append([pno, pno, title])
        else:
            pieces[-1][1] = pno
    return pieces, rows


def cmd_pieces(a: argparse.Namespace) -> int:
    """List the pieces of a PDF: runs of music pages; a page with a title
    starts a new piece. Analysis at 200 dpi, no label OCR (titles are read
    from the text layer or by OCR)."""
    start = time.monotonic()
    pdf = Path(a.pdf)
    if not pdf.is_file():
        _die(f"input not found: {pdf}")
    print(f"{BOLD}partitor {VERSION} — pieces{RST}\n{time.strftime('%Y-%m-%d %H:%M:%S %Z')}")
    _head(f"Pages: {pdf.name}")
    pieces, rows = find_pieces(pdf)
    _head("Pieces")
    for k, (p0, p1, title) in enumerate(pieces, 1):
        rng = f"{p0 + 1}" if p0 == p1 else f"{p0 + 1}-{p1 + 1}"
        _ok(f"{k:2d}  pages {rng:7s}  {title or '(no title found)'}")
        _note(f"partitor detect {pdf.name} --pages {rng}")
    skipped = [r[0] + 1 for r in rows if not r[1]]
    if skipped:
        _skip(f"no music: pages {', '.join(map(str, skipped))}")
    return _summary(start)


def _cache_note(cache: "stagecache.StageCache | None", pages: list[int],
                joins: "dict[int, tuple[int, ...]] | None" = None) -> None:
    """One note when the stage cache holds entries for some of the pages."""
    n = cache.present(pages, 0, joins) if cache is not None else 0
    if n:
        _note(f"analysis cache: {n} of {len(pages)} page(s) found "
              f"(switch off: {stagecache.CACHE_ENV}=0)")


def _font_warning(effect: str = "the parts use a fallback: an ambitus has no clef, rest counts "
                  "and noteheads may be wrong") -> None:
    """_font_warning: one `fonts:` warning when a font file is not found (build, detect, repage)."""
    gone = missing_fonts()
    if gone:
        _warn("fonts:  not found: " + ", ".join(gone) + "  (PARTITOR_FONTS, share/fonts); " + effect)


def _read_layout(path: Path) -> dict:
    """_read_layout -> the saved layout record of a work folder; {} when it is absent or not YAML."""
    if path.is_file():
        try:
            return config.yaml_load(path.read_text(encoding="utf-8")) or {}
        except yaml.YAMLError:
            return {}
    return {}


def _entry_fields(entries: list[dict], sysrecs: list[dict], bars: list[int]) -> None:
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


def _layout_record(pdf: Path, a: argparse.Namespace, pages: list[int], titles: list[str],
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


def cmd_detect(a: argparse.Namespace) -> int:
    """detect: analyse the pages, write layout.yaml and the preview.

    jobs (--jobs, else PARTITOR_JOBS, else auto) > 1: forked workers analyse
    the pages (fork_map, as build); each returns only small data and the
    parent joins it in page order, so the output equals the one-job run.
    One job: this process, page by page (iter_pages)."""
    start = time.monotonic()
    parallel.reset_fork_record()             # the `workers:` line is about this command only
    reset_said()
    pdf = Path(a.pdf)
    if not pdf.is_file():
        _die(f"input not found: {pdf}")
    doc = pymupdf.open(pdf)
    try:
        pages = parse_pages(a.pages, doc.page_count)
    except ValueError as e:
        _die(str(e))
    out = workdir(pdf, a.out, a.pages)
    out.mkdir(parents=True, exist_ok=True)
    pdir = out / "preview"
    pdir.mkdir(exist_ok=True)
    print(f"{BOLD}partitor {VERSION} — detect{RST}\n{time.strftime('%Y-%m-%d %H:%M:%S %Z')}")
    if vision._TESS["path"] is None and vision._TESS.get("runner") is None:
        _warn("ocr:  tesseract not found; staff labels are not read", help="general.scans")
        _note("Fix: apt install tesseract-ocr")
    _font_warning("the clefs are read by shape rules: fewer clefs, less sure")
    _head(f"Analysis: {pdf.name}  (dpi {a.dpi}, pages {pages[0] + 1}-{pages[-1] + 1})")
    sysrecs: list[dict] = []
    items: list[str] = []
    titles: list[str] = []
    composers: list[str] = []
    t_analysis = time.monotonic()
    worker_gb = page_worker_gb(doc, pages, a.dpi)
    jobs = job_count(getattr(a, "jobs", None), worker_gb, len(pages))
    cache = stagecache.open_cache(out, sha256(pdf), a.dpi)
    # the operator's system joins and splits of an earlier analysis stay (system_joins, system_cuts)
    prev = _read_layout(out / getattr(a, "layout_name", "layout.yaml"))
    sys_joins, sys_cuts = (list(prev.get(k) or []) for k in ("system_joins", "system_cuts"))
    # the operator's page-header distance of the piece (`set page_header_sp`, P-677)
    config.TUNE["page_header_sp"] = header_sp({"layout": prev.get("layout"), "page_header_sp": a.page_header_sp})
    libsettings.ocr_setup((prev.get("layout") or {}).get("ocr_languages"), library_root())
    joins = parse_joins(sys_joins, sys_cuts)
    for word, kept in (("join", sys_joins), ("split", sys_cuts)):
        if kept:
            _note(f"systems:  {len(kept)} {word}(s) kept from the earlier analysis: {', '.join(kept)}")
    _cache_note(cache, pages, joins)

    def page_out(res: PageResult, recs: list[dict]) -> tuple:
        """Gate line and preview of one page -> only small data (system
        records, preview section, title, composer). The PageResult holds the
        large owner image: it stays in the process that made it."""
        check_page(res)
        return recs, preview_page(res, recs, pdir), res.title, res.composer

    if jobs <= 1:
        # one process, as before 0.4.1 (iter_pages carries the system base)
        results = (page_out(res, recs)
                   for res, recs in iter_pages(pdf, a.dpi, pages, cache=cache, joins=joins))
    else:
        _note(f"analysing {len(pages)} page(s) with {jobs} worker(s)")
        wdocs: dict[int, "pymupdf.Document"] = {}

        def page_task(pno: int) -> tuple:
            d_ = wdocs.get(os.getpid())
            if d_ is None:                    # one open document per process
                d_ = wdocs[os.getpid()] = pymupdf.open(pdf)
            # nsys = 0: the system index is a key inside one page (analyse_one)
            res, recs = analysis.analyse_one(d_, pno, a.dpi, 0, cache=cache, joins=joins)
            return page_out(res, recs)

        results = parallel.fork_map(page_task, pages, jobs)
    try:
        for k_, pno in enumerate(pages):
            if jobs > 1:
                _progress(f"page {pno + 1} ({k_ + 1}/{len(pages)}): waiting for its worker")
            recs, item, title, composer = next(results)
            if jobs > 1:
                _progress_end()
            items.append(item)
            sysrecs.extend(recs)
            if title:
                titles.append(title)
            if composer:
                composers.append(composer)
    finally:
        results.close()
    if jobs > 1:
        _note(f"workers: {jobs}; {worker_memory()} "
              f"(estimate for the worker count: {worker_gb:.1f} GB)")
        _note(f"analysis took {time.monotonic() - t_analysis:.0f} s")
    if not sysrecs:
        _fail("music:  no staves found")
        return _summary(start)
    _head("Systems")
    counts: dict[int, int] = {}
    for r in sysrecs:
        counts[len(r["staves"])] = counts.get(len(r["staves"]), 0) + 1
    for n, c in sorted(counts.items(), reverse=True):
        _ok(f"systems:  {c} with {n} staves")
    parts = [p.strip() for p in a.parts.split(",") if p.strip()] if a.parts else []
    names, entries = assign_maps(sysrecs, parts)
    bars, resync, used = assign_bars(sysrecs)
    _entry_fields(entries, sysrecs, bars)
    drops = page_header_drops([(int(r["page"]), r["id"], r["head_rows"], r["head_frame"])
                               for r in sysrecs if r.get("head_frame")])
    for e in entries:
        if e["id"] in drops:
            e["head_drop"] = drops[e["id"]]
    if drops:
        _ok(f"page headers: {sum(len(v) for v in drops.values())} page number(s) or running "
            "head(s) left out of the parts")
    # the operator's bar edits and answers of an earlier analysis stay (each
    # edit only where the line has the bars it had then)
    old_data = _read_layout(out / getattr(a, "layout_name", "layout.yaml"))
    old_rules = old_data.get("bar_rules") or {}
    keep_rules = {k: list(old_rules[k]) for k in ("bar_edits", "bars_ack", "bars_found", "bars_real")
                  if old_rules.get(k)}
    # an edit whose line was detected with another number of bars is dropped
    # (it is never applied, and would warn at every build)
    stale = stale_edits(entries, keep_rules)
    if stale:
        keep_rules["bar_edits"] = [t for t in keep_rules["bar_edits"] if t not in stale]
        for t in stale:
            _note(f"bars:  old bar edit {t} removed: that system is detected with another "
                  "number of bars now")
    gone = stale_reals(entries, keep_rules)
    if gone:
        keep_rules["bars_real"] = [t for t in keep_rules["bars_real"] if t not in gone]
        for t in gone:
            _note(f"bars:  confirmed barline {t} dropped: that system is detected with another "
                  "number of bars now")
    found = recover_barlines(entries, keep_rules)
    if found:
        keep_rules["bar_edits"] = keep_rules.get("bar_edits", []) + [
            t for _, _, edits in found for t in edits]
    new_edits = {t for _, _, edits in found for t in edits}
    # which edits the printed numbers made (the bars menu names them)
    auto = [t for t in keep_rules.get("bar_edits", [])
            if t in new_edits or t in keep_rules.get("bars_found", [])]
    keep_rules = {**keep_rules, "bars_found": auto}
    keep_rules = {k: v for k, v in keep_rules.items() if v}
    edit_notes: list[str] = []
    eff_entries = effective_systems(entries, keep_rules, edit_notes)
    for t in edit_notes:
        if not edit_said(t):                     # one warning per edit in a command (0.56.0)
            _warn(f"bars:  {t}")
    bar_rules = propose_bar_rules(eff_entries)
    bar_rules.update(keep_rules)
    # the answers to the bar questions stay where the system still fits (0.38.0); the
    # questions are asked only for new proposals
    answers, dropped = carry_bar_answers(old_data, entries)
    bar_rules, open_places = merge_bar_answers(bar_rules, answers)
    for sid_ in dropped:
        _note(f"bars:  earlier answer for {sid_} dropped: that system is detected with another "
              "number of bars now")
    for k_, v_ in old_rules.items():           # a key of a later partitor stays as it is
        if k_ not in record.BAR_RULES_KEYS:
            bar_rules.setdefault(k_, v_)
    rules_status = ("confirmed" if old_data.get("bar_rules_status") == "confirmed"
                    and not open_places else "proposed")
    scheme = renumber({"systems": entries, "bar_rules": bar_rules})
    _head("Bar numbers")
    if used:
        _ok(f"bars:  counted from barlines, checked against {used} printed number(s)")
    else:
        _warn("bars:  no printed bar numbers found to check the count", help="bars.off")
    kept = [t for t in keep_rules.get("bar_edits", []) if t not in new_edits]
    if kept:
        _note(f"bars:  {len(kept)} bar edit(s) kept from the earlier analysis")
    for m, places, _ in found:
        _warn(f"bars:  {m['short']} missed barline(s) added, as the printed number at "
              f"{m['id']} requires: "
              + ", ".join(f"{sid} bar {n} at {p} %" for sid, n, p in sorted(places))
              + " — check the proof (partitor bars <id>: u takes one back)", help="bars.off")
    for m in bar_mismatches(effective_systems(entries, bar_rules), bar_rules):
        _warn(f"bars:  {mismatch_text(m)}", help="bars.count")
        _note("Check the proof. The parts follow the source score unless you say "
              "otherwise: partitor bars <id> (k keeps the printed numbers; a / d mend "
              "a misread barline; f N=B sets the number of system N)")
    nrep = sum(len(e.get("repeats") or []) for e in entries)
    if nrep:
        _ok(f"repeats:  {nrep} repeat sign(s); rehearsal letters "
            f"{sum(len(e.get('marks') or []) for e in entries)}")
    for sid in bar_rules["pickup"]:
        _warn(f"bars:  pickup at {sid} (first bar short): numbered from 0 — check")
    for sid in bar_rules.get("incipit") or []:
        _ok(f"bars:  incipit at {sid}: kept in the part, no number; the next bar is 1")
    for key in bar_rules["split"]:
        _warn(f"bars:  bar split by a repeat at {key}: counted once — check")
    if bar_rules["pickup"] or bar_rules.get("incipit") or bar_rules["split"]:
        _note(f"printed numbers in the source: {scheme} count. Change: bar_rules in "
              "the layout (partitor bars <id> in the library)")
    # the names are used only when their count is the staff count of the reference
    # (mapping.build_reference): say so exactly when they are not used (0.48.0)
    ref = max(sysrecs, key=lambda r: reference_key(r, sysrecs.index(r)))
    if parts and len(parts) != len(ref["staves"]):
        _warn(f"parts:  {len(parts)} names given; the reference system {ref.get('id', '?')} has "
              f"{len(ref['staves'])} staves; names taken from labels")
    _ok(f"parts:  {', '.join(names)}")
    unresolved = [e["id"] for e in entries if "?" in e["map"]]
    _head("Output")
    lay_path = out / getattr(a, "layout_name", "layout.yaml")
    if lay_path.exists() and not a.force:
        _warn(f"layout:  {lay_path} exists, not overwritten (use --force)")
    else:
        lay = _layout_record(pdf, a, pages, titles, composers, names, bar_rules, rules_status,
                             entries, sysrecs, sys_joins, sys_cuts, old_data)
        lay_path.write_text(LAYOUT_HELP + yaml.safe_dump(
            lay, sort_keys=False, allow_unicode=True, default_flow_style=None,
            width=100), encoding="utf-8", newline="\n")
        _ok(f"layout:   {lay_path}")
        if unresolved:
            _warn(f"map:  {len(unresolved)} system(s) uncertain: "
                  f"{', '.join(unresolved[:6])}{' …' if len(unresolved) > 6 else ''}", help="system.parts")
            _note(f"Fix: check `suggest` and set `map` in {lay_path}")
    idx = write_preview_index(pdir, items, pdf.name)
    _ok(f"preview:  {idx}")
    return _summary(start)


def header_sp(lay: dict) -> float:
    """header_sp -> the page-header distance of a saved layout: the operator's setting
    (layout.page_header_sp), else the value the analysis wrote."""
    own = (lay.get("layout") or {}).get("page_header_sp")
    return float(lay.get("page_header_sp", PAGE_HEADER_SP) if own is None else own)


def load_layout(path: Path) -> dict:
    return config.yaml_load(path.read_text(encoding="utf-8"))


REST_FREE_SP = 14.0     # staff start (clef, key, time) skipped by the empty-staff check
REST_STEM_SP = 2.6      # a vertical ink run this long is a stem, not a rest
REST_BAND_SP = 3.5      # rows checked above and below the staff


def drop_page_header(res: PageResult, gsys: int, boxes: list) -> None:
    """drop_page_header: the header ink of a system inside the boxes (page numbers and running
    heads, `head_drop`) belongs to no system: the parts leave it out."""
    for x0, y0, x1, y1 in boxes or []:
        blk = res.owner[max(0, int(y0)):int(y1), max(0, int(x0)):int(x1)]
        blk[blk == OWN_HEADER_BASE + gsys] = D_HEADER


def staff_is_empty(res: "PageResult", idx: int) -> bool:
    """staff_is_empty -> True when a staff holds only rests: past its start
    (clef, key, time: 14 sp) and clear of the barlines (0.8 sp), no column
    of its ink has a vertical run of 2.6 sp or more (a stem; an H-bar's
    ends, a rest block, a staff line, text and numbers are shorter), and
    no notehead was read without the ledger-line rule (`loose_heads`: a
    stemless breve or whole note, 0.8.50)."""
    st = res.staves[idx]
    sp = st.sp or res.sp
    if st.loose_heads:
        return False                    # stemless notes (breve, whole note): not rests
    x1 = int(st.x1)
    x0 = int(st.x0 + min(REST_FREE_SP * sp, 0.4 * (x1 - st.x0)))
    y0 = max(0, int(st.top - REST_BAND_SP * sp))
    y1 = min(res.owner.shape[0], int(st.bottom + REST_BAND_SP * sp))
    if x1 <= x0 or y1 <= y0:
        return True
    ink = res.owner[y0:y1, x0:x1] == idx
    for bx in res.barlines.get(st.system, []):
        ink[:, max(0, int(bx - 0.8 * sp) - x0):max(0, int(bx + 0.8 * sp) - x0 + 1)] = False
    run = np.zeros(ink.shape[1], np.int32)
    best = np.zeros(ink.shape[1], np.int32)
    for r in range(ink.shape[0]):
        run = (run + 1) * ink[r]
        np.maximum(best, run, out=best)
    return not bool((best >= REST_STEM_SP * sp).any())


def why_no_part(items: list) -> str:
    """why_no_part -> why a part without a strip of music gets no file: its staves only rest
    on these pages, or no staff of any system is mapped to it."""
    return "only rests on these pages: no part file" if any(isinstance(x, RestRun) for x in items) \
        else "no staves mapped"


def _layout_options(lay: dict, a: argparse.Namespace) -> tuple[dict, set]:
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


def _float_gaps(opts: dict) -> None:
    """_float_gaps: the number options as floats; gap_min never above gap (in place)."""
    for key in ("gap", "gap_min", "bar_raise", "bar_size", "max_staff_mm"):
        opts[key] = float(opts[key])
    if opts["gap_min"] > opts["gap"]:
        opts["gap_min"] = opts["gap"]


def _system_maps(lay: dict) -> tuple[dict, bool]:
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


def _bar_spans(eff_sys: list[dict]) -> dict[str, int]:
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


def cmd_build(a: argparse.Namespace) -> int:
    start = time.monotonic()
    parallel.reset_fork_record()             # the `workers:` line is about this build only
    reset_said()
    pdf = Path(a.pdf)
    out = workdir(pdf, a.out, a.pages)
    lay_path = out / getattr(a, "layout_name", "layout.yaml")
    if not lay_path.is_file():
        _die(f"layout not found: {lay_path}", f"Run: partitor detect {pdf}")
    lay = load_layout(lay_path)
    print(f"{BOLD}partitor {VERSION} — build{RST}\n{time.strftime('%Y-%m-%d %H:%M:%S %Z')}")
    _head("Layout")
    if lay.get("sha256") != sha256(pdf):
        _die("input PDF changed since detect", f"Run: partitor detect {pdf} --force")
    opts, cli_set = _layout_options(lay, a)
    err = check_margins(opts)
    if err:
        _die(f"layout: {err}", f"Fix: edit {lay_path} or the build options")
    _float_gaps(opts)
    lib_logo = library_logo(library_root())
    if lib_logo:                         # render cannot see the library: pass the file (not stored in .lines)
        opts["_logo_file"] = str(lib_logo)
    sysmaps, bad = _system_maps(lay)
    if bad:
        _note(f"Fix: edit {lay_path}")
        return _summary(start)
    _ok(f"layout:  {lay_path.name if getattr(a, 'parts_dir', None) else lay_path}  "
        f"({len(sysmaps)} systems)")

    _head("Analysis")
    dpi = int(lay["dpi"])
    config.TUNE["page_header_sp"] = header_sp(lay)
    libsettings.ocr_setup((lay.get("layout") or {}).get("ocr_languages"), library_root())
    doc = pymupdf.open(pdf)
    pages = parse_pages(lay.get("pages"), doc.page_count)
    expect = {s["id"]: s["staves"] for s in lay["systems"]}
    seen: list[str] = []
    part_strips: dict[str, list] = {p: [] for p in lay["parts"]}   # Strip | RestRun
    lay_sys = {s_["id"]: s_ for s_ in lay["systems"]}
    groups = {str(g): [p for p in (ps or []) if p in lay["parts"]]
              for g, ps in (lay.get("groups") or {}).items()}
    groups = {g: ps for g, ps in groups.items() if ps}
    group_strips: dict[str, list] = {g: [] for g in groups}
    skip = set(lay.get(SKIP_KEY) or [])
    # only: build just these parts / groups (the rest of the parts are not
    # touched; the library keeps the old files of the others)
    only = [str(n) for n in (getattr(a, "only", None) or [])]
    bad_ = [n for n in only if n not in part_strips and n not in groups]
    if bad_:
        _die(f"unknown part or group: {', '.join(bad_)}",
             f"Parts: {', '.join(part_strips)}; groups: {', '.join(groups) or '-'}")
    want_parts = [p for p in part_strips if (not only or p in only) and p not in skip]
    want_groups = [g for g in groups if not only or g in only]
    # parts whose staves this build reads: the parts and the members of the groups
    consumers = set(want_parts) | {x for g in want_groups for x in groups[g]}
    # cues (§13): the voices a cue shows are read too, also when they are not built
    cue_specs, cue_notes = cues.parse_cues(lay.get("cues"), list(part_strips), groups)
    for t_ in cue_notes:
        _warn(t_)
    cue_srcs = {sp_.src for t_, sps_ in cue_specs.items() if t_ in want_parts or t_ in want_groups
                for sp_ in sps_ if sp_.src}
    cue_extra = [p for p in part_strips if p in cue_srcs and p not in want_parts]
    consumers |= set(cue_extra)
    plays = (lay.get("layout") or {}).get(PART_LAYOUT_KEY) or {}
    gone = [n for n, v in [("", lay.get("layout") or {}), *plays.items()]
            if isinstance(v, dict) and v.get("reflow") == "on"]
    if gone:                              # a key of 0.38.x and before, still read (SCORE-YAML.md rule 3)
        _note("layout: reflow=on is ignored" + (f" ({', '.join(n for n in gone if n)})" if any(gone) else "")
              + ": re-flow was removed in 0.39.0 (DESIGN.md §4.2 item 2); for a larger staff use paper=ledger")

    def own_opts(name: str) -> dict:
        """The item layout with the keys the part (or group) `name` sets for
        itself in layout.parts; command-line options are not overridden.
        Returns `opts` itself when there is none."""
        own = {k: v for k, v in (plays.get(name) or {}).items()
               if k in LAYOUT_DEFAULTS and k not in cli_set}
        if not own:
            return opts
        o = {**opts, **own}
        _float_gaps(o)
        return o

    # bar number at each line start (not on a movement's first line)
    if lay.get("bar_rules") is not None:
        renumber(lay)                 # bar and marks follow bar_rules
    # bars per system for multi-bar rests: from the line-start numbers when
    # the next system of the movement has one (a printed number corrected a
    # wrong barline count), else the counted bars
    edit_notes: list[str] = []
    eff_sys = effective_systems(lay["systems"], lay.get("bar_rules"), edit_notes)
    for t in edit_notes:
        if not edit_said(t):                     # one warning per edit in a command (0.56.0)
            _warn(f"bars:  {t}")
    open_bars = bar_mismatches(eff_sys, lay.get("bar_rules"))
    if open_bars:
        for m in open_bars:
            _fail(f"bars:  {mismatch_text(m)}")
        _note("The parts follow the source score only when you confirm it. Run: "
              "partitor bars <id>  (k N keeps the printed numbers; a / d mend a "
              "misread barline; f N=B sets the number of system N)")
        return _summary(start)
    span = _bar_spans(eff_sys)
    # movements (and parts of them) that start with only a tempo mark
    eff_of = {e["id"]: e for e in eff_sys}
    tempo_at = {s_["id"]: tempo_of(s_, eff_of.get(s_["id"], s_), lay.get("bar_rules"))
                for s_ in lay["systems"]}
    marked = {sid: {m["bar"] for m in ms} for sid, ms in tempo_at.items()}
    mvt_starts, sec_ends = section_breaks(eff_sys, marked)
    bar_of = {}
    marks_of = {s_["id"]: s_.get("marks") or [] for s_ in lay["systems"]}
    nums_of = {s_["id"]: s_.get("bar_nums") or [] for s_ in lay["systems"]}
    carried = late_marks(lay["systems"], marks_of, span)

    def late(sid: str, names: list) -> list[str]:
        """late -> letters moved to the start of sid for these parts."""
        return [t for t, before in carried.get(sid, []) if not any(x in before for x in names)]

    if opts["bar_numbers"] == "start":
        for j, srec in enumerate(lay["systems"]):
            b = srec.get("bar")
            if isinstance(b, int) and b >= 1 and j > 0 and not srec.get("restart"):
                bar_of[srec["id"]] = b
    ids_by_page: dict[int, list[str]] = {}
    for s_ in lay["systems"]:
        ids_by_page.setdefault(int(s_["id"].split(".")[0][1:]) - 1, []).append(s_["id"])

    def consume(res, recs):
        """consume -> (strips per part, strips per group, system ids) of one
        page. res None: the page was not analysed (a part-only build: none of
        the wanted parts has a staff on it and no movement starts there, so
        only multi-bar rests are needed)."""
        ap: dict[str, list] = {p: [] for p in (*want_parts, *cue_extra)}
        ag: dict[str, list] = {g: [] for g in want_groups}
        ids: list[str] = []
        if res is not None:
            check_page(res)
        for srec in recs:
            ids.append(srec["id"])
            if res is not None and expect.get(srec["id"]) != len(srec["staves"]):
                _die("systems differ from layout", f"Run: partitor detect {pdf} --force")
            m = sysmaps[srec["id"]]
            gsys = res.staves[srec["staves"][0]].system if res is not None else None
            if res is not None:
                drop_page_header(res, gsys, lay_sys[srec["id"]].get("head_drop"))
            tempo_ink = [] if res is None else system_tempo(res, srec, lay_sys[srec["id"]],
                                                            tempo_at.get(srec["id"], []))
            # a part with no staff in this system rests for its bars: a
            # multi-bar rest keeps the part playable and its numbers right
            ls_ = lay_sys[srec["id"]]
            nb_ = span.get(srec["id"], 0)
            b0_ = ls_.get("bar") if isinstance(ls_.get("bar"), int) else None
            # a part whose staves here hold only rests (no noteheads read, no
            # stems): a multi-bar rest too (rests=compress). Not with a
            # rehearsal mark in the system (it would be lost).
            idle: set[str] = set()
            idle_g: set[str] = set()
            if res is not None and nb_ > 0 and opts["rests"] == "compress" \
                    and not marks_of.get(srec["id"]):
                stp_ = ls_.get("steps") or [None] * len(m)
                for part in dict.fromkeys(x for x in m if x != "-" and x in consumers):
                    ii = [i for i, x in enumerate(m) if x == part]
                    if all(i < len(stp_) and not stp_[i] for i in ii):
                        if all(staff_is_empty(res, srec["staves"][i]) for i in ii):
                            idle.add(part)
                        elif gsys not in res.courtesy:   # (its warning sign is ink)
                            _warn(f"rests:  {srec['id']}  {part}: ink that is not a rest, "
                                  "kept as engraved")
            if nb_ > 0:
                hdr_ = None
                if res is not None and gsys in res.restart:        # keep the movement title
                    hm = res.owner == OWN_HEADER_BASE + gsys
                    if hm.any():
                        ys_, xs_ = np.nonzero(hm)
                        sys_st = [st for st in res.staves if st.system == gsys]
                        tst = min(sys_st, key=lambda st: st.top)
                        y0h, y1h = int(ys_.min()), int(ys_.max()) + 1
                        x0h, x1h = int(xs_.min()), int(xs_.max()) + 1
                        hdr_ = (hm[y0h:y1h, x0h:x1h].copy(),
                                x0h - int(min(st.x0 for st in sys_st)),
                                max(0, int(round(tst.top)) - y1h))
                new_move = res is not None and gsys in res.restart or srec["id"] in mvt_starts
                nbars_ = len(res.barlines.get(gsys, [])) if res is not None else nb_
                cuts_at = section_cuts(eff_of.get(srec["id"], ls_), nbars_)
                copies = [(m["bar"], ink.mask) for m, ink in tempo_ink
                          if not (hdr_ is not None and ink.held_by([]))]
                rest = lambda names: rest_runs(nb_, b0_, new_move, hdr_,
                                         [*(marks_of.get(srec["id"]) or []),
                                          *[[0, t] for t in late(srec["id"], names)]],
                                         nums_of.get(srec["id"]) or [],
                                         cuts_at, sec_ends.get(srec["id"], ""), copies,
                                         marked.get(srec["id"], set()), timesig_runs(res, [srec["staves"][i] for i, x in enumerate(m) if x in names], gsys, cuts_at, list(srec["staves"])))
                for part in ap:
                    if part not in m or part in idle:
                        ap[part].extend(rest([part]))
                for gname, gparts in groups.items():
                    if gname not in ag:
                        continue
                    here = [x for x in gparts if x in m]
                    if not here or all(x in idle for x in here):
                        ag[gname].extend(rest(gparts))
                        idle_g.add(gname)
            if res is None:
                continue
            moves = gsys in res.restart or srec["id"] in mvt_starts
            nbars_ = len(res.barlines.get(gsys, []))
            finals_ = section_cuts(eff_of.get(srec["id"], lay_sys[srec["id"]]), nbars_)
            if srec["id"] in sec_ends:
                finals_.append((nbars_ - 1, sec_ends[srec["id"]]))
            for part in dict.fromkeys(x for x in m if x != "-" and x not in idle):
                idx = [srec["staves"][i] for i, x in enumerate(m) if x == part]
                if part not in part_strips:
                    _fail(f"map:  {srec['id']}  (unknown part '{part}')")
                    continue
                if part not in ap:
                    continue                  # not wanted in this build
                edges = [min(res.staves[i].x0 for i in idx)] + res.barlines.get(gsys, [])
                mk = [(edges[i], str(t)) for i, t in marks_of.get(srec["id"], [])
                      if 0 <= i < len(edges)]
                mk += [(edges[0], t) for t in late(srec["id"], [part])]
                po = own_opts(part)
                darker = po["ink"] == "darker"
                gg = own_group_gap(lay, part, opts)
                with own_copy_only(res, srec, idx, gsys, tempo_ink):
                    if gg is not None and len(idx) > 1:       # a part on two staves
                        stp = group_strip(res, srec["staves"], [(part, [i]) for i in idx],
                                          OWN_HEADER_BASE + gsys, darker,
                                          bar_no=bar_of.get(srec["id"]), marks=mk,
                                          movement=moves,
                                          nums=nums_of.get(srec["id"], []), gap_sp=gg,
                                          labels=False)
                    else:
                        stp = make_strip(res, idx, OWN_HEADER_BASE + gsys, darker,
                                         bar_no=bar_of.get(srec["id"]), marks=mk,
                                         movement=moves)
                stp = copy_tempo(stp, res, srec, idx, gsys, tempo_ink)
                stp.finals = list(finals_)
                stp.bar_raise, stp.bar_size = po["bar_raise"], po["bar_size"]
                stp.rest_bar = opts["rest_bar"]
                stp.heads = any(bool((ls_.get("steps") or [])[i:i + 1] and ls_["steps"][i])
                                   for i, x in enumerate(m) if x == part)   # tacet needs none (P-tacet)
                set_bar_geometry(stp, res, idx, gsys, nums_of.get(srec["id"], []))
                ap[part].append(stp)
            for gname, gparts in groups.items():
                # a group score: the staves of its parts present in this
                # system, in score order, joined by a bracket
                if gname not in ag:
                    continue
                idx = [srec["staves"][i] for i, x in enumerate(m) if x in gparts]
                if not idx or gname in idle_g:
                    continue
                edges = [min(res.staves[i].x0 for i in idx)] + res.barlines.get(gsys, [])
                mk = [(edges[i], str(t)) for i, t in marks_of.get(srec["id"], [])
                      if 0 <= i < len(edges)]
                mk += [(edges[0], t) for t in late(srec["id"], gparts)]
                go = own_opts(gname)
                darker = go["ink"] == "darker"
                order = list(dict.fromkeys(x for x in m if x in gparts))
                runs = [(x, [srec["staves"][i] for i, y in enumerate(m) if y == x])
                        for x in order]
                stp = group_strip(res, srec["staves"], runs, OWN_HEADER_BASE + gsys, darker,
                                  bar_no=bar_of.get(srec["id"]), marks=mk,
                                  movement=moves,
                                  nums=nums_of.get(srec["id"], []),
                                  gap_sp=own_group_gap(lay, gname, opts))
                stp.bar_raise, stp.bar_size = go["bar_raise"], go["bar_size"]
                stp.rest_bar = opts["rest_bar"]
                stp.bracket = len(idx) > 1
                stp = copy_tempo(stp, res, srec, idx, gsys, tempo_ink)
                stp.finals = list(finals_)
                ag[gname].append(stp)
        return ap, ag, ids

    def needs_page(pno: int) -> bool:
        """A part-only build analyses a page only when a wanted part has a
        staff on it or a movement starts on it (the title is read from the
        page). Every other page gives multi-bar rests, from the layout."""
        if not only:
            return True
        for sid in ids_by_page.get(pno, []):
            if lay_sys[sid].get("restart") or sid in mvt_starts or tempo_at.get(sid) or any(x in consumers for x in sysmaps[sid]):
                return True
        return False

    bar_edits = bar_edits_by_system(lay.get("bar_rules"))
    t_analysis = time.monotonic()
    todo = [pno for pno in pages if needs_page(pno)]
    todo_set = set(todo)
    cache = stagecache.open_cache(out, lay["sha256"], dpi)
    joins = parse_joins(lay.get("system_joins"), lay.get("system_cuts"))
    _cache_note(cache, todo, joins)
    worker_gb = page_worker_gb(doc, todo or pages, dpi)
    jobs = job_count(getattr(a, "jobs", None), worker_gb, len(todo))
    if only or jobs > 1:
        _note(f"analysing {len(todo)} of {len(pages)} page(s) with {jobs} worker(s)"
              + (f"; building {', '.join(only)} only" if only else ""))
    wdocs: dict[int, "pymupdf.Document"] = {}

    def page_task(pno: int):
        d_ = wdocs.get(os.getpid())
        if d_ is None:                    # one open document per process
            d_ = wdocs[os.getpid()] = pymupdf.open(pdf)
        _progress(f"page {pno + 1} ({pages.index(pno) + 1}/{len(pages)}): analysing")
        event("analysis", page=pno + 1, step=pages.index(pno) + 1, steps=len(pages),
              saved=bool(cache is not None and cache.present([pno], 0, joins)))
        res, recs = analysis.analyse_one(d_, pno, dpi, 0, ocr=True, bar_edits=bar_edits,
                                         cache=cache, joins=joins)
        _progress_end()
        return consume(res, recs)

    # same analysis as detect, OCR included: printed bar numbers and
    # bracketed labels must be removed in build exactly as in detect
    outs = parallel.fork_map(page_task, todo, jobs)
    try:
        for k_, pno in enumerate(pages):
            if pno in todo_set:
                if jobs > 1:
                    _progress(f"page {pno + 1} ({k_ + 1}/{len(pages)}): waiting for its worker")
                ap_, ag_, ids_ = next(outs)
                if jobs > 1:
                    _progress_end()
            else:
                ap_, ag_, ids_ = consume(None, [{"id": sid, "staves": []}
                                                for sid in ids_by_page.get(pno, [])])
            seen.extend(ids_)
            for p_, v_ in ap_.items():
                part_strips[p_].extend(v_)
            for g_, v_ in ag_.items():
                group_strips[g_].extend(v_)
    finally:
        outs.close()
    if jobs > 1:
        _note(f"workers: {jobs}; {worker_memory()} "
              f"(estimate for the worker count: {worker_gb:.1f} GB)")
    t_render = time.monotonic()
    _note(f"analysis took {t_render - t_analysis:.0f} s")
    if seen != [s["id"] for s in lay["systems"]]:
        _die("systems differ from layout", f"Run: partitor detect {pdf} --force")
    if _counts["fail"]:
        return _summary(start)

    # part_strips / group_strips keep the raw items (Strip | RestRun); the rest
    # lines are made in emit, in the render worker of the part
    _head("Parts")
    event("stage", text="Writing the parts")
    # library: parts_dir is parts.new/ of the item (run_build swaps it). --out mode (0.56.0): the
    # same here; a build that fails or is stopped leaves parts/ as it was.
    staged = not getattr(a, "parts_dir", None)
    if staged:
        recover_parts(out)
        parts_dir = out / PARTS_NEW
        shutil.rmtree(parts_dir, ignore_errors=True)    # left by a build that was stopped
    else:
        parts_dir = Path(a.parts_dir)
    parts_dir.mkdir(exist_ok=True)
    if staged:                                   # library: the item folder is said once, at the end
        _note(f"files in {out / 'parts'}")
    tail = getattr(a, "tail", "") or ""       # library: -<piece>--<id>
    lines_dir = Path(a.lines_dir) if getattr(a, "lines_dir", None) else None   # library: lines.new
    if lines_dir is not None:
        lines_dir.mkdir(exist_ok=True)
    if opts.get("large") == "on" and opts["paper"] not in LARGE:
        _note(f"large copy: skipped (paper {opts['paper']} is already 11x17)")
    LAST_BUILD.clear()
    meta = {k: lay.get(k, "") for k in ("title", "subtitle", "composer", "composer_short")}

    amb_data = {k: lay.get(k) for k in ("parts", "systems", "ambitus", SKIP_KEY, "layout")}
    refresh_ambitus(amb_data)
    # group members need their ambitus also when not extracted on their own
    amb_all = {**amb_data, SKIP_KEY: [], "ambitus": dict(amb_data.get("ambitus") or {})}
    refresh_ambitus(amb_all)

    def emit(name: str, strips: list, num: int, extra: dict, opts: dict = opts,
             group: bool = False) -> dict:
        # -> the record of the part for `built` (a worker returns it to the
        # parent; LAST_BUILD is filled there, in part order)
        # per-part layout (layout.parts) over the item layout; command-line
        # options (already in opts) are not overridden
        own = {k: v for k, v in (plays.get(name) or {}).items()
               if k in LAYOUT_DEFAULTS and k not in cli_set}
        if own:
            opts = own_opts(name)
            _note(f"{name}: own layout " + " ".join(f"{k}={v}" for k, v in own.items()))
        # the multi-bar rest lines (they print nothing; find_prefixes is the cost)
        strips, tacets, n_mvt = apply_tacet(lines.fill_rests(strips, opts), {**opts, "tacet": "off"} if group else opts)   # "Tacet" for a movement of rests only
        strips = merge_rest_bars(strips, opts)
        if group:
            for s_ in strips:
                if s_.rest_src is not None:
                    s_.bracket = True  # a group's rest line keeps the system bracket
                                       # (operator request 2026-10-25: it had none)
        else:
            strips = coalesce_rest_lines(strips, opts)
        cue_here = cue_specs.get(name) or []
        if cue_here:
            pre_c = find_prefixes(strips)
            starts_c = [p_[0] if p_ is not None else (s_.rest_src[1] if s_.rest_src is not None
                                                     else cueplace.guess_music_x(s_))
                        for p_, s_ in zip(pre_c, strips)]
            srcs_c = {}
            for sp_ in cue_here:
                if sp_.src and sp_.src not in srcs_c:
                    items_ = part_strips[sp_.src]
                    real_ = [x for x in items_ if isinstance(x, Strip)]
                    pre_s = find_prefixes(real_) if real_ else []
                    srcs_c[sp_.src] = (items_, {id(x): (q[0] if q is not None
                                                        else cueplace.guess_music_x(x))
                                                for x, q in zip(real_, pre_s)})
            strips, cue_w = cueplace.apply_cues(strips, starts_c, cue_here, srcs_c, name)
            for w_ in cue_w:
                _warn(f"cue:  {w_}")
        plan_src = None
        glab = opts.get("group_labels", "all")
        plan_lbl = (label_column(strips, strips[0].sp, extra.get("ambitus_map"), extra.get("short_map"), glab)
                    if lines_dir is not None and extra.get("members") else 0.0)
        if lines_dir is not None:             # the lines as the plan command needs them (before justify),
            try:                              # with the lines a cue splits off (CUE-1)
                plan_src = read_source(strips, opts, dpi, label_px=plan_lbl).to_dict()
            except Exception as e:            # noqa: BLE001  (plan data never stops a build)
                _warn(f"plan data:  {name}: {e}")
        h_max = 4.0 * staff_sp(strips) * 72.0 / dpi * fit_scale(strips, dpi, opts) * 25.4 / 72.0
        h_width = 4.0 * staff_sp(strips) * 72.0 / dpi * fit_scale(
            strips, dpi, {**opts, "scale": 1e9}) * 25.4 / 72.0   # page width only
        group = bool(extra.get("members"))
        # one line width, indent, labels: before the layout choice (labels
        # widen the lines)
        lw = None                         # ledger: the lines stretch up to 1.35 times (P-046)
        if opts.get("paper") in config.SIZE_FIRST:
            lw = ledger_width(strips, dpi, opts, label_column(strips, strips[0].sp, extra.get("ambitus_map"),
                                                              extra.get("short_map"), glab) if group else 0.0)
        strips = finish_lines(strips, name, group, extra.get("ambitus"),
                              extra.get("ambitus_map"), extra.get("short_map"), width=lw, group_labels=glab)
        if cue_here:                      # at the final width: justify would smear a cue
            strips, cue_w = cueplace.draw_cues(strips)
            for w_ in cue_w:
                _warn(f"cue:  {name}: {w_}")
            if plan_src is not None:          # the height and pitch a cue adds (CUE-1)
                try:
                    plan_src = with_drawn_cues(plan_src, read_source(strips, opts, dpi, label_px=plan_lbl).to_dict())
                except Exception as e:        # noqa: BLE001  (plan data never stops a build)
                    _warn(f"plan data:  {name}: {e}")
        sc, g, n_est = choose_layout(strips, dpi, opts)
        o = {**opts, "scale": sc, "gap": g}
        # pins of `pages --move` (0.8.39): they hold for the lines they were made for only
        pin = (plays.get(name) or {}).get(PINS_KEY)
        pins_dropped = isinstance(pin, dict) and bool(pin.get("bars")) and pin.get("lines") != lines_sig(strips)
        if isinstance(pin, dict) and pin.get("bars") and not pins_dropped:
            o["_pins"] = list(pin["bars"])
        if sc < fit_scale(strips, dpi, opts) - 1e-6:
            _note(f"{name}: staff reduced to fit {n_est} page(s) (fewer page turns)")
        if opts.get("page_count") and n_est > opts["page_count"]:
            _warn(f"page-count:  {name}  (cannot fit {opts['page_count']} page(s) above "
                  f"{opts['min_staff_mm']} mm staff and gap {opts['gap_min']} sp)")
        h_px = 4.0 * staff_sp(strips)   # one staff, top line to bottom line, as measured
        h_mm = h_px * 72.0 / dpi * sc * 25.4 / 72.0
        fn = parts_dir / (part_file_name(num, name, tail) if tail
                          else f"{num:02d}-{file_part_name(name)}.pdf")
        n = render_part(name, strips, {**meta, **extra}, dpi, o, fn)
        tl = LAST_RENDER.get("turns") or []
        nbad = count_bad_turns(tl, o)
        if (o.get("turns", "any") == "rest" or o.get("foldouts") == "on") and nbad:
            _warn(f"turn-while-playing:  {name}  " + "; ".join(
                turn_where(t) for t in tl
                if not t["resting"] and not t.get("movement"))
                  + "  (no rest to turn in; set breaks or accept)", help="turn.playing")
        if lines_dir is not None:
            save_lines(lines_path(lines_dir, name), name, dpi, {**meta, **extra}, o, strips, plan_src)
        big = large_copies(fn, opts)
        rec = {"part": name, "pages": n,
               "width_mm": round(h_width, 2),
               "content_pages": LAST_RENDER.get("content", n),
               "title_page": bool(LAST_RENDER.get("title_page")),
               "staff_mm": round(h_mm, 2),
               "staff_max_mm": round(h_max, 2), "gap": round(g, 2),
               "turns": len(tl), "bad_turns": nbad,
               "file": fn.name, **big,
               **({"tacet": tacets, "movements": n_mvt} if tacets else {}),
               **({"foldout": LAST_RENDER["foldout"], "foldouts": LAST_RENDER["foldouts"],
                   "flaps": LAST_RENDER["flaps"], "assemble": LAST_RENDER["assemble"]} if LAST_RENDER.get("foldout") else {}),
               **({"assemble": LAST_RENDER["assemble"]} if LAST_RENDER.get("assemble") and not LAST_RENDER.get("foldout") else {}),
               **({"group": True} if extra.get("members") else {}),
               **({"pins_dropped": True} if pins_dropped else {})}
        _ok(f"{name}:  {len(strips)} systems  {n} page(s)  staff {h_mm:.1f} mm  "
            f"gap {g:.2f} sp  -> {fn.name}")
        if rec.get("foldout"):
            _note(f"{name}: {sheet_text(opts['paper'], rec['foldouts'])}: print and assemble as in "
                  f"{rec['assemble']}")
        return rec

    # the steps in part order: messages, and the parts to render (one worker
    # each when jobs > 1; the numbers NN are those of all parts, also when only
    # some are built)
    _font_warning()
    render.logo_check(opts)      # one warning for the build, before the workers fork
    steps: list[tuple] = []
    for num, (part, strips) in enumerate(part_strips.items(), 1):
        if only and part not in only:
            continue
        if part in skip:
            steps.append(("skip", f"part:  {part}  (not extracted)"))
        elif not any(isinstance(x, Strip) for x in strips):
            mapped = any(part in (sr.get("map") or []) for sr in lay["systems"])
            idle_all = mapped and any(isinstance(x, RestRun) for x in strips)   # a staff in the source, idle in every system
            tac = None if mapped and not idle_all else whole_piece_tacet(part, part_strips, own_opts(part))
            if tac is not None:        # a part that plays nowhere (no staff, or idle in every system): one page "Tacet"
                steps.append(("emit", part, tac, num, {"ambitus": ambitus_for(amb_data, part)}, False))
            else:
                steps.append(("warn", f"part:  {part}  ({why_no_part(strips)})"))
        else:
            steps.append(("emit", part, strips, num, {"ambitus": ambitus_for(amb_data, part)},
                          False))
    for gi, (gname, strips) in enumerate(group_strips.items(), len(part_strips) + 1):
        if only and gname not in only:
            continue
        if not any(isinstance(x, Strip) for x in strips):
            steps.append(("warn", f"group:  {gname}  (none of its parts is mapped)"))
        else:
            steps.append(("emit", gname, strips, gi,
                          {"members": " · ".join(groups[gname]),
                           "ambitus_map": {p_: ambitus_for(amb_all, p_) for p_ in groups[gname]},
                           "short_map": {p_: plays[p_]["short"] for p_ in groups[gname]
                                         if (plays.get(p_) or {}).get("short")}},
                          True))
    emits = [st_ for st_ in steps if st_[0] == "emit"]
    rjobs = job_count(getattr(a, "jobs", None), RENDER_WORKER_GB, len(emits))
    if rjobs > 1:
        _note(f"rendering {len(emits)} part(s) with {rjobs} worker(s)")

    def render_task(i: int) -> dict:
        _, name_, strips_, num_, extra_, group_ = emits[i]
        with prefixes.prefix_session():          # one part: its lines are compared once
            return emit(name_, strips_, num_, extra_, group=group_)

    results = parallel.fork_map(render_task, range(len(emits)), rjobs)
    try:
        for st_ in steps:
            if st_[0] == "skip":
                _skip(st_[1])
            elif st_[0] == "warn":
                _warn(st_[1])
            else:
                LAST_BUILD.append(next(results))
    finally:
        results.close()
    if rjobs > 1:
        _note(f"workers: {rjobs}; {worker_memory()} "
              f"(estimate for the worker count: {RENDER_WORKER_GB:.1f} GB)")
    _note(f"rendering took {time.monotonic() - t_render:.0f} s")
    if staged and LAST_BUILD and not _counts["fail"]:
        swap_parts(out)
        shutil.rmtree(out / PARTS_PREV, ignore_errors=True)    # --out mode keeps one set
    elif staged:
        _note(f"parts:  parts/ is unchanged; this build is in {PARTS_NEW}/ (removed at the next build)")
    return _summary(start, quiet=not staged)


def _engine_step(fn, ns: argparse.Namespace) -> int:
    """Run one engine command in-process with fresh counters; _die
    (SystemExit) becomes exit code 1."""
    _reset_counts()
    try:
        return fn(ns)
    except SystemExit as e:
        return int(e.code or 1) if not isinstance(e.code, str) else 1


def run_detect(item: Path, pages: str | None, title: str, composer: str,
               parts: str = "", jobs: str | None = None) -> int:
    """Run detect for an item (jobs: workers, a number or auto; None = PARTITOR_JOBS)."""
    ns = argparse.Namespace(pdf=str(item_file(item, "source.pdf")), pages=pages,
                            parts=parts, title=title, subtitle="", composer=composer,
                            dpi=400, out=str(item),
                            page_header_sp=libsettings.default_header_sp(library_root()) or PAGE_HEADER_SP,
                            force=True, layout_name=score_name(item), jobs=jobs)
    sf = item_file(item, SCORE_FILE)
    before = load_item(item) if sf.is_file() else {}
    rc = _engine_step(cmd_detect, ns)
    # detect rewrites score.yaml: the item keys go back, also on failure
    if sf.is_file() and before:
        data = load_item(item)
        head = {k: before[k] for k in ("id", "slug", "created", "source") if k in before}
        lay_ = dict(data.get("layout") or {})
        keys_ = {k: (before.get("layout") or {})[k] for k in ("ambitus", "tacet")     # the keys of a new piece
                 if (before.get("layout") or {}).get(k) and k not in lay_}            # (ambitus 0.61.0, tacet 1.0.0)
        if keys_:
            data["layout"] = {**lay_, **keys_}
            save_item(item, {**head, **data})
        elif any(k not in data for k in head):
            save_item(item, {**head, **data})
    return rc


def run_build(item: Path, only: list[str] | None = None, jobs: str | None = None) -> int:
    """Build into parts.new/; only a build that succeeded replaces parts/
    (the old set stays in parts.prev/ until the next success). Before 0.3.0-dev.32
    the old parts were deleted first: a crash left none.

    only: the parts and groups to build (names, see parse_parts); the other
    parts keep their files, which are copied into the new set. A set that
    cannot keep them (partial_blocker) is built whole. jobs: workers, a
    number or auto."""
    recover_parts(item)
    data = load_item(item)
    iid = item_id(item)
    tail = f"-{piece_tag(data.get('composer', ''), data.get('title', ''))}--{iid}"
    if only:
        why = partial_blocker(item, data, only, tail)
        if why:
            _warn(f"rebuild:  all parts are built, not only {', '.join(only)}: {why}")
            only = None
    stage = item / PARTS_NEW
    shutil.rmtree(stage, ignore_errors=True)            # left by a build that was killed
    lstage = item / LINES_NEW
    shutil.rmtree(lstage, ignore_errors=True)
    ns = argparse.Namespace(pdf=str(item_file(item, "source.pdf")), pages=None,
                            out=str(item), layout_name=score_name(item), tail=tail,
                            parts_dir=str(stage), lines_dir=str(lstage), only=only, jobs=jobs)
    for key in LAYOUT_DEFAULTS:
        setattr(ns, key, None)
    rc = _engine_step(cmd_build, ns)
    if rc == 0 and LAST_BUILD and stage.is_dir():
        data = load_item(item)
        new = [dict(r) for r in LAST_BUILD]
        if only:
            try:
                new += keep_other_parts(item, data, stage, only)
            except OSError as e:
                shutil.rmtree(stage, ignore_errors=True)
                _fail(f"build:  the other parts could not be kept ({e}); parts/ is unchanged")
                event("built", folder=item.name, rc=1)
                return 1
            order = {nm: i for i, (_, nm) in enumerate(build_names(data))}
            new.sort(key=lambda r: order.get(r["part"], len(order)))
        swap_parts(item)
        keep_lines(item)
        _note(f"parts:  the set before is kept in {PARTS_PREV}/ until the next good build")
        data = load_item(item)
        for r in new:
            if r.pop("pins_dropped", False):
                set_pins(data, r["part"], [])
                _note(f"pages:  {r['part']}: the systems changed, so the page ends kept by "
                      "`pages --move` (pins) are dropped; your breaks stay")
        if only:
            left = [x for x in data.get("pending") or []
                    if not any(x.startswith(f"{nm}:") for nm in only)]
            if left:
                data["pending"] = left
                _warn(f"not built in the other parts: {', '.join(left)}")
            else:
                data.pop("pending", None)
        else:
            data.pop("pending", None)
        data["built"] = {"date": time.strftime("%Y-%m-%d %H:%M"), "parts": new}
        save_item(item, data)
    elif rc == 0:
        shutil.rmtree(stage, ignore_errors=True)        # nothing was built
    elif stage.is_dir():
        _warn(f"parts:  the build did not finish: parts/ is unchanged; "
              f"the partial set is in {PARTS_NEW}/ (removed at the next build)")
    event("built", folder=item.name, rc=rc)
    return rc


def build_report(item: Path) -> None:
    """The parts not built in this run (kept from before): the lines of the built ones are in the
    build output above."""
    data = load_item(item)
    shown = {r["part"] for r in LAST_BUILD}
    for r in (data.get("built") or {}).get("parts", []):
        if r["part"] in shown:
            continue
        print(f"     {r['part']}: {r['pages']} p  staff {r['staff_mm']:.1f} mm  "
              f"gap {r['gap']:.1f} sp")


def _rebuild_report(item: Path, before: dict | None, only: list[str] | None = None,
                    jobs: str | None = None) -> int:
    rc = run_build(item, only, jobs)
    _reset_counts(keep_warnings=True)               # the build's warnings stay in the last verdict
    data = load_item(item)
    if rc:
        _fail("build:  failed (see above)")
        return 1
    _ok(f"rebuilt:  {item_line(item, data)}")
    if before and before.get("parts"):
        c0 = max(p.get("content_pages", p["pages"]) for p in before["parts"])
        c1 = max(p.get("content_pages", p["pages"]) for p in data["built"]["parts"])
        if c1 != c0:
            _warn(f"pages of music:  {c0} -> {c1}  (page turns {turns(c0)} -> {turns(c1)})")
    build_report(item)
    _note(f"parts:  {item / 'parts'}")
    return 0

