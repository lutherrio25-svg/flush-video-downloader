"""HLS M3U8 parser — clean-room (MIT © 2026 STAR Corps Bks).

Master playlist (variant streams) + media playlist (segments), termasuk
EXT-X-BYTERANGE (offset lanjutan), EXT-X-KEY (AES-128/SAMPLE-AES + IV),
EXT-X-MAP (init segment), renditions, live vs VOD (EXT-X-ENDLIST).
Semua URI disimpan ABSOLUS (sudah di-resolve dari base_url).
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from urllib.parse import urljoin


class M3U8Error(ValueError):
    """Playlist M3U8 tidak valid."""


@dataclass(frozen=True)
class ByteRange:
    length: int
    offset: int | None = None  # None = bersambung dari akhir segmen sebelumnya


@dataclass(frozen=True)
class Key:
    method: str  # NONE|AES-128|SAMPLE-AES|SAMPLE-AES-CTR|SAMPLE-AES-CENC
    uri: str | None = None
    iv: bytes | None = None


@dataclass(frozen=True)
class Segment:
    uri: str
    duration: float
    byterange: ByteRange | None = None
    key: Key | None = None  # yang berlaku saat segmen ini
    map_uri: str | None = None  # EXT-X-MAP yang berlaku (init segment)


@dataclass(frozen=True)
class Variant:
    uri: str
    bandwidth: int
    average_bandwidth: int | None = None
    resolution: tuple[int, int] | None = None
    frame_rate: float | None = None
    codecs: str = ""
    name: str = ""


@dataclass(frozen=True)
class Rendition:
    type: str  # AUDIO|SUBTITLES|VIDEO|CLOSED-CAPTIONS
    group_id: str
    name: str
    uri: str | None = None
    language: str = ""
    default: bool = False


@dataclass(frozen=True)
class MasterPlaylist:
    variants: list[Variant]
    renditions: list[Rendition] = field(default_factory=list)
    session_keys: list[Key] = field(default_factory=list)


@dataclass(frozen=True)
class MediaPlaylist:
    segments: list[Segment]
    target_duration: float = 0.0
    media_sequence: int = 0
    is_live: bool = True  # ENDLIST belum ada = live
    version: int | None = None


_ATTR_RE = re.compile(r'([A-Za-z0-9_-]+)=("(?:[^"]*)"|[^,]*)')

_KNOWN_METHODS = {"NONE", "AES-128", "SAMPLE-AES", "SAMPLE-AES-CTR", "SAMPLE-AES-CENC"}


def parse_attributes(raw: str) -> dict[str, str]:
    """Parse `A=1,B="x,y",C=0x2` → dict. Nilai quoted dipertahankan isinya."""
    out: dict[str, str] = {}
    for m in _ATTR_RE.finditer(raw):
        k, v = m.group(1).upper(), m.group(2)
        if len(v) >= 2 and v.startswith('"') and v.endswith('"'):
            v = v[1:-1]
        out[k] = v
    return out


def parse_iv(raw: str) -> bytes:
    v = raw.strip()
    if v.lower().startswith("0x"):
        v = v[2:]
    try:
        data = bytes.fromhex(v)
    except ValueError as e:
        raise M3U8Error(f"IV bukan hex valid: {raw!r}") from e
    if len(data) != 16:
        raise M3U8Error(f"IV wajib 16 byte, dapat {len(data)}: {raw!r}")
    return data


def parse_m3u8(text: str, base_url: str = "") -> MasterPlaylist | MediaPlaylist:
    lines = [ln.strip() for ln in text.lstrip("\ufeff").splitlines() if ln.strip()]
    if not lines or lines[0] != "#EXTM3U":
        raise M3U8Error("bukan playlist M3U8 (#EXTM3U hilang)")
    if any(ln.startswith("#EXT-X-STREAM-INF:") for ln in lines):
        return _parse_master(lines, base_url)
    return _parse_media(lines, base_url)


# --------------------------------------------------------------------------- master


def _parse_master(lines: list[str], base: str) -> MasterPlaylist:
    variants: list[Variant] = []
    renditions: list[Rendition] = []
    keys: list[Key] = []
    pending: dict[str, str] | None = None

    for ln in lines[1:]:
        if ln.startswith("#EXT-X-STREAM-INF:"):
            pending = parse_attributes(ln.split(":", 1)[1])
        elif ln.startswith("#EXT-X-MEDIA:"):
            a = parse_attributes(ln.split(":", 1)[1])
            renditions.append(
                Rendition(
                    type=a.get("TYPE", ""),
                    group_id=a.get("GROUP-ID", ""),
                    name=a.get("NAME", ""),
                    uri=urljoin(base, a["URI"]) if a.get("URI") else None,
                    language=a.get("LANGUAGE", ""),
                    default=a.get("DEFAULT", "").upper() == "YES",
                )
            )
        elif ln.startswith("#EXT-X-SESSION-KEY:"):
            keys.append(_parse_key(parse_attributes(ln.split(":", 1)[1]), base))
        elif ln.startswith("#"):
            continue  # tag lain / komentar
        elif pending is not None:
            res = None
            raw_res = pending.get("RESOLUTION", "")
            m = re.match(r"^(\d+)[xX](\d+)$", raw_res.strip())
            if m:
                res = (int(m.group(1)), int(m.group(2)))
            bw = _int_or_none(pending.get("AVERAGE-BANDWIDTH")) or _int_or_none(
                pending.get("BANDWIDTH")
            ) or 0
            fr = None
            if pending.get("FRAME-RATE"):
                try:
                    fr = float(pending["FRAME-RATE"])
                except ValueError:
                    fr = None
            variants.append(
                Variant(
                    uri=urljoin(base, ln),
                    bandwidth=bw,
                    average_bandwidth=_int_or_none(pending.get("AVERAGE-BANDWIDTH")),
                    resolution=res,
                    frame_rate=fr,
                    codecs=pending.get("CODECS", ""),
                    name=pending.get("NAME", ""),
                )
            )
            pending = None

    if not variants:
        raise M3U8Error("master playlist tanpa variant stream")
    return MasterPlaylist(variants=variants, renditions=renditions, session_keys=keys)


# --------------------------------------------------------------------------- media


def _parse_media(lines: list[str], base: str) -> MediaPlaylist:
    segments: list[Segment] = []
    target_duration = 0.0
    media_sequence = 0
    version: int | None = None
    endlist = False

    key: Key | None = None
    map_uri: str | None = None
    pending_duration: float | None = None
    pending_byterange: ByteRange | None = None
    range_end = 0  # offset lanjutan EXT-X-BYTERANGE

    for ln in lines[1:]:
        if ln.startswith("#EXTINF:"):
            raw = ln.split(":", 1)[1]
            dur_part = raw.split(",", 1)[0].strip()
            try:
                pending_duration = float(dur_part)
            except ValueError as e:
                raise M3U8Error(f"EXTINF durasi tidak valid: {ln!r}") from e
        elif ln.startswith("#EXT-X-BYTERANGE:"):
            raw = ln.split(":", 1)[1].strip()
            if "@" in raw:
                length_s, offset_s = raw.split("@", 1)
                pending_byterange = ByteRange(length=int(length_s), offset=int(offset_s))
            else:
                pending_byterange = ByteRange(length=int(raw), offset=None)
        elif ln.startswith("#EXT-X-KEY:"):
            key = _parse_key(parse_attributes(ln.split(":", 1)[1]), base)
        elif ln.startswith("#EXT-X-MAP:"):
            a = parse_attributes(ln.split(":", 1)[1])
            if not a.get("URI"):
                raise M3U8Error("EXT-X-MAP tanpa URI")
            map_uri = urljoin(base, a["URI"])
        elif ln.startswith("#EXT-X-TARGETDURATION:"):
            target_duration = float(ln.split(":", 1)[1])
        elif ln.startswith("#EXT-X-MEDIA-SEQUENCE:"):
            media_sequence = int(ln.split(":", 1)[1])
        elif ln.startswith("#EXT-X-VERSION:"):
            version = int(ln.split(":", 1)[1])
        elif ln == "#EXT-X-ENDLIST":
            endlist = True
        elif ln.startswith("#"):
            continue
        else:
            # baris URI = segmen
            if pending_duration is None:
                raise M3U8Error(f"URI segmen tanpa EXTINF: {ln!r}")
            br = pending_byterange
            if br is not None:
                offset = br.offset if br.offset is not None else range_end
                br = ByteRange(length=br.length, offset=offset)
                range_end = offset + br.length
            segments.append(
                Segment(
                    uri=urljoin(base, ln),
                    duration=pending_duration,
                    byterange=br,
                    key=key if key and key.method != "NONE" else None,
                    map_uri=map_uri,
                )
            )
            pending_duration = None
            pending_byterange = None

    if pending_duration is not None:
        raise M3U8Error("EXTINF terakhir tanpa URI segmen")
    return MediaPlaylist(
        segments=segments,
        target_duration=target_duration,
        media_sequence=media_sequence,
        is_live=not endlist,
        version=version,
    )


def _parse_key(attrs: dict[str, str], base: str) -> Key:
    method = attrs.get("METHOD", "").upper()
    if method not in _KNOWN_METHODS:
        raise M3U8Error(f"metode enkripsi tak dikenal: {method!r}")
    if method == "NONE":
        return Key(method="NONE")
    uri = urljoin(base, attrs["URI"]) if attrs.get("URI") else None
    iv = parse_iv(attrs["IV"]) if attrs.get("IV") else None
    return Key(method=method, uri=uri, iv=iv)


def _int_or_none(raw: str | None) -> int | None:
    if not raw:
        return None
    try:
        return int(raw)
    except ValueError:
        return None
