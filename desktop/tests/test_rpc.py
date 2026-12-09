"""Test RPC aria2-compatible + bridge (core/rpc.py)."""

from __future__ import annotations

import json
import tempfile
import time
import unittest
import urllib.request
from pathlib import Path

from core.jobs import JobManager
from core.rpc import RpcError, RpcServer, RpcService, parse_target
from tests.test_jobs import FakeRunner


class TestParseTarget(unittest.TestCase):
    def test_dir_and_out(self):
        folder, name = parse_target({"dir": "C:/unduh", "out": "film.mp4"}, "C:/default")
        self.assertEqual(Path(folder), Path("C:/unduh"))
        self.assertEqual(name, "film.mp4")

    def test_out_subfolder(self):
        folder, name = parse_target({"out": "sub/film.mp4"}, "C:/default")
        self.assertEqual(folder, str(Path("C:/default") / "sub"))
        self.assertEqual(name, "film.mp4")

    def test_traversal_rejected(self):
        with self.assertRaises(RpcError):
            parse_target({"out": "../jahat.mp4"}, "C:/default")
        with self.assertRaises(RpcError):
            parse_target({"out": "D:/drive/lewat.mp4"}, "C:/default")

    def test_no_out(self):
        folder, name = parse_target({}, "C:/default")
        self.assertEqual((Path(folder), name), (Path("C:/default"), ""))


class TestRpcService(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.out = Path(self.dir.name)
        self.runner = FakeRunner(steps=1, step_sleep=0.01)
        self.manager = JobManager(default_dir=self.out, runner=self.runner,
                                  state_path=self.out / "jobs.json")
        self.manager.start()
        # urutan cleanup LIFO: dir dibersihkan TERAKHIR setelah manager berhenti
        self.addCleanup(self.dir.cleanup)
        self.addCleanup(self.manager.stop)
        self.svc = RpcService(self.manager)

    def _call(self, method, params=None, req_id=1):
        msg = {"id": req_id, "jsonrpc": "2.0", "method": method,
               "params": params if params is not None else []}
        return self.svc.dispatch(json.dumps(msg))

    def _wait_complete(self, gid, timeout=5.0):
        deadline = time.time() + timeout
        while time.time() < deadline:
            if self.manager.get(gid).status == "complete":
                return
            time.sleep(0.02)
        raise AssertionError("job tidak complete")

    def test_get_version_and_session(self):
        r = self._call("aria2.getVersion")
        self.assertIn("flush/", r["result"]["version"])
        self.assertIn("sessionId", self._call("aria2.getSessionInfo")["result"])
        self.assertEqual(self._call("aria2.getGlobalOption")["result"]["dir"], str(self.out))

    def test_add_uri_full_options(self):
        params = [["https://x/film.mp4"], {
            "dir": str(self.out), "out": "nama.mp4",
            "header": ["Cookie: a=1"], "user-agent": "UA-Ku",
        }]
        r = self._call("aria2.addUri", params)
        gid = r["result"]
        self.assertEqual(len(gid), 16)  # gaya aria2: 16 hex
        self._wait_complete(gid)
        st = self._call("aria2.tellStatus", [gid])["result"]
        self.assertEqual(st["gid"], gid)
        self.assertEqual(st["status"], "complete")
        self.assertEqual(st["files"][0]["path"], str(self.out / "nama.mp4"))
        job = self.manager.get(gid)
        self.assertEqual(job.headers["Cookie"], "a=1")
        self.assertEqual(job.headers["User-Agent"], "UA-Ku")
        self.assertEqual(job.kind, "file")

    def test_add_uri_stream_autodetect(self):
        gid = self._call("aria2.addUri", [["https://x/master.m3u8"]])["result"]
        self.assertEqual(self.manager.get(gid).kind, "stream")

    def test_tell_active_waiting_stopped(self):
        gid = self._call("aria2.addUri", [["https://x/a"]])["result"]
        self._wait_complete(gid)
        stopped = self._call("aria2.tellStopped", [0, 10])["result"]
        self.assertEqual(stopped[0]["gid"], gid)
        self.assertEqual(self._call("aria2.tellActive")["result"], [])
        self.assertEqual(self._call("aria2.tellWaiting", [0, 10])["result"], [])

    def test_pause_unpause_remove_flow(self):
        slow = FakeRunner(steps=10, step_sleep=0.1)
        self.manager._runner = slow  # ganti runner lambat
        gid = self._call("aria2.addUri", [["https://x/lambat"]])["result"]
        time.sleep(0.15)
        self.assertEqual(self._call("aria2.pause", [gid])["result"], gid)
        deadline = time.time() + 5
        while self.manager.get(gid).status != "paused" and time.time() < deadline:
            time.sleep(0.02)
        self.assertEqual(self._call("aria2.unpause", [gid])["result"], gid)
        self.assertEqual(self._call("aria2.remove", [gid])["result"], gid)
        deadline = time.time() + 5
        while self.manager.get(gid) is not None and time.time() < deadline:
            time.sleep(0.02)
        self.assertIsNone(self.manager.get(gid))  # entri hilang dari daftar

    def test_global_stat(self):
        self._call("aria2.addUri", [["https://x/a"]])
        stat = self._call("aria2.getGlobalStat")["result"]
        for key in ("downloadSpeed", "numActive", "numWaiting", "numStopped"):
            self.assertIn(key, stat)
            self.assertIsInstance(stat[key], str)  # aria2: semua string

    def test_multicall(self):
        msg = {"id": 9, "jsonrpc": "2.0", "method": "system.multicall",
               "params": [[{"methodName": "aria2.getVersion"},
                           {"methodName": "method.ngawur"}]]}
        r = self.svc.dispatch(json.dumps(msg))
        self.assertEqual(r["result"][0][0]["version"].startswith("flush/"), True)
        self.assertEqual(r["result"][1]["code"], -32601)

    def test_error_envelope(self):
        self.assertEqual(self._call("method.ngawur")["error"]["code"], -32601)
        self.assertEqual(self.svc.dispatch("bukan json")["error"]["code"], -32700)
        self.assertEqual(self.svc.dispatch(json.dumps({"jsonrpc": "2.0"}))["error"]["code"], -32600)
        self.assertEqual(self._call("aria2.tellStatus", ["gakada"])["error"]["code"], 1)

    def test_token_auth(self):
        svc = RpcService(self.manager, secret="rahasia", unauthorized_delay=0)
        no_token = svc.dispatch(json.dumps({"id": 1, "jsonrpc": "2.0", "method": "aria2.getVersion"}))
        self.assertEqual(no_token["error"]["message"], "Unauthorized")
        with_token = svc.dispatch(json.dumps({
            "id": 1, "jsonrpc": "2.0", "method": "aria2.getVersion",
            "params": ["token:rahasia"]}))
        self.assertIn("version", with_token["result"])


class TestRpcServerHttp(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.out = Path(self.dir.name)
        self.manager = JobManager(default_dir=self.out,
                                  runner=FakeRunner(steps=1, step_sleep=0.01),
                                  state_path=self.out / "jobs.json")
        self.manager.start()
        # urutan cleanup LIFO: dir dibersihkan TERAKHIR setelah manager berhenti
        self.addCleanup(self.dir.cleanup)
        self.addCleanup(self.manager.stop)
        self.server = RpcServer(RpcService(self.manager), port=0)
        self.port = self.server.start()
        self.addCleanup(self.server.stop)
        self.base = f"http://127.0.0.1:{self.port}"

    def _post(self, path, payload):
        req = urllib.request.Request(
            self.base + path, data=json.dumps(payload).encode(),
            headers={"Content-Type": "application/json"}, method="POST")
        with urllib.request.urlopen(req, timeout=10) as resp:
            return resp.status, json.loads(resp.read())

    def test_ping(self):
        with urllib.request.urlopen(self.base + "/ping", timeout=10) as resp:
            data = json.loads(resp.read())
        self.assertTrue(data["ok"])

    def test_jsonrpc_over_http(self):
        status, data = self._post("/jsonrpc", {"id": 1, "jsonrpc": "2.0",
                                               "method": "aria2.getVersion"})
        self.assertEqual(status, 200)
        self.assertIn("flush/", data["result"]["version"])

    def test_bridge_add(self):
        status, data = self._post("/bridge/add", {
            "url": "https://x/video.m3u8", "name": "video", "dir": str(self.out)})
        self.assertEqual(status, 200)
        self.assertIn("gid", data)
        self.assertEqual(self.manager.get(data["gid"]).kind, "stream")

    def test_bridge_add_bad_body(self):
        _, data = self._post("/bridge/add", {"bukan": "url"})
        self.assertIn("error", data)

    def test_options_preflight_cors(self):
        req = urllib.request.Request(self.base + "/jsonrpc", method="OPTIONS")
        req.add_header("Origin", "chrome-extension://abc")
        req.add_header("Access-Control-Request-Method", "POST")
        with urllib.request.urlopen(req, timeout=10) as resp:
            self.assertEqual(resp.status, 204)
            self.assertEqual(resp.headers["Access-Control-Allow-Origin"], "*")


if __name__ == "__main__":
    unittest.main()
