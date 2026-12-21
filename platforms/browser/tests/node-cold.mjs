// SPDX-License-Identifier: AGPL-3.0-or-later
// Copyright (C) 2026 Nathan Wilkes
// Cold import of numpy, OpenCV, PyYAML, PyMuPDF and the engine in Pyodide, with or without the .pyc archives
// (test_browser_node.py; the numbers also go into the evidence of a release).
//   node node-cold.mjs DIST ENGINE_ZIP SITE_ZIP|- [BUILD_JSON]
// SITE_ZIP "-" gives no site archive. It prints one JSON object: unpack (the answer of unpackSitePyc),
// modules (sorted names in sys.modules after the imports), seconds (unpack, imports of the packages
// and of the engine).
import { createRequire } from "node:module";
import fs from "node:fs";
import path from "node:path";
import { unpackSitePyc } from "./site-pyc.mjs";

const [dist, engine, siteZip, buildJson] = process.argv.slice(2);
const req = createRequire(path.resolve(dist) + "/");
const { loadPyodide } = req("./pyodide.js");
const build = JSON.parse(fs.readFileSync(path.join(dist, "build.json"), "utf8"));
const py = await loadPyodide({ indexURL: path.resolve(dist) + "/" });
await py.loadPackage(["numpy", "opencv-python", "pyyaml", path.resolve(dist, build.pymupdf)], { messageCallback: () => {} });
const t0 = performance.now();
const unpack = siteZip === "-" ? "none" : unpackSitePyc(py, dist, { zip: siteZip, build: buildJson });
py.unpackArchive(new Uint8Array(fs.readFileSync(engine)), "zip", { extractDir: "/engine" });
const t1 = performance.now();
const res = JSON.parse(py.runPython(`
import json, sys, time, importlib, pkgutil
t = time.perf_counter()
import numpy, cv2, yaml, pymupdf
t_pkg = time.perf_counter() - t
sys.path[:0] = ["/engine/lib", "/engine/platforms/browser"]
t = time.perf_counter()
import partitor, partitor_browser
for pkg in (partitor, partitor_browser):
    for m in pkgutil.walk_packages(pkg.__path__, pkg.__name__ + "."):
        importlib.import_module(m.name)
t_eng = time.perf_counter() - t
json.dumps({"modules": sorted(sys.modules), "packages_s": t_pkg, "engine_s": t_eng})
`));
console.log(JSON.stringify({ unpack, modules: res.modules, seconds: { unpack: (t1 - t0) / 1000, packages: res.packages_s, engine: res.engine_s } }));
