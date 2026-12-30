# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Nathan Wilkes
"""Helpers of the developer test page (web/dev.html): the proof column, items in and out of the
browser's storage, and a command line. Browser code only; the engine does not import it.

- ProofWatcher: finds the proof to show (or the score, before `new` has drawn a proof) and draws
  its pages as PNG, but only when the file changed. install_input_hook calls it before each
  question of the engine (console.ask uses input()), so the page shows the proof that the
  question is about.
- export_item: one item folder as a zip, with the folder name at the top.
- import_files / import_zip: an item folder (chosen as a folder or as a zip) into the library;
  import_notice: the warning for an item that a newer partitor saved.
  The files of an item: <id>-score.yaml, <id>-source.pdf, <id>-proof.pdf, parts/ and others.
- split_line: a command line as the arguments of entry.run.
- item_info / parts_zip: the list of pieces and the part PDFs for the musician page (index.html)."""
from __future__ import annotations

import builtins
import hashlib
import io
import json
import re
import shlex
import shutil
import zipfile
from pathlib import Path, PurePosixPath
from typing import Callable, Iterable

from partitor import journal

ITEM_RE = re.compile(r"^(\d{4})-(?:(\d{2})-(\d{4})|(\d{3}))(?:-|$)")   # as partitor.library.ITEM_RE
PROOF_DPI = 96
MAX_IMPORT = 200 << 20            # bytes of one imported item
CACHE_DIR = "cache"               # as partitor.stagecache.CACHE_DIR: the analysed pages of an item
HISTORY_NAME = "history.jsonl"    # as partitor.library.HISTORY_NAME: <id>-history.jsonl, the changes of the choices
CACHE_LIMIT = 150 << 20           # bytes of all page caches in the browser (about 250 pages)
LARGE_RE = re.compile(r"-(11x17|A3)\.pdf$")   # as partitor.render.large_path: a large-print copy


class ItemImportError(ValueError):
    """An item folder that cannot be imported. exists is True when only an item with the same id
    stops it (the page can ask, then import again with replace)."""

    def __init__(self, msg: str, exists: bool = False):
        super().__init__(msg)
        self.exists = exists


def item_id(name: str) -> str | None:
    """item_id -> the id at the start of an item folder name; None for another name."""
    m = ITEM_RE.match(name)
    return m.group(0).rstrip("-") if m else None


def item_folders(lib: Path) -> list[str]:
    """item_folders -> the item folder names of the library, sorted."""
    if not lib.is_dir():
        return []
    return sorted(d.name for d in lib.iterdir() if d.is_dir() and item_id(d.name))


def newest_proof(lib: Path) -> Path | None:
    """newest_proof -> the <id>-proof.pdf (or old proof.pdf) changed last in the library."""
    best: tuple[float, str] | None = None
    path = None
    for name in item_folders(lib):
        for p in (lib / name).glob("*proof.pdf"):
            key = (p.stat().st_mtime, str(p))
            if best is None or key > best:
                best, path = key, p
    return path


def page_png(page, dpi: int = PROOF_DPI) -> bytes:
    """page_png -> the PNG of one page (a pymupdf Page)."""
    return page.get_pixmap(dpi=dpi).tobytes("png")


def render_pdf(path: Path, dpi: int = PROOF_DPI, first: int | None = None) -> list[bytes]:
    """render_pdf -> one PNG a page. first: only that many pages are drawn; the others are b"" (a picture that
    comes later: ahead.Ahead)."""
    import pymupdf
    with pymupdf.open(path) as doc:
        return [page_png(page, dpi) if first is None or page.number < first else b"" for page in doc]


def clean_pages(pdf: bytes) -> list[bytes]:
    """clean_pages(proof PDF) -> the page images of a proof without the labels and rings drawn on
    them (the image each page holds), for the note pictures; [] when a page holds none."""
    import pymupdf
    out = []
    with pymupdf.open(stream=pdf, filetype="pdf") as doc:
        for p in doc:
            imgs = p.get_images(full=True)
            if not imgs:
                return []
            out.append(doc.extract_image(imgs[0][0])["image"])
    return out


class ProofWatcher:
    """check() -> (title, PNG pages, PDF bytes) when the file to show is another file or changed
    since the last check; None when nothing changed. title is 'Proof: <item folder>' or
    'Score: <file name>'.

    The file to show:
    - the score (show_score(), when `new` starts), until a proof changes later: the first
      questions of `new` come before the analysis, so there is no proof yet;
    - else the proof of the focus item (focus(), when a command names an item), until another
      proof changes later;
    - else the newest proof of the library."""

    def __init__(self, lib: Path, render: Callable[[Path], list[bytes]] = render_pdf,
                 render_score: "Callable[[Path], list[bytes]] | None" = None):
        self.lib = Path(lib)
        self.render = render
        self.render_score = render_score or render      # the worker: the first pages only (entry.setup_page)
        self.seen: tuple[str, float, int] | None = None
        self.score: Path | None = None
        self.focus_folder: str | None = None
        self.since = 0.0

    def focus(self, folder: str | None) -> None:
        """focus: show the proof of this item folder from now on (None: the newest proof)."""
        import time
        self.score = None
        self.focus_folder = folder
        self.since = time.time()

    def show_score(self, path: Path) -> None:
        """show_score: show this score PDF until a proof changes."""
        self.focus(None)
        self.score = Path(path)

    def _later(self, newest: Path | None) -> bool:
        return newest is not None and newest.stat().st_mtime > self.since

    def current(self) -> tuple[str, Path] | None:
        newest = newest_proof(self.lib)
        if self.score is not None:
            if not self._later(newest):
                return f"Score: {self.score.name}", self.score
            self.score = None
        if self.focus_folder:
            mine = sorted((self.lib / self.focus_folder).glob("*proof.pdf"))
            if mine and (newest == mine[-1] or not self._later(newest)):
                return f"Proof: {self.focus_folder}", mine[-1]
            self.focus_folder = None
        return (f"Proof: {newest.parent.name}", newest) if newest else None

    def check(self):
        got = self.current()
        if got is None or not got[1].is_file():          # `new` moved the score out of the inbox
            return None
        title, p = got
        st = p.stat()
        key = (str(p), st.st_mtime, st.st_size)
        if key == self.seen:
            return None
        self.seen = key
        draw = self.render_score if p == self.score else self.render
        return title, draw(p), p.read_bytes()


def install_input_hook(watcher: ProofWatcher, post: Callable[[str, list[bytes], bytes], None]):
    """install_input_hook: builtins.input first sends a changed proof to the page (post), then
    asks. Returns the function that removes the hook. A failure to draw the proof does not stop
    the question."""
    original = builtins.input

    def ask(prompt: str = "") -> str:
        try:
            got = watcher.check()
            if got is not None:
                post(*got)
        except Exception as e:                     # noqa: BLE001 - the question matters more
            print(f"(proof not shown: {e})")
        return original(prompt)

    builtins.input = ask

    def remove() -> None:
        builtins.input = original
    return remove


def prune_cache(lib: Path, limit: int = CACHE_LIMIT) -> list[str]:
    """prune_cache: while the page caches of all items are larger than limit bytes, remove the
    cache of the item that was analysed longest ago. -> the folders whose cache was removed."""
    caches = []
    for name in item_folders(Path(lib)):
        files = [p for p in (Path(lib) / name / CACHE_DIR).glob("*") if p.is_file()]
        if files:
            st = [p.stat() for p in files]
            caches.append((max(s.st_mtime for s in st), name, sum(s.st_size for s in st)))
    total = sum(c[2] for c in caches)
    gone = []
    for _, name, size in sorted(caches):
        if total <= limit:
            break
        shutil.rmtree(Path(lib) / name / CACHE_DIR, ignore_errors=True)
        total -= size
        gone.append(name)
    return gone


def export_item(lib: Path, folder: str) -> bytes:
    """export_item -> a zip of the item folder, with the folder name at the top. Without the page
    cache: it is large, and the engine makes it again. Without the list of changes
    (`<id>-history.jsonl`, P-538, 0.58.0): a share holds the piece, not how its choices were made;
    the piece opened from the zip starts a new list. Also without the answers of an unfinished new
    score (`journal.jsonl`)."""
    src = Path(lib) / folder
    if not item_id(folder) or not src.is_dir() or Path(folder).name != folder:
        raise ValueError(f"no item folder {folder}")
    history = f"{item_id(folder)}-{HISTORY_NAME}"
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for p in sorted(src.rglob("*")):
            rel = p.relative_to(src)
            if p.is_file() and rel.parts[0] != CACHE_DIR and rel.as_posix() not in (history, journal.NAME):
                z.write(p, f"{folder}/{rel.as_posix()}")
    return buf.getvalue()


def delete_item(lib: Path, folder: str) -> None:
    """delete_item: remove one item folder from the library of the page (0.49.0, web only: on
    Linux the operator deletes the folder). Only a folder of the library that is named as an
    item (an id first); a name with '/', '\\' or '..' is refused. Nothing else changes."""
    folder = str(folder)
    if (not item_id(folder) or Path(folder).name != folder or "/" in folder or "\\" in folder
            or ".." in folder):
        raise ValueError(f"no item folder {folder}")
    src = Path(lib) / folder
    if not src.is_dir():
        raise ValueError(f"no item folder {folder}")
    shutil.rmtree(src)


def _clean(rel: str) -> PurePosixPath:
    p = PurePosixPath(rel.replace("\\", "/"))
    if p.is_absolute() or not p.parts or any(x in ("", ".", "..") for x in p.parts):
        raise ItemImportError(f"unsafe file name: {rel}")
    return p


def _junk(name: str) -> bool:
    """_junk: files that the operating system adds (hidden files, Thumbs.db, desktop.ini, the
    Zone.Identifier streams that Windows adds to downloads)."""
    return name.startswith(".") or name in ("Thumbs.db", "desktop.ini") or name.endswith(":Zone.Identifier")


def import_files(lib: Path, files: Iterable[tuple[str, bytes]], replace: bool = False) -> str:
    """import_files(lib, [(relative path, bytes)]) -> the item folder name in the library.

    The paths come from a folder choice (webkitRelativePath: '<folder>/<file>') or from a zip:
    either all under one top folder, or all at the top. The item needs a <id>-score.yaml (or
    score.yaml) at its top. The folder name is the top folder when it starts with an item id,
    else '<id>-item' from the score file name. An item with the same id stops the import, unless
    replace: then the old folder is removed first."""
    entries = [(_clean(r), d) for r, d in files]
    entries = [(p, d) for p, d in entries       # no page cache from outside: it is made again
               if not _junk(p.name) and CACHE_DIR not in p.parts[:-1]]
    if not entries:
        raise ItemImportError("no files")
    if sum(len(d) for _, d in entries) > MAX_IMPORT:
        raise ItemImportError(f"the item is larger than {MAX_IMPORT >> 20} MiB")
    tops = {p.parts[0] for p, _ in entries}
    nested = all(len(p.parts) > 1 for p, _ in entries) and len(tops) == 1
    top = tops.pop() if nested else None
    rel = [(PurePosixPath(*p.parts[1:]) if nested else p, d) for p, d in entries]
    scores = [p.name for p, _ in rel if len(p.parts) == 1 and p.name.endswith("score.yaml")]
    if not scores:
        raise ItemImportError("no <id>-score.yaml at the top of the item: not an item folder")
    sid = next((item_id(s) for s in scores if item_id(s)), None)
    if top and item_id(top):
        folder = top
    elif sid:
        folder = f"{sid}-item"
    else:
        raise ItemImportError("the item id is not in the folder name or the score file name")
    iid = item_id(folder)
    lib = Path(lib)
    lib.mkdir(parents=True, exist_ok=True)
    same = [n for n in item_folders(lib) if item_id(n) == iid]
    if same and not replace:
        raise ItemImportError(f"the library has item {iid} already: {same[0]}", exists=True)
    for n in same:
        shutil.rmtree(lib / n)
    dst = lib / folder
    for p, d in rel:
        out = dst.joinpath(*p.parts)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_bytes(d)
    return folder


def import_notice(lib: Path, folder: str) -> str:
    """import_notice -> the warning of the engine (library.record_notice) for an item opened from
    a folder or a zip that a newer partitor saved; '' when there is none or the score file
    cannot be read (the item menu then says why)."""
    from partitor.library import record_notice
    try:
        return record_notice(Path(lib) / folder)
    except Exception:                          # noqa: BLE001 - a notice never stops the import
        return ""


def import_zip(lib: Path, data: bytes, replace: bool = False) -> str:
    """import_zip -> the item folder name; the zip holds one item folder (export_item makes one)."""
    try:
        z = zipfile.ZipFile(io.BytesIO(data))
    except zipfile.BadZipFile:
        raise ItemImportError("not a zip file") from None
    with z:
        infos = [i for i in z.infolist() if not i.is_dir()]
        if sum(i.file_size for i in infos) > MAX_IMPORT:
            raise ItemImportError(f"the item is larger than {MAX_IMPORT >> 20} MiB")
        files = []
        for i in infos:
            try:
                files.append((i.filename, z.read(i)))
            except Exception as e:             # noqa: BLE001 - damaged, a password, a packing method of no Python
                raise ItemImportError(f"cannot read {i.filename} in the zip: {e}") from None
    return import_files(lib, files, replace)


def split_line(line: str) -> list[str]:
    """split_line -> the arguments of a command line ('partitor' at the start is dropped)."""
    try:
        args = shlex.split(line)
    except ValueError as e:
        raise ValueError(f"cannot read the command: {e}") from None
    if args and args[0] == "partitor":
        args = args[1:]
    return args


def item_info(lib: Path) -> list[dict]:
    """item_info -> one dict a piece, newest first: folder, id, title, composer, status (as the
    menu says it), parts (the number of part PDFs), large (how many of them are large-print
    copies) and analyse: the time of the analysis a build
    needs first, in words, or "" when every page is in the saved analysis (0.31.0); find: the words
    that `list WORDS` matches (find_words), for the filter of the musician page (0.53.0). A folder
    whose score file cannot be read has the status 'unreadable'."""
    from partitor.cli_common import analysis_estimate, time_text
    from partitor.library import item_status, load_item
    out = []
    for name in reversed(item_folders(lib)):
        d = Path(lib) / name
        try:
            data = load_item(d)
            status = item_status(data)
        except Exception:                      # noqa: BLE001 - one bad file must not hide the list
            data, status = {}, "unreadable"
        try:
            todo, total, secs = analysis_estimate(d, data) if data.get("systems") else (0, 0, None)
        except Exception:                      # noqa: BLE001 - an estimate never hides the piece
            todo, total, secs = 0, 0, None
        out.append({"folder": name, "id": item_id(name), "title": str(data.get("title") or ""),
                    "composer": str(data.get("composer") or ""), "status": status,
                    "parts": len(list((d / "parts").glob("*.pdf"))),
                    "large": sum(1 for f in (d / "parts").glob("*.pdf") if LARGE_RE.search(f.name)),
                    "analyse": time_text(todo, total, secs).split(": ", 1)[1] if todo else "",
                    "find": find_words(name, data)})
    return out


def find_words(folder: str, data: dict) -> str:
    """find_words -> the text that cli_items.item_matches searches, lower case: the folder name,
    id, composer, short composer, title, subtitle and parts. The page shows a piece when every word
    of its filter is in it, as `list WORDS` does."""
    return " ".join([folder, str(data.get("id", "")), str(data.get("composer", "")),
                     str(data.get("composer_short", "")), str(data.get("title", "")),
                     str(data.get("subtitle", ""))] + [str(p) for p in data.get("parts") or []]).lower()


def parts_zip(lib: Path, folder: str) -> bytes:
    """parts_zip -> a zip of the part PDFs of one item (parts/*.pdf), without folders."""
    src = Path(lib) / folder / "parts"
    if not item_id(folder) or Path(folder).name != folder or not src.is_dir():
        raise ValueError(f"no parts in {folder}")
    pdfs = sorted(src.glob("*.pdf"))
    if not pdfs:
        raise ValueError(f"no parts in {folder}: build first")
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for p in pdfs:
            z.write(p, p.name)
    return buf.getvalue()


# The part viewer of the musician page: the built part PDFs as pictures, with the marks that the
# build reported (the engine's event part_marks). The marks of a file are kept beside the piece,
# in view/, with the hash of the PDF they belong to: another file of the same name shows none.
VIEW_DIR = "view"
VIEW_MAX_PX = 2400                # the widest picture of a page


def _digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def save_marks(pdf: Path, marks: list[dict], turns: list[dict]) -> None:
    """save_marks: the marks and turns of a part that was just rendered to pdf (in parts.new/ of its
    item) go to view/<file name>.json of the item."""
    pdf = Path(pdf)
    d = pdf.parent.parent / VIEW_DIR
    d.mkdir(exist_ok=True)
    (d / f"{pdf.stem}.json").write_text(
        json.dumps({"sha256": _digest(pdf), "marks": marks, "turns": turns}), encoding="utf-8")


def rebuild_marks(item: Path, pdf: Path, name: str) -> bool:
    """rebuild_marks -> True when the marks of the built part file pdf (part name) are known again:
    a part built on Linux, or before the browser kept marks, has no view/ file. The saved systems of
    the build (lines/) are drawn once more with the options of that build, into a scratch folder;
    the marks of that drawing are the marks of the build (the same code, the same pages), and they
    are kept for this file. False when the saved systems are missing, cannot be read or give another
    page count (the file is not the build they belong to)."""
    import tempfile
    import pymupdf
    from partitor import console, render
    from partitor.lines import load_lines, lines_path
    try:
        pl = load_lines(lines_path(item / "lines", name))
    except ValueError:
        return False
    got: list = []
    with pymupdf.open(pdf) as doc:
        pages = len(doc)
    with tempfile.TemporaryDirectory() as d:
        out = Path(d) / pdf.name
        old = console._UI["event"]
        console._UI["event"] = lambda kind, data: got.append(data) if kind == "part_marks" else None
        try:
            n = render.render_part(name, pl["strips"], pl["meta"], pl["dpi"], pl["opts"], out)
        except Exception:                          # noqa: BLE001 - the viewer shows the page without marks
            return False
        finally:
            console._UI["event"] = old
    if n != pages or not got:
        return False
    (item / VIEW_DIR).mkdir(exist_ok=True)
    (item / VIEW_DIR / f"{pdf.stem}.json").write_text(
        json.dumps({"sha256": _digest(pdf), "marks": got[0]["marks"], "turns": got[0]["turns"]}), encoding="utf-8")
    return True


def _turn_text(t: dict) -> str:
    where = f"Page turn after bar {t['bar']}" if t.get("bar") is not None else "Page turn"
    if t.get("movement"):
        return f"{where}, before a new movement"
    return f"{where}, in a rest" if t.get("resting") else f"{where}, while the part plays"


def _saved_marks(item: Path, pdf: Path) -> dict:
    """_saved_marks -> the kept marks of the file pdf, {} when none or when they belong to another file."""
    side = item / VIEW_DIR / f"{pdf.stem}.json"
    if side.is_file():
        try:
            d = json.loads(side.read_text(encoding="utf-8"))
            if d.get("sha256") == _digest(pdf):
                return d
        except (ValueError, AttributeError):
            pass
    return {}


def part_view(lib: Path, folder: str, part: int, page_no: int, width: int) -> tuple[dict, bytes]:
    """part_view -> ({parts, part, page, pages, marks, known}, PNG): page page_no (from 0) of built
    part number part (from 0), width px wide, with its marks: rests and cues, then the page turn
    after it (bad: while the part plays). known: the marks of this file are known (the build
    reported them, or rebuild_marks drew its saved systems again).
    A number out of range gives the nearest part or page."""
    import pymupdf
    from partitor.library import load_item
    item = Path(lib) / folder
    if not item_id(folder) or Path(folder).name != folder or not item.is_dir():
        raise ValueError(f"no item folder {folder}")
    rows = [r for r in (load_item(item).get("built") or {}).get("parts") or []
            if r.get("file") and Path(str(r["file"])).name == r["file"] and (item / "parts" / r["file"]).is_file()]
    if not rows:
        raise ValueError("no parts to show: build first")
    part = min(max(int(part), 0), len(rows) - 1)
    pdf = item / "parts" / rows[part]["file"]
    saved = _saved_marks(item, pdf)
    if not saved and rebuild_marks(item, pdf, str(rows[part]["part"])):
        saved = _saved_marks(item, pdf)
    with pymupdf.open(pdf) as doc:
        page_no = min(max(int(page_no), 0), len(doc) - 1)
        p = doc[page_no]
        zoom = min(max(int(width), 100), VIEW_MAX_PX) / p.rect.width
        png = p.get_pixmap(matrix=pymupdf.Matrix(zoom, zoom)).tobytes("png")
        info = {"parts": [str(r["part"]) for r in rows], "part": part, "page": page_no, "pages": len(doc),
                "known": bool(saved)}
    info["marks"] = [m for m in saved.get("marks") or [] if m.get("page") == page_no]
    info["marks"] += [{"kind": "turn", "box": [0.972, 0.78, 0.996, 0.97], "text": _turn_text(t),
                       "bad": not (t.get("resting") or t.get("movement"))}
                      for t in saved.get("turns") or [] if t.get("pdf_page") == page_no + 1]
    return info, png


LOGO_LIMIT = 1024 * 1024          # bytes: the largest logo file the page takes (0.53.0)
PNG_MAGIC = b"\x89PNG\r\n\x1a\n"


def logo_error(data: bytes) -> str:
    """logo_error -> why a file cannot be the library logo, '' when it can: a PNG of at most
    LOGO_LIMIT bytes that PyMuPDF reads (the build reads it the same way, render.logo_width; a
    file it cannot read gives no logo and one warning, DESIGN.md §5.5)."""
    if len(data) > LOGO_LIMIT:
        return f"The file has {len(data) / 1048576:.1f} MiB; a logo can have 1 MiB at most."
    if not data.startswith(PNG_MAGIC):
        return "The logo must be a PNG file."
    try:
        import pymupdf
        pix = pymupdf.Pixmap(data)
        if pix.width < 1 or pix.height < 1:
            raise ValueError("empty image")
    except Exception:                          # noqa: BLE001 - mupdf raises its own error classes
        return "partitor cannot read this PNG file."
    return ""
