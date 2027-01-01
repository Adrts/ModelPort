"""Export targets page: export limits and a native target checklist with inline options."""
from __future__ import annotations

import tkinter as tk
from tkinter import ttk
from typing import TYPE_CHECKING, Any

from .theme import (
    ACCENT_DARK,
    BG,
    CARD,
    DANGER,
    FAINT,
    MUTED,
    TEXT,
    Tooltip,
    card,
    combo,
    editable_combo,
    entry,
    font,
    primary_button,
    px,
    secondary_button,
)
from .util import (
    EXPORT_CONTEXT_PRESETS,
    EXPORT_OUTPUT_PRESETS,
    format_tokens,
    match_token_preset,
    preset_labels,
)

REASONING_OPTIONS = [("跟随", "follow"), ("开启", "on"), ("关闭", "off")]
CAP_OPTIONS = [("跟随", "follow"), ("开启", "on"), ("关闭", "off")]


class TargetsMixin:
    if TYPE_CHECKING:
        root: Any
        targets: Any
        capability_modes: Any
        _protocol_label: Any
        create_plan_async: Any
        handle_options_changed: Any
        invalidate_plan: Any
        options_for: Any
        render_sidebar_summary: Any
        save_ui_prefs: Any
        schedule_persist_preferences: Any
        selected_total: Any
        show_workspace_view: Any
        target_compat: Any
        target_effective: Any
        update_status_summary: Any

    def build_targets_page(self, parent):
        parent.configure(style="TFrame")
        parent.grid_columnconfigure(0, weight=1)
        parent.grid_rowconfigure(3, weight=1)
        self.target_rows = {}
        self._target_cards_sig = None
        self._updating_targets = False

        # ---------------- header
        head = tk.Frame(parent, bg=BG)
        head.grid(row=0, column=0, sticky="ew", pady=(0, px(10)))
        tk.Label(head, text="导出目标与限制", font=font(15, True), bg=BG, fg=TEXT, anchor="w").pack(anchor="w")

        # ---------------- export limits card
        limits_card = card(parent)
        limits_card.grid(row=1, column=0, sticky="ew")
        lin = tk.Frame(limits_card, bg=CARD)
        lin.pack(fill="x", padx=px(14), pady=px(10))
        lin.grid_columnconfigure(0, weight=1)
        lhead = tk.Frame(lin, bg=CARD)
        lhead.grid(row=0, column=0, sticky="ew")
        tk.Label(lhead, text="导出限制", font=font(10, True), bg=CARD, fg=TEXT).pack(side="left")
        tk.Label(
            lhead, text="0 或留空表示不限制；可直接输入或下拉选档位，仅影响导出结果。",
            font=font(8), bg=CARD, fg=FAINT,
        ).pack(side="right")

        fields = tk.Frame(lin, bg=CARD)
        fields.grid(row=1, column=0, sticky="ew", pady=(px(8), 0))
        for i in range(5):
            fields.grid_columnconfigure(i, weight=1, uniform="limit-cols")

        def field_cell(col, title, last=False, preview=False):
            box = tk.Frame(fields, bg=CARD)
            box.grid(row=0, column=col, sticky="ew", padx=(0, 0 if last else px(10)))
            head_row = tk.Frame(box, bg=CARD)
            head_row.pack(fill="x")
            tk.Label(head_row, text=title, font=font(8, True), bg=CARD, fg=MUTED).pack(side="left")
            preview_label = None
            if preview:
                preview_label = tk.Label(head_row, text="不限制", font=font(8), bg=CARD, fg=FAINT)
                preview_label.pack(side="right")
            row = tk.Frame(box, bg=CARD)
            row.pack(fill="x", pady=(px(3), 0))
            return row, preview_label

        row, self.context_preview = field_cell(0, "上下文上限", preview=True)
        self.max_context_var = tk.StringVar()
        self.max_context_entry = editable_combo(
            row, self.max_context_var, preset_labels(EXPORT_CONTEXT_PRESETS), width=12
        )
        self.max_context_entry.pack(side="left", fill="x", expand=True)
        self.max_context_entry.bind("<FocusOut>", self._commit_max_context)
        self.max_context_entry.bind("<Return>", self._commit_max_context)
        self.max_context_entry.bind("<<ComboboxSelected>>", self._commit_max_context, add="+")
        Tooltip(
            self.max_context_entry,
            "上下文（总窗口）统一上限。可下拉选常用档位或直接输入 tokens（支持逗号），0 或留空表示不限制。",
        )

        row, self.max_preview = field_cell(1, "输出上限", preview=True)
        self.max_output_var = tk.StringVar()
        self.max_output_entry = editable_combo(
            row, self.max_output_var, preset_labels(EXPORT_OUTPUT_PRESETS), width=12
        )
        self.max_output_entry.pack(side="left", fill="x", expand=True)
        self.max_output_entry.bind("<FocusOut>", self._commit_max_output)
        self.max_output_entry.bind("<Return>", self._commit_max_output)
        self.max_output_entry.bind("<<ComboboxSelected>>", self._commit_max_output, add="+")
        Tooltip(
            self.max_output_entry,
            "最大输出统一上限。可下拉选常用档位或直接输入 tokens（支持逗号），0 或留空表示不限制。",
        )

        row, _ = field_cell(2, "推理能力")
        self._reasoning_var = tk.StringVar(value="开启")
        self._reasoning_combo = combo(row, self._reasoning_var, [t for t, _c in REASONING_OPTIONS], width=8)
        self._reasoning_combo.pack(side="left")
        self._reasoning_combo.bind(
            "<<ComboboxSelected>>",
            lambda _e: self._commit_mode_label(self._reasoning_var, REASONING_OPTIONS, self._commit_reasoning),
            add="+",
        )

        row, _ = field_cell(3, "图片输入")
        self._vision_var = tk.StringVar(value="跟随")
        self._vision_combo = combo(row, self._vision_var, [t for t, _c in CAP_OPTIONS], width=8)
        self._vision_combo.pack(side="left")
        self._vision_combo.bind(
            "<<ComboboxSelected>>",
            lambda _e: self._commit_mode_label(self._vision_var, CAP_OPTIONS, self._commit_vision),
            add="+",
        )

        row, _ = field_cell(4, "工具调用", last=True)
        self._tools_var = tk.StringVar(value="开启")
        self._tools_combo = combo(row, self._tools_var, [t for t, _c in CAP_OPTIONS], width=8)
        self._tools_combo.pack(side="left")
        self._tools_combo.bind(
            "<<ComboboxSelected>>",
            lambda _e: self._commit_mode_label(self._tools_var, CAP_OPTIONS, self._commit_tools),
            add="+",
        )

        # ---------------- targets header
        thead = tk.Frame(parent, bg=BG)
        thead.grid(row=2, column=0, sticky="ew", pady=(px(14), px(6)))
        thead.grid_columnconfigure(1, weight=1)
        tk.Label(thead, text="写入目标", font=font(10, True), bg=BG, fg=TEXT).grid(row=0, column=0, sticky="w")
        tk.Label(
            thead, text="悬停目标名称可查看默认路径与说明",
            font=font(8), bg=BG, fg=FAINT,
        ).grid(row=0, column=1, sticky="w", padx=(px(10), 0))
        self.target_count_label = tk.Label(
            thead, text="0 / 0 已启用", font=font(9, True), bg=BG, fg=ACCENT_DARK,
        )
        self.target_count_label.grid(row=0, column=2, sticky="e")

        # ---------------- targets card
        tcard = card(parent)
        tcard.grid(row=3, column=0, sticky="nsew")
        tcard.grid_rowconfigure(0, weight=1)
        tcard.grid_columnconfigure(0, weight=1)
        self.targets_grid = tk.Frame(tcard, bg=CARD)
        self.targets_grid.grid(row=0, column=0, sticky="nsew", padx=px(14), pady=px(10))
        self.targets_empty_label = tk.Label(
            tcard, text="正在加载导出目标…", font=font(9), bg=CARD, fg=FAINT, justify="center",
        )

        # ---------------- footer
        foot = tk.Frame(parent, bg=BG)
        foot.grid(row=4, column=0, sticky="ew", pady=(px(10), 0))
        foot.grid_columnconfigure(1, weight=1)
        secondary_button(foot, "← 返回模型选择", self.show_workspace_view).grid(row=0, column=0, sticky="w")
        self.compat_summary_label = tk.Label(
            foot, text="", font=font(9), bg=BG, fg=MUTED, anchor="w",
        )
        self.compat_summary_label.grid(row=0, column=1, sticky="ew", padx=(px(12), px(12)))
        self.to_review_btn = primary_button(foot, "生成配置预览", self.create_plan_async)
        self.to_review_btn.grid(row=0, column=2, sticky="e")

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

    def _ensure_targets_ui(self):
        sig = self._target_sig()
        if sig != self._target_cards_sig:
            self._target_cards_sig = sig
            self._build_target_rows()

    def _build_target_rows(self):
        for widget in list(self.targets_grid.winfo_children()):
            widget.destroy()
        self.target_rows = {}
        if not self.targets:
            self.targets_empty_label.configure(text="正在加载导出目标…")
            self.targets_empty_label.place(relx=0.5, rely=0.5, anchor="center")
            return
        self.targets_empty_label.place_forget()
        grid = self.targets_grid
        grid.grid_columnconfigure(0, weight=0, minsize=px(170))
        grid.grid_columnconfigure(1, weight=0, minsize=px(120))
        grid.grid_columnconfigure(2, weight=0, minsize=px(160))
        grid.grid_columnconfigure(3, weight=1, minsize=px(190))
        for col, text in ((0, "目标"), (1, "状态"), (2, "密钥写法"), (3, "自定义路径（留空使用默认）")):
            tk.Label(grid, text=text, font=font(8, True), bg=CARD, fg=FAINT, anchor="w").grid(
                row=0, column=col, sticky="w", padx=(0 if col == 0 else px(8), 0), pady=(0, px(4))
            )
        for idx, target in enumerate(self.targets):
            tid = target.get("id")
            base = 1 + idx
            var = tk.BooleanVar(master=self.root, value=False)
            cb = ttk.Checkbutton(
                grid, text=str(target.get("name") or tid), variable=var, style="Card.TCheckbutton",
                command=lambda t=tid: self._on_target_check(t),
            )
            cb.grid(row=base, column=0, sticky="w", pady=(px(7), 0))
            check_tip = Tooltip(cb, "")
            status = tk.Label(grid, text="未启用", font=font(9), bg=CARD, fg=FAINT, anchor="w")
            status.grid(row=base, column=1, sticky="w", padx=(px(8), 0), pady=(px(7), 0))
            tip = Tooltip(status, "")
            key_meta = target.get("keyModes") or ["literal", "env", "none"]
            labels = target.get("keyModeLabels") or {}
            key_var = tk.StringVar()
            key_combo = combo(grid, key_var, [labels.get(m, m) for m in key_meta], width=18)
            key_combo.grid(row=base, column=2, sticky="w", padx=(px(8), 0), pady=(px(7), 0))
            key_combo.bind(
                "<<ComboboxSelected>>",
                lambda _e, t=tid, v=key_var: self._commit_target_key(t, v),
                add="+",
            )
            path_var = tk.StringVar()
            path_entry = entry(grid, path_var, width=26)
            path_entry.grid(row=base, column=3, sticky="ew", padx=(px(8), 0), pady=(px(7), 0))
            path_entry.bind("<FocusOut>", lambda _e, t=tid, v=path_var: self._commit_target_path(t, v))
            path_entry.bind("<Return>", lambda _e, t=tid, v=path_var: self._commit_target_path(t, v))
            path_tip = Tooltip(path_entry, "")
            self.target_rows[tid] = {
                "var": var,
                "check": cb,
                "check_tip": check_tip,
                "status": status,
                "status_tip": tip,
                "key_var": key_var,
                "key_combo": key_combo,
                "path_var": path_var,
                "path_entry": path_entry,
                "path_tip": path_tip,
            }

    def _on_target_check(self, target_id):
        if self._updating_targets:
            return
        row = self.target_rows.get(target_id)
        if not row:
            return
        opts = self.options_for(target_id)
        opts["enabled"] = bool(row["var"].get())
        self._apply_target_toggle()

    def _apply_target_toggle(self):
        self.invalidate_plan()
        self.schedule_persist_preferences()
        self.render_targets()
        self.render_sidebar_summary()
        self.update_status_summary()

    def _commit_target_key(self, tid, var):
        if self._updating_targets:
            return
        target = next((t for t in self.targets if t.get("id") == tid), None)
        if not target:
            return
        meta = target.get("keyModes") or ["literal", "env", "none"]
        labels = target.get("keyModeLabels") or {}
        chosen = var.get()
        mode = next((m for m in meta if labels.get(m, m) == chosen), meta[0] if meta else "literal")
        opts = self.options_for(tid)
        if opts.get("keyMode") != mode:
            opts["keyMode"] = mode
            self.handle_options_changed()

    def _commit_target_path(self, tid, var):
        if self._updating_targets:
            return
        value = var.get().strip()
        opts = self.options_for(tid)
        if str(opts.get("configPath") or "") != value:
            opts["configPath"] = value
            self.handle_options_changed()

    # ------------------------------------------------------------------ export limits
    @staticmethod
    def _limit_text(value):
        try:
            number = int(value or 0)
        except (TypeError, ValueError):
            number = 0
        return f"{number:,}" if number > 0 else ""

    def _sync_limits_ui(self):
        focus = None
        try:
            focus = self.root.focus_get()
        except Exception:
            pass
        ctx_text = self._limit_text(self.limits.get("maxContext"))
        if focus is not self.max_context_entry and self.max_context_var.get() != ctx_text:
            self.max_context_var.set(ctx_text)
        out_text = self._limit_text(self.limits.get("maxOutput"))
        if focus is not self.max_output_entry and self.max_output_var.get() != out_text:
            self.max_output_var.set(out_text)
        self._refresh_context_preview()
        self._refresh_max_preview()
        for var, options, code in (
            (self._reasoning_var, REASONING_OPTIONS, self.reasoning_mode),
            (self._vision_var, CAP_OPTIONS, self.capability_modes.get("vision", "follow")),
            (self._tools_var, CAP_OPTIONS, self.capability_modes.get("tools", "on")),
        ):
            text = next((t for t, c in options if c == code), options[0][0])
            if var.get() != text:
                var.set(text)

    def _refresh_context_preview(self):
        cap = int(self.limits.get("maxContext") or 0)
        if self.context_preview is not None:
            self.context_preview.configure(text=(f"≤ {format_tokens(cap)}" if cap > 0 else "不限制"))

    def _refresh_max_preview(self):
        cap = int(self.limits.get("maxOutput") or 0)
        if self.max_preview is not None:
            self.max_preview.configure(text=(f"≤ {format_tokens(cap)}" if cap > 0 else "不限制"))

    def _commit_limit(self, key, var, refresh, presets):
        raw = var.get().strip()
        matched, preset_val = match_token_preset(presets, raw)
        if matched and preset_val is not None:
            value = preset_val
        elif raw in ("", "不限制"):
            value = 0
        else:
            try:
                value = int(raw.replace(",", ""))
            except ValueError:
                var.set(self._limit_text(self.limits.get(key)))
                refresh()
                return
        value = max(0, min(value, 20_000_000))
        desired = self._limit_text(value)
        if var.get() != desired:
            var.set(desired)
        if value != int(self.limits.get(key) or 0):
            limits = dict(self.limits)
            limits[key] = value
            self.limits = limits
            self.handle_options_changed(refresh_models=True)
        refresh()

    def _commit_max_context(self, _event=None):
        self._commit_limit(
            "maxContext", self.max_context_var, self._refresh_context_preview, EXPORT_CONTEXT_PRESETS
        )

    def _commit_max_output(self, _event=None):
        self._commit_limit(
            "maxOutput", self.max_output_var, self._refresh_max_preview, EXPORT_OUTPUT_PRESETS
        )

    def _commit_mode_label(self, var, options, handler):
        code = next((c for text, c in options if text == var.get()), options[0][1])
        handler(code)

    def _commit_reasoning(self, code):
        if self.reasoning_mode != code:
            self.reasoning_mode = code
            self.save_ui_prefs()
            self.handle_options_changed()

    def _commit_vision(self, code):
        if self.capability_modes.get("vision") != code:
            self.capability_modes["vision"] = code
            self.save_ui_prefs()
            self.handle_options_changed()

    def _commit_tools(self, code):
        if self.capability_modes.get("tools") != code:
            self.capability_modes["tools"] = code
            self.save_ui_prefs()
            self.handle_options_changed()

    # ------------------------------------------------------------------ rendering
    def render_targets(self):
        self._updating_targets = True
        try:
            self._sync_limits_ui()
            self._ensure_targets_ui()
            selected = self.selected_total()
            enabled_count = 0
            for target in self.targets:
                tid = target.get("id")
                row = self.target_rows.get(tid)
                if not row:
                    continue
                opts = self.options_for(tid)
                enabled = bool(opts.get("enabled", False))
                if bool(row["var"].get()) != enabled:
                    row["var"].set(enabled)
                if enabled:
                    enabled_count += 1
                compat, skipped = self.target_compat(target)
                if not enabled:
                    status_text, color, bold = "未启用", FAINT, False
                    tip_text = "勾选左侧复选框以启用该目标"
                elif selected == 0:
                    status_text, color, bold = "待选模型", MUTED, False
                    tip_text = "先在第 1 步勾选至少一个模型"
                elif not compat:
                    status_text, color, bold = "不兼容", DANGER, False
                    skipped_names = "、".join(self._protocol_label(p) for p in skipped)
                    tip_text = f"所选协议（{skipped_names}）不被该目标支持"
                else:
                    status_text, color, bold = "将写入", ACCENT_DARK, True
                    tip_text = "生成预览时会写入该配置文件"
                if row["status"].cget("text") != status_text:
                    row["status"].configure(text=status_text)
                row["status"].configure(fg=color, font=font(9, bold))
                row["status_tip"].text = tip_text

                key_meta = target.get("keyModes") or ["literal", "env", "none"]
                labels = target.get("keyModeLabels") or {}
                values_list = [labels.get(m, m) for m in key_meta]
                if list(row["key_combo"].cget("values")) != values_list:
                    row["key_combo"].configure(values=values_list)
                current_mode = opts.get("keyMode") or (target.get("defaults") or {}).get("keyMode") or key_meta[0]
                desired_label = labels.get(current_mode, current_mode)
                if row["key_var"].get() != desired_label:
                    row["key_var"].set(desired_label)

                path_val = str(opts.get("configPath") or "")
                if row["path_var"].get() != path_val:
                    row["path_var"].set(path_val)

                default_path = str(target.get("displayPath") or target.get("path") or "未检测到默认路径")
                hint = str(target.get("hint") or "")
                name = str(target.get("name") or tid)
                row["check_tip"].text = f"{name}\n默认路径：{default_path}" + (f"\n{hint}" if hint else "")
                row["path_tip"].text = f"留空使用默认路径：{default_path}"
            self.target_count_label.configure(text=f"{enabled_count} / {len(self.targets)} 已启用")
        finally:
            self._updating_targets = False
        self._update_targets_footer()

    def _update_targets_footer(self):
        selected = self.selected_total()
        enabled_targets = sum(1 for t in self.targets if self.target_effective(t))
        if not self.targets:
            summary = "正在加载导出目标…"
            state = "disabled"
        elif selected == 0:
            summary = "请先在第 1 步勾选至少一个模型。"
            state = "disabled"
        elif enabled_targets == 0:
            summary = "请至少勾选一个与所选协议兼容的目标。"
            state = "disabled"
        else:
            summary = f"将写入 {enabled_targets} 个目标"
            state = "normal"
        if self.compat_summary_label.cget("text") != summary:
            self.compat_summary_label.configure(text=summary)
        if str(self.to_review_btn.cget("state")) != state:
            self.to_review_btn.configure(state=state)
