"""کلیپ به اندازهٔ صدا: نمای پرحرف دو نما می‌شود، کلیپ از عددِ استوری‌بورد کوتاه‌تر از صدا ساخته نمی‌شود، و کمبودِ کوچک با آرام پخش کردن پر می‌شود نه با قابِ یخ‌زده.

A clip is as long as its sentence. Found in a finished film: a 3 s clip under 9.5 s of speech froze for 7 s, one still stayed for 14 s."""
from types import SimpleNamespace

import pytest

from instai.agents.storyboard_builder import LONG_WORDS, WORDS_PER_SECOND, rhythm, split_long, words
from instai.production import hero
from instai.render import assemble as asm

LONG = "در واقع، در برخی موارد، می‌تواند حتی مفید باشد! برای مثال، اگر بینی شما مسدود باشد، خوابیدن با دهان باز به شما کمک می‌کند راحت‌تر نفس بکشید."


def board(*lines, **extra):
    """یک استوری‌بوردِ کوچک با همین جمله‌ها."""
    return {"scenes": [{"shots": [{"narration": n, "image_prompt": "a man sleeps", "technique": "puppet_2d", "duration_sec": 3.0, "speaker": "سارا", "transition": "crossfade", **extra} for n in lines]}]}


def test_a_shot_with_two_sentences_becomes_two_pictures():
    """نمای بیست‌وهفت‌واژه‌ای می‌شکند؛ هیچ واژه‌ای گم نمی‌شود، نمای تازه عکسِ تازه می‌خواهد و گذارِ نما به تکهٔ آخر می‌رسد."""
    sb = board("سلام دوستان من.", LONG)
    assert split_long(sb) >= 1
    shots = sb["scenes"][0]["shots"]
    assert shots[0]["narration"] == "سلام دوستان من." and " ".join(s["narration"] for s in shots[1:]) == LONG
    assert all(words(s["narration"]) >= 4 for s in shots[1:]) and shots[1]["image_prompt"] and not shots[2]["image_prompt"]
    assert shots[1]["transition"] == "cut" and shots[-1]["transition"] == "crossfade" and {s["speaker"] for s in shots} == {"سارا"}


@pytest.mark.parametrize("line", ["یک جملهٔ کوتاه که در شش ثانیه گفته می‌شود و جای برش هم ندارد.", " ".join(["واژه"] * (LONG_WORDS + 6))])
def test_what_cannot_be_cut_well_stays_whole(line):
    """جملهٔ کوتاه و جملهٔ بلندِ بی‌ویرگول دست نمی‌خورند."""
    sb = board(line)
    assert split_long(sb) == 0 and sb["scenes"][0]["shots"][0]["narration"] == line


def test_motion_graphics_and_checked_moves_are_not_split():
    """نمودار متنِ خودش را دارد و حرکتِ ورزشی باید نگه داشته شود."""
    assert split_long(board(LONG, technique="motion_graphics")) == 0


def test_the_planned_length_follows_the_words():
    """مدلِ متن «۳ ثانیه» نوشته بود برای پانزده واژه."""
    line = "در قسمت بعدی، بررسی می‌کنیم که چرا بسیاری از افراد با دهان باز می‌خوابند. منتظر بمانید!"
    sb = board(line)
    assert rhythm(sb)["longer"] == 1 and sb["scenes"][0]["shots"][0]["duration_sec"] >= words(line) / WORDS_PER_SECOND["fa"]


@pytest.mark.parametrize("need,made", [(3.0, 3.0), (5.0, 5.0), (6.2, 81 / 16), (6.6, 6.6), (12.0, 2 * 81 / 16), (13.5, 13.5)])
def test_a_little_longer_does_not_cost_another_pass(need, made):
    """تا یک‌چهارم بیشتر از یک گذر، همان یک گذر آرام‌تر پخش می‌شود."""
    assert hero.clip_seconds(need) == pytest.approx(made, abs=0.01)


def test_the_clip_is_as_long_as_the_sentence(monkeypatch):
    """عددِ استوری‌بورد کوتاه‌تر از صداست ⇐ طولِ صدا؛ بلندتر است ⇐ همان عدد."""
    monkeypatch.setattr(hero, "_needed_seconds", lambda shot, ep: 10.0)
    assert hero.made_seconds(SimpleNamespace(duration_sec=3.0), None) == pytest.approx(10.0)
    monkeypatch.setattr(hero, "_needed_seconds", lambda shot, ep: 4.0)
    assert hero.made_seconds(SimpleNamespace(duration_sec=5.0), None) == pytest.approx(5.0)


@pytest.mark.parametrize("have,want,technique,slow", [(5.06, 6.0, "wan_i2v", 1.186), (3.0, 10.0, "wan_i2v", 1.25), (6.0, 6.0, "wan_i2v", 0), (7.0, 6.0, "wan_i2v", 0), (4.0, 5.0, "talking_video", 0)])
def test_a_short_clip_plays_calmer_instead_of_freezing(monkeypatch, have, want, technique, slow):
    """فیلترِ آرام کردن: فقط برای کلیپِ کوتاه‌تر، سقفِ ۱٫۲۵، و لبِ گوینده هرگز."""
    monkeypatch.setattr(asm.ffmpeg, "probe", lambda p: {"duration": have})
    got = asm.slow_down(asm.ShotSpec(key="1", duration=want, video="x.mp4", technique=technique), want)
    assert (float(got[len("setpts="):-len("*PTS,")]) if got else 0) == pytest.approx(slow, abs=0.002)


def test_the_slowed_clip_really_fills_the_shot(tmp_path):
    """با ffmpeg ِ واقعی: کلیپِ ۲ ثانیه‌ای در نمای ۲٫۴ ثانیه‌ای تا آخر حرکت دارد."""
    import cv2

    src, out = tmp_path / "a.mp4", tmp_path / "b.mp4"
    asm.ffmpeg.run(["-f", "lavfi", "-i", "testsrc2=s=180x320:r=16:d=2", "-pix_fmt", "yuv420p", str(src)])
    asm.render_shot_clip(asm.ShotSpec(key="1", duration=2.4, video=str(src), technique="wan_i2v"), asm.RenderOptions(width=360, height=640, fps=30, mode="final"), out)
    cap, frames = cv2.VideoCapture(str(out)), []
    while True:
        ok, f = cap.read()
        if not ok:
            break
        frames.append(cv2.cvtColor(f, cv2.COLOR_BGR2GRAY).astype("float32"))
    cap.release()
    assert len(frames) == 72 and abs(frames[-4] - frames[-12]).mean() > 0.5


# ------------------------------------------------------------------ فیلم‌نامهٔ کوتاه
class _Writer:
    """مدلِ ساختگی: جواب‌های آماده را به ترتیب می‌دهد و پرسش‌ها را نگه می‌دارد."""
    name, model = "fake", "fake"

    def __init__(self, *answers):
        """پاسخ‌های آماده، به نوبت."""
        self.answers, self.asked = list(answers), []

    def generate(self, messages, **_kw):
        """پاسخِ بعدی؛ پرسش نگه داشته می‌شود."""
        from instai.providers.base import LLMResult

        self.asked.append([dict(m) for m in messages])
        return LLMResult(text=self.answers.pop(0) if len(self.answers) > 1 else self.answers[0], provider="fake", model="fake")


def _script_of(words: int) -> str:
    """یک فیلم‌نامهٔ ساده با همین تعداد واژه."""
    import json

    return json.dumps({"title": "دفترچه", "hook": "می‌خواهم ول کنم", "cta": "", "points": [],
                       "blocks": [{"speaker": "سینا", "text": " ".join(["کلمه"] * (words // 3))} for _ in range(3)]}, ensure_ascii=False)


def test_a_short_script_is_sent_back_once_with_the_right_length():
    """آزمون: فیلم‌نامهٔ کوتاه یک بار با تعدادِ واژهٔ درست برمی‌گردد."""
    from instai.agents import roles

    w = _Writer(_script_of(51), _script_of(90))
    out = roles.scriptwriter({"language": "fa", "duration_sec": 45, "episode": {"title": "دفترچهٔ سینا"}}, provider=w)
    assert out.attempts == 2 and "too short" in w.asked[1][-1]["content"] and "94 words" in w.asked[1][-1]["content"]


def test_a_model_that_cannot_write_more_does_not_fail_the_episode():
    """آزمون: مدلی که دو بار کوتاه نوشت قسمت را از کار نمی‌اندازد."""
    from instai.agents import roles

    w = _Writer(_script_of(51))
    out = roles.scriptwriter({"language": "fa", "duration_sec": 45, "episode": {"title": "دفترچهٔ سینا"}}, provider=w)
    assert out.attempts == 2 and out.data["blocks"]


def test_a_scene_between_people_asks_for_concrete_lines():
    """آزمون: برای گفت‌وگو جمله‌های روشن خواسته می‌شود."""
    from instai.agents import roles

    w = _Writer(_script_of(93)); people = [{"name": "سینا"}, {"name": "آرش"}]
    roles.scriptwriter({"language": "fa", "duration_sec": 45, "episode": {"title": "دفترچهٔ سینا"}, "characters": people}, provider=w)
    assert "scene between people" in w.asked[0][0]["content"]
    w2 = _Writer(_script_of(93)); roles.scriptwriter({"language": "fa", "duration_sec": 45, "episode": {"title": "خبر"}, "characters": people, "claims": [{"text": "x"}]}, provider=w2)
    assert "scene between people" not in w2.asked[0][0]["content"]
