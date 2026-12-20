"""Test routing keluarga YouTube -> yt-dlp."""
from __future__ import annotations

import asyncio
import os
import tempfile
import types
import unittest
from pathlib import Path
from unittest import mock

from core import ytdlp
from core.jobs import JobError


class TestClassify(unittest.TestCase):
    def test_halaman_youtube_true(self):
        for url in (
            "https://www.youtube.com/watch?v=abc1234",
            "https://www.youtube.com/embed/x-79hDn8RCA?list=RDx-79hDn8RCA",
            "https://www.youtube.com/shorts/xyz123abc99",
            "https://www.youtube.com/live/abc1234?feature=share",
            "https://youtu.be/abc1234",
            "https://m.youtube.com/watch?v=abc1234",
        ):
            self.assertTrue(ytdlp.is_youtube_url(url), url)

    def test_googlevideo_dengan_referer_youtube_true(self):
        url = ("https://rr5---sn.googlevideo.com/videoplayback?expire=123"
               "&id=o-AC6&source=youtube")
        self.assertTrue(ytdlp.is_youtube_url(url, {"Referer": "https://www.youtube.com/"}))
        self.assertTrue(ytdlp.is_youtube_url(url))

    def test_bukan_youtube_false(self):
        self.assertFalse(ytdlp.is_youtube_url("https://cdn.contoh.com/video.mp4"))
        self.assertFalse(ytdlp.is_youtube_url(
            "https://other.googlevideo.com/videoplayback?id=1",
            {"Referer": "https://vimeo.com/123"}))
        self.assertFalse(ytdlp.is_youtube_url(""))


class TestTarget(unittest.TestCase):
    def test_stream_mati_dipulihkan_dari_referer(self):
        url = "https://rr5---sn.googlevideo.com/videoplayback?expire=123"
        headers = {"Referer": "https://www.youtube.com/watch?v=dony7UjWhZJ"}
        self.assertEqual(ytdlp.download_target(url, headers),
                         "https://www.youtube.com/watch?v=dony7UjWhZJ")

    def test_tanpa_referer_id_url_apa_adanya(self):
        self.assertEqual(ytdlp.download_target("https://youtu.be/abc"), "https://youtu.be/abc")

    def test_halaman_tanpa_diubah(self):
        u = "https://www.youtube.com/embed/x-79hDn8RCA?list=RDx-79hDn8RCA"
        self.assertEqual(ytdlp.download_target(u), u)


class TestSafeStem(unittest.TestCase):
    def test_nama_jadi_bersih(self):
        self.assertEqual(ytdlp._safe_stem("x-79hDn8RCA?list=RDx", "u"),
                         "x-79hDn8RCA_list_RDx")

    def test_nama_kosong_ada_default(self):
        self.assertEqual(ytdlp._safe_stem("", "u"), "youtube-video")
        self.assertEqual(ytdlp._safe_stem(None, "u"), "youtube-video")


class _FakeProc:
    def __init__(self, lines, code):
        self._lines = lines
        self._code = code
        self.returncode = None

    async def _aiter(self):
        for line in self._lines:
            yield (line + "\r\n").encode()

    @property
    def stdout(self):
        return self._aiter()

    async def wait(self):
        self.returncode = self._code
        return self._code


class TestRun(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dest = Path(tmp.name)

    def _job(self, **kw):
        base = dict(url="https://www.youtube.com/watch?v=abc1234",
                    dest_dir=str(self.dest), name="video contoh",
                    headers={})
        base.update(kw)
        return types.SimpleNamespace(**base)

    def test_tanpa_ytdlp_error_jelas(self):
        with mock.patch.object(ytdlp, "find_binary", lambda: None):
            with self.assertRaises(JobError) as cm:
                asyncio.run(ytdlp.run(self._job(), None))
        self.assertIn("yt-dlp", str(cm.exception))

    def test_run_sukses_progress_dan_hasil(self):
        lines = [
            "[youtube] abc1234: Downloading webpage",
            "[download] Destination: video contoh.mp4",
            "[download]   0.0% of ~ 10.00MiB at 2.00MiB/s ETA 00:05",
            "[download] 100.0% of ~ 10.00MiB at 3.00MiB/s ETA 00:00",
        ]
        events = []

        def fake_exec(*argv, **kw):
            # file hasil "dibuat" yt-dlp palsu sebelum selesai
            (self.dest / "video contoh.mp4").write_bytes(b"x" * 10)
            return _FakeProc(lines, 0)

        with mock.patch.object(ytdlp, "find_binary", lambda: "yt-dlp.exe"), \
             mock.patch.object(ytdlp.asyncio, "create_subprocess_exec",
                               side_effect=fake_exec):
            path = asyncio.run(ytdlp.run(
                self._job(), lambda r, t, s: events.append((r, t, s))))

        self.assertEqual(path, self.dest / "video contoh.mp4")
        self.assertTrue(events)
        # progress 100% dengan total terbaca dari "of ~ 10.00MiB"
        self.assertEqual(events[-1][0], events[-1][1])
        self.assertGreater(events[-1][1], 0)

    def test_exit_gagal_melempar(self):
        def fake_exec(*argv, **kw):
            return _FakeProc(["ERROR: unable to download"], 1)

        with mock.patch.object(ytdlp, "find_binary", lambda: "yt-dlp.exe"), \
             mock.patch.object(ytdlp.asyncio, "create_subprocess_exec",
                               side_effect=fake_exec):
            with self.assertRaises(JobError):
                asyncio.run(ytdlp.run(self._job(), None))

    def test_env_override_dipakai(self):
        with mock.patch.dict(os.environ, {"FLUSH_BUNDLE_YTDLP": "yt-dlp.exe"}), \
             mock.patch.object(ytdlp.shutil, "which",
                               lambda c: "C:/alat/yt-dlp.exe" if c == "yt-dlp.exe" else None):
            self.assertEqual(ytdlp.find_binary(), "C:/alat/yt-dlp.exe")


if __name__ == "__main__":
    unittest.main()
