#!/usr/bin/env python3
"""ModelPort native desktop entry point."""
from __future__ import annotations

import ctypes
import os
import queue
import sys
import threading
import tkinter as tk
from pathlib import Path
from tkinter import messagebox, ttk

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

import theme  # noqa: E402
from backend import Backend  # noqa: E402


def enable_dpi_awareness():
    """Opt into native Windows DPI scaling so the UI is crisp and repaints fast."""
    if os.name != "nt":
        return
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(2)  # per-monitor DPI aware
        return
    except Exception:
        pass
    try:
        ctypes.windll.user32.SetProcessDPIAware()
    except Exception:
        pass


def main():
    enable_dpi_awareness()
    root = tk.Tk()
    root.title("ModelPort · 模型港")
    root.configure(bg=theme.BG)
    theme.init_scale(root)
    theme.configure_styles(root)

    work_left, work_top, work_w, work_h = theme.work_area(root)
    win_w = min(theme.px(420), max(theme.px(300), work_w - theme.px(48)))
    win_h = min(theme.px(220), max(theme.px(170), work_h - theme.px(48)))
    x = work_left + max(0, (work_w - win_w) // 2)
    y = work_top + max(0, (work_h - win_h) // 2)
    root.geometry(f"{win_w}x{win_h}+{x}+{y}")

    loading = tk.Frame(root, bg=theme.BG)
    loading.pack(fill="both", expand=True)
    box = tk.Frame(loading, bg=theme.BG)
    box.place(relx=0.5, rely=0.45, anchor="center")
    tk.Label(box, text="ModelPort", font=theme.font(22, True), bg=theme.BG, fg=theme.TEXT).pack()
    tk.Label(box, text="模型港 · 本地桌面工作台", font=theme.font(10), bg=theme.BG, fg=theme.MUTED).pack(pady=(4, 18))
    progress = ttk.Progressbar(box, mode="indeterminate", length=theme.px(240), style="Horizontal.TProgressbar")
    progress.pack()
    progress.start(12)
    status = tk.Label(box, text="正在启动本地服务…", font=theme.font(9), bg=theme.BG, fg=theme.FAINT)
    status.pack(pady=(12, 0))

    result_queue: queue.Queue = queue.Queue()
    state = {"closing": False, "backend": None, "ready": False}

    def on_close_loading():
        state["closing"] = True
        try:
            root.destroy()
        except Exception:
            pass

    root.protocol("WM_DELETE_WINDOW", on_close_loading)

    def worker():
        try:
            backend = Backend.start()
            result_queue.put(("ok", backend))
        except Exception as exc:  # noqa: BLE001
            result_queue.put(("error", exc))

    threading.Thread(target=worker, daemon=True).start()

    def poll():
        if state["closing"]:
            return
        try:
            kind, payload = result_queue.get_nowait()
        except queue.Empty:
            root.after(40, poll)
            return
        if kind == "error":
            state["closing"] = True
            try:
                progress.stop()
            except Exception:
                pass
            messagebox.showerror("ModelPort 启动失败", str(payload), parent=root)
            try:
                root.destroy()
            except Exception:
                pass
            return
        state["backend"] = payload
        state["ready"] = True
        try:
            progress.stop()
        except Exception:
            pass
        loading.destroy()
        root.protocol("WM_DELETE_WINDOW", root.destroy)
        try:
            from app import MainApp

            MainApp(root, payload)
        except Exception as exc:  # noqa: BLE001
            messagebox.showerror("ModelPort 启动失败", str(exc), parent=root)
            try:
                payload.close()
            except Exception:
                pass
            try:
                root.destroy()
            except Exception:
                pass

    root.after(40, poll)
    try:
        root.mainloop()
    finally:
        backend = state.get("backend")
        if backend is not None:
            try:
                backend.close()
            except Exception:
                pass
    return 0


if __name__ == "__main__":
    sys.exit(main())
