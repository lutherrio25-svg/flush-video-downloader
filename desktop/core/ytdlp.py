"""Routing unduhan keluarga YouTube ke yt-dlp.

Dua kasus yang tidak bisa ditangani engine direct:
1. URL halaman (watch / embed / shorts / live / youtu.be) butuh ekstraksi
   tanda-tangan + SABR yang hanya dimiliki extractor kelas yt-dlp.
2. URL stream ``googlevideo.com/videoplayback`` yang ditangkap ekstensi terikat
   IP + masa berlaku + tanda tangan — begitu lewat masa berlaku selalu 403.
   Karena URL ini punya ``Referer`` halaman tonton, videonya bisa dipulihkan
   dari ID-nya lalu diunduh segar lewat yt-dlp.

Bila yt-dlp tidak ada, error jelas dengan petunjuk pasang — bukan unduhan
rusak berukuran kecil.
"""
from __future__ import annotations

import asyncio
import os
import re
import shutil
from collections.abc import Callable
from pathlib import Path

from core import procs

from core.jobs import JobError

_PAGE_RE = re.compile(
    r"(?:youtube\.com/(?:watch|embed|shorts|live|v/)|youtu\.be/)", re.I)
_VIDEO_ID_RE = re.compile(r"[?&]v=([\w-]{6,})")
_PCT_RE = re.compile(r"\[download\]\s+(\d+(?:\.\d+)?)%")
_OF_RE = re.compile(r"of\s+~?\s*([\d.]+)\s*([KMG]i?B)")
_AT_RE = re.compile(r"at\s+([\d.]+)\s*([KMG]i?B)/s")

_UNITS = {"B": 1, "KB": 10**3, "KIB": 2**10, "MB": 10**6, "MIB": 2**20,
          "GB": 10**9, "GIB": 2**30}

_BAD_NAME = re.compile(r'[<>:"/\\|?*&=\x00-\x1f]')


def _size(text: str, unit: str) -> int:
    return int(float(text) * _UNITS.get(unit.upper(), 1))


def is_youtube_url(url: str, headers: dict | None = None) -> bool:
    """Benar untuk URL halaman YouTube serta stream googlevideo milik YouTube."""
    u = (url or "").lower()
    if _PAGE_RE.search(u):
        return True
    if "googlevideo.com/" in u:
        ref = (headers or {}).get("Referer") or (headers or {}).get("referer") or ""
        return "youtube.com" in ref.lower() or "source=youtube" in u
    return False


def download_target(url: str, headers: dict | None = None) -> str:
    """URL yang diberikan ke yt-dlp: stream mati dipulihkan via Referer."""
    if "googlevideo.com/" in (url or "").lower():
        ref = (headers or {}).get("Referer") or (headers or {}).get("referer") or ""
        m = _VIDEO_ID_RE.search(ref)
        if m:
            return f"https://www.youtube.com/watch?v={m.group(1)}"
    return url


def find_binary() -> str | None:
    """Lokasi yt-dlp: override env > bundle > PATH."""
    for cand in (os.environ.get("FLUSH_BUNDLE_YTDLP"), "yt-dlp.exe", "yt-dlp"):
        if not cand:
            continue
        found = shutil.which(cand)
        if found:
            return found
        if os.path.isfile(cand):
            return cand
    return None


def _safe_stem(name: str | None, url: str) -> str:
    stem = Path(name or "").stem or ""
    stem = _BAD_NAME.sub("_", stem).strip(" .") or "youtube-video"
    return stem[:120]


def _scan_result(dest: Path, stem: str, before: set[Path]) -> Path:
    after = {p for p in dest.glob(stem + ".*") if p.is_file()}
    fresh = sorted(after - before, key=lambda p: p.stat().st_mtime, reverse=True)
    if fresh:
        return fresh[0]
    if after:
        return max(after, key=lambda p: p.stat().st_mtime)
    raise JobError(f"yt-dlp selesai tapi tidak ada file '{stem}.*' di {dest}")


async def run(job, on_progress: Callable[[int, int | None, float], None] | None = None) -> Path:
    """Unduh job keluarga YouTube via yt-dlp; kembalikan path file hasil."""
    binary = find_binary()
    if not binary:
        raise JobError(
            "unduhan YouTube butuh yt-dlp — pasang dulu (winget install yt-dlp) "
            "lalu ulangi unduhan")
    dest = Path(job.dest_dir)
    dest.mkdir(parents=True, exist_ok=True)
    stem = _safe_stem(job.name, job.url)
    out_tpl = str(dest / (stem + ".%(ext)s"))
    target = download_target(job.url, job.headers or {})
    argv = [binary, "--no-playlist", "--no-windows-filenames",
            "-f", "bv*+ba/b", "--merge-output-format", "mp4",
            "-o", out_tpl, target]

    before = {p for p in dest.glob(stem + ".*") if p.is_file()}
    proc = await asyncio.create_subprocess_exec(
        *argv, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.STDOUT,
        cwd=str(dest), **procs.hidden())
    total: int | None = None
    tail: list[str] = []
    assert proc.stdout is not None
    async for raw in proc.stdout:
        line = raw.decode("utf-8", "replace").strip()
        if not line:
            continue
        tail.append(line)
        del tail[:-12]
        pct_m = _PCT_RE.search(line)
        if of_m := _OF_RE.search(line):
            total = _size(of_m.group(1), of_m.group(2))
        if pct_m and on_progress:
            pct = float(pct_m.group(1)) / 100.0
            at_m = _AT_RE.search(line)
            speed = float(_size(at_m.group(1), at_m.group(2))) if at_m else 0.0
            received = int(pct * total) if total else int(pct * 1000)
            on_progress(received, total, speed)
    code = await proc.wait()
    if code != 0:
        detail = tail[-1] if tail else f"exit {code}"
        raise JobError(f"yt-dlp gagal: {detail}")
    return _scan_result(dest, stem, before)
