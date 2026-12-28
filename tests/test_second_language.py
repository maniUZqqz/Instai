"""آزمونِ «فیلمِ زبانِ دوم» (production/second_language.py): همان تصویرها، گفتار و زیرنویسِ ترجمه‌شده، بدونِ دست زدن به فیلمِ اصلی.

The film in a second language: same pictures, translated speech and subtitles; the original film, cover and episode state stay as they were."""
from __future__ import annotations

import pytest

from instai.assets.models import Asset
from instai.production import pipeline, second_language
from instai.story.models import Episode
from tests.conftest import finish
from tests.test_pipeline_e2e import build_episode, produce

pytestmark = [pytest.mark.django_db(transaction=True)]


@pytest.mark.slow
def test_the_english_film_leaves_the_persian_one_alone(api, worker, ffmpeg_available):
    """ترجمه ⇐ فیلمِ انگلیسی ⇐ ویدیوی جدا با زیرنویسِ انگلیسی؛ کاور، وضعیت، گفتار و ویدیوی فارسی همان است؛ اصلاحِ ترجمه فقط همان جمله را دوباره می‌گوید."""
    _page, _sid, ep_id = build_episode(api, worker)
    url = f"/api/episodes/{ep_id}/language-film"
    r = api.post(url, {"language": "en"}, format="json")
    assert r.status_code >= 400 and "ترجمه" in r.content.decode()
    finish(api, worker, api.post(f"/api/episodes/{ep_id}/translate", {"language": "en"}, format="json"))
    r = api.post(url, {"language": "en"}, format="json")
    assert r.status_code >= 400 and "فیلمِ اصلی" in r.content.decode()
    produce(api, worker, ep_id, "preview")
    before = {a.role: a.pk for a in Asset.objects.filter(episode_id=ep_id, is_current=True, shot__isnull=True)}
    spoken = set(Asset.objects.filter(episode_id=ep_id, role="narration", is_current=True).values_list("pk", flat=True))
    state = Episode.objects.get(pk=ep_id).state

    done = finish(api, worker, api.post(url, {"language": "en"}, format="json"))["result"]
    assert done["language"] == "en" and done["mode"] == "preview"
    after = {a.role: a.pk for a in Asset.objects.filter(episode_id=ep_id, is_current=True, shot__isnull=True)}
    assert {k: after[k] for k in before} == before and "preview_en" in after
    assert set(Asset.objects.filter(episode_id=ep_id, role="narration", is_current=True).values_list("pk", flat=True)) == spoken
    assert Episode.objects.get(pk=ep_id).state == state

    ep = Episode.objects.select_related("series__page").get(pk=ep_id)
    row = api.get(url).json()["languages"][0]
    assert row["language"] == "en" and row["outdated"] == [] and row["video"]["role"] == "preview_en" and not row["video"]["stale"]
    assert [s.subtitle for s in pipeline.shot_specs_full(ep, "preview", "en")[0] if s.subtitle] == [x["text"] for x in row["lines"]]
    assert all(s.subtitle == x.narration for s, x in zip(pipeline.shot_specs(ep, "preview")[0], second_language.services.all_shots(ep)))

    first = row["lines"][0]
    row = api.patch(url, {"language": "en", "lines": {str(first["shot"]): "A better line."}}, format="json").json()["languages"][0]
    assert row["lines"][0]["text"] == "A better line." and row["video"]["stale"]
    count = Asset.objects.filter(episode_id=ep_id, role="narration_en").count()
    finish(api, worker, api.post(url, {"language": "en"}, format="json"))
    assert Asset.objects.filter(episode_id=ep_id, role="narration_en").count() == count + 1


@pytest.fixture
def ep():
    """قسمتِ دو نمایی با ترجمهٔ انگلیسی."""
    from instai.pages.models import ContentPage
    from instai.story.models import Scene, Series, Shot

    page = ContentPage.objects.create(name="آزمون", languages=["fa"])
    e = Episode.objects.create(series=Series.objects.create(page=page, title="سری"), number=1, title="یک")
    sc = Scene.objects.create(episode=e, index=1, title="الف")
    a, b = (Shot.objects.create(scene=sc, index=i, narration=t, duration_sec=4, technique="still_kenburns") for i, t in ((1, "سلام."), (2, "خداحافظ.")))
    e.translations = {"en": {"shots": {str(a.pk): "Hello.", str(b.pk): "Goodbye."}, "source": {str(a.pk): "سلام.", str(b.pk): "خداحافظ."}}}
    e.save()
    return e


def test_a_line_changed_after_the_translation_is_named(ep):
    """نمایی که متنش بعد از ترجمه عوض شده با شماره‌اش گفته می‌شود و فیلم ساخته نمی‌شود."""
    from instai.core.errors import DomainError

    s = second_language.services.all_shots(ep)[1]
    s.narration = "به امیدِ دیدار."
    s.save()
    assert second_language.outdated(ep, "en") == [2]
    with pytest.raises(DomainError, match="نمای 2"):
        second_language.check(ep, "en")


def test_a_persian_voice_is_not_used_for_english(ep):
    """صدای Piper فارسی برای انگلیسی به صدای پیش‌فرضِ انگلیسی می‌رود؛ انتخابِ صدای مخصوصِ انگلیسی می‌ماند."""
    from instai.production.models import VoiceCast

    page, shot = ep.series.page, second_language.services.all_shots(ep)[0]
    ch = page.characters.create(name="آرش", voice={"engine": "piper", "voice_id": "fa_IR-gyro-medium"})
    shot.speaker = "آرش"
    assert pipeline.voice_for(shot, ep)["voice"] == "fa_IR-gyro-medium"
    assert second_language.voice_for(shot, ep, "en")["voice"] == ""
    VoiceCast.objects.create(character=ch, language="en", engine="piper", voice_id="en_US-ryan")
    assert second_language.voice_for(shot, ep, "en")["voice"] == "en_US-ryan"


def test_a_failed_language_film_does_not_fail_the_episode(ep, worker):
    """نامِ کار با prod. شروع نمی‌شود، پس شکستش وضعیتِ قسمت را عوض نمی‌کند."""
    from instai.jobs import worker as jobs_worker
    from instai.jobs.models import Job

    state = ep.state
    jobs_worker._on_final_failure(Job.objects.create(kind="language.film", episode=ep, payload={"episode_id": ep.pk, "language": "en"}))
    ep.refresh_from_db()
    assert ep.state == state
