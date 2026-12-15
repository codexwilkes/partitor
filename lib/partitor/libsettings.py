# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Nathan Wilkes
"""Settings of the whole library: defaults for a piece that has no value of its own
(`partitor set KEY=VALUE`, DESIGN.md §3). The file is `settings.yaml` in the library folder, next
to `inbox/`, `library/` and `logo.png`; it travels with the library. A missing file, or a key that
is not in it, is the built-in value."""
from __future__ import annotations

import math
from pathlib import Path

import yaml

from . import config
from .console import _warn
from .outfile import WriteDenied, replace_file, sync

FILE = "settings.yaml"
HEADER_RANGE = (2.0, 20.0)            # page_header_sp, staff spaces (library.SET_RANGES)
KEYS = {"page_header_sp": "a number from 2 to 20 (staff spaces)"}      # key -> what it accepts
HELP = ("# partitor library settings: defaults for a piece with no value of its own.\n"
        "# Change them with `partitor set KEY=VALUE` (no piece id), not by hand.\n")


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
    raise ValueError(f"{key}: not a library setting (the keys: {', '.join(KEYS)})")


def load(root: Path) -> dict:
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
    return f"{val:g}" if isinstance(val, float) else str(val)


def apply(root: Path, pairs: list[str]) -> list[str]:
    """apply -> the changes made, 'key: old -> new', after writing the file. `KEY=` or `KEY=default`
    removes the key (the built-in value again). Nothing is written when one pair is wrong."""
    have = load(root)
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
    have = load(root)
    return [f"  {k:<16} {show(k, have.get(k)):<10} {why}" for k, why in KEYS.items()]


def header_sp(root: Path) -> float | None:
    """header_sp -> the library value of page_header_sp, or None (the built-in value)."""
    return load(root).get("page_header_sp")
