"""Test core.resolve — adapter fetch + alur resolve halaman → sumber media."""

from __future__ import annotations

import asyncio
import unittest

from core import resolve
from core.resolve import FetchResponse, job_kind_for, is_direct_media, pick_best, tidy_sources


class _Status:
    def __init__(self, value: int) -> None:
        self._value = value

    def as_int(self) -> int:
        return self._value


class _Resp:
    def __init__(self, status: int, headers, body: bytes, url: str) -> None:
        self.status = _Status(status)
        self.headers = headers          # pasangan (bytes, bytes) ala HeaderMap
        self._body = body
        self.url = url

    async def bytes(self) -> bytes:
        return self._body

    def close(self) -> None:
        return None


class _Client:
    def __init__(self, resp: _Resp) -> None:
        self._resp = resp
        self.calls: list[tuple[str, dict]] = []

    async def get(self, url: str, headers: dict) -> _Resp:
        self.calls.append((url, dict(headers)))
        return self._resp


def run(coro):
    return asyncio.run(coro)


class TestFetchAdapter(unittest.TestCase):
    def test_reads_textual_body(self):
        client = _Client(_Resp(
            200,
            [(b"content-type", b"text/html; charset=utf-8"),
             (b"server", b"nginx")],
            b"<html>halo</html>", "https://x/id/1"))
        fetch = resolve.make_fetch_impl(client)
        resp = run(fetch("https://x/id/1", {"headers": {"Referer": "https://x"}}))
        self.assertEqual(resp.status, 200)
        self.assertEqual(run(resp.text()), "<html>halo</html>")
        self.assertEqual(resp.url, "https://x/id/1")
        self.assertEqual(resp.headers["content-type"], "text/html; charset=utf-8")
        self.assertEqual(client.calls[0][1], {"Referer": "https://x"})

    def test_skips_binary_body(self):
        """video/mp4 besar tidak boleh ditampung di memori."""
        client = _Client(_Resp(
            200, [(b"content-type", b"video/mp4")],
            b"\x00" * 1024, "https://cdn/v.mp4"))
        fetch = resolve.make_fetch_impl(client)
        resp = run(fetch("https://cdn/v.mp4"))
        self.assertEqual(resp._body, b"")
        self.assertEqual(resp.headers["content-type"], "video/mp4")


class TestHelpers(unittest.TestCase):
    def test_is_direct_media(self):
        self.assertTrue(is_direct_media("https://x/v.mp4"))
        self.assertTrue(is_direct_media("https://x/master.m3u8?tok=1"))
        self.assertTrue(is_direct_media("https://x/a.mp3"))
        self.assertFalse(is_direct_media("https://detik.watch/abc"))
        self.assertFalse(is_direct_media("https://x/page.html"))
        self.assertFalse(is_direct_media(""))

    def test_job_kind_for(self):
        self.assertEqual(job_kind_for({"kind": "hls"}), "stream")
        self.assertEqual(job_kind_for({"kind": "dash"}), "stream")
        self.assertEqual(job_kind_for({"kind": "video"}), "file")
        self.assertEqual(job_kind_for({}), "file")

    def test_pick_best_empty(self):
        self.assertIsNone(pick_best([]))

    def test_fetch_response_text_utf8(self):
        resp = FetchResponse(status=200, headers={}, url="u",
                             _body="héllo".encode("utf-8"))
        self.assertEqual(run(resp.text()), "héllo")


class TestResolveFlow(unittest.TestCase):
    """resolve_async → extract.scan_html_deep dengan fetch adapter + opts."""

    def setUp(self):
        self.seen: dict = {}
        self.original = resolve.extract.scan_html_deep

        async def fake_scan(fetch, start_url, opts):
            self.seen = {"url": start_url, "opts": dict(opts),
                         "fetch": fetch}
            return [{"url": "https://cdn/v.m3u8", "label": "1080p",
                     "kind": "hls", "from": "config-file"}]

        resolve.extract.scan_html_deep = fake_scan
        self.addCleanup(lambda: setattr(resolve.extract, "scan_html_deep",
                                        self.original))

    def test_resolve_async_passes_opts_and_returns_sources(self):
        class _FakeClient:
            def close(self):
                pass

        sources = run(resolve.resolve_async(
            "https://detik.watch/abc", headers={"Referer": "https://detik.watch"},
            client=_FakeClient()))
        self.assertEqual(sources[0]["kind"], "hls")
        self.assertEqual(self.seen["url"], "https://detik.watch/abc")
        self.assertEqual(self.seen["opts"]["maxFetch"], 8)
        self.assertEqual(self.seen["opts"]["headers"],
                         {"Referer": "https://detik.watch"})
        self.assertEqual(job_kind_for(sources[0]), "stream")

    def test_resolve_sync_from_plain_thread(self):
        import threading

        out: list = []
        t = threading.Thread(
            target=lambda: out.extend(resolve.resolve_sync(
                "https://x/", client=type("C", (), {"close": lambda self: None})())))
        t.start()
        t.join(timeout=10)
        self.assertEqual(len(out), 1)
        self.assertEqual(out[0]["label"], "1080p")

    def test_resolve_error_wrapped(self):
        async def boom(fetch, start_url, opts):
            raise ValueError("kacau")

        resolve.extract.scan_html_deep = boom
        with self.assertRaises(resolve.ResolveError):
            run(resolve.resolve_async(
                "https://x/", client=type("C", (), {"close": lambda self: None})()))


if __name__ == "__main__":
    unittest.main()
