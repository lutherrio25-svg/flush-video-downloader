"""Engine — orkestrator unduhan: mengikat guard, probe, writer, chunker,
resume, client, autoaccel jadi downloader yang benar-benar bekerja.

Clean-room implementation (MIT © 2026 STAR Corps Bks). Struktur loop mengikuti
semantics GHD3 `features/http_pack/task.py` (subworker streaming per-range,
"keep progress on error", konfirmasi ukuran sebelum prealokasi), dengan
keputusan desain sendiri:

- Worker meminta range-nya SENDIRI (`bytes={position}-{end-1}`) — bukan sampai
  EOF seperti GHD3 — tidak ada byte yang diunduh lalu dibuang. Penyerapan
  tetangga kanan kosong terjadi ANTAR-request via `chunker.absorb_empty_right`.
- Record `.dcr` disimpan tiap `save_interval` + saat error (progres TIDAK
  PERNAH dihapus otomatis — record rusak pun di-propagate, bukan di-reset).
- Kegagalan dengan progres > 0 → error dengan progres tersimpan (retry oleh
  caller lewat pemanggilan `download()` lagi = resume). Tanpa progres → retry
  otomatis dengan backoff tetap.
"""

from __future__ import annotations

import asyncio
import os
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Mapping, Protocol

from core.autoaccel import Action, AutoAccel
from core.chunker import (
    RangeWorker,
    absorb_empty_right,
    plan_ranges,
    split_slowest,
    validate_coverage,
)
from core.guard import (
    ContentRangeError,
    is_fatal_errno,
    is_permanent_failure,
    parse_content_range,
)
from core.probe import RemoteFile, Send, probe
from core.resume import (
    RecordError,
    delete_record,
    load_record,
    record_path_for,
    save_record,
)
from core.writer import PositionalWriter, WriterError

# seam streaming: (url, headers) -> (status, headers_dict, async-iterator bytes)
AStream = Callable[
    [str, Mapping[str, str]],
    object,  # awaitable[tuple[int, dict, AsyncIterator[bytes]]]
]


class Transport(Protocol):
    send: Send
    astream: AStream


class EngineError(RuntimeError):
    """Unduhan gagal — progres sudah disimpan (lihat docstring modul)."""


class PermanentDownloadError(EngineError):
    def __init__(self, reason: str, status: int | None = None):
        super().__init__(reason)
        self.status = status


class BadRangeError(EngineError):
    """Server memberi respons range yang tidak sesuai permintaan."""


class RangeNotSupported(EngineError):
    """Ternyata server tidak menghormati Range — perlu fallback single-stream."""


@dataclass(frozen=True)
class EngineConfig:
    workers: int = 8
    max_workers: int = 16
    min_split_remaining: int = 1_048_576  # sisa < 1 MB tidak dipecah (hemat koneksi)
    save_interval: float = 1.0
    retry_delay: float = 5.0  # parity GHD3
    max_bad_range: int = 3
    max_no_progress_retries: int = 8  # batas retry tanpa 1 byte pun (clean-room: GHD3 tanpa batas)
    auto_accel: bool = True


@dataclass(frozen=True)
class DownloadResult:
    path: str
    file_size: int | None
    bytes_downloaded: int
    workers_used: int
    resumed: bool


@dataclass
class _State:
    total: int | None
    received: int = 0
    max_workers_seen: int = 0


# ---------------------------------------------------------------------------


async def download(
    url: str,
    *,
    transport: Transport,
    dest_dir: str | os.PathLike = ".",
    filename: str | None = None,
    config: EngineConfig = EngineConfig(),
    headers: Mapping[str, str] | None = None,
    on_progress: Callable[[int, int | None, float], None] | None = None,
) -> DownloadResult:
    """Unduh `url` ke `dest_dir`. Selesai = file final utuh; gagal = progres
    tersimpan (file + record `.dcr`) untuk dilanjutkan pemanggilan berikutnya."""
    rf = await asyncio.to_thread(probe, transport.send, url, headers, filename_hint=filename)
    dest = Path(dest_dir) / (filename or rf.name)
    base_headers = dict(headers or {})

    if rf.file_size is None or rf.file_size <= 0:
        return await _run_single_stream(
            transport, url, dest, rf, config, on_progress, known_size=False, headers=base_headers
        )
    if not rf.can_use_range_requests:
        return await _run_single_stream(
            transport, url, dest, rf, config, on_progress, known_size=True, headers=base_headers
        )
    return await _run_ranges(transport, url, dest, rf, config, on_progress, headers=base_headers)


# --------------------------------------------------------------------------- single-stream


async def _run_single_stream(
    transport: Transport,
    url: str,
    dest: Path,
    rf: RemoteFile,
    config: EngineConfig,
    on_progress,
    *,
    known_size: bool,
    headers: Mapping[str, str],
) -> DownloadResult:
    """Satu aliran penuh (server tak mendukung Range / ukuran tak diketahui).
    Tanpa record resume (tidak bisa melanjutkan di tengah) — file progres
    tetap TIDAK dihapus saat gagal."""
    size = rf.file_size if known_size else None
    dest.parent.mkdir(parents=True, exist_ok=True)
    writer = PositionalWriter.create(dest, 0)
    cursor = 0
    speed = 0.0
    try:
        status, hdrs, chunks = await transport.astream(url, dict(headers))
        if is_permanent_failure(status, hdrs):
            raise PermanentDownloadError(f"server menolak (status {status})", status)
        if status not in (200, 206):
            raise EngineError(f"status tak terduga: {status}")
        async for data in chunks:
            await asyncio.to_thread(writer.write, cursor, data)
            cursor += len(data)
            if on_progress:
                on_progress(cursor, size, speed)
        await _close_stream(chunks)
        writer.flush(sync=True)
        if size is not None and cursor != size:
            raise EngineError(f"ukuran tidak cocok: diterima {cursor}, diharapkan {size}")
    except EngineError:
        raise
    except asyncio.CancelledError:
        raise
    except OSError as e:
        if is_fatal_errno(e):
            raise WriterError(f"fatal: {e}", cause=e)
        raise EngineError(
            f"koneksi terputus di byte {cursor} — file progres disimpan, "
            "server ini tidak mendukung resume (unduh ulang dari awal)"
        )
    except Exception as e:
        raise EngineError(
            f"koneksi terputus di byte {cursor} — file progres disimpan, "
            "server ini tidak mendukung resume (unduh ulang dari awal)"
        ) from e
    finally:
        _safe_close(writer)

    return DownloadResult(
        path=str(dest), file_size=size or cursor, bytes_downloaded=cursor,
        workers_used=1, resumed=False,
    )


# --------------------------------------------------------------------------- multi-range


async def _run_ranges(
    transport: Transport,
    url: str,
    dest: Path,
    rf: RemoteFile,
    config: EngineConfig,
    on_progress,
    *,
    headers: Mapping[str, str],
) -> DownloadResult:
    size = rf.file_size
    assert size is not None
    dest.parent.mkdir(parents=True, exist_ok=True)
    record_path = record_path_for(dest)
    resumed = False

    # --- resume atau mulai baru (ukuran sudah dikonfirmasi oleh probe = aman prealokasi)
    if record_path.exists() and dest.exists():
        try:
            workers = load_record(record_path, expected_total=size)
        except RecordError as e:
            raise EngineError(
                f"record resume tidak valid ({e}) — file DAN record dibiarkan "
                "apa adanya, tidak ada progres yang dihapus"
            ) from e
        resumed = bool(workers) and any(w.received > 0 for w in workers)
        writer = PositionalWriter(dest)
    else:
        if record_path.exists():
            delete_record(record_path)  # record yatim tanpa file data
        workers = plan_ranges(size, config.workers)
        validate_coverage(workers, size)
        writer = PositionalWriter.create(dest, size)

    state = _State(total=size, received=sum(w.received for w in workers))
    state.max_workers_seen = len(workers)
    accel = AutoAccel(now=time.monotonic, initial_workers=len(workers))

    running: dict[int, asyncio.Task] = {}  # id(worker) → task (RangeWorker tak hashable)
    last_received = state.received
    last_tick = time.monotonic()

    try:
        while True:
            # pastikan tiap worker yang BELUM selesai punya task hidup:
            # - worker baru dari split_slowest → otomatis dibuat di sini
            # - worker yang di-absorb lalu end-nya melebar → dihidupkan ulang
            for w in list(workers):
                t = running.get(id(w))
                if (t is None or t.done()) and not w.done:
                    running[id(w)] = asyncio.create_task(
                        _range_worker(w, workers, url, transport, writer, size, config, state, headers)
                    )
            active = [t for t in running.values() if not t.done()]
            if not active:
                if all(w.done for w in workers):
                    break
                continue

            done, _ = await asyncio.wait(active, timeout=config.save_interval)
            for t in done:
                await t  # propagate error dari subworker

            # --- tick: simpan record + hitung kecepatan + keputusan autoaccel
            save_record(record_path, workers, size)
            now = time.monotonic()
            dt = max(now - last_tick, 1e-6)
            speed = (state.received - last_received) / dt
            last_received, last_tick = state.received, now
            if on_progress:
                on_progress(state.received, size, speed)

            # serap tetangga kanan kosong ke worker selesai → di loop head
            # worker penyerap dihidupkan ulang untuk range hasil serapan
            absorb_empty_right(workers)

            if config.auto_accel and active:
                action = accel.record(speed, len(workers))
                if action is Action.ADD_WORKERS and len(workers) < config.max_workers:
                    split_slowest(workers, 2, min_remaining=config.min_split_remaining)
                    state.max_workers_seen = max(state.max_workers_seen, len(workers))

        # --- semua selesai
        writer.flush(sync=True)
        _safe_close(writer)
        received = sum(w.received for w in workers)
        if received != size:
            raise EngineError(f"cakupan tidak penuh: {received}/{size} byte")
        delete_record(record_path)
        return DownloadResult(
            path=str(dest), file_size=size, bytes_downloaded=state.received,
            workers_used=state.max_workers_seen, resumed=resumed,
        )
    except asyncio.CancelledError:
        save_record(record_path, workers, size)
        for t in running.values():
            t.cancel()
        await asyncio.gather(*running.values(), return_exceptions=True)
        _safe_close(writer)
        raise
    except Exception:
        # keep-progress: simpan record dulu, baru tutup writer, baru naikkan error
        save_record(record_path, workers, size)
        for t in running.values():
            t.cancel()
        await asyncio.gather(*running.values(), return_exceptions=True)
        _safe_close(writer)
        raise


async def _range_worker(
    sw: RangeWorker,
    workers: list[RangeWorker],
    url: str,
    transport: Transport,
    writer: PositionalWriter,
    size: int,
    config: EngineConfig,
    state: _State,
    headers: Mapping[str, str],
) -> None:
    """Satu subworker: streaming `bytes={position}-{end-1}` sampai selesai.
    Parity GHD3: progres > 0 + error → simpan progres & naikkan error;
    tanpa progres → retry otomatis (dibatasi `max_no_progress_retries`)."""
    bad_range = 0
    no_progress_fails = 0
    while True:
        if sw not in workers:  # diserap oleh kiri — berhenti
            return
        if sw.done:
            return
        start_of_request = sw.position
        try:
            status, hdrs, chunks = await transport.astream(
                url,
                {
                    **headers,
                    "Range": f"bytes={sw.position}-{sw.end - 1}",
                    "Accept-Encoding": "identity",
                },
            )
            if is_permanent_failure(status, hdrs):
                raise PermanentDownloadError(f"server menolak (status {status})", status)
            if status == 206:
                _check_content_range(hdrs, sw, size)
            elif status == 200:
                if start_of_request == sw.start == 0 and len(workers) == 1 and sw.received == 0:
                    raise RangeNotSupported("server mengabaikan Range")
                raise BadRangeError("server mengabaikan Range di tengah jalan")
            else:
                raise EngineError(f"status tak terduga: {status}")

            async for data in chunks:
                if sw not in workers:
                    await _close_stream(chunks)
                    return
                if sw.remaining <= 0:
                    break
                view = data[: sw.remaining]
                await asyncio.to_thread(writer.write, sw.position, view)
                sw.position += len(view)
                state.received += len(view)
            await _close_stream(chunks)
        except (PermanentDownloadError, RangeNotSupported, WriterError):
            raise
        except BadRangeError:
            bad_range += 1
            if sw.received > 0 or bad_range > config.max_bad_range:
                raise EngineError(
                    "server memberi respons range aneh berulang — progres dipertahankan"
                )
        except asyncio.CancelledError:
            raise
        except Exception:
            if sw.received > 0:
                raise EngineError(
                    f"koneksi terputus di byte {sw.position} — progres dipertahankan"
                )
            no_progress_fails += 1
            if no_progress_fails > config.max_no_progress_retries:
                raise EngineError(
                    f"berulang kali gagal tanpa 1 byte pun di range "
                    f"{sw.start}-{sw.end} — progres dipertahankan"
                )
            await asyncio.sleep(config.retry_delay)


def _check_content_range(hdrs: Mapping[str, str], sw: RangeWorker, size: int) -> None:
    """206 wajib membawa Content-Range yang cocok dengan permintaan."""
    raw = ""
    for k, v in hdrs.items():
        if k.lower() == "content-range":
            raw = v
            break
    if not raw:
        raise BadRangeError("206 tanpa Content-Range")
    try:
        first, last, total = parse_content_range(raw)
    except ContentRangeError as e:
        raise BadRangeError(f"Content-Range rusak: {e}") from e
    if first != sw.position or last < sw.position or last > sw.end - 1:
        raise BadRangeError(f"range tak cocok: server {first}-{last}, diminta {sw.position}-{sw.end - 1}")
    if total is not None and total != size:
        raise BadRangeError(f"ukuran berubah: server {total}, probe {size}")


async def _close_stream(chunks) -> None:
    closer = getattr(chunks, "aclose", None)
    if closer is not None:
        try:
            await closer()
        except Exception:
            pass


def _safe_close(writer: PositionalWriter) -> None:
    try:
        writer.close()
    except Exception:
        pass
