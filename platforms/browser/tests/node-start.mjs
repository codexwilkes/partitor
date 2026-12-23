// SPDX-License-Identifier: AGPL-3.0-or-later
// Copyright (C) 2026 Nathan Wilkes
// The start-up of the worker in Node: the standard library of dist/ and the warm-up (test_browser_node.py).
//   node node-start.mjs DIST ENGINE_ZIP
// It prints one JSON object: members and bad (the .pyc files of python_stdlib.zip; its .py files, and the .pyc files
// without the magic number of this Python), loaded and compiled (modules in sys.modules from that zip, and those that came from a
// .py file), steps (calls of entry.warm until it returns False), state (what the steps left in the engine).
import { createRequire } from "node:module";
import fs from "node:fs";
import path from "node:path";
import { unpackSitePyc } from "./site-pyc.mjs";

const [dist, engine] = process.argv.slice(2);
const req = createRequire(path.resolve(dist) + "/");
const { loadPyodide } = req("./pyodide.js");
const build = JSON.parse(fs.readFileSync(path.join(dist, "build.json"), "utf8"));
const py = await loadPyodide({ indexURL: path.resolve(dist) + "/" });
await py.loadPackage(["numpy", "opencv-python", "pyyaml", path.resolve(dist, build.pymupdf)], { messageCallback: () => {} });
unpackSitePyc(py, dist);
py.unpackArchive(new Uint8Array(fs.readFileSync(engine)), "zip", { extractDir: "/engine" });
console.log(py.runPython(`
import importlib.util, json, sys, zipfile
sys.path[:0] = ["/engine/lib", "/engine/platforms/browser"]
from partitor_browser import entry
steps = 1
while entry.warm():
    steps += 1
lib = next(p for p in sys.path if p.endswith(".zip"))
with zipfile.ZipFile(lib) as z:
    names = [n for n in z.namelist() if n.endswith(".pyc")]
    bad = [n for n in z.namelist() if n.endswith(".py")] + [n for n in names if z.read(n)[:4] != importlib.util.MAGIC_NUMBER]
files = {n: getattr(m, "__file__", None) or "" for n, m in list(sys.modules.items())}
loaded = sorted(n for n, f in files.items() if f.startswith(lib))
from partitor import accel, clef, hooks, stagecache
json.dumps({"members": len(names), "bad": bad, "loaded": len(loaded), "compiled": [n for n in loaded if files[n].endswith(".py")],
            "steps": steps, "state": {"pack": hooks.PACK.__name__, "build": "partitor.build" in sys.modules, "font": "font" in clef._TPL_DOC,
                                      "hash": len(stagecache._SOURCE_HASH)}})
`));
