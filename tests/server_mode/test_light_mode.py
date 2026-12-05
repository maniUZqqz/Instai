"""آزمون‌های «حالتِ سبک»: هر کارِ سازنده با ۵۰۳ و جملهٔ «این بخش روی کامپیوترِ گرافیکی اجرا می‌شود» رد می‌شود، هیچ ارائه‌دهندهٔ جعلی/راه‌دوری کار نمی‌کند،
و دیدن/ویرایشِ داده‌ها (صفحه‌ها، فهرست‌ها) سالم می‌ماند. فقط در حالتِ سرور اجرا می‌شود.

Light mode: generation is refused with the Persian sentence, no provider answers, plain data work keeps working."""
from __future__ import annotations

import json

import pytest

PHRASE = "این بخش روی کامپیوترِ گرافیکی اجرا می‌شود"


def test_mode_endpoint_says_light_and_carries_both_texts(web):
    """`/api/system/mode` می‌گوید حالتِ سبک و بخشِ مدیریتِ بازدید روشن است و متنِ فارسی و انگلیسی را می‌دهد."""
    j = web.get("/api/system/mode").json()
    assert j["light"] is True and j["insight"] is True
    assert PHRASE in j["message_fa"] and "graphics computer" in j["message_en"]
    assert "حالتِ سبک" in j["banner_fa"]


def test_health_reports_light_mode(web):
    """سلامتِ سرور هم `light_mode` را نشان می‌دهد (برای پایش)."""
    j = web.get("/api/health").json()
    assert j["light_mode"] is True and j["workers"] == 0


def test_enqueue_is_refused_with_the_persian_sentence():
    """`queue.enqueue` در حالتِ سبک خطای `gpu_pc_only` می‌دهد و هیچ کاری در صف نمی‌ماند."""
    from instai.core.errors import DomainError
    from instai.jobs import queue
    from instai.jobs.models import Job

    with pytest.raises(DomainError) as e:
        queue.enqueue("test.noop", {})
    assert e.value.code == "gpu_pc_only" and e.value.status_code == 503 and PHRASE in str(e.value.detail)
    assert Job.objects.count() == 0


def test_a_generating_api_call_answers_503_in_persian(web):
    """کارِ سازنده از طریقِ API (بنچمارک) ⇒ ۵۰۳ با ساختارِ استانداردِ خطا و همان جمله؛ و انگلیسی وقتی رابط انگلیسی است."""
    r = web.post("/api/system/benchmark", data=json.dumps({}), content_type="application/json")
    assert r.status_code == 503
    err = r.json()["error"]
    assert err["code"] == "gpu_pc_only" and PHRASE in err["message"]
    r = web.post("/api/system/benchmark", data=json.dumps({}), content_type="application/json", HTTP_X_LANG="en")
    assert r.status_code == 503 and "graphics computer" in r.json()["error"]["message"]


def test_idea_generation_is_refused_too(web):
    """تولیدِ ایده با مدل هم رد می‌شود (نه ساختگی، نه راه‌دور)."""
    r = web.post("/api/ideas/generate", data=json.dumps({"category": "mystery", "count": 3}), content_type="application/json")
    assert r.status_code == 503 and r.json()["error"]["code"] == "gpu_pc_only"


def test_no_text_provider_answers():
    """`get_text_provider` در حالتِ سبک خطا می‌دهد و فهرستِ ارائه‌دهنده‌ها بدونِ پرسیدنِ هیچ سرویسی «در دسترس نیست» می‌گوید."""
    from instai.core.errors import DomainError
    from instai.providers import registry

    with pytest.raises(DomainError):
        registry.get_text_provider()
    with pytest.raises(DomainError):
        registry.get_text_provider("fake")
    rows = registry.describe_text_providers()
    assert rows and all(r["ok"] is False and r["active"] is False and PHRASE in r["detail"] for r in rows)


def test_plain_data_still_works(web):
    """ساختن و خواندنِ صفحهٔ محتوایی (داده، نه تولید) در حالتِ سبک آزاد است."""
    r = web.post("/api/pages", data=json.dumps({"name": "صفحهٔ آزمون", "format": "recurring_character", "languages": ["fa"]}),
                 content_type="application/json")
    assert r.status_code == 201, r.content
    pk = r.json()["id"]
    assert any(p["id"] == pk for p in web.get("/api/pages").json())


def test_the_page_carries_the_banner_script(web):
    """صفحهٔ HTMLِ رابط اسکریپتِ نوارِ حالتِ سبک را دارد و فایلِ آن از `/static/light/banner.js` سرو می‌شود."""
    html = web.get("/").content.decode("utf-8")
    assert '/static/light/banner.js' in html
    js = web.get("/static/light/banner.js")
    assert js.status_code == 200
    body = b"".join(js.streaming_content) if getattr(js, "streaming", False) else js.content
    assert b"gpu_pc_only" in body and "کامپیوترِ گرافیکی".encode() in body


def test_the_worker_sentence_marker_still_matches_the_ui_text():
    """نوار فقط جمله‌های شناخته‌شدهٔ رابط را عوض می‌کند (`RULES` در banner.js)؛ این آزمون می‌سنجد که متنِ هر قاعده دقیقاً همان متنِ رابط
    (`dash.worker_down`، `mon.worker_down`، `rm.setup.auto` در frontend/src/i18n) است؛ اگر کسی متنِ رابط را عوض کند می‌شکند تا نوار بی‌صدا از کار نیفتد.
    متنِ جایگزینِ جملهٔ کارگر از `/api/system/mode` می‌آید."""
    import re
    from pathlib import Path

    from django.conf import settings

    base = Path(settings.BASE_DIR)
    i18n = base / "frontend" / "src" / "i18n"
    fa = (i18n / "fa.ts").read_text(encoding="utf-8") + (i18n / "packs" / "remotion.ts").read_text(encoding="utf-8")
    js = (base / "instai" / "static" / "light" / "banner.js").read_text(encoding="utf-8")
    rules = re.findall(r"\{ fa: '([^']+)', en: '([^']+)', exact: (true|false)", js)
    assert len(rules) == 2
    for fa_text, en_text, _ in rules:
        assert fa_text in fa, fa_text
        assert "START.bat" in fa_text and "START.bat" in en_text
    for key in ("dash.worker_down", "mon.worker_down"):
        line = re.search(r"'" + re.escape(key) + r"':\s*'([^']*)'", fa)
        assert line and line.group(1) == rules[0][0], key
    assert "WORKER_MARK" not in js, "the old blanket replacement of every text that mentions START.bat must not come back"
    from instai.core import lightmode

    p = lightmode.mode_payload()
    assert "START.bat" not in p["worker_fa"] and PHRASE in p["worker_fa"] and "graphics computer" in p["worker_en"]


def test_the_banner_replaces_only_the_known_sentences_in_a_fake_browser():
    """banner.js زیرِ Node با یک DOM ساختگی: جملهٔ کارگر و توضیحِ Remotion عوض می‌شوند، یک خطِ «چه چیزی تازه است» و پیامِ خطای شبکه که «START.bat» دارند دست نمی‌خورند."""
    import json
    import shutil
    import subprocess
    from pathlib import Path

    import pytest

    if shutil.which("node") is None:
        pytest.skip("node is not installed")
    harness = Path(__file__).parent / "banner_harness.js"
    banner = Path(__file__).resolve().parents[2] / "instai" / "static" / "light" / "banner.js"
    worker = "کارگر اجرا نیست؛ START.bat را اجرا کنید. تا آن موقع هیچ کاری پیش نمی‌رود."
    changelog = "روی رایانهٔ مالک (`START.bat`) هیچ‌چیز عوض نشده است."
    network = "ارتباط با برنامه برقرار نشد. مطمئن شوید InstAI در حال اجراست (START.bat) و دوباره امتحان کنید."
    remotion = "نصب خودکار با هر بار START.bat شروع می‌شود (روشن). چیزی لازم نیست دستی نصب کنید؛ اینجا فقط پیشرفتش را می‌بینید."
    out = subprocess.run(["node", str(harness), str(banner), json.dumps({"nodes": [worker, changelog, network, remotion, "متنِ بی‌ربط"]})],
                         capture_output=True, text=True, timeout=60, encoding="utf-8")
    assert out.returncode == 0, out.stderr
    got = json.loads(out.stdout)
    assert got[0].startswith("حالتِ سبکِ سرور: اینجا کارگر اجرا نمی")
    assert got[1] == changelog and got[2] == network and got[4] == "متنِ بی‌ربط"
    assert got[3].startswith("حالتِ سبکِ سرور: ساختِ ویدئو با Remotion")
    en = subprocess.run(["node", str(harness), str(banner), json.dumps({"lang": "en", "nodes": [
        "The worker is not running; start START.bat. Nothing progresses until then.", "Cannot reach InstAI. Make sure it is running (START.bat) and try again."]})],
                        capture_output=True, text=True, timeout=60, encoding="utf-8")
    got_en = json.loads(en.stdout)
    assert got_en[0].startswith("Light server mode: no worker runs here") and got_en[1].startswith("Cannot reach InstAI")
