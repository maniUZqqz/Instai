"""اصلاح‌هایی که از NMarketing (کدِ هم‌ریشه) آورده شد: هر آزمون بدونِ اصلاحش می‌شکند.

Fixes carried over from NMarketing (the sister code base): each test fails without its fix. Quality loop of motion graphics, phone photos, reasoning
models' answers and the ACE-Step checkpoint folder.
"""
from __future__ import annotations

import base64
import io
import os
import subprocess
import sys
from pathlib import Path

import pytest
from PIL import Image

from instai.motion_plan import motionlib, qa, specs
from instai.providers import ollama

ROOT = Path(__file__).resolve().parents[1]
pytestmark = pytest.mark.django_db(transaction=True)


def plan(*scenes):
    """طرحِ کوچکِ معتبر. / A small valid plan."""
    return specs.normalize_spec({"size": "vertical", "platform": motionlib.DEFAULT_PLATFORM["vertical"], "scenes": list(scenes)})


def codes(findings):
    """کدهای یافته‌ها. / The codes of the findings."""
    return [f["code"] for f in findings]


def box(i, x, y, w, h, **kw):
    """جعبهٔ متنِ ساختگی. / A fake measured text box."""
    return {"id": i, "parent": -1, "kind": "text", "scene": 0, "x": x, "y": y, "w": w, "h": h, "text": f"t{i}", **kw}


def shot(boxes, image=None):
    """فریمِ اندازه‌گیری‌شدهٔ ساختگی. / A fake measured frame."""
    return {"scene": 0, "kind": "late", "frame": 10, "W": 1080, "H": 1920, "boxes": boxes, "safe": {}, "_image": image, "scale": 1.0}


def test_the_quality_loop_keeps_the_best_plan_not_the_last():
    """آزمون: اصلاحی که وضع را بدتر کند نگه داشته نمی‌شود."""
    start = plan({"type": "quote", "duration": 4, "text": "الف"})

    def measure(spec):
        """کوچک‌کردنِ متن در این «رندر» وضع را بدتر می‌کند. / Shrinking makes this render worse."""
        small = float((spec["scenes"][0].get("tokens") or {}).get("font_scale") or 1.0) < 1.0
        n = 3 if small else 1
        return [shot([box(i, -50, 100 + 300 * i, 600, 100, size=120) for i in range(n)])]

    out = qa.run_loop(start, measure=measure)
    assert out["spec"] == start and out.get("reverted") and out["fixed"] == 0


def test_text_is_never_shrunk_below_readable_size():
    """آزمون: متنِ نزدیکِ حدِ خوانایی کوچک‌تر نمی‌شود."""
    size = motionlib.MIN_FONT_WARN * 1920 + 1
    found = qa.geometry_findings(plan({"type": "quote", "duration": 4, "text": "الف"}), [shot([box(1, -50, 100, 600, 100, size=size)])])
    over = next(f for f in found if f["code"] == "overflow")
    assert not any(str(o.get("path", "")).endswith("font_scale") for o in over["ops"])


def test_one_text_colour_per_scene_is_judged_against_every_text():
    """آزمون: رنگی که برچسبِ دیگر را ناخوانا می‌کند پیشنهاد نمی‌شود."""
    im = Image.new("RGB", (1080, 1920), "#ffffff")
    im.paste((0, 0, 0), (0, 960, 1080, 1920))
    boxes = [box(1, 100, 100, 600, 100, size=80, color="#bbbbbb"), box(2, 100, 1400, 600, 100, size=80, color="#bbbbbb")]
    found = qa.geometry_findings(plan({"type": "quote", "duration": 4, "text": "الف"}), [shot(boxes, im)])
    low = [f for f in found if f["code"] == "low_contrast"]
    assert low and not [o for f in low for o in f["ops"] if o["path"].endswith("tokens/text")]


def test_a_reasoning_answer_with_only_the_closing_tag_is_stripped():
    """آزمون: استدلالِ بدونِ تگِ آغاز حذف می‌شود."""
    assert ollama.strip_reasoning('maybe {"a": 1} ... </think>\n{"a": 2}') == '{"a": 2}'
    assert ollama.strip_reasoning("<think>x</think> سلام") == "سلام"


def sideways_jpeg(w=600, h=300) -> io.BytesIO:
    """عکسِ گوشی: پیکسل‌ها افقی، EXIF می‌گوید عمودی است. / A phone photo: landscape pixels, EXIF says portrait."""
    im = Image.new("RGB", (w, h), "#336699")
    exif = im.getexif()
    exif[0x0112] = 6
    buf = io.BytesIO()
    im.save(buf, "JPEG", exif=exif.tobytes())
    buf.seek(0)
    buf.name = "phone.jpg"
    return buf


def test_an_uploaded_phone_photo_stands_upright_on_the_cover(api):
    """آزمون: عکسِ آپلودیِ کاور نمی‌خوابد."""
    from instai.assets.models import Asset
    from tests.test_identity import make_world

    page = make_world()[0]
    r = api.post("/api/covers/upload", {"page": page.pk, "kind": "background", "file": sideways_jpeg()}, format="multipart")
    assert r.status_code == 201, r.content
    a = Asset.objects.get(pk=r.json()["asset"]["id"])
    assert (a.width, a.height) == (300, 600)


def test_an_uploaded_character_reference_stands_upright(api):
    """آزمون: عکسِ مرجعِ شخصیت نمی‌خوابد."""
    from instai.assets.models import Asset
    from tests.test_identity import make_world

    page = make_world()[0]
    who = page.characters.first()
    data = base64.b64encode(sideways_jpeg().getvalue()).decode()
    r = api.post(f"/api/characters/{who.pk}/references/upload", {"data": data}, format="json")
    assert r.status_code in (200, 201), r.content
    a = Asset.objects.filter(path__startswith=f"characters/{who.pk}/").latest("pk")
    assert (a.width, a.height) == (300, 600)


def test_ace_step_finds_the_checkpoints_that_were_downloaded(tmp_path):
    """آزمون: ACE-Step چک‌پوینت‌های دانلودشده را می‌بیند و خودش دوباره دانلود نمی‌کند."""
    repo = tmp_path / "vendor" / "ACE-Step-1.5" / "acestep"
    repo.mkdir(parents=True)
    (repo / "__init__.py").write_text("", encoding="utf-8")
    (repo / "api_server.py").write_text(
        "import os, sys\n"
        "def main():\n"
        "    here = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'checkpoints')\n"
        "    print('SEEN', os.path.isfile(os.path.join(here, 'vae', 'diffusion_pytorch_model.safetensors')))\n", encoding="utf-8")
    ck = tmp_path / "models" / "acestep" / "checkpoints"
    for part, name in (("acestep-v15-turbo", "model.safetensors"), ("vae", "diffusion_pytorch_model.safetensors"), ("Qwen3-Embedding-0.6B", "model.safetensors")):
        (ck / part).mkdir(parents=True)
        (ck / part / name).write_bytes(b"x")
    server = [sys.executable, str(ROOT / "instai" / "voice_servers" / "acestep_server.py"), "--home", str(tmp_path)]
    env = {k: v for k, v in os.environ.items() if not k.startswith("ACESTEP")}
    r = subprocess.run(server, capture_output=True, text=True, timeout=120, env=env)
    assert r.returncode == 0 and "SEEN True" in r.stdout, r.stdout + r.stderr
    (ck / "vae" / "diffusion_pytorch_model.safetensors").unlink()
    r = subprocess.run(server, capture_output=True, text=True, timeout=120, env=env)
    assert r.returncode == 3 and "missing" in r.stdout, r.stdout + r.stderr


def test_the_kicker_label_is_never_cut_by_the_upper_edge(monkeypatch):
    """برچسبِ بالای تامنیل بالاتر از لبهٔ تصویر گذاشته نمی‌شود (قالب‌های پهن)."""
    from instai.covers.engine import formats, primitives, render, styles

    real, cut = primitives.Composer.add, []

    def add(self, name, kind, img, xy=(0, 0), **kw):
        """جای برچسبِ بالا را ثبت می‌کند."""
        if name == "kicker label" and xy[1] < 0:
            cut.append(round(xy[1]))
        return real(self, name, kind, img, xy, **kw)

    monkeypatch.setattr(primitives.Composer, "add", add)
    content = {"title": "کیکِ خانگیِ تازه", "subtitle": "سفارش بده", "kicker": "پیشنهادِ ویژهٔ امروز"}
    for style in ("character_face", "question_hook", "episode_card"):
        for fmt in ("youtube", "aparat", "telegram"):
            assert fmt in formats.FORMATS
            render.render(render.clean_spec({"format": fmt, "style": style, "content": content}, styles.STYLES), render.Inputs())
            assert cut == [], f"{style} {fmt}"
