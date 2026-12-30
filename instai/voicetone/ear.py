"""گوشِ گوینده در InstAI: هر خطِ روایت بعد از گفتن شنیده و با متن مقایسه می‌شود؛ واژهٔ غلط ⇒ دوباره گفته می‌شود و بهترین برداشت می‌ماند.

`hear.py` (کنارِ همین فایل) رونوشتِ حرف‌به‌حرفِ `NMarketing:processing/hear.py` است و `voice_servers/asr_worker.py` کارگرِ شنیدن؛ **هستهٔ کار در NM ویرایش شود**.
این فایل فقط آن را به InstAI وصل می‌کند: پیدا کردنِ محیط و مدلِ تشخیصِ گفتار، ساختِ `check` برای کارِ «voice.tts»، و خواندنِ نتیجه.

پیدا کردنِ محیط (به ترتیب): تنظیمِ `INSTAI_ASR_PYTHON` و `INSTAI_ASR_MODEL`؛ بعد پوشهٔ مشترکِ سیستمِ پردازش کنارِ همین برنامه (`../node-data`). هیچ‌کدام نبود ⇒ شنیدن
خاموش است و گفتار دقیقاً مثلِ پیش ساخته می‌شود.

The speaker's ear: every narration line is heard after it was spoken and compared with its text; a wrong word is spoken again, the best take stays. Finds the speech
recogniser (settings, then the processing PC's shared folder), builds the `check` of a voice.tts task, reads the answer. No recogniser: nothing changes.
"""
from __future__ import annotations

import logging
import os
import re
from pathlib import Path

from django.conf import settings

from . import fa_pron, hear, pronounce

log = logging.getLogger("instai.voicetone")

WORKER = Path(__file__).resolve().parent.parent / "voice_servers" / "asr_worker.py"
#: مدل‌های خوبِ فارسی به ترتیب؛ مدلِ کوچک جملهٔ درست را هم غلط می‌شنود و به کار نمی‌رود
MODELS = ("faster-whisper-large-v3-turbo", "faster-whisper-large-v3")
_MARKS = re.compile("[\u064b-\u0652\u0670]")
_EAR: hear.Ear | None = None


def shared_dir() -> Path:
    """پوشهٔ دادهٔ مشترکِ سیستمِ پردازش (کنارِ پوشهٔ InstAI). The processing PC's shared data folder."""
    return Path(settings.BASE_DIR).parent / "node-data"


def command(*job: str) -> list[str] | None:
    """فرمانِ کارگرِ شنیدن (بی `job`: گوشِ ماندگار)، یا None اگر روی این رایانه نصب نیست. The listening worker's command line, or None when it is not installed here."""
    py = os.environ.get("INSTAI_ASR_PYTHON") or next((str(p) for p in (shared_dir() / "venvs" / "asr" / "Scripts" / "python.exe",
                                                                     shared_dir() / "venvs" / "asr" / "bin" / "python") if p.is_file()), "")
    model = os.environ.get("INSTAI_ASR_MODEL") or next((str(shared_dir() / "models" / m) for m in MODELS if (shared_dir() / "models" / m / "model.bin").is_file()), "")
    if not py or not model or not Path(py).is_file() or not Path(model).is_dir():
        return None
    return [py, str(WORKER), *(job or ("--serve",)), "--model-dir", model]


def environment() -> dict:
    """محیطِ کارگر با کتابخانه‌های CUDA که در همان محیطِ پایتون نصب شده‌اند. The worker's environment with the CUDA libraries of its own venv."""
    e = dict(os.environ, PYTHONUTF8="1")
    cmd = command()
    if cmd:
        site = Path(cmd[0]).parent.parent / "Lib" / "site-packages"
        dirs = [str(d) for d in (*site.glob("nvidia/*/bin"), site / "ctranslate2") if d.is_dir()]
        e["PATH"] = os.pathsep.join([*dirs, e.get("PATH", "")])
    return e


def ear() -> hear.Ear:
    """گوشِ مشترکِ این فرایند. The one ear of this process."""
    global _EAR
    if _EAR is None:
        _EAR = hear.Ear(command, env=environment)
    return _EAR


def rest() -> None:
    """گوش را می‌بندد (پیش از کارِ سنگینِ کارت). Close the ear before heavy work on the card."""
    if _EAR is not None and _EAR.lock.acquire(blocking=False):
        try:
            _EAR.stop()
        finally:
            _EAR.lock.release()


def check_for(text: str, language: str = "fa") -> dict | None:
    """بخشِ `check`ِ کارِ گفتار: متنِ بی‌اعرابی که باید شنیده شود، نوشته‌های دیگرش و سقفِ برداشت؛ غیرِ فارسی ⇒ None.

    The `check` of a speech task: the wanted text without vowel marks, its other spellings, and how many takes; None for other languages."""
    if not (language or "").lower().startswith("fa") or not (text or "").strip():
        return None
    alts = []
    try:
        for depth in ("lexicon", "normalize"):
            prep = fa_pron.prepare(_MARKS.sub("", text), depth=depth, dictionary=fa_pron.Dictionary(base=pronounce.library()))
            alts.append(fa_pron.render_prepared(prep, "moss").text)
    except Exception as e:  # noqa: BLE001 - speech never stops for this
        log.debug("no spelling variants for the ear: %s", e)
    want = _MARKS.sub("", text).strip()
    return {"want": want, "alts": [t for t in dict.fromkeys(alts) if t and t != text], "takes": 3 if len(want) <= 240 else 2 if len(want) <= 700 else 1}


def clock_of(result: dict | None) -> list[dict]:
    """زمانِ هر واژه از پاسخِ کارِ گفتار: [{w, s, e}] به ثانیه؛ گرهِ قدیمی یا بی‌مدل ⇒ []. The time of every word, from a task's result."""
    out = []
    for row in (result or {}).get("words") or []:
        try:
            s, e, w = float(row["s"]), float(row["e"]), str(row["w"]).strip()[:80]
        except (TypeError, ValueError, KeyError):
            continue
        if w and 0 <= s <= e < 3600:
            out.append({"w": w, "s": round(s, 2), "e": round(e, 2)})
    return out[:4000]


def heard_of(result: dict | None) -> dict | None:
    """نتیجهٔ شنیدن از پاسخِ کار (گرهِ قدیمی یا بی‌مدل ⇒ None). What was heard, from a task's result."""
    row = (result or {}).get("heard")
    if not isinstance(row, dict) or row.get("score") is None:
        return None
    return {"takes": int(row.get("takes") or 1), "score": round(float(row["score"]), 3), "wrong": [str(w)[:80] for w in row.get("wrong") or []][:12],
            "heard": str(row.get("heard") or "")[:600]}
