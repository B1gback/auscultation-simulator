# -*- coding: utf-8 -*-
"""立体声渲染 + 按听诊部位叠加心音。

立体声原则（按听诊器的物理事实）：
  · 听诊器把体表振动等量送到两侧耳件，左右耳听到的内容、音量完全一致，
    因此左右声道逐采样位相同，不做任何左右电平差/时间差/单侧滤波；
  · 听诊点不同 → 听到的声音不同，靠“组织厚度/传导距离”实现：
      距离越远，整体音量越低（1.00 → 0.55），高频被软组织衰减得更多（低通），
      听感由“清晰明亮”变成“沉闷低弱”；
  · 输出为真正的 2 声道 16bit 立体声 WAV，便于耳机/音箱正常出声。

心音叠加（呼吸音受心音影响）：
  · 肺音文件本身不含心音；在心前区重叠的听诊部位（左肺前下部/左肺前中部等，
    见 content.HEART_OVERLAP）听诊时，把一段心音背景叠加到呼吸音里；
  · 心音背景在运行时用纯 Python 合成：低频阻尼共振 + 低通噪声（与生成器
    build_sounds.py 的 S1/S2/S3 同一套参数）；心率/S3 取自病例本身，
    因此心源性病例（急性肺水肿、心源性哮喘、慢性肺淤血）在该部位能听到
    心动过速与 S3 奔马律，越靠近心尖越响，对呼吸音形成部分遮盖。

纯标准库实现（wave + array）。渲染结果按 (文件, 音色档, 强度档, 心音档) 缓存到
临时目录，运行时仍用 winsound 播放单个文件，不引入任何第三方依赖。
"""
import array
import math
import os
import random
import sys
import tempfile
import wave

BRIGHT_STEPS = 3         # 音色量化：0..3，共 4 档（0 最闷）
GAIN_STEPS = 3           # 强度量化：0..3，共 4 档
HEART_STEPS = 8          # 心音叠加强度量化：0..8（步长 12.5%）
FC_MIN = 2800.0          # 最闷时的低通截止频率（Hz）
FC_MAX = 20000.0         # 最近时的低通截止频率（Hz，基本等于不滤波）
HEART_MIX = 0.62         # 心音背景在 hlevel=1 时的峰值比例（相对满幅）
HEART_DUCK = 0.15        # 心音明显时呼吸音被压低的比例（部分遮盖）
HEART_NOISE_HZ = 170.0   # 心音噪声成分的低通截止（Hz）

_cache_dir = None
_stats = {"hits": 0, "miss": 0}
_heart_cache = {}


def cache_dir():
    global _cache_dir
    if _cache_dir is None:
        base = os.path.join(tempfile.gettempdir(), "aus_stereo")
        try:
            os.makedirs(base, exist_ok=True)
        except Exception:
            base = tempfile.gettempdir()
        _cache_dir = base
    return _cache_dir


def stats():
    return dict(_stats)


def load_mono(path):
    """读入 16bit PCM WAV，返回 (array('h'), 采样率)；多声道取第一声道。"""
    with wave.open(path, "rb") as w:
        n = w.getnframes()
        sr = w.getframerate()
        ch = w.getnchannels()
        sw = w.getsampwidth()
        raw = w.readframes(n)
    if sw != 2:
        return None, sr
    a = array.array("h")
    a.frombytes(raw)
    if ch > 1:
        a = array.array("h", a[0::ch])
    if sys.byteorder == "big":
        a.byteswap()
    return a, sr


def _write_stereo(path, mono, sr):
    """写成立体声：左右声道逐采样完全相同（双耳同声）。"""
    n = len(mono)
    buf = array.array("h", bytes(4 * n))
    buf[0::2] = mono
    buf[1::2] = mono
    if sys.byteorder == "big":
        buf.byteswap()
    with wave.open(path, "wb") as w:
        w.setnchannels(2)
        w.setsampwidth(2)
        w.setframerate(sr)
        w.writeframes(buf.tobytes())


def _clamp(v, lo, hi):
    return lo if v < lo else (hi if v > hi else v)


_KNEE = 29500.0
_SPAN = 32767.0 - _KNEE


def _i16(v):
    """16bit 量化；接近满幅时软限幅，避免呼吸音与心音峰叠加时硬削波。"""
    if v > _KNEE:
        return int(_KNEE + _SPAN * math.tanh((v - _KNEE) / _SPAN))
    if v < -_KNEE:
        return -int(_KNEE + _SPAN * math.tanh((-v - _KNEE) / _SPAN))
    return int(v)


# ---------------------------------------------------------------- 心音背景
def _thump(out, sr, t_start, dur, f0, attack, decay, level, rnd):
    """一次心音成分（float 叠加到 out）：低频阻尼振荡（音高随张力略滑落）+ 低通噪声。"""
    n = len(out)
    i0 = int(round(t_start * sr))
    j0 = 0
    if i0 < 0:
        j0 = -i0
        i0 = 0
    if i0 >= n:
        return
    m = min(int(dur * sr), n - i0)
    alpha = 1.0 - math.exp(-2.0 * math.pi * HEART_NOISE_HZ / sr)
    ph = 0.0
    lpn = 0.0
    for j in range(j0, m):
        t = j / float(sr)
        env = (1.0 - math.exp(-t / attack)) * math.exp(-t / decay)
        f = f0 * (1.0 + 0.25 * math.exp(-t / decay))
        ph += 2.0 * math.pi * f / sr
        w = math.sin(ph) + 0.42 * math.sin(2.0 * ph + 0.4) + 0.17 * math.sin(3.0 * ph + 0.9)
        lpn += alpha * (rnd.uniform(-1.0, 1.0) - lpn)
        out[i0 + j] += level * (w * env + 3.2 * lpn * env)


def heart_bed(n, sr, hr=76.0, s1=1.0, s2=0.9, s3=0.0):
    """合成 n 帧“心音背景”（array('f')，-1..1），按当前配置缓存一份。"""
    key = (n, sr, round(hr, 1), round(s1, 2), round(s2, 2), round(s3, 2))
    bed = _heart_cache.get(key)
    if bed is not None:
        return bed
    rnd = random.Random(2026)
    out = [0.0] * n
    period = 60.0 / max(30.0, hr)
    sys_t = min(max(0.33 * period, 0.10), 0.34)
    end = n / float(sr)
    t0 = 0.05
    while t0 < end:
        w = rnd.uniform(0.94, 1.06)              # 逐搏轻微强弱
        _thump(out, sr, t0, 0.24, 50.0, 0.012, 0.058, s1 * w, rnd)
        _thump(out, sr, t0 + sys_t, 0.17, 72.0, 0.007, 0.036, s2 * w, rnd)
        if s3 > 0.01:
            _thump(out, sr, t0 + sys_t + 0.155, 0.22, 33.0, 0.024, 0.068, s3 * w, rnd)
        t0 += period
    mx = 0.0
    for v in out:
        av = -v if v < 0.0 else v
        if av > mx:
            mx = av
    inv = 1.0 / mx if mx > 0.0 else 0.0
    fade = min(int(0.025 * sr), n // 6)
    for i in range(fade):
        k = inv * i / float(fade)
        out[i] *= k
        out[n - 1 - i] *= k
    for i in range(fade, n - fade):
        out[i] *= inv
    bed = array.array("f", out)
    _heart_cache.clear()                          # 只常驻当前一套心音，避免占内存
    _heart_cache[key] = bed
    return bed


# ---------------------------------------------------------------- 渲染
def render(src, dst, bright, gain, heart=None, hlevel=0.0):
    """把 src（单声道 WAV）渲染成 dst（立体声 WAV，左右完全一致）。

    bright: 0（远离声源，软组织/含气肺组织削弱高频）→ 1（紧贴最响部位，明亮）
    gain:   0.5（远）→ 1.0（近）
    heart:  (hr, s1, s2, s3) 心音参数；None 或 hlevel<=0 时不叠加心音
    hlevel: 0..1 心音叠加程度（由听诊部位到心前区的距离决定）
    """
    a, sr = load_mono(src)
    if not a:
        return False
    b = _clamp(bright, 0.0, 1.0)
    g = _clamp(gain, 0.0, 1.0)
    h = _clamp(hlevel, 0.0, 1.0) if heart else 0.0

    n = len(a)
    bed = heart_bed(n, sr, *heart) if h > 0.02 else None
    duck = g * (1.0 - HEART_DUCK * h) if bed is not None else g
    hmix = h * HEART_MIX * 32767.0

    fc = FC_MIN + (FC_MAX - FC_MIN) * b
    low = fc < sr * 0.45
    out = array.array("h", bytes(2 * n))
    coef = 1.0 - math.exp(-2.0 * math.pi * fc / sr) if low else 0.0
    y1 = 0.0
    y2 = 0.0
    if bed is None:
        if low:
            for i in range(n):
                v = a[i]
                y1 += coef * (v - y1)
                y2 += coef * (y1 - y2)
                out[i] = _i16(y2 * g)
        else:
            for i in range(n):
                out[i] = _i16(a[i] * g)
    else:
        if low:
            for i in range(n):
                v = a[i]
                y1 += coef * (v - y1)
                y2 += coef * (y1 - y2)
                out[i] = _i16(y2 * duck + bed[i] * hmix)
        else:
            for i in range(n):
                out[i] = _i16(a[i] * duck + bed[i] * hmix)

    _write_stereo(dst, out, sr)
    return True


def prepare(src, bright=1.0, gain=1.0, heart=None, hlevel=0.0):
    """按量化档位取（或生成）立体声文件，返回路径；失败时回退原文件。"""
    try:
        qb = int(round(_clamp(bright, 0.0, 1.0) * BRIGHT_STEPS))
        qg = int(round(_clamp(gain, 0.0, 1.0) * GAIN_STEPS))
        qh = int(round(_clamp(hlevel, 0.0, 1.0) * HEART_STEPS)) if heart else 0
        tag = "%s_v4_b%d_g%d_h%d" % (os.path.splitext(os.path.basename(src))[0], qb, qg, qh)
        dst = os.path.join(cache_dir(), tag + ".wav")
        if os.path.isfile(dst) and os.path.getsize(dst) > 1024:
            _stats["hits"] += 1
            return dst
        bb = qb / float(BRIGHT_STEPS)
        gg = qg / float(GAIN_STEPS)
        if render(src, dst, bb, gg, heart if qh > 0 else None, qh / float(HEART_STEPS)):
            _stats["miss"] += 1
            return dst
    except Exception:
        pass
    return src


def _tone_word(bright):
    b = _clamp(bright, 0.0, 1.0)
    if b >= 0.72:
        return "明亮"
    if b >= 0.42:
        return "中等"
    return "沉闷"


def params_text(bright, gain):
    """给界面用的文字：如「音量 82% · 音色 中等 · 双耳同声」。"""
    return "音量 %d%% · 音色 %s · 双耳同声" % (int(round(_clamp(gain, 0, 1) * 100)),
                                            _tone_word(bright))


# 兼容旧调用名
pan_gain_text = params_text