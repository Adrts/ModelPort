"""ModelPort — 本地桌面工具，把模型提供商接入多个 AI 编程助手。"""
from __future__ import annotations

import sys
from pathlib import Path

APP_NAME = "ModelPort"
APP_VERSION = "0.3.0"
__version__ = APP_VERSION


def resource_path(filename: str) -> Path:
    """Locate a bundled resource file (icon, JSON schema) in source or frozen builds."""
    if getattr(sys, "frozen", False):
        base = Path(getattr(sys, "_MEIPASS", Path(sys.executable).resolve().parent))
        return base / "modelport" / "resources" / filename
    return Path(__file__).resolve().parent / "resources" / filename
