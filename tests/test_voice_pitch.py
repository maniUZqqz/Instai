# -*- coding: utf-8 -*-
"""آزمونِ «صدای مرد مرد بماند» (`voice_servers/voice_pitch.py` و `moss_tts_server.py`) بی کارتِ گرافیک: زیر و بمیِ ساختگی، انتخابِ قدرت، دوباره‌سازی. همتای آزمونِ NM."""
import os
import sys
import tempfile
import types
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "instai", "voice_servers"))
import voice_pitch as vp  # noqa: E402

try:
    import numpy as np
except ImportError:  # pragma: no cover
    np = None


def voice(hz, seconds=1.2, sr=24000, noise=0.0):
    """صدای ساختگیِ شبیهِ حنجره: پالس‌های پشتِ هم با این زیر و بمی، از یک لولهٔ ساده گذشته."""
    t = np.arange(int(seconds * sr)) / sr
    x = sum(np.sin(2 * np.pi * hz * k * t) / k for k in range(1, 12) if hz * k < sr / 2)
    x = x * (0.6 + 0.4 * np.sin(2 * np.pi * 3 * t))
    return (0.2 * x + noise * np.random.RandomState(3).randn(len(t))).astype("float32")


@unittest.skipUnless(np, "numpy")
class PitchTests(unittest.TestCase):
    """سنجهٔ زیر و بمی."""

    def test_men_and_women_are_measured(self):
        """مرد (۹۰ تا ۱۵۰) و زن (۲۰۰ تا ۲۹۰) تا ۴ درصد درست سنجیده می‌شوند، با کمی نویز هم."""
        for hz in (90, 120, 150, 200, 240, 290):
            for noise in (0.0, 0.01):
                got = vp.pitch(voice(hz, noise=noise), 24000)
                self.assertLess(abs(got / hz - 1), 0.04, (hz, noise, got))

    def test_silence_noise_and_very_short_sound_are_unknown(self):
        """سکوت، نویز و تکهٔ خیلی کوتاه «نمی‌دانم» (۰) است، نه یک عددِ الکی."""
        self.assertEqual(vp.pitch(np.zeros(24000), 24000), 0.0)
        self.assertEqual(vp.pitch(np.random.RandomState(1).randn(24000) * 0.1, 24000), 0.0)
        self.assertEqual(vp.pitch(voice(120, seconds=0.05), 24000), 0.0)

    def test_the_sampling_rate_does_not_matter(self):
        """همان صدا با ۱۶ و ۴۸ کیلوهرتز همان جواب را می‌دهد."""
        for sr in (16000, 22050, 48000):
            self.assertLess(abs(vp.pitch(voice(110, sr=sr), sr) / 110 - 1), 0.04, sr)


class RuleTests(unittest.TestCase):
    """قاعدهٔ قدرت و دوباره‌سازی؛ بی numpy هم اجرا می‌شود."""

    def test_only_a_mans_reference_gets_less_of_the_persian_layer(self):
        """مرجعِ مرد قدرتِ کمتر، مرجعِ زن و نامعلوم قدرتِ کامل."""
        self.assertEqual(vp.strength_for(110), vp.MALE)
        self.assertEqual(vp.strength_for(155), vp.MALE)
        self.assertEqual(vp.strength_for(225), vp.FULL)
        self.assertEqual(vp.strength_for(0), vp.FULL)

    def takes(self, *pitches):
        """سازندهٔ ساختگی که به ترتیب این زیر و بمی‌ها را می‌دهد؛ قدرت‌های خواسته‌شده در `asked`."""
        self.asked, rest = [], list(pitches)

        def make(strength):
            """یک برداشتِ ساختگی."""
            self.asked.append(round(strength, 2))
            hz = rest.pop(0)
            return "wav%d" % hz, hz

        return make

    def test_a_good_first_take_is_kept(self):
        """برداشتِ اولِ مردانه می‌ماند و چیزی دوباره ساخته نمی‌شود."""
        wav, info = vp.keep_the_person(self.takes(118), 100)
        self.assertEqual((wav, info["tries"], info["same_person"], self.asked), ("wav118", 1, True, [vp.MALE]))

    def test_a_man_who_came_out_as_a_woman_is_made_again_with_less(self):
        """خروجیِ ۲۲۰ هرتزی برای مرجعِ ۱۰۰ هرتزی رد می‌شود و با قدرتِ کمتر دوباره ساخته می‌شود."""
        wav, info = vp.keep_the_person(self.takes(220, 125), 100)
        self.assertEqual(wav, "wav125")
        self.assertEqual(info["tries"], 2)
        self.assertTrue(info["same_person"])
        self.assertEqual(self.asked, [vp.MALE, round(vp.MALE - vp.STEP, 2)])

    def test_when_nothing_works_the_deepest_take_stays_and_it_says_so(self):
        """اگر هیچ برداشتی مردانه نشد، بم‌ترین می‌ماند و پاسخ راستش را می‌گوید."""
        wav, info = vp.keep_the_person(self.takes(230, 205, 210), 100)
        self.assertEqual(wav, "wav205")
        self.assertFalse(info["same_person"])
        self.assertLessEqual(len(self.asked), vp.TRIES)

    def test_a_womans_voice_is_never_made_again(self):
        """صدای زن هر قدر زیر باشد یک بار ساخته می‌شود."""
        wav, info = vp.keep_the_person(self.takes(300), 225)
        self.assertEqual((wav, info["tries"], info["strength"]), ("wav300", 1, vp.FULL))

    def test_an_asked_strength_wins_and_stays_between_zero_and_one(self):
        """قدرتِ خواسته‌شده در درخواست به‌جای انتخابِ خودکار می‌نشیند."""
        self.assertEqual(vp.keep_the_person(self.takes(120), 100, 0.5)[1]["strength"], 0.5)
        self.assertEqual(vp.keep_the_person(self.takes(250), 225, 7)[1]["strength"], 1.0)


@unittest.skipUnless(np, "numpy")
class ServerTests(unittest.TestCase):
    """سرورِ گفتار با مدلِ ساختگی: قدرتِ لایه واقعاً عوض می‌شود و پاسخ آن را می‌گوید."""

    def test_the_server_sets_the_layer_for_the_person(self):
        """مرجعِ مرد ⇒ مقیاسِ لایهٔ فارسی کم می‌شود؛ مرجعِ زن بعد از آن ⇒ دوباره کامل."""
        import contextlib
        import wave

        import moss_tts_server as srv

        class Tensor(object):
            """همان چند کارِ torch که سرور لازم دارد، روی numpy."""

            def __init__(self, a):
                self.a = np.asarray(a, dtype="float32")
                self.ndim = self.a.ndim

            def __getattr__(self, name):
                return lambda *a, **k: self

            def reshape(self, *a):
                return Tensor(self.a.reshape(*a))

            def numpy(self):
                return self.a

            def clamp(self, lo, hi):
                return Tensor(np.clip(self.a, lo, hi))

        layer = types.SimpleNamespace(scaling={"default": 2.0})
        seen = []

        class Inferencer(object):
            """گویندهٔ ساختگی: با قدرتِ کامل همه را زن می‌کند، درست مثلِ مدلِ واقعی."""

            def generate(self, text, reference_audio_path, **kw):
                seen.append(layer.scaling["default"])
                return [[0]]

        class Codec(object):
            """صدای ساختگی از روی قدرتِ لایه."""

            def decode(self, tokens, chunk_duration):
                return {"audio": [Tensor(voice(230 if layer.scaling["default"] > 1.5 else 115))]}

        def read(path, dtype, always_2d):
            """خواندنِ wav ِ آزمون."""
            with wave.open(path) as f:
                return (np.frombuffer(f.readframes(f.getnframes()), "<i2").astype("float32") / 32768)[:, None], f.getframerate()

        def write(path, wav, sr, subtype):
            """نوشتنِ wav ِ آزمون."""
            with wave.open(path, "wb") as f:
                f.setnchannels(1); f.setsampwidth(2); f.setframerate(sr)
                f.writeframes((np.clip(wav, -1, 1) * 32767).astype("<i2").tobytes())

        s = srv.MossTTS.__new__(srv.MossTTS)
        s.torch = types.SimpleNamespace(manual_seed=lambda n: None, zeros=lambda n: Tensor(np.zeros(n)), tensor=Tensor, inference_mode=contextlib.nullcontext,
                                        cat=lambda parts: Tensor(np.concatenate([p.a for p in parts])))
        s.np, s.sf = np, types.SimpleNamespace(read=read, write=write)
        s.amp, s.codec, s.inferencer = contextlib.nullcontext, Codec(), Inferencer()
        s.chunk, s.normalize = (lambda t: [t]), (lambda t: t)
        s.layers, s.strength, s.pitches, s.device_name = [(layer, {"default": 2.0})], 1.0, {}, "cpu"
        with tempfile.TemporaryDirectory() as d:
            for name, hz in (("man", 105), ("woman", 225)):
                write(os.path.join(d, name + ".wav"), voice(hz), 24000, "PCM_16")
            r = s.run({"text": "سلام دنیا", "reference": os.path.join(d, "man.wav"), "out": os.path.join(d, "a.wav"), "seed": 4})
            self.assertTrue(r["same_person"])
            self.assertEqual(r["strength"], vp.MALE)
            self.assertLess(r["pitch"], 130)
            self.assertAlmostEqual(seen[-1], 2.0 * vp.MALE)
            r = s.run({"text": "سلام دنیا", "reference": os.path.join(d, "woman.wav"), "out": os.path.join(d, "b.wav"), "seed": 4})
            self.assertEqual((r["strength"], r["tries"]), (1.0, 1))
            self.assertAlmostEqual(seen[-1], 2.0)
            self.assertTrue(os.path.getsize(os.path.join(d, "b.wav")) > 1000)


if __name__ == "__main__":
    unittest.main()
