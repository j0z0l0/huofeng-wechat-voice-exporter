# -*- coding: utf-8 -*-
"""火丰微信语音导出工具 — 桌面界面（Windows）
视觉规范：浅灰底 + 白色卡片，单一强调色，8pt 间距，无装饰性图标/emoji。
"""
import os, sys, re, queue, threading, datetime, webbrowser
import tkinter as tk
from tkinter import ttk, filedialog, messagebox

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

ANSI = re.compile(r"\x1b\[[0-9;]*m")

PAGE_BG   = "#F4F5F7"
SURFACE   = "#FFFFFF"
BORDER    = "#E3E5E8"
DIVIDER   = "#EDEEF0"
INK       = "#1D2129"
SECOND    = "#6B7280"
TERTIARY  = "#9AA0A6"
ACCENT    = "#0B8F5A"
ACCENT_H  = "#0A7E50"
ACCENT_P  = "#086944"
TINT      = "#F2FAF5"
TINT_SOFT = "#F3FAF6"
WARN      = "#9A6B12"
FIELD_BG  = "#F7F8FA"
DISABLED  = "#C4C8CE"

FONT_UI   = "Microsoft YaHei UI"


class RoundedButton(tk.Canvas):
    """圆角按钮：主按钮实心、描边按钮白底、文字按钮无底"""
    def __init__(self, parent, text, command=None, kind="primary",
                 width=120, height=36, font_size=10, bold=True):
        super().__init__(parent, width=width, height=height,
                         bg=parent["bg"], highlightthickness=0, bd=0)
        self.kind = kind
        self.command = command
        self.enabled = True
        self.font = (FONT_UI, font_size, "bold" if bold else "normal")
        self.text = text
        self.w, self.h = width, height
        self._draw()
        self.bind("<Enter>", self._on_enter)
        self.bind("<Leave>", self._on_leave)
        self.bind("<Button-1>", self._on_press)
        self.bind("<ButtonRelease-1>", self._on_release)

    def _palette(self):
        if not self.enabled:
            if self.kind == "primary":
                return "#E5E6E8", "#9AA0A6", ""
            return "", DISABLED, ""
        if self.kind == "primary":
            return ACCENT, "#FFFFFF", ""
        if self.kind == "outline":
            return SURFACE, INK, BORDER
        return "", SECOND, ""

    def _draw(self):
        self.delete("all")
        fill, fg, outline = self._palette()
        if self.kind in ("primary", "outline"):
            r = 6
            pts = [r, 0, self.w - r, 0, self.w, 0, self.w, r, self.w, self.h - r,
                   self.w, self.h, self.w - r, self.h, r, self.h, 0, self.h,
                   0, self.h - r, 0, r, 0, 0]
            self.create_polygon(pts, smooth=True, splinesteps=12,
                                fill=fill or SURFACE, outline=outline or fill, width=1)
        self.create_text(self.w / 2, self.h / 2, text=self.text, fill=fg, font=self.font)

    def set_text(self, text):
        self.text = text
        self._draw()

    def set_enabled(self, on):
        self.enabled = bool(on)
        self.configure(cursor="hand2" if self.enabled else "")
        self._draw()

    def _on_enter(self, e):
        if not self.enabled:
            return
        if self.kind == "primary":
            self.delete("all")
            r = 6
            pts = [r, 0, self.w - r, 0, self.w, 0, self.w, r, self.w, self.h - r,
                   self.w, self.h, self.w - r, self.h, r, self.h, 0, self.h,
                   0, self.h - r, 0, r, 0, 0]
            self.create_polygon(pts, smooth=True, splinesteps=12,
                                fill=ACCENT_H, outline=ACCENT_H, width=1)
            self.create_text(self.w / 2, self.h / 2, text=self.text,
                             fill="#FFFFFF", font=self.font)
        elif self.kind == "outline":
            self.configure(bg=TINT_SOFT)

    def _on_leave(self, e):
        if self.kind == "outline":
            self.configure(bg=self.master["bg"])
        self._draw()

    def _on_press(self, e):
        if not self.enabled or self.kind != "primary":
            return
        self.delete("all")
        r = 6
        pts = [r, 0, self.w - r, 0, self.w, 0, self.w, r, self.w, self.h - r,
               self.w, self.h, self.w - r, self.h, r, self.h, 0, self.h,
               0, self.h - r, 0, r, 0, 0]
        self.create_polygon(pts, smooth=True, splinesteps=12,
                            fill=ACCENT_P, outline=ACCENT_P, width=1)
        self.create_text(self.w / 2, self.h / 2, text=self.text,
                         fill="#FFFFFF", font=self.font)

    def _on_release(self, e):
        if not self.enabled:
            return
        self._draw()
        if self.command:
            self.command()


class TextButton(tk.Label):
    def __init__(self, parent, text, command=None, color=None, size=9):
        super().__init__(parent, text=text, bg=parent["bg"], fg=color or SECOND,
                         font=(FONT_UI, size), cursor="hand2", padx=8, pady=4)
        self.command = command
        self.normal_fg = color or SECOND
        self.bind("<Enter>", lambda e: self.configure(fg=ACCENT))
        self.bind("<Leave>", lambda e: self.configure(fg=self.normal_fg))
        self.bind("<Button-1>", lambda e: command() if command else None)


class Segmented(tk.Frame):
    """文字切换 + 底部细线指示，避免方块堆叠"""
    def __init__(self, parent, options, variable, bg=SURFACE):
        super().__init__(parent, bg=bg)
        self.var = variable
        self.items = {}
        for label, value in options:
            box = tk.Frame(self, bg=bg)
            box.pack(side="left", padx=(0, 18))
            lb = tk.Label(box, text=label, bg=bg, fg=SECOND,
                          font=(FONT_UI, 9), cursor="hand2", pady=4)
            lb.pack()
            ind = tk.Frame(box, bg=bg, height=2)
            ind.pack(fill="x")
            lb.bind("<Button-1>", lambda e, v=value: self._set(v))
            self.items[value] = (lb, ind)
        self._set(variable.get())

    def _set(self, value):
        self.var.set(value)
        for v, (lb, ind) in self.items.items():
            if v == value:
                lb.configure(fg=INK, font=(FONT_UI, 9, "bold"))
                ind.configure(bg=ACCENT)
            else:
                lb.configure(fg=SECOND, font=(FONT_UI, 9))
                ind.configure(bg=SURFACE)


class SelectBox(tk.Frame):
    """自绘下拉框：白底细边，替代 ttk.Combobox"""
    def __init__(self, parent, values, width=260, height=30, bg=SURFACE, on_change=None):
        super().__init__(parent, bg=bg, highlightthickness=1,
                         highlightbackground=BORDER, highlightcolor=BORDER, width=width, height=height)
        self.pack_propagate(False)
        self.on_change = on_change
        self._value = ""
        self.label = tk.Label(self, text="", bg=bg, fg=INK, anchor="w",
                              font=(FONT_UI, 9), padx=9, pady=5, cursor="hand2")
        self.label.pack(side="left", fill="both", expand=True)
        self.caret = tk.Label(self, text="▾", bg=bg, fg=TERTIARY,
                              font=(FONT_UI, 8), padx=7, cursor="hand2")
        self.caret.pack(side="right")
        self.menu = tk.Menu(self, tearoff=0, font=(FONT_UI, 9),
                            bg=SURFACE, fg=INK, activebackground=TINT,
                            activeforeground=INK, bd=0)
        self._values = []
        for w in (self, self.label, self.caret):
            w.bind("<Button-1>", self._popup)
        self.set_values(values)

    def set_values(self, values):
        self._values = list(values)
        self.menu.delete(0, "end")
        for i, v in enumerate(self._values):
            self.menu.add_command(label=v, command=lambda i=i: self._choose(i))
        if self._values and not self._value:
            self.set(self._values[0])

    def set(self, text):
        self._value = text
        self.label.configure(text=text)

    def get(self):
        return self._value

    def _popup(self, event=None):
        if not self._values:
            return
        self.menu.tk_popup(self.winfo_rootx(), self.winfo_rooty() + self.winfo_height())

    def _choose(self, i):
        self.set(self._values[i])
        if self.on_change:
            self.on_change()



class TabBar(tk.Frame):
    def __init__(self, parent, tabs, on_change, bg=SURFACE):
        super().__init__(parent, bg=bg)
        self.on_change = on_change
        self.items = {}
        for key, label in tabs:
            box = tk.Frame(self, bg=bg)
            box.pack(side="left", padx=(0, 26))
            lb = tk.Label(box, text=label, bg=bg, fg=SECOND,
                          font=(FONT_UI, 10), cursor="hand2", padx=1, pady=8)
            lb.pack()
            ind = tk.Frame(box, bg=bg, height=2)
            ind.pack(fill="x")
            lb.bind("<Button-1>", lambda e, k=key: self.select(k))
            self.items[key] = (box, lb, ind)
        self.active = None

    def select(self, key):
        for k, (box, lb, ind) in self.items.items():
            if k == key:
                lb.configure(fg=INK, font=(FONT_UI, 10, "bold"))
                ind.configure(bg=ACCENT)
            else:
                lb.configure(fg=SECOND, font=(FONT_UI, 10))
                ind.configure(bg=SURFACE)
        self.active = key
        self.on_change(key)


class StatusDot(tk.Canvas):
    def __init__(self, parent, bg=SURFACE):
        super().__init__(parent, width=8, height=8, bg=bg, highlightthickness=0)
        self.dot = self.create_oval(0, 0, 8, 8, fill=TERTIARY, outline="")

    def set(self, color):
        self.itemconfigure(self.dot, fill=color)


class App:
    def __init__(self, root):
        self.root = root
        self.q = queue.Queue()
        self.fav_items = []
        self.chat_items = []
        self.chat_index = []
        self.get_voice = None
        self.busy = False
        self.active = "chat"
        self._build_ui()
        self.root.after(60, self._drain)
        self.load()

    # ---------------- UI ----------------
    def _build_ui(self):
        self.root.title("火丰微信语音导出工具")
        sw, sh = self.root.winfo_screenwidth(), self.root.winfo_screenheight()
        self.root.geometry("%dx%d+%d+%d" % (min(sw - 60, 1040), min(sh - 60, 820), 40, 40))
        self.root.minsize(860, 600)
        self.root.configure(bg=PAGE_BG)
        try:
            self.root.iconbitmap(os.path.join(HERE, "app.ico"))
        except Exception:
            pass

        style = ttk.Style()
        try:
            style.theme_use("clam")
        except Exception:
            pass
        style.configure("Voice.Treeview", background=SURFACE, fieldbackground=SURFACE,
                        foreground=INK, rowheight=34, borderwidth=0,
                        font=(FONT_UI, 10))
        style.layout("Voice.Treeview", [("Voice.Treeview.treearea", {"sticky": "nswe"})])
        style.configure("Voice.Treeview.Heading", background=SURFACE, foreground=TERTIARY,
                        font=(FONT_UI, 9), relief="flat", borderwidth=0, padding=(2, 6))
        style.map("Voice.Treeview.Heading", background=[("active", SURFACE)])
        style.map("Voice.Treeview",
                  background=[("selected", TINT)], foreground=[("selected", INK)])
        style.configure("Vertical.TScrollbar", width=8, arrowsize=0, gripcount=0,
                        background="#D6D9DE", darkcolor=SURFACE, lightcolor=SURFACE,
                        troughcolor=SURFACE, bordercolor=SURFACE, arrowcolor=SURFACE)
        style.layout("Vertical.TScrollbar", [
            ("Vertical.TScrollbar.trough", {"children": [
                ("Vertical.TScrollbar.thumb", {"expand": "1", "sticky": "nswe"})],
             "sticky": "ns"})])
        style.configure("Thin.Horizontal.TProgressbar", thickness=3,
                        troughcolor="#EDEEF0", background=ACCENT, borderwidth=0)
        style.configure("TCombobox", fieldbackground=FIELD_BG, background=FIELD_BG,
                        foreground=INK, bordercolor=BORDER, lightcolor=BORDER,
                        darkcolor=BORDER, arrowcolor=SECOND, padding=4)

        header = tk.Frame(self.root, bg=PAGE_BG)
        header.pack(fill="x", padx=(40, 24), pady=(14, 8))
        left = tk.Frame(header, bg=PAGE_BG)
        left.pack(side="left")
        self.logo_img = tk.PhotoImage(file=os.path.join(HERE, "logo_40.png"))
        tk.Label(left, image=self.logo_img, bg=PAGE_BG, bd=0).pack(
            side="left", padx=(0, 10), pady=(1, 0))
        texts = tk.Frame(left, bg=PAGE_BG)
        texts.pack(side="left")
        tk.Label(texts, text="火丰微信语音导出工具", bg=PAGE_BG, fg=INK,
                 font=(FONT_UI, 14, "bold")).pack(anchor="w")
        tk.Label(texts, text="导出聊天与收藏中的语音文件", bg=PAGE_BG, fg=TERTIARY,
                 font=(FONT_UI, 9)).pack(anchor="w", pady=(3, 0))
        right = tk.Frame(header, bg=PAGE_BG)
        right.pack(side="right")
        self.status_dot = StatusDot(right, bg=PAGE_BG)
        self.status_dot.pack(side="left", pady=(2, 0))
        self.dot_text = tk.Label(right, text="正在检测微信", bg=PAGE_BG, fg=SECOND,
                                 font=(FONT_UI, 9))
        self.dot_text.pack(side="left", padx=(6, 0))

        card = tk.Frame(self.root, bg=SURFACE, highlightbackground=BORDER,
                        highlightthickness=1)
        card.pack(fill="both", expand=True, padx=24, pady=(0, 8))

        top = tk.Frame(card, bg=SURFACE)
        top.pack(fill="x", padx=18, pady=(2, 0))
        self.tabbar = TabBar(top, [("chat", "聊天语音"), ("fav", "收藏语音")],
                             self._switch_tab, bg=SURFACE)
        self.tabbar.pack(side="left")
        TextButton(top, "刷新", self.load, color=SECOND).pack(side="right", pady=2)
        tk.Frame(card, bg=DIVIDER, height=1).pack(fill="x", padx=18)

        body = tk.Frame(card, bg=SURFACE)
        body.pack(fill="both", expand=True, padx=18, pady=(6, 0))

        self.page_chat = tk.Frame(body, bg=SURFACE)
        cbar = tk.Frame(self.page_chat, bg=SURFACE)
        cbar.pack(fill="x", pady=(0, 6))
        tk.Label(cbar, text="会话", bg=SURFACE, fg=TERTIARY,
                 font=(FONT_UI, 9)).pack(side="left")
        self.chat_box = SelectBox(cbar, [], width=250, on_change=self._on_chat_select)
        self.chat_box.pack(side="left", padx=(8, 12))
        self.chat_info = tk.Label(cbar, text="", bg=SURFACE, fg=TERTIARY,
                                  font=(FONT_UI, 9))
        self.chat_info.pack(side="right")
        self.tree_chat = self._make_tree(self.page_chat, (
            ("ctime", "时间", 0.30, "w"),
            ("csender", "发送人", 0.34, "w"),
            ("cdur", "时长", 0.16, "center"),
            ("cstate", "状态", 0.20, "center")))

        self.page_fav = tk.Frame(body, bg=SURFACE)
        fbar = tk.Frame(self.page_fav, bg=SURFACE)
        fbar.pack(fill="x", pady=(0, 6))
        self.summary = tk.Label(fbar, text="", bg=SURFACE, fg=TERTIARY,
                                font=(FONT_UI, 9))
        self.summary.pack(side="left")
        self.tree = self._make_tree(self.page_fav, (
            ("src", "来源", 0.34, "w"),
            ("time", "收藏时间", 0.28, "w"),
            ("dur", "时长", 0.16, "center"),
            ("state", "状态", 0.22, "center")))

        self.page_chat.pack(fill="both", expand=True)

        bottom = tk.Frame(card, bg=SURFACE)
        bottom.pack(side="bottom", fill="x", before=body)

        actions = tk.Frame(bottom, bg=SURFACE)
        actions.pack(side="bottom", fill="x", padx=18, pady=(8, 10))
        self.sel_label = tk.Label(actions, text="", bg=SURFACE, fg=TERTIARY,
                                  font=(FONT_UI, 9))
        self.sel_label.pack(side="left")
        self.btn_export = RoundedButton(actions, "开始导出", self.export,
                                       kind="primary", width=124, height=36, font_size=10)
        self.btn_export.pack(side="right")
        self.btn_capture = RoundedButton(actions, "捕获云端", self.capture,
                                         kind="outline", width=104, height=36,
                                         font_size=9, bold=False)
        self.btn_capture.pack(side="right", padx=(0, 10))
        self.btn_none = TextButton(actions, "全不选", lambda: self._select(False))
        self.btn_none.pack(side="right", padx=(0, 2))
        self.btn_all = TextButton(actions, "全选", lambda: self._select(True), color=ACCENT)
        self.btn_all.pack(side="right")

        settings = tk.Frame(bottom, bg=SURFACE)
        settings.pack(side="top", fill="x", padx=18, pady=(10, 0))

        row1 = tk.Frame(settings, bg=SURFACE)
        row1.pack(fill="x")
        tk.Label(row1, text="格式", bg=SURFACE, fg=TERTIARY,
                 font=(FONT_UI, 9)).pack(side="left")
        self.fmt = tk.StringVar(value="both")
        Segmented(row1, [("silk + wav", "both"), ("仅 silk", "silk"), ("仅 wav", "wav")],
                  self.fmt).pack(side="left", padx=(10, 26))
        tk.Label(row1, text="降噪", bg=SURFACE, fg=TERTIARY,
                 font=(FONT_UI, 9)).pack(side="left")
        self.dn_box = SelectBox(row1, ["关闭", "轻度", "较强"], width=84)
        self.dn_box.pack(side="left", padx=(10, 0))
        self.dn_box.set("关闭")

        row2 = tk.Frame(settings, bg=SURFACE)
        row2.pack(fill="x", pady=(6, 0))
        tk.Label(row2, text="保存到", bg=SURFACE, fg=TERTIARY,
                 font=(FONT_UI, 9)).pack(side="left")
        self.out_var = tk.StringVar(value=self._default_out())
        tk.Entry(row2, textvariable=self.out_var, relief="flat", bg=FIELD_BG, fg=INK,
                 font=(FONT_UI, 9), highlightthickness=1,
                 highlightbackground=BORDER, highlightcolor=ACCENT,
                 insertbackground=INK).pack(side="left", fill="x", expand=True,
                                            padx=(10, 10), ipady=6)
        TextButton(row2, "更改", self._choose_dir, color=ACCENT, size=9).pack(side="right")

        tk.Frame(bottom, bg=DIVIDER, height=1).pack(side="top", fill="x", padx=18)

        status = tk.Frame(self.root, bg=PAGE_BG)
        status.pack(fill="x", padx=(40, 24), pady=(2, 10))
        row = tk.Frame(status, bg=PAGE_BG)
        row.pack(fill="x")
        self.status = tk.Label(row, text="准备中", bg=PAGE_BG, fg=TERTIARY,
                               anchor="w", font=(FONT_UI, 9))
        self.status.pack(side="left", fill="x", expand=True)
        link = tk.Label(row, text="Ai易道场（aiydc.com） & 火丰工作室",
                        bg=PAGE_BG, fg=SECOND, cursor="hand2",
                        font=(FONT_UI, 9, "underline"))
        link.pack(side="right")
        link.bind("<Enter>", lambda e: link.configure(fg=ACCENT))
        link.bind("<Leave>", lambda e: link.configure(fg=SECOND))
        link.bind("<Button-1>", lambda e: webbrowser.open("https://www.aiydc.com"))
        self.site_link = link
        self.pbar = ttk.Progressbar(status, mode="determinate", maximum=100,
                                    style="Thin.Horizontal.TProgressbar")
        self.pbar.pack(fill="x", pady=(5, 0))

        self.tabbar.select("chat")

    def _make_tree(self, parent, cols):
        wrap = tk.Frame(parent, bg=SURFACE)
        wrap.pack(fill="both", expand=True)
        tree = ttk.Treeview(wrap, columns=[c[0] for c in cols], show="headings",
                            selectmode="extended", style="Voice.Treeview", height=7)
        for key, title, ratio, anchor in cols:
            tree.heading(key, text=title, anchor=anchor)
            tree.column(key, width=int(700 * ratio), anchor=anchor, stretch=False)
        sb = ttk.Scrollbar(wrap, orient="vertical", command=tree.yview,
                           style="Vertical.TScrollbar")
        tree.configure(yscrollcommand=sb.set)
        tree.pack(side="left", fill="both", expand=True)
        sb.pack(side="right", fill="y")
        tree.bind("<<TreeviewSelect>>", lambda e: self.buttons_state())
        tree.bind("<Configure>", lambda e: self._fit(tree, cols))
        tree.tag_configure("cloud", foreground=WARN)
        return tree

    def _fit(self, tree, cols):
        try:
            w = tree.winfo_width()
            if w < 200:
                return
            for key, title, ratio, anchor in cols:
                tree.column(key, width=int(w * ratio))
        except Exception:
            pass

    def _default_out(self):
        base = os.path.join(os.path.expanduser("~"), "Desktop")
        if not os.path.isdir(base):
            base = os.path.expanduser("~")
        return os.path.join(base, "微信语音导出_" + datetime.date.today().strftime("%Y%m%d"))

    def _switch_tab(self, key):
        self.active = key
        if key == "chat":
            self.page_fav.pack_forget()
            self.page_chat.pack(fill="both", expand=True)
        else:
            self.page_chat.pack_forget()
            self.page_fav.pack(fill="both", expand=True)
        self.buttons_state()

    # ---------------- 队列 ----------------
    def _drain(self):
        try:
            while True:
                kind, payload = self.q.get_nowait()
                if kind in ("log", "status"):
                    self._set_status(payload)
                elif kind == "progress":
                    cur, total = payload
                    self.pbar["maximum"] = max(total, 1)
                    self.pbar["value"] = cur
                elif kind == "dot":
                    t, c = payload
                    self.dot_text.configure(text=t)
                    self.status_dot.set(c)
                elif kind == "need_key":
                    self._ask_key(*payload)
                elif kind == "loaded":
                    self._on_loaded(*payload)
                elif kind == "chat_list":
                    self._fill_chat(payload)
                elif kind == "done":
                    self._on_done(payload)
                elif kind == "fatal":
                    self._fatal(payload)
        except queue.Empty:
            pass
        self.root.after(60, self._drain)

    def _set_status(self, text):
        if text:
            self.status.configure(text=text[:120])

    def _fatal(self, msg):
        self.busy = False
        self._set_status(msg)
        self.dot_text.configure(text="未连接")
        self.status_dot.set("#C0392B")
        messagebox.showerror("提示", msg)

    # ---------------- 加载 ----------------
    def load(self):
        if self.busy:
            return
        self.busy = True
        self.btn_export.set_enabled(False)
        self.dot_text.configure(text="正在检测微信")
        self.status_dot.set(TERTIARY)
        threading.Thread(target=self._load_worker, daemon=True).start()

    def _load_worker(self):
        import core
        rd, acc = core.probe_wechat()
        if not rd:
            self.q.put(("fatal", "未找到微信数据目录。\n请确认已安装微信 4.0 并登录过。"))
            return
        ok, kh = core.has_valid_key(rd, acc)
        if not ok:
            self.q.put(("dot", ("需要重启微信", WARN)))
            self.q.put(("need_key", (rd, acc)))
            return
        self._do_load(rd, acc, kh)

    def _do_load(self, rd, acc, kh):
        import core
        self.q.put(("dot", ("已连接微信", ACCENT)))
        self.q.put(("status", "正在读取数据"))
        dec, fav_items, get_voice = core.load_voice_list(rd, acc, kh)
        idx = core.load_chat_index(dec)
        svr = core.media_svr_set(dec)
        self._dec = dec
        self._svr = svr
        self.get_voice = get_voice
        self.q.put(("loaded", (fav_items, idx)))

    def _ask_key(self, rd, acc):
        self.busy = False
        msg = ("获取数据库密钥需要先重启一次微信：\n\n"
               "1. 点「确定」后，工具会自动关闭微信\n"
               "2. 请重新打开微信并扫码登录\n"
               "3. 工具会自动完成密钥提取和导出准备\n\n"
               "（只需一次，之后会记住密钥）")
        if not messagebox.askokcancel("需要重启微信", msg):
            self._set_status("已取消")
            self.dot_text.configure(text="未连接")
            self.status_dot.set("#C0392B")
            return
        self.busy = True
        threading.Thread(target=self._key_worker, args=(rd, acc), daemon=True).start()

    def _key_worker(self, rd, acc):
        import core
        self.q.put(("status", "正在关闭微信"))
        kh = core.extract_key(rd, acc)
        if not kh:
            self.q.put(("fatal", "未能获取数据库密钥。请重新打开微信登录后点「刷新」。"))
            return
        self._do_load(rd, acc, kh)

    def _on_loaded(self, fav_items, idx):
        self.fav_items = fav_items
        self.chat_index = idx
        local = sum(1 for x in fav_items if x["local"])
        self.summary.configure(text="%d 条语音 · 本地可导出 %d 条 · 需播放 %d 条"
                                    % (len(fav_items), local, len(fav_items) - local))
        self._fill_tree(self.tree, [
            ((it.get("srcname") or it.get("realchat") or it.get("fromusr") or "未知"),
             self._fmt_time(it.get("fav_time")),
             "%d 秒" % int(it["duration"] / 1000 + 0.5) if it.get("duration") else "—",
             "本地" if it["local"] else "需播放")
            for it in fav_items])
        self.tree.selection_set(self.tree.get_children())

        names = ["%s    %d 条" % (x["name"], x["count"]) for x in idx]
        self.chat_box.set_values(names)
        if names:
            self.chat_box.set(names[0])
            self.busy = False
            self._load_chat_voices(0)
            return
        self.busy = False
        self.buttons_state()
        self._set_status("没有找到聊天语音")

    def _chat_index_current(self):
        name = self.chat_box.get()
        try:
            return self.chat_box._values.index(name)
        except ValueError:
            return -1

    def _on_chat_select(self, event=None):
        i = self._chat_index_current()
        if i >= 0:
            self._load_chat_voices(i)

    def _load_chat_voices(self, i):
        if self.busy:
            return
        self.busy = True
        self.chat_info.configure(text="正在读取")
        threading.Thread(target=self._chat_worker, args=(i,), daemon=True).start()

    def _chat_worker(self, i):
        import core
        info = self.chat_index[i]
        items = core.load_chat_voices(self._dec, info["table"], info["name"], self._svr)
        self.q.put(("chat_list", (i, items)))

    def _fill_chat(self, payload):
        i, items = payload
        self.chat_items = items
        local = sum(1 for x in items if x["local"])
        self.chat_info.configure(text="%d 条 · 本地 %d 条" % (len(items), local))
        self._fill_tree(self.tree_chat, [
            (self._fmt_time(it.get("fav_time")),
             it.get("sender") or "—",
             "%d 秒" % int(it["duration"] / 1000 + 0.5) if it.get("duration") else "—",
             "本地" if it["local"] else "需播放")
            for it in items])
        self.tree_chat.selection_set(self.tree_chat.get_children())
        self.busy = False
        self.btn_export.set_enabled(True)
        self.buttons_state()
        self._set_status("已载入「%s」%d 条语音" % (self.chat_index[i]["name"], len(items)))
        self.pbar["value"] = 0

    def _fill_tree(self, tree, rows):
        tree.delete(*tree.get_children())
        for index, vals in enumerate(rows):
            tree.insert("", "end", iid=str(index), values=vals,
                        tags=() if vals[-1] == "本地" else ("cloud",))

    def _fmt_time(self, ts):
        if not ts:
            return "—"
        dt = datetime.datetime.fromtimestamp(ts)
        if dt.date() == datetime.date.today():
            return "今天 " + dt.strftime("%H:%M")
        return dt.strftime("%Y-%m-%d %H:%M")

    def _active_tree(self):
        return self.tree_chat if self.active == "chat" else self.tree

    def buttons_state(self):
        if not hasattr(self, "tree_chat"):
            return
        tree = self._active_tree()
        sel = tree.selection()
        if tree is self.tree:
            cloud = sum(1 for i in sel if not self.fav_items[int(i)]["local"])
            self.btn_capture.set_enabled(bool(cloud))
        else:
            self.btn_capture.set_enabled(False)
        if hasattr(self, "sel_label"):
            total = len(self.fav_items) if tree is self.tree else len(self.chat_items)
            self.sel_label.configure(
                text=("已选 %d / %d 条" % (len(sel), total)) if sel else "未选择")

    def _select(self, on):
        tree = self._active_tree()
        if on:
            tree.selection_set(tree.get_children())
        else:
            tree.selection_remove(*tree.get_children())
        self.buttons_state()

    def _choose_dir(self):
        d = filedialog.askdirectory(initialdir=self.out_var.get() or os.path.expanduser("~"))
        if d:
            self.out_var.set(d)

    def _opts(self):
        fmts = {"both": ["silk", "wav"], "silk": ["silk"], "wav": ["wav"]}[self.fmt.get()]
        dn = {"关闭": 0, "轻度": 1, "较强": 2}[self.dn_box.get()]
        return fmts, dn

    # ---------------- 导出 ----------------
    def export(self):
        if self.busy:
            return
        tree = self._active_tree()
        sel = tree.selection()
        if not sel:
            messagebox.showinfo("提示", "请先选择要导出的语音。")
            return
        out = self.out_var.get().strip() or self._default_out()
        fmts, dn = self._opts()
        is_chat = tree is self.tree_chat
        items = ([self.chat_items[int(i)] for i in sel] if is_chat
                 else [self.fav_items[int(i)] for i in sel])
        local = [x for x in items if x["local"]]
        if not local:
            messagebox.showinfo("提示", "选中的语音都没有本地数据。\n请在微信里播放后再试。")
            return
        self.busy = True
        self.btn_export.set_enabled(False)
        self._set_status("正在导出 %d 条" % len(local))
        if is_chat:
            title = self.chat_index[self._chat_index_current()]["name"]
            threading.Thread(target=self._export_chat_worker,
                             args=(local, out, title, fmts, dn), daemon=True).start()
        else:
            threading.Thread(target=self._export_worker,
                             args=(local, out, fmts, dn), daemon=True).start()

    def _export_worker(self, items, out, fmts, dn):
        import core
        saved, skipped = core.export_items(items, self.get_voice, out, fmts, dn,
                                           progress=lambda i, n, it: self.q.put(("progress", (i, n))))
        self.q.put(("done", ("export", saved, skipped, out)))

    def _export_chat_worker(self, items, out, title, fmts, dn):
        import core
        saved, skipped = core.export_chat_items(items, self.get_voice, out, title, fmts, dn,
                                                progress=lambda i, n, it: self.q.put(("progress", (i, n))))
        dest = out
        self.q.put(("done", ("export", saved, skipped, dest)))

    def _on_done(self, payload):
        kind = payload[0]
        self.busy = False
        self.btn_export.set_enabled(True)
        self.buttons_state()
        if kind == "export":
            saved, skipped, out = payload[1], payload[2], payload[3]
            self.pbar["value"] = self.pbar["maximum"]
            self._set_status("导出完成，共 %d 个文件" % len(saved))
            msg = "已导出 %d 个文件。" % len(saved)
            if skipped:
                msg += "\n另有 %d 条因没有本地数据被跳过。" % len(skipped)
            messagebox.showinfo("导出完成", msg + "\n\n保存位置：\n" + out)
        elif kind == "capture":
            captured, remaining = payload[1], payload[2]
            self.pbar["value"] = self.pbar["maximum"]
            if captured:
                messagebox.showinfo("捕获完成", "已捕获 %d 条，剩余 %d 条。"
                                    % (len(captured), len(remaining)))
                self.load()
            else:
                messagebox.showinfo("捕获完成", "本轮没有捕获到匹配的语音。\n请确认已在微信里播放过选中的语音。")

    # ---------------- 云端捕获 ----------------
    def capture(self):
        if self.busy:
            return
        if self.active != "fav":
            messagebox.showinfo("提示", "聊天语音都已在本地，无需捕获。")
            return
        sel = self.tree.selection()
        items = [self.fav_items[int(i)] for i in sel if not self.fav_items[int(i)]["local"]]
        if not items:
            messagebox.showinfo("提示", "请先选择标记为「需播放」的收藏语音。")
            return
        if not messagebox.askokcancel(
                "捕获云端语音",
                "即将扫描微信内存。\n\n请先在微信「收藏」里播放选中的 %d 条语音，\n播放完再点「确定」。\n\n（扫描约 30 秒）" % len(items)):
            return
        out = self.out_var.get().strip() or self._default_out()
        fmts, dn = self._opts()
        import core
        core.ex.OUT_DIR = out
        core.ex.EXPORT_FMT = fmts
        core.ex.DENOISE = dn
        self.busy = True
        self._set_status("正在扫描微信内存")
        threading.Thread(target=self._capture_worker, args=(items,), daemon=True).start()

    def _capture_worker(self, items):
        import core
        try:
            captured, remaining = core.capture_items(
                items, progress=lambda i, n, it: self.q.put(("progress", (i, n))))
            self.q.put(("done", ("capture", captured, remaining)))
        except Exception:
            self.q.put(("done", ("capture", [], items)))


def main():
    try:
        import ctypes
        ctypes.windll.shcore.SetProcessDpiAwareness(1)
    except Exception:
        try:
            ctypes.windll.user32.SetProcessDPIAware()
        except Exception:
            pass

    import core
    work = os.path.join(os.path.expanduser("~"), ".wxvoice")
    core.set_work_dir(work)
    old_key = os.path.join(HERE, "_work", "key_windows.txt")
    new_key = os.path.join(work, "key_windows.txt")
    if os.path.exists(old_key) and not os.path.exists(new_key):
        try:
            import shutil
            shutil.copyfile(old_key, new_key)
        except Exception:
            pass

    q = queue.Queue()
    sys.stdout = QWriter(q)
    sys.stderr = QWriter(q)
    root = tk.Tk()
    app = App(root)
    if os.environ.get("WXVOICE_TAB") == "fav":
        app.tabbar.select("fav")

    def on_close():
        if app.busy and not messagebox.askokcancel("退出", "任务正在进行，确定退出吗？"):
            return
        root.destroy()

    root.protocol("WM_DELETE_WINDOW", on_close)
    root.mainloop()


class QWriter:
    def __init__(self, q):
        self.q = q

    def write(self, s):
        if s and s.strip():
            self.q.put(("log", ANSI.sub("", s).strip()))

    def flush(self):
        pass

    def isatty(self):
        return False


if __name__ == "__main__":
    main()












