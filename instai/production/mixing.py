"""موسیقی، فضا و افکت‌های صوتیِ قسمت: طرح‌ریزی (از تنظیمِ صدای صفحه، مکانِ صحنه‌ها و متنِ `sfx` نماها)، ساخت (موسیقی با ACE-Step و فضا/افکت با MOSS-SoundEffect از طریقِ مسیریابیِ GPU) و نشانی‌یابیِ ترک‌ها برای مونتاژ. فراخوان: production/api_post.py، production/pipeline.py.

Music, ambience and sound effects of an episode: planning (from the page's audio settings, the scenes' locations and the shots' `sfx` text),
generation (ACE-Step music, MOSS-SoundEffect ambience/SFX through the GPU router - a worker PC can make them), and resolution to absolute
timeline positions for the FFmpeg mix (ducking under dialogue, fades, gains). The filter maths lives in render/assemble.py."""
from __future__ import annotations

import math
import re
import shutil
import subprocess
import tempfile
import time
import wave
from pathlib import Path

from django.conf import settings

from instai.assets import storage as asset_storage
from instai.gpu import compute
from instai.providers.base import ProviderError
from instai.story import services

from .models import MixTrack, PageProductionConfig

MOOD_PROMPTS = {"calm": "calm soft ambient piano and pads", "epic": "epic cinematic orchestral build, drums", "tense": "tense dark suspense underscore",
                "happy": "light happy upbeat acoustic, ukulele and claps", "sad": "melancholic slow piano and strings", "mystery": "mysterious airy pads, subtle plucks"}
SFX_MAX = 30.0
#: موسیقی این‌قدر ثانیه بلندتر خواسته می‌شود، چون مدل چند ثانیهٔ آخر را سکوت می‌گذارد (قطعهٔ ۲۰ ثانیه‌ای ۴ ثانیه سکوت داشت) و در حلقه، میانِ قسمت سکوت می‌افتاد
MUSIC_SPARE = 6.0


def music_prompt(page) -> str:
    """پرامپتِ موسیقیِ زمینه از حالِ‌وهوای تنظیمِ صدای صفحه (آرام، پرانرژی، ...)."""
    aud = page.profile("audio")
    mood = (aud.get("music_mood") or "calm").lower()
    return f"{MOOD_PROMPTS.get(mood, mood)}, instrumental background music for a short video, no vocals, steady tempo"


def plan(ep) -> list[MixTrack]:
    """اگر قسمت ترک ندارد ترک‌های برنامه‌ریزی‌شده (هنوز تولیدنشده) را می‌سازد.

    Create the planned (not yet generated) tracks of an episode if it has none: one music bed, one ambience per scene with a location,
    one effect per shot with `sfx` text. Existing tracks are never replaced."""
    if ep.mix_tracks.exists():
        return list(ep.mix_tracks.all())
    page = ep.series.page
    aud = page.profile("audio")
    cfg = PageProductionConfig.objects.filter(page=page).first()
    out: list[MixTrack] = []
    if aud.get("music_enabled") and (cfg is None or cfg.music_enabled):
        out.append(MixTrack.objects.create(episode=ep, kind="music", label="موسیقیِ زمینه", prompt=music_prompt(page), gain_db=float(aud.get("music_volume_db", -22)), duck=True,
                                           fade_in=1.0, fade_out=2.0, origin="auto"))
    for scene in ep.scenes.all():
        shots = list(scene.shots.all())
        if scene.location and shots and aud.get("sfx_enabled"):
            out.append(MixTrack.objects.create(episode=ep, shot=shots[0], kind="ambience", label=f"فضای {scene.location}"[:160],
                                               prompt=f"ambience of {scene.location}, no music, no speech", gain_db=-26.0, duck=True, fade_in=0.8, fade_out=0.8,
                                               origin="auto"))
        for s in shots:
            if (s.sfx or "").strip() and aud.get("sfx_enabled"):
                out.append(MixTrack.objects.create(episode=ep, shot=s, kind="sfx", label=s.sfx[:160], prompt=s.sfx.strip(), gain_db=-12.0, duck=False, fade_in=0.02, fade_out=0.15,
                                                   origin="auto"))
    return out


#: موسیقیِ کوتاه‌تر از این (ثانیه) برای رسیدن به طولِ خواسته‌شده تکرار نمی‌شود؛ همپوشانیِ دو تکه (ثانیه)
LOOP_MIN, BLEND = 10.0, 2.0


def _quiet_db(exe: str, src: Path) -> float:
    """از چه بلندایی به پایین برای این قطعه «سکوت» است: ۲۴ دسی‌بل پایین‌تر از بلندیِ میانگینِ خودش (بینِ ۵۸- و ۳۸-)؛ سنجیده نشد ⇐ ۴۸-."""
    said = subprocess.run([exe, "-nostdin", "-hide_banner", "-i", str(src), "-af", "volumedetect", "-f", "null", "-"], capture_output=True, timeout=300,
                          creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    m = re.search(rb"mean_volume:\s*(-?[\d.]+) dB", said.stderr or b"")
    return max(-58.0, min(-38.0, float(m.group(1)) - 24.0)) if m else -48.0


def trim_music(path: Path, want: float) -> bool:
    """سکوتِ اول و آخرِ موسیقی را می‌بُرد و آن را درست به طولِ `want` ثانیه با محوِ نرمِ ۱٫۵ ثانیه‌ای می‌رساند؛ هر شکستی ⇐ همان فایل. (از NMarketing: services/audio/studio.py)

    Cut the silence ACE-Step leaves at both ends (once 17 of 60 seconds), carry a piece that became too short on with a two-second blend, and fade out
    at the asked length, in place. False = the file was left as it is."""
    from instai.core import runtime

    exe = runtime.ffmpeg_info().get("ffmpeg") or ""
    cut, joined, out = path.with_suffix(".cut.wav"), path.with_suffix(".join.wav"), path.with_suffix(".fit.wav")

    def run(src: Path, chain: str, dst: Path, times: int = 0) -> bool:
        """یک بار ffmpeg با زنجیرهٔ فیلتر (`times` > 0 ⇐ همان ورودی چند بار با filter_complex). True اگر فایلِ خروجی ساخته شد."""
        how = [x for _ in range(times) for x in ("-i", str(src))] + ["-filter_complex", chain, "-map", "[out]"] if times else ["-i", str(src), "-af", chain]
        done = subprocess.run([exe, "-nostdin", "-y", "-v", "error", *how, str(dst)], capture_output=True, timeout=300,
                              creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        return done.returncode == 0 and dst.is_file()

    def length_of(f: Path) -> float:
        """مدتِ یک WAV به ثانیه."""
        with wave.open(str(f)) as w:
            return w.getnframes() / float(w.getframerate() or 1)

    try:
        if not exe:
            return False
        quiet = f"silenceremove=start_periods=1:start_threshold={_quiet_db(exe, path):.0f}dB:start_duration=0.25:start_silence=0.32"
        if not run(path, f"{quiet},areverse,{quiet},areverse", cut):
            return False
        have = length_of(cut)
        if have < 3:
            return False
        if LOOP_MIN <= have < want - 0.5:
            times = min(12, math.ceil((want - BLEND) / (have - BLEND)))
            chain = ";".join(f"{'[0]' if i == 1 else f'[a{i - 1}]'}[{i}]acrossfade=d={BLEND}:c1=qsin:c2=qsin[{'out' if i == times - 1 else f'a{i}'}]" for i in range(1, times))
            if run(cut, chain, joined, times):
                joined.replace(cut)
                have = length_of(cut)
        length = min(have, want)
        if not run(cut, f"atrim=0:{length:.3f},afade=t=out:st={max(0.0, length - 1.5):.3f}:d=1.5", out):
            return False
        out.replace(path)
        return True
    except (OSError, wave.Error, EOFError, subprocess.SubprocessError):
        return False
    finally:
        for f in (cut, joined, out):
            f.unlink(missing_ok=True)


def unpack(src: Path, dst: Path) -> None:
    """خروجیِ صوتیِ گره را به WAVِ `dst` می‌رساند: WAV جابه‌جا و فشرده (m4a) باز می‌شود؛ باز نشد ⇐ ProviderError (کار دوباره امتحان می‌شود)."""
    from instai.core import runtime

    if src.suffix.lower() == ".wav":
        shutil.move(str(src), dst)
        return
    exe = runtime.ffmpeg_info().get("ffmpeg") or ""
    try:
        done = subprocess.run([exe, "-nostdin", "-y", "-v", "error", "-i", str(src), "-c:a", "pcm_s16le", str(dst)], capture_output=True, timeout=300,
                              creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    except (OSError, subprocess.SubprocessError) as e:
        raise ProviderError(f"the music file could not be opened: {e}", retryable=True) from e
    if done.returncode != 0 or not dst.is_file():
        raise ProviderError("the music file could not be opened", retryable=True)


def generate(ctx, track: MixTrack) -> dict:
    """صدای یک ترک را روی بهترین دستگاهِ آزاد می‌سازد و ثبت می‌کند.

    Make the audio of one track on the best free device and register it. Demo mode (sfx/music engine 'fake') makes test tones locally."""
    ep = track.episode
    seconds = 8.0
    if track.kind == "music":
        seconds = min(240.0, max(10.0, float(sum(s.duration_sec for s in services.all_shots(ep)) + 2)))
    elif track.kind == "ambience":
        seconds = SFX_MAX
    elif track.shot_id:
        seconds = min(SFX_MAX, max(1.0, float(track.shot.duration_sec)))
    MixTrack.objects.filter(pk=track.pk).update(status="generating", error="")
    t0 = time.time()
    try:
        kind = "voice.music" if track.kind == "music" else "voice.sfx"
        from instai.core import settings_store

        engine_key = "music_engine" if track.kind == "music" else "sfx_engine"
        payload = {"prompt": track.prompt or track.label, "seconds": seconds, "seed": int(track.pk) * 13 + 5}
        if str(settings_store.effective(engine_key) or "auto") == "fake":
            from instai.providers.audio import get_generator

            tmp = Path(tempfile.mkdtemp(prefix="mix-", dir=settings.MEDIA_ROOT)) / "a.wav"
            r = get_generator("music" if track.kind == "music" else "sfx").generate(payload["prompt"], seconds, tmp, seed=payload["seed"])
            engine, licence, device = r.engine, r.licence, "local"
        else:
            if track.kind == "music":
                payload["seconds"] = seconds + MUSIC_SPARE
                payload["format"] = "m4a"               # کوچک فرستاده می‌شود تا کارتِ گرافیک پشتِ ارسال نماند
            res = compute.run_task(ctx, kind, payload)
            try:
                f = (res.file("music.m4a") or res.file("music.wav")) if track.kind == "music" else res.file("sfx.wav")
                if f is None:
                    raise ProviderError("the audio task returned no file", retryable=True)
                tmp = Path(tempfile.mkdtemp(prefix="mix-", dir=settings.MEDIA_ROOT)) / "a.wav"
                unpack(f, tmp)
                if track.kind == "music":
                    trim_music(tmp, seconds)
            finally:
                res.cleanup()
            engine, licence, device = res.result.get("engine", ""), res.result.get("licence", ""), res.device
        rel = f"episodes/{ep.pk}/mix/track{track.pk}-{int(time.time())}.wav"
        a = asset_storage.register(tmp, rel, kind="audio", role="music" if track.kind in ("music", "ambience") else "sfx", page=ep.series.page, episode=ep,
                                   shot=None, provenance={"purpose": "mix", "track": track.pk, "kind": track.kind, "prompt": payload["prompt"], "engine": engine, "licence": licence,
                                                          "device": device, "seed": payload["seed"], "render_seconds": round(time.time() - t0, 1)})
        shutil.rmtree(tmp.parent, ignore_errors=True)
        MixTrack.objects.filter(pk=track.pk).update(status="ready", asset=a)
        return {"asset_id": a.pk, "engine": engine, "device": device, "seconds": a.duration_sec}
    except BaseException as e:
        MixTrack.objects.filter(pk=track.pk).update(status="failed", error=str(e)[:400])
        raise


OWN_MAX = 11 * 1024 * 1024
OWN_KINDS = (".mp3", ".wav", ".m4a", ".aac", ".ogg", ".opus", ".flac")


def add_own(ep, *, data_b64: str, filename: str, kind: str = "music", replace: bool = True) -> MixTrack:
    """صدای خودِ کاربر (موسیقی، فضا یا افکت) را روی قسمت می‌گذارد: base64 ⇒ WAVِ ۴۸ کیلوهرتز ⇒ ترکِ آماده.

    ورودی: `filename` فقط برای پسوند و برچسب است. `replace=True` ⇒ موسیقی‌های قبلیِ قسمت از میکس برداشته می‌شوند تا دو موسیقی روی هم نیفتد
    (فایلشان می‌ماند). فایلِ خراب یا بزرگ ⇒ DomainError با پیامِ فارسی.

    Put the user's own audio on an episode: decode, convert to 48 kHz WAV, register, make a READY track. With `replace` earlier music leaves the mix."""
    import base64
    import binascii

    from instai.core.errors import DomainError
    from instai.core import runtime

    name = Path(str(filename or "audio")).name
    if kind not in ("music", "ambience", "sfx"):
        raise DomainError("validation_error", "نوع باید موسیقی، فضا یا افکت باشد.", message_en="Kind must be music, ambience or sfx.", http_status=400)
    if Path(name).suffix.lower() not in OWN_KINDS:
        raise DomainError("validation_error", "این نوع فایل پذیرفته نیست؛ mp3، wav، m4a، ogg یا flac بدهید.", message_en="Use an mp3, wav, m4a, ogg or flac file.", http_status=400)
    raw = str(data_b64 or "")
    raw = raw.split(",", 1)[1] if "," in raw[:80] else raw
    try:
        blob = base64.b64decode(raw, validate=False)
    except (binascii.Error, ValueError):
        blob = b""
    if not blob or len(blob) > OWN_MAX:
        raise DomainError("validation_error", "فایل خالی است یا از ۱۱ مگابایت بزرگ‌تر است.", message_en="The file is empty or larger than 11 MB.", http_status=400)
    exe = runtime.ffmpeg_info().get("ffmpeg") or ""
    tmp = Path(tempfile.mkdtemp(prefix="own-", dir=settings.MEDIA_ROOT))
    try:
        src, dst = tmp / ("in" + Path(name).suffix.lower()), tmp / "own.wav"
        src.write_bytes(blob)
        try:
            done = subprocess.run([exe, "-nostdin", "-y", "-v", "error", "-i", str(src), "-vn", "-t", "900", "-ar", "48000", "-ac", "2", "-c:a", "pcm_s16le", str(dst)],
                                  capture_output=True, timeout=300, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
            ok = done.returncode == 0 and dst.is_file() and dst.stat().st_size > 5000
        except (OSError, subprocess.SubprocessError):
            ok = False
        if not ok:
            raise DomainError("validation_error", "این فایل باز نشد؛ شاید خراب است یا صدا ندارد.", message_en="The file could not be opened; it may be damaged or have no sound.", http_status=400)
        aud = ep.series.page.profile("audio")
        a = asset_storage.register(dst, f"episodes/{ep.pk}/mix/own-{int(time.time() * 1000)}.wav", kind="audio", role="sfx" if kind == "sfx" else "music", page=ep.series.page, episode=ep,
                                   shot=None, provenance={"purpose": "mix", "kind": kind, "source": "upload", "engine": "upload", "licence": "owner", "filename": name[:160]})
        if kind == "music" and replace:
            ep.mix_tracks.filter(kind="music").delete()
        gain = {"music": float(aud.get("music_volume_db", -22)), "ambience": -26.0, "sfx": -12.0}[kind]
        return MixTrack.objects.create(episode=ep, kind=kind, label=Path(name).stem[:160] or kind, prompt="", gain_db=gain, duck=kind != "sfx", fade_in=1.0 if kind != "sfx" else 0.02,
                                       fade_out=2.0 if kind != "sfx" else 0.15, status="ready", asset=a, origin="own")
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def resolve(ep, specs, timeline: list[dict]) -> list[dict]:
    """ترک‌های آماده به‌صورتِ موقعیتِ مطلق روی خطِ زمانیِ قسمت.

    ردیف‌های برنامه (`MixTrack.PLANNED_TIME`) زمانشان را از استوری‌بورد دارند و این‌جا به زمانِ واقعیِ فیلم می‌روند؛ موسیقی و فضا در سکوت‌های عمدیِ طراحیِ صدا خاموش می‌شوند (`gaps`).

    Ready tracks as absolute positions on the episode timeline: [{file, kind, start, end, gain_db, duck, fade_in, fade_out, loop, gaps?}]."""
    from . import action_shots, studio_plans

    by_shot = {s.key: t for s, t in zip(specs, timeline)}
    total = timeline[-1]["end"] if timeline else 0.0
    scenes: dict[int, list[str]] = {}
    shots = services.all_shots(ep)
    gaps = studio_plans.silences(ep, shots, timeline) if timeline else []
    for shot in shots:
        scenes.setdefault(shot.scene_id, []).append(str(shot.pk))
    out = []
    for tr in ep.mix_tracks.select_related("asset", "shot").all():
        if tr.status != "ready" or tr.asset_id is None or not asset_storage.storage.exists(tr.asset.path):
            continue
        if tr.kind == "sfx" and tr.shot_id and tr.origin == "auto" and tr.shot.technique in action_shots.TECHNIQUES:
            continue                                                         # نمای اکشن صدای خودش را دارد که قاب‌به‌قاب با ضربه جور است
        path = str(asset_storage.storage.path_for(tr.asset.path))
        natural = tr.asset.duration_sec or 0.0
        if tr.kind == "music" or (tr.kind == "ambience" and not tr.shot_id):
            start, end, loop = tr.start_sec, tr.end_sec if tr.end_sec is not None else total, True
            if tr.origin in MixTrack.PLANNED_TIME and timeline:
                start = studio_plans.real_time(start, shots, timeline)
                end = studio_plans.real_time(tr.end_sec, shots, timeline) if tr.end_sec is not None else total
        elif tr.kind == "ambience" and tr.shot_id:
            keys = scenes.get(tr.shot.scene_id, [])
            tl = [by_shot[k] for k in keys if k in by_shot]
            if not tl:
                continue
            start, end, loop = tl[0]["start"], tl[-1]["end"], True
        else:
            base = by_shot.get(str(tr.shot_id))["start"] if tr.shot_id and str(tr.shot_id) in by_shot else 0.0
            start = base + tr.start_sec
            end = tr.end_sec if tr.end_sec is not None else min(total, start + natural) if natural else total
            loop = False
        start, end = max(0.0, start), min(total, end)
        if end - start < 0.05:
            continue
        out.append({"file": path, "kind": tr.kind, "start": round(start, 3), "end": round(end, 3), "gain_db": tr.gain_db, "duck": tr.duck, "fade_in": tr.fade_in,
                    "fade_out": tr.fade_out, "loop": loop, "id": tr.pk, "label": tr.label, **({"gaps": gaps} if gaps and tr.kind != "sfx" else {})})
    return out + action_shots.sounds(ep, specs, timeline, shots)


def mix_hash_parts(ep) -> list:
    """اجزای هشِ میکس (ترک‌ها، زمان‌ها، بلندی‌ها، دارایی‌ها) تا تغییرِ میکس شناخته شود."""
    return [[t.pk, t.kind, t.start_sec, t.end_sec, t.gain_db, t.duck, t.fade_in, t.fade_out, t.asset.sha256 if t.asset_id else ""]
            for t in ep.mix_tracks.select_related("asset").all()]
