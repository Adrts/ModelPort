"""Preview & apply page: summary, file list, diff viewer and apply bar."""
from __future__ import annotations

import tkinter as tk
from pathlib import Path
from tkinter import filedialog, ttk
from typing import TYPE_CHECKING, Any, Literal

from .theme import (
    ACCENT,
    ACCENT_DARK,
    ACCENT_SOFT,
    BG,
    BLUE,
    BORDER,
    CARD,
    CODE_BG,
    CODE_TEXT,
    DANGER,
    DIFF_ADD_BG,
    DIFF_ADD_FG,
    DIFF_DEL_BG,
    DIFF_DEL_FG,
    DIFF_HUNK_BG,
    DIFF_HUNK_FG,
    FAINT,
    MUTED,
    TEXT,
    WARNING,
    Tooltip,
    card,
    font,
    mono,
    px,
    primary_button,
    secondary_button,
    small_button,
)
from .util import basename, copy_to_clipboard

STATUS_LABELS = {"new": "新建", "update": "更新", "unchanged": "无变化"}


class ReviewMixin:
    if TYPE_CHECKING:
        root: Any
        api: Any
        plan: Any
        plan_applied: bool
        applied_results: Any
        targets: Any
        selection: Any
        limits: Any
        reasoning_mode: str
        capability_modes: Any
        mode: str
        to_review_btn: Any
        _busy_button: Any
        flash_status: Any
        open_reveal_dialog: Any
        options_for: Any
        refresh_state_async: Any
        render_all: Any
        run_async: Any
        selected_total: Any
        show_error: Any
        show_preview_view: Any
        show_workspace_view: Any
        target_effective: Any

    def build_preview_workspace(self, parent):
        parent.configure(style="TFrame")
        parent.grid_rowconfigure(3, weight=1)
        parent.grid_columnconfigure(0, weight=1)

        head = tk.Frame(parent, bg=BG)
        head.grid(row=0, column=0, sticky="ew", pady=(0, px(10)))
        head.grid_columnconfigure(0, weight=1)
        tk.Label(head, text="预览与应用", font=font(15, True), bg=BG, fg=TEXT, anchor="w").grid(
            row=0, column=0, sticky="w"
        )
        hactions = tk.Frame(head, bg=BG)
        hactions.grid(row=0, column=1, sticky="e", padx=(px(12), 0))
        self.back_to_workspace_btn = secondary_button(hactions, "← 返回模型选择", self.show_workspace_view)
        self.back_to_workspace_btn.pack(side="left", padx=(0, px(6)))
        self.regenerate_btn = secondary_button(hactions, "重新生成", self._regenerate_plan)
        self.regenerate_btn.pack(side="left")

        self.backup_var = tk.BooleanVar(value=True)

        self.apply_banner = tk.Frame(parent, bg=ACCENT_SOFT, highlightbackground=ACCENT, highlightthickness=1)
        self.apply_banner_label = tk.Label(
            self.apply_banner,
            text="", font=font(9), bg=ACCENT_SOFT, fg=TEXT, anchor="w", justify="left",
            wraplength=px(300),
        )
        self.apply_banner_label.pack(fill="x", padx=px(12), pady=px(8))
        self.apply_banner.bind(
            "<Configure>",
            lambda e: self.apply_banner_label.configure(wraplength=max(px(120), e.width - px(28))),
        )

        summary_row = tk.Frame(parent, bg=BG)
        summary_row.grid(row=2, column=0, sticky="ew", pady=(0, px(8)))
        self.summary_label = tk.Label(summary_row, text="尚未生成预览", font=font(9), bg=BG, fg=FAINT, anchor="w")
        self.summary_label.pack(side="left")

        split_holder = tk.Frame(parent, bg=BG)
        split_holder.grid(row=3, column=0, sticky="nsew")
        split_holder.grid_rowconfigure(0, weight=1)
        split_holder.grid_columnconfigure(0, weight=1)
        self.paned = ttk.Panedwindow(split_holder, orient="horizontal")
        self.paned.grid(row=0, column=0, sticky="nsew")

        # ---------------- left: file list
        left = card(self.paned)
        left.grid_rowconfigure(1, weight=1)
        left.grid_columnconfigure(0, weight=1)
        thead = tk.Frame(left, bg=CARD)
        thead.grid(row=0, column=0, sticky="ew", padx=px(12), pady=(px(10), px(8)))
        tk.Label(thead, text="将写入的文件", font=font(10, True), bg=CARD, fg=TEXT, anchor="w").pack(anchor="w")
        self.file_list_sub_label = tk.Label(
            thead, text="", font=font(8), bg=CARD, fg=MUTED, anchor="w", justify="left",
            wraplength=px(300),
        )

        tree_wrap = tk.Frame(left, bg=CARD)
        tree_wrap.grid(row=1, column=0, sticky="nsew", padx=px(10))
        tree_wrap.grid_rowconfigure(0, weight=1)
        tree_wrap.grid_columnconfigure(0, weight=1)
        self.files_tree = ttk.Treeview(
            tree_wrap, columns=("status", "target", "file"), show="headings", selectmode="browse",
        )
        columns: list[tuple[str, str, int, int, bool, Literal["w", "e"]]] = [
            ("status", "状态", 44, 42, False, "w"),
            ("target", "目标", 120, 108, False, "w"),
            ("file", "文件", 150, 90, True, "w"),
        ]
        for col, text, width, min_w, stretch, anchor in columns:
            self.files_tree.heading(col, text=text, anchor=anchor)
            self.files_tree.column(
                col, width=px(width), minwidth=px(min_w), stretch=stretch, anchor=anchor,
            )
        self.files_tree.grid(row=0, column=0, sticky="nsew")
        for status, color in [("new", ACCENT_DARK), ("update", WARNING), ("unchanged", BLUE), ("error", DANGER)]:
            self.files_tree.tag_configure(status, foreground=color)
        self.files_tree.bind("<<TreeviewSelect>>", self._on_file_select)
        fvbar = ttk.Scrollbar(tree_wrap, orient="vertical", command=self.files_tree.yview)
        self.files_tree.configure(yscrollcommand=fvbar.set)
        fvbar.grid(row=0, column=1, sticky="ns")

        self.plan_warnings_label = tk.Label(
            left, text="", font=font(8), bg=CARD, fg=WARNING, anchor="w", justify="left",
            wraplength=px(260),
        )
        self.plan_warnings_label.grid(row=2, column=0, sticky="ew", padx=px(12), pady=(px(6), px(10)))
        left.bind(
            "<Configure>",
            lambda e: (
                self.file_list_sub_label.configure(wraplength=max(px(120), e.width - px(24))),
                self.plan_warnings_label.configure(wraplength=max(px(120), e.width - px(24))),
            ),
        )

        # ---------------- right: preview
        right = card(self.paned)
        right.grid_rowconfigure(1, weight=1)
        right.grid_columnconfigure(0, weight=1)
        phead = tk.Frame(right, bg=CARD)
        phead.grid(row=0, column=0, sticky="ew", padx=px(12), pady=(px(10), px(6)))
        phead.grid_columnconfigure(0, weight=1)
        self.preview_path_label = tk.Label(
            phead, text="—", font=mono(9), bg=CARD, fg=TEXT, anchor="w", justify="left",
            wraplength=px(360),
        )
        self.preview_path_label.grid(row=0, column=0, sticky="ew")
        controls_row = tk.Frame(phead, bg=CARD)
        controls_row.grid(row=1, column=0, sticky="ew", pady=(px(6), 0))
        view_actions = tk.Frame(controls_row, bg=CARD)
        view_actions.pack(side="left")
        self.view_mode_var = tk.StringVar(value=self.view_mode)
        self.view_diff_btn = ttk.Radiobutton(
            view_actions, text="差异", value="diff", variable=self.view_mode_var,
            command=self._on_view_mode_change, style="Card.TRadiobutton",
        )
        self.view_diff_btn.pack(side="left")
        self.view_full_btn = ttk.Radiobutton(
            view_actions, text="完整内容", value="full", variable=self.view_mode_var,
            command=self._on_view_mode_change, style="Card.TRadiobutton",
        )
        self.view_full_btn.pack(side="left", padx=(px(8), 0))
        self.hint_btn = small_button(controls_row, "提示与说明", self._open_hints_dialog)
        self.hint_btn.pack(side="right")
        self._hints_payload = None
        self._hint_btn_visible = False
        file_actions = tk.Frame(phead, bg=CARD)
        file_actions.grid(row=2, column=0, sticky="e", pady=(px(4), 0))
        copy_btn = small_button(file_actions, "复制", self._copy_preview)
        copy_btn.pack(side="left", padx=(0, px(4)))
        reveal_btn = small_button(file_actions, "显示密钥", self._reveal_file)
        reveal_btn.pack(side="left", padx=(0, px(4)))
        export_btn = small_button(file_actions, "导出", self._export_file)
        export_btn.pack(side="left")
        Tooltip(copy_btn, "复制打码后的预览内容")
        Tooltip(reveal_btn, "临时显示包含真实密钥的完整内容")
        Tooltip(export_btn, "把完整配置导出到文件")

        self.code_wrap = tk.Frame(right, bg=BORDER, padx=1, pady=1)
        self.code_wrap.grid(row=1, column=0, sticky="nsew", padx=px(12), pady=(0, px(10)))
        self.code_wrap.grid_rowconfigure(0, weight=1)
        self.code_wrap.grid_columnconfigure(0, weight=1)
        self.code_text = tk.Text(
            self.code_wrap, bg=CODE_BG, fg=CODE_TEXT, insertbackground=TEXT,
            font=mono(9), relief="flat", bd=0, wrap="none", state="disabled",
            width=20, height=8,
        )
        self.code_text.grid(row=0, column=0, sticky="nsew")
        vbar = ttk.Scrollbar(self.code_wrap, orient="vertical", command=self.code_text.yview)
        hbar = ttk.Scrollbar(self.code_wrap, orient="horizontal", command=self.code_text.xview)
        self.code_text.configure(yscrollcommand=vbar.set, xscrollcommand=hbar.set)
        vbar.grid(row=0, column=1, sticky="ns")
        hbar.grid(row=1, column=0, sticky="ew")
        self.code_text.tag_configure("plain", foreground=CODE_TEXT)
        self.code_text.tag_configure("muted", foreground=FAINT)
        self.code_text.tag_configure("add", foreground=DIFF_ADD_FG, background=DIFF_ADD_BG)
        self.code_text.tag_configure("del", foreground=DIFF_DEL_FG, background=DIFF_DEL_BG)
        self.code_text.tag_configure("hunk", foreground=DIFF_HUNK_FG, background=DIFF_HUNK_BG)
        self.code_text.tag_configure("header", foreground=MUTED)

        def _wrap_right(event):
            self.preview_path_label.configure(wraplength=max(px(120), event.width - px(24)))

        right.bind("<Configure>", _wrap_right)

        self.paned.add(left, weight=0)
        self.paned.add(right, weight=1)

        # ---------------- apply bar
        bar = card(parent)
        bar.grid(row=4, column=0, sticky="ew", pady=(px(10), 0))
        binn = tk.Frame(bar, bg=CARD)
        binn.pack(fill="x", padx=px(12), pady=px(8))
        ttk.Checkbutton(
            binn, text="写入前备份现有文件", variable=self.backup_var,
            command=self._on_backup_toggle, style="Card.TCheckbutton",
        ).pack(side="left")
        right_actions = tk.Frame(binn, bg=CARD)
        right_actions.pack(side="right")
        self.apply_note_label = tk.Label(right_actions, text="", font=font(8), bg=CARD, fg=FAINT)
        self.apply_note_label.pack(side="left", padx=(0, px(10)))
        self.apply_btn = primary_button(right_actions, "应用配置", self.apply_plan_async, state="disabled")
        self.apply_btn.pack(side="right")

        self._preview_cache_key = None
        self._preview_cache_sig = None
        self._sash_ready = False
        self._last_sash_width = 0
        self.paned.bind("<Configure>", self._on_paned_configure)
        self.render_review()

    # ------------------------------------------------------------------ layout helpers
    def _set_sash_pos(self, pos):
        try:
            width = self.paned.winfo_width()
            if width <= px(200):
                return
            min_left = px(310)
            min_right = px(340)
            low = min_left if width - min_right >= min_left else max(px(160), int(width * 0.35))
            high = max(low, width - min_right)
            clamped = max(low, min(high, pos))
            self.paned.sashpos(0, clamped)
            self._sash_ready = True
        except tk.TclError:
            pass

    def _on_paned_configure(self, event):
        width = event.width
        if width <= px(200):
            return
        old = self._last_sash_width
        if width == old:
            return
        self._last_sash_width = width
        ratio = 0.40
        if old > 0 and self._sash_ready:
            try:
                current = self.paned.sashpos(0)
                if old > 0:
                    ratio = max(0.28, min(0.46, current / old))
            except tk.TclError:
                pass
        target = int(width * ratio)
        self.root.after_idle(lambda p=target: self._set_sash_pos(p))

    def _init_review_sash(self):
        if self._sash_ready:
            return
        try:
            width = self.paned.winfo_width()
        except tk.TclError:
            return
        if width <= px(200):
            self.root.after(80, self._init_review_sash)
            return
        self._last_sash_width = width
        self._set_sash_pos(int(width * 0.40))

    # ------------------------------------------------------------------ summary
    def _update_summary(self, summary):
        if not summary:
            self.summary_label.configure(text="尚未生成预览", fg=FAINT)
            return
        total = summary.get("total", 0)
        new = summary.get("new", 0)
        update = summary.get("update", 0)
        unchanged = summary.get("unchanged", 0)
        errors = summary.get("errors", 0)
        parts = [f"共 {total} 个文件"]
        if new:
            parts.append(f"新建 {new}")
        if update:
            parts.append(f"更新 {update}")
        if unchanged:
            parts.append(f"无变化 {unchanged}")
        if errors:
            parts.append(f"目标失败 {errors}")
        self.summary_label.configure(text="  ·  ".join(parts), fg=TEXT)

    def _set_file_list_message(self, text):
        if text:
            self.file_list_sub_label.configure(text=text)
            if not self.file_list_sub_label.winfo_ismapped():
                self.file_list_sub_label.pack(anchor="w", pady=(px(2), 0))
        elif self.file_list_sub_label.winfo_ismapped():
            self.file_list_sub_label.pack_forget()

    def _set_hints(self, payload):
        self._hints_payload = payload
        total = 0
        if payload:
            total = len(payload.get("warnings") or []) + len(payload.get("notes") or [])
        if not payload or total == 0:
            if self._hint_btn_visible:
                self.hint_btn.pack_forget()
                self._hint_btn_visible = False
            return
        warnings = payload.get("warnings") or []
        notes = payload.get("notes") or []
        if warnings and notes:
            label_text = f"⚠ {len(warnings)} 条提示 · {len(notes)} 条说明"
        elif warnings:
            label_text = f"⚠ {len(warnings)} 条提示"
        else:
            label_text = f"说明 {len(notes)}"
        self.hint_btn.configure(text=label_text)
        if not self._hint_btn_visible:
            self.hint_btn.pack(side="right")
            self._hint_btn_visible = True

    def _open_hints_dialog(self):
        data = self._hints_payload
        if not data:
            return
        from .dialogs import HintsDialog

        HintsDialog(
            self, data.get("path", ""), data.get("warnings") or [], data.get("notes") or [], data.get("meta", "")
        )

    # ------------------------------------------------------------------ rendering
    def active_file(self):
        files = (self.plan or {}).get("files") or []
        if not files:
            return None
        for file in files:
            if file.get("id") == self.active_file_id:
                return file
        return files[0]

    def render_review(self):
        if not self._sash_ready:
            self.root.after(80, self._init_review_sash)
        if self.applied_results:
            results = self.applied_results.get("results") or []
            applied = [r for r in results if r.get("applied")]
            failed = [
                r for r in results if r.get("error") or (not r.get("applied") and r.get("reason") != "内容未变化")
            ]
            lines = [f"已写入 {len(applied)} 个文件" + (f" · {len(failed)} 个失败" if failed else "")]
            if failed:
                lines.append("失败：" + "；".join(str(r.get("error") or "未知错误") for r in failed[:3]))
            self.apply_banner_label.configure(text="\n".join(lines))
            if not self.apply_banner.winfo_ismapped():
                self.apply_banner.grid(row=1, column=0, sticky="ew", pady=(0, px(8)))
        else:
            self.apply_banner.grid_remove()

        if not self.plan:
            creating = bool(getattr(self, "creating_plan", False))
            if creating:
                self.summary_label.configure(text="正在生成配置预览…", fg=MUTED)
                list_text = "正在计算差异…"
                hint_lines = ["正在生成配置预览…", "", "正在根据已选模型与导出目标计算差异，请稍候。"]
            else:
                self._update_summary(None)
                selected = self.selected_total()
                usable = sum(1 for target in self.targets if self.target_effective(target))
                if selected == 0:
                    list_text = "还没有选择模型"
                    hint_lines = ["尚未生成预览", "", "请先到「1 模型选择」页签勾选要导出的模型。"]
                elif usable == 0:
                    list_text = "还没有可写入的目标"
                    hint_lines = ["尚未生成预览", "", "请先到「2 导出目标」页签勾选至少一个与所选协议兼容的目标。"]
                else:
                    list_text = "等待生成预览"
                    hint_lines = ["尚未生成预览", "", "点击「2 导出目标」页底部的「生成配置预览」，或直接切换到本页签自动生成。"]
            for iid in self.files_tree.get_children():
                self.files_tree.delete(iid)
            self._set_file_list_message(list_text)
            self.plan_warnings_label.configure(text="")
            self.preview_path_label.configure(text="—")
            self._preview_cache_key = None
            self._set_code_text([(line, "muted") for line in hint_lines])
            self._set_hints(None)
            self.apply_btn.configure(state="disabled", text="应用配置")
            self.apply_note_label.configure(text="")
            self._update_view_toggle()
            return

        plan = self.plan
        self._update_summary(plan.get("summary") or {})
        files = plan.get("files") or []
        if not self.active_file_id or not any(f.get("id") == self.active_file_id for f in files):
            self.active_file_id = files[0].get("id") if files else None
        sig = (
            plan.get("id"),
            tuple((f.get("id"), f.get("status"), f.get("displayPath")) for f in files),
        )
        if sig != self._preview_cache_sig:
            self._preview_cache_sig = sig
            for iid in self.files_tree.get_children():
                self.files_tree.delete(iid)
            for f in files:
                fid = f.get("id")
                status = f.get("status") or "new"
                self.files_tree.insert(
                    "",
                    "end",
                    iid=fid,
                    values=(
                        STATUS_LABELS.get(status, status),
                        str(f.get("targetName") or ""),
                        basename(f.get("path", "")) or str(f.get("displayPath") or ""),
                    ),
                    tags=(status if status in ("new", "update", "unchanged") else "error",),
                )
        self._set_file_list_message("")
        if self.active_file_id and self.files_tree.exists(self.active_file_id):
            if tuple(self.files_tree.selection()) != (self.active_file_id,):
                self.files_tree.selection_set(self.active_file_id)

        warnings = []
        for target in plan.get("targets") or []:
            if target.get("error"):
                warnings.append(f"{target.get('name', '')}：{target.get('error')}")
            for skipped in target.get("skipped") or []:
                warnings.append(
                    f"{target.get('name', '')}：跳过 {skipped.get('label', '')} — {skipped.get('reason', '')}"
                )
        seen = []
        for w in warnings:
            if w not in seen:
                seen.append(w)
        self.plan_warnings_label.configure(text="\n".join("⚠ " + w for w in seen[:6]))

        self.render_preview(self.active_file())
        pending = sum(1 for f in files if f.get("status") != "unchanged")
        if self.plan_applied:
            self.apply_btn.configure(state="disabled", text="已应用")
            self.apply_note_label.configure(text="")
        else:
            self.apply_btn.configure(state="normal" if pending > 0 else "disabled", text=f"应用 {pending} 个文件")
            self._update_apply_note()

    def _update_view_toggle(self):
        try:
            if self.view_mode_var.get() != self.view_mode:
                self.view_mode_var.set(self.view_mode)
        except tk.TclError:
            pass

    def _update_apply_note(self):
        if not self.plan or self.plan_applied:
            return
        pending = sum(1 for f in (self.plan.get("files") or []) if f.get("status") != "unchanged")
        if pending <= 0:
            self.apply_note_label.configure(text="")
            return
        suffix = "，并备份原文件" if self.backup_var.get() else "，不备份"
        self.apply_note_label.configure(text=f"将写入 {pending} 个文件{suffix}")

    def _on_backup_toggle(self):
        self._update_apply_note()

    def render_preview(self, file):
        if not file:
            self.preview_path_label.configure(text="—")
            self._set_code_text([("选择一个文件查看内容…", "muted")])
            self._set_hints(None)
            self._update_view_toggle()
            self._preview_cache_key = None
            return
        display_path = file.get("displayPath") or file.get("path") or "—"
        self.preview_path_label.configure(text=display_path)
        warnings = []
        for item in file.get("warnings") or []:
            text = str(item)
            if text not in warnings:
                warnings.append(text)
        notes = [str(note) for note in (file.get("notes") or []) if str(note).strip()]
        size_kb = float(file.get("size") or 0) / 1024.0
        meta = f"大小 {size_kb:.1f} KB · 格式 {file.get('format', 'text')}"
        self._set_hints({
            "path": display_path,
            "warnings": warnings,
            "notes": notes,
            "meta": meta,
        })
        cache_key = (self.plan.get("id") if self.plan else None, file.get("id"), self.view_mode)
        if cache_key != self._preview_cache_key:
            self._preview_cache_key = cache_key
            text = file.get("diff") if self.view_mode == "diff" else file.get("contentMasked")
            if not text:
                message = "内容与原文件一致，没有差异。" if self.view_mode == "diff" else "（空文件）"
                self._set_code_text([(message, "muted")])
            else:
                lines = []
                for line in str(text).split("\n"):
                    tag = "plain"
                    if self.view_mode == "diff":
                        if line.startswith("+++") or line.startswith("---"):
                            tag = "header"
                        elif line.startswith("@@"):
                            tag = "hunk"
                        elif line.startswith("+"):
                            tag = "add"
                        elif line.startswith("-"):
                            tag = "del"
                    lines.append((line, tag))
                self._set_code_text(lines)
        self._update_view_toggle()

    def _set_code_text(self, lines):
        self.code_text.configure(state="normal")
        self.code_text.delete("1.0", "end")
        for idx, (line, tag) in enumerate(lines):
            self.code_text.insert("end", line + ("\n" if idx < len(lines) - 1 else ""), tag)
        self.code_text.configure(state="disabled")
        self.code_text.yview_moveto(0)
        self.code_text.xview_moveto(0)

    def _on_file_select(self, _event=None):
        sel = self.files_tree.selection()
        if not sel:
            return
        self.active_file_id = sel[0]
        self.render_preview(self.active_file())

    def _on_view_mode_change(self):
        mode = self.view_mode_var.get()
        if mode not in ("diff", "full") or mode == self.view_mode:
            return
        self.view_mode = mode
        self.render_preview(self.active_file())

    def _regenerate_plan(self):
        if self.selected_total() == 0:
            self.flash_status("先在「模型选择」勾选至少一个模型。", True)
            return
        self.create_plan_async()

    # ------------------------------------------------------------------ plan / apply
    def create_plan_async(self):
        if self.creating_plan:
            return
        if self.selected_total() == 0:
            self.flash_status("请先选择至少一个模型。", True)
            return
        selections = [
            {"connectionId": cid, "modelIds": sorted(ids)}
            for cid, ids in self.selection.items()
            if ids
        ]
        targets = []
        for target in self.targets:
            tid = target.get("id")
            targets.append({"id": tid, "enabled": self.target_effective(target), "options": dict(self.options_for(tid))})
        if not any(t.get("enabled") for t in targets):
            self.flash_status("没有启用的、协议兼容的目标。", True)
            return
        body = {
            "selections": selections,
            "targets": targets,
            "includeCosts": False,
            "limits": dict(self.limits),
            "reasoningMode": self.reasoning_mode,
            "capabilityModes": dict(self.capability_modes),
        }
        self.creating_plan = True
        self._busy_button(self.to_review_btn, True, "生成中…")
        self.flash_status("正在生成配置预览…", hold=30)
        if self.mode == "preview":
            self.render_review()

        def ok(data):
            self.creating_plan = False
            self._busy_button(self.to_review_btn, False)
            plan = data.get("plan") or {}
            self.plan = plan
            self.plan_applied = False
            self.applied_results = None
            files = plan.get("files") or []
            self.active_file_id = files[0].get("id") if files else None
            self.show_preview_view()
            self.render_review()
            total = (plan.get("summary") or {}).get("total", len(files))
            self.flash_status(f"已生成 {total} 个文件的预览", hold=5)

        def fail(exc):
            self.creating_plan = False
            self._busy_button(self.to_review_btn, False)
            if self.mode == "preview":
                self.render_review()
            self.flash_status("生成失败：" + str(exc), True, hold=6)
            self.show_error("生成失败", str(exc))

        self.run_async(lambda: self.api.post("/api/plan", body), ok, fail)

    def apply_plan_async(self):
        if not self.plan or self.plan_applied:
            return
        backup = bool(self.backup_var.get())
        self._busy_button(self.apply_btn, True, "正在写入…")
        self.flash_status("正在写入配置文件…", hold=30)

        def ok(result):
            self._busy_button(self.apply_btn, False)
            self.applied_results = result or {}
            self.plan_applied = True
            self.render_review()
            applied_count = sum(1 for r in (self.applied_results.get("results") or []) if r.get("applied"))

            def done(_data):
                self.render_all()
                self.flash_status(f"已写入 {applied_count} 个配置文件", hold=6)

            self.refresh_state_async(render=False, on_done=done)

        def fail(exc):
            self._busy_button(self.apply_btn, False)
            self.flash_status("写入失败：" + str(exc), True, hold=6)
            self.show_error("写入失败", str(exc))

        self.run_async(
            lambda: self.api.post("/api/apply", {"planId": self.plan.get("id"), "backup": backup}),
            ok,
            fail,
        )

    # ------------------------------------------------------------------ preview actions
    def _copy_preview(self):
        file = self.active_file()
        if not file:
            return
        copy_to_clipboard(self.root, str(file.get("contentMasked") or ""))
        self.flash_status("已复制预览内容（密钥已打码）", hold=4)

    def _reveal_active_content(self, on_ok):
        file = self.active_file()
        if not file or not self.plan:
            return
        plan_id = self.plan.get("id")
        file_id = file.get("id")

        def work():
            return self.api.post(f"/api/plan/{plan_id}/reveal", {"fileId": file_id})

        def ok(data):
            on_ok(file, data.get("content") or "")

        self.run_async(work, ok, lambda exc: self.show_error("读取完整配置失败", str(exc)))

    def _reveal_file(self):
        def show(file, content):
            self.open_reveal_dialog(
                "完整配置（含真实密钥）",
                f"{file.get('displayPath') or file.get('path', '')} · 请勿把内容粘贴到公开位置",
                content,
            )

        self._reveal_active_content(show)

    def _export_file(self):
        def save(file, content):
            initial = basename(file.get("path") or "config.txt")
            path = filedialog.asksaveasfilename(
                parent=self.root, title="导出配置文件", initialfile=initial,
                defaultextension="", filetypes=[("所有文件", "*.*")],
            )
            if not path:
                return
            try:
                Path(path).write_text(content, encoding="utf-8")
            except OSError as exc:
                self.show_error("导出失败", str(exc))
                return
            self.flash_status("已导出配置文件：" + path, hold=5)

        self._reveal_active_content(save)
