#!/usr/bin/env bash
# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Nathan Wilkes
#
# Gate for a change that touches only docs (docs/RELEASING.md, "Gates by kind of change").
# It refuses a change outside README.md, CHANGELOG.md, VERSION, docs/, the README.md of a platform pack
# (platforms/<os>/README.md) and the version line of lib/partitor/__init__.py. It runs the tests that
# read docs and tools/check-repo.sh (about 1 minute).
# CI runs the full suite on every push; a docs-only tag waits for green CI on its commit.
#
# With --page the gate also accepts a change under platforms/browser/web/ and platforms/browser/tests/
# (the web page: HTML, JS, CSS) and runs every test of platforms/browser/tests/ (about 7 minutes). The
# engine suite and G0 are not run: no file of lib/ changed, so the engine output cannot move.
#
# Usage: tools/doc-gate.sh [--page]   (run in the repo, with the change not yet committed or just committed: HEAD~1 is not used)
set -euo pipefail
cd "$(dirname "$0")/.."
PY="${PYTHON:-venv/bin/python}"
PAGE=0
case "${1:-}" in
    "") ;;
    --page) PAGE=1 ;;
    *) printf 'usage: tools/doc-gate.sh [--page]\n' >&2; exit 2 ;;
esac

# Every test module that reads docs/ is here. tests/test_ci.py checks this list.
DOC_TESTS=(test_ci test_docs test_cli_doc test_operator_doc test_operator_prose test_architecture test_choices test_hooks test_helptext test_help_export test_question_help test_record)
# The same for the tests of a platform pack (platforms/<os>/tests/) that read docs/ or a README, by path.
PACK_DOC_TESTS=(platforms/browser/tests/test_browser_parity.py platforms/browser/tests/test_cli_web_parity.py platforms/browser/tests/test_build_browser.py platforms/windows/tests/test_windows_installer.py)

changed=$({ git diff --name-only HEAD; git ls-files --others --exclude-standard; } | sort -u)
ALLOWED='README\.md|CHANGELOG\.md|VERSION|docs/.*|platforms/[a-z]+/README\.md|lib/partitor/__init__\.py'
if [ "$PAGE" = 1 ]; then
    ALLOWED="$ALLOWED|platforms/browser/(web|tests)/.*"
fi
other=$(printf '%s\n' "$changed" | grep -vE "^($ALLOWED)$" || true)
if [ -n "$other" ]; then
    printf 'doc-gate: not a change of the kind this gate takes, run the full gates. Files:\n%s\n' "$other" >&2
    exit 1
fi
if printf '%s\n' "$changed" | grep -qx 'lib/partitor/__init__.py'; then
    extra=$(git diff -U0 HEAD -- lib/partitor/__init__.py | grep -E '^[+-][^+-]' | grep -vE "^[+-]VERSION = " || true)
    if [ -n "$extra" ]; then
        printf 'doc-gate: lib/partitor/__init__.py changes more than the version line:\n%s\n' "$extra" >&2
        exit 1
    fi
fi

mods=()
for m in "${DOC_TESTS[@]}"; do mods+=("tests.$m"); done
"$PY" -m unittest "${mods[@]}" 2>&1 | tail -n 4
"$PY" -m unittest "${PACK_DOC_TESTS[@]}" 2>&1 | tail -n 4
if [ "$PAGE" = 1 ]; then
    "$PY" -m unittest discover -s platforms/browser/tests -p 'test_*.py' 2>&1 | tail -n 4
fi
bash tools/check-repo.sh | tail -n 3
echo "doc-gate: ok"
