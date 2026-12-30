# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Nathan Wilkes
"""The menu, main and the sandbox check."""
from __future__ import annotations

import argparse
import os
import shlex
import sys
import time
from pathlib import Path

import yaml

from . import VERSION, answers, cli_items, console, hooks, library, outfile, record, runlog
from .cli_bars import cmd_bars
from .cli_common import _lib_or_die, cmd_set, menu_notes, record_warning, settings_data, settings_lines
from .checks import built_parts, job_steps, problems
from .cli_review import (
    cmd_check, cmd_help, cmd_history, cmd_show, history_data, last_change, show_problems, take_back_entry,
    take_back_last)
from .cli_items import (
    cmd_analyse, cmd_contract, cmd_expand, cmd_list, cmd_meta, cmd_new, cmd_proof, cmd_reid,
    cmd_pages, cmd_plan, cmd_rename, cmd_repage, item_matches, list_page_size,
)
from .cli_cues import CUE_OPTIONS, cmd_cue, cmd_cues
from .cli_parts import ambitus_menu, ask_part, cmd_groups, cmd_parts, short_menu
from .config import LAYOUT_DEFAULTS, PAGE_HEADER_SP, PAPER, PART_LAYOUT_KEY, SKIP_KEY
from .console import Abort, BOLD, DIM, RST, YLW, _die, _note, _warn, ask, columns
from .library import (
    ItemBusy,
    SET_KEYS, _id_parts, find_item, id_order, inbox_pdfs, item_dirs, item_id, item_line,
    item_mtime, item_status, library_root, load_item, parse_parts, part_layout, set_value, work_mark,
)


_ITEM_LEFT = [
    "EDIT (saved, not built)",
    "t  title, composer",
    "p  part names",
    "b  bar numbers and marks",
    "g  groups",
    "k  ambitus",
    "h  short names",
    "l  layout: paper, pages",
    "e  larger staff size",
    "c  smaller staff size",
    "s  set key=value",
]
_ITEM_RIGHT = [
    "CHECK AND BUILD",
    "a  analyse again",
    "v  review",
    "o  open problems",
    "z  take back the last change  (z N)",
    "r  build  (r Trombones, r 2-4)",
    "",
    "ADVANCED",
    "u  cues: another voice above a rest",
    "f  fit: paper, staff size, turns",
    "m  move page turns",
    "x  repage: turns while resting (kept)",
    "Enter  back",
]
ITEM_MENU_HELP = (columns(_ITEM_LEFT, _ITEM_RIGHT)
                  + "\n  A part key takes a part: l Trombones. Without one it asks.")
# The keys of the help as (key, label) for the question protocol (a page shows buttons); "" = Enter.
ITEM_MENU_CHOICES = tuple((ln[0], ln[3:].split("  (")[0]) for ln in _ITEM_LEFT + _ITEM_RIGHT
                          if len(ln) > 3 and ln[0].islower() and ln[1:3] == "  ") + (("", "back"),)


def menu_outputs(data: dict) -> list[dict]:
    """menu_outputs -> the outputs of the item (library.build_names) for item.menu data
    `outputs` (0.49.0): number, name, extracted, group. A page asks some of them for r and x."""
    skip, nparts = set(data.get(SKIP_KEY) or []), len(data.get("parts") or [])
    return [{"number": n, "name": nm, "extracted": nm not in skip, "group": n > nparts}
            for n, nm in library.build_names(data) if nm != "-"]


def menu_part(data: dict, text: str) -> tuple[bool, str | None]:
    """menu_part -> (ok, part) for a key that acts on one part or on all (e, c, l).
    No text: ask (None = all parts). Text names a part as `rebuild` takes it. A wrong
    name or more than one part: a warning, and ok is False."""
    if not text:
        return True, ask_part(data)
    try:
        names = parse_parts(data, [text])
    except ValueError as e:
        _warn(f"part:  {e}")
        return False, None
    if names is None:                       # every part
        return True, None
    if len(names) != 1:
        _warn(f"part:  one part or all, not {', '.join(names)}")
        return False, None
    return True, names[0]


def layout_menu(data: dict, part: str | None) -> None:
    """Menu key l: paper, then the number of pages, of one part or all. Each prompt
    has the current value as its default. Only a changed value is saved."""
    lay = part_layout(data, part)
    now = {k: set_value(k, lay.get(SET_KEYS[k][0])) for k in ("paper", "pages")}
    if part is None:
        plays = (data.get("layout") or {}).get(PART_LAYOUT_KEY) or {}
        own = [n for n, v in plays.items() if {"paper", "page_count"} & set(v)]
        if own:
            _note(f"layout:  {', '.join(own)}: own paper or pages; a value for all parts "
                  "does not replace it")
    new = {"paper": ask(f"paper ({', '.join(SET_KEYS['paper'][1])})", now["paper"], key="layout.paper",
                        kind="choice", item=data.get("id"), choices=[(p, p) for p in SET_KEYS["paper"][1]]),
           "pages": ask("pages (auto or 1-99)", now["pages"], key="layout.pages", item=data.get("id"))}
    pre = f"{part}:" if part else ""
    pairs = [f"{pre}{k}={v.lower()}" for k, v in new.items() if v.lower() != now[k]]
    if answers.forms_of("layout.pages", new["pages"]) is None:     # set refuses it, as before
        pairs = [f"{pre}pages={new['pages'].lower()}"]
    if pairs:
        cmd_set(argparse.Namespace(id=data["id"], pairs=pairs, build=False))


SAID_LINES = 30       # item.menu data.said: the last lines a menu command printed


def item_menu(item: Path) -> None:
    """Menu for one item (DESIGN.md §6.2 sketch). Letters act at once."""
    iid = item_id(item)
    said, trial = "", {}
    try:                                  # an unfinished new: its next question first
        cli_items.resume_new(item)
    except ItemBusy:
        _warn(f"{iid}: in use by another partitor command")
    except SystemExit:                    # _die inside: the menu shows the item
        pass
    while True:
        if not item.is_dir():                 # renamed (t, rename): find it by its id
            try:
                item = find_item(item.parent, iid)
            except ValueError:
                return
        data = load_item(item)
        console.event("item", folder=item.name, id=iid)     # the page shows this item's proof
        record_warning(item, data)                          # saved by a newer partitor (0.38.0)
        if (an_ := record.analyse_note(data)) and record.first_time(iid, "analyse"):
            _note(an_)
        probs = problems(data)
        console.event("problems", id=iid, problems=probs)
        print(f"\n {BOLD}{item_line(item, data)}{RST}")
        st_ = item_status(data)
        print(f"  status: {st_}" + (f" — {', '.join(data['pending'])}" if data.get("pending") else ""))
        print(ITEM_MENU_HELP)
        try:
            raw = ask(">", key="item.menu", kind="menu", item=iid, choices=ITEM_MENU_CHOICES,
                      data={"problems": probs, "steps": job_steps(data, probs),
                            "built": built_parts(data), "change": last_change(item),
                            "said": said, "outputs": menu_outputs(data), **history_data(item),
                            "notes": menu_notes(item, data), **({"trial": trial} if trial else {})},
                      help=[pr["help"] for pr in probs]).strip()
        except Abort:
            return
        k, _, rest = raw.partition(" ")             # r Trombones: a key and its words
        k = k.lower()
        ns = argparse.Namespace(id=data["id"], build=False)
        trial = {}                             # f --group: data.trial of the next menu only (G7)
        with console.said() as out_:           # what the command prints: data.said of the next menu
            try:
                if not k:                              # Enter: back
                    return
                if answers.forms_of("item.menu", raw) is None:      # no form of the answer list
                    _warn(f"menu:  no key {k}")
                elif k in ("e", "c", "l"):
                    ok, part = menu_part(data, rest.strip())
                    if not ok:                     # its warning is the said text
                        pass
                    elif k == "l":
                        layout_menu(data, part)
                    else:
                        step = cmd_expand if k == "e" else cmd_contract
                        step(argparse.Namespace(id=data["id"], build=False, part=part))
                elif k == "k":
                    try:                          # the menu read the piece before the question
                        with library.item_lock(item):
                            ambitus_menu(load_item(item))
                    except ItemBusy:
                        _warn(f"{iid}: in use by another partitor command")
                elif k == "h":
                    short_menu(data)
                elif k == "s":
                    for ln in settings_lines(data):      # as `set ID` prints them (0.49.0)
                        print(ln)
                    err = ""
                    while True:                          # a value that set refuses: the form again (P-590)
                        v = ask("key=value (e.g. gap=11 title=\"…\")", "", key="item.set", item=iid,
                                data={**settings_data(data), **({"error": err} if err else {})})
                        # an answer of no form (no key=value): set refuses it, as before
                        if not v:
                            break
                        try:
                            pairs = shlex.split(v)
                        except ValueError as e:         # a quote not closed (it stopped the menu)
                            _warn(f"set:  {e}: {v}")
                            break
                        refused: list[str] = []         # (forms_of None: set refuses it itself)
                        cmd_set(argparse.Namespace(id=data["id"], pairs=pairs, build=False, refused=refused))
                        if not refused:
                            break
                        err = refused[0]
                elif k == "b":
                    cmd_bars(ns)
                elif k == "p":
                    cmd_parts(ns)
                elif k == "g":
                    cmd_groups(ns)
                elif k == "u":
                    cmd_cues(argparse.Namespace(id=data["id"], build=False, part=rest.strip() or None))
                elif k == "t":
                    cmd_meta(ns)
                elif k == "a":
                    cmd_analyse(ns)
                elif k == "r":
                    cli_items.cmd_rebuild(argparse.Namespace(id=data["id"], build=False, parts=rest.split(),
                                                   jobs=None))
                elif k == "x":
                    cmd_repage(argparse.Namespace(id=data["id"], parts=rest.split()))
                elif k == "f":
                    trial = plan_menu(str(data["id"]), rest.split())
                elif k == "m":
                    part = rest.strip() or ask_part(data)
                    if part:
                        rows: list[dict] = []
                        cmd_pages(argparse.Namespace(id=data["id"], part=part, move=[], clear=False, dry_run=False,
                                                     rows_out=rows))
                        mv = ask("move (PAGE=N, e.g. 26=1; Enter = no)", "", key="pages.move", item=iid,
                                 data={"part": part, "pages": rows}).strip()
                        # PAGE=N, or clear (0.50.0: as pages --clear); an answer of no form goes to
                        # pages, which refuses it with its own text, as before
                        if mv:
                            clear = answers.forms_of("pages.move", mv) == ["clear"]
                            cmd_pages(argparse.Namespace(id=data["id"], part=part, move=[] if clear else [mv],
                                                         clear=clear, dry_run=False))
                elif k == "v":
                    cmd_show(ns)
                elif k == "o":
                    show_problems(item, data, probs)
                elif k == "z":
                    if rest.strip().isdigit():          # z N: change N of the history (0.49.0)
                        take_back_entry(item, int(rest))
                    else:
                        take_back_last(item)
                else:
                    _warn(f"menu:  no key {k}")
            except SystemExit:            # _die inside a command: stay in the menu
                pass
            except Abort:
                pass
        said = "\n".join(out_.getvalue().strip("\n").splitlines()[-SAID_LINES:])


DOCS_URL = "https://partitor.ca"
RECENT_KEYS = "ABCDE"     # menu: the five items changed last
RECENT_MIN_ITEMS = 9      # the recent block shows from this many items on


def menu_key(item: Path, year: int) -> str:
    """menu_key -> the item's stable menu number: its serial for this
    year ('12' = 2026-10-0012, as every command takes it), year-serial for
    another year ('2025-14')."""
    ip = _id_parts(item.name)
    if not ip:
        return item.name
    return str(ip[2]) if ip[0] == year else f"{ip[0]}-{ip[2]}"


def cmd_menu(a: argparse.Namespace) -> int:
    """No command: the library, newest first, each item under its stable
    serial number; from RECENT_MIN_ITEMS items on, the five changed last
    first as A-E (operator request 2026-10-25: numbers for muscle memory, letters for
    the piece just worked on). /words filters both, + / - pages, * marks
    work pending, n new from inbox."""
    share, lib = _lib_or_die()
    words, page = "", 0
    first_draw = True                       # the docs line shows at start, not at each redraw
    size = list_page_size()
    year = time.localtime().tm_year

    seen: dict[Path, dict | None] = {}      # one draw: each score.yaml is read once (None = unreadable)

    def data_of(d: Path) -> dict | None:
        if d not in seen:
            try:
                seen[d] = load_item(d)
            except (OSError, yaml.YAMLError):
                seen[d] = None
        return seen[d]

    def mark(d: Path) -> str:
        data = data_of(d)
        return "*" if data is None else work_mark(d, data)

    def line(key: str, d: Path) -> str:
        data = data_of(d)
        if data is None:
            return f"  *{key:>7}  {library.unread_line(d)}"
        try:
            return f"  {work_mark(d, data)}{key:>7}  {item_line(d, data)}"
        except (OSError, yaml.YAMLError):
            return f"  *{key:>7}  {library.unread_line(d)}"

    def open_item(d: Path) -> None:
        try:
            item_menu(d)
        except library.ScoreFileError as e:     # damaged: the other pieces stay in reach
            _warn(f"menu:  {e}")

    while True:
        seen.clear()                        # another command may have changed an item
        allit = sorted(item_dirs(lib), key=id_order, reverse=True)
        items = [d for d in allit if not words or item_matches(d, words, data_of(d) or {})]
        recent = sorted(items, key=item_mtime, reverse=True)[:len(RECENT_KEYS)] \
            if len(allit) >= RECENT_MIN_ITEMS else []
        pages = max(1, -(-len(items) // size))
        page = min(page, pages - 1)
        waiting = len(inbox_pdfs(share))
        print(f"\n{BOLD}partitor {VERSION}{RST}  ({lib})"
              + (f"  filter: {words}  ({len(items)} of {len(allit)})" if words else ""))
        if first_draw:
            print(f"  {DIM}Documentation: {DOCS_URL}{RST}")
            first_draw = False
        if not items:
            print("  (no item matches)" if words else "  (library empty)")
        if recent:
            print("  recent:")
            for ltr, d in zip(RECENT_KEYS, recent):
                print(line(ltr, d))
            print("  all (newest first):")
        shown = items[page * size:(page + 1) * size]
        for d in shown:
            print(line(menu_key(d, year), d))
        nav = []
        if pages > 1:
            nav.append(f"page {page + 1}/{pages}: + next  - back")
        nav.append("/words filter" + ("  / clears" if words else ""))
        print(f"  n  new from inbox ({waiting} waiting)   {'   '.join(nav)}   q quit"
              + ("   * = work pending" if any(mark(d) == "*" for d in recent + shown) else ""))
        try:
            k = ask(">", "q", key="library.menu", kind="menu").strip()
        except Abort:
            return 0
        if answers.forms_of("library.menu", k) is None:      # no form of the answer list
            _warn(f"menu:  no item {k}")
            continue
        if k.startswith("/"):
            words, page = k[1:].strip(), 0
            continue
        if k == "+":
            page = min(page + 1, pages - 1)
            continue
        if k == "-":
            page = max(0, page - 1)
            continue
        if k.lower() == "q":
            return 0
        if k.lower() == "n":
            try:
                cmd_new(argparse.Namespace(n=None))
            except SystemExit:
                pass
            continue
        if len(k) == 1 and k.upper() in RECENT_KEYS and recent:
            i_ = RECENT_KEYS.index(k.upper())
            if i_ < len(recent):
                open_item(recent[i_])
            continue
        if k:
            try:
                open_item(find_item(lib, k))      # 12, 2025-14, 2026-10-0012
            except ValueError:
                _warn(f"menu:  no item {k}")


def kernels_state() -> str:
    """kernels_state -> what runs the kernels: 'Rust' when a kernel of the installed pack gives an answer here (in the
    sandbox: its library can be read and loaded), else 'none' or 'built, but they do not run', with what runs then."""
    fn = hooks.divide()
    if fn is not None:
        import numpy as np
        if fn(np.full((1, 1), 100, np.uint8), np.full((1, 1), 200, np.uint8)) is not None:
            return "Rust"
    return f"{'none' if fn is None else 'built, but they do not run'} (OpenCV and numpy, the same output)"


def sandbox_check(library: bool = False) -> int:
    """sandbox_check -> 0 when this process runs as the sandbox expects
    (DESIGN.md §8): not root, no network sockets, read-only system, /root
    hidden, working folder writable; with library: inbox/ and library/ of the
    library folder writable. The line `kernels` says whether the Rust kernels run; both
    answers are ok. One line per item; used by the installer."""
    import socket
    import tempfile
    import pwd
    res = []
    user = pwd.getpwuid(os.geteuid()).pw_name
    res.append(("user", user, os.geteuid() != 0))
    try:
        socket.socket(socket.AF_INET, socket.SOCK_STREAM).close()
        res.append(("network", "open", False))
    except OSError:
        res.append(("network", "blocked", True))
    try:
        tempfile.TemporaryFile(dir="/usr").close()
        res.append(("system", "writable", False))
    except OSError:
        res.append(("system", "read-only", True))
    try:
        hidden = not os.listdir("/root")
    except OSError:
        hidden = True
    res.append(("/root", "hidden" if hidden else "visible", hidden))
    try:
        tempfile.TemporaryFile(dir=".").close()
        res.append(("work", "writable", True))
    except OSError:
        res.append(("work", "not writable", False))
    if library:
        root = library_root()
        for sub_ in ("inbox", "library"):
            d = root / sub_
            try:
                tempfile.TemporaryFile(dir=d).close()
                res.append((f"library {sub_}", f"writable ({d})", True))
            except OSError as e:
                res.append((f"library {sub_}", f"not writable ({d}: {e.strerror})", False))
    res.append(("kernels", kernels_state(), True))
    for name, val, good in res:
        print(f"{'ok  ' if good else 'FAIL'} {name}: {val}")
    return 0 if all(g for _, _, g in res) else 1


def plan_parser() -> argparse.ArgumentParser:
    """plan_parser -> the parser of `partitor plan`. The command has its own parser and is
    listed in the main --help by a stub parser that is never run."""
    pn = argparse.ArgumentParser(
        prog="partitor plan",
        description="Options of a part: paper, staff size, page turns and fold-outs, estimated "
                    "from the saved systems (read-only). With a part and a number: set that option "
                    "(saved, not built; then partitor rebuild).")
    pn.add_argument("id", help="12 or 2026-10-0012")
    pn.add_argument("words", nargs="*", metavar="PART [N]",
                    help="a part or group, then the option number to set; default: groups "
                         "and parts with a bad turn")
    pn.add_argument("--group", action="append", default=[], metavar="NAME=PARTS",
                    help="try a group the item does not have, e.g. AltTen=Alto,Tenor (part names "
                         "or numbers): built in a temporary copy and shown; repeat for more groups")
    pn.add_argument("--all", action="store_true",
                    help="show every option (default: the option as built and the best of each paper)")
    return pn


def plan_args(argv: list[str]) -> argparse.Namespace:
    """plan_args -> the arguments of `partitor plan`."""
    return plan_parser().parse_args(argv)


def group_words(words: list[str]) -> list[str]:
    """group_words -> the words of a menu answer, each `--group` with the text up to the next option
    as one value: `--group High voices=1, 2` (a name may have a space; the page sends it as it is).
    No shell rules: the ' of "Viola d'amore" is a letter. Quotes around the whole value go."""
    out: list[str] = []
    for w in words:
        if out and out[-1].startswith("--group=") and not w.startswith("--"):
            out[-1] += w if out[-1] == "--group=" else f" {w}"
        else:
            out.append("--group=" if w == "--group" else w)
    return [f"--group={w[9:-1]}" if w.startswith(('--group="', "--group='")) and w[-1] == w[8] and len(w) > 9 else w
            for w in out]


def plan_menu(iid: str, words: list[str]) -> dict:
    """plan_menu -> the trial for the next item.menu data (`f --group Name=PARTS`, G7 0.60.0),
    else {}. Item-menu key f (0.49.0): the table as `plan` prints it; for one part named
    (`f PART`), then the question plan.option: a row number sets that option as `plan ID PART N`
    does. A trial group asks no question: nothing is saved, and the page shows its rows (read
    only) with Keep this group. `partitor plan` itself does not ask (G0, scripts)."""
    a = plan_args([iid, *group_words(words)])
    a.rows_out, a.left_out, a.strip_out = {}, {}, {}
    if a.group:
        a.trial_out = {}
        cli_items.cmd_plan(a)
        specs = dict(s.partition("=")[::2] for s in a.group)
        return {"groups": [{"name": nm, "keep": f"{nm}={specs.get(nm, '')}", **v}
                           for nm, v in a.trial_out.items()]} if a.trial_out else {}
    cli_items.cmd_plan(a)
    named = words and not (len(words) >= 2 and words[-1].isdigit())
    if not named or len(a.rows_out) != 1:
        return {}
    from .partplan import STRIP_LINE
    nm, opts = next(iter(a.rows_out.items()))
    wide = a.left_out.get(nm, "")                       # the sizes left out: too wide (P-579)
    v = ask(f"option to set for {nm} (Enter = none)", "", key="plan.option", item=iid,
            data={"part": nm, "options": opts, **({"left_out": wide} if wide else {}),
                  **({"strip": {"text": STRIP_LINE, "cmd": a.strip_out[nm]}} if nm in a.strip_out else {})}).strip()
    if not v:
        return {}
    if answers.forms_of("plan.option", v) is None:          # no form of the answer list
        _warn(f"plan:  option {v}: give the number of a row (#)")
        return {}
    cli_items.cmd_plan(plan_args([iid, *words, v]))
    return {}


STOPPED_EXIT = 130          # Ctrl-C: the shell code of SIGINT (128 + 2)


def main() -> int:
    """main -> exit code of the command. Ctrl-C prints one line, not a traceback (0.8.45): a
    build that stops leaves parts/ as it was (it builds into parts.new/). With PARTITOR_LOG_DIR
    set, the run is also written to a log file (runlog.py, 0.8.66)."""
    record.new_command()                      # each notice once per command (0.38.0)
    if sys.argv[1:2] != ["log"]:               # reading a log adds no log
        runlog.start(sys.argv[1:])
    status: object = "exception"
    try:
        status = _guarded()
        return status
    except SystemExit as e:
        status = 0 if e.code is None else e.code
        raise
    except Exception:
        runlog.crash()
        raise
    finally:
        runlog.finish(status)


def _guarded() -> int:
    try:
        return _main()
    except outfile.WriteDenied as e:
        _die(str(e), hooks.locked_hint())
    except library.ScoreFileError as e:
        _die(str(e), "Put back a good copy of the file, or take the folder out of the library")
    except KeyboardInterrupt:
        print(f"\n{BOLD}{YLW}stopped (Ctrl-C).{RST} A build that stops leaves parts/ as it was; "
              "run the command again.", file=sys.stderr)
        return STOPPED_EXIT


def apply_pack() -> None:
    """apply_pack: a platform pack is installed (hooks.install, DESIGN.md §12.6): prepare its
    console and put its values into the core. On Linux this runs only with the Rust kernels (platforms/linux).
    Values go into module data (vision._TESS: path, runner, id; library.LIBRARY_DEFAULT; console._UI:
    the question and event handlers; accel.ACCEL: the kernel functions), so the
    modules of the stage-cache hash never import hooks. vision is imported here, not at the top, and only for a pack with
    its own OCR: it loads the image packages, which a light command (--version, list) must not load."""
    from . import accel
    hooks.console_init()
    tess, runner = hooks.tesseract_path(), hooks.ocr_runner()
    if tess or runner is not None:
        from . import vision
        if tess:
            vision._TESS["path"] = tess
        if runner is not None:
            vision._TESS["runner"] = runner
            vision._TESS["id"] = hooks.ocr_id()
    lib = hooks.default_library()
    if lib:
        library.LIBRARY_DEFAULT = lib
    console._UI["ask"] = hooks.ask_handler()
    console._UI["event"] = hooks.event_handler()
    accel.ACCEL.update({name: getattr(hooks, name)() for name in accel.ACCEL})


def build_parser() -> argparse.ArgumentParser:
    """build_parser -> the argument parser of every command. tools/build-cli-doc.py reads it."""
    p = argparse.ArgumentParser(prog="partitor", description="Split a score PDF into parts.")
    p.add_argument("--version", action="version", version=f"partitor {VERSION}")
    sub = p.add_subparsers(dest="cmd")
    sub.add_parser("menu", help="recent items and new from inbox (default)")
    nw = sub.add_parser("new", help="wizard for an inbox PDF")
    nw.add_argument("n", nargs="?", help="inbox number (default: ask)")
    nw.add_argument("--jobs", help="worker processes of the analysis and the build: a number "
                    "or auto (default: PARTITOR_JOBS, else auto)")
    ls_ = sub.add_parser("list", help="all library items, or those matching words")
    ls_.add_argument("words", nargs="*", help="e.g. Schein (composer, title, part, id)")
    sub.add_parser("show", help="one item: status, parts, settings and what is not built yet"
                   ).add_argument("id", help="12 or 2026-10-0012")
    ck = sub.add_parser("check", help="one item: the open problems, worst first, with the "
                        "answers that fix them")
    ck.add_argument("id", help="12 or 2026-10-0012")
    ck.add_argument("--json", action="store_true", help="the list as JSON")
    sub.add_parser("help", help="what a problem of check means and what to do"
                   ).add_argument("kind", nargs="?", help="e.g. bars.count (default: list the kinds)")
    hi = sub.add_parser("history", help="one item: the saved choices; --back N takes one back")
    hi.add_argument("id", help="12 or 2026-10-0012")
    hi.add_argument("--back", type=int, metavar="N", help="put back the values from before entry N")
    sub.add_parser("plan", help="choose paper, staff size and fold-outs of a part by its page turns "
                   "(read-only until you pick an option; partitor plan --help)")
    rb = sub.add_parser("rebuild", help="build; with parts or groups: only those "
                        "(the other part files stay); an interrupted new goes on first")
    rb.add_argument("id", help="12 or 2026-10-0012")
    rb.add_argument("parts", nargs="*", metavar="PART",
                    help="numbers (3, 2-4), names (Trombones, Bass Trombone) or all; "
                         "default: every part")
    rb.add_argument("--jobs", help="worker processes: a number or auto "
                    "(default: PARTITOR_JOBS, else auto)")
    pg = sub.add_parser("pages", help="the pages of a built part and the turn after each; "
                        "--move PAGE=N moves a system to the next page")
    pg.add_argument("id", help="12 or 2026-10-0012")
    pg.add_argument("part", help="one part or group, name or number")
    pg.add_argument("--move", action="append", metavar="PAGE=N",
                    help="move the last N systems of PAGE to the next page (N negative: bring the "
                         "first systems of the next page up); the part is paged again")
    pg.add_argument("--clear", action="store_true", help="drop the manual page breaks and the pins of the part")
    pg.add_argument("--dry-run", action="store_true", help="show the pages after --move, save nothing")
    rp = sub.add_parser("repage", help="new page breaks from the saved systems: turns while "
                        "resting, manual breaks (no analysis, no build)")
    rp.add_argument("id", help="12 or 2026-10-0012")
    rp.add_argument("parts", nargs="*", metavar="PART",
                    help="numbers, names or all; default: every built part")
    sub.add_parser("proof", help="draw proof.pdf again (names, ambitus, bar numbers, letters)"
                   ).add_argument("id", help="12 or 2026-10-0012")
    edit_help = {
        "expand": "one step larger: one more page, then more space between staves",
        "contract": "one step smaller: one page less, then less space between staves",
        "bars": "bar numbers, rehearsal and tempo marks (menu)",
        "parts": "part names, parts not extracted, parts joined (menu)",
        "groups": "group scores: several parts printed together (menu)",
        "meta": "title, subtitle and composer (menu)"}
    for name in ("expand", "contract", "bars", "parts", "groups", "meta"):
        sp_ = sub.add_parser(name, help=f"{edit_help[name]}; saved, not built "
                             "(--build: build too)")
        sp_.add_argument("id", help="12 or 2026-10-0012")
        if name in ("expand", "contract"):
            sp_.add_argument("part", nargs="?", help="one part or group only (default: all)")
        sp_.add_argument("--build", action="store_true", help="build after the edit")
    cu = sub.add_parser("cues", help="cues of one part: small staves of another voice above a rest "
                        "(menu; saved, not built)", description="Cues of one part or group (a menu).\n\n"
                        + CUE_OPTIONS, formatter_class=argparse.RawDescriptionHelpFormatter)
    cu.add_argument("id", help="12 or 2026-10-0012")
    cu.add_argument("part", nargs="?", help="one part or group (default: choose in the menu)")
    cu.add_argument("--build", action="store_true", help="build after the edit")
    c1 = sub.add_parser("cue", help="the same cues for several parts: cue ID 3=97-98 --parts Tenore,5 "
                        "(saved, not built)", description="The same cues for several parts or groups. "
                        'An entry is VOICE=BARS and options, or "word"=BAR.\n\n' + CUE_OPTIONS,
                        formatter_class=argparse.RawDescriptionHelpFormatter)
    c1.add_argument("id", help="12 or 2026-10-0012")
    c1.add_argument("lines", nargs="+", metavar="ENTRY", help='3=97-98 (voice and bars; options after, in one '
                    'quoted line: "3=97-98 fit sync=3") or "Canto"=97 (a word)')
    c1.add_argument("--parts", required=True, help="parts or groups: names or numbers, comma separated")
    c1.add_argument("--build", action="store_true", help="build after the edit")
    sub.add_parser("reid", help="old YYYY-NNN item: new id YYYY-MM-NNNN (renames files)"
                   ).add_argument("id", help="12 or 2026-10-0012 (the old id)")
    sub.add_parser("rename", help="folder name follows the title and composer"
                   ).add_argument("id", help="12 or 2026-10-0012")
    an = sub.add_parser("analyse", help="analyse the source again (proof, allocation)")
    an.add_argument("id", nargs="?", help="12 or 2026-10-0012 (or --all)")
    an.add_argument("--yes", action="store_true", help="ask nothing; open choices stay for rebuild")
    an.add_argument("--all", action="store_true", help="every library item, as --yes")
    an.add_argument("--join", action="append", default=[], metavar="pP:N",
                    help="no system ends after staff N of source page P: two systems the analysis "
                         "took apart are one (p5:4); saved, kept by every analysis; then analyse")
    an.add_argument("--unjoin", action="append", default=[], metavar="pP:N",
                    help="take a join back")
    an.add_argument("--split", action="append", default=[], metavar="pP:N",
                    help="a system ends after staff N of source page P: a system that the analysis "
                         "took as one is two (p5:4), the reverse of --join; saved, kept by every "
                         "analysis; then analyse")
    an.add_argument("--unsplit", action="append", default=[], metavar="pP:N",
                    help="take a split back")
    an.add_argument("--drop", action="append", default=[], metavar="pP.sN",
                    help="leave a whole system out (a title, a piece of another work above the "
                         "music): p1.s1; no part reads it, it counts no bars, every analysis "
                         "keeps it; not analysed, not built")
    an.add_argument("--undrop", action="append", default=[], metavar="pP.sN",
                    help="put a dropped system back (choices ask for its parts)")
    st = sub.add_parser("set", help="change settings; saved, not built (--build: build too)")
    st.add_argument("id", nargs="?", default=None, help="12 or 2026-10-0012; none: the library defaults")
    st.add_argument("pairs", nargs="*", metavar="key=value",
                    help="title=..., gap=11, pages=3, ...; one part: \"Continuo:pages=4\"; "
                         "none: list every key with its value and default; with no id: "
                         "page_header_sp=6 (a default of the whole library)")
    st.add_argument("--build", action="store_true", help="build after the change")
    lg = sub.add_parser("log", help="print a run log (needs PARTITOR_LOG_DIR; docs/OPERATING.md)")
    lg.add_argument("which", nargs="?", default="1",
                    help="1 = the newest log (default), 2 = the one before, or a file name")
    lg.add_argument("--tail", type=int, default=0, metavar="N", help="only the last N lines")
    lg.add_argument("--list", action="store_true", help="one line per run (the newest 20)")
    pc = sub.add_parser("pieces", help="list the pieces of a PDF: runs of music pages "
                        "(no library, no files written)")
    pc.add_argument("pdf", help="the score PDF")
    d = sub.add_parser("detect", help="analyse a PDF without the library: writes layout.yaml and "
                       "the preview (then edit it, then build)")
    d.add_argument("pdf", help="the score PDF")
    d.add_argument("--pages", help="pages to analyse: N or A-B (default: all)")
    d.add_argument("--parts", default="", help="part names, comma separated, top staff first "
                    "(default: read from the printed labels)")
    d.add_argument("--title", default="", help="title (default: read from the PDF)")
    d.add_argument("--subtitle", default="", help="subtitle")
    d.add_argument("--composer", default="", help="composer (default: read from the PDF)")
    d.add_argument("--dpi", type=int, default=400, help="analysis resolution (400)")
    d.add_argument("--page-header-sp", dest="page_header_sp", type=float,
                   default=PAGE_HEADER_SP,
                   help="text above a page's first staff farther than this, in staff spaces, "
                        "is dropped (page title, running header)")
    d.add_argument("--out", help="output folder (default: <pdf name>.partitor next to the PDF)")
    d.add_argument("--force", action="store_true", help="overwrite an existing layout.yaml")
    d.add_argument("--jobs", help="worker processes for the page analysis: a number or auto "
                   "(default: PARTITOR_JOBS, else auto)")
    b = sub.add_parser("build", help="build the parts of a PDF from its layout.yaml (no library); "
                       "options override the layout")
    b.add_argument("pdf", help="the score PDF (run detect first)")
    b.add_argument("--pages", help="pages to build: N or A-B (as in detect)")
    b.add_argument("--out", help="folder of layout.yaml and the parts (default: <pdf name>.partitor next to the PDF)")
    b.add_argument("--paper", choices=sorted(PAPER), help="paper size (letter)")
    b.add_argument("--scale", type=float, help="largest size, 1 = source size (default: up to "
                   "--max-staff-mm)")
    b.add_argument("--gap", type=float, help="staff spaces between staves, the widest (10)")
    b.add_argument("--min-gap", dest="gap_min", type=float,
                   help="smallest space between staves, to save a page turn (7)")
    b.add_argument("--clearance", type=float, help="least space between the ink of two systems, "
                   "in staff spaces (1)")
    b.add_argument("--page-count", dest="page_count", type=int, help="force this many pages")
    b.add_argument("--min-staff-mm", dest="min_staff_mm", type=float,
                   help="smallest staff height, mm (5)")
    b.add_argument("--ink", choices=["normal", "darker"], help="ink strength (normal)")
    b.add_argument("--bar-numbers", dest="bar_numbers", choices=["start", "none"],
                   help="bar number at each system start, or none (start)")
    b.add_argument("--bar-raise", dest="bar_raise", type=float,
                   help="least height of a bar number above the staff, staff spaces (1)")
    b.add_argument("--bar-size", dest="bar_size", type=float,
                   help="bar number size, staff spaces (2)")
    b.add_argument("--margin-top", dest="margin_top", type=float, help="top margin, mm (15)")
    b.add_argument("--margin-bottom", dest="margin_bottom", type=float,
                   help="bottom margin, mm (15)")
    b.add_argument("--margin-side", dest="margin_side", type=float, help="side margin, mm (15)")
    b.add_argument("--gutter", type=float, help="mm added at the spine in double-sided print (5)")
    b.add_argument("--duplex", choices=["auto", "on", "off"],
                   help="double-sided print; auto = over 2 pages (auto)")
    b.add_argument("--large", choices=["on", "off"],
                   help="also a large-print copy per part (on)")
    b.add_argument("--max-staff-mm", dest="max_staff_mm", type=float,
                   help="largest staff height, mm (8)")
    b.add_argument("--title-page", dest="title_page", choices=["auto", "off"],
                   help="title page for 3+ pages of music printed double-sided (auto)")
    b.add_argument("--rests", choices=["compress", "keep"],
                   help="compress = empty staves and rest-only bars become multi-bar rests "
                        "(compress)")
    b.add_argument("--rest-bar", dest="rest_bar", choices=["engraved", "bold", "heavy"],
                   help="H-bar of a multi-bar rest: engraved = thin serifs (as in Bravura), "
                        "bold = thicker, heavy = the look of 0.8.30 (engraved)")
    b.add_argument("--jobs", help="worker processes: a number or auto (default: PARTITOR_JOBS, else auto)")
    b.add_argument("--only", nargs="+", metavar="NAME", help="build these parts or groups only")
    return p


def _main() -> int:
    if "--sandbox-check" in sys.argv[1:2]:
        return sandbox_check(library="--library" in sys.argv[2:3])
    if hooks.PACK is not None:
        apply_pack()
    if hasattr(os, "geteuid") and os.geteuid() == 0 and os.environ.get("PARTITOR_ALLOW_ROOT") != "1" \
            and sys.argv[1:2] not in (["--version"], ["-h"], ["--help"]):
        _die("the engine does not run as root (it parses PDFs from the internet)",
             "Use /usr/local/sbin/partitor: it runs the engine as user partitor "
             "in a sandbox.")
    if sys.argv[1:2] == ["plan"]:
        return cmd_plan(plan_args(sys.argv[2:]))
    p = build_parser()
    a = p.parse_args()
    if a.cmd in ("pieces", "detect", "build"):
        from . import build        # the image libraries load only for these commands
        return {"pieces": build.cmd_pieces, "detect": build.cmd_detect,
                "build": build.cmd_build}[a.cmd](a)
    cmds = {"menu": cmd_menu, "new": cmd_new, "list": cmd_list, "show": cmd_show, "check": cmd_check, "help": cmd_help, "history": cmd_history,
            "set": cmd_set, "expand": cmd_expand, "contract": cmd_contract,
            "rebuild": cli_items.cmd_rebuild, "pages": cmd_pages, "repage": cmd_repage, "bars": cmd_bars, "parts": cmd_parts,
            "proof": cmd_proof,
            "groups": cmd_groups, "cues": cmd_cues, "cue": cmd_cue, "meta": cmd_meta, "analyse": cmd_analyse,
            "reid": cmd_reid, "rename": cmd_rename,
            "log": lambda a: runlog.show_log(a.which, a.tail, a.list)}
    return cmds[a.cmd or "menu"](a)
