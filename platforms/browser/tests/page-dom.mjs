// SPDX-License-Identifier: AGPL-3.0-or-later
// Copyright (C) 2026 Nathan Wilkes
// The musician page (web/index.html) in Node, for test_browser_forms.py: its own markup and scripts run on a small DOM,
// no browser. It has what the forms of the page use, no more: no layout, no pictures, no style. A worker that only
// listens takes the place of worker.js, and reads each answer from the shared memory as worker.js does.
//   node page-dom.mjs [WEB_DIR]      then one JSON request a line, one JSON reply a line:
//   {"ask": QUESTION}   the engine asks (console.Question as JSON)
//   {"do": "JS"}        the user acts, with: click(TEXT), type(LABEL, TEXT), choose(LABEL, TEXT), tick(LABEL, ON)
//   -> {"answer": what went to the engine, or null, "value": the value of the JS}, or {"error": TEXT}
import fs from "node:fs";
import path from "node:path";
import readline from "node:readline";
import vm from "node:vm";
import {fileURLToPath} from "node:url";

const WEB = path.resolve(process.argv[2] || path.join(path.dirname(fileURLToPath(import.meta.url)), "..", "web"));
const VOID = new Set(["meta", "link", "input", "img", "br", "hr", "source"]);
const unesc = t => t.replace(/&(amp|lt|gt|quot|nbsp);/g, (_, e) => ({amp: "&", lt: "<", gt: ">", quot: '"', nbsp: " "}[e]));

class Text {
  constructor(t) { this.data = String(t); this.parentElement = null; }
  get textContent() { return this.data; }
  remove() { if (this.parentElement) this.parentElement.drop(this); }
}
class Element {
  constructor(tag) { Object.assign(this, {tagName: tag.toUpperCase(), kids: [], attrs: {}, on: {}, style: {}, dataset: {}, parentElement: null,
    hidden: false, disabled: false, checked: false, open: false, scrollTop: 0, scrollHeight: 0, clientHeight: 0, clientWidth: 0}); }
  // the tree
  drop(k) { this.kids = this.kids.filter(x => x !== k); k.parentElement = null; }
  append(...ks) { for (const k of ks) { const n = k instanceof Element || k instanceof Text ? k : new Text(k); n.remove(); n.parentElement = this; this.kids.push(n); } }
  replaceChildren(...ks) { for (const k of [...this.kids]) this.drop(k); this.append(...ks); }
  remove() { if (this.parentElement) this.parentElement.drop(this); }
  get children() { return this.kids.filter(k => k instanceof Element); }
  get lastChild() { return this.kids.at(-1) || null; }
  get all() { const out = [], walk = e => { for (const k of e.kids) if (k instanceof Element) { out.push(k); walk(k); } }; walk(this); return out; }
  byId(i) { for (const k of this.kids) if (k instanceof Element) { const hit = k.attrs.id === i ? k : k.byId(i); if (hit) return hit; } return null; }
  get textContent() { let t = ""; for (const k of this.kids) t += k.textContent; return t; }
  set textContent(t) { this.replaceChildren(...(t === "" || t === null ? [] : [new Text(t)])); }
  set innerHTML(html) { this.replaceChildren(); parse(html, this); }
  cloneNode(deep) { const c = new Element(this.tagName); Object.assign(c.attrs, this.attrs); Object.assign(c.dataset, this.dataset); c.hidden = this.hidden;
    if (deep) c.append(...this.kids.map(k => k instanceof Text ? new Text(k.data) : k.cloneNode(true))); return c; }
  // attributes, and the properties that go with them
  setAttribute(n, v) { v = String(v); if (n === "hidden" || n === "disabled" || n === "checked") this[n] = true;
    else if (n.startsWith("data-")) this.dataset[n.slice(5)] = v; else if (n === "value") this.value = v; this.attrs[n] = v; }
  getAttribute(n) { return this.attrs[n] ?? null; }
  removeAttribute(n) { delete this.attrs[n]; if (n === "hidden" || n === "disabled") this[n] = false; }
  get id() { return this.attrs.id || ""; } set id(v) { this.attrs.id = v; }
  get type() { return this.attrs.type || (this.tagName === "INPUT" ? "text" : ""); } set type(v) { this.attrs.type = v; }
  get className() { return this.attrs.class || ""; } set className(v) { this.attrs.class = String(v); }
  get classList() { const e = this, get = () => e.className.split(/\s+/).filter(Boolean), set = l => { e.className = l.join(" "); };
    return {contains: c => get().includes(c), add: (...c) => set([...new Set([...get(), ...c])]), remove: (...c) => set(get().filter(x => !c.includes(x))),
      toggle: (c, on = !get().includes(c)) => { set(on ? [...new Set([...get(), c])] : get().filter(x => x !== c)); return on; }}; }
  // the value of a field, as a browser keeps it: text; a number field takes no other text; a list has only its own options
  get options() { return this.all.filter(k => k.tagName === "OPTION"); }
  get value() { if (this.tagName === "SELECT") { const o = this.options; return o.length ? (o.find(x => x.value === this.val) || (this.val === undefined ? o[0] : {value: ""})).value : ""; }
    return this.val ?? (this.tagName === "OPTION" ? this.textContent : this.type === "checkbox" ? "on" : ""); }
  set value(v) { v = v === null ? "" : String(v); this.val = this.tagName === "INPUT" && this.type === "number" && (v.trim() === "" || !Number.isFinite(Number(v))) ? "" : v; }
  // events: the handlers that the page sets
  addEventListener(n, f) { (this.on[n] = this.on[n] || []).push(f); }
  fire(name, more = {}) { const ev = {type: name, target: this, detail: 0, preventDefault() {}, ...more};
    for (let e = this; e; e = e.parentElement) { if (typeof e[`on${name}`] === "function") e[`on${name}`](ev); (e.on[name] || []).forEach(f => f(ev)); if (name !== "focusin") break; } }
  click() { if (this.disabled) return; this.fire("click");
    if (this.tagName === "BUTTON" && this.type !== "button") for (let e = this; e; e = e.parentElement) if (e.tagName === "FORM") e.fire("submit"); }
  focus() { document.activeElement = this; this.fire("focusin"); }
  showModal() { this.open = true; } close() { this.open = false; }
  scrollIntoView() {} scrollTo() {}
  getBoundingClientRect() { return {left: 0, top: 0, width: 1, height: 1}; }
  // tag, .class, #id, their joins (button.def), a space for "inside", a comma for "or"
  matches(sel) { return sel.split(",").some(s => { const steps = s.trim().split(/\s+/); let e = this;
    if (!e.fits(steps.pop())) return false;
    while (steps.length) { const want = steps.pop(); do e = e.parentElement; while (e && !e.fits(want)); if (!e) return false; }
    return true; }); }
  fits(s) { const [, tag, rest] = /^([a-z]*\d?)(.*)$/i.exec(s);
    return (!tag || tag.toUpperCase() === this.tagName) && (rest.match(/[.#][\w-]+/g) || []).every(x => x[0] === "#" ? this.id === x.slice(1) : this.classList.contains(x.slice(1))); }
  querySelectorAll(sel) { return this.all.filter(e => e.matches(sel)); }
  querySelector(sel) { return this.querySelectorAll(sel)[0] || null; }
}
function parse(html, into) {                      // markup that the project writes itself: every tag but the VOID ones is closed
  let at = into;
  for (const [, raw, close, tag, attrs, text] of html.matchAll(/<(script|style)\b[^>]*>[\s\S]*?<\/\2>|<!--[\s\S]*?-->|<!doctype[^>]*>|<(\/?)([a-z][a-z0-9]*)((?:\s+[\w-]+(?:="[^"]*")?)*)\s*\/?>|([^<]+)/gi)) {
    if (raw) continue;
    if (text !== undefined) { at.append(unesc(text)); continue; }
    if (!tag) continue;
    if (close) { while (at !== into && at.tagName !== tag.toUpperCase()) at = at.parentElement; if (at !== into) at = at.parentElement; continue; }
    const e = new Element(tag);
    for (const [, n, , v] of attrs.matchAll(/([\w-]+)(="([^"]*)")?/g)) e.setAttribute(n, unesc(v || ""));
    at.append(e); if (!VOID.has(tag.toLowerCase())) at = e;
  }
}
const html = fs.readFileSync(path.join(WEB, "index.html"), "utf8");
const root = new Element("html"); parse(html, root);
const document = {activeElement: null, createElement: t => new Element(t), getElementById: i => root.byId(i),
  querySelector: s => root.querySelector(s), querySelectorAll: s => root.querySelectorAll(s)};
const storage = () => { const m = new Map(); return {getItem: k => m.get(k) ?? null, setItem: (k, v) => m.set(k, String(v)), removeItem: k => m.delete(k)}; };

let sab = null, worker = null;
const sent = [];                                  // what the page posts to the worker (a command, a request)
class Worker { constructor() { worker = this; } postMessage(m) { if (m.sab) sab = m.sab; else sent.push(m); } terminate() {} }
const page = vm.createContext({document, Worker, TextEncoder, URLSearchParams, console, Image: class extends Element { constructor() { super("img"); } },
  Blob: class {}, URL: {createObjectURL: () => "blob:x", revokeObjectURL() {}}, SharedArrayBuffer, Atomics, Uint8Array, Int8Array, Int32Array, Option: null,
  crossOriginIsolated: true, devicePixelRatio: 1, scrollY: 0, scrollTo() {}, open() {}, addEventListener() {}, confirm: () => true,
  matchMedia: () => ({matches: true}), localStorage: storage(), sessionStorage: storage(), location: {search: "", reload() {}},
  navigator: {deviceMemory: 4, hardwareConcurrency: 4}, fetch: async () => ({ok: false}), setInterval: () => 1, clearInterval() {}, setTimeout: () => 1, clearTimeout() {}});
page.self = page.window = page;
for (const [, src, body] of html.matchAll(/<script(?:\s+data-probe|\s+src="([^"?]+)[^"]*")?>([\s\S]*?)<\/script>/g)) {
  const file = src && [path.join(WEB, src), path.join(WEB, "vendor", src)].find(f => fs.existsSync(f));
  if (src && !file) throw new Error(`the page loads ${src}, which is not in ${WEB}`);
  vm.runInContext(file ? fs.readFileSync(file, "utf8") : body, page, {filename: src || "index.html"});
}
worker.onmessage({data: {ready: true, version: "test", info: []}});

function answered() {                             // the answer in the shared memory, as waitAnswer of worker.js reads it
  const flag = new Int32Array(sab, 0, 2);
  if (Atomics.load(flag, 0) !== 1) return null;
  Atomics.store(flag, 0, 0);
  return new TextDecoder().decode(new Uint8Array(sab, 8, Atomics.load(flag, 1)).slice());
}
// What the user can do: only what shows (no `hidden` on it or around it) and what is not disabled.
const shows = e => { for (let x = e; x; x = x.parentElement) if (x.hidden) return false; return true; };
const labelled = e => e.id && root.all.find(l => l.tagName === "LABEL" && (l.htmlFor || l.attrs.for) === e.id);
const label = e => e.getAttribute("aria-label") || (labelled(e) ? labelled(e).textContent.trim() : "") || (e.parentElement && e.parentElement.tagName === "LABEL" ? e.parentElement.textContent : e.textContent).trim();
const screen = () => ["q", "pick"].flatMap(i => document.getElementById(i).all).filter(shows);
function one(kind, name, nth = 0) {
  const fits = screen().filter(e => kind(e) && label(e) === name);
  if (!fits[nth]) throw new Error(`no "${name}" on the page; it has: ${screen().filter(kind).map(label).join(" | ")}`);
  if (fits[nth].disabled) throw new Error(`"${name}" is off`);
  return fits[nth];
}
const field = e => ["INPUT", "SELECT"].includes(e.tagName);
const user = {
  click: (name, nth) => { one(e => e.tagName === "BUTTON", name, nth).click(); },
  type: (name, text) => { const f = one(e => e.tagName === "INPUT" && e.type !== "checkbox", name); f.focus(); f.value = text; },
  choose: (name, text) => { const f = one(e => e.tagName === "SELECT", name), o = f.options.find(x => x.textContent === text);
    if (!o) throw new Error(`"${name}" has no "${text}": ${f.options.map(x => x.textContent).join(" | ")}`); f.value = o.value; f.fire("change"); },
  tick: (name, on = true) => { one(e => e.type === "checkbox", name).checked = on; },
  value: name => one(field, name).value,
  alerts: () => screen().filter(e => e.getAttribute("role") === "alert" && e.textContent).map(e => e.textContent),
  text: () => document.getElementById("q").all.filter(shows).filter(e => !e.children.length).map(e => e.textContent).filter(Boolean).join("\n"),
  buttons: () => screen().filter(e => e.tagName === "BUTTON").map(label), screen, label, shows, page, sent, document,
  inPage: code => vm.runInContext(code, page)};

function serve(line) {
  try {
    const r = JSON.parse(line);
    let value = null;
    if (r.ask) worker.onmessage({data: {ask: r.ask.text, question: r.ask, context: r.ask.context || ""}});
    else value = new Function(...Object.keys(user), `return (${r.do})`)(...Object.values(user)) ?? null;
    return {answer: answered(), value};
  } catch (e) { return {error: String(e && e.stack || e).slice(0, 1500)}; }
}
if (process.argv[1] === fileURLToPath(import.meta.url))
  readline.createInterface({input: process.stdin}).on("line", l => process.stdout.write(JSON.stringify(serve(l)) + "\n"));
export {document, page, serve, user};
