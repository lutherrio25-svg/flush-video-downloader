"""Tanpa popup terminal: semua spawn subprocess WAJIB kirim CREATE_NO_WINDOW."""
from __future__ import annotations

import asyncio
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import mock

from core import m3u8dl, procs, ytdlp
from gui import updater


@unittest.skipUnless(sys.platform == "win32", "CREATE_NO_WINDOW khusus Windows")
class NoConsolePopupTest(unittest.TestCase):
    def test_helper_flags(self):
        self.assertEqual(procs.CREATE_NO_WINDOW, 0x08000000)
        self.assertEqual(procs.hidden(), {"creationflags": 0x08000000})

    def test_ffprobe_spawn_hidden(self):
        seen: list[dict] = []

        def fake_run(cmd, **kw):
            seen.append(kw)

            class R:
                returncode = 0
                stdout = "1.0"
                stderr = ""

            return R()

        with mock.patch.object(m3u8dl.subprocess, "run", fake_run), \
                mock.patch.object(m3u8dl, "find_ffprobe", return_value="ffprobe"):
            err = m3u8dl.verify_playable("dummy.mp4")
        self.assertIsNone(err)
        self.assertEqual(seen[0].get("creationflags"), procs.CREATE_NO_WINDOW)

    def test_m3u8dl_spawn_hidden(self):
        seen: dict = {}

        async def fake_exec(*cmd, **kw):
            seen.update(kw)

            class P:
                returncode = 0

                async def communicate(self):
                    return (b"", b"")

                def kill(self):
                    pass

                async def wait(self):
                    return 0

            return P()

        with mock.patch.object(m3u8dl.asyncio, "create_subprocess_exec", fake_exec):
            res = asyncio.run(m3u8dl.run(["N_m3u8DL-RE.exe", "--help"]))
        self.assertEqual(res.returncode, 0)
        self.assertEqual(seen.get("creationflags"), procs.CREATE_NO_WINDOW)

    def test_updater_cmd_hidden(self):
        with TemporaryDirectory(ignore_cleanup_errors=True) as d:
            setup = Path(d) / "flush-9.9.9-setup.exe"
            setup.write_bytes(b"x")
            app = Path(d) / "flush-window.exe"
            app.write_bytes(b"x")
            seen: dict = {}

            def fake_popen(cmd, **kw):
                seen.update(kw)
                return mock.Mock()

            with mock.patch.object(updater.subprocess, "Popen", fake_popen):
                updater.apply_and_relaunch(setup, app)
            self.assertEqual(seen.get("creationflags"), procs.CREATE_NO_WINDOW)

    def test_ytdlp_spawn_hidden(self):
        from types import SimpleNamespace
        seen: dict = {}
        with TemporaryDirectory(ignore_cleanup_errors=True) as d:
            job = SimpleNamespace(url="https://www.youtube.com/watch?v=abc1234",
                                  dest_dir=d, name="video contoh", headers={})

            async def fake_exec(*argv, **kw):
                seen.update(kw)
                (Path(d) / "video contoh.mp4").write_bytes(b"x")

                class P:
                    returncode = 0
                    stdout = None

                    async def wait(self):
                        return 0

                p = P()

                async def lines():
                    if False:
                        yield b""

                p.stdout = lines()
                return p

            with mock.patch.object(ytdlp, "find_binary", lambda: "yt-dlp.exe"), \
                 mock.patch.object(ytdlp.asyncio, "create_subprocess_exec",
                                   side_effect=fake_exec):
                asyncio.run(ytdlp.run(job, None))
            self.assertEqual(seen.get("creationflags"), procs.CREATE_NO_WINDOW)
