"""کیتِ آدمک چوبی: شخصیت‌های اصیلِ کشیده‌شده با کد (در هر ژست و صحنه و کلیپ دقیقاً یکسان)، ژست‌ها، پس‌زمینه‌ها، تصویرِ ثابت و کلیپ. `spec.py` هویتِ شخصیت، `parts.py` کشیدنِ قطعه‌ها، `poses.py` ژست‌ها و حرکت‌ها، `scenes.py` پس‌زمینه‌ها، `compose.py` ترکیب.

Stick-figure kit: original characters drawn by code (identical in every pose, scene and clip), poses, backgrounds, stills and clips."""
from . import parts, poses, scenes, spec  # noqa: F401
from .compose import SIZES, compose_still, model_sheet, render_clip, size_for  # noqa: F401
