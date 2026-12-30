<!-- SPDX-License-Identifier: AGPL-3.0-or-later -->
<!-- Copyright (C) 2026 Nathan Wilkes -->
# Operating

`operator-flow.html` (built from `docs/operator/`) is the step-by-step guide for a piece: drop, analyse, edit,
review, build. Open it in a browser. This page is the short reference.

## Commands

Run as root (`sudo partitor ...`). The engine itself runs as user `partitor` in a
sandbox (`SANDBOX.md`).

| Command | Does |
|---|---|
| `partitor` | Menu: recent items and "new from inbox"; the first line names the online documentation, https://partitor.ca. |
| `partitor new [n]` | Wizard for a PDF in `inbox/`. |
| `partitor list [words]` | All items, or those that match every word. |
| `partitor show ID` | Review: parts, groups, settings, open choices, the count of open problems. |
| `partitor history ID [--back N]` | The saved choices of an item; `--back N` puts back the values from before entry N (saved, not built). |
| `partitor help [KIND]` | What a problem of `check` means, why it comes and what to do. |
| `partitor check ID [--json]` | The open problems, worst first: where each is, and the answers that fix it. |
| `partitor set ID` | List every setting: its value, the default and what it accepts (a number key: its range). |
| `partitor set ID key=value ...` | Change settings (saved, not built). `Part:key=value` for one part; `"Part:short=A. Tbn."` sets the short form of a group staff label (`auto` = the rule). |
| `partitor expand ID [part]`, `contract ID [part]` | One step larger or smaller. |
| `partitor analyse ID [--yes]`, `analyse --all` | Read the score again. |
| `partitor analyse ID --join p5:4`, `--unjoin p5:4` | Two systems the analysis took apart are one (no system ends after staff 4 of source page 5); saved, kept by every analysis. |
| `partitor analyse ID --split p5:4`, `--unsplit p5:4` | A system the analysis took as one is two (a system ends after staff 4 of source page 5), the reverse of `--join`; saved, kept by every analysis. |
| `partitor analyse ID --drop p1.s1`, `--undrop p1.s1` | Leave a system out (the end of another piece above the music), or put it back. It counts no bars. No analysis is run; every later analysis keeps it. |
| `partitor bars`, `parts`, `groups`, `meta`, `proof ID` | Edit bar numbers, part names, groups, title; redraw the proof. |
| `partitor cues ID [part]` | Cues of one part: a small staff of another voice, or a word, above a long rest (menu; saved, not built). Menu key `u`. Guide: `operator/guide.md`. |
| `partitor cue ID LINE... --parts LIST` | The same cue in several parts, for example `cue ID 3=97-98 --parts Tenore,5` (saved, not built). |
| `partitor plan ID [part [N]]` | Which paper and staff size give the best page turns? Read-only until you pick an option `N`; then `rebuild`. Guide: `PLAN-AND-FOLDOUTS.md`. |
| `partitor pages ID part [--move PAGE=N] [--dry-run]` | The pages of a built part with the turn after each; move a system to the next page. Guide: `PLAN-AND-FOLDOUTS.md`. |
| `partitor rebuild ID [part ...]` | Build. With names or numbers: only those parts or groups. |
| `partitor repage ID [part ...]` | New page breaks from the saved lines. |
| `partitor rename ID`, `reid ID` | Folder name follows title and composer; old id to new format. |
| `partitor pieces`, `detect`, `build` `FILE` | Work on one PDF in the work folder, without a library. |
| `partitor log [N\|FILE] [--tail N] [--list]` | Print a run log (`PARTITOR_LOG_DIR`, see "Run log"): `1` the newest (default), `2` the one before, or a file name; `--list` one line per run. It writes no log itself. |
| `partitor --version`, `--wrapper-version`, `--help` | Versions and help. |
| `partitor-init`, `partitor-install` | Guided setup; installer (`INSTALL.md`). |
| `partitor --sandbox-check [--library]` | Self-test. |

`ID` is the serial number shown in the menu (`12`) or the full id
(`2026-10-0012`).

## The work folder (no library)

```bash
sudo install -o partitor -g partitor -m 0640 score.pdf /var/lib/partitor/work/
sudo sh -c 'cd /var/lib/partitor/work && partitor detect score.pdf && partitor build score.pdf'
```

The wrapper refuses paths outside `/var/lib/partitor/work`.

## Settings

See `INSTALL.md` (settings file) and `SANDBOX.md` (limits). Piece settings are
the `set` keys (`DESIGN.md` §3 and §6.2).

## Run log (diagnosis)

To hand over what a run did, as text instead of screenshots: set `PARTITOR_LOG_DIR` to an
existing folder that user `partitor` can write, outside `/home`, with no space in its name (for example
`/var/lib/partitor/logs`: `sudo install -d -o partitor -m 0750 /var/lib/partitor/logs`), in
`/etc/default/partitor`. Every run then writes `run-<date>-<time>-<pid>.log` there: the
arguments, every line shown (no colour, with seconds since the start), your answers to the
prompts, a traceback if it crashes, and the exit code. The log holds full paths and score names.
Print one with `partitor log` (the newest), `partitor log 2`, `partitor log --tail 40` or
`partitor log --list`; the `log` command writes no log. Unset (the default) writes nothing. Details: `DESIGN.md` §12.5.

## Normal work

- **Copy PDFs into `inbox/`** without root, if you are in the group `partitor`
  (local library) or through your NAS tools (SMB library).
- **Take parts** from `library/<id>-<slug>/parts/` (`LIBRARY-LAYOUT.md`).
- **Back up** the library folder. The host holds code and settings only.
- **Build time**: minutes for a long score. The run has a time limit
  (`PARTITOR_RUNTIME_MAX`, default 3600 s; `menu` and `new`, which wait for you, use `PARTITOR_MENU_RUNTIME_MAX`, default 28800 s) and runs
  at low priority.

## Change the paper or the staff size of one part

Use this when a part prints too small, or on the wrong paper. Example: item 3,
part Trombones, Letter paper.

1. Show the options: `partitor plan 3 Trombones --all`.
2. Read the table (`PLAN-AND-FOLDOUTS.md`). Each row is a paper and a staff
   size. `pages` is the page count of that row. Pick a row with `bad` = 0 and
   `fold-out` = 0 if you can. Note its number `N`.
3. Choose the row: `partitor plan 3 Trombones N`. This saves paper, staff size,
   fold-outs and the page limit for that part. It does not build.
4. Build: `partitor rebuild 3`.

Do not set `pages` by hand. Step 3 sets it to the page count of the row plus
two spare pages.

Why the page limit matters: a part with several staves per line (a group, for
example three trombones) grows fast with the staff size. The build keeps the
page count at or below the limit and shrinks the staff to do it. A small
limit gives a small staff, for example 4 mm. When the build prints
`page budget N`, the staff size follows from N. To get a bigger staff, choose
a row with more pages. The numbers in `plan` are estimates. The build gives
the real numbers.

## Problems

| You see | Do |
|---|---|
| `run as root` | Use `sudo partitor`. |
| `library folder not reachable` | Local: run `partitor-install`; check `inbox/` and `library/` exist. SMB: `STORAGE-SMB.md`, check the NAS and `systemctl status <unit>.automount`. |
| `venv not found`, `engine not found` | Run `sudo /opt/partitor/bin/partitor-install`. |
| `item ID is in use: another partitor command is working on it` | Another command (a rebuild, `new`, a menu session) works on that item. Wait until it ends, then run the command again. Nothing was changed. |
| `path outside /var/lib/partitor/work` | Copy the PDF into the work folder first. |
| A run stops after an hour | Raise `PARTITOR_RUNTIME_MAX`. (`menu` and `new` have `PARTITOR_MENU_RUNTIME_MAX`, default 8 hours, `infinity` = none; a build started from the menu runs in the menu's unit.) |
| Killed during a detect or a build (out of memory) | Lower `PARTITOR_JOBS` or raise `PARTITOR_MEMORY_MAX`. |
| A `build` is slow although only the layout changed | The first `detect` or `build` of a PDF fills `cache/` in the item folder; later ones read it (`analysis cache: N of M page(s) found`). A page that is analysed again says why on one line (`analysis cache: page 3 analysed again: …`), and `analysis time:` before a long step says how long it will take on this computer. A new PDF, a new dpi, a change of the analysis code or of the cv2, numpy, pymupdf or tesseract version analyses again. `PARTITOR_CACHE=0` turns it off; `rm -r cache/` is safe. |
| A part prints with a very small staff (4 mm) | The page limit is too low. See "Change the paper or the staff size of one part". |
| Wrong parts or bar numbers | `KNOWN-LIMITS.md`; correct in the item menu; check the proof PDF. |

An interrupted build leaves the previous `parts/` set in place; a build that
stopped during the swap is recovered at the next run. Ctrl-C prints one line,
`stopped (Ctrl-C)`, and the exit code is 130. A closed terminal stops the run in the same way.

The last line of a command is its verdict. After a build with warnings it says
`OK with N warning(s)` and lists them again; read them before you print.
