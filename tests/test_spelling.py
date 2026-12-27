"""آزمونِ اصلاحِ غلطِ یک‌حرفیِ مدل در متنِ نمایشی (instai.publishing.spelling)؛ همتای NM: apps/common/tests_spelling.py."""
import pytest

from instai.publishing import fatext, spelling


def test_a_wrong_letter_inside_a_familiar_word_is_fixed():
    assert spelling.fix("محصولات کشاورفی شما") == "محصولات کشاورزی شما"
    assert fatext.half_spaces("محصولات کشاورفی") == "محصولات کشاورزی"


@pytest.mark.parametrize("text", ["فرودگاه مهرآباد", "انتصاب مدیر", "نمایشگاه کشاورزی", "دانشگاه و فروشگاه", "می‌کنند و می‌کشند"])
def test_real_words_stay(text):
    assert spelling.fix(text) == text
