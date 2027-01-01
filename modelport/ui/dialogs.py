"""Native Tk dialogs: internal config, import scan, backups, secret reveal, shortcuts, provider & model editors."""
from __future__ import annotations

import json
import tkinter as tk
from tkinter import messagebox, ttk
from typing import Any, Literal

from .. import (
    APP_AUTHOR,
    APP_DESCRIPTION,
    APP_HOMEPAGE,
    APP_LICENSE,
    APP_NAME,
    APP_VERSION,
)
from . import theme
from .theme import (
    ACCENT,
    ACCENT_DARK,
    BG,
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
    Tooltip,
    card,
    combo,
    danger_button,
    editable_combo,
    entry,
    font,
    mono,
    primary_button,
    px,
    secondary_button,
)
from .util import (
    MODEL_CONTEXT_PRESETS,
    MODEL_OUTPUT_PRESETS,
    build_model_limit_preview,
    copy_to_clipboard,
    fit_window_to_work_area,
    format_size,
    format_time,
    format_tokens,
    match_token_preset,
    preset_labels,
)


class BaseDialog:
    def __init__(self, app, title: str, width: int, height: int, resizable=True):
        self.app = app
        self.top = tk.Toplevel(app.root)
        self.top.title(title)
        self.top.configure(bg=BG)
        self.top.transient(app.root)
        self.top.protocol("WM_DELETE_WINDOW", self.close)
        self.top.bind("<Escape>", lambda _e: self.close())
        work_left, work_top, work_w, work_h = theme.work_area(app.root)
        w = min(px(width), max(px(360), work_w - px(48)))
        h = min(px(height), max(px(300), work_h - px(64)))
        try:
            ax = app.root.winfo_rootx()
            ay = app.root.winfo_rooty()
            aw = app.root.winfo_width()
            ah = app.root.winfo_height()
            x = ax + max(0, (aw - w) // 2)
            y = ay + max(0, (ah - h) // 2)
        except Exception:
            x = work_left + max(0, (work_w - w) // 2)
            y = work_top + max(0, (work_h - h) // 2)
        x = max(work_left, min(x, work_left + work_w - w))
        y = max(work_top, min(y, work_top + work_h - h))
        self.top.geometry(f"{w}x{h}+{x}+{y}")
        if resizable:
            self.top.minsize(min(w, px(560)), min(h, px(400)))
        else:
            self.top.resizable(False, False)
        self.closed = False
        self.show()

    def show(self):
        try:
            self.top.update_idletasks()
            self.top.lift()
            self.top.focus_set()
            self.top.grab_set()
        except tk.TclError:
            try:
                self.top.after(60, self._grab_later)
            except tk.TclError:
                pass

    def _grab_later(self):
        if self.closed:
            return
        try:
            self.top.grab_set()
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
        self.loading = ttk.Label(self.top, text="正在读取内部配置…", style="Muted.TLabel")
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
        root = ttk.Frame(self.top, style="TFrame", padding=(px(18), px(16)))
        root.pack(fill="both", expand=True)
        root.grid_rowconfigure(2, weight=1)
        root.grid_columnconfigure(0, weight=1)

        ttk.Label(root, text="内部配置", style="Title.TLabel").grid(row=0, column=0, sticky="w")

        meta = card(root, padx=12, pady=9)
        meta.grid(row=1, column=0, sticky="ew", pady=(px(8), px(10)))
        for name, path in [
            ("配置文件", loaded.get("path", "")), ("Schema", loaded.get("schemaPath", "")),
        ]:
            row = tk.Frame(meta, bg=CARD)
            row.pack(fill="x", pady=px(2))
            ttk.Label(row, text=name, style="CardFaint.TLabel", width=9).pack(side="left")
            ttk.Label(row, text=path, style="Card.TLabel", font=mono(8)).pack(side="left", fill="x", expand=True)

        body = ttk.Frame(root, style="TFrame")
        body.grid(row=2, column=0, sticky="nsew")
        body.grid_rowconfigure(1, weight=1)
        body.grid_columnconfigure(0, weight=1)

        warn = tk.Frame(body, bg=WARNING_SOFT)
        warn.grid(row=0, column=0, sticky="ew", pady=(0, px(8)))
        warn_label = tk.Label(
            warn,
            text="⚠ 这里不保存 API Key；自定义请求头会原样保存，请勿把密钥写入 header。",
            font=font(9), bg=WARNING_SOFT, fg=WARNING, anchor="w", justify="left", wraplength=px(880),
            padx=px(10), pady=px(6),
        )
        warn_label.pack(fill="x")
        warn.bind("<Configure>", lambda e: warn_label.configure(wraplength=max(px(200), e.width - px(24))))

        editor_wrap = tk.Frame(body, bg=BORDER, padx=1, pady=1)
        editor_wrap.grid(row=1, column=0, sticky="nsew")
        editor_wrap.grid_rowconfigure(0, weight=1)
        editor_wrap.grid_columnconfigure(0, weight=1)
        self.editor = tk.Text(
            editor_wrap, bg=CODE_BG, fg=CODE_TEXT, insertbackground=TEXT, font=mono(10),
            relief="flat", bd=0, wrap="none", undo=True,
        )
        self.editor.grid(row=0, column=0, sticky="nsew")
        vbar = ttk.Scrollbar(editor_wrap, orient="vertical", command=self.editor.yview)
        hbar = ttk.Scrollbar(editor_wrap, orient="horizontal", command=self.editor.xview)
        self.editor.configure(yscrollcommand=vbar.set, xscrollcommand=hbar.set)
        vbar.grid(row=0, column=1, sticky="ns")
        hbar.grid(row=1, column=0, sticky="ew")
        text = loaded.get("text") or (
            '{\n  "$schema": "./modelport.schema.json",\n  "version": 2,\n  "providers": [],\n'
            '  "limits": { "maxOutput": 0, "maxContext": 0 },\n'
            '  "selection": {},\n  "agents": {}\n}\n'
        )
        self.editor.insert("1.0", text)

        self.error_label = tk.Label(body, text="", font=font(9), bg=BG, fg=DANGER, anchor="w", justify="left", wraplength=px(880))
        self.error_label.grid(row=2, column=0, sticky="ew", pady=(px(6), 0))
        if loaded.get("error"):
            self.error_label.configure(text="现有配置无法解析：" + str(loaded.get("error")))

        footer = tk.Frame(root, bg=BG)
        footer.grid(row=3, column=0, sticky="ew", pady=(px(12), 0))
        self.save_btn = primary_button(footer, "保存", self._save)
        self.save_btn.pack(side="right")
        self.reload_btn = secondary_button(footer, "重新加载磁盘文件", self._reload)
        self.reload_btn.pack(side="right", padx=(0, px(6)))
        secondary_button(footer, "复制路径", lambda: self._copy_path(loaded)).pack(side="right", padx=(0, px(6)))
        secondary_button(footer, "关闭", self.close).pack(side="right", padx=(0, px(6)))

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


class BackupsDialog(BaseDialog):
    def __init__(self, app):
        super().__init__(app, "配置备份", 920, 640)
        self.backups = []
        self._rows = {}
        root = ttk.Frame(self.top, style="TFrame", padding=(px(18), px(16)))
        root.pack(fill="both", expand=True)
        root.grid_rowconfigure(2, weight=1)
        root.grid_columnconfigure(0, weight=1)

        ttk.Label(root, text="配置备份", style="Title.TLabel").grid(row=0, column=0, sticky="w")
        ttk.Label(
            root, text="每次写入前自动备份；恢复会先把当前文件再备份一次。", style="Subtitle.TLabel",
        ).grid(row=1, column=0, sticky="w", pady=(px(2), px(10)))

        tree_card = card(root)
        tree_card.grid(row=2, column=0, sticky="nsew")
        tree_card.grid_rowconfigure(0, weight=1)
        tree_card.grid_columnconfigure(0, weight=1)
        cols = ("time", "target", "path", "size")
        self.tree = ttk.Treeview(tree_card, columns=cols, show="headings", selectmode="browse")
        columns: list[tuple[str, str, int, int, Literal["w", "e"], bool]] = [
            ("time", "备份时间", 122, 110, "w", False),
            ("target", "目标", 122, 90, "w", False),
            ("path", "原文件路径", 320, 160, "w", True),
            ("size", "大小", 80, 64, "e", False),
        ]
        for col, text, width, min_w, anchor, stretch in columns:
            self.tree.heading(col, text=text, anchor=anchor)
            self.tree.column(col, width=px(width), minwidth=px(min_w), stretch=stretch, anchor=anchor)
        self.tree.grid(row=0, column=0, sticky="nsew")
        ybar = ttk.Scrollbar(tree_card, orient="vertical", command=self.tree.yview)
        self.tree.configure(yscrollcommand=ybar.set)
        ybar.grid(row=0, column=1, sticky="ns")
        self.tree.bind("<<TreeviewSelect>>", self._on_select)
        self.tree.bind("<Double-1>", lambda _e: self._restore_selected())
        self.empty_label = tk.Label(tree_card, text="", font=font(9), bg=CARD, fg=FAINT, justify="center")

        footer = tk.Frame(root, bg=BG)
        footer.grid(row=3, column=0, sticky="ew", pady=(px(12), 0))
        self.clear_btn = danger_button(footer, "清空全部备份", self._clear)
        self.clear_btn.pack(side="left")
        self.restore_btn = primary_button(footer, "恢复所选", self._restore_selected, state="disabled")
        self.restore_btn.pack(side="right")
        secondary_button(footer, "关闭", self.close).pack(side="right", padx=(0, px(6)))
        self._load()

    def _load(self):
        if self.closed:
            return
        self.tree.delete(*self.tree.get_children())
        self._rows = {}
        self.empty_label.configure(text="正在读取备份…")
        self.empty_label.place(relx=0.5, rely=0.5, anchor="center")
        self.clear_btn.configure(state="disabled")
        self.restore_btn.configure(state="disabled")
        self.app.run_async(lambda: self.app.api.get("/api/backups"), self._render, self._failed)

    def _failed(self, exc):
        if self.closed:
            return
        self.empty_label.configure(text=f"读取失败：{exc}")
        self.empty_label.place(relx=0.5, rely=0.5, anchor="center")

    def _render(self, data):
        if self.closed:
            return
        self.tree.delete(*self.tree.get_children())
        self._rows = {}
        self.backups = data.get("backups") or []
        if not self.backups:
            self.empty_label.configure(text="还没有备份。")
            self.empty_label.place(relx=0.5, rely=0.5, anchor="center")
            self.clear_btn.configure(state="disabled")
            self.restore_btn.configure(state="disabled")
            return
        self.empty_label.place_forget()
        self.clear_btn.configure(state="normal")
        self.restore_btn.configure(state="disabled")
        for idx, backup in enumerate(self.backups):
            iid = str(idx)
            self._rows[iid] = backup
            self.tree.insert(
                "", "end", iid=iid,
                values=(
                    format_time(backup.get("createdAt")),
                    str(backup.get("targetName") or backup.get("targetId") or ""),
                    str(backup.get("displayPath") or backup.get("originalPath") or backup.get("backupPath") or ""),
                    format_size(backup.get("size")),
                ),
            )

    def _on_select(self, _event=None):
        has_sel = bool(self.tree.selection())
        self.restore_btn.configure(state="normal" if has_sel else "disabled")

    def _restore_selected(self):
        sel = self.tree.selection()
        if not sel:
            return
        backup = self._rows.get(sel[0])
        if backup:
            self._restore(backup)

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
        super().__init__(app, title, 920, 640)
        root = ttk.Frame(self.top, style="TFrame", padding=(px(18), px(16)))
        root.pack(fill="both", expand=True)
        root.grid_rowconfigure(3, weight=1)
        root.grid_columnconfigure(0, weight=1)
        ttk.Label(root, text=title, style="Title.TLabel").grid(row=0, column=0, sticky="w")
        ttk.Label(root, text=subtitle, style="Subtitle.TLabel").grid(row=1, column=0, sticky="w", pady=(px(2), px(10)))
        tk.Label(
            root,
            text="⚠ 以下内容包含真实密钥，请勿粘贴到公开位置。",
            font=font(9), fg=WARNING, bg=WARNING_SOFT, anchor="w", justify="left",
            padx=px(10), pady=px(7), wraplength=px(840),
        ).grid(row=2, column=0, sticky="ew", pady=(0, px(10)))
        wrap = tk.Frame(root, bg=BORDER, padx=1, pady=1)
        wrap.grid(row=3, column=0, sticky="nsew")
        wrap.grid_rowconfigure(0, weight=1)
        wrap.grid_columnconfigure(0, weight=1)
        text = tk.Text(
            wrap, bg=CODE_BG, fg=CODE_TEXT, font=mono(10), relief="flat", wrap="none", bd=0,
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
        footer.grid(row=4, column=0, sticky="ew", pady=(px(12), 0))
        primary_button(footer, "关闭", self.close).pack(side="right")
        secondary_button(footer, "复制完整内容", lambda: self._copy(content)).pack(side="right", padx=(0, px(6)))

    def _copy(self, content):
        copy_to_clipboard(self.top, content)
        self.app.flash_status("已复制完整内容")


class HintsDialog(BaseDialog):
    """Read-only dialog listing a preview file's warnings and notes on demand."""

    def __init__(self, app, path: str, warnings: list, notes: list, meta: str = ""):
        super().__init__(app, "提示与说明", 640, 520)
        root = ttk.Frame(self.top, style="TFrame", padding=(px(18), px(16)))
        root.pack(fill="both", expand=True)
        root.grid_rowconfigure(2, weight=1)
        root.grid_columnconfigure(0, weight=1)
        ttk.Label(root, text="提示与说明", style="Title.TLabel").grid(row=0, column=0, sticky="w")
        sub_text = path + (f"  ·  {meta}" if meta else "")
        sub_label = ttk.Label(root, text=sub_text, style="Subtitle.TLabel", wraplength=px(560))
        sub_label.grid(row=1, column=0, sticky="w", pady=(px(3), px(10)))
        root.bind("<Configure>", lambda e: sub_label.configure(wraplength=max(px(200), e.width - px(10))))

        wrap = tk.Frame(root, bg=BORDER, padx=1, pady=1)
        wrap.grid(row=2, column=0, sticky="nsew")
        wrap.grid_rowconfigure(0, weight=1)
        wrap.grid_columnconfigure(0, weight=1)
        text = tk.Text(
            wrap, bg=CODE_BG, fg=CODE_TEXT, font=font(9), wrap="word", relief="flat", bd=0,
            padx=px(12), pady=px(10), spacing1=px(2), spacing3=px(2), state="normal",
        )
        text.grid(row=0, column=0, sticky="nsew")
        bar = ttk.Scrollbar(wrap, orient="vertical", command=text.yview)
        text.configure(yscrollcommand=bar.set)
        bar.grid(row=0, column=1, sticky="ns")
        text.tag_configure("section", font=font(10, True), foreground=TEXT)
        text.tag_configure("warn", foreground=WARNING)
        text.tag_configure("note", foreground=TEXT)
        text.tag_configure("meta", foreground=FAINT, font=font(8))

        first = True
        if warnings:
            text.insert("end", "提示\n", "section")
            for item in warnings:
                text.insert("end", "⚠ " + str(item) + "\n\n", "warn")
            first = False
        if notes:
            if not first:
                text.insert("end", "\n")
            text.insert("end", "说明\n", "section")
            for item in notes:
                text.insert("end", "• " + str(item) + "\n\n", "note")
        if not warnings and not notes:
            text.insert("end", "没有额外的提示或说明。\n", "meta")
        text.configure(state="disabled")
        text.yview_moveto(0.0)

        footer = tk.Frame(root, bg=BG)
        footer.grid(row=3, column=0, sticky="ew", pady=(px(10), 0))
        primary_button(footer, "关闭", self.close).pack(side="right")


class AboutDialog(BaseDialog):
    PLATFORM_LABELS = {"win32": "Windows", "darwin": "macOS", "linux": "Linux"}

    def __init__(self, app, app_info: dict):
        super().__init__(app, "关于 ModelPort", 560, 420)
        root = ttk.Frame(self.top, style="TFrame", padding=(px(20), px(18)))
        root.pack(fill="both", expand=True)
        root.grid_rowconfigure(0, weight=1)
        root.grid_columnconfigure(0, weight=1)
        body = tk.Frame(root, bg=BG)
        body.grid(row=0, column=0, sticky="nsew")

        name = str(app_info.get("name") or APP_NAME)
        ttk.Label(body, text=f"{name} · 模型港", style="Title.TLabel").pack(anchor="w")
        ttk.Label(
            body,
            text=str(app_info.get("description") or APP_DESCRIPTION),
            style="Subtitle.TLabel",
            wraplength=px(500),
            justify="left",
        ).pack(anchor="w", pady=(px(4), px(10)))

        platform_raw = str(app_info.get("platform") or "")
        platform_text = self.PLATFORM_LABELS.get(platform_raw, platform_raw)
        runtime_text = " · ".join(
            part for part in (platform_text, str(app_info.get("runtime") or "")) if part
        ) or "未知"
        self.homepage = str(app_info.get("homepage") or APP_HOMEPAGE)

        rows = [
            ("版本", f"v{app_info.get('version') or APP_VERSION}"),
            ("作者", str(app_info.get("author") or APP_AUTHOR)),
            ("许可证", str(app_info.get("license") or APP_LICENSE)),
            ("项目主页", self.homepage),
            ("运行环境", runtime_text),
            ("数据目录", str(app_info.get("dataDir") or "")),
        ]
        about = card(body, padx=16, pady=12)
        about.pack(fill="x")
        about.grid_columnconfigure(1, weight=1)
        for row_index, (key, value) in enumerate(rows):
            ttk.Label(about, text=key, style="CardFaint.TLabel").grid(
                row=row_index, column=0, sticky="nw", padx=(0, px(14)), pady=px(3)
            )
            ttk.Label(
                about, text=value, style="Card.TLabel", justify="left", wraplength=px(390)
            ).grid(row=row_index, column=1, sticky="w", pady=px(3))

        ttk.Label(
            body,
            text="请求均从本机直发模型服务，不经过第三方服务器；密钥仅保存在本机。",
            style="Faint.TLabel",
            wraplength=px(500),
            justify="left",
        ).pack(anchor="w", pady=(px(10), 0))

        footer = tk.Frame(root, bg=BG)
        footer.grid(row=1, column=0, sticky="ew", pady=(px(10), 0))
        primary_button(footer, "关闭", self.close).pack(side="right")
        if self.homepage:
            secondary_button(footer, "复制项目主页", self._copy_homepage).pack(
                side="right", padx=(0, px(6))
            )

    def _copy_homepage(self):
        copy_to_clipboard(self.top, self.homepage)
        self.app.flash_status("项目主页已复制")


class ProviderDialog(BaseDialog):
    """Modal provider editor used by the desktop workbench."""

    PROTOCOLS = ["openai-chat", "openai-responses", "anthropic"]

    def __init__(self, app, connection=None):
        self.editing = connection is not None
        self.editing_id = connection.get("id") if connection else None
        super().__init__(app, "编辑提供商" if self.editing else "添加提供商", 640, 660)
        self._dlg_w = px(640)
        self._collapsed_h = px(470)
        self._expanded_h = px(660)
        self.name_var = tk.StringVar(value=(connection or {}).get("label") or "")
        self.protocol_var = tk.StringVar()
        self.url_var = tk.StringVar(value=(connection or {}).get("baseUrl") or "")
        self.key_var = tk.StringVar()
        self.key_env_var = tk.StringVar(value=(connection or {}).get("keyEnv") or "")
        self.discover_var = tk.StringVar(value=(connection or {}).get("discoverPath") or "")
        self.show_key_var = tk.BooleanVar(value=False)
        self._advanced_visible = False
        self._busy = False

        root = ttk.Frame(self.top, style="TFrame", padding=(px(20), px(16)))
        root.pack(fill="both", expand=True)
        root.grid_rowconfigure(2, weight=1)
        root.grid_columnconfigure(0, weight=1)
        self._form_title = ttk.Label(root, text="编辑提供商" if self.editing else "添加提供商", style="Title.TLabel")
        self._form_title.grid(row=0, column=0, sticky="w")
        self._form_subtitle = ttk.Label(
            root,
            text="更改协议或地址后会清空已发现的模型。" if self.editing
            else "填写连接信息并测试获取模型；密钥仅保存在本机。",
            style="Subtitle.TLabel", wraplength=px(560),
        )
        self._form_subtitle.grid(row=1, column=0, sticky="w", pady=(px(3), px(10)))

        form_body = ttk.Frame(root, style="TFrame")
        form_body.grid(row=2, column=0, sticky="nsew")
        form_body.grid_rowconfigure(0, weight=1)
        form_body.grid_columnconfigure(0, weight=1)
        root.grid_rowconfigure(2, weight=1, minsize=px(80))

        self._form_scroll_needed = False
        self._form_canvas = tk.Canvas(form_body, bg=BG, highlightthickness=0, bd=0)
        self._form_scrollbar = ttk.Scrollbar(form_body, orient="vertical", command=self._form_canvas.yview)
        self._form_canvas.configure(yscrollcommand=self._form_scrollbar.set)
        self._form_canvas.grid(row=0, column=0, sticky="nsew")

        form_card = card(self._form_canvas)
        self._form_card = form_card
        self._form_canvas_item = self._form_canvas.create_window(0, 0, window=form_card, anchor="nw")
        self._form_canvas.bind("<Configure>", self._on_form_canvas_configure, add="+")
        form_card.bind("<Configure>", self._sync_form_scrollbar, add="+")

        form = ttk.Frame(form_card, style="Card.TFrame")
        form.pack(fill="x", padx=px(14), pady=px(12))

        row = ttk.Frame(form, style="Card.TFrame")
        row.pack(fill="x", pady=(0, px(10)))
        row.grid_columnconfigure(0, weight=1, uniform="pf")
        row.grid_columnconfigure(1, weight=1, uniform="pf")

        col = ttk.Frame(row, style="Card.TFrame")
        col.grid(row=0, column=0, sticky="ew", padx=(0, px(8)))
        ttk.Label(col, text="名称", style="CardMuted.TLabel").pack(anchor="w")
        self.name_entry = entry(col, self.name_var, width=22)
        self.name_entry.pack(fill="x", pady=(px(3), 0))

        col = ttk.Frame(row, style="Card.TFrame")
        col.grid(row=0, column=1, sticky="ew", padx=(px(8), 0))
        ttk.Label(col, text="协议", style="CardMuted.TLabel").pack(anchor="w")
        self.protocol_combo = combo(col, self.protocol_var, [], width=24)
        self.protocol_combo.pack(fill="x", pady=(px(3), 0))
        self.protocol_combo.bind("<<ComboboxSelected>>", self._on_protocol_changed, add="+")
        self.protocol_hint = ttk.Label(col, text="", style="CardFaint.TLabel", wraplength=px(250))
        self.protocol_hint.pack(anchor="w", pady=(px(3), 0))

        ttk.Label(form, text="Base URL", style="CardMuted.TLabel").pack(anchor="w")
        self.url_entry = entry(form, self.url_var, width=48)
        self.url_entry.pack(fill="x", pady=(px(3), px(2)))
        self.url_hint = ttk.Label(form, text="", style="CardFaint.TLabel", wraplength=px(520))
        self.url_hint.pack(anchor="w", pady=(0, px(8)))

        key_head = ttk.Frame(form, style="Card.TFrame")
        key_head.pack(fill="x")
        self.key_label = ttk.Label(key_head, text="API Key", style="CardMuted.TLabel")
        self.key_label.pack(side="left")
        self.show_key_check = ttk.Checkbutton(
            key_head, text="显示密钥", variable=self.show_key_var,
            command=self._apply_key_visibility, style="Card.TCheckbutton",
        )
        self.show_key_check.pack(side="right")
        self.key_entry = entry(form, self.key_var, width=48, show="•")
        self.key_entry.pack(fill="x", pady=(px(3), px(2)))
        self.key_hint = ttk.Label(form, text="", style="CardFaint.TLabel", wraplength=px(520))
        self.key_hint.pack(anchor="w", pady=(0, px(6)))

        self.advanced_toggle = ttk.Checkbutton(
            form, text="高级设置：环境变量 / 请求头 / 发现路径",
            command=self._toggle_advanced, style="Card.TCheckbutton",
        )
        self.advanced_toggle.pack(anchor="w", pady=(0, px(4)))

        self.advanced_frame = ttk.Frame(form, style="Card.TFrame")
        ttk.Label(self.advanced_frame, text="密钥环境变量名（可选）", style="CardMuted.TLabel").pack(anchor="w")
        entry(self.advanced_frame, self.key_env_var, width=48).pack(fill="x", pady=(px(2), px(6)))
        ttk.Label(self.advanced_frame, text="自定义请求头（JSON 对象，可选）", style="CardMuted.TLabel").pack(anchor="w")
        self.headers_text = tk.Text(
            self.advanced_frame, height=2, font=mono(9), bg="#FFFFFF", fg=TEXT,
            relief="flat", bd=0, highlightthickness=1, highlightbackground=BORDER,
            highlightcolor=ACCENT, wrap="none",
        )
        self.headers_text.pack(fill="x", pady=(px(2), px(6)))
        ttk.Label(self.advanced_frame, text="模型发现路径（可选）", style="CardMuted.TLabel").pack(anchor="w")
        entry(self.advanced_frame, self.discover_var, width=48).pack(fill="x", pady=(px(2), px(2)))
        ttk.Label(self.advanced_frame, text="例如 /v1/models，留空按协议自动拼接。", style="CardFaint.TLabel").pack(anchor="w")

        self.error_label = tk.Label(
            form, text="", font=font(9), bg=CARD, fg=DANGER, anchor="w", justify="left", wraplength=px(520),
        )
        self.error_label.pack(fill="x", pady=(px(6), 0))

        footer = tk.Frame(root, bg=BG)
        footer.grid(row=3, column=0, sticky="ew", pady=(px(10), 0))
        self._form_footer = footer
        self.cancel_btn = secondary_button(footer, "取消", self.close)
        self.cancel_btn.pack(side="right")
        self.save_only_btn = secondary_button(footer, "仅保存", lambda: self._save(False))
        self.save_only_btn.pack(side="right", padx=(0, px(6)))
        self.save_discover_btn = primary_button(footer, "测试并获取模型", lambda: self._save(True))
        self.save_discover_btn.pack(side="right", padx=(0, px(6)))

        conn = connection or {}
        self.protocol_id = conn.get("protocol") or "openai-chat"
        if conn:
            headers = conn.get("headers") or {}
            if headers:
                self.headers_text.insert("1.0", json.dumps(headers, ensure_ascii=False, indent=2))
            if conn.get("keyEnv") or conn.get("discoverPath") or headers:
                self._advanced_visible = True
                self.advanced_toggle.state(["selected"])
                self.advanced_frame.pack(fill="x", pady=(px(2), px(4)), before=self.error_label)
        self._sync_chrome()
        self.top.bind("<Return>", lambda _e: self._save(True) if not self._busy else None)
        self._bind_form_wheel(self._form_canvas)
        for child in self._iter_widgets(form_card):
            self._bind_form_wheel(child)
        self._resize_form()
        self.show()
        try:
            self.name_entry.focus_set()
        except tk.TclError:
            pass

    @staticmethod
    def _iter_widgets(widget):
        yield widget
        for child in widget.winfo_children():
            yield from ProviderDialog._iter_widgets(child)

    def _bind_form_wheel(self, widget):
        try:
            widget.bind("<MouseWheel>", self._on_form_mousewheel, add="+")
        except tk.TclError:
            pass

    def _on_form_mousewheel(self, event):
        if self._form_scroll_needed and event.delta:
            direction = -3 if event.delta > 0 else 3
            self._form_canvas.yview_scroll(direction, "units")
        return "break"

    def _on_form_canvas_configure(self, event):
        self._form_canvas.itemconfigure(self._form_canvas_item, width=max(1, event.width))
        self._sync_form_scrollbar()

    def _sync_form_scrollbar(self, _event=None):
        if not self._form_canvas.winfo_exists():
            return
        try:
            canvas_w = max(1, self._form_canvas.winfo_width())
            self._form_canvas.configure(scrollregion=(0, 0, canvas_w, self._form_card.winfo_reqheight()))
            need = self._form_card.winfo_reqheight() > self._form_canvas.winfo_height() + 2
            if need != self._form_scroll_needed:
                self._form_scroll_needed = need
                if need:
                    self._form_scrollbar.grid(row=0, column=1, sticky="ns")
                else:
                    self._form_scrollbar.grid_remove()
            if not need:
                self._form_canvas.yview_moveto(0.0)
        except tk.TclError:
            pass

    def _form_chrome_height(self):
        return (
            self._form_title.winfo_reqheight()
            + self._form_subtitle.winfo_reqheight()
            + px(3 + 10)
            + self._form_footer.winfo_reqheight()
            + px(10)
            + px(16 * 2)
        )

    def _update_form_minsize(self, max_w=None, max_h=None):
        try:
            self.top.update_idletasks()
            _wl, _wt, work_w, work_h = theme.work_area(self.top)
            chrome_h = self._form_chrome_height()
            min_w = max(px(420), self._form_card.winfo_reqwidth() + px(14 * 2 + 2) + px(20 * 2))
            min_h = chrome_h + px(110)
            cap_w = max(1, work_w - px(48)) if max_w is None else max(1, min(max_w, work_w - px(48)))
            cap_h = max(1, work_h - px(48)) if max_h is None else max(1, min(max_h, work_h - px(48)))
            mw = max(1, min(min_w, cap_w))
            mh = max(1, min(min_h, cap_h))
            self.top.minsize(int(mw), int(mh))
        except tk.TclError:
            pass

    def _resize_form(self):
        base_h = self._expanded_h if self._advanced_visible else self._collapsed_h
        try:
            self.top.update_idletasks()
            work_left, work_top, work_w, work_h = theme.work_area(self.top)
            side = max(1, self.top.winfo_rootx() - self.top.winfo_x())
            top_off = max(1, self.top.winfo_rooty() - self.top.winfo_y())
            needed_h = self._form_chrome_height() + self._form_card.winfo_reqheight()
            desired_h = max(base_h, needed_h)
            margin = px(16)
            rx = self.app.root.winfo_rootx()
            ry = self.app.root.winfo_rooty()
            rw = self.app.root.winfo_width()
            rh = self.app.root.winfo_height()
            w, h, gx, gy = fit_window_to_work_area(
                self._dlg_w,
                desired_h,
                (rx, ry, rw, rh),
                (work_left, work_top, work_w, work_h),
                margin,
                px(360),
                px(240),
                outer_insets=(side, top_off),
            )
            self._update_form_minsize(max_w=w, max_h=h)
            self.top.geometry(f"{w}x{h}+{gx}+{gy}")
            self.top.after_idle(self._sync_form_scrollbar)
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
            hint = "已保存密钥。" if conn.get("hasKey") else "尚未保存密钥。"
        else:
            self.key_label.configure(text="API Key")
            hint = "留空表示无鉴权端点。"
        self.key_hint.configure(text=hint)
        if hasattr(self, "_form_canvas"):
            self.top.after_idle(self._sync_form_scrollbar)

    def _apply_key_visibility(self):
        self.key_entry.configure(show="" if self.show_key_var.get() else "•")

    def _toggle_advanced(self):
        self._advanced_visible = not self._advanced_visible
        if self._advanced_visible:
            self.advanced_frame.pack(fill="x", pady=(px(2), px(4)), before=self.error_label)
        else:
            self.advanced_frame.pack_forget()
        self._resize_form()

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


class ModelDialog(BaseDialog):
    """Edit a model's capability overrides and run probes."""

    def __init__(self, app, connection, model):
        super().__init__(app, "模型能力 · " + str(model.get("displayName") or model.get("id")), 700, 430)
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

        root = ttk.Frame(self.top, style="TFrame", padding=(px(18), px(14)))
        root.pack(fill="both", expand=True)
        root.grid_rowconfigure(2, weight=1)
        root.grid_columnconfigure(0, weight=1)
        ttk.Label(root, text="模型能力", style="Title.TLabel").grid(row=0, column=0, sticky="w")
        ttk.Label(
            root, text=f"{connection.get('label') or connection.get('id')} · {self.model_id}",
            style="Subtitle.TLabel", wraplength=px(500),
        ).grid(row=1, column=0, sticky="w", pady=(px(4), px(8)))

        body = card(root)
        body.grid(row=2, column=0, sticky="nsew")
        inner = ttk.Frame(body, style="Card.TFrame")
        inner.pack(fill="both", expand=True, padx=px(14), pady=px(12))
        inner.grid_columnconfigure(0, weight=1, uniform="mf")
        inner.grid_columnconfigure(1, weight=1, uniform="mf")
        inner.grid_columnconfigure(2, weight=1, uniform="mf")

        def field(col, title, var, width=16, presets: list[tuple[str, int | None]] | None = None, tip=""):
            box = ttk.Frame(inner, style="Card.TFrame")
            box.grid(row=0, column=col, sticky="ew", padx=(0, px(10) if col < 2 else 0))
            ttk.Label(box, text=title, style="CardMuted.TLabel").pack(anchor="w")
            if presets is None:
                widget = entry(box, var, width=width)
            else:
                widget = editable_combo(box, var, preset_labels(presets), width=width)
                widget.bind(
                    "<<ComboboxSelected>>",
                    lambda _e, v=var, p=presets: self._apply_model_preset(v, p),
                    add="+",
                )
            widget.pack(fill="x", pady=(px(3), 0))
            if tip:
                Tooltip(widget, tip)
            return widget

        field(0, "显示名称", self.name_var)
        field(
            1, "上下文 tokens（总窗口）", self.context_var, presets=MODEL_CONTEXT_PRESETS,
            tip="模型总上下文窗口（输入+输出），非纯输入。可选常用档位或直接输入整数（1,000~20,000,000）；留空或选「跟随提供商」表示不覆盖此项。",
        )
        field(
            2, "最大输出", self.output_var, presets=MODEL_OUTPUT_PRESETS,
            tip="单次最大输出 tokens（128~20,000,000）。可选常用档位或直接输入；留空或选「跟随提供商」表示不覆盖此项。",
        )

        caps = ttk.Frame(inner, style="Card.TFrame")
        caps.grid(row=1, column=0, columnspan=3, sticky="w", pady=(px(10), px(4)))
        ttk.Label(caps, text="能力", style="CardMuted.TLabel").pack(anchor="w")
        cap_row = ttk.Frame(caps, style="Card.TFrame")
        cap_row.pack(anchor="w", pady=(px(3), 0))
        for text, var in (("图片输入", self.vision_var), ("推理", self.reasoning_var), ("工具调用", self.tools_var)):
            ttk.Checkbutton(cap_row, text=text, variable=var, style="Card.TCheckbutton").pack(
                side="left", padx=(0, px(12))
            )

        row_idx = 2
        warnings = model.get("warnings") or []
        if warnings:
            tk.Label(
                inner, text="⚠ " + "；".join(str(w) for w in warnings), font=font(8), bg=CARD, fg=WARNING,
                anchor="w", justify="left", wraplength=px(540),
            ).grid(row=row_idx, column=0, columnspan=3, sticky="w", pady=(px(8), 0))
            row_idx += 1

        self.limit_note_label = ttk.Label(
            inner, text="", style="CardFaint.TLabel", wraplength=px(580), justify="left", anchor="w",
        )
        self.limit_note_label.grid(row=row_idx, column=0, columnspan=3, sticky="ew", pady=(px(8), 0))
        self.context_var.trace_add("write", self._refresh_limit_note)
        self.output_var.trace_add("write", self._refresh_limit_note)
        self._refresh_limit_note()

        self.result_label = tk.Label(
            inner, text="", font=font(9), bg=CARD, fg=MUTED, anchor="w", justify="left", wraplength=px(540),
        )
        self.result_label.grid(row=row_idx + 1, column=0, columnspan=3, sticky="ew", pady=(px(8), 0))

        footer = tk.Frame(root, bg=BG)
        footer.grid(row=3, column=0, sticky="ew", pady=(px(10), 0))
        self.save_btn = primary_button(footer, "保存修改", self._save)
        self.save_btn.pack(side="right")
        self.reset_btn = secondary_button(footer, "恢复自动", self._reset)
        self.reset_btn.pack(side="right", padx=(0, px(6)))
        self.close_btn = secondary_button(footer, "关闭", self.close)
        self.close_btn.pack(side="right", padx=(0, px(6)))
        self.chat_btn = secondary_button(footer, "测试对话", lambda: self._probe("chat"))
        self.chat_btn.pack(side="left", padx=(0, px(6)))
        self.vision_btn = secondary_button(footer, "测试视觉", lambda: self._probe("vision"))
        self.vision_btn.pack(side="left")
        probe_tip = "发送一次最小测试请求，可能产生少量费用"
        Tooltip(self.chat_btn, probe_tip)
        Tooltip(self.vision_btn, probe_tip)

    def _set_busy(self, busy):
        self._busy = busy
        state = "disabled" if busy else "normal"
        for btn in (self.save_btn, self.reset_btn, self.chat_btn, self.vision_btn):
            try:
                btn.configure(state=state)
            except tk.TclError:
                pass

    @staticmethod
    def _apply_model_preset(var, presets):
        matched, value = match_token_preset(presets, var.get())
        if matched:
            var.set("" if value is None else str(value))

    @staticmethod
    def _preview_int(text, min_value, max_value):
        raw = text.strip().replace(",", "")
        if not raw:
            return None, ""
        try:
            number = int(raw)
        except ValueError:
            return None, "必须是整数"
        if number < min_value or number > max_value:
            return None, f"需在 {format_tokens(min_value)}~{format_tokens(max_value)} 之间"
        return number, ""

    def _refresh_limit_note(self, *_args):
        ctx_val, ctx_err = self._preview_int(self.context_var.get(), 1000, 20_000_000)
        out_val, out_err = self._preview_int(self.output_var.get(), 128, 20_000_000)
        errors = []
        if ctx_err:
            errors.append(f"上下文 {ctx_err}")
        if out_err:
            errors.append(f"最大输出 {out_err}")
        if errors:
            self.limit_note_label.configure(
                text="输入提示：" + "；".join(errors) + "（留空表示跟随提供商）",
                style="CardWarn.TLabel",
            )
            return
        ctx_cap = int(self.app.limits.get("maxContext") or 0)
        out_cap = int(self.app.limits.get("maxOutput") or 0)
        text = build_model_limit_preview(ctx_val, out_val, ctx_cap, out_cap)
        if ctx_val is not None and out_val is not None and out_val > ctx_val:
            text += (
                "；最大输出超过上下文窗口，请调低后再保存"
                f"（否则会被压至 {format_tokens(max(1024, ctx_val // 2))}）"
            )
            self.limit_note_label.configure(text=text, style="CardDanger.TLabel")
            return
        self.limit_note_label.configure(text=text, style="CardFaint.TLabel")

    @staticmethod
    def _parse_optional_int(text, name, min_value, max_value):
        value = text.strip().replace(",", "")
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
            ctx = self._parse_optional_int(self.context_var.get(), "上下文 tokens", 1000, 20_000_000)
            out = self._parse_optional_int(self.output_var.get(), "最大输出", 128, 20_000_000)
        except ValueError as exc:
            self.result_label.configure(text=str(exc), fg=DANGER)
            return
        if ctx is not None and out is not None and out > ctx:
            self.result_label.configure(
                text=f"最大输出（{format_tokens(out)}）不能超过上下文窗口（{format_tokens(ctx)}），请调整后再保存。",
                fg=DANGER,
            )
            return
        display_name = self.name_var.get().strip()
        patch: dict[str, Any] = {
            "displayName": display_name,
            "vision": self.vision_var.get(),
            "reasoning": self.reasoning_var.get(),
            "tools": self.tools_var.get(),
        }
        if ctx is not None:
            patch["contextWindow"] = ctx
        if out is not None:
            patch["maxOutput"] = out
        overrides = json.loads(json.dumps(self.connection.get("overrides") or {}))
        overrides[self.model_id] = patch
        self._set_busy(True)
        self.result_label.configure(text="正在保存…", fg=MUTED)

        def ok(_result):
            if not self.closed:
                self.close()
            self.app.after_model_edited(self.model_id, "能力值已保存：" + (display_name or self.model_id))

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
