<!-- SPDX-License-Identifier: AGPL-3.0-or-later -->
<!-- Copyright (C) 2026 Nathan Wilkes -->
# Changelog

Format: [SemVer](https://semver.org). Entries list user-visible changes. The
engine file (`lib/partitor-engine`) keeps the detailed history of the private
development line (0.1.0 to 0.3.0-dev.42) in its header comment.

## [Unreleased]

## 1.9.1 — 2026-12-30

One defect of the web app fixed. The engine is the same as in 1.9.0: the parts do not change, and no piece is analysed again.

### Changed
- Internal: the code that turns the forms of the web app into answers is in a file of its own (`platforms/browser/web/forms.js`). New tests type and click in the real page, with the real menus of the engine behind it, and check the saved piece. The page looks and works as before.

### Fixed
- Web app, **New part…** for a staff: when partitor refused the name (another part has it) and you gave a second name, the list of that staff showed the old part with the first name. Now it shows the new part.

## 1.9.0 — 2026-12-30

Six defects fixed, and one new value of a setting (`scale=auto`; therefore MINOR). A part can change where a rest line follows a double barline, where a fingering 5 or 0 stands above the top staff, and on a page with two staff sizes. All other parts stay the same.

### Added
- `partitor set ID scale=auto` (also for one part: `PART:scale=auto`) takes the setting back to its default, as `pages=auto` does. Before, a scale once set could not be cleared.

### Changed
- After the update partitor analyses the pages of each piece once more, when you open or build it. Your answers and edits stay.

### Fixed
- A rest line after a double barline: a note or a rest of another staff could be copied to its start as if it were a time signature. Now a sign counts only when it has no stem, is no rest, and stands on at least half of the other staves. More real time signatures are found too, for example a 3/2 close to the barline.
- A fingering 5 above the top staff was read as the printed bar number 5, and the build stopped with a question about the bar numbers, or counted them wrong. Now a 5 inside a system counts only where bar 5 can be, or when another printed number agrees. A fingering 0 at the start of a system was read as bar number 0 and left out of the part. The fingerings stay in the parts.
- When partitor analyses a piece again, it writes the score file once, with your part names, groups, cues, and settings in it. Before, a stop at the wrong moment (a crash, no power) could lose them. The history of the piece no longer gets a "saved: settings" line from it when you changed nothing.
- A page with two staff sizes, where staves of the other size stand inside a system: the printed bar numbers, the tempo mark, the title, and the start of a movement above that system were lost or went to another system.

## 1.8.4 — 2026-12-30

Two fixes for scores with a part on two staves and for joined parts (PATCH: no new command, option, key, or file). All other parts stay the same.

### Changed
- After the update partitor analyses the pages of each piece once more, when you open or build it. Your answers and edits stay.
- Docs, after a check of every page against 1.8.3: `docs/KNOWN-LIMITS.md` names one more limit (a fingering 5 above the top staff) and no longer says that a new piece prints no ambitus. `docs/DESIGN.md` says that cues follow a rename, which printed numbers count inside a system, and how the text of turned pages is read. Small additions in `docs/INSTALL.md`, `docs/OPERATING.md`, and the advanced guides.
- Tools: the check of the printed pages (`tools/g0_golden.py`) has four more cases: a part on two staves, cues, a build of some parts only, and a page that is stored turned.

### Fixed
- The ambitus of a part on two staves (piano, harp): the clefs of its staves were mixed up, so its lowest and highest notes could be wrong. The next build of the piece corrects the range. A range that you typed stays.
- `partitor parts`: when you join a part to another one, its own layout settings go with it. Before, a part that got the same name later also got those settings.

## 1.8.3 — 2026-12-30

Fixes from a full review of the code (PATCH: no new command, option, key, or file). Most parts stay the same. A part can change when you build only some of the parts, when a part on two staves stands in a group score, at a cue or a joined rest, and when the PDF has turned pages or a fingering 0 above the staff.

### Changed
- After the update partitor analyses the pages of each piece once more, when you open or build it. Your answers and edits stay.

### Fixed
- `rebuild ID PART...` with only some parts: a part no longer loses a tempo mark or a title that another part of the same build prints above its own staff.
- `rebuild ID PART...` with only some parts: the rest of a part keeps the new time signature after a double or final barline, as in a build of all parts.
- A full disk or a crash while partitor writes `score.yaml` in an analysis, or when it continues an unfinished `new`, no longer cuts the file. The old file stays, with all your answers.
- After a crash or a full disk, the list of changes (`<id>-history.jsonl`) and the answers of an unfinished `new` go on in a new line. The first change or answer after the crash was lost, and a damaged byte in the list stopped the menu of the piece.
- Cues: when you rename a part or join two parts, their cues get the new name. Before, the next build left them out and `partitor cues` dropped them.
- `partitor parts`: keeping one staff of a part (`N/k`), a new answer for a system, and a rename followed by `q` mark the piece as changed, so that you see that it must be built again.
- `cue --parts 4` and the part list of `cues` took the number of a part without counting the parts that are not extracted, so the cue could go to another part. The number is the number of the part file now, as in every other command.
- Menu: the line `* = work pending` stands under the list when a piece on the screen has the mark. It looked at the first page only, also when another page was shown, and not at the recent pieces.
- One score.yaml that is not UTF-8 or holds no keys stopped `partitor list` and the menu, so no other piece could be reached. The piece is shown as `score.yaml cannot be read`, and a command on it names the file and the reason.
- The ambitus menu (menu key `k`) takes the lock of the piece, as every command that changes it does. An answer about a doubtful note was saved over a change that a second terminal made in the meantime.
- Vector scores whose PDF pages are stored turned (`/Rotate`): texts are read from the PDF at the right place. A title could be lost.
- A fingering 0 (open string) above the first system no longer counts as a printed bar number. It moved the bar numbers of the piece by one to three. Analyse the piece again to correct it.
- Group scores with a part on two staves (piano, harp): the systems stood too far apart, up to twice the right distance. A new build uses the right gap, so more systems can fit on a page.
- Cues: a cue with `anchor=` on its own first bar, in a bar where the part rests, was lost or stood over another bar. It now stands over the right bar.
- The count of a multi-bar rest inside a line keeps its place free also when the staff of a scan is a pixel or two off its measured row: the line above could come down onto the digits, and a tempo mark could stand on them. Such a line can get a little more room.
- Server, Linux: Ctrl-C, or a closed terminal, stops the run. Before, it ended only the front end: the build went on in the background, held the piece, and replaced `parts/`.
- Web page, ambitus form: **Done** closed the form when the engine refused a range, with no word. The form stays, with the reason and every range that was typed.
- Web page: **Show proof** and **Continue** of the newest piece showed no proof after a start of the page, because the start looked for it before the package that draws it was loaded.
- The name of a new part (answer `n` to the question of a system) can no longer be `-`: that sign stands for a staff that is left out, so the staff was left out without a word.
- Web page: after an unexpected error of a command, a reload during the next command lost the work of the failed one. The library goes into the storage of the browser after an error too.
- Web page, **Open a zip**: a zip with a damaged entry, a password, or an unknown packing method is refused with its reason. It gave "Something went wrong".
- Part viewer of the web page: a cue without a name, or a word at a bar, moved the names of the later cues of the line by one.
- A picture of the check pages that cannot be written stops with the error. Before, the proof had no pages and nothing said why; on Windows, a path with letters outside the code page of the system could do that.
- Menu answer `f --group NAME=PARTS`, and **Try as a group** of the web page: a group name with a space stopped the trial with "unrecognized arguments".
- `partitor-install`: after an upgrade of Python the bytecode of the old version counted as current, so each command compiled the package again. The check takes the files of the Python in the venv only.
- `deploy-browser.sh --help` left out its last lines (`--dry-run` and the exit codes).
- `THIRD-PARTY.txt` of the web page did not name `kernels.js`, `kernels.wasm`, `help.json`, and `site-pyc.zip`.
- `tools/bench-web.sh --workers 2` stopped with a TypeError on Node 20.0 to 20.10, which it accepts.

## 1.8.2 — 2026-12-24

New speed figures for Linux and the web app, measured on a small server. No change of the program.

### Changed
- Help, "Is the web app slower than partitor on Linux?", and `platforms/browser/README.md`: a 12-page scan takes about 45 seconds on Linux with 1 job and about 20 seconds with 4 jobs (1.7.0: about 2 minutes and about 1 minute). With the optional Rust kernels it takes about 40 seconds and about 16 seconds. The times of the web app stay: about 45 seconds with two pages at once, and about 1 minute 10 seconds with one page after another.
- README and `platforms/linux/README.md`: the time with and without the Rust kernels.
- `docs/BROWSER-INTERNALS.md`: the table of the server runs of 1.8.0 and 1.8.1, and a table of the older versions. `docs/CLI-WEB-PARITY.md` (B07), `docs/KNOWN-LIMITS.md`, and `docs/DESIGN.md` §12.6 name the new figures.

## 1.8.1 — 2026-12-24

A correction of the install text for the optional Rust compiler. No change of the program.

### Fixed
- README, "Quick start (Ubuntu)": the command that installs the Rust compiler is short enough to read in full. The package for Ubuntu 24.04 and the download sizes are in the text below it.

## 1.8.0 — 2026-12-24

Linux can use the Rust kernels of the web app. The parts do not change.

### Added
- Linux: `partitor-install` builds the Rust kernels of the web app for this computer when it finds `cargo` 1.88 or later (`sudo apt install cargo`; Ubuntu 24.04: `cargo-1.91`). They make the analysis of scans faster; the output is the same. They are optional: without cargo the installer gives a `WARN` line, and partitor works as before (`platforms/linux/README.md`; the quick start of the README and `docs/INSTALL.md` name the command).
- Setting `PARTITOR_KERNELS=0` in `/etc/default/partitor`: do not build or use the kernels.
- `partitor --sandbox-check` has a line `kernels`: `Rust` when a kernel runs in the sandbox, or `none (OpenCV and numpy, the same output)`.

### Changed
- For developers: the browser pack and the new Linux pack (`platforms/linux/`) use the same checked functions for the kernel hooks, `lib/partitor/kernelcalls.py` (`docs/DESIGN.md` §12.6). The hook API stays 10.

## 1.7.5 — 2026-12-24

Linux, Windows, and macOS read the text of a scan faster. The parts do not change.

### Changed
- partitor starts Tesseract once for a group of lines (the headings, the staff names, the bar numbers of a system), not once for each line. With 1.7.4, a 2-page scan with one job takes about 40 % of the time of 1.7.3 on a laptop. The web app is not affected: its Tesseract does not start again for each line.
- After the update partitor analyses the pages of each piece once more, when you open or build it. Your answers and edits stay.

## 1.7.4 — 2026-12-24

Linux, Windows, and macOS analyse scanned pages faster. The parts do not change.

### Changed
- The page analysis is faster: a 2-page scan with one job took about half the time on a laptop. The program now uses the methods of the web app's compiled steps in plain numpy: straightening a page, finding the ink, and the search for the clefs. The output is the same. A browser without WebAssembly SIMD gains too.
- The memory peak of an analysis is lower (507 MB instead of 660 MB for that scan).
- After the update partitor analyses the pages of each piece once more, when you open or build it. Your answers and edits stay.

### Added
- For developers: the module `npkernels`, the numpy form of the kernels `rotate`, `dewarp`, `binarize`, and `clef_screen` (`docs/DESIGN.md` §12.6). The engine sets `OPENBLAS_NUM_THREADS=1` when it is not set.

## 1.7.3 — 2026-12-24

A fix of a measuring tool for developers. No change of the program or its output.

### Added
- `tools/bench-web.sh --workers 1|2`: the speed of the web engine with one worker (the default) or with two. The header has a line `# workers:`, the fourth field of a row gives the workers (it was always 1), and with two workers each `# run` line names the pages that the helper did. `PARTITOR_TWO=ready` in the environment still works; the option wins.

### Fixed
- `tools/bench-web-bundle.sh`: a bundle can measure two workers. Before, it stopped with "Cannot find module": the helper of the runner was not packed, and the runner looked for `pool.js` outside the folder of the bundle. The script also stops when a file for two workers is missing.
- `tools/bench-web.sh`: with two workers, a helper that did no page is a failed run with a message. Before, the time of one worker came out as the time of two. A scan with fewer than 3 pages uses one worker by design; the message says so.

## 1.7.2 — 2026-12-23

A button to stop on each form of the web app. No change of output.

### Fixed
- Web app: the forms **Part names** and the two ambitus questions of a new score had no button to stop, but the guide says that each question has one. They have **Stop for now** now. What partitor saved stays, and **Continue** on the card goes on.

## 1.7.1 — 2026-12-23

The speed figures of 1.7.0 in the help and the documents. No change of the program.

### Changed
- Help, "Is the web app slower than partitor on Linux?": the time with two pages at once, about 45 seconds for a 12-page scan on a small server.
- Docs: speed figures of 1.7.0 on the server, 12-page scan: the web engine 70.2 s with one worker and 46.2 s with two (1.52 times as fast), Linux 118.1 s with 1 job and 60.6 s with 4 jobs.

## 1.7.0 — 2026-12-23

The web app analyses two pages at once on a large computer, and several fixes. No change of output: the item is the same with one worker and with two.

### Added
- Web app: two workers analyse the pages of a score of 3 pages or more, on a computer with 8 GB of memory or more and 8 processor threads or more, in a browser that tells the page both numbers (Chrome, Edge). A second Web Worker (the helper) takes the next free page. The item is the same bytes with one worker and with two. A helper that fails or is silent costs time only: the first worker does its pages. `?workers=1` and `?workers=2` in the address switch it off and on.
- Hook `page_pool` (hook API 10): a platform that cannot fork can analyse the pages before the page loop of `detect` and `build`. Linux: `None`, no change.

### Changed
- Help, "Is the web app slower than partitor on Linux?": the figures of 1.6.0, and the two workers.
- Docs: speed figures of 1.6.0 on the server, 12-page scan: the web engine 69.8 s (102.3 s with 1.3.0), Linux 118.1 s with 1 job and 59.7 s with 4 jobs. The factor for a browser without WebAssembly SIMD is no longer given as a number: it was measured with 1.3.0 only.

### Fixed
- Web app: a page that opens in the moment when a new version goes online could get files of two versions, and then fail in any way. The worker now compares the build token and the sum of `engine.zip` before it starts the engine, and the page loads again (three times at most).
- Web app: after **Stop** at a question the page said "Finished". It says "Stopped" now.
- Web app: the choice of one piece of a PDF with several pieces ended the work ahead with `(work ahead stopped: EmptyFileError)` in the Log (since 1.6.0). The analysis was right, but later than possible.
- Web app: the progress bar does not go back to page 1 for pages that come from the saved analysis.
- Help, "Is there a Windows version?": the link goes to the Windows section of the download page.
- Test `test_journal` (`TerminalTest`): on a busy computer the test sent its keys before the program asked. It now looks whether the program waits for input.
- `platforms/browser/README.md`: the first visit downloads about 58 MiB (it said 56 MiB; the compiled standard library of 1.5.0 adds 1.7 MiB).

## 1.6.0 — 2026-12-23

The web app works while it waits for the page range of a new score. No change of output: the item is the same with and without this work.

### Added
- Web app: while `new` waits for the answer to "which pages", it analyses page 1, page 2, and so on. After the answer those pages are ready (Log: `analysis cache: N of M page(s) found`). One scan page in Node on a laptop: 13.8 to 18.2 s from the answer to the proof before, 1.1 s when the answer took 20 s. An answer that leaves out the page in work stops that page within 0.8 s.
- `stagecache.AHEAD`: a platform pack can give pages that it analysed before the item folder was there. Empty on Linux.

### Changed
- Web app: the first two pictures of a new score come with the question, the others one by one after it. Before, all pictures were drawn first (about 0.1 s a page).

### Fixed
- Web app: `partitorAsk` without a page gave `null`, which Pyodide 0.29 does not turn into `None`; the question read it as the answer `jsnull`. Now it is the end of the input, as documented. The page always sends its memory first, so no user met this.

## 1.5.0 — 2026-12-23

A faster start and a faster analysis in the web app. No change of output: every output file is the same bytes as with 1.4.0, in the web app and on Linux.

### Added
- Hook and kernel `binarize`: the ink mask of `vision.binarize` with whole-number window sums. Pyodide, one call on a scanned page: 0.43 s to 0.10 s (three calls a page).
- Hook and kernel `divide`: the last step of `vision.flatten` from a table of the 65,536 pairs of grey and background, 0.16 s to 0.02 s a page.

### Changed
- Clef screen kernel (`clef_scores`): no blur per candidate. The score is computed from one image a call and one matrix a template (a quadratic form). The kernel takes 20 % of the time it took (1,244 captured calls, 23.0 s to 4.5 s, native); the error stays 3.1e-7 at most, 0 wrong choices, 0 safety-net fallbacks.
- Clef search with the kernels: the exact score is computed only for the labels that can win (`accel.LabelScores`), 104 instead of 1,067 exact scores on a 2-page scan. The choice is the same as that of the full search. Linux computes every candidate, as before.
- Analysis, Linux too: `_paint_owners` cuts at the window once a system, not once a staff; `_gate_discards` and `_finish_discard` look only at the discarded pixels.
- Whole runs in Node, same laptop, old and new alternated: `detect` of a 2-page scan with the start 30 to 33 s with 1.4.0, 19 to 20 s now.
- `hooks.API` 9 (the Windows and browser packs, too).
- Every piece analyses its pages again once (the analysis code changed).
- `MIN_TESTS` 2465 to 2485.
- Web app: a faster start. The Python standard library comes as compiled files (the ones that the Pyodide project publishes for the same release), so the start does not compile it. Headless Chromium on one laptop, old and new alternated, 3 runs each: the page is ready after 1.4 to 1.5 s instead of 3.8 to 4.7 s, and everything is loaded after 3.9 to 4.1 s instead of 6.7 to 7.2 s. The first visit downloads 1.7 MiB more (about 58 MiB).
- Web app: after the start, the worker does the first steps of an analysis (image libraries, engine modules, cache key, music font) before a command asks for them, so the first analysis starts sooner. A command that already waits goes first.
- `build-browser.py`: a download in `manifest.json` may have `"deflate": true` (a `.zip` file that the build packs again with compression).

## 1.4.0 — 2026-12-22

Cleaner parts: `rit.`, `rall.`, and `accel.` stand in every part, and the parts no longer print publisher lines or pieces of the system bracket.

### Added
- Gradual tempo changes go into every part, as the other tempo marks do: `rit.`, `ritard.`, `ritardando`, `riten.`, `ritenuto`, `rall.`, `rallentando`, `accel.`, `accelerando`, `allargando`, and `stringendo`, also with a modifier ("poco rit."). A part whose own staff prints the mark gets no second copy, also when the two printings differ ("rit." and "ritard."). A short form counts only with its full stop, because "rit" is a syllable, too. A gradual change starts no movement, and the bar numbers go on. Before, such a mark stood only in the part of the staff that prints it. Page 1 of the proof no longer says that rit. and accel. are not copied.

### Changed
- Web app: the deskew of a page (kernel `rotate`) takes about half the time. The pixels are the same.
- Every piece analyses its pages again once (the analysis code changed).
- Internal: seven passes of `ownership.analyse_page` (title, system window, paint, staff names, start barline, bar numbers, repeat signs) are functions of their own. No output changes.
- Module `bars` is level 1 (it asks `tempo` for a gradual change).
- `MIN_TESTS` 2445 to 2465.

### Fixed
- Footer: "All rights reserved", "Printed in ...", and a publisher's plate number alone ("E.M. Nr. 2093") 4 to 6 spaces below the last staff are footer text. Before, they were printed under the last system of each page in the part of the lowest staff.
- A title above the first staff of a page keeps all its words. Before, a word with a voice letter of the staff right under it went to the staff ("Dixit" of "Dixit Dominus"), and the parts printed the title without it.
- The stroke of the system bracket left of the clef, with a hook above or below the staff that is joined to it, is no longer printed in the parts.
- `tools/g0_golden.py check`: a corpus page whose PDF is missing counts as a difference ("not checked") when the golden set holds it. Before, the check skipped it and reported 0 differences, so it passed with nothing checked.
- `tools/bench-web.sh`: the header line `# web:` gives the kernels of the run. With `PARTITOR_KERNELS=off` it says "kernels off"; before, it always gave the value of the build.
- Test of `tools/build-operator-doc.py` (missing module): it passes also when the tests run with a relative path to Python (`../venv/bin/python`).

## 1.3.1 — 2026-12-21

Web speed figures of 1.3.0, measured on the server. No change of output (PATCH: text only).

### Changed
- Web speed: the times of the 12-page scan on the small server (Intel i3-N300) are those of 1.3.0 (`tools/bench-web.sh` and `tools/bench-detect.sh`, 3 runs each, load below 1): web engine 100.4 to 103.3 s for `detect` (median 102.3 s), native Linux 117.6 to 119.6 s with 1 job (median 119.3 s) and 58.8 to 63.0 s with 4 jobs (median 60.6 s). The web app now takes about 0.9 times the time of Linux with one job (it was 1.2 to 1.3 times with 1.2.2), and about 1.7 times the time of Linux with 4 jobs (it was about 2.5).
- FAQ `general.web-speed`: the title is "Is the web app slower than partitor on Linux?"; the table gives about 1¾ minutes (web), 2 minutes (Linux, 1 job), and 1 minute (Linux, 4 jobs); "the four heaviest image steps" is now "the heaviest image steps" (1.3.0 has six kernel hooks). A browser without WebAssembly SIMD takes about 3 times as long, not "up to twice as long": on the server the web engine with kernels off (the code that runs without SIMD) took 312.9 to 314.6 s (median 314.3 s), 3.1 times the time with kernels. `lib/partitor/help.json` rebuilt (46 entries).
- `platforms/browser/README.md` (shown on the Download page): the limit "Slow" is now "One core", with the 1.3.0 times. `docs/BROWSER-INTERNALS.md`: a table of the 1.3.0 server runs, kernels off included; the 1.2.1 and 1.2.2 server figures stay as one sentence for comparison; the laptop figures are marked as not public. `docs/CLI-WEB-PARITY.md` B07 and `docs/KNOWN-LIMITS.md` follow.

## 1.3.0 — 2026-12-21

A faster web app: two new kernel hooks (`dewarp`, `components`; `hooks.API` 8), rectangle morphology in the kernel, a faster clef screen, and fewer copies between Python and the kernels. No change of output: every output file is the same bytes as with 1.2.6, in the web app and on Linux. Linux runs the same code as before (the hooks give `None`).

### Added
- Hook and kernel `dewarp`: the `np.interp` column loop of `vision.dewarp` and the resampling in one call. For each row the kernel finds the interval of the track rows once and uses the formula of `np.interp` in float64 without fused operations, so the bits are those of numpy (tests in Pyodide against numpy 2.2.5: rows outside the tracks, tracks on whole rows, 1 and 2 tracks, large and tiny slopes). Pyodide, the 2 pages of a scan: 0.79 s and 0.74 s to 0.23 s each.
- Hook and kernel `components`: `cv2.connectedComponentsWithStats` with the bytes of OpenCV 4.11 (labels, stats, centroids). The label order was found by tests: with 8-connectivity the first 2 x 2 block of a component in raster order, with 4-connectivity its first pixel. The kernel labels the runs of each row. Used by `analyse_page`, `clef.note_steps`, `clef._rest_bars`, and `header_titles` through `accel.components`. Pyodide: 2.0 s to 0.38 s for these calls of a 2-page scan; 0 differences on 10,010 random masks and on the 377 masks of a real scan.

### Changed
- Rectangle morphology goes through `accel.morph_ex` to the kernel: the 9 x 1 close of `note_steps` (0.53 s to 0.25 s), the 5 x 1 open of `_rest_bars` (0.35 s to 0.17 s), and the page dilate of `header_titles` (0.79 s to 0.08 s). On Linux `morph_ex` is the same cv2 call (a test shows that `morphologyEx(MORPH_DILATE)` gives the bytes of `cv2.dilate`).
- Clef screen kernel (`clef_scores`): the horizontal blur of a candidate works on the runs of each row, and the vertical blur takes only the taps that meet a row with ink. Pyodide, the 93 calls of a 2-page scan: about 5.5 s to 4.0 s. The approximate scores keep their error (3.0e-7 at most on 12 sets of real calls; the shortlist picks the same candidates, 0 safety-net fallbacks).
- The browser pack passes numpy arrays to `kernels.js` as they are (read through `getBuffer`) and receives an image answer in a numpy array: one copy each way instead of four. `morph` calls of the clef window 0.77 s to 0.58 s; `rotate` about 0.03 s less a page.
- Whole runs, same laptop: a 2-page scan in Node (Pyodide, kernels on) 46 s with 1.2.6 and about 55 s with 1.2.5, now 39 s; a 12-page scan 290 s with 1.2.5, now 178 s. Native Linux with 1 job: not slower (medians 37.5 s with 1.2.5, 35.3 s now; noisy runs). The server figures of the FAQ and the browser pages stay (measured with 1.2.2 and 1.2.1).
- `hooks.API` 8 (the Windows and browser packs too). DESIGN §12.6, `kernels/README.md`, `docs/BROWSER-INTERNALS.md`, and `docs/ARCHITECTURE.md` describe the six kernel hooks.
- Tests: Rust tests of `dewarp` and `components` (flood fill and order rule); native tests against cv2 and the numpy loop; Pyodide checks against cv2 4.11 and numpy (rectangles, `dewarp`, `components`); pack tests of the new hooks. `MIN_TESTS` 2436 to 2445.

## 1.2.6 — 2026-12-21

A faster page analysis, in the web app and on Linux. No change of output: `layout.yaml`, the preview, and every output file are the same bytes as with 1.2.5 (PATCH: no new key, file, or command).

### Changed
- Page analysis: the loops over connected components of `ownership.analyse_page` (the first owner of each component, the labels above a staff, the bar-number zone, the word test, the repeat dots), `word_starts` and `mark_bracket_tip` test numpy columns of `stats` with the same comparisons and dtypes; only the branches that need it run in Python, in component order. Time of these parts on the inputs of a 2-page scan, Pyodide (median of 9 runs): first owner 1.5 s to 0.01 s, labels above a staff 1.6 s to 0.01 s, bar-number zone 0.32 s to under 0.01 s, word test 0.32 s to under 0.01 s, repeat dots 0.25 s to under 0.01 s, `word_starts` 0.18 s to 0.01 s, `mark_bracket_tip` 0.41 s to under 0.01 s.
- `np.isin` on a label image is one look-up in a table of the labels (`accel.label_mask`): 0.94 s to 0.70 s in Pyodide for the 9 calls on whole pages. Linux keeps its speed (0.24 s to 0.22 s).
- `_finish_discard` counts the discard codes with one `bincount`: 1.28 s to 0.22 s in Pyodide. Of the tempo and end-barline search, `ink | conn` is made once a page, not once a system (0.19 s to 0.07 s).
- The preview colours come from one table of the owner codes (`analysis._owner_colours`); the PNG writer is unchanged: 3.3 s to 0.7 s in Pyodide.
- Web app: `vision._hwindow` gives a bool image to the `morph` kernel as its bytes and reads the answer as bool, without two copies of the page: 2.8 s to 1.8 s for 38 calls. The `morph` hook doc says why this is exact (an input of 0 and 1 gives 0 and 1; a test checks the kernel).
- Stage cache: the scan of the relative imports reads only the statement lists of each module (the same modules, a test compares every module), and the source hash is made once per process and state of the package files: 0.34 s to 0.25 s in Pyodide for the first hash, 0.004 s for the next.
- Whole runs, same laptop, runs alternated: a 2-page scan in Node (Pyodide, kernels on) about 56 s to 46 s; native Linux with 1 job about 40 s to 36 s. The server figures of the FAQ and the browser pages stay (measured with 1.2.2 and 1.2.1); they are now on the slow side.
- Tests: `tests/test_exact_speed.py` (18 tests; the code of 1.2.5 as reference functions, synthetic data on every bound), also run in Pyodide (`NodeEngineTests`); one kernel test that 0/1 input stays 0/1. `MIN_TESTS` 2417 to 2436.

## 1.2.5 — 2026-12-21

The last items of the text review: Tesseract versions of Ubuntu 26.04, web speed figures of one version, a doc gate for the platform READMEs, and a deploy that finds an nvm Node 22. No change of output (PATCH).

### Changed
- Tesseract versions: the Windows limits, `docs/BROWSER-INTERNALS.md`, and `docs/CLI-WEB-PARITY.md` name Ubuntu 26.04 (Tesseract 5.5.0) next to Ubuntu 24.04 (5.3.4), and say that the OCR test pages compared against 5.3.4.
- Web speed (`platforms/browser/README.md`, help `general.web-speed`): the laptop time is gone; it came from the web app of 1.2.0, another version than the other figures. The 12-page server time stays.
- README Quick start: the Terminal guide is a named link, not a bare address.
- `tools/doc-gate.sh` takes a change of `platforms/<os>/README.md` (the website shows these files) and runs the two pack tests that read them (`test_build_browser.py`, `test_windows_installer.py`). Before, the gate refused them and no row of "Gates by kind of change" covered them. `tests/test_ci.py` finds a pack test that reads a README; one new test. `MIN_TESTS` 2413 to 2417.

### Fixed
- `deploy-browser.sh`: when the `node` on `PATH` is older than 22.12, it uses the oldest Node of nvm that is new enough (`NVM_DIR`, default `~/.nvm`) and says so; without one, the message says how to install it. The dry run checks Node too: before, a dry run passed and the deploy then stopped at the Node check. Three new tests.

## 1.2.4 — 2026-12-21

Text review of the website, the guides, and the help: shorter text, no repeats, one word for one thing. No change of output (PATCH: no new key, file, or command of partitor).

### Changed
- README: shorter text for the website review. No status line. "For clarity" is now "What partitor does not do". "What you need" names the web app as supported. The Features list names no terminal command and says once that scores stay on the computer. Quick start links the Terminal guide on partitor.ca (not `docs/operator-flow.html`) and holds the Ubuntu 24.04 note; Platforms points to it.
- Web version limits (`platforms/browser/README.md`, shown on the Download page): the speed line gives one set of figures, the same as the FAQ (a 12-page scan in about 3 to 5 minutes; Linux about 1.25 times as fast with one job, about 2.5 times with 4 jobs). Before, "1.2 to 2.3 times" mixed a 3-page and a 12-page test. `docs/CLI-WEB-PARITY.md` (B07) now names the two tests apart. Shorter OCR and phone items; "Choose", not "Click".
- Guides (`docs/operator/guide.md`, `guide-web.md`; `docs/operator-flow.html` rebuilt): the lede says "one PDF per part", not "large-print parts"; the terminal lede no longer says that only the build takes long. "Nothing is built yet" and the Web guide's second Save zip line are gone (said before). The Web guide's browser list moves to the Download page; **See the parts** moves from the review (stage 4) to the build (stage 5). The large-print copy prints on "11×17 in paper" (Ledger is the paper setting). Terminal guide: "partitor asks", not "the wizard"; "folder of the piece", not "item folder"; "rehearsal letters"; "Type the start command"; the bar-menu exit key moves to the end of its section.
- Advanced pages (`docs/operator/advanced-web.md`, `advanced.md`): the Web text no longer repeats the guide (the Steps, the commands the guide lists, **See the parts**) or the FAQ (the problem table: one sentence points to the FAQ). The Terminal text drops its notes about the web app and the long proof header example. The Terminal problem table stays (a test keeps it equal to the help).
- `docs/ARCHITECTURE.md` ("How it works" on partitor.ca): Linux is no longer called "the supported system"; the web app is supported too.
- Help (`docs/operator/help/`, shown in the terminal, the app, and the FAQ; `lib/partitor/help.json` rebuilt): "Which systems" names the web app as supported. The OCR question links the entry on other languages and no longer repeats its steps. The SIMD reason of the web speed entry is shorter. "The questions stopped" and "The piece is kept" replace "wizard" and "item". The resume entry quotes “Resumed at question …”. Lists use the serial comma.
- Windows limits (`platforms/windows/README.md`): shorter "One job", "OCR can differ" and "Not signed" items, without developer words. The note on the Tesseract of a source build moves to "Run from the source tree".

## 1.2.3 — 2026-12-21

A help entry on the speed of the web app, and developer tools for speed figures. No change of output (PATCH: no new key, file or command of partitor).

### Added
- FAQ: "Why is the web app slower than partitor on Linux?" (`general.web-speed`): the two causes (one core, no SIMD in the image library and the kernels of 1.2.0), and the times of one 12-page scan on a small server (web about 3 minutes; Linux about 2¼ minutes with 1 job and about 1 minute with 4 jobs). `lib/partitor/help.json` rebuilt (46 entries).
- `tools/bench-web.sh [--node PATH] [--runs N] SCAN.pdf`: wall time of `detect` of the web engine in Node (Pyodide, one core), in the output shape of `bench-detect.sh`, with the start-up time of each run in a `# run` line. It uses `node` 20 or later, or downloads the official Node 20 for x86-64 Linux and checks its sha256 (`BENCH_WEB_NO_DOWNLOAD=1` forbids it). `tools/bench-web-bundle.sh OUT.tgz` packs the built web files, the Node runner and the script for a computer without a clone of the repository. Developer tools: they are not commands of partitor.
- `tools/test-parallel.py --record-weights FILE` writes the seconds of each test class of the run in the format of `tools/test-weights.txt`.
- Tests: `tests/test_bench_web.py` (17 tests) and 5 in `tests/test_parallel_runner.py`; `MIN_TESTS` 2391 to 2413.
- `tools/bench-detect.sh [--jobs N] [--runs N] SCAN.pdf`: wall time of `detect` on one scan, for speed figures that name the version, the CPU and the scan. One job by default (the web app runs one), an empty cache, a header with version, CPU, cores, load and the hash of the scan, one tab-separated row per run, and the median. It refuses to run as root (the engine does); on a server use `runuser -u partitor -- bash tools/bench-detect.sh SCAN.pdf`. `PARTITOR_ROOT` names the install folder when the script runs from a copy. Developer tool: it is not a command of partitor.
- Tests: `tests/test_bench_detect.py` (11 tests); `MIN_TESTS` 2380 to 2391. CI and CONTRIBUTING run shellcheck on the new script.

### Changed
- `tools/test-weights.txt` made new with `--record-weights` (211 classes; 2413 tests in 23 minutes on 4 processes). With the old weights the four processes took 966 to 1374 s; the new weights split the work evenly (about 1230 s each by the recorded seconds). The weights only balance the load, they change no test.
- Docs: `docs/BROWSER-INTERNALS.md` no longer uses the 12-page native time of 0.45.5 (167 s). Native Linux, one job, 1.2.1: 255 and 276 s on the same laptop. As the runs were not alternated with the web runs, no ratio is given for the 12-page scan. The page now says that public figures come from one version where possible, and lists figures from a server (i3-N300, 12-page scan): native 1.2.1 137 to 139 s with 1 job and 67 s with 4 jobs, the web engine 1.2.2 in Node about 175 s (web 1.2 to 1.3 times slower than 1 job, about 2.5 times slower than 4 jobs). The speed text of `platforms/browser/README.md` and row B07 of `docs/CLI-WEB-PARITY.md` follow.

## 1.2.2 — 2026-12-21

Fix for the website build (PATCH: no new key, file or command).

### Fixed
- `docs/operator/guide-web.md` linked `https://partitor.ca/download/`, which the operator-guide contract forbids (an external host), so the website build of 1.2.1 stopped. The guide now names the Web browser tab of the Download page in words.

## 1.2.1 — 2026-12-21

Text review for musicians, no change of output (PATCH: no new key, file or command).

### Changed
- The web version is supported: the "Beta" tag of the musician page, and the words "experimental", "not supported" and "public beta" in the README, the guide, the help, `docs/` and `NOTICE`, are gone. Linux stays the primary system. The limits (speed, OCR, library versions, browser storage) stay listed in `platforms/browser/README.md` and `docs/KNOWN-LIMITS.md`.
- Docs: `platforms/browser/README.md` is a short guide (what it is, how to try it, limits, build, licences). The reference moved to `docs/BROWSER-PAGE.md` (the musician page and the table of questions), `docs/BROWSER-INTERNALS.md` (the pack, the worker, limits with measurements, the test page) and `docs/BROWSER-DEPLOY.md` (Cloudflare Pages). The first-visit download is now stated as about 56 MiB (64 MiB with all OCR languages), not 52 MiB. The parity test reads the table from `docs/BROWSER-PAGE.md`. The speed figures of 1.2.0 are in one table in `docs/BROWSER-INTERNALS.md`; the browser is about 1.2 to 2.3 times slower than native (the old text said 2.4).
- Tests: `test_platform_docs_live_in_their_pack` allows the three `docs/BROWSER-*.md` reference docs, and `tools/doc-gate.sh` lists `test_browser_parity.py` (CI of the commit before had failed on both).
- Text: the README, the guides, the Advanced pages, the FAQ, `docs/ARCHITECTURE.md` and the browser README are shorter and plainer, and point musicians to the Download page, not to repository files. The browser speed text gives minutes, not test-machine figures. Removed: the history notes about re-flow and the 0.61.0 to 1.0.0-rc.2 ambitus default, and a duplicate "Source (AGPL)" section in the browser README.

## 1.2.0 — 2026-12-20

Rust kernels for the web analysis, no change of output (MINOR: a new hook API, a new build step). Every piece analyses its pages again once, at its next build (the analysis code changed).

### Added
- `kernels/`: our own Rust code, built to `kernels.wasm` (about 32 KB, WebAssembly simd128, no threads, no state, the same bytes in two builds). It does the heavy pixel steps that OpenCV in Pyodide runs without SIMD: the ellipse open and close of the clef window and of the flatten step (`morph`), the resampling of deskew (`rotate`) and dewarp (`warp_y`), the horizontal windows of the line masks, and the clef search (`clef_screen`). The integer kernels give the same bytes as OpenCV and numpy (tests on random and edge arrays, natively and in Pyodide).
- Hooks `morph`, `rotate`, `warp_y` and `clef_screen` (`hooks.API` 7). Linux returns `None` for each, so Linux runs the code of before (G0: 0 differences). The core asks the new light module `accel`.
- The clef search scores all candidates with a fast approximation, then computes the exact OpenCV score only for the candidates within 1e-3 of the best of their label (about 5 to 6 % of them). If an exact score differs from its approximation by more than 2.5e-4, the call runs the full search (`accel.CLEF_SCREEN["fallbacks"]` counts them). On 10 more real pages (8 scans, 2 vector) and 699 recorded calls: 0 differences, the largest error 3e-7, 0 fallbacks.
- The web worker loads `kernels.wasm` only when the browser runs WebAssembly SIMD. Without SIMD, or on a load error, or when a kernel raises, the old code runs and the analysis does not fail. `?kernels=0` in the page address turns them off. `build.json` has `kernels`.
- Build and CI: `build-browser.py` needs `cargo` (`--no-kernels` builds without); `rust-toolchain.toml`; a CI job `kernels` (cargo test, clippy, the wasm build).

### Changed
- Web speed, `detect` in Node on a laptop (Pyodide 0.29.5, one core; wall time, runs alternated, equal output in all): 3-page scan 101 to 109 s with 1.1.2 (3 runs), 100 to 106 s with 1.1.3, 92 to 102 s with 1.2.0 and the kernels off, 50 to 77 s with the kernels on; 12-page scan 535 s with 1.1.2, 204 to 287 s with 1.2.0 (two runs; the spread comes from other load on the laptop). Native Linux, one job, 3-page scan, runs alternated: 35 to 39 s with 1.1.2, 34 s with 1.2.0 (not slower). Not measured: Safari, phones.
- Tests: `test_header_sp` restores `TUNE` (it left `page_header_sp` set, and a later test in the same process failed).
- Docs: `docs/DESIGN.md` §12.6 (kernels), `docs/ARCHITECTURE.md`, `docs/RELEASING.md`, `platforms/browser/README.md`, `kernels/README.md`.

## 1.1.3 — 2026-12-20

Faster web start-up and clef templates, no change of output (PATCH: no new key, file or command). Every piece analyses its pages again once, at its next build (the analysis code changed).

### Changed
- Web: the build compiles `.pyc` files with Pyodide itself. `engine.zip` holds the `.pyc` of the engine and of the pack, and the new
  `site-pyc.zip` (3 MB) those of numpy, OpenCV, PyYAML and PyMuPDF; the worker unpacks it after the packages load and before the first
  import, only when the running Python is the one that compiled the files (`build.json`: `python`, `pyc_tag`). Cold import of the
  packages and the engine in Pyodide under Node: 4.2 s before, 1.3 s with the archives (3 runs each: 4.15 to 4.21 s and 1.25 to 1.38 s,
  the unpack of 0.3 s included). Two builds give the same bytes. `build-browser.py` needs Node 20 or later for it (`--no-pyc` builds
  without them).
- Web: the OCR reads only the English data before "ocr ready" (4.1 MB, not 12.7 MB), and `eng.traineddata` joins the files that
  download at once. German, Latin, Italian and French are fetched at low priority afterwards (to warm the HTTP cache) and
  read on first use by a synchronous request; the engine still sees all five languages. A language that cannot be read gives the
  error of before (`tesseract: no data for ...`). The effect on the network was not measured.
- The clef templates are drawn with a `TextWriter` and one kept `Font` object (`clef._clef_template`): the same pixels as `insert_text`
  (360 cases of 3 glyphs and 40 sizes native, 21 in Pyodide, 0 differences), 0.3 s to 0.02 s on Linux, about 1 s less in the browser.
- The Node tests unpack `site-pyc.zip` and load languages as the worker does; new tests for the archives (same bytes twice, same modules
  with and without them, an archive of another Python is skipped), the lazy OCR languages and the template pixels.

## 1.1.2 — 2026-12-20

Refactor and speed, no change of output (PATCH: no new key, file or command). Every piece analyses its pages again once, at its next build (the analysis code changed).

### Changed
- The shift search of the line starts (`prefixes._aligned_bands`, 153 shifts) runs in one pass with the same result: the
  build of the long test piece takes a median 11.6 s of CPU against 17.6 s (10 runs each, one job; the search was 44 % of it).
  The result is the same shift as before (400 random bands in the tests, G0 0 differences).
- Large functions split: `detect` (layout read, entry fields, layout record), `build` (options, system maps, bar spans),
  the bars menu (row tags, split bar, barline edit) and `analyse_page` (footer, barline ends, movement starts, system marks,
  staff steps) hand these steps to functions with their own tests. The `PageResult` of 12 pages is byte-equal before and after.
  The layout steps of detect and build now live in `analysis`.
- `tools/doc-gate.sh --page`: a gate for a change of the web page only (`platforms/browser/web/`, `platforms/browser/tests/`,
  docs): the doc tests and the browser tests, about 8 minutes, no engine suite and no G0. `docs/RELEASING.md` has the row.

## 1.1.1 — 2026-12-20

Fixes for the browser page and its tests (PATCH: no new key, file or command).

### Fixed
- Web browser, **See the parts**: a part built on Linux, or before the marks were kept, now shows its page turns, rests and
  cues: the page draws its saved systems again when it opens the part, and keeps the marks. A part with fold-outs reports
  the marks of its own pages (the sheets and flaps add none). The marks equal those of a build (tests).
- The terminal test of the question journal (`question_four`) sent Ctrl-C when the prompt text came, before the program read;
  under load it could fail. It now sends its keys when the program has stopped writing, and gives up after 240 s without output, not after 240 s in all.
- Windows README: the setup bundles Tesseract data for English, German, French, Italian and Latin (since 1.0.0); the text
  said English only.

### Added
- Browser README: B1 repeated on 10 real pages (8 equal, 2 differ in staff labels read by the OCR) and the emulated
  phone load time.

### Changed
- CI runs the unit tests in 4 shards per Python version (3.12, 3.13), one runner each, with
  `tools/test-parallel.py --shard K/4`. Every test class runs once per version; each shard fails when the
  tests that ran differ from the tests found for its classes. The wall time falls from about 18 minutes
  to the time of the heaviest shard. The job names now end in `shard K/4`; the release and deploy checks
  read all jobs, so they need no change.
- `tools/test-parallel.py`: new option `--shard K/N`.

## 1.1.0 — 2026-12-20

New option and record key (MINOR): `system_cuts` and `analyse --split`. Every piece analyses its pages again once, at its next build (the analysis code changed).

### Added

- Split correction, the reverse of `--join`: `partitor analyse ID --split p5:4` says that a system ends after staff 4 of source
  page 5, so a system that the analysis took as one is two; `--unsplit p5:4` takes it back. The same in the part names
  (`split p5:4`, `unsplit p5:4`) and on the page (Part names, Systems, Split this system…, Take back the split). The record key
  `system_cuts` is kept by every analysis. Your part names stay each on its staff; when the system that is cut was the one the
  names were read from, its two halves are asked again with the saved names as the suggestion. A split and a join of the same
  place cancel: the later answer counts. Help: "A page shows one system … where the score has two".

### Fixed

- A part that is idle in every system (a staff in the source, only rests, no notehead read) now gets a part file with the page
  "Tacet", as a part that the source never prints. Before it had no file ("only rests on these pages"). With `tacet: off` nothing changes.
- Taking back an older join: the saved systems are split at the cut with every per-staff list (names, suggestions, clefs, labels)
  cut on the same staff. When each list fits, the note "not the latest join: check the names" is not printed; it stays when an
  older entry has lists of another length. After the analysis a warning names a difference between the saved and the new systems.
- Two joined systems that name the same part: Enter takes a part on two staves only on the next staff (a piano cut into two systems
  of one staff). Any other repeat (two choirs with the same names) has no default: the question asks for the numbers.

### Changed

- The code of joins and splits moved from `cli_parts` to the new module `cli_joins` (no change of behaviour).

## 1.0.4 — 2026-12-20

Fixes only (PATCH): no new key, file or command. The analysis code did not change.

### Fixed

- A rest line that starts a new section shows the time signature of the source also when the part has no staff in that
  system. Before, only a part with an idle staff there showed it. The part now reads the other staves of the system, top down.

## 1.0.3 — 2026-12-19

Browser version only (PATCH): a faster start. No change to the engine or the public surface.

### Changed

- Browser version: faster start. The library list shows after about 5.7 s instead of 8.4 s (measured on a quiet laptop, localhost),
  because numpy, OpenCV, PyMuPDF and the OCR load in the background after the page is ready; a command that needs them waits.
  The page shows the list of the last visit at once, with its buttons off, until partitor is ready. The large downloads start
  at once, at low priority.

## 1.0.2 — 2026-12-19

Fixes only (PATCH): one clef fix. Every piece analyses its pages again once, at its next build (the analysis code changed).

### Fixed

- Clefs: a small 8 under a G clef (a vocal tenor part) that touches the clef of the staff below was missed, so the staff read G2
  instead of G8 (Schein p12 system 2 and p9 on the benchmark scans; 2 staves on 166 pages, no other staff changed). The part's
  notes stand at the same staff positions in both readings; the clef sign and the range label now agree with the score.

## 1.0.1 — 2026-12-19

Documentation only. No code change.

### Changed

- The architecture page (`docs/ARCHITECTURE.md`) now describes the browser version as well as Linux: the opening
  covers both, the browser has its own diagram (page, engine in WebAssembly, browser storage, your files), the
  Linux diagram is labelled, and stage 1 is "Add" instead of "Drop".

## 1.0.0 — 2026-12-18

The first stable release. It is 1.0.0-rc.6 with no code change: the printed parts were checked on paper and
are right. The command line on Linux (Ubuntu LTS with systemd) is the supported program. The web app is a public
beta. Windows and macOS are best effort. A break of the interface needs a MAJOR number from now on.

## 1.0.0-rc.6 — 2026-12-17

The sixth candidate of 1.0.0: the last known defects of the parts and the questions. The printed parts are still
to be checked on paper.

Every piece analyses its pages again once, at its next build (the analysis code changed).

### Added

- A part that the source never prints (it is in the part list, and no system maps a staff to it) prints one page
  with its name and the word Tacet, when its `tacet` key is `auto` (a new piece). The staff size comes from another part.
- An upbeat with no repeat sign and no tempo mark over it is offered as a pickup when the last bar of the movement
  is short too, ends with a final or double barline, and the two add up to one bar.

### Fixed

- At a range question that doubts a note, Enter no longer keeps a note seen once that stands 3 or more steps beyond
  the next note (a beam or a rest block read as a head). Enter strikes it; the question says so, `u1` takes it back,
  and typing the range keeps the note. The web card agrees.
- A rest line that starts a new section after a double barline shows the time signature that the source prints there.
- The rest line of a part could print a black block when the last column of its clef and key held ink. It prints the staff lines.
- A page number that one page shows, at an outer edge in the top margin, and that is the PDF page number or one more or
  less, is left out of the parts. Before, it could split a rest.
- The part viewer of the browser marks the rests, cues and page turns only on parts built in the browser after 1.0.0-rc.5: listed in the known limits.

## 1.0.0-rc.5 — 2026-12-16

### Added

- The browser shows the built parts: **See the parts** opens each part page by page, with the page turns, the
  rests of several bars and the cues marked. A page turn while the part plays is red and links to its problem in
  the list. The zip of the parts stays. Parts built before, or on Linux, show without marks until the next build
  in the browser. The part files are the same as before.
- The steps of the work: **Score**, **Parts**, **Systems**, **Bars**, **Layout**, **Build** and **Check the parts**,
  each done, with its count of open problems, or not there yet. `check` (and menu key `o`) prints them above the
  problems (`Bars: 2 open`). The browser shows them as the step bar of a piece: a step with open problems shows
  the first of them, another step opens its form. They replace the six steps of before; **Groups** and
  **Ambitus** stay under **All commands**.

### Fixed

- A movement title that a lower staff prints above itself printed twice in that staff's part (the system header and the staff's own copy). The part prints it once.
- The Windows setup holds the text recognition data for German, French, Italian and Latin too: `ocr_languages` works there.

## 1.0.0-rc.4 — 2026-12-15

The fourth candidate of 1.0.0: the languages of the text, library settings, Back at the questions of a new
score, and the layout features of the last sessions (a movement of rests prints Tacet, a long strip, the staff
names of a group on the first system only). The printed parts are still to be checked on paper.

Every piece analyses its pages again once, at its next build (the analysis code changed).

### Added

- A long strip, for a part with no rest to turn the page in: `set ID "Part:strip=on"`. The part plans no page
  turn. It prints single-sided, with each page numbered at the top right corner (`2/4`) with an arrow to the next
  page, a dotted line 2 mm in from the right edge of each page but the last (`tape here`), and a text file
  (`PART-assemble.txt`) that says the order and where to tape. `plan` offers it when no option has a turn in a
  rest, and the page turn options of the browser have a button for it. The buttons that carry a typed `set` (also
  "Keep the rests" of a tacet) work in the browser.
- A part that does not play in a movement prints the word Tacet with the movement title, not lines of rests: the
  layout key `tacet` (`auto`: a new piece; `off`: a piece made before, and the value of a part without the key).
  A movement is tacet only when every bar of the part in it passes the rest test. Each one is a problem to look
  at, with the fix "Keep the rests" (`set ID "Part:tacet=off"`). A group is not changed.
- A group part can print its staff names on the first system of each movement only: `set ID "Trombones:group_labels=first"`.
  The first system holds the full names and is indented by them; the other systems hold the short forms set with
  `Part:short=`, or no names and no indent. `none` prints no names. `all` (the default, and the value of a part
  without the key) prints the same names on each system as before.
- The languages of the text that the analysis reads: `ocr_languages` (some of `eng`, `deu`, `lat`, `ita`, `fra`;
  `eng` when not set). `set ID ocr_languages=eng,deu` for one piece, `set ocr_languages=eng,lat` for every piece
  (the library setting). German umlauts and French or Italian accents in part names and titles read right with
  the data of the language. A language whose data is not on the computer is left out with one warning that names
  the package (`apt install tesseract-ocr-deu`). The pages of a piece analyse again after a change; `set` says
  how many first. A piece that keeps `eng` reads as before. `partitor-quick-install` installs the four packages;
  `partitor-install` warns when one is missing and goes on. The browser carries the data of all five languages
  (the page grows by 8.5 MB) and **Settings** has a check box for each. The Windows installer has English only.
- Library settings: `partitor set KEY=VALUE` with no piece id changes a default of the whole library, `partitor
  set` alone lists them. They are kept in `settings.yaml` in the library folder (next to `inbox/`, `library/`
  and `logo.png`). The keys are `page_header_sp` (2-20; the text above the top staff that is a page header, for the
  next analysis of a piece that has no value of its own) and `ocr_languages`.
- Back: type `<` at a question of a new score to take the last answer back. partitor puts the score back as it
  was before that answer and asks the question again. In the browser: **Back**, under the question. The
  first question has nothing to take back.
- A movement is no longer printed as Tacet when the analysis read a notehead on its staves, even if the pixels
  of its bars look like rests.

### Changed

- Platform packs need hook API 6 (`ocr_langs`, the OCR languages a pack carries). The browser and Windows packs
  of this release have it.

### Fixed

- Two systems are told apart by the music, not by the gap between them. A break is found where the bracket or
  brace at the start of the systems ends, or where the barlines drawn on the staves do not stand at one x, or
  where the staves start at different places. The size of the gap decides only when none of these shows
  anything. Before, a page whose systems stood closer than the staves inside them was read as one system of
  eight staves, with no clefs and no part names.
- A start repeat after the clef and the time signature is no longer counted as the barline of a short first
  bar, so no pickup is asked and the bars are numbered from 1.
- Barlines that are drawn on each staff alone (no stroke between the staves) and stand at one x on every staff
  of a system are no longer marked as doubtful (orange ?).

## 1.0.0-rc.3 — 2026-12-14

The third candidate of 1.0.0: a new piece prints the ranges read from the notes, saved answers survive a join,
and the tempo marks and the parts have the fixes of the last sessions. The printed parts are still to be checked
on paper.

Every piece analyses its pages again once, at its next build (the analysis code changed).

### Changed

- A new piece prints the range of each part read from the notes (`ambitus: auto`). Before, it printed none.
  A piece that you have keeps its setting.

### Fixed

- Taking back a join of systems that is not the latest one keeps each part name on its staff. Before, the
  saved names of that page could move to the neighbour system.
- A join of two systems that name the same part keeps your names. Before, they were read from the page
  again. partitor now asks which part each staff of the joined system is, with your names as the answer.
- A sharp or a natural is no longer read as a note head, so it cannot widen the range of a part.
- Tempo marks are found on a page that draws its music text as shapes and has other real text, such as a
  footer. Before, no mark was detected on such a page: a mark after the first system was only in the top part.
  A piece analysed by 1.0.0-rc.2 needs **Analyse again**.
- Web app: the **Remove** buttons of two tempo marks no longer touch.
- A cue or a word above a bar stands above a movement title or a tempo mark there. Before, it was printed
  over it.
- On the proof, a range label or a bar number no longer covers another label or a printed tempo mark: it
  stands above it.
- The bar menu names a clef stub that a large key signature makes 8 sp wide or more.
- A pickup is offered for a short first bar under a tempo mark, also when the score has no repeat.
- A rest stops at every final or double barline. Before, a tempo change with a word that partitor does not
  know joined the rests on both sides. A bar removed or added in the bar menu now moves these barlines with it.
- A movement that only a tempo mark names counts its bars from 1 again when the printed numbers of the source
  do. Before, its first system kept the running number, and partitor asked about the difference.

## 1.0.0-rc.2 — 2026-12-14

The second candidate of 1.0.0: every part prints the tempo marks, page numbers of the source stay out of the parts,
and the rests of two movements stay apart. The printed parts are still to be checked on paper.

Every piece analyses its pages again once, at its next build (the analysis code changed).

### Fixed

- A page number or running head above the first staff is no longer copied into the parts, where it also stopped
  the merge of rest bars. It is left out only when two or more pages show it: a number that follows the pages,
  or the same text at the same place. A title, a piece number on one page, a tempo mark and a rehearsal letter
  stay.
- The rests of two movements no longer print as one multi-bar rest when the new movement has a tempo mark and no
  large title. A final barline followed by a tempo mark starts a movement. A double barline followed by a tempo
  mark splits the rest and is no movement start. The rest line ends with the barline of the source. Bar numbers
  restart only as before. A piece analysed by an older version needs **Analyse again**.
- Page 1 of the proof no longer says that a movement without a large title can join the rests of two movements,
  or that a tempo mark above the top staff is only in the top part. It says that a tempo mark that the program
  does not know can be missing (`KNOWN-LIMITS.md` gives the cases that remain).

### Added

- Every part now prints the tempo marks. Tempo words (Italian, German, French, English) and metronome marks above
  the top staff of a system are detected and saved, and copied as the source ink above the same bar. A part that
  already prints the mark gets no second copy. A multi-bar rest is split at the bar of a mark, as for a rehearsal
  letter.
- The proof names each tempo mark and its bar, above the bar number.
- Bar menu, command line and web app: `t B TEXT` (or `t N:I TEXT`) puts a tempo mark at a bar, `t B` removes
  one. The web app has the form **Tempo marks** beside the rehearsal letters. The choice is saved, stays after
  **Analyse again**, and **history** undoes it.

### Item record

- `systems[].tempo` (derived): the tempo marks above a system; `own` in one of them lists the lower staves that
  print it too. Missing: none known.
- `bar_rules.tempo_add`, `bar_rules.tempo_drop` (input): tempo marks typed or removed by hand. Missing: none.
- `systems[].finals`, `systems[].doubles` (derived): bars that end in a final or a double barline. Missing: none.
- `systems[].head_drop` (derived): boxes of page numbers and running heads. Missing: the header is copied.

## 1.0.0-rc.1 — 2026-12-13

partitor 1.0 splits the PDF of a score, vector or scanned, into a part for each instrument: rest bars merged,
bar numbers and rehearsal letters, and pages that turn during rests where they can. The command line on Linux
(Ubuntu LTS with systemd) is the supported program. The web app is a public beta that runs the same engine.
Windows and macOS are best effort. `docs/KNOWN-LIMITS.md` says what 1.0 does not do; check the proof and each
part before you use them. This is a candidate for 1.0.0: the printed parts are still to be checked on paper.

### Since 0.64.1

- Page 1 of the proof of a score with two or more parts says that a tempo mark printed only above the top staff
  is only in the top part, and that a movement without a large title can join the rests of two movements.
- The top part no longer shows a hook of the system bracket with half of the source's bar number.
- The Terminal guide and the help say that Windows is best effort.
- The Windows setup program can be built for a pre-release.

## 0.65.0 — 2026-12-13

Every piece analyses its pages again once, at its next build (the analysis code changed).

### Added

- Page 1 of the proof of a score with two or more parts says what partitor does not carry into every part: a tempo mark printed only above the top staff, and a movement without a large title.

### Fixed

- The top part could show a hook of the system bracket left of its staff, with half of the source's bar number where the two touch.
- The Terminal guide and the help answer about Windows say **best effort**, as the README does (they said experimental).

## 0.64.1 — 2026-12-13

Every piece analyses its pages again once, at its next build (the analysis code changed).

### Fixed

- A full score could stop the import. The analysis ran out of memory when two systems of 14 staves on a page were read as one system of 28; such a page is now read as two systems.
- A large system with many more staves in the reference system than in it is mapped without listing every choice, which took several GB of memory.
- Rows of ledger lines over fast high notes were taken as a staff that was not found, and the page failed its safety check.
- A tempo mark that starts left of the staff, for example "Adagio", keeps its first letter.
- A line with a multi-bar rest could show a cut piece of the tempo mark of another line above its clef.
- The short composer name that partitor proposes for "Name (1756-1791)" is the surname, not the years.
- Web app: on a piece that waits for a build and has no problem that blocks it, **Build the parts** is the filled button, not **Back to your pieces**.

## 0.64.0 — 2026-12-13

Every piece analyses its pages again once, at its next build (the analysis code changed).

### Added

- `set ID page_header_sp=N` (2-20, also in the web **Settings** form): text above the top staff of a page farther than N staff spaces is a page header and stays out of the parts. Kept by every analysis. partitor says how many pages the next build analyses again. Item record: `layout.page_header_sp` (missing: 6, as before).
- A new score that was interrupted during its questions (Ctrl-C, a closed terminal, a reload of the web page) goes on at the next question when you open the piece or run `rebuild`; the answers given are kept (`journal.jsonl` in the item folder).

### Fixed

- Web app: the number fields of **Settings** have the height and the text size of the other fields (they were small and hard to tap on a phone).
- Joining two systems (`j` in the part choices, or `analyse --join`) keeps your part names and the choices of the other systems, also when the joined system is the one the names are taken from; taking the join back does the same. partitor says which systems it asks again. When the two systems name the same parts, the names are read from the page again, as before.

### Item record

- `layout.page_header_sp` (float, 2-20; missing: the top-level `page_header_sp`, 6).

## 0.63.9 — 2026-12-13

### Fixed

- A movement that starts with an upbeat beside its time signature, and ends a repeated section with a short bar, is offered the pickup, so its bar numbers start at 0.
- The printed staff is now the size that `plan` and the build report state. It was off by the rounding of a source pixel (most often 2 % too large, up to 5 % on small low-resolution staves): page counts and page turns of a part can differ from the last build.
- A movement with an upbeat could ask whether to keep a printed bar number at its first system, where none is printed.
- A repeat sign at a system start with an upbeat after it gave two rehearsal letters; now one.

### Changed

- The copyright line names Nathan Wilkes only. The Windows setup names Nathan Wilkes as the publisher.
- Every piece analyses its pages again once, at its next build (the analysis code changed).

## 0.63.8 — 2026-12-13

### Fixed

- Web app: on the card that asks about the lowest or highest note, a label of the proof could lie over the
  picture of a note. The picture is now cut from the page without labels.
- For developers: `tools/g0_golden.py check` overwrote the difference images of an earlier run. Each run now
  writes to a new folder.

## 0.63.7 — 2026-12-13

### Fixed

- A staff name printed up to the edge of the page lost its first letter ("Bass Trombone" read as "ass
  Trombone"): the letter was taken for an edge mark of a scan. A letter of the text layer at a name's place is kept.
- Every piece analyses its pages again once, at its next build (the analysis code changed).

## 0.63.6 — 2026-12-13

### Fixed

- Proof page 1 printed `range:` with nothing after it when no part printed a range (the ambitus off, the default
  for a new piece). It is now left out.

## 0.63.5 — 2026-12-12

### Fixed

- Help for the web app: "A staff of a system has no part" and "A barline has no stroke between the staves"
  name the buttons in the card of the problem (**Give the part of each staff**, **Remove the barline**,
  **It is a real barline**).

## 0.63.4 — 2026-12-12

Every piece analyses its pages again once, at its next build (the analysis code changed).

### Fixed

- Ambitus: notes on ledger lines are read on engraved editions, where the ledger line reaches only a little
  past the head. On one engraved string quartet the heads read at the first ledger step rose from 4 to 225
  of 319, so ranges can be read from the notes there again.
- Ambitus: a note on a ledger line close to a barline is read.
- Ambitus: a note in the space beyond a ledger line, joined to that line, is read (a B-flat 5 that was
  missed on a scanned page).
- Ambitus: notes from D1 to C7 on a treble staff are counted, and the same distance on other clefs
  (up to 4 ledger lines below and 5 above).
- A head that the version before read is still read.

## 0.63.3 — 2026-12-12

Every piece analyses its pages again once, at its next build (the analysis code changed).

### Fixed

- A row of ledger lines above a staff is not taken as the top line of the staff. On an engraved edition
  with high passages, such a staff was found one line too high: its notes read two steps too low and its
  bottom line was left out of the staff.

## 0.63.2 — 2026-12-12

### Added

- `docs/operator/advanced-web.md`: the Advanced features for the web app. It names the buttons, forms and
  fields of the page, not menu keys or commands. Its sections have the ids of `advanced.md`; `commands`
  maps **Steps** and **All commands**. The website can show it as the default Advanced page. Tests check
  the section ids, that each label it names is a label of the app, and that it names no key or command.

### Changed

- `docs/operator/guide-web.md` links to `advanced-web.md`, and its footer no longer says that the
  Advanced page names the terminal keys.

## 0.63.1 — 2026-12-12

### Fixed

- Ambitus: after an analysis, the question "The notes on ledger lines are not read in this piece" was asked a
  second time when you chose to type the ranges (`k`). It is asked once.

### Changed

- `docs/KNOWN-LIMITS.md`: the ambitus measurement with the 0.63.0 checks. The ambitus default stays `off`.
  Tests: 2094 → 2095.

## 0.63.0 — 2026-12-12

### Added

- Ambitus: pick the right lowest and highest note. When the lowest or highest note of a part is in doubt, the
  proof rings the first two notes in doubt in green with a number (`Canto low 1: B3, bar 12`). Menu `k` (and
  the question after an analysis) lists the same notes with their bar, page and system: `x1` says note 1 is not
  a note (a rest, a letter, a dot), and the next note takes its place; `u1` takes it back; Enter uses the range
  as it is; a range or `off` sets it as before. Each staff now keeps its three lowest and three highest notes,
  so a struck note has a next one. A strike is kept by its place on the page: an analysis again keeps it while
  the note stays there. `partitor show` lists the places struck out; `history --back` takes a strike back.
- Web app: the same question as a form with a picture of the bar of each note in doubt (at most two, side by
  side when there is room), the number of its ring, **✕ Not a note** and **Undo**, then **Use** with the range,
  **Type a range…** or **No ambitus**. The buttons of this form are 44 px or higher.
- The notes on ledger lines: partitor counts the noteheads at the first ledger line above and below the staff
  that it reads as notes, and those it would read without the ledger-line test. When it reads under 10 % of
  30 or more, the notes on ledger lines are not read in the piece: no range read from the notes is printed, and
  the new problem `ambitus.unread` (look) says "The notes on ledger lines are not read in this piece: the
  lowest and highest notes may be wrong." Its fixes: type the ranges (`k`), no ambitus (`off`), or use the
  ranges as read (`keep`). The web app shows it as the form **Notes on ledger lines**. Both ambitus problems
  are in the step **Clefs and ambitus**.

### Changed

- `ambitus.doubt` is one problem a side (`ambitus.doubt:Canto:low`), and it closes when you use the range of
  that side or strike its note. Its fix **Look at the notes** opens the question of the part.
- Web app: the ambitus question of a part shows one side; **Keep** is gone (**Use** takes the range as it is).
- Every piece analyses its pages again once, at its next build (the analysis code changed). A piece analysed
  before 0.63.0 is not judged for the notes on ledger lines until it is analysed again: the item menu says so.
- Help: `partitor help ambitus.unread`; `ambitus.doubt` names the new answers. `docs/CLI-WEB-PARITY.md`: M33
  changed; new rows M67 (strike), M68 (take back) and M69 (the notes on ledger lines).

### Item record

- `systems[].ext` (derived, 0.63.0): the three lowest and highest places of each staff. Missing: one place a
  staff, from `steps`.
- `ledger` (derived): `[accepted, loose]` heads at the first ledger step of the piece. Missing: not judged.
- `ambitus_ledger_ok` (input): the ranges as read are used. Missing: false.
- `ambitus.<part>.struck` (input): the places that are not a note. Missing: none.
- `ambitus.<part>.checked` (input): the sides you looked at. Missing: none.

- The test count rises from 2073 to 2094.

## 0.62.2 — 2026-12-12

### Added

- `docs/operator/guide-web.md`: the operator guide for the web app, with the same stages and sections as
  the terminal guide (`guide.md`). It names the buttons and steps of the page, not keys or commands. The
  website shows it as the default guide, with the Terminal guide one click away. A test checks that each
  label it names is a label of the app, and that it has the stages and sections of `guide.md`.

## 0.62.1 — 2026-12-12

### Fixed

- Ambitus on scans of early music: a bar rest drawn as a filled block (a whole or breve rest, also one that fills
  the space between the 3rd and 4th line) was read as a note in the space under the 4th line. A staff of rests
  then gave its part a false lowest or highest note. A bar whose staff holds only one filled block, centred in the
  bar, with no stem and no other note, is now read as a rest bar: it gives no note. A rest beside notes in the
  same bar is read as before. A staff that holds only such rests in a system now becomes part of a multi-bar rest
  in the part (`rests=compress`), as a staff of other rests already did; a part that only rests gets no file.
- Every piece analyses its pages again once, at its next build (the analysis code changed). The ambitus of a part
  with bar rests can change: check it on the proof after the next build.

## 0.62.0 — 2026-12-11

### Changed

- Ledger paper: a part used only about half of the page width (0.44 to 0.61), all at the left. The lines now
  stretch up to 1.35 times their width, never past the margins, and the music is centred on the page. The staff
  size and the pages stay the same. Rebuild a part on ledger to get the new layout.

## 0.61.9 — 2026-12-11

### Fixed

- `plan` of a part with cues: the estimate counted the lines without their cues, so it could show fewer pages and
  turns than the built part. It now counts the line a cue splits off and the room that a cue and its voice name
  take above a line. Rebuild a part with cues once to save its new plan data.

## 0.61.8 — 2026-12-11

### Fixed

- Clefs on scans: where the page curls near the binding and the staff lines run lower or higher at the staff
  start, the clef is read against the lines as they run there. Before, it was read one line off: a treble clef
  as G1, a bass clef as F3 or C3. On a page with staves of more than one size, each clef is read at the size
  of its own staff (a treble clef on a larger staff was read as G1). A larger 8 under a tenor clef is found.
- Every piece analyses its pages again once, at its next build (the analysis code changed). A part's clef can
  change: check the parts of a scanned piece after the next build.

## 0.61.7 — 2026-12-11

### Changed

- Windows: the status is "best effort", as for macOS, in place of "experimental" (`platforms/windows/README.md`,
  `README.md`, `docs/INSTALL.md`). Linux stays the supported system.

## 0.61.6 — 2026-12-11

### Fixed

- Bar numbers: in a piece with a pickup or a split bar, the printed numbers that you kept were left out once the
  count of barlines had drifted more than 3 bars from them in all, and every later system started late (a string
  quartet minuet: from page 3 on, one bar late). A printed number is now compared with the count as the numbers
  before it have moved it.

## 0.61.5 — 2026-12-11

### Fixed

- Fold-outs: the labels "cut 1/2 in", "tape edge" and "fold" on the flap pages and fold-out sheets stood 1 to 2 mm
  from the edge of the paper, where most printers print nothing; on paper they were lost. They now stand 5 mm or
  more inside the page, as the note and the line for the printer at the foot do.

## 0.61.4 — 2026-12-11

### Fixed

- Engraved scores with dense beams: `new` stopped with "staff track ... not accepted as a staff" (a string
  quartet: pages with many beamed runs). A beam between two staff lines, or a beam joined to a line, made
  a run that the staff search could not place, and the staff was not found. A second search now reads the
  runs that no staff took: it passes over a run inside a staff and lets a tall run stand for the line it
  covers. The safety gate counts a staff track whose centre the beams pull onto the staff lines as that
  staff.
- A beam just above a staff could be taken as its first line, and the staff was read one line too high
  (no warning). When the five runs from the next one fit the line gaps more evenly and the first run is
  weaker, the staff now starts one run lower.
- Bar numbers of an engraved (vector) score: printed numbers of two or three digits set in small type were read
  as their first digit ("10" as 1), or not at all when they stood high over the notes, left of the staff start or
  beside the first staff line. They are now read whole from the text layer of the PDF (text fonts only: a music
  font encodes noteheads as digits).
- Bar numbers: a movement with a pickup (or an incipit) was left out of the check against the printed numbers, so
  a false barline in it was never asked about, and every later system started one bar late. It is now checked,
  with the first bar as bar 0 when the printed numbers count it so. The bar questions can come in such a piece
  where they did not before.
- Every piece analyses its pages again once, at its next build (the analysis code changed).

## 0.61.3 — 2026-12-11

### Fixed

- Part labels: the bracketed numerals "[I]", "[II]" and "[III]" before the staves of a system were never read
  (La Rubina: the parts were Staff 1 to Staff 4). A label box was read only up to 1.8 staff spaces high, and OCR
  read the numerals as "[1]" or nothing. A box up to 3.2 staff spaces high is now read when it is less than
  4 staff spaces wide, and when OCR gives no word, the upright strokes between the brackets are counted.
- Every piece analyses its pages again once, at its next build (the analysis code changed). The part names of an
  existing piece change only by `parts` or an analysis again (item menu `a`, `partitor analyse ID`).

## 0.61.2 — 2026-12-11

### Fixed

- Multi-bar rests: a bar with only a whole rest was not taken as a rest bar when a thick or bent staff
  line of the scan left a run of one or two rows through the bar that touched the rest. The rest and the
  run were read as one block many spaces wide. Pieces 0.2 staff spaces high or less are now no ink for
  this test, as they were already when they stood alone. A run of rest bars can now be one multi-bar rest
  where it was printed bar by bar before (Grillo, Bassus bars 73 and 74).

## 0.61.1 — 2026-12-11

### Fixed

- Bar numbers: a split bar proposed at a repeat from the bar widths stayed after a false barline was
  removed, although the bar after the repeat was a full bar then (the false barline had cut it in two short
  pieces). With the default yes, the system started one number too high (89 where the score has 88). The
  proposals are now made again after the barline questions. A split that is gone is dropped; where the
  short bar before the repeat is the first bar of its system, it now completes the last bar of the system
  before, and the question says so. The bar number questions then come again.

## 0.61.0 — 2026-12-11

### Changed

- Ambitus: a new piece prints no range read from the notes. Measured on the benchmark pages, the lowest
  and highest notes read from the noteheads were right for 79 % of the part extremes; a printed range
  needs 90 %. The ranges are still read and saved. A range typed for a part, or `on` for a part, prints.
  The new setting `ambitus` (`auto` or `off`; `partitor set ID ambitus=auto`, the **Settings** form)
  prints the ranges from the notes for the whole piece again. A piece made before 0.61.0 keeps its
  ambitus. With the setting off, the proof shows no ranges from the notes and the wizard asks no
  ambitus question. KNOWN-LIMITS.md says why.

## 0.60.4 — 2026-12-11

### Fixed

- Parts: a word of the staff above that touches a bracketed label of the staff below (a lyric "Man-"
  joined to the ")" of "(Alto)") went with its ink to the staff below and printed above its first
  system. The joined piece is now cut at the top of the label: the part from there down is label
  and is removed, the part above is decided as text between the staves.
- Every piece analyses its pages again once, at its next build (the analysis code changed). The ambitus and the
  clefs of an existing piece are read again only by an analysis again (item menu `a`, `partitor analyse ID`): a
  build keeps the values saved in the piece.

## 0.60.3 — 2026-12-11

### Fixed

- Bar numbers: a doubtful barline in the system of a bar-number problem, before the first printed number
  of that system, was never offered for removal (the bar check question and the `d N:I` fix), and a
  possible barline there was never offered to add. The count of that system's printed number includes those bars, so the false
  barline stayed in the parts. Both lists now include them.

## 0.60.2 — 2026-12-11

### Fixed

- Bar numbers: a kept printed number where the barlines count more bars than the print, and no barline
  before it is doubtful, gave no problem. The parts then show those bar numbers twice (at the end of the
  system before and at the start of the system with the printed number). Now the problem list shows
  `bars.kept` with the bars printed twice and asks for the false barline on the proof. A piece made by an
  older version (without the doubtful barlines in its record) shows it too. A count behind the print
  stays silent: no bar is printed twice.

## 0.60.1 — 2026-12-11

### Fixed

- Ambitus: the noteheads of a staff were not read when one ink pixel stood at the top left corner of the search
  window (6 staff spaces above the staff, after the clef). The staff then had no ambitus, and a staff of stemless
  notes could be printed as a rest.
- Every piece analyses its pages again once, at its next build (the analysis code changed). The ambitus and the
  clefs of an existing piece are read again only by an analysis again (item menu `a`, `partitor analyse ID`): a
  build keeps the values saved in the piece.

## 0.60.0 — 2026-12-10

### Added

- Web version: **Try as a group** in the Groups form tries a group that the piece does not have, as
  `partitor plan ID --group NAME=PARTS`. Nothing is saved. The item menu then shows a box **Trial**
  with the page-turn options of that group (read only, with **Show every option**), **Keep this
  group** (makes it) and **Close**. C51: Yes; G7 closed (`docs/CLI-WEB-PARITY.md`).
- Item menu: the answer `f --group NAME=PARTS` runs that trial and asks nothing. The next item menu
  sends its rows to a page as `trial` (`docs/DESIGN.md` §12.6). The printed text of `plan` does not
  change.

## 0.59.2 — 2026-12-10

### Fixed

- A movement header over the first bar of a system ("2. Laudate Pueri") now restarts the bar numbers also when it
  starts up to 10 staff spaces after the staff start (after a long clef, key and time signature). Before, the limit
  was 6 staff spaces: in a score of several movements three of six movements were numbered on from the movement
  before, and the bar-number check reported differences there.
- Every piece analyses its pages again once, at its next build (the analysis code changed).

## 0.59.1 — 2026-12-10

### Fixed

- Scans: a staff whose lines bend away from their rows at the start (a page curl near the binding) and that was
  found more than 4 staff spaces right of the other staves now starts where its lines start. Before, its start
  came after the clef, and the clef was read on the first notes: for example two small staves in a bracket read
  two alto clefs; the top one now reads its treble clef. On a scan of two pages the start does not move across
  the gutter onto the lines of the facing page.
- Scans: a system that starts 1-4 staff spaces right of the other systems of its page no longer takes their start
  when a bracket or brace, not its staff lines, stands in between. Before, its start was moved onto the bracket.
- Every piece analyses its pages again once, at its next build (the analysis code changed).

### Known limits

- At a bent line start the clef is still read with the average line rows, and it can be read one line off (a
  treble clef as G1, a bass clef as F3). See `docs/KNOWN-LIMITS.md`.

## 0.59.0 — 2026-12-10

### Changed

- The check of the bar numbers (the count of barlines against the printed numbers) now goes on past a split bar
  (the two short bars around a repeat that count as one). It counts the split bar as one bar, as the parts number
  it, also while the split is only proposed and not yet answered. Before, the check stopped at the first line with
  a split bar: a false barline before it was never asked about, and the lines after it could keep wrong numbers
  (seen on a scan of 12 pages). When the printed numbers count the two halves as two bars, they are compared with the plain
  count.
- In a score with a split bar, printed numbers that fit neither way of counting (a false barline stands before
  them) are now taken to count the split bar as one bar, as the split rule says; before, they were taken to count
  the halves as two bars, and the lines after the split were one bar short. The parts and the check now count the
  same way. A piece with a split bar gets these numbers at its next build.

### Removed

- The note "split bar in …: the printed numbers of … system(s) from there on are not checked" (problem
  `bars.unchecked`, its help topic and its row in the operator guide): those numbers are now checked.

## 0.58.2 — 2026-12-10

### Fixed

- The proof: the label of a ringed lowest or highest note near the right edge of the page ran past the edge and was
  cut (for example `Bass Trombone low E2, bar 8`). It now moves left, under or over its ring, so the whole label
  stays on the page. A label at the top or bottom edge moves in the same way. Other labels stand where they stood.

## 0.58.1 — 2026-12-10

### Added

- The golden check (`tools/g0_golden.py`) has two more cases. `build:hbar-end` builds a line with an H-bar of two
  rest bars beside a bar of notes, stretched to the width: it differs when the 0.39.1 justify fix is taken out.
  `lib:fold` builds an 18-page score with `foldouts: on` for one part, which makes a real fold-out (the sheets, the
  flaps and the assembly steps); the check fails when the rebuild writes no fold-out sheets. The older fold-out
  step made none: its part had one page. The text of the assembly steps is now compared too.
- `make_score_pdf` of `tests/support.py` takes `rest_bars`: a rest block and no notes in the bars named.

## 0.58.0 — 2026-12-10

### Changed

- `plan` and the page-turn form of the web app leave out the sizes at which a system is wider than the text:
  systems are never cut, so these sizes are not options. One line under the table (and under the list of the web
  app) says how many sizes are left out, and why for the smallest of them. The numbers of the other rows stay.
- **Save zip** of the web app leaves out the list of changes (`<id>-history.jsonl`). The zip holds the piece; the
  piece opened from it starts a new list, so `partitor history` and **Take back the last change** have no earlier
  change to give back. A zip of an older version that holds the list opens as before.
- The hint `?` of the bar numbers menu says that it also gives the help (`? notes, an example and help`).

### Not changed

- Part file names keep the form `<NN>-<part>-<Composer>-<Title>--<id>.pdf`. The `--` is the separator before the
  id that scripts match (`docs/LIBRARY-LAYOUT.md`); punctuation of the title gives no hyphen of its own
  (`Sonate: Allegro` gives `...-Sonate--<id>.pdf`). A new test checks this.

## 0.57.0 — 2026-12-10

### Fixed

- A value that `set` refuses in the settings form of the item menu (`s`) or in the range form of the ambitus menu
  keeps the form open. The form is asked again with the refusal (`set: paper: one of letter, a4, ledger`), and the
  web app shows it in the form, where a screen reader says it at once. Before, the answer went back to the item menu
  and the reason was only in the closed log.
- The web app: after **Yes** to "Build now?" of a new score, the status line ends with "Finished: building the
  parts.". Before, it named the first step ("Finished: reading the score.").

### Changed

- Help (`general.to-web`): a piece from Linux that is opened in the web app is read again on a scan (the text of
  the pages). The title, the composer, the part names and the bars stay as the folder has them, and the parts are
  the same as a build on Linux. A new Node test (`NodeHybridTests`) makes an item on Linux, saves its zip, opens it
  in the engine of the web app and builds it.
- Tests: synthetic scores that ask `bars.add_barline`, `bars.keep_printed` and `parts.drop_above`, and checks of
  the place that each of these questions frames on the page.

## 0.56.0 — 2026-12-10

### Fixed

- `build --out` on a bare PDF writes into `parts.new/` and replaces `parts/` only when no check failed, as the
  library flow does. Before, a stopped build left a part half written in `parts/`.
- The item record (`<ID>-score.yaml`) and the line files (`lines/*.lines`) are put on the disk (`fsync`) before the
  rename that makes them current. After a power loss the file is the old one or the new one, not an empty one.
- The analysis cache removes temporary files older than an hour that a killed process left in `cache/`, and a stop
  (Ctrl-C) while it writes leaves none. The age, not the process number, says that a file is stale: a library on a
  NAS may be used by other computers.
- A bar edit that no longer fits its line is warned once in a command, not twice (the layout step and the page
  analysis of a build both warned it).
- The `workers:` line of a build in a menu session is about that build only. Before, it gave the largest worker of
  every build of the session. The peak of each worker now comes from `os.wait4`.
- `partitor` refuses a `PARTITOR_LOG_DIR` with a space or another character outside letters, digits and `. _ / -`,
  as `partitor-init` does for the library path. The sandbox list of writable folders is split at spaces.
- `partitor-install`: after a system upgrade to another Python version, the venv is made again (`--clear`) and the
  packages are installed for the new Python. The stamp in the venv holds the Python version as well as the hash of
  `requirements.txt`; the first install after this release installs the packages once more.
- `platforms/browser/deploy-browser.sh`: the public app takes a tag whose CI run passed all required jobs, as the
  draft release does. The best-effort macOS job is not required: the deploy no longer waits for it, and its failure
  no longer stops the deploy.
- `tools/build-operator-doc.py` names the Python that lacks the module and says to run the tool with the system
  Python, as `tools/check-repo.sh` does.
- `tools/m0_depmap.py` gives the same clusters on each run: it feeds the graph in sorted order.

### Changed

- The `np.int64` arrays of `vision.py` and `ownership.py` are values or lookup tables, not `np.repeat` counts or
  `np.bincount` input: safe in 32-bit WebAssembly. The engine tests that run in Pyodide (`NodeEngineTests`) now also
  cover the staff line histogram, the chain of owners, the header titles and the merge of two staff sizes.

## 0.55.0 — 2026-12-10

### Changed

- New platform hook `can_fork` (hook API 5): may the engine fork worker processes. Linux: `os.fork` exists, as
  before. The browser pack says no: Pyodide has `os.fork`, but a fork cannot work in WebAssembly. `--jobs 4` in
  the browser now runs one job with one `jobs:` warning; before, the engine tried a fork and the command failed.
- A system that cannot fork (Windows, the browser) warns about it only when more than one job was asked
  (`--jobs` or `PARTITOR_JOBS` above 1). Before, every run of more than one page on Windows gave the warning.

## 0.54.1 — 2026-12-10

### Changed

- Advanced guide, "Find a piece": the keys `n` (a new piece from the inbox) and `q` (quit) are in the table, and `/words`
  names every field it matches (id, folder name, composer, title, subtitle, parts).
- Advanced guide: the `pages` table shows the page numbers printed on the part. A title page has none, so a PDF viewer
  shows each page one higher.
- `docs/RELEASING.md`, order of the full gate, step 1: the tests that read documents are the `DOC_TESTS` and
  `PACK_DOC_TESTS` lists of `tools/doc-gate.sh`, not a second list that had drifted from them.

## 0.54.0 — 2026-12-09

### Added

- The item menu sends more data to a page (`docs/DESIGN.md` §12.6); the printed text of the CLI
  does not change:
  - `plan.option`: every option of the part, each with `default` (as built, or the best of its
    paper: the rows of the table without `--all`). The web version shows the default view and
    **Show every option** (C50: Yes; G6 closed).
  - `item.menu` `history`: every saved change, not only the newest 20 (about 100 bytes an entry;
    21 entries of a piece with much work: 2.1 KB), and `history_shown`. **History of changes**
    shows the newest 20, then **Show all changes** (C13: Yes; G10 closed).
  - `item.menu` `notes`: what the CLI prints before the item menu (a newer partitor saved the
    piece; a new analysis finds more on it). The web version shows them above the problems (B10:
    Yes; G18 closed).

### Changed

- The test count rises from 1964 to 1970.

## 0.53.0 — 2026-12-09

### Added

- Web version, controls of the musician page for functions that only the command line had:
  - **Pages of** a part: **Bring the first systems of the next page up** (`pages --move PAGE=-N`;
    C54: Yes; G4 closed).
  - The cue form: **More options** with the size, the bar whose left barline meets the part's, and
    the note to align without fit (`size=`, `anchor=`, `align=`). The page refuses what the parser
    refuses, in its words (M46, M47, M48: Yes; G8 closed).
  - **More** on a card: **Draw the proof again** (`proof ID`; C57: Yes; G9 closed) and **Name the
    files after the title** (`rename ID`; C16: Yes; G14 closed).
  - **Find a piece** above the cards: the same fields as `list words` (C03, C05: Yes; G11 closed).
  - **Save the Log**: the Log of the visit as a text file; nothing is uploaded. The browser keeps no
    run logs, by decision (C17, E06 stay Partial; G12 closed).
  - **Logo on the parts**: give a PNG (1 MiB at most) or remove it. It is the library logo of the
    browser, `/partitor/logo.png`, where the build finds it as on Linux; `logo=off` still turns it
    off. **Save zip** holds one piece, not the logo (S24: Yes; E07: N/A; G16 closed).
  - **Open a folder…** opens an item folder, also one of a Linux library (B08: Yes; G17 closed).

### Changed

- The test count rises from 1954 to 1964.

## 0.52.0 — 2026-12-09

### Added

- Web version: **Stop** while partitor works (B03: Yes; gap G2 closed). The button stands at the
  end of the status line during an analysis or a build. The page writes one byte of shared memory
  that Pyodide reads as its interrupt buffer, and the engine stops as at Ctrl-C (exit code 130).
  A step inside a library (OpenCV, PyMuPDF, Tesseract) ends first, so the page says "Stopping…"
  until then. What partitor saved before stays; a build that stops leaves the parts as they were.
  A stopped command ends as any command, so the page offers no **Continue where you stopped?**
  after it. At a question the form keeps its own **Stop**.
- Web version: one tab only (B04: Yes; gap G3 closed). The musician page and `/dev` hold one Web
  Lock (`web/onetab.js`). A second tab of the same browser does not start partitor; it says that
  partitor is open in another tab and offers **Use this tab anyway**, which moves partitor to it.
  The first tab then stops as if it were closed, and the new tab offers **Continue where you
  stopped?** for a command that ran there. Without Web Locks the page starts as before and says why
  in the **Log**.

### Changed

- `platforms/browser/tests/node-run.mjs` can stop the engine at the Nth event of one kind, as the
  page's **Stop** does (a test of the browser pack).
- The test count rises from 1943 to 1954.

## 0.51.2 — 2026-12-09

### Added

- `platforms/browser/tests/test_cli_web_parity.py` keeps `docs/CLI-WEB-PARITY.md` complete
  (gap G1: closed). It reads the inventory of the command line from the code (commands and
  options, menu keys, answer forms, each cue option word, settings, environment variables, the
  Linux tools) and fails when an item has no row, a status is not a word of the legend, an ID is
  used twice, the "Summary" counts differ from the rows, the "One part" column differs from
  `PART_SET_KEYS`, a gap names a row that does not exist, or a bold control name of a row with a
  page path is not text of the page. `tools/doc-gate.sh` runs it (new list `PACK_DOC_TESTS`), so a
  docs-only change cannot break the table; `tests/test_ci.py` checks that list.
- The table is linked from the browser README, `CONTRIBUTING.md` and `docs/DESIGN.md` §12.6.

### Changed

- `docs/CLI-WEB-PARITY.md`: the decisions of the operator (2026-12-09). C23 (`analyse --all`) and
  C15 (`reid`) are on `/dev` only; C56 (`pages --dry-run`) is N/A, because **Take back** in
  **History of changes** undoes a move. Section 9 has a column "Decision": G5, G13 and G15 are
  closed by decision, G3 gets an escape for a second tab, and G7 is designed before it is built.
  New row B10 and gap G18: the page does not show the notes that the CLI gives before the item
  menu. Section 10: the table has no version column; a CHANGELOG entry names the row whose status
  changes ("C57: Yes").
- Browser README: "Later" no longer lists a form for the cue questions (there since 0.50.0) or
  speed work in general; it names what is left (one processor core for a job). "What works" says
  that 0.23.2 was the first test, and that the Node tests check `detect` and `new` again.
- The test count rises from 1928 to 1943.

## 0.51.1 — 2026-12-09

### Added

- `docs/CLI-WEB-PARITY.md`: each function of the command line compared with the web app (the view
  by function; the browser README keeps the view by question).

### Changed

- Browser README, the parity table: seven more questions are run in a browser on real scores
  (`parts.redetect`, `parts.drop_above`, `bars.pickup`, `bars.split`, `bars.remove_barline`,
  `bars.keep_printed`, `item.rename`). One row is still not run: `bars.add_barline` (no score at hand
  asks it).

### Fixed

- Web: the question about a short first bar is in plain words ("page 1, system 1: the first bar is
  short. Is it a pickup …, an incipit …, or neither?"), its buttons say **Pickup**, **Incipit** and
  **Neither** (not "p: pickup"), and the first bar is framed on the proof. The question sends the
  place of the bar (`at`); the prompt of the command line is the same.
- Web: after a resize (a phone that turns) the proof scrolls to the framed place again.
- The test count rises from 1925 to 1928.

## 0.51.0 — 2026-12-09

### Changed

- The proof says what its marks mean in plain words (Linux and the browser). The header of each
  proof page: `source page 7  ·  2 systems: choose the parts (red)  |  bar numbers in magenta (red:
  not as printed)  ·  orange ?: maybe no barline  ·  letter in a box: rehearsal letter`. One
  system: `1 system: choose the parts (red)`. A score whose barlines have no stroke between the
  staves: `no barline is marked: none has a stroke` in place of the orange part. The new line is
  not longer than the old one, so its font is not smaller.
- The label of a ringed lowest or highest note has no system id: `Canto high G5, bar 12` (it stands
  on its system).
- The line of page 1 of the proof: `range: Canto C4-F5 (by hand)  ·  …` in place of `ambitus: …`.
- The test count rises from 1916 to 1925.

## 0.50.0 — 2026-12-09

### Added

- Answers that were typed only:
  - Part names: `unjoin p5:4` takes back a join of two systems. partitor shows the time of an
    analysis, asks "Analyse again?", then takes the join back and analyses the score again
    (as `partitor analyse ID --unjoin p5:4`).
  - Item menu `m`: `clear` at the move question removes the manual page breaks and pins of the
    part (as `partitor pages ID PART --clear`).
  - `new`: `pieces` at the question of the pages reads the PDF (200 dpi, no text recognition, as
    `partitor pieces`), lists its pieces, then asks the pages again.
- Question data for the forms of a page (DESIGN.md §12.6): `ambitus.check` (part, range,
  suggestion, doubts, place); `bars.menu` (`systems`, `completes`); `bars.add_barline`,
  `bars.split` (`at`), `bars.keep_printed` (`view`), `parts.drop_above` (`views`); `cues.cue`
  (target, parts, long rests, cues, other parts, error); `pages.move` (the rows of the pages
  table); `short.part` (the short name of each part); `parts.names` (`joins`); `new.pages`
  (`pieces`).
- Musician page, forms in place of typed answers:
  - **Ambitus of** a part after an analysis: **Use** the suggestion, **Keep**, **Set this range**,
    **No ambitus**. In the ambitus form, a list beside each range: by hand, from the notes, from
    the notes also for a continuo part, no ambitus.
  - The bar form: **First bar of a movement** (**Pickup**, **Incipit**), **Number of a system**,
    **Rehearsal letters**, **A bar that completes the bar before it**.
  - **Cues of** a part: the long rests (**Cue in these bars**), the cues (**Remove**), a cue to add
    with its options, and **Also for these parts**.
  - Groups: **Change** fills the name and the parts of a group.
  - A barline to add, a bar that completes the bar before it, the system of printed numbers to
    keep and the systems above a title are framed on the proof.
  - **Pages of** a part (menu `m`): a line for each page; **Move the last systems to the next
    page**; **Clear the manual page breaks**.
  - **Short names**: a field a part, **Set**, **By the rule**.
  - Part names: **Take back the join** in the fold **Systems**.
  - The pages of a new score: **Find the pieces of this PDF**, then a button a piece.

### Changed

- Musician page: plain words for the questions of menu `t`, the rename of the files and the short
  name; a question whose choices are its only answers (paper, pickup) shows no text box. The menu
  button `s` says **Settings** (it opens the settings form since 0.49.0).
- `partitor pieces` and `new` share one function for the pieces of a PDF (`build.find_pieces`).
- The test count rises from 1883 to 1916.

### Fixed

- Take back a join (`analyse --unjoin`, and `unjoin` in the part names): the names from before the
  join are again restored when a later system has more staves than the reference (a choir that
  starts later). Since 0.48.0 the saved names are those of the label reference, but the check
  compared them with the fullest system: the warning "do not fit" came, and the names, groups and
  maps were lost.
- A join made while the reference system waits for its answer (asked again with `s SYSTEM`) saves
  the names of its suggestion, not of the fullest system, so that taking the join back restores them.
- Musician page: the bar-number field of the bar menu is narrow again; on a phone it went 48 px past
  the page.

## 0.49.0 — 2026-12-09

### Added

- Item menu `f PART`: after the table of the page-turn options, partitor asks which option to set
  (`plan.option`; Enter sets none). A number sets it as `partitor plan ID PART N` does.
  `partitor plan` itself still does not ask.
- Item menu `z N`: take back change N of the history (it asks first, as `z` does for the last
  change).
- Part names: `s p7.s1` (or the number of the system) asks that system again after the names:
  each staff gets `?`, the old map is the suggestion; a system that was left out is put back.
- Item menu `s` shows the settings first, as `partitor set ID` does.
- Musician page:
  - **Fix page turns** and the fix of a page turn while the part plays open the form **Page turns
    of** the part: each option with its paper, staff size, pages and turns; **Use this option**.
  - Under **All commands**: **Build some parts…** and **Page turns where the part rests, some
    parts…** (a list of the parts to tick).
  - **History of changes**: the last 20 saved changes, each with **Take back**.
  - Part names: **Same part as…** (join two parts on two staves), **Keep only staff…** (for a part
    on two staves or more), and the fold **Systems** with **Give the parts of this system again**.
  - **Settings** (menu `s`): a form for all parts or one part; **Save settings**.
  - **Delete this piece…** under **More** on each card: the dialog offers **Save zip first** and
    **Delete**. The piece stays gone after a reload.
- Question protocol (DESIGN.md §12.6): item.menu data `outputs` and `history`, `history_count`;
  `plan.option` data; item.set data `keys` and `parts`; parts.names data `systems` and the
  `staves` of each part.
- The parity test checks that each item-menu key that takes words has a page path.

### Changed

- Item-menu help: `z  take back the last change  (z N)`.
- Help entry "A page turn of a part comes while the part plays": the steps of `f PART` and of
  **Fix page turns**.
- The test count rises from 1860 to 1883.

## 0.48.0 — 2026-12-08

### Added

- A new part from a system: a choir or an instrument that starts later in the score. In the
  question of a system, the answer `n` asks the name of the new part, then asks the same system
  again with the new part in the list. The new part is saved with the answer for that system, in
  score order (after the part of the staff above it; the part numbers after it move up by one),
  and all parts are built again. A new part that no staff uses is not saved; `b`, `d`, `j` and `q`
  leave none. The next systems with the same staves and clefs get it as their suggestion, and `z`
  takes the new part and the map back together. A line before the question says when a system has
  more staves than there are parts.
- Musician page: each staff list of "Which parts are these?" has **New part…**: a box with the
  name, **Add the part** and **Cancel**. A refused name comes back with the reason. A staff whose
  map names a part that is not in the part list says so. The rows are Top staff … Twelfth staff,
  not "Staff 4" (the name that a part without a label gets). A note says how to print two staves
  as one part.
- The answer list (`lib/partitor/answers.py`, new module of level 0): every form that the answer
  of each question can take, with its meaning, an example and how the musician page sends it. A
  question with more than one form checks its answer there first, and refuses an answer of no
  form with the text it printed before. The browser README has the table "What the page shows for
  each question", and a new parity test checks the table, the menu keys, the fixes of the problems
  and the answer forms against the page.

### Changed

- A map name that is not a part (an older answer, or a suggestion taken as it was) is a problem
  that must be fixed (`system.parts`), the system is asked again, `Enter` does not take such a
  suggestion, and the build stops before it writes a part. Before, the build wrote the parts
  without the music of that staff. An analysis again copies an old map into the suggestion only
  when each of its names is a part.
- An analysis again keeps the parts of each system that still fit (same staves, clefs that fit,
  every name a part), also where the new analysis is sure of another map; `why` is then
  `earlier answer`. It passes the names of the system with the most printed labels to the
  analysis, the system that the analysis takes as its reference: before, it passed the names of
  the fullest system, which the analysis dropped on a score where a choir starts later, so every
  name and new part was lost.
- The warning "names given" comes exactly when the given names are not used, and names the
  reference system: `parts:  9 names given; the reference system p1.s1 has 5 staves; names taken
  from labels`. Before, it compared with the fullest system: silent when names were dropped,
  and given when they were used.
- Menu `p` (and `partitor parts ID`) asks the systems that need their parts after the names. The
  fix "Give the part of each staff" and the step "Parts and names" thus reach the systems; on the
  musician page the fix passes the names form for this.
- One name check for a new part and a rename: not empty, not `?`, not the name of another part
  or of a group. A rename to a group name is refused now (two outputs would have one name).
- Before "Analyse again?" a line says that the parts of each system that still fit are kept.
- Take back (`z`, `history --back`): a change of the part count is taken back when every map
  then names only parts of the list (a new part with its map). It is still refused otherwise.

### Fixed

- Item menu `s`: a value with a quote that is not closed (`title="A`) stopped the menu with an
  error trace; it is now a warning.

### Item record

- No new key. `why: earlier answer` is a new value of a derived key (`docs/SCORE-YAML.md`).

- The test count rises from 1809 to 1860.

## 0.47.3 — 2026-12-08

### Fixed

- Release process: a tag gets its draft release when every required CI job passed. The macOS
  tests (best effort) no longer stop the draft when they fail or get no runner; 0.47.2 got no
  draft for this reason. A required job that did not pass still stops it. No change to the
  program.
- The test count rises from 1804 to 1809.

## 0.47.2 — 2026-12-08

### Fixed

- Help of the barline count (browser): a question with no default answer is "without a coloured
  answer", not "with no framed answer". From 0.47.0 the default answer has a fill, not a frame.
- Musician page: the unused spacing token `--sp-4` is removed. No visible change.
- The test count rises from 1802 to 1804.

## 0.47.1 — 2026-12-08

### Changed

- Musician page: each screen has one main action; a question about the proof shows over the proof
  column; a start error or a stop has a red rule; the progress bar moves during the first step.
  On the list of pieces only the first card (the newest piece) has a main action: **Build parts**,
  **Download parts** or **Continue**. **New score from a PDF** is the main action only when the
  list is empty. After a build, **Download parts** is the main action, not the first fix.
- The test count rises from 1796 to 1802.

## 0.47.0 — 2026-12-07

### Changed

- Musician page: the type and colours of partitor.ca (EB Garamond, Atkinson Hyperlegible,
  JetBrains Mono, bundled; SIL OFL 1.1). Three text sizes, small-caps headings, one box look, one
  control height. The fonts are files beside the page (the same origin), named in
  `THIRD-PARTY.txt` and `NOTICE`. Monospace stays only for machine text (commands, the Log).
  The default choice is the main action (filled) only when the screen shows no other.

### Fixed

- Musician page: the names form with many staves no longer goes under the proof.
- Musician page: the default choice no longer looks like keyboard focus.
- Musician page: the right edge of the proof image is no longer cut.
- The test count rises from 1788 to 1796.

## 0.46.2 — 2026-12-07

### Fixed

- Clefs: the small 8 under a treble clef (G8, a vocal tenor) was missed when the clef starts
  about 1 sp after the staff start: the 8 then stands near 2.8 sp, past the range searched, and
  may reach 4 sp below the staff. When no 8 is found in the usual place, partitor now looks again
  under the clef as found. On a scan page with four G8 staves, three now read G8; the fourth has
  its 8 joined to the clef of the staff below (`KNOWN-LIMITS.md`). A staff that read G8 before
  still does. There the 8 must be a tall digit (1.3 sp or more, 1.35 times as high as wide): the
  o of a label under the clef ("[o Cembalo]") is not taken for one. On that 42-system scan, seven
  staves change from G2 to G8, each with an 8 in the score; no other clef changes.
- Problems: a part that is not extracted gets no "another clef than the usual clef" problem. It
  has no part file that a clef could make wrong, and "The clef is correct" could not be stored
  for it.
- The test count rises from 1784 to 1788.

## 0.46.1 — 2026-12-07

### Fixed

- Release check of 0.46.0: the corpus of item files (`tests/data/items/`) has a file as 0.46.0
  writes it, with `ambitus.<part>.clefs_ok`; a test opens, checks and builds it and keeps every
  key. The "Item record" note of 0.46.0 was missing; it is added there. No change to the program.

## 0.46.0 — 2026-12-07

### Added

- Problems: "A staff has another clef than the usual clef of its part" has a fix, **The clef is
  correct**. In the item menu, `k`, pick the part and type `clef G2` (the clef that was read). The
  answer is kept in `ambitus.<part>.clefs_ok` of score.yaml: no system where that part has that
  clef is a problem any more, for example a voice part in the treble clef in every choir section.
  The same answer takes it back. Nothing is built again: the parts do not change. The web version
  shows the fix as a button on the problem.

### Fixed

- Clefs: a barline or bracket that ends at a staff (the last staff of a bracket or of the system)
  was read as part of the clef beside it. An F clef touching it read as G2 or C3, and the problem
  list said "clef G2 was read; the usual clef of this part is F4". Such a barline is now removed
  from the clef area as a barline through the whole area was before: a column with ink through
  97 % of the area from its top to the bottom line, or from the top line to its bottom
  (`clef.CLEF_BAR_SPAN`). On a 12-page scan with 42 systems, two staves of one system change, both
  to the right clef (F4); no other clef changes.

### Changed

- Web version, musician page: the rows of the part names, the ambitus and the parts of a system
  are one grid. The fields, check boxes and lists of all rows start at the same place; the label
  ends at its field. On a narrow form (a phone, or the half page of a tablet) the label stands
  above its field.
- Web version, musician page: the header holds the name and "Beta" only. A− and A+ are gone (the
  browser zoom changes the size; a size kept from before is cleared), and so is **?**: **help** at
  the bottom opens the same page, and each question has "Help for this screen". The developer page
  keeps its A− and A+.
- The test count rises from 1776 to 1784.

### Item record

The key of `<id>-score.yaml` (internal, `docs/SCORE-YAML.md`) that this release adds:

- `ambitus.<part>.clefs_ok` (default when missing: none): the clefs that the operator said are
  right for the part. An older partitor keeps it as it is.

## 0.45.5 — 2026-12-07

### Changed

- Web version: the analysis of a scan takes about 45% less time. A 12-page phone scan in Node
  on a laptop with an Intel i7-10610U: 704 s with 0.45.4, 395 s with 0.45.5. The output is the
  same.
  OpenCV in the browser has no SIMD and runs one thread: the line openings with a long kernel
  were up to 140 times slower there than on Linux, and the missed-staff check (a line across 35%
  of the page) took 18 s a page. These openings now use numpy (`vision.hopen`, `vision.hclose`,
  `vision.rows_with_run`) and give the same pixels as OpenCV; unit tests compare them on Linux
  and in the browser engine.
- Linux: the same output. The missed-staff check is faster; the other openings cost about 0.1 s
  a page more (operator's decision: a fraction of a second on Linux for a large gain in the web
  version, `DESIGN.md` §12.6).
- The test count rises from 1770 to 1776.

## 0.45.4 — 2026-12-06

### Fixed

- Install: "Uninstall" removes all three links (`partitor`, `partitor-init`,
  `partitor-install`).
- Page turns (`PLAN-AND-FOLDOUTS.md`): the limit of a size gives the real note ("system 6 is too
  wide: ... the text is ... mm"), not the note of the removed re-flow. The rest bars merge
  before the systems are laid out, not cut.
- score.yaml reference: `small_mm` is marked "not used since 0.39.0", as `reflow`.
- Contributing: the shellcheck line names the same scripts as CI. The module counts of
  `CONTRIBUTING.md` and `DESIGN.md` point to `tools/modules.txt`.
- Design: the status line names no old version; the run-log levels and the G0 case count are
  current.
- Web version README: no `/source` page (the footer links `SOURCE.txt`); the bar-number and
  part-number forms are no longer listed as later work.

## 0.45.3 — 2026-12-06

### Fixed

- Cue menu: a cue whose label has a space or a quote (`label="Canto I"`) is listed as a line
  that can be typed again (`label='Canto I'`). Before, the listed line was refused.
- Install: step 2 of `docs/INSTALL.md` checked out tag 0.4.0; it names the current tag now.
  The version check (`tools/check-repo.sh` and its test) reads every tag example, not only the
  first.
- Operator guide: the bar menu table has `r 4:1` (a doubtful barline is real). The live test
  (`tools/test-live.sh`) tries the key.
- Development: the G0 check (`tools/g0_golden.py`) covers the `--help` of `cue`, `cues` and
  `log`; a test holds its list to `docs/cli.json`.
- Comments: the engine header lists the options of `build` without the removed `--reflow`; other
  comments name the right DESIGN sections and the journal of the web version.
- The test count rises from 1769 to 1770.

## 0.45.2 — 2026-12-06

### Fixed

- Windows: the program did not bundle the help (`help.json`). `partitor help`, `partitor check`
  with open problems, item menu `o` and `?` at a question stopped with an error. The build now
  bundles it. Came with 0.33.0. No Windows build is part of this release check.
- The test count rises from 1768 to 1769.

## 0.45.1 — 2026-12-06

### Fixed

- Bar numbers: `partitor new` and `partitor analyse` stopped with an error at the bar-number step
  when the printed numbers of the source differ from the count at the first system of a
  movement (for example an upbeat numbered bar 0 that is not taken as a pickup). The web
  version had the same fault. Now the bar questions come as at any other system. Came with
  0.45.0.
- The test count rises from 1767 to 1768.

## 0.45.0 — 2026-12-06

### Changed

- Bar numbers: the questions "remove the doubtful barline?" and "keep the printed numbers?" have
  a default only where the count proves it. Remove: yes when the doubtful barlines between two
  printed numbers are as many as the bars too many. Keep: yes when no doubtful barline stands
  before the printed number. In every other case there is no default: the prompt ends `[y/n]`,
  Enter asks again and says why, and the web version frames no answer and shows what the count
  says. Before, the defaults were no (remove) and yes (keep): accepted together, they left false
  barlines hidden behind a kept number.
- The count runs between the two printed numbers, bar by bar: a false barline before a printed
  number in the middle of a line counts. A short bar after a repeat that is not joined to the bar
  before it makes the count prove nothing there.
- Schein test scan (12 pages, web version), every default accepted, 0.39.8 (bar code as 0.44.0)
  against 0.45.0: false barlines removed 0 → 5 of 8, real barlines removed 0 → 0, questions
  without a default 0, questions 27 → 24, systems with a wrong first bar 12 → 6 of 42, last bar of
  the continuo part 113 → 110 (source 108). The continuo numbers equal the source up to bar 85;
  after it the bar after the repeat (p10.s3) still counts wrong (open item).
- The test count rises from 1750 to 1767.

## 0.44.0 — 2026-12-06

### Added

- Help: common problems for perfect parts: a wrong part name, a staff too small to read, a player
  lost after a long rest (cues), a wrong range before the first system, and a change that is not
  in the part file yet. Each gives the steps for the terminal and for the web version.
- Help: two questions on moving a piece between Linux and the web version: analyse on Linux and
  open the zip in the web version, and take a piece back with **Save zip**.
- A common problem may have its own steps for the web version (`do.web:`). The web version shows
  them under **Help for this screen**; partitor.ca shows both. A common problem without them
  shows its terminal answer, marked "In the terminal:".
- The cue questions have help (`?` in the terminal, the panel in the web version).
- The test count rises from 1747 to 1750.

### Changed

- Web version: **?** in the header and **help** at the bottom open the questions and answers of
  partitor.ca (with the help search), not the Download page.
- Help: the steps for the web version of each problem kind name the buttons of the page (for
  example "Choose Bar numbers", "Yes, it is real"), not "Validate the barlines", a title that the
  page shows only when a barline is in doubt.

## 0.43.0 — 2026-12-06

### Added

- Terminal: type `?` as the answer to any question for the help of that question; partitor then
  asks it again. `? words` searches the help (for example `? page turn while playing`). The answer
  `?` is not saved. In the bar menu, `?` prints the notes of the menu and then the same help.
- Web browser: **Help for this screen** under each question: the same entries as `?` in the
  terminal, and a box that searches the help (the search of partitor.ca). It runs in the page.
- One engine function chooses the entries for both (`helptext.help_pick`); the terminal search
  (`helptext.search_help`) finds the entry of every phrasing in `tests/help-queries.yaml` in its
  top 3, as the search of the website does.
- Operator guide, Advanced: "Help at a question".
- The test count rises from 1738 to 1747.

### Changed

- In the bar menu, `? words` searches the help; `?` alone prints the notes, then the help of the
  menu. The menu text stays the same.
- Help, "The wizard stopped": also found with "pressed q". The question "Which pages of the PDF are
  the score?" no longer shows the entry about two systems on one page.

## 0.42.0 — 2026-12-06

### Added

- Each question of the engine carries the ids of its help (`Question.help`): the entries whose
  `screens` name its key, then the kinds of the open problems (item menu, "Build now?"). A page
  gets them with the question; the terminal looks the same.
- A warning goes to a page as the event `warning`, with the id of its help entry when one fits:
  a bar count that differs, numbers not checked after a split bar, barlines added, no printed
  bar numbers, an uncertain part map, a turn while a part plays, no Tesseract, a library folder
  that cannot be read, and a piece saved by a newer partitor.
- The help entries name their questions (`screens:` in `docs/operator/help/`).
- `tests/test_question_help.py`: every id exists, every question key has help or is on a short
  "no help" list, and every `screens` key is a question key.
- The test count rises from 1727 to 1738.

### Changed

- Modules: `console` is level 1 (it reads the help ids from `helptext`); `parallel` and `runlog`
  are level 2.

## 0.41.0 — 2026-12-06

### Added

- Help search: `platforms/browser/web/help-search.js`, one search for the website and the browser
  version. It uses MiniSearch 7.2.0 (MIT), shipped unchanged in `platforms/browser/web/vendor/`
  (`NOTICE`). It searches the title, the other words (`asked`) and the text of each entry. No
  network, no language model.
- `docs/operator/help/synonyms.txt`: words that mean the same for the search (barline and bar line,
  bar and measure). `help.json` carries them as `synonyms`.
- `tests/help-queries.yaml`: 47 real phrasings and the entry that answers each. A test runs the
  search in Node and wants the entry in the top 3.
- The test count rises from 1719 to 1727.

### Changed

- Help, "How do I report a bug?": also found with "it crashed" and "error message".

## 0.40.0 — 2026-12-06

### Added

- One help source: `docs/operator/help/` holds the general questions (before in the website
  repo), the common problems (before `docs/operator/problems.md`) and the problem kinds (before
  only in `lib/partitor/help.json`). Each entry has a stable id and `asked`, the other words a
  user types for the same question. The format is in `docs/operator/README.md` ("help/").
- `tools/help-export.py` builds `lib/partitor/help.json` from the source (`--check`: exit 1 when
  the file is old). `tools/check-repo.sh` runs the check; `tools/doc-gate.sh` runs its tests. The
  terminal, the browser page and the website read this one file.
- `partitor help ID` also prints a general question or a common problem; `partitor help` still
  lists the problem kinds.
- The test count rises from 1708 to 1719.

### Changed

- `help.json` is format 2: `sections` in page order, and per entry `section`, `kind`, `title`,
  `asked` and `screens`; a general question or a common problem has `answer`. The browser page
  reads format 2.
  The fields of a problem kind (`see`, `why`, `check`, `steps`) stay the same.
- The operator guide (`docs/operator-flow.html`) reads the common problems from
  `docs/operator/help/problems.md`. The page is the same.

## 0.39.8 — 2026-12-06

### Fixed

- Web browser, on a phone or a narrow window: the proof came after the bottom line of the page, it
  was cut at the right, and a tall empty area followed it. The proof now comes after the questions,
  fits the width, and the bottom line comes last.
- Web browser: the card of a piece counted the large-print copies as parts ("16 part file(s)" for 8
  parts). It now says "8 part file(s), and 8 large-print copies".
- Web browser: **Save names** and **Make the group** gave no sign that they saved. The form now says
  "Names saved." or "Group saved.".
- Web browser: the status line said "partitor asks:" and "Done." for everything. It now names the
  piece, and what finished.
- Web browser: the bar form was called "Validate the barlines" also with no doubtful barline, and
  its text said "Collect your changes, then save" above a **Done** button. It is now "Bar numbers"
  when nothing is doubtful, and the text names the list and the button.
- Web browser: smaller wording fixes: the typed-command folds say "For experts"; **Stop**, **Later**
  and **Next problem** say in a tooltip what they do.

### Added

- The list of pieces of the browser version gives the number of large-print copies (`large`).
- The test count rises from 1706 to 1708.

## 0.39.7 — 2026-12-06

### Fixed

- Web browser: the forms of part names, groups and ambitus were not linked to the proof. A field of
  a part in focus now frames the first staff of that part on the proof. The problem "Staff N has
  no name" frames its staff too (before, it framed nothing).

### Added

- The part names, groups and ambitus questions give the place of each part's first staff on the
  proof, and so does the problem "Staff N has no name" (`proof.staff_place`, `DESIGN.md` §12.6).
- The test count rises from 1704 to 1706.

## 0.39.6 — 2026-12-06

### Fixed

- Web browser: the page showed the codes and keys of the terminal. The item menu buttons now say
  what they do (**Build the parts**, **Back to your pieces**, and so on), without a key letter; the
  key that lists the problems, which the page shows already, is gone. Clefs have their names
  ("French violin clef", not "G1"), places read "page 1, system 1" (not "p1.s1"), the first
  questions of a new score are full sentences, and the proof has the title of the piece, not its
  folder name. A piece card no longer shows the piece number (it is in the tooltip).
- The test count rises from 1703 to 1704.

## 0.39.5 — 2026-12-06

### Fixed

- Web browser: the new-score wizard never showed the problems; a score could be built with
  problems open, and they showed only later. "Build now?" now lists them first. When a problem
  must be fixed, **No** is the framed answer.
- Web browser: one problem came for each staff ("Staff 1 has no name", "Staff 2 has no name", and
  so on), and each opened the same form. Problems of one kind with the same fix are now one card
  with a list.
- Web browser: a step button (Parts and names, Bar numbers, and so on) was a filter, with a second
  button to open the step. A step button now opens its step. Build says "not built yet" instead
  of "(1)", which looked like a problem count.

### Added

- The question "Build now?" of `new` gives the open problems in its data (`DESIGN.md` §12.6).
- The test count rises from 1701 to 1703.

## 0.39.4 — 2026-12-06

### Fixed

- Web browser: **No** at "Build now?" in a new score ended on the list of pieces. It now opens the
  item menu of the new piece, for the edits that the question names.
- Web browser: a menu key that only prints (for example **f**, page turns, or **v**, review)
  showed the same screen again, and its text was only in the closed Log. The page now shows what
  the command wrote above the problems, also the `ERROR:` line of a command that stopped (for
  example a range that partitor refuses in the ambitus form).
- Web browser: after a build from the item menu the page said nothing and had no download. It now
  says "Parts built: N", opens the list of the parts and offers **Download parts**.

### Added

- The item menu question gives `said` in its data: the last lines that the command before printed
  after its last answer (`DESIGN.md` §12.6). On Linux the output does not change.
- The test count rises from 1697 to 1701.

## 0.39.3 — 2026-12-06

### Fixed

- Web browser: a browser too old for partitor (Safari before 16.4, for example on an iPad that
  stops at iPadOS 15) showed "Something went wrong: SyntaxError: Unexpected token '{'". The page
  now says "This browser is too old for partitor" and names the minimum: Safari 16.4 (iOS 16.4),
  or a recent Chrome, Edge or Firefox. The developer test page says the same.

### Changed

- Docs: the browser README names the minimum browser (Safari 16.4; Chrome 94, Firefox 93, Edge 94)
  and why (Pyodide 0.29.5 uses class static blocks).

## 0.39.2 — 2026-12-06

### Fixed

- Web browser: **Done** on the part names, groups and ambitus forms lost what was typed and not
  saved yet. Done now saves it first (the names, a new group, each changed range), then closes the
  form. An answer that partitor refuses keeps the form open with its error. A new group with only
  a name, or only ticks, says what is missing.
- Web browser: after a fix of a problem, the page said "Changed" with an **Undo** button before
  the form was answered, also when nothing changed. **Undo** then took back an older change. The
  page now says "Changed" only when partitor saved a change, and "No change was saved" else.
- Web browser: an answer given by a form (an ambitus range, a fix in the bar menu, Undo) no
  longer replaces the answers that wait. A piece opened with **Continue** goes back to the list of
  pieces again when its item menu ends.

### Added

- The item menu question gives `change` in its data: the number of the saved change that menu
  key `z` takes back (`DESIGN.md` §12.6).
- The test count rises from 1693 to 1696.

## 0.39.1 — 2026-12-05

### Fixed

- Justify: the H-bar of a merged rest now fills its bar. Before, the blank between the H-bar and
  the barline of its bar took a share of the extra space, so a stretched line showed a wide empty
  gap before the barline. That blank now stays as engraved, and the H-bar takes its share.
- The test count rises from 1692 to 1693.

## 0.39.0 — 2026-12-05

### Removed

- Re-flow: cutting the systems of a part at barlines for a larger staff. It was experimental and
  off by default. On a long real score it took two to three times the pages (a trombone group: 8
  pages became 25; a vocal part on Letter: 19 pages, against 9 on ledger), its bars kept the
  spacing of the full score, and a cut split a lyric hyphen that crosses a barline. The evaluation
  and the decision are in `DESIGN.md` §4.2 item 2. For a larger staff use paper `ledger`.
- With it: the `--reflow` option of `build`, the `set` keys `reflow` and `reflow_offer`, the
  re-flow question after a build, the small-print note, and the `re-flow` note of `plan`.

### Changed

- `expand` no longer proposes `reflow=on` when the page width holds the staff: the next step is
  one more staff space between the systems.
- `plan` estimates every row with the systems as the build makes them. A row whose staff size makes
  a system wider than the text cannot be made, and its note says how wide the system is and how wide
  the text is. `plan ID PART N` no longer sets `reflow`.
- `set ID reflow=on` (or `reflow_offer=on`) is refused and says why; `set ID reflow=off` removes a
  value an older version saved. A build of an item that still has `reflow=on` says that it is
  ignored and builds as without it.
- The test count falls from 1725 to 1692: the tests of re-flow went with it; three tests of the
  removal are new.

### Item record

- `layout.reflow`, `layout.reflow_offer` and `layout.parts.<part>.reflow` are still read and are
  ignored. `built.parts[].reflow` is no longer written. No key is added.

## 0.38.1 — 2026-12-05

### Changed

- Internal: the code that every build uses left the re-flow module. `hbars` draws the H-bar of
  a multi-bar rest and makes the merged measure; `prefixes` finds the clef and key at the start
  of each line (the rest merge and the cues use it). The re-flow constants of the prefix search
  are now `PREFIX_*`. No change in output. This prepares the removal of re-flow (`DESIGN.md`
  §4.2 item 2).

## 0.38.0 — 2026-12-05

### Added

- An item saved by any partitor version opens in any other version, on Linux and in the
  browser (`DESIGN.md` §12.10). `<id>-score.yaml` now carries a stamp: the schema format, the
  version that saved it and the version of its last analysis.
- An item saved by a newer partitor gives one warning per command (menu, `show`, `rebuild`,
  every command with an id; in the web app also on Open folder and Open zip): "record: ID was
  saved by partitor X; this is Y. Settings it does not know are kept but not used. Update
  partitor for the same result." The command then goes on.
- A key that this version does not know stays in the file at every save, also through an
  analysis again (top level, `bar_rules`, the settings of a part, an ambitus entry).
- The frame for a future change of format: a migration on load, and a copy of the old file
  (`<id>-score.format<n>.yaml`, kept, in the zip too). No migration exists yet.
- `docs/SCORE-YAML.md`: every key of `score.yaml` with its type, its default when missing, the
  version that added it, and whether it is a decision of the operator or an analysis result.
  `tests/data/items/` (old items) and `tests/data/score-yaml-contract.txt` (the released keys)
  are checked by the tests.

### Changed

- An analysis again keeps the answers to the bar questions (pickup, incipit, split bar, and the
  number set for a system with `f`) for each system that has the same bars; only the questions
  of new proposals are asked. Before, every answer was dropped and asked again, and a number set
  with `f` was lost with no message. An answer that no longer fits is named in a note.
- The help text at the top of `score.yaml` no longer says to change `page_header_sp` by hand.

### Item record

The keys of `<id>-score.yaml` (internal, `docs/SCORE-YAML.md`) that this release adds:

- `format` (default when missing: 1), `written_by` (missing: saved before 0.38.0),
  `analysed_by` (missing: analysed before 0.38.0).
- `bar_rules.answered` (missing: no answer kept; the bar questions are asked again).

## 0.37.0 — 2026-12-05

### Added
- Browser version: **Your parts** under the problems after a build: each part file with its pages and page turns. A part that turns while it plays has **Fix page turns**, which opens the page-turn planner (menu key **f**) for that part.
- Question protocol: `item.menu` gives `built`, the part files of the last build (empty while changes are not built).

## 0.36.0 — 2026-12-05

### Added
- Browser version: the steps of the work above the problems (Parts and names, Bar numbers, Clefs and ambitus, Groups, Page turns, Build), each with its count of open problems. A step shows only its problems; **Open:** goes to its menu.
- Browser version: forms for the part names (a name field and **extract** for each part), the groups (**Delete**, and a new group from the part boxes) and the ambitus (**Set**, and the suggested range). Each form answers with the typed command of the menu; the commands stay under **Type a command instead**.
- Question protocol: `parts.names` and `groups.change` give the parts, the groups and the error of the last answer; `ambitus.part` gives each part with its ambitus, doubts and suggestion; `item.menu` gives the steps.

## 0.35.0 — 2026-12-05

### Added
- Browser version: the open problems lead the item menu, one at a time, beside the proof: how bad it is, its text, why it comes and what to check (from `help.json`), the problem framed on the proof, and its fixes as buttons, **Later** and **Next problem**. A fix answers the engine's own questions (for example **b**, then `d 31:3`, then Enter), so the parts are the same as in the terminal. After a fix, **Undo** takes it back. The keys of the item menu wait under **All commands**; **r** (build) and **back** stay in view.
- Item menu key `z`: take back the last change (the history), after "Take it back?".
- The browser build puts `help.json` beside the page.

### Changed
- Problem list: a doubtful barline that a printed bar number later in its movement checks (the count agrees there) is **look**, not **harm**: "it is probably real". The frame of a doubtful barline is the barline itself, not the bars beside it.

## 0.34.0 — 2026-12-05

### Added
- History of the saved choices: each save that changes a choice (title, names, groups, ambitus, bar numbers, settings, cues, the parts of a system) adds one entry to `<id>-history.jsonl` in the item folder, with the values before and after. The file has a `format` field (1); score.yaml gets no new key.
- `partitor history ID` lists the entries in words; `partitor history ID --back N` puts back the values from before entry N (saved, not built) and draws the proof again. It refuses when the same choice changed again later (it names that entry), for an analysis, and when the number of part names would change.

## 0.33.0 — 2026-12-05

### Added
- `partitor help`: every kind of problem of `check` with one sentence; `partitor help KIND` says what you see, why it comes, what to check and what to do.
- Item menu key `o`: the open problems (as `partitor check ID`).
- `check` and key `o` say under the list what to do for each kind of problem in it.
- One help source, `lib/partitor/help.json` (`format` 1): a data file that the website and the browser version can read without the engine. Each entry has the text per screen (terminal, browser page) in a block of its own. The operator guide (Advanced, "The problem list") holds the same text; a test fails when they differ.

## 0.32.0 — 2026-12-05

### Added
- `partitor check ID`: the open problems of a score, worst first. Each problem says where it is (system, bar, part) and gives the answers that fix it, for example `Remove the barline after bar 76 in p9.s1: d 31:3 in the bars menu`. Severity: **blocks** (the parts are wrong until you answer), **harm** (the parts may be wrong), **look** (look at it once). `--json` gives the list as data.
- The problems found: a staff without a part, a bar count that differs from the printed numbers, kept printed numbers with doubtful barlines before them, a doubtful barline (no stroke between the staves), a clef that differs from the usual clef of the part, a doubtful ambitus, a page turn while the part plays, printed numbers after a split bar that are not checked, a part without a name.
- The review (`show`, menu `v`) and the end of a build give the count of open problems.
- Question protocol: the item menu sends the problem list (event `problems`, and `data.problems` of `item.menu`), so a page can show the same list.

### Fixed
- Kept printed numbers hid barlines that may be false: when you keep the printed numbers of a count difference, the doubtful barlines before it are now in the problem list (**harm**), with the answer that removes each one.

## 0.31.0 — 2026-12-05

### Added
- Before a long step, partitor says how long it will take: `analyse` (before "Analyse again?"), the part-name question that analyses again, "Build now?" of `new` and `rebuild` print `analysis time: 12 of 12 page(s) to analyse, about 14 minute(s) on this computer`, or that every page is in the saved analysis. The time is the median of the page analyses on this computer, kept in `cache/timing.json` of the item.
- Page cache: a page that is analysed again although an older saved analysis of it exists says why, once a run: `analysis cache: page 3 analysed again: the analysis code of partitor changed (saved by partitor 0.26.0)`. The entries keep the parts of their key for this; the key is unchanged, so saved analyses stay valid.
- Browser version: the card of a piece says how many pages **Build parts** must analyse first and about how long that takes.

### Changed
- Proof: the labels are larger, to read them in the proof column on a laptop: bar numbers 17 pt (11 before), system ids 20 pt, rehearsal letters 17 pt, part names 15 pt, ambitus labels 11 pt, the barline ticks longer, the staff numbers in the margin larger. A bar number that would overlap the one before moves right; the bar count of a system stands under its top staff.

### Fixed
- `new`: a stop at the composer question (`q`, or the end of the input) replaced the typed title by the suggestion. Each answer is now saved at once, so a reload of the browser page during the next question keeps it too.
- Browser version: a framed barline or system could be out of view when the proof had been drawn just before the question; the proof column now keeps it in view while the pages load.

## 0.30.0 — 2026-12-05

### Added
- Browser version: resume after a reload. During a command the worker keeps a journal of the changed files of the library (the analysed pages, the saved answers) in the browser's private file system. After a reload, or when the page closed, partitor puts that work back and asks **Continue where you stopped?**. **Continue** runs the command again with the answers given before (they stop at the first question that differs); for a new score it opens the piece.

## 0.29.2 — 2026-12-05

### Fixed
- Repository check: the npm files of the browser deploy (0.29.1) had no SPDX line; both have it now as an `spdx` field, which npm ignores. A new `npm install` drops it from the lock file; the check then fails until it is put back.

### Changed
- Browser version: the status says "Analysing page n of N", or "Page n of N: from the saved analysis" when the page cache has it, and "Writing the parts" after the last page of a build.
- Browser version: Yes/No questions no longer show `[y/N]`; **Stop** comes after the choices, not above them.
- Question protocol: the event `analysis` tells whether the page comes from the cache (`saved`); a build sends the event `stage` when it writes the parts.

## 0.29.1 — 2026-12-05

### Security
- Browser deploy: Wrangler and all its dependencies come from a lock file with hashes (`platforms/browser/deploy/package-lock.json`, `npm ci`), not from `npx` at the time of the deploy. The script checks the version of the copy it runs.

## 0.29.0 — 2026-12-05

### Added
- Bar menu: `r N:I` says that a doubtful barline (orange "?") is real. The mark goes away and no question offers to remove it. The same command again makes it doubtful again. A new analysis drops it when the system has another number of bars.
- Browser version: a suspect barline (button or tap) is framed on the proof and asked about: **No, remove it**, **Yes, it is real**, **Later**. The next one follows. **Confirmed barlines** lists the answers, each with **Ask again**.

### Changed
- Item menu: `e` and `c` read "larger staff size" and "smaller staff size"; `u` reads "cues: another voice above a rest".
- Browser version: the bar panel is named **Validate the barlines**; its buttons read **Check** and no longer change the bars at once.

### Fixed
- Browser version: a menu showed two highlighted buttons; the default choice now has the focus.
- Bar menu data: a score without any stroked barline offered every barline as doubtful, while its proof marks none.

## 0.28.1 — 2026-12-05

### Fixed
- Build: a part whose staves only rest on the pages that were read was reported as "no staves mapped". It now says "only rests on these pages: no part file".

## 0.28.0 — 2026-12-05

### Added
- Choices for the uncertain systems: `b` takes back the last answer and asks that system again, from the second system on. In the browser: **Back to the system before**. Answers of an earlier run, and answers before a join, cannot be taken back this way.

## 0.27.0 — 2026-12-05

### Added
- Browser version, bar menu: tap a barline on the proof to remove it, or tap inside a bar to split it at that place. The page names the bars and asks first. The lists work as before.
- Browser version: the question about a doubtful barline frames it on the proof, and the question about an uncertain system frames the system.
- Question protocol: the bar data gives the place of each bar on the proof.

## 0.26.1 — 2026-12-04

### Fixed
- The suggestion for an uncertain system follows the parts that play at the end of the system before: when as many parts have notes in its last bar as the new system has staves, those are suggested. Which systems are certain is judged as before.

## 0.26.0 — 2026-12-04

### Added
- Bar menu: `x` leaves without saving the edits made in it. In the browser: **Discard changes**.

### Fixed
- The suggestion for an uncertain system prefers parts whose clefs fit, where the cost is nearly equal (a tenor staff in G8 clef was suggested as a bass part in F4 clef). Which systems are certain is judged as before.

## 0.25.0 — 2026-12-04

### Changed
- Browser version, musician page: the question about an uncertain system shows that system, cut from the proof, with a list of the parts for each staff (the suggestion chosen) and buttons to accept, join with the system below, leave the system out or stop. No part numbers to type. The terminal is unchanged.

## 0.24.0 — 2026-12-04

### Added
- Bar numbers, `new` and the analysis questions: where the barline count runs ahead of a printed number, each doubtful barline (no stroke between the staves) is offered for removal, the latest first, named by the bar numbers of the proof (default: no).
- Browser version, musician page: the bar menu shows forms: buttons for the doubtful barlines, lists to combine or split bars, "keep the printed numbers", the changes not saved with Undo, Save, and "Show changes on the proof". Bars keep the numbers of the proof on the screen. The letter commands are under "All bar commands".
- Question protocol: a question can carry `data` for a page's own form.

### Fixed
- Browser version: the bar menu and the part names showed only the last lines of their text in the question box. The engine now gives the whole screen with the question.

## 0.23.5 — 2026-12-04

### Changed
- Browser version: the page cache is on. A second analysis (for example after a part list of another length) and the build read the pages that are analysed already (2 pages of a scan in headless Chromium: build 126 s before, 11 s now). All caches together stay under 150 MiB; a saved zip holds none.
- Browser version, musician page: smaller question and context text; a long explanation in a question shows as a short list under it.
- Browser version: `deploy-browser.sh` gives the public project a tag whose commit passed CI; a published GitHub release is no longer needed. In the beta a tag goes to the test project and the public project at the same time (`docs/RELEASING.md`, "Browser build").

## 0.23.4 — 2026-12-04

### Changed
- Browser version, musician page: a default or suggestion shows in grey italic in the answer box, and **OK** with an empty box takes it. The **Use: …** button is gone. The suggested part numbers of an uncertain system and the suggested ambitus show there too. The page says "blank" where the engine says "Enter".
- Browser version, musician page: "Details" is now **Log**; it opens when a command fails.
- Browser version, musician page and docs: the time of the analysis depends on the processor.

### Added
- Browser version, musician page: leaving or reloading the page during a command asks first (not on Safari for iPhone and iPad).

## 0.23.3 — 2026-12-04

### Changed
- `new`, part names: a list with a different number of names asks before the pages are analysed again (default: no).
- Docs: a change of text or layout only in the browser version may skip the test site (`docs/RELEASING.md`, "Browser build").

### Fixed
- Part names: a typo such as `1-Canto` for `1=Canto` was read as a list of one name, and `new` analysed all pages again without a question. It is now refused, with a hint.
- Part names: the message about an answer that cannot be used now shows after the list of parts, next to the question (the browser version showed it only in the engine output).

## 0.23.2 — 2026-12-04

### Changed
- Browser version, musician page: a **?** button beside A− and A+ opens the help on the partitor website in a new tab. The bottom line is shorter: the version, source, licences and help; it no longer links to the developer page (`/dev` still works). The engine output is under "Details".

## 0.23.1 — 2026-12-04

### Changed
- Browser version: <https://app.partitor.ca/> is open to everyone, without a log-in (a public beta). The musician page header says "Beta" only, and its A− and A+ buttons are small, with a fixed size. The test site moves to <https://test.partitor.ca/> and stays behind Cloudflare Access. After an upload to the public project, `deploy-browser.sh` says that the address must open without a log-in.
- Docs, browser version: a short "Limits for testers" list for musicians, the set-up of the public project, and how to lock it down again (`platforms/browser/README.md`). README, `docs/KNOWN-LIMITS.md` and `docs/RELEASING.md` name the two addresses.

## 0.23.0 — 2026-12-03

### Added
- Browser version: a first musician page at the site root (`index.html`), for the closed beta. It lists the pieces of the library (title, composer, status, part files) with Continue, Build parts, Download parts (a zip of the part PDFs), Save zip and Show proof. The questions of the engine show as forms: the lines they are about, a field, a button for the default, a button for each known answer, and Stop. A spinner, the seconds and the page of the analysis show the progress. Large type, with A− and A+; on a phone the header stays on one line. The developer test page moves to `/dev` (`dev.html`).
- Browser version: `deploy-browser.sh --ref TAG` builds and uploads an annotated tag from a temporary git worktree. The public Pages project (`partitor-app`, or `CF_BROWSER_PUBLIC`) takes only a tag with a published GitHub release; a deploy without `--ref`, or of a draft, is refused (`docs/RELEASING.md`, "Browser build").
- Browser version, musician page: the version of partitor and links to the source code and the licences, at the bottom of the page.
- Item menu: its question gives the menu keys as choices (`ITEM_MENU_CHOICES`), so a screen can show a button for each. The Linux menu text does not change.

### Changed
- Scans: the deskew and the dewarp of a page use partitor's own bilinear resampling (integer arithmetic) instead of OpenCV's. The result is the same on every computer and in the browser; before, OpenCV versions and processors gave slightly different pixels, and on one test page the browser read a clef as F4 where Linux read C4. A skewed or bent scan can give parts that differ by a few pixels from before; systems, parts, clefs and bars of the test pages did not change. Items analyse again once (the stage cache key includes `vision.py`). Vector scores are not changed (docs/DESIGN.md §12.6).
- Docs, browser version: the cause of the different results on scans is the deskew rotation (`cv2.warpAffine`), which OpenCV 4.11 (browser) and 5.0 (Linux) compute differently; `platforms/browser/README.md`, Limits.

## 0.22.0 — 2026-12-03

### Added
- Platform seam: two hooks, `ocr_runner` and `ocr_id`, let a platform pack read text with its own OCR engine instead of the tesseract program. The stage-cache key then names that engine. `hooks.API` is 3; a pack of API 2 is refused. On Linux nothing changes: no pack is installed, and partitor runs tesseract as before (docs/DESIGN.md §12.6).
- Experimental browser version (`platforms/browser/`): a static web page runs the engine inside the browser with Pyodide (WebAssembly). No server program and no upload: scores stay on the computer, and the library is kept in the browser's storage. OCR uses the WebAssembly Tesseract of tesseract.js-core through the new hooks. This phase has a developer test page only, not screens for musicians. `build-browser.py` assembles the site from pinned downloads and checks each sha256; `serve.py` serves it on 127.0.0.1 for tests. Limits: 5 to 8 times slower than native, OCR (Tesseract 5.1.0) and numpy and OpenCV versions differ from Linux, the browser can clear its storage (`platforms/browser/README.md`). Linux is not changed.
- Browser version: `platforms/browser/deploy-browser.sh` uploads the site to a private test site on Cloudflare Pages, for a live test behind Cloudflare Access. It reads the API token from the environment or from `.local/browser-deploy.env` (mode 0600), never prints it, and refuses a working tree with local changes. The site root (`/`) now opens the developer test page (`_redirects`).
- Browser version, developer test page: the proof shows in a column beside the questions; before the analysis has drawn it, the column shows the score. A command field runs any partitor command (for example `menu` or `rebuild <id>`). An item goes out as a zip (the whole item folder) and comes back from that zip or from an item folder, also one of a Linux library; an item with the same id is replaced only after a question. `new` now takes the chosen PDF also when the inbox holds other PDFs.
- Browser version: after an upload, the browser loads the new worker and engine. Before, it could keep an old `worker.js` from its cache with the new page, and then opening an item failed with "Cannot read properties of undefined". The page is not cached, and it loads the files of partitor with a build token in their address.
- Browser version, developer test page: one row of buttons at the top (New from PDF, Open folder, Open zip, the item list, Show proof, Save zip); the engine output fills the column, with the question directly under it and the command line at the bottom, as in a terminal. The explanations are under "Help".
- Browser version, developer test page: the blue question box also shows the lines just before the question (the last paragraph, at most 12 lines), for example the staves and the suggestion of the part-number question (`web/ask.js`).
- Browser version, developer test page: larger, high-contrast text for reading (engine output in a 16 px monospaced font, buttons at least 32 px high, a clear focus ring). The A− and A+ buttons change the size of the engine output from 12 to 28 px; the browser keeps the size.
- Browser version, developer test page: a spinner and the seconds since the start show while the engine works. They stop when a question waits for an answer.
- Browser version: the questions of the engine come to the page as data (the question protocol, hook API 4). The developer test page shows a bar with the page of the analysis ("page 4 of 12"), a button for each known answer of a question (yes or no, parts, inbox PDFs, paper), and the key of the question; the proof column follows the item that the item menu opens.
- Browser version, developer test page: while a question waits, the output box leaves out the lines that the blue question box shows; they come back with the answer.

- **BREAKING (platform packs):** hook API 4; a pack of API 2 or 3 is refused. Platform seam: the question protocol, the base of an engine API for screens. `console.ask` and `console.yes` take keywords that describe a question (key, kind, choices, item, context). Two new hooks: `ask_handler` lets a platform pack answer each question from the data (`console.Question`) instead of `input()`, and `event_handler` receives progress and state (`console.event`). Every question of the CLI has a key (for example `new.pages`, `item.menu`), a kind and the item it is about; the inbox PDFs, part numbers, paper sizes and the pickup choice come as choices. Events: `progress`, `analysis` (page n of N), `proof`, `built` and `item` (the item menu shows an item). `hooks.API` is 4; the Windows and browser packs follow. On Linux nothing changes: the console shows and reads the same lines (docs/DESIGN.md §12.6).

### Changed
- Docs: one core, no fork. Linux and the browser run the same `lib/partitor/`; a platform difference goes through a hook, and a core change keeps the Linux output equal (`docs/DESIGN.md` §12.6, `CONTRIBUTING.md`, `platforms/browser/README.md`).

### Fixed
- `new`: the page question says "Enter = all", but the typed word `all` stopped the wizard with "bad page range: all". `all` (any case) now means all pages, as Enter does.
- Browser version: `build` failed with "Cannot cast array data from dtype('int64') to dtype('int32')" when it justified a line. In WebAssembly the native integer is 32 bits; the counts of `np.repeat` are now of the native type (`lines.py`). Native Linux output does not change. A test runs the justify unit tests inside Pyodide (`platforms/browser/tests/node-unittest.mjs`).

## 0.21.0 — 2026-11-30

### Changed
- **BREAKING:** the item menu has new keys. A key is now the first letter of the word in its menu text. The menu has three sections: edit, check and build, advanced. The command names did not change.

  | Job | Before | Now |
  |---|---|---|
  | title, composer | `m` | `t` |
  | part names | `t` | `p` |
  | bar numbers and marks | `n` | `b` |
  | paper and number of pages | `a`, `p` | `l` |
  | analyse again | `y` | `a` |
  | see and move page turns | `l` | `m` |
  | back to the list | `b` | Enter |

- **BREAKING:** `l` asks for the paper, then for the number of pages, with the current values as defaults. No key steps through the paper sizes any more.
- `e`, `c` and `l` take a part after the key (`l Trombones`). Without one they ask, as before.
- An unknown key in the item menu is named (`no key y`).

### Fixed
- In the item menu, Enter at the page-count question set the count to `auto`. A part with its own number of pages lost it. Enter now keeps the current value.
- The part prompt of `e`, `c` and `l` numbers the parts as the part files and `rebuild` do. Before, a part that was not extracted moved the later numbers down.

## 0.20.2 — 2026-11-29

### Fixed
- `analyse --join` followed by `--unjoin` lost the part names that you typed, and the groups and cues with them. Taking back the latest join now puts back the part names, groups, skipped parts, cues and ambitus from before it. This also works after the answer `j` in the part choices. A join made with an earlier version has nothing saved: check its names.
- After an analysis with another number of staves, the part list could keep names that no system used.

## 0.20.1 — 2026-11-29

Developer tools and documents only. The program works as in 0.20.0.

### Added
- `tools/test-live.sh` tests an installed partitor: every command, every key of the item menu and the keys of the bar and cue menus, on a synthetic score. It changes no other library item. See `docs/RELEASING.md`, "Live test".

## 0.20.0 — 2026-11-29

### Changed
- BREAKING (bar menu): `a N:I [P]` and `s N:I` replace the forms with a space. Bar I of system N now has one form, `N:I`, as `m N:I` already had.
- BREAKING (bar menu): `d N:I` deletes the barline after bar I. It replaces `j N I`. Saved bar edits do not change.
- BREAKING (bar menu): `s K` (by repeat sign number) is gone. The menu lists the places after repeat signs as `N:I`.
- BREAKING (cue menu): `d N` removes cue N. It replaces `x N`.
- The help, the notes, the example and the hints of the bar menu and the build use the new commands.

### Added
- The bar menu takes a system id from the proof (`p8.s2`, `d p8.s2:3`) wherever it takes a system number.

## 0.19.4 — 2026-11-29

Developer tools and documents only. The program works as in 0.19.3.

### Changed
- `docs/RELEASING.md` describes the steps from a commit to a tag to a release, when to release, and the Windows setup program of a stable release.
- The local full gate runs the quick checks first and the full suite with `tools/test-parallel.py`. CI is unchanged.
- `tools/test-weights.txt` measured again, with the setup of each class; some times were far off.

### Fixed
- `tools/g0_golden.py check` counted a change of the help comment in `layout.yaml` / `score.yaml` as a difference in most cases, which hid other changes in the shortened diff. The comment lines are now left out of the comparison, and their number of files is printed. Existing goldens stay valid.
- `tools/test-parallel.py` could not run the tests of the platform packs: it found them, but a worker process could not import them by name, so the run failed with fewer tests than found.

## 0.19.3 — 2026-11-29

### Changed
- A barline with a time or mensuration sign close beside it is now counted directly, without a printed bar number. This applies when, on every staff of a system with 2 or more staves, the line stays within the outer staff lines, a narrow sign at least 1.4 staff spaces high starts close on its right, blank space follows it, and the sign is nearly the same on the staves. A line that fails stays an uncertain barline, as before.
- `partitor bars` names a system with a barline that the analysis added from the printed numbers: `barline added from printed numbers`. `bars edited` is for your own edits.
- A new analysis removes a bar edit that no longer fits its system, with one note. Before, the edit was kept, never applied, and warned at each build.

### Added
- A warning when a split bar rule stops the check of the printed bar numbers: it names the systems that are not checked. The analysis and `partitor bars` show it.

### Fixed
- A rehearsal letter was lost in a part with no staff in the system of the letter: inside a multi-bar rest, and on a bar that a system break cuts.

## 0.19.2 — 2026-11-29

### Changed
- Proof: when no barline of a score has a stroke between the staves (barlines drawn per staff; one-staff scores), no barline is marked with an orange `?`. The mark said nothing about any one of them. The page header of the proof says so. This applies to a score of 8 barlines or more.

### Fixed
- A page header with a page number near the outer edge of its row is no longer read as a movement title, also when that number differs from the page number in the PDF.

## 0.19.1 — 2026-11-29

### Fixed
- A warning time or mensuration sign at the end of a system: the barline before it is now counted by itself, with no later printed number. Before, it was missed, or a barline was placed at the staff end after the sign.
- In a part, a system that ends with such a sign now merges its rest bars into a multi-bar rest, and the sign stays beside its barline.

## 0.19.0 — 2026-11-29

### Added
- Missed barlines are found from the printed bar numbers. A barline with a time or mensuration sign close beside it is now kept as an uncertain barline. Where a printed number is N bars ahead of the count, and the systems before it hold exactly N such lines, the analysis adds them as `a` bar edits and names each one. Check them on the proof; `partitor bars` `u` takes one back. Earlier `k` answers do not stop this. Analyse an item again to get it.
- Where the number does not fit, the choices offer each uncertain barline before they ask to keep the printed numbers, and `partitor bars` lists them under the difference. `a` can now add a barline after the last one of a system.

### Changed
- When bars are missing, "keep the printed numbers" defaults to no. Keeping a number adds no barline: two bars stay one.

### Fixed
- The last bar of a piece was not counted when it was narrow and ended in a thin and thick final barline.
- A page header that begins or ends with its page number was read as a movement title, so the bar count started again at 1.

## 0.18.7 — 2026-11-26

### Fixed
- Windows icon: the stroke under the rectangle was past the right edge of the rectangle. The two now end on the same pixel column at every size (16 to 256 px). The stroke is also thinner. The icon shows in a Windows build made from this version or later.

## 0.18.6 — 2026-11-24

### Added
- A tag now makes its GitHub Release. The workflow `release.yml` starts after the CI run of a pushed version tag (`X.Y.Z` or `X.Y.Z-suffix`) has succeeded. It makes a **draft** release with the CHANGELOG section of that version as the notes (`tools/release-notes.py`), flagged as a pre-release when the tag has a suffix. A release that exists is not changed. You read the draft and publish it. Nothing changes for users of the program.

## 0.18.5 — 2026-11-24

### Changed
- A cue over a bar that a system break cuts (the same number on two lines of the source) reads the half that stands like the bar of the part: the first bar of its line, or the last. It read the first half only, so the cue of bar 88 of the test score showed the end of the bar before the double bar, not the "hast." where the trombones enter. A bar in the middle of a line of the part is read where it first stands, as before.

## 0.18.4 — 2026-11-24

### Changed
- Windows builds are made on request, not for each release (`docs/RELEASING.md`, "Windows builds"; `platforms/windows/README.md`). A stable release keeps its setup file; only the setup file of a pre-release may be removed. The operator guide says that the Download page offers the setup program only when a build exists. No program change.

## 0.18.3 — 2026-11-24

### Fixed
- A cue could carry notes of the bar before its first bar. The clef block of a cue is the start of the source line up to the place where its music starts; on a faint or wavy scan the rest of a staff line joined the clef to the first notes, so that place was found far to the right, and those notes were drawn as part of the clef. The search now leaves out long thin horizontal runs.

## 0.18.2 — 2026-11-24

### Changed
- `README.md` (the first page of the site) is revised: a shorter opening, the sections "Features", "For clarity" and "What you need", and the page-turn and behaviour lists in plainer terms. The bullet about the text menu is removed. No program change.

## 0.18.1 — 2026-11-24

### Fixed
- Cue `align=N` (and `sync=N`) put the cue at the wrong place on a real score. The note count took the strokes of the clef of the cue, the sharps, flats and naturals, and a rehearsal letter box over the staff of the part for notes. A note now needs a head or a beam at one end of its stem; the clef of the cue is skipped; ink more than 0.6 sp above the staff of the part is not read. The cue of bar 59 of the test score now stands with its half note over the entry of the part.
- The cues of a name that is no part or group any more (a part or group that was renamed or dropped) stayed in `score.yaml`, out of reach of the cue menu. `partitor cues` now drops them, names each, and saves. The build note says so.

## 0.18.0 — 2026-11-24

### Added
- Cue option `align=N`. The cue keeps its size and its spacing and moves sideways, so that its N-th note with a stem stands over the first note of the part in the bar where the part enters. Notes are counted from the left barline of the cue bar, as for `sync`: rests and whole notes are not counted, a chord is one note. The cue barline then does not meet the barline of the part. It does not go with `fit` or `sync`. If the note is not found, or the cue would start left of the staff or end past the line, the build says so and leaves the cue where it falls. Set it in the menu line (`3=59 align=3`) or as `align:` of a `cues` entry.

## 0.17.0 — 2026-11-23

### Changed
- The bar menu (`partitor bars`) and the item menu show their keys in two aligned columns, one key per row, in place of wrapped prose. No key is removed or renamed. The bar menu header says whether edits are saved, a legend explains N, I, B, K and P, and the result of the last command stands under the help, next to the prompt. The long notes (incipit, clef stub, proof marks) moved to `?`, with the example.

- The build output is shorter. A part line names its file, not its whole path; the item folder is said once at the end. A rebuild prints one verdict, not two, and a clean run ends with `ALL OK (12 s)` and no counts; a warning or a failure still shows the counts and each text. The analysis line of a page shows `sp`, `skew`, `dewarp`, `discard` and `review` only when the page is unusual (a skew of 0.1° or more, a dewarp, or a page to review). The lines of the parts after a build list only the parts kept from before.

### Added
- The menu names the online documentation, https://partitor.ca, once at start.

## 0.16.3 — 2026-11-23

### Added
- The proof marks the barlines that may be false. A barline found without a stroke through the gaps between the staves is drawn as an orange tick, and the number of its bar ends with `?`. A note stem, a time-signature digit or the edge of a clef that stands at one place on several staves looks like a barline; on a scan of five such false barlines all were orange, and two real barlines too. What the analysis finds does not change. The flag is the new key `weak` of each system in `score.yaml`; it follows the bar edits `j` and `a`. Analyse again to get it for an item made before.

## 0.16.2 — 2026-11-23

### Fixed
- A damaged entry of the analysis cache could raise an error (`OverflowError`) in the reader and stop a build, in place of being analysed again. The reader now reads the whole file first, so that its checksum is checked before the data is read, as the reader of saved lines does since 0.11.0. An entry that fails any way is a miss and is analysed again.

## 0.16.1 — 2026-11-23

### Fixed
- The check of the barline count against the printed numbers skipped a whole movement when it had a split bar, so false barlines before the split went unreported (a piece with a split bar near its end was not checked at all). It now checks the systems before the first split bar. A movement with a pickup or an incipit is still left out.

## 0.16.0 — 2026-11-23

### Added
- The proof shows where the count of bars is probably wrong. The number of a bar is red when the source prints another number at that bar (`78 (printed 75)`), and the first number of a system is red when it does not follow the last number of the system before it (`5 (after 6)`). Under the name of each system the proof says how many bars partitor counts in it, so a system with too many bars is seen at once. The header of each proof page says what red means.

## 0.15.2 — 2026-11-23

### Fixed
- A cue over bars of a system that has more bar numbers than barlines is left out, and the build says why, in place of a cue over the wrong bars. 0.15.1 numbered the bars of a system with one number more than barlines; that is right only when the system ends inside a bar. With a barline at the end, the extra number is a stub bar at the start (a false barline next to the clef) and every number would be one too low: such a system has no bar numbers again (as before 0.15.1), and a cue whose source part has such a system names it. Check it with `partitor bars`.
- A rehearsal letter or the bar number of a system under a cue stood above the cue, as if it belonged to the cue. It stays on the system, just above the staff, and the cue stands above it. The height of a cue and its name is kept clear by the page layout (the name no longer touches the system above).

## 0.15.1 — 2026-11-23

### Fixed
- A cue on a system that is not right-justified: when the bars of a system that the cue does not cover have no blank gap to widen, the system stayed short of the right margin. The bar under the cue now takes the space, and the cue is padded in its last bar, so that its barline stays on the barline of the part.
- A cue over bars that the part plays was left out ("bar 58 is not in the systems"), when its system ends inside a bar (no closing barline): the bars of that system had no numbers. They are numbered now (`strips.group_bars`).
- A cue over bars that the part plays, at the start of a system, no longer hangs its clef out to the left of the staff.

## 0.15.0 — 2026-11-23

### Changed
- BREAKING (messages): more messages said "line" for a row of music; they say "system": `plan` ("system N cannot be cut"), the re-flow and break notes ("the system does not end at a barline", "bar is inside a system", "no system ends at that bar"), the bar-edit and cue errors, and "no saved systems".
- Docs: `docs/PLAN-AND-FOLDOUTS.md` and `docs/KNOWN-LIMITS.md` use "system" and match these messages. No other change of content.
- "Cues" is the name of the feature, where it said "cue lines": the menu line of key `u`, the help of `partitor cues` and `partitor cue`, the guide, the advanced page (section "Cues", same anchor `#cues`), the README, `docs/OPERATING.md`, `docs/KNOWN-LIMITS.md`, `docs/DESIGN.md` and the code comments. No change in behaviour or in a command, option or key.

## 0.14.1 — 2026-11-23

### Changed
- Docs: `docs/RELEASING.md` has a table "Gates by kind of change". A change only in `README.md`, `CHANGELOG.md`, `VERSION`, `docs/` or the version line of `lib/partitor/__init__.py` runs `tools/doc-gate.sh` (about 1 minute); the tag waits for green CI. No change in behaviour.

### Added
- `tools/doc-gate.sh`: the gate for a docs-only change. It refuses a change outside those files, runs the tests that read `docs/` and `tools/check-repo.sh`.

### Tests
- `tests/test_ci.py`: every test module that reads `docs/` is on the list of `tools/doc-gate.sh`; the script is in the shellcheck step of CI. `MIN_TESTS` 1298.

## 0.14.0 — 2026-11-23

### Changed
- BREAKING (messages and help text): a row of music is a "system" everywhere. The bar commands (`partitor bars`, the `b`, `f`, `j`, `a`, `m`, `s`, `u` keys), the build summary, the re-flow report, `--bar-numbers`, `--clearance`, `--reflow` and the saved-systems messages said "line". Scripts that read "N lines" in the build output must read "N systems". The positional name of `partitor cue` is now `ENTRY` (was `LINE`).
- The bar-number stop of the build, `partitor bars` and the proof wizard name all three answers: `k N` keeps the printed numbers, `j` / `a` mend a barline, `f N=B` sets the number of system N.
- Docs: the guide, the advanced page, `problems.md` and the README use "system". `problems.md` has a table of the three bar-number answers.

### Tests
- `tests/test_operator_prose.py`: the operator docs and the bar help do not say "line" for a system.

## 0.13.4 — 2026-11-23

### Changed
- Docs: the guide says that Windows and macOS have no sandbox (open only PDFs you trust). The advanced page says that a bar split over a line break keeps one number. No change in behaviour.

## 0.13.3 — 2026-11-23

### Changed
- Docs: the advanced page names both command-line forms of cue lines, `partitor cues ID [PART]` (interactive) and `partitor cue ID LINE... --parts LIST`. No change in behaviour.

## 0.13.2 — 2026-11-23

### Changed
- Docs: the README lists `docs/operator/advanced.md` in the guides, gives its path for the macOS steps, and says "systems" where it meant systems. The cue-line bullet is shorter. `problems.md` says "multi-bar rest". No change in behaviour.

## 0.13.1 — 2026-11-23

### Changed
- Docs: the advanced page names `partitor expand` and `partitor contract` (menu keys `e` and `c`).
- `tools/check-repo.sh` fails when a user doc (README, INSTALL, OPERATING, KNOWN-LIMITS, STORAGE, SANDBOX, the operator guide, the Windows README) names a version other than `VERSION`.

## 0.13.0 — 2026-11-23

### Changed
- Docs: `docs/operator/guide.md` now holds the first-time flow only (about 1 500 words, was 3 700). Less common features moved to the new `docs/operator/advanced.md`: finding a piece, join and drop of systems, bar-number edits, groups, cue lines, ambitus, paper and print, page turns, one-part builds, command-line forms and the macOS set-up. The guide no longer explains musical terms or how parts are made. One word for one thing: bar, system, staff, part, group. The README says what a group is. No change in behaviour.
- Docs: `docs/operator/README.md` (the contract) describes `advanced.md` and the prose rules. New test `tests/test_operator_prose.py` checks the rules.

## 0.12.0 — 2026-11-23

### Changed
- Ambitus: a part with a treble clef with an 8 below (G8) names its pitches as they stand on the staff, like every other clef. Before, the names were an octave lower than the staff. partitor no longer changes G2 to G8 when other staves of the part read G8. A range typed by hand for a G8 part before this change must be typed again (`k`).

## 0.11.1 — 2026-11-23

### Changed
- Docs: `partitor cues` and `partitor cue` are in the command table of `OPERATING.md`. `ARCHITECTURE.md` names cue lines in the Build stage. `DESIGN.md` says that a damaged `.lines` file is refused before pickle reads it. No change in behaviour.

## 0.11.0 — 2026-11-22

### Added
- Cue lines. A part with a long rest can show where another voice enters: a small staff of that voice
  above the rest, or a word such as "Canto" at a bar. Menu key `u` (`partitor cues ID [PART]`) shows the
  long rests of the part and takes lines like `3=97-98` (part 3, bars 97 to 98) or `"Canto"=97`; options
  `noclef`, `nolabel`, `label=`, `size=` (0.3 to 1, default 0.6 of the staff; 1, full size, when `fit` or `sync` is set and no size is typed), `anchor=N`, `fit`, `sync=N`. `partitor cue ID LINE...
  --parts LIST` puts the same line in several parts. The cue stands above the staff (above the top staff
  of a group), with the clef and key of the source and the name of the voice, and keeps the lyric. The bars
  under it become one multi-bar rest as wide as the cue, so that its barlines meet those of the part; the
  rest before and after it stays as it was. A cue may run on over bars where the part plays (the cue of bar
  24 and 25 when the part enters at 25): the barline before the first bar the part plays (or the bar
  named by `anchor=N`) is the anchor, where the cue and the part meet at the size of the cue; the bars of the
  part after it are not changed, and the cue's last barline falls where it falls. `fit` stretches the cue
  bars from the anchor on sideways to the bars of the part under them (the height stays; the notes are
  squashed or stretched), so that the barlines meet. `sync=N` (it implies `fit`) also puts the N-th note
  with a stem of that cue bar over the first note of the part's top staff in its bar, so that the entrance lines
  up: the bar is stretched in two pieces, before and after that note. Bars before the anchor must rest. Where a faint scan does not let the program confirm a rest the cue is placed and the build says so. Cues
  are kept by `analyse` again when the part names are the same. Parts without cues are built as before.
- DESIGN §13, `KNOWN-LIMITS.md` (cue lines) and the operator guide describe the rules and the limits.

### Fixed
- A damaged saved-lines file (`*.lines`) could make the program wait for ever: with some flipped bits pickle did not end. The file is now read in full first, so gzip checks it and refuses it (rebuild the part) before pickle reads it. A test flips bits over the end of a file and needs an answer at once.

## 0.10.3 — 2026-11-22

### Fixed
- The ambitus missed every head on a ledger line when the line spacing of the staff differed from the line thickness plus gap by about 3 % (400 dpi score, Alto C6 missed, the range ended at G5). The ledger lines are now placed from the staff's own lines. The ambitus of such a staff is higher, as in the source.
- The ambitus read the flag curl of a stem-down eighth as a head when staff-line removal cut the real head in two (a head on a staff line): each half was too short to count, so the curl gave two false heads and the range ended too low (Tenor Trombone II, low A2 for a head on the second line). Two runs of ink rows that are a gap of up to thick + 2 rows apart now join if together they are no higher than 1.3 sp. Stacked heads (2 sp) stay two.
- The bar gate ignored `f N=B` in `partitor bars`: the build still stopped on a mismatch between the barline count and the printed bar numbers until `k N` was used. A line with a number set by `f` is now settled, and the lines after it follow that number. A mismatch elsewhere is still reported.

### Changed
- Operator guide: repeated wording removed (the 8 mm staff limit is stated once in the Ledger entry), and the
  opening paragraph is shorter. No change in behaviour.
- Operator guide: new sub-headings "The proof", "The review screen" and "The part files", so that a site can place
  figures after the first paragraph of stages 2, 4 and 5.

## 0.10.2 — 2026-11-21

### Fixed
- A library folder that the user may not read (for example `/var/lib/partitor` at mode 750 for another
  group) stopped every library command with a Python traceback (`PermissionError`). The commands now say
  "library folder not readable" with a hint (folder mode and group). A build that reads the library logo
  from such a folder gives one warning and goes on without the logo. The problem table in the operator
  guide lists the new message.

## 0.10.1 — 2026-11-21

### Fixed
- The ambitus read the flag curl of a stem-down eighth note as a second, lower notehead (up to 3 steps below the real note). In a tall blob a run of rows below the first now counts as a head only if its widest row has 0.75 or more of the ink of the widest row above it; a flag is narrower (about 0.6). The ratio is relative to the head, so it holds at every scan size. Stacked chords and a head split by line removal still count both runs.
- The ambitus ignored the 8 below a treble clef when the 8 touches the clef's curl (a LilyPond-style engraving): the staff was read as G2, so the ambitus text and symbol stood an octave too high. The detector now also looks under the curl. The ambitus of such a staff is the sounding pitch, drawn in the treble clef with 8 below; a range set by hand is sounding pitch too.

## 0.10.0 — 2026-11-21

### Added
- `docs/ARCHITECTURE.md`: how the program is built, with four diagrams as code (Mermaid): the runtime parts, the five stages, the module levels, the platform seam.
  `tools/check-architecture.py` writes the module-level block from `tools/modules.txt` and fails (in `tools/check-repo.sh`) when the block is old,
  a diagram uses syntax outside the subset the website draws, or a path named in the text does not exist. The website draws the diagrams itself.
- `tools/build-cli-doc.py` writes `docs/COMMANDS.md` (every command and option) and `docs/cli.json` (the same data, and
  the menu keys, for tools) from the code. `--check` fails when a file is old. `lib/partitor/cli_main.py` has
  `build_parser()` and `plan_parser()` for it.
- `tools/check-repo.sh` fails when VERSION, the package, the tag example in README.md and docs/INSTALL.md, or the newest
  CHANGELOG release differ, and when the generated command files are old.
- Tests: `tests/test_cli_doc.py`; the two library-folder messages.
- `docs/RELEASING.md`: what each version number means, pre-releases (`-beta.N`, `-rc.N`), what a tag must contain.
- Sources of the operator guide in `docs/operator/`: `guide.md` (the five stages), `problems.md` (the
  "Common problems", one answer paragraph each), `operator.css` and `README.md` (the rules of the sources).
- `tools/build-operator-doc.py`: builds `docs/operator-flow.html` from them. The version comes from `VERSION`.
  `--check` fails when the committed file is old. It checks the rules (allowed HTML, no image, no external
  link, section ids, one paragraph per answer) and names file and line. `tools/check-repo.sh` runs it; CI
  installs `python3-markdown-it` and `python3-yaml` for it (developer packages only).
- Tests: the generator, the no-image rule, and a test that compares the keys of `item_menu` with the item-menu
  tables of the guide.
- `.github/workflows/windows-release.yml`: builds the Windows setup program on a Windows runner and attaches it to
  the release of a tag you give (a new release is a draft). It starts only by hand; no tag or push runs it.

### Changed
- Operator guide: written for three systems. A table gives the start command of each: Linux (supported), Windows in PowerShell
  and macOS in Terminal (best effort), with the steps for each. README, INSTALL and KNOWN-LIMITS say the same about Windows
  and macOS.
- Windows installer: bundles the English language data only (it had deu, eng, fra, ita, lat and osd). partitor calls
  Tesseract without `-l`, so the other files were never used; the output does not change. A test fails if `ocr_line` gets `-l`.
  The docs say: Tesseract reads staff names and bar numbers in English; `tesseract-ocr` is enough on Linux.
- A missing library folder (a NAS that is off, a wrong path) now says `library folder not found` and tells you to check the
  connection. A folder without `inbox/` or `library/` says `library folder not set up` (it was `not ready` for both).
  The operator guide's "Common problems" has one answer for each message.
- README: the status line no longer names a version.
- The operator guide names every command: `rebuild`, `plan`, `pages --dry-run`, `pages --clear`, `analyse --all`, `set --build`.
- `docs/operator-flow.html` is generated: do not edit it. The page keeps its look. The item-menu table is two
  tables, and the choices example is a screen block.

### Fixed
- The tests read the host's library folder (`/var/lib/partitor/library`) when `PARTITOR_LIBRARY` was not set, so a library the user cannot read stopped every build test. `tests/support.py` now sets an empty folder for the run; a test that needs a library sets its own.
- The operator guide did not list menu key `h` (short names of the staff labels in a group score).

## 0.9.0 — 2026-11-19

### Added
- Platform seam `lib/partitor/hooks.py`: the Linux behaviour of the few things a platform may change
  (free memory, console set-up, tesseract path, default library, the hint of a write error). A platform
  pack in `platforms/<os>/` replaces them at its own entry point; the core never imports a pack.
- Windows pack `platforms/windows/` (experimental, not supported): the hooks, the entry point of
  `partitor.exe`, the PyInstaller build script and its README.
- `tests/test_hooks.py` checks that the core has no OS checks, never imports a pack, and that the modules
  of the stage-cache hash do not import the seam. `tests/test_packs.py` runs the pack tests.
- Windows installer (experimental, `platforms/windows/installer/`): `build-windows.py --installer` makes
  `partitor-<version>-setup.exe` with Inno Setup. It installs per user (no administrator), puts `partitor` on the
  user PATH, adds a Start menu entry, asks for the library folder (default `Documents\partitor`), and makes
  `inbox` and `library` in it. It bundles Tesseract 5.4.0 and the language data deu, eng, fra, ita, lat and osd,
  each pinned by SHA-256. Uninstall never removes the library. The installer is not signed.
  The Start menu entry, the installer and `partitor.exe` use an icon made from the neume of the author's logo
  (`platforms/windows/installer/partitor.ico`).
- Hook `setup_hint` (hook API 2): the hint when the library folder lacks `inbox/` or `library/`. Linux keeps
  "Run: partitor-init"; a platform pack can name its own way to set up.
- Platform policy (`docs/DESIGN.md` §12.6, `CONTRIBUTING.md`): Linux is primary. Work for Windows or macOS
  stays in its pack unless it is better for every system. Platform docs live in `platforms/<os>/`; a test
  checks that `docs/` has no platform file and that each pack has a README.

### Fixed
- `tools/check-repo.sh` no longer asks for an SPDX line in the icon files (`*.png`, `*.ico`) of a platform pack.

### Changed
- An output PDF or the parts folder that cannot be written ("permission denied") gives one ERROR line
  that names the file and a hint, not a traceback. On Windows this is also a file open in a viewer.
- Text files that partitor writes (`layout.yaml`, `score.yaml`, the preview index, the assembly text) always have
  LF line endings. Windows would have written CRLF. On Linux the files are the same as before.
- A system without fork (Windows) runs one job and gives one `jobs:` warning, also for `--jobs 4`.

## 0.8.97 — 2026-11-19

### Added
- `bin/partitor-quick-install`: one step set-up for a player. It installs the missing apt packages, runs
  `partitor-init --yes`, puts the user who called `sudo` in the group `partitor`, and says what to do next.
  Options go to `partitor-init`. A NAS (SMB) library still uses `partitor-init` with questions.

### Changed
- `README.md` is for the musician: what you get (large print, bar numbers, ambitus, page turns, fold-outs,
  scans, proof, corrections), a four command quick start, and the user guides. The index of developer
  documents moved to `CONTRIBUTING.md`. `docs/INSTALL.md` has a "Quick path".

## 0.8.96 — 2026-11-17

### Added
- `PARTITOR_MENU_RUNTIME_MAX` (default 28800 s, 8 hours; a number or `infinity`) is the time limit of `menu` and `new`,
  which wait for a person. 0.8.95 had removed their limit; this is a safety net. Other commands keep `PARTITOR_RUNTIME_MAX`.

## 0.8.95 — 2026-11-17

### Fixed
- The menu (also the command you get with no argument) and `new` were stopped one hour after they started, also while
  they waited for your answer or ran a build. They now have no time limit. Every other command keeps
  `PARTITOR_RUNTIME_MAX` (default 3600 s).

## 0.8.94 — 2026-11-17

### Changed
- Comments, test comments and `DESIGN.md` named real scores of the author's collection with page numbers. They now
  call them `score A`, `score B`, and so on; a test looks for the form `Name p12`.
- The attribute `gate_notes` of a page result, written by the barline check and read by nothing, is removed.
- The analysis code text changed, so every item analyses its pages again once at its next build or `analyse`.

## 0.8.93 — 2026-11-17

### Fixed
- `new` made the item and then ran detect and build for minutes with no lock on it, so a second command on the new id
  (a `set`, a `rebuild`) was not stopped. `new` now holds the item lock from the moment the folder exists to the end;
  a second command stops at once with "item ID is in use".

## 0.8.92 — 2026-11-17

### Changed
- The preview page height is the constant `PROOF_H` everywhere (a second copy of the number 1400 is gone). The line
  count of `analyse_page` in `DESIGN.md` and `tools/modules.txt` is the real one (833), and a test keeps it so.
  `README.md` and `KNOWN-LIMITS.md` name release 0.8, not 0.4. No change of output.

## 0.8.91 — 2026-11-17

### Removed
- `render.pack` and `render._pack`, the page packer from before 0.8.41. No build used them; the tests that did now test the planner.

## 0.8.90 — 2026-11-17

### Fixed
- A logo file that is missing or not an image gave one warning for each part when the parts were rendered by
  workers. It now gives one warning for the build.

## 0.8.89 — 2026-11-17

### Fixed
- A part on two staves that are larger or smaller than the other staves of the page (an organ part) was built with
  the staff space of the page when `group_gap` was set for it: the staff size shown and the limit `max_staff_mm`
  were wrong by the ratio of the two sizes, and `group_gap` counted in the page's staff spaces. It now uses the
  staff space of its own staves. Such a part changes at its next rebuild.

## 0.8.88 — 2026-11-17

### Changed
- Faster build: the search for the clef and key signature of each line ran again from the start for the rest lines,
  the source lines and the re-flow of one part, on the same lines. One part now keeps the work of its lines over
  these searches. The parts are the same. Sample score, warm, one worker: 52.7 s before, 32.2 s after (the search:
  24.2 s before, 6.9 s after); 3 workers: rendering 21-26 s before, 13 s after.

## 0.8.87 — 2026-11-17

### Changed
- Faster build with workers: the multi-bar rest lines of each part were made in the main process, one part after
  the other, before the render workers started. Each render worker now makes those of its part. The parts are the same.
  Sample score, 3 workers: rendering 31-32 s before, 21-26 s after. With one worker the steps took 21 s of 55 s.

## 0.8.86 — 2026-11-17

### Fixed
- `Part:bar_size`, `Part:bar_raise` and `Part:ink` were saved and shown but did not change the part. They do now.
  A part that has one of them set changes at its next rebuild.

## 0.8.85 — 2026-11-16

### Changed
- `partitor set ID` (no pairs) shows the range of each number key in its `accepts` column, and the layout help
  at the top of `score.yaml` names the ranges (`gap` 1-40, `scale` 0.1-4, staff sizes 2-15 mm, ...). These are the
  ranges `set` has enforced since 0.8.82. The comment block of every `score.yaml` changes once, at its next save.


## 0.8.84 — 2026-11-16

### Changed
- The menu read the `score.yaml` of each item on the screen two or three times for one screen. It now reads it once.


## 0.8.83 — 2026-11-16

### Fixed
- `partitor bars`: line number 0 (or a negative number) acted on the last lines of the piece. It is now refused.


## 0.8.82 — 2026-11-16

### Fixed
- `partitor set` took any number: `gap=nan`, `max_staff_mm=inf` or `bar_size=-3` were saved and the next build
  stopped with a Python error. Each number key now has a range (`gap` and `min_gap` 1-40, `scale` 0.1-4,
  `min_staff_mm` and `max_staff_mm` 2-15, `bar_raise` 0-10, `bar_size` 0.5-6, `gutter` and `binding` 0-50)
  and a value outside it is refused with the range. Values already saved are read as before.


## 0.8.81 — 2026-11-16

### Fixed
- `partitor parts ID`: a renamed part lost the ambitus set by hand (and `off`): it was computed again from the notes.
  The ambitus now follows the rename.


## 0.8.80 — 2026-11-16

### Fixed
- `partitor parts ID`: a renamed part (`N=name`) or a part joined into another (`N+M`) stayed in its groups
  under the old name. The build then left that staff out of the group score and said nothing. Groups now
  follow the rename. Repair an item hit by this: `partitor groups ID`, set the group again.


## 0.8.79 — 2026-11-16

### Fixed
- `repage` and `pages` used ink profiles that the build had saved with the lines. After a release that changes
  what a profile holds (0.8.73: the font of the bar numbers) the page breaks were planned with old values.
  The profiles are no longer saved, and those in older files are not used.


## 0.8.78 — 2026-11-16

### Fixed
- A damaged file in `cache/` or `lines/` (a changed bit, a short write) could be read as good data, or stop
  the command with a Python error. The checksum of the file is now checked: a damaged cache entry is analysed
  again, damaged saved lines ask for a rebuild of the part.


## 0.8.77 — 2026-11-16

### Fixed
- `detect` and `repage` said nothing when a font file was not found: the clefs were then read by shape rules, and the
  pages drawn with built-in fonts. Both now warn as the build does. The analysis cache now also depends on the music
  font, so each item analyses its pages again once.


## 0.8.76 — 2026-11-16

### Changed
- Faster page analysis: the clef templates were drawn in a new PDF document each, and the music font was read
  again for each one (9 times for each page). They now share one document. About 1.5 s less for each page that
  is analysed. The templates are the same, pixel for pixel.


## 0.8.75 — 2026-11-16

### Fixed
- A part named "Flute" was taken for a continuo part, because "lute" is in the word: it got no ambitus, and the
  labels "Flute I" and "Flute II" counted as the same part. "Flute" is no longer such a name.
  An item with such a part: `partitor set ID "Flute:ambitus=auto"`.


## 0.8.74 — 2026-11-16

### Changed
- Faster analysis of large scores: the part mapping of a system compared every printed label with
  every part name again for each combination it tried. It now compares each pair once. A system of
  8 labelled staves in a score of 17 parts took about 12 s and now takes about 0.2 s. The maps are the same.


## 0.8.73 — 2026-11-15

### Changed
- Bar numbers are set in Source Sans 3 Medium (upright) and the boxed rehearsal letters in Source
  Sans 3 Semibold, in place of EB Garamond Italic and SemiBold. A plain sans keeps its shape on a
  printed part that is copied again. The size and the place are unchanged: digits and capitals of
  both families are about 0.65 em high, inside the 0.72 em that the layout reserves. Title,
  composer, part name, running head and folio stay in EB Garamond. `DESIGN.md` §4.2 items 5 and 8,
  §5.5.

### Added
- `share/fonts/SourceSans3-Medium.ttf`, `SourceSans3-Semibold.ttf` (official release 3.052R of
  Adobe, unmodified) and `SourceSans3-OFL.txt`; `NOTICE` lists them. Without the files the two
  marks use the built-in Helvetica, and the missing-font warning names them.
- 4 tests: the fonts of the two marks in a built PDF, the licence and file names, the fallback, and the
  height of the digits and capitals against the reserved 0.72 em.

## 0.8.72 — 2026-11-15

### Added
- Real pages: tests on single scan pages that once showed a defect. The repo ships no score
  (copyright), so the pages live in a folder of the operator and `PARTITOR_REAL_PAGES=<folder>`
  names it; without it the tests skip. The folder holds one-page PDFs and a `corpus.yaml` with
  the values the engine must give: the staves of each system, the systems that have a title above
  them (the title question of 0.8.64), and, where a fix concerned the staff start (0.8.60), the
  largest difference of the staff starts inside a system. `tools/real-pages.py extract` cuts the
  pages from the library; `probe` analyses them as the engine does, shows the values next to the
  expected ones and can write a picture of each page to look at before a value is written.
  `DESIGN.md` §10, `CONTRIBUTING.md`.
- The same folder is a corpus for the golden check: `g0_golden.py --corpus <folder>` builds each
  page and compares pixels and text like every other case. An item of `corpus.yaml` may leave
  out `pdf` (default `<name>.pdf`) and may carry other keys, which G0 ignores.
- `tests/test_real_pages.py`: 9 tests of the helpers on synthetic pages (and the folder check,
  skipped without `PARTITOR_REAL_PAGES`); `tests/test_g0.py`: 1 more.

### Note
The expected values record what the engine gives now, after a person looked at each page and found
it right. They are not a proof that the engine is right: it can still be wrong, on these pages
and on others. When a fix changes a value, the value is changed in the same release.


## 0.8.71 — 2026-11-15

### Added
- `tools/g0_golden.py` shows what changed. `record` also stores every page as a grey PNG named by
  its hash in `<golden>-pages/` (a page that occurs twice is stored once; about 4 MB for the 52
  cases). When `check` finds a page whose hash differs, it writes one image per page to
  `<golden>-diffs/` (`--diff-dir DIR`): golden, run, and the changed pixels in red, and it prints the
  number of changed pixels and their box. A page of another size gives the two pages and both sizes.
  The golden file is unchanged.
- New mode `g0_golden.py pages`: fills `<golden>-pages/` for a golden recorded before this release. It
  runs the cases and keeps the pages whose hash is in the golden; it says how many golden pages it
  could not store (the run differs there). `check` without the folder says to run `pages` first.
  `DESIGN.md` §10, `CONTRIBUTING.md`.
- `tests/test_g0.py`: 9 more tests (the changed pages, the image and its pixel count, the store by
  hash, the pruning).


## 0.8.70 — 2026-11-15

### Added
- `tools/test-parallel.py`: a local runner for the full unit tests. Same discovery as CI, split by
  test class over 4 processes (`--jobs N`), balanced by the new `tools/test-weights.txt`. It fails
  when a test fails, a process dies, a test file does not import, or the number of tests that ran
  differs from the number found. CI is unchanged (serial). `CONTRIBUTING.md`, `DESIGN.md` §10.
- `tests/test_parallel_runner.py`: 18 tests (the split, the weights file, the discovery, and runs on
  small synthetic test folders: a pass, a failure, a dying process, a file that does not import, a lost
  class).

### Measured
Same machine (8 cores, 7 GB, WSL2), idle, runs back to back, 955 tests, 0 failures, 9 skipped:

| Run | Wall time | Peak memory above start |
|---|---|---|
| serial (`unittest discover -s tests`) | 811 s | 1.0 GB |
| `tools/test-parallel.py` (4 processes) | 491 s | 1.7 GB |

The same run with 6 processes took 818 s, and with 4 processes and `OPENCV_NUM_THREADS=2` 587 s, so
4 processes without a limit is the default. Where the serial time went: 20 tests take 52 %, 50 tests
76 %. `TestDetectParallel` (15 tests on one 4-page score) takes about 8 % and `TestRepage` about 12 %.
The time is the analysis of synthetic pages (about 1.6 s per page) and engine runs in subprocesses.
Timings of one machine vary with its load (the serial run took 811 to 1991 s on the same tree while
a background program used the machine): compare only runs made back to back.


## 0.8.69 — 2026-11-15

### Fixed
- Analyse again (`y`, `analyse ID`) left every system out after a drop. The names given to detect
  came from the fullest system, and when systems tied the first one won: a dropped system, so
  every staff was named `-`, all maps became `-`, no question was asked and no part had a staff.
  A dropped system is now never taken. Repair a piece hit by this: set every `map` of its
  `score.yaml` to `'?'` for each staff, then `analyse ID` (the drops are kept).

### Added
- Two tests of the names given to detect (dropped systems skipped; the parts list when no
  system can serve).


## 0.8.68 — 2026-11-15

### Changed
- `tools/g0_golden.py` (the golden check) is faster: it runs 4 cases at once (was 2) and starts the
  slow cases first (the long scores and the library sessions). On 8 cores a full check took 597 s
  with 2 workers and 347 s with 4; the result is the same (52 cases, 0 differences).
- New option `--timings`: prints the time of each case, slowest first, and the sum against the wall
  time ("3.9 at once"), to choose `--workers`. `DESIGN.md` §10, `CONTRIBUTING.md`.

### Added
- `tests/test_g0.py`: tests of the timing table, the start order of the cases and the default number
  of workers.


## 0.8.67 — 2026-11-14

### Added
- `partitor log [N|FILE] [--tail N] [--list]` prints a run log from `PARTITOR_LOG_DIR`: `1` (default)
  the newest, `2` the one before, or a file name of the folder; `--tail N` the last N lines;
  `--list` one line per run (number, file, exit code, arguments; the newest 20). The command writes
  no log itself, so reading logs adds none. Without `PARTITOR_LOG_DIR` it says the run log is off.
  `DESIGN.md` §12.5, `OPERATING.md`.


## 0.8.66 — 2026-11-14

### Added
- A run log for diagnosis, off by default. With `PARTITOR_LOG_DIR=<folder>` each run writes
  `run-<date>-<time>-<pid>.log` there: the arguments, every line the program printed (no colour,
  with the seconds since the start), the answers to the prompts, a traceback if the run crashes,
  and the exit code. The screen output does not change. A folder that cannot be written gives one
  line on stderr and the run goes on. The wrapper (1.0.12) checks the folder, lets the sandbox write
  there and passes the variable on. `DESIGN.md` §12.5, `OPERATING.md`, `SANDBOX.md`, `INSTALL.md`.


## 0.8.65 — 2026-11-14

### Fixed
- A staff with one bowed line is found. On a page of two staff sizes (Riccio, Canzon La Savoldi, page 4)
  the top staff of the first system was not found: one line gap was 14.5 px, the bound 14.95 px, so
  the system had 3 staves and the choices asked for it. The lower bound now holds for the mean gap;
  one gap may stand 0.05 sp below it.

### Changed
- Docs: `OPERATING.md` lists `analyse --join`, `--unjoin`, `--drop` and `--undrop`; `KNOWN-LIMITS.md`
  states the limits of the title question.


## 0.8.64 — 2026-11-14

### Added
- A scan that begins with the end of another piece: the choices ask about it. When a title stands low
  on the first page, above a system, and other systems lie above it (Riccio, Canzon La Finetta: two
  systems of the piece before it), the CLI tells the operator to look at the proof or the score, names
  the systems and asks whether to drop them (default: no; nothing is dropped without a yes). The
  analysis finds the title as a centred text line at least 12 spaces wide and 1.8 spaces high in the
  header of a system that is not the first of its page. Asked once per analysis. `analyse ID --yes`
  and `analyse --all` ask nothing and print the `--drop` command.


## 0.8.63 — 2026-11-14

### Added
- Drop a system. A scan can begin with the end of another piece above the music (Riccio, Canzon La
  Finetta: two systems of the piece before it on page 1). `partitor analyse ID --drop p1.s1` leaves a
  system out; `--undrop p1.s1` puts it back (the choices then ask for its parts). In the choices,
  `d` (or `0` for every staff) does the same for the system asked about. A dropped system has `-`
  for every staff, so no part reads it, and it counts no bars: the next system starts at bar 1 and
  a movement start on it passes on. The proof marks it "dropped". The drop is saved as
  `systems_drop` and kept by every later analysis. A map of `0 0 0 0` no longer becomes the
  suggestion for the systems after it. Before this, a drop needed the map by hand and
  `bar_rules: fix`, and an analysis again lost it.


## 0.8.62 — 2026-11-14

### Fixed
- Riccio, Canzon La Finetta p5: the Violin staff of the first system was not found. Its lines are
  smeared (9 to 12 px thick, 5 px apart). Row runs closer than one line thickness are merged for a
  bent line; here this joined three neighbouring lines into one run too thick for a line, so two
  lines were left and the staff was lost. The system had three staves and no part could be mapped.
  Runs are no longer merged when the result would be thicker than one line. The system has four
  staves.


## 0.8.61 — 2026-11-14

### Fixed
- Riccio, Canzon La Finetta p2: a page with two staff sizes was not split into two sizes. One organ
  staff (1.26 times larger than the page's size) passed the staff test at the page size, so its band
  was not set aside. The pass of the page's size still held it, found a ruled line no staff explains,
  and dropped the merge. The page became one system of 5 staves and 3 more staves that no part could
  take, with the gate failing. A staff whose line pitch is above 1.15 times the page's staff space now
  counts as the other size. The page has four systems of four staves again.


## 0.8.60 — 2026-11-13

### Fixed
- Riccio, La Pichi: a tilted staff keeps its clef and key. The Violin staff of a system began 370 px
  right of the others (its lines are broken left of the notes and no staff track straightened it),
  so the part lost its clef and key. Staves of one system start together: a staff that starts more
  than 4 spaces right of its system now takes the start of the system when a barline or bracket
  runs solid through the gap beside it. A real indent has no such line and keeps its start. The same
  fix corrects staves that began too far right in Grillo, Sonata seconda a 7 (pages 5, 7, 9, 11, 13, 15,
  17, 21, 31) and in Riccio, La Rubina (page 5).
- Riccio, La Pichi p2: the staff test of 0.8.57 let in staves 1.3 times larger than the page's size
  (the organ staves). They must stay outside, so that a page with two staff sizes is read as two
  sizes. The test has a lower and an upper bound again: a line gap of 0.65 to 1.3 times the page's
  staff space (it was 0.7 to 1.3). The smaller Violin staff is still found; p2 has four systems of
  four staves again. La Pichi p4 now reads 16 staves in four systems (it read 13 in 5 systems
  before 0.8.57).

## 0.8.59 — 2026-11-13

### Added
- An incipit is a recognised first bar. Some editions print the original notation of the opening
  (old clefs, old note values) above the modern score. That bar is not a measure: it stays in
  the part, has no number, and the next bar is 1. `bar_rules.incipit` lists the movement-first
  systems. The analysis still proposes a short first bar as a pickup. `partitor new` and
  `analyse` now ask `p` pickup (Enter), `i` incipit or `n` neither. `partitor bars ID`: `i N`
  switches an incipit on or off (it and `p N` replace each other). The proof shows `inc.`
  instead of a number; the build reports it as a note, not a warning.

## 0.8.58 — 2026-11-13

### Changed
- The proof PDF is easier to read. The staff number is drawn large in the left margin with its
  clef small below it (it was small, with the clef beside it, over the start of the staff).
  Part names are 13 pt (9), bar numbers 11 pt (8.5), rehearsal letters 12 pt (11), system ids
  14 pt (11). The white box behind a bar number is more see-through, so it hides less of the
  staff above.

## 0.8.57 — 2026-11-12

### Fixed
- A staff is no longer lost when the line gaps of a scan are a little below the page estimate
  (Riccio, La Pichi: the Violin staff of a system was missed, so the system had three staves
  and the analysis asked for parts it could not map; the same loss on La Rubina). The five
  lines of a staff must have a mean gap near the page value and single gaps near that mean.


## 0.8.56 — 2026-11-11

### Changed
- Lines that hold only rests are condensed. A bar of a breve rest (a block filling a space) or
  of a dotted rest is now a rest bar and merges into a multi-bar rest (Grillo Sonata, Bassus:
  lines of rests were printed bar by bar). Lines of one staff that are nothing but rests, two
  or more in a row, become one multi-bar rest line with the sum of the bars, which saves lines
  and page turns. A title, a rehearsal mark or a printed number ends the run; `rests=keep`
  leaves everything as engraved.

## 0.8.55 — 2026-11-11

### Added
- `partitor parts ID`: `N/k` keeps only staff k of a part that is on two staves (`N/last` the
  lowest), in every system; the other staves are left out. For example `3/last` takes the organ
  bass line of a realized continuo (Riccio, La Pichi) without editing the layout file.

## 0.8.54 — 2026-11-11

### Fixed
- Printed staff labels: a bare numeral in brackets (`[I]`, `[II]`, `[III]`, also read as `[1]`
  or `[11]`) is kept as the name of the staff, and OCR debris such as "eee" no longer becomes a
  part name.

## 0.8.53 — 2026-11-11

### Fixed
- A first system with no connector between its instrument and organ staves (Riccio, La Pichi
  p1: 2 + 2 staves) was read as two systems. When two small neighbouring groups make up the
  number of staves of the full systems on the page, and the gap is no wider than a gap that a
  connector proves to be inside a system, they are one system.

## 0.8.52 — 2026-11-11

### Added
- A page with two staff sizes is read: an organ realization printed larger than the instrument
  staves (Riccio, Canzon La Rubina and La Pichi) was missed, with its ink given to the nearest
  staff. Each size is now analysed as a page of its own and the results are merged: the
  instrument and organ staves are one system, and each staff keeps its own size, so the part is
  built at its right size. A page that still has unexplained ruled lines fails as before (0.8.51).

## 0.8.51 — 2026-11-11

### Fixed
- A staff printed at another size than the rest of the page (an organ realization 1.3 times
  larger, Riccio Canzon) was not found and went unreported: its ink was given to the nearest
  staff. The safety gate now fails a page that has ruled lines no staff explains, and the proof
  marks them in red. Reading such staves follows in a later release.

## 0.8.50 — 2026-11-11

### Fixed
- A part whose last staff held only stemless notes (breves, whole notes) was printed as a
  multi-bar rest, so its final bars were lost (Grillo Sonata, Bassus, last system). The empty-staff
  check now reads a notehead far outside the staff even when the print has no ledger line, and
  keeps the staff as engraved.

## 0.8.49 — 2026-11-11

### Changed
- The tests run faster: the classes that need a built item build it once and give each test a
  copy (the `pages` tests: 455 s to 124 s). CI keeps its pip downloads between runs. The tests and
  the engine do not change.

## 0.8.48 — 2026-11-11

### Fixed
- The build line about the workers said "the largest used N MB". N counts memory the worker
  shares with the main process, so it looked about twice too high. The line now gives the peak,
  the part that may be shared, and the worker's own memory as a range.

## 0.8.47 — 2026-11-11

### Fixed
- Re-flow (`reflow: on`) ends a line after each manual break bar (`breaks`), so the page break
  falls there. Before, the bar could fall inside a re-flowed line: the build warned `bar is inside
  a line` and the break had no effect. `plan` cuts its estimates the same way. Without re-flow,
  nothing changes.

## 0.8.46 — 2026-11-11

### Added
- `partitor set ID` with no `key=value` lists every key `set` takes: its value for the item, the
  default and what it accepts (`*` = set for the item), then the keys set for single parts.
  Before, it stopped with a usage error, and no command listed the keys.
- The golden check covers more: `set ID`, `plan`, `pages`, a part with fold-outs, `turns=rest`,
  cut marks and bold rest bars, and the help of `plan` and `pages`.

### Fixed
- DESIGN.md: the command list names `pages`; a note said `plan` was not yet in the main help.

## 0.8.45 — 2026-11-11

### Fixed
- After a build with warnings, the last verdict of `rebuild` and `new` said `ALL OK`. It now keeps
  the warnings of the build: `OK with N warning(s)`, with the list.
- Ctrl-C printed a Python traceback. It now prints one line, `stopped (Ctrl-C)`, and exits with
  code 130. `parts/` and the settings stay as they were.

## 0.8.44 — 2026-11-11

### Changed
- `foldouts: on`: the staff size and the gap are chosen by the real page turns of the plan, then the
  fewest fold-outs. Before, a fold-out counted as pages, so the size ignored it. Now a part may get a
  smaller staff with a fold-out in place of a turn while playing, or a wider gap where the turns stay
  the same. Parts without fold-outs do not change.

## 0.8.43 — 2026-11-11

### Fixed
- `partitor plan`: the estimate of the layout as built (`built: ... the estimate for it`) now gives
  the page count of the build. It now takes the gap the build chose, cuts no line when the build did
  not re-flow, uses the exact staff size and the turn costs of the build. Before, it could say 3 pages
  for a part built on 2. The rows also try a tighter gap, as the build does.
- `partitor plan`: `*` marks only the option that matches the build (paper, staff size, re-flow and
  fold-outs, and the option can be made). Before, an option that could not be made could carry it.
- `partitor plan`: a line that is not cut may fill the whole text width; it no longer makes an option
  unavailable at the size it was built at.
- The closer estimate needs plan data of this version: rebuild a part once.

## 0.8.42 — 2026-11-11

### Fixed
- A part of 1 or 2 pages has no page turn: the pages print single-sided and lie side by side. The
  planner, the turn report (`pages`, the build) and `plan` counted a turn after page 1. So such
  parts got false "turn while playing" warnings, a page break placed to suit that turn, sometimes
  a third page, and `plan` could propose a fold-out. With `duplex: on` (one sheet, front and back)
  the turn stays.

## 0.8.41 — 2026-11-11

### Changed
- One page planner for every part: the planner of fold-out parts (`turnplan`), which is exact, now
  also lays out parts without fold-outs. The rules and costs of page turns are the same. Most parts
  keep their pages.

### Fixed
- The last page of a part could hold only 1 or 2 lines, against the rule "at least 3 lines". Lines
  now move from the pages before it; the page count does not change (example: 9, 9, 9, 1 lines
  becomes 8, 8, 9, 3).

## 0.8.40 — 2026-11-11

### Changed
- The page-turn planner of fold-out parts (`foldouts: on`, `plan`) is about 2.6 times faster: it
  makes the page groups of the winning plan only, not of every candidate. The plans are the same.
- The planner can now also plan single-sided print, a cost for the last page (room for the logo)
  and turns at a section start. Nothing uses this yet: it prepares the move of every part to this
  planner (next release). Output does not change.

## 0.8.39 — 2026-11-11

### Changed
- `pages --move` keeps the pages before the moved page with pins, and pins are now apart from your
  manual breaks. Before, they were saved as breaks: one move saved three breaks, and after a
  rebuild at another staff size or with re-flow they still held old page ends ("break after bar
  35: bar is inside a line", short pages). Now the move saves one break and the pins on their own
  (`[pin]` in the `pages` table, `pins=[...]` in `show`). A rebuild or `repage` whose lines changed
  drops the pins, keeps the breaks and says so. `--clear` drops both. Items from before keep their
  breaks as they are. The page breaks of a part without pins do not change.

## 0.8.38 — 2026-11-11

### Fixed
- Two commands on one item at the same time: a `set` while a rebuild ran was saved, and the rebuild
  then marked it built, although the parts used the old value (`show` said `built`). Two rebuilds
  of one item could also remove each other's new set. A command that reads or changes an item now
  holds a lock on it while it runs; a second one stops at once with "item ID is in use: another
  partitor command is working on it" and changes nothing. `show` and `list` are not blocked. On a
  file system without locks (some SMB mounts) the commands work as before.

## 0.8.37 — 2026-11-10

### Fixed
- A rebuild or `repage` of some parts lost the fold-out files of the other parts: their
  `-foldout-sheets.pdf`, `-foldout-flaps.pdf`, `-foldout-flaps-11x17.pdf` and `-assemble.txt` were
  not copied into the new set, while `score.yaml` still named them (they stayed in `parts.prev/`
  until the next build). Every file of a part record is now kept, and a set that misses one of
  them is built whole. `reid` renames these files in the record too.

## 0.8.36 — 2026-11-10

### Fixed
- The large-print copy (`-11x17.pdf`, `-A3.pdf`) of a part with fold-outs had no flaps: it is made
  from the part file, and the flaps are in their own files, so the music of every flap was missing
  at the large size. The flaps now get a large file too, `-foldout-flaps-11x17.pdf` (`-A3.pdf`):
  one flap per sheet, printed on one side, cut, and taped to its page of the large copy. There is
  no large fold-out sheet (no normal paper holds two 11x17 pages side by side).
  `-assemble.txt` gives this as a third way (C), and the `built` record has `large_flaps`.
  A partial rebuild and `reid` keep the new file as they keep the large copy.

## 0.8.35 — 2026-11-10

### Changed
- Faster commands on large items: `score.yaml` and `layout.yaml` are read with the C loader of
  libyaml (part of PyYAML) when it is there, else as before. A rebuild reads `score.yaml` about 11
  times; for a 70-page score that took 30 s and now takes about 3 s. The data read is the same; the
  files are written as before.

## 0.8.34 — 2026-11-10

### Changed
- Faster build and `plan` data: the search for the clef and key signature of each line (used by
  re-flow, rest merging and the plan data) made the ink band of a line once for each line it was
  compared with, about 15 times per line. It now makes it once per line. Same result; on the saved
  lines of four scores (40 parts) the search took 34 s instead of 72 s.

## 0.8.33 — 2026-11-10

### Changed
- Faster build when the pages are in the analysis cache. The build cut each strip (one part, one
  system) by reading the whole page image; it now reads only the box of that part's staves (one pass
  per page finds the box of every staff and header). On a 70-page score with 17 parts this was about
  200 s of a build whose pages were all in the cache. The parts are the same.

## 0.8.32 — 2026-11-10

### Fixed
- Re-flow and `plan`: a line whose clef is damaged on a faded or dotted scan stayed whole and held
  the staff of the whole part small. Its clef and key signature did not match any other line pixel
  for pixel, so no prefix was found. On the trombone group that showed it, two lines (bars 37-40
  and 58-60) allowed Letter only at 5.0 mm; now every size from 8.0 mm down is possible.
  Such a line now takes the clef and key of its neighbours when its key signature agrees with the
  two nearest lines of its own segment (same staves, no rest line between), staff by staff. The
  clef itself is not compared. A key change, an accidental more or less on any staff, or other
  staves, still leaves the line whole.

### Changed
- The build says which lines took a prefix ("prefix borrowed: bars 37-40 take the clef and key of
  bars 41-44") and which stay whole for lack of one ("no clef and key to copy: bars ... stay one
  piece"), each with its bar numbers.
- `partitor plan`: a row that is not possible names the bars of the line that cannot be cut
  ("line 6 cannot be cut: 300 mm of music (bars 37-40)").

## 0.8.31 — 2026-11-10

### Changed
- The H-bar of a multi-bar rest now follows the Bravura restHBar (SMuFL): a bar 1 sp thick on
  the middle line, with a thin serif (0.16 sp, as a barline) at each end from line 2 to line 4.
  Before, each end had a bracket 0.5 sp thick over the full staff height.
- One function (`draw_hbar`) now draws every H-bar: a rest line, a merged measure inside a line
  and a measure joined by re-flow.

### Added
- Layout key `rest_bar` (`--rest-bar`, `set ID rest_bar=...`): `engraved` (default), `bold`
  (serifs 0.35 sp, full staff height, for a faint print or scan) or `heavy` (the look of
  0.8.11 to 0.8.30).

## 0.8.30 — 2026-11-10

### Added

- Group score: the short form of a staff label can be set per part. `partitor set ID
  "Alto Trombone:short=A. Tbn."` (at most 24 characters; `short=auto` brings the rule
  back), or the item menu key `h` (the parts of the groups, numbered, with their short
  form; a new text, or `auto`). The rule stays the default: words of 5 or more
  letters cut to 3 and a full stop. The value is kept in `layout.parts` of the item,
  so it moves with a rename of the part and stays when the score is analysed again.
  The label column is as wide as the longest short form.


## 0.8.29 — 2026-11-09

### Fixed

- Re-flow: two multi-bar rests that meet at the break of two source lines stayed
  as two, "2" and "6" side by side. They are one rest now ("8"). Only rests of two
  or more source lines are joined; a rest inside one source line was merged before.
- Re-flow: a line cut from a source line that starts with a multi-bar rest got a
  stray thick barline after its clef and key, with an empty stretch after it. The
  clef and key of such a line end after the left bracket of its rest, and the copy
  brought the bracket. The copy now comes from a line of the movement that does
  not start with a rest.
- A group score kept the printed instrument label of some staves on its first
  line, and lost the label of the others (Schein, Trombones: "Alto Trombone"
  and "Basso Trombone grosso" stayed, the two tenor labels did not). A
  two-line label left of a staff has ink on all 5 line rows, and in the spaces
  between them. `vision.extend_starts` took it for a faint, dotted line start
  and moved the staff start left onto the label, so the label counted as part
  of the staff. A staff start now moves only when the spaces between its lines
  are (nearly) blank over the stretch.

### Added

- Group score, first line: the full staff names stand left of the ambitus when the
  first line is short enough to hold them (the line is indented, as for a single
  part). The ambitus always shows. With no room, nothing changes: only the ambitus.

### Changed

- Docs: `OPERATING.md` has the steps to change the paper or the staff size of
  one part, and why a low page limit gives a very small staff.

## 0.8.28 — 2026-11-09

### Fixed

- Re-flow stopped with `ValueError: operands could not be broadcast together`
  when the first barline of a line lay inside its clef and key prefix (a bar cut
  by a line break leaves no music after the key signature). The bar had a negative
  width. It now has no width. The error showed in 0.8.27 on a group score, where a
  line that used to stay whole is now cut. The same input stops 0.8.26 too.


## 0.8.27 — 2026-11-09

### Fixed

- Re-flow of a group score: one line could stay whole only because its staves
  lay 2 to 3 px (0.2 sp) off the staves of every other line of the scan. No line
  could lend it a clef and key prefix, and its width capped the staff of the whole
  part (Letter: 4.2 mm instead of about 6 mm or more). A line now borrows a prefix
  from a line whose staves lie within 0.3 sp, and the copied clef and key are moved,
  staff by staff, to the rows of the line that takes them. Two lines still share
  an output line only within 0.07 sp. Parts without this case build the same as
  0.8.26. Rebuild a part whose `plan` says `line N cannot be cut`.


## 0.8.26 — 2026-11-08

### Changed

- The layout key `cutline` now also sets the cut line of the fold-out sheets
  and flaps. `dotted` (default, as before): a dotted line. `marks`: a short
  crop mark at the top and one at the foot. `off`: no line; the notes say to
  trim 1/2 in off the free edge. The notes on the pages and `-assemble.txt`
  name the form chosen. The fold line stays dotted. Rebuild to apply it.


## 0.8.25 — 2026-11-08

### Added

- Layout key `cutline` (`partitor set ID cutline=dotted|marks|off`) for the cut
  line of the large-print copy. `dotted` (default, as 0.8.24): one dotted line
  across the sheet, for scissors or a knife. `marks`: two short crop marks at
  the side edges, for a paper cutter. `off`: no line. Rebuild to apply it.
- `CONTRIBUTING.md` has a section on how to add a choice, and a test checks
  that every choice key is set, described and documented.

### Changed

- The layout file help now describes `foldouts` and `foldside`.

## 0.8.24 — 2026-11-08

### Changed

- The large-print copy (`-11x17`) shows the cut line as one dotted grey line
  across the full sheet, at the foot of the scaled page (14.24 in from the
  top). It replaces the two short crop marks at the side edges. The pages are
  the same.


## 0.8.23 — 2026-11-08

### Fixed

- Biber page 17 was still cut into two systems (3 + 13 staves instead of 16)
  after 0.8.22. The staves start where the system barline stands; the start was
  moved to the page edge (0.8.1) and the barline was looked for left of it.
  The connector is now also looked for at the start as found. Over the 70 pages
  of the Biber, the systems are the same as without that move. Analyse such an
  item again.

### Changed

- Help texts. `partitor analyse --help` lists `--join` and `--unjoin`. Every
  command, option and argument now has a description: `show`, `pieces`,
  `detect` and `build` (all options, with their defaults), `set`, `reid`,
  `rename`, and the commands `expand`, `contract`, `bars`, `parts`, `groups`
  and `meta`, which shared one line. The layout file explains `system_joins`.
  A test fails when a command, option or argument has no description.
  Builds are the same as 0.8.22.

## 0.8.22 — 2026-11-08

### Fixed

- A page with seven equal gaps between staves and no connector at the system
  start was cut into two systems (Biber, pages 5 to 12 and 14: 4 + 13 staves
  instead of 17). Since 0.8.1 the staff start moves to the page edge, and the
  connector is looked for at that place. A gap with no ink at the system start
  now stays joined when a neighbouring gap of the same size is joined and has no
  ink there either. A gap next to a bracket or barline is still a break.
  The effect was a wrong part suggestion and bar numbers counted twice on those
  pages. Analyse such an item again.

### Added

- `partitor analyse ID --join p5:4` (and `--unjoin`): no system ends after staff
  4 of source page 5, for two systems the analysis took apart. In the choices,
  answer `j` to join the system asked about with the one below it; the analysis
  runs again and the questions start over. The join is saved as `system_joins`
  and kept by every later analysis. The options are not in `--help` yet: that
  text is part of the G0 golden.

## 0.8.21 — 2026-11-07

### Changed

- `partitor plan` keeps the manual page breaks in its estimates: a break after
  bar N ends a page where a line ends after bar N. A row says "N break(s) end no
  line" when a break falls inside a line at that size. The plan data of a part
  now holds the bar numbers of its lines; a part built before this release says
  so and needs one rebuild.

### Fixed

- `pages --move` up to a page with no room did nothing useful: the page got
  shorter. It is now refused, with a message.

## 0.8.20 — 2026-11-07

### Fixed

- `partitor pages --move` kept the pages before the moved page only by chance:
  the planner could page the whole part again. The ends of the earlier pages that
  a move would change are now saved as manual breaks too. The guide said this
  already.
- `pages` with `all` stopped with a Python error. It now asks for one part.
- A failed repage after `pages --move` left the new breaks in the settings. They
  are put back now.
- `plan` took `foldside` from the last build, not from the settings.
- The mark `<- move a system?` showed when the next page had no room.
- A test of the analysis cache failed when the clock changed to the next minute
  between two builds (the saved build time was compared). It now ignores the time.

### Changed

- `pages --move`: one move for each call. A second `--move` was computed from the
  old pages.
- `pages` says when settings are not built yet. `plan` says that it does not use
  manual page breaks, and `plan ID PART N` warns when the part has them.

### Added

- `pages --dry-run`: show the pages after `--move`, save nothing.
- Menu key `l` asks for a move after the table.

## 0.8.19 — 2026-11-06

### Added

- `partitor pages ID PART`: one line for each page of a built part: its bars,
  its systems, the room left at the foot (in systems) and the turn after it
  (`PLAYING` for a turn while the player plays). `--move PAGE=N` moves the last
  N systems of a page to the next page (a negative N brings systems up); the
  part is paged again and the table shown again. `--clear` drops the manual
  breaks. Menu key `l`. The guide has a section "Fix a bad turn by hand".

### Fixed

- `partitor plan` (0.8.6 and later) could not reach the library through the
  root front end `bin/partitor`: it was missing from the list of library
  commands, so it ran without the library folder. `plan` and `pages` are now on
  the list.
- A page break set after a bar (`Part:breaks=45`) did nothing on a part with
  re-flow: a cut line has no list of bar numbers. The last bar of such a line is
  now the bar before the first bar of the next line.

## 0.8.18 — 2026-11-06

### Fixed

- A bar of rests on every staff that stands alone at the start or the end of a
  line, or a line with no barline of its own that holds one rest on each staff,
  was not seen as a rest at a page turn, so the planner called the turn a bad
  one. It is now a one-bar rest ("short rest" in the plan table). Each bar keeps
  its count of rest bars (`rest_counts`), so a line cut by re-flow gets the rest
  of its first and last bar. On the Trombones test part both fold sides now have
  no turn while playing.
- A barline that crosses every staff of a group is found before the staff
  lines are cleared (it was missed when the staves were many).
- Saved lines from before this release load without a rebuild.

## 0.8.17 — 2026-11-06

### Changed

- A page turn is reported as the player reads it: the printed page and the next
  bar ("page 26/30, before bar 45"). Before, the report said "PDF page 27 (after
  bar None)": the PDF page is one more than the printed page when the part has a
  title page, and the bar was often unknown. `repage` and the build warning use
  the new text; turns saved by an older build say "(PDF page N)".
- `plan` is listed in `partitor --help` and in the item menu (key `f`), and in
  the command table of `OPERATING.md` and in the operator flow.
- Docs: the plan guide has a "Which command?" table and no longer uses the word
  "leaf".

## 0.8.16 — 2026-11-06

### Fixed

- A merged multi-bar rest (0.8.11) at the start or the end of a line was not
  seen as a rest at a page turn. The page planner, `plan` and the turn report
  looked only at lines that are all rest. A page could end in a bad turn when
  moving one line would have ended it on a rest. A rest of 2 bars or more at a
  line edge now counts, and re-flow gives each cut line the rest of its first and
  last bar.
- Saved lines from before this release load without a rebuild (the two new
  values default to 0, so they keep their old turns until the part is rebuilt).

## 0.8.15 — 2026-11-06

### Fixed

- A merged multi-bar rest (0.8.11) on a line that was mostly rest was stretched
  wrongly when the line was justified: its H-bar was taken for a staff line, the
  space went into the blanks around it, the bar looked short and the count
  stood left of its middle. The staff lines are now read from the staff, the
  H-bar takes most of the extra space, and the count stays on its middle.

## 0.8.14 — 2026-11-06

### Fixed

- A merged multi-bar rest inside a line of a group score (0.8.11) showed its
  count above the top staff only. It now shows the count above every staff. A
  line saved by 0.8.11 to 0.8.13 still loads (its count stays above the top
  staff until the part is rebuilt).

## 0.8.13 — 2026-11-06

### Changed

- The help of `--rests` and the comment on `rests` in `layout.yaml` and
  `score.yaml` now say that a run of bars with only rests on every staff is also
  merged into one multi-bar rest (0.8.11). Text only.

## 0.8.12 — 2026-11-06

### Added

- A second way to make a fold-out, for a printer without ledger paper. A part
  with fold-outs now has a file `NN-part-foldout-flaps.pdf`: one Letter page per
  flap, printed on one side. Cut at the dotted line and tape the flap to the
  outer edge of its page.
- `NN-part-assemble.txt` describes both ways (A: ledger sheets, cut and fold;
  B: Letter flaps, cut and tape), the pages of the part file to print for way A,
  and for each flap the page and edge it is taped to.

### Changed

- The part file is complete: it holds every leaf except the flaps. Print all of
  it for the tape route, or only the listed pages for the ledger route (a ledger
  sheet replaces two consecutive pages). Before, the file had gaps.
- `plan` and the build name both ways: "2 fold-out sheets (17 x 11 in), or 2
  Letter flaps to tape". The record of the part in `score.yaml` has `flaps`.
- Docs: the guide, DESIGN §5.7 and the library layout describe the four files.

## 0.8.11 — 2026-11-06

### Added

- Rest merging inside a line (`rests: compress`, the default). A run of 2 bars
  or more that hold only measure rests on every staff of a part or group line
  becomes one multi-bar rest, with the count above the top staff. A bar with
  a note, a stem, a hollow whole note, a rest of another length, text, a
  rehearsal mark or a printed number is never merged. `rests: keep` turns it
  off. The lines are shorter, so re-flow and `plan` see fewer lines and pages.
- Saved lines (`.lines`) from before this release load without a rebuild: the
  new field `rest_labels` gets its default. A file with any other unknown
  field is still refused.

### Changed

- The page budget and the page turns of parts with long rests move: some
  parts need fewer pages or fewer fold-outs. Run `partitor rebuild` to apply.

## 0.8.10 — 2026-11-06

Change: `partitor plan` and the fold-out print are easier to follow (DESIGN.md §5.7, §5.8).

- `plan` shows a short table: the row as built and the best row of each paper (the fewest turns while
  playing, then the largest staff, then the fewest fold-outs). `--all` shows every row. The row numbers
  do not change. The column `1 bar` is now `short`.
- `plan` ends with a real example command (`plan ID PART N`, the best row).
- `plan PART N` says how many fold-out sheets the option needs, and the build says so too.
- A part with fold-outs gets `NN-...-assemble.txt`: what to print, the flip edge of each file, how to
  cut and fold, and for each sheet its place in the part file.
- Each sheet page has a line for the printer: the sheet number, the flip edge and the place.
- The sheet file is now `NN-...-foldout-sheets.pdf` (was `-foldout.pdf`). Build records have a new key,
  `assemble`.
- The dotted fold and cut lines are on the front of a sheet only. A second set on the back never met the
  first when printed (duplex registration).
- Fix: a justified line no longer pulls a final barline or double bar apart (the gap between the thin and
  the thick line was stretched, so the last bar looked as if it had an extra barline).
- The build warns when a font file is not found (the fallback has no music glyphs: an ambitus then has no clef).
- New guide `docs/PLAN-AND-FOLDOUTS.md`: use `plan`, print and assemble.


## 0.8.9 — 2026-11-05

Add: `partitor plan ID --group Name=Alto,Tenor`: the options of a group of parts that the item does not
have (DESIGN.md §5.8).

- The item is copied to a temporary folder, only the trial groups are built there (every part is skipped,
  the page cache is used), the tables are printed and the folder is removed. The item is not changed.
  Part names or numbers, repeat `--group` for more groups; the score order is kept.
- The trial groups take the layout of the item's first group (`group_gap`, margins, `binding`), and the
  table says `trial build`. Compare the tables with those of the single parts: joining parts removes
  turn points, because a joint line rests only where every staff rests.
- Internal: `cli_items.plan_table` and `plan_trial`; `plan` without `--group` is unchanged.


## 0.8.8 — 2026-11-05

Add: left fold-outs (DESIGN.md §5.7). Layout key `foldside`: `right` (default), `left` or `auto`.

- A left fold-out has the flap to the left of the verso (flap, verso, recto). Its sheet holds the flap
  and the verso on one side and the last recto of the previous group on the other. The flap is numbered
  `6a`, the verso `6b`.
- The planner follows the physical rules: a right fold-out cannot be followed by a left one, and a left
  fold-out cannot open the part after a title page. `auto` takes the right side unless the rules
  forbid it (the cost is the same).
- The sheet file and its cut and fold lines are as for the right fold-out. `repage` applies `foldside`.
- With `foldouts: off` or `foldside: right` output is the same as 0.8.7.


## 0.8.7 — 2026-11-05

Fix: `plan` models the label column of a group score, so the staff of a row is the staff that is printed.

- A group's lines get a label column (staff names, ambitus) after they are cut, and the staff shrinks
  to fit; a row of 6.5 mm built as 6.0 mm. `plan` now cuts for the larger size, lays the pages out at the
  printed size and sets `max_staff_mm` and `pages` so that the build reaches the row. The build saves the
  column width with the plan data (`label_px`).
- `lines.label_column`: the width of the column, taken out of `finish_lines` (output unchanged).
- Output of builds is the same as 0.8.6.


## 0.8.6 — 2026-11-05

Add: `partitor plan ID [PART ...] [N]`, the options of a part (DESIGN.md §5.8).

- A table of paper (Letter, ledger) and staff height (8 to 5 mm) with the pages, the turns by class and the
  fold-outs, from the lines of the last build (read-only, a fraction of a second). Without a part:
  the groups and the parts with a bad turn.
- `plan ID PART N` sets option N for that part (`paper`, `max_staff_mm`, `reflow`, `foldouts`,
  `pages`); `rebuild` makes it. The numbers of the rows stay the same after a choice.
- The build saves the lines before re-flow, with their real bar widths, in `lines/<part>.lines` (key `plan`).
  Parts built earlier are read from their saved lines (an estimate) or need a rebuild.
- `pages` accepts 1 to 99 (was 20): a Letter part of a group score can need 30 pages.
- Fold-outs are planned for Letter and A4 only: a sheet of two pages side by side.
- The command is not in `partitor --help` yet: that text is part of the G0 golden.
- Output of builds is the same as 0.8.5.


## 0.8.5 — 2026-11-05

Add: fold-outs. `foldouts: on` (per part: `set ID "Trombones:foldouts=on"`) plans the pages of a
bound part with `turnplan` and prints the fold-outs as ledger sheets (DESIGN.md §5.7). Default `off`: output is the same as 0.8.4.

- Page breaks, spreads and fold-outs are chosen for the whole part at once. A fold-out (verso, recto,
  flap) starts and ends at a rest turn; it costs less than a turn while playing.
- The part PDF holds the Letter pages; `NN-part-foldout.pdf` holds one ledger sheet per fold-out
  (front: the recto and the flap, with a dotted fold line and a dotted cut line 1/2 in off the flap;
  back: the outside of the flap, blank, and the verso that follows). Page numbers count leaves:
  `7a` the recto, `7b` the flap. The flap holds the same text width as the other pages.
- The report lists the class of each turn; a turn while playing is still a warning.
- `repage` applies `foldouts` without a rebuild. The part's record in `score.yaml` has `foldout` and
  `foldouts`.
- Internal: `render.draw_face` draws one page anywhere on a sheet; `render.page_lines` places the
  lines of a page. Output with `foldouts: off` is the same as 0.8.4.


## 0.8.4 — 2026-11-05

Add: a part can have its own paper, and a binding allowance at the spine.

- `Name:paper=letter|a4|ledger`: one part (a group) on its own paper while the item uses another. The
  build already applied a part's layout over the item's; `set` now accepts the key per part. Also per
  part: `margin_top`, `margin_bottom`, `margin_side`, `gutter`, `duplex`.
- `binding` (mm, default 0 = off; `set binding=12.7`, no command-line option): in double-sided print the
  outer margin stays `margin_side` and the spine margin is `binding` wider, for a punch or a comb
  binding. `gutter` is not used then. The staff is sized for the text width that remains. Parts of 1
  or 2 pages print single-sided without it. With the default 0, output is the same as 0.8.3.
- `set` also checks the margins of each part's own layout.


## 0.8.3 — 2026-11-05

Add: `turnplan`, a page-turn planner for bound parts. No user-visible change yet: the build does not
use it (DESIGN.md §5.7).

- `turnplan.plan_turns`: spreads (verso and recto, a turn after each recto) and fold-out groups
  (three faces, no turn between them), chosen for the whole part at once. Turn classes: rest (2
  bars or more), rest1 (one bar), attacca, bridge (one staff rests next to the turn) and bad. A
  fold-out must start and end at a rest turn: the flap is unfolded and folded in during the rest.
- Turn costs `PLAN_REST_ONE`, `PLAN_FOLD`, `PLAN_BRIDGE` and `PLAN_BAD` in `typography`.
- Output with the existing `plan_pages` is the same as 0.8.2.


## 0.8.2 — 2026-11-05

Fix: re-flow cuts every music line of a group score, so the staff can grow when long source
lines held it small.

- `reflow.find_prefixes`: a multi-bar rest line has no staff labels and split a movement into
  segments; a line alone in its segment had no clef and key prefix and stayed whole. Such a line now
  borrows the prefix of a line of the same movement with the same staves, by the same test as before
  (it must look like the donor up to the donor's prefix).
- `reflow.find_prefixes`: a line that lacks the highest common gap takes the next lower one it has,
  instead of staying whole.
- `reflow.find_prefixes`: the "same music after the gap" test no longer rejects a line when a blank
  of 2.5 sp follows the gap (a rest, or a first note far from the key), and it allows 1.2 sp of
  equal ink (a note head) instead of 0.5 sp.
- `strips.BAR_END_SP` (2.5 sp, was 2.0): a final or repeat barline is found at its middle, up to
  2.2 sp before the staff end; such lines (section ends) counted as not ending at a barline and
  stayed whole.
- On a real three-staff group score (62 lines) all 50 music lines are now cut (before: 41 of 62
  lines, 9 music lines whole), and the staff grows from 3.7 mm to the limit of the page budget.
  Output with `reflow: off` (the default) is the same as 0.8.1.


## 0.8.1 — 2026-11-02

Fix: scans with faded, dotted staff-line starts no longer split systems, and `detect` no longer stops
with `ValueError: min() iterable argument is empty`.

- `vision.extend_starts`: a staff whose line starts are dotted takes the page's left edge as its
  start when all 5 of its line rows hold ink there. Before, the longest solid run set the start, the
  staves of one system started at scattered x, and `group_systems` split the system. Indents and
  staves with a label to the left keep their start.
- `ownership.align_system_start`: if no staff of a system lies within 4 sp of the median start, the
  staves keep their own start. Before, `analyse_page` raised.
- A wrong start on a last staff (pages with a faint bass line) is now corrected. Output can differ
  from 0.8.0 on such pages.


## 0.8.0 — 2026-11-01

Staff labels with accents map to the right part, and publisher and rights lines in French,
Italian, Spanish and German are footer text. G0 output is unchanged.

- `mapping.fold_accents` folds accents (NFKD, combining marks dropped; `œ`, `æ`, `ß` written as
  `oe`, `ae`, `ss`; other letters stay). Label matching uses it: "Cör", "Cœur", "Violoncéllo"
  and "Basse continue" no longer lose points for an accent. Before, "Cör" against "Cor" scored
  0.67, below the 0.7 match limit.
- Footer text: the words `edizioni`, `ediciones`, `éditeur`, `editrice` and the rights phrases
  `droits réservés`, `diritti riservati`, `derechos reservados`, `Rechte vorbehalten` are
  footer. `Éditions` (with the accent) is now footer, as `Editions` was. Text is matched after
  accents are folded.
- The page-analysis cache is renewed once: the analysis code changed, so old entries are not used.

## 0.7.3 — 2026-11-01

A build or detect starts more page workers on a machine with little memory. No change in output.

- The memory one page analysis needs is now estimated from the size of the largest page and the
  dpi (about 36 bytes per pixel plus 0.1 GB), not set at 1.5 GB. Measured: 0.46 GB for A4 at
  400 dpi, 0.89 GB at twice the pixels. The estimate is 0.6 GB and 1.1 GB. On a machine with
  7 GB, a 60-page analysis now runs with 4 workers, not 1.
- `--jobs` and `PARTITOR_JOBS` still set the count by hand, and `PARTITOR_MEMORY_MAX` still sets
  the cap.

## 0.7.2 — 2026-11-01

The page analysis is much faster on scans with dust or specks. The result is the same, byte for byte.

- The step that gives a small unowned component to the owned component next to it compared each
  one with every owned component in a Python loop. On a page with many specks that was most of
  the time (one scanned page: 43 s, now 3 s; other pages 1.5 to 15 times faster). It now tests all
  owned boxes at once with numpy and keeps the same order of choice, so every owner is the same.
- The first run after this update analyses the pages again: the analysis source changed, so the
  cache key changed once.

## 0.7.1 — 2026-11-01

The page-analysis cache survives releases that do not touch the analysis. No change in output.

- The program version is no longer part of the cache key. The key already holds a hash of the
  analysis source, the cv2, numpy and pymupdf versions and the tesseract version, so a change
  to anything that can alter the result still gives a new analysis. A release that changes
  only other code, or only documents, keeps the entries.
- The first run after this update analyses again (the key text changed once); later releases
  do not.

## 0.7.0 — 2026-11-01

A rebuild no longer analyses the pages again when nothing that affects the result has changed.
The output, the messages (except one new line) and the exit codes are the same as before.

- New: `detect` and `build` keep the result of the page analysis in `cache/` in the item
  folder (one file per page, about 0.6 MB at 400 dpi) and read it back. Measured on a
  70-page score, part-only build of one group (60 pages analysed, one worker): 31 minutes
  without the cache, 31 seconds with it. The parts are pixel-identical and the saved lines
  are equal.
- The entry is keyed by the PDF content, page, dpi, OCR, the page header limit, the program
  version, the source of the analysis code, the cv2, numpy and pymupdf versions and the
  tesseract program and version. A changed input gives a new analysis, never an old result.
  An unreadable or old entry is deleted and the page is analysed again, with one `cache:` note.
  One entry per page stays.
- One new line when entries are found: `analysis cache: N of M page(s) found`.
- `PARTITOR_CACHE=0` keeps no cache and reads none. The wrapper passes it into the sandbox.
  `rm -r cache/` in an item folder is always safe.
- `detect` with one job now analyses each page with system base 0, as the workers do, when the
  cache is on, so that `detect` and `build` share the entries. The result is the same.
- New module `stagecache` (level 2), 35 new tests. Documented in `DESIGN.md` §12.4.

## 0.6.3 — 2026-11-01

- The `logo` line in the settings help of `layout.yaml` and `score.yaml` now says where the
  logo comes from: the file of `PARTITOR_LOGO`, else `logo.png` in the library folder. No
  change in behaviour. Existing files keep the old text until they are written again.

## 0.6.2 — 2026-11-01

Item commands start faster. No change in output, messages or exit codes.

- `list`, `show`, `set`, `expand`, `contract`, `bars`, `parts`, `groups`, `meta`, `rename`,
  `reid`, `proof`, `--version` and `--help` no longer load cv2, numpy or pymupdf. The
  engine imports them in the functions that use them, and `main` loads the build code for
  `pieces`, `detect` and `build` only.
- `PAPER` (paper sizes) moved from `render` to `config`; `step_size` (used by `expand` and
  `contract`) moved from `build` to `library`. Both are unchanged.

## 0.6.1 — 2026-11-01

- `partitor-install` step 6b (package readable by the service user) runs from `/`. It
  gave a false "package not readable" when run from a folder the service user cannot
  enter, such as `/root`, because `runuser` keeps the folder of the caller.

## 0.6.0 — 2026-11-01

The logo for title and back pages can live in the library.

- The engine looks for the file `logo.png` in the library folder (next to `inbox/` and
  `library/`). It is used when `PARTITOR_LOGO` is not set; `PARTITOR_LOGO` wins when both
  exist. No logo file at all: output is unchanged (no logo, no room kept, no warning).
- `logo=off` still removes the logo per piece. There is no per-piece logo file.
- A logo file that is not a readable image (library or `PARTITOR_LOGO`) gives one warning
  and the build goes on without the logo; before, a `PARTITOR_LOGO` file of that kind
  stopped the build.
- `build` and `repage` look up the library file and pass it to the page renderer in the
  option `_logo_file`. It is not stored in `.lines` files.
- `partitor-install` also checks that the service user can read `<library>/logo.png`
  (a warning only; silent when there is no file). `partitor-init` tells whether the
  library has a logo when you answer `none`.
- Docs: `docs/DESIGN.md` §5.5 and §9, `docs/INSTALL.md`.

## 0.5.0 — 2026-10-31

The engine is now the package `lib/partitor/`, in 23 modules with a fixed import order
(plan: `docs/DESIGN.md` §12). `lib/partitor-engine` is a launcher. Same commands, same
options, same output, same sandbox: 50 golden cases checked with `tools/g0_golden.py`.

### Added

- Module `cli_main` (the menu, `main` and the sandbox check; level 9; about 300 definition
  lines): the last module of the split.
- `python -m partitor` (with `PYTHONPATH=lib`) starts the same function as the launcher.
- `docs/HISTORY-ENGINE.md`: the development history of the engine, newest first. It was the
  header comment of `lib/partitor-engine`; the text is unchanged except one reference to a
  note that is not in this repository.
- 6 new tests: 521 are found now (see Removed). They cover the launcher (it defines nothing
  and starts `cli_main.main`), `python -m partitor` and equal `--help` text, the levels and
  the module reads of `cli_main`, and the test view `pt` (a write reaches the owner module,
  a name that no module defines is refused, no name is defined twice).

### Changed

- `lib/partitor-engine` shrank from about 9 800 lines (0.4.2) to 163: the usage text and about
  6 lines of code. The shim imports of the moved names are gone.
- The test view `pt` is now built from the package modules instead of loading the script.
  Tests that read the script as text or loaded it as a module read the package instead.
- Docs: `docs/DESIGN.md` §12, `CONTRIBUTING.md` and the README tag example describe the final
  layout.

### Removed

- `tools/move-symbols.py` and its 25 tests (`tests/test_move_symbols.py`): the tool moved code
  from the script into modules and has no use now. The minimum test count (`MIN_TESTS`) falls
  once, from 540 to 521: the 25 tests of the tool leave and 6 new tests join. It only rises
  from here.

## 0.5.0-dev.8 — 2026-10-31

Seventh move of engine code (plan: `docs/DESIGN.md` §12). Four modules leave the engine
script and go to the package `lib/partitor/`. No behaviour change: the output is the same
(50 golden cases checked with `tools/g0_golden.py`).

### Added

- Modules `cli_common` (the shared CLI helpers and the `set` command; level 6), `cli_bars`
  (the `bars` command) and `cli_parts` (the `parts` and `groups` commands, the ambitus menu;
  both level 7), and `cli_items` (the item commands; level 8) in `lib/partitor/`, about
  1 350 definition lines in all. The six CLI helpers that call each other in a ring
  (`saved`, `_item_or_die`, `_lib_or_die`, `cmd_set`, `_cmd_step`, `bar_summary`) are
  together in `cli_common`. The script imports the names, so commands, options and output
  stay as they were.
- `cmd_rebuild` is patched by tests, so it has no shim in the script: menu `r` and the
  command table of `main` read `cli_items.cmd_rebuild`.
- 5 new tests: 540 are found now (535 before). They cover the levels and the imports of the
  four modules (no `global`, no import between `cli_bars` and `cli_parts`), that
  `cmd_rebuild` has no shim and is not imported by name, that `main` and menu `r` call the
  `cmd_rebuild` of `cli_items` (a fake is called), and that the ring helpers are the
  objects of `cli_common`.

### Changed

- Tests that replaced `cmd_rebuild` on the script now replace it on `cli_items`.
- The test of the `partitor-init` hint reads the package modules too, because the hint
  moved with the CLI. The test that the wrapper lists every library command accepts a
  command table entry of the form `module.cmd_name`.
- `tools/modules.txt` maps the four modules to the test files that use their names.
- Docs: `docs/DESIGN.md` §12 and `CONTRIBUTING.md` list the 22 modules that exist.

## 0.5.0-dev.7 — 2026-10-31

Sixth move of engine code (plan: `docs/DESIGN.md` §12). Two modules leave the engine
script and go to the package `lib/partitor/`. No behaviour change: the output is the same
(50 golden cases checked with `tools/g0_golden.py`).

### Added

- Modules `build` (the `pieces`, `detect` and `build` commands, `run_detect`, `run_build`,
  build reports, size steps; about 840 definition lines) and `proof` (the proof PDF; about
  180 definition lines) in `lib/partitor/`. Both sit on level 5 and import nothing from each
  other. The script imports their names, so commands, options and output stay as they were.
- `run_build` and `cmd_build` are patched by tests, so they have no shim in the script: the
  script reads them as `build.run_build` and `build.cmd_build` (the command table of `main`
  too). `LAST_BUILD` is changed in place only; the script and `build` share one list.
- 6 new tests: 535 are found now (529 before). They cover the level and the imports of
  `build` and `proof`, that `run_build` and `cmd_build` have no shim and are not imported
  by name, that `run_build` and `main` call the `cmd_build` of `build` (a fake is called),
  and that `LAST_BUILD` is one list.

### Changed

- Tests that replaced `run_build` or `cmd_build` on the script now replace them on `build`,
  and assert that the fake was called.
- `tools/modules.txt` maps `build` to the test files that use its names.
- Docs: `docs/DESIGN.md` §12 and `CONTRIBUTING.md` list the 18 modules that exist.

## 0.5.0-dev.6 — 2026-10-31

Fifth move of engine code (plan: `docs/DESIGN.md` §12). One module leaves the engine
script and goes to the package `lib/partitor/`. No behaviour change: the output is the same
(50 golden cases checked with `tools/g0_golden.py`).

### Added

- Module `library` (item folder, ids, load and save, set keys, parts folder swap) in
  `lib/partitor/` (about 500 definition lines). The script imports its names, so commands,
  options and output stay as they were. No test patches a name of `library`, so no name
  needs a read through the module.
- 3 new tests: 529 are found now (526 before). They cover the level and the imports of
  `library` (it has no `global` and imports no patched name by name), and that
  `check_margins` is one object in `config` and `library` and is no longer in `render`.

### Changed

- `check_margins` and `MIN_MARGIN_MM` moved from `render` to `config`: only the build
  command and `library` use them, `render` does not. The code is unchanged.
- `tools/modules.txt` maps `library` to the test files that use its names.
- Docs: `docs/DESIGN.md` §12 and `CONTRIBUTING.md` list the 16 modules that exist.

## 0.5.0-dev.5 — 2026-10-31

Fourth move of engine code (plan: `docs/DESIGN.md` §12). Two modules leave the engine
script and go to the package `lib/partitor/`. No behaviour change: the output is the same
(50 golden cases checked with `tools/g0_golden.py`); saved `.lines` files still load.

### Added

- Modules `lines` (line fitting, labels, multi-bar rests, saved `.lines` files) and
  `render` (paper, packing, page plan, part drawing) in `lib/partitor/` (about 1 000
  definition lines). The script imports their names, so commands, options and output stay
  as they were. The page-turn costs stay in `typography`; `render` imports them.
- 6 new tests: 526 are found now (520 before). They cover that a change of
  `render.SYSTEM_GAP_LAST` reaches the page plan and that a name set on the script does
  not, that `render.LAST_RENDER` is the one dict the script shares and `render_part` fills
  in place, that the `.lines` reader and writer belong to `lines` and accept the new
  class paths, that the turn costs are the objects of `typography`, and the levels and
  imports of the two modules.

### Changed

- Tests patch `render.SYSTEM_GAP_LAST` (the script has no copy of it).

## 0.5.0-dev.4 — 2026-10-31

Third move of engine code (plan: `docs/DESIGN.md` §12). Three modules leave the engine
script and go to the package `lib/partitor/`. No behaviour change: the output is the same
(50 golden cases checked with `tools/g0_golden.py`); saved `.lines` files still load.

### Added

- Modules `reflow` (re-flow of strips), `ownership` (ink ownership, safety gate, barline
  detection) and `analysis` (page loop and preview) in `lib/partitor/` (about 1 560
  definition lines). The script imports their names, so commands, options and output stay
  as they were. `ownership` is the one module above the usual size limit.
- 8 new tests: 520 are found now (512 before). They cover that `analyse_one` is reached
  through the `analysis` module (one job, workers, build), that the script keeps no copy of
  it, the levels and imports of the three modules, that `ownership` reads `config.TUNE`,
  and that `PROOF_H` is data of `analysis` that no other file sets.

### Changed

- The script reads `analysis.analyse_one` (tests patch that name, so it has no copy in the
  script).
- The comment on `PROOF_H` no longer says that `preview_page` sets it: nothing does.
- `tests/test_analysis.py::TestDetectParallel` no longer depends on a terminal: the helper
  that runs `detect` sets `console._TTY` to false, so one job and workers print the same
  text (before, the test failed when run on a terminal). No engine code changed for this.
- Docs: `docs/DESIGN.md` §12 and `CONTRIBUTING.md` list the 13 modules that exist.

## 0.5.0-dev.3 — 2026-10-31

Second move of engine code (plan: `docs/DESIGN.md` §12). Three modules leave the engine
script and go to the package `lib/partitor/`. No behaviour change: the output is the same
(50 golden cases checked with `tools/g0_golden.py`); saved `.lines` files still load.

### Added

- Modules `vision` (page render, staff and system detection, OCR), `clef` (clef
  signature, note steps, ambitus maths) and `strips` (strip build, bar marks, rehearsal
  boxes) in `lib/partitor/` (about 1 410 definition lines). The script imports their
  names, so commands, options and output stay as they were.
- 8 new tests: 512 are found now (504 before). They cover the OCR state in `vision`, the
  clef caches, that `refresh_ambitus` has no menu code, that the three new modules do not
  import each other or a patched name, that they import alone, and the move tool check
  against a script that already holds shims of an earlier step.

### Changed

- The script reads the path of tesseract as `vision._TESS["path"]`. The key `"warned"`
  of that dictionary was never used and is removed.
- `tools/move-symbols.py --check` now counts the modules of earlier steps as existing, so
  it can check a step against the script of the last release. The file has the executable
  mode.
- Docs: `docs/DESIGN.md` §12 and `CONTRIBUTING.md` list the 10 modules that exist.

## 0.5.0-dev.2 — 2026-10-31

First move of engine code (plan: `docs/DESIGN.md` §12). Seven modules leave the engine
script and go to the package `lib/partitor/`. No behaviour change: the output is the same
(50 golden cases checked with `tools/g0_golden.py`); saved `.lines` files of earlier
versions still load.

### Added

- Modules `console`, `config`, `model`, `typography`, `mapping`, `bars` and `parallel` in
  `lib/partitor/` (about 1 120 definition lines). The script imports their names, so
  commands, options and output stay as they were.
- `tools/move-symbols.py`: moves named top-level code from the script to a module, text
  unchanged, with a check that proves it. It is temporary and goes away in the last step.
- `tests/data/lines-0.4.2.lines`: a saved-lines file written before the move; a test loads
  it. `tools/check-repo.sh` skips the licence-line check for binary fixtures in
  `tests/data/`.
- 40 new tests: 504 are found now (464 before). They cover the move tool, the font search
  path, the progress-line switch in a worker, the colour setting of the console module,
  saved-lines compatibility, results that workers return, and that every module imports
  alone.

### Changed

- The reader of saved lines (`.lines`) also accepts class paths below `partitor.`. Files
  written from now on name `partitor.model.Strip`; an older engine that reads one asks for
  a rebuild of the part. `LINES_FORMAT` stays 1.
- Tests that replace `fork_map` or `SIZE_FIRST` now replace the name in its module
  (`parallel`, `config`) and check that the replacement was called. `tests/test_docs.py`
  reads the script and all package files as engine text, closes the files it opens, and
  skips the one line of the NAS guide that names its example vendor instead of naming that
  vendor in the test.
- Docs: `docs/DESIGN.md` §12 and `CONTRIBUTING.md` list the modules that exist, the
  exact rule for shared state, the reader of saved lines and the move tool. The header of
  `lib/partitor-engine` names the right install path and the package.

## 0.5.0-dev.1 — 2026-10-31

Start of the modular split of the engine (plan: `docs/DESIGN.md` §12). This step moves
no engine code. No behaviour change: the output is the same (50 golden cases checked
with `tools/g0_golden.py`).

### Added

- Package `lib/partitor/`. For now it holds only `VERSION`; the engine code follows in
  small steps.
- `tools/check-modules.py` with the list `tools/modules.txt`: checks the module structure
  (import levels, cycles, file headers, `global` use, names that tests patch, module size,
  leftover files). `--import` imports each module alone; `--affected MODULE` lists the
  modules that import it and the tests to run. It runs in `tools/check-repo.sh` and in CI.
- `tests/patchable.txt`: the names that tests replace at run time. No module may import
  one of them with `from ... import NAME`.
- `tests/support.py`: the shared test helpers, with the engine loader. An import error of
  the engine now stops the test run; before, it skipped all engine tests without notice.
- `partitor-install` compiles the bytecode of `lib/partitor` as root, so the read-only
  service user does not compile every module in memory at each start. It also warns when
  the service user cannot read the package.
- `tools/bench-start.sh [N]`: wall time of `partitor-engine --version`, with the median.
- A test fails when fewer tests are found than before (`MIN_TESTS` in `tests/test_ci.py`).
- 62 new tests: 464 are found now (402 before). They cover the module checks, the test
  support, the engine start, the installer steps, `m0_depmap` input handling, the start
  script, and the match of `docs/DESIGN.md` §12 and `CONTRIBUTING.md` with
  `tools/modules.txt`.
- `docs/DESIGN.md` §12 (code map: modules, import levels, where a DESIGN section lives,
  rules); `CONTRIBUTING.md` "Where does my change go".

### Changed

- `VERSION` of the engine now lives in `lib/partitor/__init__.py`; the script imports it.
  The file `VERSION` stays for the wrapper and the installer, and a test checks that both
  agree.
- `tests/test_partitor.py` is split into nine files by area (`test_analysis.py`,
  `test_mapping.py`, `test_bars.py`, `test_parallel.py`, `test_layout.py`,
  `test_render.py`, `test_clef.py`, `test_library.py`, `test_cli.py`). The 292 tests are
  the same.
- `tools/g0_golden.py`: the default of `--tests` is `tests/support.py`.
- `tools/m0_depmap.py` reads a folder or several inputs. A name defined in two files stops
  the run. One file is read as before. `networkx` is imported only when the map is built.
- CI: the best-effort macOS job runs on `macos-15` (GitHub retires the `macos-14` image on
  2026-11-02); the gate job runs `tools/check-modules.py --static`; the Ubuntu job also
  runs `tools/check-modules.py --import`; shellcheck covers `tools/bench-start.sh`.
- Docs: `docs/DESIGN.md` §9 and §10, `docs/INSTALL.md`, `docs/SANDBOX.md` and
  `CONTRIBUTING.md` describe the new files and installer steps.

## 0.4.2 — 2026-10-30

### Added

- `new --jobs N|auto`: workers for the analysis and the build steps of the
  wizard. `PARTITOR_JOBS` still applies when the option is absent.
- `partitor-install` warns when `PARTITOR_LOGO` names a file that is missing,
  that lies where the sandbox cannot see it (`/home`, `/root`, `/run/user`,
  `/tmp`, `/var/tmp`), or that the service user cannot read. It is a warning
  only: without the logo the engine builds as before.

### Changed

- CI uses `actions/checkout@v6` and `actions/setup-python@v6`, which run on
  Node 24 (the Node 20 deprecation notices go away).

### Fixed

- Docs: the README status line and a line in `KNOWN-LIMITS.md` named
  0.4.0 release candidates. `docs/DESIGN.md` now describes the parallel
  analysis (new §4.4), `--jobs` for `new`, `detect` and `rebuild`, and the
  installer's logo check.

## 0.4.1 — 2026-10-30

### Changed

- `detect` (and `new`, which runs it) analyses the pages in parallel worker
  processes, as `build` does. Before, one process analysed the pages one by
  one, so a long score took much longer in `detect` than in `build`. The
  output is the same as with one process: the same `layout.yaml`, preview
  files, system ids, titles, check counts and printed text, in page order.
- With workers, `detect` prints the worker count, the memory of the largest
  worker, and the analysis time.

### Added

- `detect --jobs N|auto`. `PARTITOR_JOBS` applies to `detect` and `new` too.
  `--jobs 1` keeps the single-process loop.

## 0.4.0 — 2026-10-29

First public release. Same code as 0.4.0-rc.2; checked on the production host (50 golden cases, parts identical).

## 0.4.0-rc.2 — 2026-10-29

First public release candidate. The private line was 0.3.0-dev.42. The engine's
processing is unchanged: a golden test of 50 cases gives identical PDF pages
before and after the move.

### Added

- `bin/partitor-install`: installer (local or SMB library), with
  `--check`, `--dry-run` and `--config FILE`.
- `bin/partitor-init`: guided setup. Asks for storage mode, library path, SMB
  host, share, user and password (silent), memory cap and logo; writes the
  settings file and credentials; runs the installer. `--yes` for no questions.
- The installer also links `partitor-init` and `partitor-install` in
  `/usr/local/sbin`.
- Local library mode (default `/var/lib/partitor/library`).
- `PARTITOR_MEMORY_MAX=auto` (70 % of the memory, at least 1G) is the default.
- `PARTITOR_LOGO`: an optional PNG file for title and back pages.
- Documentation: `README.md`, `docs/` (install, storage, operating, sandbox,
  design, library layout, known limits, overlays), `SECURITY.md`,
  `CONTRIBUTING.md`, `NOTICE`.
- `docs/operator-flow.html`: step-by-step guide for an operator.
- CI (`.github/workflows/ci.yml`): repo gate and shellcheck; tests on Ubuntu
  24.04 with Python 3.12 and 3.13; best-effort tests on macOS. Dependabot for
  the actions; issue and pull request templates.
- `tools/check-repo.sh` (repo gate), `tools/g0_golden.py` (golden renders),
  `tools/m0_depmap.py` (function dependency map).
- One version for engine, wrapper and installer: the file `VERSION`. A test
  checks that they agree.

### Fixed

- Made CPU-count and OpenCV thread-restoration tests portable across macOS and
  OpenCV builds.

### Changed — BREAKING (for the private line)

- `PARTITOR_SHARE` is now `PARTITOR_LIBRARY`. Default
  `/var/lib/partitor/library` (was `/mnt/partitor`).
- `PARTITOR_NAS` is now `PARTITOR_SMB_HOST`, with `PARTITOR_SMB_SHARE`
  (default `partitor`). The mount point is `PARTITOR_LIBRARY`.
- `setup` is now `bin/partitor-install`. The repository is the install: the
  venv is `venv/` in the clone, and `/usr/local/sbin/partitor` is a link to
  `bin/partitor`.
- Mount units are written from templates (`share/systemd/*.in`). The old
  drop-in `10-nas.conf` is no longer used.
- `partitor --sandbox-check --share` is now `--sandbox-check --library`.
- The logo is optional. Without `PARTITOR_LOGO` there is no logo, no space kept
  for it and no warning.

### Removed

- Publishing to a web server. It is out of scope (`README.md`, Scope).

### Library layout

No change to the contract in `docs/LIBRARY-LAYOUT.md` (it is first written
down in this release; the layout is that of the private line).

### Known limits

See `docs/KNOWN-LIMITS.md`. Not checked: golden renders on Python 3.12, the
installer on Ubuntu 24.04, macOS.
