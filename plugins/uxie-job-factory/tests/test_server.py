from __future__ import annotations

import http.client
import json
import os
import shutil
import sys
import tempfile
import threading
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from ujf import db, paths, settings  # noqa: E402
from ujf.server import app  # noqa: E402

TOKEN = "test-token-123"


class _Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="ujf-test-")
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        patcher = mock.patch.dict(os.environ, {"UJF_HOME": self.tmp})
        patcher.start()
        self.addCleanup(patcher.stop)

    def start(self, idle_minutes=None):
        if idle_minutes is not None:
            conn = db.connect()
            settings.set(conn, "idle_minutes", idle_minutes)
            conn.close()
        server = app.make_server(db.connect, TOKEN)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()

        def cleanup():
            if thread.is_alive():
                server.shutdown()
                thread.join(5)
            server.server_close()

        self.addCleanup(cleanup)
        self.server, self.thread = server, thread
        self.port = server.server_address[1]
        return server

    def request(self, method, path, headers=None, body=None, host=None):
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=5)
        try:
            conn.putrequest(method, path, skip_host=True)
            conn.putheader("Host", host or "127.0.0.1:%d" % self.port)
            for key, value in (headers or {}).items():
                conn.putheader(key, value)
            if body is not None:
                conn.putheader("Content-Length", str(len(body)))
            conn.endheaders(body)
            response = conn.getresponse()
            return response.status, response.read(), response
        finally:
            conn.close()

    def post_headers(self, **override):
        headers = {"X-UJF-Token": TOKEN, "Origin": "http://127.0.0.1:%d" % self.port}
        headers.update(override)
        return {k: v for k, v in headers.items() if v is not None}


class ServerTest(_Base):
    def test_binds_loopback_only(self):
        server = self.start()
        self.assertEqual(server.server_address[0], "127.0.0.1")
        self.assertEqual(server.socket.getsockname()[0], "127.0.0.1")

    def test_page_gets_token_and_port_injected(self):
        self.start()
        for host in ("127.0.0.1:%d" % self.port, "localhost:%d" % self.port):
            status, body, response = self.request("GET", "/?t=" + TOKEN, host=host)
            self.assertEqual(status, 200)
            text = body.decode()
            self.assertIn('window.UJF_TOKEN="%s"' % TOKEN, text)
            self.assertIn("window.UJF_PORT=%d" % self.port, text)
            self.assertEqual(response.getheader("Cache-Control"), "no-store")
            self.assertEqual(response.getheader("Referrer-Policy"), "same-origin")

    def test_missing_token_403(self):
        self.start()
        for path in ("/", "/api/state", "/?t=", "/?t=wrong", "/api/state?t=wrong",
                     "/?t=%C3%A9", "/nope", "/?t=wrong&t=" + TOKEN):
            status, body, _ = self.request("GET", path)
            self.assertEqual(status, 403, path)
            self.assertNotIn(TOKEN.encode(), body)
        # POST needs the query token too, not only the header.
        status, _, _ = self.request("POST", "/api/stop", self.post_headers(), b"{}")
        self.assertEqual(status, 403)
        self.assertTrue(self.thread.is_alive())

    def test_other_methods_403(self):
        self.start()
        for method in ("HEAD", "PUT", "DELETE", "PATCH", "OPTIONS"):
            status, _, _ = self.request(method, "/?t=" + TOKEN)
            self.assertEqual(status, 403, method)

    def test_foreign_host_header_403(self):
        self.start()
        for host in ("evil.example:%d" % self.port, "127.0.0.1", "localhost:1",
                     "127.0.0.1.evil.example:%d" % self.port):
            status, body, _ = self.request("GET", "/?t=" + TOKEN, host=host)
            self.assertEqual(status, 403, host)
            self.assertNotIn(b"UJF_TOKEN", body)
        status, _, _ = self.request(
            "POST", "/api/stop?t=" + TOKEN, self.post_headers(), b"{}", host="evil.example")
        self.assertEqual(status, 403)
        self.assertTrue(self.thread.is_alive())

    def test_second_host_header_403(self):
        self.start()
        status, _, _ = self.request("GET", "/?t=" + TOKEN, {"Host": "evil.example"})
        self.assertEqual(status, 403)

    def test_post_without_header_token_403(self):
        self.start()
        for value in (None, "wrong", ""):
            status, _, _ = self.request(
                "POST", "/api/stop?t=" + TOKEN, self.post_headers(**{"X-UJF-Token": value}), b"{}")
            self.assertEqual(status, 403, repr(value))
        self.assertTrue(self.thread.is_alive())

    def test_post_foreign_origin_403(self):
        self.start()
        for origin in (None, "null", "http://evil.example",
                       "https://127.0.0.1:%d" % self.port, "http://127.0.0.1:1",
                       "http://localhost:%d" % self.port):  # does not match the Host used
            status, _, _ = self.request(
                "POST", "/api/stop?t=" + TOKEN, self.post_headers(Origin=origin), b"{}")
            self.assertEqual(status, 403, repr(origin))
        self.assertTrue(self.thread.is_alive())

    def test_bad_post_body_400(self):
        self.start()
        for body in (b"not json", b"[1]"):
            status, _, _ = self.request(
                "POST", "/api/edit?t=" + TOKEN, self.post_headers(), body)
            self.assertEqual(status, 400, body)

    def test_oversized_post_body_413(self):
        self.start()
        headers = self.post_headers(**{"Content-Length": str(app.MAX_BODY + 1)})
        status, _, _ = self.request("POST", "/api/edit?t=" + TOKEN, headers)
        self.assertEqual(status, 413)

    def test_stop_endpoint_stops(self):
        self.start()
        status, body, _ = self.request("POST", "/api/stop?t=" + TOKEN, self.post_headers(), b"{}")
        self.assertEqual(status, 200)
        self.assertEqual(json.loads(body), {"ok": True})
        self.thread.join(5)
        self.assertFalse(self.thread.is_alive())

    def test_idle_timeout_stops(self):
        self.start(idle_minutes=1 / 60)
        self.thread.join(5)
        self.assertFalse(self.thread.is_alive())

    def test_refused_requests_do_not_keep_server_alive(self):
        self.start(idle_minutes=1 / 60)
        for _ in range(30):
            if not self.thread.is_alive():
                break
            try:
                self.request("GET", "/?t=wrong")
            except OSError:
                break
            self.thread.join(0.1)
        self.thread.join(0.5)
        self.assertFalse(self.thread.is_alive())


class DetachedTest(_Base):
    def setUp(self):
        super().setUp()
        self.addCleanup(app.stop)  # runs before the temp dir is removed

    def get(self, info, token):
        self.port = info["port"]
        return self.request("GET", "/?t=" + token)[0]

    def test_run_detached_writes_state_and_stop_returns_true(self):
        info = app.run_detached()
        self.assertEqual(sorted(info), ["pid", "port", "started_at", "token"])
        self.assertEqual(json.loads(paths.server_state().read_text()), info)
        self.assertEqual(paths.server_state().stat().st_mode & 0o777, 0o600)
        self.assertNotEqual(info["pid"], os.getpid())
        self.assertEqual(self.get(info, info["token"]), 200)
        self.assertIs(app.stop(), True)
        self.assertFalse(paths.server_state().exists())
        with self.assertRaises(OSError):
            self.get(info, info["token"])
        self.assertIs(app.stop(), False)

    def test_second_run_replaces_the_first_with_a_new_token(self):
        first = app.run_detached()
        second = app.run_detached()
        self.assertNotEqual(first["token"], second["token"])
        with self.assertRaises(OSError):
            self.get(first, first["token"])
        self.assertEqual(self.get(second, second["token"]), 200)

    def test_stale_state_file_returns_false_and_is_removed(self):
        probe = app.make_server(db.connect, TOKEN)
        port = probe.server_address[1]
        probe.server_close()
        paths.server_state().write_text(json.dumps(
            {"port": port, "token": "x", "pid": 999999, "started_at": "2000-01-01T00:00:00Z"}))
        self.assertIs(app.stop(), False)
        self.assertFalse(paths.server_state().exists())


if __name__ == "__main__":
    unittest.main()
