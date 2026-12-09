"""Test packaging Windows: konsistensi versi, ikon, installer, resolver frozen.

Aturan dari skill python-cli-windows-packaging: versi resource harus sama persis
dengan __version__, dan script installer tidak boleh memuat versi mati.
"""

from __future__ import annotations

import re
import sys
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
PKG = ROOT / "packaging"


class TestVersionConsistency(unittest.TestCase):
    def test_version_info_matches_package_version(self):
        from core.version import __version__

        text = (PKG / "version_info.txt").read_text(encoding="utf-8")
        m = re.search(r"filevers=\((\d+), *(\d+), *(\d+), *(\d+)\)", text)
        self.assertIsNotNone(m, "filevers tidak ditemukan di version_info.txt")
        self.assertEqual(".".join(m.groups()[:3]), __version__)
        self.assertIn(f"StringStruct('FileVersion', '{__version__}')", text)
        self.assertIn(f"StringStruct('ProductVersion', '{__version__}')", text)

    def test_single_source_used_everywhere(self):
        from core.version import __version__
        import core.rpc as rpc
        import main as cli

        self.assertEqual(cli.__version__, __version__)
        self.assertEqual(rpc.VERSION, f"flush/{__version__}")

    def test_installer_takes_version_from_build_not_hardcoded(self):
        text = (PKG / "flush.iss").read_text(encoding="utf-8")
        self.assertIn("#ifndef AppVersion", text)
        self.assertIn("/DAppVersion", text)
        # tidak boleh ada versi mati selain fallback "0.0.0"
        versions = re.findall(r"AppVersion \"(\d+\.\d+\.\d+)\"", text)
        self.assertEqual(versions, ["0.0.0"])


class TestPackagingArtifacts(unittest.TestCase):
    def test_icon_exists_and_is_ico(self):
        ico = PKG / "flush.ico"
        self.assertTrue(ico.is_file(), "flush.ico belum dibuat (packaging/make_ico.py)")
        self.assertEqual(ico.read_bytes()[:4], b"\x00\x00\x01\x00")

    def test_entry_scripts_exist(self):
        for name in ("entry.py", "entry_gui.py", "flush.spec", "make_ico.py"):
            self.assertTrue((PKG / name).is_file(), f"packaging/{name} hilang")

    def test_licence_files_ship(self):
        self.assertTrue((ROOT / "LICENSE").is_file())
        self.assertTrue((ROOT / "THIRD-PARTY-NOTICES.md").is_file())
        notices = (ROOT / "THIRD-PARTY-NOTICES.md").read_text(encoding="utf-8")
        self.assertIn("GPL-3.0", notices)  # Fluent-Widgets wajib disebut


class TestFrozenToolResolution(unittest.TestCase):
    """Build terpasang harus memakai biner bundelannya sendiri, bukan PATH."""

    def _frozen(self, exe_dir: Path):
        return (
            mock.patch.object(sys, "frozen", True, create=True),
            mock.patch.object(sys, "executable", str(exe_dir / "flush-window.exe"),
                              create=True),
            mock.patch.object(sys, "_MEIPASS", "", create=True),
            mock.patch("core.m3u8dl.shutil.which", return_value=None),
            mock.patch.dict("os.environ",
                            {"DC_M3U8DL": "", "DC_FFMPEG": "", "DC_FFPROBE": ""}),
        )

    def test_bundled_tools_win_over_path(self):
        from core import m3u8dl

        import tempfile

        with tempfile.TemporaryDirectory() as tmp:
            exe_dir = Path(tmp)
            m3u8 = exe_dir / "tools" / "N_m3u8DL-RE" / "N_m3u8DL-RE.exe"
            m3u8.parent.mkdir(parents=True)
            m3u8.write_bytes(b"stub")
            (exe_dir / "ffmpeg.exe").write_bytes(b"stub")
            (exe_dir / "ffprobe.exe").write_bytes(b"stub")

            patches = self._frozen(exe_dir)
            for p in patches:
                p.start()
            try:
                self.assertEqual(m3u8dl.find_binary(), m3u8.resolve())
                self.assertEqual(m3u8dl.find_ffmpeg(),
                                 str((exe_dir / "ffmpeg.exe").resolve()))
                self.assertEqual(m3u8dl.find_ffprobe(),
                                 str((exe_dir / "ffprobe.exe").resolve()))
            finally:
                for p in patches:
                    p.stop()

    def test_not_frozen_searches_nothing_extra(self):
        from core import m3u8dl

        self.assertEqual(m3u8dl._frozen_roots(), [])


class TrademarkTests(unittest.TestCase):
    """Trademark FLUSH (™, STAR Corps Bks) wajib tampil di permukaan rilis."""

    def test_brand_name_memuat_trademark(self):
        brand = (ROOT / "gui" / "brand.py").read_text(encoding="utf-8")
        self.assertIn("Flush™ Video Downloader", brand)
        self.assertIn("trademark of STAR Corps Bks", brand)

    def test_version_info_memuat_trademark(self):
        vi = (PKG / "version_info.txt").read_text(encoding="utf-8")
        self.assertIn("StringStruct('ProductName', 'Flush™ Video Downloader')", vi)
        self.assertIn("trademark of STAR Corps Bks", vi)

    def test_installer_memuat_trademark(self):
        iss = (PKG / "flush.iss").read_text(encoding="utf-8")
        self.assertIn('#define AppName "Flush™ Video Downloader"', iss)


if __name__ == "__main__":
    unittest.main()
