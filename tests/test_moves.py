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


def test_news_pictures_follow_the_sport():
    assert "racing bicycles" in news.picture_of({"title": "قهرمانی سپاهان در لیگ برتر ترای‌اتلون باشگاه‌های کشور"}, "a man")
    assert news.picture_of({"title": "تیم ملی والیبال"}, "a volleyball over the net") == ""


def test_foreign_letters_leave_persian_text():
    assert native_letters("با \u0427غر تمرین کنید.") == "با چغر تمرین کنید."
    assert native_letters("این پمپ \u9ad8\u54c1\u8d28 است.") == "این پمپ است."
    assert native_letters("Привет, мир") == "Привет, мир"
    assert runner.extract_json('{"a": "با \u0427غر"}') == {"a": "با چغر"}
