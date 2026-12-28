"""شتاب‌دهندهٔ درستِ Wan 2.2 در InstAI: روی رایانه‌ای که فایلش هست خودکار، روی بقیه بی‌تغییر."""
from instai.providers.comfy import wan_speed as W
from instai.providers.comfy.workflows import adapt_graph, get_workflow


def _info(loras):
    """پاسخِ کوتاه‌شدهٔ object_info."""
    return {"LoraLoaderModelOnly": {"input": {"required": {"lora_name": [loras]}}}}


def test_every_plain_wan_workflow_is_upgraded():
    """هر دو گرافِ Wan ساده (تصویر به ویدیو، قابِ اول و آخر) شناخته می‌شوند."""
    import json
    for wid in ("wan22_i2v_a14b_fp8", "wan22_flf_a14b_fp8"):
        raw = json.loads(get_workflow(wid).template_file().read_text(encoding="utf-8")) if callable(getattr(get_workflow(wid), "template_file", None)) else \
            json.loads(get_workflow(wid).template_file.read_text(encoding="utf-8"))
        graph = raw.get("graph", raw)
        g = adapt_graph(json.loads(json.dumps(graph)), _info([W.HIGH, W.LOW, W.OLD]))
        names = [n["inputs"]["lora_name"] for n in g.values() if isinstance(n, dict) and n.get("class_type") == "LoraLoaderModelOnly"]
        assert sorted(names) == sorted([W.HIGH, W.LOW]), wid
        same = adapt_graph(json.loads(json.dumps(graph)), _info([W.OLD]))
        assert all(n["inputs"]["lora_name"] == W.OLD for n in same.values() if isinstance(n, dict) and n.get("class_type") == "LoraLoaderModelOnly")
