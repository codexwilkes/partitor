---
# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Nathan Wilkes
page_title: partitor Advanced
title: Advanced
lede: >-
  Features you may need after the first parts. The first-time flow is in the
  [guide](guide.md).
---

## Find a piece {#find eyebrow="Menu"}

| Type | Does |
|---|---|
| number | opens the piece. The number is the serial of its id: 12 is 2026-10-0012 |
| `/Bach` | shows only matching pieces: each word is in the id, folder name, composer, title, subtitle or a part |
| `/` | shows all pieces again |
| <kbd>n</kbd> | starts a new piece from a PDF of the inbox (`n new from inbox (N waiting)`) |
| <kbd>q</kbd> | quits |
| <kbd>+</kbd> / <kbd>-</kbd> | next / previous page of the list |
| <kbd>A</kbd>–<kbd>E</kbd> | the five pieces changed last (with many pieces) |

`*` marks a piece with work pending.

## Analysis {#analysis eyebrow="Commands"}

| Need | Command |
|---|---|
| Analyse every item, with no questions | `partitor analyse --all` |
| A PDF holds several pieces | `partitor pieces PDF` lists them, or `pieces` at the question of the pages of `new` (then give the range) |
| Two systems are one (for example 4 staves above 13, on a page of 17) | <kbd>j</kbd> in the choices, or `partitor analyse ID --join p5:4` (no system ends after staff 4 of source page 5) |
| Take a join back | `partitor analyse ID --unjoin p5:4`, or `unjoin p5:4` in the part names (menu <kbd>p</kbd>: it asks, then analyses again). After the latest join, your part names, groups, skipped parts, cues and ambitus from before it come back; what you changed since is replaced. After an older join, your names and settings stay as they are now, each on its staff |
| Two systems were taken as one (the reverse of a join) | `partitor analyse ID --split p5:4` (a system ends after staff 4 of source page 5), or `split p5:4` in the part names (menu <kbd>p</kbd>: it asks, then analyses again). Your part names stay each on its staff |
| Take a split back | `partitor analyse ID --unsplit p5:4`, or `unsplit p5:4` in the part names |
| Drop a system (a title, the end of another piece) | <kbd>d</kbd> in the choices, or `partitor analyse ID --drop p1.s1` |
| Take a drop back | `partitor analyse ID --undrop p1.s1` |
| A scan starts with the end of another piece | The choices ask whether to drop the systems above the title (default: no). Check the proof first. `partitor analyse ID --yes` asks nothing and prints the `--drop` command |

A dropped system counts no bars. The proof marks it “dropped”. Every later analysis keeps it. A failed analysis leaves a proof, with the problem in red.

## Bar numbers {#bars eyebrow="Menu key b"}

A system is its number in the list of the menu, or its name on the proof: `b p8.s2` and `d p8.s2:3` work. `22:1` is bar 1 of system 22.

| Type | Does |
|---|---|
| `p 1` | pickup on or off |
| `i 1` | incipit on or off |
| `s 22:1` | bar 1 of system 22 completes the bar before it (a bar split over a system break keeps one number) |
| `f 3=16` | system 3 starts at bar 16 |
| `a 4:1 40` | add a missed barline in bar 1 of system 4, at 40 % of its width. Without a number: 50 % |
| `d 4:1` | delete a false barline: the one after bar 1 |
| `r 4:1` | the doubtful barline after bar 1 (orange `?` on the proof) is real: the `?` goes away. Type it again to make it doubtful again |
| `u 4` | undo the last `a` or `d` of system 4 |
| `k 4` | keep the number that the source prints at system 4. It adds no barline |
| `b 4` | list the bars of system 4 |
| `m 95` | rehearsal mark at bar 95, on or off |
| `t 16 Allegro` | tempo mark at bar 16, in every part (also `t N:I TEXT`) |
| `t 16` | remove the tempo mark at bar 16 |
| `m 95 110 120` | several marks |
| `m 22:1` | mark at bar 1 of system 22. Letters follow in bar order |
| `?` | help, with an example |
| <kbd>v</kbd> | draw the proof with the edits. Open it, then press <kbd>Enter</kbd> to save |

The proof shows barline ticks, bar numbers (magenta), rehearsal letters (in a box) and tempo marks with their bar (`tempo: Allegro (bar 16)`), and beside each system how many bars partitor counts in it (under its top staff). A number is red where the count and the source disagree: `78 (printed 75)` where the source prints another number at that bar, `5 (after 6)` where a system does not follow the number the system before it ended with. A red number usually means a false barline: look at the ticks of that system and delete the barline with `d`.

A tick is orange and its number has a `?` where the barline has no stroke through the gaps between the staves: a note stem, a time-signature digit or the edge of a clef that stands at one place on several staves looks the same. Most orange ticks are real barlines, but a false one is nearly always orange. When no barline of the score has such a stroke, none is orange.

The header of each proof page says what the marks mean, for example `source page 7  ·  2 systems: choose the parts (red)  |  bar numbers in magenta (red: not as printed)  ·  orange ?: maybe no barline  ·  letter in a box: rehearsal letter`; for a score without such strokes, `no barline is marked: none has a stroke`. Page 1 lists the range of each part (`range: Canto C4-F5 (by hand)  ·  …`); it lists nothing when no part prints a range. `partitor proof 12` draws it again from the saved file.

## Groups {#groups eyebrow="Menu key g"}

A group prints several parts together as a small score.

1. At “Build now?” press <kbd>n</kbd>.
2. In the item menu press <kbd>g</kbd>.
3. Type `Trombones=2,4,5,6` (part numbers).

`Trombones=` deletes the group. The group is one more PDF. Staves of other parts leave no gap. Each staff has a label. To fit more systems on a page: `Trombones:group_gap=5` (staff spaces between the staves of a group, also of a part on two staves).

## Cues {#cues eyebrow="Menu key u"}

A cue is a small staff of another voice above a rest, or a word. Nothing is added unless you ask.

1. Press <kbd>u</kbd> (`u Trombones` for one part or group).
2. Pick the part that gets the cue. The table shows its long rests.
3. Type an entry, for example `3=97-98`.

| Entry | Result |
|---|---|
| `3=97-98` | the music of part 3 (number or name), bars 97 to 98, from the same bars of the source. One bar: `3=97` |
| `"Canto"=97` | the word, at bar 97 |
| `d 2` | takes cue 2 away |

Cues kept under a part or group name that no longer exists are dropped when you open the cue menu, with a message.

Options after the bars:

| Option | Does |
|---|---|
| `noclef` | no clef at the start |
| `nolabel` | no name above |
| `label=Text` | your own label |
| `size=0.5` | size, 0.3 to 1. Default 0.6; 1 when `fit` or `sync` is set |
| `anchor=25` | the bar where the cue barline meets the part barline |
| `fit` | stretches the cue bars after the anchor to the bars of the part |
| `sync=3` | the 3rd stemmed note of the cue bar is put over the first note of the part in that bar. Implies `fit` |
| `align=3` | the whole cue moves sideways so that its 3rd stemmed note stands over the first note of the part in that bar. No stretch. Not with `fit` or `sync` |

The cue stands above the staff (above the top staff of a group). The bars under it become one multi-bar rest, as wide as the cue.

- A cue may run over a bar where the part plays: `Canto=24-25` when the part enters in bar 25.
- The cue barline meets the part barline where the part starts, or at the `anchor` bar. The last cue barline stands where it falls.
- The bars before the anchor must be rests.
- `fit` draws the cue at full size unless you type `size=`. At 0.6 the stretch is about 1.7 times. `size=0.8` is a compromise. Use `fit` per cue.
- `sync` counts stemmed notes from the left barline of the cue bar. Rests and whole notes are not counted. A chord is one note. The bar is stretched in two pieces, before and after that note. If the note is not found, the build says so and fits the bar without it.
- `align` keeps the size and the spacing of the cue (0.6 unless you type `size=`). The cue barline then does not meet the part barline. It counts notes as `sync` does; the clef, sharps, flats and naturals, and rehearsal letters are not notes. The bar is the first bar where the part plays. The cue does not move left of the clef room at the start of the staff, nor past the end of the system. If it cannot, or the note is not found, the build says so and leaves the cue where it falls.
- Build the part (<kbd>r</kbd>) and look at it. partitor warns when it cannot confirm that the part rests in a bar, or when the cue stands above ink.

Command-line forms:

| Command | Does |
|---|---|
| `partitor cues ID [PART]` | the same as <kbd>u</kbd>: shows the long rests of one part or group, then asks for entries (interactive) |
| `partitor cue ID ENTRY... --parts LIST` | the same entries for several parts or groups, by name or number, comma separated. Saved, not built. Put options after the bars in one quoted line: `partitor cue ID "3=97-98 fit sync=3" --parts Tenore,5` |

## Ambitus {#ambitus eyebrow="Menu key k"}

Pick a part. Type its range (`F3-A4`), `auto`, `off` or `on`. <kbd>Enter</kbd> keeps the value. Or use <kbd>s</kbd>: `Alto Trombone:ambitus=F3-A4`.

- `auto` reads the range again from the notes. `off` prints none.
- A doubtful value is marked `?` and asked at the end of the analysis, with a suggested range without the doubtful note. <kbd>Enter</kbd> takes it. <kbd>k</kbd> keeps the value as read.
- `show` and <kbd>k</kbd> give the bars of the extreme notes.
- Continuo parts have none unless `=on`.
- A new piece prints the ranges read from the notes. A piece made by 0.61.0 to 1.0.0-rc.2 keeps them off: `partitor set ID ambitus=auto` (menu <kbd>s</kbd>: `ambitus=auto`) prints them. `ambitus=off` turns them off. A range you type, or `on`, always prints.

`clef G2` says that the clef G2 is right for that part, where the score changes the clef (a voice part of a choir section, for example). The problem "another clef than the usual clef" then goes for every system where that part has G2. Type the same answer again to take it back. Nothing is built again: the parts do not change.

## Paper and print {#paper eyebrow="Settings"}

| Setting | Does |
|---|---|
| <kbd>l</kbd> or `paper=a4` | paper: Letter, A4, Ledger |
| `cutline=marks` | short crop marks on the large-print copy (`off`: none) |
| `gap=7` | space between systems |
| `Trombones:group_gap=5` | staff spaces between the staves of a group |
| `Trombones:group_labels=first` | the staff names of a group on the first system of each movement only (`all`: on every system; `none`: no names) |
| `Canto:strip=on` | a long strip: no page turns, the pages are taped side by side (the page turn options offer it when no turn falls in a rest) |
| `Canto:tacet=off` | keep the systems of rests in a movement where the part does not play (`auto`: print the word Tacet there) |
| `ocr_languages=eng,deu` | the languages of the text that the analysis reads (eng, deu, lat, ita, fra; else the library's, else eng); the pages are analysed again; without an id (`partitor set ocr_languages=eng,lat`) it is the default of every piece |
| `page_header_sp=4` | text above the top staff farther than this (2-20 spaces, else 6) is a page header, not in the parts; without a piece id (`partitor set page_header_sp=4`) it is the default of every piece analysed after it |

**Ledger** (`paper=ledger`): 17×11 in, landscape, staff up to 8 mm (Letter: 3.6–3.8 mm on long systems). Systems are 2.2 times as wide, so there are about twice as many pages. There is no large-print copy. Print double-sided, flip on the short edge. Two-page spreads are wide: check your stand.

**Re-flow** was removed in 0.39.0. Systems are never cut: for a larger staff, use Ledger. A `reflow=on` from an older version is ignored, and the build says so; `reflow=off` removes it.

## Page turns {#turns eyebrow="Menu keys f, m, x"}

A page turn falls only beside a multi-bar rest. A turn while playing is a warning, with page and bar. Full guide: `PLAN-AND-FOLDOUTS.md`.

| Need | Do |
|---|---|
| Best paper and staff size for a part | <kbd>f</kbd> `Trombones`. Read-only until you pick: `f Trombones 4`, then <kbd>r</kbd> |
| Try a group the piece does not have | <kbd>f</kbd> `--group AltTen=2,3`, or `partitor plan ID --group AltTen=Alto,Tenor`. Nothing is saved. In the browser: **Try as a group** in the Groups form |
| Pages of a built part, with the turn after each | <kbd>m</kbd> `Trombones`. The numbers are the page numbers printed on the part; a title page has none, so a PDF viewer shows each page one higher |
| Move a system to the next page | `partitor pages ID Trombones --move 26=1`. Add `--dry-run` to save nothing |
| Remove the manual breaks and pins of a part | `partitor pages ID Trombones --clear`, or `clear` at the move question of menu <kbd>m</kbd> |
| New page breaks, no new analysis | <kbd>x</kbd> `Trombones` (needs one build with this version or later) |
| Break a page by hand | <kbd>s</kbd>, `Trombones:breaks=45,60`, then <kbd>x</kbd> `Trombones` |

## Build one part {#rebuild eyebrow="Menu key r"}

| Need | Do |
|---|---|
| Build only some parts | <kbd>r</kbd> `Trombones`, or <kbd>r</kbd> `2 4`. Numbers are those in the file names |
| Same, from the command line | `partitor rebuild ID Trombones` |
| Change a setting and build at once | `partitor set ID key=value --build`. Without `--build` the change is saved, not built |

If a name would change (title, composer, part number), partitor builds all parts and says why. Every command: `COMMANDS.md`.

## The problem list {#check eyebrow="Menu key o"}

Press <kbd>o</kbd> in the item menu, or run `partitor check ID`. partitor lists what it is not sure of, worst first: **blocks** (the parts are wrong until you answer), **harm** (the parts may be wrong), **look** (look at it once). Each problem names the system, the bar or the part, and the answers that fix it. `partitor help KIND` says why a problem comes and what to check.

| Kind | You see | Do |
|---|---|---|
| `system.parts` | A staff of a system has no part. | Press `p`, Enter at the names, then give the part of each staff of that system. `0` leaves a staff out; `n` makes a new part. |
| `bars.count` | The barlines give another bar number than the number printed in the score. | Press `b`. `d N:I` removes a false barline after bar I of system N. `a N:I` adds a missing one. `k N` keeps the printed number when the score is correct as it is. A question about it without a default (`[y/n]`) means the count proves neither answer: look at the proof, then type `y` or `n`. |
| `bars.kept` | The printed numbers were kept, but barlines before them may be false (or the parts print some bar numbers twice). | Press `b`. Remove a false barline with `d N:I`. Confirm a real one with `r N:I`. |
| `bars.doubtful` | A barline has no stroke between the staves. | Press `b`. Remove it with `d N:I`. Confirm a real barline with `r N:I`. |
| `clef.odd` | A staff has another clef than the usual clef of its part. | If the score changes the clef there, nothing is wrong: in `k`, pick the part and type `clef G2` (the clef that was read). The problem goes for every system where the part has that clef. If not, check the ambitus of the part with `k`. |
| `ambitus.doubt` | The lowest or the highest note of a part may be a misread note. | Press `k` and the part, then Enter: partitor shows the notes in doubt with their numbers. Type `x1` if note 1 is not a note: the next note takes its place. Type `u1` to take it back. Press Enter when the lowest (or highest) note is right: if note 1 is seen once, far beyond the next note, and that note recurs, Enter takes note 1 as not a note and the question says so (`u1` takes it back; to keep it, type the range). Or type the range (`F3-A4`), or `off` for none. |
| `ambitus.unread` | The notes on ledger lines are not read in this piece: the lowest and highest notes may be wrong. | Press `k`. Type `k` to type the range of each part, `keep` to use the ranges as read, or `off` for no range in this piece. Enter asks again later. |
| `turn.playing` | A page turn of a part comes while the part plays. | Press `f` and the part (`f Canto`) to compare paper, staff size and fold-outs; then give the number of the option to set. Or press `m` to move a system to the next page. |
| `part.tacet` | A movement of a part prints Tacet. | If the part plays, type `Part:tacet=off` in `s` (for example `Canto:tacet=off`) and build again. If it does not, leave it. |
| `parts.name` | A part has no name. | Press `p` and give the name. The name is printed on the part and in its file name. |

## Help at a question {#ask-help eyebrow="Command line"}

Type `?` as the answer to any question: partitor prints the help for that question, then asks it again. Type `?` and some words to search the help, for example `? page turn while playing`. The answer `?` is not saved. In the bar menu, `?` also prints the notes of the menu. The web version shows the same help under **Help for this screen**.

## Take an answer back {#answers-back eyebrow="Command line"}

While a new score asks its questions (title, composer, part names, and so on), type `<` as the answer to take the last answer back: partitor says so, puts the score back as it was before that answer, and asks the question again. The first question has nothing to take back. In the browser: **Back**, under the question. After a Ctrl-C or a reload the answers given are kept; Back works on them too.

## Take a choice back {#history eyebrow="Command line"}

Every saved choice (names, groups, bar numbers, settings, the parts of a system) is kept in the history of the piece.

| Need | Do |
|---|---|
| See the saved choices | `partitor history ID` |
| Put back the values from before entry 14 | `partitor history ID --back 14`. Saved, not built. If the same choice changed again later, partitor names that entry: take it back first. A join or a split of systems is not taken back here: use `--unjoin` or `--unsplit` |

## Menu keys {#keys eyebrow="Command line"}

Some menu keys have a command-line form.

| Key | Command |
|---|---|
| <kbd>t</kbd> | `partitor meta ID`. After a change partitor offers to rename the folder to match: `partitor rename ID` |
| <kbd>p</kbd> | `partitor parts ID` |
| <kbd>b</kbd> | `partitor bars ID` |
| <kbd>a</kbd> | `partitor analyse ID` |
| <kbd>v</kbd> | `partitor show ID` |
| <kbd>o</kbd> | `partitor check ID`; more about one kind: `partitor help KIND` |
| <kbd>z</kbd> | `partitor history ID --back N` for the last change |
| <kbd>f</kbd> | `partitor plan ID Trombones` |
| <kbd>m</kbd> | `partitor pages ID Trombones` |
| <kbd>h</kbd> | short names: pick a part, type its short form or `auto` |
| <kbd>e</kbd> / <kbd>c</kbd> | `partitor expand` / `partitor contract`: one step larger or smaller (pages, then space between staves). `e Trombones`, or <kbd>e</kbd> and then a part; <kbd>Enter</kbd> = all |
| <kbd>l</kbd> | `partitor set ID paper=a4 pages=3`, or for one part `"Trombones:pages=3"`. Paper: `letter`, `a4`, `ledger`. Pages: `auto` or 1–99. Only a changed value is saved. A value for all parts does not replace the own value of a part |

## macOS {#macos eyebrow="Best effort"}

No installer, no sandbox. The tests run on macOS in CI as a best-effort job. Nobody supports it. Open only PDFs you trust. With Homebrew and a clone of the repository (`ADDRESS` is the address in step 2 of `INSTALL.md`):

```
brew install python@3.12 tesseract
git clone ADDRESS ~/partitor
cd ~/partitor
python3.12 -m venv venv
venv/bin/pip install --only-binary=:all: -r requirements.txt
mkdir -p ~/partitor-library/inbox ~/partitor-library/library
export PARTITOR_LIBRARY=~/partitor-library
venv/bin/python lib/partitor-engine
```

Run `export PARTITOR_LIBRARY=~/partitor-library` again in a new Terminal window, or put it in `~/.zshrc`. For a fixed version, run `git checkout --detach TAG` first. Copy PDFs into `~/partitor-library/inbox`.
