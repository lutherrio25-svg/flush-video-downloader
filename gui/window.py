"""Jendela utama skin Fluent (ala GHD3): daftar tugas live + kontrol."""

from __future__ import annotations

import os
import threading

from PySide6.QtCore import Qt, QTimer, QUrl, Signal
from PySide6.QtGui import QAction, QDesktopServices, QGuiApplication
from PySide6.QtWidgets import (
    QHBoxLayout, QMainWindow, QMenu, QMessageBox, QStyle, QTableWidget,
    QTableWidgetItem, QVBoxLayout, QWidget,
)
from qfluentwidgets import (
    BodyLabel, CardWidget, FluentWindow, InfoBar, InfoBarPosition,
    PrimaryPushButton, PushButton, SubtitleLabel, Theme, setTheme,
    setThemeColor,
)

from core.jobs import JobError, JobManager
from core.update import CheckResult, check_for_update
from core.version import __version__
from gui.add_dialog import AddDialog
from gui.brand import BRAND_ACCENT, BRAND_NAME, brand_icon

STATUS_LABEL = {
    "waiting": "menunggu", "active": "aktif", "paused": "jeda",
    "complete": "selesai", "error": "gagal", "removed": "dihapus",
}
COLS = ("Nama", "Status", "Progres", "Kecepatan", "Ukuran", "Folder")


def fmt_bytes(n: float | None) -> str:
    if not n:
        return "-"
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if n < 1024:
            return f"{n:.1f} {unit}"
        n /= 1024
    return f"{n:.1f} PB"


def fmt_speed(bps: float) -> str:
    return f"{fmt_bytes(bps)}/dtk" if bps > 0 else "-"


class TaskPage(QWidget):
    """Halaman daftar unduhan: header + kartu tabel + ringkasan."""

    def __init__(self, manager: JobManager, parent=None) -> None:
        super().__init__(parent)
        self.setObjectName("taskPage")  # WAJIB setObjectName, jangan atribut
        self.manager = manager

        title = SubtitleLabel("Unduhan", self)
        self.btn_add = PrimaryPushButton("Tambah URL", self)
        self.btn_pause = PushButton("Jeda", self)
        self.btn_resume = PushButton("Lanjut", self)
        self.btn_remove = PushButton("Hapus", self)
        self.btn_info = PushButton("Info", self)  # footer: versi + STAR Corps Bks + Cek Update

        header = QHBoxLayout()
        header.addWidget(title)
        header.addStretch(1)
        for b in (self.btn_add, self.btn_pause, self.btn_resume, self.btn_remove):
            header.addWidget(b)

        self.table = QTableWidget(0, len(COLS), self)
        self.table.setHorizontalHeaderLabels(COLS)
        self.table.setSelectionBehavior(QTableWidget.SelectRows)
        self.table.setEditTriggers(QTableWidget.NoEditTriggers)
        self.table.verticalHeader().setVisible(False)
        self.table.horizontalHeader().setStretchLastSection(True)

        card = CardWidget(self)
        card_layout = QVBoxLayout(card)
        card_layout.setContentsMargins(12, 12, 12, 12)
        card_layout.addWidget(self.table)

        self.status = BodyLabel("siap", self)
        footer = QHBoxLayout()
        footer.addWidget(self.status, 1)
        footer.addWidget(self.btn_info)

        root = QVBoxLayout(self)
        root.setContentsMargins(24, 20, 24, 20)
        root.setSpacing(14)
        root.addLayout(header)
        root.addWidget(card, 1)
        root.addLayout(footer)


class MainWindow(FluentWindow):
    update_checked = Signal(object)  # (CheckResult, manual) — antre ke thread GUI

    def __init__(self, manager: JobManager, *, rpc_port: int | None = None) -> None:
        setTheme(Theme.AUTO)  # ikut tema sistem (gelap/terang)
        setThemeColor(BRAND_ACCENT)  # aksen oranye FLUSH
        super().__init__()
        self.manager = manager
        self.rpc_port = rpc_port
        self.setWindowTitle(BRAND_NAME)
        self.setWindowIcon(brand_icon())
        self.resize(980, 560)

        self.page = TaskPage(manager, self)
        # tanpa sidebar nav (menu cuma berisi "Unduhan" — hanya mengganggu):
        # halaman langsung ke stacked widget, panel nav dibuang total
        self.stackedWidget.addWidget(self.page)
        self._updateStackedBackground()
        self.switchTo(self.page)
        nav = self.navigationInterface
        self.hBoxLayout.removeWidget(nav)
        nav.hide()
        nav.deleteLater()
        self.navigationInterface = None

        # passthrough API (dipakai test + tray)
        self.table = self.page.table
        self.status = self.page.status

        self.setAcceptDrops(True)  # drop URL/file ke jendela → langsung tambah
        self.table.setContextMenuPolicy(Qt.CustomContextMenu)
        self.table.customContextMenuRequested.connect(self._context_menu)

        self.page.btn_add.clicked.connect(self.on_add)
        self.page.btn_pause.clicked.connect(lambda: self._per_selected("pause"))
        self.page.btn_resume.clicked.connect(lambda: self._per_selected("unpause"))
        self.page.btn_remove.clicked.connect(lambda: self._per_selected("remove"))

        self.timer = QTimer(self)
        self.timer.timeout.connect(self.refresh)
        self.timer.start(300)
        self.refresh()

        # cek update: otomatis 3 dtk setelah start, manual via tombol, ulang 24 jam
        self._checking_update = False
        self.update_checked.connect(self._on_update_result)
        self.page.btn_info.clicked.connect(self._show_info)
        QTimer.singleShot(3000, lambda: self.on_check_update(manual=False))
        self._update_timer = QTimer(self)
        self._update_timer.timeout.connect(lambda: self.on_check_update(manual=False))
        self._update_timer.start(24 * 60 * 60 * 1000)

    def closeEvent(self, event) -> None:  # noqa: N802 — nama API Qt
        # hentikan timer supaya tidak menembak widget mati setelah ditutup
        self.timer.stop()
        self._update_timer.stop()
        super().closeEvent(event)

    def resizeEvent(self, e) -> None:  # noqa: N802 — nama API Qt
        # nav dibuang → title bar penuh (FluentWindow sendiri pakai offset 46 px
        # khusus sidebar nav; tanpa nav jadinya cuma geser aneh)
        self.titleBar.move(0, 0)
        self.titleBar.resize(self.width(), self.titleBar.height())

    # ------------------------------------------------- info (footer)
    def _build_info_menu(self) -> QMenu:
        """Menu Info: versi + © STAR Corps Bks + Cek Update."""
        menu = QMenu(self.page.btn_info)
        for line in (f"{BRAND_NAME} v{__version__}",
                     "© 2026 STAR Corps Bks"):
            item = menu.addAction(line)
            item.setEnabled(False)
        menu.addSeparator()
        check = menu.addAction("Cek Update")
        check.triggered.connect(lambda: self.on_check_update(manual=True))
        return menu

    def _show_info(self) -> None:
        menu = self._build_info_menu()
        menu.exec(self.page.btn_info.mapToGlobal(
            self.page.btn_info.rect().bottomLeft()))

    # ----------------------------------------------------------- cek update

    def on_check_update(self, *, manual: bool = False) -> None:
        """Cek repo GitHub di thread latar (jangan blokir UI); hasil via sinyal."""
        if self._checking_update:
            if manual:
                self._notify("Cek Update", "Masih mengecek…", duration=2500)
            return
        self._checking_update = True

        def run() -> None:
            try:
                result = check_for_update(__version__)
            except Exception as exc:  # pragma: no cover — gangguan jaringan aneh
                result = CheckResult(error=str(exc))
            self.update_checked.emit((result, manual))

        threading.Thread(target=run, daemon=True).start()

    def _on_update_result(self, payload) -> None:
        result, manual = payload
        self._checking_update = False
        if result.update:
            # modal ala AVC (bukan banner/opening): overlay gelap + kartu tengah.
            # Dialog mengurus semuanya — update otomatis / fallback halaman rilis.
            from gui.updatedialog import UpdateDialog

            UpdateDialog(result.update, parent=self).exec()
            return
        if not manual:
            return  # cek diam-diam: jangan ganggu kalau belum ada update
        if result.error:
            self._notify("Cek Update", f"Gagal menghubungi repo: {result.error}",
                         kind="warn", duration=5000)
        else:
            latest = f" — repo sudah di v{result.latest}" if result.latest else ""
            self._notify("Cek Update", f"Sudah versi terbaru (v{__version__}){latest}",
                         duration=3500)

    def _notify(self, title: str, content: str, *, kind: str = "info",
                duration: int = 4000):
        fn = {"warn": InfoBar.warning, "update": InfoBar.success}.get(
            kind, InfoBar.info)
        return fn(title, content, parent=self, position=InfoBarPosition.TOP,
                  duration=duration, isClosable=True)

    # ------------------------------------------------------------------ aksi

    def on_add(self) -> None:
        dialog = AddDialog(self, default_dir=self.manager.default_dir)
        if dialog.exec() != AddDialog.Accepted:
            return
        v = dialog.values()
        if not v["url"]:
            return
        try:
            self.manager.submit(v["url"], dest_dir=v["dest_dir"],
                                name=v["name"], kind=v["kind"])
        except JobError as e:
            QMessageBox.warning(self, "Gagal", str(e))
        self.refresh()

    def _selected_gids(self) -> list[str]:
        gids = []
        for index in self.table.selectionModel().selectedRows():
            item = self.table.item(index.row(), 0)
            if item is not None:
                gids.append(item.data(Qt.UserRole))
        return gids

    def _per_selected(self, action: str) -> None:
        for gid in self._selected_gids():
            try:
                getattr(self.manager, action)(gid)
            except JobError:
                pass
        self.refresh()

    # ------------------------------------------------------------------ tambah cepat

    def add_url(self, url: str) -> str | None:
        """Tambah URL cepat (drag-drop / forward) — jenis terdeteksi otomatis."""
        if not url.startswith(("http://", "https://")):
            return None  # sementara hanya http(s); protokol lain menyusul
        low = url.lower().split("?")[0]
        kind = "stream" if low.endswith((".m3u8", ".mpd")) else "file"
        try:
            return self.manager.submit(url, dest_dir=self.manager.default_dir,
                                       kind=kind)
        except JobError:
            return None
        finally:
            self.refresh()

    def dragEnterEvent(self, event) -> None:
        md = event.mimeData()
        if md.hasUrls() or md.hasText():
            event.acceptProposedAction()

    def dropEvent(self, event) -> None:
        md = event.mimeData()
        urls = [u.toString() for u in md.urls()] if md.hasUrls() else [md.text().strip()]
        added = 0
        for u in urls:
            if u.startswith(("http://", "https://")) and self.add_url(u):
                added += 1
        if added:
            event.acceptProposedAction()

    # ------------------------------------------------------------------ context menu

    def _context_menu(self, pos) -> None:
        gids = self._selected_gids()
        if not gids:
            item = self.table.itemAt(pos)
            if item is not None:
                self.table.selectRow(item.row())
                gids = self._selected_gids()
        if not gids:
            return
        jobs = {j["gid"]: j for j in self.manager.snapshot()}
        job = jobs.get(gids[0])

        menu = QMenu(self)
        act_open = QAction("Buka folder", menu)
        act_copy = QAction("Salin URL", menu)
        act_remove = QAction("Hapus dari daftar", menu)
        menu.addAction(act_open)
        menu.addAction(act_copy)
        menu.addSeparator()
        menu.addAction(act_remove)
        chosen = menu.exec(self.table.viewport().mapToGlobal(pos))

        if chosen is act_open and job:
            try:
                os.startfile(job["dest_dir"])
            except OSError:
                pass
        elif chosen is act_copy and job:
            QGuiApplication.clipboard().setText(job["url"])
        elif chosen is act_remove:
            self._per_selected("remove")

    # ------------------------------------------------------------------ refresh

    def refresh(self) -> None:
        rows = self.manager.snapshot()
        selected = set(self._selected_gids())

        self.table.setRowCount(len(rows))
        for r, job in enumerate(rows):
            total = job.get("total_bytes") or 0
            done = job.get("completed_bytes") or 0
            pct = f"{done * 100 // total}%" if total else (
                fmt_bytes(done) if done else "-")
            cells = [
                job.get("name") or job["url"].rsplit("/", 1)[-1] or job["url"],
                STATUS_LABEL.get(job["status"], job["status"]),
                pct,
                fmt_speed(job.get("speed_bps") or 0),
                fmt_bytes(total),
                job["dest_dir"],
            ]
            for c, text in enumerate(cells):
                item = QTableWidgetItem(text)
                if c == 0:
                    item.setData(Qt.UserRole, job["gid"])
                self.table.setItem(r, c, item)
            if job["gid"] in selected:
                self.table.selectRow(r)

        counts = self.manager.counts()
        port_txt = f" | RPC :{self.rpc_port}" if self.rpc_port else ""
        self.status.setText(
            f"aktif {counts['active']} · menunggu {counts['waiting']} · "
            f"selesai {counts['complete']} · gagal {counts['error']}{port_txt} | "
            f"{fmt_speed(self.manager.total_speed())}"
        )

    # ------------------------------------------------------------------ tray

    def closeEvent(self, event) -> None:
        tray = getattr(self, "tray", None)
        if tray is not None and tray.isVisible():
            self.hide()
            tray.showMessage(BRAND_NAME, "Masih berjalan di system tray",
                             brand_icon(), 2000)
            event.ignore()
        else:
            event.accept()
