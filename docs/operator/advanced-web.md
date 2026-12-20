---
# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Nathan Wilkes
page_title: partitor Advanced (web app)
title: Advanced
lede: >-
  Features you may need after the first parts, in the web app. The first-time flow is in the
  [guide](guide-web.md). The terminal keys and commands are on the [Terminal page](advanced.md).
---

## Find a piece {#find eyebrow="Your pieces"}

With two pieces or more, the field **Find a piece** shows above the cards. A piece shows when each word you type is in its id, folder name, composer, title, subtitle or a part. Empty the field to show all pieces. The card shows the status of the piece. **Continue** opens it.

## Analysis {#analysis eyebrow="Systems"}

| Need | Do |
|---|---|
| A PDF holds several pieces | at the question of the pages of a new score, choose **Find the pieces of this PDF**, then the piece |
| Two systems are one (for example 4 staves above 13, on a page of 17) | **Join with the system below** in the form of the system |
| Join a system that partitor does not ask about | **Part names**, **Systems**, **Give the parts of this system again**, then **Join with the system below** |
| Take a join back | **Part names**, **Systems**, **Joined systems**, **Take back the join**. It asks, then analyses again. Changes that you made after the latest join are replaced. After an older join, your names and settings stay as they are now |
| Two systems were taken as one | **Part names**, **Systems**, **Split this system…** at the system, then the place below a staff. It asks, then analyses again. Your names stay each on its staff |
| Take a split back | **Part names**, **Systems**, **Split systems**, **Take back the split** |
| Drop a system (a title, the end of another piece) | **Leave the whole system out** in the form of the system. It asks first |
| Take a drop back | **Part names**, **Systems**: at the system marked “(left out)”, **Give the parts of this system again** |
| A scan starts with the end of another piece | partitor asks whether to drop the systems above the title. Check the proof first, then choose **Yes** or **No** |
| Analyse the score again | **All commands**, **Analyse the score again**. It asks first |

A dropped system counts no bars. The proof marks it “dropped”. Every later analysis keeps it. A failed analysis leaves a proof, with the problem in red.

## Bar numbers {#bars eyebrow="Bar numbers"}

Choose the step **Bar numbers**. A system is named as on the proof, for example `p8.s2`. Where barlines are in doubt, the form is **Validate the barlines**.

| Need | Do |
|---|---|
| Delete a false barline | tap it on the proof, or **Combine** under **Combine two bars** |
| Add a missed barline | tap inside the bar on the proof, or **Split** under **Split a bar** |
| Take back a change that is not saved | **Undo** under **Changes not saved** |
| A doubtful barline (orange `?` on the proof) | tap it, then **Yes, it is real** or **No, remove it** |
| Ask a confirmed barline again | **Confirmed barlines**, **Ask again** |
| Keep the number that the source prints | **Keep the printed numbers** |
| A short first bar | **Pickup** or **Incipit** under **First bar of a movement** |
| Set the first bar of a system | **Set the number** under **Number of a system** |
| Rehearsal letters | give the bars, then **Set the letters** |
| Tempo marks | give the bar and the text, then **Add the mark**; **Remove** takes a mark out |
| A bar after a repeat completes the bar before it | **Count as one bar** |
| See the changes on the proof | **Show changes on the proof** |
| Save or leave | **Save changes**, **Done** or **Discard changes** |

The proof shows barline ticks, bar numbers (magenta), rehearsal letters (in a box) and tempo marks with their bar (`tempo: Allegro (bar 16)`), and beside each system how many bars partitor counts in it (under its top staff). A number is red where the count and the source disagree: `78 (printed 75)` where the source prints another number at that bar, `5 (after 6)` where a system does not follow the number the system before it ended with. A red number usually means a false barline: look at the ticks of that system and delete the barline.

A tick is orange and its number has a `?` where the barline has no stroke through the gaps between the staves: a note stem, a time-signature digit or the edge of a clef that stands at one place on several staves looks the same. Most orange ticks are real barlines, but a false one is nearly always orange. When no barline of the score has such a stroke, none is orange.

The header of each proof page says what the marks mean. Page 1 lists the range of each part. **Draw the proof again**, under **More** on the card of the piece, draws it from the saved file.

The fold **For experts: the bar commands as text** takes the terminal bar commands: see [the list](advanced.md#bars).

## Groups {#groups eyebrow="Groups"}

A group prints several parts together as a small score. Choose the step **Groups**.

| Need | Do |
|---|---|
| Make a group | give a name, tick its parts, then **Make the group** |
| Change a group | **Change**, edit the name or the ticks, then **Make the group** |
| Delete a group | **Delete** |
| See the page turns of a group first | tick the parts, then **Try as a group**. Nothing is saved. **Keep this group** makes it |

The group is one more PDF. Staves of other parts leave no gap. Each staff has a label. To fit more systems on a page: **All commands**, **Settings**, choose the group at **Settings for**, then set `group_gap` (staff spaces between the staves of a group, also of a part on two staves).

## Cues {#cues eyebrow="All commands"}

A cue is a small staff of another voice above a rest, or a word. Nothing is added unless you ask.

1. Choose **All commands**, then **Cues: another voice above a rest**.
2. Choose the part that gets the cue. The form **Cues of** the part shows its **Long rests**.
3. Under **Add a cue**, choose **Cue from the part**, give the bars, then **Add the cue**. **Cue in these bars** at a long rest fills the bars.

**Remove** takes a cue away. For a word, choose **a word (such as Tutti)** in the list. To give other parts the same cue, tick them under **Also for these parts**.

| Option | Does |
|---|---|
| **no clef** | no clef at the start |
| **no name** | no name above |
| **another name** | your own label |
| size, under **More options** | size, 0.3 to 1. Default 0.6; 1 when the cue is fitted or synchronised |
| anchor bar, under **More options** | the bar where the cue barline meets the part barline |
| **fit to the bars** | stretches the cue bars after the anchor to the bars of the part (`fit`) |
| **note over the part's first note** | that stemmed note of the cue bar is put over the first note of the part in that bar (`sync`). Implies `fit` |
| note to move without fit, under **More options** | the whole cue moves sideways so that this stemmed note stands over the first note of the part (`align`). No stretch. Not with `fit` or `sync` |

The cue stands above the staff (above the top staff of a group). The bars under it become one multi-bar rest, as wide as the cue.

- A cue may run over a bar where the part plays, for example bars 24 to 25 when the part enters in bar 25.
- The cue barline meets the part barline where the part starts, or at the anchor bar. The last cue barline stands where it falls.
- The bars before the anchor must be rests.
- `fit` draws the cue at full size unless you give a size. At 0.6 the stretch is about 1.7 times. 0.8 is a compromise. Use `fit` per cue.
- `sync` counts stemmed notes from the left barline of the cue bar. Rests and whole notes are not counted. A chord is one note. The bar is stretched in two pieces, before and after that note. If the note is not found, the build says so and fits the bar without it.
- `align` keeps the size and the spacing of the cue (0.6 unless you give a size). The cue barline then does not meet the part barline. It counts notes as `sync` does; the clef, sharps, flats and naturals, and rehearsal letters are not notes. The bar is the first bar where the part plays. The cue does not move left of the clef room at the start of the staff, nor past the end of the system. If it cannot, or the note is not found, the build says so and leaves the cue where it falls.
- Build the part and look at it. partitor warns when it cannot confirm that the part rests in a bar, or when the cue stands above ink.

## Ambitus {#ambitus eyebrow="Ambitus"}

Choose **All commands**, then **Ambitus (lowest and highest note)**. Each part has its range (`F3-A4`) and a list that says how it is set.

| Choose | Does |
|---|---|
| type a range, then **Set** | prints your range |
| **by hand** | the range in the field |
| **from the notes** | reads the range again from the notes |
| **from the notes, also for a continuo part** | the same for a continuo part, which has none otherwise |
| **no ambitus** | prints none |
| **Use** and the range | takes the suggested range without the doubtful note |

At the end of the analysis, partitor asks about a doubtful lowest or highest note. It shows each note in a picture of its bar. **✕ Not a note** drops a false one, and the next note takes its place. **Undo** takes that back.

A new piece prints the ranges read from the notes. A piece made by 0.61.0 to 1.0.0-rc.2 keeps them off: choose **Settings** and set `ambitus` to `auto`. A range you type always prints.

Where the score changes the clef of a part (a voice part of a choir section, for example), the problem list says so. **The clef is correct** takes that problem away for the part. Nothing is built again.

## Paper and print {#paper eyebrow="All commands"}

| Need | Do |
|---|---|
| Paper (Letter, A4, Ledger) and number of pages, of all parts or one | **Paper and pages** |
| A larger or smaller staff | **Larger staff** or **Smaller staff** |
| Crop marks on the large-print copy | **Settings**, `cutline` (`off`: none) |
| Space between systems | **Settings**, `gap` |
| Space between the staves of a group | **Settings**, `group_gap` |
| The staff names of a group on the first system of each movement only | **Settings**, `group_labels` (`first`; `all`: every system; `none`: no names) |
| A part with no rest to turn in | **Fix page turns**, then **Lay the pages side by side**, or **Settings**, `strip` (`on`) |
| A part prints Tacet where it should print the rests | **Settings**, `tacet` (`off`), or **Keep the rests** on the problem |
| A part name or a title is read wrongly in German, Latin, Italian or French | **Settings**, `ocr_languages` (tick the languages; the pages are analysed again) |
| A page header prints in the parts, or a movement title is missing | **Settings**, `page_header_sp` (2-20 staff spaces above the top staff; else 6) |

Ledger paper: 17×11 in, landscape, staff up to 8 mm (Letter: 3.6–3.8 mm on long systems). Systems are 2.2 times as wide, so there are about twice as many pages. There is no large-print copy. Print double-sided, flip on the short edge. Two-page spreads are wide: check your stand.

Re-flow was removed in 0.39.0: the build ignores a `reflow=on` in an old zip and says so.

## Page turns {#turns eyebrow="Page turns"}

A page turn falls only beside a multi-bar rest. A turn while playing is a warning, with page and bar.

| Need | Do |
|---|---|
| Best paper and staff size for a part | **Fix page turns** in **Your parts**, or **Fit: paper, staff size, page turns** under **All commands** |
| Take an option | the form **Page turns of** the part shows the options. **Use this option**, or **Keep it as it is**. **Show every option** shows the others |
| Try a group the piece does not have | **Try as a group** in the step **Groups**. Nothing is saved |
| Pages of a built part, with the turn after each | **All commands**, **Move page turns**, then the part. The form is **Pages of** the part. A title page has no printed number, so a PDF viewer shows each page one higher |
| Move systems to another page | **Move the last systems to the next page**, or **Bring the first systems of the next page up** |
| Remove the manual breaks and pins of a part | **Clear the manual page breaks** |
| New page breaks, no new analysis | **Page turns where the part rests** (one part or all), or **Page turns where the part rests, some parts…** (needs one build with 0.39.0 or later) |
| Break a page by hand | **Settings**, choose the part, set `breaks` (bar numbers, for example `45,60`), then **Page turns where the part rests** |

## Build some parts {#rebuild eyebrow="Build"}

| Need | Do |
|---|---|
| Build every part | **Build the parts** |
| Build only some parts or groups | **All commands**, **Build some parts…**, tick them, then **Build these parts** |
| A changed setting | **Save settings**, then **Build the parts** |

If a name would change (title, composer, part number), partitor builds all parts and says why.

## The problem list {#check eyebrow="Problems"}

The open problems show at the top of the piece, one at a time, worst first: **Must be fixed** (the parts are wrong until you answer), **May make the parts wrong**, **Look at it once**. Each card says **Why** and **Check**, and has buttons that fix it. **Later** puts a problem aside. **Next problem** shows the next one. After a fix, **Undo** takes it back.

| You see | Do |
|---|---|
| A staff of a system has no part. | **Give the part of each staff**. For a staff whose part is not in the list, choose **New part…**. |
| The barlines give another bar number than the number printed in the score. | **Remove the barline** of the card, or **Find the false barline on the proof and remove it**. **Keep the printed numbers as they are** when the score is correct. |
| The printed numbers were kept, but barlines before them may be false (or the parts print some bar numbers twice). | **Bar numbers**: tap a false barline to remove it. |
| A barline has no stroke between the staves. | **Remove the barline**, or **It is a real barline**. |
| A staff has another clef than the usual clef of its part. | If the score changes the clef there, choose **The clef is correct**. If not, check the range with **Ambitus (lowest and highest note)**. |
| The lowest or the highest note of a part may be a misread note. | **Look at the notes**, then **✕ Not a note** under a picture that shows no note. |
| The notes on ledger lines are not read in this piece: the lowest and highest notes may be wrong. | **Type the ranges**, **Use the ranges as read** or **Keep no ambitus**. |
| A page turn of a part comes while the part plays. | **Fix page turns**, or **Move page turns**. Then **Build the parts**. |
| A part has no name. | **Give the part a name**, then **Save names**. |

## Help at a question {#ask-help eyebrow="Help"}

**Help for this screen** is under each question. It shows the help for that question and has a search field: type some words, for example `page turn while playing`. It changes no answer.

## Take an answer back {#answers-back eyebrow="Help"}

While a new score asks its questions (title, composer, part names, and so on), **Back** under the question takes the last answer back: the score is as it was before that answer, and the question is asked again. The first question has nothing to take back, so **Back** is not shown there. After a reload the answers given are kept; **Back** works on them too.

## Take a choice back {#history eyebrow="History"}

Every saved choice (names, groups, bar numbers, settings, the parts of a system) is kept in the history of the piece.

| Need | Do |
|---|---|
| Take back the last change | **All commands**, **Take back the last change**. It asks first |
| See the saved choices | **History of changes** on the screen of the piece, then **Show all changes** |
| Take back an older change | **Take back** on its entry. It asks first. An analysis cannot be taken back, and neither can a join or a split of systems: use **Take back the join** or **Take back the split** (Part names, Systems) |

## Steps and commands {#commands eyebrow="The piece"}

After a build, **See the parts** (under **Your parts**) shows the part files one page at a time, with the page turns, the rests of several bars and the cues marked. The marks come from the build. A piece built on Linux (or saved without marks) is drawn again once when you open its parts, so that the marks show; this takes a few seconds.

The **Steps** at the top of the piece are **Score**, **Parts**, **Systems**, **Bars**, **Layout**, **Build** and **Check the parts**. A step with open problems shows the first of them. A step without one opens its form, and **Check the parts** opens the built parts. **All commands** holds the rest:

| Command | Does |
|---|---|
| **Title and composer** | title, subtitle, composer |
| **Part names** | names, extract, joins; the systems again |
| **Bar numbers** | bar numbers, rehearsal letters and tempo marks |
| **Groups** | group scores |
| **Ambitus (lowest and highest note)** | the range of each part |
| **Short names of group staves** | short names of staves in a group score |
| **Paper and pages** | paper, then number of pages |
| **Larger staff**, **Smaller staff** | staff size |
| **Settings** | every setting, for all parts or one part |
| **Cues: another voice above a rest** | cues |
| **Fit: paper, staff size, page turns** | compare paper and staff sizes |
| **Move page turns** | the pages of a built part |
| **Page turns where the part rests** | new page breaks |
| **Analyse the score again** | analyses the PDF again |
| **Review the settings** | status, parts, settings and what is not built |
| **Take back the last change** | undoes the last change |
| **Build some parts…** | builds the parts you tick |

**Build the parts** and **Back to your pieces** stay in view.
