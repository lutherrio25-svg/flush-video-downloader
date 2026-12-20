"""Preferensi kecil app — JSON di %LOCALAPPDATA%\\flush\\settings.json.

Saat ini menyimpan **folder tujuan terakhir** yang dipilih user supaya dialog
"Tambah URL", add cepat (drag-drop/forward), dan submit ekstensi/RPC tidak
selalu balik ke folder default tiap kali — cukup pilih folder sekali, app
mengingatnya.

Semua akses fail-soft: file rusak/tidak bisa ditulis tidak boleh
menggagalkan unduhan, jatuh kembali ke perilaku lama (folder default).
"""
from __future__ import annotations

import json
import os
from pathlib import Path


def _settings_path() -> Path:
    return (Path(os.environ.get("LOCALAPPDATA")
                 or Path.home() / "AppData" / "Local") / "flush" / "settings.json")


def _load() -> dict:
    try:
        data = json.loads(_settings_path().read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except Exception:  # noqa: BLE001 — file hilang/rusak = preferensi kosong
        return {}


def get_last_dir(default: str = ".") -> str:
    """Folder tujuan terakhir yang masih ada; selain itu ``default``."""
    last = _load().get("last_dir")
    if isinstance(last, str) and last and Path(last).is_dir():
        return last
    return default


def set_last_dir(path: str) -> None:
    """Catat folder tujuan terakhir (dipanggil tiap submit sukses)."""
    try:
        p = _settings_path()
        p.parent.mkdir(parents=True, exist_ok=True)
        data = _load()
        data["last_dir"] = str(Path(path).resolve())
        p.write_text(json.dumps(data, indent=1), encoding="utf-8")
    except Exception:  # noqa: BLE001 — gagal simpan preferensi jangan gagalkan unduh
        pass


def get_folders(default: str = ".") -> list[str]:
    """Daftar folder tab — folder hidup saja; ``default`` + folder aktif ikut."""
    seen: list[str] = []
    for f in _load().get("folders", []):
        if isinstance(f, str) and f and Path(f).is_dir() and f not in seen:
            seen.append(f)
    for req in (default, get_last_dir("")):
        if not req or not Path(req).is_dir():
            continue
        key = str(Path(req).resolve())
        if key not in seen:
            seen.append(key)
    return seen


def add_folder(path: str) -> None:
    """Tambah folder ke daftar tab (idempoten)."""
    try:
        key = str(Path(path).resolve())
        if not Path(key).is_dir():
            return
        p = _settings_path()
        p.parent.mkdir(parents=True, exist_ok=True)
        data = _load()
        folders = [f for f in data.get("folders", []) if isinstance(f, str)]
        if key not in folders:
            folders.append(key)
        data["folders"] = folders
        p.write_text(json.dumps(data, indent=1), encoding="utf-8")
    except Exception:  # noqa: BLE001 — preferensi
        pass


def remove_folder(path: str) -> None:
    """Buang folder dari daftar tab; folder aktif ikut dilepas."""
    try:
        key = str(Path(path).resolve())
        p = _settings_path()
        if not p.is_file():
            return
        data = _load()
        data["folders"] = [f for f in data.get("folders", []) if f != key]
        if data.get("last_dir") == key:
            data.pop("last_dir", None)
        p.write_text(json.dumps(data, indent=1), encoding="utf-8")
    except Exception:  # noqa: BLE001 — preferensi
        pass
