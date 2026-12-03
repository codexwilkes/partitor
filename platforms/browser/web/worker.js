// SPDX-License-Identifier: AGPL-3.0-or-later
// Copyright (C) 2026 Nathan Wilkes and partitor contributors
// The Web Worker that runs the partitor engine in the browser (platforms/browser/README.md).
// It loads Pyodide and its packages, the PyMuPDF wheel, engine.zip and the WebAssembly Tesseract,
// all from the same folder (the page needs no other site). The library lives in the browser's
// storage: IDBFS at /partitor (not /lib: that hides the packages of Pyodide).
// Engine questions (input()) wait in this worker with Atomics.wait on a SharedArrayBuffer of the
// page, which needs cross-origin isolation (the headers in _headers).
// Messages from the page: {sab} once; {args, pdf?, name?, zip?} to run one command.
// Messages to the page: {out}, {ask}, {ready, ocr, version}, {done, zip?}, {error}.
"use strict";
importScripts("pyodide.js", "tesseract-core-simd.js", "ocr-bridge.js");
const out = s => postMessage({out: s});
let sab = null;            // Int32 [0] = flag, [1] = length; bytes from 8: the answer (UTF-8)
let pending = "";          // text after the last newline: the prompt of input()
const dec = new TextDecoder();
const fetchBytes = async f => {
  const r = await fetch(f);
  if (!r.ok) throw new Error(`${f}: HTTP ${r.status}`);
  return new Uint8Array(await r.arrayBuffer());
};
const sync = (py, populate) => new Promise((ok, no) => py.FS.syncfs(populate, e => e ? no(e) : ok()));

const ready = (async () => {
  const t0 = performance.now();
  const build = await (await fetch("build.json")).json();
  const py = await loadPyodide({indexURL: "./"});
  py.setStdout({write: buf => { const s = dec.decode(buf); out(s); const i = s.lastIndexOf("\n");
    pending = i < 0 ? pending + s : s.slice(i + 1); return buf.length; }});
  py.setStderr({write: buf => { out(dec.decode(buf)); return buf.length; }});
  py.setStdin({stdin: () => {
    if (sab === null) return null;                 // no page to ask: end of input
    const flag = new Int32Array(sab, 0, 2);
    Atomics.store(flag, 0, 0);
    postMessage({ask: pending});
    Atomics.wait(flag, 0, 0);                      // the worker sleeps until the page answers
    const n = Atomics.load(flag, 1);
    const ans = dec.decode(new Uint8Array(sab, 8, n).slice());
    out(ans + "\n"); pending = "";
    return ans + "\n";
  }});
  await py.loadPackage(["numpy", "opencv-python", "pyyaml", "./" + build.pymupdf]);
  py.unpackArchive(await fetchBytes("engine.zip"), "zip", {extractDir: "/engine"});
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
  postMessage({ready: ((performance.now() - t0) / 1000).toFixed(1), ocr, version: build.version});
  return py;
})();
ready.catch(e => postMessage({error: String(e)}));

onmessage = async ({data}) => {
  if (data.sab) { sab = data.sab; return; }
  try {
    const py = await ready;
    if (data.pdf) py.FS.writeFile("/partitor/inbox/" + data.name.replace(/[\/\\]/g, "_"), new Uint8Array(data.pdf));
    const t = performance.now();
    const rc = py.pyimport("partitor_browser.entry").run(...data.args.map(String));
    await sync(py, false);
    let zip = null;
    if (data.zip) {
      const made = py.runPython(`
import glob, shutil
items = sorted(glob.glob("/partitor/library/*/"))
shutil.make_archive("/tmp/item", "zip", items[-1]) if items else None
`);
      if (made) zip = py.FS.readFile("/tmp/item.zip");
    }
    postMessage({done: {rc, secs: ((performance.now() - t) / 1000).toFixed(1),
      ocr: typeof partitorOcrStats === "function" ? partitorOcrStats() : null,
      heapMB: (py._module.HEAPU8.length / 1048576) | 0}, zip});
  } catch (e) { postMessage({error: String(e).slice(-800)}); }
};
