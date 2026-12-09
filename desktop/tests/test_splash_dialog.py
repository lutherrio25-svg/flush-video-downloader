"""Test splash loading screen & dialog update (UI ala video acuan AVC)."""

from __future__ import annotations

import os
import unittest

os.environ.setdefault("FLUSH_SPLASH_MS", "50")

from PySide6.QtWidgets import QApplication  # noqa: E402

app = QApplication.instance() or QApplication([])

from core.update import UpdateInfo  # noqa: E402
from gui.splash import Splash  # noqa: E402
from gui.updatedialog import UpdateDialog  # noqa: E402

_INFO = UpdateInfo(version="9.9.9", url="https://example/rilis",
                   source="release", notes="- perbaikan unduhan\n- dukungan DASH")


class SplashTests(unittest.TestCase):
    def _splash(self) -> Splash:
        s = Splash()
        self.addCleanup(s.deleteLater)
        return s

    def test_awal_nol_persen_bukan_cancel(self):
        s = self._splash()
        self.assertEqual(s.progress.value(), 0)
        self.assertFalse(s.cancelled)

    def test_set_stage_menggerakkan_progress(self):
        s = self._splash()
        s.set_stage(42, "uji")
        self.assertEqual(s.progress.value(), 42)
        self.assertEqual(s.status.text(), "uji")

    def test_label_brand_dan_versi(self):
        s = self._splash()
        self.assertIn("Flush™", s.title.text())
        self.assertTrue(s.ver.text().startswith("v"))
        self.assertEqual(s.btn_cancel.text(), "Batal")


class UpdateDialogTests(unittest.TestCase):
    def _dlg(self) -> UpdateDialog:
        d = UpdateDialog(_INFO)
        self.addCleanup(d.deleteLater)
        return d

    def test_judul_memuat_versi_baru(self):
        d = self._dlg()
        self.assertIn("v9.9.9", d.title.text())

    def test_tombol_ala_acuan(self):
        d = self._dlg()
        self.assertEqual(d.btn_later.text(), "Ingatkan Nanti")
        self.assertEqual(d.btn_update.text(), "Update Sekarang")

    def test_notes_rilis_tampil(self):
        d = self._dlg()
        self.assertIn("dukungan DASH", d.notes.text())

    def test_notes_kosong_pakai_fallback(self):
        d = UpdateDialog(UpdateInfo(version="1.0.0", url="u", source="raw"))
        self.addCleanup(d.deleteLater)
        self.assertIn("halaman rilis", d.notes.text())


if __name__ == "__main__":
    unittest.main()
