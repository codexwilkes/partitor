// SPDX-License-Identifier: AGPL-3.0-or-later
// Copyright (C) 2026 Nathan Wilkes
// The helper: a second Web Worker that analyses pages at the same time as the main worker (docs/BROWSER-INTERNALS.md,
// "Two workers"). worker.js loads this file in both. The main worker is blocked while a command runs, so it cannot read
// a message: everything it must see is in shared memory, and Atomics decide who takes a page.
//
// CTL (Int32): the state of the helper, its beat (it counts up while the helper works), who holds the helper, and one
// cell a slot (0 = free, 1 = full). SLOTS: the bytes of the finished pages, one page a slot.
// TABLE (Int32, one a score): stop, a counter of the changes, then WANTED, CLAIM, SLOT, LENGTH and CENTISECONDS of each page.
"use strict";
const POOL = {
  STATE: 0, BEAT: 1, LEASE: 2, SLOT0: 3,                         // cells of CTL
  LOADING: 0, READY: 1, FAILED: 2,                                // STATE
  FREE_LEASE: 0, HELD: 1, ENDED: 2,                               // LEASE: the page ends a helper only when nobody holds it
  STOP: 0, CHANGE: 1, HEAD: 2, ROW: 5,                            // cells of TABLE
  WANTED: 0, CLAIM: 1, SLOT: 2, LENGTH: 3, CENTI: 4,              // cells of a page in TABLE
  FREE: 0, MAIN: 1, HELPER: 2, DONE: 3, LOST: 4, TAKEN: 5,        // CLAIM
  SLOTS: 4, SLOT_BYTES: 8 << 20,                                  // a cache file of a page has about 0.6 MB
};
const poolCell = (page, what) => POOL.HEAD + page * POOL.ROW + what;
function poolChanged(table) { Atomics.add(table, POOL.CHANGE, 1); Atomics.notify(table, POOL.CHANGE); }

// poolMain(post) -> the object partitorPool of the main worker, for partitor_browser/pool.py. post(message, transfer) sends
// a message to the page, which starts and ends the helper ({helper: {start: {...}}}, {helper: {idle: true}}).
function poolMain(post) {
  let ctl = null, slots = null, port = null, table = null, beat = 0, beatAt = 0;
  const claim = p => Atomics.load(table, poolCell(p, POOL.CLAIM));
  return {
    // hold() -> true: there is a helper, and the page will not end it now. A new one starts when none runs (it loads while
    // the main worker goes on). false: a helper could not start before, so there is none in this session.
    hold() {
      if (ctl !== null && Atomics.load(ctl, POOL.STATE) === POOL.FAILED) return false;
      if (ctl !== null && (Atomics.load(ctl, POOL.LEASE) === POOL.HELD
          || Atomics.compareExchange(ctl, POOL.LEASE, POOL.FREE_LEASE, POOL.HELD) === POOL.FREE_LEASE)) return true;
      ctl = new Int32Array(new SharedArrayBuffer(4 * (POOL.SLOT0 + POOL.SLOTS)));
      slots = new Uint8Array(new SharedArrayBuffer(POOL.SLOTS * POOL.SLOT_BYTES));
      table = null;
      Atomics.store(ctl, POOL.LEASE, POOL.HELD);
      const channel = new MessageChannel();
      port = channel.port1;
      post({helper: {start: {ctl, slots, port: channel.port2}}}, [channel.port2]);
      return true;
    },
    // letGo(): the analysis ended; the page ends the helper after a while (its memory), unless hold() comes first
    letGo() {
      this.end();
      if (ctl !== null && Atomics.compareExchange(ctl, POOL.LEASE, POOL.HELD, POOL.FREE_LEASE) === POOL.HELD) post({helper: {idle: true}});
    },
    // open(json, pdf, count): a new score with its settings; the helper leaves the score before
    open(json, pdf, count) {
      this.end();
      table = new Int32Array(new SharedArrayBuffer(4 * (POOL.HEAD + count * POOL.ROW)));
      port.postMessage({score: {table, json, pdf}}, [pdf.buffer]);
    },
    end() {
      if (table !== null) { Atomics.store(table, POOL.STOP, 1); poolChanged(table); }
      table = null;
    },
    has_score: () => table !== null,
    want(p, yes) { Atomics.store(table, poolCell(p, POOL.WANTED), yes ? 1 : 0); },
    go() { port.postMessage({go: true}); },                       // the helper looks for a page again
    // claim(p) -> true when the page is now the main worker's: nobody had it, or the helper lost it
    claim(p) {
      const c = poolCell(p, POOL.CLAIM);
      return Atomics.compareExchange(table, c, POOL.FREE, POOL.MAIN) === POOL.FREE
        || Atomics.compareExchange(table, c, POOL.LOST, POOL.MAIN) === POOL.LOST;
    },
    free(p) { Atomics.store(table, poolCell(p, POOL.CLAIM), POOL.FREE); },
    lost(p) { Atomics.compareExchange(table, poolCell(p, POOL.CLAIM), POOL.HELPER, POOL.LOST); },
    claimed: claim,
    // take(p) -> the cache file of a page that the helper finished, or undefined; its slot is free again
    take(p) {
      if (claim(p) !== POOL.DONE) return undefined;
      const slot = Atomics.load(table, poolCell(p, POOL.SLOT)), from = slot * POOL.SLOT_BYTES;
      const bytes = slots.slice(from, from + Atomics.load(table, poolCell(p, POOL.LENGTH)));
      Atomics.store(table, poolCell(p, POOL.CLAIM), POOL.TAKEN);
      Atomics.store(ctl, POOL.SLOT0 + slot, 0); Atomics.notify(ctl, POOL.SLOT0 + slot);
      return bytes;
    },
    seconds: p => Atomics.load(table, poolCell(p, POOL.CENTI)) / 100,
    // wait(ms): sleep until the helper changes a page, ms at most. -> the milliseconds since the helper last gave a sign
    wait(ms) {
      Atomics.wait(table, POOL.CHANGE, Atomics.load(table, POOL.CHANGE), ms);
      return this.quiet();
    },
    quiet() {
      const b = Atomics.load(ctl, POOL.BEAT), now = performance.now();
      if (b !== beat || beatAt === 0) { beat = b; beatAt = now; }
      return now - beatAt;
    },
  };
}

// poolWork(ctl, slots, table, analyse): the loop of the helper: take the next wanted page that is free, analyse it, put its
// file in a slot. It ends when no page is left or the score is over. analyse(page) -> {bytes, seconds}, or null when
// it left the page (poolLeave said so). An error, or a file that is too large: the page is lost, and the main worker does it.
function poolWork(ctl, slots, table, analyse) {
  const count = (table.length - POOL.HEAD) / POOL.ROW;
  const stopped = () => Atomics.load(table, POOL.STOP) !== 0;
  const next = () => {
    for (let p = 0; p < count; p++) {
      if (Atomics.load(table, poolCell(p, POOL.WANTED)) !== 0
          && Atomics.compareExchange(table, poolCell(p, POOL.CLAIM), POOL.FREE, POOL.HELPER) === POOL.FREE) return p;
    }
    return -1;
  };
  const freeSlot = () => {                                         // -> a slot, or -1 when the score is over
    for (;;) {
      for (let i = 0; i < POOL.SLOTS; i++) if (Atomics.load(ctl, POOL.SLOT0 + i) === 0) return i;
      if (stopped()) return -1;
      Atomics.add(ctl, POOL.BEAT, 1);
      Atomics.wait(ctl, POOL.SLOT0, 1, 100);
    }
  };
  const put = (p, value) => {                                      // not when the main worker took the page back (lost)
    const mine = Atomics.compareExchange(table, poolCell(p, POOL.CLAIM), POOL.HELPER, value) === POOL.HELPER;
    poolChanged(table);
    return mine;
  };
  while (!stopped()) {
    const p = next();
    if (p < 0) return;
    Atomics.add(ctl, POOL.BEAT, 1);
    let got;
    try { got = analyse(p); }
    catch (e) { console.debug(`[helper] page ${p + 1}: ${String(e).slice(-300)}`); put(p, POOL.LOST); continue; }
    if (got === null) { put(p, POOL.FREE); continue; }
    if (got.bytes.length > POOL.SLOT_BYTES) { put(p, POOL.LOST); continue; }
    const slot = freeSlot();
    if (slot < 0) return;
    slots.set(got.bytes, slot * POOL.SLOT_BYTES);
    Atomics.store(table, poolCell(p, POOL.SLOT), slot);
    Atomics.store(table, poolCell(p, POOL.LENGTH), got.bytes.length);
    Atomics.store(table, poolCell(p, POOL.CENTI), Math.round(got.seconds * 100));
    Atomics.store(ctl, POOL.SLOT0 + slot, 1);
    if (!put(p, POOL.DONE)) Atomics.store(ctl, POOL.SLOT0 + slot, 0);
  }
}
// poolClear(ctl): all slots are free: the helper calls it before a new score (only the helper fills a slot, so no page of
// the score before can come after this)
function poolClear(ctl) { for (let i = 0; i < POOL.SLOTS; i++) Atomics.store(ctl, POOL.SLOT0 + i, 0); }
// poolLeave(ctl, table, p) -> true when the helper must leave page p: the score is over, or the page is not wanted any more.
// The kernels and the OCR call it (pack.POLL), so it is also the beat of the helper.
function poolLeave(ctl, table, p) {
  Atomics.add(ctl, POOL.BEAT, 1);
  return Atomics.load(table, POOL.STOP) !== 0 || Atomics.load(table, poolCell(p, POOL.WANTED)) === 0;
}
if (typeof module !== "undefined") module.exports = { POOL, poolCell, poolMain, poolWork, poolClear, poolLeave };
