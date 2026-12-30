"""«تغییرِ صدا»: یک ضبط (یا صدای یک فیلم) به متن تبدیل می‌شود، کاربر اگر واژه‌ای غلط بود درستش می‌کند و همان حرف با صدای دیگری، سرِ همان زمان‌ها، گفته می‌شود.

سه گام: `keep_upload` (ضبطِ کاربر ⇐ دارایی)، `hear` (متن با زمانِ هر جمله، در `provenance["said"]`ِ همان دارایی)، `change` (هر جمله با `speak.speak_line`، یعنی همان تلفظ و همان
گوشِ گویندگی؛ بعد `revoice_core.assemble`). هم‌تراز با `NMarketing:backend/services/audio/revoice.py`؛ `revoice_core.py` و `heard_words.py` در هر دو برنامه یک پرونده‌اند.
چرا تبدیلِ مستقیمِ صدا نه: `revoice_core` را ببینید (غلطِ ۳٫۳ درصد در برابرِ ۱٫۲ درصد). فراخوان: jobs/handlers/revoice.py و production/api_revoice.py.

Say a recording again in another voice: upload, hear (sentences with their times), correct the text, speak every sentence with the app's own voices and put them at the times of the recording."""
from __future__ import annotations

import hashlib
import json
import shutil
import tempfile
import time
from pathlib import Path

from django.conf import settings

from instai.assets import storage as asset_storage
from instai.assets.models import Asset
from instai.core.errors import DomainError
from instai.providers.base import ProviderError

from . import heard_words, respell, revoice_core

SOURCE, RESULT = "revoice_source", "revoice"       # `provenance["purpose"]` of the two kinds of assets
MAX_BYTES = 18 * 1024 * 1024                       # the site's own door (nginx) closes at 20 MB
MAX_SECONDS, MAX_LINES, MAX_LINE_CHARS = 600, 150, 400
KINDS = (".mp3", ".wav", ".m4a", ".aac", ".ogg", ".opus", ".flac", ".amr", ".3gp", ".caf", ".webm", ".mp4", ".mov", ".mkv")


def keep_upload(file, name: str) -> Asset:
    """ضبطِ کاربر (صدا یا فیلم) را فقط با صدایش نگه می‌دارد؛ فایلِ خراب، بی‌صدا، بزرگ یا بلندتر از ده دقیقه ⇒ پیامِ فارسی.

    Keep the sound of the user's recording (audio or film) as an asset; a damaged, silent, too large or too long file is refused with a clear message."""
    from instai.render import ffmpeg

    name = Path(str(name or "ضبط")).name[:120]
    if Path(name).suffix.lower() not in KINDS:
        raise DomainError("validation_error", "این نوع فایل پذیرفته نیست؛ فایلِ صدا (mp3، wav، m4a، ogg) یا فیلم (mp4) بدهید.",
                          message_en="Use an audio file (mp3, wav, m4a, ogg) or a film (mp4).", http_status=400)
    if not 0 < file.size <= MAX_BYTES:
        raise DomainError("validation_error", "فایل خالی است یا از ۱۸ مگابایت بزرگ‌تر است؛ اگر فیلم است، فقط صدایش را بدهید.",
                          message_en="The file is empty or larger than 18 MB; for a film, send only its sound.", http_status=400)
    work = Path(tempfile.mkdtemp(prefix="rv-", dir=settings.MEDIA_ROOT))
    try:
        src, out = work / ("in" + Path(name).suffix.lower()), work / "voice.m4a"
        with open(src, "wb") as f:
            for chunk in file.chunks():
                f.write(chunk)
        try:
            ffmpeg.run(["-i", str(src), "-vn", "-ac", "1", "-ar", "44100", "-c:a", "aac", "-b:a", "128k", str(out)], timeout=300)
            seconds = float(ffmpeg.probe(out)["duration"] or 0)
        except Exception as e:  # noqa: BLE001 - any broken file ends in the same message
            raise DomainError("validation_error", "این فایل باز نشد؛ شاید خراب است یا صدا ندارد.",
                              message_en="The file could not be opened; it may be damaged or have no sound.", http_status=400) from e
        if not 0.5 <= seconds <= MAX_SECONDS:
            raise DomainError("validation_error", "ضبط باید بینِ نیم ثانیه و ۱۰ دقیقه باشد.", message_en="The recording must be between half a second and 10 minutes.", http_status=400)
        return asset_storage.register(out, f"revoice/{work.name}.m4a", kind="audio", role="other", provenance={"purpose": SOURCE, "name": name})
    finally:
        shutil.rmtree(work, ignore_errors=True)


def _spelled(ctx, words: list[dict]) -> list[dict]:
    """املای واژه‌های شنیده‌شده با مدلِ متنِ برنامه (`respell.py`: فقط واژهٔ هم‌صدا عوض می‌شود)؛ مدل نبود یا خطا داد ⇒ همان واژه‌ها.

    The spelling of what was heard, mended by the app's text model; without one the heard words stay."""
    from contextlib import nullcontext

    from instai.agents import llm
    from instai.gpu.arbiter import ARBITER

    try:
        provider = llm.resolve(None, "translate")
        ctx.progress(0.7, "checking the spelling")
        with ARBITER.hold(ctx, "llm", llm.effective_model(provider)) if provider.resource == "gpu" else nullcontext():
            words, fixed = respell.mend(words, lambda messages, schema: provider.generate(messages, schema=schema, temperature=0.0, max_tokens=2048).text)
        ctx.log(f"spelling: {fixed} words mended")
    except ProviderError as e:
        ctx.log(f"spelling left as heard: {e}")
    return words


def hear(ctx, source: Asset, language: str = "fa") -> dict:
    """متنِ ضبط را با زمانِ هر جمله درمی‌آورد و روی همان دارایی نگه می‌دارد: `{asset_id, lines: [{start, end, text}], more}`؛ گفتاری نبود ⇒ خطای `no_speech`.

    The text of a recording as timed sentences, kept on the asset."""
    from instai.gpu import compute

    res = compute.run_task(ctx, "voice.hear", {"audio": "voice.m4a", "language": language, "timeout": 900},
                           inputs={"voice.m4a": asset_storage.storage.path_for(source.path)}, timeout=1200)
    try:
        heard = json.loads(res.file("words.json").read_text(encoding="utf-8"))
    finally:
        res.cleanup()
    words = heard_words.mend_words(heard.get("words") or [], language)
    if language == "fa" and words:
        words = _spelled(ctx, words)
    lines = revoice_core.lines_from(words)
    if not lines:
        raise ProviderError("no speech was heard in this recording", retryable=False, code="no_speech", fa="در این ضبط گفتاری شنیده نشد.")
    said = {"lines": lines[:MAX_LINES], "more": max(0, len(lines) - MAX_LINES), "language": language}
    source.provenance = {**(source.provenance or {}), "said": said}
    source.save(update_fields=["provenance"])
    return {"asset_id": source.pk, **said}


def lines_for(source: Asset, given) -> list[dict]:
    """جمله‌های کاربر روی زمان‌های شنیده‌شده؛ جملهٔ خالی یعنی «این را نگو». The user's sentences at the heard times; an empty one is not said."""
    heard = ((source.provenance or {}).get("said") or {}).get("lines") or []
    if not heard:
        raise DomainError("conflict", "اول باید ضبط به متن تبدیل شود.", message_en="The recording has to be turned into text first.", http_status=409)
    texts = {int(x["i"]): " ".join(str(x.get("text") or "").split())[:MAX_LINE_CHARS] for x in given or [] if isinstance(x, dict) and str(x.get("i", "")).isdigit()}
    rows = [{**line, "text": texts.get(i, line["text"])} for i, line in enumerate(heard)]
    rows = [r for r in rows if r["text"]]
    if not rows:
        raise DomainError("validation_error", "همهٔ جمله‌ها خالی است.", message_en="Every sentence is empty.", http_status=400)
    return rows


def _tone_context(tone: dict | None, reference) -> dict | None:
    """لحنِ انتخاب‌شده برای `speak_line`؛ بی‌لحن ⇒ None. The chosen tone as `speak_line` wants it."""
    from . import catalog, plan, resolve

    if not tone:
        return None
    t = catalog.merge(tone)
    return {"tone": t, "sources": {k: "manual" for k in t}, "plan": plan.build_plan(t), "clips": resolve.clips_of(reference) if reference else {}}


def _sweep(root: Path) -> None:
    """پوشه‌های کارِ دو روز پیشِ همین بخش را پاک می‌کند (کاری که نیمه رها شده). Remove this feature's own work folders older than two days."""
    for d in root.glob("revoice-job-*"):
        try:
            if time.time() - d.stat().st_mtime > 2 * 86400:
                shutil.rmtree(d, ignore_errors=True)
        except OSError:
            pass


def change(ctx, source: Asset, rows: list[dict], *, engine: str = "auto", voice: str = "", reference=None, keep: bool = True, tone: dict | None = None,
           language: str = "fa") -> dict:
    """همان حرف‌ها با صدای دیگر: هر جمله گفته و شنیده می‌شود، بعد همه سرِ جایشان چیده می‌شوند. جمله‌های آماده در پوشهٔ کار می‌مانند تا کارِ قطع‌شده از همان‌جا ادامه پیدا کند.

    Speak every sentence, listen to it, put them at their times. Finished sentences stay in the job's folder, so an interrupted job goes on where it was."""
    from instai.gpu.executors import _compact
    from instai.production import voices
    from instai.providers.tts import get_tts
    from instai.render import ffmpeg

    from . import speak

    tts = get_tts(None if engine in ("", "auto") else engine)
    said_by = {"voice": voice or voices.default_voice(tts.id, language), "reference": str(asset_storage.storage.path_for(reference.asset.path)) if reference else ""}
    root = Path(settings.MEDIA_ROOT)
    _sweep(root)
    work = root / f"revoice-job-{ctx.job.pk}"
    work.mkdir(parents=True, exist_ok=True)
    tone_ctx, files, wrong, takes = _tone_context(tone, reference), [], [], 1
    for i, row in enumerate(rows):
        ctx.check()
        ctx.progress(0.02 + 0.9 * i / len(rows), f"line {i + 1}/{len(rows)}")
        key = hashlib.sha1(json.dumps([row["text"], tts.id, said_by, tone, language], ensure_ascii=False, sort_keys=True).encode()).hexdigest()[:12]
        out, note = work / f"{i:03d}-{key}.wav", work / f"{i:03d}-{key}.json"
        if not note.is_file():
            res = speak.speak_line(ctx, tts, row["text"], out, said_by, language, 1, tone_ctx)
            note.write_text(json.dumps({"heard": getattr(res, "heard", None), "engine": res.engine, "voice": res.voice}, ensure_ascii=False), encoding="utf-8")
        info = json.loads(note.read_text(encoding="utf-8"))
        files.append(out)
        wrong += (info["heard"] or {}).get("wrong") or []
        takes = max(takes, (info["heard"] or {}).get("takes") or 1)
    ctx.progress(0.94, "putting the sentences together")
    track = work / "track.wav"
    try:
        report = revoice_core.assemble(files, rows, float(source.duration_sec or 0), track, keep=keep, ffmpeg=ffmpeg.binaries()[0])
    except ValueError as e:
        raise ProviderError(f"the sentences could not be joined: {e}", retryable=False, code="join_failed") from e
    name = _compact(track)
    heard_any = any(json.loads(p.read_text(encoding="utf-8"))["heard"] for p in work.glob("*.json"))
    prov = {"purpose": RESULT, "source": source.pk, "name": (source.provenance or {}).get("name", ""), "engine": info["engine"], "voice": info["voice"],
            "reference": reference.pk if reference else None, "label": reference.label or reference.person_name if reference else "", "licence": tts.licence_info(),
            "late": report["late"], "fast": report["fast"], "heard": {"wrong": list(dict.fromkeys(wrong))[:12], "takes": takes} if heard_any else None}
    made = asset_storage.register(work / name, f"revoice/said-{ctx.job.pk}{Path(name).suffix}", kind="audio", role="other", provenance=prov)
    shutil.rmtree(work, ignore_errors=True)
    return result_dict(made)


def result_dict(a: Asset) -> dict:
    """یک صدای ساخته‌شده برای صفحه. One finished recording for the page."""
    p = a.provenance or {}
    return {"asset_id": a.pk, "url": a.url, "seconds": round(a.duration_sec or 0, 2), "created_at": a.created_at.isoformat(),
            **{k: p.get(k) for k in ("source", "name", "engine", "voice", "label", "licence", "late", "fast", "heard")}}


def source_dict(a: Asset) -> dict:
    """یک ضبطِ کاربر با متنِ شنیده‌شده‌اش (اگر شنیده شده). One recording of the user with its text, when it has been heard."""
    p = a.provenance or {}
    return {"asset_id": a.pk, "url": a.url, "seconds": round(a.duration_sec or 0, 2), "name": p.get("name", ""), "said": p.get("said"), "created_at": a.created_at.isoformat()}
