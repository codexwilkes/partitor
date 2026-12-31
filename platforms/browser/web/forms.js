// SPDX-License-Identifier: AGPL-3.0-or-later
// Copyright (C) 2026 Nathan Wilkes
// The answers of the forms of the musician page (index.html): what a form holds goes in, the answers for the engine come
// out. No function here reads or changes the page, so Node can run each of them (test_browser_forms.py).
//
// A step is one answer: {key, answer} with the key of its question; form: the Form of the engine's answer list
// (lib/partitor/answers.py; the parity test reads the pairs of key and form in this file too); ok(q): false when the
// question shows that the engine refused the answer before it. The first step answers the question that waits (send in
// index.html); each other one waits for its own question (nextAnswer). A form that cannot be sent gives {say: TEXT},
// the words that the page shows; else {steps}, which is empty when there is nothing to do.
"use strict";
const accepted = q => !(q.data && q.data.error);
const enter = key => ({key, answer: ""});             // leaves the question
const leave = key => ({key, answer: "", ok: accepted});   // leaves it when the engine took the answer before; else the form stays

// nextAnswer(auto, q) -> {answer, auto}: the answer that waits for the question q (null: the page asks the user), and the
// answers that still wait. The steps of a form (chain) go when another question comes (an error took the engine back to
// its menu) or when ok says that the engine refused the answer before. Answers with a prompt (a command that goes on
// after a reload) stop at the first question that differs.
function nextAnswer(auto, q) {
  let left = [...auto];
  if (left.length && left[0].chain && !(q && left[0].key === q.key && (!left[0].ok || left[0].ok(q))))
    while (left.length && left[0].chain) left.shift();
  if (left.length && q && left[0].key === q.key && (left[0].prompt === undefined || left[0].prompt === q.prompt))
    return {answer: left[0].answer, auto: left.slice(1)};
  if (left.length && left[0].prompt !== undefined) left = [];
  return {answer: null, auto: left};
}

// The parts of one system (parts.staff_numbers): a part number for each staff; or a new part: n, then its name.
const systemSteps = picks => [{key: "parts.staff_numbers", form: "numbers", answer: picks.join(" ")}];
const newPartSteps = name => [{key: "parts.staff_numbers", form: "new-part", answer: "n"},
                              {key: "parts.new_name", form: "name", answer: name, ok: accepted}];
// The part that the engine has just made (had: the number of new parts before). Not the part with the name that was typed: the
// engine can refuse that name (another part has it) and ask for a second one. undefined when no part was made (Enter: cancel).
const madePart = (d, had) => (d.new || []).length > had ? d.parts.find(p => p.name === d.new.at(-1)) : undefined;

// Part names. fields: [{number, name, skip, typed, extract, join, keep}], a row each: name and skip as the engine has
// them, then what the row holds now. The changes go as one answer (1=Canto;3=-). done: Done, which also leaves the form.
const op = (key, form, text) => text;           // one item of an answer of several items (parts.names: a;b)
function nameItems(fields) {
  return fields.flatMap(({number, name, skip, typed, extract, join, keep}) => [
    ...(typed.trim() && typed.trim() !== name ? [op("parts.names", "rename", `${number}=${typed.trim()}`)] : []),
    ...(extract === skip ? [extract ? op("parts.names", "extract", `${number}=+`) : op("parts.names", "no-extract", `${number}=-`)] : []),
    ...(join ? [op("parts.names", "join", `${number}+${join}`)] : []),
    ...(keep ? [op("parts.names", "keep-staff", `${number}/${keep}`)] : [])]);
}
function nameSteps(fields, done) {
  const items = nameItems(fields);
  if (!items.length) return [enter("parts.names")];
  return [{key: "parts.names", form: "rename", answer: items.join(";")}, ...(done ? [leave("parts.names")] : [])];
}

// Groups. how: "make" (Make the group), "done" (Done: also leaves the form) or "try" (Try as a group: nothing is saved, the
// item menu gets `f --group`). numbers: the parts that are ticked.
function groupSteps(how, name, numbers) {
  const n = name.trim();
  if (!n && !numbers.length)
    return how === "try" ? {say: "Give the group a name and tick its parts."} : {steps: how === "done" ? [enter("groups.change")] : []};
  if (!n || !numbers.length) return {say: n ? `Tick the parts of the group ${n}.` : "Give the new group a name."};
  const group = `${n}=${numbers.join(",")}`;
  if (how === "try") return {steps: [enter("groups.change"), {key: "item.menu", form: "plan-group", answer: `f --group ${group}`}]};
  return {steps: [{key: "groups.change", form: "make", answer: group}, ...(how === "done" ? [leave("groups.change")] : [])]};
}
// Keep this group, after a trial: menu key g, the group, and out of the menu.
const keepGroupSteps = group => [{key: "item.menu", form: "choice", answer: "g"}, {key: "groups.change", form: "make", answer: group},
                                 leave("groups.change")];

// Ambitus. rows: [{number, name, range, typed}]; changedRanges: the rows with another range than the engine has. Done sends each
// of them, as Set would, and leaves; at a range that the engine refuses the form stays, and nothing after it is sent.
const changedRanges = rows => rows.filter(r => r.typed.trim() && r.typed.trim() !== r.range);
const rangeSteps = (number, range) => [{key: "ambitus.part", form: "part", answer: String(number)},
                                       {key: "ambitus.value", form: "range", answer: range}];
function ambitusSteps(rows) {
  const changed = changedRanges(rows);
  if (!changed.length) return [enter("ambitus.part")];
  return [...changed.flatMap((r, i) => { const [part, value] = rangeSteps(r.number, r.typed.trim());
    return [i ? {...part, ok: accepted} : part, value]; }), leave("ambitus.part")];
}
// The list "how it is set": auto, on, or off.
const ambitusHowSteps = (number, how) => [{key: "ambitus.part", form: "part", answer: String(number)},
  how === "auto" ? {key: "ambitus.value", form: "auto", answer: "auto"}
    : how === "on" ? {key: "ambitus.value", form: "on", answer: "on"} : {key: "ambitus.value", form: "off", answer: "off"}];
// One doubtful note (ambitus.check): a range that is typed.
const checkRangeSteps = text => /-/.test(text.trim()) ? {steps: [{key: "ambitus.check", form: "range", answer: text.trim()}]}
  : {say: "Give the lowest and the highest note, such as G3-E5."};

// Short names. rows: [{number, short, typed}]; auto gives the name by the rule back.
const shortNameSteps = (number, text) => [{key: "short.part", form: "part", answer: String(number)},
                                          {key: "short.value", form: "text", answer: text}];
const changedShort = rows => rows.filter(r => r.typed.trim() && r.typed.trim() !== r.short);
const shortSteps = rows => [...changedShort(rows).flatMap(r => shortNameSteps(r.number, r.typed.trim())), enter("short.part")];

// Settings. fields: [{key, value, was}]; who: the part, or "" for all parts. The pairs are quoted as `set` reads them (shlex).
const shq = t => /^[\w@%+=:,./-]+$/.test(t) ? t : `'${t.replace(/'/g, "'\"'\"'")}'`;
function settingSteps(who, fields) {
  const pairs = fields.filter(f => f.value !== f.was && f.value.trim()).map(f => shq(`${who ? who + ":" : ""}${f.key}=${f.value.trim()}`));
  if (!pairs.length) return [enter("item.set")];
  return [who ? {key: "item.set", form: "part-pairs", answer: pairs.join(" ")} : {key: "item.set", form: "pairs", answer: pairs.join(" ")}];
}

// Cues. c: {voice (a part number, or "word"), word, from, to, fit, noclef, nolabel, label, sync, size, anchor, align}; the texts of
// the fields, and true or false for the ticks. cueError: what the parser would refuse (cues.parse_cue_line), in its words.
const CUE_SIZE = [0.3, 1.0];                      // cues.CUE_SIZE_RANGE
const pyFloat = x => Number.isInteger(x) ? x.toFixed(1) : String(x);        // as Python prints a float
function cueError(c) {
  const f = Number(c.from), l = Number(c.to || c.from), size = Number(c.size);
  if (c.size && !(CUE_SIZE[0] <= size && size <= CUE_SIZE[1])) return `size ${pyFloat(size)}: from ${CUE_SIZE[0]} to ${pyFloat(CUE_SIZE[1])}`;
  if (c.anchor && !(f <= Number(c.anchor) && Number(c.anchor) <= l)) return `anchor=${c.anchor}: a bar of the cue, ${f} to ${l}`;
  if (c.align && Number(c.align) < 1) return `align=${c.align}: the number of a note of the cue bar, 1 or more`;
  if (c.align && (c.fit || c.sync)) return "align moves the cue as it is; it does not go with fit or sync";
  return "";
}
function cueLine(c) {                             // -> {say} or {line}
  const from = c.from.trim(), to = c.to.trim(), word = c.voice === "word", text = c.word.trim(), label = c.label.trim();
  if (!from) return {say: "Give the first bar of the cue."};
  if (word && !text) return {say: "Give the word."};
  if (!word && cueError(c)) return {say: cueError(c)};
  const head = word ? `"${text.replace(/"/g, "")}"=${from}` : `${c.voice}=${to && to !== from ? `${from}-${to}` : from}`;
  return {line: [head, c.fit ? "fit" : "", c.noclef ? "noclef" : "", c.nolabel ? "nolabel" : "", label ? shq(`label=${label}`) : "",
    c.sync ? `sync=${c.sync}` : "", ...(word ? [] : [c.size ? `size=${c.size}` : "", c.anchor ? `anchor=${c.anchor}` : "",
      c.align ? `align=${c.align}` : ""])].filter(Boolean).join(" ")};
}
// also: the other parts that get the same cue; target: the part of the form, which the engine asks again at the end.
function cueSteps(c, also, target) {
  const {say, line} = cueLine(c);
  if (say) return {say};
  return {steps: [c.voice === "word" ? {key: "cues.cue", form: "word-cue", answer: line} : {key: "cues.cue", form: "cue", answer: line},
    ...(also.length ? [leave("cues.cue"), ...also.flatMap(n => [{key: "cues.part", answer: n}, {key: "cues.cue", answer: line}, enter("cues.cue")]),
                       {key: "cues.part", answer: target}] : [])]};
}

// Bar numbers. system: the number of a system in the list of the menu; at: the place in a bar as a part of its width (a tap).
const firstBarSteps = (system, bar) => bar ? {steps: [{key: "bars.menu", form: "first-bar", answer: `f ${system}=${bar}`}]}
  : {say: "Give the number of the first bar."};
const letterSteps = text => { const bars = text.replace(/,/g, " ").trim();
  return bars ? [{key: "bars.menu", form: "letters", answer: `m ${bars}`}] : []; };
const tempoSteps = (bar, text) => bar && text.trim() ? {steps: [{key: "bars.menu", form: "tempo", answer: `t ${bar} ${text.trim()}`}]}
  : {say: "Give the bar and the text of the mark."};
const splitPercent = at => Math.round(Math.min(.95, Math.max(.05, at)) * 100);
const splitSteps = (cmd, percent) => [{key: "bars.menu", form: "add-barline", answer: `${cmd} ${percent}`}];

// Page turns of a part. The pages side by side (plan.option, no turn falls in a rest): out of the question, menu key s, the pair.
const stripSteps = pair => [enter("plan.option"), {key: "item.menu", form: "choice", answer: "s"},
                            {key: "item.set", form: "part-pairs", answer: pair}];
// Systems go from a page to the next one, or come up from it (at most `max`).
const pageDownSteps = (page, n) => [{key: "pages.move", form: "move", answer: `${page}=${n || 1}`}];
const pageUpSteps = (page, n, max) => [{key: "pages.move", form: "move", answer: `${page}=-${Math.min(max, Math.max(1, Number(n) || 1))}`}];

// Some parts (item menu r or x): the menu key with the numbers of the parts that are ticked.
const somePartsSteps = (key, numbers) => numbers.length ? {steps: [{key: "item.menu", form: "with-parts", answer: `${key} ${numbers.join(" ")}`}]}
  : {say: "Tick a part."};

// A fix of a problem (checks.py): the menu key of its question, then its typed answer. plan: the number of the part whose
// page turns the fix opens (menu key f with the part), else nothing. [] when the page has no path to the question.
const MENU_FOR = {"bars.menu": "b", "parts.staff_numbers": "p", "parts.names": "p", "ambitus.check": "k",
                  "ambitus.part": "k", "ambitus.unread": "k", "layout.pages": "f", "item.set": "s"};
function fixSteps(f, plan) {
  const key = MENU_FOR[f.in], after = [];
  if (!key) return [];
  if (f.answer && f.in === "bars.menu") after.push({key: "bars.menu", answer: f.answer}, enter("bars.menu"));
  if (f.answer && f.in === "ambitus.part")        // the part, its answer (clef G2), then out of the menu
    after.push({key: "ambitus.part", answer: f.part}, {key: "ambitus.value", form: "clef", answer: f.answer}, enter("ambitus.part"));
  if (f.in === "ambitus.check" && f.part)         // the part, then Enter: its notes in doubt (AMB-PICK cards)
    after.push({key: "ambitus.part", answer: f.part}, enter("ambitus.value"));
  if (f.answer && f.in === "ambitus.unread")      // keep or off, then out of the menu; k: the ranges form
    after.push({key: "ambitus.unread", form: {keep: "keep", off: "off", k: "type"}[f.answer], answer: f.answer},
      ...(f.answer === "k" ? [] : [enter("ambitus.part")]));
  if (f.in === "item.set")                        // menu s: the typed pair (Part:tacet=off), then back to the menu
    after.push({key: "item.set", form: "part-pairs", answer: f.answer});
  if (f.in === "parts.staff_numbers") after.push(enter("parts.names"));   // menu p: Enter passes the names, then the systems are asked
  return [plan ? {key: "item.menu", form: "plan-table", answer: `f ${plan}`} : {key: "item.menu", form: "choice", answer: key}, ...after];
}
