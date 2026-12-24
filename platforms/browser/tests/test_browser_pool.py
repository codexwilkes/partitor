# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Nathan Wilkes
"""Tests for two workers that analyse the pages of one score (web/pool.js, partitor_browser/pool.py and helper.py). They
run on Linux: web/pool.js with two threads of Node, the Python side with a stand-in for the second worker that analyses its
pages with the real helper.py. tests/test_packs.py loads them; test_browser_node.py runs both sides in Pyodide."""
import contextlib
import io
import json
import shutil
import subprocess
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[3]
HERE = Path(__file__).resolve().parent
WEB = ROOT / "platforms" / "browser" / "web"
for p in (ROOT / "lib", ROOT / "platforms" / "browser", HERE):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

import test_browser_ahead as ahead_tests  # noqa: E402

from partitor import build, cli_common, hooks, stagecache  # noqa: E402
from partitor_browser import ahead, helper, pack, pool  # noqa: E402

try:
    import pymupdf
except ImportError:                                  # the tests that need it skip
    pymupdf = None

# Two threads of Node with web/pool.js. The helper thread "analyses" a page in MS milliseconds: its file is the page number,
# PAGE bytes long. `body` is the main worker's side.
THREADS = r"""
const { Worker, isMainThread, workerData, parentPort } = require("node:worker_threads");
const { POOL, poolMain, poolWork, poolClear, poolLeave } = require(process.argv[1]);
const sleep = ms => Atomics.wait(new Int32Array(new SharedArrayBuffer(4)), 0, 0, ms);
const helperCode = `
  const { parentPort } = require("node:worker_threads");
  const { POOL, poolWork, poolClear, poolLeave } = require(${JSON.stringify(process.argv[1])});
  const sleep = ms => Atomics.wait(new Int32Array(new SharedArrayBuffer(4)), 0, 0, ms);
  parentPort.on("message", ({ctl, slots, port}) => {
    let score = null;
    port.on("message", d => {
      if (d.score) { score = d.score; score.set = JSON.parse(score.json); poolClear(ctl); }
      const set = score.set;
      poolWork(ctl, slots, score.table, p => {
        for (let i = 0; i < 10; i++) { sleep(set.ms / 10); if (poolLeave(ctl, score.table, p)) return null; }
        if (set.silent) sleep(1e6);
        if (set.bad === p) throw new Error("bad page");
        return {bytes: new Uint8Array(set.large === p ? POOL.SLOT_BYTES + 1 : set.size || 100).fill(p), seconds: 1.25};
      });
    });
    Atomics.store(ctl, POOL.STATE, POOL.READY);
  });`;
const sent = [], helpers = [];
const post = (m, t) => { sent.push(Object.keys(m.helper)[0]);
  if (m.helper.start) { const w = new Worker(helperCode, {eval: true}); helpers.push(w); w.postMessage(m.helper.start, t); ctl = m.helper.start.ctl; } };
let ctl = null;
const ready = async () => { while (Atomics.load(ctl, POOL.STATE) !== POOL.READY) await new Promise(r => setTimeout(r, 5)); };
const until = (f, ms = 5000) => { const t = Date.now(); while (!f()) { if (Date.now() - t > ms) throw new Error("too long: " + f); sleep(5); } };
(async () => { const main = poolMain(post); BODY })().then(r => { console.log(JSON.stringify(r)); helpers.forEach(w => w.terminate()); process.exit(0); },
  e => { console.error(e); process.exit(1); });
"""


@unittest.skipIf(shutil.which("node") is None, "needs node")
class SharedMemoryTests(unittest.TestCase):
    def run_js(self, body: str):
        r = subprocess.run(["node", "-e", THREADS.replace("BODY", body), str(WEB / "pool.js")], capture_output=True, text=True, timeout=60)
        self.assertEqual(r.returncode, 0, r.stderr[-1500:])
        return json.loads(r.stdout.splitlines()[-1])

    def test_each_page_is_done_once_and_both_workers_work(self):
        got = self.run_js("""
          main.hold(); await ready(); main.open(JSON.stringify({ms: 20}), new Uint8Array(3), 12);
          for (let p = 0; p < 12; p++) main.want(p, true);
          main.go();
          const mine = [], theirs = [];
          const collect = () => { for (let p = 0; p < 12; p++) { const b = main.take(p); if (b) theirs.push([p, b.length, b[0], b[b.length - 1], main.seconds(p)]); } };
          for (;;) { collect(); let p = 0; while (p < 12 && !main.claim(p)) p++; if (p < 12) { mine.push(p); sleep(30); } else if (mine.length + theirs.length < 12) main.wait(200); else break; }
          return {mine, theirs};""")
        self.assertEqual(sorted(got["mine"] + [t[0] for t in got["theirs"]]), list(range(12)))
        self.assertTrue(got["mine"] and got["theirs"], got)
        for p, length, first, last, seconds in got["theirs"]:
            self.assertEqual((length, first, last, seconds), (100, p, p, 1.25))

    def test_a_page_that_is_not_wanted_any_more_is_left(self):
        got = self.run_js("""
          main.hold(); await ready(); main.open(JSON.stringify({ms: 400}), new Uint8Array(1), 4);
          main.want(0, true); main.go();
          until(() => main.claimed(0) === POOL.HELPER);
          main.want(0, false); main.want(3, true); const t = Date.now();
          until(() => main.claimed(3) !== POOL.FREE); const ms = Date.now() - t;
          return {ms, first: main.claimed(0), free: main.claim(0)};""")
        self.assertLess(got["ms"], 350)
        self.assertEqual((got["first"], got["free"]), (0, True))

    def test_an_error_and_a_large_file_give_the_page_to_the_main_worker(self):
        got = self.run_js("""
          main.hold(); await ready(); main.open(JSON.stringify({ms: 10, bad: 0, large: 1}), new Uint8Array(1), 3);
          for (let p = 0; p < 3; p++) main.want(p, true);
          main.go(); until(() => main.claimed(2) === POOL.DONE);
          return [main.claimed(0), main.claimed(1), main.claim(0), main.claim(1), main.claim(2)];""")
        self.assertEqual(got, [4, 4, True, True, False])      # LOST

    def test_full_slots_make_the_helper_wait(self):
        got = self.run_js("""
          main.hold(); await ready(); main.open(JSON.stringify({ms: 1}), new Uint8Array(1), 9);
          for (let p = 0; p < 9; p++) main.want(p, true);
          main.go(); until(() => main.claimed(3) === POOL.DONE && main.claimed(4) === POOL.HELPER); sleep(150);
          const waits = main.claimed(4) === POOL.HELPER && main.claimed(5) === POOL.FREE && main.quiet() < 300;
          const all = []; until(() => { for (let p = 0; p < 9; p++) { const b = main.take(p); if (b) all.push(b[50]); } return all.length === 9; });
          return {waits, all};""")
        self.assertTrue(got["waits"])
        self.assertEqual(sorted(got["all"]), list(range(9)))

    def test_a_silent_helper_loses_its_page_and_a_late_result_is_not_used(self):
        got = self.run_js("""
          main.hold(); await ready(); main.open(JSON.stringify({ms: 20, silent: true}), new Uint8Array(1), 2);
          main.want(0, true); main.go(); until(() => main.claimed(0) === POOL.HELPER); sleep(100);
          main.quiet(); const ms = main.wait(120); main.lost(0);
          return {ms, mine: main.claim(0), late: main.take(0) === undefined};""")
        self.assertGreaterEqual(got["ms"], 100)
        self.assertEqual((got["mine"], got["late"]), (True, True))

    def test_a_new_score_ends_the_one_before(self):
        got = self.run_js("""
          main.hold(); await ready(); main.open(JSON.stringify({ms: 300}), new Uint8Array(1), 2);
          main.want(0, true); main.go(); until(() => main.claimed(0) === POOL.HELPER);
          main.open(JSON.stringify({ms: 10, size: 7}), new Uint8Array(1), 2); main.want(1, true); main.go();
          until(() => main.claimed(1) === POOL.DONE);
          return [main.take(1).length, main.claimed(0)];""")
        self.assertEqual(got, [7, 0])

    def test_the_page_ends_only_a_helper_that_nobody_holds(self):
        got = self.run_js("""
          const out = []; out.push(main.hold(), main.hold()); main.letGo(); main.letGo(); out.push(sent.join());
          const end = () => Atomics.compareExchange(ctl, POOL.LEASE, POOL.FREE_LEASE, POOL.ENDED) === POOL.FREE_LEASE;   // onHelper of index.html
          out.push(main.hold(), end()); main.letGo(); out.push(end(), main.hold(), sent.join());                          // a new helper
          Atomics.store(ctl, POOL.STATE, POOL.FAILED); out.push(main.hold(), sent.length);
          return out;""")
        self.assertEqual(got, [True, True, "start,idle", True, False, True, True, "start,idle,idle,start", False, 4])


class FakePool:
    """partitorPool of web/pool.js for one thread: the helper analyses its page (helper.py) when the main worker sleeps or looks
    for a sign of it. dies: it takes a page and never answers. helps: False when no helper can start."""

    def __init__(self, dies=False, helps=True) -> None:
        self.dies, self.helps, self.score, self.calls, self.did, self.idle = dies, helps, False, [], [], 0
        self.ready = False                           # it loads: the main worker has the first page

    def hold(self):
        self.calls.append("hold")
        return self.helps

    def open(self, text, data, count):
        helper.open_score(text, data)
        self.calls.append("open")
        self.score, self.wanted, self.claims, self.files = True, set(), dict.fromkeys(range(count), pool.FREE), {}

    def has_score(self):
        return self.score

    def want(self, p, yes):
        (self.wanted.add if yes else self.wanted.discard)(p)

    def go(self):
        if self.ready and pool.HELPER not in self.claims.values():
            p = next((p for p in sorted(self.wanted) if self.claims[p] == pool.FREE), None)
            if p is not None:
                self.claims[p] = pool.HELPER

    def finish(self):
        p = next((p for p, c in self.claims.items() if c == pool.HELPER), None) if self.score else None
        if p is None or self.dies:
            return
        kept, self.now = pack.POLL["fn"], p
        try:
            data = helper.analyse(p)
            self.claims[p] = pool.FREE if data is None else pool.DONE
            self.files[p] = data
        except ValueError as e:
            self.claims[p] = pool.LOST
            self.calls.append(str(e))
        finally:
            pack.POLL["fn"] = kept
        self.go()

    def claim(self, p):
        if self.claims[p] not in (pool.FREE, pool.LOST):
            return False
        self.claims[p], self.ready = pool.MAIN, True
        self.go()
        return True

    def free(self, p):
        self.claims[p] = pool.FREE

    def lost(self, p):
        self.claims[p] = pool.LOST

    def claimed(self, p):
        return self.claims[p]

    def take(self, p):
        self.claims[p] = pool.TAKEN
        self.did.append(p + 1)
        return self.files.pop(p)

    def seconds(self, p):
        return 1.5

    def quiet(self):
        self.finish()
        return 0.0

    def wait(self, ms):
        self.finish()
        return pool.SILENT_MS + 1.0 if self.dies else 0.0

    def letGo(self):
        self.idle += self.score
        self.score = False


@unittest.skipIf(pymupdf is None, "needs pymupdf")
class TwoWorkersTests(ahead_tests.NewTests):
    """`new` with the second worker: the same item as without it (the tests of NewTests run here again, with both)."""
    fake: "FakePool | None" = None

    def setUp(self):
        super().setUp()
        self.fake = FakePool()
        folder = Path(tempfile.mkdtemp(prefix="helper-"))
        self.addCleanup(shutil.rmtree, folder, True)
        for obj, name, value in ((helper, "FOLDER", folder / "h"), (pool, "_score", None)):
            p = mock.patch.object(obj, name, value)
            p.start()
            self.addCleanup(p.stop)
        self.addCleanup(helper.close)

    def worker_functions(self, work):
        """The second worker, when the first one works ahead."""
        return {"partitorPool": self.fake, "partitorHelperLeave": lambda: self.fake.now not in self.fake.wanted} if work else {}

    def test_a_range_with_the_page_in_work_uses_it(self):
        """Page 1 is done and page 2 is at the helper when the answer comes: page 1 is not used."""
        plain = self.plain()
        got, _, _ = self.new("two-range", "2-3", during=3)
        self.same(plain, got)
        self.assertEqual(self.fake.did, [2, 3])
        self.assertEqual(sum(f.endswith(".pcache") for f in got), 2)          # page 1 stays out of the item

    def test_the_answer_leaves_out_the_page_of_the_helper(self):
        plain, _, _ = self.new("plain-one", "1", work=False)
        got, _, _ = self.new("two-one", "1", during=1)
        self.same(plain, got)
        self.assertEqual(sum(f.endswith(".pcache") for f in got), 1)

    def plain_all(self):
        """plain_all -> the item of all pages without the second worker and without work ahead (made once)."""
        cls = type(self)
        if not hasattr(cls, "_plain_all"):
            cls._plain_all = self.new("plain-all", "", work=False)[0]
        return cls._plain_all

    def test_all_pages_ahead_give_the_same_item(self):
        plain = self.plain_all()
        got, log, late = self.new("two-all", "")
        self.same(plain, got)
        self.assertIn("analysis cache: 2 of 3 page(s) found", log)  # page 3 is in work at the helper at this moment
        self.assertEqual((self.fake.did, late), ([2, 3], [2]))
        self.assertEqual(self.fake.calls, ["hold", "open", "hold"])     # the question and `detect` use one table
        self.assertEqual(self.fake.idle, 1)

    def test_the_answer_pieces_goes_on_with_the_same_work(self):
        got, log, _ = self.new("two-pieces", "pieces", "")
        self.same(self.plain_all(), got)
        self.assertEqual(self.fake.calls.count("open"), 1)
        self.assertNotIn("stopped", log)

    def test_the_answer_comes_at_once(self):
        """No work ahead: `detect` starts the helper, and both share the pages."""
        with mock.patch.object(ahead.Ahead, "step", return_value=False):
            got, log, _ = self.new("two-now", "")
        self.same(self.plain_all(), got)
        self.assertEqual(self.fake.did, [2, 3])                     # 1 is the main worker's
        self.assertNotIn("analysis cache", log)

    def test_a_dead_helper_costs_nothing(self):
        self.fake = FakePool(dies=True)
        got, _, _ = self.new("two-dead", "")
        self.same(self.plain_all(), got)
        self.assertEqual((self.fake.did, self.rc), ([], 0))

    def test_no_helper_can_start(self):
        self.fake = FakePool(helps=False)
        got, _, _ = self.new("two-none", "")
        self.same(self.plain_all(), got)
        self.assertNotIn("open", self.fake.calls)

    def test_another_key_at_the_helper_gives_nothing(self):
        """The helper has another version of a file: the names differ, so its pages are not used."""
        real = helper.open_score

        def other(text, data):
            real(json.dumps({**json.loads(text), "dpi": 300}), data)
        with mock.patch.object(helper, "open_score", other):
            got, _, _ = self.new("two-key", "")
        self.same(self.plain_all(), got)
        self.assertEqual(self.fake.did, [])
        self.assertIn("another key than the main worker", " ".join(self.fake.calls))

    def test_an_error_of_the_pool_is_one_line(self):
        with mock.patch.object(ahead.Ahead, "step", return_value=False), \
                mock.patch.object(pool.Score, "collect", side_effect=RuntimeError("no memory")):
            got, log, _ = self.new("two-error", "")
        self.same(self.plain_all(), got)
        self.assertEqual(log.count("(two workers stopped: RuntimeError: no memory)"), 1)


class PoolRulesTests(unittest.TestCase):
    def tearDown(self):
        hooks.uninstall()

    def js(self, **kw):
        return mock.patch.dict(sys.modules, {"js": types.SimpleNamespace(**kw)})

    def test_the_hook_is_there_only_with_a_pool_and_the_kernels(self):
        self.assertIsNone(pack.page_pool())                          # no module js
        with self.js(partitorPool=1, partitorKernels=1):
            self.assertIs(pack.page_pool(), pool.analyse)
        with self.js(partitorPool=1):
            self.assertIsNone(pack.page_pool())
        with self.js(partitorKernels=1):
            self.assertIsNone(pack.page_pool())

    def test_a_short_score_has_one_worker(self):
        cache = stagecache.StageCache(Path("/nowhere"), "0" * 64, 400, True, "env")
        fake = FakePool()
        with self.js(partitorPool=fake, partitorKernels=1):
            self.assertIsNone(pool.begin(cache, bytes, pool.MIN_PAGES - 1, 400, {}))
        self.assertEqual(fake.calls, [])

    def test_a_short_rest_does_not_start_the_helper(self):
        fake = FakePool()
        cache = mock.Mock()
        cache.present.side_effect = lambda pages, base, joins: int(pages[0] < 3)
        with self.js(partitorPool=fake, partitorKernels=1):
            pool.analyse(Path("/nowhere.pdf"), 400, [0, 1, 2, 3, 4], {}, cache)
        self.assertEqual((fake.calls, fake.idle), ([], 0))

    def test_linux_has_no_pool_and_the_page_loop_does_the_work(self):
        self.assertIsNone(hooks.page_pool())
        cache = mock.Mock()
        build._pages_first(Path("x.pdf"), 400, [0], {}, cache)
        cache.present.assert_not_called()
        calls = []
        with mock.patch.object(hooks, "page_pool", lambda: lambda *a: calls.append(a)):
            build._pages_first(Path("x.pdf"), 400, [0, 1], {}, None)      # the cache is off: nowhere to put a page
            build._pages_first(Path("x.pdf"), 400, [0, 1], {1: (2,)}, cache)
        self.assertEqual(calls, [(Path("x.pdf"), 400, [0, 1], {1: (2,)}, cache)])

    def test_the_estimate_says_up_to_with_two_workers(self):
        with mock.patch.object(hooks, "can_fork", lambda: False):
            self.assertIn(", about 14 minute(s)", cli_common.time_text(12, 12, 70.0))
            with mock.patch.object(hooks, "page_pool", lambda: print):
                self.assertIn(", up to about 14 minute(s)", cli_common.time_text(12, 12, 70.0))
                self.assertNotIn("up to", cli_common.time_text(1, 12, 70.0))


class PageTests(unittest.TestCase):
    """The page starts and ends the helper; web/worker.js is both workers."""

    @classmethod
    def setUpClass(cls):
        cls.html = (WEB / "index.html").read_text(encoding="utf-8")
        cls.worker = (WEB / "worker.js").read_text(encoding="utf-8")

    def test_only_a_large_enough_computer_has_a_helper(self):
        line = self.html[self.html.index("const workersAsked"):self.html.index("const HELPER_IDLE_MS")]
        if shutil.which("node") is None:
            self.skipTest("needs node")
        cases = [("", 8, 8), ("", 16, 12), ("", 4, 8), ("", 8, 4), ("", None, 8), ("?workers=1", 8, 8), ("?workers=2", None, 2),
                 ("?kernels=0&workers=2", 4, 4), ("?workers=22", 4, 4)]
        script = ("const cases = JSON.parse(process.argv[1]); console.log(JSON.stringify(cases.map(([search, mem, cores]) =>"
                  " new Function('location', 'navigator', process.argv[2] + '; return TWO_WORKERS')"
                  "({search}, {deviceMemory: mem ?? undefined, hardwareConcurrency: cores}))))")
        r = subprocess.run(["node", "-e", script, json.dumps(cases), line], capture_output=True, text=True, timeout=60)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(json.loads(r.stdout), [True, True, False, False, False, False, True, True, False])

    def test_the_page_starts_and_ends_the_helper(self):
        self.assertIn('<script src="pool.js?v=__BUILD__"></script>', self.html)
        self.assertIn("w.postMessage({sab, intr, two: TWO_WORKERS});", self.html)
        self.assertIn('new Worker("worker.js?v=__BUILD__&helper=1")', self.html)
        self.assertIn("if (d.helper) onHelper(d.helper);", self.html)
        lost = self.html[self.html.index("lost: () => {"):]
        self.assertIn("endHelper();", lost[:lost.index("}});")])     # another tab took the library
        self.assertNotIn("pool.js", (WEB / "dev.html").read_text(encoding="utf-8"))      # the developer page: one worker

    def test_the_helper_has_no_library_and_asks_for_the_same_files(self):
        part = self.worker[self.worker.index("async function helperStart"):self.worker.index("onmessage = async")]
        for no in ("IDBFS", "journal", "setStdin", "syncfs", "partitorAsk"):
            self.assertNotIn(no, part)
        for yes in ('await fetchEngine(build)', "oneBuild(build);", "unpackSitePyc(py, build)", "loadKernels(build)", "loadOcr()", "poolWork(ctl, slots, score.table"):
            self.assertIn(yes, part)
        self.assertIn('const V = QUERY.has("v") ? "?v=" + QUERY.get("v") : "";', self.worker)     # the same addresses: one download
        self.assertIn("const ready = HELPER ? new Promise(() => {}) : (async () => {", self.worker)


if __name__ == "__main__":
    unittest.main()
