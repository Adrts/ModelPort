"""Local Node.js backend process over stdio JSON-lines IPC.

The Tkinter desktop frontend talks to its child Node process through
stdin/stdout pipes only: no local HTTP server, TCP port, or session token.
Requests are multiplexed by id, so slow operations (discovery, probe, plan,
apply) never block the UI or other backend calls.
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import threading
import time
from pathlib import Path

READY_TIMEOUT = 25.0


def is_frozen() -> bool:
    """True when running from a PyInstaller-style bundled executable."""
    return bool(getattr(sys, "frozen", False))


def app_root_dir() -> Path:
    """Directory holding runtime/, src/ and package.json.

    In a packaged build those files sit next to the executable, while in a
    source checkout the project root is located by walking up from backend.py.
    """
    if is_frozen():
        return Path(sys.executable).resolve().parent
    here = Path(__file__).resolve().parent
    for candidate in (here.parent.parent, here.parent, here):
        if (candidate / "src" / "cli.mjs").is_file():
            return candidate
    return here.parent.parent


def resource_path(filename: str) -> Path:
    """Locate a data file bundled with the frontend (e.g. icon.png)."""
    if is_frozen() and hasattr(sys, "_MEIPASS"):
        return Path(getattr(sys, "_MEIPASS")) / filename
    return Path(__file__).resolve().parent / filename


class ApiError(Exception):
    def __init__(self, message: str, status: int | None = None):
        super().__init__(message)
        self.status = status


class ApiClient:
    """Thread-safe request/response multiplexer over the child's stdio pipes."""

    def __init__(self, process: subprocess.Popen, timeout: float = 180.0):
        self.process = process
        self.timeout = timeout
        self._lock = threading.Lock()
        self._write_lock = threading.Lock()
        self._pending: dict[int, dict] = {}
        self._next_id = 1
        self._ready_event = threading.Event()
        self._ready_info: dict | None = None
        self._dead_error: str | None = None
        self._closed = False
        self._reader = threading.Thread(target=self._read_stdout, name="modelport-stdout", daemon=True)
        self._reader.start()

    @property
    def ready_info(self):
        return self._ready_info

    def wait_ready(self, timeout: float) -> bool:
        if not self._ready_event.wait(timeout):
            return False
        return self._ready_info is not None

    def _read_stdout(self):
        stream = self.process.stdout
        error_text = "本地服务已退出。"
        try:
            if stream is not None:
                for raw in stream:
                    line = raw.strip()
                    if not line:
                        continue
                    try:
                        message = json.loads(line)
                    except Exception:
                        continue
                    if not isinstance(message, dict):
                        continue
                    if message.get("type") == "ready":
                        with self._lock:
                            self._ready_info = message
                        self._ready_event.set()
                        continue
                    message_id = message.get("id")
                    if message_id is None:
                        continue
                    with self._lock:
                        waiter = self._pending.pop(message_id, None)
                    if waiter is not None:
                        waiter["message"] = message
                        waiter["event"].set()
        except Exception as exc:
            error_text = f"读取本地服务响应失败：{exc}"
        finally:
            with self._lock:
                if self._dead_error is None:
                    self._dead_error = error_text
                for waiter in self._pending.values():
                    waiter["error"] = self._dead_error
                    waiter["event"].set()
                self._pending.clear()
            self._ready_event.set()

    def _fail_all(self, message: str):
        with self._lock:
            if self._dead_error is None:
                self._dead_error = message
            for waiter in self._pending.values():
                waiter["error"] = self._dead_error
                waiter["event"].set()
            self._pending.clear()
        self._ready_event.set()

    def request(self, method: str, path: str, body=None):
        if self._closed:
            raise ApiError("本地服务已关闭。")
        with self._lock:
            if self._dead_error:
                raise ApiError(self._dead_error)
            if self._ready_info is None:
                raise ApiError("本地服务尚未就绪。")
            request_id = self._next_id
            self._next_id += 1
            waiter = {"event": threading.Event(), "message": None, "error": None}
            self._pending[request_id] = waiter

        message = {"id": request_id, "method": method, "path": path}
        if body is not None:
            message["body"] = body
        try:
            payload = json.dumps(message, ensure_ascii=False) + "\n"
            with self._write_lock:
                if self._closed or self.process.stdin is None:
                    raise OSError("本地服务连接已关闭")
                self.process.stdin.write(payload)
                self.process.stdin.flush()
        except Exception as exc:
            with self._lock:
                self._pending.pop(request_id, None)
            text = f"无法写入本地服务：{exc}"
            self._fail_all(text)
            raise ApiError(text) from None

        if not waiter["event"].wait(self.timeout):
            with self._lock:
                self._pending.pop(request_id, None)
            raise ApiError(f"本地服务响应超时（{self.timeout:.0f} 秒）。")
        if waiter.get("error"):
            raise ApiError(str(waiter["error"]))
        response = waiter.get("message") or {}
        if response.get("ok"):
            payload = response.get("body")
            return {} if payload is None else payload
        error = response.get("error") if isinstance(response.get("error"), dict) else {}
        text = str(error.get("message") or f"本地服务请求失败（{response.get('status', '未知状态')}）")
        raise ApiError(text, response.get("status"))

    def get(self, path: str):
        return self.request("GET", path)

    def post(self, path: str, body=None):
        return self.request("POST", path, body if body is not None else {})

    def put(self, path: str, body):
        return self.request("PUT", path, body)

    def patch(self, path: str, body):
        return self.request("PATCH", path, body)

    def delete(self, path: str, body=None):
        return self.request("DELETE", path, body if body is not None else {})

    def close(self):
        if self._closed:
            return
        self._closed = True
        self._fail_all("本地服务已关闭。")
        try:
            if self.process.stdin is not None:
                self.process.stdin.close()
        except Exception:
            pass


class Backend:
    """Starts `node src/cli.mjs --backend` and talks over stdin/stdout pipes."""

    def __init__(self, process: subprocess.Popen, api: ApiClient, info: dict, stderr_lines: list[str]):
        self.process = process
        self.api = api
        self.info = info
        self._stderr_lines = stderr_lines
        self._closed = False

    @staticmethod
    def _root_dir() -> Path:
        return app_root_dir()

    @staticmethod
    def _find_node(root: Path) -> str:
        names = ("node.exe", "node") if os.name == "nt" else ("node",)
        local_candidates = [root / "runtime" / name for name in names]
        for candidate in local_candidates:
            if candidate.is_file():
                return str(candidate)
        found = shutil.which("node")
        if found:
            return found
        raise RuntimeError(
            "未找到 Node.js 运行时。请安装 Node.js 20+，或重新下载/解压完整的便携版"
            "（runtime 目录应与 ModelPort 可执行文件放在同一目录）。"
        )

    @classmethod
    def start(cls, root: Path | None = None) -> "Backend":
        root = root or cls._root_dir()
        cli = root / "src" / "cli.mjs"
        if not cli.is_file():
            raise RuntimeError("安装不完整：找不到 src/cli.mjs。")
        node = cls._find_node(root)

        creationflags = 0
        if os.name == "nt":
            creationflags |= getattr(subprocess, "CREATE_NO_WINDOW", 0)
        env = os.environ.copy()
        env["AMC_BACKEND"] = "1"
        try:
            process = subprocess.Popen(
                [node, str(cli), "--backend"],
                cwd=str(root),
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
                encoding="utf-8",
                errors="replace",
                bufsize=1,
                creationflags=creationflags,
                env=env,
            )
        except OSError as exc:
            raise RuntimeError(f"无法启动 Node.js 本地服务：{exc}") from None

        stderr_lines: list[str] = []

        def read_stderr():
            try:
                for line in process.stderr:
                    stderr_lines.append(line.rstrip())
                    if len(stderr_lines) > 80:
                        del stderr_lines[: len(stderr_lines) - 80]
            except Exception:
                pass

        stderr_thread = threading.Thread(target=read_stderr, name="modelport-stderr", daemon=True)
        stderr_thread.start()
        api = ApiClient(process)

        if not api.wait_ready(READY_TIMEOUT):
            try:
                process.wait(timeout=0.2)
            except subprocess.TimeoutExpired:
                pass
            exited = process.poll() is not None
            if not exited:
                try:
                    process.kill()
                except Exception:
                    pass
            try:
                process.wait(timeout=1.0)
            except Exception:
                pass
            stderr_thread.join(timeout=0.5)
            detail = "\n".join(stderr_lines[-12:]).strip()
            if exited:
                raise RuntimeError("本地服务启动失败。\n\n" + (detail or "Node.js 进程已提前退出。"))
            raise RuntimeError("等待本地服务启动超时。\n\n" + detail)

        info = dict(api.ready_info or {})
        return cls(process, api, info, stderr_lines)

    def close(self):
        if self._closed:
            return
        self._closed = True
        try:
            self.api.close()
        except Exception:
            pass
        try:
            self.process.wait(timeout=1.0)
            return
        except Exception:
            pass
        try:
            self.process.terminate()
            self.process.wait(timeout=1.0)
            return
        except Exception:
            pass
        try:
            self.process.kill()
        except Exception:
            pass
