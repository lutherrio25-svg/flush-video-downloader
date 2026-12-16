"""Probe remote file sebelum mengunduh.

(MIT © 2026 STAR Corps Bks).
Strategi: `Range: bytes=1-1` (hemat byte) → kasih ukuran file + dukungan range
dalam satu request. Fallback `bytes=0-0` untuk file 1 byte / server yang aneh
dengan `bytes=1-1`. Server yang mengabaikan Range (balas 200) → verdict
single-stream, ukuran dari Content-Length.

Transport di-inject (callable `send`) supaya logika bisa diuji tanpa jaringan.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Callable, Mapping
from urllib.parse import unquote, urlsplit

from core.guard import ContentRangeError, is_permanent_failure, parse_content_range

PROBE_RANGES = ("bytes=1-1", "bytes=0-0")

_WINDOWS_BAD_CHARS = re.compile(r'[<>:"/\\|?*\x00-\x1f]')
_FILENAME_STAR_RE = re.compile(
    r"filename\*\s*=\s*[^']*'[^']*'([^;]+)", re.IGNORECASE
)
_FILENAME_PLAIN_RE = re.compile(
    r'filename\s*=\s*("(?:[^"\\]|\\.)*"|[^;]+)', re.IGNORECASE
)

# (status, headers) dari transport; headers case-insensitive di sini.
Send = Callable[[str, Mapping[str, str]], tuple[int, Mapping[str, str]]]


@dataclass(frozen=True)
class RemoteFile:
    """Hasil probe — cukup untuk merencanakan unduhan."""

    name: str
    file_size: int | None  # None = ukuran tidak diketahui (server tak melaporkan)
    can_use_range_requests: bool
    content_type: str = ""
    last_modified: str = ""


class ProbeError(RuntimeError):
    """Probe gagal total — URL mati, ditolak, atau respons tak terduga."""

    def __init__(self, reason: str, status: int | None = None):
        super().__init__(reason)
        self.reason = reason
        self.status = status


# ---------------------------------------------------------------------------
# Penamaan file
# ---------------------------------------------------------------------------

def _header(headers: Mapping[str, str], name: str) -> str:
    lname = name.lower()
    for k, v in headers.items():
        if k.lower() == lname:
            return v if isinstance(v, str) else str(v)
    return ""


def _int_header(headers: Mapping[str, str], name: str) -> int | None:
    raw = _header(headers, name).strip()
    if not raw.isdigit():
        return None
    return int(raw)


def sanitize_filename(name: str) -> str:
    """Bersihkan nama agar aman di Windows/macOS/Linux."""
    name = _WINDOWS_BAD_CHARS.sub("_", name)
    name = re.sub(r"\s+", " ", name).strip(" .")
    return name[:255] or "download"


def filename_from_content_disposition(value: str) -> str | None:
    """Ekstrak nama file dari Content-Disposition (mendukung RFC 5987 filename*)."""
    if not value:
        return None
    m = _FILENAME_STAR_RE.search(value)
    if m:
        return sanitize_filename(unquote(m.group(1).strip().strip('"')))
    m = _FILENAME_PLAIN_RE.search(value)
    if m:
        raw = m.group(1).strip()
        if raw.startswith('"') and raw.endswith('"'):
            raw = raw[1:-1].replace('\\"', '"')
        return sanitize_filename(raw)
    return None


def filename_from_url(url: str) -> str:
    """Nama file dari path URL (query/fragment dibuang)."""
    path = urlsplit(url).path
    base = unquote(path.rsplit("/", 1)[-1])
    return sanitize_filename(base) if base else "download"


def pick_filename(url: str, headers: Mapping[str, str]) -> str:
    return (
        filename_from_content_disposition(_header(headers, "content-disposition"))
        or filename_from_url(url)
    )

# --------------------------------------------------------------------------- 
# Gerbang media: respons yang PASTI bukan video jangan disimpan jadi "video"
# ---------------------------------------------------------------------------

_NON_MEDIA_TYPES = frozenset({
    "application/json",
    "application/ld+json",
    "application/javascript",
    "application/ecmascript",
    "application/xhtml+xml",
    "application/xml",
    "application/x-www-form-urlencoded",
})

def is_non_media_content_type(value: str) -> bool:
    """True bila content-type jelas halaman/teks-data, bukan media.

    Sengaja konservatif: ``text/plain`` & ``application/octet-stream``
    tetap lolos (host file malas menandai biner begitu), manifest
    ``application/dash+xml`` / ``application/vnd.apple.mpegurl`` juga
    tetap lolos. Yang ditolak: HTML/XML/JSON/JS — biang file "video"
    berisi halaman berukuran puluhan KB.
    """
    ct = (value or "").split(";", 1)[0].strip().lower()
    if not ct:
        return False
    if ct.endswith("+json"):
        return True
    if ct.startswith("text/"):
        return ct != "text/plain"
    return ct in _NON_MEDIA_TYPES


# ---------------------------------------------------------------------------
# Probe
# ---------------------------------------------------------------------------

def probe(
    send: Send,
    url: str,
    headers: Mapping[str, str] | None = None,
    *,
    filename_hint: str | None = None,
) -> RemoteFile:
    """Probe `url` kembalikan RemoteFile; raise ProbeError kalau tidak bisa diunduh."""
    base_headers = dict(headers or {})
    last_206: Mapping[str, str] | None = None

    for rng in PROBE_RANGES:
        status, resp = send(url, {**base_headers, "Range": rng})

        if is_permanent_failure(status, resp):
            raise ProbeError(f"server menolak (status {status})", status)

        if status == 206:
            total: int | None = None
            cr = _header(resp, "content-range")
            if cr:
                try:
                    _, _, total = parse_content_range(cr)
                except ContentRangeError:
                    total = None
            ct = _header(resp, "content-type")
            if is_non_media_content_type(ct):
                raise ProbeError(
                    f"sumber membalas {ct.split(';')[0].strip()} (bukan video)", status)
            if total is not None:
                return RemoteFile(
                    name=filename_hint or pick_filename(url, resp),
                    file_size=total,
                    can_use_range_requests=True,
                    content_type=_header(resp, "content-type"),
                    last_modified=_header(resp, "last-modified"),
                )
            # 206 tanpa total yang berguna — coba range berikutnya
            last_206 = resp
            continue

        if status == 200:
            ct = _header(resp, "content-type")
            if is_non_media_content_type(ct):
                raise ProbeError(
                    f"sumber membalas {ct.split(';')[0].strip()} (bukan video)", status)
            return RemoteFile(
                name=filename_hint or pick_filename(url, resp),
                file_size=_int_header(resp, "content-length"),
                can_use_range_requests=False,  # server mengabaikan Range
                content_type=_header(resp, "content-type"),
                last_modified=_header(resp, "last-modified"),
            )

        if status == 416:
            # mungkin file 1 byte (bytes=1-1 tak sah) — coba range berikutnya
            continue

        raise ProbeError(f"status tak terduga: {status}", status)

    if last_206 is not None:
        # range berfungsi tapi ukuran tidak pernah dilaporkan
        ct = _header(last_206, "content-type")
        if is_non_media_content_type(ct):
            raise ProbeError(
                f"sumber membalas {ct.split(';')[0].strip()} (bukan video)")
        return RemoteFile(
            name=filename_hint or pick_filename(url, last_206),
            file_size=None,
            can_use_range_requests=True,
            content_type=_header(last_206, "content-type"),
            last_modified=_header(last_206, "last-modified"),
        )

    raise ProbeError("kedua probe ditolak (416) — bukan file yang bisa diunduh", 416)
