---
# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Nathan Wilkes and partitor contributors
title: Common problems
eyebrow: When something goes wrong
columns: [You see, Do]
---

## “library folder not found”

The folder does not exist. The NAS or the disk is off or not connected, or the path is wrong. Check it, wait a minute, run `partitor` again. See `STORAGE-SMB.md`.

## “library folder not readable”

The folder exists, but your user may not enter it (folder mode or group). Give your user read access (see `INSTALL.md`: the group `partitor`), log in again after a change of group, run `partitor` again.

## “library folder not set up”

The folder exists but has no `inbox` and `library` inside. Run the set-up again (see `INSTALL.md`), or point partitor at the right folder.

## “record: … was saved by partitor …; this is …”

A newer partitor saved this piece, for example the web app, which is always the latest release. This partitor keeps every setting it does not know and goes on, but the parts can differ. Update partitor (see `INSTALL.md`) for the same result.

## The wizard stopped (<kbd>q</kbd>, lost connection)

The item is kept. Open it from the menu and continue; <kbd>r</kbd> asks what is still open.

## A part is missing on some systems

Check the red systems on the proof; correct with <kbd>p</kbd> or analyse again with <kbd>a</kbd>.

## A page shows two systems (for example 4 and 13 staves) where the score has one

Answer <kbd>j</kbd> in the choices, or `partitor analyse ID --join p5:4`. The bar numbers of that page are then counted once.

## Bar numbers are off from some system on

Press <kbd>b</kbd>. If the printed number is ahead of the count, barlines are missing. The analysis adds them when its uncertain barlines (a time or mensuration sign close beside them) fit that number, and names them: check the proof, `u N` takes one back. If they do not fit, the choices ask about each one. `a N:I` adds a barline in bar I, `d N:I` deletes the misread one after bar I. `k N` keeps the printed number of system N but adds no barline. `f N=B` sets system N to bar B; the later systems count on.

## A part rests for whole systems

Normal: those bars become one multi-bar rest with the count (for example 14), so the numbers continue.
