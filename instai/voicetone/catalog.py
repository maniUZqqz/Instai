"""فهرستِ «حالتِ صدا» (لحن و احساسِ گفتار): ۱۵ حالتِ آماده با نامِ فارسی/انگلیسی، توضیح، اثرِ عددیِ آن روی سرعت، زیروبمی، بلندی، مکث و رنگِ صدا، واژه‌های هم‌معنی (فارسی و انگلیسی) برای شناختنِ احساسی که فیلم‌نامه می‌نویسد، و `normalize_tone` که یک تنظیمِ لحن را همیشه کامل و امن می‌کند. فراخوان: `plan.py`، `pages/profiles.py`، `api.py`.

هم‌نامی با NMarketing (0.27.0): «لحن‌های آماده» (`PRESETS`) همان ۹ لحنِ ترکیبیِ NMarketing با همان کلید و نامِ فارسی‌اند (مثلاً warm_friendly «گرم و صمیمی»، storyteller «قصه‌گو»، promo_hype «تبلیغاتیِ پرشور»)
و هرکدام به یک حالت + شدت در این فهرست می‌رسد؛ شدت هم همان سه پلهٔ «کم / متوسط / زیاد» را دارد (`INTENSITY_STEPS`) ولی اینجا لغزنده و پیوسته است. `canonical` کلیدهای NMarketing را هم می‌شناسد.
کدی از NMarketing وارد نمی‌شود؛ فقط نام‌ها یکی است تا دو محصول یک‌جور حس شوند.

The voice-tone catalogue: 15 ready emotions with Persian/English names, hints, the numeric effect of each on speed, pitch, loudness, pauses and timbre, synonyms (Persian and
English) that recognise the emotion word a script writes, and `normalize_tone`, which makes a tone setting complete and safe. Nothing here talks to a speech engine.
Naming is shared with NMarketing: `PRESETS` are NMarketing's combined tones (same keys and Persian names), each mapped to an emotion + intensity here; `INTENSITY_STEPS` are its
three intensity steps (low / medium / high) shown on top of the continuous slider. No NMarketing code is imported.

A tone setting is a small dict: {emotion, intensity 0..1, speed 0.6..1.6, pitch -6..+6 semitones, volume_db -12..+6}. In a PARTIAL setting (a per-line override, a
character default) a missing key means "inherit from the level above".
"""
from __future__ import annotations

import re
from dataclasses import dataclass

NEUTRAL = "neutral"
DEFAULT_INTENSITY = 0.6
RANGES = {"intensity": (0.0, 1.0), "speed": (0.6, 1.6), "pitch": (-6.0, 6.0), "volume_db": (-12.0, 6.0)}
DEFAULT_TONE = {"emotion": NEUTRAL, "intensity": DEFAULT_INTENSITY, "speed": 1.0, "pitch": 0.0, "volume_db": 0.0}


@dataclass(frozen=True)
class Emotion:
    """یک حالتِ صدا: نام‌ها، توضیح و اثرِ کاملِ آن (در شدتِ ۱٫۰) نسبت به صدای خنثی.

    One voice tone. The numeric fields are the effect at full intensity relative to a neutral voice:
      speed    tempo multiplier        pitch  semitones            gain   dB
      pause    multiplier of pauses    bright treble dB (4.5 kHz)  warm   bass dB (200 Hz)
      presence dB at 3 kHz (clarity)   squeeze dynamics compression 0..1
      vary     -1..+1: how much the model is allowed to vary (sampling temperature / noise); + = livelier
      highpass cut below this many Hz (close, airy sound), 0 = off
      refs     emotion keys whose reference recording may stand in when no clip of this exact emotion exists
    """

    key: str
    fa: str
    en: str
    hint_fa: str
    hint_en: str
    speed: float = 1.0
    pitch: float = 0.0
    gain: float = 0.0
    pause: float = 1.0
    bright: float = 0.0
    warm: float = 0.0
    presence: float = 0.0
    squeeze: float = 0.0
    vary: float = 0.0
    highpass: float = 0.0
    refs: tuple[str, ...] = ()


EMOTIONS: dict[str, Emotion] = {e.key: e for e in [
    Emotion("neutral", "خنثی", "Neutral", "گفتارِ ساده و بی‌رنگ؛ مناسبِ توضیح و خبر.", "Plain, even delivery; good for explaining and news."),
    Emotion("warm", "گرم و صمیمی", "Warm", "نرم و صمیمی، مثلِ حرف زدن با یک دوست.", "Soft and friendly, like talking to a friend.",
            speed=0.97, pitch=-0.2, gain=0.0, pause=1.1, bright=-1.0, warm=2.0, vary=0.1, squeeze=0.15, refs=("calm", "happy")),
    Emotion("storyteller", "قصه‌گو", "Storyteller", "روایی و گرم، با مکث‌های بیشتر و آهنگِ پرنوسان؛ مناسبِ تعریف کردنِ داستان.",
            "Narrative and warm, with longer pauses and a varied melody; good for telling a story.",
            speed=0.95, pitch=-0.3, gain=0.0, pause=1.4, bright=-0.5, warm=1.5, presence=0.5, squeeze=0.15, vary=0.6, refs=("warm", "dramatic", "calm")),
    Emotion("calm", "آرام", "Calm", "کند و باثبات و آرام‌بخش.", "Slow, steady and soothing.",
            speed=0.92, pitch=-0.4, gain=-1.0, pause=1.25, bright=-1.0, warm=1.0, vary=-0.4, refs=("warm",)),
    Emotion("happy", "شاد", "Happy", "روشن و سرحال، با لبخند در صدا.", "Bright and upbeat, a smile in the voice.",
            speed=1.06, pitch=1.2, gain=0.5, pause=0.9, bright=2.0, presence=1.0, vary=0.4, squeeze=0.2, refs=("excited", "playful", "warm")),
    Emotion("excited", "هیجان‌زده", "Excited", "پرانرژی و تند، مناسبِ خبرِ خوش و شروعِ ویدئو.", "High-energy and quick; good for good news and hooks.",
            speed=1.12, pitch=1.8, gain=1.5, pause=0.78, bright=2.5, presence=1.5, vary=0.7, squeeze=0.45, refs=("happy", "playful")),
    Emotion("sad", "غمگین", "Sad", "آهسته و پایین، با مکث‌های بلند.", "Slow and low, with long pauses.",
            speed=0.87, pitch=-1.4, gain=-2.0, pause=1.4, bright=-2.0, warm=1.0, vary=-0.2, refs=("calm", "serious")),
    Emotion("serious", "جدی و رسمی", "Serious", "قاطع و رسمی، بی‌شوخی.", "Firm and formal, no jokes.",
            speed=0.97, pitch=-0.9, gain=0.5, pause=1.12, bright=-1.0, warm=1.0, presence=1.0, squeeze=0.3, vary=-0.3, refs=("confident", "neutral")),
    Emotion("angry", "خشمگین", "Angry", "تند و محکم و پرفشار.", "Sharp, forceful and pressured.",
            speed=1.06, pitch=0.4, gain=2.5, pause=0.85, bright=1.0, presence=2.5, squeeze=0.6, vary=0.5, refs=("serious", "excited")),
    Emotion("anxious", "نگران و مضطرب", "Anxious", "تند و کمی بالا، با نفسِ کوتاه.", "Quick and a little high, with short breaths.",
            speed=1.1, pitch=1.0, gain=-0.5, pause=0.8, bright=0.5, presence=0.5, vary=0.5, refs=("excited", "serious")),
    Emotion("mysterious", "رازآلود", "Mysterious", "آهسته و پایین و کم‌صدا، مناسبِ معما و پایانِ معلق.", "Slow, low and hushed; good for riddles and cliffhangers.",
            speed=0.9, pitch=-1.1, gain=-2.0, pause=1.45, bright=-2.0, warm=2.0, squeeze=0.25, vary=-0.1, highpass=0.0, refs=("whisper", "serious")),
    Emotion("dramatic", "دراماتیک", "Dramatic", "سنگین و پرتأکید، مثلِ تیزرِ فیلم.", "Heavy and emphatic, like a film trailer.",
            speed=0.93, pitch=-0.6, gain=1.5, pause=1.35, bright=0.0, warm=2.0, presence=1.5, squeeze=0.55, vary=0.3, refs=("serious", "confident")),
    Emotion("playful", "بازیگوش و شوخ", "Playful", "سبک و پرجنب‌وجوش، با زیروبمِ بالا و پایین.", "Light and bouncy, with a lively melody.",
            speed=1.06, pitch=1.0, gain=0.3, pause=0.9, bright=1.5, presence=1.0, vary=0.6, squeeze=0.2, refs=("happy", "excited")),
    Emotion("confident", "مطمئن و قاطع", "Confident", "استوار و بااعتمادبه‌نفس، مناسبِ توصیه و معرفی.", "Steady and sure; good for advice and introductions.",
            speed=0.99, pitch=-0.5, gain=1.0, pause=1.05, bright=0.0, warm=1.0, presence=1.5, squeeze=0.35, vary=-0.2, refs=("serious", "warm")),
    Emotion("whisper", "نجوا", "Whisper", "نزدیک و آهسته، انگار رازی می‌گویید.", "Close and quiet, as if telling a secret.",
            speed=0.92, pitch=0.0, gain=-5.0, pause=1.25, bright=3.0, warm=-2.0, squeeze=0.4, vary=-0.3, highpass=160.0, refs=("mysterious", "calm")),
]}

ORDER = list(EMOTIONS)

# synonyms: any word (lower-cased, without ZWNJ / extra spaces) a script or a person may write -> a catalogue key
_SYNONYMS = {
    "neutral": ("neutral", "normal", "plain", "flat", "even", "خنثی", "معمولی", "عادی", "ساده"),
    "warm": ("warm", "friendly", "kind", "gentle", "tender", "caring", "affectionate", "گرم", "دوستانه", "صمیمی", "مهربان", "ملایم"),
    "calm": ("calm", "relaxed", "soothing", "peaceful", "quiet", "serene", "آرام", "آرامش", "ریلکس", "متین"),
    "happy": ("happy", "joy", "joyful", "cheerful", "glad", "pleased", "optimistic", "hopeful", "شاد", "خوشحال", "شادی", "خوشحالی", "امیدوار", "امید", "خندان"),
    "excited": ("excited", "enthusiastic", "energetic", "thrilled", "eager", "surprised", "amazed", "promo", "promotional", "hype", "هیجان", "هیجان‌زده", "هیجانی", "پرانرژی", "مشتاق",
                "شگفت‌زده", "متعجب", "تعجب", "پرشور", "تبلیغاتی"),
    "sad": ("sad", "sorrow", "sorrowful", "melancholy", "grief", "depressed", "disappointed", "lonely", "tired", "غمگین", "غم", "ناراحت", "اندوه", "دلگیر", "ناامید", "خسته", "تنها"),
    "serious": ("serious", "formal", "stern", "grave", "firm", "solemn", "جدی", "رسمی", "محکم", "سنگین"),
    "angry": ("angry", "anger", "furious", "mad", "irritated", "annoyed", "rage", "hostile", "خشم", "خشمگین", "عصبانی", "عصبی", "عصبانیت", "کلافه"),
    "anxious": ("anxious", "nervous", "worried", "afraid", "fear", "scared", "tense", "panic", "uneasy", "ترس", "ترسیده", "نگران", "نگرانی", "مضطرب", "اضطراب", "تنش", "دلواپس"),
    "mysterious": ("mysterious", "mystery", "suspense", "suspenseful", "secretive", "eerie", "ominous", "intriguing", "رازآلود", "مرموز", "معما", "معلق", "ابهام", "دلهره"),
    "dramatic": ("dramatic", "epic", "intense", "emphatic", "grand", "heroic", "trailer", "دراماتیک", "حماسی", "پرتأکید", "پرتاکید", "شدید", "قهرمانانه"),
    "playful": ("playful", "funny", "humorous", "joking", "teasing", "cheeky", "witty", "sarcastic", "mischievous", "بازیگوش", "شوخ", "شوخی", "طنز", "خنده‌دار", "کنایه"),
    "confident": ("confident", "assertive", "authoritative", "determined", "proud", "decisive", "strong", "مطمئن", "قاطع", "مصمم", "مقتدر", "بااعتماد", "مغرور", "غرور"),
    "whisper": ("whisper", "whispering", "hushed", "murmur", "soft-spoken", "intimate", "نجوا", "زمزمه", "پچ‌پچ", "آهسته", "محرمانه"),
    "storyteller": ("storyteller", "storytelling", "narrative", "قصه‌گو", "قصه‌گویی", "روایی", "داستان‌گو", "داستان‌گویی"),
}
ALIASES: dict[str, str] = {}
for _k, _words in _SYNONYMS.items():
    for _w in _words:
        ALIASES[_w] = _k


@dataclass(frozen=True)
class Preset:
    """یک «لحنِ آماده» با همان کلید و نامِ لحن‌های ترکیبیِ NMarketing؛ `tone` همان حالت + شدتی است که در این فهرست ساخته می‌شود.

    A ready tone with the key and Persian name of NMarketing's combined tones; `tone` is the emotion + intensity it becomes here."""

    key: str
    fa: str
    en: str
    tone: tuple                      # ((key, value), ...) - kept hashable; `as_tone()` gives the dict

    def as_tone(self) -> dict:
        """تنظیمِ لحنِ این لحنِ آماده (`{emotion, intensity}`)."""
        return dict(self.tone)


# NMarketing's combined tones (services/audio/tone.py there: same keys, same Persian names) -> an emotion + intensity of this catalogue
PRESETS: list[Preset] = [
    Preset("neutral", "بدونِ لحن (خنثی)", "No tone (neutral)", (("emotion", "neutral"),)),
    Preset("warm_friendly", "گرم و صمیمی", "Warm and friendly", (("emotion", "warm"), ("intensity", 0.6))),
    Preset("cheerful_energetic", "شاد و پرانرژی", "Cheerful and energetic", (("emotion", "happy"), ("intensity", 0.8))),
    Preset("calm_assured", "آرام و مطمئن", "Calm and assured", (("emotion", "calm"), ("intensity", 0.6))),
    Preset("serious_formal", "جدی و رسمی", "Serious and formal", (("emotion", "serious"), ("intensity", 0.6))),
    Preset("excited", "هیجان‌زده", "Excited", (("emotion", "excited"), ("intensity", 0.7))),
    Preset("empathetic_sad", "غمگین و همدلانه", "Empathetic and sad", (("emotion", "sad"), ("intensity", 0.5))),
    Preset("storyteller", "قصه‌گو", "Storyteller", (("emotion", "storyteller"), ("intensity", 0.6))),
    Preset("promo_hype", "تبلیغاتیِ پرشور", "Promotional hype", (("emotion", "excited"), ("intensity", 0.9))),
]
PRESET_BY_KEY = {p.key: p for p in PRESETS}

# NMarketing's three intensity steps (same Persian words); here they are points on the continuous 0..1 slider
INTENSITY_STEPS = (("low", "کم", "Low", 0.3), ("medium", "متوسط", "Medium", 0.6), ("high", "زیاد", "High", 0.9))
_STEP_VALUE = {k: v for k, _fa, _en, v in INTENSITY_STEPS}
_STEP_VALUE.update({fa: v for _k, fa, _en, v in INTENSITY_STEPS})


def intensity_step(value: float) -> str:
    """پلهٔ شدت (low / medium / high) برای نمایشِ «کم / متوسط / زیاد» کنارِ لغزنده.

    The intensity step a slider value belongs to (for the «low / medium / high» label)."""
    v = float(value or 0.0)
    return "low" if v < 0.45 else ("medium" if v < 0.75 else "high")


for _p in PRESETS:                   # an NMarketing tone key / name (e.g. «promo_hype», «غمگین و همدلانه») is understood as its emotion
    ALIASES.setdefault(_p.key, dict(_p.tone)["emotion"])
    ALIASES.setdefault(_p.fa, dict(_p.tone)["emotion"])


def _fold(s: str) -> str:
    """واژه را برای مقایسه یکدست می‌کند: حروفِ کوچک، حذفِ نیم‌فاصله و فاصلهٔ اضافه، «ي/ك» عربی به فارسی."""
    return (str(s or "").strip().lower().replace("‌", "").replace("ي", "ی").replace("ك", "ک").replace("_", " ").replace("-", " ").strip())


_FOLDED = {_fold(w): k for w, k in ALIASES.items()}


def canonical(word: str | None) -> str | None:
    """واژهٔ احساس (هر زبان، هر شکل) را به کلیدِ فهرست برمی‌گرداند؛ ناشناخته ⇐ None.

    Map an emotion word (any language / spelling) to a catalogue key; unknown ⇒ None. A phrase such as «شاد و پرانرژی» maps by its first known word."""
    w = _fold(word or "")
    if not w:
        return None
    if w in EMOTIONS:
        return w
    if w in _FOLDED:
        return _FOLDED[w]
    # ۰٫۳۲: واژهٔ نفی‌شده لحن نیست: «غیر رسمی و دوستانه» ⇐ گرم، نه جدی
    w = re.sub(r"(?:^|(?<=\s))(?:غیر|نه|بدون|not|non)\s+[^\s،,/+]+", " ", w)
    for part in w.replace("،", " ").replace(",", " ").replace("/", " ").replace("+", " ").split():
        if part in EMOTIONS:
            return part
        if part in _FOLDED:
            return _FOLDED[part]
    return None


def _num(v, lo: float, hi: float, default: float | None) -> float | None:
    """عدد را به بازه می‌رساند؛ نامعتبر ⇐ `default`."""
    if v is None or v == "":
        return default
    try:
        x = float(v)
    except (TypeError, ValueError):
        return default
    if x != x:                       # NaN
        return default
    return max(lo, min(hi, x))


def normalize_tone(data, *, partial: bool = False) -> dict:
    """تنظیمِ لحن را کامل و امن می‌کند. `partial=True` (برای لایه‌های «ارث‌بر»: شخصیت، خط، نما): کلیدِ نیامده یا تهی همان‌طور نیامده می‌ماند.

    Make a tone dict complete and safe. With `partial=True` (inheriting levels: character, line, shot) a missing/empty key stays missing so it inherits."""
    d = data if isinstance(data, dict) else {}
    out: dict = {}
    emo = canonical(d.get("emotion")) if d.get("emotion") not in (None, "") else None
    if emo:
        out["emotion"] = emo
    elif not partial:
        out["emotion"] = NEUTRAL
    for k in ("intensity", "speed", "pitch", "volume_db"):
        lo, hi = RANGES[k]
        raw = d.get(k)
        if k == "intensity" and isinstance(raw, str) and raw.strip().lower() in _STEP_VALUE:
            raw = _STEP_VALUE[raw.strip().lower()]                 # «low / medium / high» or «کم / متوسط / زیاد» (NMarketing's steps)
        v = _num(raw, lo, hi, None if partial else DEFAULT_TONE[k])
        if v is not None:
            out[k] = round(v, 3)
    return out


def merge(*levels: dict | None) -> dict:
    """چند لایه (از کم‌اولویت به پراولویت) را ادغام می‌کند؛ هر کلیدِ لایهٔ بعدی لایهٔ قبلی را عوض می‌کند. نتیجه همیشه کامل است.

    Merge levels (low to high priority): a key set by a later level wins. The result is complete."""
    out = dict(DEFAULT_TONE)
    for lv in levels:
        out.update(normalize_tone(lv, partial=True))
    return out


def is_default(tone: dict) -> bool:
    """True اگر لحن همان خنثیِ بی‌تغییر است (پس هیچ پردازشی لازم نیست و هشِ قدیمیِ روایت می‌ماند).

    True when the tone is the unchanged neutral one (no processing, the old narration hash is kept)."""
    t = merge(tone)
    return t["emotion"] == NEUTRAL and abs(t["speed"] - 1.0) < 0.005 and abs(t["pitch"]) < 0.05 and abs(t["volume_db"]) < 0.1


def public_catalog() -> list[dict]:
    """فهرستِ حالت‌ها برای API و رابط: `[{key, fa, en, hint_fa, hint_en, effect: {...}}]`.

    The list of emotions for the API/UI, with the full-intensity effect so the screen can show what a tone does."""
    out = []
    for e in EMOTIONS.values():
        out.append({"key": e.key, "fa": e.fa, "en": e.en, "hint_fa": e.hint_fa, "hint_en": e.hint_en,
                    "effect": {"speed": e.speed, "pitch": e.pitch, "gain": e.gain, "pause": e.pause, "bright": e.bright, "warm": e.warm,
                               "presence": e.presence, "squeeze": e.squeeze, "vary": e.vary}})
    return out


def public_presets() -> list[dict]:
    """«لحن‌های آماده» (هم‌نام با NMarketing) برای رابط: `[{key, fa, en, tone: {emotion, intensity}}]`.

    The ready tones (named like NMarketing's) for the UI."""
    return [{"key": p.key, "fa": p.fa, "en": p.en, "tone": p.as_tone()} for p in PRESETS]


def public_steps() -> list[dict]:
    """سه پلهٔ شدت برای رابط: `[{key, fa, en, value}]` (کم / متوسط / زیاد)."""
    return [{"key": k, "fa": fa, "en": en, "value": v} for k, fa, en, v in INTENSITY_STEPS]
