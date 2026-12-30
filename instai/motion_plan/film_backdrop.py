"""زمینهٔ کارت‌های عدد و متن از خودِ فیلم: قابِ محو و تیره‌شدهٔ نمای کنارِ کارت، نه یک زمینهٔ ساختگیِ جدا.

The background of a number / text card taken from the film itself.

Between drawn shots a card on a plain grey sheet with rays looked like a slide from another video (the «training news» film, 1405/10/09). In a film whose
shots are pictures, the card now stands in front of the neighbouring shot, out of focus and dark, with light text: the viewer never leaves the place.
A style whose cards ARE its world (chalkboard, flat graphics, handmade paper, stick figures) keeps its own page.

  frame_of(shot, ep)   - the keyframe a card borrows (the shot before it, else the one after it); None = the style's own page
  soft(path)           - (data URI of the soft dark picture, its average colour)
  kit_for(shot, ep)    - the style kit of the card: the episode's, with `backdrop_image` and a palette that reads on it
  mark(shot, ep)       - what the clip's hash must know about it ("" when nothing is borrowed, so older clips stay valid)
"""
from __future__ import annotations

import base64
import io
import logging
from pathlib import Path

log = logging.getLogger("instai.motion_plan")
#: خانواده‌های سبکی که نماهایشان تصویرند (نقاشی یا عکس)؛ بقیه صفحهٔ خودشان را دارند
FAMILIES = ("live_like", "anime", "illustration", "cg_3d")
#: سازنده‌هایی که عکسشان قابِ فیلم نیست: جانشینِ حالتِ آزمایشی و آدمکِ خطی
NOT_FILM = ("placeholder", "stick")
SIDE = 960            # بلندترین ضلعِ عکسِ محو؛ جزئیات ندارد، بزرگ‌ترش فقط فایل را سنگین می‌کند
CONTRAST = 6.0        # کمترین کنتراستِ متنِ سفید با روشن‌ترین جای زمینه (WCAG برای متنِ ریز ۴٫۵ می‌خواهد)
COLOUR = 1.7          # زنده کردنِ رنگ پیش از تیره کردن
REV = "film1"


def _luminance(rgb) -> float:
    """روشناییِ نسبیِ یک رنگ (WCAG). ورودی: سه عددِ ۰ تا ۲۵۵؛ خروجی: ۰ تا ۱."""
    lin = [(v / 255) / 12.92 if v / 255 <= 0.03928 else ((v / 255 + 0.055) / 1.055) ** 2.4 for v in rgb]
    return 0.2126 * lin[0] + 0.7152 * lin[1] + 0.0722 * lin[2]


def _hex(rgb) -> str:
    """سه عدد را به `#rrggbb` درمی‌آورد."""
    return "#%02X%02X%02X" % tuple(max(0, min(255, round(v))) for v in rgb)


def frame_of(shot, ep):
    """قابی که کارت پشتِ خودش می‌گذارد. ورودی: نمای کارت، قسمت؛ خروجی: Asset یا None.

    اول نماهای پیش از کارت (بیننده همان‌جا بوده)، بعد نماهای پس از آن؛ کارت‌های دیگر و عکس‌های جانشین حساب نیستند."""
    from instai.assets import storage as asset_storage
    from instai.production import pipeline
    from instai.story import services

    from .shots import TECHNIQUE

    film = services.all_shots(ep)
    at = next((i for i, s in enumerate(film) if s.pk == shot.pk), 0)
    for s in [*reversed(film[:at]), *film[at + 1:]]:
        if s.technique == TECHNIQUE:
            continue
        a = pipeline.current(s, "keyframe")
        if a is not None and str((a.provenance or {}).get("provider") or "") not in NOT_FILM and asset_storage.storage.exists(a.path):
            return a
    return None


def soft(path: Path) -> tuple[str, str]:
    """عکسِ محو و تیرهٔ یک قاب. ورودی: مسیرِ عکس؛ خروجی: (data URI، رنگِ میانگین).

    آن‌قدر تیره می‌شود که متنِ سفید روی روشن‌ترین جایش هم خوانا باشد؛ ته‌رنگِ خودِ صحنه می‌ماند."""
    from PIL import Image, ImageEnhance, ImageFilter, ImageStat

    with Image.open(path) as im:
        im = im.convert("RGB")
        im.thumbnail((SIDE, SIDE))
        im = im.filter(ImageFilter.GaussianBlur(max(im.size) / 42))
    im = ImageEnhance.Color(im).enhance(COLOUR)                             # تیره کردن رنگ را می‌میراند؛ پیش از آن زنده‌تر می‌شود
    limit = 1.05 / CONTRAST - 0.05
    probe = list(im.resize((48, 48)).getdata())                             # عکس محو است: چند نقطه برای یافتنِ روشن‌ترین جا بس است
    shade = 0.66
    while shade > 0.1 and max(_luminance([v * shade for v in px]) for px in probe) > limit:
        shade -= 0.03
    dark = im.point(lambda v: round(v * shade))
    buf = io.BytesIO()
    dark.save(buf, "JPEG", quality=88)
    return "data:image/jpeg;base64," + base64.b64encode(buf.getvalue()).decode("ascii"), _hex(ImageStat.Stat(dark).mean)


def _borrowed(shot, ep, kit: dict):
    """قابی که این کارت با این سبک قرض می‌گیرد، یا None."""
    return frame_of(shot, ep) if shot is not None and kit.get("family") in FAMILIES else None


def kit_for(shot, ep) -> dict:
    """کیتِ سبکِ کارت. ورودی: نما، قسمت؛ خروجی: کیتِ قسمت، با `backdrop_image` و رنگ‌های خوانا روی آن وقتی قابی هست."""
    from .shots import kit_of_episode

    kit = kit_of_episode(ep)
    a = _borrowed(shot, ep, kit)
    if a is None:
        return kit
    from instai.assets import storage as asset_storage

    try:
        uri, mean = soft(asset_storage.storage.path_for(a.path))
    except Exception:  # noqa: BLE001 - عکسِ خراب نباید کارت را بیندازد؛ صفحهٔ خودِ سبک می‌ماند
        log.warning("film backdrop: picture %s cannot be read", a.pk)
        return kit
    r, g, b = (int(mean[i:i + 2], 16) for i in (1, 3, 5))
    lift = lambda t: _hex([v + (255 - v) * t for v in (r, g, b)])                                     # noqa: E731
    palette = {**kit["palette"], "background": mean, "primary": lift(0.16), "shadow": _hex([v * 0.45 for v in (r, g, b)]), "highlight": "#FFFFFF"}
    return {**kit, "palette": palette, "backdrop_image": uri}


def mark(shot, ep, kit: dict) -> list:
    """بخشی از هشِ کلیپ که به قابِ قرضی بستگی دارد: [] وقتی قابی نیست (کلیپ‌های قبلی کهنه نمی‌شوند)."""
    a = _borrowed(shot, ep, kit)
    return [] if a is None else [REV, a.pk, a.input_hash]
