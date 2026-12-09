"""Chunker — pembagian & penataan byte-range (murni logika, tanpa I/O).

Clean-room implementation (MIT © 2026 STAR Corps Bks).
Konvensi: rentang [start, end) — `end` EKSKLUSIF (GHD3 memakai end inklusif;
semua aritmetika di modul ini konsisten eksklusif, jadi bebas off-by-one).

Kemampuan (parity algoritma dengan GHD3 `features/http_pack/task.py`):
- `plan_ranges`   : rencana awal pembagian file jadi N subworker.
- `split_slowest` : potong SISA terbesar jadi N bagian — worker lama menyimpan
  bagian pertama (progres `position` tidak hilang), sisanya worker baru.
- `absorb_empty_right`: worker yang sudah selesai menyerap kanan yang belum
  menerima 1 byte (koneksi ditolak server — jangan biarkan range mangkrak).
- `validate_coverage` : penjaga invarian — cakupan harus [0, total) kontigu,
  tanpa gap & tanpa overlap.
"""

from __future__ import annotations

from dataclasses import dataclass, replace


class PlanError(ValueError):
    """Rencana range tidak valid (gap/overlap/salah parameter)."""


@dataclass
class RangeWorker:
    """Satu subworker byte-range: [start, end), progres `position`."""

    start: int
    position: int
    end: int

    @property
    def received(self) -> int:
        return self.position - self.start

    @property
    def remaining(self) -> int:
        return self.end - self.position

    @property
    def done(self) -> bool:
        return self.remaining <= 0

    def __post_init__(self) -> None:
        if self.start < 0:
            raise PlanError("start negatif")
        if not (self.start <= self.position <= self.end):
            raise PlanError(
                f"posisi tidak valid: start={self.start} position={self.position} end={self.end}"
            )


def plan_ranges(total_size: int, count: int) -> list[RangeWorker]:
    """Bagi [0, total_size) jadi `count` rentang nyaris setara.
    Sisa pembagian dibagikan ke bagian awal. Kontigu, tanpa gap/overlap."""
    if total_size <= 0:
        raise PlanError("total_size harus > 0")
    if count <= 0:
        raise PlanError("count harus > 0")
    count = min(count, total_size)

    base, remainder = divmod(total_size, count)
    workers: list[RangeWorker] = []
    start = 0
    for i in range(count):
        size = base + (1 if i < remainder else 0)
        workers.append(RangeWorker(start=start, position=start, end=start + size))
        start += size
    return workers


def split_slowest(
    workers: list[RangeWorker],
    count: int = 2,
    *,
    min_remaining: int = 1,
) -> list[RangeWorker]:
    """Pecah sisa terbesar jadi `count` bagian; kembalikan worker BARU yang disisipkan.

    - Worker dengan sisa terbesar dipilih; bagian PERTAMA (sebesar base+remainder)
      tetap milik worker lama sehingga `position`-nya yang sudah terunduh tidak
      dihitung ulang; sisanya jadi worker baru tepat setelahnya.
    - `min_remaining`: sisa di bawah ini tidak dipecah (buang-buang koneksi —
      analog ambang `maxReassignSize` di GHD3).
    - Return [] bila tidak ada yang bisa dipecah (sisa terlalu kecil).
    """
    if not workers:
        raise PlanError("daftar worker kosong")
    if count < 2:
        raise PlanError("count minimal 2 untuk split")

    slowest = max(workers, key=lambda w: w.remaining)
    remaining = slowest.remaining
    if remaining < max(min_remaining, count):
        return []

    base, remainder = divmod(remaining, count)
    old_end = slowest.end

    # worker lama menyimpan bagian pertama (dapat sisa pembagian)
    slowest.end = slowest.position + base + remainder

    new_workers: list[RangeWorker] = []
    start = slowest.end
    for _ in range(count - 1):
        new_workers.append(RangeWorker(start=start, position=start, end=start + base))
        start += base
    new_workers[-1].end = old_end  # penjaga konsistensi (no-op bila aritmetika benar)

    index = workers.index(slowest) + 1
    workers[index:index] = new_workers
    return new_workers


def empty_right_of(workers: list[RangeWorker], worker: RangeWorker) -> RangeWorker | None:
    """Tetangga kanan langsung yang belum menerima 1 byte, bila ada."""
    index = workers.index(worker) + 1
    if index < len(workers) and workers[index].received == 0:
        return workers[index]
    return None


def absorb_empty_right(workers: list[RangeWorker]) -> int:
    """Serap beruntun range kanan yang 0-byte ke worker sebelah kiri yang SELESAI.

    Hanya worker dengan sisa <= 0 (selesai/kelewat) yang menyerap — worker yang
    masih berjalan tidak boleh melebarkan rentang. Return jumlah range yang
    diserap (dihapus dari daftar)."""
    absorbed = 0
    i = 0
    while i < len(workers):
        left = workers[i]
        if left.done:
            while i + 1 < len(workers) and workers[i + 1].received == 0:
                right = workers[i + 1]
                left.end = right.end
                del workers[i + 1]
                absorbed += 1
        i += 1
    return absorbed


def prune_done(workers: list[RangeWorker]) -> int:
    """Buang worker yang sudah selesai dari daftar. Return jumlah yang dibuang."""
    before = len(workers)
    workers[:] = [w for w in workers if not w.done]
    return before - len(workers)


def validate_coverage(workers: list[RangeWorker], total_size: int) -> None:
    """Invarian: seluruh [0, total_size) harus tertutup kontigu tanpa overlap.
    Raise PlanError kalau ada gap, overlap, atau keluar batas."""
    if total_size <= 0:
        raise PlanError("total_size harus > 0")
    if not workers:
        raise PlanError("daftar worker kosong")

    cursor = 0
    for w in sorted(workers, key=lambda w: w.start):
        if w.start != cursor:
            kind = "overlap" if w.start < cursor else "gap"
            raise PlanError(f"{kind} pada offset {cursor}..{w.start}")
        if w.end > total_size:
            raise PlanError(f"worker melewati total_size: {w.end} > {total_size}")
        cursor = w.end
    if cursor != total_size:
        raise PlanError(f"cakupan berhenti di {cursor}, harus {total_size}")


def clone(workers: list[RangeWorker]) -> list[RangeWorker]:
    return [replace(w) for w in workers]
