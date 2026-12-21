// SPDX-License-Identifier: AGPL-3.0-or-later
// Copyright (C) 2026 Nathan Wilkes
// Synchronous OCR for the engine (partitor_browser.pack.ocr_runner). Runs in the Web Worker
// (worker.js) or in Node (tests). setupOcr(TesseractCore, trainedData, opts) loads the
// WebAssembly Tesseract of tesseract.js-core and sets four globals:
//   partitorOcr(bytes, width, height, digits, langs) -> text of one line (gray image, 1 byte a pixel)
//   partitorOcrVersion() -> the Tesseract version     partitorOcrStats() -> {calls, ms}
//   partitorOcrLangs() -> the languages that can be read (always "eng" first)
// trainedData is the bytes of eng.traineddata, or {eng: bytes, deu: bytes, ...}. A language that is not in
// trainedData but in opts.langs (a list, for example ["eng", "deu"]) is loaded on first use by the
// synchronous function opts.loadLang(lang) -> bytes (the worker: a sync XHR on a warm HTTP cache; the
// Node tests: a file read); its bytes go to the Tesseract file system and no copy stays in JS.
// A language that loadLang cannot give is an error of that read only: "tesseract: no data for ...".
// langs (the argument of partitorOcr) is "eng"
// (also when missing) or "eng+deu" as the tesseract program takes -l; each combination is
// loaded once, on first use, and kept. Bar numbers are read in English whatever langs says
// (the engine sends no langs for them). The settings are those of the tesseract program on Linux
// (vision.ocr_line): page segmentation mode 7 (one line) and, for bar numbers, the whitelist 0-9.
"use strict";
async function setupOcr(TesseractCore, trained, opts = {}) {
  const {loadLang, langs: lazy, ...coreOpts} = opts;
  const M = await TesseractCore(coreOpts);
  const data = trained instanceof Uint8Array ? {eng: trained} : trained;
  if (!(data.eng instanceof Uint8Array)) throw new Error("tesseract: eng.traineddata is missing");
  const have = new Set(Object.keys(data));       // the languages in the Tesseract file system
  for (const [lang, bytes] of Object.entries(data)) M.FS.writeFile(`/${lang}.traineddata`, bytes);
  const known = [...new Set([...have, ...(typeof loadLang === "function" && Array.isArray(lazy) ? lazy : [])])];
  const ensure = l => {                          // true when the data of l is in the file system now
    if (have.has(l)) return true;
    if (typeof loadLang !== "function" || !known.includes(l)) return false;
    let bytes;
    try { bytes = loadLang(l); } catch (e) { return false; }
    if (!(bytes instanceof Uint8Array) || !bytes.length) return false;
    M.FS.writeFile(`/${l}.traineddata`, bytes);
    have.add(l);
    return true;
  };
  const apis = new Map();
  const apiFor = langs => {
    let api = apis.get(langs);
    if (!api) {
      if (!langs.split("+").every(ensure)) throw new Error(`tesseract: no data for ${langs}`);
      api = new M.TessBaseAPI();
      if (api.Init("/", langs) !== 0) throw new Error(`tesseract: Init failed (${langs})`);
      apis.set(langs, api);
    }
    return api;
  };
  const eng = apiFor("eng");
  let calls = 0, ms = 0;
  globalThis.partitorOcrVersion = () => String(eng.Version());
  globalThis.partitorOcrStats = () => ({calls, ms: Math.round(ms)});
  globalThis.partitorOcrLangs = () => known.slice().sort((a, b) => (a === "eng" ? -1 : b === "eng" ? 1 : 0));
  globalThis.partitorOcr = (bytes, w, h, digits, langs) => {
    const t = performance.now();
    const api = apiFor(langs || "eng");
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
