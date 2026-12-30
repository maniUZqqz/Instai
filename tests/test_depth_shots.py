"""آزمونِ «عمق»، «مجریِ حرف‌زن» و «مجریِ سه‌بعدی»: کدام نما کلیپ می‌خواهد، چه چیزی به سیستمِ پردازش می‌رود، و نبودِ هر توان فیلم را متوقف نمی‌کند."""
from pathlib import Path
from types import SimpleNamespace as NS

import pytest

from instai.gpu import capabilities, engines, executors
from instai.production import depth_shots, fallbacks
from instai.providers.base import ProviderError
from instai.story import costs

KNEEL = "Photo of an Iranian man with black hair and a gray shirt. He kneels on one knee, both hands on the thigh, in a sunny living room, soft daylight."


def shot(technique="talking_video", text=KNEEL, **more):
    """نمای ساختگی."""
    return NS(**{"technique": technique, "image_prompt": text, "camera": {"move": "pan_left", "intensity": 0.5}, "duration_sec": 4.0, "narration": "سلام", "seed": 3,
                 "index": 1, "scene": NS(index=1), "pk": 1, **more})


def test_the_presenter_picture_is_close_and_frontal():
    text = depth_shots.picture(shot())
    assert "from the chest up" in text and "gray shirt" in text and "sunny living room" in text
    assert "kneels" not in text and "3D" not in text
    assert "3D animated film" in depth_shots.picture(shot("three_d"))
    assert "Iranian presenter" in depth_shots.picture(shot(text="A copper pot on a shelf."))


def test_all_three_are_real_techniques_now():
    for t in depth_shots.CLIP_TECHNIQUES:
        assert t in costs.IMPLEMENTED
        assert "falls_back_to_still_kenburns" not in costs.shot_estimate(t, 4)["notes"]
    assert costs.shot_estimate("parallax_25d", 4)["cpu_seconds"] > costs.shot_estimate("still_kenburns", 4)["cpu_seconds"]
    assert costs.shot_estimate("three_d", 4)["gpu_seconds"] > costs.shot_estimate("wan_i2v", 4)["gpu_seconds"]


class Result:
    """نتیجهٔ ساختگیِ یک کار."""

    def __init__(self, folder, name):
        self.path, self.device, self.seconds, self.result = folder / name, "PC", 2.0, {"lips": {"faces": 100}}
        self.path.write_bytes(b"mp4")

    def file(self, name):
        return self.path if self.path.name == name else None

    def cleanup(self):
        pass


def test_the_depth_clip_is_as_long_as_the_shot(tmp_path, monkeypatch, settings):
    settings.MEDIA_ROOT = tmp_path
    sent = {}
    monkeypatch.setattr(depth_shots.asset_storage.storage, "path_for", lambda p: tmp_path / p)
    monkeypatch.setattr(depth_shots.compute, "run_task", lambda ctx, kind, payload, inputs=None: sent.update(kind=kind, payload=payload, inputs=inputs) or Result(tmp_path, "move.mp4"))
    made = depth_shots.depth_clip(None, shot("parallax_25d"), NS(path="kf.png"), 6.4)
    assert sent["kind"] == "image.move" and sent["payload"]["move"] == "truck_left"
    assert sent["payload"]["duration"] == pytest.approx(6.6)
    assert Path(made["path"]).read_bytes() == b"mp4" and made["workflow"] == "depth_camera"


def test_the_talking_clip_gets_the_voice_with_the_same_lead_in(tmp_path, monkeypatch, settings):
    from instai.production import hero

    settings.MEDIA_ROOT = tmp_path
    cmds, sent, asked = [], {}, {}
    (tmp_path / "wan").mkdir()
    (tmp_path / "wan" / "clip.mp4").write_bytes(b"wan")
    monkeypatch.setattr(depth_shots.asset_storage.storage, "path_for", lambda p: tmp_path / p)
    monkeypatch.setattr(depth_shots.ffmpeg, "run", lambda args, **kw: cmds.append(args) or Path(args[-1]).write_bytes(b"x"))
    monkeypatch.setattr(hero, "make_clip", lambda ctx, s, ep, kf, end, **kw: asked.update(seconds=s.duration_sec, prompt=kw["prompt"]) or
                        {"path": tmp_path / "wan" / "clip.mp4", "device": "PC", "seconds": 300.0, "segments": 2, "colour": {}, "qc": {}, "workflow": "wan", "flf": False, "notes": []})
    monkeypatch.setattr(depth_shots.compute, "run_task", lambda ctx, kind, payload, inputs=None: sent.update(kind=kind, inputs=dict(inputs)) or Result(tmp_path, "lips.mp4"))
    original = shot()
    made = depth_shots.talking_clip(None, original, None, NS(path="kf.png"), NS(path="n.wav"), 7.5, seed=5)
    assert asked["seconds"] == 7.5 and original.duration_sec == 4.0           # کلیپ به طولِ روایت، نما دست‌نخورده
    assert "talks to the viewer" in asked["prompt"]
    assert any("adelay=150" in str(a) for args in cmds for a in args)         # همان سکوتِ آغازِ مونتاژ
    assert sent["kind"] == "video.lipsync" and set(sent["inputs"]) == {"face.mp4", "voice.wav"}
    assert made["workflow"] == "wan+latentsync-1.5" and made["qc"]["lips"] == {"faces": 100}


def test_fallback_notes_are_honest(monkeypatch):
    monkeypatch.setattr(depth_shots, "available", lambda t: False)
    assert fallbacks.shot_fallback(shot("parallax_25d"), None, "final", have_clip=False)["code"] == "no_layers"
    row = fallbacks.shot_fallback(shot("three_d"), None, "final", have_clip=False)
    assert row["code"] == "no_presenter" and "مجری" in row["fa"]
    assert "روایتی" in fallbacks.shot_fallback(shot(narration=""), None, "final", have_clip=False)["fa"]
    assert fallbacks.shot_fallback(shot("parallax_25d"), None, "final", have_clip=True) is None
    monkeypatch.setattr(depth_shots, "available", lambda t: True)
    assert fallbacks.shot_fallback(shot("parallax_25d"), None, "preview") is None


def test_a_pc_reports_only_what_it_has(tmp_path, monkeypatch):
    monkeypatch.setattr(engines.guard, "data_dirs", lambda: [tmp_path])
    assert engines.depth() is None and engines.lips() is None
    monkeypatch.setattr(engines, "DEPTH_FILES", (("d.onnx", 3),))
    monkeypatch.setattr(engines.guard, "find_python", lambda dirs=None: "py")
    (tmp_path / "models" / "multiangle").mkdir(parents=True)
    (tmp_path / "models" / "multiangle" / "d.onnx").write_bytes(b"12")
    assert engines.depth() is None                                             # نیمه‌دانلود
    (tmp_path / "models" / "multiangle" / "d.onnx").write_bytes(b"1234")
    assert engines.depth() == ("py", tmp_path / "models" / "multiangle")
    monkeypatch.setenv("INSTAI_DEPTH_CAMERA", "0")
    assert engines.depth() is None
    assert capabilities.needs_for("image.move", {}) == [engines.DEPTH] and capabilities.needs_for("video.lipsync", {}) == [engines.LIPS]


def _engine(tmp_path, body):
    """موتورِ ساختگی: یک اسکریپتِ پایتون به‌جای موتورِ واقعی."""
    script = tmp_path / "engine.py"
    script.write_text(body, encoding="utf-8")
    return script


def test_the_executors_speak_the_engine_language(tmp_path, monkeypatch):
    """خطِ فرمان با همان پارسرِ موتورِ واقعی خوانده می‌شود و جواب از NMRESULT می‌آید."""
    import sys

    for d in ("in", "out"):
        (tmp_path / d).mkdir()
    (tmp_path / "in" / "still.png").write_bytes(b"x")
    io = executors.TaskIO(tmp_path / "in", tmp_path / "out")
    fake = _engine(tmp_path, "import sys,os,json\na=sys.argv\nopen(os.path.join(a[a.index('--out-dir')+1],'move.mp4'),'wb').write(b'v')\nprint('NMPROGRESS 0.5 x')\nprint('NMRESULT '+json.dumps({'frames':120,'argv':a[1:]}))\n")
    monkeypatch.setattr(engines, "depth", lambda: (sys.executable, tmp_path))
    monkeypatch.setattr(engines, "DEPTH_ENGINE", fake)
    monkeypatch.setattr("instai.render.ffmpeg.binaries", lambda: ("ffmpeg", "ffprobe"))
    got = executors.run("image.move", {"image": "still.png", "move": "truck_left", "amount": 0.6, "duration": 4.2, "fps": 30}, io)
    assert got["files"][0]["name"] == "move.mp4" and got["move"]["frames"] == 120
    for name in ("face.mp4", "voice.wav"):
        (tmp_path / "in" / name).write_bytes(b"x")
    monkeypatch.setattr(engines, "lips", lambda: (sys.executable, tmp_path))
    monkeypatch.setattr(engines, "LIPS_ENGINE", _engine(tmp_path, "import json\nprint('NMRESULT '+json.dumps([{'faces':0,'frames':10}]))\n"))
    with pytest.raises(ProviderError) as e:
        executors.run("video.lipsync", {"video": "face.mp4", "audio": "voice.wav"}, io)
    assert e.value.code == "no_face"


def test_the_real_engines_accept_our_arguments():
    """رونوشتِ موتورها همان گزینه‌هایی را می‌شناسد که اینجا فرستاده می‌شود."""
    text = engines.DEPTH_ENGINE.read_text(encoding="utf-8")
    for flag in ("--input", "--out-dir", "--models", "--ffmpeg", "--provider", "--inpaint", "--move", "--amount", "--duration", "--fps", "--breath"):
        assert f'"{flag}"' in text
    core = (engines.HERE / "multiangle_core.py").read_text(encoding="utf-8")
    for move in depth_shots.MOVES.values():
        assert f'"{move}":' in core
    lips = engines.LIPS_ENGINE.read_text(encoding="utf-8")
    for name in ("unet.py", "mel_filters.npz", "mask.png"):                    # کدِ شبکه کنارِ موتور است
        assert (engines.HERE / "lipsync_net" / "latentsync" / name).is_file()
    assert "lipsync_net" in lips
    for flag in ("--models", "--pair", "--steps", "--guidance", "--seed", "--ffmpeg"):
        assert f'"{flag}"' in lips


def test_the_next_presenter_shot_is_the_same_person_a_little_closer(tmp_path):
    from PIL import Image

    im = Image.new("RGB", (480, 832), (0, 120, 0))
    im.paste((250, 0, 0), (0, 0, 20, 832))
    im.save(tmp_path / "1.png")
    a, b, c, other = shot(pk=1), shot(pk=2), shot(pk=3), shot(pk=4, text="A photo of an old woman in a park.")
    have = {1: tmp_path / "1.png", 2: tmp_path / "2.png"}
    rows = [a, b, c, other]
    assert depth_shots.same_presenter(a, rows, lambda s: have.get(s.pk), tmp_path / "x.png") is None      # اولین نما ساخته می‌شود
    with Image.open(depth_shots.same_presenter(b, rows, lambda s: have.get(s.pk), tmp_path / "2.png")) as got:
        assert got.size == (480, 832) and got.getpixel((2, 400)) == (0, 120, 0)                       # نزدیک‌تر
    with Image.open(depth_shots.same_presenter(c, rows, lambda s: have.get(s.pk), tmp_path / "3.png")) as got:
        assert got.getpixel((2, 400)) == (250, 0, 0)                                                 # دوباره بازتر
    assert depth_shots.same_presenter(other, rows, lambda s: have.get(s.pk), tmp_path / "4.png") is None


def test_an_anime_style_is_drawn_with_its_own_model_when_a_pc_has_it(monkeypatch):
    """سبکِ انیمه مدلِ خودش را می‌گیرد؛ نبودِ مدل یا انتخابِ مالک در تنظیمات ⇒ مدلِ عمومی."""
    from instai.core import settings_store
    from instai.gpu import compute
    from instai.production import pipeline

    have = {"ok": True}
    chosen = {"image_workflow": settings_store.DEFAULTS["image_workflow"][1]}
    monkeypatch.setattr(pipeline, "look", lambda ep: {"gen": {"model": ep}})
    monkeypatch.setattr(compute, "workflow_available", lambda wid: have["ok"])
    monkeypatch.setattr(settings_store, "effective", lambda key: chosen[key])
    assert pipeline.style_workflow("sdxl_anime") == ""                       # در مقایسه بدتر از FLUX بود، پس خودکار نیست
    monkeypatch.setattr(pipeline, "STYLE_WORKFLOWS", {"sdxl_anime": "sdxl_anime_t2i"})
    assert pipeline.style_workflow("sdxl_anime") == "sdxl_anime_t2i"
    assert pipeline.style_workflow("flux_dev") == ""
    chosen["image_workflow"] = "qwen_image"
    assert pipeline.style_workflow("sdxl_anime") == ""
    chosen["image_workflow"] = settings_store.DEFAULTS["image_workflow"][1]
    have["ok"] = False
    assert pipeline.style_workflow("sdxl_anime") == ""


def test_the_style_library_names_only_models_with_a_workflow():
    from instai.production import pipeline
    from instai.providers.comfy.workflows import WORKFLOWS

    assert all(w in WORKFLOWS for w in pipeline.STYLE_WORKFLOWS.values())
