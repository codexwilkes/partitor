// SPDX-License-Identifier: AGPL-3.0-or-later
// Copyright (C) 2026 Nathan Wilkes
// Run one partitor command with the files of dist/ in Node (test_browser_node.py).
//   node node-run.mjs DIST ENGINE_ZIP WORKDIR ARG...
// It loads Pyodide and the packages from DIST, the engine from ENGINE_ZIP (the test builds it
// from the working tree, so an older dist/ still tests the current engine), the WebAssembly Tesseract with
// ocr-bridge.js, mounts WORKDIR at /work (NODEFS) and runs partitor_browser.entry.run(ARG...).
// The last line of the output is "RC <exit code>".
// PARTITOR_ANSWERS (JSON {key: answer}) turns on the question protocol as in web/worker.js: each
// question goes to globalThis.partitorAsk, which prints "ASK <key> <kind> <item>" and answers from
// the table once per key (then Enter); each event prints "EVENT <kind> <data>". PARTITOR_LIBRARY
// is passed to the engine (a library folder under /work). PARTITOR_STOP_AT=KIND:N writes 2 into the
// interrupt buffer of Pyodide at the Nth event KIND, as the Stop button of the page does (G2).
// PARTITOR_AHEAD=MS (with PARTITOR_ANSWERS and ARG `new FILE`): `new` on FILE of WORKDIR/lib/inbox, the library at /partitor,
// as the page starts it: the worker's work ahead (entry.idle_step) runs while the page question waits, and its answer
// comes after MS milliseconds. Prints "PROOF <title> <page has a picture ...>", "PAGE <title> <index> <first byte>",
// "LATE <ms>" (how long the answer waited for the work ahead) and "AFTER <s>" (from there to the first proof).
// PARTITOR_TWO=1: two workers (web/pool.js): the helper is a thread (node-helper.mjs). "ready" waits until it is loaded before the
// command starts; "dies": it ends in the middle of its first page. Prints "HELPER <pages that it did>". pool.js is the one of web/
// (the working tree); in a bundle of tools/bench-web-bundle.sh, with dist/ beside this file, it is the one of DIST.
import { createRequire } from "node:module";
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";
import { unpackSitePyc } from "./site-pyc.mjs";

const [dist, engine, work, ...args] = process.argv.slice(2);
const req = createRequire(path.resolve(dist) + "/");
const { loadPyodide } = req("./pyodide.js");
const build = JSON.parse(fs.readFileSync(path.join(dist, "build.json"), "utf8"));
const py = await loadPyodide({ indexURL: path.resolve(dist) + "/" });
await py.loadPackage(["numpy", "opencv-python", "pyyaml", path.resolve(dist, build.pymupdf)],
                     { messageCallback: () => {} });
unpackSitePyc(py, dist);                    // the .pyc of the packages, as the worker does
py.unpackArchive(new Uint8Array(fs.readFileSync(engine)), "zip", { extractDir: "/engine" });
const { setupOcr } = req("./ocr-bridge.js");
// as web/worker.js: eng at start, the other languages on first use
await setupOcr(req("./tesseract-core-simd.js"), { eng: new Uint8Array(fs.readFileSync(path.join(dist, "eng.traineddata"))) },
               { langs: ["eng", "deu", "lat", "ita", "fra"],
                 loadLang: l => new Uint8Array(fs.readFileSync(path.join(dist, `${l}.traineddata`))) });
py.FS.mkdirTree("/work");
py.FS.mount(py.FS.filesystems.NODEFS, { root: path.resolve(work) }, "/work");
// kernels as web/worker.js loads them: PARTITOR_KERNELS "off" (none), "broken" (garbage bytes), else the file of dist/ if the build has it
const kmode = process.env.PARTITOR_KERNELS || "";
if (build.kernels === true && kmode !== "off") {
  try {
    const { setupKernels } = req("./kernels.js");
    const bytes = kmode === "broken" ? new Uint8Array([1, 2, 3, 4]) : new Uint8Array(fs.readFileSync(path.join(dist, "kernels.wasm")));
    console.log(`KERNELS ${await setupKernels(bytes)}`);
  } catch (e) { console.log(`kernels not loaded: ${e}`); }
}
py.runPython(`import sys; sys.path[:0] = ["/engine/lib", "/engine/platforms/browser"]`);
if (process.env.PARTITOR_ANSWERS) {
  const answers = JSON.parse(process.env.PARTITOR_ANSWERS);
  let n = 0;
  globalThis.partitorAsk = json => {
    const q = JSON.parse(json);
    if (++n > 60) return undefined;                // a loop: end of input (None in Python; a null is jsnull)
    console.log(`ASK ${q.key} ${q.kind} ${q.item}`);
    const a = answers[q.key] ?? "";
    delete answers[q.key];
    return a;
  };
  globalThis.partitorEvent = (kind, json) => console.log(`EVENT ${kind} ${json}`);
}
if (process.env.PARTITOR_STOP_AT) {
  const [kind, nth] = process.env.PARTITOR_STOP_AT.split(":");
  const intr = new Int8Array(new SharedArrayBuffer(1));
  py.setInterruptBuffer(intr);
  const prev = globalThis.partitorEvent;
  let seen = 0;
  globalThis.partitorEvent = (k, json) => {
    if (prev) prev(k, json); else console.log(`EVENT ${k} ${json}`);
    if (k === kind && ++seen === Number(nth)) { console.log("STOP"); intr[0] = 2; }
  };
}
const HERE = path.dirname(fileURLToPath(import.meta.url));     // the short name of it needs Node 20.11
let helper = null, helped = [];
if (process.env.PARTITOR_TWO) {
  const { Worker } = await import("node:worker_threads");
  const bundle = fs.existsSync(path.join(HERE, "dist", "build.json"));   // the same test as tools/bench-web.sh
  const pool = bundle ? path.join(path.resolve(dist), "pool.js") : path.join(HERE, "..", "web", "pool.js");
  const { POOL, poolMain } = createRequire(import.meta.url)(pool);
  let ctl = null;
  const main = poolMain((m, transfer) => {         // as onHelper of web/index.html
    if (!m.helper.start) return;
    helper = new Worker(path.join(HERE, "node-helper.mjs"), { workerData: { dist, engine, pool } });
    helper.postMessage(m.helper.start, transfer);
    ctl = m.helper.start.ctl;
  });
  const take = main.take;
  main.take = p => { const b = take(p); if (b !== undefined) helped.push(p + 1); return b; };
  globalThis.partitorPool = main;
  if (process.env.PARTITOR_TWO !== "1") {
    main.hold();
    while (Atomics.load(ctl, POOL.STATE) === POOL.LOADING) await new Promise(ok => setTimeout(ok, 50));
  }
}
if (process.env.PARTITOR_LIBRARY) {
  py.globals.set("LIB", process.env.PARTITOR_LIBRARY);
  py.runPython(`import os; os.environ["PARTITOR_LIBRARY"] = LIB`);
}
const entry = py.pyimport("partitor_browser.entry");
let rc;
if (process.env.PARTITOR_AHEAD) {
  const wait = Number(process.env.PARTITOR_AHEAD);
  py.FS.mkdirTree("/partitor");
  py.FS.mount(py.FS.filesystems.NODEFS, { root: path.join(path.resolve(work), "lib") }, "/partitor");
  entry.setup_page((title, pages) => console.log(`PROOF ${title} ${JSON.stringify(pages.toJs().map(p => p.length > 0))}`),
                   (title, index, png) => console.log(`PAGE ${title} ${index} ${png.toJs()[0]}`));
  let text = null, due = Infinity, at = 0;
  globalThis.partitorAnswered = () => performance.now() >= due ? text : undefined;
  const plain = globalThis.partitorAsk, event = globalThis.partitorEvent;
  globalThis.partitorAsk = json => {
    text = plain(json); due = performance.now() + (JSON.parse(json).key === "new.pages" ? wait : 0);
    while (partitorAnswered() === undefined && entry.idle_step()) { /* as waitAnswer of web/worker.js */ }
    if (due > performance.now()) Atomics.wait(new Int32Array(new SharedArrayBuffer(4)), 0, 0, due - performance.now());
    if (JSON.parse(json).key === "new.pages") { at = performance.now(); console.log(`LATE ${(at - due).toFixed(0)} ms`); }
    return text;
  };
  globalThis.partitorEvent = (kind, json) => {
    if (kind === "item" || (kind === "proof" && at)) { console.log(`AFTER ${((performance.now() - at) / 1000).toFixed(2)} s`); at = 0; }
    event(kind, json);
  };
  rc = entry.new_from_inbox(args[1]);
  entry.after_command();
} else rc = entry.run(...args);
if (process.env.PARTITOR_STATS) console.log(`CLEFSTATS ${py.runPython("import json; from partitor import accel; json.dumps(accel.CLEF_SCREEN)")}`);
console.log(`OCR ${JSON.stringify(globalThis.partitorOcrStats())}`);
if (process.env.PARTITOR_TWO) { console.log(`HELPER ${JSON.stringify(helped)}`); if (helper) await helper.terminate(); }
console.log(`RC ${rc}`);
