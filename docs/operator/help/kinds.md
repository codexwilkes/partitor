---
# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Nathan Wilkes
title: The problem list
eyebrow: What partitor is not sure of
kind: problem
---

<!-- One entry per problem kind (DESIGN.md §12.7). The heading is what the user sees. The ids never change: the engine sends them. -->

## A staff of a system has no part. {#system.parts}

asked: staff has no part; which part plays this staff; red frame on proof; unknown staff; part not in the part list
screens: parts.staff_numbers

why: partitor could not tell from the staff names, the clefs or the systems around it which part plays on that staff. Or the system names a part that is not in the part list (an older answer): the build would lose the music of that staff, so it stops.

check: The system on the proof, framed in red.

do.cli: Press `p`, Enter at the names, then give the part of each staff of that system. `0` leaves a staff out; `n` makes a new part.

do.web: Choose Give the part of each staff in the card of the problem, then give the part of each staff in the form “Which parts are these?”. For a staff whose part is not in the list, pick New part… in its list.

## The barlines give another bar number than the number printed in the score. {#bars.count}

asked: bar numbers do not match; part has more bars than the score; printed number differs; bar count wrong
screens: bars.menu, bars.remove_barline, bars.add_barline, bars.keep_printed

why: A barline was read where the score has none (a stem, a letter), or a barline was not read.

check: The barlines before that system on the proof. Orange barlines have no stroke between the staves.

do.cli: Press `b`. `d N:I` removes a false barline after bar I of system N. `a N:I` adds a missing one. `k N` keeps the printed number when the score is correct as it is. A question about it without a default (`[y/n]`) means the count proves neither answer: look at the proof, then type `y` or `n`.

do.web: Choose Bar numbers. On the proof, tap a false barline to remove it, or tap inside a bar to split it where a barline is missing. Choose Keep the printed numbers when the score is correct as it is. A question without a coloured answer means the count proves neither: look at the proof, then choose Yes or No.

## The printed numbers were kept, but barlines before them may be false (or the parts print some bar numbers twice). {#bars.kept}

asked: kept the printed number; false barline still counted; bars wrong after keep
screens: bars.menu, bars.keep_printed

why: Keeping a printed number does not remove a false barline: the bars before it are still counted wrong in the parts. Where the barlines count more bars than the printed number, the parts show those bar numbers twice, also when no barline before it is orange.

check: Each orange barline before that system on the proof. With no orange barline: every barline of the systems before it. If the score gives two bars one number on purpose (a first and a second ending), nothing is wrong.

do.cli: Press `b`. Remove a false barline with `d N:I`. Confirm a real one with `r N:I`.

do.web: Choose Bar numbers. On the proof, tap a false barline to remove it. A barline with an orange ? has a Check button: Yes, it is real, or No, remove it.

## A barline has no stroke between the staves. {#bars.doubtful}

asked: orange barline; barline not sure; stem read as barline; false barline
screens: bars.menu, bars.remove_barline

why: It may be a stem or a letter that partitor read as a barline.

check: The orange barline on the proof.

do.cli: Press `b`. Remove it with `d N:I`. Confirm a real barline with `r N:I`.

do.web: Choose Remove the barline, or It is a real barline, in the card of the problem. The orange ? on the proof marks the barline.

## A staff has another clef than the usual clef of its part. {#clef.odd}

asked: wrong clef; clef change; different clef in one system; the clef is right
screens: ambitus.part, ambitus.value, ambitus.check

why: The score changes the clef there, or partitor read the clef wrong.

check: The clef of that staff in the score.

do.cli: If the score changes the clef there, nothing is wrong: in `k`, pick the part and type `clef G2` (the clef that was read). The problem goes for every system where the part has that clef. If not, check the ambitus of the part with `k`.

do.web: If the score changes the clef there, nothing is wrong: choose The clef is correct. The problem goes for every system where the part has that clef. If not, check the range in Ambitus (lowest and highest note).

## The lowest or the highest note of a part may be a misread note. {#ambitus.doubt}

asked: wrong range; lowest note wrong; highest note wrong; green ring on proof; not a note; ambitus
screens: ambitus.part, ambitus.value, ambitus.check

why: The note is far from the other notes of the part, or it was seen only once.

check: The notes that the proof rings in green with a number (1, 2). A ring can be on a sign that is not a note: a rest, a letter or a dot.

do.cli: Press `k` and the part, then Enter: partitor shows the notes in doubt with their numbers. Type `x1` if note 1 is not a note: the next note takes its place. Type `u1` to take it back. Press Enter when the lowest (or highest) note is right: if note 1 is seen once, far beyond the next note, and that note recurs, Enter takes note 1 as not a note and the question says so (`u1` takes it back; to keep it, type the range). Or type the range (`F3-A4`), or `off` for none.

do.web: In the problem, choose Look at the notes. The form shows each note in doubt in a picture of its bar. Choose ✕ Not a note under a picture that shows no note: the next note takes its place. Choose Undo to take it back. Then choose Use (the range), Type a range…, or No ambitus. When Use would take the first picture as not a note, the form says so; choose Type a range… to keep it.

## The notes on ledger lines are not read in this piece: the lowest and highest notes may be wrong. {#ambitus.unread}

asked: notes on ledger lines; high notes missing; low notes missing; range too small; lowest note wrong; highest note wrong; ambitus
screens: ambitus.unread, ambitus.part, ambitus.value

why: partitor found many noteheads above or below the staff that it could not read as notes on ledger lines. The lowest and highest notes it read can then be too near the middle of the staff.

check: The notes above and below the staff, in the score.

do.cli: Press `k`. Type `k` to type the range of each part, `keep` to use the ranges as read, or `off` for no range in this piece. Enter asks again later.

do.web: Choose Type the ranges and give the range of each part, Use the ranges as read, or No ambitus. Later asks again at the next build.

## A page turn of a part comes while the part plays. {#turn.playing}

asked: page turn while playing; bad page turn; turn in the middle of a phrase; no rest at the page end
screens: layout.paper, layout.pages, pages.move, plan.option

why: The part has no rest where its page ends.

check: The page turns of the part.

do.cli: Press `f` and the part (`f Canto`) to compare paper, staff size and fold-outs; then give the number of the option to set. Or press `m` to move a system to the next page.

do.web: Choose Fix page turns: each option of the part shows its paper, staff size, pages and turns; choose Use this option. Or choose Move page turns, then Move the last systems to the next page. Then choose Build the parts.

## A movement of a part prints Tacet. {#part.tacet}

asked: tacet; the part does not play in a movement; Tacet instead of rests; a page of Tacet
screens: item.set

why: Every bar of the part in that movement is a rest, so the part prints the word Tacet with the title of the movement, not the systems of rests.

check: That the part really does not play there.

do.cli: If the part plays, type `Part:tacet=off` in `s` (for example `Canto:tacet=off`) and build again. If it does not, leave it.

do.web: If the part plays, choose Keep the rests, then choose Build the parts. If it does not, leave it.

## A part has no name. {#parts.name}

asked: part has no name; Staff 2; name the part; file name of the part
screens: parts.names

why: The score prints no name for that staff, or partitor could not read it.

check: The name in the score.

do.cli: Press `p` and give the name. The name is printed on the part and in its file name.

do.web: Choose Part names, give the name, then Save names.
