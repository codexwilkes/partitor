# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Nathan Wilkes
"""Accelerators of the analysis (DESIGN.md §12.6, "Kernels of the browser"): functions that a platform
pack may give for a few heavy pixel operations. On Linux every entry is None and the code of the
analysis runs as it always did (cv2, numpy).

The modules of the stage-cache hash may not import `hooks`, so `cli_main.apply_pack` copies the
functions of the hooks `morph`, `rotate`, `warp_y` and `clef_screen` into ACCEL, as it does for
vision._TESS. A function returns the array (or scores) or None for an input it does not take (the
caller then uses the code below). A function that gives an answer gives the same bytes as the code it
replaces (morph, rotate, warp_y); the scores of clef_screen are approximate and only choose which
candidates cv2 computes exactly (clef._clef_once).

This module imports no image package at the top: a light command does not load them."""
from __future__ import annotations

ACCEL: dict = {"morph": None, "rotate": None, "warp_y": None, "clef_screen": None}


def morph_ex(src, mode: int, kernel):
    """morph_ex <uint8 image> <cv2.MORPH_ERODE|DILATE|OPEN|CLOSE> <structuring element> -> the image after
    cv2.morphologyEx(src, mode, kernel) (anchor at the centre of the kernel, OpenCV's default border). With a
    pack's morph function that takes the input: the same bytes from that function. Only for a kernel that
    is not a full rectangle (a rectangle is cheap in cv2)."""
    fn = ACCEL["morph"]
    if fn is not None:
        out = fn(src, int(mode), kernel)
        if out is not None:
            return out
    import cv2
    return cv2.morphologyEx(src, mode, kernel)
