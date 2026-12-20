"""Dialog tambah unduhan (skin Fluent) — URL, nama, jenis terdeteksi.

Folder tujuan tidak bisa dipilih: selalu <folder unduhan Chrome>/Flush.
"""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QDialog, QDialogButtonBox, QFormLayout,
    QListWidget, QListWidgetItem, QVBoxLayout,
)
from qfluentwidgets import LineEdit


class SourceDialog(QDialog):
    """Pilih sumber media hasil deteksi halaman web (paritas popup ekstensi).

    Tiap baris: kualitas · jenis (asal parser di tooltip). Best-match
    diseleksi otomatis. Pilihan tersimpan di UserRole.
    """

    _KIND_TEXT = {"video": "video", "hls": "stream HLS", "dash": "stream DASH",
                  "audio": "audio", "image": "gambar", "subtitle": "subtitle",
                  "archive": "arsip", "other": "lainnya"}

    def __init__(self, sources: list[dict], parent=None,
                 best: dict | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Pilih Sumber")
        self.resize(560, 320)

        self.listw = QListWidget(self)
        select_row = 0
        for i, src in enumerate(sources):
            label = str(src.get("label") or "").strip()
            kind = self._KIND_TEXT.get(str(src.get("kind") or ""), "lainnya")
            origin = src.get("from") or "?"
            shown = kind if label.lower() in ("", "auto") else f"{label} · {kind}"
            item = QListWidgetItem(f"{shown}   ·   dari {origin}")
            item.setData(Qt.UserRole, src)
            item.setToolTip(str(src.get("url") or ""))
            self.listw.addItem(item)
            if best is not None and src is best:
                select_row = i
        self.listw.setCurrentRow(select_row)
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
    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Tambah Unduhan")
        self.resize(560, 180)

        self.url_edit = LineEdit(self)
        self.url_edit.setPlaceholderText("https://… (file biasa, .m3u8, atau .mpd)")
        self.name_edit = LineEdit(self)
        self.name_edit.setPlaceholderText("opsional — biarkan kosong untuk otomatis")

        self.kind_label = LineEdit(self)
        self.kind_label.setReadOnly(True)
        self.kind_label.setText("jenis: file")
        self.url_edit.textChanged.connect(self._update_kind)

        form = QFormLayout(self)
        form.addRow("URL:", self.url_edit)
        form.addRow("Nama:", self.name_edit)
        form.addRow("", self.kind_label)

        buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        form.addRow(buttons)

    # ------------------------------------------------------------------ util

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
            "kind": "stream" if low.endswith((".m3u8", ".mpd")) else "file",
        }
