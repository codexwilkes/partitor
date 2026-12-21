// SPDX-License-Identifier: AGPL-3.0-or-later
// Copyright (C) 2026 Nathan Wilkes
// The browser pack's kernel hooks in Pyodide with the real kernels.wasm of dist/ (test_browser_node.py):
//   node node-kernels.mjs DIST ENGINE_ZIP CHECKS_PY [no-wasm|broken-wasm]

// (after "KERNELS <state>", the answer of setupKernels or the error). "no-wasm" does not load the file and
// "broken-wasm" loads garbage: the checks then must not run, and the analysis code must still work (the test runs
// `detect` the usual way with these modes in node-run.mjs through the environment variable PARTITOR_KERNELS).
import { createRequire } from "node:module";
import fs from "node:fs";
import path from "node:path";
import { unpackSitePyc } from "./site-pyc.mjs";

const [dist, engine, checks] = process.argv.slice(2);
const req = createRequire(path.resolve(dist) + "/");
const { loadPyodide } = req("./pyodide.js");
const build = JSON.parse(fs.readFileSync(path.join(dist, "build.json"), "utf8"));
const py = await loadPyodide({ indexURL: path.resolve(dist) + "/" });
await py.loadPackage(["numpy", "opencv-python", "pyyaml", path.resolve(dist, build.pymupdf)], { messageCallback: () => {} });
unpackSitePyc(py, dist);
py.unpackArchive(new Uint8Array(fs.readFileSync(engine)), "zip", { extractDir: "/engine" });
const { setupKernels } = req("./kernels.js");
let state;
try { state = await setupKernels(new Uint8Array(fs.readFileSync(path.join(dist, "kernels.wasm")))); } catch (e) { state = `error ${e}`; }
console.log(`KERNELS ${state}`);
py.runPython(`import sys; sys.path[:0] = ["/engine/lib", "/engine/platforms/browser"]`);
py.runPython(fs.readFileSync(checks, "utf8"));
