// SPDX-License-Identifier: AGPL-3.0-or-later
// Copyright (C) 2026 Nathan Wilkes and partitor contributors
// The journal of a command (worker.js; platforms/browser/README.md, "Resume after a reload").
// The library is in IndexedDB (IDBFS), and the worker can write it there only when a command ends:
// a question holds the worker in Atomics.wait, and IDBFS writes are asynchronous. So during a
// command the worker adds each changed file of the library to one file of the origin private file
// system, whose sync access handle writes at once. A point ends with a manifest: the paths of
// all files and folders then. After a reload, the last complete point is put back.
// Record: u32 (little-endian) length of the header, the header (JSON; n = length of the data),
// the data. Headers: {t: "f", p: path} a file, {t: "m", files, dirs, label} the end of a point.
// test_browser_pack.py runs these functions in Node with a small file system of its own.
"use strict";
const J_ENC = new TextEncoder(), J_DEC = new TextDecoder();

// journalRecord(head, data) -> the bytes of one record.
function journalRecord(head, data) {
  const h = J_ENC.encode(JSON.stringify({...head, n: data ? data.length : 0}));
  const out = new Uint8Array(4 + h.length + (data ? data.length : 0));
  new DataView(out.buffer).setUint32(0, h.length, true);
  out.set(h, 4);
  if (data) out.set(data, 4 + h.length);
  return out;
}
// readJournal(bytes) -> {files: {path: bytes}, manifest} at the last complete point, or null.
// A record cut short (the page closed while it was written) ends the journal there.
function readJournal(bytes) {
  const v = new DataView(bytes.buffer, bytes.byteOffset, bytes.byteLength);
  let at = 0, files = {}, pending = {}, done = null;
  while (at + 4 <= bytes.length) {
    const hl = v.getUint32(at, true);
    if (at + 4 + hl > bytes.length) break;
    let h;
    try { h = JSON.parse(J_DEC.decode(bytes.subarray(at + 4, at + 4 + hl))); } catch (e) { break; }
    const end = at + 4 + hl + (h.n || 0);
    if (end > bytes.length) break;
    if (h.t === "f") pending[h.p] = bytes.slice(at + 4 + hl, end);
    else if (h.t === "m") { Object.assign(files, pending); pending = {}; done = {files: {...files}, manifest: h}; }
    else break;
    at = end;
  }
  return done;
}
// scanTree(FS, root) -> {files: {path: "mtime:size"}, dirs: [path]} under root (Emscripten FS).
function scanTree(FS, root) {
  const files = {}, dirs = [];
  const walk = d => {
    for (const n of FS.readdir(d)) {
      if (n === "." || n === "..") continue;
      const p = `${d}/${n}`, st = FS.stat(p);
      if (FS.isDir(st.mode)) { dirs.push(p); walk(p); } else files[p] = `${+st.mtime}:${st.size}`;
    }
  };
  walk(root);
  return {files, dirs};
}
// journalPoint(FS, root, known, label) -> the records of one point: each file that changed since
// `known` (updated here), then the manifest.
function journalPoint(FS, root, known, label) {
  const now = scanTree(FS, root), recs = [];
  for (const [p, sig] of Object.entries(now.files)) {
    if (known[p] === sig) continue;
    recs.push(journalRecord({t: "f", p}, FS.readFile(p)));
    known[p] = sig;
  }
  recs.push(journalRecord({t: "m", files: Object.keys(now.files), dirs: now.dirs, label}));
  return recs;
}
// restoreJournal(FS, root, j) -> the number of files written: the tree under root becomes the
// one of the manifest (files and folders it does not list go; a renamed folder moves).
function restoreJournal(FS, root, j) {
  const keep = new Set(j.manifest.files), want = new Set(j.manifest.dirs), now = scanTree(FS, root);
  for (const p of Object.keys(now.files)) if (!keep.has(p)) FS.unlink(p);
  for (const d of j.manifest.dirs) FS.mkdirTree(d);
  let n = 0;
  for (const p of j.manifest.files) if (j.files[p]) { FS.writeFile(p, j.files[p]); n++; }
  for (const d of now.dirs.sort((a, b) => b.length - a.length)) {
    if (!want.has(d)) { try { FS.rmdir(d); } catch (e) { /* not empty: it keeps a listed file */ } }
  }
  return n;
}
if (typeof module !== "undefined") module.exports = { journalRecord, readJournal, scanTree, journalPoint, restoreJournal };
