"""پستِ چندعکسی (کاروسل) و پستِ متن‌دار از یک قسمت: متنِ هر برگ، کشیدنِ برگ‌ها و ثبتشان. فراخوان: `publishing/api.py` و کارِ `publish.carousel`.

A carousel post made from an episode: a cover, one card per idea of the narration and a closing card, drawn in the page's own colours. Every card can be edited, moved or
removed before it is drawn. Two looks: `photo` (the shot's picture with the text on it) and `text` (only words on the page's colours). Nothing here posts anything."""
from __future__ import annotations

import io
import logging
import re
import shutil
import tempfile
import zipfile
from pathlib import Path

from django.conf import settings
from PIL import Image

from instai.assets import storage as asset_storage
from instai.assets.models import Asset
from instai.core.errors import DomainError
from instai.core.fa_digits import fa_digits
from instai.covers.engine import palette as pal
from instai.covers.engine import primitives as P
from instai.covers.engine import typo

from .models import Carousel

log = logging.getLogger("instai.carousel")

#: اندازهٔ برگ برای شبکه‌ها (اینستاگرام همهٔ برگ‌ها را با نسبتِ برگِ اول می‌بُرد، پس همه یک اندازه‌اند)
SIZES = {"portrait": (1080, 1350), "square": (1080, 1080), "story": (1080, 1920)}
LOOKS = ("photo", "text")
KINDS = ("cover", "body", "end")
MAX_SLIDES, MIN_SLIDES = 10, 2          # سقفی که همهٔ شبکه‌ها می‌پذیرند
MAX_TEXT = 220                          # بیشتر از این روی یک برگ خوانده نمی‌شود
IDEAL_TEXT = 130
MAX_JPEG_KB = 7500

_SENTENCE = re.compile(r"(?<=[.!?؟…])\s+")


# ---------------------------------------------------------------------------------------------------------------------------- متنِ برگ‌ها

def _sentences(text: str) -> list[str]:
    """متن را به جمله می‌شکند (بی خط و فاصلهٔ اضافه)."""
    return [s.strip() for s in _SENTENCE.split(re.sub(r"\s+", " ", str(text or "")).strip()) if s.strip()]


def fit_text(text: str, limit: int = IDEAL_TEXT) -> str:
    """جمله‌های کاملِ اولِ متن که در `limit` نویسه جا می‌شوند؛ هیچ جمله‌ای وسطش بریده نمی‌شود (جملهٔ اولِ خیلی بلند همان‌طور کامل می‌ماند)."""
    out = ""
    for s in _sentences(text):
        if out and len(out) + 1 + len(s) > limit:
            break
        out = f"{out} {s}".strip()
    return out


def _picture(shot) -> Asset | None:
    """عکسِ جاریِ یک نما، اگر فایلش هست."""
    a = Asset.objects.filter(shot=shot, role="keyframe", is_current=True).order_by("-version").first()
    return a if a and asset_storage.storage.exists(a.path) else None


def _handle(page) -> str:
    """شناسهٔ صفحه در شبکه (اگر مالک نوشته باشد)، با یک @ در اولش."""
    for t in page.targets.all():
        if t.enabled and t.handle.strip():
            return "@" + t.handle.strip().lstrip("@")
    return ""


def _closing(page, lang: str) -> str:
    """متنِ برگِ آخر: دعوتِ خودِ کانال (از هویتِ کانال) وگرنه یک دعوتِ ساده که ادعایی ندارد."""
    from instai.chanid import service as identity

    d = identity.data_of(page) or {}
    own = str((d.get("cta") or {}).get("text") or "").strip()
    if own and typo.is_rtl(own) == (lang == "fa"):
        return own[:MAX_TEXT]
    return "ذخیره کن که دمِ دستت باشد، و برای کسی که لازمش دارد بفرست." if lang == "fa" else "Save it for later, and send it to someone who needs it."


def language_of(page) -> str:
    """زبانِ برگ‌ها: زبانِ اولِ صفحه."""
    from instai.covers import service as covers

    return covers.language_of(page)


def _groups(shots: list, room: int) -> list[list]:
    """نماهای روایت‌دار را به حداکثر `room` دستهٔ پشتِ‌سرِهم می‌کند: اول کوتاه‌ترین همسایه‌ها با هم می‌روند تا هیچ حرفی از قسمت جا نماند."""
    groups = [[s] for s in shots]
    size = lambda g: sum(len(s.narration.strip()) for s in g)          # noqa: E731
    while len(groups) > room:
        i = min(range(len(groups) - 1), key=lambda k: size(groups[k]) + size(groups[k + 1]))
        groups[i:i + 2] = [groups[i] + groups[i + 1]]
    return groups


def default_slides(ep) -> list[dict]:
    """برگ‌های پیشنهادی از خودِ قسمت: جلد (عنوان)، یک برگ برای هر حرفِ روایت، و برگِ آخر (دعوت)."""
    from instai.story import services

    page = ep.series.page
    shots = services.all_shots(ep)
    told = [s for s in shots if s.narration.strip()]
    front = next((s for s in reversed(shots) if _picture(s)), None)          # عکسِ نمای آخر، تا جلد و برگِ بعدی یک عکس نباشند
    out = [{"kind": "cover", "text": ep.title.strip() or ep.series.title, "shot": front.pk if front else None}]
    for g in _groups(told, MAX_SLIDES - 2):
        shot = next((s for s in g if _picture(s)), g[0])
        text = fit_text(" ".join(s.narration.strip() for s in g), IDEAL_TEXT if len(g) == 1 else MAX_TEXT)
        if text:
            out.append({"kind": "body", "text": text[:MAX_TEXT * 2], "shot": shot.pk})
    out.append({"kind": "end", "text": _closing(page, language_of(page)), "shot": None})
    return out


def default_spec(ep) -> dict:
    """طرحِ پیشنهادی: اگر بیشترِ برگ‌ها عکس دارند «عکس‌دار»، وگرنه «فقط متن»."""
    slides = default_slides(ep)
    body = [s for s in slides if s["kind"] != "end"]
    pictured = sum(1 for s in body if s["shot"] and _picture_by_id(ep, s["shot"]))
    return {"size": "portrait", "look": "photo" if body and pictured * 2 >= len(body) else "text", "slides": slides}


def _picture_by_id(ep, shot_id) -> Asset | None:
    """عکسِ نمای `shot_id` فقط اگر آن نما مالِ همین قسمت است."""
    from instai.story.models import Shot

    s = Shot.objects.filter(pk=shot_id, scene__episode=ep).first() if shot_id else None
    return _picture(s) if s else None


def clean_spec(ep, raw) -> dict:
    """طرحِ رسیده از صفحه را می‌پالاید؛ خطا با جملهٔ روشنِ فارسی (تعدادِ برگ، متنِ خالی، متنِ خیلی بلند)."""
    raw = raw if isinstance(raw, dict) else {}
    slides_in = raw.get("slides") if isinstance(raw.get("slides"), list) else default_slides(ep)
    if not MIN_SLIDES <= len(slides_in) <= MAX_SLIDES:
        raise DomainError("carousel_count", f"پستِ چندعکسی باید از {fa_digits(MIN_SLIDES)} تا {fa_digits(MAX_SLIDES)} برگ داشته باشد.", http_status=400,
                          message_en=f"A carousel needs {MIN_SLIDES} to {MAX_SLIDES} cards.")
    from instai.story.models import Shot

    own = set(Shot.objects.filter(scene__episode=ep).values_list("pk", flat=True))
    slides = []
    for i, s in enumerate(slides_in, 1):
        s = s if isinstance(s, dict) else {}
        text = typo.clean(s.get("text")).strip()
        if not text:
            raise DomainError("carousel_empty", f"برگِ {fa_digits(i)} متن ندارد. متنش را بنویسید یا برگ را حذف کنید.", http_status=400, message_en=f"Card {i} has no text.")
        if len(text) > MAX_TEXT * 2:
            raise DomainError("carousel_long", f"متنِ برگِ {fa_digits(i)} برای یک عکس خیلی بلند است.", http_status=400, message_en=f"The text of card {i} is too long for one picture.")
        shot = s.get("shot") if s.get("shot") in own else None
        slides.append({"kind": s.get("kind") if s.get("kind") in KINDS else "body", "text": text, "shot": shot})
    return {"size": raw.get("size") if raw.get("size") in SIZES else "portrait", "look": raw.get("look") if raw.get("look") in LOOKS else "photo", "slides": slides}


# ---------------------------------------------------------------------------------------------------------------------------- کشیدن

def _palette(page, series) -> pal.Palette:
    """رنگ‌های برگ از پالتِ خودِ سریال یا صفحه."""
    from instai.covers import service as covers

    return pal.from_theme(covers.look_of(page, series)["palette"], "vivid")


def _paste(base: Image.Image, img: Image.Image, xy: tuple[int, int]) -> Image.Image:
    """یک لایهٔ RGBA را روی برگ می‌گذارد (بیرون‌زده از لبه هم اشکالی ندارد)."""
    layer = Image.new("RGBA", base.size, (0, 0, 0, 0))
    layer.paste(img, xy)
    return Image.alpha_composite(base, layer)


def _text(base: Image.Image, text: str, rect: tuple[float, float, float, float], style: typo.TextStyle, *, lines: int, max_px: int, min_px: int, ax: str, ay: str
          ) -> tuple[Image.Image, tuple[int, int, int, int] | None]:
    """متن را در کادر می‌نویسد؛ `(برگ، کادرِ واقعیِ متن)`."""
    x0, y0, x1, y1 = rect
    block = typo.render_text(text, x1 - x0, y1 - y0, style, max_lines=lines, min_px=min_px, max_px=max_px)
    if block is None:
        return base, None
    x, y = typo.place(block, rect, ax, ay)
    nx, ny = x + block.origin[0], y + block.origin[1]
    return _paste(base, block.img, (x, y)), (nx, ny, nx + block.nominal[0], ny + block.nominal[1])


def _bar(base: Image.Image, rect: tuple[float, float, float, float], color: str) -> Image.Image:
    """یک نوارِ گردِ رنگی (نشانِ برند کنارِ متن)."""
    x0, y0, x1, y1 = (int(v) for v in rect)
    size = (max(2, x1 - x0), max(2, y1 - y0))
    return _paste(base, P.solid(size, color, P.rounded_mask(size, min(size) / 2)), (x0, y0))


def _scrim(size: tuple[int, int], color: str, top: float) -> Image.Image:
    """سایهٔ نرمِ پایینِ عکس تا متنِ سفید روی هر عکسی خوانا بماند؛ از `top` (سهمِ ارتفاع) شروع می‌شود."""
    import numpy as np

    w, h = size
    y = np.linspace(0, 1, h, dtype=np.float32)[:, None]
    a = np.clip((y - top) / max(0.01, 0.92 - top), 0, 1) ** 0.75 * 0.9
    out = np.zeros((h, w, 4), dtype=np.uint8)
    out[..., :3] = P.rgb(color)
    out[..., 3] = (np.repeat(a, w, axis=1) * 255).astype(np.uint8)
    return Image.fromarray(out)


def draw_slide(slide: dict, i: int, n: int, *, size: tuple[int, int], look: str, colors: pal.Palette, picture: Image.Image | None = None, handle: str = "", series: str = "",
               rtl: bool = True) -> Image.Image:
    """یک برگ را می‌کشد. نمای «عکس‌دار» عکس را تمامِ برگ می‌گذارد و متن را پایین؛ «فقط متن» و برگِ آخر روی رنگِ برند است. برگی که عکس ندارد خودش متنی می‌شود."""
    w, h = size
    m = int(w * 0.085)
    kind = slide["kind"]
    start = "right" if rtl else "left"
    photo = look == "photo" and picture is not None and kind != "end"
    ground = colors.bg1
    if photo:
        base = P.cover(picture.convert("RGB"), size, (0.5, 0.1)).convert("RGBA")          # سرِ آدم نزدیکِ بالای عکسِ ایستاده است؛ بُرش از پایین
        base = Image.alpha_composite(base, _scrim(size, "#05070d", 0.34 if kind == "cover" else 0.42))
        ink, ground = "#ffffff", "#10131c"
    else:
        base = P.gradient(size, [(0.0, colors.bg1), (1.0, P.lerp_hex(colors.bg1, colors.bg2, 0.55))], 62).convert("RGBA")
        base = Image.alpha_composite(base, P.glow_blob(size, (w * (0.12 if rtl else 0.88), h * 0.1), w * 0.75, colors.accent2, 0.22))
        ink = pal.on(colors.bg1)
    accent = pal.ensure_contrast(colors.accent, ground, 3.0)
    shadow = (0.0, 0.04, 0.12, "#000000", 0.6) if photo else None
    # بالای برگ: نامِ سریال یا شناسهٔ صفحه، و شمارهٔ برگ
    small = int(w * 0.03)
    tag = series if kind == "cover" else handle
    if tag:
        cap = typo.label(tag, small, font_key="vazirmatn", weight=700, fill=pal.on(accent) if kind == "cover" else ink, bg=accent if kind == "cover" else P.lerp_hex(ground, ink, 0.18),
                         shadow=False)
        if cap is not None:
            base = _paste(base, cap, ((w - m - cap.width) if rtl else m, int(m * 0.8)))
    if n > 1 and kind != "cover":
        num = f"{i}/{n}"
        cap = typo.label(fa_digits(num) if rtl else num, small, font_key="vazirmatn", weight=700, fill=ink, bg=P.lerp_hex(ground, ink, 0.18), shadow=False)
        if cap is not None:
            base = _paste(base, cap, (m if rtl else w - m - cap.width, int(m * 0.8)))
    foot = h - m - (int(w * 0.075) if kind == "cover" and n > 1 else 0)
    if kind == "cover":
        style = typo.TextStyle(fill=ink, hl=accent, auto_hl=False, align=start, font_key="lalezar" if rtl else "vazirmatn", weight=900, line_gap=1.08, shadow=shadow)
        rect = (m, h * (0.5 if photo else 0.24), w - m, foot)
        base, _ = _text(base, slide["text"], rect, style, lines=4, max_px=int(w * (0.125 if photo else 0.15)), min_px=int(w * 0.05), ax=start, ay="bottom" if photo else "middle")
        if n > 1:                                                           # نشانهٔ «ورق بزن»: خطِ رنگی که به سمتِ برگِ بعد می‌رود
            cue = typo.label("ورق بزنید" if rtl else "Swipe", int(w * 0.034), font_key="vazirmatn", weight=800, fill=pal.on(accent), bg=accent, shadow=False)
            x = (w - m - cue.width) if rtl else m
            base = _paste(base, cue, (x, h - m - cue.height + int(w * 0.012)))
            y = h - m - cue.height / 2 + w * 0.012
            base = _bar(base, (m, y - 3, x - w * 0.02, y + 3) if rtl else (x + cue.width + w * 0.02, y - 3, w - m, y + 3), accent)
        return base.convert("RGB")
    long = len(slide["text"])
    style = typo.TextStyle(fill=ink, hl=accent, align=start if kind == "body" else "center", font_key="vazirmatn", weight=800, line_gap=1.32, shadow=shadow)
    steps = (0.074, 0.062, 0.05) if photo else (0.105, 0.082, 0.062)        # برگِ بی‌عکس جای بیشتری برای حرف دارد
    max_px = int(w * steps[0 if long < 60 else 1 if long < 130 else 2])
    if kind == "end":
        base, box = _text(base, slide["text"], (m, h * 0.24, w - m, h * 0.72), style, lines=7, max_px=int(w * 0.09), min_px=int(w * 0.034), ax="center", ay="middle")
        if box:
            base = _bar(base, (w / 2 - w * 0.06, box[1] - w * 0.075, w / 2 + w * 0.06, box[1] - w * 0.065), accent)
        if handle:
            cap = typo.label(handle, int(w * 0.042), font_key="vazirmatn", weight=800, fill=pal.on(accent), bg=accent, shadow=False)
            base = _paste(base, cap, ((w - cap.width) // 2, int(h * 0.8)))
        return base.convert("RGB")
    gap = int(w * 0.035)                                                    # جای نوارِ رنگیِ کنارِ متن
    rect = (m, h * (0.5 if photo else 0.16), w - m - gap, foot) if rtl else (m + gap, h * (0.5 if photo else 0.16), w - m, foot)
    base, box = _text(base, slide["text"], rect, style, lines=8, max_px=max_px, min_px=int(w * 0.032), ax=start, ay="bottom" if photo else "middle")
    if box:
        x = w - m - 8 if rtl else m
        base = _bar(base, (x, box[1] + 6, x + 8, box[3] - 2), accent)
    return base.convert("RGB")


# ---------------------------------------------------------------------------------------------------------------------------- ساختن و ثبت

def get(ep) -> Carousel | None:
    """کاروسلِ ذخیره‌شدهٔ قسمت (یا None)."""
    return Carousel.objects.filter(episode=ep).first()


def save_spec(ep, raw) -> Carousel:
    """طرحِ پالایش‌شده را ذخیره می‌کند؛ عکس‌های قبلی می‌مانند و «کهنه» نشان داده می‌شوند."""
    row, _ = Carousel.objects.update_or_create(episode=ep, defaults={"spec": clean_spec(ep, raw)})
    return row


def input_hash(ep, spec: dict) -> str:
    """اثرِ انگشتِ همهٔ چیزهایی که برگ‌ها را می‌سازد (طرح، عکس‌ها، رنگ، شناسه)؛ عوض شدنش یعنی برگ‌ها کهنه‌اند."""
    import hashlib
    import json

    page = ep.series.page
    pics = [(a.sha256 if (a := _picture_by_id(ep, s["shot"])) else "") for s in spec["slides"]] if spec["look"] == "photo" else []
    raw = json.dumps([1, spec, pics, _palette(page, ep.series).public(), _handle(page), ep.series.title], ensure_ascii=False, sort_keys=True)
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def _open(asset: Asset | None) -> Image.Image | None:
    """عکسِ یک دارایی؛ فایلِ خراب یا خالی None است تا برگ متنی کشیده شود."""
    if asset is None:
        return None
    try:
        with Image.open(asset_storage.storage.path_for(asset.path)) as im:
            img = im.convert("RGB")
        return None if P.is_blank(img) else img
    except Exception as exc:  # noqa: BLE001 - یک عکسِ خراب نباید کلِ پست را بیندازد
        log.warning("carousel picture %s: %s", asset.pk, exc)
        return None


def _jpeg(img: Image.Image) -> bytes:
    """JPEG زیرِ سقفِ حجمِ شبکه‌ها."""
    from instai.covers.engine import render as R

    return R.to_jpeg_bytes(img, 92, MAX_JPEG_KB)


def render(ep, ctx=None) -> dict:
    """همهٔ برگ‌ها را می‌کشد و به‌ترتیب ثبت می‌کند. برگشتی: `{slides, without_picture}`؛ برگِ بی‌عکس متنی می‌شود و شماره‌اش گفته می‌شود."""
    row = get(ep) or save_spec(ep, default_spec(ep))
    spec = clean_spec(ep, row.spec)
    page = ep.series.page
    size, colors, lang = SIZES[spec["size"]], _palette(page, ep.series), language_of(page)
    handle, n = _handle(page), len(spec["slides"])
    mark = input_hash(ep, spec)
    ids, bare = [], []
    tmp = Path(tempfile.mkdtemp(prefix="car-", dir=settings.MEDIA_ROOT))
    try:
        for i, s in enumerate(spec["slides"], 1):
            if ctx is not None:
                ctx.check()
                ctx.progress((i - 1) / n, f"card {i}/{n}")
            pic = _open(_picture_by_id(ep, s["shot"])) if spec["look"] == "photo" and s["kind"] != "end" else None
            if spec["look"] == "photo" and s["kind"] != "end" and pic is None:
                bare.append(i)
            img = draw_slide(s, i, n, size=size, look=spec["look"], colors=colors, picture=pic, handle=handle, series=ep.series.title, rtl=lang == "fa")
            f = tmp / f"{i:02d}.jpg"
            f.write_bytes(_jpeg(img))
            a = asset_storage.register(f, f"episodes/{ep.pk}/carousel/{mark[:10]}-{i:02d}.jpg", kind="image", role="other", page=page,
                                       provenance={"tool": "instai.carousel", "episode": ep.pk, "slide": i, "look": spec["look"], "text": s["text"]})
            ids.append(a.pk)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    Carousel.objects.filter(pk=row.pk).update(spec=spec, slides=ids, made_hash=mark)
    return {"slides": len(ids), "without_picture": bare}


def made(row: Carousel | None) -> list[Asset]:
    """برگ‌های ساخته‌شده به‌ترتیب؛ اگر فایلِ یکی نیست هیچ‌کدام (پستِ ناقص بدتر از پستِ نساخته است)."""
    if row is None or not row.slides:
        return []
    by = {a.pk: a for a in Asset.objects.filter(pk__in=row.slides)}
    out = [by[k] for k in row.slides if k in by and asset_storage.storage.exists(by[k].path)]
    return out if len(out) == len(row.slides) else []


def fresh(ep, row: Carousel | None) -> bool:
    """آیا برگ‌های ساخته‌شده با طرح و عکس‌های همین حالا یکی‌اند؟"""
    return bool(row and row.made_hash and made(row) and row.made_hash == input_hash(ep, clean_spec(ep, row.spec)))


def state(ep) -> dict:
    """همه‌چیز برای صفحه: طرح، عکسِ هر نما، برگ‌های ساخته‌شده، و این‌که کهنه‌اند یا نه."""
    from instai.story import services

    row = get(ep)
    spec = clean_spec(ep, row.spec) if row else default_spec(ep)
    pics = [{"shot": s.pk, "url": a.url} for s in services.all_shots(ep) if (a := _picture(s))]
    done = made(row)
    return {"spec": spec, "saved": bool(row), "pictures": pics, "made": [{"id": a.pk, "url": a.url, "width": a.width, "height": a.height} for a in done], "fresh": fresh(ep, row),
            "sizes": {k: list(v) for k, v in SIZES.items()}, "looks": list(LOOKS), "max_slides": MAX_SLIDES, "min_slides": MIN_SLIDES, "max_text": MAX_TEXT}


def entries(ep) -> list[tuple[str, Path]]:
    """برگ‌ها برای بستهٔ انتشار: `carousel/01.jpg` و بعدی‌ها؛ فقط برگ‌هایی که کهنه نیستند."""
    row = get(ep)
    return [(f"carousel/{i:02d}.jpg", asset_storage.storage.path_for(a.path)) for i, a in enumerate(made(row), 1)] if fresh(ep, row) else []


def zip_of(ep) -> bytes:
    """فایلِ فشردهٔ برگ‌ها با متنشان (برای کپی در توضیحِ عکس یا متنِ جایگزینِ نابینایان)."""
    row = get(ep)
    done = made(row)
    if not done:
        raise DomainError("not_ready", "هنوز برگی ساخته نشده است.", http_status=404, message_en="No cards have been made yet.")
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_STORED) as z:
        for i, a in enumerate(done, 1):
            z.write(asset_storage.storage.path_for(a.path), f"{i:02d}.jpg")
        z.writestr("texts.txt", "\n\n".join(f"{i}. {(a.provenance or {}).get('text', '')}" for i, a in enumerate(done, 1)))
    return buf.getvalue()
