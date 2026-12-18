# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Nathan Wilkes
"""Tests of the page-number and running-head decision (lib/partitor/headmarks.py)."""
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, "..", "lib"))

from partitor.headmarks import page_header_drops  # noqa: E402

FRAME = (1000, 1400, 10.0, 200.0)       # page 1000 x 1400, sp 10, first staff at y 200


def page(pno, *rows):
    return (pno, f"p{pno + 1}.s1", list(rows), FRAME)


class PageHeaderDropTest(unittest.TestCase):
    def test_a_number_that_follows_the_pages_is_left_out(self):
        got = page_header_drops([page(2, (900, 140, 915, 156, "3")),
                                 page(4, (900, 141, 915, 157, "5"))])
        self.assertEqual(got, {"p3.s1": [[900, 140, 915, 156]], "p5.s1": [[900, 141, 915, 157]]})

    def test_the_printed_number_may_differ_from_the_page_by_one_offset(self):
        got = page_header_drops([page(0, (490, 140, 510, 156, "- 95 -")),
                                 page(1, (490, 140, 510, 156, "96"))])
        self.assertEqual(sorted(got), ["p1.s1", "p2.s1"])

    def test_a_number_on_one_page_stays(self):
        self.assertEqual(page_header_drops([page(0, (900, 140, 915, 156, "11")),
                                            page(1, (30, 140, 45, 156, "40"))]), {})

    def test_a_lone_number_that_is_the_pdf_page_or_a_neighbour_is_left_out(self):
        top = (900, 40, 915, 56)                        # at the outer edge, in the top margin
        self.assertEqual(page_header_drops([page(3, (*top, "4"))]), {"p4.s1": [list(top)]})
        self.assertEqual(page_header_drops([page(3, (*top, "3"))]), {"p4.s1": [list(top)]})
        self.assertEqual(page_header_drops([page(3, (*top, "5"))]), {"p4.s1": [list(top)]})
        self.assertEqual(page_header_drops([page(3, (*top, "9"))]), {})          # a number far from the page
        self.assertEqual(page_header_drops([page(3, (900, 140, 915, 156, "4"))]), {})   # below the margin
        self.assertEqual(page_header_drops([page(3, (300, 40, 315, 56, "4"))]), {})     # not at an edge

    def test_a_number_away_from_edge_and_centre_stays(self):
        rows = [page(0, (300, 140, 315, 156, "1")), page(1, (300, 140, 315, 156, "2"))]
        self.assertEqual(page_header_drops(rows), {})

    def test_a_running_head_repeats_at_its_place(self):
        got = page_header_drops([page(2, (850, 130, 950, 150, "KV 620")),
                                 page(17, (850, 131, 950, 151, "KV 620"))])
        self.assertEqual(sorted(got), ["p18.s1", "p3.s1"])

    def test_a_title_a_mark_and_text_near_the_staff_stay(self):
        self.assertEqual(page_header_drops([page(0, (850, 130, 950, 150, "KV 620"))]), {})
        near = [page(p, (850, 180, 950, 195, "a tempo")) for p in (0, 1)]
        self.assertEqual(page_header_drops(near), {})
        moved = [page(0, (850, 60, 950, 80, "KV 620")), page(1, (850, 130, 950, 150, "KV 620"))]
        self.assertEqual(page_header_drops(moved), {})


if __name__ == "__main__":
    unittest.main()
