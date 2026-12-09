"""Client HTTP dengan TLS fingerprint browser-asli (wreq).

Clean-room implementation (MIT © 2026 STAR Corps Bks). Arsitektur mengikuti
GHD3 `app/client.py` (emulasi per-keluarga browser + versi ≤ UA), implementasi
sendiri.

Fakta API wreq 0.13 (diintrospeksi langsung, jangan ditebak):
- `client.get(...)` ASYNC → mengembalikan awaitable Response.
- `resp.status` = StatusCode (pakai `.as_int()` / bandingkan `== 206`).
- `resp.headers` = HeaderMap: `.get(name)` → memoryview bytes, case-insensitive.
- `Client(...)` kwargs: `emulation`, `redirect`, `tls_verify`, `timeout`
  (timedelta), `user_agent`.
- `Emulation(profile=Profile, platform=Platform)` — 10 keluarga, 140 profil.

Dunia sync (probe/CLI) memakai `make_send`; mesin async (Fase task) memakai
`make_asend`.
"""

from __future__ import annotations

import asyncio
import inspect
import re
from dataclasses import dataclass
from datetime import timedelta
from pathlib import Path
from typing import Any, Awaitable, Callable, Mapping

import wreq
from wreq.emulation import Platform, Profile

# ------------------------------------------------------------------ registry

_EMU_RE = re.compile(r"^([A-Za-z]+?)(\d+)$")

# keluarga browser → platform emulasi (target build: Windows, sama seperti GHD3)
PLATFORM_BY_FAMILY: dict[str, Platform] = {
    "chrome": Platform.Windows,
    "edge": Platform.Windows,
    "firefox": Platform.Windows,
    "firefoxprivate": Platform.Windows,
    "opera": Platform.Windows,
    "firefoxandroid": Platform.Android,
    "okhttp": Platform.Android,
    "safari": Platform.MacOS,
    "safariipad": Platform.MacOS,
    "safarios": Platform.IOS,
}

# token UA → keluarga (urutan penting: Edge/Opera UA ikut memuat "Chrome/…")
UA_TOKENS: tuple[tuple[str, str], ...] = (
    (r"\bEdg(?:e|A|iOS)?/(\d+)", "edge"),
    (r"\bOPR/(\d+)", "opera"),
    (r"\bFxiOS/(\d+)", "firefox"),
    (r"\bFirefox/(\d+)", "firefox"),
    (r"\bChrome/(\d+)", "chrome"),
    (r"\bCriOS/(\d+)", "chrome"),
    (r"\bokhttp/(\d+)", "okhttp"),
    (r"\bVersion/(\d+)[\d.]* Mobile.*Safari", "safarios"),
    (r"\bVersion/(\d+)[\d.]* Safari", "safari"),
)

FALLBACK_PROFILE = "Chrome131"


class ClientError(RuntimeError):
    """Konfigurasi atau pemakaian client tidak valid."""


def build_registry() -> dict[str, dict[int, str]]:
    """Peta keluarga → {versi: nama profil} dari wreq.Emulation (introspeksi)."""
    registry: dict[str, dict[int, str]] = {}
    for name in dir(wreq.Emulation):
        m = _EMU_RE.match(name)
        if m and isinstance(getattr(wreq.Emulation, name), Profile):
            registry.setdefault(m.group(1).lower(), {})[int(m.group(2))] = name
    return registry


_REGISTRY = build_registry()


def resolve_profile(request: str, *, user_agent: str = "") -> str:
    """Tentukan nama profil emulasi dari permintaan ("auto"/"chrome"/"chrome131") + UA.

    - "chrome131" (ada versi) → persis; versi tidak ada → terbesar ≤ itu;
      semua lebih besar → versi terendah keluarga itu.
    - "auto" → baca token UA; tak dikenal → FALLBACK_PROFILE."""
    request = (request or "auto").strip()
    if request != "auto":
        m = _EMU_RE.match(request)
        if not m:
            raise ClientError(f"emulasi tidak dikenal: {request!r}")
        family, version = m.group(1).lower(), int(m.group(2))
        return _best_in_family(family, version)

    for pattern, family in UA_TOKENS:
        m = re.search(pattern, user_agent or "", re.IGNORECASE)
        if m:
            return _best_in_family(family, int(m.group(1)))
    return FALLBACK_PROFILE


def _best_in_family(family: str, version: int) -> str:
    versions = _REGISTRY.get(family)
    if not versions:
        raise ClientError(f"keluarga emulasi tidak ada: {family!r}")
    fitting = [v for v in versions if v <= version]
    chosen = max(fitting) if fitting else min(versions)
    return versions[chosen]


# ------------------------------------------------------------------ client

@dataclass(frozen=True)
class ClientConfig:
    emulation: str = "auto"          # "auto" | "chrome131" | "firefox128" | …
    user_agent: str = ""             # kosong = pakai UA bawaan emulasi
    verify_ssl: bool = True          # True → root CA certifi (parity GHD3)
    redirect_limit: int = 10
    timeout: timedelta = timedelta(seconds=30)


def build_client(config: ClientConfig = ClientConfig(), *, ua_hint: str = "") -> wreq.Client:
    """Susun wreq.Client dengan fingerprint browser sesuai config."""
    profile_name = resolve_profile(
        config.emulation, user_agent=config.user_agent or ua_hint
    )
    family = _EMU_RE.match(profile_name).group(1).lower()
    emulation = wreq.Emulation(
        profile=getattr(wreq.Emulation, profile_name),
        platform=PLATFORM_BY_FAMILY.get(family, Platform.Windows),
    )
    import certifi  # root CA sekelas GHD3 (certifi.where())

    kwargs: dict[str, Any] = {
        "emulation": emulation,
        "redirect": wreq.redirect.Policy.limited(config.redirect_limit),
        "tls_verify": Path(certifi.where()) if config.verify_ssl else False,
        "timeout": config.timeout,
    }
    if config.user_agent:
        kwargs["user_agent"] = config.user_agent
    return wreq.Client(**kwargs)


# ------------------------------------------------------------------ seam

def headers_to_dict(header_map: Any) -> dict[str, str]:
    """HeaderMap → dict[str, str] ber-kunci huruf kecil (properti wreq:
    pasangan key/value berupa memoryview bytes)."""
    out: dict[str, str] = {}
    for key, value in header_map:
        out[bytes(key).decode("latin-1").lower()] = bytes(value).decode("latin-1")
    return out


def make_asend(
    client: wreq.Client,
) -> Callable[[str, Mapping[str, str]], Awaitable[tuple[int, dict[str, str]]]]:
    """Seam ASYNC: (url, headers) → (status_int, headers_dict). Untuk mesin task."""

    async def asend(url: str, headers: Mapping[str, str]) -> tuple[int, dict[str, str]]:
        resp = await client.get(url, headers=dict(headers))
        status = resp.status.as_int()
        hdrs = headers_to_dict(resp.headers)
        await resp.bytes()  # kecil (probe) — sekalian lepas koneksi
        closer = resp.close()
        if inspect.isawaitable(closer):
            await closer
        return status, hdrs

    return asend


def make_send(
    client: wreq.Client,
) -> Callable[[str, Mapping[str, str]], tuple[int, dict[str, str]]]:
    """Seam SYNC untuk probe/CLI — membungkus asend dengan asyncio.run.
    WAJIB dipanggil dari thread tanpa event loop berjalan (di loop async,
    pakai make_asend)."""
    asend = make_asend(client)

    def send(url: str, headers: Mapping[str, str]) -> tuple[int, dict[str, str]]:
        try:
            asyncio.get_running_loop()
        except RuntimeError:
            return asyncio.run(asend(url, headers))
        raise ClientError("make_send dipanggil di dalam loop async — pakai make_asend")

    return send


# ------------------------------------------------------------------ streaming

AStream = Callable[
    [str, Mapping[str, str]],
    Awaitable[tuple[int, dict[str, str], "AsyncIterator[bytes]"]],
]


def make_astream(client: wreq.Client) -> AStream:
    """Seam STREAMING untuk engine: (url, headers) → (status, headers, async-iter bytes).
    Iterasi selesai/terputus akan menutup koneksi (finally pada generator)."""

    async def astream(
        url: str, headers: Mapping[str, str]
    ) -> tuple[int, dict[str, str], AsyncIterator[bytes]]:
        resp = await client.get(url, headers=dict(headers))
        status = resp.status.as_int()
        hdrs = headers_to_dict(resp.headers)

        async def chunks() -> AsyncIterator[bytes]:
            try:
                async for chunk in resp.stream():
                    if isinstance(chunk, (bytes, bytearray, memoryview)) and chunk:
                        yield bytes(chunk)
            finally:
                closer = resp.close()
                if inspect.isawaitable(closer):
                    await closer

        return status, hdrs, chunks()

    return astream


@dataclass
class WreqTransport:
    """Bundle seam sync (probe) + async-stream (engine) dari satu wreq.Client."""

    client: wreq.Client

    def __post_init__(self) -> None:
        self.send = make_send(self.client)
        self.astream = make_astream(self.client)

    def close(self) -> None:
        self.client.close()
