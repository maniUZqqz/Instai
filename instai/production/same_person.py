"""همان آدم در همهٔ نماهای ورزشیِ یک قسمت (همتای ``apps/content/same_person.py`` در NM).

چرا: کی‌فریمِ هر حرکت جدا از راهنمای تنِ خودش کشیده می‌شد و مدل هر بار یک مردِ دیگر می‌کشید؛ در فیلمِ «سه کششِ بعد از تمرین» سه نفر دیده می‌شد.
چطور: کی‌فریمِ آمادهٔ یک نمای همین آدم و راهنمای نمای تازه کنارِ هم در یک عکس می‌نشینند؛ ماسک نیمهٔ آماده را نگه می‌دارد و FLUX فقط نیمهٔ دیگر را
می‌کشد. مدل همسایه را می‌بیند و همان چهره، مو، لباس و جا را تکرار می‌کند. مدلِ تازه‌ای لازم ندارد (گردشِ کارِ ``flux_dev_fp8_beside``).
که صدا می‌زند: ``hero.move_guide_inputs`` (ورودی‌ها) و ``pipeline.step_keyframes`` (ترتیبِ ساخت و بریدنِ نیمهٔ تازه).
مجریِ حرف‌زن راهِ خودش را دارد: ``depth_shots.same_presenter``.

«کنارِ هم» لباس و جا را نگه می‌داشت ولی چهره فقط شبیه می‌شد (شباهتِ SFace: ۰٫۲۸ تا ۰٫۴۵). ``same_face`` بعد از آن سرِ آدمِ نمای اول را به FLUX.2 klein نشان می‌دهد و فقط سر عوض می‌شود
(۰٫۶۸ تا ۰٫۷۵؛ نقطه‌های تن حداکثر ۲ درصدِ تنه تکان خورد). عکسی که بدنش عوض شده باشد پذیرفته نمی‌شود.

شخصیتِ داستان (کارتونی، سه‌بعدی یا واقعی، بی راهنمای تن) راهِ دوم را می‌رود: ``agents/cast.py`` ظاهرِ او را با نشانهٔ «Main character:» سرِ پرامپتِ همهٔ نماهایش می‌گذارد؛ ``references``
عکسِ آمادهٔ همان شخصیت را پیدا می‌کند (از همین قسمت، وگرنه از قسمت‌های قبل) و ``by_reference`` آن را به FLUX.2 klein نشان می‌دهد تا همان چهره و لباس را در صحنهٔ تازه بکشد.

آدمِ داستان پیش از نمای اول یک «چهرهٔ مرجع» می‌گیرد (``portraits``): روبه‌رو، آرام، دست‌ها پایین. پیش از آن مرجع همان نمای اول بود و اخم، دستِ بلندشده و موی بیرون از روسریِ آن در همهٔ نماهای
بعد تکرار می‌شد. سنجیده روی ۲۹ عکسِ شش صحنه (۱۴۰۵/۱۰/۰۸): با نمای اول هیچ لبخندی درست نشد، با چهرهٔ مرجع هر شش حالتِ چهره همان شد که صحنه گفته بود.

The same person in every movement shot of an episode: the new shot is painted next to a finished keyframe of the same person, then cut out."""
from __future__ import annotations

import hashlib
import re
from pathlib import Path

from django.conf import settings

WORKFLOW = "flux_dev_fp8_beside"
#: گردشِ کارِ شخصیتِ داستان: مدل تا سه عکسِ آماده را می‌بیند و صحنهٔ تازه می‌کشد
BY_REFERENCE = "flux2_klein_refs"
#: برچسبِ عکسی که خودِ برنامه از اولین نمای یک شخصیت برای قسمت‌های بعد نگه می‌دارد
KEPT = "اولین عکسِ ساخته‌شده"
#: برچسبِ چهرهٔ مرجعی که خودِ برنامه برای یک آدمِ داستان کشیده
PORTRAIT = "چهرهٔ مرجع"
#: متنِ چهرهٔ مرجع: حالتی که به هیچ صحنه‌ای تحمیل نشود
PLAIN = "Waist-up shot. The person stands facing the camera, calm friendly face with a slight smile, relaxed eyebrows, arms down. Plain light background."
PORTRAIT_SIZE = (832, 1472)
#: چه مقدار از راهنما عوض شود (سنجیده در NM): حالتِ بدن می‌ماند، صورت و لباسِ آدمک کامل عوض می‌شود
DENOISE = 0.58
#: بزرگیِ هر نیمه؛ عکسِ دوتاییِ بزرگ‌تر از این برای FLUX روی کارتِ ۱۲ گیگ سنگین و پر از تکرار است
HALF_PIXELS = 800_000
#: بعد از یکی‌کردنِ چهره، نقطه‌ای از تن بیشتر از این سهمِ تنه جابه‌جا شده باشد عکسِ قبلی می‌ماند (سنجیده: درست‌ها تا ۰٫۰۲۳، حالتِ دیگر از ۰٫۶)
SAME_BODY = 0.12
FACE = ("Edit image 1: keep the picture exactly as it is, the same body position, the same arms and legs, the same clothes, the same place, the same camera. "
        "Change only the head: the person is the person of image 2, with exactly the same face, the same hair or head covering, and the same beard if there is one.")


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


def cast_of(shot) -> list[str]:
    """ظاهرِ شخصیت‌های داستان در یک نما (جمله‌هایی که ``agents/cast.py`` سرِ پرامپت گذاشته)؛ همان متن در دو نما یعنی همان شخصیت."""
    from instai.agents.cast import MARK

    return [m.group(1).strip(" .") for s in _sentences(shot.image_prompt) for m in [MARK.match(s)] if m]


def _who(shot) -> set[str]:
    """همهٔ آدم‌ها و شخصیت‌های یک نما که باید در نماهای دیگر هم همان بمانند."""
    return {look_of(shot), *cast_of(shot)} - {""}


def references(shot, everyone: list, picture_of, ep=None, faces: dict | None = None) -> list[tuple[str, Path]]:
    """برای هر شخصیتِ این نما یک عکسِ آماده: [(ظاهر، مسیر)]، حداکثر سه. چهرهٔ مرجع (faces، خروجیِ ``portraits``) مقدم است؛ بعد عکسی که فقط همان شخصیت را دارد؛ در این قسمت نبود، عکسِ نگه‌داشته‌شدهٔ قسمت‌های قبل."""
    out: list[tuple[str, Path]] = []
    faces = {} if shot.technique == "three_d" else faces or {}                  # مجریِ سه‌بعدی سبکِ خودش را دارد، نه سبکِ چهرهٔ مرجع
    for look in cast_of(shot)[:3]:
        if look in faces:
            out.append((look, Path(faces[look])))
            continue
        others = sorted((o for o in everyone if o.pk != shot.pk and look in cast_of(o)), key=lambda o: len(cast_of(o)))       # sorted is stable: the first shot of the film stays first
        path = next((Path(p) for o in others for p in [picture_of(o)] if p and Path(p).is_file()), None) or (_kept(ep, look) if ep is not None else None)
        if path is not None:
            out.append((look, path))
    return out


def _characters(ep, look: str) -> list:
    """شخصیت‌های صفحه که ظاهرِ ثبت‌شده‌شان همین جمله است."""
    from instai.agents.cast import clean_look
    from instai.identity.models import CharacterLock

    return [r.character for r in CharacterLock.objects.filter(character__page_id=ep.series.page_id).exclude(anchor="").select_related("character") if clean_look(r.anchor) == look]


def _kept(ep, look: str) -> Path | None:
    """عکسِ این شخصیت از پیش: برگه یا عکسی که صاحبِ صفحه تأیید کرده، وگرنه اولین عکسی که خودِ برنامه نگه داشته."""
    from instai.assets import storage
    from instai.pages.models import CharacterReference

    rows = CharacterReference.objects.filter(character__in=_characters(ep, look), kind__in=("sheet", "image")).exclude(asset=None).select_related("asset").order_by("-approved", "id")
    for r in rows:
        if (r.approved or r.label in (KEPT, PORTRAIT)) and storage.storage.exists(r.asset.path):
            return Path(storage.storage.path_for(r.asset.path))
    return None


def keep(ep, shot, asset) -> None:
    """اولین عکسِ یک شخصیت را برای قسمت‌های بعد (و برای ساختِ نهاییِ همین قسمت بعد از پیش‌نمایش) در مرجع‌های همان شخصیت نگه می‌دارد."""
    from instai.pages.models import CharacterReference

    looks = cast_of(shot)
    if len(looks) != 1:                                    # a picture of two people does not say who is who
        return
    for c in _characters(ep, looks[0]):
        if not c.references.filter(kind__in=("sheet", "image")).exclude(asset=None).exists():
            CharacterReference.objects.create(character=c, kind="image", label=KEPT, asset=asset, approved=False)


def _portrait_key(ep, look: str, style: str) -> str:
    """نشانیِ چهرهٔ مرجعِ یک آدم: همان صفحه، همان ظاهر و همان سبکِ نقاشی ⇐ همان عکس، در پیش‌نمایش، ساختِ نهایی و قسمت‌های بعد."""
    return hashlib.sha256(f"portrait|{ep.series.page_id}|{look}|{style}".encode()).hexdigest()[:32]


def portraits(ctx, ep, shots: list, everyone: list, picture_of, style: str) -> dict[str, Path]:
    """چهرهٔ مرجعِ آدم‌های این نماها: {ظاهر: مسیر}. آن که هست برداشته می‌شود، آن که نیست پیش از نمای اول کشیده می‌شود (حدودِ ۲۰ ثانیه برای هر نفر).

    کشیده نمی‌شود برای: حیوان، نمای سه‌بعدی، و آدمی که از پیش در این قسمت نمای ساخته‌شده دارد (وگرنه «دوباره بسازِ» یک نما آدمِ دیگری می‌آورد)."""
    from instai.assets import storage
    from instai.assets.models import Asset

    out: dict[str, Path] = {}
    for look in dict.fromkeys(x for s in shots if s.technique != "three_d" for x in cast_of(s)[:3]):
        if not _HUMAN.search(look):
            continue
        key = _portrait_key(ep, look, style)
        row = next((a for a in Asset.objects.filter(page_id=ep.series.page_id, role="reference", input_hash=key).order_by("-id") if storage.storage.exists(a.path)), None)
        if row is None and not any(look in cast_of(o) and picture_of(o) for o in everyone):
            ctx.check()
            ctx.progress(0.0, "drawing the reference face")
            row = _draw_portrait(ctx, ep, look, style, key)
        if row is not None:
            out[look] = Path(storage.storage.path_for(row.path))
    return out


def _calm(look: str, style: str) -> str:
    """دستورِ چهرهٔ مرجع از روی عکسِ قدیمیِ همان آدم: همان چهره و لباس، ولی بی اخم و با روسریِ کامل.

    چرا (۱۴۰۵/۱۰/۰۸): «همان آدم در صحنهٔ تازه» اخم و موی بیرون از روسریِ عکسِ قدیمی را هم می‌آورد و از آن‌جا به همهٔ نماهای فیلم می‌رفت. وقتی گفته شد «فقط همین عوض شود»، در هر شش عکسِ آزمایش هر دو درست شد."""
    from . import framing

    who = framing.look(look, PLAIN)
    veil = " The headscarf covers all of the hair, the ears and the neck: no hair can be seen below, beside or under it, and the clothes are seen where the hair was." if "headscarf" in framing.same(who) else ""
    return (f"Image 1 shows {who}. Draw the same person again in exactly the same picture style: {framing.same(who)}. Only the expression changes: now calm and friendly, with a slight smile, "
            f"a smooth forehead and relaxed eyebrows, no frown.{veil} From the waist up, standing and facing the camera, the arms down, on a plain light background.{' ' + style if style else ''}")


def _draw_portrait(ctx, ep, look: str, style: str, key: str):
    """یک چهرهٔ مرجع می‌کشد و ثبت می‌کند. عکسی که صاحبِ صفحه برای این شخصیت تأیید کرده (یا از قسمت‌های قبل مانده) الگویش می‌شود، تا همان آدم بماند. نشد ⇐ None و راهِ همیشگی (نمای اول مرجع است)."""
    import shutil
    import tempfile
    from types import SimpleNamespace

    from instai.assets import storage
    from instai.pages.models import CharacterReference
    from instai.styles import modest_check
    from instai.styles.modest import modest_people

    from . import pose_check

    him = SimpleNamespace(pk=None, technique="", image_prompt=f"Main character: {look}. {PLAIN}")
    width, height = PORTRAIT_SIZE
    base = {"prompt": modest_people(f"{him.image_prompt}, {style}" if style else him.image_prompt), "seed": int(key[:7], 16), "width": width, "height": height}
    before = _kept(ep, look)
    refs, _face = near(ctx, [(look, before)]) if before else ([], None)
    _wid, inputs, files, note = by_reference(him, refs, base) or from_text(him, base)
    if files:
        inputs["prompt"] = modest_people(_calm(look, style))
    work = Path(tempfile.mkdtemp(prefix="portrait-", dir=settings.MEDIA_ROOT))
    try:
        for turn in range(2):
            ask, drawn = {**inputs, "seed": inputs["seed"] + 100 * turn}, work / f"{turn}.png"
            if not _paint(ctx, ask, files, drawn):
                continue
            if pose_check.extra_hands(ctx, drawn) or modest_check.check(drawn, base["prompt"]):
                continue
            asset = storage.register(drawn, f"characters/{ep.series.page_id}/portrait-{key[:12]}.png", kind="image", role="reference", page=ep.series.page, input_hash=key,
                                     provenance={"provider": "comfyui", "engine": "comfyui", "workflow": BY_REFERENCE, "prompt": inputs["prompt"], "seed": ask["seed"], "job_id": ctx.job.pk, "reference": bool(files), "note": f"reference face; {note}"})
            for c in _characters(ep, look):
                CharacterReference.objects.filter(character=c, label=PORTRAIT, approved=False).delete()
                CharacterReference.objects.create(character=c, kind="image", label=PORTRAIT, asset=asset, approved=False)
            return asset
        return None
    finally:
        shutil.rmtree(work, ignore_errors=True)


def _paint(ctx, inputs: dict, files: dict, target: Path, size: tuple[int, int] | None = None) -> bool:
    """یک عکس با FLUX.2 klein می‌کشد و در target می‌گذارد (size: اندازهٔ نهایی). False یعنی مدل عکسی نداد."""
    from PIL import Image

    from instai.gpu import compute
    from instai.providers.comfy.workflows import get_workflow

    spec = get_workflow(BY_REFERENCE)
    res = compute.run_task(ctx, "comfy.graph", {"graph": spec.build(inputs), "workflow": BY_REFERENCE, "timeout": 1800, "expected": spec.expected_seconds}, inputs=files)
    try:
        pics = res.of_kind(".png", ".jpg", ".jpeg", ".webp")
        if not pics:
            return False
        with Image.open(pics[0]) as im:
            done = im.convert("RGB")
        (done if size is None or done.size == size else done.resize(size, Image.LANCZOS)).save(target)
        return True
    finally:
        res.cleanup()


def near(ctx, refs: list[tuple[str, Path]], crowded=()) -> tuple[list[tuple[str, Path]], Path | None]:
    """مرجع‌ها بی حالتِ بدن: از عکسی که فقط یک آدم دارد سر و بالاتنه می‌ماند (``pose_match.upper_box``)، وگرنه نشستن یا دویدنِ نمای قبل به نمای تازه می‌آمد.

    crowded: عکسِ نماهایی که چند شخصیت دارند؛ آن‌جا چه کسی کیست را فقط عکسِ کامل می‌گوید (مرد و گربه: بریدنِ مرد، گربه را از عکس می‌انداخت).
    خروجی: (همان فهرست با عکس‌های تازه، سرِ او از نزدیک وقتی فقط یک شخصیت هست). حیوان، چند نفر یا نبودِ نگهبان ⇒ همان عکسِ کامل. هر عکس یک بار سنجیده و نگه داشته می‌شود."""
    from PIL import Image

    from instai.gpu import compute

    from . import pose_check, pose_match

    if not refs or not compute.workflow_available(BY_REFERENCE):
        return refs, None
    folder = Path(settings.MEDIA_ROOT) / "cache" / "same_person"
    folder.mkdir(parents=True, exist_ok=True)
    out, faces, whole = [], [], {str(p) for p in crowded if p}
    for look, path in refs:
        name = hashlib.sha256(f"{path}|{Path(path).stat().st_mtime_ns}".encode()).hexdigest()[:16]
        upper, face = folder / f"{name}-upper.png", folder / f"{name}-face.png"
        if str(path) not in whole and not (upper.is_file() and face.is_file()):
            seen = pose_check.people(ctx, [path])
            him = pose_match.leading(seen[0]) if seen else None     # آدم‌های پس‌زمینه (بازار، خیابان) جلوِ بریدن را نمی‌گیرند
            if him:
                with Image.open(path) as raw:
                    picture = raw.convert("RGB")
                body, head = pose_match.upper_box(him, *picture.size), pose_match.head_box(him, *picture.size)
                if body and head:
                    picture.crop(head).resize((768, 768), Image.LANCZOS).save(face)
                    picture.crop(body).save(upper)
        ready = str(path) not in whole and upper.is_file() and face.is_file()
        out.append((look, upper if ready else path))
        faces += [face] if ready else []
    return out, faces[0] if len(refs) == 1 and faces else None


#: شخصیتِ آدم (نه گربه یا پرنده): شمارِ دست گفته می‌شود، چون مدل گاهی دست‌های آویزانِ عکسِ مرجع را هم کنارِ دست‌های مشغول می‌کشید
_HUMAN = re.compile(r"\b(?:\w*wom[ae]n|\w*m[ae]n|girl|boy|person|child|kid|father|mother|grand\w+)\b", re.I)


def _unsaid(text: str, looks) -> str:
    """دستور بی جملهٔ ظاهرِ این شخصیت‌ها، چه با واژهٔ خودشان مانده باشد چه با واژهٔ ساده‌شدهٔ ``modest.worded``."""
    from instai.styles.modest import worded

    for said in {x for look in looks for x in (look, worded(look))}:
        text = re.sub(rf"(?:Main|Second|Third) character: {re.escape(said)}\.?\s*", "", text)
    return text


def by_reference(shot, refs: list[tuple[str, Path]], base_inputs: dict, face: Path | None = None) -> tuple[str, dict, dict, str] | None:
    """ورودی‌های ساختِ نما از روی عکسِ آمادهٔ شخصیت‌هایش (همان شکلِ ``hero.keyframe_inputs``)؛ None اگر عکسی نیست یا مدلش روی هیچ رایانه‌ای نیست."""
    from instai.gpu import compute
    from instai.styles.modest import worded

    from . import framing

    if not refs or not compute.workflow_available(BY_REFERENCE):
        return None
    paths = list(dict.fromkeys(p for _look, p in refs))
    text = _unsaid(base_inputs["prompt"], [look for look, _p in refs])
    refs = [(framing.look(worded(look), text), p) for look, p in refs]                  # شلوار و کفش در نمای نزدیک گفته نمی‌شود، وگرنه مدل تمام‌قد می‌کشد
    if len(refs) == 1:
        who = f"The same character as in image 1{'; image 2 shows the head from nearby' if face else ''}: {framing.same(refs[0][0])}. It is {refs[0][0]}{', one person with two arms and two hands' + (': ' + framing.BOTH_HANDS if framing.both_hands(text) else '') if _HUMAN.search(refs[0][0]) and framing.arms(text) else ''}. {framing.ONLY_WHO}"
        paths += [face] if face else []
    else:
        who = " ".join(f"Image {n} shows {' and '.join(look for look, q in refs if q == p)}." for n, p in enumerate(paths, 1)) + f" The same characters: the same faces, the same hair{' and headscarves' if any('headscarf' in framing.same(look) for look, _p in refs) else ''}, the same clothes in the same colours. {framing.ONLY_WHO}"
    size_of_shot = framing.sentence(text)
    inputs = {"prompt": f"{size_of_shot + ' ' if size_of_shot else ''}{who} Now in a new scene in another place, in the body position of this scene, with the same picture style: {framing.scene(text.strip(), alone=len(refs) == 1 and alone(' '.join([refs[0][0], text])))}", "seed": base_inputs.get("seed"), "width": base_inputs["width"], "height": base_inputs["height"]}
    files = {}
    for n, p in enumerate(paths, 1):
        name = "ref.png" if n == 1 else f"ref{n}.png"
        inputs["image" if n == 1 else f"image{n}"] = f"@input:{name}"
        files[name] = p
    return BY_REFERENCE, inputs, files, "the same character as in an earlier picture"


def one_hand(everyone: list) -> bool:
    """آیا همهٔ عکس‌های این قسمت با FLUX.2 klein کشیده شوند؟ بله اگر داستان شخصیتِ ثابت دارد، مدل روی رایانه‌ای آماده است و صاحبِ برنامه مدلِ دیگری برنگزیده.

    چرا: عکسِ اولِ شخصیت را FLUX.1 می‌کشید و بقیه را klein از روی همان؛ در یک فیلم صحنهٔ اول سه‌بعدی و صحنه‌های بعد نقاشیِ تخت بود (۱۴۰۵/۱۰/۰۸)."""
    from instai.core import settings_store as store
    from instai.gpu import compute

    return (any(cast_of(s) for s in everyone) and store.effective("image_workflow") == store.DEFAULTS["image_workflow"][1] and compute.workflow_available(BY_REFERENCE))


def alone(text: str) -> bool:
    """آیا در این نما فقط یک آدم دیده می‌شود؟ نمای بی‌آدم، چندنفره، نمای دست و وصفِ حیوان نه."""
    from instai.agents.cast import _SEVERAL

    from . import framing

    return bool(framing._SOMEBODY.search(text or "") and not _SEVERAL.search(text) and framing.kind(text) not in ("hands", "shoulder"))


def one_body(text: str) -> str:
    """جملهٔ شمارِ دست برای نمای یک‌نفره؛ بقیه ⇐ خالی."""
    from . import framing

    said = framing.arms(text) if alone(text) else ""                       # بی این جمله مدل گاهی ساعدِ سومی روی میز می‌گذاشت
    return said + " " if said else ""


def from_text(shot, base_inputs: dict) -> tuple[str, dict, dict, str]:
    """ورودی‌های عکسی که مرجع ندارد (عکسِ اولِ شخصیت، یا نمای بی‌شخصیتِ همان فیلم) با همان مدلِ بقیه؛ همان شکلِ ``hero.keyframe_inputs``."""
    from instai.styles.modest import worded

    from . import framing

    text, looks = _unsaid(base_inputs["prompt"], cast_of(shot)), [worded(x) for x in cast_of(shot)]
    size_of_shot = framing.sentence(text)
    who = "" if not looks else f"One character is in the picture: {framing.look(looks[0], text)}. " if len(looks) == 1 else "The characters in the picture: " + "; ".join(framing.look(x, text) for x in looks) + ". "
    inputs = {"prompt": f"{size_of_shot + ' ' if size_of_shot else ''}{one_body(' '.join([*looks, text]))}{who}{framing.scene(text.strip(), alone=alone(' '.join([*looks, text])))}", "seed": base_inputs.get("seed"), "width": base_inputs["width"], "height": base_inputs["height"]}
    return BY_REFERENCE, inputs, {}, "drawn by the model of the character's other pictures"


def waves(shots: list, everyone: list, picture_of, faces=()) -> list[list]:
    """ترتیبِ ساخت: اول نمای نخستِ هر آدم و همهٔ نماهای دیگر، بعد نماهای بعدیِ همان آدم‌ها (که به عکسِ آماده نیاز دارند).

    shots: نماهایی که باید ساخته شوند؛ everyone: همهٔ نماهای قسمت؛ picture_of(shot) ⇒ مسیرِ کی‌فریمِ جاری یا None؛ faces: ظاهرِ آدم‌هایی که چهرهٔ مرجع دارند و منتظرِ نمای اولشان نمی‌مانند. خروجی: فهرستِ دسته‌ها (بی دستهٔ خالی)."""
    known = {k for s in everyone if picture_of(s) for k in _who(s)} | set(faces)
    first, later, started = [], [], set()
    for s in shots:
        who = _who(s) - known
        if who & started:
            later.append(s)
        else:
            first.append(s)
            started |= who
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


def large(width: int, height: int) -> tuple[int, int]:
    """اندازهٔ ساختِ عکس با FLUX.2 klein: همان قاب، دست‌کم یک مگاپیکسل، ضریبِ ۱۶. چهرهٔ کوچکِ پیش‌نمایش محو می‌شد؛ عکس بزرگ ساخته و بعد کوچک می‌شود."""
    k = max(1.0, (1_032_192 / (width * height)) ** 0.5)
    return tuple(max(256, round(x * k / 16) * 16) for x in (width, height))


def same_face(ctx, kept: Path, drawn: Path, seed: int) -> bool:
    """چهرهٔ آدمِ نمای آماده را روی نمای تازه می‌گذارد (روی همان فایلِ ``drawn``). True یعنی انجام شد؛ False یعنی عکس دست نخورد (مدل نیست، سر دیده نشد یا بدن عوض شد)."""
    import shutil
    import tempfile

    from PIL import Image

    from instai.gpu import compute

    from . import pose_check, pose_match

    if not compute.workflow_available(BY_REFERENCE):
        return False
    before = pose_check.people(ctx, [kept, drawn])
    if not before or len(before[0]) != 1 or len(before[1]) != 1:              # چهرهٔ چه کسی؟ فقط وقتی هر دو عکس یک نفر دارند
        return False
    with Image.open(kept) as raw:
        picture = raw.convert("RGB")
    box = pose_match.head_box(before[0][0], *picture.size)
    if box is None:
        return False
    work = Path(tempfile.mkdtemp(prefix="face-"))
    try:
        picture.crop(box).resize((768, 768), Image.LANCZOS).save(work / "face.png")
        with Image.open(drawn) as im:
            w, h = im.size
        bw, bh = large(w, h)
        if not _paint(ctx, {"prompt": FACE, "seed": seed, "width": bw, "height": bh, "image": "@input:ref.png", "image2": "@input:ref2.png"},
                      {"ref.png": drawn, "ref2.png": work / "face.png"}, work / "new.png", (w, h)):
            return False
        after = pose_check.people(ctx, [drawn, work / "new.png"])
        moved = pose_match.drift(after[0][0], after[1][0]) if after and after[0] and len(after[1]) == 1 else None
        if moved is None or moved > SAME_BODY:
            return False
        shutil.move(str(work / "new.png"), drawn)
        return True
    finally:
        shutil.rmtree(work, ignore_errors=True)
