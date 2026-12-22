"""state.json read/write with serialized mutations."""
from __future__ import annotations

import json
import os
import threading

from .util import js_json_dumps, now_iso, read_text, write_file_atomic

STATE_VERSION = 1


def empty_state():
    return {
        "version": STATE_VERSION,
        "createdAt": now_iso(),
        "connections": [],
        "backups": [],
        "preferences": {
            "selection": {},
            "agents": {},
            "limits": {"maxOutput": 0, "maxContext": 0, "contextMode": "input", "contextIncludesOutput": True},
        },
        "settings": {
            "backupBeforeWrite": True,
            "includeCosts": False,
        },
    }


class Store:
    def __init__(self, data_dir):
        self.data_dir = data_dir
        self.path = os.path.join(data_dir, "state.json")
        self.state = None
        self._lock = threading.RLock()

    def load(self):
        try:
            raw = read_text(self.path)
            parsed = json.loads(raw)
            if not isinstance(parsed, dict):
                raise ValueError("状态文件根节点必须是 JSON 对象")
            base = empty_state()
            state = dict(base)
            for key, value in parsed.items():
                state[key] = value
            connections = parsed.get("connections")
            state["connections"] = (
                [item for item in connections if isinstance(item, dict)]
                if isinstance(connections, list)
                else []
            )
            backups = parsed.get("backups")
            state["backups"] = (
                [item for item in backups if isinstance(item, dict)]
                if isinstance(backups, list)
                else []
            )
            prefs = {
                "selection": {},
                "agents": {},
                "limits": {"maxOutput": 0, "maxContext": 0, "contextMode": "input", "contextIncludesOutput": True},
            }
            if isinstance(parsed.get("preferences"), dict):
                prefs.update(parsed["preferences"])
            state["preferences"] = prefs
            settings = dict(empty_state()["settings"])
            if isinstance(parsed.get("settings"), dict):
                settings.update(parsed["settings"])
            state["settings"] = settings
            self.state = state
        except FileNotFoundError:
            self.state = empty_state()
        except OSError as error:
            raise RuntimeError(f"无法读取状态文件 {self.path}: {error}") from None
        except ValueError as error:
            raise RuntimeError(f"无法读取状态文件 {self.path}: {error}") from None
        return self

    def get(self):
        if self.state is None:
            raise RuntimeError("State not loaded")
        return self.state

    def connection(self, connection_id):
        return next((c for c in self.get()["connections"] if c.get("id") == connection_id), None)

    def mutate(self, fn):
        with self._lock:
            result = fn(self.get())
            self.save()
            return result

    def save(self):
        data = js_json_dumps(self.get(), indent=2)
        write_file_atomic(self.path, data + "\n", mode=0o600)
