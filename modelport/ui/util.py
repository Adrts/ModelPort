"""Small formatting and clipboard helpers."""
from __future__ import annotations

import datetime as _dt
import os
from collections.abc import Sequence

MODEL_CONTEXT_PRESETS: list[tuple[str, int | None]] = [
    ("跟随提供商", None),
    ("32K · 32,768", 32_768),
    ("64K · 65,536", 65_536),
    ("128K · 128,000", 128_000),
    ("128K · 131,072", 131_072),
    ("200K · 200,000", 200_000),
    ("256K · 262,144", 262_144),
    ("1M · 1,000,000", 1_000_000),
]

MODEL_OUTPUT_PRESETS: list[tuple[str, int | None]] = [
    ("跟随提供商", None),
    ("4K · 4,096", 4_096),
    ("8K · 8,192", 8_192),
    ("16K · 16,384", 16_384),
    ("32K · 32,768", 32_768),
    ("64K · 65,536", 65_536),
    ("128K · 131,072", 131_072),
]

EXPORT_CONTEXT_PRESETS: list[tuple[str, int]] = [
    ("不限制", 0),
    ("32K · 32,768", 32_768),
    ("64K · 65,536", 65_536),
    ("128K · 128,000", 128_000),
    ("128K · 131,072", 131_072),
    ("200K · 200,000", 200_000),
    ("256K · 262,144", 262_144),
    ("512K · 524,288", 524_288),
    ("1M · 1,000,000", 1_000_000),
]

EXPORT_OUTPUT_PRESETS: list[tuple[str, int]] = [
    ("不限制", 0),
    ("4K · 4,096", 4_096),
    ("8K · 8,192", 8_192),
    ("16K · 16,384", 16_384),
    ("32K · 32,768", 32_768),
    ("64K · 65,536", 65_536),
    ("128K · 131,072", 131_072),
]


def format_tokens(value) -> str:
    try:
        n = int(value)
    except (TypeError, ValueError):
        return "—"
    if n <= 0:
        return "—"
    return f"{n:,}"


def preset_labels(presets: Sequence[tuple[str, int | None]]) -> list[str]:
    return [label for label, _value in presets]


def match_token_preset(
    presets: Sequence[tuple[str, int | None]], text: str
) -> tuple[bool, int | None]:
    stripped = text.strip()
    for label, value in presets:
        if label == stripped:
            return True, value
    return False, None


def fit_window_to_work_area(
    width: int,
    height: int,
    anchor_client: tuple[int, int, int, int],
    work: tuple[int, int, int, int],
    margin: int,
    min_width: int,
    min_height: int,
    outer_insets: tuple[int, int] = (0, 0),
) -> tuple[int, int, int, int]:
    """Fit client size inside work area and return (client_w, client_h, geom_x, geom_y).

    geometry +X+Y uses outer frame origin; outer_insets is (side border, title-bar top inset).
    """
    work_x, work_y, work_w, work_h = work
    side = max(0, outer_insets[0])
    top_off = max(0, outer_insets[1])
    bottom = side + 2

    cap_w = max(1, work_w - 2 * margin - 2 * side)
    cap_h = max(1, work_h - 2 * margin - top_off - bottom)
    w = max(1, min(max(int(min_width), int(width)), cap_w))
    h = max(1, min(max(int(min_height), int(height)), cap_h))

    ax, ay, aw, ah = anchor_client
    cx_target = ax + (aw - w) // 2
    cy_target = ay + (ah - h) // 2
    min_cx = work_x + margin + side
    min_cy = work_y + margin + top_off
    max_cx = max(min_cx, work_x + work_w - margin - side - w)
    max_cy = max(min_cy, work_y + work_h - margin - bottom - h)
    cx = max(min_cx, min(cx_target, max_cx))
    cy = max(min_cy, min(cy_target, max_cy))
    return w, h, cx - side, cy - top_off


def effective_capped_tokens(raw_value: int | None, cap: int) -> tuple[int | None, bool]:
    if raw_value is None:
        return (cap if cap > 0 else None), False
    if cap > 0 and raw_value > cap:
        return cap, True
    return raw_value, False


def build_model_limit_preview(
    ctx_val: int | None, out_val: int | None, ctx_cap: int, out_cap: int
) -> str:
    ctx_eff, ctx_capped = effective_capped_tokens(ctx_val, ctx_cap)
    out_eff, out_capped = effective_capped_tokens(out_val, out_cap)
    if ctx_val is None:
        ctx_text = f"提供商原值（上限 {format_tokens(ctx_cap)}）" if ctx_cap > 0 else "提供商原值"
    else:
        ctx_text = format_tokens(ctx_eff) + (" ↓" if ctx_capped else "")
    if out_val is None:
        out_text = f"提供商原值（上限 {format_tokens(out_cap)}）" if out_cap > 0 else "提供商原值"
    else:
        out_text = format_tokens(out_eff) + (" ↓" if out_capped else "")
    text = f"导出限制预览：上下文 {ctx_text} / 输出 {out_text}"
    cut_notes = []
    if ctx_capped:
        cut_notes.append(f"上下文按上限 {format_tokens(ctx_cap)} 截断")
    if out_capped:
        cut_notes.append(f"输出按上限 {format_tokens(out_cap)} 截断")
    if cut_notes:
        text += "（" + "；".join(cut_notes) + "）"
    return text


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
    return os.path.basename((path or "").replace("\\", "/"))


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
