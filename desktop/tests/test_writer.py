"""Test writer tulis-posisi.
Jalankan dari root downloader-core:  python -m unittest discover -s tests -t . -v
"""

from __future__ import annotations

import os
import tempfile
import threading
import unittest
from pathlib import Path

from core.writer import PositionalWriter, WriterError


class TestPositionalWriter(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.path = os.path.join(self.dir.name, "out.bin")

    def tearDown(self):
        self.dir.cleanup()

    def test_create_preallocates(self):
        w = PositionalWriter.create(self.path, 1024)
        w.close()
        self.assertEqual(os.path.getsize(self.path), 1024)
        self.assertEqual(Path(self.path).read_bytes(), b"\x00" * 1024)

    def test_discontiguous_writes_land_at_offsets(self):
        with PositionalWriter.create(self.path, 512) as w:
            w.write(0, b"AA")
            w.write(300, b"BB")
            w.write(100, b"CC")
        data = Path(self.path).read_bytes()
        self.assertEqual(data[0:2], b"AA")
        self.assertEqual(data[100:102], b"CC")
        self.assertEqual(data[300:302], b"BB")
        self.assertEqual(data[2:100], b"\x00" * 98)  # gap tetap nol

    def test_overlapping_writes_are_fifo(self):
        with PositionalWriter.create(self.path, 8) as w:
            w.write(0, b"AAAA")
            w.write(2, b"ZZ")
        self.assertEqual(Path(self.path).read_bytes()[:4], b"AAZZ")

    def test_many_small_chunks_batched(self):
        chunks = [bytes([i % 256]) * 10 for i in range(100)]
        with PositionalWriter.create(self.path, 1000, flush_threshold=128) as w:
            for i, c in enumerate(chunks):
                w.write(i * 10, c)
        self.assertEqual(Path(self.path).read_bytes(), b"".join(chunks))

    def test_backpressure_no_deadlock(self):
        """Tulis 200 KB ke buffer 4 KB — write() harus menunggu tapi selesai."""
        total = 200 * 1024
        payload = b"x" * total
        with PositionalWriter.create(
            self.path, total, max_buffer=4096, flush_threshold=1024, batch_size=1024
        ) as w:
            for off in range(0, total, 500):
                w.write(off, payload[off:off + 500])
        self.assertEqual(Path(self.path).read_bytes(), payload)

    def test_flush_drains_before_close(self):
        w = PositionalWriter.create(self.path, 64)
        w.write(0, b"hello")
        w.flush()
        self.assertEqual(w.buffered_bytes, 0)
        # masih terbuka — data sudah di OS
        with open(self.path, "rb") as f:
            self.assertEqual(f.read(5), b"hello")
        w.close()

    def test_write_after_close_raises(self):
        w = PositionalWriter.create(self.path, 8)
        w.close()
        with self.assertRaises(WriterError):
            w.write(0, b"x")

    def test_negative_offset_raises(self):
        with PositionalWriter.create(self.path, 8) as w:
            with self.assertRaises(ValueError):
                w.write(-5, b"x")
            with self.assertRaises(TypeError):
                w.write(0, "bukan bytes")

    def test_error_propagates_to_flush(self):
        """Simulasi error disk: tutup fd di bawah writer, lalu flush harus gagal."""
        w = PositionalWriter.create(self.path, 8)
        os.close(w._fd)  # sabotase disengaja untuk test jalur error
        w.write(0, b"x")
        with self.assertRaises(WriterError) as ctx:
            w.flush()
        self.assertIsNotNone(ctx.exception.cause)

    def test_close_is_idempotent(self):
        w = PositionalWriter.create(self.path, 8)
        w.close()
        w.close()  # tidak boleh raise

    def test_concurrent_writers_consistent(self):
        """4 thread × 250 tulisan acak — hasil akhir harus sesuai urutan FIFO per offset."""
        writers_done = []
        lock = threading.Lock()
        with PositionalWriter.create(self.path, 4 * 1000) as w:
            def run(tag: int):
                for i in range(250):
                    w.write(i * 4, bytes([tag]) * 4)
                with lock:
                    writers_done.append(tag)
            threads = [threading.Thread(target=run, args=(t,)) for t in (1, 2, 3, 4)]
            for t in threads:
                t.start()
            for t in threads:
                t.join()
        self.assertEqual(len(writers_done), 4)
        data = Path(self.path).read_bytes()
        self.assertEqual(len(data), 4 * 1000)  # prealokasi utuh
        # 250 blok (offset 0..996) ditulis 4 thread — tiap blok harus berisi salah satu tag
        for i in range(250):
            block = data[i * 4:(i + 1) * 4]
            self.assertIn(block, (b"\x01" * 4, b"\x02" * 4, b"\x03" * 4, b"\x04" * 4))
        # sisanya belum pernah ditulis → tetap nol
        self.assertEqual(data[1000:], b"\x00" * 3000)


if __name__ == "__main__":
    unittest.main()
