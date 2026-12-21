"""In-process Python backend for the Tkinter desktop frontend.

The core logic lives in src/core and src/server. The frontend calls
`create_core()` directly in the same process and keeps the same
get/post/put/patch/delete API surface the UI already uses. No child process,
TCP port, or Node.js runtime is involved.
"""
from __future__ import annotations

import os
import sys
import threading
import traceback
from pathlib import Path


def is_frozen() -> bool:
    """True when running from a PyInstaller-style bundled executable."""
    return bool(getattr(sys, "frozen", False))


def app_root_dir() -> Path:
    """Directory holding src/ (and resources) for source or packaged runs."""
    if is_frozen():
        return Path(sys.executable).resolve().parent
    here = Path(__file__).resolve().parent
    for candidate in (here.parent.parent, here.parent, here):
        if (candidate / "src" / "server" / "app.py").is_file():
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
    """Thread-safe facade over core.dispatch() with the same methods as before."""

    def __init__(self, core: dict, user_error_cls):
        self._core = core
        self._user_error = user_error_cls
        self._lock = threading.Lock()
        self._closed = False

    def request(self, method: str, path: str, body=None):
        with self._lock:
            if self._closed:
                raise ApiError("本地服务已关闭。")
        try:
            result = self._core["dispatch"](method, path, {} if body is None else body)
        except self._user_error as exc:
            raise ApiError(str(exc), getattr(exc, "status", None)) from None
        except Exception:  # noqa: BLE001
            traceback.print_exc()
            raise ApiError("服务器内部错误", 500) from None
        payload = result.get("payload") if isinstance(result, dict) else None
        return {} if payload is None else payload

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
        with self._lock:
            self._closed = True


class Backend:
    """Loads the Python core in-process and exposes the ApiClient facade."""

    def __init__(self, core: dict, api: ApiClient, info: dict):
        self.core = core
        self.api = api
        self.info = info
        self._closed = False

    @staticmethod
    def _root_dir() -> Path:
        return app_root_dir()

    @classmethod
    def start(cls, root: Path | None = None) -> "Backend":
        root = root or cls._root_dir()
        src_dir = root / "src"
        if not is_frozen() and not (src_dir / "server" / "app.py").is_file():
            raise RuntimeError("安装不完整：找不到 src/server/app.py。")
        if src_dir.is_dir() and str(src_dir) not in sys.path:
            sys.path.insert(0, str(src_dir))
        try:
            from core.util import UserError
            from server.app import create_core
        except Exception as exc:  # noqa: BLE001
            raise RuntimeError(f"无法加载 Python 本地服务：{exc}") from None
        try:
            core = create_core()
        except Exception as exc:  # noqa: BLE001
            detail = traceback.format_exc().strip()
            raise RuntimeError(f"本地服务启动失败。\n\n{exc}\n\n{detail}") from None
        info = {
            "type": "ready",
            "protocol": 1,
            "transport": "in-process",
            "pid": os.getpid(),
        }
        api = ApiClient(core, UserError)
        return cls(core, api, info)

    def close(self):
        if self._closed:
            return
        self._closed = True
        try:
            self.api.close()
        except Exception:
            pass
