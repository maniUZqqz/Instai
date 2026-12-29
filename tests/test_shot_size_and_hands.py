"""آزمونِ «نمای نزدیک واقعاً نزدیک، دستِ سوم نه، سر از قاب بیرون نرود، و فقط چیزهایی تکان بخورند که در عکس هستند».

قاعده‌ها در فایل‌های مشترک با NM‌اند (framing، pose_match، guard_core) و آن‌جا هم آزمون دارند؛ این‌جا سیم‌کشیِ InstAI سنجیده می‌شود."""
from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace as NS

import pytest

from instai.agents import motions
from instai.production import framing, guard_core, hero, pose_check, pose_match

#: تنِ ایستادهٔ بزرگ (شمارهٔ نقطه: x، y)؛ بقیهٔ ۱۳۳ نقطه دیده نشده‌اند
STAND = {5: (240, 240), 6: (120, 240), 7: (256, 340), 8: (32, 264), 9: (264, 440), 10: (16, 152), 11: (220, 440), 12: (140, 440), 13: (224, 580), 14: (136, 580), 15: (228, 720), 16: (120, 712)}
LOOK = "a 60-year-old Iranian man with a grey mustache, wearing a green shirt, dark trousers and black shoes"


def body(dx=0):
    """نقطه‌های یک آدم."""
    return [[STAND.get(i, (180, 120))[0] + dx, STAND.get(i, (180, 120))[1], 0.9 if i < 17 else 0.0] for i in range(133)]


def hand(x, y, size=50, sure=0.6):
    """کادرِ یک دست."""
    return [x - size // 2, y - size // 2, x + size // 2, y + size // 2, sure]


TWO = [hand(260, 440), hand(20, 150)]


@pytest.mark.parametrize("picture, said, kept", [
    ("The man looks at a flower on a balcony.", "He leans a little closer to the flower, his eyes follow it", "He leans a little closer to the flower, his eyes follow it"),
    ("The man holds an empty clay pot.", "He turns the pot slowly in his hands, water runs from the can", "He turns the pot slowly in his hands"),
    ("The man holds an empty clay pot.", "The water keeps running over the pot and his hands", ""),
    ("The man waters a pot.", "He tips the can a little further, the water keeps running", "He tips the can a little further, the water keeps running"),
    ("Wide shot of the man smiling in a rooftop garden.", "The man's lips curve into a small smile, a single ray of sunlight catches a red petal", "The man's lips curve into a small smile"),
    ("A quiet garden at dawn.", "The leaves sway softly in the wind, the sunlight glows on the wet grass", "The leaves sway softly in the wind, the sunlight glows on the wet grass"),
    ("A woman stands in a kitchen.", "She turns her head slowly to the side, a dog walks past her", "She turns her head slowly to the side")])
def test_only_things_in_the_picture_move(picture, said, kept):
    """فیلمِ آزمایشیِ ۱۰/۰۸: مدل مثالِ دستور را رونوشت کرد و گلدانِ دومی از هوا آمد و آب ریخت."""
    assert motions.grounded(said, picture) == kept


def test_the_camera_keeps_the_head_in_the_picture():
    """نمای آدم‌دار جملهٔ «سر در قاب بماند» می‌گیرد؛ نمای دست و نمای بی‌آدم نه."""
    man = hero.motion_of(NS(motion="", camera={"move": "push_in"}, image_prompt="The man waters a pot", description=""))
    assert framing.KEEP_HEAD in man
    for other in ("Close-up of the man's hands in the soil", "A sprinkler on green grass"):
        assert framing.KEEP_HEAD not in hero.motion_of(NS(motion="", camera={"move": "push_in"}, image_prompt=other, description=""))


def test_a_near_shot_is_asked_for_plainly_and_without_the_shoes(tmp_path, monkeypatch):
    """اندازهٔ نما اولِ پرامپت می‌آید و شلوار و کفش در نمای نزدیک گفته نمی‌شود."""
    from instai.gpu import compute
    from instai.production import same_person

    monkeypatch.setattr(compute, "workflow_available", lambda wid: True)
    pic = tmp_path / "a.png"
    pic.write_bytes(b"x")

    def prompt(scene):
        """پرامپتِ این صحنه از روی عکسِ آمادهٔ شخصیت."""
        return same_person.by_reference(None, [(LOOK, pic)], {"prompt": f"Main character: {LOOK}. {scene}", "seed": 1, "width": 576, "height": 1024})[1]["prompt"]

    near, wide = prompt("Waist-up shot of the man holding a pot."), prompt("The man walks through a park.")
    assert near.startswith("Framing: from the waist up") and "shoes" not in near and "green shirt" in near
    assert not wide.startswith("Framing") and "black shoes" in wide


def test_the_main_person_is_found_in_a_crowd():
    """مرجعِ شلوغ (بازار): آدم‌های کوچکِ پس‌زمینه جلوِ بریدنِ سر و بالاتنه را نمی‌گیرند."""
    big, small = body(), [[x / 4, y / 4, c] for x, y, c in body()]
    assert pose_match.leading([small, big]) is big and pose_match.leading([big, body(dx=400)]) is None


@pytest.mark.parametrize("seen, extra", [([{"people": [{"kp": body()}], "hands": TWO}], 0), ([{"people": [{"kp": body()}], "hands": [*TWO, hand(150, 300)]}], 1),
                                         ([{"people": [{"kp": body()}]}], None), (None, None)])
def test_a_third_hand_is_counted_only_when_the_counter_is_there(tmp_path, monkeypatch, seen, extra):
    """بی مدلِ شمارنده یا بی رایانهٔ پردازش: None، یعنی عکس همان می‌ماند."""
    monkeypatch.setattr(pose_check, "look", lambda ctx, pictures: seen)
    assert pose_check.extra_hands(None, tmp_path / "x.png") == extra


@pytest.mark.django_db
@pytest.mark.parametrize("counts, kept, extra", [([0], b"pic1", None), ([1, 0], b"pic2", None), ([2, 1, 1], b"pic2", 1), ([None], b"pic1", None)])
def test_a_picture_with_a_third_hand_is_drawn_again(monkeypatch, tmp_path, settings, counts, kept, extra):
    """کی‌فریم با دستِ اضافه تا دو بارِ دیگر با دانهٔ تازه کشیده می‌شود؛ اگر هیچ‌کدام پاک نشد کمترین می‌ماند و در شناسنامه‌اش نوشته می‌شود."""
    from instai.gpu import compute
    from instai.production import pipeline
    from instai.styles import modest_check

    settings.MEDIA_ROOT = tmp_path
    seen, got = [], {}
    shot = NS(pk=1, seed=5, technique="still", image_prompt="The man holds a pot", negative_prompt="", scene=NS(index=1), index=1, save=lambda **k: None)

    def run_task(ctx, kind, payload, inputs=None):
        """به‌جای کارتِ گرافیک یک فایلِ ساختگی می‌دهد."""
        seen.append(payload["graph"]["seed"])
        f = tmp_path / f"out{len(seen)}.png"
        f.write_bytes(b"pic%d" % len(seen))
        return NS(of_kind=lambda *a: [f], cleanup=lambda: None, device="test")

    for name, value in {"missing_keyframes": lambda e, m: [shot], "image_engine": lambda: "comfyui", "_shot_live": lambda *a: None, "keyframe_hash": lambda *a: "abcdef012345", "style_prompt": lambda e: "",
                        "style_workflow": lambda e: "", "style_negative": lambda e: "", "style_steps": lambda e: 20, "page_of": lambda e: None}.items():
        monkeypatch.setattr(pipeline, name, value)
    monkeypatch.setattr(pipeline.settings_store, "effective", lambda k: "flux")
    monkeypatch.setattr(pipeline.services, "all_shots", lambda e: [shot])
    monkeypatch.setattr(pipeline.asset_storage, "register", lambda path, rel, **kw: got.update(data=Path(path).read_bytes(), prov=kw["provenance"]))
    monkeypatch.setattr("instai.identity.stickshots.applies", lambda s, e: False)
    monkeypatch.setattr("instai.providers.comfy.workflows.get_workflow", lambda w: NS(build=dict, expected_seconds=1, provenance=lambda i: {"seed": i["seed"]}))
    monkeypatch.setattr(hero, "keyframe_inputs", lambda s, e, base, f: ("", base, {}, ""))
    monkeypatch.setattr(compute, "require_workflow", lambda w: None)
    monkeypatch.setattr(compute, "run_task", run_task)
    monkeypatch.setattr(modest_check, "check", lambda pic, prompt: [])
    left = iter(counts)
    monkeypatch.setattr(pose_check, "extra_hands", lambda ctx, pic: next(left))
    try:
        pipeline.step_keyframes(NS(check=lambda: None, progress=lambda *a: None, job=NS(pk=3)), NS(pk=1, page=None), pipeline.PREVIEW)
    except Exception:                                          # پخش کردنِ نماها ردیفِ واقعی می‌خواهد؛ این‌جا فقط خودِ ساختِ نما سنجیده می‌شود
        if not got:
            raise
    assert len(seen) == len(counts) == len(set(seen)) and got["data"] == kept and got["prov"].get("extra_hands") == extra


def _clip(head_out=(), more=(), frames=81):
    """کلیپِ ساختگی: head_out فریم‌هایی که سر بیرون است؛ more نمونه‌هایی که سه دست دارند."""
    out = []
    for i in range(frames):
        kp, top = body(), 40
        if i in head_out:
            kp[0][2], top = 0.1, 0
        f = {"people": [{"box": [0, top, 300, 780], "score": 0.9, "kp": kp}], "faces": [], "objects": [], "flow": {"bad": 0.0}}
        if i % 16 == 0:
            f["hands"] = TWO + ([hand(150, 300)] if i in more else [])
        out.append(f)
    plan = guard_core.plan_repair(guard_core.analyze({"fps": 16.0, "width": 480, "height": 832, "frames": out}))
    return plan.action, plan.kinds


def test_the_clip_guard_knows_a_lost_head_and_a_third_hand():
    """سری که وسطِ کلیپ از قاب بیرون می‌رود (چهرهٔ دیگری برمی‌گردد) ⇒ ساختِ دوباره؛ دستِ سوم ⇒ بازسازیِ همان تکه."""
    assert _clip(head_out=range(30, 60)) == ("REGENERATE", ["head"])
    assert _clip(more=(32, 48)) == ("REBUILD", ["more_hands"])
    assert _clip()[0] == "ACCEPT"
