#!/usr/bin/env bash
# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Nathan Wilkes
#
# deploy-browser.sh [--dry-run] [--allow-dirty] [--ref TAG]: build platforms/browser/dist/ and
# upload it to a Cloudflare Pages project (Direct Upload with Wrangler). Put the project behind
# Cloudflare Access before the first upload (docs/BROWSER-DEPLOY.md).
#
# Needs CLOUDFLARE_API_TOKEN, CLOUDFLARE_ACCOUNT_ID and CF_BROWSER_PROJECT. Each comes from the
# environment, or from .local/browser-deploy.env (git-ignored, mode 0600; BROWSER_ENV_FILE names
# another file). The file is read, never sourced. The script never prints the values.
# The working tree must be clean, so that dist/SOURCE.txt names the commit that runs
# (--allow-dirty uploads a tree with local changes).
# --ref TAG builds an annotated tag in a temporary git worktree; the working tree is not used.
# The public project (CF_BROWSER_PUBLIC, default partitor-app) takes only --ref with a tag whose
# commit passed CI: a run of workflow ci.yml whose required jobs all passed (gh run list, gh api;
# a job with "best effort" in its name is not required, as in release.yml). It needs no GitHub release.
# Wrangler: WRANGLER (a wrangler program), else the locked copy: npm ci of deploy/package-lock.json
# once into ~/.cache/partitor-deploy (PARTITOR_DEPLOY_CACHE), checked for the version below. Node
# 22.12 or later: the node on PATH, else the oldest such Node of nvm (NVM_DIR, default ~/.nvm).
# --dry-run checks the settings and Node, and prints the commands; it builds and uploads nothing.
# Exit codes: 0 ok; 1 a check or a step failed; 2 bad option.
set -euo pipefail

WRANGLER_VERSION=4.166.0
here="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
root="$(cd "$here/../.." && pwd)"

dry=0
dirty_ok=0
ref=""
while (($#)); do
  case "$1" in
    --dry-run) dry=1 ;;
    --allow-dirty) dirty_ok=1 ;;
    --ref)
      if (($# < 2)) || [[ -z "$2" || "$2" == -* ]]; then
        echo "deploy-browser: --ref needs a tag." >&2; exit 2
      fi
      ref="$2"; shift ;;
    -h|--help) sed -n '5,/^set /p' "${BASH_SOURCE[0]}" | sed '$d;s/^# \{0,1\}//'; exit 0 ;;
    *) echo "deploy-browser: unknown option: $1" >&2; exit 2 ;;
  esac
  shift
done
if [[ -n "$ref" && ! "$ref" =~ ^[0-9A-Za-z][0-9A-Za-z._-]*$ ]]; then
  echo "deploy-browser: --ref takes a tag name (letters, digits, '.', '_', '-')." >&2
  exit 2
fi
if [[ -n "$ref" ]] && ((dirty_ok)); then
  echo "deploy-browser: --allow-dirty does not go with --ref (a tag has no local changes)." >&2
  exit 2
fi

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
  echo "deploy-browser: set them in the environment or in $env_file (docs/BROWSER-DEPLOY.md)." >&2
  exit 1
fi
if [[ ! "$CF_BROWSER_PROJECT" =~ ^[a-z0-9][a-z0-9-]{0,57}$ ]]; then
  echo "deploy-browser: CF_BROWSER_PROJECT is not a Pages project name (a-z, 0-9, -)." >&2
  exit 1
fi
public="${CF_BROWSER_PUBLIC:-$(from_file CF_BROWSER_PUBLIC || true)}"
public="${public:-partitor-app}"

dirty=false
if [[ -n "$ref" ]]; then
  if [[ "$(git -C "$root" cat-file -t "refs/tags/$ref" 2>/dev/null)" != tag ]]; then
    echo "deploy-browser: $ref is not an annotated tag of this repository." >&2
    exit 1
  fi
  commit="$(git -C "$root" rev-parse "refs/tags/$ref^{commit}")"
else
  commit="$(git -C "$root" rev-parse HEAD)"
fi
if [[ "$CF_BROWSER_PROJECT" == "$public" ]]; then
  if [[ -z "$ref" ]]; then
    echo "deploy-browser: $public is the public project; it takes a tag only (--ref TAG)." >&2
    exit 1
  fi
  if ! command -v gh > /dev/null; then
    echo "deploy-browser: the public project needs gh, to check that $ref passed CI." >&2
    exit 1
  fi
  # A run passes when every required job passed. A job with "best effort" in its name (the macOS
  # tests) is not required, as in release.yml: the run may still be busy with it, or it may fail.
  passed=0
  runs="$(cd "$root" && gh run list --workflow ci.yml --commit "$commit" --limit 20 --json databaseId \
            --jq '.[].databaseId' 2> /dev/null || true)"
  for run in $runs; do
    [[ "$run" =~ ^[0-9]+$ ]] || continue
    jobs="$(cd "$root" && gh api "repos/{owner}/{repo}/actions/runs/$run/jobs?filter=latest&per_page=100" \
              --jq '.jobs[] | [.name, .conclusion // ""] | @tsv' 2> /dev/null || true)"
    required=0 bad=0
    while IFS=$'\t' read -r name result; do
      [[ -n "$name" && "$name" != *"best effort"* ]] || continue
      required=$((required + 1))
      [[ "$result" == success ]] || bad=1
    done <<< "$jobs"
    if (( required > 0 && bad == 0 )); then
      passed=1
      break
    fi
  done
  if (( ! passed )); then
    echo "deploy-browser: no CI run found whose required jobs all passed, for the commit of $ref" \
         "(docs/RELEASING.md)." >&2
    exit 1
  fi
fi

changes=""
[[ -n "$ref" ]] || changes="$(git -C "$root" status --porcelain)"
if [[ -n "$changes" ]]; then
  if ((dirty_ok)); then
    dirty=true
    echo "deploy-browser: the working tree has local changes; dist/SOURCE.txt will say so." >&2
  else
    echo "deploy-browser: the working tree has local changes. Commit them, or give --allow-dirty." >&2
    exit 1
  fi
fi

lock="$here/deploy/package-lock.json"
install=""                    # the folder of the locked Wrangler; empty with WRANGLER
if [[ -n "${WRANGLER:-}" ]]; then
  wrangler=("$WRANGLER")
else
  if [[ ! -f "$lock" || ! -f "$here/deploy/package.json" ]]; then
    echo "deploy-browser: $lock or its package.json is missing." >&2
    exit 1
  fi
  sum="$(sha256sum "$lock" | cut -c1-12)"
  install="${PARTITOR_DEPLOY_CACHE:-${XDG_CACHE_HOME:-$HOME/.cache}/partitor-deploy}/wrangler-$sum"
  wrangler=("$install/node_modules/.bin/wrangler")
fi
src="$here"
if [[ -n "$ref" ]]; then
  src="${TMPDIR:-/tmp}/partitor-deploy-$ref-$$/platforms/browser"
fi
build=("${PYTHON:-python3}" "$src/build-browser.py")
deploy=("${wrangler[@]}" pages deploy "$src/dist" --project-name "$CF_BROWSER_PROJECT" --branch main
        --commit-hash "$commit" --commit-dirty="$dirty")
# Node: the node on PATH, else the oldest Node of nvm that is 22.12 or later (NVM_DIR, default ~/.nvm).
# Checked before the dry run, so that a dry run that passes is not followed by a deploy that stops here.
node_ok() {
  [[ "$1" =~ ^v([0-9]+)\.([0-9]+) ]] &&
    (( BASH_REMATCH[1] > 22 || (BASH_REMATCH[1] == 22 && BASH_REMATCH[2] >= 12) ))
}
node_ver="$(node --version 2>/dev/null || true)"
if ! node_ok "$node_ver"; then
  nvm_node=""
  nvm_ver=""
  for n in "${NVM_DIR:-$HOME/.nvm}"/versions/node/v*/bin/node; do
    [[ -x "$n" ]] || continue
    v="$("$n" --version 2>/dev/null || true)"
    node_ok "$v" || continue
    if [[ -z "$nvm_ver" || "$(printf '%s\n%s\n' "$nvm_ver" "$v" | sort -V | head -n 1)" == "$v" ]]; then
      nvm_node="$n"
      nvm_ver="$v"
    fi
  done
  if [[ -z "$nvm_node" ]]; then
    echo "deploy-browser: Wrangler needs Node 22.12 or later; node gives: ${node_ver:-nothing}. Install one, for example with nvm install 22." >&2
    exit 1
  fi
  echo "deploy-browser: node gives ${node_ver:-nothing}; using Node $nvm_ver of nvm."
  PATH="$(dirname "$nvm_node"):$PATH"
  export PATH
fi

if ((dry)); then
  echo "deploy-browser: dry run. Would run:"
  [[ -z "$ref" ]] || echo "  git worktree add --detach ${src%/platforms/browser} $ref"
  [[ -z "$install" || -x "${wrangler[0]}" ]] || echo "  npm ci --no-audit --no-fund  (in $install, from $lock)"
  echo "  ${build[*]}"
  echo "  ${deploy[*]}"
  exit 0
fi

if [[ -n "$install" && ! -x "${wrangler[0]}" ]]; then
  rm -rf "$install.tmp"
  mkdir -p "$install.tmp"
  cp "$here/deploy/package.json" "$lock" "$install.tmp/"
  if ! (cd "$install.tmp" && npm ci --no-audit --no-fund); then
    rm -rf "$install.tmp"
    echo "deploy-browser: npm ci of the locked Wrangler failed." >&2
    exit 1
  fi
  rm -rf "$install"
  mv "$install.tmp" "$install"
fi
if [[ -n "$install" ]]; then
  got="$("${wrangler[@]}" --version 2>&1 | tail -n 3 || true)"
  if [[ "$got" != *"$WRANGLER_VERSION"* ]]; then
    echo "deploy-browser: the locked Wrangler is not $WRANGLER_VERSION. It gives: $got" >&2
    exit 1
  fi
fi

if [[ -n "$ref" ]]; then
  wt="${src%/platforms/browser}"
  # shellcheck disable=SC2064  # expand $wt now: the path is fixed
  trap "git -C '$root' worktree remove --force '$wt' 2> /dev/null || rm -rf '$wt'" EXIT
  git -C "$root" worktree add -q --detach "$wt" "refs/tags/$ref^{commit}"
fi
"${build[@]}"
for f in _headers _redirects build.json SOURCE.txt; do
  if [[ ! -f "$src/dist/$f" ]]; then
    echo "deploy-browser: dist/$f is missing after the build." >&2
    exit 1
  fi
done
"${deploy[@]}"
if [[ "$CF_BROWSER_PROJECT" == "$public" ]]; then
  echo "deploy-browser: uploaded. Open the public address in a private window: no log-in, and the page must say Ready."
else
  echo "deploy-browser: uploaded. Open the address that Wrangler gave in a private window: Access must ask for a log-in."
fi
