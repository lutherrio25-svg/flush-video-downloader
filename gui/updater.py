"""Pipeline update otomatis — tanpa install ulang manual oleh user.

Alur: unduh aset ``flush-*-setup.exe`` → verifikasi sha256 (kalau ada di digest
GitHub) → jalankan installer Inno Setup mode silent (upgrade in-place; ``InstallDelete``
di flush.iss sudah menjamin folder _internal dibersihkan) → app relaunch sendiri.

Setup butuh hak admin (folder Program Files) → UAC sekali klik, sisanya otomatis.
Mode dev (tidak frozen) tidak bisa self-update — caller fallback buka halaman rilis.
"""

from __future__ import annotations

import hashlib
import os
import subprocess
import sys
import threading
import urllib.request
from pathlib import Path

from PySide6.QtCore import QObject, Signal

from core.update import USER_AGENT, UpdateInfo


class UpdateError(RuntimeError):
    """Gagal unduh / hash tidak cocok / setup tak bisa dijalankan."""


def updates_dir() -> Path:
    """Folder penyimpanan installer pembaruan (state, aman dihapus)."""
    base = os.environ.get("LOCALAPPDATA") or str(Path.home() / "AppData" / "Local")
    p = Path(base) / "flush" / "updates"
    p.mkdir(parents=True, exist_ok=True)
    return p


def can_auto_update(info: UpdateInfo) -> bool:
    """Update otomatis hanya untuk build terpasang (frozen) + aset installer ada."""
    return bool(getattr(sys, "frozen", False) and info.installer_url)


def download(url: str, dest: Path, *, sha256: str = "",
             progress=None, timeout: float = 60.0) -> Path:
    """Unduh ``url`` ke ``dest``; verifikasi sha256 saat diberikan. progress(done,total)."""
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp = dest.with_suffix(dest.suffix + ".part")
    digest = hashlib.sha256()
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:  # noqa: S310
            total = int(resp.headers.get("Content-Length") or 0)
            done = 0
            with open(tmp, "wb") as fh:
                while True:
                    chunk = resp.read(256 * 1024)
                    if not chunk:
                        break
                    fh.write(chunk)
                    digest.update(chunk)
                    done += len(chunk)
                    if progress is not None:
                        progress(done, total)
    except Exception as exc:
        tmp.unlink(missing_ok=True)
        raise UpdateError(f"unduhan gagal: {exc}") from exc

    if sha256 and digest.hexdigest().lower() != sha256.lower():
        tmp.unlink(missing_ok=True)
        raise UpdateError(
            f"sha256 tidak cocok (diharap {sha256[:12]}…, dapat {digest.hexdigest()[:12]}…)")
    tmp.replace(dest)
    return dest


def build_script(setup: Path, app_exe: Path) -> str:
    """Skrip .cmd: tunggu setup silent selesai → relaunch app."""
    log = setup.parent / "flush-update.log"
    app_dir = app_exe.parent
    return (
        "@echo off\r\n"
        f'start /wait "" "{setup}" /VERYSILENT /SUPPRESSMSGBOXES /SP- '
        f'/NOCANCEL /DIR="{app_dir}" /LOG="{log}"\r\n'
        f'start "" "{app_exe}"\r\n'
    )


def apply_and_relaunch(setup: Path, app_exe: Path) -> Path:
    """Jalankan installer silent (detached) lalu app menutup diri; skrip me-relaunch."""
    script = setup.parent / "apply.cmd"
    script.write_text(build_script(setup, app_exe), encoding="utf-8")
    creationflags = 0x08000000  # CREATE_NO_WINDOW — tanpa popup terminal
    subprocess.Popen(  # noqa: S603 — cmd kanonik, arg dikutip
        ["cmd", "/c", str(script)],
        creationflags=creationflags,
        close_fds=True,
        cwd=str(setup.parent),
    )
    return script


class UpdateWorker(QObject):
    """Unduh installer di thread latar; sinyal aman untuk UI (queued)."""

    progress = Signal(int, int)  # done, total (total=0 bila tak diketahui)
    done = Signal(str)  # path installer
    failed = Signal(str)  # pesan error

    def __init__(self, info: UpdateInfo, dest_dir: Path | None = None) -> None:
        super().__init__()
        self.info = info
        self.dest_dir = dest_dir or updates_dir()
        self._thread: threading.Thread | None = None

    def start(self) -> None:
        self._thread = threading.Thread(target=self._run, daemon=True)
        self._thread.start()

    def _run(self) -> None:
        name = self.info.installer_url.rstrip("/").rsplit("/", 1)[-1] or \
            f"flush-{self.info.version}-setup.exe"
        dest = self.dest_dir / name
        try:
            path = download(self.info.installer_url, dest,
                            sha256=self.info.sha256,
                            progress=lambda d, t: self.progress.emit(d, t))
            self.done.emit(str(path))
        except Exception as exc:  # noqa: BLE001 — semua error jadi pesan UI
            self.failed.emit(str(exc))
