// SPDX-License-Identifier: AGPL-3.0-or-later
// Copyright (C) 2026 Nathan Wilkes and partitor contributors
// Synchronous OCR for the engine (partitor_browser.pack.ocr_runner). Runs in the Web Worker
// (worker.js) or in Node (tests). setupOcr(TesseractCore, trainedData, opts) loads the
// WebAssembly Tesseract of tesseract.js-core and sets three globals:
//   partitorOcr(bytes, width, height, digits) -> text of one line (gray image, 1 byte a pixel)
//   partitorOcrVersion() -> the Tesseract version     partitorOcrStats() -> {calls, ms}
// The settings are those of the tesseract program on Linux (vision.ocr_line): page segmentation
// mode 7 (one line) and, for bar numbers, the whitelist 0-9.
"use strict";
async function setupOcr(TesseractCore, trained, opts = {}) {
  const M = await TesseractCore(opts);
  M.FS.writeFile("/eng.traineddata", trained);
  const api = new M.TessBaseAPI();
  if (api.Init("/", "eng") !== 0) throw new Error("tesseract: Init failed (eng.traineddata)");
  let calls = 0, ms = 0;
  globalThis.partitorOcrVersion = () => String(api.Version());
  globalThis.partitorOcrStats = () => ({calls, ms: Math.round(ms)});
  globalThis.partitorOcr = (bytes, w, h, digits) => {
    const t = performance.now();
    const p = M._malloc(bytes.length);
    try {
      M.HEAPU8.set(bytes, p);
      api.SetVariable("tessedit_char_whitelist", digits ? "0123456789" : "");
      api.SetPageSegMode(7);                    // PSM_SINGLE_LINE, as --psm 7
      api.SetImage(p, w, h, 1, w);              // 1 byte a pixel, w bytes a row
      return api.GetUTF8Text();
    } finally { api.Clear(); M._free(p); calls++; ms += performance.now() - t; }
  };
}
if (typeof module !== "undefined") module.exports = { setupOcr };
