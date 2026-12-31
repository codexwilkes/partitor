<!-- SPDX-License-Identifier: AGPL-3.0-or-later -->
<!-- Copyright (C) 2026 Nathan Wilkes -->
# Browser internals

For developers. How the browser version works, its limits with the measurements behind them, and the
developer test page. The short guide is `platforms/browser/README.md`; the musician page is in
`docs/BROWSER-PAGE.md`; deploying is in `docs/BROWSER-DEPLOY.md`. The design rules are in
`docs/DESIGN.md` §12.6.

## How it works

One job, no fork (`docs/DESIGN.md` §12.6); on a large computer a second worker helps with the pages ("Two workers"). The browser runs the same `lib/partitor/` as Linux,
from `engine.zip`. This pack only sets the hooks and makes the page. Linux is primary: a core
change for the browser keeps the Linux output equal, and core code does not assume a 64-bit
native integer (WebAssembly has 32 bits).

| File | Job |
|---|---|
| `partitor_browser/pack.py` | The hooks: OCR through `js.partitorOcr`, `ocr_id` from `js.partitorOcrVersion`, library `/partitor`, a fixed memory value (2 GiB; the page cannot read free memory, and the value only caps the job count), no console set-up, the setup hint; the question protocol: `ask_handler` sends each question as JSON to `js.partitorAsk`, `event_handler` sends each event to `js.partitorEvent` (`BEFORE_ASK` and `ON_EVENT`: the entry's proof column). |
| `partitor_browser/entry.py` | `run(*args)`: sets `PARTITOR_JOBS=1`, calls `hooks.install(pack)`, runs one command, returns the exit code. `warm()`: one step of the warm-up (see "Start-up"). |
| `partitor_browser/ahead.py` | The work ahead while the page question of `new` waits: the other score pictures, then the page analysis (see "Work while the page question waits"). |
| `partitor_browser/pool.py`, `partitor_browser/helper.py`, `web/pool.js` | Two workers for the pages of one score: the side of the main worker, the side of the helper, and their shared memory (see "Two workers"). |
| `web/worker.js` | The Web Worker: loads Pyodide, PyYAML and `engine.zip`, says ready, then loads numpy, OpenCV, PyMuPDF (with their `.pyc` from `site-pyc.zip`) and the OCR (English) in the background (see "Start-up"); mounts the library at `/partitor` (IDBFS; not `/lib`, which hides the packages of Pyodide); waits for the page's answer (`SharedArrayBuffer` and `Atomics.wait`) to a question as data (`partitorAsk`), or to `input()` without it; passes the engine's events to the page (`partitorEvent`); gives the page's stop byte to Pyodide (`setInterruptBuffer`). |
| `web/ocr-bridge.js` | Loads the WebAssembly Tesseract and gives `partitorOcr(bytes, width, height, digits)`: one line (page segmentation mode 7), digits 0-9 for bar numbers, as `tesseract --psm 7` on Linux. English is loaded at start; another language comes through `opts.loadLang(lang)` (synchronous) on first use. |
| `mkpyc.mjs` | Run by `build-browser.py` in Node: compiles the `.pyc` files of the engine and of the packages with Pyodide (`engine-pyc.zip`, `site-pyc.zip`, `pyc-info.json`). |
| `partitor_browser/page.py` | For the test page: the proof to show (drawn as PNG pages with PyMuPDF, before each question, only when the file changed), an item folder into the library (folder or zip) and out (zip), the command line. |
| `web/onetab.js` | `partitorOneTab`: one tab of the browser runs partitor (the Web Lock `partitor-library`); a second tab waits or takes it (see "Limits"). |
| `web/ask.js` | `askContext`: the paragraph before a question of the engine (the suggestion, the staves), which the page shows with the question. |
| `web/forms.js` | The answers of the forms of the musician page: what a form holds goes in, the answers for the engine (or the words why it cannot be sent) come out; and which answer waits for which question. No function reads the page. |
| `tests/page-dom.mjs`, `tests/test_browser_forms.py` | The real musician page in Node on a small DOM, answered against the real menus of the engine: a test types and clicks, and checks the saved piece. No browser. |
| `web/index.html` | The musician page (see "The musician page"): pieces, questions as forms, proof, parts. |
| `web/vendor/` | Third-party files, unchanged (`web/vendor/README.md`): MiniSearch, and the 5 font files of the musician page with their licence texts. |
| `web/dev.html` | The developer test page: two columns, the engine on the left (buttons, output, question, command line) and the proof on the right (see below). |
| `manifest.json` | URL, version, sha256 and licence of each download. |
| `web/kernels.js`, `kernels.wasm` (built from `kernels/`) | The Rust kernels (1.2.0; `dewarp` and `components` 1.3.0; `binarize` and `divide` 1.5.0) for the eight kernel hooks `morph`, `rotate`, `warp_y`, `dewarp`, `components`, `binarize`, `divide` and `clef_screen`. The pack passes the numpy arrays to `kernels.js` as they are (it reads them through `getBuffer`). The worker loads them after the packages, only when the browser runs WebAssembly SIMD; without SIMD, or on any error, the hooks give `None` and the old code runs. The output is byte-equal. |
| `build-browser.py` | Assembles `dist/` (see below). |
| `serve.py` | A local test server on 127.0.0.1 with the same headers. |
| `deploy-browser.sh` | Builds `dist/` (of the working tree, or of a tag with `--ref`) and uploads it to Cloudflare Pages (see below). |

The page needs cross-origin isolation for `SharedArrayBuffer`: every answer has the headers
`Cross-Origin-Opener-Policy: same-origin` and `Cross-Origin-Embedder-Policy: require-corp`. The
build writes them to `dist/_headers` (the format of Cloudflare Pages); `serve.py` sends the same.
All files come from the same origin. The site root (`/`) serves `index.html`; `dist/_redirects`
sends `/dev` to `dev.html`. The pages have `Cache-Control: no-cache`, and they load `worker.js`, `ocr-bridge.js`, `build.json`
and `engine.zip` with `?v=<build token>` (a hash of these files, in `build.json`): after an
upload, the browser cannot keep using an old worker with a new page. For a moment after an upload the host can still give files of
two builds under the new address. So the worker compares the token of its address (from the page), its own token, the token of `build.json`, and
the sha256 of `engine.zip` (`build.json`: `engine`) before it unpacks the engine. When they differ it sends `{mixed: true}`, and the
musician page loads again after 3 s, three times at most (counted in `sessionStorage`), then it asks for a reload. Checked in
Chromium with another `engine.zip` beside the page.


## Limits in detail

- **One core for a page.** The analysis of a page uses one processor core, so its time depends on the speed of one core. The figures
  here are with one worker, if they do not say two ("Two workers" is below). OpenCV in Pyodide has
  no SIMD and runs one thread. Since 0.45.5 the line openings use numpy with the same pixels. Since 1.2.0 partitor's own kernels
  (`kernels.wasm`, SIMD) do the heaviest steps (`docs/DESIGN.md` §12.6). Wall time of `detect` in Node on a laptop with an Intel
  i7-10610U, Pyodide 0.29.5, one core, runs alternated, equal output in all:

  | Input | 1.1.2 | 1.1.3 | 1.2.0, kernels off | 1.2.0, kernels on | Native Linux, one job |
  |---|---|---|---|---|---|
  | 3-page scan | 101 to 109 s | 100 to 106 s | 92 to 102 s | 50 to 77 s | 35 to 39 s (1.1.2), 34 s (1.2.0) |
  | 12-page scan | 535 s | not measured | not measured | 204 to 287 s | 255 to 276 s (1.2.1, 2 runs) |

  Later versions on the same laptop (Node, kernels on, equal output): a 2-page scan 55 s with 1.2.5 and 39 s with 1.3.0;
  the 12-page scan 290 s with 1.2.5 and 178 s with 1.3.0 (one run each); native Linux, one job, about 37 s and 35 s for
  the 2-page scan. The laptop figures show the gain of each version; they are not public figures (other load on the laptop
  spreads them). Figures in public text come from one partitor version, measured on a server with `tools/bench-detect.sh`
  (native) and `tools/bench-web.sh` (the web engine, `--workers 2` for two workers; `tools/bench-web-bundle.sh` packs it for a server), with the same scan.

  The 12-page scan on a server (Intel i3-N300, 8 cores), load below 1.5 at the start. The web engine is 1.8.0 and native is 1.8.1;
  the two versions have the same program (1.8.1 changed documents only):

  | Run | Times | Median |
  |---|---|---|
  | Web engine, one worker, Node 20.20.2, kernels on, `detect` | 68.1 to 70.4 s | 70.3 s |
  | The same, whole process (with 2.8 to 3.1 s start-up: Pyodide, packages, OCR) | 70.9 to 73.5 s | |
  | Web engine, two workers, `detect` (the helper is loaded before) | 45.8 to 46.8 s | 45.8 s |
  | The same, whole process (with 6.0 to 6.1 s start-up of both workers) | 51.9 to 52.8 s | |
  | Native Linux, 1 job | 41.9 to 43.9 s | 43.9 s |
  | Native Linux, 1 job, Rust kernels | 38.1 to 39.8 s | 39.8 s |
  | Native Linux, 4 jobs (the usual setting of the server) | 19.6 to 23.6 s | 21.0 s |
  | Native Linux, 4 jobs, Rust kernels | 14.9 to 17.4 s | 15.8 s |

  The rows with 4 jobs are 6 pairs, with and without the Rust kernels in turn, with a pause of 40 s before each run. The other rows are 3 runs,
  one after the other. A first series with 4 jobs, 3 runs one after the other, is not in the table, because the times with the Rust kernels
  were too far apart: 14.2, 19.4, and 23.6 s (without them 23.2 to 25.4 s, median 23.4 s).

  So on this server the web engine with one worker takes 1.6 times the time of native with 1 job, and 3.3 times the time of native with 4 jobs.
  With two workers it takes about the same time as native with 1 job, and 2.2 times the time of native with 4 jobs. The Rust kernels take 9 % off the time of native
  with 1 job, and 25 % with 4 jobs. In the web app the helper loads while the page question waits; an answer that comes at once adds a part of its start.

  Until 1.7.3 native did the steps of the kernels in slower OpenCV and numpy code. Since 1.7.4 it has the methods of the
  kernels in numpy (`npkernels`, `docs/DESIGN.md` §12.6), and since 1.7.5 one Tesseract process reads a group of lines, not one line. Without the Rust kernels it takes
  0.37 times (1 job) and 0.35 times (4 jobs) the time of 1.7.0. The `partitor` command gives Tesseract at most two threads (`OMP_THREAD_LIMIT=2`), and
  `bench-detect.sh` gives no limit: with 1.6.0 native with the limit took the same time (118.5 s with 1 job, 59.8 s with 4 jobs).

  The same server with older versions:

  | Version | Web engine, one worker | Web engine, two workers | Native, 1 job | Native, 4 jobs |
  |---|---|---|---|---|
  | 1.7.0 | 70.2 s | 46.2 s | 118.1 s | 60.6 s |
  | 1.6.0 | 69.8 s | - | 118.1 s | 59.7 s |
  | 1.3.0 | 102.3 s | - | 119.3 s | 60.6 s |
  | 1.2.1 and 1.2.2 (one engine) | about 170 s | - | 137 to 139 s | 67 s |

  Without WebAssembly SIMD the hooks give `None` and the code without kernels runs (measured with the kernels off as a
  stand-in; no browser without SIMD was tested). With 1.6.0 on the laptop, 2 scan pages took 64 s without the kernels, and
  10 to 18 s with them. On the server it was measured with 1.3.0 only: 314 s for the 12-page scan. Not measured: Safari and phones. Earlier figures (0.23.2): about 5 minutes for 12 pages
  on an iPhone 14 Pro Max and 12 to 15 minutes on that laptop; one vector page about 46 s.
- **Memory.** The engine used 600 to 930 MB of WebAssembly memory. WebAssembly (wasm32) can use at
  most 4 GiB; a browser may give a tab less.
- **One job.** WebAssembly cannot fork. The pack's hook `can_fork` says no, and the entry point sets
  `PARTITOR_JOBS=1`. `--jobs` above 1 runs one job and gives one `jobs:` warning.
- **Two workers.** On a computer with 8 GB of memory or more and 8 processor threads or more, `index.html` allows a second Web Worker,
  the helper (`navigator.deviceMemory`, `navigator.hardwareConcurrency`; Safari and Firefox do not have the first, so they have one worker;
  `?workers=1` never, `?workers=2` always; `dev.html` has one). It is `worker.js` with `helper=1`: the same files, without library, journal,
  and questions.
  - Start and end: the main worker asks for the helper at the page question of a score of 3 pages or more, or before `detect` or `build`
    analyses 3 pages or more. The page starts it, because the main worker is blocked while a command runs, and ends it 20 s after its
    last work: it holds about 1 GB.
  - Work: `web/pool.js` holds a table in shared memory, one row a page. A worker takes a page with `Atomics.compareExchange`, so each page
    is analysed once. The helper puts the cache file of the page (`docs/DESIGN.md` §12.4) into one of 4 slots of 8 MB, and the main worker
    writes it into the cache. The name of the file is the hash of every input; the helper gives nothing for a page whose name is not the one
    that the main worker expects. The page loop of the engine then reads the entries, so the item is the same with one worker and with two.
  - Trouble: a helper that did not start, failed, or gave no sign for 15 s costs time only. The main worker does its pages. **Stop**, and an
    answer that leaves out the page of the helper, end its work at its next kernel or OCR call.
  - Measured with the build that became 1.7.0, Chromium, laptop i7-10610U (4 cores, 8 threads), from the answer to the next question: a 6-page scan,
    answer after 1 s, 33.2 s with two workers and 48.7 s with one. A 12-page scan, answer after 3 s, 3 alternated pairs: 44.9 to
    64.0 s with two workers (median 60.8 s) and 67.5 to 85.9 s with one (median 69.8 s); two workers were faster in each pair. The gain
    on a laptop is small for a long score, because it does not keep two busy cores at full speed: a loop without partitor gave two threads 1.95 times the work
    of one in the first 10 s, and 1.6 times after 30 s. The page loop after the workers takes about 0.6 s a page (it reads the entry and
    draws the preview). On the server (12-page scan, `detect`, table above): 70.3 s with one worker, 45.8 s with two (1.53 times).
- **OCR can differ from Linux.** tesseract.js-core 6.1.2 contains Tesseract 5.1.0; Ubuntu 24.04 has
  5.3.4 (Ubuntu 26.04 has 5.5.0, not compared yet). The language data is the same file. On a 12-page scan the two read 3 things differently:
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
- **Start-up.** The worker says ready after Pyodide, PyYAML, `engine.zip`, the library sync and the engine import. It loads numpy,
  OpenCV, PyMuPDF and the English OCR data in the background. Headless Chromium from localhost (no network time), laptop i7-10610U, the
  build before the compiled standard library and the build with it alternated, 3 runs each: ready 3.8 to 4.7 s before, 1.4 to 1.5 s
  now; all loaded 6.7 to 7.2 s before, 3.9 to 4.1 s now. Every command except the library list waits for that load (`heavyReady`). The library list (list,
  delete, Save zip) needs none of it; Show proof waits, as PyMuPDF draws the pages, and no proof is looked for before that. The page keeps the list of the last visit in `localStorage` (`partitor-app-list`, a
  copy; the library stays in IndexedDB) and shows it, with the buttons off, until the worker says ready; a list of another build is
  not shown. The big files start to download at once, at low priority.
  The Python standard library is the compiled one that the Pyodide project publishes for the same release (`python_stdlib.zip` with
  `.pyc` files; `manifest.json`): with the `.py` one of the npm package every start compiled the modules that it imports, more than half
  of the time until "ready". The `.pyc` files fit only the Python that made them, so the two entries `pyodide` and `python_stdlib`
  of `manifest.json` always have the same version (a test checks it). A traceback of a standard library module shows no source lines.
  After the load the worker does the first steps of an analysis before a command asks for them (`warmUp`, `entry.warm`): the hooks
  with the import of the image libraries, the engine modules, the cache key, and the music font, about 0.8 s on this laptop. Each
  step is a task of its own, after a command that already waits, so a command waits for one step at most.
  Since 1.1.3 the build compiles `.pyc` files with Pyodide
  itself (`mkpyc.mjs`, in Node): `engine.zip` holds the `.pyc` of the engine and of the pack, and `site-pyc.zip` those of numpy,
  OpenCV, PyYAML and PyMuPDF. The worker unpacks them only when its Python equals the one that compiled them (`build.json`: `python`,
  `pyc_tag`); otherwise it skips the archive and says so in the console. Two builds give the same bytes. The OCR reads only
  `eng.traineddata` before "ocr ready"; `deu`, `lat`, `ita` and `fra` are fetched afterwards, to warm the HTTP cache, and read on
  first use by a synchronous request (`loadLang` in `web/ocr-bridge.js`). Numbers for each release: `CHANGELOG.md`.
  Tried and left out (2026-12-19): a Pyodide memory snapshot restored in 0.3 s, but it is private and experimental in Pyodide 0.29.5
  (no in-memory files, `loadPackage` cannot run before it, and a restored `import numpy` raised a fatal error). Try again with a later Pyodide.
- **Download.** About 58 MiB at the first visit, and about 66 MiB once the four other OCR languages have loaded in the background
  (`dist/`, without compression of the transfer; the compiled standard library adds 1.7 MiB); the browser caches it. The largest file is the PyMuPDF wheel (17.5 MiB). The build checks
  that no file is above 25 MiB (a limit of Cloudflare Pages).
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
  "Stopping…" until then. A stopped command, and one that an error ended, ends as any command: the worker syncs
  IndexedDB and clears the journal (`keepWork`), so no **Continue where you stopped?** follows. What a stop leaves (checked in Node on a
  3-page score, 0.52.0): during the analysis of `new` or `analyse`, the pages analysed before and an
  unchanged `score.yaml`; during a build, `parts/` as it was (the build writes `parts.new/`). The
  stage cache and `score.yaml` are written to a temporary name and renamed, so a stop leaves no half
  written file. At a question the worker waits in `Atomics.wait`; there the form's own **Stop** (the
  answer `q`) stops.
- **Work while the page question waits.** `new` asks for the pages before it analyses them. Until the answer comes, the worker calls
  `entry.idle_step` again and again (`waitAnswer` in `web/worker.js`; the work: `partitor_browser/ahead.py`). First the score pictures:
  the first two go out with the question, each other one as a message of its own (`proofPage`); the page shows an empty sheet until then.
  Pictures that are left when the answer comes go out with the first pages of the analysis. Then the analysis of page 1, page 2, and so on, with
  the settings of a new score. Each page becomes a normal entry of the stage cache in `/tmp/partitor-ahead`, outside the library, so the
  journal does not copy it. `stagecache.AHEAD` names that folder, and the analysis after the answer moves in the entries that it needs
  (`docs/DESIGN.md` §12.4). The name of an entry is the hash of every input, so a page analysed with another setting is never used, and the item is
  the same with and without this work. When the answer comes during a page, the kernel and OCR functions of the pack see it at their next call
  (`pack.POLL`): a page that the answer holds is finished, any other page is left. One call into a library (PyMuPDF draws a scan page
  in up to 0.7 s) ends first; the longest wait measured was 0.8 s (laptop i7-10610U). Without the kernels only the pictures go ahead. The folder is
  removed when the command ends.


## The developer test page

`/dev` (or `/dev.html`). The page is not linked from the musician page.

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
