"""فهرستِ «آگاه از الگوریتم»، صادقانه: چیزهایی که پلتفرم‌های ویدئوی کوتاه علناً دربارهٔ پیشنهادِ ویدئو می‌گویند یا تجربهٔ رایجِ تولیدکنندگان است، همراه با «سنجشِ آنچه خودِ کانال انجام داده». هیچ وعدهٔ دیده‌شدن، عددِ جادویی یا «ترفندِ مخفی» ندارد؛ هر مورد می‌گوید پایه‌اش «گفتهٔ پلتفرم» است یا «تجربهٔ رایج» و فقط اجرای کانال را می‌سنجد. فراخوان: `api.py`.

The honest, algorithm-aware checklist: what the short-video platforms say publicly about recommending videos or what producers commonly find, plus a MEASUREMENT of what the channel itself did. No
promise of reach, no magic number, no secret trick; every item says whether its basis is a platform statement or common practice, and it only judges the channel's execution.
"""
from __future__ import annotations

from . import analysis, schema, service

DISCLAIMER_FA = ("هیچ‌کس نمی‌تواند دیده‌شدن را تضمین کند و الگوریتمِ پلتفرم‌ها پنهان و در حالِ تغییر است. این فهرست فقط چیزهایی را می‌گوید که پلتفرم‌ها علناً گفته‌اند یا تجربهٔ رایج است "
                 "و می‌سنجد کانالِ شما چقدر به آن‌ها پایبند بوده است؛ نه نتیجه را پیش‌بینی می‌کند و نه چیزی را تضمین.")
DISCLAIMER_EN = ("Nobody can guarantee reach, and the platforms' algorithms are hidden and keep changing. This list only states what the platforms have said in public or what is common practice, "
                 "and measures how closely your channel followed it; it predicts nothing and guarantees nothing.")
BASIS = {"platform": "گفتهٔ علنیِ پلتفرم‌ها", "practice": "تجربهٔ رایج (بدونِ ادعای قطعی)", "own": "سنجشِ خودِ برنامه روی کانالِ شما"}


def _item(key: str, group: str, title: str, why: str, basis: str, status: str, detail: str, how: str) -> dict:
    """یک مورد: `{key, group, title_fa, why_fa, basis, basis_fa, status ok|warn|todo|na, detail_fa, how_fa}`."""
    return {"key": key, "group": group, "title_fa": title, "why_fa": why, "basis": basis, "basis_fa": BASIS[basis], "status": status, "detail_fa": detail, "how_fa": how}


def checklist(page, window: int = 12) -> dict:
    """فهرستِ کاملِ الگوریتم برای یک صفحه با وضعیتِ هر مورد؛ `{disclaimer_fa, disclaimer_en, items, summary}`.

    وضعیت‌ها: `ok` رعایت شده، `warn` رعایت نشده، `todo` را فقط خودِ مالک می‌تواند بسنجد، `na` داده نیست.

    The full checklist for a page with the status of every item: ok (followed), warn (not followed), todo (only the owner can judge) or na (no data)."""
    d = service.data_of(page)
    eps = analysis.recent_episodes(page, window)
    facts = [analysis.facts(e, d or schema.default_data()) for e in eps]
    n = len(facts)
    items: list[dict] = []
    vis = page.profile("visual")

    def share(pred) -> tuple[int, int]:
        """چند پست از کل شرطِ `pred` را دارد."""
        return sum(1 for f in facts if pred(f)), n

    # niche clarity
    if d and (d["niche"]["statement"] or d["niche"]["keywords"] or d["niche"]["topics_in"]):
        j = [f for f in facts if f["niche_judgeable"]]
        k = sum(1 for f in j if f["in_hits"] and not f["out_hits"])
        ok = bool(j) and k / len(j) >= 0.8
        items.append(_item("niche", "identity", "زمینهٔ روشن و ثابت", "پلتفرم‌ها پیشنهادِ ویدئو را بر پایهٔ علاقهٔ بیننده و محتوای خودِ ویدئو انجام می‌دهند؛ حسابی که همیشه دربارهٔ یک زمینه است راحت‌تر به مخاطبِ همان زمینه معرفی می‌شود.",
                           "practice", "ok" if ok else ("warn" if j else "na"), f"{k} از {len(j)} پستِ اخیر در زمینهٔ کانال است." if j else "پستِ قابلِ سنجش نیست.",
                           "موضوعِ پست‌ها را به زمینهٔ کانال نزدیک نگه دارید؛ برای موضوع‌های دیگر کانالِ جدا بسازید."))
    else:
        items.append(_item("niche", "identity", "زمینهٔ روشن و ثابت", "پیشنهادِ ویدئو بر پایهٔ علاقهٔ بیننده و محتوای ویدئوست.", "practice", "warn", "زمینهٔ کانال در «هویتِ کانال» نوشته نشده.", "زمینه و کلیدواژه‌ها را در هویتِ کانال بنویسید."))
    # hook
    hook_sec = d["animation"]["hook_sec"] if d else 3
    a, b = share(lambda f: f["hook_present"] and f["hook_words"] <= 18)
    items.append(_item("hook", "retention", "قلابِ همان ثانیه‌های اول", "پلتفرم‌ها می‌گویند ماندنِ بیننده و تماشای تا آخر از نشانه‌هایی است که به آن‌ها نگاه می‌کنند؛ پس شروعی که بیننده را نگه دارد مهم است.",
                       "platform", ("ok" if b and a / b >= 0.8 else "warn") if b else "na", f"{a} از {b} پست قلابِ کوتاه (حداکثر ۱۸ کلمه) دارد." if b else "پستی نیست.",
                       f"جملهٔ اولِ فیلم‌نامه یک سؤال، وعده‌ای واقعی یا صحنهٔ جالب باشد و در {hook_sec} ثانیهٔ اول بیاید."))
    # format and length
    a, b = share(lambda f: f["aspect"] == "9:16")
    items.append(_item("vertical", "format", "قابِ عمودیِ تمام‌صفحه (۹:۱۶)", "ریلز، شورتس و تیک‌تاک برای نمایشِ تمام‌صفحهٔ موبایل ساخته شده‌اند.", "platform", ("ok" if vis["aspect_ratio"] == "9:16" else "warn"),
                       f"نسبتِ تصویرِ صفحه {vis['aspect_ratio']} است.", "برای ویدئوی کوتاه ۹:۱۶ را نگه دارید؛ نسخهٔ دیگر را با بستهٔ تحویلِ هر شبکه بگیرید."))
    lo, hi = (d["rhythm"]["length_min"], d["rhythm"]["length_max"]) if d else (15, 60)
    a, b = share(lambda f: f["length_sec"] and lo * 0.8 <= f["length_sec"] <= hi * 1.2)
    items.append(_item("length", "format", "طولِ فشرده و یکنواخت", "پلتفرم‌ها طولِ مشخصی را «بهتر» اعلام نکرده‌اند؛ فشرده بودن و همراه ماندنِ بیننده تا آخر مهم‌تر از عددِ ثانیه است.", "practice",
                       ("ok" if b and a / b >= 0.8 else "warn") if b else "na", f"{a} از {b} پست در بازهٔ {lo} تا {hi} ثانیه است." if b else "پستی نیست.", "طولِ قسمت‌ها را در بازهٔ هویتِ کانال و بدونِ حاشیه نگه دارید."))
    # captions on screen
    mode = (vis.get("caption_style") or {}).get("mode", "burned")
    items.append(_item("subtitles", "retention", "زیرنویسِ روی تصویر", "بخشِ بزرگی از بیننده‌ها ویدئو را بی‌صدا می‌بینند؛ زیرنویسِ خوانا می‌گذارد پیام بدونِ صدا هم برسد.", "practice",
                       "ok" if mode in ("burned", "soft") else "warn", "زیرنویسِ کلمه‌به‌کلمه روشن است." if mode in ("burned", "soft") else "زیرنویس خاموش است.", "در «تنظیمات ← زیرنویسِ کلمه‌به‌کلمه» قالبی را روشن کنید."))
    # rhythm
    r = d["rhythm"] if d else {"per_week": 3}
    from . import score as score_mod

    times = score_mod.post_times(page, eps)
    if len(times) >= 3:
        span = max(7.0, (times[-1] - times[0]).total_seconds() / 86400.0)
        pw = (len(times) - 1) / span * 7.0 if span > 7 else float(len(times))
        items.append(_item("rhythm", "rhythm", "انتشارِ منظم", "پلتفرمی عددِ «درست» نداده؛ منظم بودن به مخاطب کمک می‌کند بداند چه زمانی منتظرِ شما باشد.", "practice", "ok" if pw >= 0.7 * r["per_week"] else "warn",
                           f"حدودِ {pw:.1f} پست در هفته (هدف {r['per_week']}).", "تعدادِ هفتگی‌ای را بگذارید که واقعاً می‌توانید ادامه بدهید و به همان پایبند باشید."))
    else:
        items.append(_item("rhythm", "rhythm", "انتشارِ منظم", "منظم بودن به مخاطب کمک می‌کند بداند چه زمانی منتظرِ شما باشد.", "practice", "na", "برای سنجش دست‌کم ۳ پستِ آماده یا منتشرشده لازم است.", "برنامهٔ انتشار را در «انتشار» بچینید."))
    # originality and AI label
    pubs = [f for f in facts if f["has_publication"]]
    a = sum(1 for f in pubs if f["ai_label"])
    items.append(_item("ai_label", "trust", "برچسبِ «ساخته‌شده با هوش مصنوعی»", "پلتفرم‌های بزرگ برای محتوای واقع‌نمایی که با هوش مصنوعی ساخته یا دست‌کاری شده افشا یا برچسب می‌خواهند.", "platform",
                       ("ok" if a == len(pubs) else "warn") if pubs else "na", f"{a} از {len(pubs)} انتشار برچسب دارد." if pubs else "هنوز انتشاری ثبت نشده.", "در «انتشار» گزینهٔ برچسبِ هوش مصنوعی را روشن نگه دارید و هنگامِ بارگذاری در خودِ برنامه هم علامت بزنید."))
    items.append(_item("original", "trust", "محتوای اصیل، نه بازنشر", "اینستاگرام و یوتیوب علناً گفته‌اند محتوای تکراری یا بازنشرشدهٔ بدونِ ارزشِ افزوده را کمتر پیشنهاد می‌دهند.", "platform", "todo",
                       "برنامه نمی‌تواند اصیل بودن را بسنجد؛ داستان، شخصیت و تصویر در InstAI ساخته می‌شود ولی نمونه‌برداری از کارِ دیگران را خودتان باید نکنید.", "ایده و فیلم‌نامه را اصیل بنویسید و از ویدئوی دیگران رونویسی نکنید."))
    # caption keywords and hashtags
    capd = [f for f in facts if f["caption_present"]]
    kw_ok = sum(1 for f in capd if f["in_hits"]) if d else 0
    items.append(_item("caption_words", "discovery", "واژه‌های موضوع در کپشن", "جست‌وجو و دسته‌بندیِ محتوا از متنِ کپشن و روی تصویر هم کمک می‌گیرد؛ واژهٔ روشنِ موضوع در کپشن به شناساییِ ویدئو کمک می‌کند.", "practice",
                       ("ok" if capd and kw_ok / len(capd) >= 0.7 else "warn") if (capd and d) else "na", f"{kw_ok} از {len(capd)} کپشن واژهٔ زمینه دارد." if (capd and d) else "کپشن یا کلیدواژهٔ زمینه نیست.",
                       "در کپشن یک یا دو واژهٔ اصلیِ موضوع را طبیعی بیاورید."))
    maxh = d["hashtags"]["max"] if d else 8
    tagd = [f for f in facts if f["has_publication"]]
    over = sum(1 for f in tagd if f["hashtag_count"] > maxh)
    items.append(_item("hashtags", "discovery", "هشتگِ کم و مرتبط", "پلتفرم‌ها گفته‌اند هشتگ تنها راهِ دیده‌شدن نیست؛ تعدادِ کم و مرتبط از انبوهِ نامرتبط معقول‌تر است.", "practice",
                       ("ok" if over == 0 else "warn") if tagd else "na", f"{over} از {len(tagd)} انتشار بیشتر از {maxh} هشتگ دارد." if tagd else "انتشاری نیست.", "چند هشتگِ مرتبط کافی است؛ سقفش را در هویتِ کانال می‌گذارید."))
    # CTA
    cta = sum(1 for f in facts if f["cta_present"])
    items.append(_item("cta", "engagement", "دعوتِ ملایم به ذخیره یا ارسال", "ارسالِ ویدئو برای دیگران و ذخیره از نشانه‌هایی است که پلتفرم‌ها دربارهٔ علاقهٔ بیننده از آن‌ها نام برده‌اند؛ بدونِ ادعای اثرِ مشخص.", "practice",
                       ("ok" if n and cta / n >= 0.6 else "warn") if n else "na", f"{cta} از {n} پست دعوت به اقدام دارد." if n else "پستی نیست.", "پایانِ پست را با یک جملهٔ کوتاهِ طبیعی (نه التماس) تمام کنید."))
    items.append(_item("other_marks", "trust", "بدونِ لوگوی برنامهٔ دیگر", "پلتفرم‌ها گفته‌اند ویدئوهایی با لوگوی برنامه‌های دیگر را کمتر پیشنهاد می‌دهند؛ ویدئوی InstAI چنین لوگویی ندارد.", "platform", "todo",
                       "برنامه این را در فایلِ نهایی نمی‌سنجد.", "ویدئو را مستقیم از بستهٔ تحویل بارگذاری کنید، نه از برنامهٔ دیگر."))
    items.append(_item("measure", "learning", "خودتان نتیجه را بسنجید", "هر کانال و مخاطب فرق دارد؛ تنها راهِ درست، نگاه به آمارِ خودِ حساب (نگه‌داشتنِ بیننده، ذخیره و ارسال) و تغییرِ کوچک و تکرار است.", "practice", "todo",
                       "آمارِ پلتفرم را خودتان می‌بینید؛ این برنامه به حسابِ شما وصل نیست.", "هر چند هفته یک چیز را عوض کنید (قلاب، طول یا ستون) و آمار را مقایسه کنید."))
    summary = {s: sum(1 for i in items if i["status"] == s) for s in ("ok", "warn", "todo", "na")}
    return {"disclaimer_fa": DISCLAIMER_FA, "disclaimer_en": DISCLAIMER_EN, "items": items, "summary": summary, "n": n, "identity": bool(d)}
