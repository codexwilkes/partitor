---
# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Nathan Wilkes and partitor contributors
title: The problem list
eyebrow: What partitor is not sure of
kind: problem
---

<!-- One entry per problem kind (DESIGN.md §12.7). The heading is what the user sees. The ids never change: the engine sends them. -->

## A staff of a system has no part. {#system.parts}

asked: staff has no part; which part plays this staff; red frame on proof; unknown staff
screens: parts.staff_numbers

why: partitor could not tell from the staff names, the clefs or the systems around it which part plays on that staff.

check: The system on the proof, framed in red.

do.cli: Press `p` and give the part of each staff of that system. `0` leaves a staff out.

do.web: Give the part of each staff in the form beside the proof.

## The barlines give another bar number than the number printed in the score. {#bars.count}

asked: bar numbers do not match; part has more bars than the score; printed number differs; bar count wrong
screens: bars.menu, bars.remove_barline, bars.add_barline, bars.keep_printed

why: A barline was read where the score has none (a stem, a letter), or a barline was not read.

check: The barlines before that system on the proof. Orange barlines have no stroke between the staves.

do.cli: Press `b`. `d N:I` removes a false barline after bar I of system N. `a N:I` adds a missing one. `k N` keeps the printed number when the score is correct as it is.

do.web: Open Validate the barlines. Remove a false barline, add a missing one, or keep the printed number.

## The printed numbers were kept, but barlines before them may be false. {#bars.kept}

asked: kept the printed number; false barline still counted; bars wrong after keep
screens: bars.menu, bars.keep_printed

why: Keeping a printed number does not remove a false barline: the bars before it are still counted wrong in the parts.

check: Each orange barline before that system on the proof.

do.cli: Press `b`. Remove a false barline with `d N:I`. Confirm a real one with `r N:I`.

do.web: Open Validate the barlines. Remove each false barline, confirm each real one.

## A barline has no stroke between the staves. {#bars.doubtful}

asked: orange barline; barline not sure; stem read as barline; false barline
screens: bars.menu, bars.remove_barline

why: It may be a stem or a letter that partitor read as a barline.

check: The orange barline on the proof.

do.cli: Press `b`. Remove it with `d N:I`. Confirm a real barline with `r N:I`.

do.web: Open Validate the barlines. Remove it, or confirm it.

## A staff has another clef than the usual clef of its part. {#clef.odd}

asked: wrong clef; clef change; different clef in one system
screens: ambitus.part, ambitus.check

why: The score changes the clef there, or partitor read the clef wrong.

check: The clef of that staff in the score.

do.cli: If the score changes the clef there, nothing is wrong. If not, check the ambitus of the part with `k`.

do.web: If the score changes the clef there, nothing is wrong. If not, check the ambitus of the part.

## The lowest or the highest note of a part may be a misread note. {#ambitus.doubt}

asked: wrong range; lowest note wrong; highest note wrong; green ring on proof; ambitus
screens: ambitus.part, ambitus.value, ambitus.check

why: The note is far from the other notes of the part, or it was seen only once.

check: The note that the proof rings in green.

do.cli: If the note is wrong, give the ambitus with `k`.

do.web: If the note is wrong, give the ambitus of the part.

## A page turn of a part comes while the part plays. {#turn.playing}

asked: page turn while playing; bad page turn; turn in the middle of a phrase; no rest at the page end
screens: layout.paper, layout.pages, pages.move

why: The part has no rest where its page ends.

check: The page turns of the part.

do.cli: Press `f` to compare paper, staff size and fold-outs, or `m` to move a system to the next page.

do.web: Change the layout of the part.

## After a split bar, the printed numbers are not compared with the count. {#bars.unchecked}

asked: split bar; numbers not checked; bar numbers after a split
screens: bars.menu, bars.split

why: A split bar changes the count on purpose, so the printed numbers after it cannot be checked.

check: The bar numbers of those systems on the proof against the score.

do.cli: Press `b` to correct a number.

do.web: Open Validate the barlines to correct a number.

## A part has no name. {#parts.name}

asked: part has no name; Staff 2; name the part; file name of the part
screens: parts.names

why: The score prints no name for that staff, or partitor could not read it.

check: The name in the score.

do.cli: Press `p` and give the name. The name is printed on the part and in its file name.

do.web: Give the name of the part.
