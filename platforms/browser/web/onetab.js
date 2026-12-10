// SPDX-License-Identifier: AGPL-3.0-or-later
// Copyright (C) 2026 Nathan Wilkes and partitor contributors
// One tab only (gap G3 of docs/CLI-WEB-PARITY.md; platforms/browser/README.md, "Limits"). The
// library is one IndexedDB folder for the whole site, and WebAssembly has no file lock, so two
// tabs that run partitor can overwrite each other's work. index.html and dev.html hold the same
// Web Lock (LOCK_NAME) while they are open.
//   partitorOneTab({start, blocked, lost, log})
// start(): the lock is held (or the browser has no Web Locks): start the worker. Called once.
// blocked(useAnyway): another tab holds the lock; the worker is not started. useAnyway() takes the
//   lock from the other tab ({steal: true}), then start() runs.
// lost(): another tab took the lock: stop the worker as a close of the tab does.
// log(text): a reason for the Log. It fails open: without navigator.locks, or when a request fails
// for a reason other than a steal, start() runs as before (the lock never keeps the page from starting).
"use strict";
const LOCK_NAME = "partitor-library";
self.partitorOneTab = ({start, blocked, lost, log}) => {
  let started = false;
  const go = () => { if (!started) { started = true; start(); } };
  if (!navigator.locks || typeof navigator.locks.request !== "function") {
    log("One tab: this browser has no Web Locks; partitor starts without the check for a second tab.");
    go(); return;
  }
  const hold = steal => navigator.locks.request(LOCK_NAME, steal ? {steal: true} : {ifAvailable: true}, lock => {
    if (lock === null) { blocked(() => hold(true)); return undefined; }
    go();
    return new Promise(() => {});              // held while the page is open
  }).catch(e => {
    if (started && e && e.name === "AbortError") { lost(); return; }   // another tab took the lock
    log(`One tab: the lock failed (${e}); partitor starts without it.`);
    go();
  });
  hold(false);
};
