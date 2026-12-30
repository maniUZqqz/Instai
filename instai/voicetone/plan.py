"""از «حالتِ صدا» تا «کارِ مشخص»: (۱) لایه‌های لحن (کانال ⇐ شخصیت ⇐ خطِ فیلم‌نامه ⇐ نما ⇐ نمونهٔ دستی) ادغام می‌شوند، (۲) شدت در عددهای سرعت/زیروبمی/بلندی/مکث/رنگ ضرب می‌شود (`TonePlan`)، (۳) برای هر موتورِ گفتار تقسیم می‌شود به «آنچه خودِ موتور انجام می‌دهد» (بومی) و «آنچه پس‌پردازش انجام می‌دهد» (`prosody`). فراخوان: `speak.py`، `api.py`، `production/pipeline.py`.

From a voice tone to concrete work: (1) the tone levels (channel -> character -> script line -> shot -> manual sample) are merged, (2) the intensity scales the numbers
(`TonePlan`), (3) per speech engine the plan is split into what the ENGINE does natively and what the post-processing (`render/prosody.py`) must do. Honest by design:
`ENGINE_SUPPORT` states what each engine really offers; a number the engine did not take is applied by the post-processing, never claimed.
"""
from __future__ import annotations

import hashlib
import json
import math
from dataclasses import dataclass, field

from . import catalog, moss_level
from .catalog import EMOTIONS, NEUTRAL

# 0.30 (voicech2): SPEED IS NEVER NATIVE. The processing-PC run showed Piper's length_scale does not follow the plan (excited asked +9 % and came out
# slower than neutral), so the tempo of EVERY engine is applied by the post-processing (rubberband with formants, else atempo), which is deterministic and
# measured by the tests. Edge keeps its native pitch / volume; MOSS keeps its sampling variation and the reference clip.
# What each speech engine can really do with a tone. `native`: the knobs the adapter passes to the engine itself. `reference`: it speaks in the voice AND (part of) the
# style of a reference clip, so a per-emotion clip changes the delivery. `note_*`: what is shown to the owner (no promise beyond this).
ENGINE_SUPPORT = {
    "moss": {"native": ["variation"], "reference": True,
             "note_fa": "MOSS-TTS حالتِ احساسیِ نام‌دار ندارد؛ لحن را از نمونهٔ صدای مرجع می‌گیرد. برای هر حالت یک نمونهٔ ضبط‌شده بدهید (بهترین نتیجه)، وگرنه سرعت، زیروبمی، بلندی، مکث و رنگِ صدا پس از ساخت اعمال می‌شود.",
             "note_en": "MOSS-TTS has no named emotion switch; the delivery follows the reference recording. Give one recording per emotion (best result); otherwise speed, pitch, loudness, pauses and timbre are applied after synthesis."},
    "piper": {"native": ["variation"], "reference": False,
              "note_fa": "Piper تنوعِ لحن را خودش می‌پذیرد؛ سرعت، زیروبمی، بلندی، مکث و رنگِ صدا پس از ساخت اعمال می‌شود (سرعتِ بومیِ Piper اندازه‌گیری شد و قابلِ اعتماد نبود).",
              "note_en": "Piper takes variation itself; speed, pitch, loudness, pauses and timbre are applied after synthesis (Piper's own speed was measured and was not reliable)."},
    "edge": {"native": ["pitch", "volume"], "reference": False,
             "note_fa": "Edge TTS زیروبمی و بلندی را خودش می‌پذیرد؛ سرعت، مکث و رنگِ صدا پس از ساخت اعمال می‌شود (سرویسِ آنلاینِ غیررسمی).",
             "note_en": "Edge TTS takes pitch and volume itself; speed, pauses and timbre are applied after synthesis (unofficial online service)."},
    "pocket": {"native": [], "reference": False,
               "note_fa": "Pocket-TTS تنظیمِ لحن ندارد؛ همهٔ تغییرها پس از ساخت اعمال می‌شود.",
               "note_en": "Pocket-TTS has no tone settings; every change is applied after synthesis."},
    "fake": {"native": [], "reference": False,
             "note_fa": "صدای آزمایشی؛ همهٔ تغییرها پس از ساخت اعمال می‌شود.", "note_en": "Test audio; every change is applied after synthesis."},
}


@dataclass
class TonePlan:
    """برنامهٔ عددیِ یک لحن: سرعت، زیروبمی، بلندی، مکث، رنگ و تنوع + زنجیرهٔ نمونه‌های مرجع و منبعِ هر لایه.

    The numeric plan of one tone. `chain` = reference-clip emotions to try in order; `sources` says which level set each field (for the screen)."""

    emotion: str = NEUTRAL
    intensity: float = catalog.DEFAULT_INTENSITY
    tempo: float = 1.0
    pitch_st: float = 0.0
    gain_db: float = 0.0
    pause_scale: float = 1.0
    bass_db: float = 0.0
    treble_db: float = 0.0
    presence_db: float = 0.0
    squeeze: float = 0.0
    highpass_hz: float = 0.0
    variation: float = 0.0
    chain: list[str] = field(default_factory=list)
    sources: dict = field(default_factory=dict)

    def post_dict(self) -> dict:
        """کلیدهای `prosody.process` از این برنامه."""
        return {"tempo": self.tempo, "pitch_st": self.pitch_st, "gain_db": self.gain_db, "pause_scale": self.pause_scale, "bass_db": self.bass_db,
                "treble_db": self.treble_db, "presence_db": self.presence_db, "squeeze": self.squeeze, "highpass_hz": self.highpass_hz}

    def as_dict(self) -> dict:
        """نمایشِ ساده برای API و ثبت در منشأِ دارایی."""
        return {"emotion": self.emotion, "intensity": round(self.intensity, 2), "tempo": round(self.tempo, 3), "pitch_st": round(self.pitch_st, 2),
                "gain_db": round(self.gain_db, 2), "pause_scale": round(self.pause_scale, 2), "bass_db": round(self.bass_db, 2),
                "treble_db": round(self.treble_db, 2), "presence_db": round(self.presence_db, 2), "squeeze": round(self.squeeze, 2),
                "highpass_hz": round(self.highpass_hz), "variation": round(self.variation, 2), "reference_chain": list(self.chain)}


def build_plan(tone: dict) -> TonePlan:
    """لحنِ ادغام‌شده ⇐ `TonePlan`: اثرِ کاملِ حالت در «شدت» ضرب می‌شود؛ سرعت/زیروبمی/بلندیِ دستی روی آن می‌نشیند.

    Merged tone -> TonePlan: the emotion's full effect is scaled by the intensity; the manual speed / pitch / volume are applied on top."""
    t = catalog.merge(tone)
    e = EMOTIONS[t["emotion"]]
    i = 0.0 if t["emotion"] == NEUTRAL else float(t["intensity"])
    mul = lambda full: 1.0 + (full - 1.0) * i          # noqa: E731 - multiplicative parameters
    add = lambda full: full * i                        # noqa: E731 - additive parameters
    plan = TonePlan(emotion=t["emotion"], intensity=float(t["intensity"]),
                    tempo=mul(e.speed) * float(t["speed"]), pitch_st=add(e.pitch) + float(t["pitch"]), gain_db=add(e.gain) + float(t["volume_db"]),
                    pause_scale=mul(e.pause), bass_db=add(e.warm), treble_db=add(e.bright), presence_db=add(e.presence), squeeze=add(e.squeeze),
                    highpass_hz=e.highpass * (1.0 if i >= 0.3 else 0.0), variation=add(e.vary))
    plan.chain = ([t["emotion"]] + [r for r in e.refs]) if t["emotion"] != NEUTRAL else []
    return plan


def level_tones(*, channel: dict | None = None, character: dict | None = None, line_emotion: str = "", shot: dict | None = None,
                override: dict | None = None, planned: dict | None = None) -> tuple[dict, dict]:
    """لایه‌های لحن را ادغام می‌کند؛ برمی‌گرداند `(لحنِ نهایی, منبعِ هر کلید)`. ترتیب: کانال < شخصیت < خطِ فیلم‌نامه < برنامهٔ گویندگیِ تأییدشده < نما < نمونهٔ دستی.

    Merge the tone levels and return (final tone, source of each key). Order: channel < character < script line < approved narration plan < shot < manual."""
    levels = [("channel", catalog.normalize_tone(channel, partial=True)), ("character", catalog.normalize_tone(character, partial=True)),
              ("line", {"emotion": catalog.canonical(line_emotion)} if catalog.canonical(line_emotion) else {}),
              ("plan", catalog.normalize_tone(planned, partial=True)), ("shot", catalog.normalize_tone(shot, partial=True)), ("manual", catalog.normalize_tone(override, partial=True))]
    final = dict(catalog.DEFAULT_TONE)
    sources = {k: "default" for k in final}
    for name, lv in levels:
        for k, v in lv.items():
            final[k] = v
            sources[k] = name
    return final, sources


#: ضریبِ روشنیِ پس‌پردازش برای هر موتور (۰٫۳۰، اجرای واقعیِ MOSS روی رایانهٔ پردازش، ۱۲/۲۰): روشنیِ خامِ MOSS در اجراهای پشتِ‌سرِ‌هم
#: تا ±۲٫۷dB جابه‌جا می‌شد و MOSS روشنیِ نمونهٔ مرجع را دنبال نکرد؛ با ۱٫۴ برابر جهتِ روشنی حتی روی یک اجرای تیره درست ماند.
BRIGHT_GAIN = {"moss": 1.4}

#: ضریبِ انحرافِ سرعت (tempo − ۱) برای هر موتور. ۰٫۳۰ برای MOSS ۱٫۵ بود و لحن‌ها را حدودِ دو برابرِ تنظیم کند/تند می‌کرد (غمگین −۲۵٪ به‌جای −۱۳٪)؛
#: ۰٫۳۲: با چند اجرا و پایهٔ «میانهٔ چند خنثی» معلوم شد اندازهٔ اسمی خودش درست می‌رسد، پس هیچ موتوری ضریب ندارد (docs/BENCHMARKS.md).
TEMPO_GAIN: dict[str, float] = {}

#: سهمِ پس‌پردازش وقتی نمونهٔ مرجعِ همان احساس به کار رفته (پیش‌فرض نصف). MOSS: کامل — اجرای واقعی نشان داد اثرِ نمونه بر سرعت، زیروبمی و
#: روشنیِ خروجی کم و ناپایدار است (نمونهٔ «غمگین» حتی خروجیِ روشن‌تر داد)؛ پس نصف کردن، لحن را ضعیف یا وارونه می‌کرد.
REF_POST_SHARE = {"moss": 1.0}


def split_for_engine(engine: str, plan: TonePlan, *, ref_matched: bool = False) -> tuple[dict, dict, dict]:
    """برنامه را میانِ موتور و پس‌پردازش تقسیم می‌کند. برمی‌گرداند `(native, post, notes)`.

    `native`: کلیدهایی که آداپتورِ موتور مستقیم می‌پذیرد (`tempo`، `pitch_st`، `gain_db`، `variation`)؛ `post`: بقیه برای `prosody.process`.
    وقتی نمونهٔ مرجعِ همان احساس به کار رفته (`ref_matched`) خودِ نمونه بخشی از حالت را دارد؛ برای دوباره‌کاری نشدن، پس‌پردازش نصفِ اثر را اعمال می‌کند
    (جز MOSS که بر پایهٔ اجرای واقعی اثرِ کامل می‌گیرد: `REF_POST_SHARE`). روشنی و انحرافِ سرعت برای MOSS در `BRIGHT_GAIN` و `TEMPO_GAIN` ضرب می‌شود.

    Split the plan between the engine and the post-processing: returns (native, post, notes).
    `native` = the keys the engine adapter takes itself; `post` = the rest for `prosody.process`. When a reference clip of the very emotion was used, the clip already
    carries part of the delivery, so the post-processing applies HALF of the effect (no double work)."""
    support = ENGINE_SUPPORT.get(engine, ENGINE_SUPPORT["fake"])["native"]
    post = plan.post_dict()
    native: dict = {}
    notes: dict = {}
    if "speed" in support:
        native["tempo"] = post.pop("tempo")
    if "pitch" in support:
        native["pitch_st"] = post.pop("pitch_st")
    if "volume" in support:
        native["gain_db"] = post.pop("gain_db")
    if "variation" in support:
        native["variation"] = plan.variation
    tgain = TEMPO_GAIN.get(engine, 1.0)
    if tgain != 1.0 and "tempo" in post:
        post["tempo"] = 1.0 + (post["tempo"] - 1.0) * tgain
        notes["tempo_gain"] = tgain
    gain = BRIGHT_GAIN.get(engine, 1.0)
    if gain != 1.0:
        for k in ("bass_db", "treble_db", "presence_db"):
            if k in post:
                post[k] = post[k] * gain
        notes["bright_gain"] = gain
    if ref_matched:
        share = REF_POST_SHARE.get(engine, 0.5)
        part = lambda v, neutral=0.0: neutral + (v - neutral) * share      # noqa: E731
        if share != 1.0:
            for k in ("pitch_st", "gain_db", "bass_db", "treble_db", "presence_db", "squeeze"):
                if k in post:
                    post[k] = part(post[k])
            for k in ("tempo", "pause_scale"):
                if k in post:
                    post[k] = part(post[k], 1.0)
        notes["reference_matched"] = True
        notes["reference_post_share"] = share
    notes["native_keys"] = sorted(native)
    return native, post, notes


def bright_level(engine: str, text: str):
    """تابعِ «شیبِ خامِ اجرا و زیروبمیِ صدا ⇐ dB» برای ترازِ روشنیِ این موتور و متن، یا None (فقط MOSS ناپایدار است و تراز می‌گیرد؛ `moss_level`).

    The per-take brightness leveller of an engine for this text (raw tilt -> dB), or None: only MOSS needs it."""
    if engine != "moss" or moss_level.expected_tilt(text) is None:
        return None
    return lambda raw_tilt, f0=None: moss_level.level_db(text, raw_tilt, f0)


def engine_params(engine: str, native: dict) -> dict:
    """کلیدهای بومیِ عمومی را به پارامترهای واقعیِ هر موتور برمی‌گرداند (Piper، Edge، MOSS).

    Translate the generic native keys to the real parameters of an engine: Piper (length_scale, noise_scale, noise_w), Edge (rate, pitch, volume strings), MOSS (temperature)."""
    out: dict = {}
    if engine == "piper":
        if "tempo" in native and abs(native["tempo"] - 1.0) >= 0.01:
            out["length_scale"] = round(1.0 / max(0.5, min(2.0, native["tempo"])), 3)
        if "variation" in native and abs(native["variation"]) >= 0.02:
            v = native["variation"]
            out["noise_scale"] = round(max(0.3, min(1.0, 0.667 + 0.2 * v)), 3)
            out["noise_w"] = round(max(0.4, min(1.1, 0.8 + 0.2 * v)), 3)
    elif engine == "edge":
        if "tempo" in native:
            out["rate"] = f"{round((max(0.5, min(2.0, native['tempo'])) - 1.0) * 100):+d}%"
        if "pitch_st" in native:
            out["pitch"] = f"{round(180.0 * (2.0 ** (max(-8.0, min(8.0, native['pitch_st'])) / 12.0) - 1.0)):+d}Hz"
        if "gain_db" in native:
            out["volume"] = f"{max(-50, min(50, round((10.0 ** (native['gain_db'] / 20.0) - 1.0) * 100))):+d}%"
    elif engine == "moss":
        if "variation" in native and abs(native["variation"]) >= 0.02:
            out["temperature"] = round(max(0.55, min(1.05, 0.8 + 0.25 * native["variation"])), 3)
    return out


def hash_part(tone: dict, ref_key: str = "") -> str:
    """بخشی از هشِ روایت: برای لحنِ پیش‌فرض «تهی» (هشِ قدیمی دست نمی‌خورد)، وگرنه خلاصهٔ لحن و نمونهٔ مرجعِ به‌کاررفته.

    The tone's share of the narration hash: EMPTY for the default tone (old hashes stay valid), else a digest of the tone and the reference clip used."""
    t = catalog.merge(tone)
    if catalog.is_default(t) and not ref_key:
        return ""
    key = {"e": t["emotion"], "i": round(t["intensity"], 2) if t["emotion"] != NEUTRAL else 0, "s": round(t["speed"], 3), "p": round(t["pitch"], 2),
           "v": round(t["volume_db"], 2), "r": ref_key}
    return hashlib.sha256(json.dumps(key, sort_keys=True).encode()).hexdigest()[:12]


def describe(engine: str, plan: TonePlan, lang: str = "fa", *, has_clip: bool = False) -> dict:
    """توضیحِ صادقانهٔ «این لحن با این موتور چگونه ساخته می‌شود» برای رابط (بدون وعدهٔ اضافه).

    The honest explanation shown on the screen: how this tone will be made with this engine (nothing promised beyond it)."""
    sup = ENGINE_SUPPORT.get(engine, ENGINE_SUPPORT["fake"])
    native, post, _ = split_for_engine(engine, plan, ref_matched=has_clip)
    return {"engine": engine, "native": sorted(native), "post": sorted(k for k, v in post.items() if not _near_neutral(k, v)),
            "uses_reference_clip": bool(sup["reference"] and has_clip), "reference_supported": bool(sup["reference"]),
            "note": sup["note_fa"] if lang == "fa" else sup["note_en"], "plan": plan.as_dict()}


# «auto» = what `providers.tts.get_tts()` picks ON THE MACHINE THAT SPEAKS: MOSS-TTS when it is ready, else Piper (never Pocket / Edge). On the light server (and on a PC where
# neither is ready yet) the engine is not known here, so the screen explains both instead of describing the test engine (review of 0.26.0).
AUTO_CANDIDATES = ("moss", "piper")
AUTO_NOTE = {"fa": "«خودکار»: صدا روی رایانه‌ای ساخته می‌شود که گفتار را می‌سازد (روی سرورِ سبک: رایانهٔ پردازش). آنجا اگر MOSS-TTS آماده باشد همان می‌خواند، وگرنه Piper. "
                   "هرکدام چه بخشی از لحن را خودش انجام می‌دهد در زیر آمده؛ بقیه پس از ساخت اعمال می‌شود.",
             "en": "«Automatic»: the voice is made on the computer that speaks (on the light server: the processing PC). There MOSS-TTS speaks when it is ready, else Piper. "
                   "What each of them does itself is listed below; the rest is applied after synthesis."}


def describe_auto(plan: TonePlan, lang: str = "fa", *, has_clip: bool = False) -> dict:
    """توضیحِ صادقانه برای «خودکار» وقتی موتورِ واقعی این‌جا معلوم نیست: هر موتورِ ممکن (`AUTO_CANDIDATES`) با «خودش / پس از ساخت»ِ خودش در `alternatives`.

    The honest explanation for «auto» when the real engine is not known here: every possible engine with its own native / post split in `alternatives`.
    `native` / `post` of the top level stay empty (nothing is claimed for an engine that is not chosen yet)."""
    alts = []
    for eng in AUTO_CANDIDATES:
        d = describe(eng, plan, lang, has_clip=has_clip)
        alts.append({"engine": eng, "native": d["native"], "post": d["post"], "uses_reference_clip": d["uses_reference_clip"], "note": d["note"]})
    return {"engine": "auto", "native": [], "post": [], "uses_reference_clip": any(a["uses_reference_clip"] for a in alts),
            "reference_supported": any(ENGINE_SUPPORT[e]["reference"] for e in AUTO_CANDIDATES), "note": AUTO_NOTE["fa" if lang == "fa" else "en"],
            "plan": plan.as_dict(), "alternatives": alts}


def _near_neutral(key: str, value: float) -> bool:
    """True اگر مقدارِ این کلید عملاً تغییری نمی‌دهد."""
    neutral = {"tempo": 1.0, "pause_scale": 1.0}.get(key, 0.0)
    return math.fabs(value - neutral) < (0.01 if key in ("tempo", "pause_scale") else 0.05)
