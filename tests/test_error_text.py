"""هیچ خطای انگلیسی بدون سطرِ فارسی به کاربر نمی‌رسد."""
import pytest

from instai.core.error_text import friendly
from instai.jobs.models import Job


@pytest.mark.parametrize("text,code", [("story.script: the model did not return valid output", "llm_invalid_output"), ("TypeError: x\nTraceback ...", "crash"),
                                       ("The worker failed and this PC cannot do the task itself.", "worker_failed"), ("something odd", ""), ("No PC can run this task (missing: x)", "not_ready")])
def test_an_english_error_gets_a_persian_first_line_and_keeps_the_detail(text, code):
    out = friendly(text, code)
    first, rest = out.split("\n", 1)
    assert any("؀" <= c <= "ۿ" for c in first) and rest == text
    assert friendly(out, code) == out


def test_a_persian_error_and_an_empty_one_are_left_alone():
    assert friendly("کار نشد\nENOENT") == "کار نشد\nENOENT" and friendly("") == ""


@pytest.mark.django_db
def test_the_job_answer_carries_the_persian_line(api):
    job = Job.objects.create(kind="story.script", title="t", status=Job.FAILED, error="boom", error_code="crash")
    got = api.get(f"/api/jobs/{job.pk}").json()
    assert got["error"].endswith("\nboom") and got["error"] != "boom"
