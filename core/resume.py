"""Resume record — simpan/muat progres byte-range antar run.

Clean-room implementation (MIT © 2026 STAR Corps Bks).
Analog `.ghd` record di GHD3 (`features/http_pack/task.py`), format milik kita:

    header:  struct <4sQQ   = b"DCRC", total_size, jumlah baris
    baris:   struct <QQQ    = start, position, end  (end EKSKLUSIF, konsisten chunker)

Aturan emas (pitfall GHD3): **progres tidak pernah dihapus**. Record rusak /
tidak cocok → raise RecordError dan biarkan keputusan ke pemanggil; tidak ada
"reset diam-diam" yang membuang unduhan setengah jadi.
"""

from __future__ import annotations

import os
import struct
from pathlib import Path

from core.chunker import RangeWorker

MAGIC = b"DCRC"
HEADER = struct.Struct("<4sQQ")
ROW = struct.Struct("<QQQ")

RECORD_SUFFIX = ".dcr"


class RecordError(RuntimeError):
    """Record resume rusak, tidak konsisten, atau tidak cocok dengan file."""

    def __init__(self, reason: str, cause: BaseException | None = None):
        super().__init__(reason)
        self.cause = cause


def record_path_for(output_path: str | os.PathLike) -> Path:
    """Lokasi record untuk sebuah file output (berdampingan, bukan tersembunyi)."""
    return Path(f"{os.fspath(output_path)}{RECORD_SUFFIX}")


def save_record(
    path: str | os.PathLike,
    workers: list[RangeWorker],
    total_size: int,
) -> None:
    """Tulis record secara atomik (tmp + os.replace) — crash di tengah tidak
    meninggalkan record setengah jadi yang akan dianggap sah."""
    if total_size <= 0:
        raise RecordError(f"total_size tidak valid: {total_size}")
    if not workers:
        raise RecordError("tidak ada worker untuk disimpan")

    rows = sorted(workers, key=lambda w: w.start)
    blob = bytearray(HEADER.pack(MAGIC, total_size, len(rows)))
    for w in rows:
        blob += ROW.pack(w.start, w.position, w.end)

    path = Path(path)
    tmp = path.with_name(path.name + ".tmp")
    try:
        tmp.write_bytes(bytes(blob))
        os.replace(tmp, path)
    except OSError as e:
        try:
            tmp.unlink(missing_ok=True)
        finally:
            raise RecordError(f"gagal menulis record: {e}", cause=e)


def load_record(
    path: str | os.PathLike,
    *,
    expected_total: int | None = None,
) -> list[RangeWorker]:
    """Muat record resume. Raise RecordError bila rusak/tidak konsisten —
    TIDAK PERNAH mengembalikan kosong diam-diam saat file record ada."""
    path = Path(path)
    try:
        data = path.read_bytes()
    except OSError as e:
        raise RecordError(f"gagal membaca record: {e}", cause=e)

    if len(data) < HEADER.size:
        raise RecordError("record terpotong (header tidak utuh)")

    magic, total_size, count = HEADER.unpack_from(data, 0)
    if magic != MAGIC:
        raise RecordError(f"bukan record downloader-core: magic {magic!r}")
    if expected_total is not None and total_size != expected_total:
        raise RecordError(
            f"ukuran tidak cocok: record {total_size}, file {expected_total}"
        )

    expected_len = HEADER.size + count * ROW.size
    if len(data) != expected_len:
        raise RecordError(f"record terpotong: {len(data)} byte, harusnya {expected_len}")

    workers: list[RangeWorker] = []
    for i in range(count):
        start, position, end = ROW.unpack_from(data, HEADER.size + i * ROW.size)
        try:
            workers.append(RangeWorker(start=start, position=position, end=end))
        except ValueError as e:
            raise RecordError(f"baris {i} tidak valid: {e}", cause=e)

    # urut + tanpa overlap + dalam batas — kalau dilanggar, record tidak konsisten
    cursor = 0
    for w in workers:
        if w.start != cursor:
            kind = "overlap" if w.start < cursor else "gap"
            raise RecordError(f"{kind} pada offset {cursor}..{w.start}")
        if w.end > total_size:
            raise RecordError(f"baris melewati total_size: {w.end} > {total_size}")
        cursor = w.end
    if cursor != total_size:
        raise RecordError(f"cakupan berhenti di {cursor}, harus {total_size}")

    return workers


def delete_record(path: str | os.PathLike) -> None:
    """Hapus record setelah unduhan selesai penuh. Idempoten."""
    Path(path).unlink(missing_ok=True)
