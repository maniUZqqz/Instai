"""سرورِ MOSS: محاسبه با همان دقتِ عددیِ مدل.

The real MOSS server class on a stand-in torch: on a half-precision card both the reference encoding and the generation must run
inside autocast (without it every line failed on an RTX 3060: "mat1 and mat2 ... float != BFloat16"); on the CPU nothing changes."""
from __future__ import annotations

import argparse
import contextlib
import importlib.util
import sys
import types
from pathlib import Path

import numpy as np
import pytest

SERVERS = Path(__file__).resolve().parents[1] / "instai" / "voice_servers"


class _Tensor:
    """تنسورِ ساختگیِ یک‌بعدی، همان اندازه که سرور لازم دارد."""

    ndim = 1

    def __init__(self, data):
        self.data = np.asarray(data, dtype="float32")

    def __getattr__(self, name):
        if name in ("to", "permute", "detach", "float", "cpu", "clamp", "reshape"):
            return lambda *a, **k: self
        raise AttributeError(name)

    def numpy(self):
        return self.data


def _load_server(monkeypatch, tmp_path, cuda: bool):
    """کلاسِ واقعیِ سرور را با کتابخانه‌های ساختگی بار می‌کند و فهرستِ «کجا داخلِ autocast بود» را برمی‌گرداند."""
    state = {"amp": None}
    seen = []

    @contextlib.contextmanager
    def autocast(device_type, dtype):
        before, state["amp"] = state["amp"], (device_type, dtype)
        try:
            yield
        finally:
            state["amp"] = before

    torch = types.ModuleType("torch")
    torch.bfloat16, torch.float16, torch.float32 = "torch.bfloat16", "torch.float16", "torch.float32"
    torch.cuda = types.SimpleNamespace(is_available=lambda: cuda, get_device_capability=lambda: (8, 6), empty_cache=lambda: None,
                                       get_device_properties=lambda i: types.SimpleNamespace(total_memory=12288 * 2 ** 20))
    torch.autocast, torch.inference_mode = autocast, contextlib.nullcontext
    torch.zeros = lambda n: _Tensor(np.zeros(n))
    torch.tensor = _Tensor
    torch.cat = lambda parts: _Tensor(np.concatenate([p.data for p in parts]))

    class Model:
        """مدلِ ساختگی: همهٔ متدهای بارگذاری خودش را برمی‌گردانند."""

        scaling = {"default": 2.0}

        @classmethod
        def from_pretrained(cls, *a, **k):
            return cls()

        @property
        def base_model(self):
            """لایهٔ فارسی جدا می‌ماند تا شدتش برای هر درخواست تنظیم شود؛ سرور خودِ مدل را از این راه برمی‌دارد."""
            return types.SimpleNamespace(model=self)

        def modules(self):
            return [self]

        def to(self, *_a):
            return self

        def eval(self):
            return self

        def decode(self, *_a, **_k):
            seen.append(("decode", state["amp"]))
            return {"audio": [_Tensor(np.zeros(2400))]}

    class Inference:
        """موتورِ ساختگیِ گفتار؛ صدای مرجع را مثلِ موتورِ واقعی از همان متدِ جایگزین‌شده می‌گیرد."""

        def __init__(self, *_a, **_k):
            pass

        def _encode_reference_audio(self, path, device):
            seen.append(("encode", state["amp"]))
            return "codes"

        def generate(self, text, reference_audio_path, device, **_k):
            self._encode_reference_audio(reference_audio_path[0], device)
            seen.append(("generate", state["amp"]))
            return [[0, 1]]

    def module(name, **attrs):
        m = types.ModuleType(name)
        m.__dict__.update(attrs)
        monkeypatch.setitem(sys.modules, name, m)

    monkeypatch.setitem(sys.modules, "torch", torch)
    module("torchaudio")
    module("soundfile", write=lambda out, wav, sr, subtype: Path(out).write_bytes(b"RIFF"))
    module("peft", PeftModel=types.SimpleNamespace(from_pretrained=lambda model, lora: model))
    module("transformers", AutoModel=Model, AutoTokenizer=Model)
    module("inferencer", MossTTSRealtimeInference=Inference)
    module("mossttsrealtime")
    module("mossttsrealtime.modeling_mossttsrealtime", MossTTSRealtime=Model)
    module("fa_normalize", chunk=lambda t: [t], normalize=lambda t: t)
    monkeypatch.setattr(sys, "path", [str(SERVERS), *sys.path])
    monkeypatch.delitem(sys.modules, "_common", raising=False)
    monkeypatch.delenv("NM_MOSS_CODEC_DTYPE", raising=False)
    for d in ("vendor/MOSS-TTS/moss_tts_realtime", "models/moss-tts/MOSS-TTS-Realtime", "models/moss-tts/persian-lora",
              "models/moss-tts/MOSS-Audio-Tokenizer"):
        (tmp_path / d).mkdir(parents=True)
    spec = importlib.util.spec_from_file_location("moss_server_under_test", SERVERS / "moss_tts_server.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    server = mod.MossTTS.__new__(mod.MossTTS)
    server.load(argparse.Namespace(models_dir=str(tmp_path / "models"), vendor_dir=str(tmp_path / "vendor"), home=str(tmp_path)))
    return server, seen


@pytest.mark.parametrize(("cuda", "expected"), [(True, ("cuda", "torch.bfloat16")), (False, None)])
def test_reference_and_speech_run_in_the_precision_of_the_model(monkeypatch, tmp_path, cuda, expected):
    """آزمون: روی کارتِ گرافیک هر سه گامِ مدل داخلِ autocast است؛ روی پردازنده هیچ‌کدام."""
    server, seen = _load_server(monkeypatch, tmp_path, cuda)
    ref = tmp_path / "ref.wav"
    ref.write_bytes(b"RIFF")
    res = server.run({"text": "سلام، این یک آزمون است", "reference": str(ref), "out": str(tmp_path / "o.wav"), "seed": None})
    assert res["ok"] and res["chunks"] == 1
    assert seen == [("encode", expected), ("generate", expected), ("decode", expected)]
