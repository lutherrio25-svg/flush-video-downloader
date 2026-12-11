# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller spec untuk build Windows Flush Video Downloader.

Satu *folder*, bukan satu file: start instan, membawa N_m3u8DL-RE + ffmpeg +
ffprobe di sebelah exe supaya user tidak perlu install apa pun, lalu Inno Setup
mengubah folder itu menjadi satu setup.exe.

Dua exe berbagi satu folder — "konsol atau tidak" adalah properti exe:
`flush.exe` tetap punya command line (skrip, CI smoke test) dan
`flush-window.exe` adalah program yang sama tanpa konsol — yang diarahkan
shortcut Start Menu.

ffmpeg ditemukan lewat FLUSH_BUNDLE_FFMPEG_DIR bila di-set (build *shared*:
ffmpeg.exe + ffprobe.exe + satu set DLL melayani keduanya, ±160 MB; dua biner
static sendirian sudah ±280 MB), kalau tidak dari PATH.
"""

import os
import shutil
from pathlib import Path

root = Path(SPECPATH).parent


def _tool(name: str) -> str:
    override = os.environ.get(f"FLUSH_BUNDLE_{name.upper()}")
    if override:
        return override
    found = shutil.which(name)
    if not found:
        raise SystemExit(f"{name} not found: set FLUSH_BUNDLE_{name.upper()} to its exe")
    return found


def _ffmpeg_binaries() -> list[tuple[str, str]]:
    directory = os.environ.get("FLUSH_BUNDLE_FFMPEG_DIR")
    if directory:
        base = Path(directory)
        files = [(str(base / "ffmpeg.exe"), "."), (str(base / "ffprobe.exe"), ".")]
        files += [(str(dll), ".") for dll in sorted(base.glob("*.dll"))]
        missing = [source for source, _ in files if not Path(source).is_file()]
        if missing:
            raise SystemExit(f"FLUSH_BUNDLE_FFMPEG_DIR is missing: {', '.join(missing)}")
        return files
    # static pair dari PATH (ffplay sengaja tidak ikut — tidak pernah dipanggil)
    return [(_tool("ffmpeg"), "."), (_tool("ffprobe"), ".")]


def _m3u8dl_binary() -> list[tuple[str, str]]:
    """N_m3u8DL-RE (MIT) untuk mode stream. Dest 'tools/N_m3u8DL-RE' cocok dengan
    urutan pencarian find_binary() saat frozen."""
    override = os.environ.get("FLUSH_BUNDLE_M3U8DL")
    if override:
        exe = Path(override)
        if not exe.is_file():
            raise SystemExit(f"FLUSH_BUNDLE_M3U8DL is missing: {exe}")
        return [(str(exe), "tools/N_m3u8DL-RE")]
    local = root / "tools" / "N_m3u8DL-RE" / "N_m3u8DL-RE.exe"
    if local.is_file():
        return [(str(local), "tools/N_m3u8DL-RE")]
    found = shutil.which("N_m3u8DL-RE")
    if found:
        return [(found, "tools/N_m3u8DL-RE")]
    raise SystemExit(
        "N_m3u8DL-RE.exe not found: put it in tools/N_m3u8DL-RE/ or set FLUSH_BUNDLE_M3U8DL"
    )


icon = root / "packaging" / "flush.ico"
version_file = root / "packaging" / "version_info.txt"
version_file_gui = root / "packaging" / "version_info_window.txt"

# Teks lisensi ikut dalam build: folder yang diserahkan ke orang lain adalah
# distribusi, dan distribusi berhutang lisensi atas setiap biner di dalamnya.
_licences = [
    (str(root / "licenses"), "licenses"),
    (str(root / "LICENSE"), "licenses"),
    (str(root / "THIRD-PARTY-NOTICES.md"), "licenses"),
]

_datas = [(str(root / "assets"), "assets")]
for qss in sorted((root / "gui").rglob("*.qss")):
    _datas.append((str(qss), str(qss.parent.relative_to(root))))
_datas += [item for item in _licences if Path(item[0]).exists()]


def _analysis(entry: str, excludes: list[str], binaries=None, datas=None):
    return Analysis(
        [str(root / "packaging" / entry)],
        pathex=[str(root)],
        binaries=binaries or [],
        datas=datas or [],
        hiddenimports=[],
        excludes=excludes,
        noarchive=False,
        optimize=0,
    )


a_cli = _analysis("entry.py", ["tkinter", "pytest", "_pytest", "unittest"],
                  binaries=_ffmpeg_binaries() + _m3u8dl_binary(),
                  datas=_datas)
a_gui = _analysis("entry_gui.py", ["tkinter", "pytest", "_pytest", "unittest"])

pyz_cli = PYZ(a_cli.pure)
pyz_gui = PYZ(a_gui.pure)

exe = EXE(
    pyz_cli,
    a_cli.scripts,
    [],
    exclude_binaries=True,
    name="flush",
    console=True,
    upx=False,
    icon=str(icon) if icon.is_file() else None,
    version=str(version_file) if version_file.is_file() else None,
)

exe_gui = EXE(
    pyz_gui,
    a_gui.scripts,
    [],
    exclude_binaries=True,
    name="flush-window",
    console=False,
    upx=False,
    icon=str(icon) if icon.is_file() else None,
    version=str(version_file_gui) if version_file_gui.is_file() else None,
)

coll = COLLECT(
    exe,
    exe_gui,
    a_cli.binaries,
    a_gui.binaries,
    a_cli.datas,
    a_gui.datas,
    strip=False,
    upx=False,
    name="flush",
)
