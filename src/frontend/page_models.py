"""Center workspace: provider header, model table and inline model detail."""
from __future__ import annotations

import json
import tkinter as tk
from tkinter import ttk

from theme import (
    ACCENT,
    ACCENT_DARK,
    ACCENT_SOFT,
    BG,
    BLUE,
    BLUE_SOFT,
    BORDER,
    CARD,
    DANGER,
    DANGER_SOFT,
    FAINT,
    MUTED,
    TEXT,
    WARNING,
    WARNING_SOFT,
    badge,
    card,
    combo,
    entry,
    font,
    label,
    mono,
    primary_button,
    px,
    secondary_button,
    small_button,
)
from util import format_tokens, time_ago

FILTER_VALUES = [
    ("全部", "all"),
    ("多模态", "vision"),
    ("推理", "reasoning"),
    ("工具", "tools"),
    ("未声明", "missing"),
]
SORT_VALUES = [
    ("按名称", "name"),
    ("按上下文", "context"),
    ("已选优先", "selected"),
]


class ModelsMixin:
    def build_workspace_center(self, parent):
        parent.configure(bg=BG)
        parent.grid_columnconfigure(0, weight=1)
        parent.grid_rowconfigure(3, weight=1)

        # ---------------- provider header
        head = tk.Frame(parent, bg=BG)
        head.grid(row=0, column=0, sticky="ew", padx=px(22), pady=(px(14), px(8)))
        head.grid_columnconfigure(0, weight=1)
        self._provider_head = head
        self._provider_head_stacked = None
        hleft = tk.Frame(head, bg=BG)
        hleft.grid(row=0, column=0, sticky="ew")
        hleft.grid_columnconfigure(0, weight=1)
        self._provider_head_left = hleft
        self.provider_name_label = tk.Label(
            hleft, text="尚未选择提供商", font=font(15, True), bg=BG, fg=TEXT,
            anchor="w", justify="left", wraplength=px(280),
        )
        self.provider_name_label.grid(row=0, column=0, sticky="w")
        meta_row = tk.Frame(hleft, bg=BG)
        meta_row.grid(row=1, column=0, sticky="ew", pady=(px(4), 0))
        meta_row.grid_columnconfigure(1, weight=1)
        self.provider_protocol_label = badge(meta_row, "", ACCENT_SOFT, ACCENT_DARK, size=8)
        self.provider_protocol_label.grid(row=0, column=0, sticky="w")
        self.provider_url_label = tk.Label(
            meta_row, text="", font=mono(9), bg=BG, fg=MUTED,
            anchor="w", justify="left", wraplength=px(220),
        )
        self.provider_url_label.grid(row=0, column=1, sticky="w", padx=(px(8), 0))
        meta2 = tk.Frame(hleft, bg=BG)
        meta2.grid(row=2, column=0, sticky="ew", pady=(px(3), 0))
        self.provider_key_label = badge(meta2, "", BG, FAINT, size=8)
        self.provider_key_label.grid(row=0, column=0, sticky="w")
        self.provider_discovery_label = tk.Label(
            meta2, text="", font=font(8), bg=BG, fg=FAINT,
            anchor="w", justify="left", wraplength=px(220),
        )
        self.provider_discovery_label.grid(row=0, column=1, sticky="w", padx=(px(8), 0))

        hactions = tk.Frame(head, bg=BG)
        hactions.grid(row=0, column=1, sticky="ne", padx=(px(12), 0))
        self._provider_actions = hactions
        self.provider_discover_btn = secondary_button(hactions, "重新发现", self._discover_current_connection)
        self.provider_discover_btn.pack(side="left")
        self.provider_edit_btn = secondary_button(hactions, "编辑", self.edit_active_provider)
        self.provider_edit_btn.pack(side="left", padx=(px(6), 0))
        self.provider_delete_btn = ttk.Button(hactions, text="删除", command=self.delete_active_provider, style="Danger.TButton")
        self.provider_delete_btn.pack(side="left", padx=(px(6), 0))
        hleft.bind("<Configure>", self._on_provider_head_left_configure)
        head.bind("<Configure>", self._on_provider_head_configure)

        # ---------------- toolbar
        self.model_search_var = tk.StringVar()
        self.model_filter_var = tk.StringVar(value="全部")
        self.model_sort_var = tk.StringVar(value="按名称")

        toolbar = tk.Frame(parent, bg=BG)
        toolbar.grid(row=1, column=0, sticky="ew", padx=px(22), pady=(0, px(6)))
        toolbar.grid_columnconfigure(0, weight=1)
        top_row = tk.Frame(toolbar, bg=BG)
        top_row.grid(row=0, column=0, sticky="ew")
        top_row.grid_columnconfigure(0, weight=1)
        search_box = tk.Frame(top_row, bg=CARD, highlightbackground=BORDER, highlightthickness=1)
        search_box.grid(row=0, column=0, sticky="ew", padx=(0, px(6)))
        tk.Label(search_box, text="⌕", font=font(10), bg=CARD, fg=FAINT).pack(side="left", padx=(px(8), px(2)))
        self.model_search_entry = entry(search_box, self.model_search_var, width=8, style="Search.TEntry")
        self.model_search_entry.pack(side="left", fill="x", expand=True, padx=(0, px(6)))
        self.model_search_entry.bind("<KeyRelease>", self._on_search_changed)
        select_buttons = tk.Frame(top_row, bg=BG)
        select_buttons.grid(row=0, column=1, sticky="e")
        small_button(select_buttons, "全选", self._select_provider_models).pack(side="left")
        small_button(select_buttons, "全不选", self._clear_provider_selection).pack(side="left", padx=(px(4), 0))
        bottom_row = tk.Frame(toolbar, bg=BG)
        bottom_row.grid(row=1, column=0, sticky="ew", pady=(px(4), 0))
        self.model_filter_combo = combo(bottom_row, self.model_filter_var, [x[0] for x in FILTER_VALUES], width=7)
        self.model_filter_combo.pack(side="left")
        self.model_filter_combo.bind("<<ComboboxSelected>>", lambda _e: self.render_models_table())
        self.model_sort_combo = combo(bottom_row, self.model_sort_var, [x[0] for x in SORT_VALUES], width=7)
        self.model_sort_combo.pack(side="left", padx=(px(6), 0))
        self.model_sort_combo.bind("<<ComboboxSelected>>", lambda _e: self.render_models_table())

        info_row = tk.Frame(parent, bg=BG)
        info_row.grid(row=2, column=0, sticky="ew", padx=px(22), pady=(0, px(5)))
        self.detail_edit_btn = secondary_button(info_row, "编辑能力…", self.open_model_dialog, state="disabled")
        self.detail_edit_btn.pack(side="right")
        self.detail_info_label = label(info_row, "", 8, MUTED, bg=BG, wraplength=px(300))
        self.detail_info_label.pack(side="left", fill="x", expand=True, padx=(0, px(6)))
        info_row.bind(
            "<Configure>",
            lambda e: self.detail_info_label.configure(
                wraplength=max(px(120), e.width - self.detail_edit_btn.winfo_reqwidth() - px(12))
            ),
        )
        self._provider_summary = "选择一个模型后可编辑能力与测试"

        # ---------------- model table
        tree_card = card(parent)
        tree_card.grid(row=3, column=0, sticky="nsew", padx=px(22), pady=(0, px(8)))
        tree_card.grid_rowconfigure(0, weight=1)
        tree_card.grid_columnconfigure(0, weight=1)
        columns = ("select", "model", "id", "context", "output", "caps", "source")
        self.models_tree = ttk.Treeview(tree_card, columns=columns, show="headings", selectmode="browse")
        headings = [
            ("select", "选", 38, "center"),
            ("model", "模型", 152, "w"),
            ("id", "模型 ID", 200, "w"),
            ("context", "上下文", 82, "e"),
            ("output", "最大输出", 84, "e"),
            ("caps", "能力", 162, "w"),
            ("source", "来源", 58, "center"),
        ]
        self._model_col_mins = {}
        self._model_col_order = []
        for col_id, text, width, anchor in headings:
            min_w = px(width)
            self._model_col_mins[col_id] = min_w
            self._model_col_order.append(col_id)
            self.models_tree.heading(col_id, text=text, anchor=anchor)
            self.models_tree.column(col_id, width=min_w, minwidth=min_w, anchor=anchor, stretch=False)
        self._model_col_weights = {
            "select": 0.0, "model": 0.9, "id": 1.2, "context": 0.35,
            "output": 0.35, "caps": 0.9, "source": 0.3,
        }
        self._model_widths = dict(self._model_col_mins)
        self._model_fit_after_id = None
        self._last_tree_event_width = None
        self.models_tree.tag_configure("picked", background=ACCENT_SOFT)
        self.models_tree.tag_configure("current", background="#CFE0F7", foreground=TEXT)
        self._focused_model_id = None
        self.models_tree.grid(row=0, column=0, sticky="nsew")
        self.models_tree.bind("<Configure>", self._on_models_tree_configure)
        vbar = ttk.Scrollbar(tree_card, orient="vertical", command=self.models_tree.yview)
        self.models_tree.configure(yscrollcommand=vbar.set)
        vbar.grid(row=0, column=1, sticky="ns")
        hbar = ttk.Scrollbar(tree_card, orient="horizontal", command=self.models_tree.xview)
        self.models_tree.configure(xscrollcommand=hbar.set)
        hbar.grid(row=1, column=0, sticky="ew")
        self.models_tree.bind("<Button-1>", self._on_models_tree_click)
        self.models_tree.bind("<Double-1>", lambda _e: self.open_model_dialog())
        self.models_tree.bind("<<TreeviewSelect>>", self._on_model_row_select)
        self.models_empty_label = tk.Label(
            tree_card, text="", font=font(9), bg=CARD, fg=FAINT, justify="center",
        )
        self._models_visible_ids = []
        self._models_row_cache = {}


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
        if sort_code == "context":
            models.sort(key=lambda m: (-(int(m.get("contextWindow") or 0)), str(m.get("id", ""))))
        elif sort_code == "selected":
            chosen = self.selection.get(conn.get("id")) or set()
            models.sort(key=lambda m: (0 if str(m.get("id")) in chosen else 1, str(m.get("id", ""))))
        else:
            models.sort(key=lambda m: str(m.get("id", "")).lower())
        return models

    def _row_values(self, model, selected):
        ctx_val, ctx_capped = self._context_effective(model)
        ctx_text = format_tokens(ctx_val) + (" ↓" if ctx_capped else "")
        out_val, capped = self._output_effective(model)
        out_text = format_tokens(out_val) + (" ↓" if capped else "")
        return (
            "☑" if selected else "☐",
            model.get("displayName") or model.get("id") or "",
            model.get("id") or "",
            ctx_text,
            out_text,
            self._caps_text(model),
            self._source_info(model),
        )

    def _on_models_tree_configure(self, event):
        width = event.width - 2
        if width <= 1 or width == self._last_tree_event_width:
            return
        self._last_tree_event_width = width
        if self._model_fit_after_id:
            try:
                self.root.after_cancel(self._model_fit_after_id)
            except Exception:
                pass
        self._model_fit_after_id = self.root.after(80, self._apply_model_column_widths)

    def _apply_model_column_widths(self):
        self._model_fit_after_id = None
        try:
            width = self.models_tree.winfo_width() - 2
        except tk.TclError:
            return
        if width <= 1:
            return
        total_min = sum(self._model_col_mins.values())
        if width <= total_min:
            desired = dict(self._model_col_mins)
        else:
            extra = width - total_min
            weight_sum = sum(self._model_col_weights.values()) or 1.0
            desired = {}
            for col in self._model_col_order:
                w = self._model_col_weights.get(col, 0.0)
                desired[col] = self._model_col_mins[col] + int(extra * w / weight_sum)
            remainder = width - sum(desired.values())
            desired["id"] = desired["id"] + max(0, remainder)
        if desired == self._model_widths:
            return
        for col, value in desired.items():
            self.models_tree.column(col, width=value, minwidth=self._model_col_mins[col], stretch=False)
        self._model_widths = desired

    # ------------------------------------------------------------------ header / rendering
    def _on_provider_head_configure(self, event):
        actions = getattr(self, "_provider_actions", None)
        if actions is None:
            return
        stacked = event.width < actions.winfo_reqwidth() + px(240)
        if stacked == self._provider_head_stacked:
            return
        self._provider_head_stacked = stacked
        if stacked:
            actions.grid_configure(row=1, column=0, columnspan=2, sticky="w", padx=0, pady=(px(6), 0))
        else:
            actions.grid_configure(
                row=0, column=1, columnspan=1, sticky="ne", padx=(px(12), 0), pady=0
            )

    def _on_provider_head_left_configure(self, event):
        if not hasattr(self, "provider_name_label"):
            return
        wrap = max(px(120), event.width)
        self.provider_name_label.configure(wraplength=wrap)
        proto_w = (
            self.provider_protocol_label.winfo_reqwidth()
            if self.provider_protocol_label.winfo_ismapped()
            else 0
        )
        self.provider_url_label.configure(wraplength=max(px(90), event.width - proto_w - px(12)))
        key_w = (
            self.provider_key_label.winfo_reqwidth()
            if self.provider_key_label.winfo_ismapped()
            else 0
        )
        self.provider_discovery_label.configure(wraplength=max(px(90), event.width - key_w - px(12)))

    def render_provider_header(self):
        conn = self.active_connection()
        if not conn:
            self.provider_name_label.configure(text="尚未选择提供商")
            self.provider_protocol_label.grid_remove()
            self.provider_url_label.configure(text="先在左侧添加或导入一个提供商")
            self.provider_key_label.grid_remove()
            self.provider_discovery_label.configure(text="")
            for btn in (self.provider_discover_btn, self.provider_edit_btn, self.provider_delete_btn):
                btn.configure(state="disabled")
            return
        self.provider_name_label.configure(text=conn.get("label") or conn.get("id") or "")
        meta = self.protocol_meta(conn.get("protocol"))
        self.provider_protocol_label.configure(
            text=str(meta.get("label") or self._protocol_short(conn.get("protocol")))
        )
        if not self.provider_protocol_label.winfo_ismapped():
            self.provider_protocol_label.grid()
        self.provider_url_label.configure(text=str(conn.get("baseUrl") or ""))
        if conn.get("hasKey"):
            self.provider_key_label.configure(text="已保存密钥", bg=ACCENT_SOFT, fg=ACCENT_DARK)
        else:
            self.provider_key_label.configure(text="未配置密钥", bg=WARNING_SOFT, fg=WARNING)
        if not self.provider_key_label.winfo_ismapped():
            self.provider_key_label.grid()
        last = conn.get("lastDiscovery") or {}
        if last:
            self.provider_discovery_label.configure(
                text=f"{last.get('count', 0)} 个模型 · {time_ago(last.get('at'))}"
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
            self.models_empty_label.place(relx=0.5, rely=0.48, anchor="center")
        else:
            self.models_empty_label.place_forget()

    def _row_tags(self, model_id, picked):
        if str(model_id) == self._focused_model_id:
            return ("current",)
        return ("picked",) if picked else ()

    def _focus_model(self, model_id):
        mid = str(model_id)
        old = self._focused_model_id
        if old == mid:
            return
        self._focused_model_id = mid
        if old:
            self._update_model_row(old)
        self._update_model_row(mid)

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
                self._provider_summary = "还没有提供商，先在左侧添加或导入。"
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
                values = self._row_values(model, mid in chosen)
                tags = self._row_tags(mid, mid in chosen)
                cached = self._models_row_cache.get(mid)
                if self.models_tree.exists(mid):
                    if cached != (values, tags):
                        self.models_tree.item(mid, values=values, tags=tags)
                        self._models_row_cache[mid] = (values, tags)
                    try:
                        if self.models_tree.index(mid) != index:
                            self.models_tree.move(mid, "", index)
                    except tk.TclError:
                        pass
                else:
                    self.models_tree.insert("", index, iid=mid, values=values, tags=tags)
                    self._models_row_cache[mid] = (values, tags)
            self._models_visible_ids = desired_ids

            vision = sum(1 for m in all_chat if m.get("vision"))
            missing = sum(1 for m in all_chat if self._is_missing(m))
            summary = (
                f"{conn.get('label')} · {len(all_chat)} 个对话模型 · {vision} 个多模态 · "
                f"{missing} 个有未声明字段"
            )
            total_models = len(conn.get("models") or [])
            if total_models != len(all_chat):
                summary += f" · 已隐藏 {total_models - len(all_chat)} 个非对话模型"
            if not all_chat:
                summary += " · 尚未发现模型"
            elif not visible:
                summary += " · 当前筛选没有匹配项"
            self._provider_summary = summary
            if not visible:
                if not all_chat:
                    empty = "还没有模型数据，点击上方「重新发现」从提供商获取模型列表。"
                else:
                    empty = "没有匹配的模型，换一个搜索词或筛选条件试试。"
                self._set_models_empty(empty)
                self.selected_detail_id = None
                self._focused_model_id = None
                self._reset_detail_bar()
                return
            self._set_models_empty("")
            if self.models_tree.exists(target_id):
                self.models_tree.selection_set(target_id)
                self.models_tree.see(target_id)
                self._updating_models = False
                self.selected_detail_id = target_id
                self.populate_detail(target_id)
                self._updating_models = True
        finally:
            self._updating_models = False

    def _refresh_selection_summary(self):
        pass

    def _update_model_row(self, model_id):
        model = self._models_by_id.get(str(model_id))
        conn = self.active_connection()
        if not model or not conn:
            return
        chosen = self.selection.get(conn.get("id")) or set()
        key = str(model_id)
        if self.models_tree.exists(key):
            values = self._row_values(model, key in chosen)
            tags = self._row_tags(key, key in chosen)
            if self._models_row_cache.get(key) != (values, tags):
                self.models_tree.item(key, values=values, tags=tags)
                self._models_row_cache[key] = (values, tags)

    def _on_models_tree_click(self, event):
        region = self.models_tree.identify_region(event.x, event.y)
        if region not in ("cell", "tree"):
            return None
        row = self.models_tree.identify_row(event.y)
        if not row:
            return None
        if self.models_tree.identify_column(event.x) == "#1":
            self.toggle_model(row)
            self.selected_detail_id = row
            self._focus_model(row)
            try:
                self.models_tree.selection_set(row)
                self.models_tree.focus(row)
            except tk.TclError:
                pass
            self.populate_detail(row)
            return "break"
        self.selected_detail_id = row
        self._focus_model(row)
        self.populate_detail(row)
        return None

    def _on_model_row_select(self, _event=None):
        if self._updating_models:
            return
        sel = self.models_tree.selection()
        if sel:
            self.selected_detail_id = sel[0]
            self._focus_model(sel[0])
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
        self._refresh_selection_summary()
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

    # ------------------------------------------------------------------ detail bar
    def _reset_detail_bar(self):
        self.selected_detail_id = None
        self._focused_model_id = None
        self.detail_info_label.configure(text=self._provider_summary)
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
            self._focus_model(model_id)
            name = str(model.get("displayName") or model.get("id") or "")
            ctx_val, ctx_capped = self._context_effective(model)
            out_val, capped = self._output_effective(model)
            parts = [
                f"上下文 {format_tokens(ctx_val)}" + (" ↓" if ctx_capped else ""),
                f"输出 {format_tokens(out_val)}" + (" ↓" if capped else ""),
            ]
            caps = self._caps_text(model)
            if caps != "—":
                parts.append(caps)
            warnings = model.get("warnings") or []
            if warnings:
                parts.append("⚠ " + str(warnings[0]))
            self.detail_info_label.configure(text=" · ".join([name] + parts))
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
        from dialogs import ModelDialog

        ModelDialog(self, conn, model)
