"""Visual theme, DPI scaling and small Tkinter widget helpers."""
from __future__ import annotations

import os
import tkinter as tk
from tkinter import ttk

# Colors — native light desktop palette
BG = "#F2F4F7"
CARD = "#FFFFFF"
SIDEBAR = "#FFFFFF"
SIDEBAR_ACTIVE = "#EAF2FB"
SIDEBAR_HOVER = "#F2F6FB"
SIDEBAR_BORDER = "#D8DEE7"
SIDEBAR_TEXT = "#1F2937"
SIDEBAR_MUTED = "#5B6675"
BORDER = "#D8DEE7"
BORDER_STRONG = "#BFC9D6"
TEXT = "#1F2937"
MUTED = "#5B6675"
FAINT = "#8792A2"
ACCENT = "#3D6FB4"
ACCENT_DARK = "#2F5A94"
ACCENT_SOFT = "#EAF2FB"
DANGER = "#C0392B"
DANGER_SOFT = "#FBECEB"
WARNING = "#A96C08"
WARNING_SOFT = "#FDF4E2"
BLUE = "#2A66B0"
BLUE_SOFT = "#E8F1FC"
PURPLE = "#684AA8"
PURPLE_SOFT = "#F1ECFB"
CODE_BG = "#111821"
CODE_TEXT = "#D5E0EC"

UI_FONT = "Microsoft YaHei UI"
MONO_FONT = "Consolas"

SCALE = 1.0


def init_scale(root: tk.Misc):
    """Compute UI scale factor from real DPI and apply Tk font scaling."""
    global SCALE
    try:
        dpi = float(root.winfo_fpixels("1i"))
        SCALE = max(1.0, min(3.0, dpi / 96.0))
        # Keep font point sizes aligned with physical DPI even when Tk guesses low.
        root.tk.call("tk", "scaling", dpi / 72.0)
    except Exception:
        SCALE = 1.0
    return SCALE


def px(value):
    """Scale a logical pixel value for the current display DPI."""
    return int(round(value * SCALE))


def work_area(root: tk.Misc):
    """Return the usable desktop area (excluding the taskbar) in physical pixels."""
    if os.name == "nt":
        try:
            import ctypes
            from ctypes import wintypes

            rect = wintypes.RECT()
            if ctypes.windll.user32.SystemParametersInfoW(0x0030, 0, ctypes.byref(rect), 0):
                return rect.left, rect.top, rect.right - rect.left, rect.bottom - rect.top
        except Exception:
            pass
    return 0, 0, root.winfo_screenwidth(), root.winfo_screenheight()


def font(size=10, bold=False):
    return (UI_FONT, int(round(size)), "bold" if bold else "normal")


def mono(size=10, bold=False):
    return (MONO_FONT, int(round(size)), "bold" if bold else "normal")


def configure_styles(root: tk.Misc):
    style = ttk.Style(root)
    # 使用系统原生主题（Windows: vista），减少软件绘制开销并贴近原生控件样式。
    try:
        available = style.theme_names()
        system = str(root.tk.call("tk", "windowingsystem"))
        for preferred in (("vista", "winnative") if system == "win32" else ("aqua", "clam")):
            if preferred in available:
                style.theme_use(preferred)
                break
    except tk.TclError:
        pass
    root.option_add("*Font", font(10))
    style.configure(".", font=font(10), background=BG, foreground=TEXT)
    style.configure("TFrame", background=BG)
    style.configure("Card.TFrame", background=CARD)
    style.configure("Sidebar.TFrame", background=SIDEBAR)

    style.configure(
        "Primary.TButton",
        background=ACCENT,
        foreground="#FFFFFF",
        borderwidth=0,
        focusthickness=0,
        padding=(px(14), px(7)),
        font=font(10, True),
        relief="flat",
    )
    style.map(
        "Primary.TButton",
        background=[("active", ACCENT_DARK), ("pressed", ACCENT_DARK), ("disabled", "#B7D8CE")],
        foreground=[("disabled", "#FFFFFF")],
    )
    style.configure(
        "Secondary.TButton",
        background=CARD,
        foreground=TEXT,
        bordercolor=BORDER,
        lightcolor=BORDER,
        darkcolor=BORDER,
        borderwidth=1,
        focusthickness=0,
        padding=(px(11), px(6)),
        font=font(10),
    )
    style.map(
        "Secondary.TButton",
        background=[("active", "#F1F5F8"), ("pressed", "#E6ECF2"), ("disabled", "#F5F7FA")],
        foreground=[("disabled", FAINT)],
    )
    style.configure(
        "Small.TButton",
        background=CARD,
        foreground=TEXT,
        bordercolor=BORDER,
        lightcolor=BORDER,
        darkcolor=BORDER,
        borderwidth=1,
        focusthickness=0,
        padding=(px(8), px(4)),
        font=font(9),
    )
    style.map(
        "Small.TButton",
        background=[("active", "#F1F5F8"), ("pressed", "#E6ECF2"), ("disabled", "#F5F7FA")],
        foreground=[("disabled", FAINT)],
    )
    style.configure(
        "Danger.TButton",
        background=CARD,
        foreground=DANGER,
        bordercolor="#E7BDBD",
        lightcolor="#E7BDBD",
        darkcolor="#E7BDBD",
        borderwidth=1,
        focusthickness=0,
        padding=(px(9), px(5)),
        font=font(9),
    )
    style.map("Danger.TButton", background=[("active", DANGER_SOFT), ("pressed", DANGER_SOFT)])
    style.configure(
        "Link.TButton",
        background=CARD,
        foreground=ACCENT_DARK,
        borderwidth=0,
        bordercolor=CARD,
        lightcolor=CARD,
        darkcolor=CARD,
        focusthickness=0,
        padding=(px(6), px(4)),
        font=font(9, True),
    )
    style.map("Link.TButton", background=[("active", "#EFF5F8"), ("pressed", "#E5EEF3")])

    style.configure(
        "TEntry",
        fieldbackground="#FFFFFF",
        foreground=TEXT,
        bordercolor=BORDER,
        lightcolor=BORDER,
        darkcolor=BORDER,
        padding=(px(7), px(5)),
        insertcolor=TEXT,
        font=font(10),
    )
    style.map(
        "TEntry",
        bordercolor=[("focus", ACCENT), ("disabled", BORDER)],
        lightcolor=[("focus", ACCENT)],
        darkcolor=[("focus", ACCENT)],
        fieldbackground=[("disabled", "#F4F6F8")],
        foreground=[("disabled", FAINT)],
    )
    style.configure(
        "Search.TEntry",
        fieldbackground=CARD,
        background=CARD,
        foreground=TEXT,
        bordercolor=CARD,
        lightcolor=CARD,
        darkcolor=CARD,
        borderwidth=0,
        focusthickness=0,
        padding=(px(4), px(4)),
        insertcolor=TEXT,
        font=font(10),
    )
    style.map(
        "Search.TEntry",
        bordercolor=[("focus", CARD)],
        lightcolor=[("focus", CARD)],
        darkcolor=[("focus", CARD)],
    )
    style.configure(
        "TCombobox",
        fieldbackground="#FFFFFF",
        background="#FFFFFF",
        foreground=TEXT,
        arrowcolor=MUTED,
        bordercolor=BORDER,
        lightcolor=BORDER,
        darkcolor=BORDER,
        padding=(px(7), px(4)),
        font=font(10),
    )
    style.map(
        "TCombobox",
        fieldbackground=[("readonly", "#FFFFFF"), ("disabled", "#F4F6F8")],
        selectbackground=[("readonly", "#FFFFFF")],
        selectforeground=[("readonly", TEXT)],
        blockcursor="arrow",
        bordercolor=[("focus", ACCENT)],
        lightcolor=[("focus", ACCENT)],
        darkcolor=[("focus", ACCENT)],
        foreground=[("disabled", FAINT)],
    )
    style.configure("TCheckbutton", background=BG, foreground=TEXT, font=font(9), padding=px(1))
    style.map("TCheckbutton", background=[("active", BG)], foreground=[("disabled", FAINT)])
    style.configure("Card.TCheckbutton", background=CARD, foreground=MUTED, font=font(9), padding=px(1))
    style.map("Card.TCheckbutton", background=[("active", CARD)], foreground=[("disabled", FAINT)])
    style.configure(
        "TRadiobutton",
        background=CARD,
        foreground=TEXT,
        font=font(9),
    )
    style.map("TRadiobutton", background=[("active", CARD)])

    style.configure(
        "Treeview",
        background="#FFFFFF",
        fieldbackground="#FFFFFF",
        foreground=TEXT,
        rowheight=px(31),
        font=font(9),
        bordercolor=BORDER,
        lightcolor=BORDER,
        darkcolor=BORDER,
        borderwidth=0,
    )
    style.configure(
        "Treeview.Heading",
        background="#F7F9FB",
        foreground=MUTED,
        font=font(9, True),
        relief="flat",
        padding=(px(6), px(7)),
        bordercolor=BORDER,
    )
    style.map("Treeview", background=[("selected", "#CFE0F7")], foreground=[("selected", TEXT)])
    style.map("Treeview.Heading", background=[("active", "#EEF2F6")])
    style.configure(
        "Sidebar.Treeview",
        background=CARD,
        fieldbackground=CARD,
        foreground=TEXT,
        bordercolor=BORDER,
        lightcolor=BORDER,
        darkcolor=BORDER,
        borderwidth=0,
        rowheight=px(38),
        font=font(9),
    )
    style.map(
        "Sidebar.Treeview",
        background=[("selected", ACCENT_SOFT)],
        foreground=[("selected", TEXT)],
    )

    style.configure("Horizontal.TProgressbar", troughcolor="#243444", background=ACCENT, borderwidth=0, thickness=px(6))
    style.configure("Vertical.TScrollbar", background="#DCE3EA", troughcolor="#F6F8FA", borderwidth=0, arrowsize=px(12))
    style.configure("Horizontal.TScrollbar", background="#DCE3EA", troughcolor="#F6F8FA", borderwidth=0, arrowsize=px(12))
    style.configure("TSeparator", background=BORDER)
    return style


def label(parent, text="", size=10, color=TEXT, bold=False, bg=BG, **kwargs):
    return tk.Label(parent, text=text, font=font(size, bold), fg=color, bg=bg, anchor="w", justify="left", **kwargs)


def mono_label(parent, text="", size=9, color=MUTED, bold=False, bg=BG, **kwargs):
    return tk.Label(parent, text=text, font=mono(size, bold), fg=color, bg=bg, anchor="w", **kwargs)


def card(parent, bg=CARD, padx=0, pady=0, **kwargs):
    return tk.Frame(
        parent,
        bg=bg,
        highlightbackground=BORDER,
        highlightcolor=BORDER,
        highlightthickness=1,
        bd=0,
        padx=px(padx),
        pady=px(pady),
        **kwargs,
    )


def primary_button(parent, text, command, **kwargs):
    button = tk.Button(
        parent,
        text=text,
        command=command,
        font=font(10, True),
        bg=ACCENT,
        fg="#FFFFFF",
        activebackground=ACCENT_DARK,
        activeforeground="#FFFFFF",
        disabledforeground="#D6E2F3",
        relief="flat",
        bd=0,
        highlightthickness=0,
        cursor="hand2",
        padx=px(12),
        pady=px(5),
        **kwargs,
    )
    return button


def secondary_button(parent, text, command, **kwargs):
    return ttk.Button(parent, text=text, command=command, style="Secondary.TButton", **kwargs)


def small_button(parent, text, command, **kwargs):
    return ttk.Button(parent, text=text, command=command, style="Small.TButton", **kwargs)


def danger_button(parent, text, command, **kwargs):
    return ttk.Button(parent, text=text, command=command, style="Danger.TButton", **kwargs)


def link_button(parent, text, command, **kwargs):
    return ttk.Button(parent, text=text, command=command, style="Link.TButton", **kwargs)


def entry(parent, textvariable=None, width=24, **kwargs):
    return ttk.Entry(parent, textvariable=textvariable, width=width, **kwargs)


def combo(parent, textvariable, values, width=18, **kwargs):
    return ttk.Combobox(
        parent, textvariable=textvariable, values=list(values), state="readonly", width=width, **kwargs
    )


def badge(parent, text="", bg=ACCENT_SOFT, fg=ACCENT_DARK, size=8, bold=True, padx=7, pady=2):
    return tk.Label(
        parent,
        text=text,
        font=font(size, bold),
        fg=fg,
        bg=bg,
        padx=px(padx),
        pady=px(pady),
    )


def separator(parent, bg=BORDER):
    return tk.Frame(parent, bg=bg, height=1)


class Tooltip:
    def __init__(self, widget, text=""):
        self.widget = widget
        self.text = text
        self.tip = None
        widget.bind("<Enter>", self._show, add="+")
        widget.bind("<Leave>", self._hide, add="+")

    def _show(self, _event=None):
        if not self.text or self.tip:
            return
        x = self.widget.winfo_rootx() + px(12)
        y = self.widget.winfo_rooty() + self.widget.winfo_height() + px(4)
        self.tip = tk.Toplevel(self.widget)
        self.tip.wm_overrideredirect(True)
        self.tip.wm_geometry(f"+{x}+{y}")
        tk.Label(
            self.tip,
            text=self.text,
            bg="#222C36",
            fg="#FFFFFF",
            font=font(8),
            padx=px(7),
            pady=px(4),
            wraplength=px(360),
            justify="left",
        ).pack()

    def _hide(self, _event=None):
        if self.tip:
            self.tip.destroy()
            self.tip = None


class ScrollableFrame(tk.Frame):
    """A vertically scrollable container that keeps its inner frame full width."""

    def __init__(self, parent, bg=BG, **kwargs):
        super().__init__(parent, bg=bg, **kwargs)
        self.canvas = tk.Canvas(self, bg=bg, highlightthickness=0, bd=0)
        self.vbar = ttk.Scrollbar(self, orient="vertical", command=self.canvas.yview)
        self.canvas.configure(yscrollcommand=self.vbar.set)
        self.vbar.pack(side="right", fill="y")
        self.canvas.pack(side="left", fill="both", expand=True)
        self.inner = tk.Frame(self.canvas, bg=bg)
        self.window = self.canvas.create_window((0, 0), window=self.inner, anchor="nw")
        self.inner.bind("<Configure>", self._on_inner_configure)
        self.canvas.bind("<Configure>", self._on_canvas_configure)
        self.canvas.bind("<Enter>", self._bind_wheel)
        self.canvas.bind("<Leave>", self._unbind_wheel)

    def _on_inner_configure(self, _event=None):
        self.canvas.configure(scrollregion=self.canvas.bbox("all"))

    def _on_canvas_configure(self, event):
        self.canvas.itemconfigure(self.window, width=event.width)

    def _bind_wheel(self, _event=None):
        self.canvas.bind_all("<MouseWheel>", self._on_wheel)

    def _unbind_wheel(self, _event=None):
        self.canvas.unbind_all("<MouseWheel>")

    def _on_wheel(self, event):
        if self.canvas.winfo_exists():
            try:
                self.canvas.yview_scroll(int(-event.delta / 120), "units")
            except tk.TclError:
                pass
