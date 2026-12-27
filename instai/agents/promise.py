"""«قولِ عنوان»: وقتی ایده یا هدف می‌گوید «سه عادت»، «۵ نکته» یا «3 tips»، خروجی باید تک‌تکِ آن‌ها را بگوید.

مدلِ متن اغلب به‌جای گفتنِ خودِ نکته‌ها از فروشگاه تعریف می‌کند (فیلم‌نامه و موشنِ چغر، ۱۴۰۵/۱۰/۰۵). این ماژول تعدادِ وعده‌داده‌شده را
از متن می‌خواند تا هم در پرامپت بیاید و هم جوابِ مدل با آن سنجیده شود.

The number of items a title promises ("three habits", «سه عادت»), so the script writer is held to it. Same module as NMarketing's
`services/ai/promise.py`; a fix in one belongs in the other.

استفاده: `instai.agents.roles.scriptwriter`.
"""
import re

_COUNT_WORDS = {"دو": 2, "سه": 3, "چهار": 4, "پنج": 5, "شش": 6, "هفت": 7, "هشت": 8, "ده": 10,
                "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7}
PROMISE = re.compile(
    r"(?<![\w])(\d{1,2}|" + "|".join(_COUNT_WORDS) + r")\s+(?:تا\s+)?"
    r"(?:کار(?!\w)|چیز(?!\w)|توصیه|فایده|باور|پرسش|سؤال|سوال|عادت|نکته|راه|روش|گام|قدم|مرحله|تمرین|حرکت|اشتباه|ترفند|دلیل|اصل|قانون|نشانه|پیشنهاد|ایده|خبر|مزیت|"
    r"tips?|habits?|steps?|ways?|mistakes?|reasons?|exercises?|ideas?|facts?|benefits?)", re.IGNORECASE)


#: فقط چیزِ آموختنی؛ «یک اشتباه» و «یک راه» در عنوانِ داستان هم می‌آید
_ONE = re.compile(r"(?<![\w])(?:یک|یه|one)\s+(?:small\s+|simple\s+)?(?:عادت|نکته|ترفند|توصیه|راهکار|تمرین|حرکت|habit|tip|trick|exercise)(?!s)", re.IGNORECASE)


def promises_one(text: str) -> bool:
    """سفارش دقیقاً «یک» چیز می‌خواهد («یک عادتِ کوچکِ صبح»)، نه چند تا؟ ورودی: هدف؛ خروجی: bool."""
    return bool(_ONE.search(str(text or ""))) and not promised_points(text)


def promised_points(text: str) -> int:
    """تعدادِ موردهایی که متن قولش را داده («سه عادتِ کوچک …» ⇒ 3). ورودی: هدف یا ایده؛ خروجی: عدد (۰ = قولی نیست)."""
    plain = str(text or "").translate(str.maketrans("۰۱۲۳۴۵۶۷۸۹", "0123456789"))
    found = PROMISE.search(plain)
    if not found:
        return 0
    raw = found.group(1).lower()
    return int(raw) if raw.isdigit() else _COUNT_WORDS.get(raw, 0)
