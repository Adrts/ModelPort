"""Visual theme, DPI scaling and native ttk style helpers."""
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
BORDER = "#D5DCE6"
BORDER_STRONG = "#BFC9D6"
TEXT = "#1F2937"
MUTED = "#5B6675"
FAINT = "#7C8798"
ACCENT = "#3D6FB4"
ACCENT_DARK = "#2F5A94"
ACCENT_SOFT = "#EAF2FB"
SUCCESS = "#1E7B4D"
SUCCESS_SOFT = "#E8F5EE"
DANGER = "#C0392B"
DANGER_SOFT = "#FBECEB"
WARNING = "#A96C08"
WARNING_SOFT = "#FDF4E2"
BLUE = "#2A66B0"
BLUE_SOFT = "#E8F1FC"
PURPLE = "#684AA8"
PURPLE_SOFT = "#F1ECFB"
# Light, native-looking code/diff surface
CODE_BG = "#FFFFFF"
CODE_TEXT = "#1F2937"
CHECK_BLUE = "#005FB8"
CHECK_BORDER = "#8A8A8A"
DIFF_ADD_BG = "#E3F4E8"
DIFF_ADD_FG = "#14532D"
DIFF_DEL_BG = "#FCE8E6"
DIFF_DEL_FG = "#8B1E1E"
DIFF_HUNK_BG = "#E8F1FB"
DIFF_HUNK_FG = "#1F4E8C"
TOOLTIP_BG = "#F8FAFC"
TOOLTIP_FG = "#334155"
TOOLTIP_BORDER = BORDER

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
    return (UI_FONT, round(size), "bold" if bold else "normal")


def mono(size=9, bold=False):
    return (MONO_FONT, round(size), "bold" if bold else "normal")


def configure_styles(root: tk.Misc):
    """Prefer the native OS ttk theme so standard controls render natively."""
    style = ttk.Style(root)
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
    root.option_add("*TCombobox*Listbox.font", font(10))

    style.configure(".", font=font(10), background=BG, foreground=TEXT)

    # ---------- frames
    style.configure("TFrame", background=BG)
    style.configure("Card.TFrame", background=CARD)
    style.configure("Sidebar.TFrame", background=SIDEBAR)
    style.configure("WarnBanner.TFrame", background=WARNING_SOFT)
    style.configure("InfoBanner.TFrame", background=ACCENT_SOFT)
    style.configure("DangerBanner.TFrame", background=DANGER_SOFT)

    # ---------- labels
    style.configure("TLabel", background=BG, foreground=TEXT, font=font(10))
    style.configure("Title.TLabel", background=BG, foreground=TEXT, font=font(15, True))
    style.configure("Heading.TLabel", background=BG, foreground=TEXT, font=font(11, True))
    style.configure("Section.TLabel", background=BG, foreground=TEXT, font=font(10, True))
    style.configure("Subtitle.TLabel", background=BG, foreground=MUTED, font=font(9))
    style.configure("Muted.TLabel", background=BG, foreground=MUTED, font=font(9))
    style.configure("Faint.TLabel", background=BG, foreground=FAINT, font=font(8))
    style.configure("Accent.TLabel", background=BG, foreground=ACCENT_DARK, font=font(9, True))
    style.configure("Success.TLabel", background=BG, foreground=SUCCESS, font=font(9, True))
    style.configure("Danger.TLabel", background=BG, foreground=DANGER, font=font(9))
    style.configure("Warn.TLabel", background=BG, foreground=WARNING, font=font(9))

    style.configure("Card.TLabel", background=CARD, foreground=TEXT, font=font(10))
    style.configure("CardTitle.TLabel", background=CARD, foreground=TEXT, font=font(14, True))
    style.configure("CardHeading.TLabel", background=CARD, foreground=TEXT, font=font(11, True))
    style.configure("CardSection.TLabel", background=CARD, foreground=TEXT, font=font(10, True))
    style.configure("CardSubtitle.TLabel", background=CARD, foreground=MUTED, font=font(9))
    style.configure("CardMuted.TLabel", background=CARD, foreground=MUTED, font=font(9))
    style.configure("CardFaint.TLabel", background=CARD, foreground=FAINT, font=font(8))
    style.configure("CardAccent.TLabel", background=CARD, foreground=ACCENT_DARK, font=font(9, True))
    style.configure("CardSuccess.TLabel", background=CARD, foreground=SUCCESS, font=font(9, True))
    style.configure("CardDanger.TLabel", background=CARD, foreground=DANGER, font=font(9))
    style.configure("CardWarn.TLabel", background=CARD, foreground=WARNING, font=font(9))

    style.configure("Sidebar.TLabel", background=SIDEBAR, foreground=TEXT, font=font(10))
    style.configure("SidebarTitle.TLabel", background=SIDEBAR, foreground=TEXT, font=font(14, True))
    style.configure("SidebarMuted.TLabel", background=SIDEBAR, foreground=SIDEBAR_MUTED, font=font(9))
    style.configure("SidebarFaint.TLabel", background=SIDEBAR, foreground=FAINT, font=font(8))
    style.configure("SidebarSection.TLabel", background=SIDEBAR, foreground=SIDEBAR_MUTED, font=font(9, True))

    style.configure("WarnBanner.TLabel", background=WARNING_SOFT, foreground=WARNING, font=font(9))
    style.configure("InfoBanner.TLabel", background=ACCENT_SOFT, foreground=TEXT, font=font(9))
    style.configure("InfoBannerAccent.TLabel", background=ACCENT_SOFT, foreground=ACCENT_DARK, font=font(9, True))
    style.configure("DangerBanner.TLabel", background=DANGER_SOFT, foreground=DANGER, font=font(9))

    # ---------- classic Tk surfaces used via tk.Label/tk.Frame
    style.configure(
        "TLabelframe", background=BG, relief="solid", borderwidth=1,
        bordercolor=BORDER, lightcolor=BORDER, darkcolor=BORDER,
    )
    style.configure(
        "TLabelframe.Label", background=BG, foreground=TEXT, font=font(10, True),
    )
    style.configure(
        "Card.TLabelframe", background=CARD, relief="solid", borderwidth=1,
        bordercolor=BORDER, lightcolor=BORDER, darkcolor=BORDER,
    )
    style.configure("Card.TLabelframe.Label", background=CARD, foreground=TEXT, font=font(10, True))

    # ---------- buttons (vista theme draws native chrome; bold highlights primary)
    style.configure("TButton", font=font(10), padding=(px(12), px(5)))
    style.configure("Primary.TButton", font=font(10, True), padding=(px(14), px(6)))
    style.configure("Small.TButton", font=font(9), padding=(px(8), px(3)))
    style.configure("Danger.TButton", font=font(9), padding=(px(10), px(4)), foreground=DANGER)

    # ---------- inputs
    style.configure(
        "TEntry", fieldbackground="#FFFFFF", foreground=TEXT, insertcolor=TEXT,
        padding=(px(6), px(4)), font=font(10),
    )
    style.map(
        "TEntry",
        fieldbackground=[("disabled", "#F4F6F8")],
        foreground=[("disabled", FAINT)],
    )
    style.configure(
        "TCombobox", fieldbackground="#FFFFFF", foreground=TEXT,
        padding=(px(6), px(3)), font=font(10), arrowsize=px(13),
    )
    style.map(
        "TCombobox",
        fieldbackground=[("readonly", "#FFFFFF"), ("disabled", "#F4F6F8")],
        selectbackground=[("readonly", "#FFFFFF")],
        selectforeground=[("readonly", TEXT)],
        foreground=[("disabled", FAINT)],
    )
    style.configure("TCheckbutton", background=BG, foreground=TEXT, font=font(9))
    style.map("TCheckbutton", background=[("active", BG)], foreground=[("disabled", FAINT)])
    style.configure("Card.TCheckbutton", background=CARD, foreground=TEXT, font=font(9))
    style.map("Card.TCheckbutton", background=[("active", CARD)], foreground=[("disabled", FAINT)])
    style.configure("Sidebar.TCheckbutton", background=SIDEBAR, foreground=TEXT, font=font(9))
    style.map("Sidebar.TCheckbutton", background=[("active", SIDEBAR)])
    style.configure("TRadiobutton", background=BG, foreground=TEXT, font=font(9))
    style.map("TRadiobutton", background=[("active", BG)])
    style.configure("Card.TRadiobutton", background=CARD, foreground=TEXT, font=font(9))
    style.map("Card.TRadiobutton", background=[("active", CARD)])

    # ---------- data views
    style.configure(
        "Treeview", background="#FFFFFF", fieldbackground="#FFFFFF", foreground=TEXT,
        rowheight=px(28), font=font(9),
    )
    style.configure("Treeview.Heading", font=font(9, True), padding=(px(8), px(5)))
    style.map("Treeview", background=[("selected", "#CCE4F7")], foreground=[("selected", TEXT)])
    style.configure(
        "Sidebar.Treeview", background=SIDEBAR, fieldbackground=SIDEBAR, foreground=TEXT,
        rowheight=px(36), font=font(10),
    )
    style.map(
        "Sidebar.Treeview",
        background=[("selected", ACCENT_SOFT)],
        foreground=[("selected", TEXT)],
    )
    style.configure(
        "Palette.Treeview", background=CARD, fieldbackground=CARD, foreground=TEXT,
        rowheight=px(30), font=font(10), borderwidth=0,
    )
    style.map("Palette.Treeview", background=[("selected", ACCENT_SOFT)], foreground=[("selected", TEXT)])

    # ---------- tabs & paned
    style.configure("TNotebook", background=BG, borderwidth=0, tabmargins=(px(6), px(4), px(6), 0))
    style.configure("TNotebook.Tab", font=font(10), padding=(px(16), px(7)))
    style.configure("TSeparator", background=BORDER)
    return style


def label(parent, text="", style="TLabel", **kwargs):
    return ttk.Label(parent, text=text, style=style, **kwargs)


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
    kwargs.setdefault("default", "active")
    return ttk.Button(parent, text=text, command=command, style="Primary.TButton", **kwargs)


def secondary_button(parent, text, command, **kwargs):
    return ttk.Button(parent, text=text, command=command, style="TButton", **kwargs)


def small_button(parent, text, command, **kwargs):
    return ttk.Button(parent, text=text, command=command, style="Small.TButton", **kwargs)


def danger_button(parent, text, command, **kwargs):
    return ttk.Button(parent, text=text, command=command, style="Danger.TButton", **kwargs)


def entry(parent, textvariable=None, width=24, **kwargs):
    if textvariable is not None:
        kwargs["textvariable"] = textvariable
    return ttk.Entry(parent, width=width, **kwargs)


def combo(parent, textvariable, values, width=18, **kwargs):
    kwargs.setdefault("exportselection", False)
    widget = ttk.Combobox(
        parent, textvariable=textvariable, values=list(values), state="readonly", width=width, **kwargs
    )
    _bind_combo_cleanup(widget)
    return widget


def editable_combo(parent, textvariable, values, width=18, **kwargs):
    kwargs.setdefault("exportselection", False)
    kwargs.setdefault("state", "normal")
    widget = ttk.Combobox(parent, textvariable=textvariable, values=list(values), width=width, **kwargs)
    _bind_combo_cleanup(widget, move_focus=False)
    return widget


def _bind_combo_cleanup(widget, move_focus=True):
    def _drop_highlight():
        try:
            widget.selection_clear()
        except tk.TclError:
            pass
        if not move_focus:
            return
        try:
            if widget.focus_get() is not widget:
                return
            nxt = widget.tk_focusNext()
            for _ in range(16):
                if nxt is None or nxt is widget:
                    break
                if not isinstance(nxt, ttk.Combobox):
                    nxt.focus_set()
                    return
                nxt = nxt.tk_focusNext()
        except (tk.TclError, KeyError):
            pass

    def _after_select(_event=None):
        _drop_highlight()
        try:
            widget.after_idle(_drop_highlight)
            widget.after(30, _drop_highlight)
        except tk.TclError:
            pass

    widget.bind("<<ComboboxSelected>>", _after_select, add="+")
    return widget


def make_check_icons():
    """Create checked/unchecked indicator images matching the native blue checkbox."""
    size = max(12, px(16))
    off = tk.PhotoImage(width=size, height=size)
    on = tk.PhotoImage(width=size, height=size)
    margin = max(1.0, size * 0.09)
    radius = max(2.0, size * 0.20)
    border = max(1.1, size * 0.075)
    mark_half = max(1.05, size * 0.07)
    x0 = y0 = margin
    x1 = y1 = size - margin
    cx = cy = size / 2.0
    hx = hy = (size - 2 * margin) / 2.0

    def sd_round(sx, sy, hxx, hyy, rad):
        qx = abs(sx) - (hxx - rad)
        qy = abs(sy) - (hyy - rad)
        ox = max(qx, 0.0)
        oy = max(qy, 0.0)
        return (ox * ox + oy * oy) ** 0.5 + min(max(qx, qy), 0.0) - rad

    pad = (x1 - x0) * 0.08

    def point(u, v):
        return (x0 + pad + u * (x1 - x0 - 2 * pad), y0 + pad + v * (y1 - y0 - 2 * pad))

    p1, p2, p3 = point(0.04, 0.52), point(0.38, 0.82), point(0.96, 0.18)

    def seg_dist(sx, sy, a, b):
        ax, ay = a
        bx, by = b
        vx, vy = bx - ax, by - ay
        wx, wy = sx - ax, sy - ay
        denom = vx * vx + vy * vy
        t = 0.0 if not denom else max(0.0, min(1.0, (wx * vx + wy * vy) / denom))
        dx = sx - (ax + t * vx)
        dy = sy - (ay + t * vy)
        return (dx * dx + dy * dy) ** 0.5

    def mark_dist(sx, sy):
        return min(seg_dist(sx, sy, p1, p2), seg_dist(sx, sy, p2, p3))

    samples = 4
    offsets = [(i + 0.5) / samples - 0.5 for i in range(samples)]
    total = samples * samples
    for iy in range(size):
        for ix in range(size):
            box_cov = inner_cov = mark_cov = 0
            for oy in offsets:
                for ox in offsets:
                    sx = ix + 0.5 + ox
                    sy = iy + 0.5 + oy
                    d = sd_round(sx - cx, sy - cy, hx, hy, radius)
                    if d <= 0:
                        box_cov += 1
                        if d <= -border:
                            inner_cov += 1
                        if mark_dist(sx, sy) <= mark_half:
                            mark_cov += 1
            if box_cov * 2 >= total:
                if mark_cov * 100 >= total * 45:
                    on.put("#FFFFFF", (ix, iy))
                else:
                    on.put(CHECK_BLUE, (ix, iy))
            else:
                try:
                    on.transparency_set(ix, iy, True)
                except tk.TclError:
                    pass
            if box_cov * 2 >= total:
                if inner_cov * 100 >= total * 55:
                    off.put("#FFFFFF", (ix, iy))
                else:
                    off.put(CHECK_BORDER, (ix, iy))
            else:
                try:
                    off.transparency_set(ix, iy, True)
                except tk.TclError:
                    pass
    return off, on


class Tooltip:
    def __init__(self, widget, text="", delay=450):
        self.widget = widget
        self.text = text
        self.delay = delay
        self.tip = None
        self._after_id = None
        self._hovering = False
        self._suppressed = False
        widget.bind("<Enter>", self._on_enter, add="+")
        widget.bind("<Leave>", self._on_leave, add="+")
        widget.bind("<ButtonPress>", self._on_press, add="+")
        widget.bind("<FocusIn>", self._on_focus_in, add="+")
        widget.bind("<MouseWheel>", self._on_focus_in, add="+")
        widget.bind("<<ComboboxSelected>>", self._on_focus_in, add="+")
        widget.bind("<Destroy>", self._on_destroy, add="+")

    def _cancel_pending(self):
        if self._after_id is not None:
            try:
                self.widget.after_cancel(self._after_id)
            except tk.TclError:
                pass
            self._after_id = None

    def _hide_tip(self):
        tip, self.tip = self.tip, None
        if tip is not None:
            try:
                tip.destroy()
            except tk.TclError:
                pass

    def _on_enter(self, _event=None):
        self._hovering = True
        if self._suppressed:
            return
        self._cancel_pending()
        try:
            self._after_id = self.widget.after(self.delay, self._show)
        except tk.TclError:
            self._after_id = None

    def _on_leave(self, _event=None):
        self._hovering = False
        self._suppressed = False
        self._cancel_pending()
        self._hide_tip()

    def _on_press(self, _event=None):
        self._suppressed = True
        self._cancel_pending()
        self._hide_tip()

    def _on_focus_in(self, _event=None):
        self._cancel_pending()
        self._hide_tip()

    def _on_destroy(self, event=None):
        if event is not None and getattr(event, "widget", None) is not self.widget:
            return
        self._cancel_pending()
        self._hide_tip()

    def _show(self, _event=None):
        self._after_id = None
        if not self.text or self.tip or not self._hovering or self._suppressed:
            return
        try:
            if not self.widget.winfo_exists() or not self.widget.winfo_ismapped():
                return
            if self.widget.instate(["disabled"]):
                return
        except (tk.TclError, AttributeError):
            return

        tip = tk.Toplevel(self.widget)
        tip.withdraw()
        tip.wm_overrideredirect(True)
        try:
            tip.wm_attributes("-topmost", True)
        except tk.TclError:
            pass
        inner = tk.Frame(
            tip, bg=TOOLTIP_BG,
            highlightbackground=TOOLTIP_BORDER, highlightcolor=TOOLTIP_BORDER,
            highlightthickness=1, bd=0,
        )
        inner.pack(fill="both", expand=True)
        tk.Label(
            inner,
            text=self.text,
            bg=TOOLTIP_BG,
            fg=TOOLTIP_FG,
            font=font(8),
            padx=px(8),
            pady=px(5),
            wraplength=px(320),
            justify="left",
        ).pack()
        tip.update_idletasks()

        width, height = tip.winfo_reqwidth(), tip.winfo_reqheight()
        work_left, work_top, work_w, work_h = work_area(self.widget)
        x = self.widget.winfo_rootx() + px(4)
        x = max(work_left + px(4), min(x, work_left + work_w - width - px(4)))
        y = self.widget.winfo_rooty() + self.widget.winfo_height() + px(6)
        if y + height > work_top + work_h - px(4):
            above_y = self.widget.winfo_rooty() - height - px(6)
            if above_y >= work_top + px(4):
                y = above_y
        tip.wm_geometry(f"{width}x{height}+{x}+{y}")
        tip.deiconify()
        self.tip = tip

    def _hide(self, _event=None):
        self._on_leave(_event)
