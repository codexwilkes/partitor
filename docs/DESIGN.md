<!-- SPDX-License-Identifier: AGPL-3.0-or-later -->
<!-- Copyright (C) 2026 Nathan Wilkes -->
# partitor — design

Status: describes the current partitor (`VERSION`). Section numbers are stable: the code cites
them (`DESIGN.md §5.4`). Do not renumber. Add new text as a new subsection.
Version numbers in this file are not history. The history is in
`CHANGELOG.md`.

partitor makes instrument parts from a score PDF (vector or scanned). Its
first users play in an amateur ensemble with older eyes, so large music and a
calm layout matter more than a low page count, up to the page-turn limit
(§5).

---

## 1. Scope and roles

partitor does one job: a score PDF goes in, part PDFs come out. The PDFs live
in a library folder, local or on an SMB share.

| In scope | Out of scope |
|---|---|
| Analysis, part mapping, layout, build | Publishing, sync, web serving |
| The CLI (menu and commands) | Web UI, accounts, cloud storage |
| Local or SMB library | Notation export (MusicXML, MIDI) |

The library layout and the part file names are a documented contract
(`LIBRARY-LAYOUT.md`). Write your own publishing on top of that contract.

| Role | What it does |
|---|---|
| Host | Runs the CLI and the processing. Keeps code and settings only. |
| Library | Holds all score data (§2): a local folder, or an SMB share mounted on the host. |

Data flow:

```
PDF copied to <library>/inbox/
-> operator runs `sudo partitor` on the host (SSH or console)
-> parts and proof are written to <library>/library/<id>-<slug>/
-> the operator (or a script of the operator) takes the part PDFs from there
```

There is no web application, no upload handler and no network service. The
host is an SMB client (SMB mode) and an SSH server (so the operator can log
in). The engine has no network access at all (§8). The browser version
(`platforms/browser/`, §12.6) is a static page: the engine runs inside the browser, with no
server program and no upload.

---

## 2. Storage (the library folder)

```
<library>/
  inbox/                                   PDFs waiting for `new`
  library/
    2026-10-0012-composer-title/
      2026-10-0012-source.pdf              moved here from inbox/
      2026-10-0012-score.yaml              written by the CLI only
      2026-10-0012-proof.pdf               analysis preview
      lines/                               saved finished lines and plan data (repage, plan)
      cache/                               page-analysis cache (§12.4); safe to delete
      parts/
        01-canto-Composer-Title--2026-10-0012.pdf
        01-canto-Composer-Title--2026-10-0012-11x17.pdf
        02-alto-Composer-Title--2026-10-0012.pdf
        ...
```

Rules:

- All state is in the library. Rebuild the host and nothing is lost. Back up
  the library folder.
- The PDF moves from `inbox/` into the library item when `new` starts.
  `inbox/` holds only work not started.
- `score.yaml` stays readable for diagnosis. The operator changes it through
  the CLI only (§6). Manual edits are not a supported workflow. It is the
  master record of the item; every partitor version opens it (§12.10).
- The folder is set by `PARTITOR_LIBRARY` (default
  `/var/lib/partitor/library`). See `STORAGE-LOCAL.md`, `STORAGE-SMB.md`.

### 2.1 Naming

- ID: `YYYY-MM-NNNN`. Year and month of the extraction, and a serial number
  per year (`2026-10-0012`). A part found out of context tells when it was
  made. Short form on the CLI: `12` means serial 12 of the current year.
  Older items with `YYYY-NNN` ids are still found (`2026-3`); their serials
  count. `partitor reid ID` renames such an item.
- Item files carry the id (`<id>-source.pdf`, `<id>-score.yaml`,
  `<id>-proof.pdf`), so they say what they are outside the folder. Old plain
  names (`score.yaml`) are renamed on first use.
- Slug: `<composer-surname>-<short-title>`. Lowercase ASCII, words joined by
  hyphens, no underscores. German letters become ae, oe, ue, ss; other
  accents are dropped. The slug follows a corrected title or composer only by
  `partitor rename ID`, or by the offer after the `t` edit.
- Part file: `<NN>-<part>-<Composer>-<Title>--<id>.pdf`. Part number in score
  order first, then the part, then the piece (composer surname and first
  title word), then the id. `NN` has two digits so 10 or more parts still
  sort in score order. Groups follow the parts. Large copies add `-11x17` or
  `-A3`.

---

## 3. Settings per item (`score.yaml`)

Read with `config.yaml_load`: safe data only, the C loader of libyaml when PyYAML has it
(0.8.35; a 70-page score's file loads in 0.3 s instead of 3 s, and a command loads it several
times), else the pure-Python loader; the data is the same. Written with `yaml.safe_dump` (the
text format does not change).

| Key | Example | Notes |
|---|---|---|
| `id`, `slug` | `2026-10-0012`, `composer-title` | Set by `new`. The id never changes (§2.1). |
| `title`, `subtitle`, `composer`, `composer_short` | | Pre-filled from PDF metadata, the IMSLP file name pattern, the text layer and the staff labels. The operator confirms. `composer_short` defaults to the last word of `composer`. |
| `parts` | `[Canto, Alto, Tenore, Basso]` | Score order. Defines `NN`. |
| `maps` | staff count -> parts | Set by the CLI from choices (§6.2). |
| `paper` | `letter` | `letter` (default), `a4` or `ledger` (17 x 11 in landscape; §5.5). |
| `pages` | `auto` | `auto` or a target page count (§5.2). |
| `range` | `5-8` | Source pages of this piece (multi-work PDFs, §4.3 item 7). |
| `groups` | `{trombones: [Trombone, Basso Trombone I]}` | Named group outputs (§4.3 item 11). |
| `skip` | `[Organ R]` | Parts not extracted (no PDF). They stay in `parts` and in the maps, marked "not extracted". |
| `ink` | `normal` | `normal` or `darker` (§4.3 item 10). |
| `rest_bar` | `engraved` | `engraved`, `bold` or `heavy`: the H-bar of a multi-bar rest (§5.5). |
| `rests` | `compress` | `compress` or `keep`: multi-bar rest lines for left-out staves and for runs of rest-only bars inside a line (§4.2 item 9). |
| `min_staff_mm`, `max_staff_mm` | `5`, `8` | Staff height floor and ceiling in mm (§5.2). |
| `reflow`, `reflow_offer` | — | Removed in 0.39.0 with re-flow (§4.2 item 2). Read and ignored; `reflow=off` removes the value. |
| `logo` | `on` | `on` or `off`. Draws the logo on title and back pages (§5.5). Needs a logo: `PARTITOR_LOGO` or `logo.png` in the library folder. |
| `scale` | none | Staff size factor against the source. Default: automatic (§5.2); `set scale=auto` goes back to it (1.9.0). |
| `gap` | `normal` | Staff gap step (§5.3). |
| `group_gap` | `5` | Space between the staves of a group line or of a part on two staves, in staff spaces. Default `source` (§4.3 item 11). |
| `title_page` | `auto` | `auto` or `off`: the title page of layout `2` (§5.4). |
| `turns` | `rest` | `any` (default) or `rest`: page turns only beside a multi-bar rest (§5.4). `repage` sets `rest`. |
| `breaks` | `[45, 60]` | Per part: bar numbers after which a page ends (§5.4). |
| `ambitus` | `{part: {range: C4-F5, from: auto}}` | Lowest and highest note of each part (§4.3 item 13). |
| `page_header_sp` | `6.0` | Analysis tunable. The analysis writes the built-in value at the top level; `set page_header_sp=N` (2-20, one piece, `layout.page_header_sp`) goes before it in every analysis and build (P-677). |
| `format`, `written_by`, `analysed_by` | `1`, `0.38.0`, `0.38.0` | The stamp of the file (§12.10). Written at each save; not a setting. |

**Library settings** (1.0.0, `libsettings.py`). A default for a piece that has no value of its own is kept in `settings.yaml` in the library folder (next to `inbox/`, `library/`, `logo.png`); `partitor set KEY=VALUE` with no piece id writes it, `partitor set` alone lists it. A missing file or key is the built-in value; a value that is wrong is not used and gives one warning. The key `page_header_sp` (2-20) is the value that `new` and `analyse` give the analysis of a piece (`build.run_detect`); a piece's own `layout.page_header_sp` still goes before it. The key `ocr_languages` (a list of `eng`, `deu`, `lat`, `ita`, `fra`; P-029) is the languages in which the analysis reads part names, titles and other text; the piece's own `layout.ocr_languages` (`set ID ocr_languages=eng,deu`) goes before it, then `eng`. `libsettings.ocr_setup` resolves them for `detect` and `build`, leaves out a language whose data is not on this computer (`libsettings.ocr_available`: `tesseract --list-langs`, or `hooks.ocr_langs` for a pack) with one warning that names the package, and puts the result in `TUNE["ocr_languages"]`; a change analyses the pages again (`set` says how many). The browser has no form for the library defaults (CLI-WEB-PARITY S40); a piece's own `ocr_languages` is a row of **Settings** with a check box for each language (S41).

`partitor set` rejects unknown keys and changes nothing (§6.2 lists them). A number key has a range,
wide on purpose, and a value outside it, or not finite, is refused with the range (0.8.82):
`gap` and `min_gap` 1-40, `scale` 0.1-4 (or `auto`: the default), `min_staff_mm` and `max_staff_mm` 2-15, `bar_raise` 0-10,
`bar_size` 0.5-6, `gutter` and `binding` 0-50. The margins keep their own check.
The layout keys are also available per part (`Part:key=value`) where §6.2
says so.

---

## 4. Processing pipeline

### 4.1 Base pipeline

One raster pipeline for vector and scanned pages: render at 400 dpi,
binarize, deskew, find staves (run lengths and line projection), group staves
into systems, remove staff lines and gap connectors (barlines, brackets),
label connected components, give every component one owner (staff, system
header or discard; text lines are decided as a whole), check that no ink is
left without an owner, write strips as 1-bit images.

Rule for every version: **ink is never split** inside a component. A
notehead, slur or word goes whole to one owner.

### 4.2 Layout features

1. **Barline detection.** A vertical item that spans exactly from the top
   line to the bottom line of a staff. Cross-check: the same x on every staff
   of a system. Needed for measure numbers, the rest merge and the cues.
2. **Re-flow (removed in 0.39.0).** Re-flow cut a system strip at barlines into shorter
   lines, so each line could be scaled up to the full page width (0.3.0 to 0.38.1, experimental,
   off by default). It was removed after an evaluation on a long real score with 17 staves
   (2026-12-05: a trombone group, a vocal part and a single trombone part):
   - Pages: the trombone group went from 8 pages (Letter, staff 3.7 mm) to 25 (6.0 mm), the vocal
     part from 9 pages (ledger, 7.8 mm) to 19 (Letter, 8 mm). The pages of a group grow with the
     square of the staff size.
   - Spacing: a bar kept its width in the full score, set by the busiest of all the staves. Many
     lines held two bars, and the ink density differed much from line to line (coefficient of
     variation 0.54 to 0.66). Shrinking the blank gaps first was estimated on the saved lines: 26
     to 47 % fewer lines, still 1.3 to 2 times the pages of a ledger build.
   - Defects found: a cut at a barline split a lyric hyphen that crosses it (the rule "ink is never
     split", §4.1); two multi-bar rests next to each other on two output lines stayed two rests.
   - Decision (operator, 2026-12-05): no re-flow, and no option for it. For a larger staff use
     paper `ledger` (§5.5). The keys `reflow` and `reflow_offer` of older items are read and
     ignored (§12.10): the build says `reflow=on is ignored`, `set ID reflow=on` is refused with
     the reason, and `reflow=off` removes the value. `expand` no longer proposes re-flow, and
     `plan` (§5.8) no longer cuts lines. Code before the removal: tag 0.38.1.
   - What stays is the search for the clef and key at the start of each line
     (`prefixes.find_prefixes`): the merge of rest bars (item 9) and the cues (§13) use it.
   - Prefix (clef + key signature): per movement, lines are compared (staff
     lines removed; a scan's line starts are aligned first). The prefix ends
     at a blank gap that at least half of the movement's lines have at the
     same distance from the clef; a line that lacks the highest such gap
     takes the next lower one it has. A line takes it only when its music
     differs right after the gap, or when a blank of 2.5 sp follows the gap
     (a rest, or a first note far from the key; 0.8.2). A line without the
     gap keeps its own clef in its first bar and borrows the copy from a line
     of the same movement with the same staves, also across a multi-bar rest
     line (0.8.2: a rest line has no staff labels and used to split the
     movement, so a line between two rest lines had no prefix).
     Structure match (0.8.32): a line whose clef is damaged (a faded or dotted
     scan) shares no gap with the others and matches no line pixel for pixel
     (`_diverge` stops after a few px), so it had no prefix and stayed whole.
     It takes the prefix of the nearest line of its own segment (same
     movement, same staves, no rest line between) when its key signature
     agrees with each of the two nearest such lines (`_prefix_agrees`): per
     staff, the ink from 2.4 sp past the staff start to the donor's prefix end
     plus 0.8 sp is compared within about 0.3 sp, and the mismatch must stay
     under 0.8 sp^2 with about the same amount of ink (at least 0.4 of the
     larger). The clef is not compared. A key change (an accidental more or
     less, on one staff of a group too) fails both tests and the line gets
     no prefix. The limits were fitted on two faded scans (equal keys: mismatch at
     most 0.65 sp^2, ink ratio at least 0.64; an accidental missing: at least
     0.84 sp^2, ink ratio at most 0.04). Not covered: a flat that becomes a
     sharp on the same line, and a key change on a score whose lines differ
     in more than the key.
     Cost (0.8.34): each line is compared with its 6 nearest lines; the ink
     band of a line (staff lines removed) is made once per line during one
     search, not once per pair (about 15 times per line before). Same result,
     about half the time.
     Session (0.8.88): the build runs the searches of one part (rest lines, source
     lines, cues) in one `prefixes.prefix_session`. The bands and the
     comparison of each pair of lines are kept over these calls; a line is the
     same line when its image arrays, staff rows, staff x and size are the same.
     Outside a session each search starts and ends empty. Same result.
3. **Measure numbers** at the start of every line (engraver practice for
   parts). Counted from barlines and checked against the printed bar numbers.
   A barline with a sign close on one side (a new mensuration, 0.19.0) fails
   the clear-on-both-sides test of a staff barline. Since 0.19.3
   `ownership.sign_barline` counts it at once when every staff (2 or more) has
   the line within its outer lines and, on its right within 0.6 sp, a mark no
   wider than 2.5 sp and at least 1.4 sp high with 1 sp blank after it, nearly
   the same on the staves (median overlap 0.7). A line that fails is kept as an uncertain
   barline when every staff of the system (2 or more) has it. Where a printed
   number is N bars ahead of the count, the lines since the last printed
   number are searched: exactly N uncertain barlines are added as `a` bar
   edits, any other number is asked. A thin and a thick line at the end of
   every staff is a final barline. An uncertain barline 1-4 sp before the staff
   end, with no full-height line at the end itself, stands before a warning
   sign (0.19.1): it is counted at once and ends the last bar. Such a line
   merges its rest bars; justification adds nothing after that barline, and
   the line is not joined with other rest lines (the sign would be lost).
   If the count disagrees with a printed number, the line goes to review. A
   wrong number is worse than no number. Overrides per system for pickup
   bars, repeats and volta endings. The printed source numbers are removed
   from the copied header, so numbers are not duplicated.
4. **Header copy.** Rehearsal letters and movement titles are copied into
   every part. A header that starts left of the staves moves right; the
   staves keep the left margin. A title above the first staff of a page stays whole when a
   voice letter of the staff stands under one of its words (`ownership.whole_titles`, 1.4.0).
5. **Bar number placement.** Above the staff start, upright (Source Sans 3 Medium), `bar_size` sp
   high (default 2). Baseline at least `bar_raise` sp above the top line
   (default 1) and 0.5 sp above any ink in the number's columns (a C clef
   reaches above the staff). The leading reserves the number's box like
   header ink.
6. **Mensurstriche.** Dotted barlines between the staves count as barlines.
   Their dashes in the gaps are discarded (connectors), so a part keeps only
   what is inside its staff. Not built: drawing a new barline through a staff
   that has no dots inside (it would cross notes that span the bar).
7. **Pickups, repeats and split bars.** partitor cannot count beats, so it
   uses bar widths and repeat signs, and the operator confirms. Full measures
   are counted.
   - Repeat sign: two round dots (staff spaces 2 and 3) beside a repeat
     barline (full-height lines with a thick line), on at least half the
     staves. Dots on a dotted line are a Mensurstrich, not a repeat.
   - Bar widths are compared within a line (justified lines differ in
     spacing). A line with fewer than 3 inner bars uses the geometric mean of
     its own and the movement's median bar.
   - Pickup: the first bar of a movement, less clef and key width, is at
     least 0.4 of a bar short -> bar 0; the next bar is 1. The first system of a movement also holds the
     time signature (2.5 staff spaces): the bar is judged without it only when a tempo mark stands over that
     bar, or a repeat sign closes a short bar that the upbeat completes (both together at most 1.35 of a
     bar). A short last bar of the movement with a final or double barline completes it too when
     the two add up to 0.85 to 1.15 bars. Without such a second sign a narrow first bar stays a bar.
   - Rest line after a double or final barline: the source staff of the part is read right of the barline
     (`markcopy.timesig_ink`): the glyph group that is 0.5 to 4 staff spaces wide and 1.2 to 4.6 high, centred on the
     middle line, with no more ink within 3 staff spaces, is the time signature. It is stamped after the clef and
     key of the rest line and the H-bar starts after it. No such group: no copy. A part with no staff in that
     system reads the staves of the system, top down, until one shows the group.
     A note or a rest of the staff passed this test (up to 1.8.4 a note could stand on a rest line). Since 1.9.0 a
     group is no signature when a stem (a stroke of 2.2 sp) stands at its left or right edge, when a stem stands
     between it and the barline, when fewer than half of the other staves of the system show the same glyph at the
     same distance from the barline (`on_the_other_staves`: Dice 0.45 or more), when another staff has a stem
     there instead, or when it is a quarter, eighth, or 16th rest (Dice 0.6 or more with the glyph of Bravura). The
     two dots of a repeat sign (in the two middle spaces) are left out. The strokes of the barline are at most 0.8 sp
     apart: a stem behind it is not taken for one. Measured on 301 pages: 86 groups before at 171 double barlines, 27
     now: 24 signatures, one key change, and 2 at a single barline (a stem behind it was counted as its second stroke by
     the measurement; the build does not ask there).
   - Letters after a repeat go to the first bar that is not the second half of a split bar: a repeat-sign
     stub and an upbeat that stand together give one letter.
   - Incipit (0.8.59): a first bar that shows the original notation of the
     opening (an edition's old clefs and note values above the modern
     score) is not a measure. `bar_rules.incipit` lists the movement-first
     systems. It numbers like a pickup (bar 0, the next bar is 1), stays in
     the part, prints no number, and shows `inc.` in the proof. A proposal
     from widths is always a pickup; the operator makes it an incipit.
   - Split bar: the bars before and after a repeat are each at most 0.85 and
     together at most 1.35 of a bar -> one number (the second half keeps the
     number of the first).
   - First and second endings: every printed bar has its own number
     (consecutive).
   - Printed source numbers: when they follow the plain count they are
     converted; when they already follow these rules they are used as they
     are (on a tie in a score with a split bar: as they are, 0.59.0). A printed number moves the
     count from its system on when it lies within 3 bars of the count as moved so far (0.61.6: before,
     of the plain count from the movement start; after a drift of 4 bars every later printed number
     was left out, and the systems started late although the operator kept the numbers).
   - The CLI asks about each proposal (`new`): a pickup (Enter), an incipit
     (`i`) or neither (`n`), and Y/n for a split bar. `partitor bars ID`
     corrects by hand: pickup on/off (`p N`), incipit on/off (`i N`), split on/off (`s N:I`), line start fixed
     (`f 3=16`); the lines after it follow. Barlines: `a N:I [P]` adds, `d N:I` deletes, `u N` undoes; `r N:I` confirms a doubtful barline.
   - Defaults from evidence (0.45.0): where the count runs ahead of a printed number, the questions
     "remove the doubtful barline?" and "keep the printed numbers?" have a default only where the count
     proves it (`bars.bar_evidence`). The stretch is the bars between the two printed numbers (a number in
     the middle of a line counts from its bar; at the first system of a movement, the bars of that line before
     its printed number). Remove: yes when its doubtful barlines, less those the
     operator kept, are as many as the bars too many, and this one is among them. Keep: yes when no doubtful
     barline stands in the stretch. Missing bars, or a short bar after a repeat that the operator did not
     join (`answered`, not `split`) in the stretch: no default. Without a default Enter asks again with the
     reason. Accepting both old defaults (no, then yes) left false barlines hidden behind a kept number.
   - Count check and split bars (0.59.0): `bars.bar_mismatches` counts the bar that completes a split
     bar as the bar before it, as the build numbers it (`bars.split_offsets`), so the printed numbers
     after a split are checked too; a proposed split that is not answered yet counts the same (the count
     question comes before the split question). When more printed numbers fit the plain count than the
     count by the split rule (`bars.printed_counts_halves`: the source numbers the two halves), they are
     compared with the plain count; the scheme is the one of `number_bars`, so the check and the build
     agree. In a score with a split bar a tie of the two counts (no printed number after the split
     fits either, as when a false barline stands before it) is 'standard' (before: 'naive', and the
     lines after the split were one bar short). Before 0.59.0 the check stopped at the first split system of the
     movement and said so (`bars.unchecked`, now gone): a false barline before it was never asked.
   - Split proposals after the barline edits (0.61.1, `cli_bars.drop_stale_splits`): a split is proposed from the
     widths at analysis; a false barline cuts a bar in two short pieces, and one piece looked like the half of a
     split bar. After the count questions, the proposals are made again from the widths with the edits: a split
     the widths no longer give is dropped; when it was the second bar of a system (the bar after a repeat that
     starts after bar 1), the split moves to the first bar, which completes the last bar of the system before
     (`<id>:0`, asked as "bar 1: before a repeat, completes the last bar of the system before"). Then the count
     questions come again.
   - Pickup and incipit movements (0.61.4): `bars.bar_mismatches` checks them too. When the printed numbers
     count the first bar as bar 0 (`number_bars` 'standard'), the count does too; else they follow the plain
     count. Before, such a movement was left out: in the vector benchmark (a pickup, five false barlines)
     every system from the third false barline on started late and nothing asked.
   - Printed numbers of a vector page (0.61.4): read from the text layer, the whole word of 1 to 3 digits
     that a group of digit components overlaps (`ownership.digit_word_at`; a clip cut the word, and the digits
     of a small number stand more than 0.4 sp apart, so "10" was read "1"). Only words in a text font count
     (`ownership.text_digit_words`: a music font encodes noteheads as digits). A second pass takes the text-layer
     numbers no component group read: up to 8 sp above the top line (and below the staff above), from 3 sp left
     of the staff start, or beside line 1 when the number starts left of the staff. PyMuPDF gives the text of a
     page before its `/Rotate`: `vision.layer_words` and `drawn_box` turn the boxes to the drawn page (1.8.3).
   - A number inside a system, after the staff start, counts only when it is a multiple of 5: printed numbers stand
     every 5 or 10 bars there, the rest is a misread. A 0 is a fingering (an open string) and never a number (1.8.3;
     1.9.0 at the staff start too). A 5 inside a system can be a fingering: `bars.drop_fingerings` (1.9.0) keeps it as a
     number when another printed number of the movement counts back to the same start, or when its system has no
     other number and it is near the count (over the 5th bar after a start at bar 1 or 0, or at most one bar off).
     The ink of a fingering stays in the parts (`bars.uncounted_boxes`).
   - Weak barlines: `ownership.detect_barlines(weak_out=...)` reports the barlines kept without a stroke
     through a gap (evidence C) and not found by evidence B on every staff of the system at one x: stems,
     digits or a clef edge at one x on several staves pass the other tests. A barline drawn per staff
     (no connector; MusicXML `group-barline` no) stands clear on every staff at one x, which a stem does
     not (its notehead is on one side): it is confirmed, unless a staff of the system starts there (a
     start line). It changes the mark only; the count of bars
     does not change. They are stored as `weak` (indexes of the barlines) per system, follow the bar edits
     (`bars.edit_bars`) and are drawn orange with a `?` in the proof. Rejecting them was tried: it removed
     two real barlines of the same scan, so they are only marked. The operator may confirm one (`bar_rules.bars_real`,
     stored by the detected barline, so bar edits do not move it): it is then not weak. When every barline of a score of 8 or more
     is weak (`proof.unstroked_score`, 0.19.2), the proof marks none.
8. **Rehearsal letters.** A boxed letter (Source Sans 3 Semibold) at the first full bar after
   each repeat (after the completing half of a split bar), A, B, ...
   restarting at A in each movement. Letters printed in the source are copied
   with the header.
9. **Multi-bar rests.** Reduced systems leave out the staves of resting
   parts. Skipping those systems makes a part unplayable and its bar numbers
   jump. Each system without the part's staff is a rest; consecutive ones are
   one line: clef and key signature of the part's nearest line (the next one
   for a rest at the start), an H-bar on the middle line with the bar count
   above it in bold (one bar: a whole rest), a closing barline. Its bar
   number is the first bar of the rest. The count is the difference of the
   line-start numbers when the next system has one (a printed number corrects
   a wrong barline count), else the counted bars. A movement start begins a
   new rest line and keeps the movement title. A final barline (thin, thick)
   followed by a tempo mark over the next bar starts a movement too. Every final
   or double barline splits a rest, with or without a mark: the rest line then
   ends with that barline, and no merge crosses it (`bars.section_breaks`,
   `bars.section_cuts`; record keys `tempo`, `finals`, `doubles`). Without a mark
   no movement starts; a mark without such a barline changes nothing. The bar
   numbers start again at 1 there only when a printed number after the mark counts
   back to 1 (`bars._restarts_by_print`). Tempo marks are read above the top staff of each
   system, from the text layer or by OCR, and count only when every word is in the
   lists of `tempo.py`. A gradual change (`rit.`, `accelerando`; `tempo.is_gradual`) is a
   mark too, but it starts no movement; a short form counts only with its full stop, and
   not when it is nearer to the staff above ("rit" is a syllable, too). Every part prints each mark (`markcopy.py`): the ink of
   the mark is stamped above the staff as header ink, unless the part's own staff
   or the system header prints it already, and a rest is cut at its bar.
   Page numbers and running heads that two or more pages show (a number on one page too, when it is at an outer
   edge in the top margin and is the PDF page number or a neighbour of it)
   are left out of the parts (`headmarks.py`, key `head_drop`). The H-bar has a serif at
   each end; its look is the layout key `rest_bar` (0.8.31, §5.5). A movement of rests only prints "Tacet" (§4.2, tacet, 1.0.0).
   A part whose staves in a system show no notehead and no stem is a rest
   too (`rests=compress`). A stemless note (a breve or whole note) counts as a
   note even without a ledger line, under or over the staff (0.8.50; the last
   bars of the score D Bassus were lost as a rest before): the system
   stays as engraved and the build warns "ink that is not a rest".
   Bars of rests inside a line that is printed (0.8.11, `merge_rest_bars` in
   `lines`, before justify): a run of 2 or more bars is one measure when every
   staff of the line holds, in that bar, one filled rest block (a whole or half
   rest) and nothing else but staff lines and barlines. The bar becomes an
   H-bar with serifs on each staff and the count above every staff
   (`Strip.rest_labels`); the barlines inside the run go, the merged bar keeps
   the number of its first bar, and the line gets shorter (a wider staff can
   fit the page, 0.8.11 to 0.38.1 also fewer re-flowed lines). The test is made for certain: a note, a stem, a
   hollow whole note, a rest of another length, a dot away from the rest, text, a rehearsal mark
   or a printed number keeps the bar as engraved. The rest may be a whole,
   half or breve rest (a block up to 1.2 sp high), with the dot of a dotted
   rest (0.8.56). Pieces 0.2 sp high or less (what a thick or bent staff line leaves beside its
   centre) are no ink, also when they touch the rest block (0.61.2). Lines that are nothing but rests (a rest line, or every bar
   merged) are joined: two or more in a row, one staff each, are one line
   whose count is the sum (`coalesce_rest_lines`, 0.8.56); a title, a mark or
   a number ends the run. A merged rest that starts or ends a line is
   recorded (`Strip.rest_in`, `rest_out`) and counts as a rest at a page turn: the planner, `plan` and the turn report take the
   longest of a rest line on either side and these edges, with the same minimum of 2 bars. A single rest-only bar at a line edge, or a line with no
   barline that holds one rest block on every staff, is a one-bar rest there (`rest_in` or `rest_out`
   of 1): the planner calls it a short rest turn, not a bad one. `Strip.rest_counts` keeps the bars of
   rest of each bar (the cues split a rest by it, §13). Justify gives an H-bar three shares of the
   extra space to a blank gap's one; the blank between an H-bar and the barlines of its bar takes no
   share, so the H-bar alone fills its bar (0.39.1; G0 case `build:hbar-end`). It keeps the count on the middle of its bar; it reads the
   staff-line rows from the staff, since a wide H-bar could be taken for a line. A run whose merge saves
   less than 3 sp is not made. The bar after a clef and key needs the music
   start of its line (the prefix, item 2). `rests: keep` turns it off.

### 4.3 Engine robustness

Ordered by priority. Items 1-3 come before the layout features in §4.2.

1. **No silent loss (safety gate).** "Discard" counts as an owner, so a
   missed staff could be dropped and the run still report ALL OK. Rules:
   - Discard is allowed only for known classes: page title and running header
     zone, footer zone, instrument labels, brackets/braces (the hook of the system
     bracket above the top staff too, 0.65.0; the part of its stroke between the cut at the system
     window and the start of the staff, with its hooks, `bracket_ink`, 1.4.0), gap connectors,
     page-edge artefacts.
   - Discarded ink that holds long horizontal line structure (a missed staff)
     is `_fail`, never discard.
   - Ruled lines that no accepted staff explains (rows with a line across 35%
     of the page, 4 or more within 3 sp of one another, outside every staff) are
     `_fail`: a staff of another size than the page's, such as an organ
     realization printed larger (score E, 0.8.51), was never found and
     its ink went to the nearest staff. `proof.pdf` marks it in red. Before
     the failure, `analyse_page_mixed` (0.8.52) tries the page as two pages:
     the staves of the page's size with the bands of the other size blanked,
     and the other size alone, each an ordinary analysis (its own `sp`). The
     results merge (`merge_sizes`): staves are renumbered top first, a staff
     of the other size keeps `Staff.sp` and `Staff.thick`, a system of that
     size under a system of the page's size joins it when it stands nearer to
     it than to the next one (3 instrument staves and 2 organ staves are one
     system of 5; the barlines are those of the first), and text between the
     staves goes to the staff of the other size just below it. When the pass of one size cuts a system in two (staves
     of the other size stand between its halves), the upper half keeps the printed bar numbers, the tempo mark, the
     header text, and the movement start (1.9.0: before, the empty lower half wrote over them). A staff that
     was accepted but has a line pitch above 1.15 x the page's sp (0.8.61: an
     organ staff 1.26 x larger passed the staff test) counts as the other size
     too, so that its band is blanked in the pass of the page's size. A strip takes
     its `sp` from its staff. A page with a third size, or a staff that is
     still unexplained, keeps the failure.
   - Discarded ink outside the header/footer zones above a budget (per page)
     is `_fail`, and `proof.pdf` marks it.
   - Footer: below the last staff of a page, text farther than
     `PAGE_FOOTER_SP` (6 sp) is footer. From `FOOTER_TEXT_SP` (4 sp) on, text
     that reads as copyright, publisher, rights ("All rights reserved", "droits
     réservés", "diritti riservati", "Rechte vorbehalten"; English, French, Italian,
     Spanish, German words, matched after accents are folded), "Printed in ...", a
     plate number alone ("E.M. Nr. 2093", `vision.PLATE_RE`), footnote ("*) ...") or a page number
     (digits alone, beyond 4.5 sp) is footer too. Staff ink wholly below 6 sp
     (page-edge lines, curl shadows) is footer. A text line 8 sp or wider
     below the last staff, nearer than 4 sp, is read (OCR); one that starts
     with "*" or reads as copyright or publisher is footer.
   - Movement start: a large header text at a system start (at least 1.3 sp
     high and 4 sp wide, starting at most 10 sp after the staff start: it
     stands over the first bar, after clef, key and time; 6 sp before
     0.59.2) restarts the bar numbers. It is not a movement
     when it holds a bracket or is a number alone (a voice cue "35 (Alto I)").
     Such a cue is discarded (label class), not copied into the parts.
   - End barline: a system without a barline at its end (page curl) whose
     last segment is at least 0.75 x the median bar width gets one there.
     A bar number printed next to a cue (the digit touching the bracket) is
     not read; the end barline rule gives the right count there.
2. **Curved and broken staff lines (phone scans).** Detect line pieces in
   vertical bands, link the pieces across bands into one polyline per staff
   line, and fit a smooth curve. Then straighten each staff band (vertical
   shift per column) before ownership. Tolerate broken or faint lines.
   Faint or dotted line starts: the longest solid run of a staff can start
   far right of the real start. `vision.extend_starts` moves the start of a
   staff to the page edge (the first column where the line rows of all staves
   hold ink) when its own 5 line rows hold ink all the way there and the
   spaces between the lines are (nearly) blank. Indents (blank there) and
   labels (text, with ink in the spaces too) keep their start.
   Bent line starts (scan curl): the start as found is where a line leaves
   its row by more than one line thickness. A staff that starts more than
   4 sp right of the median start of the page after `extend_starts` lost
   its start (`vision.follow_lost_starts`; nearer starts are joined by the
   system alignment). It runs after `extend_starts`, so a followed start
   is not extended across the gutter of a two-page scan onto the facing
   page's lines. `vision.follow_start` then follows each line to the left,
   column by column, in the mask of long horizontal runs; the row moves with
   the line by 2 px a column at most. The start is the last column where 4
   of the 5 lines are seen, ended by a gap of 1 sp, at most 8 sp left of the
   start as found (0.59.1). Clefs, brackets and text have no long
   horizontal run, so they are not followed. The clef is still read with
   the average line rows; at a bent start it can be read one line off.
3. **Staff plausibility.** Reject false staves: staff space outside a
   plausible range (tables and engravings give absurd sizes), lines without
   noteheads or a clef, table rules. Non-music pages (title, contents,
   introduction, tables) give "no music" and are skipped, not warned about.
4. **Per-system part mapping.** Mapping by staff count is not enough: one
   score can have several different 3-staff systems (voice + continuo, or
   three trombones). Each system gets its own map, suggested from (a) printed
   labels at the staff start read by OCR, (b) the clef and key of each staff,
   matched as an ordered subset of the full system, and (c) continuity with
   the previous system. Continuo names (continuo, b.c., organ, cembalo,
   harpsichord, theorbo, lute, basso generale) are one part; "Flute" is not one.
  For a system that stays uncertain, the first clue of its suggestion is who plays at the end of the
  system before: when as many parts have noteheads in its last bar as the system has staves, those
  parts are suggested (the resting ones drop out), unless a printed label says otherwise.
   Each label is compared with each part name once. The CLI asks only about systems whose suggestion is
   uncertain. The label text is cleaned (`clean_label`): words of 2 or more
   letters and numerals stay, one letter repeated ("eee") is OCR debris, and
   a bare numeral in brackets stays a name with its brackets, "[I]", "[II]",
   "[III]" (read "[1]", "[11]" too; 0.8.54). A label box up to 3.2 sp high is read when it is
   under 4 sp wide; when OCR gives no word of 2 letters, the strokes are counted (`bracket_numeral`:
   a bracket, one to three upright strokes and a bracket give "[I]" to "[III]"; 0.61.3). Brackets round a name of 3 or
   more letters are dropped; type them in `parts` when the name is not in the
   score and the part should show them. A bracketed label just above a staff start
   ("(Alto)") is label ink; a piece of ink that joins it from above (a lyric of the
   staff above that touches its bracket) is cut at the top of the label: the part
   below is label, the part above is decided as text in the gap (0.60.4).
   - The reference is the system with the most printed labels (page 1 often
     names every part), not the most staves. Label matching knows continuo
     names as one part (Continuo, Basso continuo, Organo, B.C.) and common
     abbreviations ("Vla I" = Viola I). Labels and part names are compared
     without accents (`mapping.fold_accents`: NFKD, marks dropped, œ æ ß as oe ae
     ss), so "Violoncéllo", "Cör" and "Cœur" equal Violoncello, Cor and Coeur. When the reference's lowest part is a
     continuo, the bottom staff takes it and no other staff does. Bottom
     alignment for an unlabelled staff costs at most 0.9.
   - Systems: a narrow gap without bracket or barline evidence is joined only
     when it has some ink (0.15) at the system start or the page has fewer
     than two bracket-joined gaps; and then it is cut only when no neighbouring
     gap of the same size (within 3%) is joined without ink at the system start
     either; the connector is looked for at the start of the staves as found and
     at the start after `extend_starts` (`Staff.x0_found`, 0.8.23: score A p17)
     (0.8.22: seven equal gaps on a page without a start connector are one
     system; a neighbour with a bracket makes the blank gap a real break).
     The operator can join two systems the analysis took apart:
     On a page where eight or more gaps have a solid connector and no
     connector is weaker than 90 %, a gap without one is never joined by its width (two systems of
     a full score, `group_systems`).
     Musical structure comes before spacing (`vision.break_evidence`, 1.0.0-rc.4): a gap that the
     rules above would join by its width is a break when (1) the start line of a neighbouring gap runs
     solid at some columns and the gap itself is blank there (the bracket ends above and starts again
     below), or (2) the barlines drawn on the two staves do not stand at one x (`barlines_disagree`:
     4 or more columns on each staff, at most a quarter in common), or (3) the two staves start 3 sp
     or more apart. The gap size decides only when none of these shows anything. The system is not
     marked uncertain then (not built: no place in the record for it).
     `system_joins` in the layout (`p5:4` = no system ends after staff 4 of
     source page 5; `vision.join_groups`, applied right after `group_systems`).
     Safety gate: a staff track within 1.6 sp of
     an accepted staff counts as that staff, and so does a track whose centre lies on the lines
     of an accepted staff, 1.1 sp out (beams under the staff pull its centre to the bottom line,
     0.61.4; rows of ledger lines over fast high notes track with two lines of the staff, centre
     1 sp above it; a staff never shares a line with another; `track_explained`).
   - A system with more than 1,000,000 ordered subsets of the reference staves (a full score: 14
     staves in 28 slots) is mapped staff by staff (`_map_large`), with the same costs.
   - Costs: a part in the previous system -0.4 also when the staff count
     changes; clef of another family +0.8, another line +0.3; two braced
     staves on slots not braced in the reference +1.0, the reverse +0.2. A
     system whose best map is the map of the certain system before it, by a
     margin of 0.3 or more, is taken ("continues previous system"). A voice
     cue in the system header, "(Alto I)", is the top staff's label. A system
     starting 1-4 sp right of the other systems of its page takes their median
     start, when at least 80% of the columns between have ink on 4 of its 5
     line rows (`ownership.align_page_starts`: the clef hid the short line
     start). A bracket before a later start does not move it (0.59.1).
   - Clefs: read as clef and line: G2 (treble), G1, C1 (soprano), C2 (mezzo),
     C3 (alto), C4 (tenor), C5, F3 (baritone), F4 (bass), F5. The clef area
     starts 0.25 sp after the staff start and ends 3.4 sp in. It is compared
     with the Bravura clef glyph at each position, staff lines drawn into
     both, by normalised cross-correlation of slightly blurred images. A G
     clef reaching 1 sp beyond both staff edges is G; two dots one above the
     other at the clef's right end make it F, on the line between them. A
     column with ink through 90 % of the window height (3 sp above to 3 sp
     below the staff) is a barline or bracket and is removed; so is a column
     with ink through 97 % of the upper half (window top to the bottom line)
     or of the lower half (top line to window bottom): a barline that ends at
     this staff, at the last or first staff of a bracket or system (0.46.0;
     it touched an F clef and read as G2 or C3). The clef is read at start offsets 0, +0.5, +1 sp and the
     best match wins. A staff whose line spacing differs from the page's space by more than 8 % is read at
     its own spacing (0.61.8; a page with staves in three sizes read G2 as G1). At a bent staff start (a
     scan that curls near the binding, or a turned page) the lines can run up to a space off the rows fitted
     along the staff: the 5 lines are traced from the first band where the staff-line pixels cover all 5
     rows (up to 40 sp after the start) to the clef window, in steps of half a space with one common shift
     of at most 0.3 sp a step. The clef read against these local rows wins when it is a common clef with a
     match of 0.55 or more; a start that curves inside the clef window fits neither row set well, and a rare
     clef read there gives way to the reading on the staff's rows (0.61.8). G8: a G2 clef with a small 8
     below (item 13; up to 2.0 x 1.4 sp when 1.35 times as high as wide, 0.61.8). Rare clefs
     (G1, C2, C5, F3, F5) need a lead of 0.05 over the best common one,
     because scattered misreads break the mapping. A part's clef in the CLI is
     the one read most often over its systems. Without Bravura: shape rules
     (G2, C1-C5, F4).
5. **System grouping without a solid connector.** Mensurstriche (barlines
   only between staves) and dotted lines in scans break the "solid column"
   test. Group by bracket/brace, left barline with holes allowed, and the gap
   pattern of the page. The rhythm of the page too (0.8.53): two small
   neighbouring groups are one system when together they have as many staves
   as the full systems of the page (the largest size of 3 or more that two
   groups have), they start at one x, and the gap between them is no wider
   than 1.1 times the widest gap a connector proves to be inside a system (a
   first system with no connector between its instrument and organ staves,
   2 + 2, on a page of systems of 4). Pages with one system size only keep
   every cut.
6. **Text ownership rules.** Lyrics and figured-bass numbers belong to the
   staff above. Applied before the "midpoint" review rule, so a lyric-heavy
   page does not give 30+ review items. An item joins a row when its box
   overlaps the row's band by half its height (descenders, hyphens), not only
   by its centre. A text line (3+ items over a quarter of the staff width)
   belongs to the staff above wherever it sits in the gap. A syllable
   attached earlier to the staff below joins its line when it lies inside the
   line's band and span, is under 2.6 sp high, and does not reach toward the
   lower staff. Preference: the occasional miss on a single word over lines
   of text with missing pieces.
7. **Multi-work PDFs.** A PDF can hold many pieces. `new` lists the pieces
   found (title text above a first system, page ranges), and the operator
   chooses one or more; each becomes its own library item.
8. **Memory.** The engine processes page by page and keeps only compact
   results (strips, or a compressed cache per page, §12.4). `detect` and `build` use
   worker processes (`PARTITOR_JOBS`, `--jobs`; §4.4); the memory cap
   (`PARTITOR_MEMORY_MAX`) covers all workers together. The build line `workers: N; the largest
   peaked at P MB, of which up to S MB is shared with the main process: its own memory A MB to P MB`
   (0.8.48, `parallel.worker_memory`): P is the peak resident size of the largest worker
   (`ru_maxrss`), which counts the pages it shares with the main process after the fork; S is the
   main process at the fork (`VmRSS`). Both are of this command only (0.56.0): `os.wait4` gives the
   peak of each worker, and `detect` and `build` start a new record (`parallel.reset_fork_record`);
   before, a menu session gave the largest worker of all its builds. Before 0.8.48, the line gave P alone as the worker's memory (cold
   item 0003: 1225 MB, while the whole run peaked at 1.84 GB with 3 workers). Checked on item 0001:
   range 127-326 MB, sampled private memory of the worker 162 MB.
9. **Page-edge artefacts.** Book-spine shadow, dark scan borders and corner
   marks are found and discarded as a known class. A letter of the text layer at the place of a staff
   name is not one, though it touches the edge (0.63.7).
10. **Scan conditioning (poor scans, light grey print).** The engine tolerates
    poor phone scans (low resolution, uneven light, grey or colour paper,
    light grey print). Steps before staff detection:
    - Flatten the background (remove shading and spine shadow gradient).
    - Local (adaptive) threshold instead of one global threshold.
    - Stroke repair: close small breaks in staff lines and stems; thicken
      strokes thinner than a minimum (a fraction of the staff line
      thickness).
    - Despeckle: remove isolated noise below a size limit relative to the
      staff space, so staccato dots and augmentation dots stay.
    - Output stays pure black on white (1-bit). `ink: darker` makes thin,
      light print bolder.
    The safety gate (item 1) also covers this step: ink removed as noise is
    counted and reported.
    A staff is five lines whose gaps each lie below 1.3 sp of the page's sp, and
    whose mean gap lies above 0.65 sp; one gap may stand 0.05 sp below that
    bound (0.8.65; 0.8.60: each gap above 0.65 sp, the bound was 0.7 sp). The bounds are not equal: a
    staff 1.3 x larger than the page size (an organ realization) stays outside,
    so that the page is read as two sizes (item 12 of section 12); a smaller
    staff is found even when the centre of one line is measured 1 px off.
    Row runs closer than one line thickness are merged (a bent line), but not
    when the merged run would be thicker than one line (3 x thickness + 4 px):
    a scan with smeared lines, 9 to 12 px thick and 5 px apart, kept only two
    of its five lines and lost the staff (0.8.62).
    Dense beams of an engraved score are long horizontal runs too (0.61.4). Five runs in a row
    whose first run is weaker in the line mask than the run after the five, while the five runs
    from the next one fit with gaps more even by 0.1 sp, start one run lower (a beam above the
    staff is not its first line). They start one run lower too when
    the first run is under 0.75 of the median weight of the five after it and those five fit
    (0.63.3, `vision._ledger_first`): a row of short ledger lines of a high passage at the staff
    spacing was line 1, and the notes read two steps too low. A second pass (`_beam_staves`) reads the runs that no staff
    took: five runs at line gaps among the next seven, the runs between them passed over (a
    beam inside the staff), and one run too tall for a line (a beam on a line) may take the
    place of a line when it covers the row the other four lines give. It adds nothing to a page
    the first pass reads whole.
    The staves of one system start together. A staff that starts more than
    4 sp right of its system is an indent, unless a barline or bracket runs
    solid through the gap between it and its neighbour at the system start;
    then it takes the start of the system (0.8.60: a tilted staff with broken
    lines left of its notes lost its clef and key).
11. **Group outputs (for example "Trombones").** Besides one PDF per part, an
    item can define named groups. A group is an ordered list of parts that
    print together as a small score: the selected staves only, joined by a
    bracket, all other staves left out. The layout model (§5) applies to the
    group as a whole.
    - `partitor groups ID` (item menu `g`): `Name=4,5,6` sets a group (part
      numbers; score order kept), `Name=` deletes it. One more PDF per group,
      numbered after the parts. The title band and title page list the
      members.
    - Staff distance: key `group_gap` (staff spaces, bottom line to the next
      top line, 1-40, default `source`) stacks the staves of a group line, and
      of a part on two staves, at that gap. The staff space is that of the
      first staff of the line, also on a page with two staff sizes (0.8.89;
      before, the page's). The 0.5 sp ink guard and the
      system gap rule (§5.3) stay. Per group or part:
      `set ID "Trombones:group_gap=5"`.
    - A group line prints only the staves of its parts that the source prints
      there. When the staves change from line to line, each staff is labelled
      with a short name (words of 5+ letters cut to 3 and a full stop; the
      operator can give one part its own: `set ID "Alto Trombone:short=A. Tbn."`,
      `:short=auto` brings the rule back, at most 24 characters) in a
      label column, right-aligned before the bracket, the same width on every
      line. When they never change, the first line has the full names. A
      system without any of the group's staves is one multi-bar rest line.
    - Staves of other parts between the group's staves leave no space: each
      part's staff is cut out alone and stacked at the source's staff
      distance, more only where ink would come closer than 0.5 sp.
    - Re-flow of a group (0.3.0-dev.34 to 0.38.1): removed in 0.39.0 with re-flow (§4.2
      item 2). A group's staff is as large as its longest source system allows; ledger is wider.
12. **System window.** A staff owns no ink left of its system start - 0.3 sp or
    right of the system's widest staff end + 1.5 sp (one staff's line end can
    be short on a scan, so the widest one counts). Outside: `bracket` (left,
    within 2 sp) or `edge`. The first letters of a word above a staff (a tempo mark
    that starts left of the staff) stay whole and go to that staff (`word_starts`). A component that reaches from the music into the
    edge is cut at the window; a lone header stroke (narrower than 1 sp)
    outside the window is `edge`. A small speck (under 0.6 sp², under 1 sp)
    wholly right of the widest staff end + 0.25 sp is `edge` too.
13. **Ambitus.** Even one note affects the ambitus, and it decides which
    instrument can play the part. Continuo parts are excluded unless forced.
    Values are stored and correctable.
    - Default (1.0.0-rc.3): a new piece has the layout key `ambitus: auto`: the ranges read from
      the notes are printed, ringed on the proof and asked about where in doubt. With `off` a range
      from the notes (`from: auto`) is not printed or asked about (`clef.ambitus_shown`); a range by
      hand (`operator`) and `on` print. A piece without the key (made before 0.61.0) prints as
      before; one made by 0.61.0 to 1.0.0-rc.2 has `off`. The gate for `auto`: on the three
      benchmark scores, with the checks answered, no range printed as certain is wrong.
    - Detection, per staff at analysis: the staff's ink after the clef, staff
      lines removed, gaps up to thick + 2 closed, holes filled (half and whole
      notes; the fill starts at the top left corner of the window, or in a border
      of background round the window when ink stands at that corner), opened with an ellipse 0.8 x 0.7 sp. Blobs 0.9-2.0 sp wide and
      0.7-6 sp high with at least 35 % real ink are noteheads (a taller blob:
      a chord or a head with filled ledger lines; its top and bottom bands of
      real ink 0.45 sp or more high are the heads). A block (fill > 0.88,
      under 0.9 sp) is a rest. A bar whose real ink on the staff (lines
      removed) is one filled block 0.8-2.2 sp wide and 0.25-1.2 sp high
      (fill 0.85 or more), its middle inside the staff and in the middle half
      of the bar, with at most the dot of a dotted rest, is a rest bar and
      gives no head (`clef._rest_bars`, 0.62.1): a breve rest that fills the
      space under the 4th line read as a head at step 5. It is the rule of the
      rest-bar test of build (§4.2 item 9), read on the page. A rest
      beside notes in one bar is not judged. Printed bar numbers are blanked.
    - Ring gaps are closed with a 0.4 sp round kernel before the fill; a
      single head is 1.1 times as wide as high or more; 1.2 sp each side of
      every barline and the staff end are blanked; a candidate whose columns
      hold wide ink (0.35 sp) 1.7 sp or more high is a digit; within 7 sp
      after the clef or a barline, a pair at one x or ink filling both staff
      halves in the columns is a time signature. Some whole notes are still
      missed.
    - A head just outside the staff touches the outer line; a head further out
      needs every ledger line between it and the staff, each a thin line
      beside the head on both sides (letters and figures have tall strokes).
      LilyPond draws the ledger line only 0.2-0.3 sp past the head; a second
      test accepts it (`ledgerlines._ledger_stub`, 0.63.4): a thin line unbroken from
      the head, 0.15 sp (2 columns) or more, with no ink 0.45 sp above or below,
      that starts 0.2 sp from the blob at most (past a stem). A head in the space
      beyond a ledger line can join that line into one blob that is too high for
      the shape test: the blob is cut at the line and the outer part is tested
      (`ledgerlines._joined_head`). Heads at steps 17-19 and -9 to -11 count too (C7
      above a treble staff is step 19). The newer ledger test reads the ink before
      the barlines are blanked (the blank of 1.2 sp cut the ledger line of a note beside a
      barline), and a joined head that the search window cuts is not judged by its fill (a
      full rest is a full shape; a cut head is one too). What these newer rules find is added
      after the older rules, so it never removes a head they read.
    - Each extreme stores its bar index. The proof label, `show` and menu `k`
      give the bar. An extreme seen on one staff only and 3+ steps beyond the
      next, 2+ ledger lines out, or 4+ steps beyond the next, is a doubt
      (one per side: `ambitus_report(...)["sides"]`).
    - Candidates (AMB-PICK, 0.63.0): each staff keeps its `AMB_CANDS` (3) lowest
      and highest distinct steps, each at its first place in read order
      (`clef.staff_ext`, `systems[].ext`: `[step, x, bar index]`). The candidates
      of a part side are the merge of its staves, extreme first, then score order
      (`ambitus_candidates`). An item analysed before 0.63.0 has no `ext`: one
      place a staff, from `steps`. A doubtful side that is not checked is asked
      after an interactive analysis and in menu `k` (`check_ambitus_side`): its
      candidates are listed with numbers, and the proof rings the first `AMB_SHOW`
      (2) that are not struck with the same numbers. `xN` strikes candidate N (not
      a note): `ambitus.<part>.struck` holds its place `[sid, staff, step, x]`,
      never the number; a place matches with the same system id, staff and step
      and |dx| ≤ 1 staff space, so a new analysis keeps the strike while the
      place stays, and loses it on a new system id. The staff's end is then its
      next candidate that is not struck. `uN` takes a strike back, as does
      `history --back`. Enter uses the range as it is and marks the side checked
      (S18: first it strikes the best candidate when `clef.enter_strike` says so: seen once, 3 or
      more steps beyond the next candidate, that next one seen at 2 places or more; the prompt
      and the web card (`data.enter`: `strike`, `range`) say so, `uN` takes it back)
      (`ambitus.<part>.checked`: `[side, sid, staff, step, x]`); a check holds
      while the side's best candidate stays at that place (`refresh_ambitus`
      prunes it). A range, `auto`, `on` or `off` sets the part as before.
    - Ledger health (AMB-PICK, 0.63.0): each staff counts its heads at the first
      ledger step (-2 and 10) with the ledger-line rule (accepted) and without it
      (loose: `ledger_counts`); the analysis writes the sum of the piece
      (`ledger: [accepted, loose]`). With 30 or more loose heads
      (`LEDGER_MIN_LOOSE`) and accepted under 10 % of them
      (`LEDGER_FAIL_SHARE`), the notes on ledger lines are not read
      (`ledger_unread`): a range from the notes (`auto`, `on`) is not printed
      (`ambitus_shown`) and the problem `ambitus.unread` asks to type the ranges,
      use them as read (`ambitus_ledger_ok`) or set no ambitus. Under 30 loose
      heads the health is not judged ("few"). An item without `ledger` is not
      judged (`DERIVED_SINCE`: the item menu offers an analysis again).
    - Steps are stored per staff (`systems[].steps`: [lowest, highest] above
      the bottom line). The part's range follows its maps and clefs. Clefs are
      smoothed along the part first: a clef unlike both neighbouring systems,
      which agree, takes theirs (a part on two staves: each staff on its own); a part with G8 on a quarter or more of its
      staves is G8 where G2 was read. Accidentals are not read: letter names
      only. In a tall blob (chord) a run of rows below the first counts as a
      head only if its widest row has 0.75 or more of the ink of the
      widest row above it: the flag curl of a stem-down eighth is
      narrower (0.6) and is not a head. The ratio is relative, so it holds
      at every scan size; a head split by line removal keeps both runs.
    - Clef G8 (treble with an 8 below, vocal tenor): a piece with a hole,
      0.5-1.7 sp high, 1.2-4 sp below the staff, centred under the clef;
      bottom line E3. An 8 that touches the clef's curl joins it into one
      blob too wide for a digit: a second window, 1.7 sp below the line,
      under the curl, takes the 8 alone. Without an 8 there (0.8-2.6 sp after
      the staff start, to 4 sp below), the search runs again under the clef as
      found: centred from its left edge to 0.3 sp past its right edge, to
      4.6 sp below the line (0.46.2: a clef that starts 1 sp late has its 8
      near 2.8 sp); there the piece must be 1.3 sp high or more and 1.35 times
      as high as wide, so that a letter of a label under the clef is no 8. The ambitus is drawn in the clef
      read from the score, at the staff positions of the source. Names are
      the pitch on the staff: G8 has the bottom line of G2 (E4). No clef
      transposes, and G2 is never changed to G8.
      An 8 that touches the top of the clef of the staff below is owned by that staff (one blob over 2 sp
      high): its top 1.6 sp are tested as an 8 too, 0.6-1.4 sp wide, 1.2 times as high as wide, with a hole
      (1.0.2, `ledgerlines._eight_on_next_clef`).
    - `score.yaml` `ambitus: {part: {range: C4-F5, from}}`. `from`: `auto`
      (computed, refreshed on every save), `on` (computed for a continuo-like
      part), `operator` (`set ID "Part:ambitus=C4-F5"`, never overwritten),
      `off` (default for names with continuo, b.c., organ, cembalo,
      harpsichord, theorbo, lute, basso generale: figures and realisations
      mislead; "Flute" is not one of them: the word `lute` counts only when no `f`
      stands before it). `=auto`, `=on`, `=off` change it. `show` lists every part's
      ambitus.
    - Printed in the first-line indent at staff size, in place of the part
      name: a short staff with the clef and the two notes as black noteheads
      without stems, stacked in one column at 80 % size (cue size; a second
      apart: the upper head beside the lower, as in a chord), ledger lines as
      needed. The first line is indented for it when there is room (8 sp + 1.5
      sp), else it stands beside the part name in the heading; on a title page
      under the name. Group scores: the first line shows each staff's ambitus
      in the label column instead of its name; later lines keep the short
      names. When the first line is shorter than the longest line by the width
      of the longest full name (and 4 sp), it is indented and the full names
      stand left of the ambitus; with no such room, only the ambitus shows.
    - Wrong extremes come from clef misreads, lyrics under ledger notes,
      filled ledger lines and staff-line remnants. The operator corrects what
      remains. See `KNOWN-LIMITS.md`.

---

### 4.4 Parallel page analysis

`detect` and `build` analyse the pages in forked worker processes
(`fork_map`; no threads). One worker takes one page. The number of workers is
`--jobs`, else `PARTITOR_JOBS`, else auto (one CPU stays free, at most 6, and
as many as the memory cap holds at about 36 bytes per pixel of the largest page
plus 0.1 GB per worker (A4 at 400 dpi: 0.6 GB; a ledger page: 1.1 GB), plus 2 GB for the
main process). `--jobs 1` runs in one process, page by page. A system without fork (Windows, or
the browser by its `can_fork` hook) always runs one job; it gives one `jobs:` warning when more than
one job was asked (`--jobs` or `PARTITOR_JOBS` above 1) (§12.6). On a large computer the browser has a second worker of its
own for the pages (the hook `page_pool`, §12.6); that is not a job.

- **Same output.** Parallel and single-process runs give the same
  `layout.yaml`, preview files, system ids, titles, check counts and printed
  text, in page order. A worker passes system base 0 to the analysis: the
  system index is only a key inside one page (barlines, repeats, system
  window, owner code). Ids and records use the place of the system on its page
  (`p3.s2`), so the parent needs no renumbering.
- **Small results.** A `detect` worker runs the gate line and the preview
  itself and returns only the system records, the preview section, the title
  and the composer. The large owner image never leaves the worker.
- **Progress.** The parent prints one self-overwriting line per page
  ("waiting for its worker"). With workers it ends with the worker count, the
  memory of the largest worker and the analysis time. A single-process run
  prints no such lines.
- **OpenCV.** The parent stops the OpenCV thread pool before the fork and
  starts it again after (a pool copied into a child hangs). `new` analyses and
  builds in one process, so this holds across both steps.
- **Failures.** A worker that raises, calls `_die` or is killed (out of
  memory) ends the run with its message; the other workers are stopped.
- **Rest lines (0.8.87).** The multi-bar rest lines of a part or group
  (`fill_rests`, `merge_rest_bars`, and for a part `coalesce_rest_lines`) are made
  in the render worker of that part, not in the main process before the fork.
  The parts are the same; the main process keeps the raw lines of each part.
- `pieces` still analyses in one process.

---

## 5. Layout model

### 5.1 Page turns decide the page count

| Content pages | Page turns |
|---|---|
| 1-2 | 0 |
| 3-4 | 1 |
| 5-6 | 2 |

Two pages fit on a music stand. A part of 1.3 pages costs the same as a part
of 2 pages, so the space is used for size and clarity. A third page adds a
turn, and paper page turns are hard in performance. Rule: **smaller and 2
pages is better than larger and 3 pages.**

### 5.2 Order of decisions (`pages: auto`)

0. Paper `ledger`: the staff is the largest that the page width and
   `max_staff_mm` allow; steps 1-2 do not apply. Pages and turns follow; the
   gap still tightens toward `gap_min` before a page is added. With `pages=N`
   the size is the largest that fits N pages.
1. Find the smallest number of page turns that can hold the part with staff
   size >= the floor and gap >= the tight floor.
2. Inside that page count, make the staff as large as possible, up to the size
   ceiling.
3. Use the normal gap if it fits. If the last 1-3 lines do not fit, reduce the
   gap step by step toward the tight floor before reducing the size, and
   reduce the size before adding a page turn.
4. A part with an odd page count (for example 3) ends there. There is no blank
   fourth page.
5. The last page holds at least 3 lines: lines move from the pages before it,
   the page count stays. A single line alone on a page looks like an error.

Fold-out parts (`foldouts: on`, §5.7; 0.8.44): steps 1-3 count the real turns of the plan
(`render.layout_turns`), not `turns(pages)`: a fold-out shows three faces with no turn between
them. A tie in turns goes to fewer fold-outs (a fold-out is work, like a page), then to the larger
staff, then to the wider gap. So `foldouts: on` alone can give a smaller staff with a fold-out in
place of a turn while playing. Before, a fold-out counted as pages, and the size ignored it.

Operator overrides: `pages=N` forces the target, `scale=F` sets the staff size
against the source, `expand` / `contract` move one step (size first, then gap).
Each command reports when the page count changes.

Size ceiling: `max_staff_mm` (default 8 mm). `scale` has no default: the staff
can be larger than in the source, up to the ceiling or the page width,
whichever is smaller.

A staff height in mm (the ceiling, the floor, `plan`, the build report) is taken
from the measured distance of the staff lines (`Strip.line_sp`, sub-pixel; the
median of the part's lines). The whole-pixel staff space of the page printed a
staff about 2 % above the size stated. Other layout distances keep whole pixels.

### 5.3 Staff gap

- A line that starts a movement gets double leading above it, so the eye sees
  where the movement changes.
- One fixed gap for the whole part, on every page, so the eye can predict where
  the next line is. Leftover space goes below the last line.
- The gap has a minimum and a **maximum**: too much space is as bad as too
  little, because the eye loses the next line.
- Skyline nesting is only a fallback, when a part cannot fit its target
  otherwise.
- Defaults: `gap` 10 sp (floor `gap_min` 7 sp; set key `min_gap`). `gap` is the widest leading;
  the layout uses it unless a smaller gap (not below `gap_min`) saves a page
  turn. The values come from test prints. They are estimates, not measured
  preferences.
- Group scores: the gap between systems is at least 1.5 times the space
  between the staves of a system (and at least `gap`), ink at least 3 sp
  apart, so systems stand apart from their staves. On the last page, free
  space goes between the systems, up to 2.0 times the inner space
  (`SYSTEM_GAP_LAST`).

### 5.4 Page-turn layouts (3+ content pages, printed double-sided)

| `turn` | Physical pages | Turn points |
|---|---|---|
| `2` (default) | p1 title page only; p2 + p3 = content 1 + 2 (spread); p4 + p5 = content 3 + 4 | Free turn before the music starts; turn after content 2 |
| `1` | p1 = content 1 with title band; p2 + p3 = content 2 + 3 | Turn after content 1 |

1-2 content pages: single-sided, title band on content page 1, no title page,
no page turn: the two pages lie side by side (since 0.8.42 the planner, the turn
list and `plan` agree with §5.1; before, they counted a turn after page 1 and
could add a page to put it at a rest). With `duplex: on` the two pages are one
sheet, front and back, and the turn after page 1 stays.
Layout `2` is `title_page: auto` (default; `off` keeps the title band). A part
gets the title page when its music fills 3+ pages with the title band and
still 3+ pages without it (content pages then carry only the running head) and
print is double-sided. Title page: title, subtitle, part name, composer, and
the members of a group, centred in the upper third.

Page turns at section boundaries. Page breaks are chosen over the whole part
at once (dynamic programming), not first-fit. One planner does this for every
part since 0.8.41: `turnplan` (§5.7), exact, with the costs below
(`render.plan_costs`). The planner before it (`plan_pages` until 0.8.40) added
the cost of a short last page after its search and could leave 1-2 lines on the
last page (rule 5 of §5.2); `plan_pages` is now a short form of `plan_faces`.
Single-sided print (`duplex: off`) has a turn after every page and no title
page. A turn follows each recto
(physical page 1, 3, 5; with a title page, page 1 is the title page). A turn
may fall only before a section boundary: a movement start, a line that opens
with a rehearsal letter (a new section after a repeat), or a multi-bar rest on
either side (the player turns while resting). Costs: 100 per turn elsewhere,
30 per page, 50 for a last page under 3 lines, a small cost for unfilled
pages. Both layouts are planned, `2` (title page) and `1` (title band on page
1); fewer bad turns, then fewer pages win, a tie keeps the title page. So a
section that fits on two pages starts on a verso and needs no turn. The layout
is chosen automatically; there is no `turn` key.

Repage and turns while resting. A build saves the finished lines of each part
(`lines/<part>.lines`). `partitor repage ID [part ...]` loads them and runs
the page planner and `render_part` only; nothing is analysed again. It sets
`turns=rest` for the parts. The lines file holds the fields of a line only: the ink profiles are
computed again by `repage` and `pages` (0.8.79). With `turns=rest` a turn (after each recto) is
allowed only where a multi-bar rest line of 2+ bars is the last line of the
page or the first of the next (`rest_turn`). Order of choice: a rest (cost 0),
a movement start with no rest (150, listed as "check attacca"), anything else
(1000, a rehearsal letter too). A turn of the last kind happens only when the
part has no better place; the build and `repage` then warn `turn-while-playing`
with the PDF page and the last bar. The weight against under-filled pages is
40 (squared unfilled share). A manual break (`Part:breaks=45,60`, "break
after bar N") ends a page at that bar; the line must end at the bar. The lines are those of the
source: a break bar inside a line gives the warning `bar is inside a line` (0.8.47 to 0.38.1, re-flow
ended a line after each break bar). The
planner shifts the earlier pages so that the break falls on a verso when it
can. The report lists each turn: PDF page, last bar, rest length. Only keys
that do not change the lines apply (`turns`, `breaks`, `duplex`, `title_page`);
`group_gap`, `gap`, `pages`, `paper` and margins need `rebuild`,
which also removes the saved lines of the parts it builds and writes new ones.
`rebuild` keeps `turns` and `breaks`. Open: the rest of one bar does not count
as a rest to turn in; a group line counts as rest only when every staff rests.

### 5.5 Page and typography

- Paper: Letter (default), A4, ledger (17 x 11 in, landscape, 1224 x 792 pt)
  for a larger staff. Ledger has the height of Letter and 2.16 x its line
  width (usable 401.8 mm against 185.9 mm at 15 mm margins), so a part held
  small by its source line width can reach `max_staff_mm` (8 mm). Cost: lines
  per page fall by the same ratio, so about twice the pages and more page
  turns. Geometry reads width and height from the paper table; no code assumes
  portrait. Duplex: the spine stays at the left edge of a recto (the 11 in
  short edge) and `gutter` is added there as on Letter; print double-sided,
  flip on the short edge (a printer driver may name the edge by the sheet:
  check the preview). `Name:paper=` sets the paper of one part (0.8.4; the item
  paper is the default). Width (0.62.0, P-046, option B): the staff is at
  `max_staff_mm`, so the lines of a part filled 0.44 to 0.61 of the text
  width. Their blank gaps now stretch up to 1.35 times the longest staff
  (`render.ledger_width`, `LEDGER_STRETCH`), never past the text width at that
  staff size, so the size and the pages stay; a block still narrower than the
  text is centred (equal room left and right, `draw_face`). The first-line
  indent and the short last line of a movement are measured on the longest
  staff, as before. Open: the source
  strips are 1-bit images enlarged about 2.2 x; not measured on a print.
- Small left and right margins, to give the width to the staff. Top and
  bottom margins large enough for the title band and folio. Keys
  `margin_top`, `margin_bottom`, `margin_side` (mm, default 15), floor 5 mm.
  Margins stay inside the printable area of a home printer (about 5 mm); check
  on your printer.
- Double-sided print (`duplex`: `auto` = over 2 pages, `on`, `off`): the spine
  margin is `gutter` mm (default 5) wider than the outer margin (half added at
  the spine, half taken from the outer side), so the text width and the staff
  size are the same on recto and verso. Page 1 is a recto (spine at the left).
  Running head at the outer side.
- Binding allowance (`binding`, mm, default 0 = off; 0.8.4): for a punch or a
  comb binding. The outer margin stays `margin_side` and the spine margin is
  `binding` wider (`gutter` is not used then): `margin_side` 8 and `binding`
  12.7 give 8 mm outside and 20.7 mm at the spine, a text width of 187.2 mm on
  Letter (15 mm and `gutter` 5: 185.9 mm). A part of 3 pages or more is bound
  (`duplex: auto`); a part of 1 or 2 pages prints single-sided, with no
  allowance. The staff is sized as for a bound part unless `duplex` is off, so
  a short part keeps its staff size. Per part: `Name:binding=12.7`,
  `Name:margin_side=8`. The default stays 0, so old items print as before.
  A punch of three holes has its outer holes 4.25 in apart, centred on the 11
  in edge; a hole centred 12 mm from the edge and 8 mm wide ends at 16 mm.
- Size targets: large noteheads. Floor `min_staff_mm` (5 mm), ceiling
  `max_staff_mm` (8 mm), staff height from top line to bottom line. Estimates, not measured
  preferences.
- Fonts (OFL, embedded as subsets): EB Garamond for the text, Source Sans 3 for the
  two small marks. Title page / title band: title centred, subtitle below, composer
  right, part name in SemiBold. Running head on later pages: composer (short) —
  title — part. Folio: n/N. Bar numbers: Source Sans 3 Medium, upright; rehearsal
  letters: Source Sans 3 Semibold. A plain sans keeps its shape when a part is copied
  again and again; the digits and capitals are 0.65 em high, inside the 0.72 em that
  `bar_mark` and `reh_boxes` reserve. Files: EB Garamond Regular, Italic and SemiBold
  with `OFL.txt`; Source Sans 3 Medium and Semibold (release 3.052R, unmodified) with
  `SourceSans3-OFL.txt`; all in `share/fonts/`. Lookup: `PARTITOR_FONTS`, then
  `share/fonts` next to the engine. Missing files: Times (built-in PDF font), for the
  two sans kinds Helvetica; no failure, a warning names the files (`detect`, `build` and
  `repage` warn; 0.8.77).
- Look and feel target: modern Bärenreiter / Breitkopf parts.
- Line width: the longest staff of a part sets the width. Shorter lines are
  justified: space is added only in blank gaps between glyphs (columns with
  staff lines only, 0.25 sp or wider; gaps inside text outside the staff band
  do not count, so lyrics and titles stay whole), the same amount in each gap,
  not before the clef end (4.5 sp). Engraved glyphs are never stretched. A
  movement's last line under 60 % of the width stays short. Multi-bar rest
  lines are drawn at the width; the H-bar spans the measure, with a serif at
  each end. In a group score the rest line keeps the system bracket.
- Long strip (1.0.0, P-057, layout key `strip`, `set ID "Part:strip=on"`): the part plans no page turn and the
  fold-outs are off (`render.strip_on`): single-sided, no spine margin, no title page, `layout_turns` = (pages, (0, 0)),
  `turn_list` = []. `draw_face` adds the order mark (`2/4`, right top corner, an arrow to the next page) and, on each page
  but the last, a dotted line 2 mm in from the right edge with "tape here"; `render_part` writes `<part>-assemble.txt`
  (`typography.strip_text`; the part record keeps it as `assemble`). `plan` ends with `cli_items.STRIP_LINE` when no
  option has a turn in a rest (`strip_hint`); the page of the options (plan.option) then shows a button with the typed command.
- Tacet (1.0.0, layout key `tacet`, `set ID "Part:tacet=off"`): in a part, a movement in which every bar passes
  the rest test (`lines.rest_only_bars`; a line made of rest runs counts; a line that cannot be read, a bar with a
  note, a mark, a number, a doubtful rest or a notehead read by the analysis (`Strip.heads`, from `systems[].steps`) does not) is drawn as one line: the movement title and the word Tacet,
  no staff, no barline (`tacet.apply_tacet`, `RestRun.tacet`). A part with rests only in the whole piece prints
  that line alone. The part record keeps `tacet` (the movement numbers) and `movements`; each is a problem
  `part.tacet` (look). The key is `off` when it is missing; `new` writes `auto`. A group is not changed.
  A part in the `parts` list that no system maps to a staff (the source never prints it) prints one page: the
  part name and the word Tacet (`tacet.whole_piece_tacet`; staff size and title block from the first part that
  has a line; with `tacet: off` it gets no file, as before). A part with a staff in every system that is
  idle in all of them (`build`: only `RestRun` items, no `Strip`) gets that page too (1.1.0).
- H-bar look (0.8.31, layout key `rest_bar`, `--rest-bar`, `set ID rest_bar=...`; the SMuFL
  restHBar of Bravura is the model). `engraved` (default): a bar 1 sp thick on the middle line,
  thin serifs (0.16 sp, as a barline) from line 2 to line 4. `bold`: serifs 0.35 sp thick over
  the full staff height, for a faint print or scan. `heavy`: the look of 0.8.11 to 0.8.30 (bar
  0.9 sp, brackets 0.5 sp, full height). A serif is never under 2 px (bold 3, heavy 4). One
  function (`hbars.draw_hbar`) draws every H-bar: the rest line and the merged measure (and, 0.8.29 to
  0.38.1, the measure joined by re-flow). The style is a Strip field (`rest_bar`), kept by justify.
- First line: when it is 4 sp or more shorter (the source indents it), it is
  indented by room for the part name (at least the source indent, at most 15 %
  of the width) and justified; the full part name (score.yaml) stands in the
  indent in small caps, centred on the staff. The ambitus replaces the name
  there (§4.3 item 13).
- Multi-bar rest count: Bravura time-signature digits (SMuFL U+E080-E089, 2 sp
  tall, 0.5 sp above the staff), as engravers set it. Bravura is SIL OFL,
  shipped unmodified (Reserved Font Name "Bravura"; a PDF embeds a subset,
  which the OFL allows).
- Composer: read from the first page (right-aligned line below the title); the
  wizard suggests it, else PDF metadata. Printed at the right of the part name
  on page 1.
- Logo (optional): a PNG file (black on alpha works best). Source, in this
  order: `PARTITOR_LOGO` (a file named in the settings); else the file
  `logo.png` in the library folder, next to `inbox/` and `library/` (it travels
  with the library). Neither: no logo, no room kept, no warning. `PARTITOR_LOGO`
  set but the file missing, or a file that is not a readable image: no logo, one
  warning, no failure (when `PARTITOR_LOGO` is set it wins, with no fallback to
  the library file). `logo=off` removes it per piece; it is not a per-part key,
  and there is no per-piece logo file. `partitor-install` warns in advance when
  the file cannot be used (§9).
  A library folder the user may not read (0.10.2): the library commands stop with
  "library folder not readable"; `library_logo` itself gives one warning and returns no logo.
  - Channel: `render` (level 3) cannot import `library` (level 4). `build` and
    `repage` look up `library_logo(library_root())` and pass the file to `render`
    in the option `_logo_file`. Options that start with `_` are not stored in
    `.lines` files, so a later `repage` looks the library up again. The code never
    sets `PARTITOR_LOGO`.
  - Title page (constructed, 3+ pages, mostly blank): centred on the text
    block, logo centre at 76 % of the page height, 64 pt high.
  - Back page (last page of every part, one page included): centred on the text
    block 10 pt above the folio (4 pt below the last line), up to 44 pt high. It
    needs 28 pt; the planner charges `LOGO_COST` (20) for a last page without
    that room, so lines move forward before a page is added. If no room is
    left the logo is left out with a warning.
  - Not in the title band of page 1 (the band is crowded).
  - Large copies (§5.6) scale the page, so the logo scales with it.
  - The legibility of a fine wordmark at 44 pt is not checked on paper.

### 5.6 Large-print copy

Some players print on a larger sheet for larger music. For every part a second
PDF (`large: on`, default):

- Letter -> 11x17 (ledger): the Letter page as is, scaled to the 11 in width
  (x1.294), at the top of the sheet; the content is 11 x 14.24 in and about
  2.76 in stays blank at the bottom. The cut line is at 14.24 in from the
  top. Layout key `cutline` (`set ID cutline=...`): `dotted` (default) = one
  dotted grey line across the sheet, for scissors or a knife; `marks` = two
  short crop marks at the side edges, for a paper cutter; `off` = no line.
- A4 -> A3: exact (x1.414), the whole sheet, no cut line.
- File names: `<part>-11x17.pdf`, `<part>-A3.pdf`, next to the part.
- A part with fold-outs (§5.7): the large copy is made from the part file, which has no flaps.
  The flaps get their own large file, `<part>-foldout-flaps-11x17.pdf` (`-A3`): the flap file of
  the tape route at the large size, one flap per sheet, printed on one side and taped to its page
  of the large copy (0.8.36; before, the music of the flaps was missing at the large size). There
  is no large fold-out sheet: no normal paper holds two 11x17 faces side by side. The record in
  `built` has `large_flaps`; `-assemble.txt` gives this third way (C).
- Paper `ledger` has no large-print copy (the sheet is 11x17 already); the build
  says so once: `large copy: skipped (paper ledger is already 11x17)`.

---

### 5.7 Page-turn planner and fold-outs for bound parts (`turnplan`)

`foldouts: on` (layout key, per part too; `set ID "Trombones:foldouts=on"`; default `off`: the page plan of
§5.4, made by `turnplan` too since 0.8.41, without fold-outs) lets `turnplan` choose the page
breaks, the spreads and the fold-outs of a bound part. It applies to double-sided print only (`duplex` not `off`). `plan_turns` takes the height
of a run of lines, the page height and, for each page break, a `Boundary` (bars of rest next to it, a
movement start, bars one staff rests), and returns a `Plan`: groups of pages, the class of every turn,
the cost. The pure planner is in `turnplan`; `render` feeds it (`plan_faces`, `layout_plan`).

- A bound part (3 or more pages, printed double-sided) is read as spreads: a verso and a recto, a
  turn after each recto. A part without a title page starts with a recto on its own. With
  `title_page: auto` the plan is made with and without a title page; the cheaper one wins.
- Turn classes, cheapest that applies: `rest` (2 bars or more of rest, all staves; 0), `rest1` (one
  bar; 100), `attacca` (a movement starts, no rest; 150), `bridge` (the player is playing, but one
  staff rests next to the turn: tape a few notes over it; 800), `bad` (5000). A turn while playing
  is high but finite: a rehearsal part with a bad turn beats no part. The costs are constants in
  `typography` (`PLAN_*`, `TURN_MOVE`) and a `Costs` value. Today the build gives `rest`, `attacca`
  and `bad` only: `rest1` and `bridge` need rest data the analysis does not keep per staff or per bar.
- A fold-out group has three faces with no turn between them: verso, recto and a flap that folds
  out to the right of the recto (a right fold-out), or flap, verso, recto with the flap to the left
  of the verso (a left fold-out). The stand holds three faces at most. The flap is unfolded at the
  start of the spread and folded in over its page before the turn (an open flap is never turned: it
  would hang off the stand and dip). So the turn before a fold-out group and the turn after it must
  both be rest turns (`rest` or `rest1`); the group costs 300 more (`PLAN_FOLD`). A fold-out is
  chosen only when it lowers the total cost.
- The side is the key `foldside` (`right` default, `left`, `auto`; per part too). `auto` lets the planner
  take either side; the cost is the same, so it takes the right one unless the rules below rule it out.
  A sheet is one leaf, so which faces share it fixes which groups may follow each other: a right
  fold-out cannot be followed by a left one (one leaf would need a flap on each edge), and a left
  fold-out cannot be the first group after a title page (the title page would be on its back).
- Pages and fold-outs are chosen for the whole part at once (dynamic programming), with the page
  costs of §5.4 (`PAGE_COST`, `REPAGE_FILL`, `SHORT_LAST`). Manual breaks (`breaks`) end a page.
- 0.8.40 (for the move of every part to this planner, §5.4): `plan_turns` also takes `single`
  (printed on one side: one page per group, a turn after each page, no fold-outs), `last_cost(i)`
  (an extra cost of the last page when it starts at line i: the room for the logo) and a turn
  class `section` (`Boundary.section`: a rehearsal letter; `Costs.section`, used only when it is
  below `Costs.bad`). The build uses them since 0.8.41 (every part, §5.4). 0.8.42: `flat` (every
  `duplex` but `on`, `render.flat_ok`): the best plan of 1 or 2 pages as one group with no turn wins
  when it costs the same or less than the other plans (a third page always costs more), also over a
  fold-out. `partitor plan` uses it too. The search keeps the cheapest candidate as it
  goes and makes the groups of the winner only (one per state; before, one per candidate): the same
  plans (3 000 random cases against 0.8.39, 0 differences), about 2.6 times faster. Checked against
  a brute force: 1 600 cases for spreads and fold-outs (2026-11-10), 800 for the single-sided mode.

Print of a part with fold-outs (`render_plan`). Four files per part (0.8.12), and with the
large-print copy two more (`-11x17.pdf` and `-foldout-flaps-11x17.pdf`, §5.6). A fold-out is made in
one of two ways, by the printer the person has (a third at the large size, §5.6); both give the
same pages:

- `NN-part.pdf`: every leaf on the part's paper (Letter), except the flaps. It is complete: print
  it all for the tape route. A blank page is added when the count would be odd, so the leaves
  print in pairs. Print double-sided and bind.
- `NN-part-foldout-sheets.pdf` (ledger route): one ledger sheet (17 x 11 in) per fold-out, two PDF
  pages: print double-sided (flip on the short edge), cut, fold, and bind it in place of the leaf it
  replaces. The leaf is two consecutive pages of the part file; the assemble text lists the pages
  to print (`Print only these pages: 1-2, 5-32`). The front of each sheet has a line for the
  printer: sheet number, flip edge and the place in the part file.
- `NN-part-foldout-flaps.pdf` (tape route, Letter only): one Letter page per flap, printed on one
  side. The flap sits at the page edge that is its fold edge (left for a right fold-out, right for a
  left one); the cut line (key `cutline`, below) marks the cut, 1/2 in off the free edge, and `tape edge` marks the edge to
  tape to the outer edge of its page in the part file. The same text width and margins as on the sheet.
  The labels (`cut 1/2 in`, `tape edge`, `fold`, the note and the foot line for the printer) stand 5 mm or
  more inside the page, the printer edge of `MIN_MARGIN_MM` (`typography.EDGE_PT`, 0.61.5; before 1 to 2 mm,
  and a printer dropped them). The dotted lines run to the edges on purpose.
- `NN-part-assemble.txt`: both ways, step by step, and for each fold-out the part file pages a sheet
  replaces and the page and edge a flap is taped to. Written only when a part has fold-outs, with
  the PDF files; the build and `plan N` name them.
  - The lines are on the front only: a second set on the back would not meet the first on paper.
  - Cut line (layout key `cutline`, as for the large-print copy): `dotted` (default) = a dotted line
    over the full height; `marks` = a short crop mark (0.5 in) at the top and one at the foot;
    `off` = no line, and the printed notes say to trim 1/2 in off the free edge. The fold line is
    always dotted. The notes and `-assemble.txt` name the form chosen.
  - Right fold-out. Front: the bound face (the recto, spine at the left) and the flap. A dotted line
    marks the fold (the middle) and the cut line the cut: 1/2 in off the flap's free edge, so the
    folded flap does not stand out. The staves stop inside the margins, so no line crosses ink.
    Back: the outside of the flap is blank; behind the bound face is the verso that follows (spine at
    the right edge), the first face of the next group. The flap folds forward over the bound face.
  - Left fold-out. Front: the flap (free edge at the left, cut line 1/2 in from it) and the verso
    (spine at the right edge). Back: the last recto of the previous group (spine at the left edge)
    on the left half and the outside of the flap, blank, on the right half. The flap folds forward
    over the verso. Before it is turned the flap is folded in, and the previous recto is read on the
    back of the sheet, before the turn that opens the fold-out.
  - Text width: the flap holds the same text width as every other face. The trimmed panel is 8 in
    wide, so `binding` of about 12.7 mm (the trim) leaves the margin `margin_side` on both sides of the
    flap; a smaller binding leaves less, a larger one more. The build warns when the text is too wide
    for the trimmed flap (lower `binding` or `margin_side`).
  - Page numbers count leaves, not faces: right fold-out, the recto is `7a` and the flap `7b` (`7a/18`,
    `7b/18`), and the next verso is 8; left fold-out, the flap is `6a` and the verso `6b`, and the previous
    recto is 5. Each sheet is one leaf: it replaces two consecutive pages of the part file.
- The record of the part in `score.yaml` (`built`) has `foldout` (the sheet file), `foldouts` (the count),
  `flaps` (the flap file), `assemble` (the text file) and, with the large-print copy, `large_flaps`
  (the large flap file, §5.6).
  `repage` applies `foldouts` without a rebuild.
- Fold-outs need a sheet of two pages side by side: Letter (ledger sheet) and A4 (A3 sheet). On
  ledger paper `foldouts: on` plans the turns with `turnplan` but makes no fold-out.
- Not done yet: the one-bar and per-staff rest data (`bridge_bars`) from the analysis, and the
  3-hole marks on the sheet.

### 5.8 Part planning (`partitor plan`, `partplan`)

`partitor plan ID [PART ...]` shows the options of a part, a group score above all: a table with one
row per paper (Letter, ledger) and staff height (8 to 5 mm, down to `min_staff_mm`), with the pages
of music, the turns by class (§5.7) and the fold-outs. It is read-only and takes a fraction of a
second: nothing is analysed or drawn. Without a part it lists the groups and the parts with a bad turn.
The table is short by default: the row as built (`*`) and the best row of each paper (`best`: the fewest
turns while playing, then the largest staff, then the fewest fold-outs, then the fewest pages);
`--all` shows every row. The row numbers are the same in both views. Columns: `rest` (a rest of two bars
or more at the turn), `short` (a rest of one bar), `attacca`, `fold-out` (the number of sheets), `bad`.

- Source: the build saves the lines of each part before justify in its `lines/<part>.lines` file (key
  `plan`; per line: the staff pitch, height, width, rest bars, movement start and first and last bar).
  These are the real widths, not estimated from justified lines. A part built before 0.8.6 has none:
  `plan` then reads its saved `.lines` (widths taken as 93 % of the line) when they still hold
  barlines, else it asks for a rebuild of the part. Plan data of 0.8.6 to 0.38.1 also holds the width
  of each bar and of the clef and key copy, for re-flow; 0.39.0 does not read them.
- Each row sets the lines, as the build makes them (never cut, 0.39.0), on the text width of the paper
  (margins, `binding` and `gutter` as set for the part: set them first) at the staff height of the
  row, and hands them to `turnplan` with and without a title page. A line wider than the text makes
  the row unavailable, and the note says which line, how wide, its bars (from 0.8.32) and the text
  width. Since 0.58.0 (P-579) such a row is not printed: one line under the table counts them and
  gives the note of the smallest (`cli_plantab.left_out_text`); its number stays unused. Fold-outs are planned for Letter and A4 only (§5.7). Before 0.39.0 a row cut the lines at
  barlines as re-flow did.
- Cues (0.61.9, CUE-1): the plan data is read after the cues split their bars off (`apply_cues`), so a
  cue's line counts. For a part with cues the height, staff top and pitch of each line are read again
  after the cues are drawn (`draw_cues`): a cue and its voice name add ink above a line and so pitch
  and pages. The width of each line stays the one before justify (`partplan.with_drawn_cues`). Before,
  the plan of such a part counted the lines without their cues, and could show fewer pages than the build.
- A group has a label column (staff names, the ambitus on the first line) that `finish_lines` adds
  beside the lines; each line must fit the text width beside it. The build saves the width of the
  column (`label_px`) with the plan data.
- The estimate of the built layout is printed above the table (`built: ... the estimate for it: N
  pages`): the difference shows how far to trust the rows. Not counted: bridgeable turns (they need
  per-staff rests, §5.7) and one-bar rests; both are 0 in the table.
- Since 0.8.43 the estimate models the build (§5.2). The plan data keeps, per line, the terms of its
  pitch that do not depend on the gap (`pt`: staff height, staff space, the least gap of a group, a
  movement next, the pitch the ink needs; `strips.pitch_terms`) and whether a rehearsal letter opens
  it (`sec`). A row tries the gaps as the build does (`gap` down to `gap_min` in steps of 0.25: the
  fewest turns at `gap_min`, then the widest gap with that many turns). A line may fill the text width
  (beside the label column of a group). The estimate of the built layout takes the scale and the gap
  the build chose and plans with the turn costs of the build (`render.plan_costs`:
  §5.4, or §5.7 with `foldouts: on`); the rows keep the costs of fold-out parts, which `plan N` sets.
  On the sample library the estimate gives the built page count for 40 parts of 40. Plan data of an
  older build has no `pt` and `sec`: its pitch is the one saved at the item gap, until a rebuild.
- `*` marks the row of the built layout only (0.8.43, `partplan.as_built`): the same paper, a staff
  within 0.25 mm, a row that can be made, and no fold-out when `foldouts` is not on. Before, paper and size alone gave the mark, also to a row that could not
  be made.
- `partitor plan ID PART N` sets option N for that part (saved, not built): `paper`,
  `max_staff_mm`, `foldouts=on` and `pages` (the planned pages plus 2, at most 99; before 0.39.0 also
  `reflow`). It also says how many fold-out sheets the option needs. Then `partitor rebuild ID PART` makes it; the build reports the real pages and turns, and
  a row can be chosen again. The numbers of the rows do not change when a choice is made.
- Trial groups: `partitor plan ID --group AltTen=Alto,Tenor [--group TenBas=Tenor,Bass ...]` shows the
  table of groups of parts that the item does not have, to compare the page turns of joining parts. The
  item is copied to a temporary folder, only the trial groups are built there (every part is skipped; the
  page cache is used: a few seconds to a minute), the tables are printed, and the folder is removed.
  The item is not changed. Part names or numbers, top staff first (the score order is kept). The trial
  groups take the layout of the item's first group (`group_gap`, margins, `binding`, ...), so their lines
  are made as that group's are; the table header says `trial build`. To keep a group: `partitor groups`,
  then `rebuild` it. The joint lines count as rest only where every staff rests, so joining parts removes
  turn points: compare the tables with those of the single parts.
- `plan` and `pages` are in the main `--help`, and G0 guards their `--help` (0.8.46).

### 5.9 The pages table (`partitor pages`, `page_report`)
`page_report` lays a part out as `repage` would (no drawing) and returns one row per face: printed label,
lines `i..j-1`, first and last bar (`line_spans`: a line with no bar list, as a line cut by re-flow had,
ends at the bar before the next line's first, except across a movement), systems, the room at the foot in systems
of that page (its tallest line pitch), the turn after it (`turn_list` or `plan_turn_list`) and whether a
manual break ends it. `partitor pages ID PART` prints it; `--move PAGE=N` turns the move into a
`breaks=+BAR` (and drops the manual break it replaces), calls `repage` for the part and prints the table
again; `--clear` is `breaks=none` and drops the pins. A manual break is only a limit in the planner (no page
runs past it), and the planner optimises the whole part, so one break can change the pages before it. `--move`
therefore pins the ends of the earlier pages that a trial paging would change. Pins (0.8.39) are kept apart
from `breaks` in the part's layout (`pins: {bars, lines}`; `library.part_pins`, `set_pins`): `lines` is
`render.lines_sig` of the saved lines they were made for (a hash of the bar span of every line). The planner
takes them as limits like breaks (`page_limits`); the table marks them `[pin]` (a break `[manual]`).
They hold only for those lines: a build or `repage` whose lines have another signature drops them, says so
(`the lines changed, so the page ends kept by pages --move (pins) are dropped; your breaks stay`) and keeps
`breaks`. Before 0.8.39 pins were saved as breaks, so a build at another staff size or with re-flow kept
them: a break inside a re-flowed line and short pages. Old items keep those breaks as they are. `plan` does
not use pins (its rows are other lines). `show` lists them as `pins=[...]`. One `--move` for each
call (each move changes the rows after it). `--dry-run` shows the result and saves nothing. If the repage
fails, the settings are put back. A move whose page would not start where it did and end at the new break
(a move up to a full page: the planner would cut the page short) is refused. `plan` keeps the manual
breaks: `read_source` saves the bar span of each line (`span`); `_pieces` gives each line the number of
its last bar; `estimate` forces a page end after a line whose last bar has a break, and `Option.lost` lists the breaks that end no piece.
Sections 5.1 to 5.8 keep their numbers.

## 6. CLI

### 6.1 Principles

- Works from a phone over SSH: short prompts, Enter accepts the default, choose
  by number or one letter, **never type a file name**.
- An analysis again (`reanalyse`) writes `score.yaml` once, with the names, groups, cues, and settings of the operator
  in it (1.9.0). Before, it wrote the new analysis first and the choices after it: a crash between the two lost them.
- Every change is a CLI action that writes `score.yaml`, and reports the result
  (pages, staff size, review items). Edits are saved; only a build makes PDFs
  (§6.2 stages).
- Output uses a fixed set of glyphs, counters and a summary block. A clean run ends with one line,
  `ALL OK (12 s)`; a warning or a failure prints the counts and each text. A command that runs a
  build step (`rebuild`, `new`) prints one verdict: the build's own is quiet unless a check failed
  (`_summary(start, quiet=True)`). Since 0.8.45 the command's verdict keeps the build's warnings (`console._reset_counts(keep_warnings=True)`), so it ends with `OK with N
  warning(s)`, not `ALL OK`, after a warning.
- Ctrl-C (0.8.45): one line, `stopped (Ctrl-C)`, exit code 130, no traceback (`cli_main.main`). A
  build writes into `parts.new/` and `lines.new/`, so `parts/` and `score.yaml` stay as they were;
  the next build removes the partial folders. `build --out` on a bare PDF does the same since
  0.56.0: it writes `parts.new/` next to `layout.yaml` and replaces `parts/` only when no check
  failed (it keeps no `parts.prev/`); before, a stopped build left a part half written.
- One command at a time on one item (0.8.38). A command that reads or changes an item (`rebuild`,
  `repage`, `set`, `pages`, `plan`, `parts`, `groups`, `bars`, `meta`, `analyse`, `proof`,
  `rename`, `reid`, `expand`, `contract`; also each item of `analyse --all`, and the menu key `k`) holds an exclusive
  `flock` on the item folder while it runs (`library.item_lock`, `cli_common.locks_item`). A
  second such command on the same item stops at once with `item ID is in use: another partitor
  command is working on it` and changes nothing; `show` and `list` take no lock. Before, a `set`
  during a rebuild was saved, and the rebuild then marked it built (`pending` cleared) although
  the parts used the old value. The lock is on the folder itself (no lock file). A command that
  calls another (`pages --move` runs `repage`) keeps the one lock. `new` (0.8.93) takes the lock as
  soon as it has made the item folder and holds it to the end, over the rename to the final
  folder name (the lock is on the folder itself). A file system without locks
  (some SMB mounts) gives no lock and no error.

### 6.2 Commands

```
partitor                       menu: recent items + "new from inbox (N waiting)"
partitor new [n] [--jobs N|auto]   wizard for an inbox PDF
partitor list [words] | show <id>
partitor expand <id> [part] | contract <id> [part]
partitor set <id> pages=2 scale=1.2 gap=11 paper=a4 title="..."
partitor set <id> "Continuo:pages=2"      (one part)
partitor set <id>                         every key: value, default, what it accepts (0.8.46; a number key shows its range, 0.8.85)
partitor rename <id>           folder name follows title and composer
partitor reid <id>             old YYYY-NNN item -> YYYY-MM-NNNN
partitor rebuild <id> [part ...] [--jobs N|auto]
partitor repage <id> [part ...]           page breaks again from the saved lines
partitor plan <id> [part] [N]             options of a part; with N: set option N
partitor plan <id> --group Name=A,B       try a group of parts in a temporary copy (read-only)
partitor pages <id> <part> [--move PAGE=N]  pages and turns (§5.9)
partitor analyse <id> [--yes] [--join pP:N] [--unjoin pP:N] [--split pP:N] [--unsplit pP:N] [--drop pP.sN] [--undrop pP.sN] | analyse --all
partitor bars | parts | groups | cues | meta | proof <id>
partitor cues <id> [part]                 cues of a part or group (menu; §13)
partitor cue <id> LINE... --parts LIST    the same cues for several parts (§13)
partitor log [N|FILE] [--tail N] [--list]  print a run log of PARTITOR_LOG_DIR (§12.5; 0.8.67)
```

Engine commands that work on a single PDF in the work folder (no library):
`pieces`, `detect`, `build` (`detect` and `build` take `--jobs`, §4.4).

Menu: items are listed newest first under their stable serial (`12` =
`2026-10-0012`; another year: `2025-14`), `PARTITOR_LIST_PAGE` items per page
(default 20), `+` / `-` to page, `/words` filters by id, composer, title or
part, `/` clears. From 9 items on, the five changed last come first as A-E. A
`*` marks work pending.

Details:

- `new`: `--jobs` sets the workers of its detect and build steps (default
  `PARTITOR_JOBS`, else auto). The PDF moves into `library/<id>-<slug>/<id>-source.pdf` once title
  and composer are confirmed (q before that leaves it in the inbox). Part
  names: Enter keeps the suggested names; the same number of names renames; a
  different number asks first (default no), then runs detect again with `--parts`.
  A name that reads `N-name` is refused with the hint `N=name`. Uncertain systems: "parts,
  top first": Enter = suggestion, or part numbers per staff (`2 3 4`; `0` drops
  a staff; `q` stops). An answer that differs from the suggestion becomes the
  suggestion of the systems still to come with the same staff count and clefs.
- `set` and `show`: `set` prints each change as `key: old -> new`. `show`
  lists `settings:` always, then the keys set, then one line per part with its
  own layout.
- Choices need context: each question says where the system is (source page,
  system n of m from the top, proof page), its clefs and printed labels, and the
  suggestion with part numbers. `proof.pdf` names every system (blue), labels
  every staff with its part, frames systems that need a choice in red with
  `? suggestion`, and is redrawn after each answer or rename.
  Labels are set large to read on a printed page (0.8.58) and in the proof column of the
  browser on a laptop (0.31.0): the staff number in the left margin with its clef below it,
  part names 15 pt, bar numbers 17 pt (a label that would overlap the one before moves right;
  its tick stays at the barline), rehearsal letters 17 pt, system ids 20 pt, the bar count
  13 pt under the top staff, ambitus labels 11 pt.
- Part names one at a time: `N=name` (several with `;`), Enter ends; a comma
  list still replaces all. `parts ID` renames later.
- Couple or leave out: `N=-` leaves part N out everywhere (it stays in the
  list, shown as "not extracted"; `N=+` extracts it again). `N+M` joins part N
  into part M as one part on two staves. Example, continuo only from a keyboard
  part: `7=-; 8=Continuo`. `N/k` (0.8.55): part N is on two staves in the maps
  (one name twice) and only its staff k is wanted, counted from the top in each
  system, `N/last` the lowest; the other staves become `-` in every map and
  suggestion. Example, the organ bass line of a realized continuo: `4/last`. In choices, the same number twice = one part on two
  staves. Staff size rules use one staff (4 sp) for such parts.
- `expand` / `contract`: one step. Expand: one more page while a part's staff is
  below its full-width size; then gap +1 sp (max 14). Before 0.39.0 a staff held below
  `max_staff_mm` by the page width got `reflow=on` first (§4.2 item 2). Contract: one page less while more than one page, else gap -1 sp
  (not below `min_gap`).
- `set` keys: title, subtitle, composer, composer_short, pages (auto or N), paper (letter, a4 or
  ledger), gap, min_gap, ink, scale, min_staff_mm, margin_top, margin_bottom,
  margin_side, gutter, binding, duplex, bar_numbers, bar_raise, bar_size, large, cutline (dotted, marks or off), logo,
  max_staff_mm, title_page, group_gap, rests, rest_bar (engraved, bold or heavy), turns, foldouts, foldside, ocr_languages (some of eng, deu, lat, ita, fra, as `eng,deu`; or `default`: the library's; the pages are analysed again; §3), strip (off or on: a long strip, §5.7), tacet (auto or off: a movement of rests only prints the word Tacet; a new piece has auto), group_labels (all, first or none: the staff names of a group part on each system, on the first system of each movement, or never; `first` indents that system by the width of the full names and sets the others at the page width less the short forms set with `Part:short=`), ambitus (auto or off: print the ranges read from the notes; a new piece has auto, 1.0.0-rc.3), page_header_sp (2-20), and per part
  breaks
  (per part, as `Name:key=value`: pages, gap, min_gap, scale, min_staff_mm, max_staff_mm,
  group_gap, title_page, bar_raise, bar_size, ink, turns, breaks, and since 0.8.4
  paper, margin_top, margin_bottom, margin_side, gutter, binding, duplex, foldouts, foldside, group_labels, tacet, strip).
  Bad keys or values change nothing. `reflow` and `reflow_offer` (removed in 0.39.0): `=off` removes a
  stored value, any other value is refused with the reason.
- `bars ID`: one line per system with its first bar and letters; `p N` pickup
  on/off (movement starts), `s N:I` split on/off (bar I of system N), `a N:I [P]`
  add and `d N:I` delete a barline (`d` is stored as op `j`), `u N` undo, `f N=B`
  line N starts at bar B (`f N=` clears), `m B [B ...]` rehearsal marks on/off
  at the printed bar numbers; Enter saves. Each line shows its bar range ("bars
  93-98") and its marks. An unknown bar names the valid range. N is the number in
  the list or the system id (`p8.s2`). In the bars and cue menus `d` removes and
  `k` keeps; the cue menu removes cue N with `d N`.
- Rehearsal marks: `bar_rules.marks_add` / `marks_drop` hold bar numbers. The
  marks found after repeats, minus marks_drop, plus marks_add (first bar with
  that number), are lettered A, B, ... in bar order per movement. A mark added
  before others moves their letters on.
- Per-part layout: `layout.parts: {part or group: {key: value}}` over the item
  layout, for pages, gap, min_gap, scale, min_staff_mm, max_staff_mm,
  title_page, bar_raise, bar_size, ink, and `short` (the short form of a part's
  group staff label, §4.3 item 11; any part of the score, also one not
  extracted on its own). `set ID "Continuo:pages=2"`
  (`:pages=auto` clears); `expand ID [part]`, `contract ID [part]`; the menu keys
  `e`, `c`, `l` take a part (`l Trombones`) or ask for one (Enter = all). A part number is the number in the part file
  name; a part that is not extracted keeps its number. Build options on the command line
  win. A rename in `parts` moves the part's layout with it, and a rename or a join keeps the part
  in its groups (0.8.80); the ambitus of a part, also one set by hand, follows a rename (0.8.81); the cues
  of a part, and those that take their music from it, follow a rename and a join (1.8.3). A cue of a part
  from itself after a join is dropped, with a message. The layout of a joined part goes with it (1.8.4).
  `PART_NAME_KEYS` in `record.py` lists the keys of `score.yaml` that hold a part name; a test fails when a
  rename or a join leaves an old name in one of them, or when a new key is in no list (1.8.4).
- Item menu: a key is the first letter of the word in its menu text, in three
  sections. Edit: `t` title/composer, `p` part names, `b` bar numbers, `g` groups,
  `k` ambitus (parts numbered with their range; LOW-HIGH, auto, off, on, or
  `clef G2`: the clef is right for the part, stored as `ambitus.<part>.clefs_ok`;
  Enter keeps), `h` short names (the group staff labels, numbered; a new text, or auto
  for the rule; Enter keeps), `l` layout (paper, then pages; the current values
  are the defaults; only a changed value is saved), `e` expand, `c` contract,
  `s` set. Check and build: `a` analyse again (asks first), `v` review, `r` build.
  Advanced: `u` cues, `f` fit, `m` move page turns, `x` repage. Enter goes back;
  an unknown key is named. `k`, `h` and `u` are not first letters. No key changes
  a setting without a prompt or a typed part, with one exception: `x` saves
  `turns=rest` at once, and the menu says that it is kept. The status line shows
  the changes not built.
- Stages:
  1. Analyse: `new` (or `partitor analyse ID` again) reads the score and writes
     `<id>-proof.pdf` (part per staff, continuity); no part PDFs. Analysing again
     keeps title, composer, settings, the part names, groups, parts not
     extracted and the ambitus set by hand. A system still uncertain suggests its
     previous answer (Enter). Choices and bar corrections are asked again.
     `analyse ID --yes` asks nothing (open choices stay for `rebuild`);
     `analyse ID --join p5:4` says that no system ends after staff 4 of source
     page 5 (two systems taken apart are one; `--unjoin` takes it back): saved
     as `system_joins`, kept by every later analysis. Before that analysis, `reanalyse` regroups
     the saved systems as it will take them (`mapping.regroup_systems`: the two entries of a cut
     become one, its names in staff order from the top; a join taken back splits it; the ids of the
     page, `systems_drop` and `title_asked` follow), so the names and the maps of the other systems
     stay (P-697; when both halves name the same part, the joined system is open with the saved
     names as the suggestion: a part on two staves is the operator's answer); it says `join:  names kept: N, asked again: …`. Then the analysis runs
     again. `analyse ID --split p5:4` is the reverse (record key `system_cuts`, 1.1.0): a system ends
     after staff 4 of source page 5. The analysis applies the joins, then the cuts (`vision.join_groups`,
     `vision.cut_groups`; one signed tuple a page, a join positive and a cut negative, `analysis.parse_joins`,
     is part of the stage-cache key). A cut and a join of one place cancel: the later answer is stored
     (`cli_joins.set_join`, `set_cut`). `regroup_systems` splits the saved system that holds the staff, each name,
     clef and label staying on its staff; when the system was the reference (the one detect reads the names
     from) its two halves are asked again, the saved names as the suggestion (`why` `split system`, kept by
     `merge_item_keys`); `--unsplit` joins the two halves like a join. In the choices, `j` does the same for the system asked about and
     the one below it, and the questions start over.
     A join changes the staff count, so the analysis reads the part names from
     the page again. So `cli_parts.set_join` first adds to `join_undo` one name
     per staff and `parts`, `groups`, `skip`, `cues` and `ambitus`. Taking back
     the latest join moves its entry to `join_restore`; the next analysis that
     succeeds uses its names and puts the keys back, when the names fit its
     staff count. Taking back an older join removes its entry and the later
     ones, splits the saved systems at the cut at once and hands today's names and settings to the
     analysis (`join_restore` with `kept`). `merge_item_keys` puts the old part list back only when the largest
     system has the same staves as before, or after such a restore (else the
     list kept parts that no system used);
     `analyse ID --drop p1.s1` leaves a system out (a title, the end of another
     piece above the music): every staff of its map is `-`, `bars.system_dropped`
     is true, `bars.renumber` counts no bars for it (a movement start on it
     passes to the next system), the proof labels it "dropped". Saved as
     `systems_drop` and applied again by `merge_item_keys` after every analysis
     (by id; an id the new analysis does not have is forgotten). No analysis is
     run. `--undrop` sets `?` for every staff, suggests the map of the nearest
     system with the same staves and clefs. In the choices `d`, or `0` for every
     staff, drops the system asked about, and its map is no suggestion for the
     systems after it (0.8.63). A dropped system is never the reference of
     `reference_names` (the names given to detect by an analysis again): with
     it, every staff was named `-` and every system was left out (0.8.69). The analysis marks a system `title_above` when
     its header holds a wide (12 sp), high (1.8 sp) text line centred on the page
     and the system is not the first of its page (`ownership.header_titles`).
     When the first such system has systems above it on the first page, and no
     movement start comes before it, the choices ask first whether to drop
     them (`cli_parts.offer_title_drop`, default no, once per analysis,
     `title_asked`); `analyse --yes` prints the `--drop` command instead
     (0.8.64);
     `analyse --all` analyses every library item that way (after an engine
     update); one failure does not stop the rest. The proof rings each part's
     lowest and highest note in green, named with its bar (the label stands on
     its system: no system id since 0.51.0; near an edge of the page it moves in, so the
     whole label and its white box stay on the page, `proof.ring_label_at`, 0.58.2), and page 1 lists every part's
     range (`range: Canto C4-F5 (by hand)  ·  …`; no line when no part prints a range, 0.63.6). Page 1 of a score of two or more parts says that a tempo mark that the program does not know can be missing (1.0.0-rc.2). The header of each proof page
     says in plain words what the marks mean (`proof.proof_head`, 0.51.0). A failed analysis still turns its preview into
     the proof (the gate marks in red), so the proof PDF is the one place to
     look. G2 and G8 count as one clef for the part mapping.
  2. Edit, any order, as often as needed: every edit (`set`, `parts`, `groups`,
     `bars`, `meta`, `expand`, `contract`, menu letters) is saved, not built;
     `score.yaml` `pending` lists what changed. The proof is redrawn after part
     names and choices. `--build` builds at once (one-step use on the command
     line).
  3. Review: `partitor show ID` (menu `v`): status, files, title, subtitle,
     composer (full and short), parts (not extracted, two staves), groups, bar
     numbers, open choices, settings, the count of open problems, the changes not
     built, the last build. `partitor check ID` lists the open problems, worst
     first, with the answers that fix them (§12.7); `partitor help KIND` says
     why a kind of problem comes and what to do (§12.8). `partitor history ID`
     lists the saved choices; `--back N` takes one back (§12.9).
  4. Build: `partitor rebuild ID` (menu `r`); clears `pending`. The wizard ends
     with the review and "Build now? [Y/n]"; n keeps the item "ready to build".
  Status: not analysed, needs choices, ready to build, changes not built, built.
- Composer, long and short: `composer` (full name) on the title page or under the
  title band; `composer_short` (default the last word of `composer`) in the
  running head of interior pages. The wizard asks both; `partitor meta ID` (menu
  `t`) edits title, subtitle and both composer forms.

### 6.3 Republish

Not part of partitor (§7). A rebuilt item is a new set of part files in place.
Scripts that copy them elsewhere run again on their own.

---

## 7. Publishing

Out of scope (§1). partitor has no `publish` command, no network code and no
index page. The part files and their names are a stable contract
(`LIBRARY-LAYOUT.md`) so that your own script can sync or publish them.
`OVERLAYS.md` shows where such a script fits.

---

## 8. Security

partitor parses PDFs that come from the internet. MuPDF has a history of
security bugs. So:

- Dedicated system user `partitor`. Never root. The engine refuses root.
- The operator runs `partitor` (the wrapper, `bin/partitor`, as root). The
  wrapper never parses a PDF: it checks paths and the library folder, then
  starts the engine (`lib/partitor-engine`, run by the venv Python of the repo)
  with `systemd-run --uid=partitor` and the sandbox of `SANDBOX.md`.
- The sandbox has no network, a read-only system, no `/home` and `/root`, a
  private `/tmp` and `/dev`, no capabilities, and a memory cap. Writes go only
  below `/var/lib/partitor` and (library commands) the library folder.
- `systemd-run --pipe`, never `--pty`: `--pty` ends the session with ESC[!p
  (soft terminal reset), which clears the screen in some terminals. Colour stays:
  the wrapper sets `PARTITOR_COLOR=1` when its stdout is a terminal (else 0) and
  the engine reads it. The wrapper also sets `PYTHONUNBUFFERED=1` (the pipe would
  block-buffer the output).
- The engine is a unit of its own (`partitor-run-PID-SECONDS.service`), so a signal at the terminal does not
  reach it. The wrapper stays until the unit ends: Ctrl-C, a closed terminal, and a stop of the wrapper go to the
  unit as SIGINT (`systemctl kill`), the engine stops as at Ctrl-C, and its exit code comes back.
- SMB mode: a dedicated NAS user with access to the one share only, a long
  random password, SMB 3.1.1 with encryption (`seal`), and SMB closed to the
  internet. Credentials are in `/etc/partitor/smb.cred` (0600 root). Never in the
  repo, never printed.

Direct mode (no sandbox) is not built. Without systemd (macOS, WSL2 without
systemd) the engine can run by hand; there is then no sandbox (`SECURITY.md`).

---

## 9. Installer

Repeatability rule: no step may live only in documentation. Each step is done
by the installer, or the installer checks it and prints the exact command to
run.

`bin/partitor-quick-install` is the one step path for a player: it installs the missing apt
packages, runs `partitor-init --yes`, and adds the user who called `sudo` to the group `partitor`.
`bin/partitor-init` asks the questions, writes `/etc/default/partitor` and the SMB
credentials (0600 root), and runs `bin/partitor-install --config`. It never
changes the system itself.

`bin/partitor-install` is idempotent. Steps, in order (details in the header of
the script and in `INSTALL.md`):

| Item | Installer action |
|---|---|
| apt packages (`python3-venv`, `tesseract-ocr`; `cifs-utils` in SMB mode) | Check. If missing: FAIL and print the `apt install` command. Not installed automatically (the operator sees dependencies and problems). |
| User `partitor` | Create if missing (system user, no login shell, home `/var/lib/partitor`). |
| State folders | `/var/lib/partitor` and `/var/lib/partitor/work`, 0750. |
| Settings | `--config FILE` is copied to `/etc/default/partitor`. |
| Library folder (local mode) | `<library>`, `inbox/`, `library/` at 2770, owner and group `partitor`. |
| venv `<repo>/venv` | Create if missing (root-owned, read-only for `partitor`). Make it again (`--clear`) when `python3` is another Python version than the one in `pyvenv.cfg` (0.56.0: a system upgrade). Reinstall the pinned packages when the `requirements.txt` hash or the Python version changes (the stamp holds both). |
| Bytecode of `lib/partitor` | Compile as root (`python -m compileall --invalidation-mode checked-hash`) when a `.py` file has no `.pyc` or is newer than it. The service user cannot write the read-only tree, so without the files Python compiles every module in memory at each start. `--check` reports a missing or old file. |
| Package readability | As user `partitor`, every file of `lib/partitor` must be readable and every folder searchable. WARN with the fix command when not. |
| Rust kernels (optional) | With `cargo` 1.88 or later: `platforms/linux/build-kernels.py` builds `kernels/native/libkernels-<id>.so` when there is none for the current sources (§12.6). No cargo, or a build that fails: WARN with the command, never a FAIL. `PARTITOR_KERNELS=0` in the settings: not built. |
| Links | `partitor`, `partitor-init`, `partitor-install` in `/usr/local/sbin` -> `<repo>/bin/<name>`. |
| Logo (optional) | Check `PARTITOR_LOGO` in the settings: WARN when the file is missing, lies where the sandbox cannot see it (`/home`, `/root`, `/run/user`, `/tmp`, `/var/tmp`) or cannot be read by user `partitor`. Check `<library>/logo.png` too, when it exists: WARN when user `partitor` cannot read it (silent when absent). Never a FAIL: without the logo the engine builds as before. |
| Self-test | `partitor --sandbox-check`: every line must be ok. |
| SMB mode: credentials | Check `/etc/partitor/smb.cred` (0600 root:root). |
| SMB mode: units | Mount and automount units for the library folder, written from `share/systemd/*.in`; automount enabled. The share mounts on first use and unmounts when idle; the boot never depends on the NAS. |
| Library check | In the sandbox, as user `partitor`. NAS not reachable: WARN. |

`--check` does the same checks read-only (exit 1 on a difference). `--dry-run`
lists what a run would change (exit 0).

---

## 10. Tests

- The repository has no sample scores. Public tests use synthetic PDFs that the
  tests draw themselves. They cover the logic: staves, systems, ownership,
  layout, CLI, installer.
- The engine tests are split by area: `tests/test_analysis.py`, `test_mapping.py`,
  `test_bars.py`, `test_parallel.py`, `test_layout.py`, `test_render.py`,
  `test_clef.py`, `test_library.py`, `test_cli.py`. Shared helpers (the engine
  loader `pt`, the synthetic score and scan drawers, `mock_attr`, the logo
  fixture) are in `tests/support.py`. A broken import of the engine stops the
  run; only a missing third-party package skips the engine tests.
- Corpus tests run the engine on real scores and compare staff, system and bar
  counts. They need your own PDFs and skip per missing file (`TestCorpus.need()`
  in `tests/test_analysis.py`; the file list is the `CORPUS` table there). Comments and tests that
  refer to such a score call it `score A`, `score B`, ... (0.8.94); the key stays with the
  author, outside the repository.
- `tools/test-parallel.py` is the local runner of the full suite: the same discovery as CI,
  split by test class over 4 processes (`--jobs N`), balanced by `tools/test-weights.txt`.
  It fails when a test fails, a process dies, a test file does not import, or the number of tests
  that ran differs from the number found, so the split cannot lose a test. `--shard K/N`
  runs one balanced group of classes: CI runs it as `--shard K/4` in a matrix of 4 runners
  per Python version, so every class runs once per version (the serial CI run took 18 minutes). The tests of different classes make their
  own temp and library folders, so they can run side by side; keep it so.
- `check` of the golden tool does not count a change of the comment lines of `layout.yaml` /
  `score.yaml` (the help text of `config.LAYOUT_HELP`); it prints how many files differ only there.
- `tools/g0_golden.py` records and checks "golden" renders: page images at 100
  dpi and normalised text of each case (about 60). Use it for a refactor: record before,
  check after (`--tests tests/support.py`, the default). Two cases guard what no other case
  reaches (0.58.1): `build:hbar-end` (an H-bar in a stretched line, the 0.39.1 justify fix: it
  differs when the fix is taken out) and `lib:fold` (an 18-page score with `foldouts: on` for one
  part: a real fold-out; an invariant fails when its rebuild writes no `-foldout-sheets.pdf`). Four cases (1.8.4) cover
  what the review for 1.8.3 found broken and no case showed: `build:turned` (a page stored turned),
  `lib:keyboard` (a part on two staves, alone and in a group), `lib:cues` (cues, with a rename), and
  `lib:some-parts` (a rebuild of two parts of three, then of one). The
  text of a `-assemble.txt` is kept with the YAML text. Goldens depend on the
  package versions, so record and check in the same environment.
  It runs 4 cases at once (`--workers N`), the slow ones first. `--timings` prints the time of
  each case and the sum against the wall time. Measured on 8 cores (0.8.67): 597 s with 2
  workers, 347 s with 4; five long-score builds are over half of the summed time.
  `record` also keeps each page as a PNG named by its hash (`<golden>-pages/`); `check` writes
  one image per changed page (golden | run | changed pixels in red) to a new folder `<golden>-diffs/<UTC time>/`
  for each run (0.63.8; `--diff-dir` names another folder) and prints
  the pixel count and box. `pages` fills the folder for an older golden (no re-record).
- Real pages (0.8.72). `PARTITOR_REAL_PAGES=<folder>` names a folder of the operator with one-page
  scan PDFs (each once showed a defect) and a `corpus.yaml` of expected values: the staves of each
  system (`systems`), the systems with a title above them (`title_above`) and optionally the largest
  difference of staff starts in a system (`x0_spread_max`). `tests/test_real_pages.py` checks them
  (skipped without the variable); `tools/real-pages.py` cuts the pages from the library (`extract`)
  and shows the measured values (`probe`). The folder is also a G0 corpus (`--corpus`), best kept
  in its own golden: record and check with `--only corpus:`. The pages and the manifest stay outside
  the repo (copyright, and the manifest names the scores); a name in the repo is a neutral slug.
  **The values record what the engine gives now, after a person looked at the page. They do not
  prove that the engine is right: it can still be wrong on these pages and on others, and that is
  expected. When a fix changes a value, change it in the same release and say so in the CHANGELOG.**
- `tools/m0_depmap.py` maps the dependencies between functions of the engine
  (one file, or a folder such as `lib/partitor`).
- `tools/check-modules.py` checks the module structure of `lib/partitor` (§12.3).
  `tools/bench-start.sh` measures the start-up time of the engine.
  `tools/bench-detect.sh [--jobs N] [--runs N] SCAN.pdf` measures the page analysis (`detect`) of one scan:
  one job by default (the web app runs one), an empty cache, a header with version, CPU and scan hash, and one
  tab-separated row per run. Compare figures of the same version, scan and jobs only.
  `tools/bench-web.sh [--node PATH] [--runs N] [--workers 1|2] SCAN.pdf` measures `detect` of the web engine (Pyodide in Node)
  in the same output shape, with one worker (the default, one core) or with two (§12.6). The header and the fourth field of a
  row give the workers, and a run with two workers in which the helper did no page is a failed run.
  `tools/bench-web-bundle.sh OUT.tgz` packs the built web files and the runner with its helper for a computer
  without a clone of the repository (Node 20 is downloaded and checked when it is missing).
- `tests/test_ci.py` fails when the number of discovered tests falls below
  `MIN_TESTS`. Raise that number with every step that adds tests.
- Layout defaults come from **printed** test pages, not from the screen.

---

## 11. Known limits

See `KNOWN-LIMITS.md`.

---

## 12. Code map

The engine is the package `lib/partitor/`, in the modules of `tools/modules.txt` (the split took the releases
`0.5.0-dev.1` to `0.5.0`). `lib/partitor-engine` is a launcher: it puts `lib/` on the path and
starts `partitor.cli_main.main`; `python -m partitor` starts the same function. Every step of
the split kept the output identical (`tools/g0_golden.py check`). The development history of the
engine is in `HISTORY-ENGINE.md`. The tables below are the map of the code.

### 12.1 Modules and import levels

A module imports only from a **strictly lower** level. `tools/modules.txt` is the
machine-readable list; `tools/check-modules.py` enforces it.

| Lvl | Module | Owns |
|---|---|---|
| 0 | `config` | Tunables, `TUNE`, layout and score keys, defaults, paper sizes (`PAPER`), name helpers |
| 0 | `model` | Data classes `Staff`, `PageResult`, `Strip`, `RestRun` |
| 0 | `helptext` | The help entries, read from `help.json` (§12.8) |
| 0 | `record` | The item record across versions: stamp, migrations, the known keys (§12.10) |
| 0 | `hooks` | The platform seam: Linux defaults that a platform pack may replace (§12.6) |
| 0 | `accel` | The kernel functions of a platform pack (`ACCEL`), and `morph_ex` and the shortlist of the clef search (§12.6, 1.2.0) |
| 0 | `npkernels` | The numpy form of the kernels `rotate`, `dewarp`, `binarize`, and `clef_screen` (§12.6, 1.7.4) |
| 0 | `kernelcalls` | The checked functions of the kernel hooks on top of the Rust kernels, for the browser pack and the Linux pack (§12.6, 1.8.0) |
| 0 | `outfile` | Writes of output files with one clear error when permission is denied, and of text files that a stop cannot cut (§12.6) |
| 0 | `typography` | Fonts and text measure; cut and fold guides; fold-out assembly text |
| 0 | `hbars` | The H-bar of a multi-bar rest: its look (`rest_bar`), its drawing, the merged measure |
| 0 | `mapping` | Staff label to part map, accent folding (`fold_accents`); `reference_key` (0.48.0) |
| 0 | `answers` | The answer list: the Forms of each question, `forms_of` (§12.6, 0.48.0) |
| 0 | `ledgerlines` | The ledger lines beside a notehead; a head joined to its ledger line; the two strokes of a sharp; the 8 under a G clef |
| 0 | `journal` | The answers of an unfinished `new`, and their resume (§12.11) |
| 0 | `headmarks` | Page numbers and running heads that the parts leave out |
| 0 | `tempo` | The word list and the metronome pattern of a tempo mark |
| 1 | `bars` | Bar numbers, bar marks, barline edits |
| 1 | `console` | Output primitives, colours, counters, prompts, `Abort`; the help ids of a question (`helptext`) |
| 1 | `vision` | Page render, tracking, dewarp, staff and system detect, OCR |
| 1 | `clef` | Clef signature, notehead steps, ambitus |
| 1 | `prefixes` | The clef and key prefix of each line (`find_prefixes`, `prefix_session`) |
| 1 | `strips` | Strip build, group strips, bar marks, rehearsal boxes |
| 1 | `turnplan` | Page-turn planner: spreads, fold-outs, turn classes (§5.7) |
| 1 | `history` | History of the saved choices (§12.9) |
| 2 | `markcopy` | Rehearsal letters and tempo marks in the lines and rests of every part |
| 2 | `parallel` | `fork_map`, job and memory sizing |
| 2 | `runlog` | Run log of one CLI run, off by default (§12.5) |
| 2 | `ownership` | Ink ownership, safety gate, barline detect |
| 2 | `lines` | Line fitting, labels, multi-bar rests, saved lines |
| 2 | `cues` | Cues: the cue syntax, `split_rest`, the crop of a cue, the table of long rests (§13) |
| 2 | `stagecache` | Stage cache of the page analysis (§12.4) |
| 3 | `analysis` | Page loop, preview, cache read and write around `analyse_page` |
| 3 | `cueplace` | Cues in the lines of a part: split of a rest, drawing of a cue (§13) |
| 3 | `tacet` | A movement of rest bars only becomes the word Tacet with the movement title (§4.2 item 9) |
| 3 | `libsettings` | Library settings: `settings.yaml` of the library, `set KEY=VALUE` with no piece id (§3) |
| 3 | `render` | Packing, page plan, part drawing |
| 4 | `partplan` | Part planning: the options table of `plan` (§5.8) |
| 4 | `library` | Item folder, ids, load and save, parts folder swap, `step_size` |
| 5 | `build` | `pieces`, `detect`, `build`, run and report helpers |
| 5 | `proof` | Proof PDF |
| 5 | `cli_joins` | Joins and splits of systems (`system_joins`, `system_cuts`) with their names |
| 6 | `checks` | The problem list of a score (§12.7) |
| 6 | `cli_common` | Shared CLI helpers, `set` |
| 7 | `cli_bars` | `bars` command |
| 7 | `cli_parts` | `parts`, `groups`, ambitus menu |
| 7 | `cli_review` | `show` (the review) and `check` (§12.7) |
| 7 | `cli_cues` | `cues` and `cue` commands (§13) |
| 7 | `cli_plantab` | The rows of `plan`: option table, option data, trial groups |
| 8 | `cli_items` | Item commands |
| 9 | `cli_main` | Menu, `main`, sandbox check |

### 12.2 Where a DESIGN section lives

| DESIGN section | Module |
|---|---|
| §2, §2.1 naming, §3 settings | `library`, `config` |
| §4.1 base pipeline | `analysis`, `build` |
| §4.2 items 1, 3, 7 (barlines, numbers, pickups) | `bars` |
| §4.2 item 2 (the clef and key prefix; re-flow removed) | `prefixes` |
| §4.2 items 5, 8 (bar number place, rehearsal letters) | `strips` |
| §4.2 item 9 (multi-bar rests, tacet) | `lines`, `hbars`, `tacet` |
| §4.3 items 1, 6, 12 (gate, text ownership, system window) | `ownership` |
| §4.3 items 2, 3, 5, 9, 10 (scan, plausibility, grouping, edges, conditioning) | `vision` |
| §4.3 item 4 (per-system mapping) | `mapping` |
| §4.3 item 13 (ambitus) | `clef` |
| §4.3 items 7, 11 (multi-work, group outputs) | `build`, `strips` |
| §4.4 parallel | `parallel` |
| §13 cues | `cues`, `cueplace`, `cli_cues` |
| §12.4 stage cache | `stagecache`, `analysis` |
| §12.5 run log | `runlog`, `console`, `cli_main` |
| §12.7 problem list | `checks`, `cli_review` |
| §12.8 help | `helptext`, `help.json`, `cli_review` |
| §12.9 history | `history`, `library`, `cli_review` |
| §12.10 item record | `record`, `library`, `build`, `cli_common` |
| §5.1 to 5.4, 5.6 layout | `render` |
| §5.7 page-turn planner | `turnplan`; print of fold-outs: `render`, assembly text `typography` |
| §5.8 part planning | `partplan` |
| §5.5 typography | `typography`, `lines` |
| §6 CLI | `cli_*` |
| §8 security (sandbox check) | `cli_main` |

This map gives the main modules of a section. A module without a row serves several sections: §12.1 lists
every module.

### 12.3 Rules

- **Levels.** No import of the same or a higher level, no cycle, also not inside a
  function. Every module starts with `from __future__ import annotations` and the SPDX
  line. `lib/partitor/__init__.py` has no imports: every start of the engine reads it.
- **Shared state (R1).** A name that other modules rebind, and every name in
  `tests/patchable.txt`, is used as `owner.NAME` (import the module, not the name).
  `from owner import NAME` makes a copy: a test patch or a rebinding then changes the
  owner and leaves the copy as it was. Today these are `console._TTY` (rebound in a
  worker), `config.TUNE`, `config.SIZE_FIRST`, `parallel.fork_map`, `analysis.analyse_one`
  (patched by tests; no other file has a copy and reads `analysis.analyse_one`),
  `ownership.analyse_page` (patched by tests; `analysis` reads `ownership.analyse_page`),
  `stagecache.ANALYSIS_CACHE_FORMAT` (patched by tests),
  `render.SYSTEM_GAP_LAST` (patched by tests; `page_lines` reads it in `render`, the script
  has no copy), `build.run_build` and `build.cmd_build` (patched by tests; their readers use
  `build.run_build` and `build.cmd_build`, also the command table of `main`, and
  no other file has a copy), `cli_items.cmd_rebuild` (patched by tests; menu `r` and the
  command table of `main` read `cli_items.cmd_rebuild`, no other file has a copy) and `vision._TESS` (the
  path of the tesseract program; nothing rebinds it, but the plan names the owner, so the
  script reads `vision._TESS["path"]`). An object that is changed in place and never
  rebound (`console._counts`, `_FAILURES`, `_WARNINGS`, `clef.CLEF_LAST`, `clef._CLEF_TPL`,
  `clef._TPL_DOC`, `render.LAST_RENDER`, `render._LOGO_WARNED`, `build.LAST_BUILD`) may be imported by name: both names are the
  same object. `console._reset_counts` keeps it so; the three clef objects are private to
  `clef`, and `render` fills `LAST_RENDER` with `.update` and item assignment only;
  `build` fills `LAST_BUILD` with `.clear` and `.append` only. The
  page-turn costs (`TURN_BAD`, `PAGE_COST`, `FILL_COST` and the like) stay constants of
  `typography`; `render` imports them by name. `library` has no name of this kind: it
  keeps no state in memory (it works on files) and no test patches a name of it.
  `check_margins` and `MIN_MARGIN_MM` are in `config` (plan O7): the script and `library`
  use them, `render` does not.
- **Image libraries.** Commands that read no image (`list`, `show`, `set`, `expand`,
  `contract`, `bars`, `parts`, `groups`, `meta`, `rename`, `reid`, `proof`, `--version`,
  `--help`) start without cv2, numpy or pymupdf. Only PyYAML is loaded. So the modules on
  their path (`config`, `console`, `model`, `mapping`, `typography`, `bars`, `clef`,
  `library`, `proof`, `cli_common`, `cli_bars`, `cli_parts`, `cli_items`, `cli_main`) do not
  import cv2, numpy or pymupdf at the top: a function imports the package it uses
  (`import numpy as np` inside the function), and `model` imports numpy under
  `TYPE_CHECKING` for its annotations (they stay strings). The heavy modules (`vision`,
  `strips`, `prefixes`, `hbars`, `ownership`, `lines`, `analysis`, `render`, `parallel`, `build`) may
  import them at the top. A light module reaches a heavy one only inside the function that
  needs it (`from .build import run_detect` in `analyse_item`); `main` loads `build` for
  `pieces`, `detect` and `build` only. No test patches `pymupdf`, `cv2` or `np` in a module.
  `tests/test_lazy_imports.py` runs each light command in a fresh interpreter and looks at
  `sys.modules`. `PAPER` is in `config` (the `build` option `--paper` needs it before
  any image library loads) and `step_size` is in `library` (`expand` and `contract` need it).
- **`global`.** `global NAME` is allowed only for a name that the same module assigns
  or defines at top level. For a name of another module write `owner.NAME = value`.
- **Size.** At most 1 100 definition lines per module. One module is exempt
  (`ownership`: `analyse_page` is one function of 397 lines; its later passes are the functions `_page_title`, `_window_owners`, `_paint_owners`, `_staff_labels`, `_start_barline`, `_bar_numbers`, `_repeat_signs` (1.4.0), `_footer_discards`, `_barline_ends`, `_movement_starts`, `_system_marks` and `_staff_steps`).
- **Pickles.** Saved `.lines` files hold class paths. Files of 0.4.2 say `__main__.Strip`;
  files written since 0.5.0-dev.2 say `partitor.model.Strip`. The reader (`_LinesUnpickler`, in `lines`)
  accepts `__main__`, `partitor`, `pt` and every `partitor.*` path for `Strip` and `RestRun`
  only, and will keep doing so, so a later rename of a module does not break saved files.
  An older engine that reads a new file stops with an unpickling error, which `load_lines`
  turns into "rebuild the part". `LINES_FORMAT` stays 1.
  A damaged file is refused the same way: `load_lines` reads the whole gzip stream first (gzip checks its CRC
  at the end), so flipped bits give "rebuild the part" at once and pickle never sees them.
- **Fonts.** `typography.font_dirs` computes the repo folders from its own file
  (`lib/partitor/typography.py`): the order is `PARTITOR_FONTS`, `share/fonts` of the repo,
  `/opt/partitor/fonts`, `lib/fonts`. A test lists them, because a wrong depth falls back to
  the built-in Times without a message.
- **Version.** `VERSION` lives in `lib/partitor/__init__.py`. The file `VERSION` in the
  repo root carries the same number for the wrapper and the installer; a test checks it.
- **Entry point.** `lib/partitor-engine` defines nothing: it puts its own folder on the path
  (`sys.path.insert` from `os.path.realpath(__file__)`, so `python3 -I` and a start through a
  symlink work) and calls `partitor.cli_main.main`. `python -m partitor` (`__main__.py`, with
  `PYTHONPATH=lib`) calls the same function. `bin/partitor`, the sandbox and the file name are
  unchanged.
- **Tests.** `tests/support.py` exports `pt`, a view over the package: a read finds the module
  that defines the name, a write goes to that module (so a patch through `pt` reaches the only
  place that reads the name), and a name that no module defines raises `AttributeError`.
  Tests that patch use the owner module (`build.cmd_build`, `cli_items.cmd_rebuild`).
- **Checks.** `tools/check-modules.py --static` (also in `tools/check-repo.sh` and CI),
  `--import` (each module alone in a fresh interpreter), `--affected MODULE` (the modules
  that import it, and the test files to run).

### 12.4 Stage cache of the page analysis

`detect` and `build` run the same analysis of each page (`ownership.analyse_page`). The
result (`PageResult`, with the owner image) is kept in `cache/` of the item folder, one file
per page (`p0007-<key>.pcache`, gzip level 1 of a pickle, 0.5 to 0.7 MB for a 400 dpi page),
so a `build` after a `detect`, and a second `build` of the same score, read the page instead
of analysing it. The cache holds the result **before** the operator's bar edits; `analyse_one`
applies those edits to every result, read or new.

- **Key.** SHA-256 of: the PDF content hash, page number, dpi, OCR on or off, the system base
  (always 0 with the cache), the operator's system joins on that page (only when there are
  some: a page without joins keeps its entry, 0.8.22), `TUNE["page_header_sp"]`, the OCR languages (`TUNE["ocr_languages"]`; in the key only when they are not just `eng`, so an English piece keeps its entries), `ANALYSIS_CACHE_FORMAT`, a
  hash of the source of every module that `ownership` reaches by relative imports
  (so a code change cannot give a stale hit, with or without a new release number; the scan of the
  imports reads only the statement lists of each module, and the hash is made once per process and
  state of the package files, their sizes and modification times, 1.2.6), the
  versions of cv2,
  numpy and pymupdf, the tesseract path, its version line and `TESSDATA_PREFIX` (with the OCR
  runner of a platform pack instead: `runner` and its `ocr_id`, §12.6), and the music
  font (file name and size; without it the clefs are read by shape rules, 0.8.77). The
  analysis reads no other setting (`PARTITOR_*` variables do not reach it). The release number
  is not in the key: a release that leaves the analysis code alone keeps the entries (0.7.1).
  The reader reads an entry to its end, so the checksum of gzip is checked; a damaged entry is a
  miss (0.8.78).
- **Format.** `ANALYSIS_CACHE_FORMAT` (1) is part of the key and of the file. The reader
  (`_CacheUnpickler`) accepts `Staff`, `PageResult`, numpy array reconstruction and a few
  builtins, and nothing else.
- **A failed read is a miss.** A corrupt, truncated, old-format, wrong-key or refused file is
  deleted and the page is analysed again, with one `cache:` note per process. The output is the
  same as without a cache.
- **Write.** Temp name, then `os.replace`; the other entries of the same page are removed,
  so one entry per page stays. Two processes with the same key write the same bytes. A write
  that fails (read-only folder, full disk) is skipped with one note.
- **Entries made ahead.** `stagecache.AHEAD` ({PDF hash: folder}) is module data that a platform pack may fill; it is empty on Linux. A page
  that the item's cache lacks is looked for there under the same name, so with the same inputs, and moved into the item with its analysis
  time. The browser pack analyses pages there while `new` still waits for the page range (`docs/BROWSER-INTERNALS.md`). A copy that fails
  is a miss.
- **Switch.** `PARTITOR_CACHE=0` (also `off`, `no`, `false`) keeps no cache and reads none. The
  wrapper passes the variable into the sandbox.
- **Visible.** When entries exist, `detect` and `build` print one line:
  `analysis cache: N of M page(s) found`. Nothing else in the output changes.
- **Why a miss (0.31.0).** Each entry also keeps the parts of its raw key (`key_parts`: pdf,
  dpi, ocr, format, src, cv2, numpy, pymupdf, tesseract, music, page, sys_base, header_sp,
  joins); the key itself is the same hash as before, so older entries still hit. On the first
  page of a run that misses while an older entry of that page exists, one note names the parts
  that differ in words and the version that saved the entry: `analysis cache: page 3 analysed
  again: the analysis code of partitor changed (saved by partitor 0.26.0)`. An entry from
  before 0.31.0 has no parts: "the entry is from an older partitor".
- **Time (0.31.0).** `analyse_one` measures each page it really analyses; `put` keeps the
  seconds in `cache/timing.json` (`{page: seconds}`; per computer, as the whole folder).
  `cli_common.analysis_estimate` counts the pages without a fitting entry and takes the median
  seconds; `time_text` says it in words. `analyse` (before "Analyse again?"), the part-name
  question that analyses again, "Build now?" of `new` and `rebuild` print one line first:
  `analysis time: 12 of 12 page(s) to analyse, about 14 minute(s) on this computer` ("up to"
  where workers can fork). The browser card of a piece shows it under **Build parts**. G0
  leaves out `analysis time:` and `analysis cache:` lines: they differ between computers.
- **Size.** About 0.6 MB per page; a 70-page score about 40 MB. The folder is part of the
  item: `rm -r cache/` is always safe.
- **After the read.** A build cuts one strip per part and system from the owner image
  (`strips.make_strip`). Since 0.8.33 it reads only the box of the part's staves: one pass per
  page (`owner_boxes`) gives the box of every owner code, and each strip reads its box, not the
  whole page. Before, each strip read the whole page (a 70-page score with 17 parts: 1 138 full-page
  reads, about 200 s of a build whose pages were all in the cache). The strips are the same.

### 12.5 Run log

A diagnostic record of one CLI run, for the operator who wants to hand over what happened
(text, not screenshots). It is for diagnosis of the output and the prompts; it is off by default.

- **Switch.** `PARTITOR_LOG_DIR=<folder>`. Unset: nothing changes, nothing is written. The wrapper
  (1.0.12) checks that the folder is absolute and exists (0.56.0: and has the characters of a library
  path only, as `ReadWritePaths` is split at spaces), adds it to `ReadWritePaths` and passes the
  variable into the sandbox; user `partitor` must be able to write there (not below `/home`).
- **File.** One file per run, `run-<date>-<time>-<pid>.log`, mode 0644 before the umask of the
  sandbox (0027, so 0640). It holds the full paths and score names of the run: keep it local.
- **Content.** A header (version, arguments, folder, Python, every `PARTITOR_*` variable), then every
  line printed to stdout (`out`) or stderr (`err`), colour removed, each with the seconds since the
  start; the answer to every prompt (`in`, from `console.ask`, so also `yes`); a traceback when the
  run crashes; the exit code (`exit: <code>`). A progress line keeps only its last state. The screen
  shows exactly what it showed before.
- **Mechanism.** `cli_main.main` calls `runlog.start` and `runlog.finish`. `start` replaces
  `sys.stdout` and `sys.stderr` by a tee that passes every write on and logs whole lines; the
  workers of `fork_map` inherit it and write whole lines with one `os.write` on an `O_APPEND`
  file. `console.ask` calls the callbacks in `console._ANSWER_LOG` (a list changed in place, R1);
  `runlog` (level 2) adds its callback, so `console` (level 1) does not import `runlog`.
- **Reading.** `partitor log [N|FILE] [--tail N] [--list]` (`runlog.show_log`) prints a log of the
  folder: N counts from the newest (1); a file name is a bare name in the folder, no path. The
  command starts no log of its own, so reading logs adds none.
- **Failure.** A folder that cannot be written gives one line on stderr (`run log off: ...`); the run
  goes on.

### 12.6 Platform seam (`hooks`) and platform packs

Linux is the product. Windows and macOS are best effort; the web browser
(`platforms/browser/`) is supported. Work for them must not change, slow or block Linux, and
people who improve them must not need to change the core.

Policy of the maintainer (keep it):

- **Linux is primary.** Production runs on Linux. A platform never sets the direction of the
  core.
- **One core, no fork.** Linux and the web browser run the same `lib/partitor/` (the browser
  loads it from `engine.zip`, made from the working tree). No platform gets a copy of a core
  module. A difference goes through a hook with a Linux default.
  - A core fault that shows on one platform only is fixed in the core when the fix keeps the
    Linux output equal (G0). Example: `np.repeat` counts are `np.intp`; in WebAssembly the native
    integer is 32 bits, on 64-bit Linux 64 bits. Core code does not assume a 64-bit native
    integer.
  - A faster method for one platform goes into the core only if Linux is faster or equal with
    it, or slower by a fraction of a second for a large gain on the platform (operator,
    2026-12-07). The output stays equal in every case. Otherwise it is a hook with a Linux default.
  - Pixel resampling is exact. Deskew (`vision.rotate`) and dewarp (`vision.dewarp`) use
    partitor's own bilinear sampler (`vision._sample`) with integer arithmetic only, not
    `cv2.warpAffine` or `cv2.remap`: those differ between OpenCV versions (4.11 and 5.0: up to 5
    grey levels on 6% of a deskewed page) and between the SIMD and the plain path of one build,
    and a clef on a near tie then changed (C4 against F4). The same page now gives the same pixels
    on every CPU and in WebAssembly; unit tests pin them, natively and in Pyodide. This change
    moved pixels of skewed or bent scans once (G0 re-recorded at 0.23.0, operator's decision).
  - OpenCV in Pyodide is built without SIMD and runs one thread: most calls are 2 to 4 times
    slower than native, a morphology with a long kernel up to 140 times. The missed-staff gate
    (rows with a line across 35% of the page) took a third of the browser's analysis time. Since
    0.45.5 the openings with a 1 x L rectangle are numpy (`vision.hopen`, `vision.hclose`,
    `vision.rows_with_run`): the same pixels as OpenCV (unit tests compare them, natively and in
    Pyodide). The gate is faster on Linux too (it erodes only the rows with enough ink); the
    openings of `line_mask` and `detect_staves` cost Linux a few tenths of a second a page.
  - The browser output does not yet equal Linux on every real page. Its
    library versions (Pyodide) differ from the Linux pins, so one codebase does not yet give the
    same output. `platforms/browser/tests/node-unittest.mjs` runs core unit tests inside Pyodide.
  - Web start-up (1.1.3, output unchanged): the build compiles the `.pyc` files of the engine (in `engine.zip`) and of the
    packages (`site-pyc.zip`) with Pyodide itself, so the web start does not compile sources; the worker unpacks
    the package archive only when its Python equals the one that compiled it (`build.json`). English OCR data
    is read at start, the other languages on first use (`ocr-bridge.js`, `loadLang`; the list `partitorOcrLangs()` is
    unchanged). The clef templates are drawn with a `TextWriter` and one `Font` object (`clef._clef_template`): the same
    pixels as `insert_text`, a test pins them. The standard library is the compiled one of the Pyodide project, packed again
    with deflate by the build, and `entry.warm` does the first steps of an analysis after the start. Details: `docs/BROWSER-INTERNALS.md`, "Limits in detail".
  - Exact numpy in the core (1.2.6, output unchanged; Linux gains too). The loops over connected components of
    `ownership.analyse_page` (first owner, labels above a staff, bar-number zone, the word test, repeat dots) and of
    `word_starts` and `mark_bracket_tip` test numpy columns of `stats` with the comparisons of the loops, in the same
    dtypes (an int32 column against a float bound compares in float64, as the scalars did); only the branches that
    need it run in Python, in component order. `accel.label_mask` replaces `np.isin` on label images (one table
    look-up), `_finish_discard` counts the discard codes with one `bincount` (since 1.5.0 only over the discarded pixels, as
    `_gate_discards` tests only those), `_paint_owners` cuts at the system window once a system (1.5.0; before, once a staff), the preview colours come from one table
    of the owner codes (`analysis._owner_colours`), and `vision._hwindow` gives a bool image to the morph hook as its
    bytes. `tests/test_exact_speed.py` keeps the old code as reference functions and compares on edge values.
  - Two forms of a kernel (1.7.4, output unchanged; Linux gains). The methods that make the kernels fast (next items) do not
    need Rust. `npkernels` holds the numpy form of `rotate`, `dewarp`, `binarize`, and `clef_screen`: the arguments and the
    answers of the hooks of the same names, and `None` for an input that a form does not take. The caller asks the pack's
    function (`accel.ACCEL`), then the numpy form, then runs its general code (a page smaller than the Sauvola window, two staff
    tracks at one row, staff lines that are not whole rows). So Linux, Windows, macOS, and a browser without SIMD run the same
    method as the kernels, and a change of a method has to be made in two places: `kernels/src/lib.rs` and `npkernels`.
    - `rotate` and `dewarp` work on 32 rows at a time (the arrays stay in the processor cache) in 32-bit integers, and skip each
      pixel whose 4 source pixels are white. `vision._sample` is the plain form of the same sampler; it serves the general code and the tests.
    - `binarize` computes the Sauvola window only at the pixels between the Otsu threshold and the paper guard, from whole-number
      window sums of cv2 (`boxFilter` and `sqrBoxFilter` without the division).
    - `clef_screen` uses matrix products in float32. Its scores are approximate (error 7.0e-7 at most on 545 real calls) and only
      choose the candidates that cv2 computes. The other three use no matrix product: BLAS may add in another order on another computer.
    - OpenBLAS starts a thread for each processor core for these small products. That is slower (11 ms against 7 ms for a clef search on a quiet
      laptop), and the processes of several jobs then compete for the cores. The entry points
      (`lib/partitor-engine`, `python -m partitor`, the Windows pack) set `OPENBLAS_NUM_THREADS=1` before numpy is loaded; a value of the operator stays.
    - `components` and the morphology have no numpy form: none is faster than cv2. `divide` keeps its float code, which is fast on Linux.
    - `tests/test_exact_speed.py` compares the exact forms with the code of 1.7.3 (reference functions), natively and in Pyodide. `tests/test_kernels.py`
      compares the two forms with each other and both clef screens with the full search. The main G0 set does no clef search: the real-page set does.
  - Two workers in the browser (hook `page_pool`, output unchanged). `build.cmd_detect` (one job) and `build.cmd_build` call the
    hook before their page loop with the pages of the loop. It analyses the pages that the stage cache lacks and puts their
    entries there; the loop then reads them, and analyses each page that is still missing. So the hook can change the time only.
    The browser gives a function when its page allows a second Web Worker (8 GB of memory and 8 processor threads or more). The two
    workers take pages from one table in shared memory (`web/pool.js`). The second one (the helper) gives back the cache file of the page. The
    name of that file is the hash of every input (§12.4); the first worker sends the name that it expects, and the helper gives
    nothing under another name. Only two workers: each needs its own Pyodide (about 1 GB). On the server (12-page scan, 1.8.0)
    two workers are 1.53 times as fast as one. In a trial with 1.6.0, without the page loop, two gave 1.63 times, three 1.99 times, and four 2.24 times. Details:
    `docs/BROWSER-INTERNALS.md`, "Two workers".
  - Rust kernels on Linux (1.8.0, output unchanged). The crate of the browser, built for the computer, does the same steps
    faster than the numpy forms: on the server (12-page scan, 1.8.1) the whole analysis was 1.10 times as fast with one job, and 1.33 times
    with 4 jobs (`docs/BROWSER-INTERNALS.md`). One crate, one set of checked functions, two thin loaders:
    - `kernelcalls` (level 0, no image package at its top) makes the function of each kernel hook: it checks the input, calls an object with
      eight methods, and gives `None` when the input does not fit or the call raised. The object is `partitorKernels` of `web/kernels.js` in the browser, and
      `partitor_linux.native.Native` (ctypes) on Linux. Each pack says where its object comes from and what a fault does.
    - In the browser a fault in a kernel is an exception. On Linux it ends the process (`panic = "abort"`), so `kernelcalls` lets no input through that
      could leave an array: type, contiguity, shapes, the index of a clef template, and the size of the matrices.
    - The library is `kernels/native/libkernels-<id>.so`; `<id>` is made from the sources of the crate, so an old library is never used. `partitor-install`
      runs `platforms/linux/build-kernels.py` as root: cargo builds a copy of the crate in a temporary folder without network, each kernel is compared with
      the code of the core on made-up images, and only a library with the same answers is installed. The service user can only read it.
    - The Rust compiler is a build tool only, and optional: `partitor-install` never fails because of the kernels. The library is not in the repository and not in a
      release: a binary for each processor and C library would need its own build and trust.
    - `lib/partitor-engine` installs the pack when the folder `kernels/native` exists; any error there gives one line and the run goes on.
      `partitor --sandbox-check` names the form that runs. `PARTITOR_KERNELS=0` switches the kernels off. The tests run the launcher with, without, and with a broken library, and
      compare all files of the output. G0 runs in both forms before a release that changes a kernel, `kernelcalls`, or `npkernels`.
    - The stage-cache key does not name the form: both give the same bytes.
  - Kernels of the browser (1.2.0, output unchanged; "Linux" here is the code without a kernel; Linux can use them too since 1.8.0, above). OpenCV in Pyodide has no SIMD, so a few heavy pixel steps took most of the
    analysis time (two ellipse morphologies of the clef window, the resampling of deskew and dewarp, the horizontal windows of
    the line mask, and 19,000 Gaussian blurs of the clef search). `kernels/` holds our own Rust code for them, built to one
    WebAssembly file with simd128 (`kernels.wasm`, about 71 KB; C ABI, no state, no threads). The engine reaches it through eight
    hooks: `morph`, `rotate`, `warp_y`, `clef_screen`, since 1.3.0 `dewarp` and `components`, and since 1.5.0
    `binarize` and `divide`. Each hook gives a
    function or `None` (Linux without the kernels: `None`); the
    function may answer `None` for an input it does not take. `cli_main.apply_pack` puts the functions into `accel.ACCEL`
    (the modules of the stage-cache hash may not import `hooks`), and `vision._hwindow`, `vision.rotate`, `vision.dewarp`,
    `vision.flatten`, `vision.binarize`, `accel.morph_ex`, `accel.components` and `clef._clef_once` (through `accel.LabelScores`) ask `ACCEL` first and run the
    code of Linux when it has no answer. `accel.morph_ex` takes the ellipse kernels of `clef` and `vision.flatten`, and
    since 1.3.0 the rectangles of `clef.note_steps`, `clef._rest_bars` and `ownership.header_titles` (the kernel was 2 to
    10 times as fast as cv2 in Pyodide there; on Linux it is the same cv2 call, and `morphologyEx(MORPH_DILATE)` gives the
    bytes of `cv2.dilate`). `accel.components` takes the connected components of `analyse_page`, `note_steps`,
    `_rest_bars` and `header_titles`; the light calls of small windows stay in cv2.
    - Exact kernels (`morph`, `rotate`, `warp_y`, `dewarp`, `components`, `binarize`, `divide`): integer arithmetic, or floats with the
      operations of the code they replace, the same bytes as cv2 and as the numpy code. Tests compare them on random and
      edge arrays, natively (ctypes) and in Pyodide (the real `kernels.wasm`, against cv2 4.11 and numpy 2.2.5).
    - `dewarp` (1.3.0) does the column loop of `vision.dewarp` and the resampling in one call. For row y the interval of
      the track rows is the same in every column, so the kernel finds it once a row; the value is
      `float32(y + slope * (y - ya[j]) + da[j][x])`, the formula of `np.interp` (left of the first track its value, from the
      last track on its value, at a track row its value), in float64 without fused operations (Rust does not fuse, and
      WebAssembly has no FMA), so the bits are those of numpy. The pack gives `None` for track rows that are not finite
      or not strictly increasing.
    - `components` (1.3.0) gives what `cv2.connectedComponentsWithStats` gives in OpenCV 4.11 (int32 labels and stats,
      float64 centroids). The label order was found by tests on random masks, not from OpenCV's source: with
      8-connectivity a component's number follows the first 2 x 2 block (rows 2r, 2r + 1, columns 2c, 2c + 1) that holds
      one of its pixels, in raster order of the blocks; with 4-connectivity its first pixel. A centroid is the sum of x
      (or y) divided by the area; a background without pixels has the stats (-1, 2147483647, 0, 0, 0) and the centroid
      (NaN, NaN), the quiet NaN. The kernel labels the runs of each row (union-find, the smaller label wins).
    - `binarize` (1.5.0) gives the ink mask of `vision.binarize`. `cv2.boxFilter` on a float32 image of whole numbers gives
      the exact window sum times 1/1681 in float64, rounded to float32 (found by tests on 39 million pixels, OpenCV 4.11 and
      5.0), so the kernel slides whole-number window sums (reflected border) and does the float32 steps of `vision.sauvola`
      only for a pixel that is between the Otsu threshold and the paper guard: the others need no window. The pack gives `None`
      for an image with fewer than 41 rows or columns (the window).
    - `divide` (1.5.0) gives the last step of `vision.flatten`, grey / background * 255. Both images are uint8, so a
      table of the 65,536 pairs holds every answer; the background estimate itself stays in cv2.
    - The clef search (`clef._clef_once`) scores 10 clefs x 3 scales x about 15 shifts, 150 to 300 candidates, each with a
      Gaussian blur. `clef_screen` gives an approximate score of every candidate (error 3.1e-7 at most on 1,244 real calls)
      without a blur per candidate (1.5.0). The blur is linear and separable, `B(T) = V T H'`: the correlation with the blurred
      ink is a sum of one image (`V' a H`) over the mask, and the length of `B(T)` is a quadratic form of the glyph columns,
      whose matrix does not depend on the shift, so it is computed once per template (`kernels/src/lib.rs`, `clef_scores`). This needs
      staff lines that are whole rows and a mask of whole columns, as `_clef_once` makes them; for any other input the scores are
      NaN (the numpy form gives `None`) and cv2 computes every candidate.
    - `accel.LabelScores` gives the choice its exact scores, computed with cv2 when they are asked for. For the best score of a
      label (kind and staff line) it takes every candidate whose approximate score is within `CLEF_SCREEN_EPS` (1e-3) of the
      label's approximate maximum, and every candidate whose score is not finite or below 1e-9. For the best of all it takes
      the labels whose approximate maximum is within EPS of the highest one (since 1.5.0; before, every label), in the
      order of the search. `clef._clef_choice` asks for another label only when a shape fact names one. The result equals the full search whenever the approximation error is below
      EPS / 2: a candidate of the exact maximum can only be left out when some other candidate's approximate score is
      more than EPS above its own, and then its exact score would be lower than that other's by EPS minus two errors. The
      safety net: when the exact score of a shortlisted candidate differs from its approximate score by more than EPS / 4,
      the call runs the full search (`accel.CLEF_SCREEN["fallbacks"]` counts them). About 0.5 % of the candidates need cv2.
    - The cv2 calls `GaussianBlur` and `resize` are not ported: the two cv2 builds already differ in the last bits, and a port
      would be a third variant. (`boxFilter` on whole numbers is exact in both, see `binarize`.)
    - The worker loads `kernels.wasm` after the packages, only when the browser runs WebAssembly SIMD
      (`WebAssembly.validate` of a small module); without it, and on any load error, the hooks give `None` and the old code
      runs. A kernel that raises turns all kernels off for the run (one log line); the analysis never fails because of one.
      Since 1.3.0 the pack passes the numpy arrays to JavaScript as they are (`web/kernels.js` reads their bytes through
      `getBuffer`) and an image answer is copied into a numpy array that the pack made: one copy each way.
      `?kernels=0` in the page address turns them off (for timing).
- **A platform fix stays in its pack** (`platforms/<os>/`). It goes into the core only when it
  is better for every system, Linux included, on its own merits: for example LF line endings
  or a clear error for a file that cannot be written. Such a change is a core change: it has its
  own commit and passes the Linux gates (tests, G0, bench).
- **A new hook** is a core change too: one small commit for the hook and its Linux default, before
  the pack uses it.
- **Platform docs live in the pack folder** (`platforms/<os>/README.md` and other files there),
  so a pack can move to its own repository later. The core docs only point to them; they do not
  explain how to build, install or use a platform. `tests/test_hooks.py` checks the file names.
- **Deferred:** a worker pool without fork (spawn). It would serve Windows only; the plan is in
  `platforms/windows/README.md`.

- **The core is Linux.** `lib/partitor/` has no OS check (`os.name`, `sys.platform`), no
  Windows code (`ctypes`, `msvcrt`) and no loader. Where a system lacks a feature, the core checks
  the feature: `hooks.can_fork()` (Linux: `os.fork` exists), `library.fcntl is None` (no item lock),
  `hasattr(os, "geteuid")` (root check).
- **The seam.** `hooks` holds the Linux behaviour of the few things a platform may change:
  `available_memory`, `console_init`, `tesseract_path`, `ocr_runner`, `ocr_id` and `ocr_langs` (an OCR engine
  that is not the tesseract program, its name for the stage-cache key, and the OCR languages it carries; Linux: `None`),
  `default_library`, `locked_hint`, `setup_hint` (the hint when the library folder lacks `inbox/`
  or `library/`; Linux: `partitor-init`), `ask_handler` and `event_handler` (the question
  protocol, below; Linux: `None`), `can_fork` (worker processes may be forked; Linux: `os.fork`
  exists; the browser: no), `page_pool` (analyse the pages of a score before the page loop, with other workers than
  forked processes; Linux: `None`; see "Two workers in the browser" below), and the kernel hooks `morph`, `rotate`, `warp_y`, `dewarp`, `components`, `binarize`, `divide` and `clef_screen` (a function that does one heavy
  pixel operation for the platform, or `None`; Linux: `None` without the pack `partitor_linux`; see "Rust kernels on Linux" and "Kernels of the browser" below) (`hooks.HOOKS`). `hooks.API` is the version of this list
  (2 since `setup_hint`, 3 since `ocr_runner` and `ocr_id`, 4 since `ask_handler` and
  `event_handler`, 5 since `can_fork`, 6 since `ocr_langs`, 7 since the kernel hooks, 8 since `dewarp` and `components`, 9 since `binarize` and `divide`, 10 since `page_pool`); a new hook raises it. `hooks` imports
  nothing from the package. Callers use `hooks.NAME` (rule R1: `install` rebinds the names).
- **Platform packs.** A pack is a package in `platforms/<os>/` (Windows: `partitor_windows`;
  the web browser: `partitor_browser` in `platforms/browser/`; the Rust kernels on Linux: `partitor_linux`). It
  depends on the core; the core never imports it. Its own entry point calls `hooks.install(pack)`,
  then `cli_main.main()`. `install` refuses a pack with another `API` or an unknown hook name. On
  Linux without the Rust kernels no pack is installed (`hooks.PACK is None`) and no hook code runs at start.
- **Values into the core.** When a pack is installed, `cli_main.apply_pack` calls its
  `console_init` and puts its values into module data: `vision._TESS["path"]`,
  `vision._TESS["runner"]` and `["id"]`, `library.LIBRARY_DEFAULT`, and the functions of the kernel hooks
  into `accel.ACCEL` (a light level 0 module that the analysis modules ask; they may not import `hooks`). A data hook that returns
  `None` keeps the core value. `apply_pack` imports `vision` only for a pack with its own OCR, so a light command
  (`list`) loads no image package on Linux with the kernels.
- **OCR runner.** `vision.ocr_line` pads the crop and makes the gray image (ink 0, paper 255) on
  every system. Without a runner it sends the image as PNG to the tesseract program (`--psm 7`;
  bar numbers with the digit whitelist), as before; the languages of the text (`ocr_languages`) add `-l eng+deu`, and bar numbers
  are always read in English. With a runner it calls `runner(gray, digits)` (and `runner(gray, digits, "eng+deu")` when the
  languages are not just English) instead; the runner reads one line, with only 0-9 when `digits` is true. `stagecache.tesseract_id`
  is then `runner <ocr_id>`, so the cache key changes with the OCR engine. `cmd_detect` warns
  "tesseract not found" only when there is neither a program nor a runner.
- **One tesseract process for a group of lines** (1.7.5). tesseract needs about 0.12 s to start and 0.02 s to read a line. So
  each loop of `ownership` that reads lines of text (heading rows, staff names, bar numbers, labels above a staff) first
  collects its lines and gives them to `vision.ocr_ahead`: one tesseract process reads them all, from a list file. The loop
  then calls `ocr_line` as before, which finds the text in a store (`vision._AHEAD`; the key is the PNG and the arguments of
  tesseract). A line that is not in the store gets its own process. So `ocr_ahead` changes the time only: a wrong exit code,
  a timeout, or a wrong number of texts leaves the store empty. `analyse_page` empties the store at its start and its end. With
  a runner, `ocr_ahead` does nothing. The text of a line is the same in both ways: 0 differences on 526 lines of
  real pages with tesseract 5.3.4 (143 of them with `eng+deu+ita`), and on 383 of them with 5.5.0.
- **Question protocol (the engine API for screens).** Every question of the engine goes through
  `console.ask` (and `console.yes`). Its keywords describe the question: `key` (a stable id such
  as `new.pages`), `kind` (`console.KINDS`: text, yesno, choice, menu, range, part), `choices`
  ((value, label) pairs), `item` (the item the question is about), `context` (the lines it is
  about), `back` (true while a new score has an answer to take back: the page shows **Back**, which sends `<`; §12.11) and `help` (ids of `help.json` for the situation). The `Question` carries `help`: the
  ids of the entries whose `screens` name its key (`helptext.screen_help`, page order), then the
  ids of the call, each once. `item.menu` and `new.build` add the kinds of the open problems. A key
  without help is on the short "no help" list of `tests/test_question_help.py`. On Linux they change nothing: `ask` prints the same line and reads `input()`. When a
  pack gives `ask_handler`, `cli_main.apply_pack` puts it into `console._UI`, and `ask` sends the
  handler a `console.Question` (frozen; `to_json()`) instead of calling `input()`. The handler's
  return value is the typed answer: the same path follows on every system (`q` stops, Enter takes
  the default, the run log gets the answer). Every call in `cli_*.py` has a key
  (`tests/test_hooks.py` checks it); the menus are `library.menu`, `item.menu` and `bars.menu`.
  A question about a long screen takes all of it as its `context`: the engine prints it inside
  `console.block()` and passes the copy (`bars.menu`, `parts.names`); a page never counts lines.
  `data` holds what a page needs to draw its own form: `bars.menu` gives every barline that can be
  removed and every bar that can be split, named by the bar numbers of the proof on the screen,
  the edits not saved, and the open differences, each with the menu command that does it
  (`cli_bars.menu_data`). Each bar has its place on the proof (`proof.proof_places`), so that a
  page can offer the edits on the picture; `bars.remove_barline` gives the place of its bar. `bars.remove_barline` and `bars.keep_printed` give `count` (`excess`, `doubtful`, `why`; `proves`: `remove`, `keep` or empty). A `yes` without a default (`console.yes(prompt, None, why=...)`, 0.45.0) sends the default `""`: the page marks and focuses no button; Enter or any answer other than y or n asks again. `parts.staff_numbers` gives the staves with their clefs and suggested part
  numbers, the parts, whether a join is possible, whether an answer can be taken back (`b`) and the place of the system on the proof
  (`cli_parts.system_data`); from 0.48.0 also `new` (the parts made in this question with the
  answer `n`) and, for each staff, `was` (a name of its map or suggestion that is not a part now,
  else `""`). The answer `n` asks `parts.new_name` (data: `system`, `parts`, `error`: the reason
  when the last name was refused, from `cli_parts.part_name_error`), then the same system again.
  **The answer list** (`lib/partitor/answers.py`, level 0, 0.48.0) is part of the protocol: each
  question key has its Forms (an id, a pattern, the words, an example, how the musician page sends
  it: `form`, `button`, `text`, `fold` or `n/a`, and why when the page does not). A question with
  more than one form checks its answer with `answers.forms_of` first, and refuses an answer of no
  form with the text it printed before (the keys in `answers.GATED`). A page can rely on it: the
  engine takes no answer outside the list. `platforms/browser/tests/test_browser_parity.py` checks
  that every Form with web `form` or `button` has its path on the page. The view by function is
  `docs/CLI-WEB-PARITY.md`: each command, option, menu key, answer, cue option, setting and
  environment variable of the CLI with its status in the web app; `platforms/browser/tests/test_cli_web_parity.py`
  reads that inventory from the code and fails on an item without a row. `parts.names` and `groups.change` give each part (number, name, clef,
  extracted or not), the groups by part numbers and the error of the last answer
  and the place of each part's first staff on the proof (`proof.staff_place`, also in the
  `parts.name` problem) (`cli_parts.parts_data`), since 0.49.0 also each part's `staves` (the most
  staves it has in one system) and `systems` (id, where, staves, map, dropped); the answer
  `s SYSTEM` (an id or the number in that list) asks that system again after the names
  (`cli_parts.ask_system_again`: `?` for each staff, the old map as the suggestion; a system left
  out is put back); `ambitus.part` gives each part with its
  ambitus, its doubts, a suggestion and the place of its first staff. `item.menu` gives `problems` and `steps` (`checks.job_steps`: seven steps from Score to Check the
  parts, each with id, label, menu key, problem kinds (`checks.STEP_OF`), count of open problems
  (build: 1 while the parts are not built as set) and state: done, open or not yet) and
  `built` (`checks.built_parts`: each part file of the last build with pages, page turns, turns
  while the part plays and staff height; empty while changes are not built) and `change`
  (`cli_review.last_change`: the number of the saved change that menu key `z` takes back, 0 when
  none; a page compares it before and after a fix, and says "changed" only when it rose) and
  `said` (the last 30 lines that the menu command before printed after its last answer, its
  `ERROR:` lines too, from `console.said()`; empty before the first key). So a key that only
  prints (`f`, `v`, `o`) or stops with an error shows its result on a page. Since 0.49.0 also
  `outputs` (`cli_main.menu_outputs`: number, name, extracted, group, from `library.build_names`;
  a page asks some of them and answers `r 2 5` or `x 2 5`) and `history` (`cli_review.history_data`:
  every entry newest first since 0.54.0 (n, the line of `history`, analysis or not; about 100
  bytes an entry) with `history_count` and `history_shown` (`HISTORY_SHOWN`, 20: how many a page
  shows before its **Show all changes**); the answer `z N` takes back entry N after `history.back`,
  as `z` does for the last one. Since 0.54.0 also `notes` (`cli_common.menu_notes`): what the CLI
  prints before the menu, `{kind: "warning", text, help}` when a newer partitor saved the item and
  `{kind: "note", text}` for `record.analyse_note`; the CLI prints each once per command, the data has
  them at each menu (the page has no handler for the event `warning`). `f PART` prints the table of
  `plan`, then asks `plan.option` (data: `part`, `options`: n, paper, staff_mm, pages, turns,
  bad_turns, ok, note, now, and since 0.54.0 `default`; `cli_items.plan_options`: every option, and
  `default` marks the rows of the table without `--all`, as built or the best of each paper; the
  printed table is as before; since 0.58.0 no row that is too wide, and `left_out`, the line under
  the table, when there is one); a row number sets it as `plan ID PART N`; `partitor plan` itself does not
  ask. Since 0.60.0 (G7) the answer `f --group NAME=PARTS` (Form `plan-group`, before `plan-option`
  and `plan-table`) runs the trial of `plan --group` and asks nothing, as a trial saves nothing;
  the next `item.menu` only has `trial` (`cli_main.plan_menu`): `groups`, each with `name`, `parts`
  (names, score order), `keep` (the answer of `groups.change` that makes it), `options` (as
  `plan.option`; `now` is the trial build) and `left_out`. Menu `s` prints the settings as `set ID` does, then asks `item.set` with data `keys` (key,
  value, default, kind choice|number|text, choices, min, max, part, set, text) and `parts` (name,
  values set for it) (`cli_common.settings_data`). Since 0.57.0 a value that `set` refuses keeps the
  form open: `item.set` (and `ambitus.part` after a range) is asked again with `error` (the
  `set: ...` text; the ERROR line is printed as before), not the item menu (`cmd_set` with a
  `refused` list; P-590). `new.build` (the
  question "Build now?" of `new`) gives `problems`, as `item.menu` does.
  Since 0.50.0 (forms in place of typed answers): `ambitus.check` gives `part`, `range`,
  and `place` (the part's first staff); since 0.63.0 (AMB-PICK) one doubtful side: `side`,
  `doubt` (why), `cands` (`checks.side_cands`, with the `view` of each note: `proof.candidate_view`,
  the bar of the note and its nearer neighbour bar, fractions of the page height) and `error`
  (a strike refused); `ambitus.unread` gives `text` and `parts` (name, range as read); the page shows the `from` of
  `ambitus.part` as a list, and `ambitus.value` gets `auto`, `on` or `off` from it. `bars.menu` gives `systems` (n, id, where,
  first bar, pickup, incipit, movement, fixed; for `p N`, `i N`, `f N=B`) and `completes` (cmd
  `s N:I`, system, bar, on: the bars after a repeat sign). `bars.add_barline`, `bars.split` and
  (since 0.51.1) `bars.pickup` (its first bar) give `system` and `at` (`cli_bars.bar_place`: the bar, or a line at its percent),
  `bars.keep_printed` the `system` and its `view`, `parts.drop_above` the `systems` and their
  `views` (`proof.system_view`, the box of `parts.staff_numbers` too). `cues.cue` gives `target`,
  `parts`, `rests` (`cli_cues.rest_rows`: first, last, n, letters), `cues` (n, text), `others` (the
  other parts, only when the part list `cues.part` follows) and `error`. `pages.move` gives `part`
  and `pages` (`cli_items.page_rows`: page, bars, systems, room, turn, manual, pin, move) and takes
  `clear` (as `pages --clear`). `short.part` gives `parts` (number, name, short, own).
  `parts.names` gives `joins`, `cuts` (cut, where) and `cut_places` (the places where a system can be cut) and takes `split p5:4`, `unsplit p5:4` (`cli_parts.split_systems`, as the join) and `unjoin p5:4` (`cli_parts.unjoin_systems`:
  the time, `analyse.again`, then the join is taken back and the score analysed again).
  `new.pages` takes `pieces` (`cli_items.new_pieces`, with `build.find_pieces` as `partitor
  pieces`: 200 dpi, no label OCR) and asks again with data `pieces` (from, to, title).
  `console.event(kind, **data)` sends progress and state to `event_handler`; on Linux it does
  nothing. The events: `progress` (text: every progress line), `analysis` (page, step, steps,
  saved: one source page of `detect` or `build`; saved is true when the stage cache has it), `stage`
  (text: a build writes the parts), `proof` (folder: the proof was drawn), `built` (folder, rc: the
  end of a build), `item` (folder, id: the item menu shows this item) and `problems` (id,
  problems: the open problems of that item, §12.7; the item menu sends them before each
  answer, and `item.menu` has them as `data.problems`) and `warning` (text, help: every warning
  line, with the id of its help entry or none; `console._warn(msg, help=ID)`) and `part_marks` (pdf,
  marks, turns: a part PDF was rendered; marks: the rests of several bars and the cues on its pages,
  computed only while a page listens). So the order and the
  checks of every wizard stay in one place for Linux and the browser; a page draws forms from the
  questions, it does not copy the flow.
- **Stage cache.** No module of the stage-cache hash (`stagecache.analysis_modules`, §12.4)
  imports `hooks` or `outfile`. A pack therefore cannot change the cache key, and a change in a
  pack never makes Linux items analyse their pages again.
- **No fork.** `parallel.job_count` gives 1 and one `jobs:` warning (also for `--jobs 4`);
  `fork_map` runs in the main process.
- **Output that cannot be written.** `outfile.replace_file` (renames: the part swap, the proof
  PDF) and `outfile.save_pdf` (part PDFs, written by pymupdf) raise `WriteDenied` on "permission
  denied": the file name, or the folder when the part set moves. No retry. `cli_main._guarded` prints
  one `ERROR:` line and the hint of the platform (`hooks.locked_hint`). Linux: a folder without
  write access; Windows also: a file open in a PDF viewer.
- **Text files** are written with `newline="\n"`: LF on every system. `score.yaml` and its copy of an older format go through
  `outfile.write_text`: a temporary file, then a rename, so a full disk or a crash leaves the old file or the new one.
- **File names.** `slugify` gives ASCII letters, digits and hyphens, and part and item names start
  with a number, so no forbidden character and no Windows reserved name reaches a file name.
- **Checks.** `tests/test_hooks.py` checks these rules on the source. The pack tests
  (`platforms/<os>/tests/`) run on Linux with mocks; `tests/test_packs.py` loads them, so they
  count in `MIN_TESTS`. A pack's own docs and build script live in its folder
  (`platforms/windows/README.md`, `platforms/browser/README.md`, `docs/BROWSER-INTERNALS.md`).

---

### 12.7 Problem list (`checks`)

`checks.problems(data)` gives the open problems of a score: what the operator must answer, or
look at once, before the parts are right. It reads score.yaml as it is. It prints nothing,
changes nothing and runs no analysis. `partitor check ID` prints the list (`--json`: as JSON);
the review (`show`, menu `v`) and the end of a build give the count; the item menu sends the list
to a page (§12.6). So the CLI and a page show the same problems.

Each problem: `id` (kind and place, for example `bars.count:p10.s3:89:88`; it stays the same
after an edit somewhere else), `kind`, `basis` (`uncertain`: the analysis is not sure;
`missing`: something is not there; `conflict`: two readings do not agree), `severity`,
`state` (`open`), `place` (system, bar, part, proof page from 0 and box: fractions of the page
height, as `proof.proof_places`), `text`, `fixes` and `help` (the kind). A fix is the typed
answer of a question that exists: `answer` (for example `d 41:2`), `in` (the question key, for
example `bars.menu`), `label`, `cost` (`instant`), `reversible`, and `keep` for "keep as it is".
An empty answer means: that question asks for the value.

Severity: `blocks` (the parts are wrong until it is answered), `harm` (the parts may be wrong),
`look` (look at it once). The list is in that order, then in the order of the score.

| Kind | Basis | Severity | From |
|---|---|---|---|
| `system.parts` | uncertain | blocks | a staff whose part is `?` in `map`, or (0.48.0) whose name in `map` is not in `parts` (the build would lose its music: it stops); one problem a system |
| `bars.count` | conflict | blocks | `bars.bar_mismatches`; fixes: the doubtful barlines in the span and in the system of the mismatch before its first printed number (`d`), keep (`k`) |
| `bars.kept` | conflict | harm | a kept count difference (`bars_ack`) with doubtful barlines before it, or with the count ahead of the printed number (the parts print those numbers twice) |
| `bars.doubtful` | uncertain | harm | a barline without a stroke between the staves (`weak`, not confirmed) outside a count difference; fixes `d`, `r`. look when a printed number later in the movement checks it (the count agrees there). None in a score without strokes |
| `clef.odd` | conflict | harm | a run of systems where a staff has another clef than the usual clef of its part (`clef.part_clefs`); only the octave (G2, G8): look. Fix "The clef is correct": `clef <clef>` for the part in `k` (`ambitus.<part>.clefs_ok`); no run of that part and clef stays a problem. A part that is not extracted has none (0.46.2) |
| `ambitus.unread` | uncertain | look | the notes on ledger lines are not read (`clef.ledger_unread`, 0.63.0) in a piece with a part whose range is from the notes and printed; one problem a piece. Fixes: `k` (type the ranges), `off`, keep (`keep`: `ambitus_ledger_ok`), in `ambitus.unread` |
| `ambitus.doubt` | uncertain | harm | each doubtful side (`clef.ambitus_report(...)["sides"]`) that is not checked (`side_checked`), of an ambitus that is not set by hand; id `ambitus.doubt:<part>:<side>`. Fix "Look at the notes" opens `ambitus.check` for the part; `data`: `side` and `cands` (`checks.side_cands`: every struck candidate and the first 2 that are not, with number, pitch, bar, page, system and `view`, the place of the note on the proof) |
| `turn.playing` | conflict | harm | `built.parts[].bad_turns` |
| `part.tacet` | uncertain | look | `built.parts[].tacet` (movement numbers); one problem each. Fix "Keep the rests": `Part:tacet=off` in `item.set` |
| `parts.name` | uncertain | look | a part with the name `Staff N` |

Planned kinds (they need data that the build does not keep yet): rests only on some pages, a
part that does not fit its page count, cues kept after a new analysis.

### 12.8 Help (`helptext`, `help.json`)

One help source: `docs/operator/help/*.md` (contract: `docs/operator/README.md`, "help/").
`tools/help-export.py` builds `lib/partitor/help.json` from it (`format` 2, committed;
`tools/check-repo.sh` fails when it is old). It is a data file beside the code: the website reads
it without the engine, `engine.zip` holds it, and the Windows build bundles it (`--add-data`). `sections` gives the groups in page order:
`general` (questions, kind `faq`), `problems` (what goes wrong, kind `symptom`) and `kinds` (the
problem kinds of §12.7, kind `problem`). One entry per id; the ids stay the same. Each entry:
`section`, `kind`, `title`, `asked` (other words for the search) and `screens` (question keys
where it applies). A question or a symptom has `answer` (Markdown); a symptom whose answer names
terminal keys may also have `web` (the steps on the browser page). A problem kind has `see`
(what the user sees, the title), `why` (the cause), `check` (what to look at) and `steps` (what
to do), in a block of their own per user interface: `cli` (the terminal menus) and `web` (the
browser page), because the screens change more often than the cause. The text never names a key
of score.yaml: every fix is made in a menu or on the page.

The engine sends ids, not text (A2): a problem has `help` (its id), a question has `help` (the
entries of its key and of the situation), and a warning event has `help`; a page looks the text up.
`tests/test_question_help.py` fails when an id does not exist, when a question key has no help and
is not on its "no help" list, or when a `screens` key is not a question key.
`partitor help` lists the problem kinds with `see`; `partitor help ID` prints any entry. `check`
and menu key `o` print under the list what to do for each kind in it (`steps.cli`).
`docs/operator/advanced.md` ("The problem list") holds the same `see` and `steps.cli` in a table;
`tests/test_helptext.py` fails when they differ, when a kind has no entry, or when an entry lacks
a field. The guide page (`docs/operator-flow.html`) and the FAQ of the website show the
symptoms; the website shows the questions.

Help at a question: `helptext.help_pick(key, ids, query)` chooses the entries, the one choice for
the terminal and a page. Without a query: the entries of the key (`screen_help`), then the ids of
the situation; that is `Question.help`. With a query: `search_help`. In the terminal the answer
`?` prints them (`helptext.help_screen`, `console.show_help`) and asks the same question again;
`? words` searches. `console.ask` takes both before the caller and the run log see an answer, on
Linux and with a pack's handler. `bars.menu` keeps its own `?` (`qhelp=False`): it prints the notes
of the menu, then the same entries. The browser page shows `Question.help` under "Help for this
screen" (the `why`, `check` and `steps.web` of a kind, the answer of a question) with a search
box (`help-search.js`). No entry: the terminal names `https://partitor.ca/faq/`.
`search_help` is a small Python match (BM25 per field, the fields, boosts and synonyms of
`help-search.js`, prefix, fuzzy 0.2 as an edit distance) held to `tests/help-queries.yaml` with
MiniSearch: the same phrasings find their entry in the top 3 with both; the order may differ.

Search: `platforms/browser/web/help-search.js` is the one search of the help, for the website and
the browser version. It uses MiniSearch (MIT, pinned and unchanged in `web/vendor/`, no network)
over `title` (boost 2), `asked` (boost 3) and the text (`see`, `why`, `answer`; boost 1), with
prefix and fuzzy 0.2. `synonyms` (from `docs/operator/help/synonyms.txt`) widens a query: a query
that holds one word of a group also searches the others. No language model. `tests/help-queries.yaml`
holds real phrasings with the entry that answers each; `tests/test_help_search.py` runs the search in
Node and wants the entry in the top 3. Quality grows from `asked` and the synonyms, not from the code.

### 12.9 History of the saved choices (`history`)

`library.save_item` compares the choices of the operator in the new score data with the saved
file (after an analysis: with the score before it) and appends one entry to
`<id>-history.jsonl` when one differs. A choice is every top-level key that the analysis or the
build does not set (`history.NOT_CHOICES` lists those), so a key of a later release is a choice
too, and the map of each system (`map:<system id>`). An entry: `format` (1), `n`, `time`,
`version`, `what` (`analysis`, `back N`, or empty) and `changes` ([{key, before, after}];
`before` or `after` is null when the key is not there). A line of another format is left out
when the file is read. The file is in the item folder, so a copy of the folder keeps it. **Save zip** of the
web app leaves it out (`page.export_item`, 0.58.0, P-538): a share holds the piece, and the piece
opened from the zip starts a new list.

`partitor history ID` lists the entries in words (never a key of score.yaml).
`partitor history ID --back N` puts the `before` values of entry N back, saved, not built, and
draws the proof again. Menu key `z` takes back the last change that is not an analysis, after
"Take it back?" (`history.back`). It refuses when a key changed again after entry N (it names the later
entry), when N is an analysis, when a system of the entry is not in the score now, and when the
number of part names would change and a map would then name a part that is not in the part list
(that needs an analysis). A new part made in a system question (answer `n`, 0.48.0) is saved in
one entry with the map of that system, so `z` takes both back together.

### 12.10 The item record across versions (`record`)

`<id>-score.yaml` is the master record of an item. The CLI and the browser app read and write it
with the same code. An item saved by one partitor version opens in every other version, on
Linux and in the browser: a newer version reads an older item fully; an older version reads a
newer item with a warning and does its best; no version loses what another version wrote. The
keys stay internal (`LIBRARY-LAYOUT.md`); `SCORE-YAML.md` lists each one.

**Stamp.** `library.save_item` writes `format` (the schema number, 1), `written_by` (the
version) and `analysed_by` (the version of the last analysis; detect writes it) at the top of
every save. No stamp means format 1, written and analysed before 0.38.0. A save never writes a
lower `format` than the data had.

**Rules for a change of score.yaml.**
1. Add keys only. Never rename or remove a key, and never change its type or meaning.
2. A new key is optional. Missing means the behaviour of the version before.
3. A key no longer used is still read (ignored or converted) and never used again for another
   meaning.
4. A break that cannot be avoided raises `format` and adds `record.MIGRATIONS[n]` (format n to
   n + 1). It runs on load, in memory, gives the same result when it runs again, and is written
   at the next save. Before that save the old file is kept as `<id>-score.format<n>.yaml`,
   never overwritten (a zip of the item keeps it).
5. Every key is in `SCORE-YAML.md` with its type, its default when missing, the version that
   added it and its kind (input, derived, mixed, state). `tests/data/score-yaml-contract.txt`
   holds the released keys and their types; a key there never leaves the reference.

**Load.** `load_item` runs the migrations of a lower format. A higher format, or a later
`written_by`, gives one warning per command when the command opens the item (`_item_or_die`,
the item menu; the browser also on Open folder and Open zip), through the normal warning path:
"record: ID was saved by partitor X; this is Y. Settings it does not know are kept but not
used. Update partitor for the same result." Then the command goes on. A file that is not UTF-8, no
YAML, or without keys gives `library.ScoreFileError`: the list and the menu show the piece as
"score.yaml cannot be read" and go on; a command on it stops with the file name and the reason.

**Keys a version does not know** stay at every save: the whole data is written back, an
analysis again keeps every top-level key that is not in `record.KNOWN_KEYS` and every key of
`bar_rules` not in `record.BAR_RULES_KEYS`, and the ambitus refresh keeps the other keys of an
entry. The systems are new after an analysis again: an unknown key in a system goes with it
(operator decision, 2026-12-05: a little work again is the accepted price). An unknown value
of a known key is not kept in every case (an unknown `ambitus.from` becomes `auto`).

**Analysis again.** The operator's decisions stay. The answers to the bar questions (pickup,
incipit, split, the first number of a system: `fix`) stay for each system that has the same id
and number of detected bars (`bars.carry_bar_answers`); `bar_rules.answered` holds every place
answered, "neither" and "no" too. `bar_rules_status` follows: `confirmed` when every new proposal
has an answer, else `proposed`, and only the new questions are asked. A system map that the
operator answered comes back as the suggestion of a system still uncertain (as before).

**Derived keys.** `record.DERIVED_SINCE` names a derived key and the version whose analysis
first writes it. When `analysed_by` is older, the item menu says once per command that an
analysis again gives it. The list has `ledger` (0.63.0). The derived keys of before 0.38.0 are not in it: they
cannot be told apart from an empty result.

**Tests.** `tests/test_record.py`: the corpus in `tests/data/items/` (the oldest shape and one
file per release that adds keys) is loaded, checked, built and saved with every key kept; a
file of format 99 with unknown keys warns once, builds, and keeps the keys through a save and
an analysis again; every key of a full run is in the reference; the contract file; the
migration frame. `platforms/browser/tests/test_browser_node.py`: the warning on import, and
the hybrid cycle (analyse on Linux, edit in the browser, build on Linux equals all on Linux).
G0 leaves the stamp lines out when it compares.

### 12.11 The answers of an unfinished new score (`journal`)

`<item>/journal.jsonl`, written by `new` from the end of the analysis to the last question
("Build now?"). The first line holds what a resume needs: the score record before the first
question, the size of the history file, the page range and the suggested title and composer.
Each next line is one answer, `{"q": key, "a": typed answer, "t": time, "f": id of the question}`,
written and flushed by `console.ask` before the answer is applied. `q` and Ctrl-C are not kept,
except where `new` goes on after them and gets another answer.

The item menu and `rebuild` of an item with a journal put the record of the first line back and
run the questions again; `ask` answers them from the lines, in order. When the question at a line
is not the question asked (its key, text or subject differs), the replay stops there, one line says
so and the lines after it go. A save of the record by any other command removes the journal, so a
resume never undoes a later change.

Back (1.0.0): the answer `<` (the page: **Back**, `Question.back` true) raises `console.Back`, a
`BaseException`, so that no handler of errors in the middle of the wizard swallows it. `cmd_new` and `resume_new`
catch it, `journal.back_one` takes the last answer out of the file, and the questions run again on the
record of before the first one (the resume above); the answers before it are replayed, so the record equals the
record after the answer before. `<` with no answer in the journal prints "There is no earlier answer to take
back" and asks again; with no journal open (the PDF and the pages questions) it is an ordinary answer. No journal: the item opens as before. The zip of a piece
leaves the journal out.

## 13. Cues

A part with a long rest can show where another voice enters: a small staff of that voice above the rest
(a cue), or a word at a bar (a text mark). Nothing is made unless the item has the key `cues`. A part
without cues is built exactly as before (the G0 and real-page checks show no difference).

**The key `cues`** (`score.yaml`, §3): `{part or group: [entry, ...]}`. An entry is
`{src: Canto, bars: [23, 24], clef: true, label: null, size: 0.6, anchor: 24, fit: false, sync: 3, align: 3}` (`clef`, `label`, `size`, `anchor`, `fit`, `sync` and `align` are
optional; `label: ""` shows no name; `size` is a factor of the staff, 0.3 to 1; absent: 0.6, or 1 with `fit` or `sync`, `cues.cue_size`) or `{text: Canto, bar: 57}`.
`cues.parse_cues` reads it; an entry that is wrong is left out and named in a warning. A key that is no part or group is ignored at build and dropped by `cli_cues.prune_cues` when the menu opens. `analyse` again keeps
the key when the part names are the same and says so (the bars are read by number: look at them again);
else it says that they were dropped. Set with the menu key `u` (`partitor cues ID [PART]`) or
`partitor cue ID LINE... --parts LIST` (a number is the number of the part file, as for `rebuild`); the line is `VOICE=BARS [noclef] [nolabel] [size=N] [label=T] [anchor=N] [fit] [sync=N] [align=N]`
or `"word"=BAR` (`cues.parse_cue_line`). Saved, not built: `pending` names `PART:cues`.

**Rules.**
- Whole bars. The numbers are those printed in the part. A number that stands twice (a bar cut by a
  line break) is read from the half that stands where the bar of the part stands: the first bar of its line, or the last;
  else where it first stands (`cueplace.source_pieces`, `edge`).
- One voice per cue. The voice is a part with one staff. A part does not cue itself, nor a group its own
  member.
- The cue is a crop of the source line (`cues.crop_cue`) at its bars as one piece, with the clef and key
  of the source in front when the bars do not start the line. The printed name of the voice above the staff,
  bar numbers and rehearsal letters are left out; a lyric under the staff stays. The source is the
  analysis of the page, so a part of a build reads the staves of the voices of its cues too.
- Where it stands: above the staff (above the top staff of a group), `CUE_CLEAR_SP` (1 sp) clear of it
  and above any ink in its columns and above the count of a multi-bar rest. The name of the voice stands
  just above its first bar, small and italic. The bar number and the rehearsal letters stand above the cue.
  Never in the staff.
- The size is `size` times the staff of the part. Its floor is the choice of the operator: look at the
  print of the small and of the large-print copy.

**Bars under a cue.** The bars of the part under a cue become one bar of their own: a multi-bar rest
(a whole rest for one bar) as wide as the cue, so that the first and the last barline of the cue lie on
barlines of the part (to 2 px). A cue of several bars has no barline of the part under its inner barlines,
so none can disagree. The clef of the cue may hang over the barline to the left (`noclef` leaves it out).
The bars before and after the cue stay a rest each (`cues.split_rest`, `cueplace.respan`); the counts add up
to the original count and every number stays right. Rest bars that were printed one by one (not merged)
become that one bar; a printed word between the staves stays where it was. `justify` gives these bars no
extra space (`lines._cue_spans`), the other rests and gaps take it. When a system has no other room (every
other column holds ink), the bar under the cue takes the space and `cueplace.fill_bar` pads the last bar of the
cue with bare staff before its barline (`cueplace.pad_cue`), so that its barline still falls on the barline of the
part and the notes keep their shape. A cue over bars the part plays, at the start of a system, is moved right
until its clef is inside the staff. A system with one more bar number than barlines is numbered only when it ends inside a bar
(`strips.group_bars`); with a barline at the end the extra number is a stub at the start and the system has no
numbers; a cue from such a source system is left out (`cueplace.source_pieces`). A rehearsal letter and the bar number belong to the system: they stand just
above the staff, the cue above them (`Strip.cue_boxes`, read by `strips.ink_cols` and `strips.profiles`). A rest line (no staff of the part in
those systems) becomes a line with bars. A text mark splits the rest in the same way, so that its bar starts
at a barline. Bars of one cue that stand on two lines of the source are one cue (`cues.join_cues`); a cue over
the end of a line of the part is one cue for each line.

**Order in the build** (`build.emit`): the lines of the part are made as before (`fill_rests`,
`merge_rest_bars`, `coalesce_rest_lines`); `cueplace.apply_cues` splits the rests and notes each cue
(`Strip.cue_todo`); `finish_lines` justifies and indents; `cueplace.draw_cues` draws the cues at the final
width (justify would smear a cue drawn earlier) and adds the rows above the staff (`Strip.cue_labels` holds
the names, drawn by `render`); then the layout and the page plan see the lines with their cues. `partitor
plan` counts the height of the cues too (`partplan.with_drawn_cues`, 0.61.9), at the width of each line before
justify; a part built before 0.61.9 needs one rebuild for it.

**Anchor, fit, bars with notes.** The anchor is the bar of the cue whose left barline is pinned to the
barline of the part (`CueSpec.anchor`; default: the first bar of the cue that the part plays, else none). An anchor on the
first bar of the cue, inside a joined rest, is as no anchor: the rest is split there, so both barlines meet.
The bars of the cue before it must be rests of the part and become the piece described above (`cueplace.
apply_cues`); from the anchor on, the part is not changed. The cue is one picture drawn from the barline
before its first bar, at the scale of its size, so its anchor barline meets the part's to 2 px. The bar
piece under a cue is at least `CUE_BAR_MIN_SP` (4 sp) wide, so a narrow cue still meets it. With `fit`
(`Strip.cue_todo`, sixth item: the index of the first bar to fit; seventh: `sync`; eighth: `(bar index, note)` of `align`) `cueplace.draw_cues` gives each cue bar
from the anchor on the width of the bar of the part under it (`fit_widths`; it stops at a bar the part
shows inside a merged rest or on another line) and `scaled_cue` scales that bar sideways to this width
at the height of the scale. With `sync` (implies `fit`) `cueplace.sync_split` reads the notes with a stem (`cueplace.note_xs`: a run of ink of 2.2 sp in the height of a staff, not on a barline, stems within 0.8 sp are one note; the head is read at the end of the stem with more ink beside it; a run with no head or beam of 0.9 sp at either end is the stroke of a sharp, flat or natural, not a note; a line of the part is read from 0.6 sp above its staff, so a rehearsal letter is not a stem; the first bar of a cue is read after its clef, `cueplace.cue_notes`) of the first fitted bar of the cue and of the part's bar on its top staff: the sync-th note of the cue and the first of the part. `scaled_cue` then scales the bar in two pieces, before and after that note, so that they stand over each other; a note that is not found is a warning and the bar is fitted without it. `lines._cue_spans` protects only the rest bars from `justify`.

**Align.** `align=N` (`CueSpec.align`, not with `fit` or `sync`; size as without them, 0.6) moves the whole cue sideways without
scaling it: `cueplace.align_start` reads the notes with a stem (`note_xs`) of the cue bar at the anchor and of the part's bar under it
(the first bar the part plays; a system's first bar starts at its staff) and sets the start column so that the N-th note of the cue stands
over the first note of the part. The cue barline then does not meet the part's. A note not found, a start left of the clef's room at the
staff start, or an end past the line is a warning and the cue stays at the anchor. `align` with no bar where the part plays is a warning at `apply_cues`.

**Checks and failures.** A bar of the part before the anchor must hold no note: `cueplace._plays` (a column with ink in
two or more spaces of one staff) refuses the cue, "plays here". When `lines.rest_only_bars` cannot confirm
a rest (a faint scan, a printed word between the staves) and nothing reads as a note, the cue is placed on
the operator's word and the build says so. Every other failure (a bar that the voice does not have, a
voice with several staves, the clef not found, a cue that would start left of the line, text over the
rest) leaves that cue out and names it in a warning with the bars; the build goes on.

**Not in this release.** A cue in the staff; the choice of a staff of a group other than the top one; the
bulk forms `--parts resting` and `--parts all`; an upbeat before the entry; the voice that sounds next as a
hint in the table; a proof of the cues apart from the built part.

