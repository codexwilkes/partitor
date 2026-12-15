// SPDX-License-Identifier: AGPL-3.0-or-later
// Copyright (C) 2026 Nathan Wilkes
// Read one gray image (raw bytes, 1 byte a pixel) with the WebAssembly Tesseract of dist/ in each
// of the language sets given, as the engine does through ocr-bridge.js (test_browser_node.py).
//   node node-ocr-langs.mjs DIST RAW WIDTH HEIGHT LANGS...      (LANGS: eng, eng+deu, ...)
// It prints one JSON object {langs: text}.
import { createRequire } from "node:module";
import fs from "node:fs";
import path from "node:path";

const [dist, raw, w, h, ...sets] = process.argv.slice(2);
const req = createRequire(path.resolve(dist) + "/");
const { setupOcr } = req("./ocr-bridge.js");
const data = {};
for (const l of ["eng", "deu", "lat", "ita", "fra"]) {
  const f = path.join(dist, `${l}.traineddata`);
  if (fs.existsSync(f)) data[l] = new Uint8Array(fs.readFileSync(f));
}
await setupOcr(req("./tesseract-core-simd.js"), data);
const img = new Uint8Array(fs.readFileSync(raw));
const out = { _langs: globalThis.partitorOcrLangs() };
for (const s of sets) out[s] = String(globalThis.partitorOcr(img, +w, +h, false, s === "eng" ? undefined : s)).replace(/\s+/g, " ").trim();
console.log(JSON.stringify(out));
