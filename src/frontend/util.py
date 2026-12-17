"""Small formatting and clipboard helpers."""
from __future__ import annotations

import datetime as _dt
import os


def format_tokens(value) -> str:
    try:
        n = int(value)
    except (TypeError, ValueError):
        return "—"
    if n <= 0:
        return "—"
    return f"{n:,}"


def _parse_time(value):
    if not value:
        return None
    text = str(value).strip()
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    try:
        return _dt.datetime.fromisoformat(text)
    except ValueError:
        return None


def format_time(value) -> str:
    dt = _parse_time(value)
    if dt is None:
        return str(value or "—")
    return dt.strftime("%m-%d %H:%M")


def time_ago(value) -> str:
    dt = _parse_time(value)
    if dt is None:
        return "未测试"
    now = _dt.datetime.now(dt.tzinfo) if dt.tzinfo else _dt.datetime.now()
    seconds = max(0.0, (now - dt).total_seconds())
    minutes = int(seconds // 60)
    if minutes < 1:
        return "刚刚"
    if minutes < 60:
        return f"{minutes} 分钟前"
    hours = minutes // 60
    if hours < 24:
        return f"{hours} 小时前"
    return f"{hours // 24} 天前"


def basename(path: str) -> str:
    return os.path.basename(str(path or "").replace("\\", "/"))


def format_size(size) -> str:
    try:
        n = float(size)
    except (TypeError, ValueError):
        return "—"
    if n < 1024:
        return f"{int(n)} B"
    if n < 1024 * 1024:
        return f"{n / 1024:.1f} KB"
    return f"{n / 1024 / 1024:.1f} MB"


def copy_to_clipboard(root, text: str):
    root.clipboard_clear()
    root.clipboard_append(text or "")
    root.update_idletasks()
