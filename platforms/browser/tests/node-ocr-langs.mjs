// SPDX-License-Identifier: AGPL-3.0-or-later
// Copyright (C) 2026 Nathan Wilkes
// Read one gray image (raw bytes, 1 byte a pixel) with the WebAssembly Tesseract of dist/ in each
// of the language sets given, as the engine does through ocr-bridge.js (test_browser_node.py).
//   node node-ocr-langs.mjs DIST RAW WIDTH HEIGHT LANGS...      (LANGS: eng, eng+deu, ...)
// Only eng.traineddata is given at start; the other languages come through loadLang on first use, as in
// web/worker.js. LOAD_FAIL (a comma list of languages) makes loadLang fail for them.
// It prints one JSON object {langs: text, ...}: _langs (partitorOcrLangs), _loads (the languages loadLang
// was called for, in order, after each set: _loads_after.<set>), and for a set that throws {set: "ERROR text"}.
import { createRequire } from "node:module";
import fs from "node:fs";
import path from "node:path";

const [dist, raw, w, h, ...sets] = process.argv.slice(2);
const req = createRequire(path.resolve(dist) + "/");
const { setupOcr } = req("./ocr-bridge.js");
const ALL = ["eng", "deu", "lat", "ita", "fra"];
const fail = new Set((process.env.LOAD_FAIL || "").split(",").filter(Boolean));
const loads = [];
const loadLang = l => {
  loads.push(l);
  const f = path.join(dist, `${l}.traineddata`);
  if (fail.has(l) || !fs.existsSync(f)) throw new Error(`cannot read ${l}`);
  return new Uint8Array(fs.readFileSync(f));
};
await setupOcr(req("./tesseract-core-simd.js"), { eng: new Uint8Array(fs.readFileSync(path.join(dist, "eng.traineddata"))) },
               { langs: ALL, loadLang });
const img = new Uint8Array(fs.readFileSync(raw));
const out = { _langs: globalThis.partitorOcrLangs(), _loads_start: loads.slice(), _loads_after: {} };
for (const s of sets) {
  try { out[s] = String(globalThis.partitorOcr(img, +w, +h, false, s === "eng" ? undefined : s)).replace(/\s+/g, " ").trim(); }
  catch (e) { out[s] = "ERROR " + e.message; }
  out._loads_after[s] = loads.slice();
}
console.log(JSON.stringify(out));
