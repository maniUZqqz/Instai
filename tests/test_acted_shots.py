"""آزمون‌های «شخصیتِ بی عروسک در نسخهٔ نهایی واقعاً حرکت می‌کند» (نمای عروسکی ⇐ کلیپِ ویدیویی از عکسِ خودِ شخصیت).

A puppet shot whose character has no rig becomes a video clip in the final version, not a still picture with a camera move."""
from __future__ import annotations

from types import SimpleNamespace as NS

import pytest

from instai.gpu import engines
from instai.production import action_shots, fallbacks, hero, pipeline
from instai.providers.base import ProviderError
from instai.story import costs, services
from tests.test_core_audit import set_techniques, storyboard_episode

pytestmark = pytest.mark.django_db


def _episode(api, worker):
    """یک قسمت با دو نمای عروسکی و یک نمای ثابت."""
    from instai.story.models import Episode

    _, _, ep_id = storyboard_episode(api, worker)
    set_techniques(ep_id, ["puppet_2d", "puppet_2d", "still_kenburns"])
    ep = Episode.objects.get(pk=ep_id)
    return ep, services.all_shots(ep)


def test_a_character_without_a_puppet_gets_a_video_clip_and_one_with_a_puppet_does_not(api, worker):
    """بی عروسک ⇐ کلیپ می‌خواهد؛ عروسک که ساخته شد ⇐ همان عروسک، و نمای ثابت هیچ‌وقت."""
    ep, shots = _episode(api, worker)
    assert hero.acted(shots[0], ep) and not hero.acted(shots[2], ep)
    want = {s.pk for s in pipeline.wan_shots(ep)}
    assert shots[0].pk in want and shots[1].pk in want and shots[2].pk not in want
    fallbacks.ensure_stick_rigs(ep)
    ep.refresh_from_db()
    shots = services.all_shots(ep)
    assert not hero.acted(shots[0], ep) and shots[0].pk not in {s.pk for s in pipeline.wan_shots(ep)}


def test_the_owner_is_told_the_truth_about_such_a_shot(api, worker, monkeypatch):
    """پیش‌نمایش عکس است و همین را می‌گوید؛ نسخهٔ نهایی با کلیپ هشدار ندارد؛ بی مدلِ ویدیو همان هشدارِ عروسک می‌ماند."""
    ep, shots = _episode(api, worker)
    monkeypatch.setattr(hero, "video_ready", lambda page: False)
    assert fallbacks.shot_fallback(shots[0], ep)["code"] == "no_rig"
    monkeypatch.setattr(hero, "video_ready", lambda page: True)
    told = fallbacks.shot_fallback(shots[0], ep)
    assert told["code"] == "video_later" and "نسخهٔ نهایی" in told["fa"] and "حرکت می‌کند" in told["fa"]
    assert fallbacks.needs_rig(ep) == []                                             # پیش از تولید دیگر پیشنهادِ آدمکِ چوبی نمی‌آید
    assert fallbacks.shot_fallback(shots[0], ep, "final") is None
    assert fallbacks.shot_fallback(shots[0], ep, "final", have_clip=True) is None
    assert fallbacks.shot_fallback(shots[0], ep, "final", have_clip=False)["code"] == "no_rig"    # کلیپ ساخته نشد: پنهان نمی‌ماند
    row = fallbacks.qc_check([told])
    assert "ویدیو می‌شود" in row["message"] and "real video" in row["message_en"]


def test_the_time_estimate_counts_the_video_model(api, worker):
    """برآوردِ زمان، ساختِ ویدیو را هم حساب می‌کند."""
    ep, shots = _episode(api, worker)
    assert costs.made_as(shots[0]) == "wan_i2v" and costs.made_as(shots[2]) == "still_kenburns"
    assert costs.episode_estimate(shots)["video_shots"] >= 2
    assert costs.shot_estimate(costs.made_as(shots[0]), 4)["gpu_seconds"] > 100


@pytest.mark.parametrize("picture, held", [("Candid photo of an Iranian man. He sits upright on a wooden stool, hands on his thighs, and tilts his head toward one shoulder, in a bright room with large windows", True),
                                           ("A cup of tea on a wooden table", False)])
def test_a_stretch_that_was_let_go_is_made_again_with_its_last_frame_fixed(api, worker, monkeypatch, tmp_path, picture, held):
    """حرکتِ «نگه دارید» که رها شد: ساختِ دوم قابِ آخر را همان قابِ اول می‌گیرد؛ ساختِ اول و نمای دیگر مثلِ همیشه."""
    from types import SimpleNamespace as NS

    from instai.gpu import compute
    from instai.production import autofix

    ep, shots = _episode(api, worker)
    s = shots[2]
    s.image_prompt = picture
    pic = tmp_path / "kf.png"
    pic.write_bytes(b"x")
    ends = []

    def chain(ctx, *, start_path, end_path, work, **kw):
        """زنجیرهٔ ساختگی: فقط قابِ آخر را یادداشت می‌کند."""
        ends.append(end_path)
        out = work / f"v{len(ends)}.mp4"
        out.write_bytes(b"v")
        return {"video": out, "devices": ["x"], "seconds": 1.0, "segments": 1, "workflow": "w", "notes": [], "flf": bool(end_path)}

    def run(ctx, matched, qc, shot, work):
        """تعمیرِ ساختگی: یک بار از نو."""
        assert shot.hold is held
        folder = work / "again"
        folder.mkdir(parents=True)
        return shot.remake(5, folder), qc

    monkeypatch.setattr(hero, "generate_chain", chain)
    monkeypatch.setattr(hero.colormatch, "match_clip", lambda v, k, out, ctx=None: out.write_bytes(b"m") or {})
    monkeypatch.setattr(hero.consistency, "check_clip", lambda *a: {})
    monkeypatch.setattr(autofix, "run", run)
    monkeypatch.setattr(compute, "workflow_available", lambda wid: True)
    monkeypatch.setattr(hero.asset_storage.storage, "path_for", lambda p: pic)
    hero.make_clip(None, s, ep, NS(path="kf.png"), None, prompt="p", seed=1, flf=False)
    assert ends == [None, pic if held else None]


def test_every_video_shot_gets_its_own_movement(monkeypatch):
    """`motion` ِ خالی پر می‌شود؛ نوشتهٔ کاربر، نمای ثابت و حرکتِ ورزشیِ فهرست دست نمی‌خورد؛ جملهٔ دوربین و پاسخِ فارسی یا کوتاه پذیرفته نمی‌شود."""
    from types import SimpleNamespace as NS

    from instai.agents import motions
    from instai.agents.runner import AgentError

    def shot(prompt, technique="puppet_2d", motion=""):
        """نمای خامِ استوری‌بورد."""
        return {"image_prompt": prompt, "technique": technique, "motion": motion}

    stretch = "Candid photo of an Iranian man. He sits upright on a wooden stool, hands on his thighs, and tilts his head toward one shoulder, in a bright room with large windows"
    board = {"scenes": [{"shots": [shot("Main character: a man in a green shirt. The man waters a pot."), shot("Close-up of soil.", "still_kenburns"), shot("A cat sleeps.", "wan_i2v", "the cat breathes")]},
                        {"shots": [shot(stretch), shot("The man looks at a flower."), shot("The man smiles."), shot("The man waits.")]}]}
    asked = []

    def answer(task, schema, *, user, meta, **kw):
        """پاسخِ ساختگیِ مدل."""
        asked.append(user)
        assert task == "motions" and meta["motion_shots"] == 4
        return NS(data={"motions": [{"shot": 1, "motion": "The man tips the can a little further and the water keeps running. The camera pushes in."}, {"shot": 2, "motion": "مرد به گل نگاه می‌کند و آرام نفس می‌کشد و پلک می‌زند"},
                                    {"shot": 3, "motion": "he smiles"}, {"shot": 9, "motion": "nothing here moves at all in this shot"}]})

    monkeypatch.setattr(motions, "call_json", answer)
    assert motions.fill(board, {}) == 1
    first, still, cat = board["scenes"][0]["shots"]
    assert first["motion"] == "The man tips the can a little further and the water keeps running" and still["motion"] == "" and cat["motion"] == "the cat breathes"
    assert all(s["motion"] == "" for s in board["scenes"][1]["shots"])
    assert "green shirt" not in asked[0] and "waters a pot" in asked[0]
    said = hero.motion_of(NS(motion=first["motion"], camera={"move": "pan_left"}, image_prompt="x", description=""))
    assert said.endswith("the camera pans slowly to the left") and said.startswith("The man tips")
    assert hero.motion_of(NS(motion="he nods, camera still", camera={}, image_prompt="x", description="")) == "he nods, camera still"
    monkeypatch.setattr(motions, "call_json", lambda *a, **k: (_ for _ in ()).throw(AgentError("weak")))
    for said, picture, want in (
        ("The man's hand slowly releases the handkerchief from his nose, a blink", "The man holds a handkerchief to his nose", ""),
        ("The woman's hand completes a slow, graceful wave, her smile softening", "The woman waves gently", ""),
        ("The man's fingers slowly cease rubbing his chin", "The man rubs his chin", ""),
        ("The woman waves slowly from side to side, her smile softening as the motion ends", "The woman waves", "The woman waves slowly from side to side"),
        ("The man slowly lowers the bar to his chest, he blinks", "The man lowers a bar to his chest", "The man slowly lowers the bar to his chest, he blinks"),
        ("The man's chest rises and falls with each quiet breath", "The man lies asleep", "The man's chest rises and falls with each quiet breath")):
        assert motions.goes_on(said, picture) == want, said
    assert motions.fill({"scenes": [{"shots": [shot("The man waits.")]}]}, {}) == 0


def test_one_sleeping_person_is_filmed_by_the_depth_camera_not_by_the_video_model(api, worker, monkeypatch, tmp_path):
    """مدلِ ویدیو صورتِ خواب را به حرف و خمیازه می‌انداخت: نمایی که فقط یک آدمِ خواب دارد با دوربینِ عمقی و نفسِ آرام ساخته می‌شود؛ بیدارها مثلِ قبل."""
    from types import SimpleNamespace as NS

    from instai.gpu import compute
    from instai.production import depth_shots, framing

    ep, shots = _episode(api, worker)
    set_techniques(ep.pk, ["wan_i2v", "wan_i2v"] + ["still_kenburns"] * (len(shots) - 2))
    shots = services.all_shots(ep)
    for s, text in zip(shots, ("The man lies asleep on his back in bed with his mouth wide open.", "The man sits up in bed and rubs his chin.")):
        s.image_prompt = text
        s.save(update_fields=["image_prompt"])
    shots = services.all_shots(ep)
    assert hero.rests(shots[0], ep) and not hero.rests(shots[1], ep) and not hero.rests(shots[2], ep)
    shots[2].image_prompt = shots[0].image_prompt                              # عکسِ ثابتِ آدمِ خواب هم نفس می‌کشد
    assert hero.rests(shots[2], ep)
    shots = services.all_shots(ep)
    kf = NS(sha256="k", path="kf.png")
    monkeypatch.setattr(pipeline, "current", lambda s, role: kf if role == "keyframe" else None)
    first = pipeline.clip_hash(shots[0], kf, ep)
    shots[0].motion = "the man chews"                                        # حرکتِ نوشته‌شده به این نما ربطی ندارد
    assert pipeline.clip_hash(shots[0], kf, ep) == first
    made, clip = [], tmp_path / "made"
    clip.mkdir()
    (clip / "clip.mp4").write_bytes(b"mp4")
    result = {"path": clip / "clip.mp4", "device": "PC", "seconds": 1.0, "segments": 1, "colour": {}, "qc": {}, "flf": False, "notes": []}
    monkeypatch.setattr(compute, "workflow_available", lambda wid: True)
    monkeypatch.setattr(depth_shots, "available", lambda t: True)
    monkeypatch.setattr(compute, "fan_out", lambda ctx, group, one, kind, payload: made.append((kind, [s.index for s in group])) or [one(s) for s in group])
    monkeypatch.setattr(depth_shots, "depth_clip", lambda ctx, s, k, sec, breath=0.0: made.append(("depth", breath)) or {**result, "workflow": "depth_camera"})
    monkeypatch.setattr(hero, "make_clip", lambda *a, **k: made.append(("wan", 0)) or {**result, "workflow": "wan"})
    monkeypatch.setattr(pipeline.asset_storage, "register", lambda *a, **k: None)
    monkeypatch.setattr(pipeline, "_cleanup", lambda *a: None)
    monkeypatch.setattr(pipeline, "_shot_live", lambda *a: None)
    ctx = NS(job=NS(pk=1), progress=lambda *a: None, log_t=lambda *a, **k: None, log=lambda *a, **k: None)
    assert pipeline.step_clips(ctx, ep, "final")["generated"] == 2
    assert [m for m in made if m[0] in ("depth", "wan")] == [("depth", framing.BREATH), ("wan", 0)]
    assert [k for k, _ in made if "." in k] == ["image.move", "comfy.graph"]


def test_clips_wait_for_a_computer_that_is_only_away(api, worker, monkeypatch):
    """آزمون: رایانه‌ای که کلیپ می‌سازد چند دقیقه بی‌ارتباط است ⇐ کار صبر می‌کند، نه این که نماها بی‌صدا عکسِ ثابت شوند؛ هیچ رایانه‌ای بلد نباشد فیلم با عکس ساخته می‌شود."""
    from datetime import timedelta

    from django.utils import timezone

    from instai.jobs.models import WorkerNode

    ep, shots = _episode(api, worker)
    set_techniques(ep.pk, ["wan_i2v", "action", "parallax_25d"] + ["still_kenburns"] * (len(shots) - 3))
    said = []
    ctx = NS(job=NS(pk=1), progress=lambda *a: None, log_t=lambda code, *a, **k: said.append(code), log=lambda *a, **k: None)
    monkeypatch.setattr(pipeline, "missing_clips", lambda e: [s for s in services.all_shots(e) if s.technique in ("wan_i2v", "action", "parallax_25d")])
    wid = hero.i2v_workflow(pipeline.page_of(ep))[0]
    pc = WorkerNode.objects.create(name="far", token_hash="far", capabilities=[f"comfy:{wid}", f"comfy:{action_shots.WORKFLOW}", engines.ACTION, engines.DEPTH],
                                   last_seen=timezone.now() - timedelta(minutes=10))
    with pytest.raises(ProviderError) as away:
        pipeline.step_clips(ctx, ep, "final")
    assert away.value.retryable and away.value.code == "worker_offline" and not said
    pc.delete()
    assert pipeline.step_clips(ctx, ep, "final")["skipped"] == 3 and "clips_skipped" in said
