"""ثبتِ همهٔ handlerهای کار: با import شدنِ این بسته هر ماژولِ داخلش (bench، story، prod، publish، ...) handlerهای خود را در `jobs/registry.py` ثبت می‌کند. برای نوعِ کارِ تازه یک ماژول اینجا بسازید و در `registry.load_handlers` بیاورید.

Importing this package registers every job handler."""
from instai.ops import pcselftest  # noqa: F401 - the automatic self-test of this PC (system.selftest)
from . import bench, downloads, ideas, models_test, phase3, prod, publish, remotion, revoice, story, studio, styles  # noqa: F401
