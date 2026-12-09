"""Bridge WebSocket persisten untuk ekstensi Flush — MIT © 2026 STAR Corps Bks.

Ekstensi Chrome (MV3) membuka koneksi WebSocket persisten ke app ini
(127.0.0.1, default port 6801) untuk mengirim hasil deteksi sumber media
dari halaman web langsung ke antrean unduh. App yang mengeksekusi unduhan
(CLI/GUI); ekstensi hanya lapisan penangkapan + pengiriman.

Protokol (JSON di frame teks WebSocket, RFC 6455 subset):

  -> {"type":"hello","token":"...","client":"flush-extension","version":"..."}
  <- {"type":"hello_ok","server":"flush","version":"..."}    atau
  <- {"type":"hello_err","error":"bad_token"}                (koneksi ditutup)

  -> {"type":"add_task","url":..., "name":?, "dir":?", "kind":?,
      "headers":?, "page":?, "echo_id":?, "resolve":?}
  <- {"type":"task_added","gid":...,"echo_id":?}             atau
  <- {"type":"task_err","error":...,"echo_id":?}

  Flag "resolve": true — url berupa halaman web (mis. link webhost);
  app menyelesaikannya lebih dulu lewat extractor halaman (core.resolve)
  lalu memilih sumber terbaik sebelum jadi tugas unduh.

  -> {"type":"bye"}  (penutupan anggun)

Pairing: token rahasia per-PC (lihat load_or_create_token) — dibaca user
dari GUI/CLI app lalu disimpan di ekstensi. Tanpa token valid, koneksi
ditolak; tidak ada jalur tanpa auth (bukan CORS bebas).

Implementasi stdlib murni (socket + hashlib + base64 + struct + secrets):
handshake Upgrade, frame teks (mask wajib dari klien), ping/pong keepalive,
close, rakitan fragmen, batas ukuran pesan. Tanpa ekstensi/permessage-deflate.
"""
from __future__ import annotations

import base64
import hashlib
import json
import os
import secrets
import select
import socket
import struct
import threading
from pathlib import Path
from typing import Callable
from urllib.parse import urlsplit

from core.jobs import JobError, JobManager

_WS_GUID = "258EAFA5-E914-47DA-95CA-C5AB0DC85B11"
MAX_MSG = 256 * 1024          # batas payload pesan (JSON kecil)
MAX_HANDSHAKE = 16 * 1024     # batas request handshake
HELLO_DEADLINE = 10.0         # detik — hello wajib datang sebelum ini
MAX_CLIENTS = 8

OP_CONT, OP_TEXT, OP_BIN, OP_CLOSE, OP_PING, OP_PONG = 0x0, 0x1, 0x2, 0x8, 0x9, 0xA


# ----------------------------------------------------------------- token

def default_state_dir() -> Path:
    """Folder state app (%LOCALAPPDATA%\\flush) — dipisah dari lokasi install."""
    base = os.environ.get("LOCALAPPDATA") or str(Path.home() / "AppData" / "Local")
    return Path(base) / "flush"


def load_or_create_token(state_path: Path | str | None = None) -> str:
    """Token pairing bridge: baca dari file, buat baru kalau belum ada."""
    path = Path(state_path) if state_path else default_state_dir() / "bridge_token.txt"
    try:
        tok = path.read_text(encoding="utf-8").strip()
        if tok:
            return tok
    except OSError:
        pass
    tok = secrets.token_urlsafe(18)
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(tok + "\n", encoding="utf-8")
    except OSError:
        pass  # state tidak bisa ditulis — token tetap berlaku untuk sesi ini
    return tok


# ------------------------------------------------------------- frame codec

def _recv_exact(sock: socket.socket, n: int) -> bytes:
    buf = b""
    while len(buf) < n:
        chunk = sock.recv(n - len(buf))
        if not chunk:
            raise ConnectionError("koneksi terputus")
        buf += chunk
    return buf


def _read_frame(sock: socket.socket) -> tuple[bool, int, bytes]:
    """Baca satu frame → (fin, opcode, payload). Mask klien dibuka di sini."""
    b1, b2 = _recv_exact(sock, 2)
    fin = bool(b1 & 0x80)
    opcode = b1 & 0x0F
    masked = bool(b2 & 0x80)
    length = b2 & 0x7F
    if length == 126:
        length = struct.unpack(">H", _recv_exact(sock, 2))[0]
    elif length == 127:
        length = struct.unpack(">Q", _recv_exact(sock, 8))[0]
    if length > MAX_MSG:
        raise ValueError("frame melebihi batas ukuran")
    mask = _recv_exact(sock, 4) if masked else None
    payload = _recv_exact(sock, length) if length else b""
    if mask is not None:
        payload = bytes(c ^ mask[i % 4] for i, c in enumerate(payload))
    return fin, opcode, payload


def _send_frame(sock: socket.socket, opcode: int, payload: bytes = b"",
                *, mask: bool = False) -> None:
    header = bytes([0x80 | opcode])
    ln = len(payload)
    mask_bit = 0x80 if mask else 0x00
    if ln < 126:
        header += bytes([mask_bit | ln])
    elif ln < 65536:
        header += bytes([mask_bit | 126]) + struct.pack(">H", ln)
    else:
        header += bytes([mask_bit | 127]) + struct.pack(">Q", ln)
    if mask:
        key = secrets.token_bytes(4)
        header += key
        payload = bytes(c ^ key[i % 4] for i, c in enumerate(payload))
    sock.sendall(header + payload)


def _send_json(sock: socket.socket, obj: dict) -> None:
    _send_frame(sock, OP_TEXT, json.dumps(obj).encode("utf-8"))


def _read_message(sock: socket.socket) -> tuple[int, bytes]:
    """Baca satu pesan utuh (termasuk rakitan fragmen) → (opcode, payload)."""
    fin, opcode, payload = _read_frame(sock)
    total = len(payload)
    base_op = opcode
    while not fin:
        fin, op2, chunk = _read_frame(sock)
        if op2 != OP_CONT:
            raise ValueError("fragmen tak berurutan")
        total += len(chunk)
        if total > MAX_MSG:
            raise ValueError("pesan melebihi batas ukuran")
        payload += chunk
    return base_op, payload


# ------------------------------------------------------------ server WS

class BridgeWsServer:
    """Server WebSocket localhost dengan pairing token + dispatch ke JobManager."""

    def __init__(
        self,
        manager: JobManager,
        *,
        host: str = "127.0.0.1",
        port: int = 6801,
        token: str | None = None,
        ping_interval: float = 30.0,
        on_event: Callable[[str, dict], None] | None = None,
        resolver: Callable[[str, dict], dict | None] | None = None,
    ) -> None:
        self.manager = manager
        self.host = host
        self.port = port
        self.token = token or load_or_create_token()
        self.ping_interval = ping_interval
        self.on_event = on_event
        self.resolver = resolver or _default_resolver
        self._sock: socket.socket | None = None
        self._thread: threading.Thread | None = None
        self._stop = threading.Event()
        self._lock = threading.Lock()
        self._clients = 0

    # ---------------------------------------------------------- lifecycle

    def start(self) -> int:
        if self._thread is not None:
            return self.port
        s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        s.bind((self.host, self.port))
        s.listen(8)
        self.port = s.getsockname()[1]
        self._sock = s
        self._stop.clear()
        self._thread = threading.Thread(target=self._accept_loop, daemon=True)
        self._thread.start()
        return self.port

    def stop(self) -> None:
        self._stop.set()
        if self._sock is not None:
            try:
                self._sock.close()
            except OSError:
                pass
            self._sock = None
        t, self._thread = self._thread, None
        if t is not None:
            t.join(timeout=3)

    @property
    def clients(self) -> int:
        with self._lock:
            return self._clients

    # ------------------------------------------------------------- loops

    def _accept_loop(self) -> None:
        assert self._sock is not None
        while not self._stop.is_set():
            try:
                conn, addr = self._sock.accept()
            except OSError:
                break
            if self.clients >= MAX_CLIENTS:
                try:
                    conn.close()
                except OSError:
                    pass
                continue
            threading.Thread(target=self._serve_client, args=(conn, addr),
                             daemon=True).start()

    def _serve_client(self, sock: socket.socket, addr) -> None:
        paired = False
        try:
            sock.settimeout(HELLO_DEADLINE)
            key = self._handshake(sock)
            self._send_101(sock, key)
            op, raw = _read_message(sock)
            hello = self._decode_json(op, raw)
            if not hello or hello.get("type") != "hello" \
                    or not secrets.compare_digest(
                        str(hello.get("token") or ""), self.token):
                _send_json(sock, {"type": "hello_err", "error": "bad_token"})
                return
            _send_json(sock, {"type": "hello_ok", "server": "flush",
                              "client_count": self.clients + 1})
            paired = True
            self._bump_clients(+1, addr)
            missed = 0
            while not self._stop.is_set():
                # select dulu: timeout keepalive hanya di BATAS pesan,
                # frame yang sedang dibaca tidak pernah terpotong timeout
                ready, _, _ = select.select([sock], [], [], self.ping_interval)
                if not ready:
                    missed += 1
                    if missed > 2:
                        break  # klien mati diam-diam
                    _send_frame(sock, OP_PING)
                    continue
                sock.settimeout(HELLO_DEADLINE)
                op, raw = _read_message(sock)
                missed = 0
                if op == OP_CLOSE:
                    try:
                        _send_frame(sock, OP_CLOSE)
                    except OSError:
                        pass
                    break
                if op == OP_PING:
                    _send_frame(sock, OP_PONG, raw)
                    continue
                if op == OP_PONG:
                    continue
                if op == OP_BIN:
                    break  # hanya JSON teks yang didukung
                msg = self._decode_json(op, raw)
                if msg is None:
                    continue
                if msg.get("type") == "bye":
                    break
                self._dispatch(sock, msg)
        except (OSError, ValueError, ConnectionError):
            pass  # koneksi rusak/ditutup — bukan error app
        finally:
            if paired:
                self._bump_clients(-1, addr)
            try:
                sock.close()
            except OSError:
                pass

    # ---------------------------------------------------------- handshake

    def _handshake(self, sock: socket.socket) -> str:
        """Baca request Upgrade, balikan Sec-WebSocket-Key klien."""
        buf = b""
        while b"\r\n\r\n" not in buf:
            chunk = sock.recv(4096)
            if not chunk:
                raise ConnectionError("handshake terputus")
            buf += chunk
            if len(buf) > MAX_HANDSHAKE:
                raise ValueError("handshake terlalu besar")
        headers: dict[str, str] = {}
        for line in buf.split(b"\r\n")[1:]:
            if b":" in line:
                k, v = line.split(b":", 1)
                headers[k.strip().lower().decode("latin-1")] = \
                    v.strip().decode("latin-1")
        if "websocket" not in headers.get("upgrade", "").lower():
            raise ValueError("bukan permintaan websocket")
        key = headers.get("sec-websocket-key", "")
        if not key:
            raise ValueError("sec-websocket-key kosong")
        return key

    def _send_101(self, sock: socket.socket, key: str) -> None:
        accept = base64.b64encode(
            hashlib.sha1((key + _WS_GUID).encode("latin-1")).digest()
        ).decode("latin-1")
        sock.sendall(
            b"HTTP/1.1 101 Switching Protocols\r\n"
            b"Upgrade: websocket\r\n"
            b"Connection: Upgrade\r\n"
            + f"Sec-WebSocket-Accept: {accept}\r\n\r\n".encode("latin-1")
        )

    # ---------------------------------------------------------- dispatch

    @staticmethod
    def _decode_json(op: int, raw: bytes) -> dict | None:
        if op != OP_TEXT:
            return None
        try:
            msg = json.loads(raw.decode("utf-8"))
        except (json.JSONDecodeError, UnicodeDecodeError):
            return None
        return msg if isinstance(msg, dict) else None

    def _dispatch(self, sock: socket.socket, msg: dict) -> None:
        echo = msg.get("echo_id")
        if msg.get("type") != "add_task":
            _send_json(sock, {"type": "task_err",
                              "error": f"tipe tak dikenal: {msg.get('type')!r}",
                              "echo_id": echo})
            return
        url = msg.get("url")
        if not isinstance(url, str) or not url.startswith(("http://", "https://")):
            _send_json(sock, {"type": "task_err", "error": "url tidak valid",
                              "echo_id": echo})
            return
        headers_raw = msg.get("headers")
        headers = dict(headers_raw) if isinstance(headers_raw, dict) else {}
        page = msg.get("page")
        if isinstance(page, str) and page.startswith(("http://", "https://")):
            headers.setdefault("Referer", page)
            parts = urlsplit(page)
            headers.setdefault("Origin", f"{parts.scheme}://{parts.netloc}")
        kind = msg.get("kind") or ""
        name = msg.get("name") or None
        if msg.get("resolve"):
            # url = halaman web → selesaikan dulu jadi media nyata
            best = self.resolver(url, headers)
            if not best:
                _send_json(sock, {"type": "task_err",
                                  "error": "tidak ada media di halaman",
                                  "echo_id": echo})
                return
            url = best.get("url") or url
            kind = kind or best.get("job_kind") or ""
            name = name or best.get("filename") or None
        if not kind:
            kind = ("stream"
                    if any(x in url.lower() for x in (".m3u8", ".mpd"))
                    else "file")
        if kind not in ("file", "stream"):
            _send_json(sock, {"type": "task_err",
                              "error": f"kind tidak dikenal: {kind!r}",
                              "echo_id": echo})
            return
        try:
            gid = self.manager.submit(
                url,
                dest_dir=(msg.get("dir") or None),
                name=name,
                kind=kind,
                headers=headers,
            )
        except JobError as e:
            _send_json(sock, {"type": "task_err", "error": str(e),
                              "echo_id": echo})
            return
        _send_json(sock, {"type": "task_added", "gid": gid, "echo_id": echo})

    # ------------------------------------------------------------ util

    def _bump_clients(self, delta: int, addr) -> None:
        with self._lock:
            self._clients += delta
            count = self._clients
        if self.on_event is not None:
            self.on_event("client", {"count": count, "addr": addr})


def _default_resolver(url: str, headers: dict) -> dict | None:
    """Resolver bawaan: core.resolve (extractor halaman webhost) → terbaik."""
    try:
        from core.resolve import job_kind_for, pick_best, resolve_sync
        best = pick_best(resolve_sync(url, headers=headers))
    except Exception:
        return None
    if not best:
        return None
    out = dict(best)
    out.setdefault("job_kind", job_kind_for(best))
    return out
