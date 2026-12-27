r"""سرورِ MOSS-SoundEffect (افکت و فضای صوتی) با همان پروتکلِ `/health` + `/run`. برگرفته از Qasem.

Adapted from Qasem: processing-server/audio/moss_sfx_server.py (same /health + /run protocol as the NMarketing agent).
InstAI runs these from its own folder: `--home` is the InstAI root (models/ and vendor/ live there).

Ambience and sound effects: MOSS-SoundEffect v2.0 (DiT + DAC + Qwen3 text encoder, Apache-2.0).

Run by agent.py inside venvs\moss-sfx (Download-Models.bat makes it):

    venvs\moss-sfx\Scripts\python.exe audio\moss_sfx_server.py --port 5641 [--fake]

POST /run {"prompt": English description, "seconds": 0.5-30, "out": <wav path>, "steps"?, "cfg_scale"?, "seed"?}
-> {"ok", "seconds", "sample_rate"}   (48 kHz mono)

On Windows torch.compile / Triton are not available, so TorchDynamo is switched off (the model card's own advice).
The DAC VAE checkpoint is a pickled model object from a pinned, sha256-verified file: PyTorch >= 2.6 needs
TORCH_FORCE_NO_WEIGHTS_ONLY_LOAD for that.
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from _common import Worker, WorkerError, fake_tone, serve, write_wav  # noqa: E402

MAX_SECONDS = 30.0
#: ثانیه‌هایی که بیشتر از مدتِ خواسته‌شده رمزگشایی می‌شود تا انتهای صدا تمیز باشد (میدانِ دیدِ رمزگشا)
DECODE_MARGIN_S = 1.0
#: با کمتر از این حافظه (مگابایت)، سه بخشِ مدل با هم روی کارت جا نمی‌شوند
KEEP_ALL_MB = 20000


#: بلندیِ هدف (RMS بخشِ شنیدنی) و سقفِ قله، به دسی‌بل
LEVEL_DB, PEAK_DB = -20.0, -1.5
#: پایین‌تر از قله به این اندازه (دسی‌بل) سکوت حساب می‌شود؛ این‌قدر ثانیه پس از پایانِ صدا می‌ماند
SILENT_DB, TAIL_S = 50.0, 0.12


def finish_sound(np, wav, rate):
    """صدای آمادهٔ مصرف: سکوتِ آغاز و پایان بریده، پایان نرم، بلندی یکدست. ورودی: numpy، wav (نمونه × کانال، −۱..۱)، نرخ؛ خروجی: wav.

    چرا: «گذارِ نرم»ِ ۲ ثانیه‌ای ۰٫۷ ثانیه صدا و ۱٫۳ ثانیه سکوت داشت، و صدای آبپاش آن‌قدر آرام بود که زیرِ گوینده شنیده نمی‌شد."""
    env = np.abs(wav).max(axis=1)
    peak = float(env.max()) if len(env) else 0.0
    if peak < 1e-4:
        return wav                                      # هیچ صدایی نیست: دست نمی‌خورد تا خطا دیده شود
    loud = np.flatnonzero(env > peak * 10 ** (-SILENT_DB / 20))
    first, last = max(0, int(loud[0] - 0.02 * rate)), min(len(wav), int(loud[-1] + TAIL_S * rate) + 1)
    cut = last < len(wav)
    wav = np.array(wav[first:last], dtype="float32")
    if cut:
        n = min(len(wav), int(TAIL_S * rate))
        wav[-n:] *= np.linspace(1.0, 0.0, n, dtype="float32")[:, None]
    step = max(1, int(0.05 * rate))
    power = np.array([float((wav[i:i + step] ** 2).mean()) for i in range(0, len(wav), step)])
    heard = power[power > power.max() * 1e-3]           # بلندی فقط از بخشِ شنیدنی
    gain = min(10 ** (LEVEL_DB / 20) / float(np.sqrt(heard.mean())), 10 ** (PEAK_DB / 20) / float(np.abs(wav).max()))
    return wav * min(max(gain, 0.25), 8.0)


def lean_vram(engine, torch, seconds_of):
    """کم‌حافظه کردنِ مدل: رمزگذارِ متن (۳٫۹ گیگ) و رمزگشای صدا (۱٫۴ گیگ) فقط هنگامِ کارِ خودشان روی کارت می‌آیند.

    ورودی: engine (WanAudioPipeline)، torch، seconds_of (تابعی که مدتِ خواسته‌شدهٔ همین درخواست را می‌دهد).
    چرا: هر سه بخش با هم ۱۰٫۷ گیگ‌اند؛ روی کارتِ ۱۲ گیگی (RTX 3060) حافظه سرریز می‌شد و ساختِ ۶ ثانیه صدا ۲۰ دقیقه طول می‌کشید.
    موتورِ مدل خودش پیش از هر مرحله load_models_to_device را با نامِ بخشِ لازم صدا می‌زند؛ همان را با این رفتار عوض می‌کنیم:
    «text_encoder» ⇐ فقط متن؛ «dit» ⇐ فقط شبکهٔ اصلی؛ «vae» ⇐ فقط رمزگشا. شبکهٔ اصلی روی کارت می‌ماند و جابه‌جا نمی‌شود.
    رمزگشایی هم به مدتِ خواسته‌شده (+ DECODE_MARGIN_S) محدود می‌شود: مدل همیشه ۳۰ ثانیه می‌سازد ولی بقیه‌اش دور ریخته می‌شد."""
    movable = ("text_encoder", "vae")

    def place(names=()):
        names = tuple(names or ())
        for name in movable:                              # اول جا باز می‌شود، بعد بخشِ لازم می‌آید
            if name not in names:
                getattr(engine, name).to("cpu")
        torch.cuda.empty_cache()
        for name in movable:
            if name in names:
                getattr(engine, name).to("cuda")

    decode = engine.vae.decode

    def decode_wanted(z, *a, **k):
        rate = float(getattr(engine.vae, "sample_rate", 0) or 48000)
        keep = int((seconds_of() + DECODE_MARGIN_S) * rate / engine.vae.hop_length) + 1
        return decode(z[..., :keep], *a, **k)

    engine.load_models_to_device = place
    engine.vae.decode = decode_wanted
    place()
    return place


class MossSFX(Worker):
    """کارگرِ افکتِ صوتی با مدلِ MOSS-SoundEffect."""

    name = "moss-sfx"

    def load(self, args):
        """مدل را از پوشهٔ models/vendor بار می‌کند."""
        os.environ.setdefault("TORCHDYNAMO_DISABLE", "1")
        os.environ.setdefault("TORCH_FORCE_NO_WEIGHTS_ONLY_LOAD", "1")
        import soundfile as sf
        import torch

        repo = os.path.join(args.vendor_dir, "MOSS-TTS")
        model_dir = os.path.join(args.models_dir, "moss-sfx", "MOSS-SoundEffect-v2.0")
        for p in (os.path.join(repo, "moss_soundeffect_v2"), model_dir):
            if not os.path.isdir(p):
                raise RuntimeError("missing %s - run Download-Models.bat" % p)
        sys.path.insert(0, repo)
        from moss_soundeffect_v2 import MossSoundEffectPipeline

        cuda = torch.cuda.is_available()
        self.pipe = MossSoundEffectPipeline.from_pretrained(model_dir, torch_dtype=torch.bfloat16,
                                                            device="cuda" if cuda else "cpu")
        self.torch, self.sf = torch, sf
        self.device = "cuda bfloat16" if cuda else "cpu"
        self.seconds = MAX_SECONDS                     # مدتِ درخواستِ در حالِ ساخت (lean_vram از همین می‌خواند)
        if cuda and torch.cuda.get_device_properties(0).total_memory / 1048576 < KEEP_ALL_MB:
            lean_vram(self.pipe.engine, torch, lambda: self.seconds)
            self.device = "cuda bfloat16 (low memory)"

    @staticmethod
    def _params(body):
        """پرامپت و مدتِ (محدودشده) را از بدنه می‌خواند (پرامپتِ خالی ⇐ خطا)."""
        prompt = str(body.get("prompt") or "").strip()
        if not prompt:
            raise WorkerError("prompt is empty", 400)
        try:
            seconds = round(float(body.get("seconds") or 10.0), 1)
        except (TypeError, ValueError):
            raise WorkerError("seconds must be a number", 400)
        if not 0.5 <= seconds <= MAX_SECONDS:
            raise WorkerError("seconds must be between 0.5 and %g" % MAX_SECONDS, 400)
        return prompt, seconds

    def run(self, body):
        """صدا را با مدل می‌سازد و مسیرِ wav را برمی‌گرداند."""
        prompt, seconds = self._params(body)
        self.seconds = seconds
        seed = int(body.get("seed") or 0)
        with self.torch.inference_mode():
            audio = self.pipe(prompt=prompt, seconds=seconds, num_inference_steps=int(body.get("steps") or 100),
                              cfg_scale=float(body.get("cfg_scale") or 4.0), sigma_shift=float(body.get("sigma_shift") or 5.0),
                              seed=seed, negative_prompt=str(body.get("negative_prompt") or ""))
        import numpy as np

        wav = finish_sound(np, audio[0].detach().float().cpu().clamp(-1, 1).numpy().T, self.pipe.sample_rate)          # (T, C)
        seconds = round(len(wav) / float(self.pipe.sample_rate), 2)
        out = body["out"]
        os.makedirs(os.path.dirname(os.path.abspath(out)), exist_ok=True)
        self.sf.write(out, wav, self.pipe.sample_rate, subtype="PCM_16")
        if self.device.startswith("cuda"):
            self.torch.cuda.empty_cache()
        return {"ok": True, "seconds": seconds, "sample_rate": self.pipe.sample_rate, "seed": seed}

    def fake_run(self, body):
        """صدای ساختگی با همان مدت."""
        _prompt, seconds = self._params(body)
        write_wav(body["out"], fake_tone(seconds, 16000, 440.0), 16000)
        return {"ok": True, "seconds": seconds, "sample_rate": 16000, "fake": True}


if __name__ == "__main__":
    serve(MossSFX, 5641)
