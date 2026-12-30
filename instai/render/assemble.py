"""مونتاژِ ffmpeg: کلیپ‌های نما (حرکتِ دوربینِ ۲٫۵بعدی روی تصویر یا ویدئوی ساخته‌شده) ⇐ یک قسمتِ ۹:۱۶ با روایت، موسیقیِ اختیاری با duck، یکسان‌سازیِ بلندی و زیرنویسِ فارسیِ سوخته. دو مرحله: کلیپ‌های هر نما کش می‌شوند و فقط نمای ویرایش‌شده دوباره ساخته می‌شود؛ سپس گرافِ فیلترِ نهایی. فراخوان: production/pipeline.step_assemble.

FFmpeg assembly: shot clips (2.5D camera motion over stills, or generated video) -> one 9:16 episode with narration,
optional music with ducking, loudness normalisation and burned-in Persian subtitles.

Two stages so that editing one shot re-renders only that shot: (1) `render_shot_clip` makes a silent clip per shot (cacheable),
(2) `assemble` joins clips with crossfades/cuts, places each narration at its shot's start, mixes, normalises and burns subtitles.
Timeline maths is pure Python (`plan_timeline`) and unit-tested without ffmpeg.
"""
from __future__ import annotations

import logging
import math
import shutil
import subprocess
from dataclasses import dataclass, field, replace
from pathlib import Path

from instai.production import shape
from . import camera, captions, colour, enhance, ffmpeg, subtitles

log = logging.getLogger("instai.render")

FONT_DIR = Path(__file__).parent / "fonts"
LEAD_IN = 0.15       # seconds of silence before narration starts in a shot
TAIL = 0.35          # seconds after narration ends before the next shot
XFADE = 0.4
#: the side-chain that lowers the bed (music, ambience) under the narration; `render/audioqc.py` renders the stems through the same setting
DUCK_FILTER = "sidechaincompress=threshold=0.03:ratio=8:attack=20:release=400"


@dataclass
class ShotSpec:
    """مشخصاتِ یک نما برای مونتاژ (کلید، مدت، تصویر یا ویدئو، روایت، حرکتِ دوربین، گذار ...)."""

    key: str                              # stable id (shot pk) - names the cached clip
    duration: float                       # planned seconds (narration may extend it)
    image: str | None = None
    video: str | None = None
    layers: tuple[str, str] | None = None  # (background, foreground RGBA) for parallax
    camera: dict = field(default_factory=dict)
    technique: str = "still_kenburns"
    transition: str = "cut"               # transition INTO the next shot: cut | crossfade
    audio: str | None = None
    audio_duration: float = 0.0
    subtitle: str = ""
    puppet: dict | None = None            # puppet-2D scene (rig, background layers, camera); see production/puppet.py
    smooth: bool = True                   # finishing pass may add in-between frames to a generated clip; False = a style with few frames on purpose
    pause: float = 0.0                    # extra seconds of quiet after the narration (an approved narration plan; negative = a tighter cut)
    grade: str = ""                       # ffmpeg colour chain of this shot (an approved grade plan)
    written: bool = False                 # the picture itself shows these words (a motion-graphics scene): not burned in a second time, still in the .srt file
    words: list | None = None             # [{w, s, e}] real word times in seconds from the start of `audio` (a recogniser / the voice engine gave them); None = estimated


@dataclass
class RenderOptions:
    """گزینه‌های رندر (اندازه، fps، crf، زیرنویس، بلندی ...)."""

    width: int = 1080
    height: int = 1920
    fps: int = 30
    crf: int = 20
    preset: str = "medium"
    mode: str = "final"
    subtitle_style: dict = field(default_factory=dict)
    target_lufs: float = -16.0
    music: str | None = None
    music_db: float = -22.0
    subtitles: bool = True
    # captions (render/captions.py): {preset, mode, zone}. The default is the plain InstAI subtitle burned in, exactly as before.
    captions: dict = field(default_factory=lambda: dict(captions.DEFAULT_CONFIG))
    caption_look: dict | None = None      # the series look's kit ({palette, typography}); None = the neutral default palette
    language: str = "fa"                  # page language: "en" = left-to-right captions
    platform: str = "instagram"           # where the page publishes: picks the safe zone of a vertical frame
    tracks: list = field(default_factory=list)    # mix tracks resolved to timeline positions (production/mixing.py): music, ambience, sfx

    @classmethod
    def for_mode(cls, mode: str, final_height: int = 1920, preview_height: int = 640, fps: int = 30, aspect: str = "9:16", **kw) -> "RenderOptions":
        """گزینه‌های آماده برای حالتِ «preview» (کوچک و سریع) یا «final» (اندازهٔ کامل)."""
        if mode == "preview":
            w, h = shape.render_size(aspect, preview_height)
            return cls(width=w, height=h, fps=min(fps, 15), crf=30, preset="ultrafast", mode="preview", **kw)
        w, h = shape.render_size(aspect, final_height)
        return cls(width=w, height=h, fps=fps, crf=20, preset="medium", mode="final", **kw)


def shot_duration(s: ShotSpec) -> float:
    """روایت طولِ شات را تعیین می‌کند.

    Narration drives the length: never cut speech off."""
    if s.audio and s.audio_duration:
        return round(max(s.duration, LEAD_IN + s.audio_duration + max(0.05, TAIL + s.pause)), 3)
    return round(s.duration, 3)


def plan_timeline(shots: list[ShotSpec]) -> list[dict]:
    """`[{key, start, duration, end, overlap_next, audio_start}]` روی یک خطِ زمانیِ مطلق (crossfade‌ها هم‌پوشانی دارند).

    [{key, start, duration, end, overlap_next, audio_start}] on one absolute timeline (crossfades overlap clips)."""
    out, t = [], 0.0
    for i, s in enumerate(shots):
        d = shot_duration(s)
        ov = min(XFADE, d / 3, shot_duration(shots[i + 1]) / 3) if (s.transition == "crossfade" and i + 1 < len(shots)) else 0.0
        out.append({"key": s.key, "start": round(t, 3), "duration": d, "end": round(t + d, 3), "overlap_next": round(ov, 3),
                    "audio_start": round(t + LEAD_IN, 3)})
        t = t + d - ov
    return out


def total_duration(timeline: list[dict]) -> float:
    """مدتِ کلِ خطِ زمانی (پایانِ آخرین نما)."""
    return timeline[-1]["end"] if timeline else 0.0


# ------------------------------------------------------------------ stage 1: shot clips

def finishing(spec: ShotSpec, opts: RenderOptions) -> str:
    """زنجیرهٔ واضح‌سازیِ کلیپِ ویدیوییِ این نما (`render/enhance.py`)، یا "" در پیش‌نمایش و برای کلیپِ هم‌اندازهٔ خروجی.

    The finishing chain of this shot's video clip; empty in preview mode and for clips that are already big enough."""
    if opts.mode != "final" or not spec.video:
        return ""
    try:
        return enhance.chain(ffmpeg.probe(spec.video), opts.width, opts.height, opts.fps, smooth=spec.smooth)
    except (ffmpeg.FFmpegError, OSError, ValueError, KeyError):
        return ""


#: کلیپِ کوتاه‌تر از نما تا این اندازه آرام‌تر پخش می‌شود؛ چشم آن را حرکتِ آرام می‌بیند، ولی قابِ یخ‌زدهٔ آخرِ نما را فوری می‌فهمد
MAX_SLOW = 1.25
#: لبِ گوینده، نوشتهٔ موشن‌گرافیک و ضربهٔ اکشن زمانِ خودشان را دارند و کند نمی‌شوند
OWN_TIME = ("talking_video", "motion_graphics", "action")


def slow_down(spec: ShotSpec, duration: float) -> str:
    """فیلترِ آرام کردنِ کلیپی که از نما کوتاه‌تر است ("setpts=…," یا ""). ورودی: مشخصاتِ نما، مدتِ نما به ثانیه."""
    if spec.technique in OWN_TIME:
        return ""
    try:
        have = float(ffmpeg.probe(spec.video).get("duration") or 0)
    except (ffmpeg.FFmpegError, OSError, ValueError):
        return ""
    return f"setpts={min(MAX_SLOW, duration / have):.4f}*PTS," if 0.2 < have < duration - 0.1 else ""


def render_shot_clip(spec: ShotSpec, opts: RenderOptions, out_path: Path, *, duration: float | None = None, ctx=None) -> Path:
    """یک کلیپِ بی‌صدا؛ تصویرِ ثابت حرکتِ دوربین می‌گیرد (Ken Burns یا پارالاکس وقتی لایه هست).

    One silent clip. Stills get camera motion (Ken Burns, or parallax when layers exist); videos are fitted and padded."""
    d = duration or shot_duration(spec)
    frames = max(2, int(round(d * opts.fps)))
    w, h, fps = opts.width, opts.height, opts.fps
    enc = ["-c:v", "libx264", "-preset", "veryfast" if opts.mode == "final" else "ultrafast", "-crf", "17" if opts.mode == "final" else "30",
           "-pix_fmt", "yuv420p", *colour.HOUSE_TAGS, "-r", str(fps), "-an", "-movflags", "+faststart"]
    out_path.parent.mkdir(parents=True, exist_ok=True)
    mv = spec.camera.get("move", "zoom_in")
    inten = float(spec.camera.get("intensity", 0.5))
    if spec.puppet:
        from django.conf import settings

        from .puppet.renderer import PuppetRenderer

        scene = {**spec.puppet, "width": w, "height": h, "fps": fps, "duration": d}
        PuppetRenderer(scene, Path(settings.MEDIA_ROOT)).render(out_path, ctx=ctx, crf=17 if opts.mode == "final" else 30,
                                                               preset="veryfast" if opts.mode == "final" else "ultrafast")
        return out_path
    if spec.video and Path(spec.video).is_file():
        slow = slow_down(spec, d)
        fit = f"{slow}scale={w}:{h}:force_original_aspect_ratio=increase,crop={w}:{h}"
        end = f"fps={fps},setsar=1,tpad=stop_mode=clone:stop_duration={d:.3f},trim=duration={d:.3f},setpts=PTS-STARTPTS,{colour.HOUSE}"
        fine = finishing(spec, opts)
        if fine:
            try:
                ffmpeg.run(["-i", spec.video, "-vf", f"{slow}{fine},{end}", *enc, str(out_path)], ctx=ctx, timeout=max(600.0, 60.0 * d))
                return out_path
            except (ffmpeg.FFmpegError, subprocess.TimeoutExpired):      # نرسید یا فیلتر نبود ⇒ همان کلیپِ ساده؛ واضح‌سازی هرگز فیلم را نمی‌خواباند
                log.warning("finishing pass failed for shot %s; plain clip used", spec.key, exc_info=True)
        ffmpeg.run(["-i", spec.video, "-vf", f"{fit},{end}", *enc, str(out_path)], ctx=ctx)
    elif spec.layers and all(Path(p).is_file() for p in spec.layers):
        ffmpeg.run(["-i", spec.layers[0], "-i", spec.layers[1], "-filter_complex", camera.parallax(mv, inten, frames, w, h, fps),
                    "-map", "[out]", "-frames:v", str(frames), *enc, str(out_path)], ctx=ctx)
    elif spec.image and Path(spec.image).is_file():
        ffmpeg.run(["-i", spec.image, "-vf", camera.ken_burns(mv, inten, frames, w, h, fps), "-frames:v", str(frames), *enc, str(out_path)], ctx=ctx)
    else:
        raise ffmpeg.FFmpegError(f"shot {spec.key} has no image/video to render")
    return out_path


# ------------------------------------------------------------------ stage 2: join, mix, subtitle

def build_cues(shots: list[ShotSpec], timeline: list[dict]) -> list[subtitles.Cue]:
    """نشانه‌های زیرنویس (Cue) را از روایتِ نماها و خطِ زمانی می‌سازد."""
    cues: list[subtitles.Cue] = []
    for s, t in zip(shots, timeline):
        if not s.subtitle.strip():
            continue
        dur = s.audio_duration if (s.audio and s.audio_duration) else max(0.5, t["duration"] * 0.85)
        cues += subtitles.make_cues(s.subtitle, t["audio_start"], dur)
    return cues


def caption_segments(shots: list[ShotSpec], timeline: list[dict]) -> list[dict]:
    """یک قطعه برای هر شاتِ گفتاری برای موتورِ زیرنویس.

    One segment per spoken shot for the caption engine: the KNOWN text, where its narration is audible and for how long, and the real word times when a shot has them.
    Without real word times the estimate is spread over the AUDIBLE part of the narration file (a voice engine's file starts and ends with a breath of silence), found by
    `captions.speech_span`; a file that cannot be read keeps the whole duration."""
    segs: list[dict] = []
    for s, t in zip(shots, timeline):
        if not s.subtitle.strip():
            continue
        start, trimmed = t["audio_start"], False
        if s.audio and s.audio_duration:
            dur = s.audio_duration
            span = None if s.words else captions.speech_span(s.audio)
            if span and span[1] - span[0] >= 0.3:
                start, dur, trimmed = t["audio_start"] + span[0], span[1] - span[0], True
        else:
            dur = max(0.5, t["duration"] * 0.85)
        segs.append({"text": s.subtitle, "start": start, "duration": dur, "heard": s.words, "trimmed": trimmed})
    return segs


#: روی سرورِ کوچک هیچ‌وقت بیشتر از این تعداد کلیپ با هم باز نمی‌شود (هر کلیپِ بازِ ۱۰۸۰×۱۹۲۰ حدودِ ۷۰ مگابایت است)
JOIN_AT_ONCE = 4
#: همان ffmpeg با حافظهٔ کمتر: خواندن و فیلترِ یک‌رشته‌ای؛ (پیش از همه، پیش از هر ورودیِ ویدیو). کدگذار: `_lean_encoder`
_LEAN = (["-filter_threads", "1", "-filter_complex_threads", "1"], ["-threads", "1"])


def _lean_encoder(opts: RenderOptions) -> list[str]:
    """گزینه‌های کدگذارِ مونتاژِ آخر روی سرورِ کوچک (بعد از گزینه‌های معمول می‌آید و جای آن‌ها را می‌گیرد).

    اندازه‌گیری (۱۴۰۵/۱۰/۰۸، فیلمِ ۱۰۸۰×۱۹۲۰): «medium، crf 20، دو رشته» ۲۸۷ مگابایت و VMAF ۸۹٫۲؛ «faster، crf 17، یک رشته، نگاهِ ۸ فریمی» ۱۸۶ مگابایت و VMAF ۸۹٫۲ با
    حجمِ ۲۳ در صد بیشتر. روی سرورِ سایت همان مونتاژِ قبلی حافظهٔ آزاد را به ۱۳۶ مگابایت رسانده بود. یک رشته یعنی هستهٔ دیگر برای سایت می‌ماند."""
    if opts.mode != "final":
        return ["-threads", "1"]
    return ["-preset", "faster", "-crf", str(max(1, opts.crf - 3)), "-threads", "1", "-x264-params", "rc-lookahead=8:sync-lookahead=0"]


def small_machine() -> bool:
    """آیا مونتاژ روی سرورِ کوچکِ سایت است (`INSTAI_LIGHT_MODE=1`)؟ رایانهٔ خودِ مالک حافظه دارد و همان راهِ یک‌باره را می‌رود."""
    from django.conf import settings

    return bool(settings.configured and getattr(settings, "LIGHT_MODE", False))


def _video_chain(pieces: list[dict], opts: RenderOptions) -> tuple[list[str], str]:
    """زنجیرهٔ تصویر: برش (concat) یا محو (xfade) بینِ تکه‌ها. ورودی: برای هر ورودیِ ویدیو {duration، overlap_next، grade}؛ خروجی: (تکه‌های گراف، برچسبِ خروجی)."""
    parts: list[str] = []
    # video: chain clips with cut (concat) or crossfade (xfade). Every stream gets the same fps/timebase first: ffmpeg 7.1's
    # xfade refuses inputs whose timebases differ (a concat output has 1/1000000, an mp4 clip 1/15360).
    norm = f"settb=AVTB,setpts=PTS-STARTPTS,fps={opts.fps},setsar=1,format=yuv420p,{colour.IS_HOUSE}"
    for i, p in enumerate(pieces):
        parts.append(f"[{i}:v]{norm}{f',{grade},{colour.HOUSE}' if (grade := p.get('grade')) else ''}[c{i}]")
    acc, acc_len = "[c0]", pieces[0]["duration"]
    for i in range(1, len(pieces)):
        ov = pieces[i - 1]["overlap_next"]
        nxt = f"[v{i}]"
        if ov > 0:
            parts.append(f"{acc}[c{i}]xfade=transition=fade:duration={ov:.3f}:offset={acc_len - ov:.3f},{norm}{nxt}")
        else:
            parts.append(f"{acc}[c{i}]concat=n=2:v=1:a=0,{norm}{nxt}")
        acc_len += pieces[i]["duration"] - ov
        acc = nxt
    return parts, acc


def join_in_groups(clips: list[Path], pieces: list[dict], opts: RenderOptions, workdir: Path, *, ctx=None) -> tuple[list[Path], list[dict]]:
    """کلیپ‌ها را چهارتا‌چهارتا به هم می‌چسباند تا مونتاژِ آخر چند ورودیِ کم داشته باشد.

    چرا (۱۴۰۵/۱۰/۰۸): مونتاژِ ۸ نمای ۱۰۸۰×۱۹۲۰ روی سرورِ سایت ۶۴۰ مگابایت گرفت و سیستم آن را بست («ffmpeg failed» بی هیچ توضیحی). این راه همان فیلم را با یک‌سومِ حافظه
    می‌سازد و برای فیلمِ بلندتر هم بیشتر نمی‌شود. تکه‌ها با کیفیتِ بالا (crf 12) نوشته و بعد از مونتاژ با پوشهٔ کار پاک می‌شوند.
    ورودی: کلیپ‌ها و {duration، overlap_next، grade} ِ هر کدام؛ خروجی: همان دو فهرست، کوتاه‌تر (هر تکه مدتِ خودش و گذارِ بعد از خودش را دارد)."""
    first, reading = _LEAN
    level = 0
    while len(clips) > JOIN_AT_ONCE:
        new_clips, new_pieces = [], []
        for n in range(0, len(clips), JOIN_AT_ONCE):
            some, group = clips[n:n + JOIN_AT_ONCE], pieces[n:n + JOIN_AT_ONCE]
            if len(some) == 1:
                new_clips.append(some[0])
                new_pieces.append(group[0])
                continue
            parts, last = _video_chain(group, opts)
            script, out = workdir / f"join{level}-{n}.txt", workdir / f"join{level}-{n}.mp4"
            script.write_text(";\n".join([*parts, f"{last}null[vout]"]), encoding="utf-8")
            seconds = sum(p["duration"] for p in group) - sum(p["overlap_next"] for p in group[:-1])
            args = list(first)
            for c in some:
                args += [*reading, "-i", str(c)]
            ffmpeg.run([*args, *ffmpeg.filter_complex_args(script), "-map", "[vout]", "-c:v", "libx264", "-preset", "ultrafast", "-crf", "12", "-threads", "1", "-pix_fmt", "yuv420p", *colour.HOUSE_TAGS,
                        "-r", str(opts.fps), "-t", f"{seconds:.3f}", str(out)], ctx=ctx, cwd=workdir)
            new_clips.append(out)
            new_pieces.append({"duration": seconds, "overlap_next": group[-1]["overlap_next"], "grade": ""})
        clips, pieces, level = new_clips, new_pieces, level + 1
    return clips, pieces


def build_filter(shots: list[ShotSpec], timeline: list[dict], opts: RenderOptions, n_clips: int, audio_first_input: int,
                 has_subs: bool, pieces: list[dict] | None = None) -> str:
    """گرافِ `filter_complex` ffmpeg را برای ترکیبِ نماها، گذارها، زیرنویس و صدا می‌سازد. `pieces`: ورودی‌های ویدیو وقتی نماها پیش‌تر به هم چسبیده‌اند."""
    parts, acc = _video_chain(pieces or [{**t, "grade": s.grade} for s, t in zip(shots, timeline)], opts)
    parts.append(f"{acc}{'ass=sub.ass:fontsdir=fonts,' if has_subs else ''}{colour.FINISH}[vout]")
    # audio: each narration delayed to its shot start, mixed, optional ducked music, loudness normalised
    total = total_duration(timeline)
    labels = []
    k = audio_first_input
    for s, t in zip(shots, timeline):
        if s.audio:
            ms = int(round(t["audio_start"] * 1000))
            parts.append(f"[{k}:a]aresample=48000,aformat=channel_layouts=stereo,adelay={ms}|{ms}[n{k}]")
            labels.append(f"[n{k}]")
            k += 1
    if labels:
        mix = "".join(labels) + f"amix=inputs={len(labels)}:duration=longest:normalize=0,apad=whole_dur={total:.3f}[nar]"
        parts.append(mix)
        voice = "[nar]"
    else:
        parts.append(f"anullsrc=r=48000:cl=stereo,atrim=0:{total:.3f}[nar]")
        voice = "[nar]"
    if opts.music:
        parts.append(f"[{k}:a]aresample=48000,aformat=channel_layouts=stereo,aloop=loop=-1:size=2000000000,atrim=0:{total:.3f},"
                     f"volume={opts.music_db}dB[mus]")
        parts.append(f"{voice}asplit=2[v1a][v2a]")
        parts.append(f"[mus][v2a]{DUCK_FILTER}[duck]")
        parts.append("[v1a][duck]amix=inputs=2:duration=first:normalize=0[mixed]")
        voice = "[mixed]"
    if opts.tracks:
        kt = k + (1 if opts.music else 0)
        tparts, duck, plain = track_filters(opts.tracks, kt, total)
        parts += tparts
        voice = mix_with_tracks(parts, voice, duck, plain)
    parts.append(f"{voice}atrim=0:{total:.3f},loudnorm=I={opts.target_lufs}:TP=-1.5:LRA=11,aresample=48000,asetpts=PTS-STARTPTS[aout]")
    return ";\n".join(parts)


def track_filters(tracks: list[dict], first_input: int, total: float) -> tuple[list[str], list[str], list[str]]:
    """زنجیره‌های فیلتر برای ترک‌های میکس.

    Filter chains for the mix tracks. Returns (chains, labels of tracks that duck under dialogue, labels of the others).
    Each track: trimmed/looped to its span, faded, set to its gain, delayed to its start."""
    chains, duck, plain = [], [], []
    for i, t in enumerate(tracks):
        span = max(0.05, float(t["end"]) - float(t["start"]))
        ms = int(round(float(t["start"]) * 1000))
        fi, fo = min(float(t.get("fade_in", 0.0)), span / 2), min(float(t.get("fade_out", 0.0)), span / 2)
        c = f"[{first_input + i}:a]aresample=48000,aformat=channel_layouts=stereo"
        if t.get("loop"):
            c += ",aloop=loop=-1:size=2000000000"
        c += f",atrim=0:{span:.3f},asetpts=PTS-STARTPTS"
        if fi > 0:
            c += f",afade=t=in:st=0:d={fi:.3f}"
        if fo > 0:
            c += f",afade=t=out:st={max(0.0, span - fo):.3f}:d={fo:.3f}"
        c += f",volume={float(t.get('gain_db', -18.0)):.1f}dB,adelay={ms}|{ms}"
        if t.get("gaps"):                                         # deliberate silences: the bed goes down and comes back in a quarter of a second
            c += ",volume='" + "*".join(f"(1-clip(min(t-{a:.2f},{b:.2f}-t)/0.25,0,1))" for a, b in t["gaps"]) + "':eval=frame"
        c += f"[tr{i}]"
        chains.append(c)
        (duck if t.get("duck") else plain).append(f"[tr{i}]")
    return chains, duck, plain


def mix_with_tracks(parts: list[str], voice: str, duck: list[str], plain: list[str]) -> str:
    """گرافی را که دیالوگ و ترک‌ها را جمع می‌کند اضافه می‌کند.

    Append the graph that sums dialogue + tracks; the `duck` group is lowered by a side-chain compressor keyed on the dialogue."""
    label = voice
    if duck:
        bed = duck[0]
        if len(duck) > 1:
            parts.append("".join(duck) + f"amix=inputs={len(duck)}:duration=longest:normalize=0[bed]")
            bed = "[bed]"
        parts.append(f"{voice}asplit=2[vkey][vmix]")
        parts.append(f"{bed}[vkey]{DUCK_FILTER}[ducked]")
        ins = ["[vmix]", "[ducked]"] + plain
    else:
        ins = [voice] + plain
    if len(ins) == 1:
        return ins[0]
    parts.append("".join(ins) + f"amix=inputs={len(ins)}:duration=first:normalize=0[mixed2]")
    label = "[mixed2]"
    return label


def assemble(shots: list[ShotSpec], clips: list[Path], opts: RenderOptions, out_path: Path, workdir: Path, *, ctx=None,
             on_progress=None) -> dict:
    """کلیپ‌های از قبل رندرشده را به هم می‌چسباند.

    Join already-rendered clips. Returns {path, timeline, duration, cues}. Output is probed by the caller."""
    if not shots or len(shots) != len(clips):
        raise ffmpeg.FFmpegError("assemble needs one clip per shot")
    timeline = plan_timeline(shots)
    workdir.mkdir(parents=True, exist_ok=True)
    cap: dict = {"ass": None, "srt": None, "cues": 0, "clips": [], "info": {}}
    legacy_cues: list[subtitles.Cue] = []
    if opts.subtitles:
        cfg = captions.normalize_config(opts.captions)
        position = str((opts.subtitle_style or {}).get("position") or "bottom")
        place = {"look": opts.caption_look, "language": opts.language, "platform": opts.platform, "position": position if position in ("top", "middle", "bottom") else "bottom"}
        burned = [replace(s, subtitle="") if s.written else s for s in shots]      # نمایی که خودش جمله را نوشته، زیرنویسِ دوم نمی‌گیرد
        cap = captions.plan(caption_segments(burned, timeline), cfg, opts.width, opts.height, **place)
        if any(s.written for s in shots):                                          # پروندهٔ زیرنویس کامل می‌ماند (دسترس‌پذیری، یوتیوب)
            cap["srt"] = captions.plan(caption_segments(shots, timeline), cfg, opts.width, opts.height, **place)["srt"]
        if cfg["mode"] == "burned" and captions.PRESETS[cfg["preset"]].get("legacy"):
            legacy_cues = build_cues(burned, timeline)            # the plain look InstAI always had: its own cue splitting and ASS
    has_subs = bool(cap["ass"]) or bool(legacy_cues)
    if cap["ass"]:
        (workdir / "sub.ass").write_text(cap["ass"], encoding="utf-8")
    elif legacy_cues:
        subtitles.write_ass(workdir / "sub.ass", legacy_cues, opts.width, opts.height, opts.subtitle_style, cap["info"].get("zone") or "")
    if has_subs:
        fonts = workdir / "fonts"
        fonts.mkdir(exist_ok=True)
        for f in FONT_DIR.glob("*.ttf"):
            shutil.copyfile(f, fonts / f.name)
    srt_path = None
    if cap["srt"]:                                                # the soft copy travels next to the video (publishing package, YouTube / Aparat upload)
        srt_path = workdir / "episode.srt"
        srt_path.write_text(cap["srt"], encoding="utf-8-sig")
    lean, pieces = small_machine(), [{**t, "grade": s.grade} for s, t in zip(shots, timeline)]
    if lean:
        clips, pieces = join_in_groups(clips, pieces, opts, workdir, ctx=ctx)
    graph = build_filter(shots, timeline, opts, len(clips), len(clips), has_subs, pieces)
    script = workdir / "filter.txt"
    script.write_text(graph, encoding="utf-8")
    args: list[str] = list(_LEAN[0]) if lean else []
    for c in clips:
        args += [*(_LEAN[1] if lean else []), "-i", str(c)]
    for s in shots:
        if s.audio:
            args += ["-i", s.audio]
    if opts.music:
        args += ["-i", opts.music]
    for t in opts.tracks:
        args += ["-i", t["file"]]
    total = total_duration(timeline)
    args += [*ffmpeg.filter_complex_args(script), "-map", "[vout]", "-map", "[aout]", "-c:v", "libx264", "-preset", opts.preset,
             "-crf", str(opts.crf), *(_lean_encoder(opts) if lean else []), "-pix_fmt", "yuv420p", *colour.TAGS, "-r", str(opts.fps), "-c:a", "aac", "-b:a", "160k", "-ar", "48000",
             "-movflags", "+faststart", "-t", f"{total:.3f}", str(out_path)]
    out_path.parent.mkdir(parents=True, exist_ok=True)
    ffmpeg.run(args, ctx=ctx, cwd=workdir, expected_sec=total, on_progress=on_progress)
    return {"path": str(out_path), "timeline": timeline, "duration": total, "cues": cap["cues"] if cap["ass"] else len(legacy_cues),
            "captions": cap["info"], "srt": str(srt_path) if srt_path else None}


def extract_cover(video: Path, out_png: Path, at: float = 1.0) -> Path:
    """یک فریم از ویدئو را در `out_png` می‌نویسد (برای کاورِ قسمت)."""
    ffmpeg.run(["-ss", f"{at:.2f}", "-i", str(video), "-frames:v", "1", "-q:v", "2", str(out_png)])
    return out_png


def estimate_render_seconds(total_sec: float, opts: RenderOptions) -> float:
    """تخمینِ تقریبیِ CPU (در رابط «تخمین» برچسب می‌خورد).

    Rough CPU estimate (labelled as such in the UI); replaced by measured job times once renders have run."""
    px = opts.width * opts.height * opts.fps
    return round(total_sec * math.sqrt(px / (540 * 960 * 15)) * 1.2, 1)
