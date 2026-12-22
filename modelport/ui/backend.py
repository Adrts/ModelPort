"""In-process Python backend facade for the Tkinter desktop frontend.

The core logic lives in modelport.core and modelport.api. The frontend calls
`create_core()` directly in the same process and keeps the same
get/post/put/patch/delete API surface the UI already uses. No child process,
TCP port, or IPC layer is involved.
"""
from __future__ import annotations

import threading
import traceback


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

    @classmethod
    def start(cls) -> "Backend":
        try:
            from modelport.core.util import UserError
            from modelport.api import create_core
        except Exception as exc:  # noqa: BLE001
            raise RuntimeError(f"无法加载 Python 本地服务：{exc}") from None
        try:
            core = create_core()
        except Exception as exc:  # noqa: BLE001
            detail = traceback.format_exc().strip()
            raise RuntimeError(f"本地服务启动失败。\n\n{exc}\n\n{detail}") from None
        info = {"type": "ready", "protocol": 1, "transport": "in-process"}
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
