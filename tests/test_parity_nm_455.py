"""همتاهای NM 4.55: خبرِ پزشکی برای باشگاه نه؛ «مهمه» و «اهداف‌تانِ.» معیار می‌شوند. (NM: services/tests_news.py، apps/common/tests_fa_register.py)"""
import datetime as dt

import pytest

from instai.ideabank import news
from instai.publishing import fa_register

NOW = dt.datetime(2026, 12, 26, 17, 0, tzinfo=dt.timezone.utc)


def _rows(*titles):
    """ردیف‌های فیدِ ساختگی. ورودی: تیترها؛ خروجی: همان شکلِ ``news.parse``."""
    when = "Sat, 26 Dec 2026 16:00:00 GMT"
    items = "".join(f"<item><title>{t}</title><link>https://x.ir/{i}</link><description>x</description><pubDate>{when}</pubDate></item>" for i, t in enumerate(titles))
    return news.parse(f"<rss><channel>{items}</channel></rss>".encode(), "مهر")


def test_medical_news_is_not_for_a_gym():
    """خبرِ بارداری برای باشگاه نمی‌آید تا وقتی خبرِ بهتری هست؛ برای موضوعِ سلامت می‌آید."""
    rows = _rows("در بارداری نیازی به غذای دو نفر نیست", "طلای تاریخیِ والیبال در جهان", "رکوردِ تازهٔ کشتی در سالِ نو")
    gym = [r["title"] for r in news.latest("خبرِ ورزشی و نکتهٔ تمرینی برای باشگاه", now=NOW, fetch=lambda f: rows)]
    assert len(gym) == 2 and not [t for t in gym if "بارداری" in t]
    assert [r for r in news.latest("خبرِ سلامت و تغذیه", now=NOW, fetch=lambda f: rows) if "بارداری" in r["title"]]


@pytest.mark.parametrize("spoken, written", [
    ("استراحت هم مهمه! 😴", "استراحت هم مهم است! 😴"), ("ریکاوری ضروریه.", "ریکاوری ضروری است."), ("رسیدن به اهداف‌تانِ. با", "رسیدن به اهداف‌تان است. با"),
    ("یک زمان مشخص رو به تمرین اختصاص بدید", "یک زمان مشخص را به تمرین اختصاص بدهید"), ("لازمهٔ پیشرفت و بازارِ رو به رشد", "لازمهٔ پیشرفت و بازارِ رو به رشد")])
def test_glued_is_and_give_become_written(spoken, written):
    """واژه‌های چسبیده به «است» و «بدید» معیار می‌شوند؛ «لازمهٔ» و «رو به رشد» می‌مانند."""
    assert fa_register.to_written(spoken) == written


def test_caption_opening_and_ranges():
    """«آیا می‌دانید» سرِ کپشن نمی‌ماند و بازهٔ عددی رو به بالاست (هم‌ارزِ NM 4.55)."""
    from instai.publishing import fa_register as fr

    assert fr.plain_opening("آیا می‌دانید آبیاریِ نامنظم چه تاثیری بر گیاه دارد؟ باقی") == "آبیاریِ نامنظم چه تاثیری بر گیاه دارد؟ باقی"
    assert fr.plain_opening("آیا می‌دانید عادت‌سازی کلیدِ تمرین است؟") == "عادت‌سازی کلیدِ تمرین است."
    assert fr.ordered_ranges("از ۲۰ تا ۱۶ میلی‌متر") == "از ۱۶ تا ۲۰ میلی‌متر"
    assert fr.ordered_ranges("از ۲۰ تا ۱۶ آذر") == "از ۲۰ تا ۱۶ آذر"


def test_one_characters_colour_is_not_the_others():
    """پیکسلی که به رنگِ شخصیتِ دیگر نزدیک‌تر است برای این یکی شمرده نمی‌شود."""
    from PIL import Image

    from instai.identity import check

    im = Image.new("RGB", (100, 100), "#f26b21")
    red, orange = [{"role": "neck", "hex": "#d94a3d"}], [{"role": "neck", "hex": "#f26b21"}]
    assert check.colour_shares(im, red)[0]["found"] is True
    assert check.colour_shares(im, red, rivals=orange)[0]["found"] is False
    assert check.colour_shares(im, orange, rivals=red)[0]["found"] is True


def test_one_spoken_verb_in_a_written_caption():
    """همتای کپشنِ ۹۸ اباوان در NM: «خشک نشن» وسطِ متنِ معیار."""
    from instai.publishing import fa_register

    text = "با این سه نکته آبپاش را در برابرِ سرما محافظت کنید تا قطعات خشک نشن."
    assert fa_register.unify({"a": text})["a"].endswith("خشک نشوند.")
    assert fa_register.unify({"a": "تا خسته نشن"})["a"] == "تا خسته نشن"


def test_a_news_kicker_never_stands_alone():
    """همتای کپشنِ ۹۹ چغر در NM: «با پیروزی برابر هند در فینال؛» بی تیتر چاپ شد."""
    from instai.ideabank import news

    assert news.headline({"title": "با پیروزی برابر هند در فینال؛/ تیم اسنوکر ایران قهرمان آسیا شد"}) == "با پیروزی برابر هند در فینال؛ تیم اسنوکر ایران قهرمان آسیا شد"
    assert news.headline({"title": "با پیروزی برابر هند در فینال / تیم اسنوکر ایران قهرمان آسیا شد"}) == "تیم اسنوکر ایران قهرمان آسیا شد"


def test_spoken_breakfast():
    """همتای کپشنِ ۱۰۱ چغر در NM: «صبحونه خوردین؟» بالای متنِ معیار."""
    from instai.publishing import fa_register

    assert fa_register.unify({"a": "صبحونه خوردین؟ یک هدفِ کوچک تعیین کنید؛ سپاسگزاری هم مهم است."})["a"].startswith("صبحانه خوردید؟")
    assert fa_register.to_written("آخرین میوهٔ شیرین را بچینید") == "آخرین میوهٔ شیرین را بچینید"


def test_an_episode_about_one_habit():
    """همتای کپشنِ «یک عادت» در NM: فیلم‌نامه هم همان یک عادت را کامل می‌گوید، نه سه تای گذرا."""
    from instai.agents.promise import promised_points, promises_one

    assert promises_one("یک عادتِ کوچکِ صبح برای رشدِ فردی") and promises_one("one habit for the morning")
    assert not promises_one("سه عادتِ کوچک") and promised_points("سه عادتِ کوچک") == 3
    assert not promises_one("یک داستانِ کوتاه از باشگاه")
    assert not promises_one("یک اشتباهِ بزرگ در شبِ مسابقه")
