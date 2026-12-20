"""RPC aria2-compatible (JSON-RPC 2.0) + bridge ekstensi — MIT.

Paritas app acuan (`app/services/aria2_rpc.py`): HTTP POST di 127.0.0.1, single +
batch request, `system.multicall`, auth `token:<secret>` sebagai param pertama.
Set method: aria2.getVersion / getGlobalOption / getSessionInfo / addUri
(sama dengan app acuan) DITAMBAH keluarga status-kontrol (tellStatus, tellActive,
tellWaiting, tellStopped, pause, unpause, remove, getGlobalStat) supaya klien
aria2 umum (aria2p, web UI) bisa mengendalikan penuh.

Bridge ekstensi (FLUSH): POST /bridge/add {"url", "name?", "dir?", "kind?"}
→ {"gid"}; GET /ping; CORS terbuka (asal ekstensi = chrome-extension://…).
"""

from __future__ import annotations

import json
import secrets
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path, PureWindowsPath
from typing import Any

from core.jobs import Job, JobError, JobManager

from core.settings import get_last_dir as _last_dir
from core.version import __version__

VERSION = f"flush/{__version__}"
UNAUTHORIZED_DELAY = 1.0


class RpcError(Exception):
    def __init__(self, message: str, code: int = 1):
        super().__init__(message)
        self.code = code


def _text(options: dict, key: str) -> str:
    value = options.get(key)
    return value if isinstance(value, str) else ""


def _headers_from_options(options: dict) -> dict[str, str]:
    raw = options.get("header")
    lines = [raw] if isinstance(raw, str) else [h for h in raw if isinstance(h, str)] if isinstance(raw, list) else []
    headers: dict[str, str] = {}
    for line in lines:
        name, sep, value = line.partition(":")
        if sep:
            headers[name.strip()] = value.strip()
    lower = {k.lower() for k in headers}
    if (ua := _text(options, "user-agent")) and "user-agent" not in lower:
        headers["User-Agent"] = ua
    if (ref := _text(options, "referer")) and "referer" not in lower:
        headers["Referer"] = ref
    return headers


def parse_target(options: dict, default_dir: str) -> tuple[str, str]:
    """`dir` + `out` aria2 → (folder tujuan, nama file). Validasi anti path-traversal."""
    directory = _text(options, "dir")
    folder = Path(directory) if directory else Path(default_dir)
    if directory and not folder.is_absolute():
        folder = Path(default_dir) / folder

    out = _text(options, "out")
    if not out:
        return str(folder), ""
    stripped = out.lstrip("/\\")
    parts = [p for p in stripped.replace("\\", "/").split("/") if p and p != "."]
    if not parts:
        return str(folder), ""
    if PureWindowsPath(stripped).drive or any(p == ".." for p in parts):
        raise RpcError("Invalid out path.")
    name = "" if out.endswith(("/", "\\")) else parts[-1]
    for p in (parts if not name else parts[:-1]):
        folder = folder / p
    return str(folder), name


def job_to_aria2(job: Job, keys: list[str] | None = None) -> dict[str, Any]:
    status_map = {"waiting": "waiting", "active": "active", "paused": "paused",
                  "complete": "complete", "error": "error", "removed": "removed"}
    total = job.total_bytes or 0
    done = min(job.completed_bytes, total) if total else job.completed_bytes
    out: dict[str, Any] = {
        "gid": job.gid,
        "status": status_map.get(job.status, "active"),
        "totalLength": str(total),
        "completedLength": str(done),
        "downloadSpeed": str(int(job.speed_bps)),
        "dir": job.dest_dir,
        "files": [{
            "index": "1",
            "path": job.result_path or str(Path(job.dest_dir) / (job.name or "")),
            "length": str(total),
            "completedLength": str(done),
            "selected": "true",
            "uris": [{"uri": job.url, "status": "used"}],
        }],
    }
    if job.error:
        out["errorMessage"] = job.error
    if keys:
        out = {k: v for k, v in out.items() if k in keys}
    return out


class RpcService:
    """Dispatch JSON-RPC murni (tanpa socket) — mudah diuji."""

    def __init__(
        self,
        manager: JobManager,
        *,
        secret: str = "",
        session_id: str | None = None,
        unauthorized_delay: float = UNAUTHORIZED_DELAY,
    ) -> None:
        self.manager = manager
        self.secret = secret
        self.session_id = session_id or secrets.token_hex(8)
        self.unauthorized_delay = unauthorized_delay

    # -- entry point

    def dispatch(self, message: str | bytes) -> dict | list:
        try:
            data = json.loads(message)
        except json.JSONDecodeError:
            return self._error(None, -32700, "Parse error")
        if isinstance(data, list):
            return [self._handle(req) for req in data if isinstance(req, dict)]
        if isinstance(data, dict):
            return self._handle(data)
        return self._error(None, -32600, "Invalid Request")

    def _handle(self, request: dict) -> dict:
        req_id = request.get("id")
        method = request.get("method")
        if not isinstance(method, str):
            return self._error(req_id, -32600, "Invalid Request")
        params = request.get("params", [])
        if not isinstance(params, list):
            return self._error(req_id, -32602, "Invalid params")
        try:
            result = self._method(method, params)
        except RpcError as e:
            return self._error(req_id, e.code, str(e))
        except JobError as e:
            return self._error(req_id, 1, str(e))
        return {"id": req_id, "jsonrpc": "2.0", "result": result}

    @staticmethod
    def _error(req_id: Any, code: int, message: str) -> dict:
        return {"id": req_id, "jsonrpc": "2.0", "error": {"code": code, "message": message}}

    # -- method table

    def _method(self, method: str, params: list) -> Any:
        token = ""
        if params and isinstance(params[0], str) and params[0].startswith("token:"):
            token, params = params[0].removeprefix("token:"), params[1:]
        if self.secret and not secrets.compare_digest(token, self.secret):
            time.sleep(self.unauthorized_delay)
            raise RpcError("Unauthorized")

        if method == "system.multicall":
            return self._multicall(params)
        match method:
            case "aria2.getVersion":
                return {"version": VERSION, "enabledFeatures": ["HTTPS"]}
            case "aria2.getGlobalOption":
                return {"dir": self.manager.default_dir}
            case "aria2.getSessionInfo":
                return {"sessionId": self.session_id}
            case "aria2.addUri":
                return self._add_uri(params)
            case "aria2.tellStatus":
                return self._tell_status(params)
            case "aria2.tellActive":
                return self._tell_filter("active", params)
            case "aria2.tellWaiting":
                return self._tell_range(("waiting", "paused"), params)
            case "aria2.tellStopped":
                return self._tell_range(("complete", "error", "removed"), params)
            case "aria2.pause" | "aria2.unpause" | "aria2.remove":
                gid = self._one_gid(params)
                ok = {"aria2.pause": self.manager.pause,
                      "aria2.unpause": self.manager.unpause,
                      "aria2.remove": self.manager.remove}[method](gid)
                if not ok:
                    raise RpcError(f"Cannot {method.split('.')[1]} GID {gid}.")
                return gid
            case "aria2.getGlobalStat":
                c = self.manager.counts()
                return {
                    "downloadSpeed": str(int(self.manager.total_speed())),
                    "numActive": str(c["active"]),
                    "numWaiting": str(c["waiting"] + c["paused"]),
                    "numStopped": str(c["complete"] + c["error"] + c["removed"]),
                    "numStoppedTotal": str(c["complete"] + c["error"] + c["removed"]),
                }
            case _:
                raise RpcError(f"No such method: {method}", code=-32601)

    def _multicall(self, params: list) -> list:
        if not params or not isinstance(params[0], list):
            raise RpcError("The parameter at 0 has wrong type.")
        results: list = []
        for call in params[0]:
            if not isinstance(call, dict):
                results.append({"code": 1, "message": "Invalid call"})
                continue
            name = call.get("methodName")
            call_params = call.get("params", [])
            try:
                results.append([self._method(name, call_params if isinstance(call_params, list) else [])])
            except RpcError as e:
                results.append({"code": e.code, "message": str(e)})
        return results

    def _add_uri(self, params: list) -> str:
        if not params:
            raise RpcError("The parameter at 0 is required but missing.")
        if not isinstance(params[0], list):
            raise RpcError("The parameter at 0 has wrong type.")
        uris = [u for u in params[0] if isinstance(u, str)]
        if not uris:
            raise RpcError("URI is not provided.")
        options = params[1] if len(params) > 1 else {}
        if not isinstance(options, dict):
            raise RpcError("The parameter at 1 has wrong type.")
        dest_dir, name = parse_target(options,
                                      _last_dir(self.manager.default_dir))
        kind = "stream" if any(x in uris[0].lower() for x in (".m3u8", ".mpd")) else "file"
        return self.manager.submit(
            uris[0], dest_dir=dest_dir, name=name or None, kind=kind,
            headers=_headers_from_options(options),
        )

    def _one_gid(self, params: list) -> str:
        if not params or not isinstance(params[0], str):
            raise RpcError("The parameter at 0 is required but missing.")
        return params[0]

    def _tell_status(self, params: list) -> dict:
        gid = self._one_gid(params)
        job = self.manager.get(gid)
        if job is None:
            raise RpcError(f"GID {gid} is not found.")
        keys = params[1] if len(params) > 1 and isinstance(params[1], list) else None
        return job_to_aria2(job, keys)

    def _tell_filter(self, status: str, params: list) -> list:
        keys = params[0] if params and isinstance(params[0], list) else None
        return [job_to_aria2(Job(**j), keys) for j in self.manager.snapshot() if j["status"] == status]

    def _tell_range(self, statuses: tuple[str, ...], params: list) -> list:
        try:
            offset = int(params[0]) if params else 0
            num = int(params[1]) if len(params) > 1 else 1
        except (TypeError, ValueError):
            raise RpcError("Invalid offset/num.")
        keys = params[2] if len(params) > 2 and isinstance(params[2], list) else None
        rows = [job_to_aria2(Job(**j), keys) for j in self.manager.snapshot() if j["status"] in statuses]
        if num < 0:
            return rows[offset:]
        return rows[offset:offset + num]


class RpcServer:
    """HTTP server stdlib di 127.0.0.1 — JSON-RPC + bridge ekstensi."""

    def __init__(self, service: RpcService, *, host: str = "127.0.0.1", port: int = 6800) -> None:
        self.service = service
        self.host = host
        self.port = port
        self._httpd: ThreadingHTTPServer | None = None
        self._thread: threading.Thread | None = None

    def start(self) -> int:
        service = self.service

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def _send(self, status: int, payload: dict | list, *, cors: bool = True) -> None:
                body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
                self.send_response(status)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                if cors:
                    self.send_header("Access-Control-Allow-Origin", "*")
                    self.send_header("Access-Control-Allow-Methods", "POST, GET, OPTIONS")
                    self.send_header("Access-Control-Allow-Headers", "Content-Type")
                self.end_headers()
                self.wfile.write(body)

            def do_OPTIONS(self):  # preflight ekstensi
                self.send_response(204)
                self.send_header("Access-Control-Allow-Origin", "*")
                self.send_header("Access-Control-Allow-Methods", "POST, GET, OPTIONS")
                self.send_header("Access-Control-Allow-Headers", "Content-Type")
                self.end_headers()

            def do_GET(self):
                if self.path.startswith("/ping"):
                    self._send(200, {"ok": True, "app": "flush", "version": VERSION})
                else:
                    self._send(404, {"error": "not found"})

            def do_POST(self):
                length = int(self.headers.get("Content-Length") or 0)
                raw = self.rfile.read(length) if length else b""
                if self.path.startswith("/bridge/add"):
                    self._send(200, self._bridge_add(raw))
                elif self.path.startswith("/jsonrpc") or self.path.startswith("/rpc") or self.path == "/":
                    self._send(200, service.dispatch(raw))
                else:
                    self._send(404, {"error": "not found"})

            def _bridge_add(self, raw: bytes) -> dict:
                try:
                    data = json.loads(raw or b"{}")
                    url = data["url"]
                    assert isinstance(url, str) and url
                except (json.JSONDecodeError, KeyError, AssertionError):
                    return {"error": "body harus {\"url\": ...}"}
                kind = data.get("kind") or ("stream" if any(x in url.lower() for x in (".m3u8", ".mpd")) else "file")
                try:
                    gid = service.manager.submit(
                        url,
                        dest_dir=data.get("dir") or None,
                        name=data.get("name") or None,
                        kind=kind,
                        headers=data.get("headers") or {},
                    )
                except JobError as e:
                    return {"error": str(e)}
                return {"gid": gid}

        self._httpd = ThreadingHTTPServer((self.host, self.port), Handler)
        self.port = self._httpd.server_address[1]
        self._thread = threading.Thread(target=self._httpd.serve_forever, daemon=True)
        self._thread.start()
        return self.port

    def stop(self) -> None:
        if self._httpd is not None:
            self._httpd.shutdown()
            self._httpd.server_close()
            self._httpd = None
        self._thread = None
