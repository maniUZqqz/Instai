"""«کدام تکهٔ کلیپ خراب است و با آن چه کنیم»: قانون‌های نگهبانِ همهٔ فریم‌ها و تصمیمِ تعمیر؛ پایتونِ خالص، بی Django و بی numpy.

چه می‌کند: از مشاهده‌های فریم‌به‌فریم (خروجیِ ``processing/vguard_engine.py``: آدم‌ها با ۱۳۳ نقطه، چهره‌ها، اشیا، جریانِ نوری)
بازه‌های خراب را می‌سازد (``analyze``) و برای آن‌ها کاری برمی‌گزیند (``plan_repair``): پذیرفتن، بریدنِ سرِ خراب، بازسازیِ
وسط، ساختِ دوبارهٔ کلِ نما، حرکتِ دوربین روی عکس، یا فقط گزارش.
ورودی: dict ِ مشاهده‌ها و چند عدد. خروجی: dict / Plan.
که صدا می‌زند: ``services/video/autofix.py`` (خطِ تولیدِ NMarketing)؛ اپِ خواهر InstAI همین فایل را بی‌تغییر برمی‌دارد.

**فقط چیزی خودکار عمل می‌کند که روی کلیپ‌های واقعی خوب را از بد جدا کرده** (``ACTING_KINDS``؛ عددها در README-fa.md).
بقیه در گزارش ثبت می‌شوند (``acting=False``) و به ویدیو دست نمی‌زنند.
"""
from __future__ import annotations

import math
from dataclasses import asdict, dataclass, field

from . import pose_match

VERSION = 1

BODY, HAND, MOTION, FACE, PERSON, OBJECT, POSE, HEAD, MORE = "body", "hand", "motion", "face", "person", "object", "pose", "head", "more_hands"
KIND_FA = {BODY: "بدن", HAND: "دست", MOTION: "حرکت", FACE: "چهره", PERSON: "آدمِ اضافه", OBJECT: "جانورِ ناخواسته", POSE: "نگه نداشتنِ حرکت", HEAD: "سرِ بیرون از قاب", MORE: "دستِ اضافه"}
#: نگهبان‌هایی که اجازه دارند ویدیو را عوض کنند (سنجیده روی ۵۱ کلیپِ واقعی؛ README-fa.md). دست، بدن و چهره خوب را از بد
#: جدا نکردند و فقط ثبت می‌شوند. آدمِ تازه فقط در صحنهٔ «فقط کالا» عمل می‌کند.
ACTING_KINDS: frozenset = frozenset({MOTION, PERSON, OBJECT, POSE, HEAD, MORE})
#: کلاس‌های جانور در COCO (پرنده … زرافه)
ANIMALS = range(14, 24)

ACCEPT, TRIM, REBUILD, REGENERATE, FALLBACK, REVIEW = "ACCEPT", "TRIM", "REBUILD", "REGENERATE", "FALLBACK", "REVIEW"

#: بیش از این سهمِ خراب ⇒ وصله‌زدن بی‌فایده است، کلِ نما از نو
WHOLE_SHARE = 0.5
#: سقفِ بازسازیِ خودکار برای هر نما
MAX_REBUILDS = 2
#: کوتاه‌ترین نمایی که بریدن حق دارد بگذارد (ثانیه)
MIN_SHOT = 2.0

# شماره‌های COCO-WholeBody
L_SHOULDER, R_SHOULDER, L_HIP, R_HIP = 5, 6, 11, 12
LIMBS = {"بازوی چپ": (5, 7), "بازوی راست": (6, 8), "ساعدِ چپ": (7, 9), "ساعدِ راست": (8, 10),
         "رانِ چپ": (11, 13), "رانِ راست": (12, 14), "ساقِ چپ": (13, 15), "ساقِ راست": (14, 16)}
HANDS = {"دستِ چپ": (9, 91), "دستِ راست": (10, 112)}      # (مچِ بدن، اولین نقطهٔ دست)

#: آستانه‌ها
T = {
    "kp": 0.5,                # کمترین اطمینانِ نقطه برای سنجیدن
    "limb_jump": 0.45,        # جهشِ نسبیِ درازیِ اندام نسبت به همسایه‌های زمانی
    "limb_teleport": 0.35,    # جابه‌جاییِ مچ/قوزک در یک فریم، به نسبتِ تنه
    "hand_conf": 0.5,         # میانگینِ اطمینانِ دستِ دیده‌شده
    "hand_drop": 0.62,        # دستی که «دیده می‌شد» و اطمینانش به این سهم از معمولش افتاد
    "hand_scale": 0.55,       # ترکیدن/جمع شدنِ اندازهٔ دست
    "face_sim": 0.35,         # SFace: زیرِ این، دیگر همان آدم نیست (آستانهٔ خودِ OpenCV ۰٫۳۶۳)
    "motion_bad": 0.10,       # سهمِ پیکسل‌هایی که با هیچ حرکتی توضیح داده نمی‌شوند
    "motion_rise": 3.0,       # و این چند برابرِ معمولِ همان کلیپ
    "head_tilt": 10.0,        # سرِ خم‌تر از این، خودِ حرکت است (کششِ گردن)
    "head_off": 15.0,         # و این‌قدر صاف شدنش یعنی حرکت نگه داشته نشد
    "head_gone": 0.35,        # اطمینانِ بینی کمتر از این: چهره دیگر در قاب نیست
    "near_face": 0.15,        # پهنای چهره دستِ‌کم این سهمِ قاب: نمای نزدیک
    "side_edge": 0.015,       # کادرِ چهره نزدیک‌تر از این سهم به کنارِ قاب: صورت بریده است (۱۲ کلیپِ واقعی: با ۰٫۰۴ یک نمای سالم هم گرفته می‌شد)
    "side_move": 0.12,        # و وسطِ چهره دستِ‌کم این سهم از جای اولش دور شده
    "hold_off": 45.0,         # همان برای دست و پا در حرکت‌های «نگه دارید»
    "new_frames": 6,          # جانوری که دستِ‌کم این‌قدر فریم بماند «تازه آمده» است
    "object_conf": 0.45,
    "object_area": 0.02,      # کوچک‌تر از این سهمِ قاب: بوته و لکه‌ای که «پرنده» خوانده می‌شود
    "person_area": 0.06,      # کوچک‌تر از این سهمِ قاب: عکسِ آدم روی صفحهٔ تبلت یا پوستر، نه آدم
}


@dataclass
class Window:
    """یک بازهٔ خراب: فریم‌های f0…f1 (هر دو شامل)، نوع، شدت ۰..۱ و جملهٔ فارسی؛ acting = اجازهٔ تعمیرِ خودکار."""

    f0: int
    f1: int
    kind: str
    severity: float
    why_fa: str
    t0: float = 0.0
    t1: float = 0.0
    acting: bool = False


@dataclass
class Plan:
    """تصمیم برای یک نما: action، بازهٔ خراب (start…end) یا بازه‌ای که می‌ماند (keep) و دلیلِ فارسی."""

    action: str
    start: int = 0
    end: int = 0
    keep: tuple = ()
    reason_fa: str = ""
    kinds: list = field(default_factory=list)


def fa_number(value: float) -> str:
    """عدد با یک رقمِ اعشار و رقم‌های فارسی."""
    return f"{value:.1f}".translate(str.maketrans("0123456789.", "۰۱۲۳۴۵۶۷۸۹٫"))


def _median(values):
    """میانه (۰ برای فهرستِ خالی)."""
    ordered = sorted(values)
    if not ordered:
        return 0.0
    mid = len(ordered) // 2
    return ordered[mid] if len(ordered) % 2 else (ordered[mid - 1] + ordered[mid]) / 2.0


def _iou(a, b) -> float:
    """هم‌پوشانیِ دو کادر."""
    x1, y1, x2, y2 = max(a[0], b[0]), max(a[1], b[1]), min(a[2], b[2]), min(a[3], b[3])
    inter = max(0, x2 - x1) * max(0, y2 - y1)
    union = (a[2] - a[0]) * (a[3] - a[1]) + (b[2] - b[0]) * (b[3] - b[1]) - inter
    return inter / union if union > 0 else 0.0


def tracks(frames: list) -> list:
    """آدم‌ها را در طولِ زمان دنبال می‌کند ⇒ [{شمارهٔ فریم: آدم}]؛ وقفهٔ تا ۴ فریم همان آدم است."""
    out: list = []
    for i, frame in enumerate(frames):
        used = set()
        for person in frame.get("people") or []:
            best, score = None, 0.3
            for k, track in enumerate(out):
                last = max(track)
                if k in used or i - last > 4:
                    continue
                overlap = _iou(track[last]["box"], person["box"])
                if overlap > score:
                    best, score = k, overlap
            if best is None:
                out.append({})
                best = len(out) - 1
            used.add(best)
            out[best][i] = person
    return out


def runs(flags: dict, *, gap: int = 2, least: int = 2) -> list:
    """{فریم: شدت} ⇒ [(f0, f1, بیشترین شدت)]؛ فاصله‌های کوتاه پر و تکه‌های کوتاه دور ریخته می‌شوند."""
    out: list = []
    for i in sorted(flags):
        if out and i - out[-1][1] <= gap + 1:
            out[-1][1] = i
            out[-1][2] = max(out[-1][2], flags[i])
        else:
            out.append([i, i, flags[i]])
    return [(a, b, s) for a, b, s in out if b - a + 1 >= least]


def _dist(kp, a, b):
    """فاصلهٔ دو نقطه اگر هر دو مطمئن باشند، وگرنه None."""
    if kp[a][2] < T["kp"] or kp[b][2] < T["kp"]:
        return None
    return math.hypot(kp[a][0] - kp[b][0], kp[a][1] - kp[b][1])


def _torso(person) -> float:
    """مقیاسِ تنِ آدم: بلندترینِ پهنای شانه، درازیِ تنه و ربعِ قدِ کادر (برای نیم‌رخ و نشسته)."""
    kp, box = person["kp"], person["box"]
    sizes = [_dist(kp, L_SHOULDER, R_SHOULDER), _dist(kp, L_SHOULDER, L_HIP), _dist(kp, R_SHOULDER, R_HIP),
             (box[3] - box[1]) * 0.22]
    return max(s for s in sizes if s) or 1.0


def _neighbour(series: dict, i: int, span: int = 6):
    """میانهٔ مقدارهای پیرامونِ فریمِ i (خودِ i بیرون)."""
    near = [series[j] for j in range(i - span, i + span + 1) if j != i and j in series]
    return _median(near) if len(near) >= 4 else None


def body_flags(track: dict) -> dict:
    """درازیِ اندام‌ها (به نسبتِ تنه) که می‌جهد، یا مچ/قوزکی که می‌پرد ⇒ {فریم: (شدت، نامِ اندام)}."""
    torso = {i: _torso(p) for i, p in track.items()}
    flags: dict = {}
    for name, (a, b) in LIMBS.items():
        series = {}
        for i, p in track.items():
            d = _dist(p["kp"], a, b)
            if d is not None:
                series[i] = d / torso[i]
        for i, value in series.items():
            usual = _neighbour(series, i)
            if usual is None or usual < 0.25:
                continue
            jump = abs(value - usual) / usual
            moved = 0.0
            if i - 1 in track and i - 1 in series:
                p, q = track[i]["kp"][b], track[i - 1]["kp"][b]
                moved = math.hypot(p[0] - q[0], p[1] - q[1]) / torso[i]
            if jump > T["limb_jump"] or (moved > T["limb_teleport"] and jump > T["limb_jump"] / 2):
                severity = min(1.0, max(jump, moved))
                if severity > flags.get(i, (0, ""))[0]:
                    flags[i] = (severity, name)
    return flags


def hand_flags(track: dict) -> dict:
    """دستی که دیده می‌شد و ناگهان نقطه‌هایش فرو ریخت یا اندازه‌اش ترکید ⇒ {فریم: (شدت، نامِ دست)}."""
    torso = {i: _torso(p) for i, p in track.items()}
    flags: dict = {}
    for name, (wrist, first) in HANDS.items():
        conf, size = {}, {}
        for i, p in track.items():
            pts = p["kp"][first:first + 21]
            if p["kp"][wrist][2] < T["kp"]:
                continue
            conf[i] = sum(c for _x, _y, c in pts) / 21.0
            xs, ys = [x for x, _y, _c in pts], [y for _x, y, _c in pts]
            size[i] = math.hypot(max(xs) - min(xs), max(ys) - min(ys)) / torso[i]
        if len(conf) < 8:
            continue
        usual_conf = _median(list(conf.values()))
        if usual_conf < T["hand_conf"]:
            continue                                      # دستِ پنهان/دور: چیزی برای سنجیدن نیست
        for i in conf:
            usual = _neighbour(size, i)
            drop = conf[i] / usual_conf
            swing = abs(size[i] - usual) / usual if usual else 0.0
            severity = 0.0
            if drop < T["hand_drop"]:
                severity = min(1.0, 1.0 - drop + 0.3)
            if swing > T["hand_scale"]:
                severity = max(severity, min(1.0, swing))
            if severity > flags.get(i, (0, ""))[0]:
                flags[i] = (severity, name)
    return flags


def face_flags(frames: list) -> dict:
    """چهره‌ای که دیگر به نخستین چهرهٔ همان آدم شبیه نیست ⇒ {فریم: شدت}."""
    flags: dict = {}
    for i, frame in enumerate(frames):
        for face in frame.get("faces") or []:
            sim = face.get("sim")
            if sim is not None and sim < T["face_sim"]:
                flags[i] = max(flags.get(i, 0.0), min(1.0, 0.5 + (T["face_sim"] - sim) * 2))
    return flags


def hold_flags(track: dict) -> dict:
    """حرکتی که گوینده می‌گوید «نگه دارید» باید تا آخر همان بماند. خروجی: {فریم: (شدت، نامِ جا)}.

    سنجه (۱۴۰۵/۱۰/۰۷): شیبِ خطِ چشم‌ها وقتی خم بودنِ سر خودِ حرکت است (کششِ گردنِ فیلمِ ۵۶: ۲۸ درجه صاف شد؛ کلیپ‌های سالم تا ۶)،
    و جهتِ دست و پا نسبت به آغازِ کلیپ (سالم‌ها تا ۳۶ درجه و گذرا)."""
    order = sorted(track)
    first = track[order[0]]["kp"] if order else []

    def tilt(kp):
        """شیبِ خطِ چشم‌ها به درجه، یا None وقتی چهره از روبه‌رو دیده نمی‌شود."""
        if len(kp) < 7 or min(kp[1][2], kp[2][2]) < T["kp"] or math.dist(kp[1][:2], kp[2][:2]) < 0.12 * max(1.0, math.dist(kp[5][:2], kp[6][:2])):
            return None
        return math.degrees(math.atan2(kp[1][1] - kp[2][1], kp[1][0] - kp[2][0]))

    start, out = tilt(first), {}
    for i in order[1:]:
        kp = track[i]["kp"]
        now = tilt(kp)
        if start is not None and now is not None and abs(start) >= T["head_tilt"]:
            off = abs((now - start + 180) % 360 - 180)
            if off > T["head_off"]:
                out[i] = (min(1.0, off / 30.0), "سر")
                continue
        limbs = pose_match.compare(first, kp)
        if limbs and limbs["worst"] > T["hold_off"]:
            out[i] = (min(1.0, limbs["worst"] / 90.0), "بدن")
    return out


def head_flags(track: dict, height, count: int = 0) -> dict:
    """سری که در آغاز دیده می‌شد و با جلو رفتنِ دوربین از بالای قاب بیرون افتاد. خروجی: {فریم: شدت}.

    چرا (۱۴۰۵/۱۰/۰۸): مدلِ ویدیو چهره‌ای را که دیگر نمی‌بیند فراموش می‌کند؛ در فیلمِ آزمایشی سر که به قاب برگشت آدمِ دیگری بود. پشت کردن به دوربین این
    نیست: آن‌جا سر هنوز در قاب است (بالای کادرِ آدم به لبهٔ قاب نمی‌چسبد). تنهٔ بی‌سر گاهی دیگر «آدم» شناخته نمی‌شود؛ فریم‌های بعد از آن هم (تا ``count``)
    حساب می‌شوند، به شرطی که سر پیش از گم شدن رو به بالا می‌رفته و کادرش به لبه رسیده باشد."""
    order = sorted(track)
    if not order or not height or max(track[i]["kp"][0][2] for i in order[:4]) < T["kp"]:
        return {}
    out = {i: 0.9 for i in order if track[i]["kp"][0][2] < T["head_gone"] and track[i]["box"][1] <= 0.01 * height}
    first = track[order[0]]["kp"][0][1]
    for i, after in zip(order, [*order[1:], max(count, order[-1] + 1)]):
        if after - i > 1 and track[i]["box"][1] <= 0.01 * height and (i in out or track[i]["kp"][0][1] < first - 0.1 * height):
            out.update({j: 0.9 for j in range(i + 1, after)})
    return out


def aside_flags(frames: list, width) -> dict:
    """گوینده‌ای که از نزدیک دیده می‌شد و وسطِ کلیپ از کنارِ قاب بیرون می‌لغزد. خروجی: {فریم: شدت}.

    چرا (۱۴۰۵/۱۰/۱۰): در «دفترچهٔ سینا» دوربین در دو ثانیهٔ آخر به پهلو رفت و صورتِ گوینده بریده شد؛ ``head_flags`` فقط لبهٔ بالا را می‌دید. از روی کادرِ چهره، نه
    نقطه‌های تن: در نمای خیلی نزدیک موتور گاهی دیگر «آدم» نمی‌بیند ولی چهره را تا لبهٔ قاب دنبال می‌کند. فقط چهرهٔ بزرگ (``near_face`` از پهنای قاب): آدمی که در
    نمای باز از قاب می‌گذرد کارِ خودِ صحنه است. بیرون یعنی کادرِ چهره به کنارِ قاب چسبیده و وسطش دستِ‌کم ``side_move`` جابه‌جا شده؛ چهره‌ای که بعد از آن دیگر پیدا
    نیست هم بیرون است، ولی پشت کردن به دوربین نه."""
    seen = [[f["box"] for f in frame.get("faces") or [] if f.get("box")] for frame in frames]
    start = next((max(row, key=lambda b: b[2] - b[0]) for row in seen[:8] if row), None)
    low, high = T["side_edge"] * (width or 0), (1 - T["side_edge"]) * (width or 0)
    if not start or not width or start[2] - start[0] < T["near_face"] * width or start[0] < low or start[2] > high:
        return {}
    middle = at = (start[0] + start[2]) / 2
    out, gone = {}, False
    for i, row in enumerate(seen):
        face = min(row, key=lambda b: abs((b[0] + b[2]) / 2 - at), default=None)
        if face and abs((face[0] + face[2]) / 2 - at) < 0.25 * width:
            at = (face[0] + face[2]) / 2
            gone = (face[0] < low or face[2] > high) and abs(at - middle) > T["side_move"] * width
        if gone:
            out[i] = 0.9
    return out


def hands_flags(frames: list) -> dict:
    """دستِ سومی که وسطِ کلیپ پیدا می‌شود. خروجی: {فریم: شدت}.

    دست‌ها فقط در یک فریم از هر ثانیه شمرده شده‌اند (کلیدِ ``hands``)؛ دو نمونهٔ پشتِ‌سرهم لازم است. اگر عکسِ شروع هم دستِ اضافه دارد، ساختِ دوباره از همان
    عکس چیزی را درست نمی‌کند (کارِ ``pose_check.natural`` است) و این‌جا چیزی گفته نمی‌شود."""
    looked = [i for i, f in enumerate(frames) if "hands" in f]
    if len(looked) < 3:
        return {}
    more = [bool(pose_match.extra_hands(frames[i].get("people") or [], frames[i]["hands"])) for i in looked]
    if more[0]:
        return {}
    half, out = (looked[1] - looked[0]) // 2, {}
    for k, i in enumerate(looked):
        if more[k] and (more[k - 1] or (k + 1 < len(more) and more[k + 1])):
            out.update({j: 0.9 for j in range(max(0, i - half), min(len(frames), i + half + 1))})
    return out


def motion_flags(frames: list) -> dict:
    """جهش/دگردیسی: سهمِ بزرگی از تصویر ناگهان از فریمِ پیش ساختنی نیست ⇒ {فریم: شدت}."""
    bad = [f["flow"]["bad"] for f in frames]
    usual = _median(bad[1:]) if len(bad) > 1 else 0.0
    return {i: min(1.0, v / (2 * T["motion_bad"])) for i, v in enumerate(bad)
            if i and v > T["motion_bad"] and v > T["motion_rise"] * max(usual, 0.005)}


def _share(box, size) -> float:
    """سهمِ کادر از قاب (۱ اگر اندازهٔ قاب معلوم نیست، تا چیزی نادیده نماند)."""
    area = float(size[0] or 0) * float(size[1] or 0)
    return (box[2] - box[0]) * (box[3] - box[1]) / area if area else 1.0


def newcomers(frames: list, *, allow_people: bool, size=(0, 0)) -> tuple:
    """آدم یا جانوری که در آغازِ کلیپ نبود (یا آدم در صحنهٔ فقط‌کالا) ⇒ ({فریم: شدت} آدم، {فریم: شدت} جانور).

    فقط کادرهای به‌اندازهٔ کافی بزرگ شمرده می‌شوند (``person_area``، ``object_area``).
    """
    def count(frame) -> int:
        """آدم‌های بزرگِ یک فریم."""
        return sum(1 for p in frame.get("people") or [] if _share(p["box"], size) >= T["person_area"])

    def animals(frame):
        """جانورهای بزرگ و مطمئنِ یک فریم: (کلاس، اطمینان)."""
        return [(c, s) for c, s, box in frame.get("objects") or [] if c in ANIMALS and _share(box, size) >= T["object_area"]]

    opening = frames[:8]
    base_people = max((count(f) for f in opening), default=0) if allow_people else 0
    present = any(s >= T["object_conf"] for f in opening for _c, s in animals(f))   # جانوری که از اول هست، بخشی از صحنه است
    people = {i: 0.9 for i, f in enumerate(frames) if count(f) > base_people}
    seen = {} if present else {i: max(found) for i, f in enumerate(frames)
                               if (found := [s for _c, s in animals(f) if s >= T["object_conf"]])}
    return people, seen if len(seen) >= T["new_frames"] else {}


def analyze(observations: dict, *, allow_people: bool = True, acting=None, hold: bool = False) -> dict:
    """همهٔ نگهبان‌ها روی همهٔ فریم‌ها.

    خروجی: {"version", "frames", "fps", "duration", "windows": [..], "bad_share", "people"}؛ هر بازه t0/t1 (ثانیه)، f0/f1،
    kind، severity، why_fa و acting دارد. ``hold``: حرکتِ این نما باید تا آخر نگه داشته شود. ``acting`` مجموعهٔ نوع‌هایی است که اجازهٔ تعمیر دارند (پیش‌فرض ACTING_KINDS).
    """
    acting = ACTING_KINDS if acting is None else frozenset(acting)
    frames = observations.get("frames") or []
    fps = float(observations.get("fps") or 16.0)
    windows: list = []

    def add(flags: dict, kind: str, text, *, least: int = 2, may_act: bool = True):
        """پرچم‌ها را به بازه با جملهٔ فارسی تبدیل می‌کند."""
        for f0, f1, severity in runs({i: (v[0] if isinstance(v, tuple) else v) for i, v in flags.items()}, least=least):
            names = [v[1] for i, v in flags.items() if f0 <= i <= f1 and isinstance(v, tuple)]
            name = max(set(names), key=names.count) if names else ""
            t0, t1 = f0 / fps, (f1 + 1) / fps
            why = f"{text(name)} از ثانیهٔ {fa_number(t0)} تا {fa_number(t1)}"
            windows.append(Window(f0, f1, kind, round(severity, 2), why, round(t0, 2), round(t1, 2), may_act and kind in acting))

    people = tracks(frames)
    if hold and people and len(max(people, key=len)) >= 8:
        add(hold_flags(max(people, key=len)), POSE, lambda n: f"حالتِ {n or 'بدن'} نگه داشته نمی‌شود", least=8)
    if people:
        add(head_flags(max(people, key=len), observations.get("height"), len(frames)), HEAD, lambda _n: "سرِ آدم از قاب بیرون می‌رود", least=6)
    add(aside_flags(frames, observations.get("width")), HEAD, lambda _n: "صورت از کنارِ قاب بیرون می‌رود", least=6)
    add(hands_flags(frames), MORE, lambda _n: "یک دستِ اضافه دیده می‌شود", least=8)
    for track in people:
        if len(track) < 8:
            continue
        add(body_flags(track), BODY, lambda n: f"{n or 'بدن'} کش می‌آید یا می‌پرد", least=3)
        add(hand_flags(track), HAND, lambda n: f"{n or 'دست'} خراب است", least=3)
    add(face_flags(frames), FACE, lambda _n: "چهره عوض می‌شود", least=4)
    add(motion_flags(frames), MOTION, lambda _n: "تصویر ناگهان دگرگون می‌شود", least=1)
    extra_people, extra_animals = newcomers(frames, allow_people=allow_people,
                                            size=(observations.get("width"), observations.get("height")))
    add(extra_people, PERSON, lambda _n: "آدمِ ناخواسته در تصویر است", least=4, may_act=not allow_people)
    add(extra_animals, OBJECT, lambda _n: "جانوری که نبود وارد تصویر می‌شود", least=4)
    windows.sort(key=lambda w: (w.f0, w.kind))
    covered = set()
    for w in windows:
        if w.acting:
            covered.update(range(w.f0, w.f1 + 1))
    return {"version": VERSION, "frames": len(frames), "fps": fps, "duration": round(len(frames) / fps, 2) if frames else 0.0,
            "windows": [asdict(w) for w in windows], "bad_share": round(len(covered) / len(frames), 3) if frames else 0.0,
            "people": len(people)}


def score(report: dict) -> float:
    """چقدر خراب است (کمتر بهتر): جمعِ شدت×طولِ بازه‌های عمل‌کننده، به نسبتِ کلِ کلیپ."""
    n = max(1, int(report.get("frames") or 1))
    return sum((w["f1"] - w["f0"] + 1) * w["severity"] for w in report.get("windows") or [] if w.get("acting")) / n


def better(new: dict, old: dict) -> bool:
    """آیا نسخهٔ تازه واقعاً کمتر خراب است؟ (برابر ⇒ نه؛ همان قبلی می‌ماند)."""
    return score(new) < score(old) - 1e-9


def plan_repair(report: dict, *, need_seconds: float = 0.0, rebuilds: int = 0, regenerations: int = 0, pad: int = 2) -> Plan:
    """از گزارش یک کار برمی‌گزیند.

    ``need_seconds``: نما دستِ‌کم این‌قدر باید بماند (گفتارِ آن صحنه)؛ ``rebuilds``: چند بازسازی تا حالا انجام شده؛
    ``regenerations``: چند بار کلِ نما از نو ساخته شده. قاعده: سر یا تهِ خراب ⇒ بریدن (اگر نما کافی می‌ماند)؛ وسط ⇒
    بازسازی؛ بیش از نیم ⇒ از نو؛ دو بار ناموفق ⇒ حرکتِ دوربین روی عکس.
    """
    n = int(report.get("frames") or 0)
    fps = float(report.get("fps") or 16.0)
    windows = [w for w in report.get("windows") or [] if w.get("acting")]
    if not windows or n < 2:
        noted = [w for w in report.get("windows") or []]
        return Plan(ACCEPT, reason_fa="ایرادِ قطعی پیدا نشد" + (f"؛ {len(noted)} موردِ مشکوک فقط ثبت شد" if noted else ""))
    kinds = sorted({w["kind"] for w in windows})
    start = max(0, min(w["f0"] for w in windows) - pad)
    end = min(n - 1, max(w["f1"] for w in windows) + pad)
    bad = set()
    for w in windows:
        bad.update(range(w["f0"], w["f1"] + 1))
    what = "، ".join(KIND_FA[k] for k in kinds)
    if rebuilds >= MAX_REBUILDS or regenerations >= MAX_REBUILDS:
        return Plan(FALLBACK, start, end, reason_fa=f"دو بار درست نشد ({what}) ⇒ حرکتِ دوربین روی عکس", kinds=kinds)
    if len(bad) > n * WHOLE_SHARE:
        return Plan(REGENERATE, 0, n - 1, reason_fa=f"بیش از نیمِ نما خراب است ({what}) ⇒ کلِ نما از نو", kinds=kinds)
    need = max(MIN_SHOT, float(need_seconds or 0.0))
    at_start, at_end = start <= 2, end >= n - 3
    if at_end and not at_start and start / fps >= need - 1e-6:
        return Plan(TRIM, start, n - 1, (0, start - 1), f"تهِ خراب ({what}) بریده شد", kinds)
    if at_start and not at_end and (n - 1 - end) / fps >= need - 1e-6:
        return Plan(TRIM, 0, end, (end + 1, n - 1), f"سرِ خراب ({what}) بریده شد", kinds)
    if at_start and at_end:
        return Plan(REGENERATE, 0, n - 1, reason_fa=f"سر و ته خراب است ({what}) ⇒ کلِ نما از نو", kinds=kinds)
    if POSE in kinds or HEAD in kinds:                   # آن‌سوی بازه هم حالتِ غلط یا چهرهٔ دیگری است؛ لنگرِ سالمی برای وصله نیست
        why = "حرکت تا آخر نگه داشته نشد" if POSE in kinds else "سر از قاب بیرون رفت"
        return Plan(REGENERATE, 0, n - 1, reason_fa=f"{why} ({what}) ⇒ کلِ نما از نو", kinds=kinds)
    start, end = max(1, start), min(n - 2, end)          # بازسازی دو لنگرِ سالم می‌خواهد: یکی پیش، یکی پس
    if at_start or at_end:
        start, end = (1, end) if at_start else (start, n - 2)
    return Plan(REBUILD, start, end,
                reason_fa=f"ثانیهٔ {fa_number(start / fps)} تا {fa_number((end + 1) / fps)} دوباره ساخته می‌شود ({what})", kinds=kinds)
