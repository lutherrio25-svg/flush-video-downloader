"""Test core.extract — port pustaka ekstraksi media (parser + deep scan).

Fixture inline semua (tanpa jaringan); token X memakai nilai ground-truth node.
"""

from __future__ import annotations

import asyncio
import unittest

from core import extract as E


def run(coro):
    return asyncio.run(coro)


class TestNormalizeAndKind(unittest.TestCase):
    def test_kvs_function_prefix_stripped(self):
        u = E.normalize_url("function/0/https://cdn.example/x.mp4")
        self.assertEqual(u, "https://cdn.example/x.mp4")

    def test_html_entity_in_url(self):
        u = E.normalize_url("https://cdn.example/v.mp4?a=1&b=2")
        self.assertEqual(u, "https://cdn.example/v.mp4?a=1&b=2")

    def test_json_escapes(self):
        self.assertEqual(E.unescape_json(r"a\u0026b\u002525c"), "a&b%25c")
        self.assertEqual(E.unescape_json(r"https:\/\/x\/y"), "https://x/y")

    def test_protocol_relative_and_relative(self):
        self.assertEqual(E.normalize_url("//cdn.example/v.mp4"),
                         "https://cdn.example/v.mp4")
        self.assertEqual(E.normalize_url("/get_file/abc", "https://x/id/1"),
                         "https://x/get_file/abc")

    def test_thumbnail_and_asset_rejected(self):
        self.assertIsNone(E.normalize_url("https://x/poster.jpg"))
        self.assertIsNone(E.normalize_url("https://x/app.js"))
        self.assertIsNone(E.normalize_url("garbage"))

    def test_quotes_stripped(self):
        self.assertEqual(E.normalize_url('"https://x/v.mp4"'),
                         "https://x/v.mp4")

    def test_kind_of(self):
        self.assertEqual(E.kind_of("https://x/a.mp4/"), "video")
        self.assertEqual(E.kind_of("https://x/m.m3u8?tok=1"), "hls")
        self.assertEqual(E.kind_of("https://x/d.mpd"), "dash")
        self.assertEqual(E.kind_of("https://x/s.m4s"), "seg")
        self.assertEqual(E.kind_of(
            "https://scontent.fbcdn.net/v/x.mp4?bytestart=0&byteend=100"),
            "seg")  # byte-range fbcdn = fragmen, bukan video utuh
        self.assertEqual(E.kind_of(
            "https://video.twimg.com/ext_tw_video/videoplayback?mime=audio%2Fmp4"),
            "audio")
        self.assertEqual(E.kind_of("https://x/videoplayback?id=1"), "video")
        self.assertEqual(E.kind_of("https://x/page.html"), "other")

    def test_label_from_url(self):
        self.assertEqual(E.label_from_url("https://x/film_720p.mp4"), "720p")
        self.assertEqual(E.label_from_url("https://x/v?quality_label=hd1080"),
                         "1080p")
        self.assertEqual(E.label_from_url("https://x/v?itag=137"), "1080p")
        self.assertEqual(E.label_from_url("https://x/vid/avc1/720x1280/a.mp4"),
                         "720p")
        self.assertIsNone(E.label_from_url("https://x/v.mp4"))

    def test_ext_of_and_safe_filename(self):
        self.assertEqual(E.ext_of("https://x/get_file/a.mp4/"), "mp4")
        self.assertEqual(E.ext_of("https://x/v?mime=audio%2Fmp4"), "m4a")
        self.assertEqual(E.ext_of("https://x/video/watch"), "mp4")
        self.assertEqual(E.ext_of("https://x/v.webm"), "webm")
        self.assertEqual(E.safe_filename("Judul: Film?*", "720p", "mp4"),
                         "Judul Film [720p].mp4")
        self.assertEqual(E.safe_filename(None, "auto", "mp4"), "video.mp4")
        self.assertEqual(E.safe_filename("A" * 200, None, "mp4"),
                         "A" * 140 + ".mp4")


class TestPageParsers(unittest.TestCase):
    def test_flashvars_kvs(self):
        html = """
        <script>flashvars.video_url = 'function/0/https://cdn.example/get_file/a.mp4';
        flashvars.video_url_text = '480p';</script>
        """
        out = E.parse_flashvars(html, "https://x/id/1")
        self.assertEqual(len(out), 1)
        self.assertEqual(out[0]["url"], "https://cdn.example/get_file/a.mp4")
        self.assertEqual(out[0]["label"], "480p")
        self.assertEqual(out[0]["from"], "flashvars")

    def test_source_tags_extensionless_and_config(self):
        html = """
        <video><source src="//video.detik.example/mp4-14/film" type="video/mp4"></video>
        <script>player.setup({file: 'https://cdn.example/stream/abc.mp4?tok=1'});
        var SRC = 'stream.php?id=9';</script>
        """
        out = E.parse_source_tags(html, "https://x/")
        urls = [s["url"] for s in out]
        self.assertIn("https://video.detik.example/mp4-14/film", urls)
        self.assertIn("https://cdn.example/stream/abc.mp4?tok=1", urls)
        # halaman player bukan media — tidak boleh ditawarkan
        self.assertNotIn("https://x/stream.php?id=9", urls)

    def test_meta_og_video_and_jsonld(self):
        html = """
        <meta property="og:video" content="https://cdn.example/v.mp4">
        <script type="application/ld+json">
        {"contentUrl": "https://cdn.example/other.mp4"}</script>
        """
        out = E.parse_meta(html, "https://x/")
        urls = [s["url"] for s in out]
        self.assertIn("https://cdn.example/v.mp4", urls)
        self.assertIn("https://cdn.example/other.mp4", urls)

    def test_direct_scan_and_hint(self):
        html = """
        var a = "https://cdn.example/movie.mp4";
        var b = "https://video.twimg.com/ext_tw_video/videoplayback?mime=video%2Fmp4&tag=1";
        """
        out = E.parse_direct(html, "https://x/")
        urls = [s["url"] for s in out]
        self.assertIn("https://cdn.example/movie.mp4", urls)
        self.assertIn(
            "https://video.twimg.com/ext_tw_video/videoplayback?mime=video%2Fmp4&tag=1",
            urls)

    def test_direct_preview_label(self):
        out = E.parse_direct('var u="https://cdn.example/preview.mp4";',
                             "https://x/")
        self.assertEqual(out[0]["label"], "preview")

    def test_youtube(self):
        html = """
        <script>var ytInitialPlayerResponse = {"streamingData":{
          "formats":[{"url":"https://googlevideo.example/videoplayback?id=1",
                      "qualityLabel":"360p","mimeType":"video/mp4"},
                     {"signatureCipher":"s=abc","qualityLabel":"720p"}],
          "adaptiveFormats":[{"url":"https://googlevideo.example/audio?id=2",
                              "mimeType":"audio/mp4"}],
          "hlsManifestUrl":"https://manifest.example/master.m3u8"}};</script>
        """
        out = E.parse_youtube(html, "https://youtube.example/watch?v=x")
        urls = [s["url"] for s in out]
        self.assertEqual(len(out), 3)  # cipher dilewati
        self.assertIn("https://manifest.example/master.m3u8", urls)
        audio = [s for s in out if s["kind"] == "audio"]
        self.assertEqual(audio[0]["url"], "https://googlevideo.example/audio?id=2")
        v360 = [s for s in out if s.get("label") == "360p"]
        self.assertEqual(v360[0]["kind"], "video")

    def test_social_meta_and_prio(self):
        html = r"""
        {"playable_url":"https:\/\/scontent.fbcdn.net\/v\/abc.mp4?_nc_cat=1",
         "playable_url_quality_hd":"https:\/\/scontent.fbcdn.net\/v\/hd.mp4",
         "permalink_url":"https:\/\/www.facebook.com\/reel\/1234567890123456",
         "preferred_thumbnail":{"uri":"https:\/\/scontent.fbcdn.net\/t\/p.jpg"},
         "video_owner":{"name":"Budi Santoso"}}
        """
        out = E.parse_social(html, "https://x/")
        self.assertGreaterEqual(len(out), 2)
        hd = [s for s in out if s["label"] == "hd"]
        self.assertEqual(len(hd), 1)
        self.assertEqual(out[0]["label"], "hd")          # HD lebih dulu
        self.assertEqual(out[0]["videoId"], "1234567890123456")
        self.assertIn("scontent.fbcdn.net", out[0]["poster"])
        self.assertEqual(out[0]["title"], "Budi Santoso")

    def test_social_tiktok_unescape(self):
        html = r"""
        {"itemInfo":{"itemStruct":{"video":{"playAddr":
        "https:\/\/v16-webapp.tiktokv.com\/video\/tos\/a\/b.mp4?a=1\u0026b=2"}}}}
        """
        out = E.parse_social(html, "https://www.tiktok.com/@u/video/1")
        self.assertEqual(len(out), 1)
        self.assertIn("a=1&b=2", out[0]["url"])  # \u0026 dibuka

    def test_social_x_token_ground_truth(self):
        """Token syndication X = node ground truth (1890... -> 4kxlypje6oe)."""
        urls = E.social_resolve("https://x.com/user/status/1890000000000000000")
        self.assertEqual(urls, [
            "https://cdn.syndication.twimg.com/tweet-result"
            "?id=1890000000000000000&token=4kxlypje6oe"])

    def test_social_resolve_others(self):
        self.assertEqual(
            E.social_resolve("https://www.tiktok.com/@u/video/712345"),
            ["https://www.tiktok.com/embed/v2/712345"])
        self.assertEqual(
            E.social_resolve("https://www.instagram.com/reel/ABCdef123/"),
            ["https://www.instagram.com/p/ABCdef123/embed/captioned/"])
        self.assertEqual(
            E.social_resolve("https://dai.ly/x7abcd"),
            ["https://www.dailymotion.com/player/metadata/video/x7abcd"])
        self.assertEqual(E.social_resolve("https://example.com/a"), [])

    def test_resolve_embed(self):
        html = """
        <iframe src="/embed/123"></iframe>
        <iframe src="https://other.host/player/9"></iframe>
        <script>var src = "https://same.host/play?id=3";</script>
        <a href="https://same.host/e/5">go</a>
        """
        out = E.resolve_embed(html, "https://same.host/page")
        self.assertIn("https://same.host/embed/123", out)
        self.assertIn("https://other.host/player/9", out)   # iframe lintas host
        self.assertIn("https://same.host/play?id=3", out)
        self.assertIn("https://same.host/e/5", out)
        self.assertNotIn("https://cdn.example/v.mp4",
                         E.resolve_embed('<a href="https://cdn.example/v.mp4">',
                                         "https://x/"))

    def test_subtitles(self):
        html = 'var s = "https://cdn.example/sub.vtt"; var t = "https://c/x.srt";'
        out = E.parse_subtitles(html, "https://x/")
        self.assertEqual({s["kind"] for s in out}, {"sub"})
        self.assertEqual(len(out), 2)

    def test_gather_rank_and_pick(self):
        html = """
        <meta property="og:video" content="https://cdn.example/meta.mp4">
        <script>var u = "https://cdn.example/direct_1080p.mp4";</script>
        """
        out = E.gather(html, "https://x/")
        urls = [s["url"] for s in out]
        self.assertEqual(len(urls), len(set(urls)))  # dedupe per URL
        best = E.pick_best_media(out)
        self.assertEqual(best["url"], "https://cdn.example/direct_1080p.mp4")

    def test_pick_best_skips_preview_and_sub(self):
        items = [
            {"url": "https://x/preview.mp4", "label": "preview", "kind": "video"},
            {"url": "https://x/s.vtt", "label": "subtitle", "kind": "sub"},
            {"url": "https://x/seg.m4s", "label": "auto", "kind": "seg"},
            {"url": "https://x/v.mp4", "label": "360p", "kind": "video"},
        ]
        self.assertEqual(E.pick_best_media(items)["url"], "https://x/v.mp4")
        self.assertIsNone(E.pick_best_media(
            [{"url": "https://x/preview.mp4", "label": "preview",
              "kind": "video"}]))


class FakeResp:
    def __init__(self, status=200, ctype="text/html", body="", url=None):
        self.status = status
        self.headers = {"Content-Type": ctype}
        self._body = body
        self.url = url

    async def text(self):
        return self._body


class TestScanHtmlDeep(unittest.TestCase):
    def test_iframe_chain_to_media(self):
        """halaman -> iframe player -> media terdeteksi (kasus besar 403/hls)."""
        pages = {
            "https://x.watch/abc": FakeResp(body='<iframe src="/player/9"></iframe>'),
            "https://x.watch/player/9": FakeResp(body=(
                '<script>flashvars.video_url = '
                "'function/0/https://cdn.x/get_file/a.mp4';"
                "flashvars.video_url_text = '720p';</script>")),
        }
        calls = []

        async def fetch(url, opts):
            calls.append(url)
            return pages[url]

        out = run(E.scan_html_deep(fetch, "https://x.watch/abc"))
        self.assertEqual([s["url"] for s in out],
                         ["https://cdn.x/get_file/a.mp4"])
        self.assertEqual(out[0]["from"], "flashvars+deep")
        self.assertEqual(out[0]["label"], "720p")
        self.assertIn("https://x.watch/player/9", calls)

    def test_direct_media_response(self):
        """fetch yang berakhir di file media langsung -> langsung jadi sumber."""

        async def fetch(url, opts):
            return FakeResp(ctype="video/mp4", url="https://cdn.x/final.mp4")

        out = run(E.scan_html_deep(fetch, "https://x.page/abc"))
        self.assertEqual(out[0]["kind"], "video")
        self.assertEqual(out[0]["from"], "deep")

    def test_skip_non_text_body(self):
        async def fetch(url, opts):
            return FakeResp(ctype="application/pdf", body="%PDF")

        self.assertEqual(run(E.scan_html_deep(fetch, "https://x/a")), [])

    def test_fetch_error_skipped(self):
        async def fetch(url, opts):
            raise OSError("jaringan")

        self.assertEqual(run(E.scan_html_deep(fetch, "https://x/a")), [])

    def test_seed_html_no_fetch(self):
        calls = []

        async def fetch(url, opts):
            calls.append(url)
            return FakeResp()

        out = run(E.scan_html_deep(fetch, "https://x/a",
                                   {"seedHtml":
                                    '<a href="https://cdn.x/z.mp4">x</a>'}))
        self.assertEqual(calls, [])
        self.assertEqual(len(out), 1)

    def test_headers_forwarded(self):
        seen = {}

        async def fetch(url, opts):
            seen.update(opts)
            return FakeResp()

        run(E.scan_html_deep(fetch, "https://x/a",
                             {"headers": {"Referer": "https://x/"}}))
        self.assertEqual(seen.get("headers"), {"Referer": "https://x/"})


class TestHls(unittest.TestCase):
    MASTER = (
        "#EXTM3U\n"
        "#EXT-X-STREAM-INF:BANDWIDTH=800000,RESOLUTION=640x360\n"
        "https://cdn.x/low/index.m3u8\n"
        "#EXT-X-STREAM-INF:BANDWIDTH=2500000,RESOLUTION=1920x1080\n"
        "https://cdn.x/hi/index.m3u8\n")

    def test_master_variants_sorted(self):
        out = E.parse_hls_master(self.MASTER, "https://x/")
        self.assertEqual(len(out), 2)
        self.assertEqual(out[0]["url"], "https://cdn.x/hi/index.m3u8")
        self.assertEqual(out[0]["label"], "1080p")
        self.assertEqual(out[0]["kind"], "hls")
        self.assertEqual(out[1]["label"], "360p")

    def test_media_playlist(self):
        text = (
            "#EXTM3U\n#EXT-X-KEY:METHOD=AES-128,URI=\"https://cdn.x/k.bin\","
            "IV=0x1234\n#EXT-X-MEDIA-SEQUENCE:10\n"
            "#EXT-X-TARGETDURATION:6\n#EXTINF:6,\nseg0.m4s\n#EXTINF:6,\nseg1.m4s\n"
            "#EXT-X-ENDLIST\n")
        out = E.parse_media_playlist(text, "https://cdn.x/hls/")
        self.assertEqual(out["segments"],
                         ["https://cdn.x/hls/seg0.m4s",
                          "https://cdn.x/hls/seg1.m4s"])
        self.assertEqual(out["mediaSequence"], 10)
        self.assertEqual(out["key"]["method"], "AES-128")
        self.assertEqual(out["key"]["url"], "https://cdn.x/k.bin")
        self.assertTrue(out["isEndlist"])

    def test_media_playlist_fmp4(self):
        text = ('#EXTM3U\n#EXT-X-MAP:URI="init.mp4"\n'
                "#EXTINF:6,\ns0.m4s\n")
        out = E.parse_media_playlist(text, "https://cdn.x/")
        self.assertTrue(out["isFmp4"])
        self.assertEqual(out["initMap"], "https://cdn.x/init.mp4")

    def test_segment_iv(self):
        self.assertEqual(
            E.segment_iv({"ivHex": "1234"}, 0, 0),
            bytes.fromhex("1234".rjust(32, "0")))
        self.assertEqual(
            E.segment_iv(None, 10, 3),
            b"\x00" * 12 + (13).to_bytes(4, "big"))
        self.assertEqual(
            E.segment_iv(None, 0, 0),
            b"\x00" * 16)

    def test_no_key_method_none(self):
        out = E.parse_media_playlist(
            '#EXTM3U\n#EXT-X-KEY:METHOD=NONE\n#EXTINF:6,\ns.ts\n', "https://x/")
        self.assertIsNone(out["key"])


class TestJsBase36(unittest.TestCase):
    def test_node_ground_truth_raw(self):
        """toString(36) mentah dari node.js murni — bukan turunan implementasi ini."""
        self.assertEqual(
            E.js_to_base36((1890000000000000000 / 1e15) * 3.141592653589793),
            "4kx.lypje6oe")
        self.assertEqual(
            E.js_to_base36((1500000000000000000 / 1e15) * 3.141592653589793),
            "3mw.e049oefy")
        self.assertEqual(
            E.js_to_base36((1912345678901234567 / 1e15) * 3.141592653589793),
            "4mv.t78cxqhe")

    def test_node_ground_truth_tokens(self):
        """Token syndication (setelah buang '0' dan titik) = nilai node."""
        cases = [
            (1890000000000000000, "4kxlypje6oe"),
            (1500000000000000000, "3mwe49oefy"),
            (1912345678901234567, "4mvt78cxqhe"),
        ]
        import re as _re
        for id_, want in cases:
            raw = E.js_to_base36((id_ / 1e15) * 3.141592653589793)
            self.assertEqual(_re.sub(r"(0+|\.)", "", raw), want)

    def test_simple_values(self):
        self.assertEqual(E.js_to_base36(0.0), "0")
        self.assertEqual(E.js_to_base36(36.0), "10")
        self.assertEqual(E.js_to_base36(1.5), "1.i")
        self.assertEqual(E.js_to_base36(-2.0), "-2")


if __name__ == "__main__":
    unittest.main()
