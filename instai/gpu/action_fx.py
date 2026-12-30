"""جلوه‌های اکشنِ انیمه، فقط با کد: دوربینِ لرزان و کوبنده، خطِ سرعت، هالهٔ انرژی، صاعقه، موجِ ضربه، ذره، قابِ ضربه.

چرا: مدلِ ویدیو حرکتِ تند را خراب می‌کند (دست و صورت به هم می‌ریزد)، ولی خودِ انیمه هم در نماهای تند نقاشیِ ثابت را با همین فن‌ها زنده می‌کند.
ورودیِ همهٔ تابع‌ها قابِ BGR ِ float32 (۰ تا ۲۵۵) است؛ شخصیت («سِل») تصویرِ BGRA است. همه‌چیز با `seed` تکرارپذیر است."""
from __future__ import annotations

import math
import os

import cv2
import numpy as np

FPS = 24


# ------------------------------------------------------------------ زمان‌بندی
def ease(kind: str, x: float) -> float:
    """شتاب: `in` آرام شروع و تند تمام، `out` تند شروع و آرام تمام، `snap` تقریباً یک‌باره، `back` کمی رد می‌شود و برمی‌گردد."""
    x = min(max(x, 0.0), 1.0)
    return {"lin": x, "in": x ** 3, "out": 1 - (1 - x) ** 3, "io": x * x * (3 - 2 * x), "snap": 1 - 2 ** (-10 * x) if x < 1 else 1.0,
            "rush": 2 ** (10 * (x - 1)) if x > 0 else 0.0, "back": 1 + 2.7 * (x - 1) ** 3 + 1.7 * (x - 1) ** 2, "hold": 0.0 if x < 1 else 1.0}[kind]


def key(track, t: float):
    """مقدارِ یک مسیر در زمانِ t؛ `track` عدد است یا [(زمان، مقدار، شتابِ رسیدن)…]."""
    if not isinstance(track, (list, tuple)) or not isinstance(track[0], (list, tuple)):
        return track
    if t <= track[0][0]:
        return track[0][1]
    for a, b in zip(track, track[1:]):
        if t < b[0]:
            return a[1] + (b[1] - a[1]) * ease(b[2] if len(b) > 2 else "io", (t - a[0]) / max(b[0] - a[0], 1e-6))
    return track[-1][1]


def noise1(seed: int, t: float) -> float:
    """نویزِ نرمِ یک‌بعدی بینِ −۱ و ۱ (لرزشِ دوربین)."""
    i = math.floor(t); f = t - i; f = f * f * (3 - 2 * f)
    a, b = (np.random.default_rng((seed * 7919 + int(k)) & 0xFFFFFFFF).uniform(-1, 1) for k in (i, i + 1))
    return a + (b - a) * f


# ------------------------------------------------------------------ لایه‌ها
def affine(w: int, h: int, sw: int, sh: int, x: float, y: float, scale: float, rot: float = 0.0, sx: float = 1.0, sy: float = 1.0):
    """ماتریسی که مرکزِ یک تصویرِ sw×sh را به نقطهٔ (x,y) قاب می‌برد."""
    c, s = math.cos(math.radians(rot)), math.sin(math.radians(rot))
    a, b, d, e = c * scale * sx, -s * scale * sy, s * scale * sx, c * scale * sy
    return np.float32([[a, b, x - a * sw / 2 - b * sh / 2], [d, e, y - d * sw / 2 - e * sh / 2]])


def wind_map(cel: np.ndarray, pin=(0.5, 0.45)):
    """چقدر هر نقطهٔ شخصیت با باد تکان بخورد: تنه ۰، سرِ مو و لبهٔ لباس ۱."""
    h, w = cel.shape[:2]; yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    d = np.hypot((xx / w - pin[0]) * 1.5, yy / h - pin[1]); a = cel[..., 3] > 8
    m = float(np.percentile(d[a], 99)) if a.any() else 1.0
    return np.clip((d / m - 0.45) / 0.55, 0, 1) ** 1.6


def blow(cel: np.ndarray, wm: np.ndarray, t: float, amp: float, speed: float = 2.2, wave: float = 3.0):
    """موجِ باد روی مو و لباس؛ `amp` پیکسل."""
    if amp <= 0:
        return cel
    h, w = cel.shape[:2]; yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    ph = 2 * math.pi * (speed * t)
    dx = amp * wm * (np.sin(ph - yy / h * wave * 6.28) + 0.45 * np.sin(1.9 * ph + xx / w * 9))
    dy = amp * 0.35 * wm * np.sin(1.3 * ph + xx / w * wave * 6.28)
    return cv2.remap(cel, xx - dx, yy - dy, cv2.INTER_LINEAR, borderMode=cv2.BORDER_CONSTANT, borderValue=(0, 0, 0, 0))


def premul(img: np.ndarray) -> np.ndarray:
    """BGRA معمولی ⇐ رنگِ ضرب‌شده در شفافیت (لبه‌ها هالهٔ روشن نگیرند)."""
    f = img.astype(np.float32); f[..., :3] *= f[..., 3:] / 255.0
    return f


def over(dst: np.ndarray, src: np.ndarray, alpha: float = 1.0) -> np.ndarray:
    """گذاشتنِ لایهٔ premultiplied روی قاب."""
    a = src[..., 3:] * (alpha / 255.0)
    dst *= 1 - a
    dst += src[..., :3] * alpha
    return dst


def smear(img: np.ndarray, length: float, angle: float) -> np.ndarray:
    """کشیدگیِ حرکت در یک جهت (برای پس‌زمینهٔ در حالِ فرار)."""
    n = int(max(1, length))
    if n < 3:
        return img
    k = np.zeros((n, n), np.float32); c = (n - 1) / 2
    dx, dy = math.cos(math.radians(angle)) * c, math.sin(math.radians(angle)) * c
    cv2.line(k, (int(round(c - dx)), int(round(c - dy))), (int(round(c + dx)), int(round(c + dy))), 1.0, 1)
    return cv2.filter2D(img, -1, k / k.sum(), borderType=cv2.BORDER_REFLECT)


# ------------------------------------------------------------------ خطِ سرعت
def focus_lines(w: int, h: int, cx: float, cy: float, inner: float, n: int, seed: int, thick: float = 1.0) -> np.ndarray:
    """خط‌های شعاعیِ مانگا (ماسکِ ۰..۱): از لبه به طرفِ مرکز نازک می‌شوند و به دایرهٔ `inner` نمی‌رسند."""
    r = np.random.default_rng(seed); m = np.zeros((h, w), np.uint8); R = math.hypot(w, h); sh = 4
    for a in np.sort(r.uniform(0, 2 * math.pi, n)):
        wd = r.uniform(0.0015, 0.011) * thick; ri = inner * r.uniform(0.85, 1.75)
        p = [(cx + math.cos(a) * ri, cy + math.sin(a) * ri), (cx + math.cos(a - wd) * R, cy + math.sin(a - wd) * R), (cx + math.cos(a + wd) * R, cy + math.sin(a + wd) * R)]
        cv2.fillConvexPoly(m, np.int32(np.round(np.array(p) * (1 << sh))), 255, cv2.LINE_AA, sh)
    return m.astype(np.float32) / 255


def streaks(w: int, h: int, angle: float, n: int, seed: int, t: float, speed: float = 5.0, clear=None) -> np.ndarray:
    """خط‌های موازیِ دویدن؛ با t در جهتِ `angle` می‌دوند. `clear`=(y0,y1) نوارِ خلوت برای شخصیت (کسری)."""
    r = np.random.default_rng(seed); m = np.zeros((h, w), np.uint8); D = math.hypot(w, h); ux, uy = math.cos(math.radians(angle)), math.sin(math.radians(angle)); sh = 4
    for _ in range(n):
        off = r.uniform(-0.5, 0.5); q = off + 0.5
        if clear and clear[0] < q < clear[1] and r.random() < 0.8:
            continue
        ln = r.uniform(0.25, 0.9) * D; pos = ((r.random() + t * speed * r.uniform(0.7, 1.3)) % 1.6 - 0.8) * D; th = r.uniform(0.6, 4.5) * h / 1280
        cx, cy = w / 2 - uy * off * D + ux * pos, h / 2 + ux * off * D + uy * pos
        p = [(cx - ux * ln / 2, cy - uy * ln / 2), (cx - uy * th, cy + ux * th), (cx + ux * ln / 2, cy + uy * ln / 2), (cx + uy * th, cy - ux * th)]
        cv2.fillConvexPoly(m, np.int32(np.round(np.array(p) * (1 << sh))), 255, cv2.LINE_AA, sh)
    return m.astype(np.float32) / 255


def ink(img: np.ndarray, mask: np.ndarray, colour=(255, 255, 255), alpha: float = 1.0) -> np.ndarray:
    """رنگ زدنِ یک ماسک روی قاب."""
    a = (mask * alpha)[..., None]
    return img * (1 - a) + np.float32(colour) * a


def glow(img: np.ndarray, light: np.ndarray, size: float, gain: float = 1.0) -> np.ndarray:
    """نورِ پخش‌شده: لایهٔ روشن به‌علاوهٔ دو محویِ آن جمع می‌شود."""
    h, w = img.shape[:2]; small = cv2.resize(light, (w // 4, h // 4), interpolation=cv2.INTER_AREA)
    b = cv2.GaussianBlur(small, (0, 0), max(size / 4, 0.6)) + 0.6 * cv2.GaussianBlur(small, (0, 0), max(size / 1.4, 1))
    return img + light * gain + cv2.resize(b, (w, h), interpolation=cv2.INTER_LINEAR) * gain * 0.8


# ------------------------------------------------------------------ انرژی
_NOISE = None


def _noise(seed=3):
    """بافتِ نویزِ چند‌لایهٔ بی‌درز (۵۱۲×۵۱۲)."""
    global _NOISE
    if _NOISE is None:
        r = np.random.default_rng(seed); out = np.zeros((512, 512), np.float32)
        for k, g in ((8, 1.0), (16, 0.55), (32, 0.3), (64, 0.16)):
            c = r.random((k, k)).astype(np.float32); c = np.tile(c, (3, 3)); c = cv2.resize(c, (1536, 1536), interpolation=cv2.INTER_CUBIC)[512:1024, 512:1024]; out += c * g
        out -= out.min(); _NOISE = out / out.max()
    return _NOISE


def aura(img: np.ndarray, mask: np.ndarray, t: float, colour, reach: float, power: float = 1.0, rise=(0.0, -1.0), core=(255, 255, 255)) -> np.ndarray:
    """هالهٔ شعله‌ایِ دورِ شخصیت، با سایه‌زنیِ تختِ انیمه (سه پله: لبهٔ تیره، رنگ، هستهٔ روشن). `reach` پیکسل، `rise` جهتِ شعله."""
    if power <= 0.01:
        return img
    h, w = mask.shape; s = 2; m = cv2.resize(mask, (w // s, h // s), interpolation=cv2.INTER_AREA); hh, ww = m.shape
    near = cv2.GaussianBlur(cv2.dilate(m, np.ones((3, 3), np.uint8), iterations=max(1, int(reach / s / 6))), (0, 0), reach / s / 2.6)
    up = np.zeros_like(near); wt = 0
    for i in range(7):  # شعله در جهتِ `rise` کشیده می‌شود
        k = i / 6 * reach * 1.7 / s; g = 1 - i / 8
        up += g * cv2.warpAffine(near, np.float32([[1, 0, rise[0] * k], [0, 1, rise[1] * k]]), (ww, hh)); wt += g
    f = up / wt; n = _noise(); yy, xx = np.mgrid[0:hh, 0:ww]
    def tex(k, v):
        """نقشِ هاله در یک لحظه."""
        return n[((yy * k - rise[1] * t * v * 512) % 512).astype(int), ((xx * k - rise[0] * t * v * 512 + 40 * np.sin(yy * 0.02 + t * 5)) % 512).astype(int)]
    v = f * power * (0.22 + 1.25 * tex(1.1, 0.9)) + (tex(2.3, 1.5) - 0.5) * 0.34 * np.clip(f * 4, 0, 1)
    e = 0.018
    a1, a2, a3 = (np.clip((v - c) / e + 0.5, 0, 1) for c in (0.18, 0.34, 0.66))
    col, cor = np.float32(colour), np.float32(core)
    lay = np.dstack([a1 * 0.62] * 3) * col * 0.75
    lay = lay * (1 - a2[..., None]) + a2[..., None] * col
    lay = lay * (1 - a3[..., None]) + a3[..., None] * cor
    alpha = np.maximum(a1 * 0.62, a2 * 0.92)
    lay, alpha = (cv2.resize(x, (w, h), interpolation=cv2.INTER_LINEAR) for x in (lay, alpha))
    img = img * (1 - alpha[..., None]) + lay
    halo = cv2.resize(cv2.GaussianBlur(f, (0, 0), reach / s / 1.5), (w, h))[..., None] * col * 0.55 * power
    return img + halo


def bolt(p0, p1, seed: int, rough: float = 0.22, depth: int = 6):
    """نقطه‌های یک صاعقه (جابه‌جاییِ نقطهٔ وسط)."""
    r = np.random.default_rng(seed); pts = [np.float32(p0), np.float32(p1)]
    d = float(np.linalg.norm(pts[1] - pts[0])) * rough
    for _ in range(depth):
        out = [pts[0]]
        for a, b in zip(pts, pts[1:]):
            v = b - a; n = np.float32([-v[1], v[0]]) / (np.linalg.norm(v) + 1e-6); out += [(a + b) / 2 + n * r.uniform(-d, d), b]
        pts = out; d *= 0.52
    return np.array(pts)


def lightning(img: np.ndarray, p0, p1, seed: int, colour, width: float = 5, branches: int = 3, gain: float = 1.0) -> np.ndarray:
    """صاعقه با هستهٔ سفید، هالهٔ رنگی و چند شاخه."""
    h, w = img.shape[:2]; lay = np.zeros((h, w, 3), np.float32); core = np.zeros((h, w), np.uint8); r = np.random.default_rng(seed + 1)
    pts = bolt(p0, p1, seed); lines = [(pts, width)]; L = float(np.linalg.norm(np.float32(p1) - np.float32(p0)))
    for b in range(branches):
        i = int(r.integers(len(pts) // 6, len(pts) * 5 // 6)); a = math.atan2(*(np.float32(p1) - np.float32(p0))[::-1]) + r.uniform(-1.1, 1.1); q = pts[i] + np.float32([math.cos(a), math.sin(a)]) * L * r.uniform(0.15, 0.38)
        lines.append((bolt(pts[i], q, seed + 10 + b), width * 0.45))
    for p, wd in lines:
        q = np.int32(np.round(p * 8)).reshape(-1, 1, 2)
        cv2.polylines(lay, [q], False, tuple(float(c) for c in colour), int(max(2, wd * 2.4)), cv2.LINE_AA, 3); cv2.polylines(core, [q], False, 255, int(max(1, wd)), cv2.LINE_AA, 3)
    img = glow(img, lay, width * 6, gain * 0.9)
    return ink(img, core.astype(np.float32) / 255, (255, 255, 255), min(1.0, gain))


# ------------------------------------------------------------------ ذره‌ها
def sparks(img: np.ndarray, t: float, x: float, y: float, seed: int, n: int = 60, speed: float = 1500, life: float = 0.7, colour=(255, 220, 160), spread=(0, 360), g: float = 900, size: float = 4) -> np.ndarray:
    """جرقه‌های پرتاب‌شده از یک نقطه (t ثانیه بعد از انفجار)، به شکلِ خطِ حرکت."""
    if t < 0 or t > life * 1.3:
        return img
    r = np.random.default_rng(seed); lay = np.zeros_like(img)
    for _ in range(n):
        a = math.radians(r.uniform(*spread)); v = speed * r.uniform(0.25, 1.0); L = life * r.uniform(0.5, 1.3); s = size * r.uniform(0.5, 1.4)
        if t > L:
            continue
        def pos(q):
            k = (1 - math.exp(-3.2 * q)) / 3.2
            return x + math.cos(a) * v * k, y + math.sin(a) * v * k + g * q * q / 2
        f = 1 - t / L; p, q = pos(t), pos(max(0, t - 0.035))
        cv2.line(lay, tuple(int(c * 8) for c in q), tuple(int(c * 8) for c in p), tuple(float(c) for c in colour), int(max(1, round(s * f))), cv2.LINE_AA, 3)
    return glow(img, lay, 9, 1.0)


def debris(img: np.ndarray, t: float, x: float, y: float, seed: int, n: int = 26, speed: float = 1300, size: float = 26, colour=(46, 34, 30), rim=(190, 150, 120), spread=(200, 340), g: float = 2100, spin: float = 9) -> np.ndarray:
    """تکه‌سنگ‌های چرخان با لبهٔ روشن."""
    if t < 0:
        return img
    r = np.random.default_rng(seed); out = np.clip(img, 0, 255).astype(np.float32).copy()
    for _ in range(n):
        a = math.radians(r.uniform(*spread)); v = speed * r.uniform(0.3, 1.0); s = size * r.uniform(0.25, 1.0); k = r.integers(4, 7); w = r.uniform(-spin, spin); ang = np.sort(r.uniform(0, 6.28, k)); rad = r.uniform(0.6, 1.0, k)
        px, py = x + math.cos(a) * v * t, y + math.sin(a) * v * t + g * t * t / 2
        if py > img.shape[0] + 80 or s < 2:
            continue
        pts = np.stack([px + np.cos(ang + w * t) * rad * s, py + np.sin(ang + w * t) * rad * s], 1)
        cv2.fillPoly(out, [np.int32(pts * 8)], tuple(float(c) for c in colour), cv2.LINE_AA, 3); cv2.polylines(out, [np.int32(pts[: max(2, k // 2)] * 8)], False, tuple(float(c) for c in rim), max(1, int(s / 11)), cv2.LINE_AA, 3)
    return out


ART = os.path.join(os.path.dirname(os.path.abspath(__file__)), "action_art")      # توده‌های دودِ نقاشی‌شده (خاکستری با شفافیت)؛ رنگ را صحنه می‌دهد
_PUFFS: dict[str, tuple] = {}


def puff(name: str) -> tuple[np.ndarray, np.ndarray]:
    """یک تودهٔ دود ⇐ (روشنی و شفافیت، هر دو ۰..۱؛ نقشهٔ نویزِ «از کجا سوراخ شود»). یک بار خوانده می‌شود."""
    if name not in _PUFFS:
        a = cv2.imdecode(np.fromfile(os.path.join(ART, name + ".webp"), np.uint8), cv2.IMREAD_UNCHANGED).astype(np.float32) / 255
        n = _noise(5); n = cv2.resize(n, (a.shape[1], a.shape[0]), interpolation=cv2.INTER_LINEAR); n = (n - n.min()) / (np.ptp(n) + 1e-6)
        _PUFFS[name] = (np.dstack([a[..., 0], a[..., 3]]), n)
    return _PUFFS[name]


def _lay_puff(img: np.ndarray, name: str, x: float, y: float, size: float, rot: float, flip: bool, gone: float, light, dark, alpha: float) -> None:
    """یک توده را سرِ جایش می‌گذارد (همان قاب عوض می‌شود). `gone` ۰..۱: چه‌قدرش سوراخ‌سوراخ و محو شده."""
    p, n = puff(name); ph, pw = p.shape[:2]; k = size / max(ph, pw); R = int(math.hypot(ph, pw) * k / 2) + 3; h, w = img.shape[:2]
    x0, y0, x1, y1 = max(0, int(x) - R), max(0, int(y) - R), min(w, int(x) + R), min(h, int(y) + R)
    if x1 - x0 < 2 or y1 - y0 < 2:
        return
    m = affine(x1 - x0, y1 - y0, pw, ph, x - x0, y - y0, k, rot, -1.0 if flip else 1.0, 1.0); fl = cv2.INTER_AREA if k < 0.6 else cv2.INTER_LINEAR
    q = cv2.warpAffine(p, m, (x1 - x0, y1 - y0), flags=fl, borderMode=cv2.BORDER_CONSTANT, borderValue=(0, 0)); a = q[..., 1]
    if gone > 0:
        a = a * np.clip((cv2.warpAffine(n, m, (x1 - x0, y1 - y0), flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_REFLECT) - gone * 1.15 + 0.12) * 9, 0, 1)
    tone = np.clip(q[..., 0] / np.maximum(q[..., 1], 1e-3), 0, 1)[..., None]; lo, hi = np.float32(dark), np.float32(light)
    c = np.where(tone < 0.35, lo * (0.40 + 1.7 * tone), lo + (hi - lo) * (tone - 0.35) / 0.65); a = (a * alpha)[..., None]; img[y0:y1, x0:x1] = img[y0:y1, x0:x1] * (1 - a) + c * a


def dust(img: np.ndarray, t: float, x: float, y: float, seed: int, n: int = 22, spread: float = 420, size: float = 120, life: float = 1.4, light=(205, 190, 185), dark=(140, 120, 118), rise: float = 120,
         loop: bool = False, alpha: float = 0.96) -> np.ndarray:
    """گردوخاک یا دودِ نقاشی‌شده: توده‌ها از زمین بیرون می‌زنند، باز و بلند می‌شوند، می‌چرخند و آخرش سوراخ‌سوراخ محو می‌شوند (مثلِ جلوهٔ دستیِ انیمه، ۱۲ نقاشی در ثانیه).

    `spread` و `rise` پهنا و بلندیِ پخش، `size` اندازهٔ یک توده (پیکسل)، `loop` دودِ پیوسته به‌جای یک بار."""
    if t < 0 or (t > life and not loop):
        return img
    t = math.floor(t * 12 + 1e-6) / 12; r = np.random.default_rng(seed); out = np.clip(img, 0, 420).astype(np.float32).copy(); todo = []
    for i in range(n):
        d, up, z, late, turn, spin, flip, kind = r.uniform(-1, 1), r.uniform(0, 1), r.uniform(0.75, 1.45), r.uniform(0, 1), r.uniform(-26, 26), r.uniform(-22, 22), r.uniform() < 0.5, r.uniform()
        q = (t / life + late) % 1.0 if loop else (t / life - late * 0.16) / (1 - late * 0.16)
        if q <= 0 or q >= 1:
            continue
        e = ease("out", q); s = size * z * (0.45 + 0.85 * e); py = y - rise * up * (0.15 + e) * (1.15 - abs(d)) - s * 0.18
        name = "smoke-wisp" if q > 0.72 and kind < 0.45 else ("smoke-round", "smoke-tall", "smoke-round2", "smoke-round")[int(kind * 3.999)]
        todo.append((py + s * 0.3, name, x + d * spread * (0.22 + 0.9 * e), py, s, turn + spin * q, flip, max(0.0, (q - 0.42) / 0.58), min(1.0, q / 0.10) if loop else 1.0))
    for _z, name, px, py, s, a, flip, gone, seen in sorted(todo, key=lambda v: v[0]):                                                    # دورترها اول
        _lay_puff(out, name, px, py, s, a, flip, gone, light, dark, alpha * seen)
    return out


def blast(img: np.ndarray, t: float, x: float, y: float, size: float, life: float = 1.5, light=(205, 190, 185), dark=(140, 120, 118), name: str = "smoke-burst") -> np.ndarray:
    """انفجارِ گردوخاک: یک نقاشیِ بزرگ که در چند قاب از زمین بیرون می‌زند، کند باز می‌شود و سوراخ‌سوراخ می‌رود. `y` پای انفجار، `size` پهنای آخرش."""
    if t < 0 or t > life:
        return img
    t = math.floor(t * 12 + 1e-6) / 12; q = t / life; s = size * (0.42 + 0.50 * ease("out", min(1.0, t / 0.22)) + 0.16 * q); out = np.clip(img, 0, 420).astype(np.float32).copy()
    _lay_puff(out, name, x, y - s * 0.30, s, 3.0 * q, False, max(0.0, (q - 0.38) / 0.62), light, dark, 0.98)
    return out


# ------------------------------------------------------------------ ضربه
def shock(img: np.ndarray, t: float, x: float, y: float, life: float = 0.45, radius: float = 1100, push: float = 60, squash: float = 1.0) -> np.ndarray:
    """موجِ ضربه: حلقه‌ای که تصویر را هل می‌دهد و لبهٔ سفید دارد. `squash`<۱ حلقهٔ خوابیده روی زمین."""
    if t < 0 or t > life:
        return img
    h, w = img.shape[:2]; q = ease("out", t / life); R = radius * q; yy, xx = np.mgrid[0:h, 0:w].astype(np.float32); dx, dy = xx - x, (yy - y) / squash
    d = np.hypot(dx, dy) + 1e-3; band = np.exp(-((d - R) / (radius * 0.09)) ** 2) * (1 - t / life); k = push * band / d
    out = cv2.remap(img.astype(np.float32), xx - dx * k, yy - dy * squash * k, cv2.INTER_LINEAR, borderMode=cv2.BORDER_REFLECT)
    ring = np.clip(1 - np.abs(d - R) / (radius * 0.012 + 3), 0, 1) * (1 - t / life)
    return ink(out, ring, (255, 255, 255), 0.95)


def impact_frame(img: np.ndarray, x: float, y: float, seed: int, invert: bool = False, tint=None) -> np.ndarray:
    """«قابِ ضربه»: یک یا دو قابِ سیاه و سفیدِ جوهری که در انیمه درست لحظهٔ برخورد می‌آید."""
    h, w = img.shape[:2]; g = cv2.cvtColor(np.clip(img, 0, 255).astype(np.uint8), cv2.COLOR_BGR2GRAY); g = cv2.bilateralFilter(g, 7, 40, 7); th = float(np.percentile(g, 58))
    m = np.clip((g.astype(np.float32) - th) / 14 + 0.5, 0, 1); lines = focus_lines(w, h, x, y, min(w, h) * 0.30, 130, seed, 2.4); m = np.maximum(m, 0) * (1 - lines) if not invert else np.maximum(m, lines)
    m = 1 - m if invert else m
    lo, hi = np.float32((10, 6, 8)), np.float32(tint or (255, 255, 255))
    return lo + (hi - lo) * m[..., None]


def chroma(img: np.ndarray, d: float) -> np.ndarray:
    """جدا شدنِ رنگ‌ها در لحظهٔ ضربه."""
    if abs(d) < 0.5:
        return img
    h, w = img.shape[:2]; out = img.copy(); k = 1 + d / w * 2
    for ch, z in ((0, 1 / k), (2, k)):
        out[..., ch] = cv2.warpAffine(img[..., ch], np.float32([[z, 0, w / 2 * (1 - z)], [0, z, h / 2 * (1 - z)]]), (w, h), borderMode=cv2.BORDER_REFLECT)
    return out


def finish(img: np.ndarray, contrast: float = 1.06, sat: float = 1.12, vignette: float = 0.28, bloom: float = 0.22, tint=(1.0, 1.0, 1.0)) -> np.ndarray:
    """رنگ‌آمیزیِ پایانی: درخششِ روشنی‌ها، کنتراست، اشباع، تیرگیِ گوشه‌ها."""
    h, w = img.shape[:2]; img = np.clip(img, 0, 420)
    s = cv2.resize(np.clip(img - 175, 0, 255), (w // 4, h // 4), interpolation=cv2.INTER_AREA); img = img + cv2.resize(cv2.GaussianBlur(s, (0, 0), 9), (w, h)) * bloom * 2.4
    img = (img - 118) * contrast + 118; g = img @ np.float32((0.114, 0.587, 0.299)); img = g[..., None] + (img - g[..., None]) * sat
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32); v = 1 - vignette * np.clip(np.hypot((xx / w - 0.5) * 1.15, yy / h - 0.5) * 1.35, 0, 1) ** 2.6
    return np.clip(img * v[..., None] * np.float32(tint), 0, 255)
