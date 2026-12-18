# -*- coding: utf-8 -*-
"""无界面自检：验证部位→(音色,音量) 映射，以及立体声文件左右声道是否完全一致。"""
import array
import os
import sys
import wave

APP = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "app")
sys.path.insert(0, APP)
import content
import spatial

out = []

# 1) 距离矩阵（米）
for item_key in ("mitral", "R_up_front", "L_low_back"):
    row = []
    for s in ("mitral", "aortic", "pulmonary", "R_up_front", "L_low_back"):
        row.append("%s=%.3f" % (s, content.site_distance(item_key, s)))
    out.append("from %-10s %s" % (item_key, "  ".join(row)))

# 2) 映射后的音量/音色档（与 main.spatial_params 相同公式）
DIST_FULL = 0.38
for item_key in ("mitral", "R_up_front"):
    for s in ("mitral", "aortic", "pulmonary", "R_up_front", "L_low_back"):
        t = min(1.0, content.site_distance(item_key, s) / DIST_FULL)
        out.append("  %s -> %-10s gain=%.2f bright=%.2f" % (item_key, s, 1 - 0.45 * t, 1 - 0.82 * t))

# 3) 渲染：左右声道必须逐采样相同；远近音量必须不同
wav = os.path.join(os.path.dirname(APP), "sounds", "01.wav")


def load(p):
    with wave.open(p, "rb") as w:
        ch, sr = w.getnchannels(), w.getframerate()
        raw = w.readframes(w.getnframes())
    a = array.array("h")
    a.frombytes(raw)
    if sys.byteorder == "big":
        a.byteswap()
    return ch, sr, a


for tag, b, g in (("near", 1.0, 1.0), ("mid", 0.5, 0.8), ("far", 0.05, 0.55)):
    dst = os.path.join(spatial.cache_dir(), "selftest_%s.wav" % tag)
    ok = spatial.render(wav, dst, b, g)
    ch, sr, a = load(dst)
    left, right = a[0::2], a[1::2]
    peak = max(abs(v) for v in left)
    out.append("render %-4s ok=%s ch=%d sr=%d n=%d L_eq_R=%s peakL=%d peakR=%d"
               % (tag, ok, ch, sr, len(left), left == right, peak, max(abs(v) for v in right)))

# 4) 缓存命名与复用
p1 = spatial.prepare(wav, 0.5, 0.8)
p2 = spatial.prepare(wav, 0.5, 0.8)
out.append("prepare=%s reuse_same=%s size=%dKB" % (os.path.basename(p1), p1 == p2,
                                                   os.path.getsize(p1) // 1024))
out.append("text_near=%s" % spatial.params_text(1.0, 1.0))
out.append("text_far=%s" % spatial.params_text(0.1, 0.55))

with open(os.path.join(APP, "..", "audiotest.txt"), "w", encoding="utf-8") as f:
    f.write("\n".join(out) + "\n")
print("\n".join(out))
