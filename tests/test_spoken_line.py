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
    assert w("The man, wearing a red coat and a hat, points at a pot.") == "The man points at a pot."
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


def test_a_silent_shot_takes_the_second_sentence():
    """نمای خالیِ وسط جملهٔ دومِ نمای پیش را می‌گیرد، نمای خالیِ آخر می‌رود؛ هیچ واژه‌ای کم نمی‌شود و تیزرِ بی‌کلام دست نمی‌خورد."""
    from instai.agents.storyboard_builder import share_lines

    said = ["سلام به شما.", "امروز یک باورِ غلط را با هم می‌بینیم.", "در بعضی موارد حتی می‌تواند مفید باشد! اگر بینیِ شما گرفته باشد با دهانِ باز راحت‌تر نفس می‌کشید.", "", "اگر همیشه این‌طور می‌خوابید با پزشک حرف بزنید.", ""]
    board = _board(*[f"A person in a bedroom, picture {n}." for n in range(6)])
    for shot, line in zip(board["scenes"][0]["shots"], said):
        shot.update(narration=line, speaker="راوی", duration_sec=3.0)
    assert share_lines(board) == {"shared": 1, "dropped": 1}
    shots = board["scenes"][0]["shots"]
    assert len(shots) == 5 and all(s["narration"] for s in shots)
    assert shots[2]["narration"].endswith("مفید باشد!") and shots[3]["narration"].startswith("اگر بینیِ شما")
    assert " ".join(s["narration"] for s in shots) == " ".join(x for x in said if x)
    quiet = _board("A pot.", "A leaf.", "A garden.")
    for shot, line in zip(quiet["scenes"][0]["shots"], ["بهار آمد. باغچه را سبز کنید و از همین امروز شروع کنید به کاشتنِ گل.", "", ""]):
        shot["narration"] = line
    assert share_lines(quiet) == {"shared": 0, "dropped": 0} and len(quiet["scenes"][0]["shots"]) == 3


def test_a_forgotten_line_comes_back():
    """جملهٔ جاافتادهٔ فیلم‌نامه سرِ جای خودش برمی‌گردد: معرفی بعد از سلام، دعوت در آخر؛ جملهٔ خیلی کوتاه به نمای کنارش می‌چسبد و استوری‌بوردِ کامل دست نمی‌خورد."""
    from instai.agents.storyboard_builder import restore_lines

    lines = ["سلام! به «افسانه‌های خواب» خوش آمدید.", "امروز باورِ غلطی را بررسی می‌کنیم که بسیاری از ما شنیده‌ایم.", "خوابیدن با دهانِ باز به خودیِ خود مضر نیست.",
             "در قسمتِ بعدی می‌بینیم چرا بسیاری با دهانِ باز می‌خوابند. منتظر بمانید!"]
    script = {"blocks": [{"text": x, "speaker": "راوی"} for x in lines]}
    board = _board("A desk.", "A bed.")
    for shot, line in zip(board["scenes"][0]["shots"], (lines[0], "خوابیدن با دهان باز، به خودی خود مضر نیست.")):
        shot["narration"] = line
    assert restore_lines(board, script) == 3
    shots = board["scenes"][0]["shots"]
    assert [s["narration"][:12] for s in shots] == [lines[0][:12], lines[1][:12], "خوابیدن با د", lines[3][:12]]
    assert shots[3]["narration"].endswith("منتظر بمانید!") and shots[1]["image_prompt"] == "" and shots[1]["speaker"] == "راوی"
    assert restore_lines(board, script) == 0 and len(shots) == 4


def test_the_framing_changes_from_shot_to_shot():
    """قاب‌ها یکی در میان عوض می‌شوند: اولی تمام‌قد، کارِ دست نیم‌تنه، حالتِ چهره نمای نزدیک؛ کسی که راه می‌رود یا خوابیده تمام‌قد می‌ماند و اندازهٔ گفته‌شده دست نمی‌خورد."""
    from instai.agents.storyboard_builder import vary_framing
    from instai.production.framing import kind

    board = _board("The character sits at a desk.", "The character points at a diagram.", "The character stands next to a shelf.", "The character winks at the viewer.",
                   "The character walks in a park.", "Over the shoulder of the man, a garden.", "A lamp on a table.", "The character waves goodbye.")
    assert vary_framing(board) == 3
    assert [kind(s["image_prompt"]) for s in board["scenes"][0]["shots"]] == ["", "waist", "", "close", "", "shoulder", "", "waist"]
    assert board["scenes"][0]["shots"][6]["image_prompt"] == "A lamp on a table."


def test_no_made_up_logo_on_a_screen():
    """صفحه می‌ماند ولی نشانِ ساختگی نه."""
    from instai.agents.storyboard_builder import without_writing as w

    assert w("The character waves, standing in front of a screen displaying the channel logo. The scene is a studio.") == "The character waves, standing in front of a screen. The scene is a studio."


def test_a_shot_with_an_actor_is_a_picture():
    """نمای موشن‌گرافیک که شخصیت در آن کاری می‌کند تصویر می‌شود؛ نقاشیِ آدم هم تصویر است؛ نشانه و نمودار همان می‌ماند."""
    from instai.agents.storyboard_builder import actors_in_pictures

    board = _board("The character sits at a desk.", "The cartoon character looks concerned while pointing to a diagram.", "Three icons: a person sneezing, a mask, a nose.", "A stylized graphic depicting a person with allergies.")
    shots = board["scenes"][0]["shots"]
    for s in shots[1:]:
        s["technique"] = "motion_graphics"
    assert actors_in_pictures(board) == 2
    assert [s["technique"] for s in shots] == ["puppet_2d", "puppet_2d", "motion_graphics", "puppet_2d"]


def test_same_as_above_is_not_a_picture():
    """«Same as above» وصفِ نمای پیش را می‌گیرد؛ نمای بی‌گفتارِ تکراری برداشته و نمای بی‌گفتارِ دیگر کوتاه می‌شود."""
    from instai.agents.storyboard_builder import share_lines, spell_out

    board = _board("A doctor at a desk.", "Same as above.", "Same as before, seen from the window.", "A park.", "A bed.", "A lamp.")
    shots = board["scenes"][0]["shots"]
    assert spell_out(board) == 2
    assert [s["image_prompt"] for s in shots[:3]] == ["A doctor at a desk.", "A doctor at a desk.", "A doctor at a desk. Seen from the window."]
    for s, line in zip(shots, ("با پزشک مشورت کنید.", "", "سؤالِ خود را بپرسید.", "بعد قدم بزنید.", "", "شب خوب بخوابید.")):
        s.update(narration=line, duration_sec=7.0)
    assert share_lines(board) == {"shared": 0, "dropped": 1}
    left = board["scenes"][0]["shots"]
    assert len(left) == 5 and left[3]["narration"] == "" and left[3]["duration_sec"] == 2.0


def test_a_drawing_of_people_is_not_motion_graphics():
    """زنی که پشتِ میز نشسته و نقاشیِ کسی که خوابیده تصویرند؛ نمودار، نشانه و فهرست موشن‌گرافیک می‌ماند."""
    from instai.agents.storyboard_builder import actors_in_pictures

    board = _board("A friendly, young woman with bright pink hair and large, expressive eyes sits at a cozy desk. She holds a mug and smiles.", "A stylized illustration of a sleeping person in a calm bedroom.",
                   "Three separate icons in a row on a white background.", "A bar chart that grows.", "A bench in a park.")
    shots = board["scenes"][0]["shots"]
    for s in shots[:4]:
        s["technique"] = "motion_graphics"
    shots[4]["technique"] = "still_kenburns"
    assert actors_in_pictures(board, ["motion_graphics", "still_kenburns", "puppet_2d"]) == 2
    assert [s["technique"] for s in shots] == ["puppet_2d", "still_kenburns", "motion_graphics", "motion_graphics", "still_kenburns"]


def test_a_chart_without_a_said_number_is_a_picture():
    """«تحقیقات نشان می‌دهند که مضر نیست» عددی ندارد: نمودارش ساختگی می‌شد، پس تصویر است؛ با عدد، با خواستنِ نمودار و برای فهرست همان موشن‌گرافیک می‌ماند."""
    from instai.agents.storyboard_builder import actors_in_pictures

    board = _board(*["A line graph that slowly rises and falls."] * 3, "A checklist with three bars.")
    shots = board["scenes"][0]["shots"]
    for s, line in zip(shots, ("تحقیقات نشان می‌دهند که خوابیدن با دهان باز مضر نیست.", "هشت نفر از ده نفر شب‌ها با دهان باز می‌خوابند.", "این نمودار را ببینید.", "این سه کار را بکنید.")):
        s.update(technique="motion_graphics", narration=line)
    assert actors_in_pictures(board, ["motion_graphics", "still_kenburns", "puppet_2d"]) == 1
    assert [s["technique"] for s in shots] == ["still_kenburns", "motion_graphics", "motion_graphics", "motion_graphics"]


def test_an_extra_is_a_man_or_a_covered_woman():
    """«a doctor» در فیلمِ فارسی زنِ بی‌روسری کشیده شد؛ حالا جنسیت و پوششِ آدمِ فرعی گفته می‌شود و شخصیتِ فیلم دست نمی‌خورد."""
    from instai.agents.cast import extras

    him = "Main character: a man about 35 years old, with short dark hair and a grey t-shirt. "
    her = "Main character: a woman about 35 years old, with a neat lavender hijab. "
    assert extras(him + "The man sits in front of a doctor's desk as a doctor examines him.") == him + "The man sits in front of a doctor's desk as a male doctor examines him."
    assert extras("An expert points at a screen, another person nods.") == "A male expert points at a screen, another man nods."
    assert "a female nurse in a neat headscarf" in extras(him + "The man talks to a nurse while she writes on her pad.")
    assert "a woman in a neat headscarf" in extras(him + "The man gives a woman a flower.")
    assert "an old male doctor" in extras("The man listens to an old doctor.")
    assert "a female doctor" in extras("A pregnant woman talks to a doctor.")
    for same in (her + "The woman waves gently.", "A young male teacher writes.", "A woman in a green hijab holds a cup.", "A little girl holds a red ball.", "A cat sleeps on the sofa.", "Two hands hold a doctor's bag."):
        assert extras(same) == same


def test_people_have_natural_hair_and_no_fluids():
    """رنگِ صفحه روی مو و پوستِ آدم نمی‌نشیند و مایعِ بینی کشیده نمی‌شود؛ داستانِ موی صورتی همان می‌ماند."""
    from instai.agents.storyboard_builder import natural

    assert natural("A close-up of a worried face with pink hair, looking concerned.") == "A close-up of a worried face with dark hair, looking concerned."
    assert natural("A woman with bright pink long hair and mint-green eyes sits by a pink wall.") == "A woman with dark long hair and mint-green eyes sits by a pink wall."
    assert natural("A person is sleeping comfortably with their mouth open, while a cartoon nose is visibly blocked with a lavender-colored mucus. The person is lying in bed.") == \
        "A person is sleeping comfortably with their mouth open. The person is lying in bed."
    assert natural("A girl with pink hair smiles.", {"blocks": [{"text": "سارا موهای صورتی دارد."}]}) == "A girl with pink hair smiles."


def test_solid_things_and_trembling_stay_out_of_the_movement():
    """دیوار موج نمی‌خورد، دست نمی‌لرزد؛ برگ می‌تواند بلرزد."""
    from instai.agents.motions import grounded

    picture = "Waist-up shot. A person sits on a chair in a doctor's office with a mint-green wall and a potted plant."
    assert grounded("The person's shoulders slump further as they inhale shakily, a faint sheen of sweat appearing on their forehead, and a ripple passes through the mint-green wall's surface", picture) == \
        "The person's shoulders slump further as they inhale"
    assert grounded("The man raises his finger steadily towards the plant, a subtle twitch in his hand as he maintains eye contact, and a faint shimmer reflects off the paint", picture) == "The man raises his finger steadily towards the plant"
    assert grounded("The man at the desk nods slowly, a single leaf trembles in the pot", picture) == "The man at the desk nods slowly, a single leaf trembles in the pot"


def test_people_who_act_become_video():
    """از هر سه نمای آدم‌دار دو تا زنده است؛ نمای چندنفره، شیء و موشن‌گرافیک همان می‌ماند و بی مدلِ ویدیو چیزی عوض نمی‌شود."""
    from instai.agents.storyboard_builder import let_people_move

    texts = ("A young woman holds a bunny on a sofa.", "A man sits at a table in a cafe.", "A man drinks tea by a window.", "A vase on a table.", "A doctor talks to a patient; two people smile.", "A girl reads a book.")
    board = _board(*texts)
    shots = board["scenes"][0]["shots"]
    for s in shots:
        s["technique"] = "still_kenburns"
    assert let_people_move(board, ["still_kenburns"]) == 0
    assert let_people_move(board, ["still_kenburns", "puppet_2d", "wan_i2v"]) == 4
    assert [s["technique"] == "puppet_2d" for s in shots] == [True, True, True, False, False, True] or [s["technique"] for s in shots][3:5] == ["still_kenburns"] * 2


def test_a_picture_has_no_lines_and_no_copied_style():
    """خط و پیکانِ دورِ آدم و واژه‌های سبک که از ورودی کپی شده‌اند از وصف می‌روند."""
    from instai.agents.storyboard_builder import plain_picture

    assert plain_picture("A person sleeping with their mouth open, with lines emanating from their mouth pointing towards medical symbols (sleep apnea). A lamp is on.") == "A person sleeping with their mouth open. A lamp is on."
    assert plain_picture("Close-up of the woman, her expression serious, in a clinic. modern anime style, clean line art, soft bloom", "modern anime style, clean line art, soft bloom, airy") == \
        "Close-up of the woman, her expression serious, in a clinic."


def test_a_diagram_with_a_doctor_beside_it_stays_a_diagram():
    """نمودار که موضوعِ نماست موشن‌گرافیک می‌ماند، حتی اگر پزشکی کنارش باشد؛ کسی که خودش موضوع است تصویر می‌شود."""
    from instai.agents.storyboard_builder import actors_in_pictures

    board = _board("A stylized diagram illustrating the airways, a doctor pointing at the diagram.", "The doctor smiles while pointing to a diagram.", "A bench.")
    shots = board["scenes"][0]["shots"]
    shots[0]["technique"] = shots[1]["technique"] = "motion_graphics"
    assert actors_in_pictures(board, ["puppet_2d"]) == 1 and shots[0]["technique"] == "motion_graphics"


def test_two_people_only_nod():
    """نمای چندنفره حرکتِ آمادهٔ آرام می‌گیرد و از مدل پرسیده نمی‌شود."""
    from instai.agents import motions

    board = _board("Main character: a cartoon man, with grey hair. A doctor examines a patient in a bright room.")
    board["scenes"][0]["shots"][0]["technique"] = "puppet_2d"
    assert motions.fill(board, {}) == 1 and board["scenes"][0]["shots"][0]["motion"] == motions.TOGETHER


def test_the_closing_line_is_spoken():
    """دعوتِ آخرِ فیلم‌نامه بلوکِ پایانی می‌شود، مگر آن‌که بلوکی همان را گفته باشد."""
    from instai.agents.storyboard_builder import with_ending

    script = {"blocks": [{"speaker": "Narrator", "text": "با پزشک مشورت کنید."}], "cta": "در قسمت بعدی ببینید چرا با دهان باز می‌خوابیم."}
    assert [b["text"] for b in with_ending(script)["blocks"]] == ["با پزشک مشورت کنید.", script["cta"]] and with_ending(script)["blocks"][1]["speaker"] == "Narrator"
    assert len(script["blocks"]) == 1
    said = {**script, "blocks": [{"speaker": "n", "text": "در قسمت بعدی ببینید چرا با دهان باز می‌خوابیم. منتظر بمانید!"}]}
    assert with_ending(said) is said and with_ending({"blocks": script["blocks"], "cta": ""})["blocks"] == script["blocks"]


def test_the_wall_has_no_chart():
    """نمودارِ روی دیوارِ مطب نمی‌ماند (حروفش بی‌معنا درمی‌آمد)؛ نموداری که موضوع است «نقاشی» می‌شود و گلدانِ کنارِ دیوار می‌ماند."""
    from instai.agents.storyboard_builder import without_writing

    assert without_writing("A doctor examines a patient's throat in a brightly lit examination room, a chart with medical diagrams on the wall behind them.") == "A doctor examines a patient's throat in a brightly lit examination room."
    assert without_writing("The doctor points to a diagram of a nose. A plant stands against the wall.") == "The doctor points to a drawing of a nose. A plant stands against the wall."


def test_the_last_person_of_the_film_is_never_frozen():
    """آزمون: خداحافظیِ پایانِ فیلم حتی وقتی سهمِ نماهای زنده پر شده ویدیو می‌شود؛ نمای شیءِ بعد از آن همان می‌ماند."""
    from instai.agents.storyboard_builder import let_people_move

    board = _board("A man sits up in bed.", "A man drinks water.", "A man opens a window.", "The man smiles at the viewer and waves.", "A lamp on a table.")
    for s in board["scenes"][0]["shots"]:
        s["technique"] = "still_kenburns"
    assert let_people_move(board, ["still_kenburns", "puppet_2d"]) == 4
    assert [s["technique"] for s in board["scenes"][0]["shots"]] == ["puppet_2d"] * 4 + ["still_kenburns"]


@pytest.mark.parametrize("text, acts", [("Main character: a man in blue. The man closes the door.", True), ("The man peels an orange.", True), ("The woman is washing the dishes.", True), ("The man snores in bed.", True),
                                        ("The woman wears a blue scarf.", False), ("A woman with a blue scarf in a garden.", False), ("The man's hands on a table.", False), ("A lamp beside a bed.", False)])
def test_any_verb_of_a_person_is_an_action(text, acts):
    """آزمون: کارِ آدم از هر فعلی شناخته می‌شود، نه فقط از یک فهرستِ کوتاه؛ لباس، دست و چیزها کار نیست."""
    from instai.agents import storyboard_builder as b

    assert bool(b._ACTOR.search(text) or b._ACTS.search(text)) is acts
