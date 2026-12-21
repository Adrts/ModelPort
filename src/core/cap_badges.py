"""Capability badges use fixed labels; highlight and tooltip carry the state."""
from __future__ import annotations


def capability_badges(model):
    vision_title = (
        "支持多模态输入"
        if model.get("vision") is True
        else "不支持多模态输入"
        if model.get("vision") is False
        else "提供商未声明多模态能力"
    )

    def bool_title(value, name):
        return "" if isinstance(value, bool) else f"提供商未声明{name}能力"

    return [
        {"label": "多模态", "cls": "on" if model.get("vision") is True else "none", "title": vision_title},
        {
            "label": "推理",
            "cls": "reason" if model.get("reasoning") is True else "none",
            "title": bool_title(model.get("reasoning"), "推理"),
        },
        {
            "label": "工具",
            "cls": "on" if model.get("tools") is True else "none",
            "title": bool_title(model.get("tools"), "工具"),
        },
    ]
