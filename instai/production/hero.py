"""نماهای قهرمان: ویدئوی Wan 2.2 از یک کیفریمِ مرجعِ تأییدشده، گذارِ فریمِ اول/آخر، ادامهٔ زنجیره‌ای، هم‌رنگ‌سازی با مرجع و کنترلِ کیفیتِ شباهت با کیفریم و برگهٔ شخصیت. همه از `gpu/compute.run_task` می‌گذرند. فراخوان: production/pipeline.step_clips.

Hero shots: Wan 2.2 image-to-video from an approved reference keyframe, first/last-frame transitions, chained extension, colour match
to the reference and an embedding-similarity QC against the keyframe and the character sheet. Every ComfyUI call goes through the GPU
router (`gpu.compute`), so shots of one episode - or of two episodes - run on this PC and on a worker PC at the same time."""
from __future__ import annotations

import math
import re
import shutil
import tempfile
from pathlib import Path

from django.conf import settings

from instai.assets import storage as asset_storage
from instai.gpu import compute
from instai.providers.base import ProviderError
from instai.providers.comfy.workflows import get_workflow
from instai.render import colormatch, ffmpeg

from . import autofix, consistency
from instai.production import shape

HERO_TECHNIQUES = ("wan_i2v", "wan_flf")
FPS = 16
SEG_MAX_FRAMES = 81                       # ~5 s at 16 fps: what one Wan pass makes
VIDEO_SUFFIX = (".mp4", ".webm", ".mov", ".mkv")
IMAGE_SUFFIX = (".png", ".jpg", ".jpeg", ".webp")
ANIME_WORKFLOW = {"wan22": "wan22_i2v_a14b_fp8", "anisora": "anisora_v32_i2v_gguf", "animegen": "animegen_i2v_gguf"}
FLF_WORKFLOW = "wan22_flf_a14b_fp8"
REF_WORKFLOWS = ("qwen_image_edit_ref", "flux_dev_fp8_img2img")     # preferred first; availability decides
NEG = "flicker, jitter, sudden camera shake, morphing, unstable identity, blurry, low quality, deformed, extra limbs, subtitles, watermark, text artifacts"


# ------------------------------------------------------------------ which models

def anime_model(page) -> str:
    """مدلِ انیمهٔ انتخاب‌شدهٔ صفحه (پیش‌فرض wan22)."""
    from .models import PageProductionConfig

    cfg = PageProductionConfig.objects.filter(page=page).first()
    return cfg.anime_model if cfg and cfg.anime_model in ANIME_WORKFLOW else "wan22"


def i2v_workflow(page) -> tuple[str, str | None]:
    """`(شناسهٔ workflow، یادداشت)`؛ پیش‌فرضِ انیمهٔ صفحه (با رأیِ مقایسه) اگر دستگاهی بتواند، وگرنه Wan 2.2 ساده.

    (workflow id, note). The page's anime default (set by the comparison vote) if a device can run it, else plain Wan 2.2."""
    want = ANIME_WORKFLOW[anime_model(page)]
    if want != ANIME_WORKFLOW["wan22"] and not compute.workflow_available(want):
        return ANIME_WORKFLOW["wan22"], f"{want} is not available on any PC; plain Wan 2.2 used"
    return want, None


def acted(shot, ep) -> bool:
    """نمای «عروسکی» که شخصیتش هنوز عروسک ندارد: در نسخهٔ نهایی خودِ عکسِ شخصیت با مدلِ ویدیو جان می‌گیرد (نه عکسِ ثابت با حرکتِ دوربین).

    A puppet shot whose character has no rig yet: the final version animates the character's own picture with the video model."""
    from . import puppet

    return shot.technique == "puppet_2d" and puppet.rig_for_shot(shot, ep)[0] is None


def rests(shot, ep) -> bool:
    """نمایی که فقط یک آدمِ خواب دارد: کلیپش را دوربینِ عمقی از روی عکس می‌سازد (`depth_shots.depth_clip`)، چون مدلِ ویدیو صورتِ خواب را به حرف و خمیازه می‌اندازد.

    A shot with one sleeping person and nobody else: the depth camera moves inside the picture; the video model is not used."""
    from . import framing

    if shot.technique not in ("wan_i2v", "still_kenburns") and not acted(shot, ep):      # عکسِ ثابتِ آدمِ خواب هم با همین راه نفس می‌کشد
        return False
    whole = shot.image_prompt or shot.description or ""
    return framing.sleeps_alone(_WHO_IS_WHO.sub("", whole) or whole)


def video_ready(page) -> bool:
    """آیا همین حالا رایانه‌ای هست که از عکس ویدیو بسازد؟"""
    return compute.workflow_available(i2v_workflow(page)[0])


def reference_workflow() -> str | None:
    """نخستین گردش‌کارِ تصویرِ مرجع که روی یکی از رایانه‌ها آماده است یا None."""
    for wid in REF_WORKFLOWS:
        if compute.workflow_available(wid):
            return wid
    return None


# ------------------------------------------------------------------ references

def reference_sheet(shot, ep) -> tuple[Path | None, object | None]:
    """برگهٔ شخصیتِ تأییدشده (فایل) برای شخصیتِ شات.

    The approved character sheet (a file) of the shot's character: the speaker, else a character of the scene, else of the page."""
    from instai.pages.models import Character, CharacterReference

    page = ep.series.page
    chars: list = []
    if shot.speaker:
        c = Character.objects.filter(page=page, name=shot.speaker).first()
        if c:
            chars.append(c)
    chars += list(shot.scene.characters.all()) + list(page.characters.all())
    for c in chars:
        ref = (CharacterReference.objects.filter(character=c, approved=True, kind__in=("sheet", "image")).exclude(asset=None).select_related("asset")
               .order_by("kind", "-id").first())
        if ref and asset_storage.storage.exists(ref.asset.path):
            return asset_storage.storage.path_for(ref.asset.path), ref
    return None, None


def fit_guide(source: Path, out: Path, width: int, height: int) -> Path:
    """راهنمای تن را بی‌برش در قابِ خواسته می‌نشاند و کناره را با ادامهٔ همان دیوار و کف پر می‌کند (همتای `services/imaging/preprocess.fit_guide` در NM). خروجی: مسیرِ PNG.

    Put the body guide into the wanted frame without cutting the body; the margin continues the same wall and floor."""
    from PIL import Image

    with Image.open(source) as raw:
        image = raw.convert("RGB")
    scale = min(width / image.width, height / image.height)
    image = image.resize((max(1, round(image.width * scale)), max(1, round(image.height * scale))), Image.LANCZOS)
    left, top = (width - image.width) // 2, (height - image.height) // 2
    canvas = Image.new("RGB", (width, height))
    if left > 0:
        canvas.paste(image.crop((0, 0, 1, image.height)).resize((left + 1, image.height)), (0, top))
        canvas.paste(image.crop((image.width - 1, 0, image.width, image.height)).resize((width - left - image.width + 1, image.height)), (left + image.width - 1, top))
    canvas.paste(image, (left, top))
    if top > 0:
        low = top + image.height
        canvas.paste(canvas.crop((0, top, width, top + 1)).resize((width, top + 1)), (0, 0))
        canvas.paste(canvas.crop((0, low - 1, width, low)).resize((width, height - low + 1)), (0, low - 1))
    out.parent.mkdir(parents=True, exist_ok=True)
    canvas.save(out, format="PNG")
    return out


def move_guide_inputs(shot, base_inputs: dict, found=None) -> tuple[str, dict, dict, str] | None:
    """کی‌فریمِ یک حرکتِ ورزشیِ فهرست، از روی راهنمای تنِ همان حرکت؛ None اگر نما حرکت نیست یا FLUX img2img آماده نیست.

    چرا: مدلِ عکس کشش را از روی واژه درست نمی‌کشد (دستی که باید مچِ پا را بگیرد آزاد می‌ماند). تن از راهنما و آدم و جا از پرامپت می‌آید.
    found: خروجیِ ``same_person.earlier`` (نمای آمادهٔ همین آدم)؛ اگر باشد، نما کنارِ همان کشیده می‌شود تا یک نفر بماند.

    A checked body movement is drawn from its own body guide (img2img): from words alone the image model gets the limbs wrong."""
    from instai.agents import moves

    from . import same_person

    guide = None if getattr(shot, "technique", "") in ("talking_video", "three_d") else moves.guide_for(shot.image_prompt or "")      # مجری نمای نزدیکِ خودش را دارد
    if guide is None or not compute.workflow_available("flux_dev_fp8_img2img"):
        return None
    w, h = int(base_inputs["width"]), int(base_inputs["height"])
    placed = fit_guide(guide, Path(settings.MEDIA_ROOT) / "cache" / "move_guides" / f"{guide.stem}-{w}x{h}.png", w, h)
    if found is not None and compute.workflow_available(same_person.WORKFLOW):
        return same_person.beside(shot, found, placed, base_inputs)
    inputs = {k: base_inputs[k] for k in ("prompt", "negative_prompt", "seed", "width", "height", "steps") if k in base_inputs}
    return "flux_dev_fp8_img2img", {**inputs, "image": "@input:ref.png", "denoise": moves.GUIDE_DENOISE}, {"ref.png": placed}, f"body movement drawn from its guide «{guide.stem}»"


def keyframe_inputs(shot, ep, base_inputs: dict, files: dict, found=None) -> tuple[str, dict, dict, str]:
    """`(شناسهٔ workflow، ورودی‌ها، فایل‌های ورودی، یادداشت)` برای یک کی‌فریم. found: نمای آمادهٔ همین آدم (``same_person.earlier``).

    (workflow id, inputs, input files, note) for a keyframe: from the character sheet when the shot is a hero shot and a sheet exists."""
    from instai.identity import service as identity

    plan = identity.plan_for_shot(shot, ep, base_inputs, reference_workflow)          # a LOCKED character identity wins (any technique, several characters)
    if plan is not None:
        return plan.workflow, plan.inputs, plan.files, plan.note
    guided = move_guide_inputs(shot, base_inputs, found)
    if guided is not None:
        return guided
    sheet, _ = reference_sheet(shot, ep) if shot.technique in HERO_TECHNIQUES else (None, None)
    wid = reference_workflow() if sheet else None
    if not sheet or not wid:
        from . import framing

        base_inputs = {**base_inputs, "prompt": framing.bed(base_inputs["prompt"])}              # آدمِ خوابیده: سر روی بالش و پتو تا سینه
        return "", base_inputs, files, ("no approved character sheet: the keyframe comes from the prompt only" if shot.technique in HERO_TECHNIQUES else "")
    prompt = base_inputs["prompt"] + ", keep exactly the same character design, face, hair and outfit as in the reference image"
    inputs = {"prompt": prompt, "image": "@input:ref.png", "seed": base_inputs.get("seed"), "negative_prompt": base_inputs.get("negative_prompt", "")}
    if wid == "flux_dev_fp8_img2img":
        inputs.update(width=base_inputs["width"], height=base_inputs["height"], steps=base_inputs.get("steps", 24))
    return wid, inputs, {"ref.png": sheet}, f"keyframe edited from the character sheet with {wid}"


# ------------------------------------------------------------------ video helpers

def segment_frames(duration: float) -> list[int]:
    """تعدادِ فریمِ (۴k+1، حداکثر ۸۱) گذرهای زنجیره‌ایِ Wan که `duration` ثانیه را می‌پوشانند.

    Frame counts (4k+1, <= 81) of the chained Wan passes that cover `duration` seconds."""
    n = max(1, math.ceil(duration / (SEG_MAX_FRAMES / FPS) - 1e-9))
    each = duration / n
    return [max(9, min(SEG_MAX_FRAMES, int(round(each * FPS / 4)) * 4 + 1)) for _ in range(n)]


def clip_seconds(need: float) -> float:
    """چند ثانیه کلیپ برای نمایی به این درازا ساخته شود. مونتاژ کلیپ را تا `assemble.MAX_SLOW` برابر آرام می‌کند، پس نمای کمی بلندتر از یک گذر، گذرِ دوم (پنج دقیقهٔ دیگرِ کارتِ گرافیک) نمی‌خواهد."""
    from instai.render.assemble import MAX_SLOW

    one = SEG_MAX_FRAMES / FPS
    whole = one * max(0, math.ceil(need / one - 1e-9) - 1)
    return round(whole, 3) if whole and need <= whole * MAX_SLOW - 0.02 else float(need)


def last_frame(video: Path, out_png: Path) -> Path:
    """آخرین فریمِ *واقعیِ* یک ویدئو در یک PNG (برای زنجیرهٔ کلیپ‌ها). همتای extract_last_frame در NM.

    ثانیهٔ آخر وارونه می‌شود و اولین فریمش برداشته می‌شود. راهِ کوتاهِ قبلی (`-sseof -0.15 -frames:v 1`) دو فریم پیش از پایان را می‌داد
    و سرِ هر چسب حرکت کمی به عقب می‌پرید. سقفِ زمانیِ تنگ هم ندارد: رایانهٔ شلوغ نباید کلیپی را که کارتِ گرافیک ساخته از دست بدهد."""
    for args in (["-sseof", "-1", "-i", str(video), "-vf", "reverse", "-frames:v", "1", "-update", "1", str(out_png)],
                 ["-i", str(video), "-update", "1", str(out_png)]):                 # کلیپِ کوتاه‌تر از یک ثانیه: همه را بخوان، آخری می‌ماند
        try:
            ffmpeg.run(args)
        except ffmpeg.FFmpegError:
            continue
        if out_png.exists() and out_png.stat().st_size:
            return out_png
    raise ffmpeg.FFmpegError(f"the last frame of {video.name} was not written")


def concat_segments(parts: list[Path], out: Path, fps: int = FPS) -> Path:
    """گذرهای زنجیره‌ای را می‌چسباند: هر گذر بعد از اولی از آخرین فریمِ قبلی شروع می‌شود، پس فریمِ اولش حذف می‌شود.

    Join chained passes: every pass after the first starts from the previous one's last frame, so its first frame is dropped."""
    if len(parts) == 1:
        shutil.copyfile(parts[0], out)
        return out
    args: list[str] = []
    for p in parts:
        args += ["-i", str(p)]
    chains = []
    for i in range(len(parts)):
        trim = "trim=start_frame=1," if i else ""
        chains.append(f"[{i}:v]{trim}setpts=PTS-STARTPTS,fps={fps},setsar=1,format=yuv420p[s{i}]")
    graph = ";".join(chains) + ";" + "".join(f"[s{i}]" for i in range(len(parts))) + f"concat=n={len(parts)}:v=1:a=0[v]"
    ffmpeg.run([*args, "-filter_complex", graph, "-map", "[v]", "-c:v", "libx264", "-preset", "veryfast", "-crf", "16", "-pix_fmt", "yuv420p", "-an", str(out)])
    return out


# ------------------------------------------------------------------ generation

def generate_chain(ctx, *, page, start_path: Path, end_path: Path | None, duration: float, prompt: str, negative: str, seed: int, work: Path,
                   negative_extra: str = "") -> dict:
    """گذرهای زنجیره‌ایِ Wan که از `start_path` به‌اندازهٔ `duration` ثانیه را می‌پوشانند.

    Chained Wan passes covering `duration` seconds from `start_path`; the last pass runs first/last-frame to `end_path` when given.
    Returns {video (joined mp4 in `work`), devices, seconds, segments, workflow, notes}."""
    wid, note = i2v_workflow(page)
    notes = [note] if note else []
    plan = segment_frames(duration)
    vw, vh = shape.video_size(shape.of_page(page))       # همان شکلِ قابِ صفحه که عکسِ شروع دارد
    parts: list[Path] = []
    devices: list[str] = []
    total = 0.0
    start = start_path
    for i, frames in enumerate(plan):
        ctx.check()
        use_flf = bool(end_path and i == len(plan) - 1)
        workflow = FLF_WORKFLOW if use_flf else wid
        spec = get_workflow(workflow)
        neg = ", ".join(x for x in (negative or NEG, negative_extra) if x)        # the look's motion negatives (e.g. "too smooth interpolation") come on top
        inputs = {"prompt": prompt, "negative_prompt": neg, "image": "@input:start.png", "width": vw, "height": vh, "length": frames, "seed": seed + i}
        files = {"start.png": start}
        if use_flf:
            inputs["image_end"] = "@input:end.png"
            files["end.png"] = end_path
        res = compute.run_task(ctx, "comfy.graph", {"graph": spec.build(inputs), "workflow": workflow, "timeout": 3600, "expected": spec.expected_seconds}, inputs=files)
        try:
            vids = res.of_kind(*VIDEO_SUFFIX)
            if not vids:
                raise ProviderError("the worker returned no video file", retryable=True)
            seg = work / f"seg{i}{vids[0].suffix}"
            shutil.move(str(vids[0]), seg)
        finally:
            res.cleanup()
        parts.append(seg)
        devices.append(res.device)
        total += res.seconds
        if i < len(plan) - 1:
            start = last_frame(seg, work / f"last{i}.png")
    joined = concat_segments(parts, work / "joined.mp4")
    return {"video": joined, "devices": devices, "seconds": total, "segments": len(plan), "workflow": wid, "notes": notes, "flf": bool(end_path)}


# ------------------------------------------------------------------ one hero shot

#: مدلِ ویدیو عکسِ نما را می‌بیند؛ دستور باید بگوید چه چیزی تکان می‌خورد. تا ۰٫۳۶٫۴ فقط پرامپتِ تصویر می‌رفت و آدم‌ها خشک می‌ماندند.
VIDEO_SCENE_WORDS = 28
_PERSON = re.compile(r"\b(?:wom[ae]n|m[ae]n|girls?|boys?|persons?|people|athletes?|coach(?:es)?|trainers?|child(?:ren)?|he|she)\b", re.I)
_CAMERA = {"zoom_in": "the camera pushes in very slowly", "zoom_out": "the camera pulls back very slowly", "pan_left": "the camera pans slowly to the left",
           "pan_right": "the camera pans slowly to the right", "pan_up": "the camera tilts up slowly", "pan_down": "the camera tilts down slowly"}


def motion_of(shot) -> str:
    """چه چیزی در این نما حرکت می‌کند: «حرکت» ِ خودِ نما (کاربر یا استوری‌بورد)، بعد حرکتِ ورزشیِ فهرست، وگرنه حرکتِ طبیعیِ آدم/صحنه و دوربینِ نما. خروجی: انگلیسی.

    What moves in this shot: the shot's own `motion`, else a checked body movement's own steps, else calm natural movement plus the shot's camera move."""
    from instai.agents import moves

    from . import framing

    text = shot.image_prompt or shot.description or ""
    camera = framing.gentle(_CAMERA.get(str((shot.camera or {}).get("move") or ""), "the camera pushes in very slowly"), text)       # سرِ آدم در قاب می‌ماند
    own = (shot.motion or "").strip().rstrip(".")
    if own:
        return own if "camera" in own.lower() else f"{own}, {camera}"             # `agents/motions.py` فقط حرکتِ آدم و صحنه را می‌نویسد
    said = moves.motion_in(shot.image_prompt or "")
    if said:
        return said
    if _PERSON.search(shot.image_prompt or shot.description or ""):
        return f"the person continues this action naturally, breathes, blinks and shifts their weight, hair and clothes move slightly, {camera}"
    return f"small natural movement in the scene (light, air, leaves, water), {camera}"


#: همتای PERSON_ANCHORS ِ NM: نورِ ثابت، تا رنگِ لباس و پوست وسطِ کلیپ عوض نشود
STEADY = "Steady light, the same colours from the first to the last moment"


#: جملهٔ ظاهرِ شخصیت‌ها سرِ متنِ نما؛ درازیِ آن نمی‌گذاشت خودِ کارِ صحنه («خوابیده با دهانِ باز») به مدلِ ویدیو برسد، و عکسِ شروع ظاهر را نشان می‌دهد
_WHO_IS_WHO = re.compile(r"(?:\b(?:Main|Second|Third) character: [^.]*\.\s*)+")
#: تکه‌های سبک که با «دوربین فقط کمی تکان می‌خورد» نمی‌خوانند
_LOUD = re.compile(r"\b(?:impact frames?|quick camera|camera shake|strong key poses|speed lines|shockwave|burst of motion)\b", re.I)


def quiet(look: str) -> str:
    """ظاهرِ حرکتیِ سبک برای یک نمای آرامِ آدم‌دار، بی تکه‌های پرهیاهو («quick camera pans»). خروجی: همان جمله، کوتاه‌تر."""
    return ", ".join(p for p in re.split(r"\s*,\s*", look or "") if p and not _LOUD.search(p))


def video_prompt(shot, look: str = "") -> str:
    """دستورِ مدلِ ویدیو: اول حرکت، بعد صحنه (کوتاه؛ عکس خودش نشانش می‌دهد)، بعد ظاهرِ حرکتیِ سبک. ورودی: نما، قطعهٔ ویدیوییِ سبک؛ خروجی: str.

    Motion first, then a short scene (the start picture already shows it), then the look's motion fragment. Twin: NMarketing scene_state.compile_prompt."""
    from . import framing, speaking

    whole = shot.image_prompt or shot.description or ""
    told = _WHO_IS_WHO.sub("", whole) or whole
    move = framing.still(framing.kept(speaking.add(framing.tucked(motion_of(shot), whole), whole, speaking.look_of(shot)), told), told)                                   # آدمِ خواب: به‌جای حرکت، سکون
    scene = " ".join(framing.unopened(told).split()[:VIDEO_SCENE_WORDS]).rstrip(" ,;.")
    steady = STEADY if _PERSON.search(whole) else ""
    if framing.KEEP_HEAD in move:                                                 # آدمی در قابِ آرام، نه حرکتِ ورزشیِ فهرست
        look = quiet(look)
    return ". ".join(x for x in (move[:1].upper() + move[1:], scene, steady, (look or "").strip().rstrip(".")) if x) + "."


def _needed_seconds(shot, ep) -> float:
    """کوتاه‌ترین مدتی که کلیپ باید بماند تا مونتاژ فریمِ آخر را یخ نزند: همان مدتِ نما در مونتاژ (روایت بلندتر باشد، روایت).

    The length assembly gives this shot (`studio_plans.length`); a shorter clip would freeze on its last frame."""
    from instai.assets.models import Asset

    from . import studio_plans

    nar = Asset.objects.filter(shot=shot, role="narration", is_current=True).order_by("-version").first()
    return studio_plans.length(shot, ep, nar)


def made_seconds(shot, ep) -> float:
    """طولِ کلیپی که برای این نما ساخته می‌شود: به اندازهٔ صدایش، نه عددِ استوری‌بورد.

    چرا: مدلِ متن برای جملهٔ ده‌ثانیه‌ای «۳ ثانیه» نوشته بود؛ کلیپ سه ثانیه شد و هفت ثانیه یخ زد (۱۴۰۵/۱۰/۰۹)."""
    return clip_seconds(max(float(shot.duration_sec or 0), _needed_seconds(shot, ep)))


def make_clip(ctx, shot, ep, keyframe, end_keyframe, *, prompt: str, seed: int, flf: bool, on_note=None, negative_extra: str = "") -> dict:
    """کلیپِ یک شات را تولید می‌کند.

    Generate the clip of one shot. Returns {path (a temp mp4 the caller registers), device, seconds, segments, colour, qc, workflow, notes}."""
    page = ep.series.page
    kf_path = asset_storage.storage.path_for(keyframe.path)
    end_path = asset_storage.storage.path_for(end_keyframe.path) if (flf and end_keyframe is not None) else None
    extra = ["first/last-frame shot without a following keyframe: image-to-video used"] if (flf and end_path is None) else []
    work = Path(tempfile.mkdtemp(prefix="hero-", dir=settings.MEDIA_ROOT))
    try:
        made: list[dict] = []          # every generation of this shot (the first one and the automatic repair's second attempts)

        from instai.agents import moves

        hold = getattr(shot, "technique", "") != "talking_video" and moves.held(shot.image_prompt or "")

        def generate(new_seed: int, folder: Path) -> Path:
            """یک ساختِ کاملِ نما با seed ِ داده‌شده: زنجیرهٔ Wan و هم‌رنگی. حرکتِ «نگه دارید» که بارِ اول رها شد (made پر است): قابِ آخر همان قابِ اول می‌شود تا بدن همان‌جا بماند."""
            end = end_path or (kf_path if made and hold and compute.workflow_available(FLF_WORKFLOW) else None)
            g = generate_chain(ctx, page=page, start_path=kf_path, end_path=end, duration=made_seconds(shot, ep), prompt=prompt, negative=shot.negative_prompt, seed=new_seed,
                               work=folder, negative_extra=negative_extra)
            out = folder / "matched.mp4"
            made.append({**g, "colour": colormatch.match_clip(g["video"], kf_path, out, ctx=ctx), "matched": out})
            return out

        from instai.render.assemble import MAX_SLOW

        matched = generate(seed, work)
        g = made[0]
        sheet, _ = reference_sheet(shot, ep)
        qc = consistency.check_clip(matched, kf_path, sheet)
        repair_shot = autofix.Shot(page=page, keyframe=kf_path, prompt=prompt, negative=shot.negative_prompt, negative_extra=negative_extra, seed=seed,
                                   need_seconds=_needed_seconds(shot, ep) / MAX_SLOW, remake=generate, sheet=sheet, camera=shot.camera, gpu_seconds=g["seconds"],
                                   character=bool(sheet or shot.speaker or _PERSON.search(shot.image_prompt or shot.description or "")),
                                   hold=hold)
        matched, qc = autofix.run(ctx, matched, qc, repair_shot, work / "autofix")
        colour = next((m["colour"] for m in made if m["matched"] == matched), g["colour"])
        final = Path(tempfile.mkdtemp(prefix="clip-", dir=settings.MEDIA_ROOT)) / "clip.mp4"
        shutil.move(str(matched), final)
        return {"path": final, "device": "+".join(dict.fromkeys(d for m in made for d in m["devices"])), "seconds": round(sum(m["seconds"] for m in made), 2), "segments": g["segments"], "colour": colour, "qc": qc,
                "workflow": g["workflow"], "flf": g["flf"], "notes": g["notes"] + extra}
    finally:
        shutil.rmtree(work, ignore_errors=True)
