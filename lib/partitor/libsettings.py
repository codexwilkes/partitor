# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Nathan Wilkes
"""Settings of the whole library: defaults for a piece that has no value of its own
(`partitor set KEY=VALUE`, DESIGN.md §3). The file is `settings.yaml` in the library folder, next
to `inbox/`, `library/` and `logo.png`; it travels with the library. A missing file, or a key that
is not in it, is the built-in value."""
from __future__ import annotations

import math
import re
import subprocess
from pathlib import Path

import yaml

from . import config
from .console import _note, _warn
from .outfile import WriteDenied, replace_file, sync

FILE = "settings.yaml"
HEADER_RANGE = (2.0, 20.0)            # page_header_sp, staff spaces (library.SET_RANGES)
OCR_LANGS = ("eng", "deu", "lat", "ita", "fra")      # tesseract names; the data files are tessdata_fast
OCR_WORDS = "some of eng, deu, lat, ita, fra, written eng,deu (English first)"
KEYS = {"page_header_sp": "a number from 2 to 20 (staff spaces)",      # key -> what it accepts
        "ocr_languages": "the languages of the text: eng,deu,lat,ita,fra"}
HELP = ("# partitor library settings: defaults for a piece with no value of its own.\n"
        "# Change them with `partitor set KEY=VALUE` (no piece id), not by hand.\n")


def parse_langs(val) -> list[str]:
    """parse_langs -> the OCR languages of a text ('eng,deu', 'eng+deu', 'eng deu') or a list, once each, in
    the order given; ValueError when empty or when one is not in OCR_LANGS."""
    words = [w for w in re.split(r"[,+\s]+", val) if w] if isinstance(val, str) else [str(w) for w in val]
    words = [w.strip().lower() for w in words]
    if not words or any(w not in OCR_LANGS for w in words):
        raise ValueError(f"ocr_languages: {OCR_WORDS}")
    return list(dict.fromkeys(words))


def _clean(key: str, val):
    """_clean -> the value of a key as stored, or raise ValueError (also for a bad value in the file)."""
    if key == "page_header_sp":
        if isinstance(val, bool):
            raise ValueError("a number")
        val = float(val)
        lo, hi = HEADER_RANGE
        if not (math.isfinite(val) and lo <= val <= hi):
            raise ValueError(f"{key}: a number from {lo:g} to {hi:g}")
        return val
    if key == "ocr_languages":
        return parse_langs(val)
    raise ValueError(f"{key}: not a library setting (the keys: {', '.join(KEYS)})")


def load_settings(root: Path) -> dict:
    """load -> {key: value} of the settings file of the library at root. A missing file is {}. A
    file or a value that cannot be read gives one warning, and that value is not used."""
    p = Path(root, FILE)
    try:
        if not p.is_file():
            return {}
        raw = config.yaml_load(p.read_text(encoding="utf-8")) or {}
    except (OSError, yaml.YAMLError):
        _warn(f"library settings: {FILE} cannot be read; the built-in values are used")
        return {}
    if not isinstance(raw, dict):
        _warn(f"library settings: {FILE} is not a list of keys; the built-in values are used")
        return {}
    out = {}
    for k, v in raw.items():
        try:
            out[k] = _clean(str(k), v)
        except (ValueError, TypeError) as e:
            _warn(f"library settings: {FILE}: {k}: {e}; the built-in value is used")
    return out


def save(root: Path, data: dict) -> None:
    """save: write the settings file atomically (a temporary file, then a rename)."""
    dst = Path(root, FILE)
    tmp = dst.with_name(dst.name + ".tmp")
    try:
        with open(tmp, "w", encoding="utf-8", newline="\n") as f:
            f.write(HELP + yaml.safe_dump(data, sort_keys=False, default_flow_style=False))
            sync(f)
        replace_file(tmp, dst)
    except PermissionError as e:
        raise WriteDenied(f"cannot write {FILE}: permission denied") from e


def parse(key: str, text: str):
    """parse -> the value of `KEY=text`; ValueError with the words for the operator."""
    if key not in KEYS:
        raise ValueError(f"{key}: not a library setting (the keys: {', '.join(KEYS)})")
    try:
        return _clean(key, text.strip())
    except ValueError as e:
        raise ValueError(str(e) if str(e).startswith(key) else f"{key}: {KEYS[key]}") from None


def show(key: str, val) -> str:
    """show -> a value as `set` prints it ('built-in' when the library has none)."""
    if val is None:
        return "built-in"
    if isinstance(val, list):
        return ",".join(val)
    return f"{val:g}" if isinstance(val, float) else str(val)


def apply(root: Path, pairs: list[str]) -> list[str]:
    """apply -> the changes made, 'key: old -> new', after writing the file. `KEY=` or `KEY=default`
    removes the key (the built-in value again). Nothing is written when one pair is wrong."""
    have = load_settings(root)
    new = dict(have)
    done = []
    for pair in pairs:
        key, eq, text = pair.partition("=")
        key = key.strip()
        if not eq:
            raise ValueError(f"{pair}: use key=value (a library setting) or `set ID key=value`")
        if key not in KEYS:
            raise ValueError(f"{key}: not a library setting (the keys: {', '.join(KEYS)})")
        val = None if text.strip().lower() in ("", "default", "built-in") else parse(key, text)
        done.append(f"{key}: {show(key, new.get(key))} -> {show(key, val)}")
        if val is None:
            new.pop(key, None)
        else:
            new[key] = val
    if new != have:
        save(root, new)
    return done


def lines(root: Path) -> list[str]:
    """lines -> the library settings as text lines, for `partitor set` with no argument."""
    have = load_settings(root)
    return [f"  {k:<16} {show(k, have.get(k)):<10} {why}" for k, why in KEYS.items()]


def default_header_sp(root: Path) -> float | None:
    """header_sp -> the library value of page_header_sp, or None (the built-in value)."""
    return load_settings(root).get("page_header_sp")


_HAVE: dict = {"langs": None}          # the languages `tesseract --list-langs` named, asked once per run


def ocr_available() -> list[str] | None:
    """ocr_available -> the OCR languages this computer can read (tesseract names), or None when it
    cannot tell (no OCR at all; the missing program has its own warning). A pack with a runner says
    it (hooks.ocr_langs); else `tesseract --list-langs`, asked once per run."""
    from . import hooks, vision
    if vision._TESS.get("runner") is not None:
        return hooks.ocr_langs()
    path = vision._TESS["path"]
    if path is None:
        return None
    if _HAVE["langs"] is None:
        try:
            r = subprocess.run([path, "--list-langs"], capture_output=True, timeout=30)
            lines = r.stdout.decode("utf-8", "replace").splitlines()[1:]      # the first line names the folder
            _HAVE["langs"] = [x.strip() for x in lines if x.strip()]
        except (OSError, subprocess.TimeoutExpired):
            return None
    return _HAVE["langs"]


def ocr_setup(layout_value, root: Path, warn: bool = True) -> str:
    """ocr_setup -> the OCR languages of this analysis as tesseract takes them ('eng', 'eng+deu') and
    sets config.TUNE["ocr_languages"] to it. The piece's own value goes before the library's, then
    English. A language whose data this computer lacks is left out with one warning that names the
    package (hooks.ocr_langs, else `tesseract --list-langs`); then the stage cache key follows what is
    read, so installing the data later analyses the pages again."""
    from . import vision
    want = parse_langs(layout_value) if layout_value else load_settings(root).get("ocr_languages") or ["eng"]
    if want != ["eng"]:
        have = ocr_available()
        if have is not None:
            gone = [w for w in want if w not in have]
            if gone and warn:
                _warn(f"ocr:  language data missing: {', '.join(gone)}; the text is read in "
                      f"{', '.join(w for w in want if w in have) or 'English'} only", help="general.scans")
                if vision._TESS["runner"] is None:
                    _note("Fix: apt install " + " ".join(f"tesseract-ocr-{g}" for g in gone))
            if gone:
                want = [w for w in want if w in have] or ["eng"]
    config.TUNE["ocr_languages"] = "+".join(want)
    return config.TUNE["ocr_languages"]
