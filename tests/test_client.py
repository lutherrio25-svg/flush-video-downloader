"""Test client wreq — registry emulasi, resolver, seam sync/async, E2E lokal.
Jalankan dengan venv project (butuh wreq):  .venv/Scripts/python.exe -m unittest discover -s tests -t . -v
"""

from __future__ import annotations

import asyncio
import http.server
import threading
import unittest

from core.client import (
    FALLBACK_PROFILE,
    ClientConfig,
    ClientError,
    build_client,
    build_registry,
    headers_to_dict,
    make_asend,
    make_send,
    resolve_profile,
)
from core.probe import probe


class TestRegistry(unittest.TestCase):
    def test_families_present(self):
        reg = build_registry()
        for family in ("chrome", "edge", "firefox", "opera", "safari", "okhttp"):
            self.assertIn(family, reg, family)
        self.assertTrue(all(isinstance(v, int) for v in reg["chrome"]))

    def test_profiles_are_profile_instances(self):
        import wreq
        from wreq.emulation import Profile

        self.assertTrue(isinstance(wreq.Emulation.Chrome131, Profile))


class TestResolveProfile(unittest.TestCase):
    def test_explicit_version_exists(self):
        self.assertEqual(resolve_profile("chrome131"), "Chrome131")

    def test_explicit_version_clamps_down(self):
        got = resolve_profile("chrome95")
        self.assertTrue(got.startswith("Chrome"))
        ver = int(got.removeprefix("Chrome"))
        # registry Chrome mulai 100 → tidak ada ≤ 95, jatuh ke terendah keluarga
        self.assertEqual(ver, 100)

    def test_explicit_unknown_version_takes_max(self):
        got = resolve_profile("chrome999")
        self.assertEqual(got, "Chrome154")

    def test_unknown_family_raises(self):
        with self.assertRaises(ClientError):
            resolve_profile("netscape3")

    def test_auto_from_ua_chrome(self):
        ua = "Mozilla/5.0 (Windows NT 10.0) AppleWebKit/537.36 Chrome/131.0.0.0 Safari/537.36"
        self.assertEqual(resolve_profile("auto", user_agent=ua), "Chrome131")

    def test_auto_edge_ua_beats_chrome_token(self):
        ua = "Mozilla/5.0 Chrome/131.0.0.0 Safari/537.36 Edg/131.0.0.0"
        got = resolve_profile("auto", user_agent=ua)
        self.assertTrue(got.startswith("Edge"))
        self.assertLessEqual(int(got.removeprefix("Edge")), 131)

    def test_auto_firefox_ua(self):
        ua = "Mozilla/5.0 (X11; Linux) Firefox/128.0"
        got = resolve_profile("auto", user_agent=ua)
        self.assertTrue(got.startswith("Firefox"))
        self.assertLessEqual(int(got.removeprefix("Firefox")), 128)

    def test_auto_unknown_ua_falls_back(self):
        self.assertEqual(resolve_profile("auto", user_agent="curl/8.5.0"), FALLBACK_PROFILE)


class TestBuildClient(unittest.TestCase):
    def test_smoke_real_wreq(self):
        client = build_client(ClientConfig(emulation="chrome131"))
        self.assertEqual(type(client).__name__, "Client")
        client.close()

    def test_verify_off_and_ua_override(self):
        cfg = ClientConfig(emulation="firefox128", verify_ssl=False, user_agent="TestUA/1.0")
        client = build_client(cfg)
        self.assertEqual(type(client).__name__, "Client")
        client.close()


class TestHeadersToDict(unittest.TestCase):
    def test_lowercase_and_decode(self):
        fake = [
            (memoryview(b"Content-Range"), memoryview(b"bytes 1-1/500")),
            (memoryview(b"X-A"), memoryview(b"B")),
        ]
        self.assertEqual(
            headers_to_dict(fake),
            {"content-range": "bytes 1-1/500", "x-a": "B"},
        )


class TestSendSeam(unittest.TestCase):
    def test_make_send_in_running_loop_raises(self):
        async def runner():
            client = build_client()
            try:
                send = make_send(client)
                with self.assertRaises(ClientError):
                    send("http://x", {})  # loop sedang berjalan → wajib ditolak
            finally:
                client.close()

        asyncio.run(runner())


class _ProbeHandler(http.server.BaseHTTPRequestHandler):
    """Server uji: /range → 206 dengan content-range & disposition; /plain → 200."""

    def do_GET(self):
        if self.path.startswith("/range"):
            self.send_response(206)
            self.send_header("Content-Range", "bytes 1-1/500")
            self.send_header("Content-Type", "video/mp4")
            self.send_header("Content-Disposition", 'attachment; filename="probe.mp4"')
            self.end_headers()
            self.wfile.write(b"x")
        else:
            self.send_response(200)
            self.send_header("Content-Type", "application/zip")
            self.send_header("Content-Length", "3")
            self.end_headers()
            self.wfile.write(b"abc")

    def log_message(self, *a):
        pass


class TestEndToEndLocal(unittest.TestCase):
    """E2E nyata: wreq client sungguhan → probe() sungguhan → server localhost."""

    @classmethod
    def setUpClass(cls):
        cls.server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), _ProbeHandler)
        cls.port = cls.server.server_address[1]
        threading.Thread(target=cls.server.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()

    def test_probe_range_server(self):
        client = build_client(ClientConfig(emulation="chrome131"))
        try:
            send = make_send(client)
            rf = probe(send, f"http://127.0.0.1:{self.port}/range/file.bin")
        finally:
            client.close()
        self.assertEqual(rf.file_size, 500)
        self.assertEqual(rf.name, "probe.mp4")
        self.assertEqual(rf.content_type, "video/mp4")
        self.assertTrue(rf.can_use_range_requests)

    def test_probe_plain_server(self):
        client = build_client(ClientConfig(emulation="auto", user_agent="TestUA/1.0"))
        try:
            send = make_send(client)
            rf = probe(send, f"http://127.0.0.1:{self.port}/plain/data.zip")
        finally:
            client.close()
        self.assertEqual(rf.file_size, 3)
        self.assertEqual(rf.name, "data.zip")
        self.assertFalse(rf.can_use_range_requests)

    def test_asend_shape(self):
        async def run():
            client = build_client()
            try:
                asend = make_asend(client)
                status, headers = await asend(
                    f"http://127.0.0.1:{self.port}/range/f.bin",
                    {"Range": "bytes=1-1"},
                )
                return status, headers
            finally:
                client.close()

        status, headers = asyncio.run(run())
        self.assertEqual(status, 206)
        self.assertEqual(headers.get("content-range"), "bytes 1-1/500")
        self.assertIn("content-disposition", headers)


if __name__ == "__main__":
    unittest.main()
