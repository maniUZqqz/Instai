"""مدلِ صدای محیط روی کارتِ ۱۲ گیگی: هر بخش فقط هنگامِ کارِ خودش روی کارت است و فقط مدتِ خواسته‌شده رمزگشایی می‌شود.

Run: python -m pytest tests/test_sfx_low_memory.py
"""
import os
import sys
import types
import unittest

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(HERE, "instai", "voice_servers"))
import moss_sfx_server as sfx  # noqa: E402


class Part:
    """یک بخشِ ساختگیِ مدل که جایش (cuda یا cpu) را به یاد می‌آورد."""

    def __init__(self, log, name):
        self.log, self.name, self.where = log, name, "cuda"

    def to(self, device):
        self.where = device
        self.log.append((self.name, device))
        return self


class Latent:
    """نهفتهٔ ساختگی: فقط درازای آخرین بُعد را نگه می‌دارد."""

    def __init__(self, n):
        self.n = n

    def __getitem__(self, key):
        return Latent(min(self.n, key[-1].stop))


class LeanTests(unittest.TestCase):
    def setUp(self):
        self.log = []
        self.engine = types.SimpleNamespace(text_encoder=Part(self.log, "text"), vae=Part(self.log, "vae"), dit=Part(self.log, "dit"))
        self.engine.vae.sample_rate, self.engine.vae.hop_length = 48000, 960          # ۵۰ گام در ثانیه
        self.engine.vae.decode = lambda z: z.n
        torch = types.SimpleNamespace(cuda=types.SimpleNamespace(empty_cache=lambda: self.log.append(("free", ""))))
        self.seconds = 6.0
        sfx.lean_vram(self.engine, torch, lambda: self.seconds)

    def places(self):
        e = self.engine
        return e.text_encoder.where, e.vae.where, e.dit.where

    def test_only_the_needed_part_is_on_the_card(self):
        self.assertEqual(self.places(), ("cpu", "cpu", "cuda"))                       # بیکار: فقط شبکهٔ اصلی
        self.engine.load_models_to_device(("text_encoder",))
        self.assertEqual(self.places(), ("cuda", "cpu", "cuda"))
        self.engine.load_models_to_device(("dit", "motion_controller", "vace"))       # نام‌های ناشناخته بی‌اثرند
        self.assertEqual(self.places(), ("cpu", "cpu", "cuda"))
        self.engine.load_models_to_device(["vae"])
        self.assertEqual(self.places(), ("cpu", "cuda", "cuda"))
        self.engine.load_models_to_device([])
        self.assertEqual(self.places(), ("cpu", "cpu", "cuda"))

    def test_room_is_made_before_the_next_part_arrives(self):
        self.engine.load_models_to_device(("text_encoder",))
        del self.log[:]
        self.engine.load_models_to_device(["vae"])
        self.assertLess(self.log.index(("text", "cpu")), self.log.index(("free", "")))
        self.assertLess(self.log.index(("free", "")), self.log.index(("vae", "cuda")))

    def test_only_the_wanted_seconds_are_decoded(self):
        self.assertEqual(self.engine.vae.decode(Latent(1500)), 351)                   # ۶ ثانیه + ۱ ثانیه حاشیه، نه ۳۰ ثانیه
        self.seconds = 30.0
        self.assertEqual(self.engine.vae.decode(Latent(1500)), 1500)


class FinishTests(unittest.TestCase):
    """سکوتِ اضافه می‌رود و بلندی یکدست می‌شود."""

    def setUp(self):
        try:
            import numpy
        except ImportError:
            self.skipTest("numpy نیست")
        self.np = numpy

    def tone(self, seconds, amp, rate=8000):
        t = self.np.arange(int(seconds * rate)) / rate
        return (amp * self.np.sin(2 * self.np.pi * 220 * t)).astype("float32")[:, None]

    def rms_db(self, wav):
        return 20 * self.np.log10(float(self.np.sqrt((wav ** 2).mean())))

    def test_silent_tail_is_cut_with_a_soft_end(self):
        wav = self.np.concatenate([self.tone(0.7, 0.5), self.np.zeros((8000 * 13 // 10, 1), "float32")])
        out = sfx.finish_sound(self.np, wav, 8000)
        self.assertAlmostEqual(len(out) / 8000, 0.7 + sfx.TAIL_S, delta=0.05)
        self.assertLess(abs(float(out[-1, 0])), 0.01)

    def test_a_quiet_ambience_becomes_audible_and_keeps_its_length(self):
        out = sfx.finish_sound(self.np, self.tone(6, 0.05), 8000)
        self.assertAlmostEqual(self.rms_db(out), sfx.LEVEL_DB, delta=0.5)
        self.assertAlmostEqual(len(out) / 8000, 6, delta=0.05)

    def test_peaks_never_clip_and_pure_silence_is_left_alone(self):
        wav = self.tone(2, 0.02)
        wav[4000] = 0.9
        self.assertLessEqual(float(self.np.abs(sfx.finish_sound(self.np, wav, 8000)).max()), 10 ** (sfx.PEAK_DB / 20) + 1e-3)
        silent = self.np.zeros((800, 1), "float32")
        self.assertEqual(float(self.np.abs(sfx.finish_sound(self.np, silent, 8000)).max()), 0.0)


if __name__ == "__main__":
    unittest.main()
