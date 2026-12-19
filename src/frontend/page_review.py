"""Preview mode: summary, file list, diff viewer and apply bar."""
from __future__ import annotations

import tkinter as tk
from pathlib import Path
from tkinter import filedialog, ttk

from theme import (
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
    FAINT,
    MUTED,
    TEXT,
    WARNING,
    WARNING_SOFT,
    card,
    font,
    label,
    mono,
    primary_button,
    px,
    secondary_button,
    small_button,
)
from util import basename, copy_to_clipboard

STATUS_LABELS = {"new": "新建", "update": "更新", "unchanged": "无变化"}


class ReviewMixin:
    def build_preview_workspace(self, parent):
        parent.configure(bg=BG)
        parent.grid_rowconfigure(3, weight=1)
        parent.grid_columnconfigure(0, weight=1)

        head = tk.Frame(parent, bg=BG)
        head.grid(row=0, column=0, sticky="ew", padx=px(22), pady=(px(16), px(10)))
        head.grid_columnconfigure(0, weight=1)
        hleft = tk.Frame(head, bg=BG)
        hleft.grid(row=0, column=0, sticky="w")
        tk.Label(hleft, text="预览与应用", font=font(16, True), bg=BG, fg=TEXT, anchor="w").pack(anchor="w")
        self.preview_subtitle_label = tk.Label(
            hleft,
            text="检查差异后写入；预览中的密钥已打码，写入前可自动备份现有文件。",
            font=font(9), bg=BG, fg=MUTED, anchor="w", justify="left", wraplength=px(480),
        )
        self.preview_subtitle_label.pack(anchor="w", pady=(px(3), 0))
        hleft.bind("<Configure>", lambda e: self.preview_subtitle_label.configure(wraplength=max(px(120), e.width)))
        hactions = tk.Frame(head, bg=BG)
        hactions.grid(row=0, column=1, sticky="e", padx=(px(12), 0))
        self.back_to_workspace_btn = secondary_button(hactions, "← 返回模型工作区", self.show_workspace_view)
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

        # summary tiles
        self.review_summary = tk.Frame(parent, bg=BG)
        self.review_summary.grid(row=2, column=0, sticky="ew", padx=px(22), pady=(0, px(8)))
        self.summary_tiles = {}
        specs = [
            ("total", "个文件", TEXT),
            ("new", "新建", ACCENT_DARK),
            ("update", "更新", WARNING),
            ("unchanged", "无变化", MUTED),
            ("errors", "目标失败", DANGER),
        ]
        for key, text, color in specs:
            tile = tk.Frame(
                self.review_summary, bg=CARD, highlightbackground=BORDER, highlightthickness=1,
                padx=px(10), pady=px(4),
            )
            value_label = tk.Label(tile, text="0", font=mono(11, True), bg=CARD, fg=color)
            value_label.pack(side="left")
            text_label = tk.Label(tile, text=" " + text, font=font(8), bg=CARD, fg=MUTED)
            text_label.pack(side="left")
            self.summary_tiles[key] = (tile, value_label)
        self.summary_placeholder = tk.Label(
            self.review_summary, text="尚未生成预览", font=font(9), bg=BG, fg=FAINT,
        )

        # split area
        split_holder = tk.Frame(parent, bg=BG)
        split_holder.grid(row=3, column=0, sticky="nsew", padx=px(22), pady=(0, 0))
        split_holder.grid_rowconfigure(0, weight=1)
        split_holder.grid_columnconfigure(0, weight=1)
        self.paned = tk.PanedWindow(
            split_holder, orient="horizontal", bg=BG, sashwidth=px(6), bd=0,
            sashrelief="flat", showhandle=False,
        )
        self.paned.grid(row=0, column=0, sticky="nsew")

        # ---------------- left: file list
        left = card(self.paned)
        left.grid_rowconfigure(1, weight=1)
        left.grid_columnconfigure(0, weight=1)
        thead = tk.Frame(left, bg=CARD)
        thead.grid(row=0, column=0, sticky="ew", padx=px(12), pady=(px(10), px(8)))
        label(thead, "将写入的文件", 10, TEXT, True, bg=CARD).pack(anchor="w")
        self.file_list_sub_label = label(thead, "等待生成…", 8, MUTED, bg=CARD, wraplength=px(280))
        self.file_list_sub_label.pack(anchor="w", pady=(px(2), 0))

        tree_wrap = tk.Frame(left, bg=BORDER, padx=1, pady=1)
        tree_wrap.grid(row=1, column=0, sticky="nsew", padx=px(10))
        tree_wrap.grid_rowconfigure(0, weight=1)
        tree_wrap.grid_columnconfigure(0, weight=1)
        self.files_tree = ttk.Treeview(
            tree_wrap, columns=("status", "name", "path"), show="headings", selectmode="browse",
        )
        for col, text, width, stretch in [
            ("status", "状态", 52, False),
            ("name", "文件", 170, False),
            ("path", "路径", 130, True),
        ]:
            self.files_tree.heading(col, text=text, anchor="w")
            self.files_tree.column(
                col, width=px(width), minwidth=px(width), stretch=stretch, anchor="w",
            )
        self.files_tree.grid(row=0, column=0, sticky="nsew")
        for status, color in [("new", ACCENT_DARK), ("update", WARNING), ("unchanged", BLUE), ("error", DANGER)]:
            self.files_tree.tag_configure(status, foreground=color)
        self.files_tree.bind("<<TreeviewSelect>>", self._on_file_select)
        fvbar = ttk.Scrollbar(tree_wrap, orient="vertical", command=self.files_tree.yview)
        self.files_tree.configure(yscrollcommand=fvbar.set)
        fvbar.grid(row=0, column=1, sticky="ns")
        fhbar = ttk.Scrollbar(tree_wrap, orient="horizontal", command=self.files_tree.xview)
        self.files_tree.configure(xscrollcommand=fhbar.set)
        fhbar.grid(row=1, column=0, sticky="ew")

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
        phead = tk.Frame(right, bg=CARD)
        phead.pack(fill="x", padx=px(12), pady=(px(9), px(6)))
        phead.grid_columnconfigure(0, weight=1)
        self.preview_path_label = tk.Label(
            phead, text="—", font=mono(9), bg=CARD, fg=TEXT, anchor="w", justify="left",
            wraplength=px(300),
        )
        self.preview_path_label.grid(row=0, column=0, sticky="ew")
        file_actions = tk.Frame(phead, bg=CARD)
        file_actions.grid(row=1, column=0, sticky="w", pady=(px(5), 0))
        small_button(file_actions, "复制", self._copy_preview).pack(side="left", padx=(0, px(4)))
        small_button(file_actions, "显示密钥", self._reveal_file).pack(side="left", padx=(0, px(4)))
        small_button(file_actions, "导出文件", self._export_file).pack(side="left", padx=(0, px(4)))
        view_actions = tk.Frame(phead, bg=CARD)
        view_actions.grid(row=2, column=0, sticky="w", pady=(px(4), 0))
        self.view_diff_btn = self._toggle_button(view_actions, "差异", lambda: self._set_view_mode("diff"))
        self.view_diff_btn.pack(side="left", padx=(0, px(3)))
        self.view_full_btn = self._toggle_button(view_actions, "完整", lambda: self._set_view_mode("full"))
        self.view_full_btn.pack(side="left")

        self.preview_warning_label = tk.Label(
            right, text="", font=font(8), bg=WARNING_SOFT, fg=WARNING,
            anchor="w", justify="left", wraplength=px(300), padx=px(8), pady=px(5),
        )
        # Reserve the notes strip before the expanding code view so it is never squeezed out.
        self.preview_notes_label = label(right, "", 8, FAINT, bg=CARD, wraplength=px(300))
        self.preview_notes_label.pack(side="bottom", fill="x", padx=px(12), pady=(0, px(8)))
        self.code_wrap = tk.Frame(right, bg=BORDER, padx=1, pady=1)
        self.code_wrap.pack(fill="both", expand=True, padx=px(12), pady=(0, px(8)))
        self.code_wrap.grid_rowconfigure(0, weight=1)
        self.code_wrap.grid_columnconfigure(0, weight=1)
        self.code_text = tk.Text(
            self.code_wrap, bg=CODE_BG, fg=CODE_TEXT, insertbackground=CODE_TEXT,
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
        self.code_text.tag_configure("muted", foreground="#7B8A9C")
        self.code_text.tag_configure("add", foreground="#A7F3D0", background="#143126")
        self.code_text.tag_configure("del", foreground="#FFB4B4", background="#3B1D22")
        self.code_text.tag_configure("hunk", foreground="#93C5FD", background="#172A44")
        self.code_text.tag_configure("header", foreground="#8B9CAD")

        def _wrap_right(event):
            wrap = max(px(120), event.width - px(24))
            self.preview_path_label.configure(wraplength=wrap)
            self.preview_notes_label.configure(wraplength=wrap)
            self.preview_warning_label.configure(wraplength=max(px(100), event.width - px(40)))

        right.bind("<Configure>", _wrap_right)

        self.paned.add(left, minsize=px(300), width=px(380))
        self.paned.add(right, minsize=px(420))

        # ---------------- apply bar
        bar = card(parent)
        bar.grid(row=4, column=0, sticky="ew", padx=px(22), pady=(px(10), px(14)))
        binn = tk.Frame(bar, bg=CARD)
        binn.pack(fill="x", padx=px(12), pady=px(8))
        check = tk.Checkbutton(
            binn, text="写入前备份现有文件", variable=self.backup_var, command=self._on_backup_toggle,
            font=font(9), bg=CARD, activebackground=CARD, fg=TEXT, selectcolor=CARD,
            highlightthickness=0, bd=0, cursor="hand2",
        )
        check.pack(side="left")
        right_actions = tk.Frame(binn, bg=CARD)
        right_actions.pack(side="right")
        self.apply_note_label = label(right_actions, "尚未生成计划", 8, FAINT, bg=CARD)
        self.apply_note_label.pack(side="left", padx=(0, px(10)))
        self.apply_btn = primary_button(right_actions, "应用配置", self.apply_plan_async, state="disabled")
        self.apply_btn.pack(side="right")

        self._preview_cache_key = None
        self._preview_cache_sig = None
        self.render_review()

    def _toggle_button(self, parent, text, command):
        return tk.Button(
            parent, text=text, command=command, font=mono(8, True), bg=CARD, fg=MUTED,
            activebackground=ACCENT_SOFT, activeforeground=ACCENT_DARK, relief="flat", bd=0,
            highlightthickness=1, highlightbackground=BORDER, highlightcolor=ACCENT,
            padx=px(8), pady=px(3), cursor="hand2",
        )

    # ------------------------------------------------------------------ summary
    def _update_summary_tiles(self, summary):
        for tile, _lbl in self.summary_tiles.values():
            tile.pack_forget()
        if not summary:
            self.summary_placeholder.pack(side="left")
            return
        self.summary_placeholder.pack_forget()
        values = {
            "total": summary.get("total", 0),
            "new": summary.get("new", 0),
            "update": summary.get("update", 0),
            "unchanged": summary.get("unchanged", 0),
            "errors": summary.get("errors", 0),
        }
        for key in ("total", "new", "update", "unchanged", "errors"):
            if key == "errors" and not values["errors"]:
                continue
            tile, value_label = self.summary_tiles[key]
            value_label.configure(text=str(values.get(key, 0)))
            tile.pack(side="left", padx=(0, px(5)))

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
        if self.applied_results:
            results = self.applied_results.get("results") or []
            applied = [r for r in results if r.get("applied")]
            failed = [
                r for r in results if r.get("error") or (not r.get("applied") and r.get("reason") != "内容未变化")
            ]
            backups = [r for r in applied if r.get("backup")]
            parts = [f"已写入 {len(applied)} 个文件"]
            if failed:
                parts.append(f"{len(failed)} 个失败")
            lines = [" · ".join(parts)]
            if backups:
                names = [
                    str((r.get("backup") or {}).get("displayPath") or (r.get("backup") or {}).get("originalPath") or "")
                    for r in backups[:3]
                ]
                lines.append("备份：" + "、".join(n for n in names if n) + (" 等" if len(backups) > 3 else ""))
            elif not self.backup_var.get():
                lines.append("未开启备份，或没有已存在的文件。")
            if failed:
                lines.append("失败：" + "；".join(str(r.get("error") or "未知错误") for r in failed[:3]))
            lines.append("多数智能体会在下次启动或 /reload 后读取新配置。")
            self.apply_banner_label.configure(text="\n".join(lines))
            if not self.apply_banner.winfo_ismapped():
                self.apply_banner.grid(row=1, column=0, sticky="ew", padx=px(22), pady=(0, px(8)))
        else:
            self.apply_banner.grid_remove()

        if not self.plan:
            self._update_summary_tiles(None)
            for iid in self.files_tree.get_children():
                self.files_tree.delete(iid)
            self.file_list_sub_label.configure(text="等待生成…")
            self.plan_warnings_label.configure(text="")
            self.preview_path_label.configure(text="—")
            self._preview_cache_key = None
            self._set_code_text([("生成预览后显示…", "muted")])
            self.preview_warning_label.pack_forget()
            self.preview_notes_label.configure(text="")
            self.apply_btn.configure(state="disabled", text="应用配置")
            self.apply_note_label.configure(text="尚未生成计划")
            self._update_view_toggle()
            return

        plan = self.plan
        self._update_summary_tiles(plan.get("summary") or {})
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
                        f"{f.get('targetName', '')} · {basename(f.get('path', ''))}",
                        f.get("displayPath") or f.get("path") or "",
                    ),
                    tags=(status if status in ("new", "update", "unchanged") else "error",),
                )
        self.file_list_sub_label.configure(text=f"{len(files)} 个文件 · 预览中的密钥已打码")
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
            self.apply_note_label.configure(text="本次计划已写入；重新生成可再次应用。")
        else:
            self.apply_btn.configure(state="normal" if pending > 0 else "disabled", text=f"应用 {pending} 个文件")
            self._update_apply_note()

    def _update_view_toggle(self):
        for btn, mode in ((self.view_diff_btn, "diff"), (self.view_full_btn, "full")):
            active = self.view_mode == mode
            btn.configure(
                bg=ACCENT_SOFT if active else CARD,
                fg=ACCENT_DARK if active else MUTED,
                highlightbackground=ACCENT if active else BORDER,
            )

    def _update_apply_note(self):
        if not self.plan or self.plan_applied:
            return
        pending = sum(1 for f in (self.plan.get("files") or []) if f.get("status") != "unchanged")
        suffix = "，并备份现有文件" if self.backup_var.get() else "，不备份"
        self.apply_note_label.configure(text=f"将写入 {pending} 个文件{suffix}")

    def _on_backup_toggle(self):
        self._update_apply_note()

    def render_preview(self, file):
        if not file:
            self.preview_path_label.configure(text="—")
            self.preview_warning_label.pack_forget()
            self._set_code_text([("选择一个文件查看内容…", "muted")])
            self.preview_notes_label.configure(text="")
            self._update_view_toggle()
            self._preview_cache_key = None
            return
        self.preview_path_label.configure(text=file.get("displayPath") or "—")
        warnings = []
        for item in file.get("warnings") or []:
            text = str(item)
            if text not in warnings:
                warnings.append(text)
        if warnings:
            self.preview_warning_label.configure(text="\n".join("⚠ " + w for w in warnings[:4]))
            if not self.preview_warning_label.winfo_ismapped():
                self.preview_warning_label.pack(fill="x", padx=px(12), pady=(0, px(8)), before=self.code_wrap)
        else:
            self.preview_warning_label.pack_forget()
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
        notes = ["✓ " + str(note) for note in (file.get("notes") or [])]
        size_kb = float(file.get("size") or 0) / 1024.0
        notes.append(f"大小 {size_kb:.1f} KB · 格式 {file.get('format', 'text')}")
        self.preview_notes_label.configure(text="\n".join(notes))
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

    def _set_view_mode(self, mode):
        if self.view_mode == mode:
            return
        self.view_mode = mode
        self.render_preview(self.active_file())

    def _regenerate_plan(self):
        if self.selected_total() == 0:
            self.flash_status("先在模型工作区选择至少一个模型。", True)
            return
        self.create_plan_async(None)

    # ------------------------------------------------------------------ plan / apply
    def create_plan_async(self, button=None):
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
