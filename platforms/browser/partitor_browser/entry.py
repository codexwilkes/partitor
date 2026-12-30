# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Nathan Wilkes
"""Entry point of partitor in the browser: web/worker.js calls run("new", "1") and so on, and the
functions of the developer test page below (proof column, import and export of an item, a command
line).

run sets the environment of the browser, installs the hooks of the pack and runs one command of
the normal CLI (cli_main.main). It returns the exit code; it does not raise SystemExit, so the
worker can run the next command in the same Python."""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path

from partitor import cli_main, hooks, library
from partitor_browser import ahead, pack, page, pool


def run(*args: str) -> int:
    """run <command and its arguments> -> exit code. PARTITOR_JOBS is 1: Pyodide has os.fork, but
    a fork cannot work in WebAssembly, so the engine must not try one. The stage cache stays on
    (as on Linux): a second analysis and the build read the pages of the first one. after_command
    keeps its size in the browser's storage under page.CACHE_LIMIT."""
    os.environ["PARTITOR_JOBS"] = "1"
    hooks.install(pack)
    sys.argv = ["partitor", *args]
    try:
        rc = cli_main.main()
    except SystemExit as e:
        rc = e.code
    if rc is None:
        return 0
    return rc if isinstance(rc, int) else 1


def _warm_pack() -> None:
    hooks.install(pack)
    cli_main.apply_pack()                          # imports numpy, OpenCV, and PyMuPDF


def _warm_engine() -> None:
    from partitor import build, ownership          # noqa: F401 - the imports are the work


def _warm_key() -> None:
    from partitor import stagecache
    stagecache.environment_id()                    # stagecache keeps the hash of the sources


def _warm_font() -> None:
    from partitor import clef
    clef._clef_template("G", 21.0, 1.0)            # clef keeps the music font


WARM_STEPS = (_warm_pack, _warm_engine, _warm_key, _warm_font)
_warmed = 0


def warm() -> bool:
    """warm: do the next step of the work that the first analysis of the session needs anyway, before a command asks for
    it (about 0.5 s in all). Returns True while a step is left. web/worker.js calls it after the start-up, each step as
    a task of its own, so that a command waits for one step at most. Every step gives what the command would make itself,
    so a command before, between, or without the steps has the same output. A step that fails raises and is not
    done again: the command then does the work and reports the error."""
    global _warmed
    if _warmed < len(WARM_STEPS):
        _warmed += 1
        WARM_STEPS[_warmed - 1]()
    return _warmed < len(WARM_STEPS)


# The developer test page (web/dev.html, partitor_browser/page.py). Each function returns JSON
# text, so that web/worker.js needs no conversion of Python values.
_watcher = None
_post = None
_post_page = None
_ahead: "ahead.Ahead | None" = None      # the work ahead for the score of `new` (ahead.py)


def _library() -> Path:
    return Path(pack.LIBRARY) / "library"


def _bytes(x) -> bytes:
    """_bytes -> the bytes of a JavaScript Uint8Array (a JsProxy) or of a Python buffer."""
    return bytes(x.to_bytes()) if hasattr(x, "to_bytes") else bytes(x)


def _send_proof() -> None:
    got = _watcher.check()
    if got is not None:
        _send(*got)


def _begin_ahead(question) -> None:
    """_begin_ahead: before the page question of `new` (ahead.KEY): the work ahead for the score that the column shows.
    The same score again (the answer `pieces` or `?`) goes on where it was."""
    global _ahead
    if question.key != ahead.KEY or _watcher.score is None or not _watcher.score.is_file():
        return
    st = _watcher.score.stat()
    if _ahead is None or _ahead.stamp != (str(_watcher.score), st.st_mtime, st.st_size):
        _ahead = ahead.Ahead(_watcher.score, f"Score: {_watcher.score.name}", _post_page, _answered, page.page_png,
                             _tell, analyse=pack._kernels() is not None)
    _ahead.waiting = True


def _answered() -> "str | None":
    """_answered -> the text of the answer that came while a step runs (js.partitorAnswered), else None."""
    ans = pack._js().partitorAnswered()
    return None if ans is None else str(ans)


def _tell(kind: str, data: dict) -> None:
    """_tell: an event for the page only (not for _on_event)."""
    pack._js().partitorEvent(kind, json.dumps(data))


def idle_step() -> bool:
    """idle_step: one piece of work ahead (ahead.Ahead.step). -> True while there is more. web/worker.js calls it while a
    question waits and has no answer yet. A stop (Ctrl-C) is raised after the question, by _end_ahead: an error must
    not leave the question. Any other error ends the work ahead; the command then does the work."""
    if _ahead is None or not _ahead.waiting or _ahead.stopped:
        return False
    pack.POLL["fn"] = _ahead.poll
    try:
        return _ahead.step()
    except KeyboardInterrupt:
        _ahead.stopped = True
    except Exception as e:                         # noqa: BLE001 - the command does the work itself
        print(f"(work ahead stopped: {type(e).__name__}: {str(e)[:120]})")
        _ahead.waiting = False
    finally:
        pack.POLL["fn"] = None
    return False


def _end_ahead(question) -> None:
    """_end_ahead: the answer is there. A stop that came during the work ahead is raised now."""
    if _ahead is not None and _ahead.waiting:
        _ahead.waiting = False
        if _ahead.stopped:
            _ahead.stopped = False
            raise KeyboardInterrupt


def _on_event(kind: str, data: dict) -> None:
    """_on_event: the item menu shows an item (event item): its proof goes to the column. A part
    was rendered (event part_marks): its marks are kept for the part viewer. A page is analysed (event
    analysis): the score pictures that are left go out, a few at a time."""
    if kind == "analysis" and _ahead is not None and _ahead.data:
        if not _ahead.pictures(ahead.PICTURES_A_PAGE):
            _ahead.release()
    if kind == "part_marks":
        page.save_marks(Path(str(data["pdf"])), data["marks"], data["turns"])
    elif kind == "item" and data.get("folder") and _watcher.focus_folder != data["folder"]:
        _watcher.focus(str(data["folder"]))


def _send(title: str, pages: list, pdf: bytes) -> None:
    """_send: a changed proof to the page, with its page images without labels (note pictures)."""
    try:
        clean = page.clean_pages(pdf) if title.startswith("Proof: ") else []
    except Exception:                              # noqa: BLE001 - the proof matters more
        clean = []
    _post(title, pages, pdf, clean)


def setup_page(post, post_page=None) -> None:
    """setup_page(post, post_page): before each question, a changed proof goes to post(title, pages, pdf, clean)
    (title 'Proof: <item folder>' or 'Score: <file>'; PNG pages, the PDF as bytes, and the page
    images of a proof without its labels). In the
    worker the questions come through the pack's ask_handler (BEFORE_ASK); input() keeps a hook
    too, for a run without the worker's partitorAsk. The event item of the item menu moves the
    column to that item. With post_page(title, index, png) a score goes to post with its first pages only
    (ahead.PICTURES; b"" for the others), and each other page to post_page while the question waits (idle_step).
    Called once; a second call changes only post and post_page."""
    global _watcher, _post, _post_page
    _post, _post_page = post, post_page
    if _watcher is None:
        _watcher = page.ProofWatcher(_library())
        page.install_input_hook(_watcher, lambda *a: _send(*a))
        pack.BEFORE_ASK.append(lambda q: _send_proof())
        pack.ON_EVENT.append(_on_event)
        if post_page is not None:
            _watcher.render_score = lambda p: page.render_pdf(p, first=ahead.PICTURES)
            pack.BEFORE_ASK.append(_begin_ahead)
            pack.AFTER_ASK.append(_end_ahead)


def _focus(args) -> None:
    """_focus: a command that names an item (rebuild 0001, show 2026-12-0001) shows its proof."""
    if _watcher is None:
        return
    for a in args:
        if a.startswith("-") or not any(c.isdigit() for c in a):
            continue
        try:
            item = library.find_item(_library(), a)
        except (ValueError, OSError):
            continue
        _watcher.focus(item.name)
        return


def after_command(draw: bool = True) -> str:
    """after_command -> JSON {items, info}: the item folders, and a dict a piece for the musician
    page (page.item_info); a changed proof goes to post first. The work ahead of the command ends.
    draw=False: PyMuPDF is not loaded yet (the start, a light command), so no proof is looked for:
    a check that cannot draw would mark the newest proof as shown."""
    global _ahead
    if _ahead is not None:
        _ahead = None
        ahead.clear()
    pool.close()
    page.prune_cache(_library())
    if draw and _watcher is not None:
        try:
            got = _watcher.check()
            if got is not None:
                _send(*got)
        except Exception as e:                     # noqa: BLE001 - the page goes on without it
            print(f"(proof not shown: {e})")
    return json.dumps({"items": page.item_folders(_library()), "info": page.item_info(_library())})


def run_line(line: str) -> int:
    """run_line <command line> -> exit code (2 when the line cannot be read or is empty)."""
    try:
        args = page.split_line(str(line))
    except ValueError as e:
        print(f"ERROR: {e}")
        return 2
    if not args:
        print("ERROR: no command. Examples: menu, list, rebuild 2026-12-0001, partitor --help")
        return 2
    _focus(args)
    after_command()
    return run(*args)


def new_from_inbox(name: str) -> int:
    """new_from_inbox <file name in the inbox> -> exit code of `new <its number>` (the number in
    the order of the inbox list of the engine)."""
    pdfs = [p.name for p in library.inbox_pdfs(Path(pack.LIBRARY))]
    if str(name) not in pdfs:
        print(f"ERROR: {name} is not in the inbox")
        return 2
    if _watcher is not None:
        _watcher.show_score(Path(pack.LIBRARY) / "inbox" / str(name))
    return run("new", str(pdfs.index(str(name)) + 1))


def focus_item(folder: str) -> None:
    """focus_item: the proof column shows this item (after_command sends it)."""
    if _watcher is not None:
        _watcher.focus(str(folder))


def parts_zip(folder: str) -> bytes:
    """parts_zip -> the zip of the part PDFs of one item (page.parts_zip)."""
    return page.parts_zip(_library(), str(folder))


_png = b""


def part_view(request: str) -> str:
    """part_view(JSON {folder, part, page, width}) -> JSON of page.part_view, or {error}; the
    picture of the page waits in part_png."""
    global _png
    _png = b""
    try:
        r = json.loads(str(request))
        info, _png = page.part_view(_library(), str(r["folder"]), r["part"], r["page"], r["width"])
    except Exception as e:                        # noqa: BLE001 - a picture must not end the question
        return json.dumps({"error": str(e)})
    return json.dumps(info)


def part_png() -> bytes:
    """part_png -> the picture of the last part_view."""
    return _png


def export_item(folder: str) -> bytes:
    """export_item -> the zip of one item folder (page.export_item)."""
    return page.export_item(_library(), str(folder))


def delete_item(folder: str) -> str:
    """delete_item(folder) -> JSON {} or {error} (page.delete_item; the worker syncs after it)."""
    try:
        page.delete_item(_library(), str(folder))
    except ValueError as e:
        return json.dumps({"error": str(e)})
    return json.dumps({})


def import_item(paths, datas, replace: bool = False) -> str:
    """import_item(paths, datas) -> JSON {folder, notice} or {error, exists}. notice: the warning
    of the engine for an item that a newer partitor saved, '' when none. paths and datas: one entry a
    file (a folder choice), or one zip in datas[0] when paths is ['<name>.zip']."""
    paths = [str(p) for p in paths]
    try:
        if len(paths) == 1 and paths[0].lower().endswith(".zip"):
            folder = page.import_zip(_library(), _bytes(datas[0]), bool(replace))
        else:
            folder = page.import_files(_library(), [(p, _bytes(d)) for p, d in zip(paths, datas)],
                                       bool(replace))
    except page.ItemImportError as e:
        return json.dumps({"error": str(e), "exists": e.exists})
    return json.dumps({"folder": folder, "notice": page.import_notice(_library(), folder)})


# The library logo (G16, 0.53.0): logo.png in the library root (/partitor, beside inbox/ and
# library/), where library.library_logo finds it for a build, as on Linux. The worker syncs
# IndexedDB after each call.
def _logo_file() -> Path:
    return Path(pack.LIBRARY) / library.LOGO_FILE


def logo_bytes():
    """logo_bytes -> the bytes of the library logo, or None when there is none."""
    p = _logo_file()
    return p.read_bytes() if p.is_file() else None


def logo_put(data) -> str:
    """logo_put(bytes) -> JSON {} or {error}: the file becomes the library logo when
    page.logo_error accepts it (written to a temporary name, then renamed)."""
    b = _bytes(data)
    err = page.logo_error(b)
    if err:
        return json.dumps({"error": err})
    dst = _logo_file()
    tmp = dst.with_name(dst.name + ".tmp")
    tmp.write_bytes(b)
    os.replace(tmp, dst)
    return json.dumps({})


def logo_remove() -> str:
    """logo_remove -> JSON {}: the library has no logo (no error when it had none)."""
    _logo_file().unlink(missing_ok=True)
    return json.dumps({})
