---
# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Nathan Wilkes
title: General
eyebrow: Questions
kind: faq
---

<!-- General questions. Source facts: README.md and KNOWN-LIMITS.md. One place per fact: link, do not repeat. -->

## Which systems does partitor run on? {#general.systems}

asked: which operating system; does it run on Linux; Ubuntu; macOS; what do I need to install

Ubuntu LTS with systemd is the supported system. The [Download page](https://partitor.ca/download/#platforms) lists the state of each platform.

## Is there a Windows version? {#general.windows}

asked: Windows; run on my PC; installer for Windows; exe

Yes, as a console build with an installer, best effort. It is not supported. The [Download page](https://partitor.ca/download/#windows) shows the exact state and the limits.

## Can I use partitor in a web browser? {#general.browser}

asked: web version; online; without installing; browser app; app.partitor.ca; use it on a Mac

Yes, at [app.partitor.ca](https://app.partitor.ca/). It runs partitor inside the browser: no install, no account, and the score stays on your computer. A desktop computer works best. The [Download page](https://partitor.ca/download/#web) shows the limits.

## Why is the web app slower than partitor on Linux? {#general.web-speed}

asked: web slow; browser slower than Linux; why so slow; how long does it take; speed; more cores; phone; Stop

The web app runs the same partitor as Linux, inside your browser. A browser limits what a program can do, and that costs time in two ways.

- **One core.** A web page cannot start extra analysis jobs. The web app analyses the pages one after another on one processor core, and extra cores do not help. Linux can run several jobs at once (4 is usual on a server).
- **No SIMD in the image library.** The engine runs as WebAssembly, and the image library in it handles one value at a time, not many pixels at once. SIMD code of partitor itself does the four heaviest image steps, with the same pixels. A browser without WebAssembly SIMD runs the older code, which takes up to twice as long.

Test on a small server (Intel i3-N300), 12-page scan:

| Where | Time |
|---|---|
| Web app, one core | about 3 minutes |
| Linux, 1 job | about 2¼ minutes |
| Linux, 4 jobs | about 1 minute |

So the web app takes 1.2 to 1.3 times as long as Linux with one job, and about 2.5 times as long as Linux with 4 jobs. On a laptop the same scan took 3½ to 5 minutes in the web app. Safari and phones are not measured. Keep the tab open while partitor works. <b>Stop</b> ends the current step and keeps what is done. For many long scans, use Linux. [How it works in the browser](https://partitor.ca/architecture/browser/) has the other limits.

## What do the steps at the top of a piece mean? {#web.steps}

asked: steps at the top; step bar; bars 2 open
screens: item.menu

A piece has seven steps: score, parts, systems, bars, layout, build, and check the parts. Each one is done, shows its count of open problems (“Bars: 2 open”), or says “not yet” (before a build). A step with open problems opens the first of them. `partitor check ID` prints the same steps.

## Can I look at the parts before I download them? {#web.parts-view}

asked: see the parts; part viewer; view the part pages; preview a part
screens: item.menu

In the web app, yes. After a build, **See the parts** under **Your parts** shows each part page by page, with the page turns, the rests of several bars and the cues marked. A red mark is a page turn while the part plays. In the terminal, open the PDF files in the `parts` folder of the piece.

## What licence does partitor use? {#general.licence}

asked: license; is it free; AGPL; can I use it for my ensemble; open source; commercial use; sell the parts

partitor is licensed under the AGPL-3.0-or-later. That licence applies to partitor only. It lets you run, copy, study, and change partitor at no cost, on your own computer or NAS. Using it for yourself or your ensemble needs nothing else.

If you change partitor and give the changed copy to others, or let others use the changed copy over a network, you must offer them the source of your changes under the same licence.

The programs and fonts that partitor uses have their own licences. `NOTICE` in the repository lists them (for example PyMuPDF: AGPL-3.0 or a commercial licence from Artifex). You must follow each licence yourself. The licence does not change the copyright of your scores or of the parts made from them. This is not legal advice. Read `LICENSE` for the full text.

## Does partitor read scanned scores? Which languages does the OCR know? {#general.scans}

asked: scan; scanned PDF; phone photo; OCR; Tesseract; language of staff names; image PDF
screens: new.pdf

partitor works on vector PDFs and on scans. Clean scans work best. Scans need Tesseract. partitor uses it only to read staff names and bar numbers, and it uses the English data unless you say more: for German, Latin, Italian or French names and titles install the language package (`tesseract-ocr-deu`, `-lat`, `-ita`, `-fra`) and run `partitor set ocr_languages=eng,deu` (for every piece) or `partitor set ID ocr_languages=eng,deu` (one piece; its pages are analysed again). In the browser: **Settings**, `ocr_languages`. On Ubuntu the package `tesseract-ocr` is enough for English. The Windows installer bundles all five languages. A name can still be misread: correct it by hand in the item menu (`p`).
<!-- Source: KNOWN-LIMITS.md (OCR) and INSTALL.md. -->

## What happens to my scores? Does this site collect data? {#general.privacy}

asked: privacy; upload; cookies; tracking; analytics; are my scores sent anywhere; data

partitor runs on your own computer or your own NAS. It uses no network and sends nothing anywhere. In the web app, the host sends the page files only, and your scores stay in your browser. This site sets no cookie, runs no analytics, and loads nothing from other hosts.

## Which scores work best? {#general.scores}

asked: what kind of score; best results; which PDF; does it work with my score; limits
screens: new.pdf

Music with one staff per part on clean vector PDFs works best. Phone scans work, but fail more often. `KNOWN-LIMITS.md` lists what partitor does not do and where it fails.

## How do I report a bug? {#general.bugs}

asked: bug report; issue; something is broken; it crashed; error message; contact; support; security problem

Open an issue in the [partitor repository](https://github.com/codexwilkes/partitor/issues). Support is best effort. For a security problem, read `SECURITY.md` first.

## How do I get updates? {#general.updates}

asked: update; upgrade; new version; latest release

New versions appear on the [Download page](https://partitor.ca/download/) and on GitHub Releases. The upgrade steps are in `INSTALL.md`.

## Can I analyse a piece on Linux and edit it in the web app? {#general.to-web}

asked: Linux to web; open a Linux piece in the browser; move a piece to the web app; analyse on Linux; item folder in the browser; hand-off
screens: library.menu

Yes. A piece is one folder, and both read and write it the same way. Zip the folder of the piece (in `library/` of the library, its name starts with the id of the piece), with the folder at the top of the zip. Copy the zip to the computer with the browser, then choose **Open a saved zip…** in the [web app](https://app.partitor.ca/). The browser cannot open a network share.

The web app does not take the analysed pages (`cache/`) of the folder. The first build in the browser analyses the pages again; the card of the piece says how long. On a scan it also reads the text of the pages again. The title, the composer, the part names and the bars stay as the folder has them, and the parts are the same as a build on Linux.

## How do I take a piece from the web app back to Linux? {#general.to-linux}

asked: web to Linux; save from the browser; back to the NAS; copy a piece into the library; unzip a piece
screens: library.menu

Choose **Save zip** on the card of the piece. The zip holds the folder of the piece. On Linux, move the old folder of that piece out of `library/`, then unzip the zip in `library/`. Run `partitor`: the piece is in the list. The zip has no analysed pages, so the first build analyses the pages again. It also has no list of changes (`partitor history`): the piece starts a new list, and an earlier change cannot be taken back.

The web app is always the latest release. An older partitor warns (“record: … was saved by partitor …”), keeps every setting it does not know, and goes on. Update partitor for the same parts.
