#!/usr/bin/env bash
# shellcheck shell=bash
# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Nathan Wilkes
#
# Speed of the web engine without a browser: wall time of `detect SCAN.pdf` in Node with
# Pyodide (platforms/browser/tests/node-run.mjs), one run after the other, with one worker (one core)
# or with two, as the web app on a large computer.
# Usage: tools/bench-web.sh [--node PATH] [--runs N] [--workers 1|2] SCAN.pdf
#   --node PATH  the node program (default: `node` when it is version 20 or later, else the
#                official Node 20 for x86-64 Linux, downloaded to ${BENCH_WEB_NODE_DIR:-/tmp/bench-web-node}
#                and checked against the sha256 list of nodejs.org; BENCH_WEB_NO_DOWNLOAD=1 forbids it)
#   --runs N     number of runs (default 3)
#   --workers N  1 (default) or 2. With 2, the start-up holds the start of both workers, and a run in which
#                the helper analysed no page is a failed run. The scan needs 3 pages or more: with fewer, the
#                engine uses one worker. PARTITOR_TWO=ready in the environment does the same; the option wins.
# Output: lines that start with "# " (date, host, cpu, cores, node, web version, workers, scan, load), one
# "# run" line per run with the start-up and the whole process (and, with two workers, the pages that the
# helper did), then one tab-separated row per run in the shape of bench-detect.sh (the workers in the place
# of the jobs), then the median of `detect` (whole process minus start-up):
#   web VERSION  cpu  scan-sha256  workers  run  seconds
#   median: 170.3 s
# Run it from the repository (needs `python3 platforms/browser/build-browser.py` first), or from
# a bundle that tools/bench-web-bundle.sh made (dist/ and the *.mjs files next to this file).
# Use a scan outside the repository. Compare only figures of the same partitor version, the
# same scan and the same workers, and start with a load below 1.5. Exit codes: 0 ok; 1 no node, no web
# files or a run failed; 2 usage error.
set -euo pipefail
export LC_ALL=C                       # EPOCHREALTIME and awk need a decimal point

NODE_VERSION="20.20.2"

usage() { echo "usage: bench-web.sh [--node PATH] [--runs N] [--workers 1|2] SCAN.pdf   (N: a positive integer)" >&2; exit 2; }

node=""
runs=3
workers=""
pdf=""
while (($#)); do
  case "$1" in
    --node) (($# >= 2)) || usage; node="$2"; shift 2 ;;
    --runs)
      (($# >= 2)) && [[ "$2" =~ ^[1-9][0-9]*$ ]] || usage
      runs="$2"; shift 2 ;;
    --workers) (($# >= 2)) && [[ "$2" == [12] ]] || usage; workers="$2"; shift 2 ;;
    -*) usage ;;
    *) [[ -z "$pdf" ]] || usage; pdf="$1"; shift ;;
  esac
done
[[ -n "$pdf" ]] || usage
[[ -f "$pdf" ]] || { echo "bench-web: no such file: $pdf" >&2; exit 2; }

# node-run.mjs reads PARTITOR_TWO: empty is one worker, "ready" two, with the helper loaded before the command
case "$workers" in
  1) export PARTITOR_TWO="" ;;
  2) export PARTITOR_TWO=ready ;;
  *) if [[ -n "${PARTITOR_TWO:-}" ]]; then workers=2; else workers=1; fi ;;
esac

here="$(dirname "$(realpath -- "${BASH_SOURCE[0]}")")"
if [[ -f "$here/dist/build.json" ]]; then            # a bundle
  dist="$here/dist"
  runner="$here/node-run.mjs"
else                                                  # the repository
  root="$(dirname "$here")"
  dist="$root/platforms/browser/dist"
  runner="$root/platforms/browser/tests/node-run.mjs"
fi
[[ -f "$dist/build.json" ]] || { echo "bench-web: no web files: $dist (run: python3 platforms/browser/build-browser.py)" >&2; exit 1; }
[[ -f "$runner" ]] || { echo "bench-web: no runner: $runner" >&2; exit 1; }

node_major() { "$1" --version 2>/dev/null | sed -n 's/^v\([0-9]*\)\..*/\1/p'; }

if [[ -z "$node" ]]; then
  if command -v node >/dev/null && [[ "$(node_major node)" -ge 20 ]] 2>/dev/null; then
    node="$(command -v node)"
  else
    dir="${BENCH_WEB_NODE_DIR:-/tmp/bench-web-node}"
    node="$dir/node-v$NODE_VERSION-linux-x64/bin/node"
    if [[ ! -x "$node" ]]; then
      [[ "${BENCH_WEB_NO_DOWNLOAD:-}" != 1 ]] || { echo "bench-web: no node 20 or later, and BENCH_WEB_NO_DOWNLOAD=1" >&2; exit 1; }
      [[ "$(uname -m)" == x86_64 && "$(uname -s)" == Linux ]] || { echo "bench-web: no node 20 or later; the download is for x86-64 Linux only (use --node)" >&2; exit 1; }
      tarball="node-v$NODE_VERSION-linux-x64.tar.xz"
      base="https://nodejs.org/dist/v$NODE_VERSION"
      mkdir -p "$dir"
      echo "bench-web: downloading $tarball to $dir" >&2
      if command -v curl >/dev/null; then
        curl -fsSL -o "$dir/$tarball" "$base/$tarball" && curl -fsSL -o "$dir/SHASUMS256.txt" "$base/SHASUMS256.txt"
      else
        wget -q -O "$dir/$tarball" "$base/$tarball" && wget -q -O "$dir/SHASUMS256.txt" "$base/SHASUMS256.txt"
      fi || { echo "bench-web: download failed (use --node)" >&2; exit 1; }
      (cd "$dir" && grep -F " $tarball" SHASUMS256.txt | sha256sum -c - >/dev/null) \
        || { echo "bench-web: the sha256 of $tarball does not match" >&2; rm -f "$dir/$tarball"; exit 1; }
      tar -xJf "$dir/$tarball" -C "$dir"
    fi
  fi
fi
[[ -x "$node" ]] || { echo "bench-web: no node: $node" >&2; exit 1; }

work="$(mktemp -d "${TMPDIR:-/tmp}/bench-web.XXXXXX")"
trap 'rm -rf "$work"' EXIT
cp -- "$pdf" "$work/scan.pdf"

run() { "$node" "$runner" "$dist" "$dist/engine.zip" "$work" "$@" >"$work/log" 2>&1 || { echo "bench-web: a run failed; last lines:" >&2; tail -n 8 "$work/log" >&2; exit 1; }; }
secs() { awk -v a="$1" -v b="$2" 'BEGIN { printf "%.1f", b - a }'; }

web="$(sed -n 's/.*"version": *"\([^"]*\)".*/\1/p' "$dist/build.json" | head -n 1)"
kernels="$(sed -n 's/.*"kernels": *\([a-z]*\).*/\1/p' "$dist/build.json" | head -n 1)"
# the kernels of this run, not only of the build: node-run.mjs loads none with PARTITOR_KERNELS=off
if [[ "$kernels" == true && -n "${PARTITOR_KERNELS:-}" ]]; then kernels="$PARTITOR_KERNELS"; fi
cpu="$(lscpu 2>/dev/null | sed -n 's/^Model name: *//p' | head -n 1)"
cpu="${cpu:-unknown}"
sha="$(sha256sum -- "$pdf" | cut -c1-16)"
echo "# date: $(date -Is)"
echo "# host: $(hostname -s)"
echo "# cpu: $cpu"
echo "# cores: $(nproc)"
echo "# node: $("$node" --version)"
echo "# web: $web, kernels $kernels"
echo "# workers: $workers"
echo "# scan: $(basename -- "$pdf") sha256 $sha"
echo "# load: $(cut -d' ' -f1-3 /proc/loadavg)"

times=()
for ((i = 1; i <= runs; i++)); do
  t0="$EPOCHREALTIME"; run --version; t1="$EPOCHREALTIME"
  start="$(secs "$t0" "$t1")"
  rm -rf "$work/out"
  t0="$EPOCHREALTIME"; run detect /work/scan.pdf --out /work/out --force; t1="$EPOCHREALTIME"
  total="$(secs "$t0" "$t1")"
  note=""
  if ((workers == 2)); then           # a helper that did nothing: the time would be the one of one worker
    helped="$(sed -n 's/^HELPER \[\(.*\)\]$/\1/p' "$work/log" | tail -n 1)"
    if [[ -z "$helped" ]]; then
      echo "bench-web: two workers, but the helper analysed no page, so this is not a time of two workers. With fewer than 3 pages, or without kernels, the engine uses one worker by design (use --workers 1)." >&2
      grep -E '^(helper: |\[helper\] )' "$work/log" >&2 || true
      exit 1
    fi
    note=", helper pages $helped"
  fi
  d="$(awk -v a="$start" -v b="$total" 'BEGIN { printf "%.1f", b - a }')"
  times+=("$d")
  echo "# run $i: start-up $start s, whole process $total s$note"
  printf 'web %s\t%s\t%s\t%s\t%s\t%s\n' "$web" "$cpu" "$sha" "$workers" "$i" "$d"
done
median="$(printf '%s\n' "${times[@]}" | sort -n | awk '{ v[NR] = $1 }
  END { if (NR % 2) printf "%.1f", v[(NR + 1) / 2]; else printf "%.1f", (v[NR / 2] + v[NR / 2 + 1]) / 2 }')"
echo "median: $median s"
