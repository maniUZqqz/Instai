"""آزمونِ «ساعت همه‌جا درست است»: زمانی که سایت می‌فرستد همان لحظهٔ واقعی است، چه ساعتِ برنامه UTC باشد چه تهران.

A time in an API answer must be the same instant whatever TIME_ZONE is: the web site runs on Tehran time, a GPU PC on UTC.
"""
from __future__ import annotations

import json
from datetime import datetime, timedelta

import pytest
from django.utils import timezone
from rest_framework.renderers import JSONRenderer

from instai.jobs.api import JobSerializer
from instai.jobs.models import Job

pytestmark = pytest.mark.django_db


@pytest.mark.parametrize("zone", ["UTC", "Asia/Tehran"])
def test_a_job_says_the_real_moment(zone):
    """زمانِ ساخته شدنِ کار در پاسخ، همان لحظهٔ ذخیره‌شده است."""
    job = Job.objects.create(kind="system.selftest")
    with timezone.override(zone):
        sent = json.loads(JSONRenderer().render(JobSerializer(job).data))["created_at"]
    read = datetime.fromisoformat(sent.replace("Z", "+00:00"))
    assert abs(read - job.created_at) < timedelta(seconds=1), sent
