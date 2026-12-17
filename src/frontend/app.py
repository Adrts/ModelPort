"""ModelPort native desktop workbench (Tkinter, stdlib only)."""
from __future__ import annotations

import json
import os
import threading
import tkinter as tk
from pathlib import Path
from tkinter import messagebox, ttk

import theme
from theme import (
    ACCENT,
    ACCENT_DARK,
    ACCENT_SOFT,
    BG,
    BORDER,
    CARD,
    DANGER,
    FAINT,
    MUTED,
    SIDEBAR,
    SIDEBAR_ACTIVE,
    SIDEBAR_BORDER,
    SIDEBAR_MUTED,
    SIDEBAR_TEXT,
    TEXT,
    WARNING,
    badge,
    card,
    configure_styles,
    font,
    label,
    mono,
    px,
)
from backend import ApiError
from page_models import ModelsMixin
from page_review import ReviewMixin
from page_targets import TargetsMixin
from palette import CommandPaletteDialog, open_palette

PROTOCOL_FALLBACK_LABELS = {
    "openai-chat": "OpenAI Chat Completions",
    "openai-responses": "OpenAI Responses",
    "anthropic": "Anthropic Messages",
}
PROTOCOL_FALLBACK_SHORT = {
    "openai-chat": "Chat",
    "openai-responses": "Responses",
    "anthropic": "Anthropic",
}


def normalize_limits(raw) -> dict:
    raw = raw if isinstance(raw, dict) else {}
    try:
        max_out = int(raw.get("maxOutput") or 0)
    except (TypeError, ValueError):
        max_out = 0
    max_out = max(0, min(max_out, 20_000_000))
    try:
        max_ctx = int(raw.get("maxContext") or 0)
    except (TypeError, ValueError):
        max_ctx = 0
    max_ctx = max(0, min(max_ctx, 20_000_000))
    return {
        "maxOutput": max_out,
        "maxContext": max_ctx,
        "contextMode": "window" if raw.get("contextMode") == "window" else "input",
        "contextIncludesOutput": raw.get("contextIncludesOutput", True) is not False,
    }


class MainApp(ModelsMixin, TargetsMixin, ReviewMixin):
    def __init__(self, root: tk.Tk, backend):
        self.root = root
        self.backend = backend
        self.api = backend.api
        self._closing = False
        self._search_after_id = None

        self.state = {}
        self.app_info = {}
        self.connections = []
        self.targets = []
        self.protocols = []
        self.backups = {"count": 0, "latest": None}
        self.config_info = {}

        self.selection = {}
        self.target_options = {}
        self.limits = normalize_limits({})
        self.reasoning_mode = "on"
        self.capability_modes = {"vision": "follow", "tools": "on"}
        self.active_connection_id = None
        self.plan = None
        self.active_file_id = None
        self.plan_applied = False
        self.applied_results = None
        self.view_mode = "diff"
        self.preferences_initialized = False
        self.persist_after_id = None
        self.persist_in_flight = False
        self.persist_pending = False
        self.persist_error_shown = False
        self.mode = "workspace"
        self.creating_plan = False
        self._flash_job = None
        self._flash_active = False
        self._models_by_id = {}
        self.selected_detail_id = None
        self._updating_models = False
        self._updating_targets = False
        self._updating_limits = False
        self._updating_detail = False
        self._updating_providers = False
        self._preview_view = None
        self._comm_ok = True

        self.ui_prefs_path = self._ui_prefs_path()
        self.ui_prefs = self._load_ui_prefs()
        if self.ui_prefs.get("reasoningMode") in ("follow", "on", "off"):
            self.reasoning_mode = self.ui_prefs["reasoningMode"]
        caps = self.ui_prefs.get("capabilityModes")
        if isinstance(caps, dict):
            for key in ("vision", "tools"):
                if caps.get(key) in ("follow", "on", "off"):
                    self.capability_modes[key] = caps[key]

        theme.init_scale(root)
        configure_styles(root)
        self._configure_window()
        self._build_layout()
        self._build_menu()
        self._bind_shortcuts()
        root.protocol("WM_DELETE_WINDOW", self.on_close)
        root.after(60, self.initial_load)

    # ------------------------------------------------------------------ window / prefs
    def _ui_prefs_path(self) -> Path:
        appdata = os.environ.get("APPDATA")
        if appdata:
            base = Path(appdata) / "ModelPort"
        else:
            base = Path.home() / ".config" / "modelport"
        return base / "ui.json"

    def _load_ui_prefs(self) -> dict:
        try:
            return json.loads(self.ui_prefs_path.read_text(encoding="utf-8"))
        except Exception:
            return {}

    def save_ui_prefs(self):
        try:
            self.ui_prefs_path.parent.mkdir(parents=True, exist_ok=True)
            data = {
                "reasoningMode": self.reasoning_mode,
                "capabilityModes": dict(self.capability_modes),
            }
            self.ui_prefs_path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
        except Exception:
            pass

    def _configure_window(self):
        self.root.title("ModelPort · 模型港")
        self.root.configure(bg=BG)
        work_left, work_top, work_w, work_h = theme.work_area(self.root)
        width = min(px(1080), work_w - px(64))
        height = min(px(700), work_h - px(72))
        width = max(px(700), min(width, work_w - px(16)))
        height = max(px(500), min(height, work_h - px(16)))
        self.root.minsize(min(px(900), width), min(px(540), height))
        x = work_left + max(0, (work_w - width) // 2)
        y = work_top + max(0, (work_h - height) // 2)
        self.root.geometry(f"{width}x{height}+{x}+{y}")
        # 立即提交尺寸与位置，避免随后构建布局/菜单时窗口停留在加载窗口的旧位置。
        self.root.update_idletasks()
        icon_path = Path(__file__).resolve().parent / "icon.png"
        if icon_path.is_file():
            try:
                self._icon = tk.PhotoImage(file=str(icon_path))
                self.root.iconphoto(True, self._icon)
            except Exception:
                pass

    # ------------------------------------------------------------------ layout
    def _build_layout(self):
        status = tk.Frame(self.root, bg=CARD, height=px(28), highlightbackground=BORDER, highlightthickness=1)
        status.pack(side="bottom", fill="x")
        status.pack_propagate(False)
        self.status_frame = status
        self.status_dot = tk.Label(status, text="●", font=font(8), bg=CARD, fg=ACCENT)
        self.status_dot.pack(side="left", padx=(px(12), px(4)))
        self.app_mode_label = tk.Label(
            status,
            text="通信正常",
            font=font(8),
            bg=CARD,
            fg=MUTED,
        )
        self.app_mode_label.pack(side="left")
        tk.Frame(status, bg=BORDER, width=1, height=px(14)).pack(side="left", padx=px(10))
        self.status_text = tk.Label(status, text="正在连接本地服务…", font=font(8), bg=CARD, fg=MUTED, anchor="w")
        self.status_text.pack(side="left", fill="x", expand=True)
        self.sync_label = tk.Label(status, text="● 已同步", font=font(8), bg=CARD, fg=ACCENT)
        self.sync_label.pack(side="right", padx=(px(12), px(12)))
        tk.Label(
            status, text="Ctrl+K 命令  ·  Ctrl+1/2 切换  ·  Ctrl+Enter 应用",
            font=font(8), bg=CARD, fg=FAINT,
        ).pack(side="right", padx=(0, px(8)))
        tk.Frame(status, bg=BORDER, width=1, height=px(14)).pack(side="right", padx=px(6))

        body = tk.Frame(self.root, bg=BG)
        body.pack(side="top", fill="both", expand=True)
        body.grid_rowconfigure(0, weight=1)
        body.grid_columnconfigure(0, weight=0)
        body.grid_columnconfigure(1, weight=1)

        sidebar = tk.Frame(body, bg=SIDEBAR, width=px(218))
        sidebar.grid(row=0, column=0, sticky="ns")
        sidebar.grid_propagate(False)
        self._build_sidebar(sidebar)

        self.content = tk.Frame(body, bg=BG)
        self.content.grid(row=0, column=1, sticky="nsew")
        self.content.grid_rowconfigure(0, weight=1)
        self.content.grid_columnconfigure(0, weight=1)

        # ---------------- workspace view (center + target dock)
        self.workbench = tk.Frame(self.content, bg=BG)
        self.workbench.grid_rowconfigure(0, weight=1)
        self.workbench.grid_columnconfigure(0, weight=1)
        self.workbench.grid_columnconfigure(1, weight=0, minsize=px(310))
        self.workbench.grid(row=0, column=0, sticky="nsew")

        self.workspace_center = tk.Frame(self.workbench, bg=BG)
        self.workspace_center.grid(row=0, column=0, sticky="nsew")
        self.build_workspace_center(self.workspace_center)

        self.targets_dock = tk.Frame(
            self.workbench, bg=CARD, highlightbackground=BORDER, highlightthickness=1, width=px(310),
        )
        self.targets_dock.grid(row=0, column=1, sticky="nsew")
        self.targets_dock.grid_propagate(False)
        self.build_targets_dock(self.targets_dock)

    def _build_sidebar(self, sidebar):
        brand = tk.Frame(sidebar, bg=SIDEBAR)
        brand.pack(fill="x", padx=px(16), pady=(px(16), px(10)))
        logo = tk.Canvas(brand, width=px(34), height=px(34), bg=SIDEBAR, highlightthickness=0)
        logo.create_oval(px(2), px(2), px(32), px(32), fill=ACCENT_DARK, outline="")
        logo.create_arc(px(7), px(7), px(27), px(27), start=40, extent=140, style="arc", outline="#BFDBFE", width=px(2))
        logo.create_arc(px(7), px(7), px(27), px(27), start=220, extent=140, style="arc", outline="#93C5FD", width=px(2))
        logo.pack(side="left")
        brand_text = tk.Frame(brand, bg=SIDEBAR)
        brand_text.pack(side="left", padx=(px(9), 0))
        tk.Label(brand_text, text="ModelPort", font=font(13, True), bg=SIDEBAR, fg=TEXT, anchor="w").pack(anchor="w")
        tk.Label(brand_text, text="模型港 · 桌面工作台", font=font(8), bg=SIDEBAR, fg=SIDEBAR_MUTED, anchor="w").pack(anchor="w")

        actions = tk.Frame(sidebar, bg=SIDEBAR)
        actions.pack(fill="x", padx=px(14), pady=(px(2), px(12)))
        add_btn = tk.Button(
            actions, text="＋  添加提供商", command=self.action_new_connection,
            font=font(9, True), bg=ACCENT, fg="#FFFFFF", activebackground=ACCENT_DARK,
            activeforeground="#FFFFFF", relief="flat", bd=0, cursor="hand2",
            padx=px(10), pady=px(6),
        )
        add_btn.pack(side="left", fill="x", expand=True)
        import_btn = tk.Button(
            actions, text="导入", command=self.open_import_dialog,
            font=font(9), bg="#EEF2F7", fg=TEXT, activebackground="#E2E8F0",
            activeforeground=TEXT, relief="flat", bd=0, cursor="hand2",
            padx=px(11), pady=px(6), highlightthickness=1, highlightbackground=BORDER,
        )
        import_btn.pack(side="left", padx=(px(6), 0))

        section = tk.Frame(sidebar, bg=SIDEBAR)
        section.pack(fill="x", padx=px(16), pady=(0, px(4)))
        tk.Label(section, text="提供商", font=font(8, True), bg=SIDEBAR, fg=SIDEBAR_MUTED).pack(side="left")
        self.provider_count_label = tk.Label(section, text="0", font=mono(8), bg=SIDEBAR, fg=SIDEBAR_MUTED)
        self.provider_count_label.pack(side="right")

        tree_wrap = tk.Frame(sidebar, bg=SIDEBAR)
        tree_wrap.pack(fill="both", expand=True, padx=px(10))
        self.provider_tree_wrap = tree_wrap
        self.providers_tree = ttk.Treeview(
            tree_wrap, columns=("name", "meta"), show="", selectmode="browse", style="Sidebar.Treeview",
        )
        self.providers_tree.column("name", width=px(104), minwidth=px(64), stretch=True, anchor="w")
        self.providers_tree.column("meta", width=px(44), minwidth=px(36), stretch=False, anchor="e")
        self.providers_tree.pack(side="left", fill="both", expand=True)
        pvbar = ttk.Scrollbar(tree_wrap, orient="vertical", command=self.providers_tree.yview)
        self.providers_tree.configure(yscrollcommand=pvbar.set)
        pvbar.pack(side="right", fill="y")
        self.providers_tree.bind("<<TreeviewSelect>>", self._on_provider_tree_select)
        self.providers_tree.bind("<Button-3>", self._show_provider_context)
        self.providers_tree.bind("<Double-1>", lambda _e: self.edit_active_provider())
        self.providers_empty_label = tk.Label(
            tree_wrap, text="还没有提供商\n点击上方「添加提供商」开始", font=font(8), bg=SIDEBAR,
            fg=SIDEBAR_MUTED, justify="center",
        )
        self.provider_menu = tk.Menu(self.root, tearoff=0)
        self.provider_menu.add_command(label="编辑…", command=self.edit_active_provider)
        self.provider_menu.add_command(label="重新发现模型", command=self._discover_active_provider)
        self.provider_menu.add_separator()
        self.provider_menu.add_command(label="删除", command=self.delete_active_provider)

        footer = tk.Frame(sidebar, bg=SIDEBAR)
        footer.pack(side="bottom", fill="x", padx=px(16), pady=(px(8), px(12)))
        self.version_label = tk.Label(footer, text="v0.1.2", font=mono(8), bg=SIDEBAR, fg=SIDEBAR_MUTED)
        self.version_label.pack(side="left")
        tk.Label(footer, text="Ctrl+K 命令", font=font(8), bg=SIDEBAR, fg=FAINT).pack(side="right")

        summary = tk.Frame(sidebar, bg="#F5F8FC", highlightbackground=BORDER, highlightthickness=1)
        summary.pack(side="bottom", fill="x", padx=px(12), pady=(px(8), px(4)))
        inner = tk.Frame(summary, bg="#F5F8FC")
        inner.pack(fill="x", padx=px(12), pady=px(10))
        tk.Label(inner, text="当前配置", font=font(8), bg="#F5F8FC", fg=MUTED).pack(anchor="w")
        metrics = tk.Frame(inner, bg="#F5F8FC")
        metrics.pack(fill="x", pady=(px(6), 0))
        for key, text in [("providers", "提供商"), ("models", "已选模型"), ("targets", "写入目标")]:
            col = tk.Frame(metrics, bg="#F5F8FC")
            col.pack(side="left", fill="x", expand=True)
            value = tk.Label(col, text="0", font=mono(12, True), bg="#F5F8FC", fg=TEXT)
            value.pack(anchor="w")
            tk.Label(col, text=text, font=font(7), bg="#F5F8FC", fg=MUTED).pack(anchor="w")
            setattr(self, f"side_{key}_label", value)

    def _build_menu(self):
        menubar = tk.Menu(self.root)
        file_menu = tk.Menu(menubar, tearoff=0)
        file_menu.add_command(label="添加提供商…", accelerator="Ctrl+N", command=self.action_new_connection)
        file_menu.add_command(label="导入现有配置…", accelerator="Ctrl+I", command=self.open_import_dialog)
        file_menu.add_separator()
        file_menu.add_command(label="内部配置…", command=self.open_config_dialog)
        file_menu.add_command(label="配置备份…", command=self.open_backups_dialog)
        file_menu.add_separator()
        file_menu.add_command(label="退出", command=self.on_close)
        menubar.add_cascade(label="文件", menu=file_menu)

        edit_menu = tk.Menu(menubar, tearoff=0)
        edit_menu.add_command(label="编辑当前提供商…", command=self.edit_active_provider)
        edit_menu.add_command(label="重新发现当前提供商", accelerator="F5", command=self.action_refresh)
        edit_menu.add_command(label="删除当前提供商", command=self.delete_active_provider)
        menubar.add_cascade(label="编辑", menu=edit_menu)

        view_menu = tk.Menu(menubar, tearoff=0)
        view_menu.add_command(label="模型工作区", accelerator="Ctrl+1", command=self.show_workspace_view)
        view_menu.add_command(label="预览与应用", accelerator="Ctrl+2", command=self.action_open_preview)
        menubar.add_cascade(label="视图", menu=view_menu)

        action_menu = tk.Menu(menubar, tearoff=0)
        action_menu.add_command(label="导出限制与目标选项…", command=self.open_target_options_dialog)
        action_menu.add_command(label="生成配置预览", command=self.action_open_preview)
        action_menu.add_command(label="应用配置", accelerator="Ctrl+Enter", command=self.action_apply)
        menubar.add_cascade(label="操作", menu=action_menu)

        help_menu = tk.Menu(menubar, tearoff=0)
        help_menu.add_command(label="命令面板", accelerator="Ctrl+K", command=self.open_command_palette)
        help_menu.add_command(label="快捷键与关于", command=self.open_shortcuts_dialog)
        menubar.add_cascade(label="帮助", menu=help_menu)
        self.root.configure(menu=menubar)

    def _bind_shortcuts(self):
        self.root.bind("<Control-k>", lambda _e: self._shortcut(self.open_command_palette))
        self.root.bind("<Control-n>", lambda _e: self._shortcut(self.action_new_connection))
        self.root.bind("<Control-i>", lambda _e: self._shortcut(self.open_import_dialog))
        self.root.bind("<F5>", lambda _e: self._shortcut(self.action_refresh))
        self.root.bind("<Control-Return>", lambda _e: self._shortcut(self.action_apply))
        self.root.bind("<Control-Key-1>", lambda _e: self._shortcut(self.show_workspace_view))
        self.root.bind("<Control-Key-2>", lambda _e: self._shortcut(self.action_open_preview))

    def _shortcut(self, func):
        func()
        return "break"

    # ------------------------------------------------------------------ async helpers
    def run_async(self, work, on_ok, on_err=None):
        def worker():
            try:
                result = work()
            except Exception as exc:  # noqa: BLE001
                transport = isinstance(exc, ApiError) and exc.status is None
                try:
                    self.root.after(0, lambda e=exc, t=transport: self._async_error(e, t, on_err))
                except tk.TclError:
                    pass
            else:
                try:
                    self.root.after(0, lambda r=result: self._async_ok(r, on_ok))
                except tk.TclError:
                    pass

        threading.Thread(target=worker, daemon=True).start()

    def _async_ok(self, result, callback):
        if not self._comm_ok:
            self.set_comm_status(True)
        self._safe_call(callback, result)

    def _async_error(self, exc, transport, callback):
        if transport:
            self.set_comm_status(False)
        self._safe_call(callback or self._default_async_error, exc)

    def set_comm_status(self, ok):
        self._comm_ok = bool(ok)
        try:
            self.status_dot.configure(fg=ACCENT if ok else DANGER)
            self.app_mode_label.configure(
                text="通信正常" if ok else "通信异常",
                fg=MUTED if ok else DANGER,
            )
        except tk.TclError:
            pass

    def _safe_call(self, callback, arg):
        if self._closing:
            return
        try:
            if callback:
                callback(arg)
        except tk.TclError:
            pass
        except Exception as exc:  # noqa: BLE001
            self.show_error("操作失败", str(exc))

    def _default_async_error(self, exc):
        self.show_error("操作失败", str(exc))

    def show_error(self, title, message, parent=None):
        messagebox.showerror(title, str(message), parent=parent or self.root)

    def _busy_button(self, button, busy, text=None):
        if button is None:
            return
        try:
            if not button.winfo_exists():
                return
            if busy:
                if not hasattr(button, "_orig_text"):
                    button._orig_text = button.cget("text")
                button.configure(state="disabled", text=text or button._orig_text)
            else:
                button.configure(state="normal", text=getattr(button, "_orig_text", button.cget("text")))
        except tk.TclError:
            pass

    # ------------------------------------------------------------------ status
    def set_sync_status(self, status, message=""):
        if status == "saving":
            self.sync_label.configure(text="● 保存中…", fg=WARNING)
        elif status == "error":
            self.sync_label.configure(text="● 保存失败", fg=DANGER)
        else:
            self.sync_label.configure(text="● 已同步", fg=ACCENT)

    def flash_status(self, message, error=False, hold=4.0):
        if self._flash_job:
            try:
                self.root.after_cancel(self._flash_job)
            except Exception:
                pass
        self._flash_active = True
        self.status_text.configure(text=message, fg=DANGER if error else ACCENT_DARK)
        self._flash_job = self.root.after(int(hold * 1000), self._end_flash)

    def _end_flash(self):
        self._flash_active = False
        self._flash_job = None
        self.update_status_summary()

    def update_status_summary(self):
        if self._flash_active:
            return
        selected = self.selected_total()
        enabled_targets = sum(1 for t in self.targets if self.target_effective(t))
        if not self.connections:
            text = "还没有提供商，先在左侧添加或导入一个模型服务。"
        elif self.mode == "preview":
            text = f"预览与应用 · {selected} 个已选模型 · {enabled_targets} 个写入目标"
        else:
            text = f"{len(self.connections)} 个提供商 · {selected} 个已选模型 · {enabled_targets} 个写入目标"
        self.status_text.configure(text=text, fg=MUTED)

    # ------------------------------------------------------------------ state helpers
    def _ingest_state(self, data):
        self.state = data or {}
        self.app_info = self.state.get("app") or {}
        self.connections = sorted(
            self.state.get("connections") or [],
            key=lambda c: (str(c.get("label", "")).lower(), str(c.get("id", ""))),
        )
        self.targets = self.state.get("targets") or []
        self.protocols = self.state.get("protocols") or []
        self.backups = self.state.get("backups") or {"count": 0, "latest": None}
        self.config_info = self.state.get("config") or {}

    def apply_server_preferences(self, prefs):
        prefs = prefs if isinstance(prefs, dict) else {}
        raw_sel = prefs.get("selection") if isinstance(prefs.get("selection"), dict) else {}
        sel = {}
        for conn in self.connections:
            cid = conn.get("id")
            ids = raw_sel.get(conn.get("providerId")) or raw_sel.get(cid) or []
            valid = {m.get("id") for m in (conn.get("models") or []) if m.get("type") == "chat"}
            chosen = {str(i) for i in ids if isinstance(i, str) and i in valid}
            if chosen:
                sel[cid] = chosen
        self.selection = sel
        raw_agents = prefs.get("agents") if isinstance(prefs.get("agents"), dict) else {}
        options = {}
        for target in self.targets:
            tid = target.get("id")
            defaults = dict(target.get("defaults") or {})
            saved = raw_agents.get(tid) if isinstance(raw_agents.get(tid), dict) else {}
            if isinstance(saved.get("enabled"), bool):
                defaults["enabled"] = saved["enabled"]
            if saved.get("keyMode"):
                defaults["keyMode"] = saved["keyMode"]
            if isinstance(saved.get("configPath"), str):
                defaults["configPath"] = saved["configPath"]
            options[tid] = defaults
        self.target_options = options
        self.limits = normalize_limits(prefs.get("limits"))
        self.preferences_initialized = True

    def build_preferences_payload(self) -> dict:
        selection = {}
        for cid, ids in self.selection.items():
            conn = self.connection_by_id(cid)
            if conn and ids:
                selection[conn.get("providerId") or cid] = sorted(ids)
        agents = {}
        for target in self.targets:
            tid = target.get("id")
            opts = self.options_for(tid)
            agents[tid] = {
                "enabled": bool(opts.get("enabled", True)),
                "keyMode": opts.get("keyMode") or (target.get("defaults") or {}).get("keyMode") or "literal",
                "configPath": str(opts.get("configPath") or "").strip(),
            }
        return {"selection": selection, "agents": agents, "limits": dict(self.limits)}

    def schedule_persist_preferences(self, delay=350):
        if not self.preferences_initialized:
            return
        if self.persist_after_id:
            try:
                self.root.after_cancel(self.persist_after_id)
            except Exception:
                pass
        self.persist_after_id = self.root.after(delay, self._persist_preferences_async)

    def _persist_preferences_async(self):
        self.persist_after_id = None
        if not self.preferences_initialized or self._closing:
            return
        if self.persist_in_flight:
            self.persist_pending = True
            return
        self.persist_in_flight = True
        payload = self.build_preferences_payload()
        self.set_sync_status("saving")
        self.run_async(
            lambda: self.api.put("/api/preferences", payload),
            self._pref_saved,
            self._pref_failed,
        )

    def _pref_saved(self, _result):
        self.persist_in_flight = False
        self.set_sync_status("saved")
        if self.persist_pending:
            self.persist_pending = False
            self.schedule_persist_preferences(10)

    def _pref_failed(self, exc):
        self.persist_in_flight = False
        self.set_sync_status("error")
        if not self.persist_error_shown:
            self.persist_error_shown = True
            self.flash_status(f"偏好保存失败：{exc}", True, hold=6)

    def connection_by_id(self, cid):
        for conn in self.connections:
            if conn.get("id") == cid:
                return conn
        return None

    def selected_models(self):
        result = []
        for conn in self.connections:
            chosen = self.selection.get(conn.get("id"))
            if not chosen:
                continue
            for model in conn.get("models") or []:
                if model.get("id") in chosen and model.get("type") == "chat":
                    result.append((conn, model))
        return result

    def selected_total(self):
        return len(self.selected_models())

    def selected_protocols(self):
        return {conn.get("protocol") for conn, _m in self.selected_models() if conn.get("protocol")}

    def ensure_active_connection(self):
        if self.active_connection_id and self.connection_by_id(self.active_connection_id):
            return
        with_models = [c for c in self.connections if c.get("models")]
        chosen = with_models[0] if with_models else (self.connections[0] if self.connections else None)
        self.active_connection_id = chosen.get("id") if chosen else None

    def active_connection(self):
        self.ensure_active_connection()
        return self.connection_by_id(self.active_connection_id)

    def prune_selection(self):
        valid = {}
        for conn in self.connections:
            valid[conn.get("id")] = {m.get("id") for m in (conn.get("models") or []) if m.get("type") == "chat"}
        for cid in list(self.selection.keys()):
            if cid not in valid:
                del self.selection[cid]
                continue
            chosen = self.selection[cid] & valid[cid]
            if chosen:
                self.selection[cid] = chosen
            else:
                del self.selection[cid]

    def options_for(self, tid):
        options = self.target_options.get(tid)
        if not isinstance(options, dict):
            target = next((t for t in self.targets if t.get("id") == tid), None)
            options = dict(target.get("defaults") or {}) if target else {}
            self.target_options[tid] = options
        return options

    def target_compat(self, target):
        protocols = self.selected_protocols()
        compatible_list = set(target.get("compatibleProtocols") or [])
        matched = [p for p in protocols if p in compatible_list]
        skipped = [p for p in protocols if p not in compatible_list]
        return (bool(matched) and bool(protocols), skipped)

    def target_effective(self, target):
        options = self.options_for(target.get("id"))
        compatible, _skipped = self.target_compat(target)
        return bool(options.get("enabled", True)) and compatible and self.selected_total() > 0

    def protocol_meta(self, protocol):
        for item in self.protocols:
            if item.get("id") == protocol:
                return item
        return {
            "id": protocol,
            "label": PROTOCOL_FALLBACK_LABELS.get(protocol, protocol),
            "short": PROTOCOL_FALLBACK_SHORT.get(protocol, protocol),
            "hint": "",
        }

    def _protocol_short(self, protocol):
        meta = self.protocol_meta(protocol)
        return str(meta.get("short") or PROTOCOL_FALLBACK_SHORT.get(protocol, protocol))

    # ------------------------------------------------------------------ refresh / async loading
    def initial_load(self):
        self.flash_status("正在加载本地配置…", hold=30)

        def done(_data):
            self._end_flash()
            self.update_status_summary()

        self.refresh_state_async(render=True, apply_preferences=True, on_done=done, on_error=self._initial_failed)

    def _initial_failed(self, exc):
        self._end_flash()
        self.status_text.configure(text=f"无法加载：{exc}", fg=DANGER)
        self.show_error("ModelPort 无法启动", str(exc))

    def refresh_state_async(self, render=True, apply_preferences=False, on_done=None, on_error=None):
        def work():
            return self.api.get("/api/state")

        def ok(data):
            self._ingest_state(data)
            if not self.preferences_initialized or apply_preferences:
                self.apply_server_preferences(self.state.get("preferences") or {})
            self.prune_selection()
            self.ensure_active_connection()
            if render:
                self.render_all()
            if on_done:
                on_done(data)

        def fail(exc):
            if on_error:
                on_error(exc)
            else:
                self.show_error("刷新失败", str(exc))
                self.flash_status(str(exc), True)

        self.run_async(work, ok, fail)

    def after_config_changed(self, message):
        self.preferences_initialized = False
        self.plan = None
        self.plan_applied = False
        self.applied_results = None
        self.active_file_id = None
        self.show_workspace_view()

        def done(_data):
            self.render_all()
            self.flash_status(message, hold=5)

        self.refresh_state_async(render=True, apply_preferences=True, on_done=done)

    def after_import(self, result):
        imported = result.get("imported") or []
        skipped = result.get("skipped") or []
        self.plan = None
        self.plan_applied = False
        self.applied_results = None
        self.active_file_id = None
        self.show_workspace_view()

        def done(_data):
            if imported:
                self.active_connection_id = imported[0].get("id")
                self.ensure_active_connection()
                self.selected_detail_id = None
                self.render_all()
                self.flash_status(f"导入了 {len(imported)} 个提供商", hold=5)
            else:
                self.render_all()
                reason = skipped[0].get("reason") if skipped else "没有新的提供商可导入"
                self.flash_status(reason, True, hold=6)

        self.refresh_state_async(render=False, on_done=done)

    def after_backup_restored(self, backup):
        self.plan = None
        self.plan_applied = False
        self.applied_results = None
        self.active_file_id = None
        self.show_workspace_view()

        def done(_data):
            self.render_all()
            self.flash_status("备份已恢复：" + str(backup.get("targetName") or ""), hold=5)

        self.refresh_state_async(render=False, on_done=done)

    def after_backups_cleared(self, result):
        def done(_data):
            self.render_all()
            self.flash_status(f"已清空 {result.get('removed', '')} 个备份", hold=5)

        self.refresh_state_async(render=False, on_done=done)

    def after_provider_saved(self, conn, editing, discover_result, discover_error):
        cid = conn.get("id")
        self.active_connection_id = cid
        self.selected_detail_id = None
        if self.mode == "preview":
            self.show_workspace_view()
        self.invalidate_plan()

        def done(_data):
            self.active_connection_id = cid
            self.ensure_active_connection()
            self.render_all()
            if discover_error:
                self.flash_status("已保存，但发现模型失败：" + discover_error, True, hold=7)
                self.show_error("发现模型失败", "连接已保存，但发现模型失败：\n" + discover_error)
            elif discover_result:
                count = discover_result.get("count", 0)
                warnings = discover_result.get("warnings") or []
                msg = f"发现 {count} 个模型"
                if warnings:
                    msg += "；" + str(warnings[0])
                self.flash_status(msg, error=bool(warnings), hold=6)
            else:
                self.flash_status("连接已更新" if editing else "连接已保存", hold=4)

        self.refresh_state_async(render=False, on_done=done)

    # ------------------------------------------------------------------ views / navigation
    def render_all(self):
        self.ensure_active_connection()
        self.render_providers()
        self.render_models()
        self.render_targets()
        if self.mode == "preview" and self._preview_view is not None:
            self.render_review()
        self.render_sidebar_summary()
        version = self.app_info.get("version") or "0.1.2"
        self.version_label.configure(text=f"v{version}")
        self.root.title(f"ModelPort · 模型港  v{version}")
        self.update_status_summary()

    def render_sidebar_summary(self):
        selected = self.selected_total()
        enabled_targets = sum(1 for t in self.targets if self.target_effective(t))
        self.side_providers_label.configure(text=str(len(self.connections)))
        self.side_models_label.configure(text=str(selected))
        self.side_targets_label.configure(text=str(enabled_targets))
        self.provider_count_label.configure(text=str(len(self.connections)))
        self.update_status_summary()

    def render_providers(self):
        self.ensure_active_connection()
        self._updating_providers = True
        try:
            desired = []
            values_by_id = {}
            for conn in self.connections:
                cid = conn.get("id")
                desired.append(cid)
                chat_count = len([m for m in (conn.get("models") or []) if m.get("type") == "chat"])
                selected = len(self.selection.get(cid) or ())
                meta = f"{selected}/{chat_count}" if selected else str(chat_count)
                values_by_id[cid] = ((conn.get("label") or cid, meta),)
            existing = list(self.providers_tree.get_children())
            cache = getattr(self, "_provider_row_cache", None)
            if cache is None:
                cache = self._provider_row_cache = {}
            for iid in existing:
                if iid not in values_by_id:
                    self.providers_tree.delete(iid)
                    cache.pop(iid, None)
            for index, cid in enumerate(desired):
                values = values_by_id[cid][0]
                if self.providers_tree.exists(cid):
                    if cache.get(cid) != values:
                        self.providers_tree.item(cid, values=values)
                        cache[cid] = values
                    try:
                        if self.providers_tree.index(cid) != index:
                            self.providers_tree.move(cid, "", index)
                    except tk.TclError:
                        pass
                else:
                    self.providers_tree.insert("", index, iid=cid, values=values)
                    cache[cid] = values
            active = self.active_connection_id
            if active and self.providers_tree.exists(active):
                if tuple(self.providers_tree.selection()) != (active,):
                    self.providers_tree.selection_set(active)
                    self.providers_tree.see(active)
            elif not self.connections:
                try:
                    self.providers_tree.selection_remove(self.providers_tree.selection())
                except tk.TclError:
                    pass
            if self.connections:
                self.providers_empty_label.place_forget()
            else:
                self.providers_empty_label.place(relx=0.5, rely=0.35, anchor="center")
        finally:
            self._updating_providers = False

    def _on_provider_tree_select(self, _event=None):
        if self._updating_providers:
            return
        sel = self.providers_tree.selection()
        if not sel:
            return
        self.select_provider(sel[0])

    def select_provider(self, cid):
        if not self.connection_by_id(cid):
            return
        changed = cid != self.active_connection_id
        self.active_connection_id = cid
        if changed:
            self.selected_detail_id = None
        if self.mode == "preview":
            self.show_workspace_view()
        self.render_provider_header()
        self.render_models_table()
        if self.providers_tree.exists(cid) and tuple(self.providers_tree.selection()) != (cid,):
            self._updating_providers = True
            try:
                self.providers_tree.selection_set(cid)
                self.providers_tree.see(cid)
            finally:
                self._updating_providers = False
        self.render_sidebar_summary()

    def _show_provider_context(self, event):
        row = self.providers_tree.identify_row(event.y)
        if not row:
            return
        if tuple(self.providers_tree.selection()) != (row,):
            self.providers_tree.selection_set(row)
            self.select_provider(row)
        try:
            self.provider_menu.tk_popup(event.x_root, event.y_root)
        finally:
            self.provider_menu.grab_release()

    def show_workspace_view(self):
        if self._preview_view is not None and self._preview_view.winfo_manager():
            self._preview_view.grid_remove()
        if not self.workbench.winfo_manager():
            self.workbench.grid(row=0, column=0, sticky="nsew")
        self.mode = "workspace"
        self.render_sidebar_summary()

    def show_preview_view(self):
        if self._preview_view is None:
            self._preview_view = tk.Frame(self.content, bg=BG)
            self._preview_view.grid_columnconfigure(0, weight=1)
            self.build_preview_workspace(self._preview_view)
        self.workbench.grid_remove()
        self._preview_view.grid(row=0, column=0, sticky="nsew")
        self.mode = "preview"
        self.render_review()
        self.render_sidebar_summary()

    def action_open_preview(self):
        if self.plan is not None:
            self.show_preview_view()
        elif self.selected_total() == 0:
            self.flash_status("先在模型工作区选择至少一个模型。", True)
        else:
            self.create_plan_async(None)

    def navigate(self, page):
        if page == "review":
            self.action_open_preview()
        else:
            self.show_workspace_view()

    def invalidate_plan(self):
        if self.plan is not None or self.applied_results is not None or self.plan_applied:
            self.plan = None
            self.plan_applied = False
            self.applied_results = None
            self.active_file_id = None
            if self.mode == "preview":
                self.show_workspace_view()
        if self.mode == "preview" and self._preview_view is not None and self.plan is None:
            self.render_review()

    # ------------------------------------------------------------------ provider actions
    def action_new_connection(self):
        from dialogs import ProviderDialog

        ProviderDialog(self)

    def add_provider_dialog(self):
        self.action_new_connection()

    def edit_active_provider(self):
        conn = self.active_connection()
        if not conn:
            self.flash_status("先选择一个提供商。", True)
            return
        from dialogs import ProviderDialog

        ProviderDialog(self, conn)

    def _discover_active_provider(self):
        conn = self.active_connection()
        if conn:
            self._discover_connection_async(conn.get("id"))

    def delete_active_provider(self):
        conn = self.active_connection()
        if not conn:
            self.flash_status("先选择一个提供商。", True)
            return
        ok = messagebox.askyesno(
            "删除提供商？",
            f"将从 ModelPort 中移除「{conn.get('label')}」及其本机保存的 Key。\n不会修改任何智能体配置文件。",
            parent=self.root,
        )
        if not ok:
            return
        cid = conn.get("id")
        label_text = conn.get("label") or cid

        def work():
            return self.api.delete(f"/api/connections/{cid}", {})

        def ok_cb(_result):
            if self.active_connection_id == cid:
                self.active_connection_id = None
            self.selected_detail_id = None
            if self.mode == "preview":
                self.show_workspace_view()
            self.invalidate_plan()
            self.flash_status("正在删除连接…", hold=20)

            def done(_data):
                self.ensure_active_connection()
                self.render_all()
                self.flash_status("已删除连接：" + str(label_text), hold=4)

            self.refresh_state_async(render=False, on_done=done)

        self.run_async(work, ok_cb, lambda exc: self.show_error("删除失败", str(exc)))

    def _discover_connection_async(self, cid, from_menu=False):
        if not cid:
            return
        self.flash_status("正在发现模型…", hold=30)
        self._busy_button(self.provider_discover_btn, True, "发现中…")

        def work():
            return self.api.post(f"/api/connections/{cid}/discover", {})

        def ok(result):
            self._busy_button(self.provider_discover_btn, False)
            self.active_connection_id = cid

            def done(_data):
                self.active_connection_id = cid
                self.show_workspace_view()
                self.render_all()
                count = result.get("count", 0)
                warnings = result.get("warnings") or []
                msg = f"发现 {count} 个模型"
                if warnings:
                    msg += "；" + str(warnings[0])
                self.flash_status(msg, error=bool(warnings), hold=6)

            self.refresh_state_async(render=False, on_done=done)

        def fail(exc):
            self._busy_button(self.provider_discover_btn, False)
            self.flash_status("发现失败：" + str(exc), True, hold=6)
            self.show_error("发现失败", str(exc))

        self.run_async(work, ok, fail)

    # ------------------------------------------------------------------ menu actions
    def action_refresh(self):
        self.flash_status("正在刷新状态…", hold=8)
        conn = self.active_connection()

        def after_refresh(_data):
            if conn and conn.get("id"):
                self._discover_connection_async(conn.get("id"), from_menu=True)
            else:
                self.render_all()
                self.flash_status("状态已刷新", hold=3)

        self.refresh_state_async(render=True, on_done=after_refresh)

    def action_apply(self):
        if self.mode == "preview" and self.plan and not self.plan_applied:
            self.apply_plan_async()
        else:
            self.flash_status("先生成配置预览，再应用配置。", True)

    def open_target_options_dialog(self):
        from dialogs import ExportOptionsDialog

        ExportOptionsDialog(self)

    def handle_options_changed(self, refresh_models=False):
        self.invalidate_plan()
        self.schedule_persist_preferences()
        self.render_targets()
        if refresh_models:
            self.render_models_table()
        self.render_sidebar_summary()
        self.update_status_summary()

    def after_model_edited(self, model_id, message):
        self.selected_detail_id = model_id
        self.invalidate_plan()

        def done(_data):
            self.selected_detail_id = model_id
            self.render_all()
            self.flash_status(message, hold=4)

        self.refresh_state_async(render=False, on_done=done)

    def open_config_dialog(self):
        from dialogs import ConfigDialog

        ConfigDialog(self)

    def open_import_dialog(self):
        from dialogs import ImportDialog

        ImportDialog(self)

    def open_backups_dialog(self):
        from dialogs import BackupsDialog

        BackupsDialog(self)

    def open_reveal_dialog(self, title, subtitle, content):
        from dialogs import RevealDialog

        RevealDialog(self, title, subtitle, content)

    def open_shortcuts_dialog(self):
        from dialogs import ShortcutsDialog

        ShortcutsDialog(self, self.app_info)

    def open_command_palette(self):
        open_palette(self, CommandPaletteDialog)

    # ------------------------------------------------------------------ shutdown
    def on_close(self):
        if self._closing:
            return
        self._closing = True
        if self._flash_job:
            try:
                self.root.after_cancel(self._flash_job)
            except Exception:
                pass
        if self.persist_after_id:
            try:
                self.root.after_cancel(self.persist_after_id)
            except Exception:
                pass
        if self._search_after_id:
            try:
                self.root.after_cancel(self._search_after_id)
            except Exception:
                pass
        self.save_ui_prefs()
        try:
            self.backend.close()
        except Exception:
            pass
        try:
            self.root.destroy()
        except Exception:
            pass
