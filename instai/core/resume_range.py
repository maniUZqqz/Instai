"""ادامهٔ دانلود از همان بایتی که قطع شد، حتی وقتی وب‌سرورِ جلوی برنامه درخواستش را دور می‌ریزد.

چرا هست: برنامهٔ سیستمِ پردازش بعد از هر قطعی با سرآیندِ `Range: bytes=N-` فقط بقیهٔ فایل را می‌خواهد. nginx وقتی کَشِ پراکسی روشن است
(پیش‌فرضِ پنلِ aaPanel: `proxy_cache cache_one` برای همهٔ سایت‌ها) این سرآیند را به برنامه نمی‌دهد؛ برنامه هم کلِ فایل را از اول می‌فرستد. روی خطِ
ضعیف یعنی فایلِ بزرگ هیچ‌وقت نمی‌رسد (۱۴۰۵/۱۰/۰۹: بستهٔ ۱۵ مگابایتی سه بار از صفر شروع شد). چاره: درخواست‌کننده همان را در `X-Resume-Range` هم
می‌نویسد که nginx به آن دست نمی‌زند، و این میان‌افزار آن را سرِ جایش می‌گذارد؛ بقیهٔ کد چیزی نمی‌فهمد.

این پرونده در NM (`backend/apps/common/`) و InstAI (`instai/core/`) بایت‌به‌بایت یکی است؛ هر تغییر باید در هر دو برود.

The same request, twice: `Range` for a direct connection, `X-Resume-Range` for one behind a caching nginx, which drops the first."""

HEADER = "X-Resume-Range"
_META = "HTTP_X_RESUME_RANGE"


class ResumeRangeMiddleware:
    """اگر `Range` نرسیده ولی `X-Resume-Range` رسیده، همان را `Range` می‌کند. مرورگرها این سرآیند را نمی‌فرستند، پس برای آن‌ها چیزی عوض نمی‌شود."""

    def __init__(self, get_response):
        """ورودی: get_response ِ جنگو."""
        self.get_response = get_response

    def __call__(self, request):
        """پیش از رسیدن به نما اجرا می‌شود. خروجی: پاسخِ نما."""
        meta = request.META
        if not meta.get(_META):
            return self.get_response(request)
        meta["HTTP_RANGE"] = meta.get("HTTP_RANGE") or meta[_META]
        response = self.get_response(request)
        response["X-Accel-Expires"] = "0"      # تکهٔ فایل در انبارهٔ nginx نماند، وگرنه نفرِ بعد به‌جای کلِ فایل همین تکه را می‌گیرد
        return response
