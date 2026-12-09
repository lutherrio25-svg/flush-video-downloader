"""Test parser M3U8 (core/m3u8.py) — master, media, byterange, key, MAP."""

from __future__ import annotations

import unittest

from core.m3u8 import (
    ByteRange,
    Key,
    MasterPlaylist,
    MediaPlaylist,
    M3U8Error,
    parse_attributes,
    parse_iv,
    parse_m3u8,
)

BASE = "https://cdn.example.com/hls/index.m3u8"


class TestAttrHelpers(unittest.TestCase):
    def test_parse_attributes_quoted_commas(self):
        a = parse_attributes('BANDWIDTH=1280000,CODECS="avc1.4d401f,mp4a.40.2",NAME="hi, there"')
        self.assertEqual(a["BANDWIDTH"], "1280000")
        self.assertEqual(a["CODECS"], "avc1.4d401f,mp4a.40.2")
        self.assertEqual(a["NAME"], "hi, there")

    def test_parse_iv_ok(self):
        self.assertEqual(parse_iv("0x000102030405060708090A0B0C0D0E0F"), bytes(range(16)))

    def test_parse_iv_bad(self):
        with self.assertRaises(M3U8Error):
            parse_iv("0xzz")
        with self.assertRaises(M3U8Error):
            parse_iv("0x00ff")  # bukan 16 byte


class TestMaster(unittest.TestCase):
    TEXT = "\n".join([
        "#EXTM3U",
        '#EXT-X-MEDIA:TYPE=AUDIO,GROUP-ID="aud",NAME="English",LANGUAGE="en",DEFAULT=YES,URI="audio/en.m3u8"',
        '#EXT-X-SESSION-KEY:METHOD=AES-128,URI="key.bin",IV=0x000102030405060708090A0B0C0D0E0F',
        '#EXT-X-STREAM-INF:BANDWIDTH=1280000,AVERAGE-BANDWIDTH=1000000,RESOLUTION=640x360,FRAME-RATE=25.000,CODECS="avc1.4d401f,mp4a.40.2"',
        "low/index.m3u8",
        '#EXT-X-STREAM-INF:BANDWIDTH=2560000,RESOLUTION=1280x720',
        "high/index.m3u8",
        "#EXT-X-STREAM-INF:BANDWIDTH=8000000,RESOLUTION=1920x1080",
        "https://other.example.com/top.m3u8",
    ])

    def test_master_variants(self):
        p = parse_m3u8(self.TEXT, BASE)
        self.assertIsInstance(p, MasterPlaylist)
        self.assertEqual(len(p.variants), 3)
        v0 = p.variants[0]
        self.assertEqual(v0.uri, "https://cdn.example.com/hls/low/index.m3u8")
        self.assertEqual(v0.bandwidth, 1000000)  # AVERAGE-BANDWIDTH menang
        self.assertEqual(v0.average_bandwidth, 1000000)
        self.assertEqual(v0.resolution, (640, 360))
        self.assertEqual(v0.frame_rate, 25.0)
        self.assertIn("mp4a.40.2", v0.codecs)
        self.assertEqual(p.variants[1].bandwidth, 2560000)
        self.assertEqual(p.variants[1].resolution, (1280, 720))
        self.assertEqual(p.variants[2].uri, "https://other.example.com/top.m3u8")  # absolut tetap

    def test_master_renditions_and_keys(self):
        p = parse_m3u8(self.TEXT, BASE)
        self.assertEqual(p.renditions[0].type, "AUDIO")
        self.assertEqual(p.renditions[0].uri, "https://cdn.example.com/hls/audio/en.m3u8")
        self.assertTrue(p.renditions[0].default)
        self.assertEqual(p.session_keys[0].method, "AES-128")
        self.assertEqual(p.session_keys[0].uri, "https://cdn.example.com/hls/key.bin")
        self.assertEqual(p.session_keys[0].iv, bytes(range(16)))

    def test_master_without_variants_errors(self):
        # STREAM-INF ada tapi URI variant hilang → master rusak
        with self.assertRaises(M3U8Error):
            parse_m3u8("#EXTM3U\n#EXT-X-STREAM-INF:BANDWIDTH=1280000\n", BASE)


class TestMedia(unittest.TestCase):
    TEXT = "\n".join([
        "#EXTM3U",
        "#EXT-X-VERSION:7",
        "#EXT-X-TARGETDURATION:6",
        "#EXT-X-MEDIA-SEQUENCE:42",
        '#EXT-X-KEY:METHOD=AES-128,URI="key.bin"',
        '#EXT-X-MAP:URI="init.mp4"',
        "#EXTINF:5.5,",
        "seg0.m4s",
        "#EXTINF:6.0,Part 2",
        "seg1.m4s",
        '#EXT-X-KEY:METHOD=NONE',
        "#EXTINF:4.0,",
        "seg2.m4s",
        "#EXT-X-ENDLIST",
    ])

    def test_media_basic(self):
        p = parse_m3u8(self.TEXT, BASE)
        self.assertIsInstance(p, MediaPlaylist)
        self.assertEqual(len(p.segments), 3)
        self.assertEqual(p.target_duration, 6.0)
        self.assertEqual(p.media_sequence, 42)
        self.assertEqual(p.version, 7)
        self.assertFalse(p.is_live)  # ada ENDLIST
        self.assertAlmostEqual(p.segments[0].duration, 5.5)
        self.assertEqual(p.segments[1].uri, "https://cdn.example.com/hls/seg1.m4s")

    def test_key_applies_then_cleared(self):
        p = parse_m3u8(self.TEXT, BASE)
        self.assertEqual(p.segments[0].key.method, "AES-128")
        self.assertEqual(p.segments[0].key.uri, "https://cdn.example.com/hls/key.bin")
        self.assertEqual(p.segments[1].key.method, "AES-128")
        self.assertIsNone(p.segments[2].key)  # METHOD=NONE membatalkan

    def test_map_persists(self):
        p = parse_m3u8(self.TEXT, BASE)
        for seg in p.segments:
            self.assertEqual(seg.map_uri, "https://cdn.example.com/hls/init.mp4")

    def test_live_without_endlist(self):
        p = parse_m3u8("#EXTM3U\n#EXT-X-TARGETDURATION:6\n#EXTINF:6.0,\ns0.ts\n", BASE)
        self.assertTrue(p.is_live)

    def test_byterange_offsets(self):
        text = "\n".join([
            "#EXTM3U",
            "#EXT-X-TARGETDURATION:6",
            "#EXTINF:6.0,",
            "#EXT-X-BYTERANGE:1000@0",
            "all.ts",
            "#EXTINF:6.0,",
            "#EXT-X-BYTERANGE:2000",  # lanjut dari offset 1000
            "all.ts",
            "#EXT-X-ENDLIST",
        ])
        p = parse_m3u8(text, BASE)
        self.assertEqual(p.segments[0].byterange, ByteRange(length=1000, offset=0))
        self.assertEqual(p.segments[1].byterange, ByteRange(length=2000, offset=1000))

    def test_uri_without_extinf_errors(self):
        with self.assertRaises(M3U8Error):
            parse_m3u8("#EXTM3U\n#EXT-X-TARGETDURATION:6\norphan.ts\n", BASE)

    def test_extinf_without_uri_errors(self):
        with self.assertRaises(M3U8Error):
            parse_m3u8("#EXTM3U\n#EXTINF:6.0,\n", BASE)

    def test_not_m3u8_errors(self):
        with self.assertRaises(M3U8Error):
            parse_m3u8("<html>404</html>", BASE)

    def test_unknown_key_method_errors(self):
        text = "#EXTM3U\n#EXT-X-KEY:METHOD=ROT13,URI=\"k\"\n#EXTINF:1,\ns.ts\n#EXT-X-ENDLIST\n"
        with self.assertRaises(M3U8Error):
            parse_m3u8(text, BASE)


if __name__ == "__main__":
    unittest.main()
