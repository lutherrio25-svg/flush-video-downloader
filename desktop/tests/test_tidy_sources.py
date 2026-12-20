"""Test tidy_sources — pemilihan sumber "on point" (0.7.1)."""
from __future__ import annotations

import unittest

from core.resolve import tidy_sources


def _s(url: str, kind: str, label: str = "auto") -> dict:
    return {"url": url, "kind": kind, "label": label, "from": "direct+deep"}


class TestTidySources(unittest.TestCase):
    def test_kosong(self):
        self.assertEqual(tidy_sources([]), [])
        self.assertEqual(tidy_sources(None), [])

    def test_duplikat_url_dibuang(self):
        srcs = [_s("https://a/x.mp4", "video", "720p"),
                _s("https://a/x.mp4", "video", "720p")]
        self.assertEqual(len(tidy_sources(srcs)), 1)

    def test_junk_other_dibuang_bila_ada_media(self):
        """Kasus keluhan user: 1 video + 4 'other · meta+deep' → cuma video."""
        srcs = [_s("https://a/v.mp4", "video"),
                _s("https://a/meta1", "other"),
                _s("https://a/meta2", "other"),
                _s("https://a/meta3", "other"),
                _s("https://a/meta4", "other")]
        pool = tidy_sources(srcs)
        self.assertEqual(len(pool), 1)
        self.assertEqual(pool[0]["kind"], "video")

    def test_other_dipakai_bila_tidak_ada_media(self):
        srcs = [_s("https://a/m1", "other"), _s("https://a/m2", "other")]
        self.assertEqual(len(tidy_sources(srcs)), 2)

    def test_hls_dash_audio_ikut_media(self):
        srcs = [_s("https://a/x.m3u8", "hls"), _s("https://a/x.mpd", "dash"),
                _s("https://a/x.mp3", "audio"), _s("https://a/meta", "other")]
        pool = tidy_sources(srcs)
        self.assertEqual({s["kind"] for s in pool}, {"hls", "dash", "audio"})

    def test_url_kosong_dibuang(self):
        srcs = [{"url": "", "kind": "video"}, _s("https://a/v.mp4", "video")]
        self.assertEqual(len(tidy_sources(srcs)), 1)


if __name__ == "__main__":
    unittest.main()
