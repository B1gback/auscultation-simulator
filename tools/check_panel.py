# -*- coding: utf-8 -*-
"""量一下左下角立体声面板的文字是否放得下（Tk 实际字体度量）。"""
import os
import sys

APP = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "app")
sys.path.insert(0, APP)
import tkinter as tk
import tkinter.font as tkfont
import main as M

r = tk.Tk()
f = tkfont.Font(family=M.FONT, size=8)
texts = ["立体声输出", "L = R", "音量 100%", "音量 55%", "音色 明亮", "音色 沉闷"]
for t in texts:
    print("%-10s w=%d h=%d" % (t, f.measure(t), f.metrics("linespace")))

wd = 132
print("title+L=R:", 10 + f.measure("立体声输出"), "..", wd - 10 - f.measure("L = R"),
      "gap=", (wd - 10 - f.measure("L = R")) - (10 + f.measure("立体声输出")))
print("音量行右缘:", 40 + f.measure("音量 100%"), "/", wd - 12)
print("音色行右缘:", 40 + f.measure("音色 沉闷"), "/", wd - 12)
r.destroy()
