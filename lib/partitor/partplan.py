# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Nathan Wilkes
"""Part planning: the options of a part (paper, staff size) with their page turns.

For `partitor plan` (DESIGN.md §5.8). The saved lines of a part (as the build makes
them, not cut: a line that is wider than the text at a size rules that size out) are
set at each staff size on each paper and handed to turnplan. Nothing is analysed or drawn: a table of options
in a fraction of a second. A build confirms the numbers."""
from __future__ import annotations

import dataclasses
import math
from dataclasses import dataclass, field

from .config import PAPER
from .render import (LARGE, RUN_HEAD, TITLE_BAND, flat_ok, fold_sides, line_spans, page_box, section_start,
                     staff_sp, turns,
                     usable_width)
from .strips import pitch_at, pitch_terms
from .turnplan import Boundary, Costs, Plan, plan_turns

SIZES = (8.0, 7.5, 7.0, 6.5, 6.0, 5.5, 5.0)     # staff heights tried (mm)
JUSTIFY_SHARE = 0.93        # share of a saved (justified) line that is music: an estimate (old saved lines)
SOURCE_FORMAT = 1
SLACK_PAGES = 2             # `plan N` sets the page budget this much above the plan


@dataclass(frozen=True)
class Option:
    """One row of the table: a paper and a staff size, and what the planner makes of it."""
    paper: str
    staff_mm: float
    ok: bool                # False: a line is wider than the text at this size
    note: str = ""
    pages: int = 0          # content pages (faces; a flap counts)
    title_page: bool = False
    plan: Plan | None = None
    n: int = 0              # row number, from 1
    lost: tuple = ()        # manual breaks (bar numbers) that end no line at this size: not in the estimate
    gap: float = 0.0        # the gap the build would choose at this size (staff spaces, 0.8.43)

    @property
    def folds(self) -> int:
        return self.plan.folds if self.plan else 0

    @property
    def counts(self) -> dict:
        return self.plan.counts() if self.plan else {}

    @property
    def playing(self) -> int:
        return self.plan.playing if self.plan else 0


@dataclass
class Source:
    """The lines of a part as the planner sees them."""
    dpi: int
    sp: float
    lines: list = field(default_factory=list)       # one dict per line
    exact: bool = True      # False: read from saved (justified) lines: an estimate
    label_px: float = 0.0   # the label column a group's lines get after the cut (px)

    def to_dict(self) -> dict:
        return {"format": SOURCE_FORMAT, "dpi": self.dpi, "sp": self.sp, "lines": self.lines,
                "label_px": self.label_px}

    @classmethod
    def from_dict(cls, d: dict) -> "Source":
        if not isinstance(d, dict) or d.get("format") != SOURCE_FORMAT:
            raise ValueError("plan data from another partitor: rebuild the part")
        return cls(int(d["dpi"]), float(d["sp"]), list(d["lines"]), label_px=float(d.get("label_px", 0.0)))


def read_source(strips: list, opts: dict, dpi: int, share: float = 1.0, label_px: float = 0.0) -> Source:
    """read_source -> Source: per line its pitch, height, width, rest bars, movement start and
    first and last bar. share: the part of a line's width that is music: 1.0 for the lines of a
    build (before they are justified), JUSTIFY_SHARE for saved lines. label_px: the label column
    of a group."""
    terms = pitch_terms(strips, opts)
    pit = [pitch_at(t, opts["gap"]) for t in terms] + [0.0]
    src = Source(dpi, staff_sp(strips), exact=share >= 1.0, label_px=float(label_px))
    spans = line_spans(strips)
    for i, s in enumerate(strips):
        rest = s.rest_src[2].bars if s.rest_src is not None else 0
        src.lines.append({"rest": rest, "rin": int(s.rest_in), "rout": int(s.rest_out),
                          "movement": bool(s.movement), "pit": float(pit[i]),
                          "pt": list(terms[i]) if i < len(terms) else None,     # pitch terms: the pitch at any gap (0.8.43)
                          "sec": bool(section_start(s)),                         # a rehearsal letter opens it (0.8.43)
                          "top": float(s.staff_top), "h": float(s.img.shape[0]),
                          "whole": s.img.shape[1] * share,
                          "span": list(spans[i]) if spans[i] and spans[i][1] is not None else None})   # first and last bar
    return src


def with_drawn_cues(before: dict, drawn: dict) -> dict:
    """with_drawn_cues -> the plan data of a part with cues (CUE-1): the height, staff top and
    pitch terms of each line as the build lays it out, after its cues are drawn (a cue and its
    voice name add room above a line, and ink that sets the pitch), with the width of each line
    and its bars from `before` (read before justify, as `whole` must be). Both are
    Source.to_dict(); a different number of lines keeps `before`."""
    if len(drawn.get("lines") or []) != len(before.get("lines") or []):
        return before
    out = {**drawn, "lines": []}
    for d, b in zip(drawn["lines"], before["lines"]):
        out["lines"].append({**d, "whole": b["whole"], "span": b["span"]})
    return out


def _pieces(src: Source, width_px: float):
    """_pieces -> (pieces, too wide): one piece per line (lines are not cut); too wide: (line,
    width) of the first music line wider than width_px, else None. A piece: (source line, True,
    bars of a merged rest at its start, at its end, number of its last bar or None when the saved
    data cannot say: a manual break after that bar ends a page there)."""
    out, wide = [], None
    for i, ln in enumerate(src.lines):
        if not ln["rest"] and ln["whole"] > width_px:
            wide = wide or (i, ln["whole"])
        out.append((i, True, ln.get("rin", 0), ln.get("rout", 0), (ln.get("span") or [None, None])[1]))
    return out, wide


def line_pitch(ln: dict, gap: float) -> float:
    """line_pitch -> the pitch after a saved line at `gap`: from its pitch terms (plan data of
    0.8.43 on), else the pitch saved at the gap of the build (older plan data)."""
    pt_ = ln.get("pt")
    return pitch_at(tuple(pt_), gap) if pt_ else float(ln["pit"])


def gap_list(opts: dict) -> list[float]:
    """gap_list -> the gaps the build tries, widest first: `gap` down to `gap_min` in steps of
    0.25 (render.choose_layout)."""
    g, lo, out = float(opts["gap"]), float(opts.get("gap_min", opts["gap"])), []
    while g >= lo - 1e-9:
        out.append(g)
        g -= 0.25
    return out or [float(opts["gap"])]


def estimate(src: Source, opts: dict, paper: str, staff_mm: float,
             costs: Costs | None = None) -> Option:
    """estimate -> Option for one paper and the staff height (mm) the part is printed at. A group
    gets its label column beside the lines. Every line must fit the text width beside it; else
    the size is ruled out. The gap is chosen as the build chooses it (§5.2, 0.8.43): the fewest
    page turns at `gap_min`, then the widest gap with that many turns. costs: the turn costs of
    the planner (default: those of fold-out parts, which `plan N` sets; render.plan_costs gives
    those of a build)."""
    sp, dpi = src.sp, src.dpi
    s1 = staff_mm * dpi / (4.0 * sp * 25.4)             # scale of the printed staff
    ov = {**opts, "paper": paper, "scale": s1}
    pw, ph = PAPER[paper]
    usable = usable_width(ov, pw)
    room = usable - src.label_px * 72.0 / dpi * s1       # the text width beside the label column
    if room <= 0.0:
        return Option(paper, staff_mm, False, "the label column is wider than the text")
    k1 = 72.0 / dpi * s1
    pieces, wide = _pieces(src, room / k1)
    if wide is not None:
        i, w = wide
        sp_ = src.lines[i].get("span")
        bars = (f" (bar {sp_[0]})" if sp_[0] == sp_[1] else f" (bars {sp_[0]}-{sp_[1]})") if sp_ else ""
        return Option(paper, staff_mm, False,
                      f"system {i + 1} is too wide: {w * k1 / 72.0 * 25.4:.0f} mm of music{bars}, "
                      f"the text is {room / 72.0 * 25.4:.0f} mm")
    n = len(pieces)
    L = [src.lines[p[0]] for p in pieces]
    _, _, mt, mb = page_box(ov, 0, False)

    def height(k: float, gap: float):
        cum = [0.0]
        for ln in L:
            cum.append(cum[-1] + line_pitch(ln, gap))

        def h(i: int, j: int) -> float:
            last = L[j - 1]
            return (L[i]["top"] + (cum[j - 1] - cum[i]) - last["top"] + last["h"]) * k
        return h

    bounds = [Boundary()] + [
        Boundary(rest_bars=max(L[j - 1]["rest"], L[j]["rest"], pieces[j - 1][3], pieces[j][2]),
                 movement=bool(pieces[j][1] and L[j]["movement"]),
                 section=bool(pieces[j][1] and L[j].get("sec"))) for j in range(1, n)]
    want = {int(b) for b in opts.get("breaks") or []}
    at = {j for j in range(1, n) if pieces[j - 1][4] in want}          # a manual break after a bar ends a page
    lost = tuple(sorted(b for b in want if not any(p[4] == b for p in pieces[:-1])))
    forced = tuple(sorted(set(opts.get("_breaks") or []) | at))
    fold = (paper in LARGE and opts.get("duplex", "auto") != "off"
            and (costs is None or opts.get("foldouts") == "on"))        # the build: fold-outs only when on

    def plan(title: bool, k: float, gap: float) -> Plan:
        band = RUN_HEAD if title else TITLE_BAND
        return plan_turns(n, height(k, gap), ph - mt - mb - RUN_HEAD, bounds,
                          avail_first=ph - mt - mb - band, title_page=title,
                          allow_fold=fold, forced=forced, fold_sides=fold_sides(opts),
                          flat=flat_ok(opts), costs=costs)
    def at(gap: float) -> tuple[Plan, bool]:
        best, title = plan(False, k1, gap), False
        if opts.get("title_page", "auto") == "auto" and best.pages >= 3:
            tp = plan(True, k1, gap)
            if tp.pages >= 3 and tp.cost <= best.cost:
                best, title = tp, True
        return best, title

    gaps = gap_list(opts)
    least = turns(at(gaps[-1])[0].pages)
    gap = next(g for g in gaps if turns(at(g)[0].pages) == least)
    best, title = at(gap)
    return Option(paper, staff_mm, True, "", best.pages, title, best, lost=lost, gap=gap)


def options(src: Source, opts: dict, papers: tuple, sizes: tuple = SIZES,
            floor_mm: float = 5.0) -> list[Option]:
    """options -> numbered Options, one per paper and staff size (largest staff
    first, then paper), sizes below `floor_mm` left out."""
    out, n = [], 0
    for s in sizes:
        if s < floor_mm - 1e-9:
            continue
        for p in papers:
            n += 1
            o = estimate(src, opts, p, s)
            out.append(dataclasses.replace(o, n=n))
    return out


def as_built(o: Option, built: dict, lay: dict) -> bool:
    """as_built -> True when row o is the layout of the last build (the `*` mark, 0.8.43): the same
    paper, a staff within 0.25 mm, a layout that can be made, and no fold-out when `foldouts` is
    not on."""
    return (o.paper == (lay.get("paper") or "letter")
            and abs(o.staff_mm - float(built.get("staff_mm", 0))) <= 0.25
            and o.ok
            and (lay.get("foldouts") == "on" or o.folds == 0))


def best_rows(rows: list[Option]) -> set[int]:
    """best_rows -> the numbers of the best row of each paper: the fewest turns while playing,
    then the largest staff, then the fewest fold-outs, then the fewest pages."""
    out = set()
    for paper in dict.fromkeys(o.paper for o in rows):
        ok = [o for o in rows if o.paper == paper and o.ok]
        if ok:
            out.add(min(ok, key=lambda o: (o.counts.get("bad", 0) + o.counts.get("bridge", 0),
                                           -o.staff_mm, o.folds, o.pages)).n)
    return out


def set_pairs(name: str, o: Option) -> list[str]:
    """set_pairs -> the `set` pairs that make a build follow option o: the
    paper, the largest staff, the planner (fold-outs) and a page budget with some room."""
    cap = math.ceil(o.staff_mm * 100.0 - 1e-6) / 100.0
    pairs = [f"{name}:paper={o.paper}", f"{name}:max_staff_mm={cap:g}", f"{name}:foldouts=on",
             f"{name}:pages={min(99, max(1, o.pages + SLACK_PAGES))}"]
    return pairs


STRIP_LINE = "no turn falls in a rest: a long strip lays the pages side by side"


def strip_hint(opts_list: list) -> bool:
    """strip_hint -> True when no option has a turn in a rest (P-057): every option turns while
    the part plays or at a section, so `plan` offers a long strip."""
    usable = [o for o in opts_list if o.ok]
    return bool(usable) and all(sum(o.counts.values()) > 0 and not o.counts.get("rest", 0)
                                and not o.counts.get("rest1", 0) for o in usable)
