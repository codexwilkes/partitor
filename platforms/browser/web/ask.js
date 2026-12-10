// SPDX-License-Identifier: AGPL-3.0-or-later
// Copyright (C) 2026 Nathan Wilkes and partitor contributors
// Used by worker.js, dev.html and index.html.
// askContext(text, prompt) -> the lines that a question of the engine is about, for the blue box
// of dev.html (worker.js; test_browser_page.py runs it in Node). text: the output since the last
// answer; prompt: the text of input() at its end. The result: the last paragraph before the
// prompt (after the last empty line), at most MAX lines. Example: "[4/9] p9.s1: ...", the staves
// and the suggestion, before "part number for each of the 3 staves ...".
"use strict";
const ASK_MAX_LINES = 12;
function askContext(text, prompt) {
  let t = String(text);
  if (prompt && t.endsWith(prompt)) t = t.slice(0, t.length - prompt.length);
  const lines = t.replace(/\s+$/, "").split("\n");
  let start = lines.length;
  while (start > 0 && lines[start - 1].trim() !== "") start--;
  return lines.slice(Math.max(start, lines.length - ASK_MAX_LINES)).join("\n");
}
// withoutContext(log, context, prompt) -> the output box text while the question waits: without
// the context and the prompt at its end, which the blue box shows, so that no line shows twice.
// The log is unchanged when it does not end with them.
function withoutContext(log, context, prompt) {
  let t = String(log);
  if (!context) return t;
  if (prompt && t.endsWith(prompt)) t = t.slice(0, t.length - prompt.length);
  const i = t.lastIndexOf(context);
  if (i < 0 || t.slice(i + context.length).trim() !== "") return String(log);
  return t.slice(0, i).replace(/\s+$/, "");
}
// pageText(text) -> an engine text for the musician page (index.html), which has no "Enter": an
// empty box and OK is the same answer, so the word is "blank" there (the same length, so the
// columns of a menu stay). The output box keeps the engine's words.
function pageText(text) { return String(text || "").replace(/\bEnter\b/g, "blank"); }
// splitQuestion(prompt) -> {head, notes}: a long explanation in brackets at the end of a question
// ("... (a = x; b = y)") becomes a list under a short question. Else notes is empty.
function splitQuestion(prompt) {
  const text = String(prompt || ""), m = /^([\s\S]*?)\s*\(([^()]*(?:\([^()]*\)[^()]*)*)\)\s*$/.exec(text);
  if (!m || !m[1] || m[2].length < 40 || !m[2].includes(";")) return {head: text, notes: []};
  return {head: m[1], notes: m[2].split(/;\s*/).filter(Boolean)};
}
// labelAfter(label, key, answer) -> the label of the job after an answer, for the end line "Finished: ...".
// "Build now?" of a new score (new.build) with Yes, or blank (Yes is its default), goes on to the build:
// the end line names that last step, not the reading of the score (P-596).
function labelAfter(label, key, answer) {
  if (key === "new.build" && !/^\s*n/i.test(String(answer || ""))) return "Building the parts…";
  return label;
}
if (typeof module !== "undefined") module.exports = { askContext, withoutContext, pageText, splitQuestion, labelAfter, ASK_MAX_LINES };
