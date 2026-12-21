<!-- SPDX-License-Identifier: AGPL-3.0-or-later -->
<!-- Copyright (C) 2026 Nathan Wilkes -->
# Browser

**Experimental. Not supported. A public beta.** Linux is the supported system
(`INSTALL.md`).

The browser version is a static web page. The partitor engine runs inside the web browser, in
WebAssembly (Pyodide: Python built for WebAssembly). There is no server program and no upload:
the host only sends files, and scores never leave the computer. Two pages: the musician page
(`index.html`, the site root; first version) and the developer test page (`dev.html`, `/dev`).
Both use the engine's question protocol (`DESIGN.md` §12.6).

Targets: desktop browsers on Windows and macOS. Not iPad. A phone is not a target, but see Test status.

## Try it

- Address: <https://app.partitor.ca/>. It is open to everyone: no account and no log-in. Your
  scores stay on your computer: the page runs partitor in the browser and uploads nothing.
- A desktop computer with a recent Chrome, Edge, Firefox or Safari, and about 1 GB of free memory.
  The first visit downloads about 52 MiB.
- Safari must be 16.4 or later (on an iPhone or iPad: iOS or iPadOS 16.4). An older browser shows
  "This browser is too old for partitor" and does not start. An iPad that cannot update past
  iPadOS 15 (for example the iPad Air 2) cannot run partitor.
- Click **New score from a PDF**, then answer the questions. The proof shows beside them. Then
  **Build parts** and **Download parts**.
- The browser keeps your pieces, but it can clear them. **Save zip** keeps a copy of a piece;
  **Open a saved zip** brings it back.

## Limits for testers

- **Use a desktop computer.** A phone can work, but it is not tested for a whole piece.
- **It is slower than the Linux version, and the speed depends on your processor.** For a 12-page
  scan: about 7 minutes on an older laptop (partitor 0.45.5). A recent phone was more than twice as
  fast as that laptop in an earlier test. Extra processor cores do not help.
  Keep the tab open while partitor works. **Stop** beside the status line stops what partitor does
  now: what it saved before stays, and a build that stops leaves the parts as they were. If the page
  closes or reloads, partitor keeps the pages analysed and the answers saved so far, and asks
  **Continue where you stopped?** when you open it again.
  Before a long step (analyse again, build) partitor says how many pages it must analyse and about how
  long that takes on this computer.
- **Check the staff names.** The text recognition can read a name differently from the Linux
  version. Correct it in the questions.
- **Save a copy.** The browser keeps your pieces, but clearing the browser's data removes them, and
  a private window keeps nothing. Use **Save zip** for each piece you want to keep.
- **One tab.** partitor runs in one tab of a browser at a time. A second tab says that partitor is open
  in another tab and waits; **Use this tab anyway** moves partitor to it, and the first tab stops as if
  it were closed.

The full list, for developers, is the section "Limits" of `platforms/browser/README.md`.

## What works

First tested with partitor 0.23.2 in Node and in headless Chromium (Linux). The Node tests of
"Test status" below check `detect` and `new` again on each machine that has `dist/` built:

- `detect`, `build`, `new` (the library wizard) and `list`, on a vector score and on scans.
- At the same library versions, the output equals the native output: layout.yaml and every part
  page, on a vector score, a 1-page scan and a 12-page scan.
- OCR (staff labels, printed bar numbers, titles) with the WebAssembly Tesseract of
  tesseract.js-core, called synchronously from the engine (hook `ocr_runner`, `DESIGN.md` §12.6).
- The engine's questions appear on the page and take the answers.
- The library stays in the browser's storage after a page reload (IndexedDB).
- The page makes no request to another site.
- The test page shows the proof in a column beside the questions (see "Use the test page").
- The musician page: pieces, questions as forms, progress, proof, parts as a zip (see "The
  musician page").
- An item goes out as a zip and comes back from a zip or a folder, also an item folder of a Linux
  library.

Test status: the tests in `platforms/browser/tests/` run on Linux (`tests/test_packs.py` loads
them): the hooks with mocks, the build script, the deploy script (with stub programs; nothing
is uploaded), the page functions (proof, import, export), and in Node `detect` against a native
run, the calls of the page, `new` on the question protocol, and engine unit tests inside Pyodide
(justify, the exact resampling, the line openings in numpy), where the native integer is 32 bits (they skip without `dist/` or `node`; CI skips them). `dev.html`
had a check in headless Chromium, and a live test on the test site in a desktop browser. That is not a
test of Safari, Firefox, Edge or a real Windows or Mac computer: those are not tested.
Live, by the maintainer (2026-12-03, partitor 0.22.0, the musician page): Safari on an iPhone
opened the test site, analysed an 8-page score in about 5 minutes and asked its questions
(up to the title). A whole piece on a phone is not tested yet.

## Limits

- **Slow.** The analysis uses one processor core, so its time depends on the speed of one core. A
  12-page phone scan, `detect` in Node on a laptop with an Intel i7-10610U: 704 s with partitor
  0.45.4, 395 s with 0.45.5, 167 s on native Linux with one job. So the browser is about 2.4 times
  slower than native on one core (before 0.45.5: 4 to 8 times). Measured earlier (0.23.2): about 5
  minutes on an iPhone 14 Pro Max, 12 to 15 minutes on that laptop. One vector page: about 46 s (0.23.2).
  The cause: OpenCV in Pyodide has no SIMD and runs one thread. Since 0.45.5 the line openings,
  where this cost most, use numpy with the same pixels (`docs/DESIGN.md` §12.6).
  Since 1.2.0 the kernels (`kernels.wasm`, SIMD) do the heaviest steps: the same 12-page scan took 535 s with 1.1.2 and 287 s with 1.2.0
  (`detect` in Node, same laptop, byte-equal output). Without WebAssembly SIMD the old code runs, at the old speed.
- **Memory.** The engine used 600 to 930 MB of WebAssembly memory. WebAssembly (wasm32) can use at
  most 4 GiB; a browser may give a tab less.
- **One job.** WebAssembly cannot fork. The pack's hook `can_fork` says no, and the entry point sets
  `PARTITOR_JOBS=1`. `--jobs` above 1 runs one job and gives one `jobs:` warning.
- **OCR can differ from Linux.** tesseract.js-core 6.1.2 contains Tesseract 5.1.0; Ubuntu 24.04 has
  5.3.4. The language data is the same file. On a 12-page scan the two read 3 things differently:
  two staff labels and one printed bar number. Check the staff names in the wizard.
- **Library versions differ from Linux.** The browser has numpy 2.2.5, OpenCV 4.11.0.86 and PyYAML
  6.0.2 (the Pyodide 0.29.5 builds); Linux pins newer versions (`requirements.txt`). PyMuPDF is
  1.28.2 on both. On scans this can change a result: on one 12-page scan, one system had 2 bars
  against 3. Vector scores gave the same output. The cause is the deskew of a scan
  (`cv2.warpAffine`, bilinear): OpenCV 4.11 and 5.0 give up to 5 grey levels different on about
  6% of the pixels. Render, flatten and binarize are equal; after the rotation, edge pixels and
  staff positions move by 1 px. On the 10 real test pages (B1, repeated 2026-12-20 with partitor 1.1.0, `detect` in Node against native: 8 equal, 2 with other staff labels: `[I]` against `[II]`, and `fay` against `Staff 3`/`Staff 4`; both are OCR, Tesseract 5.1.0 against 5.3.4, and the only differences); earlier (B1, 2026-12-03): 4 equal, 4 with 1 px or
  bar-number differences, one clef read as F4 against C4, and one page with other staff labels (OCR).
  Since partitor 0.23.0 the deskew and the dewarp use partitor's own resampling, with the same
  pixels on Linux and in the browser (`docs/DESIGN.md` §12.6); OCR remains a difference.
- **Browser storage can be cleared.** The library lives in the browser's site storage (IndexedDB).
  Clearing site data, a private window, or the browser itself under low disk space removes it.
  Save each item as a zip (Save zip, on either page) and keep the zip elsewhere.
- **Page cache.** The stage cache is on, as on Linux (`docs/DESIGN.md` §12.4): a second analysis and
  the build read the pages that are analysed already (2 scanned pages, headless Chromium, i7-10610U:
  build 126 s without the cache, 11 s with it). About 0.6 MB a page. All caches together stay
  under 150 MiB: after each command the cache of the item analysed longest ago goes first. **Save zip**
  leaves the cache out, and an opened zip brings none.
- **Load time on a phone, emulated (2026-12-20, partitor 1.1.0; emulated, not a phone).** Headless Chromium, a 390 x 844 mobile
  viewport, a new browser context for each run (empty cache and storage), the page served from localhost (no network time),
  CPU throttling 4x (DevTools `Emulation.setCPUThrottlingRate`): the page said ready after 7.8, 6.9 and 7.4 s (5.8 s without
  throttling). A real phone has a slower network and other limits; the figure only shows the trend.
- **Start-up.** Measured on a quiet laptop in headless Chromium, from localhost (so no network time), partitor 1.0.2: the page said
  ready after 8.4 s. Pyodide took 3.9 s, numpy, OpenCV and PyMuPDF 3.0 s, the engine import 0.9 s, the OCR 0.4 s. Now the worker
  says ready after Pyodide, PyYAML, `engine.zip`, the library sync and the engine import (about 5.7 s), and loads the rest in the
  background (about 9 s in all). The library list (list, delete, Save zip, Show proof) needs none of them (a test imports the entry
  module with numpy, OpenCV and PyMuPDF blocked). Every other command waits for the background load (`heavyReady`), so it is never
  slower than before by more than about 0.6 s. The page also keeps the list of the last visit in `localStorage` (`partitor-app-list`,
  a copy; the library stays in IndexedDB) and shows it at once, with the buttons off, until the worker says ready; a list of
  another build is not shown. The big files (engine, wheels, `eng.traineddata`) start to download at once, at low priority.
  1.1.3 shortens the start further, with the same output: (1) the build compiles `.pyc` files with Pyodide itself (`mkpyc.mjs`, in
  Node): `engine.zip` holds `__pycache__/*.cpython-313.pyc` of the engine and of the pack, and `site-pyc.zip` the `.pyc` of numpy,
  OpenCV, PyYAML and PyMuPDF (`lib/python3.13/site-packages/...`, 3 MB). The worker unpacks it after `loadPackage` and before the
  first import of these packages, only when the Python that is running equals the one that compiled the files (`build.json`: `python`,
  `pyc_tag`); else it skips the archive and says so in the console. A `.pyc` of another Python would be ignored anyway. The mode is
  unchecked-hash and the zip stamps are fixed, so two builds give the same bytes. Cold import of numpy, OpenCV, PyYAML, PyMuPDF and the
  engine in Pyodide under Node: 3.5 s before, 1.05 s with the archives (the numbers of the 1.1.3 release are in the CHANGELOG).
  (2) The OCR reads only `eng.traineddata` before "ocr ready" (4.1 MB, not 12.7 MB); after it the worker fetches `deu`, `lat`, `ita` and
  `fra` at low priority, only to warm the HTTP cache. The first use of a language (`ocr_languages=eng,deu`) reads the file from the
  cache with a synchronous request (`loadLang` in `web/ocr-bridge.js`) and writes it to the Tesseract file system. `partitorOcrLangs()`
  still lists all five, so the engine accepts the setting at once. (3) The clef templates are drawn with a `TextWriter` and one kept
  `Font` (the same pixels as `insert_text`; 1 s less in the browser, 0.3 s on Linux).
  Tried and left out (2026-12-19): the Pyodide start is 3.8 s of Python start-up, not wasm compile (0.06 s), and the cache headers
  (`immutable`) did not change it. A Pyodide memory snapshot (`_makeSnapshot`, with the engine imported) restored in 0.3 s, but it is
  private and experimental in Pyodide 0.29.5: it holds no files of the in-memory file system, `loadPackage` cannot run before it, and
  after a restore `import numpy` raised a fatal "function signature mismatch" in Node, and the browser tab crashed during an analysis.
  Try it again with a later Pyodide.
- **Download.** About 52 MiB (about 40 MB with gzip) at the first visit; the browser caches it. The largest
  file is the PyMuPDF wheel (18 MB). The build checks that no file is above 25 MiB.
- **Minimum browser.** Pyodide 0.29.5 uses class static blocks, a JavaScript syntax that Safari
  reads from 16.4 (Chrome 94, Firefox 93, Edge 94). An older Safari stops at
  `SyntaxError: Unexpected token '{'` in `pyodide.asm.js`. Before the engine starts, both pages run a
  one-line script with that syntax; when it does not run, the page says the browser is too old.
- **One tab, not an item lock.** WebAssembly has no `fcntl`. Instead, both pages (`index.html` and
  `dev.html`) hold one Web Lock, `partitor-library` (`web/onetab.js`), while they are open: a second tab of
  the same browser does not start the worker and offers **Use this tab anyway**, which takes the lock
  (`steal`); the first tab then ends its worker (`terminate`), as a close of the tab does, and a command
  that ran there is put back from the journal in the new tab (**Continue where you stopped?**). It fails
  open: without `navigator.locks`, or when a request fails for another reason, the page starts as before
  and writes the reason to the **Log**. Safari has Web Locks from 15.4. Two browsers (or a private
  window) have two libraries, so they need no lock.
- **Stop while the engine works.** The page gives the worker one byte of shared memory (`{sab, intr}`),
  and the worker gives it to Pyodide (`setInterruptBuffer`). **Stop** writes 2 there; Python raises
  `KeyboardInterrupt` at its next check, and the engine stops as at Ctrl-C (`stopped (Ctrl-C)`, exit
  code 130). A call into a library (OpenCV, PyMuPDF, Tesseract) ends first, so the page says
  "Stopping…" until then. A stopped command ends as any command: the worker syncs IndexedDB and clears
  the journal, so no **Continue where you stopped?** follows. What a stop leaves (checked in Node on a
  3-page score, 0.52.0): during the analysis of `new` or `analyse`, the pages analysed before and an
  unchanged `score.yaml`; during a build, `parts/` as it was (the build writes `parts.new/`). The
  stage cache and `score.yaml` are written to a temporary name and renamed, so a stop leaves no half
  written file. At a question the worker waits in `Atomics.wait`; there the form's own **Stop** (the
  answer `q`) stops.

## How it works

One core, no fork (`docs/DESIGN.md` §12.6). The browser runs the same `lib/partitor/` as Linux,
from `engine.zip`. This pack only sets the hooks and makes the page. Linux is primary: a core
change for the browser keeps the Linux output equal, and core code does not assume a 64-bit
native integer (WebAssembly has 32 bits).

| File | Job |
|---|---|
| `partitor_browser/pack.py` | The hooks: OCR through `js.partitorOcr`, `ocr_id` from `js.partitorOcrVersion`, library `/partitor`, a fixed memory value (2 GiB; the page cannot read free memory, and the value only caps the job count), no console set-up, the setup hint; the question protocol: `ask_handler` sends each question as JSON to `js.partitorAsk`, `event_handler` sends each event to `js.partitorEvent` (`BEFORE_ASK` and `ON_EVENT`: the entry's proof column). |
| `partitor_browser/entry.py` | `run(*args)`: sets `PARTITOR_JOBS=1`, calls `hooks.install(pack)`, runs one command, returns the exit code. |
| `web/worker.js` | The Web Worker: loads Pyodide, PyYAML and `engine.zip`, says ready, then loads numpy, OpenCV, PyMuPDF (with their `.pyc` from `site-pyc.zip`) and the OCR (English) in the background (see "Start-up"); mounts the library at `/partitor` (IDBFS; not `/lib`, which hides the packages of Pyodide); waits for the page's answer (`SharedArrayBuffer` and `Atomics.wait`) to a question as data (`partitorAsk`), or to `input()` without it; passes the engine's events to the page (`partitorEvent`); gives the page's stop byte to Pyodide (`setInterruptBuffer`). |
| `web/ocr-bridge.js` | Loads the WebAssembly Tesseract and gives `partitorOcr(bytes, width, height, digits)`: one line (page segmentation mode 7), digits 0-9 for bar numbers, as `tesseract --psm 7` on Linux. English is loaded at start; another language comes through `opts.loadLang(lang)` (synchronous) on first use. |
| `mkpyc.mjs` | Run by `build-browser.py` in Node: compiles the `.pyc` files of the engine and of the packages with Pyodide (`engine-pyc.zip`, `site-pyc.zip`, `pyc-info.json`). |
| `partitor_browser/page.py` | For the test page: the proof to show (drawn as PNG pages with PyMuPDF, before each question, only when the file changed), an item folder into the library (folder or zip) and out (zip), the command line. |
| `web/onetab.js` | `partitorOneTab`: one tab of the browser runs partitor (the Web Lock `partitor-library`); a second tab waits or takes it (see "Limits"). |
| `web/ask.js` | `askContext`: the paragraph before a question of the engine (the suggestion, the staves), which the page shows with the question. |
| `web/index.html` | The musician page (see "The musician page"): pieces, questions as forms, proof, parts. |
| `web/vendor/` | Third-party files, unchanged (`web/vendor/README.md`): MiniSearch, and the 5 font files of the musician page with their licence texts. |
| `web/dev.html` | The developer test page: two columns, the engine on the left (buttons, output, question, command line) and the proof on the right (see below). |
| `manifest.json` | URL, version, sha256 and licence of each download. |
| `web/kernels.js`, `kernels.wasm` (built from `kernels/`) | The Rust kernels (1.2.0) for the four kernel hooks `morph`, `rotate`, `warp_y` and `clef_screen`. The worker loads them after the packages, only when the browser runs WebAssembly SIMD; without SIMD, or on any error, the hooks give `None` and the old code runs. The output is byte-equal. |
| `build-browser.py` | Assembles `dist/` (see below). |
| `serve.py` | A local test server on 127.0.0.1 with the same headers. |
| `deploy-browser.sh` | Builds `dist/` (of the working tree, or of a tag with `--ref`) and uploads it to Cloudflare Pages (see below). |

The page needs cross-origin isolation for `SharedArrayBuffer`: every answer has the headers
`Cross-Origin-Opener-Policy: same-origin` and `Cross-Origin-Embedder-Policy: require-corp`. The
build writes them to `dist/_headers` (the format of Cloudflare Pages); `serve.py` sends the same.
All files come from the same origin. The site root (`/`) serves `index.html`; `dist/_redirects`
sends `/dev` to `dev.html`. The pages have `Cache-Control: no-cache`, and they load `worker.js`, `ocr-bridge.js`, `build.json`
and `engine.zip` with `?v=<build token>` (a hash of these files, in `build.json`): after an
upload, the browser cannot keep using an old worker with a new page.

## The musician page

The site root. First version, a public beta. The type and the colours of partitor.ca: EB Garamond
for the questions, titles and small-caps headings, Atkinson Hyperlegible for the text and the
controls, JetBrains Mono only for machine text (commands, the Log). The fonts are files beside the
page (`web/vendor/`, SIL OFL 1.1, the same origin), not a font service. Three text sizes (14, 17 and
21 px; the browser zoom makes them larger or smaller), one box look, and one height for the
controls. The colours are the tokens of the website, with two more for the app (`--warn` for
"may make the parts wrong", `--field-line` for the edge of a field). The header holds the name and "Beta" only. **help** at the bottom opens the questions and
answers of the partitor website (`/faq/`, with the help search) in a new tab (the page keeps the
running engine); each question has its own "Help for this screen". The rows of a form (part
names, ambitus, the parts of a system) are one grid: the fields and check boxes start at the
same place, and on a narrow form the label stands above its field. The bottom line: the version, **source** (`SOURCE.txt`), **licences**
(`THIRD-PARTY.txt`) and **help**. The page does not link to the developer test page. The status
line names the piece of the question ("Title: partitor asks") and what finished ("Finished:
building the parts of …"; a new score that goes on to the build after **Yes** to "Build now?" ends
with "Finished: building the parts.", `labelAfter` of `ask.js`). On a narrow screen (one column) the proof comes after the questions,
and the bottom line comes last. **Stop**, **Later** and **Next problem** say in a tooltip what they do.
While the engine works, **Stop** stands at the end of the status line (a question has its own **Stop**).

- **Plain words:** the page names the menu keys in words (**Build the parts**, **Back to your
  pieces**; no letter before them, and no **o**: the problems show already), the clefs by name
  (French violin clef for G1), the places as "page 1, system 1" (not p1.s1), the first questions of
  a new score in full sentences, and the proof by the title of the piece. The engine's own text stays
  in the Log.
- **Your pieces:** one card a piece, newest first: title, composer, status (the id only as a tooltip) (as the item menu
  says it) and the number of part files (large-print copies counted apart); when a build must analyse pages first, a line says how
  many and how long on this computer (`page.item_info` `analyse`, from the times of the analyses
  before). Buttons: **Continue** (the item menu; the page answers
  the library menu with the piece's id, and `q` when the item menu ends), **Build parts**
  (`rebuild <id>`), **Download parts** (a zip of the part PDFs), **Save zip** (the whole piece,
  to keep) and **Show proof**. One main action on the screen (a filled button): on the first card
  (the newest piece) only, **Build parts** when it waits for a build, **Download parts** when it is
  built, else **Continue**. **More** on a card: **Draw the proof again** (`proof <id>`; the proof
  column shows the new proof), **Name the files after the title** (`rename <id>`) and **Delete this
  piece…**. With two pieces or more, **Find a piece** above the cards shows the pieces that have
  every word in their id, folder name, composer, short composer, title, subtitle or parts
  (`page.find_words`, the fields that `list WORDS` matches, `cli_items.item_matches`).
- **New score from a PDF** starts the wizard `new` (the main action only when the list is empty). **Open a saved zip** brings a piece back;
  **Open a folder…** opens an item folder (`webkitdirectory`), also one of a Linux library.
- **Logo on the parts** (a fold under the pieces): **Choose a PNG…** makes a PNG of 1 MiB at most the
  library logo, `/partitor/logo.png` beside `inbox/` and `library/`, where a build finds it
  (`library.library_logo`, as `logo.png` in the library folder on Linux). The page shows it and has
  **Remove the logo**. A file that is not a PNG that PyMuPDF reads is refused with the reason
  (`page.logo_error`). The setting `logo=off` of a piece still leaves it off. **Save zip** holds one
  piece, not the logo: a zip opened in another browser has no logo there. `PARTITOR_LOGO` does not
  exist in a browser.
- **Questions** come as forms from the engine's data: the lines the question is about, the
  question (a long explanation in brackets shows as a short list under it), a field with the default in grey italic (an empty field and **OK** takes it; the page
  says "blank" where the engine says "Enter"), a button for each
  known answer (Yes and No, without the engine's `[y/N]`; the keys of the item menu, the default one
  focused, and filled as the main action when the screen has no other; in the item menu of a piece that
  has no problem that blocks and waits for a build, **Build the parts** is that button in place of
  the default; a yes/no without a default (the two bar questions where the count proves
  nothing, 0.45.0) marks and focuses none, and a note says what the count shows; parts; the inbox PDFs), and **Stop** (the answer `q`), after those buttons.
- **An uncertain system** shows as a form: the system cut from the proof, a list of the parts for
  each staff with the suggestion chosen, **Accept the suggestion** (or **Use these parts**), **Back
  to the system before** (from the second one on), **Join
  with the system below**, **Leave the whole system out** (it asks first) and **Stop for now**.
  The rows are named Top staff, Second staff … Twelfth staff (not "Staff 4", which is the name
  that detect gives a part without a label). Each list has **New part…** (0.48.0): a box opens
  under the rows with the name field, **Add the part** (not the main action) and **Cancel**; the
  page answers `n`, then the name (`parts.new_name`), and the engine asks the same system again
  with the new part in the list, marked "(new part)"; the lists keep what was chosen. A name that
  the engine refuses (a part or a group has it) comes back as a question with the reason. A staff
  whose map names a part that is not in the part list says "was Bass Trombone, not a part now".
  Under the rows of a system with two staves or more: choose the same part for both to print two
  staves as one part.
- **Help for this screen** (a fold under each question): the help entries that the engine names
  for the question (`Question.help`, the same entries as `?` in the terminal; DESIGN.md §12.8), and
  a box that searches the help (`help-search.js` with MiniSearch, the search of partitor.ca;
  `build-browser.py` puts both and `help.json` beside the page). Nothing is sent anywhere. A
  common problem shows its steps for this page (`web`), or its terminal answer, marked so.
- **Problems** (the item menu): the open problems of the piece lead (`data.problems` of `item.menu`,
  DESIGN.md §12.7), one at a time: how bad it is, its text, **Why** and **Check** from `help.json` (by
  the problem's help id; `build-browser.py` puts the file beside the page), and its fixes as buttons,
  **Later** and **Next problem**. Problems of one kind whose fixes all open the same form (for
  example "Staff 2 has no name" for each staff) are one card with a list: one form answers them all,
  and **Later** puts the whole card aside. The problem is framed on the proof. A fix answers the engine's own
  questions: the menu key (for example **b**), then the typed answer (`d 31:3`), then Enter, so the
  terminal and the page give the same parts; a fix without an answer opens that menu. After a fix
  that saved a change (the item menu's `change`, the number of the last saved change, rose),
  **Changed** and **Undo** show: **Undo** answers menu key **z** (the history) and Yes. A fix that
  saved nothing says "No change was saved." The keys of the item menu wait under
  **All commands**; **r** (build) and **back** stay in view.
- **Steps** above the problems: Score, Parts, Systems, Bars, Layout, Build, Check the parts, each
  with its state: ✓, "Bars: 2 open", or "Build: not yet" (`steps` of `item.menu`,
  `checks.job_steps`; the table `checks.STEP_OF` gives each problem kind its step). A step with
  open problems shows the first one in the card below, also one put aside with **Later**; another
  step opens its form (its menu key); **Check the parts** opens the part viewer.
- **partitor wrote:** above the problems, what the last menu command printed after its last
  answer (`said` of `item.menu`): the result of a key that only prints, such as **v** or **f**, or
  the `ERROR:` line of a command that stopped. After a build it waits under **What partitor wrote**.
- **After a build** from the item menu (**r**): "Parts built: N" and **Download parts**, the main
  action (the first fix of a problem is then not filled). That button
  leaves the item menu (Enter, then `q` for the library menu) and makes the zip of the parts.
- **New score:** "Build now?" shows the open problems first (`problems` of `new.build`), with the
  review as partitor prints it in a fold; when a problem must be fixed, **No** is the default. **No**
  opens the item menu of the new piece when the wizard ends, for the edits before the build.
- **Your parts** (after a build, under the problems; open after a build): each part file with its pages and page turns;
  a part that turns while it plays has **Fix page turns** (menu key **f** with the number of the
  part). The form **Page turns of** the part shows the options of the planner (paper, staff size,
  pages, turns while the part plays; the one as built marked): first the default view of `plan`
  (as built, and the best of each paper), and **Show every option** adds the others, as
  `plan --all`; **Use this option** sets it
  (`plan.option`), an option that is not possible shows its note. The fix of the problem "A page
  turn of a part comes while the part plays" opens the same form.
- **See the parts** (in **Your parts**, and the step **Check the parts** when it has no open
  problem): the part viewer, a dialog with one page of one built part at a time, drawn from the
  part PDF with PyMuPDF at the width of the screen. **Part** chooses the part; **Previous page**,
  **Next page** and the arrow keys turn; Escape closes. Marks on the page: the page turn after it
  (red: while the part plays), the rests of several bars, and the cues. A mark says what it is;
  the red one has **Show in the problems**, and **Problems of this part** links each problem of
  the part to its card. The marks come from the build: the engine's event `part_marks`
  (`render.render_part`; sent only when a platform page listens), kept by the pack in `view/` of
  the item folder with the hash of the PDF. A part with no such file (built on Linux, or before the
  marks were kept) is drawn again from its saved systems (`lines/`) when the viewer opens it: `page.rebuild_marks` runs
  the same `render_part` into a scratch folder and keeps the marks for the file. If the item has no saved
  systems, or they give another page count, the page shows no marks and says so. The marks of a part with
  fold-outs are those of its own pages (the sheets and flaps add none). A test checks that the marks of
  a rebuild equal those of the build, also with fold-outs; a real run (La Finetta, built in Chromium, then opened with
  `view/` removed) gave the same marks.
  The item menu waits while the viewer is open: the page asks the worker for a picture through
  the answer buffer, with a NUL first (`worker.js`, `waitAnswer`).
- **All commands** also has **Build some parts…** and **Page turns where the part rests, some
  parts…**: a list of the parts to tick (`r 2 5`, `x 2 5`). **History of changes** lists the
  saved changes, newest first: the newest 20, then **Show all changes**; each has **Take back**
  (`z N`; partitor asks first).
- **Notes before the menu** (`item.menu` data `notes`): above the problems, the page shows what the
  CLI prints before the item menu: that a newer partitor saved the piece (a warning), or that a new
  analysis finds more on it (**Analyse the score again**).
- **Settings** (menu **s**): for all parts or one part, a row a setting (a list for a choice, a
  number field with its range, a text field); **Save settings** sends the changed pairs as `set`
  reads them (`'Chor I:gap=12'`).
- **Delete this piece…** (under **More** on each card, never the main action): the dialog names
  the piece, offers **Save zip first**, and **Delete**. The worker removes the folder and syncs:
  the piece is gone from the browser, also after a reload.
- **Part names, groups and ambitus** show as forms: a name field and **extract** for each part
  (**Save names** answers `1=Canto;3=-`; **Same part as…** joins two parts on two staves, `2+1`,
  and **Keep only staff…** keeps one staff of a part on two or more, `4/last`; the fold **Systems**
  lists every system with **Give the parts of this system again**, `s p7.s1`), the groups with **Delete** and a new group from the part
  boxes (`Low=2,3`), the ambitus of each part with **Set** and the suggested range. **Done** saves
  what is typed and not saved yet (names, a new group, changed ranges), then closes the form; an
  answer the engine refuses keeps the form open with its error. **Save names** and **Make the
  group** say "Names saved." or "Group saved." when the form comes back. A new group with only a name, or
  only ticks, says what is missing. A field of a part in focus frames the first staff of that part
  on the proof (so does the problem "Staff N has no name"). The typed commands stay under **For
  experts: type a partitor command**.
- Forms in place of typed answers (0.50.0):
  - **Lowest note** or **highest note** of a part (`ambitus.check`, 0.63.0): one doubtful side at a
    time. Each note in doubt shows in a picture of its bar, with a ring and the number of its green
    ring on the proof (at most 2 pictures; side by side when the form is 34rem wide or more). **✕ Not a note** strikes a
    sign that is not a note, and the next note takes its place; **Undo** takes a strike back.
    **Use LOW–HIGH** takes the range, **Type a range…** opens a field, **No ambitus** sets `off`.
    The buttons of this form are 44 px or higher (an operator decision of 2026-12-12).
  - **Notes on ledger lines** (`ambitus.unread`, 0.63.0): the notes on ledger lines of the piece are
    not read, so the lowest and highest notes may be wrong. **Type the ranges** opens the ambitus
    form, **Use the ranges as read**, **No ambitus**, or **Later**. In the ambitus form (menu **k**) a list beside each range: by hand, from the notes
    (`auto`), from the notes also for a continuo part (`on`), no ambitus (`off`). A new piece prints
    them; one made by 0.61.0 to 1.0.0-rc.2 does not until **Settings** has `ambitus` = `auto`.
  - The bar form adds **First bar of a movement** (**Pickup**, **Incipit**: `p N`, `i N`), **Number of a
    system** (`f N=B`), **Rehearsal letters** (`m B B`) and **A bar that completes the bar before it**
    (`s N:I`).
  - **Cues of** a part (`cues.cue`): its long rests (**Cue in these bars** fills the bars), its cues with
    **Remove** (`d N`), and a cue to add: the part (or a word), the bars, **fit to the bars**, **no
    clef**, **no name**, another name, the note over the part's first note (`sync`); **More options**:
    the size (`size=`, 0.3 to 1), the bar whose left barline meets the part's (`anchor=`), and, without
    fit, the note over the part's first note when the cue moves as it is (`align=`). The page refuses
    what the parser refuses (`cues.parse_cue_line`), in its words. **Also for these
    parts** gives the same cue to each part ticked, then the form of the first part comes back.
  - Groups: **Change** puts the name and the parts of a group in the fields; a group of the same
    name replaces it. **Try as a group** (0.60.0) leaves the form without a save and sends
    `f --group NAME=PARTS`: the item menu then shows a box **Trial** with the page-turn options of
    that group, read only (as `plan --group`), **Show every option**, **Keep this group** (makes
    the group: menu `g`, then `NAME=PARTS`) and **Close**.
  - The questions about one place frame it on the proof: a barline to add (`at`), a bar that
    completes the bar before it (`at`), a short first bar (`at`, 0.51.1: in plain words, with the
    buttons **Pickup**, **Incipit**, **Neither**), the system whose printed numbers may be kept (`view`), the
    systems above a title (`views`).
  - **Pages of** a part (menu **m**, `pages.move`): a line for each page with its turn; **Move the last
    systems to the next page** (a page and a number), **Bring the first systems of the next page up**
    (`PAGE=-N`: a page that has a next page, at most the systems of that page less one; the engine
    says when there is no room), **Clear the manual page breaks** (`clear`).
  - Plain words for the title and composer questions of menu **t**, the rename of the files, and
    the short name; a question whose choices are its only answers (paper, pickup) shows no text box.
    **Short names** (menu **h**): a field a part with **Set**, and **By the rule** for a name set by hand.
  - Part names: the fold **Systems** lists the joined systems with **Take back the join** (`unjoin
    p5:4`; partitor asks, then analyses again).
  - The pages of a new score: **Find the pieces of this PDF** (`pieces`), then a button a piece
    ("Pages 1-9: Magnificat").
- **Bar numbers** (item menu, **b**) shows forms (**Validate the barlines** while a barline is doubtful,
  else **Bar numbers**), not letter commands: a button for
  each barline that may be false (the orange "?" on the proof). It frames the barline and asks (**No, remove it**,
  **Yes, it is real**, **Later**), then goes to the next. **Confirmed barlines** has **Ask again**. Then lists to combine two bars or split one, a button
  to keep the printed numbers, the changes not saved with **Undo** (the latest of each system),
  **Save changes**, **Show changes on the proof** and **Discard changes** (it asks first). Bars keep the numbers of the proof on the
  screen until it is drawn again. The letter commands are under **For experts: the bar commands as text**.
- **On the proof**, in the bar menu: tap a barline to remove it (an orange one asks as above), or tap inside a bar to split it at
  that place. The page names the bars and asks before it answers. On a wide screen this question
  (and the question about a doubtful barline) stands over the proof column; the offer to continue
  after a reload stays in the middle. The question about a doubtful
  barline frames it on the proof, and the question about a system frames the system. The proof
  column keeps the framed place in view while the pages of a proof drawn just before still load,
  and scrolls to it again after a resize (a phone that turns; 0.51.1).
- **Progress:** a spinner with the seconds, and during the analysis "Analysing page n of N" with a
  bar that shows half of the page that runs ("Page n of N: from the saved analysis" when the page comes from the page cache), then "Writing the
  parts" during a build. The proof column shows the score, then the proof of the piece the engine works on.
- **An error or a stop** (a browser too old, a page without the isolation headers, "Something went
  wrong", "Stopped") has a red rule beside the status line; the next work removes it.
- **Log** (closed; it opens when a command fails) holds what partitor writes, as a terminal shows
  it. **Save the Log** downloads it as a text file, to send with a problem report; nothing is
  uploaded. The browser keeps no run logs (`partitor log` of Linux).
- **Leaving the page** during a command asks first (Safari on an iPhone or iPad does not show this
  question).
- **Resume after a reload.** IndexedDB gets the library only when a command ends: during a question the
  worker waits, and IndexedDB writes are asynchronous. So the worker keeps a journal of the command
  (`web/journal.js`) in the origin private file system, whose sync access handle writes at once: before each
  question and each analysed page, the files that changed and a list of all paths. After a reload the worker
  puts back the last complete point and the page asks **Continue where you stopped?** (**Continue**,
  **Not now**). **Continue** runs a command again with the answers given to it (stored in `localStorage`);
  they stop at the first question that differs. For a new score it opens the piece: its analysed pages are
  in the page cache, and the engine gives the answers of the unfinished new score again
  from `journal.jsonl` of the item (DESIGN.md §12.11): the next question is asked. A browser without sync access handles keeps
  no journal; it still offers to run the command again.

### What the page shows for each question

This table is the view by question. The view by function, each command, option, menu key, answer,
setting and environment variable of the CLI with its path on the page or the reason why there is
none, is `docs/CLI-WEB-PARITY.md`; `platforms/browser/tests/test_cli_web_parity.py` keeps it complete.

Every question of the engine, what the page shows for it and the answers that the page can send
(the Forms of `lib/partitor/answers.py` with web `form` or `button`; the other Forms are sent by the
typed text of the expert folds, or the page does not need them, and the list says why). *The page
shows*: `form` (page controls in plain words), `buttons`, `yes/no`, `text` (a text box), `auto` (the
page answers it itself). *Exercised in a browser run*: the score and the run that reached it, or
`not yet`. A form that no run has reached is not marked good (lesson of the 0.48.0 spec: the system
form was rated good on a score where no system had more staves than the reference).
`platforms/browser/tests/test_browser_parity.py` checks the table against the engine and the page.

| Question key | What it asks | The page shows | Answers the page can send | Exercised in a browser run |
|---|---|---|---|---|
| `new.pdf` | which PDF of the inbox | auto (the file picker gives the PDF) | — | Magnificat, 0.48.0 (the file picker) |
| `new.pages` | the pages of the score | text (plain words: `QWORDS`; buttons: `piecesButtons`) | `all`, `pieces`, `range`, `pages` | Magnificat, 0.48.0 (Enter); 0.50.0 (Find the pieces of this PDF, then the piece button) |
| `new.title` | the title | text (plain words) | `text` | Magnificat, 0.48.0 (Enter) |
| `new.composer` | the composer, full name | text (plain words) | `text` | Magnificat, 0.48.0 (Enter) |
| `new.composer_short` | the composer, short form | text (plain words) | `text` | Magnificat, 0.48.0 (Enter) |
| `parts.names` | the names of the parts | form (`namesForm`: names, Same part as, Keep only staff, Systems, Joined systems, Split systems) | `no-extract`, `extract`, `rename`, `join`, `keep-staff`, `unjoin`, `split`, `unsplit`, `ask-system` | Magnificat, 0.48.0 (rename, the fold `5+4`, Done); 0.49.0 (`s p7.s2`); 0.50.0 (Take back the join); 1.1.0 (Split this system…, Take back the split; not yet in a browser run) |
| `parts.redetect` | another number of names: analyse again? | yes/no | `yes`, `no` | Riccio, Canzon La Finetta, 0.51.0 (two names typed for 4 parts: the question, then No) |
| `parts.drop_above` | leave out the systems above a title? | yes/no (the systems framed: `views`) | `yes`, `no` | Riccio, Canzon La Finetta, 0.51.0 (the two systems framed; Yes) |
| `parts.staff_numbers` | the part of each staff of a system | form (`systemForm`) | `numbers`, `new-part`, `back`, `join-below`, `drop-system` | Magnificat, 0.48.0 (numbers, new part, suggestion) |
| `parts.new_name` | the name of a new part | form (`systemForm`: the box under the rows; a refused name comes back as text) | `name` | Magnificat, 0.48.0 (Add the part) |
| `ambitus.check` | one doubtful side (lowest or highest note) of a part | form (`ambitusCheckForm`: a picture of the bar of each note in doubt, numbered as the green rings of the proof) | `strike`, `unstrike`, `off`, `range` | Magnificat, 0.48.0 (Enter); 0.50.0 (the form for Orgel); 0.63.0 (the pictures: ✕ Not a note, Undo, Use, Type a range…, No ambitus): not yet |
| `ambitus.unread` | the notes on ledger lines of the piece are not read | form (`ambitusUnreadForm`: Type the ranges, Use the ranges as read, No ambitus, Later) | `keep`, `off`, `type` | not yet |
| `bars.pickup` | a short first bar: pickup, incipit or neither | buttons (no text box: the choices are the answers; the bar framed: `at`) | `incipit`, `neither`, `pickup` | Riccio, Canzon La Rubina, 0.51.0 (i: incipit) |
| `bars.split` | a bar after a repeat completes the bar before it? (bar 1 of a system: completes the last bar of the system before, 0.61.1) | yes/no (the bar framed: `at`) | `yes`, `no` | Schein, Maria, gegrüßet seist du, 0.51.0 (the bar framed; Yes) |
| `bars.remove_barline` | remove a doubtful barline? | yes/no | `yes`, `no` | Schein, Maria, gegrüßet seist du, 0.51.0 (the barline framed; No once, then Yes 4 times) |
| `bars.add_barline` | add a barline that the printed numbers ask for? | yes/no (the place framed: `at`) | `yes`, `no` | not yet |
| `bars.keep_printed` | keep the printed numbers? | yes/no (the system framed: `view`) | `yes`, `no` | Schein, Maria, gegrüßet seist du, 0.51.0 (after a No to the remove: the system framed; Yes) |
| `new.build` | build the parts now? | yes/no | `yes`, `no` | Magnificat, 0.49.0 (Yes) |
| `library.menu` | the library: which piece | auto (the cards of Your pieces) | `open` | Magnificat, 0.48.0 (Continue: open) |
| `item.menu` | the item menu | buttons (the problems, the steps, All commands, History of changes, Build some parts) | `key-t`, `key-p`, `key-b`, `key-g`, `key-k`, `key-h`, `key-s`, `key-a`, `key-v`, `take-back-n`, `key-z`, `with-parts`, `plan-group`, `plan-table`, `key-l`, `key-e`, `key-c`, `key-u`, `key-m`, `key-r`, `key-x`, `key-f` | Magnificat, 0.48.0 (fix, step, Build, `a`); 0.49.0 (`f Orgel`, `with-parts`, `z 21`, `s`) |
| `meta.` | title, subtitle, composer (menu t) | text (plain words: `QWORDS`) | `text` | Magnificat, 0.50.0 (menu t: plain words for title, subtitle, composer) |
| `meta.composer_short` | the short composer (menu t) | text (plain words: `QWORDS`) | `text` | Magnificat, 0.50.0 (menu t: plain words) |
| `item.rename` | rename the folder after the title? | yes/no (plain words: `QWORDS`) | `yes`, `no` | Riccio, Canzon La Finetta, 0.51.0 (menu t, a new title; Yes) |
| `bars.menu` | the bar menu | form (`barForms`, `barNumberForms`) | `delete-barline`, `add-barline`, `undo`, `real`, `keep-printed`, `pickup`, `incipit`, `completes`, `first-bar`, `letters`, `tempo`, `draw`, `leave` | Magnificat, 0.48.0 (a tap on a doubtful barline: real; Done); 0.50.0 (Pickup on and off, Set the number, Set the letters, Discard changes; the section of the bars after a repeat sign does not show, as the score has none); `tempo`: not yet |
| `groups.change` | make, change or delete a group | form (`groupsForm`: Change fills the fields) | `delete`, `make` | Magnificat, 0.50.0 (Change, then Delete) |
| `ambitus.part` | the ambitus menu: which part | form (`ambitusForm`: a range field and a list by hand / from the notes / none) | `part` | Magnificat, 0.50.0 (menu k, the list beside each range) |
| `ambitus.value` | the ambitus of one part | auto (the ambitus form and the clef fix answer it) | `clef`, `auto`, `off`, `on`, `range` | Magnificat, 0.50.0 (Canto: off, then auto gives D4-B5) |
| `short.part` | short names: which part | form (`shortForm`: a field a part) | `part` | Magnificat, 0.50.0 (Canto: own short name, then By the rule) |
| `short.value` | the short name of a part | auto (the short-name form answers it; plain words: `QWORDS`) | `text` | Magnificat, 0.50.0 (Cto.) |
| `part.pick` | which part | buttons | `part` | Magnificat, 0.50.0 (menu l) |
| `plan.option` | a page-turn option of one part (menu `f PART`) | form (`planForm`) | `number` | Magnificat, 0.49.0 (Orgel, option 12) |
| `layout.paper` | the paper | buttons (no text box: the choices are the answers) | `paper` | Magnificat, 0.50.0 (buttons only, no text box) |
| `layout.pages` | the number of pages | text | `auto`, `pages` | Magnificat, 0.50.0 (menu l) |
| `item.set` | a setting as key=value | form (`settingsForm`) | `part-pairs`, `pairs` | Magnificat, 0.49.0 (Save settings) |
| `pages.move` | move the last systems of a page | form (`pagesForm`) | `clear`, `move` | Magnificat, 0.50.0 (Pages of Orgel: move, then Clear the manual page breaks) |
| `cues.part` | cues: which part | buttons (and the cue form: Also for these parts) | `part` | Magnificat, 0.50.0 (Chor I, Chor II) |
| `cues.cue` | a cue, or remove one | form (`cuesForm`) | `remove`, `word-cue`, `cue` | Magnificat, 0.50.0 (Add the cue with Also for these parts, Remove) |
| `analyse.again` | analyse again? | yes/no | `yes`, `no` | Magnificat, 0.48.0 (Yes); 0.50.0 (after Take back the join) |
| `history.back` | take the change back? | yes/no (also the Undo after a fix) | `yes`, `no` | Magnificat, 0.49.0 (`yes`, change 21) |

## Use the test page

`/dev` (or `/dev.html`).

The left column works like a terminal: one row of buttons at the top, then the engine output,
the question (a blue box) directly under it, and the command line at the bottom. The output
keeps its newest lines in view (scroll up in it to read older lines). The right column shows
the proof. "Help" on the page repeats this in short.

While the engine works, a spinner turns beside the status line, with the seconds since the
start. It stops when a question waits for an answer. The text is large and dark on white, for
reading at a distance; **A−** and **A+** (top row) change the size of the engine output and the
question (12 to 28 px). The browser keeps the size for the next visit.

The engine sends each question as data (the question protocol, `docs/DESIGN.md` §12.6). During
the analysis, a bar shows the page (for example "page 4 of 12"). A question with known answers
(yes or no, the parts, the PDFs of the inbox, the paper) has a button for each; the default has a
blue frame. A small line under the question names its key, its kind and its item, for
developers. When the item menu opens an item, the proof column shows that item.

- **New from PDF…**: choose a score PDF. It goes to the inbox, and the wizard `new` starts.
  Answer each question in the blue box. The box shows the question with the lines just before
  it (for example the staves and the suggestion); while the question waits, the output above
  leaves those lines out, so no line shows twice (with nothing left, the output box hides until
  the answer). Enter with an empty field takes the default in
  brackets, `q` stops. The right column shows the score until the analysis has drawn the proof,
  then the proof.
- **Command line** (bottom): any partitor command, as in a terminal: `menu` (the item menu: edit
  names, bar numbers, page turns, then build), `rebuild 2026-12-0001` (build the parts of an
  item; `build` is the command without the library and takes a PDF), `show 0001`, `--help`.
  **List** runs `list`. A command that names an item shows its proof. The proof changes in the
  column when the engine draws it again (for example `v` in the bar numbers menu), before the
  next question.
- **Item list, Show proof, Save zip**: choose an item. "Show proof" puts its proof in the column.
  "Save zip" downloads the whole item folder (score, `<id>-score.yaml`, proof, `parts/`; not
  `cache/` and, since 0.58.0, not the list of changes `<id>-history.jsonl`): this is
  the copy to keep, because the browser can clear its storage. Click a proof page to open the
  proof PDF.
- **Open folder… / Open zip…**: an item folder, or the zip that "Save zip" made. The item comes
  into the library of this browser. If the library has an item with the same id, the page asks
  before it replaces it. This also takes an item folder of a Linux library (copy it to this
  computer first): the browser cannot open a network share. An item that a newer partitor saved
  gives the engine's warning in the output ("record: … was saved by partitor …"); the piece
  opens, and the settings this version does not know stay in the file (`docs/SCORE-YAML.md`).

The work cycle, then: new item, answers, build, save the zip. Later: open the zip, change
(`menu`), build, save the zip again. The part PDFs are in `parts/` of the zip.

## Build and test on this computer

Needs Python 3.12 or later (standard library only) and network access for the first build.

```
python3 platforms/browser/build-browser.py            # downloads into ~/.cache/partitor-browser
python3 platforms/browser/serve.py                    # http://127.0.0.1:8765/ (dev page: /dev.html)
```

`build-browser.py` fetches each file of `manifest.json` once into the cache (`--cache DIR`),
checks its sha256 and stops on a mismatch, then writes `platforms/browser/dist/` (not in git):
the downloads, `engine.zip` (`lib/`, `share/` and `partitor_browser/` of the working tree, with
`VERSION`, `LICENSE` and `NOTICE`, and the `.pyc` files of these), `site-pyc.zip` (the `.pyc` files of the packages), the files of `web/` and of `web/vendor/` (MiniSearch, the fonts of the
page and their licence texts), `_headers`, `_redirects`, `build.json`, `SOURCE.txt`
(the commit) and `THIRD-PARTY.txt` (the licences). Run it again after a change of the engine. The `.pyc` files are compiled by Pyodide in Node
(`mkpyc.mjs`; Node 20 or later on PATH; `--no-pyc` builds without them and without Node: `engine.zip` then holds sources only and `build.json` has no
`python`). `build.json` records the Python version and cache tag of the files.

`kernels.wasm` is built from `kernels/` (Rust, `cargo build --release --target wasm32-unknown-unknown` with `-C target-feature=+simd128`; `rust-toolchain.toml` pins the toolchain and the target; `cargo` must be on PATH, or in `~/.cargo/bin`). `--no-kernels` builds without it and without Rust: `build.json` then has `"kernels": false`, and the page runs the old code. The build is deterministic (same bytes twice). `kernels.js` (a file of `web/`) loads and tests it. The page address `?kernels=0` turns the kernels off, for timing.

Tests: `venv/bin/python -m unittest -v tests/test_packs.py`. The Node test needs `dist/` and
`node` (tested with Node 20).

## Test site on Cloudflare Pages

For a live test by the maintainer, at <https://test.partitor.ca/> (project `partitor-test`). The site is the
same static `dist/`: Cloudflare only sends the files, and the engine still runs in the browser. Put the site
behind Cloudflare Access **before** the first upload, so that only you can open it. The public site
(`partitor-app`, <https://app.partitor.ca/>) is open: see "Public project".

`deploy-browser.sh` needs Node 22.12 or later (Wrangler 4; for example `nvm use 22`) and these
settings, in the environment or in `.local/browser-deploy.env` (git-ignored, mode 0600):

```
CLOUDFLARE_API_TOKEN=...      # an API token with the permission Account > Cloudflare Pages > Edit
CLOUDFLARE_ACCOUNT_ID=...
CF_BROWSER_PROJECT=partitor-test
```

The script reads the file and does not run it, and it never prints the values. It refuses a working
tree with local changes (`--allow-dirty` overrides), so that `SOURCE.txt` names the commit that runs.
`--ref TAG` builds an annotated tag in a temporary git worktree instead (the working tree is not
used, and the worktree is removed after). `--dry-run` checks the settings and shows the commands
only. Wrangler comes from the lock file `deploy/package-lock.json`
(Wrangler and every package below it, with their hashes): at the first deploy the script runs `npm ci`
once into `~/.cache/partitor-deploy/wrangler-<hash of the lock>` (`PARTITOR_DEPLOY_CACHE` moves it) and
checks the version. `WRANGLER` (the path of a Wrangler program) overrides it. To update Wrangler: change
the version in `deploy/package.json` and in the script, run `npm install --package-lock-only` in
`deploy/`, put the `spdx` line back at the top of the lock file (npm drops it), and read the change of the
lock file before you commit it.

One-time set-up:

1. Make the Pages project (Direct Upload), from a folder outside the repository:
   `~/.cache/partitor-deploy/wrangler-*/node_modules/.bin/wrangler pages project create partitor-test --production-branch main --force`
   (after one `--dry-run`-free deploy, or `npm ci` in a copy of `deploy/`).
   Wrangler 4.166 tries to make a new project as a Workers project, and that fails for a folder
   without `package.json`; `--force` makes a Pages project, as for the website. Give `--force` only
   here: later commands find the Pages project. If the name is taken on `pages.dev`, Cloudflare
   adds a suffix to the address; Wrangler shows it.
2. Optional: a custom domain (the test site uses `test.partitor.ca`). Add it before Access covers
   it: Cloudflare cannot add a domain that an Access policy already covers. In the project:
   Custom domains > Set up a custom domain. If the dashboard does not add the DNS record, add it
   in the zone: CNAME, name `test`, target `<project>.pages.dev`, proxied. Choose the final address
   early: the browser keeps the library per address, so a new address starts with an empty library.
3. Turn on Access for the previews: in the project, Settings > General > Preview access >
   Restrict previews. This makes a self-hosted Access application "<project> - Cloudflare Pages"
   with the hostname `*.<project>.pages.dev` and a policy "Cloudflare Pages Preview URLs". Access
   needs a Zero Trust plan on the account; the Free plan is enough. Each upload gets its own
   address `<hash>.<project>.pages.dev`, and this hostname covers it.
4. Cover the other addresses in the same application: Zero Trust > Access controls >
   Applications > the application > Edit > Add public hostname. Add `<project>.pages.dev` (empty
   subdomain) and the custom domain (subdomain `test`, domain `partitor.ca`). Without these, the
   production address and the custom domain are public. Check the policy: Cloudflare fills its
   Include rule with the e-mail addresses of the account members; keep only the people who may
   test. Check from any computer: `curl -sI https://<address>/` must give 302 to
   `<team>.cloudflareaccess.com`, for each address.
5. Push the commit to GitHub, so that the link in `SOURCE.txt` works.

Each upload:

```
platforms/browser/deploy-browser.sh --dry-run
platforms/browser/deploy-browser.sh
```

Check: open each address (`<project>.pages.dev`, and the custom domain) in a private window.
Access must ask for a log-in. After the log-in,
the site root must say "Ready" (and `/dev`: "Ready"), not that it needs the COOP and COEP headers. The
first visit downloads about 52 MiB. If the Access session ends while the page is open, the next
file the page loads fails: reload the page and log in again. The library is in the storage of this
address in this browser: another browser, or a new address, starts empty.

## Public project

Two Pages projects (plan B5): `partitor-test` takes any commit, behind Access; the public project
takes only a tag that passed CI. Its name is `partitor-app`, or `CF_BROWSER_PUBLIC` in the environment or
the env file. It serves <https://app.partitor.ca/>, open to everyone, without Cloudflare Access
(maintainer's decision, 2026-12-04).

One-time set-up: make the project as in step 1 above (`... pages project create partitor-app
--production-branch main --force`), deploy a tag (below), then add the custom domain `app`.
Access works by hostname, not by project: no Access application may name `app.partitor.ca` or
`partitor-app.pages.dev`. Check: `curl -sI https://app.partitor.ca/` must give 200. For that project the script needs `--ref TAG`, and `gh` must find a
CI run of the tag's commit whose required jobs all passed (a "best effort" job, macOS, is not required). It
needs no GitHub release. Without `--ref`, or without a
passed run, it stops before the build. In the beta, a tag goes to both projects at the same time
(`docs/RELEASING.md`, "Browser build").

```
platforms/browser/deploy-browser.sh --ref 0.23.0                     # test project, a tag
CF_BROWSER_PROJECT=partitor-app platforms/browser/deploy-browser.sh --ref 0.23.0  # public
```

Lock down, if a problem shows: Zero Trust > Access controls > Applications > the `partitor-test`
application > add the public hostnames `app.partitor.ca` and `partitor-app.pages.dev` > Save. Its
policy (the maintainer only) applies at once. To take the site off instead: Pages > `partitor-app` >
Custom domains > remove `app.partitor.ca`.

Roll back: Cloudflare Pages > the project > Deployments > an older deployment > Rollback. The site
shows its version (`build.json` and `SOURCE.txt` name the commit, AGPL section 13; the page footer links `SOURCE.txt`).

## Downloads and licences

| Download | Version | Licence | From |
|---|---|---|---|
| pyodide (core files) | 0.29.5 | MPL-2.0 (Python standard library: PSF-2.0) | npm registry |
| numpy | 2.2.5 | BSD-3-Clause | Pyodide 0.29.5 distribution (cdn.jsdelivr.net/pyodide) |
| opencv-python | 4.11.0.86 | Apache-2.0 | Pyodide 0.29.5 distribution |
| pyyaml | 6.0.2 | MIT | Pyodide 0.29.5 distribution |
| pymupdf | 1.28.2 | AGPL-3.0-or-later (or the Artifex commercial licence) | PyPI (`pyemscripten_2025_0_wasm32` wheel) |
| tesseract.js-core | 6.1.2 (Tesseract 5.1.0, SIMD build) | Apache-2.0 | npm registry |
| tessdata_fast eng | 4.1.0 | Apache-2.0 | github.com/tesseract-ocr/tessdata_fast |
| tessdata_fast deu | 4.1.0 | Apache-2.0 | github.com/tesseract-ocr/tessdata_fast |
| tessdata_fast lat | 4.1.0 | Apache-2.0 | github.com/tesseract-ocr/tessdata_fast |
| tessdata_fast ita | 4.1.0 | Apache-2.0 | github.com/tesseract-ocr/tessdata_fast |
| tessdata_fast fra | 4.1.0 | Apache-2.0 | github.com/tesseract-ocr/tessdata_fast |

The hashes are in `manifest.json`. The npm tarballs match the registry's sha512; the three Pyodide
wheels match `pyodide-lock.json` of the npm package; the PyMuPDF wheel matches PyPI.
The five `*.traineddata` files (eng, deu, lat, ita, fra; 1.1 to 4.1 MiB, each far under the 25 MiB a file of Cloudflare Pages) are the files of tag 4.1.0 of tessdata_fast: each sha256 equals Ubuntu's
`/usr/share/tesseract-ocr/5/tessdata/<lang>.traineddata` (packages tesseract-ocr-eng, -deu, -lat, -ita, -fra, source
tessdata_fast), so the browser reads with the same language data as Linux. The worker reads `eng.traineddata` at start and the other four on first use (since 1.1.3; it fetches
them at low priority after "ocr ready", only to warm the HTTP cache). A language whose file cannot be read stops that read with
`tesseract: no data for ...` (the engine then warns, as on Linux with missing data). A piece reads other languages
when its `ocr_languages` says so (`web/ocr-bridge.js`: one Tesseract per language set, loaded on first use). Tesseract itself is
another build than the Ubuntu program, so a word can read differently there (as for English). The `tessdata` (best)
file of the same tag is another file.

The Pyodide packages are not on the npm registry or PyPI; the build takes them from the Pyodide
distribution, which Pyodide itself loads them from.

## Source (AGPL)

partitor is AGPL-3.0-or-later. A site that serves `dist/` gives its users the program, so it must
offer the corresponding source: `dist/SOURCE.txt` names the repository and the commit, and
`engine.zip` holds the engine source as it runs. PyMuPDF is AGPL too. Keep `LICENSE`, `NOTICE`,
`SOURCE.txt` and `THIRD-PARTY.txt` in `dist/`. `THIRD-PARTY.txt` also lists the fonts of the page
(EB Garamond, Atkinson Hyperlegible, JetBrains Mono; SIL OFL 1.1), and their licence texts are
the `LICENSE-*.txt` files beside them.

## Later

Not in this phase: one set of library versions for Linux and the browser, more than one
processor core for a job (WebAssembly cannot fork; after 0.45.5 a job is still about 2.4 times
slower than native on one core), and tests on Windows (Edge, Chrome, Firefox) and the Mac (Safari,
Chrome).
