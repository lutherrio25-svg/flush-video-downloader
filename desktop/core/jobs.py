"""Manajer tugas unduh (job queue) (MIT © 2026 STAR Corps Bks).

API luar penuh sinkron + thread-safe (dipakai GUI, RPC, bridge); eksekusi
unduh berjalan di satu thread asyncio milik manager sendiri. Runner
di-inject (async callable `(job, on_progress) -> Path`) supaya bisa diuji
tanpa jaringan; produksi = runner engine (file) + runner N_m3u8DL-RE (stream).

Status (alur aria2): waiting → active → complete | error;
pause/unpause/remove meniru aria2. Progres tidak pernah dihapus: pause pada
tugas aktif membatalkan task TAPI record resume engine tersimpan.
"""

from __future__ import annotations

import asyncio
import json
import os
import threading
import time
import uuid
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any, Awaitable, Callable

STATUSES = ("waiting", "active", "paused", "complete", "error", "removed")
FINAL_STATUSES = ("complete", "error", "removed")


class JobError(RuntimeError):
    """Operasi job tidak valid (gid tak dikenal, dsb)."""


@dataclass
class Job:
    gid: str
    url: str
    dest_dir: str
    name: str | None = None
    kind: str = "file"  # file | stream
    headers: dict[str, str] = field(default_factory=dict)
    status: str = "waiting"
    total_bytes: int | None = None
    completed_bytes: int = 0
    speed_bps: float = 0.0
    error: str | None = None
    result_path: str | None = None
    created_at: float = field(default_factory=time.time)

    def copy(self) -> "Job":
        return Job(**asdict(self))


# runner: async (job, on_progress(received, total, speed)) -> Path
Runner = Callable[[Job, Callable[[int, int | None, float], None]], Awaitable[Path]]


class JobManager:
    def __init__(
        self,
        *,
        default_dir: str | os.PathLike,
        runner: Runner,
        stream_runner: Runner | None = None,
        max_active: int = 3,
        state_path: str | os.PathLike | None = None,
    ) -> None:
        self.default_dir = str(default_dir)
        self._runner = runner
        self._stream_runner = stream_runner or runner
        self.max_active = max_active
        self.state_path = Path(state_path) if state_path else None

        self._jobs: dict[str, Job] = {}
        self._tasks: dict[str, asyncio.Task] = {}
        self._lock = threading.RLock()
        self._loop: asyncio.AbstractEventLoop | None = None
        self._thread: threading.Thread | None = None
        self._stop_evt: asyncio.Event | None = None

    # ------------------------------------------------------------- lifecycle

    def start(self) -> None:
        if self._thread is not None:
            return
        started = threading.Event()
        self._thread = threading.Thread(target=self._thread_main, args=(started,), daemon=True)
        self._thread.start()
        started.wait(timeout=10)
        with self._lock:
            self.load_state()

    def stop(self, *, save: bool = True) -> None:
        loop, thread = self._loop, self._thread
        if loop is not None and self._stop_evt is not None:
            loop.call_soon_threadsafe(self._stop_evt.set)
        if thread is not None:
            thread.join(timeout=10)
        self._thread = None
        self._loop = None
        if save:
            with self._lock:
                self.save_state()

    def _thread_main(self, started: threading.Event) -> None:
        asyncio.run(self._main(started))

    async def _main(self, started: threading.Event) -> None:
        self._loop = asyncio.get_running_loop()
        self._stop_evt = asyncio.Event()
        started.set()
        self._schedule()
        await self._stop_evt.wait()
        for task in list(self._tasks.values()):
            task.cancel()
        if self._tasks:
            await asyncio.gather(*self._tasks.values(), return_exceptions=True)

    # ------------------------------------------------------------- publik (thread-safe)

    def submit(
        self,
        url: str,
        *,
        dest_dir: str | os.PathLike | None = None,
        name: str | None = None,
        kind: str = "file",
        headers: dict[str, str] | None = None,
    ) -> str:
        if kind not in ("file", "stream"):
            raise JobError(f"kind tidak dikenal: {kind!r}")
        job = Job(
            gid=uuid.uuid4().hex[:16],
            url=url,
            dest_dir=str(dest_dir or self.default_dir),
            name=name,
            kind=kind,
            headers=dict(headers or {}),
        )
        with self._lock:
            self._jobs[job.gid] = job
            self.save_state()
        self._threadsafe(self._schedule)
        return job.gid

    def pause(self, gid: str) -> bool:
        with self._lock:
            job = self._jobs.get(gid)
            if job is None:
                raise JobError(f"GID tidak ditemukan: {gid}")
            if job.status in FINAL_STATUSES or job.status == "paused":
                return False
            job.status = "paused"
            job.speed_bps = 0.0
            self.save_state()
        self._threadsafe(lambda: self._cancel_task(gid))
        return True

    def unpause(self, gid: str) -> bool:
        with self._lock:
            job = self._jobs.get(gid)
            if job is None:
                raise JobError(f"GID tidak ditemukan: {gid}")
            if job.status != "paused":
                return False
            job.status = "waiting"
            self.save_state()
        self._threadsafe(self._schedule)
        return True

    def remove(self, gid: str) -> bool:
        """Hapus entri dari daftar — status apa pun (multi-select delete di UI).

        Job aktif dibatalkan; entri hilang dari snapshot & state file.
        """
        with self._lock:
            if gid not in self._jobs:
                raise JobError(f"GID tidak ditemukan: {gid}")
            self._jobs.pop(gid)
            self.save_state()
        self._threadsafe(lambda: self._cancel_task(gid))
        return True

    def get(self, gid: str) -> Job | None:
        with self._lock:
            job = self._jobs.get(gid)
            return job.copy() if job else None

    def snapshot(self) -> list[dict[str, Any]]:
        with self._lock:
            return [asdict(j) for j in self._jobs.values()]

    def counts(self) -> dict[str, int]:
        with self._lock:
            out = {s: 0 for s in STATUSES}
            for j in self._jobs.values():
                out[j.status] += 1
            return out

    def total_speed(self) -> float:
        with self._lock:
            return sum(j.speed_bps for j in self._jobs.values() if j.status == "active")

    # ------------------------------------------------------------- persistensi

    def save_state(self) -> None:
        if self.state_path is None:
            return
        data = [asdict(j) for j in self._jobs.values()]
        tmp = self.state_path.with_suffix(".tmp")
        try:
            self.state_path.parent.mkdir(parents=True, exist_ok=True)
            tmp.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
            os.replace(tmp, self.state_path)
        except OSError:
            pass  # best-effort: direktori bisa hilang saat shutdown/teardown

    def load_state(self) -> None:
        if self.state_path is None or not self.state_path.is_file():
            return
        try:
            data = json.loads(self.state_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return
        for row in data:
            try:
                job = Job(**{k: row[k] for k in row if k in Job.__dataclass_fields__})
            except (TypeError, KeyError):
                continue
            if job.status == "removed":  # tombstone versi lama — jangan tampilkan lagi
                continue
            if job.status in ("waiting", "active"):  # aman: jangan lanjut otomatis
                job.status = "paused"
            job.speed_bps = 0.0
            self._jobs[job.gid] = job

    # ------------------------------------------------------------- internal (loop thread)

    def _threadsafe(self, fn: Callable[[], None]) -> None:
        loop = self._loop
        if loop is None or not loop.is_running():
            return
        loop.call_soon_threadsafe(fn)

    def _cancel_task(self, gid: str) -> None:
        task = self._tasks.get(gid)
        if task is not None and not task.done():
            task.cancel()

    def _schedule(self) -> None:
        if self._loop is None:
            return
        with self._lock:
            active = sum(1 for j in self._jobs.values() if j.status == "active")
            waiting = [j.copy() for j in self._jobs.values() if j.status == "waiting"]
        for job in waiting[: max(0, self.max_active - active)]:
            if job.gid not in self._tasks or self._tasks[job.gid].done():
                task = self._loop.create_task(self._run(job))
                self._tasks[job.gid] = task
                task.add_done_callback(lambda t, gid=job.gid: self._on_done(gid, t))
                with self._lock:
                    live = self._jobs.get(job.gid)
                    if live is not None and live.status == "waiting":
                        live.status = "active"
                        self.save_state()
                active += 1

    def _on_done(self, gid: str, task: asyncio.Task) -> None:
        self._tasks.pop(gid, None)
        with self._lock:
            job = self._jobs.get(gid)
            if job is not None:
                job.speed_bps = 0.0
                if task.cancelled():
                    if job.status not in FINAL_STATUSES and job.status != "paused":
                        job.status = "paused"
                elif (exc := task.exception()) is not None and job.status == "active":
                    job.status = "error"
                    job.error = f"{type(exc).__name__}: {exc}"
                self.save_state()
        self._schedule()

    async def _run(self, job: Job) -> None:
        def on_progress(received: int, total: int | None, speed: float) -> None:
            with self._lock:
                live = self._jobs.get(job.gid)
                if live is not None and live.status == "active":
                    live.completed_bytes = received
                    if total:
                        live.total_bytes = total
                    live.speed_bps = speed

        runner = self._stream_runner if job.kind == "stream" else self._runner
        path = await runner(job, on_progress)
        with self._lock:
            live = self._jobs.get(job.gid)
            if live is not None and live.status == "active":
                live.status = "complete"
                live.result_path = str(path)
                live.speed_bps = 0.0
                self.save_state()
