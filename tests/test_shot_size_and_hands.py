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
    ("The man sits up in bed. In a bedroom with a bedside table.", "The man rubs his chin, his brow furrows deeper, and a fine layer of dust settles on the bedside table", "The man rubs his chin, his brow furrows deeper"),
    ("The man sits in front of a doctor's desk.", "The man's head tilts slightly as he listens, his eyes stay on the doctor, and a faint reflection of the doctor appears in his glasses", "The man's head tilts slightly as he listens, his eyes stay on the doctor"),
    ("The woman smiles beside a potted fern.", "The woman nods slowly and smiles, and a gentle breeze rustles the leaves of the potted fern", "The woman nods slowly and smiles"),      # گلدان توی خانه است؛ باد فقط بیرون می‌وزد
    ("The woman smiles beside a potted fern in a garden.", "The woman nods slowly and smiles, and a gentle breeze rustles the leaves of the potted fern", "The woman nods slowly and smiles, a gentle breeze rustles the leaves of the potted fern"),
    ("The woman smiles in an office.", "The woman nods slowly and smiles, leaves drift through the air", "The woman nods slowly and smiles"),
    ("The man holds a handkerchief to his nose.", "The man presses the handkerchief to his nose, a single thread unravels from the fabric's edge", "The man presses the handkerchief to his nose"),
    ("A woman plays the guitar.", "Her fingers move slowly over the strings, she nods to the beat", "Her fingers move slowly over the strings, she nods to the beat"),
    ("A man opens a parcel.", "The man tears the paper slowly, his shoulders lean forward", "The man tears the paper slowly, his shoulders lean forward"),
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


def test_one_picture_travels_as_a_small_clip(tmp_path, monkeypatch):
    """عکسِ وارسی سبک به رایانهٔ گرافیک می‌رود: دو قاب، کمتر از نصفِ کلیپِ بی‌افتِ قبلی (عکسِ واقعی: یک‌چهارم) (خطِ کند، ۱۴۰۵/۱۰/۱۰)."""
    from PIL import Image

    from instai.production import autofix
    from instai.render import ffmpeg

    photo, sent = tmp_path / "a.png", {}
    Image.effect_noise((832, 1472), 24).convert("RGB").save(photo)

    def run_task(ctx, kind, payload, inputs, **_k):
        clip = inputs["clip.mp4"]
        info = ffmpeg.probe(clip)
        sent.update(size=clip.stat().st_size, frames=round(info["duration"] * info["fps"]))
        raise RuntimeError("enough")

    monkeypatch.setattr(autofix, "available", lambda: True)
    monkeypatch.setattr(pose_check.compute, "run_task", run_task)
    assert pose_check.look(None, [photo]) is None
    ffmpeg.run(["-loop", "1", "-framerate", "16", "-t", "0.125", "-i", str(photo), "-c:v", "libx264", "-crf", "8", "-g", "1", "-pix_fmt", "yuv420p", str(tmp_path / "old.mp4")])
    assert sent["frames"] == 2 and sent["size"] * 2 < (tmp_path / "old.mp4").stat().st_size


@pytest.mark.django_db
@pytest.mark.parametrize("counts, kept, extra", [([0], b"pic1", None), ([1, 0], b"pic2", None), ([2, 1, 1], b"pic2", 1), ([None], b"pic1", None),
                                                 ([1, None, 0], b"pic3", None), ([1, None, 2], b"pic2", 1)])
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


def test_the_other_hand_has_a_place_and_the_calm_portrait_has_no_frown(monkeypatch):
    """«waves» و «rubbing his chin» جای دستِ دیگر را هم می‌گویند؛ چهرهٔ مرجع از روی عکسِ قدیمی اخم و موی بیرون‌زده را نمی‌آورد."""
    from instai.production import same_person

    assert framing.scene("Wide shot. The woman waves gently, smiling.", alone=True) == "Wide shot. The woman stands with both feet side by side, waves gently with one hand, the other hand is on the hip, smiling."
    assert framing.feet("Full-body shot of a man standing. The man stands by the window and points at it.") == "Full-body shot of a man standing. The man stands with both feet side by side by the window and points at it."
    for text in ("Waist-up shot. The woman waves.", "Wide shot. The man walks and waves.", "Wide shot. The woman sits on a chair and waves.", "Wide shot. A fern in a pot."):
        assert framing.feet(text) == text
    assert framing.placed("The man sits on the edge of the bed, rubbing his chin.").endswith("rubbing his chin with one hand, the other hand rests on the knee.")
    for text in ("The man holds a cup and waves.", "He looks at the waves."):
        assert framing.placed(text) == text
    assert same_person.alone("a man. He waves.") and not same_person.alone("a man. He waves at two friends.") and not same_person.alone("A fern in a pot.")
    woman = same_person._calm("a woman about 35, with long brown hair, a lavender hijab, a pink sweater, blue jeans", "soft pastel")
    assert "no frown" in woman and "no hair can be seen" in woman and "brown" not in woman and "jeans" not in woman and woman.endswith("soft pastel")
    assert "no hair can be seen" not in same_person._calm("a man with short dark hair, a grey shirt", "")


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


def _slides(face, last, turn=False):
    """گوینده‌ای با چهره‌ای به پهنای ``face`` که ۴۰ فریم وسطِ قاب است و بعد به پهلو می‌لغزد؛ ``last`` وسطِ چهره در پایان، ``turn``: پشتش را می‌کند."""
    out = []
    for i in range(81):
        mid = 240 + min(20, max(0, i - 40)) / 20 * (last - 240)
        box = [mid - face / 2, 100, min(480, mid + face / 2), 100 + face]
        seen = mid - face / 2 < 460 and not (turn and i > 60)          # چهره‌ای که کامل بیرون رفت دیگر پیدا نمی‌شود
        out.append({"people": [], "faces": [{"box": box}] if seen else [], "objects": [], "flow": {"bad": 0.0}})
    return guard_core.analyze({"fps": 16.0, "width": 480, "height": 832, "frames": out})


@pytest.mark.parametrize("face, last, turn, kinds", [
    (124, 560, False, ["head"]),       # نمای نزدیک، صورت از کنار بیرون می‌لغزد و گم می‌شود («دفترچهٔ سینا»، نمای ۲۰۱)
    (124, 430, False, ["head"]),       # فقط نیمی از صورت بریده شد
    (124, 330, False, []),             # همان گوینده کمی جابه‌جا می‌شود
    (40, 560, False, []),              # نمای باز: آدمی که از قاب می‌گذرد کارِ خودِ صحنه است
    (124, 300, True, [])])             # پشتش را به دوربین می‌کند
def test_a_speaker_who_slides_out_of_the_side_is_made_again(face, last, turn, kinds):
    """نیمی از صورتِ گوینده که از کنارِ قاب بریده شود همان‌قدر خراب است که سرِ بیرون از بالا؛ راه رفتن در نمای باز نه."""
    report = _slides(face, last, turn)
    assert [w["kind"] for w in report["windows"] if w["acting"] and w["kind"] == "head"] == kinds
    if kinds:
        assert [guard_core.plan_repair(report, need_seconds=s).action for s in (0, 5)] == ["TRIM", "REGENERATE"]      # تهِ اضافه بریده می‌شود؛ اگر حرفِ گوینده به آن می‌رسد کلِ نما از نو


@pytest.mark.parametrize("look, kept, gone", [
    ("a woman about 35 years old, with long, wavy dark brown hair, a neat lavender hijab, a light pink sweater, and white sneakers", ["a neat lavender hijab covering all of her hair", "a light pink sweater", "35 years old"], ["wavy", "brown"]),
    ("a woman about 30, long brown hair under a neat cream headscarf, a green coat", ["a neat cream headscarf covering all of her hair", "a green coat"], ["long", "brown"]),
    ("a young woman with dark hair, a neat cream headscarf over the hair, a blue manteau", ["a young woman", "a neat cream headscarf covering all of her hair", "a blue manteau"], ["dark"]),
    ("a girl about 9 years old, brown braids, a red dress", ["brown braids"], ["covering"]),
    ("a man with grey hair, a wool scarf, a coat", ["grey hair", "a wool scarf"], ["covering"])])
def test_hair_under_a_headscarf_is_not_described(look, kept, gone):
    """«موی بلندِ موج‌دار، روسری» دو حرفِ متناقض است و مدل موی بلند را از زیرِ روسری بیرون می‌ریخت."""
    said = framing.look(look, "Close-up, head and shoulders. The woman smiles.")
    assert all(k in said for k in kept) and not any(g in said for g in gone) and framing.veiled(said) == said


def test_house_socks_become_shoes_outside_the_home():
    """جورابِ لباسِ خانه در مطب و خیابان کفش می‌شود؛ در خانه همان می‌ماند (فیلمِ «خوابیدن با دهان باز»: مردِ جوراب‌پوش جلوِ پزشک)."""
    him = "a man about 35 years old, a grey t-shirt, dark grey sweatpants, and black socks"
    assert framing.look(him, "Wide shot. The man sits in front of a doctor's desk, listening.") == him.replace("black socks", "white sneakers")
    assert framing.look(him, "Wide shot. The man sits on the edge of the bed.") == framing.look(him, "The man does yoga in a park.") == him


def test_a_near_face_is_not_pushed_away_by_words(tmp_path, monkeypatch):
    """شلوارِ ورزشی و «دو بازو و دو دست» در نمای سر و شانه دوربین را عقب می‌بُرد؛ و اخمِ عکسِ مرجع نباید به نمای تازه بیاید."""
    from instai.gpu import compute
    from instai.production import same_person

    monkeypatch.setattr(compute, "workflow_available", lambda wid: True)
    pic = tmp_path / "a.png"
    pic.write_bytes(b"x")
    man = "a man about 35 years old, with short dark hair, a grey t-shirt, dark grey sweatpants, and black socks"

    def prompt(scene, look=man):
        """دستورِ این صحنه از روی عکسِ آمادهٔ همان آدم."""
        return same_person.by_reference(None, [(look, pic)], {"prompt": f"Main character: {look}. {scene}", "seed": 1, "width": 576, "height": 1024})[1]["prompt"]

    near = prompt("Close-up, head and shoulders. The man nods.")
    assert "sweatpants" not in near and "two hands" not in near and framing.ONLY_WHO in near and "the same hair" in near
    assert "two arms and two hands" in prompt("Waist-up shot. The man smiles.") and "both hands are at the thing" in prompt("Close-up. The man holds a cup.")
    assert "the same headscarf" in prompt("Waist-up shot. The woman smiles.", "a woman, long hair, a blue headscarf")


def test_a_barbell_is_drawn_whole():
    """میلهٔ هالتر در نمای نیم‌تنه از وسط بریده می‌شد: نما تمام‌قد می‌شود و دستور می‌گوید میله یک‌تکه است."""
    text = "Waist-up shot. The man easily lifts the barbell, a slight smile on his face. In a modern gym."
    assert framing.kind(text) == "wide" and "head to feet" in framing.sentence(text)
    said = framing.scene(text, alone=True)
    assert said.startswith("Wide shot. ") and "Waist-up" not in said and "in front of the body, unbroken from end to end" in said
    assert "in front of the body" not in framing.scene("Close-up. The woman squats with a barbell on her shoulders.", alone=True)
    for other in ("Waist-up shot. The man points to a barbell with weights on it.", "Close-up of his hands gripping a barbell.", "Waist-up shot. The man curls a dumbbell."):
        assert "unbroken" not in framing.scene(other, alone=True), other


def test_training_clothes_do_not_push_a_near_shot_away(tmp_path, monkeypatch):
    """«training trousers» در دستور «plain trousers» می‌شود؛ جملهٔ ظاهر باید همچنان پیدا و برداشته شود، وگرنه نمای کمر به بالا تمام‌قد می‌آمد (سنجش، ۱۴۰۵/۱۰/۱۰)."""
    from types import SimpleNamespace

    from instai.gpu import compute
    from instai.production import same_person
    from instai.styles.modest import modest_people

    monkeypatch.setattr(compute, "workflow_available", lambda wid: True)
    pics = [tmp_path / "a.png", tmp_path / "b.png"]
    for p in pics:
        p.write_bytes(p.name.encode())
    shot = SimpleNamespace(pk=1, technique="puppet_2d", image_prompt="Main character: a man about 38 years old, a plain dark green t-shirt, black training trousers and black trainers. Second character: a slim man, "
                           "a light grey t-shirt, dark blue training trousers. Waist-up shot. The first man smiles at the second man.")
    looks, order = same_person.cast_of(shot), {"prompt": modest_people(shot.image_prompt), "seed": 1, "width": 576, "height": 1024}
    said = same_person.by_reference(shot, list(zip(looks, pics)), order)[1]["prompt"]
    assert "trousers" not in said and "trainers" not in said and "character:" not in said and "a plain dark green t-shirt" in said
    assert "trousers" not in same_person.from_text(shot, order)[1]["prompt"]
    far = {**order, "prompt": modest_people(shot.image_prompt.replace("Waist-up", "Wide"))}
    said = same_person.by_reference(shot, list(zip(looks, pics)), far)[1]["prompt"]
    assert "plain black trousers" in said and "training" not in said                          # نامِ نشان‌دار از راهِ جملهٔ ظاهر هم برنمی‌گردد


def test_a_hand_on_another_person_is_told_as_two_people_without_a_long_arm():
    """«دست روی شانهٔ او» دستِ سوم می‌کشید (نمای ۲۰۵): دو مردِ ایستاده دست می‌دهند، بقیه رو به هم لبخند می‌زنند (۱۴۰۵/۱۰/۱۰)."""
    said = framing.touching("Waist-up shot. The first man puts a hand on the second man’s shoulder, offering a reassuring smile. In a gym.")
    assert said == "Waist-up shot. The first man and the second man stand face to face, seen from the side, and shake hands, offering a reassuring smile. In a gym."
    for text in ("The woman gently rests her hand on the man's shoulder.", "The father pats his son on the back.", "The first man sits on the sofa. The man lays a hand on the first man's shoulder."):
        told = framing.scene(text)
        assert "turn to each other and smile, their arms relaxed" in told and "shake hands" not in told and "shoulder" not in told and " back" not in told, told
    for same in ("The man rubs his own shoulder.", "The man puts a hand on his shoulder.", "The coach places one hand on the bar.", ""):
        assert framing.touching(same) == same


def test_one_raised_hand_says_where_the_other_hand_is():
    """«one open hand raised» جای دستِ دیگر را نمی‌گفت و گوینده آستینِ سومی داشت (نمای ۱۸۵، ۱۴۰۵/۱۰/۱۰)."""
    said = framing.scene("Waist-up shot. The woman explains something to the viewer, one open hand raised, in a studio.", alone=True)
    assert "one open hand raised, the other hand is on the hip, in a studio" in said
    assert "both open hands in front of the belly" in framing.scene("The woman explains, both open hands in front of the belly, palms up.", alone=True)


@pytest.mark.parametrize("text,want", [
    ("He is standing, facing a mirror, holding the stretch.", "He is standing, holding the stretch."),
    ("A man stands in front of a large mirror in a gym", "A man stands in a gym"),
    ("She looks at herself in the bathroom mirror, smiling", "She looks ahead, smiling"),
])
def test_nobody_stands_before_a_mirror(text, want):
    """بازتابِ آینه در فیلم آدمِ دومی می‌شود که با اولی هم‌زمان نیست."""
    assert framing.scene(text) == want


def test_the_idea_says_where_the_speaker_sits():
    """همان قاعده‌ای که NM با آن «گوینده در تصویر» را خودش روشن می‌کند."""
    from instai.production import presenter_look

    assert presenter_look.seats("در پایان همان باغدار رو به دوربین می‌گوید تماس بگیرید", 3) == {2}
    assert presenter_look.seats("کسی رو به دوربین حرف نزند", 3) == set()
    assert presenter_look.names_someone("باغداری که باغش را آبیاری می‌کند") and not presenter_look.names_someone("آبپاش برای کشاورزان")
