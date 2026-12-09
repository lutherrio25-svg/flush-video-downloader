"""Spawn subprocess TANPA popup jendela konsol di Windows.

Console app (N_m3u8DL-RE, ffmpeg/ffprobe, cmd updater) yang di-spawn dari app
windowed akan membuka jendela konsol baru bila flag ini tidak dikirim.
Semua pemanggilan subprocess HARUS menyertakan ``**hidden()``.
"""
from __future__ import annotations

import sys

#: ``CREATE_NO_WINDOW`` (Win32) — proses konsol berjalan tanpa jendela.
CREATE_NO_WINDOW = 0x08000000


def hidden() -> dict:
    """kwargs tambahan untuk subprocess.run / Popen / create_subprocess_exec."""
    if sys.platform == "win32":
        return {"creationflags": CREATE_NO_WINDOW}
    return {}
