"""آداپتورهای گفتار (TTS): سرورِ MOSS-TTS (GPU)، Piper (CPU و آفلاین)، Pocket-TTS (دروازهٔ جعبه‌ابزارِ صدا) و Edge TTS (آنلاین) و `FakeTTS` برای آزمون. همه از رابطِ `TTSProvider.synthesize(text, out_path, ...)` پیروی می‌کنند؛ `get_tts(engine)` موتورِ مناسب را برمی‌گرداند و `tts_status()` وضعیتِ همه را برای صفحهٔ «مدل‌ها» می‌دهد. مجوزِ هر موتور در `LICENCE_INFO`.

Text-to-speech adapters: MOSS-TTS server (GPU), Piper (CPU, offline), Pocket-TTS (voice-kit gateway), Edge TTS (online)
and a fake engine for tests/demo.

MOSS server protocol adapted from Qasem processing-server/audio/_common.py + moss_tts_server.py
(GET /health, POST /run {text, reference, seed, out} -> {ok, seconds}). Pocket-TTS is spoken through the voice-kit gateway of
Qasem processing-server/agent.py (POST /api/voice/tts); Edge TTS through the `edge-tts` package.

Licences: every engine carries a `commercial` flag and a warning key. Pocket (non-commercial) and Edge (unofficial online endpoint)
are available because the owner asked for them, but they are NEVER chosen by `auto`, and the UI / QC report show the warning
wherever they are selected or used.
"""
from __future__ import annotations

import abc
import functools
import json
import math
import struct
import subprocess
import time
import wave
from dataclasses import dataclass, field
from pathlib import Path

import requests

from instai.core import runtime, settings_store
from instai.providers.base import ProviderError

WORDS_PER_SECOND = {"fa": 2.1, "en": 2.6}          # همان عددِ سنجیدهٔ `agents/storyboard_builder.py`

# engine -> licence facts. `commercial`: yes | unknown | no | n/a. `warning` is a key the UI maps to a text in fa/en.
LICENCE_INFO = {
    "moss": {"commercial": "yes", "badge": "Apache-2.0", "warning": None},
    "piper": {"commercial": "unknown", "badge": "MIT engine; voice licence varies", "warning": "piper_voice_licence"},
    "pocket": {"commercial": "no", "badge": "NON-COMMERCIAL (CC-BY-NC-4.0)", "warning": "pocket_noncommercial"},
    "edge": {"commercial": "no", "badge": "UNOFFICIAL ONLINE ENDPOINT", "warning": "edge_unofficial"},
    "fake": {"commercial": "n/a", "badge": "test audio", "warning": None},
}
WARNING_TEXT = {
    "pocket_noncommercial": {
        "en": "Pocket-TTS is licensed for NON-COMMERCIAL use only. Do not use it for content you publish commercially.",
        "fa": "Pocket-TTS فقط برای استفادهٔ غیرتجاری مجاز است. برای محتوایی که تجاری منتشر می‌کنید از آن استفاده نکنید."},
    "edge_unofficial": {
        "en": "Edge TTS is an unofficial online endpoint (needs internet) and is not licensed for commercial use.",
        "fa": "Edge TTS یک سرویس آنلاین غیررسمی است (اینترنت لازم دارد) و برای استفادهٔ تجاری مجاز نیست."},
    "piper_voice_licence": {
        "en": "Each Piper voice has its own licence: check the voice's model card before publishing commercially.",
        "fa": "هر صدای Piper مجوز خودش را دارد؛ پیش از انتشار تجاری، صفحهٔ مدلِ همان صدا را بررسی کنید."},
}
DEFAULT_VOICES = {
    "piper": {"fa": "fa_IR-gyro-medium", "en": "en_US-lessac-medium"},
    "edge": {"fa": "fa-IR-DilaraNeural", "en": "en-US-JennyNeural"},
    "moss": {"fa": "lora", "en": "lora"},
    "pocket": {"fa": "", "en": ""},
    "fake": {"fa": "fake", "en": "fake"},
}


ENGINE_NAMES = {"moss": "MOSS", "piper": "Piper", "pocket": "Pocket-TTS", "edge": "Edge", "fake": "صدای آزمایشی"}


def engine_name(engine_id: str) -> str:
    """نامِ خواندنیِ موتورِ صدا برای پیام‌ها (شناسهٔ خام به مشتری نشان داده نمی‌شود)."""
    return ENGINE_NAMES.get(engine_id, "موتورِ دیگر")


def licence_of(engine_id: str) -> dict:
    """`{engine, commercial, badge, warning, warning_text: ...}` مجوزِ یک موتورِ گفتار.

    {engine, commercial, badge, warning, warning_text: {en, fa}} for an engine id."""
    info = LICENCE_INFO.get(engine_id, {"commercial": "unknown", "badge": "unknown", "warning": None})
    key = info.get("warning")
    return {"engine": engine_id, **info, "warning_text": WARNING_TEXT.get(key) if key else None}


@dataclass
class TTSResult:
    """نتیجهٔ ساختِ گفتار: مسیر، مدت، موتور، صدا، نرخِ نمونه و زمانِ رندر."""

    path: Path
    seconds: float
    engine: str
    voice: str
    sample_rate: int
    render_seconds: float = 0.0
    words: list = field(default_factory=list)      # [{w, s, e}] word times in seconds from the start of the audio, when the engine reports them (captions use them; else estimated)

    @property
    def licence(self) -> dict:
        """اطلاعاتِ مجوزِ موتورِ ساخته‌کننده."""
        return licence_of(self.engine)


def estimate_seconds(text: str, language: str = "fa") -> float:
    """مدتِ تقریبیِ گفتارِ یک متن (تعدادِ کلمه ÷ کلمه در ثانیهٔ زبان + ۰٫۳)."""
    words = max(1, len(text.split()))
    return round(words / WORDS_PER_SECOND.get(language[:2], 2.5) + 0.3, 2)


def wav_duration(path: Path) -> float:
    """مدتِ یک فایلِ wav به ثانیه."""
    with wave.open(str(path), "rb") as w:
        return w.getnframes() / float(w.getframerate())


class TTSProvider(abc.ABC):
    """پایهٔ انتزاعیِ موتورِ گفتار (id، label، resource، licence)."""

    id = "base"
    label = ""
    resource = "cpu"
    licence = ""
    languages: tuple[str, ...] = ("fa", "en")
    online = False                   # needs the internet
    needs_reference = False          # speaks in the voice of a reference recording
    accepts_tone = False             # `synthesize(..., tone=...)` takes the engine's own tone parameters (see voicetone/plan.engine_params)

    def voices(self, language: str = "fa") -> list[dict]:
        """`[{id, label, gender, language}]` صداهایی که موتور همین حالا می‌تواند بخواند (تلاشِ بهترین؛ هرگز خطا نمی‌دهد).

        [{id, label, gender, language}] the engine can speak in right now (best effort, never raises)."""
        return []

    def licence_info(self) -> dict:
        """مجوزِ همین موتور (`licence_of(id)`)."""
        return licence_of(self.id)

    @abc.abstractmethod
    def available(self) -> tuple[bool, str]:
        """(آماده است؟، توضیح) را برمی‌گرداند."""
        ...

    @abc.abstractmethod
    def synthesize(self, text: str, out_path: Path, *, voice: str | None = None, language: str = "fa",
                   seed: int | None = None, reference: str | None = None, tone: dict | None = None) -> TTSResult:
        """متن را به گفتار تبدیل و در `out_path` می‌نویسد؛ `TTSResult` برمی‌گرداند. `tone` (اختیاری): پارامترهای بومیِ لحنِ همین موتور (فقط موتورهای `accepts_tone`).

        Turn text into speech in `out_path`. `tone` (optional): the engine's own tone parameters (only engines with `accepts_tone`)."""
        ...


class FakeTTS(TTSProvider):
    """صدای ساختگیِ گفتارمانند (انفجار برای هر واژه)؛ برای آزمون و حالتِ دمو.

    Speech-shaped synthetic audio (bursts per word); duration follows the reading speed. Pure Python, no models."""

    id, label, resource, licence = "fake", "Fake (آزمایشی)", "cpu", "n/a"
    accepts_tone = True
    last_tone: dict | None = None    # what the last call was given (tests read it)

    def available(self) -> tuple[bool, str]:
        """همیشه آماده (صدای ساختگی برای آزمون)."""
        return True, "synthetic audio for tests"

    def voices(self, language: str = "fa") -> list[dict]:
        """یک صدای ساختگی."""
        return [{"id": "fake", "label": "Fake", "gender": "", "language": language}]

    def synthesize(self, text, out_path, *, voice=None, language="fa", seed=None, reference=None, tone=None) -> TTSResult:
        """بوقِ ساختگی به‌اندازهٔ مدتِ تخمینی می‌نویسد؛ `tone` فقط ثبت می‌شود (موتورِ ساختگی لحن ندارد)."""
        FakeTTS.last_tone = tone
        t0 = time.time()
        rate = 24000
        words = max(1, len(text.split()))
        dur = estimate_seconds(text, language)
        n = int(dur * rate)
        per_word = n / words
        frames = bytearray()
        for i in range(n):
            w_pos = (i % per_word) / per_word
            env = math.sin(math.pi * min(1.0, w_pos / 0.85)) if w_pos < 0.85 else 0.0
            f = 140 + 40 * ((i // int(per_word)) % 5)
            v = 0.28 * env * math.sin(2 * math.pi * f * i / rate) + 0.08 * env * math.sin(2 * math.pi * f * 2.7 * i / rate)
            frames += struct.pack("<h", int(max(-1, min(1, v)) * 32767))
        out_path.parent.mkdir(parents=True, exist_ok=True)
        with wave.open(str(out_path), "wb") as w:
            w.setnchannels(1)
            w.setsampwidth(2)
            w.setframerate(rate)
            w.writeframes(bytes(frames))
        return TTSResult(out_path, n / rate, self.id, voice or "fake", rate, time.time() - t0)


class PiperTTS(TTSProvider):
    """موتورِ Piper (آفلاین، CPU): فایلِ اجراییِ piper و مدلِ .onnx هر صدا لازم است."""

    id, label, resource, licence = "piper", "Piper (آفلاین، CPU)", "cpu", "MIT (engine); each voice has its own licence - see docs/MODELS.md"
    accepts_tone = True

    def __init__(self, voice: str | None = None):
        """صدای پیش‌فرض را از تنظیم `piper_voice` می‌گیرد."""
        self.voice = voice or str(settings_store.effective("piper_voice"))

    @staticmethod
    def _folders() -> list[Path]:
        """اول صداهای خودِ InstAI، بعد پوشه‌های صدایی که کشفِ مدل‌ها پیدا کرده (کیتِ صدای NMarketing).

        InstAI's own voices first, then the voice folders model discovery found (NMarketing's voice kit)."""
        out = [runtime.models_root() / "piper"]
        try:
            from instai.core import model_status

            out += [Path(d) for d in model_status.piper().get("voice_dirs") or []]
        except Exception:  # noqa: BLE001
            pass
        return out

    def _model(self, voice: str) -> Path:
        """مسیرِ مدلِ .onnx یک صدا را در پوشه‌های جست‌وجو پیدا می‌کند (پیش‌فرض models/piper)."""
        for folder in self._folders():
            p = folder / f"{voice}.onnx"
            if p.exists():
                return p
        return runtime.models_root() / "piper" / f"{voice}.onnx"

    def voices(self, language: str = "fa") -> list[dict]:
        """صداهای نصب‌شده (هر .onnx که فایلِ .onnx.json دارد)."""
        out, seen = [], set()
        for folder in self._folders():
            for f in sorted(folder.glob("*.onnx")) if folder.is_dir() else []:
                if not f.with_suffix(".onnx.json").exists() or f.stem in seen:
                    continue
                lang = f.stem.split("_")[0].lower()
                if language and lang != language[:2].lower():
                    continue
                seen.add(f.stem)
                out.append({"id": f.stem, "label": f.stem, "gender": "", "language": lang})
        return out

    def available(self) -> tuple[bool, str]:
        """وجودِ piper.exe و مدلِ صدا را می‌سنجد؛ توضیحِ کمبود را برمی‌گرداند."""
        exe = runtime.find_tool("piper")
        if not exe:
            return False, "piper.exe not found (tools\\piper)"
        m = self._model(self.voice)
        if not m.exists() or not m.with_suffix(".onnx.json").exists():
            return False, f"voice {self.voice} is not downloaded (models\\piper)"
        return True, f"{exe} / {self.voice}"

    def synthesize(self, text, out_path, *, voice=None, language="fa", seed=None, reference=None, tone=None) -> TTSResult:
        """piper را با متن اجرا می‌کند و wav می‌گیرد؛ `tone` (length_scale، noise_scale، noise_w) به‌صورتِ پرچمِ خودِ piper می‌رود؛ نبودن یا خطا ⇐ ProviderError با پیام فارسی."""
        voice = voice or self.voice
        ok, detail = self.available() if voice == self.voice else (True, "")
        exe = runtime.find_tool("piper")
        if not ok or not exe:
            raise ProviderError(f"Piper unavailable: {detail}", retryable=False, fa="Piper (گویندگیِ پشتیبان) آماده نیست؛ از صفحهٔ «مدل‌ها» نصبش کنید.")
        out_path.parent.mkdir(parents=True, exist_ok=True)
        t0 = time.time()
        try:
            cmd = [exe, "--model", str(self._model(voice)), "--output_file", str(out_path)]
            for flag in ("length_scale", "noise_scale", "noise_w"):          # Piper's own tone knobs (speed and variation)
                if tone and tone.get(flag) is not None:
                    cmd += [f"--{flag}", str(tone[flag])]
            p = subprocess.run(cmd, input=text.encode("utf-8"),
                               capture_output=True, timeout=300, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        except (OSError, subprocess.SubprocessError) as e:
            raise ProviderError(f"Piper failed: {e}", fa="Piper نتوانست صدا بسازد.") from e
        if p.returncode != 0 or not out_path.exists():
            raise ProviderError("Piper failed: " + p.stderr.decode("utf-8", "replace")[-200:], fa="Piper نتوانست صدا بسازد.")
        w = wave.open(str(out_path), "rb")
        rate = w.getframerate()
        w.close()
        return TTSResult(out_path, wav_duration(out_path), self.id, voice, rate, time.time() - t0)


#: کلیپِ مرجعِ صداهای آمادهٔ MOSS، کنارِ همین کد؛ فقط مجوزهای آزاد (CC0 و MIT). «lora» مرجعِ خودِ مدل است و فایلش پیشِ مدل می‌ماند
VOICE_DIR = Path(__file__).parent / "voices"


@functools.lru_cache(maxsize=1)
def moss_presets() -> dict[str, dict]:
    """صداهای آماده‌ای که MOSS بی ضبطِ تازه با آن‌ها حرف می‌زند: شناسه ⇐ {name، gender، file، note، license}. همان صداهای NM (`services/audio/node_audio.py`)؛ نمونه‌های غیرتجاریِ Pocket نیامده‌اند."""
    try:
        return {r["id"]: r for r in json.loads((VOICE_DIR / "voices.json").read_text(encoding="utf-8"))}
    except (OSError, ValueError):
        return {}


def voice_of_engine(engine: str, voice: str | None) -> str | None:
    """نامِ صدا برای همین موتور: «آرش» و «مانا» فقط در MOSS هستند؛ موتورِ دیگر (Piperِ پشتیبان) صدای خودش را می‌گوید به‌جای خطا."""
    return None if voice in moss_presets() and engine != "moss" else voice


class MossTTS(TTSProvider):
    """موتورِ MOSS-TTS با LoRAِ فارسی (GPU) از طریقِ سرور؛ به یک فایلِ صدای مرجع نیاز دارد."""

    id, label, resource, licence = "moss", "MOSS-TTS + LoRA فارسی (GPU)", "gpu", "Apache-2.0 (per Qasem manifest); verify - docs/MODELS.md"

    needs_reference = True
    accepts_tone = True

    def __init__(self, url: str | None = None):
        """آدرسِ سرور را از تنظیم می‌گیرد؛ اگر تنظیم نشده InstAI سرورِ خودش را در لحظهٔ نیاز اجرا می‌کند (`managed`)."""
        from instai.providers.audio import services

        configured = url or runtime.moss_tts_url()
        self.managed = not configured          # no URL set: InstAI runs its own copy of the server on demand
        self.url = (configured or services.service_url("moss")).rstrip("/")

    def voices(self, language: str = "fa") -> list[dict]:
        """صدای خودِ مدل («نسیم») و برای فارسی شش صدای آمادهٔ زن و مرد (`moss_presets`)."""
        rows = [{"id": "lora", "label": "نسیم (زن، طبیعی)" if language[:2] == "fa" else "Persian LoRA default voice", "gender": "female", "language": language}]
        if language[:2] == "fa":
            rows += [{"id": r["id"], "label": f"{r['name']} ({'زن' if r['gender'] == 'female' else 'مرد'}، {r['note']})", "gender": r["gender"], "language": "fa"} for r in moss_presets().values()]
        return rows

    def preset_reference(self, voice: str | None) -> str | None:
        """مسیرِ کلیپِ مرجعِ یک صدای آماده («arash»)؛ شناسهٔ ناشناس یا فایلِ گم‌شده ⇐ None و صدای خودِ مدل."""
        row = moss_presets().get(voice or "")
        path = VOICE_DIR / row["file"] if row else None
        return str(path) if path and path.is_file() else None

    def person_strength(self, voice: str | None, reference: str | None, take: int | None = None) -> float | None:
        """قدرتِ لایهٔ فارسی برای این صدا در برداشتِ چندم (`voicetone.hear.person_strength`)؛ None = صدای خودِ لایه («نسیم»/«مانا») است و سرور خودش انتخاب می‌کند.

        The Persian layer was trained on one voice; every other person starts with less of it, so the clone keeps sounding like that person."""
        from instai.voicetone import hear

        own = voice in (None, "", "lora", "mana") or (moss_presets().get(voice or "") is None and not str(voice).startswith("ref:"))
        return None if own and not reference else hear.person_strength(take)

    def available(self) -> tuple[bool, str]:
        """سرور را با `/health` می‌سنجد؛ آماده، یا نصب‌شده و در لحظهٔ نیاز روشن می‌شود، یا راهنمای نصب. «سایتِ وصل‌شده» از سیستمِ پردازش می‌پرسد."""
        from instai.core import lightmode

        if lightmode.is_connected():
            from instai.gpu import compute

            ok = compute.paired_can("voice:moss")
            return ok, "on the processing PC" if ok else "no paired processing PC has MOSS-TTS"
        try:
            j = requests.get(self.url + "/health", timeout=2).json()
            if j.get("status") == "ready":
                return True, "status=ready"
            detail = f"status={j.get('status')}"
        except Exception as e:  # noqa: BLE001
            detail = type(e).__name__
        if self.managed:
            from instai.providers.audio import services

            if services.installed("moss"):
                return True, "installed; started on demand"
            return False, "MOSS-TTS is not installed (Download-Models.bat --only moss-tts) and no server URL is set"
        return False, detail

    def default_reference(self) -> str | None:
        """مسیرِ صدای مرجعِ پیش‌فرضِ LoRA فارسی (`moss-tts/persian-lora/ref.wav`) یا None."""
        from instai.providers.audio import services

        for base in (Path(services.paths("moss")["models_dir"]), runtime.models_root()):
            p = base / "moss-tts" / "persian-lora" / "ref.wav"
            if p.exists():
                return str(p)
        return None

    def synthesize(self, text, out_path, *, voice=None, language="fa", seed=None, reference=None, tone=None) -> TTSResult:
        """متن و صدای مرجع را به سرورِ MOSS می‌فرستد (و `temperature` از `tone` برای تنوعِ لحن) (و در صورتِ نیاز سرور را روشن می‌کند) و wav می‌گیرد؛ بدونِ مرجع ⇐ خطا."""
        ref = reference or (voice[4:] if voice and voice.startswith("ref:") else None) or self.preset_reference(voice) or self.default_reference()
        if not ref:
            raise ProviderError("MOSS-TTS needs a reference voice file", retryable=False, fa="MOSS-TTS یک فایلِ صدای نمونه می‌خواهد؛ در «آزمایشگاه تولید ← صداها» یکی اضافه کنید.")
        out_path.parent.mkdir(parents=True, exist_ok=True)
        if self.managed:
            from instai.providers.audio import services

            services.MANAGER.ensure_ready("moss")
        t0 = time.time()
        try:
            body = {"text": text, "reference": ref, "seed": seed, "out": str(out_path)}
            if tone and tone.get("temperature") is not None:
                body["temperature"] = float(tone["temperature"])         # the server reads it (moss_tts_server.run); an older server ignores it
            strength = (tone or {}).get("strength") or self.person_strength(voice, reference)      # the listening loop asks per take (executors.run_voice_tts)
            if strength is not None:
                body["strength"] = float(strength)
            r = requests.post(self.url + "/run", json=body, timeout=900)
            r.raise_for_status()
            j = r.json()
        except requests.RequestException as e:
            raise ProviderError(f"MOSS-TTS request failed: {type(e).__name__}", fa="سرورِ MOSS-TTS پاسخ نداد؛ کمی بعد دوباره امتحان می‌شود.") from e
        if not j.get("ok") or not out_path.exists():
            raise ProviderError("MOSS-TTS returned no audio", fa="MOSS-TTS صدایی برنگرداند.")
        return TTSResult(out_path, wav_duration(out_path), self.id, voice or "persian-lora", int(j.get("sample_rate") or 24000), time.time() - t0)


class PocketTTS(TTSProvider):
    """Pocket-TTS از راهِ دروازهٔ voice-kit (`POST /api/voice/tts`).

    Pocket-TTS through the voice-kit gateway (POST /api/voice/tts). NON-COMMERCIAL licence: see LICENCE_INFO."""

    id, label, resource, licence = "pocket", "Pocket-TTS (فقط غیرتجاری)", "cpu", "CC-BY-NC-4.0 - NON-COMMERCIAL"
    languages = ("fa",)

    def __init__(self, url: str | None = None):
        """آدرسِ دروازهٔ Pocket-TTS را از تنظیمات می‌گیرد."""
        self.url = (url or runtime.pocket_url()).rstrip("/")

    def _engines(self) -> dict:
        """فهرستِ موتورهای دروازه (`/api/voice/engines`)."""
        r = requests.get(self.url + "/api/voice/engines", timeout=3)
        r.raise_for_status()
        return r.json()

    def available(self) -> tuple[bool, str]:
        """دروازه روشن است و مدلِ Pocket-TTS دارد؟"""
        if not self.url:
            return False, "Pocket-TTS gateway URL not set (Settings)"
        try:
            j = self._engines()
        except Exception as e:  # noqa: BLE001
            return False, type(e).__name__
        ok = any(isinstance(x, dict) and x.get("id") == "pocket" and x.get("available") for x in j.get("engines") or [])
        return ok, "gateway up" if ok else "gateway up but the Pocket-TTS model is missing"

    def voices(self, language: str = "fa") -> list[dict]:
        """صداهای دروازه (`/api/voice/voices`)؛ خطا ⇐ []."""
        try:
            r = requests.get(self.url + "/api/voice/voices", timeout=3)
            rows = r.json() if r.status_code == 200 else []
        except Exception:  # noqa: BLE001
            rows = []
        rows = rows.get("voices", rows) if isinstance(rows, dict) else rows
        return [{"id": str(v.get("id")), "label": v.get("name") or str(v.get("id")), "gender": v.get("gender") or "", "language": "fa"}
                for v in rows if isinstance(v, dict) and v.get("id")]

    def synthesize(self, text, out_path, *, voice=None, language="fa", seed=None, reference=None, tone=None) -> TTSResult:
        """متن (و صدا/seed) را به دروازه می‌فرستد؛ لحن را نمی‌شناسد (`tone` نادیده گرفته می‌شود) و wav را می‌گیرد؛ ناپاسخ ⇐ ProviderError."""
        body = {"text": text}
        if voice:
            body["voice"] = voice
        if seed is not None:
            body["seed"] = str(seed)
        t0 = time.time()
        try:
            r = requests.post(self.url + "/api/voice/tts", json=body, timeout=900)
        except requests.RequestException as e:
            raise ProviderError(f"Pocket-TTS gateway not reachable: {type(e).__name__}", fa="دروازهٔ Pocket-TTS در دسترس نیست؛ نشانی‌اش را در «تنظیمات» بررسی کنید.") from e
        if r.status_code != 200 or len(r.content) < 64:
            raise ProviderError(f"Pocket-TTS failed (HTTP {r.status_code}): {r.text[:160]}", retryable=r.status_code >= 500, fa="Pocket-TTS صدا نساخت.")
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_bytes(r.content)
        w = wave.open(str(out_path), "rb")
        rate = w.getframerate()
        w.close()
        return TTSResult(out_path, wav_duration(out_path), self.id, voice or "pocket", rate, time.time() - t0)


EDGE_VOICES = {
    "fa": [("fa-IR-DilaraNeural", "Dilara", "female"), ("fa-IR-FaridNeural", "Farid", "male")],
    "en": [("en-US-JennyNeural", "Jenny", "female"), ("en-US-GuyNeural", "Guy", "male"),
           ("en-GB-SoniaNeural", "Sonia", "female"), ("en-GB-RyanNeural", "Ryan", "male")],
}


class EdgeTTS(TTSProvider):
    """صداهای عصبیِ Microsoft Edge از راهِ بستهٔ `edge-tts` (آنلاین، نشانیِ غیررسمی).

    Microsoft Edge neural voices through the `edge-tts` package (online, unofficial endpoint). Not for commercial use."""

    id, label, resource, licence = "edge", "Edge TTS (آنلاین، غیررسمی)", "net", "unofficial online endpoint - not licensed for commercial use"
    online = True
    accepts_tone = True

    def available(self) -> tuple[bool, str]:
        """آماده اگر بستهٔ `edge-tts` نصب است (به اینترنت نیاز دارد)."""
        try:
            import edge_tts  # noqa: F401
        except ImportError:
            return False, "the edge-tts package is not installed (pip install edge-tts)"
        return True, "edge-tts installed (needs internet)"

    def voices(self, language: str = "fa") -> list[dict]:
        """صداهای از پیش‌تعریف‌شدهٔ هر زبان (`EDGE_VOICES`)."""
        return [{"id": v, "label": n, "gender": g, "language": language[:2]} for v, n, g in EDGE_VOICES.get(language[:2], [])]

    def synthesize(self, text, out_path, *, voice=None, language="fa", seed=None, reference=None, tone=None) -> TTSResult:
        """با edge-tts (و rate/pitch/volume از `tone`) یک mp3 می‌سازد و با ffmpeg به wav (۲۴ کیلوهرتز، تک‌کاناله) تبدیل می‌کند؛ نبودنِ بسته ⇐ خطای not_ready."""
        import asyncio
        import shutil
        import tempfile

        try:
            import edge_tts
        except ImportError as e:
            raise ProviderError("edge-tts is not installed", retryable=False, code="not_ready", fa="بستهٔ Edge TTS روی این رایانه نصب نیست.") from e
        from instai.render import ffmpeg

        voice = voice or DEFAULT_VOICES["edge"].get(language[:2], DEFAULT_VOICES["edge"]["fa"])
        out_path.parent.mkdir(parents=True, exist_ok=True)
        mp3 = Path(tempfile.mkdtemp(prefix="edge-")) / "edge.mp3"
        t0 = time.time()
        try:
            extra = {k: tone[k] for k in ("rate", "pitch", "volume") if tone and tone.get(k)}      # Edge's own prosody (SSML rate / pitch / volume)
            asyncio.run(edge_tts.Communicate(text, voice, **extra).save(str(mp3)))
        except Exception as e:  # noqa: BLE001 - network, endpoint changes, unknown voice
            raise ProviderError(f"Edge TTS failed ({type(e).__name__}: {str(e)[:120]}); it is an unofficial online service", fa="Edge TTS (سرویسِ آنلاینِ غیررسمی) جواب نداد؛ اینترنت را بررسی کنید.") from e
        if not mp3.exists() or mp3.stat().st_size < 64:
            raise ProviderError("Edge TTS returned no audio", fa="Edge TTS صدایی برنگرداند.")
        ffmpeg.run(["-i", str(mp3), "-ar", "24000", "-ac", "1", "-c:a", "pcm_s16le", str(out_path)])
        shutil.rmtree(mp3.parent, ignore_errors=True)
        return TTSResult(out_path, wav_duration(out_path), self.id, voice, 24000, time.time() - t0)


ENGINE_IDS = ("moss", "piper", "pocket", "edge", "fake")


def get_tts(engine: str | None = None) -> TTSProvider:
    """موتورِ گفتارِ انتخاب‌شده (تنظیم `tts_engine`) را می‌سازد؛ در حالتِ «auto» فقط موتورهای با مجوزِ تجاریِ آزاد (MOSS، بعد Piper) را اگر آماده
    باشند برمی‌دارد (Pocket و Edge هرگز خودکار انتخاب نمی‌شوند)؛ هیچ‌کدام آماده نبود ⇐ ProviderError not_ready.
    """
    engine = engine or str(settings_store.effective("tts_engine") or "auto")
    if engine == "fake":
        return FakeTTS()
    if engine == "piper":
        return PiperTTS()
    if engine == "moss":
        return MossTTS()
    if engine == "pocket":
        return PocketTTS()
    if engine == "edge":
        return EdgeTTS()
    # auto: only engines licensed for commercial use; Pocket and Edge are never picked automatically
    for cand in (MossTTS(), PiperTTS()):
        if cand.available()[0]:
            return cand
    raise ProviderError("No speech engine is ready (start the MOSS-TTS server or install a Piper voice)", retryable=False,
                        fa="هیچ موتورِ گویندگی آماده نیست؛ در صفحهٔ «سیستم» دکمهٔ «نصب» را برای MOSS-TTS یا Piper بزنید.",
                        code="not_ready")


def all_engines() -> list[TTSProvider]:
    """نمونهٔ همهٔ موتورها (MOSS، Piper، Pocket، Edge)."""
    return [MossTTS(), PiperTTS(), PocketTTS(), EdgeTTS()]


# what the owner is told when an engine is missing, and the button that fixes it (the same installer as the Models page); `tech` keeps the
# command line / English text for the «اطلاعات فنی» view
STATUS_HINTS = {
    "piper": ("برای گویندگیِ پشتیبان (بدونِ اینترنت) Piper را نصب کنید.", {"package": "piper"}, "Download-Models.bat --only piper"),
    "moss": ("برای بهترین گویندگیِ فارسی MOSS-TTS را نصب کنید؛ سرورش هنگامِ نیاز خودکار روشن می‌شود.", {"package": "moss-tts"}, "Download-Models.bat --only moss-tts"),
    "pocket": ("Pocket-TTS از دروازهٔ جعبه‌ابزارِ صدا گفتار می‌دهد (نشانیِ آن را در «تنظیمات» بنویسید)؛ فقط برای کارِ غیرتجاری.", None, "Settings > Pocket URL"),
    "edge": ("Edge TTS سرویسِ آنلاینِ غیررسمی و غیرتجاری است؛ پیش‌فرض نصب نمی‌شود و اینترنت می‌خواهد.", None, "pip install edge-tts"),
}


def detail_fa(ok: bool, detail: str) -> str:
    """وضعِ یک‌خطیِ یک موتور به فارسی (متنِ انگلیسیِ برگشتی از `available()` در `tech` می‌ماند).

    The one-line state of an engine in Persian (the English text `available()` returns stays in `tech`)."""
    from instai.core.fa_catalog_data import SERVICE

    if detail in SERVICE:
        return SERVICE[detail]
    if detail.startswith("voice ") and "is not downloaded" in detail:
        return "صدای پیش‌فرض دانلود نشده است"
    return "آماده است" if ok else "در دسترس نیست"


def tts_status() -> list[dict]:
    """وضعیتِ هر موتور (آماده، توضیح، مجوز، راه‌حل) را برای صفحهٔ «مدل‌ها» می‌سازد."""
    out = []
    for p in all_engines():
        ok, detail = p.available()
        lic = p.licence_info()
        hint, action, tech_hint = STATUS_HINTS.get(p.id, ("", None, ""))
        out.append({"id": f"tts_{p.id}", "label": p.label, "status": "ok" if ok else "missing", "detail": detail_fa(ok, detail),
                    "data": {"engine": p.id, "resource": p.resource, "licence": p.licence, "commercial": lic["commercial"],
                             "warning": lic["warning"], "online": p.online}, "hint": "" if ok else hint, "action": None if ok else action,
                    "tech": "" if ok and not tech_hint else " | ".join(x for x in (detail, "" if ok else tech_hint) if x)})
    return out
