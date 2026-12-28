"""تلفظِ فارسی پیش از موتورِ صدا: همان لایهٔ NM (`voicetone/fa_pron`) با همان واژه‌نامه و همان کتابخانهٔ ۱۰۰ هزار واژه‌ای. توابع: `engine_text`، `library`.

پوشهٔ `fa_pron` رونوشتِ حرف‌به‌حرفِ `NMarketing:backend/services/audio/fa_pron` است؛ **این‌جا ویرایش نشود**: اصلاح در NM و بعد رونوشت
(هر دو برنامه یک خانواده‌اند). آزمون: `tests/test_pronounce.py`.

Persian pronunciation before the voice engine: NMarketing's layer (`voicetone/fa_pron`, copied file by file, edit it there), the same curated lexicon and
the same 100k-word library. Captions and the stored narration never change; only what the engine is given does.
"""
from __future__ import annotations

import logging

from django.conf import settings

from . import fa_pron

log = logging.getLogger("instai.voicetone")

#: موتور ⇐ موتورِ لایه. Piper ِ این برنامه متنِ ساده می‌گیرد (نه IPA)؛ Edge با اعراب بدتر می‌شود (اندازه‌گیریِ NM: ۵٫۰٪ در برابرِ ۵٫۶٪)
_LAYER = {"moss": "moss", "clone": "moss", "pocket": "plain", "piper": "plain", "edge": "plain"}


def library():
    """کتابخانهٔ بزرگ از پوشهٔ دادهٔ برنامه یا None (ساخت: سرآغازِ `fa_pron/library.py`). The big word library, or None when it was not built here."""
    return fa_pron.library.find(settings.DATA_DIR / fa_pron.library.FILENAME)


def depth_for(engine: str) -> str:
    """عمقِ لایه برای این موتور: «lexicon» (تلفظ و اعراب) یا «normalize» (بی اعراب). How deep the layer goes for this engine."""
    return fa_pron.DEFAULT_DEPTH.get(_LAYER.get(engine, "plain"), "normalize")


def engine_text(text: str, engine: str, language: str = "fa") -> str:
    """متنی که موتور باید بخواند: اعرابِ واژه‌های سخت، اضافه، هم‌نویسه‌ها. ورودی: متنِ عددخوانده‌شده، موتور، زبان؛ خروجی: str. خطا ⇒ همان متن.

    The text the engine should read: marks on hard words, the ezafe, homographs. Any error returns the text unchanged: speech never stops for this."""
    if not (language or "").lower().startswith("fa") or not (text or "").strip():
        return text
    try:
        depth = depth_for(engine)
        if depth != "lexicon":
            return text
        prep = fa_pron.prepare(text, depth=depth, dictionary=fa_pron.Dictionary(base=library()))
        return fa_pron.render_prepared(prep, _LAYER.get(engine, "plain")).text or text
    except Exception as e:  # noqa: BLE001 - a wrong mark must never cost the sentence
        log.warning("pronunciation layer failed, speaking the plain text: %s", e)
        return text
