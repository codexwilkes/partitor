// SPDX-License-Identifier: AGPL-3.0-or-later
// Copyright (C) 2026 Nathan Wilkes
// The helper of node-run.mjs (PARTITOR_TWO): a worker thread that does what helperStart of web/worker.js does in the browser,
// with the files of DIST and the engine of ENGINE_ZIP. tools/bench-web-bundle.sh packs it for a measurement with two workers.
import { createRequire } from "node:module";
import { parentPort, workerData } from "node:worker_threads";
import fs from "node:fs";
import path from "node:path";
import { unpackSitePyc } from "./site-pyc.mjs";

const { dist, engine, pool } = workerData;
const req = createRequire(path.resolve(dist) + "/");
const { POOL, poolWork, poolClear, poolLeave } = createRequire(import.meta.url)(pool);
parentPort.on("message", async ({ ctl, slots, port }) => {
  try {
    const read = f => new Uint8Array(fs.readFileSync(path.join(dist, f)));
    const build = JSON.parse(fs.readFileSync(path.join(dist, "build.json"), "utf8"));
    const py = await req("./pyodide.js").loadPyodide({ indexURL: path.resolve(dist) + "/" });
    py.setStdout({ write: b => b.length });
    await py.loadPackage(["numpy", "opencv-python", "pyyaml", path.resolve(dist, build.pymupdf)], { messageCallback: () => {} });
    unpackSitePyc(py, dist);
    py.unpackArchive(new Uint8Array(fs.readFileSync(engine)), "zip", { extractDir: "/engine" });
    py.runPython(`import sys; sys.path[:0] = ["/engine/lib", "/engine/platforms/browser"]`);
    await req("./ocr-bridge.js").setupOcr(req("./tesseract-core-simd.js"), { eng: read("eng.traineddata") },
      { langs: ["eng", "deu", "lat", "ita", "fra"], loadLang: l => read(`${l}.traineddata`) });
    if (await req("./kernels.js").setupKernels(read("kernels.wasm")) !== "ok") throw new Error("no kernels");
    const helper = py.pyimport("partitor_browser.helper");
    helper.setup();
    let score = null;
    port.on("message", data => {
      if (data.score) { score = data.score; poolClear(ctl); helper.open_score(score.json, score.pdf); }
      poolWork(ctl, slots, score.table, p => {
        globalThis.partitorHelperLeave = () => poolLeave(ctl, score.table, p);
        if (process.env.PARTITOR_TWO === "dies") process.exit(1);          // the thread ends in the middle of a page
        const got = helper.analyse(p);
        if (got === undefined) return null;
        const bytes = got.toJs(); got.destroy();
        return { bytes, seconds: helper.seconds() };
      });
    });
    Atomics.store(ctl, POOL.STATE, POOL.READY);
  } catch (e) { fs.writeSync(2, `helper: ${e}\n`); Atomics.store(ctl, POOL.STATE, POOL.FAILED); }
});
