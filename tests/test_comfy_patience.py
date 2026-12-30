"""صبرِ مشتریِ ComfyUI: یک پرسشِ بی‌جواب وسطِ ساخت کار را شکست‌خورده نمی‌کند، ولی ComfyUIِ مرده هم کار را تا ابد نگه نمی‌دارد."""
import pytest
import requests

from instai.providers.base import ProviderError
from instai.providers.comfy import client as mod

DONE = {"p1": {"status": {"status_str": "success", "completed": True}, "outputs": {"9": {"images": [{"filename": "a.png", "type": "output"}]}}}}


class Reply:
    """پاسخِ ساختگیِ HTTP."""

    def __init__(self, body):
        """پاسخِ ساختگیِ HTTP."""
        self.body, self.status_code = body, 200

    def raise_for_status(self):
        """پاسخِ سالم خطا نمی‌دهد."""
        return None

    def json(self):
        """بدنهٔ پاسخ."""
        return self.body


@pytest.fixture
def comfy(monkeypatch):
    """ComfyUIِ ساختگی با ساعتِ ساختگی: `script` پاسخ‌های پشتِ سرِ همِ /history است (استثنا = بی‌جواب)."""
    state = {"now": 1000.0, "script": [], "queue": {"queue_running": [], "queue_pending": []}, "posts": []}

    def get(url, timeout=None, **kw):
        """به‌جای شبکه، پاسخِ بعدیِ فهرست."""
        if url.endswith("/queue"):
            return Reply(state["queue"])
        step = state["script"].pop(0) if len(state["script"]) > 1 else state["script"][0]
        if isinstance(step, Exception):
            state["now"] += timeout
            raise step
        return Reply(step)

    monkeypatch.setattr(mod.requests, "get", get)
    monkeypatch.setattr(mod.requests, "post", lambda url, **kw: state["posts"].append((url.rsplit("/", 1)[1], kw.get("json"))) or Reply({}))
    monkeypatch.setattr(mod.time, "time", lambda: state["now"])
    monkeypatch.setattr(mod.time, "sleep", lambda s: state.__setitem__("now", state["now"] + s))
    return state


def test_a_silent_minute_while_a_model_loads_does_not_fail_the_clip(comfy):
    """آزمون: یک دقیقه سکوت هنگامِ بار شدنِ مدل کلیپ را خراب نمی‌کند."""
    comfy["script"] = [{}, requests.ReadTimeout(), requests.ReadTimeout(), requests.ReadTimeout(), DONE]
    files = mod.ComfyClient("http://x").wait("p1")
    assert [f.filename for f in files] == ["a.png"] and comfy["posts"] == []


def test_a_dead_comfyui_fails_after_a_while_and_leaves_nothing_in_the_queue(comfy):
    """آزمون: برنامهٔ مرده بعد از مدتی خطا می‌شود و چیزی در صفش نمی‌ماند."""
    comfy["script"] = [requests.ReadTimeout()]
    with pytest.raises(ProviderError) as e:
        mod.ComfyClient("http://x").wait("p1")
    assert e.value.retryable and mod.ComfyClient.SILENT_S < comfy["now"] - 1000 < mod.ComfyClient.SILENT_S + 30
    assert ("queue", {"delete": ["p1"]}) in comfy["posts"] and ("interrupt", {"prompt_id": "p1"}) in comfy["posts"]


def test_a_closed_comfyui_is_given_one_minute_only(comfy):
    """آزمون: برنامهٔ بسته فقط یک دقیقه فرصت دارد."""
    comfy["script"] = [requests.ConnectionError()]
    with pytest.raises(ProviderError):
        mod.ComfyClient("http://x").wait("p1")
    assert comfy["now"] - 1000 < mod.ComfyClient.GONE_S + 30


def test_a_restarted_comfyui_that_lost_the_job_says_so_at_once(comfy):
    """آزمون: برنامه‌ای که دوباره روشن شده و کار را گم کرده، همان لحظه گفته می‌شود."""
    comfy["script"] = [requests.ConnectionError(), {}]
    with pytest.raises(ProviderError, match="lost the job"):
        mod.ComfyClient("http://x").wait("p1")
    assert comfy["now"] - 1000 < 30


def test_a_job_still_in_the_queue_after_the_silence_is_waited_for(comfy):
    """آزمون: کاری که هنوز در صف است رها نمی‌شود."""
    comfy["script"] = [requests.ReadTimeout(), {}, {}, DONE]
    comfy["queue"] = {"queue_running": [[1, "p1", {}, {}, []]], "queue_pending": []}
    assert len(mod.ComfyClient("http://x").wait("p1")) == 1
