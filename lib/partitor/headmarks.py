# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Nathan Wilkes
"""Page numbers and running heads above the first staff: what the parts leave out.

A row is left out only on the evidence of two or more pages. Without it, the row stays: a
title, a piece number on one page, a tempo mark or a rehearsal letter is never dropped."""
from __future__ import annotations

import re

EDGE_OFF = 0.3      # a page number stands this far from the page centre (page widths) ...
CENTRE_OFF = 0.05   # ... or this near to it
SAME_Y = 0.015      # a running head stands at the same height (page heights) ...
SAME_X = 0.05       # ... and at the same side distance (page widths; mirrored pages too)
HEAD_ABOVE_SP = 3.0  # a running head stands this far above the first staff
HEAD_MIN_CHARS = 4
LONE_TOP = 0.08     # a number seen on one page only: its centre is in this top part of the page (page heights),
LONE_NEAR = 1       # ... at an outer edge, and it is the PDF page number or this near to it
_NUMBER = re.compile(r"^(?:[-–—]\s*)?(\d{1,4})(?:\s*[-–—])?$")


def _row_place(row, frame) -> tuple[float, float]:
    """(distance from the page centre in page widths, height in page heights) of a row."""
    w, h = frame[0], frame[1]
    return abs((row[0] + row[2]) / 2 - w / 2) / w, (row[1] + row[3]) / 2 / h


def page_header_drops(pages: "list[tuple[int, str, list, tuple]]") -> dict[str, list[list[int]]]:
    """page_header_drops -> {system id: [box]} of the rows to leave out of the parts.

    pages: per page (page number from 0, id of its first system, rows (x0, y0, x1, y1, text),
    frame (page width, page height, staff space, top of the first staff) in the same px).
    A page number: digits alone, at an outer edge or in the centre, whose value follows the
    page sequence on 2 or more pages. A running head: the same text at the same place on 2 or
    more pages, well above the first staff, at an outer edge or in the centre."""
    numbers: dict[int, set] = {}
    heads: list[tuple[str, float, float, int, str, list]] = []
    seq: list[tuple[int, int, str, list]] = []
    for pno, sid, rows, frame in pages:
        for row in rows:
            off, y = _row_place(row, frame)
            if not (off > EDGE_OFF or off <= CENTRE_OFF):
                continue
            text, box = str(row[4]).strip(), [int(v) for v in row[:4]]
            m = _NUMBER.match(text)
            if m:
                key = int(m.group(1)) - pno
                numbers.setdefault(key, set()).add(pno)
                seq.append((key, pno, sid, box))
            elif len(text) >= HEAD_MIN_CHARS and box[3] <= frame[3] - HEAD_ABOVE_SP * frame[2]:
                heads.append((" ".join(text.split()).lower(), off, y, pno, sid, box))
    out: dict[str, list] = {}
    for key, pno, sid, box in seq:
        if len(numbers[key]) >= 2:
            out.setdefault(sid, []).append(box)
        elif abs(key - 1) <= LONE_NEAR:                # one page only: the PDF page number or a neighbour of it,
            frame = next(f for q, _s, _r, f in pages if q == pno)   # at an outer edge in the top margin
            off, y = _row_place([*box, ""], frame)
            if off > EDGE_OFF and y <= LONE_TOP and box[3] <= frame[3] - HEAD_ABOVE_SP * frame[2]:
                out.setdefault(sid, []).append(box)
    for text, off, y, pno, sid, box in heads:
        if any(q != pno and t == text and abs(o - off) <= SAME_X and abs(z - y) <= SAME_Y
               for t, o, z, q, _s, _b in heads):
            out.setdefault(sid, []).append(box)
    return out
