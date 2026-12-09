"""AutoAccel — mesin keputusan akselerasi otomatis multi-koneksi.

Clean-room implementation (MIT © 2026 STAR Corps Bks). Parity perilaku dengan
GHD3 `features/http_pack/task.py::_autoSpeedUp`, sebagai state machine murni
(clock di-inject supaya bisa dites tanpa tidur):

1. Kumpulkan `HISTORY_SIZE` sampel kecepatan; kurang dari itu → WAIT.
2. Sampel tidak stabil (deviasi > `MAX_DEVIATION`) → WAIT (jangan akselerasi
   saat koneksi sedang "bernafas").
3. Stabil + belum ada jendela evaluasi → ADD_WORKERS (caller melakukan
   `ACCEL_SPLITS`× split_slowest) — catat baseline awal.
4. Jendela evaluasi `COOLDOWN_SECONDS`: sampel dalam window → WAIT.
5. Lewat window: hitung workerRatio vs speedRatio.
   - workerRatio <= 0 (subworker baru DITOLAK semua) ATAU
     speedRatio < `EFFECTIVENESS_FACTOR` × workerRatio
     → DISABLE (permanen — akselerasi terbukti tidak efektif).
   - else → CONTINUE (siklus boleh berlanjut, baseline dicatat ulang).
"""

from __future__ import annotations

from enum import Enum
from typing import Callable

ACCEL_SPLITS = 4
COOLDOWN_SECONDS = 5.0
MAX_DEVIATION = 0.15
HISTORY_SIZE = 5
EFFECTIVENESS_FACTOR = 0.8


class Action(Enum):
    WAIT = "wait"
    ADD_WORKERS = "add_workers"
    DISABLE = "disable"
    CONTINUE = "continue"


class AutoAccel:
    def __init__(
        self,
        *,
        now: Callable[[], float],
        initial_workers: int | None = None,
    ):
        self._now = now
        self._history: list[float] = []
        self._disabled = False
        self._check_time: float | None = None
        self._initial_workers = initial_workers or 0
        self._initial_speed = 0.0

    @property
    def disabled(self) -> bool:
        return self._disabled

    def record(self, speed: float, current_workers: int) -> Action:
        """Catat satu sampel kecepatan (byte/detik) + jumlah subworker saat ini."""
        if self._disabled:
            return Action.WAIT

        self._history.append(float(speed))
        if len(self._history) > HISTORY_SIZE:
            self._history.pop(0)
        if len(self._history) < HISTORY_SIZE:
            return Action.WAIT

        avg = sum(self._history) / len(self._history)
        deviation = (max(self._history) - min(self._history)) / avg if avg > 0 else 1.0
        if deviation > MAX_DEVIATION:
            return Action.WAIT

        now = self._now()

        if self._check_time is None:
            # pemicu pertama: catat baseline, minta tambah subworker
            self._initial_workers = current_workers or self._initial_workers
            self._initial_speed = avg
            self._check_time = now
            return Action.ADD_WORKERS

        if now - self._check_time <= COOLDOWN_SECONDS:
            return Action.WAIT

        # jendela evaluasi selesai — akselerasi efektif?
        if self._initial_workers <= 0 or self._initial_speed <= 0:
            self._disabled = True
            return Action.DISABLE

        worker_ratio = (current_workers - self._initial_workers) / self._initial_workers
        speed_ratio = (avg - self._initial_speed) / self._initial_speed

        if worker_ratio <= 0 or speed_ratio < EFFECTIVENESS_FACTOR * worker_ratio:
            self._disabled = True
            return Action.DISABLE

        self._check_time = None  # reset → siklus berikutnya boleh memicu lagi
        return Action.CONTINUE
