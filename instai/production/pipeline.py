"""خطِ تولیدِ قسمت: «چه کم است ⇐ کدام کار بعدی اجرا شود». ایدمپوتنت و قابلِ ادامه: حالت از روی دارایی‌ها استخراج می‌شود و هر دارایی هشِ ورودی‌هایش را دارد، پس ویرایشِ یک نما فقط همان نما را از نو می‌سازد. گام‌ها: کیفریم‌ها ⇐ روایت ⇐ کلیپ‌ها ⇐ مونتاژ (+ کنترلِ کیفیت)؛ `advance()` بعد از هر کارِ موفق گامِ بعد را در صف می‌گذارد. فراخوان: jobs/handlers/prod.py، production/automation.py.

Episode production pipeline: what is missing -> which job runs next. Idempotent and resumable.

State is derived from assets, not remembered: every asset stores the hash of the inputs that made it, so
  * editing one shot makes only that shot's keyframe/narration/clip stale (partial regeneration);
  * a failed video job never touches script or storyboard;
  * approved assets are always reused.
`advance()` is safe to call any number of times (also concurrently): it enqueues what is missing, or moves the state forward.
"""
from __future__ import annotations

import hashlib
import json
import logging
import random
import shutil
import tempfile
import time
from pathlib import Path

from django.conf import settings
from django.db.models import Q

from instai.assets import storage as asset_storage
from instai.assets.models import Asset
from instai.core import settings_store
from instai.core.errors import DomainError
from instai.jobs import queue
from instai.jobs.models import Job
from instai.pages import formats
from instai.providers.base import ProviderError
from instai.render import assemble as asm
from instai.render import enhance, ffmpeg
from instai.render.placeholders import make_placeholder
from instai.story import costs, services, states
from instai.story.models import Episode, Shot
from instai.styles import library as style_library
from instai.styles import empty_place, modest_check
from instai.styles.modest import modest_negative, modest_people

from . import captions as ep_captions
from . import action_shots, deliveryqc, depth_shots, framing, hero, pose_check, same_person, second_language, shape, studio_plans

log = logging.getLogger("instai.pipeline")
PREVIEW, FINAL = "preview", "final"
#: اندازهٔ عکسِ نما در قابِ عمودیِ پیش‌فرض؛ برای هر صفحه از `kf_size` بگیرید
KF_SIZE = {m: shape.keyframe_size(shape.DEFAULT, m) for m in (PREVIEW, FINAL)}
STEP_KINDS = ("prod.keyframes", "prod.tts", "prod.clips", "prod.assemble")


def _h(*parts) -> str:
    """هشِ کوتاهِ پایدار از چند مقدار (برای شناختنِ ورودیِ عوض‌شده)."""
    return hashlib.sha256(json.dumps(parts, sort_keys=True, ensure_ascii=False, default=str).encode()).hexdigest()[:20]


# ------------------------------------------------------------------ settings / hashes

def page_of(ep: Episode):
    """صفحهٔ محتواییِ قسمت."""
    return ep.series.page


def kf_size(ep: Episode, mode: str) -> tuple[int, int]:
    """اندازهٔ عکسِ هر نما، به شکلِ قابی که صفحه برگزیده."""
    return shape.keyframe_size(shape.of_page(page_of(ep)), mode)


def render_options(ep: Episode, mode: str) -> asm.RenderOptions:
    """گزینه‌های مونتاژ (اندازه، زیرنویس، بلندی، میکس) را از پروفایل‌های صفحه برای حالتِ `mode` (پیش‌نویس/نهایی) می‌سازد."""
    page = page_of(ep)
    prod, vis, aud = page.profile("production"), page.profile("visual"), page.profile("audio")
    opts = asm.RenderOptions.for_mode(mode, final_height=prod["final_height"], preview_height=prod["preview_height"], fps=prod["fps"], aspect=shape.of_page(page),
                                      subtitle_style=vis["subtitle"], target_lufs=target_lufs(ep))
    ep_captions.apply_to_options(opts, ep)
    return opts


def target_lufs(ep: Episode) -> float:
    """بلندیِ هدفِ قسمت: عددی که مالک در طراحیِ صدا نوشته و تأیید کرده، وگرنه تنظیمِ صفحه."""
    own = studio_plans.loudness(ep)
    return own if own is not None else float(page_of(ep).profile("audio")["target_lufs"])


def look(ep: Episode) -> dict:
    """ظاهرِ برقرار برای این قسمت.

    The look in force for this episode: the series' own pick (made once per project) over the page's, composed from the style library."""
    return style_library.compose_for_episode(ep)


def style_prompt(ep: Episode) -> str:
    """پرامپتِ سبکِ بصری قسمت (از کتابخانهٔ سبک و یادداشت‌های صفحه)."""
    comp = look(ep)
    if comp["positive"]:
        return comp["positive"]
    vis = page_of(ep).profile("visual")                      # a style key the library does not know (old data): the older plain lookup
    base = next((s["prompt"] for s in formats.STYLES if s["key"] == vis["style_key"]), "")
    return ", ".join(x for x in (base, vis.get("style_notes", "")) if x)


def shot_style(shot: Shot, ep: Episode) -> str:
    """پرامپتِ سبک برای همین نما: نمایی که کسی در آن نیست واژه‌های بدن و ژست را نمی‌گیرد (`empty_place`)، وگرنه مدل خودش غریبه‌ای می‌کشد."""
    words = style_prompt(ep)
    return empty_place.style(words) if empty_place.applies(shot.image_prompt) and shot.technique not in depth_shots.TALK_TECHNIQUES else words


def style_negative(ep: Episode) -> str:
    """پرامپتِ منفیِ سبک."""
    return look(ep)["negative"]


def style_video(ep: Episode) -> tuple[str, str]:
    """قطعه‌های حرکتیِ (مثبت، منفی) ظاهر برای مدلِ تصویر‌به‌ویدئو.

    (positive, negative) motion fragments of the look for the image-to-video model."""
    comp = look(ep)
    return comp["video_positive"], comp["video_negative"]


def style_steps(ep: Episode, default: int = 24) -> int:
    """گام‌های sampler که ظاهر پیشنهاد می‌کند (فقط در کیفیتِ نهایی).

    Sampler steps the look recommends (final quality only); never below 12 or above 40."""
    try:
        n = int((look(ep).get("gen") or {}).get("steps") or default)
    except (TypeError, ValueError):
        n = default
    return max(12, min(40, n))


#: سبک ⇐ گردشِ کارِ مدلِ مخصوصش. خالی است، عمداً: ۱۴۰۵/۱۰/۰۷ «sdxl_anime» (Animagine XL 4.0) کنارِ FLUX سنجیده شد و بدتر بود؛ برای «چای و خرما» یک دختر کشید
#: و پوششِ خواسته‌شده را رعایت نکرد. مدلِ تازه فقط بعد از دیدنِ خروجیِ کنارِ هم این‌جا بیاید. همتای NM: ``style_models.AUTOMATIC``
STYLE_WORKFLOWS: dict[str, str] = {}


def style_workflow(ep: Episode) -> str:
    """گردشِ کارِ مدلِ مخصوصِ سبکِ این قسمت، اگر سبک مدلی می‌خواهد و همین حالا رایانه‌ای آن را دارد؛ وگرنه "" (مدلِ عمومی).

    تا ۰٫۳۷ «مدلِ سبک» فقط در کتابخانه نوشته می‌شد و همهٔ کی‌فریم‌ها با FLUX بودند (ایدهٔ ۴ِ فهرستِ جامانده). اگر مالک در تنظیمات مدلِ دیگری
    برگزیده باشد همان می‌ماند. در `keyframe_hash` نیست: خاموش بودنِ رایانه نباید کی‌فریم‌های آماده را کهنه کند. همتای NM: ``services/comfyui/style_models.py``."""
    from instai.core import settings_store as store
    from instai.gpu import compute

    wid = STYLE_WORKFLOWS.get(str((look(ep).get("gen") or {}).get("model") or ""), "")
    if not wid or store.effective("image_workflow") != store.DEFAULTS["image_workflow"][1]:
        return ""
    return wid if compute.workflow_available(wid) else ""


def image_engine() -> str:
    """موتورِ تصویر (تنظیم `image_engine`؛ پیش‌فرض auto)."""
    return str(settings_store.effective("image_engine") or "auto")


def is_plate(shot: Shot, ep: Episode) -> bool:
    """آیا عکسِ این نما فقط پس‌زمینه است (عروسک رویش کشیده می‌شود)؟ بی عروسکِ ساخته‌شده خودِ شخصیت باید در عکس باشد: پیش‌تر به مدل گفته می‌شد «بی آدم» و هم‌زمان همان آدم خواسته می‌شد."""
    from . import puppet

    return shot.technique == "puppet_2d" and puppet.rig_for_shot(shot, ep)[0] is not None


def keyframe_hash(shot: Shot, ep: Episode, mode: str) -> str:
    """هشِ ورودی‌های ساختِ کیفریمِ یک نما (پرامپت، seed، اندازه، سبک، موتور...)."""
    w, h = kf_size(ep, mode)
    return _h("kf", shot.image_prompt, shot.negative_prompt, shot.seed, w, h, shot_style(shot, ep), style_negative(ep), image_engine(),
              settings_store.effective("image_workflow"), mode if image_engine() != "placeholder" else "", "plate" if is_plate(shot, ep) else "",
              _reference_key(shot, ep), *([depth_shots.picture(shot)] if shot.technique in depth_shots.TALK_TECHNIQUES else []))


def _reference_key(shot: Shot, ep: Episode) -> str:
    """وقتی برگهٔ شخصیتِ مرجعِ یک کی‌فریمِ قهرمان یا هویتِ قفل‌شده عوض شود تغییر می‌کند.

    Changes when the character sheet used as a reference for a hero keyframe changes, or a locked identity in the shot changes (so the keyframe is made again)."""
    from instai.identity import service as identity

    ident = identity.hash_part(shot, ep)
    if shot.technique not in hero.HERO_TECHNIQUES:
        return ident
    sheet, _ = hero.reference_sheet(shot, ep)
    if sheet is None:
        return "no-sheet" + ident
    return _h(Path(sheet).name, Path(sheet).stat().st_size, ident)


PLATE_SUFFIX = "empty background plate, no characters, no people, no text"
PLATE_NEGATIVE = "people, person, character, figure, face, text, watermark"


def narration_hash(shot: Shot, ep: Episode) -> str:
    """هشِ ورودی‌های روایتِ یک نما (متن، صدا، زبان، و لحن).

    لحنِ پیش‌فرض (خنثی و بی‌تغییر، بدونِ نمونهٔ مرجعِ احساس) چیزی به هش اضافه نمی‌کند، پس روایت‌های قدیمی کهنه نمی‌شوند؛ هر لحنِ دیگر یا نمونهٔ مرجعِ تازه، هش را عوض می‌کند.

    Hash of the narration inputs (text, voice, language and tone). The default tone adds nothing, so older narration stays valid.
    The older per-character `VoiceCast.speed` is already inside `voice` (it was part of this hash before 0.26), so it is left out of the tone part
    (`legacy_speed=False`): narration built before 0.26 keeps its hash and is not made again (review of 0.26.0). It is still APPLIED when a line is spoken."""
    from instai.voicetone import plan as tone_plan
    from instai.voicetone import resolve as tone_resolve

    voice = voice_for(shot, ep)
    t = tone_resolve.for_shot(shot, ep, legacy_speed=False)
    _, clip, _ = tone_resolve.pick_clip(t["plan"].chain, t["clips"])
    part = tone_plan.hash_part(t["tone"], f"{clip['id']}" if clip else "")
    said = studio_plans.spoken(shot, ep)                 # the narration itself unless an approved narration plan says a word differently
    if part:
        return _h("tts", said, voice, ep.series.page.language, part)
    return _h("tts", said, voice, ep.series.page.language)


def voice_for(shot: Shot, ep: Episode) -> dict:
    """صدای یک شات: VoiceCastِ شخصیتِ گوینده (برای هر زبان)، وگرنه تنظیمِ صدای قدیمیِ شخصیت.

    Voice of a shot: VoiceCast of the speaking character (per language), else the character's older voice setting, else the page's
    narration voice (see production/voices.py)."""
    from . import voices

    page = page_of(ep)
    char = page.characters.filter(name=shot.speaker).first() if shot.speaker else None
    v = voices.resolve(char, voices.language_of(page), page)
    return {"engine": v["engine"], "voice": v["voice"], "reference": v["reference"], "speed": v["speed"], "consent_ok": v["consent_ok"]}


def current(shot: Shot, role: str) -> Asset | None:
    """داراییِ جاریِ یک نما با نقشِ مشخص."""
    return Asset.objects.filter(shot=shot, role=role, is_current=True).order_by("-version").first()


def asset_ok(a: Asset | None, want_hash: str | None = None) -> bool:
    """True اگر دارایی هست، فایلش روی دیسک است و (تأییدشده یا هشِ ورودی‌اش با خواسته می‌خواند)."""
    if a is None or not asset_storage.storage.exists(a.path):
        return False
    return a.approved or want_hash is None or a.input_hash == want_hash


def _keyframe_path(shot: Shot, ep: Episode, mode: str) -> Path | None:
    """مسیرِ کی‌فریمِ معتبرِ یک نما یا None."""
    kf = current(shot, "keyframe")
    return Path(asset_storage.storage.path_for(kf.path)) if asset_ok(kf, keyframe_hash(shot, ep, mode)) else None


def missing_keyframes(ep: Episode, mode: str) -> list[Shot]:
    """نماهایی که کیفریمِ معتبر ندارند (نمای موشن‌گرافیک کیفریم نمی‌خواهد)."""
    # a motion-graphics shot is DRAWN by Remotion from its narration (instai/motion_plan): it has no keyframe to make
    return [s for s in services.all_shots(ep) if s.technique != "motion_graphics" and not asset_ok(current(s, "keyframe"), keyframe_hash(s, ep, mode))]


def missing_narration(ep: Episode) -> list[Shot]:
    """نماهایی که روایت دارند ولی دارایی روایتِ معتبر ندارند."""
    return [s for s in services.all_shots(ep) if s.narration.strip() and not asset_ok(current(s, "narration"), narration_hash(s, ep))]


def wan_shots(ep: Episode) -> list[Shot]:
    """نماهایی که کلیپ می‌خواهند: «قهرمان» (Wan)، شخصیتِ بی عروسک (`hero.acted`)، «عمق»، آدمِ خواب (`hero.rests`) و «مجری» (`depth_shots`)؛ مجریِ بی‌روایت حرفی برای گفتن ندارد و عکس می‌ماند."""
    return [s for s in services.all_shots(ep) if s.technique in hero.HERO_TECHNIQUES + depth_shots.DEPTH_TECHNIQUES + action_shots.TECHNIQUES
            or (s.technique in depth_shots.TALK_TECHNIQUES and s.narration.strip()) or hero.acted(s, ep) or hero.rests(s, ep)]


def next_keyframe(shot: Shot, ep: Episode) -> Asset | None:
    """کی‌فریمِ شاتِ بعدی (تصویرِ پایانیِ گذرِ کادرِ اول/آخر).

    The keyframe of the shot that follows (the end image of a first/last-frame transition)."""
    shots = services.all_shots(ep)
    for i, s in enumerate(shots):
        if s.pk == shot.pk and i + 1 < len(shots):
            return current(shots[i + 1], "keyframe")
    return None


def clip_hash(shot: Shot, kf: Asset, ep: Episode | None = None) -> str:
    """هشِ ورودی‌های کلیپِ ویدئوییِ یک نما (کیفریم، پرامپت، مدت، مدلِ انیمه، فریمِ پایان)."""
    if shot.technique in depth_shots.CLIP_TECHNIQUES:
        nar = current(shot, "narration")
        said = nar.sha256 if (nar and shot.technique in depth_shots.TALK_TECHNIQUES) else ""
        return _h(shot.technique, kf.sha256, round(studio_plans.length(shot, ep, nar), 2) if ep is not None else shot.duration_sec, said,
                  shot.camera if shot.technique in depth_shots.DEPTH_TECHNIQUES else shot.seed)
    if ep is not None and action_shots.is_action(shot):                      # کی‌فریم فقط پیش‌نمایش است؛ نبرد نقاشی‌های خودش را دارد
        return _h("action", *action_shots.hash_parts(shot, ep, studio_plans.length(shot, ep, current(shot, "narration"))), action_shots.frame_of(ep))
    if ep is not None and hero.rests(shot, ep):
        return _h("rest", kf.sha256, round(studio_plans.length(shot, ep, current(shot, "narration")), 2), shot.camera)
    end = next_keyframe(shot, ep) if (ep is not None and shot.technique == "wan_flf") else None
    model = hero.anime_model(ep.series.page) if ep is not None else ""
    motion = style_video(ep) if ep is not None else ("", "")
    return _h("wan", kf.sha256, shot.image_prompt, shot.description, shot.duration_sec, shot.seed, shot.technique, end.sha256 if end else "", model, motion,
              *([shot.motion] if shot.motion else []),          # added only when set, so the clips made before this field stay current
              *([round(hero.made_seconds(shot, ep), 1)] if ep is not None and hero.made_seconds(shot, ep) > shot.duration_sec + 0.3 else []))      # کلیپی که از صدا کوتاه‌تر بود از نو ساخته می‌شود


def missing_clips(ep: Episode) -> list[Shot]:
    """نماهای Wan که کلیپِ معتبر ندارند."""
    out = []
    for s in wan_shots(ep):
        kf = current(s, "keyframe")
        if kf and not asset_ok(current(s, "shot_clip"), clip_hash(s, kf, ep)):
            out.append(s)
    return out


# ------------------------------------------------------------------ orchestration

def _enqueue_step(ep: Episode, kind: str, mode: str, digest: str, title: str, estimated: float | None = None) -> Job:
    """یک گامِ تولید را با کلیدِ ایدمپوتنت (قسمت، گام، حالت، هش) در صف می‌گذارد تا تکراری ساخته نشود.

    عکس‌ها و گفتار هم‌زمان جلو می‌روند: وقتی گفتار تمام می‌شود بخشی از عکس‌ها آماده است و هشِ «عکس‌های مانده» عوض شده؛ کارِ عکسی که همین حالا در راه است همان
    مانده‌ها را هم می‌سازد، پس کارِ دوم ساخته نمی‌شود (پیش‌تر همان عکس‌ها دو بار به کارتِ گرافیک می‌رفتند). پایانِ آن کار دوباره `advance` را صدا می‌زند و هر چه باز کم باشد آن‌جا به صف می‌رود."""
    if kind in ("prod.keyframes", "prod.tts"):
        going = Job.objects.filter(episode=ep, kind=kind, payload__mode=mode, status__in=(Job.QUEUED, Job.RUNNING), cancel_requested=False).order_by("pk").first()
        if going is not None:
            return going
    key = f"ep{ep.pk}:{kind}:{mode}:{digest}"
    job = queue.enqueue(kind, {"episode_id": ep.pk, "mode": mode}, episode=ep, page=page_of(ep), idempotency_key=key, title=title,
                        estimated_sec=estimated)
    if job.status == Job.SUCCEEDED:  # same inputs, but something is still missing (files removed?): run it again
        job = queue.requeue(job, reset_attempts=True)
    return job


def start(ep: Episode, mode: str, actor: str = "user") -> list[Job]:
    """کاربر «تولید کن» را زده است.

    User pressed "produce": move the episode into asset_generation (from any editing state) and advance."""
    if mode not in (PREVIEW, FINAL):
        raise DomainError("validation_error", "حالت باید preview یا final باشد.", http_status=400)
    ep.refresh_from_db()
    if ep.state in (states.APPROVED, states.SCHEDULED, states.PUBLISHED):
        raise DomainError("conflict", "قسمتِ تأییدشده را ابتدا به «آماده‌ی تأیید» برگردانید تا دوباره ساخته شود.")
    if ep.state in (states.DRAFT, states.PLANNED, states.SCRIPTING, states.SCRIPT_REVIEW):
        raise DomainError("not_ready", "ابتدا فیلم‌نامه و استوری‌بورد باید آماده شود.")
    if ep.state == states.FAILED:
        services.transition(ep, ep.failed_state or states.ASSET_GENERATION, reason="retry", actor=actor)
        ep.refresh_from_db()
    if ep.state != states.ASSET_GENERATION:
        services.transition(ep, states.ASSET_GENERATION, reason=f"produce ({mode})", actor=actor)
    Shot.objects.filter(scene__episode=ep).update(last_error="")
    return advance(ep, mode)


def advance(ep: Episode, mode: str) -> list[Job]:
    """آنچه کم است را در صف می‌گذارد یا وضعیت را جلو می‌برد.

    Enqueue what is missing or move the state forward. Returns the jobs enqueued/awaited."""
    ep.refresh_from_db()
    studio_plans.forget(ep)
    jobs: list[Job] = []
    if ep.state == states.ASSET_GENERATION:
        kf, tts = missing_keyframes(ep, mode), missing_narration(ep)
        if kf:
            sec = sum(costs.shot_estimate(costs.made_as(s), s.duration_sec, mode)["gpu_seconds"] for s in kf)
            jobs.append(_enqueue_step(ep, "prod.keyframes", mode, _h([(s.pk, keyframe_hash(s, ep, mode)) for s in kf]),
                                      f"تصاویر کلیدی ({len(kf)} شات)", sec))
        if tts:
            jobs.append(_enqueue_step(ep, "prod.tts", mode, _h([(s.pk, narration_hash(s, ep)) for s in tts]), f"گفتار ({len(tts)} شات)"))
        jobs += _planned_sound(ep, mode)
        if jobs:
            return jobs
        pending = Job.objects.filter(episode=ep, status__in=(Job.QUEUED, Job.RUNNING)).filter(
            Q(kind__in=("prod.keyframes", "prod.tts", "remotion.render")) | Q(kind="audio.generate", payload__mode=mode))
        if pending.exists():
            return list(pending)
        from instai.motion_plan import shots as motion

        todo = motion.enqueue(ep, mode)         # one `remotion.render` job per motion-graphics shot whose clip is missing or stale (the narration exists: the clip is as long as the speech)
        if todo:
            return todo
        try:
            if mode == FINAL and wan_shots(ep) and missing_clips(ep):
                services.transition(ep, states.ANIMATION, reason="video shots", actor="system")
                todo = missing_clips(ep)
                return [_enqueue_step(ep, "prod.clips", mode, _h([s.pk for s in todo]), "ویدئوی شات‌ها",
                                      sum(costs.table()[0]["video_5s"] for s in todo if s.technique not in depth_shots.DEPTH_TECHNIQUES + action_shots.TECHNIQUES and not hero.rests(s, ep)))]
            services.transition(ep, states.ASSEMBLY, reason="assets ready", actor="system")
        except DomainError:
            return []  # another worker moved it first
        return advance(ep, mode)
    if ep.state == states.ANIMATION:
        pending = Job.objects.filter(episode=ep, kind="prod.clips", status__in=(Job.QUEUED, Job.RUNNING))
        if pending.exists():
            return list(pending)
        try:
            services.transition(ep, states.ASSEMBLY, reason="clips done", actor="system")
        except DomainError:
            return []
        return advance(ep, mode)
    if ep.state == states.ASSEMBLY:
        return [_enqueue_step(ep, "prod.assemble", mode, _h(timeline_hash(ep, mode)), "مونتاژ ویدئو")]
    return []


def _planned_sound(ep: Episode, mode: str) -> list[Job]:
    """ردیف‌های صدایی که هنوز ساخته نشده‌اند یک بار، همراهِ ساختِ نسخهٔ نهایی، در صف می‌روند: طراحیِ صدای تأییدشده، یا (اگر قسمت هیچ ردیفی ندارد) موسیقی و
    صداهایی که در تنظیمِ صدای صفحه روشن است. پیش‌تر آن کلید فقط در صفحهٔ «میکس» اثر داشت و فیلمِ نهایی بی موسیقی درمی‌آمد.
    ردیفی که ساخته نشد فیلم را نگه نمی‌دارد: فیلم بی آن مونتاژ می‌شود و گزارش می‌گوید (`jobs/handlers/phase3.audio_generate`).

    The mix tracks that have no audio yet (an approved sound design, or the music and sounds switched on in the page's audio settings): one job per set, only for the final cut. A track that fails never holds the episode."""
    from . import mixing
    from .models import MixTrack

    if mode != FINAL:
        return []
    if services.all_shots(ep):
        mixing.plan(ep)                      # قسمتی که ردیفی دارد دست نمی‌خورد
    rows = list(ep.mix_tracks.filter(origin__in=(*MixTrack.PLANNED_TIME, *MixTrack.AUTOMATIC), status="planned").values_list("pk", "prompt"))
    if not rows:
        return []
    job = queue.enqueue("audio.generate", {"track_ids": [pk for pk, _ in rows], "mode": mode}, episode=ep, page=page_of(ep), idempotency_key=f"ep{ep.pk}:planned-sound:{_h(rows)}",
                        title=f"صداهای طراحی‌شده ({len(rows)} ردیف)")
    return [queue.requeue(job, reset_attempts=True) if job.status == Job.SUCCEEDED else job]


def timeline_hash(ep: Episode, mode: str) -> str:
    """هشِ کلِ خطِ زمانیِ قسمت (نماها، زیرنویس، بلندی، میکس) برای تصمیمِ «مونتاژ دوباره»."""
    parts = []
    studio_plans.forget(ep)
    for s in services.all_shots(ep):
        kf, nar, clip = current(s, "keyframe"), current(s, "narration"), current(s, "shot_clip")
        parts.append([s.pk, kf.sha256 if kf else "", nar.sha256 if nar else "", clip.sha256 if clip else "", s.camera, s.duration_sec,
                      s.transition, s.narration, s.technique])
    from . import mixing

    aud = page_of(ep).profile("audio")
    extra = [] if aud.get("loudness_settle", True) else ["no-settle"]       # only a NON-default switch enters the hash: renders made before 0.16 stay current
    if not captions_default(ep):
        extra.append(ep_captions.hash_part(ep))                              # a page that never picked a caption style keeps the hashes (and the renders) it had
    return _h(mode, parts, page_of(ep).profile("visual")["subtitle"], aud["target_lufs"], mixing.mix_hash_parts(ep), *extra, *studio_plans.hash_part(ep))


def film_hash(ep: Episode, mode: str, lang: str = "") -> str:
    """هشِ ورودی‌های فیلم؛ برای زبانِ دوم گفتارهای همان زبان هم در آن است."""
    base = timeline_hash(ep, mode)
    if not lang:
        return base
    said = [current(s, f"narration_{lang}") for s in services.all_shots(ep)]
    return _h(base, lang, [a.sha256 if a else "" for a in said], [second_language.text_of(s, ep, lang) for s in services.all_shots(ep)])


def captions_default(ep: Episode) -> bool:
    """True اگر تنظیمِ کپشنِ قسمت همان پیش‌فرضِ «classic» است."""
    from instai.render import captions as engine

    return engine.is_default(ep_captions.config_for(ep))


# ------------------------------------------------------------------ steps (called by job handlers)

def media_dir(ep: Episode) -> Path:
    """پوشهٔ فایل‌های قسمت در media (ساخته می‌شود)."""
    d = Path(settings.MEDIA_ROOT) / "episodes" / str(ep.pk)
    d.mkdir(parents=True, exist_ok=True)
    return d


def step_keyframes(ctx, ep: Episode, mode: str) -> dict:
    """کی‌فریم‌ها؛ جانشین‌ها (حالتِ دمو) اینجا روی CPU اجرا می‌شوند.

    Keyframes. Placeholders (demo mode) run here on the CPU. Real images go through the GPU router: every shot is one ComfyUI task, so a
    worker PC takes shots in parallel; hero shots start from the approved character sheet (img2img / Qwen-Image-Edit) when one exists."""
    shots = missing_keyframes(ep, mode)
    engine = image_engine()
    if not shots:
        return {"generated": 0}
    w, h = kf_size(ep, mode)
    wid = str(settings_store.effective("image_workflow"))
    notes: list[str] = []
    from instai.identity import service as identity, stickshots

    for shot in shots:
        if shot.seed is None:
            shot.seed = identity.default_seed(shot, ep) or int(_h("seed", ep.pk, shot.pk), 16) % (2 ** 31)       # a locked identity brings its own seed
            shot.save(update_fields=["seed"])
    stick = [s for s in shots if stickshots.applies(s, ep)]                    # stick-figure shots are DRAWN by code: no image model, no graphics card
    if stick:
        for i, shot in enumerate(stick):
            ctx.check()
            ctx.progress(i / len(shots), f"stick keyframe {i + 1}/{len(stick)}")
            stickshots.make_keyframe(ctx, shot, ep, keyframe_hash(shot, ep, mode), kf_size(ep, mode))
        shots = [s for s in shots if s not in stick]
        if not shots:
            return {"generated": len(stick), "stick": len(stick)}
    own_model = style_workflow(ep) if engine != "placeholder" else ""
    hand = engine != "placeholder" and same_person.one_hand(services.all_shots(ep))
    if engine != "placeholder":
        from instai.gpu import compute
        from instai.providers.comfy.workflows import get_workflow

        compute.require_workflow(wid)                 # the GPU PC is off / ComfyUI not up: the keyframe job WAITS and resumes by itself (never fails)

    film = services.all_shots(ep)
    #: آدم‌های داستان پیش از نمای اول یک چهرهٔ مرجعِ آرام می‌گیرند؛ همهٔ نماها از روی همان کشیده می‌شوند
    faces = same_person.portraits(ctx, ep, shots, film, lambda s: _keyframe_path(s, ep, mode), style_prompt(ep)) if hand else {}

    def make(shot: Shot) -> int:
        """کیفریمِ یک نما را می‌سازد (تصویر، عروسک، چوبی یا ComfyUI) و دارایی را ثبت می‌کند؛ ۱ اگر ساخت."""
        _shot_live(ctx, shots, shot)
        hsh = keyframe_hash(shot, ep, mode)
        rel = f"episodes/{ep.pk}/keyframes/shot{shot.pk}-{hsh[:8]}.png"
        tmp = Path(tempfile.mkdtemp(prefix="kf-", dir=settings.MEDIA_ROOT)) / "kf.png"
        known = None
        if shot.technique in depth_shots.TALK_TECHNIQUES and engine != "placeholder":
            known = depth_shots.same_presenter(shot, services.all_shots(ep), lambda s: _keyframe_path(s, ep, mode), tmp)
        if known is not None:
            prov = {"provider": "reuse", "engine": "same presenter", "prompt": depth_shots.picture(shot), "seed": shot.seed, "job_id": ctx.job.pk,
                    "note": "the presenter of an earlier shot, a little closer"}
        elif engine == "placeholder":
            make_placeholder(tmp, w, h, f"shot {shot.scene.index}.{shot.index}", seed=f"{ep.pk}-{shot.pk}")
            prov = {"provider": "placeholder", "engine": "placeholder", "prompt": shot.image_prompt, "seed": shot.seed, "job_id": ctx.job.pk,
                    "note": "demo mode: generated placeholder, not an AI image"}
        else:
            plate = is_plate(shot, ep)      # the puppet is drawn on top: the keyframe is only the background
            talk = shot.technique in depth_shots.TALK_TECHNIQUES      # مجری: کادرِ نزدیکِ رو به دوربین، نه حالتِ بدنِ نوشته‌شده
            alone = "" if talk or plate or not empty_place.applies(shot.image_prompt) else empty_place.DESERTED
            prompt = ", ".join(x for x in (depth_shots.picture(shot) if talk else shot.image_prompt, alone, "" if shot.technique == "three_d" else shot_style(shot, ep), PLATE_SUFFIX if plate else "") if x)
            neg = ", ".join(x for x in (shot.negative_prompt, style_negative(ep), PLATE_NEGATIVE if plate else "") if x)
            left: list[str] = []
            for n in range(2 if modest_check.risky(prompt) else 1):          # بارِ دوم فقط اگر مدلِ بینا آدمِ بی‌لباس دید / the second try only for a refused picture
                base = {"prompt": modest_check.stricter(prompt) if n else modest_people(prompt), "negative_prompt": modest_negative(neg), "width": w, "height": h,
                        "seed": shot.seed + n, "steps": 12 if mode == PREVIEW else style_steps(ep)}
                before = same_person.earlier(shot, services.all_shots(ep), lambda s: _keyframe_path(s, ep, mode)) if same_person.look_of(shot) else None      # همان آدمِ نمای قبلی
                use_wid, inputs, files, note = hero.keyframe_inputs(shot, ep, base, {}, **({"found": before} if before else {}))
                again = None
                if not use_wid and not plate and same_person.cast_of(shot):
                    drawn = {s.pk: _keyframe_path(s, ep, mode) for s in services.all_shots(ep)}
                    refs, face = same_person.near(ctx, same_person.references(shot, services.all_shots(ep), lambda s: drawn.get(s.pk), ep, faces),
                                                  [*faces.values(), *(drawn.get(s.pk) for s in services.all_shots(ep) if len(same_person.cast_of(s)) > 1)])
                    again = same_person.by_reference(shot, refs, base, face)
                if not again and not use_wid and not talk and hand:
                    again = same_person.from_text(shot, base)      # عکسِ اولِ شخصیت و نماهای بی‌شخصیتِ همین فیلم هم با همان مدل: یک دستِ نقاشی در کلِ فیلم
                if again:                                   # شخصیتِ داستان: از روی عکسِ آمادهٔ خودش، تا در همهٔ نماها همان بماند
                    use_wid, inputs, files, note = again
                use_wid = use_wid or ("" if shot.technique in depth_shots.TALK_TECHNIQUES else own_model) or wid      # مجری آدمِ واقعی یا سه‌بعدی است، نه انیمه
                spec = get_workflow(use_wid)
                pic = tmp.with_name(f"try{n}.png")
                guide = pose_check.guide_of(shot) if use_wid in pose_check.GUIDED else None
                off = None
                someone = not guide and not plate and pose_check.enabled() and bool(same_person.cast_of(shot) or hero._PERSON.search(shot.image_prompt or ""))
                for turn, less in enumerate(pose_check.LESS if guide else (0.0,) * (1 + pose_check.AGAIN * someone)):      # حالتِ غلط یا دستِ سوم پذیرفته نمی‌شود: دوباره
                    ask = {**inputs, "seed": inputs["seed"] + 100 * turn, **({"denoise": round(inputs["denoise"] - less, 2)} if guide else {})} if turn else inputs
                    res = compute.run_task(ctx, "comfy.graph", {"graph": spec.build(ask), "workflow": use_wid, "timeout": 1800, "expected": spec.expected_seconds}, inputs=files)
                    drawn = tmp.with_name(f"try{n}-{turn}.png")
                    try:
                        pics = res.of_kind(*hero.IMAGE_SUFFIX)
                        if not pics:
                            raise ProviderError("ComfyUI returned no image", retryable=True)
                        shutil.move(str(pics[0]), drawn)
                    finally:
                        res.cleanup()
                    if use_wid == same_person.WORKFLOW:
                        same_person.cut(drawn, w, h)
                    found = pose_check.measure(ctx, guide, drawn) if guide else None
                    more = pose_check.extra_hands(ctx, drawn) if someone else None
                    if more is not None or (someone and off is not None):      # نشمردنی بعد از عکسِ سه‌دست: از آن بهتر است، ولی باز هم گشته می‌شود
                        found = {"worst": pose_check.UNSURE if more is None else pose_check.HAND * more}
                    if off is None or (found and found["worst"] < off):
                        shutil.move(str(drawn), pic)
                        off, made_with = (found or {}).get("worst"), ask
                    if found is None or found["worst"] <= pose_check.LIMIT:
                        break
                inputs = made_with
                face = bool(before and guide) and same_person.same_face(ctx, before[1], pic, inputs["seed"])      # همان چهرهٔ نمای اول، بی تغییرِ حالتِ بدن
                now = modest_check.check(pic, prompt) or []
                if not n or len(now) < len(left):
                    shutil.move(str(pic), tmp)
                    left = now
                    prov = {**spec.provenance(inputs), "provider": "comfyui", "job_id": ctx.job.pk, "engine": "comfyui", "device": res.device, "reference": bool(files),
                            "note": note, **({"cover_check": left} if left else {}), **({"pose_off_degrees": off} if guide and off is not None else {"extra_hands": round(off / pose_check.HAND)} if off else {}), **({"same_face": True} if face else {})}
                if not now:
                    break
        made = asset_storage.register(tmp, rel, kind="image", role="keyframe", page=page_of(ep), episode=ep, shot=shot, input_hash=hsh, provenance=prov)
        if engine != "placeholder" and not is_plate(shot, ep):
            same_person.keep(ep, shot, made)
        _cleanup(tmp.parent)
        Shot.objects.filter(pk=shot.pk).update(status="done", last_error="")
        return 1

    if engine == "placeholder":
        done = 0
        for i, shot in enumerate(shots):
            ctx.check()
            ctx.progress(i / len(shots), f"keyframe {i + 1}/{len(shots)}")
            done += make(shot)
        return {"generated": done}
    from instai.gpu import compute

    counter = {"n": 0}

    def tracked(shot):
        """`make` را اجرا و شمارندهٔ پیشرفتِ کار را بالا می‌برد."""
        r = make(shot)
        counter["n"] += 1
        ctx.progress(counter["n"] / len(shots), f"keyframe {counter['n']}/{len(shots)}")
        return r
    done = 0
    for wave in same_person.waves(shots, services.all_shots(ep) if any(same_person.look_of(s) or same_person.cast_of(s) for s in shots) else [], lambda s: _keyframe_path(s, ep, mode), faces):
        done += sum(compute.fan_out(ctx, wave, tracked, kind="comfy.graph", payload={"workflow": wid}))
    return {"generated": done, "notes": notes}


def _cancelled(ctx) -> bool:
    """True اگر لغوِ کار خواسته شده."""
    return queue.is_cancel_requested(ctx.job.pk)


def _shot_live(ctx, shots: list, shot) -> None:
    """صفحهٔ صف «شاتِ ۳ از ۸» را می‌گوید (این کار الان روی کدام شاتِ قسمت است).

    The queue screen says 'shot 3 of 8' (which shot of the episode this job is working on right now)."""
    try:
        ctx.live(shot=shots.index(shot) + 1, shots=len(shots))
    except ValueError:
        pass


def _cleanup(d: Path) -> None:
    """پوشهٔ موقت را پاک می‌کند."""
    import shutil

    shutil.rmtree(d, ignore_errors=True)


def step_tts(ctx, ep: Episode, mode: str) -> dict:
    """گامِ «روایت»: برای نماهای بی‌روایت با موتورِ گفتارِ انتخابِ صدای هر شخصیت صدا می‌سازد؛ صدای کلون‌شده بدونِ رضایتِ ثبت‌شده ⇐ خطا."""
    from instai.providers.tts import get_tts

    shots = missing_narration(ep)
    done = 0
    lang = ep.series.page.language
    for i, shot in enumerate(shots):
        ctx.check()
        ctx.progress(i / max(1, len(shots)), f"narration {i + 1}/{len(shots)}")
        ctx.live(shot=i + 1, shots=len(shots))
        voice = voice_for(shot, ep)
        if not voice["consent_ok"]:
            raise ProviderError("The cloned voice of this character has no recorded consent; it will not be used.", retryable=False, code="consent_missing")
        tts = get_tts(voice["engine"] if voice["engine"] != "auto" else None)
        hsh = narration_hash(shot, ep)
        from instai.voicetone import resolve as tone_resolve

        narrate(ctx, ep, shot, text=studio_plans.spoken(shot, ep), voice=voice, lang=lang, tts=tts, tone=tone_resolve.for_shot(shot, ep), digest=hsh, number=i + 1)
        done += 1
    return {"generated": done}


def narrate(ctx, ep: Episode, shot: Shot, *, text: str, voice: dict, lang: str, tts, tone: dict, digest: str, role: str = "narration", number: int = 0) -> Asset:
    """یک جمله را می‌گوید و دارایی‌اش را ثبت می‌کند (`role` برای زبانِ دوم `narration_en` است). واژه‌ای که گوشِ برنامه غلط شنیده در گزارشِ کار می‌آید."""
    from instai.voicetone import speak as tone_speak

    tmp = Path(tempfile.mkdtemp(prefix="tts-", dir=settings.MEDIA_ROOT)) / "n.wav"
    res = tone_speak.speak_line(ctx, tts, text, tmp, voice, lang, shot.seed, tone)
    rel = f"episodes/{ep.pk}/audio/shot{shot.pk}-{digest[:8]}.wav"
    asset = asset_storage.register(tmp, rel, kind="audio", role=role, page=page_of(ep), episode=ep, shot=shot, input_hash=digest,
                                   provenance={"engine": res.engine, "voice": res.voice, "provider": res.engine, "job_id": ctx.job.pk, "language": lang,
                                               "speaker": shot.speaker, "render_seconds": round(res.render_seconds, 2), "text": (shot.narration if role == "narration" else text)[:200],
                                               "licence": res.licence, "device": getattr(res, "device", "local"),
                                               **({"tone": res.tone} if (getattr(res, "tone", None) or {}).get("applied") or (getattr(res, "tone", None) or {}).get("reference") else {}),
                                               **({"heard": res.heard} if getattr(res, "heard", None) else {}),
                                               **({"words": res.words} if getattr(res, "words", None) else {})})
    if (getattr(res, "heard", None) or {}).get("wrong"):
        ctx.log_t("narration_misheard", "warning", shot=number or shot.index, words="، ".join(res.heard["wrong"][:5]))
    _cleanup(tmp.parent)
    return asset


def _speak(ctx, tts, text: str, out: Path, voice: dict, lang: str, seed, tone: dict | None = None):
    """یک خط گفتار؛ MOSS (GPU) از مسیریابِ GPU می‌گذرد تا رایانهٔ کارگر وقتی این رایانه ویدئو رندر می‌کند حرف بزند.

    One line of speech. MOSS (GPU) goes through the GPU router, so a worker PC can speak while this PC renders video; CPU/online engines
    (Piper, Pocket, Edge) run right here in parallel with the GPU. `tone`: the engine's own tone parameters (`voicetone/plan.engine_params`); an engine
    without `accepts_tone` never receives it."""
    from instai.providers.tts import voice_of_engine

    kw = dict(voice=voice_of_engine(tts.id, voice["voice"]) or None, language=lang, seed=seed, reference=voice["reference"] or None)
    if tone and getattr(tts, "accepts_tone", False):
        kw["tone"] = tone
    if tts.resource == "gpu" and tts.id == "moss":
        from instai.gpu import compute
        from instai.providers.tts import TTSResult
        from instai.voicetone import ear

        payload = {"engine": "moss", "text": text, "voice": kw["voice"] or "", "language": lang, "seed": seed}
        if kw.get("tone"):
            payload["tone"] = kw["tone"]            # a node with older code ignores the key; the post-processing here does not depend on it
        check = ear.check_for(text, lang)
        if check:
            payload["check"] = check                # speak, listen, speak again when a word is wrong; a node with older code ignores the key
        files = {}
        if kw["reference"]:
            files["ref.wav"] = Path(kw["reference"])
            payload["reference_input"] = "ref.wav"
        res = compute.run_task(ctx, "voice.tts", payload, inputs=files)
        try:
            src = res.file("speech.wav")
            if src is None:
                raise ProviderError("the speech task returned no audio", retryable=True)
            out.parent.mkdir(parents=True, exist_ok=True)
            shutil.move(str(src), out)
        finally:
            res.cleanup()
        r = TTSResult(out, float(res.result.get("seconds") or 0.0), "moss", str(res.result.get("voice") or ""), int(res.result.get("sample_rate") or 24000),
                      float(res.result.get("render_seconds") or res.seconds))
        r.device = res.device
        r.heard, r.clock = ear.heard_of(res.result), ear.clock_of(res.result)
        return r
    if tts.resource == "gpu":
        from instai.gpu.arbiter import ARBITER

        with ARBITER.hold(ctx, "voice"):
            return tts.synthesize(text, out, **kw)
    return tts.synthesize(text, out, **kw)


def step_clips(ctx, ep: Episode, mode: str) -> dict:
    """شات‌های قهرمانِ Wan 2.2 (تصویر‌به‌ویدئو، گذرِ کادرِ اول/آخر، زنجیره برای شات‌های بلند) از کی‌فریم‌های تأییدشده.

    Wan 2.2 hero shots (image-to-video, first/last-frame transitions, chained for long shots) from the approved keyframes. Every shot is one or
    more ComfyUI tasks on the GPU router (this PC and worker PCs); colour matched to the keyframe and checked against it and the character sheet.
    No device able to run Wan is not fatal: those shots keep the Ken Burns motion. A PC that can do it and is only away for now is waited for
    (۱۴۰۵/۱۰/۰۹: خط ده دقیقه قطع بود و هر چهار کلیپِ یک قسمت بی‌صدا عکسِ ثابت شد)."""
    from instai.gpu import compute

    from .models import ShotRender

    shots = missing_clips(ep)
    if not shots:
        return {"generated": 0}
    wid, _ = hero.i2v_workflow(page_of(ep))
    wan_ok, reasons = compute.workflow_available(wid), []
    still = [s for s in shots if s.technique in depth_shots.DEPTH_TECHNIQUES or hero.rests(s, ep)]        # آدمِ خواب هم با دوربینِ عمقی
    talk = [s for s in shots if s.technique in depth_shots.TALK_TECHNIQUES]
    fight = [s for s in shots if action_shots.is_action(s)]
    # رایانه‌ای که بلد است ولی الان نیست: صبر، نه عکسِ ثابت. بعد از این سطرها دوباره پرسیده می‌شود، چون ممکن است همین لحظه برگشته باشد
    if fight and not action_shots.available():
        action_shots.wait_if_away()
    if still and not depth_shots.available("parallax_25d"):
        depth_shots.wait_if_away("parallax_25d")
    if not wan_ok and any(s not in still + fight for s in shots):
        compute.wait_for_absent([f"comfy:{wid}"])
        wan_ok = compute.workflow_available(wid)
    if talk and wan_ok and not depth_shots.available("talking_video"):
        depth_shots.wait_if_away("talking_video")
    if fight and not action_shots.available():
        reasons.append("no PC has the action engine")
        shots = [s for s in shots if s not in fight]
        fight = []
    if still and not depth_shots.available("parallax_25d"):
        reasons.append("no PC has the depth camera (depth model not installed)")
        shots = [s for s in shots if s not in still]
    if talk and wan_ok and not depth_shots.available("talking_video"):
        reasons.append("no PC has lip-sync (LatentSync not installed)")
        shots = [s for s in shots if s not in talk]
    if not wan_ok and any(s not in still + fight for s in shots):
        reasons.append(f"no PC can run the video workflow {wid} (ComfyUI down or model files missing)")
        shots = [s for s in shots if s in still + fight]
    skipped = len(missing_clips(ep)) - len(shots) if reasons else 0
    for reason in reasons:
        ctx.log_t("clips_skipped", "warning", reason=reason)
    if not shots:
        return {"generated": 0, "skipped": skipped, "reason": "; ".join(reasons)}
    counter = {"n": 0}

    def one(shot: Shot) -> int:
        """کلیپِ ویدئوییِ یک نما را از کیفریم می‌سازد (Wan، با زنجیرهٔ کلیپ‌ها)."""
        _shot_live(ctx, shots, shot)
        kf = current(shot, "keyframe")
        rec = ShotRender.objects.create(shot=shot, technique=shot.technique, status="running", params={"workflow": wid, "duration": shot.duration_sec})
        try:
            v_pos, v_neg = style_video(ep)
            nar = current(shot, "narration")
            if shot in still:
                r = depth_shots.depth_clip(ctx, shot, kf, studio_plans.length(shot, ep, nar), breath=framing.BREATH if hero.rests(shot, ep) else 0.0)
            elif shot in fight:
                r = action_shots.make_clip(ctx, shot, ep, studio_plans.length(shot, ep, nar),
                                           action_shots.face_of(shot, ep, lambda s: _keyframe_path(s, ep, mode), services.all_shots(ep)))
            elif shot.technique in depth_shots.TALK_TECHNIQUES:
                r = depth_shots.talking_clip(ctx, shot, ep, kf, nar, studio_plans.length(shot, ep, nar), prompt=modest_people(depth_shots.TALKING),
                                             seed=shot.seed or 1, negative_extra=modest_negative(v_neg))
            else:
                r = hero.make_clip(ctx, shot, ep, kf, next_keyframe(shot, ep) if shot.technique == "wan_flf" else None,
                                   prompt=modest_people(hero.video_prompt(shot, v_pos)),
                                   seed=shot.seed or 1, flf=shot.technique == "wan_flf", negative_extra=modest_negative(v_neg))
        except BaseException as e:
            ShotRender.objects.filter(pk=rec.pk).update(status="failed", error=str(e)[:500])
            if shot.technique in depth_shots.CLIP_TECHNIQUES + action_shots.TECHNIQUES and isinstance(e, ProviderError) and not e.retryable:
                ctx.log_t("clips_skipped", "warning", reason=str(e)[:200])      # این نما عکسِ ثابت می‌ماند؛ بقیهٔ فیلم ساخته می‌شود
                return 0
            raise
        chash = clip_hash(shot, kf, ep)
        rel = f"episodes/{ep.pk}/clips/shot{shot.pk}-{chash[:8]}.mp4"
        asset = asset_storage.register(r["path"], rel, kind="video", role="shot_clip", page=page_of(ep), episode=ep, shot=shot, input_hash=chash,
                                       provenance={"workflow": r["workflow"], "provider": {"depth_camera": "depth", "anime_action": "action"}.get(r["workflow"], "comfyui"), "job_id": ctx.job.pk, "device": r["device"], "segments": r["segments"],
                                                   "colour_match": r["colour"], "consistency": r["qc"], "first_last_frame": r["flf"], "notes": r["notes"]})
        if r.get("sound"):
            asset_storage.register(r["sound"], f"episodes/{ep.pk}/clips/shot{shot.pk}-{chash[:8]}.wav", kind="audio", role=action_shots.SOUND, page=page_of(ep), episode=ep, shot=shot, input_hash=chash,
                                   provenance={"provider": "action", "workflow": r["workflow"], "job_id": ctx.job.pk, "device": r["device"], "note": "synthesized with the action clip"})
        _cleanup(r["path"].parent)
        ShotRender.objects.filter(pk=rec.pk).update(status="done", asset=asset, device=r["device"], seconds=r["seconds"], qc=r["qc"],
                                                    params={"workflow": r["workflow"], "segments": r["segments"], "colour": r["colour"], "notes": r["notes"]})
        counter["n"] += 1
        ctx.progress(counter["n"] / len(shots), f"video {counter['n']}/{len(shots)}")
        return 1
    done = 0
    for group, kind, payload in (([s for s in shots if s in still], "image.move", {}), (fight, "comfy.graph", {"workflow": action_shots.WORKFLOW}), ([s for s in shots if s not in still + fight], "comfy.graph", {"workflow": wid})):
        done += sum(compute.fan_out(ctx, group, one, kind=kind, payload=payload)) if group else 0
    return {"generated": done, **({"skipped": skipped, "reason": "; ".join(reasons)} if reasons else {})}


def smooth_motion(ep: Episode) -> bool:
    """آیا سبکِ این قسمت فریمِ میانی می‌پذیرد؟ سبک‌های کم‌فریم (استاپ‌موشن، انیمهٔ ۱۲ فریمی) نه: نرم شدن حالشان را می‌برد.

    May generated clips get in-between frames? Not in styles that are animated on purpose with few frames."""
    style = style_library.get_style(style_library.look_of(page_of(ep), ep.series).get("style_key") or "") or {}
    return float(style.get("fps_feel") or 24) >= 20


def shot_specs(ep: Episode, mode: str) -> tuple[list[asm.ShotSpec], list[str]]:
    """`ShotSpec`ها از دارایی‌ها و یادداشت‌های جاری و تنزل‌ها (یادداشت‌های فنیِ انگلیسی).

    ShotSpecs from current assets + notes about fallbacks (English technical notes)."""
    specs, notes, _fallbacks = shot_specs_full(ep, mode)
    return specs, notes


def shot_specs_full(ep: Episode, mode: str, lang: str = "") -> tuple[list[asm.ShotSpec], list[str], list[dict]]:
    """`ShotSpec`ها، یادداشت‌ها و فهرستِ ساختاریِ شات‌هایی که به تصویرِ ثابت با دوربین تنزل می‌کنند. `lang`: فیلمِ زبانِ دوم (گفتار و زیرنویسِ `second_language`).

    ShotSpecs from current assets, notes, and the STRUCTURED list of shots that fall back to a still with a camera move
    (`production.fallbacks`): the job log, the video's provenance and the quality check all read that list."""
    from . import fallbacks as fb_mod

    specs, notes, fallbacks = [], [], []
    studio_plans.forget(ep)
    shots = services.all_shots(ep)
    smooth = smooth_motion(ep)
    for i, s in enumerate(shots):
        kf, nar, clip = current(s, "keyframe"), current(s, second_language.role("narration", lang)), current(s, "shot_clip")
        if s.technique == "motion_graphics":
            from instai.motion_plan import shots as motion

            clip = motion.current_clip(s)                 # the Remotion clip of THIS shot (not a stale video clip of an earlier technique)
        layers = None
        puppet_scene = None
        if s.technique == "puppet_2d" and not hero.acted(s, ep):
            clip = None                                   # عروسک ساخته شده: کلیپِ ویدیوییِ پیشین دیگر به کار نمی‌آید
        if s.technique == "puppet_2d":
            from . import puppet as puppet_mod

            puppet_scene, pnotes = puppet_mod.build_scene(
                s, ep, narration=nar, keyframe=kf, duration=studio_plans.length(s, ep, nar),
                language=lang or page_of(ep).language, demo_mode=image_engine() == "placeholder")
            notes += pnotes
        fb = fb_mod.shot_fallback(s, ep, mode, have_clip=bool(clip))
        if fb:
            fallbacks.append(fb)
            notes.append(fb["en"])
        last = i == len(shots) - 1
        seconds = studio_plans.seconds(s, ep)
        if mode == FINAL and clip and (s.technique in hero.HERO_TECHNIQUES + depth_shots.CLIP_TECHNIQUES + action_shots.TECHNIQUES or hero.acted(s, ep)) and clip.duration_sec and seconds > max(float(s.duration_sec), clip.duration_sec + 0.3):
            notes.append(f"shot {i + 1}: the edit plan asks for {seconds:.1f} s but its video clip is {clip.duration_sec:.1f} s long; it was not stretched into a still")
            seconds = max(float(s.duration_sec), round(clip.duration_sec + 0.3, 2))
        specs.append(asm.ShotSpec(
            key=str(s.pk), duration=seconds, pause=studio_plans.pause(s, ep), grade=studio_plans.grade(s, ep), image=str(asset_storage.storage.path_for(kf.path)) if kf else None,
            video=str(asset_storage.storage.path_for(clip.path)) if (clip and (mode == FINAL or s.technique == "motion_graphics")) else None, layers=layers, camera=s.camera or {},
            technique=s.technique, transition="cut" if last else studio_plans.transition(s, ep),
            smooth=smooth and not action_shots.is_action(s), audio=str(asset_storage.storage.path_for(nar.path)) if nar else None, audio_duration=(nar.duration_sec or 0.0) if nar else 0.0,
            subtitle=second_language.text_of(s, ep, lang) if lang else s.narration, puppet=puppet_scene,
            written=bool(clip and not lang and s.technique == "motion_graphics" and _diagram_says_it(s)), words=(nar.provenance or {}).get("words") if nar else None))
    return specs, notes, fallbacks


def _diagram_says_it(shot) -> bool:
    """آیا نمودارِ این نما خودش بیشترِ جملهٔ گوینده را روی صفحه نوشته است (پس زیرنویسِ حک‌شده تکراری می‌شود)؟"""
    from instai.motion_plan import shots as motion

    plan = motion.latest_plan(shot)
    return bool(plan and motion.already_written(plan.spec, shot.narration))


def step_assemble(ctx, ep: Episode, mode: str, lang: str = "") -> dict:
    """گامِ «مونتاژ»: همهٔ نماها (حرکتِ دوربین، عروسک، موشن‌گرافیک، ویدئو) + روایت + موسیقی + زیرنویس را به یک ویدئو تبدیل و دارایی را ثبت می‌کند؛
    قسمتِ بی‌نما ⇐ not_ready. `lang`: فیلمِ زبانِ دوم؛ دارایی‌هایش نقشِ جدا دارند و کاورِ قسمت دست نمی‌خورد.
    """
    specs, notes, fallbacks = shot_specs_full(ep, mode, lang)
    named = lambda base: second_language.role(base, lang)  # noqa: E731
    if not specs:
        raise DomainError("not_ready", "قسمت هیچ شاتی ندارد.")
    shown = {f["en"] for f in fallbacks}
    for f in fallbacks:
        ctx.log_bi(f["fa"], f["en"], "warning")      # both languages (the report and the job log are read by the owner)
    for n in notes:
        if n not in shown:
            ctx.log_note(n, "warning")
    for fa, en, level in studio_plans.report(ep):
        ctx.log_bi(fa, en, level)
    if any(s.image is None and s.video is None and not s.puppet for s in specs):
        raise ProviderError("some shots have no image yet; run the production step again", retryable=False, code="not_ready")
    opts = render_options(ep, mode)
    if lang:
        opts.language = lang
    from . import mixing

    opts.tracks = mixing.resolve(ep, specs, asm.plan_timeline(specs))
    if opts.tracks:
        ctx.log_t("mixing", n=len(opts.tracks))
    work = Path(tempfile.mkdtemp(prefix="asm-", dir=settings.MEDIA_ROOT))
    try:
        clips: list[Path] = []
        shots = services.all_shots(ep)
        for i, (spec, shot) in enumerate(zip(specs, shots)):
            ctx.check()
            ctx.progress(0.05 + 0.55 * i / len(specs), f"shot clip {i + 1}/{len(specs)}")
            dur = asm.shot_duration(spec)
            from . import puppet as puppet_mod

            chash = _h("clip", spec.image and Path(spec.image).name, spec.video and Path(spec.video).name, spec.camera, round(dur, 3),
                       opts.width, opts.height, opts.fps, mode, puppet_mod.spec_hash_parts(spec.puppet),
                       *([enhance.VERSION, spec.smooth] if mode == FINAL and spec.video else []))      # only clips the finishing pass can touch are made again
            cached = Asset.objects.filter(shot=shot, role__in=("render_clip", named("clip")), is_current=True, input_hash=chash).first()
            if cached and asset_storage.storage.exists(cached.path):
                clips.append(asset_storage.storage.path_for(cached.path))
                continue
            out = work / f"clip{i:03d}.mp4"
            t_clip = time.time()
            asm.render_shot_clip(spec, opts, out, duration=dur, ctx=ctx)
            if spec.puppet:
                from .models import ShotRender

                ShotRender.objects.create(shot=shot, technique="puppet_2d", status="done", device="local", seconds=round(time.time() - t_clip, 2),
                                          params={"mode": mode, "lipsync": spec.puppet.get("lipsync"), "rig": spec.puppet.get("rig"), "duration": round(dur, 2)})
            rel = f"episodes/{ep.pk}/clips/render-shot{shot.pk}-{chash[:8]}.mp4"
            a = asset_storage.register(out, rel, kind="video", role=named("clip") if lang else "render_clip", page=page_of(ep), episode=ep, shot=shot, input_hash=chash,
                                       provenance={"mode": mode, "technique": spec.technique, "camera": spec.camera, "job_id": ctx.job.pk})
            clips.append(asset_storage.storage.path_for(a.path))
        ctx.progress(0.6, "joining, mixing, subtitles")
        out = work / "episode.mp4"
        info = asm.assemble(specs, clips, opts, out, work / "work", ctx=ctx, on_progress=lambda f: ctx.progress(0.6 + 0.35 * f, "encoding"))
        delivery_audio = deliveryqc.after_render(ctx, page_of(ep), mode, out, specs, info["timeline"], opts.tracks, work, target=opts.target_lufs)   # loudness settled to the target + the sound check (never fails a render)
        stamp = _h(ctx.job.pk, mode)[:6]
        name = f"{mode}-{lang}-{stamp}" if lang else f"{mode}-{stamp}"
        rel = f"episodes/{ep.pk}/renders/{name}.mp4"
        thash = film_hash(ep, mode, lang)
        video = asset_storage.register(out, rel, kind="video", role=named(mode), page=page_of(ep), episode=ep, input_hash=thash, loudness=True,
                                       provenance={"mode": mode, **({"language": lang} if lang else {}), "width": opts.width, "height": opts.height, "fps": opts.fps, "job_id": ctx.job.pk,
                                                   "shots": len(specs), "techniques": sorted({s.technique for s in specs}), "notes": notes,
                                                   "fallbacks": fallbacks,
                                                   "subtitle_cues": info["cues"], "captions": info.get("captions") or {}, "workflow": "ffmpeg-assembly@1",
                                                   "expected_duration": info["duration"], "target_lufs": float(opts.target_lufs),
                                                   **({"studio_plans": used} if (used := {k: n for k, n in studio_plans.load(ep)["used"].items() if n}) else {}), **delivery_audio})
        if not lang:
            cover_tmp = work / "cover.png"
            asm.extract_cover(asset_storage.storage.path_for(video.path), cover_tmp, at=min(1.0, info["duration"] / 2))
            asset_storage.register(cover_tmp, f"episodes/{ep.pk}/renders/{mode}-{stamp}-cover.png", kind="image", role="cover", page=page_of(ep), episode=ep,
                                   provenance={"from": video.pk})
        ass = work / "work" / "sub.ass"
        if ass.exists():
            asset_storage.register(ass, f"episodes/{ep.pk}/renders/{name}.ass", kind="subtitle", role=named("subs") if lang else "subtitles", page=page_of(ep),
                                   episode=ep, probe=False, provenance={"from": video.pk})
        srt = work / "work" / "episode.srt"
        if srt.exists():                                       # the soft copy of the captions: YouTube / Aparat take it, and the publishing package ships it
            asset_storage.register(srt, f"episodes/{ep.pk}/renders/{name}.srt", kind="subtitle", role=named("subs") if lang else "subtitles", page=page_of(ep), episode=ep,
                                   probe=False, provenance={"from": video.pk, "format": "srt", "captions": info.get("captions") or {}})
    finally:
        _cleanup(work)
    return {"asset_id": video.pk, "duration": info["duration"], "notes": notes, "mode": mode, "captions": info.get("captions") or {}}


# ------------------------------------------------------------------ quality control

def run_qc(ep: Episode, video: Asset) -> dict:
    """کنترلِ کیفیتِ ویدئوی ساخته‌شده (مدت، رزولوشن، صدا، بلندی، فریمِ سیاه/ثابت) و گزارش را روی دارایی می‌گذارد."""
    from instai.render import qc

    page = page_of(ep)
    path = asset_storage.storage.path_for(video.path)
    report = qc.technical(path, expected_duration=_expected_duration(ep, video), width=video.width, height=video.height,
                          target_lufs=target_lufs(ep), loudness=video.loudness_lufs, settled=deliveryqc.settled_of(video))
    checks = report["checks"]
    checks += deliveryqc.audio_rows(video, path)        # doubled voice, music over the voice, phase: each names the shot and the track
    sc = ep.script_checks or {}
    checks.append({"name": "script", "level": "ok" if sc.get("ok", True) else "warn", "value": sc.get("warnings", []),
                   "message": "فیلم‌نامه: کامل بودن، طول و سرعت خواندن" if sc.get("ok", True) else "هشدار فیلم‌نامه: " + "، ".join(sc.get("warnings", []))})
    chars = {c.name for c in page.characters.all()} | {"", "راوی", "Narrator", "narrator"}
    unknown = sorted({s.speaker for s in services.all_shots(ep) if s.speaker not in chars})
    checks.append({"name": "continuity", "level": "warn" if unknown else "ok", "value": unknown,
                   "message": "گوینده‌هایی که در لیست شخصیت‌ها نیستند: " + "، ".join(unknown) if unknown else "هماهنگی با شخصیت‌ها و حافظه‌ی داستان"})
    from instai.providers.tts import engine_name

    used = _voice_engines_used(ep)
    flagged = [e for e in used if e["commercial"] == "no"]
    checks.append({"name": "voice_licence", "level": "warn" if flagged else "ok", "value": {"engines": [e["engine"] for e in used], "warnings": flagged},
                   "message": ("صدای غیرتجاری یا غیررسمی در این قسمت به کار رفته است: " + "، ".join(engine_name(e["engine"]) for e in flagged)
                               + " — برای انتشار تجاری از MOSS یا Piper (با مجوز بررسی‌شدهٔ صدا) استفاده کنید.") if flagged else
                   "موتورهای صدا: " + ("، ".join(engine_name(e["engine"]) for e in used) or "—")})
    from . import fallbacks as fb_mod

    recorded = (video.provenance or {}).get("fallbacks")             # what the assembly really did (older videos: ask the shots now)
    checks.append(fb_mod.qc_check(recorded if recorded is not None else fb_mod.episode_fallbacks(ep, video.role or "preview")))
    row = _autofix_row(ep) if video.role == FINAL else None       # «تعمیرِ خودکار»: only the final video uses the generated clips
    if row:
        checks.append(row)
    from instai.chanid import guard as identity_guard

    try:
        row = identity_guard.qc_row(ep)             # «هم‌خوانی با هویتِ کانال»: only when the channel has an identity
    except Exception:  # noqa: BLE001 - never block a quality report
        row = None
    if row:
        checks.append(row)
    mem = services.memory_digest(ep.series, before_episode=ep.number)
    checks.append({"name": "open_threads", "level": "info", "value": len(mem["open_threads"]),
                   "message": f"{len(mem['open_threads'])} رشته‌ی باز داستان از قسمت‌های قبل"})
    if ep.series.page.format == formats.EXPLAINER:
        nums = services.unsupported_numbers(ep)
        unsup = (ep.research or {}).get("unsupported_count", 0) if ep.research else None
        checks.append({"name": "claims", "level": "warn" if (nums or unsup or not ep.research) else "ok", "value": {"numbers": nums, "unsupported": unsup},
                       "message": ("ادعای بدون منبع / عددِ بی‌منبع: " + "، ".join(nums)) if (nums or unsup) else (
                           "ادعاها منبع دارند" if ep.research else "پژوهش و منبع برای این قسمت ثبت نشده است")})
    from instai.core.fa_digits import fa_numbers

    for c in checks:                                         # the Persian sentence carries Persian digits; the English twin (`message_en`) is untouched
        if isinstance(c.get("message"), str):
            c["message"] = fa_numbers(c["message"])
    report["ok"] = not any(c["level"] == "fail" for c in checks)
    report["warnings"] = sum(1 for c in checks if c["level"] == "warn")
    return report


def _autofix_row(ep: Episode) -> dict | None:
    """آنچه نگهبانِ ویدیو دربارهٔ کلیپ‌های جاریِ قسمت گفته (`autofix.qc_check`)، یا None."""
    from . import autofix
    from . import fallbacks as fb_mod

    rows = []
    for shot in services.all_shots(ep):
        clip = current(shot, "shot_clip")
        record = (((clip.provenance if clip else None) or {}).get("consistency") or {}).get("autofix")
        if record:
            rows.append((*fb_mod.shot_label(shot), record))
    return autofix.qc_check(rows)


def _voice_engines_used(ep: Episode) -> list[dict]:
    """حقایقِ مجوزِ هر موتورِ گفتار پشتِ داراییِ روایتِ جاریِ قسمت (از منشأِ دارایی).

    Licence facts of every speech engine behind the current narration assets of the episode (from asset provenance)."""
    from instai.providers.tts import licence_of

    seen: dict[str, dict] = {}
    for a in Asset.objects.filter(episode=ep, role="narration", is_current=True):
        eng = (a.provenance or {}).get("engine")
        if eng and eng not in seen:
            seen[eng] = licence_of(eng)
    return list(seen.values())


def _expected_duration(ep: Episode, video: Asset) -> float:
    """مدتِ مورد انتظارِ ویدئو از منشأش."""
    prov = video.provenance or {}
    return float(prov.get("expected_duration") or video.duration_sec or 0)
