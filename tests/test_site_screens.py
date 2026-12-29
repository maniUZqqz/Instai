"""سایتِ وصل‌شده دربارهٔ سیستمِ پردازش راست می‌گوید (صفحه‌های مدل‌ها، سیستم و خودآزمون)."""
import pytest
from django.utils import timezone

from instai.core import processing_pc
from instai.jobs.models import WorkerNode
from instai.ops import pcselftest

pytestmark = pytest.mark.django_db


def test_the_processing_pc_endpoint_says_what_the_worker_reports(api):
    assert api.get("/api/system/processing-pc").json() == {"paired": False, "online": False, "pcs": []}
    WorkerNode.objects.create(name="studio", token_hash="x", last_seen=timezone.now(), gpu_name="RTX", vram_total_mb=12000,
                              capabilities=["gpu", "text:ollama", "voice:moss", "remotion"], models_info={"text": {"models": ["qwen3:8b"]}})
    got = api.get("/api/system/processing-pc").json()
    ready = {a["key"] for a in got["pcs"][0]["abilities"] if a["ready"]}
    assert got["online"] and ready == {"text", "voice", "motion"} and got["pcs"][0]["text_models"] == ["qwen3:8b"]


def test_the_site_checks_only_what_matters_there(settings, tmp_path):
    assert any(c["key"] == "comfyui" for c in pcselftest.checks())
    settings.LIGHT_MODE, settings.REMOTE_GPU = True, True
    keys = {c["key"] for c in pcselftest.checks()}
    assert {"database", "disk", "ffmpeg", "processing_pc", "processing_models"} <= keys and not keys & {"comfyui", "gpu_card", "ollama_run", "autostart", "update_channel"}
    assert pcselftest.check_processing_pc(tmp_path)["verdict"] == "warn"
    WorkerNode.objects.create(name="studio", token_hash="x", last_seen=timezone.now(), capabilities=[])
    assert pcselftest.check_processing_pc(tmp_path)["verdict"] == "ok" and pcselftest.check_processing_models(tmp_path)["verdict"] == "fail"
    assert processing_pc.abilities(["comfy:nope", "voice:piper"]) == {"voice"}
