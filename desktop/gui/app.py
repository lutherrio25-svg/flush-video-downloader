"""Entry GUI: QApplication + jendela Fluent + tray + RPC/bridge + single-instance.

Splash (`gui/splash.py`) MENUTUPI persiapan nyata — bukan pajangan:
1. muat riwayat unduhan + nyalakan worker (``prepare()``)
2. periksa ketersediaan alat unduh (N_m3u8DL-RE, ffmpeg, ffprobe)
3. nyalakan layanan RPC
4. bangun antarmuka + tray

Progress bar maju per milestone kerja itu; sisa waktu kecil hanya penahan
anti-kedip (``FLUSH_SPLASH_MS`` untuk override saat demo/smoke).
"""

from __future__ import annotations

import os
import sys
from typing import Callable

from PySide6.QtGui import QAction
from PySide6.QtWidgets import QApplication, QMenu, QStyle, QSystemTrayIcon

from core.jobs import JobManager
from core.m3u8dl import find_binary, find_ffmpeg, find_ffprobe
from core.rpc import RpcServer, RpcService
from gui.brand import BRAND_NAME, brand_icon
from gui.instance import SingleInstance, forward
from gui.window import MainWindow


class Tray(QSystemTrayIcon):
    def __init__(self, window: MainWindow) -> None:
        super().__init__(brand_icon(), window)
        self.window = window
        self.setToolTip(BRAND_NAME)

        menu = QMenu()
        open_action = QAction("Buka jendela", menu)
        open_action.triggered.connect(self.show_window)
        quit_action = QAction("Keluar", menu)
        quit_action.triggered.connect(QApplication.quit)
        menu.addAction(open_action)
        menu.addSeparator()
        menu.addAction(quit_action)
        self.setContextMenu(menu)
        self.activated.connect(self._on_activated)

    def _on_activated(self, reason) -> None:
        if reason == QSystemTrayIcon.Trigger:
            self.show_window()

    def show_window(self) -> None:
        self.window.showNormal()
        self.window.raise_()
        self.window.activateWindow()

def _kind_of(url: str) -> str:
    low = url.lower().split("?")[0]
    return "stream" if low.endswith((".m3u8", ".mpd")) else "file"

def _check_tools() -> dict[str, str | None]:
    """Verifikasi alat unduh saat startup — nilai None = alat tak ditemukan."""
    tools: dict[str, str | None] = {}
    try:
        tools["N_m3u8DL-RE"] = str(find_binary())
    except Exception:
        tools["N_m3u8DL-RE"] = None
    tools["ffmpeg"] = find_ffmpeg()
    tools["ffprobe"] = find_ffprobe()
    return tools

def _dispatch_invocation(payload: dict, reply, window, manager: JobManager | None) -> None:
    """Proses invokasi dari instance kedua: tampilkan jendela + submit URL bila ada."""
    new_url = payload.get("url")
    if window is not None:
        # buka app lagi saat sudah berjalan = tampilkan jendela utama
        # (dulu diam-diam tidak muncul apa-apa bila tanpa URL baru)
        window.showNormal()
        window.raise_()
        window.activateWindow()
    if new_url and isinstance(new_url, str) and window is not None and manager is not None:
        from core import settings
        gid = manager.submit(new_url,
                             dest_dir=settings.get_last_dir(manager.default_dir),
                             kind=_kind_of(new_url))
        window.refresh()
        reply({"ok": True, "gid": gid})
    else:
        reply({"ok": True})

def run_gui(prepare: Callable[[], JobManager], *, rpc_port: int = 6800,
            secret: str = "", url: str | None = None) -> int:
    """``prepare() -> JobManager`` (buat + start) dieksekusi di bawah splash.

    Lifecycle manager jadi tanggung jawab fungsi ini (stop setelah event loop).
    """
    from gui.splash import Splash

    app = QApplication.instance() or QApplication(sys.argv)
    app.setApplicationName("flush")
    app.setApplicationDisplayName(BRAND_NAME)
    app.setWindowIcon(brand_icon())
    app.setQuitOnLastWindowClosed(False)

    holder: dict = {"window": None}
    manager: JobManager | None = None

    def handle_invocation(payload: dict, reply) -> None:
        _dispatch_invocation(payload, reply, holder["window"], manager)

    inst = SingleInstance(on_invocation=handle_invocation)
    if not inst.acquire():
        # instance lain sudah jalan → teruskan URL (kalau ada) lalu keluar
        reply = forward({"url": url, "cwd": os.getcwd()})
        if reply is not None:
            print("dc sudah berjalan — permintaan diteruskan ke instance utama")
        else:
            print("dc sudah berjalan, tapi tidak bisa dihubungi", file=sys.stderr)
        return 0

    splash = Splash()
    splash.show()

    # ---- persiapan nyata di bawah splash (progress = milestone kerja) ----
    splash.set_stage(10, "Memuat riwayat unduhan…")
    manager = prepare()

    splash.set_stage(35, "Memeriksa alat unduh…")
    tools = _check_tools()

    splash.set_stage(55, "Menyalakan layanan RPC…")
    server = RpcServer(RpcService(manager, secret=secret), port=rpc_port)
    port = server.start()

    splash.set_stage(75, "Menyiapkan antarmuka…")
    window = MainWindow(manager, rpc_port=port)
    holder["window"] = window

    tray = None
    if QSystemTrayIcon.isSystemTrayAvailable():
        tray = Tray(window)
        tray.show()
        window.tray = tray

    splash.set_stage(100, "Siap")

    splash.hold_min()
    if splash.cancelled:
        server.stop()
        manager.stop()
        inst.close()
        return 0
    window.show()
    splash.finish()

    missing = [name for name, path in tools.items() if not path]
    if missing:
        window._notify("Alat unduh belum lengkap",
                       f"Tidak ditemukan: {', '.join(missing)}",
                       kind="warn", duration=8000)

    code = app.exec()
    server.stop()
    manager.stop()
    inst.close()
    return code
