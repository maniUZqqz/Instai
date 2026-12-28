"""آیا آدمِ عکس همان حالتی را دارد که راهنمای حرکت نشان می‌دهد؟

چرا (۱۴۰۵/۱۰/۰۷): راهنمای «کششِ سینه کنارِ در» ساعد را هم‌قدِ شانه نشان می‌داد، ولی مدلِ عکس آرنج را پایین آورد و ویدیو به‌جای کشش،
مردی شد که به در تکیه داده است. مدلِ بینایی این فرق را نمی‌بیند؛ زاویهٔ دست و پا آن را عددی نشان می‌دهد.
چطور: ۱۷ نقطهٔ تنِ راهنما و عکس (DWPose، کارِ ``vguard.scan``) مقایسه می‌شود: جهتِ بازو، ساعد، ران و ساق در صفحهٔ عکس.
که صدا می‌زند: ``pose_check`` و ``same_person.same_face`` (عکسِ شروع) و ``guard_core.hold_flags`` (کلیپ). این فایل در NM و InstAI بایت‌به‌بایت یکی است: اول در NM عوض کنید. ورودی: دو فهرستِ نقطه؛ خروجی: ``{"worst": درجه، "part": نام، "parts": {...}}`` یا None وقتی تن دیده نمی‌شود.
"""
from __future__ import annotations

import math

#: نامِ هر تکه و شمارهٔ دو سرش در نقطه‌های COCO، چپ و راست
PARTS = {"upper_arm": ((5, 7), (6, 8)), "forearm": ((7, 9), (8, 10)), "thigh": ((11, 13), (12, 14)), "shin": ((13, 15), (14, 16))}
#: تکه‌ای که در راهنما رو به دوربین است کوتاه دیده می‌شود و جهتش معنا ندارد: کمتر از این سهمِ تنه ⇒ کنار گذاشته می‌شود
SHORT = 0.28
SURE = 0.35


def _point(kp, i):
    """نقطهٔ i یا None وقتی مطمئن نیست."""
    return (kp[i][0], kp[i][1]) if len(kp) > i and kp[i][2] >= SURE else None


def _size(kp) -> float:
    """اندازهٔ تنه (شانه تا لگن)؛ اگر دیده نشد، بلندترین تکه."""
    best = 0.0
    for a, b in ((5, 11), (6, 12)):
        p, q = _point(kp, a), _point(kp, b)
        if p and q:
            best = max(best, math.dist(p, q))
    if best:
        return best
    return max((math.dist(p, q) for sides in PARTS.values() for a, b in sides if (p := _point(kp, a)) and (q := _point(kp, b))), default=0.0)


def _heading(kp, pair, size):
    """جهتِ یک تکه به درجه، یا None وقتی دیده نمی‌شود یا رو به دوربین است."""
    p, q = _point(kp, pair[0]), _point(kp, pair[1])
    if not p or not q or math.dist(p, q) < SHORT * size:
        return None
    return math.degrees(math.atan2(q[1] - p[1], q[0] - p[0]))


def _apart(a, b):
    """فاصلهٔ دو جهت، ۰ تا ۱۸۰ درجه."""
    return abs((a - b + 180) % 360 - 180)


def compare(guide, made) -> dict | None:
    """بدترین فرقِ جهتِ دست و پا. ورودی: نقطه‌های راهنما و عکس ([x, y, اطمینان])؛ خروجی: dict یا None."""
    gs, ms = _size(guide), _size(made)
    if not gs or not ms:
        return None
    parts = {}
    for limb in (("upper_arm", "forearm"), ("thigh", "shin")):
        best = None
        for swap in (0, 1):                                 # در نمای نیم‌رخ مدل چپ و راست را گاهی جابه‌جا می‌گوید
            found = {}
            for name in limb:
                for side in (0, 1):
                    g, m = _heading(guide, PARTS[name][side], gs), _heading(made, PARTS[name][side ^ swap], ms)
                    if g is not None and m is not None:
                        found[f"{name}_{side}"] = round(_apart(g, m), 1)
            if found and (best is None or sum(found.values()) / len(found) < sum(best.values()) / len(best)):
                best = found
        parts.update(best or {})
    if not parts:
        return None
    part = max(parts, key=parts.get)
    return {"worst": parts[part], "part": part, "parts": parts}


def head_box(kp, width: int, height: int) -> tuple[int, int, int, int] | None:
    """کادرِ مربعِ سر و گردن، برای نشان دادنِ چهرهٔ یک نفر به مدلِ عکس. ورودی: ۱۷ نقطهٔ تن و اندازهٔ عکس؛ خروجی: (چپ، بالا، راست، پایین) یا None وقتی سر دیده نمی‌شود."""
    face = [p for p in (_point(kp, i) for i in range(5)) if p]
    if len(face) < 2:
        return None
    cx, cy = sum(p[0] for p in face) / len(face), sum(p[1] for p in face) / len(face)
    neck = [p for p in (_point(kp, 5), _point(kp, 6)) if p]
    reach = [2.4 * math.dist((cx, cy), (sum(p[0] for p in neck) / len(neck), sum(p[1] for p in neck) / len(neck)))] if len(neck) == 2 else []
    side = min(max([*reach, 3.0 * max(math.dist(a, b) for a in face for b in face)]), width, height)
    left, top = min(max(0.0, cx - side / 2), width - side), min(max(0.0, cy - side / 2), height - side)
    return round(left), round(top), round(left + side), round(top + side)


def drift(before, after) -> float | None:
    """بیشترین جابه‌جاییِ یک نقطهٔ تن میانِ دو عکسِ هم‌اندازه، به نسبتِ تنه. دستِ گم‌شده یا کوتاه‌شده را هم نشان می‌دهد که ``compare`` نمی‌بیند. None: تن دیده نمی‌شود."""
    size = _size(before)
    moved = [math.dist(before[i][:2], after[i][:2]) for i in range(5, min(17, len(before), len(after))) if before[i][2] >= 0.5]
    return round(max(moved) / size, 3) if size and moved else None
