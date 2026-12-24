"""Live UI integration tests: real HTTP uvicorn server + real frontend ES modules (and Edge CDP when supported)."""
from __future__ import annotations

import base64
import json
import os
import shutil
import socket
import struct
import subprocess
import tempfile
import threading
import time
import unittest
import urllib.parse
import urllib.request
from pathlib import Path
from unittest import mock

import uvicorn

from codelens import server
from tests.helpers import TempProject


def find_browser() -> str | None:
    for cmd in ("msedge", "chrome", "chromium", "google-chrome"):
        hit = shutil.which(cmd)
        if hit:
            return hit
    for p in (
        r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
        r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
        r"C:\Program Files\Google\Chrome\Application\chrome.exe",
        r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
    ):
        if Path(p).is_file():
            return p
    return None


def free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


class MiniCDP:
    """Minimal stdlib RFC6455 WebSocket + CDP client."""

    def __init__(self, ws_url: str, timeout: float = 5.0):
        u = urllib.parse.urlparse(ws_url)
        host, port = u.hostname, u.port
        path = u.path + (f"?{u.query}" if u.query else "")
        self.sock = socket.create_connection((host, port), timeout=timeout)
        key = base64.b64encode(os.urandom(16)).decode()
        req = (
            f"GET {path} HTTP/1.1\r\n"
            f"Host: {host}:{port}\r\n"
            f"Upgrade: websocket\r\n"
            f"Connection: Upgrade\r\n"
            f"Sec-WebSocket-Key: {key}\r\n"
            f"Sec-WebSocket-Version: 13\r\n\r\n"
        )
        self.sock.sendall(req.encode())
        buf = b""
        while b"\r\n\r\n" not in buf:
            buf += self.sock.recv(4096)
        if b"101 " not in buf.split(b"\r\n", 1)[0]:
            raise RuntimeError(f"WebSocket handshake failed: {buf[:200]!r}")
        self._extra = buf.split(b"\r\n\r\n", 1)[1]
        self._next_id = 0
        self.events: list[dict] = []

    def close(self):
        try:
            self.sock.close()
        except OSError:
            pass

    def _read_exact(self, n: int) -> bytes:
        while len(self._extra) < n:
            chunk = self.sock.recv(max(4096, n - len(self._extra)))
            if not chunk:
                raise EOFError("WebSocket closed")
            self._extra += chunk
        out, self._extra = self._extra[:n], self._extra[n:]
        return out

    def _send_text(self, text: str):
        data = text.encode("utf-8")
        hdr = bytearray([0x81])
        n = len(data)
        if n < 126:
            hdr.append(0x80 | n)
        elif n < 65536:
            hdr.append(0x80 | 126)
            hdr.extend(struct.pack(">H", n))
        else:
            hdr.append(0x80 | 127)
            hdr.extend(struct.pack(">Q", n))
        mask = os.urandom(4)
        hdr.extend(mask)
        masked = bytes(b ^ mask[i & 3] for i, b in enumerate(data))
        self.sock.sendall(bytes(hdr) + masked)

    def _recv_message(self) -> str:
        msg = bytearray()
        while True:
            b1, b2 = self._read_exact(2)
            fin = (b1 & 0x80) != 0
            op = b1 & 0x0F
            ln = b2 & 0x7F
            if ln == 126:
                (ln,) = struct.unpack(">H", self._read_exact(2))
            elif ln == 127:
                (ln,) = struct.unpack(">Q", self._read_exact(8))
            if b2 & 0x80:
                mask = self._read_exact(4)
                raw = self._read_exact(ln)
                payload = bytes(b ^ mask[i & 3] for i, b in enumerate(raw))
            else:
                payload = self._read_exact(ln)
            if op == 0x8:
                raise EOFError("WebSocket close frame")
            if op == 0x9:
                continue
            msg.extend(payload)
            if fin and op in (0x1, 0x0):
                return msg.decode("utf-8", "replace")

    def call(self, method: str, params: dict | None = None, session_id: str | None = None) -> dict:
        self._next_id += 1
        cid = self._next_id
        msg = {"id": cid, "method": method, "params": params or {}}
        if session_id:
            msg["sessionId"] = session_id
        self._send_text(json.dumps(msg))
        while True:
            raw = self._recv_message()
            data = json.loads(raw)
            if data.get("id") == cid:
                if "error" in data:
                    raise RuntimeError(f"CDP {method} error: {data['error']}")
                return data.get("result", {})
            self.events.append(data)


def _sample_project() -> TempProject:
    return TempProject({
        "db/schema.sql": "CREATE TABLE orders (id INT PRIMARY KEY, status TEXT);\n",
        "app/models.py": (
            "class Order:\n"
            "    def __init__(self, oid):\n"
            "        self.id = oid\n"
            "        self.status = 'new'\n"
            "    def mark_paid(self):\n"
            "        self.status = 'paid'\n"
        ),
        "app/dup.py": (
            "class Order:\n"
            "    def __init__(self, tag):\n"
            "        self.tag = tag\n"
        ),
        "app/service.py": (
            "from .models import Order\n\n"
            "class Storage:\n"
            "    def save(self, x):\n"
            "        return x\n\n"
            "class SqlStorage(Storage):\n"
            "    def save(self, x):\n"
            "        return x + 1\n\n"
            "def run_checkout(oid, store: Storage):\n"
            "    o = Order(oid)\n"
            "    o.mark_paid()\n"
            "    return store.save(o.id)\n"
        ),
    }, name="ui-smoke")


class BrowserUiSmokeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.td = tempfile.mkdtemp()
        cls.tp = _sample_project()
        cls.srv_port = free_port()
        cls.patcher = mock.patch.object(server, "RECENT", Path(cls.td) / "recent.json")
        cls.patcher.start()

        cfg = uvicorn.Config(
            server.app, host="127.0.0.1", port=cls.srv_port,
            log_level="critical", access_log=False, lifespan="off",
            timeout_keep_alive=1, timeout_graceful_shutdown=0.1,
        )
        cls.uv = uvicorn.Server(cfg)
        cls.uv.install_signal_handlers = lambda: None
        cls.srv_thread = threading.Thread(target=cls.uv.run, daemon=True)
        cls.srv_thread.start()

        for _ in range(50):
            try:
                with urllib.request.urlopen(f"http://127.0.0.1:{cls.srv_port}/api/home", timeout=0.5) as r:
                    if r.status == 200:
                        return
            except Exception:
                time.sleep(0.1)
        raise RuntimeError("Uvicorn test server failed to start")

    @classmethod
    def tearDownClass(cls):
        cls.uv.force_exit = True
        cls.uv.should_exit = True
        cls.srv_thread.join(timeout=2)
        cls.patcher.stop()
        cls.tp.close()
        shutil.rmtree(cls.td, ignore_errors=True)

    def test_frontend_modules_and_reload_against_live_server(self):
        if not shutil.which("node"):
            self.skipTest("Node.js not found")
        storage_save = next(
            s.id for s in self.tp.project.linker.symbols.values()
            if s.name == "save" and "SqlStorage" not in s.qual
        )
        checkout_sid = self.tp.sid_of("run_checkout", "app/service.py")
        harness = Path(__file__).with_name("ui_harness.mjs")
        res = subprocess.run(
            ["node", str(harness), f"http://127.0.0.1:{self.srv_port}", self.tp.project.id, str(self.tp.root), checkout_sid, storage_save],
            capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=30,
        )
        self.assertEqual(res.returncode, 0, f"ui_harness failed:\nSTDOUT:\n{res.stdout}\nSTDERR:\n{res.stderr}")
        self.assertIn("UI_HARNESS_OK", res.stdout)

    @unittest.skipUnless(os.environ.get("CODELENS_BROWSER_TESTS") == "1", "Set CODELENS_BROWSER_TESTS=1 to run full headless Chrome/Edge CDP test outside sandbox")
    def test_headless_browser_cdp_when_renderer_available(self):
        browser = find_browser()
        if not browser:
            self.skipTest("Chrome/Edge binary not found")

        profile_dir = tempfile.mkdtemp()
        cdp_port = free_port()
        flags = getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
        proc = subprocess.Popen(
            [
                browser, "--headless=new", "--disable-gpu", "--no-first-run",
                "--no-default-browser-check", f"--user-data-dir={profile_dir}",
                f"--remote-debugging-port={cdp_port}", "--remote-allow-origins=*", "about:blank",
            ],
            stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            creationflags=flags,
        )

        def cleanup_browser():
            if os.name == "nt":
                subprocess.run(["taskkill", "/F", "/T", "/PID", str(proc.pid)], capture_output=True)
            else:
                proc.terminate()
                proc.wait(timeout=5)
            time.sleep(0.2)
            shutil.rmtree(profile_dir, ignore_errors=True)

        self.addCleanup(cleanup_browser)

        bws = None
        for _ in range(40):
            try:
                with urllib.request.urlopen(f"http://127.0.0.1:{cdp_port}/json/version", timeout=0.5) as r:
                    bws = json.loads(r.read().decode())["webSocketDebuggerUrl"]
                    break
            except Exception:
                time.sleep(0.15)
        self.assertIsNotNone(bws, "Headless browser CDP endpoint did not start")

        cdp = MiniCDP(bws, timeout=1.5)
        self.addCleanup(cdp.close)
        ver = cdp.call("Browser.getVersion")
        self.assertIn("product", ver)

        target = cdp.call("Target.createTarget", {"url": f"http://127.0.0.1:{self.srv_port}/#/{urllib.parse.quote(self.tp.project.id)}/start"})
        sid = cdp.call("Target.attachToTarget", {"targetId": target["targetId"], "flatten": True})["sessionId"]
        try:
            cdp.call("Runtime.enable", session_id=sid)
            probe = cdp.call("Runtime.evaluate", {"expression": "location.hash", "returnByValue": True}, session_id=sid)
        except TimeoutError:
            self.skipTest("Browser renderer subprocess blocked by OS terminal sandbox")
        self.assertIn("start", probe.get("result", {}).get("value", ""))

        # Wait for full app mount in real Chromium/Edge renderer
        cdp.sock.settimeout(15.0)
        deadline = time.monotonic() + 15.0
        while time.monotonic() < deadline:
            r = cdp.call("Runtime.evaluate", {"expression": "document.querySelector('.ways')?.innerText || ''", "returnByValue": True}, session_id=sid)
            if "Data & State" in (r.get("result", {}).get("value") or ""):
                break
            time.sleep(0.15)
        else:
            self.fail("Real browser did not render Data & State on Start here")

        bad = [
            ev for ev in cdp.events
            if ev.get("method") == "Runtime.exceptionThrown"
            or (ev.get("method") == "Runtime.consoleAPICalled" and ev.get("params", {}).get("type") == "error")
        ]
        self.assertEqual(bad, [], f"Browser runtime errors: {bad}")


if __name__ == "__main__":
    unittest.main()
