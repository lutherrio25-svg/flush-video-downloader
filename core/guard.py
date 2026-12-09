"""Guard unduhan — proteksi integritas sebelum data ditulis ke disk.

Clean-room implementation (MIT © 2026 STAR Corps Bks).
Referensi spesifikasi: RFC 9110 §14.4 (Content-Range), §15.5 (client error 4xx).
"""

from __future__ import annotations

import errno
import re

# errno yang berarti media tujuan tidak bisa dipercaya — henti langsung, jangan retry.
FATAL_ERRNOS = frozenset({errno.ENOSPC, errno.EDQUOT, errno.EROFS, errno.EIO})

# Status 4xx yang permanen: retry percuma sampai URL/kredensial berubah.
PERMANENT_STATUSES = frozenset({400, 401, 403, 404, 405, 410, 451})

# Header tanda challenge Cloudflare (mitigated): body bukan konten yang diminta.
CF_MITIGATED_HEADER = "cf-mitigated"

_CONTENT_RANGE_RE = re.compile(
    r"^\s*bytes\s+(?P<first>\d+)-(?P<last>\d+)/(?P<total>\d+|\*)\s*$",
    re.IGNORECASE,
)
_UNSATISFIED_RE = re.compile(r"^\s*bytes\s+\*/(?P<total>\d+|\*)\s*$", re.IGNORECASE)


class ContentRangeError(ValueError):
    """Content-Range tidak valid atau tidak cocok dengan range yang diminta."""

    def __init__(self, reason: str):
        super().__init__(reason)
        self.reason = reason


def parse_content_range(value: str | bytes) -> tuple[int, int, int | None]:
    """Parse header Content-Range apa adanya (tanpa cocok-ke-request).

    Return (first, last, total) — total None bila server tidak tahu ukuran akhir.
    Raise ContentRangeError untuk format rusak atau nilai mustahil.
    """
    if isinstance(value, (bytes, bytearray)):
        value = bytes(value).decode("latin-1", "replace")
    if not value or not value.strip():
        raise ContentRangeError("header kosong")

    m = _UNSATISFIED_RE.match(value)
    if m:
        raise ContentRangeError("unsatisfied range (server menolak range yang diminta)")

    m = _CONTENT_RANGE_RE.match(value)
    if not m:
        raise ContentRangeError(f"format bukan content-range yang valid: {value!r}")

    first = int(m.group("first"))
    last = int(m.group("last"))
    total: int | None = None if m.group("total") == "*" else int(m.group("total"))

    if first > last:
        raise ContentRangeError(f"first > last dalam content-range: {value!r}")
    if total is not None and last >= total:
        raise ContentRangeError(f"last >= total dalam content-range: {value!r}")

    return first, last, total


def validate_content_range(
    value: str | bytes,
    requested_start: int,
    requested_end: int,
) -> tuple[int, int, int | None]:
    """Validasi header Content-Range untuk request `bytes=requested_start-requested_end`.

    Return (first, last, total) — total None bila server tidak tahu ukuran akhir
    (caller memutuskan: fallback single-stream / gagal). Raise ContentRangeError
    untuk format rusak, unsatisfied-range, atau range yang tidak sesuai permintaan.
    """
    first, last, total = parse_content_range(value)

    if first != requested_start or last != requested_end:
        raise ContentRangeError(
            f"range tidak cocok: server {first}-{last}, diminta {requested_start}-{requested_end}"
        )

    return first, last, total


def is_permanent_failure(status: int, headers: dict[str, str] | None = None) -> bool:
    """True kalau kegagalan tidak layak di-retry (butuh perubahan URL/kredensial)."""
    if status in PERMANENT_STATUSES:
        return True
    if headers:
        for k, v in headers.items():
            if k.lower() == CF_MITIGATED_HEADER and v.strip():
                return True
    return False


def is_fatal_errno(err: OSError) -> bool:
    """True kalau error disk wajib menghentikan unduhan seketika."""
    return isinstance(err, OSError) and err.errno in FATAL_ERRNOS
