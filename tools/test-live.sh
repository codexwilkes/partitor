#!/usr/bin/env bash
# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Nathan Wilkes and partitor contributors
#
# Live test of an installed partitor: every command of docs/cli.json, every key of the item
# menu and the keys of the bar and cue menus, on a synthetic score (docs/RELEASING.md,
# "Live test"). Run it as your own user, never with sudo. It calls
# `sudo -n /usr/local/sbin/partitor`. Allow only that one command in sudoers, never this script.
#
# It makes one library item and changes no other: the files of every other item are hashed
# before and after. It cannot delete its item (partitor owns it): it prints the command.
# The inbox must be empty. `analyse --all` runs only when the test item is the only item.
# pieces, detect and build need test-live.pdf in the work folder; without it they are skipped
# (tools/test-live.sh --make-pdf FILE writes the PDF).
#
# Usage: tools/test-live.sh [--make-pdf FILE]
# Exit: 0 all pass (a skip is listed), 1 a failure or a command without a test, 2 not started.
#
# Overrides (the unit tests use them to run without sudo, on a temporary library):
#   PARTITOR_LIVE_CMD      the partitor command, split at spaces
#   PARTITOR_LIVE_LIBRARY  library folder (default: /etc/default/partitor, else the standard one)
#   PARTITOR_LIVE_WORK     work folder (default /var/lib/partitor/work)
#   PARTITOR_LIVE_CLI      the command list (default docs/cli.json)
#   PYTHON                 a python with the packages of partitor (default venv/bin/python)
set -uo pipefail

ROOT="$(dirname "$(dirname "$(realpath -- "${BASH_SOURCE[0]}")")")"
PY="${PYTHON:-$ROOT/venv/bin/python}"
CLI="${PARTITOR_LIVE_CLI:-$ROOT/docs/cli.json}"
WORK="${PARTITOR_LIVE_WORK:-/var/lib/partitor/work}"
read -r -a CMD <<<"${PARTITOR_LIVE_CMD:-sudo -n /usr/local/sbin/partitor}"
LIBRARY="${PARTITOR_LIVE_LIBRARY:-}"
if [[ -z "$LIBRARY" && -r /etc/default/partitor ]]; then
  LIBRARY="$(sed -n 's/^PARTITOR_LIBRARY=//p' /etc/default/partitor | tail -n 1 | tr -d "\"'")"
fi
LIBRARY="${LIBRARY:-/var/lib/partitor/library}"
INBOX_PDF="$LIBRARY/inbox/zz-test-live.pdf"

stop() { echo "test-live: $1" >&2; exit 2; }

make_pdf() {   # make_pdf FILE: the synthetic score of the unit tests (no real music)
  PYTHONDONTWRITEBYTECODE=1 "$PY" -c 'import sys
sys.path[:0] = [sys.argv[1] + "/tests", sys.argv[1] + "/lib"]
from support import make_score_pdf
make_score_pdf(sys.argv[2])' "$ROOT" "$1"
}

case "${1:-}" in
  "") ;;
  --make-pdf) [[ -n "${2:-}" ]] || stop "--make-pdf needs a file name"; make_pdf "$2"; exit ;;
  -h|--help) sed -n '5,/^set /p' "${BASH_SOURCE[0]}" | sed '$d;s/^# \{0,1\}//'; exit 0 ;;
  *) stop "unknown argument: $1 (--help)" ;;
esac

[[ "$EUID" -ne 0 || -n "${PARTITOR_LIVE_CMD:-}" ]] || stop "do not run this script as root"
[[ -x "$PY" ]] || command -v "$PY" >/dev/null || stop "no python: $PY"
want="partitor $(cat "$ROOT/VERSION")"
got="$("${CMD[@]}" --version 2>&1)" || stop "cannot run ${CMD[*]}: $got"
[[ "$got" == "$want" ]] || stop "installed is '$got', this tree is '$want': install this tree first"
[[ -d "$LIBRARY/inbox" && -w "$LIBRARY/inbox" && -r "$LIBRARY/library" ]] \
  || stop "no access to $LIBRARY (is this shell in group partitor? newgrp partitor)"
[[ -z "$(find "$LIBRARY/inbox" -mindepth 1 -maxdepth 1 -iname '*.pdf')" ]] \
  || stop "the inbox has a PDF: this test needs an empty inbox"

LOGS="$(mktemp -d "${TMPDIR:-/tmp}/partitor-live.XXXXXX")" || stop "no temporary folder"
PASS=0 FAIL=0 SKIP=0 N=0 ITEM="" ID=""
declare -A SEEN_CMD=() SEEN_KEY=()
trap 'rm -f -- "$INBOX_PDF"' EXIT

ok()   { PASS=$((PASS + 1)); echo "PASS  $1"; }
bad()  { FAIL=$((FAIL + 1)); echo "FAIL  $1"; }
skip() { SKIP=$((SKIP + 1)); echo "SKIP  $1"; }

items() { find "$LIBRARY/library" -mindepth 1 -maxdepth 1 -type d | sort; }
hash_others() {   # the files of every item but the test item
  local d
  while IFS= read -r d; do
    [[ -n "$ID" && "${d##*/}" == "$ID"-* ]] && continue
    find "$d" -type f -print0 | sort -z | xargs -0 -r sha256sum
  done < <(items)
}

# t NAME EXIT REGEX STDIN ARGS...: run partitor with ARGS and STDIN (printf %b); it passes
# when the exit code is EXIT and the output has a line that matches REGEX.
t() {
  local name="$1" code="$2" want_="$3" input="$4" rc log
  shift 4
  N=$((N + 1)); log="$LOGS/$(printf '%03d' "$N").log"
  SEEN_CMD["${1:-menu}"]=1
  printf '%b' "$input" | timeout 900 "${CMD[@]}" "$@" >"$log" 2>&1
  rc=$?
  if [[ "$rc" == "$code" ]] && grep -qE -- "$want_" "$log" && ! grep -q '^Traceback' "$log"; then
    ok "$name"
  else
    bad "$name  (exit $rc, wanted $code and /$want_/; $log)"
    tail -n 5 "$log" | sed 's/^/      | /'
  fi
}

# saved NAME EXPR: EXPR (python, on the score.yaml of the test item as d) must be true.
saved() {
  if "$PY" -I -c 'import sys, yaml
d = yaml.safe_load(open(sys.argv[1], encoding="utf-8"))
r = d.get("bar_rules") or {}
sys.exit(0 if eval(sys.argv[2]) else 1)' "$ITEM/$ID-score.yaml" "$2"; then
    ok "$1: saved"
  else
    bad "$1: saved result is wrong: $2"
  fi
}

# key KEY REGEX INPUT [NAME]: one key of the item menu, then back and quit.
key() {
  SEEN_KEY["$1"]=1
  t "item menu ${4:-$1}" 0 "$2" "$ID\n$3""\nq\n" menu
}

relocate() { ITEM="$(find "$LIBRARY/library" -mindepth 1 -maxdepth 1 -type d -name "$ID-*" | head -n 1)"; }

echo "test-live: $want, library $LIBRARY, logs $LOGS"
before_items="$(items)"
hash_others >"$LOGS/others.before"

# ── new and the read-only commands ─────────────────────────────────────────
make_pdf "$INBOX_PDF" || stop "cannot write the test PDF"
chmod 0660 "$INBOX_PDF"
t "new" 0 'ALL OK' '1\n\nTest Live\nTest Composer\n\nA,T,B\n\n\n' new --jobs 1
new_item="$(comm -13 <(echo "$before_items") <(items))"
if [[ "$(grep -c . <<<"$new_item")" != 1 ]]; then
  echo "test-live: new made no single item; stopped (logs: $LOGS)" >&2
  exit 1
fi
ITEM="$new_item"
ID="$(basename "$ITEM" | cut -d- -f1-3)"
[[ -r "$ITEM/$ID-score.yaml" ]] || stop "cannot read $ITEM (newgrp partitor)"
saved "new" 'd["parts"] == ["A", "T", "B"] and d["title"] == "Test Live"'

t "list" 0 "$ID" '' list Live
t "show" 0 'status: +built' '' show "$ID"
t "check" 0 'Problems:' '' check "$ID"
t "check --json" 0 '^\[' '' check "$ID" --json
t "help" 0 'bars.count' '' help
t "help KIND" 0 'Why: ' '' help bars.count
t "menu: filter and quit" 0 'filter: Live' '/Live\nq\n' menu
t "rebuild" 0 'rebuilt:' '' rebuild "$ID" --jobs 1
t "rebuild one part" 0 'rebuilt:' '' rebuild "$ID" A
t "pages" 0 'pages: A' '' pages "$ID" A
t "plan" 0 'Plan: A' '' plan "$ID" A
t "repage" 0 'ALL OK' '' repage "$ID"
t "proof" 0 'proof.pdf drawn' '' proof "$ID"
log_code=0 log_want='.'
"${CMD[@]}" log --list >/dev/null 2>&1 || { log_code=1; log_want='run log is off'; }
t "log" "$log_code" "$log_want" '' log
t "reid refuses a new id" 1 'already YYYY-MM-NNNN' '' reid "$ID"

# ── edit commands ──────────────────────────────────────────────────────────
t "set" 0 'set:  gap' '' set "$ID" gap=11
saved "set" 'd["layout"]["gap"] == 11.0'
t "history" 0 'saved: settings' '' history "$ID"
t "history --back" 0 'taken back' '' history "$ID" --back "$(grep -c . "$ITEM/$ID-history.jsonl")"
saved "history --back" 'd["layout"].get("gap") != 11.0'
t "set --build" 0 'rebuilt:' '' set "$ID" gap=10 --build
t "expand" 0 'expand:' '' expand "$ID" A
t "contract" 0 'contract:' '' contract "$ID" A
t "parts: rename a part" 0 'ALL OK' '1=Soprano\n\n' parts "$ID"
saved "parts: rename" 'd["parts"][0] == "Soprano"'
t "parts: name it back" 0 'ALL OK' '1=A\n\n' parts "$ID"
saved "parts: name back" 'd["parts"] == ["A", "T", "B"]'
t "groups: add" 0 'groups:  Pair' 'Pair=1,2\n\n' groups "$ID"
saved "groups: add" 'd["groups"] == {"Pair": ["A", "T"]}'
t "groups: delete" 0 'ALL OK' 'Pair=\n\n' groups "$ID"
saved "groups: delete" 'not d.get("groups")'

t "cue" 0 'B: 1=2 +added' '' cue "$ID" 1=2 --parts B
saved "cue" 'len(d["cues"]["B"]) == 1'
t "cues: add bars and a word" 0 'cues: +saved' '2=3\n"Solo"=4\n\n' cues "$ID" B
saved "cues: add" 'len(d["cues"]["B"]) == 3'
t "cues: the old x removes nothing" 0 'cue:' 'x 1\n\n' cues "$ID" B
saved "cues: old x" 'len(d["cues"]["B"]) == 3'
t "cues: d N removes" 0 'cues: +saved' 'd 3\nd 2\nd 1\n\n' cues "$ID" B
saved "cues: d N" 'not d.get("cues")'

# ── bar menu: each key, and the old forms ──────────────────────────────────
bars() { t "bars: $1" 0 "$2" "$3\n\n" bars "$ID"; }
bars "k N" 'no difference at system 1' 'k 1'
bars "f N=B" 'f 2=9' 'f 2=9'
saved "bars: f" 'r["fix"] == {"p1.s2": 9}'
bars "f id= clears" 'f p1.s2=' 'f p1.s2='
saved "bars: f clear" 'not r.get("fix")'
bars "p N on" 'pickup' 'p 1'
saved "bars: p on" 'r["pickup"] == ["p1.s1"]'
bars "p N off" 'p 1' 'p 1'
saved "bars: p off" 'not r.get("pickup")'
bars "i N on" 'incipit' 'i 1'
saved "bars: i on" 'r["incipit"] == ["p1.s1"]'
bars "i N off" 'i 1' 'i 1'
saved "bars: i off" 'not r.get("incipit")'
bars "s N:I on" 'split on: 2:1' 's 2:1'
saved "bars: s on" 'r["split"] == ["p1.s2:0"]'
bars "s id:I off" 'split off: 2:1' 's p1.s2:1'
saved "bars: s off" 'not r.get("split")'
bars "a N:I P" 'a 1:1 40' 'a 1:1 40'
saved "bars: a" 'r["bar_edits"] == ["p1.s1:a1@40/3"]'
bars "u N" 'u 1' 'u 1'
saved "bars: u after a" 'not r.get("bar_edits")'
bars "d id:I" 'd p1.s1:1' 'd p1.s1:1'
saved "bars: d" 'r["bar_edits"] == ["p1.s1:j1/3"]'
bars "u id" 'u p1.s1' 'u p1.s1'
saved "bars: u after d" 'not r.get("bar_edits")'
bars "r N:I confirms" 'barline confirmed: 1:1' 'r 1:1'
saved "bars: r on" 'r["bars_real"] == ["p1.s1:1/3"]'
bars "r N:I again" 'doubtful again: 1:1' 'r 1:1'
saved "bars: r off" 'not r.get("bars_real")'
bars "r N:I without a doubtful barline" 'no doubtful barline after bar 3' 'r 1:3'
bars "b id" 'system 2 p1.s2: 3 bar' 'b p1.s2'
bars "m B on" 'mark at bar 2: added' 'm 2'
saved "bars: m B on" 'r["marks_add"] == [2]'
bars "m B off" 'mark at bar 2: removed' 'm 2'
saved "bars: m B off" 'not r.get("marks_add")'
bars "m N:I on" 'mark at bar 1 of system 2: added' 'm 2:1'
saved "bars: m N:I on" 'r["marks_add"] == ["p1.s2:0"]'
bars "m id:I off" 'mark at bar 1 of system 2: removed' 'm p1.s2:1'
saved "bars: m N:I off" 'not r.get("marks_add")'
bars "v N" 'proof.pdf drawn with the edits' 'v 1'
bars "? notes" 'Example:' '?'
sum_before="$(sha256sum "$ITEM/$ID-score.yaml")"
for old in 'j 1 1' 'a 1 1 40' 's 2 1' 's 1'; do
  bars "old form '$old' is refused" '(unknown|not understood):' "$old"
done
[[ "$(sha256sum "$ITEM/$ID-score.yaml")" == "$sum_before" ]] \
  && ok "bars: old forms change nothing" || bad "bars: an old form changed the item"

# ── item menu: every key ───────────────────────────────────────────────────
t "rebuild before the item menu" 0 'rebuilt:' '' rebuild "$ID"
key t 'Title and composer' 't\n\n\n\n\n'
key p 'Parts \(names come' 'p\n\n'
key g '== Groups:|══ Groups:' 'g\n\n'
key b 'Bar numbers: ' 'b\n\n'
key e 'expand:' 'e\n\n'
key c 'contract:' 'c A\n'
key l 'set: +paper' 'l\n\na4\n3\n'
saved "item menu l" 'd["layout"]["paper"] == "a4" and d["layout"]["page_count"] == 3'
sum_before="$(sha256sum "$ITEM/$ID-score.yaml")"
key l 'pages \(auto or 1-99\) \[3\]|paper \(letter, a4, ledger\) \[a4\]' 'l\n\n\n\n' "l: Enter keeps"
[[ "$(sha256sum "$ITEM/$ID-score.yaml")" == "$sum_before" ]] \
  && ok "item menu l: Enter changes nothing" || bad "item menu l: Enter changed the item"
key l 'set: +pages' 'l\n\n\nauto\n' "l: pages auto"
saved "item menu l auto" 'd["layout"].get("page_count") is None'
key k 'part \(Enter = done\)' 'k\n\n'
key h '\(rule\)' 'h\n\n'
key s 'set: +gap' 's\ngap=11\n'
saved "item menu s" 'd["layout"]["gap"] == 11.0'
key u 'Cues of A' 'u A\n\n'
key r 'rebuilt:' 'r\n'
key v 'settings: ' 'v\n'
key o 'Problems: ' 'o\n'
key z 'last change|no saved change' 'z\nn\n'
key a 'Analyse again\?' 'a\n\n'
key f 'Plan: A' 'f A\n\n'
key m 'pages: A' 'm A\n\n'
key x '— repage$' 'x\n'
t "item menu Enter: back" 0 'new from inbox' "$ID\n\nq\n" menu
t "item menu: unknown key" 0 'no key y' "$ID\ny\n\nq\n" menu

# ── title, rename, analyse ─────────────────────────────────────────────────
t "meta" 0 'folder kept' 'Test Live Two\n\n\n\nn\n' meta "$ID"
saved "meta" 'd["title"] == "Test Live Two"'
t "rename" 0 'rename: .* -> ' '' rename "$ID"
relocate
[[ "$ITEM" == *test-live-two ]] && ok "rename: folder" || bad "rename: folder is $ITEM"
t "analyse asks first" 0 'Analyse again\?' '\n' analyse "$ID"
t "analyse --yes" 0 'analysed:' '' analyse "$ID" --yes
t "analyse --join" 0 'join: +p1:3 joined' '' analyse "$ID" --join p1:3 --yes
saved "analyse --join" 'len(d["systems"]) == 1'
t "analyse --unjoin" 0 'join: +p1:3 taken back' '' analyse "$ID" --unjoin p1:3 --yes
saved "analyse --unjoin" 'len(d["systems"]) == 2 and d["parts"] == ["A", "T", "B"]'
t "analyse --drop" 0 'drop: +p1.s2 left out' '' analyse "$ID" --drop p1.s2
saved "analyse --drop" 'd["systems_drop"] == ["p1.s2"]'
t "analyse --undrop" 0 'drop: +p1.s2 put back' '' analyse "$ID" --undrop p1.s2
saved "analyse --undrop" 'not d.get("systems_drop")'
if [[ "$(items | grep -c .)" == 1 ]]; then
  t "analyse --all" 0 'ALL OK|OK with' '' analyse --all
else
  skip "analyse --all: the library has other items, and it would change them"
fi

# ── work folder: no library ────────────────────────────────────────────────
if [[ -f "$WORK/test-live.pdf" ]]; then
  if cd "$WORK"; then
    t "pieces" 0 '.' '' pieces test-live.pdf
    t "detect" 0 'layout' '' detect test-live.pdf --parts A,T,B --force
    t "build" 0 '01-A\.pdf' '' build test-live.pdf --only A
    cd "$ROOT" || exit 1
  else
    bad "work folder: cannot enter $WORK"
  fi
else
  for c in pieces detect build; do
    SEEN_CMD["$c"]=1
    skip "$c: no $WORK/test-live.pdf"
  done
  echo "      To run them: tools/test-live.sh --make-pdf /tmp/test-live.pdf"
  echo "      sudo install -o partitor -g partitor -m 0640 /tmp/test-live.pdf $WORK/test-live.pdf"
fi

# ── nothing else changed, nothing left out ─────────────────────────────────
hash_others >"$LOGS/others.after"
cmp -s "$LOGS/others.before" "$LOGS/others.after" \
  && ok "no other item changed" || bad "another item changed (see $LOGS/others.*)"

listed="$("$PY" -I -c 'import json, sys
d = json.load(open(sys.argv[1], encoding="utf-8"))
for c in d["commands"]:
    print("command", c["name"])
for k in d.get("menu_keys") or []:
    print("key", k)' "$CLI")" || { bad "cannot read $CLI"; listed=""; }
while read -r kind name; do
  [[ -n "$kind" ]] || continue
  if [[ "$kind" == command ]]; then
    [[ -n "${SEEN_CMD[$name]:-}" ]] || bad "no test for the command: $name"
  else
    [[ -n "${SEEN_KEY[$name]:-}" ]] || bad "no test for the item menu key: $name"
  fi
done <<<"$listed"

echo
echo "test-live: $PASS passed, $FAIL failed, $SKIP skipped   (logs: $LOGS)"
echo "Remove the test item when you have looked at it:"
echo "  sudo -u partitor rm -rf -- '$ITEM'"
((FAIL == 0))
