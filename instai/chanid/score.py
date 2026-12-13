"""نمرهٔ ثباتِ کانال روی پست‌های اخیر (۰ تا ۱۰۰): شش بُعدِ قابلِ اندازه‌گیری (زمینه، ستون‌های محتوا، سبکِ تصویر، لحنِ صدا، ریتمِ انتشار، قاعده‌ها) با وزن؛ هر بُعد دلیل و پیشنهادِ فارسی دارد و بُعدی که داده‌اش نیست «نامعلوم» است و در میانگین نمی‌آید. این نمرهٔ «پایبندی به هویتِ خودِ کانال» است، نه پیش‌بینیِ دیده‌شدن.

The consistency score of a channel over its recent posts (0 to 100): six measurable dimensions (niche, pillars, visual style, voice tone, rhythm, rules), weighted; each has a Persian reason
and advice; a dimension without data is «unknown» and is left out of the average. This is adherence to the channel's OWN identity, not a prediction of reach.
"""
from __future__ import annotations

import statistics
from datetime import timedelta

from django.utils import timezone

from . import analysis, service
from .models import ConsistencySnapshot

WEIGHTS = {"niche": 25, "pillars": 20, "style": 15, "voice": 10, "rhythm": 15, "rules": 15}
LABELS = {"niche": "زمینهٔ ثابت", "pillars": "سهمِ ستون‌های محتوا", "style": "سبکِ تصویر", "voice": "لحنِ صدا", "rhythm": "ریتمِ انتشار", "rules": "قاعده‌ها و شخصیت‌ها"}


def band(score: int | None) -> tuple[str, str]:
    """نوار و برچسبِ فارسیِ یک نمره: `(کلید, برچسب)`."""
    if score is None:
        return "unknown", "نامعلوم"
    if score >= 85:
        return "excellent", "بسیار ثابت"
    if score >= 70:
        return "good", "ثابت"
    if score >= 50:
        return "watch", "نیازمندِ توجه"
    return "drifting", "در حالِ انحراف"


def _dim(key: str, score: float | None, reason: str, tip: str = "", n: int = 0) -> dict:
    """یک بُعد: `{key, label_fa, weight, score|None, reason_fa, tip_fa, n}`."""
    s = None if score is None else int(round(max(0.0, min(100.0, score))))
    return {"key": key, "label_fa": LABELS[key], "weight": WEIGHTS[key], "score": s, "reason_fa": reason, "tip_fa": tip if (s is not None and s < 70) else "", "n": n}


def _share(flags: list[bool]) -> float:
    """درصدِ «درست»ها."""
    return 100.0 * sum(1 for x in flags if x) / len(flags) if flags else 0.0


def post_times(page, eps) -> list:
    """زمانِ «پست» شدنِ هر قسمت: زمانِ انتشار/زمان‌بندیِ انتشار، وگرنه زمانِ آخرین تغییرِ قسمتِ آماده؛ مرتب‌شده.

    The time of each post: the publication's scheduled / created time, else the last change of a ready episode; sorted."""
    out = []
    for e in eps:
        pub = analysis.latest_publication(e)
        if pub is not None and pub.status in ("exported", "scheduled", "published"):
            out.append(pub.scheduled_at or pub.created_at)
        elif e.state in analysis.READY_STATES:
            out.append(e.updated_at)
    return sorted(out)


def consistency(page, window: int = 12, *, record: bool = False) -> dict:
    """نمرهٔ ثباتِ صفحه روی `window` پستِ اخیر؛ برمی‌گرداند `{enabled, score, band, band_fa, dims, n, preliminary, delta, summary_fa, advice}`.

    بدونِ هویتِ غیرِ خالی: `enabled=False`. `record=True` نمره را برای روند ذخیره می‌کند.

    The consistency score of a page over the last `window` posts. Without a non-empty identity: `enabled=False`. `record=True` stores it for the trend."""
    d = service.data_of(page)
    if not d:
        return {"enabled": False, "score": None, "band": "unknown", "band_fa": "نامعلوم", "dims": [], "n": 0, "preliminary": True, "delta": None,
                "summary_fa": "برای این کانال هویتی تعریف نشده؛ نمرهٔ ثبات بدونِ هویت معنا ندارد.", "advice": []}
    eps = analysis.recent_episodes(page, window)
    facts = [analysis.facts(e, d) for e in eps]
    n = len(facts)
    ready = sum(1 for e in eps if e.state in analysis.READY_STATES)
    dims = []
    # niche
    j = [f for f in facts if f["niche_judgeable"] or f["out_hits"]]
    dims.append(_dim("niche", _share([bool(f["in_hits"]) and not f["out_hits"] for f in j]) if j else None,
                     f"{sum(1 for f in j if f['in_hits'] and not f['out_hits'])} از {len(j)} پست در زمینهٔ کانال است." if j else "کلیدواژه یا موضوعِ زمینه در هویت نیست.",
                     "موضوع‌های پست‌های بعدی را به کلیدواژه‌ها و موضوع‌های زمینه نزدیک کنید، یا زمینه را در هویت دقیق‌تر بنویسید.", len(j)))
    # pillars
    if d["pillars"] and n:
        counts = {p["key"]: 0 for p in d["pillars"]}
        none = 0
        for f in facts:
            k = f["pillar"]["key"]
            if k in counts:
                counts[k] += 1
            else:
                none += 1
        l1 = sum(abs(100.0 * counts[p["key"]] / n - p["share"]) for p in d["pillars"]) + 100.0 * none / n
        worst = max(d["pillars"], key=lambda p: p["share"] - 100.0 * counts[p["key"]] / n)
        dims.append(_dim("pillars", 100.0 - l1 / 2.0, "سهمِ واقعیِ ستون‌ها: " + "، ".join(f"{p['title']} {round(100.0 * counts[p['key']] / n)}٪ از {p['share']:g}٪" for p in d["pillars"])
                         + (f"؛ {none} پست به هیچ ستونی نمی‌خورد" if none else ""), f"پست‌های بعدی را بیشتر از ستونِ «{worst['title']}» بسازید.", n))
    else:
        dims.append(_dim("pillars", None, "ستونِ محتوایی در هویت نیست." if not d["pillars"] else "پستی نیست.", "", 0))
    # style
    want = d["visual"]["style_key"]
    dims.append(_dim("style", _share([f["style_key"] == want for f in facts]) if (want and n) else None,
                     f"{sum(1 for f in facts if f['style_key'] == want)} از {n} پست با سبکِ هویت ساخته شده." if (want and n) else "سبکِ تصویر در هویت نیست.",
                     "سبکِ سریال‌هایی را که با هویت نمی‌خوانند یکی کنید (در گزارشِ هر قسمت «اصلاحِ یک‌کلیکی» دارد).", n))
    # voice
    lines = [e for f in facts for e in f["emotions"]]
    if d["voice"]["allowed"] and lines:
        inside = sum(1 for e in lines if e["emotion"] in d["voice"]["allowed"])
        dims.append(_dim("voice", 100.0 * inside / len(lines), f"{inside} از {len(lines)} خط با لحنِ مجازِ کانال خوانده می‌شود.", "لحنِ خط‌های بیرون از چارچوب را به لحنِ کانال برگردانید.", len(lines)))
    else:
        dims.append(_dim("voice", None, "لحنِ مجاز در هویت نیست یا روایتی ساخته نشده.", "", 0))
    # rhythm
    times = post_times(page, eps)
    r = d["rhythm"]
    if len(times) >= 3:
        span_days = max(7.0, (times[-1] - times[0]).total_seconds() / 86400.0)
        per_week = (len(times) - 1) / span_days * 7.0 if span_days > 7 else float(len(times))
        ratio = min(per_week, r["per_week"]) / max(per_week, r["per_week"], 0.01)
        gaps = [(b - a).total_seconds() / 86400.0 for a, b in zip(times, times[1:])]
        cv = statistics.pstdev(gaps) / statistics.mean(gaps) if statistics.mean(gaps) > 0 else 1.0
        dims.append(_dim("rhythm", 60.0 * ratio + 40.0 * max(0.0, 1.0 - min(1.0, cv)), f"حدودِ {per_week:.1f} پست در هفته (هدف {r['per_week']}) و فاصله‌ها {'یکنواخت' if cv < 0.5 else 'نایکنواخت'} است.",
                         "فاصلهٔ انتشارها را یکنواخت‌تر کنید و به تعدادِ هفتگیِ هویت نزدیک شوید.", len(times)))
    else:
        dims.append(_dim("rhythm", None, "برای سنجشِ ریتم دست‌کم ۳ پستِ آماده یا منتشرشده لازم است.", "", len(times)))
    # rules
    unchecked = len([r for r in d["never"] if r.get("check") == "none"])
    note = f" ({unchecked} قاعدهٔ «هرگز نکن» واژهٔ جست‌وجو ندارد و در این نمره سنجیده نشده است.)" if unchecked else ""
    if n:
        ok = [not f["never_hits"] and not f["out_hits"] and not (d["characters"]["rule"] == "only_cast" and f["unknown_speakers"]) for f in facts]
        dims.append(_dim("rules", _share(ok), f"{sum(ok)} از {n} پست هیچ قاعدهٔ «هرگز نکن» یا فهرستِ شخصیت‌ها را نشکسته است." + note,
                         "پست‌های متخلف را در گزارشِ هر قسمت ببینید و اصلاح کنید.", n))
        if unchecked:                # the tip is shown even when the score is high: an unchecked rule makes «adherent» look better than it is
            dims[-1]["tip_fa"] = dims[-1]["tip_fa"] or "برای قاعده‌های «هرگز نکن»ِ بلند در هویت ۱ تا ۳ واژهٔ جست‌وجو بنویسید تا محافظ بتواند آن‌ها را بسنجد."
    else:
        dims.append(_dim("rules", None, "پستی نیست." + note, "", 0))
    known = [x for x in dims if x["score"] is not None]
    score = int(round(sum(x["score"] * x["weight"] for x in known) / sum(x["weight"] for x in known))) if known else None
    key, label = band(score)
    prev = ConsistencySnapshot.objects.filter(page=page).first()
    delta = (score - prev.score) if (prev is not None and score is not None) else None
    advice = [x["tip_fa"] for x in sorted(known, key=lambda x: x["score"]) if x["tip_fa"]][:3]
    prelim = ready < 3
    out = {"enabled": True, "score": score, "band": key, "band_fa": label, "dims": dims, "n": n, "ready": ready, "preliminary": prelim, "delta": delta,
           "identity_version": (service.get(page).version if service.get(page) else 1), "advice": advice,
           "summary_fa": ("هنوز دادهٔ کافی نیست." if score is None else f"نمرهٔ ثبات {score} از ۱۰۰ ({label})" + (" - برآوردِ اولیه (کمتر از ۳ پستِ آماده)." if prelim else "."))}
    if record and score is not None:
        prior = ConsistencySnapshot.objects.filter(page=page, created_at__gte=timezone.now() - timedelta(hours=1)).first()
        if prior is None:
            ConsistencySnapshot.objects.create(page=page, identity_version=out["identity_version"], window=window, score=score, dims={x["key"]: x["score"] for x in dims})
    return out


def history(page, limit: int = 20) -> list[dict]:
    """روندِ نمره‌های ذخیره‌شده (تازه‌ترین اول)."""
    return [{"score": s.score, "dims": s.dims, "identity_version": s.identity_version, "created_at": s.created_at} for s in ConsistencySnapshot.objects.filter(page=page)[:limit]]
