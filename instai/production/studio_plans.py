"""برنامه‌های تأییدشدهٔ استودیو روی فیلم: طراحیِ صدا، گویندگی، تدوین و اصلاحِ رنگ (مرحله‌های `sound_design`، `narration`، `edit`، `grade` ِ نردبان).

تا نسخهٔ ۰٫۳۶ این چهار برنامه نوشته و تأیید می‌شد ولی خطِ تولید هیچ‌کدام را نمی‌خواند. قاعدهٔ حالا: **فقط نسخهٔ تأییدشده** اثر دارد؛ نبودِ برنامه یا برداشتنِ تأیید ⇒ فیلم
دقیقاً مثلِ پیش ساخته می‌شود و هشِ قسمت‌های قدیمی عوض نمی‌شود (`hash_part` خالی است).

| برنامه | اثر | کجا وصل است |
|---|---|---|
| تدوین | مدتِ هر نما و گذارش | `seconds`، `transition` ⇐ `pipeline.shot_specs_full` |
| گویندگی | سرعت (لحنِ نما)، مکثِ بعد از جمله، تلفظِ واژه (فقط در گفتار، نه زیرنویس) | `voicetone/resolve.for_shot`، `ShotSpec.pause`، `spoken` |
| رنگ | فیلترِ رنگِ هر صحنه | `ShotSpec.grade` ⇐ `render/assemble.build_filter` |
| صدا | ردیف‌های میکس، سکوتِ عمدی، بلندیِ هدف (فقط اگر مالک خودش نوشته باشد) | `apply_sound` هنگامِ تأیید، `silences` در `mixing.resolve`، `loudness` |

برنامه‌ای که با نماهای فعلی نمی‌خواند (تعدادِ نماها یا متنِ جمله عوض شده) اعمال نمی‌شود و `report` همین را به هر دو زبان می‌گوید؛ هیچ‌وقت بی‌خبر کنار گذاشته نمی‌شود.

Approved studio plans applied to the film. Only an APPROVED version counts; without one the film (and every old hash) is exactly as before. A plan that no longer fits the shots is
not applied, and `report` says so in both languages.
"""
from __future__ import annotations

import re

from instai.story import services

#: پیش‌تنظیم‌های رنگ (کاتالوگ: studio/ladder_stages.PRESETS)؛ ملایم، تا رنگِ شخصیت‌ها شناختنی بماند
GRADES = {
    "neutral": "",
    "warm_dusk": "colorbalance=rs=0.05:bs=-0.05:rm=0.04:bm=-0.04:rh=0.03:bh=-0.03,eq=saturation=1.05",
    "cold_night": "colorbalance=rs=-0.04:bs=0.06:rm=-0.03:bm=0.05,eq=brightness=-0.03:saturation=0.92",
    "high_contrast": "eq=contrast=1.14:saturation=1.04",
    "faded": "curves=all='0/0.06 0.5/0.5 1/0.94',eq=saturation=0.82",
    "vivid": "eq=contrast=1.04:saturation=1.22",
    "desaturated": "eq=saturation=0.6",
    "tension": "colorbalance=rs=-0.02:gs=0.02:bs=0.03,eq=contrast=1.1:saturation=0.8",
}
#: مکثی که برنامهٔ مشتق‌شده برای همه می‌نویسد؛ یعنی «همان همیشگی» (render/assemble.TAIL)
USUAL_PAUSE = 0.3
#: بیشترین ردیفِ صدایی که از یک برنامه ساخته می‌شود
MAX_TRACKS = 24
_PACE = ((r"خیلی\s*(آهسته|کند|آرام)|very\s*slow", 0.84), (r"خیلی\s*(تند|سریع)|very\s*fast", 1.18), (r"آهسته|کند|آرام|slow", 0.92), (r"تند|سریع|fast|quick", 1.1))
_DIGITS = str.maketrans("۰۱۲۳۴۵۶۷۸۹٫٠١٢٣٤٥٦٧٨٩", "0123456789.0123456789")


KEYS = ("edit", "narration", "grade", "sound_design")


def approved(ep, *keys: str) -> dict:
    """`{کلید: نسخهٔ تأییدشده}` ِ مرحله‌های خواسته‌شدهٔ قسمت (`StageVersion`)؛ مرحلهٔ تأییدنشده در خروجی نیست."""
    from instai.studio.models import StageDoc

    out = {}
    for d in StageDoc.objects.filter(episode=ep, key__in=keys or KEYS, approved_version__gt=0):
        v = d.versions.filter(number=d.approved_version).first()
        if v is not None and isinstance(v.data, dict):
            out[d.key] = v
    return out


def _base(v):
    """نسخه‌ای که برنامه (نه آدم) پیش از این نسخه نوشته بود، یا None؛ با آن معلوم می‌شود مالک واقعاً کدام خانه را عوض کرده است."""
    return v.doc.versions.filter(number__lt=v.number).exclude(author="human").order_by("-number").first()


def pace_of(text: str) -> float | None:
    """«آهسته»، «تند»، «0.9» ⇒ ضریبِ سرعت؛ عادی یا ناشناخته ⇒ None."""
    said = str(text or "").strip().lower().translate(_DIGITS)
    m = re.fullmatch(r"([01]?\.\d+|1|1\.\d+)\s*[x×]?", said)
    if m:
        v = float(m.group(1))
        return round(min(1.4, max(0.7, v)), 2) if abs(v - 1) > 0.005 else None
    return next((v for rx, v in _PACE if re.search(rx, said)), None)


def transition_of(text: str) -> str | None:
    """گذارِ نوشته‌شده ⇒ `cut` یا `crossfade`؛ ناشناخته ⇒ None (گذارِ خودِ نما می‌ماند)."""
    said = str(text or "").strip().lower()
    if re.search(r"cross|dissolve|fade|محو|دیزالو|نرم", said):
        return "crossfade"
    return "cut" if re.search(r"cut|برش|کات", said) else None


def pairs_of(text: str) -> list[tuple[str, str]]:
    """«چغر=چَغَر؛ وب=وِب» ⇒ جفت‌های (واژه، شکلِ گفتن)."""
    out = []
    for part in re.split(r"[؛;،,\n]+", str(text or "")):
        m = re.fullmatch(r"\s*(.+?)\s*(?:=|:|⇐|→|->)\s*(.+?)\s*", part)
        if m and len(m.group(1)) <= 60 and len(m.group(2)) <= 80:
            out.append((m.group(1), m.group(2)))
    return out[:20]


def _same(a: str, b: str) -> bool:
    """آیا دو متن بی توجه به فاصله و نیم‌فاصله یکی است؟"""
    strip = re.compile(r"[\s\u200c]+")
    return strip.sub("", a or "") == strip.sub("", b or "")


def load(ep) -> dict:
    """برنامه‌های تأییدشده، نگاشته روی نماهای فعلی: `{cuts, voice, grade, notes, used}` با کلیدِ pk ِ نما؛ روی همان شیءِ قسمت نگه داشته می‌شود.

    The approved plans mapped onto today's shots, cached on the episode object (`forget` drops it)."""
    got = ep.__dict__.get("_approved_plans")
    if got is not None:
        return got
    out = {"cuts": {}, "voice": {}, "grade": {}, "silence": [], "loudness": None, "notes": [], "used": {}}
    plans = approved(ep)
    if plans:
        shots = services.all_shots(ep)
        for key, fn in (("edit", _edit), ("narration", _narration), ("grade", _grade), ("sound_design", _sound)):
            if key in plans:
                fn(out, shots, plans[key])
    ep.__dict__["_approved_plans"] = out
    return out


def forget(ep) -> None:
    """نگاشتِ نگه‌داشته‌شده را دور می‌اندازد (پس از تأیید یا برداشتنِ تأیید)."""
    ep.__dict__.pop("_approved_plans", None)


def _number(row: dict, key: str):
    """شمارهٔ نما/صحنه در یک ردیف یا None."""
    try:
        return int(float(row.get(key)))
    except (TypeError, ValueError):
        return None


def _float(value) -> float | None:
    """عدد یا None."""
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _edit(out: dict, shots: list, v) -> None:
    """برشِ هر نما. جدولی که برنامه از خودِ نماها ساخته (author=system) آینهٔ همان نماهاست و اثری ندارد؛ فقط خانه‌ای که مالک عوض کرده اعمال می‌شود، و اگر خودِ نما
    بعد از ساختنِ جدول در استوری‌بورد عوض شده باشد، نما برنده است (وگرنه تدوینِ کهنه ویرایشِ تازه‌تر را پس می‌زد)."""
    if v.author == "system":
        return
    rows, base = ({_number(r, "shot"): r for r in (x.data.get("cuts") or []) if isinstance(r, dict)} if x else {} for x in (v, _base(v)))
    if set(rows) != set(range(1, len(shots) + 1)):
        out["notes"].append((f"برنامهٔ تدوین اعمال نشد: برای {len(rows)} نما نوشته شده و قسمت حالا {len(shots)} نما دارد. تدوین را دوباره بسازید و تأیید کنید.",
                             f"The edit plan was not applied: it was written for {len(rows)} shots and the episode now has {len(shots)}. Make and approve it again."))
        return
    moved = []
    for i, s in enumerate(shots, 1):
        now, was = float(s.duration_sec), _float(base.get(i, {}).get("seconds"))
        want = _float(rows[i].get("seconds"))
        sec = now if want is None else round(min(60.0, max(0.5, want)), 2)
        if was is not None and abs(was - now) >= 0.02 and abs(sec - now) >= 0.02:
            moved.append(i)
            sec = now
        cut = {"seconds": sec, "transition": transition_of(rows[i].get("transition")) or (s.transition or "cut")}
        if abs(sec - now) >= 0.02 or cut["transition"] != (s.transition or "cut"):
            out["cuts"][s.pk] = cut
    if moved:
        out["notes"].append((f"مدتِ نمای {'، '.join(map(str, moved[:8]))} از استوری‌بورد گرفته شد، چون بعد از برنامهٔ تدوین عوض شده است.",
                             f"The length of shot {', '.join(map(str, moved[:8]))} was taken from the storyboard: it changed after the edit plan was made."))
    out["used"]["edit"] = len(out["cuts"])


def _narration(out: dict, shots: list, v) -> None:
    """سرعت، مکث و تلفظِ هر جمله؛ جمله‌ای که متنش عوض شده کنار گذاشته و گزارش می‌شود."""
    stale = []
    for r in v.data.get("lines") or []:
        if not isinstance(r, dict):
            continue
        i = _number(r, "shot")
        s = shots[i - 1] if i and 0 < i <= len(shots) else None
        if s is None or not _same(r.get("text"), s.narration):
            stale.append(i or 0)
            continue
        after = _float(r.get("pause_after"))
        pause = 0.0 if after is None else min(10.0, max(0.05, after)) - USUAL_PAUSE
        row = {"speed": pace_of(r.get("pace")), "pause": round(pause, 2), "say": pairs_of(r.get("pronunciation"))}
        if row["speed"] or abs(row["pause"]) >= 0.02 or row["say"]:
            out["voice"][s.pk] = row
    if stale:
        where = "، ".join(str(i) for i in stale[:8])
        out["notes"].append((f"برنامهٔ گویندگی برای نمای {where} اعمال نشد، چون متنِ آن بعد از تأیید عوض شده است.",
                             f"The narration plan was not applied to shot {', '.join(str(i) for i in stale[:8])}: its text changed after the approval."))
    out["used"]["narration"] = len(out["voice"])


def _grade(out: dict, shots: list, v) -> None:
    """پیش‌تنظیمِ رنگِ صحنه برای همهٔ نماهایش؛ موشن‌گرافیک رنگِ طراحیِ خودش را نگه می‌دارد."""
    by_scene = {_number(r, "scene"): str(r.get("preset") or "") for r in v.data.get("scenes") or []}
    for s in shots:
        chain = GRADES.get(by_scene.get(s.scene.index, ""), "")
        if chain and s.technique != "motion_graphics":
            out["grade"][s.pk] = chain
    out["used"]["grade"] = len(out["grade"])


def _sound(out: dict, shots: list, v) -> None:
    """سکوت‌های عمدی و بلندیِ هدف؛ ردیف‌های صدا را `apply_sound` هنگامِ تأیید می‌سازد."""
    starts = _planned_starts(shots)
    for r in v.data.get("cues") or []:
        if r.get("kind") == "silence":
            a, b = _span(r, shots, starts)
            if b is not None and 0.2 <= b - a <= 20:
                out["silence"].append((round(a, 2), round(b, 2)))
    lufs, base = _float(v.data.get("loudness_target")), _base(v)
    if v.author == "human" and lufs is not None and -24 <= lufs <= -9 and (base is None or _float(base.data.get("loudness_target")) != lufs):
        out["loudness"] = lufs                 # فقط عددی که مالک خودش نوشته؛ عددِ مدل جای تنظیمِ صفحه را نمی‌گیرد
    out["used"]["sound_design"] = len(v.data.get("cues") or [])


def _planned_starts(shots: list) -> list[float]:
    """شروعِ هر نما روی زمانِ برنامه (جمعِ مدت‌های استوری‌بورد) و در آخر، کلِ مدت."""
    t, out = 0.0, []
    for s in shots:
        out.append(round(t, 3))
        t += float(s.duration_sec)
    return [*out, round(t, 3)]


def _span(r: dict, shots: list, starts: list[float]) -> tuple[float, float | None]:
    """بازهٔ یک نشانهٔ صدا روی زمانِ برنامه. مدل گاهی زمان را از اولِ نما می‌نویسد و گاهی از اولِ قسمت؛ هر دو فهمیده می‌شود."""
    a, b, i = max(0.0, _float(r.get("start_sec")) or 0.0), _float(r.get("end_sec")), _number(r, "shot") or 0
    if 0 < i <= len(shots) and a < starts[i - 1] - 0.5:            # زمانِ داخلِ نما
        a, b = a + starts[i - 1], (b + starts[i - 1] if b is not None else None)
    return a, (b if b is None or b > a else None)


# ------------------------------------------------------------------ what the production line asks

def seconds(shot, ep) -> float:
    """مدتِ نما با برنامهٔ تدوین (روایتِ بلندتر باز هم برنده است)."""
    cut = load(ep)["cuts"].get(shot.pk)
    return cut["seconds"] if cut else float(shot.duration_sec)


def transition(shot, ep) -> str:
    """گذارِ نما با برنامهٔ تدوین."""
    cut = load(ep)["cuts"].get(shot.pk)
    return cut["transition"] if cut else (shot.transition or "cut")


def pause(shot, ep) -> float:
    """چند ثانیه بیشتر (یا کمتر) از همیشه بعد از این جمله مکث شود."""
    return (load(ep)["voice"].get(shot.pk) or {}).get("pause", 0.0)


def length(shot, ep, narration=None) -> float:
    """مدتِ واقعیِ نما در مونتاژ: برنامهٔ تدوین، روایت و مکثِ بعد از آن (قاعدهٔ `render/assemble.shot_duration`). `narration`: داراییِ روایت یا None.

    The length assembly gives a shot. Every caller that has to know it before the render (hero clips, motion graphics, puppets) asks here."""
    from instai.render import assemble as asm

    return asm.shot_duration(asm.ShotSpec(key=str(shot.pk), duration=seconds(shot, ep), audio="x" if narration else None,
                                          audio_duration=(narration.duration_sec or 0.0) if narration else 0.0, pause=pause(shot, ep)))


def grade(shot, ep) -> str:
    """زنجیرهٔ فیلترِ رنگِ صحنهٔ این نما یا ""."""
    return load(ep)["grade"].get(shot.pk, "")


def tone(shot, ep) -> dict:
    """بخشِ لحن از برنامهٔ گویندگی (فقط سرعت)، پیش از جایگزینِ خودِ نما."""
    speed = (load(ep)["voice"].get(shot.pk) or {}).get("speed")
    return {"speed": speed} if speed else {}


def spoken(shot, ep) -> str:
    """متنی که گفته می‌شود: روایت با تلفظ‌های برنامه؛ زیرنویس همان متنِ اصلی می‌ماند."""
    text = shot.narration
    for word, say in (load(ep)["voice"].get(shot.pk) or {}).get("say", []):
        text = re.sub(rf"(?<![\w\u200c]){re.escape(word)}(?![\w])", lambda _m, say=say: say, text)
    return text


def loudness(ep) -> float | None:
    """بلندیِ هدفی که مالک در طراحیِ صدا نوشته و تأیید کرده، یا None."""
    return load(ep)["loudness"]


def real_time(t: float, shots: list, timeline: list[dict]) -> float:
    """زمانِ برنامه ⇒ زمانِ فیلمِ ساخته‌شده (روایت نماها را دراز می‌کند و همهٔ زمان‌های بعد جابه‌جا می‌شوند)."""
    starts = _planned_starts(shots)
    for k, row in enumerate(timeline):
        a, b = starts[k], starts[k + 1]
        if t < b or k == len(timeline) - 1:
            part = 0.0 if b <= a else min(1.0, max(0.0, (t - a) / (b - a)))
            return round(row["start"] + part * row["duration"], 3)
    return t


def silences(ep, shots: list, timeline: list[dict]) -> list[tuple[float, float]]:
    """سکوت‌های عمدی روی زمانِ فیلم: موسیقی و فضا در این بازه‌ها خاموش می‌شوند؛ گفتار و افکت نه."""
    return [(real_time(a, shots, timeline), real_time(b, shots, timeline)) for a, b in load(ep)["silence"]]


def hash_part(ep) -> list:
    """آنچه از برنامه‌ها به هشِ خطِ زمانی می‌رود؛ بی برنامه ⇒ خالی، پس فیلم‌های قدیمی کهنه نمی‌شوند.
    سرعت و تلفظ از راهِ هشِ روایت می‌آیند (فایلِ صدا عوض می‌شود) و اینجا تکرار نمی‌شوند."""
    p = load(ep)
    part = {"cuts": sorted(p["cuts"].items()), "pause": sorted((k, v["pause"]) for k, v in p["voice"].items() if v["pause"]), "grade": sorted(p["grade"].items()),
            "silence": p["silence"], "loudness": p["loudness"]}
    return ["plans", part] if any(part.values()) else []


def report(ep) -> list[tuple[str, str, str]]:
    """آنچه از برنامه‌ها اعمال شد یا نشد: `[(فارسی، انگلیسی، سطح)]` برای گزارشِ کارِ مونتاژ."""
    p = load(ep)
    out = [(fa, en, "warning") for fa, en in p["notes"]]
    if p["cuts"]:
        out.append((f"برنامهٔ تدوین: مدت یا گذارِ {len(p['cuts'])} نما از برنامهٔ تأییدشده آمد.", f"Edit plan: the length or transition of {len(p['cuts'])} shot(s) comes from the approved plan.", "info"))
    if p["grade"]:
        out.append((f"اصلاحِ رنگ روی {len(p['grade'])} نما نشست.", f"The colour grade was applied to {len(p['grade'])} shot(s).", "info"))
    if p["voice"]:
        out.append((f"برنامهٔ گویندگی: سرعت، مکث یا تلفظِ {len(p['voice'])} جمله.", f"Narration plan: pace, pause or pronunciation of {len(p['voice'])} line(s).", "info"))
    if p["silence"]:
        out.append((f"{len(p['silence'])} سکوتِ عمدی در موسیقی.", f"{len(p['silence'])} deliberate silence(s) in the music.", "info"))
    return out


# ------------------------------------------------------------------ sound design => mix tracks

def apply_sound(ep) -> dict:
    """طراحیِ صدای تأییدشده را به ردیف‌های میکس تبدیل می‌کند (هنگامِ تأیید؛ `studio/ladder._side_effects`). زمان‌ها روی زمانِ برنامه می‌مانند و `mixing.resolve` آن‌ها را به زمانِ فیلم می‌برد.

    ردیف‌های خودکارِ قبلی (`origin` = auto یا plan) جایشان را به برنامه می‌دهند؛ ردیفی که همان نوع و همان متن را دارد فایلِ ساخته‌شده‌اش را نگه می‌دارد. ردیفِ دستی، ردیفِ
    ویرایش‌شده و صدای خودِ کاربر هرگز دست نمی‌خورد، و اگر موسیقیِ خودش هست موسیقیِ برنامه اضافه نمی‌شود. خروجی: {"made", "kept"}.

    Turn the approved cue sheet into mix tracks. Earlier automatic tracks give way; a track with the same kind and prompt keeps its audio; hand-made, edited and uploaded tracks stay."""
    from .models import MixTrack

    v = approved(ep, "sound_design").get("sound_design")
    shots = services.all_shots(ep)
    if v is None or not shots:
        return {"made": 0, "kept": 0}
    starts = _planned_starts(shots)
    old = list(ep.mix_tracks.filter(origin__in=MixTrack.AUTOMATIC))
    mine = list(ep.mix_tracks.exclude(origin__in=MixTrack.AUTOMATIC))
    own_music = any(t.kind == "music" for t in mine)
    wanted = []
    for r in v.data.get("cues") or []:
        row = _track_fields(r, shots, starts) if isinstance(r, dict) else None
        if row and not (row["kind"] == "music" and own_music) and not any((t.kind, t.prompt) == (row["kind"], row["prompt"]) for t in mine):
            wanted.append(row)
    kept = 0
    for row in wanted[:MAX_TRACKS]:
        same = next((t for t in old if (t.kind, t.prompt) == (row["kind"], row["prompt"])), None)
        if same is None:
            MixTrack.objects.create(episode=ep, **row)
            continue
        old.remove(same)
        MixTrack.objects.filter(pk=same.pk).update(**row)
        kept += 1
    if wanted:
        MixTrack.objects.filter(pk__in=[t.pk for t in old]).delete()
    return {"made": len(wanted[:MAX_TRACKS]) - kept, "kept": kept}


def _track_fields(r: dict, shots: list, starts: list[float]) -> dict | None:
    """یک نشانهٔ صدا ⇒ ستون‌های `MixTrack` یا None (سکوت، نوعِ ناشناخته، بی متن). موسیقی و فضا بسترند؛ افکت و فولی به نمای خودشان بسته می‌شوند."""
    kind = {"ambience": "ambience", "music": "music", "sfx": "sfx", "foley": "sfx"}.get(str(r.get("kind") or ""))
    prompt = str(r.get("prompt") or r.get("description") or "").strip()
    if not kind or not prompt:
        return None
    a, b = _span(r, shots, starts)
    gain = _float(r.get("gain_db"))
    row = {"kind": kind, "prompt": prompt, "label": str(r.get("description") or prompt).strip()[:160], "origin": "plan", "duck": kind != "sfx", "shot": None, "start_sec": round(a, 2),
           "end_sec": None if b is None or b >= starts[-1] - 1.0 else round(b, 2),
           "gain_db": {"music": -22.0, "ambience": -27.0, "sfx": -12.0}[kind] if gain is None else min(0.0, max(-45.0, gain)),
           "fade_in": {"music": 1.0, "ambience": 0.8, "sfx": 0.02}[kind], "fade_out": {"music": 2.0, "ambience": 0.8, "sfx": 0.15}[kind]}
    if kind == "sfx":
        i = _number(r, "shot") or 0
        k = i - 1 if 0 < i <= len(shots) else max(j for j in range(len(shots)) if starts[j] <= a)
        row.update(shot=shots[k], start_sec=round(max(0.0, a - starts[k]), 2), end_sec=None)
    return row
