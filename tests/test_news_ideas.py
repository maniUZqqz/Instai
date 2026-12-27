"""ایده با خبرِ واقعی و با خودِ محتوا (همتای NM ۴٫۵۰: services.tests_news و apps.ideabank.tests_generator)."""
from __future__ import annotations

import datetime as dt

from instai.ideabank import agent, news

ROW = {"title": "رکورد جادویی زارع: نبازترین کشتی‌گیر جهان", "summary": "", "url": "https://example.com/1", "publisher": "ایسنا", "published": "2026-12-26T08:00:00+00:00", "age_h": 2}
POINTS = ["شب قبل کفش و لباسِ تمرین را کنارِ در بگذارید.", "روزهای تمرین را از اولِ هفته در تقویم بنویسید.", "بعد از هر جلسه یک خط از حالِ بدنتان یادداشت کنید."]


def _idea(**over) -> dict:
    """یک ایدهٔ کاملِ مدل با تغییرِ دلخواه."""
    return {"title_fa": "راز رکورد زارع", "title_en": "Zare record", "logline_fa": "زارع نبازترین کشتی‌گیر جهان شد.", "logline_en": "Zare became the most unbeaten wrestler.",
            "hook_fa": "از او یاد بگیرید.", "hook_en": "Learn from him.", "kind": "explainer", "tags": ["sport"], "points_fa": POINTS,
            "points_en": ["Put your shoes next to the door tonight.", "Write the training days in the calendar.", "Note one line after every session."], "news": 1, **over}


def _run(monkeypatch, *ideas, instruction="خبرِ ورزشیِ روز", rows=(ROW,)):
    """نقشِ ایده‌پرداز با جوابِ از پیش معلوم؛ خروجی: (ایده‌ها، پیام‌های فرستاده‌شده)."""
    seen = {}

    def fake_call(task, schema, *, system, user, meta, provider=None, max_tokens=0, semantic=None, transform=None):
        """جای call_json: وارسی و تبدیلِ واقعی روی جوابِ آماده."""
        data = {"ideas": [dict(i) for i in ideas]}
        seen.update(system=system, user=user, errors=semantic(data))
        return transform(data)

    monkeypatch.setattr(agent, "call_json", fake_call)
    out = agent.idea_generator({"category": "success", "count": 3, "instruction": instruction, "find_news": lambda *a, **k: list(rows)})
    return out["ideas"], seen


def test_news_request_uses_only_real_items_and_keeps_the_source(monkeypatch):
    """خبرِ واقعی در پیام می‌رود، منبع در توضیح می‌ماند و قلاب خودِ خبر می‌شود."""
    ideas, seen = _run(monkeypatch, _idea())
    assert ROW["title"] in seen["system"] and seen["errors"] == []
    assert "(خبر: ایسنا، ۵ دی)" in ideas[0]["logline_fa"] and ideas[0]["hook_fa"] == ROW["title"]
    assert "news" not in ideas[0] and "points_fa" not in ideas[0]


def test_idea_that_does_not_speak_of_its_news_is_refused(monkeypatch):
    """شمارهٔ خبر زیرِ ایدهٔ بی‌ربط، یا ایدهٔ بی‌خبر ⇒ درخواستِ دوباره از مدل."""
    _ideas, seen = _run(monkeypatch, _idea(title_fa="چالشِ هوش مصنوعی", logline_fa="یک چالشِ تازه.", hook_fa="شرکت کنید."), _idea(title_en="b", news=9))
    assert any("does not speak" in e for e in seen["errors"]) and any("no valid news number" in e for e in seen["errors"])


def test_points_stay_with_the_idea_and_labels_do_not(monkeypatch):
    """خودِ نکته‌ها زیرِ توضیح می‌آید؛ برچسب و شعار نکته نیست."""
    ideas, _seen = _run(monkeypatch, _idea(), instruction="عادتِ تمرین")
    assert ideas[0]["logline_fa"].split("\n")[1:] == [f"• {p}" for p in POINTS]
    assert agent.points_of(["نکاتِ مهم دربارهٔ تمرینِ روزانه در خانه", "تلاش کنید و انگیزه داشته باشید هر روز"]) == []


def test_a_plain_request_does_not_touch_the_network(monkeypatch):
    """بی واژهٔ «خبر» هیچ فیدی خوانده نمی‌شود."""
    monkeypatch.setattr(news, "latest", lambda *a, **k: (_ for _ in ()).throw(AssertionError("network")))
    _ideas, seen = _run(monkeypatch, _idea(), instruction="خبرِ ساختگی ننویس؛ عادتِ تمرین")
    assert "REAL NEWS" not in seen["system"]


def test_useful_news_first_and_crisis_out():
    """رکورد جلوتر از خبرِ اداری؛ بورس و قاچاق بیرون."""
    now = dt.datetime(2026, 12, 26, 12, tzinfo=dt.timezone.utc)
    titles = ["تصویب برنامه هیات اجرایی فدراسیون ورزش های نابینایان", "قاچاق پیاز از کشور ادامه دارد هنوز", "رکورد تازه کشتی گیر ایرانی در تمرین تیم ملی"]
    rows = [{"title": t, "summary": "", "url": f"https://example.com/{n}", "publisher": "ایسنا", "published": "2026-12-26T08:00:00+00:00", "section": ""} for n, t in enumerate(titles)]
    calls = []

    def fetch(feed):
        """فقط فیدِ اول پر است."""
        calls.append(feed)
        return rows if len(calls) == 1 else []

    got = [x["title"] for x in news.latest("خبر ورزشی", now=now, fetch=fetch)]
    assert got == [titles[2], titles[0]]


# ── کدام خبر گفته شده، با چه منبعی، و کدام تیتر اصلاً خبر است (همتای NM 4.56: WhichNewsTests)
ISNA = {"title": "بمب‌های نقل‌وانتقالاتی تاریخ لیگ برتر ایران", "summary": "افزایش احتمال حضور سردار آزمون در استقلال", "publisher": "ایسنا", "published": "2026-12-27T04:00:00+00:00"}
MEHR = {"title": "قهرمانی تاریخی در ۲۰۲۶؛ نخستین طلای والیبال ایران در جهان", "summary": "قهرمانی تاریخی تیم زیر ۱۷ سال پسر ایران در جهان", "publisher": "مهر",
        "published": "2026-12-26T07:00:00+00:00"}
TEXT = "خبر فوری: تیم زیر ۱۷ سال پسر ایران در مسابقات جهانی والیبال قهرمان شدند! این موفقیت تاریخی است. منبع: مهر"


def test_the_closest_item_wins_not_the_first():
    """خبرِ هم‌واژه‌تر برنده است، نه اولین خبرِ فهرست."""
    assert news.told(TEXT, [ISNA, MEHR]) is MEHR


def test_one_source_and_the_right_one():
    """منبعِ درست دست نمی‌خورد؛ منبعِ غلط یا دوتایی یکی می‌شود."""
    assert news.with_source(TEXT, MEHR) == TEXT
    wrong = news.with_source(TEXT.replace("منبع: مهر", "منبع: ایسنا"), MEHR)
    assert "ایسنا" not in wrong and wrong.count("منبع") == 1 and "(منبع: مهر، ۵ دی)" in wrong
    both = news.with_source(TEXT + "\n(منبع: ایسنا، ۶ دی)", MEHR)
    assert both.count("منبع") == 1 and "ایسنا" not in both


def test_yesterday_is_not_breaking_news():
    """«خبر فوری» از سرِ خبرِ دیروز برداشته می‌شود."""
    assert news.not_urgent(TEXT).startswith("تیم زیر ۱۷ سال")
    assert news.not_urgent("تیم ملی برد.") == "تیم ملی برد."


def test_a_headline_without_an_event_is_not_picked_first():
    """تیترِ بی‌اتفاق عقب‌تر از قهرمانی است، حتی اگر تازه‌تر باشد."""
    now = dt.datetime(2026, 12, 27, 5, tzinfo=dt.timezone.utc)
    rows = [{**ISNA, "url": "https://x.ir/1", "section": "ورزش"}, {**MEHR, "url": "https://x.ir/2", "section": "ورزش"}]
    assert news.latest("خبرِ ورزشیِ روز", now=now, fetch=lambda feed: rows)[0]["publisher"] == "مهر"


def test_saying_it_matters_is_not_a_point():
    """«داشتنِ برنامهٔ منظم بسیار مهم است» کاری به بیننده نمی‌گوید (همتای NM 4.56: caption_rules.is_tip)."""
    assert agent.points_of(["برای پیشرفت در ورزش، داشتن یک برنامهٔ منظم بسیار مهم است.", *POINTS[:2]]) == POINTS[:2]
