"""هم‌ترازی با NM ۴٫۵۳: ایدهٔ قابلِ‌فروش (بی‌شعار، بی‌پرسشِ بی‌جواب، عددِ فارسی) و پوششِ «male fitness instructor». / Parity with NM 4.53."""
from __future__ import annotations

from instai.ideabank import agent
from instai.styles.modest import modest_people


def test_polish_reads_like_persian():
    assert agent.polish("برایتون با پیروزی 4-0 دوم شد.", True) == "برایتون با پیروزی ۴ بر ۰ دوم شد."
    assert agent.polish("هر هفته 2-3 بار") == "هر هفته ۲-۳ بار"
    assert agent.polish("آمارهای خیره کننده و ویدیوی 1080p") == "آمارهای خیره\u200cکننده و ویدیوی 1080p"


def test_a_question_is_not_a_point():
    assert agent.points_of(["چگونه بفهمیم که گیاهانِ ما به آب نیاز دارند؟", "چه نوعِ اتصالاتی برای باغِ ما مناسب‌ترند؟"]) == []


def test_hollow_hook_becomes_concrete(monkeypatch):
    idea = {"title_fa": "خوابِ بهتر", "title_en": "Better sleep", "logline_fa": "دو کارِ ساده برای شب.", "logline_en": "Two simple evening habits.",
            "hook_fa": "خوابِ خوب، کلیدِ موفقیت است.", "hook_en": "Good sleep first.", "kind": "explainer", "tags": ["sleep"],
            "points_fa": ["گوشی را نیم ساعت پیش از خواب بیرونِ اتاق بگذار.", "هر شب در یک ساعتِ ثابت چراغ را خاموش کن."]}
    seen = {}

    def fake_call(task, schema, *, transform, **kw):
        """جوابِ مدل را مستقیم به ویرایشِ آخر می‌دهد."""
        seen["out"] = transform({"ideas": [dict(idea)]})
        return seen["out"]

    monkeypatch.setattr(agent, "call_json", fake_call)
    agent.idea_generator({"category": "personal_development", "count": 1, "instruction": "خواب"})
    assert seen["out"]["ideas"][0]["hook_fa"] == "خوابِ بهتر؛ دو کارِ مشخص."


def test_instructor_is_a_person_who_gets_clothes():
    out = modest_people("a male fitness instructor lifting a dumbbell in a gym")
    assert out.startswith("a male fitness instructor wearing a sports t-shirt") and "fully clothed" in out
