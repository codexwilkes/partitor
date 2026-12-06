# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Nathan Wilkes and partitor contributors
"""The H-bar of a multi-bar rest: its look (layout key `rest_bar`), its drawing and the
measure that replaces a run of rest bars (DESIGN.md §4.3 item 11)."""
from __future__ import annotations

import numpy as np


REST_BAR_SP = 26.0      # width of a multi-bar rest (H-bar) measure
# H-bar look (layout key `rest_bar`): (bar thickness sp, serif thickness sp, first and last staff
# line the serif spans (0 = top line, 4 = bottom line), least serif width px). `engraved` follows
# Bravura's restHBar (SMuFL): a thick bar, thin serifs from line 2 to line 4.
REST_BAR_STYLES = {"engraved": (1.0, 0.16, 1, 3, 2),
                   "bold": (1.0, 0.35, 0, 4, 3),
                   "heavy": (0.9, 0.5, 0, 4, 4)}       # the look of 0.8.11 to 0.8.30
REST_BAR_DEFAULT = "engraved"
MERGE_EDGE_SP = 0.8     # clear of the barlines (sp)
MERGE_SAVE_SP = 3.0     # a merge must save this much width (sp)
MERGE_MIN_SP = 8.0      # narrowest merged measure (sp)


def draw_hbar(img: np.ndarray, top: int, a: int, b: int, sp: float, style: str = REST_BAR_DEFAULT) -> None:
    """draw_hbar -> nothing; draws in img the H-bar of one staff from column a to
    column b: the bar on the middle line, a serif at each end. top: the row of the
    top line. style: a key of REST_BAR_STYLES (an unknown one draws the default)."""
    bt, st, k0, k1, least = REST_BAR_STYLES.get(style) or REST_BAR_STYLES[REST_BAR_DEFAULT]
    th = max(1, int(round(0.1 * sp)))
    mid = top + int(round(2 * sp))
    half = int(bt / 2 * sp)
    img[max(0, mid - half):mid + half + 1, a:b] = True
    sw = max(least, int(round(st * sp)))
    for xx in (a, b - sw):
        img[top + int(round(k0 * sp)):top + int(round(k1 * sp)) + th, xx:xx + sw] = True


def rest_bar_block(img: np.ndarray, xa: int, xb: int, tops: list[int], sp: float,
                   style: str = REST_BAR_DEFAULT) -> np.ndarray | None:
    """rest_bar_block -> the columns of one multi-bar rest measure (an H-bar on
    each staff, serifs at both ends, see draw_hbar) that replace img[:, xa:xb], or
    None when the measure would save less than MERGE_SAVE_SP. The staff lines come
    from the column of img near xa. tops: the row of the top line of each staff."""
    orig = xb - xa
    w = int(max(MERGE_MIN_SP * sp, min(REST_BAR_SP * sp, 0.85 * orig)))
    if orig - w < MERGE_SAVE_SP * sp:
        return None
    col = img[:, min(xb - 1, xa + int(sp))].copy()      # staff lines only
    block = np.repeat(col[:, None], w, axis=1)
    for t in tops:
        draw_hbar(block, t, int(2 * sp), w - int(2 * sp), sp, style)
    return block
