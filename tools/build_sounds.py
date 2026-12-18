# -*- coding: utf-8 -*-
"""参数化听诊音频合成器：把 content.py 中每个条目合成成可循环播放的 WAV。

v2 合成（更贴近真实听诊声学）：
  · 心音：低频阻尼共振（频率随张力略滑落）+ 低通湍流噪声，S1 起音较缓、S2 较尖锐，
    逐搏轻微强弱波动；节律按整数个周期排布，循环首尾无缝。
  · 杂音：高频成分随流速（包络）增强，叠加慢速随机起伏，不再是恒定“白噪声”。
  · 呼吸音：叠加共振峰（胸壁/气道共鸣）、气流颗粒感、逐次呼吸的细微差异；
    支气管/管状呼吸音带管腔共鸣，空洞型再加低频空腔与回响。
  · 湿啰音：改为短促阻尼振荡的“爆裂”（细、粗、Velcro 三种频率与衰减不同），成簇分布。
  · 干啰音：多声部（主声 + 泛音声部）、音高随呼吸相漂移、粗糙颤动，分吸气/呼气/双相。
  · 心音不再烘焙进肺音——由运行时按“听诊部位是否靠近心前区”叠加（app/spatial.py）。

运行：python tools/build_sounds.py          生成 sounds/*.wav
      python tools/build_sounds.py --preview 另外输出频谱预览图（自检用）
"""
import os
import sys
import wave
import math
import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(ROOT, "app"))
from content import ITEMS  # noqa: E402

SR = 22050
OUT_DIR = os.path.join(ROOT, "sounds")


# ---------------------------------------------------------------- 基础工具
def band_noise(n, lo, hi, rng, skew=0.0):
    """对数高斯带通噪声（峰值归一化到 1），skew>0 偏向低频。"""
    x = rng.standard_normal(n)
    spec = np.fft.rfft(x)
    f = np.maximum(np.fft.rfftfreq(n, 1.0 / SR), 1.0)
    mid = math.sqrt(lo * hi)
    sig = max(math.log(hi / max(lo, 1.0)) / 2.6, 0.10)
    shape = np.exp(-0.5 * ((np.log(f) - np.log(mid)) / sig) ** 2)
    if skew:
        shape *= (f / mid) ** (-skew)
    y = np.fft.irfft(spec * shape, n)
    m = np.max(np.abs(y))
    return y / m if m > 0 else y


def formant(x, peaks):
    """共振峰整形：peaks = [(中心频率, 增益, Q)]，频域叠加以中心频率处的钟形峰。"""
    n = len(x)
    if n < 8:
        return x
    X = np.fft.rfft(x)
    f = np.fft.rfftfreq(n, 1.0 / SR)
    H = np.ones_like(f)
    for fc, g, q in peaks:
        H += g / (1.0 + ((f - fc) / max(fc / q, 1.0)) ** 2)
    y = np.fft.irfft(X * H, n)
    m = np.max(np.abs(y))
    return y / m if m > 0 else y


def smooth_mod(n, lo, hi, rng, depth=0.2):
    """慢速随机起伏：返回 1±depth 的调制序列（气流/摩擦的自然不均）。"""
    return 1.0 + depth * band_noise(n, lo, hi, rng)


def env_ad(n, attack=0.004, decay=None):
    t = np.arange(n) / SR
    e = np.minimum(t / max(attack, 1e-4), 1.0)
    if decay:
        e = e * np.exp(-t / decay)
    return e


# ---------------------------------------------------------------- 心音素材
def _thump(dur, rng, f0, attack, decay, band=(22, 200), noise=0.55, drop=0.25):
    """一次心音成分：低频阻尼振荡（音高随张力下降略滑落）+ 低通噪声爆发。"""
    n = max(int(dur * SR), 16)
    t = np.arange(n) / SR
    f = f0 * (1.0 + drop * np.exp(-t / max(decay, 1e-3)))
    ph = 2 * np.pi * np.cumsum(f) / SR
    w = (np.sin(ph) + 0.42 * np.sin(2 * ph + 0.4)
         + 0.17 * np.sin(3 * ph + 0.9) + 0.06 * np.sin(4 * ph + 0.2))
    env = (1 - np.exp(-t / max(attack, 1e-4))) * np.exp(-t / decay)
    nz = band_noise(n, band[0], band[1], rng) * (1 - np.exp(-t / max(attack * 0.6, 1e-4))) \
        * np.exp(-t / (decay * 0.85))
    s = w * env + noise * 1.5 * nz
    m = np.max(np.abs(s))
    return s / m if m > 0 else s


def s1_sound(level, rng, f=50.0, decay=0.058, width=0.24):
    return _thump(width, rng, f, 0.012, decay, band=(20, 170), noise=0.55) * level


def s2_sound(level, rng, f=72.0, decay=0.036, width=0.17):
    return _thump(width, rng, f, 0.007, decay, band=(35, 250), noise=0.50) * level


def s3_sound(level, rng):
    return _thump(0.22, rng, 33.0, 0.024, 0.068, band=(18, 110), noise=0.42) * level


def s4_sound(level, rng):
    return _thump(0.18, rng, 29.0, 0.030, 0.050, band=(18, 100), noise=0.38) * level


def click_sound(kind, level, rng, f=None):
    """额外心音/人工瓣膜音/起搏音：短促高频阻尼振荡 + 噪声瞬态。"""
    if kind == "os":            # 开瓣音
        n, f0, decay, nb = int(0.05 * SR), 880.0, 0.010, (500, 3000)
    elif kind == "knock":       # 心包叩击音
        n, f0, decay, nb = int(0.10 * SR), 122.0, 0.042, (70, 420)
    elif kind == "plop":        # 肿瘤扑落音
        n, f0, decay, nb = int(0.09 * SR), 155.0, 0.030, (60, 500)
    elif kind == "ejection":    # 喷射音
        n, f0, decay, nb = int(0.05 * SR), 640.0, 0.008, (500, 3200)
    elif kind == "prosthetic":  # 人工瓣膜
        n, f0, decay, nb = int(0.05 * SR), 2500.0, 0.005, (1800, 7000)
    elif kind == "pacer":       # 起搏音
        n, f0, decay, nb = int(0.03 * SR), 1050.0, 0.004, (700, 4500)
    else:                       # 喀喇音
        n, f0, decay, nb = int(0.045 * SR), 2100.0, 0.006, (1400, 6500)
    if f:
        f0 = f
    t = np.arange(n) / SR
    e = env_ad(n, 0.0006, decay)
    s = (np.sin(2 * np.pi * f0 * t) * 0.85 + 0.35 * np.sin(2 * np.pi * f0 * 1.9 * t))
    s = s * e + 0.55 * band_noise(n, *nb, rng) * e
    m = np.max(np.abs(s))
    return (s / m if m > 0 else s) * level


# ---------------------------------------------------------------- 杂音
def murmur_signal(n, spec, rng, amp_mod=None):
    """生成一段杂音（长度 n），spec 描述形状/频段/强度。"""
    if n <= 8:
        return np.zeros(0)
    lo, hi = spec.get("band", (150, 600))
    shape = spec.get("shape", "plateau")
    x = np.linspace(0.0, 1.0, n)
    if shape == "diamond":
        e = np.sin(np.pi * np.clip(x, 0, 1)) ** 1.6
    elif shape == "crescendo":
        e = np.clip(x, 0, 1) ** 1.5
    elif shape == "decrescendo":
        e = (1 - np.clip(x, 0, 1)) ** 1.6
    elif shape == "rumble":
        e = (0.25 + 0.75 * np.clip(x, 0, 1) ** 1.2)
        e *= np.minimum(x / 0.12, 1.0)
    elif shape == "machine":
        e = np.sin(np.pi * np.clip(x * 0.9 + 0.05, 0, 1)) ** 0.7
        e *= 0.55 + 0.45 * np.clip(x, 0, 1)
    elif shape == "late":
        e = np.clip((x - 0.1) / 0.9, 0, 1) ** 1.3
    else:  # plateau
        e = np.minimum(np.minimum(x / 0.12, 1.0), (1 - x) / 0.18 + 0.12)
        e = np.clip(e, 0, 1)
    base = band_noise(n, lo, hi, rng)
    if spec.get("pitch") == "low":
        base = 0.65 * base + 0.5 * band_noise(n, lo * 0.7, hi * 0.8, rng)
    else:
        base = base + 0.25 * band_noise(n, lo * 1.4, hi * 1.6, rng)
    # 流速最大处（包络峰值）高频成分更多 → 音色更“亮”更粗糙
    bright = band_noise(n, lo * 1.6, hi * 1.9, rng)
    eb = np.clip(e, 0, 1) ** 2
    s = (base * (1.0 - 0.30 * eb) + 0.55 * bright * eb) * e
    # 真实杂音不是恒定噪声：慢速不规则起伏
    s = s * smooth_mod(n, 2.5, 18.0, rng, 0.20)
    trem = spec.get("tremor")
    if trem:
        t = np.arange(n) / SR
        s = s * (0.72 + 0.28 * np.sin(2 * np.pi * trem * t))
    if amp_mod is not None:
        s = s * amp_mod
    m = np.max(np.abs(s))
    return (s / m if m > 0 else s) * spec.get("level", 0.6)


# ---------------------------------------------------------------- 心搏序列
def rr_sequence(spec, rng):
    """返回 (beats, total)；beats = [(起始时刻, 类型, 强度系数)]。

    周期性节律按整数个“节律循环”排布，缓冲长度恰好等于下一搏的起点，
    因此循环播放时首尾自然衔接。
    """
    hr = float(spec.get("hr", 72))
    rhythm = spec.get("rhythm", "regular")
    period = 60.0 / hr
    out = []
    t = 0.0
    if rhythm == "af":
        while t < 7.6:
            out.append((t, "normal", 1.0))
            t += period * (0.55 + 0.95 * rng.random())
        return out, t + 0.55
    if rhythm == "sinus_arr":
        beats_n = 14                     # 2 个呼吸周期（7 搏/周期）
    elif rhythm in ("pac", "pvc"):
        beats_n = 12                     # 3 个二/三联律循环（每 4 搏）
    else:
        beats_n = int(max(5, min(22, round(6.4 / period))))
    for i in range(beats_n):
        kind, level = "normal", 1.0
        if rhythm == "sinus_arr":
            rr = period * (1 + 0.20 * math.sin(2 * math.pi * i / 7.0))
        elif rhythm == "pac":
            rr = period * (0.60 if i % 4 == 3 else 1.13)
            if i % 4 == 3:
                kind = "pac"
        elif rhythm == "pvc":
            rr = period * (0.58 if i % 4 == 3 else 1.47)
            if i % 4 == 3:
                kind = "pvc"
        elif rhythm == "vt":
            rr = period * (1 + 0.06 * (rng.random() - 0.5))
            kind, level = "pvc", 0.85 + 0.3 * rng.random()
        else:
            # 正常窦性心律也有 ±2% 的逐搏间期波动
            rr = period * (1.0 + 0.018 * float(np.clip(rng.standard_normal(), -2, 2)))
        if kind == "pvc":
            rr += period * 0.05
        out.append((t, kind, level))
        t += rr
    return out, t


def synth_heart(spec, rng):
    beats, total = rr_sequence(spec, rng)
    n_total = int(total * SR)
    buf = np.zeros(n_total)

    def put(t, s):
        # 所有成分按循环回卷叠加：S4 位于上一搏末端、S2/S3 尾音可能跨过循环接缝
        add(buf, t, s, wrap=True)
    split1 = spec.get("split1", 0.0)
    split2 = spec.get("split2", 0.0)
    split_var = spec.get("split_var", 0.0)
    paradox = spec.get("paradox", False)
    s1l = spec.get("s1", 1.0)
    s2l = spec.get("s2", 0.9)
    s1v = spec.get("s1_var", 0.0)
    prost = spec.get("prosthetic", False)
    pacer = spec.get("pacer", False)
    murmur = spec.get("murmur")
    extras = spec.get("extra", [])
    hr = float(spec.get("hr", 72))
    period = 60.0 / hr
    breath_c = 60.0 / float(spec.get("breath", 14))

    for idx, (t0, kind, lvl) in enumerate(beats):
        per = period * 0.95 if kind == "pvc" else period
        sys_ = min(max(0.33 * per, 0.11), 0.36)
        wob = 1.0 + 0.045 * float(np.clip(rng.standard_normal(), -2, 2))   # 逐搏轻微强弱
        amp1 = s1l * lvl * wob * (1.0 + (s1v * (0.45 if idx % 2 else -0.35)) if s1v else 1.0)
        amp2 = s2l * (0.75 if kind == "pvc" else 1.0) * wob
        wide = 1.45 if kind == "pvc" else 1.0
        if prost:
            put(t0, click_sound("prosthetic", 0.95 * amp1, rng))
            put(t0 + sys_, click_sound("prosthetic", 0.85 * amp2, rng))
        else:
            # 呼吸相位决定分裂宽度（吸气增宽）
            phase = (t0 / breath_c) % 1.0
            insp = max(0.0, math.sin(math.pi * min(phase / 0.42, 1.0))) if phase < 0.42 else 0.0
            sv = 1.0
            if split_var:
                sv = 1.0 + split_var * (1.0 - insp) if paradox else 1.0 + split_var * insp
                sv = max(sv, 0.0)
            if pacer:
                put(t0 - 0.035, click_sound("pacer", 0.55, rng))
            put(t0, s1_sound(amp1, rng, f=50.0 / wide, width=0.24 * wide))
            if split1:
                put(t0 + split1, s1_sound(amp1 * 0.62, rng, f=44.0, width=0.20))
            put(t0 + sys_, s2_sound(amp2, rng, f=72.0 / wide, width=0.17 * wide))
            if split2:
                g = 0.85 if not paradox else 0.95
                if paradox:
                    put(t0 + sys_, s2_sound(amp2 * 0.55, rng, f=62.0))
                    put(t0 + sys_ + split2 * sv, s2_sound(amp2 * g, rng, f=78.0))
                else:
                    put(t0 + sys_ + split2 * sv, s2_sound(amp2 * g, rng, f=78.0))
        put(t0 + sys_ + 0.155, s3_sound(spec.get("s3", 0.0) * lvl * wob, rng))
        put(t0 - 0.115, s4_sound(spec.get("s4", 0.0) * lvl * wob, rng))

        for ex in extras:
            at = ex.get("at", "s2")
            dt = ex.get("dt", 0.08)
            base = t0 + sys_ if at == "s2" else (t0 if at == "s1" else t0 + sys_ * 0.5)
            put(base + dt, click_sound(ex.get("type", "click"), ex.get("level", 0.8), rng, ex.get("f")))

        if murmur:
            seg = build_murmur(murmur, per, sys_, t0, rng)
            if seg is not None:
                off, sig = seg
                put(t0 + off, sig)

    # 极轻的室内底噪
    buf += 0.0008 * band_noise(len(buf), 40, 3000, np.random.default_rng(7))
    return buf


def build_murmur(m, per, sys_, t0, rng):
    phase = m.get("phase", "systole")
    timing = m.get("timing", "holo")
    if phase == "systole":
        if timing == "holo":
            a, b = 0.02, sys_ - 0.005
        elif timing == "mid":
            a, b = 0.06, sys_ - 0.04
        elif timing == "late":
            a, b = 0.55 * sys_, sys_ - 0.005
        else:
            a, b = 0.03, sys_ - 0.02
    elif phase == "diastole":
        d0, d1 = sys_ + 0.03, per - 0.03
        if timing == "early":
            a, b = d0, d0 + 0.55 * (d1 - d0)
        elif timing == "mid_late":
            a, b = d0 + 0.30 * (d1 - d0), d1
        else:
            a, b = d0, d1
    else:  # 连续性杂音：跨收缩期与舒张期
        a, b = 0.03, per - 0.02
    n = int((b - a) * SR)
    if n < 16:
        return None
    sig = murmur_signal(n, m, rng)
    return a, sig


def add(buf, t, sig, wrap=False):
    """把 sig 叠加到 buf 的 t 秒处；wrap=True 时越界部分回卷到缓冲另一端（循环无缝）。"""
    if sig is None or len(sig) == 0:
        return
    n = len(buf)
    i = int(t * SR)
    if wrap:
        i %= n
        k = min(len(sig), n - i)
        buf[i:i + k] += sig[:k]
        rest = len(sig) - k
        if rest > 0:
            m = min(rest, n)
            buf[:m] += sig[k:k + m]
        return
    if i < 0:
        sig = sig[-i:]
        i = 0
    j = min(n, i + len(sig))
    if j > i:
        buf[i:j] += sig[: j - i]


# ---------------------------------------------------------------- 肺音
def lung_dur(spec):
    """肺音缓冲长度：整数个呼吸周期且不短于 7 秒，循环无缝。"""
    lung = spec.get("lung") or {}
    if lung.get("cheyne"):
        return 20.0
    rate = float(lung.get("breath", spec.get("breath", 15)))
    cyc = 60.0 / rate
    cycles = max(2, int(math.ceil(7.0 / cyc - 1e-9)))
    return cyc * cycles


def synth_lung(spec, rng):
    lung = spec.get("lung") or {}
    dur = lung_dur(spec)
    n = int(round(dur * SR))
    buf = np.zeros(n)
    kind = lung.get("kind", "vesicular")
    rate = float(lung.get("breath", spec.get("breath", 15)))
    cyc = 60.0 / rate
    level = lung.get("level", 1.0)
    pitch = lung.get("pitch", 1.0)
    prolonged = lung.get("prolonged_exp", 0.0)
    choppy = lung.get("choppy", 0.0)
    deep = lung.get("deep", 0.0)

    t = np.arange(n) / SR
    phase = (t / cyc) % 1.0
    insp_frac = 0.40
    exp_frac = 0.44 + prolonged * 0.16
    if insp_frac + 0.03 + exp_frac > 0.97:
        exp_frac = 0.97 - insp_frac - 0.03
    x_in = np.clip(phase / insp_frac, 0, 1)
    insp_env = np.where(phase < insp_frac, np.sin(np.pi * x_in) ** 0.95, 0.0)
    ph_e = (phase - insp_frac - 0.03) / exp_frac
    exp_env = np.where((ph_e > 0) & (ph_e < 1),
                       np.sin(np.pi * np.clip(ph_e, 0, 1)) ** 1.15, 0.0)
    if deep:
        insp_env = insp_env * (1 + deep)
        exp_env = exp_env * (1 + deep)

    # 逐次呼吸的自然差异（每次幅度略有不同，避免“复制粘贴”感）
    ci = np.floor(t / cyc).astype(int)
    vi = 1.0 + 0.08 * np.sin(ci * 1.7 + 0.4)
    ve = 1.0 + 0.10 * np.sin(ci * 2.3 + 1.1)

    if kind == "vesicular":
        base = 0.90 * band_noise(n, 70 * pitch, 500 * pitch, rng)
        base += 0.42 * band_noise(n, 180 * pitch, 1200 * pitch, rng)
        base += 0.14 * band_noise(n, 450 * pitch, 2400 * pitch, rng)
        base = formant(base, [(170 * pitch, 0.8, 2.0), (430 * pitch, 0.35, 2.5)])
        base *= smooth_mod(n, 6, 40, rng, 0.26)
        breathing = base * (insp_env * vi * 1.0 + exp_env * ve * 0.42)
    elif kind == "harsh":
        base = 0.85 * band_noise(n, 100 * pitch, 900 * pitch, rng)
        base += 0.50 * band_noise(n, 250 * pitch, 1600 * pitch, rng)
        base = formant(base, [(240 * pitch, 0.7, 1.8), (560 * pitch, 0.5, 2.4)])
        base *= smooth_mod(n, 6, 40, rng, 0.24)
        breathing = base * (insp_env * vi * 1.0 + exp_env * ve * 0.72)
    elif kind in ("bronchial", "tubular", "cavernous"):
        p = pitch * (0.92 if kind == "tubular" else 1.0)
        base = 0.85 * band_noise(n, 140 * p, 1400 * p, rng)
        base += 0.55 * band_noise(n, 240 * p, 700 * p, rng)
        base = formant(base, [(300 * p, 0.9, 2.2), (620 * p, 0.55, 2.6), (1200 * p, 0.28, 3.0)])
        base *= smooth_mod(n, 5, 35, rng, 0.18)
        ie = insp_env ** 0.75
        ee = exp_env ** 0.75
        breathing = base * (ie * vi * 0.82 + ee * ve * 1.05)
        hol = (np.sin(2 * np.pi * 165 * p * t) * 0.16
               + np.sin(2 * np.pi * 330 * p * t + 0.6) * 0.08
               + np.sin(2 * np.pi * 495 * p * t + 1.1) * 0.04)
        breathing = breathing + hol * (ie * 0.55 + ee * 0.65)
        if kind == "cavernous":
            breathing = breathing + np.sin(2 * np.pi * 105 * p * t) * 0.14 * (ie + ee)
            d = int(0.048 * SR)
            breathing[d:] += 0.30 * breathing[:-d]
    elif kind == "reduced":
        base = 0.9 * band_noise(n, 90 * pitch, 520 * pitch, rng)
        base += 0.25 * band_noise(n, 200 * pitch, 1200 * pitch, rng)
        base = formant(base, [(170 * pitch, 0.7, 2.0)])
        base *= smooth_mod(n, 6, 35, rng, 0.20)
        breathing = base * (insp_env * vi + exp_env * ve * 0.40)
    else:
        breathing = np.zeros(n)

    if choppy:
        # 吸气音被切分成断续的几段（齿轮样）
        gate = (np.sin(2 * np.pi * 4.2 * t + 0.6 * np.sin(2 * np.pi * 0.8 * t)) > 0).astype(float)
        k = max(1, int(0.014 * SR))
        soft = np.convolve(gate, np.ones(k) / k, mode="same")
        breathing = breathing * (1 - choppy * (1 - soft))
    if lung.get("cheyne"):
        period = 20.0
        amp = (0.5 - 0.5 * np.cos(2 * np.pi * t / period)) ** 1.7
        apnoea = (t % period) < 5.0
        amp = np.where(apnoea, 0.0, amp)
        breathing = breathing * amp

    buf += breathing * 0.55 * level

    # 湿啰音
    cr = lung.get("crackle")
    if cr:
        buf += crackles(n, cyc, cr, rng)
    # 干啰音
    wh = lung.get("wheeze")
    if wh:
        buf += wheeze(n, cyc, wh, rng)
    if lung.get("rhonchi"):
        buf += rhonchi(n, cyc, lung["rhonchi"], rng)
    if lung.get("rub"):
        buf += pleural_rub(n, cyc, lung["rub"], rng)
    if lung.get("stridor"):
        buf += stridor(n, cyc, lung["stridor"], rng)
    if lung.get("voice"):
        buf += voice_sound(n, cyc, lung["voice"], rng)

    # 极轻的室内底噪（心音由运行时按部位叠加）
    buf += 0.0010 * band_noise(n, 40, 3000, np.random.default_rng(7))
    return buf


def crackles(n, cyc, cr, rng):
    """湿啰音：短促的阻尼振荡“爆裂”。细湿啰音调高、衰减快；粗湿啰音调低、略长；
    Velcro 样啰音调更高、更短更密。"""
    out = np.zeros(n)
    typ = cr.get("type", "fine")
    density = cr.get("density", 20)
    phase = cr.get("phase", "both")
    level = cr.get("level", 0.6)
    if typ == "fine":
        dur_ms, f_lo, f_hi, tau_ms, nz_amt = 16.0, 550.0, 1300.0, 3.0, 0.55
    elif typ == "coarse":
        dur_ms, f_lo, f_hi, tau_ms, nz_amt = 30.0, 220.0, 520.0, 6.5, 0.70
    else:  # velcro
        dur_ms, f_lo, f_hi, tau_ms, nz_amt = 12.0, 900.0, 2300.0, 1.8, 0.45
    for c in range(int(n / SR / cyc) + 1):
        c0 = c * cyc
        if phase == "insp_end":
            win = (c0 + 0.24 * cyc, c0 + 0.42 * cyc)
        elif phase == "insp_start":
            win = (c0 + 0.02 * cyc, c0 + 0.10 * cyc)
        elif phase == "insp":
            win = (c0 + 0.02 * cyc, c0 + 0.42 * cyc)
        else:
            win = (c0 + 0.02 * cyc, c0 + 0.86 * cyc)
        cnt = max(1, int(density * (win[1] - win[0])))
        for _ in range(cnt):
            ts = rng.uniform(*win)
            m = int(dur_ms / 1000.0 * SR)
            if m < 8:
                continue
            tt = np.arange(m) / SR
            f = rng.uniform(f_lo, f_hi)
            tau = tau_ms / 1000.0 * rng.uniform(0.7, 1.3)
            e = np.exp(-tt / tau) * (1 - np.exp(-tt / 0.00035))
            s = np.sin(2 * np.pi * f * tt + rng.uniform(0, 6.28)) * e
            s += nz_amt * band_noise(m, f_lo * 0.6, f_hi * 1.5, rng) * e
            # 约 1/4 的啰音带一个紧随其后的“小爆裂”
            if rng.random() < 0.25:
                d = int(rng.uniform(0.008, 0.02) * SR)
                if d + 20 < m:
                    s[d:] += 0.5 * s[: m - d]
            s = s / (np.max(np.abs(s)) + 1e-9) * (level * rng.uniform(0.4, 1.0))
            add(out, ts, s)
    return out


def wheeze(n, cyc, wh, rng):
    """高调干啰音（哮鸣音）：主声部 + 泛音声部（多声性），音高随呼吸相漂移，
    带轻微颤音与气流声；局限性哮鸣音用单声部。"""
    out = np.zeros(n)
    f0 = wh.get("f", 520.0)
    level = wh.get("level", 0.6)
    phase = wh.get("phase", "exp")
    local = wh.get("local", False)
    t = np.arange(n) / SR
    ph = (t / cyc) % 1.0
    if phase == "exp":
        x = (ph - 0.43) / 0.45
        env = np.where((ph > 0.43) & (ph < 0.88), np.sin(np.pi * np.clip(x, 0, 1)) ** 0.55, 0.0)
    elif phase == "insp":
        x = (ph - 0.02) / 0.40
        env = np.where((ph > 0.02) & (ph < 0.42), np.sin(np.pi * np.clip(x, 0, 1)) ** 0.55, 0.0)
    else:
        x = (ph - 0.02) / 0.86
        env = np.where((ph > 0.02) & (ph < 0.88),
                       0.45 + 0.55 * np.sin(np.pi * np.clip(x, 0, 1)) ** 0.7, 0.0)
    # 音高：吸气相内随气流先升后降
    drift = 1.0 + 0.05 * np.sin(np.pi * np.clip((ph - 0.02) / 0.86, 0, 1)) - 0.025
    vib = 1.0 + 0.028 * np.sin(2 * np.pi * (4.6 + 0.4 * np.sin(2 * np.pi * 0.3 * t)) * t)
    f = f0 * drift * vib
    phs = 2 * np.pi * np.cumsum(f) / SR
    sig = np.sin(phs) + 0.42 * np.sin(2 * phs) + 0.18 * np.sin(3 * phs)
    if not local:
        # 第二声部：略高音高，相位与颤音独立 → 双声性
        f2 = f * 1.27 * (1.0 + 0.022 * np.sin(2 * np.pi * 5.1 * t + 1.1))
        phs2 = 2 * np.pi * np.cumsum(f2) / SR
        sig = sig + 0.55 * (np.sin(phs2) + 0.35 * np.sin(2 * phs2))
    sig = sig * env
    sig += 0.22 * band_noise(n, f0 * 0.6, f0 * 1.8, rng) * env
    sig *= smooth_mod(n, 3, 22, rng, 0.15)
    m = np.max(np.abs(sig))
    return sig / m * level if m > 0 else sig


def rhonchi(n, cyc, level, rng):
    """低调干啰音（鼾音）：100~200 Hz 粗糙乐音，带鼾声样颤动。"""
    t = np.arange(n) / SR
    ph = (t / cyc) % 1.0
    x = np.clip((ph - 0.02) / 0.90, 0, 1)
    env = np.where((ph > 0.02) & (ph < 0.92), 0.55 + 0.45 * np.sin(np.pi * x) ** 0.6, 0.0)
    f = 125.0 * (1 + 0.06 * np.sin(2 * np.pi * 0.8 * t)
                 + 0.03 * band_noise(n, 0.5, 3.0, rng))
    phs = 2 * np.pi * np.cumsum(f) / SR
    sig = (np.sin(phs) * 0.8 + 0.35 * np.sin(2 * phs) + 0.22 * np.sin(3 * phs)
           + 0.10 * np.sin(4 * phs))
    rough = 0.55 + 0.45 * np.sin(2 * np.pi * 13 * t + 1.5 * np.sin(2 * np.pi * 1.3 * t)) ** 2
    sig = sig * rough * env + 0.35 * band_noise(n, 90, 700, rng) * env * (0.6 + 0.4 * rough)
    m = np.max(np.abs(sig))
    return sig / m * level * 0.8 if m > 0 else sig


def pleural_rub(n, cyc, level, rng):
    """胸膜摩擦音：粗糙颗粒在吸气相与呼气相反复出现的摩擦声。"""
    t = np.arange(n) / SR
    ph = (t / cyc) % 1.0
    env = np.where((ph > 0.04) & (ph < 0.88), 1.0, 0.0)
    env = env * (0.55 + 0.45 * np.sin(np.pi * np.clip((ph - 0.04) / 0.84, 0, 1)))
    grain = band_noise(n, 70, 700, rng) * 0.80 + band_noise(n, 400, 1800, rng) * 0.35
    rough = 0.42 + 0.58 * np.abs(band_noise(n, 3, 26, rng)) ** 0.7
    sig = grain * rough * env
    m = np.max(np.abs(sig))
    return sig / m * level * 0.9 if m > 0 else sig


def stridor(n, cyc, level, rng):
    """吸气性喉鸣（喘鸣）：高调、吸气相。"""
    t = np.arange(n) / SR
    ph = (t / cyc) % 1.0
    env = np.where((ph > 0.02) & (ph < 0.40), np.sin(np.pi * np.clip(ph / 0.40, 0, 1)) ** 0.7, 0.0)
    f = 720.0 * (1 + 0.03 * np.sin(2 * np.pi * 4.5 * t))
    phs = 2 * np.pi * np.cumsum(f) / SR
    sig = (np.sin(phs) + 0.6 * np.sin(2 * phs) + 0.35 * np.sin(3 * phs) + 0.2 * np.sin(4 * phs)) * env
    sig += 0.3 * band_noise(n, 300, 3000, rng) * env
    sig *= smooth_mod(n, 3, 20, rng, 0.12)
    m = np.max(np.abs(sig))
    return sig / m * level if m > 0 else sig


def voice_sound(n, cyc, voice, rng):
    """语音共振（支气管语音 / 羊鸣音 / 胸耳语音）。用共振峰脉冲串合成。"""
    out = np.zeros(n)
    typ = voice.get("type", "bronchophony")
    level = voice.get("level", 0.6)
    form = {"bronchophony": (620, 1200, 2500),
            "egophony": (900, 1500, 2600),
            "pectoriloquy": (560, 1100, 2400)}[typ]
    for c in range(int(n / SR / cyc) + 1):
        start = c * cyc + 0.55 * cyc
        dur = 0.55
        m = int(dur * SR)
        if m < 32:
            continue
        t = np.arange(m) / SR
        f0 = 118 * (1 + 0.004 * np.sin(2 * np.pi * 5 * t))
        pulses = np.zeros(m)
        acc = 0.0
        while acc < dur:
            i = int(acc * SR)
            if i < m:
                pulses[i] = 1.0
            acc += 1.0 / f0[int(min(i, m - 1))]
        spec = np.fft.rfft(pulses)
        f = np.fft.rfftfreq(m, 1.0 / SR)
        shape = np.zeros_like(f)
        for fm, bw in zip(form, (90, 110, 150)):
            shape += np.exp(-0.5 * ((f - fm) / bw) ** 2)
        y = np.fft.irfft(spec * shape, m)
        y = y / (np.max(np.abs(y)) + 1e-9)
        e = env_ad(m, 0.03) * np.minimum((dur - t) / 0.08, 1.0)
        add(out, start, y * e * level)
    return out


# ---------------------------------------------------------------- 组装
def _soft_limit(v, knee=0.80, top=0.97):
    """超过 knee 的部分平滑压缩到 top 以内，小信号完全线性（不改变正常音量）。"""
    a = np.abs(v)
    over = a > knee
    if not np.any(over):
        return v
    out = v.copy()
    span = top - knee
    out[over] = np.sign(v[over]) * (knee + span * np.tanh((a[over] - knee) / span))
    return out


def synth_item(item):
    spec = dict(item["spec"])
    rng = np.random.default_rng(1000 + item["id"])
    if "lung" in spec:
        sig = synth_lung(spec, rng)
    else:
        sig = synth_heart(spec, rng)

    sig = sig - np.mean(sig)
    peak = np.max(np.abs(sig))
    if peak > 0:
        sig = sig / peak
    sig = np.tanh(sig * 1.15) / math.tanh(1.15)
    gain = spec.get("gain", 0.88)
    if "lung" in spec:
        # 呼吸音的 level 直接体现为响度：减弱/消失的呼吸音确实更轻，增强的呼吸音更响
        gain = gain * float((spec.get("lung") or {}).get("level", 1.0))
    sig = _soft_limit(sig * gain)
    # 呼吸/心搏序列首尾对齐到周期起点（≈0），循环无缝，无需淡入淡出
    return sig


def write_wav(path, sig):
    data = np.clip(sig, -1, 1)
    pcm = (data * 32767).astype("<i2").tobytes()
    with wave.open(path, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(SR)
        w.writeframes(pcm)


# ---------------------------------------------------------------- 自检图
def write_spectrogram_png(path, sig, width=760, height=360):
    """用纯 numpy 生成频谱图 PNG（无需 matplotlib）。"""
    import struct
    import zlib
    n = len(sig)
    win = 1024
    hop = max(1, (n - win) // width)
    frames = []
    w = np.hanning(win)
    for i in range(0, n - win, hop):
        seg = sig[i:i + win] * w
        mag = np.abs(np.fft.rfft(seg))[:400]
        frames.append(20 * np.log10(mag + 1e-6))
        if len(frames) >= width:
            break
    arr = np.array(frames).T[::-1]
    arr = np.clip((arr + 60) / 60, 0, 1)
    arr = np.array([[x * 0.9 for x in row] for row in arr])  # 灰阶
    arr = (arr * 255).astype(np.uint8)
    h, w_ = arr.shape
    raw = b"".join(b"\x00" + arr[r].tobytes() for r in range(h))

    def chunk(tag, data):
        c = struct.pack(">I", len(data)) + tag + data
        return c + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)
    png = b"\x89PNG\r\n\x1a\n"
    png += chunk(b"IHDR", struct.pack(">IIBBBBB", w_, h, 8, 0, 0, 0, 0))
    png += chunk(b"IDAT", zlib.compress(raw, 6))
    png += chunk(b"IEND", b"")
    with open(path, "wb") as f:
        f.write(png)


def main():
    os.makedirs(OUT_DIR, exist_ok=True)
    preview = "--preview" in sys.argv
    pdir = os.path.join(ROOT, "preview")
    if preview:
        os.makedirs(pdir, exist_ok=True)
    for item in ITEMS:
        sig = synth_item(item)
        path = os.path.join(OUT_DIR, "%02d.wav" % item["id"])
        write_wav(path, sig)
        if preview and item["id"] in (1, 36, 40, 55, 57, 75, 80, 81):
            write_spectrogram_png(os.path.join(pdir, "%02d_%s.png" % (item["id"], "spec")), sig)
        print("  %2d %-24s %5.2fs" % (item["id"], item["name"], len(sig) / SR))
    print("完成：%d 个音频 -> %s" % (len(ITEMS), OUT_DIR))


if __name__ == "__main__":
    main()