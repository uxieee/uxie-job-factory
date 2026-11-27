"""The command center's local server: stdlib only, 127.0.0.1 only, token on every request."""
from __future__ import annotations

import hmac
import http.client
import json
import os
import secrets
import socketserver
import subprocess
import sys
import threading
import time
from datetime import date, datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Callable, Optional
from urllib.parse import parse_qs, urlsplit

from ujf import db, paths, settings

MAX_BODY = 1024 * 1024
_PLUGIN_ROOT = Path(__file__).resolve().parent.parent.parent
_PAGE = Path(__file__).resolve().parent / "static" / "command-center.html"
_PLACEHOLDER = "<!doctype html><html><head><title>Command center</title></head><body>Command center</body></html>"
_children = []


class _Server(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = False

    def server_bind(self):
        socketserver.TCPServer.server_bind(self)  # skip getfqdn(), which can be slow
        self.server_name, self.server_port = self.server_address[:2]

    def serve_forever(self, poll_interval=0.5):
        stopper = threading.Thread(target=self._watch_idle, daemon=True)
        stopper.start()
        try:
            super().serve_forever(poll_interval)
        finally:
            self._done.set()

    def _watch_idle(self):
        step = min(1.0, max(self.idle_seconds / 4.0, 0.05))
        while not self._done.wait(step):
            if time.monotonic() - self.last_activity > self.idle_seconds:
                self.shutdown()
                return


def _allowed_hosts(port: int):
    return ("127.0.0.1:%d" % port, "localhost:%d" % port)


def _same(a: str, b: str) -> bool:
    return hmac.compare_digest(a.encode("utf-8", "replace"), b.encode("utf-8", "replace"))


def _make_handler():
    class Handler(BaseHTTPRequestHandler):
        server_version = "ujf"
        sys_version = ""
        protocol_version = "HTTP/1.0"
        timeout = 10

        def log_message(self, *args):  # the URL carries the token: never log it
            pass

        # -- helpers -------------------------------------------------------
        def _send(self, status, body: bytes, ctype="application/json"):
            self.send_response(status)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("Referrer-Policy", "same-origin")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("X-Frame-Options", "DENY")
            self.end_headers()
            if self.command != "HEAD":
                self.wfile.write(body)

        def _json(self, status, obj):
            self._send(status, json.dumps(obj).encode("utf-8"))

        def _refuse(self):
            self._json(403, {"error": "forbidden"})

        def _checked(self, post: bool) -> Optional[str]:
            """Return the path when every check passes, else None (the caller refuses)."""
            srv = self.server
            hosts = self.headers.get_all("Host") or []
            if len(hosts) != 1 or hosts[0] not in _allowed_hosts(srv.server_address[1]):
                return None
            parts = urlsplit(self.path)
            tokens = parse_qs(parts.query).get("t", [])
            if len(tokens) != 1 or not _same(tokens[0], srv.token):
                return None
            if post:
                if not _same(self.headers.get("X-UJF-Token") or "", srv.token):
                    return None
                if self.headers.get("Origin") != "http://" + hosts[0]:
                    return None
            srv.last_activity = time.monotonic()
            return parts.path

        # -- verbs ---------------------------------------------------------
        def do_GET(self):
            path = self._checked(post=False)
            if path is None:
                return self._refuse()
            if path == "/":
                return self._page()
            if path == "/api/state":
                return self._call("state")
            self._json(404, {"error": "not found"})

        def do_POST(self):
            path = self._checked(post=True)
            if path is None:
                return self._refuse()
            if path not in ("/api/edit", "/api/settings", "/api/stop"):
                return self._json(404, {"error": "not found"})
            try:
                length = int(self.headers.get("Content-Length") or 0)
            except ValueError:
                return self._json(400, {"error": "bad length"})
            if length < 0:
                return self._json(400, {"error": "bad length"})
            if length > MAX_BODY:
                return self._json(413, {"error": "too large"})
            raw = self.rfile.read(length) if length else b""
            if path == "/api/stop":
                self._json(200, {"ok": True})
                threading.Thread(target=self.server.shutdown, daemon=True).start()
                return
            try:
                body = json.loads(raw.decode("utf-8"))
            except ValueError:
                return self._json(400, {"error": "bad json"})
            if not isinstance(body, dict):
                return self._json(400, {"error": "bad json"})
            self._call("edit" if path == "/api/edit" else "save_setting", body)

        def _other(self):
            self._refuse()

        do_HEAD = do_PUT = do_DELETE = do_PATCH = do_OPTIONS = _other

        # -- work ----------------------------------------------------------
        def _page(self):
            html = _PAGE.read_text(encoding="utf-8") if _PAGE.exists() else _PLACEHOLDER
            inject = '<script>window.UJF_TOKEN=%s;window.UJF_PORT=%d;</script>' % (
                json.dumps(self.server.token), self.server.server_address[1])
            html = html.replace("<head>", "<head>" + inject, 1) if "<head>" in html else inject + html
            self._send(200, html.encode("utf-8"), "text/html; charset=utf-8")

        def _call(self, name, body=None):
            try:
                from ujf.server import api  # built in T15
                fn = getattr(api, name)
            except (ImportError, AttributeError):
                return self._json(501, {"error": "not available"})
            conn = None
            try:
                conn = self.server.conn_factory()
                if name == "state":
                    result = fn(conn, date.today())
                    return self._json(200, result)
                status, payload = fn(conn, body)
                return self._json(status, payload)
            except Exception:
                return self._json(500, {"error": "server error"})
            finally:
                if conn is not None:
                    conn.close()

    return Handler


def make_server(conn_factory: Callable, token: str, port: int = 0) -> ThreadingHTTPServer:
    """A server bound to 127.0.0.1. `conn_factory()` gives a fresh connection per request."""
    server = _Server(("127.0.0.1", port), _make_handler())
    server.token = token
    server.conn_factory = conn_factory
    server._done = threading.Event()
    server.last_activity = time.monotonic()
    try:
        conn = conn_factory()
        try:
            minutes = float(settings.get(conn, "idle_minutes"))
        finally:
            conn.close()
    except Exception:
        minutes = 30.0
    server.idle_seconds = (minutes if minutes > 0 else 30.0) * 60.0
    return server


# -- running detached --------------------------------------------------------
def _now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _read_state() -> Optional[dict]:
    try:
        return json.loads(paths.server_state().read_text())
    except (OSError, ValueError):
        return None


def _serve() -> int:
    """Child process: run until stopped, keeping server.json while alive."""
    token = secrets.token_urlsafe(24)
    server = make_server(db.connect, token)
    info = {"port": server.server_address[1], "token": token, "pid": os.getpid(), "started_at": _now()}
    state = paths.server_state()
    tmp = state.with_name(state.name + ".%d.tmp" % os.getpid())
    fd = os.open(str(tmp), os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w") as f:
        json.dump(info, f)
    os.replace(str(tmp), str(state))
    try:
        server.serve_forever()
    finally:
        server.server_close()
        current = _read_state()
        if current and current.get("pid") == os.getpid():
            try:
                state.unlink()
            except OSError:
                pass
    return 0


def run_detached() -> dict:
    """Start the server in its own process; return {port, token, pid, started_at}."""
    stop()  # one server at a time, so every run gets a fresh token
    env = dict(os.environ)
    env["PYTHONPATH"] = str(_PLUGIN_ROOT) + (os.pathsep + env["PYTHONPATH"] if env.get("PYTHONPATH") else "")
    proc = subprocess.Popen(
        [sys.executable, "-m", "ujf.server.app"], cwd=str(_PLUGIN_ROOT), env=env,
        stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        start_new_session=True)
    _children.append(proc)
    deadline = time.monotonic() + 10
    while time.monotonic() < deadline:
        info = _read_state()
        if info and info.get("pid") == proc.pid:
            return info
        if proc.poll() is not None:
            break
        time.sleep(0.05)
    raise RuntimeError("the command center server did not start")


def stop() -> bool:
    """Stop the running server. True if one was running and stopped."""
    info = _read_state()
    if not info:
        return False
    stopped = False
    try:
        conn = http.client.HTTPConnection("127.0.0.1", int(info["port"]), timeout=5)
        try:
            host = "127.0.0.1:%d" % int(info["port"])
            conn.putrequest("POST", "/api/stop?t=" + str(info["token"]), skip_host=True)
            conn.putheader("Host", host)
            conn.putheader("X-UJF-Token", str(info["token"]))
            conn.putheader("Origin", "http://" + host)
            conn.putheader("Content-Length", "2")
            conn.endheaders(b"{}")
            stopped = conn.getresponse().status == 200
        finally:
            conn.close()
    except (OSError, ValueError, KeyError, http.client.HTTPException):
        stopped = False
    if stopped:
        deadline = time.monotonic() + 5
        while time.monotonic() < deadline and _read_state() is not None:
            time.sleep(0.05)
    else:
        current = _read_state()  # stale file: nothing answered, so clear it
        if current == info:
            try:
                paths.server_state().unlink()
            except OSError:
                pass
    for proc in list(_children):
        if proc.pid == info.get("pid"):
            try:
                proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                continue
            _children.remove(proc)
    return stopped


if __name__ == "__main__":
    sys.exit(_serve())
