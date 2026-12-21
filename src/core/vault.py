"""credentials.json secret storage (mode 0600)."""
from __future__ import annotations

import json
import os
import threading

from .util import js_json_dumps, key_hint, now_iso, read_text, write_file_atomic

FILE_VERSION = 1


class Vault:
    def __init__(self, data_dir):
        self.path = os.path.join(data_dir, "credentials.json")
        self.keys = {}
        self.loaded = False
        self._lock = threading.RLock()

    def load(self):
        if self.loaded:
            return self
        try:
            raw = read_text(self.path)
            parsed = json.loads(raw)
            if isinstance(parsed, dict) and isinstance(parsed.get("keys"), dict):
                for key_id, value in parsed["keys"].items():
                    if isinstance(value, str):
                        self.keys[key_id] = value
        except FileNotFoundError:
            pass
        except OSError as error:
            raise RuntimeError(f"无法读取凭据库 {self.path}: {error}") from None
        except ValueError as error:
            raise RuntimeError(f"无法读取凭据库 {self.path}: {error}") from None
        self.loaded = True
        return self

    def save(self):
        data = js_json_dumps(
            {"version": FILE_VERSION, "updatedAt": now_iso(), "keys": dict(self.keys)},
            indent=2,
        )
        write_file_atomic(self.path, data + "\n", mode=0o600)
        try:
            os.chmod(self.path, 0o600)
        except OSError:
            pass

    def get(self, key_id):
        return self.keys.get(key_id) or ""

    def has(self, key_id):
        return bool(self.keys.get(key_id))

    def hint(self, key_id):
        return key_hint(self.keys.get(key_id))

    def resolve(self, connection, env=None):
        env = os.environ if env is None else env
        key = self.get(connection.get("id"))
        if key:
            return key
        key_env = connection.get("keyEnv")
        if key_env:
            return env.get(key_env) or ""
        return ""

    def set(self, key_id, key):
        with self._lock:
            if key:
                self.keys[key_id] = str(key).strip()
            else:
                self.keys.pop(key_id, None)
            self.save()

    def delete(self, key_id):
        with self._lock:
            if key_id in self.keys:
                del self.keys[key_id]
                self.save()
