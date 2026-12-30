"""«خرابیِ ویدیوی ساخته‌شده را خودش پیدا کن و خودش درست کن»: نگهبانِ همهٔ فریم‌ها در خطِ تولیدِ InstAI.

چه می‌کند: کلیپِ تازه را به کارِ `video.guard` می‌دهد (سمتِ کارگر: `gpu/vguard_engine.py`)، با `guard_core` بازه‌های خراب را می‌سازد و بسته به جای
خرابی سر/ته را می‌برد، وسط را از روی دو فریمِ سالم دوباره می‌سازد (همان ماشینِ «بازگرفت»)، کلِ نما را با seed ِ تازه از نو می‌سازد یا حرکتِ دوربین روی
کی‌فریم می‌گذارد؛ نسخهٔ تازه فقط اگر بهتر بود می‌ماند. جدا از آن، کلیپی که در `consistency.check_clip` از شخصیت دور شده یک بارِ دیگر ساخته می‌شود.
قول‌ها: نبودِ توان یا خطا ⇒ همان کلیپ؛ کارِ لغوشده لغو می‌ماند؛ حداکثر `guard_core.MAX_REBUILDS` ساختِ دوباره برای هر نما.
همتا: `NMarketing:backend/services/video/autofix.py` (قانون‌ها در `guard_core.py` که عیناً مشترک است): **هر دو را عوض کنید**. فراخوان: `hero.make_clip`.

The whole-frame guard and automatic repair of InstAI's generated clips. NMarketing twin: services/video/autofix.py (change both).
"""
from __future__ import annotations

import json
import logging
import os
import shutil
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

from instai.core.fa_digits import fa_numbers
from instai.gpu import compute, guard
from instai.jobs.context import JobCancelled, JobDeferred, JobTimeout
from instai.render import camera, ffmpeg

from . import consistency
from . import guard_core as core

log = logging.getLogger("instai.autofix")

KIND = "video.guard"
SCAN_TIMEOUT_S = 600
#: بیشترین ماندن در انتظارِ رایانهٔ آزاد برای یک سنجش
SCAN_WAIT_S = 240
SEED_STEP = 1009                                   # far from the +1, +2 the chained passes of one clip use
STOP = (JobCancelled, JobTimeout, JobDeferred)     # these are the job's own business, never swallowed here

_WHAT_EN = {core.MOTION: "the picture suddenly morphs", core.PERSON: "an unwanted person appears", core.OBJECT: "an animal that was not there appears"}
_DONE = {core.TRIM: ("آن تکه بریده شد", "that part was cut off"), core.REBUILD: ("همان تکه دوباره ساخته شد", "that part was made again"),
         core.REGENERATE: ("نما از نو ساخته شد", "the shot was made again"),
         core.FALLBACK: ("به‌جای آن، حرکتِ دوربین روی عکس گذاشته شد", "a camera move over the picture replaced it")}


@dataclass
class Shot:
    """آنچه تعمیر از یک نما لازم دارد: صفحه، کی‌فریم، دستور، seed، مدتِ لازم و `remake(seed, work)` برای ساختِ دوبارهٔ کلِ نما."""

    page: object
    keyframe: Path
    prompt: str
    negative: str
    negative_extra: str
    seed: int
    need_seconds: float
    remake: Callable[[int, Path], Path]
    sheet: Path | None = None
    camera: dict | None = None
    character: bool = False
    gpu_seconds: float = 0.0          # what making the clip took: no repair is started that the job's deadline cannot hold
    allow_people: bool = True
    own: Path | None = None           # the user's own product photo: a brand mark it carries itself is never painted over
    hold: bool = False                # a movement that is said to be HELD must stay to the end (``guard_core.hold_flags``)


def enabled() -> bool:
    """متغیرِ `INSTAI_VIDEO_AUTOFIX=0` تعمیرِ خودکار را خاموش می‌کند (پیش‌فرض روشن)."""
    return os.environ.get("INSTAI_VIDEO_AUTOFIX", "1").strip().lower() not in ("0", "off", "no", "false")


def available() -> bool:
    """آیا همین حالا رایانه‌ای (این یا کارگرِ روشن) می‌تواند کلیپ را وارسی کند؟"""
    return bool(compute.candidates(KIND, {}, needs=[guard.CAPABILITY], vram_mb=0))


def inspect(ctx, video: Path, *, allow_people: bool = True, hold: bool = False, own: Path | None = None) -> dict | None:
    """گزارشِ نگهبان برای یک کلیپ (`guard_core.analyze`)؛ None یعنی «نشد بسنجیم».

    اگر مدل روی لباس نشانِ یک برند کشیده باشد، رایانهٔ گرافیک همان کلیپ را بی نشان هم می‌دهد و **جای همان فایل می‌نشیند**؛ شمارش در `report["marks"]`.
    `own`: عکسِ کالای خودِ کاربر؛ اگر خودش آن نشان را دارد چیزی پاک نمی‌شود (`gpu/brandmark.py`).

    The guard's report on one clip. A brand mark the model invented on clothes is gone from the file afterwards (count in `report["marks"]`)."""
    name = "clip" + (Path(video).suffix.lower() or ".mp4")
    payload, inputs = {"video": name, "timeout": SCAN_TIMEOUT_S, "unbrand": True}, {name: Path(video)}
    if own and Path(own).is_file():
        payload["own"] = "own" + (Path(own).suffix.lower() or ".png")
        inputs[payload["own"]] = Path(own)
    try:
        res = compute.run_task(ctx, KIND, payload, inputs=inputs, needs=[guard.CAPABILITY], vram_mb=0,
                               timeout=SCAN_TIMEOUT_S + 120, wait_timeout=SCAN_WAIT_S)
        try:
            data = json.loads(res.file("observations.json").read_text(encoding="utf-8"))
            marks = data.get("marks") or {}
            cleaned = res.file("clean.mp4") if marks.get("cleaned") else None
            if cleaned is not None:
                fresh = Path(video).with_suffix(".clean.mp4")
                shutil.copyfile(cleaned, fresh)
                os.replace(fresh, video)
        finally:
            res.cleanup()
        report = core.analyze(data, allow_people=allow_people, acting=core.ACTING_KINDS, hold=hold)
        return {**report, "marks": int(marks.get("count") or 1) if cleaned is not None else 0}
    except STOP:
        raise
    except Exception as e:  # noqa: BLE001
        log.warning("clip not inspected (%s): %s", type(e).__name__, e)
        return None


def trim(video: Path, keep, out: Path) -> Path:
    """فقط فریم‌های keep=(اول، آخر) می‌ماند (فریم‌دقیق)."""
    fps = ffmpeg.probe(video)["fps"]
    ffmpeg.run(["-i", str(video), "-vf", f"trim=start_frame={int(keep[0])}:end_frame={int(keep[1]) + 1},setpts=N/({fps}*TB)", "-r", str(fps), "-an",
                "-c:v", "libx264", "-preset", "veryfast", "-crf", "16", "-pix_fmt", "yuv420p", str(out)])
    return out


def rebuild(ctx, video: Path, start: int, end: int, shot: Shot, seed: int, work: Path) -> Path:
    """فریم‌های start…end (هر دو شامل) را از روی دو فریمِ سالمِ دو طرف دوباره می‌سازد و سرِ جایش می‌دوزد (همان `retakes.make_piece`)."""
    from instai.render import retake as rk

    from . import retakes

    info = ffmpeg.probe(video)
    total = int(round(info["duration"] * info["fps"]))
    end = min(end, total - 2)
    if start < 1 or end < start:
        raise ValueError("the broken part has no good frame on both sides")
    spare = -(end - start + 2) % 4                       # مدل ۴k+1 فریم می‌سازد؛ بازه همان‌قدر پهن می‌شود تا هیچ فریمی تکرار یا جا انداخته نشود
    end = min(total - 2, end + spare)
    start = max(1, start - (-(end - start + 2) % 4))
    plan = rk.Plan(fps=float(info["fps"]), width=int(info["width"]), height=int(info["height"]), total_frames=total, start=start, end=end + 1,
                   before=start - 1, after=end + 1)
    piece, _g, _colour = retakes.make_piece(ctx, page=shot.page, src_path=video, plan=plan, prompt=shot.prompt, negative=shot.negative,
                                            negative_extra=shot.negative_extra, seed=seed, work=work)
    out = work / "rebuilt.mp4"
    rk.stitch(video, piece, plan, out, audio_mode="keep", ctx=ctx)
    return out


def camera_move(ctx, shot: Shot, like: Path, out: Path) -> Path:
    """حرکتِ دوربین روی کی‌فریمِ همین نما، به اندازه و fps ِ کلیپ (بی هوش مصنوعی، پس چیزی خراب نمی‌شود)."""
    info = ffmpeg.probe(like)
    fps = int(round(info["fps"] or 16))
    frames = max(2, int(round(max(core.MIN_SHOT, shot.need_seconds, info["duration"] or 0) * fps)))
    cam = shot.camera or {}
    move = cam.get("move") if cam.get("move") in camera.MOVES else "zoom_in"
    chain = camera.ken_burns(move, float(cam.get("intensity") or 0.3), frames, int(info["width"]), int(info["height"]), fps)
    ffmpeg.run(["-i", str(shot.keyframe), "-vf", chain, "-frames:v", str(frames), "-an", "-c:v", "libx264", "-preset", "veryfast", "-crf", "16",
                "-pix_fmt", "yuv420p", str(out)], ctx=ctx)
    return out


def _check(video: Path, shot: Shot) -> dict:
    """سنجشِ ثباتِ شخصیت (`consistency.check_clip`)."""
    return consistency.check_clip(video, shot.keyframe, shot.sheet)


def _drifted(qc: dict) -> bool:
    """آیا خودِ کلیپ از کی‌فریم دور شده؟ (رنگِ ناهم‌خوانِ کی‌فریم با برگه با ساختِ دوبارهٔ ویدیو درست نمی‌شود)."""
    return qc.get("drift") is not None and qc["drift"] < consistency.DRIFT_OK


def _affordable(ctx, shot: Shot) -> bool:
    """آیا تا مهلتِ کار وقتِ یک ساختِ دیگر هست؟"""
    deadline = getattr(ctx, "deadline", None)
    return deadline is None or deadline - time.time() > 1.5 * shot.gpu_seconds + 120


def retry_drift(ctx, clip: Path, qc: dict, shot: Shot, work: Path) -> tuple[Path, dict, dict | None]:
    """کلیپی که از شخصیت دور شده یک بارِ دیگر با seed ِ تازه ساخته می‌شود و نزدیک‌تر می‌ماند ⇒ (کلیپ، qc، سابقه | None)."""
    if not (shot.character and _drifted(qc) and _affordable(ctx, shot)):
        return clip, qc, None
    record = {"before": qc["drift"], "after": None, "kept": False}
    try:
        folder = work / "drift"
        folder.mkdir(parents=True, exist_ok=True)
        other = shot.remake(shot.seed + SEED_STEP, folder)
        other_qc = _check(other, shot)
        record["after"] = other_qc.get("drift")
        if other_qc.get("drift") is not None and other_qc["drift"] > qc["drift"]:
            record["kept"] = True
            return other, other_qc, record
    except STOP:
        raise
    except Exception as e:  # noqa: BLE001
        log.warning("second attempt for a drifting clip failed: %s", e)
        record["error"] = str(e)[:300]
    return clip, qc, record


def repair(ctx, source: Path, qc: dict, shot: Shot, work: Path) -> tuple[Path, dict, dict | None]:
    """حلقهٔ «بسنج ⇐ کاری بکن ⇐ دوباره بسنج» ⇒ (کلیپِ نهایی، qc ِ آن، سابقه | None)."""
    report = inspect(ctx, source, allow_people=shot.allow_people, hold=shot.hold, own=shot.own)
    if report is None:
        return source, qc, None
    record = {"version": core.VERSION, "found": report["windows"], "bad_share": report["bad_share"], "steps": [], "changed": False}
    best, tries, attempts = source, 0, 0
    while True:
        ctx.check()
        plan = core.plan_repair(report, need_seconds=shot.need_seconds, rebuilds=tries)
        if plan.action == core.ACCEPT:
            break
        action = plan.action
        step = {"action": action, "start": plan.start, "end": plan.end, "reason": plan.reason_fa, "kept": False}
        record["steps"].append(step)
        if action in (core.REBUILD, core.REGENERATE) and not _affordable(ctx, shot):
            step["error"] = "no time left before the job's deadline"
            break
        attempts += 1
        folder = work / f"try{attempts}"
        try:
            folder.mkdir(parents=True, exist_ok=True)
            if action == core.TRIM:
                candidate = trim(best, plan.keep, folder / "trimmed.mp4")
            elif action == core.REBUILD:
                tries += 1
                candidate = rebuild(ctx, best, plan.start, plan.end, shot, shot.seed + SEED_STEP * (tries + 1), folder)
            elif action == core.REGENERATE:
                tries += 1
                candidate = shot.remake(shot.seed + SEED_STEP * (tries + 1), folder)
            else:                                                           # FALLBACK: a still picture cannot break, it is not inspected again
                candidate = camera_move(ctx, shot, best, folder / "camera.mp4")
                qc = _check(candidate, shot)
                best, step["kept"], record["changed"] = candidate, True, True
                report = {**report, "windows": [], "bad_share": 0.0}
                break
        except STOP:
            raise
        except Exception as e:  # noqa: BLE001 - an error (GPU PC off, a failed graph) ends the repair; what is there now stays
            log.warning("autofix %s failed: %s", action, e)
            step["error"] = str(e)[:300]
            break
        after = inspect(ctx, candidate, allow_people=shot.allow_people, hold=shot.hold, own=shot.own)
        if after is None:
            step["error"] = "the new version could not be inspected"
            break
        step["score"] = [round(core.score(report), 3), round(core.score(after), 3)]
        if core.better(after, report):
            new_qc = _check(candidate, shot)
            if shot.character and _drifted(new_qc) and not _drifted(qc):
                step["error"] = "the new version drifts from the character"
            else:
                best, report, qc, step["kept"], record["changed"] = candidate, after, new_qc, True, True
        if action == core.TRIM:
            break
    record["left"] = [w for w in report["windows"] if w.get("acting")]
    record["rebuilds"], record["marks"] = tries, report.get("marks") or 0
    return best, qc, record


def lines(record: dict) -> tuple[str, str]:
    """یک جملهٔ کوتاهِ فارسی و همتای انگلیسی: چه پیدا شد و چه شد. خالی ⇒ چیزی برای گفتن نیست."""
    acting = [w for w in record.get("found") or [] if w.get("acting")]
    if acting:
        first = max(acting, key=lambda w: w["severity"])
        done = [s for s in record.get("steps") or [] if s.get("kept")]
        fa, en = _DONE[done[-1]["action"]] if done else ("تعمیرِ خودکار بهترش نکرد؛ خودتان ببینید", "the automatic repair did not improve it; please look")
        if done and record.get("left"):
            fa, en = fa + "؛ هنوز کمی ایراد دارد، نگاهی بینداز", en + "; a small fault is left, have a look"
        return (f"{first['why_fa']}؛ {fa}.",
                f"From second {first['t0']:.1f} to {first['t1']:.1f} {_WHAT_EN.get(first['kind'], 'something is wrong')}; {en}.")
    drift = record.get("drift")
    if drift and drift.get("kept") and drift["after"] >= consistency.DRIFT_OK:
        return "چهره و ظاهرِ کلیپ از شخصیت دور شده بود؛ دوباره ساخته شد.", "The clip had drifted from the character; it was made again."
    if drift:
        return ("کلیپ از شخصیت کمی دور است و ساختِ دوباره کاملاً درستش نکرد؛ نگاهی بینداز.",
                "The clip is still somewhat off the character after a second attempt; have a look.")
    if record.get("marks"):
        return "نشانِ یک برند که مدل از خودش روی لباس کشیده بود پاک شد.", "A brand mark the model had invented on the clothes was painted over."
    return "", ""


def unresolved(record: dict) -> bool:
    """آیا هنوز چیزی مانده که مالک باید ببیند؟"""
    if record.get("left"):
        return True
    drift = record.get("drift")
    return bool(drift and not record.get("changed") and not (drift.get("kept") and drift["after"] >= consistency.DRIFT_OK))


def run(ctx, clip: Path, qc: dict, shot: Shot, work: Path) -> tuple[Path, dict]:
    """کلِ کار برای یک کلیپِ تازه ⇒ (کلیپِ نهایی، qc)؛ سابقه در `qc["autofix"]` و جمله‌اش در لاگِ کار. هر خطا ⇒ همان ورودی.

    Whole job for one new clip: returns (final clip, its qc). Any error returns what came in; a cancelled job stays cancelled."""
    if not enabled():
        return clip, qc
    try:
        work = Path(work)
        record: dict = {}
        best, best_qc, drift = retry_drift(ctx, clip, qc, shot, work)
        if available():
            best, best_qc, guarded = repair(ctx, best, best_qc, shot, work)
            record.update(guarded or {})
        if drift:
            record["drift"] = drift
        if not record:
            return best, best_qc
        fa, en = lines(record)
        record["line_fa"], record["line_en"] = fa_numbers(fa), en
        if fa:
            ctx.log_bi(record["line_fa"], en, "warning" if unresolved(record) else "info")
        return best, {**best_qc, "autofix": record, "notes": [*(best_qc.get("notes") or []), *([en] if en else [])]}
    except STOP:
        raise
    except Exception:  # noqa: BLE001 - the guard never breaks making a video
        log.exception("autofix failed for %s", clip)
        return clip, qc


def qc_check(rows: list[tuple[str, str, dict]]) -> dict | None:
    """ردیفِ کنترلِ کیفیتِ قسمت از سابقهٔ کلیپ‌ها؛ rows = [(«شاتِ ۱٫۲»، "shot 1.2"، record)]؛ None اگر حرفی برای گفتن نیست."""
    said = [(fa, en, r) for fa, en, r in rows if r.get("line_fa")]
    if not said:
        return None
    return {"name": "autofix", "level": "warn" if any(unresolved(r) for _f, _e, r in said) else "ok",
            "value": [{"shot": en, "changed": bool(r.get("changed") or (r.get("drift") or {}).get("kept"))} for _f, en, r in said],
            "message": "تعمیرِ خودکارِ ویدیو: " + " ".join(f"{fa}: {r['line_fa']}" for fa, _e, r in said),
            "message_en": "Automatic video repair: " + " ".join(f"{en}: {r['line_en']}" for _f, en, r in said)}
