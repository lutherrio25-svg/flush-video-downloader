"""Test probe — transport di-inject, tanpa jaringan.
Jalankan dari root downloader-core:  python -m unittest discover -s tests -t . -v
"""

from __future__ import annotations

import unittest

from core.probe import (
    ProbeError,
    RemoteFile,
    filename_from_content_disposition,
    filename_from_url,
    probe,
    sanitize_filename,
)


class FakeSend:
    """Antrean respons: tiap panggilan keluarkan (status, headers) berikutnya."""

    def __init__(self, *responses):
        self.responses = list(responses)
        self.calls: list[dict] = []

    def __call__(self, url, headers):
        self.calls.append({"url": url, "headers": dict(headers)})
        if not self.responses:
            raise AssertionError("FakeSend kehabisan respons")
        return self.responses.pop(0)


class TestProbe(unittest.TestCase):
    def test_206_with_total(self):
        send = FakeSend((206, {
            "Content-Range": "bytes 1-1/500",
            "Content-Type": "video/mp4",
            "Last-Modified": "Mon, 01 Jan 2024 00:00:00 GMT",
            "Content-Disposition": 'attachment; filename="video.mp4"',
        }))
        rf = probe(send, "https://host/dl?id=1")
        self.assertEqual(rf, RemoteFile(
            name="video.mp4", file_size=500, can_use_range_requests=True,
            content_type="video/mp4", last_modified="Mon, 01 Jan 2024 00:00:00 GMT",
        ))
        # probe pertama harus bytes=1-1
        self.assertEqual(send.calls[0]["headers"]["Range"], "bytes=1-1")

    def test_206_quirk_zero_range_accepted(self):
        send = FakeSend((206, {"Content-Range": "bytes 0-0/500"}))
        rf = probe(send, "https://host/f.bin")
        self.assertEqual((rf.file_size, rf.can_use_range_requests), (500, True))

    def test_206_without_total_then_fallback(self):
        send = FakeSend(
            (206, {"Content-Range": "bytes 1-1/*"}),
            (206, {"Content-Range": "bytes 0-0/*"}),
        )
        rf = probe(send, "https://host/f.bin")
        self.assertEqual((rf.file_size, rf.can_use_range_requests), (None, True))
        self.assertEqual(send.calls[1]["headers"]["Range"], "bytes=0-0")

    def test_200_means_no_range(self):
        send = FakeSend((200, {"Content-Length": "999", "Content-Type": "application/octet-stream"}))
        rf = probe(send, "https://host/f.bin")
        self.assertEqual(rf, RemoteFile(
            name="f.bin", file_size=999, can_use_range_requests=False,
            content_type="application/octet-stream",
        ))
        self.assertEqual(len(send.calls), 1)  # tidak perlu probe kedua

    def test_one_byte_file_via_416_fallback(self):
        send = FakeSend(
            (416, {}),
            (206, {"Content-Range": "bytes 0-0/1"}),
        )
        rf = probe(send, "https://host/tiny.bin")
        self.assertEqual((rf.file_size, rf.can_use_range_requests), (1, True))
        self.assertEqual(send.calls[1]["headers"]["Range"], "bytes=0-0")

    def test_416_twice_is_error(self):
        send = FakeSend((416, {}), (416, {}))
        with self.assertRaises(ProbeError) as ctx:
            probe(send, "https://host/empty")
        self.assertEqual(ctx.exception.status, 416)

    def test_permanent_status(self):
        for code in (401, 403, 404, 410):
            send = FakeSend((code, {}))
            with self.assertRaises(ProbeError) as ctx:
                probe(send, "https://host/gone")
            self.assertEqual(ctx.exception.status, code)

    def test_cf_mitigated_challenge(self):
        send = FakeSend((200, {"cf-mitigated": "challenge", "Content-Length": "123"}))
        with self.assertRaises(ProbeError):
            probe(send, "https://host/cf")

    def test_unexpected_status(self):
        send = FakeSend((505, {}))
        with self.assertRaises(ProbeError):
            probe(send, "https://host/weird")

    def test_filename_hint_wins(self):
        send = FakeSend((200, {"Content-Length": "1"}))
        rf = probe(send, "https://host/x", filename_hint="dipilih.mp4")
        self.assertEqual(rf.name, "dipilih.mp4")

    def test_full_flow_range_task_size(self):
        """Ukuran dari probe harus cukup untuk prealokasi + pembagian range."""
        send = FakeSend((206, {"Content-Range": "bytes 1-1/1048576"}))
        rf = probe(send, "https://host/big.bin")
        self.assertEqual(rf.file_size, 1048576)
        self.assertTrue(rf.can_use_range_requests)


class TestFilenames(unittest.TestCase):
    def test_content_disposition_plain(self):
        self.assertEqual(
            filename_from_content_disposition('attachment; filename="my video.mp4"'),
            "my video.mp4",
        )

    def test_content_disposition_rfc5987(self):
        self.assertEqual(
            filename_from_content_disposition("attachment; filename*=UTF-8''caf%C3%A9.mp4"),
            "café.mp4",
        )

    def test_content_disposition_garbage(self):
        self.assertIsNone(filename_from_content_disposition("inline"))
        self.assertIsNone(filename_from_content_disposition(""))

    def test_url_basename_strips_query(self):
        self.assertEqual(filename_from_url("https://host/dir/file.php?a=1&b=2"), "file.php")

    def test_url_root_fallback(self):
        self.assertEqual(filename_from_url("https://host/"), "download")

    def test_sanitize(self):
        self.assertEqual(sanitize_filename('a/b\\c:d*.mp4'), "a_b_c_d_.mp4")
        self.assertEqual(sanitize_filename("name... "), "name")
        self.assertEqual(sanitize_filename("   "), "download")


class TestMediaGate(unittest.TestCase):
    """Respons non-media (HTML/JSON/JS/XML) ditolak — jangan jadi 'video' kecil."""

    def test_200_html_ditolak(self):
        send = FakeSend((200, {"Content-Length": "50000",
                               "Content-Type": "text/html; charset=utf-8"}))
        with self.assertRaises(ProbeError) as ctx:
            probe(send, "https://host/video.mp4")
        self.assertIn("bukan video", ctx.exception.reason)
        self.assertEqual(ctx.exception.status, 200)

    def test_206_json_ditolak(self):
        send = FakeSend((206, {"Content-Range": "bytes 1-1/500",
                               "Content-Type": "application/json"}))
        with self.assertRaises(ProbeError) as ctx:
            probe(send, "https://host/api/video")
        self.assertIn("bukan video", ctx.exception.reason)

    def test_text_plain_tetap_lolos(self):
        send = FakeSend((200, {"Content-Length": "10", "Content-Type": "text/plain"}))
        rf = probe(send, "https://host/note.bin")
        self.assertEqual(rf.file_size, 10)

    def test_manifest_tetap_lolos(self):
        send = FakeSend((200, {"Content-Length": "800",
                               "Content-Type": "application/dash+xml"}))
        rf = probe(send, "https://host/manifest.mpd")
        self.assertEqual(rf.content_type, "application/dash+xml")

    def test_content_type_kosong_tetap_lolos(self):
        send = FakeSend((206, {"Content-Range": "bytes 1-1/500"}))
        rf = probe(send, "https://host/f.bin")
        self.assertEqual(rf.file_size, 500)


if __name__ == "__main__":
    unittest.main()
