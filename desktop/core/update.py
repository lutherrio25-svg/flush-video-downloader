"""Cek update dari repo GitHub — pemberitahuan saat repo punya versi lebih baru.

Sumber dicek berurutan (gagal = lanjut sumber berikutnya):
1. Release terbaru GitHub  (`/releases/latest`, API)  — kanal utama, kaya (notes + aset).
2. Feed rilis Atom         (`/releases.atom`)        — tahan kuota API (tanpa api.github.com).
3. Tag terbaru             (`/tags`, API)            — fallback, juga tag `app-vX.Y.Z`.
4. `core/version.py` branch master (raw)             — terpicu begitu repo di-push.

Tag tanpa prefix `app-` (mis. tag ekstensi `v2.5.12`) DIABAIKAN — channel app
terpisah dari channel ekstensi dalam satu repo.

Setiap update membawa (kalau ada) ``installer_url`` + ``sha256`` dari aset rilis
``flush-*-setup.exe`` supaya app bisa update otomatis tanpa install ulang manual.
Sumber tag/raw di-enrich dari daftar rilis GitHub (satu panggilan tambahan).

Semua sumber gagal dijangkau → ``CheckResult.error`` terisi (CLI/GUI memutuskan
mau menampilkan atau diam). Tidak ada yang lebih baru → update=None, error=None.
Notifikasi HANYA saat ada update sungguhan — selain itu sumber senyap.

Override untuk tes/smoke: env ``FLUSH_UPDATE_URL`` (atau arg ``override_url``) —
URL apa pun yang mengembalikan JSON ``{"version": "...", "url": "...",
"installer_url": "...", "sha256": "...", "notes": "..."}`` atau teks versi polos.
"""

from __future__ import annotations

import json
import os
import re
import urllib.request
from dataclasses import dataclass

DEFAULT_REPO = "lutherrio25-svg/flush-video-downloader"
USER_AGENT = "flush-video-downloader-update-check"

_RELEASES_URL = "https://api.github.com/repos/{repo}/releases/latest"
_ATOM_URL = "https://github.com/{repo}/releases.atom"
_TAGS_URL = "https://api.github.com/repos/{repo}/tags?per_page=1"
_RAW_VERSION_URL = "https://raw.githubusercontent.com/{repo}/master/desktop/core/version.py"  # path mono-repo (dulu downloader-core/)
_RELEASES_LIST_URL = "https://api.github.com/repos/{repo}/releases"

_ASSET_RE = re.compile(r"^flush-.*-setup\.exe$", re.IGNORECASE)


@dataclass(frozen=True)
class UpdateInfo:
    """Versi lebih baru yang ditemukan."""

    version: str  # tanpa awalan "v"
    url: str  # halaman rilis / unduh
    source: str  # "release" | "tag" | "raw" | "override"
    notes: str = ""  # changelog dari body rilis (bisa kosong)
    installer_url: str = ""  # URL aset flush-*-setup.exe (untuk update otomatis)
    sha256: str = ""  # hash aset dari digest GitHub (opsional)


@dataclass(frozen=True)
class CheckResult:
    """Hasil satu kali cek update."""

    update: UpdateInfo | None = None  # ada versi lebih baru
    latest: str | None = None  # versi terbaru yang terlihat (untuk pesan)
    error: str | None = None  # None = sumber terjangkau (sekadar belum ada update)


def parse_version(text: str) -> tuple[int, ...]:
    """'v0.4.0' / '0.4.0-beta.1' → (0, 4, 0) — token versi awal saja, suffix dibuang."""
    m = re.search(r"(\d+(?:\.\d+)*)", text)
    return tuple(int(p) for p in m.group(1).split(".")) if m else ()


def is_newer(candidate: str, current: str) -> bool:
    """True bila kandidat > versi berjalan (perbandingan numerik, pad nol)."""
    a, b = parse_version(candidate), parse_version(current)
    width = max(len(a), len(b), 1)
    a = a + (0,) * (width - len(a))
    b = b + (0,) * (width - len(b))
    return a > b


def _fetch(url: str, timeout: float) -> str:
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(req, timeout=timeout) as resp:  # noqa: S310 (URL kanonik)
        return resp.read().decode("utf-8", "replace")


def _app_tag(name: str) -> str | None:
    """'app-v0.4.0' → '0.4.0'; tag non-app (mis. ekstensi 'v2.5.12') → None."""
    m = re.match(r"^app[-_]?v?(\d+(?:\.\d+)*)", name.strip(), re.IGNORECASE)
    return m.group(1) if m else None


def _asset_from_release(data: dict) -> tuple[str, str]:
    """(url_installer, sha256) dari daftar aset rilis — kosong bila tak ada."""
    for asset in data.get("assets") or []:
        name = str(asset.get("name") or "")
        if _ASSET_RE.match(name):
            digest = str(asset.get("digest") or "")
            sha = digest.split(":", 1)[1] if digest.startswith("sha256:") else ""
            return str(asset.get("browser_download_url") or ""), sha
    return "", ""


def _parse_release(text: str) -> tuple[str | None, str, str, str, str]:
    data = json.loads(text)
    version = _app_tag(str(data.get("tag_name") or ""))
    installer, sha = _asset_from_release(data) if version else ("", "")
    return (version, str(data.get("html_url") or ""),
            str(data.get("body") or "")[:800], installer, sha)


def _parse_tags(text: str, repo: str) -> tuple[str | None, str, str, str, str]:
    data = json.loads(text)
    if not isinstance(data, list):
        return None, "", "", "", ""
    for item in data:  # cari tag app pertama dari daftar terbaru
        name = str(item.get("name") or "")
        version = _app_tag(name)
        if version:
            return version, f"https://github.com/{repo}/releases/tag/{name}", "", "", ""
    return None, "", "", "", ""


_ATOM_ENTRY_RE = re.compile(r"<entry>(.*?)</entry>", re.S)
_ATOM_TITLE_RE = re.compile(r"<title>(.*?)</title>", re.S)
_ATOM_LINK_RE = re.compile(r'href="(https://github\.com/[^"]+/releases/tag/[^"]+)"')


def _parse_atom(text: str, repo: str) -> tuple[str | None, str, str, str, str]:
    """Feed rilis Atom GitHub (entri terbaru di atas) — ambil tag `app-v*` pertama.

    Sengaja memakai feed ini: disajikan github.com, TIDAK kena kuota
    api.github.com (60/jam tanpa token) — jadi tetap hidup saat API 403.
    """
    for entry in _ATOM_ENTRY_RE.findall(text):
        m = _ATOM_TITLE_RE.search(entry)
        version = _app_tag(m.group(1)) if m else None
        if version:
            link = _ATOM_LINK_RE.search(entry)
            return version, (link.group(1) if link else ""), "", "", ""
    return None, "", "", "", ""


def _parse_raw(text: str) -> tuple[str | None, str, str, str, str]:
    m = re.search(r"__version__\s*=\s*[\"']([^\"']+)[\"']", text)
    return (m.group(1) if m else None), "", "", "", ""


def _parse_override(text: str) -> tuple[str | None, str, str, str, str]:
    try:
        data = json.loads(text)
    except ValueError:
        return (text.strip().lstrip("v") or None), "", "", "", ""
    version = str(data.get("version") or data.get("tag_name") or "")
    return (version.lstrip("v") or None), \
        str(data.get("url") or data.get("html_url") or ""), \
        str(data.get("notes") or ""), \
        str(data.get("installer_url") or ""), \
        str(data.get("sha256") or "")


def _asset_for(version: str, repo: str, fetch, timeout: float) -> tuple[str, str]:
    """Enrich: cari aset installer pada rilis app-v{version} (untuk tag/raw)."""
    try:
        text = fetch(_RELEASES_LIST_URL.format(repo=repo), timeout)
        data = json.loads(text)
    except Exception:
        return "", ""
    for rel in data if isinstance(data, list) else []:
        if _app_tag(str(rel.get("tag_name") or "")) == version:
            return _asset_from_release(rel)
    return "", ""


def check_for_update(
    current: str,
    *,
    repo: str = DEFAULT_REPO,
    override_url: str | None = None,
    timeout: float = 5.0,
    fetch=None,
) -> CheckResult:
    """Cek rilis/tag/master terhadap versi berjalan. Semua gagal = ``error``."""
    fetch = fetch or _fetch
    url_override = override_url if override_url is not None else os.environ.get("FLUSH_UPDATE_URL") or ""

    if url_override:
        sources = [("override", url_override, _parse_override)]
    else:
        sources = [
            ("release", _RELEASES_URL.format(repo=repo), _parse_release),
            ("atom", _ATOM_URL.format(repo=repo), lambda t: _parse_atom(t, repo)),
            ("tag", _TAGS_URL.format(repo=repo), lambda t: _parse_tags(t, repo)),
            ("raw", _RAW_VERSION_URL.format(repo=repo), _parse_raw),
        ]

    errors: list[str] = []
    seen: list[str] = []
    for source, url, parse in sources:
        try:
            text = fetch(url, timeout)
        except Exception as exc:  # jaringan/HTTP — lanjut sumber berikutnya
            errors.append(f"{source}: {exc}")
            continue
        try:
            version, link, notes, installer, sha = parse(text)
        except Exception as exc:
            errors.append(f"{source}: format tak dikenal ({exc})")
            continue
        if not version:
            continue
        version = version.lstrip("vV")
        seen.append(version)
        if is_newer(version, current):
            if not link:
                link = f"https://github.com/{repo}/releases"
            if source != "release" and not installer:
                installer, sha = _asset_for(version, repo, fetch, timeout)
            return CheckResult(update=UpdateInfo(
                version=version, url=link, source=source, notes=notes,
                installer_url=installer, sha256=sha))

    if seen:
        return CheckResult(latest=max(seen, key=parse_version))
    return CheckResult(error="; ".join(errors) or "tidak ada sumber yang terbaca")
