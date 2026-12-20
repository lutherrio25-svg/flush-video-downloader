"""Jendela utama skin Fluent (ala app acuan): daftar tugas live + kontrol."""

from __future__ import annotations

import os
import threading
from pathlib import Path

from PySide6.QtCore import QItemSelectionModel, Qt, QTimer, QUrl, Signal
from PySide6.QtGui import QAction, QDesktopServices, QGuiApplication
from PySide6.QtWidgets import (
    QButtonGroup, QFileDialog, QHBoxLayout, QMainWindow, QMenu, QMessageBox,
    QStyle, QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget,
)
from qfluentwidgets import (
    BodyLabel, CardWidget, FluentWindow, InfoBar, InfoBarPosition,
    PrimaryPushButton, PushButton, SubtitleLabel, Theme, setTheme,
    setThemeColor,
)

from core import extinstall, settings
from core.bridge_ws import BridgeWsServer, load_or_create_token
from core.jobs import JobError, JobManager
from core.update import CheckResult, check_for_update
from core.version import __version__
from gui.add_dialog import AddDialog, SourceDialog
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

        # --- strip tab folder tujuan: sekali klik ganti folder unduhan ---
        self.folder_group = QButtonGroup(self)
        self.folder_group.setExclusive(True)
        self.folder_group.buttonClicked.connect(self._on_folder_tab)
        self._folder_tabs: dict[str, PushButton] = {}
        self.folder_tabs = QHBoxLayout()
        self.folder_tabs.setSpacing(6)
        self.btn_add_folder = PushButton("+ Folder", self)
        self.btn_add_folder.setToolTip("Tambah folder tujuan ke tab")
        self.btn_add_folder.clicked.connect(self.on_add_folder)
        folderbar = QHBoxLayout()
        folderbar.setSpacing(8)
        folderbar.addWidget(BodyLabel("Folder tujuan:", self))
        folderbar.addLayout(self.folder_tabs, 1)
        folderbar.addWidget(self.btn_add_folder)

        self.table = QTableWidget(0, len(COLS), self)
        self.table.setHorizontalHeaderLabels(COLS)
        self.table.setSelectionBehavior(QTableWidget.SelectRows)
        self.table.setSelectionMode(QTableWidget.ExtendedSelection)  # multi-select (Ctrl/Shift) → hapus massal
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
        root.addLayout(folderbar)
        root.addWidget(card, 1)
        root.addLayout(footer)

        # isi tab dari preferensi + folder default, lalu tandai folder aktif
        for p in settings.get_folders(self.manager.default_dir):
            self._ensure_folder_tab(p)
        self._select_folder_tab(settings.get_last_dir(self.manager.default_dir))

    # ------------------------------------------------------- tab folder tujuan
    @staticmethod
    def _norm(path: str) -> str:
        return str(Path(path).resolve())

    def _ensure_folder_tab(self, path: str) -> None:
        key = self._norm(path)
        if key in self._folder_tabs:
            return
        btn = PushButton(key.replace("\\", "/"), self)
        btn.setCheckable(True)
        btn.setToolTip(key)
        btn.setProperty("flushFolder", key)
        btn.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        btn.customContextMenuRequested.connect(
            lambda pos, b=btn: self._folder_tab_menu(b, pos))
        self._folder_tabs[key] = btn
        self.folder_group.addButton(btn)
        self.folder_tabs.addWidget(btn)

    def _select_folder_tab(self, path: str) -> None:
        self._ensure_folder_tab(path)
        self._folder_tabs[self._norm(path)].setChecked(True)

    def _on_folder_tab(self, btn) -> None:
        if not btn.isChecked():
            return
        path = btn.property("flushFolder")
        if path:
            settings.set_last_dir(str(path))

    def on_add_folder(self) -> None:
        start = settings.get_last_dir(self.manager.default_dir)
        path = QFileDialog.getExistingDirectory(self, "Pilih folder tujuan", start)
        if not path:
            return
        key = self._norm(path)
        settings.add_folder(key)
        self._select_folder_tab(key)
        settings.set_last_dir(key)

    def _folder_tab_menu(self, btn, pos) -> None:
        menu = QMenu(self)
        close = menu.addAction("Tutup tab")
        if menu.exec(btn.mapToGlobal(pos)) is not close:
            return
        path = str(btn.property("flushFolder") or "")
        settings.remove_folder(path)
        was_active = btn.isChecked()
        self.folder_tabs.removeWidget(btn)
        self.folder_group.removeButton(btn)
        self._folder_tabs.pop(path, None)
        btn.deleteLater()
        if was_active:
            fallback = self._norm(self.manager.default_dir)
            self._select_folder_tab(fallback)
            settings.set_last_dir(fallback)


class MainWindow(FluentWindow):
    update_checked = Signal(object)  # (CheckResult, manual) — antre ke thread GUI

    def __init__(self, manager: JobManager, *, rpc_port: int | None = None,
                 ws_port: int = 6801) -> None:
        setTheme(Theme.AUTO)  # ikut tema sistem (gelap/terang)
        setThemeColor(BRAND_ACCENT)  # aksen oranye FLUSH
        super().__init__()
        self.manager = manager
        self.rpc_port = rpc_port
        # bridge WebSocket persisten untuk ekstensi (pairing token per-PC);
        # port terpakai → app tetap jalan tanpa bridge (bukan error fatal)
        try:
            self.bridge = BridgeWsServer(manager, token=load_or_create_token(),
                                         port=ws_port)
            self.bridge.start()
        except OSError:
            self.bridge = None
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
        self.page.btn_remove.clicked.connect(self.on_remove)

        self.timer = QTimer(self)
        self.timer.timeout.connect(self.refresh)
        self.timer.start(300)
        self.refresh()

        # cek update: otomatis 3 dtk setelah start, manual via tombol, ulang 24 jam
        self._checking_update = False
        self.update_checked.connect(self._on_update_result)
        self.page.btn_info.clicked.connect(self._show_info)
        QTimer.singleShot(3000, lambda: self.on_check_update(manual=False))
        QTimer.singleShot(6000, self._maybe_notice_extension)
        self._update_timer = QTimer(self)
        self._update_timer.timeout.connect(lambda: self.on_check_update(manual=False))
        self._update_timer.start(24 * 60 * 60 * 1000)

    def closeEvent(self, event) -> None:  # noqa: N802 — nama API Qt
        # tombol X = tutup jendela SEKALIGUS matikan proses (bukan sembunyi
        # ke tray); progres unduh aman — record resume .dcr + dc-jobs.json
        # tersimpan, jadi bisa dilanjut saat app dibuka lagi
        self.timer.stop()
        self._update_timer.stop()
        if self.bridge is not None:
            self.bridge.stop()
        event.accept()
        app = QGuiApplication.instance()
        if app is not None:
            app.quit()

    def resizeEvent(self, e) -> None:  # noqa: N802 — nama API Qt
        # nav dibuang → title bar penuh (FluentWindow sendiri pakai offset 46 px
        # khusus sidebar nav; tanpa nav jadinya cuma geser aneh)
        self.titleBar.move(0, 0)
        self.titleBar.resize(self.width(), self.titleBar.height())

    # ------------------------------------------------- info (footer)
    def _build_info_menu(self) -> QMenu:
        """Menu Info: versi + © STAR Corps Bks + bridge ekstensi + Pasang Ekstensi + Cek Update."""
        menu = QMenu(self.page.btn_info)
        for line in (f"{BRAND_NAME} v{__version__}",
                     "© 2026 STAR Corps Bks"):
            item = menu.addAction(line)
            item.setEnabled(False)
        menu.addSeparator()
        if self.bridge is not None:
            status = menu.addAction(
                f"Bridge ekstensi: ws://127.0.0.1:{self.bridge.port}"
                f" ({self.bridge.clients} terhubung)")
            status.setEnabled(False)
            copy = menu.addAction("Salin Token Bridge")
            copy.triggered.connect(self._copy_bridge_token)
        install_ext = menu.addAction("Pasang Ekstensi Chrome")
        install_ext.triggered.connect(self._install_extension_guide)
        menu.addSeparator()
        check = menu.addAction("Cek Update")
        check.triggered.connect(lambda: self.on_check_update(manual=True))
        return menu

    def _copy_bridge_token(self) -> None:
        QGuiApplication.clipboard().setText(self.bridge.token)
        self._notify("Bridge Ekstensi",
                     "Token pairing disalin — tempel di popup ekstensi.",
                     duration=3000)

    def _install_extension_guide(self) -> None:
        """Buka chrome://extensions + folder ekstensi terbundel, lalu tunjukkan langkahnya."""
        ext = extinstall.extension_dir()
        ok_page = extinstall.open_extension_page()
        ok_dir = ext is not None and extinstall.open_folder(ext)
        steps = " ".join(f"{i}. {s}"
                         for i, s in enumerate(extinstall.guide_steps(), 1))
        detail = (f"Chrome & folder ekstensi sudah dibuka. {steps}"
                  if ok_page and ok_dir
                  else f"Folder ekstensi: {ext or 'tidak ditemukan'}. {steps}")
        self._notify("Pasang Ekstensi", detail, duration=9000)

    def _maybe_notice_extension(self) -> None:
        """Sekali saja: ingatkan pasang ekstensi saat belum ada yang terhubung."""
        if extinstall.guide_shown():
            return
        extinstall.mark_guide_shown()
        if self.bridge is not None and self.bridge.clients > 0:
            return
        self._notify("Ekstensi Chrome",
                     "Belum ada ekstensi yang terhubung — deteksi video dari browser "
                     "butuh ekstensi. Menu Info → Pasang Ekstensi Chrome.",
                     duration=8000)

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
        dialog = AddDialog(self, default_dir=settings.get_last_dir(self.manager.default_dir))
        if dialog.exec() != AddDialog.Accepted:
            return
        v = dialog.values()
        if not v["url"]:
            return
        self._submit_resolved(v, picker=True)

    # ------------------------------------------------------- submit + resolve

    def _submit_job(self, url: str, v: dict, *, kind: str | None = None,
                    referer: str | None = None) -> bool:
        headers = {"Referer": referer} if referer else None
        try:
            self.manager.submit(url, dest_dir=v["dest_dir"], name=v["name"],
                                kind=kind or v["kind"], headers=headers)
        except JobError as e:
            QMessageBox.warning(self, "Gagal", str(e))
            return False
        settings.set_last_dir(v["dest_dir"])
        self.page._select_folder_tab(v["dest_dir"])
        self.refresh()
        return True

    def _submit_resolved(self, v: dict, *, picker: bool) -> None:
        """Submit dengan resolve halaman webhost (GUI tidak freeze).

        URL media langsung → submit apa adanya. URL halaman → scan di thread
        background + poll via QTimer; kalau beberapa sumber dan `picker`,
        user memilih lewat SourceDialog (paritas popup ekstensi).
        """
        from core.resolve import is_direct_media, job_kind_for, pick_best, resolve_sync

        url = v["url"]
        if is_direct_media(url):
            self._submit_job(url, v)
            return

        self._notify("Memindai halaman…", url, duration=2500)
        box: dict = {}

        def work() -> None:
            try:
                box["sources"] = resolve_sync(url)
            except Exception as e:  # noqa: BLE001 — ditampilkan, fallback
                box["error"] = e
            finally:
                box["done"] = True

        threading.Thread(target=work, daemon=True).start()

        def poll() -> None:
            if not box.get("done"):
                QTimer.singleShot(150, poll)
                return
            sources = box.get("sources")
            if sources is None:
                self._notify("Resolve gagal", str(box.get("error")), kind="warn")
                self._submit_job(url, v)  # fallback: URL apa adanya
                return
            if not sources:
                self._notify("Tidak terdeteksi",
                             "tidak ada sumber media — pakai URL apa adanya",
                             kind="warn")
                self._submit_job(url, v)
                return
            best = pick_best(sources) or sources[0]
            if picker and len(sources) > 1:
                dlg = SourceDialog(sources, self)
                if dlg.exec() != SourceDialog.Accepted:
                    return
                best = dlg.chosen() or best
            self._submit_job(best["url"], v, kind=job_kind_for(best), referer=url)
            self._notify("Sumber terdeteksi",
                         f"{best.get('label') or best.get('url')} "
                         f"({best.get('kind', '?')})",
                         kind="update")

        QTimer.singleShot(0, poll)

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

    def on_remove(self) -> None:
        """Hapus SEMUA baris terpilih dari daftar (multiple-select delete)."""
        gids = self._selected_gids()
        if not gids:
            return
        self._per_selected("remove")
        self._notify("Dihapus", f"{len(gids)} entri dihapus dari daftar")

    # ------------------------------------------------------------------ tambah cepat

    def add_url(self, url: str) -> str | None:
        """Tambah URL cepat (drag-drop / forward) — resolve + jenis otomatis.

        URL halaman webhost di-resolve (sync — batch drag-drop kecil, kontrak
        return gid tetap); URL media langsung langsung di-submit tanpa jaringan.
        """
        from core.resolve import (ResolveError, is_direct_media, job_kind_for,
                                  pick_best, resolve_sync)

        if not url.startswith(("http://", "https://")):
            return None  # sementara hanya http(s); protokol lain menyusul
        headers: dict[str, str] | None = None
        low = url.lower().split("?")[0]
        kind = "stream" if low.endswith((".m3u8", ".mpd")) else "file"
        if not is_direct_media(url):
            QGuiApplication.setOverrideCursor(Qt.WaitCursor)
            try:
                sources = resolve_sync(url)
            except ResolveError as e:
                self._notify("Resolve gagal", str(e), kind="warn")
                sources = []
            finally:
                QGuiApplication.restoreOverrideCursor()
            if sources:
                best = pick_best(sources) or sources[0]
                headers = {"Referer": url}
                url = best["url"]
                kind = job_kind_for(best)
        try:
            return self.manager.submit(url, dest_dir=settings.get_last_dir(self.manager.default_dir),
                                       kind=kind, headers=headers)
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
            self.on_remove()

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
            if job["gid"] in selected:  # pulihkan multi-select setelah rebuild tabel
                self.table.selectionModel().select(
                    self.table.model().index(r, 0),
                    QItemSelectionModel.Select | QItemSelectionModel.Rows,
                )

        counts = self.manager.counts()
        port_txt = f" | RPC :{self.rpc_port}" if self.rpc_port else ""
        self.status.setText(
            f"aktif {counts['active']} · menunggu {counts['waiting']} · "
            f"selesai {counts['complete']} · gagal {counts['error']}{port_txt} | "
            f"{fmt_speed(self.manager.total_speed())}"
        )
