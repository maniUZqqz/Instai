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



#: آدمِ اصلی دست‌کم این‌قدر از نفرِ دوم بزرگ‌تر است؛ کمتر از این یعنی دو نفر کنارِ هم‌اند و معلوم نیست کدام مهم است
LEADS = 1.5


def leading(people):
    """آدمِ اصلیِ یک عکس وقتی آدم‌های پس‌زمینه هم دیده می‌شوند. ورودی: فهرستِ نقطه‌های آدم‌ها؛ خروجی: نقطه‌های او، یا None (هیچ‌کس، یا دو نفرِ هم‌اندازه).

    چرا (۱۴۰۵/۱۰/۰۸): اولین عکسِ شخصیت در بازارِ شلوغ بود؛ چون «چند نفر» دیده می‌شد کلِ عکس مرجع می‌ماند و بدنِ ایستاده با دست‌های آویزان به صحنهٔ بعد می‌رفت."""
    sizes = sorted(((_size(kp), i) for i, kp in enumerate(people)), reverse=True)
    if not sizes or not sizes[0][0] or (len(sizes) > 1 and sizes[0][0] < LEADS * sizes[1][0]):
        return None
    return people[sizes[0][1]]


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


def upper_box(kp, width: int, height: int) -> tuple[int, int, int, int] | None:
    """کادرِ سر، شانه و سینهٔ یک نفر، بی ران و زانو. ورودی: ۱۷ نقطهٔ تن و اندازهٔ عکس؛ خروجی: (چپ، بالا، راست، پایین) یا None.

    چرا: عکسِ کاملِ یک آدمِ نشسته حالتِ نشستن را هم به صحنهٔ تازه می‌برد؛ «یک پا را بکشد» همان بندِ کفش بستن شد و یک بار با دستِ سوم آمد (۱۴۰۵/۱۰/۰۸).
    با این کادر همان چهره و لباس ماند و بدن آزاد شد."""
    head, a, b = head_box(kp, width, height), _point(kp, 5), _point(kp, 6)
    if head is None or not a or not b:
        return None
    chest, size = ((a[0] + b[0]) / 2, (a[1] + b[1]) / 2), _size(kp)
    hips = [p for p in (_point(kp, 11), _point(kp, 12)) if p]
    way = (sum(p[0] for p in hips) / len(hips) - chest[0], sum(p[1] for p in hips) / len(hips) - chest[1]) if hips else (0.0, size)
    low = (chest[0] + 0.35 * way[0], chest[1] + 0.35 * way[1])
    xs, ys = [head[0], head[2], a[0], b[0], low[0]], [head[1], head[3], a[1], b[1], low[1]]
    side = 0.3 * size
    if abs(way[1]) >= abs(way[0]):                         # ایستاده یا نشسته: پهلوها باز، پایین همان سینه (سرِ خم‌شده هم کادر را تا زانو پایین نمی‌برد)
        box = (min(xs) - side, min(ys), max(xs) + side, max(a[1], b[1], low[1]))
    else:                                                  # خوابیده: بالا و پایین باز
        box = (min(head[0], a[0], b[0], low[0]), min(ys) - side, max(head[2], a[0], b[0], low[0]), max(ys) + side)
    left, top, right, bottom = max(0, round(box[0])), max(0, round(box[1])), min(width, round(box[2])), min(height, round(box[3]))
    return (left, top, right, bottom) if right - left >= 32 and bottom - top >= 32 else None


def drift(before, after) -> float | None:
    """بیشترین جابه‌جاییِ یک نقطهٔ تن میانِ دو عکسِ هم‌اندازه، به نسبتِ تنه. دستِ گم‌شده یا کوتاه‌شده را هم نشان می‌دهد که ``compare`` نمی‌بیند. None: تن دیده نمی‌شود."""
    size = _size(before)
    moved = [math.dist(before[i][:2], after[i][:2]) for i in range(5, min(17, len(before), len(after))) if before[i][2] >= 0.5]
    return round(max(moved) / size, 3) if size and moved else None


#: دستی که شمرده می‌شود: اطمینانِ مدل، و کوچک‌ترین و بزرگ‌ترین اندازه به نسبتِ تنه (کوچک‌تر: دستِ آدم‌های پس‌زمینه)
HAND_SURE, HAND_SMALL, HAND_BIG = 0.38, 0.1, 0.9
#: دستی که تا مچِ یک آدمِ دیگر کمتر از این فاصله دارد (به نسبتِ تنهٔ آدمِ اصلی) مالِ اوست
HAND_NEAR = 0.35


def _separate(boxes) -> list:
    """هر دست یک بار: کادرِ توی کادرِ دیگر همان دست است، و کادری که دو دستِ جدا را در خود دارد (دست‌های به‌هم‌چسبیده) شمرده نمی‌شود."""
    def share(a, b) -> float:
        """چه سهمی از کادرِ a داخلِ b است."""
        w, h = min(a[2], b[2]) - max(a[0], b[0]), min(a[3], b[3]) - max(a[1], b[1])
        return max(0, w) * max(0, h) / max(1, (a[2] - a[0]) * (a[3] - a[1]))

    kept = []
    for one in sorted(boxes, key=lambda o: (o[2] - o[0]) * (o[3] - o[1])):        # از کوچک به بزرگ
        inside = [k for k in kept if share(k, one) > 0.7]
        if len(inside) >= 2:
            continue
        kept = [k for k in kept if k not in inside or k[4] > one[4]] + ([] if any(k[4] > one[4] for k in inside) else [one])
    return kept


def _reach(kp, box) -> float:
    """فاصلهٔ وسطِ یک دست تا نزدیک‌ترین مچِ این آدم (بی‌نهایت وقتی مچی دیده نمی‌شود)."""
    x, y = (box[0] + box[2]) / 2, (box[1] + box[3]) / 2
    return min((math.hypot(p[0] - x, p[1] - y) for p in (_point(kp, 9), _point(kp, 10)) if p), default=math.inf)


#: وسطِ دست بیش از این (به نسبتِ تنه) از مچِ خودش دور باشد، آن دستِ دیگری است
TORN, TORN_SURE = 0.6, 0.4


def torn_hands(kp) -> int:
    """چند دست از مچِ خودش جداست؟ ورودی: ۱۳۳ نقطهٔ یک آدم (۲۱ نقطهٔ دستِ چپ از ۹۱، راست از ۱۱۲).

    چرا (۱۴۰۵/۱۰/۰۸): مردی با هر دو دست زیرِ چانه و یک دستِ سوم روی زانو؛ دست‌های چسبیده یک کادر می‌شوند و شمارنده «دو دست» می‌گوید. ولی مدلِ تن مچ را زیرِ چانه و انگشت‌ها را روی زانو می‌گذارد.
    سنجیده روی ۱۱۰ عکس: هر سه عکسِ خرابِ این‌جوری ۰٫۶۸ تا ۱٫۱۵، همهٔ سالم‌ها تا ۰٫۴۵."""
    size, found = _size(kp), 0
    for wrist, first in ((9, 91), (10, 112)):
        hand = kp[first:first + 21]
        if not size or len(hand) < 21 or kp[wrist][2] < TORN_SURE or sum(p[2] for p in hand) / 21 < TORN_SURE:
            continue
        sure = [p for p in hand if p[2] >= 0.3]
        found += math.dist((sum(p[0] for p in sure) / len(sure), sum(p[1] for p in sure) / len(sure)), kp[wrist][:2]) > TORN * size
    return found


def extra_hands(people, hands) -> int | None:
    """چند دست بیشتر از «هر نفر دو دست» در یک عکس هست؟ ۰ یعنی درست؛ None یعنی تنِ کسی آن‌قدر دیده نمی‌شود که بشود شمرد.

    چرا (۱۴۰۵/۱۰/۰۸): مدلِ عکس گاهی دستِ سوم می‌کشد و نقطه‌های تن آن را نشان نمی‌دهند، چون برای هر نفر همیشه دو دست گزارش می‌کنند.
    ورودی: آدم‌ها (هر کدام ``{"kp": نقطه‌ها}``) و دست‌ها (``[x1, y1, x2, y2, اطمینان]``) از ``vguard_engine``. وقتی یک نفر آدمِ اصلی است فقط دست‌های
    هم‌اندازهٔ او شمرده می‌شود، بی دستی که به مچِ آدمِ دیگری چسبیده (مربیِ ایستاده کنارِ ورزشکارِ نشسته)؛ وگرنه همهٔ آدم‌های نزدیک."""
    seen = [one["kp"] for one in people if _point(one["kp"], 5) and _point(one["kp"], 6) and _size(one["kp"])]
    if not seen:
        return None                                        # نمای نزدیکِ دست: معلوم نیست دست‌ها مالِ چند نفرند
    lead = leading([one["kp"] for one in people])
    near = [lead] if lead is not None else [kp for kp in seen if _size(kp) * LEADS > max(map(_size, seen))]
    small, big = HAND_SMALL * min(map(_size, near)), HAND_BIG * max(map(_size, near))
    found = _separate([h for h in hands if h[4] >= HAND_SURE and small <= math.sqrt(max(0, h[2] - h[0]) * max(0, h[3] - h[1])) <= big])
    others = [one["kp"] for one in people if lead is not None and one["kp"] is not lead]
    found = [h for h in found if not any(_reach(kp, h) < min(HAND_NEAR * _size(lead), _reach(lead, h)) for kp in others)]
    return max(0, len(found) - 2 * len(near), sum(map(torn_hands, near)))
