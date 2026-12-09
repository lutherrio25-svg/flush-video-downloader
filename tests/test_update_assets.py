"""Test ekstraksi aset installer flush-*-setup.exe pada cek update."""

from __future__ import annotations

import json
import unittest

from core.update import check_for_update

_RELEASE = {
    "tag_name": "app-v0.5.0",
    "html_url": "https://github.com/x/y/releases/tag/app-v0.5.0",
    "body": "- perbaikan",
    "assets": [
        {"name": "flush-0.5.0-setup.exe",
         "browser_download_url": "https://dl.example/flush-0.5.0-setup.exe",
         "digest": "sha256:abc123def"},
    ],
}


class ReleaseAssetTests(unittest.TestCase):
    def test_rilis_dengan_aset_membawa_installer_dan_hash(self):
        r = check_for_update("0.4.0", fetch=lambda u, t: json.dumps(_RELEASE))
        self.assertIsNotNone(r.update)
        self.assertEqual(r.update.installer_url,
                         "https://dl.example/flush-0.5.0-setup.exe")
        self.assertEqual(r.update.sha256, "abc123def")

    def test_rilis_tanpa_aset_installer_url_kosong(self):
        release = dict(_RELEASE, assets=[])
        r = check_for_update("0.4.0", fetch=lambda u, t: json.dumps(release))
        self.assertIsNotNone(r.update)
        self.assertEqual(r.update.installer_url, "")

    def test_tag_di_enrich_dari_daftar_rilis(self):
        def fake(url, timeout):
            if "/tags" in url:
                return json.dumps([{"name": "app-v0.5.0"}])
            if url.endswith("/releases"):
                return json.dumps([_RELEASE])
            raise AssertionError(url)

        r = check_for_update("0.4.0", fetch=fake)
        self.assertIsNotNone(r.update)
        self.assertEqual(r.update.source, "tag")
        self.assertEqual(r.update.installer_url,
                         "https://dl.example/flush-0.5.0-setup.exe")
        self.assertEqual(r.update.sha256, "abc123def")

    def test_override_json_dengan_installer(self):
        payload = json.dumps({
            "version": "9.9.9",
            "url": "https://example/rilis",
            "installer_url": "https://example/flush-9.9.9-setup.exe",
            "sha256": "feedbeef",
            "notes": "uji",
        })
        r = check_for_update("0.4.0", override_url="https://override.test/u",
                             fetch=lambda u, t: payload)
        self.assertIsNotNone(r.update)
        self.assertEqual(r.update.installer_url, "https://example/flush-9.9.9-setup.exe")
        self.assertEqual(r.update.sha256, "feedbeef")
        self.assertEqual(r.update.notes, "uji")


if __name__ == "__main__":
    unittest.main()
