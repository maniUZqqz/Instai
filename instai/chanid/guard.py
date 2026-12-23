"""محافظِ انحراف: پیش از آماده‌شدنِ یک قسمت، آن را با هویتِ کانال می‌سنجد و برای هر مشکل یک «یافتهٔ» فارسی (با دلیل) و در صورتِ امکان یک «اصلاحِ یک‌کلیکی» می‌سازد. خروجی در `DriftCheck` نگه داشته می‌شود؛ «استثنا» دانستنِ یک یافته (`dismiss`) هم همان‌جا ثبت می‌شود. در حالتِ «سخت‌گیر»، فقط «تأییدِ» قسمتِ دارای یافتهٔ بلوکه شکسته می‌شود (آماده‌شدن و رندر هرگز).

The drift guard: before an episode is ready it is compared with the channel identity; every problem becomes a Persian finding (with the reason) and, when possible, a one-click fix. The result
is kept in `DriftCheck`; accepting a finding as an exception (`dismiss`) is stored there too. With strictness «block» only APPROVING an episode with a blocking finding is refused (becoming
ready and rendering never are).
"""
from __future__ import annotations

import logging

from instai.core.errors import DomainError
from instai.story import states
from instai.story.models import Episode

from . import analysis, schema, service, texts
from .models import DriftCheck, EpisodePillar

log = logging.getLogger("instai.chanid")
PENALTY = {"block": 30, "warn": 12, "info": 3}


def _f(code: str, level: str, title: str, message: str, *, key: str = "", fix: dict | None = None, detail: dict | None = None) -> dict:
    """یک یافته: `{id, code, level, title_fa, message_fa, detail, fix}`؛ `fix` = `{action, label_fa, params}` یا None."""
    return {"id": f"{code}:{key}" if key else code, "code": code, "level": level, "title_fa": title, "message_fa": message, "detail": detail or {}, "fix": fix}


def _where_fa(where: list[str]) -> str:
    """نامِ فارسیِ جاهایی که متن در آن‌ها پیدا شد."""
    names = {"title": "عنوان", "hook": "قلاب", "script": "فیلم‌نامه", "cta": "دعوت به اقدام", "caption": "کپشن", "hashtags": "هشتگ‌ها"}
    return "، ".join(names.get(w, w) for w in where)


LANG_FA = {"fa": "فارسی", "en": "انگلیسی"}


def _lang_fa(code: str) -> str:
    """نامِ فارسیِ یک زبان (کلیدِ خام هرگز در جملهٔ فارسی نمی‌آید)."""
    return LANG_FA.get(code, "نامعلوم")


def _style_fa(key: str) -> str:
    """نامِ فارسیِ یک سبکِ کتابخانه (نبودِ نامِ فارسی ⇐ نامِ انگلیسی، نبودِ سبک ⇐ «پیش‌فرض» یا «ناشناخته»)؛ کلیدِ خام در پیامِ فارسی نمی‌آید (بازبینیِ 0.26.0)."""
    if not key:
        return "پیش‌فرض"
    from instai.styles import library

    st = library.get_style(key) or {}
    return st.get("name_fa") or st.get("name_en") or "ناشناخته"


def _emotion_fa(key: str) -> str:
    """نامِ فارسیِ یک حالتِ صدا (کلیدِ انگلیسی در پیامِ فارسی نمی‌آید)."""
    from instai.voicetone import catalog

    e = catalog.EMOTIONS.get(key)
    return e.fa if e else "ناشناخته"


def build_findings(ep: Episode, d: dict, f: dict) -> list[dict]:
    """از واقعیت‌های `analysis.facts` فهرستِ یافته‌ها را می‌سازد (فقط چیزهایی که مغایرِ هویت است). نام‌های سبک، لحن و زبان در پیام‌ها فارسی‌اند.

    Build the findings from the measured facts (only what contradicts the identity). Style, tone and language names in the messages are Persian."""
    out: list[dict] = []
    for h in f["never_hits"]:
        only_caption = set(h["where"]) <= {"caption", "hashtags"}
        together = " (همه در یک جمله)" if h.get("mode") == "sentence" else ""
        out.append(_f("never", "block", "نقضِ قاعدهٔ «هرگز نکن»", f"قاعدهٔ «{h['text']}» شکسته شده: «{'، '.join(h['matched'])}»{together} در {_where_fa(h['where'])} آمده است.",
                      key=h["id"], detail=h, fix={"action": "scrub_caption", "label_fa": "حذفِ جمله‌های متخلف از کپشن و هشتگ‌ها",
                                                  "params": {"words": h["matched"], "all": h.get("mode") == "sentence"}} if only_caption else None))
    if f["out_hits"]:
        out.append(_f("topic_out", "block", "موضوعِ بیرون از زمینهٔ کانال", f"این قسمت به موضوعی می‌پردازد که کانال گفته هرگز سراغش نمی‌رود: «{'، '.join(f['out_hits'])}».",
                      detail={"terms": f["out_hits"], "where": f["out_where"]},          # ۰٫۳۲: اگر فقط کپشن گرفتار است، اصلاحِ یک‌کلیکی هم دارد
                      fix={"action": "scrub_caption", "label_fa": "حذفِ جمله‌های این موضوع از کپشن و هشتگ‌ها",
                           "params": {"words": f["out_hits"]}} if f["out_where"] == ["caption"] else None))
    elif f["niche_judgeable"] and not f["in_hits"] and (f["texts"]["body"] or f["texts"]["title"]):
        behind = analysis.pillar_behind(analysis.page_of(ep), d) if d["pillars"] else ""
        out.append(_f("niche", "warn", "با زمینهٔ کانال نمی‌خواند",
                      "هیچ‌کدام از موضوع‌ها و کلیدواژه‌های زمینهٔ کانال در عنوان، فیلم‌نامه یا کپشنِ این قسمت دیده نمی‌شود؛ ممکن است مخاطبِ کانال را گیج کند.",
                      fix={"action": "refocus_caption", "label_fa": "بازنویسیِ کپشن به سمتِ ستون‌های کانال" + (f" («{behind}»)" if behind else ""),
                           "params": {"pillar": behind}} if f["has_publication"] else None))
    if d["pillars"] and not f["pillar"]["key"]:
        behind = analysis.pillar_behind(analysis.page_of(ep), d)
        pk = next((p["key"] for p in d["pillars"] if p["title"] == behind), d["pillars"][0]["key"])
        out.append(_f("pillar", "warn", "به هیچ ستونِ محتوایی نمی‌خورد", "این قسمت با هیچ‌یک از ستون‌های محتوایی کانال (از روی کلیدواژه‌ها) هم‌خوانی ندارد.",
                      fix={"action": "assign_pillar", "label_fa": f"این قسمت را به ستونِ «{behind}» (که از سهمش عقب است) نسبت بده", "params": {"pillar": pk}}))
    want = d["visual"]["style_key"]
    if want and f["style_key"] != want:
        name = _style_fa(want)
        out.append(_f("style", "warn", "سبکِ تصویر با هویت یکی نیست", f"سبکِ این قسمت «{_style_fa(f['style_key'])}» است و هویتِ کانال «{name}» را می‌خواهد.",
                      fix={"action": "set_style", "label_fa": f"سبکِ سریال را «{name}» کن (تصویرها دوباره ساخته می‌شوند)", "params": {"style_key": want}}))
    if f["unknown_speakers"]:
        rule = d["characters"]["rule"]
        out.append(_f("cast", "warn" if rule == "only_cast" else "info", "شخصیتِ بیرون از فهرست",
                      f"گوینده‌هایی که در فهرستِ شخصیت‌های هویت نیستند: {'، '.join(f['unknown_speakers'])}.",
                      fix={"action": "add_to_cast", "label_fa": "افزودنِ این شخصیت‌ها به هویتِ کانال", "params": {"names": f["unknown_speakers"]}}))
    if f["emotions_outside"]:
        names = sorted({_emotion_fa(e["emotion"]) for e in f["emotions_outside"]})
        out.append(_f("voice", "warn", "لحنِ صدا از چارچوبِ کانال بیرون است", f"{len(f['emotions_outside'])} خط با لحنی خوانده می‌شود که هویتِ کانال نمی‌پذیرد ({'، '.join(names)}).",
                      fix={"action": "set_voice", "label_fa": "لحنِ این خط‌ها را به لحنِ پیش‌فرضِ کانال برگردان", "params": {"shots": [e["shot"] for e in f["emotions_outside"]]}}))
    langs = d["language"]["languages"]
    langs_fa = "، ".join(_lang_fa(x) for x in langs)
    if f["language"] and f["language"] not in langs:
        out.append(_f("language", "warn", "زبانِ فیلم‌نامه با هویت نمی‌خواند", f"فیلم‌نامه به زبانِ «{_lang_fa(f['language'])}» است ولی زبانِ کانال {langs_fa} است."))
    if f["caption_language"] and f["caption_language"] not in langs:
        out.append(_f("caption_language", "warn", "زبانِ کپشن با هویت نمی‌خواند", f"کپشن به زبانِ «{_lang_fa(f['caption_language'])}» است ولی زبانِ کانال {langs_fa} است."))
    r = d["rhythm"]
    if f["length_sec"] and (f["length_sec"] < r["length_min"] * 0.8 or f["length_sec"] > r["length_max"] * 1.2):
        out.append(_f("length", "warn", "طولِ قسمت از ریتمِ کانال بیرون است", f"طولِ این قسمت حدودِ {round(f['length_sec'])} ثانیه است و ریتمِ کانال {r['length_min']} تا {r['length_max']} ثانیه را می‌خواهد."))
    if d["cta"]["required"] and d["cta"]["text"] and not f["cta_present"]:
        out.append(_f("cta", "warn", "دعوت به اقدامِ کانال نیامده", "هویتِ کانال می‌گوید هر پست با یک دعوت به اقدام تمام شود، ولی در این قسمت دیده نمی‌شود.",
                      fix={"action": "add_cta", "label_fa": "افزودنِ دعوت به اقدام به پایانِ کپشن و فیلم‌نامه", "params": {"text": d["cta"]["text"]}}))
    h = d["hashtags"]
    tags = f["hashtags"]
    bad_banned = texts.find_terms(" ".join(tags), h["banned"]) if h["banned"] else []
    missing = [x for x in h["required"] if x.lstrip("#") not in tags] if f["has_publication"] else []
    if f["has_publication"] and (len(tags) > h["max"] or bad_banned or missing):
        why = []
        if len(tags) > h["max"]:
            why.append(f"{len(tags)} هشتگ (حداکثر {h['max']})")
        if bad_banned:
            why.append("هشتگِ ممنوع: " + "، ".join(bad_banned))
        if missing:
            why.append("هشتگِ لازمِ نیامده: " + "، ".join(missing))
        out.append(_f("hashtags", "warn", "هشتگ‌ها با هویت نمی‌خواند", "؛ ".join(why) + ".",
                      fix={"action": "trim_hashtags", "label_fa": "اصلاحِ هشتگ‌ها (لازم‌ها بیایند، ممنوع‌ها بروند، تعداد کم شود)", "params": {}}))
    if f["aspect"] and f["aspect"] != d["visual"]["aspect_ratio"]:
        out.append(_f("aspect", "info", "نسبتِ تصویر با هویت یکی نیست", f"نسبتِ تصویرِ صفحه {f['aspect']} است و هویتِ کانال {d['visual']['aspect_ratio']} را می‌خواهد (از «تنظیمات ← بصری» عوض می‌شود)."))
    return out


def _score(findings: list[dict]) -> int:
    """نمرهٔ ۰ تا ۱۰۰ از یافته‌های فعال."""
    return max(0, 100 - sum(PENALTY.get(x["level"], 0) for x in findings))


def _status(findings: list[dict]) -> str:
    """وضعیتِ کلی: block اگر یافتهٔ بلوکه هست، warn اگر هشدار، وگرنه ok."""
    levels = {x["level"] for x in findings}
    return "block" if "block" in levels else ("warn" if "warn" in levels else "ok")


def check(ep: Episode, *, record: bool = True) -> dict:
    """قسمت را با هویتِ کانال می‌سنجد و گزارش می‌دهد: `{enabled, status, score, findings, dismissed, identity_version, strictness, summary_fa}`.

    بدونِ هویتِ غیرِ خالی: `enabled=False` و هیچ یافته‌ای نیست (رفتارِ قدیمی). `record=True` نتیجه را در `DriftCheck` می‌نویسد (هر قسمت یک ردیف).

    Compare an episode with the channel identity. No (or empty) identity: `enabled=False` and nothing found (the old behaviour). `record=True` stores it in `DriftCheck` (one row per episode)."""
    page = analysis.page_of(ep)
    d = service.data_of(page)
    if not d:
        return {"enabled": False, "status": "ok", "score": 100, "findings": [], "dismissed": [], "identity_version": 0, "strictness": "warn", "summary_fa": "برای این کانال هویتی تعریف نشده است."}
    row = DriftCheck.objects.filter(episode=ep).first()
    dismissed = list((row.dismissed if row else []) or [])
    facts = analysis.facts(ep, d)
    all_f = build_findings(ep, d, facts)
    active = [x for x in all_f if x["id"] not in dismissed]
    still = [x for x in dismissed if x in {y["id"] for y in all_f}]
    ident = service.get(page)
    ver = ident.version if ident else 1
    unchecked = schema.unchecked_rules(d)
    rep = {"enabled": True, "status": _status(active), "score": _score(active), "findings": active, "dismissed": [x for x in all_f if x["id"] in still],
           "identity_version": ver, "strictness": d["guard"]["strictness"], "episode": ep.pk, "pillar": facts["pillar"], "unchecked_rules": unchecked}
    n_block = sum(1 for x in active if x["level"] == "block")
    rep["summary_fa"] = ("با هویتِ کانال هم‌خوان است." if not active else
                         f"{len(active)} مورد با هویتِ کانال نمی‌خواند" + (f" ({n_block} مورد جدی)." if n_block else "."))
    if unchecked:                    # an honest note: these rules were NOT checked (they need search words), so «matches» says nothing about them
        rep["summary_fa"] += f" {len(unchecked)} قاعدهٔ «هرگز نکن» واژهٔ جست‌وجو ندارد و سنجیده نشد: " + "، ".join(f"«{x['text'][:60]}»" for x in unchecked[:3]) + "."
    if record:
        vals = {"identity_version": ver, "status": rep["status"], "score": rep["score"], "findings": active, "dismissed": still}
        if row:
            for k, v in vals.items():
                setattr(row, k, v)
            row.save()
        else:
            DriftCheck.objects.create(episode=ep, **vals)
        if facts["pillar"]["key"] and facts["pillar"]["source"] == "auto" and not EpisodePillar.objects.filter(episode=ep, source="manual").exists():
            EpisodePillar.objects.update_or_create(episode=ep, defaults={"pillar_key": facts["pillar"]["key"], "source": "auto"})
    return rep


def gate(ep: Episode, to: str) -> None:
    """درگاهِ تغییرِ وضعیتِ قسمت (از `story/services._guard` صدا زده می‌شود): در «آماده برای تأیید» و «تأیید» بررسی را ثبت می‌کند و فقط در «تأیید» و حالتِ سخت‌گیر اگر یافتهٔ بلوکه مانده خطا می‌دهد.

    The episode transition gate: records the check when an episode becomes ready for approval or approved; refuses only the APPROVAL, and only in strict mode, when a blocking finding is left.
    Any unexpected error inside the check is logged and never stops the transition."""
    if to not in (states.READY_FOR_APPROVAL, states.APPROVED):
        return
    try:
        rep = check(ep, record=True)
    except Exception:  # noqa: BLE001 - the guard must never break the pipeline
        log.exception("identity check failed for episode %s", ep.pk)
        return
    if to == states.APPROVED and rep["enabled"] and rep["strictness"] == "block" and rep["status"] == "block":
        bl = [x for x in rep["findings"] if x["level"] == "block"]
        raise DomainError("identity_drift", "این قسمت با هویتِ کانال نمی‌خواند و سخت‌گیریِ کانال اجازهٔ تأیید نمی‌دهد: " + " | ".join(x["message_fa"] for x in bl[:3]),
                          http_status=409, details={"findings": [{"id": x["id"], "title_fa": x["title_fa"], "fix": x["fix"]} for x in bl]},
                          message_en="This episode does not match the channel identity and the channel is set to refuse approving it; open the identity check, fix it or accept the finding as an exception.")


def qc_row(ep: Episode) -> dict | None:
    """ردیفِ گزارشِ کیفیت (`run_qc`) برای هم‌خوانی با هویتِ کانال؛ بدونِ هویت None (ردیفی اضافه نمی‌شود).

    The quality-report row for identity consistency; None without an identity (no row is added)."""
    rep = check(ep, record=True)
    if not rep["enabled"]:
        return None
    return {"name": "channel_identity", "level": "ok" if not rep["findings"] else "warn", "value": {"score": rep["score"], "findings": [x["id"] for x in rep["findings"]]},
            "message": rep["summary_fa"]}


# ------------------------------------------------------------------ one-click fixes

def dismiss(ep: Episode, finding_id: str) -> dict:
    """یک یافته را «استثنا» می‌کند (مالک می‌پذیرد)؛ از این به بعد برای همین قسمت شمرده نمی‌شود."""
    rep = check(ep, record=True)
    if finding_id not in {x["id"] for x in rep["findings"]}:
        raise DomainError("not_found", "این مورد پیدا نشد (شاید پیش‌تر برطرف شده).", http_status=404, message_en="This finding was not found (it may already be fixed).")
    row = DriftCheck.objects.filter(episode=ep).first()
    row.dismissed = sorted(set((row.dismissed or []) + [finding_id]))
    row.save(update_fields=["dismissed"])
    return check(ep, record=True)


def apply_fix(ep: Episode, finding_id: str) -> dict:
    """«اصلاحِ یک‌کلیکی» یک یافته. اصلاح همیشه از یافتهٔ تازه‌سنجیده‌شده می‌آید (نه از ورودیِ کاربر). برمی‌گرداند `{ok, message_fa, report}`.

    The one-click fix of a finding; always taken from a freshly computed finding (never from client input). Returns {ok, message_fa, report}."""
    rep = check(ep, record=False)
    fnd = next((x for x in rep["findings"] if x["id"] == finding_id), None)
    if fnd is None:
        raise DomainError("not_found", "این مورد پیدا نشد (شاید پیش‌تر برطرف شده).", http_status=404, message_en="This finding was not found (it may already be fixed).")
    if not fnd["fix"]:
        raise DomainError("not_fixable", "برای این مورد اصلاحِ خودکار نیست؛ باید خودتان آن را درست کنید یا «استثنا» بدانید.", http_status=409,
                          message_en="This finding has no automatic fix; fix it yourself or accept it as an exception.")
    action, params = fnd["fix"]["action"], fnd["fix"]["params"]
    msg = FIXES[action](ep, params)
    return {"ok": True, "message_fa": msg, "report": check(ep, record=True)}


def _fix_scrub_caption(ep: Episode, p: dict) -> str:
    """جمله‌های کپشن که واژهٔ متخلف دارند و هشتگ‌های متخلف را حذف می‌کند. `all=True` (قاعدهٔ «همه در یک جمله»): فقط جمله‌ای که همهٔ واژه‌ها را با هم دارد حذف می‌شود و هشتگ‌ها دست نمی‌خورند."""
    pub = analysis.latest_publication(ep)
    if pub is None:
        return "کپشنی برای اصلاح نبود."
    words = p.get("words") or []
    if p.get("all"):
        kept = [s for s in texts.sentences(pub.caption) if len(texts.find_terms(s, words)) < len(words)]
        pub.caption = "\n".join(kept)
        pub.save(update_fields=["caption", "updated_at"])
        return "جمله‌های متخلف از کپشن حذف شد."
    kept = [s for s in texts.sentences(pub.caption) if not texts.find_terms(s, words)]
    pub.caption = "\n".join(kept)
    pub.hashtags = [t for t in (pub.hashtags or []) if not texts.find_terms(str(t), words)]
    pub.save(update_fields=["caption", "hashtags", "updated_at"])
    return "جمله‌ها و هشتگ‌های متخلف از کپشن حذف شد."


def _fix_set_style(ep: Episode, p: dict) -> str:
    """سبکِ سریالِ قسمت را به سبکِ هویت برمی‌گرداند."""
    series = ep.series
    series.look = {**(series.look or {}), "style_key": p["style_key"], "theme_key": ""}
    series.save(update_fields=["look", "updated_at"])
    return "سبکِ سریال با هویتِ کانال یکی شد؛ تصویرهای قدیمی کهنه شمرده می‌شوند و با «ساخت» دوباره ساخته می‌شوند."


def _fix_add_to_cast(ep: Episode, p: dict) -> str:
    """نامِ شخصیت‌های تازه را به فهرستِ هویت اضافه می‌کند."""
    page = analysis.page_of(ep)
    n = sum(1 for name in p.get("names", []) if service.add_to_cast(page, name))
    return f"{n} شخصیت به هویتِ کانال اضافه شد (نسخهٔ تازه)."


def _fix_set_voice(ep: Episode, p: dict) -> str:
    """برای خط‌های بیرون از چارچوب، لحنِ همان نما را به لحنِ پیش‌فرضِ کانال برمی‌گرداند."""
    from instai.story import services
    from instai.story.models import Shot
    from instai.voicetone import catalog

    d = service.data_of(analysis.page_of(ep))
    n = 0
    for s in Shot.objects.filter(pk__in=p.get("shots", []), scene__episode=ep):
        services.update_shot(s, {"tone": {"emotion": d["voice"]["emotion"], "intensity": d["voice"]["intensity"]}})
        n += 1
    return f"لحنِ {n} خط به «{catalog.EMOTIONS[d['voice']['emotion']].fa}» برگشت؛ با «ساخت» دوباره خوانده می‌شود."


def _fix_add_cta(ep: Episode, p: dict) -> str:
    """دعوت به اقدامِ کانال را به پایانِ کپشن و فیلم‌نامه می‌افزاید."""
    text = p["text"]
    pub = analysis.latest_publication(ep)
    if pub is not None and not texts.find_terms(pub.caption, [text[:30]]):
        pub.caption = (pub.caption.rstrip() + "\n\n" + text).strip()
        pub.save(update_fields=["caption", "updated_at"])
    if ep.script is not None and not texts.find_terms(str((ep.script or {}).get("cta", "")), [text[:30]]):
        ep.script = {**(ep.script or {}), "cta": text}
        ep.save(update_fields=["script", "updated_at"])
    return "دعوت به اقدامِ کانال افزوده شد."


def _fix_trim_hashtags(ep: Episode, p: dict) -> str:
    """هشتگ‌ها: لازم‌ها اول، ممنوع‌ها حذف، تعداد به سقف."""
    pub = analysis.latest_publication(ep)
    if pub is None:
        return "انتشاری برای اصلاح نبود."
    d = service.data_of(analysis.page_of(ep))
    h = d["hashtags"]
    tags = [str(t) for t in (pub.hashtags or [])]
    tags = [t for t in tags if not texts.find_terms(t, h["banned"])] if h["banned"] else tags
    required = ["#" + x.lstrip("#") for x in h["required"]]
    final = required + [t for t in tags if t.lstrip("#") not in {r.lstrip("#") for r in required}]
    final = list(dict.fromkeys(final))[: h["max"]]
    pub.hashtags = final
    pub.save(update_fields=["hashtags", "updated_at"])
    return f"هشتگ‌ها اصلاح شد ({len(final)} هشتگ)."


def _refocus_prompt(d: dict, caption: str, pillar: str) -> list[dict]:
    """پیام‌های مدلِ متن برای بازنویسیِ کپشن در زمینهٔ کانال (بندِ هویت + ستون + کپشنِ فعلی)."""
    from . import brief

    system = (brief.render(d, behind=pillar) + "\n\nRewrite the caption below so it clearly serves the channel's niche and the named pillar. "
              "Keep its language, its facts and its call to action; do not invent prices or claims; plain text only, no hashtags, no quotes.")
    return [{"role": "system", "content": system}, {"role": "user", "content": caption[:2000]}]


def _refocus_template(d: dict, caption: str, pillar: str) -> str:
    """بازنویسیِ بی‌مدل (وقتی مدلِ متن در دسترس نیست): یک جملهٔ آغازینِ ستون/زمینه از خودِ هویت + همان کپشن (چیزی ساخته نمی‌شود)."""
    p = next((x for x in d["pillars"] if x["title"] == pillar), d["pillars"][0] if d["pillars"] else None)
    topics = (p or {}).get("keywords") or d["niche"]["topics_in"]
    head = (f"از ستونِ «{p['title']}»" if p else "در زمینهٔ کانال") + (f" — {'، '.join(topics[:3])}" if topics else "") + ":"
    return (head + "\n" + caption.strip()).strip()


def _fix_refocus_caption(ep: Episode, p: dict) -> str:
    """کپشنِ قسمتی که از زمینهٔ کانال بیرون رفته را به سمتِ ستون‌های کانال بازنویسی می‌کند (۰٫۳۰، voicech2).

    راهِ اول: مدلِ متنِ همین صفحه (`agents.llm.resolve(page, "caption")`) با بندِ هویت؛ اگر در دسترس نبود یا خروجیِ خالی داد، راهِ بی‌مدل
    (`_refocus_template`: جملهٔ آغازینِ ستون + همان کپشن؛ چیزی از خودش نمی‌سازد). ورودی: قسمت و `{pillar}`؛ خروجی: پیامِ فارسی؛
    اثرِ جانبی: `pub.caption` عوض می‌شود (مالک در صفحهٔ انتشار می‌تواند دوباره ویرایشش کند)."""
    pub = analysis.latest_publication(ep)
    if pub is None or not (pub.caption or "").strip():
        return "کپشنی برای بازنویسی نبود."
    page = analysis.page_of(ep)
    d = service.data_of(page)
    pillar = str(p.get("pillar") or "")
    new, how = "", "template"
    try:
        from instai.agents import llm

        res = llm.resolve(page, "caption").generate(_refocus_prompt(d, pub.caption, pillar), temperature=0.5, max_tokens=800, task="caption", timeout=60)
        new = str(getattr(res, "text", "") or "").strip().strip('"«»')
        how = "model" if new else "template"
    except Exception as e:  # noqa: BLE001 - مدلِ متن نیست (سرورِ سبک، Ollama خاموش): راهِ بی‌مدل
        log.info("refocus_caption: text model unavailable (%s); template used", type(e).__name__)
    if not new:
        new = _refocus_template(d, pub.caption, pillar)
    pub.caption = new[:4000]
    pub.save(update_fields=["caption", "updated_at"])
    return "کپشن با مدلِ متن به سمتِ ستون‌های کانال بازنویسی شد." if how == "model" else "کپشن با یک جملهٔ آغازینِ ستونِ کانال به زمینه برگشت (مدلِ متن در دسترس نبود)."


def _fix_assign_pillar(ep: Episode, p: dict) -> str:
    """ستونِ محتوایی را دستی به این قسمت نسبت می‌دهد."""
    EpisodePillar.objects.update_or_create(episode=ep, defaults={"pillar_key": p["pillar"], "source": "manual"})
    return "ستونِ محتوایی قسمت ثبت شد."


FIXES = {"scrub_caption": _fix_scrub_caption, "set_style": _fix_set_style, "add_to_cast": _fix_add_to_cast, "set_voice": _fix_set_voice, "add_cta": _fix_add_cta,
         "trim_hashtags": _fix_trim_hashtags, "assign_pillar": _fix_assign_pillar, "refocus_caption": _fix_refocus_caption}
