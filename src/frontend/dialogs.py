"""Native Tk dialogs: internal config, import scan, backups, secret reveal, shortcuts."""
from __future__ import annotations

import json
import tkinter as tk
from tkinter import messagebox, ttk

from theme import (
    ACCENT,
    ACCENT_DARK,
    ACCENT_SOFT,
    BG,
    BLUE,
    BLUE_SOFT,
    BORDER,
    CARD,
    CODE_BG,
    CODE_TEXT,
    DANGER,
    DANGER_SOFT,
    FAINT,
    MUTED,
    PURPLE,
    PURPLE_SOFT,
    TEXT,
    WARNING,
    WARNING_SOFT,
    badge,
    card,
    combo,
    configure_styles,
    danger_button,
    font,
    label,
    link_button,
    mono,
    mono_label,
    primary_button,
    px,
    ScrollableFrame,
    secondary_button,
    separator,
    small_button,
    entry,
)
from util import basename, copy_to_clipboard, format_size, format_time, format_tokens


class BaseDialog:
    def __init__(self, app, title: str, width: int, height: int, resizable=True):
        self.app = app
        self.top = tk.Toplevel(app.root)
        self.top.title(title)
        self.top.configure(bg=BG)
        self.top.transient(app.root)
        self.top.protocol("WM_DELETE_WINDOW", self.close)
        self.top.bind("<Escape>", lambda _e: self.close())
        width = px(width)
        height = px(height)
        width = min(width, max(px(420), root_w - px(80))) if (root_w := app.root.winfo_width()) > 1 else width
        height = min(height, max(px(320), root_h - px(80))) if (root_h := app.root.winfo_height()) > 1 else height
        self.anchor_x = app.root.winfo_rootx()
        self.anchor_y = app.root.winfo_rooty()
        self.anchor_w = app.root.winfo_width()
        self.anchor_h = app.root.winfo_height()
        x = self.anchor_x + max(0, (self.anchor_w - width) // 2)
        y = self.anchor_y + max(0, (self.anchor_h - height) // 2)
        self.top.geometry(f"{width}x{height}+{x}+{y}")
        if resizable:
            self.top.minsize(min(width, px(620)), min(height, px(420)))
        else:
            self.top.resizable(False, False)
        self.top.grid_rowconfigure(0, weight=1)
        self.top.grid_columnconfigure(0, weight=1)
        self.closed = False

    def show(self):
        try:
            self.top.grab_set()
            self.top.focus_set()
        except tk.TclError:
            pass

    def close(self):
        if self.closed:
            return
        self.closed = True
        try:
            self.top.grab_release()
        except tk.TclError:
            pass
        self.top.destroy()


class ConfigDialog(BaseDialog):
    def __init__(self, app):
        super().__init__(app, "内部配置 · modelport.json", 980, 720)
        self.loading = label(self.top, "正在读取内部配置…", 10, MUTED, bg=BG)
        self.loading.place(relx=0.5, rely=0.5, anchor="center")
        app.run_async(lambda: app.api.get("/api/config"), self._build, self._load_failed)

    def _load_failed(self, exc):
        if self.closed:
            return
        self.close()
        self.app.show_error("无法读取内部配置", str(exc))

    def _build(self, loaded):
        if self.closed:
            return
        if self.loading.winfo_exists():
            self.loading.destroy()
        root = tk.Frame(self.top, bg=BG)
        root.pack(fill="both", expand=True, padx=18, pady=16)
        root.grid_rowconfigure(3, weight=1)
        root.grid_columnconfigure(0, weight=1)

        label(root, "内部配置", 14, TEXT, True).grid(row=0, column=0, sticky="w")
        config_subtitle = label(
            root,
            "人类可读的单一事实来源；导出时再转换成 OpenCode / MiMo Code / Pi / Oh My Pi / ZCode / DeepSeek Harness 的格式。",
            9,
            MUTED,
            wraplength=px(560),
        )
        config_subtitle.grid(row=1, column=0, sticky="w", pady=(px(2), px(8)))
        root.bind(
            "<Configure>",
            lambda e: config_subtitle.configure(wraplength=max(px(160), e.width)),
        )

        meta = card(root, padx=12, pady=9)
        meta.grid(row=2, column=0, sticky="ew", pady=(0, 10))
        for idx, (name, path) in enumerate(
            [("配置文件", loaded.get("path", "")), ("Schema", loaded.get("schemaPath", ""))]
        ):
            row = tk.Frame(meta, bg=CARD)
            row.pack(fill="x", pady=2)
            label(row, name, 8, FAINT, bg=CARD, width=9).pack(side="left")
            mono_label(row, path, 8, TEXT, bg=CARD).pack(side="left", fill="x", expand=True)

        body = tk.Frame(root, bg=BG)
        body.grid(row=3, column=0, sticky="nsew")
        body.grid_rowconfigure(1, weight=1)
        body.grid_columnconfigure(0, weight=1)

        warn = tk.Frame(body, bg=WARNING_SOFT, padx=10, pady=8)
        warn.grid(row=0, column=0, sticky="ew", pady=(0, 10))
        label(
            warn,
            "⚠ 这里不保存 API Key。密钥在本机凭据库中，或由 apiKeyEnv 指向的环境变量提供；"
            "自定义请求头会原样保存，请不要把密钥放进 header。修改后先点“保存”或“重新加载”，再导出。",
            9,
            WARNING,
            bg=WARNING_SOFT,
            wraplength=900,
        ).pack(anchor="w")

        editor_wrap = tk.Frame(body, bg=BORDER, padx=1, pady=1)
        editor_wrap.grid(row=1, column=0, sticky="nsew")
        editor_wrap.grid_rowconfigure(0, weight=1)
        editor_wrap.grid_columnconfigure(0, weight=1)
        self.editor = tk.Text(
            editor_wrap,
            bg=CODE_BG,
            fg=CODE_TEXT,
            insertbackground=CODE_TEXT,
            font=mono(10),
            relief="flat",
            bd=0,
            wrap="none",
            undo=True,
        )
        self.editor.grid(row=0, column=0, sticky="nsew")
        vbar = ttk.Scrollbar(editor_wrap, orient="vertical", command=self.editor.yview)
        hbar = ttk.Scrollbar(editor_wrap, orient="horizontal", command=self.editor.xview)
        self.editor.configure(yscrollcommand=vbar.set, xscrollcommand=hbar.set)
        vbar.grid(row=0, column=1, sticky="ns")
        hbar.grid(row=1, column=0, sticky="ew")
        text = loaded.get("text") or (
            '{\n  "$schema": "./modelport.schema.json",\n  "version": 2,\n  "providers": [],\n'
            '  "limits": { "maxOutput": 0, "maxContext": 0, "contextMode": "input", "contextIncludesOutput": true },\n'
            '  "selection": {},\n  "agents": {}\n}\n'
        )
        self.editor.insert("1.0", text)

        self.error_label = label(body, "", 9, DANGER, bg=BG, wraplength=900)

        if loaded.get("error"):
            self.error_label.configure(text="现有配置无法解析：" + str(loaded.get("error")))
            self.error_label.grid(row=3, column=0, sticky="ew", pady=(6, 0))

        footer = tk.Frame(root, bg=BG)
        footer.grid(row=4, column=0, sticky="ew", pady=(12, 0))
        self.save_btn = primary_button(footer, "保存", self._save)
        self.save_btn.pack(side="right", padx=(6, 0))
        self.reload_btn = secondary_button(footer, "重新加载磁盘文件", self._reload)
        self.reload_btn.pack(side="right", padx=(6, 0))
        secondary_button(footer, "复制路径", lambda: self._copy_path(loaded)).pack(side="right", padx=(6, 0))
        secondary_button(footer, "关闭", self.close).pack(side="right")
        label(footer, "保存后自动重建界面。", 8, FAINT).pack(side="left")

    def _copy_path(self, loaded):
        copy_to_clipboard(self.top, loaded.get("path", ""))
        self.app.flash_status("配置路径已复制")

    def _set_busy(self, busy, text=""):
        state = "disabled" if busy else "normal"
        self.save_btn.configure(state=state, text=text or ("保存中…" if busy else "保存"))
        self.reload_btn.configure(state=state)

    def _save(self):
        if self.closed:
            return
        text = self.editor.get("1.0", "end-1c")
        self._set_busy(True, "保存中…")
        self.error_label.configure(text="")
        self.app.run_async(
            lambda: self.app.api.put("/api/config", {"text": text}),
            self._saved,
            self._action_failed,
        )

    def _reload(self):
        if self.closed:
            return
        self._set_busy(True, "保存中…")
        self.reload_btn.configure(text="读取中…")
        self.app.run_async(
            lambda: self.app.api.post("/api/config/reload"),
            self._reloaded,
            self._action_failed,
        )

    def _saved(self, result):
        if self.closed:
            return
        self.close()
        self.app.after_config_changed("内部配置已保存，后续导出会使用新配置")

    def _reloaded(self, result):
        if self.closed:
            return
        self.close()
        self.app.after_config_changed("已从磁盘重新加载内部配置")

    def _action_failed(self, exc):
        if self.closed:
            return
        self._set_busy(False)
        if self.reload_btn.winfo_exists():
            self.reload_btn.configure(text="重新加载磁盘文件")
        self.error_label.configure(text=str(exc))


class ImportDialog(BaseDialog):
    def __init__(self, app):
        super().__init__(app, "导入现有配置", 920, 680)
        self.candidates = []
        self.vars = {}
        root = tk.Frame(self.top, bg=BG)
        root.pack(fill="both", expand=True, padx=18, pady=16)
        root.grid_rowconfigure(2, weight=1)
        root.grid_columnconfigure(0, weight=1)

        label(root, "导入现有配置", 14, TEXT, True).grid(row=0, column=0, sticky="w")
        label(
            root,
            "从本机已有的 OpenCode / MiMo Code / Pi / Oh My Pi / ZCode 配置中读取提供商与模型，不会修改原文件。",
            9,
            MUTED,
        ).grid(row=1, column=0, sticky="w", pady=(2, 10))

        self.scroll = ScrollableFrame(root, bg=BG)
        self.scroll.grid(row=2, column=0, sticky="nsew")
        self.body = self.scroll.inner

        footer = tk.Frame(root, bg=BG)
        footer.grid(row=3, column=0, sticky="ew", pady=(12, 0))
        self.import_btn = primary_button(footer, "导入选中", self._import, state="disabled")
        self.import_btn.pack(side="right", padx=(6, 0))
        self.rescan_btn = secondary_button(footer, "重新扫描", self._scan)
        self.rescan_btn.pack(side="right", padx=(6, 0))
        secondary_button(footer, "关闭", self.close).pack(side="right")
        self.hint = label(footer, "", 8, FAINT)
        self.hint.pack(side="left")
        self._scan()
        self.show()

    def _scan(self):
        if self.closed:
            return
        for widget in self.body.winfo_children():
            widget.destroy()
        label(self.body, "正在扫描本机配置…", 10, MUTED).pack(anchor="w", padx=8, pady=14)
        self.candidates = []
        self.vars = {}
        self.import_btn.configure(state="disabled", text="导入选中")
        self.hint.configure(text="")
        self.rescan_btn.configure(state="disabled")
        self.app.run_async(
            lambda: self.app.api.get("/api/import/scan"),
            self._render,
            self._failed,
        )

    def _failed(self, exc):
        if self.closed:
            return
        if self.rescan_btn.winfo_exists():
            self.rescan_btn.configure(state="normal")
        label(self.body, f"扫描失败：{exc}", 10, DANGER, bg=BG, wraplength=820).pack(anchor="w", padx=8, pady=14)

    def _render(self, data):
        if self.closed:
            return
        self.rescan_btn.configure(state="normal")
        for widget in self.body.winfo_children():
            widget.destroy()
        warnings = data.get("warnings") or []
        if warnings:
            box = tk.Frame(self.body, bg=WARNING_SOFT, padx=10, pady=8)
            box.pack(fill="x", padx=8, pady=(0, 8))
            label(box, "\n".join(str(w) for w in warnings), 9, WARNING, bg=WARNING_SOFT, wraplength=820).pack(anchor="w")
        self.candidates = data.get("candidates") or []
        if not self.candidates:
            label(self.body, "没有发现可导入的配置。", 10, MUTED).pack(anchor="w", padx=8, pady=18)
            return
        for idx, cand in enumerate(self.candidates):
            existing = bool(cand.get("existingId"))
            row_card = card(self.body, padx=12, pady=10)
            row_card.pack(fill="x", padx=8, pady=4)
            var = tk.BooleanVar(value=not existing)
            self.vars[idx] = var
            top = tk.Frame(row_card, bg=CARD)
            top.pack(fill="x")
            cb = tk.Checkbutton(
                top,
                variable=var,
                bg=CARD,
                activebackground=CARD,
                command=self._sync_import_button,
                state="disabled" if existing else "normal",
                cursor="arrow" if existing else "hand2",
            )
            cb.pack(side="left", padx=(0, 6))
            title = tk.Frame(top, bg=CARD)
            title.pack(side="left", fill="x", expand=True)
            label(title, str(cand.get("label") or cand.get("providerId") or "未命名"), 10, TEXT, True, bg=CARD).pack(
                side="left"
            )
            label(
                title,
                f"  {cand.get('baseUrl', '')}",
                8,
                FAINT,
                bg=CARD,
            ).pack(side="left", padx=(4, 0))
            tags = tk.Frame(row_card, bg=CARD)
            tags.pack(fill="x", padx=(28, 0), pady=(5, 0))
            for text, fg, bgc in [
                (str(cand.get("protocol", "")), BLUE, BLUE_SOFT),
                (f"{cand.get('modelCount', 0)} 个模型", MUTED, BG),
                (
                    "已保存密钥" if cand.get("hasKey") else "无 Key",
                    ACCENT_DARK if cand.get("hasKey") else WARNING,
                    ACCENT_SOFT if cand.get("hasKey") else WARNING_SOFT,
                ),
                ("已存在" if existing else f"来自 {cand.get('source', '')}", PURPLE if existing else MUTED, PURPLE_SOFT if existing else BG),
                ("跳过" if existing else "可导入", WARNING if existing else ACCENT_DARK, WARNING_SOFT if existing else ACCENT_SOFT),
            ]:
                badge(tags, text, bgc, fg, size=8, padx=6, pady=1).pack(side="left", padx=(0, 4))
            mono_label(row_card, str(cand.get("sourcePath", "")), 8, FAINT, bg=CARD).pack(
                anchor="w", padx=(28, 0), pady=(4, 0)
            )
        self._sync_import_button()

    def _sync_import_button(self):
        ids = [
            str(self.candidates[idx].get("id"))
            for idx, var in self.vars.items()
            if var.get()
        ]
        if ids:
            self.import_btn.configure(state="normal", text=f"导入 {len(ids)} 个提供商")
        else:
            self.import_btn.configure(state="disabled", text="导入选中")
        self.hint.configure(text=f"发现 {len(self.candidates)} 个候选提供商")

    def _import(self):
        if self.closed:
            return
        ids = [
            str(self.candidates[idx].get("id"))
            for idx, var in self.vars.items()
            if var.get()
        ]
        if not ids:
            return
        self.import_btn.configure(state="disabled", text="导入中…")
        self.rescan_btn.configure(state="disabled")
        self.app.run_async(
            lambda: self.app.api.post("/api/import", {"ids": ids}),
            self._imported,
            self._import_failed,
        )

    def _imported(self, result):
        if self.closed:
            return
        self.close()
        self.app.after_import(result)

    def _import_failed(self, exc):
        if self.closed:
            return
        self.import_btn.configure(state="normal")
        self.rescan_btn.configure(state="normal")
        self._sync_import_button()
        self.app.show_error("导入失败", str(exc), parent=self.top)


class BackupsDialog(BaseDialog):
    def __init__(self, app):
        super().__init__(app, "配置备份", 900, 640)
        self.backups = []
        root = tk.Frame(self.top, bg=BG)
        root.pack(fill="both", expand=True, padx=18, pady=16)
        root.grid_rowconfigure(2, weight=1)
        root.grid_columnconfigure(0, weight=1)

        label(root, "配置备份", 14, TEXT, True).grid(row=0, column=0, sticky="w")
        label(
            root,
            "每次写入前自动备份；恢复会先把当前文件再备份一次。",
            9,
            MUTED,
        ).grid(row=1, column=0, sticky="w", pady=(2, 10))

        self.scroll = ScrollableFrame(root, bg=BG)
        self.scroll.grid(row=2, column=0, sticky="nsew")
        self.body = self.scroll.inner

        self.footer = tk.Frame(root, bg=BG)
        self.footer.grid(row=3, column=0, sticky="ew", pady=(12, 0))
        secondary_button(self.footer, "关闭", self.close).pack(side="right")
        self.clear_btn = danger_button(self.footer, "清空全部备份", self._clear)
        self.clear_btn.pack(side="left")

        self.show()
        self._load()

    def _load(self):
        if self.closed:
            return
        for widget in self.body.winfo_children():
            widget.destroy()
        label(self.body, "正在读取备份…", 10, MUTED).pack(anchor="w", padx=8, pady=14)
        self.clear_btn.configure(state="disabled")
        self.app.run_async(lambda: self.app.api.get("/api/backups"), self._render, self._failed)

    def _failed(self, exc):
        if self.closed:
            return
        for widget in self.body.winfo_children():
            widget.destroy()
        label(self.body, f"读取失败：{exc}", 10, DANGER, wraplength=800).pack(anchor="w", padx=8, pady=14)

    def _render(self, data):
        if self.closed:
            return
        for widget in self.body.winfo_children():
            widget.destroy()
        self.backups = data.get("backups") or []
        if not self.backups:
            label(self.body, "还没有备份。", 10, MUTED).pack(anchor="w", padx=8, pady=18)
            self.clear_btn.configure(state="disabled")
            return
        self.clear_btn.configure(state="normal")
        for backup in self.backups:
            row = card(self.body, padx=12, pady=10)
            row.pack(fill="x", padx=8, pady=4)
            top = tk.Frame(row, bg=CARD)
            top.pack(fill="x")
            badge(top, str(backup.get("targetName") or backup.get("targetId") or ""), BLUE_SOFT, BLUE, size=8).pack(
                side="left", padx=(0, 8)
            )
            label(top, str(backup.get("displayPath") or backup.get("originalPath") or ""), 10, TEXT, True, bg=CARD).pack(
                side="left", fill="x", expand=True
            )
            btn = secondary_button(
                top,
                "恢复",
                lambda b=backup: self._restore(b),
            )
            btn.pack(side="right")
            mono_label(row, str(backup.get("backupPath") or ""), 8, FAINT, bg=CARD).pack(
                anchor="w", padx=(0, 0), pady=(4, 0)
            )
            meta = tk.Frame(row, bg=CARD)
            meta.pack(fill="x", pady=(4, 0))
            label(meta, f"{format_time(backup.get('createdAt'))} · {format_size(backup.get('size'))}", 8, MUTED, bg=CARD).pack(
                side="left"
            )

    def _restore(self, backup):
        path = backup.get("displayPath") or backup.get("originalPath") or "配置文件"
        ok = messagebox.askyesno(
            "恢复备份？",
            f"将把 {path} 覆盖为 {format_time(backup.get('createdAt'))} 的备份内容。\n当前文件会先再次备份。",
            parent=self.top,
        )
        if not ok:
            return
        self.app.run_async(
            lambda: self.app.api.post(f"/api/backups/{backup.get('id')}/restore"),
            lambda result: self._restored(backup),
            lambda exc: self.app.show_error("恢复失败", str(exc), parent=self.top),
        )

    def _restored(self, backup):
        if self.closed:
            return
        self.close()
        self.app.after_backup_restored(backup)

    def _clear(self):
        if not self.backups:
            return
        total = sum(int(b.get("size") or 0) for b in self.backups)
        ok = messagebox.askyesno(
            "清空全部备份？",
            f"将永久删除 {len(self.backups)} 个备份文件（约 {format_size(total)}）。\n"
            "现有配置文件不受影响，但之后无法再恢复到历史版本。",
            parent=self.top,
            icon="warning",
        )
        if not ok:
            return
        self.clear_btn.configure(state="disabled", text="清空中…")
        self.app.run_async(
            lambda: self.app.api.delete("/api/backups", {}),
            self._cleared,
            self._clear_failed,
        )

    def _cleared(self, result):
        if self.closed:
            return
        self.close()
        self.app.after_backups_cleared(result)

    def _clear_failed(self, exc):
        if self.closed:
            return
        self.clear_btn.configure(state="normal", text="清空全部备份")
        self.app.show_error("清空失败", str(exc), parent=self.top)


class RevealDialog(BaseDialog):
    def __init__(self, app, title: str, subtitle: str, content: str):
        super().__init__(app, title, 900, 640)
        root = tk.Frame(self.top, bg=BG)
        root.pack(fill="both", expand=True, padx=18, pady=16)
        root.grid_rowconfigure(3, weight=1)
        root.grid_columnconfigure(0, weight=1)
        label(root, title, 14, TEXT, True).grid(row=0, column=0, sticky="w")
        label(root, subtitle, 9, MUTED).grid(row=1, column=0, sticky="w", pady=(2, 10))
        warn = label(
            root,
            "⚠ 以下内容包含真实密钥，请勿粘贴到公开位置。",
            9,
            WARNING,
            bg=WARNING_SOFT,
            padx=10,
            pady=7,
            wraplength=820,
        )
        warn.grid(row=2, column=0, sticky="ew", pady=(0, 10))
        wrap = tk.Frame(root, bg=BORDER, padx=1, pady=1)
        wrap.grid(row=3, column=0, sticky="nsew")
        wrap.grid_rowconfigure(0, weight=1)
        wrap.grid_columnconfigure(0, weight=1)
        text = tk.Text(
            wrap,
            bg=CODE_BG,
            fg=CODE_TEXT,
            font=mono(10),
            relief="flat",
            wrap="none",
            bd=0,
        )
        text.grid(row=0, column=0, sticky="nsew")
        vbar = ttk.Scrollbar(wrap, orient="vertical", command=text.yview)
        hbar = ttk.Scrollbar(wrap, orient="horizontal", command=text.xview)
        text.configure(yscrollcommand=vbar.set, xscrollcommand=hbar.set)
        vbar.grid(row=0, column=1, sticky="ns")
        hbar.grid(row=1, column=0, sticky="ew")
        text.insert("1.0", content)
        text.configure(state="disabled")

        footer = tk.Frame(root, bg=BG)
        footer.grid(row=4, column=0, sticky="ew", pady=(12, 0))
        primary_button(footer, "关闭", self.close).pack(side="right")
        secondary_button(
            footer,
            "复制完整内容",
            lambda: self._copy(content),
        ).pack(side="right", padx=(0, 6))

    def _copy(self, content):
        copy_to_clipboard(self.top, content)
        self.app.flash_status("已复制完整内容")


class ShortcutsDialog(BaseDialog):
    def __init__(self, app, app_info: dict):
        super().__init__(app, "快捷键与关于", 560, 520)
        root = tk.Frame(self.top, bg=BG)
        root.pack(fill="both", expand=True, padx=px(20), pady=px(18))
        root.grid_rowconfigure(0, weight=1)
        root.grid_columnconfigure(0, weight=1)
        scroll = ScrollableFrame(root, bg=BG)
        scroll.grid(row=0, column=0, sticky="nsew")
        body = scroll.inner
        label(body, "快捷键", 14, TEXT, True).pack(anchor="w")
        rows = [
            ("Ctrl + K", "打开命令面板（跳转 / 搜索）"),
            ("Ctrl + 1", "返回模型工作区"),
            ("Ctrl + 2", "打开「预览与应用」工作区"),
            ("Ctrl + N", "添加提供商"),
            ("Ctrl + I", "导入现有配置"),
            ("F5", "刷新状态并重新发现当前提供商"),
            ("Ctrl + Enter", "在预览工作区应用配置"),
            ("Esc", "关闭当前对话框"),
        ]
        table = card(body, padx=14, pady=10)
        table.pack(fill="x", pady=(px(10), px(14)))
        for key, desc in rows:
            row = tk.Frame(table, bg=CARD)
            row.pack(fill="x", pady=px(3))
            mono_label(row, key, 9, ACCENT_DARK, True, bg=CARD, width=22).pack(side="left")
            label(row, desc, 9, MUTED, bg=CARD).pack(side="left")

        label(body, "关于 ModelPort", 12, TEXT, True).pack(anchor="w")
        info = (
            f"版本 v{app_info.get('version', '')}\n"
            f"本地服务：{app_info.get('home', '')}\n"
            f"数据目录：{app_info.get('dataDir', '')}\n"
            f"运行环境：Node {app_info.get('runtime', '')}"
        )
        about = card(body, padx=14, pady=10)
        about.pack(fill="x", pady=(px(8), px(12)))
        label(about, info, 9, MUTED, bg=CARD, wraplength=px(440)).pack(anchor="w")
        label(
            body,
            "所有请求都从本机直接发往你填写的模型服务，不经过任何第三方服务器。",
            9,
            FAINT,
            wraplength=px(440),
        ).pack(anchor="w")
        footer = tk.Frame(root, bg=BG)
        footer.grid(row=1, column=0, sticky="ew", pady=(px(10), 0))
        primary_button(footer, "关闭", self.close).pack(side="right")

class ProviderDialog(BaseDialog):
    """Modal provider editor used by the desktop workbench."""

    PROTOCOLS = ["openai-chat", "openai-responses", "anthropic"]

    def __init__(self, app, connection=None):
        self.editing = connection is not None
        self.editing_id = connection.get("id") if connection else None
        super().__init__(app, "编辑提供商" if self.editing else "添加提供商", 640, 640)
        self.name_var = tk.StringVar(value=(connection or {}).get("label") or "")
        self.protocol_var = tk.StringVar()
        self.url_var = tk.StringVar(value=(connection or {}).get("baseUrl") or "")
        self.key_var = tk.StringVar()
        self.key_env_var = tk.StringVar(value=(connection or {}).get("keyEnv") or "")
        self.discover_var = tk.StringVar(value=(connection or {}).get("discoverPath") or "")
        self.show_key_var = tk.BooleanVar(value=False)
        self._advanced_visible = False
        self._busy = False

        root = tk.Frame(self.top, bg=BG)
        root.pack(fill="both", expand=True, padx=px(20), pady=px(16))
        root.grid_rowconfigure(2, weight=1)
        root.grid_columnconfigure(0, weight=1)
        label(root, "编辑提供商" if self.editing else "添加提供商", 14, TEXT, True).grid(row=0, column=0, sticky="w")
        label(
            root,
            "修改连接信息；更改协议或地址后会清空已发现的模型。" if self.editing
            else "填写地址和密钥后，可立即测试并获取模型。密钥仅保存在本机。",
            9, MUTED, wraplength=px(520),
        ).grid(row=1, column=0, sticky="w", pady=(px(3), px(10)))

        self.form_scroll = ScrollableFrame(root, bg=BG)
        self.form_scroll.grid(row=2, column=0, sticky="nsew")
        form = card(self.form_scroll.inner, padx=14, pady=12)
        form.pack(fill="x", pady=(0, px(4)), padx=px(2))
        inner = tk.Frame(form, bg=CARD)
        inner.pack(fill="x")

        row = tk.Frame(inner, bg=CARD)
        row.pack(fill="x", pady=(0, px(8)))
        row.grid_columnconfigure(0, weight=1, uniform="pf")
        row.grid_columnconfigure(1, weight=1, uniform="pf")

        col = tk.Frame(row, bg=CARD)
        col.grid(row=0, column=0, sticky="ew", padx=(0, px(8)))
        label(col, "名称", 8, MUTED, True, bg=CARD).pack(anchor="w")
        self.name_entry = entry(col, self.name_var, width=22)
        self.name_entry.pack(fill="x", pady=(px(3), 0))

        col = tk.Frame(row, bg=CARD)
        col.grid(row=0, column=1, sticky="ew", padx=(px(8), 0))
        label(col, "协议", 8, MUTED, True, bg=CARD).pack(anchor="w")
        self.protocol_combo = combo(col, self.protocol_var, [], width=24)
        self.protocol_combo.pack(fill="x", pady=(px(3), 0))
        self.protocol_combo.bind("<<ComboboxSelected>>", self._on_protocol_changed)
        self.protocol_hint = label(col, "", 8, FAINT, bg=CARD, wraplength=px(240))
        self.protocol_hint.pack(anchor="w", pady=(px(2), 0))

        label(inner, "Base URL", 8, MUTED, True, bg=CARD).pack(anchor="w")
        self.url_entry = entry(inner, self.url_var, width=48)
        self.url_entry.pack(fill="x", pady=(px(3), px(2)))
        self.url_hint = label(inner, "", 8, FAINT, bg=CARD, wraplength=px(520))
        self.url_hint.pack(anchor="w", pady=(0, px(8)))

        key_head = tk.Frame(inner, bg=CARD)
        key_head.pack(fill="x")
        self.key_label = label(key_head, "API Key", 8, MUTED, True, bg=CARD)
        self.key_label.pack(side="left")
        self.show_key_check = tk.Checkbutton(
            key_head, text="显示密钥", variable=self.show_key_var, command=self._apply_key_visibility,
            font=font(8), bg=CARD, activebackground=CARD, fg=FAINT, selectcolor=CARD,
            highlightthickness=0, bd=0, cursor="hand2",
        )
        self.show_key_check.pack(side="right")
        self.key_entry = entry(inner, self.key_var, width=48, show="•")
        self.key_entry.pack(fill="x", pady=(px(3), px(2)))
        self.key_hint = label(inner, "", 8, FAINT, bg=CARD, wraplength=px(520))
        self.key_hint.pack(anchor="w", pady=(0, px(6)))

        self.advanced_toggle = tk.Checkbutton(
            inner, text="高级设置：密钥环境变量、自定义请求头、模型发现路径",
            command=self._toggle_advanced, font=font(8), bg=CARD, activebackground=CARD,
            fg=MUTED, selectcolor=CARD, highlightthickness=0, bd=0, cursor="hand2",
        )
        self.advanced_toggle.pack(anchor="w", pady=(0, px(4)))

        self.advanced_frame = tk.Frame(inner, bg=CARD)
        label(self.advanced_frame, "密钥环境变量名（可选）", 8, MUTED, True, bg=CARD).pack(anchor="w")
        entry(self.advanced_frame, self.key_env_var, width=48).pack(fill="x", pady=(px(2), px(6)))
        label(self.advanced_frame, "自定义请求头（JSON 对象，可选）", 8, MUTED, True, bg=CARD).pack(anchor="w")
        self.headers_text = tk.Text(
            self.advanced_frame, height=2, font=mono(9), bg="#FFFFFF", fg=TEXT,
            relief="solid", bd=1, highlightthickness=0, wrap="none",
        )
        self.headers_text.pack(fill="x", pady=(px(2), px(6)))
        label(self.advanced_frame, "模型发现路径（可选）", 8, MUTED, True, bg=CARD).pack(anchor="w")
        entry(self.advanced_frame, self.discover_var, width=48).pack(fill="x", pady=(px(2), px(2)))
        label(self.advanced_frame, "例如 /v1/models，留空按协议自动拼接。", 8, FAINT, bg=CARD).pack(anchor="w")

        self.error_label = tk.Label(
            inner, text="", font=font(9), bg=CARD, fg=DANGER, anchor="w", justify="left", wraplength=px(500),
        )
        self.error_label.pack(fill="x", pady=(px(6), 0))

        footer = tk.Frame(root, bg=BG)
        footer.grid(row=3, column=0, sticky="ew", pady=(px(10), 0))
        self.cancel_btn = secondary_button(footer, "取消", self.close)
        self.cancel_btn.pack(side="right")
        self.save_only_btn = secondary_button(footer, "仅保存", lambda: self._save(False))
        self.save_only_btn.pack(side="right", padx=(0, px(6)))
        self.save_discover_btn = primary_button(footer, "测试并获取模型", lambda: self._save(True))
        self.save_discover_btn.pack(side="right", padx=(0, px(6)))
        label(footer, "密钥只保存在本机凭据库中", 8, FAINT).pack(side="left")

        conn = connection or {}
        self.protocol_id = conn.get("protocol") or "openai-chat"
        if conn:
            headers = conn.get("headers") or {}
            if headers:
                self.headers_text.insert("1.0", json.dumps(headers, ensure_ascii=False, indent=2))
            if conn.get("keyEnv") or conn.get("discoverPath") or headers:
                self._advanced_visible = True
                self.advanced_toggle.select()
                self.advanced_frame.pack(fill="x", pady=(px(2), px(4)), before=self.error_label)
        self._sync_chrome()
        self.top.bind("<Return>", lambda _e: self._save(True) if not self._busy else None)
        self.show()
        try:
            self.name_entry.focus_set()
        except tk.TclError:
            pass

    def _protocol_labels(self):
        labels = []
        for pid in self.PROTOCOLS:
            meta = self.app.protocol_meta(pid)
            labels.append(meta.get("label") or pid)
        return labels

    def _label_for(self, pid):
        return self.app.protocol_meta(pid).get("label") or pid

    def _on_protocol_changed(self, _event=None):
        labels = self._protocol_labels()
        chosen = self.protocol_var.get()
        for pid, text in zip(self.PROTOCOLS, labels):
            if text == chosen:
                self.protocol_id = pid
                break
        self._sync_chrome()

    def _sync_chrome(self):
        labels = self._protocol_labels()
        self.protocol_combo.configure(values=labels)
        self.protocol_var.set(self._label_for(self.protocol_id))
        meta = self.app.protocol_meta(self.protocol_id)
        self.protocol_hint.configure(text=str(meta.get("hint") or ""))
        self.url_hint.configure(
            text="填主机根路径或 /anthropic 前缀，不要以 /v1 结尾。"
            if self.protocol_id == "anthropic"
            else "包含版本路径，例如 https://api.openai.com/v1"
        )
        if self.editing:
            conn = self.app.connection_by_id(self.editing_id) or {}
            self.key_label.configure(text="API Key（留空保持不变）")
            if conn.get("hasKey"):
                hint = "已保存密钥，留空保持不变。"
            else:
                hint = "该提供商尚未保存密钥。"
        else:
            self.key_label.configure(text="API Key")
            hint = "留空则使用无鉴权端点；密钥仅保存在本机。"
        self.key_hint.configure(text=hint)

    def _apply_key_visibility(self):
        self.key_entry.configure(show="" if self.show_key_var.get() else "•")

    def _toggle_advanced(self):
        self._advanced_visible = not self._advanced_visible
        if self._advanced_visible:
            self.advanced_frame.pack(fill="x", pady=(px(2), px(4)), before=self.error_label)
        else:
            self.advanced_frame.pack_forget()

    def _set_busy(self, busy, text=""):
        self._busy = busy
        for btn in (self.save_discover_btn, self.save_only_btn, self.cancel_btn):
            try:
                btn.configure(state="disabled" if busy else "normal")
            except tk.TclError:
                pass
        if busy and text:
            self.save_discover_btn.configure(text=text)
        elif not busy:
            self.save_discover_btn.configure(text="测试并获取模型")

    def _collect(self):
        name = self.name_var.get().strip()
        if not name:
            raise ValueError("请填写提供商名称。")
        url = self.url_var.get().strip()
        if not url:
            raise ValueError("请填写 Base URL。")
        headers = {}
        header_text = self.headers_text.get("1.0", "end-1c").strip()
        if header_text:
            try:
                parsed = json.loads(header_text)
            except Exception:
                raise ValueError("自定义请求头不是合法 JSON。")
            if not isinstance(parsed, dict):
                raise ValueError("自定义请求头必须是 JSON 对象。")
            for key, value in parsed.items():
                if not isinstance(value, str):
                    raise ValueError(f"请求头 {key} 的值必须是字符串。")
            headers = parsed
        body = {
            "label": name,
            "protocol": self.protocol_id,
            "baseUrl": url,
            "keyEnv": self.key_env_var.get().strip(),
            "headers": headers,
            "discoverPath": self.discover_var.get().strip(),
        }
        api_key = self.key_var.get().strip()
        if api_key:
            body["apiKey"] = api_key
        return body

    def _save(self, discover):
        if self._busy or self.closed:
            return
        self.error_label.configure(text="")
        try:
            body = self._collect()
        except ValueError as exc:
            self.error_label.configure(text=str(exc))
            return
        editing = self.editing_id
        self._set_busy(True, "测试并获取模型中…" if discover else "保存中…")

        def work():
            if editing:
                return self.app.api.patch(f"/api/connections/{editing}", body)
            return self.app.api.post("/api/connections", body)

        def saved(result):
            conn = result.get("connection") or {}
            cid = conn.get("id")
            if not discover:
                self.close()
                self.app.after_provider_saved(conn, editing, None, None)
                return

            def discover_work():
                return self.app.api.post(f"/api/connections/{cid}/discover", {})

            def discover_ok(result2):
                if not self.closed:
                    self.close()
                self.app.after_provider_saved(conn, editing, result2, None)

            def discover_fail(exc):
                if not self.closed:
                    self.close()
                self.app.after_provider_saved(conn, editing, None, str(exc))

            self.app.run_async(discover_work, discover_ok, discover_fail)

        def failed(exc):
            if self.closed:
                return
            self._set_busy(False)
            self.error_label.configure(text=str(exc))

        self.app.run_async(work, saved, failed)

class ExportOptionsDialog(BaseDialog):
    """Export limits and per-target key mode / custom path settings."""

    def __init__(self, app):
        super().__init__(app, "导出限制与目标选项", 720, 660)
        from page_targets import CAP_OPTIONS, REASONING_OPTIONS

        self._cap_options = CAP_OPTIONS
        self._reasoning_options = REASONING_OPTIONS
        self._updating = False
        root = tk.Frame(self.top, bg=BG)
        root.pack(fill="both", expand=True, padx=px(18), pady=px(14))
        root.grid_rowconfigure(2, weight=1)
        root.grid_columnconfigure(0, weight=1)

        label(root, "导出限制与目标选项", 14, TEXT, True).grid(row=0, column=0, sticky="w")
        export_subtitle = label(
            root,
            "最大输出/上下文上限与能力导出只影响生成结果；目标密钥写法与自定义路径按助手分别保存。",
            9, MUTED, wraplength=px(560),
        )
        export_subtitle.grid(row=1, column=0, sticky="w", pady=(px(4), px(8)))
        root.bind(
            "<Configure>",
            lambda e: export_subtitle.configure(wraplength=max(px(160), e.width)),
        )

        scroll = ScrollableFrame(root, bg=BG)
        scroll.grid(row=2, column=0, sticky="nsew")
        body = scroll.inner

        # ---------------- export limits
        limits = card(body, padx=12, pady=10)
        limits.pack(fill="x", padx=px(4), pady=px(4))
        label(limits, "导出限制", 10, TEXT, True, bg=CARD).pack(anchor="w")
        limits_grid = tk.Frame(limits, bg=CARD)
        limits_grid.pack(fill="x", pady=(px(6), px(4)))
        limits_grid.grid_columnconfigure(2, weight=1)
        label(limits_grid, "最大上下文上限（0 = 不限制）", 8, MUTED, True, bg=CARD).grid(
            row=0, column=0, sticky="w", pady=(0, px(4))
        )
        self.max_context_var = tk.StringVar(value=self._limit_text(app.limits.get("maxContext")))
        self.max_context_entry = entry(limits_grid, self.max_context_var, width=12)
        self.max_context_entry.grid(row=0, column=1, sticky="w", padx=(px(8), px(6)), pady=(0, px(4)))
        self.max_context_entry.bind("<FocusOut>", self._commit_max_context)
        self.max_context_entry.bind("<Return>", self._commit_max_context)
        self.context_preview = label(limits_grid, "", 8, FAINT, bg=CARD)
        self.context_preview.grid(row=0, column=2, sticky="w", pady=(0, px(4)))

        label(limits_grid, "最大输出上限（0 = 不限制）", 8, MUTED, True, bg=CARD).grid(
            row=1, column=0, sticky="w"
        )
        self.max_output_var = tk.StringVar(value=self._limit_text(app.limits.get("maxOutput")))
        self.max_entry = entry(limits_grid, self.max_output_var, width=12)
        self.max_entry.grid(row=1, column=1, sticky="w", padx=(px(8), px(6)))
        self.max_entry.bind("<FocusOut>", self._commit_max_output)
        self.max_entry.bind("<Return>", self._commit_max_output)
        self.max_preview = label(limits_grid, "", 8, FAINT, bg=CARD)
        self.max_preview.grid(row=1, column=2, sticky="w")

        cap_row = tk.Frame(limits, bg=CARD)
        cap_row.pack(fill="x", pady=(px(2), 0))
        for idx, (text, options, initial, handler) in enumerate(
            [
                ("推理能力", self._reasoning_options, app.reasoning_mode, self._commit_reasoning),
                ("图片输入", self._cap_options, app.capability_modes.get("vision"), self._commit_vision),
                ("工具调用", self._cap_options, app.capability_modes.get("tools"), self._commit_tools),
            ]
        ):
            cap_row.grid_columnconfigure(idx, weight=1, uniform="opt-cols")
            col = tk.Frame(cap_row, bg=CARD)
            col.grid(row=0, column=idx, sticky="ew", padx=(0, px(10) if idx < 2 else 0))
            label(col, text, 8, MUTED, True, bg=CARD).pack(anchor="w")
            var = tk.StringVar(value=next((t for t, c in options if c == initial), options[0][0]))
            cb = combo(col, var, [t for t, _c in options], width=10)
            cb.pack(fill="x", pady=(px(3), 0))
            cb.bind("<<ComboboxSelected>>", lambda _e, v=var, o=options, h=handler: self._commit_mode(v, o, h))
            if text == "推理能力":
                self.reasoning_var = var
            elif text == "图片输入":
                self.vision_var = var
            else:
                self.tools_var = var
        label(
            limits,
            "0 = 不限制；能力调整只影响本次导出，不改动模型原始元数据与逐模型覆盖项。",
            8, FAINT, bg=CARD,
        ).pack(anchor="w", pady=(px(5), 0))
        self._refresh_context_preview()
        self._refresh_max_preview()

        # ---------------- per-target options
        for target in app.targets:
            tid = target.get("id")
            opts = app.options_for(tid)
            tcard = card(body, padx=12, pady=8)
            tcard.pack(fill="x", padx=px(4), pady=px(4))
            top = tk.Frame(tcard, bg=CARD)
            top.pack(fill="x")
            label(top, str(target.get("name") or tid), 10, TEXT, True, bg=CARD).pack(side="left")
            defaults = target.get("defaults") or {}
            path_text = str(target.get("displayPath") or target.get("path") or "未检测到默认路径")
            label(top, path_text, 8, FAINT, bg=CARD).pack(side="right")
            row = tk.Frame(tcard, bg=CARD)
            row.pack(fill="x", pady=(px(5), 0))
            row.grid_columnconfigure(1, weight=1)

            label(row, "密钥写法", 8, MUTED, True, bg=CARD).grid(row=0, column=0, sticky="w", padx=(0, px(6)))
            key_meta = target.get("keyModes") or ["literal", "env", "none"]
            labels = target.get("keyModeLabels") or {}
            current_mode = opts.get("keyMode") or defaults.get("keyMode") or key_meta[0]
            key_var = tk.StringVar(value=labels.get(current_mode, current_mode))
            key_combo = combo(row, key_var, [labels.get(m, m) for m in key_meta], width=13)
            key_combo.grid(row=0, column=1, sticky="w", padx=(0, px(10)))
            key_combo.bind(
                "<<ComboboxSelected>>",
                lambda _e, v=key_var, t=tid, meta=key_meta, lab=labels: self._commit_target_key(t, v, meta, lab),
            )
            label(row, "自定义路径", 8, MUTED, True, bg=CARD).grid(row=0, column=2, sticky="w", padx=(0, px(6)))
            path_var = tk.StringVar(value=str(opts.get("configPath") or ""))
            path_entry = entry(row, path_var, width=20)
            path_entry.grid(row=0, column=3, sticky="ew")
            path_entry.bind("<FocusOut>", lambda _e, t=tid, v=path_var: self._commit_target_path(t, v))
            path_entry.bind("<Return>", lambda _e, t=tid, v=path_var: self._commit_target_path(t, v))
            label(
                row, f"默认：{path_text}", 7, FAINT, bg=CARD,
            ).grid(row=1, column=1, columnspan=3, sticky="w", pady=(px(2), 0))
            # 保存引用防止变量被回收
            tcard._vars = (key_var, path_var, key_combo, path_entry)

        footer = tk.Frame(root, bg=BG)
        footer.grid(row=3, column=0, sticky="ew", pady=(px(10), 0))
        label(footer, "修改会立即保存并在下次生成预览时生效。", 8, FAINT).pack(side="left")
        primary_button(footer, "关闭", self.close).pack(side="right")

    @staticmethod
    def _limit_text(value):
        try:
            number = int(value or 0)
        except (TypeError, ValueError):
            number = 0
        return str(number) if number > 0 else ""

    def _refresh_context_preview(self):
        cap = int(self.app.limits.get("maxContext") or 0)
        self.context_preview.configure(text=(f"上下文 ≤ {format_tokens(cap)}" if cap > 0 else "不限制"))

    def _refresh_max_preview(self):
        cap = int(self.app.limits.get("maxOutput") or 0)
        self.max_preview.configure(text=(f"输出 ≤ {format_tokens(cap)}" if cap > 0 else "不限制"))

    def _commit_limit(self, key, var, refresh):
        if self._updating:
            return
        raw = var.get().strip()
        try:
            value = int(raw) if raw else 0
        except ValueError:
            var.set(self._limit_text(self.app.limits.get(key)))
            return
        value = max(0, min(value, 20_000_000))
        desired = str(value) if value > 0 else ""
        if var.get() != desired:
            var.set(desired)
        if value != int(self.app.limits.get(key) or 0):
            limits = dict(self.app.limits)
            limits[key] = value
            self.app.limits = limits
            self.app.handle_options_changed(refresh_models=True)
        refresh()

    def _commit_max_context(self, _event=None):
        self._commit_limit("maxContext", self.max_context_var, self._refresh_context_preview)

    def _commit_max_output(self, _event=None):
        self._commit_limit("maxOutput", self.max_output_var, self._refresh_max_preview)

    def _commit_mode(self, var, options, handler):
        if self._updating:
            return
        code = next((c for text, c in options if text == var.get()), options[0][1])
        handler(code)

    def _commit_reasoning(self, code):
        if self.app.reasoning_mode != code:
            self.app.reasoning_mode = code
            self.app.save_ui_prefs()
            self.app.handle_options_changed()

    def _commit_vision(self, code):
        if self.app.capability_modes.get("vision") != code:
            self.app.capability_modes["vision"] = code
            self.app.save_ui_prefs()
            self.app.handle_options_changed()

    def _commit_tools(self, code):
        if self.app.capability_modes.get("tools") != code:
            self.app.capability_modes["tools"] = code
            self.app.save_ui_prefs()
            self.app.handle_options_changed()

    def _commit_target_key(self, tid, var, meta, labels):
        if self._updating:
            return
        chosen = var.get()
        mode = next((m for m in meta if labels.get(m, m) == chosen), meta[0] if meta else "literal")
        opts = self.app.options_for(tid)
        if opts.get("keyMode") != mode:
            opts["keyMode"] = mode
            self.app.handle_options_changed()

    def _commit_target_path(self, tid, var):
        if self._updating:
            return
        value = var.get().strip()
        opts = self.app.options_for(tid)
        if str(opts.get("configPath") or "") != value:
            opts["configPath"] = value
            self.app.handle_options_changed()


class ModelDialog(BaseDialog):
    """Edit a model's capability overrides and run probes."""

    def __init__(self, app, connection, model):
        super().__init__(app, "模型能力 · " + str(model.get("displayName") or model.get("id")), 700, 620)
        self.app = app
        self.connection = connection
        self.model = model
        self.model_id = str(model.get("id"))
        self._busy = False

        self.name_var = tk.StringVar(value=str(model.get("displayName") or ""))
        self.context_var = tk.StringVar(value="" if model.get("contextWindow") is None else str(model.get("contextWindow")))
        self.output_var = tk.StringVar(value="" if model.get("maxOutput") is None else str(model.get("maxOutput")))
        self.vision_var = tk.BooleanVar(value=model.get("vision") is True)
        self.reasoning_var = tk.BooleanVar(value=model.get("reasoning") is True)
        self.tools_var = tk.BooleanVar(value=model.get("tools") is True)

        root = tk.Frame(self.top, bg=BG)
        root.pack(fill="both", expand=True, padx=px(18), pady=px(14))
        root.grid_rowconfigure(2, weight=1)
        root.grid_columnconfigure(0, weight=1)
        label(root, "模型能力", 14, TEXT, True).grid(row=0, column=0, sticky="w")
        label(
            root, f"{connection.get('label') or connection.get('id')} · {self.model_id}",
            9, MUTED, wraplength=px(500),
        ).grid(row=1, column=0, sticky="w", pady=(px(4), px(8)))

        body = card(root, padx=14, pady=12)
        body.grid(row=2, column=0, sticky="nsew")
        inner = tk.Frame(body, bg=CARD)
        inner.pack(fill="both", expand=True)
        inner.grid_columnconfigure(0, weight=1, uniform="mf")
        inner.grid_columnconfigure(1, weight=1, uniform="mf")
        inner.grid_columnconfigure(2, weight=1, uniform="mf")

        def field(col, title, var, width=16):
            box = tk.Frame(inner, bg=CARD)
            box.grid(row=0, column=col, sticky="ew", padx=(0, px(10) if col < 2 else 0))
            label(box, title, 8, MUTED, True, bg=CARD).pack(anchor="w")
            widget = entry(box, var, width=width)
            widget.pack(fill="x", pady=(px(3), 0))
            return widget

        field(0, "显示名称", self.name_var)
        field(1, "上下文 tokens", self.context_var)
        field(2, "最大输出", self.output_var)

        caps = tk.Frame(inner, bg=CARD)
        caps.grid(row=1, column=0, columnspan=3, sticky="w", pady=(px(10), px(4)))
        label(caps, "能力", 8, MUTED, True, bg=CARD).pack(anchor="w")
        cap_row = tk.Frame(caps, bg=CARD)
        cap_row.pack(anchor="w", pady=(px(3), 0))
        for text, var in (("图片输入", self.vision_var), ("推理", self.reasoning_var), ("工具调用", self.tools_var)):
            tk.Checkbutton(
                cap_row, text=text, variable=var, font=font(9), bg=CARD,
                activebackground=CARD, selectcolor=CARD, highlightthickness=0, bd=0,
            ).pack(side="left", padx=(0, px(12)))

        warnings = model.get("warnings") or []
        if warnings:
            label(inner, "⚠ " + "；".join(str(w) for w in warnings), 8, WARNING, bg=CARD,
                  wraplength=px(500)).grid(row=2, column=0, columnspan=3, sticky="w", pady=(px(8), 0))
        raw_ctx = model.get("contextWindow")
        try:
            ctx_val_int = int(raw_ctx) if raw_ctx is not None else None
        except (TypeError, ValueError):
            ctx_val_int = None
        ctx_cap = int(app.limits.get("maxContext") or 0)
        if ctx_val_int is None:
            ctx_effective = ctx_cap if ctx_cap > 0 else None
            ctx_capped = False
        elif ctx_cap > 0 and ctx_val_int > ctx_cap:
            ctx_effective, ctx_capped = ctx_cap, True
        else:
            ctx_effective, ctx_capped = ctx_val_int, False
        out_val = model.get("maxOutput")
        cap = int(app.limits.get("maxOutput") or 0)
        try:
            out_val_int = int(out_val) if out_val is not None else None
        except (TypeError, ValueError):
            out_val_int = None
        if out_val_int is None:
            effective = cap if cap > 0 else None
            capped = False
        elif cap > 0 and out_val_int > cap:
            effective, capped = cap, True
        else:
            effective, capped = out_val_int, False
        notes = (
            f"导出限制：上下文 {format_tokens(ctx_effective)}" + (" ↓" if ctx_capped else "")
            + f" / 输出 {format_tokens(effective)}" + (" ↓" if capped else "")
        )
        cut_notes = []
        if ctx_capped:
            cut_notes.append(f"上下文按上限 {format_tokens(ctx_cap)} 截断")
        if capped:
            cut_notes.append(f"输出按上限 {format_tokens(cap)} 截断")
        if cut_notes:
            notes += "（" + "；".join(cut_notes) + "）"
        label(inner, notes, 8, FAINT, bg=CARD, wraplength=px(500)).grid(
            row=3, column=0, columnspan=3, sticky="w", pady=(px(6), 0)
        )
        label(
            inner, "测试会向提供商发送一次最小请求，可能产生少量费用。", 8, FAINT, bg=CARD,
        ).grid(row=4, column=0, columnspan=3, sticky="w", pady=(px(2), 0))

        self.result_label = tk.Label(
            inner, text="", font=font(8), bg=CARD, fg=MUTED, anchor="w", justify="left", wraplength=px(500),
        )
        self.result_label.grid(row=5, column=0, columnspan=3, sticky="ew", pady=(px(6), 0))

        footer = tk.Frame(root, bg=BG)
        footer.grid(row=3, column=0, sticky="ew", pady=(px(10), 0))
        self.close_btn = secondary_button(footer, "关闭", self.close)
        self.close_btn.pack(side="right")
        self.chat_btn = secondary_button(footer, "测试对话", lambda: self._probe("chat"))
        self.chat_btn.pack(side="left", padx=(0, px(6)))
        self.vision_btn = secondary_button(footer, "测试视觉", lambda: self._probe("vision"))
        self.vision_btn.pack(side="left", padx=(0, px(6)))
        self.reset_btn = secondary_button(footer, "恢复自动", self._reset)
        self.reset_btn.pack(side="right", padx=(0, px(6)))
        self.save_btn = primary_button(footer, "保存修改", self._save)
        self.save_btn.pack(side="right", padx=(0, px(6)))

    def _set_busy(self, busy):
        self._busy = busy
        state = "disabled" if busy else "normal"
        for btn in (self.save_btn, self.reset_btn, self.chat_btn, self.vision_btn):
            try:
                btn.configure(state=state)
            except tk.TclError:
                pass

    @staticmethod
    def _parse_optional_int(text, name, min_value, max_value):
        value = text.strip()
        if not value:
            return None
        try:
            number = int(value)
        except ValueError:
            raise ValueError(f"{name} 必须是整数。")
        if number < min_value or number > max_value:
            raise ValueError(f"{name} 必须在 {min_value} 到 {max_value} 之间。")
        return number

    def _save(self):
        if self._busy or self.closed:
            return
        try:
            patch = {
                "displayName": self.name_var.get().strip(),
                "contextWindow": self._parse_optional_int(self.context_var.get(), "上下文 tokens", 1000, 20_000_000),
                "maxOutput": self._parse_optional_int(self.output_var.get(), "最大输出", 128, 20_000_000),
                "vision": bool(self.vision_var.get()),
                "reasoning": bool(self.reasoning_var.get()),
                "tools": bool(self.tools_var.get()),
            }
        except ValueError as exc:
            self.result_label.configure(text=str(exc), fg=DANGER)
            return
        overrides = json.loads(json.dumps(self.connection.get("overrides") or {}))
        overrides[self.model_id] = patch
        self._set_busy(True)
        self.result_label.configure(text="正在保存…", fg=MUTED)

        def ok(_result):
            if not self.closed:
                self.close()
            self.app.after_model_edited(self.model_id, "能力值已保存：" + str(patch.get("displayName") or self.model_id))

        def fail(exc):
            if self.closed:
                return
            self._set_busy(False)
            self.result_label.configure(text="保存失败：" + str(exc), fg=DANGER)

        self.app.run_async(
            lambda: self.app.api.put(
                f"/api/connections/{self.connection.get('id')}/overrides", {"overrides": overrides}
            ),
            ok, fail,
        )

    def _reset(self):
        if self._busy or self.closed:
            return
        overrides = json.loads(json.dumps(self.connection.get("overrides") or {}))
        overrides.pop(self.model_id, None)
        self._set_busy(True)
        self.result_label.configure(text="正在恢复自动识别…", fg=MUTED)

        def ok(_result):
            if not self.closed:
                self.close()
            self.app.after_model_edited(self.model_id, "已恢复自动识别：" + self.model_id)

        def fail(exc):
            if self.closed:
                return
            self._set_busy(False)
            self.result_label.configure(text="恢复失败：" + str(exc), fg=DANGER)

        self.app.run_async(
            lambda: self.app.api.put(
                f"/api/connections/{self.connection.get('id')}/overrides", {"overrides": overrides}
            ),
            ok, fail,
        )

    def _probe(self, kind):
        if self._busy or self.closed:
            return
        self._set_busy(True)
        self.result_label.configure(text="正在发送最小测试请求…", fg=MUTED)

        def ok(result):
            if self.closed:
                return
            self._set_busy(False)
            r = result.get("result") or {}
            success = bool(r.get("ok")) and r.get("supported") is not False
            label_text = "视觉测试" if kind == "vision" else "对话测试"
            msg = str(r.get("message") or "")
            latency = r.get("latencyMs")
            status = r.get("status")
            detail = f"{label_text}：{msg}（{latency}ms"
            if status:
                detail += f" · HTTP {status}"
            detail += "）"
            self.result_label.configure(text=detail, fg=ACCENT_DARK if success else DANGER)

        def fail(exc):
            if self.closed:
                return
            self._set_busy(False)
            self.result_label.configure(text="测试失败：" + str(exc), fg=DANGER)

        self.app.run_async(
            lambda: self.app.api.post(
                f"/api/connections/{self.connection.get('id')}/probe",
                {"modelId": self.model_id, "kind": kind},
            ),
            ok, fail,
        )
