"""Pembungkus N_m3u8DL-RE — biner eksternal MIT (nilaoda/N_m3u8DL-RE).

Arsitektur sama dengan GHD3: unduh HLS/DASH/SmoothStreaming diserahkan ke
N_m3u8DL-RE (decrypt AES/CENC, segmen paralel, live), mux final via ffmpeg.
Kode wrapper ini clean-room; flag diambil dari `--help` biner v0.6.0-beta
(bukan tebakan). Biner dicari di: argumen eksplisit → env DC_M3U8DL →
PATH → `tools/N_m3u8DL-RE/` di sebelah paket ini.
"""

from __future__ import annotations

import asyncio
import os
import shutil
import subprocess
import sys
from dataclasses import dataclass

from core.procs import hidden
from pathlib import Path

from core.sidxfix import strip_sidx

DEFAULT_BIN_NAME = "N_m3u8DL-RE"
DEFAULT_ENV_VAR = "DC_M3U8DL"


class M3U8DLError(RuntimeError):
    """Biner tidak ditemukan / gagal dijalankan."""


@dataclass(frozen=True)
class M3U8DLResult:
    returncode: int
    stdout: str
    stderr: str

    @property
    def ok(self) -> bool:
        return self.returncode == 0


def _frozen_roots() -> list[Path]:
    """Akar pencarian biner bawaan saat dibundel (PyInstaller): folder exe + _MEIPASS.

    Saat dibundel, biner yang ikut di dalam paket HARUS menang atas salinan acak
    di PATH — kalau tidak, versi lama di mesin user membajak hasil build.
    """
    if not getattr(sys, "frozen", False):
        return []
    roots = [Path(sys.executable).resolve().parent]
    meipass = getattr(sys, "_MEIPASS", "")
    if meipass:
        roots.append(Path(meipass))
    return roots


def find_binary(
    explicit: str | os.PathLike | None = None,
    *,
    env_var: str = DEFAULT_ENV_VAR,
    extra_dirs: tuple[os.PathLike, ...] = (),
) -> Path:
    """Lokasi biner N_m3u8DL-RE. Urutan: eksplisit → env → bundled (frozen) → PATH → tools/."""
    if explicit:
        p = Path(explicit)
        if p.is_file():
            return p.resolve()
        raise M3U8DLError(f"binary tidak ditemukan: {explicit}")

    env = os.environ.get(env_var)
    if env and Path(env).is_file():
        return Path(env).resolve()

    for root in _frozen_roots():
        for cand in (
            root / "tools" / DEFAULT_BIN_NAME / f"{DEFAULT_BIN_NAME}.exe",
            root / "tools" / DEFAULT_BIN_NAME / DEFAULT_BIN_NAME,
            root / f"{DEFAULT_BIN_NAME}.exe",
            root / DEFAULT_BIN_NAME,
        ):
            if cand.is_file():
                return cand.resolve()

    for name in (f"{DEFAULT_BIN_NAME}.exe", DEFAULT_BIN_NAME):
        found = shutil.which(name)
        if found:
            return Path(found).resolve()

    here = Path(__file__).resolve().parent.parent  # <project>/core/..
    search = [
        # extra_dirs = lokasi tambahan prioritas (uji / override manual)
        *[Path(d) / f"{DEFAULT_BIN_NAME}.exe" for d in extra_dirs],
        *[Path(d) / DEFAULT_BIN_NAME for d in extra_dirs],
        here / "tools" / DEFAULT_BIN_NAME / f"{DEFAULT_BIN_NAME}.exe",
        here / "tools" / DEFAULT_BIN_NAME / DEFAULT_BIN_NAME,
        here / "tools" / f"{DEFAULT_BIN_NAME}.exe",
    ]
    for cand in search:
        if cand.is_file():
            return cand.resolve()

    raise M3U8DLError(
        f"{DEFAULT_BIN_NAME} tidak ditemukan — set env {env_var}=<path> "
        "atau taruh di tools/N_m3u8DL-RE/"
    )


def find_ffmpeg(explicit: str | os.PathLike | None = None) -> str | None:
    if explicit:
        return str(explicit)
    return _find_tool("ffmpeg", "DC_FFMPEG")


def find_ffprobe(explicit: str | os.PathLike | None = None) -> str | None:
    if explicit:
        return str(explicit)
    return _find_tool("ffprobe", "DC_FFPROBE")


def _find_tool(name: str, env_var: str) -> str | None:
    """Cari biner ffmpeg/ffprobe: env → bundled (frozen) → PATH."""
    env = os.environ.get(env_var)
    if env and Path(env).is_file():
        return env
    for root in _frozen_roots():
        for cand in (root / f"{name}.exe", root / name):
            if cand.is_file():
                return str(cand)
    return shutil.which(name)


def build_command(
    binary: str | os.PathLike,
    source: str,
    *,
    out_dir: str | os.PathLike,
    name: str | None = None,
    tmp_dir: str | os.PathLike | None = None,
    select_video: str | None = "for=best",
    select_audio: str | None = "for=all",
    drop_subtitle: bool = True,
    mux_format: str | None = "mp4",
    ffmpeg_path: str | os.PathLike | None = None,
    headers: dict[str, str] | None = None,
    threads: int = 8,
    retry_count: int = 3,
    custom_range: str | None = None,
    max_speed: str | None = None,
    live: bool = False,
    log_level: str = "INFO",
    extra: tuple[str, ...] = (),
) -> list[str]:
    """Susun argv N_m3u8DL-RE (flag = pasangan `--flag nilai`)."""
    cmd: list[str] = [
        str(binary),
        str(source),
        "--save-dir", str(out_dir),
        "--thread-count", str(threads),
        "--download-retry-count", str(retry_count),
        "--log-level", log_level,
    ]
    if name:
        cmd += ["--save-name", str(name)]
    if tmp_dir:
        cmd += ["--tmp-dir", str(tmp_dir)]
    if select_video:
        cmd += ["--select-video", select_video]
    if select_audio:
        cmd += ["--select-audio", select_audio]
    if drop_subtitle:
        cmd += ["--drop-subtitle", "for=all"]
    if mux_format:
        cmd += ["--mux-after-done", f"format={mux_format}:muxer=ffmpeg"]
        if ffmpeg_path:
            cmd += ["--ffmpeg-binary-path", str(ffmpeg_path)]
    for k, v in (headers or {}).items():
        cmd += ["--header", f"{k}: {v}"]
    if custom_range:
        cmd += ["--custom-range", str(custom_range)]
    if max_speed:
        cmd += ["--max-speed", str(max_speed)]
    if live:
        cmd += ["--live-real-time-merge"]
    cmd += [str(x) for x in extra]
    return cmd


async def run(command: list[str], *, timeout: float | None = None) -> M3U8DLResult:
    """Jalankan perintah N_m3u8DL-RE; tangkap stdout/stderr; timeout = kill."""
    try:
        proc = await asyncio.create_subprocess_exec(
            *command,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
            **hidden(),  # tanpa popup terminal
        )
    except OSError as e:
        raise M3U8DLError(f"gagal menjalankan {command[0]}: {e}") from e
    try:
        out, err = await asyncio.wait_for(proc.communicate(), timeout)
    except asyncio.TimeoutError:
        proc.kill()
        await proc.wait()
        raise M3U8DLError(f"N_m3u8DL-RE timeout setelah {timeout}s")
    return M3U8DLResult(
        returncode=proc.returncode,
        stdout=out.decode("utf-8", "replace"),
        stderr=err.decode("utf-8", "replace"),
    )


def find_output(out_dir: str | os.PathLike, name: str) -> Path | None:
    """Cari file hasil mux final (mp4/mkv/ts) bernama `name` di out_dir."""
    for ext in (".mp4", ".mkv", ".ts"):
        p = Path(out_dir) / f"{name}{ext}"
        if p.is_file():
            return p
    return None


# --------------------------------------------------------------- pasca-unduh


@dataclass(frozen=True)
class RepairResult:
    path: Path
    stripped_sidx: int  # byte kotak sidx yang dibuang
    muxed: bool         # audio terpisah digabung ke file utama


def verify_playable(path: str | os.PathLike) -> str | None:
    """Cek file terbaca oleh ffprobe/ffmpeg. None = OK, string = tail error."""
    path = Path(path)
    ffprobe = find_ffprobe()
    if ffprobe:
        proc = subprocess.run(
            [ffprobe, "-v", "error", "-show_entries", "format=duration",
             "-of", "csv=p=0", str(path)],
            capture_output=True, text=True, **hidden(),
        )
        if proc.returncode == 0:
            return None
        return (proc.stderr or proc.stdout).strip()[-400:] or f"exit {proc.returncode}"
    ffmpeg = find_ffmpeg()
    if ffmpeg:
        proc = subprocess.run(
            [ffmpeg, "-v", "error", "-i", str(path), "-f", "null", "-"],
            capture_output=True, text=True, **hidden(),
        )
        if proc.returncode == 0:
            return None
        return (proc.stderr or "").strip()[-400:] or f"exit {proc.returncode}"
    return "ffprobe/ffmpeg tidak ada di PATH — hasil tidak bisa diverifikasi"


def build_mux_command(
    ffmpeg: str | os.PathLike,
    video: str | os.PathLike,
    audios: list[Path],
    out_path: str | os.PathLike,
) -> list[str]:
    """Gabung video + N audio terpisah menjadi satu kontainer (stream copy)."""
    cmd = [str(ffmpeg), "-y", "-v", "error", "-i", str(video)]
    for a in audios:
        cmd += ["-i", str(a)]
    cmd += ["-map", "0:v:0"]
    for i in range(len(audios)):
        cmd += ["-map", f"{i + 1}:a:0"]
    cmd += ["-c", "copy"]
    if str(out_path).lower().endswith(".mp4"):
        cmd += ["-movflags", "+faststart"]
    cmd += [str(out_path)]
    return cmd


def repair_output(
    out_dir: str | os.PathLike,
    name: str,
    *,
    ffmpeg: str | os.PathLike | None = None,
    mux_format: str | None = "mp4",
) -> RepairResult:
    """Perbaiki hasil stream setelah N_m3u8DL-RE selesai:
    1) buang kotak `sidx` yang ditolak ffmpeg (mux-after-done gagal diam-diam);
    2) bila masih ada audio terpisah (name.<lang>.m4a), mux ke file utama;
    3) VERIFIKASI hasil benar-benar terbaca — klaim sukses tanpa ini = bohong.
    """
    out_dir = Path(out_dir)
    out = find_output(out_dir, name)
    if out is None:
        raise M3U8DLError(f"file hasil tidak ditemukan: {name}.mp4/.mkv/.ts di {out_dir}")

    stripped = 0
    for p in sorted(out_dir.glob(f"{name}*")):
        if p.is_file() and p.suffix.lower() in {".mp4", ".m4a", ".mov"}:
            stripped += strip_sidx(p)

    muxed = False
    if mux_format:
        audios = [
            p for p in sorted(out_dir.glob(f"{name}.*"))
            if p.is_file() and p.suffix.lower() in {".m4a", ".aac", ".mp3"} and p != out
        ]
        if audios:
            ff = str(ffmpeg or find_ffmpeg() or "")
            if not ff:
                raise M3U8DLError("ffmpeg tidak ada — audio terpisah tidak bisa digabung")
            tmp = out.with_name(f"{out.stem}.muxtmp{out.suffix}")
            proc = subprocess.run(
                build_mux_command(ff, out, audios, tmp),
                capture_output=True, text=True, **hidden(),
            )
            if proc.returncode != 0 or not tmp.exists():
                tmp.unlink(missing_ok=True)
                raise M3U8DLError(
                    f"ffmpeg mux gagal: {(proc.stderr or proc.stdout or '').strip()[-400:]}"
                )
            os.replace(tmp, out)
            muxed = True

    err = verify_playable(out)
    if err:
        raise M3U8DLError(f"hasil stream tidak terbaca ({out}): {err}")
    return RepairResult(path=out, stripped_sidx=stripped, muxed=muxed)
