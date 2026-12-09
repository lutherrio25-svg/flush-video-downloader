"""Dialog update modal ala Any Video Converter (acuan video user 2026-12-09).

Overlay gelap di atas jendela utama + kartu di tengah: pita header berikon,
judul "Ada versi baru vX tersedia.", bagian "Apa yang baru?", lalu tombol
[Ingatkan Nanti] (abu) dan [Update Sekarang] (primer oranye).

"Update Sekarang" = update OTOMATIS: unduh aset installer → verifikasi sha256 →
setup silent upgrade in-place → app relaunch (tanpa install ulang manual).
Build terpasang tanpa aset installer / mode dev → fallback buka halaman rilis.
"""

from __future__ import annotations

import sys
from pathlib import Path

from PySide6.QtCore import Qt, QTimer, QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (QApplication, QDialog, QFrame, QHBoxLayout,
                               QLabel, QProgressBar, QPushButton, QVBoxLayout,
                               QWidget)

from core.update import UpdateInfo
from core.version import __version__
from gui.brand import brand_icon
from gui.updater import UpdateWorker, apply_and_relaunch, can_auto_update

_QSS = """
QFrame#card { background: #ffffff; border: 1px solid #e6e6e6; border-radius: 14px; }
QFrame#band { background: #fff1eb; border-top-left-radius: 14px; border-top-right-radius: 14px; }
QLabel#kicker { font-size: 11px; color: #b4623d; font-weight: 600; }
QLabel#title { font-size: 19px; font-weight: 700; color: #1b1b1b; }
QLabel#sub { font-size: 13px; font-weight: 600; color: #333333; }
QLabel#body { font-size: 12px; color: #555555; }
QLabel#step { font-size: 11px; color: #6b6b6b; }
QProgressBar { background: #e9e9e9; border: none; border-radius: 5px; height: 10px; }
QProgressBar::chunk { background: #ff7a4d; border-radius: 5px; }
QPushButton { font-size: 12px; padding: 8px 18px; border-radius: 8px; }
QPushButton#later { background: #f0f0f0; color: #333333; border: none; }
QPushButton#later:hover { background: #e4e4e4; }
QPushButton#update { background: #ff7a4d; color: #ffffff; border: none; font-weight: 600; }
QPushButton#update:hover { background: #ff8d66; }
QPushButton#x { background: transparent; border: none; color: #9a9a9a; font-size: 14px; }
"""


def plain_notes(text: str) -> str:
    """Rapikan catatan rilis markdown GitHub → teks polos yang enak dibaca.

    `**tebal**`, `*miring*`, `` `kode` ``, `[teks](url)`, heading `#`, dan
    bullet `-`/`*` dikonversi; komentar HTML dibuang. Output = teks biasa
    (bukan rich text) supaya karakter aneh tidak diinterpretasi Qt.
    """
    import re

    out = re.sub(r"<!--.*?-->", "", text, flags=re.DOTALL)          # komentar GH
    out = re.sub(r"\[([^\]]*)\]\(([^)]+)\)",
                 lambda m: m.group(2) if not m.group(1).strip()
                 or m.group(1).strip() == m.group(2) else
                 f"{m.group(1).strip()} ({m.group(2)})", out)       # link
    out = re.sub(r"\*\*(.+?)\*\*", r"\1", out)                      # tebal
    out = re.sub(r"__(.+?)__", r"\1", out)
    out = re.sub(r"`([^`]+)`", r"\1", out)                          # kode inline
    out = re.sub(r"(?m)^#{1,6}\s*", "", out)                        # heading
    out = re.sub(r"(?m)^[*-]\s+", "• ", out)                        # bullet
    out = re.sub(r"\*([^*\n]+)\*", r"\1", out)                      # miring
    out = re.sub(r"\n{3,}", "\n\n", out)                            # rapikan spasi
    return out.strip()


class UpdateDialog(QDialog):
    """Modal di atas jendela induk (dengan overlay gelap seperti AVC)."""

    def __init__(self, update: UpdateInfo, *, parent=None) -> None:
        super().__init__(parent)
        self.update = update
        self.worker: UpdateWorker | None = None
        self._overlay: QWidget | None = None
        self.setModal(True)
        self.setWindowFlags(Qt.FramelessWindowHint | Qt.Dialog)
        self.setAttribute(Qt.WA_TranslucentBackground, True)
        self.setStyleSheet(_QSS)

        card = QFrame(self, objectName="card")
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.addWidget(card)

        lay = QVBoxLayout(card)
        lay.setContentsMargins(24, 18, 24, 20)
        lay.setSpacing(8)

        # pita header berikon + tombol X
        band = QHBoxLayout()
        icon = QLabel(self)
        icon.setPixmap(brand_icon().pixmap(36, 36))
        self.kicker = QLabel("PEMBARUAN PERANGKAT LUNAK", self, objectName="kicker")
        self.btn_x = QPushButton("✕", self, objectName="x")
        self.btn_x.clicked.connect(self.reject)
        band.addWidget(icon)
        band.addWidget(self.kicker)
        band.addStretch(1)
        band.addWidget(self.btn_x)
        lay.addLayout(band)

        self.title = QLabel(
            f"Ada versi baru v{update.version} tersedia.", self, objectName="title")
        self.title.setWordWrap(True)
        lay.addWidget(self.title)

        self.sub = QLabel(
            f"Kamu sekarang v{__version__}  •  sumber: {update.source}",
            self, objectName="body")
        lay.addWidget(self.sub)

        lay.addWidget(QLabel("Apa yang baru?", self, objectName="sub"))

        self.notes = QLabel(self, objectName="body")
        self.notes.setWordWrap(True)
        self.notes.setTextFormat(Qt.PlainText)  # teks polos, bukan rich text
        self.notes.setText(plain_notes(update.notes)
                           or "Perbaikan dan peningkatan. Lihat halaman rilis "
                              "untuk detail lengkap.")
        lay.addWidget(self.notes)

        # progress update otomatis (muncul saat "Update Sekarang" ditekan)
        self.step = QLabel("Mengunduh pembaruan…", self, objectName="step")
        self.bar = QProgressBar(self)
        self.bar.setRange(0, 100)
        self.bar.setValue(0)
        self.step.hide()
        self.bar.hide()
        lay.addWidget(self.step)
        lay.addWidget(self.bar)

        lay.addStretch(1)

        buttons = QHBoxLayout()
        buttons.addStretch(1)
        self.btn_later = QPushButton("Ingatkan Nanti", self, objectName="later")
        self.btn_later.clicked.connect(self.reject)
        self.btn_update = QPushButton("Update Sekarang", self, objectName="update")
        self.btn_update.clicked.connect(self._on_update_clicked)
        buttons.addWidget(self.btn_later)
        buttons.addWidget(self.btn_update)
        lay.addLayout(buttons)

        self.setFixedSize(520, 380)

    # --------------------------------------------------------- update otomatis

    def _on_update_clicked(self) -> None:
        if not can_auto_update(self.update):
            # dev / tanpa aset installer — buka halaman rilis (jalur manual)
            QDesktopServices.openUrl(QUrl(self.update.url))
            self.accept()
            return
        self._start_auto_update()

    def _start_auto_update(self) -> None:
        self.btn_update.setEnabled(False)
        self.btn_later.setEnabled(False)
        self.step.setText("Mengunduh pembaruan…")
        self.step.setStyleSheet("")
        self.step.show()
        self.bar.show()

        self.worker = UpdateWorker(self.update)
        self.worker.progress.connect(self._on_progress)
        self.worker.done.connect(self._on_downloaded)
        self.worker.failed.connect(self._on_failed)
        self.worker.start()

    def _on_progress(self, done: int, total: int) -> None:
        if total > 0:
            self.bar.setValue(int(done * 100 / total))
            self.step.setText(
                f"Mengunduh pembaruan… {done // (1024 * 1024)} / {total // (1024 * 1024)} MB")
        else:
            self.step.setText(f"Mengunduh pembaruan… {done // (1024 * 1024)} MB")

    def _on_downloaded(self, path: str) -> None:
        self.step.setText("Memasang & memulai ulang…")
        self.bar.setValue(100)
        try:
            apply_and_relaunch(Path(path), Path(sys.executable))
        except Exception as exc:  # noqa: BLE001
            self._on_failed(str(exc))
            return
        QTimer.singleShot(800, self._quit_app)

    def _on_failed(self, err: str) -> None:
        self.step.setText(f"Gagal: {err}")
        self.step.setStyleSheet("color: #c0392b;")
        self.btn_update.setEnabled(True)
        self.btn_later.setEnabled(True)

    def _quit_app(self) -> None:
        self.accept()
        app = QApplication.instance()
        if app is not None:
            app.quit()

    # overlay gelap di atas induk (ala AVC) — dipasang saat exec, dilepas selesai

    def exec(self) -> int:  # noqa: A003 — memang menimpa QDialog.exec
        parent = self.parent()
        if parent is not None:
            self._overlay = QWidget(parent)
            self._overlay.setStyleSheet("background: rgba(0, 0, 0, 110);")
            self._overlay.setGeometry(parent.rect())
            self._overlay.show()
            self._overlay.raise_()
        try:
            return super().exec()
        finally:
            if self._overlay is not None:
                self._overlay.deleteLater()
                self._overlay = None
