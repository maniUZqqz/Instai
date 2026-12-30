"""«حالتِ تولید» صفحه: هر حالت چند تنظیمِ موجود را با هم می‌گذارد (روش‌های ساختِ مجاز، اول پیش‌نمایش، و برای «شبانه» بازهٔ ساختِ شب).

The page's production mode. It is not a separate switch in the pipeline: choosing it writes settings that already act (which techniques the storyboard
may use, preview first, and for "overnight" the render window of automatic final builds). What the person changes by hand in the same save wins."""
from __future__ import annotations

from . import formats

DEFAULT = "balanced"
#: نماهایی که ساختشان روی کارتِ گرافیک بسیار طولانی است (کلیپِ مدلِ ویدیو و مجری)
HEAVY = ("wan_i2v", "wan_flf", "talking_video", "three_d", "action")
NIGHT = {"days": [], "start": "22:00", "end": "07:00"}


#: سبک‌های نقاشی‌شده؛ نبرد در آن‌ها با موتورِ اکشن ساخته می‌شود (``production/action_shots.py``)
DRAWN = ("anime", "illustration", "western_2d")


def techniques_of(page, series=None) -> list[str]:
    """روش‌هایی که استوری‌بوردِ این صفحه می‌تواند به کار ببرد: فهرستِ خودِ صفحه، به‌علاوهٔ «اکشن» وقتی سبکش نقاشی است و حالتِ تولیدش فقط پیش‌نمایش نیست (صفحه‌های قدیمی این روش را در فهرستشان ندارند)."""
    from instai.styles import library

    prod = page.profile("production")
    allowed = list(prod["allowed_techniques"])
    style = library.get_style(library.look_of(page, series).get("style_key") or "") or {}
    return allowed + ["action"] if "action" not in allowed and prod["preset"] != "preview" and style.get("family") in DRAWN else allowed


def settings_of(preset: str, fmt: str) -> dict:
    """تنظیم‌هایی که این حالت برای صفحه‌ای با این قالب می‌گذارد."""
    base = list(formats.get_format(fmt)["default_techniques"])
    if preset == "preview":
        techniques = [t for t in base if t not in HEAVY] or ["still_kenburns"]
    elif preset in ("quality", "overnight"):
        techniques = list(dict.fromkeys(base + ["wan_i2v", "wan_flf"]))
    else:
        techniques = base
    return {"allowed_techniques": techniques, "preview_default": True}


def on_change(page, data: dict) -> dict:
    """وقتی حالتِ تولیدِ صفحه عوض می‌شود، تنظیم‌های آن حالت را روی دادهٔ ذخیره‌شونده می‌گذارد؛ چیزی که همین بار دستی عوض شده دست نمی‌خورد."""
    old = page.profile("production")
    new = data.get("preset")
    if not new or new == old["preset"]:
        return data
    out = dict(data)
    for key, value in settings_of(new, page.format).items():
        if out.get(key, old[key]) == old[key]:
            out[key] = value
    night(page, new, old["preset"])
    return out


def night(page, preset: str, before: str = "") -> None:
    """«شبانه» بازهٔ ۲۲ تا ۷ را برای ساختِ خودکارِ نسخهٔ نهایی می‌گذارد (اگر صاحبِ صفحه بازهٔ خودش را ننوشته)؛ با ترکِ آن همان بازه برداشته می‌شود."""
    if preset != "overnight" and before != "overnight":
        return
    from instai.production.models import PageProductionConfig

    cfg, _ = PageProductionConfig.objects.get_or_create(page=page)
    if preset == "overnight" and not cfg.render_windows:
        cfg.render_windows = [dict(NIGHT)]
        cfg.save(update_fields=["render_windows"])
    elif preset != "overnight" and cfg.render_windows == [NIGHT]:
        cfg.render_windows = []
        cfg.save(update_fields=["render_windows"])
