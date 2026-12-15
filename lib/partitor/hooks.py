# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Nathan Wilkes
"""The platform seam (DESIGN.md §12.6): the few places where a platform pack may change the core.

The core is Linux. The functions here are the Linux behaviour. A platform pack (a package in
platforms/<os>/, for example partitor_windows) calls install(pack) at its own entry point, before
cli_main.main(); install replaces these functions with the pack's. The core never imports a pack,
and on Linux no pack is installed (PACK is None).

Rules: this module imports nothing from the package and holds no platform code. Callers use
`hooks.NAME` (rule R1: install rebinds the names). No module of the stage-cache hash
(stagecache.analysis_modules) imports this module, so a pack cannot change the cache key.
A new hook is a change of API: raise API, and update DESIGN.md §12.6."""
from __future__ import annotations

import os
from pathlib import Path

API = 6                          # 2: setup_hint; 3: ocr_runner, ocr_id; 4: ask_handler, event_handler; 5: can_fork; 6: ocr_langs
PACK = None                      # the installed pack (a module or object); None on Linux

_GIB = 1 << 30


def available_memory() -> int:
    """available_memory -> bytes of memory the machine can still give: MemAvailable of
    /proc/meminfo; 4 GiB when it cannot be read."""
    try:
        for line in Path("/proc/meminfo").read_text().splitlines():
            if line.startswith("MemAvailable:"):
                return int(line.split()[1]) * 1024
    except (OSError, ValueError, IndexError):
        pass
    return 4 * _GIB


def console_init() -> None:
    """console_init: prepare the console before the first output. Linux: nothing."""


def tesseract_path() -> str | None:
    """tesseract_path -> the tesseract program. Linux: None, which keeps the PATH search of
    vision._TESS. A pack gives a path to use instead."""
    return None


def ocr_runner():
    """ocr_runner -> a function (gray, digits) -> str that reads one line of text, or None.
    Linux: None, which keeps the tesseract program of vision._TESS. vision.ocr_line calls the
    function with the padded crop as a 2-D uint8 array (ink 0, paper 255) and digits True for
    bar numbers. The function reads the image as one line (tesseract --psm 7), with only the
    characters 0-9 when digits is True, and returns the raw text; ocr_line folds the white
    space."""
    return None


def ocr_id() -> str | None:
    """ocr_id -> name and version of the OCR engine of ocr_runner, for the stage-cache key
    (stagecache.tesseract_id). Linux: None."""
    return None


def ocr_langs() -> list[str] | None:
    """ocr_langs -> the OCR languages the platform can read (tesseract names: eng, deu, lat, ita,
    fra), or None. Linux: None, which asks the program (`tesseract --list-langs`). A pack that
    has an ocr_runner gives the list of the language data it carries. The runner gets the
    languages as a third argument (a string, 'eng+deu') only when they are not just 'eng'."""
    return None


def default_library() -> str:
    """default_library -> the library folder when PARTITOR_LIBRARY is not set. Linux: None,
    which keeps library.LIBRARY_DEFAULT."""
    return None


def locked_hint() -> str:
    """locked_hint -> the hint under the error when an output file cannot be written."""
    return "Check that you may write to the folder and that no other program holds the file."


def setup_hint() -> str:
    """setup_hint -> the hint under the error when the library folder lacks inbox/ or library/."""
    return "Run: partitor-init (see docs/INSTALL.md)."


def ask_handler():
    """ask_handler -> a function (console.Question) -> str that answers the questions of the
    engine, or None. Linux: None, which keeps input() in console.ask. The function returns the
    answer as the operator would type it ("" for Enter, "q" to stop); console.ask then handles
    it as a typed answer. EOFError or KeyboardInterrupt from it stops the wizard (Abort)."""
    return None


def can_fork() -> bool:
    """can_fork -> True where the engine may fork worker processes. Linux: os.fork exists. A pack
    where os.fork exists but cannot work (WebAssembly) says False; then one job runs."""
    return hasattr(os, "fork")


def event_handler():
    """event_handler -> a function (kind, data) that receives the progress and state events of
    console.event (data: a dict of JSON values), or None. Linux: None (no events)."""
    return None


HOOKS = ("available_memory", "console_init", "tesseract_path", "ocr_runner", "ocr_id", "ocr_langs",
         "default_library", "locked_hint", "setup_hint", "ask_handler", "event_handler", "can_fork")
_LINUX = {name: globals()[name] for name in HOOKS}


class PackError(RuntimeError):
    """A platform pack that does not fit this core (API or hook names)."""


def install(pack) -> None:
    """install: use the hooks of pack. pack.API must equal API; every public function of
    the pack whose name is in HOOKS replaces the Linux one. A name that is not a hook is
    an error (a typo would else be silently ignored)."""
    global PACK
    if getattr(pack, "API", None) != API:
        raise PackError(f"platform pack {getattr(pack, '__name__', pack)!r} has API "
                        f"{getattr(pack, 'API', None)}; this partitor needs API {API}")
    names = [n for n in getattr(pack, "HOOKS", ())]
    unknown = sorted(set(names) - set(HOOKS))
    if unknown:
        raise PackError(f"platform pack names unknown hooks: {', '.join(unknown)}")
    for name in names:
        globals()[name] = getattr(pack, name)
    PACK = pack


def uninstall() -> None:
    """uninstall: back to the Linux hooks (tests)."""
    global PACK
    globals().update(_LINUX)
    PACK = None
