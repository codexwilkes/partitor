---
# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Nathan Wilkes
title: Common problems
eyebrow: When something goes wrong
columns: [You see, Do]
kind: symptom
---

## “library folder not found” {#library.missing}

asked: library not found; NAS off; folder missing; partitor cannot find the library

The folder does not exist. The NAS or the disk is off or not connected, or the path is wrong. Check it, wait a minute, run `partitor` again. See `STORAGE-SMB.md`.

## “library folder not readable” {#library.unreadable}

asked: permission denied; library not readable; cannot open library; group partitor

The folder exists, but your user may not enter it (folder mode or group). Give your user read access (see `INSTALL.md`: the group `partitor`), log in again after a change of group, run `partitor` again.

## “library folder not set up” {#library.setup}

asked: no inbox folder; library not set up; first run; set-up

The folder exists but has no `inbox` and `library` inside. Run the set-up again (see `INSTALL.md`), or point partitor at the right folder.

## “record: … was saved by partitor …; this is …” {#record.newer}

asked: saved by a newer partitor; version warning; opened in older version; web app saved it

A newer partitor saved this piece, for example the web app, which is always the latest release. This partitor keeps every setting it does not know and goes on, but the parts can differ. Update partitor (see `INSTALL.md`) for the same result.

## The wizard stopped (<kbd>q</kbd>, lost connection) {#wizard.stopped}

asked: wizard quit; pressed q; connection lost; continue later; resume a piece
screens: library.menu, item.menu

The item is kept. Open it from the menu and continue; <kbd>r</kbd> asks what is still open.

## I gave a wrong answer to a question of a new score {#answers.back}

asked: wrong answer; take back the last answer; go back one question; typed the wrong title; back button
screens: parts.names, new.build

Type `<` as the answer: partitor takes the last answer back and asks that question again. In the browser: **Back**, under the question. It works while the new score has an answer to take back (not at its first question). A choice that is already built is taken back with `partitor history ID` (menu key `z`).

## A new score was interrupted {#new.resume}

asked: Ctrl-C during the questions; closed the terminal; reloaded the page; answers lost; resume a new score
screens: library.menu, item.menu

The answers given are kept. Open the piece from the menu (or run `partitor rebuild ID`): partitor says “Resumed at question N” and asks the next one. In the browser: choose **Continue**, or open the piece. A change to the piece by a command ends this: then its menu opens as usual.

## A page header prints in the parts, or a movement title is missing {#set.page-header-sp}

asked: running header in the parts; page header on every system; movement title lost; text above the top staff
screens: item.set

partitor takes text more than 6 staff spaces above the top staff of a page as a page header. A header that sits closer, or a title that sits higher, needs another value for this piece: <kbd>s</kbd> in the item menu, or `partitor set ID page_header_sp=4` (2 to 20). Then build. In the browser: **Settings**, field `page_header_sp`. For every new piece of the library: `partitor set page_header_sp=4` (a piece with a value of its own keeps it; a piece takes the library value when it is analysed).

## A part name or a title is read wrongly in German, Latin, Italian or French {#set.ocr-languages}

asked: umlaut misread; accent misread; part name in German; Latin title; language of the text
screens: item.set

partitor reads staff names and titles of a scan in English unless you say more. Install the language data (`tesseract-ocr-deu`, `-lat`, `-ita`, `-fra`), then run `partitor set ID ocr_languages=eng,deu` for one piece, or `partitor set ocr_languages=eng,deu` for every piece. partitor says how many pages are analysed again; then run `partitor analyse ID` or build. Without the data the setting is ignored with one warning. In the browser: **Settings**, `ocr_languages` (tick the languages); the data of all five is in the page.

## A part has no rest to turn the page in {#plan.strip}

asked: no rest to turn the page; no page turn is good; pages taped together; long strip; pages side by side on stands
screens: plan.option, item.set

When no option has a page turn in a rest, `partitor plan ID PART` ends with a note: “a long strip lays the pages side by side”. A long strip has no page turn: the pages are printed on one side and taped side by side, each with its place (`2/4`) and a dotted line to tape at. To use it: `partitor set ID "Part:strip=on"`, then build. A text file beside the part (its name ends in `-assemble.txt`) says the order and where to tape. In the browser: on the page turn options, choose **Lay the pages side by side**, or **Settings**, field `strip`.

## A part prints Tacet where it should print rests {#set.tacet}

asked: tacet in the wrong place; rests became Tacet; no rests in the part; Tacet page
screens: item.set

partitor prints Tacet for a movement only when every bar of the part in it is a rest. To keep the systems of rests: <kbd>s</kbd> in the item menu, or `partitor set ID "Canto:tacet=off"`. Then build. In the browser: **Settings**, or **Keep the rests** on the problem.

## A part is missing on some systems {#part.missing}

asked: part missing; staff without part; red system; part not on every system
screens: parts.staff_numbers, parts.redetect, parts.drop_above, analyse.again

Check the red systems on the proof; correct with <kbd>p</kbd> or analyse again with <kbd>a</kbd>.

## A choir or an instrument starts later in the score {#part.new}

asked: new part; choir starts later; more staves than parts; instrument enters later; a staff that is no part
screens: parts.staff_numbers, parts.new_name

A system with more staves than the part list has parts: answer <kbd>n</kbd> in the question of that system and give the name of the new part (for example Chor I), then give the part of each staff. The same part on two staves is one part on two staves. The new part goes into score order and is saved with the answer for that system; the next systems with the same staves get it as their suggestion. In the browser: choose New part… in the list of a staff. A name must be new: not the name of another part or of a group.

## A page shows two systems (for example 4 and 13 staves) where the score has one {#page.join}

asked: two systems on one page; system split in two; join systems
screens: parts.staff_numbers

Answer <kbd>j</kbd> in the choices, or `partitor analyse ID --join p5:4`. The bar numbers of that page are then counted once. Your part names and the choices of the other systems stay; partitor says which systems it asks again. When the two halves name the same parts, check the names.

## A page shows one system (for example 17 staves) where the score has two {#page.split}

asked: two systems taken as one; systems run together; split a system; cut a system; one system too large
screens: parts.names

Press <kbd>p</kbd> and answer `split p5:4`, or run `partitor analyse ID --split p5:4` (a system ends after staff 4 of source page 5; `--unsplit p5:4` takes it back). In the browser: choose Part names, Systems, then Split this system… at the system. partitor asks, then analyses again. Your part names stay each on its staff; when the system that is cut was the one the names were read from, its two halves are asked again with the saved names as the suggestion. A split and a join of the same place cancel: the later answer counts.

## Bar numbers are off from some system on {#bars.off}

asked: wrong bar numbers; bar count wrong; missing barline; extra barline; numbers drift; split bar; short bar after a repeat
screens: bars.menu, bars.add_barline, bars.remove_barline, bars.keep_printed, bars.pickup, bars.split

Press <kbd>b</kbd>. If the printed number is ahead of the count, barlines are missing. The analysis adds them when its uncertain barlines (a time or mensuration sign close beside them) fit that number, and names them: check the proof, `u N` takes one back. If they do not fit, the choices ask about each one. `a N:I` adds a barline in bar I, `d N:I` deletes the misread one after bar I. `k N` keeps the printed number of system N but adds no barline. `f N=B` sets system N to bar B; the later systems count on. `s N:I` counts the two short bars around a repeat as one bar.

## A part rests for whole systems {#part.rests}

asked: multi-bar rest; part has nothing to play; empty systems; long rest

Normal: those bars become one multi-bar rest with the count (for example 14), so the numbers continue.

## The name on a part is wrong {#part.name-wrong}

asked: wrong part name; misread staff name; rename a part; part has the name of another instrument; join two parts; the part is called the wrong instrument
screens: parts.names

Press <kbd>p</kbd> and type `7=Organ` to rename part 7. `7+8` joins part 7 into part 8: one part on two staves. `7=-` makes no file for part 7. Then build with <kbd>r</kbd>.

do.web: Choose Part names, correct the name, then Save names. Clear “extract” for a part that needs no file. To join two parts, type `7+8` under “For experts: type a partitor command”.

## The staff of a part is too small to read {#part.small}

asked: staff too small; notes too small; bigger print; larger staff; large print; hard to read
screens: layout.paper

Press <kbd>e</kbd> and the part (`e Trombones`) for a larger staff, <kbd>c</kbd> for a smaller one. Letter and A4 parts also have a large-print copy (`-11x17`, or `-A3`). For a much larger staff, choose Ledger paper with <kbd>l</kbd>. Then build with <kbd>r</kbd>.

do.web: Choose Larger staff, or Paper and pages for Ledger paper. Then choose Build the parts.

## A player cannot find the entry after a long rest {#part.cue}

asked: add a cue; cue notes; entry after a long rest; lost after a rest; small notes of another voice
screens: cues.part, cues.cue

Add a cue: press <kbd>u</kbd>, pick the part, then type `3=97-98` for the music of part 3 in bars 97 to 98, or `"Canto"=97` for a word. Build with <kbd>r</kbd> and look at the part. The advanced guide lists the options (size, fit, sync).

do.web: Choose Cues: another voice above a rest and pick the part. The form shows its long rests: choose Cue in these bars, choose the part that the cue shows, then choose Add the cue. Then choose Build the parts.

## The range printed before the first system is wrong {#part.range}

asked: wrong ambitus; wrong range; lowest note wrong; highest note wrong; no ambitus; remove the ambitus
screens: ambitus.part, ambitus.value

Press <kbd>k</kbd>, pick the part, and type its range (`F3-A4`), `auto` to read it again from the notes, or `off` for none. Then build with <kbd>r</kbd>. A new piece prints the ranges read from the notes. A piece made by 0.61.0 to 1.0.0-rc.2 keeps them off: type the range, or `on`, or set `ambitus=auto` for the piece with <kbd>s</kbd>. When the notes on ledger lines are not read in the piece (`partitor help ambitus.unread`), no range read from the notes is printed until you type the ranges or use them as read.

do.web: Choose Ambitus (lowest and highest note), and give the range of the part, or choose "from the notes" or "no ambitus" in the list beside it. Then choose Build the parts. A new piece prints the ranges read from the notes. A piece made by 0.61.0 to 1.0.0-rc.2 keeps them off: type the range, or set ambitus to auto in Settings. When the notes on ledger lines are not read in the piece, the problem Notes on ledger lines asks first.

## A part file does not show my change {#part.not-built}

asked: change not in the PDF; old part; parts not updated; changes not built; rebuild
screens: item.menu

A change is saved, not built. Build with <kbd>r</kbd> (`r Trombones` for one part). Until then the status says “changes not built”.

do.web: Choose Build the parts. Until then the card of the piece says “changes not built”.
