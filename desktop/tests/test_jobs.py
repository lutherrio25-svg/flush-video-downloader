"""Test JobManager (core/jobs.py) — alur status, konkurensi, pause/resume, state."""

from __future__ import annotations

import asyncio
import tempfile
import threading
import time
import unittest
from pathlib import Path

from core.jobs import JobError, JobManager


class FakeRunner:
    """Runner tiruan: progres bertahap lalu sukses/gagal."""

    def __init__(self, *, steps: int = 4, step_sleep: float = 0.05,
                 fail: bool = False, gate: threading.Event | None = None,
                 total: int = 1000) -> None:
        self.steps, self.step_sleep, self.fail = steps, step_sleep, fail
        self.gate = gate
        self.total = total
        self.calls: list[str] = []

    async def __call__(self, job, on_progress):
        self.calls.append(job.gid)
        for i in range(self.steps):
            if self.gate is not None:
                self.gate.wait(timeout=30)  # blokir sampai test membuka
            await asyncio.sleep(self.step_sleep)
            on_progress(int((i + 1) * self.total / self.steps), self.total, 50.0)
        if self.fail:
            raise RuntimeError("unduhan gagal")
        return Path(job.dest_dir) / (job.name or "out.bin")


class TestJobManager(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.out = Path(self.dir.name)

    def tearDown(self):
        self.dir.cleanup()

    def _manager(self, runner, **kw) -> JobManager:
        m = JobManager(default_dir=self.out, runner=runner,
                       state_path=self.out / "jobs.json", **kw)
        m.start()
        self.addCleanup(m.stop)
        return m

    @staticmethod
    def _wait_status(m: JobManager, gid: str, status: str, timeout: float = 10.0):
        deadline = time.time() + timeout
        while time.time() < deadline:
            job = m.get(gid)
            if job is not None and job.status == status:
                return job
            time.sleep(0.02)
        raise AssertionError(f"status {status!r} tidak tercapai untuk {gid} "
                             f"(akhir: {m.get(gid) and m.get(gid).status})")

    def test_submit_completes(self):
        runner = FakeRunner()
        m = self._manager(runner)
        gid = m.submit("https://x/a.zip", name="a.zip")
        job = self._wait_status(m, gid, "complete")
        self.assertEqual(job.result_path, str(self.out / "a.zip"))
        self.assertEqual(job.completed_bytes, 1000)
        self.assertEqual(runner.calls, [gid])

    def test_error_path(self):
        m = self._manager(FakeRunner(fail=True))
        gid = m.submit("https://x/b")
        job = self._wait_status(m, gid, "error")
        self.assertIn("gagal", job.error)

    def test_concurrency_cap(self):
        runner = FakeRunner(steps=1, step_sleep=0.4)
        m = self._manager(runner, max_active=2)
        gids = [m.submit(f"https://x/{i}") for i in range(3)]
        time.sleep(0.15)
        c = m.counts()
        self.assertEqual(c["active"], 2)
        self.assertEqual(c["waiting"], 1)
        for gid in gids:
            self._wait_status(m, gid, "complete")
        self.assertEqual(len(runner.calls), 3)

    def test_pause_resume(self):
        runner = FakeRunner(steps=10, step_sleep=0.1)
        m = self._manager(runner)
        gid = m.submit("https://x/c")
        time.sleep(0.15)
        self.assertTrue(m.pause(gid))
        job = self._wait_status(m, gid, "paused")
        done_at_pause = job.completed_bytes
        time.sleep(0.2)
        self.assertLessEqual(m.get(gid).completed_bytes, done_at_pause)  # berhenti
        self.assertTrue(m.unpause(gid))
        self._wait_status(m, gid, "complete")

    def test_remove_active(self):
        m = self._manager(FakeRunner(steps=10, step_sleep=0.1))
        gid = m.submit("https://x/d")
        time.sleep(0.1)
        self.assertTrue(m.remove(gid))
        self.assertIsNone(m.get(gid))  # hilang dari daftar
        with self.assertRaises(JobError):
            m.remove(gid)  # sudah tidak ada

    def test_remove_final_job(self):
        """Job SELESAI harus bisa dihapus dari log (dulu: return False → nyangkut)."""
        m = self._manager(FakeRunner(steps=1, step_sleep=0.01))
        gid = m.submit("https://x/done.zip", name="done.zip")
        self._wait_status(m, gid, "complete")
        self.assertTrue(m.remove(gid))
        self.assertEqual(m.snapshot(), [])

    def test_unknown_gid(self):
        m = self._manager(FakeRunner())
        with self.assertRaises(JobError):
            m.pause("gidadalah")
        with self.assertRaises(JobError):
            m.remove("gidadalah")

    def test_stream_uses_stream_runner(self):
        file_runner = FakeRunner()
        stream_runner = FakeRunner()
        m = self._manager(file_runner, stream_runner=stream_runner)
        gid = m.submit("https://x/v.m3u8", kind="stream")
        self._wait_status(m, gid, "complete")
        self.assertEqual(stream_runner.calls, [gid])
        self.assertEqual(file_runner.calls, [])

    def test_state_persistence_reload(self):
        gate = threading.Event()  # belum dibuka → job 1 tetap hidup
        runner = FakeRunner(steps=1, step_sleep=0.05, gate=gate)
        m = self._manager(runner)
        gid1 = m.submit("https://x/1")
        time.sleep(0.15)  # job 1 aktif
        gid2 = m.submit("https://x/2")  # menunggu (max_active=1)
        m2 = JobManager(default_dir=self.out, runner=FakeRunner(),
                        state_path=self.out / "jobs.json", max_active=1)
        m.stop(save=True)
        m2.start()
        self.addCleanup(m2.stop)
        self.assertEqual(m2.get(gid1).status, "paused")  # tidak lanjut otomatis
        self.assertEqual(m2.get(gid2).status, "paused")

    def test_snapshot_thread_safety(self):
        m = self._manager(FakeRunner())
        m.submit("https://x/1")
        rows: list = []
        t = threading.Thread(target=lambda: rows.extend(m.snapshot()))
        t.start()
        t.join(timeout=5)
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["url"], "https://x/1")


if __name__ == "__main__":
    unittest.main()
