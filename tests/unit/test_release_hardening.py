"""Regression tests for startup error reporting, safe redirects, and path containment."""
from __future__ import annotations

import contextlib
import http.client
import http.server
import io
import os
import subprocess
import sys
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from pathlib import Path
from typing import cast
from unittest import mock

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from modelport.core.discovery import _SafeRedirectHandler, fetch_json
from modelport.core.paths import is_path_inside, validate_config_path
from modelport.core.planner import Planner
from modelport.core.store import Store
from modelport.core.util import UserError
from modelport.core.vault import Vault
from modelport.ui import main as ui_main


class _RedirectServer(http.server.ThreadingHTTPServer):
    daemon_threads = True
    target: str
    seen: dict[str, str]


class _RedirectHandler(http.server.BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, format, *args):
        return

    def do_GET(self):
        server = cast("_RedirectServer", self.server)
        if self.path == "/start":
            self.send_response(302)
            self.send_header("Location", server.target)
            self.send_header("Content-Length", "0")
            self.end_headers()
            return
        server.seen.update({k.lower(): v for k, v in self.headers.items()})
        body = b'{"data": []}'
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


def _start_redirect_server() -> _RedirectServer:
    server = _RedirectServer(("127.0.0.1", 0), _RedirectHandler)
    server.target = ""
    server.seen = {}
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server


_CONNECTION = {"protocol": "openai-chat", "headers": {"X-Custom-Secret": "s3cr3t"}}


class RedirectSafetyTests(unittest.TestCase):
    def test_same_origin_redirect_keeps_auth_headers(self):
        server = _start_redirect_server()
        try:
            server.target = f"http://127.0.0.1:{server.server_port}/landed"
            result = fetch_json(
                f"http://127.0.0.1:{server.server_port}/start",
                connection=_CONNECTION,
                api_key="KEY-123",
            )
            self.assertEqual(result["status"], 200)
            self.assertEqual(server.seen.get("authorization"), "Bearer KEY-123")
            self.assertEqual(server.seen.get("x-custom-secret"), "s3cr3t")
        finally:
            server.shutdown()
            server.server_close()

    def test_cross_origin_redirect_strips_auth_headers(self):
        first = _start_redirect_server()
        second = _start_redirect_server()
        try:
            first.target = f"http://127.0.0.1:{second.server_port}/landed"
            result = fetch_json(
                f"http://127.0.0.1:{first.server_port}/start",
                connection=_CONNECTION,
                api_key="KEY-123",
            )
            self.assertEqual(result["status"], 200)
            self.assertNotIn("authorization", second.seen)
            self.assertNotIn("x-api-key", second.seen)
            self.assertNotIn("x-custom-secret", second.seen)
            self.assertEqual(second.seen.get("accept"), "application/json")
        finally:
            first.shutdown()
            first.server_close()
            second.shutdown()
            second.server_close()

    def test_https_to_http_downgrade_strips_auth_headers(self):
        request = urllib.request.Request("https://api.example.com/v1/models", method="GET")
        request.add_header("authorization", "Bearer KEY-123")
        request.add_header("x-api-key", "KEY-123")
        request.add_header("x-custom-secret", "s3cr3t")
        redirect = _SafeRedirectHandler().redirect_request(
            request, io.BytesIO(b""), 302, "Found", http.client.HTTPMessage(), "http://api.example.com/v1/models"
        )
        self.assertIsNotNone(redirect)
        assert redirect is not None
        headers = {key.lower(): value for key, value in redirect.headers.items()}
        self.assertNotIn("authorization", headers)
        self.assertNotIn("x-api-key", headers)
        self.assertNotIn("x-custom-secret", headers)

    def test_non_http_redirect_is_rejected(self):
        request = urllib.request.Request("https://api.example.com/v1/models", method="GET")
        with self.assertRaises(urllib.error.HTTPError) as ctx:
            _SafeRedirectHandler().redirect_request(
                request, io.BytesIO(b""), 302, "Found", http.client.HTTPMessage(), "file:///etc/passwd"
            )
        ctx.exception.close()

    def test_non_http_initial_url_is_rejected(self):
        with self.assertRaises(UserError) as ctx:
            fetch_json("file:///etc/passwd", connection=_CONNECTION, api_key="KEY-123")
        self.assertEqual(ctx.exception.code, "invalid_url")


class PathContainmentTests(unittest.TestCase):
    def _make_escape_link(self, home: str, outside: str, name: str) -> str:
        link = os.path.join(home, name)
        if sys.platform == "win32":
            result = subprocess.run(
                ["cmd", "/c", "mklink", "/J", link, outside], check=False, capture_output=True, text=True
            )
            if result.returncode != 0:
                self.skipTest(f"无法创建目录联接：{result.stderr.strip()}")
        else:
            try:
                os.symlink(outside, link)
            except OSError as error:
                self.skipTest(f"无法创建符号链接：{error}")
        return link

    def test_is_path_inside_resolves_junctions_and_rejects_empty_paths(self):
        with tempfile.TemporaryDirectory() as root:
            home = os.path.join(root, "home")
            outside = os.path.join(root, "outside")
            os.makedirs(home)
            os.makedirs(outside)
            self._make_escape_link(home, outside, "escape")

            self.assertTrue(is_path_inside(os.path.join(home, "opencode", "opencode.json"), home))
            self.assertFalse(is_path_inside(os.path.join(home, "escape", "opencode.json"), home))
            self.assertFalse(is_path_inside("", home))
            self.assertFalse(is_path_inside(os.path.join(home, "opencode.json"), ""))

    def test_validate_config_path_rejects_symlinked_escape(self):
        with tempfile.TemporaryDirectory() as root:
            home = os.path.join(root, "home")
            outside = os.path.join(root, "outside")
            os.makedirs(home)
            os.makedirs(outside)
            escape = self._make_escape_link(home, outside, "escape")
            candidate = os.path.join(escape, "opencode.json")
            with self.assertRaises(ValueError):
                validate_config_path(candidate, home, ["opencode.json"])

    def test_planner_refuses_default_path_through_symlink(self):
        with tempfile.TemporaryDirectory() as root:
            home = os.path.join(root, "home")
            outside = os.path.join(root, "outside")
            data_dir = os.path.join(root, "data")
            os.makedirs(home)
            os.makedirs(outside)
            os.makedirs(data_dir)
            escape = self._make_escape_link(home, outside, "xdg")

            store = Store(data_dir).load()
            vault = Vault(data_dir).load()
            store.mutate(
                lambda state: state.update(
                    {
                        "connections": [
                            {
                                "id": "demo",
                                "providerId": "demo",
                                "label": "Demo",
                                "protocol": "openai-chat",
                                "baseUrl": "http://127.0.0.1:1/v1",
                                "models": [{"id": "demo-1", "type": "chat"}],
                            }
                        ]
                    }
                )
            )
            env = {"XDG_CONFIG_HOME": escape}
            planner = Planner(home, env, data_dir, store, vault)
            with self.assertRaises(UserError) as ctx:
                planner.create_plan(
                    {
                        "selections": [{"connectionId": "demo", "modelIds": ["demo-1"]}],
                        "targets": [{"id": "opencode", "enabled": True}],
                    }
                )
            self.assertEqual(ctx.exception.code, "no_writable_targets")
            warnings = [w for t in (ctx.exception.details or {}).get("targets", []) for w in t.get("warnings", [])]
            self.assertTrue(any("路径不在用户目录内" in w for w in warnings))
            self.assertFalse(os.path.exists(os.path.join(outside, "opencode", "opencode.json")))

    def test_restore_backup_rejects_symlinked_original_path(self):
        with tempfile.TemporaryDirectory() as root:
            home = os.path.join(root, "home")
            outside = os.path.join(root, "outside")
            data_dir = os.path.join(root, "data")
            backups_dir = os.path.join(data_dir, "backups")
            os.makedirs(home)
            os.makedirs(outside)
            os.makedirs(backups_dir)
            escape = self._make_escape_link(home, outside, "escape")

            original = os.path.join(escape, "opencode.json")
            with open(original, "w", encoding="utf-8") as handle:
                handle.write("original")
            backup_path = os.path.join(backups_dir, "sample.json")
            with open(backup_path, "w", encoding="utf-8") as handle:
                handle.write("restored")

            store = Store(data_dir).load()
            store.mutate(
                lambda state: state.update(
                    {
                        "backups": [
                            {
                                "id": "b1",
                                "originalPath": original,
                                "backupPath": backup_path,
                                "targetId": "opencode",
                            }
                        ]
                    }
                )
            )
            planner = Planner(home, {}, data_dir, store, Vault(data_dir).load())
            with self.assertRaises(UserError) as ctx:
                planner.restore_backup("b1")
            self.assertEqual(ctx.exception.code, "unsafe_path")
            self.assertEqual(Path(original).read_text(encoding="utf-8"), "original")


class StartupErrorTests(unittest.TestCase):
    def test_main_reports_init_failure_and_returns_nonzero(self):
        with (
            mock.patch.object(ui_main.tk, "Tk", side_effect=ui_main.tk.TclError("no display")),
            mock.patch.object(ui_main, "_show_startup_error") as report,
        ):
            self.assertEqual(ui_main.main(), 1)
        report.assert_called_once()
        self.assertIsInstance(report.call_args.args[0], ui_main.tk.TclError)

    def test_show_startup_error_uses_native_messagebox_when_tk_fails(self):
        with (
            mock.patch.object(ui_main.messagebox, "showerror", side_effect=RuntimeError("no Tk")),
            mock.patch.object(ui_main.os, "name", "nt"),
            mock.patch.object(ui_main.ctypes.windll.user32, "MessageBoxW") as native,
        ):
            ui_main._show_startup_error(RuntimeError("boom"))
        native.assert_called_once()
        self.assertIn("boom", native.call_args.args[1])

    def test_show_startup_error_falls_back_to_stderr(self):
        stderr = io.StringIO()
        with (
            mock.patch.object(ui_main.messagebox, "showerror", side_effect=RuntimeError("no Tk")),
            mock.patch.object(ui_main.os, "name", "linux"),
            contextlib.redirect_stderr(stderr),
        ):
            ui_main._show_startup_error(RuntimeError("boom"))
        self.assertIn("boom", stderr.getvalue())


if __name__ == "__main__":
    unittest.main()
