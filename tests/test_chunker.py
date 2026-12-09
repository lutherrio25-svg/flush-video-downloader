"""Test chunker — logika pembagian byte-range.
Jalankan dari root downloader-core:  python -m unittest discover -s tests -t . -v
"""

from __future__ import annotations

import unittest

from core.chunker import (
    PlanError,
    RangeWorker,
    absorb_empty_right,
    empty_right_of,
    plan_ranges,
    prune_done,
    split_slowest,
    validate_coverage,
)


def workers_from(specs):
    """specs = [(start, position, end), ...]"""
    return [RangeWorker(*s) for s in specs]


class TestPlanRanges(unittest.TestCase):
    def test_coverage_exact_and_contiguous(self):
        ws = plan_ranges(1000, 3)
        self.assertEqual([(w.start, w.end) for w in ws], [(0, 334), (334, 667), (667, 1000)])
        validate_coverage(ws, 1000)

    def test_remainder_to_front(self):
        ws = plan_ranges(7, 3)
        self.assertEqual([w.end - w.start for w in ws], [3, 2, 2])

    def test_count_clamped_to_total(self):
        ws = plan_ranges(3, 10)
        self.assertEqual(len(ws), 3)
        validate_coverage(ws, 3)

    def test_invalid_params(self):
        with self.assertRaises(PlanError):
            plan_ranges(0, 3)
        with self.assertRaises(PlanError):
            plan_ranges(100, 0)


class TestSplitSlowest(unittest.TestCase):
    def test_splits_largest_remaining(self):
        ws = workers_from([(0, 50, 150), (150, 150, 160), (160, 160, 210)])
        # sisa: 100, 10, 50 — max() memilih elemen pertama dengan sisa 100
        new = split_slowest(ws, 2)
        self.assertEqual(len(new), 1)
        self.assertEqual(ws[0].end, 100)          # bagian pertama: 50..100
        self.assertEqual((ws[1].start, ws[1].end), (100, 150))  # worker baru
        validate_coverage(ws, 210)

    def test_front_piece_gets_remainder(self):
        ws = workers_from([(0, 0, 7)])
        new = split_slowest(ws, 3)
        # split_slowest menyisipkan worker baru ke `ws` langsung
        self.assertEqual([(w.start, w.end) for w in ws], [(0, 3), (3, 5), (5, 7)])
        self.assertEqual([w.start for w in new], [3, 5])
        validate_coverage(ws, 7)

    def test_progress_preserved_on_split(self):
        """Progres worker lama (position) tidak boleh berubah saat split."""
        ws = workers_from([(0, 400, 1000)])
        split_slowest(ws, 2)
        self.assertEqual(ws[0].position, 400)
        self.assertEqual(ws[0].received, 400)

    def test_no_split_when_too_small(self):
        ws = workers_from([(0, 0, 3)])
        self.assertEqual(split_slowest(ws, 5), [])   # sisa 3 < count 5
        self.assertEqual(split_slowest(workers_from([(0, 0, 1)]), 2), [])

    def test_min_remaining_gate(self):
        ws = workers_from([(0, 0, 100)])
        self.assertEqual(split_slowest(ws, 2, min_remaining=200), [])

    def test_invalid(self):
        with self.assertRaises(PlanError):
            split_slowest([], 2)
        with self.assertRaises(PlanError):
            split_slowest(workers_from([(0, 0, 10)]), 1)


class TestAbsorb(unittest.TestCase):
    def test_finished_left_absorbs_empty_right(self):
        ws = workers_from([(0, 100, 100), (100, 100, 200)])
        got = absorb_empty_right(ws)
        self.assertEqual(got, 1)
        self.assertEqual(len(ws), 1)
        self.assertEqual(ws[0].end, 200)
        validate_coverage(ws, 200)

    def test_chained_absorb(self):
        ws = workers_from([(0, 10, 10), (10, 10, 20), (20, 20, 30)])
        self.assertEqual(absorb_empty_right(ws), 2)
        self.assertEqual(ws[0].end, 30)

    def test_running_left_does_not_absorb(self):
        ws = workers_from([(0, 50, 100), (100, 100, 200)])
        self.assertEqual(absorb_empty_right(ws), 0)
        self.assertEqual(len(ws), 2)

    def test_right_with_progress_not_absorbed(self):
        ws = workers_from([(0, 100, 100), (100, 101, 200)])
        self.assertEqual(absorb_empty_right(ws), 0)

    def test_empty_right_of(self):
        ws = workers_from([(0, 50, 100), (100, 100, 200), (200, 201, 300)])
        self.assertIs(empty_right_of(ws, ws[0]), ws[1])
        self.assertIsNone(empty_right_of(ws, ws[1]))  # kanannya sudah terunduh
        self.assertIsNone(empty_right_of(ws, ws[2]))  # tidak ada kanan


class TestInvariants(unittest.TestCase):
    def test_validate_catches_gap(self):
        ws = workers_from([(0, 0, 100), (101, 101, 200)])
        with self.assertRaises(PlanError):
            validate_coverage(ws, 200)

    def test_validate_catches_overlap(self):
        ws = workers_from([(0, 0, 100), (50, 50, 200)])
        with self.assertRaises(PlanError):
            validate_coverage(ws, 200)

    def test_validate_catches_overshoot(self):
        ws = workers_from([(0, 0, 300)])
        with self.assertRaises(PlanError):
            validate_coverage(ws, 200)

    def test_prune_done(self):
        ws = workers_from([(0, 100, 100), (100, 150, 200)])
        self.assertEqual(prune_done(ws), 1)
        self.assertEqual(len(ws), 1)

    def test_worker_rejects_bad_position(self):
        with self.assertRaises(PlanError):
            RangeWorker(start=10, position=5, end=20)

    def test_realistic_session(self):
        """Rangkaian nyata: plan → split ×2 → simulasi unduh → absorb → invarian utuh."""
        total = 10_000
        ws = plan_ranges(total, 8)
        split_slowest(ws, 2)
        split_slowest(ws, 2)
        self.assertEqual(len(ws), 10)
        # simulasi: 3 worker pertama selesai penuh, sisanya separuh jalan
        for w in ws[:3]:
            w.position = w.end
        for w in ws[3:]:
            w.position = w.start + (w.end - w.start) // 2
        absorb_empty_right(ws)  # tidak ada yang 0-byte → tidak ada efek
        validate_coverage(ws, total)


if __name__ == "__main__":
    unittest.main()
