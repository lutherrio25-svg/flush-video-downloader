"""Test preferensi app — folder tujuan terakhir yang diingat."""
from __future__ import annotations

import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from core import settings


class TestLastDir(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        patcher = mock.patch.dict(os.environ, {"LOCALAPPDATA": tmp.name})
        patcher.start()
        self.addCleanup(patcher.stop)
        self.tmp = Path(tmp.name)

    def _write_raw(self, text: str) -> Path:
        p = self.tmp / "flush" / "settings.json"
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text, encoding="utf-8")
        return p

    def test_tanpa_file_kembali_ke_default(self):
        self.assertEqual(settings.get_last_dir("C:/default"), "C:/default")

    def test_set_lalu_get_mengingat_folder(self):
        target = self.tmp / "unduhan"
        target.mkdir()
        settings.set_last_dir(str(target))
        self.assertEqual(settings.get_last_dir("C:/default"),
                         str(target.resolve()))

    def test_folder_sudah_hilang_kembali_ke_default(self):
        self._write_raw(json.dumps({"last_dir": str(self.tmp / "hilang")}))
        self.assertEqual(settings.get_last_dir("C:/default"), "C:/default")

    def test_file_rusak_kembali_ke_default(self):
        self._write_raw("{bukan json")
        self.assertEqual(settings.get_last_dir("C:/default"), "C:/default")

    def test_set_tidak_menghapus_kunci_lain(self):
        self._write_raw(json.dumps({"shown": True}))
        target = self.tmp / "unduhan"
        target.mkdir()
        settings.set_last_dir(str(target))
        data = json.loads((self.tmp / "flush" / "settings.json").read_text("utf-8"))
        self.assertTrue(data["shown"])
        self.assertEqual(data["last_dir"], str(target.resolve()))

    def test_set_gagal_simpan_tidak_melempar(self):
        # LOCALAPPDATA mengarah ke file (bukan folder) -> mkdir/write gagal
        blocker = self.tmp / "file-bukan-dir"
        blocker.write_text("x", encoding="utf-8")
        with mock.patch.dict(os.environ, {"LOCALAPPDATA": str(blocker)}):
            settings.set_last_dir(str(self.tmp))  # tidak boleh raise


class TestFolders(unittest.TestCase):
    """Tab folder tujuan: daftar yang diingat + kelola tambah/buang."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        patcher = mock.patch.dict(os.environ, {"LOCALAPPDATA": tmp.name})
        patcher.start()
        self.addCleanup(patcher.stop)
        self.tmp = Path(tmp.name)
        self.default = self.tmp / "default"
        self.default.mkdir()

    def test_fresh_isi_default_saja(self):
        self.assertEqual(settings.get_folders(str(self.default)),
                         [str(self.default.resolve())])

    def test_tambah_folder_muncul_di_daftar(self):
        other = self.tmp / "lain"
        other.mkdir()
        settings.add_folder(str(other))
        got = settings.get_folders(str(self.default))
        self.assertIn(str(other.resolve()), got)
        self.assertIn(str(self.default.resolve()), got)

    def test_tambah_idempotent(self):
        other = self.tmp / "lain"
        other.mkdir()
        settings.add_folder(str(other))
        settings.add_folder(str(other))
        got = settings.get_folders(str(self.default))
        self.assertEqual(got.count(str(other.resolve())), 1)

    def test_buang_folder_hilang_dari_daftar(self):
        other = self.tmp / "lain"
        other.mkdir()
        settings.add_folder(str(other))
        settings.remove_folder(str(other))
        self.assertNotIn(str(other.resolve()), settings.get_folders(str(self.default)))

    def test_folder_mati_tidak_ikut(self):
        self._write_raw({"folders": [str(self.tmp / "mati")]})
        self.assertEqual(settings.get_folders(str(self.default)),
                         [str(self.default.resolve())])

    def _write_raw(self, obj) -> None:
        p = self.tmp / "flush" / "settings.json"
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(json.dumps(obj), encoding="utf-8")


if __name__ == "__main__":
    unittest.main()
