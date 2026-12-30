<!-- SPDX-License-Identifier: AGPL-3.0-or-later -->
<!-- Copyright (C) 2026 Nathan Wilkes -->
# Known limits

What the engine gets wrong, or does not do. Check these before you trust a
result. The proof PDF (`<id>-proof.pdf`) is the place to look first.

## Input

- Music with one staff per part on clean vector PDFs works best. Phone scans
  work, but fail more often (curl, shadow, light print).
- Not planned: divisi (two parts on one staff), one-line percussion staves,
  page curl beyond what the straightening step corrects.
- Mensurstriche (barlines only between staves) are handled: the dashes are
  removed. A real barline through such a staff is not drawn.
- A PDF page that is not music but looks like it (a manuscript facsimile) can
  count as music. Leave it out with a page range.

## Analysis

| Step | State | Known failures |
|---|---|---|
| Staves, systems | good | Page curl moves staff ends. |
| Barlines, bar count | good | A bar number that touches a cue bracket is not read. A fingering 5 above the top staff can be read as a bar number (a fingering 0 is not, 1.8.3). A barline with a time or mensuration sign close beside it is counted when the sign is nearly the same on every staff (2 or more) of the system; else (one staff, a sign that differs, a poor scan) it is uncertain: it is counted only when a later printed number requires it (and the number of such lines fits), or when you add it. With no later printed number it stays out; the exception is the barline before a warning sign at the end of a system, which is always counted. A page header is taken as a header, not a movement title, when it begins or ends with a number that is its page number in the PDF or that has an item near an outer edge of the page. A header with no number can still be read as a title. The count is checked against printed numbers; a mismatch goes to review. A movement with a pickup or incipit is checked too (since 0.61.4), counting the first bar as bar 0 when the printed numbers do; a movement with a split bar is checked with the bar that completes the split counted as the bar before it. |
| Footer, page edge | good | Marks more than 1 sp past the staff end stay (they could be real). |
| Clefs | about 97 % on real scans | A rare clef (G1, C2, C5, F3, F5) can be read for a common one. G8 is sometimes missed (an 8 that does not touch the clef's curl or sits under it is found, also under a clef that starts late; a faded or very small one may not be; one that touches the top of the clef of the staff below is found when it is a clear 8, 1.0.2); a missed 8 shows the part in G2, with the notes at the same staff positions. Part mapping treats G2 and G8 as the same clef. Where a scan curl bends the lines at the staff start, the clef is read against the lines traced to the start (0.61.8). A start that curves strongly inside the clef itself can still be read one line off (G2 as G1, F4 as F3). |
| OCR | English by default | Tesseract reads the staff names and the titles with its English data. For German, Latin, Italian or French set `ocr_languages` (`partitor set ocr_languages=eng,deu`; the language package must be installed; the Windows setup has all five). A name can still be misread. Correct it by hand (`p` in the item menu). |
| Part mapping | good | Systems with only unlabelled staves after a change in staff count ask the operator. A stray "Continuo" label read by OCR on an upper staff can make a system ask. |
| Lyrics, text ownership | good | A single word can land on the wrong staff. |
| Title below the top of the page | asks, never drops | The question about systems above a title (another piece) is asked only for the first page of the score, and only for a title that is centred, at least 12 sp wide and 1.8 sp high. A title that is left-aligned, small or on a later page is not found; use `analyse ID --drop p1.s1`. |
| Rests | good | Whole-bar rests inside printed staves stay as engraved. A movement of rests only prints "Tacet" (see Tacet below). |
| Ambitus | fair: answer the checks of the notes in doubt | See below. |
| Page turns | good on groups | Systems that end in rests and final double barlines are not used as turn points when `turns=any`. A one-bar rest is too short to turn on. |

## Score shapes

Not verified on a real score:

- A tacet movement: see "Tacet" below (synthetic tests only).
- An upbeat bar with no tempo mark over it and no repeat sign after it is offered as a pickup only when the
  last bar of the movement is short too, ends with a final or double barline, and the two add up to one bar
  (synthetic tests only; no real score with this shape). Otherwise it can be read as a full bar 1, with no
  question when the source prints no bar numbers. Check bar 1; the bar menu (`p 1`) sets a pickup.
- An attacca between movements: a page turn there is reported as at any movement start. Check the source.
- A full score with more than 20 staves on a page.

Seen on an engraved full score of 14 staves and on a string quartet (page 1 of the proof says it for a
score of two or more parts):

- Every part prints the tempo marks that partitor reads above a system: tempo words from its list (Italian,
  German, French, English), gradual changes (`rit.`, `rallentando`, `accel.`, `ritenuto`, `allargando`,
  `stringendo`) and metronome marks. Another word is not copied. Add a missing mark in
  the bar menu (`t 17 Allegro`). A misread word on a scan is a miss, too. A short form (`rit.`, `rall.`, `accel.`)
  counts only with its full stop. A `rit.` over a bar of a multi-bar rest splits
  the rest there, as each tempo mark does.
- A mark that the source prints only above a lower staff stays in that part only. A mark that you remove stays
  in a part whose own staff prints it.
- A final or double barline splits a multi-bar rest. A new movement that has no large title gets its space and
  new line only when a final barline and a tempo word from the list stand there. The bar numbers start again at 1 there only when a printed number of the source after the
  mark counts back to 1; else they go on.
- The hook of a system bracket stays in the part of the top or bottom staff, a short curve left of the clef, when the
  start barline of the system cuts it off from the bracket.
- A page number or a running head above the first staff is left out of the parts when two or more pages
  of the analysed range show it (a number that follows the pages, or the same text at the same place). A number
  seen on a single page is left out too when it stands at an outer edge in the top margin of the page and is the
  PDF page number or one more or less. Other text seen on one page (a running head, a number that is not near
  the page) can be copied into a part and stop the merge of the rest bars there. A smaller page-header distance
  leaves it out (**Settings**, or `partitor set ID page_header_sp=4`).

## Ambitus

A new piece prints the range of each part, read from the noteheads. Check the notes that partitor asks
about: a note in doubt that is accepted unread can make a range too wide. `partitor set ID ambitus=off`
(or the **Settings** form) prints only ranges by hand (menu `k`) and `on`. A piece made by 0.61.0 to
1.0.0-rc.2 has `off` and keeps it.

The lowest and highest note of each part stand on the first system. Every
note counts, so a false notehead changes the range. Causes seen: a beam or flag
start near a head (the flag curl of a stem-down eighth is dropped by its width, also when a staff line cuts its head in two), a staff-line remnant in an empty stretch, a flat or another sign
counted as a head (a sharp or natural is not), a head on a line that is missed (the range narrows). Whole
and half notes on a line can be missed. A bar rest block alone in its bar is
not a note (0.62.1); a rest block in a bar that also holds notes can still be
read as a note in the space under the 4th line.

Notes on ledger lines are read on scans and on engraved editions, where the
ledger line reaches only a little past the head (0.63.4; before it an engraved
string quartet read 4 of 319 heads at the first ledger step, now 225). Some are
still missed. A piece where the ledger test accepts under 10 % of 30 or more
heads at the first ledger step prints no range read from the notes and shows the
problem "The notes on ledger lines are not read in this piece"
(`ambitus.unread`): type the ranges, use them as read, or set no ambitus. Heads
beyond D1 and C7 on a treble staff (the same distance on other clefs) are not
counted.

Measured with the checks (three benchmark scores, the operator strikes only what
is not a note): every range printed was right. Three scores are a small sample.

A part on two staves with two clefs (piano, harp): the clef of one staff can be taken for a misread of the
other, so the range can be wrong. Type the range (menu `k`). A continuo part (organ, harpsichord) prints no range
read from the notes unless you set it to `on`.

The operator is the defence. The proof rings each extreme in green with its bar
and page. For a doubtful side (0.63.0) it rings the first two notes in doubt
with numbers (1, 2): in menu `k`, `x1` says ring 1 is not a note and the next
note takes its place, `u1` takes it back, and Enter uses the range. Enter also strikes the note in ring 1 when
the part has no other place for it: it is seen once, 3 or more steps beyond the next note, and that next note is seen at 2
places or more (a beam or a rest block read as a head). The question says so (`Enter = C4-E5 (1 is not a note)`);
type the range to keep a real note. The web app
shows the same notes in pictures of their bars (**✕ Not a note**, **Undo**).
`partitor show` lists the extremes, doubtful ones with `?`, and the places
struck out. Menu `k` sets a range by hand; a hand value is never overwritten.
Accidentals are not read, so a range has letter names only.

Ideas not built: reject accidentals and beams by shape, require ink on 60 % of
the rows of a blob, a usual range per instrument as a doubt signal only,
per-system consistency.

## Layout

- The staff of a part is as large as the width of its longest source system allows. Re-flow
  (cutting systems at barlines for a larger staff) was removed in 0.39.0: it needed two to three
  times the pages and spaced the music poorly (`DESIGN.md` §4.2 item 2). Use paper `ledger` for a
  larger staff.
- Ledger output enlarges 1-bit strips about 2.2 times; the quality on a print
  is not measured.
- Margins and sizes are estimates from test prints on a few printers. Check the
  first print of every part.

## Tacet

- A movement is printed as Tacet only when every bar of the part in it passes the rest test and the analysis read no
  notehead on its staves; a doubt keeps the
  lines of rests. Not verified on a real score: the tests use synthetic lines. A part in the part list that no
  system maps to a staff (the source prints no staff for it) gets one page with its name and "Tacet", when its
  `tacet` key is `auto`; the staff size comes from another part. A part that the map names by a typing mistake
  gets that page too: check the part list. A part with a staff in the source that is idle in every system
  (every staff of it holds only rests, no notehead read) gets that page too (1.1.0); before, it had no file.
  With `tacet: off` such a part has no file ("only rests on these pages").

## Cues

- A cue is whole bars of one voice, with its own clef and key at a small size (0.6 of the staff by
  default). It is never drawn in the staff, only above it, and above the top staff of a group. There is no
  transposition and no note reading: the cue is an image of the source. A voice with several staves is not
  taken.
- The bars under a cue are shown as one multi-bar rest, also when they were printed bar by bar.
- The bars of the part under a cue, before its anchor, must be rests. Where a faint scan does not allow the
  program to read that, the cue is placed on your word and the build warns: look at the part before you
  print it. After the anchor the cue runs over the bars as they are; only the anchor barline meets one of
  the part, unless `fit` stretches the cue (the notes of the cue are then squashed or stretched). `sync=N` lines up one note of the cue with the
  first note of the part; it counts notes with a stem only (a whole note is not found) and reads the top
  staff of a group. `align=N` does the same without stretching: the cue moves sideways as it is, so its
  barline no longer meets the barline of the part; it cannot move left of the start of the staff.
- A bar that a system break cuts keeps its number on both systems; a cue reads the half that stands like the bar of the part (first or last of its line); a bar in the middle of a line of the part is read where it first stands.
- A system with more bar numbers than barlines (a false barline next to the clef, found by `partitor bars`) has no
  bar numbers in the part, and a cue from it is left out; the build names the system. Settle its barlines first.
- No separate proof for cues: build the part (the set before is kept in `parts.prev`) and look at it.
  The size is a factor of the staff: check the print of the large-print copy and of the small one.
- An upbeat before the entry is not cropped (whole bars only). The table of long rests does not name the
  voice that sounds next.

## Platform

- Tested: Ubuntu 26.04 LTS (CPython 3.14, x86-64) with systemd. This is the
  supported platform.
- Python 3.12 (Ubuntu 24.04): the pinned packages have binary wheels, and the
  test suite passes on CPython 3.12.3. Not checked: the golden renders on 3.12,
  and the installer on a real 24.04 host. CI runs the tests on 24.04 with
  Python 3.12 and 3.13.
- Windows: best effort, not supported. A console build with an installer, with no sandbox
  (`platforms/windows/README.md`).
- macOS, WSL2 without systemd: the wrapper needs `systemd-run`, so it does not run there. On macOS
  you can run the engine directly, without the sandbox (steps in the operator guide; best effort,
  not supported; the CI tests run on macOS and a failure there does not block a release).
- Web browser (<https://app.partitor.ca/>): supported. It analyses one page after
  another, or two at once on a computer with 8 GB of memory and 8 processor threads or more in Chrome and Edge. On a small server, one page after another took 1.6 times the time of Linux with one job, two at once took about the same time as Linux with one job, and Linux with 4 jobs was the fastest (`docs/BROWSER-INTERNALS.md`; the speed depends on the processor; a browser without WebAssembly SIMD runs the code without kernels and takes several times as long), its OCR and some library versions differ from Linux, and the browser can clear
  its library (`platforms/browser/README.md`).
- Web browser, **See the parts**: a part with no saved marks (built on Linux, or before 1.0.0-rc.5) is drawn again from
  the saved systems of the item when it is opened. If the item has no saved systems, its pages show without marks.

Performance: a long score takes minutes to analyse (a scan of 12 pages took 44 s with one job and
21 s with 4 jobs on a small server, 1.8.1); a build of one piece can take minutes. `detect` and `build` analyse
the pages in parallel workers (`PARTITOR_JOBS`, `--jobs`; `--jobs 1` = one
process). The build runs at low priority. The optional Rust kernels make the analysis of scans faster
(9 % less time with one job and 25 % with 4 jobs on a small server, `platforms/linux/README.md`).
