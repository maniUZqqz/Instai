"""آزمونِ «هویتِ کانال»: شکلِ داده، تطبیقِ متنِ فارسی، ذخیرهٔ نسخه‌دار و همگام‌سازیِ لحنِ صدا، متنِ پرامپتِ تولیدکننده‌ها، جادوگر، محافظِ انحراف با اصلاحِ یک‌کلیکی و دروازهٔ تأیید، نمرهٔ ثبات، فهرستِ صادقانهٔ الگوریتم، API و گزارشِ کیفیت.

Channel identity: data shape, Persian text matching, versioned save and voice-tone sync, the generator prompt text, the wizard, the drift guard with one-click fixes and the approval gate,
the consistency score, the honest algorithm checklist, the API and the quality report. Fixtures are synthetic (made-up channel, no real people)."""
from __future__ import annotations

import itertools

import pytest

from tests.conftest import finish

pytestmark = pytest.mark.django_db(transaction=True)
_N = itertools.count(1)

FITNESS = {
    "goal": {"type": "educate", "statement": "آموزشِ ورزشِ خانگی به مبتدی‌ها", "success": "ده هزار دنبال‌کنندهٔ فعال"},
    "niche": {"statement": "ورزش خانگیِ ساده برای مبتدی‌ها", "topics_in": ["ورزش", "تمرین", "تغذیه"], "topics_out": ["سیاست", "قمار"], "keywords": ["حرکت", "عضله"]},
    "audience": {"who": "مبتدی‌های ۲۰ تا ۳۵ ساله", "needs": "برنامهٔ کوتاه و بی‌وسیله"},
    "pillars": [{"title": "آموزش حرکت", "share": 60, "keywords": ["حرکت", "تمرین"]}, {"title": "تغذیه", "share": 40, "keywords": ["غذا", "پروتئین", "تغذیه"]}],
    "visual": {"style_key": "modern_tv_anime"},
    "characters": {"cast": ["سارا", "مربی"], "rule": "only_cast", "narrator": "راوی"},
    "voice": {"emotion": "warm", "intensity": 0.5, "allowed": ["warm", "calm", "happy", "excited"], "follow_script": True},
    "rhythm": {"per_week": 3, "length_min": 20, "length_max": 50},
    "never": [{"kind": "claim", "text": "وعدهٔ کاهشِ وزنِ معجزه‌آسا", "words": ["معجزه‌آسا", "معجزه"]}],
    "cta": {"required": True, "text": "برای دوستت بفرست"},
    "hashtags": {"max": 4, "required": ["ورزش_خانگی"], "banned": ["قمار"]},
}


def mk_page(api, name="ورزش‌خانه"):
    """تابعِ کمکیِ آزمون: یک صفحه (از راهِ API) و برگرداندنِ شیء."""
    from instai.pages.models import ContentPage

    j = api.post("/api/pages", {"name": name, "format": "recurring_character", "languages": ["fa"], "idea": "آموزشِ ورزشِ خانگی"}, format="json").json()
    return ContentPage.objects.get(pk=j["id"])


def mk_episode(page, title, lines, *, state="ready_for_approval", cta="", caption="", hashtags=None, speakers=None, emotions=None, duration=30, pub_status="exported"):
    """تابعِ کمکیِ آزمون: یک قسمتِ دارای فیلم‌نامه (و در صورتِ نیاز یک انتشار) با دادهٔ ساختگی."""
    from instai.publishing.models import Publication
    from instai.story import services
    from instai.story.models import Episode, Scene, Shot

    series = page.series.first() or services.create_series(page, {"title": "ورزش در خانه"})
    blocks = [{"id": i + 1, "speaker": (speakers or [""] * len(lines))[i], "text": t, "emotion": (emotions or [""] * len(lines))[i]} for i, t in enumerate(lines)]
    ep = Episode.objects.create(series=series, number=next(_N), title=title, state=state, duration_sec=duration,
                                script={"title": title, "hook": lines[0], "language": "fa", "blocks": blocks, "cta": cta})
    sc = Scene.objects.create(episode=ep, index=1)
    for i, b in enumerate(blocks):
        Shot.objects.create(scene=sc, index=i + 1, narration=b["text"], speaker=b["speaker"])
    if caption or hashtags:
        Publication.objects.create(episode=ep, caption=caption, hashtags=hashtags or [], status=pub_status)
    return ep


def save_identity(api, page, data=None, note="test"):
    """تابعِ کمکیِ آزمون: هویت را از راهِ API ذخیره می‌کند."""
    r = api.put(f"/api/pages/{page.pk}/identity", {"data": data or FITNESS, "note": note}, format="json")
    assert r.status_code == 200, r.content
    return r.json()


# ------------------------------------------------------------------ data shape and text matching

def test_normalize_is_complete_safe_and_pillar_shares_sum_to_100():
    """آزمون: هر ورودیِ نابجا کامل و امن می‌شود؛ سهمِ ستون‌ها دقیقاً ۱۰۰ می‌شود؛ قاعده‌ها شناسه و واژه می‌گیرند؛ لحنِ پیش‌فرض همیشه مجاز است."""
    from instai.chanid import schema

    assert schema.normalize(None) == schema.normalize({}) == schema.normalize(schema.default_data()) and set(schema.normalize({})) == set(schema.DEFAULTS)
    d = schema.normalize({"goal": {"type": "nonsense"}, "pillars": [{"title": "الف", "share": 1}, {"title": "ب", "share": 1}, {"title": "ج", "share": 1}, {"title": ""}],
                          "never": ["کلمهٔ بد", {"text": "x" * 500, "kind": "?"}], "voice": {"emotion": "هیجان", "allowed": ["sad", "غمگین", "zzz"]},
                          "rhythm": {"length_min": 90, "length_max": 20, "per_week": 99}, "visual": {"palette": ["#fff", "red", "#12ab34"], "aspect_ratio": "7:7"},
                          "language": {"languages": ["fa", "xx"], "primary": "en"}})
    assert d["goal"]["type"] == "grow" and [p["key"] for p in d["pillars"]] == ["p1", "p2", "p3"] and sum(p["share"] for p in d["pillars"]) == pytest.approx(100.0, abs=0.01)
    assert [r["id"] for r in d["never"]] == ["n1", "n2"] and d["never"][0]["words"] == ["کلمهٔ بد"] and d["never"][1]["kind"] == "topic" and len(d["never"][1]["text"]) == 200
    assert d["voice"]["emotion"] == "excited" and d["voice"]["allowed"][0] == "excited" and "sad" in d["voice"]["allowed"] and "zzz" not in d["voice"]["allowed"]
    assert (d["rhythm"]["length_min"], d["rhythm"]["length_max"], d["rhythm"]["per_week"]) == (20, 90, 21)
    assert d["visual"]["palette"] == ["#fff", "#12ab34"] and d["visual"]["aspect_ratio"] == "9:16" and d["language"] == {"primary": "fa", "languages": ["fa"]}
    assert schema.is_blank({}) and schema.is_blank({"rhythm": {"per_week": 5}}) and not schema.is_blank({"never": ["x"]}) and not schema.is_blank(FITNESS)


def test_persian_matching_zwnj_prefix_and_language():
    """آزمون: تطبیقِ فارسی: نیم‌فاصله و «ي/ك» یکسان، آغازِ واژه (ورزش ⇐ ورزشی)، واژهٔ کوتاه کامل، تشخیصِ زبان."""
    from instai.chanid import texts

    assert texts.find_terms("تمرینِ ورزشی برای همه", ["ورزش", "قمار"]) == ["ورزش"]
    assert texts.find_terms("این درمان معجزه‌آسا است", ["معجزه‌آسا"]) == ["معجزه‌آسا"] and texts.find_terms("این درمان معجزه‌آسا است", ["معجزه آسا"]) == []
    assert texts.find_terms("می‌رود", ["میرود"]) == ["میرود"] and texts.find_terms("کتاب", ["ك"]) == []
    assert texts.find_terms("ARTICLE about sport", ["sport"]) == ["sport"] and texts.find_terms("دارو", ["دا"]) == []
    assert texts.language_of("این یک متنِ فارسیِ نسبتاً بلند است") == "fa" and texts.language_of("this is a plain english sentence") == "en" and texts.language_of("hi") == ""
    assert texts.top_words(["ورزش خانگی ساده", "ورزش و تغذیه", "تغذیه سالم"], 3) == ["تغذیه", "ورزش"]


# ------------------------------------------------------------------ service: versions, sync, restore

def test_save_makes_versions_only_when_something_changed_and_restores_as_new(api):
    """آزمون: هر تغییرِ واقعی یک نسخه است؛ ذخیرهٔ بدونِ تغییر نسخه نمی‌سازد؛ بازگردانی نسخهٔ تازه می‌سازد و تاریخچه می‌ماند."""
    page = mk_page(api)
    r = save_identity(api, page)
    assert r["version"] == 1 and r["new_version"] and not r["blank"]
    assert save_identity(api, page)["new_version"] is False
    d2 = {**FITNESS, "goal": {**FITNESS["goal"], "statement": "هدفِ تازه"}}
    r2 = save_identity(api, page, d2, "هدف عوض شد")
    assert r2["version"] == 2 and r2["data"]["goal"]["statement"] == "هدفِ تازه"
    vs = api.get(f"/api/pages/{page.pk}/identity/versions").json()["versions"]
    assert [v["version"] for v in vs] == [2, 1] and vs[0]["current"] and vs[0]["note"] == "هدف عوض شد"
    assert api.get(f"/api/pages/{page.pk}/identity/versions/1").json()["data"]["goal"]["statement"] == FITNESS["goal"]["statement"]
    back = api.post(f"/api/pages/{page.pk}/identity/restore", {"version": 1}, format="json").json()
    assert back["version"] == 3 and back["data"]["goal"]["statement"] == FITNESS["goal"]["statement"]
    assert [v["version"] for v in api.get(f"/api/pages/{page.pk}/identity/versions").json()["versions"]] == [3, 2, 1]
    assert api.post(f"/api/pages/{page.pk}/identity/restore", {"version": 3}, format="json").status_code == 409        # already the current one
    assert api.get(f"/api/pages/{page.pk}/identity/versions/9").status_code == 404
    assert api.put(f"/api/pages/{page.pk}/identity", {"data": "x"}, format="json").status_code == 400


def test_identity_voice_tone_drives_the_audio_profile(api):
    """آزمون: لحنِ پیش‌فرضِ هویت به `audio.tone` و «احساسِ فیلم‌نامه» می‌رسد (یک منبعِ حقیقت)؛ با `sync` خاموش، پروفایلِ صدا دست‌نخورده می‌ماند."""
    page = mk_page(api)
    save_identity(api, page)
    t = api.get(f"/api/pages/{page.pk}/voice-tone").json()
    assert t["tone"]["emotion"] == "warm" and t["tone"]["intensity"] == 0.5 and t["from_script"] is True
    page2 = mk_page(api, "دوم")
    save_identity(api, page2, {**FITNESS, "voice": {**FITNESS["voice"], "sync": False}})
    assert api.get(f"/api/pages/{page2.pk}/voice-tone").json()["tone"]["emotion"] == "neutral"


# ------------------------------------------------------------------ the generators' brief

def test_brief_text_and_empty_identity(api):
    """آزمون: متنِ پرامپت بخش‌های هویت را می‌آورد؛ هویتِ خالی ⇐ هیچ چیزی (رفتارِ قدیمی)؛ ستونِ عقب‌مانده پیشنهاد می‌شود."""
    from instai.chanid import brief

    page = mk_page(api)
    assert brief.for_page(page) == "" and brief.attach({"a": 1}, page) == {"a": 1}
    save_identity(api, page)
    text = brief.for_page(page)
    assert text.startswith("CHANNEL IDENTITY") and "ورزش خانگیِ ساده" in text and "Never make content about: سیاست، قمار".replace("،", ",") in text.replace("،", ",")
    assert "آموزش حرکت 60%" in text and "تغذیه 40%" in text and "Characters (use ONLY these characters): سارا, مربی; narrator: راوی" in text
    assert "[claim] وعدهٔ کاهشِ وزنِ معجزه‌آسا" in text and "always ورزش_خانگی; never قمار" in text and "Voice tone: default warm" in text
    assert "most behind its share" in text
    assert brief.attach({}, page)["identity_brief"] == brief.for_page(page)
    assert api.get(f"/api/pages/{page.pk}/identity/brief").json()["brief"] == text


def test_every_generator_prompt_carries_the_identity(api):
    """آزمون: `call_json` متنِ هویت را به پرامپتِ سیستمیِ هر نقش اضافه می‌کند (فقط وقتی `meta` آن را دارد)؛ متای صفحه، سریال و قسمت آن را حمل می‌کنند."""
    from instai.agents.runner import call_json
    from instai.jobs.handlers.story import episode_meta, page_meta, series_meta
    from instai.providers import registry
    from instai.providers.base import LLMResult, TextProvider
    from tests.fakes import sample_from_schema

    seen = []

    class Spy(TextProvider):
        """موتورِ متنِ ساختگی که پرامپت را ثبت می‌کند."""

        name = "spy"

        def generate(self, messages, *, schema=None, **kw):
            """تابعِ کمکیِ آزمون: پیام‌ها را ثبت و جوابِ معتبر می‌دهد."""
            import json

            seen.append(messages[0]["content"])
            return LLMResult(text=json.dumps(sample_from_schema(schema)), provider="spy", model="m")

        def health(self):
            """تابعِ کمکیِ آزمون."""
            return {"ok": True}

    page = mk_page(api)
    schema = {"type": "object", "properties": {"x": {"type": "string"}}, "required": ["x"]}
    meta0 = page_meta(page)
    assert "identity_brief" not in meta0                                                    # no identity: nothing is added
    call_json("t", schema, system="SYS", user="u", meta=meta0, provider=Spy())
    assert "CHANNEL IDENTITY" not in seen[-1]
    save_identity(api, page)
    ep = mk_episode(page, "تمرینِ صبحگاهی", ["یک حرکتِ ساده"])
    for meta in (page_meta(page), series_meta(ep.series), episode_meta(ep)):
        assert meta["identity_brief"].startswith("CHANNEL IDENTITY")
    call_json("t", schema, system="SYS", user="u", meta=page_meta(page), provider=Spy())
    assert seen[-1].startswith("SYS") and "CHANNEL IDENTITY" in seen[-1] and "ورزش خانگیِ ساده" in seen[-1] and "Reply with ONLY one JSON" in seen[-1]
    n = seen[-1].count("CHANNEL IDENTITY")
    call_json("t", schema, system="SYS\nCHANNEL IDENTITY already here", user="u", meta=page_meta(page), provider=Spy())
    assert seen[-1].count("CHANNEL IDENTITY") == n                                          # never added twice
    registry.set_provider_for_tests(None)


# ------------------------------------------------------------------ the wizard

def test_wizard_proposes_from_existing_data_with_evidence_and_gaps(api):
    """آزمون: جادوگر از دادهٔ موجودِ کانال هویت پیشنهاد می‌دهد (بدونِ ذخیره)، برای هر بخش «سند» و برای نیازِ مالک «کمبود» می‌گوید؛ با `save` نسخهٔ نخست ساخته می‌شود."""
    page = mk_page(api)
    page.set_profile("identity", {"niche": "ورزشِ خانگی", "audience": "مبتدی‌ها", "theme": "تمرین", "content_rules": ["بدونِ ادعای پزشکی"]})
    page.set_profile("strategy", {"positioning": "آموزشِ ساده", "pillars": ["آموزش حرکت", "تغذیه"], "risks": ["توصیهٔ پزشکی"], "posting_goal": "آموزشِ ورزش به مبتدی‌ها"})
    page.set_profile("publishing", {"per_week": 4, "days": ["sat", "mon"], "time": "20:30"})
    api.post(f"/api/pages/{page.pk}/characters", {"name": "سارا", "role": "main"}, format="json")
    for i in range(4):
        mk_episode(page, f"تمرین شماره {i}", ["یک حرکتِ ساده برای عضله", "حرکتِ دوم"], cta="برای دوستت بفرست", caption="تمرینِ امروز #ورزش_خانگی", hashtags=["#ورزش_خانگی", "#تمرین"])
    out = api.post(f"/api/pages/{page.pk}/identity/wizard", {}, format="json").json()
    d = out["data"]
    assert d["goal"] == {"type": "educate", "statement": "آموزشِ ورزش به مبتدی‌ها", "success": ""} and d["niche"]["statement"] == "ورزشِ خانگی"
    assert [p["title"] for p in d["pillars"]] == ["آموزش حرکت", "تغذیه"] and [p["share"] for p in d["pillars"]] == [50.0, 50.0]
    assert d["characters"]["cast"] == ["سارا"] and d["rhythm"]["per_week"] == 4 and d["rhythm"]["days"] == ["sat", "mon"] and d["rhythm"]["time"] == "20:30"
    assert "حرکت" in d["niche"]["keywords"] and d["cta"] == {"required": True, "text": "برای دوستت بفرست"} and "ورزش_خانگی" in d["hashtags"]["required"]
    assert [r["text"] for r in d["never"]] == ["بدونِ ادعای پزشکی", "توصیهٔ پزشکی"]
    assert {"goal", "niche", "pillars", "visual", "voice"} <= set(out["evidence"]) and any(g["field"] == "niche" for g in out["gaps"]) and out["stats"]["episodes"] == 4
    assert api.get(f"/api/pages/{page.pk}/identity").json()["exists"] is False           # a proposal is not saved
    saved = api.post(f"/api/pages/{page.pk}/identity/wizard", {"save": True}, format="json").json()
    assert saved["saved"] and saved["version"] == 1
    assert api.get(f"/api/pages/{page.pk}/identity/versions").json()["versions"][0]["actor"] == "wizard"


# ------------------------------------------------------------------ the drift guard

def test_no_identity_means_no_findings_and_old_behaviour(api):
    """آزمون: بدونِ هویت محافظ هیچ‌چیز نمی‌گوید، ردیفی در گزارشِ کیفیت نمی‌گذارد و تأیید مثلِ قبل است."""
    from instai.chanid import guard

    page = mk_page(api)
    ep = mk_episode(page, "هر چیزی", ["معجزه است"])
    rep = guard.check(ep)
    assert rep["enabled"] is False and rep["findings"] == [] and rep["status"] == "ok" and guard.qc_row(ep) is None
    guard.gate(ep, "approved")                                                             # no exception


def test_clean_episode_passes_and_a_rule_break_is_a_blocking_finding_with_a_fix(api):
    """آزمون: قسمتِ هم‌خوان نمرهٔ ۱۰۰ می‌گیرد؛ واژهٔ ممنوع در کپشن یافتهٔ بلوکه با «اصلاحِ یک‌کلیکی» است که جمله و هشتگ را برمی‌دارد."""
    from instai.chanid import guard

    page = mk_page(api)
    save_identity(api, page)
    good = mk_episode(page, "یک حرکتِ ساده", ["یک حرکتِ ساده برای تمرینِ مبتدی‌ها", "حرکت را آرام تکرار کن"], cta="برای دوستت بفرست",
                      caption="تمرینِ امروز.\nبرای دوستت بفرست", hashtags=["#ورزش_خانگی", "#تمرین"], speakers=["", "سارا"])
    rep = guard.check(good)
    assert rep["enabled"] and rep["findings"] == [] and rep["score"] == 100 and rep["status"] == "ok" and rep["identity_version"] == 1
    bad = mk_episode(page, "رژیمِ تند", ["یک حرکتِ ساده برای تمرین"], cta="برای دوستت بفرست", caption="با این رژیم معجزه‌آسا لاغر شو.\nبرای دوستت بفرست", hashtags=["#ورزش_خانگی", "#معجزه"])
    rep = guard.check(bad)
    f = next(x for x in rep["findings"] if x["code"] == "never")
    assert f["level"] == "block" and rep["status"] == "block" and rep["score"] <= 70 and "caption" in f["detail"]["where"] and f["fix"]["action"] == "scrub_caption"
    assert "قاعدهٔ «وعدهٔ کاهشِ وزنِ معجزه‌آسا» شکسته" in f["message_fa"]
    out = guard.apply_fix(bad, f["id"])
    assert out["ok"] and not [x for x in out["report"]["findings"] if x["code"] == "never"]
    pub = bad.publications.first()
    assert "معجزه" not in pub.caption and "برای دوستت بفرست" in pub.caption and pub.hashtags == ["#ورزش_خانگی"]


def test_each_finding_type_and_its_fix(api):
    """آزمون: موضوعِ ممنوع، بی‌ارتباط با زمینه، ستونِ نامعلوم، سبک، شخصیتِ بیرونی، لحن، زبان، طول، CTA و هشتگ هرکدام یافتهٔ جدا دارند و اصلاح‌های یک‌کلیکی کار می‌کنند."""
    from instai.chanid import guard, service
    from instai.styles import library
    from instai.story.models import Shot

    page = mk_page(api)
    save_identity(api, page)
    other_style = next(s["key"] for s in library.list_presets("style") if s["key"] != "modern_tv_anime")
    ep = mk_episode(page, "رأی‌گیری", ["امروز دربارهٔ سیاست و قمار حرف می‌زنیم", "بحثِ داغ"], caption="سلام hello", hashtags=["#الف", "#ب", "#پ", "#ت", "#ث", "#قمار"],
                    speakers=["", "غریبه"], emotions=["غمگین", "هیجان"], duration=300)
    ep.series.look = {"style_key": other_style}
    ep.series.save()
    rep = guard.check(ep)
    codes = {x["code"]: x for x in rep["findings"]}
    assert {"topic_out", "pillar", "style", "cast", "voice", "length", "cta", "hashtags"} <= set(codes), sorted(codes)
    assert codes["topic_out"]["level"] == "block" and "سیاست" in codes["topic_out"]["message_fa"] and codes["topic_out"]["fix"] is None
    assert codes["cast"]["detail"] is not None and "غریبه" in codes["cast"]["message_fa"] and codes["voice"]["detail"] == {}
    # set the style back, add the speaker to the cast, restore the tone of the outside lines, add the CTA, fix hashtags, assign a pillar
    for code in ("style", "cast", "voice", "cta", "hashtags", "pillar"):
        fnd = next(x for x in guard.check(ep)["findings"] if x["code"] == code)
        res = guard.apply_fix(ep, fnd["id"])
        assert res["ok"] and res["message_fa"]
    after = {x["code"] for x in guard.check(ep)["findings"]}
    assert not ({"style", "cast", "voice", "cta", "hashtags", "pillar"} & after), after
    assert library.look_of(page, ep.series)["style_key"] == "modern_tv_anime"
    assert "غریبه" in service.data_of(page)["characters"]["cast"] and service.get(page).version == 2
    assert Shot.objects.filter(scene__episode=ep, tone__emotion="warm").exists()
    pub = ep.publications.first()
    assert "برای دوستت بفرست" in pub.caption and pub.hashtags[0] == "#ورزش_خانگی" and len(pub.hashtags) <= 4 and "#قمار" not in pub.hashtags
    # a finding without a fix cannot be "fixed"; a stale id is a 404; a finding can be accepted as an exception
    topic = next(x for x in guard.check(ep)["findings"] if x["code"] == "topic_out")
    assert api.post(f"/api/episodes/{ep.pk}/identity-check/fix", {"finding": topic["id"]}, format="json").status_code == 409
    assert api.post(f"/api/episodes/{ep.pk}/identity-check/fix", {"finding": "never:n9"}, format="json").status_code == 404
    r = api.post(f"/api/episodes/{ep.pk}/identity-check/fix", {"finding": topic["id"], "dismiss": True}, format="json").json()
    assert r["ok"] and not [x for x in r["report"]["findings"] if x["code"] == "topic_out"] and [x["code"] for x in r["report"]["dismissed"]] == ["topic_out"]
    assert [x["id"] for x in api.get(f"/api/episodes/{ep.pk}/identity-check").json()["dismissed"]] == [topic["id"]]      # kept on the next check


def test_strict_mode_refuses_only_the_approval_not_readiness(api):
    """آزمون: در حالتِ سخت‌گیر فقط «تأیید» قسمتِ دارای یافتهٔ بلوکه رد می‌شود (آماده‌شدن و رندر هرگز)؛ در حالتِ هشدار هیچ‌چیز بلوکه نمی‌شود؛ پس از اصلاح تأیید ممکن است."""
    from instai.assets.models import Asset
    from instai.chanid import guard
    from instai.core.errors import DomainError
    from instai.story import services, states

    page = mk_page(api)
    save_identity(api, page, {**FITNESS, "guard": {"strictness": "block"}})
    ep = mk_episode(page, "قمارِ ورزشی", ["بیایید دربارهٔ قمار بحث کنیم"], state=states.QUALITY_REVIEW, cta="برای دوستت بفرست")
    Asset.objects.create(kind="video", role="preview", path="x.mp4", episode=ep, is_current=True)
    services.transition(ep, states.READY_FOR_APPROVAL, reason="test")                      # readiness is recorded, never refused
    assert ep.state == states.READY_FOR_APPROVAL and ep.drift_checks.get().status == "block"
    with pytest.raises(DomainError) as e:
        services.transition(ep, states.APPROVED, reason="test")
    assert e.value.code == "identity_drift" and "قمار" in str(e.value)
    ep.refresh_from_db()
    assert ep.state == states.READY_FOR_APPROVAL
    r = api.post(f"/api/episodes/{ep.pk}/approve")                                             # the same refusal through the API
    assert r.status_code == 409 and r.json()["error"]["code"] == "identity_drift" and r.json()["error"]["details"]["findings"][0]["id"].startswith("topic_out")
    save_identity(api, page, {**FITNESS, "guard": {"strictness": "warn"}})
    assert services.transition(ep, states.APPROVED, reason="test").state == states.APPROVED          # warn mode never blocks
    ep2 = mk_episode(page, "قسمتِ تمیز", ["یک حرکتِ ساده برای تمرین"], state=states.READY_FOR_APPROVAL, cta="برای دوستت بفرست")
    Asset.objects.create(kind="video", role="preview", path="y.mp4", episode=ep2, is_current=True)
    save_identity(api, page, {**FITNESS, "guard": {"strictness": "block"}})
    guard.gate(ep2, states.APPROVED)                                                        # a clean episode passes even when strict


def test_new_publication_defaults_follow_the_identity_but_never_rewrite_what_the_user_typed(api):
    """آزمون: کپشن و هشتگِ پیش‌فرضِ انتشارِ تازه از هویت می‌آید (لازم‌ها اول، ممنوع‌ها بیرون، سقف، دعوت به اقدام)؛ نوشتهٔ خودِ کاربر دست نمی‌خورد؛ بدونِ هویت همان رفتارِ قدیمی."""
    page = mk_page(api)
    page.set_profile("publishing", {"hashtags": ["#قمار", "#الف", "#ب", "#پ", "#ت", "#ث"]})
    ep = mk_episode(page, "یک حرکت", ["یک حرکتِ ساده برای تمرین"])
    old = api.post(f"/api/pages/{page.pk}/publications", {"episode": ep.pk}, format="json").json()
    assert old["caption"] == "یک حرکت" and old["hashtags"] == ["#قمار", "#الف", "#ب", "#پ", "#ت", "#ث"]          # no identity: the old behaviour
    save_identity(api, page)
    new = api.post(f"/api/pages/{page.pk}/publications", {"episode": ep.pk}, format="json").json()
    assert new["caption"] == "یک حرکت" + chr(10) * 2 + "برای دوستت بفرست" and new["hashtags"] == ["#ورزش_خانگی", "#الف", "#ب", "#پ"]
    own = api.post(f"/api/pages/{page.pk}/publications", {"episode": ep.pk, "caption": "نوشتهٔ خودم", "hashtags": ["#x", "#قمار"]}, format="json").json()
    assert own["caption"] == "نوشتهٔ خودم" and own["hashtags"] == ["#x", "#قمار"]


# ------------------------------------------------------------------ consistency score and the algorithm list

def test_consistency_score_dimensions_and_trend(api):
    """آزمون: نمرهٔ ثبات: بدونِ هویت `enabled=False`؛ با چند پستِ هم‌خوان بالا؛ پستِ بیرون از زمینه و خارج از ستون آن را پایین می‌آورد؛ بُعدِ بی‌داده «نامعلوم» است و در میانگین نمی‌آید؛ روند ذخیره می‌شود."""
    from instai.chanid import score

    page = mk_page(api)
    assert score.consistency(page)["enabled"] is False
    save_identity(api, page)
    assert score.consistency(page)["score"] is None                                          # no episodes: unknown, not zero
    for i in range(4):
        mk_episode(page, f"تمرین {i}", ["یک حرکتِ ساده برای تمرین", "حرکت را تکرار کن"] if i % 2 == 0 else ["غذای سالم و پروتئین", "تغذیهٔ درست"],
                   emotions=["", ""], caption="تمرین", hashtags=["#ورزش_خانگی"])
    good = api.post(f"/api/pages/{page.pk}/identity/consistency", {"window": 12}, format="json").json()
    dims = {x["key"]: x for x in good["dims"]}
    assert good["enabled"] and good["n"] == 4 and good["score"] >= 80 and dims["niche"]["score"] == 100 and dims["style"]["score"] == 100
    assert dims["pillars"]["score"] >= 90 and dims["rules"]["score"] == 100 and dims["rhythm"]["score"] is not None and good["score"] >= 70 and not good["preliminary"]
    assert dims["voice"]["score"] == 100
    for i in range(3):
        mk_episode(page, f"سیاست {i}", ["بحثِ سیاست و قمار"], caption="بحث")
    bad = api.get(f"/api/pages/{page.pk}/identity/consistency").json()
    assert bad["score"] < good["score"] - 10 and bad["delta"] == bad["score"] - good["score"] and bad["advice"]
    assert {x["key"]: x for x in bad["dims"]}["niche"]["score"] < 80 and {x["key"]: x for x in bad["dims"]}["rules"]["score"] < 80
    assert bad["history"][0]["score"] == good["score"]
    assert "ثبات" in bad["summary_fa"] and not any(c in bad["summary_fa"] for c in "0123456789")                  # Persian digits in a Persian sentence


def test_algorithm_checklist_is_honest(api):
    """آزمون: فهرستِ الگوریتم هر مورد را با «پایه» (گفتهٔ پلتفرم یا تجربهٔ رایج) می‌آورد، هشدارِ «بدونِ تضمین» دارد، چیزی را که برنامه نمی‌تواند بسنجد «todo» می‌گذارد، و عددِ جادویی یا وعدهٔ دیده‌شدن ندارد."""
    from instai.chanid import algo

    page = mk_page(api)
    save_identity(api, page)
    for i in range(3):
        mk_episode(page, f"تمرین {i}", ["یک حرکتِ ساده برای تمرین"], cta="برای دوستت بفرست", caption="تمرینِ حرکت", hashtags=["#الف"])
    j = api.get(f"/api/pages/{page.pk}/identity/algorithm").json()
    assert "تضمین" in j["disclaimer_fa"] and "guarantee" in j["disclaimer_en"].lower() and j["identity"] is True
    items = {i["key"]: i for i in j["items"]}
    assert {"niche", "hook", "vertical", "length", "subtitles", "rhythm", "ai_label", "original", "caption_words", "hashtags", "cta", "measure"} <= set(items)
    assert all(i["basis"] in algo.BASIS and i["basis_fa"] and i["why_fa"] and i["how_fa"] and i["status"] in ("ok", "warn", "todo", "na") for i in j["items"])
    assert items["original"]["status"] == "todo" and items["measure"]["status"] == "todo" and items["niche"]["status"] == "ok" and items["hook"]["status"] == "ok"
    assert items["hashtags"]["status"] == "ok" and items["rhythm"]["status"] in ("ok", "warn")
    blob = " ".join(i["title_fa"] + i["why_fa"] + i["detail_fa"] + i["how_fa"] for i in j["items"])
    for forbidden in ("تضمینی", "حتماً وایرال", "ویروسی می‌شود", "صددرصد", "۱۰۰٪ دیده"):
        assert forbidden not in blob
    assert j["summary"]["todo"] >= 3
    blank = mk_page(api, "خالی")
    assert api.get(f"/api/pages/{blank.pk}/identity/algorithm").json()["identity"] is False


# ------------------------------------------------------------------ in the pipeline: QC report and the real run

def test_quality_report_has_the_identity_row_only_with_an_identity(api, worker, ffmpeg_available):
    """آزمون سرتاسری: با هویتِ دارای «هرگز نکن»ِ ناسازگار، گزارشِ کیفیتِ قسمتِ ساخته‌شده ردیفِ `channel_identity` با هشدار دارد؛ بدونِ هویت چنین ردیفی نیست؛ و رندر هرگز بلوکه نمی‌شود حتی در حالتِ سخت‌گیر."""
    from tests.test_pipeline_e2e import build_episode, produce

    page, sid, ep_id = build_episode(api, worker)
    ep = produce(api, worker, ep_id, "preview")
    assert "channel_identity" not in {c["name"] for c in ep["qc"]["checks"]}
    from instai.pages.models import ContentPage

    pg = ContentPage.objects.get(pk=page["id"])
    word = ep["qc"] and api.get(f"/api/episodes/{ep_id}").json()["title"].split()[0]
    save_identity(api, pg, {**FITNESS, "never": [{"kind": "word", "text": word, "words": [word]}], "guard": {"strictness": "block"}})
    r = api.post(f"/api/episodes/{ep_id}/produce", {"mode": "preview"}, format="json")
    assert r.status_code == 202
    ep = produce(api, worker, ep_id, "preview")
    assert ep["state"] == "ready_for_approval"                                              # strict mode does not stop the render
    row = next(c for c in ep["qc"]["checks"] if c["name"] == "channel_identity")
    assert row["level"] == "warn" and "نمی‌خواند" in row["message"]
    chk = api.get(f"/api/episodes/{ep_id}/identity-check").json()
    assert chk["status"] == "block" and any(x["code"] == "never" for x in chk["findings"])


# ------------------------------------------------------------------ review fixes of 0.26.0 (0.27.0)

LONG_RULE = "ادعای درمانِ بیماری با غذا هرگز نکن"
TOO_LONG_RULE = "هرگز دربارهٔ سیاست و انتخابات و جنگ و تحریم و دولت و مجلس صحبت نکن"


def test_long_never_rules_are_checked_by_sentence_or_reported_as_unchecked(api):
    """آزمون: قاعدهٔ بلندِ بی‌واژه دیگر بی‌صدا رها نمی‌شود: با ۱ تا ۴ واژهٔ کلیدی «همه در یک جمله» سنجیده می‌شود (و اصلاحش فقط همان جمله را برمی‌دارد)، با واژه‌های کلیدیِ زیاد
    «سنجیده‌نشده» گزارش می‌شود (در گزارشِ قسمت، نمرهٔ ثبات و جادوگر)، و ذخیرهٔ دوبارهٔ همان داده نسخهٔ تازه نمی‌سازد (بازبینیِ 0.26.0)."""
    from instai.chanid import guard, schema, score

    rules = schema.normalize_never([{"kind": "claim", "text": LONG_RULE, "words": []}, {"kind": "topic", "text": TOO_LONG_RULE}, {"kind": "word", "text": "قمار"}])
    assert (rules[0]["check"], rules[0]["auto_words"]) == ("sentence", ["درمان", "بیماری", "غذا"])
    assert (rules[1]["check"], rules[1]["auto_words"]) == ("none", []) and (rules[2]["check"], rules[2]["words"]) == ("words", ["قمار"])
    assert schema.normalize_never([{"text": LONG_RULE, "check": "none", "auto_words": ["x"]}])[0]["check"] == "sentence"       # never taken from the client
    page = mk_page(api)
    data = {**FITNESS, "never": FITNESS["never"] + [{"kind": "claim", "text": LONG_RULE, "words": []}, {"kind": "topic", "text": TOO_LONG_RULE}]}
    save_identity(api, page, data)
    assert save_identity(api, page, data)["new_version"] is False
    bad = mk_episode(page, "غذای سالم", ["یک حرکتِ ساده برای تمرین", "این غذا بیماری را درمان می‌کند"], cta="برای دوستت بفرست",
                     caption="این غذا بیماری را درمان می‌کند.\nغذای سالم بخورید.\nبرای دوستت بفرست", hashtags=["#ورزش_خانگی"])
    rep = api.get(f"/api/episodes/{bad.pk}/identity-check").json()
    f = next(x for x in rep["findings"] if x["code"] == "never" and x["detail"]["text"] == LONG_RULE)
    assert f["level"] == "block" and "همه در یک جمله" in f["message_fa"] and f["detail"]["mode"] == "sentence" and f["fix"] is None       # also in the script: no caption-only fix
    assert [x["text"] for x in rep["unchecked_rules"]] == [TOO_LONG_RULE] and "سنجیده نشد" in rep["summary_fa"]
    apart = mk_episode(page, "غذای سالم", ["غذا مهم است.", "بیماری بد است.", "درمان لازم است."], cta="برای دوستت بفرست")
    assert not [x for x in guard.check(apart)["findings"] if x["code"] == "never"]                       # the words in different sentences: no break
    only_cap = mk_episode(page, "تمرین", ["یک حرکتِ ساده برای تمرین"], cta="برای دوستت بفرست",
                          caption="این غذا بیماری را درمان می‌کند.\nغذای سالم بخورید.\nبرای دوستت بفرست", hashtags=["#ورزش_خانگی", "#غذا"])
    f2 = next(x for x in guard.check(only_cap)["findings"] if x["code"] == "never")
    assert f2["fix"]["action"] == "scrub_caption" and f2["fix"]["params"]["all"] is True
    guard.apply_fix(only_cap, f2["id"])
    pub = only_cap.publications.first()
    assert "درمان" not in pub.caption and "غذای سالم بخورید" in pub.caption and pub.hashtags == ["#ورزش_خانگی", "#غذا"]       # only the breaking sentence went
    dims = {x["key"]: x for x in score.consistency(page)["dims"]}
    assert "سنجیده نشده" in dims["rules"]["reason_fa"] and dims["rules"]["tip_fa"]
    page2 = mk_page(api, "جادوگر")
    page2.set_profile("strategy", {"risks": [TOO_LONG_RULE]})
    gaps = api.post(f"/api/pages/{page2.pk}/identity/wizard", {}, format="json").json()["gaps"]
    assert any(g["field"] == "never_words" and "سیاست" in g["message_fa"] for g in gaps)


def test_guard_messages_name_styles_tones_and_languages_in_persian(api):
    """آزمون: پیام‌های فارسیِ محافظ نامِ فارسیِ سبک، لحن و زبان را دارند و هیچ کلیدِ خام یا نامِ انگلیسی (sad، western_2d_tv، Modern TV anime، en) در آن‌ها نیست (بازبینیِ 0.26.0)."""
    from instai.chanid import guard

    page = mk_page(api)
    save_identity(api, page, {**FITNESS, "voice": {**FITNESS["voice"], "sync": False}})
    api.put(f"/api/pages/{page.pk}/voice-tone", {"tone": {"emotion": "sad"}}, format="json")              # the channel tone leaves the identity's frame
    ep = mk_episode(page, "Morning workout", ["This is a simple move for beginners to train at home", "Repeat it slowly"], cta="برای دوستت بفرست")
    ep.series.look = {"style_key": "western_2d_tv"}
    ep.series.save()
    codes = {x["code"]: x for x in guard.check(ep)["findings"]}
    assert "غمگین" in codes["voice"]["message_fa"] and "sad" not in codes["voice"]["message_fa"]
    st = codes["style"]
    assert "کارتون تلویزیونی غربی" in st["message_fa"] and "انیمهٔ تلویزیونی مدرن" in st["message_fa"] and "انیمهٔ تلویزیونی مدرن" in st["fix"]["label_fa"]
    assert "western_2d_tv" not in st["message_fa"] and "Modern TV anime" not in st["message_fa"]
    assert "انگلیسی" in codes["language"]["message_fa"] and "«en»" not in codes["language"]["message_fa"] and "فارسی" in codes["language"]["message_fa"]


def test_voice_tone_sync_is_two_way_and_unrelated_saves_keep_the_settings_tone(api):
    """آزمون: هم‌گامیِ لحن دوطرفه است: تغییرِ لحن در «تنظیمات ← صدا» (هم `voice-tone` و هم ذخیرهٔ پروفایلِ صدا) هویت را نسخهٔ تازه می‌کند و حالتِ تازه مجاز می‌شود؛ ذخیرهٔ بی‌ربطِ هویت
    لحنِ تنظیمات را بازنویسی نمی‌کند؛ با هم‌گامیِ خاموش هیچ‌کدام به دیگری نمی‌رسد (بازبینیِ 0.26.0)."""
    from instai.chanid import guard, service

    page = mk_page(api)
    save_identity(api, page)
    ep = mk_episode(page, "تمرین", ["یک حرکتِ ساده برای تمرین", "حرکت را تکرار کن"], cta="برای دوستت بفرست")
    assert api.get(f"/api/pages/{page.pk}/voice-tone").json()["identity_sync"] is True
    r = api.put(f"/api/pages/{page.pk}/voice-tone", {"tone": {"emotion": "sad", "intensity": 0.7}}, format="json").json()
    assert r["identity_synced"] is True and r["tone"]["emotion"] == "sad"
    d = service.data_of(page)
    assert d["voice"]["emotion"] == "sad" and d["voice"]["intensity"] == 0.7 and "sad" in d["voice"]["allowed"] and service.get(page).version == 2
    assert service.versions(page)[0]["actor"] == "settings" and service.versions(page)[0]["version"] == 2
    assert not [x for x in guard.check(ep)["findings"] if x["code"] == "voice"]                         # the guard follows: no line is "outside the frame"
    cur = api.get(f"/api/pages/{page.pk}/identity").json()["data"]
    save_identity(api, page, {**cur, "hashtags": {**cur["hashtags"], "max": 6}}, "فقط سقفِ هشتگ")      # an unrelated change
    assert api.get(f"/api/pages/{page.pk}/voice-tone").json()["tone"]["emotion"] == "sad"
    assert api.put(f"/api/pages/{page.pk}/profiles/audio", {"tone": {"emotion": "calm", "intensity": 0.5}}, format="json").status_code == 200
    assert service.data_of(page)["voice"]["emotion"] == "calm" and service.get(page).version == 4
    v = service.get(page).version
    api.put(f"/api/pages/{page.pk}/profiles/audio", {"target_lufs": -14}, format="json")                # the tone did not change: no new identity version
    assert service.get(page).version == v
    cur = api.get(f"/api/pages/{page.pk}/identity").json()["data"]
    save_identity(api, page, {**cur, "voice": {**cur["voice"], "emotion": "happy"}})                     # the identity's own voice change still drives the settings
    assert api.get(f"/api/pages/{page.pk}/voice-tone").json()["tone"]["emotion"] == "happy"
    off = mk_page(api, "جدا")
    save_identity(api, off, {**FITNESS, "voice": {**FITNESS["voice"], "sync": False}})
    r = api.put(f"/api/pages/{off.pk}/voice-tone", {"tone": {"emotion": "angry"}}, format="json").json()
    assert r["identity_synced"] is False and r["identity_sync"] is False and service.data_of(off)["voice"]["emotion"] == "warm" and service.get(off).version == 1
    blank = mk_page(api, "بی‌هویت")
    assert api.put(f"/api/pages/{blank.pk}/voice-tone", {"tone": {"emotion": "angry"}}, format="json").json()["identity_synced"] is False
    assert service.get(blank) is None
