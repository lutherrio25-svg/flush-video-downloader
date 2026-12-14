"""Pemasangan ekstensi Chrome secara independen (tanpa Chrome Web Store).

Ekstensi dibundel di folder instalasi app ({app}\\extension). Alur untuk user
biasa: menu Info → "Pasang Ekstensi Chrome" — app membuka chrome://extensions
sekaligus folder ekstensi, user cukup aktifkan Developer mode → Load unpacked
→ pilih folder tadi (3 langkah, tanpa clone repo / tanpa istilah developer).

Flag kecil di %LOCALAPPDATA%\\flush\\ext-guide.json mencatat "panduan sudah
ditampilkan" supaya notifikasi pertama tidak muncul berulang.
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path


def extension_dir() -> Path | None:
    """Folder ekstensi terbundel: {app}\\extension (build terpasang) atau
    <root repo>/extension saat pengembangan. None bila manifest tidak ada."""
    candidates = [
        Path(sys.executable).resolve().parent / "extension",
        Path(__file__).resolve().parents[2] / "extension",
    ]
    for cand in candidates:
        if (cand / "manifest.json").is_file():
            return cand
    return None


def chrome_exe_candidates() -> list[Path]:
    """Kandidat browser Chromium (Chrome utama, Edge cadangan)."""
    out: list[Path] = []
    for base in filter(None, (os.environ.get("ProgramFiles"),
                              os.environ.get("ProgramFiles(x86)"),
                              os.environ.get("LOCALAPPDATA"))):
        out.append(Path(base) / "Google" / "Chrome" / "Application" / "chrome.exe")
    for base in filter(None, (os.environ.get("ProgramFiles"),
                              os.environ.get("ProgramFiles(x86)"))):
        out.append(Path(base) / "Microsoft" / "Edge" / "Application" / "msedge.exe")
    return out


def open_extension_page() -> bool:
    """Buka halaman ekstensi browser (chrome://extensions / msedge://extensions)."""
    for exe in chrome_exe_candidates():
        if not exe.is_file():
            continue
        scheme = "msedge://extensions" if exe.name == "msedge.exe" else "chrome://extensions"
        try:
            subprocess.Popen([str(exe), scheme],          # noqa: S603 — exe resmi terpasang
                             stdout=subprocess.DEVNULL,
                             stderr=subprocess.DEVNULL)
            return True
        except OSError:
            continue
    return False


def open_folder(path: Path) -> bool:
    """Buka folder di Explorer — gagal (mis. tidak ada) = False, tanpa melempar."""
    try:
        os.startfile(str(path))                            # noqa: S606 — path instalasi sendiri
    except OSError:
        return False
    return True


def guide_steps() -> list[str]:
    """Tiga langkah pasang untuk user non-teknis (dipakai di notifikasi app)."""
    return [
        'Aktifkan Developer mode di pojok kanan atas halaman Ekstensi.',
        'Klik "Load unpacked" → pilih folder ekstensi yang terbuka.',
        'Pin ikon Flush, buka halaman berisi video — kartu deteksi muncul di pojok kanan bawah.',
    ]


def _prefs_path() -> Path:
    return (Path(os.environ.get("LOCALAPPDATA")
                 or Path.home() / "AppData" / "Local") / "flush" / "ext-guide.json")


def guide_shown() -> bool:
    try:
        return bool(json.loads(_prefs_path().read_text(encoding="utf-8")).get("shown"))
    except (OSError, ValueError):
        return False


def mark_guide_shown() -> None:
    try:
        p = _prefs_path()
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(json.dumps({"shown": True}), encoding="utf-8")
    except OSError:
        pass
