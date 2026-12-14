"""Test pemasangan ekstensi independen (core.extinstall) — jalur tanpa CWS."""
from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from core import extinstall


class ExtensionDirTests(unittest.TestCase):
    def test_folder_repo_ditemukan_saat_pengembangan(self):
        """Saat dijalankan dari repo, folder <root>/extension (berisi manifest) ada."""
        ext = extinstall.extension_dir()
        self.assertIsNotNone(ext)
        assert ext is not None
        self.assertEqual(ext.name, "extension")
        self.assertTrue((ext / "manifest.json").is_file())

    def test_none_bila_manifest_tidak_ada(self):
        with mock.patch.object(extinstall.Path, "is_file", return_value=False):
            self.assertIsNone(extinstall.extension_dir())


class BrowserTests(unittest.TestCase):
    def test_kandidat_chrome_utama_edge_cadangan(self):
        names = [p.name for p in extinstall.chrome_exe_candidates()]
        self.assertIn("chrome.exe", names)
        self.assertIn("msedge.exe", names)
        first = extinstall.chrome_exe_candidates()[0]
        self.assertEqual(first.name, "chrome.exe")
        self.assertIn("Google", first.parts)

    def test_open_folder_gagal_diam_diam_false(self):
        self.assertFalse(extinstall.open_folder(Path("Z:/tidak-ada-folder-xyz")))


class GuideTests(unittest.TestCase):
    def test_tiga_langkah_dengan_load_unpacked(self):
        steps = extinstall.guide_steps()
        self.assertEqual(len(steps), 3)
        self.assertTrue(any("Load unpacked" in s for s in steps))

    def test_flag_panduan_roundtrip(self):
        with tempfile.TemporaryDirectory() as tmp:
            fake = Path(tmp) / "ext-guide.json"
            with mock.patch.object(extinstall, "_prefs_path", return_value=fake):
                self.assertFalse(extinstall.guide_shown())
                extinstall.mark_guide_shown()
                self.assertTrue(extinstall.guide_shown())
                self.assertEqual(
                    json.loads(fake.read_text(encoding="utf-8")), {"shown": True})

    def test_flag_rusak_dianggap_belum(self):
        with tempfile.TemporaryDirectory() as tmp:
            fake = Path(tmp) / "ext-guide.json"
            fake.write_text("{bukan json", encoding="utf-8")
            with mock.patch.object(extinstall, "_prefs_path", return_value=fake):
                self.assertFalse(extinstall.guide_shown())


if __name__ == "__main__":
    unittest.main()
