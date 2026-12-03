// SPDX-License-Identifier: AGPL-3.0-or-later
// Copyright (C) 2026 Nathan Wilkes and partitor contributors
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
if (typeof module !== "undefined") module.exports = { askContext, ASK_MAX_LINES };
