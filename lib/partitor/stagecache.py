# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Nathan Wilkes
"""Stage cache: the PageResult of a page, stored in the item folder (cache/).

`detect` and `build` run the same page analysis. An entry is keyed by every
input of the analysis (DESIGN.md §12.4). A read that fails is a miss, never
an error and never a wrong result."""
from __future__ import annotations

import ast
import gzip
import hashlib
import io
import json
import os
import statistics
import pickle
import shutil
import subprocess
import time
import zlib
from pathlib import Path

from . import VERSION, config, typography, vision
from .console import _note
from .model import PageResult, Staff

ANALYSIS_CACHE_FORMAT = 1
CACHE_DIR = "cache"
CACHE_SUFFIX = ".pcache"
CACHE_ENV = "PARTITOR_CACHE"
TIMING_FILE = "timing.json"   # {page: seconds of its analysis on this computer}; in the cache folder
STALE_TMP_S = 3600              # a temporary file this old is left by a killed process (_sweep)
# What a part of the key means, for the note on a miss (the musician reads it in the Log)
KEY_WHY = {"src": "the analysis code of partitor changed", "format": "the cache format changed",
           "cv2": "a library of partitor changed", "numpy": "a library of partitor changed",
           "pymupdf": "a library of partitor changed", "music": "the music font changed",
           "tesseract": "the text reader changed", "pdf": "the source PDF changed",
           "dpi": "the resolution changed", "ocr": "the text-reading setting changed",
           "sys_base": "the number of systems before this page changed",
           "header_sp": "the page-header setting changed", "joins": "the system joins or cuts on this page changed"}

# Pages that a platform pack analysed before the item folder was there: {hash of the PDF: folder of their entries}
# (the web app works ahead while `new` waits for the page range). StageCache takes an entry with the name it looks for,
# so with the same inputs. Empty on Linux.
AHEAD: "dict[str, Path]" = {}

_PKG = Path(__file__).resolve().parent
_CACHE_NP_OK = {"_reconstruct", "ndarray", "dtype", "scalar", "_frombuffer"}


class _CacheUnpickler(pickle.Unpickler):
    """Only the data classes of the analysis, numpy arrays and a few builtins."""

    def find_class(self, module: str, name: str):
        if module == Staff.__module__ and name in ("Staff", "PageResult"):
            return {"Staff": Staff, "PageResult": PageResult}[name]
        if module.split(".")[0] == "numpy" and name in _CACHE_NP_OK:
            return super().find_class(module, name)
        if module == "builtins" and name in ("set", "frozenset", "slice", "complex"):
            return super().find_class(module, name)
        raise pickle.UnpicklingError(f"not allowed in a cache file: {module}.{name}")


def cache_enabled() -> bool:
    """PARTITOR_CACHE=0 (or off, no, false) turns the cache off."""
    return os.environ.get(CACHE_ENV, "1").strip().lower() not in ("0", "off", "no", "false")


def _relative_imports(tree: ast.Module) -> list[str]:
    """_relative_imports -> the first names of the modules that `from .x import ...` and `from . import x, y` of the
    tree name, at any depth (in a function, a class, an if, a try). An import is a statement, and a statement stands
    only in the statement lists of other statements (body, orelse, finalbody, the handlers of a try, the cases of a
    match), never in an expression: the walk visits those lists only, not every node as ast.walk (1.2.6: the same
    imports, a tenth of the nodes)."""
    out: list[str] = []
    todo = list(tree.body)
    while todo:
        node = todo.pop()
        if isinstance(node, ast.ImportFrom):
            if node.level == 1:
                if node.module:
                    out.append(node.module.split(".")[0])
                else:
                    out.extend(a.name for a in node.names)
            continue
        for field in ("body", "orelse", "finalbody"):
            sub = getattr(node, field, None)
            if isinstance(sub, list):
                todo.extend(sub)
        for part in getattr(node, "handlers", ()) or ():
            todo.extend(part.body)
        for part in getattr(node, "cases", ()) or ():
            todo.extend(part.body)
    return out


def analysis_modules(root: str = "ownership") -> list[str]:
    """analysis_modules -> sorted names of the package modules that the page
    analysis can reach: the closure of the relative imports of `root`."""
    seen: set[str] = set()
    todo = [root]
    while todo:
        name = todo.pop()
        if name in seen or not (_PKG / f"{name}.py").is_file():
            continue
        seen.add(name)
        todo.extend(_relative_imports(ast.parse((_PKG / f"{name}.py").read_text(encoding="utf-8"))))
    return sorted(seen)


_SOURCE_HASH: dict = {}         # (package folder, name, size and mtime of each of its .py files) -> hash (1.2.6)


def source_hash() -> str:
    """source_hash -> hash of the code that decides the pixels, so a code
    change without a version bump cannot give a stale hit. Computed once per process and package state: the key
    of the memo holds the size and modification time of every .py file of the package, so a changed file (a test,
    an edit during a session) gives a new hash; the web worker, which runs many commands in one process, parses
    the sources once."""
    state = (str(_PKG), tuple(sorted((f.name, st.st_size, st.st_mtime_ns)
                                     for f in _PKG.glob("*.py") for st in (f.stat(),))))
    got = _SOURCE_HASH.get(state)
    if got is None:
        h = hashlib.sha256()
        for name in analysis_modules():
            h.update(name.encode() + b"\0" + (_PKG / f"{name}.py").read_bytes() + b"\0")
        got = _SOURCE_HASH[state] = h.hexdigest()
    return got


def tesseract_id() -> str:
    """tesseract_id -> path and version line of tesseract, 'none' when missing; with the OCR
    runner of a platform pack: 'runner' and the pack's id (hooks.ocr_id), so the key changes
    with the OCR engine."""
    if vision._TESS.get("runner") is not None:
        return f"runner {vision._TESS.get('id') or 'unknown'}"
    path = vision._TESS["path"]
    if path is None:
        return "none"
    try:
        r = subprocess.run([path, "--version"], capture_output=True, timeout=30)
        ver = (r.stdout or r.stderr).decode("utf-8", "replace").splitlines()[:1]
    except (OSError, subprocess.TimeoutExpired):
        ver = ["?"]
    return f"{path} {' '.join(ver)} tessdata={os.environ.get('TESSDATA_PREFIX', '')}"


def environment_id() -> str:
    """environment_id -> what can change pixels or text: the format, the analysis
    source, the versions of the libraries and of tesseract, and the music font
    (a page analysed without it reads its clefs by shape rules). Not the release
    number: a release that leaves the analysis code alone keeps the cache."""
    import cv2
    import numpy
    import pymupdf
    mf = typography._font("music")[1]       # the clef templates come from this file
    music = f"{Path(mf).name}:{Path(mf).stat().st_size}" if mf else "none"
    return "|".join([f"format={ANALYSIS_CACHE_FORMAT}", f"src={source_hash()}",
                     f"cv2={cv2.__version__}", f"numpy={numpy.__version__}",
                     f"pymupdf={pymupdf.version[0]}", f"tesseract={tesseract_id()}", f"music={music}"])


class StageCache:
    """One cache folder for one source PDF, dpi and OCR setting."""

    def __init__(self, folder: Path, pdf_sha: str, dpi: int, ocr: bool, env: str) -> None:
        self.folder = folder
        self.base = f"{pdf_sha}|dpi={dpi}|ocr={int(ocr)}|{env}"
        self._noted = False
        self._why_noted = False
        self._swept = False

    def key(self, pno: int, sys_base: int, joins: tuple[int, ...] = ()) -> str:
        """key -> hash of every input of analyse_page for this page. The
        page header limit is read now: detect and build set it first. joins
        (the operator's system joins on this page) are part of the key only
        when there are some, so a page without them keeps its entry."""
        return hashlib.sha256(self.raw(pno, sys_base, joins).encode()).hexdigest()

    def raw(self, pno: int, sys_base: int, joins: tuple[int, ...] = ()) -> str:
        """raw -> the text the key hashes: the base, page, sys_base, header limit and joins."""
        raw = f"{self.base}|page={pno}|sys_base={sys_base}|" \
              f"header_sp={config.TUNE['page_header_sp']!r}"
        if config.TUNE["ocr_languages"] != "eng":              # English only: the key as before
            raw += f"|ocr={config.TUNE['ocr_languages']}"
        if joins:
            raw += f"|joins={','.join(str(j) for j in sorted(joins))}"
        return raw

    def path(self, pno: int, sys_base: int, joins: tuple[int, ...] = ()) -> Path:
        return self.folder / f"p{pno + 1:04d}-{self.key(pno, sys_base, joins)[:32]}{CACHE_SUFFIX}"

    def present(self, pages: list[int], sys_base: int = 0,
                joins: "dict[int, tuple[int, ...]] | None" = None) -> int:
        """present -> how many of the pages have an entry for the current key."""
        return sum(1 for p in pages
                   if self._there(p, self.path(p, sys_base, (joins or {}).get(p, ()))))

    def _there(self, pno: int, path: Path) -> bool:
        """_there -> True when the entry file is in the folder. An entry of AHEAD with the same name is moved
        here first, with the time of its analysis (TIMING_FILE)."""
        if path.is_file():
            return True
        ahead = AHEAD.get(self.base.partition("|")[0])
        if ahead is None or ahead == self.folder or not (ahead / path.name).is_file():
            return False
        tmp = path.with_name(f".{path.name}.{os.getpid()}.tmp")
        try:
            self.folder.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(ahead / path.name, tmp)         # a copy: the folders may be two file systems
            os.replace(tmp, path)
            (ahead / path.name).unlink()
        except OSError:                     # a miss: the page is analysed here
            _unlink(tmp)
            return path.is_file()
        except BaseException:
            _unlink(tmp)
            raise
        seconds = _timing(ahead).get(str(pno + 1))
        if isinstance(seconds, (int, float)):
            record_seconds(self.folder, pno, seconds)
        return True

    def _sweep(self) -> None:
        """_sweep: remove the temporary files (`.<name>.<pid>.tmp`) older than STALE_TMP_S, once per
        cache: a process that was killed while it wrote left them (0.56.0). Their age, not their
        process number, says they are stale: the library may sit on a NAS that other computers use,
        and a Windows process cannot be asked whether it runs without being stopped."""
        if self._swept:
            return
        self._swept = True
        now = time.time()
        for f in self.folder.glob(".*.tmp"):
            try:
                if now - f.stat().st_mtime > STALE_TMP_S:
                    f.unlink()
            except OSError:
                pass

    def _note_once(self, text: str) -> None:
        if not self._noted:
            self._noted = True
            _note(text)

    def get(self, pno: int, sys_base: int, joins: tuple[int, ...] = ()) -> PageResult | None:
        """get -> the stored PageResult, or None (a miss)."""
        path = self.path(pno, sys_base, joins)
        if not self._there(pno, path):
            self._note_miss(pno, sys_base, joins)
            return None
        try:
            with gzip.open(path, "rb") as f:
                raw = f.read()              # the whole stream first: gzip checks its CRC at the end, so a
            d = _CacheUnpickler(io.BytesIO(raw)).load()     # damaged entry never reaches the unpickler
            if not isinstance(d, dict) or d.get("format") != ANALYSIS_CACHE_FORMAT \
               or d.get("key") != self.key(pno, sys_base, joins) \
               or not isinstance(d.get("result"), PageResult):
                raise ValueError("wrong format or key")
            return d["result"]
        except (OSError, EOFError, zlib.error, MemoryError, OverflowError, pickle.UnpicklingError,
                AttributeError, ValueError, ImportError, IndexError, TypeError, KeyError) as e:
            self._note_once(f"cache:  page {pno + 1}: entry not used ({type(e).__name__}); "
                            "analysed again")
            try:
                path.unlink()
            except OSError:
                pass
            return None

    def _note_miss(self, pno: int, sys_base: int, joins: tuple[int, ...]) -> None:
        """One note a run on the first page that misses while an older entry of it exists: which
        part of the key differs, and the version that made the entry (DESIGN.md §12.4)."""
        if self._why_noted:
            return
        old = sorted(self.folder.glob(f"p{pno + 1:04d}-*{CACHE_SUFFIX}"), key=lambda p: p.stat().st_mtime)
        if not old:
            return
        self._why_noted = True
        try:
            with gzip.open(old[-1], "rb") as f:
                d = _CacheUnpickler(io.BytesIO(f.read())).load()
            made, was = d.get("version", "?"), d.get("parts")
        except Exception:                   # a damaged entry: the reason is unknown, not an error
            made, was = "?", None
        _note(f"analysis cache: page {pno + 1} analysed again: "
              f"{miss_reason(was, key_parts(self.raw(pno, sys_base, joins)))} "
              f"(saved by partitor {made})")

    def put(self, pno: int, sys_base: int, res: PageResult, joins: tuple[int, ...] = (),
            seconds: float | None = None) -> None:
        """put: write the entry (temp name, then rename) and remove the other
        entries of this page. A write that fails is skipped, with one note.
        seconds: how long the analysis of the page took (TIMING_FILE)."""
        path = self.path(pno, sys_base, joins)
        tmp = path.with_name(f".{path.name}.{os.getpid()}.tmp")
        try:
            self.folder.mkdir(parents=True, exist_ok=True)
            self._sweep()
            if seconds is not None:
                record_seconds(self.folder, pno, seconds)
            payload = {"format": ANALYSIS_CACHE_FORMAT, "key": self.key(pno, sys_base, joins),
                       "version": VERSION, "parts": key_parts(self.raw(pno, sys_base, joins)),
                       "result": res}
            with gzip.GzipFile(tmp, "wb", compresslevel=1) as f:
                pickle.dump(payload, f, protocol=pickle.HIGHEST_PROTOCOL)
            os.replace(tmp, path)
            for old in self.folder.glob(f"p{pno + 1:04d}-*{CACHE_SUFFIX}"):
                if old != path:
                    old.unlink(missing_ok=True)
        except OSError as e:
            self._note_once(f"cache:  not written ({e.__class__.__name__}); continuing")
            _unlink(tmp)
        except BaseException:               # a stop (Ctrl-C) or an object that cannot be pickled
            _unlink(tmp)
            raise


def _unlink(path: Path) -> None:
    """_unlink: remove a temporary file if it is there; an error is no error."""
    try:
        path.unlink()
    except OSError:
        pass


def key_parts(raw: str) -> dict[str, str]:
    """key_parts -> the raw key as {name: value}; the first part (the PDF hash) is "pdf"."""
    out: dict[str, str] = {}
    for i, part in enumerate(raw.split("|")):
        name, eq, value = part.partition("=")
        if i == 0 and not eq:
            out["pdf"] = part
        elif eq:
            out[name] = value
    return out


def miss_reason(was: "dict | None", now: dict[str, str]) -> str:
    """miss_reason -> why an entry of this page does not fit, in words (KEY_WHY)."""
    if not isinstance(was, dict):
        return "the entry is from an older partitor"
    why = [KEY_WHY.get(k, k) for k in sorted(set(was) | set(now)) if was.get(k) != now.get(k)]
    return ", ".join(dict.fromkeys(why)) or "the entry does not fit"


def _timing(folder: Path) -> dict:
    """_timing -> TIMING_FILE of a cache folder as a dict; {} when it is absent or damaged."""
    try:
        data = json.loads((Path(folder) / TIMING_FILE).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def record_seconds(folder: Path, pno: int, seconds: float) -> None:
    """record_seconds: keep how long page pno took, in TIMING_FILE of the cache folder (per
    computer: the folder is not in a saved zip). Workers may write at the same time: a lost
    value only makes the estimate rest on fewer pages."""
    path = Path(folder) / TIMING_FILE
    data = _timing(folder)
    data[str(pno + 1)] = round(float(seconds), 1)
    tmp = path.with_name(f".{TIMING_FILE}.{os.getpid()}.tmp")
    try:
        tmp.write_text(json.dumps(data, sort_keys=True), encoding="utf-8", newline="\n")
        os.replace(tmp, path)
    except OSError:
        _unlink(tmp)
    except BaseException:
        _unlink(tmp)
        raise


def page_seconds(folder: Path) -> float | None:
    """page_seconds -> the median seconds of one page analysis on this computer, or None."""
    try:
        vals = [float(v) for v in _timing(folder).values()]
    except (ValueError, TypeError):
        return None
    return statistics.median(vals) if vals else None


def open_cache(out: Path, pdf_sha: str, dpi: int, ocr: bool = True) -> StageCache | None:
    """open_cache -> the cache of the item folder `out`, None when switched off."""
    if not cache_enabled():
        return None
    return StageCache(Path(out) / CACHE_DIR, pdf_sha, dpi, ocr, environment_id())
