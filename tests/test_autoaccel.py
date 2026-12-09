"""Test AutoAccel — state machine akselerasi otomatis (clock di-inject).
Jalankan dari root downloader-core:  python -m unittest discover -s tests -t . -v
"""

from __future__ import annotations

import unittest

from core.autoaccel import (
    COOLDOWN_SECONDS,
    HISTORY_SIZE,
    Action,
    AutoAccel,
)


class FakeClock:
    def __init__(self):
        self.t = 1000.0

    def __call__(self) -> float:
        return self.t

    def tick(self, dt: float) -> None:
        self.t += dt


class TestAutoAccel(unittest.TestCase):
    def setUp(self):
        self.clock = FakeClock()
        self.accel = AutoAccel(now=self.clock, initial_workers=8)

    def _feed(self, speed, workers=8, n=1, dt=1.0):
        action = Action.WAIT
        for _ in range(n):
            action = self.accel.record(speed, workers)
            self.clock.tick(dt)
        return action

    def test_needs_full_history(self):
        for i in range(HISTORY_SIZE - 1):
            self.assertEqual(self.accel.record(100.0, 8), Action.WAIT)

    def test_unstable_samples_never_trigger(self):
        speeds = [100.0, 130.0, 100.0, 130.0, 100.0]  # deviasi > 0.15
        for s in speeds:
            self.assertEqual(self.accel.record(s, 8), Action.WAIT)

    def test_stable_triggers_add_workers_once(self):
        for _ in range(HISTORY_SIZE - 1):
            self.assertEqual(self.accel.record(100.0, 8), Action.WAIT)
        self.assertEqual(self.accel.record(100.0, 8), Action.ADD_WORKERS)

    def test_cooldown_waits(self):
        self._feed(100.0, 8, n=HISTORY_SIZE)  # → ADD_WORKERS di sampel terakhir
        for _ in range(3):
            self.assertEqual(self.accel.record(100.0, 12), Action.WAIT)
            self.clock.tick(1.0)  # total < COOLDOWN

    def test_ineffective_acceleration_disables(self):
        self._feed(100.0, 8, n=HISTORY_SIZE)          # trigger
        self.clock.tick(COOLDOWN_SECONDS + 1.0)
        # subworker +50%, speed cuma +5% → 0.05 < 0.8 × 0.5 → DISABLE
        self.assertEqual(self.accel.record(105.0, 12), Action.DISABLE)
        self.assertTrue(self.accel.disabled)

    def test_all_new_ranges_rejected_disables(self):
        self._feed(100.0, 8, n=HISTORY_SIZE)
        self.clock.tick(COOLDOWN_SECONDS + 1.0)
        # 5× 500 stabil → jendela bersih → evaluasi: workerRatio = 0 → DISABLE
        for _ in range(HISTORY_SIZE - 1):
            self.assertEqual(self.accel.record(500.0, 8), Action.WAIT)
        self.assertEqual(self.accel.record(500.0, 8), Action.DISABLE)

    def test_zero_speed_never_triggers(self):
        """Speed 0 terus = koneksi macet — jangan pernah akselerasi (tapi jangan crash)."""
        for _ in range(10):
            self.assertEqual(self.accel.record(0.0, 8), Action.WAIT)
        self.assertFalse(self.accel.disabled)

    def test_effective_acceleration_continues_then_retriggers(self):
        for _ in range(HISTORY_SIZE - 1):
            self.assertEqual(self.accel.record(100.0, 8), Action.WAIT)
        self.assertEqual(self.accel.record(100.0, 8), Action.ADD_WORKERS)
        self.clock.tick(COOLDOWN_SECONDS + 1.0)
        # 5 sampel stabil di 200: 4 pertama menggeser 100 keluar jendela (WAIT),
        # kelima = jendela bersih → evaluasi: speedRatio 1.0 ≥ 0.8 × 0.5 → CONTINUE
        for _ in range(HISTORY_SIZE - 1):
            self.assertEqual(self.accel.record(200.0, 12), Action.WAIT)
        self.assertEqual(self.accel.record(200.0, 12), Action.CONTINUE)
        # jendela sudah stabil di 200 → sampel berikutnya boleh memicu LAGI
        # langsung (parity GHD: tanpa 5 sampel baru — window sudah bersih)
        self.assertEqual(self.accel.record(200.0, 12), Action.ADD_WORKERS)

    def test_disabled_is_terminal(self):
        self._feed(100.0, 8, n=HISTORY_SIZE)
        self.clock.tick(COOLDOWN_SECONDS + 1.0)
        self.accel.record(105.0, 12)  # → DISABLE
        for _ in range(10):
            self.assertEqual(self.accel.record(1000.0, 40), Action.WAIT)

    def test_history_window_slides(self):
        """Sampel lama harus keluar dari jendela — kestabilan dinilai dari 5 terakhir."""
        for _ in range(HISTORY_SIZE - 1):
            self.assertEqual(self.accel.record(100.0, 8), Action.WAIT)
        self.assertEqual(self.accel.record(100.0, 8), Action.ADD_WORKERS)
        self.clock.tick(COOLDOWN_SECONDS + 1.0)
        # satu 200 di antara empat 100 → deviasi tinggi → WAIT (belum evaluasi)
        self.assertEqual(self.accel.record(200.0, 12), Action.WAIT)
        # dorong 100 keluar jendela: total 5×200 → jendela bersih → evaluasi → CONTINUE
        for _ in range(HISTORY_SIZE - 2):
            self.assertEqual(self.accel.record(200.0, 12), Action.WAIT)
        self.assertEqual(self.accel.record(200.0, 12), Action.CONTINUE)


if __name__ == "__main__":
    unittest.main()
