"""Brand FLUSH — identitas dipakai bersama (jendela, tray, dialog)."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtGui import QColor, QIcon

BRAND_NAME = "Flush™ Video Downloader"  # ™ = trademark STAR Corps Bks
BRAND_TRADEMARK = "Flush™ is a trademark of STAR Corps Bks"
BRAND_ACCENT = QColor("#ff7a4d")  # oranye FLUSH (dari popup.css brand)
_ASSETS = Path(__file__).resolve().parent.parent / "assets"
ICON_128 = _ASSETS / "flush-icon128.png"
ICON_32 = _ASSETS / "flush-icon32.png"


def brand_icon() -> QIcon:
    icon = QIcon()
    for p in (ICON_32, ICON_128):
        if p.exists():
            icon.addFile(str(p))
    return icon
