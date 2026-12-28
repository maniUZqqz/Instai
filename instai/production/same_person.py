"""همان آدم در همهٔ نماهای ورزشیِ یک قسمت (همتای ``apps/content/same_person.py`` در NM).

چرا: کی‌فریمِ هر حرکت جدا از راهنمای تنِ خودش کشیده می‌شد و مدل هر بار یک مردِ دیگر می‌کشید؛ در فیلمِ «سه کششِ بعد از تمرین» سه نفر دیده می‌شد.
چطور: کی‌فریمِ آمادهٔ یک نمای همین آدم و راهنمای نمای تازه کنارِ هم در یک عکس می‌نشینند؛ ماسک نیمهٔ آماده را نگه می‌دارد و FLUX فقط نیمهٔ دیگر را
می‌کشد. مدل همسایه را می‌بیند و همان چهره، مو، لباس و جا را تکرار می‌کند. مدلِ تازه‌ای لازم ندارد (گردشِ کارِ ``flux_dev_fp8_beside``).
که صدا می‌زند: ``hero.move_guide_inputs`` (ورودی‌ها) و ``pipeline.step_keyframes`` (ترتیبِ ساخت و بریدنِ نیمهٔ تازه).
مجریِ حرف‌زن راهِ خودش را دارد: ``depth_shots.same_presenter``.

The same person in every movement shot of an episode: the new shot is painted next to a finished keyframe of the same person, then cut out."""
from __future__ import annotations

import hashlib
import re
from pathlib import Path

from django.conf import settings

WORKFLOW = "flux_dev_fp8_beside"
#: چه مقدار از راهنما عوض شود (سنجیده در NM): حالتِ بدن می‌ماند، صورت و لباسِ آدمک کامل عوض می‌شود
DENOISE = 0.66
#: بزرگیِ هر نیمه؛ عکسِ دوتاییِ بزرگ‌تر از این برای FLUX روی کارتِ ۱۲ گیگ سنگین و پر از تکرار است
HALF_PIXELS = 800_000


def look_of(shot) -> str:
    """جمله‌ای که ظاهرِ آدمِ یک نمای ورزشی را می‌گوید؛ نمای دیگر ⇒ خالی. دو نما با یک جملهٔ یکسان همان یک نفرند."""
    from instai.agents import moves

    from .depth_shots import _PERSON

    if getattr(shot, "technique", "") in ("talking_video", "three_d", "puppet_2d") or moves.guide_for(shot.image_prompt or "") is None:
        return ""
    return next((s for s in _sentences(shot.image_prompt) if _PERSON.search(s)), "")


def _sentences(text) -> list[str]:
    """جمله‌های یک پرامپت، بی نقطهٔ پایان."""
    return [s.strip(" .") for s in re.split(r"(?<=[.!?])\s+", text or "") if s.strip(" .")]


def waves(shots: list, everyone: list, picture_of) -> list[list]:
    """ترتیبِ ساخت: اول نمای نخستِ هر آدم و همهٔ نماهای دیگر، بعد نماهای بعدیِ همان آدم‌ها (که به عکسِ آماده نیاز دارند).

    shots: نماهایی که باید ساخته شوند؛ everyone: همهٔ نماهای قسمت؛ picture_of(shot) ⇒ مسیرِ کی‌فریمِ جاری یا None. خروجی: فهرستِ دسته‌ها (بی دستهٔ خالی)."""
    known = {look_of(s) for s in everyone if picture_of(s)} - {""}
    first, later = [], []
    for s in shots:
        look = look_of(s)
        if look and look not in known and any(look_of(o) == look for o in first):
            later.append(s)
        else:
            first.append(s)
    return [w for w in (first, later) if w]


def earlier(shot, everyone: list, picture_of):
    """نمای تمام‌شده‌ای از همین قسمت با همین آدم. خروجی: (نما، مسیرِ کی‌فریمش) یا None. پس «دوباره بسازِ» نمای اول هم همان آدمِ بقیه را می‌گیرد."""
    look = look_of(shot)
    if not look:
        return None
    for other in everyone:
        if other.pk != shot.pk and look_of(other) == look:
            path = picture_of(other)
            if path and Path(path).is_file():
                return other, Path(path)
    return None


def half_size(w: int, h: int) -> tuple[int, int]:
    """اندازهٔ هر نیمه: همان قاب، در سقفِ ``HALF_PIXELS`` و ضریبِ ۱۶ (خواستِ مدل)."""
    k = min(1.0, (HALF_PIXELS / (w * h)) ** 0.5)
    return tuple(max(256, int(round(x * k / 16)) * 16) for x in (w, h))


def beside(shot, found, guide: Path, base_inputs: dict) -> tuple[str, dict, dict, str]:
    """ورودی‌های ساختِ نمای تازه کنارِ عکسِ آماده. found: خروجیِ ``earlier``؛ guide: راهنمای تن در قابِ نما. خروجی: همان شکلِ ``hero.keyframe_inputs``."""
    from PIL import Image

    other, kept = found
    w, h = half_size(int(base_inputs["width"]), int(base_inputs["height"]))
    stacked = w > h                                        # قابِ افقی: روی هم؛ وگرنه نوارِ بسیار پهن می‌شد
    size, spot = ((w, h * 2), (0, h)) if stacked else ((w * 2, h), (w, 0))
    pair, mask = Image.new("RGB", size), Image.new("RGB", size)
    for path, at in ((kept, (0, 0)), (guide, spot)):
        with Image.open(path) as im:
            pair.paste(im.convert("RGB").resize((w, h), Image.LANCZOS), at)
    mask.paste((255, 255, 255), (*spot, spot[0] + w, spot[1] + h))
    folder = Path(settings.MEDIA_ROOT) / "cache" / "same_person"
    folder.mkdir(parents=True, exist_ok=True)
    name = hashlib.sha256(f"{kept}|{guide}|{size}|{kept.stat().st_mtime_ns}".encode()).hexdigest()[:16]
    pair.save(folder / f"{name}-pair.png")
    mask.save(folder / f"{name}-mask.png")
    inputs = {k: base_inputs[k] for k in ("negative_prompt", "seed", "steps") if k in base_inputs}
    inputs.update(prompt=prompt_for(shot, other, base_inputs["prompt"], stacked), image="@input:pair.png", mask="@input:mask.png", width=size[0], height=size[1], denoise=DENOISE)
    return WORKFLOW, inputs, {"pair.png": folder / f"{name}-pair.png", "mask.png": folder / f"{name}-mask.png"}, f"the same person as in shot {other.pk}, drawn beside it"


def prompt_for(shot, other, prompt: str, stacked: bool) -> str:
    """متنِ انگلیسیِ عکسِ دوتایی: یک نفر، دو عکس. prompt: متنِ کاملِ همین نما (با سبک و پوششِ کامل)."""
    look = look_of(shot)
    doing = " ".join(s + "." for s in _sentences(other.image_prompt) if s != look_of(other))
    first, second = ("Top", "Bottom") if stacked else ("Left", "Right")
    return (f"Two pictures {'one above the other' if stacked else 'side by side'} of the same person: {re.sub(r'^(?:candid )?photo of ', '', look, flags=re.I)}. "
            f"The same face, the same hair and the same clothes in both pictures. {first} picture: {doing} {second} picture: {prompt.replace(look, '', 1).strip(' .,')}.")


def cut(picture: Path, width: int, height: int) -> None:
    """نیمهٔ تازهٔ عکسِ دوتایی را جدا می‌کند و به قابِ نما می‌رساند (روی همان فایل)."""
    from PIL import Image

    with Image.open(picture) as raw:
        im = raw.convert("RGB")
    box = (0, im.height // 2, im.width, im.height) if width > height else (im.width // 2, 0, im.width, im.height)
    half = im.crop(box)
    (half if half.size == (width, height) else half.resize((width, height), Image.LANCZOS)).save(picture)
