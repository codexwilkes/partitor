<!-- SPDX-License-Identifier: AGPL-3.0-or-later -->
<!-- Copyright (C) 2026 Nathan Wilkes -->
# CLI and web app: functions compared

This document compares each function of the command line (the CLI, `partitor` on Linux) with
the web app: the musician page at <https://app.partitor.ca/> (`platforms/browser/web/index.html`).
Both run the same engine, `lib/partitor/` (`DESIGN.md` §12.6). So a difference is in how you get
to a function, not in what the engine does with it. The rule: the CLI and the web app are equal
in function, and only the way you work differs; `score.yaml` is the master record of a piece.

Checked against: partitor 0.60.0, 2026-12-10 (read from the code; the browser runs that are
named come from `platforms/browser/README.md`).

## Scope and sources

Each row comes from one of these sources in the code:

| Part of the CLI | Source |
|---|---|
| Commands and options | `build_parser` and `plan_parser` in `lib/partitor/cli_main.py` (also `docs/COMMANDS.md` and `docs/cli.json`) |
| Keys of the item menu | `ITEM_MENU_CHOICES` in `lib/partitor/cli_main.py` |
| Answers at the questions | `ANSWERS` and `COMMON` in `lib/partitor/answers.py`; the cue options `CUE_OPTIONS` in `lib/partitor/cli_cues.py` |
| Settings | `SET_KEYS` and `PART_SET_KEYS` in `lib/partitor/library.py` |
| Environment variables | each `PARTITOR_*` name in `lib/partitor/` and `bin/` |
| Linux tools | `bin/partitor`, `bin/partitor-init`, `bin/partitor-install`, `bin/partitor-quick-install` |

The view by question is another table: "What the page shows for each question" in
`docs/BROWSER-PAGE.md`. It gives each question key, the control of the page and the
browser run that reached it, and `platforms/browser/tests/test_browser_parity.py` checks it.
This document gives the view by function.

**The developer page.** `/dev` (`web/dev.html`) has a command line. It runs each CLI command as
you type it, with four exceptions: `--jobs` above 1 (WebAssembly cannot fork: one job and a warning), `log` (no run log
folder), `--sandbox-check`, and the Linux tools in `bin/`. The musician page does not link to it.
A row with the status **Dev** has its function only there.

## Legend

| Status | Meaning |
|---|---|
| **Yes** | The musician page does it with its own controls: a form, a button, a list or a field. |
| **Typed** | The musician page does it only when you type the CLI answer in a "For experts" fold. |
| **Partial** | The musician page does a part of it. The last column says what is missing. |
| **No** | The web app cannot do it. This is a gap (section 9). |
| **Dev** | Only the developer page (`/dev`) does it, as a typed command. |
| **N/A** | Not necessary in a browser, or not possible there, by design. The last column gives the reason. |

The status is a word, not a symbol, so that a screen reader and `grep` can read it. Each row has
an ID (C, K, M, S, E, B, W and a number) that section 9 and the change log can cite. An ID does
not change; a row that goes away keeps its ID with the status of the time.

## Summary

| Status | Rows |
|---|---|
| Yes | 187 |
| Typed | 2 |
| Partial | 4 |
| No | 0 |
| Dev | 10 |
| N/A | 25 |
| Total | 228 |

The counts are of the rows of sections 1 to 6. Section 7 lists 10 functions of the web app only.

The commands of the score process are all on the page (0.49.0, "every CLI action of the score
process on the musician page"; 0.50.0, forms in place of typed answers). The gaps are at the
edges: a few library tools are only on `/dev`; the trial of a group (`plan --group`, G7) is on the
page since 0.60.0. Section 9 gives each gap with its rows.

## 1 Commands and options

### 1.1 Library and items

| ID | Function | CLI | Status | Web app (musician page) |
|---|---|---|---|---|
| C01 | Show the library: the pieces, and new from the inbox | `partitor`, `partitor menu` | Yes | **Your pieces**: a card a piece, newest first, with title, composer, status and the number of part files. |
| C02 | Open a piece by its number, or one of the five changed last by its letter | menu answer `12`, `2026-10-0012`, `a` to `e` (`library.menu` `open`) | Yes | **Continue** on the card of the piece. |
| C03 | Show only the pieces that match words | menu answer `/words` (`library.menu` `filter`) | Yes | **Find a piece** above the cards (when there are two or more): a piece shows when every word is in its id, folder name, composer, short composer, title, subtitle or parts, as `list words` matches (`item_matches`). G11. |
| C04 | Next and previous page of the library menu | menu answers `+`, `-` (`library.menu` `next-page`, `previous-page`) | N/A | The page shows every piece on one screen. |
| C05 | List the items, or those that match words | `partitor list [words]` | Yes | The cards of **Your pieces**, and **Find a piece** for words (the fields of `item_matches`). G11. |
| C06 | New score: the wizard for a PDF of the inbox | `partitor new [n]`, menu answer `n` (`library.menu` `new`; `new.pdf` `number`) | Yes | **New score from a PDF…**: the file picker puts the PDF in the inbox of the browser and starts `new` for it. |
| C07 | Worker processes | `partitor new --jobs`, `partitor rebuild --jobs`, `partitor detect --jobs`, `partitor build --jobs` | N/A | WebAssembly cannot fork. The browser runs one job (the pack's `can_fork` hook says no; `entry.run` sets `PARTITOR_JOBS=1`). On a large computer the page has a second worker by itself (B07). |
| C08 | One item: status, parts, settings, what is not built | `partitor show ID`, menu key `v` | Yes | **Review the settings** (under **All commands**). The text shows under "partitor wrote". |
| C09 | One item: the open problems, worst first, with their fixes | `partitor check ID`, menu key `o` | Yes | The problems lead the screen of the piece (`data.problems` of `item.menu`), one card at a time, with **Why**, **Check** and the fixes as buttons. |
| C10 | The problem list as JSON | `partitor check ID --json` | N/A | Output for scripts. The page reads the same list as data. |
| C11 | What a kind of problem means and what to do | `partitor help [KIND]` | Yes | **Why** and **Check** on each problem card; **Help for this screen** and its search box (`help.json`). No list of all kinds: the search finds them. |
| C12 | Help at a question | answer `?` or `? words` (`COMMON` `help`, `help-search`) | Yes | **Help for this screen** under each question: the entries that the engine names for it, and a search (MiniSearch). The page does not ask the engine. |
| C13 | The saved changes of an item | `partitor history ID` | Yes | **History of changes**: the newest 20 entries, then **Show all changes**. The item menu data has every entry (about 100 bytes each; 21 entries of the Magnificat: 2.1 KB). G10. |
| C14 | Take a change back | `partitor history ID --back N`, menu key `z`, menu answer `z N` | Yes | **Undo** after a fix (menu key `z`), **Take back** in **History of changes** (`z N`). The engine asks first (`history.back`). |
| C15 | A new id for an old YYYY-NNN item | `partitor reid ID` | Dev | `/dev` only (operator, 2026-12-09): only an item folder from an old Linux library has such an id. G15. |
| C16 | The folder name follows the title and the composer | `partitor rename ID` | Yes | **More** > **Name the files after the title** on the card runs `rename ID`. The page also asks it (`item.rename`) after a change of the title or the composer. G14. |
| C17 | Print a run log | `partitor log [which] [--tail N] [--list]` | Partial | The **Log** fold shows what partitor wrote during this visit, and **Save the Log** downloads it as a text file. No saved run logs and no list, by decision (operator, 2026-12-09). G12. |
| C18 | The version | `partitor --version` | Yes | The footer shows the version (`build.json`). |
| C19 | The help of the commands | `partitor --help`, `partitor CMD --help` | N/A | The page has no commands to describe. **help** in the footer opens the questions and answers of partitor.ca. `/dev` shows the text. |
| C20 | Self-test of the sandbox | `partitor --sandbox-check [--library]` | N/A | The browser is the sandbox: the engine has no access to the files of the computer and no network. |

### 1.2 Analysis and systems

| ID | Function | CLI | Status | Web app (musician page) |
|---|---|---|---|---|
| C21 | Analyse the source again | `partitor analyse ID`, menu key `a` | Yes | **Analyse the score again** (under **All commands**). The page shows the time first and asks (`analyse.again`). |
| C22 | Analyse and ask nothing; the open choices wait for the build | `partitor analyse ID --yes` | N/A | For scripts. On the page, **Stop** at a question also leaves the open choices for the build. |
| C23 | Analyse every item of the library | `partitor analyse --all` | Dev | `/dev` only (operator, 2026-12-09): the page analyses one piece at a time, and the engine says for each piece when a new analysis finds more on it (B10). G13. |
| C24 | Two systems that the analysis took apart are one system | `partitor analyse ID --join pP:N`; system answer `j` (`parts.staff_numbers` `join-below`) | Yes | **Join with the system below** in the form of a system. For a system that the analysis does not ask about: **Part names** > **Systems** > **Give the parts of this system again**, then **Join with the system below**. |
| C25 | Take a join back | `partitor analyse ID --unjoin pP:N`; names answer `unjoin pP:N` (`parts.names` `unjoin`) | Yes | **Part names** > **Systems** > **Joined systems** > **Take back the join**. The engine asks, then analyses again. |
| C67 | A system that the analysis took as one is two systems (the reverse of C24) | `partitor analyse ID --split pP:N`; names answer `split pP:N` (`parts.names` `split`) | Yes | **Part names** > **Systems** > **Split this system…** (a place below a staff of the system). The engine asks, then analyses again. |
| C68 | Take a split back | `partitor analyse ID --unsplit pP:N`; names answer `unsplit pP:N` (`parts.names` `unsplit`) | Yes | **Part names** > **Systems** > **Split systems** > **Take back the split**. The engine asks, then analyses again. |
| C26 | Leave a whole system out | `partitor analyse ID --drop pP.sN`; system answer `d` (`parts.staff_numbers` `drop-system`) | Yes | **Leave the whole system out** in the form of a system (it asks first). For another system: **Give the parts of this system again** first. |
| C27 | Put a system that was left out back | `partitor analyse ID --undrop pP.sN` | Yes | **Part names** > **Systems**: a system marked "(left out)" > **Give the parts of this system again** (`s pP.sN` puts it back). |
| C28 | Leave out the systems above a title | question `parts.drop_above` (yes or no) | Yes | Yes and No; the systems are framed on the proof. |
| C29 | Find the pieces of a PDF | `partitor pieces PDF`; pages answer `pieces` (`new.pages` `pieces`) | Yes | At the pages question of a new score: **Find the pieces of this PDF**, then a button a piece. Without a library (`pieces PDF` alone): `/dev`. |

### 1.3 Edit an item (saved, not built)

| ID | Function | CLI | Status | Web app (musician page) |
|---|---|---|---|---|
| C30 | Title, subtitle, composer, short composer | `partitor meta ID`, menu key `t` | Yes | **Title and composer**: the questions in plain words (`meta.title`, `meta.subtitle`, `meta.composer`, `meta.composer_short`). |
| C31 | Part names, parts not extracted, parts joined | `partitor parts ID`, menu key `p` | Yes | The **Part names** form (section 3.2). |
| C32 | Group scores | `partitor groups ID`, menu key `g` | Yes | The **Groups** form: **Change**, **Delete**, **Make the group**. |
| C33 | Bar numbers, rehearsal marks and tempo marks | `partitor bars ID`, menu key `b` | Yes | The forms **Validate the barlines** and **Bar numbers**, and taps on the proof (section 3.3). |
| C34 | Ambitus of the parts | menu key `k` | Yes | The **Ambitus** form (section 3.4). |
| C35 | Short names | menu key `h` | Yes | The form **Short names** (button **Short names of group staves**). |
| C36 | Paper and number of pages, of all parts or one | menu key `l [PART]` | Yes | **Paper and pages**: the part, then a button a paper and the pages field. |
| C37 | One step larger | `partitor expand ID [PART]`, menu key `e` | Yes | **Larger staff**, then the part. |
| C38 | One step smaller | `partitor contract ID [PART]`, menu key `c` | Yes | **Smaller staff**, then the part. |
| C39 | Settings as key=value, for all parts or one | `partitor set ID key=value`, `"Part:key=value"`, menu key `s` | Yes | The **Settings** form: **Settings for** all parts or one part, a row a key (section 4). |
| C40 | List the settings with their values and defaults | `partitor set ID` (no pairs) | Yes | The **Settings** form shows each key with its value and its range. |
| C41 | Cues of one part | `partitor cues ID [PART]`, menu key `u` | Yes | The form **Cues of** the part: its long rests, its cues with **Remove**, and **Add a cue** with every option (M46 to M48 under **More options**). |
| C42 | The same cue for several parts | `partitor cue ID ENTRY --parts P,Q` | Yes | **Also for these parts** in the cue form. One entry at a time. |
| C43 | Build after the edit | `--build` of `partitor expand`, `contract`, `bars`, `parts`, `groups`, `meta`, `cues`, `cue`, `set` | Yes | Two steps: the edit, then **Build the parts**. |

### 1.4 Build, page turns and proof

| ID | Function | CLI | Status | Web app (musician page) |
|---|---|---|---|---|
| C44 | Build every part | `partitor rebuild ID`, menu key `r` | Yes | **Build parts** on the card; **Build the parts** in the piece. |
| C45 | Build some parts or groups | `partitor rebuild ID PART`, menu answer `r 2 5` (`item.menu` `with-parts`) | Yes | **Build some parts…** (under **All commands**): tick the parts. |
| C46 | New page breaks from the saved systems | `partitor repage ID [PART]`, menu key `x` | Yes | **Page turns where the part rests**, and **Page turns where the part rests, some parts…**. |
| C47 | The page-turn table of the parts with a bad turn | `partitor plan ID`, menu key `f` | Yes | **Fit: paper, staff size, page turns**. The table shows under "partitor wrote". |
| C48 | The options of one part | `partitor plan ID PART`, menu answer `f PART` (`item.menu` `plan-table`) | Yes | **Fix page turns** in **Your parts**, or the fix of the problem "A page turn of a part comes while the part plays": the form **Page turns of** the part. The sizes that are too wide are one line under the table and the list (`plan.option` data `left_out`, 0.58.0). |
| C49 | Set an option of one part | `partitor plan ID PART N` | Yes | **Use this option** (`plan.option` `number`). |
| C50 | Show every option | `partitor plan ID PART --all` | Yes | **Page turns of** the part shows the default view (as built, the best of each paper), and **Show every option** the others (`plan.option` data `default`). G6. |
| C51 | Try a group that the item does not have | `partitor plan ID --group NAME=PARTS`, menu answer `f --group NAME=PARTS` (`item.menu` `plan-group`) | Yes | **Try as a group** in the **Groups** form: the item menu then shows the options of the trial group, read only; nothing is saved. **Keep this group** makes the group. G7, 0.60.0. |
| C52 | The pages of a built part and the turn after each | `partitor pages ID PART`, menu key `m` | Yes | The form **Pages of** the part. |
| C53 | Move the last systems of a page to the next page | `partitor pages ID PART --move PAGE=N` (`pages.move` `move`) | Yes | **Move the last systems to the next page**: a page and a number. |
| C54 | Bring the first systems of the next page up | `partitor pages ID PART --move PAGE=-N` | Yes | **Bring the first systems of the next page up** in **Pages of** the part: each page that has a next page with two systems or more; at most the systems of that page less one. The engine says when there is no room. G4. |
| C55 | Drop the manual page breaks and the pins of a part | `partitor pages ID PART --clear` (`pages.move` `clear`) | Yes | **Clear the manual page breaks** (it shows when a page has one). |
| C56 | Show the pages after a move, and save nothing | `partitor pages ID PART --dry-run` | N/A | Not on the page (operator, 2026-12-09): a move is an entry of **History of changes**, and **Take back** undoes it. G5. |
| C57 | Draw the proof again | `partitor proof ID` | Yes | **More** > **Draw the proof again** on the card runs `proof ID`; the proof column shows the new proof. G9. |
| C58 | The part PDFs | the files in `parts/` of the item folder | Yes | **Download parts**: one zip of all part PDFs, large-print copies included. There is no download of one part. |

### 1.5 Without a library (the work folder)

The work folder (`docs/OPERATING.md`, "The work folder (no library)") is for scripts and tests.
The musician page uses the library: `new` analyses the PDF and `rebuild` builds it.

| ID | Function | CLI | Status | Web app (musician page) |
|---|---|---|---|---|
| C59 | Analyse a PDF without the library | `partitor detect PDF` | Dev | In the library: **New score from a PDF…**. |
| C60 | The pages, part names, title, subtitle and composer of the analysis | `partitor detect PDF --pages --parts --title --subtitle --composer` | Dev | In the library: the questions of `new` and the **Part names** form. |
| C61 | Resolution of the analysis; text far above the first staff of a page | `partitor detect PDF --dpi --page-header-sp` | Dev | No library setting. `new` uses the defaults, on Linux too. |
| C62 | The output folder; overwrite a layout | `partitor detect PDF --out --force`, `partitor build PDF --out` | N/A | Work folder only. |
| C63 | Build the parts from `layout.yaml` | `partitor build PDF` | Dev | In the library: **Build parts**. |
| C64 | Layout options of the build | `partitor build PDF --paper --scale --gap --min-gap --page-count --min-staff-mm --max-staff-mm --ink --bar-numbers --bar-raise --bar-size --margin-top --margin-bottom --margin-side --gutter --duplex --large --title-page --rests --rest-bar` | Dev | In the library the same values are keys of the **Settings** form (section 4). |
| C65 | Least space between the ink of two systems | `partitor build PDF --clearance` | Dev | Not a library setting, on Linux too. |
| C66 | Build some pages or some parts | `partitor build PDF --pages --only NAME` | Dev | In the library: the pages question of `new`, and **Build some parts…**. |

## 2 Keys of the item menu

The page shows the keys as buttons in words (`MENU_WORDS`). **Build the parts** and **Back to
your pieces** stay in view; the others wait under **All commands**. A key that takes a part
(`l Trombones`) is sent alone: the engine then asks for the part (`part.pick`, `cues.part`).

| ID | Function | CLI | Status | Web app (musician page) |
|---|---|---|---|---|
| K01 | Title and composer | menu key `t` | Yes | **Title and composer** |
| K02 | Part names | menu key `p` | Yes | **Part names**; also the step button **Parts** |
| K03 | Bar numbers and marks | menu key `b` | Yes | **Bar numbers**; also the step button |
| K04 | Groups | menu key `g` | Yes | **Groups**; also the step button |
| K05 | Ambitus | menu key `k` | Yes | **Ambitus (lowest and highest note)** |
| K06 | Short names | menu key `h` | Yes | **Short names of group staves** |
| K07 | Layout: paper and pages | menu key `l` | Yes | **Paper and pages** |
| K08 | Larger staff size | menu key `e` | Yes | **Larger staff** |
| K09 | Smaller staff size | menu key `c` | Yes | **Smaller staff** |
| K10 | Set key=value | menu key `s` | Yes | **Settings** |
| K11 | Analyse again | menu key `a` | Yes | **Analyse the score again** |
| K12 | Review | menu key `v` | Yes | **Review the settings** |
| K13 | Open problems | menu key `o` (`item.menu` `key-o`) | Yes | Not a button: the problems always show. |
| K14 | Take back the last change, or change N | menu key `z`, `z N` (`item.menu` `key-z`, `take-back-n`) | Yes | **Take back the last change**, **Undo**, **History of changes** |
| K15 | Build, all parts or some | menu key `r`, `r PARTS` | Yes | **Build the parts**, **Build some parts…** |
| K16 | Cues | menu key `u` | Yes | **Cues: another voice above a rest** |
| K17 | Fit: paper, staff size, turns | menu key `f`, `f PART`, `f PART N` (`item.menu` `plan-table`, `plan-option`) | Yes | **Fit: paper, staff size, page turns**; the step button **Layout**; **Fix page turns**. The page sends `f PART`, then the number at `plan.option`. |
| K18 | Move page turns | menu key `m` | Yes | **Move page turns** |
| K19 | Repage: turns while resting | menu key `x`, `x PARTS` | Yes | **Page turns where the part rests**, and **Page turns where the part rests, some parts…** |
| K20 | Back to the library | Enter at the item menu | Yes | **Back to your pieces** |
| K21 | A key with a part after it | menu answer `l Trombones` (`item.menu` `with-part`) | Yes | The page sends the key alone; the engine asks for the part. |

## 3 Answers inside the menus

These rows are the answers that a menu or a question of the CLI takes: the commands of the bar
menu, the operations of the names question, the options of a cue. Each row names the question
key and the answer form of `lib/partitor/answers.py`. Note: one answer form can hold several
options. For example `cues.cue` `cue` matches every cue answer, with or without `size=`, so the
test of the question table does not see a missing option.

### 3.1 The parts of an uncertain system (`parts.staff_numbers`)

| ID | Function | CLI | Status | Web app (musician page) |
|---|---|---|---|---|
| M01 | A part number for each staff, top first; 0 leaves a staff out; the same number twice is one part on two staves | `1 2 0` (`numbers`) | Yes | A list a staff, the suggestion chosen; **leave this staff out**; **Accept the suggestion** or **Use these parts**. |
| M02 | Make a new part, then give its name | `n`, then the name (`new-part`; `parts.new_name` `name`) | Yes | **New part…** in the list, then **Add the part**. |
| M03 | Back to the system before | `b` (`back`) | Yes | **Back to the system before** |
| M04 | This system and the one below are one system | `j` (`join-below`) | Yes | **Join with the system below** |
| M05 | Leave the whole system out | `d` (`drop-system`) | Yes | **Leave the whole system out** |
| M06 | Stop; what is saved stays | `q` (`COMMON` `stop`) | Yes | **Stop for now** (also under **Part names** and the ambitus questions of a new score) |

### 3.2 Part names (`parts.names`)

| ID | Function | CLI | Status | Web app (musician page) |
|---|---|---|---|---|
| M07 | Give part N a new name | `N=name` (`rename`) | Yes | The name field of the part; **Save names**, **Done**. |
| M08 | Do not extract part N | `N=-` (`no-extract`) | Yes | Clear **extract**. |
| M09 | Extract part N again | `N=+` (`extract`) | Yes | Tick **extract**. |
| M10 | Part N goes into part M: one part on two staves | `N+M` (`join`) | Yes | **Same part as…** |
| M11 | Of a part on two staves or more, keep only staff k | `N/k`, `N/last` (`keep-staff`) | Yes | **Keep only staff…** |
| M12 | Take back a join of two systems | `unjoin pP:N` (`unjoin`) | Yes | **Take back the join** (C25). |
| M72 | Cut a system in two after a staff | `split pP:N` (`split`) | Yes | **Split this system…** (C67). |
| M73 | Take back a cut of a system | `unsplit pP:N` (`unsplit`) | Yes | **Take back the split** (C68). |
| M13 | Ask a system again after the names | `s pP.sN` (`ask-system`) | Yes | **Give the parts of this system again**. |
| M14 | Several changes in one answer | `1=Canto;3=-` | Yes | **Save names** sends all changes of the form in one answer. |
| M15 | A new name for each part, as a comma list | `A,T,B` (`all-names`) | Typed | The name fields do the same. |
| M16 | Another number of names: analyse again | a comma list with more or fewer names, then `parts.redetect` | Typed | Only a comma list in the "For experts" fold starts it; the yes/no then shows. The page adds a part with **New part…** (M02) and leaves one out with **extract** (M08). |

### 3.3 The bar menu (`bars.menu`) and the bar questions

| ID | Function | CLI | Status | Web app (musician page) |
|---|---|---|---|---|
| M17 | Remove a barline: two bars become one | `d S:B` (`delete-barline`) | Yes | Tap a barline on the proof; **Combine**; **No, remove it** for a doubtful barline. |
| M18 | Add a barline: a bar becomes two | `a S:B P` (`add-barline`) | Yes | Tap inside a bar (at the place of the tap); **Split** at a quarter, a third, the middle, two thirds or three quarters. |
| M19 | Take back the last add or remove of a system | `u S` (`undo`) | Yes | **Undo** in **Changes not saved**. |
| M20 | A doubtful barline is real | `r S:B` (`real`) | Yes | **Yes, it is real**; **Ask again** in **Confirmed barlines** takes it back. |
| M21 | Keep the printed numbers of a system | `k S` (`keep-printed`) | Yes | **Keep the printed numbers** |
| M22 | The first bar of a movement is a pickup, or not | `p S` (`pickup`) | Yes | **Pickup** under **First bar of a movement** |
| M23 | The first bar of a movement is an incipit, or not | `i S` (`incipit`) | Yes | **Incipit** |
| M24 | A bar after a repeat completes the bar before it | `s S:I` (`completes`) | Yes | **Count as one bar** (it shows when the score has a bar after a repeat sign). |
| M25 | The number of the first bar of a system | `f S=B` (`first-bar`) | Yes | **Number of a system**, **Set the number** |
| M26 | Rehearsal letters at these bars | `m B B` (`letters`) | Yes | **Rehearsal letters**, **Set the letters** |
| M70 | Add or remove a tempo mark at a bar | `t B TEXT`, `t B` (`tempo`) | Yes | **Tempo marks**: **Add the mark**, **Remove** |
| M27 | List the bars of a system | `b S` (`list`) | N/A | The proof shows the bars with their numbers. |
| M28 | Draw the proof with the changes | `v` (`draw`) | Yes | **Show changes on the proof** |
| M29 | Leave and save nothing | `x` (`leave`) | Yes | **Discard changes** (it asks first) |
| M30 | Save the changes and leave | Enter | Yes | **Save changes**, or **Done** when nothing changed |
| M31 | The bar questions after an analysis | `bars.remove_barline`, `bars.add_barline`, `bars.keep_printed`, `bars.split` (yes or no) | Yes | Yes and No, the place framed on the proof. A question whose count proves nothing has no default (0.45.0). |
| M32 | A short first bar: pickup, incipit or neither | `p`, `i`, `n` (`bars.pickup` `pickup`, `incipit`, `neither`) | Yes | **Pickup**, **Incipit**, **Neither**; the bar framed. |

### 3.4 Ambitus (`ambitus.check`, `ambitus.unread`, `ambitus.part`, `ambitus.value`)

| ID | Function | CLI | Status | Web app (musician page) |
|---|---|---|---|---|
| M33 | After an analysis: one doubtful side (lowest or highest note) of a part: use the range, give a range, or no ambitus | Enter (strikes the note in ring 1 when nothing supports it: the question and the card say so), `G3-E5`, `off` (`ambitus.check` `range`, `off`; `keep` is N/A on the web since 0.63.0: Enter takes the range as it is) | Yes | The form *Part: lowest note* (or *highest note*): a picture of the bar of each note in doubt, **Use** with the range (a note says when Use strikes ring 1), **Type a range…**, **No ambitus** (0.63.0). |
| M34 | After an analysis: read the ambitus from the notes | `auto`, `on` (`ambitus.check` `auto`) | N/A | The range of this question is read from the notes already. |
| M35 | Choose the part | the part number (`ambitus.part` `part`) | Yes | A row a part in the **Ambitus** form. |
| M36 | The lowest and the highest note | `C4-F5` (`ambitus.value` `range`) | Yes | The range field, **Set**, **Done**; **Use** the suggestion. |
| M37 | From the notes; also for a continuo part; no ambitus | `auto`, `on`, `off` (`ambitus.value`) | Yes | The list beside each range: by hand, from the notes, from the notes also for a continuo part, no ambitus. |
| M38 | The clef read for a part is right | `clef G2` (`ambitus.value` `clef`) | Yes | The fix of the clef problem sends it. The **Ambitus** form has no clef control. |
| M67 | A note in doubt is not a note: the next note takes its place | `x1` (`ambitus.check` `strike`) | Yes | **✕ Not a note** under its picture (0.63.0). |
| M68 | Take a strike back | `u1` (`ambitus.check` `unstrike`); `history --back` | Yes | **Undo** beside the struck note (0.63.0). |
| M69 | The notes on ledger lines of the piece are not read: type the ranges, use the ranges as read, or no ambitus | `k`, `keep`, `off`, Enter (`ambitus.unread` `type`, `keep`, `off`) | Yes | The form **Notes on ledger lines**: **Type the ranges**, **Use the ranges as read**, **No ambitus**, **Later** (0.63.0). The problem `ambitus.unread` (look) has the same three fixes. |

### 3.5 Groups, short names, layout and settings

| ID | Function | CLI | Status | Web app (musician page) |
|---|---|---|---|---|
| M39 | Make or change a group | `Low=2,3` (`groups.change` `make`) | Yes | Name, ticks, **Make the group**; **Change** fills the fields. |
| M40 | Delete a group | `Low=` (`groups.change` `delete`) | Yes | **Delete** |
| M41 | The short name of a part; back to the rule | the part (`short.part` `part`), then the text or `auto` (`short.value` `text`) | Yes | A field a part, **Set**, **By the rule**. |
| M42 | Choose a part for a key | the part (`part.pick` `part`) | Yes | A button a part. |
| M43 | The paper | `letter`, `a4`, `ledger` (`layout.paper` `paper`) | Yes | A button a paper. |
| M44 | The number of pages | `auto`, `3` (`layout.pages` `auto`, `pages`) | Yes | The text field. |
| M45 | Settings of all parts, or of one part | `gap=11`, `"Chor I:gap=12"` (`item.set` `pairs`, `part-pairs`) | Yes | **Save settings** (section 4). |

### 3.6 Cues (`cues.part`, `cues.cue`)

| ID | Function | CLI | Status | Web app (musician page) |
|---|---|---|---|---|
| M46 | Cue size, 0.3 to 1 | `size=0.5` | Yes | **More options** of the cue form: size. The page refuses a size out of range with the parser's words. G8. |
| M47 | The bar whose left barline meets the part's | `anchor=25` | Yes | **More options** of the cue form: a bar of the cue. G8. |
| M48 | No fit: move the whole cue sideways, note N over the first note of the part | `align=3` | Yes | **More options** of the cue form; the page refuses it with **fit to the bars** or a note for `sync`, in the parser's words. G8. |
| M49 | Choose the part for the cues | the part (`cues.part` `part`) | Yes | A button a part. |
| M50 | The voice of a part above a rest, at these bars | `3=97-98` (`cues.cue` `cue`) | Yes | **Cue from the part**, the bars, **Add the cue**. |
| M51 | A word at a bar | `"Tutti"=97` (`cues.cue` `word-cue`) | Yes | **a word (such as Tutti)** in the list, the word field. |
| M52 | Remove cue N | `d N` (`cues.cue` `remove`) | Yes | **Remove** |
| M53 | Fit the cue bars to the bars of the part | `fit` | Yes | **fit to the bars** |
| M54 | Note N over the first note of the part, with fit | `sync=3` | Yes | The field "note over the part's first note". |
| M55 | No clef; no name; another name | `noclef`, `nolabel`, `label=Text` | Yes | **no clef**, **no name**, the field **another name**. |
| M56 | The long rests of the part | the table of `partitor cues` | Yes | **Long rests**, **Cue in these bars**. |

### 3.7 New score, pages, plan, history and the common answers

| ID | Function | CLI | Status | Web app (musician page) |
|---|---|---|---|---|
| M57 | The pages of the score | Enter, `all`, `8-9`, `3` (`new.pages` `all`, `range`, `pages`) | Yes | The text field (empty: all pages), or a piece button (C29). |
| M58 | Title, subtitle, composer, short composer: a new score, and menu key `t` | `new.title`, `new.composer`, `new.composer_short`, `meta.title`, `meta.subtitle`, `meta.composer`, `meta.composer_short` (`text`) | Yes | The questions in plain words. |
| M59 | Build the parts now? | `new.build` (yes or no) | Yes | The open problems first, then Yes and No. No opens the piece. |
| M60 | Another number of names: analyse again? | `parts.redetect` (yes or no) | Yes | Yes and No (see M16 for how it starts). |
| M61 | Analyse again? | `analyse.again` (yes or no) | Yes | Yes and No. |
| M62 | Take the change back? | `history.back` (yes or no) | Yes | Yes and No. |
| M63 | Rename the folder after the title? | `item.rename` (yes or no) | Yes | Yes and No (C16). |
| M64 | Another answer to a yes/no question | any other text (`other`) | N/A | The page shows Yes and No only. |
| M65 | Set a page-turn option | the number of a row (`plan.option` `number`) | Yes | **Use this option** |
| M66 | Enter: the default answer | Enter (`COMMON` `enter`) | Yes | An empty field and **OK**, or the default button. |
| M71 | Take the last answer of a new score back; the question is asked again (1.0.0) | `<` (`COMMON` `back`) | Yes | **Back**, under the question, while the new score has an answer to take back. |

## 4 Settings

`partitor set ID key=value` and `"Part:key=value"`. On the page, the **Settings** form shows each
layout key as a list (a choice), a number field with its range, or a text field (`settings_data`).
**Settings for** chooses all parts or one part; one part shows the keys of `PART_SET_KEYS` only.

| ID | Key | One part | Status | Web app (musician page) |
|---|---|---|---|---|
| S01 | `title` | no | Yes | **Title and composer** (not in the **Settings** form) |
| S02 | `subtitle` | no | Yes | **Title and composer** |
| S03 | `composer` | no | Yes | **Title and composer** |
| S04 | `composer_short` | no | Yes | **Title and composer** |
| S05 | `pages` | yes | Yes | **Settings**; **Paper and pages** |
| S06 | `paper` | yes | Yes | **Settings**; **Paper and pages** |
| S07 | `gap` | yes | Yes | **Settings**; **Larger staff**, **Smaller staff** |
| S08 | `min_gap` | yes | Yes | **Settings** |
| S09 | `ink` | yes | Yes | **Settings** |
| S10 | `scale` | yes | Yes | **Settings** |
| S11 | `min_staff_mm` | yes | Yes | **Settings** |
| S12 | `max_staff_mm` | yes | Yes | **Settings** |
| S13 | `margin_top` | yes | Yes | **Settings** |
| S14 | `margin_bottom` | yes | Yes | **Settings** |
| S15 | `margin_side` | yes | Yes | **Settings** |
| S16 | `gutter` | yes | Yes | **Settings** |
| S17 | `binding` | yes | Yes | **Settings** |
| S18 | `duplex` | yes | Yes | **Settings** |
| S19 | `bar_numbers` | no | Yes | **Settings** |
| S20 | `bar_raise` | yes | Yes | **Settings** |
| S21 | `bar_size` | yes | Yes | **Settings** |
| S22 | `large` | no | Yes | **Settings** |
| S23 | `cutline` | no | Yes | **Settings** |
| S24 | `logo` | no | Yes | **Settings** has the key; **Logo on the parts** on the home screen gives or removes the logo file. G16. |
| S25 | `title_page` | yes | Yes | **Settings** |
| S26 | `group_gap` | yes | Yes | **Settings** (a text field) |
| S27 | `rests` | no | Yes | **Settings** |
| S28 | `rest_bar` | no | Yes | **Settings** |
| S29 | `turns` | yes | Yes | **Settings** |
| S30 | `breaks` | yes | Yes | **Settings** (a text field) |
| S31 | `foldouts` | yes | Yes | **Settings** |
| S32 | `foldside` | yes | Yes | **Settings** |
| S33 | `short` | yes (one part only) | Yes | **Short names** (menu key `h`), not the **Settings** form |
| S34 | `reflow`, `reflow_offer` (removed keys) | no | N/A | Removed in 0.39.0. `set` refuses them on both. |
| S35 | `ambitus` (piece: print the ranges read from the notes; 0.61.0) | no (one part: `Part:ambitus=`, menu `k`) | Yes | **Settings** (the form lists the key from `item.set`) |
| S36 | `page_header_sp` (piece: text above the top staff farther than this is a page header; 0.64.0) | no | Yes | **Settings** (a number field; the form lists the key from `item.set`) |
| S37 | `group_labels` | yes | Yes | **Settings** (the form lists the key from `item.set`; a group part: `all` on each system, `first` on the first system of a movement only, `none` no names; 1.0.0; a part's own value is a typed `set`) |
| S38 | `tacet` | yes | Yes | **Settings** (the form lists the key from `item.set`; `auto` prints the word Tacet for a movement of rests only, `off` keeps the systems of rests, a new piece has `auto`; 1.0.0); the problem has the fix "Keep the rests" (the same typed `set`) |
| S39 | `strip` | yes | Yes | **Settings** (the form lists the key from `item.set`); the page-turn options of a part offer **Lay the pages side by side** when no turn falls in a rest |
| S40 | `page_header_sp` and `ocr_languages` as library defaults (`set KEY=VALUE` with no piece id; `settings.yaml`; 1.0.0) | no | Dev | The page has no library settings form: a piece takes the value from its own **Settings** (S36). G19. |
| S41 | `ocr_languages` (piece: the languages of the text that the analysis reads; 1.0.0) | no | Yes | **Settings** (a check box for each language; the form lists the key from `item.set`); the browser carries the data of all five languages |

## 5 Linux platform: tools, sandbox and environment

| ID | Function | CLI | Status | Web app (musician page) |
|---|---|---|---|---|
| E01 | The wrapper: the engine as user `partitor` in a systemd sandbox, no network, a read-only system, limits of time, memory and processor | `bin/partitor` | N/A | The browser is the sandbox. A command has no time limit. |
| E02 | Set up the library: local folder or NAS, memory, logo | `bin/partitor-init` (`--yes`, `--no-install`, `--library`, `--smb-host`, `--smb-share`, `--memory`, `--logo`, `--out`) | N/A | No set-up: the worker makes `inbox` and `library` in the browser storage. |
| E03 | Install and check the installation | `bin/partitor-install` (`--check`, `--dry-run`, `--config`), `bin/partitor-quick-install` | N/A | No install: open the address. |
| E04 | The library folder | `PARTITOR_LIBRARY` | N/A | `/partitor` in the browser storage (IndexedDB; hook `default_library`). |
| E05 | Worker processes | `PARTITOR_JOBS` | N/A | Always 1 (C07). |
| E06 | Run log folder | `PARTITOR_LOG_DIR` | Partial | No saved run logs, by decision (operator, 2026-12-09); **Save the Log** downloads the Log of the visit. C17, G12. |
| E07 | A logo file for the parts | `PARTITOR_LOGO`, or `logo.png` in the library folder | N/A | A browser has no environment variables. `logo.png` of the library is S24: **Logo on the parts** writes `/partitor/logo.png`. G16. |
| E08 | Memory limit | `PARTITOR_MEMORY_MAX` | N/A | The hook `available_memory` gives 2 GiB; it only caps the job count. |
| E09 | Turn the page cache off | `PARTITOR_CACHE` | N/A | The cache is always on, at most 150 MiB for all pieces (`page.CACHE_LIMIT`). |
| E10 | Colour and progress text without a terminal | `PARTITOR_COLOR` | N/A | The page shows progress itself. |
| E11 | The font folder | `PARTITOR_FONTS` | N/A | The fonts are in `engine.zip`. |
| E12 | Pieces on one page of the library menu | `PARTITOR_LIST_PAGE` | N/A | The page shows every piece (C04). |
| E13 | Run the engine as root (tests) | `PARTITOR_ALLOW_ROOT` | N/A | No root in a browser. |
| E14 | Settings of the wrapper and the installers | `PARTITOR_CPU_WEIGHT`, `PARTITOR_IO_WEIGHT`, `PARTITOR_RUNTIME_MAX`, `PARTITOR_MENU_RUNTIME_MAX`, `PARTITOR_SMB_HOST`, `PARTITOR_SMB_SHARE`, `PARTITOR_NAS`, `PARTITOR_SHARE`, `PARTITOR_CRED_OWNER`, `PARTITOR_DEFAULTS`, `PARTITOR_ENGINE`, `PARTITOR_INIT`, `PARTITOR_INSTALL`, `PARTITOR_WRAPPER`, `PARTITOR_PREFIX`, `PARTITOR_ROOT`, `PARTITOR_STATE`, `PARTITOR_SVC_USER`, `PARTITOR_RUNUSER`, `PARTITOR_SYSTEMD_RUN`, `PARTITOR_SYSTEMCTL`, `PARTITOR_MEMINFO`, `PARTITOR_SKIP_SELFTEST`, `PARTITOR_TEST_NONROOT` | N/A | Linux tools only (E01 to E03). |
| E15 | Turn the Rust kernels off | `PARTITOR_KERNELS` | Yes | On Linux the kernels are optional (`platforms/linux/README.md`). In the web app they are on; `?kernels=0` in the address turns them off. The output is the same. |

## 6 How the engine works and what it makes

| ID | Function | CLI | Status | Web app (musician page) |
|---|---|---|---|---|
| B01 | Proof, parts, large-print copies, title page, fold-outs, multi-bar rests, cues | the engine | Yes | The same code. At the same library versions the output is equal (`platforms/browser/README.md`, "Limits"). |
| B02 | The same output as Linux on scans | the engine | Partial | The OCR (Tesseract 5.1.0 in tesseract.js-core; Linux 5.3.4 on Ubuntu 24.04, 5.5.0 on 26.04) and the numpy and OpenCV versions differ. The output can still differ on scans (staff labels); the known differences are listed in (`docs/BROWSER-INTERNALS.md`, "Limits in detail"). Work for the core and the pins, not for this table. |
| B03 | Stop a command while it runs | Ctrl-C (exit 130; a build that stops leaves `parts/` as it was) | Yes | **Stop** at the end of the status line while the engine works (Pyodide's interrupt buffer; the engine stops as at Ctrl-C, exit 130); at a question, the form's own **Stop**. A call into a library ends first: the page says "Stopping…". G2. |
| B04 | One command at a time on an item (item lock) | `fcntl` lock of the item | Yes | One tab of the browser runs partitor (the Web Lock `partitor-library`, `web/onetab.js`): a second tab waits, and **Use this tab anyway** moves partitor to it (the first tab stops as at a close). Without Web Locks the page starts as before. G3. |
| B05 | The time of an analysis before it starts; progress a page | the text before a step; the progress text | Yes | The time before a step, on the card ("Build parts: …"), and "Analysing page n of N" with a bar. |
| B06 | The page cache (pages analysed before) | `cache/` of the item | Yes | The same cache, at most 150 MiB; **Save zip** leaves it out. |
| B07 | Speed | parallel workers | Partial | On the 12-page scan on a server (1.8.0 and 1.8.1, one program): with one worker (median 70.3 s) 1.6 times the time of native with one job (43.9 s), and 3.3 times the time of native with 4 jobs (21.0 s); with two workers (45.8 s) about the same time as native with one job, and 2.2 times the time of native with 4 jobs. With the Rust kernels native takes 39.8 s and 15.8 s. Spreads: `docs/BROWSER-INTERNALS.md`. Two workers at most, only with 8 GB of memory and 8 processor threads or more, and only where the browser tells both (Chrome, Edge). |
| B08 | Copy an item folder; open it on another computer | copy the folder | Yes | **Save zip** and **Open a saved zip**; **Open a folder…** opens an item folder (also one of a Linux library). G17. **Save zip** leaves out the list of changes (`<id>-history.jsonl`, 0.58.0). |
| B09 | Open an item that a newer partitor saved | a warning; unknown settings stay in the file | Yes | The page shows the warning of the engine when it opens the zip. |
| B10 | Say that a new analysis finds more on a piece | a note before the item menu (`record.analyse_note`) | Yes | Above the problems of the item menu (`item.menu` data `notes`, with the warning that a newer partitor saved the piece). No version gives the note today (`record.DERIVED_SINCE` is empty). G18. |

## 7 Functions of the web app only

These help the work on a page. They change nothing in what the engine does, so the CLI does not
need them (the operator's rule: the same functions, another way of work).

| ID | Function | Web app (musician page) | On the CLI |
|---|---|---|---|
| W01 | Delete a piece | **More** > **Delete this piece…** (it offers **Save zip first**) | Delete the item folder by hand. |
| W02 | Keep a copy of a piece, and bring it back | **Save zip**, **Open a saved zip** | The folder is on the disk. |
| W03 | Continue after a reload | The journal (`web/journal.js`) and **Continue where you stopped?** | A stopped build leaves `parts/` as it was; run the command again. An interrupted new score goes on at its next question: open the piece, or `rebuild ID` (`journal.jsonl`, both sides). |
| W04 | Change bars by a tap on the proof | Tap a barline (remove) or inside a bar (split) | `d S:B`, `a S:B P` in the bar menu. |
| W05 | One problem at a time | **Later**, **Next problem**, **Show all problems again**, **Changed** and **Undo** | `partitor check`, menu key `o`. |
| W06 | The steps of the work with their state | **Steps**: **Score**, **Parts**, **Systems**, **Bars**, **Layout**, **Build**, **Check the parts**; a step with open problems opens its first one | The same seven lines (`Bars: 2 open`) at the top of `partitor check` and menu key `o`. |
| W10 | Part viewer: web only, the CLI opens the PDFs | **See the parts**: each built part page by page, with page turns, rests of several bars and cues marked | Open the PDFs of `parts/`; `partitor plan` for the page turns. |
| W07 | The place of a question framed on the proof | A frame and a scroll to it | The text names the place (`p1.s1`). |
| W08 | Plain words for codes | Clef names, "page 1, system 1", menu keys in words | Codes: `G2`, `p1.s1`, `t`. |
| W09 | The status of each piece at a glance | The status on each card; the main action of the newest piece | The `*` mark and the status in the menu. |

## 8 Differences by design

- **One job, no fork.** WebAssembly cannot fork: `--jobs`, `PARTITOR_JOBS` and the parallel
  processes do not apply (C07, E05). A second Web Worker does a part of the pages on a large computer (B07).
- **No install and no Linux sandbox.** The browser is the sandbox; the tools in `bin/` and their
  settings do not apply (C20, E01 to E03, E14).
- **The library is the browser storage.** No local folder, no NAS; **Save zip** keeps a copy
  (E04, W02).
- **Output for scripts.** JSON, `--yes`, `--help` and the work folder flow (`detect`, `build`) are
  for scripts and tests. `/dev` runs them (C10, C19, C22, C59 to C66).
- **One screen for the library.** A browser keeps few pieces, so the page shows them all, without
  pages (C04, E12).

## 9 Gaps

Impact: **High** = a musician can lose work or cannot finish a piece; **Medium** = a CLI path
that a musician needs from time to time; **Low** = rare, or another path does it. The decisions are
the operator's, 2026-12-09. A gap closed by a decision keeps its row here.

| Gap | Rows | What is missing | Impact | Decision | Outline of a fix |
|---|---|---|---|---|---|
| G1 | all | No test keeps this table complete. `test_browser_parity.py` checks the question table, and at the level of answer forms only (M46 to M48 pass it). | High | Build. Closed in 0.51.2 (`test_cli_web_parity.py`). | A test that reads the sources of "Scope and sources" and needs a row, with a status of the legend, for each command, option, menu key, answer form, cue option, setting and environment variable. |
| G2 | B03 | Stop a command that runs. | High | Build. Closed in 0.52.0. | A **Stop** button while the engine works: Pyodide's interrupt buffer (`setInterruptBuffer`) raises `KeyboardInterrupt`, which the engine handles as Ctrl-C. The journal and the resume offer must stay right. |
| G3 | B04 | A lock against two tabs. | High | Build, with an escape. Closed in 0.52.0. | One tab only, with the Web Locks API (`navigator.locks`). A second tab says that partitor is open in another tab and does not start the engine; **Use this tab anyway** takes the lock (`steal`), and the first tab then stops its engine, as when it closes. Without Web Locks the page starts as before. |
| G4 | C54 | Bring the first systems of the next page up. | Medium | Build. Closed in 0.53.0. | In the form **Pages of** the part: a control for a negative move, and the pages that it can apply to. |
| G5 | C56 | Show the pages after a move, save nothing. | Low | Closed by decision: not on the page (C56 N/A). | None. |
| G6 | C50 | Show every option of a part. | Medium | Build. Closed in 0.54.0. | `plan.option` data with every row and a mark for the rows of the default view; the page shows the default view with **Show every option**. The printed table stays as it is (G0). |
| G7 | C51 | Try a group that the item does not have. | Medium | Design first, then build (operator, 2026-12-10). Closed in 0.60.0. | A **Try as a group** in the **Groups** form or the plan form: an engine answer for `--group NAME=PARTS` in the item menu, then the table. |
| G8 | M46, M47, M48 | The cue options `size=`, `anchor=` and `align=`. | Low | Build. Closed in 0.53.0. | Fields in the cue form, with the rules of the parser (`align` without `fit` and `sync`). |
| G9 | C57 | Draw the proof again. | Medium | Build. Closed in 0.53.0. | **Draw the proof again** (under **All commands** or **More**) that runs `proof ID`. No engine change. |
| G10 | C13 | The history beyond the newest 20 changes. | Low | Build; if the full history is too large to send, C13 stays Partial with the measured size. Closed in 0.54.0 (about 100 bytes an entry: all are sent). | **Show all changes** in **History of changes**: all entries in the data, or a second answer that sends them. |
| G11 | C03, C05 | Find a piece by words. | Low | Build: the same fields as `list words`. Closed in 0.53.0. | A filter field above the cards (title, composer, part names, id), as `list words` matches. |
| G12 | C17, E06 | A run log to send with a problem report. | Low | **Save the Log** only; no saved run logs. Closed in 0.53.0 (C17 and E06 stay Partial by decision). | **Save the Log** (a text file of the **Log** fold). |
| G13 | C23 | Analyse every piece again (after an update). | Low | Closed by decision: `/dev` only (C23 Dev). | None. |
| G14 | C16 | Rename the folder of a piece later. | Low | Build. Closed in 0.53.0. | **Name the files after the title** under **More**, which runs `rename ID`. |
| G15 | C15 | A new id for an old YYYY-NNN item. | Low | Closed by decision: `/dev` only (C15 Dev). | None. |
| G16 | S24, E07 | A logo on the parts. | Low | Build. Closed in 0.53.0. | A control to give and remove a PNG as `logo.png` in the browser library (`/partitor/logo.png`, beside `inbox` and `library`, where `library.library_logo` finds it). |
| G17 | B08 | Open an item folder that is not a zip. | Low | Build. Closed in 0.53.0. | **Open a folder…** on the musician page, as on `/dev` (`import_item` takes folders already). |
| G18 | B10 | The notes that the CLI gives before the item menu, such as "a new analysis finds more". | Low | Build. Closed in 0.54.0. | The item menu data carries the notes (the printed text of the CLI stays the same); the page shows them above the problems. |
| G19 | S40 | The library defaults (`set KEY=VALUE` with no piece id). | Low | Closed by decision: `/dev` only (S40 Dev; 1.0.0). | None. A piece has its own value in **Settings**. |

## 10 Keep this table current

- A change that adds, removes or renames a command, an option, a menu key, an answer form, a cue
  option, a setting or an environment variable updates this table in the same commit. So does a
  change of the musician page that adds or removes a path to a function.
- A row keeps its ID. Update the counts of "Summary" and the date of "Checked against".
- The table has no version column (operator, 2026-12-09). When a row changes its status, the
  CHANGELOG entry of that release names the row ID (for example "C57: Yes"), and section 9 says
  "closed in X.Y.Z". `git log --grep C57` then gives the history of a row.
- `platforms/browser/tests/test_cli_web_parity.py` checks this table (G1, closed in 0.51.2). It
  reads the inventory from the code (the sources of "Scope and sources") and fails when an item
  has no row, a status is not a word of the legend, an ID is used twice, the counts of "Summary"
  differ from the rows, the "One part" column differs from `PART_SET_KEYS`, a gap names a row
  that does not exist, or a **bold** control name of a Yes, Typed or Partial row is not text of
  the page. `tools/doc-gate.sh` runs it, so a docs-only change cannot break the table.
