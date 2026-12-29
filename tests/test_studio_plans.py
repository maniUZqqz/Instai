"""آزمونِ «برنامه‌های تأییدشدهٔ استودیو روی فیلم» (production/studio_plans.py): تدوین، گویندگی، رنگ و طراحیِ صدا.

The approved studio plans (edit, narration, grade, sound design) reach the film, and nothing changes while no plan is approved."""
from __future__ import annotations

import subprocess

import pytest

from instai.production import mixing, pipeline, studio_plans
from instai.production.models import MixTrack
from instai.render import assemble as asm
from tests.conftest import run_jobs

pytestmark = pytest.mark.django_db


@pytest.fixture
def ep():
    """قسمتی با دو صحنه و سه نمای ۵ ثانیه‌ای."""
    from instai.pages.models import ContentPage
    from instai.story.models import Episode, Scene, Series, Shot

    page = ContentPage.objects.create(name="آزمون", languages=["fa"])
    e = Episode.objects.create(series=Series.objects.create(page=page, title="سری"), number=1, title="یک", state="asset_generation")
    a, b = Scene.objects.create(episode=e, index=1, title="الف"), Scene.objects.create(episode=e, index=2, title="ب")
    for scene, i, text in ((a, 1, "چغر آب می‌پاشد."), (a, 2, "باد می‌آید."), (b, 1, "شب شد.")):
        Shot.objects.create(scene=scene, index=i, narration=text, duration_sec=5.0, transition="cut", technique="still_kenburns", image_prompt="x")
    return e


def approve(ep, key, data, author="human", base=None):
    """یک نسخهٔ تأییدشده برای مرحله می‌سازد (`base`: نسخه‌ای که برنامه پیش از آن نوشته بود) و اثرِ تأیید را اجرا می‌کند."""
    from instai.studio import ladder
    from instai.studio.models import StageDoc

    d, _ = StageDoc.objects.get_or_create(series=ep.series, episode=ep, key=key)
    for who, content in (("system" if key in ("edit", "narration") else "ai", base), (author, data)):
        if content is not None:
            d.current_version += 1
            d.versions.create(number=d.current_version, data=content, author=who)
    d.approved_version = d.current_version
    d.save()
    ladder._side_effects(ep.series, ep, key)
    studio_plans.forget(ep)
    return d


def shots(ep):
    """نماهای قسمت به ترتیبِ پخش."""
    from instai.story import services

    return services.all_shots(ep)


def cuts(*rows):
    """جدولِ تدوین از (ثانیه، گذار)."""
    return {"cuts": [{"shot": i, "seconds": s, "transition": t} for i, (s, t) in enumerate(rows, 1)]}


def test_without_an_approved_plan_nothing_changes(ep):
    """بی برنامه: مدت، گذار، متن و هش همان است که بود؛ برنامهٔ تأییدنشده هم اثری ندارد."""
    s = shots(ep)[0]
    before = pipeline.timeline_hash(ep, "final"), pipeline.narration_hash(s, ep)
    assert studio_plans.hash_part(ep) == [] and studio_plans.report(ep) == []
    d = approve(ep, "edit", cuts((2, "cut"), (3, "crossfade"), (5, "cut")))
    d.approved_version = 0
    d.save()
    studio_plans.forget(ep)
    assert (pipeline.timeline_hash(ep, "final"), pipeline.narration_hash(s, ep)) == before
    assert (studio_plans.seconds(s, ep), studio_plans.transition(s, ep), studio_plans.spoken(s, ep)) == (5.0, "cut", s.narration)


def test_the_edit_plan_sets_lengths_and_transitions(ep):
    """خانه‌ای که مالک عوض کرده روی فیلم می‌نشیند و هشِ خطِ زمانی عوض می‌شود؛ گذارِ ناشناخته گذارِ خودِ نما را نگه می‌دارد."""
    before = pipeline.timeline_hash(ep, "final")
    approve(ep, "edit", cuts((2, "محو"), (7.5, "wipe"), (5, "cut")), base=cuts((5, "cut"), (5, "cut"), (5, "cut")))
    a, b, c = shots(ep)
    assert [studio_plans.seconds(s, ep) for s in (a, b, c)] == [2.0, 7.5, 5.0]
    assert [studio_plans.transition(s, ep) for s in (a, b, c)] == ["crossfade", "cut", "cut"]
    assert pipeline.timeline_hash(ep, "final") != before
    specs = pipeline.shot_specs(ep, "preview")[0]
    assert [(s.duration, s.transition) for s in specs] == [(2.0, "crossfade"), (7.5, "cut"), (5.0, "cut")]


def test_a_derived_or_outdated_edit_plan_does_not_undo_newer_work(ep):
    """جدولی که برنامه از نماها ساخته اثری ندارد؛ نمایی که بعد از جدول عوض شده از استوری‌بورد می‌آید؛ تعدادِ ناجورِ نما گزارش می‌شود."""
    approve(ep, "edit", cuts((3, "cut"), (3, "cut"), (3, "cut")), author="system")
    assert studio_plans.load(ep)["cuts"] == {}
    approve(ep, "edit", cuts((2, "cut"), (4, "cut"), (5, "cut")), base=cuts((5, "cut"), (5, "cut"), (5, "cut")))
    a = shots(ep)[0]
    a.duration_sec = 6.0
    a.save()
    studio_plans.forget(ep)
    assert [studio_plans.seconds(s, ep) for s in shots(ep)] == [6.0, 4.0, 5.0]
    assert any("استوری‌بورد" in fa for fa, _, _ in studio_plans.report(ep))
    shots(ep)[2].delete()
    studio_plans.forget(ep)
    assert studio_plans.load(ep)["cuts"] == {} and studio_plans.report(ep)[0][2] == "warning"


def test_speech_is_never_cut_short_by_the_edit_plan(ep):
    """روایتِ بلندتر از برنامه برنده است و مکثِ برنامهٔ گویندگی به آخرش اضافه می‌شود."""
    from types import SimpleNamespace

    a = shots(ep)[0]
    voice = SimpleNamespace(duration_sec=4.0)
    approve(ep, "edit", cuts((1, "cut"), (5, "cut"), (5, "cut")), base=cuts((5, "cut"), (5, "cut"), (5, "cut")))
    plain = studio_plans.length(a, ep, voice)
    assert plain == round(asm.LEAD_IN + 4.0 + asm.TAIL, 3)
    approve(ep, "narration", {"lines": [{"shot": 1, "text": a.narration, "pause_after": 1.3}]})
    assert studio_plans.length(a, ep, voice) == round(plain + 1.0, 3)


def test_the_narration_plan_changes_speed_and_pronunciation_but_not_the_subtitle(ep):
    """سرعت و تلفظ در هش و گفتار می‌آید؛ زیرنویس همان است؛ جمله‌ای که متنش عوض شده کنار گذاشته و گفته می‌شود."""
    from instai.voicetone import resolve

    a, b, _c = shots(ep)
    before = pipeline.narration_hash(a, ep), pipeline.narration_hash(b, ep)
    approve(ep, "narration", {"lines": [{"shot": 1, "text": a.narration, "pace": "آهسته", "pause_after": 0.3, "pronunciation": "چغر=چَغَر"},
                                        {"shot": 2, "text": b.narration, "pace": "normal", "pause_after": 0.3, "pronunciation": ""},
                                        {"shot": 3, "text": "متنِ قدیمی", "pace": "تند"}]})
    assert studio_plans.spoken(a, ep) == "چَغَر آب می‌پاشد."
    t = resolve.for_shot(a, ep)
    assert (t["tone"]["speed"], t["sources"]["speed"]) == (0.92, "plan")
    assert pipeline.narration_hash(a, ep) != before[0] and pipeline.narration_hash(b, ep) == before[1], "only the changed line is spoken again"
    assert pipeline.shot_specs(ep, "preview")[0][0].subtitle == a.narration
    assert "نمای 3" in studio_plans.report(ep)[0][0]
    a.tone = {"speed": 1.2}
    assert resolve.for_shot(a, ep)["tone"]["speed"] == 1.2, "the shot's own setting wins"


@pytest.mark.parametrize("said,value", [("خیلی آهسته", 0.84), ("slow", 0.92), ("تند", 1.1), ("very fast", 1.18), ("۰٫۹", 0.9), ("1.25x", 1.25), ("normal", None), ("عادی", None), ("", None), ("3", None)])
def test_pace_words(said, value):
    """واژه و عددِ سرعت."""
    assert studio_plans.pace_of(said) == value


def test_the_grade_reaches_every_shot_of_its_scene_but_not_motion_graphics(ep):
    """پیش‌تنظیمِ صحنه روی نماهایش می‌نشیند؛ خنثی و موشن‌گرافیک بی فیلتر می‌مانند."""
    b = shots(ep)[1]
    b.technique = "motion_graphics"
    b.save()
    approve(ep, "grade", {"scenes": [{"scene": 1, "preset": "warm_dusk"}, {"scene": 2, "preset": "neutral"}]}, author="ai")
    assert [bool(studio_plans.grade(s, ep)) for s in shots(ep)] == [True, False, False]
    assert set(studio_plans.GRADES) == set(__import__("instai.studio.ladder_stages", fromlist=["PRESETS"]).PRESETS)


CUES = {"cues": [{"kind": "music", "shot": 1, "start_sec": 0, "end_sec": 15, "prompt": "calm piano", "description": "موسیقی", "gain_db": -20},
                 {"kind": "ambience", "shot": 2, "start_sec": 5, "end_sec": 9, "prompt": "wind", "description": "باد"},
                 {"kind": "foley", "shot": 3, "start_sec": 1, "end_sec": 2, "prompt": "steps", "description": "پا"},
                 {"kind": "sfx", "shot": 3, "start_sec": 11.5, "prompt": "door", "description": "در"},
                 {"kind": "silence", "shot": 2, "start_sec": 6, "end_sec": 8}], "loudness_target": -14}


def test_an_approved_sound_design_becomes_the_mix(ep):
    """نشانه‌ها ردیفِ میکس می‌شوند؛ ردیفِ خودکارِ قبلی کنار می‌رود، دستی می‌ماند؛ زمانِ داخلِ نما و زمانِ قسمت هر دو فهمیده می‌شود."""
    MixTrack.objects.create(episode=ep, kind="music", prompt="old", origin="auto")
    hand = MixTrack.objects.create(episode=ep, kind="sfx", prompt="mine")
    approve(ep, "sound_design", CUES, author="ai")
    rows = {t.prompt: t for t in ep.mix_tracks.all()}
    assert set(rows) == {"mine", "calm piano", "wind", "steps", "door"} and rows["mine"].pk == hand.pk
    assert (rows["calm piano"].end_sec, rows["calm piano"].gain_db, rows["calm piano"].duck, rows["wind"].start_sec, rows["wind"].end_sec) == (None, -20.0, True, 5.0, 9.0)
    third = shots(ep)[2]
    assert [(rows[k].shot_id, rows[k].start_sec, rows[k].duck) for k in ("steps", "door")] == [(third.pk, 1.0, False), (third.pk, 1.5, False)]


def test_a_new_approval_keeps_finished_audio_and_the_owners_changes(ep, api):
    """همان نوع و همان متن فایلش را نگه می‌دارد؛ ردیفی که کاربر عوض کرده دست نمی‌خورد و دوباره هم ساخته نمی‌شود؛ موسیقیِ خودِ کاربر جای موسیقیِ برنامه است."""
    approve(ep, "sound_design", CUES, author="ai")
    piano, wind = ep.mix_tracks.get(prompt="calm piano"), ep.mix_tracks.get(prompt="wind")
    MixTrack.objects.filter(pk=piano.pk).update(status="ready")
    assert api.patch(f"/api/mix-tracks/{wind.pk}", {"gain_db": -30}, format="json").json()["origin"] == "edited"
    approve(ep, "sound_design", {"cues": [{**CUES["cues"][0], "gain_db": -25}, CUES["cues"][1]]})
    assert {(t.pk, t.status, t.gain_db) for t in ep.mix_tracks.all()} == {(piano.pk, "ready", -25.0), (wind.pk, "planned", -30.0)}
    MixTrack.objects.create(episode=ep, kind="music", prompt="", origin="own")
    approve(ep, "sound_design", CUES)
    assert ep.mix_tracks.filter(kind="music").exclude(origin="own").count() == 0


def test_only_a_loudness_the_owner_wrote_counts(ep):
    """عددی که مدل نوشته، حتی وقتی مالک چیزِ دیگری را ویرایش کرده، جای تنظیمِ صفحه را نمی‌گیرد."""
    page_target = pipeline.target_lufs(ep)
    approve(ep, "sound_design", {"cues": [], "loudness_target": -23}, author="ai")
    assert pipeline.target_lufs(ep) == page_target
    approve(ep, "sound_design", {"cues": [], "loudness_target": -23}, base={"cues": [], "loudness_target": -23})
    assert pipeline.target_lufs(ep) == page_target
    approve(ep, "sound_design", {"cues": [], "loudness_target": -18}, base={"cues": [], "loudness_target": -23})
    assert pipeline.target_lufs(ep) == -18.0 and pipeline.render_options(ep, "final").target_lufs == -18.0


def test_planned_times_follow_the_finished_film(ep, monkeypatch, tmp_path):
    """روایت نمای اول را دراز کرده: ردیفِ باد و سکوت با آن جابه‌جا می‌شوند؛ افکت سکوت نمی‌گیرد."""
    approve(ep, "sound_design", CUES, author="ai")
    from instai.assets.models import Asset

    a = Asset.objects.create(kind="audio", role="music", path="x.wav", sha256="s", duration_sec=30.0, version=1, is_current=True)
    ep.mix_tracks.update(asset=a, status="ready")
    monkeypatch.setattr(mixing.asset_storage.storage, "exists", lambda p: True)
    monkeypatch.setattr(mixing.asset_storage.storage, "path_for", lambda p: tmp_path / p)
    specs = [asm.ShotSpec(key=str(s.pk), duration=d) for s, d in zip(shots(ep), (10.0, 5.0, 5.0))]
    rows = {r["label"]: r for r in mixing.resolve(ep, specs, asm.plan_timeline(specs))}
    assert (rows["باد"]["start"], rows["باد"]["end"], rows["باد"]["loop"], rows["باد"]["gaps"]) == (10.0, 14.0, True, [(11.0, 13.0)])
    assert rows["موسیقی"]["end"] == 20.0 and "gaps" not in rows["پا"] and rows["پا"]["start"] == 16.0


def test_the_designed_sounds_are_made_with_the_final_cut_and_never_hold_it(ep, worker, monkeypatch):
    """نسخهٔ نهایی ردیف‌های برنامه را یک بار در صف می‌گذارد؛ ردیفِ خراب فیلم را نگه نمی‌دارد؛ پیش‌نمایش چیزی نمی‌سازد."""
    approve(ep, "sound_design", CUES, author="ai")
    assert pipeline._planned_sound(ep, "preview") == []
    job, = pipeline._planned_sound(ep, "final")
    assert pipeline._planned_sound(ep, "final")[0].pk == job.pk and len(job.payload["track_ids"]) == 4
    went_on = []
    monkeypatch.setattr(pipeline, "advance", lambda e, mode: went_on.append((e.pk, mode)) or [])

    def make(ctx, t):
        """باد خراب می‌شود، بقیه ساخته."""
        if t.prompt == "wind":
            MixTrack.objects.filter(pk=t.pk).update(status="failed")
            raise RuntimeError("no engine")
        MixTrack.objects.filter(pk=t.pk).update(status="ready")
        return {}

    monkeypatch.setattr(mixing, "generate", make)
    run_jobs(worker)
    job.refresh_from_db()
    assert job.status == "succeeded" and went_on == [(ep.pk, "final")]
    assert sorted(ep.mix_tracks.values_list("status", flat=True)) == ["failed", "ready", "ready", "ready"]
    assert pipeline._planned_sound(ep, "final") == []


def test_the_music_switch_of_the_page_reaches_the_final_film(ep, api):
    """«موسیقیِ زمینه» در تنظیمِ صفحه روشن ⇐ نسخهٔ نهایی آن را می‌سازد؛ خاموش ⇐ هیچ؛ قسمتی که ردیفِ خودش را دارد دست نمی‌خورد."""
    from instai.pages import profiles

    assert profiles.default_data("audio")["music_enabled"] is True                              # صفحهٔ تازه
    url = f"/api/pages/{ep.series.page_id}/profiles/audio"
    api.put(url, {"music_enabled": False, "sfx_enabled": False}, format="json")
    ep.refresh_from_db()
    assert pipeline._planned_sound(type(ep).objects.get(pk=ep.pk), "final") == [] and not ep.mix_tracks.exists()
    api.put(url, {"music_enabled": True, "music_mood": "happy"}, format="json")
    fresh = type(ep).objects.get(pk=ep.pk)
    assert pipeline._planned_sound(fresh, "preview") == [] and not fresh.mix_tracks.exists()      # پیش‌نمایش سریع می‌ماند
    job, = pipeline._planned_sound(fresh, "final")
    track, = fresh.mix_tracks.all()
    assert (track.kind, track.origin, track.duck) == ("music", "auto", True) and "upbeat" in track.prompt and job.payload["track_ids"] == [track.pk]
    MixTrack.objects.filter(pk=track.pk).update(status="ready")
    assert pipeline._planned_sound(fresh, "final") == [] and fresh.mix_tracks.count() == 1       # دوباره ساخته نمی‌شود


def test_the_studio_screen_says_what_each_plan_does(ep, api):
    """چهار مرحله به هر دو زبان می‌گویند بعد از تأیید چه اثری دارند."""
    from instai.studio.ladder_stages import BY_KEY

    assert all(BY_KEY[k].get("effect_fa") and BY_KEY[k].get("effect_en") for k in studio_plans.KEYS)


def test_the_lean_assembly_of_the_small_server_gives_the_same_film(tmp_path, ffmpeg_available, settings):
    """سرورِ کوچک کلیپ‌ها را چهارتا‌چهارتا می‌چسباند (مونتاژِ یک‌باره را سیستم به‌خاطرِ حافظه می‌بست): همان مدت، همان نما در هر لحظه، همان محو و همان رنگِ «بی‌رنگ»."""
    exe = ffmpeg_available["ffmpeg"]
    colours = ["C03020", "20C030", "2030C0", "C0C020", "C020C0", "20C0C0", "F0F0F0", "804010", "104080"]
    opts = asm.RenderOptions(width=90, height=160, fps=10, crf=16, preset="ultrafast", subtitles=False)
    specs, clips = [], []
    for n, c in enumerate(colours):
        pic = tmp_path / f"{n}.png"
        subprocess.run([exe, "-nostdin", "-y", "-v", "error", "-f", "lavfi", "-i", f"color=c=0x{c}:s=90x160", "-frames:v", "1", str(pic)], check=True)
        specs.append(asm.ShotSpec(key=str(n), duration=1.0 + 0.1 * (n % 3), image=str(pic), transition="crossfade" if n % 2 else "cut", grade=studio_plans.GRADES["desaturated"] if n == 2 else ""))
        clips.append(asm.render_shot_clip(specs[-1], opts, tmp_path / f"{n}.mp4"))

    def film(light):
        """رنگِ میانگینِ هر فریمِ فیلم."""
        settings.LIGHT_MODE = light
        out = tmp_path / f"film{light}.mp4"
        res = asm.assemble(specs, clips, opts, out, tmp_path / f"w{light}")
        raw = subprocess.run([exe, "-nostdin", "-v", "error", "-i", str(out), "-vf", "scale=1:1,format=rgb24", "-f", "rawvideo", "-"], capture_output=True, check=True).stdout
        return res["duration"], [tuple(raw[i:i + 3]) for i in range(0, len(raw), 3)]

    (seconds, whole), (seconds2, joined) = film(False), film(True)
    assert seconds == seconds2 and abs(len(whole) - len(joined)) <= 1
    assert len(list((tmp_path / "wTrue").glob("join0-*.mp4"))) == 2 and not list((tmp_path / "wFalse").glob("join*"))
    near = [max(abs(x - y) for x, y in zip(a, b)) <= 12 or any(max(abs(x - y) for x, y in zip(a, whole[j])) <= 12 for j in (max(0, i - 1), min(len(whole) - 1, i + 1)))
            for i, (a, b) in enumerate(zip(joined, whole))]                                       # یک فریم جابه‌جاییِ گردکردن پذیرفته است
    assert sum(near) >= len(near) - 2


def test_grade_pause_and_silence_in_the_real_render(tmp_path, ffmpeg_available):
    """با ffmpeg واقعی: صحنهٔ «بی‌رنگ» خاکستری‌تر می‌شود، نمای دیگر نه؛ موسیقی در سکوتِ عمدی واقعاً ساکت است و برمی‌گردد."""
    exe = ffmpeg_available["ffmpeg"]

    def ff(*args):
        """یک اجرای ffmpeg؛ خروجیِ خطا برمی‌گردد."""
        r = subprocess.run([exe, "-nostdin", "-y", "-hide_banner", *map(str, args)], capture_output=True)
        assert r.returncode == 0, r.stderr[-800:]
        return r

    red, music = tmp_path / "red.png", tmp_path / "m.wav"
    ff("-f", "lavfi", "-i", "color=c=0xC03020:s=180x320", "-frames:v", "1", red)
    ff("-f", "lavfi", "-i", "sine=frequency=440:duration=6", music)
    opts = asm.RenderOptions(width=180, height=320, fps=10, crf=20, preset="ultrafast", subtitles=False)
    opts.tracks = [{"file": str(music), "kind": "music", "start": 0.0, "end": 6.0, "gain_db": 0.0, "duck": False, "loop": True, "gaps": [(2.0, 4.0)]}]
    specs = [asm.ShotSpec(key="a", duration=3.0, image=str(red), grade=studio_plans.GRADES["desaturated"], transition="crossfade"), asm.ShotSpec(key="b", duration=3.4, image=str(red))]
    clips = [asm.render_shot_clip(s, opts, tmp_path / f"{s.key}.mp4") for s in specs]
    out = tmp_path / "out.mp4"
    asm.assemble(specs, clips, opts, out, tmp_path / "w")

    def saturation(at):
        """بیشترین اختلافِ رنگ‌ها در میانهٔ یک فریم."""
        raw = ff("-ss", at, "-i", out, "-frames:v", "1", "-vf", "scale=1:1,format=rgb24", "-f", "rawvideo", "-").stdout
        return max(raw[:3]) - min(raw[:3])

    def level(a, b):
        """بلندیِ میانگینِ یک بازه (dB)."""
        import re

        said = ff("-ss", a, "-t", b - a, "-i", out, "-vn", "-af", "volumedetect", "-f", "null", "-").stderr.decode()
        return float(re.search(r"mean_volume: (-?[\d.]+|-inf)", said).group(1))

    assert saturation(1.0) < saturation(5.0) * 0.75
    assert level(2.5, 3.5) < level(0.5, 1.5) - 30 and abs(level(4.6, 5.6) - level(0.5, 1.5)) < 6


@pytest.mark.parametrize("preset", ["warm_dusk", "cold_night", "high_contrast", "faded", "vivid", "tension"])
def test_every_grade_is_a_chain_ffmpeg_accepts(preset, tmp_path, ffmpeg_available):
    """هر پیش‌تنظیم با ffmpeg همین سیستم کار می‌کند."""
    r = subprocess.run([ffmpeg_available["ffmpeg"], "-nostdin", "-v", "error", "-f", "lavfi", "-i", "testsrc=s=64x64:d=0.2", "-vf", studio_plans.GRADES[preset] + ",format=yuv420p", "-f", "null", "-"], capture_output=True)
    assert r.returncode == 0 and not r.stderr, r.stderr[-300:]
