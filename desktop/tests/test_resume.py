"""Test resume record — save/load progres byte-range.
Jalankan dari root downloader-core:  python -m unittest discover -s tests -t . -v
"""

from __future__ import annotations

import os
import tempfile
import unittest
from pathlib import Path

from core.chunker import RangeWorker, plan_ranges, split_slowest
from core.resume import (
    HEADER,
    RECORD_SUFFIX,
    RecordError,
    delete_record,
    load_record,
    record_path_for,
    save_record,
)


class TestResumeRecord(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.path = os.path.join(self.dir.name, "video.mp4" + RECORD_SUFFIX)

    def tearDown(self):
        self.dir.cleanup()

    def _sample_workers(self):
        ws = plan_ranges(10_000, 4)
        split_slowest(ws, 2)
        # simulasi progres berbeda-beda
        ws[0].position = ws[0].end
        ws[1].position = ws[1].start + 123
        ws[2].position = ws[2].start + 7
        return ws

    def test_record_path_naming(self):
        self.assertEqual(record_path_for("/x/video.mp4"), Path("/x/video.mp4.dcr"))

    def test_roundtrip(self):
        ws = self._sample_workers()
        save_record(self.path, ws, 10_000)
        loaded = load_record(self.path, expected_total=10_000)
        self.assertEqual(loaded, ws)  # position tersimpan persis

    def test_atomic_no_tmp_left(self):
        save_record(self.path, self._sample_workers(), 10_000)
        parent = Path(self.path).parent
        leftovers = [p.name for p in parent.iterdir() if p.name.endswith(".tmp")]
        self.assertEqual(leftovers, [])

    def test_load_missing_raises(self):
        with self.assertRaises(RecordError):
            load_record(self.path)

    def test_load_bad_magic(self):
        Path(self.path).write_bytes(b"XXXX" + b"\x00" * (HEADER.size - 4 + 24))
        with self.assertRaises(RecordError):
            load_record(self.path)

    def test_load_truncated_row(self):
        ws = self._sample_workers()
        save_record(self.path, ws, 10_000)
        data = Path(self.path).read_bytes()
        Path(self.path).write_bytes(data[:-5])  # potong di tengah baris terakhir
        with self.assertRaises(RecordError):
            load_record(self.path)

    def test_load_total_mismatch(self):
        save_record(self.path, self._sample_workers(), 10_000)
        with self.assertRaises(RecordError):
            load_record(self.path, expected_total=9_999)

    def test_load_overlap_rejected(self):
        """Record dengan overlap = tidak konsisten — JANGAN pernah di-reset diam-diam."""
        ws = [RangeWorker(0, 50, 100), RangeWorker(50, 50, 200)]
        # save_record menerima apa adanya (pemanggil yang validasi), load yang menolak
        save_record(self.path, ws, 200)
        with self.assertRaises(RecordError):
            load_record(self.path, expected_total=200)

    def test_load_gap_rejected(self):
        ws = [RangeWorker(0, 0, 100), RangeWorker(101, 101, 200)]
        save_record(self.path, ws, 200)
        with self.assertRaises(RecordError):
            load_record(self.path, expected_total=200)

    def test_save_rejects_empty(self):
        with self.assertRaises(RecordError):
            save_record(self.path, [], 100)
        with self.assertRaises(RecordError):
            save_record(self.path, [RangeWorker(0, 0, 10)], 0)

    def test_delete_idempotent(self):
        save_record(self.path, self._sample_workers(), 10_000)
        delete_record(self.path)
        self.assertFalse(os.path.exists(self.path))
        delete_record(self.path)  # tidak raise

    def test_resume_then_split_keeps_invariant(self):
        """Rangkaian nyata: load record → split lagi → progres awal tetap."""
        ws = self._sample_workers()
        save_record(self.path, ws, 10_000)
        loaded = load_record(self.path, expected_total=10_000)
        before = {w.start: w.position for w in loaded}
        split_slowest(loaded, 2)  # menyisipkan worker baru ke `loaded`
        for w in loaded:
            if w.start in before:  # worker lama: progres tidak boleh berubah
                self.assertEqual(w.position, before[w.start])
            else:                  # worker baru: mulai dari awal rentangnya
                self.assertEqual(w.position, w.start)


if __name__ == "__main__":
    unittest.main()
