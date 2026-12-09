"""Buat packaging/flush.ico dari aset brand + AppId deterministik untuk installer.

Jalankan sekali dari root proyek:
    .venv/Scripts/python.exe packaging/make_ico.py
"""

from __future__ import annotations

import uuid
from pathlib import Path

from PIL import Image

ROOT = Path(__file__).resolve().parent.parent
SRC = ROOT / "assets" / "flush-icon128.png"
OUT = ROOT / "packaging" / "flush.ico"

# 16 px idealnya gambar terpisah (ikon kecil butuh kontras lebih); v1 turunkan
# dari 128 px dulu — bisa digambar ulang kalau terlihat buram di Explorer.
SIZES = [(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128)]


def main() -> None:
    img = Image.open(SRC).convert("RGBA")
    img.save(OUT, format="ICO", sizes=SIZES)
    print(f"ico  : {OUT} ({OUT.stat().st_size} B)")
    app_id = "{" + str(uuid.uuid5(uuid.NAMESPACE_URL,
                                  "https://github.com/lutherrio25-svg/flush-video-downloader")).upper() + "}"
    print(f"appid: {app_id}")


if __name__ == "__main__":
    main()
