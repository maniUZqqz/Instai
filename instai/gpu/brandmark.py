"""پاک کردنِ نشانِ برندی که مدلِ ویدیو از خودش روی لباس کشیده است.

مدل‌ها آن‌قدر لباسِ ورزشی دیده‌اند که روی شلوارِ ساده هم «تیکِ معروف» می‌کشند، حتی وقتی متن می‌گوید «ساده» (سنجیده ۱۴۰۵/۱۰/۰۹: همان کلیپ با متنِ قدیم و
متنِ تازه، نشان در هر دو). تبلیغِ مشتری با نشانِ شرکتِ دیگر قابلِ انتشار نیست، پس خودِ قاب‌ها گشته می‌شوند:
  ۱) لکه‌های کوچکِ خیلی روشن‌تر یا تیره‌تر از پارچهٔ دورشان، فقط داخلِ کادرِ آدم‌ها (``look``)
  ۲) لکه باید تنها وسطِ پارچهٔ یک‌دست باشد (``_alone``) و شکلش شکلِ نشان، چرخیده یا آینه‌ای (``likeness``)؛ صورت گشته نمی‌شود: ابرو هم همین شکل است
  ۳) باید در چند قاب دیده شود و آرام جابه‌جا شود؛ یک قابِ تنها اتفاق است (``plan``)
  ۴) لکه از رنگِ پارچهٔ دورش پر می‌شود، در همان سه لایهٔ رنگِ فیلم؛ بقیهٔ تصویر و صدا دست نمی‌خورد (``clean_file``)
اگر عکسِ کالای خودِ مشتری همین نشان را داشته باشد (``has_mark``) هیچ نشانی پاک نمی‌شود: مالِ همان کالاست.
ورودی/خروجی: قاب‌ها یا فایلِ کلیپ؛ فقط cv2 و numpy روی پردازنده. که صدا می‌زند: ``vguard_engine.py`` (نگهبانِ همهٔ فریم‌ها).
فایلِ مشترک، بایت‌به‌بایت: InstAI ``instai/gpu/brandmark.py`` = NMarketing ``processing/brandmark.py``.

Finds the famous tick a video model invents on somebody's clothes, and paints it over from the cloth around it. No wording prevents it reliably, so the
frames themselves are searched: small high-contrast spots inside the people's boxes, compared with the outline of the mark, kept only when they live for
several frames. Everything else of the film, colours and sound included, stays as it was."""
from __future__ import annotations

import math
import os
import re
import subprocess

import cv2
import numpy as np

W, H = 64, 40                 # اندازهٔ یکسانِ همهٔ شکل‌ها برای مقایسه
#: ریزتر از این کسر از پهنای قاب، نشان نیست. نشانِ واقعی ۶ درصد بود؛ خط‌های ریزِ نقاشی (مو، چین) که اشتباهی شبیهش بودند در ۴۹ کلیپ همه زیرِ ۲٫۲ درصد بودند
FINE = 0.03
SHAPE = 0.66                  # کمترین هم‌پوشانیِ لکه با شکلِ نشان در یک کلیپ (که در چند قاب دیده می‌شود)
PEAK = 0.72                   # و دست‌کم در یک قاب باید این‌قدر شبیه باشد
CALM = 34                     # پارچهٔ دورِ نشان یک‌دست است: بیشترین فاصلهٔ روشن و تاریکِ حلقهٔ دورش؛ تکه‌ای از لبهٔ یک چیز این‌طور نیست
OWN = 0.62                    # همین شباهت در عکسِ کالای مشتری بس است تا هیچ نشانی پاک نشود
LIFE = 8                      # کمترین شمارِ قاب‌هایی که نشان باید در آن‌ها دیده شود
LOST = 4                      # نشانِ نیمه‌پیدا (لبهٔ کادر، زیرِ چین) پیش و پس از دیده شدنش دنبال می‌شود تا این تعداد قاب دیگر پیدایش نشود
NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)


def _outline() -> np.ndarray:
    """خطِ دورِ تیکِ معروف، در واحدهای خودش. خروجی: نقطه‌ها (n×2)."""
    def curve(a, b, c, d, n=14):
        """یک خمِ بزیه را نقطه‌نقطه می‌کند."""
        t = np.linspace(0, 1, n)[:, None]
        return (1 - t) ** 3 * a + 3 * (1 - t) ** 2 * t * b + 3 * (1 - t) * t ** 2 * c + t ** 3 * d

    p = np.array
    pts = [p([[21, 8.719], [7.836, 14.303]], float), curve(p([7.836, 14.303]), p([6.74, 14.768]), p([5.818, 15]), p([5.075, 15])),
           curve(p([5.075, 15]), p([4.239, 15]), p([3.63, 14.705]), p([3.256, 14.116])), curve(p([3.256, 14.116]), p([2.771, 13.356]), p([2.983, 12.134]), p([3.815, 10.844])),
           curve(p([3.815, 10.844]), p([4.309, 10.09]), p([4.937, 9.398]), p([5.549, 8.736])), curve(p([5.549, 8.736]), p([5.405, 8.97]), p([4.134, 11.085]), p([5.524, 12.081])),
           curve(p([5.524, 12.081]), p([5.799, 12.281]), p([6.19, 12.379]), p([6.671, 12.379])), curve(p([6.671, 12.379]), p([7.057, 12.379]), p([7.5, 12.316]), p([7.987, 12.189]))]
    return np.vstack(pts)


def outline(spot: tuple) -> np.ndarray:
    """شکلِ ریزترِ یک لکه: چهار برابر بزرگ و بریده روی نیمهٔ روشنیِ خودش، تا لبهٔ نرم و دُمِ باریک شکل را عوض نکند. خروجی: ماسکِ بریده."""
    diff = cv2.copyMakeBorder(spot[7], 2, 2, 2, 2, cv2.BORDER_CONSTANT, value=0)
    big = cv2.resize(diff, None, fx=4, fy=4, interpolation=cv2.INTER_CUBIC) > 0.42 * np.percentile(spot[7][spot[5]], 85)
    ys, xs = np.nonzero(big)
    return big[ys.min():ys.max() + 1, xs.min():xs.max() + 1] if len(ys) else big[:1, :1]


def _templates() -> list:
    """شکلِ نشان، چرخیده و آینه‌ای، در دو اندازه‌ای که روی لباس دیده می‌شود و با همان نرمیِ تصویر (``outline`` رویشان می‌رود تا دُمِ باریک در هر دو یکسان
    گم شود). خروجی: [(ماسکِ W×H، نسبتِ پهنا به بلندی)]."""
    out, base = [], _outline()
    base = base - base.mean(0)
    for wide in (20, 40):
        for mirror in (1, -1):
            for deg in range(-50, 51, 5):
                a = math.radians(deg)
                pts = (base * [mirror, 1] * wide / 18.0) @ np.array([[math.cos(a), math.sin(a)], [-math.sin(a), math.cos(a)]])
                pts = pts - pts.min(0) + 4
                im = np.zeros((int(pts[:, 1].max()) + 6, int(pts[:, 0].max()) + 6), np.uint8)
                cv2.fillPoly(im, [np.round(pts * 8).astype(np.int32)], 180, cv2.LINE_AA, 3)
                im = cv2.GaussianBlur(im, (3, 3), 0)
                own = im > 42
                shape = outline((0, 0, 0, 0, 0, own, 1, im, True))
                out.append((cv2.resize(shape.astype(np.uint8) * 255, (W, H), interpolation=cv2.INTER_AREA) > 110, shape.shape[1] / shape.shape[0]))
    return out


TEMPLATES = _templates()


def spots(frame: np.ndarray) -> list:
    """لکه‌های کوچکِ خیلی روشن‌تر یا تیره‌تر از دورشان. ورودی: قابِ BGR؛ خروجی: [(x, y, w, h, area, ماسکِ بریده, قطبیت, تفاوتِ روشنایی در همان کادر، تنها وسطِ پارچه؟)]."""
    return _spots(frame, (0, 0, frame.shape[1], frame.shape[0]))


def _spots(frame: np.ndarray, box: tuple) -> list:
    """همان، فقط داخلِ یک کادر (x0, y0, x1, y1)؛ اندازه‌ها نسبت به کلِ قاب‌اند."""
    h, w = frame.shape[:2]
    x0, y0, x1, y1 = box
    light = cv2.cvtColor(frame[y0:y1, x0:x1], cv2.COLOR_BGR2LAB)[..., 0]
    around = cv2.medianBlur(light, max(15, int(min(h, w) / 11) | 1))
    out = []
    for sign, diff in ((1, cv2.subtract(light, around)), (-1, cv2.subtract(around, light))):
        n, lab, st, _c = cv2.connectedComponentsWithStats((diff > 42).astype(np.uint8), connectivity=8)
        for i in range(1, n):
            x, y, bw, bh, area = (int(v) for v in st[i])
            if not (0.00001 * h * w <= area <= 0.006 * h * w) or bw > w * 0.22 or bh > h * 0.12:
                continue
            own = lab[y:y + bh, x:x + bw] == i
            out.append((x + x0, y + y0, bw, bh, area, own, sign, np.where(cv2.dilate(own.astype(np.uint8), np.ones((3, 3), np.uint8)) > 0, diff[y:y + bh, x:x + bw], 0),
                        bw >= max(9, FINE * w) and bh >= 5 and _alone(light, own, x, y, frame[y0:y1, x0:x1])))
    return out


def _skin(pixels: np.ndarray) -> bool:
    """آیا این نقطه‌ها پوستِ آدم‌اند؟ ورودی: نقطه‌های BGR (n×3). چرا: ابروی یک چهرهٔ نقاشی‌شده درست شکلِ نشان است و روی پوستِ یک‌دست می‌نشیند (۱۴۰۵/۱۰/۰۹)."""
    b, g, r = (float(v) for v in np.median(pixels, axis=0))
    y = 0.299 * r + 0.587 * g + 0.114 * b
    red, blue = 128 + 0.713 * (r - y), 128 + 0.564 * (b - y)
    return y > 40 and 133 <= red <= 182 and blue <= 125 and red - blue >= 14


def _alone(light: np.ndarray, own: np.ndarray, x: int, y: int, picture: np.ndarray) -> bool:
    """آیا دورِ لکه همه‌جا یک‌دست است و پوست نیست؟ ورودی: روشناییِ تصویر، ماسکِ لکه و گوشه‌اش، خودِ تصویر (BGR)؛ خروجی: بله/نه (بیرون از تصویر حساب نمی‌شود)."""
    r = 8
    around = np.full((own.shape[0] + 2 * r, own.shape[1] + 2 * r), -1, np.int16)
    y0, x0, y1, x1 = max(0, y - r), max(0, x - r), min(light.shape[0], y + own.shape[0] + r), min(light.shape[1], x + own.shape[1] + r)
    around[y0 - y + r:y1 - y + r, x0 - x + r:x1 - x + r] = light[y0:y1, x0:x1]
    spot = cv2.copyMakeBorder(own.astype(np.uint8), r, r, r, r, cv2.BORDER_CONSTANT, value=0)
    where = (cv2.dilate(spot, np.ones((2 * r - 1, 2 * r - 1), np.uint8)) > cv2.dilate(spot, np.ones((7, 7), np.uint8))) & (around >= 0)
    ring = around[where]
    if ring.size < 30 or float(np.percentile(ring, 92) - np.percentile(ring, 8)) > CALM:
        return False
    ys, xs = np.nonzero(where)
    return not _skin(picture[ys + y - r, xs + x - r])


def likeness(spot: tuple) -> float:
    """هم‌پوشانیِ یک لکه با شبیه‌ترین حالتِ نشان. ورودی: لکه‌ای از ``spots``؛ خروجی: ۰ تا ۱ (ریزتر از ``FINE`` ِ پهنای قاب، یا نه وسطِ پارچهٔ یک‌دست ⇒ ۰)."""
    if not spot[8]:
        return 0.0
    mask, best = outline(spot), 0.0
    bh, bw = mask.shape
    ratio = bw / bh
    if not 0.8 <= ratio <= 4.5 or mask.mean() > 0.62:              # تیک هرگز کادرش را پر نمی‌کند
        return 0.0
    m = cv2.resize(mask.astype(np.uint8) * 255, (W, H), interpolation=cv2.INTER_AREA) > 110
    for t, r in TEMPLATES:
        if abs(math.log(ratio / r)) < 0.42:
            best = max(best, float((m & t).sum()) / max(1, int((m | t).sum())))
    return best


def look(frame: np.ndarray, boxes: list, faces: list = ()) -> list:
    """یک قاب را می‌گردد. ورودی: قابِ BGR، کادرِ آدم‌ها [(x0, y0, x1, y1)] و کادرِ صورت‌ها (گشته نمی‌شوند)؛ خروجی: [(لکه، شباهت به نشان)]؛ بی‌آدم ⇒ خالی."""
    if not boxes:
        return []
    h, w = frame.shape[:2]
    x0, y0, x1, y1 = (f(b[i] for b in boxes) for i, f in enumerate((min, min, max, max)))
    px, py = (x1 - x0) * 0.08, (y1 - y0) * 0.08
    box = (max(0, int(x0 - px)), max(0, int(y0 - py)), min(w, int(x1 + px)), min(h, int(y1 + py)))
    if box[2] - box[0] < 24 or box[3] - box[1] < 24:
        return []
    out = []
    for s in _spots(frame, box):
        cx, cy = s[0] + s[2] / 2, s[1] + s[3] / 2
        if not any(a <= cx <= c and b <= cy <= d for a, b, c, d in faces):
            out.append((s, likeness(s)))
    return out


def _tracks(rows: list, size: tuple) -> list:
    """نشان‌های قاب‌های پشتِ سرِ هم را به هم وصل می‌کند. ورودی: خروجیِ ``look`` ِ هر قاب، (h, w)؛ خروجی: فهرستِ {شمارهٔ قاب: لکه}."""
    reach, live, done, best = 0.06 * max(size), [], [], {}
    for i, row in enumerate(rows):
        for s, v in row:
            if v < SHAPE:
                continue
            cx, cy, near = s[0] + s[2] / 2, s[1] + s[3] / 2, None
            for t in live:
                last = max(t)
                q = t[last]
                d = math.hypot(cx - q[0] - q[2] / 2, cy - q[1] - q[3] / 2)
                if last < i and d <= reach * (i - last) ** 0.5 and q[6] == s[6] and 0.4 < s[4] / q[4] < 2.5 and (near is None or d < near[0]):
                    near = (d, t)
            t = near[1] if near else {}
            if not near:
                live.append(t)
            t[i], best[id(t)] = s, max(v, best.get(id(t), 0.0))
        done += [t for t in live if i - max(t) > 6]
        live = [t for t in live if i - max(t) <= 6]
    return [t for t in done + live if len(t) >= LIFE and best[id(t)] >= PEAK]


def _middle(s: tuple) -> np.ndarray:
    """(cx, cy, w, h) ِ یک لکه."""
    return np.array([s[0] + s[2] / 2, s[1] + s[3] / 2, s[2], s[3]], float)


def _near(row: list, at: np.ndarray, sign: int, area: float, reach: tuple) -> tuple | None:
    """نزدیک‌ترین لکهٔ هم‌رنگ به جای نشان، در یک قاب. ورودی: خروجیِ ``look``، (cx, cy, …)، قطبیت، اندازهٔ نشان، دورترین فاصله (x, y)؛ خروجی: لکه یا None."""
    best = None
    for s, _v in row:
        d = np.abs(_middle(s)[:2] - at[:2])
        if s[6] == sign and s[4] <= area * 1.6 and d[0] <= reach[0] and d[1] <= reach[1] and (best is None or d.sum() < best[0]):
            best = (d.sum(), s)
    return best and best[1]


def has_mark(img: np.ndarray) -> bool:
    """آیا عکسِ کالای مشتری خودش این نشان را دارد؟ (در سه اندازه، چون نشان روی عکسِ نزدیک بزرگ است). ورودی: عکسِ BGR."""
    h, w = img.shape[:2]
    k = 960 / max(h, w)
    img = cv2.resize(img, (max(32, int(w * k)), max(32, int(h * k))), interpolation=cv2.INTER_AREA)
    h, w = img.shape[:2]
    for part in (1.0, 0.5, 0.25):
        page = np.full_like(img, np.median(img[:4].reshape(-1, 3), axis=0).astype(np.uint8))
        small = cv2.resize(img, (max(8, int(w * part)), max(8, int(h * part))), interpolation=cv2.INTER_AREA)
        page[:small.shape[0], :small.shape[1]] = small
        if any(v >= OWN for _s, v in look(page, [(0, 0, w, h)])):
            return True
    return False


def plan(rows: list, size: tuple) -> tuple:
    """چه چیزی در کدام قاب پاک شود. ورودی: خروجیِ ``look`` ِ هر قاب، (h, w)؛ خروجی: (شمارِ نشان‌ها، {قاب: [لکه]})."""
    todo, tracks = {}, _tracks(rows, size)
    for t in tracks:
        area, sign, seen = float(np.median([s[4] for s in t.values()])), t[min(t)][6], dict(t)
        wide, tall = (float(np.median([s[k] for s in t.values()])) for k in (2, 3))
        first, last = min(t), max(t)
        for i in range(first, last):                                # قاب‌های وسط: بینِ دو جای دیده‌شده
            if i not in t:
                a, b = max(k for k in t if k < i), min(k for k in t if k > i)
                s = _near(rows[i], _middle(t[a]) + (_middle(t[b]) - _middle(t[a])) * (i - a) / (b - a), sign, area, (wide * 0.9, tall * 1.3))
                seen.update({i: s} if s else {})
        for start, step in ((first, -1), (last, 1)):                # پیش و پس از آن: قاب‌به‌قاب دنبالش می‌رود
            at, lost, i = _middle(t[start]), 0, start + step
            while 0 <= i < len(rows) and lost < LOST:
                s = _near(rows[i], at, sign, area, (wide * 0.35, tall * 0.5))      # پارچه از قابی به قابِ بعد کم جابه‌جا می‌شود
                if s:
                    seen[i], at, lost = s, _middle(s), 0
                else:
                    lost += 1
                i += step
        for i, s in seen.items():
            if not any(s is o for o in todo.get(i, ())):
                todo.setdefault(i, []).append(s)
    return len(tracks), todo


def mask_of(shape: tuple, found: list) -> np.ndarray:
    """ماسکِ کمی چاقِ لکه‌ها (لبهٔ نرمشان هم برود). ورودی: (h, w)، لکه‌ها؛ خروجی: uint8 ِ ۰/۱."""
    mask = np.zeros(shape, np.uint8)
    for s in found:
        mask[s[1]:s[1] + s[3], s[0]:s[0] + s[2]] |= s[5].astype(np.uint8)
    r = max(3, int(min(shape) / 110) | 1)
    return cv2.dilate(mask, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (2 * r + 1, 2 * r + 1)))


def fill(plane: np.ndarray, mask: np.ndarray) -> np.ndarray:
    """جای ماسک را از دورش پر می‌کند (یک لایه یا BGR)."""
    return cv2.inpaint(plane, mask, max(3, int(min(plane.shape[:2]) / 110) | 1) + 1, cv2.INPAINT_TELEA)


def _tags(ffmpeg: str, video: str) -> str:
    """برچسبِ رنگِ کلیپ را از گزارشِ ffmpeg می‌خواند ⇒ فیلترِ ``setparams`` با همان‌ها (نباشد ⇒ خالی)."""
    said = subprocess.run([ffmpeg, "-hide_banner", "-i", video], capture_output=True, stdin=subprocess.DEVNULL, timeout=60, creationflags=NO_WINDOW).stderr.decode("utf-8", "replace")
    m = re.search(r"yuv420p\((?:(tv|pc),?\s*)?([a-z0-9]+)?(?:/([a-z0-9-]+)/([a-z0-9-]+))?", said)
    if not m:
        return ""
    rng, space = m.group(1), m.group(2) if m.group(2) not in (None, "progressive", "unknown") else None
    parts = ([f"range={rng}"] if rng else []) + ([f"colorspace={space}", f"color_primaries={m.group(3) or space}", f"color_trc={m.group(4) or space}"] if space else [])
    return "setparams=" + ":".join(parts) if parts and "unknown" not in "".join(parts) else ""


def clean_file(video: str, out: str, todo: dict, size: tuple, fps: float, ffmpeg: str) -> bool:
    """کلیپ را با لکه‌های پاک‌شده از نو می‌نویسد (yuv420p ِ خام از ffmpeg و به ffmpeg؛ صدا کپی می‌شود). خروجی: شد یا نه؛ نشد ⇒ فایلی نمی‌ماند."""
    h, w = size
    if h % 2 or w % 2 or not todo:
        return False
    quiet = dict(stderr=subprocess.DEVNULL, creationflags=NO_WINDOW)
    tags = _tags(ffmpeg, video)
    reader = subprocess.Popen([ffmpeg, "-v", "error", "-i", video, "-map", "0:v:0", "-f", "rawvideo", "-pix_fmt", "yuv420p", "-"], stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, **quiet)
    writer = subprocess.Popen([ffmpeg, "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "yuv420p", "-s", f"{w}x{h}", "-r", f"{fps:.6f}", "-i", "-", "-i", video, "-map", "0:v", "-map", "1:a?",
                               *(["-vf", tags] if tags else []), "-c:v", "libx264", "-preset", "veryfast", "-crf", "15", "-pix_fmt", "yuv420p", "-c:a", "copy", "-movflags", "+faststart", out],
                              stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, **quiet)
    n, luma, chroma = 0, h * w, (h // 2) * (w // 2)
    try:
        while True:
            raw = reader.stdout.read(luma + 2 * chroma)
            if len(raw) < luma + 2 * chroma:
                break
            if n in todo:
                a = np.frombuffer(raw, np.uint8).copy()
                mask = mask_of((h, w), todo[n])
                small = (cv2.resize(mask * 255, (w // 2, h // 2), interpolation=cv2.INTER_AREA) > 0).astype(np.uint8)
                a[:luma] = fill(a[:luma].reshape(h, w), mask).ravel()
                for k in (luma, luma + chroma):
                    a[k:k + chroma] = fill(a[k:k + chroma].reshape(h // 2, w // 2), small).ravel()
                raw = a.tobytes()
            writer.stdin.write(raw)
            n += 1
        writer.stdin.close()
        ok = writer.wait(timeout=300) == 0 and reader.wait(timeout=60) == 0 and n > max(todo)
    except (OSError, subprocess.SubprocessError):
        ok = False
    finally:
        for p in (reader, writer):
            if p.poll() is None:
                p.kill()
                p.wait(timeout=30)
    if not ok and os.path.isfile(out):
        os.remove(out)
    return ok
