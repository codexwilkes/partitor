// SPDX-License-Identifier: AGPL-3.0-or-later
// Copyright (C) 2026 Nathan Wilkes
// Run engine unit tests inside Pyodide (32-bit WebAssembly) in Node (test_browser_node.py):
//   node node-unittest.mjs DIST ENGINE_ZIP TESTS_DIR TEST_NAME...
// TESTS_DIR (the tests/ folder of the repo) is mounted at /engine/tests (NODEFS), so that
// support.py finds /engine/lib. Each TEST_NAME is a unittest name such as
// test_layout.TestEngravedLook.test_justify_adds_space_in_gaps_only. The engine comes from
// ENGINE_ZIP, as in the browser. The last line is "RESULT <run> <failed> <skipped>".
// It finds faults that 64-bit Linux cannot show: in WebAssembly the native integer (intp) is int32.
import { createRequire } from "node:module";
import fs from "node:fs";
import path from "node:path";
import { unpackSitePyc } from "./site-pyc.mjs";

const [dist, engine, tests, ...names] = process.argv.slice(2);
const req = createRequire(path.resolve(dist) + "/");
const { loadPyodide } = req("./pyodide.js");
const build = JSON.parse(fs.readFileSync(path.join(dist, "build.json"), "utf8"));
const py = await loadPyodide({ indexURL: path.resolve(dist) + "/" });
await py.loadPackage(["numpy", "opencv-python", "pyyaml", path.resolve(dist, build.pymupdf)],
                     { messageCallback: () => {} });
unpackSitePyc(py, dist);                    // the .pyc of the packages, as the worker does
py.unpackArchive(new Uint8Array(fs.readFileSync(engine)), "zip", { extractDir: "/engine" });
py.FS.mkdirTree("/engine/tests");
py.FS.mount(py.FS.filesystems.NODEFS, { root: path.resolve(tests) }, "/engine/tests");
py.globals.set("NAMES", py.toPy(names));
py.runPython(`
import os, sys, unittest
os.environ["PARTITOR_JOBS"] = "1"
os.environ["PARTITOR_CACHE"] = "0"
sys.path[:0] = ["/engine/lib", "/engine/platforms/browser", "/engine/tests"]
suite = unittest.defaultTestLoader.loadTestsFromNames(list(NAMES))
res = unittest.TextTestRunner(stream=sys.stdout, verbosity=2).run(suite)
print("RESULT", res.testsRun, len(res.failures) + len(res.errors) + len(res.unexpectedSuccesses), len(res.skipped))
`);
