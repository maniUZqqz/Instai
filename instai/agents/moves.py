"""حرکت‌های بدنیِ درست (کشش، گرم کردن، تمرینِ بی‌وسیله) با جملهٔ آمادهٔ گفتنی و تصویرِ همان حرکت.

مدلِ متن جهتِ حرکت‌ها را اشتباه می‌گفت («پشتِ ران را به سمتِ باسن بکشید») و تصویرِ نما هم حرکتِ دیگری بود. دستورِ بدنی چیزی نیست که مدل حدس بزند؛
پس قسمتِ «سه حرکتِ کششی» از این فهرستِ ثابت جواب می‌گیرد. برای درد، آسیب و بارداری حرکتی پیشنهاد نمی‌شود.

Correct body movements (stretches, warm-up, no-equipment exercise): one sayable Persian sentence each, with an English picture of that same movement. A model must
not guess physical instructions, so an episode that promises movements takes them from this fixed list. Nothing is offered for pain, injury or pregnancy.

استفاده: `instai.agents.roles` (نقشِ فیلم‌نامه‌نویس و استوری‌بوردنویس). آزمون: `tests/test_moves.py`.
SOURCE: همان فایلِ NMarketing `backend/services/ai/prompts/moves.py`؛ هر اصلاحی در یکی، در دیگری هم لازم است.
"""
import re
from pathlib import Path


class Tip(str):
    """یک نکتهٔ آماده. همان متن است، به‌اضافهٔ `picture` (وصفِ انگلیسیِ کسی که همین کار را می‌کند) و `exact` (متن دست نمی‌خورد: حرکتِ بدنی)."""

    picture: str = ""
    motion: str = ""
    exact: bool = False

    def __new__(cls, text: str, picture: str = "", motion: str = "", exact: bool = False):
        """ورودی: متن، تصویر، حرکتِ دوربین و آدم، آیا متن باید عیناً بماند؛ خروجی: Tip."""
        tip = super().__new__(cls, text)
        tip.picture, tip.motion, tip.exact = picture, motion, exact
        return tip


#: پایانِ مشترکِ دستورِ حرکت: چیزهایی که تصویرِ زنده را از عکس جدا می‌کند (نفس، پلک، تعادل) و دوربینی که مزاحم نیست
_ALIVE = "his chest rises and falls as he breathes, he blinks, his body makes small balance corrections"
#: دستورِ حرکتِ هر حرکت: از همان حالتی که عکس دارد شروع می‌شود و کار را گام‌به‌گام می‌گوید. تا ۱۴۰۵/۱۰/۰۷ برای همه «the man holds the position» یا
#: «does this movement once» بود؛ مدلِ ویدیو هم همان را می‌ساخت: آدمی خشک مثلِ مجسمه و فقط دوربین حرکت می‌کرد.
MOTION: dict[str, str] = {
    "hamstring": "he breathes out and leans a little further over his straight leg, his hands slide slowly toward his foot",
    "quad": "he slowly pulls his heel closer to his hip while his knee points down and his hips ease forward",
    "doorchest": "he slowly shifts his weight forward through the doorway, his chest moves ahead of his arm and his shoulder opens",
    "crossbody": "he gently draws the straight arm closer to his chest with the other forearm, his shoulder sinks down",
    "calf": "he slowly bends his front knee and leans toward the wall while his back heel stays pressed to the floor",
    "hipflexor": "he slowly moves his hips forward over the front foot while his torso stays upright",
    "child": "his back rises and falls with slow deep breaths, his hands slide a little further forward on the mat",
    "neck": "he slowly tilts his head a little closer to his shoulder and keeps it there, his shoulders stay low",
    "triceps": "he gently pulls the raised elbow a little further behind his head and keeps it there",
    "squat": "he lowers his hips back and down until his thighs are level with the floor, pauses, then pushes back up to standing",
    "plank": "he keeps his body in one straight line, his whole body stays firm while he breathes slowly",
    "kneepushup": "he bends his elbows and lowers his chest close to the mat, then pushes back up until his arms are straight",
    "bridge": "he lowers his hips slowly toward the mat, then lifts them again until his body is straight from knees to shoulders",
    "lunge": "he bends both knees and lowers his back knee toward the floor, then pushes back up through the front foot",
    "birddog": "he stretches the raised arm and leg a little longer, holds them steady, then lowers them slowly",
    "wallsit": "his back stays flat on the wall, his thighs stay level with the floor while he breathes slowly",
    "march": "he lowers the lifted knee and raises the other one to waist height, his arms swing in rhythm, marching on the spot",
    "circles": "both straight arms draw small steady circles in the air from the shoulders",
    "legswing": "he swings the straight leg forward and then back like a pendulum while his torso stays upright",
    "cat": "he slowly arches his back up toward the ceiling, then lets it sink down and lifts his head",
    "twist": "he turns his upper body slowly to one side and then to the other while his feet stay planted",
}
#: حرکت‌هایی که آدم در آن‌ها می‌ماند: دوربین خیلی آرام جلو می‌رود؛ در بقیه دوربین ثابت است تا خودِ حرکت دیده شود
_CAMERA_HOLD, _CAMERA_REPEAT = "the camera pushes in very slowly", "the camera stays still"


def motion_for(guide: str, hold: bool) -> str:
    """دستورِ حرکتِ یک حرکتِ کتابخانه برای مدلِ ویدیو. ورودی: نامِ راهنما، آیا حرکتِ ماندنی است؛ خروجی: str."""
    return f"{MOTION[guide]}, {_ALIVE if hold else 'smooth and controlled, one full repetition'}, {_CAMERA_HOLD if hold else _CAMERA_REPEAT}"


_LOOK = "soft daylight, DSLR photo"
#: همان یک نفر در همهٔ صحنه‌ها: مو، ریش و کفش گفته می‌شود؛ وگرنه هر صحنه آدمِ دیگری است و پا نیمه‌جوراب می‌شود. «Candid photo» اول می‌آید چون بی آن، عکسِ ساخته‌شده از راهنما
#: گاهی نقاشی می‌شود؛ «training trousers» و «no logos» هم نشانِ یک برندِ خارجی روی شلوار می‌آورد (۱۴۰۵/۱۰/۰۶)
_MAN = "Candid photo of an Iranian man with black hair and a short beard, gray crew-neck t-shirt, black trousers, dark blue sneakers. He"

#: (نوع، واژه‌هایی که همین حرکت را می‌خواهند، جمله، تصویر، نامِ راهنمای تن در `move_guides/`). هر جمله در پنج ثانیه گفته می‌شود و تصویرش با `_MAN` و `_LOOK` از ۵۵ واژه نمی‌گذرد
#: (سقفِ `scene_state.SCENE_WORD_BUDGET` در NM؛ بلندتر، آخرش بریده می‌شود)
MOVES: tuple[tuple[str, str, str, str, str], ...] = (
    ("stretch", r"ران|همسترینگ|پا|دویدن", "روی زمین بنشینید، یک پا را صاف کنید و ۳۰ ثانیه آرام به جلو خم شوید.",
     "sits on a gym mat, one leg straight, other knee bent, leaning forward, both hands on the straight leg and foot, in a bright gym", "hamstring"),
    ("stretch", r"ران|زانو|پا|دویدن", "بایستید، مچِ یک پا را از پشت بگیرید و پاشنه را ۳۰ ثانیه به باسن نزدیک کنید.",
     "stands on one leg, one hand on a wall, holding his other foot behind him close to his hip, seen from the side, in a gym", "quad"),
    ("stretch", r"سینه|شانه|پشت ?میز|اداره", "ساعد را به چهارچوبِ در تکیه دهید و سینه را ۳۰ ثانیه آرام جلو بدهید.",
     "stands in an open wooden doorway, one forearm and palm resting on the door frame at shoulder height, one foot forward, in a bright home", "doorchest"),
    ("stretch", r"شانه|کتف|پشت ?میز|اداره", "یک دست را جلوی سینه بیاورید و ۲۰ ثانیه با دستِ دیگر نگهش دارید.",
     "stands with one straight arm across the front of his chest and holds it with the other forearm, in a bright room with large windows", "crossbody"),
    ("stretch", r"ساق|پا|دویدن", "دست‌ها را به دیوار بگذارید و پاشنهٔ پای عقب را ۳۰ ثانیه روی زمین نگه دارید.",
     "leans with both palms on a white wall, front knee bent, back leg stretched straight behind with its heel on the floor, seen from the side", "calf"),
    ("stretch", r"لگن|ران|پشت ?میز|اداره|نشستن", "یک زانو را روی زمین بگذارید و لگن را ۳۰ ثانیه آرام جلو بدهید.",
     "kneels on one knee, the other foot flat in front of him, torso upright, both hands on the front thigh, in a sunny living room", "hipflexor"),
    ("stretch", r"کمر|ستون فقرات", "روی پاشنه‌ها بنشینید، دست‌ها را جلو ببرید و ۳۰ ثانیه آرام نفس بکشید.",
     "sits back on his heels on a gym mat, folded forward, forehead down, both arms stretched out on the floor, in a calm room", "child"),
    ("stretch", r"گردن|پشت ?میز|اداره", "گوش را آرام به سمتِ شانه ببرید و ۱۵ ثانیه نگه دارید.",
     "sits upright on a wooden stool, hands on his thighs, and tilts his head toward one shoulder, in a bright room with large windows", "neck"),
    ("stretch", r"بازو|دست", "یک آرنج را پشتِ سر ببرید و با دستِ دیگر ۲۰ ثانیه آرام نگهش دارید.",
     "stands with one elbow raised beside his head, that hand behind his neck, the other hand holding the raised elbow, in a bright gym", "triceps"),
    ("strength", r"پا|ران|باسن|اسکات", "اسکات: باسن را مثلِ نشستن روی صندلی عقب ببرید و ۱۰ بار تکرار کنید.",
     "does a bodyweight squat, feet flat, hips back, chest up, both arms straight in front of him, seen from the side, in a bright room", "squat"),
    ("strength", r"شکم|پلانک|کمر", "پلانک: روی ساعدها بمانید و بدن را ۲۰ ثانیه صاف نگه دارید.",
     "holds a forearm plank on a gym mat, his body in one straight line from head to heels, seen from the side, in a bright room", "plank"),
    ("strength", r"سینه|بازو|دست|شنا", "شنا: زانوها را روی زمین بگذارید و سینه را ۸ بار پایین ببرید.",
     "does a push-up on a gym mat with his knees on the floor and both hands under his shoulders, seen from the side", "kneepushup"),
    ("strength", r"باسن|لگن|کمر", "پل: به پشت بخوابید، زانوها را خم کنید و لگن را ۱۲ بار بالا ببرید.",
     "lies on his back on a gym mat, knees bent, feet flat on the floor and hips lifted, seen from the side, in a bright room", "bridge"),
    ("strength", r"پا|ران|زانو", "لانج: یک قدم عقب بروید و زانو را خم کنید؛ هر پا ۸ بار.",
     "does a lunge with one foot stepped back and both knees bent, torso upright, hands on his hips, seen from the side, in a bright room", "lunge"),
    ("strength", r"شکم|کمر|تعادل", "چهار دست‌وپا دست و پای مخالف را بلند کنید و ۵ ثانیه نگه دارید.",
     "is on one hand and one knee on a gym mat, other arm stretched forward, opposite leg stretched straight back, in a bright room", "birddog"),
    ("strength", r"ران|پا|دیوار", "به دیوار تکیه دهید، زانوها را خم کنید و ۲۰ ثانیه همان‌جا بمانید.",
     "sits against a plain white wall without any chair, back flat on the wall, knees bent at a right angle, hands on his thighs", "wallsit"),
    ("warmup", r"", "یک دقیقه درجا قدم بزنید و زانوها را تا نزدیکِ کمر بالا بیاورید.",
     "marches in place with one knee lifted to the height of his waist and both arms bent, seen from the side, in a bright gym", "march"),
    ("warmup", r"شانه|دست|بازو", "دست‌ها را از دو طرف باز کنید و ۲۰ ثانیه دایره‌های کوچک بزنید.",
     "stands with both arms stretched straight out to the sides at shoulder height, seen from the front, in a bright gym with large windows", "circles"),
    ("warmup", r"پا|لگن|دویدن", "دست به دیوار بگیرید و هر پا را ۱۰ بار آرام جلو و عقب ببرید.",
     "stands beside a white wall with one hand on it and swings one straight leg forward, in a bright gym", "legswing"),
    ("warmup", r"کمر|ستون فقرات", "چهار دست‌وپا بمانید و کمر را ۸ بار آرام گرد و صاف کنید.",
     "is on his hands and knees on a gym mat, back rounded up toward the ceiling, head down, seen from the side, in a bright room", "cat"),
    ("warmup", r"کمر|شکم", "پاها را ثابت نگه دارید و بالاتنه را ۱۰ بار به چپ و راست بچرخانید.",
     "stands with his feet apart and turns his upper body to one side, both arms bent in front of his chest, in a bright gym", "twist"),
)

_ASKED = re.compile(r"حرکت|کشش|نرمش|گرم ?کردن|سرد ?کردن|اسکات|پلانک|تمرین\w* (?:های )?(?:خانگی|کششی|قدرتی|بدون|بی)|stretch|warm[- ]?up|exercise", re.I)
#: سفارشِ بلند وقتی «حرکت می‌خواهد» که یادش بدهد یا چندتا بخواهد؛ داستانی که وسطش «گرم کردن» آمده حرکت نمی‌خواهد (۱۴۰۵/۱۰/۰۹: سه نرمش وسطِ داستان نشسته بود)
_TEACH = re.compile(r"(?:\d|[۰-۹]|(?<!\w)(?:یک|دو|سه|چهار|پنج|شش|هفت|هشت|ده|چند))\s*(?:تا\s*)?(?:حرکت|تمرین|کشش|نرمش)|آموزش|یاد ?(?:بد|می ?ده)|نشان (?:بد|می ?ده)|چطور|چگونه|بهترین (?:حرکت|تمرین|نرمش)|\b(?:how to|show|teach|\d+ (?:moves|exercises|stretches))\b", re.I)
STORY_WORDS = 16
#: این‌ها یا حرکت نمی‌خواهند یا به پزشک و مربی مربوط‌اند
_NOT = re.compile(r"اشتباه|باور|عادت|درد|آسیب|دیسک|جراحی|باردار|فیزیوتراپی|توان ?بخشی|کودک|نوزاد|\bpain|injur|mistake|habit", re.I)
_KINDS = (("warmup", re.compile(r"گرم ?کردن|warm[- ]?up", re.I)),
          ("stretch", re.compile(r"کشش|نرمش|سرد ?کردن|انعطاف|پشت ?میز|اداره|stretch", re.I)),
          ("strength", re.compile(r"قدرتی|خانگی|در خانه|بدون (?:وسیله|دستگاه|تجهیزات)|بی ?(?:وسیله|دستگاه)|اسکات|پلانک|عضله|شکم|بدن ?ساز|تمرین|exercise", re.I)))
#: «گرم کردنِ غذا» حرکتِ بدنی نیست
_BODY_FIELD = re.compile(r"ورزش|تمرین|بدن|باشگاه|فیتنس|تناسب|دویدن|یوگا|پیلاتس|مربی|sport|fitness|gym|workout|exercise", re.I)
_MARKS = re.compile("[\u064b-\u0655\u0670]")


def _plain(text) -> str:
    """متن بی اعراب و نیم‌فاصله، برای تطبیق. ورودی/خروجی: str."""
    return re.sub(r"\s+", " ", _MARKS.sub("", str(text or "")).replace("\u200c", " ")).strip()


#: این‌ها موقعیت‌اند، نه عضوِ بدن
_SETTING = ("پشت ?میز", "اداره", "نشستن", "دویدن")
_THING = r"(?:حرکت|تمرین|کشش|نرمش)"
_ONE = re.compile(rf"(?<!\w)(?:یک|تک|۱|1)\s*(?:تا\s*)?{_THING}")
_MANY = re.compile(rf"(?:[2-9]|[۲-۹]|(?<!\w)(?:دو|سه|چهار|پنج|شش|هفت|هشت|ده|چند))\s*(?:تا\s*)?{_THING}")


def _nearness(parts: str, text: str) -> tuple[int, int]:
    """این حرکت چقدر به سفارش می‌خورد؟ کوچک‌تر جلوتر: عضوِ نام‌برده (به ترتیبِ جایش در متن)، موقعیت («پشتِ میز»)، هیچ‌کدام."""
    words = [w for w in parts.split("|") if w]
    where = [f.start() for w in words if w not in _SETTING for f in [re.search(rf"(?<!\w)(?:{w})(?!\w)", text)] if f]
    if where:
        return 0, min(where)
    return (1, 0) if any(re.search(rf"(?<!\w)(?:{w})(?!\w)", text) for w in words if w in _SETTING) else (2, 0)


def for_objective(objective: str, count: int, field: str = "", seed: int = 0) -> list[Tip]:
    """حرکت‌های آماده برای سفارشی که حرکتِ بدنی می‌خواهد. ورودی: سفارش، چند تا، موضوعِ محصول، عددی که انتخاب را هر بار عوض می‌کند (شمارهٔ کار)؛ خروجی: list[Tip]؛ سفارشِ دیگر ⇒ []."""
    text = _plain(objective)
    if len(text.split()) > STORY_WORDS and not _TEACH.search(text):
        return []
    if not _ASKED.search(text) or _NOT.search(text) or not _BODY_FIELD.search(f"{text} {_plain(field)}"):
        return []
    kind = next((k for k, rx in _KINDS if rx.search(text)), "")
    rows = [m for m in MOVES if m[0] == kind]
    if not rows:
        return []
    start = int(seed or 0) % len(rows)
    rows = rows[start:] + rows[:start]
    # «گردن و شانه، برای کارمندِ پشتِ میز»: اول عضوِ نام‌برده به ترتیبِ گفته شدن، بعد حرکت‌های «پشتِ میز»، بعد بقیه
    rows = sorted(rows, key=lambda m: _nearness(m[1], text))
    if _ONE.search(text) and not _MANY.search(text):
        count = 1                                                 # «یک حرکتِ ساده»: بقیهٔ فیلم شروع و پایان است، نه حرکتِ دوم
    return [Tip(t, f"{_MAN} {p}, {_LOOK}", _motion_of_row(k, t, guide), True) for k, _parts, t, p, guide in rows[:max(1, count)]]


#: عکسِ راهنمای هر حرکت: آدمکِ سه‌بعدیِ خودمان در حالتِ درست. ساخت: `up3d-engine/tools/move_guides/make.py` در مخزنِ NMarketing (روی سیستمِ پردازش)
GUIDES = Path(__file__).with_name("move_guides")
#: عکسِ واقعی چقدر از راهنما دور می‌شود: در ۰٫۷ دستی که مچِ پا را گرفته بود روی کمر رفت (۱۴۰۵/۱۰/۰۶)؛ ۰٫۶ هم واقعی است و هم تن را نگه می‌دارد
GUIDE_DENOISE = 0.6


def _held(kind: str, text: str, guide: str) -> bool:
    """آیا این حرکت را باید چند ثانیه نگه داشت؟ ورودی: نوع، جملهٔ گفتنی، نامِ راهنما."""
    return ("ثانیه" in text and kind == "stretch") or guide in ("plank", "wallsit", "birddog")


def held(prompt: str) -> bool:
    """آیا تصویرِ این صحنه یکی از حرکت‌های «نگه دارید» است؟ (نگهبانِ ویدیو: ``guard_core.hold_flags``)."""
    guide = guide_for(prompt)
    return guide is not None and any(_held(kind, text, name) for kind, _parts, text, _picture, name in MOVES if name == guide.stem)


def guide_for(prompt: str) -> Path | None:
    """راهنمای تنِ همان حرکتی که تصویرِ صحنه می‌خواهد. ورودی: پرامپتِ تصویرِ صحنه؛ خروجی: مسیرِ عکس، یا None (صحنه حرکتِ این فهرست نیست یا کاربر تصویر را عوض کرده).

    چرا: مدلِ عکس کشش را از روی واژه درست نمی‌کشد (فیلمِ ۵۳ چغر: «مچِ پا را از پشت بگیرید» با دستِ آزاد، «دست جلوی سینه» با دستِ به سینه).
    تن از راهنما می‌آید و آدم، لباس و جا از پرامپت."""
    said = _plain(prompt).lower()
    for *_row, picture, name in MOVES:
        if picture.lower() in said:
            found = GUIDES / f"{name}.jpg"
            return found if found.exists() else None
    return None


def _motion_of_row(kind: str, text: str, guide: str) -> str:
    """دستورِ حرکتِ یک ردیفِ فهرست. ورودی: نوع، جمله، نامِ راهنما؛ خروجی: str."""
    return motion_for(guide, _held(kind, text, guide))


def motion_in(prompt: str) -> str:
    """دستورِ حرکتِ همان حرکتی که تصویرِ نما می‌خواهد، یا «». ورودی: پرامپتِ تصویرِ نما؛ خروجی: str.

    The motion prompt of the checked movement the picture asks for, or ""."""
    said = _plain(prompt).lower()
    return next((_motion_of_row(kind, text, name) for kind, _parts, text, picture, name in MOVES if picture.lower() in said), "")
