#!/usr/bin/env bash
# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Nathan Wilkes and partitor contributors
#
# deploy-browser.sh [--dry-run] [--allow-dirty]: build platforms/browser/dist/ and upload it to a
# Cloudflare Pages project (Direct Upload with Wrangler). For a private test site only: put the
# project behind Cloudflare Access before the first upload (platforms/browser/README.md).
#
# Needs CLOUDFLARE_API_TOKEN, CLOUDFLARE_ACCOUNT_ID and CF_BROWSER_PROJECT. Each comes from the
# environment, or from .local/browser-deploy.env (git-ignored, mode 0600; BROWSER_ENV_FILE names
# another file). The file is read, never sourced. The script never prints the values.
# The working tree must be clean, so that dist/SOURCE.txt names the commit that runs
# (--allow-dirty uploads a tree with local changes).
# Wrangler: WRANGLER (a wrangler program), else npx with the pinned version below. Node 22.12 or
# later. --dry-run checks the settings and prints the commands; it builds and uploads nothing.
# Exit codes: 0 ok; 1 a check or a step failed; 2 bad option.
set -euo pipefail

WRANGLER_VERSION=4.166.0
here="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
root="$(cd "$here/../.." && pwd)"

dry=0
dirty_ok=0
for a in "$@"; do
  case "$a" in
    --dry-run) dry=1 ;;
    --allow-dirty) dirty_ok=1 ;;
    -h|--help) sed -n '5,16p' "${BASH_SOURCE[0]}" | sed 's/^# \{0,1\}//'; exit 0 ;;
    *) echo "deploy-browser: unknown option: $a" >&2; exit 2 ;;
  esac
done

env_file="${BROWSER_ENV_FILE:-$root/.local/browser-deploy.env}"
if [[ -f "$env_file" ]]; then
  mode="$(stat -c %a "$env_file")"
  if (( 8#$mode & 8#077 )); then
    echo "deploy-browser: $env_file has mode $mode; other users can read it. Run: chmod 600 $env_file" >&2
    exit 1
  fi
fi

# Read a variable from the env file without sourcing it (no code runs).
from_file() {
  local name="$1" line
  [[ -f "$env_file" ]] || return 1
  line="$(grep -E "^${name}=" "$env_file" | tail -n 1)" || return 1
  line="${line#*=}"; line="${line%\"}"; line="${line#\"}"
  printf '%s' "$line"
}
missing=()
for v in CLOUDFLARE_API_TOKEN CLOUDFLARE_ACCOUNT_ID CF_BROWSER_PROJECT; do
  if [[ -z "${!v:-}" ]]; then
    val="$(from_file "$v" || true)"
    if [[ -n "$val" ]]; then export "${v}=${val}"; else missing+=("$v"); fi
  fi
done
if ((${#missing[@]})); then
  echo "deploy-browser: missing required variable(s): ${missing[*]}" >&2
  echo "deploy-browser: set them in the environment or in $env_file (platforms/browser/README.md)." >&2
  exit 1
fi
if [[ ! "$CF_BROWSER_PROJECT" =~ ^[a-z0-9][a-z0-9-]{0,57}$ ]]; then
  echo "deploy-browser: CF_BROWSER_PROJECT is not a Pages project name (a-z, 0-9, -)." >&2
  exit 1
fi

commit="$(git -C "$root" rev-parse HEAD)"
changes="$(git -C "$root" status --porcelain)"
dirty=false
if [[ -n "$changes" ]]; then
  if ((dirty_ok)); then
    dirty=true
    echo "deploy-browser: the working tree has local changes; dist/SOURCE.txt will say so." >&2
  else
    echo "deploy-browser: the working tree has local changes. Commit them, or give --allow-dirty." >&2
    exit 1
  fi
fi

if [[ -n "${WRANGLER:-}" ]]; then wrangler=("$WRANGLER"); else wrangler=(npx --yes "wrangler@$WRANGLER_VERSION"); fi
build=("${PYTHON:-python3}" "$here/build-browser.py")
deploy=("${wrangler[@]}" pages deploy "$here/dist" --project-name "$CF_BROWSER_PROJECT" --branch main
        --commit-hash "$commit" --commit-dirty="$dirty")
if ((dry)); then
  echo "deploy-browser: dry run. Would run:"
  echo "  ${build[*]}"
  echo "  ${deploy[*]}"
  exit 0
fi

node_ver="$(node --version 2>/dev/null || true)"
if [[ ! "$node_ver" =~ ^v([0-9]+)\.([0-9]+) ]] ||
   (( BASH_REMATCH[1] < 22 || (BASH_REMATCH[1] == 22 && BASH_REMATCH[2] < 12) )); then
  echo "deploy-browser: Wrangler needs Node 22.12 or later; node gives: ${node_ver:-nothing}." >&2
  exit 1
fi

"${build[@]}"
for f in _headers _redirects build.json SOURCE.txt; do
  if [[ ! -f "$here/dist/$f" ]]; then
    echo "deploy-browser: dist/$f is missing after the build." >&2
    exit 1
  fi
done
"${deploy[@]}"
echo "deploy-browser: uploaded. Open the address that Wrangler gave in a private window: Access must ask for a log-in."
