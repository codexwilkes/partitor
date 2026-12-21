#!/usr/bin/env bash
# shellcheck shell=bash
# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Nathan Wilkes
#
# Speed of the page analysis: wall time of `partitor-engine detect SCAN.pdf` on this computer.
# Usage: tools/bench-detect.sh [--jobs N] [--runs N] SCAN.pdf
#   --jobs N   analysis jobs (default 1: the web app runs one job, so 1 compares with it)
#   --runs N   number of runs (default 2)
# Output: lines that start with "# " (date, host, cpu, cores, engine, version, scan, jobs,
# load), then one tab-separated row per run, then the median:
#   version  cpu  scan-sha256  jobs  run  seconds
#   median: 136.2 s
# Every run starts with an empty cache (PARTITOR_CACHE=0) and `--force`, and writes to a
# temporary folder that the script removes. The engine does not run as root: as root, use
#   runuser -u partitor -- bash tools/bench-detect.sh SCAN.pdf
# The install folder is the parent of tools/; PARTITOR_ROOT overrides it (a copy of the script
# outside the install, for example in /tmp).
# Compare only figures of the same partitor version, the same scan and the same jobs. Start
# with a load below 1.5 (the header shows it). The scan stays outside the repository.
# Exit codes: 0 ok; 1 no venv or engine, run as root, or an engine run failed; 2 usage error.
set -euo pipefail
export LC_ALL=C                       # EPOCHREALTIME and awk need a decimal point

usage() { echo "usage: bench-detect.sh [--jobs N] [--runs N] SCAN.pdf   (N: a positive integer)" >&2; exit 2; }

jobs=1
runs=2
pdf=""
while (($#)); do
  case "$1" in
    --jobs|--runs)
      (($# >= 2)) && [[ "$2" =~ ^[1-9][0-9]*$ ]] || usage
      if [[ "$1" == "--jobs" ]]; then jobs="$2"; else runs="$2"; fi
      shift 2 ;;
    -*) usage ;;
    *) [[ -z "$pdf" ]] || usage; pdf="$1"; shift ;;
  esac
done
[[ -n "$pdf" ]] || usage
[[ -f "$pdf" ]] || { echo "bench-detect: no such file: $pdf" >&2; exit 2; }

root="${PARTITOR_ROOT:-$(dirname "$(dirname "$(realpath -- "${BASH_SOURCE[0]}")")")}"
py="$root/venv/bin/python"
engine="$root/lib/partitor-engine"
[[ -x "$py" ]] || { echo "bench-detect: no venv python: $py" >&2; exit 1; }
[[ -f "$engine" ]] || { echo "bench-detect: no engine: $engine" >&2; exit 1; }
[[ "$(id -u)" -ne 0 ]] || { echo "bench-detect: the engine does not run as root. Use: runuser -u partitor -- bash $0 ..." >&2; exit 1; }

work="$(mktemp -d "${TMPDIR:-/tmp}/bench-detect.XXXXXX")"
trap 'rm -rf "$work"' EXIT

version="$("$py" "$engine" --version 2>&1 | head -n 1)"
cpu="$(lscpu 2>/dev/null | sed -n 's/^Model name: *//p' | head -n 1)"
cpu="${cpu:-unknown}"
sha="$(sha256sum -- "$pdf" | cut -c1-16)"
echo "# date: $(date -Is)"
echo "# host: $(hostname -s)"
echo "# cpu: $cpu"
echo "# cores: $(nproc)"
echo "# engine: $py $engine"
echo "# version: $version"
echo "# scan: $(basename -- "$pdf") sha256 $sha"
echo "# jobs: $jobs"
echo "# load: $(cut -d' ' -f1-3 /proc/loadavg)"

times=()
for ((i = 1; i <= runs; i++)); do
  t0="$EPOCHREALTIME"
  rc=0
  PARTITOR_CACHE=0 PARTITOR_JOBS="$jobs" "$py" "$engine" detect "$pdf" --out "$work/out-$i" --force --jobs "$jobs" \
    >"$work/log-$i" 2>&1 || rc=$?
  t1="$EPOCHREALTIME"
  if ((rc != 0)); then
    echo "bench-detect: run $i failed (exit $rc); last lines:" >&2
    tail -n 5 "$work/log-$i" >&2
    exit 1
  fi
  t="$(awk -v a="$t0" -v b="$t1" 'BEGIN { printf "%.1f", b - a }')"
  times+=("$t")
  printf '%s\t%s\t%s\t%s\t%s\t%s\n' "$version" "$cpu" "$sha" "$jobs" "$i" "$t"
done
median="$(printf '%s\n' "${times[@]}" | sort -n | awk '{ v[NR] = $1 }
  END { if (NR % 2) printf "%.1f", v[(NR + 1) / 2]; else printf "%.1f", (v[NR / 2] + v[NR / 2 + 1]) / 2 }')"
echo "median: $median s"
