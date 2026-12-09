"""Test pipeline update otomatis (unduh + verifikasi + skrip apply)."""

from __future__ import annotations

import hashlib
import tempfile
import unittest
from pathlib import Path

from PySide6.QtWidgets import QApplication

app = QApplication.instance() or QApplication([])

from core.update import UpdateInfo  # noqa: E402
from gui.updater import (UpdateError, UpdateWorker, build_script,  # noqa: E402
                         can_auto_update, download)

_INFO = UpdateInfo(version="9.9.9", url="https://example/rilis", source="release")


class DownloadTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.tmp = Path(self._tmp.name)
        self.src = self.tmp / "setup.bin"
        self.payload = b"FLUSH-FAKE-INSTALLER" * 1000
        self.src.write_bytes(self.payload)

    def _url(self) -> str:
        return self.src.resolve().as_uri()

    def test_unduh_file_kecil_dengan_hash_benar(self):
        sha = hashlib.sha256(self.payload).hexdigest()
        out = download(self._url(), self.tmp / "out.bin", sha256=sha)
        self.assertEqual(out.read_bytes(), self.payload)

    def test_hash_salah_gagal_dan_tidak_meninggalkan_file(self):
        with self.assertRaises(UpdateError):
            download(self._url(), self.tmp / "out.bin", sha256="0" * 64)
        self.assertFalse((self.tmp / "out.bin").exists())

    def test_progress_dilaporkan(self):
        calls = []
        download(self._url(), self.tmp / "out.bin",
                 progress=lambda d, t: calls.append((d, t)))
        self.assertTrue(calls)
        self.assertEqual(calls[-1][0], len(self.payload))

    def test_url_rusak_gagal_dengan_pesan(self):
        with self.assertRaises(UpdateError):
            download((self.tmp / "missing.bin").as_uri(), self.tmp / "out.bin")


class ScriptTests(unittest.TestCase):
    def test_skrip_memuat_setup_silent_dan_relaunch(self):
        setup = Path("C:/tmp/upd/flush-9.9.9-setup.exe")
        app_exe = Path("C:/Program Files/Flush Video Downloader/flush-window.exe")
        s = build_script(setup, app_exe)
        self.assertIn("/VERYSILENT", s)
        self.assertIn("start /wait", s)
        self.assertIn(str(setup), s)
        self.assertIn(str(app_exe), s)
        self.assertIn("/NOCANCEL", s)

    def test_can_auto_update_hanya_frozen_dengan_aset(self):
        import sys

        info = UpdateInfo(version="9.9.9", url="u", source="release",
                          installer_url="https://x/flush-9.9.9-setup.exe")
        frozen = getattr(sys, "frozen", False)
        try:
            sys.frozen = True
            self.assertTrue(can_auto_update(info))
            del sys.frozen
        finally:
            if getattr(sys, "frozen", False):
                del sys.frozen
        self.assertFalse(can_auto_update(info))  # tidak frozen
        if frozen:  # kembalikan state asli bila running dari exe
            sys.frozen = True

    def test_tanpa_aset_installer_tidak_bisa_auto(self):
        import sys

        try:
            sys.frozen = True
            self.assertFalse(can_auto_update(_INFO))
        finally:
            del sys.frozen


class WorkerTests(unittest.TestCase):
    def test_worker_unduh_berhasil(self):
        import os

        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        src = Path(tmp.name) / "flush-9.9.9-setup.exe"
        payload = b"x" * 4096
        src.write_bytes(payload)

        info = UpdateInfo(version="9.9.9", url="u", source="override",
                          installer_url=src.resolve().as_uri(),
                          sha256=hashlib.sha256(payload).hexdigest())
        w = UpdateWorker(info, Path(tmp.name) / "out")
        results = {}
        w.done.connect(lambda p: results.setdefault("done", p))
        w.failed.connect(lambda e: results.setdefault("failed", e))
        w._run()  # sinkron — sinyal cross-thread butuh event loop (lihat dialog)
        self.assertIn("done", results)
        self.assertTrue(Path(results["done"]).exists())

    def test_worker_hash_salah_gagal(self):
        import os  # noqa: F401

        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        src = Path(tmp.name) / "flush-9.9.9-setup.exe"
        src.write_bytes(b"y" * 128)

        info = UpdateInfo(version="9.9.9", url="u", source="override",
                          installer_url=src.resolve().as_uri(),
                          sha256="f" * 64)
        w = UpdateWorker(info, Path(tmp.name) / "out")
        results = {}
        w.done.connect(lambda p: results.setdefault("done", p))
        w.failed.connect(lambda e: results.setdefault("failed", e))
        w._run()  # sinkron
        self.assertIn("failed", results)


if __name__ == "__main__":
    unittest.main()
