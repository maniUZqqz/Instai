"""آیا آدمِ عکس همان حالتی را دارد که راهنمای حرکت نشان می‌دهد؟

چرا (۱۴۰۵/۱۰/۰۷): راهنمای «کششِ سینه کنارِ در» ساعد را هم‌قدِ شانه نشان می‌داد، ولی مدلِ عکس آرنج را پایین آورد و ویدیو به‌جای کشش،
مردی شد که به در تکیه داده است. مدلِ بینایی این فرق را نمی‌بیند؛ زاویهٔ دست و پا آن را عددی نشان می‌دهد.
چطور: ۱۷ نقطهٔ تنِ راهنما و عکس (DWPose، کارِ ``vguard.scan``) مقایسه می‌شود: جهتِ بازو، ساعد، ران و ساق در صفحهٔ عکس.
که صدا می‌زند: ``instai/production/pose_check.py``. رونوشتِ بی‌تغییرِ کدِ ``NMarketing:backend/services/video/pose_match.py``؛ هر دو را عوض کنید. ورودی: دو فهرستِ نقطه؛ خروجی: ``{"worst": درجه، "part": نام، "parts": {...}}`` یا None وقتی تن دیده نمی‌شود.

Does the person in the picture hold the pose of the body guide? Compares the direction of every upper arm, forearm, thigh and shin."""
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
