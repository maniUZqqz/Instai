"""«نمای اکشن» (`action`): نبرد، تعقیب و ضربه به شیوهٔ انیمه؛ چند نقاشیِ ثابت + حرکت، دوربین، جلوه و صدا که همه با کد ساخته می‌شود.

چرا (۱۴۰۵/۱۰/۰۹): هدفِ مالک «اکشنِ خوب، مثلِ انیمه‌های امروزی» است. مدلِ ویدیو در حرکتِ تند دست و صورت را به هم می‌ریزد و هر پنج ثانیه‌اش پنج دقیقه کارتِ گرافیک می‌خواهد.
انیمه هم در نماهای تند نقاشیِ ثابت را زنده می‌کند: شخصیت و زمینه جدا، خطِ سرعت، هاله، قابِ سیاه‌وسفیدِ ضربه، برشِ تند. نقاشیِ خوب را مدلِ عکس می‌کشد و باقی کارِ ماست.

راه: ۱) `scene_of` از وصفِ نما می‌فهمد قهرمان کیست، حریف کیست، کجاست و رنگِ نیرویش چیست. ۲) `beats` طولِ نما را میانِ ضرب‌ها بخش می‌کند. ۳) `drawings` برای همان ضرب‌ها
نقاشی می‌خواهد: اول برگهٔ قهرمان، بقیه از روی همان (همان چهره و لباس)، روی زمینهٔ یک‌دستِ سبز یا سرخابی؛ هر نقاشی در قسمت نگه داشته می‌شود و نمای بعدی دوباره نمی‌کشد.
۴) کارِ `image.action` روی پردازندهٔ سیستمِ پردازش فیلم و صدا را می‌سازد (``gpu/action_engine.py``). فراخوان: ``pipeline.step_clips``؛ صدا: ``mixing.resolve``؛ انتخابِ نما: ``agents/fights.py``."""
from __future__ import annotations

import hashlib
import re
import shutil
import tempfile
from pathlib import Path

from django.conf import settings

from instai.agents import fights
from instai.assets import storage as asset_storage
from instai.assets.models import Asset
from instai.gpu import compute, engines
from instai.providers.base import ProviderError

TECHNIQUES = ("action",)
WORKFLOW = "flux2_klein_refs"
#: با هر تغییری در شکلِ نقاشی‌ها یا موتور یکی بالا می‌رود تا کلیپ‌ها از نو ساخته شوند
RECIPE = 1
#: شمارهٔ خودِ کلیپ: فقط نقاشی‌هایی که متنشان عوض شده از نو کشیده می‌شوند، ولی کلیپ حتماً از نو. ۲: پس‌زمینهٔ نبرد بی‌آدم شد
CUT = 2
CEL, SOUND = "action_cel", "action_sound"
KEYS = {"green": "bright green", "magenta": "bright magenta"}
LINE = "high-budget action animation key frame, dynamic pose, confident line art with varied line weight, hard two-tone cel shading, strong rim light, deep contrast, no text, no watermark"
SAME = "The same character as in image 1: the same face, the same hair, the same clothes, the same colours. Now in a completely new body position. "
ALONE = "The whole figure is isolated on a plain solid flat {key} background, no ground, no shadow, nothing else in the picture"

#: نقش ⇐ (اندازه، از روی کدام نقاشی، وصف). `{who}` ظاهرِ قهرمان، `{foe}` حریف، `{place}` جا. وصف‌ها همان‌هایی است که روی نمونهٔ ۱۴۰۵/۱۰/۰۹ جواب داد
ROLES = {
    "sheet": ((832, 1216), "", "Full body, head to feet, seen from the front. {who}, standing firmly with feet apart, fists closed at the sides, calm cold stare. {alone}."),
    "stare": ((832, 1472), "sheet", "Extreme close-up of only the eyes and the bridge of the nose, filling the frame; fierce eyes looking straight at the viewer, coloured light from below reflecting in the irises, dark background."),
    "charge": ((1024, 1216), "sheet", "Full body, low camera angle: crouching in a deep fighting stance facing the viewer, left hand forward with open palm, right fist pulled far back at the hip, clothes blown backwards, teeth clenched. {alone}."),
    "fly": ((1408, 896), "sheet", "Side view, full body in the air, flying from left to right, the whole body stretched in one line, right arm fully extended to the right with a closed fist, left arm back, legs trailing to the left, clothes streaming to the left. {alone}."),
    "strike": ((1024, 1216), "sheet", "Extreme foreshortening: flying straight towards the viewer, one huge right fist in the foreground punching at the camera, the body small behind it, clothes streaming behind, shouting. {alone}."),
    "back": ((832, 1216), "sheet", "Full body seen from behind: standing with the back to the viewer, head turned slightly to the side, clothes blowing to the right, one fist closed. {alone}."),
    "foe": ((1088, 1088), "", "{foe}, looming and roaring, leaning forward to the left with both arms raised, seen from a low angle, whole upper body. {alone}."),
    "foe_hit": ((1088, 1088), "foe", "The same opponent as in image 1, the same head, the same body, the same colours. Now hit in the face and thrown backwards to the right, head snapped back, arms flung out. {alone}."),
    "place": ((1088, 1088), "", "Background painting of a deserted place: {place}, low camera angle, strong perspective towards the horizon, dramatic sky."),
    "after": ((832, 1472), "", "Background painting of a deserted place: {place}, a crater in the ground in front, drifting smoke, the clouds opening with the first pale light, wide low angle."),
}
#: ضرب ⇐ نقاشی‌هایش (حریف اگر نباشد نقاشی‌اش هم خواسته نمی‌شود)
NEEDS = {"stare": ("stare",), "face_off": ("foe", "back", "place"), "charge": ("charge", "place"), "dash": ("fly", "place"), "strike": ("strike", "place"),
         "flash": ("fly", "place"), "impact": ("fly", "foe_hit", "place"), "after": ("back", "after")}
#: ضرب ⇐ (درازای طبیعی به ثانیه، آیا کش می‌آید)
LENGTH = {"stare": (1.4, True), "face_off": (1.7, True), "charge": (1.5, True), "dash": (0.67, False), "strike": (0.62, False), "flash": (0.17, False), "impact": (1.6, True), "after": (2.4, True)}
ORDER = tuple(LENGTH)


def is_action(shot) -> bool:
    """آیا این نما با موتورِ اکشن ساخته می‌شود؟"""
    return getattr(shot, "technique", "") in TECHNIQUES


def available() -> bool:
    """آیا همین حالا رایانه‌ای هست که نقاشی بکشد و رایانه‌ای که فیلمِ اکشن را بسازد؟"""
    return compute.workflow_available(WORKFLOW) and bool(compute.candidates("image.action", {}, needs=[engines.ACTION], vram_mb=0))


def wait_if_away() -> None:
    """رایانه‌ای که نمای اکشن را بلد است فقط الان در دسترس نیست ⇐ کار منتظر می‌ماند (`compute.wait_for_absent`)."""
    compute.wait_for_absent([f"comfy:{WORKFLOW}"])
    compute.wait_for_absent([engines.ACTION])


def beats(seconds: float, rival: bool) -> list[dict]:
    """طولِ نما ⇐ ضرب‌ها [{"name", "seconds"}] به ترتیب. نمای کوتاه فقط جهش و ضربه است؛ هرچه بلندتر، نگاه، رویارویی و آرامشِ بعد هم می‌آید. جمعِ ثانیه‌ها درست همان طولِ نماست."""
    seconds = max(1.6, float(seconds))
    names = ["strike", "flash", "impact"]
    for name, least in (("dash", 2.8), ("charge", 4.2), ("face_off", 6.0 if rival else 1e9), ("after", 8.0 if rival else 6.4), ("stare", 9.6 if rival else 8.0)):
        if seconds >= least:
            names.append(name)
    names.sort(key=ORDER.index)
    fixed = sum(LENGTH[n][0] for n in names if not LENGTH[n][1])
    loose = sum(LENGTH[n][0] for n in names if LENGTH[n][1])
    k = (seconds - fixed) / loose
    return [{"name": n, "seconds": round(LENGTH[n][0] * (k if LENGTH[n][1] else 1.0), 4)} for n in names]


def scene_of(shot) -> dict:
    """قهرمان، حریف، جا و رنگِ نیرو از روی همین نما: {"who", "foe", "place", "colour", "rival", "key"}. حریف نبود ⇒ خالی (ضربه در هوا می‌خورد).

    ظاهرِ قهرمان همان جمله‌ای است که ``agents/cast.py`` برای همهٔ نماهای فیلم گذاشته؛ پس همان آدمِ نماهای دیگر می‌جنگد."""
    from . import depth_shots, same_person

    cast = same_person.cast_of(shot)
    text = " ".join(str(x or "") for x in (shot.image_prompt, shot.description if re.search("[A-Za-z]{4}", shot.description or "") else "", shot.motion))
    for look in cast:
        text = text.replace(look, " ")
    who = cast[0] if cast else fights.hero(text) or depth_shots.presenter(shot)
    foe = cast[1] if len(cast) > 1 else fights.rival(text)
    where = fights.place(text) or re.sub(r"^Behind the person, softly out of focus: ", "", depth_shots.presenter_look.place(getattr(getattr(shot, "scene", None), "location", ""))) or fights.ANYWHERE
    colour, rival = fights.colours(text)
    return {"who": who, "foe": foe, "place": where, "colour": colour, "rival": rival, "key": "magenta" if fights.GREEN.search(f"{who} {foe}") else "green"}


def drawings(scene: dict, plan: list[dict]) -> list[str]:
    """نقش‌هایی که این ضرب‌ها نقاشی می‌خواهند، به ترتیبِ کشیدن (اول آن‌هایی که بقیه از رویشان کشیده می‌شوند)."""
    want = {r for b in plan for r in NEEDS[b["name"]] if scene["foe"] or not r.startswith("foe")}
    want |= {ROLES[r][1] for r in want} - {""}
    return [r for r in ROLES if r in want]


def prompt_of(role: str, scene: dict, style: str) -> str:
    """وصفِ یک نقاشی برای مدلِ عکس (سبکِ صفحه در آخر)."""
    from instai.styles import empty_place
    from instai.styles.modest import modest_people

    text = ROLES[role][2].format(who=scene["who"], foe=scene["foe"], place=scene["place"], alone=ALONE.format(key=KEYS[scene["key"]]))
    text = (SAME if ROLES[role][1] == "sheet" else "") + text
    if role in ("place", "after"):
        # «ژستِ پویا» و «بی آدم» در متن، خودش آدم می‌آورد: در «آخرین چراغ» مردِ غریبه‌ای جای دیو پشتِ قهرمان ایستاد (۱۴۰۵/۱۰/۱۰)
        return f"{text} {', '.join(x for x in (empty_place.DESERTED, empty_place.style(style), empty_place.style(LINE)) if x)}"
    glow = f" Rim light in the colour {fights.name_of(scene['rival' if role.startswith('foe') else 'colour'])}."
    return modest_people(f"{text}{glow} {', '.join(x for x in (style, LINE) if x)}")


def plain_ground(path: Path, key: str) -> bool:
    """آیا شخصیت واقعاً روی زمینهٔ یک‌دست است؟ دورِ قاب باید بیشترش رنگِ زمینه باشد و وسطش نه؛ وگرنه بریدنِ شخصیت از زمینه خراب می‌شود."""
    from PIL import Image

    with Image.open(path) as im:
        a = im.convert("RGB").resize((64, 64))
    is_key = lambda p: (p[1] - max(p[0], p[2]) if key == "green" else min(p[0], p[2]) - p[1]) > 60      # noqa: E731
    seen = [[is_key(a.getpixel((x, y))) for x in range(64)] for y in range(64)]
    ring = [seen[y][x] for y in range(64) for x in range(64) if min(x, y, 63 - x, 63 - y) < 2]
    return sum(ring) >= 0.55 * len(ring) and sum(map(sum, seen)) <= 0.94 * 64 * 64


def _key(ep, role: str, scene: dict, style: str) -> str:
    """نشانیِ یک نقاشی: همان قهرمان، حریف، جا و سبک در همین قسمت ⇒ همان نقاشی."""
    return hashlib.sha256("|".join(map(str, (RECIPE, ep.pk, role, prompt_of(role, scene, style), prompt_of(ROLES[role][1], scene, style) if ROLES[role][1] else ""))).encode()).hexdigest()


def _draw(ctx, ep, role: str, scene: dict, style: str, ready: dict[str, Path], face: Path | None) -> Path:
    """یک نقاشی: اگر در این قسمت هست همان، وگرنه می‌کشد (زمینه یک‌دست نبود ⇒ تا دو بارِ دیگر با بذرِ تازه)."""
    from . import same_person

    key = _key(ep, role, scene, style)
    row = next((a for a in Asset.objects.filter(episode=ep, role=CEL, input_hash=key).order_by("-id") if asset_storage.storage.exists(a.path)), None)
    if row is not None:
        return Path(asset_storage.storage.path_for(row.path))
    (width, height), source, _text = ROLES[role]
    inputs = {"prompt": prompt_of(role, scene, style), "seed": int(key[:7], 16), "width": width, "height": height}
    files = {}
    if source:
        files["ref.png"], inputs["image"] = ready[source], "@input:ref.png"
    elif role == "sheet" and face is not None:                               # چهره‌ای که بقیهٔ فیلم از روی آن کشیده شده
        files["ref.png"], inputs["image"] = face, "@input:ref.png"
        inputs["prompt"] = SAME + inputs["prompt"]
    work = Path(tempfile.mkdtemp(prefix="cel-", dir=settings.MEDIA_ROOT))
    try:
        for turn in range(3):
            ctx.check()
            target, ask = work / f"{turn}.png", {**inputs, "seed": inputs["seed"] + 100 * turn}
            if same_person._paint(ctx, ask, files, target) and (role in ("stare", "place", "after") or plain_ground(target, scene["key"])):
                asset = asset_storage.register(target, f"episodes/{ep.pk}/action/{role}-{key[:12]}.png", kind="image", role=CEL, page=ep.series.page, episode=ep, input_hash=key,
                                               provenance={"provider": "comfyui", "engine": "comfyui", "workflow": WORKFLOW, "prompt": ask["prompt"], "seed": ask["seed"], "job_id": ctx.job.pk, "note": f"action drawing: {role}"})
                return Path(asset_storage.storage.path_for(asset.path))
        raise ProviderError(f"the action drawing '{role}' has no plain background", retryable=False, code="action_drawing")
    finally:
        shutil.rmtree(work, ignore_errors=True)


def style_of(ep) -> str:
    """سبکِ صفحه برای نقاشی‌ها."""
    from . import pipeline

    return pipeline.style_prompt(ep)


def hash_parts(shot, ep, seconds: float) -> list:
    """آنچه اگر عوض شود کلیپِ اکشن از نو ساخته می‌شود."""
    scene = scene_of(shot)
    return [RECIPE, CUT, scene, beats(seconds, bool(scene["foe"])), style_of(ep)]


def frame_of(ep) -> tuple[int, int, float]:
    """اندازه و آهنگِ قابِ فیلمِ نهایی: کلیپ درست با همان ساخته می‌شود تا خط‌ها نرم نشوند و قابِ میانی لازم نباشد."""
    from . import pipeline

    o = pipeline.render_options(ep, pipeline.FINAL)
    return o.width, o.height, float(o.fps)


def make_clip(ctx, shot, ep, seconds: float, face: Path | None = None) -> dict:
    """کلیپ و صدای یک نمای اکشن. خروجی همان شکلِ ``hero.make_clip`` به‌علاوهٔ `sound` (فایلِ صدا، کنارِ کلیپ)."""
    scene, style = scene_of(shot), style_of(ep)
    plan = beats(seconds, bool(scene["foe"]))
    ready: dict[str, Path] = {}
    roles = drawings(scene, plan)
    for n, role in enumerate(roles):
        ctx.progress(0.7 * n / len(roles), f"action drawing {n + 1}/{len(roles)}")
        ready[role] = _draw(ctx, ep, role, scene, style, ready, face)
    pics = {**{r: r for r in ready if r != "sheet"}, **({"lunge": "fly"} if "fly" in ready else {})}
    width, height, fps = frame_of(ep)
    ctx.progress(0.75, "drawing the action")
    res = compute.run_task(ctx, "image.action", {"width": width, "height": height, "fps": fps, "beats": plan, "pics": {k: f"{v}.png" for k, v in pics.items()}, "colour": scene["colour"], "rival": scene["rival"],
                                                 "key": scene["key"], "timeout": 3600}, inputs={f"{r}.png": ready[r] for r in set(pics.values())})
    try:
        video, sound = res.file("action.mp4"), res.file("action.wav")
        if video is None or sound is None:
            raise ProviderError("the action engine returned no film", retryable=True)
        work = Path(tempfile.mkdtemp(prefix="clip-", dir=settings.MEDIA_ROOT))
        shutil.move(str(video), work / "clip.mp4")
        shutil.move(str(sound), work / "sound.wav")
    finally:
        res.cleanup()
    return {"path": work / "clip.mp4", "sound": work / "sound.wav", "device": res.device, "seconds": round(res.seconds, 2), "segments": len(plan), "colour": {}, "qc": {}, "workflow": "anime_action", "flf": False,
            "notes": ["action: " + ", ".join(b["name"] for b in plan) + (f"; against {scene['foe'][:60]}" if scene["foe"] else "")]}


def face_of(shot, ep, picture_of, everyone: list) -> Path | None:
    """عکسی که قهرمانِ این نما از رویش کشیده می‌شود: چهرهٔ مرجعِ فیلم، وگرنه کی‌فریمِ همین نما وقتی فقط یک نفر دارد."""
    from . import same_person

    look = next(iter(same_person.cast_of(shot)), "")
    if look:
        row = next((a for a in Asset.objects.filter(page_id=ep.series.page_id, role="reference", input_hash=same_person._portrait_key(ep, look, style_of(ep))).order_by("-id") if asset_storage.storage.exists(a.path)), None)
        if row is not None:
            return Path(asset_storage.storage.path_for(row.path))
        other = next((picture_of(o) for o in everyone if same_person.cast_of(o) == [look] and picture_of(o)), None)
        return Path(other) if other else None
    return None


def sounds(ep, specs, timeline: list[dict], shots: list) -> list[dict]:
    """صدای نماهای اکشن روی خطِ زمان (همان شکلِ ``mixing.resolve``). فقط وقتی کلیپِ خودش در فیلم است؛ زیرِ گفتار آرام‌تر می‌شود."""
    out, at = [], {s.key: (s, t) for s, t in zip(specs, timeline)}
    for shot in shots:
        spec, t = at.get(str(shot.pk), (None, None))
        if spec is None or not is_action(shot) or not spec.video:
            continue
        a = Asset.objects.filter(shot=shot, role=SOUND, is_current=True).order_by("-id").first()
        if a is None or not asset_storage.storage.exists(a.path):
            continue
        end = min(t["end"], t["start"] + (a.duration_sec or t["end"] - t["start"]))
        out.append({"file": str(asset_storage.storage.path_for(a.path)), "kind": "sfx", "start": round(t["start"], 3), "end": round(end, 3), "gain_db": -9.0 if (shot.narration or "").strip() else -3.0,
                    "duck": bool((shot.narration or "").strip()), "fade_in": 0.01, "fade_out": 0.25, "loop": False, "id": f"action-{shot.pk}", "label": "action"})
    return out
