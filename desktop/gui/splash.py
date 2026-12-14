"""Splash/loading screen ala Any Video Converter (acuan video user 2026-12-09).

Kartu putih tanpa title bar di tengah layar: ikon brand di atas, nama app,
progress bar oranye + teks status, versi di kiri-bawah, tombol "Batal" di
kanan-bawah. Progress bar = milestone persiapan nyata (gui/app.py); durasi
minimum via env ``FLUSH_SPLASH_MS`` (default 2000 ms) hanya penahan anti-kedip.
"""

from __future__ import annotations

import os
import time

from PySide6.QtCore import QElapsedTimer, Qt
from PySide6.QtGui import QGuiApplication
from PySide6.QtWidgets import (QApplication, QFrame, QHBoxLayout, QLabel,
                               QProgressBar, QPushButton, QVBoxLayout, QWidget)

from core.version import __version__
from gui.brand import brand_icon

MIN_MS = int(os.environ.get("FLUSH_SPLASH_MS", "2000") or "2000")

_QSS = """
QFrame#card { background: #ffffff; border: 1px solid #e6e6e6; border-radius: 14px; }
QLabel#title { font-size: 21px; font-weight: 700; color: #1b1b1b; }
QLabel#caption { font-size: 11px; color: #8a8a8a; }
QLabel#status { font-size: 11px; color: #6b6b6b; }
QLabel#ver { font-size: 10px; color: #9a9a9a; }
QProgressBar { background: #e9e9e9; border: none; border-radius: 5px; height: 10px; }
QProgressBar::chunk { background: #ff7a4d; border-radius: 5px; }
QPushButton#cancel { font-size: 11px; color: #6b6b6b; background: transparent;
                     border: none; padding: 4px 10px; }
QPushButton#cancel:hover { color: #1b1b1b; background: #f2f2f2; border-radius: 6px; }
"""


class Splash(QWidget):
    """Loading screen — tampil selama init, ditutup saat jendela utama siap."""

    def __init__(self) -> None:
        super().__init__(None, Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint)
        self.cancelled = False
        self._elapsed = QElapsedTimer()
        self._elapsed.start()
        self.setStyleSheet(_QSS)
        self.setFixedSize(460, 300)

        card = QFrame(self, objectName="card")
        card.setGeometry(0, 0, 460, 300)
        lay = QVBoxLayout(card)
        lay.setContentsMargins(28, 30, 28, 22)
        lay.setSpacing(6)

        icon = QLabel(self)
        icon.setAlignment(Qt.AlignCenter)
        icon.setPixmap(brand_icon().pixmap(64, 64))
        lay.addWidget(icon)

        self.title = QLabel("Flush™ Video Downloader", self, objectName="title")
        self.title.setAlignment(Qt.AlignCenter)
        lay.addWidget(self.title)

        self.caption = QLabel("STAR Corps Bks", self, objectName="caption")
        self.caption.setAlignment(Qt.AlignCenter)
        lay.addWidget(self.caption)

        lay.addStretch(1)

        self.progress = QProgressBar(self)
        self.progress.setRange(0, 100)
        self.progress.setValue(0)
        lay.addWidget(self.progress)

        self.status = QLabel("Memuat…", self, objectName="status")
        lay.addWidget(self.status)

        foot = QHBoxLayout()
        self.ver = QLabel(f"v{__version__}", self, objectName="ver")
        self.btn_cancel = QPushButton("Batal", self, objectName="cancel")
        self.btn_cancel.clicked.connect(self._on_cancel)
        foot.addWidget(self.ver)
        foot.addStretch(1)
        foot.addWidget(self.btn_cancel)
        lay.addLayout(foot)

        screen = QGuiApplication.primaryScreen()
        if screen is not None:
            geo = screen.availableGeometry()
            self.move(geo.center().x() - self.width() // 2,
                      geo.center().y() - self.height() // 2)

    # ------------------------------------------------------------- lifecycle

    def set_stage(self, percent: int, text: str) -> None:
        self.progress.setValue(max(0, min(100, percent)))
        self.status.setText(text)
        # repaint sinkron — JANGAN processEvents(): event global bisa memicu
        # timer/zombie widget milik objek lain (segfault saat tes Qt)
        self.progress.repaint()
        self.status.repaint()

    def hold_min(self) -> None:
        """Pertahankan splash sampai durasi minimum (event loop mini)."""
        while self._elapsed.elapsed() < MIN_MS and not self.cancelled:
            QApplication.processEvents()
            time.sleep(0.01)

    def finish(self) -> None:
        self.close()
        self.deleteLater()

    def _on_cancel(self) -> None:
        self.cancelled = True
        self.close()
