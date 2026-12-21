---
# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Nathan Wilkes
page_title: partitor Operator Flow (web app)
title: From score to parts
lede: >-
  Turn a score PDF into large-print parts. You work in the web app, in your
  browser. Make every change first, review, then build once. The analysis and
  the build take minutes.
stages:
  - {id: drop, num: 1, name: Open, what: the score PDF in the app, long: false}
  - {id: analyse, num: 2, name: Analyse, what: "proof of who plays what, minutes", long: true}
  - {id: edit, num: 3, name: Edit, what: "names, choices, groups, layout", long: false}
  - {id: review, num: 4, name: Review, what: "one page, every step", long: false}
  - {id: build, num: 5, name: Build, what: "the part PDFs, minutes", long: true}
legend: >-
  Dashed: the stages that take time. You can go back from Review to Edit as
  often as you like. Nothing is built until you build.
footer: >-
  partitor {version}, web app. The browser, its limits and the speed: [the Download page](https://partitor.ca/download/#web).
  Less common features: [Advanced](advanced-web.md).
---

## What you need {#before eyebrow="Before you start"}

- A score PDF: vector (from notation software) or a scan. Scans at 300 dpi greyscale work best.
- A desktop computer with a recent Chrome, Edge, Firefox or Safari. No install and no account. The first visit downloads the app once. Requirements and limits: [the Download page](https://partitor.ca/download/#web).

The web app is supported, with limits: it is slower than Linux, and its text recognition can differ. Linux is the primary system: see the Terminal guide.

Your scores stay on your computer. partitor runs in the browser and uploads nothing. The browser keeps your pieces, but it can clear them: **Save zip** keeps a copy of a piece, and **Open a saved zip** brings it back.

<p class="note"><b>One page.</b> partitor asks one question at a time, on the left. The proof shows on the right. A grey value in a field is the default: leave the field empty and choose <b>OK</b>. <b>Stop</b> stops and keeps what is done.</p>

## Open the score PDF {#drop eyebrow="Stage 1"}

1. Open the web app. It says “Ready. Start with a new score, or continue a piece.”
2. Choose **New score from a PDF…**, then the PDF on your computer.
3. partitor asks which pages of the PDF are the score. Leave the field empty for all pages. Type a range such as `8-9` when the PDF holds several pieces, or choose **Find the pieces of this PDF**.

The piece gets an id: `2026-10-0001` (year, month, number). It shows under **Your pieces**, newest first.

## Analyse and check the proof {#analyse eyebrow="Stage 2 · takes minutes"}

partitor reads every page. It makes no parts yet. The status line shows what partitor does. Keep the page open. If it closes, partitor keeps the pages analysed and the answers given so far, and asks **Continue where you stopped?** when you open it again. The questions of a new score go on with the next one.

When the analysis ends, the proof shows beside the questions. Click a page to open it larger.

### The proof

- Each proof page is a score page.
- Each system has a blue name, for example `p8.s2`. The questions say “page 8, system 2”.
- Each staff shows its part. Follow one part down the pages: it must continue without gaps.
- A score of two or more parts: red text at the top of page 1 reminds you that a tempo mark that partitor does not know can be missing from a part.

<p class="note proof"><b>Red frame.</b> partitor is not sure of a system in a red frame. Its staves show <code>? name</code>, the suggestion. You answer these in stage 3.</p>

To analyse again, open the piece, then **All commands** and **Analyse the score again**.

## Edit: names, choices, layout {#edit eyebrow="Stage 3"}

The questions come in order. Each answer is saved at once. Nothing is built. Choose **Stop** to stop. Later, **Continue** on the card of the piece goes on.

### Title and composer

Title, composer (full name, as printed on page 1), then the short form for the page heads (suggested: the surname). The grey value is what partitor read. Change them later with **Title and composer**.

### Part names

The names come from the printed staff labels. Each part has a name field and **extract**.

| Do | Result |
|---|---|
| type a new name | renames the part |
| clear **extract** | no PDF for the part (listed as “not extracted”) |
| **Same part as…** | joins two parts: one part on two staves |
| **Save names** | saves the changes |
| **Done** | goes on |

Check each name. The text recognition of the browser can read a label differently from the Linux version.

### Choices for the red systems

For each uncertain system the page shows the system, cut from the proof, and a list of parts for each staff: Top staff, Second staff, and so on. The suggestion is chosen. It first follows the parts that still have notes at the end of the system before.

| Choose | Does |
|---|---|
| **Accept the suggestion** | takes the suggestion |
| another part in a list | then **Use these parts** |
| leave this staff out | (in the list) leaves the staff out |
| the same part twice | one part on two staves |
| **Join with the system below** | joins this system with the one below |
| **Leave the whole system out** | drops the whole system. Asks first |
| **Back to the system before** | takes back the last answer and asks that system again |
| **New part…** | (in the list) makes a new part: type its name, then **Add the part** |
| **Stop for now** | stops. **Continue** on the card goes on |

A corrected answer becomes the suggestion for the next systems with the same clefs. The proof is drawn again after each answer. More: [Advanced](advanced-web.md).

### Bar numbers

partitor asks only when it needs to. Where there are more barlines than the printed numbers allow, it offers to remove each doubtful one (orange “?” on the proof), the latest first. Then it may ask to keep the printed numbers.

These questions mark **Yes** only where the count proves it. Otherwise no button is marked, and a note says what the count shows: look at the proof, then choose **Yes** or **No**. After a short first bar, partitor asks: pickup, incipit, or neither.

The step **Bar numbers** opens the form for corrections:

| Part of the form | Does |
|---|---|
| **Combine** | two bars become one |
| **Split** | one bar becomes two |
| **Pickup**, **Incipit** | marks a short first bar |
| **Set the number** | the first bar of a system |
| **Set the letters** | rehearsal letters |
| **Add the mark**, **Remove** | tempo marks |
| the proof | tap a barline to remove it, or tap inside a bar to split it |

A change waits in “Changes not saved” until **Save changes**. Tap an orange barline to answer “Is there a barline …?”: **No, remove it**, **Yes, it is real** or **Later**. Check a few numbers against the proof.

### Your piece

Choose **Continue** on the card of a piece to open it. **Steps** at the top show where the piece stands: **Score**, **Parts**, **Systems**, **Bars**, **Layout**, **Build** and **Check the parts**. A step with open problems shows the first of them; another step opens its form. **All commands** holds every command:

| Command | Edit (saved, not built) |
|---|---|
| **Title and composer** | title, subtitle, composer |
| **Part names** | names, extract, joins; the systems again |
| **Bar numbers** | bar numbers, rehearsal letters and tempo marks |
| **Groups** | groups |
| **Ambitus (lowest and highest note)** | ambitus of a part |
| **Short names of group staves** | short names of staves in a group score |
| **Paper and pages** | paper (Letter, A4, Ledger), then number of pages |
| **Larger staff**, **Smaller staff** | staff size |
| **Settings** | every setting, for all parts or one part |

| Command | Check and build |
|---|---|
| **Analyse the score again** | asks first. Names, groups, settings and the parts of each system that still fit stay |
| **Review the settings** | the review (stage 4) |
| **Take back the last change** | asks first. **History of changes** takes back any change |
| **Build the parts** | build (stage 5) |

Cues, fit and page turns are under **All commands** too. Details: [Advanced](advanced-web.md).

## Review everything {#review eyebrow="Stage 4"}

At the end of the questions partitor asks “Build now?”. Above it, the page shows the open problems, and the review in a fold. Choose **No** to edit first: the piece opens. Later, **Review the settings** shows the review under “partitor wrote”.

### The piece before the build

- **Steps:** each step with its state: ✓ (done), the count of its open problems (“Bars: 2 open”), or “not yet” (**Build** before a build, and **Check the parts** until the parts are built).
- **Problems:** one at a time, framed on the proof: how bad it is, **Why**, **Check**, and buttons that fix it. **Later** puts a problem aside. **Next problem** shows the next one. After a fix, **Undo** takes it back.
- **History of changes:** the saved changes, newest first. **Take back** on each.
- **Your parts**, after a build: **See the parts** shows each part page by page, with the page turns, the rests of several bars and the cues marked. A red mark is a page turn while the part plays; choose it, then **Show in the problems**.

Check the parts, the groups and the title. If something is wrong, open its step (stage 3). Nothing is built yet.

**Ambitus.** The lowest and highest note of each part, printed before the first system. The proof rings them in green, with the bar. Fix them with **Ambitus (lowest and highest note)** under **All commands**; **✕ Not a note** drops a false ring.

The card of each piece shows its status:

| Status | Means | Next |
|---|---|---|
| <span class="pill wait">not analysed</span> | the analysis did not finish | **Build parts** |
| <span class="pill act">needs choices</span> | red systems still open | **Continue**: the questions come first |
| <span class="pill go">ready to build</span> | all set, never built | **Build parts** |
| <span class="pill act">changes not built</span> | edits since the last build | **Build parts** |
| <span class="pill done">built</span> | the PDFs match the settings | **Download parts** |

## Build and print {#build eyebrow="Stage 5 · takes minutes"}

Choose **Build the parts** in the piece, or **Build parts** on its card. partitor writes one PDF per part, one per group, and a large-print copy of each. Before a long build, partitor says how many pages it must analyse and about how long that takes on this computer. Keep the page open. **Stop** beside the status line stops the build: the parts stay as they were.

To build only some parts: **All commands**, then **Build some parts…**. Tick the parts. The other files stay.

### The part files

After the build the page says “Parts built” with the number. **Download parts** gives a zip of the part PDFs. **Your parts** lists each file with its pages and page turns. A part that turns while it plays has **Fix page turns**. The file name starts with the part:

```
06-bass-trombone-Bach-Example--2026-10-0001.pdf
06-bass-trombone-Bach-Example--2026-10-0001-11x17.pdf
08-trombones-Bach-Example--2026-10-0001.pdf
```

- **Normal copy:** Letter (or A4), double-sided.
- **Large-print copy** (`-11x17`): print on 11×17 in (ledger) paper at 100 %. Cut at the dotted line. A4 scores give an `-A3` copy instead, with no cut.

**Save zip** on the card keeps a copy of the whole piece. Other paper and print options: [Advanced](advanced-web.md).
