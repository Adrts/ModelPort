"""Desktop command palette (Ctrl+K)."""
from __future__ import annotations

import tkinter as tk

from theme import ACCENT, ACCENT_SOFT, BG, BORDER, CARD, FAINT, MUTED, TEXT, font, mono, px


class CommandPaletteDialog:
    def __init__(self, app):
        self.app = app
        self.top = tk.Toplevel(app.root)
        self.top.title("命令面板")
        self.top.configure(bg=CARD)
        self.top.transient(app.root)
        width, height = px(620), px(430)
        try:
            ax = app.root.winfo_rootx()
            ay = app.root.winfo_rooty()
            aw = app.root.winfo_width()
            ah = app.root.winfo_height()
            x = ax + max(0, (aw - width) // 2)
            y = ay + max(px(70), (ah - height) // 3)
            self.top.geometry(f"{width}x{height}+{x}+{y}")
        except Exception:
            self.top.geometry(f"{width}x{height}")
        self.top.minsize(px(480), px(300))
        self.top.protocol("WM_DELETE_WINDOW", self.close)
        self.top.bind("<Escape>", lambda _e: self.close())

        self.commands = self._collect_commands()
        self.filtered = list(self.commands)

        wrap = tk.Frame(self.top, bg=BORDER)
        wrap.pack(fill="both", expand=True, padx=1, pady=1)
        inner = tk.Frame(wrap, bg=CARD)
        inner.pack(fill="both", expand=True)

        search_row = tk.Frame(inner, bg=CARD)
        search_row.pack(fill="x", padx=px(14), pady=(px(12), px(8)))
        tk.Label(search_row, text="⌘", font=mono(12, True), bg=CARD, fg=ACCENT).pack(side="left", padx=(0, px(8)))
        self.query_var = tk.StringVar()
        self.entry = tk.Entry(
            search_row, textvariable=self.query_var, font=font(12), bg=CARD, fg=TEXT,
            insertbackground=TEXT, relief="flat", highlightthickness=0, bd=0,
        )
        self.entry.pack(side="left", fill="x", expand=True)
        tk.Label(search_row, text="Esc 关闭", font=font(8), bg=CARD, fg=FAINT).pack(side="right")
        tk.Frame(inner, bg=BORDER, height=1).pack(fill="x")

        list_wrap = tk.Frame(inner, bg=CARD)
        list_wrap.pack(fill="both", expand=True, padx=px(8), pady=px(8))
        self.listbox = tk.Listbox(
            list_wrap, font=font(10), bg=CARD, fg=TEXT, selectbackground=ACCENT_SOFT,
            selectforeground=TEXT, activestyle="none", relief="flat", highlightthickness=0,
            bd=0, exportselection=False,
        )
        scroll = tk.Scrollbar(list_wrap, orient="vertical", command=self.listbox.yview)
        self.listbox.configure(yscrollcommand=scroll.set)
        scroll.pack(side="right", fill="y")
        self.listbox.pack(side="left", fill="both", expand=True)

        tk.Frame(inner, bg=BORDER, height=1).pack(fill="x")
        self.status_label = tk.Label(
            inner, text="↑↓ 选择 · Enter 执行", font=font(8), bg="#F7F9FB", fg=MUTED, anchor="w",
        )
        self.status_label.pack(fill="x", padx=px(14), pady=px(6))

        self.query_var.trace_add("write", lambda *_a: self._refresh())
        self.entry.bind("<Down>", self._move_down)
        self.entry.bind("<Up>", self._move_up)
        self.entry.bind("<Return>", self._execute_selected)
        self.listbox.bind("<Double-Button-1>", self._execute_selected)
        self._refresh()

    def _collect_commands(self):
        app = self.app
        commands = [
            ("模型工作区", "模型与导出目标", "Ctrl+1", app.show_workspace_view, "工作区 models 导航"),
            ("预览与应用", "检查差异并写入", "Ctrl+2", app.action_open_preview, "预览 review 导航"),
            ("添加提供商", "接入新的模型服务", "Ctrl+N", app.action_new_connection, "连接 新建 provider 提供商"),
            ("导入现有配置", "扫描本机已有配置", "Ctrl+I", app.open_import_dialog, "导入 import"),
            ("编辑内部配置", "modelport.json", "", app.open_config_dialog, "配置 内部 json"),
            ("查看配置备份", "恢复历史版本", "", app.open_backups_dialog, "备份 backup 恢复"),
            ("刷新并重新发现", "读取状态并刷新当前提供商模型", "F5", app.action_refresh, "刷新 refresh"),
            ("应用配置", "将当前预览写入目标文件", "Ctrl+Enter", app.action_apply, "应用 写入 apply"),
            ("快捷键与关于", "ModelPort 信息", "", app.open_shortcuts_dialog, "帮助 关于 shortcuts"),
        ]
        for conn in app.connections:
            cid = conn.get("id")

            def choose(c=cid):
                app.select_provider(c)

            commands.append(
                (
                    f"切换到提供商 · {conn.get('label') or cid}",
                    f"{len(conn.get('models') or [])} 个模型",
                    "",
                    choose,
                    "提供商 provider 切换 " + str(conn.get("label") or cid),
                )
            )
        return commands

    def _refresh(self):
        query = self.query_var.get().strip().lower()
        if query:
            self.filtered = [
                cmd for cmd in self.commands
                if query in (cmd[0] + " " + cmd[1] + " " + cmd[4]).lower()
            ]
        else:
            self.filtered = list(self.commands)
        self.listbox.delete(0, "end")
        for title, sub, shortcut, _func, _kw in self.filtered:
            text = f"  {title}"
            if shortcut:
                text += f"    {shortcut}"
            elif sub:
                text += f"    · {sub}"
            self.listbox.insert("end", text)
        if self.filtered:
            self.listbox.selection_set(0)
            self.listbox.activate(0)
            self.status_label.configure(text=f"{len(self.filtered)} 条命令 · ↑↓ 选择 · Enter 执行")
        else:
            self.status_label.configure(text="没有匹配的命令")

    def _move(self, delta):
        if not self.filtered:
            return "break"
        current = self.listbox.curselection()
        idx = (current[0] + delta) % len(self.filtered) if current else 0
        self.listbox.selection_clear(0, "end")
        self.listbox.selection_set(idx)
        self.listbox.see(idx)
        return "break"

    def _move_down(self, _event=None):
        return self._move(1)

    def _move_up(self, _event=None):
        return self._move(-1)

    def _execute_selected(self, _event=None):
        idx = self.listbox.curselection()
        if not idx or idx[0] >= len(self.filtered):
            return "break"
        cmd = self.filtered[idx[0]]
        self.close()
        try:
            cmd[3]()
        except Exception as exc:  # noqa: BLE001
            self.app.show_error("命令执行失败", str(exc))
        return "break"

    def show(self):
        try:
            self.top.lift()
            self.top.focus_force()
            self.entry.focus_set()
            self.top.grab_set()
        except tk.TclError:
            pass

    def close(self):
        try:
            self.top.grab_release()
        except tk.TclError:
            pass
        try:
            self.top.destroy()
        except tk.TclError:
            pass


def open_palette(app, dialog_cls):
    existing = getattr(app, "_palette_dialog", None)
    if existing is not None:
        try:
            if existing.top.winfo_exists():
                existing.close()
        except Exception:
            pass
    dialog = dialog_cls(app)
    app._palette_dialog = dialog
    dialog.show()
    return dialog
