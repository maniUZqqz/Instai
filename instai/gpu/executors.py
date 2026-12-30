"""کارهای GPU به‌صورت توابعِ خالص `(payload, فایل‌های ورودی) -> (نتیجه، فایل‌های خروجی)`: گرافِ ComfyUI، گفتار (TTS)، افکتِ صوتی، موسیقی، دانلود و بنچمارکِ نود. همین توابع هم روی این رایانه و هم روی رایانهٔ دوم (`remote/agent.py`) اجرا می‌شوند. نوعِ کارِ تازه = یک تابع + یک ورودی در `EXECUTORS` و `OCCUPANT`.

Compute tasks that need a GPU, as pure functions of (payload, input files) -> (result, output files).

The same code runs on this PC (called by the router under the local GPU arbiter) and on a paired worker PC (called by the agent under
its own arbiter). Nothing here touches the database: inputs and outputs are files in two folders.

Task kinds
  comfy.graph   run a ComfyUI API graph. Input files are uploaded to ComfyUI; the graph refers to them as the string "@input:<file name>".
                payload: {graph, timeout, install: [{input, dest: "loras"}]}  ->  output files = what the graph saved (images / video)
  voice.tts     one line of speech. payload: {engine, text, voice, language, seed, reference_input, tone?}  -> speech.wav  (tone = the engine's own tone parameters)
  voice.hear    the words of a recording with their times (Whisper). payload: {audio, language, timeout?}  -> words.json {language, duration, words: [{w, s, e}]}
  voice.sfx     one sound effect. payload: {prompt, seconds, seed}  -> sfx.wav
  voice.music   one music bed. payload: {prompt, seconds, seed, bpm, format?}  -> music.wav, or music.m4a when format is "m4a"
  image.action  a short anime fight from still drawings, with its sound (CPU). payload: {width, height, fps, beats, pics, colour, rival, key, timeout}  -> action.mp4, action.wav
  image.move    camera move INSIDE a still picture from its depth map (CPU). payload: {image, move, amount, duration, fps, breath, timeout}  -> move.mp4
  video.lipsync redraw the mouth of the speaker to a voice (LatentSync, 3 GB of VRAM). payload: {video, audio, steps, guidance, seed, timeout}  -> lips.mp4
  video.guard   look at every frame of a clip on the CPU. payload: {video, timeout}  -> observations.json (no verdict: production/guard_core.py)
  bench.node    a short benchmark of this machine (image + speech); result = measured seconds
"""
from __future__ import annotations

import base64
import dataclasses
import json
import re
import shutil
import time
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

from instai.core import runtime
from instai.providers.base import ProviderError

OCCUPANT = {"comfy.graph": "comfy", "voice.tts": "voice", "voice.hear": "voice", "voice.sfx": "voice", "voice.music": "voice", "bench.node": "comfy", "download.pack": None, "video.guard": None,
            "image.move": None, "image.action": None, "video.lipsync": "lipsync", "text.chat": "llm", "remotion.run": None}   # None: no GPU
IMAGE_EXT = (".png", ".jpg", ".jpeg", ".webp", ".bmp")
INPUT_REF = re.compile(r"^@input:(.+)$")


class TaskCancelled(Exception):
    """بالا می‌رود وقتی کارِ GPU لغو شده است."""

    pass


@dataclass
class TaskIO:
    """پوشه‌های ورودی/خروجی و تابع‌های پیشرفت و لغو که هر executor می‌گیرد."""

    in_dir: Path
    out_dir: Path
    progress: Callable[[float, str], None] = lambda f, t="": None
    cancelled: Callable[[], bool] = lambda: False
    meta: dict = field(default_factory=dict)

    def input(self, name: str) -> Path:
        """مسیرِ یک فایلِ ورودیِ بسته (نبود ⇐ خطای غیرِ قابلِ تلاش bad_task)."""
        p = self.in_dir / Path(name).name
        if not p.is_file():
            raise ProviderError(f"input file {name} is not in the task package", retryable=False, code="bad_task")
        return p

    def check(self) -> None:
        """اگر لغو خواسته شده TaskCancelled بالا می‌اندازد."""
        if self.cancelled():
            raise TaskCancelled()


def substitute(obj, mapping: dict[str, str]):
    """رشته‌های «@input:<name>» را در هرجای گراف با نامِ فایلی که ComfyUI بعد از آپلود می‌شناسد عوض می‌کند.

    Replace "@input:<name>" strings anywhere in a graph by the file name ComfyUI knows after the upload."""
    if isinstance(obj, str):
        m = INPUT_REF.match(obj)
        return mapping.get(m.group(1), obj) if m else obj
    if isinstance(obj, list):
        return [substitute(x, mapping) for x in obj]
    if isinstance(obj, dict):
        return {k: substitute(v, mapping) for k, v in obj.items()}
    return obj


def _live(**fields) -> None:
    """به صفحهٔ صف می‌گوید این کار الان چه می‌کند (روی رایانهٔ کارگر یا بیرون از کار هیچ‌کاری نمی‌کند).

    Tell the queue screen what this task is doing (no-op on a worker PC or outside a job)."""
    try:
        from instai.jobs.context import report_live
    except Exception:  # noqa: BLE001
        return
    report_live(**fields)


def _comfy_label(payload: dict) -> str:
    """عنوانِ کوتاهِ گردش‌کار برای نمایشِ زنده."""
    wid = payload.get("workflow") or ""
    try:
        from instai.providers.comfy.workflows import WORKFLOWS

        return WORKFLOWS[wid].title.split(" - ")[0] if wid in WORKFLOWS else str(wid)
    except Exception:  # noqa: BLE001
        return str(wid)


def run_comfy_graph(payload: dict, io: TaskIO) -> dict:
    """یک گرافِ ComfyUI را اجرا می‌کند (روشن‌کردنِ ComfyUI در صورتِ نیاز، بارگذاریِ ورودی‌ها، اجرا، گرفتنِ خروجی‌ها)."""
    from instai.providers.comfy.client import ComfyCancelled, ComfyClient

    from instai.providers.comfy import launcher

    client = ComfyClient(runtime.comfyui_url())
    _live(phase="starting_comfy" if not client.is_up() else "loading_model", provider="comfy", model=_comfy_label(payload), device=None)
    if not client.is_up():
        io.progress(0.01, "starting ComfyUI")
    # also checks that a ComfyUI that already runs uses the graphics card (a ComfyUI on the CPU would render for hours)
    client = ComfyClient(launcher.ensure_running(progress=lambda t: io.progress(0.01, t), cancelled=io.cancelled))
    info = launcher.device_info(client.base_url)
    if info and info.get("type"):
        _live(device="gpu" if info["type"] != "cpu" else "cpu", device_name=info.get("name"))
    mapping: dict[str, str] = {}
    for f in sorted(io.in_dir.iterdir()) if io.in_dir.is_dir() else []:
        if f.suffix.lower() in IMAGE_EXT:
            mapping[f.name] = client.upload_image(f, f"instai-{uuid.uuid4().hex[:6]}-{f.name}")
    for inst in payload.get("install", []):            # files that must sit inside ComfyUI's folder first (a LoRA, a training dataset)
        cd = runtime.comfyui_dir()
        if not cd:
            raise ProviderError("COMFYUI_DIR is not set on this PC, so files cannot be installed into ComfyUI", retryable=False, code="not_ready")
        rel = str(inst.get("dest") or "models/loras").replace("\\", "/").strip("/")
        if rel == "loras":
            rel = "models/loras"
        if ".." in rel.split("/") or not rel.startswith(("models/", "input/")):
            raise ProviderError(f"refusing to install into {rel}", retryable=False, code="bad_task")
        dst = Path(cd) / rel
        dst.mkdir(parents=True, exist_ok=True)
        src = io.input(inst["input"])
        if not (dst / src.name).exists() or (dst / src.name).stat().st_size != src.stat().st_size:
            shutil.copyfile(src, dst / src.name)
    graph = substitute(payload["graph"], mapping)
    io.progress(0.02, "queued in ComfyUI")
    try:
        pid, files = client.run(graph, timeout=float(payload.get("timeout") or 3600),
                                on_tick=lambda s: io.progress(min(0.95, 0.05 + s / max(60.0, float(payload.get("expected") or 600))), f"ComfyUI {int(s)}s"),
                                cancel=io.cancelled)
    except ComfyCancelled:
        raise TaskCancelled() from None
    saved = []
    io.out_dir.mkdir(parents=True, exist_ok=True)
    for f in files:
        name = f"{f.node_id}-{f.filename}"
        client.download(f, io.out_dir / name)
        saved.append({"name": name, "kind": f.kind, "node": f.node_id})
    for pattern in payload.get("collect", []):           # files a graph wrote straight into ComfyUI's folders (a trained LoRA)
        cd = runtime.comfyui_dir()
        found = sorted(Path(cd).glob(pattern), key=lambda p: p.stat().st_mtime, reverse=True) if cd and ".." not in pattern else []
        if found:
            shutil.copyfile(found[0], io.out_dir / found[0].name)
            saved.append({"name": found[0].name, "kind": "file", "node": ""})
    if not saved and payload.get("expect_files", True):
        raise ProviderError("ComfyUI returned no output file", retryable=True)
    return {"files": saved, "prompt_id": pid}


def _wav_seconds(path) -> float:
    """مدتِ یک فایلِ WAV به ثانیه (نخواندنی ⇒ ۰). Length of a WAV file."""
    import wave

    try:
        with wave.open(str(path), "rb") as w:
            return round(w.getnframes() / float(w.getframerate() or 1), 3)
    except (OSError, EOFError, wave.Error):
        return 0.0


def run_voice_tts(payload: dict, io: TaskIO) -> dict:
    """یک جمله را با موتورِ TTS (و صدای مرجعِ اختیاری) می‌سازد؛ نتیجه شاملِ موتور، صدا، مدت و نرخِ نمونه."""
    from instai.providers.tts import get_tts

    tts = get_tts(None if payload.get("engine") in (None, "", "auto") else payload["engine"])
    ref = str(io.input(payload["reference_input"])) if payload.get("reference_input") else None
    io.progress(0.1, f"speaking with {tts.id}")
    _live(phase="speaking", provider=tts.id, model=tts.id, device={"gpu": "gpu", "net": "net"}.get(getattr(tts, "resource", "cpu"), "cpu"), step=None, steps=None)
    kw = {"tone": payload["tone"]} if payload.get("tone") and getattr(tts, "accepts_tone", False) else {}      # the engine's own tone parameters (voicetone)
    results: dict[str, object] = {}
    out, heard, check = str(io.out_dir / "speech.wav"), {}, payload.get("check")
    from instai.voicetone import ear

    listening = isinstance(check, dict) and bool(str(check.get("want") or "").strip()) and ear.ear().available()

    def say(text, seed, path):
        """یک برداشت؛ صدای یک شخص اول با لایهٔ فارسیِ کم گفته می‌شود تا شبیهِ خودش بماند (`MossTTS.person_strength`). One take."""
        ask = getattr(tts, "person_strength", None)
        strength = ask(payload.get("voice") or None, ref, sum(k != "last" for k in results)) if listening and ask else None
        extra = kw if strength is None else {"tone": {**(kw.get("tone") or {}), "strength": strength}}
        results[str(path)] = results["last"] = tts.synthesize(text, Path(path), voice=payload.get("voice") or None, language=payload.get("language") or "fa",
                                                              seed=seed, reference=ref, **extra)

    if listening:
        # speak, listen, and speak again when a word came out wrong (voicetone/hear.py); the best take is left in speech.wav
        heard = ear.hear.speak_checked(say, ear.ear().hear, str(check["want"]), out, texts=[payload["text"], *[str(t) for t in (check.get("alts") or [])[:3]]],
                                       seed=payload.get("seed"), takes=check.get("takes") or 3,
                                       progress=lambda n, s: io.progress(min(0.9, 0.3 + 0.2 * n), f"take {n} heard {round(100 * s)}%"), clock=getattr(ear.ear(), "clock", None))
    else:
        say(payload["text"], payload.get("seed"), out)
    r = results["last"]
    if heard.get("takes", 1) > 1:                      # the take that stayed may not be the last one: measure the file itself
        r = dataclasses.replace(r, seconds=_wav_seconds(out) or r.seconds)
    return {**({"heard": {k: heard[k] for k in ("takes", "score", "wrong", "heard")}} if heard.get("score") is not None else {}), **({"words": heard["words"]} if heard.get("words") else {}), "engine": r.engine, "voice": r.voice, "seconds": r.seconds, "sample_rate": r.sample_rate, "render_seconds": r.render_seconds,
            "tone_native": kw.get("tone") or {}, "files": [{"name": "speech.wav", "kind": "audio"}]}


def run_voice_hear(payload: dict, io: TaskIO) -> dict:
    """یک ضبط را با زمانِ هر واژه به متن تبدیل می‌کند (`voice_servers/asr_worker.py --file`)؛ خروجی `words.json`؛ لغو یا مهلت فرایند را می‌کشد.

    The words of a recording with their times, in the recogniser's own Python."""
    import subprocess

    from instai.voicetone import ear

    audio, out = io.input(str(payload.get("audio") or "")), io.out_dir / "words.json"
    cmd = ear.command("--file", str(audio), "--out", str(out), "--language", str(payload.get("language") or "fa"))
    if cmd is None:
        raise ProviderError("speech recognition is not installed on this PC", retryable=False, code="not_ready")
    ear.rest()                                     # the sentence checker holds the same model: one copy on the card is enough
    log_file, deadline = io.out_dir.parent / "hear.log", time.time() + float(payload.get("timeout") or 900)
    io.progress(0.1, "listening")
    _live(phase="hearing", provider="faster-whisper", model="whisper", device="gpu", step=None, steps=None)
    with open(log_file, "wb") as log_to:
        proc = subprocess.Popen(cmd, stdout=log_to, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL, env=ear.environment(), cwd=str(io.out_dir.parent),
                                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        try:
            while proc.poll() is None:
                time.sleep(0.3)
                io.check()
                if time.time() > deadline:
                    raise ProviderError("speech recognition ran out of time", retryable=False, code="timeout")
        finally:
            if proc.poll() is None:
                proc.kill()
                proc.wait(timeout=30)
    if proc.returncode != 0 or not out.is_file():
        tail = log_file.read_text(encoding="utf-8", errors="replace")[-300:]
        raise ProviderError(f"speech recognition failed: {tail}", retryable=True, code="hear_failed")
    return {"engine": "faster-whisper", "files": [{"name": "words.json", "kind": "file"}]}


def _compact(path) -> str:
    """فایلِ WAV را پیش از ارسال به m4a (AAC ۱۹۲) فشرده می‌کند و نامِ فایلی را که می‌ماند می‌دهد. ورودی: Path؛ خروجی: str.

    یک دقیقه موسیقی حدودِ ۲۵ مگابایت است و روی اینترنتِ کندِ رایانهٔ گرافیک چهار دقیقه ارسال می‌خواهد. نبودِ ffmpeg یا هر خطا ⇐ همان WAV.
    (هم‌تراز با NMarketing: processing/agent.py::compact_audio)"""
    import subprocess

    exe, dest = runtime.ffmpeg_info().get("ffmpeg") or "", path.with_suffix(".m4a")
    try:
        done = subprocess.run([exe, "-nostdin", "-y", "-v", "error", "-i", str(path), "-vn", "-c:a", "aac", "-b:a", "192k", str(dest)], capture_output=True, timeout=300,
                              creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)) if exe else None
        if done is not None and done.returncode == 0 and dest.is_file() and dest.stat().st_size > 1000:
            path.unlink()
            return dest.name
    except (OSError, subprocess.SubprocessError):
        pass
    dest.unlink(missing_ok=True)
    return path.name


def _run_generator(kind: str, payload: dict, io: TaskIO) -> dict:
    """افکتِ صوتی یا موسیقی را با مولدِ صدای مناسب می‌سازد و فایلِ wav می‌نویسد."""
    from instai.gpu import sound_fill
    from instai.providers.audio import get_generator

    gen = get_generator(kind)
    name = "sfx.wav" if kind == "sfx" else "music.wav"
    io.progress(0.1, f"generating with {gen.id}")
    _live(phase="rendering", provider=gen.id, model=gen.id, device={"net": "net", "cpu": "cpu"}.get(getattr(gen, "resource", "gpu"), "gpu"), step=None, steps=None)
    prompt, out = payload["prompt"], io.out_dir / name
    make = lambda seed: gen.generate(sound_fill.caption(prompt) if kind == "sfx" else prompt, float(payload.get("seconds") or 8), out, seed=seed, bpm=payload.get("bpm"))      # noqa: E731
    # افکت: صدای پیوسته‌ای که بیشترش سکوت است دوباره ساخته می‌شود و بلندی یکدست می‌شود (gpu/sound_fill.py)
    r = sound_fill.best_take(make, str(out), prompt, seed=int(payload.get("seed") or 0))["result"] if kind == "sfx" else make(payload.get("seed"))
    if payload.get("format") == "m4a":
        name = _compact(io.out_dir / name)
    return {"engine": r.engine, "seconds": r.seconds, "render_seconds": r.render_seconds, "licence": r.licence, "files": [{"name": name, "kind": "audio"}]}


def run_voice_sfx(payload: dict, io: TaskIO) -> dict:
    """executor افکتِ صوتی."""
    return _run_generator("sfx", payload, io)


def run_voice_music(payload: dict, io: TaskIO) -> dict:
    """executor موسیقی."""
    return _run_generator("music", payload, io)


def run_video_guard(payload: dict, io: TaskIO) -> dict:
    """نگهبانِ همهٔ فریم‌ها: `vguard_engine.py` را روی کلیپ اجرا می‌کند (CPU) و `observations.json` می‌دهد؛ لغو یا مهلت فرایند را می‌کشد.

    با ``payload.unbrand`` نشانِ برندی که مدل روی لباس کشیده در ``clean.mp4`` پاک می‌شود (`gpu/brandmark.py`)؛ ``payload.own`` عکسِ کالای خودِ کاربر است.

    Run the whole-frame guard engine on one clip in its own Python (CPU). It only observes; the site decides. With `unbrand` a brand mark the model invented on
    clothes is painted over in `clean.mp4`, unless the user's own product photo (`own`) carries it."""
    import subprocess

    from instai.gpu import guard
    from instai.render import ffmpeg

    found = guard.find()
    if found is None:
        raise ProviderError("the whole-frame video guard is not installed on this PC", retryable=False, code="not_ready")
    python, models = found
    video, out = io.input(str(payload.get("video") or "")), io.out_dir / "observations.json"
    clean, extra = io.out_dir / "clean.mp4", []
    if payload.get("unbrand"):
        extra = ["--ffmpeg", ffmpeg.binaries()[0], "--clean", str(clean), *(["--own", str(io.input(str(payload["own"])))] if payload.get("own") else [])]
    log_file = io.out_dir.parent / "vguard.log"
    deadline = time.time() + float(payload.get("timeout") or 600)
    _live(phase="rendering", provider="vguard", model="video guard", device="cpu", step=None, steps=None)
    with open(log_file, "wb") as log_to:           # a file, not a pipe: nothing can fill up and stall the engine
        proc = subprocess.Popen([python, "-X", "utf8", str(guard.ENGINE), "--video", str(video), "--models", str(models), "--out", str(out), "--provider", "cpu", *extra],
                                stdout=log_to, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL, cwd=str(io.out_dir.parent),
                                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        try:
            while proc.poll() is None:
                time.sleep(0.5)
                io.check()
                if time.time() > deadline:
                    raise ProviderError("the video guard ran out of time", retryable=False, code="guard_timeout")
                io.progress(0.5, "checking every frame")
        finally:
            if proc.poll() is None:
                proc.kill()
                proc.wait(timeout=30)
    if proc.returncode != 0 or not out.is_file():
        tail = log_file.read_text(encoding="utf-8", errors="replace")[-400:]
        raise ProviderError("the video guard failed: " + tail, retryable=False, code="guard_failed")
    return {"files": [{"name": "observations.json", "kind": "file"}, *([{"name": "clean.mp4", "kind": "video"}] if clean.is_file() else [])]}


def _run_engine(cmd: list[str], io: TaskIO, *, label: str, code: str, timeout: float) -> object:
    """یک موتورِ خطِ فرمان را اجرا می‌کند، پیشرفتش را می‌رساند و جوابِ `NMRESULT` را می‌دهد؛ لغو یا پایانِ مهلت فرایند را می‌بندد.

    Runs one command-line engine (progress lines `NMPROGRESS <0..1> text`, answer `NMRESULT <json>`) and returns its answer."""
    import json
    import os
    import subprocess

    log_file, deadline = io.out_dir.parent / f"{code}.log", time.time() + timeout
    with open(log_file, "wb") as log_to:           # a file, not a pipe: nothing can fill up and stall the engine
        proc = subprocess.Popen(cmd, stdout=log_to, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL, cwd=str(io.out_dir.parent),
                                env={**os.environ, "PYTHONUTF8": "1", "PYTHONUNBUFFERED": "1", "HF_HUB_OFFLINE": "1"},
                                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        try:
            while proc.poll() is None:
                time.sleep(0.5)
                io.check()
                if time.time() > deadline:
                    raise ProviderError(f"{label} ran out of time", retryable=False, code=f"{code}_timeout")
                seen = re.findall(r"NMPROGRESS ([0-9.]+)", log_file.read_text(encoding="utf-8", errors="replace")[-2000:])
                io.progress(min(1.0, float(seen[-1])) if seen else 0.05, label)
        finally:
            if proc.poll() is None:
                proc.kill()
                proc.wait(timeout=30)
    text = log_file.read_text(encoding="utf-8", errors="replace")
    answer = re.findall(r"^NMRESULT (.+)$", text, re.M)
    if proc.returncode != 0 or not answer:
        raise ProviderError(f"{label} failed: " + text[-400:], retryable=False, code=f"{code}_failed")
    return json.loads(answer[-1])


def run_image_move(payload: dict, io: TaskIO) -> dict:
    """دوربینِ عمق: از یک عکس کلیپی می‌سازد که جلو و عقبِ صحنه جدا از هم جابه‌جا می‌شوند (پردازنده؛ کارتِ گرافیک نمی‌خواهد)."""
    from instai.gpu import engines
    from instai.render import ffmpeg

    found = engines.depth()
    if found is None:
        raise ProviderError("the depth camera is not installed on this PC", retryable=False, code="not_ready")
    _live(phase="rendering", provider="depth", model="depth camera", device="cpu", step=None, steps=None)
    got = _run_engine([found[0], "-X", "utf8", str(engines.DEPTH_ENGINE), "move", "--input", str(io.input(str(payload.get("image") or ""))), "--out-dir", str(io.out_dir),
                       "--models", str(found[1]), "--ffmpeg", ffmpeg.binaries()[0], "--provider", "cpu", "--inpaint", "--move", str(payload.get("move") or "push_parallax"),
                       "--amount", str(float(payload.get("amount") or 0.6)), "--duration", str(float(payload.get("duration") or 4.0)), "--fps", str(float(payload.get("fps") or 30)),
                       "--breath", str(float(payload.get("breath") or 0.0))],
                      io, label="depth camera", code="depth", timeout=float(payload.get("timeout") or 900))
    if not (io.out_dir / "move.mp4").is_file():
        raise ProviderError("the depth camera wrote no video", retryable=False, code="depth_failed")
    for extra in ("preview.jpg", "depth.png"):
        (io.out_dir / extra).unlink(missing_ok=True)
    return {"files": [{"name": "move.mp4", "kind": "video"}], "move": {k: got.get(k) for k in ("width", "height", "frames", "zoom", "seconds") if isinstance(got, dict)}}


def run_image_action(payload: dict, io: TaskIO) -> dict:
    """اکشنِ انیمه: از چند نقاشیِ ثابت فیلم و صدای یک نبردِ کوتاه را با کد می‌سازد (پردازنده؛ کارتِ گرافیک نمی‌خواهد)."""
    import json

    from instai.gpu import engines
    from instai.render import ffmpeg

    python = engines.action()
    if python is None:
        raise ProviderError("the action engine is not installed on this PC", retryable=False, code="not_ready")
    _live(phase="rendering", provider="action", model="action engine", device="cpu", step=None, steps=None)
    pics = {str(k): io.input(str(v)) for k, v in (payload.get("pics") or {}).items()}
    if not pics:
        raise ProviderError("the action has no drawings", retryable=False, code="bad_task")
    spec = {**{k: payload.get(k) for k in ("width", "height", "fps", "beats", "colour", "rival", "key")}, "pics": {k: p.name for k, p in pics.items()}}
    spec_file = io.out_dir.parent / "action.json"
    spec_file.write_text(json.dumps(spec), encoding="utf-8")
    got = _run_engine([python, "-X", "utf8", str(engines.ACTION_ENGINE), "render", "--spec", str(spec_file), "--pics", str(next(iter(pics.values())).parent), "--out-dir", str(io.out_dir),
                       "--ffmpeg", ffmpeg.binaries()[0]], io, label="action engine", code="action", timeout=float(payload.get("timeout") or 3600))
    if not (io.out_dir / "action.mp4").is_file() or not (io.out_dir / "action.wav").is_file():
        raise ProviderError("the action engine wrote no film", retryable=False, code="action_failed")
    return {"files": [{"name": "action.mp4", "kind": "video"}, {"name": "action.wav", "kind": "audio"}], "action": got}


def run_video_lipsync(payload: dict, io: TaskIO) -> dict:
    """لب‌خوانی: دهانِ آدمِ ویدیو را با صدای داده‌شده دوباره می‌کشد؛ صورتی نبود ⇒ خطای `no_face` (تصمیم با سایت است)."""
    from instai.gpu import engines
    from instai.render import ffmpeg

    found = engines.lips()
    if found is None:
        raise ProviderError("lip-sync is not installed on this PC", retryable=False, code="not_ready")
    _live(phase="rendering", provider="latentsync", model="LatentSync 1.5", device="cuda", step=None, steps=None)
    rows = _run_engine([found[0], "-X", "utf8", "-u", str(engines.LIPS_ENGINE), "--models", str(found[1]), "--ffmpeg", ffmpeg.binaries()[0],
                        "--steps", str(int(payload.get("steps") or 20)), "--guidance", str(float(payload.get("guidance") or 2.0)), "--seed", str(int(payload.get("seed") or 1247)),
                        "--pair", str(io.input(str(payload.get("video") or ""))), str(io.input(str(payload.get("audio") or ""))), str(io.out_dir / "lips.mp4")],
                       io, label="lip-sync", code="lipsync", timeout=float(payload.get("timeout") or 1800))
    row = rows[0] if isinstance(rows, list) and rows else {}
    if row.get("error"):
        raise ProviderError("lip-sync failed: " + str(row["error"])[:300], retryable="memory" in str(row["error"]).lower(), code="lipsync_failed")
    if not row.get("faces") or not (io.out_dir / "lips.mp4").is_file():
        raise ProviderError("no face with a visible mouth in this clip", retryable=False, code="no_face", fa="در این نما صورتی که لبش دیده شود پیدا نشد.")
    return {"files": [{"name": "lips.mp4", "kind": "video"}], "lips": row}


def run_bench_node(payload: dict, io: TaskIO) -> dict:
    """آنچه این رایانه دربارهٔ خودش اندازه می‌گیرد (بنچمارکِ گره).

    What this PC measures about itself: GPU facts, one image (cold + warm) when ComfyUI can, one Persian speech line per ready engine."""
    from instai.core import hardware

    out: dict = {"gpu": hardware.gpu_status(), "skipped": {}, "image": None, "tts": {}}
    io.progress(0.05, "checking ComfyUI")
    info = hardware.comfy_object_info(runtime.comfyui_url(), force=True)
    if info is None:
        out["skipped"]["image"] = "ComfyUI is not running"
    else:
        from instai.providers.comfy.client import ComfyClient
        from instai.providers.comfy.workflows import get_workflow, workflow_availability

        av = next((w for w in workflow_availability(info) if w["id"] == "flux_dev_fp8_t2i"), None)
        if not av or not av["available"]:
            out["skipped"]["image"] = "the FLUX workflow is not ready on this PC"
        else:
            spec, client, times = get_workflow("flux_dev_fp8_t2i"), ComfyClient(runtime.comfyui_url()), []
            for i in range(2):                     # first = cold (models load), second = warm
                io.check()
                io.progress(0.2 + 0.3 * i, f"image {i + 1}/2")
                graph = spec.build({"prompt": "a calm mountain lake at dawn, soft light", "width": 576, "height": 1024, "steps": 12, "seed": 7})
                t0 = time.time()
                client.run(graph, timeout=1800, cancel=io.cancelled)
                times.append(round(time.time() - t0, 2))
            out["image"] = {"cold": times[0], "warm": times[1], "workflow": "flux_dev_fp8_t2i", "size": "576x1024", "steps": 12}
    from instai.providers.tts import MossTTS, PiperTTS

    for eng in (PiperTTS(), MossTTS()):
        ok, detail = eng.available()
        if not ok:
            out["skipped"][f"tts_{eng.id}"] = detail
            continue
        io.check()
        io.progress(0.7, f"speech with {eng.id}")
        try:
            r = eng.synthesize("سلام، این یک جملهٔ آزمایشی برای سنجش سرعت صدا روی این رایانه است.", io.out_dir / f"bench-{eng.id}.wav", language="fa", seed=1)
            out["tts"][eng.id] = {"seconds": round(r.render_seconds, 2), "audio_seconds": round(r.seconds, 2)}
        except Exception as e:  # noqa: BLE001
            out["skipped"][f"tts_{eng.id}"] = str(e)[:120]
    return out


_PCT = re.compile(r"(\d+(?:\.\d+)?)%")


def run_download(payload: dict, io: TaskIO) -> dict:
    """کارِ `download.pack`: بسته‌ها/موردهای مدل را روی همین رایانه (رایانهٔ کارگر) با همان دانلودرِ Download-Models می‌گیرد.

    `download.pack`: fetch model packages/items on THIS PC (the worker PC) with the same downloader as Download-Models.bat
    (resumable, verified). Stopping it (cancel, or the main PC's night window closing) kills the process; the next run continues from the
    partial files. payload: {packages: [ids], mirror}"""
    import subprocess
    import sys

    from instai.core import runtime as rt

    ids = [p for p in payload.get("packages", []) if isinstance(p, str) and re.fullmatch(r"[\w.:-]+", p)]
    if not ids:
        return {"installed": []}
    root = Path(__file__).resolve().parents[2]
    cmd = [sys.executable, str(root / "scripts" / "download_models.py"), "--only", ",".join(ids), "--yes"]
    io.progress(0.01, "starting the downloader")
    p = subprocess.Popen(cmd, cwd=str(root), stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, encoding="utf-8", errors="replace",
                         creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    tail: list[str] = []

    def reader():
        """خروجیِ دانلود را می‌خواند و پیشرفت را گزارش می‌کند."""
        for line in p.stdout:  # type: ignore[union-attr]
            line = line.rstrip()
            if not line:
                continue
            tail.append(line)
            del tail[:-30]
            m = _PCT.search(line)
            if m:
                io.progress(min(0.99, float(m.group(1)) / 100), line.strip()[:120])
    import threading

    t = threading.Thread(target=reader, daemon=True)
    t.start()
    try:
        while p.poll() is None:
            time.sleep(0.5)
            if io.cancelled():
                raise TaskCancelled()
    except BaseException:
        p.kill()
        raise
    finally:
        t.join(timeout=2)
    if p.returncode != 0:
        raise ProviderError("the download did not finish: " + " | ".join(tail[-3:])[:300], retryable=True, code="download_failed",
                            fa="دانلود روی این رایانه کامل نشد؛ دوباره امتحان کنید (ادامه از همان‌جا).")
    return {"installed": ids}


def run_remotion(payload: dict, io: TaskIO) -> dict:
    """یک کارِ `render.mjs` (ویدئو، تصویر یا اندازه‌گیریِ فریم‌ها) برای «سایتِ وصل‌شده» که خودش Node و مرورگر ندارد. مشخصات در `spec.json` ِ بسته است.

    Runs one Remotion job for the server: `out` (a file name) or a `qa` batch, whose pictures and results.json all go back flat."""
    from instai.jobs.context import JobContext
    from instai.jobs.handlers import remotion as rh
    from instai.remotion import toolchain

    st = toolchain.status()
    if not st["ready"]:
        raise ProviderError("Remotion is not installed on this PC", retryable=False, code="not_ready")
    spec, work = json.loads(io.input("spec.json").read_text(encoding="utf-8")), io.out_dir.parent / "remotion"
    if spec.get("out"):
        spec["out"] = str(io.out_dir / Path(spec["out"]).name)
    if spec.get("qa"):
        spec["qa"]["out_dir"] = str(io.out_dir)

    class Ctx:
        """همان چند تابعی از JobContext که `run_renderer` لازم دارد، وصل به همین کار."""

        run_cmd, check, progress, live = JobContext.run_cmd, staticmethod(io.check), staticmethod(io.progress), staticmethod(lambda **kw: _live(**kw))
        log = log_t = staticmethod(lambda *a, **kw: None)

    done = rh.run_renderer(Ctx(), st, spec, work=work, label=str(payload.get("label") or ""), base=0.0, timeout=int(payload.get("timeout") or 7200))
    shutil.rmtree(work, ignore_errors=True)
    return {"done": done, "files": [{"name": f.name, "kind": "file"} for f in sorted(io.out_dir.iterdir()) if f.is_file()]}


def run_text_chat(payload: dict, io: TaskIO) -> dict:
    """یک پرسش از مدلِ متنِ همین رایانه (Ollama). ورودی: `{model, messages, schema, temperature, max_tokens}`؛ خروجی: متن و نامِ مدل و شمارِ توکن‌ها."""
    import threading

    from instai.core import runtime
    from instai.providers.ollama import OllamaProvider

    provider, box, given_up = OllamaProvider(runtime.ollama_url(), str(payload.get("model") or "")), {}, threading.Event()
    messages = [{**m, "images": [base64.b64encode(io.input(n).read_bytes()).decode("ascii") for n in m["images"]]} if m.get("images") else m
                for m in payload.get("messages") or []]

    def ask() -> None:
        """در رشتهٔ جدا، تا لغو شدن منتظرِ پایانِ جواب نماند."""
        try:
            box["said"] = provider.generate(messages, schema=payload.get("schema"), temperature=float(payload.get("temperature") or 0.4),
                                            max_tokens=int(payload.get("max_tokens") or 4096), stop=given_up.is_set)
        except BaseException as e:  # noqa: BLE001 - در رشتهٔ اصلی بالا می‌رود
            box["error"] = e

    io.progress(0.05, "writing the text")
    t, t0 = threading.Thread(target=ask, daemon=True), time.time()
    t.start()
    while t.is_alive():
        t.join(0.5)
        if io.cancelled():
            given_up.set()          # تا اتصال بسته نشود مدل تا آخرِ جواب روی کارت می‌ماند و کارِ بعدی با آن قفل می‌شود (۱۴۰۵/۱۰/۰۹: ۲۵ دقیقه)
            t.join(5)
            raise TaskCancelled()
    if "error" in box:
        raise box["error"]
    said = box["said"]
    return {"text": said.text, "model": said.model, "seconds": round(said.seconds or time.time() - t0, 2), "prompt_tokens": said.prompt_tokens,
            "completion_tokens": said.completion_tokens, "tokens_per_second": said.tokens_per_second}


EXECUTORS: dict[str, Callable[[dict, TaskIO], dict]] = {"comfy.graph": run_comfy_graph, "voice.tts": run_voice_tts, "voice.hear": run_voice_hear, "voice.sfx": run_voice_sfx,
                                                         "voice.music": run_voice_music, "bench.node": run_bench_node, "download.pack": run_download,
                                                         "video.guard": run_video_guard,
                                                         "image.move": run_image_move, "image.action": run_image_action, "video.lipsync": run_video_lipsync, "text.chat": run_text_chat,
                                                             "remotion.run": run_remotion}


def run(kind: str, payload: dict, io: TaskIO) -> dict:
    """executor مناسبِ `kind` را پیدا و اجرا می‌کند؛ نوعِ ناشناخته ⇐ bad_task."""
    fn = EXECUTORS.get(kind)
    if fn is None:
        raise ProviderError(f"unknown task kind {kind}", retryable=False, code="bad_task")
    io.out_dir.mkdir(parents=True, exist_ok=True)
    return fn(payload, io)
