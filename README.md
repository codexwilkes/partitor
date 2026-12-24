<!-- SPDX-License-Identifier: AGPL-3.0-or-later -->
<!-- Copyright (C) 2026 Nathan Wilkes -->
# partitor

Make instrument parts from a score PDF.

Give partitor a PDF of a score, vector or scanned. It finds the staves and
systems, asks which staff is which part, and then makes one PDF per part.

Read `docs/KNOWN-LIMITS.md` before you rely on it.

## Features

**Parts**
- One PDF per instrument, from a full score.
- One part can use two staves (a keyboard), or optionally a group prints
  several parts as one small score (three trombones for example). You can join
  or split parts as you like.
- Each part also gets a large-print copy (11 x 17 in, or A3).
- Bar numbers at the start of every system, and optionally the rehearsal marks
  of the score.
- The ambitus (lowest and highest note) of the part is printed on the first
  system.
- Multi-bar rests are joined, so systems are shorter and the part has fewer
  pages.
- Optional cues: a small staff of another part, or a word such as "Canto",
  above a long rest.

**Page turns**
- Page turns fall in rests, not in the middle of a passage.
- partitor shows what each paper size (Letter, A4, Ledger) and staff size does
  to the page count and the turns, before you print.
- When no good turn exists, partitor can make a fold-out: a flap that gives you
  three pages with no turn. It writes a short list of steps to cut, fold and
  tape it.
- You can move a system to the next or the previous page by hand, and the
  choice stays.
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
  Your corrections stay when you analyse again.
- You can rebuild one part, change its paper or staff size, and print again,
  without a new analysis of the whole score.
- Your scores stay on your own computer or NAS. Nothing is sent anywhere, also
  in the web app.

## What partitor does not do

partitor makes parts from PDF scores. It does not publish, sync, run a web
server, keep accounts, store in the cloud, or export notation (MusicXML,
MIDI).

## What you need

- Ubuntu 26.04 LTS with systemd, or a recent web browser on a desktop
  computer. Both are supported.
- Windows and macOS: best effort.
- A score PDF that you have the right to copy.

## Quick start (Ubuntu)

Four commands set up everything: the packages, a local library, and access
for you. No questions.

```bash
sudo apt install -y git
sudo git clone https://github.com/codexwilkes/partitor /opt/partitor
cd /opt/partitor && sudo git checkout --detach 1.8.2
sudo bin/partitor-quick-install
```

Then log out and log in again. Copy a score PDF into
`/var/lib/partitor/library/inbox/` and run `sudo partitor`. Choose "new from
inbox"; partitor asks which staff is which part. The
[Terminal guide](https://partitor.ca/guide/terminal/) walks through a piece.

**Optional: faster analysis of scans.** partitor can use kernels written in Rust for the
heaviest steps. The output is the same with them and without them. On a small server
(Intel i3-N300), a 12-page scan took about 16 seconds with them and about 21 seconds without
them (4 jobs). Install the Rust compiler before the last command above; the installer then
builds the kernels:

```bash
sudo apt install -y cargo
```

This is for Ubuntu 26.04 (about 700 MB). On Ubuntu 24.04 the package is `cargo-1.91` (about 1.1 GB).

If partitor is installed already, install the compiler, then run
`sudo /opt/partitor/bin/partitor-install`. Check it: `sudo partitor --sandbox-check` says
`kernels: Rust`. More: `platforms/linux/README.md`.

Ubuntu 24.04: the pinned packages install and the tests pass (CPython 3.12.3).
The installer is not tested there yet.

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
  (26.04). Ubuntu 24.04: see Quick start.
- **Windows:** best effort. A console build with an installer,
  not supported: `platforms/windows/README.md`. The start command for PowerShell
  is in the operator guide (`docs/operator/guide.md`).
- **macOS:** best effort. No installer and no sandbox: you run the engine from
  the source in Terminal. The steps are in `docs/operator/advanced.md`. The tests run on
  macOS in CI, and a failure there does not block a release.
- **Web browser:** supported, with the limits in `docs/KNOWN-LIMITS.md`, at
  <https://app.partitor.ca/>. Nothing to install: the engine runs in your browser, and your scores
  stay on your computer. Use a desktop computer.

## Support

Best effort. Issues and helpful pull requests are welcome. The author does not
log in to other people's systems. Contact: partitor@codexwilkes.com.
Vulnerabilities: `SECURITY.md`.

## Licence

AGPL-3.0-or-later (`LICENSE`). Third-party parts: `NOTICE`. The scores you
process are yours; their copyright is not touched by this licence.
