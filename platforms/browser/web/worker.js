// SPDX-License-Identifier: AGPL-3.0-or-later
// Copyright (C) 2026 Nathan Wilkes and partitor contributors
// The Web Worker that runs the partitor engine in the browser (platforms/browser/README.md).
// It loads Pyodide and its packages, the PyMuPDF wheel, engine.zip and the WebAssembly Tesseract,
// all from the same folder (the page needs no other site). The library lives in the browser's
// storage: IDBFS at /partitor (not /lib: that hides the packages of Pyodide).
// Engine questions (input()) wait in this worker with Atomics.wait on a SharedArrayBuffer of the
// page, which needs cross-origin isolation (the headers in _headers).
// Messages from the page: {sab} once; then one of {pdf, name} (the file goes to the inbox, then
// `new` for it), {line} (a command line), {args} (one command), {importItem: {paths, datas},
// replace}, {exportItem: folder}, {focus: folder} (show the proof of an item).
// Messages to the page: {out}, {ask, context}, {ready, ocr, version}, {proof: {title, pages, pdf}},
// {done, items, zip?, folder?, importError?, exists?}, {error}.
"use strict";
const V = self.location.search;   // ?v=<build token> (dev.html): no old copy of the files of partitor
importScripts("pyodide.js", "tesseract-core-simd.js", "ocr-bridge.js" + V, "ask.js" + V);
const out = s => postMessage({out: s});
let sab = null;            // Int32 [0] = flag, [1] = length; bytes from 8: the answer (UTF-8)
let pending = "";          // text after the last newline: the prompt of input()
let since = "";            // output since the last answer: the context of the next question
const dec = new TextDecoder();
const fetchBytes = async f => {
  const r = await fetch(f);
  if (!r.ok) throw new Error(`${f}: HTTP ${r.status}`);
  return new Uint8Array(await r.arrayBuffer());
};
const sync = (py, populate) => new Promise((ok, no) => py.FS.syncfs(populate, e => e ? no(e) : ok()));

const ready = (async () => {
  const t0 = performance.now();
  const build = await (await fetch("build.json" + V)).json();
  const py = await loadPyodide({indexURL: "./"});
  py.setStdout({write: buf => { const s = dec.decode(buf); out(s); const i = s.lastIndexOf("\n");
    pending = i < 0 ? pending + s : s.slice(i + 1); since = (since + s).slice(-20000); return buf.length; }});
  py.setStderr({write: buf => { out(dec.decode(buf)); return buf.length; }});
  py.setStdin({stdin: () => {
    if (sab === null) return null;                 // no page to ask: end of input
    const flag = new Int32Array(sab, 0, 2);
    Atomics.store(flag, 0, 0);
    postMessage({ask: pending, context: askContext(since, pending)});
    Atomics.wait(flag, 0, 0);                      // the worker sleeps until the page answers
    const n = Atomics.load(flag, 1);
    const ans = dec.decode(new Uint8Array(sab, 8, n).slice());
    out(ans + "\n"); pending = ""; since = "";
    return ans + "\n";
  }});
  await py.loadPackage(["numpy", "opencv-python", "pyyaml", "./" + build.pymupdf]);
  py.unpackArchive(await fetchBytes("engine.zip" + V), "zip", {extractDir: "/engine"});
  let ocr = "off";
  try {
    await setupOcr(TesseractCore, await fetchBytes("eng.traineddata"), {locateFile: f => "./" + f});
    ocr = partitorOcrVersion();
  } catch (e) { out(`OCR not loaded: ${e}\n`); }
  py.FS.mkdirTree("/partitor");
  py.FS.mount(py.FS.filesystems.IDBFS, {}, "/partitor");
  await sync(py, true);
  py.runPython(`
import os, sys
os.makedirs("/partitor/inbox", exist_ok=True)
os.makedirs("/partitor/library", exist_ok=True)
sys.path[:0] = ["/engine/lib", "/engine/platforms/browser"]
`);
  await sync(py, false);
  const entry = py.pyimport("partitor_browser.entry");
  entry.setup_page((title, pages, pdf) => {    // called from Python before a question
    const p = pages.toJs(), d = pdf.toJs();     // copies; Pyodide frees the argument proxies
    postMessage({proof: {title, pages: p, pdf: d}}, [...p.map(x => x.buffer), d.buffer]);
  });
  postMessage({ready: ((performance.now() - t0) / 1000).toFixed(1), ocr, version: build.version,
               items: JSON.parse(entry.after_command()).items});
  return {py, entry};
})();
ready.catch(e => postMessage({error: String(e)}));

onmessage = async ({data}) => {
  if (data.sab) { sab = data.sab; return; }
  try {
    const {py, entry} = await ready;
    const t = performance.now();
    const res = {};
    let rc = 0, transfer = [];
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
      else { res.folder = r.folder; entry.focus_item(r.folder); }
    } else if (data.exportItem) {
      const z = entry.export_item(data.exportItem);
      res.zip = z.toJs(); z.destroy(); res.folder = data.exportItem; transfer = [res.zip.buffer];
    } else if (data.focus) {
      entry.focus_item(data.focus);
    }
    await sync(py, false);
    res.items = JSON.parse(entry.after_command()).items;
    res.done = {rc, secs: ((performance.now() - t) / 1000).toFixed(1),
      ocr: typeof partitorOcrStats === "function" ? partitorOcrStats() : null,
      heapMB: (py._module.HEAPU8.length / 1048576) | 0};
    postMessage(res, transfer);
  } catch (e) { postMessage({error: String(e).slice(-800)}); }
};
