# -*- coding: utf-8 -*-
"""界面级自检：真实创建窗口，逐个部位落听诊器，记录音量/音色/心音叠加与播放文件。"""
import os
import sys

APP = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "app")
sys.path.insert(0, APP)
import main as M

out = []
app = M.App()
app.update()


def pick(name):
    for it in M.content.ITEMS:
        if it["name"] == name:
            app.select_item(it)
            app.update()
            return it
    return None


cases = [
    ("二尖瓣狭窄", ["mitral", "aortic"]),
    ("大叶性肺炎（肺实变）", ["R_up_back", "R_mid_back", "R_mid_front"]),
    ("正常呼吸音（肺泡呼吸音）", ["L_low_front", "L_mid_front", "L_up_front",
                             "R_mid_front", "R_up_front", "R_low_back"]),
    ("急性肺水肿", ["L_low_front", "L_mid_front", "R_low_back"]),
    ("心源性哮喘", ["L_low_front"]),
]
for name, sites in cases:
    it = pick(name)
    if it is None:
        out.append("NOT FOUND %s" % name)
        continue
    out.append("[%s] 最响部位=%s" % (name, it["primary"]))
    for s in sites:
        mp = app.marker_screen.get(s)
        if not mp:
            out.append("  %s: no marker" % s)
            continue
        app._last_drop = None
        app.auscultate(s, mp[0], mp[1])
        app.update()
        out.append("  %-11s gain=%.2f bright=%.2f heart=%.3f 播放中=%s 状态=%s"
                   % (s, app.gain, app.bright, app.heart_level,
                      app.playing_item["name"] if app.playing_item else "无",
                      (app.status.cget("text") if hasattr(app, "status") else "")[-60:]))

# 立体声关闭时：不随部位变音量音色，但心音叠加仍保留
it = pick("正常呼吸音（肺泡呼吸音）")
app.toggle_spatial()
mp = app.marker_screen["L_low_front"]
app.auscultate("L_low_front", mp[0], mp[1])
app.update()
out.append("[立体声关] L_low_front gain=%.2f bright=%.2f heart=%.3f"
           % (app.gain, app.bright, app.heart_level))
app.toggle_spatial()

# 考试模式：自动播放时也应给出部位对应的音色
app.set_mode("exam")
app.update()
q = app.questions[0]
out.append("exam q1=%s | %s primary=%s" % (q["kind"], q["item"]["name"], q["item"]["primary"]))
app.update()
out.append("  after auto-play gain=%.2f bright=%.2f heart=%.3f playing=%s"
           % (app.gain, app.bright, app.heart_level,
              app.playing_item["name"] if app.playing_item else "无"))
app.player.stop()
app.destroy()
out.append("DONE")
with open(os.path.join(APP, "..", "guitest.txt"), "w", encoding="utf-8") as f:
    f.write("\n".join(out) + "\n")
print("\n".join(out))