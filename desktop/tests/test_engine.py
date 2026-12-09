"""Test engine — orkestrator unduhan: multi-range, resume, fallback, E2E lokal.
Jalankan dengan venv project (E2E butuh wreq):
    .venv/Scripts/python.exe -m unittest discover -s tests -t . -v
"""

from __future__ import annotations

import asyncio
import hashlib
import http.server
import os
import tempfile
import threading
import unittest
from pathlib import Path

from core.engine import (
    DownloadResult,
    EngineConfig,
    EngineError,
    download,
)
from core.probe import ProbeError
from core.resume import RECORD_SUFFIX, load_record, record_path_for

FAST = EngineConfig(
    save_interval=0.05, retry_delay=0.01, auto_accel=False, max_no_progress_retries=3
)
UNIT = 256 * 1024  # 256 KB


def make_data(size: int) -> bytes:
    return (bytes(range(256)) * (size // 256 + 1))[:size]


class FakeTransport:
    """Server in-memory untuk unit test: balas probe & stream sesuai mode."""

    def __init__(
        self,
        data: bytes,
        *,
        chunk: int = 64 * 1024,
        ignore_range: bool = False,
        drop_after: int | None = None,
        bad_ranges: bool = False,
        probe_unknown: bool = False,
        probe_status: int | None = None,
    ):
        self.data = data
        self.chunk = chunk
        self.ignore_range = ignore_range
        self.drop_after = drop_after
        self.bad_ranges = bad_ranges
        self.probe_unknown = probe_unknown
        self.probe_status = probe_status
        self._sent_ok = 0

    # ---- probe seam (sync)
    def send(self, url, headers):
        if self.probe_status is not None:
            return self.probe_status, {}
        rng = headers.get("Range", "bytes=0-0")
        first, last = self._parse(rng)
        if self.ignore_range:
            return 200, {
                "Content-Length": str(len(self.data)),
                "Content-Type": "application/octet-stream",
            }
        if self.probe_unknown:
            return 206, {"Content-Range": f"bytes {first}-{last}/*"}
        return 206, {
            "Content-Range": f"bytes {first}-{last}/{len(self.data)}",
            "Content-Type": "application/octet-stream",
            "Content-Disposition": 'attachment; filename="fake.bin"',
        }

    # ---- stream seam (async)
    async def astream(self, url, headers):
        if self.bad_ranges:
            return 206, {"Content-Range": "bytes 0-0/1"}, _chunks(b"")
        rng = headers.get("Range", "")
        if self.ignore_range or not rng:
            # server tak menghormati Range ATAU permintaan single-stream polos
            return 200, {"Content-Length": str(len(self.data))}, self._stream(0, len(self.data) - 1)
        first, last = self._parse(rng)
        last = min(last, len(self.data) - 1)
        return (
            206,
            {"Content-Range": f"bytes {first}-{last}/{len(self.data)}"},
            self._stream(first, last),
        )

    def _parse(self, rng: str):
        spec = rng.split("=", 1)[1]
        a, b = spec.split("-", 1)
        return int(a), (int(b) if b else len(self.data) - 1)

    async def _stream(self, first: int, last: int):
        body = self.data[first : last + 1]
        sent = 0
        while sent < len(body):
            piece = body[sent : sent + self.chunk]
            if self.drop_after is not None and self._sent_ok + len(piece) > self.drop_after:
                raise ConnectionError("simulasi koneksi putus")
            self._sent_ok += len(piece)
            yield piece
            sent += len(piece)
            await asyncio.sleep(0)  # beri kesempatan task lain


async def _chunks(b: bytes):
    if b:
        yield b


class TestEngine(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.dest_dir = Path(self.dir.name)

    def tearDown(self):
        self.dir.cleanup()

    def _run(self, coro):
        return asyncio.run(coro)

    def test_multi_range_download_ok(self):
        data = make_data(UNIT)
        t = FakeTransport(data, chunk=32 * 1024)
        res = self._run(
            download("http://x/f.bin", transport=t, dest_dir=self.dest_dir, config=FAST)
        )
        self.assertIsInstance(res, DownloadResult)
        out = Path(res.path)
        self.assertEqual(out.read_bytes(), data)
        self.assertEqual(res.file_size, UNIT)
        self.assertEqual(res.bytes_downloaded, UNIT)
        self.assertFalse(res.resumed)
        self.assertFalse(record_path_for(out).exists())  # sukses = record dibersihkan

    def test_resume_after_drop(self):
        data = make_data(UNIT)
        t1 = FakeTransport(data, drop_after=UNIT // 2)
        with self.assertRaises(EngineError) as ctx:
            self._run(download("http://x/f.bin", transport=t1, dest_dir=self.dest_dir, config=FAST))
        self.assertIn("progres", str(ctx.exception))

        dest = self.dest_dir / "fake.bin"
        record = record_path_for(dest)
        self.assertTrue(dest.exists())            # progres TIDAK dihapus
        self.assertTrue(record.exists())          # record tersimpan saat error
        workers = load_record(record, expected_total=UNIT)
        self.assertGreater(sum(w.received for w in workers), 0)  # ada progres nyata

        # panggilan kedua = resume
        t2 = FakeTransport(data)
        res = self._run(download("http://x/f.bin", transport=t2, dest_dir=self.dest_dir, config=FAST))
        self.assertTrue(res.resumed)
        self.assertEqual(dest.read_bytes(), data)
        self.assertFalse(record.exists())

    def test_single_stream_when_range_ignored(self):
        data = make_data(UNIT)
        t = FakeTransport(data, ignore_range=True, chunk=32 * 1024)
        res = self._run(download("http://x/f.bin", transport=t, dest_dir=self.dest_dir, config=FAST))
        out = Path(res.path)
        self.assertEqual(out.read_bytes(), data)
        self.assertEqual(res.workers_used, 1)
        self.assertFalse(record_path_for(out).exists())  # tanpa record (no-range)

    def test_unknown_size_streams_to_end(self):
        data = make_data(UNIT)
        t = FakeTransport(data, probe_unknown=True, chunk=32 * 1024)
        res = self._run(download("http://x/f.bin", transport=t, dest_dir=self.dest_dir, config=FAST))
        out = Path(res.path)
        self.assertEqual(out.read_bytes(), data)
        self.assertEqual(res.file_size, UNIT)  # ukuran = aktual setelah stream selesai

    def test_permanent_probe_failure(self):
        t = FakeTransport(b"", probe_status=404)
        with self.assertRaises(ProbeError):
            self._run(download("http://x/f.bin", transport=t, dest_dir=self.dest_dir, config=FAST))

    def test_bad_ranges_keep_progress(self):
        data = make_data(UNIT)
        t = FakeTransport(data, bad_ranges=True)
        with self.assertRaises(EngineError):
            self._run(download("http://x/f.bin", transport=t, dest_dir=self.dest_dir, config=FAST))
        dest = self.dest_dir / "fake.bin"
        self.assertTrue(dest.exists())
        self.assertTrue(record_path_for(dest).exists())  # progres dibiarkan

    def test_error_never_wipes_file(self):
        """Partial file harus tetap apa adanya setelah gagal (jangan truncate/reset)."""
        data = make_data(UNIT)
        t = FakeTransport(data, drop_after=UNIT // 4)
        with self.assertRaises(EngineError):
            self._run(download("http://x/f.bin", transport=t, dest_dir=self.dest_dir, config=FAST))
        dest = self.dest_dir / "fake.bin"
        self.assertEqual(dest.stat().st_size, UNIT)  # prealokasi utuh, tak di-truncate


# --------------------------------------------------------------------------- E2E wreq

_DATA = make_data(2 * UNIT)  # 512 KB deterministik


class _RangeHandler(http.server.BaseHTTPRequestHandler):
    data = _DATA

    def do_GET(self):
        rng = self.headers.get("Range")
        if rng and rng.startswith("bytes="):
            a, b = rng[6:].split("-", 1)
            first = int(a)
            last = min(int(b) if b else len(self.data) - 1, len(self.data) - 1)
            body = self.data[first : last + 1]
            self.send_response(206)
            self.send_header("Content-Range", f"bytes {first}-{last}/{len(self.data)}")
        else:
            body = self.data
            self.send_response(200)
            self.send_header("Content-Length", str(len(body)))
        self.send_header("Content-Type", "application/octet-stream")
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *a):
        pass


class TestEngineEndToEndWreq(unittest.TestCase):
    """E2E penuh: probe wreq + streaming wreq + engine → file utuh ber-hash."""

    @classmethod
    def setUpClass(cls):
        cls.server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), _RangeHandler)
        cls.port = cls.server.server_address[1]
        threading.Thread(target=cls.server.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()

    def test_download_real_wreq_multi_range(self):
        from core.client import WreqTransport, build_client

        transport = WreqTransport(build_client())
        try:
            with tempfile.TemporaryDirectory() as d:
                res = asyncio.run(
                    download(
                        f"http://127.0.0.1:{self.port}/big.bin",
                        transport=transport,
                        dest_dir=d,
                        config=FAST,
                    )
                )
                out = Path(res.path)
                self.assertEqual(out.read_bytes(), _DATA)
                self.assertEqual(
                    hashlib.sha256(out.read_bytes()).hexdigest(),
                    hashlib.sha256(_DATA).hexdigest(),
                )
                self.assertGreaterEqual(res.workers_used, 1)
                self.assertFalse(record_path_for(out).exists())
        finally:
            transport.close()


if __name__ == "__main__":
    unittest.main()
