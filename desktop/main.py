#!/usr/bin/env python3
"""dc — downloader-core CLI (setara `ghd` di app acuan).

Pemakaian:
    python main.py <url> [-o DIR] [-n NAME] [-w N] [-H "K: V"] [--force]
    python main.py <url> --probe          # lihat info file dulu

Gagal di tengah -> progres + record `.dcr` disimpan; jalankan perintah yang
sama lagi untuk melanjutkan (resume otomatis).
"""

from __future__ import annotations

import argparse
import asyncio
import os
import re
import sys
import time
from pathlib import Path

from core.client import ClientConfig, WreqTransport, build_client
from core.engine import EngineConfig, EngineError, download
from core.m3u8 import MasterPlaylist, M3U8Error, MediaPlaylist, parse_m3u8
from core.m3u8dl import M3U8DLError
from core import m3u8dl, ytdlp
from core.probe import ProbeError, probe
from core.resume import record_path_for
from core.version import __version__

EXIT_OK = 0
EXIT_DOWNLOAD_FAILED = 1
EXIT_USAGE = 2
EXIT_FILE_EXISTS = 3
EXIT_INTERRUPTED = 130


def format_bytes(n: float) -> str:
    n = float(n)
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if n < 1024 or unit == "TB":
            return f"{int(n)} B" if unit == "B" else f"{n:.1f} {unit}"
        n /= 1024
    return f"{n:.1f} TB"


def format_speed(bps: float) -> str:
    return f"{format_bytes(bps)}/s"


def format_duration(seconds: float) -> str:
    seconds = max(int(seconds), 0)
    m, s = divmod(seconds, 60)
    h, m = divmod(m, 60)
    if h:
        return f"{h}j {m}m {s}d"
    if m:
        return f"{m}m {s}d"
    return f"{s}d"


def parse_headers(items: list[str]) -> dict[str, str]:
    out: dict[str, str] = {}
    for raw in items or []:
        if ":" not in raw:
            raise ValueError(f"header salah format (harus 'K: V'): {raw!r}")
        k, v = raw.split(":", 1)
        k, v = k.strip(), v.strip()
        if not k:
            raise ValueError(f"header tanpa nama: {raw!r}")
        out[k] = v
    return out


def _is_direct_url(url: str) -> bool:
    """URL media langsung (ber-ekstensi media) -> tak perlu scan halaman."""
    from core.resolve import is_direct_media

    return is_direct_media(url)


def _resolve_cli_url(args, headers: dict[str, str]):
    """Scan halaman webhost -> ganti args.url dengan sumber media terbaik.

    Gagal atau tidak ada sumber -> URL dipakai apa adanya (fallback aman).
    """
    from core.resolve import ResolveError, job_kind_for, pick_best, resolve_sync

    page_url = args.url
    try:
        sources = resolve_sync(page_url, headers=headers or None)
    except ResolveError as e:
        print(f"warning: resolve halaman gagal ({e}) — pakai URL apa adanya",
              file=sys.stderr)
        return args
    if not sources:
        print("info: tidak ada sumber media terdeteksi — pakai URL apa adanya",
              file=sys.stderr)
        return args
    best = pick_best(sources) or sources[0]
    print(f"halaman terdeteksi -> {best.get('label') or '-'} "
          f"({best.get('kind', '?')}, dari {best.get('from', '?')}) "
          f"— {len(sources)} sumber")
    headers.setdefault("Referer", page_url)
    args.url = best["url"]
    if job_kind_for(best) == "stream":
        args.stream = True
    return args


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="flush",
        description="Flush Video Downloader — unduh file & stream (HLS/DASH), "
                    "resume + multi-protokol.",
    )
    p.add_argument("url", nargs="?",
                   help="URL file / playlist .m3u8 / .mpd (opsional saat --serve/--gui)")
    p.add_argument("-o", "--output-dir", default=".", help="folder tujuan (default: .)")
    p.add_argument("-n", "--name", default=None, help="ganti nama file hasil")
    p.add_argument("-w", "--workers", type=int, default=8, help="jumlah aliran (default: 8)")
    p.add_argument("--max-workers", type=int, default=16, help="batas aliran auto-accel (default: 16)")
    p.add_argument("-H", "--header", action="append", default=[], metavar="'K: V'",
                   help="header tambahan (bisa diulang), mis. -H 'Cookie: session=…'")
    p.add_argument("--emulation", default="auto",
                   help="profil TLS fingerprint: auto|chrome|chrome131|firefox|… (default: auto)")
    p.add_argument("--no-accel", action="store_true", help="matikan auto speed-up")
    p.add_argument("--force", action="store_true", help="timpa file tujuan yang sudah ada")
    p.add_argument("--no-resolve", action="store_true",
                   help="jangan resolve URL halaman webhost — pakai URL apa adanya")
    p.add_argument("--probe", action="store_true", help="tampilkan info file lalu keluar")
    p.add_argument("--stream", action="store_true",
                   help="paksa mode stream (HLS/DASH via N_m3u8DL-RE)")
    p.add_argument("--mux-format", default="mp4", choices=["mp4", "mkv", "ts", "none"],
                   help="kontainer hasil mux stream (default: mp4)")
    p.add_argument("--quality", default="for=best",
                   help="pilihan trek video untuk stream, sub-key N_m3u8DL-RE "
                        "(default: for=best; mis. res=\"1080*\":for=best)")
    p.add_argument("--extra", action="append", default=[], metavar="OPSI",
                   help="opsi mentah N_m3u8DL-RE (bisa diulang), mis. "
                        "--extra=--custom-range --extra=1-3")
    p.add_argument("--serve", action="store_true",
                   help="jalankan server RPC aria2-compatible + bridge ekstensi")
    p.add_argument("--rpc-port", type=int, default=6800,
                   help="port RPC/bridge untuk --serve (default: 6800)")
    p.add_argument("--ws-port", type=int, default=6801,
                   help="port bridge WebSocket ekstensi untuk --serve (default: 6801)")
    p.add_argument("--secret", default="",
                   help="token RPC (klien pakai 'token:<secret>') untuk --serve")
    p.add_argument("--max-active", type=int, default=3,
                   help="maksimum unduhan paralel untuk --serve (default: 3)")
    p.add_argument("--gui", action="store_true", help="jalankan shell desktop (PySide6)")
    p.add_argument("--check-update", action="store_true",
                   help="cek repo untuk versi lebih baru lalu keluar")
    p.add_argument("--version", action="version", version=f"flush {__version__}")
    return p


def _run_check_update() -> int:
    from core.update import check_for_update

    res = check_for_update(__version__)
    if res.update:
        u = res.update
        print(f"update tersedia: v{u.version} (kamu v{__version__}) -> {u.url}")
        return EXIT_OK
    if res.error:
        print(f"cek update gagal: {res.error}", file=sys.stderr)
        return EXIT_DOWNLOAD_FAILED
    extra = f"; terbaru di repo v{res.latest}" if res.latest else ""
    print(f"sudah versi terbaru (v{__version__}{extra})")
    return EXIT_OK


def _progress_printer():
    state = {"last": 0.0}

    def on_progress(received: int, total: int | None, speed: float) -> None:
        now = time.monotonic()
        if now - state["last"] < 0.2 and received != total:
            return
        state["last"] = now
        if total:
            pct = received / total * 100
            filled = int(pct / 5)
            bar = "#" * filled + "-" * (20 - filled)
            line = f"\r[{bar}] {pct:5.1f}%  {format_bytes(received)}/{format_bytes(total)}  {format_speed(speed)}"
        else:
            line = f"\r{format_bytes(received)} terunduh  {format_speed(speed)}"
        sys.stdout.write(line)
        sys.stdout.flush()

    return on_progress


def main(argv: list[str] | None = None) -> int:
    # console Windows non-UTF-8 (cp1252/dll) — print karakter khusus tidak boleh crash
    for _stream in (sys.stdout, sys.stderr):
        if hasattr(_stream, "reconfigure"):
            try:
                _stream.reconfigure(encoding="utf-8", errors="replace")
            except Exception:  # noqa: BLE001 — fallback diam-diam
                pass
    args = build_parser().parse_args(argv)

    try:
        headers = parse_headers(args.header)
    except ValueError as e:
        print(f"error: {e}", file=sys.stderr)
        return EXIT_USAGE

    if args.workers < 1 or args.max_workers < 1:
        print("error: --workers / --max-workers minimal 1", file=sys.stderr)
        return EXIT_USAGE

    if args.gui:
        return _run_gui(args, headers)
    if args.check_update:
        return _run_check_update()
    if args.serve:
        return _run_serve(args, headers)
    if not args.url:
        print("error: url wajib diisi (atau pakai --serve / --gui)", file=sys.stderr)
        return EXIT_USAGE

    # ---------- resolve halaman webhost -> sumber media asli ----------
    # URL halaman (tanpa ekstensi media) di-scan dulu: parser mendeteksi
    # flashvars/config player/JSON social/og:meta + endpoint embed ->
    # URL media asli. URL media langsung dilewat tanpa resolve.
    if not args.no_resolve and not _is_direct_url(args.url) \
            and not ytdlp.is_youtube_url(args.url, headers):
        args = _resolve_cli_url(args, headers)

    transport = WreqTransport(build_client(ClientConfig(emulation=args.emulation)))
    config = EngineConfig(
        workers=args.workers,
        max_workers=max(args.max_workers, args.workers),
        auto_accel=not args.no_accel,
    )
    record: Path | None = None

    try:
        # ---------- keluarga YouTube: serahkan ke yt-dlp ----------
        # URL halaman/stream kedaluwarsa tidak bisa ditangani engine direct;
        # yt-dlp punya extractor tanda-tangan/SABR-nya.
        if ytdlp.is_youtube_url(args.url, headers):
            from types import SimpleNamespace
            job = SimpleNamespace(url=args.url, dest_dir=args.output_dir,
                                  name=args.name, headers=headers)
            path = asyncio.run(ytdlp.run(job, None))
            print(f"OK {path}")
            return EXIT_OK
        # ---------- mode stream (HLS/DASH): serahkan ke N_m3u8DL-RE ----------
        if args.stream or re.search(r"\.(m3u8|mpd)([?#]|$)", args.url):
            return _run_stream(args, headers, transport)
        # --- probe dulu: resolusi nama file + cegah timpa tanpa --force
        try:
            rf = probe(transport.send, args.url, headers, filename_hint=args.name)
        except ProbeError as e:
            print(f"error: {e}", file=sys.stderr)
            return EXIT_USAGE

        dest = Path(args.output_dir) / (args.name or rf.name)
        record = record_path_for(dest)

        if args.probe:
            size = format_bytes(rf.file_size) if rf.file_size is not None else "tak diketahui"
            print(f"nama file     : {rf.name}")
            print(f"ukuran        : {size}")
            print(f"dukungan range: {'ya' if rf.can_use_range_requests else 'tidak'}")
            if rf.content_type:
                print(f"content-type  : {rf.content_type}")
            if rf.last_modified:
                print(f"last-modified : {rf.last_modified}")
            return EXIT_OK

        if dest.exists() and not record.exists() and not args.force:
            print(
                f"error: {dest} sudah ada (tanpa record resume). "
                "pakai --force untuk menimpa.",
                file=sys.stderr,
            )
            return EXIT_FILE_EXISTS

        resumed = record.exists()
        if resumed:
            print(f"melanjutkan progres sebelumnya -> {dest}")
        else:
            print(f"mengunduh -> {dest}")

        started = time.monotonic()
        on_progress = _progress_printer()

        result = asyncio.run(
            download(
                args.url,
                transport=transport,
                dest_dir=args.output_dir,
                filename=args.name or rf.name,
                config=config,
                headers=headers,
                on_progress=on_progress,
            )
        )
        elapsed = time.monotonic() - started
        avg = result.bytes_downloaded / elapsed if elapsed > 0 else 0
        print()
        print(
            f"[OK] selesai: {result.path} — {format_bytes(result.file_size)} "
            f"dalam {format_duration(elapsed)} ({format_speed(avg)} rata-rata, "
            f"{result.workers_used} aliran)"
        )
        return EXIT_OK

    except KeyboardInterrupt:
        hint = f" di {record}" if record is not None and record.exists() else ""
        print(
            f"\ndibatalkan — progres disimpan{hint}; "
            "jalankan perintah yang sama untuk melanjutkan.",
            file=sys.stderr,
        )
        return EXIT_INTERRUPTED
    except EngineError as e:
        print(f"\nerror: {e}", file=sys.stderr)
        if record is not None and record.exists():
            print("progres tersimpan — jalankan perintah yang sama untuk melanjutkan.", file=sys.stderr)
        return EXIT_DOWNLOAD_FAILED
    finally:
        transport.close()


# --------------------------------------------------------------------------- stream (HLS/DASH)


def _stream_name_from_url(url: str) -> str:
    path = re.split(r"[?#]", url, maxsplit=1)[0]
    stem = Path(path).stem or "stream"
    return re.sub(r'[\\/:*?"<>|]', "_", stem)


async def _fetch_text(transport, url: str, headers: dict[str, str]) -> tuple[int, str]:
    status, _hdrs, chunks = await transport.astream(url, headers)
    parts: list[bytes] = []
    async for c in chunks:
        parts.append(c)
    return status, b"".join(parts).decode("utf-8", "replace")


def _run_stream(args, headers: dict[str, str], transport) -> int:
    """HLS/DASH via N_m3u8DL-RE (arsitektur sama dengan app acuan)."""
    name = args.name or _stream_name_from_url(args.url)

    if args.probe:
        try:
            status, body = asyncio.run(_fetch_text(transport, args.url, headers))
        except Exception as e:
            print(f"error: gagal mengambil playlist: {e}", file=sys.stderr)
            return EXIT_USAGE
        if status != 200:
            print(f"error: playlist HTTP {status}", file=sys.stderr)
            return EXIT_USAGE
        if re.search(r"\.mpd([?#]|$)", args.url):
            print("MPEG-DASH (MPD) — trek dipilih oleh N_m3u8DL-RE (--quality)")
            return EXIT_OK
        try:
            pl = parse_m3u8(body, args.url)
        except M3U8Error as e:
            print(f"error: {e}", file=sys.stderr)
            return EXIT_USAGE
        if isinstance(pl, MasterPlaylist):
            print(f"master playlist — {len(pl.variants)} kualitas tersedia:")
            for v in sorted(pl.variants, key=lambda x: x.bandwidth):
                res = f"{v.resolution[0]}x{v.resolution[1]}" if v.resolution else "-"
                print(f"  {v.bandwidth:>10} bps  {res:<11} {v.codecs}")
            print("pilih lewat --quality (sub-key N_m3u8DL-RE), default 'for=best'")
        else:
            total = sum(s.duration for s in pl.segments)
            enc = pl.segments[0].key.method if pl.segments and pl.segments[0].key else "tanpa"
            kind = "live" if pl.is_live else "VOD"
            print(f"media playlist: {len(pl.segments)} segmen, ±{total:.0f} detik, {kind}, enkripsi: {enc}")
        return EXIT_OK

    # --- unduh stream
    existing = m3u8dl.find_output(args.output_dir, name)
    if existing and not args.force:
        print(
            f"error: {existing} sudah ada. pakai --force untuk menimpa.",
            file=sys.stderr,
        )
        return EXIT_FILE_EXISTS

    try:
        binary = m3u8dl.find_binary()
    except M3U8DLError as e:
        print(f"error: {e}", file=sys.stderr)
        return EXIT_USAGE

    ffmpeg = m3u8dl.find_ffmpeg()
    mux = None if args.mux_format == "none" else args.mux_format
    cmd = m3u8dl.build_command(
        binary, args.url,
        out_dir=args.output_dir, name=name,
        select_video=args.quality, mux_format=mux,
        ffmpeg_path=ffmpeg, headers=headers,
        extra=tuple(args.extra),
    )
    ext = args.mux_format if mux else "ts"
    print(f"stream mode (N_m3u8DL-RE) -> {name}.{ext}")

    result = asyncio.run(m3u8dl.run(cmd, timeout=3600))
    if not result.ok:
        tail = (result.stdout or result.stderr)[-1500:]
        print(tail, file=sys.stderr)
        print(f"error: N_m3u8DL-RE exit {result.returncode}", file=sys.stderr)
        return EXIT_DOWNLOAD_FAILED

    try:
        rep = m3u8dl.repair_output(args.output_dir, name, ffmpeg=ffmpeg,
                                   mux_format=mux)
    except M3U8DLError as e:
        print(f"error: {e}", file=sys.stderr)
        return EXIT_DOWNLOAD_FAILED
    if rep.stripped_sidx:
        print(f"repair: membuang kotak sidx ({format_bytes(rep.stripped_sidx)})")
    if rep.muxed:
        print("repair: audio terpisah digabung ke file utama")
    out = rep.path
    print(f"[OK] selesai (terverifikasi): {out} — {format_bytes(out.stat().st_size)}")
    return EXIT_OK


# --------------------------------------------------------------------------- serve / gui


def _make_engine_runner(transport, config):
    async def engine_runner(job, on_progress):
        result = await download(
            job.url, transport=transport, dest_dir=job.dest_dir,
            filename=job.name, config=config, headers=job.headers or {},
            on_progress=on_progress,
        )
        return Path(result.path)
    return engine_runner


async def _stream_runner(job, on_progress):
    binary = m3u8dl.find_binary()
    name = job.name or _stream_name_from_url(job.url)
    cmd = m3u8dl.build_command(
        binary, job.url, out_dir=job.dest_dir, name=name,
        mux_format="mp4", ffmpeg_path=m3u8dl.find_ffmpeg(),
        headers=job.headers or {},
    )
    on_progress(0, None, 0.0)
    result = await m3u8dl.run(cmd, timeout=3600)
    if not result.ok:
        raise M3U8DLError(
            f"N_m3u8DL-RE exit {result.returncode}: {(result.stderr or result.stdout)[-300:]}"
        )
    rep = m3u8dl.repair_output(job.dest_dir, name, ffmpeg=m3u8dl.find_ffmpeg(),
                               mux_format="mp4")
    size = rep.path.stat().st_size
    on_progress(size, size, 0.0)
    return rep.path


def _make_manager(args, headers: dict[str, str]):
    """JobManager produksi: runner engine (file) + runner N_m3u8DL-RE (stream)."""
    from core.jobs import JobManager

    transport = WreqTransport(build_client(ClientConfig(emulation=args.emulation)))
    config = EngineConfig(
        workers=args.workers,
        max_workers=max(args.max_workers, args.workers),
        auto_accel=not args.no_accel,
    )
    out_dir = args.output_dir
    state_path = Path(out_dir) / "dc-jobs.json"
    if out_dir == "." and getattr(sys, "frozen", False):
        # Build terpasang: hasil unduhan default ke Downloads user, state app ke
        # LOCALAPPDATA — folder instalasi (Program Files) tidak boleh ditulis.
        downloads = Path.home() / "Downloads"
        if downloads.is_dir():
            out_dir = str(downloads)
        state_dir = (Path(os.environ.get("LOCALAPPDATA")
                         or Path.home() / "AppData" / "Local") / "flush")
        state_dir.mkdir(parents=True, exist_ok=True)
        state_path = state_dir / "dc-jobs.json"

    def _dispatch(inner):
        # keluarga YouTube (halaman / stream kedaluwarsa) -> yt-dlp
        async def wrapper(job, on_progress):
            if ytdlp.is_youtube_url(job.url, job.headers or {}):
                return await ytdlp.run(job, on_progress)
            return await inner(job, on_progress)
        return wrapper

    return JobManager(
        default_dir=out_dir,
        runner=_dispatch(_make_engine_runner(transport, config)),
        stream_runner=_dispatch(_stream_runner),
        max_active=args.max_active,
        state_path=state_path,
    )


def _run_serve(args, headers: dict[str, str]) -> int:
    """Headless: RPC aria2-compatible + bridge ekstensi di 127.0.0.1."""
    from core.bridge_ws import BridgeWsServer, load_or_create_token
    from core.rpc import RpcServer, RpcService

    manager = _make_manager(args, headers)
    manager.start()
    server = RpcServer(RpcService(manager, secret=args.secret), port=args.rpc_port)
    port = server.start()
    ws = BridgeWsServer(manager, port=args.ws_port, token=load_or_create_token())
    ws_port = ws.start()
    print(f"dc serve — RPC  : http://127.0.0.1:{port}/jsonrpc  (aria2-compatible)")
    print(f"          bridge: http://127.0.0.1:{port}/bridge/add  (ekstensi FLUSH)")
    print(f"          ws    : ws://127.0.0.1:{ws_port}  (ekstensi FLUSH, persisten)")
    print(f"          token : {ws.token}  (pairing ekstensi)")
    print(f"          ping  : http://127.0.0.1:{port}/ping")
    print("Ctrl+C untuk berhenti.")
    try:
        while True:
            time.sleep(1)
    except KeyboardInterrupt:
        print("\nberhenti…")
    finally:
        ws.stop()
        server.stop()
        manager.stop()
    return EXIT_OK


def _run_gui(args, headers: dict[str, str]) -> int:
    from gui.app import run_gui

    def prepare():
        manager = _make_manager(args, headers)
        manager.start()
        return manager

    return run_gui(prepare, rpc_port=args.rpc_port, secret=args.secret, url=args.url)


if __name__ == "__main__":
    sys.exit(main())
