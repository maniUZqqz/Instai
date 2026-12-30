"""آزمونِ «نمای اکشن» (۱۴۰۵/۱۰/۰۹): کدام نما نبرد است، ضرب‌ها چطور بخش می‌شوند، نقاشی‌ها از روی چه کشیده می‌شوند، موتور واقعاً فیلم و صدا می‌سازد و نما در راهِ تولید درست می‌نشیند."""
from __future__ import annotations

import json
import subprocess
import sys
import wave
from pathlib import Path
from types import SimpleNamespace

import pytest

from instai.agents import fights
from instai.gpu import capabilities, compute, engines, executors
from instai.production import action_shots

BATTLE = ("Main character: a young man with messy black hair and a long blue coat. Wide shot: he punches a gigantic shadow demon with four glowing red eyes in a ruined city street at night, "
          "lightning around his fists.")


def _shot(**over):
    """یک نمای ساختگی، بی پایگاهِ داده."""
    return SimpleNamespace(**{"pk": 7, "technique": "action", "image_prompt": BATTLE, "description": "", "motion": "", "narration": "", "speaker": "", "scene": None, **over})


@pytest.mark.parametrize("text, yes", [
    (BATTLE, True), ("two knights fight on a bridge", True), ("the boy leaps at the robot in an old warehouse", True), ("a dragon attacks the village", True),
    ("a girl kicks a football on the beach", False), ("the boxer punches a heavy bag in the gym", False), ("a man drinks tea in a room", False), ("a woman punches the pillow into shape", False)])
def test_only_a_real_fight_is_an_action_shot(text, yes):
    """آزمون: لگد به توپ و مشت به کیسه نبرد نیست؛ ضربه به حریف هست."""
    assert fights.is_fight(text) is yes


def test_the_scene_is_read_from_the_picture_text():
    """آزمون: قهرمان همان ظاهرِ ثابتِ فیلم است، حریف و جا و رنگ از وصف می‌آیند و قهرمانِ سبزپوش زمینهٔ سرخابی می‌گیرد."""
    s = action_shots.scene_of(_shot())
    assert s["who"] == "a young man with messy black hair and a long blue coat" and s["foe"] == "a gigantic shadow demon with four glowing red eyes"
    assert s["place"] == "a ruined city street at night" and s["colour"] == fights.RGB["blue"] and s["key"] == "green"
    green = action_shots.scene_of(_shot(image_prompt="a woman in a green coat slashes with a sword of fire at two armored knights on a stone bridge above a river, sparks flying"))
    assert green["who"] == "a woman in a green coat" and green["foe"] == "two armored knights" and green["place"] == "a stone bridge above a river"
    assert green["colour"] == fights.RGB["orange"] and green["key"] == "magenta" and green["rival"] != green["colour"]


@pytest.mark.parametrize("seconds", [1.8, 3, 4.5, 6, 7.2, 8, 10, 12])
@pytest.mark.parametrize("rival", [True, False])
def test_the_beats_fill_the_shot_exactly(seconds, rival):
    """آزمون: جمعِ ضرب‌ها همان طولِ نماست، ضربه همیشه هست، بی حریف رویارویی نیست و هیچ ضربی کوتاه‌تر از آن نیست که دیده شود."""
    plan = action_shots.beats(seconds, rival)
    names = [b["name"] for b in plan]
    assert abs(sum(b["seconds"] for b in plan) - seconds) < 0.01
    assert names[-1] in ("impact", "after") and names == sorted(names, key=action_shots.ORDER.index) and ("face_off" in names) <= rival
    assert all(b["seconds"] >= 0.9 for b in plan if action_shots.LENGTH[b["name"]][1])


def test_every_drawing_comes_after_the_one_it_is_drawn_from():
    """آزمون: برگهٔ قهرمان پیش از بقیه کشیده می‌شود، حریفِ ضربه‌خورده از روی حریف، و بی حریف نقاشیِ حریف خواسته نمی‌شود."""
    roles = action_shots.drawings({"foe": "a demon"}, action_shots.beats(11, True))
    assert roles[0] == "sheet" and roles.index("foe") < roles.index("foe_hit") and len(roles) == len(action_shots.ROLES)
    alone = action_shots.drawings({"foe": ""}, action_shots.beats(3, False))
    assert alone == ["sheet", "fly", "strike", "place"]
    scene = action_shots.scene_of(_shot())
    text = action_shots.prompt_of("strike", scene, "ink anime")
    assert text.startswith(action_shots.SAME[:30]) and "bright green background" in text and "ink anime" in text and "colour blue" in text
    assert "demon" in action_shots.prompt_of("foe", scene, "") and "demon" not in action_shots.prompt_of("place", scene, "")


def test_the_place_of_the_fight_is_drawn_empty():
    """آزمون: نقاشیِ جا و «بعد از نبرد» می‌گوید خالی است و هیچ واژه‌ای از ژست، شخصیت یا «بی آدم» ندارد؛ نقاشیِ قهرمان همان سبکِ کامل را دارد."""
    from instai.styles import empty_place

    scene, style = action_shots.scene_of(_shot()), "shonen action anime, dynamic foreshortened poses, speed lines, saturated colours"
    for role in ("place", "after"):
        text = action_shots.prompt_of(role, scene, style)
        assert scene["place"] in text and empty_place.DESERTED in text and "shonen action anime" in text and "cel shading" in text
        assert not [w for w in ("pose", "speed lines", "person", "creature", "character") if w in text.lower()], text
        assert empty_place.applies(text)
    assert "dynamic foreshortened poses" in action_shots.prompt_of("charge", scene, style)


def test_a_drawing_without_a_plain_ground_is_refused(tmp_path):
    """آزمون: زمینهٔ یک‌دست پذیرفته می‌شود؛ زمینهٔ نقاشی‌شده و قابِ خالی نه."""
    from PIL import Image, ImageDraw

    good = Image.new("RGB", (400, 400), (0, 250, 10)); ImageDraw.Draw(good).ellipse((100, 60, 300, 390), fill=(40, 40, 90)); good.save(tmp_path / "good.png")
    Image.new("RGB", (400, 400), (0, 250, 10)).save(tmp_path / "empty.png")
    Image.new("RGB", (400, 400), (90, 90, 120)).save(tmp_path / "street.png")
    assert action_shots.plain_ground(tmp_path / "good.png", "green") and not action_shots.plain_ground(tmp_path / "good.png", "magenta")
    assert not action_shots.plain_ground(tmp_path / "empty.png", "green") and not action_shots.plain_ground(tmp_path / "street.png", "green")


def test_the_storyboard_sends_fights_to_the_action_engine():
    """آزمون: نبردی که «ویدیو» نوشته شده اکشن می‌شود و شخصیتِ فیلم را می‌گیرد؛ «اکشن» ِ بی نبرد ویدیو می‌شود؛ صفحه‌ای که اکشن ندارد دست نمی‌خورد."""
    hero = "Main character: a boy with white hair."
    make = lambda: {"scenes": [{"shots": [{"technique": "wan_i2v", "image_prompt": f"{hero} He walks home.", "duration_sec": 4}, {"technique": "wan_i2v", "image_prompt": "he punches the demon in a street", "duration_sec": 2},      # noqa: E731
                                          {"technique": "action", "image_prompt": f"{hero} He drinks water.", "duration_sec": 4}, {"technique": "motion_graphics", "image_prompt": "a chart of the battle", "duration_sec": 4}]}]}
    sb = make()
    assert fights.settle(sb, ["still_kenburns", "wan_i2v", "action"]) == 2
    shots = sb["scenes"][0]["shots"]
    assert [s["technique"] for s in shots] == ["wan_i2v", "action", "wan_i2v", "motion_graphics"]
    assert shots[1]["image_prompt"].startswith(hero) and shots[1]["duration_sec"] == 3.0
    plain = make()
    assert fights.settle(plain, ["still_kenburns"]) == 1 and plain["scenes"][0]["shots"][1]["technique"] == "wan_i2v"


def _drawings(folder: Path) -> dict[str, str]:
    """نقاشی‌های ساختگیِ کوچک برای موتور: یک بیضی روی سبز، و زمینهٔ رنگی."""
    cv2, np = pytest.importorskip("cv2"), pytest.importorskip("numpy")
    out = {}
    for role in ("stare", "charge", "fly", "strike", "lunge", "back", "foe", "foe_hit", "place", "after"):
        a = np.zeros((300, 260, 3), np.uint8)
        if role in ("stare", "place", "after"):
            a[:] = (90, 50, 40); a[150:] = (40, 30, 60)
        else:
            a[:] = (10, 250, 0); cv2.ellipse(a, (130, 150), (60, 110), 0, 0, 360, (120, 40, 60), -1)
        cv2.imwrite(str(folder / f"{role}.png"), a); out[role] = f"{role}.png"
    return out


def test_the_engine_really_makes_the_film_and_its_sound(tmp_path):
    """آزمون: موتور از نقاشی‌ها یک فیلم با طولِ درست و صدایی با همان طول می‌سازد؛ صدا پیش از ضربه ساکت و سرِ ضربه بلند است."""
    np = pytest.importorskip("numpy")
    from instai.render import ffmpeg

    pics = _drawings(tmp_path)
    plan = action_shots.beats(10, True)
    spec = {"width": 90, "height": 160, "fps": 12, "beats": plan, "pics": pics, "colour": [40, 150, 255], "rival": [240, 40, 60], "key": "green"}
    (tmp_path / "spec.json").write_text(json.dumps(spec), encoding="utf-8")
    p = subprocess.run([sys.executable, "-X", "utf8", str(engines.ACTION_ENGINE), "render", "--spec", str(tmp_path / "spec.json"), "--pics", str(tmp_path), "--out-dir", str(tmp_path / "out"),
                        "--ffmpeg", ffmpeg.binaries()[0], "--workers", "2"], capture_output=True, text=True, encoding="utf-8", timeout=240)
    assert p.returncode == 0, p.stdout[-600:] + p.stderr[-600:]
    got = json.loads(p.stdout.split("NMRESULT ", 1)[1].splitlines()[0])
    film = ffmpeg.probe(tmp_path / "out" / "action.mp4")
    assert got["frames"] == 120 and abs(film["duration"] - 10) < 0.15 and (film["width"], film["height"]) == (90, 160) and [n for n, _d in got["beats"]] == [b["name"] for b in plan]
    with wave.open(str(tmp_path / "out" / "action.wav")) as w:
        rate, sound = w.getframerate(), np.frombuffer(w.readframes(w.getnframes()), "<i2").reshape(-1, 2).mean(1) / 32768
    assert abs(len(sound) / rate - 10) < 0.05
    at, t = {}, 0.0
    for b in plan:
        at[b["name"]] = t; t += b["seconds"]
    loud = lambda a, b: float(np.sqrt((sound[int(a * rate):int(b * rate)] ** 2).mean()))      # noqa: E731
    assert loud(at["flash"] + 0.05, at["impact"] - 0.02) < 0.15 * loud(at["impact"] + 0.30, at["impact"] + 0.60)


def test_a_beat_without_its_drawing_gives_its_time_to_the_others(tmp_path):
    """آزمون: ضربی که نقاشی ندارد کنار می‌رود، ولی طولِ فیلم همان می‌ماند."""
    pytest.importorskip("cv2")
    sys.path.insert(0, str(engines.HERE))
    try:
        import action_engine
    finally:
        sys.path.remove(str(engines.HERE))
    pics = _drawings(tmp_path)
    scene = action_engine.Scene({"width": 90, "height": 160, "pics": {k: v for k, v in pics.items() if k not in ("foe", "stare")}}, str(tmp_path))
    plan = action_engine.usable(action_shots.beats(10, True), scene)
    assert "face_off" not in dict(plan) and "stare" not in dict(plan) and abs(sum(d for _n, d in plan) - 10) < 0.01


def test_the_worker_task_is_known_everywhere(monkeypatch):
    """آزمون: کار روی پردازنده است، توانش پرسیده می‌شود و سیستمی که موتور ندارد خطای روشن می‌دهد."""
    assert "image.action" in compute.CPU_ONLY and capabilities.needs_for("image.action", {}) == [engines.ACTION] and executors.EXECUTORS["image.action"] is executors.run_image_action
    monkeypatch.setenv("INSTAI_ACTION", "0")
    assert engines.action() is None
    with pytest.raises(executors.ProviderError) as e:
        executors.run_image_action({"pics": {"fly": "fly.png"}}, SimpleNamespace())
    assert e.value.code == "not_ready"


def test_the_sound_of_the_action_is_on_the_timeline_only_with_its_clip(monkeypatch):
    """آزمون: صدای نبرد درست سرِ نمای خودش می‌آید، زیرِ گفتار آرام‌تر است و در پیش‌نمایش (که کلیپ ندارد) نیست."""
    row = SimpleNamespace(path="a.wav", duration_sec=5.0)
    query = SimpleNamespace(order_by=lambda *_: SimpleNamespace(first=lambda: row))
    monkeypatch.setattr(action_shots, "Asset", SimpleNamespace(objects=SimpleNamespace(filter=lambda **_: query)))
    monkeypatch.setattr(action_shots.asset_storage, "storage", SimpleNamespace(exists=lambda p: True, path_for=lambda p: Path("/m") / p))
    shots = [_shot(pk=1, technique="wan_i2v"), _shot(pk=2), _shot(pk=3, narration="و ضربهٔ آخر!")]
    specs = [SimpleNamespace(key=str(s.pk), video="x.mp4") for s in shots]
    timeline = [{"start": 0.0, "end": 4.0}, {"start": 4.0, "end": 9.0}, {"start": 9.0, "end": 13.0}]
    got = action_shots.sounds(None, specs, timeline, shots)
    assert [(t["start"], t["end"], t["duck"]) for t in got] == [(4.0, 9.0, False), (9.0, 13.0, True)] and got[1]["gain_db"] < got[0]["gain_db"]
    specs[1].video = None
    assert len(action_shots.sounds(None, specs, timeline, shots)) == 1


def test_the_rival_of_a_fight_is_the_creature_of_the_film():
    """آزمون: «unseen enemy» در نمای نبرد همان دیوی می‌شود که در نماهای دیگر دیده شده؛ فیلمی که حریفش آدم است یا نبردی که حریف دارد دست نمی‌خورد."""
    demon, hero = "a gigantic demon made of black smoke with four glowing white eyes", "a young man with messy black hair and a long dark blue coat"
    fight = {"technique": "action", "image_prompt": f"Main character: {hero}. He throws a burning chain at an unseen enemy in a dark street"}
    board = {"scenes": [{"shots": [{"technique": "still_kenburns", "image_prompt": f"Main character: {demon}. The demon walks down a dark street"}, fight]}]}
    assert fights.same_rival(board) == 1 and "unseen" not in fight["image_prompt"]
    s = action_shots.scene_of(_shot(image_prompt=fight["image_prompt"]))
    assert s["who"] == hero and s["foe"] == demon and s["place"] == "a dark street"
    assert fights.same_rival(board) == 0
    alone = {"scenes": [{"shots": [{"technique": "still_kenburns", "image_prompt": f"Main character: {hero}. He walks"}, {"technique": "action", "image_prompt": "He punches an unseen enemy"}]}]}
    assert fights.same_rival(alone) == 0 and "unseen" in alone["scenes"][0]["shots"][1]["image_prompt"]
