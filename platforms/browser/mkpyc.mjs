// SPDX-License-Identifier: AGPL-3.0-or-later
// Copyright (C) 2026 Nathan Wilkes
// Compile the .pyc files of the browser build with Pyodide itself (build-browser.py calls this).
//   node mkpyc.mjs DIST ENGINE_ZIP OUTDIR PYMUPDF_WHEEL
// The Python of Pyodide (3.13) is not the Python of the build machine, so its own interpreter compiles:
// the files carry its magic number. DIST holds Pyodide and the wheels (PYMUPDF_WHEEL is the file name of the PyMuPDF wheel), ENGINE_ZIP the
// engine sources (paths as in engine.zip). It writes into OUTDIR:
//   engine-pyc.zip  __pycache__/*.pyc of the engine, paths relative to /engine (lib/partitor/__pycache__/x.cpython-313.pyc)
//   site-pyc.zip    the .pyc of numpy, opencv, PyYAML and PyMuPDF, paths relative to / (lib/python3.13/site-packages/...)
//   pyc-info.json   {python: "3.13.2", cache_tag: "cpython-313"}
// The mode is UNCHECKED_HASH (the interpreter does not look at the source again, so a .pyc never goes stale
// against a changed mtime), the zip stamps are fixed and the names sorted: the same input gives the same bytes.
import { createRequire } from "node:module";
import fs from "node:fs";
import path from "node:path";

const [dist, engine, outDir, pymupdf] = process.argv.slice(2);
const req = createRequire(path.resolve(dist) + "/");
const { loadPyodide } = req("./pyodide.js");
const py = await loadPyodide({ indexURL: path.resolve(dist) + "/" });
await py.loadPackage(["numpy", "opencv-python", "pyyaml", path.resolve(dist, pymupdf)], { messageCallback: () => {} });
py.unpackArchive(new Uint8Array(fs.readFileSync(engine)), "zip", { extractDir: "/engine" });
py.runPython(`
import compileall, json, os, py_compile, sys, zipfile
MODE = py_compile.PycInvalidationMode.UNCHECKED_HASH
def pack(zpath, top, base):
    n = 0
    with zipfile.ZipFile(zpath, "w", zipfile.ZIP_DEFLATED) as z:
        for root, dirs, files in sorted(os.walk(top)):
            dirs.sort()
            for f in sorted(files):
                if not f.endswith(".pyc"):
                    continue
                p = os.path.join(root, f)
                info = zipfile.ZipInfo(os.path.relpath(p, base), (1980, 1, 1, 0, 0, 0))
                info.compress_type = zipfile.ZIP_DEFLATED
                info.external_attr = 0o644 << 16
                z.writestr(info, open(p, "rb").read())
                n += 1
    return n
if not compileall.compile_dir("/engine", quiet=2, force=True, invalidation_mode=MODE):
    raise SystemExit("mkpyc: a file of the engine does not compile")
SITE = "/lib/python3.13/site-packages"
assert sys.version_info[:2] == (3, 13), sys.version
compileall.compile_dir(SITE, quiet=2, force=True, invalidation_mode=MODE)
n_engine = pack("/tmp/engine-pyc.zip", "/engine", "/engine")
n_site = pack("/tmp/site-pyc.zip", SITE, "/")
info = {"python": sys.version.split()[0], "cache_tag": sys.implementation.cache_tag}
open("/tmp/pyc-info.json", "w").write(json.dumps(info))
print(f"mkpyc: python {info['python']} ({info['cache_tag']}), engine {n_engine} files, site {n_site} files")
`);
fs.mkdirSync(outDir, { recursive: true });
for (const f of ["engine-pyc.zip", "site-pyc.zip", "pyc-info.json"]) fs.writeFileSync(path.join(outDir, f), py.FS.readFile("/tmp/" + f));
