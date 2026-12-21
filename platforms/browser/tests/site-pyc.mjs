// SPDX-License-Identifier: AGPL-3.0-or-later
// Copyright (C) 2026 Nathan Wilkes
// The Node tests unpack site-pyc.zip of dist/ as web/worker.js does (after loadPackage, before the first import):
//   unpackSitePyc(py, dist, {zip, build}) -> "unpacked", or "skipped: <reason>" (no archive, or another Python than
//   build.json names). zip and build default to dist/site-pyc.zip and dist/build.json (the tests may give others).
import fs from "node:fs";
import path from "node:path";

export function unpackSitePyc(py, dist, opts = {}) {
  const zip = opts.zip || path.join(dist, "site-pyc.zip");
  if (!fs.existsSync(zip)) return "skipped: no site-pyc.zip";
  const build = JSON.parse(fs.readFileSync(opts.build || path.join(dist, "build.json"), "utf8"));
  if (!build.python) return "skipped: build.json names no Python";
  const run = py.runPython("import sys; sys.version.split()[0] + ' ' + sys.implementation.cache_tag").split(" ");
  if (build.python !== run[0] || build.pyc_tag !== run[1]) return `skipped: compiled for ${build.python} ${build.pyc_tag}, running ${run[0]} ${run[1]}`;
  py.unpackArchive(new Uint8Array(fs.readFileSync(zip)), "zip", { extractDir: "/" });
  return "unpacked";
}
