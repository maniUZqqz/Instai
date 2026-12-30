#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""موتورِ «اکشنِ انیمه»: از چند نقاشیِ ثابت یک نبردِ کوتاه می‌سازد؛ حرکت، دوربین، جلوه و صدا همه با کد (پردازنده؛ کارتِ گرافیک لازم نیست).

چرا (۱۴۰۵/۱۰/۰۹): مدلِ ویدیو در حرکتِ تند دست و صورت را به هم می‌ریزد. انیمه هم در نماهای تند نقاشیِ ثابت را با همین فن‌ها زنده می‌کند: شخصیت و زمینه جدا
کشیده می‌شوند، زمینه می‌دود، دوربین می‌لرزد، خطِ سرعت و هاله و قابِ سیاه‌وسفیدِ ضربه رویش می‌آید و نما هر یک‌ونیم ثانیه عوض می‌شود.

    python action_engine.py render --spec spec.json --pics پوشه --out-dir out --ffmpeg ffmpeg

`spec.json`: {"width", "height", "fps", "beats": [{"name", "seconds"}…], "pics": {نقش: نامِ فایل}, "colour": [r,g,b], "rival": [r,g,b], "key": "green"|"magenta"}.
نقش‌های نقاشی: stare (چهره، تمامِ قاب)؛ charge، fly، strike، lunge، back (قهرمان روی زمینهٔ یک‌دست)؛ foe، foe_hit (حریف، همان‌طور)؛ place، after (زمینهٔ بی‌آدم).
ضرب‌ها در ``BEATS``؛ ضربی که نقاشی‌اش نیست کنار می‌رود و وقتش به بقیه می‌رسد. خروجی: action.mp4 (بی‌صدا) و action.wav.
پیشرفت `NMPROGRESS <0..1> متن` و جواب `NMRESULT <json>` روی stdout (همان قراردادِ `multiangle_engine.py`). جلوه‌ها در ``action_fx.py``، صدا در ``action_sound.py``."""
from __future__ import annotations

import argparse
import json
import math
import os
import subprocess
import sys
import time
from concurrent.futures import ProcessPoolExecutor

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import cv2  # noqa: E402
import numpy as np  # noqa: E402

import action_fx as fx  # noqa: E402
from action_fx import key  # noqa: E402

VERSION = "1.0"
DRAWINGS = 12                       # نقاشی در ثانیه: مثلِ انیمه، نه نرمیِ ویدیو؛ دوربین در هر قاب حرکت می‌کند
NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)


# ------------------------------------------------------------------ نقاشی‌ها
def cut_out(picture: np.ndarray, key_colour: str = "green") -> np.ndarray:
    """شخصیت را از زمینهٔ یک‌دست جدا می‌کند ⇐ BGRA با حاشیهٔ خالی. رنگِ زمینه از لبه‌ها هم پاک می‌شود و لکه‌های جدا کنار می‌روند."""
    a = picture.astype(np.float32); b, g, r = a[..., 0], a[..., 1], a[..., 2]
    k = np.minimum(r, b) - g if key_colour == "magenta" else g - np.maximum(r, b)
    al = 1 - np.clip((k - 18) / 70, 0, 1)
    n, lab, st, _ = cv2.connectedComponentsWithStats((al > 0.5).astype(np.uint8))
    big = st[1:, 4].max() if n > 1 else 0
    keep = np.array([False] + [st[i, 4] > max(60, big * 0.0006) for i in range(1, n)])
    al = al * (cv2.dilate(keep[lab].astype(np.uint8), np.ones((5, 5), np.uint8)) > 0)
    if key_colour == "magenta":
        a[..., 0], a[..., 2] = np.minimum(b, g + 40), np.minimum(r, g + 60)
    else:
        a[..., 1] = np.minimum(g, np.maximum(r, b) + 6)
    ys, xs = np.where(al > 0.5)
    if len(ys) < 400:
        raise ValueError("the drawing has no figure on a plain background")
    p = 60; y0, y1, x0, x1 = max(ys.min() - p, 0), min(ys.max() + p, a.shape[0]), max(xs.min() - p, 0), min(xs.max() + p, a.shape[1])
    return cv2.copyMakeBorder(np.dstack([a, al * 255])[y0:y1, x0:x1], p, p, p, p, cv2.BORDER_CONSTANT, value=(0, 0, 0, 0))


def melt(cel: np.ndarray, part: float = 0.20) -> np.ndarray:
    """پایینِ نقاشی‌ای را که لبهٔ کاغذ بریده، پاره‌پاره محو می‌کند تا حریف از دلِ دود بیرون آمده باشد، نه این‌که صاف بریده شده باشد."""
    ys = np.where(cel[..., 3].max(axis=1) > 128)[0]; n = max(1.0, (ys[-1] - ys[0]) * part); h, w = cel.shape[:2]; yy = np.arange(h, dtype=np.float32)[:, None]
    noise = cv2.resize(fx._noise(5), (w, h), interpolation=cv2.INTER_LINEAR); out = cel.copy()
    out[..., 3] *= np.clip((ys[-1] - yy) / n + (noise - 0.5) * 1.1 - 0.15, 0, 1)
    return out


class Scene:
    """اندازهٔ قاب، رنگ‌ها و نقاشی‌های آمادهٔ یک نبرد. `u` یکای طول است (قابِ ۱۲۸۰ پیکسلی = ۱) تا جلوه‌ها در هر اندازه یک‌شکل باشند."""

    def __init__(self, spec: dict, folder: str):
        """ورودی: مشخصات (``spec.json``) و پوشهٔ نقاشی‌ها."""
        self.w, self.h, self.fps = int(spec.get("width") or 1080), int(spec.get("height") or 1920), float(spec.get("fps") or 30)
        self.u = max(self.w * 16 / 9, self.h) / 1280.0 if self.w < self.h else self.h / 720.0
        self.pics = {k: os.path.join(folder, v) for k, v in (spec.get("pics") or {}).items() if v and os.path.isfile(os.path.join(folder, v))}
        self.colour, self.rival = (tuple(float(x) for x in reversed(spec.get(k) or d)) for k, d in (("colour", (40, 150, 255)), ("rival", (150, 20, 90))))
        self.key, self._cache = str(spec.get("key") or "green"), {}

    def has(self, *roles: str) -> bool:
        """آیا نقاشیِ همهٔ این نقش‌ها هست؟"""
        return all(r in self.pics for r in roles)

    def plate(self, role: str) -> np.ndarray:
        """نقاشیِ تمام‌قاب (زمینه یا چهره)."""
        if role not in self._cache:
            self._cache[role] = cv2.imdecode(np.fromfile(self.pics[role], np.uint8), cv2.IMREAD_COLOR).astype(np.float32)
        return self._cache[role]

    def cel(self, role: str):
        """شخصیتِ بریده و نقشهٔ بادِ مو و لباسش."""
        if ("cel", role) not in self._cache:
            c = cut_out(cv2.imdecode(np.fromfile(self.pics[role], np.uint8), cv2.IMREAD_COLOR), self.key); c = melt(c) if role.startswith("foe") else c; self._cache[("cel", role)] = (c, fx.wind_map(c))
        return self._cache[("cel", role)]


class Camera:
    """دوربینِ یک نما: بزرگ‌نمایی `z`، جا `x`،`y`، چرخش `r` و لرزش `shake`؛ هر کدام عدد یا مسیرِ ``fx.key``."""

    def __init__(self, scene: Scene, **track):
        """ورودی: صحنه و مسیرها."""
        self.s, self.t = scene, track

    def at(self, t: float):
        """حالتِ دوربین در زمانِ t: (بزرگ‌نمایی، x، y، چرخش)."""
        z, x, y, r = (key(self.t.get(k, d), t) for k, d in (("z", 1.0), ("x", 0.5), ("y", 0.5), ("r", 0.0))); s, f = key(self.t.get("shake", 0.0), t), self.t.get("freq", 13.0)
        return z, x + s * fx.noise1(1, t * f), y + s * fx.noise1(2, t * f) * 0.7, r + s * 38 * fx.noise1(3, t * f * 0.8)

    def back(self, role: str, t: float, scale=1.0, y=0.5, depth=0.35, rush=0.0, angle=0.0, dim=1.0, soft=0.0) -> np.ndarray:
        """زمینه از دیدِ دوربین. `depth` هرچه کمتر، دورتر؛ `rush` کشیدگیِ دویدن، `soft` محوی، `dim` تاریکی."""
        s = self.s; z, cx, cy, r = self.at(t); p = s.plate(role); ph, pw = p.shape[:2]; zz = 1 + (z - 1) * depth
        k = max(s.w / pw, s.h / ph) * key(scale, t) * zz * 1.12
        m = fx.affine(s.w, s.h, pw, ph, s.w / 2 + (0.5 - cx) * depth * s.w * zz, s.h * y + (0.5 - cy) * depth * s.h * zz, k, r * depth)
        q = cv2.warpAffine(p, m, (s.w, s.h), flags=cv2.INTER_LINEAR if k > 0.6 else cv2.INTER_AREA, borderMode=cv2.BORDER_REFLECT)
        q = fx.smear(q, key(rush, t) * s.u, angle); so = key(soft, t)
        return (cv2.GaussianBlur(q, (0, 0), so * s.u) if so > 0 else q) * key(dim, t)

    def figure(self, role: str, t: float, x, y, h, rot=0.0, sx=1.0, sy=1.0, depth=1.0, wind=0.0, tint=None):
        """شخصیت از دیدِ دوربین ⇐ (لایهٔ premultiplied، مرکزش). `h` بلندیِ نقاشی نسبت به قاب."""
        s = self.s; z, cx, cy, r = self.at(t); c, wm = s.cel(role); zz = 1 + (z - 1) * depth; ch, cw = c.shape[:2]
        px, py = (key(x, t) - 0.5) * s.w * zz + s.w / 2 + (0.5 - cx) * depth * s.w * zz, (key(y, t) - 0.5) * s.h * zz + s.h / 2 + (0.5 - cy) * depth * s.h * zz
        d = fx.blow(c, wm, math.floor(t * DRAWINGS) / DRAWINGS, key(wind, t) * ch / 900); k = key(h, t) * s.h / ch * zz
        q = cv2.warpAffine(fx.premul(d), fx.affine(s.w, s.h, cw, ch, px, py, k, key(rot, t) + r * depth, key(sx, t), key(sy, t)), (s.w, s.h),
                           flags=cv2.INTER_AREA if k < 0.6 else cv2.INTER_LINEAR, borderMode=cv2.BORDER_CONSTANT, borderValue=(0, 0, 0, 0))
        if tint:
            q[..., :3] *= np.float32(tint)
        return q, (px, py)

    def moving(self, t: float, n: int, draw):
        """میانگینِ چند لحظهٔ نزدیک (محویِ حرکت). `draw(t)` یک لایه یا قاب می‌دهد."""
        return draw(t) if n <= 1 else sum(draw(t + (i / n - 0.5) * 0.65 / self.s.fps) for i in range(n)) / n


def step(t: float, rate: int = DRAWINGS) -> int:
    """شمارهٔ نقاشیِ این لحظه: بذرِ جلوه‌هایی که با هر نقاشی عوض می‌شوند."""
    return int(t * rate + 1e-6)


# ------------------------------------------------------------------ ضرب‌ها: هر تابع قابِ لحظهٔ t از نمایی به درازای d را می‌کشد
def stare(s: Scene, t: float, d: float) -> np.ndarray:
    """چشمِ قهرمان از نزدیک؛ قاب باریک است و باز می‌شود، برقی از جلوی چهره می‌گذرد."""
    cam = Camera(s, z=[(0, 1.10), (d, 1.26, "io")], y=[(0, 0.44), (d, 0.435)], shake=0.002, freq=4); at = d * 0.70
    img = cam.back("stare", t, depth=1.0, dim=[(0, 0.35), (min(0.25, d / 4), 0.92, "out"), (d, 1.0)])
    if at - 0.10 < t < at + 0.20:
        img = fx.lightning(img, (s.w * -0.05, s.h * 0.66), (s.w * 1.05, s.h * 0.56), 40 + step(t), s.colour, 4 * s.u, 2, 0.8) * (1 + 0.25 * max(0.0, 1 - abs(t - at) / 0.16))
    b = int(s.h * 0.17 * (1 - 0.35 * fx.ease("io", t / d))); img[:b] = 0; img[s.h - b:] = 0
    return fx.finish(img, tint=(1.05, 1, 0.97))


def face_off(s: Scene, t: float, d: float) -> np.ndarray:
    """حریف بالای سرِ قهرمان می‌غرد؛ قهرمان از پشت در پیش‌زمینه است."""
    w, h, u, r0 = s.w, s.h, s.u, d * 0.36
    cam = Camera(s, z=[(0, 1.0), (d, 1.10, "lin")], x=[(0, 0.46), (d, 0.53, "lin")], shake=[(0, 0.003), (r0 - 0.07, 0.003), (r0, 0.02), (r0 + 0.5, 0.004)])
    img = cam.back("place", t, 1.05, 0.46); size = 0.62 * (1 + 0.05 * math.sin(t * 5) + 0.07 * max(0, 1 - abs(t - r0 - 0.12) / 0.25))
    foe, _ = cam.figure("foe", t, 0.60, [(0, 0.42), (d, 0.40)], size, rot=1.5 * math.sin(t * 2.1), depth=0.62, wind=16)
    img = fx.over(fx.aura(img, foe[..., 3] / 255, t, s.rival, 70 * u, 0.9), foe)
    night = [tuple(k * c + a for c in s.rival) for k, a in ((0.26, 30), (0.07, 8))]                                                 # دودِ خودِ حریف، تیره
    img = fx.dust(img, t, w * 0.60, h * (0.43 + size * 0.42), 5, 18, 310 * u, 250 * u, 1.9, *night, 90 * u, loop=True)
    if s.has("back"):
        img = fx.over(img, cam.figure("back", t, [(0, 0.27), (d, 0.23)], 0.75, 0.56, depth=1.35, wind=20, tint=(0.95, 0.9, 0.9))[0])
    if r0 - 0.07 < t < r0 + 0.48:
        img = fx.ink(img, fx.focus_lines(w, h, w * 0.6, h * 0.30, w * 0.42, 70, step(t), 0.9), (235, 225, 235), 0.55 * (1 - (t - r0 + 0.07) / 0.55))
    return fx.finish(fx.chroma(img, 5 * u * max(0, 1 - abs(t - r0) / 0.12)))


def charge(s: Scene, t: float, d: float) -> np.ndarray:
    """قهرمان نیرو جمع می‌کند: هاله بلند می‌شود، صاعقه می‌پیچد، سنگ‌ریزه از زمین کنده می‌شود و دوربین آخرش هجوم می‌برد."""
    w, h, u, p = s.w, s.h, s.u, fx.ease("in", t / d)
    cam = Camera(s, z=[(0, 1.0), (d - 0.25, 1.10, "io"), (d, 1.55, "rush")], shake=[(0, 0.002), (d, 0.022, "in")], freq=16)

    def draw(tt: float) -> np.ndarray:
        """زمینه، هاله و قهرمان در یک لحظه."""
        q, _ = cam.figure("charge", tt, 0.5, [(0, 0.575), (d, 0.56)], 0.72, sy=1 - 0.012 * math.sin(tt * 22), wind=[(0, 14), (d, 34)])
        return fx.over(fx.aura(cam.back("place", tt, 1.35, 0.52, 0.4, dim=[(0, 0.75), (d, 0.42)], soft=5), q[..., 3] / 255, t, s.colour, (60 + 110 * p) * u, 0.55 + 0.75 * p), q)
    img = cam.moving(t, 3 if t > d - 0.2 else 1, draw); x, y = cam.figure("charge", t, 0.5, 0.57, 0.05)[1]
    img = fx.debris(img, 0.15 + t * 0.55, x, h * 0.93, 9, 22, 760 * u, 20 * u, (52, 36, 32), (255, 190, 110), (225, 315), -40 * u, 4); r = np.random.default_rng(step(t))
    for i in range(1 + int(3 * p)):
        a, b = r.uniform(0, 6.28), r.uniform(0, 6.28)
        img = fx.lightning(img, (x + math.cos(a) * w * 0.42, y + math.sin(a) * h * 0.26), (x + math.cos(b) * w * 0.36, y + math.sin(b) * h * 0.30), step(t) * 7 + i, s.colour, (2.5 + 2 * p) * u, 2, 0.75)
    img = fx.ink(img, fx.focus_lines(w, h, x, y - h * 0.05, w * (0.62 - 0.16 * p), int(50 + 60 * p), step(t), 0.8 + 0.5 * p), (255, 240, 220), 0.25 + 0.45 * p)
    return fx.finish(img, 1.08, 1.18)


def dash(s: Scene, t: float, d: float) -> np.ndarray:
    """قهرمان با پس‌سایه از قاب می‌گذرد؛ شهر پشتِ سرش کشیده می‌شود."""
    w, h, u = s.w, s.h, s.u; cam = Camera(s, z=1.12, x=[(0, 0.5), (d, 0.52)], r=[(0, -7), (d, -4, "lin")], shake=0.012, freq=18)
    img = fx.ink(cam.back("place", t, 1.6, 0.55, 0.3, rush=240, angle=-5, dim=0.8), fx.streaks(w, h, -5, 80, 5, t, 6.5, (0.36, 0.64)), (255, 235, 210), 0.75)
    path = [(0, -0.55), (d * 0.15, 0.40, "out"), (d * 0.85, 0.56, "lin"), (d, 1.7, "in")]; tint = tuple(0.35 + 1.25 * c / max(s.colour) for c in s.colour)
    for g in (3, 2, 1):
        img = fx.over(img, cam.figure("fly", t, key(path, t - g * 0.028) - 0.05 * g, 0.5, 0.36, rot=-5, sx=1.08 + 0.06 * g, tint=tint)[0], 0.36 / g + 0.08)
    q = cam.moving(t, 5 if t < d * 0.18 or t > d * 0.82 else 2, lambda x: cam.figure("fly", x, path, 0.5 + 0.004 * math.sin(x * 60), 0.36, rot=-5, sx=1.06, wind=22)[0])
    img = fx.over(fx.aura(img, q[..., 3] / 255, t, s.colour, 70 * u, 0.95, rise=(-1.0, -0.05)), q)
    return fx.finish(fx.ink(img, fx.streaks(w, h, -5, 14, 77, t, 9.0), (255, 255, 255), 0.6), 1.08, 1.15)


def strike(s: Scene, t: float, d: float) -> np.ndarray:
    """مشت رو به دوربین می‌آید و قاب سفید می‌شود."""
    w, h, u = s.w, s.h, s.u; cam = Camera(s, r=[(0, 4), (d, -5, "in")], shake=[(0, 0.006), (d, 0.03, "in")], freq=20)
    img = fx.ink(cam.back("place", t, [(0, 1.3), (d, 2.4, "in")], 0.5, 0.3, dim=0.35, soft=9), fx.focus_lines(w, h, w * 0.5, h * 0.47, w * 0.20, 150, step(t, 24), 1.7), (255, 225, 190), 0.85)
    q = cam.moving(t, 5, lambda x: cam.figure("strike", x, 0.5, [(0, 0.50), (d, 0.60, "in")], [(0, 0.34), (d * 0.32, 0.80, "out"), (d * 0.78, 0.90, "lin"), (d, 2.6, "in")], wind=18)[0])
    img = fx.over(fx.aura(img, q[..., 3] / 255, t, s.colour, 95 * u, 1.0), q); r = np.random.default_rng(step(t))
    for i in range(3):
        img = fx.lightning(img, (w * r.uniform(0.2, 0.8), h * r.uniform(0.35, 0.65)), (w * r.uniform(-0.1, 1.1), h * r.uniform(0.05, 0.95)), step(t) * 5 + i, s.colour, 4 * u, 2, 0.8)
    white = d * 0.15
    return fx.finish(img + 255 * max(0.0, (t - d + white) / white), 1.1, 1.18)


HIT, STOP = (0.50, 0.44), 0.30       # جای برخورد در قاب و درنگِ پیش از پرتاب (ثانیه): همان مکثی که ضربه را سنگین نشان می‌دهد


def _hit(s: Scene, t: float, d: float) -> tuple[Camera, np.ndarray]:
    """زمینه و حریفِ ضربه‌خورده در لحظهٔ t: اول می‌ایستد، بعد پرت می‌شود."""
    e = min(STOP + 0.9, d - 0.05)
    cam = Camera(s, z=[(0, 1.18), (STOP, 1.22, "lin"), (STOP + 0.35, 0.98, "out"), (d + 0.3, 0.96, "lin")], r=[(0, -5), (STOP, -4), (STOP + 0.3, 3, "out")],
                 shake=[(0, 0.035), (STOP, 0.03), (STOP + 0.08, 0.055, "out"), (max(d - 0.1, STOP + 0.2), 0.004, "out")], freq=17)
    img = cam.back("place", t, 1.45, 0.52, dim=0.72, rush=[(0, 0), (STOP, 0), (STOP + 0.06, 90, "out"), (STOP + 0.6, 0, "io")], angle=-12)
    role = "foe_hit" if s.has("foe_hit") else "foe" if s.has("foe") else ""
    if role:
        q, _ = cam.figure(role, t, [(0, 0.68), (STOP, 0.70), (e, 1.35, "out")], [(0, 0.40), (STOP, 0.395), (e, 0.24, "out")], [(0, 0.60), (e, 0.40, "out")], rot=[(0, 0), (STOP, 2), (e, 38, "out")],
                          sx=[(0, 0.90), (STOP, 0.94), (STOP + 0.1, 1.12, "out"), (STOP + 0.6, 1.0)], depth=0.8, wind=30)
        img = fx.over(fx.aura(img, q[..., 3] / 255, t, s.rival, 60 * s.u, 0.9), q)
    return cam, img


def flash(s: Scene, t: float, d: float) -> np.ndarray:
    """چند قابِ سیاه و سفید درست پیش از برخورد (impact frame)."""
    cam, img = _hit(s, 0.0, 1.75); i = int(round(t * 24)); img = fx.over(img, cam.figure("lunge", 0.0, 0.24, 0.49, 0.34, rot=-8)[0])
    return fx.impact_frame(img, s.w * HIT[0], s.h * HIT[1], 60 + i, invert=i % 2 == 1, tint=(255, 255, 255) if i < 3 else tuple(60 + 0.75 * c for c in s.rival))


def impact(s: Scene, t: float, d: float) -> np.ndarray:
    """برخورد: درنگ، موجِ ضربه، جرقه، سنگ و گردوخاک؛ حریف از قاب پرت می‌شود."""
    w, h, u, q = s.w, s.h, s.u, max(0.0, t - STOP); x, y = w * HIT[0], h * HIT[1]; cam = _hit(s, t, d)[0]
    img = cam.moving(t, 4 if STOP - 0.02 < t < 0.75 else 1, lambda k: _hit(s, k, d)[1])
    if q > 0:                                                                        # انفجارِ زمین پشتِ قهرمان
        img = fx.blast(img, q, x + w * 0.14, h * 0.90, w * 1.30, 1.7, (196, 164, 166), (108, 80, 94))
    f, _ = cam.figure("lunge", t, [(0, 0.24), (STOP, 0.27), (STOP + 0.35, 0.40, "out"), (d, 0.50)], [(0, 0.49), (STOP, 0.49), (d, 0.60, "in")], [(0, 0.34), (STOP, 0.34), (d, 0.38)], rot=[(0, -8), (STOP, -8), (d, 7)], wind=[(0, 22), (d, 40)])
    if t < STOP:
        g = np.zeros_like(img); cv2.circle(g, (int(x), int(y)), int(w * (0.20 - 0.25 * t)), tuple(160 + 0.37 * c for c in s.colour), -1, cv2.LINE_AA)
        img = fx.ink(fx.glow(img, g, 60 * u, 1.0), fx.focus_lines(w, h, x, y, w * 0.24, 120, step(t, 24), 1.8), (255, 235, 215), 0.85)
    img = fx.over(fx.aura(img, f[..., 3] / 255, t, s.colour, 60 * u, 0.9, rise=(-0.8, -0.5)), f)
    img = fx.shock(img, t, x, y, 0.40, 900 * u, 70 * u); img = fx.shock(img, t - STOP, x, y, 0.6, 1500 * u, 110 * u); img = fx.shock(img, t - STOP - 0.06, x, h * 0.86, 0.7, 1300 * u, 40 * u, 0.22)
    img = fx.sparks(img, t, x, y, 3, 70, 1500 * u, 0.5, (255, 215, 170), (0, 360), 300 * u, 4 * u); img = fx.sparks(img, q, x, y, 8, 110, 2600 * u, 0.8, (255, 225, 190), (-60, 60), 900 * u, 5 * u)
    if q > 0:
        img = fx.debris(img, q, x, h * 0.88, 21, 40, 1900 * u, 44 * u, (50, 35, 32), (235, 180, 130), (205, 335), 2300 * u)
        img = fx.dust(img, q, x, h * 1.02, 12, 20, 560 * u, 300 * u, 1.9, (176, 144, 148), (92, 66, 80), 150 * u)
    for i in range(3 if t < 0.75 else 0):
        a = i * 2.1 + step(t); img = fx.lightning(img, (x, y), (w * (0.5 + 0.75 * math.cos(a)), h * (0.44 + 0.5 * math.sin(a))), step(t) * 3 + i, s.colour, 5 * u, 3, 0.9)
    return fx.finish(fx.chroma(img, 16 * u * max(0, 1 - abs(t - STOP - 0.02) / 0.22)), 1.1, 1.15)


def after(s: Scene, t: float, d: float) -> np.ndarray:
    """آرامشِ بعد از ضربه: قهرمان از پشت، گردوخاک می‌نشیند، ذره‌های نور بالا می‌روند."""
    w, h, u = s.w, s.h, s.u; cam = Camera(s, z=[(0, 1.30), (d, 1.0, "out")], y=[(0, 0.58), (d, 0.5, "out")], shake=0.002, freq=3)
    img = fx.dust(cam.back("after" if s.has("after") else "place", t, depth=0.5), t, w * 0.5, h * 0.80, 31, 13, 540 * u, 190 * u, 3.4, (172, 146, 146), (100, 78, 90), 56 * u, loop=True, alpha=0.92 - 0.45 * t / d)
    f, (x, y) = cam.figure("back", t, 0.5, 0.665, 0.42, wind=[(0, 34), (d, 12, "out")]); p = max(0.0, 1 - t / 1.3); img = fx.over(fx.aura(img, f[..., 3] / 255, t, s.colour, 45 * u, 0.75 * p), f)
    img = fx.dust(img, t, w * 0.5, h * 0.965, 47, 12, 570 * u, 230 * u, 3.0, (146, 122, 126), (80, 62, 74), 30 * u, loop=True, alpha=0.95 - 0.40 * t / d)                  # جلوی پاها؛ وگرنه قهرمان روی ابر ایستاده
    if t < 1.0 and step(t) % 3 == 0:
        img = fx.lightning(img, (x - w * 0.12, y + h * 0.1), (x + w * 0.16, y - h * 0.12), step(t), s.colour, 2 * u, 1, 0.6 * p)
    r = np.random.default_rng(5); lay = np.zeros_like(img)
    for _ in range(46):
        a, b, v, z = r.uniform(0, 1), r.uniform(0, 1), r.uniform(0.03, 0.12), r.uniform(1, 3.2)
        cv2.circle(lay, (int((a + 0.02 * math.sin(t * 1.7 + a * 20)) * w * 8), int(((b - v * t) % 1) * h * 8)), int(z * u * 8), (160, 200, 255), -1, cv2.LINE_AA, 3)
    return fx.finish(fx.glow(img, lay, 6 * u, 0.8), 1.04, 1.08)


#: ضرب ⇐ (تابع، نقاشی‌هایی که بی آن‌ها کشیده نمی‌شود، آیا طولش کش می‌آید)
BEATS = {"stare": (stare, ("stare",), True), "face_off": (face_off, ("place", "foe"), True), "charge": (charge, ("place", "charge"), True), "dash": (dash, ("place", "fly"), False),
         "strike": (strike, ("place", "strike"), False), "flash": (flash, ("place", "lunge"), False), "impact": (impact, ("place", "lunge"), True), "after": (after, ("place", "back"), True)}


def usable(beats: list[dict], scene: Scene) -> list[tuple[str, float]]:
    """ضرب‌هایی که نقاشی‌شان هست؛ وقتِ ضربِ کنار رفته به ضرب‌های کش‌آمدنی می‌رسد. خروجی: [(نام، ثانیه)]."""
    good = [(b["name"], float(b["seconds"])) for b in beats if b.get("name") in BEATS and scene.has(*BEATS[b["name"]][1])]
    lost, room = sum(float(b["seconds"]) for b in beats) - sum(d for _n, d in good), sum(d for n, d in good if BEATS[n][2])
    return [(n, d * (1 + lost / room) if BEATS[n][2] and room else d) for n, d in good]


_SCENE: Scene | None = None


def _open(spec: dict, folder: str) -> None:
    """هر پردازهٔ کارگر صحنه را یک بار باز می‌کند."""
    global _SCENE
    cv2.setNumThreads(1)
    _SCENE = Scene(spec, folder)


def frame(job: tuple[str, float, float, float]) -> bytes:
    """یک قاب ⇐ بایت‌های BGR. `job`: (ضرب، زمانِ داخلِ ضرب، درازای ضرب، روشناییِ آخر)."""
    name, t, d, light = job
    return np.clip(BEATS[name][0](_SCENE, t, d) * light, 0, 255).astype(np.uint8).tobytes()


def jobs_of(beats: list[tuple[str, float]], fps: float) -> list[tuple[str, float, float, float]]:
    """فهرستِ همهٔ قاب‌ها. مرزِ ضرب‌ها روی خطِ زمانِ کل گرد می‌شود تا جمعِ گرد کردن‌ها طولِ فیلم را عوض نکند؛ ضربِ آخرِ «after» نرم تاریک می‌شود."""
    out, t0 = [], 0.0
    for name, d in beats:
        a, b = int(round(t0 * fps)), int(round((t0 + d) * fps)); t0 += d
        fade = name == "after" and name == beats[-1][0]
        out += [(name, i / fps, d, min(1.0, (d - i / fps) / 0.35) if fade else 1.0) for i in range(b - a)]
    return out


def render(spec: dict, folder: str, out_dir: str, ffmpeg: str, workers: int = 0) -> dict:
    """فیلمِ بی‌صدا و صدای نبرد را می‌سازد ⇐ {"frames", "seconds", "beats", "took"}."""
    import action_sound

    t0 = time.time(); scene = Scene(spec, folder); beats = usable(spec["beats"], scene)
    if not beats:
        raise ValueError("none of the beats has its drawings")
    jobs = jobs_of(beats, scene.fps); os.makedirs(out_dir, exist_ok=True)
    cmd = [ffmpeg, "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "bgr24", "-s", f"{scene.w}x{scene.h}", "-r", f"{scene.fps:g}", "-i", "-", "-c:v", "libx264", "-crf", "14", "-preset", "medium",
           "-pix_fmt", "yuv420p", "-movflags", "+faststart", os.path.join(out_dir, "action.mp4")]
    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, creationflags=NO_WINDOW); n = workers or max(1, min(4, (os.cpu_count() or 2) - 1))
    with ProcessPoolExecutor(n, initializer=_open, initargs=(spec, folder)) as pool:
        for i, raw in enumerate(pool.map(frame, jobs, chunksize=2)):
            proc.stdin.write(raw)
            if i % 10 == 0:
                print(f"NMPROGRESS {0.95 * i / len(jobs):.3f} drawing the action", flush=True)
    proc.stdin.close()
    if proc.wait() != 0:
        raise ValueError("ffmpeg could not write the video")
    action_sound.write(beats, os.path.join(out_dir, "action.wav"), stop=STOP)
    return {"frames": len(jobs), "seconds": round(len(jobs) / scene.fps, 3), "beats": [[n, round(d, 3)] for n, d in beats], "took": round(time.time() - t0, 1), "version": VERSION}


def main() -> int:
    """خطِ فرمان."""
    p = argparse.ArgumentParser(); p.add_argument("what", choices=["render"])
    for a in ("--spec", "--pics", "--out-dir", "--ffmpeg"):
        p.add_argument(a, required=True)
    p.add_argument("--workers", type=int, default=0); a = p.parse_args()
    with open(a.spec, encoding="utf-8") as f:
        spec = json.load(f)
    try:
        print("NMRESULT " + json.dumps(render(spec, a.pics, a.out_dir, a.ffmpeg, a.workers)), flush=True)
    except (ValueError, OSError, cv2.error) as e:
        print("NMERROR " + str(e)[:400], flush=True)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
