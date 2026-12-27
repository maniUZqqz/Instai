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
    assert "An Iranian man" in shots[0]["image_prompt"] and "flat illustration" in shots[0]["image_prompt"]
    assert "volleyball" in shots[1]["image_prompt"] and shots[2]["image_prompt"] == "a sunrise"


def test_news_pictures_follow_the_sport():
    assert "racing bicycles" in news.picture_of({"title": "قهرمانی سپاهان در لیگ برتر ترای‌اتلون باشگاه‌های کشور"}, "a man")
    assert news.picture_of({"title": "تیم ملی والیبال"}, "a volleyball over the net") == ""


def test_foreign_letters_leave_persian_text():
    assert native_letters("با \u0427غر تمرین کنید.") == "با چغر تمرین کنید."
    assert native_letters("این پمپ \u9ad8\u54c1\u8d28 است.") == "این پمپ است."
    assert native_letters("Привет, мир") == "Привет, мир"
    assert runner.extract_json('{"a": "با \u0427غر"}') == {"a": "با چغر"}
