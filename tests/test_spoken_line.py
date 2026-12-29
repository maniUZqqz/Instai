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
