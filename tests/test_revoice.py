"""آزمون‌های «تغییرِ صدا»: فرستادنِ ضبط، تبدیل به متن، درست کردنِ واژه و گفتنِ همان حرف با صدای دیگر، سرِ همان زمان‌ها.

Tests of the voice changer: upload, text with times, corrected words, the same speech in another voice at the same times."""
import json
import subprocess
import wave
from pathlib import Path
from types import SimpleNamespace

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile

from instai.assets.models import Asset
from instai.gpu import capabilities, compute, executors
from instai.providers.base import ProviderError
from instai.voicetone import ear, heard_words, revoice
from tests.test_voicetone import finish

pytestmark = pytest.mark.django_db(transaction=True)

WORDS = [("سلام", .2, .6), ("به", .7, .8), ("باش", .9, 1.2), ("گاه", 1.2, 1.5), ("خوش", 1.6, 1.8), ("آمدید.", 1.9, 2.4), ("ثبت", 4.0, 4.3), ("نام", 4.3, 4.6), ("رایگان", 4.7, 5.2), ("است.", 5.3, 5.6)]


@pytest.fixture
def recording(tmp_path, ffmpeg_available):
    """یک ضبطِ شش‌ثانیه‌ای (بوق به‌جای حرف)."""
    out = tmp_path / "ضبط من.mp3"
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", "sine=frequency=220:duration=6", str(out)], check=True)
    return out


@pytest.fixture
def heard(monkeypatch, tmp_path):
    """به‌جای مدلِ شنیدن همیشه همین واژه‌ها را می‌دهد؛ بقیهٔ کارها راهِ خودشان را می‌روند."""
    seen, real = [], compute.run_task

    def fake(ctx, kind, payload, inputs=None, **kw):
        """شنیدنِ ساختگی."""
        if kind != "voice.hear":
            return real(ctx, kind, payload, inputs, **kw)
        seen.append((payload, {k: Path(v).stat().st_size for k, v in inputs.items()}))
        out = tmp_path / "words.json"
        out.write_text(json.dumps({"duration": 6, "words": [{"w": w, "s": s, "e": e} for w, s, e in seen_words]}), encoding="utf-8")
        return compute.TaskResult([out], {}, "local", 1.0)

    seen_words = list(WORDS)
    monkeypatch.setattr(compute, "run_task", fake)
    return SimpleNamespace(seen=seen, words=seen_words)


def send(api, path, name=None):
    """فایل را مثلِ مرورگر می‌فرستد."""
    return api.post("/api/revoice", {"file": SimpleUploadedFile(name or path.name, path.read_bytes()), "language": "fa"}, format="multipart")


def test_the_same_words_in_another_voice(api, worker, recording, heard):
    """آزمون سرتاسری: ضبط ⇒ دو جملهٔ زمان‌دار با نوشتهٔ درست ⇒ جملهٔ درست‌شده با صدای تازه، سرِ همان ثانیه."""
    said = finish(api, worker, send(api, recording))["result"]
    assert [x["text"] for x in said["lines"]] == ["سلام به باشگاه خوش آمدید.", "ثبت‌نام رایگان است."]
    assert said["lines"][1]["start"] == 4.0 and said["more"] == 0 and heard.seen[0][1]["voice.m4a"] > 1000
    page = api.get("/api/revoice").json()
    assert page["sources"][0]["name"] == "ضبط من.mp3" and page["sources"][0]["said"]["lines"] == said["lines"] and page["results"] == []
    r = api.post(f"/api/revoice/{said['asset_id']}/change", {"engine": "fake", "lines": [{"i": 0, "text": "سلام، خوش آمدید."}]}, format="json")
    made = finish(api, worker, r)["result"]
    assert made["source"] == said["asset_id"] and made["engine"] == "fake" and made["heard"] is None and made["seconds"] >= 5.9
    a = Asset.objects.get(pk=made["asset_id"])
    from instai.assets.storage import storage
    from instai.voicetone.revoice_core import RATE, spoken

    x = spoken(storage.path_for(a.path))                                   # leading silence is cut: the length tells when the first sentence starts
    assert len(x) / RATE < 6.5 and a.path.endswith((".m4a", ".wav"))
    assert api.get("/api/revoice").json()["results"][0]["asset_id"] == a.pk
    from django.conf import settings

    assert not list(Path(settings.MEDIA_ROOT).glob("revoice-job-*"))
    path = storage.path_for(Asset.objects.get(pk=said["asset_id"]).path)
    assert path.is_file() and api.delete(f"/api/revoice/{said['asset_id']}").status_code == 204 and not path.exists()
    assert api.get("/api/revoice").json()["results"]                       # what was made stays


def test_a_sharp_sound_does_not_make_the_sentence_quiet():
    """آزمون: فقط خودِ قلّه پایین می‌آید، بقیهٔ جمله دست نمی‌خورد و هیچ نمونه‌ای از سقف رد نمی‌شود."""
    import numpy as np

    from instai.voicetone.revoice_core import PEAK, TARGET_DB, limited

    x = 0.1 * np.sin(np.arange(88200) / 30).astype(np.float32)
    x[40000:40060] = 2.0
    y = limited(x)
    assert np.abs(y).max() <= PEAK + 1e-4 and np.allclose(y[:38000], x[:38000]) and np.allclose(y[42500:], x[42500:]) and TARGET_DB == -16.0


def test_an_interrupted_job_goes_on_where_it_was(api, worker, recording, heard, monkeypatch):
    """آزمون: جمله‌ای که ساخته شده دوباره ساخته نمی‌شود؛ واژه‌های ناواضحِ همهٔ جمله‌ها جمع می‌شود."""
    from instai.jobs.models import Job
    from instai.voicetone import speak

    said = finish(api, worker, send(api, recording))["result"]
    source, real, texts = Asset.objects.get(pk=said["asset_id"]), speak.speak_line, []

    def line(ctx, tts, text, *a, **k):
        """گفتنِ ساختگیِ یک جمله."""
        texts.append(text)
        if len(texts) == 2:
            raise ProviderError("the PC went away")
        res = real(ctx, tts, text, *a, **k)
        res.heard = {"wrong": [text.split()[0]], "takes": 2}
        return res

    monkeypatch.setattr(speak, "speak_line", line)
    ctx = SimpleNamespace(job=Job.objects.create(kind="voice.change"), check=lambda: None, progress=lambda *a: None)
    with pytest.raises(ProviderError):
        revoice.change(ctx, source, said["lines"], engine="fake")
    made = revoice.change(ctx, source, said["lines"], engine="fake", keep=False)
    assert texts == [said["lines"][0]["text"], said["lines"][1]["text"], said["lines"][1]["text"]]
    assert made["heard"] == {"wrong": ["سلام", "ثبت‌نام"], "takes": 2} and made["late"] == 0


def test_what_is_refused_says_why(api, worker, recording, heard, tmp_path):
    """آزمون: فایلِ ناجور، ضبطِ بی‌حرف، جمله‌های خالی و صدای بی‌رضایت با پیامِ روشن رد می‌شوند."""
    text = tmp_path / "x.txt"
    text.write_text("سلام", encoding="utf-8")
    assert send(api, text).status_code == 400
    broken = tmp_path / "x.mp3"
    broken.write_bytes(b"0" * 4000)
    assert "باز نشد" in send(api, broken).json()["error"]["message"]
    said = finish(api, worker, send(api, recording))["result"]
    url = f"/api/revoice/{said['asset_id']}/change"
    assert api.post(url, {"engine": "fake", "lines": [{"i": 0, "text": " "}, {"i": 1, "text": ""}]}, format="json").status_code == 400
    assert api.post(url, {"engine": "nobody"}, format="json").status_code == 400
    assert api.post(url, {"reference_id": 999999}, format="json").status_code == 404
    heard.words.clear()
    job = finish(api, worker, send(api, recording), expect="failed")
    assert "گفتاری شنیده نشد" in job["error"]
    silent = Asset.objects.filter(provenance__purpose=revoice.SOURCE).latest("pk")
    assert api.post(f"/api/revoice/{silent.pk}/change", {"engine": "fake"}, format="json").status_code == 409


def test_the_words_are_mended():
    """آزمون: تکه‌های یک واژه یکی می‌شوند و زمانشان می‌ماند."""
    got = heard_words.mend_words([{"w": w, "s": s, "e": e} for w, s, e in WORDS])
    assert [w["w"] for w in got][2] == "باشگاه" and got[2]["s"] == .9 and got[2]["e"] == 1.5


def test_the_worker_writes_words(tmp_path, monkeypatch):
    """آزمون: کارِ `voice.hear` کارگرِ شنیدن را برای یک فایل اجرا می‌کند؛ نبودنش و خرابی‌اش خطای روشن است؛ توان و حافظه‌اش اعلام می‌شود."""
    import sys

    (tmp_path / "in").mkdir()
    (tmp_path / "in" / "voice.m4a").write_bytes(b"x")
    script = tmp_path / "worker.py"
    script.write_text("import sys, json\na = sys.argv\nopen(a[a.index('--out') + 1], 'w').write(json.dumps({'words': [], 'language': a[a.index('--language') + 1]}))\n", encoding="utf-8")
    monkeypatch.setattr(ear, "command", lambda *job: [sys.executable, str(script), *job, "--model-dir", "m"])
    io = executors.TaskIO(tmp_path / "in", tmp_path / "out")
    assert executors.run("voice.hear", {"audio": "voice.m4a", "language": "fa"}, io)["files"][0]["name"] == "words.json"
    assert json.loads((tmp_path / "out" / "words.json").read_text(encoding="utf-8"))["language"] == "fa"
    script.write_text("raise SystemExit('no model')", encoding="utf-8")
    (tmp_path / "out" / "words.json").unlink()
    with pytest.raises(ProviderError, match="no model"):
        executors.run("voice.hear", {"audio": "voice.m4a"}, io)
    monkeypatch.setattr(ear, "command", lambda *job: None)
    with pytest.raises(ProviderError) as e:
        executors.run("voice.hear", {"audio": "voice.m4a"}, io)
    assert e.value.code == "not_ready" and capabilities.needs_for("voice.hear", {}) == ["voice:hear"] and 0 < capabilities.vram_for("voice.hear", {}) < 4000
