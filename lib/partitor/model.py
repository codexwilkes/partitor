# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Nathan Wilkes
"""Data classes: Staff, PageResult, Strip, RestRun."""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    import numpy as np


@dataclass
class Staff:
    page: int
    idx: int              # index on page, top first
    lines: list[float]    # 5 line centre rows (px)
    x0: int
    x1: int
    system: int = -1      # global system index
    label: str = ""       # OCR / text-layer label
    clef: str = "?"       # clef signature: G, F, C3, C4, ... or ?
    brace: int = -1       # bracket group id on the page
    steps: tuple | None = None   # (lowest, highest, x low, x high, bar index low, bar index high)
    sp: float = 0.0       # staff space of this staff when it differs from the page's (0: the page's; 0.8.52)
    thick: int = 0        # staff line thickness of this staff (0: the page's)
    loose_heads: int = 0  # noteheads read without the ledger-line rule (stemless notes; build.staff_is_empty)
    x0_found: int = -1    # start as found by detect_staves, before extend_starts (-1: not known)
    ending: bool = False  # noteheads in the last bar of the system (the parts that go on; mapping)
    ext: tuple | None = None     # ([[step, x, bar index], ...] lowest first, [...] highest first): the
                                 # top 3 distinct steps on each side, one place each (clef.staff_ext)
    ledger: tuple = (0, 0)       # heads at step -2 and 10: with the ledger-line rule, without it

    @property
    def top(self) -> float:
        return self.lines[0]

    @property
    def bottom(self) -> float:
        return self.lines[-1]


@dataclass
class PageResult:
    page: int
    shape: tuple[int, int]
    sp: float                 # staff space incl. line (px)
    thick: int                # staff line thickness (px)
    skew: float               # degrees applied
    dewarp: float             # max vertical correction (px)
    staves: list[Staff]
    systems: list[list[Staff]]
    owner: np.ndarray         # int32 per pixel owner, OWN_NONE where white
    review: list[tuple[int, int, int, int, str]] = field(default_factory=list)
    gate: list[str] = field(default_factory=list)       # safety failures
    gate_boxes: list[tuple[int, int, int, int]] = field(default_factory=list)
    discard: dict[int, int] = field(default_factory=dict)
    ink_px: int = 0
    title: str = ""
    composer: str = ""        # right-aligned text line under the title
    music: bool = True
    barlines: dict[int, list[int]] = field(default_factory=dict)   # system -> x
    anchors: dict[int, list[tuple[int, int]]] = field(default_factory=dict)
    weak: dict[int, list[int]] = field(default_factory=dict)       # system -> x of its barlines without a stroke through a gap
    maybe: dict[int, list[int]] = field(default_factory=dict)      # system -> x of possible barlines (not counted)
    num_boxes: dict[int, list[tuple[int, int, int, int]]] = field(default_factory=dict)
    # system -> boxes of printed mid-line bar numbers (kept as ink)
    courtesy: set[int] = field(default_factory=set)  # systems with a warning sign after the last barline
    restart: set[int] = field(default_factory=set)  # systems that start a movement
    tempo: dict[int, list[tuple[int, int, int, int, str]]] = field(default_factory=dict)
    # system -> tempo marks above its top staff: box and text (tempo.is_tempo_mark)
    tempo_own: dict = field(default_factory=dict)
    # system -> per tempo mark, the lower staves (positions in the system) that print it too
    ends: dict[int, list[tuple[int, str]]] = field(default_factory=dict)
    # system -> (x, "final" or "double") of its final and double barlines
    head_rows: list[tuple[int, int, int, int, str]] = field(default_factory=list)
    # rows of text above the first staff of the page: box and text (headmarks)
    mensur: dict[int, list[int]] = field(default_factory=dict)  # system -> dotted bar x
    repeats: dict[int, list[tuple[int, str]]] = field(default_factory=dict)
    unseen: list[tuple[float, float]] = field(default_factory=list)   # (first, last line row) of ruled staves no accepted staff explains (the gate)


# =============================================================================
# Strips
# =============================================================================
@dataclass
class Strip:
    img: np.ndarray       # bool ink, cropped
    staff_x0: int         # x of staff start inside img
    staff_top: int        # row of first staff line inside img
    staff_bottom: int     # row of last staff line inside img
    sp: float
    hdr: np.ndarray       # bool, header part of img (same shape)
    bar_no: int | None = None   # number printed at the line start
    bar_raise: float = 1.0      # least baseline height above the staff, sp
    bar_size: float = 2.0       # number size, sp
    rest_bar: str = "engraved"   # H-bar look of a multi-bar rest (REST_BAR_STYLES in hbars)
    marks: list = field(default_factory=list)   # [(x in img, letter)] rehearsal marks
    movement: bool = False      # starts a movement (extra space above)
    bracket: bool = False       # group score: draw a bracket at the left
    bars_x: list = field(default_factory=list)   # barline x in img (rest merge, justify, cues)
    bar_nums: list = field(default_factory=list) # number of each bar
    ends_at_bar: bool = False   # the line ends at a barline
    courtesy: bool = False      # a warning sign stands after the last barline
    bars_why: str = ""          # why a group line has no barlines (kept in saved lines)
    end_gap_sp: float = -1.0    # staff end minus last barline, in sp (-1: no barline)
    num_mask: np.ndarray | None = None  # ink of printed mid-line bar numbers (same shape)
    rest_label: tuple | None = None     # (x centre in img, text): multi-bar rest count
    rest_labels: list = field(default_factory=list)  # [(x centre in img, text, rows below the top line of its staff)]: counts of merged rest bars inside the line, one per staff
    rest_counts: list = field(default_factory=list)  # per bar (parallel to bars_x): bars of rest-only music it holds (0: it has notes)
    rest_in: int = 0            # bars of a merged rest at the start of the line (the player rests after a turn here)
    rest_out: int = 0           # bars of a merged rest at the end of the line (the player rests at a turn after it)
    rest_src: tuple | None = None       # (src, cw, RestRun): to rebuild at another width
    line_sp: float = 0.0        # measured distance of the staff lines (px, sub-pixel; 0: sp). Printed sizes use it
    indent: int = 0             # px left of the staff start kept free (first line, labels)
    name_label: str | None = None       # full part name in the indent (small caps)
    staff_labels: list = field(default_factory=list)  # [(name, top row, bottom row)] group staves
    n_staves: int = 0           # staves of a group line (0: one for each staff label)
    name_labels: list = field(default_factory=list)  # [(full name, top row, bottom row)] left of the ambitus (group first line, only when there is room)
    ambitus_marks: list = field(default_factory=list)  # [(x left, bottom-line row, clef, lo, hi, lo alt, hi alt)]
    finals: list = field(default_factory=list)   # [(bar index in bars_x, "final" or "double")]: a rest does not go past
    tempo_x: list = field(default_factory=list)  # [x in img] of the bars with a tempo mark: each starts its own rest
    cue_todo: list = field(default_factory=list)       # cues to draw once the line is final: [(CueImg, scale, bar number, label, prefix width px, fit_from, sync, (bar index, note) of align)] (cueplace)
    cue_labels: list = field(default_factory=list)     # [(x left, baseline row, font size px, text)]: the name of the voice above a cue (cueplace.draw_cue)
    cue_boxes: list = field(default_factory=list)      # [(x0, top row, x1, bottom row)] of each drawn cue: a bar number or rehearsal letter of the system stands below it
    heads: bool = False         # the analysis read a notehead on a staff of this line (systems[].steps); saved with the lines; a file from before says False (tacet)


@dataclass
class RestRun:
    """Bars of a part in systems where the source prints no staff for it
    (the part rests). Becomes a multi-bar rest line (make_rest_strip)."""
    bars: int
    first: int | None            # number of the first bar (None: unknown)
    movement: bool = False       # the run starts a movement
    header: tuple | None = None  # (bool img, dx from staff start, gap above staff), movement title
    mark: str | None = None      # rehearsal letter at the first bar of the run
    final: str = ""              # "final" or "double": the last bar ends a movement or a part of it
    tempo: list = field(default_factory=list)    # images of the tempo marks over its first bar
    timesig: tuple | None = None  # (mask, sp): the time signature the source prints at the start of the run (markcopy.timesig_ink)
    tacet: bool = False          # the part does not play in this movement: the word "Tacet", no staff (tacet.py)
