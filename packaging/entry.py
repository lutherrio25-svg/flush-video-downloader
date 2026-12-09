"""Launcher untuk build konsol (`flush.exe`) — tetap punya terminal untuk skrip/CI.

Dua aturan sama seperti pola mediarescue: import absolut (PyInstaller menjalankan
ini sebagai skrip top-level, `__main__.py` akan gagal) dan stdout UTF-8.
"""

import contextlib
import sys

from main import main


def _utf8(stream) -> None:
    if stream is None:
        return
    with contextlib.suppress(ValueError, OSError):
        stream.reconfigure(encoding="utf-8", errors="replace")


for _stream in (sys.stdout, sys.stderr):
    _utf8(_stream)

raise SystemExit(main())
