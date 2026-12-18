# -*- coding: utf-8 -*-
"""低多边形 3D 人体（医用模拟假人）网格与投影：纯 Python，无第三方依赖。

模型空间：x 向右（患者左侧）、y 向上、z 指向胸腹前方（面向观察者）。
单位米，按成人上半身比例建模：
    头顶 0.98 · 下颌 0.75 · 肩峰 0.66 · 乳头线 0.52 · 剑突 0.42
    脐 0.27 · 髂嵴 0.08 · 髋 -0.02 · 截断面 -0.30
"""
import math

SKIN = (231, 226, 214)
SKIN_DARK = (176, 170, 158)
CUT = (146, 140, 128)
STAND = (62, 71, 84)
BASE = (38, 46, 56)

SE_N = 2.4   # 躯干横断面超椭圆指数


# ---------------------------------------------------------------- 平滑剖面
def _catmull(p0, p1, p2, p3, t):
    t2, t3 = t * t, t * t * t
    return 0.5 * ((2 * p1) + (-p0 + p2) * t + (2 * p0 - 5 * p1 + 4 * p2 - p3) * t2 +
                  (-p0 + 3 * p1 - 3 * p2 + p3) * t3)


class Profile:
    def __init__(self, pts):
        self.pts = sorted(pts, key=lambda p: p[0])

    def _interp(self, y, idx):
        pts = self.pts
        if y <= pts[0][0]:
            return pts[0][idx]
        if y >= pts[-1][0]:
            return pts[-1][idx]
        for i in range(len(pts) - 1):
            if pts[i][0] <= y <= pts[i + 1][0]:
                p0 = pts[max(i - 1, 0)]
                p1 = pts[i]
                p2 = pts[i + 1]
                p3 = pts[min(i + 2, len(pts) - 1)]
                t = (y - p1[0]) / (p2[0] - p1[0])
                return _catmull(p0[idx], p1[idx], p2[idx], p3[idx], t)
        return pts[-1][idx]

    def a(self, y):
        return self._interp(y, 1)

    def b(self, y):
        return self._interp(y, 2)


TORSO_PROFILE = Profile([
    (-0.10, 0.128, 0.090),
    (-0.02, 0.168, 0.110),
    (0.06, 0.173, 0.114),
    (0.16, 0.162, 0.110),
    (0.24, 0.151, 0.105),
    (0.33, 0.153, 0.106),
    (0.42, 0.170, 0.116),
    (0.52, 0.184, 0.126),
    (0.585, 0.210, 0.120),
    (0.625, 0.226, 0.112),
    (0.655, 0.232, 0.105),
    (0.678, 0.200, 0.100),
    (0.694, 0.170, 0.092),
    (0.706, 0.134, 0.081),
    (0.716, 0.098, 0.071),
    (0.726, 0.066, 0.058),
])

TORSO_Y0, TORSO_Y1 = -0.10, 0.726
TORSO_RADIAL = 30
TORSO_RINGS = 26


def torso_point(y, theta):
    a = TORSO_PROFILE.a(y)
    b = TORSO_PROFILE.b(y)
    ct, st = math.cos(theta), math.sin(theta)
    x = a * math.copysign(abs(ct) ** (2.0 / SE_N), ct)
    z = b * math.copysign(abs(st) ** (2.0 / SE_N), st)
    if 0.36 < y < 0.66 and z > 0:                       # 胸大肌轮廓
        g = math.exp(-((abs(x) - 0.082) ** 2) / (0.052 ** 2) - ((y - 0.545) ** 2) / (0.075 ** 2))
        z += 0.014 * g
    if z < 0:                                            # 背部、臀部
        z -= 0.008 * math.exp(-((y - 0.58) ** 2) / 0.012)
        z -= 0.012 * math.exp(-((y - 0.02) ** 2) / 0.008)
    return x, y, z


def torso_surface_z(x, y):
    """给定 (x,y) 求前侧躯干表面 z。"""
    a = TORSO_PROFILE.a(y)
    b = TORSO_PROFILE.b(y)
    u = min(abs(x) / a, 0.999)
    z = b * (1.0 - u ** SE_N) ** (1.0 / SE_N)
    if 0.36 < y < 0.66:
        z += 0.014 * math.exp(-((abs(x) - 0.082) ** 2) / (0.052 ** 2) - ((y - 0.545) ** 2) / (0.075 ** 2))
    return z


def site_position(x, y, back=False):
    """把平面坐标 (x, y) 贴到躯干表面，返回 (点, 外法线)。"""
    z = torso_surface_z(x, y) * (-1.0 if back else 1.0)
    a = TORSO_PROFILE.a(y)
    b = TORSO_PROFILE.b(y)
    u = max(min(x / a, 0.985), -0.985)
    v = max(min(z / b, 0.985), -0.985)
    nx = math.copysign(abs(u) ** (SE_N - 1) / a, u)
    nz = math.copysign(abs(v) ** (SE_N - 1) / b, v)
    mm = math.hypot(nx, nz) or 1.0
    nx, nz = nx / mm, nz / mm
    off = 0.005
    return (x + nx * off, y, z + nz * off), (nx, 0.0, nz)


# ---------------------------------------------------------------- 网格
def _cross_normal(p0, p1, p2):
    ux, uy, uz = p1[0] - p0[0], p1[1] - p0[1], p1[2] - p0[2]
    vx, vy, vz = p2[0] - p0[0], p2[1] - p0[1], p2[2] - p0[2]
    nx = uy * vz - uz * vy
    ny = uz * vx - ux * vz
    nz = ux * vy - uy * vx
    m = math.sqrt(nx * nx + ny * ny + nz * nz) or 1.0
    return (nx / m, ny / m, nz / m)


def _center(pts):
    n = len(pts)
    return (sum(p[0] for p in pts) / n, sum(p[1] for p in pts) / n, sum(p[2] for p in pts) / n)


class Mesh:
    def __init__(self):
        self.faces = []

    def add_quad(self, p0, p1, p2, p3, color, inside):
        n = _cross_normal(p0, p1, p2)
        c = ((p0[0] + p1[0] + p2[0] + p3[0]) / 4.0,
             (p0[1] + p1[1] + p2[1] + p3[1]) / 4.0,
             (p0[2] + p1[2] + p2[2] + p3[2]) / 4.0)
        d = (c[0] - inside[0], c[1] - inside[1], c[2] - inside[2])
        if n[0] * d[0] + n[1] * d[1] + n[2] * d[2] < 0:
            n = (-n[0], -n[1], -n[2])
        self.faces.append(((p0, p1, p2, p3), n, color))

    def loft(self, rings, color, close=True):
        nx = len(rings[0])
        for r in range(len(rings) - 1):
            up, dn = rings[r], rings[r + 1]
            c0, c1 = _center(up), _center(dn)
            inside = ((c0[0] + c1[0]) / 2.0, (c0[1] + c1[1]) / 2.0, (c0[2] + c1[2]) / 2.0)
            for i in range(nx if close else nx - 1):
                j = (i + 1) % nx
                self.add_quad(up[i], up[j], dn[j], dn[i], color, inside)

    def cap(self, ring, color, inside):
        c = _center(ring)
        for i in range(len(ring)):
            j = (i + 1) % len(ring)
            self.add_quad(c, ring[i], ring[j], c, color, inside)


def _ring_torso(y, nx=TORSO_RADIAL):
    return [torso_point(y, 2 * math.pi * i / nx) for i in range(nx)]


def _ring_circle(cx, cy, cz, rx, rz, nx=14):
    return [(cx + rx * math.cos(2 * math.pi * i / nx), cy,
             cz + rz * math.sin(2 * math.pi * i / nx)) for i in range(nx)]


def build_body():
    m = Mesh()

    # ---------- 躯干 ----------
    ys = [TORSO_Y0 + (TORSO_Y1 - TORSO_Y0) * i / TORSO_RINGS for i in range(TORSO_RINGS + 1)]
    rings = [_ring_torso(y) for y in ys]
    m.loft(rings, SKIN)
    m.cap(rings[0], CUT, (0, TORSO_Y0 + 0.06, 0))
    m.cap(rings[-1], SKIN_DARK, (0, TORSO_Y1 - 0.06, 0))

    # ---------- 颈 ----------
    neck = []
    for i, y in enumerate([0.688, 0.720, 0.760, 0.800]):
        r = 0.074 - 0.0072 * i
        neck.append(_ring_circle(0.0, y, 0.008, r, r * 0.90, 18))
    m.loft(neck, SKIN)
    m.cap(neck[0], SKIN_DARK, (0, 0.75, 0))
    m.cap(neck[-1], SKIN, (0, 0.75, 0))

    # ---------- 头 ----------
    cx, cy, cz = 0.0, 0.870, 0.014
    rx, ry, rz = 0.094, 0.112, 0.101
    head = []
    for k in range(1, 11):
        phi = math.pi * k / 11.0
        rr = math.sin(phi)
        head.append(_ring_circle(cx, cy + ry * math.cos(phi), cz, rx * rr, rz * rr, 18))
    m.loft(head, SKIN)
    m.cap(head[0], SKIN_DARK, (cx, cy + 0.03, cz))
    m.cap(head[-1], SKIN, (cx, cy - 0.03, cz))

    # ---------- 双臂（含三角肌） ----------
    for side in (1, -1):
        pts = [(0.204, 0.660, 0.000, 0.062),
               (0.206, 0.600, 0.000, 0.060),
               (0.208, 0.545, -0.004, 0.059),
               (0.209, 0.480, -0.008, 0.058),
               (0.212, 0.395, -0.010, 0.055),
               (0.214, 0.300, -0.010, 0.052),
               (0.215, 0.205, -0.008, 0.049),
               (0.214, 0.120, -0.004, 0.046),
               (0.212, 0.045, 0.000, 0.044)]
        arm = [_ring_circle(side * x, y, z, r, r * 0.94, 14) for (x, y, z, r) in pts]
        m.loft(arm, SKIN)
        dome = [_ring_circle(side * x, y, 0.0, r, r * 0.95, 14)
                for (x, y, r) in [(0.199, 0.666, 0.044),
                                  (0.196, 0.672, 0.026),
                                  (0.195, 0.676, 0.011)]]
        m.loft(dome, SKIN)
        m.cap(dome[-1], SKIN, (side * 0.196, 0.65, 0))
        m.cap(arm[-1], CUT, (side * 0.212, 0.10, 0))

    # ---------- 支架 ----------
    stand = [_ring_circle(0.0, y, 0.0, 0.044, 0.044, 12) for y in (-0.08, -0.17, -0.24)]
    m.loft(stand, STAND)
    base = [_ring_circle(0.0, -0.235, 0.0, 0.070, 0.070, 18),
            _ring_circle(0.0, -0.258, 0.0, 0.132, 0.132, 18),
            _ring_circle(0.0, -0.272, 0.0, 0.134, 0.134, 18)]
    m.loft(base, BASE)
    m.cap(base[0], BASE, (0.0, -0.22, 0.0))
    m.cap(base[-1], BASE, (0.0, -0.22, 0.0))
    return m


def bounds(mesh):
    ys = [p[1] for face in mesh.faces for p in face[0]]
    xs = [p[0] for face in mesh.faces for p in face[0]]
    return min(xs), max(xs), min(ys), max(ys)


def decor_lines():
    """体表参考线（胸骨中线、锁骨、乳头、脐），用于辨认朝向与部位。"""
    lines = []
    mid = []
    for y in [0.70, 0.64, 0.58, 0.52, 0.46, 0.40, 0.33]:
        mid.append((0.0, y, torso_surface_z(0.0, y) + 0.002))
    lines.append((mid, "#a89f8e", 2))
    for side in (1, -1):
        clav = []
        for x in [0.012, 0.05, 0.09, 0.13, 0.168]:
            y = 0.700 - 0.045 * (x / 0.168) ** 1.4
            clav.append((side * x, y, torso_surface_z(side * x, y) + 0.002))
        lines.append((clav, "#b3a999", 2))
    for side in (1, -1):
        ring = []
        cx, cy = side * 0.086, 0.545
        for k in range(13):
            a = 2 * math.pi * k / 12
            x = cx + 0.011 * math.cos(a)
            y = cy + 0.011 * math.sin(a)
            ring.append((x, y, torso_surface_z(x, y) + 0.002))
        lines.append((ring, "#b08a7a", 2))
    ring = []
    for k in range(13):
        a = 2 * math.pi * k / 12
        x = 0.012 * math.cos(a)
        y = 0.330 + 0.010 * math.sin(a)
        ring.append((x, y, torso_surface_z(x, y) + 0.002))
    lines.append((ring, "#a89f8e", 2))
    return lines


# ---------------------------------------------------------------- 相机
class Camera:
    def __init__(self):
        self.yaw = 0.0
        self.pitch = 0.05
        self.scale = 520.0
        self.cx = 0.0
        self.cy = 0.0
        self.focus_y = 0.34

    def project(self, p):
        x, y, z = p
        y -= self.focus_y
        cy_, sy_ = math.cos(self.yaw), math.sin(self.yaw)
        x, z = x * cy_ + z * sy_, -x * sy_ + z * cy_
        cp, sp = math.cos(self.pitch), math.sin(self.pitch)
        y, z = y * cp - z * sp, y * sp + z * cp
        s = self.scale
        return (self.cx + x * s, self.cy - y * s, z)

    def rotate_normal(self, n):
        x, y, z = n
        cy_, sy_ = math.cos(self.yaw), math.sin(self.yaw)
        x, z = x * cy_ + z * sy_, -x * sy_ + z * cy_
        cp, sp = math.cos(self.pitch), math.sin(self.pitch)
        y, z = y * cp - z * sp, y * sp + z * cp
        return (x, y, z)
