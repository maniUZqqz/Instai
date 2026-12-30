"""فایل روی خطِ تنگ: عکس کوچک‌شده می‌رود، و فایلی که همین رایانه ساخته دوباره برایش فرستاده نمی‌شود.

چرا (۱۴۰۵/۱۰/۰۹): خطِ سیستمِ پردازش از ۱٫۳ مگابایت به ۱۶ کیلوبایت در ثانیه افتاد. عکسِ ۱٫۹ مگابایتی دو دقیقه در راه بود و همان عکس برای ساختنِ
کلیپ دوباره از سایت برمی‌گشت. حالا: عکس با WebP ِ کیفیتِ ۹۶ یک‌پنجم می‌شود و سایت همان لحظه دوباره PNG ذخیره‌اش می‌کند (فقط وقتی خط کند است)؛
و هر فایلِ رسیده یا ساخته‌شده چند روز کنارِ کارگر می‌ماند و با چکیده‌اش پیدا می‌شود.

این فایل در NM (``processing/packing.py`` و ``backend/apps/compute/packing.py``) و InstAI (``instai/remote/packing.py``) بایت‌به‌بایت یکی است.

Pictures travel smaller over a slow line, and a file this computer already has is not sent to it again. One file, the same in NM and InstAI."""
import hashlib
import os
import shutil
import time

KIND = "webp"               # نامِ بسته‌بندی در نشانیِ ارسال (?pack=webp)
QUALITY = 96                # با چشم از اصل جدا نمی‌شود (PSNR ِ حدودِ ۴۰)
MIN_BYTES = 200_000         # کوچک‌تر از این ارزشِ بسته‌بندی ندارد
WORTH = 0.6                 # بسته باید دستِ‌کم ۴۰٪ کوچک‌تر شود
SLOW_RATE = 120 * 1024      # بایت در ثانیه؛ کندتر از این «خطِ تنگ» است
SHORT = 12                  # چند حرفِ چکیده برای شناختنِ فایل بس است
MAX_PIXELS = 60_000_000     # عکسِ بزرگ‌تر از این در سایت باز نمی‌شود


def digest(path):
    """چکیدهٔ sha256 ِ یک فایل، تکه‌تکه خوانده. ورودی: مسیر؛ خروجی: رشتهٔ ۶۴ حرفی."""
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for b in iter(lambda: fh.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


def pack(path, dest):
    """عکسِ PNG را برای راه کوچک می‌کند. ورودی: عکس، جای فایلِ کوچک؛ خروجی: ``dest`` یا None (عکسِ رنگیِ معمولی نیست، یا کوچک نشد ⇒ خودش برود).

    نقاب و نقشهٔ عمق (یک‌کاناله یا ۱۶ بیتی) هرگز فشرده نمی‌شود، چون عددِ هر نقطه‌اش معنی دارد."""
    try:
        if not str(path).lower().endswith(".png") or os.path.getsize(path) < MIN_BYTES:
            return None
        from PIL import Image

        with Image.open(path) as im:
            if im.format != "PNG" or im.mode not in ("RGB", "RGBA") or im.width * im.height > MAX_PIXELS or max(im.size) > 16000:
                return None
            tmp = str(dest) + ".tmp"
            im.save(tmp, "WEBP", quality=QUALITY, method=4, exact=True)
        if os.path.getsize(tmp) > WORTH * os.path.getsize(path):
            os.remove(tmp)
            return None
        os.replace(tmp, dest)
        return dest
    except Exception:  # noqa: BLE001 - کوچک نشد ⇒ اصلِ عکس می‌رود
        return None


def unpack(packed, dest):
    """عکسِ کوچک‌شده را در سایت دوباره PNG می‌کند و اتمی می‌نویسد. ورودی: فایلِ رسیده، جای نهایی؛ خرابی ⇒ ValueError."""
    from PIL import Image

    tmp = str(dest) + ".unpack"
    try:
        with Image.open(packed) as im:
            if im.format != "WEBP" or im.width * im.height > MAX_PIXELS:
                raise ValueError("not a packed picture")
            im.load()
            im.save(tmp, "PNG", compress_level=4)
        os.replace(tmp, dest)
    except ValueError:
        raise
    except Exception as e:  # noqa: BLE001 - هر چه در باز کردنِ فایلِ خراب پیش بیاید
        raise ValueError("the packed picture is broken: %s" % type(e).__name__)
    finally:
        if os.path.exists(tmp):
            os.remove(tmp)


class Known:
    """فایل‌هایی که این رایانه دارد، با چکیدهٔ محتوا: ``<root>/<sha256>``. از حجمِ ``limit`` که گذشت کهنه‌ترها می‌روند."""

    def __init__(self, root, limit=3 << 30, biggest=400 << 20):
        """ورودی: پوشه، سقفِ کلِ حجم، سقفِ یک فایل (بایت)."""
        self.root, self.limit, self.biggest = str(root), limit, biggest

    def keep(self, path, sha=None):
        """یک نسخه از فایل نگه می‌دارد. ``sha``: نامی که سایت این فایل را با آن می‌شناسد (عکسِ بسته‌بندی‌شده)؛ بی آن، چکیدهٔ خودش. هرگز خطا نمی‌دهد."""
        try:
            if os.path.getsize(path) > self.biggest:
                return
            os.makedirs(self.root, exist_ok=True)
            dest = os.path.join(self.root, sha or digest(path))
            if not os.path.exists(dest):
                shutil.copyfile(path, dest + ".tmp")
                os.replace(dest + ".tmp", dest)
            os.utime(dest)
            self._trim()
        except OSError:
            pass

    def take(self, sha, dest):
        """فایلِ آشنا را در ``dest`` می‌گذارد. خروجی: True اگر بود (و دیگر دانلود لازم نیست)."""
        src = os.path.join(self.root, str(sha or "-"))
        try:
            if len(str(sha or "")) != 64 or not os.path.isfile(src):
                return False
            shutil.copyfile(src, dest)
            os.utime(src)
            return True
        except OSError:
            return False

    def short(self, most=200):
        """آغازِ چکیدهٔ تازه‌ترین فایل‌ها برای سرآیندِ درخواست (``SHORT`` حرف، با ویرگول)؛ سایت همین‌ها را دیگر نمی‌فرستد."""
        try:
            rows = sorted(((os.path.getmtime(os.path.join(self.root, n)), n) for n in os.listdir(self.root) if len(n) == 64), reverse=True)
        except OSError:
            return ""
        return ",".join(n[:SHORT] for _t, n in rows[:most])

    def _trim(self):
        """کهنه‌ترین‌ها را پاک می‌کند تا حجم زیرِ سقف بماند."""
        rows = []
        for n in os.listdir(self.root):
            p = os.path.join(self.root, n)
            st = os.stat(p)
            if n.endswith(".tmp") and time.time() - st.st_mtime > 3600:
                os.remove(p)
            else:
                rows.append((st.st_mtime, st.st_size, p))
        total = sum(r[1] for r in rows)
        for _t, size, p in sorted(rows):
            if total <= self.limit:
                break
            os.remove(p)
            total -= size
