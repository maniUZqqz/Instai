"""فقط آنچه گفته می‌شود به گوینده و زیرنویس می‌رسد (agents/spoken.py): یادداشت، برچسب و دستورِ صحنه بیرون می‌رود."""
from __future__ import annotations

import pytest

from instai.agents.spoken import clean_line


@pytest.mark.parametrize("said, want", [
    ("مانند آپنه خواب یا آلرژی. [ادعا: خشکیِ دهان - نیاز به بررسی دارد].", "مانند آپنه خواب یا آلرژی."),
    ("(موسیقیِ آرام) سلام! خوش آمدید.", "سلام! خوش آمدید."),
    ("راوی: سلام دوستان", "سلام دوستان"),
    ("سارا: من آمدم", "من آمدم"),
    ("**مهم:** آب بخورید", "مهم: آب بخورید"),
    ("*با هیجان* بیایید شروع کنیم!", "بیایید شروع کنیم!"),
    ("آب کافی بنوشید [منبع", "آب کافی بنوشید"),
    ("Sleep well (sfx: rain).", "Sleep well."),
    ("(مکث)", ""), ("[pause]", ""), ("", ""), (None, ""),
])
def test_notes_labels_and_directions_are_not_spoken(said, want):
    """آزمون: یادداشت و دستور گفته نمی‌شود."""
    assert clean_line(said, "سارا") == want


@pytest.mark.parametrize("said", [
    "سازمانِ جهانیِ بهداشت (WHO) می‌گوید ۷ ساعت کافی است.", "ویتامینِ د (که از آفتاب می‌آید) مهم است.", "ساعت ۷:۳۰ بیدار شوید", "سه چیز: آب، نور، خاک.", "صبر کنید...", "واقعاً؟!",
])
def test_ordinary_sentences_stay_as_they_are(said):
    """آزمون: جملهٔ معمولی، حتی با پرانتز و دونقطه، دست نمی‌خورد."""
    assert clean_line(said, "سارا") == said


def test_the_storyboard_never_carries_a_note_into_the_narration():
    """آزمون: در استوری‌بورد هم روایت پاک می‌شود."""
    from instai.agents.roles import normalize_storyboard

    sb = normalize_storyboard({"scenes": [{"shots": [{"technique": "still_kenburns", "duration_sec": 4, "narration": "بخوابید. [ادعا: بی‌منبع]"}]}]}, [])
    assert sb["scenes"][0]["shots"][0]["narration"] == "بخوابید."


def test_a_note_in_an_old_script_does_not_make_the_storyboard_look_incomplete():
    """آزمون: فیلم‌نامهٔ قدیمی که یادداشت دارد پوششِ استوری‌بورد را کم نشان نمی‌دهد (مدل بیهوده سه بار دوباره می‌نوشت)."""
    from instai.agents.roles import coverage

    script = {"blocks": [{"id": 1, "speaker": "", "text": "شب‌ها زود بخوابید. [ادعا: این موضوع هنوز محلِ بحثِ پژوهشگران است و باید بیشتر بررسی شود]"}]}
    assert coverage(script, {"scenes": [{"shots": [{"narration": "شب‌ها زود بخوابید."}]}]}) == 1.0


# ------------------------------------------------------------------ وصفِ عکسِ نماها

def test_a_backup_storyboard_gets_english_pictures_from_a_small_question(monkeypatch):
    """آزمون: استوری‌بوردِ یدکی وصفِ فارسی دارد؛ پرسشِ کوچک وصفِ انگلیسیِ همان جمله را می‌نویسد. نمودار و وصفِ درست دست نمی‌خورند و مدلِ ضعیف چیزی را خراب نمی‌کند."""
    from types import SimpleNamespace as NS

    from instai.agents import pictures
    from instai.agents.runner import AgentError
    from instai.agents.storyboard_builder import shots_from_script

    script = {"title": "خوابِ خوب", "blocks": [{"text": "شب‌ها یک ساعت پیش از خواب گوشی را کنار بگذارید."}, {"text": "یک لیوان آب کنارِ تخت باشد و پنجره را کمی باز کنید."}]}
    board = shots_from_script(script, fmt="recurring_character", language="fa", allowed=["still_kenburns"], style="soft anime")
    shots = [sh for sc in board["scenes"] for sh in sc["shots"]]
    assert all(pictures.unreadable(s["image_prompt"]) for s in shots)
    shots[1]["image_prompt"] = "Close-up of a glass of water on a bedside table"

    def answer(task, schema, *, system, user, meta, **k):
        """پاسخِ ساختگیِ مدل."""
        assert task == "pictures" and "خوابِ خوب" in user and "2. یک لیوان آب" in user
        return NS(data={"pictures": [{"shot": 1, "picture": "Waist-up shot of a man in a bedroom putting his phone face down on the bedside table under a warm lamp"}, {"shot": 2, "picture": "x"}]})

    monkeypatch.setattr(pictures, "call_json", answer)
    assert pictures.fill(board, {"script": script, "visual_style": "soft anime"}) == 1
    assert shots[0]["image_prompt"].startswith("Waist-up shot of a man") and shots[0]["image_prompt"].endswith("soft anime")
    assert shots[1]["image_prompt"].startswith("Close-up of a glass")
    board2 = shots_from_script(script, fmt="recurring_character", language="fa", allowed=["still_kenburns"])
    monkeypatch.setattr(pictures, "call_json", lambda *a, **k: (_ for _ in ()).throw(AgentError("weak")))
    assert pictures.fill(board2, {"script": script}) == 0


def test_a_presenter_is_not_drawn_as_a_puppet_and_holds_no_sign():
    """آزمون: «puppet» نامِ فن است نه وصفِ مجری؛ تابلوی دستِ مجری می‌رود و خودِ نما می‌ماند."""
    from instai.agents.storyboard_builder import no_puppets, without_writing

    assert no_puppets("The puppet character gestures towards the window.") == "The cartoon character gestures towards the window."
    assert no_puppets("a cartoon puppet with large eyes") == "a cartoon character with large eyes"
    assert "puppet" in no_puppets("a puppet on a stage", {"blocks": [{"text": "نمایشِ عروسکی شروع شد"}]})
    got = without_writing("The character winks at the camera, holding up a sign (To be continued!). They are back at the desk in the library.")
    assert got == "The character winks at the camera. They are back at the desk in the library."
    assert without_writing("A man waters a plant with a small can in a garden.") == "A man waters a plant with a small can in a garden."


def test_a_character_called_character_does_not_double_the_article():
    """آزمون: «The the character points» درست می‌شود."""
    from instai.agents.cast import write_in

    got = write_in("The character points to the bed.", [("a cartoon man with short hair, a blue shirt and black shoes", ["character"], "the character")])
    assert "the the" not in got.lower() and got.endswith("points to the bed.")


# ------------------------------------------------------------------ یک نفر در نمای یک‌نفره؛ نامِ فن در وصفِ عکس نه

def _board(*prompts):
    """استوری‌بوردِ کوچک با این وصف‌ها."""
    return {"scenes": [{"characters": [], "shots": [{"image_prompt": p, "technique": "puppet_2d"} for p in prompts]}]}


MAIN = "a cartoon man with large eyes, a round face, wearing a blue waistcoat and black shoes"
DOCTOR = "a middle-aged man with a kind face, short dark hair, wearing a white coat and black shoes"


def test_a_picture_of_one_person_gets_one_look():
    """شخصیتِ پیش‌نویسِ قبلی در نمایی که یک نفر دارد نوشته نمی‌شود؛ نمایی که واقعاً دو نفر دارد هر دو را می‌گیرد."""
    from instai.agents import cast

    board = _board("The cartoon character sits at a wooden desk in a library.", "The cartoon character leans forward and looks at the viewer.",
                   "The cartoon character talks to a pharmacist behind the counter.")
    people = [{"name": "Host", "called": [], "short": "the cartoon character", "look": MAIN, "shots": [1, 2, 3]},
              {"name": "pharmacist", "called": ["pharmacist"], "short": "the man", "look": DOCTOR, "shots": [1, 2, 3]}]
    out = cast.apply(board, people, {"pharmacist": DOCTOR})
    shots = board["scenes"][0]["shots"]
    assert ["Second character" in s["image_prompt"] for s in shots] == [False, False, True]
    assert all(s["image_prompt"].startswith("Main character: a cartoon man") for s in shots)
    assert {c["name"]: c["shots"] for c in out} == {"Host": [1, 2, 3], "pharmacist": [3]}


def test_the_named_one_wins_when_only_one_fits():
    """وقتی یک جا هست، کسی می‌ماند که نامش در وصف آمده."""
    from instai.agents import cast

    board = _board("The pharmacist arranges boxes on a shelf.", "The pharmacist smiles.", "The cartoon character waves.", "The cartoon character sits.")
    people = [{"name": "Host", "called": [], "short": "the cartoon character", "look": MAIN, "shots": [1, 2, 3, 4]},
              {"name": "pharmacist", "called": ["pharmacist"], "short": "the man", "look": DOCTOR, "shots": [1, 2]}]
    cast.apply(board, people)
    shots = board["scenes"][0]["shots"]
    assert "white coat" in shots[0]["image_prompt"] and "waistcoat" not in shots[0]["image_prompt"]
    assert "waistcoat" in shots[2]["image_prompt"]


def test_no_technique_name_in_a_picture():
    """نامِ فن و اثرِ تدوین از وصفِ عکس می‌رود؛ وصفِ معمولی دست نمی‌خورد."""
    from instai.agents.storyboard_builder import without_technique as w

    assert w("Still Ken Burns effect on a vintage illustration of a person asleep.") == "A vintage illustration of a person asleep."
    assert w("Motion graphics: Three icons appear one after another.") == "Three icons appear one after another."
    assert w("wan_i2v: A quick, stylized animation of sleeping people.") == "A quick, stylized animation of sleeping people."
    assert w("A bedroom at night, with a slow Ken Burns zoom.") == "A bedroom at night."
    for plain in ("A person lying in bed with a blocked nose.", "Slow morning light over a garden.", "Still water in a glass on the table."):
        assert w(plain) == plain
    assert w("Ken Burns effect") == "Ken Burns effect"


def test_the_registered_look_is_the_only_look():
    """وقتی ظاهرِ شخصیت از پیش ثبت شده، مو و لباسی که وصفِ همین نما تازه ساخته برداشته می‌شود؛ شخصیتِ تازه دست نمی‌خورد."""
    from instai.agents import cast

    w = cast.without_own_look
    assert w("A friendly character with bright pink hair and mint green eyes sits at a wooden desk.") == "A friendly character sits at a wooden desk."
    assert w("The man, wearing a red coat and a hat, points at a pot.") == "The man, points at a pot." or "red coat" not in w("The man, wearing a red coat and a hat, points at a pot.")
    assert w("The man wearing a grey suit is standing by the window.") == "The man is standing by the window."
    for plain in ("The character sits at a desk with a cup of tea.", "The man stands with a rake in a garden."):
        assert w(plain) == plain
    board = _board("A character with pink hair sits at a desk in a library.", "The character waves at the viewer from the desk.")
    person = [{"name": "Host", "called": [], "short": "the character", "look": MAIN, "shots": [1, 2]}]
    cast.apply(board, person, {"Host": MAIN})
    assert "pink" not in board["scenes"][0]["shots"][0]["image_prompt"]
    fresh = _board("A character with pink hair sits at a desk in a library.", "The character waves at the viewer from the desk.")
    cast.apply(fresh, person)
    assert "pink hair" in fresh["scenes"][0]["shots"][0]["image_prompt"]


def test_nothing_is_left_of_a_removed_sign():
    """بعد از حذفِ تابلو، دنباله‌اش («written on it …») و کارِ خودِ تابلو هم می‌رود."""
    from instai.agents.storyboard_builder import without_writing as w

    assert w("The character winks at the camera written on it in a playful font.") == "The character winks at the camera."
    assert w("The character winks, the sign briefly rotates, and the camera gently pans to the right.") == "The character winks, and the camera gently pans to the right."
    assert w("A gardener waters the leaves in the morning.") == "A gardener waters the leaves in the morning."
