# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Nathan Wilkes
"""The platform seam (DESIGN.md §12.6): the few places where a platform pack may change the core.

The core is Linux. The functions here are the Linux behaviour. A platform pack (a package in
platforms/<os>/, for example partitor_windows) calls install(pack) at its own entry point, before
cli_main.main(); install replaces these functions with the pack's. The core never imports a pack.
On Linux a pack is installed only when the Rust kernels are built (platforms/linux: the kernel hooks,
morph to clef_screen); else PACK is None.

Rules: this module imports nothing from the package and holds no platform code. Callers use
`hooks.NAME` (rule R1: install rebinds the names). No module of the stage-cache hash
(stagecache.analysis_modules) imports this module, so a pack cannot change the cache key.
A new hook is a change of API: raise API, and update DESIGN.md §12.6."""
from __future__ import annotations

import os
from pathlib import Path

API = 10                         # 2: setup_hint; 3: ocr_runner, ocr_id; 4: ask_handler, event_handler; 5: can_fork; 6: ocr_langs; 7: morph, rotate, warp_y, clef_screen; 8: dewarp, components; 9: binarize, divide; 10: page_pool
PACK = None                      # the installed pack (a module or object); None on Linux without the Rust kernels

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


def page_pool():
    """page_pool -> a function (pdf, dpi, pages, joins, cache), or None. Linux: None. For a platform that cannot
    fork but has other workers (the web app). detect with one job and build call it before their page loop with the pages
    of the loop (from 0). It analyses those that the stage cache lacks (cache: stagecache.StageCache) and puts their
    entries there. It gives nothing back: the page loop then reads the entries, and analyses every page that is still
    missing. So a pack that does only a part, or nothing, changes the time and not the output."""
    return None


def event_handler():
    """event_handler -> a function (kind, data) that receives the progress and state events of
    console.event (data: a dict of JSON values), or None. Linux: None (no events)."""
    return None


def morph():
    """morph -> a function (src, mode, kernel) -> array or None that does cv2.morphologyEx for the platform,
    or None. Linux: None, which keeps cv2. src is a 2-D uint8 array, mode one of cv2.MORPH_ERODE, DILATE, OPEN,
    CLOSE (0 to 3), kernel the structuring element (2-D uint8, anchor at its centre, every row one run of
    ones). The function gives the array that cv2.morphologyEx gives (the same bytes, OpenCV's default border),
    or None for an input it does not take; the core then calls cv2. Used by vision._hwindow and by the ellipse
    kernels (accel.morph_ex). Each output pixel is the minimum or maximum of input pixels (the kernel holds its
    anchor), so an input of 0 and 1 gives 0 and 1: vision._hwindow passes a bool image as its bytes and reads a
    C-contiguous, writable uint8 answer as bool, without a copy either way."""
    return None


def rotate():
    """rotate -> a function (grey, a, b) -> array or None, or None. Linux: None, which keeps the numpy form,
    npkernels.rotate. grey is a 2-D uint8 array, a and b the integers round(cos * 2**30) and round(sin * 2**30) of
    the angle. The function gives the rotated image with the integer bilinear sampler of vision._sample (the same
    bytes), or None for an input it does not take."""
    return None


def warp_y():
    """warp_y -> a function (grey, mapy) -> array or None, or None. Linux: None, which keeps the numpy code of
    vision.dewarp. grey is a 2-D uint8 array, mapy a float32 array of its shape (the source row of each pixel).
    The function gives the resampled image, with the sampler of vision._sample and the row rounded to 1/1024
    px as np.rint does (the same bytes), or None for an input it does not take."""
    return None


def dewarp():
    """dewarp -> a function (grey, ya, da) -> array or None, or None (1.3.0). Linux: None, which keeps the numpy form,
    npkernels.dewarp. grey is a 2-D uint8 array, ya the float64 rows of the tracks in
    increasing order, da a float64 array (len(ya), width): the displacement of each track per column. The function
    gives the image that vision.dewarp makes from them (source row y + np.interp(y, ya, da[:, x]) as float32, then
    the sampler of warp_y: the same bytes), or None for an input it does not take."""
    return None


def components():
    """components -> a function (src, connectivity) -> (n, labels, stats, centroids) or None, or None (1.3.0).
    Linux: None, which keeps cv2.connectedComponentsWithStats. src is a 2-D uint8 array (non-zero is ink),
    connectivity 8 or 4. The function gives what cv2.connectedComponentsWithStats(src, connectivity=connectivity)
    gives in the OpenCV of the platform (int32 labels and stats, float64 centroids: the same bytes, the same order of
    the labels), or None for an input it does not take; the core then calls cv2. Used through accel.components."""
    return None


def binarize():
    """binarize -> a function (norm, otsu, guard) -> bool array or None, or None. Linux: None, which keeps the
    numpy form, npkernels.binarize. norm is a 2-D uint8 array (the flattened grey), otsu and guard whole numbers.
    The function gives (norm < otsu) | (vision.sauvola(norm) & (norm < guard)): the same bytes as a C-contiguous,
    writable bool array, or None for an input it does not take."""
    return None


def divide():
    """divide -> a function (grey, bg) -> uint8 array or None, or None. Linux: None, which keeps the numpy
    code of vision.flatten. grey and bg are 2-D uint8 arrays of one shape (the page and its background). The function
    gives grey / max(bg, 1) * 255 in float32, cut to 0..255 and truncated to uint8 (the same bytes), or None for an input
    it does not take."""
    return None


def clef_screen():
    """clef_screen -> a function (a, lines, colmask, m, taps, templates, cand) -> float64 array or None, or None.
    Linux: None, which keeps the numpy form, npkernels.clef_screen. The arrays a, lines, colmask are
    2-D 0/1 images of one staff start, m the shift margin in columns, taps the float32 Gaussian taps, templates a
    list of (ty, glyph) with a 2-D bool glyph, cand a list of (template index, tx). The function gives an
    approximate score of each candidate (normalised cross-correlation, error far below accel.CLEF_SCREEN_EPS), or
    None. The core computes the exact score with cv2 for every candidate that can win, and checks the error."""
    return None


HOOKS = ("available_memory", "console_init", "tesseract_path", "ocr_runner", "ocr_id", "ocr_langs",
         "default_library", "locked_hint", "setup_hint", "ask_handler", "event_handler", "can_fork", "page_pool",
         "morph", "rotate", "warp_y", "dewarp", "components", "binarize", "divide", "clef_screen")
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
