"""Model selection page: provider header, toolbar, model table and detail panel."""
from __future__ import annotations

import tkinter as tk
from tkinter import ttk
from typing import TYPE_CHECKING, Any, Literal

from .theme import (
    ACCENT_DARK,
    BG,
    CARD,
    FAINT,
    MUTED,
    SUCCESS,
    TEXT,
    WARNING,
    card,
    combo,
    entry,
    font,
    make_check_icons,
    mono,
    px,
    primary_button,
    secondary_button,
    small_button,
)
from .util import format_tokens, time_ago

FILTER_VALUES = [
    ("全部", "all"),
    ("多模态", "vision"),
    ("推理", "reasoning"),
    ("工具", "tools"),
    ("未声明", "missing"),
]
SORT_VALUES = [
    ("按名称", "name"),
    ("按 ID", "id"),
    ("按上下文", "context"),
    ("已选优先", "selected"),
]


class ModelsMixin:
    if TYPE_CHECKING:
        root: Any
        limits: Any
        selection: Any
        _discover_connection_async: Any
        _protocol_label: Any
        _update_targets_footer: Any
        active_connection: Any
        delete_active_provider: Any
        edit_active_provider: Any
        ensure_active_connection: Any
        invalidate_plan: Any
        render_providers: Any
        render_sidebar_summary: Any
        render_targets: Any
        schedule_persist_preferences: Any
        selected_protocols: Any
        selected_total: Any
        show_targets_view: Any
        update_status_summary: Any

    def build_workspace_center(self, parent):
        parent.configure(style="TFrame")
        parent.grid_columnconfigure(0, weight=1)
        parent.grid_rowconfigure(2, weight=1)

        # ---------------- provider header card
        head = card(parent)
        head.grid(row=0, column=0, sticky="ew")
        inner = tk.Frame(head, bg=CARD)
        inner.pack(fill="x", padx=px(14), pady=px(12))
        inner.grid_columnconfigure(0, weight=1)

        top = tk.Frame(inner, bg=CARD)
        top.grid(row=0, column=0, sticky="ew")
        top.grid_columnconfigure(0, weight=1)
        self.provider_name_label = tk.Label(
            top, text="尚未选择提供商", font=font(14, True), bg=CARD, fg=TEXT,
            anchor="w", justify="left", wraplength=px(420),
        )
        self.provider_name_label.grid(row=0, column=0, sticky="w")
        actions = tk.Frame(top, bg=CARD)
        actions.grid(row=0, column=1, sticky="e", padx=(px(10), 0))
        self._provider_actions = actions
        self.provider_discover_btn = secondary_button(actions, "重新发现", self._discover_current_connection)
        self.provider_discover_btn.pack(side="left")
        self.provider_edit_btn = secondary_button(actions, "编辑", self.edit_active_provider)
        self.provider_edit_btn.pack(side="left", padx=(px(6), 0))
        self.provider_delete_btn = ttk.Button(
            actions, text="删除", command=self.delete_active_provider, style="Danger.TButton"
        )
        self.provider_delete_btn.pack(side="left", padx=(px(6), 0))

        meta1 = tk.Frame(inner, bg=CARD)
        meta1.grid(row=1, column=0, sticky="ew", pady=(px(6), 0))
        self.provider_protocol_label = tk.Label(
            meta1, text="", font=font(9, True), bg=CARD, fg=ACCENT_DARK, anchor="w",
        )
        self.provider_protocol_label.pack(side="left")
        self.provider_url_label = tk.Label(
            meta1, text="", font=mono(9), bg=CARD, fg=MUTED,
            anchor="w", justify="left", wraplength=px(560),
        )
        self.provider_url_label.pack(side="left", padx=(px(8), 0))

        meta2 = tk.Frame(inner, bg=CARD)
        meta2.grid(row=2, column=0, sticky="ew", pady=(px(4), 0))
        self.provider_key_label = tk.Label(
            meta2, text="", font=font(9, True), bg=CARD, fg=MUTED, anchor="w",
        )
        self.provider_key_label.pack(side="left")
        self.provider_discovery_label = tk.Label(
            meta2, text="", font=font(9), bg=CARD, fg=MUTED, anchor="w",
        )
        self.provider_discovery_label.pack(side="left", padx=(px(12), 0))
        inner.bind("<Configure>", self._on_provider_head_configure)

        # ---------------- toolbar
        self.model_search_var = tk.StringVar()
        self.model_filter_var = tk.StringVar(value="全部")
        self.model_sort_var = tk.StringVar(value="按名称")

        toolbar = tk.Frame(parent, bg=BG)
        toolbar.grid(row=1, column=0, sticky="ew", pady=(px(10), px(8)))
        toolbar.grid_columnconfigure(1, weight=1)
        tk.Label(toolbar, text="搜索", font=font(9), bg=BG, fg=MUTED).grid(
            row=0, column=0, sticky="w", padx=(0, px(6))
        )
        self.model_search_entry = entry(toolbar, self.model_search_var, width=18)
        self.model_search_entry.grid(row=0, column=1, sticky="ew", padx=(0, px(12)))
        self.model_search_entry.bind("<KeyRelease>", self._on_search_changed)
        tk.Label(toolbar, text="筛选", font=font(9), bg=BG, fg=MUTED).grid(
            row=0, column=2, sticky="w", padx=(0, px(6))
        )
        self.model_filter_combo = combo(toolbar, self.model_filter_var, [x[0] for x in FILTER_VALUES], width=7)
        self.model_filter_combo.grid(row=0, column=3, sticky="w", padx=(0, px(12)))
        self.model_filter_combo.bind("<<ComboboxSelected>>", lambda _e: self.render_models_table(), add="+")
        tk.Label(toolbar, text="排序", font=font(9), bg=BG, fg=MUTED).grid(
            row=0, column=4, sticky="w", padx=(0, px(6))
        )
        self.model_sort_combo = combo(toolbar, self.model_sort_var, [x[0] for x in SORT_VALUES], width=9)
        self.model_sort_combo.grid(row=0, column=5, sticky="w", padx=(0, px(12)))
        self.model_sort_combo.bind("<<ComboboxSelected>>", lambda _e: self.render_models_table(), add="+")
        select_buttons = tk.Frame(toolbar, bg=BG)
        select_buttons.grid(row=0, column=6, sticky="e")
        small_button(select_buttons, "全选", self._select_provider_models).pack(side="left")
        small_button(select_buttons, "取消全选", self._clear_provider_selection).pack(side="left", padx=(px(4), 0))

        # ---------------- model table
        self._check_off, self._check_on = make_check_icons()
        tree_card = card(parent)
        tree_card.grid(row=2, column=0, sticky="nsew")
        tree_card.grid_rowconfigure(0, weight=1)
        tree_card.grid_columnconfigure(0, weight=1)
        columns = ("model", "id", "context", "output", "caps", "source")
        self.models_tree = ttk.Treeview(
            tree_card, columns=columns, show="tree headings", selectmode="browse",
        )
        self.models_tree.configure(cursor="hand2")
        self.models_tree.heading("#0", text="选择", anchor="center")
        self.models_tree.column("#0", width=px(52), minwidth=px(48), anchor="center", stretch=False)
        specs: list[tuple[str, str, int, int, Literal["w", "e", "center"], bool]] = [
            ("model", "模型", 150, 110, "w", True),
            ("id", "模型 ID", 170, 120, "w", True),
            ("context", "上下文", 88, 88, "e", False),
            ("output", "最大输出", 84, 84, "e", False),
            ("caps", "能力", 150, 120, "w", True),
            ("source", "来源", 62, 62, "center", False),
        ]
        for col_id, text, width, min_w, anchor, stretch in specs:
            self.models_tree.heading(col_id, text=text, anchor=anchor)
            self.models_tree.column(
                col_id, width=px(width), minwidth=px(min_w), anchor=anchor, stretch=stretch
            )
        self.models_tree.tag_configure("picked", background="#F0F6FD")
        self.models_tree.grid(row=0, column=0, sticky="nsew")
        vbar = ttk.Scrollbar(tree_card, orient="vertical", command=self.models_tree.yview)
        self.models_tree.configure(yscrollcommand=vbar.set)
        vbar.grid(row=0, column=1, sticky="ns")
        self.models_tree.bind("<Button-1>", self._on_models_tree_click)
        self.models_tree.bind("<Double-1>", self._on_models_tree_double_click)
        self.models_tree.bind("<space>", self._on_models_tree_space)
        self.models_tree.bind("<<TreeviewSelect>>", self._on_model_row_select)
        self.models_empty_label = tk.Label(
            tree_card, text="", font=font(9), bg=CARD, fg=FAINT, justify="center",
        )
        self._models_visible_ids = []
        self._models_row_cache = {}
        self._focused_model_id = None

        # ---------------- detail panel
        detail = card(parent)
        detail.grid(row=3, column=0, sticky="ew", pady=(px(8), 0))
        dinn = tk.Frame(detail, bg=CARD)
        dinn.pack(fill="x", padx=px(14), pady=px(10))
        dinn.grid_columnconfigure(0, weight=1)
        self.detail_name_label = tk.Label(
            dinn, text="模型详情", font=font(10, True), bg=CARD, fg=TEXT, anchor="w",
        )
        self.detail_name_label.grid(row=0, column=0, sticky="w")
        self.detail_info_label = tk.Label(
            dinn, text="", font=font(9), bg=CARD, fg=MUTED, anchor="w", justify="left",
            wraplength=px(600),
        )
        self.detail_info_label.grid(row=1, column=0, sticky="w", pady=(px(3), 0))
        self.detail_edit_btn = secondary_button(dinn, "编辑能力…", self.open_model_dialog, state="disabled")
        self.detail_edit_btn.grid(row=0, column=1, rowspan=2, sticky="e", padx=(px(12), 0))
        dinn.bind(
            "<Configure>",
            lambda e: self.detail_info_label.configure(
                wraplength=max(px(200), e.width - self.detail_edit_btn.winfo_reqwidth() - px(24))
            ),
        )
        self._provider_summary = "选择一个模型查看详情。"

        # ---------------- page footer
        foot = tk.Frame(parent, bg=BG)
        foot.grid(row=4, column=0, sticky="ew", pady=(px(10), 0))
        self.next_targets_btn = primary_button(foot, "下一步：导出目标 →", self.show_targets_view)
        self.next_targets_btn.pack(side="right")

    # ------------------------------------------------------------------ header helpers
    def _on_provider_head_configure(self, event):
        width = max(px(240), event.width)
        actions_w = self._provider_actions.winfo_reqwidth()
        self.provider_name_label.configure(wraplength=max(px(160), width - actions_w - px(20)))
        self.provider_url_label.configure(wraplength=max(px(160), width - px(150)))
        self._wrap_provider_name = width

    # ------------------------------------------------------------------ helpers
    def _context_effective(self, model):
        raw = model.get("contextWindow")
        try:
            raw = int(raw) if raw is not None else None
        except (TypeError, ValueError):
            raw = None
        cap = int(self.limits.get("maxContext") or 0)
        if raw is None:
            return (cap if cap > 0 else None), False
        if cap > 0 and raw > cap:
            return cap, True
        return raw, False

    def _output_effective(self, model):
        raw = model.get("maxOutput")
        try:
            raw = int(raw) if raw is not None else None
        except (TypeError, ValueError):
            raw = None
        cap = int(self.limits.get("maxOutput") or 0)
        if raw is None:
            return (cap if cap > 0 else None), False
        if cap > 0 and raw > cap:
            return cap, True
        return raw, False

    def _caps_text(self, model):
        parts = []
        if model.get("vision") is True:
            parts.append("多模态")
        if model.get("reasoning") is True:
            parts.append("推理")
        if model.get("tools") is True:
            parts.append("工具")
        return " · ".join(parts) if parts else "—"

    def _source_info(self, model):
        if model.get("hasOverrides"):
            return "手动"
        sources = model.get("sources") or {}
        values = list(sources.values()) if isinstance(sources, dict) else []
        if not values:
            return "未提供"
        if "manual" in values:
            return "手动"
        if "provider" in values or "config" in values:
            return "提供商"
        return "未提供"

    def _is_missing(self, model):
        return any(model.get(k) is None for k in ("contextWindow", "maxOutput", "vision", "reasoning", "tools"))

    def _filter_models(self, conn):
        models = [m for m in (conn.get("models") or []) if m.get("type") == "chat"]
        query = self.model_search_var.get().strip().lower()
        if query:
            models = [
                m for m in models
                if query in str(m.get("id", "")).lower() or query in str(m.get("displayName") or "").lower()
            ]
        filter_code = next((code for text, code in FILTER_VALUES if text == self.model_filter_var.get()), "all")
        if filter_code == "vision":
            models = [m for m in models if m.get("vision")]
        elif filter_code == "reasoning":
            models = [m for m in models if m.get("reasoning")]
        elif filter_code == "tools":
            models = [m for m in models if m.get("tools")]
        elif filter_code == "missing":
            models = [m for m in models if self._is_missing(m)]
        sort_code = next((code for text, code in SORT_VALUES if text == self.model_sort_var.get()), "name")
        if sort_code == "id":
            models.sort(key=lambda m: str(m.get("id", "")).lower())
        elif sort_code == "context":
            models.sort(key=lambda m: (-(int(m.get("contextWindow") or 0)), str(m.get("id", ""))))
        elif sort_code == "selected":
            chosen = self.selection.get(conn.get("id")) or set()
            models.sort(
                key=lambda m: (
                    0 if str(m.get("id")) in chosen else 1,
                    str(m.get("displayName") or m.get("id") or "").lower(),
                    str(m.get("id", "")).lower(),
                )
            )
        else:
            models.sort(
                key=lambda m: (
                    str(m.get("displayName") or m.get("id") or "").lower(),
                    str(m.get("id", "")).lower(),
                )
            )
        return models

    def _row_values(self, model):
        ctx_val, ctx_capped = self._context_effective(model)
        ctx_text = format_tokens(ctx_val) + (" ↓" if ctx_capped else "")
        out_val, capped = self._output_effective(model)
        out_text = format_tokens(out_val) + (" ↓" if capped else "")
        return (
            model.get("displayName") or model.get("id") or "",
            model.get("id") or "",
            ctx_text,
            out_text,
            self._caps_text(model),
            self._source_info(model),
        )

    def _row_tags(self, picked):
        return ("picked",) if picked else ()

    def _row_icon(self, picked):
        return self._check_on if picked else self._check_off

    # ------------------------------------------------------------------ header / rendering
    def render_provider_header(self):
        conn = self.active_connection()
        if not conn:
            self.provider_name_label.configure(text="尚未选择提供商")
            self.provider_protocol_label.configure(text="")
            self.provider_url_label.configure(text="添加提供商后在此挑选要导出的模型。")
            self.provider_key_label.configure(text="", fg=MUTED)
            self.provider_discovery_label.configure(text="")
            for btn in (self.provider_discover_btn, self.provider_edit_btn, self.provider_delete_btn):
                btn.configure(state="disabled")
            return
        self.provider_name_label.configure(text=conn.get("label") or conn.get("id") or "")
        self.provider_protocol_label.configure(text=self._protocol_label(conn.get("protocol")))
        self.provider_url_label.configure(text=str(conn.get("baseUrl") or ""))
        if conn.get("hasKey"):
            self.provider_key_label.configure(text="● 已保存密钥", fg=SUCCESS)
        else:
            self.provider_key_label.configure(text="○ 未配置密钥", fg=WARNING)
        last = conn.get("lastDiscovery") or {}
        if last:
            self.provider_discovery_label.configure(
                text=f"上次发现 {last.get('count', 0)} 个模型 · {time_ago(last.get('at'))}"
            )
        else:
            self.provider_discovery_label.configure(text="尚未发现模型")
        for btn in (self.provider_discover_btn, self.provider_edit_btn, self.provider_delete_btn):
            btn.configure(state="normal")

    def render_models(self):
        self.ensure_active_connection()
        self.render_provider_header()
        self.render_models_table()

    def _on_search_changed(self, _event=None):
        if getattr(self, "_search_after_id", None):
            try:
                self.root.after_cancel(self._search_after_id)
            except Exception:
                pass
        self._search_after_id = self.root.after(150, self._run_debounced_search)

    def _run_debounced_search(self):
        self._search_after_id = None
        self.render_models_table()

    def _set_models_empty(self, message):
        if message:
            self.models_empty_label.configure(text=message)
            self.models_empty_label.place(relx=0.5, rely=0.5, anchor="center")
        else:
            self.models_empty_label.place_forget()

    def render_models_table(self):
        self._updating_models = True
        try:
            conn = self.active_connection()
            if not conn:
                for iid in self.models_tree.get_children():
                    self.models_tree.delete(iid)
                self._models_visible_ids = []
                self._models_by_id = {}
                self._models_row_cache.clear()
                self._focused_model_id = None
                self._provider_summary = "尚未添加提供商。"
                self._set_models_empty("在左侧添加提供商后，这里会显示可用的模型。")
                self._reset_detail_bar()
                return
            all_chat = [m for m in (conn.get("models") or []) if m.get("type") == "chat"]
            visible = self._filter_models(conn)
            self._models_by_id = {str(m.get("id")): m for m in (conn.get("models") or [])}
            chosen = self.selection.get(conn.get("id")) or set()
            desired_ids = [str(m.get("id")) for m in visible]
            desired_set = set(desired_ids)
            target_id = self.selected_detail_id if self.selected_detail_id in desired_ids else (
                desired_ids[0] if desired_ids else None
            )
            self._focused_model_id = target_id
            existing = list(self.models_tree.get_children())
            for iid in existing:
                if iid not in desired_set:
                    self.models_tree.delete(iid)
                    self._models_row_cache.pop(iid, None)
            for index, model in enumerate(visible):
                mid = str(model.get("id"))
                is_selected = mid in chosen
                values = self._row_values(model)
                tags = self._row_tags(is_selected)
                cached = self._models_row_cache.get(mid)
                if self.models_tree.exists(mid):
                    if cached != (values, tags, is_selected):
                        self.models_tree.item(
                            mid, text="", image=self._row_icon(is_selected), values=values, tags=tags
                        )
                        self._models_row_cache[mid] = (values, tags, is_selected)
                    try:
                        if self.models_tree.index(mid) != index:
                            self.models_tree.move(mid, "", index)
                    except tk.TclError:
                        pass
                else:
                    self.models_tree.insert(
                        "", index, iid=mid, text="", image=self._row_icon(is_selected),
                        values=values, tags=tags,
                    )
                    self._models_row_cache[mid] = (values, tags, is_selected)
            self._models_visible_ids = desired_ids

            if not all_chat:
                self._provider_summary = "尚未发现模型。"
            elif not visible:
                self._provider_summary = "当前筛选没有匹配的模型。"
            else:
                self._provider_summary = "选择一个模型查看详情。"
            if not visible:
                if not all_chat:
                    empty = "还没有模型，点击上方「重新发现」获取模型列表。"
                else:
                    empty = "没有匹配的模型，调整搜索或筛选条件。"
                self._set_models_empty(empty)
                self.selected_detail_id = None
                self._focused_model_id = None
                self._reset_detail_bar()
                return
            self._set_models_empty("")
            if target_id is not None and self.models_tree.exists(target_id):
                self.models_tree.selection_set(target_id)
                self.models_tree.see(target_id)
                self._updating_models = False
                self.selected_detail_id = target_id
                self.populate_detail(target_id)
                self._updating_models = True
        finally:
            self._updating_models = False

    def _update_model_row(self, model_id):
        model = self._models_by_id.get(str(model_id))
        conn = self.active_connection()
        if not model or not conn:
            return
        chosen = self.selection.get(conn.get("id")) or set()
        key = str(model_id)
        if self.models_tree.exists(key):
            is_selected = key in chosen
            values = self._row_values(model)
            tags = self._row_tags(is_selected)
            if self._models_row_cache.get(key) != (values, tags, is_selected):
                self.models_tree.item(
                    key, text="", image=self._row_icon(is_selected), values=values, tags=tags
                )
                self._models_row_cache[key] = (values, tags, is_selected)

    def _on_models_tree_click(self, event):
        region = self.models_tree.identify_region(event.x, event.y)
        if region not in ("cell", "tree"):
            return None
        row = self.models_tree.identify_row(event.y)
        if not row:
            return None
        col = self.models_tree.identify_column(event.x)
        if col == "#0":
            self.selected_detail_id = row
            self._focused_model_id = row
            try:
                self.models_tree.selection_set(row)
                self.models_tree.focus(row)
            except tk.TclError:
                pass
            self.toggle_model(row)
            self.populate_detail(row)
            return "break"
        return None

    def _on_models_tree_double_click(self, event):
        region = self.models_tree.identify_region(event.x, event.y)
        if region not in ("cell", "tree"):
            return None
        col = self.models_tree.identify_column(event.x)
        if col == "#0":
            return None
        row = self.models_tree.identify_row(event.y)
        if row:
            self.selected_detail_id = row
            self.open_model_dialog()
        return "break"

    def _on_models_tree_space(self, _event=None):
        sel = self.models_tree.selection()
        if not sel or not self.selection:
            return "break"
        row = sel[0]
        self.selected_detail_id = row
        self.toggle_model(row)
        self.populate_detail(row)
        return "break"

    def _on_model_row_select(self, _event=None):
        if self._updating_models:
            return
        sel = self.models_tree.selection()
        if sel:
            self.selected_detail_id = sel[0]
            self._focused_model_id = sel[0]
            self.populate_detail(sel[0])

    def toggle_model(self, model_id):
        conn = self.active_connection()
        if not conn:
            return
        selected_before = self.selected_total()
        protocols_before = frozenset(self.selected_protocols())
        model_id = str(model_id)
        chosen = self.selection.setdefault(conn.get("id"), set())
        if model_id in chosen:
            chosen.discard(model_id)
        else:
            chosen.add(model_id)
        if not chosen:
            self.selection.pop(conn.get("id"), None)
        self.invalidate_plan()
        self.schedule_persist_preferences()
        self._update_model_row(model_id)
        self.render_providers()
        selected_after = self.selected_total()
        protocols_after = frozenset(self.selected_protocols())
        if (
            selected_before == 0
            or selected_after == 0
            or protocols_before != protocols_after
        ):
            self.render_targets()
        else:
            self._update_targets_footer()
        self.render_sidebar_summary()
        self.update_status_summary()

    def _select_provider_models(self):
        conn = self.active_connection()
        if not conn:
            return
        model_ids = [
            str(m.get("id")) for m in (conn.get("models") or []) if m.get("type") == "chat"
        ]
        if not model_ids:
            return
        chosen = self.selection.setdefault(conn.get("id"), set())
        chosen.update(model_ids)
        self.invalidate_plan()
        self.schedule_persist_preferences()
        self.render_models_table()
        self.render_providers()
        self.render_targets()
        self.render_sidebar_summary()
        self.update_status_summary()

    def _clear_provider_selection(self):
        conn = self.active_connection()
        if not conn:
            return
        cid = conn.get("id")
        if not self.selection.get(cid):
            return
        self.selection.pop(cid, None)
        self.invalidate_plan()
        self.schedule_persist_preferences()
        self.render_models_table()
        self.render_providers()
        self.render_targets()
        self.render_sidebar_summary()
        self.update_status_summary()

    def _discover_current_connection(self):
        conn = self.active_connection()
        if conn:
            self._discover_connection_async(conn.get("id"))

    # ------------------------------------------------------------------ detail panel
    def _reset_detail_bar(self):
        self.selected_detail_id = None
        self._focused_model_id = None
        self.detail_name_label.configure(text="模型详情")
        self.detail_info_label.configure(text=self._provider_summary, fg=MUTED)
        self.detail_edit_btn.configure(state="disabled")

    def populate_detail(self, model_id):
        if self._updating_detail:
            return
        self._updating_detail = True
        try:
            conn = self.active_connection()
            model = None
            if conn:
                model = next(
                    (m for m in (conn.get("models") or []) if str(m.get("id")) == str(model_id)), None
                )
            if not model:
                self._reset_detail_bar()
                return
            self.selected_detail_id = str(model_id)
            name = str(model.get("displayName") or model.get("id") or "")
            mid = str(model.get("id") or "")
            title = name if (not mid or mid == name) else f"{name}  ·  {mid}"
            ctx_val, ctx_capped = self._context_effective(model)
            out_val, capped = self._output_effective(model)
            parts = [
                f"上下文 {format_tokens(ctx_val)}" + (" ↓" if ctx_capped else ""),
                f"最大输出 {format_tokens(out_val)}" + (" ↓" if capped else ""),
            ]
            caps = self._caps_text(model)
            if caps != "—":
                parts.append(caps)
            warnings = model.get("warnings") or []
            if warnings:
                parts.append("⚠ " + str(warnings[0]))
            self.detail_name_label.configure(text=title)
            self.detail_info_label.configure(
                text=" · ".join(parts), fg=WARNING if warnings else MUTED
            )
            self.detail_edit_btn.configure(state="normal")
        finally:
            self._updating_detail = False

    def open_model_dialog(self):
        conn = self.active_connection()
        model_id = self.selected_detail_id
        if not conn or not model_id:
            return
        model = next((m for m in (conn.get("models") or []) if str(m.get("id")) == str(model_id)), None)
        if not model:
            return
        from .dialogs import ModelDialog

        ModelDialog(self, conn, model)
