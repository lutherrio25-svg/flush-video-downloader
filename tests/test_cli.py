"""Test CLI (main.py) — arg parsing + E2E subprocess ke server lokal.
Jalankan dengan venv project: .venv/Scripts/python.exe -m unittest discover -s tests -t .
"""

from __future__ import annotations

import http.server
import subprocess
import sys
import tempfile
import threading
import unittest
from pathlib import Path

from main import (
    EXIT_FILE_EXISTS,
    EXIT_OK,
    EXIT_USAGE,
    _stream_name_from_url,
    format_bytes,
    format_duration,
    format_speed,
    parse_headers,
)
from tests.test_engine import _RangeHandler

MAIN = Path(__file__).resolve().parent.parent / "main.py"

_MASTER = "\n".join([
    "#EXTM3U",
    '#EXT-X-STREAM-INF:BANDWIDTH=1280000,RESOLUTION=640x360',
    "low/index.m3u8",
    '#EXT-X-STREAM-INF:BANDWIDTH=2560000,RESOLUTION=1280x720',
    "high/index.m3u8",
])

_MEDIA = "\n".join([
    "#EXTM3U",
    "#EXT-X-TARGETDURATION:6",
    "#EXTINF:6.0,",
    "s0.ts",
    "#EXTINF:6.0,",
    "s1.ts",
    "#EXT-X-ENDLIST",
])


class _PlaylistHandler(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        if self.path.endswith("master.m3u8"):
            body = _MASTER.encode()
        elif self.path.endswith("media.m3u8"):
            body = _MEDIA.encode()
        else:
            self.send_response(404)
            self.end_headers()
            return
        self.send_response(200)
        self.send_header("Content-Type", "application/vnd.apple.mpegurl")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args):  # senyap
        pass


class TestCliHelpers(unittest.TestCase):
    def test_format_bytes(self):
        self.assertEqual(format_bytes(0), "0 B")
        self.assertEqual(format_bytes(1023), "1023 B")
        self.assertEqual(format_bytes(1024), "1.0 KB")
        self.assertEqual(format_bytes(5 * 1024 * 1024), "5.0 MB")

    def test_format_speed(self):
        self.assertEqual(format_speed(2048), "2.0 KB/s")

    def test_format_duration(self):
        self.assertEqual(format_duration(5), "5d")
        self.assertEqual(format_duration(65), "1m 5d")
        self.assertEqual(format_duration(3661), "1j 1m 1d")

    def test_parse_headers_ok(self):
        h = parse_headers(["Cookie: a=1", "X-Token :  abc "])
        self.assertEqual(h, {"Cookie": "a=1", "X-Token": "abc"})

    def test_parse_headers_bad(self):
        with self.assertRaises(ValueError):
            parse_headers(["tanpa-titik-dua"])
        with self.assertRaises(ValueError):
            parse_headers([": nilai-tanpa-nama"])


class TestCliEndToEnd(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), _RangeHandler)
        cls.port = cls.server.server_address[1]
        threading.Thread(target=cls.server.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()

    def _run(self, *args, timeout=120):
        return subprocess.run(
            [sys.executable, str(MAIN), *args],
            capture_output=True, text=True, timeout=timeout,
        )

    def test_cli_download_probe_and_overwrite_guard(self):
        url = f"http://127.0.0.1:{self.port}/f.bin"
        with tempfile.TemporaryDirectory() as d:
            # 1) probe mode
            r = self._run(url, "--probe")
            self.assertEqual(r.returncode, EXIT_OK, r.stdout + r.stderr)
            self.assertIn("f.bin", r.stdout)
            self.assertIn("dukungan range: ya", r.stdout)

            # 2) unduh penuh
            r = self._run(url, "-o", d)
            self.assertEqual(r.returncode, EXIT_OK, r.stdout + r.stderr)
            out = Path(d) / "f.bin"
            self.assertEqual(out.read_bytes(), _RangeHandler.data)
            self.assertIn("selesai", r.stdout)

            # 3) file sudah ada + tanpa record → tolak, minta --force
            r = self._run(url, "-o", d)
            self.assertEqual(r.returncode, EXIT_FILE_EXISTS, r.stdout + r.stderr)
            self.assertIn("--force", r.stderr)

            # 4) --force → timpa, hasil tetap benar
            r = self._run(url, "-o", d, "--force")
            self.assertEqual(r.returncode, EXIT_OK, r.stdout + r.stderr)
            self.assertEqual(out.read_bytes(), _RangeHandler.data)

    def test_cli_bad_header_usage(self):
        r = self._run("http://127.0.0.1/x", "-H", "salah-format")
        self.assertEqual(r.returncode, EXIT_USAGE)
        self.assertIn("header salah format", r.stderr)


class TestCliStreamProbe(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), _PlaylistHandler)
        cls.port = cls.server.server_address[1]
        threading.Thread(target=cls.server.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()

    def _run(self, *args, timeout=60):
        return subprocess.run(
            [sys.executable, str(MAIN), *args],
            capture_output=True, text=True, timeout=timeout,
        )

    def test_stream_name_from_url(self):
        self.assertEqual(_stream_name_from_url("https://x/a/b/film.m3u8?tok=1"), "film")
        self.assertEqual(_stream_name_from_url("https://x/manifest.mpd#t=1"), "manifest")

    def test_probe_master_playlist(self):
        r = self._run(f"http://127.0.0.1:{self.port}/master.m3u8", "--probe")
        self.assertEqual(r.returncode, EXIT_OK, r.stdout + r.stderr)
        self.assertIn("master playlist", r.stdout)
        self.assertIn("1280x720", r.stdout)
        self.assertIn("--quality", r.stdout)

    def test_probe_media_playlist(self):
        r = self._run(f"http://127.0.0.1:{self.port}/media.m3u8", "--probe")
        self.assertEqual(r.returncode, EXIT_OK, r.stdout + r.stderr)
        self.assertIn("2 segmen", r.stdout)
        self.assertIn("VOD", r.stdout)


if __name__ == "__main__":
    unittest.main()
