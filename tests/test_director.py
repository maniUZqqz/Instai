"""آزمونِ کارگردانِ هنری (agents/director.py) با جواب‌های واقعیِ gemma3:12b (tests/samples/director_answers.json، ۱۴۰۵/۱۰/۰۸ و ۰۹): هر جمله یک عکسِ ساده با همان آدم‌ها، و خطاهایی که خودِ مدل کرده بود."""
from __future__ import annotations

import json
import re
from pathlib import Path

import pytest

from instai.agents import cast, director
from instai.agents.storyboard_builder import without_writing
from instai.providers.base import LLMResult

FILMS = {f["film"]: f for f in json.loads((Path(__file__).parent / "samples" / "director_answers.json").read_text(encoding="utf-8"))}
LATIN_ONLY = re.compile("^[^\u0600-\u06ff]*$")


class Said:
    """مدلی که همان جواب‌های واقعی را به ترتیب می‌دهد و پرسش‌ها را نگه می‌دارد."""
    name, model, resource = "ollama", "gemma3:12b", "gpu"

    def __init__(self, answers):
        self.answers, self.questions = answers, []

    def generate(self, messages, **_kw):
        """جوابِ بعدی؛ بعد از آخری همان آخری."""
        self.questions.append(messages)
        a = self.answers[min(len(self.questions), len(self.answers)) - 1]
        return LLMResult(text=a if isinstance(a, str) else json.dumps(a, ensure_ascii=False), provider=self.name, model=self.model)


def today(answer, shots):
    """جوابی که پیش از «سه لحظه» ضبط شده، به شکلِ امروز: یک لحظه سه بار (تکراری شمرده نمی‌شود) و بی عکسِ جمله‌هایی که نمودار دارند."""
    a = json.loads(answer) if isinstance(answer, str) else dict(answer)
    if "moments" not in a:
        a["moments"] = [a.pop("moment")] * 3
        a["pictures"] = [p for p, s in zip(a["pictures"], shots) if s["technique"] != "motion_graphics"]
    return a


def filmed(film: str, **more):
    """فیلم را از میانِ کارگردان رد می‌کند. خروجی: (نماها، آدم‌ها، آن‌ها که می‌مانند، مدل)."""
    f = FILMS[film]
    shots = [{"narration": s["line"], "speaker": s.get("speaker", ""), "technique": s.get("technique") or "still_kenburns", "image_prompt": "", "description": ""} for s in f["shots"]]
    meta = {"language": "fa", "script": {"title": f["title"]}, "visual_style": "modern anime style", "narrator_gender": f["voice"], "known_looks": f["known"], "page_people": f["page_people"], **more}
    said = Said([today(a, shots) for a in f["answers"]])
    board = {"scenes": [{"title": "s", "shots": shots}]}
    people = director.direct(board, meta, said)
    return shots, people, director.settle_cast(board, people, meta) if people else [], said


def own(prompt: str) -> str:
    """وصفِ خودِ نما، بی جمله‌های ظاهر."""
    return re.sub(r"(?:Main|Second|Third) character: [^.]*\. ", "", prompt)


@pytest.mark.parametrize("film", sorted(FILMS))
def test_every_line_gets_one_plain_picture_of_the_same_people(film):
    """آزمون: با جوابِ واقعیِ مدل، هر نما وصفِ انگلیسیِ کشیدنی، شرحِ فارسی و همان ظاهرِ ثابت را دارد؛ شناسه و نامِ فارسی به مدلِ عکس نمی‌رسد."""
    shots, people, kept, _said = filmed(film)
    looks = [p["look"] for p in people]
    assert 1 <= len(people) <= 3 and len(set(looks)) == len(looks) and kept
    for s in shots:
        if s["technique"] == "motion_graphics":
            assert not s["image_prompt"]
            continue
        text = own(s["image_prompt"])
        assert LATIN_ONLY.match(s["image_prompt"]) and not re.search(r"\bP[1-3]\b", s["image_prompt"]) and len(text.split()) >= 6
        assert not director._NOT_A_PHOTO.search(text), text
        assert any(look in s["image_prompt"] for look in looks), s["image_prompt"]
        assert re.search("[\u0600-\u06ff]", s["description"]) and "P1" not in s["description"] and s["description"] != s["narration"]


def test_the_model_hears_what_was_wrong_and_the_last_fault_is_mended_here():
    """آزمون: ایرادها با شمارهٔ عکس به مدل برمی‌گردد؛ دفترِ بازی که در جوابِ دوم هم ماند و لحظهٔ فیلم کنارش بود، جای خود را به مجری داد."""
    shots, _people, _kept, said = filmed("3")
    assert len(said.questions) == 2
    told = " ".join(m["content"] for m in said.questions[1])
    assert "picture 2 shows 'notebook'" in told and "picture 6 asks for 'diagram'" in told
    assert "looks into the camera and explains" in own(shots[1]["image_prompt"]) and own(shots[2]["image_prompt"]).startswith("The woman lies asleep on her back in bed with her mouth open")


def test_signs_of_something_do_not_empty_the_picture():
    """آزمون: «showing signs of …» تابلو نیست؛ پیش‌تر پاک‌سازیِ تابلوها جمله را می‌انداخت و فقط «Wide shot» با جای نما می‌ماند."""
    shots, *_ = filmed("3")
    assert "The woman looks tired and rubs her eyes" in without_writing(shots[5]["image_prompt"]) and "sign" not in own(shots[5]["image_prompt"])
    assert without_writing("Wide shot. The man points to a sign with a smile. A sign hangs behind him. In a shop.") == "Wide shot. The man points to a sign with a smile. In a shop."


def test_the_name_of_a_thing_is_not_the_name_of_a_person():
    """آزمون: «Turkish coffee pot» و «Arabica beans» کسی نیست؛ «Pashmak sits» و «Poshmak, the white cat,» همان پشمک است."""
    people = [{"id": "P1", "persian_name": "پشمک", "look": "a chubby white cat"}, {"id": "P2", "persian_name": "همراه", "look": "a woman in a blue blouse"}]
    assert director._names([{"picture": "P2 slowly pours hot water into a Turkish coffee pot", "who": ["P2"]}, {"picture": "P2 grinds fresh Arabica beans with Turkish sugar", "who": ["P2"]}], people) == {}
    assert director._names([{"picture": "Pashmak sits on the sill", "who": ["P1"]}, {"picture": "P2 looks at Pashmak.", "who": ["P2", "P1"]}], people) == {"Pashmak": "P1"}
    assert director._names([{"picture": "Poshmak, the white cat, sleeps", "who": []}], people) == {"Poshmak": "P1"}
    shots, *_ = filmed("c")
    assert "Turkish coffee pot" in shots[3]["image_prompt"] and "woman coffee" not in shots[3]["image_prompt"]


def test_the_other_side_of_a_talk_has_his_own_face():
    """آزمون: «gestures for a man to sit» در گفت‌وگوی دو شخصیتِ نام‌دار همان مشتری است و ظاهرِ خودش را می‌گیرد؛ در فیلمِ مجری‌دار «a man» غریبه می‌ماند."""
    shots, people, kept, _ = filmed("دیالوگ")
    man = next(p["look"] for p in people if p["short"] == "the man")
    assert man in shots[1]["image_prompt"] and "gestures for the man to sit" in shots[1]["image_prompt"] and {p["name"] for p in kept} == {"رضا", "سارا"}
    two = {"P1": {"short": "the man", "look": ""}, "P2": {"short": "the woman", "look": ""}}
    assert director._also_seen("P2 listens to a man in a white coat", ["P2"], two, True) == ("P2 listens to a man in a white coat", ["P2"])
    assert director._also_seen("P2 talks to a man", ["P2"], two, False) == ("P2 talks to a man", ["P2"])
    pair = {"P1": {"short": "the cat"}, "P2": {"short": "the sparrow"}}
    assert director._also_seen("P1 looks at the sparrow with a gentle smile", ["P1"], pair, False) == ("P1 looks at P2 with a gentle smile", ["P1", "P2"])


def test_a_place_agrees_with_what_is_seen():
    """آزمون: گنجشکِ لبهٔ پنجره در همان اتاق است و همان‌جا می‌ماند؛ پرنده در آسمان؛ رنگین‌کمانِ روی دیوار بیرون نیست؛ آسمان از وسطِ اتاق دیده نمی‌شود."""
    shots, *_ = filmed("پشمک")
    assert all("In a cozy living room" in s["image_prompt"] and "tree" not in s["image_prompt"] for s in shots)
    people = {"P1": {"home": "a bright bedroom with a toy train"}, "P2": {"home": "a tall oak tree with a nest"}}
    place = lambda text, who, said="": director._place({"picture": text, "who": who, "place": said}, people)      # noqa: E731
    assert place("P2 soars through the air", ["P2"]) == "Outdoors under the open sky."
    assert place("P1 holds a prism that throws a rainbow on the wall", ["P1"]) == "In a bright bedroom with a toy train."
    assert place("P1 looks up at the blue sky", ["P1"]) == "Outdoors under the open sky."
    assert place("P1 looks out of the window at the sunset", ["P1"]) == "In a bright bedroom with a toy train."
    assert place("P1 sits at a doctor's desk in a clinic", ["P1"]) == ""


@pytest.mark.parametrize("said, wanted", [
    ("P1 stands looking down, gently rubbing his heel with his thumb", "P1 sits on a low bench looking down, gently rubbing his heel with his thumb"),
    ("P1 walks a few steps, wincing and holding his heel", "P1 sits on a low bench, wincing and holding his heel"),
    ("P1 stands and holds a shoe in his hand", "P1 stands and holds a shoe in his hand")])
def test_a_standing_person_cannot_reach_the_heel(said, wanted):
    """آزمون: کسی که پاشنه‌اش را می‌مالد نشسته است؛ وگرنه مدلِ عکس بدنِ تاخورده می‌کشید."""
    assert director._feasible(said) == wanted


def test_the_hosts_name_stays_and_an_invented_one_does_not():
    """آزمون: آدمی که فیلم‌نامه نامی برایش ندارد نامِ ثابت می‌گیرد («مجری (آقا)»)، نامِ واقعیِ داستان می‌ماند، و زن و مردِ مجری با صدای راوی یکی است."""
    _shots, people, kept, _ = filmed("m")
    assert [p["name"] for p in people] == ["مجری (آقا)", "نقشِ فیلم (آقا)"] and len(kept) == 2
    assert {p["name"] for p in filmed("پشمک")[1]} == {"پشمک", "گنجشک"}
    lines = ["یکی بود یکی نبود، گربه‌ای بود به نام پشمک.", "این گل را هر روز آب بده."]
    assert director.real_name("پشمک", lines) and director.real_name("آقا مرتضی", ["آقا مرتضی گفت: سلام"]) and not director.real_name("گل", lines) and not director.real_name("مجری", lines)
    woman = "a woman about 35 years old, with a cream headscarf, a blue coat and brown shoes"
    assert director.fits_voice(woman, {"narrator_gender": "female"}) and not director.fits_voice(woman, {"narrator_gender": "male"}) and director.fits_voice(woman, {})


def test_the_look_is_whole_and_modest():
    """آزمون: سن گفته می‌شود، زن در صفحهٔ فارسی روسری دارد و ریش ندارد، و حالت و کار در جملهٔ ظاهر نمی‌ماند."""
    look = director.dressed("a woman with long wavy brown hair, clean-shaven, wearing a cream blouse, a short skirt, and brown shoes, smiling at the viewer")
    assert "about 35 years old" in look and "headscarf" in look and "clean-shaven" not in look and "long skirt" in look and "smiling" not in look
    assert "headscarf" not in director.dressed("a woman about 40 years old with short gray hair, wearing a blue coat and black shoes", persian=False)


@pytest.mark.parametrize("change", [{"format": "mini_series_channel"}, {"visual_style": "simple stick figures on white paper"}])
def test_films_that_are_not_his(change):
    """آزمون: سریالِ آدمکِ خطی پرسیده نمی‌شود و راهِ قبلی می‌ماند."""
    shots, people, _kept, said = filmed("c", **change)
    assert people is None and not said.questions and not any(s["image_prompt"] for s in shots)


def test_a_model_that_does_not_answer_leaves_the_old_way():
    """آزمون: جوابِ خراب ⇐ None و نماها دست‌نخورده؛ فیلم هرگز به خاطرِ کارگردان نمی‌ماند."""
    shots = [{"narration": f"جملهٔ {i} دربارهٔ گل", "technique": "still_kenburns", "image_prompt": "before"} for i in range(3)]
    assert director.direct({"scenes": [{"shots": shots}]}, {"language": "fa"}, Said(["این جواب نیست"])) is None
    assert [s["image_prompt"] for s in shots] == ["before"] * 3


def test_a_person_seen_once_is_dressed_but_not_kept():
    """آزمون: آدمِ یک‌نمایی ظاهرش را در همان نما دارد ولی در شخصیت‌های صفحه نمی‌ماند؛ راهِ قبلی (cast.fix) همان دو نما را می‌خواهد."""
    look = "a tall woman about 60 years old with a gray coat, a black headscarf and brown shoes"
    board = {"scenes": [{"shots": [{"image_prompt": "The woman waves.", "technique": "still_kenburns"}, {"image_prompt": "A pot of soil stands on the table.", "technique": "still_kenburns"}]}]}
    people = [{"name": "رهگذر", "called": [], "short": "the woman", "look": look, "shots": [1]}]
    assert cast.apply(board, people) == [] and "Main character" not in board["scenes"][0]["shots"][0]["image_prompt"]
    assert director.settle_cast(board, people, {}) == [] and board["scenes"][0]["shots"][0]["image_prompt"].startswith(f"Main character: {look}. ")


def test_a_speaker_keeps_a_place_in_the_page_even_with_one_picture():
    """آزمون: کسی که حرف می‌زند صدای خودش را می‌خواهد؛ پس با یک نما هم در شخصیت‌های صفحه می‌ماند."""
    look = "a man about 50 years old with grey hair and a moustache, wearing a green apron, dark trousers and brown shoes"
    board = {"scenes": [{"shots": [{"image_prompt": "The man waves.", "technique": "still_kenburns", "speaker": "فروشنده"}, {"image_prompt": "A pot of soil stands on the table.", "technique": "still_kenburns"}]}]}
    assert [c["name"] for c in director.settle_cast(board, [{"name": "فروشنده", "called": [], "short": "the man", "look": look, "shots": [1]}], {})] == ["فروشنده"]


@pytest.mark.parametrize("frame,wanted", [(None, "vertical 9:16"), ("horizontal 16:9", "horizontal 16:9"), ("square 1:1", "square 1:1")])
def test_the_shape_of_the_frame_reaches_the_writers(frame, wanted):
    """آزمون: شکلِ قابِ صفحه (عمودی، مربع، افقی) در دستورِ همهٔ نقش‌هایی که عکس می‌نویسند هست، نه همیشه «عمودی»."""
    from instai.agents import pictures, roles

    more = {"frame": frame} if frame else {}
    said = filmed("c", **more)[3]
    assert f"every picture is a {wanted} frame" in str(said.questions[0])
    ask = Said(["{}"])
    pictures.fill({"scenes": [{"shots": [{"image_prompt": "", "narration": "گل را آب بده", "technique": "still_kenburns"}]}]}, {"language": "fa", **more}, ask)
    assert f"every picture is a {wanted} frame" in str(ask.questions[0])
    assert f"({wanted})" in roles._base_system("storyboarder", {"language": "fa", **more})


def test_a_line_about_the_doctor_shows_the_doctor():
    """«با پزشک مشورت کنید» با مردی که به دور خیره است پذیرفته نمی‌شود؛ وقتی پزشک در عکس هست ایرادی نیست."""
    people = [{"id": "P1", "look": "a man about 35 years old", "home": "a bedroom"}]
    said = {"shot": 1, "means": "It is better to consult a doctor", "who": ["P1"], "picture": "P1 looks worried, staring into the distance with tired eyes"}
    wrong = director.defects([said], people)
    assert len(wrong) == 1 and "doctor's desk" in wrong[0]
    assert director.defects([{**said, "picture": "P1 sits in front of a doctor's desk while the doctor listens to him"}], people) == []
    host = {"shot": 1, "means": "Hello and welcome", "who": ["P2"], "picture": "P2 waves at the camera with a smile", "persian": "P2 دست تکان می‌دهد"}
    data = {"people": [{"id": "P2"}, *people], "pictures": [host, {**said, "persian": "P1 به دور خیره است"}]}
    director._show_named(data)                                               # مدل باز هم نکشید ⇐ برنامه خودش می‌نویسد، با آدمِ فیلم نه مجری
    assert data["pictures"][1]["picture"] == "P1 sits in front of a doctor's desk while the doctor listens" and data["pictures"][1]["place"] == "a doctor's office"
    assert data["pictures"][1]["persian"] == "P1 روبه‌روی پزشک نشسته است" and data["pictures"][0] is host


@pytest.mark.parametrize("picture, persian, wanted, fa", [
    ("P1 gives a playful wink to the camera", "مجری با شیطنت به دوربین چشمک می‌زند", "P1 smiles warmly at the camera", "مجری به دوربین لبخند می‌زند"),
    ("P1 looks into the camera, winking at the viewer", "مجری به دوربین نگاه می‌کند", "P1 looks into the camera, smiling warmly at the viewer", "مجری به دوربین نگاه می‌کند"),
])
def test_the_host_of_a_persian_page_does_not_wink(picture, persian, wanted, fa):
    """در صفحهٔ فارسی چشمک لبخند می‌شود؛ در صفحهٔ دیگر همان می‌ماند."""
    here = {"picture": picture, "persian": persian}
    director._no_wink(here)
    assert (here["picture"], here["persian"]) == (wanted, fa)
    there = {"picture": picture}
    director._no_wink(there)
    assert there["picture"] == picture


def test_what_only_the_face_tells_is_seen_from_near():
    """چهار نمای «مرد نگاه می‌کند» همه نیم‌تنه و یک‌شکل بودند (۱۴۰۵/۱۰/۰۸)؛ حالتِ چهره نزدیک می‌آید، کارِ دست و دو نفر نه، و دو تای نزدیک پشتِ هم از این راه ساخته نمی‌شود."""
    sizes = []
    for text in ("The man looks thoughtfully at the ceiling, slightly furrowing his brow.", "The man breathes through his open mouth.", "The man looks worried, staring into the distance.",
                 "The man holds a tissue to his nose, looking uncomfortable.", "The man looks at a glass on the table."):
        said, size = director._framed(text, "In a bedroom.", "waist", 1, sizes)
        sizes.append(size)
    assert sizes == ["close", "waist", "close", "waist", "waist"]
    assert director._framed("The two men smile.", "", "waist", 2, [])[1] == "waist"


SLEEP = ["P2 lies asleep on the back in bed with the mouth wide open, snoring", "P2 turns on the side in the dark bedroom, the blanket pulled up to the chin", "P2 sits on the edge of the bed at dawn and drinks water with a dry mouth"]


def _p(text, who=("P1",), means="", **more):
    """عکسِ ساختگی."""
    return {"picture": text, "who": list(who), "means": means, "place": "", **more}


def test_somebody_who_only_looks_is_not_a_picture_of_the_line():
    """آزمون: نگاه، فکر و سر تکان دادن بی‌کاری است؛ همان کار وقتی خودِ جمله از آن می‌گوید نیست، و کارِ واقعی و عکسِ بی‌آدم هم نیست."""
    assert director.idle(_p("P1 looks worried and stares into the distance")) and director.idle(_p("P1 nods slowly and smiles"))
    assert not director.idle(_p("P1 nods slowly", means="nod your head ten times"))
    assert director.idle(_p("P1 opens both eyes wide")) and director.idle(_p("P1 looks out of the window with open eyes"))
    assert not director.idle(_p("P1 opens the window with both hands")) and not director.idle(_p("A glass of water on a table", ()))


def test_the_moments_of_the_film_are_three_different_things_to_photograph():
    """آزمون: لحظهٔ بی‌کار، فارسی، نمودار، ناشناس و تکراری کنار می‌رود؛ جوابِ شکلِ قدیم یک لحظه دارد."""
    people = [{"id": "P1"}, {"id": "P2"}]
    assert director.moments_of({"people": people, "moments": SLEEP}) == SLEEP
    assert director.moments_of({"people": people, "moments": [SLEEP[0], SLEEP[0] + ".", "P2 looks thoughtful"]}) == SLEEP[:1]
    assert director.moments_of({"people": people, "moments": ["P3 sleeps in a tent", "a diagram of P2's airway", "P2 می‌خوابد"]}) == []
    assert director.moments_of({"people": people, "moment": SLEEP[0]}) == SLEEP[:1]


def test_a_film_that_never_shows_its_subject_is_sent_back_and_then_mended():
    """آزمون: ایراد به مدل گفته می‌شود؛ اگر درست نکرد، لحظه‌ها به عکس‌های بی‌کار داده می‌شود، به ترتیب و بی دست زدن به سلام و خداحافظی. در گفت‌وگوی دو نفر نه."""
    pictures = [_p("P1 greets the viewer with a wave"), _p("P2 looks worried", ["P2"]), _p("P2 thinks", ["P2"]), _p("P1 nods slowly"), _p("P1 opens the window with both hands"), _p("P1 smiles at the viewer")]
    people = [{"id": "P1", "look": "a man with a beard"}, {"id": "P2", "look": "a woman in a blue blouse"}]
    told = " ".join(director.defects(pictures, people, SLEEP))
    assert "picture 2 shows only somebody" in told and "picture 1 shows only" not in told and "picture 6 shows only" not in told and "seen in only 0 of 6 pictures" in told and SLEEP[2] in told
    assert "shows only somebody" not in " ".join(director.defects(pictures, people, SLEEP, talk=True))
    lines = ["سلام", "شاید شما هم با دهانِ باز می‌خوابید", "گلویتان خشک می‌شود", "بینی گرفته است", "پنجره را باز کنید", "خداحافظ"]
    director._show_the_subject(pictures, lines, SLEEP, "خوابیدن با دهانِ باز")
    assert [p["picture"] for p in pictures] == ["P1 greets the viewer with a wave", *SLEEP, "P1 opens the window with both hands", "P1 smiles at the viewer"]
    assert pictures[1]["who"] == ["P2"] and "لحظهٔ اصلی" in pictures[1]["persian"]
    assert not [w for w in director.defects(pictures, people, SLEEP) if "seen in only" in w or "shows only somebody" in w]


def test_a_drawn_graphic_is_told_but_gets_no_picture():
    """آزمون: جملهٔ نموداردار شماره نمی‌گیرد و عکس نمی‌خواهد، ولی مدل می‌داند آن‌جا چه گفته شده (پیش‌تر «لحظهٔ فیلم» را به همان نما می‌داد و دور می‌رفت)."""
    f = next(k for k in sorted(FILMS) if any(s.get("technique") == "motion_graphics" for s in FILMS[k]["shots"]))
    shots, _people, _kept, said = filmed(f)
    asked = said.questions[0][1]["content"]
    drawn = [s for s in shots if s["technique"] == "motion_graphics"]
    assert drawn and all(f"(a drawn graphic is on the screen while the voice says: {s['narration'].strip()}" in asked or s["narration"].strip()[:30] in asked for s in drawn)
    assert all(not s["image_prompt"] for s in drawn) and asked.count("a drawn graphic is on the screen") == len(drawn)


def test_a_name_that_is_a_mans_is_not_given_to_a_woman():
    """آزمون: «آقا مرتضی» با ظاهرِ زن ایراد است؛ اگر مدل درستش نکرد، آن آدم نامِ عادیِ «نقشِ فیلم (خانم)» را می‌گیرد. لقبِ بی‌جنس و ظاهرِ درست دست نمی‌خورد."""
    woman, man = "a woman about 35 years old, wearing a green headscarf", "a man with a trimmed beard"
    assert director.misnamed("آقا مرتضی", woman) and director.misnamed("خاله سارا", man)
    assert not any(director.misnamed(n, x) for n, x in [("آقا مرتضی", man), ("خانم رضایی", woman), ("دکتر احمدی", woman), ("پشمک", "a white cat"), ("آقا مرتضی", "a white cat"), ("آقازاده", woman)])
    shots = [{"narration": "سلام بچه‌ها! آقا مرتضی اینجاست.", "technique": "puppet_2d"}, {"narration": "خاک را چک کنید.", "technique": "puppet_2d"}]
    people = [{"id": "P1", "name": "مجری", "look": "a man about 40 years old with short dark hair", "home": "a bright room"}, {"id": "P2", "name": "آقا مرتضی", "look": woman, "home": "a bright room"}]
    cast = director._write(shots, [0, 1], [s["narration"] for s in shots], people, [_p("P1 waves at the viewer"), _p("P2 touches the soil of a potted plant with one finger", ["P2"])], [], {"language": "fa"})
    assert [c["name"] for c in cast] == ["مجری (آقا)", "نقشِ فیلم (خانم)"]


def test_the_named_presenter_keeps_the_look_the_owner_wrote_for_her():
    """آزمون: فیلمی که همه‌اش را «نگار» می‌گوید و صاحبِ صفحه ظاهرش را نوشته: مجری در عکس خودِ نگار است، با همان ظاهر؛ مدل هم از پیش می‌داند.

    پیش از ۱۴۰۵/۱۰/۰۹ نامش فقط اگر در خودِ جمله‌ها می‌آمد به مدل گفته می‌شد و مجری چهره و لباسِ تازه می‌گرفت."""
    look = "a woman about 30 years old with a neat dark teal hijab, a white sports jacket, black trousers and white trainers"
    film = next(k for k in sorted(FILMS) if len(FILMS[k]["shots"]) > 3 and not any("مجری" in n for n in FILMS[k]["known"]))
    f = FILMS[film]
    for where in ({"page_people": {"نگار": look}, "known_looks": {}}, {"page_people": {}, "known_looks": {"نگار": look}}):
        shots = [{"narration": s["line"], "speaker": "نگار", "technique": s.get("technique") or "still_kenburns", "image_prompt": "", "description": ""} for s in f["shots"]]
        meta = {"language": "fa", "script": {"title": f["title"]}, "narrator_gender": "male", **where}
        said = Said([today(a, shots) for a in f["answers"]])
        people = director.direct({"scenes": [{"title": "s", "shots": shots}]}, meta, said)
        host = next(p for p in people if p["name"] == "نگار")
        assert host["look"].startswith("a woman about 30 years old with a neat dark teal hijab"), host
        asked = str(said.questions[0])
        assert "The host of the film is called نگار" in asked and "نگار = a woman about 30 years old" in asked
    assert director._own_look("نگار", {"page_people": {"نگار": "زنی سی‌ساله با روسریِ سبز"}}) == ""


def test_hair_does_not_move_under_a_headscarf():
    """آزمون: برای کسی که روسری دارد تکان خوردنِ مو گفته نمی‌شود؛ در صحنهٔ بی روسری یا دو نفره دست نمی‌خورد."""
    from instai.production import framing

    veil = "a woman about 30 years old with a neat dark teal hijab, a white jacket. The woman nods slowly"
    assert framing.tucked("The woman nods, a delicate strand of hair falling across her cheek, the camera pushes in", veil) == "The woman nods, the camera pushes in"
    assert framing.tucked("she breathes, hair and clothes move slightly", veil) == "she breathes, clothes move slightly"
    assert "hair" in framing.tucked("Her hair moves in the wind", "a woman with long hair in a park")
    assert "hair" in framing.tucked("The man brushes his hair", veil + ". A man brushes his hair")


#: داستانِ آزمون: نگهبانِ چراغ و دیوِ سایه (قسمتِ ۷ سایتِ آزمایشی، ۱۴۰۵/۱۰/۰۹)
TALE_LINES = ("شبی که چراغ‌های شهر خاموش شد، نیما تنها نگهبان بود.", "دیوِ سایه با چهار چشمِ سفید از تهِ خیابان آمد.", "نیما خودش را جلوی آخرین چراغ انداخت.", "چراغ روشن ماند. اما از پشتِ کوه چیزی بزرگ‌تر بیدار شد.")
DEMON = "a gigantic demon made of black smoke with four glowing white eyes and long claws"


def told(last: str):
    """جوابِ یک داستان؛ last وصفِ آخرین عکس است. خروجی: (نماها، مدل)."""
    answer = {"people": [{"id": "P1", "persian_name": "نیما", "home": "a stone lighthouse tower above a dark town", "look": "a young man with messy black hair, wearing a long dark blue coat and black boots"}, {"id": "P2", "persian_name": "دیوِ سایه", "home": "a dark city street at night", "look": DEMON}],
              "moments": ["P2 walks down the dark street towards a single burning street lamp", "P1 stands in front of the street lamp with both arms spread", "P1 kneels under the burning street lamp, breathing hard"],
              "pictures": [{"shot": i + 1, "means": m, "who": w, "size": "wide", "place": "a dark city street at night", "picture": p, "persian": f} for i, (p, w, f, m) in enumerate((
                  ("P1 stands alone on the roof of a stone tower above a dark town at night", ["P1"], "نیما روی بام ایستاده", "The town went dark and Nima was the only guard."),
                  ("P2 walks down the dark street towards a single burning street lamp", ["P2"], "دیو نزدیک می‌شود", "The shadow demon came from the end of the street."),
                  ("P1 stands in front of the street lamp with both arms spread, P2 bends over P1", ["P1", "P2"], "نیما جلوی چراغ", "Nima threw himself in front of the last lamp."),
                  (last, ["P1"], "نیما به کوه نگاه می‌کند", "The lamp stayed lit, but something bigger woke behind the mountain.")))]}
    shots = [{"narration": n, "speaker": "", "technique": "still_kenburns", "image_prompt": "", "description": ""} for n in TALE_LINES]
    meta = {"language": "fa", "script": {"title": "آخرین چراغ"}, "visual_style": "modern anime style", "narrator_gender": "male", "known_looks": {}, "page_people": {}, "format": "anime_whatif", "host_name": "سارا"}
    said, board = Said([answer]), {"scenes": [{"title": "s", "shots": shots}]}
    people = director.direct(board, meta, said)
    director.settle_cast(board, people, meta)
    return shots, said


def test_a_story_has_no_presenter_and_its_monster_is_seen():
    """آزمون: در داستان از مجری حرفی به مدل زده نمی‌شود، دیوِ غول‌پیکر عیب نیست و در نمای خودش با همان ظاهر کشیده می‌شود."""
    shots, said = told("P1 stands under the street lamp and looks at a huge dark mountain far away")
    rules, asked = said.questions[0][0]["content"] if isinstance(said.questions[0][0], dict) else said.questions[0][0].content, str(said.questions[0])
    assert len(said.questions) == 1 and "the host" not in rules and "no host, no presenter" in rules and "سارا" not in asked and "{" + "voice}" not in rules
    assert DEMON in shots[1]["image_prompt"] and DEMON in shots[2]["image_prompt"] and "blue coat" in shots[3]["image_prompt"]
    assert all("camera" not in s["image_prompt"] for s in shots)


def test_in_a_story_nobody_looks_into_the_camera():
    """آزمون: نگاه به دوربین در داستان به مدل برمی‌گردد و اگر ماند، از عکس بیرون می‌رود؛ در فیلمِ مجری‌دار همان جمله درست است."""
    shots, said = told("P1 looks into the camera and waves with one hand in a bright room")
    assert len(said.questions) > 1 and "in a story nobody knows about the camera" in str(said.questions[1])
    assert "into the camera" not in shots[3]["image_prompt"]
    one = [_p("P1 looks into the camera and waves with one hand")]
    assert not director.bad_pictures(one) and director.bad_pictures(one, tale=True)
    giant = [_p("P1 looks up at a gigantic floating stone gate above the town")]
    assert director.bad_pictures(giant) and not director.bad_pictures(giant, tale=True)


def test_a_story_happens_in_one_place_and_its_fight_too():
    """آزمون: همان جوابِ واقعیِ مدل برای «آخرین چراغ»: قهرمان در «آپارتمان با فرش»، چشم‌ها در «برجِ سنگی» و نبرد کنارِ «حوض با گلِ پژمرده» نوشته شده بود؛ همه باید در یک خیابان باشند."""
    from instai.agents import fights

    street = "a dark city street at night with one burning streetlight"
    answer = {"people": [{"id": "P1", "persian_name": "کاوه", "look": "a young man with messy black hair, a long navy blue coat and black boots", "home": "a small, cluttered apartment with a worn Persian rug and a stack of books"},
                         {"id": "P2", "persian_name": "دیو", "look": DEMON, "home": "empty"}, {"id": "P3", "persian_name": "نگهبان", "look": "a tall woman with a dark green chador", "home": street}],
              "moments": ["P2 looms over the dark city", "P1 leaps towards the demon with a glowing fist", "The single streetlight keeps burning on the empty wet street"],
              "pictures": [{"shot": i + 1, "means": m, "who": w, "size": "wide", "place": "", "picture": p, "persian": "ک"} for i, (p, w, m) in enumerate((
                  ("A wide view of a deserted dark city street at night, all windows dark", [], "The silent city."),
                  ("Kaveh stands in the middle of the street and clenches both fists", ["P1"], "Only Kaveh can push back the shadows."),
                  ("The face of P2 with four glowing white eyes, claws stretched out. Speed lines and impact flashes surround it.", ["P2"], "The demon has come."),
                  ("P1, mid-air, delivers a powerful blue-energy punch towards the demon", ["P1"], "The light remains on."),
                  ("A pair of piercing eyes opens at the far end of the street behind P3", ["P3"], "Other eyes open.")))]}
    shots = [{"narration": n, "speaker": "", "technique": t, "image_prompt": p, "description": ""} for n, t, p in (
        ("شهرِ خاموش.", "still_kenburns", ""), ("فقط کاوه می‌تواند.", "wan_i2v", ""), ("دیو آمده.", "parallax_25d", ""),
        ("کاوه جلوی او می‌ایستد.", "action", "Kaave, with a determined face, charging towards the demon, near a fountain with a single, wilting rose."),
        ("ضربهٔ آخر را می‌زند!", "wan_i2v", "Kaave lunging with his blue fist, delivering the final blow to the demon. An explosion of blue energy, illuminating a nearby antique shop with dusty displays."),
        ("چراغ روشن می‌ماند.", "wan_i2v", ""), ("چشم‌های دیگری باز می‌شوند.", "wan_i2v", ""))]
    meta = {"language": "fa", "script": {"title": "آخرین چراغ"}, "visual_style": "anime", "narrator_gender": "male", "known_looks": {}, "page_people": {}, "format": "anime_whatif", "allowed_techniques": ["action", "wan_i2v", "still_kenburns"]}
    said, board = Said([answer]), {"scenes": [{"title": "s", "shots": shots}]}
    people = director.direct(board, meta, said)
    director.settle_cast(board, people, meta)
    fights.settle(board, meta["allowed_techniques"])
    every = " ".join(s["image_prompt"] for s in shots)
    assert not any(w in every.lower() for w in ("apartment", "rug", "empty.", "fountain", "antique", "kaave", "kaveh", "speed", "a empty")), every
    assert shots[3]["technique"] == shots[4]["technique"] == "action" and fights.place(shots[3]["image_prompt"]) == street == fights.place(shots[4]["image_prompt"])
    assert "punch" not in shots[5]["image_prompt"] and shots[5]["technique"] != "action" and "streetlight" in shots[5]["image_prompt"]      # جملهٔ بعد از نبرد نتیجه را نشان می‌دهد
    assert "shows the fight again" in str(said.questions[1]) and "exactly the same words for everybody" in str(said.questions[0])


def test_people_who_talk_together_stand_in_one_place():
    """آزمون: جوابِ واقعیِ مدل برای «گل رز»: باغبان در انباریِ باغ و گل در گلدان بود، ولی کسی که همان‌جا صدایشان می‌زد در آشپزخانه؛ و «لبخندِ او» برای مرد «her» نوشته شده بود."""
    shed = "a small garden shed with a watering can and a pair of gardening gloves"
    def three():
        """شخصیت‌های همان قسمت، هر بار تازه."""
        return {"P1": {"look": "a middle-aged man with a short mustache and beard, a baseball cap", "home": shed}, "P2": {"look": "a small rose with large eyes", "home": "a flower pot with a layer of pebbles"},
                "P3": {"look": "a young woman with a neat cream headscarf", "home": "a sunny kitchen with a teapot and a stack of books"}}
    cast, pictures = three(), [_p("P1 kneels", ["P1", "P2"]), _p("P1 waves", ["P1"]), {**_p("P3 points at P2", ["P3", "P2"]), "place": "sunny kitchen"}]
    assert director.meet(cast, pictures, ["سلام گل‌ناز!", "گل‌ناز داره پژمرده میشه!"]) == shed
    assert cast["P3"]["home"] == shed and cast["P2"]["home"] == "a flower pot with a layer of pebbles in a small garden shed" and pictures[2]["place"] == ""
    assert director._place(pictures[2], cast) == f"In {shed}."
    far = three()
    assert director.meet(far, pictures, ["الو، زنگ زدم حالت را بپرسم"]) == "" and "kitchen" in far["P3"]["home"]      # هر کدام خانهٔ خودش
    assert director.his_or_her("The man waves, a warm smile on her face. She nods.", ["P1"], cast) == "The man waves, a warm smile on his face. He nods."
    both = "The man looks at the woman and takes her hand"
    assert director.his_or_her(both, ["P1", "P3"], cast) == both and director.his_or_her("The character tilts her head", ["P2"], cast) == "The character tilts her head"
