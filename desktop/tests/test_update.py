"""Test cek update (core.update) — jaringan dimock, logika parse & banding murni."""

from __future__ import annotations

import json
import unittest

from core.update import (
    CheckResult,
    UpdateInfo,
    check_for_update,
    is_newer,
    parse_version,
)


def _fake_fetch(payload_by_url: dict, *, fail: set | None = None):
    """fetch tiruan: URL di payload = hasil; URL di fail = exception (404/dll)."""

    def fetch(url: str, timeout: float) -> str:
        if fail and url in fail:
            raise OSError("404")
        if url not in payload_by_url:
            raise OSError("404")
        return payload_by_url[url]

    return fetch


class ParseVersionTests(unittest.TestCase):
    def test_semver_dengan_prefix_v(self):
        self.assertEqual(parse_version("v0.4.0"), (0, 4, 0))

    def test_prerelease_dipotong_ke_angka_pertama(self):
        self.assertEqual(parse_version("0.4.0-beta.1"), (0, 4, 0))

    def test_is_newer_benar(self):
        self.assertTrue(is_newer("0.4.0", "0.3.0"))
        self.assertTrue(is_newer("v0.10.0", "0.9.9"))
        self.assertTrue(is_newer("1.0", "0.9.9"))

    def test_is_newer_bukan_bila_sama_atau_lebih_tua(self):
        self.assertFalse(is_newer("0.4.0", "0.4.0"))
        self.assertFalse(is_newer("0.3.0", "0.4.0"))
        self.assertFalse(is_newer("1.0", "1.0.0"))  # pad nol → sama


class CheckForUpdateTests(unittest.TestCase):
    RELEASE = "https://api.github.com/repos/r/p/releases/latest"
    TAGS = "https://api.github.com/repos/r/p/tags?per_page=1"
    RAW = "https://raw.githubusercontent.com/r/p/master/desktop/core/version.py"
    ATOM = "https://github.com/r/p/releases.atom"
    LIST = "https://api.github.com/repos/r/p/releases"

    def test_release_lebih_baru_ditemukan(self):
        payload = {self.RELEASE: json.dumps(
            {"tag_name": "app-v0.4.0", "html_url": "https://example/rilis"})}
        res = check_for_update("0.3.0", repo="r/p", fetch=_fake_fetch(payload))
        self.assertEqual(res.update,
                         UpdateInfo(version="0.4.0", url="https://example/rilis",
                                    source="release"))
        self.assertIsNone(res.error)

    def test_release_tag_ekstensi_diabaikan(self):
        """Tag ekstensi v2.5.12 TANPA prefix app- = bukan update app."""
        payload = {
            self.RELEASE: json.dumps({"tag_name": "v2.5.12", "html_url": "u"}),
            self.TAGS: json.dumps([{"name": "v2.5.12"}]),
            self.RAW: '__version__ = "0.4.0"\n',
        }
        res = check_for_update("0.4.0", repo="r/p", fetch=_fake_fetch(payload))
        self.assertIsNone(res.update)  # jangan klaim update palsu

    def test_tag_daftar_mencari_prefix_app(self):
        payload = {self.TAGS: json.dumps([{"name": "v2.5.12"},
                                          {"name": "app-v0.5.0"}])}
        res = check_for_update("0.4.0", repo="r/p",
                               fetch=_fake_fetch(payload, fail={self.RELEASE}))
        self.assertEqual(res.update.version, "0.5.0")
        self.assertIn("/releases/tag/app-v0.5.0", res.update.url)

    def test_release_sama_versi_tidak_notifikasi(self):
        payload = {self.RELEASE: json.dumps({"tag_name": "app-v0.3.0", "html_url": "u"})}
        res = check_for_update("0.3.0", repo="r/p", fetch=_fake_fetch(payload))
        self.assertIsNone(res.update)
        self.assertIsNone(res.error)
        self.assertEqual(res.latest, "0.3.0")

    def test_fallback_tag_saat_release_404(self):
        payload = {self.TAGS: json.dumps([{"name": "app-v0.5.0"}])}
        res = check_for_update("0.4.0", repo="r/p",
                               fetch=_fake_fetch(payload, fail={self.RELEASE}))
        self.assertEqual(res.update.source, "tag")
        self.assertIn("/releases/tag/app-v0.5.0", res.update.url)

    def test_fallback_raw_version_py_saat_api_gagal_semua(self):
        payload = {self.RAW: '__version__ = "0.9.0"\n'}
        res = check_for_update("0.4.0", repo="r/p",
                               fetch=_fake_fetch(payload,
                                                 fail={self.RELEASE, self.TAGS}))
        self.assertEqual(res.update.source, "raw")
        self.assertEqual(res.update.version, "0.9.0")

    def test_atom_saat_api_403_menemukan_update(self):
        """api.github.com 403 (kuota habis) — feed Atom tetap menemukan update."""
        atom = (
            '<?xml version="1.0"?>'
            '<feed xmlns="http://www.w3.org/2005/Atom">'
            '<entry><title>app-v0.5.0</title>'
            '<link rel="alternate" type="text/html" '
            'href="https://github.com/r/p/releases/tag/app-v0.5.0"/></entry>'
            '</feed>'
        )
        payload = {self.ATOM: atom}
        res = check_for_update("0.4.0", repo="r/p",
                               fetch=_fake_fetch(payload, fail={self.RELEASE, self.TAGS}))
        self.assertEqual(res.update.source, "atom")
        self.assertEqual(res.update.version, "0.5.0")
        self.assertIn("/releases/tag/app-v0.5.0", res.update.url)
        self.assertIsNone(res.error)

    def test_atom_mengabaikan_entri_ekstensi(self):
        atom = (
            '<feed xmlns="http://www.w3.org/2005/Atom">'
            '<entry><title>v2.5.12</title>'
            '<link rel="alternate" href="https://github.com/r/p/releases/tag/v2.5.12"/></entry>'
            '<entry><title>app-v0.5.0</title>'
            '<link rel="alternate" href="https://github.com/r/p/releases/tag/app-v0.5.0"/></entry>'
            '</feed>'
        )
        payload = {self.ATOM: atom}
        res = check_for_update("0.4.0", repo="r/p", fetch=_fake_fetch(payload))
        self.assertEqual(res.update.version, "0.5.0")
        self.assertEqual(res.update.source, "atom")

    def test_atom_enrich_installer_dari_daftar_rilis(self):
        atom = (
            '<feed xmlns="http://www.w3.org/2005/Atom">'
            '<entry><title>app-v0.5.0</title>'
            '<link rel="alternate" href="https://github.com/r/p/releases/tag/app-v0.5.0"/></entry>'
            '</feed>'
        )
        payload = {
            self.ATOM: atom,
            self.LIST: json.dumps([{
                "tag_name": "app-v0.5.0",
                "assets": [{"name": "flush-0.5.0-setup.exe",
                            "browser_download_url": "https://example/flush-0.5.0-setup.exe",
                            "digest": "sha256:abc123"}],
            }]),
        }
        res = check_for_update("0.4.0", repo="r/p",
                               fetch=_fake_fetch(payload, fail={self.RELEASE, self.TAGS}))
        self.assertEqual(res.update.installer_url, "https://example/flush-0.5.0-setup.exe")
        self.assertEqual(res.update.sha256, "abc123")

    def test_semua_sumber_gagal_memberi_error_bukan_bohong_aman(self):
        res = check_for_update("0.4.0", repo="r/p",
                               fetch=_fake_fetch({}, fail={self.RELEASE, self.TAGS, self.RAW}))
        self.assertIsNone(res.update)
        self.assertIsNotNone(res.error)

    def test_override_url_json(self):
        payload = {"http://127.0.0.1:9/x.json":
                   json.dumps({"version": "9.9.9", "url": "https://example/x"})}
        res = check_for_update("0.4.0", repo="r/p",
                               override_url="http://127.0.0.1:9/x.json",
                               fetch=_fake_fetch(payload))
        self.assertEqual(res.update,
                         UpdateInfo(version="9.9.9", url="https://example/x",
                                    source="override"))

    def test_override_url_teks_polo(self):
        payload = {"http://127.0.0.1:9/v.txt": "v2.0.0"}
        res = check_for_update("1.9.0", repo="r/p",
                               override_url="http://127.0.0.1:9/v.txt",
                               fetch=_fake_fetch(payload))
        self.assertEqual(res.update.version, "2.0.0")

    def test_check_result_shape(self):
        self.assertIsInstance(CheckResult(), CheckResult)
        self.assertIsNone(CheckResult().update)


if __name__ == "__main__":
    unittest.main()
