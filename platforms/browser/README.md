<!-- SPDX-License-Identifier: AGPL-3.0-or-later -->
<!-- Copyright (C) 2026 Nathan Wilkes -->
# partitor in the web browser

**Supported.** Linux stays the primary system (`docs/INSTALL.md`); the browser version has the limits below.

The browser version runs the partitor engine inside the web browser, in WebAssembly (Pyodide:
Python built for WebAssembly). The host only sends static files. There is no server program and no
upload: your scores never leave your computer. It is the same engine as on Linux (`lib/partitor/`).

## Try it

- Address: <https://app.partitor.ca/>. No account and no log-in. Your scores stay on your computer.
- Use a desktop computer with a recent Chrome, Edge, Firefox or Safari, and about 1 GB of free memory.
  Windows and macOS are the targets. The first visit downloads about 56 MiB; the browser keeps it.
- Safari must be 16.4 or later. An older browser shows "This browser is too old for partitor" and
  does not start.
- Click **New score from a PDF**, answer the questions (the proof shows beside them), then
  **Build parts** and **Download parts**.

## Limits

- **Slow.** The analysis uses one processor core. In partitor 1.2.0 a 12-page scan took 204 to 287 s
  on a laptop with an Intel i7-10610U (Node, not a browser), against 535 s in 1.1.2 and about 167 s
  on native Linux with one job. A 3-page scan took 50 to 77 s. A browser without WebAssembly SIMD runs
  the older code, about twice as slow. Safari and phones are not measured. Keep the tab open while
  partitor works. **Stop** ends the current step and keeps what was saved before.
- **Check the staff names.** The text recognition (OCR) can read a name differently from the Linux
  version. Correct it in the questions.
- **Save a copy.** The browser keeps your pieces, but clearing site data removes them, and a
  private window keeps nothing. Use **Save zip** for each piece you want to keep, and **Open a
  saved zip** to bring it back.
- **One tab.** partitor runs in one tab at a time. A second tab waits; **Use this tab anyway** moves
  partitor to it.
- **Phones and iPads.** Not a target. A phone opened the page and asked its first questions; a whole
  piece on a phone is not tested. An iPad that cannot update past iPadOS 15 cannot run partitor.
- **Other differences from Linux.** The browser has other versions of numpy, OpenCV and PyYAML, and
  an older Tesseract. On scans this can change a result, mostly staff labels read by OCR. On the 10
  real test pages (partitor 1.1.0) 8 gave the same output as Linux and 2 had other staff labels.
  Vector scores gave the same output.

Details and measurements: `docs/BROWSER-INTERNALS.md`.

## Test status

The tests in `platforms/browser/tests/` run on Linux (`tests/test_packs.py` loads them). They cover
the hooks, the build and deploy scripts, the page functions, and, in Node with Pyodide, the engine
(`detect`, `new`, the kernels). The Node tests skip when `dist/` or `node` is missing; CI skips them.
The page was checked in headless Chromium on Linux and by hand in a desktop browser. Safari, Firefox,
Edge and real Windows and Mac computers are **not** tested.

## Build and run on this computer

Needs Python 3.12 or later (standard library only), network access for the first build, Node 20 or
later (the build compiles `.pyc` files with Pyodide), and `cargo` (the build compiles `kernels/`).

```
python3 platforms/browser/build-browser.py            # downloads into ~/.cache/partitor-browser
python3 platforms/browser/serve.py                    # http://127.0.0.1:8765/ (developer page: /dev.html)
```

`build-browser.py` fetches each file of `manifest.json` once into the cache (`--cache DIR`),
checks its sha256 (a mismatch stops the build), and writes `platforms/browser/dist/` (not in git):
the downloads, `engine.zip` (the engine of the working tree), `site-pyc.zip`, the files of `web/`,
the headers file `_headers`, `build.json`, `SOURCE.txt` (the commit) and `THIRD-PARTY.txt`. Run it
again after each change of the engine. `--no-pyc` builds without Node and without `.pyc` files;
`--no-kernels` builds without Rust and `kernels.wasm` (the page then runs the slower Python code,
with the same output). `serve.py` sends the headers that the page needs (cross-origin isolation, for
`SharedArrayBuffer`). Run the tests with `venv/bin/python -m unittest -v tests/test_packs.py`.

## More

- `docs/BROWSER-PAGE.md`: what the musician page shows for each question.
- `docs/BROWSER-INTERNALS.md`: the files of this pack, the worker, limits with measurements, the developer test page.
- `docs/BROWSER-DEPLOY.md`: deploy to Cloudflare Pages (maintainer).
- `docs/CLI-WEB-PARITY.md`: each command of the CLI and its path in the browser.
- `docs/DESIGN.md` §12.6: the platform hooks.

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

## Source (AGPL)

partitor is AGPL-3.0-or-later. A site that serves `dist/` gives its users the program, so it must
offer the corresponding source: `dist/SOURCE.txt` names the repository and the commit, and
`engine.zip` holds the engine source as it runs. PyMuPDF is AGPL too. Keep `LICENSE`, `NOTICE`,
`SOURCE.txt` and `THIRD-PARTY.txt` in `dist/`. `THIRD-PARTY.txt` also lists the fonts of the page
(EB Garamond, Atkinson Hyperlegible, JetBrains Mono; SIL OFL 1.1); their licence texts are the
`LICENSE-*.txt` files beside them.

## Not done yet

One set of library versions for Linux and the browser, more than one processor core for a job
(WebAssembly cannot fork), and tests on Windows (Edge, Chrome, Firefox) and Mac (Safari, Chrome).
