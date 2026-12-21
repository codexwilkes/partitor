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
import { createRequire } from "node:module";
import fs from "node:fs";
import path from "node:path";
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
    if (++n > 60) return null;                     // a loop: end of input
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
if (process.env.PARTITOR_LIBRARY) {
  py.globals.set("LIB", process.env.PARTITOR_LIBRARY);
  py.runPython(`import os; os.environ["PARTITOR_LIBRARY"] = LIB`);
}
const rc = py.pyimport("partitor_browser.entry").run(...args);
if (process.env.PARTITOR_STATS) console.log(`CLEFSTATS ${py.runPython("import json; from partitor import accel; json.dumps(accel.CLEF_SCREEN)")}`);
console.log(`OCR ${JSON.stringify(globalThis.partitorOcrStats())}`);
console.log(`RC ${rc}`);
