"""Deteksi & parsing media dari halaman web (MIT © 2026 STAR Corps Bks).

Port Python dari pustaka ekstraksi ekstensi Flush (extract.js, milik proyek
ini sendiri). Dipakai app untuk resolve URL halaman webhost → URL media asli
sebelum diserahkan ke engine unduh / N_m3u8DL-RE.

PITFALL yang dipertahankan 1:1 dari versi JS:
- URL file video KVS/x1hub punya token berputar per request — selalu parse
  dari HTML segar, jangan simpan URL lama (404).
- URL media sering TANPA ekstensi (googlevideo videoplayback, mp4-14.…/s/…)
  dan tersembunyi di halaman player bertingkat — jangan filter mentah dengan
  regex ekstensi; parse <source>/config player + telusuri embed.
- Config player hanya diterima bila benar-benar media (MEDIA_ANY/HINT/HLS/DASH)
  supaya halaman player tidak ikut terunduh jadi HTML.
- Facebook byte-range (.mp4?bytestart=..&byteend=.. di fbcdn) = fragmen
  DASH ('seg'), jangan pernah ditawarkan sebagai video utuh.
- Regex /g JS diport ke finditer (aman dari kebocoran lastIndex).
- Token X/Twitter syndication = ((id/1e15)*PI).toString(36) minus '0' dan
  titik — digit toString(36) float ala V8 diport di js_to_base36 (divalidasi
  lawan node).

Fungsi yang HANYA bisa jalan di DOM browser (parseVideoTags, <track> di
parseSubtitles) tidak ikut diport — scan di app bekerja dari HTML mentah.
"""

from __future__ import annotations

import asyncio
import json
import math
import re
from urllib.parse import urljoin, urlsplit

__all__ = [
    "MEDIA_ANY_RE", "MEDIA_HINT_RE", "unescape_json", "normalize_url",
    "kind_of", "label_from_url", "ext_of", "safe_filename",
    "parse_flashvars", "parse_source_tags", "parse_meta", "parse_direct",
    "parse_subtitles", "parse_youtube", "parse_social", "social_resolve",
    "resolve_embed", "gather", "pick_best_media", "scan_html_deep",
    "parse_hls_master", "parse_media_playlist", "segment_iv",
    "js_to_base36",
]

# ---------- regex dasar (trailing slash didukung: pola KVS get_file .../x.mp4/) ----------
HLS_RE = re.compile(r"\.m3u8(?:/|[?#]|$)", re.I)
DASH_RE = re.compile(r"\.(?:mpd|f4m|ism)(?:/|[?#]|$)", re.I)
SEG_RE = re.compile(r"\.(?:ts|m4s)(?:/|[?#]|$)", re.I)  # segmen — BUKAN file utuh
AUDIO_RE = re.compile(r"\.(mp3|m4a|aac|ogg|opus|wav|flac)(?:/|[?#]|$)", re.I)
VIDEO_RE = re.compile(r"\.(mp4|m4v|webm|mkv|mov|flv|smil)(?:/|[?#]|$)", re.I)
SUB_RE = re.compile(r"\.(vtt|srt|ass|ssa|ttml)(?:/|[?#]|$)", re.I)
# catatan: pola \\.png/\\.gif/… (backslash + bebas + png) sengaja dipertahankan
# persis seperti versi JS (bukti perilaku, termasuk keanehannya)
THUMB_RE = re.compile(
    r"\.jpe?g(?:/|[?#]|$)|\\.png(?:/|[?#]|$)|\\.gif(?:/|[?#]|$)"
    r"|\\.webp(?:/|[?#]|$)|\\.svg(?:/|[?#]|$)|\\.mp4\\.jpg|preview\.mp4\.jpg",
    re.I)
MEDIA_ANY_RE = re.compile(
    r"\.(mp4|m4v|webm|mkv|mov|flv|mp3|m4a|aac|ogg|opus|wav|flac"
    r"|m3u8|mpd|f4m|ism|smil|ts|m4s)(?:/|[?#]|$)", re.I)
ASSET_RE = re.compile(
    r"\.(js|mjs|css|json|woff2?|ttf|eot|ico|xml|txt)(?:/|[?#]|$)", re.I)
# URL media tanpa ekstensi: googlevideo, KVS get_file, TikTok /video/tos/,
# mime=/type=, format=mp4|hls|dash, path /hls|/dash, playlist.m3u8, manifest.mpd
MEDIA_HINT_RE = re.compile(
    r"/videoplayback\b|/get_file/|/video/tos/|[?&](?:mime|type)=(?:video|audio)"
    r"|[?&]format=(?:mp4|hls|m3u8|dash|mpd)\b|/manifest/(?:dash|hls)\b"
    r"|/(?:hls|dash)/|(?:playlist|master|index)\.m3u8\b|/manifest\.mpd\b",
    re.I)


def unescape_json(s) -> str:
    """Batal-escape JSON inline (\\u0026 -> &, \\/ -> /) supaya regex tidak rusak.

    Satu aturan generik \\uXXXX -> karakter asli (penting untuk Facebook yang
    menulis '%' sebagai \\u0025 dan '&' sebagai \\u0026).
    """
    out = str(s if s is not None else "")
    out = re.sub(r"\\u([0-9a-fA-F]{4})",
                 lambda m: chr(int(m.group(1), 16)), out)
    return re.sub(r"\\/", "/", out)


def normalize_url(u, base: str | None = None) -> str | None:
    """Rapikan URL: buang prefix KVS 'function/N/', absolut, buang thumbnail."""
    if not u:
        return None
    u = unescape_json(str(u).strip().strip('\'"'))
    # atribut HTML sering bawa entitas — kalau tidak didecode, CDN menolak
    if "&amp;" in u or "&#38;" in u or "&#x26;" in u:
        u = u.replace("&amp;", "&")
        u = re.sub(r"&#38;|&#x26;", "&", u, flags=re.I)
    m = re.match(r"^(?:function/\d+/)?(https?://.*)$", u, re.I | re.S)
    if m:
        u = m.group(1)
    elif u.startswith("//"):
        u = "https:" + u
    elif re.match(r"^[/?]", u) and base:
        u = urljoin(base, u)
    elif not re.match(r"^https?://", u, re.I):
        u = urljoin(base or "", u)
    if not re.match(r"^https?://", u, re.I):
        return None
    if THUMB_RE.search(u) or ASSET_RE.search(u):
        return None
    return u


def kind_of(u: str) -> str:
    """Kategori: video|audio|hls|dash|seg|sub|other — sadar mime=/videoplayback."""
    # Facebook byte-range = fragmen DASH, jangan ditawari sebagai video utuh
    if re.search(r"[?&]byte(?:start|end)=", u, re.I) and re.search(
            r"fbcdn\.net", u, re.I):
        return "seg"
    for regex, kind in ((HLS_RE, "hls"), (DASH_RE, "dash"), (SEG_RE, "seg"),
                        (AUDIO_RE, "audio"), (SUB_RE, "sub"), (VIDEO_RE, "video")):
        if regex.search(u):
            return kind
    mime = re.search(r"[?&]mime=(video|audio)", u, re.I)
    if mime:
        return mime.group(1).lower()
    if MEDIA_HINT_RE.search(u):
        return "video"
    return "other"


ITAG_LABEL = {
    160: "144p", 133: "240p", 134: "360p", 18: "360p", 59: "480p",
    135: "480p", 136: "720p", 22: "720p", 137: "1080p", 248: "1080p",
    271: "1440p", 313: "2160p",
}


def label_from_url(u: str) -> str | None:
    """Tebak label: ..._720p.mp4 -> '720p'; quality_label=hd720 / itag YouTube."""
    m = re.search(r"[_/-](\d{3,4})p(?:[_/-]|\.|$)", u, re.I)
    if m:
        return m.group(1) + "p"
    q = re.search(r"[?&](?:quality_label|quality)=(?:[a-z]{2})?(\d{3,4})", u, re.I)
    if q:
        return q.group(1) + "p"
    itag = re.search(r"[?&]itag=(\d+)", u, re.I)
    if itag and int(itag.group(1)) in ITAG_LABEL:
        return ITAG_LABEL[int(itag.group(1))]
    # dimensi ala X/Twitter: .../vid/avc1/720x1280/xxx.mp4 -> sisi terpendek
    dim = re.search(r"(?:^|[/_-])(\d{3,4})x(\d{3,4})(?:[/_-]|$)", u)
    if dim:
        return f"{min(int(dim.group(1)), int(dim.group(2)))}p"
    return None


# ---------- parser sumber halaman ----------
def parse_flashvars(html: str, base: str | None = None) -> list[dict]:
    """KVS flashvars: video_url:'function/0/https://…', video_url_text:'480p'."""
    items: dict[str, str] = {}
    # ':' ala object literal maupun '=' ala assignment keduanya muncul di KVS
    pattern = re.compile(
        r"\b(video(?:_alt)?_url(?:_\d+)?(?:_text)?)\s*[:=]\s*['\"]([^'\"]*)['\"]",
        re.I)
    s = unescape_json(html)
    for m in pattern.finditer(s):
        items[m.group(1)] = m.group(2)
    out: list[dict] = []
    for key, value in items.items():
        if key.endswith("_text"):
            continue
        url = normalize_url(value, base)
        if not url:
            continue
        label = (items.get(key + "_text") or label_from_url(url)
                 or ("preview" if re.search("preview", url, re.I) else "auto"))
        out.append({"url": url, "label": label, "kind": kind_of(url),
                    "from": "flashvars"})
    return out


def parse_source_tags(html: str, base: str | None = None) -> list[dict]:
    """<source src> + config player (file:'…') — menangkap URL TANPA ekstensi."""
    out: list[dict] = []
    seen: set[str] = set()
    s = unescape_json(html)

    def add(u: str, kind_hint: str | None) -> None:
        url = normalize_url(u, base)
        if not url or url in seen:
            return
        seen.add(url)
        kind = kind_of(url)
        if kind == "other":
            kind = kind_hint or "video"
        out.append({"url": url, "label": label_from_url(url) or "auto",
                    "kind": kind, "from": "source-tag"})

    for m in re.finditer(r"<source\b[^>]*?\bsrc\s*=\s*['\"]([^'\"]+)['\"]",
                         s, re.I):
        add(m.group(1), "video")
    for m in re.finditer(r"<video\b[^>]*?\bdata-src\s*=\s*['\"]([^'\"]+)['\"]",
                         s, re.I):
        add(m.group(1), "video")
    # config player umum — HANYA yang benar-benar media; halaman player
    # (stream.php?id=, /e/) jangan ikut, nanti terunduh jadi HTML.
    cfg = re.compile(
        r"\b(?:file|src|source|video_url|contentUrl)\s*[:=]\s*['\"]([^'\"]+)['\"]",
        re.I)
    for m in cfg.finditer(s):
        probe = unescape_json(m.group(1))
        if (MEDIA_ANY_RE.search(probe) or MEDIA_HINT_RE.search(probe)
                or HLS_RE.search(probe) or DASH_RE.search(probe)):
            add(m.group(1), None)
    return out


def parse_meta(html: str, base: str | None = None) -> list[dict]:
    """meta og:video, itemprop contentUrl, JSON-LD contentUrl."""
    out: list[dict] = []
    s = unescape_json(html)

    def add(u: str) -> None:
        url = normalize_url(u, base)
        if url:
            out.append({"url": url, "label": label_from_url(url) or "auto",
                        "kind": kind_of(url), "from": "meta"})

    og = re.compile(
        r"<meta[^>]+(?:property|name)=[\"'](?:og:video(?::url)?"
        r"|twitter:player:stream)[\"'][^>]+content=[\"']([^\"']+)[\"']", re.I)
    for m in og.finditer(s):
        add(m.group(1))
    og2 = re.compile(
        r"<meta[^>]+content=[\"']([^\"']+)[\"'][^>]+(?:property|name)=[\"']"
        r"(?:og:video(?::url)?)[\"']", re.I)
    for m in og2.finditer(s):
        add(m.group(1))
    item = re.compile(
        r"<(?:link|meta)[^>]+itemprop=[\"']contentUrl[\"'][^>]+"
        r"(?:href|content)=[\"']([^\"']+)[\"']", re.I)
    for m in item.finditer(s):
        add(m.group(1))
    json_ld = re.compile(r"\"contentUrl\"\s*:\s*\"(https?:[^\"]+)\"", re.I)
    for m in json_ld.finditer(s):
        add(m.group(1))
    return out


def parse_direct(html: str, base: str | None = None) -> list[dict]:
    """Scan mentah URL media di HTML (cadangan; sadar hint tanpa ekstensi)."""
    out: list[dict] = []
    s = unescape_json(html)
    seen: set[str] = set()
    re_media = re.compile(
        r"""https?://[^'"<>\s\\]+?\.(?:mp4|m4v|webm|mkv|mov|mp3|m4a|aac|ogg"""
        r"""|opus|m3u8|mpd)[^'"<>\s\\]*""", re.I)
    for m in re_media.finditer(s):
        url = normalize_url(m.group(0), base)
        if url and url not in seen and MEDIA_ANY_RE.search(url):
            seen.add(url)
            out.append({"url": url, "label": label_from_url(url) or
                        ("preview" if re.search("preview", url, re.I) else "auto"),
                        "kind": kind_of(url), "from": "direct"})
    # URL tanpa ekstensi dengan petunjuk kuat (videoplayback, get_file, mime=)
    re_any = re.compile(r"""https?://[^'"<>\s\\]+""", re.I)
    for m in re_any.finditer(s):
        url = normalize_url(m.group(0), base)
        if url and url not in seen and MEDIA_HINT_RE.search(url):
            seen.add(url)
            out.append({"url": url, "label": label_from_url(url) or "auto",
                        "kind": kind_of(url), "from": "direct"})
    return out


def extract_json_object(s: str, start: int) -> str | None:
    """Ekstrak objek JSON string-aware dari posisi '{'."""
    depth = 0
    in_str = False
    esc = False
    for i in range(start, len(s)):
        c = s[i]
        if in_str:
            if esc:
                esc = False
            elif c == "\\":
                esc = True
            elif c == '"':
                in_str = False
            continue
        if c == '"':
            in_str = True
        elif c == "{":
            depth += 1
        elif c == "}":
            depth -= 1
            if depth == 0:
                return s[start:i + 1]
    return None


def parse_youtube(html: str, base: str | None = None) -> list[dict]:
    """ytInitialPlayerResponse -> formats + adaptiveFormats + manifest.

    Item signatureCipher dilewati (butuh decipher player).
    """
    out: list[dict] = []
    s = unescape_json(html)
    m = re.search(r"ytInitialPlayerResponse\s*=\s*\{", s)
    if not m:
        return out
    json_text = extract_json_object(s, m.end() - 1)
    if not json_text:
        return out
    try:
        data = json.loads(json_text)
    except ValueError:
        return out
    sd = (data or {}).get("streamingData") or {}

    def add(u: str, label: str | None, kind: str | None) -> None:
        url = normalize_url(u, base)
        if url:
            out.append({"url": url,
                        "label": label or label_from_url(url) or "auto",
                        "kind": kind or kind_of(url), "from": "youtube"})

    for f in list(sd.get("formats") or []) + list(sd.get("adaptiveFormats") or []):
        if f and f.get("url"):
            kind = ("audio" if re.match(r"^audio/", f.get("mimeType") or "", re.I)
                    else "video")
            add(f["url"], f.get("qualityLabel"), kind)
    if sd.get("hlsManifestUrl"):
        add(sd["hlsManifestUrl"], "auto", "hls")
    if sd.get("dashManifestUrl"):
        add(sd["dashManifestUrl"], "auto", "dash")
    return out


# ---------- social ----------
SOCIAL_KEY_RE = re.compile(
    r"\"(playAddrH265|playAddr|downloadAddr|video_url|playback_url|playbackUrl"
    r"|browser_native_hd_url|browser_native_sd_url|playable_url_quality_hd"
    r"|playable_url)\"\s*:\s*\"([^\"]+)\"")   # sengaja case-sensitive (seperti JS)
SOCIAL_KEY_LABEL = {
    "playAddrH265": "h265", "playAddr": "hd", "downloadAddr": "wm",
    "browser_native_hd_url": "hd", "browser_native_sd_url": "sd",
    "playable_url_quality_hd": "hd", "playable_url": "sd",
}
SOCIAL_CDN_RE = re.compile(
    r"(?:video\.twimg\.com|twimg\.com|fbcdn\.net|cdninstagram\.com|tiktokcdn"
    r"|\.tiktokv\.com|tiktok\.com/video/tos|dmcdn\.net|dailymotion\.com)", re.I)


def object_ranges(s: str) -> list[tuple[int, int]]:
    """Rentang semua objek/array JSON (sadar-string) — dipakai meta_at."""
    stack: list[int] = []
    ranges: list[tuple[int, int]] = []
    in_str = False
    i = 0
    while i < len(s):
        ch = s[i]
        if in_str:
            if ch == "\\":
                i += 1
            elif ch == '"':
                in_str = False
        elif ch == '"':
            in_str = True
        elif ch in "{[":
            stack.append(i)
        elif ch in "}]":
            st = stack.pop() if stack else None
            if st is not None:
                ranges.append((st, i))
        i += 1
    return ranges


def meta_at(s: str, pos: int, ranges: list[tuple[int, int]]) -> dict:
    """Identitas video (videoId, poster, judul) di objek pembungkus posisi pos."""
    enc = sorted((r for r in ranges if r[0] < pos < r[1]),
                 key=lambda r: (r[1] - r[0]))
    meta: dict = {}
    for a, b in enc:
        win = s[a:b + 1]
        off = a

        def nearest(pattern: str, flags: int = 0):
            best = None
            best_d = math.inf
            for m in re.finditer(pattern, win, flags):
                d = abs((off + m.start()) - pos)
                if d < best_d:
                    best_d = d
                    best = m
            return best

        if "videoId" not in meta:
            per = nearest(r"\"permalink_url\"\s*:\s*\"([^\"]+)\"")
            if per:
                idm = re.search(
                    r"(?:reel|videos?)/(\d{6,25})|story_fbid=(\d{6,25})"
                    r"|/(?:p|reel|reels|tv)/([A-Za-z0-9_-]{5,24})"
                    r"|/(?:status|statuses)/(\d{6,25})", per.group(1))
                if idm:
                    meta["videoId"] = next(
                        (g for g in idm.groups() if g), None)
            if not meta.get("videoId"):
                idm = (nearest(r"\"(?:video_id|fetch_story_id|broadcast_id)\""
                               r"\s*:\s*\"?(\d{6,25})\"?")
                       or nearest(r"\"id\"\s*:\s*\"?(\d{6,25})\"?"))
                if idm:
                    meta["videoId"] = idm.group(1)
        if "poster" not in meta:
            th = (nearest(r"\"(?:preferred_thumbnail|thumbnailImage|image|poster)"
                          r"\"\s*:\s*\{[^{}]{0,400}?\"(?:uri|url)\"\s*:\s*\""
                          r"(https?:[^\"]+?\.(?:jpe?g|png|webp)[^\"]*)\"", re.I)
                  or nearest(r"\"(?:uri|url)\"\s*:\s*\"(https?://[^\"]*scontent"
                             r"[^\"]*?\.(?:jpe?g|png|webp)[^\"]*)\"", re.I))
            if th:
                meta["poster"] = th.group(1)
        if "title" not in meta:
            nm = nearest(r"\"video_owner\"\s*:\s*\{[^{}]{0,300}?\"name\""
                         r"\s*:\s*\"([^\"]{2,80})\"")
            if nm:
                meta["title"] = nm.group(1)
        if meta.get("videoId") and meta.get("poster") and meta.get("title"):
            break
    return meta


def parse_social(html: str, base: str | None = None) -> list[dict]:
    """JSON inline social (X/TikTok/IG/FB/Threads/Dailymotion) → URL media."""
    out: list[dict] = []
    seen: set[str] = set()
    s = unescape_json(html)
    ranges = object_ranges(s)

    def add(u: str, label: str | None, pos: int | None) -> None:
        url = normalize_url(u, base)
        if not url or url in seen:
            return
        if not (MEDIA_ANY_RE.search(url) or MEDIA_HINT_RE.search(url)):
            return
        seen.add(url)
        meta = {} if pos is None else meta_at(s, pos, ranges)
        item = {"url": url, "label": label or label_from_url(url) or "auto",
                "kind": kind_of(url), "from": "social"}
        item.update(meta)
        out.append(item)

    for m in SOCIAL_KEY_RE.finditer(s):
        add(m.group(2), SOCIAL_KEY_LABEL.get(m.group(1)), m.start())
    var_re = re.compile(
        r"\"content_type\"\s*:\s*\"(?:video|application)[^\"]*\"\s*,"
        r"\s*\"url\"\s*:\s*\"([^\"]+)\"")
    for m in var_re.finditer(s):
        add(m.group(1), None, m.start())
    for m in re.finditer(r"""https?://[^'"<>\s\\]+""", s, re.I):
        if not SOCIAL_CDN_RE.search(m.group(0)):
            continue
        add(m.group(0), None, m.start())
    # progresif HD (bersuara) dulu, SD, baru sisanya — default tidak jatuh kecil
    prio = lambda it: 0 if it["label"] == "hd" else (  # noqa: E731
        1 if it["label"] == "sd" else 2)
    out.sort(key=prio)
    return out


_CHARS36 = "0123456789abcdefghijklmnopqrstuvwxyz"
_DIGIT36 = {c: i for i, c in enumerate(_CHARS36)}


def js_to_base36(x: float) -> str:
    """Number.prototype.toString(36) ala V8 (DoubleToRadixStringView).

    Divalidasi lawan node.js (fuzz + token nyata id/1e15*PI) — 0 mismatch.
    """
    if x != x:
        return "NaN"
    if x == math.inf:
        return "Infinity"
    if x == -math.inf:
        return "-Infinity"
    if x == 0:
        return "0"
    negative = x < 0
    value = -x if negative else x
    integer = float(math.floor(value))
    fraction = value - integer
    delta = 0.5 * math.ulp(value)          # >= NextDouble(0) = 5e-324
    if delta < 5e-324:
        delta = 5e-324
    frac: list[str] = []
    if fraction >= delta:
        while True:
            fraction *= 36.0
            delta *= 36.0
            digit = int(fraction)
            frac.append(_CHARS36[digit])
            fraction -= digit
            if fraction > 0.5 or (fraction == 0.5 and (digit & 1)):
                if fraction + delta > 1:
                    # carry-over ala V8: naikkan digit terakhir; 'z' dibuang,
                    # carry ke kiri; sampai titik → pecahan dibuang, integer+1
                    while True:
                        if not frac:
                            integer += 1
                            break
                        c = frac[-1]
                        d = _DIGIT36[c]
                        if d + 1 < 36:
                            frac[-1] = _CHARS36[d + 1]
                            break
                        frac.pop()
                    break
            if not (fraction >= delta):
                break
    int_chars: list[str] = []
    while (integer / 36.0) >= 2.0 ** 53:    # loop float ala V8 (lossy, 1:1)
        integer = integer / 36.0
        int_chars.append("0")
    while True:
        remainder = math.fmod(integer, 36.0)
        int_chars.append(_CHARS36[int(remainder)])
        integer = (integer - remainder) / 36.0
        if not (integer > 0):
            break
    out = "".join(reversed(int_chars))
    if frac:
        out += "." + "".join(frac)
    return ("-" if negative else "") + out


def social_resolve(url: str) -> list[str]:
    """Endpoint JSON tambahan halaman social (X syndication, IG/TikTok embed…)."""
    out: list[str] = []
    try:
        u = urlsplit(url)
        host = re.sub(r"^www\.", "", u.netloc)
        path = u.path
        m = None
        if host in ("x.com", "twitter.com"):
            m = re.search(r"/status/(\d+)", path)
            if m:
                id_ = m.group(1)
                token = re.sub(r"(0+|\.)", "",
                               js_to_base36((int(id_) / 1e15) * math.pi))
                out.append("https://cdn.syndication.twimg.com/tweet-result?id="
                           + id_ + "&token=" + token)
        elif host == "tiktok.com":
            m = re.search(r"/video/(\d+)", path)
            if m:
                out.append("https://www.tiktok.com/embed/v2/" + m.group(1))
        elif host == "instagram.com":
            m = re.search(r"/(?:p|reel|reels|tv)/([A-Za-z0-9_-]+)", path)
            if m:
                out.append("https://www.instagram.com/p/" + m.group(1)
                           + "/embed/captioned/")
        elif host == "dailymotion.com":
            m = (re.search(r"/video/([A-Za-z0-9]+)", path)
                 or re.search(r"/embed/video/([A-Za-z0-9]+)", path))
            if m:
                out.append("https://www.dailymotion.com/player/metadata/video/"
                           + m.group(1))
        elif host == "dai.ly":
            m = re.search(r"^/([A-Za-z0-9]+)", path)
            if m:
                out.append("https://www.dailymotion.com/player/metadata/video/"
                           + m.group(1))
    except ValueError:
        pass
    return out


def resolve_embed(html: str, base: str | None = None) -> list[str]:
    """Kandidat halaman player untuk ditelusuri: iframe, var SRC, URL player."""
    out: list[str] = []
    seen: set[str] = set()
    s = unescape_json(html)
    base_host = None
    try:
        base_host = urlsplit(base or "").netloc
    except ValueError:
        base_host = None

    def push(u: str, cross_host_ok: bool) -> None:
        try:
            abs_url = urljoin(base or "", u)
            parts = urlsplit(abs_url)
            if parts.scheme not in ("http", "https"):
                return
            if not cross_host_ok and base_host and parts.netloc != base_host:
                return
        except ValueError:
            return
        if abs_url in seen:
            return
        if (MEDIA_ANY_RE.search(abs_url) or THUMB_RE.search(abs_url)
                or ASSET_RE.search(abs_url)):
            return
        seen.add(abs_url)
        out.append(abs_url)

    for m in re.finditer(r"<iframe\b[^>]*?\bsrc\s*=\s*['\"]([^'\"]+)['\"]",
                         s, re.I):
        push(m.group(1), True)
    for m in re.finditer(
            r"\b(?:SRC|src|file|embedUrl|playerUrl)\s*=\s*['\"]([^'\"]+)['\"]",
            s, re.I):
        push(m.group(1), False)
    for m in re.finditer(r"""https?://[^'"<>\s\\]+""", s, re.I):
        u = m.group(0)
        if not re.search(
                r"(?:/(?:e|d|embed|play|player|stream|video)\b"
                r"|(?:stream|player|embed)\.(?:php|html?)\b"
                r"|[?&](?:id|vid|v|video_id)=)", u, re.I):
            continue
        push(u, False)
    return out


def parse_subtitles(html: str, base: str | None = None) -> list[dict]:
    """URL .vtt/.srt/… di HTML (versi DOM <track> hanya ada di ekstensi)."""
    out: list[dict] = []
    seen: set[str] = set()
    s = unescape_json(html or "")

    def add(u: str, label: str) -> None:
        url = normalize_url(u, base)
        if url and url not in seen:
            seen.add(url)
            out.append({"url": url, "label": label or "subtitle",
                        "kind": "sub", "from": "track"})

    if s:
        for m in re.finditer(
                r"""https?://[^'"<>\s\\]+?\.(?:vtt|srt|ass|ssa|ttml)"""
                r"""[^'"<>\s\\]*""", s, re.I):
            url = normalize_url(m.group(0), base)
            if url and SUB_RE.search(url):
                add(url, "subtitle")
    return out


FROM_RANK = {"flashvars": 0, "source-tag": 1, "youtube": 2, "social": 2,
             "video-tag": 3, "meta": 4, "network": 5, "pagehook": 5,
             "direct": 6}
KIND_RANK = {"video": 0, "audio": 1, "hls": 2, "dash": 3, "sub": 4,
             "seg": 5, "other": 6}


def gather(html: str, base: str | None = None,
           extra: list[dict] | None = None) -> list[dict]:
    """Kumpulkan semua parser, dedupe per URL, urut prioritas jenis + HD."""
    pools = [
        parse_flashvars(html or "", base),
        parse_source_tags(html or "", base),
        parse_youtube(html or "", base),
        parse_social(html or "", base),
        parse_meta(html or "", base),
        parse_direct(html or "", base),
    ]
    if isinstance(extra, list):
        pools.append(extra)
    by_url: dict[str, dict] = {}
    for pool in pools:
        for src in pool:
            prev = by_url.get(src["url"])
            if prev is None:
                by_url[src["url"]] = src
            elif (FROM_RANK.get(src["from"], 9)
                  < FROM_RANK.get(prev["from"], 9)):
                by_url[src["url"]] = src
    arr = list(by_url.values())
    lprio = lambda it: (  # noqa: E731
        0 if it["label"] == "hd" else (1 if it["label"] == "sd" else 2))
    arr.sort(key=lambda it: (KIND_RANK.get(it["kind"], 7), lprio(it)))
    return arr


def pick_best_media(items: list[dict] | None) -> dict | None:
    """Kandidat terbaik dari hasil scan (auto-resolve unduhan)."""
    usable = [s for s in (items or [])
              if s.get("kind") != "sub"
              and s.get("label") != "preview"
              and not re.search("preview", s.get("url") or "", re.I)]

    def score(s: dict) -> float:
        x = {"video": 300, "hls": 200, "dash": 150, "audio": 100,
             "seg": 5, "other": 0}.get(s.get("kind") or "", 0)
        q = re.search(r"(\d{3,4})p", s.get("label") or "")
        if q:
            x += min(int(q.group(1)), 2160) / 10
        return x

    usable.sort(key=score, reverse=True)
    return usable[0] if usable else None


# ---------- deep scan ----------
def _hdr(resp, name: str) -> str:
    """Ambil header case-insensitive dari response fetch apa pun."""
    headers = getattr(resp, "headers", None) or {}
    if hasattr(headers, "items"):
        for k, v in headers.items():
            if str(k).lower() == name:
                return str(v)
    return ""


async def scan_html_deep(fetch_impl, start_url: str,
                         opts: dict | None = None) -> list[dict]:
    """Telusuri rantai halaman player (embed) sampai ketemu media nyata.

    fetch_impl di-inject: async fetch_impl(url, opts) -> response dengan
    .status, .headers, .url dan await .text(). Opsi: maxFetch (8),
    timeoutMs (6000), seedHtml, headers (diteruskan ke tiap fetch).
    Hasil digabung dari semua halaman: [{url,label,kind,from}].
    """
    o = opts or {}
    max_fetch = o["maxFetch"] if o.get("maxFetch") is not None else 8
    timeout_ms = o["timeoutMs"] if o.get("timeoutMs") is not None else 6000
    seed_html = o.get("seedHtml")
    page_headers = o.get("headers") or {}

    queue = [start_url]
    seen: set[str] = set()
    by_url: dict[str, dict] = {}
    fetches = 0
    while queue and fetches < max_fetch:
        url = queue.pop(0)
        if url in seen:
            continue
        seen.add(url)
        html = None
        page_url = url
        if seed_html is not None and url == start_url:
            html = str(seed_html)
        else:
            fetches += 1
            try:
                r = await asyncio.wait_for(
                    fetch_impl(url, {"credentials": "include",
                                     "headers": dict(page_headers)}),
                    timeout_ms / 1000.0)
            except Exception:  # noqa: BLE001 — jaringan/timeout: lewati
                continue
            ct = _hdr(r, "content-type").lower()
            # respons media langsung (mis. redirect ke file) -> catat & beres
            if ct.startswith(("video/", "audio/")) or "mpegurl" in ct \
                    or "dash+xml" in ct:
                if re.search(r"mpegurl|\.m3u8", ct + url, re.I):
                    kind = "hls"
                elif re.search(r"dash\+xml|\.mpd", ct + url, re.I):
                    kind = "dash"
                elif ct.startswith("audio/"):
                    kind = "audio"
                else:
                    kind = "video"
                by_url.setdefault(url, {
                    "url": url, "label": label_from_url(url) or "auto",
                    "kind": kind, "from": "deep"})
                continue
            if ct and not re.match(
                    r"^(text/|application/(json|xhtml\+xml|xml|javascript))",
                    ct):
                continue  # body non-teks -> jangan dibaca
            try:
                html = await r.text()
            except Exception:  # noqa: BLE001
                continue
            if len(html) > 1500000:
                html = html[:1500000]
            page_url = getattr(r, "url", None) or url
        for it in gather(html, page_url):
            entry = dict(it)
            entry["from"] = it["from"] + "+deep"
            by_url.setdefault(it["url"], entry)
        for emb in resolve_embed(html, page_url):
            if emb not in seen and len(queue) < max_fetch * 2:
                queue.append(emb)
        # endpoint JSON social — untuk halaman SPA tanpa media di HTML awal
        for api in social_resolve(page_url):
            if api not in seen and len(queue) < max_fetch * 2:
                queue.append(api)
    return list(by_url.values())


# ---------- HLS ----------
def parse_hls_master(text: str, base: str | None = None) -> list[dict]:
    """Master playlist (#EXT-X-STREAM-INF) -> variant [{url,bandwidth,resolution,label}]."""
    out: list[dict] = []
    pending: dict | None = None
    for raw in (text or "").splitlines():
        line = raw.strip()
        if not line:
            continue
        if line.startswith("#EXT-X-STREAM-INF:"):
            attrs = line[len("#EXT-X-STREAM-INF:"):]
            bw = re.search(r"BANDWIDTH=(\d+)", attrs, re.I)
            res = re.search(r"RESOLUTION=(\d+x\d+)", attrs, re.I)
            pending = {
                "bandwidth": int(bw.group(1)) if bw else 0,
                "resolution": res.group(1) if res else "",
                "label": (res.group(1).split("x")[1] + "p") if res else "",
            }
        elif not line.startswith("#") and pending is not None:
            url = normalize_url(line, base)
            if url:
                out.append({"url": url, **pending,
                            "label": (pending["label"] or label_from_url(url)
                                      or "auto"),
                            "kind": "hls"})
            pending = None
    out.sort(key=lambda v: v["bandwidth"], reverse=True)  # tertinggi dulu
    return out


def parse_media_playlist(text: str, base: str | None = None) -> dict:
    """Media playlist -> segments + info enkripsi + init segment fMP4."""
    segments: list[str] = []
    media_sequence = 0
    target_duration = 0
    key: dict | None = None
    is_endlist = False
    seq_seen = False
    init_map: str | None = None
    for raw in (text or "").splitlines():
        line = raw.strip()
        if not line:
            continue
        if line.startswith("#EXT-X-MEDIA-SEQUENCE:"):
            try:
                media_sequence = int(line.split(":", 1)[1])
            except ValueError:
                media_sequence = 0
            seq_seen = True
        elif line.startswith("#EXT-X-TARGETDURATION:"):
            try:
                target_duration = int(line.split(":", 1)[1])
            except ValueError:
                target_duration = 0
        elif line.startswith("#EXT-X-MAP:"):
            # fMP4: init segment (moov) wajib didahulukan sebelum .m4s
            uri = re.search(r'URI="([^"]+)"', line, re.I)
            if uri:
                init_map = normalize_url(uri.group(1), base)
        elif line.startswith("#EXT-X-KEY:"):
            uri = re.search(r'URI="([^"]+)"', line, re.I)
            iv_hex = re.search(r"IV=0x([0-9a-fA-F]+)", line)
            method = re.search(r"METHOD=([A-Z0-9-]+)", line, re.I)
            key = {
                "method": method.group(1) if method else "NONE",
                "url": normalize_url(uri.group(1), base) if uri else None,
                "ivHex": iv_hex.group(1) if iv_hex else None,
            }
        elif line.startswith("#EXT-X-ENDLIST"):
            is_endlist = True
        elif not line.startswith("#"):
            url = normalize_url(line, base)
            if url:
                segments.append(url)
    return {
        "segments": segments,
        "mediaSequence": media_sequence if seq_seen else 0,
        "targetDuration": target_duration,
        "key": key if (key and key.get("method") == "AES-128") else None,
        "isEndlist": is_endlist,
        "initMap": init_map,
        "isFmp4": bool(init_map),
    }


def segment_iv(key_info: dict | None, media_sequence: int, i: int) -> bytes:
    """IV segmen ke-i: IV eksplisit, atau big-endian (mediaSequence + i) 16 byte."""
    if key_info and key_info.get("ivHex"):
        hexs = key_info["ivHex"].rjust(32, "0")[:32]
        return bytes.fromhex(hexs)
    seq = (media_sequence + i) & 0xFFFFFFFF
    return b"\x00" * 12 + seq.to_bytes(4, "big")


# ---------- util ----------
def safe_filename(title: str | None, label: str | None = None,
                  ext: str | None = None) -> str:
    """Nama file aman Windows dari pola '[title] [label].ext'."""
    t = re.sub(r'[<>:"/\\|?*\x00-\x1f]', " ", str(title or "video"))
    t = re.sub(r"\s+", " ", t).strip()
    t = re.sub(r"[. ]+$", "", t)
    if not t:
        t = "video"
    if len(t) > 140:
        t = t[:140].strip()
    q = f" [{label}]" if (label and label != "auto") else ""
    return f"{t}{q}.{ext or 'mp4'}"


def ext_of(u: str | None) -> str:
    """Ekstensi dari URL (trailing slash aman). Fallback: mime query -> mp4."""
    m = re.search(
        r"\.(mp4|m4v|webm|mkv|mov|avi|flv|ts|mp3|m4a|aac|ogg|oga|opus|wav"
        r"|flac|m3u8|mpd|vtt)(?:[/?#]|$)", str(u or ""), re.I)
    if m:
        return m.group(1).lower()
    if re.search(r"[?&]mime=audio", str(u or ""), re.I):
        return "m4a"
    return "mp4"
