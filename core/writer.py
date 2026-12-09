"""PositionalWriter — tulis byte di offset tertentu langsung ke file.

Clean-room implementation (MIT © 2026 STAR Corps Bks).

Prinsip "download tanpa merge": subworker byte-range tidak membuat file parsial —
mereka memanggil `write(offset, data)` dan data mendarat tepat di posisinya
(file sudah di-prealokasi penuh). Tidak ada langkah gabung/merge sama sekali.

Desain:
- 1 thread penulis (semua `lseek+write` dari thread tunggal → tidak berebut posisi).
- Batching: tulisan kecil dikumpulkan sampai `flush_threshold` atau diminta flush.
- Backpressure: kalau buffer penuh (`max_buffer`), pemanggil `write()` menunggu.
- FIFO: region yang tumpang tindih → urutan panggilan `write()` yang menang.
- Error disk (OSError) disimpan dan dilempar ulang ke semua pemanggil —
  tidak ada klaim sukses palsu.
"""

from __future__ import annotations

import os
import threading
from collections import deque

MB = 1024 * 1024


class WriterError(RuntimeError):
    """Operasi writer gagal (biasanya error disk dari layer OS)."""

    def __init__(self, reason: str, cause: BaseException | None = None):
        super().__init__(reason)
        self.cause = cause


class PositionalWriter:
    """Writer tulis-posisi batched ke file yang sudah/sedang di-prealokasi."""

    def __init__(
        self,
        path: str | os.PathLike,
        *,
        max_buffer: int = 16 * MB,
        flush_threshold: int = 512 * 1024,
        batch_size: int = 4 * MB,
    ):
        if flush_threshold > max_buffer:
            raise ValueError("flush_threshold tidak boleh > max_buffer")
        self._path = os.fspath(path)
        self._fd = os.open(self._path, os.O_RDWR | getattr(os, "O_BINARY", 0))
        self._max_buffer = max_buffer
        self._flush_threshold = flush_threshold
        self._batch_size = batch_size

        self._cond = threading.Condition()
        self._pending: deque[tuple[int, bytes]] = deque()
        self._buffered = 0
        self._in_flight = 0
        self._want_flush = False
        self._stop = False
        self._closed = False
        self._error: BaseException | None = None

        self._thread = threading.Thread(
            target=self._run, name="dc-writer", daemon=True
        )
        self._thread.start()

    # ------------------------------------------------------------------ setup

    @classmethod
    def create(cls, path: str | os.PathLike, size: int, **kwargs) -> "PositionalWriter":
        """Buat file baru dan prealokasi `size` byte (isi nol) — panggil setelah
        ukuran file remote dikonfirmasi (lihat pitfall GHD #888)."""
        if size < 0:
            raise ValueError("size tidak boleh negatif")
        path = os.fspath(path)
        fd = os.open(
            path,
            os.O_RDWR | os.O_CREAT | os.O_TRUNC | getattr(os, "O_BINARY", 0),
            0o666,
        )
        try:
            os.truncate(fd, size)
        finally:
            os.close(fd)
        return cls(path, **kwargs)

    # ------------------------------------------------------------------ api

    @property
    def buffered_bytes(self) -> int:
        with self._cond:
            return self._buffered

    def write(self, offset: int, data: bytes | bytearray | memoryview) -> None:
        """Antre tulisan `data` di `offset`. Blok kalau buffer penuh (backpressure)."""
        if offset < 0:
            raise ValueError("offset tidak boleh negatif")
        if not isinstance(data, (bytes, bytearray, memoryview)):
            raise TypeError("data harus bytes-like")
        data = bytes(data)
        if not data:
            return

        with self._cond:
            self._raise_if_failed()
            while self._buffered >= self._max_buffer and self._error is None:
                self._cond.wait()
            self._raise_if_failed()
            self._pending.append((offset, data))
            self._buffered += len(data)
            if self._buffered >= self._flush_threshold or self._want_flush:
                self._cond.notify_all()

    def flush(self, *, sync: bool = False) -> None:
        """Tunggu semua tulisan masuk OS. `sync=True` juga fsync (tahan listrik mati)."""
        with self._cond:
            self._raise_if_failed()
            self._want_flush = True
            self._cond.notify_all()
            while (self._pending or self._in_flight) and self._error is None:
                self._cond.wait()
            self._want_flush = False
            err = self._error
        if err is not None:
            raise WriterError(f"flush gagal: {err}", cause=err)
        if sync:
            try:
                os.fsync(self._fd)
            except OSError as e:
                raise WriterError(f"fsync gagal: {e}", cause=e)

    def close(self) -> None:
        """Flush sisa buffer, matikan thread penulis, tutup file. Idempoten."""
        with self._cond:
            if self._closed:
                return
            self._stop = True
            self._cond.notify_all()
        self._thread.join()
        with self._cond:
            self._closed = True
            err = self._error
        try:
            os.close(self._fd)
        except OSError:
            pass
        if err is not None:
            raise WriterError(f"penutupan dengan error: {err}", cause=err)

    def __enter__(self) -> "PositionalWriter":
        return self

    def __exit__(self, *exc) -> None:
        self.close()

    # ------------------------------------------------------------------ worker

    def _raise_if_failed(self) -> None:
        if self._closed:
            raise WriterError("writer sudah ditutup")
        if self._error is not None:
            raise WriterError(f"writer gagal: {self._error}", cause=self._error)

    def _run(self) -> None:
        while True:
            with self._cond:
                while True:
                    if self._error is not None:
                        return
                    ready = self._buffered >= self._flush_threshold or self._want_flush or self._stop
                    if self._pending and ready:
                        break
                    if self._stop and not self._pending:
                        self._cond.notify_all()
                        return
                    self._cond.wait()
                batch: list[tuple[int, bytes]] = []
                n = 0
                while self._pending and n < self._batch_size:
                    item = self._pending.popleft()
                    batch.append(item)
                    n += len(item[1])
                self._in_flight += 1

            try:
                self._write_batch(batch)
            except OSError as e:
                with self._cond:
                    self._error = e
                    self._in_flight -= 1
                    self._cond.notify_all()
                return

            with self._cond:
                self._buffered -= n
                self._in_flight -= 1
                self._cond.notify_all()

    def _write_batch(self, batch: list[tuple[int, bytes]]) -> None:
        """Tulis batch apa adanya (FIFO) — seek per chunk, write penuh."""
        for offset, data in batch:
            os.lseek(self._fd, offset, os.SEEK_SET)
            view = memoryview(data)
            while view:
                written = os.write(self._fd, view)
                view = view[written:]
