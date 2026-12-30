<!-- SPDX-License-Identifier: AGPL-3.0-or-later -->
<!-- Copyright (C) 2026 Nathan Wilkes -->
# score.yaml — the item record (developer reference)

`<id>-score.yaml` is the master record of an item. The CLI and the browser app read and write it
with the same code (`library.load_item`, `library.save_item`). It is internal
(`LIBRARY-LAYOUT.md`): no promise to outside scripts. Between partitor versions it must not
break: an item saved by one version opens in every other version.

This page lists every key the code reads or writes.

## Rules

The full text is in `DESIGN.md` §12.10. In short:

1. Add keys only. Never rename or remove a key, or change its type or meaning.
2. A new key is optional: missing means the behaviour of the version before.
3. A key no longer used is still read, and never used again for another meaning.
4. A break that cannot be avoided raises `format` and adds a migration
   (`record.MIGRATIONS`); the old file is kept as `<id>-score.format<n>.yaml`.
5. Each key is on this page. `tests/data/score-yaml-contract.txt` holds the released keys and
   their types; `tests/test_record.py` fails when one leaves this page or changes its type, and
   when a key of this page is not in that file. A release that adds a key also adds a corpus file
   (`tests/data/items/`) and a CHANGELOG line under "Item record" (`RELEASING.md`).

A version that does not know a key keeps it at every save. An analysis again makes the systems
new: an unknown key inside `systems[]` goes with the old system.

Columns:

- **Type**: the YAML type. `sid` = a system id (`p3.s2`).
- **Missing**: what the code does when the key is not there.
- **Added**: the first version whose code has the key (`git log -S`). History starts at
  0.4.0-rc.1: "≤0.4.0" means the key was there before.
- **Kind**: **input** = a decision of the operator (it cannot be computed again);
  **derived** = a result of the analysis or the build (an analysis or a build makes it again);
  **mixed** = the analysis proposes it, the operator confirms or changes it;
  **state** = a record of the work flow (not music data).

## Top level

| Key | Type | Missing | Added | Kind | Note |
|---|---|---|---|---|---|
| `format` | int | 1 | 0.38.0 | state | schema number; see [Rules](#rules) |
| `written_by` | str version | older than 0.38.0 | 0.38.0 | state | the partitor of the last save |
| `analysed_by` | str version | analysed before 0.38.0 | 0.38.0 | state | the partitor of the last analysis |
| `id` | str `YYYY-MM-NNNN` | from the folder name (`load_item`) | ≤0.4.0 | input | item identity |
| `slug` | str | `new` | ≤0.4.0 | input | folder name part |
| `created` | str `YYYY-MM-DD` | none shown | ≤0.4.0 | input | |
| `source` | str | `""` | ≤0.4.0 | input | file name of the PDF as received |
| `sha256` | str | needed (stage cache key) | ≤0.4.0 | derived | hash of the source PDF |
| `dpi` | int | needed by the build (400 for the stage cache) | ≤0.4.0 | derived | analysis resolution |
| `pages` | str `a-b` | all pages | ≤0.4.0 | input | page range of the source |
| `title` | str | `""` | ≤0.4.0 | input | OCR proposes, operator confirms |
| `subtitle` | str | `""` | ≤0.4.0 | input | |
| `composer` | str | `""` | ≤0.4.0 | input | full name, page 1 |
| `composer_short` | str | from `composer` (surname) | ≤0.4.0 | input | interior pages |
| `parts` | list of str | none: build stops | ≤0.4.0 | mixed | part names, labels propose |
| `page_header_sp` | float | `TUNE["page_header_sp"]` | ≤0.4.0 | derived | the built-in value of the analysis; `layout.page_header_sp` (the operator's) goes before it |
| `bar_rules` | map | `{pickup: [], split: [], fix: {}}` | ≤0.4.0 | mixed | see [bar_rules](#bar_rules) |
| `bar_rules_status` | `proposed` \| `confirmed` | proposed: the bar questions are asked | ≤0.4.0 | state | set again after each analysis: `confirmed` when every proposal has an answer |
| `systems` | list of map | no music: detect again | ≤0.4.0 | mixed | see [systems](#systems) |
| `layout` | map | every setting at its default | ≤0.4.0 | input | see [layout](#layout) |
| `system_joins` | list of str `pN:K` | no joins | 0.8.22 | input | no system ends after staff K of page N |
| `system_cuts` | list of str `pN:K` | no cuts | 1.1.0 | input | a system ends after staff K of page N (the reverse of `system_joins`); a place in both lists is a join |
| `built` | map | not built | ≤0.4.0 | derived | see [built](#built) |
| `pending` | list of str | nothing to build | ≤0.4.0 | state | edits saved, not built; always kept (it cannot be computed again) |
| `groups` | map name -> list of part | no group scores | ≤0.4.0 | input | |
| `skip` | list of part | every part extracted | ≤0.4.0 | input | parts not extracted (`SKIP_KEY`) |
| `ambitus` | map part -> map | `from: auto` per part | ≤0.4.0 | mixed | see [ambitus](#ambitus) |
| `cues` | map part or group -> list | no cues | 0.11.0 | input | `{src, bars: [a, b], clef, label, size, anchor, fit, sync, align}` (`align`: 0.18.0) or `{text, bar}` (`cues.parse_cues`) |
| `systems_drop` | list of sid | no system left out | 0.8.63 | input | |
| `title_asked` | list of sid | the title-drop question is asked | 0.8.64 | state | asked once per analysis; an analysis resets it |
| `join_undo` | list of map | a join cannot be taken back with its names | 0.20.2 | input | per join: `cut`, `names`, and copies of `parts`, `groups`, `skip`, `cues`, `ambitus` |
| `join_restore` | map | nothing to restore | 0.20.2 | input | one `join_undo` entry that waits for the next analysis; `kept: true` (1.0.0): an older join, its names and settings stay |
| `ledger` | list `[accepted, loose]` | no ledger health: the lowest and highest notes are used as read | 0.63.0 | derived | noteheads on ledger lines in the piece: accepted by the ledger test, and all heads outside the staff (`clef.ledger_health`) |
| `ambitus_ledger_ok` | bool | false | 0.63.0 | input | the operator said to use the ranges as read, although the ledger health fails (`ambitus.unread`, answer `keep`) |

## bar_rules

| Key | Type | Missing | Added | Kind | Note |
|---|---|---|---|---|---|
| `pickup` | list of sid | none | ≤0.4.0 | mixed | detect proposes; `bars.pickup` answer keeps it |
| `split` | list of `sid:i` | none | ≤0.4.0 | mixed | detect proposes; `bars.split` answer keeps it |
| `fix` | map sid -> int | none | ≤0.4.0 | mixed | first bar number of a system; bars menu `f` |
| `incipit` | list of sid | none | 0.8.59 | input | answer `i` to `bars.pickup` |
| `marks_add` | list of int | none | ≤0.4.0 | input | rehearsal letters added |
| `marks_drop` | list of int | none | ≤0.4.0 | input | rehearsal letters removed |
| `tempo_add` | list of `sid:i text` | none | 1.0.0-rc.2 | input | tempo marks the operator typed, by system and bar (from 0) |
| `tempo_drop` | list of `sid:i` | none | 1.0.0-rc.2 | input | detected tempo marks the operator removed |
| `bar_edits` | list of str | none | ≤0.4.0 | input | barline add, remove, join (`format_bar_edit`) |
| `bars_ack` | list of str | none | ≤0.4.0 | input | "keep as it is": a count that differs from the printed number |
| `bars_found` | list of str | none | 0.19.3 | derived | the `bar_edits` that the printed numbers made |
| `bars_real` | list of str | none | 0.29.0 | input | "keep as it is": a doubtful barline confirmed |
| `answered` | list of sid or `sid:i` | no answer kept: the questions are asked again | 0.38.0 | input | every place answered, "neither" and "no" too |

## systems

One map per system, in page order. Detect writes all of them (`build.cmd_detect`,
`mapping.assign_maps`, `bars.renumber`).

| Key | Type | Missing | Added | Kind | Note |
|---|---|---|---|---|---|
| `id` | sid | none: needed | ≤0.4.0 | derived | |
| `staves` | int | `len(map)` | ≤0.4.0 | derived | |
| `map` | list of part, `-` or `?` | needed | ≤0.4.0 | mixed | part per staff; `?` = open question; the history records it |
| `suggest` | list of part | no suggestion | ≤0.4.0 | derived | best guess for a `?` map; also the previous answer after an analysis again |
| `why` | str | none | ≤0.4.0 | derived | reason of the map; `earlier answer` (0.48.0): an analysis again kept the operator's map of that system (same staves, clefs that fit, every name a part) |
| `labels` | list of str | none | ≤0.4.0 | derived | OCR text left of each staff |
| `clefs` | list of str | none | ≤0.4.0 | derived | |
| `bar` | int | needed | ≤0.4.0 | derived | first bar number (`bars.renumber`) |
| `bars` | int | 0 | ≤0.4.0 | derived | barline count |
| `widths` | list of float | no bar positions | ≤0.4.0 | derived | |
| `bar_nums` | list of int | none | ≤0.4.0 | derived | printed numbers read |
| `marks` | list | none | ≤0.4.0 | derived | rehearsal letters read |
| `repeats` | list of list | none | ≤0.4.0 | derived | |
| `anchors` | list of `[int, int]` | none | ≤0.4.0 | derived | |
| `steps` | list | none | ≤0.4.0 | derived | |
| `restart` | bool | false | ≤0.4.0 | derived | numbering starts again |
| `geom` | map `page, h, staves` | no proof places | ≤0.4.0 | derived | |
| `weak` | list of int | no doubtful barline ("Analyse again" to get it) | 0.16.3 | derived | |
| `maybe` | list of `[bar, percent]` | none | 0.19.0 | derived | uncertain barlines, not counted |
| `tail` | float | 0 | ≤0.4.0 | derived | width after the last barline |
| `title_above` | bool | false | 0.8.64 | derived | |
| `tempo` | list of map `x, text, box, bar, own` | no tempo mark known | 1.0.0-rc.2 | derived | tempo marks above the top staff: left edge, words, ink box `[x0, y0, x1, y1]` and bar (from 0) they stand over; `x` and `box` in pixels of the analysed page (`dpi`). `own`: positions of the lower staves of the system that print the mark too |
| `finals` | list of int | none | 1.0.0-rc.2 | derived | bars (from 0) that end in a final barline (thin, thick) |
| `doubles` | list of int | none | 1.0.0-rc.2 | derived | bars (from 0) that end in a double barline (two thin lines) |
| `head_drop` | list of `[x0, y0, x1, y1]` | the header is copied as it is | 1.0.0-rc.2 | derived | page numbers and running heads above the staff, in pixels of the analysed page; left out of the parts |
| `ext` | list per staff of `[low, high]` | the extremes come from `steps` (one place per side) | 0.63.0 | derived | per side, at most `AMB_CANDS` (3) places `[step, bar index, x, y]`, the most extreme first |

## layout

Keys of `config.LAYOUT_DEFAULTS` and `layout.parts`. A missing key takes the built-in default,
so a new default reaches an old item. `partitor set` names are in `library.SET_KEYS`.
Kind: input (every key).

| Key | Type | Default | Added |
|---|---|---|---|
| `paper` | `letter` \| `a4` \| `ledger` | letter | ≤0.4.0 |
| `scale` | float or null | null | ≤0.4.0 |
| `gap`, `gap_min`, `clearance` | float | 10, 7, 1 | ≤0.4.0 |
| `page_count` | int or null (`set pages=`) | null (auto) | ≤0.4.0 |
| `min_staff_mm`, `max_staff_mm` | float | 5, 8 | ≤0.4.0 |
| `small_mm` | float | not used since 0.39.0 (re-flow removed): read and ignored | ≤0.4.0 |
| `ink` | `normal` \| `darker` | normal | ≤0.4.0 |
| `bar_numbers` | `start` \| `none` | start | ≤0.4.0 |
| `margin_top`, `margin_bottom`, `margin_side`, `gutter`, `binding` | float | 15, 15, 15, 5, 0 | ≤0.4.0 |
| `duplex` | `auto` \| `on` \| `off` | auto | ≤0.4.0 |
| `bar_raise`, `bar_size` | float | 1, 2 | ≤0.4.0 |
| `large`, `logo` | `on` \| `off` | on | ≤0.4.0 |
| `cutline` | `dotted` \| `marks` \| `off` | dotted | 0.8.26 |
| `title_page` | `auto` \| `off` | auto | ≤0.4.0 |
| `reflow`, `reflow_offer` | `on` \| `off` | off; not used since 0.39.0 (re-flow removed): read and ignored, `set ID reflow=off` removes it | ≤0.4.0 |
| `rests` | `compress` \| `keep` | compress | ≤0.4.0 |
| `rest_bar` | `engraved` \| `bold` \| `heavy` | engraved | 0.8.31 |
| `group_gap` | float or null | null (source distance) | ≤0.4.0 |
| `turns` | `any` \| `rest` | any | ≤0.4.0 |
| `breaks` | list of int or null | null | ≤0.4.0 |
| `foldouts` | `off` \| `on` | off | 0.8.5 |
| `foldside` | `right` \| `left` \| `auto` | right | 0.8.8 |
| `ocr_languages` | `eng,deu` (some of eng, deu, lat, ita, fra) | none: the library's `ocr_languages`, else `eng`. The languages of the text that the analysis reads (part names, titles). Data that is not installed is left out with one warning. A change analyses the pages again (`set ID ocr_languages=eng,deu`) | 1.0.0 |
| `page_header_sp` | float, 2-20 | none: the top-level `page_header_sp` (6). Text above the top staff of a page farther than this (staff spaces) is page header. Kept by every analysis (`set page_header_sp=`). The library default (`settings.yaml` of the library, `set page_header_sp=N` with no piece id) is the value the next analysis of a piece writes at the top level | 0.64.0 |
| `ambitus` | `auto` \| `off` | auto (a piece made by 0.61.0 to 1.0.0-rc.2 is written with `off`; a later one with `auto`): with `off` a range read from the notes (`from: auto`) is not printed | 0.61.0 |
| `group_labels` | `all` \| `first` \| `none` | all: the same staff labels on each system of a group part. `first`: the full staff names on the first system of each movement, the short forms set with `short` (or nothing) on the others. `none`: no staff names | 1.0.0 |
| `tacet` | `auto` \| `off` | off (a piece made by `new` from 1.0.0 is written with `auto`): with `auto` a part prints the word Tacet, with the movement title, for each movement in which every bar of the part passes the rest test; with `off` it prints the lines of rests | 1.0.0 |
| `strip` | `off` \| `on` | off: with `on` the part plans no page turn, prints single-sided with no title page, an order mark and a tape line on each page, and writes `<part>-assemble.txt` (a long strip, P-057) | 1.0.0 |
| `parts` | map part or group -> map | none | ≤0.4.0 |

`layout.parts.<part or group>` holds the keys of `config.PART_SET_KEYS` (by their layout name;
each with the type and default of the same key in `layout`), and `short` and `pins`:

| Key | Type | Default | Added |
|---|---|---|---|
| `page_count`, `gap`, `gap_min`, `scale`, `min_staff_mm`, `max_staff_mm`, `group_gap`, `reflow`, `title_page`, `bar_raise`, `bar_size`, `ink`, `turns`, `breaks`, `paper`, `margin_top`, `margin_bottom`, `margin_side`, `gutter`, `binding`, `duplex`, `foldouts`, `foldside`, `group_labels`, `tacet`, `strip` | as in `layout` | the item's `layout` value (`reflow`: not used since 0.39.0) | ≤0.4.0 |
| `short` | str, at most `SHORT_MAX` | the part name | 0.8.30 |
| `pins` | map `{bars: [int], lines: str}` | none | 0.8.39 |

## ambitus

`ambitus.<part>`. `clef.refresh_ambitus` runs at every save and builds this map again.

| Key | Type | Missing | Added | Kind | Note |
|---|---|---|---|---|---|
| `from` | `auto` \| `on` \| `off` \| `operator` | `auto` (`off` for a continuo name) | ≤0.4.0 | input | |
| `range` | str `C4-F5` | computed from the notes | ≤0.4.0 | mixed | input when `from: operator`, else derived |
| `clefs_ok` | list of str `[G2]` | none | 0.46.0 | input | clefs the operator said are right for the part (`k`, `clef G2`): no `clef.odd` problem for them |
| `struck` | list of `[sid, staff, step, x]` | no place struck | 0.63.0 | input | places the operator said are not a note (`xN`); a place matches with the same sid, staff and step, and \|dx\| ≤ 1 staff space |
| `checked` | list of `[side, sid, staff, step, x]` | no side checked | 0.63.0 | input | sides the operator looked at (Enter at the note question); dropped when the extreme place moves |

## built

Written by each build (`build.run_build`, `cli_items` repage). Kind: derived.

| Key | Type | Added |
|---|---|---|
| `date` | str `YYYY-MM-DD HH:MM` | ≤0.4.0 |
| `parts` | list of map, one per part file | ≤0.4.0 |

`built.parts[]`: `part`, `file`, `pages`, `content_pages`, `title_page`, `reflow` (not written since 0.39.0), `width_mm`,
`staff_mm`, `staff_max_mm`, `gap`, `turns`, `bad_turns` (≤0.4.0); `large` (≤0.4.0),
`large_flaps` (0.8.36); `foldout`, `foldouts` (0.8.5), `assemble` (0.8.10), `flaps` (0.8.12);
`group` (≤0.4.0); `tacet` (the numbers of the movements with the word Tacet), `movements` (1.0.0); `pins_dropped` (a build flag; removed before the save).

## Library settings (`settings.yaml`)

One file in the library folder, next to `inbox/`, `library/` and `logo.png` (it is not part of an item record). Written by `partitor set KEY=VALUE` with no piece id; a missing file or key is the built-in value. A bad value is not used and gives one warning.

| Key | Values | Built-in | Added |
|---|---|---|---|
| `page_header_sp` | float, 2-20 | 6 | 1.0.0 |
| `ocr_languages` | list of eng, deu, lat, ita, fra | `[eng]` | 1.0.0 |

## Other files of the item record

| File | Shape | Added | Kind |
|---|---|---|---|
| `<id>-history.jsonl` | one JSON line per save that changed a choice: `format` (1), `n`, `time`, `version`, `what`, `changes: [{key, before, after}]` | 0.34.0 | input (the record of the choices) |

Not part of the record (made again from the source PDF and `score.yaml`): `lines/`, the stage
cache, `<id>-proof.pdf`, `parts/`.
