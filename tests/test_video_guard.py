"""نگهبانِ همهٔ فریم‌ها و تعمیرِ خودکار (همتای NM `services/tests_video_guard.py`): همتایی، هر کار با ساختگی‌ها، لغو، نبودِ توان و خطا. بی کارتِ گرافیک و شبکه.

Whole-frame video guard and automatic repair: parity with NMarketing, every action with fakes, cancellation, missing capability, errors."""
from __future__ import annotations

import hashlib
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest
from PIL import Image

from instai.gpu import compute, executors, guard
from instai.jobs.context import JobCancelled
from instai.production import autofix, hero
from instai.production import guard_core as core
from tests import fakes

pytestmark = pytest.mark.django_db(transaction=True)
ROOT = Path(__file__).resolve().parents[1]

#: اثرِ انگشتِ فایل‌های مشترک با NM (پایانِ خط یکسان‌شده). تغییر ⇒ اول در NM عوض کنید، کپی کنید، بعد این عدد را
SHARED = {
    "instai/voicetone/hear.py": ("processing/hear.py", "9a2d41f0291c721765addfbd363d15487494f316f9ad26987c28781df2569f0b"),
    "instai/core/pieces.py": ("backend/apps/common/pieces.py", "eb81be5489b49d32bb72be56807f4fc10e4d1f6a30aa1b80cee3c218fe1cead2"),
    "instai/core/resume_range.py": ("backend/apps/common/resume_range.py", "1ad7f2afc5e6abb264df10a8320ed551abda6a88140341b9d29cc06ef11b8e0b"),
    "instai/providers/glance.py": ("backend/services/ai/glance.py", "735e5456511ce1a597c87c32627eb4cd217b9fa115281d6a761923b32a7448a4"),
    "instai/remote/packing.py": ("processing/packing.py", "85bd169b865b71d36601b19c84edb9a649bd4b61253ada75ca78ba47351d1865"),
    "instai/production/guard_core.py": ("backend/services/video/guard_core.py", "b814fd1f214c071ddc93a1abb13f2b5eaaf0810b665e39e77ef092b4df998403"),
    "instai/production/pose_match.py": ("backend/services/video/pose_match.py", "7628cb14f036c46b6d65863eb2ca19c7257a42638a5e1d1e85d7ae59031d211d"),
    "instai/production/framing.py": ("backend/services/video/framing.py", "3e7b7bdfe94ca9e54b3a50aa3feb0235f628238a8478ae735580c604c81e8243"),
    "instai/agents/spoken.py": ("backend/services/ai/prompts/spoken.py", "3c3a6b39f63fc5d7c537e64e2b6637cd0410b12977a5bab3a1cccd118d8c756d"),
    "instai/core/memory.py": ("backend/apps/common/memory.py", "075e1296bd0ef8758173561b78c196151dcf1440301df19b9c023ad11d257148"),
    "instai/voice_servers/voice_pitch.py": ("processing/audio/voice_pitch.py", "efcb174f0a91d100484abd53b7e40ee49e994523b2cbffddc0df924ea01aa9df"),
    "instai/motion_plan/said_numbers.py": ("backend/apps/motion/said_numbers.py", "c169b9219e76e063ad9054c079f47d031d31947a1f7120833ad9f02450316894"),
    "instai/voicetone/revoice_core.py": ("backend/services/audio/revoice_core.py", "e5ce3e2fbeab9b1124796508dd009549415c6e287bf4282e98f39b0034111638"),
    "instai/voicetone/heard_words.py": ("backend/services/editing/heard_words.py", "3cebb1667099fb5e503ab6c56e8f76e5aba5bf8017aad687514727eba4d58060"),
    "instai/voicetone/respell.py": ("backend/services/editing/respell.py", "a997d2a70d75efe2bd42e1431a0bb44be6a49c4e8a5e90438f56e8c81a833358"),
    "instai/gpu/sound_fill.py": ("processing/sound_fill.py", "b85ef918703a87836a80d7397ccc42099c93cad82d85201cf68f33bfe8dc79f5"),
    "instai/voice_servers/asr_pieces.py": ("processing/asr_pieces.py", "76e65a14566fe10e85729c9f81530b8d6ed3de8717bfc174a21ea61f248bb4a8"),
    "instai/gpu/vguard_engine.py": ("processing/vguard_engine.py", "14f19c05876e5801099dfa17f3893d510217ee9b2017b0d3c973f2209cf9481c"),
    "instai/gpu/brandmark.py": ("processing/brandmark.py", "3dbd310f14f58bbf2d7108a7e7957fee57d0730d8f5e6d5dbdfd588586aae568"),
}


@pytest.mark.parametrize("ours", sorted(SHARED))
def test_shared_files_are_the_ones_of_nmarketing(ours):
    """رونوشتِ بی‌تغییر: با اثرِ انگشتِ ثبت‌شده و (اگر مخزنِ NM با `NM_REPO` داده شده) بایت‌به‌بایت با خودِ آن."""
    theirs, pinned = SHARED[ours]
    data = (ROOT / ours).read_bytes().replace(b"\r\n", b"\n")
    assert hashlib.sha256(data).hexdigest() == pinned, f"{ours} is shared with NMarketing: edit it there ({theirs}), copy it here, update the hash"
    if os.environ.get("NM_REPO"):
        assert data == (Path(os.environ["NM_REPO"]) / theirs).read_bytes().replace(b"\r\n", b"\n")


# ------------------------------------------------------------------ fakes

class Ctx:
    """بافتِ ساختگیِ کار."""

    def __init__(self):
        self.said, self.cancel = [], False
        self.job = SimpleNamespace(pk=0, priority=0)

    def check(self):
        if self.cancel:
            raise JobCancelled()

    def log_bi(self, fa, en, level="info"):
        self.said.append((fa, en, level))

    def progress(self, *a):
        pass

    def waiting(self, reason):
        pass

    def run_cmd(self, cmd, *, cwd=None, on_line=None, timeout=None, env=None):
        done = subprocess.run(cmd, cwd=cwd, capture_output=True, text=True, timeout=timeout)
        return done.returncode, done.stderr[-2000:]


def report(*spans, frames=80, kind=core.MOTION):
    """گزارشِ ساختگیِ نگهبان با بازه‌های (f0, f1)."""
    windows = [{"f0": a, "f1": b, "kind": kind, "severity": 0.9, "why_fa": "تصویر ناگهان دگرگون می‌شود", "t0": a / 16, "t1": (b + 1) / 16,
                "acting": kind in core.ACTING_KINDS} for a, b in spans]
    return {"frames": frames, "fps": 16.0, "windows": windows, "bad_share": sum(b - a + 1 for a, b in spans) / frames}


def video(path: Path, frames=80) -> Path:
    path.write_bytes(fakes.make_test_video(96, 160, frames, 16))
    return path


@pytest.fixture
def kit(tmp_path, ffmpeg_available, monkeypatch):
    """یک نمای ۵ ثانیه‌ایِ کوچک، نگهبانِ «حاضر» و گزارش‌هایی که آزمون به صف می‌گذارد."""
    clip = video(tmp_path / "clip.mp4")
    Image.new("RGB", (96, 160), (90, 120, 200)).save(tmp_path / "kf.png")
    reports, seen, made = [], [], []
    monkeypatch.setattr(autofix, "available", lambda: True)
    monkeypatch.setattr(autofix, "inspect", lambda ctx, path, **kw: (seen.append(Path(path).name), reports.pop(0))[1])
    monkeypatch.setattr(autofix.consistency, "check_clip", lambda *a, **kw: {"ok": True, "drift": 0.99, "notes": []})

    def remake(seed, folder):
        made.append(seed)
        return video(folder / "again.mp4")

    shot = autofix.Shot(page=None, keyframe=tmp_path / "kf.png", prompt="p", negative="", negative_extra="", seed=5, need_seconds=2.0, remake=remake)
    return SimpleNamespace(ctx=Ctx(), clip=clip, shot=shot, reports=reports, seen=seen, made=made, work=tmp_path / "work",
                           qc={"ok": True, "drift": 0.99, "notes": []})


def run(kit):
    return autofix.run(kit.ctx, kit.clip, kit.qc, kit.shot, kit.work)


def frames_of(path):
    from instai.render import ffmpeg

    info = ffmpeg.probe(path)
    return int(round(info["duration"] * info["fps"]))


# ------------------------------------------------------------------ each action

def test_clean_clip_is_left_alone_and_only_recorded(kit):
    kit.reports[:] = [report()]
    out, qc = run(kit)
    assert out == kit.clip and qc["autofix"]["steps"] == [] and qc["autofix"]["line_fa"] == "" and not kit.ctx.said


def test_bad_tail_is_trimmed_when_the_shot_stays_long_enough(kit):
    kit.reports[:] = [report((60, 79)), report(frames=58)]
    out, qc = run(kit)
    assert out != kit.clip and frames_of(out) == 58 and qc["autofix"]["steps"][0]["action"] == core.TRIM and qc["autofix"]["changed"]
    assert "بریده شد" in qc["autofix"]["line_fa"] and "cut off" in qc["autofix"]["line_en"] and kit.ctx.said[0][2] == "info" and not kit.made


def test_bad_tail_of_a_shot_that_needs_every_second_is_rebuilt_not_cut(kit, monkeypatch):
    kit.shot.need_seconds = 5.0
    asked = []

    def chain(ctx, *, start_path, end_path, work, seed, duration, **kw):
        asked.append((start_path.name, end_path.name, seed, duration))
        return {"video": video(work / "gen.mp4", 25), "devices": ["local"], "seconds": 1.0, "segments": 1, "workflow": "w", "notes": []}

    monkeypatch.setattr(hero, "generate_chain", chain)
    kit.reports[:] = [report((60, 79)), report()]
    out, qc = run(kit)
    step = qc["autofix"]["steps"][0]
    assert step["action"] == core.REBUILD and step["kept"] and frames_of(out) == 80
    assert asked[0][:2] == ("before.png", "after.png") and asked[0][2] != kit.shot.seed


def test_the_rebuilt_span_is_as_long_as_the_model_can_make(kit, monkeypatch):
    """مدل ۴k+1 فریم می‌سازد: بازه همان‌قدر پهن می‌شود تا هیچ فریمی تکرار یا جا انداخته نشود."""
    from instai.production import retakes

    plans = []
    monkeypatch.setattr(retakes, "make_piece", lambda ctx, *, plan, **kw: plans.append(plan) or (None, {}, {}))
    monkeypatch.setattr("instai.render.retake.stitch", lambda *a, **kw: None)
    for start, end in ((38, 74), (39, 72), (1, 5), (60, 79), (2, 3)):
        autofix.rebuild(kit.ctx, kit.clip, start, end, kit.shot, 7, kit.work)
        made = plans[-1]
        assert made.start <= start and made.end >= min(end, 78) + 1 and made.before >= 0 and made.after <= 79 and (made.n + 2) % 4 == 1, (start, end, made)


def test_mostly_broken_is_made_again_with_a_new_seed_and_kept_only_if_better(kit):
    kit.reports[:] = [report((0, 60)), report()]
    out, qc = run(kit)
    assert out.name == "again.mp4" and qc["autofix"]["steps"][0]["action"] == core.REGENERATE and kit.made[0] != kit.shot.seed


def test_two_failed_attempts_end_in_a_camera_move_over_the_keyframe(kit):
    kit.reports[:] = [report((0, 60)), report((0, 70)), report((0, 70))]
    out, qc = run(kit)
    steps = qc["autofix"]["steps"]
    assert [s["action"] for s in steps] == [core.REGENERATE, core.REGENERATE, core.FALLBACK] and [s["kept"] for s in steps] == [False, False, True]
    assert len(kit.made) == core.MAX_REBUILDS and out.name == "camera.mp4" and frames_of(out) == 80 and not qc["autofix"]["left"]
    assert "حرکتِ دوربین" in qc["autofix"]["line_fa"]


def test_guards_that_may_not_act_change_nothing(kit):
    kit.reports[:] = [report((0, 79), kind=core.HAND)]
    out, qc = run(kit)
    assert out == kit.clip and not kit.made and qc["autofix"]["line_fa"] == "" and qc["autofix"]["found"]


def test_character_drift_gets_one_new_attempt_and_the_better_one_stays(kit, monkeypatch):
    monkeypatch.setattr(autofix, "available", lambda: False)
    kit.shot.character, kit.qc = True, {"ok": False, "drift": 0.5, "notes": []}
    out, qc = run(kit)
    assert out.name == "again.mp4" and len(kit.made) == 1 and qc["autofix"]["drift"]["kept"] and qc["drift"] == 0.99
    monkeypatch.setattr(autofix.consistency, "check_clip", lambda *a, **kw: {"ok": False, "drift": 0.3, "notes": []})
    out, qc = run(kit)
    assert out == kit.clip and qc["drift"] == 0.5 and kit.ctx.said[-1][2] == "warning"


# ------------------------------------------------------------------ cancel, missing capability, errors

def test_cancelled_job_stays_cancelled(kit):
    kit.reports[:] = [report((60, 79))]
    kit.ctx.cancel = True
    with pytest.raises(JobCancelled):
        run(kit)

    def cancelled(seed, folder):
        raise JobCancelled()

    kit.ctx.cancel, kit.shot.remake = False, cancelled
    kit.reports[:] = [report((0, 60))]
    with pytest.raises(JobCancelled):
        run(kit)


def test_without_the_capability_nothing_changes(kit, monkeypatch):
    monkeypatch.setattr(autofix, "available", lambda: False)
    out, qc = run(kit)
    assert out is kit.clip and qc is kit.qc and not kit.seen and not kit.made and not kit.ctx.said


def test_any_error_returns_the_original_clip(kit, monkeypatch):
    def boom(*a, **kw):
        raise RuntimeError("x")

    with monkeypatch.context() as m:
        m.setattr(autofix, "inspect", boom)
        assert run(kit) == (kit.clip, kit.qc)
    # a second attempt that raises (GPU PC off) ends the repair: no camera move replaces the clip because of it
    kit.shot.remake = boom
    kit.reports[:] = [report((0, 60))]
    out, qc = run(kit)
    assert out == kit.clip and [s["action"] for s in qc["autofix"]["steps"]] == [core.REGENERATE] and not qc["autofix"]["changed"]
    assert "بهترش نکرد" in qc["autofix"]["line_fa"]


# ------------------------------------------------------------------ worker side

def fake_models(tmp_path, monkeypatch):
    monkeypatch.setattr(guard, "MODEL_FILES", tuple((sub, name, 3) for sub, name, _size in guard.MODEL_FILES))
    data = tmp_path / "node-data"
    for sub, name, _size in guard.MODEL_FILES:
        (data / "models" / sub).mkdir(parents=True, exist_ok=True)
        (data / "models" / sub / name).write_bytes(b"abc")
    monkeypatch.setenv("INSTAI_VGUARD_DATA", str(data))
    return data


def test_capability_only_when_models_and_python_are_there(tmp_path, monkeypatch):
    from instai.gpu import capabilities

    monkeypatch.setattr(guard, "_can_run", lambda py: pytest.fail("no Python is started without the models"))
    monkeypatch.setenv("INSTAI_VGUARD_DATA", str(tmp_path / "empty"))
    assert guard.find_models([tmp_path / "empty"]) is None
    data = fake_models(tmp_path, monkeypatch)
    monkeypatch.setattr(guard, "_can_run", lambda py: True)
    assert guard.find()[1] == data / "models" and guard.CAPABILITY in capabilities.local_capabilities()["caps"]
    (data / "models" / "vguard" / guard.MODEL_FILES[1][1]).write_bytes(b"half a file")
    assert guard.find() is None and guard.CAPABILITY not in capabilities.local_capabilities()["caps"]
    assert capabilities.needs_for("video.guard", {}) == [guard.CAPABILITY] and capabilities.vram_for("video.guard", {}) == 0


def test_the_task_runs_the_engine_through_the_router_and_stops_when_cancelled(tmp_path, monkeypatch, ffmpeg_available):
    engine = tmp_path / "engine.py"
    engine.write_text("import argparse, json\np = argparse.ArgumentParser()\n"
                      "for a in ('--video', '--models', '--out', '--provider', '--ffmpeg', '--clean', '--own'):\n    p.add_argument(a)\n"
                      "a = p.parse_args()\n"
                      "frames = [{'people': [], 'faces': [], 'objects': [], 'flow': {'bad': 0.0}}] * 20\n"
                      "open(a.clean, 'wb').write(b'without the mark')\n"
                      "marks = {'count': 1, 'frames': 20, 'cleaned': True, 'ffmpeg': bool(a.ffmpeg)}\n"
                      "json.dump({'fps': 16, 'width': 96, 'height': 160, 'frames': frames, 'marks': marks}, open(a.out, 'w'))\n", encoding="utf-8")
    monkeypatch.setattr(guard, "ENGINE", engine)
    monkeypatch.setattr(guard, "find", lambda: (sys.executable, tmp_path))
    compute._CAP_CACHE.update(at=0.0, value=None)
    clip = video(tmp_path / "c.mp4", 20)
    try:
        assert autofix.available()
        ctx = Ctx()
        got = autofix.inspect(ctx, clip)
        assert got["frames"] == 20 and got["windows"] == []
        # «نشانِ برند»: کلیپِ بی‌نشانِ رایانهٔ گرافیک جای همان فایل نشسته و شمرده شده است
        assert got["marks"] == 1 and clip.read_bytes() == b"without the mark" and not clip.with_suffix(".clean.mp4").exists()
    finally:
        compute._CAP_CACHE.update(at=0.0, value=None)
    engine.write_text("import time\ntime.sleep(60)\n", encoding="utf-8")
    (tmp_path / "in").mkdir(exist_ok=True)
    shutil.copy(clip, tmp_path / "in" / "c.mp4")
    (tmp_path / "out").mkdir(exist_ok=True)
    with pytest.raises(executors.TaskCancelled):
        executors.run("video.guard", {"video": "c.mp4"}, executors.TaskIO(tmp_path / "in", tmp_path / "out", cancelled=lambda: True))


def test_a_painted_over_brand_mark_is_told_in_one_line(kit):
    """کلیپِ سالمی که فقط نشانِ برندش پاک شد: همان کلیپ می‌ماند، تعمیری نمی‌خواهد و یک جمله گفته می‌شود."""
    kit.reports.append({**report(), "marks": 1})
    best, qc = run(kit)
    assert best == kit.clip and qc["autofix"]["marks"] == 1 and not qc["autofix"]["changed"]
    assert "نشانِ یک برند" in kit.ctx.said[0][0] and "brand mark" in kit.ctx.said[0][1] and kit.ctx.said[0][2] == "info"


def test_quality_row_names_the_shot_in_both_languages():
    assert autofix.qc_check([("شاتِ ۱٫۱", "shot 1.1", {"line_fa": ""})]) is None
    row = autofix.qc_check([("شاتِ ۱٫۲", "shot 1.2", {"line_fa": "الف.", "line_en": "a.", "changed": True, "left": []})])
    assert row["level"] == "ok" and "شاتِ ۱٫۲: الف." in row["message"] and row["message_en"].endswith("shot 1.2: a.")
    assert autofix.qc_check([("x", "y", {"line_fa": "ب.", "line_en": "b.", "left": [1]})])["level"] == "warn"
