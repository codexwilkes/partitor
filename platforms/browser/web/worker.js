// SPDX-License-Identifier: AGPL-3.0-or-later
// Copyright (C) 2026 Nathan Wilkes
// The Web Worker that runs the partitor engine in the browser (docs/BROWSER-INTERNALS.md).
// It loads Pyodide and its packages, the PyMuPDF wheel, engine.zip and the WebAssembly Tesseract,
// all from the same folder (the page needs no other site). The library lives in the browser's
// storage: IDBFS at /partitor (not /lib: that hides the packages of Pyodide).
// Engine questions wait in this worker with Atomics.wait on a SharedArrayBuffer of the page, which
// needs cross-origin isolation (the headers in _headers). They come as data (the question protocol,
// DESIGN.md §12.6): the pack's ask_handler calls partitorAsk(question JSON); input() (stdin) stays
// for a run without it. partitorEvent(kind, data JSON) passes the engine's events to the page.
// Messages from the page: {sab, intr, two} once (two: true when the browser may have the helper, pool.js; intr: one byte of shared memory, Pyodide's interrupt buffer:
// the page's Stop writes 2 there while the engine works, and Python stops as at Ctrl-C, exit code 130); then one of {pdf, name} (the file goes to the inbox, then
// `new` for it), {line} (a command line), {args} (one command), {importItem: {paths, datas},
// replace}, {exportItem: folder}, {deleteItem: folder}, {partsZip: folder} (the part PDFs as a zip), {focus: folder}
// (show the proof of an item), {logoPut: bytes} (the library logo, /partitor/logo.png), {logoRemove: true}.
// Messages to the page: {out}, {ask, context, question?}, {event: {kind, data}}, {ready, ocr, version,
// recovered (the label of a command that a reload stopped, its work put back from the journal)},
// {proof: {title, pages, pdf}} (a page of 0 bytes comes later: {proofPage: {title, index, png}}), {partView: {parts, part, page, pages, marks, known, png} or {error}} (the answer to
// "\u0000" + JSON {folder, part, page, width} in the answer buffer while a question waits),
// {mixed: true} (the files are of two builds: a new version went online a moment ago; the page loads again),
// {helper: {start} or {idle}} (start or end the second worker, pool.js),
// {done, items, info, zip?, parts?, folder?, importError?, exists?, logo?, logoError?}, {error}. ready and the
// answer to a logo message carry logo: the bytes of the library logo, or null. info: one dict a
// piece (title, composer, status, parts) for the musician page (index.html).
"use strict";
const QUERY = new URLSearchParams(self.location.search);
const V = QUERY.has("v") ? "?v=" + QUERY.get("v") : "";   // ?v=<build token> (dev.html): no old copy of the files of partitor
const BUILD = "__BUILD__";                                 // build-browser.py puts its build token here
const HELPER = QUERY.get("helper") === "1";                // this worker is the helper (pool.js; helperStart below)
importScripts("pyodide.js", "tesseract-core-simd.js", "ocr-bridge.js" + V, "kernels.js" + V, "ask.js" + V, "journal.js" + V, "pool.js" + V);
const out = s => postMessage({out: s});
let sab = null;            // Int32 [0] = flag, [1] = length; bytes from 8: the answer (UTF-8)
let intr = null;           // Int8 [0]: the interrupt buffer of Pyodide (2 = stop); cleared before and after each command
let pending = "";          // text after the last newline: the prompt of input()
let since = "";            // output since the last answer: the context of the next question
const dec = new TextDecoder();
const fetchBytes = async f => {
  const r = await fetch(f);
  if (!r.ok) throw new Error(`${f}: HTTP ${r.status}`);
  return new Uint8Array(await r.arrayBuffer());
};
// The journal of the command that runs (journal.js): null when the browser has no sync access
// handle (then a reload loses the work of the command, as before 0.30.0).
let jh = null, jat = 0, known = null, jlabel = "", FSR = null;
async function openJournal() {
  try {
    const dir = await navigator.storage.getDirectory();
    jh = await (await dir.getFileHandle("partitor-journal", {create: true})).createSyncAccessHandle();
  } catch (e) { jh = null; }
}
function jstart(FS, label) {                  // the library as IDBFS has it: the base of the journal
  if (!jh) return;
  jh.truncate(0); jat = 0; jlabel = label; known = scanTree(FS, "/partitor").files;
}
function jpoint() {                            // before each question and each page: keep the work
  if (!jh || !known || !FSR) return;
  try {
    for (const r of journalPoint(FSR, "/partitor", known, jlabel)) { jh.write(r, {at: jat}); jat += r.length; }
    jh.flush();
  } catch (e) { out(`(journal off: ${e})\n`); jh = null; }
}
function jclear() { if (jh) { jh.truncate(0); jh.flush(); } jat = 0; known = null; }
// logoNow(entry) -> the bytes of the library logo (a copy), or null
function logoNow(entry) {
  const b = entry.logo_bytes();
  if (b === undefined || b === null) return null;
  const out = b.toJs(); b.destroy(); return out;
}
const sync = (py, populate) => new Promise((ok, no) => py.FS.syncfs(populate, e => e ? no(e) : ok()));
// after a command, a stopped or a failed one too: IndexedDB has the work now, so no resume offer
async function keepWork(py) { await sync(py, false); jclear(); }

// waitAnswer(msg) -> the answer of the page to the question in msg, or null without a page.
function waitAnswer(msg) {
  if (sab === null) return null;                   // no page to ask: end of input
  jpoint();
  const flag = new Int32Array(sab, 0, 2);
  Atomics.store(flag, 0, 0);
  postMessage(msg);
  for (;;) {
    while (Atomics.load(flag, 0) === 0 && idleStep()) { /* work ahead, one step at a time (partitor_browser/ahead.py) */ }
    Atomics.wait(flag, 0, 0);                      // the worker sleeps until the page answers
    const text = answerText(flag);
    if (!text.startsWith("\u0000")) { since = ""; return text; }
    Atomics.store(flag, 0, 0);                     // the part viewer: a picture, and the question waits on
    postMessage(partView(text.slice(1)));
  }
}
const answerText = flag => dec.decode(new Uint8Array(sab, 8, Atomics.load(flag, 1)).slice());
// partitorAnswered() -> the answer that came while a step of the work ahead runs, or undefined (None in Python; a null is
// `jsnull` there, not None). The step then goes on or stops.
self.partitorAnswered = () => { const flag = new Int32Array(sab, 0, 2); return Atomics.load(flag, 0) === 0 ? undefined : answerText(flag); };
let entryMod = null;                               // partitor_browser.entry, once it is loaded
function idleStep() {                              // -> true while there is more work ahead for the question that waits
  try { return entryMod !== null && entryMod.idle_step(); }
  catch (e) { console.debug(`[work ahead] ${e}`); return false; }
}
function partView(request) {
  try {
    const info = JSON.parse(entryMod.part_view(request));
    if (info.error) return {partView: info};
    const b = entryMod.part_png(), png = b.toJs();
    b.destroy();
    return {partView: {...info, png}};
  } catch (e) { return {partView: {error: String(e).slice(-300)}}; }
}
// The question protocol: the pack's ask_handler (partitor_browser/pack.py) calls this. The engine
// prints no prompt in this case, so the question line and the answer go to the output here, as in
// a terminal. The context: the engine's own, else the paragraph before the question (ask.js).
self.partitorAsk = json => {
  const q = JSON.parse(json);
  const ans = waitAnswer({ask: q.text, question: q, context: q.context || askContext(since, "")});
  if (ans === null) return undefined;              // None in Python: the end of input
  out(q.text + ans + "\n");
  return ans;
};
self.partitorEvent = (kind, json) => {
  if (kind === "analysis" || kind === "stage") jpoint();      // the pages analysed so far are kept
  postMessage({event: {kind, data: JSON.parse(json)}});
};

// kernels.wasm (kernels/, kernels.js): on when the build has it and the page address has no kernels=0 (for timing).
const NO_KERNELS = QUERY.get("kernels") === "0";
const kernelsWanted = build => build.kernels === true && !NO_KERNELS;
// For a moment after a new version goes online, the host can give files of two builds. Such a mix can fail in any way, so
// the start stops when the page, this file, build.json, and engine.zip are not of one build. The page then loads again.
class MixedBuild extends Error {}
function oneBuild(build) {
  if (QUERY.has("v") && !(QUERY.get("v") === BUILD && build.token === BUILD)) throw new MixedBuild("build token");
}
async function fetchEngine(build) {
  const zip = await fetchBytes("engine.zip" + V);
  if (build.engine && self.crypto && crypto.subtle) {
    const sum = [...new Uint8Array(await crypto.subtle.digest("SHA-256", zip))].map(b => b.toString(16).padStart(2, "0")).join("");
    if (sum !== build.engine) throw new MixedBuild("engine.zip");
  }
  return zip;
}
// The big files start to download at once, at low priority, so they come while Pyodide starts. The
// HTTP cache keeps them for loadPackage and fetchBytes below. 
const prefetch = build => {
  for (const f of ["engine.zip" + V, "eng.traineddata", ...(build.python ? ["site-pyc.zip" + V] : []), ...(kernelsWanted(build) ? ["kernels.wasm" + V] : []), ...(build.heavy || [build.pymupdf])])
    fetch(f, {priority: "low"}).then(r => r.arrayBuffer(), () => {});
};
// The OCR languages (tesseract names; eng is read at start-up). The data of the others is read on first use:
// loadLang is called by ocr-bridge.js (synchronous: a sync XHR is allowed in a Web Worker; the file
// comes from the HTTP cache that the low-priority fetches in startHeavy fill).
const OCR_LANGS = ["eng", "deu", "lat", "ita", "fra"];
function loadLang(lang) {
  const x = new XMLHttpRequest();
  x.open("GET", lang + ".traineddata", false);
  x.responseType = "arraybuffer";
  x.send();
  if (x.status !== 200) throw new Error(`${lang}.traineddata: HTTP ${x.status}`);
  return new Uint8Array(x.response);
}
// site-pyc.zip: the .pyc files of numpy, OpenCV, PyYAML and PyMuPDF, compiled by Pyodide at build time (mkpyc.mjs). The
// interpreter reads them instead of compiling the sources (about 2 s of the start-up). They go into site-packages
// before the first import of these packages, and only when this Python is the one that compiled them (build.json:
// python and pyc_tag); else the packages compile as before. A failure here never stops the start.
async function unpackSitePyc(py, build) {
  if (!build.python) return;
  try {
    const run = py.runPython("import sys; sys.version.split()[0] + ' ' + sys.implementation.cache_tag").split(" ");
    if (run[0] !== build.python || run[1] !== build.pyc_tag) {
      console.debug(`[start-up] site .pyc skipped: compiled for ${build.python} ${build.pyc_tag}, running ${run[0]} ${run[1]}`);
      return;
    }
    py.unpackArchive(await fetchBytes("site-pyc.zip" + V), "zip", {extractDir: "/"});
  } catch (e) { console.debug(`[start-up] site .pyc not used: ${e}`); }
}
// kernels.wasm: the Rust kernels of the engine (hooks morph, rotate, warp_y, dewarp, components, binarize, divide, clef_screen). setupKernels sets
// partitorKernels when the browser runs WebAssembly SIMD ("ok"); else the engine keeps OpenCV and numpy. Any
// error is one line in the log and no kernels: the analysis never fails because of them.
async function loadKernels(build) {
  if (build.kernels !== true) return "not built";
  if (NO_KERNELS) return "off";
  try { return await setupKernels(await fetchBytes("kernels.wasm" + V)); }
  catch (e) { out(`kernels not loaded: ${e}\n`); return "error"; }
}
// After the start-up: the imports and values that the first analysis needs (entry.warm, about 0.5 s). Each step is a
// task of its own: a command that waits for heavyReady runs first, and one that comes meanwhile waits for one step
// at most. An error is one line in the console; the command then does the work itself.
function warmUp(entry, mark) {
  const step = () => {
    let more = false;
    try { more = entry.warm(); } catch (e) { console.debug(`[start-up] warm-up not used: ${e}`); return; }
    if (more) setTimeout(step, 0); else mark("warm");
  };
  setTimeout(step, 0);
}
async function loadOcr() {                         // -> the version of Tesseract
  const trained = {eng: await fetchBytes("eng.traineddata")};          // the other languages load on first use (loadLang)
  await setupOcr(TesseractCore, trained, {locateFile: f => "./" + f, langs: OCR_LANGS, loadLang});
  return partitorOcrVersion();
}
// The heavy part: numpy, OpenCV, PyMuPDF and Tesseract. The page shows the library without them; every
// command except the light ones (LIGHT) waits for this (heavyReady).
let heavyReady = null, heavyDone = false;
function startHeavy(py, build, t0, entry) {
  const mark = name => console.debug(`[start-up] ${name} ${((performance.now() - t0) / 1000).toFixed(2)} s`);
  return heavyReady = (async () => {
    await py.loadPackage(["numpy", "opencv-python", "./" + build.pymupdf]);
    mark("packages loaded");
    await unpackSitePyc(py, build);
    mark("site .pyc unpacked");
    const kernels = await loadKernels(build);
    mark(`kernels ${kernels}`);
    let ocr = "off";
    try { ocr = await loadOcr(); }
    catch (e) { out(`OCR not loaded: ${e}\n`); }
    mark("ocr ready");
    heavyDone = true;
    postMessage({heavy: {ocr, kernels}});
    warmUp(entry, mark);
    for (const l of OCR_LANGS.slice(1)) fetch(l + ".traineddata", {priority: "low"}).then(r => r.arrayBuffer(), () => {});   // warm the HTTP cache only; no byte is kept
    return ocr;
  })();
  heavyReady.catch(e => out(`partitor could not load OpenCV or PyMuPDF: ${e}\n`));
  return heavyReady;
}
const ready = HELPER ? new Promise(() => {}) : (async () => {
  const t0 = performance.now();
  const mark = name => console.debug(`[start-up] ${name} ${((performance.now() - t0) / 1000).toFixed(2)} s`);
  const build = await (await fetch("build.json" + V)).json();
  oneBuild(build);
  prefetch(build);
  const py = await loadPyodide({indexURL: "./"});
  mark("pyodide loaded");
  py.setStdout({write: buf => { const s = dec.decode(buf); out(s); const i = s.lastIndexOf("\n");
    pending = i < 0 ? pending + s : s.slice(i + 1); since = (since + s).slice(-20000); return buf.length; }});
  py.setStderr({write: buf => { out(dec.decode(buf)); return buf.length; }});
  py.setStdin({stdin: () => {                       // input() without the protocol
    const ans = waitAnswer({ask: pending, context: askContext(since, pending)});
    if (ans === null) return null;
    out(ans + "\n"); pending = "";
    return ans + "\n";
  }});
  await py.loadPackage(["pyyaml"]);                // the library list needs only this
  mark("pyyaml loaded");
  py.unpackArchive(await fetchEngine(build), "zip", {extractDir: "/engine"});
  mark("engine unpacked");
  py.FS.mkdirTree("/partitor");
  py.FS.mount(py.FS.filesystems.IDBFS, {}, "/partitor");
  await sync(py, true);
  FSR = py.FS;
  let recovered = null;
  await openJournal();
  if (jh && jh.getSize() > 0) {                   // a reload stopped a command: put its work back
    const b = new Uint8Array(jh.getSize());
    jh.read(b, {at: 0});
    const j = readJournal(b);
    if (j) {
      const n = restoreJournal(py.FS, "/partitor", j);
      recovered = j.manifest.label || "a command";
      out(`Put back from the journal: ${n} file(s) of "${recovered}".\n`);
    }
    jclear();
  }
  py.runPython(`
import os, sys
os.makedirs("/partitor/inbox", exist_ok=True)
os.makedirs("/partitor/library", exist_ok=True)
sys.path[:0] = ["/engine/lib", "/engine/platforms/browser"]
`);
  await sync(py, false);
  mark("library synced");
  const entry = py.pyimport("partitor_browser.entry");
  entryMod = entry;
  entry.setup_page((title, pages, pdf, clean) => {    // called from Python before a question
    const p = pages.toJs(), d = pdf.toJs(), c = clean.toJs();     // copies; Pyodide frees the argument proxies
    postMessage({proof: {title, pages: p, pdf: d, clean: c}},      // an empty page: its picture comes as proofPage
      [...p.filter(x => x.length).map(x => x.buffer), d.buffer, ...c.map(x => x.buffer)]);
  }, (title, index, png) => { const b = png.toJs(); postMessage({proofPage: {title, index, png: b}}, [b.buffer]); });
  const lib = JSON.parse(entry.after_command(false));     // no PyMuPDF yet: no proof
  mark("entry imported, ready");
  postMessage({ready: ((performance.now() - t0) / 1000).toFixed(1), ocr: "loading", version: build.version,
               items: lib.items, info: lib.info, logo: logoNow(entry), recovered});
  startHeavy(py, build, t0, entry);
  return {py, entry};
})();
ready.catch(e => postMessage(e instanceof MixedBuild ? {mixed: true} : {error: String(e)}));

// The helper (docs/BROWSER-INTERNALS.md, "Two workers"): the same files, without library, journal and questions. The
// scores come from the main worker through port; the pages and their results are in shared memory (pool.js).
async function helperStart({ctl, slots, port}) {
  let score = null;
  try {
    const t0 = performance.now(), build = await (await fetch("build.json" + V)).json();
    oneBuild(build);
    const py = await loadPyodide({indexURL: "./"});
    const quiet = {write: buf => buf.length};
    py.setStdout(quiet); py.setStderr(quiet);        // the main worker writes the log
    await py.loadPackage(["pyyaml", "numpy", "opencv-python", "./" + build.pymupdf]);
    py.unpackArchive(await fetchEngine(build), "zip", {extractDir: "/engine"});
    py.runPython(`import sys; sys.path[:0] = ["/engine/lib", "/engine/platforms/browser"]`);
    await unpackSitePyc(py, build);
    if (await loadKernels(build) !== "ok") throw new Error("no kernels");
    await loadOcr();
    const helper = py.pyimport("partitor_browser.helper");
    helper.setup();
    port.onmessage = ({data}) => {
      if (data.score) {
        score = data.score; poolClear(ctl);
        try { helper.open_score(score.json, score.pdf); } catch (e) { console.debug(`[helper] score: ${e}`); score = null; }
        if (score) score.pdf = null;
      }
      if (score) poolWork(ctl, slots, score.table, p => {
        self.partitorHelperLeave = () => poolLeave(ctl, score.table, p);
        const got = helper.analyse(p);
        if (got === undefined) return null;
        const bytes = got.toJs(); got.destroy();
        return {bytes, seconds: helper.seconds()};
      });
    };
    Atomics.store(ctl, POOL.STATE, POOL.READY);
    console.debug(`[helper] ready ${((performance.now() - t0) / 1000).toFixed(2)} s`);
  } catch (e) { console.debug(`[helper] not started: ${e}`); Atomics.store(ctl, POOL.STATE, POOL.FAILED); }
}

onmessage = async ({data}) => {
  if (data.helper) { helperStart(data.helper); return; }
  if (data.sab) {
    sab = data.sab;
    if (data.two) self.partitorPool = poolMain((m, t) => postMessage(m, t || []));
    if (data.intr) { intr = data.intr; ready.then(({py}) => py.setInterruptBuffer(intr), () => {}); }
    return;
  }
  try {
    const {py, entry} = await ready;
    if (!(data.exportItem || data.deleteItem)) await heavyReady;   // LIGHT: these two need neither OpenCV nor PyMuPDF
    const t = performance.now();
    const res = {};
    let rc = 0, transfer = [];
    if (intr) intr[0] = 0;                        // a Stop that came after the last command ended
    if (data.pdf || data.line !== undefined || data.args)
      jstart(py.FS, data.pdf ? `new score: ${data.name}` : data.line !== undefined ? data.line : data.args.join(" "));
    if (data.pdf) {
      const name = data.name.replace(/[\/\\]/g, "_");
      py.FS.writeFile("/partitor/inbox/" + name, new Uint8Array(data.pdf));
      rc = entry.new_from_inbox(name);
    } else if (data.line !== undefined) {
      rc = entry.run_line(data.line);
    } else if (data.args) {
      rc = entry.run(...data.args.map(String));
    } else if (data.importItem) {
      const r = JSON.parse(entry.import_item(data.importItem.paths, data.importItem.datas, !!data.replace));
      if (r.error) { res.importError = r.error; res.exists = r.exists; rc = 1; }
      else {
        res.folder = r.folder; entry.focus_item(r.folder);
        if (r.notice) out(`  \u26a0  ${r.notice}\n`);   // saved by a newer partitor: the engine's text
      }
    } else if (data.exportItem) {
      const z = entry.export_item(data.exportItem);
      res.zip = z.toJs(); z.destroy(); res.folder = data.exportItem; transfer = [res.zip.buffer];
    } else if (data.partsZip) {
      try {
        const z = entry.parts_zip(data.partsZip);
        res.zip = z.toJs(); z.destroy(); res.folder = data.partsZip; res.parts = true; transfer = [res.zip.buffer];
      } catch (e) { out(String(e).split("\n").filter(Boolean).pop() + "\n"); rc = 1; }
    } else if (data.deleteItem) {                 // P8: the folder goes; the sync below removes it from IndexedDB
      const r = JSON.parse(entry.delete_item(data.deleteItem));
      if (r.error) { out(r.error + "\n"); rc = 1; } else res.deleted = data.deleteItem;
    } else if (data.focus) {
      entry.focus_item(data.focus);
    } else if (data.logoPut || data.logoRemove) {   // G16: the library logo
      const r = JSON.parse(data.logoPut ? entry.logo_put(new Uint8Array(data.logoPut)) : entry.logo_remove());
      if (r.error) { res.logoError = r.error; rc = 1; }
      res.logo = logoNow(entry);
    }
    if (intr) intr[0] = 0;
    await keepWork(py);
    const lib = JSON.parse(entry.after_command(heavyDone));
    res.items = lib.items; res.info = lib.info;
    res.done = {rc, secs: ((performance.now() - t) / 1000).toFixed(1),
      ocr: typeof partitorOcrStats === "function" ? partitorOcrStats() : null,
      heapMB: (py._module.HEAPU8.length / 1048576) | 0};
    postMessage(res, transfer);
  } catch (e) {
    try { await keepWork((await ready).py); }     // the next command starts the journal again: the work must be stored before
    catch (e2) { console.debug(`[library] not stored: ${e2}`); }
    postMessage({error: String(e).slice(-800)});
  }
};
