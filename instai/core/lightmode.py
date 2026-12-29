"""«حالتِ سبک» برای اجرای InstAI روی یک سرورِ کوچکِ بدونِ کارت گرافیک (`INSTAI_LIGHT_MODE=1`؛ راهنما: `docs/SERVER-LIGHT-fa.md`).

در این حالت فقط «سرور و رابط» بالا می‌آید: کارگر (worker) اجرا نمی‌شود، هیچ مدلِ هوش مصنوعیِ محلی/راه‌دور و هیچ ارائه‌دهندهٔ جعلی کار نمی‌کند، و هر کاری که چیزی
«بسازد» (هر `queue.enqueue`، هر `get_text_provider`) با خطای ۵۰۳ و کدِ `gpu_pc_only` و جملهٔ «این بخش روی کامپیوترِ گرافیکی اجرا می‌شود» رد می‌شود. دیدن و ویرایشِ داده‌ها
(صفحه‌ها، سریال‌ها، ایده‌ها، سبک‌ها) آزاد است. مالک روی رایانهٔ GPUدارش (`START.bat`) همچنان همه‌چیز را دارد: آنجا `INSTAI_LIGHT_MODE` تعریف نشده است.

اجزا: `is_light()` (آیا حالتِ سبک روشن است)، `gpu_pc_error()` (خطای استاندارد)، `refuse()` (بالا بردنِ آن)، `mode_payload()` (پاسخِ `/api/system/mode` که نوارِ پایینِ رابط می‌خواند).
فراخوان: `jobs/queue.enqueue`، `providers/registry.get_text_provider`، `core/views.mode_view`، `core/insight.inject_scripts`.

Light ("server") mode: the web app only. Anything that would generate something is refused with the Persian sentence the owner asked for."""
from __future__ import annotations

from django.conf import settings

from .errors import DomainError

MESSAGE_FA = "این بخش روی کامپیوترِ گرافیکی اجرا می‌شود."
MESSAGE_EN = "This part runs on the graphics computer."
BANNER_FA = ("حالتِ سبک روی سرور: اینجا می‌توانید داده‌ها را ببینید و ویرایش کنید؛ ساختِ متن، تصویر، صدا و ویدئو "
             "روی کامپیوترِ گرافیکی اجرا می‌شود.")
BANNER_EN = ("Light server mode: you can view and edit data here; generating text, pictures, audio and video "
             "runs on the graphics computer.")
# replaces the sentence the dashboard shows when no worker runs («کارگر اجرا نیست؛ START.bat را اجرا کنید»), which is right on the owner's PC and wrong here
WORKER_FA = "حالتِ سبکِ سرور: اینجا کارگر اجرا نمی‌شود؛ این بخش روی کامپیوترِ گرافیکی اجرا می‌شود."
WORKER_EN = "Light server mode: no worker runs here; this part runs on the graphics computer."


def is_connected() -> bool:
    """«سایتِ وصل‌شده»: سرور کارت ندارد ولی سیستمِ پردازش با آن جفت شده است (`INSTAI_REMOTE_GPU=1`)؛ ساختن آزاد است و کارِ سنگین آن‌جا اجرا می‌شود."""
    return bool(getattr(settings, "LIGHT_MODE", False)) and bool(getattr(settings, "REMOTE_GPU", False))


def is_light() -> bool:
    """آیا این پردازه در حالتِ سبکِ سرور کار می‌کند (تنظیمِ `LIGHT_MODE` از `INSTAI_LIGHT_MODE=1`).

    True when this process runs in the light server mode (the setting `LIGHT_MODE`, from `INSTAI_LIGHT_MODE=1`)."""
    return bool(getattr(settings, "LIGHT_MODE", False)) and not is_connected()


def gpu_pc_error() -> DomainError:
    """خطای استانداردِ «این بخش روی کامپیوترِ گرافیکی اجرا می‌شود» (۵۰۳، کدِ `gpu_pc_only`).

    The standard refusal: HTTP 503, code `gpu_pc_only`, the Persian sentence (and its English twin for the English UI)."""
    return DomainError("gpu_pc_only", MESSAGE_FA, http_status=503, message_en=MESSAGE_EN)


#: کارهایی که فقط روی خودِ یک رایانهٔ پردازش معنا دارند: دانلودِ مدل و نصبِ ابزار دیسکِ کوچکِ سرور را پر می‌کند، آموزش و آزمونِ سرعت هم کارت می‌خواهد
ON_THE_PC = frozenset({"downloads.run", "downloads.ollama", "remotion.setup", "bench.run", "models.test", "lora.train"})


def refuse_kind(kind: str) -> None:
    """«سایتِ وصل‌شده» کارهای `ON_THE_PC` را با جملهٔ فارسی رد می‌کند (کدِ `on_processing_pc`)؛ جای دیگر هیچ."""
    if is_connected() and kind in ON_THE_PC:
        raise DomainError("on_processing_pc", "این کار (نصب، دانلودِ مدل یا آزمونِ کارت) روی خودِ سیستمِ پردازش انجام می‌شود، نه روی سایت.", http_status=409,
                          message_en="Installing, downloading models and testing the card are done on the processing PC itself, not on the website.")


#: زیرِ این مقدار جای خالی، «سایتِ وصل‌شده» کارِ تازه‌ای شروع نمی‌کند (سرور با برنامه‌های دیگر مشترک است)
MIN_FREE_MB = 1500
DISK_FA = "جای خالیِ دیسکِ سرورِ سایت کم است؛ کار در صف می‌ماند و وقتی جا باز شد خودش ادامه می‌یابد."


def disk_is_low() -> bool:
    """آیا دیسکِ سرورِ «سایتِ وصل‌شده» رو به پر شدن است؟ روی رایانهٔ خودِ کاربر همیشه نه."""
    if not is_connected():
        return False
    import shutil

    return shutil.disk_usage(settings.DATA_DIR).free < MIN_FREE_MB * 1024 * 1024


def refuse() -> None:
    """اگر (و فقط اگر) حالتِ سبک روشن است `gpu_pc_error()` را بالا می‌برد؛ بالای هر کاری که چیزی می‌سازد صدا بزنید.

    Raise `gpu_pc_error()` when (and only when) the light mode is on; otherwise do nothing. Call it at the top of anything that generates."""
    if is_light():
        raise gpu_pc_error()


def mode_payload() -> dict:
    """بدنهٔ `GET /api/system/mode`: دو کلید و متن‌های دوزبانهٔ نوارِ بالا.

    The body of `GET /api/system/mode`: the two switches and the bilingual texts the top banner shows."""
    return {
        "light": is_light(),
        "connected": is_connected(),
        "insight": bool(getattr(settings, "INSIGHT_ENABLED", False)),
        "message_fa": MESSAGE_FA, "message_en": MESSAGE_EN,
        "banner_fa": BANNER_FA, "banner_en": BANNER_EN,
        "worker_fa": WORKER_FA, "worker_en": WORKER_EN,
    }
