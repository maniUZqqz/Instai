"""خبرِ واقعیِ همان روز برای محتوای خبری: تیتر، خلاصه، تاریخ و نشانی از فیدِ رسمیِ خبرگزاری‌ها.

مسئله (۱۴۰۵/۱۰/۰۵، «خبرِ ورزشی» برای چغر): مدلِ متن خبر ندارد؛ یا خبر می‌ساخت یا «قالبِ خبریِ» خالی تحویل می‌داد. هیچ‌کدام قابلِ انتشار نیست.
راه: وقتی موضوع خبری است (`wants_news`) تازه‌ترین تیترهای همان حوزه از فیدِ عمومیِ خبرگزاری‌ها گرفته می‌شود (`latest`) و مدل فقط اجازه دارد از
همان‌ها بنویسد (`block`). نامِ منبع و نشانیِ خبر همراهِ خروجی می‌ماند تا صاحبِ فروشگاه پیش از انتشار بازش کند.

- فیدها برای خوانده‌شدن منتشر می‌شوند (RSS)؛ چیزی از صفحهٔ خبر کپی نمی‌کنیم، فقط تیتر و خلاصهٔ خودِ فید با نامِ منبع.
- خبرِ سیاسی، جنگ، مرگ و حادثه کنار گذاشته می‌شود: کسب‌وکار روی آن محتوا نمی‌سازد (`_SENSITIVE`).
- حوزهٔ تازه؟ یک ردیف به `TOPICS` بیفزایید: نامِ فارسی، واژه‌های نشانه، و فیدها.

استفاده در NM: `apps.ideabank.generator` (ایده بساز)، `apps.motion.ai` (موشن)، `apps.content.tasks` (کپشن و فیلم‌نامه). آزمون‌ها: `services.tests_news`.
همین فایل بی هیچ تغییری در InstAI هم هست (`instai/ideabank/news.py`)؛ برای همین به جنگو وابسته نیست. اصلاحِ یکی را در دیگری هم کپی کنید.
"""
from __future__ import annotations

import datetime as _dt
import html
import logging
import re
import time
from concurrent.futures import ThreadPoolExecutor
from email.utils import parsedate_to_datetime
from xml.etree import ElementTree

import requests

logger = logging.getLogger(__name__)

HEADERS = {"User-Agent": "Mozilla/5.0 (compatible; RSS reader)"}
TIMEOUT = 8
MAX_BYTES = 1_500_000
CACHE_S = 20 * 60
#: خبرِ کهنه‌تر از این «خبرِ روز» نیست
MAX_AGE_H = 72

_ISNA, _MEHR = "https://www.isna.ir/rss/tp/%d", "https://www.mehrnews.com/rss/tp/%d"
#: فیدی که از حوزه بزرگ‌تر است: فقط ردیفی که خودش واژهٔ حوزه را دارد پذیرفته می‌شود
ONLY = "#match"
#: حوزه ⇐ (نامِ فارسی، واژه‌های نشانه، ((منبع، نشانیِ فید)، …)). ترتیبِ فیدها = ترتیبِ اهمیت.
TOPICS: dict[str, tuple[str, str, tuple[tuple[str, str], ...]]] = {
    "fitness": ("تمرین و تناسبِ اندام", r"بدن ?ساز|فیتنس|باشگاه|تمرین|تناسب اندام|مربی|ورزشکار|پرورش اندام|عضله|یوگا|پیلاتس",
                (("ایسنا", _ISNA % 131), ("مهر", _MEHR % 58), ("ایسنا", _ISNA % 134), ("مهر", _MEHR % 113), ("مهر", _MEHR % 552))),
    "sport": ("ورزش", r"ورزش|فوتبال|والیبال|کشتی|لیگ|تیم ملی|المپیک|بسکتبال|فوتسال",
              (("ایسنا", _ISNA % 24), ("مهر", _MEHR % 9), ("ایرنا", "https://www.irna.ir/rss/tp/14"), ("ورزش سه", "https://www.varzesh3.com/rss/all"))),
    "agriculture": ("کشاورزی و آب", r"کشاورز|آبیاری|باغ|زراع|آب ?پاش|گلخانه|(?<!\w)دام(?!\w)|دامدار|مزرعه|مزارع|کم ?آبی|(?<!\w)خاک(?!\w)|محصولات زراعی|گندم|ذرت|غلات|نهاده|(?<!\w)کشت(?!\w)|محصول باغی",
                    (("مهر", _MEHR % 520), ("فودپرس", "https://www.foodpress.ir/rss" + ONLY), ("مهر", _MEHR % 46 + ONLY), ("ایسنا", _ISNA % 62 + ONLY), ("ایسنا", _ISNA % 34 + ONLY))),
    "health": ("سلامت و تغذیه", r"سلامت|تغذیه|رژیم|بهداشت|پوست|دارو|پزشک|مکمل|درمان|دندان",
               (("مهر", _MEHR % 552), ("مهر", _MEHR % 36), ("ایسنا", _ISNA % 50))),
    "tech": ("فناوری", r"فناوری|هوش مصنوعی|نرم ?افزار|موبایل|گوشی|لپ ?تاپ|اپلیکیشن|دیجیتال|استارتاپ|کامپیوتر",
             (("زومیت", "https://www.zoomit.ir/feed/"), ("مهر", _MEHR % 175), ("ایسنا", _ISNA % 535))),
    "economy": ("بازار و صنعت", r"بازار|صنعت|تولید|صادرات|واردات|قیمت|اقتصاد|تجارت|کارخانه|خودرو|مسکن|ساختمان",
                (("ایسنا", _ISNA % 74), ("مهر", _MEHR % 48), ("مهر", _MEHR % 772))),
    "culture": ("فرهنگ و سفر", r"کتاب|فیلم|سینما|موسیقی|هنر|گردشگری|سفر|صنایع دستی|فرهنگ",
                (("ایسنا", _ISNA % 110), ("ایسنا", _ISNA % 95), ("مهر", _MEHR % 37))),
    "family": ("خانواده و سبکِ زندگی", r"کودک|خانواده|مادر|نوزاد|سبک زندگی|مدرسه|دانش ?آموز",
               (("ایسنا", _ISNA % 53), ("ایسنا", _ISNA % 550), ("مهر", _MEHR % 65))),
}

#: خبری که یک کسب‌وکار نباید رویش محتوا بسازد
_SENSITIVE = re.compile(
    r"درگذشت|درگذشته|جان ?باخت|کشته|شهید|شهادت|رهبر|انقلاب|جنگ|حمله|موشک|ترور|قتل|تجاوز|خودکشی|اعدام|زندان|بازداشت|دستگیر|تحریم|"
    r"تصادف|واژگون|آتش ?سوزی|انفجار|سقوط|زلزله|سیل|مصدوم|مسموم|رئیس ?جمهور|وزیر خارجه|مجلس|نماینده|نظامی|سپاه(?!ان)|ارتش|اسرائیل|رژیم صهیونی|"
    r"آمریکا|غزه|فلسطین|حجاب|اعتراض|اعتصاب|شکنجه|دادگاه|شکایت|محروم|دوپینگ|رشوه|فساد|قاچاق|احتکار|گرانی|گران ?فروش|تورم|بورس|سهام|سهام ?دار|رمز ?ارز|بیت ?کوین|آتش ?بس|جراحات|مجروح|قیمت دلار|نرخ ارز|کلاه ?برداری|بدهی|اخراج|تعطیلی|ورشکست|بحران|بازیکن خارجی فراری|"
    # خبرِ دعوا و سیاست، هرقدر هم «مدال» در تیترش باشد («دو برادر با ۸ مدال در تبعیدِ خودخواسته»، فیلم‌نامهٔ ۴۵ چغر)
    r"تبعید|(?<!\w)مهاجر|پناهند|پناهجو|تغییر تابعیت|ترک (?:وطن|کشور|ایران)|فرار|سیاسی|سیاست|انتخابات|جنجال|درگیری|کتک|توهین|محکوم|متهم|اتهام|خشونت|آزار|تعرض|تبعیض|طلاق|اعتیاد|مواد ?مخدر|قمار|شرط ?بندی|استعفا|برکنار|افشا|ناپدید|قربانی|خودسوزی|تهدید به|تجمع")
#: خبرِ اداری و نقل‌وانتقال: برای خوانندهٔ یک صفحهٔ کسب‌وکار درسی ندارد (دورِ اولِ چغر، از «تصویبِ برنامهٔ IBSA» ایده ساخت) ⇐ فقط اگر چیزِ بهتری نباشد
_DULL = re.compile(
    r"انتصاب|منصوب|مجمع|هیات|هیئت|دبیر ?کل|دبیر فدراسیون|بودجه|تفاهم ?نامه|جلسه|نشست|دیدار با|بازدید|مشاور|سرپرست|رئیس فدراسیون|رییس|رئیس|معاون|مدیر ?کل|مدیرعامل|"
    r"قرارداد|بیمه (?:ی )?اجتماعی|یارانه|کالابرگ|مستمری|تنظیم بازار|نرخ (?:مصوب|جدید|روز)|میدان(?:های)? (?:میوه|تره)|هزار تومانی|میلیونی|ترانزیت|کامیون|کشف و ضبط|نقل ?و ?انتقال|جذب|تمدید|دستیار|شایعه|جدایی|لایحه|آیین ?نامه|تصویب|عکس\)|\(عکس|فیلم\)|\(فیلم|ویدئو|زمان پخش|برنامه مسابقات|پخش زنده|بلیت")
#: خبرِ پزشکی و بیماری: برای کسب‌وکارِ غیرِ سلامت نه ربط دارد نه امن است (کپشنِ بدن‌سازیِ چغر، ۱۲/۲۶: «بارداری کالری‌سوزی را زیاد می‌کند؛ پس…»)
_MEDICAL = re.compile(
    r"باردار|زایمان|شیردهی|نوزاد|یائسگی|قاعدگی|ناباروری|سرطان|تومور|دیابت|تیروئید|بیمار|سندرم|سندروم|واکسن|ویروس|آنفلوآنزا|آنفلوانزا|کرونا|عفونت|دارو|قرص|جراحی|"
    r"فشار ?خون|کلسترول|سکته|قلبی|کبد|کلیه|آلزایمر|پارکینسون|افسردگی|صرع|تشنج|آلرژی|حساسیت غذایی|علائم|تشخیص زود|مسمومیت|آمپول|سرم")
#: خبری که از آن درسِ عملی درمی‌آید: نتیجه، رکورد، پژوهش، روش
_USEFUL = re.compile(
    r"قهرمان|رکورد|مدال|طلا|پیروز|شکست ناپذیر|برترین|آماده ?سازی|آمادگی|تمرین|تغذیه|پژوهش|تحقیق|مطالعه|محققان|پژوهشگر|نشان می ?دهد|روش|راه ?کار|راهکار|نکته|فواید|"
    r"آبیاری|(?<!\w)کشت(?!\w)|برداشت محصول|کاهش|افزایش|پیشگیری|توصیه|متخصص|هشدار|آموزش|بهره ?وری|صرفه ?جویی|عادت|خواب|پیاده ?روی|عملکرد")
#: تیترِ خبر چیزی را می‌گوید که رخ داده: یا فعل دارد یا نامِ رویداد. «بمب‌های نقل‌وانتقالاتیِ تاریخِ لیگ» و «رازِ محبوبیت چیست؟» خبر نیست
_EVENT = re.compile(
    r"(?<!\w)(?:شد|شدند|کرد|کردند|رسید|رسیدند|رفت|رفتند|گرفت|گرفتند|داد|دادند|زد|زدند|برد|بردند|باخت|ماند|ماندند|آمد|یافت|یافتند|ساخت|شکست|گذاشت|برگزید|درخشید|است|نیست|"
    r"می ?شود|می ?شوند|می ?کند|می ?کنند|می ?دهد|می ?رود|می ?گیرد|دارد|دارند|خواهد|قهرمانی|قهرمان|پیروزی|برد|صعود|کسب|رکورد|مدال|طلا|نقره|برنز|آغاز|پایان|برگزاری|افزایش|کاهش|"
    r"رشد|کشف|راه ?اندازی|رونمایی|توصیه|هشدار|نتیجه|نتایج)(?:ی|ها|های)?(?!\w)")
#: «ملی‌پوشِ سه‌گانه: برای قهرمانی آمده‌ایم»: نقلِ حرفِ کسی است؛ رویداد جلوتر از آن می‌آید
_QUOTE = re.compile(r"^[^؛/|:]{3,45}:\s")
#: خبرِ خودِ ایران برای خوانندهٔ فارسی‌زبان نزدیک‌تر است از انتقالِ بازیکن در اروپا
_HOME = re.compile(r"(?<!\w)(?:ایران|ایرانی|ملی ?پوش(?:ان)?|تیم ملی|کشورمان)(?!\w)")
_WORD = re.compile(r"[\w]{3,}")
_STOP = set("برای های این آن که است می شود کند شد یک دو سه روز خبر اخبار خبری درس نکته قالب تیتر محتوا پست ریلز ایده فروشگاه".split())
#: واژه‌هایی که در هر تیترِ ورزشی و هر ایده هست و «ربط» را ثابت نمی‌کند
_COMMON = set("ورزش ورزشی ورزشکار ورزشکاران باشگاه تمرین برنامه جدید ایران ایرانی تیم سال امروز دیگر همه شده کرده کردن شدن دارد است بود خواهد باید".split())
_NEWS = re.compile(r"(?<!\w)(?:خبر|خبرها|خبرهای|اخبار|خبری|تیتر روز|news)(?!\w)", re.IGNORECASE)
_NOT_NEWS = re.compile(r"خبر(?:های)? (?:ساختگی|دروغ|جعلی)[^.؛;\n]*", re.IGNORECASE)


def plain(text) -> str:
    """متنِ یکدست برای مقایسه: بی‌اعراب، نیم‌فاصله ⇒ فاصله، ی/ک فارسی. ورودی/خروجی: str."""
    t = re.sub(r"[\u064B-\u0652\u0670]", "", str(text or "")).replace("\u200c", " ").replace("ي", "ی").replace("ك", "ک")
    return re.sub(r"\s+", " ", t).strip()


def wants_news(*texts) -> bool:
    """آیا کاربر محتوای خبری خواسته («خبرِ ورزشیِ روز»)؟ «خبرِ ساختگی ننویس» به‌تنهایی خواستنِ خبر نیست.
    ایده‌ای که خبرش را همراه دارد («(خبر: ایسنا، ۵ دی)») هم خبرِ تازه نمی‌خواهد؛ وگرنه کپشن از خبرِ دیگری می‌نوشت."""
    if any("(خبر:" in str(t or "") for t in texts):
        return False
    return bool(_NEWS.search(_NOT_NEWS.sub(" ", plain(" ".join(str(t or "") for t in texts)))))


def words_of(text) -> set[str]:
    """واژه‌های معنادارِ متن برای سنجشِ ربط (بی واژه‌های عمومی). ورودی: str؛ خروجی: مجموعه."""
    return {w for w in _WORD.findall(plain(text)) if len(w) > 3} - _STOP - _COMMON


def related(text: str, row: dict) -> bool:
    """آیا متن واقعاً از همین خبر می‌گوید؟ دست‌کم دو واژهٔ معنادارِ تیترِ خبر (یا یکی، وقتی تیتر کوتاه است) باید در متن باشد.
    مدل گاهی شمارهٔ یک خبر را زیرِ ایده‌ای می‌گذاشت که ربطی به آن نداشت؛ منبعِ بی‌ربط از بی‌منبعی بدتر است."""
    title = words_of(row.get("title"))
    here = plain(text)
    hits = {w for w in title if w in here}
    return len(hits) >= (2 if len(title) >= 4 else 1)


def told(text: str, rows: list[dict]) -> dict | None:
    """متن کدام خبر را می‌گوید؟ ورودی: متن، ردیف‌ها؛ خروجی: نزدیک‌ترین ردیف یا None (متن هیچ خبری نگفته).

    نزدیک‌ترین، نه نخستین: خبرِ والیبالِ «مهر» فقط به‌خاطرِ واژهٔ «تاریخ» به خبرِ دیگری از «ایسنا» نسبت داده شد و زیرِ متن دو منبع آمد."""
    here = plain(text)
    tokens = set(re.findall(r"\w+", here))
    near = lambda r: (len(words_of(r.get("title")) & tokens), len(words_of(r.get("summary")) & tokens), plain(r.get("publisher")) in here)      # noqa: E731
    hits = [(near(r), -i, r) for i, r in enumerate(rows or []) if related(text, r)]
    best = max(hits, key=lambda h: (h[0][0] * 2 + h[0][1] + 2 * h[0][2], h[1]), default=None)
    return best[2] if best else None


_SAID_SOURCE = re.compile(r"[ \t]*[(（]?\s*منبع(?:ِ خبر)?\s*[:：]\s*[^\n.()،؛]{2,25}(?:،\s*[۰-۹0-9]{1,2}\s+\w{2,8})?\s*[)）]?\.?")


def with_source(text: str, row: dict) -> str:
    """متنِ خبر با یک منبع، همان منبعِ درست: نامِ منبعِ اشتباه عوض می‌شود و اگر هیچ نبود، زیرِ متن می‌آید. ورودی: متن، ردیف؛ خروجی: متن."""
    named = [m for m in _SAID_SOURCE.findall(text or "")]
    if plain(row.get("publisher")) in plain(text) and len(named) <= 1:
        return text
    bare = _SAID_SOURCE.sub("", text or "").rstrip()
    return bare if plain(row.get("publisher")) in plain(bare) else f"{bare}\n(منبع: {credit(row)})"


_URGENT = re.compile(r"^[\W_]*(?:خبر|اخبار)\s+فوری\s*[:：!؛،\-–—]*\s*")


def not_urgent(text: str) -> str:
    """«خبر فوری:» را از آغازِ متن برمی‌دارد؛ خبرِ دیروز فوری نیست و خواننده را بی‌اعتماد می‌کند. ورودی/خروجی: متن."""
    return _URGENT.sub("", text or "")


#: تکه‌ای که با حرفِ اضافه آغاز می‌شود («با پیروزی برابر هند در فینال») روتیتر است، مگر خودش فعل داشته باشد
_KICKER = re.compile(r"^(?:با|در|پس از|بعد از|به ?دنبال|هم ?زمان با|در پی|به گزارش|برای)\s")
_TOLD = re.compile(r"(?<!\w)(?:شد|شدند|کرد|کردند|رسید|رسیدند|رفت|رفتند|گرفت|گرفتند|داد|دادند|زد|زدند|برد|بردند|باخت|ماند|آمد|یافت|شکست|است|می ?شود|می ?کند|می ?دهد|می ?رود|دارد|دارند)[.!]?$")


def lead(row: dict) -> str:
    """یک خطِ آمادهٔ انتشار از خبر: «تیتر» و منبعش. برای وقتی که مدل خبر را از قلم انداخته. ورودی: ردیف؛ خروجی: str."""
    return f"{headline(row)}\n(منبع: {credit(row)})"


def headline(row: dict) -> str:
    """یک تیترِ کوتاه و کامل از تیترِ فید («روتیتر/ تیترِ اصلی» ⇒ تکهٔ گویاتر). ورودی: ردیفِ خبر؛ خروجی: str."""
    parts = [re.sub(r"\((?:عکس|فیلم|ویدئو|ویدیو)\)|\+ ?(?:عکس|فیلم|ویدئو)", "", p).strip(" -–|") for p in re.split(r"[/|]", str(row.get("title") or ""))]
    whole = []                                             # «روتیتر؛ / تیترِ اصلی»: روتیتر به‌تنهایی نمی‌گوید چه شد؛ به تیتر می‌چسبد یا کنار می‌رود
    for p in parts:
        if whole and re.search(r"[؛:،]$", whole[-1]):
            kicker = whole.pop()
            whole.append(f"{kicker} {p}" if len(kicker) + len(p) <= 105 else p)
        else:
            whole.append(p)
    good = [re.sub(r"[\s؛:،]+$", "", p) for p in whole if len(p.split()) >= 4] or [str(row.get("title") or "")]
    return max(good, key=lambda p: (not _KICKER.search(plain(p)) or bool(_TOLD.search(plain(p))), bool(_USEFUL.search(plain(p))), len(p) <= 90, len(p)))[:140]


def topics_of(text: str) -> list[str]:
    """حوزه‌های خبریِ متن، از پرنشانه‌ترین. ورودی: موضوع + معرفیِ فروشگاه؛ خروجی: کلیدهای TOPICS (حداکثر ۲)."""
    t = plain(text)
    hits = {k: len(set(re.findall(rx, t))) for k, (_fa, rx, _f) in TOPICS.items()}
    return [k for k in sorted(hits, key=lambda k: -hits[k]) if hits[k]][:2]


def _when(raw: str) -> _dt.datetime | None:
    """زمانِ خبر (RFC 822 یا ISO؛ بی‌منطقه = UTC). ناخوانا ⇒ None."""
    raw = (raw or "").strip()
    for read in (parsedate_to_datetime, lambda s: _dt.datetime.fromisoformat(s.replace("Z", "+00:00"))):
        try:
            when = read(raw)
        except (TypeError, ValueError, IndexError):
            continue
        if when is not None:
            return when if when.tzinfo else when.replace(tzinfo=_dt.timezone.utc)
    return None


def _strip(text: str) -> str:
    """متنِ ساده از HTML ِ فید. ورودی/خروجی: str."""
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", html.unescape(text or "")))).strip()


def parse(content: bytes, publisher: str) -> list[dict]:
    """ردیف‌های یک فید. ورودی: XML، نامِ منبع؛ خروجی: [{title, summary, url, publisher, published(ISO), section}]."""
    out = []
    for item in ElementTree.fromstring(content).iter("item"):
        when = _when(item.findtext("pubDate") or "")
        title, url = _strip(item.findtext("title")), (item.findtext("link") or "").strip()
        if not title or when is None or not url.startswith("http"):
            continue
        out.append({"title": title[:180], "summary": _strip(item.findtext("description"))[:260], "url": url, "publisher": publisher,
                    "published": when.isoformat(), "section": _strip(item.findtext("category"))[:80]})
    return out


#: نشانیِ فید ⇐ (اعتبار تا، ردیف‌ها)؛ حافظهٔ همین پروسه
_KEPT: dict[str, tuple[float, list[dict]]] = {}


def _fetch(feed: tuple[str, str]) -> list[dict]:
    """یک فید با حافظهٔ ۲۰دقیقه‌ای. خطا ⇒ فهرستِ خالی (خبر نبودن نباید ایده‌سازی را بیندازد)."""
    publisher, url = feed[0], feed[1].split("#")[0]
    until, rows = _KEPT.get(url, (0.0, []))
    if time.monotonic() < until:
        return rows
    try:
        with requests.get(url, headers=HEADERS, timeout=TIMEOUT, stream=True) as r:
            r.raise_for_status()
            rows = parse(r.raw.read(MAX_BYTES, decode_content=True), publisher)
        _KEPT[url] = (time.monotonic() + CACHE_S, rows)
        return rows
    except Exception as exc:  # noqa: BLE001 — شبکه یا فیدِ خراب
        logger.info("news: %s failed (%s)", url, exc)
        _KEPT[url] = (time.monotonic() + 120, [])
        return []


def latest(topic: str, about: str = "", *, limit: int = 8, now: _dt.datetime | None = None, fetch=None) -> list[dict]:
    """تازه‌ترین خبرهای قابلِ‌استفادهٔ حوزهٔ موضوع. ورودی: موضوع، معرفیِ فروشگاه (وقتی موضوع حوزه ندارد)؛ خروجی: ردیف‌ها با age_h، بهترین اول."""
    keys = topics_of(topic) or topics_of(about)
    if not keys:
        return []
    now = now or _dt.datetime.now(_dt.timezone.utc)
    feeds = [(rank, f, TOPICS[key][1]) for rank, key in enumerate(keys) for f in TOPICS[key][2]]
    with ThreadPoolExecutor(max_workers=5) as pool:
        got = list(pool.map(fetch or _fetch, [f for _r, f, _w in feeds]))
    want = set(_WORD.findall(plain(topic))) - _STOP
    rows, seen = [], set()
    for (rank, feed, words), items in zip(feeds, got):
        for x in items:
            text = plain(f"{x['title']} {x['summary']}")
            age = (now - _dt.datetime.fromisoformat(x["published"])).total_seconds() / 3600
            k = plain(x["title"])
            if k in seen or not -3 <= age <= MAX_AGE_H or _SENSITIVE.search(text) or len(k.split()) < 4:
                continue
            on_topic = bool(re.search(words, text))
            if feed[1].endswith(ONLY) and not re.search(words, k):          # واژهٔ حوزه باید در تیتر باشد: خبرِ «ترانزیتِ کامیون» در خلاصه‌اش «محصولات کشاورزی» داشت
                continue
            seen.add(k)
            hit = len(want & set(_WORD.findall(text)))
            medical = keys[0] != "health" and bool(_MEDICAL.search(text)) and not _MEDICAL.search(plain(topic))
            rows.append({**x, "age_h": round(max(age, 0), 1), "_s": hit * 2 + on_topic * 2 - rank * 2 - age / 24 + worth(text) - 6 * medical - (0 if _EVENT.search(k) else 5) - (3 if "؟" in x["title"] else 0) - (2 if _QUOTE.search(x["title"]) else 0), "_dull": medical or bool(_DULL.search(text))})
    rows.sort(key=lambda x: -x["_s"])
    good = [x for x in rows if not x["_dull"]]             # خبرِ اداری و قیمتِ روز فقط وقتی می‌آید که دو خبرِ به‌دردبخور هم نباشد (ایدهٔ «گوجهٔ نیم‌میلیونی» برای آبپاش)
    rows = good if len(good) >= 2 else (good + [x for x in rows if x["_dull"]])[:2]
    out, per = [], {}
    for x in rows:                                         # بیش از نیمی از فهرست از یک منبع نباشد
        if per.get(x["publisher"], 0) >= max(2, limit // 2 + 1):
            continue
        per[x["publisher"]] = per.get(x["publisher"], 0) + 1
        x.pop("_s"), x.pop("_dull")
        out.append(x)
        if len(out) >= limit:
            break
    return out


def worth(text: str) -> float:
    """ارزشِ خبر برای محتوای یک کسب‌وکار: نتیجه و پژوهش و روش بالا، خبرِ اداری و نقل‌وانتقال پایین. ورودی: متنِ خبر؛ خروجی: امتیاز."""
    t = plain(text)
    return min(2, len(set(_USEFUL.findall(t)))) * 1.5 + (1.5 if _HOME.search(t) else 0) - (5 if _DULL.search(t) else 0)


MONTHS_FA = ("فروردین", "اردیبهشت", "خرداد", "تیر", "مرداد", "شهریور", "مهر", "آبان", "آذر", "دی", "بهمن", "اسفند")


def day_fa(published: str) -> str:
    """روزِ خبر به شمسی و وقتِ تهران: «۵ دی». ناخوانا ⇒ ''."""
    when = _when(published)
    if when is None:
        return ""
    d = (when + _dt.timedelta(hours=3, minutes=30)).date()                     # ایران ساعتِ تابستانی ندارد
    # نوروز ۲۱ مارس است، جز سال‌های بخش‌پذیر بر ۴ و، از ۲۰۲۹، سالِ پس از آن‌ها (۲۰ مارس)؛ تا ۲۰۶۱ درست است (آزمون: برابر با fa_datetime)
    start = lambda y: _dt.date(y, 3, 20 if y % 4 == 0 or (y % 4 == 1 and y >= 2029) else 21)      # noqa: E731
    year = d.year if d >= start(d.year) else d.year - 1
    n = (d - start(year)).days
    month, day = (n // 31, n % 31) if n < 186 else (6 + (n - 186) // 30, (n - 186) % 30)
    return f"{str(day + 1).translate(str.maketrans('0123456789', '۰۱۲۳۴۵۶۷۸۹'))} {MONTHS_FA[min(month, 11)]}"


def credit(row: dict) -> str:
    """نامِ منبع و روز برای زیرِ محتوا: «ایسنا، ۵ دی»."""
    return "، ".join(x for x in (row.get("publisher"), day_fa(row.get("published") or "")) if x)


def block(rows: list[dict]) -> str:
    """بخشِ خبرهای واقعی در پرامپت. ورودی: خروجیِ latest؛ خروجی: متن (خالی اگر خبری نیست)."""
    if not rows:
        return ""
    lines = [f"[{i}] «{x['title']}»" + (f" — {x['summary']}" if x["summary"] and plain(x["summary"]) != plain(x["title"]) else "") + f" ({credit(x)})"
             for i, x in enumerate(rows, 1)]
    return ("REAL NEWS of the last days, from Persian news agencies. This is the ONLY news you may use; copy names and numbers exactly and add no fact:\n"
            + "\n".join(lines) + "\n")


def rows_for(objective: str, about: str = "", *, find=None) -> list[dict]:
    """خبرهای واقعی برای این هدف؛ هدفِ غیرخبری ⇒ []. ورودی: هدف، معرفیِ فروشگاه؛ خروجی: ردیف‌ها، بهترین اول."""
    return (find or latest)(objective, about, limit=6) if wants_news(objective) else []


#: تصویرِ صحنهٔ خبر در فیلم: خودِ آن رشته، نه بندِ کفش و نه چهرهٔ ساختگیِ آدمِ نام‌برده
PICTURE_NOTE = ("\nThe scene that tells the news pictures the sport or subject of that news itself (its hall, court, pitch, ball or equipment, or anonymous athletes seen from "
                "behind), never the named person or team, no flags and no emblems.")


#: رشته یا موضوعِ خبر ⇐ (نشانه در تیتر، نشانه‌ای که اگر مدل خودش کشیده کافی است، صحنهٔ انگلیسی). ورزشکارِ ساختگی از پشت و بی‌نشان است
_SCENES = tuple((re.compile(fa), re.compile(en, re.I), picture) for fa, en, picture in (
    (r"اسنوکر|بیلیارد|پاکت ?بیلیارد", r"snooker|billiard", "A snooker table with green cloth under a warm hanging lamp, coloured balls and a cue resting on the edge"),
    (r"هاکی", r"hockey", "An empty ice hockey rink under bright lights, a stick and a puck on the clean ice"),
    (r"اسکیت|رولر", r"skat", "An empty smooth skating track in the morning light, a pair of skates and a helmet beside it"),
    (r"کمانداری|تیر ?و ?کمان|با کمان|کمان ?دار", r"archer|bow\b", "An archery range in the morning, a round target in the distance, a bow on a stand"),
    (r"تیرانداز", r"target|shooting range", "A clean indoor shooting sports range with paper targets far away under bright light, nobody there"),
    (r"شمشیرباز", r"fencing", "Two fencers in white uniforms and masks on a long fencing strip in a bright hall, seen from the side"),
    (r"بوکس|مویتای|رزمی|موی ?تای|کونگ ?فو", r"boxing|\bring\b", "An empty boxing ring under a single bright lamp, a pair of gloves hanging on the ropes"),
    (r"سنگ ?نورد|صعودهای ورزشی|دیواره ?نورد", r"climb", "An indoor climbing wall with colourful holds and hanging ropes, bright daylight"),
    (r"گلف", r"golf", "A golf ball beside the hole on a green course in the morning light"),
    (r"والیبال", r"volleyball", "A bright indoor volleyball hall, a volleyball high above the net, players in plain uniforms seen from behind"),
    (r"فوتسال", r"futsal", "An indoor futsal court under bright lights, a ball beside the center line, the empty stands behind it"),
    (r"بسکتبال", r"basketball", "An indoor basketball court with a polished wooden floor, a basketball in the air near the hoop"),
    (r"هندبال", r"handball", "An indoor handball court under bright lights, a handball on the floor in front of the goal"),
    (r"کشتی(?! ?(?:باری|نفتکش|تجاری|مسافر|های))|کشتی ?گیر", r"wrestl", "An empty round wrestling mat in a large sports hall under bright lights, a whistle and a towel on its edge"),
    (r"وزنه ?بردار", r"barbell|weightlift", "A loaded barbell on a weightlifting platform in a bright hall, chalk dust in the air"),
    (r"تکواندو|کاراته|جودو|ووشو", r"tatami|martial|karate|taekwondo|judo", "A clean training mat in a martial arts hall, athletes in white uniforms standing in a row, seen from behind"),
    (r"سه ?گانه|ترای ?اتلون|ترایاتلون", r"triathlon", "A row of racing bicycles beside a blue lake in the morning, running shoes and swimming goggles on the ground next to them"),
    (r"دوومیدانی|ماراتن|دونده|دو میدانی", r"\btrack\b|marathon", "A red running track in a stadium in the morning, runners in plain t-shirts and long trousers seen from behind"),
    (r"دوچرخه", r"cycl|bicycle", "Cyclists with helmets riding on a mountain road in the morning, seen from behind"),
    (r"(?<!\w)شنا(?:ی|گر\w*)?(?!\w)|واترپلو|شیرجه", r"pool", "An empty swimming pool with blue lanes under bright hall lights, calm water"),
    (r"قایقران|روئینگ|کانو(?!ن)|دراگون", r"rowing|kayak|canoe", "Rowing boats on a calm lake at sunrise, light mist above the water"),
    (r"ژیمناستیک", r"gymnastic", "A pommel horse and rings in an empty gymnastics hall, bright daylight"),
    (r"تنیس روی میز|پینگ ?پنگ", r"table tennis|ping", "A table tennis table in a bright hall, a white ball in the air above the net"),
    (r"تنیس", r"tennis", "A tennis court in the morning light, a yellow ball bouncing near the net"),
    (r"بدمینتون", r"badminton", "An indoor badminton court, a shuttlecock in the air above the net"),
    (r"کوهنورد|صعود به قله|هیمالیا", r"mountain", "Mountaineers with backpacks and warm jackets walking on a snowy ridge at sunrise, seen from behind"),
    (r"اسکی", r"\bski", "A snowy ski slope in the morning sun with fresh tracks, mountains behind it"),
    (r"سوارکار|اسب ?دوانی", r"horse", "A brown horse running in a riding arena, dust in the golden light"),
    (r"شطرنج", r"chess", "A wooden chess board in the middle of a game, soft window light"),
    (r"بدن ?ساز|پرورش اندام|فیتنس|باشگاه بدن", r"dumbbell|barbell|\bgym", "Rows of dumbbells and a bench in a bright modern gym, morning light"),
    (r"فوتبال|لیگ قهرمانان|جام جهانی|پرسپولیس|(?<!\w)استقلال (?:تهران|خوزستان)|تراکتور", r"football|soccer|\bpitch", "A football on the green grass of a floodlit pitch at dusk, the goal and the empty stands behind it"),
    (r"گندم|جو(?!\w)|غلات", r"wheat|grain", "A golden wheat field moving in a light wind, late afternoon sun"),
    (r"گلخانه", r"greenhouse", "Rows of green plants inside a bright greenhouse, soft daylight"),
    (r"(?<!\w)باغ|درخت|محصولات باغی|سیب|پسته|انار|مرکبات", r"orchard|garden|tree", "An orchard with rows of fruit trees in the morning light, green leaves close to the camera"),
    (r"(?<!\w)دام(?!\w)|دامدار|گاو|گوسفند", r"cattle|sheep|cow", "Sheep grazing in a green meadow in the morning light"),
    (r"آبیاری|کم ?آبی|خشکسالی|منابع آب|چاه", r"irrigat|water", "Water running through a small channel beside a green crop field in the morning light"),
    (r"کشاورز|زراع|مزرعه|مزارع|(?<!\w)کشت(?!\w)|محصولات زمستان|بذر|ذرت|برنج", r"field|farm", "A wide green crop field with straight rows in the morning light"),
    (r"مدال", r"medal", "A plain gold medal with a blue ribbon on a wooden bench in a bright sports hall, shallow depth of field"),
    # رشته معلوم نیست: زمینِ فوتبال نشان داده نمی‌شود، چون خبر شاید از رشتهٔ دیگری باشد
    (r"ورزش|المپیک|پارالمپیک|تیم ملی|لیگ|قهرمان", r"stadium|arena|sports hall|athlete", "A large indoor sports arena seen from the stands, bright lights over an empty polished floor, calm before the event"),
))


def picture_of(row: dict, drawn: str = "") -> str:
    """صحنهٔ انگلیسیِ یک خبر از رشته یا موضوعِ خودش. ورودی: ردیفِ خبر، صحنه‌ای که مدل نوشته؛ خروجی: پرامپت، یا '' اگر صحنهٔ مدل همان موضوع را دارد یا موضوع شناخته نشد.

    فیلمِ خبرِ والیبال بستنِ بندِ کفش را نشان می‌داد (فیلم‌نامهٔ ۳۵ چغر، ۱۴۰۵/۱۰/۰۶)."""
    for text, times in ((plain(row.get("title")), 1), (plain(row.get("summary")), 2)):       # یک «درخت» در خلاصهٔ خبرِ آلودگیِ هوا، خبر را باغی نمی‌کند
        for fa, en, picture in _SCENES:
            if len(fa.findall(text)) >= times:
                return "" if en.search(drawn or "") else f"{picture}, wide cinematic shot, true-to-life colours, sharp focus, no flags, no emblems, no text, no letters, no logos"
    return ""


def brief(objective: str, about: str = "", *, find=None, rows: list[dict] | None = None) -> str:
    """هدفِ کپشن یا فیلم‌نامه با خبرهای واقعی (فقط اگر خبری خواسته شده). ورودی: هدف، معرفیِ فروشگاه، ردیف‌های آماده؛ خروجی: متن برای پرامپت."""
    rows = rows_for(objective, about, find=find) if rows is None else rows
    if not rows:
        return objective
    ready = next((r["story"] for r in rows if r.get("story")), "")
    if ready:                                              # متنِ همین خبر نوشته و سنجیده شده؛ بقیهٔ کپشن (متنِ بلند، هشتگ، دعوت) باید از همان بگوید
        return (f"{objective}\n{block(rows)}READY MEDIUM TEXT, already checked:\n«{ready}»\nUse it as the medium text. Write the short line, the long text, the hashtags "
                "and the CTA about this same event and this same lesson. Do not claim any link between the shop and the news.")
    return (f"{objective}\n{block(rows)}Choose the ONE item that suits this audience best, say what happened only from that item, name its source in the text "
            "(«منبع: ایسنا»), then give the practical lesson for this audience. Do not claim any link between the shop and the news.")
