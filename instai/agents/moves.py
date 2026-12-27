"""حرکت‌های بدنیِ درست (کشش، گرم کردن، تمرینِ بی‌وسیله) با جملهٔ آمادهٔ گفتنی و تصویرِ همان حرکت.

مدلِ متن جهتِ حرکت‌ها را اشتباه می‌گفت («پشتِ ران را به سمتِ باسن بکشید») و تصویرِ نما هم حرکتِ دیگری بود. دستورِ بدنی چیزی نیست که مدل حدس بزند؛
پس قسمتِ «سه حرکتِ کششی» از این فهرستِ ثابت جواب می‌گیرد. برای درد، آسیب و بارداری حرکتی پیشنهاد نمی‌شود.

Correct body movements (stretches, warm-up, no-equipment exercise): one sayable Persian sentence each, with an English picture of that same movement. A model must
not guess physical instructions, so an episode that promises movements takes them from this fixed list. Nothing is offered for pain, injury or pregnancy.

استفاده: `instai.agents.roles` (نقشِ فیلم‌نامه‌نویس و استوری‌بوردنویس). آزمون: `tests/test_moves.py`.
SOURCE: همان فایلِ NMarketing `backend/services/ai/prompts/moves.py`؛ هر اصلاحی در یکی، در دیگری هم لازم است.
"""
import re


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


HOLD = "static camera with a very slow push-in, the man holds the position and breathes calmly"
REPEAT = "static camera, the man does this movement once, slowly and smoothly"
_LOOK = "soft natural light, documentary style, sharp focus, the whole body in the frame, no text, no letters, no logos"
_MAN = "An Iranian man in a gray t-shirt and long black training trousers"

#: (نوع، واژه‌هایی که همین حرکت را می‌خواهند، جمله، تصویر). هر جمله در پنج ثانیه گفته می‌شود
MOVES: tuple[tuple[str, str, str, str], ...] = (
    ("stretch", r"ران|همسترینگ|پا|دویدن", "روی زمین بنشینید، یک پا را صاف کنید و ۳۰ ثانیه آرام به جلو خم شوید.",
     "sits on a gym mat with one leg straight in front of him and the other knee bent, and leans forward with a long back toward the toes of the straight leg, in a bright tidy gym"),
    ("stretch", r"ران|زانو|پا|دویدن", "بایستید، مچِ یک پا را از پشت بگیرید و پاشنه را ۳۰ ثانیه به باسن نزدیک کنید.",
     "stands upright beside a wall with one hand on it, one knee bent, holding that ankle behind him close to his hip, both knees side by side, in a quiet park"),
    ("stretch", r"سینه|شانه|پشت ?میز|اداره", "ساعد را به چهارچوبِ در تکیه دهید و سینه را ۳۰ ثانیه آرام جلو بدهید.",
     "stands in an open wooden doorway with one forearm resting on the door frame at shoulder height and leans his chest gently forward, in a bright home"),
    ("stretch", r"شانه|کتف|پشت ?میز|اداره", "یک دست را جلوی سینه بیاورید و ۲۰ ثانیه با دستِ دیگر نگهش دارید.",
     "stands and holds one straight arm across his chest with the other arm, shoulders relaxed, beside a large window"),
    ("stretch", r"ساق|پا|دویدن", "دست‌ها را به دیوار بگذارید و پاشنهٔ پای عقب را ۳۰ ثانیه روی زمین نگه دارید.",
     "leans both hands on a wall, one leg stepped back and straight with its heel flat on the floor, the front knee slightly bent, in a bright corridor of a gym"),
    ("stretch", r"لگن|ران|پشت ?میز|اداره|نشستن", "یک زانو را روی زمین بگذارید و لگن را ۳۰ ثانیه آرام جلو بدهید.",
     "kneels on one knee on a mat with the other foot flat in front of him, torso upright, hips moved gently forward, in a sunny living room"),
    ("stretch", r"کمر|ستون فقرات", "روی پاشنه‌ها بنشینید، دست‌ها را جلو ببرید و ۳۰ ثانیه آرام نفس بکشید.",
     "sits back on his heels on a mat, folded forward with his forehead close to the floor and both arms stretched out in front of him, in a calm bright room"),
    ("stretch", r"گردن|پشت ?میز|اداره", "گوش را آرام به سمتِ شانه ببرید و ۱۵ ثانیه نگه دارید.",
     "sits upright on a chair with relaxed shoulders and tilts his head slowly toward one shoulder, beside a bright window"),
    ("stretch", r"بازو|دست", "یک آرنج را پشتِ سر ببرید و با دستِ دیگر ۲۰ ثانیه آرام نگهش دارید.",
     "stands with one elbow raised beside his head, the hand behind his neck, and gently holds that elbow with the other hand, in a bright tidy gym"),
    ("strength", r"پا|ران|باسن|اسکات", "اسکات: باسن را مثلِ نشستن روی صندلی عقب ببرید و ۱۰ بار تکرار کنید.",
     "does a bodyweight squat with his feet shoulder width apart, hips back, chest up and both arms straight in front of him, in a bright living room"),
    ("strength", r"شکم|پلانک|کمر", "پلانک: روی ساعدها بمانید و بدن را ۲۰ ثانیه صاف نگه دارید.",
     "holds a forearm plank on a mat, his body in one straight line from head to heels, seen from the side, in a bright living room"),
    ("strength", r"سینه|بازو|دست|شنا", "شنا: زانوها را روی زمین بگذارید و سینه را ۸ بار پایین ببرید.",
     "does a push-up on a mat with his knees on the floor and his hands under his shoulders, seen from the side, in a tidy bright room"),
    ("strength", r"باسن|لگن|کمر", "پل: به پشت بخوابید، زانوها را خم کنید و لگن را ۱۲ بار بالا ببرید.",
     "lies on his back on a mat with knees bent and feet flat on the floor and lifts his hips, making a straight line from shoulders to knees, seen from the side, in a tidy bright room"),
    ("strength", r"پا|ران|زانو", "لانج: یک قدم عقب بروید و زانو را خم کنید؛ هر پا ۸ بار.",
     "does a reverse lunge with one foot stepped back and both knees bent, torso upright, seen from the side, on a wooden floor in a bright room"),
    ("strength", r"شکم|کمر|تعادل", "چهار دست‌وپا دست و پای مخالف را بلند کنید و ۵ ثانیه نگه دارید.",
     "is on his hands and knees on a mat with one arm stretched forward and the opposite leg stretched back, back flat, seen from the side, in a bright room"),
    ("strength", r"ران|پا|دیوار", "به دیوار تکیه دهید، زانوها را خم کنید و ۲۰ ثانیه همان‌جا بمانید.",
     "sits against a plain wall without a chair, his back flat on the wall and his knees bent at a right angle, in a bright room"),
    ("warmup", r"", "یک دقیقه درجا قدم بزنید و زانوها را تا نزدیکِ کمر بالا بیاورید.",
     "marches in place and lifts one knee to the height of his waist, arms swinging, in a bright tidy gym"),
    ("warmup", r"شانه|دست|بازو", "دست‌ها را از دو طرف باز کنید و ۲۰ ثانیه دایره‌های کوچک بزنید.",
     "stands with both arms stretched out to the sides at shoulder height and makes small circles with them, in a bright tidy gym"),
    ("warmup", r"پا|لگن|دویدن", "دست به دیوار بگیرید و هر پا را ۱۰ بار آرام جلو و عقب ببرید.",
     "stands beside a wall with one hand on it and swings the outer leg gently forward, in a quiet park in the morning"),
    ("warmup", r"کمر|ستون فقرات", "چهار دست‌وپا بمانید و کمر را ۸ بار آرام گرد و صاف کنید.",
     "is on his hands and knees on a mat and rounds his back toward the ceiling, head down, seen from the side, in a bright room"),
    ("warmup", r"کمر|شکم", "پاها را ثابت نگه دارید و بالاتنه را ۱۰ بار به چپ و راست بچرخانید.",
     "stands with his feet shoulder width apart and turns his upper body calmly to one side, arms bent in front of his chest, in a bright tidy gym"),
)

_ASKED = re.compile(r"حرکت|کشش|نرمش|گرم ?کردن|سرد ?کردن|اسکات|پلانک|تمرین\w* (?:های )?(?:خانگی|کششی|قدرتی|بدون|بی)|stretch|warm[- ]?up|exercise", re.I)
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


def for_objective(objective: str, count: int, field: str = "", seed: int = 0) -> list[Tip]:
    """حرکت‌های آماده برای سفارشی که حرکتِ بدنی می‌خواهد. ورودی: سفارش، چند تا، موضوعِ محصول، عددی که انتخاب را هر بار عوض می‌کند (شمارهٔ کار)؛ خروجی: list[Tip]؛ سفارشِ دیگر ⇒ []."""
    text = _plain(objective)
    if not _ASKED.search(text) or _NOT.search(text) or not _BODY_FIELD.search(f"{text} {_plain(field)}"):
        return []
    kind = next((k for k, rx in _KINDS if rx.search(text)), "")
    rows = [m for m in MOVES if m[0] == kind]
    if not rows:
        return []
    start = int(seed or 0) % len(rows)
    rows = rows[start:] + rows[:start]
    asked = [m for m in rows if m[1] and re.search(rf"(?<!\w)(?:{m[1]})(?!\w)", text)]            # «برای گردن و شانه» ⇐ اول همان‌ها
    rows = asked + [m for m in rows if m not in asked]
    return [Tip(t, f"{_MAN} {p}, {_LOOK}", HOLD if " ثانیه" in t and k == "stretch" else REPEAT, True) for k, _parts, t, p in rows[:max(1, count)]]
