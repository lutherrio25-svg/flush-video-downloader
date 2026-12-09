"""Bedah kotak ISO-BMFF: buang `sidx` tingkat-atas dari fMP4 hasil unduh.

Latar: segmen DASH tertentu (mis. vektor uji DASH-264) memakai sidx hierarkis
(reference_type=1). FFmpeg menolak file begitu ("sidx reference_type 1 is not
implemented") sehingga `--mux-after-done` N_m3u8DL-RE gagal diam-diam dan
menyisakan video + audio terpisah yang tak terbaca. Kotak `sidx` hanya indeks
referensi untuk seek; setelah unduhan selesai file tetap sah tanpanya.

Keselamatan: hanya menyentuh fMP4 (ada `moof`). Progressive MP4 memakai offset
absolut (stco/co64) di mana membuang kotak akan merusak referensi — file begitu
dibiarkan utuh (return 0). Semua operasi lewat salin rentang ke file sementara
lalu os.replace, hemat memori untuk file besar.

Kode clean-room (MIT © 2026 STAR Corps Bks).
"""

from __future__ import annotations

import os
import struct
from pathlib import Path

COPY_CHUNK = 1 << 20  # 1 MiB


class SidxError(RuntimeError):
    """File tidak bisa dibedah (rusak / bukan BMFF)."""


def _iter_top_boxes(f, size: int):
    """Yield (offset, ukuran_total, tipe) untuk tiap kotak tingkat-atas."""
    off = 0
    while off + 8 <= size:
        f.seek(off)
        hdr = f.read(8)
        if len(hdr) < 8:
            break
        box_size, box_type = struct.unpack(">I4s", hdr)
        header_len = 8
        if box_size == 1:  # 64-bit extended size
            ext = f.read(8)
            if len(ext) < 8:
                break
            box_size = struct.unpack(">Q", ext)[0]
            header_len = 16
        elif box_size == 0:  # "sampai EOF"
            box_size = size - off
        if box_size < header_len:
            raise SidxError(f"ukuran kotak rusak di offset {off}: {box_size}")
        yield off, box_size, box_type
        off += box_size


def strip_sidx(path: str | os.PathLike) -> int:
    """Buang semua kotak `sidx` tingkat-atas. Return byte yang dibuang (0 = tak
    ada perubahan). Aman dipanggil berulang (idempoten)."""
    path = Path(path)
    size = path.stat().st_size
    with open(path, "rb") as f:
        boxes = list(_iter_top_boxes(f, size))
        if not any(t == b"moof" for _, _, t in boxes):
            return 0  # bukan fMP4 / progressive — jangan sentuh
        drops = [(off, sz) for off, sz, t in boxes if t == b"sidx"]
        if not drops:
            return 0

        # rentang yang dipertahankan: di antara kotak sidx
        keeps: list[tuple[int, int]] = []
        cursor = 0
        for off, sz in drops:
            if off > cursor:
                keeps.append((cursor, off))
            cursor = max(cursor, off + sz)
        if cursor < size:
            keeps.append((cursor, size))

        tmp = path.with_name(path.name + ".sidxtmp")
        try:
            with open(tmp, "wb") as out:
                for a, b in keeps:
                    f.seek(a)
                    remaining = b - a
                    while remaining > 0:
                        chunk = f.read(min(COPY_CHUNK, remaining))
                        if not chunk:
                            raise SidxError(f"file terpotong saat menyalin {path}")
                        out.write(chunk)
                        remaining -= len(chunk)
            # handle sumber HARUS tutup dulu sebelum os.replace (Windows)
        except BaseException:
            tmp.unlink(missing_ok=True)
            raise
    os.replace(tmp, path)
    return sum(sz for _, sz in drops)
