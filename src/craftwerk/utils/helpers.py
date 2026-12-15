import tkinter as tk
from tkinter import ttk


class AutoScrollbar(ttk.Scrollbar):
    """Scrollbar that hides itself when not needed, styled for dark theme."""

    _style_done = False

    @classmethod
    def _ensure_style(cls):
        if cls._style_done:
            return
        cls._style_done = True
        import tkinter.ttk as _ttk

        s = _ttk.Style()
        for orient in ("Vertical", "Horizontal"):
            name = f"Dark.{orient}.TScrollbar"
            s.configure(
                name,
                gripcount=0,
                background="#2a2a2a",
                darkcolor="#1a1a1a",
                lightcolor="#1a1a1a",
                troughcolor="#1a1a1a",
                bordercolor="#1a1a1a",
                arrowcolor="#555555",
            )
            s.map(
                name,
                background=[("active", "#3a3a3a"), ("pressed", "#444444")],
            )

    def __init__(self, master=None, **kw):
        orient = kw.get("orient", "vertical")
        if "style" not in kw:
            kw["style"] = "Dark.Vertical.TScrollbar" if orient == "vertical" else "Dark.Horizontal.TScrollbar"
        AutoScrollbar._ensure_style()
        super().__init__(master, **kw)

    def set(self, lo, hi):
        if float(lo) <= 0.0 and float(hi) >= 1.0:
            self.grid_remove()
        else:
            self.grid()
        super().set(lo, hi)


def bind_select_all(widget):
    def select_all(event):
        widget.tag_add("sel", "1.0", "end")
        return "break"

    widget.bind("<Control-a>", select_all)
    widget.bind("<Command-a>", select_all)

    # Modernize paste behavior: delete selected text before pasting
    def replace_on_paste(event):
        try:
            if widget.tag_ranges("sel"):
                widget.delete("sel.first", "sel.last")
        except Exception:
            pass

    widget.bind("<<Paste>>", replace_on_paste, add="+")


class Debouncer:
    def __init__(self, root):
        self.root = root
        self._timer = None

    def debounce(self, wait_ms, callback, *args, **kwargs):
        if self._timer is not None:
            self.root.after_cancel(self._timer)
        self._timer = self.root.after(wait_ms, lambda: callback(*args, **kwargs))


class DarkDialog:
    """Compact dark-themed replacement for messagebox / simpledialog."""

    # ── ask yes/no ────────────────────────────────────────────────────────
    @staticmethod
    def showinfo(parent, title, message):
        dlg = tk.Toplevel(parent)
        dlg.title(title)
        dlg.configure(bg="#1e1e1e")
        dlg.resizable(False, False)
        dlg.transient(parent)
        dlg.update_idletasks()
        try:
            dlg.grab_set()
        except Exception:
            pass

        tk.Label(
            dlg,
            text=message,
            bg="#1e1e1e",
            fg="#d4d4d4",
            font=("DejaVu Sans", 8),
            wraplength=350,
            justify="left",
            padx=16,
            pady=12,
        ).pack(anchor="w")

        btn_row = tk.Frame(dlg, bg="#1e1e1e", pady=8)
        btn_row.pack()

        def _ok():
            dlg.destroy()

        b = tk.Label(
            btn_row,
            text="Got it",
            bg="#252526",
            fg="#0078d4",
            font=("DejaVu Sans", 8, "bold"),
            padx=16,
            pady=4,
            cursor="hand2",
            relief="flat",
            highlightthickness=1,
            highlightbackground="#2d2d2d",
        )
        b.pack()
        b.bind("<Button-1>", lambda e: _ok())
        b.bind("<Enter>", lambda e, w=b: w.config(fg="white"))
        b.bind("<Leave>", lambda e, w=b: w.config(fg="#0078d4"))

        dlg.update_idletasks()
        try:
            px, py = parent.winfo_rootx(), parent.winfo_rooty()
            pw, ph = parent.winfo_width(), parent.winfo_height()
            w, h = dlg.winfo_width(), dlg.winfo_height()
            dlg.geometry(f"+{px + (pw - w) // 2}+{py + (ph - h) // 2}")
        except Exception:
            pass
        parent.wait_window(dlg)

    @staticmethod
    def askyesno(parent, title, message):
        result = [False]
        dlg = tk.Toplevel(parent)
        dlg.title(title)
        dlg.configure(bg="#1e1e1e")
        dlg.resizable(False, False)
        dlg.transient(parent)
        dlg.update_idletasks()
        try:
            dlg.grab_set()
        except Exception:
            pass

        tk.Label(
            dlg,
            text=message,
            bg="#1e1e1e",
            fg="#d4d4d4",
            font=("DejaVu Sans", 8),
            wraplength=280,
            justify="left",
            padx=16,
            pady=12,
        ).pack()

        btn_row = tk.Frame(dlg, bg="#1e1e1e", pady=8)
        btn_row.pack()

        def _yes():
            result[0] = True
            dlg.destroy()

        def _no():
            dlg.destroy()

        for text, cmd, fg in [("Delete", _yes, "#f85149"), ("Cancel", _no, "#6e7681")]:
            b = tk.Label(
                btn_row,
                text=text,
                bg="#252526",
                fg=fg,
                font=("DejaVu Sans", 8, "bold"),
                padx=12,
                pady=4,
                cursor="hand2",
                relief="flat",
                highlightthickness=1,
                highlightbackground="#2d2d2d",
            )
            b.pack(side="left", padx=6)
            b.bind("<Button-1>", lambda e, c=cmd: c())
            b.bind("<Enter>", lambda e, w=b: w.config(fg="white"))
            b.bind("<Leave>", lambda e, w=b, f=fg: w.config(fg=f))

        # centre over parent
        dlg.update_idletasks()
        px, py = parent.winfo_rootx(), parent.winfo_rooty()
        pw, ph = parent.winfo_width(), parent.winfo_height()
        w, h = dlg.winfo_width(), dlg.winfo_height()
        dlg.geometry(f"+{px + (pw - w) // 2}+{py + (ph - h) // 2}")
        parent.wait_window(dlg)
        return result[0]

    # ── ask string ────────────────────────────────────────────────────────
    @staticmethod
    def askstring(parent, title, prompt, show=None):
        result = [None]
        dlg = tk.Toplevel(parent)
        dlg.title(title)
        dlg.configure(bg="#1e1e1e")
        dlg.resizable(False, False)
        dlg.transient(parent)
        dlg.update_idletasks()
        try:
            dlg.grab_set()
        except Exception:
            pass

        tk.Label(
            dlg,
            text=prompt,
            bg="#1e1e1e",
            fg="#d4d4d4",
            font=("DejaVu Sans", 8),
            wraplength=280,
            justify="left",
            padx=16,
            pady=12,
        ).pack(anchor="w")

        var = tk.StringVar()
        ent_kw = dict(
            textvariable=var,
            bg="#141414",
            fg="#d4d4d4",
            insertbackground="#d4d4d4",
            relief="flat",
            font=("DejaVu Sans Mono", 8),
            width=32,
            highlightthickness=1,
            highlightbackground="#2d2d2d",
        )
        if show:
            ent_kw["show"] = show
        ent = tk.Entry(dlg, **ent_kw)
        ent.pack(padx=16, pady=4)
        ent.focus_set()

        btn_row = tk.Frame(dlg, bg="#1e1e1e", pady=8)
        btn_row.pack()

        def _ok(e=None):
            result[0] = var.get() or None
            dlg.destroy()

        def _cancel():
            dlg.destroy()

        ent.bind("<Return>", _ok)
        ent.bind("<Escape>", lambda e: _cancel())

        for text, cmd, fg in [("OK", _ok, "#0078d4"), ("Cancel", _cancel, "#6e7681")]:
            b = tk.Label(
                btn_row,
                text=text,
                bg="#252526",
                fg=fg,
                font=("DejaVu Sans", 8, "bold"),
                padx=12,
                pady=4,
                cursor="hand2",
                relief="flat",
                highlightthickness=1,
                highlightbackground="#2d2d2d",
            )
            b.pack(side="left", padx=6)
            b.bind("<Button-1>", lambda e, c=cmd: c())
            b.bind("<Enter>", lambda e, w=b: w.config(fg="white"))
            b.bind("<Leave>", lambda e, w=b, f=fg: w.config(fg=f))

        dlg.update_idletasks()
        try:
            px, py = parent.winfo_rootx(), parent.winfo_rooty()
            pw, ph = parent.winfo_width(), parent.winfo_height()
            w, h = dlg.winfo_width(), dlg.winfo_height()
            dlg.geometry(f"+{px + (pw - w) // 2}+{py + (ph - h) // 2}")
        except Exception:
            pass
        parent.wait_window(dlg)
        return result[0]
