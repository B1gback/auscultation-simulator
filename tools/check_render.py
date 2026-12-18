# -*- coding: utf-8 -*-
"""渲染自检：确认画布上只剩必要元素，且都在可视区域内。"""
import os
import sys

APP = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "app")
sys.path.insert(0, APP)
import main as M

app = M.App()
app.update()
app.render()
app.update()

rows = []
rows.append("canvas=%dx%d" % (app.canvas_w, app.canvas_h))
rows.append("bg_items=%d body_items=%d marker_items=%d steth_items=%d pulse_items=%d"
            % (len(app.canvas.find_withtag("bg")), len(app.canvas.find_withtag("body")),
               len(app.canvas.find_withtag("marker")), len(app.canvas.find_withtag("steth")),
               len(app.canvas.find_withtag("pulse"))))
for tag in ("body", "steth", "marker"):
    rows.append("%-7s bbox=%s" % (tag, app.canvas.bbox(tag)))
rows.append("all_text=%d" % len([i for i in app.canvas.find_all()
                                 if app.canvas.type(i) == "text"]))
rows.append("texts=%s" % [app.canvas.itemcget(i, "text") for i in app.canvas.find_all()
                          if app.canvas.type(i) == "text"])
# 播放并观察脉冲环
app.toggle_play()
app.update()
app._pulse_step()
rows.append("pulse_after_play=%d" % len(app.canvas.find_withtag("pulse")))
app.player.stop()
app.destroy()
with open(os.path.join(APP, "..", "render.txt"), "w", encoding="utf-8") as f:
    f.write("\n".join(rows) + "\n")
print("\n".join(rows))
