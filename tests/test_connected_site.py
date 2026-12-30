"""«سایتِ وصل‌شده» (`INSTAI_REMOTE_GPU=1`): سرورِ بی‌کارت، با سیستمِ پردازشِ جفت‌شده. متن، عکس، موشن‌گرافیک و صدا به آن رایانه می‌رود، هیچ‌چیز روی خودِ سرور
ساخته یا دانلود نمی‌شود، و خاموش بودنِ آن رایانه یعنی «صبر»، نه خطا.

The website connected to a processing PC: everything heavy goes there, nothing is built or downloaded on the server, a PC that is off means waiting."""
from __future__ import annotations

import base64
import json
import threading
from pathlib import Path

import pytest
from django.core.management import call_command

from instai.core import lightmode
from instai.core.errors import DomainError
from instai.gpu import capabilities, compute, executors
from instai.providers import remote_text
from instai.providers.base import LLMResult, ProviderError
from tests.test_workers import job_ctx, lan, make_worker  # noqa: F401 - `lan` is a fixture

pytestmark = pytest.mark.django_db(transaction=True)
TEXT = {"models": ["qwen3:8b", "gemma3:12b"], "default": "qwen3:8b", "vision": "gemma3:12b"}


@pytest.fixture(autouse=True)
def connected(settings):
    """هر آزمونِ این پرونده روی «سایتِ وصل‌شده» است."""
    settings.LIGHT_MODE = settings.REMOTE_GPU = True


def pc(caps=("gpu", "text:ollama", "text:vision", "voice:moss", "remotion"), online=True):
    """یک سیستمِ پردازشِ جفت‌شده؛ `online=False` ⇐ خاموش."""
    w = make_worker("PC1", caps=caps)
    w.models_info, w.gpu_name = {"text": TEXT}, "RTX 3060"
    if not online:
        w.last_seen = None
    w.save()
    return w


def test_the_mode_lets_work_in_and_keeps_installs_out():
    """ساختن آزاد است؛ دانلودِ مدل، نصب و آزمونِ کارت با جملهٔ فارسی رد می‌شود (دیسکِ سرور کوچک است)."""
    from instai.jobs import queue

    assert not lightmode.is_light() and lightmode.is_connected() and lightmode.mode_payload()["connected"]
    assert queue.enqueue("studio.ideas", {}).pk
    for kind in sorted(lightmode.ON_THE_PC):
        with pytest.raises(DomainError) as e:
            queue.enqueue(kind, {})
        assert e.value.code == "on_processing_pc"


def test_a_plain_light_server_still_refuses(settings):
    """بدونِ کلیدِ تازه، سرورِ سبک همان است که بود."""
    settings.REMOTE_GPU = False
    from instai.jobs import queue

    assert lightmode.is_light() and not lightmode.is_connected()
    with pytest.raises(DomainError):
        queue.enqueue("studio.ideas", {})


def test_nothing_runs_on_the_server_itself(monkeypatch):
    """حتی اگر سرور توانی داشته باشد، نامزد فقط سیستمِ پردازش است."""
    monkeypatch.setattr(compute, "local_caps", lambda *a, **k: {"caps": ["voice:moss", "voice:piper"], "vram_total_mb": 0, "vram_free_mb": 0})
    assert compute.candidates("voice.tts", {}, needs=["voice:moss"], vram_mb=0) == []
    pc()
    assert [c.name for c in compute.candidates("voice.tts", {}, needs=["voice:moss"], vram_mb=0)] == ["PC1"]


def test_text_is_written_by_the_processing_pc(lan, monkeypatch, tmp_path):  # noqa: F811
    """یک پرسش با عکس از صف تا مدلِ رایانهٔ دیگر می‌رود و برمی‌گردد: از راهِ واقعیِ HTTP، با عاملِ واقعی."""
    from instai.jobs import workers
    from instai.providers import registry
    from instai.remote import agent as ag

    seen = {}

    def answer(self, messages, **kw):
        """جای Ollamaِ آن رایانه."""
        seen.update(messages=messages, model=self._model if hasattr(self, "_model") else "", **kw)
        return LLMResult("سلام از سیستمِ پردازش", "ollama", "gemma3:12b", 1.5, 10, 5, 3.3)

    monkeypatch.setattr("instai.providers.ollama.OllamaProvider.generate", answer)
    pc()
    code, _ = workers.new_pairing_code()
    base = f"http://127.0.0.1:{lan.port}"
    token = ag.Server(base).pair(code, "PC2", {})["token"]
    worker = ag.Agent(ag.Server(base, token), tmp_path, "PC2")
    from instai.jobs.models import WorkerNode

    WorkerNode.objects.filter(name="PC1").delete()
    WorkerNode.objects.filter(name="PC2").update(capabilities=["text:ollama", "text:vision"], models_info={"text": TEXT})
    monkeypatch.setattr(worker, "hello", lambda: setattr(worker, "last_hello", 9e18))
    t = threading.Thread(target=worker.run_forever, daemon=True)
    t.start()
    try:
        ctx = job_ctx()
        monkeypatch.setattr("instai.jobs.context.current", lambda: ctx)
        provider = registry.build_provider("ollama")
        assert isinstance(provider, remote_text.RemoteTextProvider) and provider.health()["ok"] and provider.model == "qwen3:8b"
        picture = base64.b64encode(b"picture bytes").decode()
        res = provider.generate([{"role": "user", "content": "چه می‌بینی؟", "images": [picture]}], schema={"type": "object"}, max_tokens=50)
    finally:
        worker.stop.set()
        t.join(20)
    assert res.text == "سلام از سیستمِ پردازش" and res.model == "gemma3:12b" and res.completion_tokens == 5
    assert seen["messages"][0]["images"] == [picture] and seen["schema"] == {"type": "object"} and seen["max_tokens"] == 50


def test_pictures_do_not_go_into_the_database_row(tmp_path):
    """عکس فایل می‌شود؛ پیامِ بی‌عکس دست نمی‌خورد."""
    plain = {"role": "system", "content": "x"}
    msgs, files = remote_text._pack([plain, {"role": "user", "content": "y", "images": [base64.b64encode(b"abc").decode()]}], tmp_path)
    assert msgs[0] is plain and msgs[1]["images"] == ["image0.bin"] and files["image0.bin"].read_bytes() == b"abc"


def test_a_pc_that_is_off_means_waiting(monkeypatch):
    """خاموش ⇐ کدِ «منتظر می‌ماند»؛ جفت‌نشده ⇐ خطای روشن."""
    from instai.jobs import queue

    ctx = job_ctx()
    monkeypatch.setattr("instai.jobs.context.current", lambda: ctx)
    ask = [{"role": "user", "content": "سلام"}]
    with pytest.raises(ProviderError) as none:
        remote_text.RemoteTextProvider().generate(ask)
    assert none.value.code == "not_ready"
    pc(online=False)
    with pytest.raises(ProviderError) as off:
        remote_text.RemoteTextProvider().generate(ask)
    assert queue.wait_code_of(off.value) == "worker_offline"
    assert remote_text.RemoteTextProvider().health() == {"ok": False, "detail": remote_text.OFF_FA, "models": sorted(TEXT["models"])}
    assert remote_text.vision_model() == ""


def test_text_jobs_do_not_wait_for_a_graphics_card_here(monkeypatch, settings):
    """کارِ متن روی خطِ شبکه می‌نشیند، نه خطِ کارتی که این سرور ندارد؛ روی رایانهٔ خودِ مالک مثلِ قبل خطِ کارت."""
    from instai.agents import llm

    monkeypatch.setattr(llm.registry, "_OVERRIDE", None)
    monkeypatch.setattr(llm.registry, "active_provider_name", lambda: "ollama")
    assert llm.resource_for(None, "script") == "net"
    settings.REMOTE_GPU = False
    assert llm.resource_for(None, "script") == "gpu"


def test_the_page_shows_the_card_of_the_other_pc():
    """کارت، حافظه و دمای سیستمِ پردازش نشان داده می‌شود؛ خاموش که شد جملهٔ خودش، نه «کارت پیدا نشد»."""
    from instai.core import hardware

    assert hardware.shown_gpu() is None and "وصل نشده" in hardware.gpu_note()
    w = pc()
    w.info = {"stats": {"gpu_util": 40, "gpu_temp": 61, "vram_used_mb": 2000}}
    w.save()
    g = hardware.shown_gpu()
    assert g["name"] == "RTX 3060 (PC1)" and g["used_mb"] == 2000 and g["free_mb"] == w.vram_total_mb - 2000 and g["utilization"] == 40 and hardware.gpu_note()
    type(w).objects.update(last_seen=None)
    assert hardware.shown_gpu() is None and "در صف می‌مانند" in hardware.gpu_note()


def test_the_dashboard_says_why_no_card_is_shown(api):
    """پاسخِ داشبورد جمله را به رابط می‌دهد."""
    pc(online=False)
    gpu = api.get("/api/dashboard").json()["gpu"]
    assert gpu["present"] is False and "سیستمِ پردازش" in gpu["note"]


def test_voices_and_music_are_those_of_the_processing_pc():
    """موتورِ صدا «آماده» است اگر آن رایانه داشته باشد؛ خاموش بودنش آماده بودن را عوض نمی‌کند (کار منتظر می‌ماند)."""
    from instai.providers.audio import AceStepMusic, MossSFX
    from instai.providers.tts import MossTTS

    assert not MossTTS().available()[0]
    pc(online=False)
    assert MossTTS().available()[0] and not MossSFX().available()[0] and not AceStepMusic().available()[0]


def test_motion_graphics_are_drawn_on_the_processing_pc(monkeypatch, tmp_path):
    """مشخصات به آن رایانه می‌رود، ویدئو و عکس‌های اندازه‌گیری همان‌جایی می‌نشینند که بقیهٔ کد انتظار دارد."""
    from instai.jobs.handlers import remotion as rh
    from instai.remotion import toolchain

    assert not toolchain.status()["ready"]
    with pytest.raises(ProviderError) as e:
        rh.require_toolchain()
    assert e.value.code == "remotion_setup"
    pc()
    st = rh.require_toolchain()
    sent = {}

    def run_task(ctx, kind, payload, inputs=None, **kw):
        """جای رایانهٔ پردازش: فایل‌ها را تخت برمی‌گرداند."""
        sent.update(kind=kind, spec=json.loads(Path(inputs["spec.json"]).read_text(encoding="utf-8")))
        d = tmp_path / f"back{len(list(tmp_path.iterdir()))}"
        d.mkdir()
        if sent["spec"].get("qa"):
            (d / "a.jpg").write_bytes(b"jpg")
            (d / "results.json").write_text(json.dumps([{"shots": [{"name": "a", "image": "C:\\pc\\out\\a.jpg", "geometry": {"W": 1}}]}]), encoding="utf-8")
        else:
            (d / "shot1.mp4").write_bytes(b"mp4")
        return compute.TaskResult(sorted(d.iterdir()), {"done": {"frames": 30}}, "PC1", 1.0, _dir=d)

    monkeypatch.setattr(compute, "run_task", run_task)
    work = tmp_path / "work"
    assert rh.run_renderer(None, st, {"composition": "ScenePlan", "out": str(work / "shot1.mp4")}, work=work) == {"frames": 30}
    assert (work / "shot1.mp4").read_bytes() == b"mp4" and sent["kind"] == "remotion.run" and capabilities.needs_for("remotion.run", {}) == ["remotion"]
    qa_dir = work / "qa1"
    rh.run_renderer(None, st, {"qa": {"items": [], "out_dir": str(qa_dir)}}, work=qa_dir)
    shot = json.loads((qa_dir / "results.json").read_text(encoding="utf-8"))[0]["shots"][0]
    assert shot["image"] == str(qa_dir / "a.jpg") and Path(shot["image"]).is_file()


def test_the_processing_pc_draws_what_it_was_sent(settings, monkeypatch, tmp_path):
    """سمتِ رایانهٔ پردازش: خروجی در پوشهٔ خودِ کار ساخته و نامش گزارش می‌شود."""
    settings.LIGHT_MODE = settings.REMOTE_GPU = False
    from instai.jobs.handlers import remotion as rh
    from instai.remotion import toolchain

    monkeypatch.setattr(toolchain, "status", lambda: {"ready": True, "node": {}, "browser": {}})

    def run_renderer(ctx, st, spec, *, work, **kw):
        """جای render.mjs."""
        ctx.progress(0.5, "x")
        ctx.live(phase="rendering")
        ctx.log("line")
        ctx.check()
        Path(spec["out"]).write_bytes(b"mp4")
        return {"frames": 3}

    monkeypatch.setattr(rh, "run_renderer", run_renderer)
    (tmp_path / "in").mkdir()
    (tmp_path / "out").mkdir()
    (tmp_path / "in" / "spec.json").write_text(json.dumps({"out": "/var/lib/instai/data/remotion/jobs/9/clip.mp4"}), encoding="utf-8")
    res = executors.run("remotion.run", {}, executors.TaskIO(tmp_path / "in", tmp_path / "out"))
    assert res["done"] == {"frames": 3} and [f["name"] for f in res["files"]] == ["clip.mp4"] and (tmp_path / "out" / "clip.mp4").is_file()


def test_the_agent_understands_a_web_address():
    """نشانیِ سایت درگاهِ خودش را دارد؛ نشانیِ شبکهٔ خانگی مثلِ قبل درگاهِ کارگر می‌گیرد."""
    from instai.remote.agent import normalise_server

    assert normalise_server("https://instai.example.ir/") == "https://instai.example.ir"
    assert normalise_server("http://192.168.1.5").count(":") == 2


def test_the_pairing_command_prints_a_code_that_works(capsys):
    """کدِ خطِ فرمان همان کدِ صفحه است."""
    from instai.jobs import workers

    call_command("instai_pair")
    w, token = workers.pair(capsys.readouterr().out.strip(), "PC1", {}, "10.0.0.5")
    assert w.name == "PC1" and token


def test_the_worker_keeps_the_real_address_behind_nginx(rf):
    """قفلِ تلاش‌های غلط روی نشانیِ واقعی است، نه روی nginx (وگرنه یک نفر همه را قفل می‌کرد)."""
    from instai.jobs.worker_api import _client

    assert _client(rf.post("/x", HTTP_X_REAL_IP="5.6.7.8")) == "5.6.7.8"


def test_style_samples_do_not_queue_themselves(monkeypatch):
    """کارتِ سیستمِ پردازش مالِ کارِ مشتری است."""
    from instai.jobs.worker import tick_steps
    from instai.styles import previews

    monkeypatch.setattr(previews, "auto_queue", lambda: pytest.fail("no automatic samples on the connected site"))
    dict(tick_steps())["styles"]()


def test_a_small_disk_makes_work_wait(monkeypatch, settings):
    """دیسکِ سرور رو به پر شدن است ⇐ کار منتظر می‌ماند و تلاشی از آن کم نمی‌شود؛ روی رایانهٔ خودِ مالک این سقف نیست."""
    import shutil
    from types import SimpleNamespace

    from instai.jobs import queue
    from instai.jobs.models import Job
    from instai.jobs.worker import execute

    monkeypatch.setattr(shutil, "disk_usage", lambda p: SimpleNamespace(total=1, used=1, free=10 * 1024 * 1024))
    job = queue.enqueue("studio.ideas", {}, resource="cpu")
    assert execute(queue.claim("w", ("cpu",)), "w") == Job.QUEUED
    job.refresh_from_db()
    assert job.wait_code == "disk_low" and job.attempts == 0 and "دیسک" in job.waiting_reason
    settings.REMOTE_GPU = False
    assert not lightmode.disk_is_low()


def test_the_server_files_agree():
    """سرویسِ کارگر فقط با کلیدِ اتصال بالا می‌آید، زودتر از سایت قربانیِ کمبودِ حافظه می‌شود، و هر دو نشانی فایلِ بزرگِ سیستمِ پردازش را می‌پذیرند."""
    d = Path(__file__).resolve().parents[1] / "deploy" / "server"
    worker, web = (d / "instai-worker.service").read_text(encoding="utf-8"), (d / "instai-web.service").read_text(encoding="utf-8")
    assert "ConditionPathExists=/etc/instai/remote.env" in worker and "manage.py run_worker" in worker and "OOMScoreAdjust=700" in worker
    assert "EnvironmentFile=-/etc/instai/remote.env" in web and "OOMScoreAdjust=500" in web
    for name in ("nginx-instai.conf", "instai-domain.sh"):
        block = (d / name).read_text(encoding="utf-8").split("location /api/worker/ {")[1].split("}")[0]
        assert "client_max_body_size 600m" in block and "proxy_request_buffering off" in block and "X-Real-IP" in block
        assert "error_page 502 503 504 /instai-updating.html;" in (d / name).read_text(encoding="utf-8")
    script = (d / "instai-server.sh").read_text(encoding="utf-8")
    assert "INSTAI_REMOTE_GPU=1" in script and "instai-worker.service" in script and "cmd_disconnect" in script
    assert "$WEBC/updating" in script and "در حال به‌روزرسانی" in (d / "instai-updating.html").read_text(encoding="utf-8")


def test_a_tool_that_does_not_answer_for_a_moment_makes_the_job_wait(monkeypatch):
    """Ollama وسطِ بار کردنِ مدل یک لحظه از گزارش افتاد: کار صبر می‌کند؛ ۱۴۰۵/۱۰/۰۹ یک استوری‌برد برای همیشه رد شد.
    ابزاری که یک ربع برنگشته دیگر نیست و خطا روشن گفته می‌شود."""
    import time

    from instai.jobs import queue, workers
    from instai.jobs.models import WorkerNode

    ctx = job_ctx()
    monkeypatch.setattr("instai.jobs.context.current", lambda: ctx)
    ask = [{"role": "user", "content": "سلام"}]
    w = pc(online=True)
    full = list(WorkerNode.objects.get(pk=w.pk).capabilities)
    workers.hello(WorkerNode.objects.get(pk=w.pk), {"caps": [c for c in full if not c.startswith("text:")], "models": {}}, "10.0.0.2")
    now = WorkerNode.objects.get(pk=w.pk)
    assert "text:ollama" not in now.capabilities and "text:ollama" in now.info["had"]
    with pytest.raises(ProviderError) as wait:
        remote_text.RemoteTextProvider().generate(ask)
    assert queue.wait_code_of(wait.value) == "worker_offline"
    had = {c: time.time() - workers.FADES_SECONDS - 1 for c in now.info["had"]}
    WorkerNode.objects.filter(pk=w.pk).update(info={**now.info, "had": had})
    with pytest.raises(ProviderError) as gone:
        remote_text.RemoteTextProvider().generate(ask)
    assert gone.value.code == "not_ready"
    workers.hello(WorkerNode.objects.get(pk=w.pk), {"caps": full, "models": {}}, "10.0.0.2")
    assert WorkerNode.objects.get(pk=w.pk).info["had"] == {}


def test_a_slow_answer_of_ollama_is_not_no_model(monkeypatch):
    """جوابِ دیر = همان مدل‌های چند دقیقه پیش؛ برنامهٔ بسته = هیچ."""
    from instai.gpu import capabilities

    said = [{"models": ["gemma3:12b"], "default": "gemma3:12b", "vision": "gemma3:12b"},
            {"models": [], "default": "", "vision": "", "late": True}, {"models": [], "default": "", "vision": ""}]
    monkeypatch.setattr(capabilities, "_TEXT_SEEN", {"at": 0.0, "value": None})
    monkeypatch.setattr(capabilities, "_ask_text_models", lambda: said.pop(0))
    assert capabilities.text_models()["models"] == ["gemma3:12b"]
    assert capabilities.text_models() == {"models": ["gemma3:12b"], "default": "gemma3:12b", "vision": "gemma3:12b"}
    assert capabilities.text_models() == {"models": [], "default": "", "vision": ""}
