"""وارسیِ عکسِ ساخته‌شده: عکسِ بی‌لباس یک بارِ دیگر ساخته می‌شود و هیچ کاری به خاطرِ وارسی نمی‌ایستد. / The finished keyframe is looked at (parity with NM 4.56)."""
from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

import pytest

from instai.styles import modest_check as M


def test_only_pictures_at_risk_are_looked_at():
    """منظره و پیرمردِ کتاب‌خوان پرسشی نمی‌خواهند؛ ورزشکار، استخر و خانم می‌خواهند."""
    assert not M.risky("a mountain lake at sunrise, no people") and not M.risky("an old man reading a book by the window")
    for text in ("a male athlete lifting a barbell in a gym", "a man standing by the swimming pool", "a woman running at dawn"):
        assert M.risky(text), text
    assert M.check(Path("x.png"), "a mountain lake", ask=lambda p: pytest.fail("not needed")) == []


def test_what_counts_as_a_problem():
    """آقا فقط بی‌پیراهن ایراد دارد؛ برای خانم شکم، سینه، کمر و ران."""
    assert M.problems({"people": [{"who": "man", "shirt": False, "bare": ["chest"]}]}) == ["no shirt"]
    assert M.problems({"people": [{"who": "man", "shirt": True, "bare": ["forearms", "chest"]}]}) == []
    assert M.problems({"people": [{"who": "woman", "shirt": True, "bare": ["face", "belly", "thighs"]}]}) == ["bare belly", "bare thighs"]
    assert M.problems({"people": ["x"]}) == [] and M.problems({}) == []


def test_a_silent_vision_model_keeps_the_picture():
    """مدلِ خاموش یا جوابِ خراب ⇒ None (عکس می‌ماند)."""
    def dead(path):
        raise RuntimeError("offline")

    assert M.check(Path("x.png"), "a woman in a gym", ask=dead) is None
    assert M.check(Path("x.png"), "a woman in a gym", ask=lambda p: {"no": 1}) is None


def test_the_second_prompt_says_the_clothes_first():
    out = M.stricter("a male athlete lifting a barbell, dramatic light")
    assert out.startswith("Every person wears a loose long-sleeved shirt") and out.count("long trousers") >= 2


@pytest.mark.django_db
def test_a_refused_keyframe_is_drawn_once_more(monkeypatch, tmp_path, settings):
    """کی‌فریمِ بی‌پیراهن با دانهٔ دیگر دوباره ساخته می‌شود؛ اگر دومی خوب بود همان می‌ماند."""
    from instai.gpu import compute
    from instai.production import hero, pipeline
    from instai.styles import modest_check

    settings.MEDIA_ROOT = tmp_path
    seen, kept = [], {}
    shot = SimpleNamespace(pk=1, seed=5, technique="still", image_prompt="a male athlete lifting a barbell", negative_prompt="", scene=SimpleNamespace(index=1), index=1, save=lambda **k: None)
    ep = SimpleNamespace(pk=1, page=None)

    def run_task(ctx, kind, payload, inputs=None):
        """به‌جای کارتِ گرافیک یک فایلِ ساختگی می‌دهد."""
        seen.append(payload["graph"])
        f = tmp_path / f"out{len(seen)}.png"
        f.write_bytes(b"pic%d" % len(seen))
        return SimpleNamespace(of_kind=lambda *a: [f], cleanup=lambda: None, device="test")

    spec = SimpleNamespace(build=lambda i: dict(i), expected_seconds=1, provenance=lambda i: {"seed": i["seed"]})
    monkeypatch.setattr(pipeline, "missing_keyframes", lambda e, m: [shot])
    monkeypatch.setattr(pipeline.services, "all_shots", lambda e: [shot])
    monkeypatch.setattr(pipeline, "image_engine", lambda: "comfyui")
    monkeypatch.setattr(pipeline, "_shot_live", lambda *a: None)
    monkeypatch.setattr(pipeline, "keyframe_hash", lambda *a: "abcdef012345")
    monkeypatch.setattr(pipeline, "style_prompt", lambda e: "")
    monkeypatch.setattr(pipeline, "style_workflow", lambda ep: "")
    monkeypatch.setattr(pipeline, "style_negative", lambda e: "")
    monkeypatch.setattr(pipeline, "style_steps", lambda e: 20)
    monkeypatch.setattr(pipeline, "page_of", lambda e: None)
    monkeypatch.setattr(pipeline.settings_store, "effective", lambda k: "flux")
    monkeypatch.setattr(pipeline.asset_storage, "register", lambda path, rel, **kw: kept.update(data=Path(path).read_bytes(), prov=kw["provenance"]))
    monkeypatch.setattr("instai.identity.stickshots.applies", lambda s, e: False)
    monkeypatch.setattr("instai.providers.comfy.workflows.get_workflow", lambda w: spec)
    monkeypatch.setattr(hero, "keyframe_inputs", lambda s, e, base, f: ("", base, {}, ""))
    monkeypatch.setattr(compute, "require_workflow", lambda w: None)
    monkeypatch.setattr(compute, "run_task", run_task)
    answers = iter([["no shirt"], []])
    monkeypatch.setattr(modest_check, "check", lambda pic, prompt: next(answers))
    ctx = SimpleNamespace(check=lambda: None, progress=lambda *a: None, job=SimpleNamespace(pk=3))
    try:
        pipeline.step_keyframes(ctx, ep, pipeline.PREVIEW)
    except Exception:                                          # the fan-out needs real rows; the shot itself is what is tested here
        if not kept:
            raise
    assert [g["seed"] for g in seen] == [5, 6] and "long-sleeved" in seen[1]["prompt"] and "long-sleeved" not in seen[0]["prompt"]
    assert kept["data"] == b"pic2" and kept["prov"]["seed"] == 6 and "cover_check" not in kept["prov"]
