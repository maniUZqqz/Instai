"""نیم‌فاصلهٔ جاافتادهٔ مدل در متنِ نمایشی (همان قاعدهٔ NM)."""
from instai.motion_plan import specs
from instai.publishing.fatext import half_spaces


def test_detached_suffixes_are_joined_and_right_text_stays():
    assert half_spaces("لوله ها را می توانید ببندید") == "لوله‌ها را می‌توانید ببندید"
    for text in ("لوله‌ها را ببندید", "هوای تر و تازه", "قدیمی است", "ABAone 1 1/2", ""):
        assert half_spaces(text) == text


def test_text_on_the_film_is_corrected():
    assert specs._s("ستاره ها نمی خوابند", 60) == "ستاره‌ها نمی‌خوابند"
    assert specs._s("#ff0000", 60) == "#ff0000"
