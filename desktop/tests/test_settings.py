"""Test folder tujuan tetap: <folder unduhan Chrome>/Flush.

Pilihan folder dihapus (permintaan operator, 2026-12-20): semua unduhan
Flush selalu masuk ke folder khusus ``Flush`` di dalam folder unduhan
Chrome (``download.default_directory``), fallback folder unduhan Windows.
"""
from __future__ import annotations

import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from core import settings


class _ChromePrefsBase(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        patcher = mock.patch.dict(os.environ, {"LOCALAPPDATA": tmp.name})
        patcher.start()
        self.addCleanup(patcher.stop)
        self.tmp = Path(tmp.name)

    def prefs(self, profile: str, value) -> None:
        path = (self.tmp / "Google" / "Chrome" / "User Data" / profile
                / "Preferences")
        path.parent.mkdir(parents=True, exist_ok=True)
        payload = {} if value is ... else {"download": {"default_directory": value}}
        path.write_text(json.dumps(payload), encoding="utf-8")

    def home_downloads(self) -> str:
        return str(Path.home() / "Downloads")


class TestChromeDownloadDir(_ChromePrefsBase):
    def test_ikut_settingan_chrome(self):
        target = self.tmp / "D-Downloads"
        target.mkdir()
        self.prefs("Default", str(target))
        self.assertEqual(settings.chrome_download_dir(), str(target))

    def test_fallback_tanpa_preferensi(self):
        self.assertEqual(settings.chrome_download_dir(), self.home_downloads())

    def test_fallback_nilai_bukan_string(self):
        self.prefs("Default", 42)
        self.assertEqual(settings.chrome_download_dir(), self.home_downloads())

    def test_fallback_folder_tidak_ada(self):
        self.prefs("Default", str(self.tmp / "tidak-ada"))
        self.assertEqual(settings.chrome_download_dir(), self.home_downloads())

    def test_fallback_preferensi_rusak(self):
        path = (self.tmp / "Google" / "Chrome" / "User Data" / "Default"
                / "Preferences")
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("{bukan json", encoding="utf-8")
        self.assertEqual(settings.chrome_download_dir(), self.home_downloads())

    def test_profil_lain_saat_default_kosong(self):
        target = self.tmp / "lain"
        target.mkdir()
        self.prefs("Profile 1", str(target))
        self.assertEqual(settings.chrome_download_dir(), str(target))

    def test_default_menang_atas_profil_lain(self):
        a = self.tmp / "a"
        b = self.tmp / "b"
        a.mkdir()
        b.mkdir()
        self.prefs("Default", str(a))
        self.prefs("Profile 1", str(b))
        self.assertEqual(settings.chrome_download_dir(), str(a))


class TestFlushDir(_ChromePrefsBase):
    def test_folder_flush_dibuat_di_dalam_folder_chrome(self):
        target = self.tmp / "D-Downloads"
        target.mkdir()
        self.prefs("Default", str(target))
        got = settings.flush_dir()
        self.assertEqual(got, str(target / "Flush"))
        self.assertTrue((target / "Flush").is_dir())

    def test_stabil_antar_panggilan(self):
        target = self.tmp / "D-Downloads"
        target.mkdir()
        self.prefs("Default", str(target))
        self.assertEqual(settings.flush_dir(), settings.flush_dir())

    def test_idempotent_sudah_ada(self):
        target = self.tmp / "D-Downloads"
        (target / "Flush").mkdir(parents=True)
        self.prefs("Default", str(target))
        self.assertEqual(settings.flush_dir(), str(target / "Flush"))


if __name__ == "__main__":
    unittest.main()
