// SPDX-License-Identifier: AGPL-3.0-or-later
// Copyright (C) 2026 Nathan Wilkes and partitor contributors
// The help search of partitor: one file for the website (partitor.ca), the web app and the tests
// (DESIGN.md §12.8). It needs MiniSearch (vendor/minisearch.js) and help.json (format 2).
//   const index = helpIndex(data, MiniSearch);   // data: help.json
//   helpSearch(index, "bar numbers wrong")        // -> [{id, title, section, kind, score}], best first
// Fields: title (boost 2), asked (boost 3), the text (see, why, answer; boost 1). Prefix and
// fuzzy 0.2. The synonyms of help.json widen a query ("bar line" also finds "barline").
// tests/test_help_search.py holds the results to tests/help-queries.yaml (expected entry in the
// top 3).
"use strict";
const HELP_SEARCH_MAX = 5;
const HELP_FIELDS = ["title", "asked", "text"];

function helpPlain(md) {
  return String(md || "").replace(/<[^>]+>/g, " ").replace(/\[([^\]]*)\]\([^)]*\)/g, "$1").replace(/[`*_]/g, "");
}

// helpIndex(data, MiniSearch) -> {mini, data}: a MiniSearch index over every entry of help.json.
function helpIndex(data, MiniSearch) {
  if (!data || data.format !== 2) throw new Error("help.json: format " + (data && data.format) + ", not 2");
  const mini = new MiniSearch({
    fields: HELP_FIELDS,
    storeFields: ["title", "section", "kind"],
    searchOptions: { boost: { title: 2, asked: 3, text: 1 }, prefix: true, fuzzy: 0.2 },
  });
  mini.addAll(Object.entries(data.help).map(([id, e]) => ({
    id, title: helpPlain(e.title), section: e.section, kind: e.kind,
    asked: (e.asked || []).join(" ; "),
    text: helpPlain([e.see, e.why, e.answer].filter(Boolean).join(" ")),
  })));
  return { mini, data };
}

// helpWiden(data, query) -> the query with the other forms of each synonym it holds.
function helpWiden(data, query) {
  let q = String(query).toLowerCase();
  const extra = [];
  for (const group of data.synonyms || []) {
    if (group.some(w => q.includes(w.toLowerCase()))) extra.push(...group);
  }
  return extra.length ? q + " " + extra.join(" ") : q;
}

// helpSearch(index, query, max) -> the best entries for the query, at most max (default 5).
function helpSearch(index, query, max) {
  const q = String(query || "").trim();
  if (!q) return [];
  return index.mini.search(helpWiden(index.data, q))
    .slice(0, max || HELP_SEARCH_MAX)
    .map(r => ({ id: r.id, title: r.title, section: r.section, kind: r.kind, score: r.score }));
}

if (typeof module !== "undefined") module.exports = { helpIndex, helpSearch, helpWiden, helpPlain };
