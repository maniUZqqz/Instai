"""نماهایی که کلیپشان با موتورِ خودِ سیستمِ پردازش ساخته می‌شود: «عمق» (`parallax_25d`)، «مجریِ حرف‌زن» (`talking_video`) و «مجریِ سه‌بعدی» (`three_d`).

چرا (۱۴۰۵/۱۰/۰۷، ایده‌های ۱۷ و ۱۸): این سه روش در فهرست بودند ولی راهِ ساخت نداشتند و همیشه عکسِ ثابت می‌آمد.
  عمق: مدلِ عمق فاصلهٔ هر نقطهٔ عکس را حساب می‌کند و دوربین واقعاً داخلِ عکس جابه‌جا می‌شود (جلو تندتر از عقب)؛ کارِ `image.move`، روی پردازنده، بی کارتِ گرافیک.
  مجری: کی‌فریم یک نفر از نزدیک و رو به دوربین است؛ Wan حرکتِ طبیعی می‌دهد و لب‌ها با روایتِ همان نما هماهنگ می‌شود (کارِ `video.lipsync`، LatentSync 1.5).
  مجریِ سه‌بعدی همان است با ظاهرِ کارتونیِ سه‌بعدی.
ورودی: نما، قسمت، کی‌فریم و روایتِ تأییدشده؛ خروجی: کلیپی که `pipeline.step_clips` به‌نامِ `shot_clip` ثبت می‌کند. همتای NM: `services/video/scene_state.speaker_visual`، `lipsync.py`.
"""
from __future__ import annotations

import copy
import re
import shutil
import tempfile
from pathlib import Path

from django.conf import settings

from instai.assets import storage as asset_storage
from instai.gpu import capabilities, compute, engines
from instai.providers.base import ProviderError
from instai.render import ffmpeg

from . import presenter_look

DEPTH_TECHNIQUES = ("parallax_25d",)
TALK_TECHNIQUES = ("talking_video", "three_d")
CLIP_TECHNIQUES = DEPTH_TECHNIQUES + TALK_TECHNIQUES
#: حرکتِ دوربینِ نما ⇐ حرکت در عمق. «بالا/پایین» جرثقیل است؛ «ثابت» یک نفسِ آرام رو به جلو می‌گیرد تا عمق دیده شود
MOVES = {"zoom_in": "push_parallax", "zoom_out": "dolly_out", "pan_left": "truck_left", "pan_right": "truck_right", "pan_up": "crane_up", "pan_down": "crane_down",
         "static": "push_parallax"}
#: اندازهٔ حرکت (کمترین، افزوده تا شدتِ ۱). سنجیده روی سه کی‌فریم: از ۰٫۴ به بالا لبهٔ چیزهای باریک (نرده، سیم) موج برمی‌دارد؛ حرکتِ پهلو و بالا زودتر
AMOUNT = {"push_parallax": (0.2, 0.18), "dolly_out": (0.2, 0.18), "truck_left": (0.12, 0.14), "truck_right": (0.12, 0.14), "crane_up": (0.12, 0.14), "crane_down": (0.12, 0.14)}
FPS = 30
TALK_FPS = 25                                             # مدلِ لب‌خوانی با ۲۵ قاب در ثانیه آموزش دیده است

#: «نیم‌تنه» با لباسِ بلند تا زانو باز می‌شد و چهره ۱۰۳ پیکسل می‌ماند (لب‌خوانیِ ضعیف)؛ با این جمله‌ها چهره حدودِ دو برابر است
SHOT = ("close-up portrait framed from the chest up at eye level, the face is large in the centre, a little space above the head, the person looks straight into the camera, "
        "calm friendly face, lips together, mouth closed")
LOOK_3D = "stylised 3D animated film character with a natural human face, soft skin shading, detailed hair, warm studio light, high quality 3D render"
TALKING = ("the person talks to the viewer in a calm friendly way, small natural nods, the eyebrows and the shoulders move a little, the person blinks and breathes, "
           "the camera stays still, the person faces the camera, head steady")
_PERSON = re.compile(r"\b(?:wom[ae]n|m[ae]n|girls?|boys?|persons?|presenter|host|teacher|coach|doctor|chef|narrator|reporter|expert)\b", re.I)
_ROOM = re.compile(r"\b(?:in|at|on) (?:a|an|the|his|her|their) (?!front\b|floor\b|hand)[^.]*", re.I)


def voice_gender(shot) -> str:
    """جنسِ صدایی که این نما را می‌گوید («female»، «male»، یا خالی وقتی موتور نمی‌گوید)؛ هرگز خطا نمی‌دهد."""
    from . import voices

    try:
        page = shot.scene.episode.series.page
        return voices.gender(page.characters.filter(name=shot.speaker).first() if shot.speaker else None, page)
    except Exception:  # noqa: BLE001 - نمای نیمه‌کاره: مجری از روی ایده ساخته می‌شود
        return ""


def presenter(shot) -> str:
    """ظاهرِ مجری‌ای که نما شرحش نداده: نقش از عنوان، خلاصه و هدفِ قسمت؛ زن یا مرد از همان‌ها یا از صدای راوی (``presenter_look``)."""
    ep = getattr(getattr(shot, "scene", None), "episode", None)
    idea = "؛ ".join(str(x) for x in (getattr(ep, "title", ""), getattr(ep, "goal", ""), getattr(ep, "logline", "")) if x)
    return re.sub(r"^Candid photo of ", "", presenter_look.look(idea, voice_gender(shot)))


def picture(shot) -> str:
    """پرامپتِ کی‌فریمِ نمای مجری: کادرِ نزدیک، ظاهرِ آدمِ همان نما و جایش؛ حالتِ بدن کنار می‌رود (صورتِ کوچک و نیم‌رخ لب‌خوانی را خراب می‌کند).

    نمایی که آدم ندارد مجری‌اش را از ایدهٔ قسمت می‌گیرد (``presenter``)، در جای همان صحنه."""
    lines = [s.strip(" .") for s in re.split(r"(?<=[.!?])\s+", shot.image_prompt or "") if s.strip(" .")]
    look = next((s for s in lines if _PERSON.search(s)), "")
    rooms = [m.group(0).strip(" ,.") for s in lines if s != look for m in [_ROOM.search(s)] if m]
    room, place = rooms[-1] if rooms else "", presenter_look.place(getattr(getattr(shot, "scene", None), "location", ""))
    return ". ".join(x for x in (LOOK_3D if shot.technique == "three_d" else "", SHOT, look or presenter(shot), (room or place) if look else (place or room)) if x)


#: نمای بعدیِ همان مجری کمی نزدیک‌تر است (برشِ رایجِ ویدیوهای گفت‌وگو)؛ همتای NM: ``apps/content/same_person.same_speaker``
PUNCH_IN = 1.14


def same_presenter(shot, shots, picture_of, out: Path) -> Path | None:
    """کی‌فریمِ مجریِ قسمت را برای نمای بعدیِ همان مجری به کار می‌برد، یک در میان کمی نزدیک‌تر؛ تا در همهٔ فیلم یک نفر باشد، بی کارتِ گرافیک.

    shots: همهٔ نماهای قسمت به ترتیب؛ picture_of(shot) ⇒ مسیرِ کی‌فریمِ جاری یا None. خروجی: ``out`` یا None (اولین نمای این مجری است)."""
    from PIL import Image

    look, before = picture(shot), []
    for s in shots:
        if s.pk == shot.pk:
            break
        if s.technique == shot.technique and picture(s) == look and picture_of(s):
            before.append(picture_of(s))
    if not before:
        return None
    with Image.open(before[0]) as raw:
        im = raw.convert("RGB")
    if len(before) % 2:
        w, h = im.size
        cw, ch = round(w / PUNCH_IN), round(h / PUNCH_IN)
        left, top = (w - cw) // 2, round((h - ch) * 0.15)
        im = im.crop((left, top, left + cw, top + ch)).resize((w, h), Image.LANCZOS)
    im.save(out)
    return out


def available(technique: str) -> bool:
    """آیا همین حالا رایانه‌ای هست که کلیپِ این روش را بسازد؟ (مجری به لب‌خوانی نیاز دارد؛ Wan را `step_clips` جدا می‌پرسد)."""
    if technique in DEPTH_TECHNIQUES:
        return bool(compute.candidates("image.move", {}, needs=[engines.DEPTH], vram_mb=0))
    return bool(compute.candidates("video.lipsync", {}, needs=[engines.LIPS], vram_mb=0))


def wait_if_away(technique: str) -> None:
    """رایانه‌ای که این روش را بلد است فقط الان در دسترس نیست ⇐ کار منتظر می‌ماند (`compute.wait_for_absent`)."""
    compute.wait_for_absent([engines.DEPTH if technique in DEPTH_TECHNIQUES else engines.LIPS])


def _out(res, name: str) -> Path:
    """فایلِ خروجیِ یک کار را به پوشهٔ موقتِ خودِ فراخوان می‌برد."""
    src = res.file(name)
    if src is None:
        raise ProviderError(f"the task returned no {name}", retryable=True)
    final = Path(tempfile.mkdtemp(prefix="clip-", dir=settings.MEDIA_ROOT)) / "clip.mp4"
    shutil.move(str(src), final)
    return final


def depth_clip(ctx, shot, keyframe, seconds: float, *, breath: float = 0.0) -> dict:
    """کلیپِ «عمق» از روی کی‌فریم؛ مدت = مدتِ واقعیِ نما. `breath`: بلندیِ نفسِ آدمِ خواب (`framing.BREATH`). خروجی: همان شکلِ `hero.make_clip`."""
    camera = shot.camera or {}
    move = str(camera.get("move") or "zoom_in")
    least, more = AMOUNT[MOVES.get(move, "push_parallax")]
    amount = round(least + more * (0.0 if move == "static" else max(0.0, min(1.0, float(camera.get("intensity") or 0.5)))), 2)
    res = compute.run_task(ctx, "image.move", {"image": "still.png", "move": MOVES.get(move, "push_parallax"), "amount": amount, "duration": round(seconds + 0.2, 2), "fps": FPS,
                                           **({"breath": breath} if breath else {})},
                           inputs={"still.png": asset_storage.storage.path_for(keyframe.path)})
    try:
        path = _out(res, "move.mp4")
    finally:
        res.cleanup()
    return {"path": path, "device": res.device, "seconds": round(res.seconds, 2), "segments": 1, "colour": {}, "qc": {}, "workflow": "depth_camera", "flf": False,
            "notes": [f"depth camera: {MOVES.get(move, 'push_parallax')} {amount}" + (", asleep: the camera moves inside the picture" if breath else "")]}


def _voice(narration, seconds: float, out: Path) -> Path:
    """روایت با همان سکوتِ آغازِ مونتاژ (`LEAD_IN`) و به طولِ کلیپ، تا لب و صدا در فیلمِ نهایی روی هم بنشینند."""
    from instai.render import assemble as asm

    ms = int(asm.LEAD_IN * 1000)
    ffmpeg.run(["-i", str(asset_storage.storage.path_for(narration.path)), "-af", f"aresample=16000,adelay={ms}:all=1,apad", "-t", f"{seconds:.3f}", "-ac", "1", str(out)])
    return out


def talking_clip(ctx, shot, ep, keyframe, narration, seconds: float, *, prompt: str = "", seed: int, negative_extra: str = "") -> dict:
    """کلیپِ مجری: Wan از کی‌فریم به طولِ روایت، بعد لب‌خوانی. صورتی پیدا نشد ⇒ خطا (نما به عکسِ ثابت می‌رود، نه آدمی که لبش با صدا نمی‌خواند)."""
    from . import hero

    take = copy.copy(shot)                                # نما در پایگاه عوض نمی‌شود؛ فقط این ساخت به طولِ روایت است
    take.duration_sec = max(float(shot.duration_sec), seconds)
    made = hero.make_clip(ctx, take, ep, keyframe, None, prompt=prompt or TALKING, seed=seed, flf=False, negative_extra=negative_extra)
    work = Path(tempfile.mkdtemp(prefix="talk-", dir=settings.MEDIA_ROOT))
    try:
        clip, voice = work / "face.mp4", work / "voice.wav"
        ffmpeg.run(["-i", str(made["path"]), "-an", "-vf", f"fps={TALK_FPS}", "-c:v", "libx264", "-crf", "14", "-pix_fmt", "yuv420p", str(clip)], ctx=ctx)
        _voice(narration, seconds, voice)
        res = compute.run_task(ctx, "video.lipsync", {"video": "face.mp4", "audio": "voice.wav"}, inputs={"face.mp4": clip, "voice.wav": voice})
        try:
            path = _out(res, "lips.mp4")
        finally:
            res.cleanup()
        return {**made, "path": path, "device": "+".join(dict.fromkeys([*made["device"].split("+"), res.device])), "seconds": round(made["seconds"] + res.seconds, 2),
                "workflow": f"{made['workflow']}+latentsync-1.5", "qc": {**(made["qc"] or {}), "lips": res.result.get("lips") or {}}}
    finally:
        shutil.rmtree(work, ignore_errors=True)
        shutil.rmtree(Path(made["path"]).parent, ignore_errors=True)


def needs(technique: str) -> list[str]:
    """توان‌هایی که `fan_out` برای پخش کردنِ این نماها میانِ رایانه‌ها می‌پرسد."""
    return capabilities.needs_for("image.move" if technique in DEPTH_TECHNIQUES else "video.lipsync", {})
