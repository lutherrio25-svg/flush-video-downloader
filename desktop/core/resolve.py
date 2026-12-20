"""Resolusi URL halaman web → sumber media (MIT © 2026 STAR Corps Bks).

Membungkus core.extract (parser + deep scan) dengan fetch adapter HTTP nyata
(wreq via core.client) supaya URL halaman webhost bisa langsung diunduh app:
halaman → deteksi sumber media → pilih terbaik → serahkan ke engine
(file) atau N_m3u8DL-RE (hls/dash).

Kontrak fetch adapter (dipahami core.extract.scan_html_deep):
    async def fetch_impl(url, opts) -> Response
    Response: .status:int  .headers:dict[str,str]  .url:str  await .text() -> str

resolve_sync() WAJIB dipanggil dari thread tanpa event loop berjalan
(CLI / worker GUI), bukan dari dalam loop async.
"""

from __future__ import annotations

import asyncio
import inspect
from dataclasses import dataclass, field
from typing import Any, Mapping

from core.client import ClientConfig, build_client, headers_to_dict
from core import extract


class ResolveError(RuntimeError):
    """Resolusi halaman gagal (jaringan / struktur tak dikenal)."""


@dataclass
class FetchResponse:
    """Response minimal yang dibutuhkan core.extract."""

    status: int
    headers: dict[str, str]
    url: str
    _body: bytes = field(default=b"", repr=False)

    async def text(self) -> str:
        return self._body.decode("utf-8", "replace")


# content-type yang body-nya perlu dibaca sebagai teks; selain itu (video/zip
# besar) jangan ditampung di memori — cukup header + status
_TEXTUAL = ("text/", "application/json", "application/xml", "application/xhtml",
            "application/javascript", "application/x-javascript",
            "application/vnd.apple.mpegurl", "application/dash+xml",
            "application/x-mpegurl")


def make_fetch_impl(client: Any):
    """Adapter fetch untuk core.extract dari wreq.Client async."""

    async def fetch_impl(url: str, opts: Mapping[str, Any] | None = None) -> FetchResponse:
        opts = dict(opts or {})
        headers = dict(opts.get("headers") or {})
        resp = await client.get(url, headers=headers)
        try:
            status = resp.status.as_int()
            hdrs = headers_to_dict(resp.headers)
            ctype = hdrs.get("content-type", "").split(";")[0].strip().lower()
            body = b""
            # ctype kosong = kemungkinan halaman → baca; selain itu hanya teks
            if (not ctype) or any(ctype.startswith(p) for p in _TEXTUAL):
                body = bytes(await resp.bytes())
            final = getattr(resp, "url", None) or url
            return FetchResponse(status=status, headers=hdrs,
                                 url=str(final), _body=body)
        finally:
            closer = resp.close()
            if inspect.isawaitable(closer):
                await closer

    return fetch_impl


async def resolve_async(
    url: str,
    *,
    headers: Mapping[str, str] | None = None,
    max_fetch: int = 8,
    client: Any = None,
) -> list[dict]:
    """Deep-scan halaman `url` → daftar sumber media [{url,label,kind,from,…}].

    `client` = wreq.Client (async) — dibuat otomatis kalau None.
    """
    owns = client is None
    if owns:
        client = build_client(ClientConfig())
    try:
        fetch = make_fetch_impl(client)
        opts: dict[str, Any] = {"maxFetch": max_fetch}
        if headers:
            opts["headers"] = dict(headers)
        try:
            return await extract.scan_html_deep(fetch, url, opts)
        except Exception as e:  # noqa: BLE001 — jaringan/parsing tak terduga
            raise ResolveError(f"gagal resolve {url}: {e}") from e
    finally:
        if owns:
            try:
                client.close()
            except Exception:  # noqa: BLE001
                pass


def resolve_sync(
    url: str,
    *,
    headers: Mapping[str, str] | None = None,
    max_fetch: int = 8,
    client: Any = None,
) -> list[dict]:
    """Versi sinkron resolve_async — dari thread tanpa event loop berjalan."""
    return asyncio.run(
        resolve_async(url, headers=headers, max_fetch=max_fetch, client=client)
    )


def pick_best(sources: list[dict]) -> dict | None:
    """Sumber terbaik dari hasil resolve (aturan prioritas core.extract)."""
    if not sources:
        return None
    fn = getattr(extract, "pick_best_media", None)
    return fn(sources) if fn else sources[0]


def tidy_sources(sources: list[dict] | None) -> list[dict]:
    """Bersihkan hasil resolve supaya "on point": buang duplikat URL dan
    kandidat ``other`` (sisa meta/deep-scan) selama masih ada media nyata
    (video/hls/dash/audio). Pemilih sumber cuma menawarkan yang masuk akal.
    """
    seen: set[str] = set()
    uniq: list[dict] = []
    for src in sources or []:
        url = str((src or {}).get("url") or "")
        if not url or url in seen:
            continue
        seen.add(url)
        uniq.append(src)
    real = [s for s in uniq
            if str(s.get("kind") or "") in ("video", "hls", "dash", "audio")]
    return real or uniq


def is_direct_media(url: str) -> bool:
    """URL jelas-jelas media langsung (mp4/m3u8/…) → tak perlu resolve halaman."""
    if not url:
        return False
    kind = extract.kind_of(url)
    return kind in ("video", "audio", "image", "subtitle", "archive", "hls", "dash")


def job_kind_for(source: Mapping[str, Any]) -> str:
    """Map jenis sumber extract → kind job ('stream' untuk hls/dash)."""
    kind = str((source or {}).get("kind") or "")
    return "stream" if kind in ("hls", "dash") else "file"
