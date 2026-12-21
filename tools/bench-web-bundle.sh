#!/usr/bin/env bash
# shellcheck shell=bash
# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Nathan Wilkes
#
# Packs what tools/bench-web.sh needs into one .tgz, to run it on a computer that has no clone
# of the repository (a server): the built web files (platforms/browser/dist/), the Node runner
# and tools/bench-web.sh. Needs `python3 platforms/browser/build-browser.py` first.
# Usage: tools/bench-web-bundle.sh OUT.tgz
# On the other computer: `tar xzf OUT.tgz --one-top-level=webbench`, then
#   bash webbench/bench-web.sh /path/to/SCAN.pdf
# The bundle holds the engine of the working tree at the time of the build: build the web files
# from the version that the other computer runs (the header of the output names the version).
# Exit codes: 0 ok; 1 no web files; 2 usage error.
set -euo pipefail

[[ $# -eq 1 && "$1" != -* ]] || { echo "usage: bench-web-bundle.sh OUT.tgz" >&2; exit 2; }
out="$1"
root="$(dirname "$(dirname "$(realpath -- "${BASH_SOURCE[0]}")")")"
browser="$root/platforms/browser"
[[ -f "$browser/dist/build.json" ]] || { echo "bench-web-bundle: no web files: $browser/dist (run: python3 platforms/browser/build-browser.py)" >&2; exit 1; }
for f in tools/bench-web.sh platforms/browser/tests/node-run.mjs platforms/browser/tests/site-pyc.mjs; do
  [[ -f "$root/$f" ]] || { echo "bench-web-bundle: missing $f" >&2; exit 1; }
done
out="$(realpath -m -- "$out")"
tar czf "$out" -C "$root/tools" bench-web.sh -C "$browser/tests" node-run.mjs site-pyc.mjs -C "$browser" dist
echo "wrote $out ($(du -h -- "$out" | cut -f1)), web $(sed -n 's/.*"version": *"\([^"]*\)".*/\1/p' "$browser/dist/build.json" | head -n 1)"
