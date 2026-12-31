"""حرکت‌های بدنیِ آماده، تصویرِ جور با گفتار و حرفِ بیگانه؛ همتای `services/tests_moves.py` در NM 4.56.

Checked body movements, pictures that match the narration, foreign letters: parity with NMarketing 4.56."""
from instai.agents import moves, roles, runner
from instai.agents.promise import promised_points
from instai.ideabank import news
from instai.publishing.fatext import native_letters

TITLE = "سه حرکتِ کششی بعد از تمرین"


def test_only_a_movement_order_gets_movements():
    got = moves.for_objective(TITLE, 3)
    assert len(got) == 3 and all(t.exact and t.picture for t in got)
    assert got != moves.for_objective(TITLE, 3, seed=2)
    for other in ("سه اشتباهِ رایج در اسکات", "یک حرکت برای کمردرد", "سه روش برای گرم کردنِ غذا", "سه رازِ یک شهرِ گمشده"):
        assert moves.for_objective(other, 3) == []
    story = ("دفترچهٔ سینا سینا بعد از چند هفته تمرین می‌گوید هیچ تغییری نکرده و می‌خواهد ول کند. آرش دفترچهٔ تمرینِ خودِ سینا را باز می‌کند: "
             "وزنه‌ای که روزِ اول سنگین بود، امروز گرم کردنش است. بنویس تا ببینی.")
    assert moves.for_objective(story, 3, "باشگاهِ بدن‌سازی") == []                # داستان است، نه آموزشِ حرکت
    assert moves.for_objective(story + " آخرش سه حرکتِ گرم کردن یاد بده.", 3, "باشگاهِ بدن‌سازی")


def test_the_script_says_the_checked_moves_word_for_word():
    meta = {"language": "fa", "episode": {"title": TITLE, "number": 1}, "premise": "تمرین و سلامت"}
    checked = roles._checked_moves(meta, promised_points(TITLE))
    script = {"blocks": [{"text": "بعد از تمرین همین سه کار را بکنید.", "speaker": "راوی"}, {"text": "پشتِ ران را به سمتِ باسن بکشید.", "speaker": "راوی"}, {"text": "فردا ادامه می‌دهیم.", "speaker": "راوی"}]}
    roles._say_moves(script, checked)
    texts = [b["text"] for b in script["blocks"]]
    assert texts == ["بعد از تمرین همین سه کار را بکنید.", *[str(t) for t in checked], "فردا ادامه می‌دهیم."]
    assert roles._checked_moves({"language": "en", "episode": {"title": "3 stretches"}}, 3) == []


def test_the_shot_shows_what_is_said():
    tip = moves.for_objective(TITLE, 1)[0]
    shots = [{"narration": str(tip), "image_prompt": "a man ties his shoes"}, {"narration": "به گزارشِ ایسنا، تیم ملی والیبال قهرمان شد.", "image_prompt": "a man ties his shoes"},
             {"narration": "فردا ادامه می‌دهیم.", "image_prompt": "a sunrise"}]
    assert roles._show_what_is_said({"scenes": [{"title": "x", "shots": shots}]}, "flat illustration") == 2
    assert "an Iranian man" in shots[0]["image_prompt"] and "flat illustration" in shots[0]["image_prompt"]
    assert "volleyball" in shots[1]["image_prompt"] and shots[2]["image_prompt"] == "a sunrise"


def test_a_movement_is_drawn_from_its_own_body_guide(monkeypatch, tmp_path, settings):
    """نمای «آرنج پشتِ سر» از راهنمای همان حرکت ساخته می‌شود و نمای دیگر دست نمی‌خورد / parity with NM `test_every_movement_has_its_own_body_guide`."""
    from types import SimpleNamespace

    from PIL import Image

    from instai.production import hero

    assert len({m[4] for m in moves.MOVES}) == len(moves.MOVES)
    for _kind, _parts, _text, picture, name in moves.MOVES:
        assert moves.guide_for(f"{moves._MAN} {picture}, flat illustration").name == f"{name}.jpg"
    settings.MEDIA_ROOT = str(tmp_path)
    monkeypatch.setattr(hero.compute, "workflow_available", lambda wid: wid == "flux_dev_fp8_img2img")
    base = {"prompt": "p", "negative_prompt": "", "seed": 1, "width": 640, "height": 360, "steps": 12}
    wid, inputs, files, _note = hero.move_guide_inputs(SimpleNamespace(image_prompt=f"{moves._MAN} {moves.MOVES[8][3]}"), base)
    assert (wid, inputs["image"], inputs["denoise"], inputs["width"]) == ("flux_dev_fp8_img2img", "@input:ref.png", moves.GUIDE_DENOISE, 640)
    with Image.open(files["ref.png"]) as im:
        assert im.size == (640, 360) and im.getpixel((0, 0)) != (0, 0, 0)
    assert hero.move_guide_inputs(SimpleNamespace(image_prompt="a sunrise"), base) is None
    monkeypatch.setattr(hero.compute, "workflow_available", lambda wid: False)
    assert hero.move_guide_inputs(SimpleNamespace(image_prompt=f"{moves._MAN} {moves.MOVES[8][3]}"), base) is None


def test_the_same_man_stays_through_the_movement_shots(monkeypatch, tmp_path, settings):
    """نمای دومِ همان آدم کنارِ کی‌فریمِ آمادهٔ نمای اول کشیده و بعد جدا می‌شود؛ ترتیبِ ساخت همین را ممکن می‌کند / parity with NM `same_person`."""
    from types import SimpleNamespace

    from PIL import Image

    from instai.production import hero, same_person
    from instai.providers.comfy.workflows import get_workflow

    settings.MEDIA_ROOT = str(tmp_path)
    a, b, c = (SimpleNamespace(pk=i, technique="wan_i2v", image_prompt=f"{moves._MAN} {moves.MOVES[i][3]}, soft daylight") for i in (1, 2, 3))
    other = SimpleNamespace(pk=9, technique="wan_i2v", image_prompt="a sunrise over a lake")
    talk = SimpleNamespace(pk=8, technique="talking_video", image_prompt=a.image_prompt)
    rows, have = [a, other, b, c, talk], {}
    picture = lambda s: have.get(s.pk)                                                # noqa: E731
    assert same_person.look_of(a) == same_person.look_of(b) != "" and same_person.look_of(other) == same_person.look_of(talk) == ""
    assert same_person.waves(rows, rows, picture) == [[a, other, talk], [b, c]]         # اول یک نفر، بعد بقیه از روی او
    assert same_person.earlier(b, rows, picture) is None
    Image.new("RGB", (448, 800), (200, 0, 0)).save(tmp_path / "a.png")
    have[1] = tmp_path / "a.png"
    assert same_person.waves([b, c], rows, picture) == [[b, c]]                        # عکسِ آماده هست: هم‌زمان ساخته می‌شوند
    found = same_person.earlier(b, rows, picture)
    assert found == (a, have[1])
    monkeypatch.setattr(hero.compute, "workflow_available", lambda wid: True)
    base = {"prompt": f"{b.image_prompt}, flat style", "negative_prompt": "", "seed": 1, "width": 448, "height": 800, "steps": 12}
    wid, inputs, files, _note = hero.move_guide_inputs(b, base, found)
    assert (wid, inputs["width"], inputs["height"]) == (same_person.WORKFLOW, 896, 800) and inputs["prompt"].count("an Iranian man") == 1 and "flat style" in inputs["prompt"]
    assert moves.MOVES[1][3] in inputs["prompt"].split("Right picture:")[0] and moves.MOVES[2][3] in inputs["prompt"].split("Right picture:")[1]
    graph = get_workflow(wid).build(inputs)
    assert graph["12"]["inputs"]["image"] == "@input:mask.png" and graph["2"]["inputs"]["latent_image"] == ["13", 0]
    with Image.open(files["pair.png"]) as im, Image.open(files["mask.png"]) as mask:
        assert im.size == mask.size == (896, 800) and im.getpixel((10, 400)) == (200, 0, 0)
        assert mask.getpixel((10, 400)) == (0, 0, 0) and mask.getpixel((880, 400)) == (255, 255, 255)
    double = Image.new("RGB", (896, 800), (200, 0, 0))
    double.paste((0, 0, 200), (448, 0, 896, 800))
    double.save(tmp_path / "both.png")
    same_person.cut(tmp_path / "both.png", 832, 1472)
    with Image.open(tmp_path / "both.png") as im:
        assert im.size == (832, 1472) and im.getpixel((5, 5)) == (0, 0, 200)
    assert same_person.half_size(832, 1472) == (672, 1184) and same_person.half_size(448, 800) == (448, 800)
    monkeypatch.setattr(hero.compute, "workflow_available", lambda wid: wid == "flux_dev_fp8_img2img")
    assert hero.move_guide_inputs(b, base, found)[0] == "flux_dev_fp8_img2img"         # گره‌های تازه نیست ⇒ راهِ قبلی


def test_a_wrong_pose_is_seen():
    """آرنجِ پایین‌افتاده با راهنما نمی‌خواند؛ جابه‌جاییِ چپ و راست در نیم‌رخ ایراد نیست / parity with NM `services/tests_pose_check.py`."""
    from types import SimpleNamespace

    from instai.production import pose_check, pose_match

    spots = {5: (60, 60), 6: (30, 60), 7: (64, 85), 8: (8, 66), 9: (66, 110), 10: (4, 38), 11: (55, 110), 12: (35, 110), 13: (56, 145), 14: (34, 145), 15: (57, 180), 16: (30, 178)}
    body = lambda **m: [[*{**spots, **{int(k[1:]): v for k, v in m.items()}}.get(i, (45, 30)), 0.9] for i in range(17)]      # noqa: E731
    assert pose_match.compare(body(), body(p8=(9, 70), p10=(3, 42)))["worst"] < 15
    assert pose_match.compare(body(), body(p8=(22, 88), p10=(12, 66)))["worst"] > pose_check.LIMIT
    turned = body()
    for a in (5, 7, 9, 11, 13, 15):
        turned[a], turned[a + 1] = turned[a + 1], turned[a]
    assert pose_match.compare(body(), turned)["worst"] < 5
    assert pose_check.guide_of(SimpleNamespace(technique="wan_i2v", image_prompt=f"{moves._MAN} {moves.MOVES[2][3]}")).name == "doorchest.jpg"
    assert pose_check.guide_of(SimpleNamespace(technique="talking_video", image_prompt=f"{moves._MAN} {moves.MOVES[2][3]}")) is None


def test_a_held_movement_is_judged_to_the_end():
    """سری که وسطِ «نگه دارید» صاف می‌شود نما را از نو می‌سازد؛ حرکتِ تکراری آزاد است / parity with NM `Held`."""
    from instai.production import guard_core as core

    spots = {0: (45, 42), 1: (49, 33), 2: (40, 38), 5: (60, 60), 6: (30, 60), 7: (64, 85), 8: (8, 66), 9: (66, 110), 10: (4, 38), 11: (55, 110), 12: (35, 110), 13: (56, 145), 14: (34, 145)}
    kp = lambda s: [[*s.get(i, (45, 30)), 0.9] for i in range(17)] + [[0, 0, 0.0]] * 116      # noqa: E731
    row = lambda s: {"people": [{"box": [0, 0, 90, 200], "score": 0.9, "kp": kp(s)}], "faces": [], "objects": [], "flow": {"bad": 0.0}}      # noqa: E731
    film = {"fps": 16, "width": 90, "height": 200, "frames": [row(spots) if i < 30 else row({**spots, 1: (49, 35), 2: (40, 35)}) for i in range(80)]}
    assert core.plan_repair(core.analyze(film, hold=True), need_seconds=4.8).action == core.REGENERATE
    assert core.plan_repair(core.analyze(film), need_seconds=4.8).action == core.ACCEPT
    held = {m[4]: moves.held(f"{moves._MAN} {m[3]}") for m in moves.MOVES}
    assert held["neck"] and held["doorchest"] and not held["squat"] and not held["circles"]


def test_news_pictures_follow_the_sport():
    assert "racing bicycles" in news.picture_of({"title": "قهرمانی سپاهان در لیگ برتر ترای‌اتلون باشگاه‌های کشور"}, "a man")
    assert news.picture_of({"title": "تیم ملی والیبال"}, "a volleyball over the net") == ""


def test_foreign_letters_leave_persian_text():
    assert native_letters("با \u0427غر تمرین کنید.") == "با چغر تمرین کنید."
    assert native_letters("این پمپ \u9ad8\u54c1\u8d28 است.") == "این پمپ است."
    assert native_letters("Привет, мир") == "Привет, мир"
    assert runner.extract_json('{"a": "با \u0427غر"}') == {"a": "با چغر"}


def test_the_named_body_part_comes_first_and_one_means_one():
    """«گردن و شانه، پشتِ میز» اول گردن می‌آورد نه لگن؛ «یک حرکت» فقط یکی است / parity with NM `_nearness`."""
    asked = moves.for_objective("سه حرکتِ کششی برای گردن و شانه، برای کارمندِ پشتِ میز", 3, "ورزش")
    assert "گوش را آرام به سمتِ شانه" in str(asked[0]) and len(asked) == 3
    one = moves.for_objective("آموزشِ یک حرکتِ کششیِ ساده برای گردن و شانهٔ کارمندِ پشتِ میز", 3, "ورزش")
    assert len(one) == 1 and one[0] == asked[0]
