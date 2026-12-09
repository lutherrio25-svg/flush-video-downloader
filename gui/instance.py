"""Single-instance + forward antar proses — clean-room (MIT © 2026 STAR Corps Bks).

Pola GHD3 (`app/platform/instance.py`): named pipe per-user via QLocalServer;
proses kedua mengirim JSON `{"argv", "cwd"}` lalu keluar. Instance primer
menerima invokasi (mis. URL baru) dan menjawab reply JSON.

API bebas Qt untuk payload: `SingleInstance(name, on_invocation)` menerima
callable `(payload: dict, reply: Callable[[dict], None])`.
"""

from __future__ import annotations

import getpass
import json
import sys
import time
from typing import Any, Callable

from PySide6.QtCore import QCoreApplication, QObject
from PySide6.QtNetwork import QLocalServer, QLocalSocket

DEFAULT_NAME = f"dc-downloader-{getpass.getuser()}"
CONNECT_TIMEOUT_MS = 1000


def default_instance_name() -> str:
    return DEFAULT_NAME


def forward(payload: dict, *, name: str = DEFAULT_NAME) -> dict | None:
    """Kirim `payload` ke instance primer. None = tidak ada instance hidup."""
    socket = QLocalSocket()
    socket.connectToServer(name)
    if not socket.waitForConnected(CONNECT_TIMEOUT_MS):
        socket.close()
        return None
    socket.write(json.dumps(payload, ensure_ascii=False).encode("utf-8") + b"\n")
    socket.waitForBytesWritten(CONNECT_TIMEOUT_MS)

    # Penting (utamanya in-process): waitForReadyRead HANYA melayani I/O
    # socket klien; event notifier server (terima koneksi → baca → balas) baru
    # berjalan saat event loop penuh. Pump processEvents() selama menunggu.
    app = QCoreApplication.instance()
    deadline = time.monotonic() + CONNECT_TIMEOUT_MS / 1000.0
    data = b""
    while time.monotonic() < deadline:
        if app is not None:
            app.processEvents()
        if socket.bytesAvailable() or socket.waitForReadyRead(20):
            data += bytes(socket.readAll())
            if b"\n" in data:
                break

    reply: dict | None = None
    if data:
        try:
            reply = json.loads(data.split(b"\n", 1)[0].decode("utf-8"))
        except (ValueError, UnicodeDecodeError):
            reply = {"error": "balasan tidak valid"}
    socket.disconnectFromServer()
    return reply


class SingleInstance(QObject):
    """Server named pipe; `acquire()` gagal = instance lain sudah jalan."""

    def __init__(
        self,
        name: str = DEFAULT_NAME,
        on_invocation: Callable[[dict, Callable[[dict], None]], None] | None = None,
        parent=None,
    ) -> None:
        super().__init__(parent)
        self.name = name
        self.on_invocation = on_invocation or (lambda payload, reply: reply({"ok": True}))
        self._server = QLocalServer(self)
        self._server.newConnection.connect(self._on_new_connection)

    def acquire(self) -> bool:
        # Windows: listen() ganda pada pipe nama sama SELALU sukses —
        # deteksi instance hidup dengan probe koneksi dulu.
        probe = QLocalSocket()
        probe.connectToServer(self.name)
        alive = probe.waitForConnected(300)
        probe.disconnectFromServer()
        probe.close()
        if alive:
            return False
        QLocalServer.removeServer(self.name)
        return self._server.listen(self.name)

    def close(self) -> None:
        self._server.close()

    # ------------------------------------------------------------------ internal

    def _on_new_connection(self) -> None:
        socket = self._server.nextPendingConnection()
        if socket is None:
            return
        socket.disconnected.connect(socket.deleteLater)
        socket.readyRead.connect(lambda s=socket: self._read(s))
        if socket.bytesAvailable():  # data bisa sudah tiba sebelum readyRead di-connect
            self._read(socket)

    def _read(self, socket) -> None:
        raw = bytes(socket.readAll()).split(b"\n", 1)[0]
        if not raw:
            return
        try:
            payload: dict[str, Any] = json.loads(raw.decode("utf-8"))
            if not isinstance(payload, dict):
                raise ValueError
        except (ValueError, UnicodeDecodeError):
            payload = {"error": "payload tidak valid"}

        def reply(data: dict) -> None:
            socket.write(json.dumps(data, ensure_ascii=False).encode("utf-8") + b"\n")
            socket.flush()
            # JANGAN disconnectFromServer di sini: putus paksa tepat setelah write
            # bisa membuang buffer yang belum terkirim (Windows). Klien yang menutup.

        try:
            self.on_invocation(payload, reply)
        except Exception as e:  # noqa: BLE001 — balas error, jangan matikan server
            reply({"error": f"{type(e).__name__}: {e}"})
