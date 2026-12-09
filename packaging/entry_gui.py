"""Launcher untuk build jendela (`flush-window.exe`) — tanpa konsol, yang Start Menu arahkan.

Exe tanpa konsol tidak punya tempat lain untuk menampilkan kesalahan fatal,
jadi traceback ditulis ke `%LOCALAPPDATA%\\flush\\crash.log` sebelum ditutup.
"""

import contextlib
import os
import sys
import traceback
from pathlib import Path

from main import main


def _utf8(stream) -> None:
    if stream is None:
        return
    with contextlib.suppress(ValueError, OSError):
        stream.reconfigure(encoding="utf-8", errors="replace")


for _stream in (sys.stdout, sys.stderr):
    _utf8(_stream)

if "--gui" not in sys.argv:
    sys.argv.insert(1, "--gui")

try:
    raise SystemExit(main())
except SystemExit:
    raise
except BaseException:
    log_dir = (Path(os.environ.get("LOCALAPPDATA")
                    or Path.home() / "AppData" / "Local") / "flush")
    with contextlib.suppress(OSError):
        log_dir.mkdir(parents=True, exist_ok=True)
        (log_dir / "crash.log").write_text(
            f"flush-window crash\n{traceback.format_exc()}",
            encoding="utf-8",
        )
    raise
