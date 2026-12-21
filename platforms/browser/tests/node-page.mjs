// SPDX-License-Identifier: AGPL-3.0-or-later
// Copyright (C) 2026 Nathan Wilkes
// The calls of web/worker.js for the developer test page, in Node (test_browser_node.py):
//   node node-page.mjs DIST ENGINE_ZIP LIBDIR ITEM_ZIP
// LIBDIR is mounted at /partitor (NODEFS). The script imports ITEM_ZIP (import_item), takes the
// proof that setup_page sends (pages and PDF through toJs, as the worker does), exports the item
// again (export_item) to LIBDIR/export.zip and prints one JSON line.
import { createRequire } from "node:module";
import fs from "node:fs";
import path from "node:path";
import { unpackSitePyc } from "./site-pyc.mjs";

const [dist, engine, libdir, itemZip] = process.argv.slice(2);
const req = createRequire(path.resolve(dist) + "/");
const { loadPyodide } = req("./pyodide.js");
const build = JSON.parse(fs.readFileSync(path.join(dist, "build.json"), "utf8"));
const py = await loadPyodide({ indexURL: path.resolve(dist) + "/" });
await py.loadPackage(["numpy", "opencv-python", "pyyaml", path.resolve(dist, build.pymupdf)],
                     { messageCallback: () => {} });
unpackSitePyc(py, dist);                    // the .pyc of the packages, as the worker does
py.unpackArchive(new Uint8Array(fs.readFileSync(engine)), "zip", { extractDir: "/engine" });
py.FS.mkdirTree("/partitor");
py.FS.mount(py.FS.filesystems.NODEFS, { root: path.resolve(libdir) }, "/partitor");
py.runPython(`import sys; sys.path[:0] = ["/engine/lib", "/engine/platforms/browser"]`);
const entry = py.pyimport("partitor_browser.entry");
const proofs = [];
entry.setup_page((title, pages, pdf) => {
  const p = pages.toJs(), d = pdf.toJs();
  proofs.push({ title, pages: p.length, typed: p.every(x => x instanceof Uint8Array) && d instanceof Uint8Array,
                png: p.every(x => x[0] === 0x89 && x[1] === 0x50), pdf: String.fromCharCode(...d.slice(0, 4)) });
});
const imported = JSON.parse(entry.import_item([path.basename(itemZip)], [new Uint8Array(fs.readFileSync(itemZip))]));
const items = JSON.parse(entry.after_command()).items;
const again = JSON.parse(entry.import_item([path.basename(itemZip)], [new Uint8Array(fs.readFileSync(itemZip))]));
const z = entry.export_item(imported.folder);
const zip = z.toJs(); z.destroy();
fs.writeFileSync(path.join(libdir, "export.zip"), zip);
console.log(JSON.stringify({ imported, items, again, proofs, zipTyped: zip instanceof Uint8Array }));
