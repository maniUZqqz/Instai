"""handlerِ `bench.run`: بنچمارکِ فاز ۰ (core/benchmark.py) را به‌عنوان کارِ صف اجرا می‌کند (منبع cpu چون خودش GPU را قفل می‌کند، مهلت ۴ ساعت)."""
from __future__ import annotations

from instai.jobs.registry import handler


@handler("bench.run", resource="cpu", timeout=4 * 3600)
def run(ctx):
    """`BenchmarkRun` ِ داده‌شده در payload را با `benchmark.run_benchmark` اجرا می‌کند و نتیجه را برمی‌گرداند."""
    from instai.core import benchmark
    from instai.core.models import BenchmarkRun

    return benchmark.run_benchmark(ctx, BenchmarkRun.objects.get(pk=ctx.payload["run_id"]))
