"""Smoke shell PySide6 (offscreen): window, tabel live, dialog, format."""

from __future__ import annotations

import os
import tempfile
import unittest
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")  # smoke headless

from PySide6.QtWidgets import QApplication  # noqa: E402

from core.jobs import JobManager  # noqa: E402
from gui.add_dialog import AddDialog  # noqa: E402
from gui.window import MainWindow, fmt_bytes, fmt_speed  # noqa: E402
from tests.test_jobs import FakeRunner  # noqa: E402


class TestBridgeWiring(unittest.TestCase):
    """Window wajib menjalankan bridge WS ekstensi + memperlihatkan token."""

    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.dir = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.out = Path(self.dir.name)
        self.manager = JobManager(default_dir=self.out,
                                  runner=FakeRunner(steps=1, step_sleep=0.01))
        self.manager.start()
        self.addCleanup(self.dir.cleanup)
        self.addCleanup(self.manager.stop)

    def test_window_bridge_end_to_end(self):
        win = MainWindow(self.manager, ws_port=0)  # port ephemeral untuk test
        self.addCleanup(win.close)
        self.assertIsNotNone(win.bridge)
        labels = [a.text() for a in win._build_info_menu().actions()]
        self.assertTrue(any("Bridge ekstensi" in t for t in labels))
        self.assertTrue(any("Salin Token Bridge" in t for t in labels))
        self.assertTrue(any("Pasang Ekstensi Chrome" in t for t in labels))

        # end-to-end: klien WS pairing → add_task → job masuk manager
        from tests.test_bridge_ws import WsTestClient
        c = WsTestClient(win.bridge.port)
        self.addCleanup(c.close)
        c.handshake()
        c.send_json({"type": "hello", "token": win.bridge.token,
                     "client": "flush-extension", "version": "test"})
        self.assertEqual(c.recv_json()["type"], "hello_ok")
        c.send_json({"type": "add_task", "url": "https://cdn/z.mp4",
                     "dir": str(self.out)})
        resp = c.recv_json()
        self.assertEqual(resp["type"], "task_added")
        self.assertEqual(self.manager.get(resp["gid"]).kind, "file")


class TestGuiSmoke(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.dir = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.out = Path(self.dir.name)
        self.manager = JobManager(default_dir=self.out, runner=FakeRunner(steps=1, step_sleep=0.01))
        self.manager.start()
        self.addCleanup(self.dir.cleanup)
        self.addCleanup(self.manager.stop)

    def test_window_lists_jobs(self):
        win = MainWindow(self.manager, rpc_port=6800)
        gid = self.manager.submit("https://x/a.zip", name="a.zip")
        win.refresh()
        self.assertEqual(win.table.rowCount(), 1)
        self.assertEqual(win.table.item(0, 0).text(), "a.zip")
        self.assertEqual(win.table.item(0, 0).data(0x0100), gid)  # Qt.UserRole
        self.assertIn("RPC :6800", win.status.text())
        win.close()

    def test_window_updates_progress(self):
        win = MainWindow(self.manager)
        gid = self.manager.submit("https://x/b", name="b.bin")
        deadline_ok = False
        for _ in range(100):
            win.refresh()
            if win.table.item(0, 2).text() not in ("-", "0"):
                deadline_ok = True
                break
            self.app.processEvents()
            import time as _t
            _t.sleep(0.02)
        self.assertTrue(deadline_ok)
        win.close()

    def test_dialog_detects_stream(self):
        dialog = AddDialog(default_dir=str(self.out))
        dialog.url_edit.setText("https://x/master.m3u8?token=1")
        v = dialog.values()
        self.assertEqual(v["kind"], "stream")
        dialog.url_edit.setText("https://x/film.mp4")
        self.assertEqual(dialog.values()["kind"], "file")
        self.assertIsNone(dialog.values()["name"])

    def test_close_button_exits_not_hide_to_tray(self):
        """Tombol X wajib menutup app — bukan sembunyi ke tray (event di-accept)."""
        from PySide6.QtGui import QCloseEvent
        from PySide6.QtWidgets import QSystemTrayIcon

        win = MainWindow(self.manager)
        self.addCleanup(win.close)
        win.show()  # offscreen: tampilkan dulu supaya hide() kelihatan
        tray = QSystemTrayIcon(win.windowIcon(), win)
        tray.show()
        win.tray = tray  # perilaku lama: tray visible → hide + event.ignore()

        event = QCloseEvent()
        win.closeEvent(event)
        self.assertTrue(event.isAccepted())     # lama: di-ignore
        self.assertFalse(win.isHidden())        # lama: self.hide()
        self.assertFalse(win.timer.isActive())
        self.assertFalse(win._update_timer.isActive())

    def test_selection_roundtrip(self):
        win = MainWindow(self.manager)
        gid = self.manager.submit("https://x/c")
        win.refresh()
        win.table.selectRow(0)
        self.assertEqual(win._selected_gids(), [gid])
        win.close()

    def test_multi_select_delete(self):
        """Multiple-select delete: pilih 2 baris → Hapus bersihkan semua sekaligus."""
        from PySide6.QtCore import QItemSelectionModel

        win = MainWindow(self.manager)
        self.addCleanup(win.close)
        g1 = self.manager.submit("https://x/one.zip", name="one.zip")
        g2 = self.manager.submit("https://x/two.zip", name="two.zip")
        win.refresh()
        self.assertEqual(win.table.rowCount(), 2)
        win.table.selectRow(0)
        win.table.selectionModel().select(
            win.table.model().index(1, 0),
            QItemSelectionModel.Select | QItemSelectionModel.Rows,
        )
        self.assertEqual(win._selected_gids(), [g1, g2])
        win.refresh()  # multi-select wajib bertahan setelah tabel di-rebuild
        self.assertEqual(win._selected_gids(), [g1, g2])
        win.on_remove()
        self.assertEqual(win.table.rowCount(), 0)
        self.assertEqual(self.manager.snapshot(), [])

    def test_format_helpers(self):
        self.assertEqual(fmt_bytes(0), "-")
        self.assertEqual(fmt_bytes(1536), "1.5 KB")
        self.assertEqual(fmt_speed(0), "-")
        self.assertIn("/dtk", fmt_speed(1024))


    def test_add_url_auto_kind_no_nav(self):
        win = MainWindow(self.manager)
        self.addCleanup(win.close)
        # sidebar nav dibuang total (menu cuma berisi "Unduhan" — mengganggu)
        self.assertIsNone(win.navigationInterface)
        # "Cek Update" pindah ke menu Info di footer, beserta © STAR Corps Bks
        texts = [a.text() for a in win._build_info_menu().actions()]
        self.assertIn("Cek Update", texts)
        self.assertTrue(any("STAR Corps Bks" in t for t in texts))
        self.assertFalse(any("trademark" in t for t in texts))  # copyright cukup
        self.assertTrue(any("v" in t for t in texts))  # baris versi

        gid1 = win.add_url("https://example.com/film.mkv")
        gid2 = win.add_url("https://example.com/master.m3u8?tok=1")
        self.addCleanup(lambda: self.manager.remove(gid1))
        self.addCleanup(lambda: self.manager.remove(gid2))
        rows = {j["gid"]: j for j in self.manager.snapshot()}
        self.assertEqual(rows[gid1]["kind"], "file")
        self.assertEqual(rows[gid2]["kind"], "stream")

        self.assertIsNone(win.add_url("ftp://bukan/http"))  # ditolak JobError → None
        self.assertEqual(len(self.manager.snapshot()), 2)


class TestPlainNotes(unittest.TestCase):
    """Markdown catatan rilis → teks polos (bug demo: '**Full Changelog**')."""

    def test_real_world_changelog_line(self):
        from gui.updatedialog import plain_notes

        raw = ("**Full Changelog**: "
               "https://github.com/x/y/compare/app-v0.4.1...app-v0.4.2")
        self.assertEqual(
            plain_notes(raw),
            "Full Changelog: "
            "https://github.com/x/y/compare/app-v0.4.1...app-v0.4.2")

    def test_markdown_forms(self):
        from gui.updatedialog import plain_notes

        self.assertEqual(plain_notes("`code`"), "code")
        self.assertEqual(plain_notes("__tebal__"), "tebal")
        self.assertEqual(plain_notes("### Fitur\n- A\n* B"), "Fitur\n• A\n• B")
        self.assertEqual(plain_notes("[lihat](https://x)"), "lihat (https://x)")
        self.assertEqual(plain_notes("[](https://x)"), "https://x")
        self.assertEqual(plain_notes("<!-- generated -->isi"), "isi")
        self.assertEqual(plain_notes("  \n\n\n\nisi\n\n\n\n  "), "isi")


class TestResolveAddUrl(unittest.TestCase):
    """Wiring resolve halaman → submit (paritas webhost ekstensi)."""

    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.dir = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.out = Path(self.dir.name)
        self.manager = JobManager(
            default_dir=self.out, runner=FakeRunner(steps=1, step_sleep=0.01))
        self.manager.start()
        self.addCleanup(self.dir.cleanup)
        self.addCleanup(self.manager.stop)

    def test_add_url_resolves_page_with_referer(self):
        """URL halaman → resolve → job pakai media asli + Referer halaman."""
        from core import resolve as R

        self.addCleanup(setattr, R, "resolve_sync", R.resolve_sync)
        R.resolve_sync = lambda url, headers=None: [
            {"url": "https://cdn/film.mp4", "label": "720p", "kind": "video",
             "from": "config-file"}]
        win = MainWindow(self.manager)
        self.addCleanup(win.close)
        gid = win.add_url("https://detik.watch/abc")
        self.assertIsNotNone(gid)
        job = self.manager.get(gid)
        self.assertEqual(job.url, "https://cdn/film.mp4")
        self.assertEqual(job.headers.get("Referer"), "https://detik.watch/abc")
        self.manager.remove(gid)

    def test_add_url_direct_skips_resolve(self):
        """URL media langsung → tanpa resolve (cepat, tanpa jaringan)."""
        from core import resolve as R

        def bocor(url, headers=None):
            raise AssertionError("resolve tidak boleh dipanggil untuk URL langsung")

        self.addCleanup(setattr, R, "resolve_sync", R.resolve_sync)
        R.resolve_sync = bocor
        win = MainWindow(self.manager)
        self.addCleanup(win.close)
        gid = win.add_url("https://example.com/film2.mkv")
        self.assertIsNotNone(gid)
        self.assertEqual(self.manager.get(gid).url, "https://example.com/film2.mkv")
        self.manager.remove(gid)


class TestSingleInstance(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def test_acquire_forward_reply(self):
        import uuid

        from gui.instance import SingleInstance, forward

        name = f"dc-test-{uuid.uuid4().hex[:8]}"
        received: list = []
        first = SingleInstance(name, on_invocation=lambda p, reply: (
            received.append(p), reply({"ok": True, "gid": "abc"})))
        self.addCleanup(first.close)
        self.assertTrue(first.acquire())

        second = SingleInstance(name)  # tidak boleh dapat slot kedua
        self.assertFalse(second.acquire())

        reply = forward({"url": "https://x/film.mp4", "cwd": "C:/x"}, name=name)
        self.assertEqual(reply, {"ok": True, "gid": "abc"})
        self.assertEqual(received[0]["url"], "https://x/film.mp4")

    def test_forward_no_instance(self):
        import uuid

        from gui.instance import forward

        self.assertIsNone(forward({"url": "x"}, name=f"dc-kosong-{uuid.uuid4().hex[:8]}"))

    def test_handler_error_replied(self):
        import uuid

        from gui.instance import SingleInstance, forward

        name = f"dc-test-{uuid.uuid4().hex[:8]}"
        inst = SingleInstance(name, on_invocation=lambda p, reply: 1 / 0)
        self.addCleanup(inst.close)
        self.assertTrue(inst.acquire())
        reply = forward({"url": "x"}, name=name)
        self.assertIn("error", reply)


class TestDispatchInvocation(unittest.TestCase):
    """Buka app lagi saat sudah berjalan harus menampilkan jendela utama."""

    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def _fake_window(self):
        calls: list = []

        class FakeWindow:
            def showNormal(self): calls.append("showNormal")
            def raise_(self): calls.append("raise_")
            def activateWindow(self): calls.append("activateWindow")
            def refresh(self): calls.append("refresh")

        return FakeWindow(), calls

    def test_tanpa_url_jendela_tetap_ditampilkan(self):
        from gui.app import _dispatch_invocation

        window, calls = self._fake_window()
        replies: list = []
        _dispatch_invocation({"url": None, "cwd": "C:/x"}, replies.append,
                             window, manager=None)
        self.assertEqual(calls, ["showNormal", "raise_", "activateWindow"])
        self.assertEqual(replies, [{"ok": True}])

    def test_dengan_url_submit_lalu_jendela_ditampilkan(self):
        from typing import cast

        from core.jobs import JobManager
        from gui.app import _dispatch_invocation

        class FakeManager:
            default_dir = "C:/unduhan"
            def submit(self, url, dest_dir=None, kind=None):
                return "gid-1"

        window, calls = self._fake_window()
        replies: list = []
        _dispatch_invocation({"url": "https://x/film.mp4"}, replies.append,
                             window, cast(JobManager, FakeManager()))
        self.assertIn("refresh", calls)
        self.assertEqual(calls[0:3], ["showNormal", "raise_", "activateWindow"])
        self.assertEqual(replies, [{"ok": True, "gid": "gid-1"}])


if __name__ == "__main__":
    unittest.main()
