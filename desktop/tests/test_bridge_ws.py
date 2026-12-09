"""Test bridge WebSocket persisten + pairing (core/bridge_ws.py)."""

from __future__ import annotations

import base64
import json
import secrets
import socket
import struct
import tempfile
import time
import unittest
from pathlib import Path

from core.bridge_ws import (
    BridgeWsServer,
    load_or_create_token,
)
from core.jobs import JobManager
from tests.test_jobs import FakeRunner


class WsTestClient:
    """Klien WS minimal (stdlib) — mask frame persis perilaku browser.

    Implementasi independen dari server: handshake + frame ter-mask,
    auto-pong saat menerima ping (browser melakukan ini otomatis).
    """

    def __init__(self, port: int, host: str = "127.0.0.1") -> None:
        self.sock = socket.create_connection((host, port), timeout=5)
        self.sock.settimeout(5)

    # ---------------------------------------------------------- handshake

    def handshake(self) -> dict:
        key = base64.b64encode(secrets.token_bytes(16)).decode("latin-1")
        self.key = key
        self.sock.sendall((
            f"GET / HTTP/1.1\r\nHost: 127.0.0.1\r\nUpgrade: websocket\r\n"
            f"Connection: Upgrade\r\nSec-WebSocket-Key: {key}\r\n"
            f"Sec-WebSocket-Version: 13\r\n\r\n"
        ).encode("latin-1"))
        buf = b""
        while b"\r\n\r\n" not in buf:
            chunk = self.sock.recv(4096)
            if not chunk:
                raise ConnectionError("handshake terputus")
            buf += chunk
        head = buf.decode("latin-1")
        status = head.split("\r\n")[0]
        headers = {}
        for line in head.split("\r\n")[1:]:
            if ":" in line:
                k, v = line.split(":", 1)
                headers[k.strip().lower()] = v.strip()
        return {"status": status, "headers": headers}

    # -------------------------------------------------------------- frames

    def send_text(self, text: str) -> None:
        self._send(0x1, text.encode("utf-8"))

    def send_json(self, obj: dict) -> None:
        self.send_text(json.dumps(obj))

    def send_fragmented(self, text: str, parts: int = 2) -> None:
        raw = text.encode("utf-8")
        cut = len(raw) // parts
        self._send(0x1, raw[:cut], fin=False)
        self._send(0x0, raw[cut:], fin=True)

    def _send(self, opcode: int, payload: bytes, fin: bool = True) -> None:
        b1 = (0x80 if fin else 0x00) | opcode
        ln = len(payload)
        mask_bit = 0x80
        if ln < 126:
            header = bytes([b1, mask_bit | ln])
        elif ln < 65536:
            header = bytes([b1, mask_bit | 126]) + struct.pack(">H", ln)
        else:
            header = bytes([b1, mask_bit | 127]) + struct.pack(">Q", ln)
        key = secrets.token_bytes(4)
        payload = bytes(c ^ key[i % 4] for i, c in enumerate(payload))
        self.sock.sendall(header + key + payload)

    def recv_message(self, timeout: float = 5.0) -> tuple[int, bytes]:
        self.sock.settimeout(timeout)
        while True:
            op, payload = self._read_message()
            if op == 0x9:          # ping dari server → auto-pong (perilaku browser)
                self._send(0xA, payload)
                continue
            if op == 0xA:          # pong diam-diam di-skip
                continue
            return op, payload

    def recv_json(self, timeout: float = 5.0) -> dict:
        op, payload = self.recv_message(timeout)
        return json.loads(payload.decode("utf-8"))

    def _read_exact(self, n: int) -> bytes:
        buf = b""
        while len(buf) < n:
            chunk = self.sock.recv(n - len(buf))
            if not chunk:
                raise ConnectionError("koneksi terputus")
            buf += chunk
        return buf

    def _read_message(self) -> tuple[int, bytes]:
        fin, op, payload = self._read_frame()
        while not fin:
            fin, _, chunk = self._read_frame()
            payload += chunk
        return op, payload

    def _read_frame(self):
        b1, b2 = self._read_exact(2)
        fin = bool(b1 & 0x80)
        opcode = b1 & 0x0F
        length = b2 & 0x7F
        if length == 126:
            length = struct.unpack(">H", self._read_exact(2))[0]
        elif length == 127:
            length = struct.unpack(">Q", self._read_exact(8))[0]
        # frame server TIDAK di-mask
        payload = self._read_exact(length) if length else b""
        return fin, opcode, payload

    def close(self) -> None:
        try:
            self.sock.close()
        except OSError:
            pass


class BridgeWsTestCase(unittest.TestCase):
    """Fixture: manager + server di port ephemeral."""

    def setUp(self):
        self.dir = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.out = Path(self.dir.name)
        self.runner = FakeRunner(steps=1, step_sleep=0.01)
        self.manager = JobManager(default_dir=self.out, runner=self.runner,
                                  state_path=self.out / "jobs.json")
        self.manager.start()
        self.addCleanup(self.dir.cleanup)
        self.addCleanup(self.manager.stop)
        self.token = "token-uji-" + secrets.token_hex(4)
        self.server = BridgeWsServer(self.manager, port=0, token=self.token,
                                     ping_interval=0.4)
        self.server.start()
        self.addCleanup(self.server.stop)
        self._clients: list[WsTestClient] = []

    def client(self) -> WsTestClient:
        c = WsTestClient(self.server.port)
        self._clients.append(c)
        self.addCleanup(c.close)
        return c

    def paired_client(self) -> WsTestClient:
        c = self.client()
        c.handshake()
        c.send_json({"type": "hello", "token": self.token,
                     "client": "flush-extension", "version": "test"})
        resp = c.recv_json()
        self.assertEqual(resp["type"], "hello_ok")
        return c


class TestToken(unittest.TestCase):
    def test_create_and_stable(self):
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "bridge_token.txt"
            tok1 = load_or_create_token(path)
            tok2 = load_or_create_token(path)
            self.assertEqual(tok1, tok2)
            self.assertGreaterEqual(len(tok1), 16)

    def test_token_file_content_matches(self):
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "sub" / "bridge_token.txt"
            tok = load_or_create_token(path)
            self.assertEqual(path.read_text(encoding="utf-8").strip(), tok)


class TestPairing(BridgeWsTestCase):
    def test_pairing_ok(self):
        c = self.client()
        hs = c.handshake()
        self.assertIn("101", hs["status"])
        self.assertEqual(
            hs["headers"].get("sec-websocket-accept"),
            base64.b64encode(__import__("hashlib").sha1(
                (c.key +
                 "258EAFA5-E914-47DA-95CA-C5AB0DC85B11").encode("latin-1")
            ).digest()).decode("latin-1"),
        )
        c.send_json({"type": "hello", "token": self.token,
                     "client": "flush-extension", "version": "test"})
        resp = c.recv_json()
        self.assertEqual(resp["type"], "hello_ok")
        self.assertEqual(resp["server"], "flush")

    def test_pairing_bad_token(self):
        c = self.client()
        c.handshake()
        c.send_json({"type": "hello", "token": "salah", "client": "x"})
        resp = c.recv_json()
        self.assertEqual(resp["type"], "hello_err")
        self.assertEqual(resp["error"], "bad_token")
        # server menutup koneksi setelah menolak
        with self.assertRaises((ConnectionError, OSError)):
            c.send_json({"type": "hello", "token": self.token})
            c.recv_json(timeout=3)

    def test_hello_required_before_tasks(self):
        c = self.client()
        c.handshake()
        c.send_json({"type": "add_task", "url": "https://x/a.mp4"})
        # tanpa hello, koneksi ditutup (pesan pertama wajib hello)
        op, raw = c.recv_message(timeout=3)
        self.assertEqual(op, 0x1)
        msg = json.loads(raw.decode("utf-8"))
        self.assertIn(msg["type"], ("hello_err", "task_err"))

    def test_clients_count_tracks(self):
        c = self.paired_client()
        self.assertEqual(self.server.clients, 1)
        c.send_json({"type": "bye"})
        c.close()
        deadline = time.time() + 3
        while self.server.clients and time.time() < deadline:
            time.sleep(0.05)
        self.assertEqual(self.server.clients, 0)


class TestAddTask(BridgeWsTestCase):
    def test_add_task_file(self):
        c = self.paired_client()
        c.send_json({"type": "add_task", "url": "https://cdn/v.mp4",
                     "name": "video", "dir": str(self.out),
                     "page": "https://situs.tld/nonton/abc", "echo_id": 7})
        resp = c.recv_json()
        self.assertEqual(resp["type"], "task_added")
        self.assertEqual(resp["echo_id"], 7)
        job = self.manager.get(resp["gid"])
        self.assertEqual(job.kind, "file")
        self.assertEqual(job.name, "video")
        self.assertEqual(job.headers.get("Referer"), "https://situs.tld/nonton/abc")
        self.assertEqual(job.headers.get("Origin"), "https://situs.tld")

    def test_add_task_stream_autodetect(self):
        c = self.paired_client()
        c.send_json({"type": "add_task", "url": "https://cdn/master.m3u8",
                     "dir": str(self.out)})
        resp = c.recv_json()
        self.assertEqual(resp["type"], "task_added")
        self.assertEqual(self.manager.get(resp["gid"]).kind, "stream")

    def test_add_task_explicit_kind_mpd(self):
        c = self.paired_client()
        c.send_json({"type": "add_task", "url": "https://cdn/x.mpd",
                     "kind": "stream", "dir": str(self.out)})
        resp = c.recv_json()
        self.assertEqual(resp["type"], "task_added")
        self.assertEqual(self.manager.get(resp["gid"]).kind, "stream")

    def test_add_task_bad_url(self):
        c = self.paired_client()
        c.send_json({"type": "add_task", "url": "javascript:alert(1)",
                     "echo_id": 1})
        resp = c.recv_json()
        self.assertEqual(resp["type"], "task_err")
        self.assertEqual(resp["echo_id"], 1)

    def test_add_task_bad_kind(self):
        c = self.paired_client()
        c.send_json({"type": "add_task", "url": "https://x/a.mp4",
                     "kind": "teleport"})
        resp = c.recv_json()
        self.assertEqual(resp["type"], "task_err")

    def test_add_task_missing_url(self):
        c = self.paired_client()
        c.send_json({"type": "add_task", "echo_id": 2})
        resp = c.recv_json()
        self.assertEqual(resp["type"], "task_err")

    def test_unknown_type(self):
        c = self.paired_client()
        c.send_json({"type": "FLUSH_MISTERI"})
        resp = c.recv_json()
        self.assertEqual(resp["type"], "task_err")

    def test_headers_override_page(self):
        c = self.paired_client()
        c.send_json({"type": "add_task", "url": "https://cdn/a.mp4",
                     "page": "https://situs.tld/x",
                     "headers": {"Referer": "https://lain.tld/y"},
                     "dir": str(self.out)})
        resp = c.recv_json()
        self.assertEqual(resp["type"], "task_added")
        job = self.manager.get(resp["gid"])
        self.assertEqual(job.headers.get("Referer"), "https://lain.tld/y")

    def test_fragmented_message(self):
        c = self.paired_client()
        msg = json.dumps({"type": "add_task", "url": "https://cdn/f.mp4",
                          "dir": str(self.out)})
        c.send_fragmented(msg, parts=3)
        resp = c.recv_json()
        self.assertEqual(resp["type"], "task_added")


    def test_resolve_page_uses_resolver(self):
        # resolver dipasang (offline) → halaman webhost jadi media terbaik
        self.server.resolver = lambda url, headers: {
            "url": "https://cdn/final.mp4", "job_kind": "file",
            "filename": "video-final.mp4"}
        c = self.paired_client()
        c.send_json({"type": "add_task", "url": "https://webhost.tld/e/abc",
                     "resolve": True, "dir": str(self.out)})
        resp = c.recv_json()
        self.assertEqual(resp["type"], "task_added")
        job = self.manager.get(resp["gid"])
        self.assertEqual(job.url, "https://cdn/final.mp4")
        self.assertEqual(job.kind, "file")
        self.assertEqual(job.name, "video-final.mp4")

    def test_resolve_page_no_media(self):
        self.server.resolver = lambda url, headers: None
        c = self.paired_client()
        c.send_json({"type": "add_task", "url": "https://webhost.tld/kosong",
                     "resolve": True})
        resp = c.recv_json()
        self.assertEqual(resp["type"], "task_err")

    def test_resolve_infers_stream_from_result(self):
        self.server.resolver = lambda url, headers: {"url": "https://cdn/x.m3u8"}
        c = self.paired_client()
        c.send_json({"type": "add_task", "url": "https://webhost.tld/e/hls",
                     "resolve": True, "dir": str(self.out)})
        resp = c.recv_json()
        self.assertEqual(resp["type"], "task_added")
        self.assertEqual(self.manager.get(resp["gid"]).kind, "stream")


class TestKeepalive(BridgeWsTestCase):
    def test_connection_survives_idle_pings(self):
        # ping_interval 0.4s — biarkan idle > 2 siklus, koneksi harus tetap
        # hidup (server ping, klien auto-pong) dan masih bisa kirim tugas
        c = self.paired_client()
        time.sleep(1.2)
        c.send_json({"type": "add_task", "url": "https://cdn/idle.mp4",
                     "dir": str(self.out)})
        resp = c.recv_json()
        self.assertEqual(resp["type"], "task_added")


if __name__ == "__main__":
    unittest.main()
