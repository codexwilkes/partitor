<!-- SPDX-License-Identifier: AGPL-3.0-or-later -->
<!-- Copyright (C) 2026 Nathan Wilkes -->
# partitor

Make instrument parts from a score PDF.

Give partitor a PDF of a score, vector or scanned. It attempts to identify and
slice the staves and systems, asks which staff is which part, and then produces
one PDF per part.

Status: early public release. Read `docs/KNOWN-LIMITS.md` before you rely on it.

## Features

**Parts**
- One PDF per instrument, from a full score.
- One part can use two staves (a keyboard), or optionally a group prints
  several parts as one small score (three trombones for example). You can join
  or split parts as you like.
- A second, larger copy (11 x 17 in, or A3) is made next to the normal one, in
  case you want a larger print size.
- Bar numbers at the start of every system, and optionally the rehearsal marks
  of the score.
- The lowest and highest note of the part (the ambitus) is printed on the first
  system, so you can see at once if the part fits your instrument or your
  voice.
- Multi-bar rests are joined, so systems are shorter and the part has fewer
  pages.
- Optional cues: a small staff of another part, or a word such as "Canto",
  above a long rest (`partitor cues`).

**Page turns**
- Pages end where you can rest, not in the middle of a passage. You turn at a
  rest.
- `plan` shows what each paper size (Letter, A4, ledger) and staff size does to
  the page count and the turns, so you can choose before you print.
- When no good turn exists, partitor can make a fold-out: a flap that gives you
  three pages with no turn. It writes a short list of steps to cut, fold and
  tape it.
- You can move a system to the next or the previous page by hand, and the
  choice persists.
- Parts of three pages or more get extra margin at the spine, for a punched or
  bound part, printed double-sided.

**Scores that are not clean**
- Works on vector PDFs and on scans, also phone scans (clean scans work best).
  It straightens a curled page.
- Reads staff labels and clefs, and matches them to the parts, also when the
  staff count changes in the piece.
- Lyrics and text stay with the right staff.
- If the score has one piece after another, or a title above the music, it asks
  and you decide what to leave out.

**Behaviour**
- partitor asks when it is not sure. Nothing is guessed silently.
- A proof PDF shows what partitor read: staves, bars, and the lowest and
  highest notes, so you can check before you print.
- You can correct bar numbers, part names, groups, title and the note range.
  Your corrections persist when you analyse again.
- You can rebuild one part, change its paper or staff size, and print again,
  without a new analysis of the whole score.
- Your scores stay on your own computer or your own NAS. The engine makes no
  network connection and nothing is sent anywhere. In the web browser version
  the host sends only the page files, and the scores stay in the browser.

## For clarity

partitor makes parts from PDF scores. It does not publish, sync, run a web
server, keep accounts, store in the cloud, or export notation (MusicXML,
MIDI). An experimental browser version runs the engine inside the web browser,
from a static page: no server program, and scores never leave the computer
(`platforms/browser/README.md`).

## What you need

- Ubuntu 26.04 LTS with systemd (the tested platform).
- Best-effort Windows and macOS.
- A score PDF that you have the right to copy.

## Quick start (Ubuntu)

Four commands set up everything: the packages, a local library, and access
for you. No questions.

```bash
sudo apt install -y git
sudo git clone https://github.com/codexwilkes/partitor /opt/partitor
cd /opt/partitor && sudo git checkout --detach 1.1.3
sudo bin/partitor-quick-install
```

Then log out and log in again. Copy a score PDF into
`/var/lib/partitor/library/inbox/` and run `sudo partitor`. Choose "new from
inbox"; partitor asks which staff is which part. `docs/operator-flow.html`
walks through a piece from start to build.

A NAS as library, other folders, upgrade and removal: `docs/INSTALL.md`.

## Guides

| File | About |
|---|---|
| `docs/operator-flow.html` | Step by step: from a PDF to printed parts (generated from `docs/operator/guide.md`) |
| `docs/operator/guide-web.md` | The same steps in the web app (shown on partitor.ca as the Web guide) |
| `docs/operator/advanced.md` | Less common features: groups, cues, bar numbers, paper, page turns |
| `docs/operator/advanced-web.md` | The same features in the web app (shown on partitor.ca as the Advanced page) |
| `docs/OPERATING.md` | Daily use, commands, problems |
| `docs/PLAN-AND-FOLDOUTS.md` | Paper, staff size, page turns, fold-outs; print and assemble |
| `docs/INSTALL.md` | Install, settings, upgrade, uninstall |
| `docs/STORAGE-LOCAL.md`, `docs/STORAGE-SMB.md` | Where your library lives; NAS setup |
| `docs/KNOWN-LIMITS.md` | What partitor gets wrong |

Developers and people who build on partitor: see `CONTRIBUTING.md`.

## Platforms

- **Ubuntu LTS with systemd:** supported as far as the author can test it
  (26.04). Ubuntu 24.04: the pinned packages install as binary wheels on
  Python 3.12 and the tests pass there (checked on CPython 3.12.3; the
  installer itself is not run on 24.04 yet).
- **Windows:** best effort. A console build with an installer,
  not supported: `platforms/windows/README.md`. The start command for PowerShell
  is in the operator guide (`docs/operator/guide.md`).
- **macOS:** best effort. No installer and no sandbox: you run the engine from
  the source in Terminal. The steps are in `docs/operator/advanced.md`. The tests run on
  macOS in CI, and a failure there does not block a release.
- **Web browser:** experimental, not supported; a public beta at
  <https://app.partitor.ca/>. A static page runs the engine in the browser (WebAssembly), with a
  first musician page and a developer test page: `platforms/browser/README.md`.

## Support

Best effort. Issues and helpful pull requests are welcome. The author does not
log in to other people's systems. Contact: partitor@codexwilkes.com.
Vulnerabilities: `SECURITY.md`.

## Licence

AGPL-3.0-or-later (`LICENSE`). Third-party parts: `NOTICE`. The scores you
process are yours; their copyright is not touched by this licence.
