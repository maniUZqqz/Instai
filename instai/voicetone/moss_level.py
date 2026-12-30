"""ترازِ روشنیِ خروجیِ MOSS: روشنیِ خامِ هر اجرا را به «روشنیِ معمولِ همان جمله» نزدیک می‌کند تا لحن روی پایهٔ ثابت بنشیند
(`expected_tilt`، `level_db`).

Why (مجموعهٔ دومِ اندازه‌گیری روی گرهٔ ۴۲، ۱۲/۲۲): the brightness of a raw MOSS take (energy above 3 kHz against below it) jumps by about 2 dB from
one take to the next, mostly codec hiss at 9-12 kHz, while a gentle tone («گرم») asks for 1-2 dB. A shelf applied relative to THIS take therefore left some
«warm» takes brighter than a neutral one. The typical brightness of a sentence depends on its letters (سین/شین/ز… are bright), so it can be predicted
from the text; the post-processing first moves the take most of the way to that value and then applies the tone. Only the 4 kHz shelf is touched, never more
than `MAX_DB`, and only for toned speech of MOSS. No model, no network, no state.
"""
from __future__ import annotations

import math
import re

#: ثابت‌های برازش‌شده روی اجراهای واقعیِ خنثی (tilt = 10·log10(BASE + PER_SIBILANT × سهمِ حرف‌های سایشی))؛ جدول در مستنداتِ لحنِ صدا (docs/BENCHMARKS.md)
BASE = 0.004
PER_SIBILANT = 0.19
#: چه سهمی از فاصلهٔ «این اجرا تا مقدارِ معمول» جبران شود (۱ = همه)؛ پیش‌بینی از روی متن خودش کمی خطا دارد، پس کامل نه
SHARE = 0.5
#: بیشترین جابه‌جاییِ ترازکننده (dB) و کمترین تعدادِ حرف برای پیش‌بینیِ معنادار
MAX_DB = 5.0
MIN_LETTERS = 12
#: صدای بم (۱۲/۲۹، ۳۶۸ نمونه): فرمولِ بالا روی صدای زیر (۱۹۸ تا ۲۲۶ هرتز) تا ۰٫۷dB درست است، ولی صداهای مرد ۱٫۷ تا ۶٫۵dB تیره‌ترند و هر کدام اندازهٔ
#: خودش را دارد. بی این سه عدد، هر لحنِ صدای مرد حدودِ ۳dB روشن‌تر از خودش می‌شد. مرز، میانهٔ تیرگیِ صداهای بم، و نیم‌پهنای بازه‌ای که دست نمی‌خورد.
LOW_VOICE_HZ = 170.0
LOW_VOICE_TILT = -4.5
LOW_VOICE_SLACK = 3.0

_SIBILANT = re.compile("[سصثشزذضظژجچ]")
_LETTER = re.compile("[\u0621-\u063a\u0641-\u064a\u067e\u0686\u0698\u06a9\u06af\u06cc]")


def expected_tilt(text: str) -> float | None:
    """شیبِ طیفیِ معمولِ MOSS (dB) برای این متنِ فارسی؛ متنِ خیلی کوتاه یا غیرفارسی ⇒ None (ترازی انجام نمی‌شود). اثرِ جانبی ندارد."""
    n = len(_LETTER.findall(str(text or "")))
    if n < MIN_LETTERS:
        return None
    return 10.0 * math.log10(BASE + PER_SIBILANT * len(_SIBILANT.findall(str(text))) / n)


def level_db(text: str, raw_tilt: float | None, f0: float | None = None) -> float:
    """جابه‌جاییِ روشنی (dB) که اجرای خام را به مقدارِ معمولِ همان جمله نزدیک می‌کند. ورودی: متن، شیبِ سنجیده‌شدهٔ اجرا، و زیروبمیِ صدا (هرتز)؛ نامعلوم ⇒ ۰.

    `f0` (۱۲/۲۹): صدای بم ذاتاً تیره‌تر است؛ تیرگیِ خودش «خطای این اجرا» نیست و دست نمی‌خورد. فقط بخشی که از بازهٔ معمولِ صداهای بم بیرون است جبران می‌شود."""
    want = expected_tilt(text)
    if want is None or raw_tilt is None:
        return 0.0
    gap = want - raw_tilt
    if f0 and f0 < LOW_VOICE_HZ:
        gap += LOW_VOICE_TILT
        gap = math.copysign(max(0.0, abs(gap) - LOW_VOICE_SLACK), gap)
    return max(-MAX_DB, min(MAX_DB, SHARE * gap))
