# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Nathan Wilkes and partitor contributors
"""The help of partitor (DESIGN.md §12.8): one entry per id in help.json beside this file, a data
file that the website can read without the engine. help.json is built by tools/help-export.py
from docs/operator/help/*.md. The engine sends ids; the terminal and a page look the text up
here."""
from __future__ import annotations

import json
import math
import re
from pathlib import Path

HELP_FILE = Path(__file__).with_name("help.json")
HELP_FORMAT = 2
GUIDE_URL = "https://partitor.ca/faq/"
_HELP: dict = {}
_DATA: dict = {}
# The search (search_help): the fields and boosts of platforms/browser/web/help-search.js.
_FIELDS = {"title": 2.0, "asked": 3.0, "text": 1.0}
_WORD = re.compile(r"[\w']+")


def help_entries() -> dict:
    """help_entries -> {id: entry}, every entry of help.json in page order, read once. A problem
    kind (kind "problem") has see, why, check and steps {cli, web}; a question or a symptom (kind
    "faq", "symptom") has answer."""
    if not _HELP:
        data = json.loads(HELP_FILE.read_text(encoding="utf-8"))
        if data.get("format") != HELP_FORMAT:
            raise ValueError(f"{HELP_FILE.name}: format {data.get('format')}, not {HELP_FORMAT}")
        _DATA.update(data)
        _HELP.update(data["help"])
    return _HELP


def kind_entries() -> dict:
    """kind_entries -> {id: entry} of the problem kinds only (DESIGN.md §12.7)."""
    return {k: e for k, e in help_entries().items() if e["kind"] == "problem"}


def screen_help(key: str | None) -> list[str]:
    """screen_help -> the ids of the entries whose `screens` name this question key, in page order
    (DESIGN.md §12.8). [] for None or a key without help."""
    if not key:
        return []
    return [k for k, e in help_entries().items() if key in e.get("screens", ())]


def help_lines(key: str, ui: str = "cli") -> list[str]:
    """help_lines -> the help of one id for a terminal. A problem kind: what you see, why, what
    to check, what to do. A question or a symptom: the title, then each paragraph of the answer;
    for ui "web", a symptom with web steps gives them in place of the answer (which names the
    terminal keys). [] for an unknown id."""
    e = help_entries().get(key)
    if not e:
        return []
    if e["kind"] != "problem":
        if ui == "web" and e.get("web"):
            return [e["title"], e["web"]]
        return [e["title"], *e["answer"].split("\n\n")]
    return [e["see"], f"Why: {e['why']}", f"Check: {e['check']}", f"Do: {e['steps'][ui]}"]


def help_pick(key: str | None = None, ids=(), query: str = "") -> list[str]:
    """help_pick -> the help ids for a screen: with a query, the best matches of search_help; else
    the entries of the question key (screen_help), then ids (the situation), each once. The one
    choice of entries for the terminal (`?`) and a page (Question.help)."""
    if query.strip():
        return search_help(query)
    return list(dict.fromkeys([*screen_help(key), *ids]))


def _plain(md: str) -> str:
    md = re.sub(r"<[^>]+>", " ", md or "")
    return re.sub(r"[`*_]", "", re.sub(r"\[([^\]]*)\]\([^)]*\)", r"\1", md))


def _words(text: str) -> list[str]:
    return [w.lower() for w in _WORD.findall(text)]


def _edits(a: str, b: str, limit: int) -> int:
    """_edits -> the Levenshtein distance of a and b, or limit + 1 when it is larger."""
    if abs(len(a) - len(b)) > limit:
        return limit + 1
    prev = list(range(len(b) + 1))
    for i, ca in enumerate(a, 1):
        cur = [i]
        for j, cb in enumerate(b, 1):
            cur.append(min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (ca != cb)))
        if min(cur) > limit:
            return limit + 1
        prev = cur
    return prev[-1]


def search_help(query: str, n: int = 5) -> list[str]:
    """search_help -> the ids of the best entries for the words of query, best first, at most n.
    A small Python match for the terminal (`? words`), held to tests/help-queries.yaml as the
    MiniSearch of the website is (help-search.js): the same fields and boosts, the synonyms of
    help.json, a prefix and fuzzy 0.2 (edit distance). BM25 per field."""
    entries = help_entries()
    q = query.lower()
    q += " " + " ".join(w for g in _DATA.get("synonyms", []) if any(x in q for x in g) for w in g)
    terms = list(dict.fromkeys(_words(q)))
    if not terms:
        return []
    docs = {k: {"title": _words(_plain(e["title"])), "asked": _words(" ; ".join(e.get("asked", []))),
                "text": _words(_plain(" ".join(x for x in (e.get("see"), e.get("why"), e.get("answer")) if x)))}
            for k, e in entries.items()}
    n_docs = len(docs)
    avg = {f: (sum(len(d[f]) for d in docs.values()) / n_docs) or 1.0 for f in _FIELDS}
    vocab = {w for d in docs.values() for f in _FIELDS for w in d[f]}
    score = dict.fromkeys(docs, 0.0)
    for t in terms:
        limit = int(len(t) * 0.2)
        found: dict[str, float] = {}
        for w in vocab:
            if w == t:
                found[w] = 1.0
            elif w.startswith(t):
                found[w] = max(found.get(w, 0.0), 0.375 * len(t) / len(w))
            elif limit and _edits(t, w, limit) <= limit:
                found[w] = max(found.get(w, 0.0), 0.45 * len(t) / max(len(t), len(w)))
        for w, weight in found.items():
            for f, boost in _FIELDS.items():
                df = sum(1 for d in docs.values() if w in d[f])
                if not df:
                    continue
                idf = math.log(1 + (n_docs - df + 0.5) / (df + 0.5))
                for k, d in docs.items():
                    tf = d[f].count(w)
                    if tf:
                        norm = 0.25 + 0.75 * len(d[f]) / avg[f]
                        score[k] += boost * weight * idf * (0.5 + tf * 2.2 / (tf + 1.2 * norm))
    return [k for k, s in sorted(score.items(), key=lambda x: -x[1]) if s > 0][:n]


def help_screen(ids, ui: str = "cli", query: str = "") -> list[str]:
    """help_screen -> the lines that `?` prints at a question: each entry of ids with its help
    (help_lines), or for a search the best entry in full and the titles of the others. No entry:
    where the questions and answers are."""
    ids = [k for k in ids if k in help_entries()]
    if not ids:
        what = f"nothing found for {query!r}" if query else "no help for this question"
        return [f"Help: {what}. Questions and answers: {GUIDE_URL}"]
    out = [f"Help: {len(ids)} entr{'y' if len(ids) == 1 else 'ies'}" + (f" for {query!r}" if query else "")
           + " (? words searches; partitor help ID prints one)"]
    for i, k in enumerate(ids):
        if query and i:
            out.append(f"  {k}: {help_entries()[k]['title']}")
            continue
        lines = help_lines(k, ui)
        out += [f"  {k}: {lines[0]}", *(f"    {x}" for x in lines[1:])]
    return out
