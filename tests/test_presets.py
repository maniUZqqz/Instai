"""حالتِ تولید، قفلِ پیش‌تولید و «اول پیش‌نمایش» واقعاً کاری می‌کنند."""
import pytest

from instai.pages import presets
from instai.production.models import PageProductionConfig
from instai.story import services as story

pytestmark = pytest.mark.django_db


def _page(**prod):
    return story.create_page({"name": "p", "format": "anime_whatif", "languages": ["fa"], "profiles": {"production": prod}})


def test_a_new_page_gets_the_settings_of_its_mode():
    quick = _page(preset="preview").profile("production")
    assert not set(quick["allowed_techniques"]) & set(presets.HEAVY) and quick["studio_mode"] is False
    assert "wan_flf" in _page(preset="quality").profile("production")["allowed_techniques"]
    night = _page(preset="overnight")
    assert PageProductionConfig.objects.get(page=night).render_windows == [presets.NIGHT]


def test_changing_the_mode_writes_the_settings_and_keeps_what_was_changed_by_hand(api):
    page = _page(preset="balanced")
    old = page.profile("production")
    assert api.put(f"/api/pages/{page.pk}/profiles/production", {**old, "preset": "overnight"}, format="json").status_code == 200
    page.refresh_from_db()
    assert "wan_flf" in page.profile("production")["allowed_techniques"]
    assert PageProductionConfig.objects.get(page=page).render_windows == [presets.NIGHT]
    now = page.profile("production")
    api.put(f"/api/pages/{page.pk}/profiles/production", {**now, "preset": "preview", "allowed_techniques": ["puppet_2d"]}, format="json")
    page.refresh_from_db()
    assert page.profile("production")["allowed_techniques"] == ["puppet_2d"]
    assert PageProductionConfig.objects.get(page=page).render_windows == []


def test_the_episode_says_when_the_lock_blocks_and_when_final_comes_first(api):
    from instai.story.models import Episode

    page = _page(studio_mode=True, preview_default=False)
    series = story.create_series(page, {"title": "s", "premise": "x", "target_episodes": 1})
    ep = series.episodes.first() or Episode.objects.create(series=series, number=1)
    Episode.objects.filter(pk=ep.pk).update(state="storyboarding")
    got = api.get(f"/api/episodes/{ep.pk}").json()
    assert got["gate_pending"] is True and got["final_first"] is True
