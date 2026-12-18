# -*- coding: utf-8 -*-
"""布局自检：把各关键控件的位置尺寸打出来，检查是否被裁切/重叠。"""
import os
import sys

APP = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "app")
sys.path.insert(0, APP)
import main as M

app = M.App()
app.update()
app.update_idletasks()

rows = []


def dump(name, w):
    rows.append("%-10s x=%4d y=%4d w=%4d h=%4d  %s" % (
        name, w.winfo_rootx() - app.winfo_rootx(), w.winfo_rooty() - app.winfo_rooty(),
        w.winfo_width(), w.winfo_height(), str(w.cget("text"))[:36] if "text" in w.keys() else ""))


dump("window", app)
dump("canvas", app.canvas)
dump("status", app.status)
dump("tab_free", app.tab_free)
dump("tab_exam", app.tab_exam)
dump("btn_stereo", app.btn_spatial)
dump("tree", app.tree)
dump("title", app.detail_title)
dump("btn_play", app.btn_play)
dump("btn_mark", app.btn_mark)
dump("btn_reset", app.btn_reset)
# 表头里的标题标签（第一个 Label 子控件）
for ch in app.winfo_children():
    for sub in ch.winfo_children():
        if sub.winfo_class() == "Label":
            dump("headerlbl", sub)
            break
rows.append("panel_left=%d panel_right=%d" % (app.left.winfo_width(), app.right.winfo_width()))
rows.append("mode=%s spatial=%s" % (app.mode, app.spatial_on))
rows.append("items_mono_ok=%s" % (len(M.content.ITEMS),))
# 面板右缘是否越界
rows.append("status_right_edge=%d window_w=%d" % (
    app.status.winfo_rootx() - app.winfo_rootx() + app.status.winfo_width(), app.winfo_width()))
app.destroy()
with open(os.path.join(APP, "..", "layout.txt"), "w", encoding="utf-8") as f:
    f.write("\n".join(rows) + "\n")
print("\n".join(rows))
