# -*- coding: utf-8 -*-
"""心肺听诊模拟训练系统 —— 主程序（Tkinter + 纯 Python 3D 渲染）"""
import os
import sys
import math
import random
import tkinter as tk
from tkinter import ttk

import content
import body3d
import spatial
from sound import SoundPlayer

APP_NAME = "心肺听诊模拟训练系统"
FONT = "Microsoft YaHei UI"

BG = "#0d141d"
PANEL = "#131c27"
PANEL2 = "#18232f"
LINE = "#24313f"
TEXT = "#dbe6f0"
DIM = "#8aa0b4"
ACCENT = "#3fd0c0"
ACCENT2 = "#4aa8ff"
OK = "#57d98a"
BAD = "#ff6b6b"
WARN = "#ffb74d"


def resource_path(*parts):
    """定位资源：允许在 exe 同目录放置同名文件（如 sounds\01.wav）覆盖内置资源。"""
    if parts:
        if getattr(sys, "frozen", False):
            ext_base = os.path.dirname(os.path.abspath(sys.executable))
        else:
            ext_base = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        ext = os.path.join(ext_base, *parts)
        if os.path.exists(ext):
            return ext
    base = getattr(sys, "_MEIPASS", None)
    if base:
        return os.path.join(base, *parts)
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    return os.path.join(root, *parts)


class FlatButton(tk.Label):
    """扁平按钮（Label 实现，方便配色）。"""

    def __init__(self, master, text, command=None, bg=PANEL2, fg=TEXT,
                 hover="#223243", font=None, padx=14, pady=8, **kw):
        super().__init__(master, text=text, bg=bg, fg=fg, padx=padx, pady=pady,
                         cursor="hand2", font=font or (FONT, 11), **kw)
        self._bg = bg
        self._hover = hover
        self._cmd = command
        self.bind("<Enter>", lambda e: self.config(bg=self._hover))
        self.bind("<Leave>", lambda e: self.config(bg=self._bg))
        self.bind("<Button-1>", self._click)

    def _click(self, _e=None):
        if os.environ.get("AUS_DEBUG"):
            try:
                with open("/tmp/click.log", "a") as f:
                    f.write("CLICK %s\n" % self.cget("text"))
            except Exception:
                pass
        if self._cmd:
            self._cmd()

    def set_colors(self, bg, fg=TEXT, hover=None):
        self._bg = bg
        self._hover = hover or bg
        self.config(bg=bg, fg=fg)


class App(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title(APP_NAME)
        self.configure(bg=BG)
        try:
            self.state("zoomed")
        except Exception:
            sw, sh = self.winfo_screenwidth(), self.winfo_screenheight()
            self.geometry("%dx%d+24+10" % (min(1440, sw - 48), min(900, sh - 48)))
        self.minsize(1180, 760)
        if os.environ.get("AUS_DEBUG"):
            def _dbg_click(e):
                w = self.winfo_containing(e.x_root, e.y_root)
                try:
                    with open("/tmp/click.log", "a") as f:
                        f.write("HIT %s geom=%s\n" % (w, w.winfo_geometry() if w else None))
                except Exception:
                    pass
                try:
                    with open("/tmp/click.log", "a") as f:
                        f.write("W %s %dx%d root=%s\n" % (e.widget, e.x_root, e.y_root,
                                                        e.widget.winfo_rootx()))
                except Exception:
                    pass
            self.bind_all("<Button-1>", _dbg_click, add="+")

        self.sf = max(1.0, self.winfo_fpixels("1i") / 96.0)
        self.body = body3d.build_body()
        bx0, bx1, by0, by1 = body3d.bounds(self.body)
        self.body_h = by1 - by0
        self.body_w = bx1 - bx0
        self.cam = body3d.Camera()
        self.cam.focus_y = (by0 + by1) / 2.0
        self.player = SoundPlayer()

        self.mode = "free"
        self.current = content.ITEMS[0]
        self.playing_item = None
        self.show_markers = True
        self.show_labels = True
        self.zoom = 1.0
        self.drag = None
        self.steth = None            # (x, y) 画布坐标；None 表示在停靠位
        self.marker_screen = {}
        self.marker_3d = {}
        self.hover_site = None
        self.need_redraw = True
        self.pulse_job = None
        self.pulse_phase = 0.0
        self.canvas_w = 700
        self.canvas_h = 780

        # 立体声输出：左右耳完全同声，音量与音色随听诊部位变化；靠近心前区的肺野叠加心音
        self.spatial_on = True
        self.bright = 1.0
        self.gain = 1.0
        self.heart_level = 0.0        # 当前播放中叠加的心音强度（0~1）
        self.current_site = None      # 听诊器当前所在的听诊部位
        self._spatial_job = None
        self._spatial_key = None
        self._last_drop = None

        # 考试状态
        self.questions = []
        self.q_index = 0
        self.score = 0
        self.answered = False
        self.tries = 0
        self.results = []

        self._build_sites()
        self._build_ui()
        self._bind_keys()
        self.select_item(content.ITEMS[0])
        self.after(30, self._tick)

    # ==================================================================
    # 数据准备
    # ==================================================================
    def _build_sites(self):
        for key, s in content.SITES.items():
            x, y = s["pos"]
            pos, n = body3d.site_position(x, y, back=(s["side"] == "back"))
            self.marker_3d[key] = (pos, n)

    def sound_path(self, item):
        return resource_path("sounds", "%02d.wav" % item["id"])

    # ==================================================================
    # 界面
    # ==================================================================
    def _build_ui(self):
        self._build_header()

        body = tk.Frame(self, bg=BG)
        body.pack(fill="both", expand=True)

        self.left = tk.Frame(body, bg=PANEL, width=int(276 * self.sf))
        self.left.pack(side="left", fill="y")
        self.left.pack_propagate(False)
        self._build_left_free(self.left)

        self.left_exam = tk.Frame(body, bg=PANEL, width=int(276 * self.sf))
        self._build_left_exam(self.left_exam)

        self.right = tk.Frame(body, bg=PANEL, width=int(340 * self.sf))
        self.right.pack(side="right", fill="y")
        self.right.pack_propagate(False)
        self.right_free = tk.Frame(self.right, bg=PANEL)
        self.right_free.pack(fill="both", expand=True)
        self._build_right_free(self.right_free)

        self.right_exam = tk.Frame(self.right, bg=PANEL)
        self._build_right_exam(self.right_exam)

        self.center = tk.Frame(body, bg=BG)
        self.center.pack(side="left", fill="both", expand=True)
        self.canvas = tk.Canvas(self.center, bg="#0b1119", highlightthickness=0,
                                bd=0, cursor="crosshair")
        self.canvas.pack(fill="both", expand=True)
        self.canvas.bind("<Configure>", self._on_canvas_resize)
        self.canvas.bind("<ButtonPress-1>", self._on_press)
        self.canvas.bind("<B1-Motion>", self._on_drag)
        self.canvas.bind("<ButtonRelease-1>", self._on_release)
        self.canvas.bind("<ButtonPress-3>", self._on_rpress)
        self.canvas.bind("<B3-Motion>", self._on_rdrag)
        self.canvas.bind("<ButtonRelease-3>", lambda e: setattr(self, "drag", None))
        self.canvas.bind("<Motion>", self._on_motion)
        self.canvas.bind("<MouseWheel>", self._on_wheel)
        self.canvas.bind("<Leave>", self._on_leave)

        self._build_footer()

    def _build_header(self):
        h = tk.Frame(self, bg="#0a1118", height=int(50 * self.sf))
        h.pack(fill="x")
        h.pack_propagate(False)

        tk.Label(h, text=APP_NAME, bg="#0a1118", fg="#eaf4ff",
                 font=(FONT, 15, "bold")).pack(side="left", padx=(22, 0))

        right = tk.Frame(h, bg="#0a1118")
        right.pack(side="right", padx=18)

        self.btn_spatial = FlatButton(right, "立体声 开", self.toggle_spatial,
                                      bg="#14333a", fg=ACCENT, padx=12, pady=6)
        self.btn_spatial.pack(side="right", padx=(10, 0))

        self.tab_free = FlatButton(right, "自由练习", lambda: self.set_mode("free"),
                                   bg=ACCENT, fg="#06231f",
                                   padx=18, pady=6, font=(FONT, 11, "bold"))
        self.tab_free.pack(side="right", padx=4)
        self.tab_exam = FlatButton(right, "考试模式", lambda: self.set_mode("exam"),
                                   bg="#16222e", fg=DIM, padx=18, pady=6,
                                   font=(FONT, 11, "bold"))
        self.tab_exam.pack(side="right", padx=4)

    def _build_footer(self):
        f = tk.Frame(self, bg="#0a1118", height=int(32 * self.sf))
        f.pack(fill="x", side="bottom")
        f.pack_propagate(False)
        self.status = tk.Label(f, text="拖动听诊器到体表标记点", bg="#0a1118",
                               fg=DIM, font=(FONT, 10), anchor="w")
        self.status.pack(side="left", padx=18)

    # ---------------------------------------------------------------- 左栏：目录
    def _build_left_free(self, parent):
        head = tk.Frame(parent, bg=PANEL)
        head.pack(fill="x", padx=16, pady=(16, 8))
        tk.Label(head, text="听诊音目录", bg=PANEL, fg="#eaf4ff",
                 font=(FONT, 12, "bold")).pack(anchor="w")

        wrap = tk.Frame(parent, bg="#0e1721", highlightthickness=1,
                        highlightbackground=LINE)
        wrap.pack(fill="x", padx=16, pady=(10, 10))
        self.search_var = tk.StringVar()
        ent = tk.Entry(wrap, textvariable=self.search_var, bg="#0e1721", fg=TEXT,
                       insertbackground=TEXT, bd=0, highlightthickness=0,
                       font=(FONT, 10))
        ent.pack(side="left", fill="x", expand=True, padx=(8, 8), pady=6)
        self.search_var.trace_add("write", lambda *a: self._fill_tree())

        style = ttk.Style(self)
        try:
            style.theme_use("clam")
        except Exception:
            pass
        style.configure("T.Treeview", background=PANEL, fieldbackground=PANEL,
                        foreground=TEXT, borderwidth=0, rowheight=int(26 * self.sf),
                        font=(FONT, 10))
        style.map("T.Treeview", background=[("selected", "#1e4152")],
                  foreground=[("selected", "#ffffff")])
        style.configure("T.Treeview.Heading", background=PANEL, foreground=DIM)

        box = tk.Frame(parent, bg=PANEL)
        box.pack(fill="both", expand=True, padx=(10, 6), pady=(0, 12))
        self.tree = ttk.Treeview(box, show="tree", style="T.Treeview",
                                 selectmode="browse")
        sb = ttk.Scrollbar(box, orient="vertical", command=self.tree.yview)
        self.tree.configure(yscrollcommand=sb.set)
        sb.pack(side="right", fill="y")
        self.tree.pack(side="left", fill="both", expand=True)
        self.tree.tag_configure("group", foreground="#9fb4c7")
        self.tree.bind("<<TreeviewSelect>>", self._on_tree_select)

        self._fill_tree()

    def _fill_tree(self):
        tree = self.tree
        tree.delete(*tree.get_children())
        q = self.search_var.get().strip().lower()
        hits = [it for it in content.ITEMS
                if not q or q in it["name"].lower() or q in it["cat"].lower()]
        keep_cats = set((it["system"], it["cat"]) for it in hits)
        keep_sys = set(it["system"] for it in hits)
        roots = {}
        cats = {}
        cur_root = None
        for sysname, label in content.GROUPS:
            if q:
                top = label.startswith("一、") or label.startswith("二、")
                if top and sysname not in keep_sys:
                    continue
                if not top and (sysname, label) not in keep_cats:
                    continue
            if label.startswith("一、") or label.startswith("二、"):
                cur_root = tree.insert("", "end", text=" " + label, open=True,
                                       tags=("group",), values=("root", sysname))
                roots[sysname] = cur_root
            else:
                cats[(sysname, label)] = tree.insert(cur_root, "end",
                                                     text="  " + label, open=True,
                                                     tags=("group",),
                                                     values=("cat", sysname))
        first = None
        for it in hits:
            node = tree.insert(cats[(it["system"], it["cat"])], "end",
                               text="    %d. %s" % (it["id"], it["name"]),
                               values=("item", it["id"]))
            if first is None:
                first = node
            if it["id"] == self.current["id"]:
                tree.selection_set(node)
                tree.see(node)
        if q and not first:
            tree.insert("", "end", text="  未找到匹配项", values=("none",))

    def _on_tree_select(self, _e=None):
        sel = self.tree.selection()
        if not sel:
            return
        vals = self.tree.item(sel[0], "values")
        if vals and vals[0] == "item":
            it = content.ITEMS_BY_ID[int(vals[1])]
            if self.mode == "free":
                self.select_item(it)

    # ---------------------------------------------------------------- 左栏：考试答题卡
    def _build_left_exam(self, parent):
        head = tk.Frame(parent, bg=PANEL)
        head.pack(fill="x", padx=16, pady=(16, 6))
        tk.Label(head, text="答题卡", bg=PANEL, fg="#eaf4ff",
                 font=(FONT, 12, "bold")).pack(anchor="w")

        self.card_box = tk.Frame(parent, bg=PANEL)
        self.card_box.pack(fill="x", padx=16, pady=10)
        self.cards = []
        for i in range(10):
            lb = tk.Label(self.card_box, text=str(i + 1), width=3, height=1,
                          bg="#0e1721", fg=DIM, font=(FONT, 10))
            lb.grid(row=i // 5, column=i % 5, padx=4, pady=4, sticky="nsew")
            self.cards.append(lb)

        b = FlatButton(parent, "结束本套试卷", self.finish_exam, bg="#1a2634",
                       fg=DIM, padx=12, pady=8)
        b.pack(side="bottom", fill="x", padx=16, pady=16)

    # ---------------------------------------------------------------- 右栏：自由练习
    def _build_right_free(self, parent):
        bar = tk.Frame(parent, bg=PANEL)
        bar.pack(fill="x", padx=18, pady=(16, 0))
        self.detail_title = tk.Label(bar, text="", bg=PANEL, fg="#eaf4ff",
                                     font=(FONT, 15, "bold"), wraplength=int(290 * self.sf),
                                     justify="left", anchor="w")
        self.detail_title.pack(anchor="w")

        btns = tk.Frame(parent, bg=PANEL)
        btns.pack(side="bottom", fill="x", padx=14, pady=(6, 16))

        wrap = tk.Frame(parent, bg=PANEL)
        wrap.pack(fill="both", expand=True, padx=(10, 4), pady=(10, 0))
        self.detail = tk.Text(wrap, bg=PANEL, fg=TEXT, bd=0, highlightthickness=0,
                              wrap="word", padx=10, pady=6, cursor="arrow", height=8,
                              font=(FONT, 10), spacing1=2, spacing3=4)
        sb = ttk.Scrollbar(wrap, orient="vertical", command=self.detail.yview)
        self.detail.configure(yscrollcommand=sb.set)
        sb.pack(side="right", fill="y")
        self.detail.pack(side="left", fill="both", expand=True)
        self.detail.tag_configure("h", font=(FONT, 10, "bold"), foreground=ACCENT,
                                  spacing1=10, spacing3=4)
        self.detail.tag_configure("p", foreground=TEXT, lmargin1=2, lmargin2=2)
        self.detail.tag_configure("dim", foreground=DIM, font=(FONT, 9))
        self.detail.configure(state="disabled")

        self.btn_play = FlatButton(btns, "播放 / 停止", self.toggle_play,
                                   bg="#16333a", fg=ACCENT, padx=10, pady=9,
                                   font=(FONT, 11, "bold"))
        self.btn_play.pack(fill="x", pady=3)
        self.btn_mark = FlatButton(btns, "隐藏标记", self.toggle_markers,
                                   bg="#1a2634", fg=DIM, padx=10, pady=8)
        self.btn_mark.pack(fill="x", pady=3)
        self.btn_reset = FlatButton(btns, "复位视角", self.reset_view,
                                    bg="#1a2634", fg=DIM, padx=10, pady=8)
        self.btn_reset.pack(fill="x", pady=3)

    # ---------------------------------------------------------------- 右栏：考试
    def _build_right_exam(self, parent):
        top = tk.Frame(parent, bg=PANEL)
        top.pack(fill="x", padx=18, pady=(16, 0))
        self.q_progress = tk.Label(top, text="", bg=PANEL, fg=DIM, font=(FONT, 9))
        self.q_progress.pack(anchor="w")
        self.q_title = tk.Label(top, text="", bg=PANEL, fg="#eaf4ff",
                                font=(FONT, 13, "bold"), wraplength=int(296 * self.sf),
                                justify="left", anchor="w")
        self.q_title.pack(anchor="w", pady=(4, 4))
        self.q_sub = tk.Label(top, text="", bg=PANEL, fg=ACCENT, font=(FONT, 10),
                              wraplength=int(296 * self.sf), justify="left", anchor="w")
        self.q_sub.pack(anchor="w")

        self.opt_box = tk.Frame(parent, bg=PANEL)
        self.opt_box.pack(fill="x", padx=14, pady=(12, 4))
        self.opt_buttons = []

        fb = tk.Frame(parent, bg=PANEL)
        fb.pack(fill="both", expand=True, padx=(10, 4), pady=(4, 0))
        self.feedback = tk.Text(fb, bg=PANEL, fg=TEXT, bd=0, highlightthickness=0,
                                wrap="word", padx=10, pady=6, cursor="arrow",
                                font=(FONT, 10), spacing1=2, spacing3=4, height=8)
        sb = ttk.Scrollbar(fb, orient="vertical", command=self.feedback.yview)
        self.feedback.configure(yscrollcommand=sb.set)
        sb.pack(side="right", fill="y")
        self.feedback.pack(side="left", fill="both", expand=True)
        self.feedback.tag_configure("ok", foreground=OK, font=(FONT, 11, "bold"))
        self.feedback.tag_configure("bad", foreground=BAD, font=(FONT, 11, "bold"))
        self.feedback.tag_configure("h", foreground=ACCENT, font=(FONT, 10, "bold"),
                                    spacing1=8)
        self.feedback.tag_configure("p", foreground=TEXT)
        self.feedback.tag_configure("dim", foreground=DIM, font=(FONT, 9))
        self.feedback.configure(state="disabled")

        bar = tk.Frame(parent, bg=PANEL)
        bar.pack(fill="x", padx=14, pady=(6, 16))
        self.btn_next = FlatButton(bar, "下一题  →", self.next_question,
                                   bg="#16333a", fg=ACCENT, padx=10, pady=10,
                                   font=(FONT, 11, "bold"))
        self.btn_next.pack(fill="x")

    # ==================================================================
    # 渲染
    # ==================================================================
    def _on_canvas_resize(self, e):
        self.canvas_w, self.canvas_h = e.width, e.height
        self.cam.cx = e.width / 2.0
        self.cam.cy = e.height / 2.0 - 6
        self.cam.scale = self._fit_scale()
        self._draw_background()
        self.need_redraw = True

    def _fit_scale(self):
        return min(self.canvas_h * 0.90 / self.body_h,
                   self.canvas_w * 0.80 / self.body_w)

    def _draw_background(self):
        c = self.canvas
        c.delete("bg")
        c.configure(bg="#0b1119")

    def _tick(self):
        if self.need_redraw:
            self.need_redraw = False
            self.render()
        self.after(28, self._tick)

    def render(self):
        c = self.canvas
        c.delete("body")
        cam = self.cam
        faces = []
        L = (-0.42, 0.62, 0.66)
        lm = math.sqrt(sum(v * v for v in L))
        L = tuple(v / lm for v in L)
        L2 = (0.62, 0.18, 0.55)
        l2 = math.sqrt(sum(v * v for v in L2))
        L2 = tuple(v / l2 for v in L2)
        for pts, n, color in self.body.faces:
            nv = cam.rotate_normal(n)
            if nv[2] <= 0.015:
                continue
            sp = [cam.project(p) for p in pts]
            depth = (sp[0][2] + sp[1][2] + sp[2][2] + sp[3][2]) / 4.0
            faces.append((depth, sp, color, nv))
        if os.environ.get("AUS_DEBUG") and not getattr(self, "_origin_logged", False):
            self._origin_logged = True
            try:
                with open("/tmp/origin.txt", "w") as f:
                    f.write("%d %d\n" % (self.canvas.winfo_rootx(), self.canvas.winfo_rooty()))
            except Exception as e:
                with open("/tmp/origin.txt", "w") as f:
                    f.write("ERR %r\n" % (e,))
        faces.sort(key=lambda f: f[0])
        for depth, sp, color, nv in faces:
            lam = max(0.0, nv[0] * L[0] + nv[1] * L[1] + nv[2] * L[2])
            lam2 = max(0.0, nv[0] * L2[0] + nv[1] * L2[1] + nv[2] * L2[2])
            i = 0.22 + 0.78 * lam + 0.20 * lam2
            spec = 0.16 * (max(0.0, lam) ** 18)
            amb = 1.0 - min((lam + lam2) * 1.2, 1.0)
            r = min(255, int(color[0] * i + 22 * amb + 255 * spec))
            g = min(255, int(color[1] * i + 30 * amb + 255 * spec))
            b = min(255, int(color[2] * i + 42 * amb + 250 * spec))
            hexc = "#%02x%02x%02x" % (r, g, b)
            flat = [v for p in sp for v in (p[0], p[1])]
            c.create_polygon(flat, fill=hexc, outline=hexc, width=1, tags="body")

        self._draw_markers()
        self._draw_stethoscope()

    def _draw_markers(self):
        c = self.canvas
        c.delete("marker")
        self.marker_screen = {}
        if not self.show_markers:
            return
        cam = self.cam
        dbg = ["ORIGIN %d %d" % (c.winfo_rootx(), c.winfo_rooty())]
        exam = self.mode == "exam"
        for key, (pos, n) in self.marker_3d.items():
            nv = cam.rotate_normal(n)
            sp = cam.project(pos)
            visible = nv[2] > 0.14
            self.marker_screen[key] = (sp[0], sp[1], visible)
            dbg.append("%s %d %d %d" % (key, sp[0], sp[1], visible))
            if not visible:
                continue
            hover = key == self.hover_site
            active = (key in self.current["sites"]) and not exam
            r = 6.5 if hover else 4.6
            fill = "#d8fbff" if hover else ("#3fd0c0" if active else "#40596a")
            c.create_oval(sp[0] - r, sp[1] - r, sp[0] + r, sp[1] + r,
                          fill=fill, outline="", tags="marker")

        if os.environ.get("AUS_DEBUG"):
            try:
                with open("/tmp/markers.txt", "w") as f:
                    f.write("\n".join(dbg) + "\n")
            except Exception:
                pass

    def _steth_dock(self):
        return (self.canvas_w - 96, self.canvas_h - 104)

    def _draw_stethoscope(self):
        c = self.canvas
        c.delete("steth")
        x, y = self.steth if self.steth else self._steth_dock()
        c.create_line(x + 12, y - 4, x + 40, y - 30, x + 46, y - 56,
                      smooth=True, width=5, fill="#55707f", tags="steth")
        c.create_oval(x - 15, y - 15, x + 15, y + 15, fill="#0f1a22",
                      outline="#5f7a8c", width=3, tags="steth")
        c.create_oval(x - 10, y - 10, x + 10, y + 10, fill="#c3d0da",
                      outline="", tags="steth")

    # 交互
    # ==================================================================
    def _on_press(self, e):
        self.canvas.focus_set()
        self.drag = ("steth", e.x, e.y)
        self.steth = (e.x, e.y)
        self.need_redraw = True

    def _on_drag(self, e):
        if self.drag and self.drag[0] == "steth":
            self.steth = (e.x, e.y)
            self.need_redraw = True
            if self.playing_item is not None and self._spatial_job is None:
                self._spatial_job = self.after(150, self._refresh_spatial)

    def _on_release(self, e):
        if self.drag and self.drag[0] == "steth":
            self.steth = (e.x, e.y)
            self.drag = None
            self.need_redraw = True
            self._drop(e.x, e.y)
        self.drag = None

    def _on_rpress(self, e):
        self.drag = ("rot", e.x, e.y)

    def _on_rdrag(self, e):
        if not self.drag or self.drag[0] != "rot":
            return
        dx = e.x - self.drag[1]
        dy = e.y - self.drag[2]
        self.cam.yaw += dx * 0.010
        self.cam.pitch = max(-0.42, min(0.42, self.cam.pitch + dy * 0.004))
        self.drag = ("rot", e.x, e.y)
        self.need_redraw = True

    def _on_wheel(self, e):
        self.zoom = max(0.7, min(1.8, self.zoom * (1.08 if e.delta > 0 else 0.93)))
        self.cam.scale = self._fit_scale() * self.zoom
        self.need_redraw = True

    def _on_motion(self, e):
        if self.drag:
            return
        best, bd = None, 18
        for key, (x, y, vis) in self.marker_screen.items():
            if not vis:
                continue
            d = math.hypot(e.x - x, e.y - y)
            if d < bd:
                best, bd = key, d
        if best != self.hover_site:
            self.hover_site = best
            self._draw_markers()

    def _on_leave(self, _e):
        if self.hover_site:
            self.hover_site = None
            self._draw_markers()

    def hit_site(self, x, y, radius=22):
        best, bd = None, radius
        for key, (mx, my, vis) in self.marker_screen.items():
            if not vis:
                continue
            d = math.hypot(x - mx, y - my)
            if d < bd:
                best, bd = key, d
        return best

    def _drop(self, x, y):
        site = self.hit_site(x, y)
        if self.mode == "exam":
            self._exam_drop(site)
            return
        if site is None:
            self.set_status("未对准标记点", WARN)
            return
        self._last_drop = (x, y)
        self.auscultate(site, x, y)

    # ---------------------------------------------------------------- 立体声
    DIST_FULL = 0.30          # 声源到“听不出差别”的传导距离（米）

    def _nearest_site(self, x, y):
        """拖动中的听诊器最近的体表标记点。"""
        best, bd = None, 1e18
        for k, mp in self.marker_screen.items():
            if not mp[2]:
                continue
            d = (x - mp[0]) ** 2 + (y - mp[1]) ** 2
            if d < bd:
                bd, best = d, k
        return best

    def spatial_params(self, x, y):
        """由听诊点位置推算 (音色, 音量)。

        听诊器把声音等量送到双耳，所以这里只算“声音本身”的差别：
          · 到该音最响部位的体表传导距离越远，音量越低（1.00 → 0.55）；
          · 距离越远，高频被软组织/含气组织削弱越多，音色越闷。
        """
        item = self.current if self.mode == "free" else (
            self.questions[self.q_index]["item"] if self.questions else self.current)
        prim = item["primary"]
        mp = self.marker_screen.get(prim)
        if mp and mp[2] and math.hypot(x - mp[0], y - mp[1]) < 12:
            return 1.0, 1.0          # 就放在最响部位上：不失真、不衰减
        site = self._nearest_site(x, y)
        if not site:
            return 1.0, 1.0
        d = content.site_distance(site, prim)
        t = max(0.0, min(1.0, d / self.DIST_FULL))
        gain = 1.0 - 0.45 * t
        bright = 1.0 - 0.82 * t
        return bright, gain

    def _heart_q(self, item, site=None):
        """心音叠加强度量化档位（0..HEART_STEPS）：只有肺音条目、且听诊点位于
        心前区重叠的肺野时才叠加心音；心率/S3 等取该条目自身的参数。"""
        if item["system"] != "lung":
            return 0
        if site is None:
            site = self.current_site or item["primary"]
        return int(round(content.heart_overlap(site) * spatial.HEART_STEPS)) if site else 0

    def _refresh_spatial(self):
        self._spatial_job = None
        if self.playing_item is None or not self.steth:
            return
        x, y = self.steth
        item = self.playing_item
        if self.spatial_on:
            bright, gain = self.spatial_params(x, y)
        else:
            bright, gain = 1.0, 1.0   # 关闭部位音效时仍跟踪心音叠加的变化
        hq = self._heart_q(item, self._nearest_site(x, y))
        key = (round(bright * spatial.BRIGHT_STEPS), round(gain * spatial.GAIN_STEPS), hq)
        if key == self._spatial_key:
            return
        self.bright, self.gain = bright, gain
        self.play_item(item, bright, gain, site=self._nearest_site(x, y))
        self.need_redraw = True

    def toggle_spatial(self):
        self.spatial_on = not self.spatial_on
        if self.spatial_on:
            self.btn_spatial.config(text="立体声 开", bg="#14333a", fg=ACCENT)
            self.btn_spatial._bg = "#14333a"
            self.btn_spatial._hover = "#1b4650"
            self.set_status("立体声：开", ACCENT)
            self._spatial_key = None
            self._refresh_spatial()
        else:
            self.btn_spatial.config(text="立体声 关", bg="#16222e", fg=DIM)
            self.btn_spatial._bg = "#16222e"
            self.btn_spatial._hover = "#223243"
            self.set_status("立体声：关", DIM)
            self.bright, self.gain = 1.0, 1.0
            if self.playing_item is not None:
                self.play_item(self.playing_item, 1.0, 1.0)
        self.need_redraw = True

    def auscultate(self, site, x=None, y=None):
        item = self.current
        sname = content.SITES[site]["short"]
        if x is None:
            mp = self.marker_screen.get(site)
            x = mp[0] if mp else 0
            y = mp[1] if mp else 0
        if site in item["sites"]:
            self.current_site = site
            self.play_item(item, *self.spatial_params(x, y))
            self.pulse_at(site)
            if site == item["primary"]:
                self.set_status("✓ %s · %s（最响部位）%s"
                                % (sname, item["name"], self._spatial_hint()), OK)
            else:
                self.set_status("✓ %s · %s（非最响：%s）%s"
                                % (sname, item["name"], content.SITES[item["primary"]]["short"],
                                   self._spatial_hint()), OK)
        elif content.SITES[site]["system"] == item["system"]:
            self.current_site = site
            self.play_item(item, *self.spatial_params(x, y))
            self.pulse_at(site)
            self.set_status("△ %s · 强度较弱（最响：%s）%s"
                            % (sname, content.SITES[item["primary"]]["short"],
                               self._spatial_hint()), WARN)
        else:
            self.player.stop()
            self.playing_item = None
            self.current_site = None
            self.heart_level = 0.0
            self.set_status("✗ %s · 未闻及" % sname, BAD)

    def _spatial_hint(self):
        parts = []
        if self.spatial_on:
            parts.append(spatial.params_text(self.bright, self.gain))
        if self.heart_level > 0.01:
            parts.append("心音叠加 %d%%" % int(round(self.heart_level * 100)))
        return ("｜" + " · ".join(parts)) if parts else ""

    def play_item(self, item, bright=None, gain=None, site=None):
        src = self.sound_path(item)
        pos = self.steth
        if pos is None:
            mp = self.marker_screen.get(item["primary"])
            pos = (mp[0], mp[1]) if mp else (self.canvas_w / 2.0, self.canvas_h / 2.0)
        if bright is None:
            bright, gain = self.spatial_params(*pos)
        if gain is None:
            gain = 1.0
        if not self.spatial_on:
            bright, gain = 1.0, 1.0      # 关闭部位音效：原始音色音量，心音叠加保留
        hq = self._heart_q(item, site)
        heart = content.heart_profile(item["spec"]) if hq > 0 else None
        path = spatial.prepare(src, bright, gain, heart=heart,
                               hlevel=hq / float(spatial.HEART_STEPS))
        self.bright, self.gain = bright, gain
        self.heart_level = hq / float(spatial.HEART_STEPS) if heart else 0.0
        self._spatial_key = (round(bright * spatial.BRIGHT_STEPS),
                             round(gain * spatial.GAIN_STEPS), hq)
        self.need_redraw = True
        ok = self.player.play(path, loop=True)
        if not ok:
            self.set_status("音频文件缺失：%s（请重新运行打包文件）" % path, BAD)
            return
        self.playing_item = item
        self.start_pulse()


    def toggle_play(self):
        if self.playing_item is not None:
            self.player.stop()
            self.playing_item = None
            self.stop_pulse()
            self.heart_level = 0.0
            self.set_status("已停止播放", DIM)
        else:
            self.play_item(self.current)
            self.set_status("正在播放「%s」" % self.current["name"], ACCENT)
            self.pulse_at(self.current["primary"])

    def toggle_markers(self):
        self.show_markers = not self.show_markers
        self.btn_mark.config(text="隐藏标记" if self.show_markers else "显示标记")
        self.need_redraw = True

    def reset_view(self):
        self.cam.yaw = 0.0
        self.cam.pitch = 0.05
        self.zoom = 1.0
        self.cam.scale = self._fit_scale()
        self.need_redraw = True

    def _bind_keys(self):
        self.bind("<space>", lambda e: self.toggle_play())
        self.bind("<Escape>", lambda e: self.player.stop())
        self.bind("<Key-r>", lambda e: self.reset_view())

    # ---------------------------------------------------------------- 呼吸脉冲
    def pulse_at(self, site):
        self.pulse_site = site
        self.pulse_phase = 0.0
        self.start_pulse()

    def start_pulse(self):
        if self.pulse_job is None:
            self.pulse_phase = 0.0
            self.pulse_job = self.after(60, self._pulse_step)

    def stop_pulse(self):
        if self.pulse_job is not None:
            self.after_cancel(self.pulse_job)
            self.pulse_job = None
        self.canvas.delete("pulse")

    def _pulse_step(self):
        self.canvas.delete("pulse")
        site = getattr(self, "pulse_site", None)
        if site and site in self.marker_screen and self.playing_item is not None:
            x, y, vis = self.marker_screen[site]
            if vis:
                ph = self.pulse_phase
                r = 9 + 14 * ph
                col = "#2fa79b" if ph < 0.5 else "#1d6b66"
                self.canvas.create_oval(x - r, y - r, x + r, y + r,
                                        outline=col, width=2, tags="pulse")
            self.pulse_phase = (self.pulse_phase + 0.08) % 1.0
            self.pulse_job = self.after(60, self._pulse_step)
        else:
            self.pulse_job = None

    # ==================================================================
    # 自由练习
    # ==================================================================
    def select_item(self, item):
        self.current = item
        self.player.stop()
        self.playing_item = None
        self.stop_pulse()
        self.heart_level = 0.0
        self.detail_title.config(text=item["name"])
        sites = "、".join(content.SITES[s]["short"] for s in item["sites"])
        prim = content.SITES[item["primary"]]["name"]
        d = self.detail
        d.configure(state="normal")
        d.delete("1.0", "end")
        d.insert("end", "听诊部位\n", "h")
        d.insert("end", sites + "\n", "p")
        d.insert("end", "最响部位：" + prim + "\n", "p")
        d.insert("end", "听诊特点\n", "h")
        d.insert("end", item["points"] + "\n", "p")
        d.insert("end", "临床意义\n", "h")
        d.insert("end", item["meaning"] + "\n", "p")
        d.configure(state="disabled")
        self.need_redraw = True
        self.set_status("已选择「%s」" % item["name"], DIM)

    def set_status(self, text, color=DIM):
        self.status.config(text=text, fg=color)
        if os.environ.get("AUS_DEBUG"):
            try:
                with open("/tmp/status.log", "a") as f:
                    f.write("%s\n" % text)
            except Exception:
                pass

    # ==================================================================
    # 模式切换
    # ==================================================================
    def set_mode(self, mode):
        if self.mode == mode and mode == "free":
            return
        self.mode = mode
        self.player.stop()
        self.playing_item = None
        self.stop_pulse()
        self.show_labels = True
        if mode == "free":
            self.tab_free.set_colors(ACCENT, "#06231f")
            self.tab_exam.set_colors("#16222e", DIM)
            self.left_exam.pack_forget()
            self.left.pack(side="left", fill="y", before=self.center)
            self.right_exam.pack_forget()
            self.right_free.pack(fill="both", expand=True)
            self._fill_tree()
            self.select_item(self.current)
        else:
            self.tab_free.set_colors("#16222e", DIM)
            self.tab_exam.set_colors(ACCENT, "#06231f")
            self.left.pack_forget()
            self.left_exam.pack(side="left", fill="y", before=self.center)
            self.right_free.pack_forget()
            self.right_exam.pack(fill="both", expand=True)
            self.start_exam()

    # ==================================================================
    # 考试模式
    # ==================================================================
    def start_exam(self):
        rng = random.Random()
        hearts = [i for i in content.ITEMS if i["system"] == "heart"]
        lungs = [i for i in content.ITEMS if i["system"] == "lung"]
        ident = rng.sample(hearts, 3) + rng.sample(lungs, 3)
        loc = rng.sample(hearts, 2) + rng.sample(lungs, 2)
        qs = [{"kind": "identify", "item": it} for it in ident] + \
             [{"kind": "locate", "item": it} for it in loc]
        rng.shuffle(qs)
        for q in qs:
            if q["kind"] == "identify":
                it = q["item"]
                same = [i["name"] for i in content.ITEMS
                        if i["cat"] == it["cat"] and i["id"] != it["id"]]
                pool = [i["name"] for i in content.ITEMS
                        if i["system"] == it["system"] and i["id"] != it["id"]]
                opts = rng.sample(same, min(2, len(same)))
                guard = 0
                while len(opts) < 3 and guard < 200:
                    x = rng.choice(pool)
                    if x not in opts:
                        opts.append(x)
                    guard += 1
                opts.append(it["name"])
                rng.shuffle(opts)
                q["options"] = opts
                q["answer"] = opts.index(it["name"])
        self.questions = qs
        self.q_index = 0
        self.score = 0
        self.results = []
        for lb in self.cards:
            lb.config(bg="#0e1721", fg=DIM, text="•")
        self.show_question()

    def show_question(self):
        self.answered = False
        self.tries = 0
        self.player.stop()
        self.playing_item = None
        self.stop_pulse()
        for b in self.opt_buttons:
            b.destroy()
        self.opt_buttons = []
        self._set_feedback("")
        q = self.questions[self.q_index]
        it = q["item"]
        self.q_progress.config(text="第 %d / %d 题 · 得分 %d" % (self.q_index + 1, len(self.questions), self.score))
        for i, lb in enumerate(self.cards):
            if i == self.q_index:
                lb.config(bg="#1e4152", fg="#ffffff", text=str(i + 1))
        self.btn_next.pack_forget()
        self.show_labels = False
        self.steth = None
        self.current_site = None
        self.heart_level = 0.0
        self.need_redraw = True

        if q["kind"] == "identify":
            self.q_title.config(text="听音辨识")
            self.q_sub.config(text="选出最符合的听诊发现")
            prim = it["primary"]
            self.place_stethoscope_at(prim)
            self.play_item(it, 1.0, 1.0)
            self.pulse_at(prim)
            for idx, opt in enumerate(q["options"]):
                b = FlatButton(self.opt_box, "%s. %s" % ("ABCD"[idx], opt),
                               lambda i=idx: self.answer_identify(i), bg="#1a2634",
                               fg=TEXT, padx=12, pady=10, justify="left",
                               anchor="w", font=(FONT, 10))
                b.pack(fill="x", pady=3)
                self.opt_buttons.append(b)
        else:
            self.q_title.config(text="部位定位")
            self.q_sub.config(text="拖到「%s」的最响部位" % it["name"])
            self._set_feedback("")
            self.set_status("拖到「%s」的最响部位" % it["name"], ACCENT)

    def place_stethoscope_at(self, site):
        pos, _n = self.marker_3d[site]
        x, y, vis = self.cam.project(pos)
        self.steth = (x, y)
        self.current_site = site
        self.need_redraw = True

    def answer_identify(self, idx):
        if self.answered:
            return
        q = self.questions[self.q_index]
        correct = (idx == q["answer"])
        for i, b in enumerate(self.opt_buttons):
            if i == q["answer"]:
                b.set_colors("#1d4d3a", "#b7f5cf", "#1d4d3a")
            elif i == idx:
                b.set_colors("#4a2026", "#ffc7c7", "#4a2026")
        for b in self.opt_buttons:
            b.unbind("<Button-1>")
        self.answered = True
        self.player.stop()
        self.playing_item = None
        self.stop_pulse()
        if correct:
            self.score += 10
            self._set_feedback("✓ 回答正确  +10 分", "ok")
            self.set_status("✓ 正确：%s" % q["item"]["name"], OK)
        else:
            self._set_feedback("✗ 回答错误。正确答案：%s" % q["item"]["name"], "bad")
            self.set_status("✗ 错误，正确答案是「%s」" % q["item"]["name"], BAD)
        self._reveal(q["item"])
        self.cards[self.q_index].config(bg="#1d4d3a" if correct else "#4a2026",
                                        fg="#ffffff", text=str(self.q_index + 1))
        self.results.append({"item": q["item"], "ok": correct, "kind": "identify"})
        self._update_progress()
        self._after_answer()

    def _reveal(self, item):
        f = self.feedback
        f.configure(state="normal")
        f.insert("end", "\n听诊特点\n", "h")
        f.insert("end", item["points"] + "\n", "p")
        f.insert("end", "临床意义\n", "h")
        f.insert("end", item["meaning"] + "\n", "p")
        f.configure(state="disabled")

    def _after_answer(self):
        self.btn_next.pack(fill="x")
        if self.q_index >= len(self.questions) - 1:
            self.btn_next.config(text="查看成绩  →")
        else:
            self.btn_next.config(text="下一题  →")

    def _exam_drop(self, site):
        q = self.questions[self.q_index]
        if q["kind"] != "locate" or self.answered:
            return
        it = q["item"]
        if site is None:
            self.set_status("请对准体表圆点放置听诊器", WARN)
            return
        if site == it["primary"]:
            gain = max(4, 10 - 3 * self.tries)
            self.score += gain
            self.answered = True
            self.current_site = site
            self._set_feedback("✓ 定位正确  +%d 分" % gain, "ok")
            self._reveal(it)
            self.play_item(it)
            self.pulse_at(site)
            self.cards[self.q_index].config(bg="#1d4d3a", fg="#ffffff", text=str(self.q_index + 1))
            self.results.append({"item": it, "ok": True, "kind": "locate"})
            self._update_progress()
            self.set_status("✓ 正确：%s 的最响部位是 %s" % (it["name"], content.SITES[site]["short"]), OK)
            self._after_answer()
        else:
            self.tries += 1
            if self.tries >= 3:
                self.answered = True
                self._set_feedback("✗ 3 次机会用完。正确答案：%s" % content.SITES[it["primary"]]["name"], "bad")
                self._reveal(it)
                self.place_stethoscope_at(it["primary"])
                self.play_item(it, 1.0, 1.0)
                self.pulse_at(it["primary"])
                self.cards[self.q_index].config(bg="#4a2026", fg="#ffffff", text=str(self.q_index + 1))
                self.results.append({"item": it, "ok": False, "kind": "locate"})
                self._update_progress()
                self.set_status("✗ 定位错误，已显示正确部位", BAD)
                self._after_answer()
            else:
                self._set_feedback("✗ %s 不是最响部位，还剩 %d 次机会"
                                   % (content.SITES[site]["short"], 3 - self.tries), "bad")
                self.set_status("再试试：%s 不是最响部位" % content.SITES[site]["short"], WARN)

    def _update_progress(self):
        self.q_progress.config(text="第 %d / %d 题 · 得分 %d"
                                     % (self.q_index + 1, len(self.questions), self.score))

    def _set_feedback(self, text, tag=None):
        f = self.feedback
        f.configure(state="normal")
        f.delete("1.0", "end")
        if text:
            f.insert("end", text + "\n", tag or "p")
        f.configure(state="disabled")

    def next_question(self):
        if not self.answered:
            return
        if self.q_index >= len(self.questions) - 1:
            self.finish_exam()
            return
        self.q_index += 1
        self.show_question()

    def finish_exam(self):
        self.player.stop()
        self.playing_item = None
        self.stop_pulse()
        self.answered = True
        self.show_labels = True
        self.q_progress.config(text="本套试卷已完成")
        self.q_title.config(text="成绩 %d / 100" % self.score)
        level = "优秀，听诊基础扎实" if self.score >= 90 else \
                "良好，个别体征还需巩固" if self.score >= 75 else \
                "及格，建议重点复习错题" if self.score >= 60 else \
                "需加强，请回到自由练习逐条精听"
        self.q_sub.config(text=level)
        for b in self.opt_buttons:
            b.destroy()
        self.opt_buttons = []
        wrong = [r for r in self.results if not r["ok"]]
        f = self.feedback
        f.configure(state="normal")
        f.delete("1.0", "end")
        f.insert("end", "本套成绩 %d 分\n\n" % self.score, "h")
        if not self.results:
            f.insert("end", "本套未作答任何题目。\n", "p")
        else:
            f.insert("end", "共 %d 题，已答 %d 题，答对 %d 题，答错 %d 题。\n"
                     % (len(self.questions), len(self.results),
                        len(self.results) - len(wrong), len(wrong)), "p")
        if wrong:
            f.insert("end", "\n错题回顾\n", "h")
            for r in wrong:
                f.insert("end", "· %s（%s）\n" % (r["item"]["name"],
                                                 content.SITES[r["item"]["primary"]]["short"]), "p")
                f.insert("end", "  %s\n" % r["item"]["points"], "dim")
        elif self.results:
            f.insert("end", "\n全部答对，非常棒！\n", "ok")
        f.configure(state="disabled")
        self.btn_next.config(text="再测一套  →")
        self.btn_next.pack(fill="x")
        self.btn_next._cmd = self._restart_exam
        self.set_status("考试结束：%d 分" % self.score, ACCENT)

    def _restart_exam(self):
        self.btn_next._cmd = self.next_question
        self.start_exam()


def _selftest(path):
    """构建后自检：确认音频、3D 网格、Tk 与播放能力在打包环境中可用。"""
    import time
    import traceback
    lines = []
    try:
        lines.append("frozen=%s" % getattr(sys, "frozen", False))
        lines.append("meipass=%s" % getattr(sys, "_MEIPASS", None))
        snd = resource_path("sounds")
        files = sorted(f for f in os.listdir(snd)) if os.path.isdir(snd) else []
        lines.append("sounds_dir=%s" % snd)
        lines.append("sounds_count=%d" % len([f for f in files if f.endswith(".wav")]))
        missing = [it["id"] for it in content.ITEMS
                   if not os.path.isfile(resource_path("sounds", "%02d.wav" % it["id"]))]
        lines.append("missing_wav=%s" % (missing if missing else "none"))
        m = body3d.build_body()
        lines.append("faces=%d" % len(m.faces))
        lines.append("bounds=%s" % (body3d.bounds(m),))
        r = tk.Tk()
        lines.append("tk=%s" % r.tk.call("info", "patchlevel"))
        lines.append("screen=%dx%d" % (r.winfo_screenwidth(), r.winfo_screenheight()))
        r.destroy()
        pl = SoundPlayer()
        ok = pl.play(resource_path("sounds", "01.wav"))
        time.sleep(0.5)
        pl.stop()
        lines.append("play_ok=%s" % ok)
        t0 = time.time()
        sp = spatial.prepare(resource_path("sounds", "01.wav"), 0.6, 0.9)
        lines.append("stereo=%s %.2fs %dKB" % (os.path.basename(sp), time.time() - t0,
                                               os.path.getsize(sp) // 1024))
        import array as _ar
        import wave as _wv
        with _wv.open(sp, "rb") as wf:
            chans = wf.getnchannels()
            frames = wf.readframes(wf.getnframes())
        smp = _ar.array("h")
        smp.frombytes(frames)
        if sys.byteorder == "big":
            smp.byteswap()
        lines.append("channels=%d L_eq_R=%s" % (chans, smp[0::2] == smp[1::2]))
        far = spatial.prepare(resource_path("sounds", "01.wav"), 0.1, 0.6)
        lines.append("stereo_far=%s" % os.path.basename(far))
        # 心音叠加：急性肺水肿（68）在左肺前下部，心动过速 + S3 奔马律
        hp = content.heart_profile(content.ITEMS_BY_ID[68]["spec"])
        t0 = time.time()
        hm = spatial.prepare(resource_path("sounds", "68.wav"), 1.0, 1.0, heart=hp,
                             hlevel=content.heart_overlap("L_low_front"))
        with _wv.open(hm, "rb") as wf:
            ch2 = wf.getnchannels()
            fr2 = wf.readframes(wf.getnframes())
        s2 = _ar.array("h")
        s2.frombytes(fr2)
        if sys.byteorder == "big":
            s2.byteswap()
        lines.append("heart_mix=%s %.2fs %dKB ch=%d L_eq_R=%s h=%s profile=%s"
                     % (os.path.basename(hm), time.time() - t0, os.path.getsize(hm) // 1024,
                        ch2, s2[0::2] == s2[1::2],
                        content.heart_overlap("L_low_front"), hp))
        lines.append("RESULT=OK")
    except Exception:
        lines.append("ERROR\n" + traceback.format_exc())
        lines.append("RESULT=FAIL")
    with open(path, "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")


def main():
    try:
        from ctypes import windll
        windll.shcore.SetProcessDpiAwareness(1)
    except Exception:
        pass
    st = os.environ.get("AUS_SELFTEST")
    if st:
        _selftest(st)
        return
    app = App()
    app.mainloop()


if __name__ == "__main__":
    main()



