"""سرویسِ هویتِ کانال: خواندن، ذخیرهٔ نسخه‌دار (هر تغییرِ واقعی یک نسخهٔ تازه)، بازگرداندنِ نسخه، و همگام‌سازیِ دوطرفهٔ لحنِ صدا با پروفایلِ صدای صفحه
(`sync_voice`: هویت ⇐ تنظیمات، فقط وقتی صدای هویت عوض شده؛ `follow_audio`: تنظیمات ⇐ هویت). تنها جایی که `ChannelIdentity` نوشته می‌شود.

The channel-identity service: read, versioned save (every real change makes a new version), restore a version, and keep the page's audio profile and the identity's voice tone
in step BOTH ways (`sync_voice` identity -> settings, only when the identity's voice changed; `follow_audio` settings -> identity). This is the only place that writes `ChannelIdentity`.
"""
from __future__ import annotations

from django.db import transaction

from instai.core.errors import DomainError
from instai.voicetone import catalog as tone_catalog

from . import schema
from .models import ChannelIdentity, IdentityVersion


def get(page) -> ChannelIdentity | None:
    """هویتِ جاریِ صفحه یا None."""
    return ChannelIdentity.objects.filter(page=page).first()


def data_of(page) -> dict:
    """دادهٔ نرمال‌شدهٔ هویتِ صفحه؛ اگر هویت نیست یا خالی است `{}` (یعنی «هیچ قیدی نیست»).

    The normalised identity data; `{}` when there is none or it says nothing (= no constraint at all)."""
    row = get(page)
    if row is None or schema.is_blank(row.data):
        return {}
    return schema.normalize(row.data)


def has_identity(page) -> bool:
    """True اگر صفحه هویتِ غیرِ خالی دارد."""
    return bool(data_of(page))


VOICE_KEYS = ("emotion", "intensity", "speed", "follow_script", "sync")


def _voice_key(d: dict | None) -> tuple | None:
    """بخشِ «صدا»ی هویت که با پروفایلِ صدا هم‌گام می‌شود (برای فهمیدنِ اینکه واقعاً عوض شده یا نه)."""
    return tuple(d["voice"][k] for k in VOICE_KEYS) if d else None


@transaction.atomic
def save(page, data: dict, *, note: str = "", actor: str = "user", sync: bool = True) -> tuple[ChannelIdentity, bool]:
    """هویت را نرمال و ذخیره می‌کند؛ اگر چیزی عوض نشده نسخهٔ تازه نمی‌سازد. برمی‌گرداند `(هویت, نسخهٔ تازه ساخته شد؟)`.

    هم‌گامیِ لحن (بازبینیِ 0.26.0): پروفایلِ صدای صفحه فقط وقتی بازنویسی می‌شود که بخشِ «صدا»ی هویت واقعاً عوض شده باشد (یا هویت تازه ساخته شده / هم‌گامی تازه
    روشن شده)؛ ذخیرهٔ یک تغییرِ بی‌ربط (مثلاً سقفِ هشتگ) لحنی را که مالک در «تنظیمات ← صدا» گذاشته دست نمی‌زند. `sync=False` (برای `follow_audio`) هم‌گامی را نمی‌کند.

    Normalise and save; no new version when nothing changed (the stored data is normalised before comparing, so recomputed fields never make an empty version).
    The page's audio profile follows only when the identity's VOICE part really changed (review of 0.26.0: an unrelated save used to overwrite the tone set in Settings)."""
    clean = schema.normalize(data)
    row = get(page)
    made = False
    before = schema.normalize(row.data) if row is not None else None
    if row is None:
        row = ChannelIdentity.objects.create(page=page, version=1, data=clean)
        IdentityVersion.objects.create(identity=row, version=1, data=clean, note=note[:300] or "نسخهٔ نخست", actor=actor)
        made = True
    elif before != clean:
        row.version += 1
        row.data = clean
        row.save(update_fields=["version", "data", "updated_at"])
        IdentityVersion.objects.create(identity=row, version=row.version, data=clean, note=note[:300], actor=actor)
        made = True
    if sync and clean["voice"]["sync"] and _voice_key(before) != _voice_key(clean):
        sync_voice(page, clean)
    return row, made


def sync_voice(page, data: dict) -> None:
    """لحنِ پیش‌فرضِ هویت را در `audio.tone` و `audio.tone_from_script` پروفایلِ صدای صفحه می‌نویسد (تنها منبعِ حقیقت برای صدا همان پروفایل است).

    Write the identity's default tone into the page's audio profile (which stays the single source of truth for the voice)."""
    v = data["voice"]
    cur = tone_catalog.normalize_tone((page.profile("audio") or {}).get("tone"))
    want = tone_catalog.normalize_tone({**cur, "emotion": v["emotion"], "intensity": v["intensity"], "speed": v["speed"]})
    page.set_profile("audio", {"tone": want, "tone_from_script": bool(v["follow_script"])})


def follow_audio(page, *, actor: str = "settings") -> bool:
    """سوی دیگرِ هم‌گامی: وقتی لحنِ کانال در «تنظیمات ← صدا» (یا قالبِ پروفایلِ صدا) عوض شد و هویت «هم‌گام» است، بخشِ صدای هویت همان را می‌گیرد (نسخهٔ تازه).
    حالتِ تازه اگر در «لحن‌های مجاز» نبود، خودکار به آن افزوده می‌شود (`schema.normalize`)، پس محافظ خط‌های همین لحن را «بیرون از چارچوب» نمی‌شمارد.
    بی‌هویت، هویتِ خالی یا هم‌گامیِ خاموش ⇐ هیچ کاری نمی‌کند. هرگز خطا نمی‌دهد (ذخیرهٔ تنظیمات نباید به‌خاطرِ هویت بشکند). برمی‌گرداند آیا نسخهٔ تازه ساخته شد.

    The other direction of the sync (review of 0.26.0: it was one-way): when the channel tone changes in Settings -> Voice and the identity follows the voice, the identity's
    voice takes it as a new version (a new emotion joins the allowed list). No / blank identity or sync off: nothing. Never raises. Returns whether a version was made."""
    import logging

    try:
        row = get(page)
        if row is None:
            return False
        d = schema.normalize(row.data)
        if schema.is_blank(d) or not d["voice"]["sync"]:
            return False
        audio = page.profile("audio") or {}
        tone = tone_catalog.normalize_tone(audio.get("tone"))
        d["voice"] = {**d["voice"], "emotion": tone["emotion"], "intensity": tone["intensity"], "speed": tone["speed"],
                      "follow_script": bool(audio.get("tone_from_script"))}
        if _voice_key(schema.normalize(d)) == _voice_key(schema.normalize(row.data)):
            return False
        _, made = save(page, d, note="لحنِ کانال در «تنظیمات ← صدا» عوض شد", actor=actor, sync=False)
        return made
    except Exception:  # noqa: BLE001 - a settings save must never fail because of the identity
        logging.getLogger("instai.chanid").exception("identity voice follow failed for page %s", getattr(page, "pk", None))
        return False


def versions(page) -> list[dict]:
    """فهرستِ نسخه‌ها (تازه‌ترین اول): شماره، یادداشت، چه کسی، چه زمانی."""
    row = get(page)
    if row is None:
        return []
    return [{"version": v.version, "note": v.note, "actor": v.actor, "created_at": v.created_at, "current": v.version == row.version}
            for v in row.versions.all()]


def version_data(page, number: int) -> dict:
    """دادهٔ یک نسخه؛ نبود ⇐ خطای 404."""
    row = get(page)
    v = row.versions.filter(version=number).first() if row else None
    if v is None:
        raise DomainError("not_found", "این نسخه از هویتِ کانال پیدا نشد.", http_status=404, message_en="This version of the channel identity was not found.")
    return schema.normalize(v.data)


def restore(page, number: int) -> ChannelIdentity:
    """نسخهٔ قدیمی را به‌عنوانِ نسخهٔ تازه برمی‌گرداند (تاریخچه پاک نمی‌شود).

    Restore an old version AS A NEW version (the history is never rewritten)."""
    data = version_data(page, number)
    row, made = save(page, data, note=f"بازگردانیِ نسخهٔ {number}", actor="restore")
    if not made:
        raise DomainError("conflict", "هویتِ جاری همین نسخه است.", http_status=409, message_en="The current identity is already this version.")
    return row


def publication_defaults(page, ep, caption: str | None = None, hashtags: list | None = None) -> tuple[str, list]:
    """متنِ پیش‌فرضِ یک انتشارِ تازه (کپشن و هشتگ‌ها) را با هویتِ کانال می‌سازد: هشتگِ لازم‌ها اول، ممنوع‌ها نه، تا سقفِ هویت؛ و دعوت به اقدامِ کانال به پایانِ کپشنِ پیش‌فرض.

    فقط وقتی `caption` / `hashtags` را کاربر نداده‌اند اعمال می‌شود (نوشتهٔ خودِ کاربر دست نمی‌خورد؛ محافظ فقط هشدار می‌دهد). بدونِ هویتِ غیرِ خالی همان رفتارِ قدیمی: عنوانِ قسمت و هشتگ‌های پروفایلِ انتشار.

    The default text of a new publication built with the channel identity: required hashtags first, banned ones out, up to the identity's limit, and the channel's call to action at the end of
    the DEFAULT caption. Applied only to what the user did not type (his own text is never touched; the guard only warns). Without a non-empty identity: the old behaviour."""
    from . import texts

    tags = list(hashtags if hashtags is not None else page.profile("publishing")["hashtags"])
    text = caption or ep.title
    d = data_of(page)
    if not d:
        return text, tags
    if hashtags is None:
        h = d["hashtags"]
        tags = [t for t in tags if not texts.find_terms(str(t), h["banned"])] if h["banned"] else tags
        req = ["#" + x.lstrip("#") for x in h["required"]]
        tags = list(dict.fromkeys(req + [t for t in tags if str(t).lstrip("#") not in {r.lstrip("#") for r in req}]))[: h["max"]]
    if not caption and d["cta"]["required"] and d["cta"]["text"]:
        text = text + chr(10) * 2 + d["cta"]["text"]
    return text, tags


def add_to_cast(page, name: str) -> bool:
    """نامِ یک شخصیت را به فهرستِ شخصیت‌های هویت می‌افزاید (نسخهٔ تازه)؛ برمی‌گرداند آیا چیزی عوض شد.

    Add a character name to the identity's cast (a new version); returns whether anything changed."""
    row = get(page)
    if row is None or not name.strip():
        return False
    data = schema.normalize(row.data)
    if name in data["characters"]["cast"]:
        return False
    data["characters"]["cast"].append(name.strip())
    save(page, data, note=f"افزودنِ شخصیتِ «{name.strip()}» به فهرست", actor="system")
    return True
