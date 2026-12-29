"""آزمونِ کارگردانِ هنری (agents/director.py) با جواب‌های واقعیِ gemma3:12b (tests/samples/director_answers.json، ۱۴۰۵/۱۰/۰۸): هر جمله یک عکسِ ساده با همان آدم‌ها، و خطاهایی که خودِ مدل کرده بود."""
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


def filmed(film: str, **more):
    """فیلم را از میانِ کارگردان رد می‌کند. خروجی: (نماها، آدم‌ها، آن‌ها که می‌مانند، مدل)."""
    f = FILMS[film]
    shots = [{"narration": s["line"], "speaker": s.get("speaker", ""), "technique": s.get("technique") or "still_kenburns", "image_prompt": "", "description": ""} for s in f["shots"]]
    meta = {"language": "fa", "script": {"title": f["title"]}, "visual_style": "modern anime style", "narrator_gender": f["voice"], "known_looks": f["known"], "page_people": f["page_people"], **more}
    said = Said(f["answers"])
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
