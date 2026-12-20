"""Folder tujuan tetap: <folder unduhan Chrome>/Flush.

Pilihan folder dihapus sesuai permintaan operator. Semua unduhan Flush masuk
ke satu folder khusus ``Flush`` di dalam folder unduhan yang dipakai Chrome
(``download.default_directory``), sehingga ikut persis settingan Chrome —
mis. Chrome ``D:\\Downloads`` -> hasil unduhan ``D:\\Downloads\\Flush``.
"""
from __future__ import annotations

import json
import os
from pathlib import Path


def _chrome_user_data() -> Path:
    return (Path(os.environ.get("LOCALAPPDATA", str(Path.home())))
            / "Google" / "Chrome" / "User Data")


def chrome_download_dir() -> str:
    """Folder unduhan Chrome (``download.default_directory``); fallback Downloads.

    Cari di profil ``Default`` lalu ``Profile *``; preferensi rusak / folder
    yang tidak ada di-skip. Bila tidak ketemu, pakai folder unduhan Windows.
    """
    root = _chrome_user_data()
    profiles = [root / "Default"] + sorted(root.glob("Profile *"))
    for prof in profiles:
        try:
            data = json.loads((prof / "Preferences").read_text(encoding="utf-8"))
            value = data.get("download", {}).get("default_directory")
        except Exception:  # noqa: BLE001 — preferensi rusak/terkunci: coba profil lain
            continue
        if isinstance(value, str) and value and Path(value).is_dir():
            return str(Path(value))
    return str(Path.home() / "Downloads")


def flush_dir() -> str:
    """Folder khusus Flush di dalam folder unduhan Chrome (dibuat bila perlu)."""
    path = Path(chrome_download_dir()) / "Flush"
    try:
        path.mkdir(parents=True, exist_ok=True)
    except Exception:  # noqa: BLE001 — biarkan engine melaporkan saat unduh
        pass
    return str(path)
