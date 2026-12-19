"""Right dock: compact target checklist and preview trigger."""
from __future__ import annotations

import tkinter as tk
from tkinter import ttk

from theme import (
    ACCENT,
    ACCENT_DARK,
    ACCENT_SOFT,
    BG,
    CARD,
    DANGER,
    DANGER_SOFT,
    FAINT,
    MUTED,
    TEXT,
    badge,
    font,
    label,
    primary_button,
    px,
    secondary_button,
)

REASONING_OPTIONS = [("跟随", "follow"), ("开启", "on"), ("关闭", "off")]
CAP_OPTIONS = [("跟随", "follow"), ("开启", "on"), ("关闭", "off")]


class TargetsMixin:
    def build_targets_dock(self, parent):
        parent.configure(bg=CARD)
        parent.grid_rowconfigure(2, weight=1)
        parent.grid_columnconfigure(0, weight=1)

        head = tk.Frame(parent, bg=CARD)
        head.grid(row=0, column=0, sticky="ew", padx=px(14), pady=(px(12), px(2)))
        head.grid_columnconfigure(0, weight=1)
        label(head, "导出目标", 12, TEXT, True, bg=CARD).grid(row=0, column=0, sticky="w")
        self.target_count_label = badge(head, "0 个目标", ACCENT_SOFT, ACCENT_DARK, size=8, padx=5, pady=1)
        self.target_count_label.grid(row=0, column=1, sticky="e")
        label(
            head, "点击目标行启用/停用；密钥与路径在「高级选项」中设置",
            8, MUTED, bg=CARD, wraplength=px(272),
        ).grid(row=1, column=0, columnspan=2, sticky="w", pady=(px(3), 0))

        tree_card = tk.Frame(parent, bg=CARD)
        tree_card.grid(row=2, column=0, sticky="new", padx=px(10), pady=(px(6), 0))
        self.targets_tree = ttk.Treeview(
            tree_card, columns=("check", "name", "status"), show="", selectmode="browse", height=5,
        )
        self.targets_tree.column("check", width=px(30), minwidth=px(30), stretch=False, anchor="center")
        self.targets_tree.column("name", width=px(130), minwidth=px(80), stretch=True, anchor="w")
        self.targets_tree.column("status", width=px(76), minwidth=px(64), stretch=False, anchor="e")
        self.targets_tree.tag_configure("write", foreground=ACCENT_DARK)
        self.targets_tree.tag_configure("off", foreground=FAINT)
        self.targets_tree.tag_configure("incompat", foreground=DANGER)
        self.targets_tree.pack(fill="x")
        self.targets_tree.bind("<Button-1>", self._on_target_tree_click)
        self.targets_tree.bind("<Button-3>", lambda _e: self.open_target_options_dialog())
        self.target_cards = {}
        self._target_cards_sig = None
        self._target_row_cache = {}

        footer = tk.Frame(parent, bg=CARD)
        footer.grid(row=3, column=0, sticky="ew", padx=px(10), pady=(px(8), px(10)))
        secondary_button(footer, "导出限制与目标选项…", self.open_target_options_dialog).pack(fill="x")
        self.compat_summary_label = tk.Label(
            footer, text="选择模型后才能生成目标配置", font=font(8), bg=CARD, fg=MUTED,
            anchor="w", justify="left", wraplength=px(252), height=2,
        )
        self.compat_summary_label.pack(fill="x", pady=(px(6), px(5)))
        self.to_review_btn = primary_button(footer, "生成配置预览", self.create_plan_async)
        self.to_review_btn.pack(fill="x")

    # ------------------------------------------------------------------ fast footer updates
    def _update_targets_footer(self):
        selected = self.selected_total()
        enabled_targets = sum(1 for t in self.targets if self.target_effective(t))
        count_text = f"{enabled_targets} 个目标"
        if self.target_count_label.cget("text") != count_text:
            self.target_count_label.configure(text=count_text)
        if selected:
            summary = f"{enabled_targets} 个目标将写入；不兼容目标不会改动文件"
        else:
            summary = "选择模型后即可生成配置预览"
        if self.compat_summary_label.cget("text") != summary:
            self.compat_summary_label.configure(text=summary)
        state = "normal" if (selected and enabled_targets > 0) else "disabled"
        if str(self.to_review_btn.cget("state")) != state:
            self.to_review_btn.configure(state=state)
        self._refresh_selection_summary()

    # ------------------------------------------------------------------ target rows
    def _target_sig(self):
        return tuple(
            (
                t.get("id"),
                t.get("name"),
                tuple(t.get("keyModes") or []),
                tuple(t.get("compatibleProtocols") or []),
            )
            for t in self.targets
        )

    def _ensure_target_cards(self):
        sig = self._target_sig()
        if sig != self._target_cards_sig:
            self._target_cards_sig = sig
            self._build_target_cards()

    def _build_target_cards(self):
        for iid in self.targets_tree.get_children():
            self.targets_tree.delete(iid)
        self.target_cards = {}
        self._target_row_cache = {}
        for target in self.targets:
            tid = target.get("id")
            self.target_cards[tid] = {"target": target}
            self.targets_tree.insert("", "end", iid=tid, values=("☐", target.get("name") or tid, "未启用"))
        try:
            self.targets_tree.configure(height=max(len(self.targets), 1))
        except tk.TclError:
            pass

    def _on_target_tree_click(self, event):
        if self._updating_targets:
            return "break"
        row = self.targets_tree.identify_row(event.y)
        if not row or row not in self.target_cards:
            return "break"
        opts = self.options_for(row)
        opts["enabled"] = not bool(opts.get("enabled", True))
        self.invalidate_plan()
        self.schedule_persist_preferences()
        self.render_targets()
        self.render_sidebar_summary()
        self.update_status_summary()
        return "break"

    def render_targets(self):
        self._ensure_target_cards()
        self._updating_targets = True
        selected = self.selected_total()
        try:
            for target in self.targets:
                tid = target.get("id")
                if tid not in self.target_cards:
                    continue
                opts = self.options_for(tid)
                compat, _skipped = self.target_compat(target)
                enabled = bool(opts.get("enabled", True))
                if not compat:
                    status_text, tag = "不兼容", "incompat"
                elif not enabled:
                    status_text, tag = "未启用", "off"
                elif selected == 0:
                    status_text, tag = "待选择", "off"
                else:
                    status_text, tag = "将写入", "write"
                values = ("☑" if enabled else "☐", str(target.get("name") or tid), status_text)
                tags = (tag,)
                cached = self._target_row_cache.get(tid)
                if cached != (values, tags):
                    if self.targets_tree.exists(tid):
                        self.targets_tree.item(tid, values=values, tags=tags)
                    self._target_row_cache[tid] = (values, tags)
        finally:
            self._updating_targets = False
        self._update_targets_footer()
