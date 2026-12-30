# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Nathan Wilkes
"""Tunables, TUNE, layout and score keys, defaults and name helpers."""
from __future__ import annotations

import hashlib
import re
import unicodedata
from pathlib import Path


# =============================================================================
# Analysis tunables (staff spaces unless stated)
# =============================================================================
BAND_MARGIN = 0.25        # staff band extends this far beyond outer lines
CLOSE_SP = 1.0            # gap component this near a staff belongs to it
CHAIN_SP = 1.0            # vertical reach for chaining (ledger stacks)
TEXT_ABOVE_FRAC = 0.6     # text in the upper 60% of a gap: staff above
TEXT_REVIEW_FRAC = 0.07   # |frac - TEXT_ABOVE_FRAC| below this: review
PAGE_HEADER_SP = 6.0      # above first staff, farther than this: discard
                          # (layout key page_header_sp overrides)
PAGE_FOOTER_SP = 6.0      # below last staff, farther than this: discard
FOOTER_TEXT_SP = 4.0      # nearer, from here: discard when the text is a footer
THIN_VERTICAL_SP = 0.6    # multi-staff component narrower than this: barline
BRACKET_MAX_SP = 6.0      # widest left bracket/brace
MAX_SKEW_DEG = 3.0
GROUP_GAP_SP = 1.5        # max horizontal gap inside one text line
SP_MIN_PX, SP_MAX_PX = 10, 70   # plausible staff space at 400 dpi (scaled)
TRACK_BANDS = 16          # vertical bands for staff tracking
NOISE_AREA_SP2 = 0.03     # components smaller than this (sp^2): noise
NOISE_WARN_FRAC = 0.005   # noise above this share of page ink: warning
DEWARP_MIN_PX = 1.5       # straighten when a staff bends more than this
LABEL_ABOVE_SP = 2.5      # label text this near above a staff start
EDGE_LEFT_SP = 0.3        # system window: staff ink left of start - this
EDGE_RIGHT_SP = 1.5       #   or right of the widest staff end + this is not
BRACKET_ZONE_SP = 2.0     #   music: bracket (this near the start) or edge
BARNUM_ZONE_SP = 4.5      # printed bar numbers: this far above the top line
PAPER_GUARD = 230         # local ink must be darker than this (flattened)

TUNE = {'page_header_sp': PAGE_HEADER_SP,   # set from layout / CLI
        'ocr_languages': 'eng'}             # tesseract languages of the analysis ('eng+deu'); libsettings.ocr_setup


def yaml_load(text: str):
    """yaml_load -> the data of a YAML text (safe: plain data only). The C loader of
    libyaml when PyYAML has it (0.8.35: 8 to 11 times faster on a score.yaml, the same
    data), else the pure-Python SafeLoader. Writing stays with yaml.safe_dump: the C
    emitter can format the text another way."""
    import yaml
    return yaml.load(text, Loader=getattr(yaml, "CSafeLoader", yaml.SafeLoader))

# Owner codes in the per-pixel owner image. Staff owners are 0..n-1.
OWN_NONE = -1             # must not remain after analysis
OWN_DISCARD = -2          # unclassified discard: must not occur (gate)
D_HEADER = -3             # page title / running header zone
D_FOOTER = -4             # footer zone (page number, copyright)
D_LABEL = -5              # instrument label (left of or above a staff)
D_BRACKET = -6            # bracket / brace at the system start
D_CONNECTOR = -7          # barline / bracket pixels inside a staff gap
D_EDGE = -8               # page-edge artefact (border, spine, corner)
D_NOISE = -9              # despeckled noise
D_NOMUSIC = -10           # page without accepted staves
D_BARNUM = -11            # printed bar number at a system start (replaced)
DUST_AREA_SP2 = 0.15      # a lone header speck below this area (sp^2) is noise
OWN_HEADER_BASE = 100000  # OWN_HEADER_BASE + global system index
DISCARD_NAMES = {OWN_DISCARD: "unclassified", D_HEADER: "header",
                 D_FOOTER: "footer", D_LABEL: "label", D_BRACKET: "bracket",
                 D_CONNECTOR: "connector", D_EDGE: "edge", D_NOISE: "noise",
                 D_NOMUSIC: "no-music", D_BARNUM: "bar-number"}
# Classes that may hide a missed staff: checked by the safety gate.
GATE_CLASSES = (OWN_DISCARD, D_HEADER, D_FOOTER, D_LABEL, D_EDGE, D_NOMUSIC)


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


# =============================================================================
# Layout file
# =============================================================================
LAYOUT_HELP = """\
# partitor layout file. Edit, then run: partitor build <score.pdf>
# page_header_sp: text above a page's first staff farther than this (staff
#   spaces) is discarded (page title, running header); nearer text (movement
#   title) is copied to every part. The analysis writes it; the build uses it.
#   For a library piece: set page_header_sp=N (the layout key goes before it).
# format, written_by, analysed_by: the stamp of the file (docs/SCORE-YAML.md).
# systems[].map: part per staff, top first. A part name twice = a two-staff
#   part. '-' drops a staff. '?' must be replaced before build; `suggest`
#   holds the best guess (copy it to `map` if it is right).
# systems[].weak: indexes (from 0) of the barlines the analysis found without
#   a stroke through the gaps between the staves, and not drawn at one x on every
#   staff: they may be a note stem, a digit or the edge of a clef (the proof
#   draws them orange, with a ?; not when no barline of the whole score has a stroke).
# systems[].maybe: [bar, percent of its width] of each uncertain barline: a
#   line on every staff with a sign close on one side (a new mensuration).
#   Not counted. systems[].tail: width after the last barline, staff spaces.
# systems[].bar: number of the first bar of the system (counted from the
#   barlines, checked against printed numbers). Computed: to correct it,
#   use bar_rules (below), not this value.
# layout: settings for build; command-line options override them. Keys left
#   out take the built-in default, so new defaults reach old layouts. Keys
#   (default; build option):
#   paper: letter | a4 | ledger (letter; --paper). ledger = 17 x 11 in
#     landscape, no large-print copy; the staff is chosen
#     as large as possible first (pages and page turns follow)
#   gap: staff spaces between staves, the widest leading (10, 1-40; --gap)
#   gap_min: smallest leading to save a page turn (7, 1-40; --min-gap)
#   clearance: least space between ink of two lines, sp (1; --clearance)
#   scale: largest size, 1 = source size, 0.1-4 (none: up to max_staff_mm, `set scale=auto`; --scale)
#   max_staff_mm: largest staff height (8, 2-15; --max-staff-mm)
#   turns: any | rest (any; per part; `repage` sets rest). rest = a page turn
#     falls only beside a multi-bar rest line (the player rests); a turn
#     elsewhere is a warning, except a movement start when no rest is near (a
#     note: it may be attacca). any = also at a movement start or a letter.
#   breaks: per part, bar numbers after which a page ends (none; `set ID
#     "Trombones:breaks=45,60"`, `+45` add, `-45` drop, `none`). A line must
#     end at the bar: lines are not cut, so a break inside a line is
#     warned (`bar is inside a line`).
#   group_gap: space between the staves of a group score line, or of a part on
#     two staves, bottom line to top line, staff spaces (source: the distance
#     of the source score; 1-40; `set ID "Trombones:group_gap=5"`)
#   rests: compress | keep; compress = empty staves, and runs of bars with only
#     rests on every staff, become multi-bar rests
#     (compress; --rests)
#   rest_bar: engraved | bold | heavy; the look of the H-bar of a multi-bar
#     rest. engraved = a bar 1 sp thick, thin serifs (0.16 sp) from line 2 to
#     line 4, as in Bravura; bold = thicker serifs (0.35 sp) over the full staff
#     height, for a faint print or scan; heavy = the look of 0.8.11 to 0.8.30
#     (0.5 sp brackets, full height) (engraved; --rest-bar, `set ID rest_bar=...`)
#   title_page: auto | off; auto = a title page for 3+ pages of music
#     printed double-sided (auto; --title-page)
#   logo: on | off; the logo on the first page and the back page: the file of
#     PARTITOR_LOGO, else logo.png in the library folder (on; `set ID logo=off`)
#   ocr_languages: the languages of the text that the analysis reads (part names, titles): some of
#     eng, deu, lat, ita, fra, as eng,deu (none: the library's value, else eng;
#     `set ID ocr_languages=eng,deu`). A change analyses the pages again.
#   min_staff_mm: smallest staff height (5, 2-15; --min-staff-mm)
#   page_count: force this many pages (none; --page-count)
#   margin_top, margin_bottom, margin_side: mm (15, 15, 15; --margin-top,
#     --margin-bottom, --margin-side)
#   gutter: mm added at the spine in double-sided print and taken from
#     the outer margin (5, 0-50; --gutter)
#   duplex: auto | on | off; auto = double-sided when over 2 pages
#     (auto; --duplex)
#   bar_numbers: start | none (start; --bar-numbers)
#   bar_raise: least height of a bar number baseline above the staff, sp;
#     a number also clears the clef by 0.5 sp (1, 0-10; --bar-raise)
#   bar_size: bar number size, sp (2, 0.5-6; --bar-size)
#   ink: normal | darker (normal; --ink)
#   large: on | off; on = also a large-print copy per part: Letter -> 11x17
#     with a cut line, A4 -> A3 (on; --large)
#   cutline: dotted | marks | off; the cut line of the 11x17 copy and of the
#     fold-out sheets and flaps: dotted = one dotted line (scissors, knife);
#     marks = short crop marks (paper cutter); off = none (dotted; set cutline)
#   foldouts: off | on; on = a part may use fold-out sheets to save page turns
#     (off; per part; `set ID "Trombones:foldouts=on"`, see PLAN-AND-FOLDOUTS.md)
#   foldside: right | left | auto; the side of a fold-out flap (right; per part)
#   ambitus: auto | off; off = no range read from the notes is printed (a range
#     by hand and Part:ambitus=on still print). A new piece gets auto (1.0.0-rc.3; 0.61.0 to
#     1.0.0-rc.2 wrote off); missing = auto
#   group_labels: all | first | none; the staff names of a group part: all =
#     on each system (all; per part; `set ID "Trombones:group_labels=first"`)
#   tacet: auto | off; auto = a movement in which every bar of the part is a rest
#     prints the word Tacet (a new piece auto; missing = off; per part)
#   strip: off | on; on = a long strip: no page turn is planned, the pages are
#     taped side by side (off; per part; `set ID "Canto:strip=on"`)
#   reflow, reflow_offer, small_mm: removed in 0.39.0 (re-flow, DESIGN.md
#     §4.2 item 2); read and ignored. For a larger staff use paper ledger.
#   parts: {part or group: {key: value}}: layout of one part over the
#     values above (pages, gap, scale, paper, ...); set with
#     partitor set <id> "Continuo:pages=4" or expand/contract <id> <part>
# skip: parts not extracted (no PDF); they stay in parts and in the maps.
# groups: {name: [parts]}: group scores; the staves of the parts printed
#   together, joined by a bracket, one more PDF per group.
# system_joins: ['p5:4', ...]: no system ends after staff 4 (from the top, from 1)
#   on source page 5: two systems that the analysis took apart are one. Set in
#   the choices of the analysis (answer j) or with partitor analyse <id> --join
#   p5:4 (--unjoin p5:4 takes it back); kept by every analysis again.
# system_cuts: ['p5:4', ...]: a system ends after staff 4 (from the top, from 1) on
#   source page 5: a system that the analysis took as one is two (the reverse of
#   system_joins). Set with partitor analyse <id> --split p5:4 or `split p5:4` in the
#   part names (--unsplit p5:4 takes it back); kept by every analysis again.
# join_undo: written by a join, one entry per join: the names and the settings
#   from before it (--unjoin of the latest join puts them back). join_restore:
#   an entry that waits for an analysis that succeeds. Do not edit them.
# systems_drop: ['p1.s1', ...]: systems no part reads (a title or the end of
#   another piece above the music). Every staff is '-' in the map, the system
#   counts no bars (the next one starts the count), the proof marks it
#   "dropped". Set in the choices (answer d, or 0 for every staff) or with
#   partitor analyse <id> --drop p1.s1 (--undrop p1.s1 puts it back); kept by
#   every analysis again, by the ids of the new analysis.
#   title_above: true on a system whose header has a centred title line (the
#   analysis found it); when it stands low on the first page with systems
#   above it, the CLI asks whether those are another piece (title_asked: the
#   system it asked about) and drops nothing without a yes.
# bar_rules: pickup (movement-first system ids: first bar is bar 0), incipit
#   (the same, for a first bar that shows the original notation: kept in the
#   part, no number; the next bar is 1), split
#   ('<system id>:<bar index>': that bar completes the bar before it and
#   keeps its number), fix ({system id: first bar}); bar and marks
#   (rehearsal letters) of every system follow from them at build.
#   marks_add / marks_drop: with / without a rehearsal mark: a bar number
#   (the first bar with that number) or '<system id>:<bar index>' (that bar,
#   index from 0, for a number two bars share); added to / taken from the
#   marks found after repeats; the marks of a movement are lettered A, B,
#   ... in bar order. A split may stand at any bar (a bar cut by a line
#   break, a repeat sign or a change of mensuration).
#   bar_edits: mend a misread barline, one string per edit, applied in order
#   to the detected barlines of a line. "<system id>:j<N>/<R>" joins bar N
#   with the next (a false barline); "<system id>:a<N>@<P>/<R>" adds a
#   barline in bar N at P % of its width (a missed barline). R = bars
#   detected in the line when the edit was made (a join of a clef stub keeps
#   its repeat start, stored as repeats [-1, start]); an edit is skipped (and
#   warned) when the line has another number of bars after a new analysis.
#   Set with partitor bars <id> (d, a, u; d is stored as j).
#   The analysis writes `a` edits
#   itself where a printed number says N bars are missing and the lines
#   before it hold exactly N uncertain barlines. N may be the bar after the
#   last barline (bars + 1); bars_found lists the edits made that way. A new
#   analysis removes an edit that no longer fits its system. bars_ack: printed bar numbers
#   the operator kept where they differ from the barline count (k).
#   bars_real: barlines the operator confirmed (r), '<system id>:<N>/<R>': the
#   barline after detected bar N of a system detected with R bars is not weak.
#   A new analysis removes one that no longer fits its system.
#   bar_rules_status: proposed (by detect) or confirmed (by the CLI).
"""

# (width, height) in pt, as the sheet is printed. ledger = 17 x 11 in,
# landscape (0.3.0-dev.35): the same height as Letter, 2.2 x the line width.
PAPER = {"a4": (595.28, 841.89), "letter": (612.0, 792.0), "ledger": (1224.0, 792.0)}

# Layout defaults (layout.yaml `layout:`; build options override). gap and
# gap_min in staff spaces between one staff's bottom line and the next
# staff's top line. Starting values, to be set from printed test pages.
LAYOUT_DEFAULTS = {"paper": "letter", "scale": None, "gap": 10.0, "gap_min": 7.0,
                   "clearance": 1.0, "page_count": None, "min_staff_mm": 5.0,
                   "ink": "normal", "bar_numbers": "start",
                   "margin_top": 15.0, "margin_bottom": 15.0, "margin_side": 15.0,
                   "gutter": 5.0, "binding": 0.0, "duplex": "auto",
                   "bar_raise": 1.0, "bar_size": 2.0, "large": "on", "cutline": "dotted", "logo": "on",
                   "title_page": "auto", "rests": "compress", "rest_bar": "engraved", "max_staff_mm": 8.0,
                   "group_gap": None,
                   "turns": "any", "breaks": None, "foldouts": "off",
                   "foldside": "right", "ambitus": "auto", "group_labels": "all", "tacet": "off", "strip": "off",
                   "page_header_sp": 6.0,                  # PAGE_HEADER_SP (test_header_sp)
                   "ocr_languages": None}                  # None: the library's, else eng (libsettings)

HEADER_CLEAR_SP = 2.5  # min clearance above header ink (staff spaces)

SYSTEM_GAP_FACTOR = 1.5   # group score: gap between systems / gap between its staves

SYSTEM_CLEAR_SP = 3.0     # group score: least ink distance between systems (sp)

AMB_SP = 3.4            # ambitus staff space, pt (staff 13.6 pt = 4.8 mm high)

LINES_NEW = "lines.new"


def file_part_name(name: str) -> str:
    """Part name -> file-safe ASCII (hyphens, no spaces)."""
    s = re.sub(r"[^\w\s-]", "", name, flags=re.ASCII).strip()
    return re.sub(r"[\s_]+", "-", s) or "part"


SCORE_FILE = "score.yaml"     # item files are <id>-score.yaml, <id>-source.pdf, <id>-proof.pdf

SIZE_FIRST = {"ledger"}   # paper where the largest staff comes before fewest page turns

PART_LAYOUT_KEY = "parts"   # layout.parts: {part or group: {layout key: value}}


def slugify(text: str, limit: int = 60) -> str:
    """slugify -> lowercase ASCII words joined by hyphens. German letters
    as German writes them without accents (Schütz -> schuetz, gegrüßet ->
    gegruesset; 0.3.0-dev.20: "gegruet" lost the ß); other accents
    dropped (é -> e). Cut at a word boundary within limit characters."""
    t = re.sub(r"['\u2019`]", "", text)          # Vat'r -> vatr
    for a_, b_ in (("ä", "ae"), ("ö", "oe"), ("ü", "ue"), ("Ä", "Ae"), ("Ö", "Oe"),
                   ("Ü", "Ue"), ("ß", "ss")):
        t = t.replace(a_, b_)
    t = unicodedata.normalize("NFKD", t).encode("ascii", "ignore").decode("ascii")
    words = re.findall(r"[a-z0-9]+", t.lower())
    out = ""
    for w in words:
        nxt = f"{out}-{w}" if out else w
        if len(nxt) > limit:
            break
        out = nxt
    return out or (words[0][:limit] if words else "")


def make_slug(composer: str, title: str) -> str:
    """make_slug -> <composer-surname>-<short-title> (DESIGN.md §2.1). A
    leading number with a dot ("23. Komm ...") is dropped from the title."""
    sur = slugify(composer.split()[-1]) if composer.split() else ""
    t = re.sub(r"^\s*\d+\s*[.)]\s*", "", title)
    short = slugify(t, 40)
    return "-".join(x for x in (sur, short) if x) or "untitled"


def composer_surname(composer: str) -> str:
    """Short composer name for interior pages: the last word ('Johann
    Hermann Schein' -> 'Schein'; 'J.S. Bach' -> 'Bach'; dates are left out)."""
    name = re.sub(r"[\(\[][^\)\]]*[\)\]]?", " ", composer)          # "(1756-1791)": the life dates
    words = [w for w in re.findall(r"[^\s.,]+(?:-[^\s.,]+)*", name)
             if any(ch.isalpha() for ch in w)]
    return words[-1] if words else ""


def part_file_name(num: int, part: str, tail: str) -> str:
    """Part PDF name: '07-bass-trombone-Schein-Maria--2026-10-0001.pdf':
    part number (2 digits, so 10+ parts sort), part, piece, id; the
    player finds the part first."""
    return f"{num:02d}-{slugify(part)}{tail}.pdf"


SKIP_KEY = "skip"     # score.yaml: part names not extracted (kept in the list)
MIN_MARGIN_MM = 5.0   # no margin below this (printer edge)


def check_margins(opts: dict) -> str:
    """check_margins -> error text, or '' when the margins are usable."""
    for k in ("margin_top", "margin_bottom", "margin_side"):
        if float(opts[k]) < MIN_MARGIN_MM:
            return f"{k} {opts[k]} mm is below {MIN_MARGIN_MM} mm"
    if float(opts["gutter"]) < 0:
        return "gutter must not be negative"
    if float(opts.get("binding") or 0) < 0:
        return "binding must not be negative"
    if not float(opts.get("binding") or 0) and \
       float(opts["margin_side"]) - float(opts["gutter"]) / 2 < MIN_MARGIN_MM:
        return (f"gutter {opts['gutter']} mm leaves an outer margin below "
                f"{MIN_MARGIN_MM} mm (margin_side {opts['margin_side']} mm)")
    if opts["duplex"] not in ("auto", "on", "off"):
        return f"duplex must be auto, on or off (not {opts['duplex']})"
    return ""
