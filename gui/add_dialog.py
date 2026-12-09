"""Dialog tambah unduhan (skin Fluent) — URL, nama, folder, jenis terdeteksi."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QDialog, QDialogButtonBox, QFileDialog, QFormLayout,
    QHBoxLayout, QListWidget, QListWidgetItem, QPushButton, QVBoxLayout,
)
from qfluentwidgets import LineEdit


class SourceDialog(QDialog):
    """Pilih sumber media hasil deteksi halaman web (paritas popup ekstensi).

    Tiap baris: label · jenis · asal parser. Pilihan tersimpan di UserRole.
    """

    def __init__(self, sources: list[dict], parent=None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Pilih Sumber")
        self.resize(560, 320)

        self.listw = QListWidget(self)
        for src in sources:
            label = src.get("label") or src.get("url", "(tanpa nama)")
            kind = src.get("kind") or "?"
            origin = src.get("from") or "?"
            item = QListWidgetItem(f"{label}   ·   {kind}   ·   {origin}")
            item.setData(Qt.UserRole, src)
            self.listw.addItem(item)
        self.listw.setCurrentRow(0)
        self.listw.itemDoubleClicked.connect(self.accept)

        buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)

        layout = QVBoxLayout(self)
        layout.addWidget(self.listw)
        layout.addWidget(buttons)

    def chosen(self) -> dict | None:
        item = self.listw.currentItem()
        return item.data(Qt.UserRole) if item is not None else None


class AddDialog(QDialog):
    def __init__(self, parent=None, default_dir: str = ".") -> None:
        super().__init__(parent)
        self.setWindowTitle("Tambah Unduhan")
        self.resize(560, 220)

        self.url_edit = LineEdit(self)
        self.url_edit.setPlaceholderText("https://… (file biasa, .m3u8, atau .mpd)")
        self.name_edit = LineEdit(self)
        self.name_edit.setPlaceholderText("opsional — biarkan kosong untuk otomatis")
        self.dir_edit = LineEdit(self)
        self.dir_edit.setText(str(Path(default_dir).resolve()))

        browse = QPushButton("…")
        browse.setFixedWidth(32)
        browse.clicked.connect(self._browse)
        dir_row = QHBoxLayout()
        dir_row.addWidget(self.dir_edit)
        dir_row.addWidget(browse)

        self.kind_label = LineEdit(self)
        self.kind_label.setReadOnly(True)
        self.kind_label.setText("jenis: file")
        self.url_edit.textChanged.connect(self._update_kind)

        form = QFormLayout(self)
        form.addRow("URL:", self.url_edit)
        form.addRow("Nama:", self.name_edit)
        form.addRow("Folder:", dir_row)
        form.addRow("", self.kind_label)

        buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        form.addRow(buttons)

    # ------------------------------------------------------------------ util

    def _browse(self) -> None:
        chosen = QFileDialog.getExistingDirectory(self, "Pilih folder tujuan", self.dir_edit.text())
        if chosen:
            self.dir_edit.setText(chosen)

    def _update_kind(self, text: str) -> None:
        low = text.lower().split("?")[0]
        kind = "stream (HLS/DASH)" if low.endswith((".m3u8", ".mpd")) else "file"
        self.kind_label.setText(f"jenis: {kind}")

    def values(self) -> dict:
        url = self.url_edit.text().strip()
        low = url.lower().split("?")[0]
        return {
            "url": url,
            "name": self.name_edit.text().strip() or None,
            "dest_dir": self.dir_edit.text().strip() or ".",
            "kind": "stream" if low.endswith((".m3u8", ".mpd")) else "file",
        }
