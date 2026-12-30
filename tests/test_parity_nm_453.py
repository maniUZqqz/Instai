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
    assert out.startswith("a male fitness instructor wearing a plain t-shirt") and "fully clothed" in out


def test_one_register_tags_and_contact_endings():
    """کپشنِ دولحنه معیار می‌شود، چند هشتگ در یک خانه جدا می‌شود و پایانِ «پیوند» ناتمام نیست."""
    from types import SimpleNamespace

    from instai.agents import pipeline_roles
    from instai.publishing import caption_lint, fa_register, hashtags

    assert fa_register.to_written("می‌دونستید یک کم تنفس می‌تواند تمرینتان را متحول کنه؟") == "می‌دانستید کمی تنفس می‌تواند تمرینتان را متحول کند؟"
    assert fa_register.to_written("می‌خواید تمرین رو بسازید؟ بهتون کمک می‌کنه.") == "می‌خواهید تمرین را بسازید؟ به شما کمک می‌کند."
    for same in ("ستونِ بتون و باغِ زیتون رو به رشد است.", "ضد کنه", "https://a.ir #رو_به_رو"):
        assert fa_register.to_written(same) == same
    assert hashtags.parse(["آبپاش_#_ABAone_#آبیاری", "#سریال"]) == ["آبپاش", "ABAone", "آبیاری", "#سریال"]
    body = "این قسمت دربارهٔ تصمیمی است که همه‌چیز را عوض می‌کند و هیچ‌کس نمی‌داند پشتِ در چه چیزی منتظرِ قهرمانِ داستان است. " * 2
    codes = lambda s: {w["code"] for w in caption_lint.check(s)}
    assert "truncated" not in codes(body + "ادامه: https://example.ir/x") and "truncated" in codes(body + "و همچنین")
    result = SimpleNamespace(data={"posts": [{"id": "p1", "caption": "یه تصمیم سخت؛ قهرمان را چه می‌شود؟ در رو باز می‌کنه."}, {"id": "p2", "caption": "در رو باز کن!"}]})
    pipeline_roles._one_register(result)
    assert result.data["posts"][0]["caption"] == "یک تصمیم سخت؛ قهرمان را چه می‌شود؟ در را باز می‌کند."
    assert result.data["posts"][1]["caption"] == "در رو باز کن!"


def test_marks_and_half_spaces_do_not_cut_a_hashtag():
    """آزمون: نیم‌فاصله و خط‌تیره در هشتگ «_» می‌شود (همتای NM 4.54)."""
    from instai.publishing import hashtags

    assert hashtags.clean("Gear_-_drive_sprinkler") == "Gear_drive_sprinkler"
    assert hashtags.clean("#بدن\u200cسازی") == "بدن_سازی"
    assert hashtags.clean("# هوش  مصنوعی") == "هوش_مصنوعی"


def test_a_bare_belly_is_not_described_to_the_image_model():
    """«torso and legs visible» made a bare midriff (NM poster 52): the words go, the picture of the scene stays. / وصفِ شکم و پای پیدا از پرامپت می‌رود."""
    from instai.styles.modest import modest_negative, modest_people

    out = modest_people("A woman running on a track, torso and legs visible, dawn light")
    assert "visible" not in out and "dawn light" in out and "fully clothed" in out
    assert "bare midriff" in modest_negative("blurry")


def test_a_model_number_is_not_a_person():
    """"model CUDU23" is a product code and "female thread" a pipe end; neither gets a t-shirt (NM picture 55). / کدِ کالا و سرِ نر و مادهٔ لوله آدم نیستند."""
    from instai.styles.modest import modest_people

    for text in ("A sprinkler, model CUDU23, on a table", "A valve with a female threaded outlet and a male thread"):
        assert modest_people(text) == text
    assert "fully clothed" in modest_people("A model in a park")


def test_the_verb_stays_with_the_reader():
    """وسطِ حرف زدن با «شما» فعل سوم‌شخص نمی‌شود؛ جمله‌ای که فاعل دارد دست نمی‌خورد (کپشنِ واقعیِ چغر، ۱۴۰۵/۱۰/۰۹)."""
    from instai.publishing import fa_register

    bad = "چغر به شما کمک می‌کند تا یک برنامهٔ منظم داشته باشید. با ایجاد عادت‌های درست و رعایت نظم روزانه، به اهداف ورزشی خود نزدیک‌تر خواهند شد. برای شروع، یک برنامه بسازید!"
    assert fa_register.reader_verb(bad) == bad.replace("خواهند شد", "خواهید شد")
    assert fa_register.unify({"a": bad})["a"] == bad.replace("خواهند شد", "خواهید شد")
    for good in ("برنامه به شما کمک می‌کند. ورزشکارها با تمرین، به اهداف خود نزدیک‌تر خواهند شد.", "به شما کمک می‌کند. با این روش کاربران به هدف خود خواهند رسید.",
                 "شما برنامه می‌سازید. در باشگاه، اعضا به هدف خود خواهند رسید.", "بدون هدف، تمرین‌ها بی‌نتیجه خواهند بود."):
        assert fa_register.reader_verb(good) == good
